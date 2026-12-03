"""M7.3: cijeli lanac podcasta na dugoj sintetskoj epizodi — vrijeme i vrh RAM-a svakog koraka.

  python tests/make_epizoda_dugo.py sve RAD --minuta 60
  python tests/mjerenje_lanca.py RAD [--model large-v3-turbo | --model referenca] [--do render]

Koraci su isti kao kod Marka (SKILL.md, podcast): sinkro.py → rezija.py (široki kadar) → transcribe.py →
govornici.py → nastupi.py → rezija.py (kamera prati govornika, pjesma) → analyze.py → plan.py →
render.py (16:9, SRT, poglavlja, DaVinci) → epizoda.py mp3. Dodatno (ne broji se u lanac, M7.3b): izmjena
režije (`--pjesma-kadar 12`) — koliko traje kad se kodiraju samo promijenjeni kadrovi. Svaki korak je pravi alat
u svom procesu; mjeri se ukupno vrijeme i najveća radna memorija procesa s djecom (ffmpeg). „--model referenca" preskoči whisper i upiše
transkript iz referenca.json (za sandbox bez HuggingFacea; vrijeme transkripcije tada nije izmjereno).

Uz vrijeme provjeri i je li lanac na dugoj snimci i dalje točan: pomaci kamera (sinkro), govornik po rečenici
(SPEC: 9 od 10), uloge kamera (rezija), pjesma (nastupi), gotov video (slika = zvuk = plan rendera ≈ govor
u referenci, M7.3e) i MP3. Izlaz: RAD/lanac.json, logovi
koraka u RAD/logovi/, tablica na ekranu i u sažetku posla na GitHubu. Izlazni kod 1 = korak pao ili provjera
točnosti nije prošla (sporost sama nije greška, samo se ispiše).
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
SCRIPTS = HERE.parent / "shofe-montaza" / "scripts"

import make_epizoda_dugo as ED  # noqa: E402
from mjerenje_transkripcije import VrhRAM  # noqa: E402

CILJ_KARTA = 20 * 60       # SPEC modul 2: karta epizode od 60 min za najviše 20 min
KARTA = ("transkripcija", "govornici", "nastupi", "analiza")
DODATNO = ("rezija_izmjena", "render_ponovo")   # nisu dio lanca: Marko mijenja režiju / renderira ponovo
GOVORNIK_CILJ = 0.9        # SPEC: govornik točan u 9 od 10 rečenica
SINKRO_TOL = 0.1           # s
PJESMA_PREKLOP = 0.9


def koraci(snim, proj, model):
    s, p = str(snim), str(proj)
    t = ["transcribe.py", p, "--model", model, "--device", "cpu"] if model != "referenca" else None
    return [
        ("sinkro", ["sinkro.py", s, "--out", p], "uskladi 3 kamere i diktafon"),
        ("rezija_1", ["rezija.py", p], "source.mp4 iz širokog kadra"),
        ("transkripcija", t, f"whisper {model}"),
        ("govornici", ["govornici.py", p, "--broj", "2"], "tko govori"),
        ("nastupi", ["nastupi.py", p], "pjesme benda"),
        ("rezija_2", ["rezija.py", p], "kamera prati govornika, pjesma"),
        ("rezija_izmjena", ["rezija.py", p, "--pjesma-kadar", "12"], "sporiji rezovi u pjesmi (samo promijenjeni kadrovi)"),
        ("analiza", ["analyze.py", p], "tišine, kadrovi, zvuk"),
        ("plan", ["plan.py", p, "--stil", "podcast"], "edit.json"),
        ("render", ["render.py", p], "16:9 + SRT + DaVinci"),
        ("mp3", ["epizoda.py", p, "mp3"], "MP3 −16 LUFS + poglavlja"),
        ("render_ponovo", ["render.py", p], "ponovni render (glasnoća i lica već izmjereni)"),
    ]


# koraci čiji izlazni kod nije 0 iako su napravili posao (analyze.py: „Claude, napiši teme")
DOPUSTEN_KOD = {"analiza": {0, 1}}


def pokreni(ime, args, log, ispis=print):
    t0 = time.perf_counter()
    env = dict(os.environ, PYTHONUTF8="1")
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.Popen([sys.executable, str(SCRIPTS / args[0]), *args[1:]], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        ram = VrhRAM(p.pid)
        zadnji, faze = [], None
        for line in p.stdout:
            f.write(line)
            zadnji = (zadnji + [line.rstrip()])[-12:]
            if line.startswith("Vrijeme rendera:"):
                faze = faze_iz_ispisa(line)
        p.wait()
    sek = time.perf_counter() - t0
    vrh = ram.zaustavi()
    ok = p.returncode in DOPUSTEN_KOD.get(ime, {0})
    ispis(f"   {ime}: {sek:.1f} s, RAM {vrh} GB, kod {p.returncode}", flush=True)
    if not ok:
        ispis("   " + "\n   ".join(zadnji), flush=True)
    k = {"korak": ime, "sekundi": round(sek, 1), "ram_gb": vrh, "kod": p.returncode, "ok": ok,
         "kraj_ispisa": zadnji[-6:]}
    if faze:
        k["faze"] = faze
    return k


def faze_iz_ispisa(line):
    """„Vrijeme rendera: lica 56.7 s, kodiranje 4:47 min" (render.py, M7.3d2) → {"lica": 56.7, "kodiranje": 287}."""
    out = {}
    for dio in line.split(":", 1)[1].split(","):
        x = dio.split()
        if len(x) < 3:
            continue
        ime, v, jed = " ".join(x[:-2]), x[-2], x[-1]
        try:
            out[ime] = float(v) if jed == "s" else int(v.split(":")[0]) * 60 + int(v.split(":")[1])
        except (ValueError, IndexError):
            continue
    return out


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def transkript_iz_reference(ref, proj):
    """transcript.json iz poznatog teksta (vrijeme epizode = diktafon − pocetak), riječi ravnomjerno."""
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    words = []
    for r in ref["recenice"]:
        toks = r["t"].split()
        a0, a1 = r["s"] - poc + 0.05, r["e"] - poc - 0.08
        tot, acc = sum(len(x) for x in toks), 0
        for x in toks:
            s = a0 + (a1 - a0) * acc / tot
            acc += len(x)
            words.append({"w": x, "s": round(s, 3), "e": round(a0 + (a1 - a0) * acc / tot - 0.02, 3), "p": 0.95})
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "referenca", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ provjere točnosti
def provjera_sinkro(proj):
    izv = {e["ime"]: e for e in _load(proj / "sinkro.json")["izvori"]}
    out = []
    for ime, k in ED.KAMERE.items():
        e = izv.get(ime)
        got = None if not e or not e.get("pronaden", True) else float(e["pomak"])
        ok = got is not None and abs(got - k["pomak"]) <= SINKRO_TOL
        out.append({"provjera": f"sinkro {ime}", "ok": ok,
                    "opis": f"pomak {got if got is None else round(got, 3)} s (točno {k['pomak']})"})
    return out


