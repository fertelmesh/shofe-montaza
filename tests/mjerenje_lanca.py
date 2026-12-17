"""M7.3: cijeli lanac podcasta na dugoj sintetskoj epizodi — vrijeme i vrh RAM-a svakog koraka.

  python tests/make_epizoda_dugo.py sve RAD --minuta 60
  python tests/mjerenje_lanca.py RAD [--model large-v3-turbo | --model referenca] [--do render]
  python tests/mjerenje_lanca.py RAD --motor whisper --usporedi parakeet     # M7.5b4c3 (lanac.yml)

Koraci su isti kao kod Marka (SKILL.md, podcast): sinkro.py → rezija.py (široki kadar) → transcribe.py →
govornici.py → nastupi.py → rezija.py (kamera prati govornika, pjesma) → analyze.py → plan.py →
render.py (16:9, SRT, poglavlja, DaVinci) → epizoda.py mp3. Dodatno (ne broji se u lanac, M7.3b): izmjena
režije (`--pjesma-kadar 12`) — koliko traje kad se kodiraju samo promijenjeni kadrovi. Svaki korak je pravi alat
u svom procesu; mjeri se ukupno vrijeme i najveća radna memorija procesa s djecom (ffmpeg). „--model referenca" preskoči whisper i upiše
transkript iz referenca.json (za sandbox bez HuggingFacea; vrijeme transkripcije tada nije izmjereno).
`--motor parakeet` transkribira Parakeetom (fp32), a `--usporedi whisper` prije toga na istom stroju izmjeri i
whisper (dodatni korak, ne broji se u lanac; njegov transkript se ocijeni, ali ne ruši posao) — brzina, RAM i točnost transkripta oba motora (WER i vremena riječi
naspram reference) u tablici „Usporedba motora" i karta za 60 min s jednim i drugim (M7.5b4c3).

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
MOTORI = ("whisper", "parakeet")
USPOREDBA = "transkripcija_"   # + motor: transkripcija drugim motorom na istom stroju (dodatno, M7.5b4c3)
NITI_GOVORNIKA = "govornici_niti"   # + N: govornici s N niti na istom stroju (dodatno, M20.1c3a)
UBRZANJE_CILJ = 2.0            # ODLUKE M7.5b4a: Parakeet zadan samo ako je ≥ 2× brži od whispera
# M18.1a: do prvog prijedloga montaže Marko čeka kartu + plan.py (plan od M17 traži poluglasove iz zvuka; s
# preuzetim velikim modelom duga snimka ide kaskadom, 5–13 s po minuti zvuka) — mjeri se uz kartu
PRIJEDLOG = KARTA + ("plan",)
POLUGLAS = ("mali", "veliki")  # veliki = `doctor.py --preuzmi poluglas` (M17), plan.py sam bira kaskadu
# M7.5b4c3c: na pravom govoru (FLEURS) „glas" je spol, a ne jedna osoba (FLEURS nema oznaku govornika) — provjere
# govornika i kamera po glasu se zapišu, ali ne ruše posao (Marko i Ivan su dvije osobe, ovdje je glas 10+ ljudi)
NAPOMENA_FLEURS = "FLEURS: glas = spol, više ljudi po glasu — ne ruši posao"


def je_fleurs(ref):
    return ref.get("govor") == "fleurs"


def je_dodatno(korak):
    return korak in DODATNO or korak.startswith((USPOREDBA, NITI_GOVORNIKA))


def transkripcija(p, motor, model):
    """(argumenti, opis) za transcribe.py; None = bez transkripcije (--model referenca)."""
    if motor == "parakeet":
        return ["transcribe.py", p, "--motor", "parakeet", "--device", "cpu"], "Parakeet TDT 0.6B v3 fp32"
    if model == "referenca":
        return None, "whisper referenca"
    return ["transcribe.py", p, "--model", model, "--device", "cpu"], f"whisper {model}"


def koraci(snim, proj, model, motor="whisper", usporedi=None, govornici_niti=None):
    s, p = str(snim), str(proj)
    # M20.1c3a: govornici s drugim brojem niti prije pravog koraka (njihov govornici.json se preimenuje)
    gn = [(f"{NITI_GOVORNIKA}{govornici_niti}", ["govornici.py", p, "--broj", "2"],
           f"govornici s {govornici_niti} niti — usporedba na istom stroju")] if govornici_niti else []
    t, t_opis = transkripcija(p, motor, model)
    usp = []
    if usporedi and usporedi != motor:
        u, u_opis = transkripcija(p, usporedi, model)
        if u:
            usp = [(USPOREDBA + usporedi, u, f"{u_opis} — usporedba na istom stroju")]
    return [
        ("sinkro", ["sinkro.py", s, "--out", p], "uskladi 3 kamere i diktafon"),
        ("rezija_1", ["rezija.py", p], "source.mp4 iz širokog kadra"),
        *usp,
        ("transkripcija", t, t_opis),
        *gn,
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


# varijable okoline za svaki korak lanca (izmjeri ih postavi; M18.1a)
ENV_KORAKA = {}

# M20.1a: retci ispisa koraka koji kažu što je korak napravio u buci (priprema zvuka, mreža, dopuna govornika) —
# ponove se u logu posla i zapišu u lanac.json (artefakt se iz sandboxa agenta ne može skinuti, log da)
NAPOMENE = ("Zvuk za prepoznavanje", "Govor u buci", "Sigurnosna mreža", "UPOZORENJE", "Motor ", "Zvuk za govornike",
            "Tihi govor u buci", "Tihi sudionik", "Kratki upadi", "Glas u buci", "Poluglas", "Kaskada",
            "Vrijeme govornika")

# koraci čiji izlazni kod nije 0 iako su napravili posao (analyze.py: „Claude, napiši teme")
DOPUSTEN_KOD = {"analiza": {0, 1}}


def pokreni(ime, args, log, ispis=print, env_dodatno=None):
    t0 = time.perf_counter()
    env = dict(os.environ, PYTHONUTF8="1", **ENV_KORAKA, **(env_dodatno or {}))
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.Popen([sys.executable, str(SCRIPTS / args[0]), *args[1:]], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        ram = VrhRAM(p.pid)
        zadnji, faze, napomene = [], None, []
        for line in p.stdout:
            f.write(line)
            zadnji = (zadnji + [line.rstrip()])[-12:]
            if line.startswith("Vrijeme rendera:"):
                faze = faze_iz_ispisa(line)
            if line.startswith(NAPOMENE) and len(napomene) < 12:
                napomene.append(line.strip()[:300])
        p.wait()
    sek = time.perf_counter() - t0
    vrh = ram.zaustavi()
    ok = p.returncode in DOPUSTEN_KOD.get(ime, {0})
    ispis(f"   {ime}: {sek:.1f} s, RAM {vrh} GB, kod {p.returncode}", flush=True)
    for n in napomene:
        ispis(f"   | {n}", flush=True)
    if not ok:
        ispis("   " + "\n   ".join(zadnji), flush=True)
    k = {"korak": ime, "sekundi": round(sek, 1), "ram_gb": vrh, "kod": p.returncode, "ok": ok,
         "kraj_ispisa": zadnji[-6:]}
    if faze:
        k["faze"] = faze
    if napomene:
        k["napomene"] = napomene
    return k


def faze_transkripcije(path, ukupno_s):
    """M20.1a: gdje ide vrijeme transkripcije (obrada u transcript.json) → {faza: s}; „ostalo" = vrijeme koraka
    (štoperica lanca) bez izmjerenih faza (pokretanje Pythona, uvoz biblioteka, spremanje). None bez obrade."""
    try:
        o = _load(path).get("obrada") or {}
    except (OSError, ValueError):
        return None
    if not o:
        return None
    pr = o.get("priprema_zvuka") or {}
    mr = o.get("mreza") or {}
    faze = {"zvuk (ffmpeg)": pr.get("ucitavanje_s"), "priprema (tutnjava, filtar)": pr.get("sekundi"),
            "čišćenje buke": pr.get("ciscenje_s"), "VAD": o.get("vad_s")}
    if o.get("motor") == "parakeet":
        faze.update({"Parakeet učitavanje": o.get("ucitavanje_s"), "Parakeet": o.get("parakeet_s"),
                     "mreža: whisper učitavanje": mr.get("ucitavanje_s"), "mreža: whisper": mr.get("whisper_s"),
                     "mreža: popravak rupa": mr.get("popravak_s")})
    else:
        sek = o.get("sekundi")
        faze["whisper"] = None if sek is None else max(0.0, sek - (o.get("vad_s") or 0.0))
        faze["drugi slušatelj"] = (o.get("drugi_slusatelj") or {}).get("sekundi")
    faze = {k: round(float(v), 1) for k, v in faze.items() if isinstance(v, (int, float)) and v > 0}
    if not faze:
        return None
    if ukupno_s:
        faze["ostalo"] = round(max(0.0, ukupno_s - sum(faze.values())), 1)
    return faze


def parakeet_faze_txt(path):
    """M20.1c1: redak loga — vrijeme Parakeeta fp32 po dijelovima modela (značajke, koder, dekoder i poziva
    dekodera); None bez zapisa (int8, whisper)."""
    try:
        f = (_load(path).get("obrada") or {}).get("parakeet_faze")
    except (OSError, ValueError):
        return None
    if not f or not f.get("dekoder_poziva"):
        return None
    ms = f["dekoder_s"] * 1000 / f["dekoder_poziva"]
    return (f"Parakeet po dijelovima: značajke {f['znacajke_s']:.0f} s, koder {f['koder_s']:.0f} s, dekoder "
            f"{f['dekoder_s']:.0f} s ({f['dekoder_poziva']} poziva, {ms:.2f} ms) · niti {f.get('niti')} / dekoder "
            f"{f.get('dek_niti')}" + (" · cjevovod" if f.get("cjevovod") else ""))


def ciscenje_txt(path):
    """M21.1b5: redak loga — čime je put „govor u buci” čistio zvuk transkripcije (model / spektralno) i, za dugu
    snimku, proba brzine (s po minuti zvuka, procjena prema granici); None bez puta u buci."""
    try:
        pr = ((_load(path).get("obrada") or {}).get("priprema_zvuka")) or {}
    except (OSError, ValueError):
        return None
    n = pr.get("u_buci")
    if not n:
        return None
    t = "čišćenje buke: " + (f"model {n['model']}" if n.get("model") else "spektralno oduzimanje")
    if n.get("mijes"):
        t += f" + {n['mijes'] * 100:.0f} % izvornog"
    p = pr.get("ciscenje_procjena")
    if p:
        t += (f" · proba {p['s_po_min']:.1f} s / min zvuka ({p.get('niti')} niti, {p.get('proba_s')} s): procjena "
              f"{p['procjena_s'] / 60:.1f} min, granica {p['granica_s'] / 60:.1f} min → {'da' if p['ok'] else 'ne'}")
    if pr.get("ciscenje_s") is not None:
        t += f" · čišćenje {pr['ciscenje_s']:.0f} s"
    return t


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


def rijeci_reference(ref, poc=0.0):
    """Riječi poznatog teksta s vremenom (vrijeme epizode = diktafon − poc), ravnomjerno po slovima u rečenici."""
    words = []
    for r in ref["recenice"]:
        toks = r["t"].split()
        a0, a1 = r["s"] - poc + 0.05, r["e"] - poc - 0.08
        tot, acc = sum(len(x) for x in toks) or 1, 0
        for x in toks:
            s = a0 + (a1 - a0) * acc / tot
            acc += len(x)
            words.append({"w": x, "s": round(s, 3), "e": round(a0 + (a1 - a0) * acc / tot - 0.02, 3), "p": 0.95})
    return words


def transkript_iz_reference(ref, proj):
    """transcript.json iz poznatog teksta (vrijeme epizode = diktafon − pocetak), riječi ravnomjerno."""
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    words = rijeci_reference(ref, poc)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "referenca", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ provjere točnosti
def ocjena_transkripta(ref, proj, datoteka="transcript.json"):
    """WER i vremena riječi naspram reference (isto kao mjerenje_transkripcije.py; vrijeme epizode = diktafon −
    pocetak). Sintetski govor (espeak) nije pravi hrvatski — točnost motora presuđuje FLEURS u `motori`, ovdje
    se vidi da transkript na dugoj snimci nije pokvaren (ispuštene rečenice, vremena za govornike i rezove)."""
    import mjerenje_transkripcije as MT
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    rec = [dict(r, s=r["s"] - poc, e=r["e"] - poc) for r in ref["recenice"]]
    o = MT.ocijeni(rec, _load(proj / datoteka)["words"])
    return {k: o[k] for k in ("wer", "wer_bez_kvacica", "vremena", "ispustene", "rijeci_ref", "rijeci")}


def provjera_transkripta(ime, o):
    import mjerenje_transkripcije as MT
    greske = []
    if o["wer"] > MT.WER_NAJVISE:
        greske.append(f"WER iznad {MT.WER_NAJVISE:.0%}")
    if o["vremena"] < MT.VREMENA_BAREM:
        greske.append(f"vremena ispod {MT.VREMENA_BAREM:.0%}")
    if o["ispustene"] > MT.ISPUSTENE_NAJVISE:
        greske.append(f"ispuštenih rečenica iznad {MT.ISPUSTENE_NAJVISE:.0%}")
    return {"provjera": ime, "ok": not greske,
            "opis": f"WER {o['wer']:.1%}, vremena riječi {o['vremena']:.0%}, ispuštene rečenice {o['ispustene']:.1%}"
                    + (f" — {'; '.join(greske)}" if greske else "")}


def istina_kamera(ref):
    """{ime: {pomak, brzina, od, do}}: iz reference (M14.2, kamere u autu) ili stalni pomaci ED.KAMERE."""
    if ref and ref.get("kamere"):
        return ref["kamere"]
    return {ime: {"pomak": k["pomak"], "brzina": 1.0} for ime, k in ED.KAMERE.items()}


def pogreska_ms(e, ist):
    """Najveća pogreška vremena u datoteci kamere (ms) na rubovima dijela koji kamera snima (pravac → najveća
    je na jednom od rubova): (t − p̂)·b̂ − (t − p)·b."""
    p, b = float(ist["pomak"]), float(ist.get("brzina", 1.0))
    p_, b_ = float(e["pomak"]), float(e.get("brzina", 1.0))
    a = max(float(e.get("od", p)), p)
    z = float(e.get("do", a + 60.0))
    return max(abs((t - p_) * b_ - (t - p) * b) for t in (a, z)) * 1000


def provjera_sinkro(proj, ref=None):
    izv = {e["ime"]: e for e in _load(proj / "sinkro.json")["izvori"]}
    auto = bool(ref and ref.get("kamere"))
    out = []
    for ime, k in istina_kamera(ref).items():
        e = izv.get(ime)
        got = None if not e or not e.get("pronaden", True) else float(e["pomak"])
        ok = got is not None and abs(got - k["pomak"]) <= SINKRO_TOL
        opis = f"pomak {got if got is None else round(got, 3)} s (točno {k['pomak']})"
        p = {"provjera": f"sinkro {ime}", "ok": ok, "opis": opis}
        if auto and got is not None:
            ppm = (float(e.get("brzina", 1.0)) - 1) * 1e6
            ppm_ist = (float(k["brzina"]) - 1) * 1e6
            ms = pogreska_ms(e, k)
            p["ok"] = ok and ms <= KADAR_MS
            p["pogreska_ms"] = round(ms, 1)
            p["opis"] = (f"{opis}, drift {ppm:+.0f} ppm (točno {ppm_ist:+.0f}), najviše {ms:.1f} ms "
                         f"(cilj ≤ {KADAR_MS:.0f} ms), sigurnost {e.get('sigurnost', '?')}")
        out.append(p)
    return out


# ------------------------------------------------------------------ M14.2: isti auto do kraja lanca
KADAR_MS = 1000 / 30       # sinkronizacija: najviše jedan kadar (M14.1)
AV_CILJ_MS = 45.0          # slika naspram zvuka u gotovom videu (ITU-R BT.1359: zvuk ispred slike primjetan od ~45 ms)
POGLAVLJE_OKVIR = (-0.1, 1.1)  # s: početak teme u gotovom videu − vrijeme poglavlja (cijele sekunde, prema dolje);
                               # početak teme = bljesak (sredina prve rečenice) − zadržani govor od početka teme do
                               # oznake; ±0,1 s = sličica i slika − zvuk
KAMERA_TUDJA_NAJVISE = 0.10    # udio rečenica u kojima se vidi krupni kadar onoga tko NE govori
GLAS_KAMERE = {"MVI_0001.MP4": 1, "VID_ivan.mp4": 2}


def upisi_teme(ref, proj):
    """Teme iz reference (vrijeme diktafona) u analiza.json (vrijeme source.mp4) — kao što ih Claude upiše u
    koraku 5 (SKILL.md). Vrati broj tema."""
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    ap = proj / "analiza.json"
    an = _load(ap) if ap.exists() else {}
    an["teme"] = [{"od": round(max(0.0, t["od"] - poc), 3), "do": round(t["do"] - poc, 3), "naslov": t["naslov"],
                   "sazetak": t.get("sazetak", "")} for t in ref["teme"]]
    ap.write_text(json.dumps(an, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(an["teme"])


def potvrdi_pokusaje(proj):
    """Kao Claude u koraku 7 (SKILL.md: „provjeri svaku auto oznaku"): u referenci nema ponovljenih rečenica, pa se
    odsječci koje je plan.py označio kao ponovljeni pokušaj vrate (sintetske rečenice istog kalupa — „Kolegica s
    posla … na sajmu u Popovači" — izgledaju kao ponovljeni početak). Vrati broj vraćenih."""
    ep = proj / "edit.json"
    ed = _load(ep)
    n = 0
    for o in ed.get("odsjecci") or []:
        if not o.get("zadrzi", True) and "ponovljeno" in (o.get("napomena") or ""):
            o["zadrzi"] = True
            o.pop("napomena", None)
            n += 1
    ep.write_text(json.dumps(ed, ensure_ascii=False, indent=1), encoding="utf-8")
    return n


def _rezovi(proj, verzija=1):
    sys.path.insert(0, str(SCRIPTS))
    import render
    ev = proj / "verzije" / f"edit_v{verzija}.json"
    edit = _load(ev if ev.exists() else proj / "edit.json")
    pj = _load(proj / "project.json")
    words = _load(proj / "transcript.json")["words"]
    cuts, _, _ = render.build_cuts(words, edit, render.resolve_style(edit), pj["fps"], pj["duration"])
    return cuts, float(edit.get("brzina") or 1.0)


def zadrzano(proj, parovi, verzija=1):
    """[(a, b)] u vremenu izvora → koliko je od [a, b) ostalo u gotovom videu (s). Početak teme u gotovom videu
    = bljesak oznake − zadržano od početka teme do oznake (prva riječ teme može biti iza prvog glasa)."""
    cuts, brzina = _rezovi(proj, verzija)
    return [sum(max(0.0, min(b, c["b"]) - max(a, c["a"])) for c in cuts) / brzina for a, b in parovi]


def _mmss(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def najava_pjesme(ref, proj, teme, verzija=1):
    """Brojevi tema koje počinju prije pjesme, a do pjesme im ostane < 10 s zadržanog govora (YouTube minimum
    poglavlja): to je najava pjesme i ide u njezino poglavlje (epizoda.slozi)."""
    sys.path.insert(0, str(SCRIPTS))
    import epizoda
    p = ref.get("pjesma")
    if not p:
        return set()
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    kandidati = [o for o in teme if o.get("od", o["t"]) < p["od"]]
    zad = zadrzano(proj, [(o.get("od", o["t"]) - poc, p["od"] - poc) for o in kandidati], verzija)
    return {o["tema"] for o, z in zip(kandidati, zad)
            if z < epizoda.MIN_POGLAVLJE and not any(t["od"] >= o.get("od", o["t"]) + 1e-3 and t["od"] < p["od"]
                                                     for t in ref.get("teme") or [])}


def _mmss1(t):
    m, s = divmod(max(0.0, t), 60)
    return f"{int(m)}:{s:04.1f}"


def zasto_izrezano(proj, t, poc=0.0, verzija=1, oko=1.5):
    """Izrezana oznaka (vrijeme izvora t): što je oko nje u planu i rezovima — riječi transkripta, odsječci
    edit.json (zadrži / izbačen s napomenom), pjesme, izrezi i najbliži rezovi rendera. Vremena na crti diktafona
    (+ poc), kao oznaka. Samo za ispis: CI artefakt nije uvijek dostupan, pa uzrok mora biti u logu."""
    ev = proj / "verzije" / f"edit_v{verzija}.json"
    edit = _load(ev if ev.exists() else proj / "edit.json")
    words = _load(proj / "transcript.json")["words"]
    d = lambda x: _mmss1(float(x) + poc)   # noqa: E731
    dijelovi = []
    blizu = [w for w in words if t - oko <= (w["s"] + w["e"]) / 2 <= t + oko]
    dijelovi.append(f"riječi ±{oko:g} s: {len(blizu)}"
                    + (f" „{' '.join(w['w'] for w in blizu[:8])}{' …' if len(blizu) > 8 else ''}“" if blizu else ""))
    segs = [s for s in edit.get("odsjecci") or [] if s["od"] - 0.5 <= t <= s["do"] + 0.5]
    if segs:
        dijelovi += [f"odsječak #{s.get('id')} {d(s['od'])}–{d(s['do'])} "
                     + ("zadržan" if s.get("zadrzi", True) else f"izbačen ({s.get('napomena') or 'bez napomene'})")
                     + (f", izbaci {' '.join(s['izbaci'])}" if s.get("izbaci") else "")
                     for s in segs]
    else:
        prije = max((s for s in edit.get("odsjecci") or [] if s["do"] < t), key=lambda s: s["do"], default=None)
        poslije = min((s for s in edit.get("odsjecci") or [] if s["od"] > t), key=lambda s: s["od"], default=None)
        dijelovi.append("nijedan odsječak (prethodni do " + (d(prije["do"]) if prije else "–")
                        + ", sljedeći od " + (d(poslije["od"]) if poslije else "–") + ")")
    dijelovi += [f"pjesma {n.get('id')} {d(n['od'])}–{d(n['do'])}{'' if n.get('zadrzi', True) else ' izbačena'}"
                 for n in edit.get("nastupi") or [] if n["od"] - 30 <= t <= n["do"] + 30]
    dijelovi += [f"izrez {d(r['od'])}–{d(r['do'])}" for r in edit.get("izrezi") or []
                 if r["od"] - 1 <= t <= r["do"] + 1]
    cuts, _ = _rezovi(proj, verzija)
    pr = max((c for c in cuts if c["a"] <= t), key=lambda c: c["a"], default=None)
    sl = min((c for c in cuts if c["a"] > t), key=lambda c: c["a"], default=None)
    dijelovi.append("rez prije " + (f"{d(pr['a'])}–{d(pr['b'])}" if pr else "–")
                    + ", sljedeći od " + (d(sl["a"]) if sl else "–"))
    return "; ".join(dijelovi)


def u_gotovom_videu(proj, ts, verzija=1):
    """Vrijeme izvora (source.mp4) → vrijeme u reel_vN.mp4 po rezovima rendera; None = izrezano. Služi samo da
    se bljesak u gotovom videu poveže sa svojom oznakom — mjeri se bljesak naspram tona, ne ovo preslikavanje."""
    cuts, brzina = _rezovi(proj, verzija)
    out = []
    for t in ts:
        c = next((c for c in cuts if c["a"] <= t < c["b"]), None)
        out.append(None if c is None else (c["o"] + t - c["a"]) / brzina)
    return out


def bljeskovi(video, prag=200.0):
    """Početci bijelih sličica (s) u videu: srednja svjetlina malog sivog kadra > prag."""
    import numpy as np
    w, h = 32, 18
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    a, _, b = r.stdout.strip().partition("/")
    fps = float(a) / float(b or 1)
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-an", "-vf", f"scale={w}:{h}:flags=area,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    y = np.frombuffer(p.stdout, np.uint8)
    n = len(y) // (w * h)
    sv = y[: n * w * h].reshape(n, w * h).mean(axis=1)
    svijetlo = sv > prag
    poc = [i for i in range(n) if svijetlo[i] and (i == 0 or not svijetlo[i - 1])]
    return [round(i / fps, 4) for i in poc], fps


TON_POJAS = (1000.0, 7000.0)   # Hz: pojas oko tona oznake (3 kHz) za udio tona u snazi
TON_NAJMANJE_S = 0.04         # ton oznake traje 80 ms; kraći skok udjela nije ton


def tonovi(video, hz=None, sr=16000, blok_s=60.0):
    """Početci tona oznake (s) u zvuku videa: udio uskog pojasa oko `hz` u snazi (prozor 10 ms) prijeđe 0,5.
    M20.1b: snaga se mjeri u pojasu TON_POJAS oko tona — tutnjava auta (većinom ispod 300 Hz) u bučnom diktafonu
    inače nadjača ton od 3 kHz koji se jasno čuje (10 dB: 2 od 4 tona, 0 dB: nijedan). Ton mora trajati barem
    TON_NAJMANJE_S."""
    import numpy as np
    import mjerenje_sinkro as MS
    hz = hz or ED.TON_HZ
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True)
    x = np.frombuffer(p.stdout, np.float32)
    if sr == MS.SR and len(x):
        x = MS.pojas(x, *TON_POJAS)
    x = x.astype(np.float64)
    L = int(0.010 * sr)
    out = []
    zadnji = -1.0
    blok, rub = int(blok_s * sr), sr
    for a in range(0, len(x), blok):
        lo, hi = max(0, a - rub), min(len(x), a + blok + rub)
        seg = x[lo:hi]
        t = np.arange(lo, hi) / sr
        z = seg * np.exp(-2j * np.pi * hz * t)
        k = np.ones(L) / L
        usko = np.abs(np.convolve(z, k, mode="same")) ** 2 * 2
        sve = np.convolve(seg ** 2, k, mode="same") + 1e-12
        omjer = usko / sve
        da = (omjer > 0.5) & (sve > 1e-5)
        idx = np.flatnonzero(da[1:] & ~da[:-1]) + 1
        # M20.1b1: ton traje ED.TON_S (80 ms); kratki skok udjela u govoru (formant / sibilant oko 3 kHz u pojasu
        # 1–7 kHz) nije ton — a da se broji, 0,5 s iza njega pravi ton se ne bi vidio (lanac: slika − zvuk 162 ms)
        kraj = np.flatnonzero(da[:-1] & ~da[1:]) + 1
        idx = [i for i in idx if (kraj[np.searchsorted(kraj, i)] if np.searchsorted(kraj, i) < len(kraj) else len(da))
               - i >= TON_NAJMANJE_S * sr]
        for i in idx:
            ts = (lo + i) / sr
            if a / sr <= ts < (a + blok) / sr and ts - zadnji > 0.5:
                out.append(round(float(ts), 4))
                zadnji = ts
    return out


def parovi(bl, to, najvise=0.5):
    """Bljesak ↔ najbliži ton (≤ 0,5 s) → [(bljesak, ton)]."""
    out = []
    for b in bl:
        t = min(to, key=lambda x: abs(x - b), default=None)
        if t is not None and abs(t - b) <= najvise:
            out.append((b, t))
    return out


def poglavlja_txt(path):
    """reel_vN.poglavlja.txt → [(sekunde, naslov)]."""
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        vr, _, nasl = line.strip().partition(" ")
        if not vr:
            continue
        d = [int(x) for x in vr.split(":")]
        sek = d[-1] + 60 * d[-2] + (3600 * d[-3] if len(d) > 2 else 0)
        out.append((sek, nasl.strip()))
    return out


def provjera_oznake(ref, proj):
    """Gotov video (reel_v1.mp4): svaka oznaka iz reference = bljesak u slici + ton u zvuku. Slika naspram zvuka
    (ms; cilj ≤ 45 ms) i poglavlja: „Tema n" = početak teme n u gotovom videu (bljesak u prvoj rečenici teme
    minus zadržani govor do njega), zaokružen na sekundu prema dolje."""
    video = proj / "reel_v1.mp4"
    bl, fps = bljeskovi(video)
    to = tonovi(video)
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    oz = ref["oznake"]
    ocek = u_gotovom_videu(proj, [o["t"] - poc for o in oz])
    nadeno, av, izrezane, koje, zasto = {}, [], 0, [], []
    for o, p in zip(oz, ocek):
        if p is None:
            izrezane += 1
            koje.append(f"{'Tema ' + str(o['tema']) if o.get('tema') else 'sredina'} {_mmss(o['t'])}")
            try:
                zasto.append(f"{koje[-1]}: {zasto_izrezano(proj, o['t'] - poc, poc)}")
            except (OSError, KeyError, ValueError, TypeError) as e:
                zasto.append(f"{koje[-1]}: {type(e).__name__}: {e}")
            continue
        b = min(bl, key=lambda x: abs(x - p), default=None)
        if b is None or abs(b - p) > 1.0:
            continue
        t = min(to, key=lambda x: abs(x - b), default=None)
        if t is None or abs(t - b) > 0.5:
            continue
        nadeno[o["t"]] = b
        av.append((b - t) * 1000)
    n_ocek = len(oz) - izrezane
    najvise = max((abs(v) for v in av), default=None)
    ok = izrezane == 0 and len(av) == n_ocek and najvise is not None and najvise <= AV_CILJ_MS
    sred = sum(av) / len(av) if av else 0.0
    for z in zasto:   # uzrok izrezane oznake ide u log (artefakt CI-ja nije uvijek dostupan)
        print(f"   izrezana oznaka {z}", flush=True)
    rez = [{"provjera": "slika = zvuk (bljesak/ton)", "ok": ok, "av_ms": [round(v, 1) for v in av],
            "izrezane": zasto,
            "opis": f"{len(av)}/{len(oz)} oznaka u gotovom videu"
                    + (f" ({izrezane} izrezano s govorom: {', '.join(koje)})" if izrezane else "")
                    + f"; slika − zvuk " + (f"prosjek {sred:+.0f} ms, najviše {najvise:.0f} ms "
                                            f"(cilj ≤ {AV_CILJ_MS:.0f} ms, {fps:g} sl/s)" if av else "—")}]
    txt = proj / "reel_v1.poglavlja.txt"
    if not txt.exists():
        return rez + [{"provjera": "poglavlja na početku teme", "ok": False, "opis": "nema reel_v1.poglavlja.txt"}]
    lista = poglavlja_txt(txt)
    ch = {nasl: t for t, nasl in lista}
    teme = [o for o in oz if o.get("tema")]
    do_oznake = zadrzano(proj, [(o.get("od", o["t"]) - poc, o["t"] - poc) for o in teme])
    najave = najava_pjesme(ref, proj, teme)
    pj_ch = next((t for t, nasl in lista if nasl.startswith(("Pjesma", "Nastup benda"))), None)
    redci, losi = [], []
    for o, z in zip(teme, do_oznake):
        nasl = f"Tema {o['tema']}"
        c, b = ch.get(nasl), nadeno.get(o["t"])
        if o["tema"] in najave:
            # tema počinje kratko prije pjesme (< 10 s zadržanog govora): najava je u poglavlju pjesme, koje mora
            # početi na početku teme; „Tema n" je iza pjesme (epizoda.slozi, M14.2b2)
            if c is None or pj_ch is None or c <= pj_ch:
                losi.append(f"{nasl} (najava pjesme): " + ("nema poglavlja pjesme" if pj_ch is None else
                                                           "nema poglavlja iza pjesme"))
                continue
            c = pj_ch
        if c is None or b is None:
            losi.append(f"{nasl}: {'nema poglavlja' if c is None else 'nema bljeska'}")
            continue
        d = b - z - c
        redci.append(round(d, 2))
        if o["tema"] == 1:
            if c != 0:
                losi.append(f"{nasl} na {c} s (mora 00:00)")
        elif not POGLAVLJE_OKVIR[0] <= d <= POGLAVLJE_OKVIR[1]:
            losi.append(f"{nasl}: početak teme {d:+.2f} s od poglavlja")
    pj = [nasl for nasl in ch if nasl.startswith(("Pjesma", "Nastup benda"))]
    if ref.get("pjesma") and not pj:
        losi.append("nema poglavlja pjesme")
    rez.append({"provjera": "poglavlja na početku teme", "ok": not losi, "razmak_s": redci,
                "opis": f"{len(ch)} poglavlja ({len(teme)} tema, {len(pj)} pjesma); početak teme iza poglavlja "
                        + (f"{min(redci):.2f}–{max(redci):.2f} s" if redci else "—")
                        + f" (dopušteno {POGLAVLJE_OKVIR[0]:g}–{POGLAVLJE_OKVIR[1]:g} s)"
                        + (f" — {'; '.join(losi)}" if losi else "")})
    return rez


def provjera_kamera_govornik(ref, proj, fleurs=False):
    """Rez kamere prati govornika: za svaku rečenicu ≥ 1,5 s izvan pjesme, kadar programa u njezinoj sredini —
    krupni kadar onoga tko govori, široki, ili krupni kadar DRUGOGA (greška)."""
    rz = _load(proj / "rezija.json")
    poc = float(rz.get("pocetak", 0.0))
    shots = rz.get("kadrovi") or []
    p = ref.get("pjesma") or {}
    broj = {"svoja": 0, "siroki": 0, "tudja": 0, "ostalo": 0}
    for r in ref["recenice"]:
        if r["e"] - r["s"] < 1.5 or (p and p["od"] - 1 <= r["s"] <= p["do"] + 1):
            continue
        m = (r["s"] + r["e"]) / 2 - poc
        sh = next((x for x in shots if x["od"] <= m < x["do"]), None)
        if not sh:
            continue
        glas = GLAS_KAMERE.get(sh.get("kamera"))
        if sh.get("uloga") == "siroki":
            broj["siroki"] += 1
        elif glas == r["govornik"]:
            broj["svoja"] += 1
        elif glas is not None:
            broj["tudja"] += 1
        else:
            broj["ostalo"] += 1
    n = sum(broj.values()) or 1
    ud = {k: v / n for k, v in broj.items()}
    pr = {"provjera": "kamera prati govornika", "ok": ud["tudja"] <= KAMERA_TUDJA_NAJVISE,
          "udio": {k: round(v, 3) for k, v in ud.items()},
          "opis": f"{n} rečenica: svoj krupni {ud['svoja']:.0%}, široki {ud['siroki']:.0%}, tuđi krupni {ud['tudja']:.0%}"
                  f" (najviše {KAMERA_TUDJA_NAJVISE:.0%})" + (f", ostalo {ud['ostalo']:.0%}" if broj["ostalo"] else "")}
    if fleurs:
        pr.update(informativno=True, napomena=NAPOMENA_FLEURS)
    return [pr]


def govornik_po_recenici(ref, proj, datoteka="govornici.json"):
    """Udio rečenica kojima je govornici.py dao pravog govornika (G-id → glas po većini)."""
    g = _load(proj / datoteka)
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
    p = {"provjera": "govornici", "ok": udio >= GOVORNIK_CILJ and n == 2, "udio": round(udio, 3),
         "opis": f"{n} govornika, točan u {udio:.0%} rečenica (cilj {GOVORNIK_CILJ:.0%})"}
    if je_fleurs(ref):
        p.update(informativno=True, napomena=NAPOMENA_FLEURS)
    return [p], mapa


def provjera_rezija(proj, mapa, fleurs=False):
    """Uloge kamera: široka = siroki, MVI = krupni Marka (glas 1), mobitel = krupni Ivana (glas 2)."""
    uloge = {k["ime"]: k for k in _load(proj / "rezija.json").get("kamere", [])}
    ocek = {"GOPR0001.MP4": ("siroki", None), "MVI_0001.MP4": ("krupni", 1), "VID_ivan.mp4": ("krupni", 2)}
    out = []
    for ime, (uloga, glas) in ocek.items():
        k = uloge.get(ime, {})
        ok = k.get("uloga") == uloga and (glas is None or mapa.get(k.get("govornik")) == glas)
        out.append({"provjera": f"rezija {ime}", "ok": ok, "opis": f"{k.get('uloga')} {k.get('govornik') or ''}".strip()})
        if fleurs and glas is not None:      # krupni kadar „glasa" ovisi o govornicima (glas = spol na FLEURS-u)
            out[-1].update(informativno=True, napomena=NAPOMENA_FLEURS)
    return out


def provjera_nastupi(ref, proj):
    poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    p = ref["pjesma"]
    a, b = p["od"] - poc, p["sviranje_do"] - poc
    pj = [n for n in _load(proj / "nastupi.json").get("nastupi", []) if not n.get("odbijeno")]
    pre = max((min(b, float(n["do"])) - max(a, float(n["od"])) for n in pj), default=0.0) / (b - a)
    return [{"provjera": "nastupi", "ok": len(pj) == 1 and pre >= PJESMA_PREKLOP,
             "opis": f"{len(pj)} pjesma/e, pokriva {pre:.0%} prave pjesme"}]


def provjera_puta_u_buci(ref, proj, gotovi):
    """M20.1b5: s bučnim diktafonom (PR lanac, 10 dB) svaki korak karte koji sluša zvuk mora ići putem „govor u buci”
    (filtar niskih + čišćenje stalne buke) — inače bi regresija (prag tutnjave, prekidač, drugi ulaz) samo tiho
    podigla WER i srušila pjesmu tek ponekad. S čistim diktafonom isto se zapiše, ali informativno (put u buci tada
    ne smije biti uključen, no espeak / FLEURS u tišini to ne jamče jednako na svakom procesoru)."""
    stanja = {}
    if "transkripcija" in gotovi and (proj / "transcript.json").exists():
        o = _load(proj / "transcript.json").get("obrada")
        if o:                       # bez obrade = transkript iz reference (`--model referenca`), nema što provjeriti
            pr = o.get("priprema_zvuka") or {}
            stanja["transkripcija"] = (bool(pr.get("filtar_hz") and pr.get("u_buci")), pr.get("tutnjava_db"))
    if "govornici" in gotovi and (proj / "govornici.json").exists():
        pr = (_load(proj / "govornici.json").get("postavke") or {}).get("priprema") or {}
        stanja["govornici"] = (bool(pr.get("filtar_hz")), pr.get("tutnjava_db"))
    if "nastupi" in gotovi and (proj / "nastupi.json").exists():
        pr = _load(proj / "nastupi.json").get("priprema") or {}
        stanja["nastupi"] = (bool(pr.get("filtar_hz")), pr.get("tutnjava_db"))
    if not stanja:
        return []
    bucno = bool(ref.get("diktafon_buka"))
    opis = ", ".join(f"{k} {'da' if u else 'ne'}" + (f" (tutnjava +{t:.0f} dB)" if isinstance(t, (int, float)) else "")
                     for k, (u, t) in stanja.items())
    if bucno:
        return [{"provjera": "put „govor u buci”", "ok": all(u for u, _ in stanja.values()), "opis": opis}]
    return [{"provjera": "put „govor u buci” (čist diktafon)", "ok": not any(u for u, _ in stanja.values()),
             "opis": opis, "informativno": True, "napomena": "samo zapis, ne ruši posao"}]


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
             f"{rez.get('motor_opis') or 'whisper ' + rez['model']}"
             + (f", **diktafon u buci {rez['diktafon_buka']['snr_db']:g} dB**" if rez.get("diktafon_buka") else ""), "",
             "| korak | što | vrijeme | × stvarno vrijeme | za 60 min | RAM vrh |", "|---|---|---|---|---|---|"]
    for k in rez["koraci"]:
        if k.get("preskoceno"):
            redci.append(f"| {k['korak']} | {k['opis']} | (nije mjereno) | | | |")
            continue
        x = ep / k["sekundi"] if k["sekundi"] else 0
        dod = " (dodatno)" if je_dodatno(k["korak"]) else ""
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
                  f"({s['ram_korak']}).", ""]
    if s.get("prijedlog_60") is not None:
        redci[-1:-1] = ["", f"**Do prvog prijedloga montaže** (karta + plan) za 60 min: **{fmt_min(s['prijedlog_60'])}**"
                        f"{'' if s.get('prijedlog_potpun') else ' (nepotpuno)'} — poluglas: {rez.get('poluglas', 'mali')}."
                        + (f" S učitavanjem modela transkripcije jednom ({s['ucitavanja_s']:.0f} s, ne raste s "
                           f"duljinom): {fmt_min(s['prijedlog_60_ucitavanja'])}."
                           if s.get("prijedlog_60_ucitavanja") is not None else "")]
    pg = opis_poluglasova(rez.get("poluglasovi"), ep)
    if pg:
        redci[-1:-1] = ["", pg]
    kz = opis_karte_zapisane(rez)
    if kz:
        redci[-1:-1] = ["", kz]
    redci += tablica_motora(rez)
    ng = opis_niti_govornika(rez.get("niti_govornika"))
    if ng:
        redci += [ng, ""]
    for mpd in (rez.get("mreza_po_dijelovima") or {}).values():
        o = opis_mreze_po_dijelovima(mpd)
        if o:
            redci += [o, ""]
    redci += ["| provjera točnosti | | |", "|---|---|---|"]
    redci += [f"| {p['provjera']} | {'✅' if p['ok'] else '⚠️' if p.get('informativno') else '❌'} | {p['opis']}"
              f"{' (' + p.get('napomena', 'usporedba, ne ruši posao') + ')' if p.get('informativno') else ''} |"
              for p in rez["provjere"]]
    return "\n".join(redci)