def govornik_po_recenici(ref, proj):
    """Udio rečenica kojima je govornici.py dao pravog govornika (G-id → glas po većini)."""
    g = _load(proj / "govornici.json")
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    segs = [(float(s["od"]), float(s["do"]), s["govornik"]) for s in g.get("odsjecci", [])]
    labels = []
    for r in ref["recenice"]:
        a, b = r["s"] - poc, r["e"] - poc
        ov = {}
        for s0, s1, gid in segs:
            x = min(b, s1) - max(a, s0)
            if x > 0:
                ov[gid] = ov.get(gid, 0) + x
        labels.append((r["govornik"], max(ov, key=ov.get) if ov else None))
    mapa = {}
    for gid in {lab for _, lab in labels if lab}:
        glasovi = [v for v, lab in labels if lab == gid]
        mapa[gid] = max(set(glasovi), key=glasovi.count)
    tocno = sum(1 for v, lab in labels if lab and mapa.get(lab) == v)
    return tocno / max(1, len(labels)), mapa, len(g.get("govornici", []))


def provjera_govornici(ref, proj):
    udio, mapa, n = govornik_po_recenici(ref, proj)
    return [{"provjera": "govornici", "ok": udio >= GOVORNIK_CILJ and n == 2, "udio": round(udio, 3),
             "opis": f"{n} govornika, točan u {udio:.0%} rečenica (cilj {GOVORNIK_CILJ:.0%})"}], mapa