def opis_karte_zapisane(rez):
    """M18.1c: karta po zapisima u projektu (što plan.py oduzima od cilja) prema izmjerenoj štopericom."""
    z = rez.get("karta_zapisano_s")
    izm = sum(k["sekundi"] for k in rez.get("koraci") or [] if k.get("korak") in KARTA and k.get("sekundi")
              and not k.get("preskoceno"))
    if z is None or not izm:
        return None
    return (f"**Karta po zapisima u projektu** (granica kaskade): {fmt_min(z)} — izmjereno {fmt_min(izm)} "
            f"(razlika {z - izm:+.1f} s).")


def opis_mreze(mr):
    """Redak o sigurnosnoj mreži Parakeeta (obrada.mreza) ili None."""
    if not mr:
        return None
    return (f"Sigurnosna mreža Parakeeta: whisperu {mr.get('dijelova', 0)} od {mr.get('od', 0)} dijelova"
            + (f" ({', '.join(f'{k} {v}' for k, v in mr['razlozi'].items())})" if mr.get("razlozi") else "")
            + f", dopunjeno {mr.get('zamijenjeno', 0)}"
            + (f"; popravak rupa {mr['popravak'].get('rupa', 0)}, +{mr['popravak'].get('rijeci', 0)} riječi"
               if mr.get("popravak") else "") + ".")