def provjera_rezija(proj, mapa):
    """Uloge kamera: široka = siroki, MVI = krupni Marka (glas 1), mobitel = krupni Ivana (glas 2)."""
    uloge = {k["ime"]: k for k in _load(proj / "rezija.json").get("kamere", [])}
    ocek = {"GOPR0001.MP4": ("siroki", None), "MVI_0001.MP4": ("krupni", 1), "VID_ivan.mp4": ("krupni", 2)}
    out = []
    for ime, (uloga, glas) in ocek.items():
        k = uloge.get(ime, {})
        ok = k.get("uloga") == uloga and (glas is None or mapa.get(k.get("govornik")) == glas)
        out.append({"provjera": f"rezija {ime}", "ok": ok, "opis": f"{k.get('uloga')} {k.get('govornik') or ''}".strip()})
    return out


def provjera_nastupi(ref, proj):
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    p = ref["pjesma"]
    a, b = p["od"] - poc, p["sviranje_do"] - poc
    pj = [n for n in _load(proj / "nastupi.json").get("nastupi", []) if not n.get("odbijeno")]
    pre = max((min(b, float(n["do"])) - max(a, float(n["od"])) for n in pj), default=0.0) / (b - a)
    return [{"provjera": "nastupi", "ok": len(pj) == 1 and pre >= PJESMA_PREKLOP,
             "opis": f"{len(pj)} pjesma/e, pokriva {pre:.0%} prave pjesme"}]