def tablica_motora(rez):
    """Usporedba motora na istom stroju (M7.5b4c3): samo kad je izmjeren i drugi motor. Samo jedan motor: redak o
    sigurnosnoj mreži Parakeeta (M20.1a), ako ju je bilo."""
    tr = rez["sazetak"].get("transkripcija") or {}
    if len(tr) < 2:
        mr = opis_mreze((tr.get("parakeet") or {}).get("mreza"))
        return [mr, ""] if mr else []
    pc = lambda x: "–" if x is None else f"{100 * x:.1f} %".replace(".", ",")   # noqa: E731
    fleurs = rez.get("govor") == "fleurs"
    redci = [f"| motor | vrijeme | × stvarno vrijeme | za 60 min | RAM vrh | WER ({'pravi govor, FLEURS' if fleurs else 'sintetski govor'}) "
             "| ispuštene rečenice | vremena riječi | karta za 60 min |", "|---|---|---|---|---|---|---|---|---|"]
    for m, t in tr.items():
        redci.append(f"| {m} | {fmt_min(t['sekundi'])} | {t['x']:.1f}× | {fmt_min(t['za_60'])} | "
                     f"{'–' if t['ram_gb'] is None else str(t['ram_gb']).replace('.', ',') + ' GB'} | {pc(t.get('wer'))} | "
                     f"{pc(t.get('ispustene'))} | {pc(t.get('vremena'))} | {fmt_min(t.get('karta_60'))} |")
    s = rez["sazetak"]
    mr = opis_mreze((tr.get("parakeet") or {}).get("mreza"))
    if mr:
        redci += ["", mr]
    if s.get("ubrzanje"):
        da = s["ubrzanje"] >= UBRZANJE_CILJ
        redci += ["", f"**Parakeet {s['ubrzanje']:.1f}× brži od whispera** na ovom stroju (pravilo za zadano ≥ "
                      f"{UBRZANJE_CILJ:.0f}× — {'ispunjeno' if da else 'NIJE ispunjeno'})."
                      + (" Pravi hrvatski govor (FLEURS) složen u razgovor dvaju glasova: WER, ispuštene rečenice i "
                         "brzina ovdje vrijede za odluku o zadanom motoru (M7.5b4c3c)." if fleurs else
                         " Točnost na pravom hrvatskom govoru mjeri `motori` (FLEURS); ovdje WER sintetskog glasa samo "
                         "pokazuje da duga snimka nije pokvarena.")]
    return ["#### Usporedba motora (isti stroj)", ""] + redci + [""]