def trajanje(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


# M7.3e: gotov video naspram govora u referenci. Render ostavi riječi + 0,06/0,14 s daha oko svakog odsječka
# i cijelu pjesmu, a izbaci stanke među rečenicama (0,2–1,6 s) i dijelove bez riječi. Procjena
# govor + pjesma + 0,2 s po rečenici: 17,7 min epizode → 15,6 (stvarno 15,0–15,1 na oba sustava),
# 62,6 min → 55,4 (Windows 53,2; Linux 62,6 = krivo, zvuk nije bio izrezan).
OMJER_REFERENCA = (0.90, 1.06)
SINKRO_VIDEO = 0.15        # s, zvuk naspram slike u gotovom videu
PLAN_VIDEO = 0.5           # s, slika naspram plana rendera (verzije.json)


def ocekivano_iz_reference(ref):
    p = ref["pjesma"]
    return sum(r["e"] - r["s"] for r in ref["recenice"]) + (p["do"] - p["od"]) + 0.2 * len(ref["recenice"])


def plan_rendera(proj):
    """Trajanje koje je render planirao za reel_v1 (verzije.json), ili None."""
    sys.path.insert(0, str(SCRIPTS))
    try:
        import verzije
        return float(verzije.load_meta(proj)["verzije"]["1"]["trajanje"])
    except (ImportError, KeyError, TypeError, ValueError, OSError):
        return None


def provjera_videa(proj, ref):
    """reel_v1.mp4: slika i zvuk traju isto, koliko render planira i koliko govora ima u referenci."""
    f = proj / "reel_v1.mp4"
    if not f.exists():
        return {"provjera": "reel_v1.mp4", "ok": False, "opis": "nema"}
    sys.path.insert(0, str(SCRIPTS))
    import render
    t = render.trajanja_toka(f)
    v, a, plan, ocek = t.get("slika"), t.get("zvuk"), plan_rendera(proj), ocekivano_iz_reference(ref)
    greske = []
    if v is None or a is None:
        greske.append("nema slike ili zvuka")
    else:
        if abs(a - v) > SINKRO_VIDEO:
            greske.append(f"zvuk {a - v:+.2f} s naspram slike")
        if plan is not None and abs(v - plan) > PLAN_VIDEO:
            greske.append(f"slika {v - plan:+.1f} s naspram plana")
        if not OMJER_REFERENCA[0] <= v / ocek <= OMJER_REFERENCA[1]:
            greske.append(f"{v / ocek:.2f}× govora iz reference (dopušteno {OMJER_REFERENCA[0]}–{OMJER_REFERENCA[1]})")
    fm = lambda x: "–" if x is None else f"{x / 60:.1f}"   # noqa: E731
    opis = (f"slika {fm(v)} min, zvuk {fm(a)} min, plan {fm(plan)} min, očekivano ~{fm(ocek)} min iz reference"
            + (f" — {'; '.join(greske)}" if greske else ""))
    return {"provjera": "reel_v1.mp4", "ok": not greske, "opis": opis, "slika": v, "zvuk": a, "plan": plan,
            "ocekivano": round(ocek, 1)}


def provjera_izlaz(proj, ep, ref=None):
    out = [provjera_videa(proj, ref)] if ref else []
    v = out[0].get("slika") if out else None
    for ime, najmanje in (("reel_v1.mp4", 0.5 * ep), ("reel_v1.mp3", 0.5 * ep), ("reel_v1.srt", None),
                          ("reel_v1.fcpxml", None)):
        if ime == "reel_v1.mp4" and ref:
            continue
        f = proj / ime
        d = trajanje(f) if f.exists() and najmanje else None
        ok = f.exists() and (najmanje is None or (d or 0) >= najmanje)
        opis = "nema" if not f.exists() else f"{d / 60:.1f} min" if d else "postoji"
        if ok and ime == "reel_v1.mp3" and v and abs(d - v) > PLAN_VIDEO:   # MP3 = zvuk gotovog videa
            ok, opis = False, f"{opis} — {d - v:+.1f} s naspram slike videa"
        out.append({"provjera": ime, "ok": ok, "opis": opis})
    return out


# ------------------------------------------------------------------ ispis
def fmt_min(s):
    return "–" if s is None else (f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min")


def tablica(rez):
    ep = rez["trajanje_epizode"]
    cpu = f" ({rez['procesor']})" if rez.get("procesor") else ""
    redci = [f"### Cijeli lanac podcasta — {rez['sustav']}, {rez['jezgre']} jezgri{cpu}, epizoda {ep / 60:.1f} min, "
             f"whisper {rez['model']}", "",
             "| korak | što | vrijeme | × stvarno vrijeme | za 60 min | RAM vrh |", "|---|---|---|---|---|---|"]
    for k in rez["koraci"]:
        if k.get("preskoceno"):
            redci.append(f"| {k['korak']} | {k['opis']} | (nije mjereno) | | | |")
            continue
        x = ep / k["sekundi"] if k["sekundi"] else 0
        dod = " (dodatno)" if k["korak"] in DODATNO else ""
        redci.append(f"| {k['korak']}{'' if k['ok'] else ' ❌'} | {k['opis']}{dod} | {fmt_min(k['sekundi'])} | "
                     f"{x:.1f}× | {fmt_min(k['sekundi'] * 3600 / ep)} | "
                     f"{'–' if k['ram_gb'] is None else str(k['ram_gb']).replace('.', ',') + ' GB'} |")
    for k in rez["koraci"]:
        if k.get("faze"):   # gdje ide vrijeme rendera (M7.3d2)
            uk = sum(k["faze"].values()) or 1
            redci += ["", f"**{k['korak']}** po fazama (za 60 min): " + ", ".join(
                f"{ime} {fmt_min(v * 3600 / ep)} ({100 * v / uk:.0f} %)"
                for ime, v in sorted(k["faze"].items(), key=lambda x: -x[1]) if v * 3600 / ep >= 1)]
    s = rez["sazetak"]
    redci += ["", f"**Karta** ({' + '.join(KARTA)}) za 60 min: **{fmt_min(s['karta_60'])}** "
                  f"(cilj {fmt_min(CILJ_KARTA)}{'' if s['karta_potpuna'] else ', bez transkripcije'}). "
                  f"**Cijeli lanac** za 60 min (bez dodatnih): {fmt_min(s['ukupno_60'])}. Najveći RAM: {s['ram_vrh']} GB "
                  f"({s['ram_korak']}).", "",
              "| provjera točnosti | | |", "|---|---|---|"]
    redci += [f"| {p['provjera']} | {'✅' if p['ok'] else '❌'} | {p['opis']} |" for p in rez["provjere"]]
    return "\n".join(redci)


def pripremi_modele(model="large-v3-turbo", ispis=print):
    """Svi modeli lanca skinu se na početku, izvan mjerenja (M7.3d1): u lanac.yml se model govornika skidao
    tek nakon ~45 min posla i GitHub je vratio „HTTP 618 jwt:expired". Vrati popis grešaka (prazan = sve tu)."""
    greske = []
    sys.path.insert(0, str(SCRIPTS))
    for ime, fn in (("govornici", lambda: __import__("govornici").ensure_models()),
                    ("glazba", lambda: __import__("nastupi").ensure_model()),
                    ("whisper", lambda: None if model == "referenca"
                     else __import__("faster_whisper").download_model(model))):
        t0 = time.perf_counter()
        try:
            fn()
            ispis(f"  model {ime}: spreman ({time.perf_counter() - t0:.0f} s)", flush=True)
        except (SystemExit, Exception) as e:  # noqa: BLE001 — die() u skripti je SystemExit
            greske.append(f"{ime}: {e}")
            ispis(f"  model {ime}: NIJE skinut ({e})", flush=True)
    return greske


def izmjeri(rad, model="large-v3-turbo", do=None, ispis=print):
    rad = Path(rad)
    ref = _load(rad / "referenca.json")
    snim, proj = rad / "snimke", rad / "projekt"
    (rad / "logovi").mkdir(exist_ok=True)
    # M7.4c: CI strojevi su Intel ili AMD, a transkripcija na njima koristi drugu biblioteku (MKL/oneDNN) —
    # bez procesora u naslovu brojke dvaju pokretanja nisu usporedive
    import procesor
    rez = {"sustav": f"{platform.system()} {platform.release()}", "jezgre": os.cpu_count(), "model": model,
           "procesor": procesor.podaci().get("naziv"),
           "trajanje_epizode": ref["trajanje"], "koraci": [], "provjere": []}
    ispis("== modeli (ne broji se u vrijeme)", flush=True)
    pripremi_modele(model, ispis)           # greška se ovdje samo ispiše; korak koji treba model javi je sam
    for ime, args, opis in koraci(snim, proj, model):
        ispis(f"== {ime}: {opis}", flush=True)
        if args is None:
            transkript_iz_reference(ref, proj)
            rez["koraci"].append({"korak": ime, "opis": opis, "preskoceno": True, "ok": True})
            continue
        k = pokreni(ime, args, rad / "logovi" / f"{ime}.txt", ispis)
        k["opis"] = opis
        rez["koraci"].append(k)
        if not k["ok"] or ime == do:
            break
    gotovi = {k["korak"] for k in rez["koraci"] if k["ok"]}
    mapa = {}
    for treba, fn in (("sinkro", lambda: provjera_sinkro(proj)),
                      ("govornici", lambda: provjera_govornici(ref, proj)),
                      ("rezija_2", lambda: provjera_rezija(proj, mapa)),
                      ("nastupi", lambda: provjera_nastupi(ref, proj)),
                      ("mp3", lambda: provjera_izlaz(proj, ref["trajanje"], ref))):
        if treba not in gotovi:
            continue
        try:
            r = fn()
        except (OSError, KeyError, ValueError, TypeError) as e:   # nema datoteke / drukčiji oblik → provjera pala
            rez["provjere"].append({"provjera": treba, "ok": False, "opis": f"greška: {type(e).__name__}: {e}"})
            continue
        if treba == "govornici":
            r, mapa = r
        rez["provjere"] += r
    mj = [k for k in rez["koraci"] if not k.get("preskoceno")]
    ep = ref["trajanje"]
    karta = [k for k in mj if k["korak"] in KARTA]
    vrh = max(mj, key=lambda k: k["ram_gb"] or 0, default={"ram_gb": None, "korak": "–"})
    rez["sazetak"] = {"karta_60": round(sum(k["sekundi"] for k in karta) * 3600 / ep, 1),
                      "karta_potpuna": len(karta) == len(KARTA),
                      "ukupno_60": round(sum(k["sekundi"] for k in mj if k["korak"] not in DODATNO) * 3600 / ep, 1),
                      "ram_vrh": vrh["ram_gb"], "ram_korak": vrh["korak"]}
    rez["ok"] = all(k["ok"] for k in rez["koraci"]) and all(p["ok"] for p in rez["provjere"])
    (rad / "lanac.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    return rez


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rad", nargs="?", help="mapa iz make_epizoda_dugo.py (referenca.json + snimke/)")
    ap.add_argument("--model", default="large-v3-turbo", help="whisper model ili 'referenca' (bez whispera)")
    ap.add_argument("--do", help="stani nakon ovog koraka (npr. rezija_2)")
    ap.add_argument("--samo-modeli", action="store_true",
                    help="samo skini modele (prvi korak posla u CI-ju, dok je veza svježa) i izađi")
    a = ap.parse_args(argv)
    if a.samo_modeli:
        return 1 if pripremi_modele(a.model) else 0
    if not a.rad:
        ap.error("treba mapa RAD")
    rez = izmjeri(a.rad, a.model, a.do)
    t = tablica(rez)
    print("\n" + t)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(t + "\n")
    return 0 if rez["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