def pripremi_modele(model="large-v3-turbo", ispis=print, motori=("whisper",), poluglas="mali"):
    """Svi modeli lanca skinu se na početku, izvan mjerenja (M7.3d1): u lanac.yml se model govornika skidao
    tek nakon ~45 min posla i GitHub je vratio „HTTP 618 jwt:expired". Vrati popis grešaka (prazan = sve tu)."""
    greske = []
    sys.path.insert(0, str(SCRIPTS))
    for ime, fn in (("govornici", lambda: __import__("govornici").ensure_models()),
                    ("glazba", lambda: __import__("nastupi").ensure_model()),
                    ("smijeh", lambda: __import__("smijeh").ensure_model()),
                    ("whisper", lambda: None if model == "referenca" or "whisper" not in motori
                     else __import__("faster_whisper").download_model(model)),
                    ("parakeet", lambda: __import__("parakeet").ensure_model(kvant="fp32", ispis=ispis)
                     if "parakeet" in motori else None),
                    ("poluglas", lambda: __import__("poluglas_bert").ensure_model(ispis=ispis)
                     if poluglas == "veliki" else None)):
        t0 = time.perf_counter()
        try:
            fn()
            ispis(f"  model {ime}: spreman ({time.perf_counter() - t0:.0f} s)", flush=True)
        except (SystemExit, Exception) as e:  # noqa: BLE001 — die() u skripti je SystemExit
            greske.append(f"{ime}: {e}")
            ispis(f"  model {ime}: NIJE skinut ({e})", flush=True)
    return greske


def izmjeri(rad, model="large-v3-turbo", do=None, ispis=print, motor="whisper", usporedi=None, poluglas="mali",
            govornici_niti=None):
    rad = Path(rad)
    # M18.1a: „mali" = kao bez preuzetog velikog modela, i kad je slučajno u predmemoriji modela; „veliki" = zadano
    # ponašanje proizvoda (auto: kaskada uz granicu vremena)
    ENV_KORAKA.clear()
    ENV_KORAKA["SHOFE_POLUGLAS_VELIKI"] = "0" if poluglas == "mali" else "auto"
    ref = _load(rad / "referenca.json")
    snim, proj = rad / "snimke", rad / "projekt"
    (rad / "logovi").mkdir(exist_ok=True)
    # M7.4c: CI strojevi su Intel ili AMD, a transkripcija na njima koristi drugu biblioteku (MKL/oneDNN) —
    # bez procesora u naslovu brojke dvaju pokretanja nisu usporedive
    import procesor
    koraci_ = koraci(snim, proj, model, motor, usporedi, govornici_niti)
    t_opis = next(o for i, _, o in koraci_ if i == "transkripcija")
    rez = {"sustav": f"{platform.system()} {platform.release()}", "jezgre": os.cpu_count(), "model": model,
           "govor": "fleurs" if je_fleurs(ref) else "espeak", "motor": motor, "motor_opis": t_opis, "usporedi": usporedi,
           "procesor": procesor.podaci().get("naziv"), "poluglas": poluglas,
           "trajanje_epizode": ref["trajanje"], "koraci": [], "provjere": [],
           "diktafon_buka": ref.get("diktafon_buka")}
    if ref.get("diktafon_buka"):
        ispis(f"diktafon u buci: {ref['diktafon_buka']['snr_db']:g} dB ({ref['diktafon_buka']['buka']})", flush=True)
    ispis("== modeli (ne broji se u vrijeme)", flush=True)
    motori = tuple(m for m in MOTORI if m in (motor, usporedi))
    pripremi_modele(model, ispis, motori, poluglas=poluglas)   # greška se ovdje samo ispiše; korak koji treba model javi je sam
    for ime, args, opis in koraci_:
        ispis(f"== {ime}: {opis}", flush=True)
        if args is None:
            transkript_iz_reference(ref, proj)
            rez["koraci"].append({"korak": ime, "opis": opis, "preskoceno": True, "ok": True})
            continue
        dod = {"SHOFE_GOVORNICI_NITI": ime[len(NITI_GOVORNIKA):]} if ime.startswith(NITI_GOVORNIKA) else None
        k = pokreni(ime, args, rad / "logovi" / f"{ime}.txt", ispis, **({"env_dodatno": dod} if dod else {}))
        k["opis"] = opis
        rez["koraci"].append(k)
        if ime == "transkripcija" and k["ok"]:
            ft = faze_transkripcije(proj / "transcript.json", k["sekundi"])
            if ft:
                k["faze"] = ft
                ispis("   faze: " + ", ".join(f"{f} {v:.0f} s" for f, v in ft.items()), flush=True)
            pf = parakeet_faze_txt(proj / "transcript.json")
            if pf:
                ispis("   " + pf, flush=True)
            ct = ciscenje_txt(proj / "transcript.json")
            if ct:
                k["ciscenje"] = ct
                ispis("   " + ct, flush=True)
        if ime == "analiza" and k["ok"] and ref.get("teme"):
            ispis(f"   teme iz reference u analiza.json: {upisi_teme(ref, proj)} (kao Claude u koraku 5)", flush=True)
        if ime == "plan" and k["ok"] and ref.get("oznake"):
            ispis(f"   ponovljeni pokušaji provjereni prema referenci: vraćeno {potvrdi_pokusaje(proj)} (kao Claude u "
                  "koraku 7)", flush=True)
        if ime == "plan" and k["ok"]:
            rez["poluglasovi"] = poluglasovi_iz(proj / "edit.json", ref["trajanje"])
            rez["karta_zapisano_s"] = karta_zapisana(proj)
        if ime.startswith(USPOREDBA):
            # transkript drugog motora sačuvaj za ocjenu; glavni korak napiše svoj transcript.json
            t = proj / "transcript.json"
            if t.exists():
                t.replace(proj / f"transcript_{ime[len(USPOREDBA):]}.json")
            if not k["ok"]:
                continue                   # usporedba je dodatna: lanac ide dalje, ali posao je crven
        if ime.startswith(NITI_GOVORNIKA):
            g = proj / "govornici.json"
            if g.exists():
                g.replace(proj / f"{ime}.json")
            continue                       # usporedba je dodatna: lanac ide dalje (provjera niže ruši posao)
        if not k["ok"] or ime == do:
            break
    gotovi = {k["korak"] for k in rez["koraci"] if k["ok"]}
    mapa = {}
    ocjene = {}
    for k in rez["koraci"]:
        if k["korak"] == "transkripcija" and k["ok"] and not k.get("preskoceno"):
            ocjene[motor] = "transcript.json"
        elif k["korak"].startswith(USPOREDBA) and k["ok"]:
            ocjene[k["korak"][len(USPOREDBA):]] = f"transcript_{k['korak'][len(USPOREDBA):]}.json"
    for m, dat in ocjene.items():
        try:
            o = ocjena_transkripta(ref, proj, dat)
        except (OSError, KeyError, ValueError, TypeError) as e:
            rez["provjere"].append({"provjera": f"transkript {m}", "ok": False, "opis": f"greška: {type(e).__name__}: {e}"})
            continue
        ocjene[m] = o
        o["mreza"] = mreza_iz(proj / dat)
        mpd = mreza_po_dijelovima(ref, proj, dat)
        if mpd:
            ispis_mreze_po_dijelovima(mpd, ispis)
            rez.setdefault("mreza_po_dijelovima", {})[m] = mpd
        pr = provjera_transkripta(f"transkript {m}", o)
        if m != motor:
            # transkript usporedbe ne ide dalje u lanac: zapiše se, ali ne ruši posao (Parakeet na sintetskom
            # espeak glasu ispušta pola rečenica — M7.5b4c3a; točnost na pravom govoru presuđuje FLEURS)
            pr["informativno"] = True
        rez["provjere"].append(pr)
    auto = bool(ref.get("oznake"))
    for treba, fn in (("sinkro", lambda: provjera_sinkro(proj, ref)),
                      ("govornici", lambda: provjera_govornici(ref, proj)),
                      ("rezija_2", lambda: provjera_rezija(proj, mapa, je_fleurs(ref))),
                      ("rezija_2", lambda: provjera_kamera_govornik(ref, proj, je_fleurs(ref))),
                      ("nastupi", lambda: provjera_nastupi(ref, proj)),
                      ("mp3", lambda: provjera_izlaz(proj, ref["trajanje"], ref)),
                      ("render" if auto else "-", lambda: provjera_oznake(ref, proj))):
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
    if govornici_niti:
        try:
            rez["niti_govornika"] = usporedba_niti_govornika(ref, proj, rez["koraci"], govornici_niti)
            ispis("   " + opis_niti_govornika(rez["niti_govornika"]), flush=True)
        except (OSError, KeyError, ValueError, TypeError) as e:
            rez["provjere"].append({"provjera": f"govornici s {govornici_niti} niti", "ok": False,
                                    "opis": f"greška: {type(e).__name__}: {e}"})
    try:
        rez["provjere"] += provjera_puta_u_buci(ref, proj, gotovi)
    except (OSError, ValueError, TypeError) as e:
        rez["provjere"].append({"provjera": "put „govor u buci”", "ok": False,
                                "opis": f"greška: {type(e).__name__}: {e}", "informativno": not ref.get("diktafon_buka")})
    mj = [k for k in rez["koraci"] if not k.get("preskoceno")]
    ep = ref["trajanje"]
    karta = [k for k in mj if k["korak"] in KARTA]
    vrh = max(mj, key=lambda k: k["ram_gb"] or 0, default={"ram_gb": None, "korak": "–"})
    prijedlog = [k for k in mj if k["korak"] in PRIJEDLOG]
    rez["sazetak"] = {"karta_60": round(sum(k["sekundi"] for k in karta) * 3600 / ep, 1),
                      "karta_potpuna": len(karta) == len(KARTA),
                      "prijedlog_60": round(sum(k["sekundi"] for k in prijedlog) * 3600 / ep, 1),
                      "prijedlog_potpun": len(prijedlog) == len(PRIJEDLOG),
                      "ukupno_60": round(sum(k["sekundi"] for k in mj if not je_dodatno(k["korak"])) * 3600 / ep, 1),
                      "ram_vrh": vrh["ram_gb"], "ram_korak": vrh["korak"]}
    # M20.1b4a: učitavanje modela transkripcije ne raste s duljinom snimke — procjena za 60 min s njim jednom
    uc = ucitavanja_s(mj)
    if uc and rez["sazetak"]["prijedlog_potpun"]:
        rez["sazetak"]["ucitavanja_s"] = uc
        rez["sazetak"]["prijedlog_60_ucitavanja"] = round(rez["sazetak"]["prijedlog_60"] - uc * (3600 / ep - 1), 1)
    rez["sazetak"].update(usporedba_motora(rez, ocjene, motor, ep))
    rez["ok"] = all(k["ok"] for k in rez["koraci"]) and all(p["ok"] for p in rez["provjere"] if not p.get("informativno"))
    (rad / "lanac.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    return rez


UCITAVANJA = ("Parakeet učitavanje", "mreža: whisper učitavanje", "whisper učitavanje")


def usporedba_niti_govornika(ref, proj, koraci_, niti):
    """M20.1c3a: govornici.py sa zadanim brojem niti i s `niti` na istom stroju i istom zvuku → vrijeme koraka,
    vrijeme modela (trajanje_s) i faze, govornik po rečenici, jesu li odsječci isti."""
    ime = f"{NITI_GOVORNIKA}{niti}"
    po = {k["korak"]: k for k in koraci_ if not k.get("preskoceno")}
    out = {}
    for oznaka, korak, dat in (("zadano", "govornici", "govornici.json"), ("varijanta", ime, f"{ime}.json")):
        k = po.get(korak)
        if not k or not (proj / dat).exists():
            raise ValueError(f"nema {dat} (korak {korak} {'pao' if k else 'nije pokrenut'})")
        g = _load(proj / dat)
        udio, _, n = govornik_po_recenici(ref, proj, dat)
        out[oznaka] = {"niti": g.get("niti"), "sekundi": k["sekundi"], "model_s": g.get("trajanje_s"),
                       "faze": g.get("faze_s") or {}, "govornik": round(udio, 3), "govornika": n,
                       "ok": k["ok"]}
    z, v = out["zadano"], out["varijanta"]
    out["ubrzanje"] = round(z["model_s"] / v["model_s"], 2) if z.get("model_s") and v.get("model_s") else None
    out["isti_odsjecci"] = _load(proj / "govornici.json").get("odsjecci") == _load(proj / f"{ime}.json").get("odsjecci")
    return out


def opis_niti_govornika(u):
    """Redak usporedbe niti govornika (log i tablica)."""
    if not u:
        return None
    f = lambda d: ", ".join(f"{k} {x:.0f}" for k, x in d["faze"].items())   # noqa: E731
    z, v = u["zadano"], u["varijanta"]
    return (f"**Govornici, niti na istom stroju:** zadano {z['niti']} niti {z['model_s']:.0f} s ({f(z)}), "
            f"{v['niti']} niti {v['model_s']:.0f} s ({f(v)})"
            + (f" → {v['niti']} niti **{u['ubrzanje']:.2f}×** brže" if u.get("ubrzanje") else "")
            + f"; govornik po rečenici {100 * z['govornik']:.0f} % / {100 * v['govornik']:.0f} %, "
            f"odsječci {'isti' if u['isti_odsjecci'] else 'NISU isti'}.")


def ucitavanja_s(koraci_):
    """M20.1b4a: izmjerena učitavanja modela u transkripciji (faze) — stalna po pokretanju, ne po minuti."""
    return round(sum(v for k in koraci_ if k.get("korak") == "transkripcija"
                     for f, v in (k.get("faze") or {}).items() if f in UCITAVANJA), 1)


def karta_zapisana(proj):
    """M18.1c: koliko je karta trajala po zapisima u projektu (poluglas.karta_s — to plan.py oduzima od cilja)."""
    sys.path.insert(0, str(SCRIPTS))
    try:
        import poluglas
        return poluglas.karta_s(proj)
    except Exception:  # noqa: BLE001 — mjerenje ne smije pasti zbog ovoga
        return None


def poluglasovi_iz(path, trajanje):
    """Što je plan.py napravio s poluglasovima (edit.json, M17): model, koliko je trajao veliki / kaskada, dio
    posla, granica vremena, broj rezova i rezova u minuti (na FLEURS-u — čitani govor, gotovo bez „eee” — rez je
    skoro uvijek lažan, M17.2a). None bez edit.json."""
    try:
        e = _load(path)
    except (OSError, ValueError):
        return None
    pg = e.get("poluglasovi") or []
    rez = sum(1 for z in pg if isinstance(z, dict) and z.get("zadrzi") is not True)
    out = {"model": e.get("poluglasovi_model"), "rezova": rez,
           "rezova_min": round(rez * 60 / trajanje, 2) if trajanje else None,
           "sekundi": e.get("poluglasovi_s"), "udio": e.get("poluglasovi_udio"),
           "proracun": e.get("poluglasovi_proracun"), "vaznost": e.get("poluglasovi_vaznost")}
    if out["sekundi"] is not None and trajanje:
        out["s_po_min"] = round(out["sekundi"] * 60 / trajanje, 1)
    return out


def opis_poluglasova(p, ep):
    """Redak za tablicu: model, vrijeme velikog modela za 60 min, rezovi."""
    if not p:
        return None
    t = f"**Poluglasovi u plan.py**: model {p.get('model') or 'nijedan'}"
    if p.get("sekundi") is not None:
        t += (f", veliki model {fmt_min(p['sekundi'])} ({str(p.get('s_po_min')).replace('.', ',')} s po minuti zvuka"
              + (f", {100 * p['udio']:.0f} % snimke" if p.get("udio") is not None else "")
              + f"; za 60 min {fmt_min(p['sekundi'] * 3600 / ep)})")
    pr = p.get("proracun")
    if pr and pr.get("procjena_s") is not None:     # do 0.99.40: procjena preko granice → mali model na cijeloj
        t += (f", kaskada preskočena — procjena {fmt_min(pr.get('procjena_s'))} > granica "
              f"{fmt_min(pr.get('granica_s'))}")
    elif pr:                                        # M18.1b: granica skratila kaskadu, ostatak mali model
        t += (f", kaskada skraćena granicom {fmt_min(pr.get('granica_s'))}"
              + (f" (karta {fmt_min(pr['karta_s'])})" if pr.get("karta_s") is not None else "")
              + f" — veliki model na {100 * float(pr.get('obradeno') or 0):.0f} % posla, "
              f"{pr.get('preskoceno_mjesta')} od {pr.get('mjesta')} mjesta malim")
    va = p.get("vaznost")
    if isinstance(va, dict) and va.get("preskoceno_mjesta"):   # M18.1c: zadano najviše dio posla po važnosti
        t += (f", veliki model do {100 * float(va.get('udio') or 0):.0f} % posla po važnosti "
              f"({va.get('preskoceno_mjesta')} od {va.get('mjesta')} mjesta malim)")
    t += f"; izrezano {p['rezova']} ({str(p.get('rezova_min')).replace('.', ',')} u minuti)."
    return t


def mreza_iz(path):
    """obrada.mreza iz transcript.json (Parakeet: koliko dijelova je išlo whisperu, M7.5b4c3b) bez popisa; None."""
    try:
        m = (_load(path).get("obrada") or {}).get("mreza")
    except (OSError, ValueError):
        return None
    return {k: v for k, v in m.items() if k not in ("popis", "tekstovi")} if isinstance(m, dict) else None


def mreza_po_dijelovima(ref, proj, datoteka="transcript.json"):
    """M20.1b4a: pomaže li whisper u sigurnosnoj mreži? Za svaki dio koji je mreža poslala whisperu: riječi
    reference u tom dijelu (po sredini riječi) i WER Parakeetova i whisperova teksta prema njima
    (obrada.mreza.tekstovi, od 0.99.58). → {"dijelovi": [...], "ref", "pogresne_parakeet", "pogresne_whisper",
    "pogresne_uzeto"} ili None (nema mreže / tekstova). „uzeto" = ono što je ostalo u transkriptu."""
    import mjerenje_transkripcije as MT
    try:
        mr = (_load(proj / datoteka).get("obrada") or {}).get("mreza") or {}
        poc = float(_load(proj / "rezija.json").get("pocetak", 0.0))
    except (OSError, ValueError):
        return None
    popis, tekstovi = mr.get("popis") or [], mr.get("tekstovi") or []
    if not popis or not tekstovi:
        return None
    rw = rijeci_reference(ref, poc)
    out = []
    for p, (pk, wh) in zip(popis, tekstovi):
        od, do, razlog, uzeto = float(p[0]), float(p[1]), p[2], bool(p[5])
        r = MT.normaliziraj(" ".join(w["w"] for w in rw if od - 0.05 <= (w["s"] + w["e"]) / 2 <= do + 0.05))
        e_pk = MT.udaljenost(r, MT.normaliziraj(pk))
        e_wh = MT.udaljenost(r, MT.normaliziraj(wh))
        out.append({"od": round(od, 1), "do": round(do, 1), "razlog": razlog, "uzeto": uzeto, "ref": len(r),
                    "pogresne_parakeet": e_pk, "pogresne_whisper": e_wh,
                    "ref_tekst": " ".join(r), "parakeet": pk, "whisper": wh})
    return {"dijelovi": out, "ref": sum(d["ref"] for d in out),
            "pogresne_parakeet": sum(d["pogresne_parakeet"] for d in out),
            "pogresne_whisper": sum(d["pogresne_whisper"] for d in out),
            "pogresne_uzeto": sum(d["pogresne_whisper" if d["uzeto"] else "pogresne_parakeet"] for d in out)}


def _skrati(t, n=14):
    x = str(t or "").split()
    return " ".join(x[:n]) + (" …" if len(x) > n else "")


def opis_mreze_po_dijelovima(m):
    """Redak za tablicu: koliko pogrešnih riječi u dijelovima mreže s Parakeetom, whisperom i u transkriptu."""
    if not m:
        return None
    pc = lambda e: f"{100 * e / max(1, m['ref']):.0f} %"   # noqa: E731
    return (f"**Mreža po dijelovima** ({len(m['dijelovi'])} dijelova, {m['ref']} riječi reference): pogrešnih riječi "
            f"Parakeet {m['pogresne_parakeet']} ({pc(m['pogresne_parakeet'])}) → whisper {m['pogresne_whisper']} "
            f"({pc(m['pogresne_whisper'])}); u transkriptu {m['pogresne_uzeto']}.")


def ispis_mreze_po_dijelovima(m, ispis=print):
    """Svaki dio mreže u log posla (artefakt se iz sandboxa agenta ne može skinuti): razlog, WER oba motora i
    početak triju tekstova."""
    for k, d in enumerate(m["dijelovi"], 1):
        ispis(f"   mreža {k}: {_mmss(d['od'])}–{_mmss(d['do'])} {d['razlog']}, ref {d['ref']} riječi — Parakeet "
              f"{d['pogresne_parakeet']} pogrešnih, whisper {d['pogresne_whisper']}"
              f"{' (uzet)' if d['uzeto'] else ' (nije uzet)'}", flush=True)
        for ime in ("ref_tekst", "parakeet", "whisper"):
            ispis(f"      {ime[:8]:<8} {_skrati(d[ime])}", flush=True)


def usporedba_motora(rez, ocjene, motor, ep):
    """Transkripcija svakim izmjerenim motorom: vrijeme, RAM, točnost i karta za 60 min s njim (ostali koraci
    karte isti); ubrzanje Parakeeta naspram whispera na istom stroju."""
    po = {k["korak"]: k for k in rez["koraci"] if not k.get("preskoceno") and k["ok"]}
    ostalo = sum(po[k]["sekundi"] for k in KARTA if k != "transkripcija" and k in po)
    out = {}
    for m in MOTORI:
        k = po.get("transkripcija" if m == motor else USPOREDBA + m)
        if not k:
            continue
        o = ocjene.get(m) if isinstance(ocjene.get(m), dict) else {}
        out[m] = {"sekundi": k["sekundi"], "x": round(ep / k["sekundi"], 2) if k["sekundi"] else 0,
                  "za_60": round(k["sekundi"] * 3600 / ep, 1), "ram_gb": k["ram_gb"],
                  "karta_60": round((k["sekundi"] + ostalo) * 3600 / ep, 1),
                  **{x: o.get(x) for x in ("wer", "vremena", "ispustene", "mreza")}}
    r = {"transkripcija": out}
    if "whisper" in out and "parakeet" in out and out["parakeet"]["sekundi"]:
        r["ubrzanje"] = round(out["whisper"]["sekundi"] / out["parakeet"]["sekundi"], 2)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rad", nargs="?", help="mapa iz make_epizoda_dugo.py (referenca.json + snimke/)")
    ap.add_argument("--model", default="large-v3-turbo", help="whisper model ili 'referenca' (bez whispera)")
    ap.add_argument("--motor", default="whisper", choices=MOTORI, help="motor transkripcije u lancu")
    ap.add_argument("--usporedi", default=None, choices=(*MOTORI, "nista"),
                    help="prije transkripcije izmjeri i ovaj motor na istom stroju (dodatno, ne broji se u lanac)")
    ap.add_argument("--poluglas", default="mali", choices=POLUGLAS,
                    help="veliki = skini veliki model poluglasa (kao `doctor.py --preuzmi poluglas`): plan.py ide "
                         "kaskadom; mali = bez njega (M18.1a)")
    ap.add_argument("--govornici-niti", type=int, default=None,
                    help="prije koraka govornici isti korak s ovoliko niti (SHOFE_GOVORNICI_NITI), usporedba "
                         "brzine i točnosti na istom stroju (dodatno, M20.1c3a)")
    ap.add_argument("--do", help="stani nakon ovog koraka (npr. rezija_2)")
    ap.add_argument("--samo-modeli", action="store_true",
                    help="samo skini modele (prvi korak posla u CI-ju, dok je veza svježa) i izađi")
    a = ap.parse_args(argv)
    usporedi = None if a.usporedi in (None, "nista", a.motor) else a.usporedi
    if a.samo_modeli:
        return 1 if pripremi_modele(a.model, motori=tuple(m for m in MOTORI if m in (a.motor, usporedi)),
                                    poluglas=a.poluglas) else 0
    if not a.rad:
        ap.error("treba mapa RAD")
    rez = izmjeri(a.rad, a.model, a.do, motor=a.motor, usporedi=usporedi, poluglas=a.poluglas,
                  govornici_niti=a.govornici_niti)
    t = tablica(rez)
    print("\n" + t)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(t + "\n")
    return 0 if rez["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
