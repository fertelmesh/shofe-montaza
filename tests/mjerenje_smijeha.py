"""M16.3: mjerenje smijeha iz zvuka (smijeh.py) na pravim razgovorima s ručno označenim smijehom.

Skup: AMI Meeting Corpus (CC BY 4.0, https://groups.inf.ed.ac.uk/ami/download/) — sastanci 4 osobe, zvuk
„Mix-Headset" (svi mikrofoni zajedno, kao podcast u autu) i ručne oznake `<vocalsound type="laugh">` po govorniku
iz ami_public_manual_1.6.2.zip. Ništa od toga ne ide u repozitorij (smijeh.yml skida u predmemoriju posla).

  python tests/mjerenje_smijeha.py skini --izvor ami --sastanci EN2002a,ES2002a,IS1009a,TS3003a
  python tests/mjerenje_smijeha.py mjeri --izvor ami --rad rad [--modeli tiny,mini] [--postavke 4:1,8:1]
  python tests/mjerenje_smijeha.py negativ --wav buka/5/govor.wav --ime auto5 --rad rad [--modeli …]
  python tests/mjerenje_smijeha.py tablica --rad rad [--json rad/smijeh.json]
  python tests/mjerenje_smijeha.py izvoz --rad rad --paket paket.npz      # CI: paket u log (base64)
  python tests/mjerenje_smijeha.py uvoz LOG --rad rad                     # lokalno: iz loga natrag u rad/
  python tests/mjerenje_smijeha.py rep --rad rad                          # M16.3c: smijeh iza poante u montaži
  python tests/mjerenje_smijeha.py rub --rad rad                          # M16.3d: kraj smijeha iz glasnoće

M16.3b: `mjeri` sprema vjerojatnosti ~40 oznaka AudioSeta (smijeh, govor, disanje, kašalj, pljesak, auto…) po
prozoru, za svaki model CED (tiny / mini / small / base, Apache-2.0) — kvantizirano u uint8 (√p · 255), da paket
stane u log posla i da se lokalno mogu isprobati drukčiji načini otkrivanja bez ponovnog puštanja modela.
`negativ` = snimka bez smijeha (FLEURS hr + buka auta DEMAND): koliko krivih smijeha na sat u autu.
M16.3d: `mjeri` sprema i razinu zvuka po 50 ms (kao analyze.window_db, uint8 po 0,5 dB) i vremena svih riječi
iz oznaka AMI-ja → `rub` mjeri koliko smijeha iza poante ostaje i koliko tišine do PRAVE sljedeće riječi.

Što se broji (vrijeme u sekundama sastanka):
  * smijeh u referenci = unija smijeha svih govornika (rupe < 0,3 s spojene); „zajednički" = smijalo se ≥ 2 ljudi,
    „dugi" ≥ 1,5 s. Karti videa trebaju ti — tamo je poanta; kratko pojedinačno „hehe" uz govor nije trenutak.
  * pogodak = nađeni dio preklapa smijeh iz reference (± 0,5 s).
  * preciznost = nađeni dijelovi koji su stvarno smijeh; odziv = smijeh iz reference koji je nađen.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import smijeh  # noqa: E402

ANOT_URL = "https://groups.inf.ed.ac.uk/ami/AMICorpusAnnotations/ami_public_manual_1.6.2.zip"
WAV_URL = "https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/{m}/audio/{m}.Mix-Headset.wav"
SASTANCI = "EN2002a,ES2002a,IS1009a,TS3003a,EN2002b,ES2004a,IS1006a,TS3007a"
POSTAVKE = "4:1"
PRAGOVI = (0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.1, 0.12, 0.15, 0.2, 0.3, 0.4, 0.6)
TOL = 0.5
MODELI = smijeh.CED
CED_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/"
           "sherpa-onnx-ced-{m}-audio-tagging-2024-04-19.tar.bz2")
# Oznake AudioSeta koje se spremaju (indeks → ime); smijeh.GRUPE su podskup.
OZNAKE = {0: "Speech", 1: "Male speech", 2: "Female speech", 4: "Conversation", 5: "Narration", 6: "Babbling",
          8: "Shout", 10: "Whoop", 11: "Yell", 13: "Children shouting", 14: "Screaming", 15: "Whispering",
          16: "Laughter", 17: "Baby laughter", 18: "Giggle", 19: "Snicker", 20: "Belly laugh", 21: "Chuckle",
          22: "Crying", 26: "Sigh", 37: "Humming", 41: "Breathing", 44: "Gasp", 46: "Snort", 47: "Cough",
          48: "Throat clearing", 50: "Sniff", 63: "Clapping", 66: "Cheering", 67: "Applause", 68: "Chatter",
          69: "Crowd", 70: "Hubbub", 137: "Music", 300: "Vehicle", 307: "Car", 500: "Silence",
          506: "Inside, small room"}
IDX = tuple(OZNAKE)


def kvant(P):
    return np.round(np.sqrt(np.clip(P, 0, 1)) * 255).astype(np.uint8)


def dekvant(Q):
    return (Q.astype(np.float32) / 255) ** 2


def grupe_iz(P, idx=IDX, grupe=None, spajanje=None):
    """(n, len(idx)) vjerojatnosti oznaka → (n, len(grupe)) kao u proizvodu (smijeh.spoji_grupe)."""
    return smijeh.spoji_grupe(P, idx, grupe or smijeh.GRUPE, spajanje)


def _skini(url, dest, pokusaja=6, cekaj=15):
    """Poslužitelj AMI-ja zna vratiti 503 kad se brzo traži više datoteka (i minutama, #222, #223): ponovi s
    čekanjem koje raste (15, 30, … s; 6 pokušaja ≈ 5 min po datoteci)."""
    if dest.exists() and dest.stat().st_size > 0:
        return True
    tmp = dest.with_suffix(dest.suffix + ".dio")
    for k in range(pokusaja):
        print(f"skidam {url}" + (f" (pokušaj {k + 1})" if k else ""), flush=True)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "shofe-mjerenje/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                while b := r.read(1 << 20):
                    f.write(b)
            tmp.replace(dest)
            return True
        except Exception as e:  # noqa: BLE001
            print(f"  ne ide: {e}", flush=True)
            if k + 1 < pokusaja:
                time.sleep(cekaj * (k + 1))
    return False


# ---------------------------------------------------------------- referenca

def smijeh_iz_xml(txt):
    """[(od, do)] iz jednog *.words.xml: <vocalsound … type="laugh" starttime=… endtime=…/>."""
    out = []
    for m in re.finditer(r"<vocalsound\b([^>]*)>", txt):
        at = dict(re.findall(r'([\w:]+)="([^"]*)"', m.group(1)))
        if "laugh" not in at.get("type", ""):
            continue
        try:
            a, b = float(at["starttime"]), float(at["endtime"])
        except (KeyError, ValueError):
            continue
        if b > a:
            out.append((a, b))
    return out


def rijeci_iz_xml(txt):
    """[(od, do)] svih izgovorenih riječi iz *.words.xml (<w starttime=… endtime=…>, bez interpunkcije)."""
    out = []
    for m in re.finditer(r"<w\b([^>]*)>", txt):
        at = dict(re.findall(r'([\w:]+)="([^"]*)"', m.group(1)))
        if at.get("punc") == "true":
            continue
        try:
            a, b = float(at["starttime"]), float(at["endtime"])
        except (KeyError, ValueError):
            continue
        if b >= a:
            out.append((a, b))
    return out


def rijeci(zip_put, sastanak):
    """→ np.int32 (n, 2) u centisekundama: riječi svih govornika, poredane po početku."""
    sve = []
    with zipfile.ZipFile(zip_put) as z:
        for ime in z.namelist():
            if re.search(rf"(?:^|/){re.escape(sastanak)}\.[A-Z]\.words\.xml$", ime):
                sve += rijeci_iz_xml(z.read(ime).decode("utf-8", "replace"))
    a = np.round(np.array(sorted(sve), np.float64).reshape(-1, 2) * 100).astype(np.int32)
    return a


def kvant_db(db):
    return np.clip(np.round((np.asarray(db, np.float32) + 90.0) * 2), 0, 255).astype(np.uint8)


def dekvant_db(q):
    return q.astype(np.float32) / 2 - 90.0


def referenca(zip_put, sastanak):
    """→ [{"od", "do", "ljudi", "trajanje"}]: unija smijeha svih govornika."""
    po_govorniku = {}
    with zipfile.ZipFile(zip_put) as z:
        for ime in z.namelist():
            m = re.search(rf"(?:^|/){re.escape(sastanak)}\.([A-Z])\.words\.xml$", ime)
            if m:
                po_govorniku[m.group(1)] = smijeh_iz_xml(z.read(ime).decode("utf-8", "replace"))
    sve = sorted((a, b, g) for g, iv in po_govorniku.items() for a, b in iv)
    dogadaji = []
    for a, b, g in sve:
        if dogadaji and a - dogadaji[-1]["do"] < 0.3:
            d = dogadaji[-1]
            d["do"] = max(d["do"], b)
            d["g"].add(g)
        else:
            dogadaji.append({"od": a, "do": b, "g": {g}})
    for d in dogadaji:
        d["ljudi"] = len(d.pop("g"))
        d["trajanje"] = round(d["do"] - d["od"], 2)
        d["od"], d["do"] = round(d["od"], 2), round(d["do"], 2)
    return dogadaji, {g: len(v) for g, v in po_govorniku.items()}


def vazan(d):
    return d["ljudi"] >= 2 or d["trajanje"] >= 1.5


# ---------------------------------------------------------------- ocjena

def _preklapa(a, b, tol=TOL):
    return a["od"] < b["do"] + tol and a["do"] > b["od"] - tol


def ocijeni(nadeno, ref, sati):
    nad = [z for z in nadeno if z["vrsta"] == "smijeh"]
    tocni = sum(any(_preklapa(z, d) for d in ref) for z in nad)
    vazni = [d for d in ref if vazan(d)]
    zaj = [d for d in ref if d["ljudi"] >= 2]
    nadjen = lambda d: any(_preklapa(z, d) for z in nad)  # noqa: E731
    return {
        "nadeno": len(nad), "tocno": tocni,
        "preciznost": round(tocni / len(nad), 3) if nad else None,
        "krivih_na_sat": round((len(nad) - tocni) / sati, 1) if sati else None,
        "ref": len(ref), "ref_vazni": len(vazni), "ref_zajednicki": len(zaj),
        "odziv_svi": round(sum(map(nadjen, ref)) / len(ref), 3) if ref else None,
        "odziv_vazni": round(sum(map(nadjen, vazni)) / len(vazni), 3) if vazni else None,
        "odziv_zajednicki": round(sum(map(nadjen, zaj)) / len(zaj), 3) if zaj else None,
    }


def zbroj(redovi):
    """Zbroj više sastanaka (mikro prosjek)."""
    s = {k: sum(r[k] for r in redovi) for k in ("nadeno", "tocno", "ref", "ref_vazni", "ref_zajednicki")}
    sati = sum(r["sati"] for r in redovi)
    pog = {k: sum(round((r[f"odziv_{k}"] or 0) * r[n]) for r in redovi)
           for k, n in (("svi", "ref"), ("vazni", "ref_vazni"), ("zajednicki", "ref_zajednicki"))}
    return {**s, "sati": round(sati, 3),
            "preciznost": round(s["tocno"] / s["nadeno"], 3) if s["nadeno"] else None,
            "krivih_na_sat": round((s["nadeno"] - s["tocno"]) / sati, 1) if sati else None,
            "odziv_svi": round(pog["svi"] / s["ref"], 3) if s["ref"] else None,
            "odziv_vazni": round(pog["vazni"] / s["ref_vazni"], 3) if s["ref_vazni"] else None,
            "odziv_zajednicki": round(pog["zajednicki"] / s["ref_zajednicki"], 3) if s["ref_zajednicki"] else None}


# ---------------------------------------------------------------- naredbe

def cmd_skini(a):
    izv = Path(a.izvor)
    izv.mkdir(parents=True, exist_ok=True)
    if not _skini(ANOT_URL, izv / "ami_public_manual_1.6.2.zip"):
        sys.exit("oznake AMI-ja nisu skinute")
    ima = []
    for m in a.sastanci.split(","):
        if _skini(WAV_URL.format(m=m), izv / f"{m}.Mix-Headset.wav"):
            ima.append(m)
        time.sleep(3)
    print(f"skinuto {len(ima)} / {len(a.sastanci.split(','))}: {', '.join(ima)}")
    if len(ima) < a.najmanje:
        sys.exit("premalo sastanaka za mjerenje")


def ucitaj_zvuk(put):
    from common import ffmpeg
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(put),
                        "-ac", "1", "-ar", str(smijeh.SR), "-f", "s16le", "-acodec", "pcm_s16le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.int16)


def model_ced(ime, mapa=None):
    """Model proizvoda (smijeh.ensure_model), tiny = model nastupa; ostali CED (Apache-2.0) iz izdanja sherpa-onnx."""
    import nastupi
    if ime == smijeh.CED:
        return smijeh.ensure_model()
    if ime == "tiny":
        return nastupi.ensure_model()
    import tarfile
    import govornici as G
    d = Path(mapa or G.models_dir())
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"ced_{ime}.int8.onnx"
    if not dest.exists():
        raw = d / f"ced_{ime}.tar.bz2"
        if not _skini(CED_URL.format(m=ime), raw):
            sys.exit(f"CED-{ime} nije skinut")
        with tarfile.open(raw, "r:bz2") as t:
            clan = next(m for m in t.getmembers() if m.name.endswith("/model.int8.onnx"))
            dest.write_bytes(t.extractfile(clan).read())
        raw.unlink()
    return dest


def _postavke(txt):
    return [tuple(float(x) for x in p.split(":")) for p in txt.split(",")]


def npy_ime(sastanak, model, prozor, korak):
    return f"{sastanak}__{model}__{prozor:g}_{korak:g}.npy"


def mjeri_zvuk(x, ime, rad, modeli, postavke, threads=2):
    """Vjerojatnosti oznaka IDX za svaki model i postavku → rad/*.npy (uint8); → {"tiny 4:1": {sekundi, s_na_sat}}."""
    import nastupi
    traj = len(x) / smijeh.SR
    out = {}
    for model in modeli:
        at = nastupi.tagger(model_ced(model), threads=threads)
        for prozor, korak in postavke:
            t = time.perf_counter()
            P = smijeh.vjerojatnosti_oznaka(x, at, prozor, korak, IDX)
            s = time.perf_counter() - t
            np.save(Path(rad) / npy_ime(ime, model, prozor, korak), kvant(P))
            out[f"{model} {prozor:g}:{korak:g}"] = {"sekundi": round(s, 1), "s_na_sat": round(s / traj * 3600, 1)}
            print(f"  {model} prozor {prozor:g} s / korak {korak:g} s: {s:.0f} s ({s / traj * 3600:.0f} s na sat zvuka)",
                  flush=True)
    return out


def cmd_mjeri(a):
    izv, rad = Path(a.izvor), Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    modeli, postavke = a.modeli.split(","), _postavke(a.postavke)
    zip_put = izv / "ami_public_manual_1.6.2.zip"
    for wav in sorted(izv.glob("*.Mix-Headset.wav")):
        m = wav.name.split(".")[0]
        ref, po_g = referenca(zip_put, m)
        print(f"{m}: smijeh po govorniku {po_g}, dogadaja {len(ref)} (vaznih {sum(map(vazan, ref))})", flush=True)
        if not ref:
            print(f"{m}: u oznakama nema smijeha — preskačem", flush=True)
            continue
        x = ucitaj_zvuk(wav)
        # M16.3d: razina zvuka kao u analyze.py i prave riječi (za tišinu iza smijeha do sljedeće riječi)
        import analyze
        np.save(rad / f"{m}__db.npy", kvant_db(analyze.window_db(x)))
        np.save(rad / f"{m}__rijeci.npy", rijeci(zip_put, m))
        out = {"sastanak": m, "trajanje": round(len(x) / smijeh.SR, 1), "referenca": ref,
               "postavke": mjeri_zvuk(x, m, rad, modeli, postavke, a.threads)}
        (rad / f"{m}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_negativ(a):
    """Snimka bez smijeha (npr. FLEURS hr + buka auta): svaki nađeni smijeh je kriv."""
    rad = Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    x = ucitaj_zvuk(Path(a.wav))
    print(f"{a.ime}: {len(x) / smijeh.SR / 60:.1f} min bez smijeha ({a.wav})", flush=True)
    out = {"sastanak": a.ime, "negativ": True, "trajanje": round(len(x) / smijeh.SR, 1), "referenca": [],
           "postavke": mjeri_zvuk(x, a.ime, rad, a.modeli.split(","), _postavke(a.postavke), a.threads)}
    (rad / f"{a.ime}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def ucitaj_rad(rad):
    rad = Path(rad)
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(rad.glob("*.json"))
            if not p.name.startswith("smijeh")]


def P_grupe(rad, s, kljuc):
    """Najveća vjerojatnost po grupi smijeh.GRUPE za snimku s i ključ „model prozor:korak"."""
    model, pk = kljuc.split(" ")
    prozor, korak = (float(v) for v in pk.split(":"))
    return grupe_iz(dekvant(np.load(Path(rad) / npy_ime(s["sastanak"], model, prozor, korak)))), prozor, korak


def tablica(rad, pragovi=PRAGOVI):
    rad = Path(rad)
    sve = ucitaj_rad(rad)
    sastanci = [s for s in sve if not s.get("negativ")]
    negativi = [s for s in sve if s.get("negativ")]
    if not sastanci:
        sys.exit("nema mjerenja")
    rez = {"sastanci": [{"sastanak": s["sastanak"], "trajanje": s["trajanje"], "ref": len(s["referenca"]),
                         "ref_vazni": sum(map(vazan, s["referenca"]))} for s in sastanci],
           "negativi": [{"ime": s["sastanak"], "trajanje": s["trajanje"]} for s in negativi],
           "postavke": {}, "zadano": {"model": smijeh.CED, "prozor": smijeh.PROZOR, "korak": smijeh.KORAK,
                                      "prag": smijeh.PRAG["smijeh"]}}
    for kljuc in sastanci[0]["postavke"]:
        po_pragu = {}
        for prag in pragovi:
            redovi = []
            for s in sastanci:
                P, prozor, korak = P_grupe(rad, s, kljuc)
                nad = smijeh.nadji(P, s["trajanje"], prozor, korak, prag={"smijeh": prag})
                r = ocijeni(nad, s["referenca"], s["trajanje"] / 3600)
                r["sati"] = s["trajanje"] / 3600
                redovi.append(r)
            neg = {}
            for s in negativi:
                if kljuc in s["postavke"]:
                    P, prozor, korak = P_grupe(rad, s, kljuc)
                    nad = [z for z in smijeh.nadji(P, s["trajanje"], prozor, korak, prag={"smijeh": prag})
                           if z["vrsta"] == "smijeh"]
                    neg[s["sastanak"]] = round(len(nad) / (s["trajanje"] / 3600), 1)
            po_pragu[f"{prag:g}"] = {"ukupno": zbroj(redovi), "negativi": neg,
                                     "po_sastanku": {s["sastanak"]: r for s, r in zip(sastanci, redovi)}}
        brz = [s["postavke"][kljuc]["s_na_sat"] for s in sastanci]
        rez["postavke"][kljuc] = {"s_na_sat": round(float(np.mean(brz)), 1), "pragovi": po_pragu}
    return rez


def ispis(rez):
    L = ["## Smijeh iz zvuka (M16.3) — AMI sastanci, ručne oznake smijeha", ""]
    sat = sum(s["trajanje"] for s in rez["sastanci"]) / 3600
    L.append(f"{len(rez['sastanci'])} sastanaka, {sat * 60:.0f} min; smijeh u referenci "
             f"{sum(s['ref'] for s in rez['sastanci'])}, važnih (≥ 2 ljudi ili ≥ 1,5 s) "
             f"{sum(s['ref_vazni'] for s in rez['sastanci'])}. Zadano: {rez['zadano']['model']}, prozor "
             f"{rez['zadano']['prozor']:g} s, korak {rez['zadano']['korak']:g} s, prag {rez['zadano']['prag']:g}.")
    if rez.get("negativi"):
        L.append("Bez smijeha (svaki nađeni je kriv): " + ", ".join(
            f"{n['ime']} {n['trajanje'] / 60:.0f} min" for n in rez["negativi"]) + ".")
    L.append("")
    negi = [n["ime"] for n in rez.get("negativi", [])]
    L.append("| model prozor:korak | s / sat | prag | nađeno | preciznost | krivih / sat | odziv važni | odziv zajednički "
             "| odziv svi |" + "".join(f" krivih / sat {n} |" for n in negi))
    L.append("|---|---|---|---|---|---|---|---|---|" + "---|" * len(negi))
    f = lambda v: "–" if v is None else f"{v * 100:.0f} %"  # noqa: E731
    for k, p in rez["postavke"].items():
        for prag, r in p["pragovi"].items():
            u = r["ukupno"]
            L.append(f"| {k} | {p['s_na_sat']:.0f} | {prag} | {u['nadeno']} | {f(u['preciznost'])} | {u['krivih_na_sat']} "
                     f"| {f(u['odziv_vazni'])} | {f(u['odziv_zajednicki'])} | {f(u['odziv_svi'])} |"
                     + "".join(f" {r['negativi'].get(n, '–')} |" for n in negi))
    k = f"{rez['zadano']['model']} {rez['zadano']['prozor']:g}:{rez['zadano']['korak']:g}"
    if k in rez["postavke"] and f"{rez['zadano']['prag']:g}" in rez["postavke"][k]["pragovi"]:
        L += ["", f"Zadano po sastanku ({k}, prag {rez['zadano']['prag']:g}):", "",
              "| sastanak | nađeno | preciznost | odziv važni | odziv svi |", "|---|---|---|---|---|"]
        for m, r in rez["postavke"][k]["pragovi"][f"{rez['zadano']['prag']:g}"]["po_sastanku"].items():
            L.append(f"| {m} | {r['nadeno']} | {f(r['preciznost'])} | {f(r['odziv_vazni'])} | {f(r['odziv_svi'])} |")
    return "\n".join(L) + "\n"


def cmd_tablica(a):
    rez = tablica(a.rad)
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    print(ispis(rez))


PAKET_OD, PAKET_DO = "=== PAKET SMIJEH POCETAK ===", "=== PAKET SMIJEH KRAJ ==="


def izvoz(rad, paket):
    """rad/*.json + *.npy → jedan .npz (CI ga ispiše u log kao base64; artefakti se iz sandboxa ne mogu skinuti)."""
    rad = Path(rad)
    d = {p.stem: np.load(p) for p in sorted(rad.glob("*__*.npy"))}
    d["_json"] = np.frombuffer(json.dumps([json.loads(p.read_text(encoding="utf-8")) for p in sorted(rad.glob("*.json"))
                                           if not p.name.startswith("smijeh")], ensure_ascii=False).encode("utf-8"),
                               np.uint8)
    np.savez_compressed(paket, **d)
    return paket


def raspakiraj(paket, rad):
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    with np.load(paket) as z:
        for k in z.files:
            if k == "_json":
                for s in json.loads(bytes(z[k]).decode("utf-8")):
                    p = rad / f"{s['sastanak']}.json"
                    if p.exists():   # isti sastanak iz drugog posla (drugi model): spoji postavke
                        st = json.loads(p.read_text(encoding="utf-8"))
                        s["postavke"] = {**st["postavke"], **s["postavke"]}
                    p.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
            else:
                np.save(rad / f"{k}.npy", z[k])


def uvoz(log, rad):
    """Log posla (gh api …/actions/jobs/N/logs) → rad/."""
    import base64
    import tempfile
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(PAKET_OD)
    j = tekst.find(PAKET_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema paketa")
    b64 = "".join(re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(PAKET_OD):j].splitlines() if r.strip())
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", b64))
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "paket.npz"
        p.write_bytes(base64.b64decode(b64))
        raspakiraj(p, rad)


def rep(rad, kljuc=None, odmaci=(0.0, 0.5, 0.75, 1.0), maxi=(2.0, 3.0, 4.0)):
    """M16.3c: koliko važnog smijeha ostaje u montaži iza poante (smijeh.rep_iza) — poanta završi kad smijeh
    počne, sljedeća riječ 0,5 s iza kraja smijeha. → {"rubovi": pomaci nađeno − referenca (percentili 10–90),
    "tablica": [{odmak, max, nadeno, zadrzano (udio prvih `max` s smijeha), visak (s po smijehu)}]}."""
    import smijeh as S
    kljuc = kljuc or f"{S.CED} {S.PROZOR:g}:{S.KORAK:g}"
    podaci, ds, de = [], [], []
    for s in ucitaj_rad(rad):
        if s.get("negativ"):
            continue
        P, prozor, korak = P_grupe(rad, s, kljuc)
        z = [(x["od"], x["do"]) for x in S.nadji(P, s["trajanje"], prozor, korak) if x["vrsta"] == "smijeh"]
        podaci.append((s["referenca"], z))   # rep_iza dobije (od, do − odmak) — način 0.99.26, bez glasnoće
        for od, do in z:
            m = [r for r in s["referenca"] if r["od"] < do and r["do"] > od]
            if m:
                ds.append(od - min(r["od"] for r in m))
                de.append(do - max(r["do"] for r in m))
    pct = (10, 25, 50, 75, 90)
    out = {"kljuc": kljuc, "rubovi": {"pocetak": [round(float(v), 2) for v in np.percentile(ds, pct)] if ds else [],
                                      "kraj": [round(float(v), 2) for v in np.percentile(de, pct)] if de else []},
           "tablica": []}
    stari = (S.REP_ODMAK, S.REP_MAX)
    try:
        for odmak in odmaci:
            for mx in maxi:
                S.REP_ODMAK, S.REP_MAX = odmak, mx
                kept = tot = visak = 0.0
                n = 0
                for ref, z in podaci:
                    for r in ref:
                        if not vazan(r):
                            continue
                        tot += min(r["do"] - r["od"], mx)
                        hi = S.rep_iza(r["od"], [(a, b - odmak) for a, b in z], r["do"] + 0.5)
                        if hi <= r["od"]:
                            continue
                        n += 1
                        kept += min(hi, r["do"]) - r["od"]
                        visak += max(0.0, hi - r["do"])
                out["tablica"].append({"odmak": odmak, "max": mx, "nadeno": n,
                                       "zadrzano": round(kept / max(tot, 1e-9), 3),
                                       "visak": round(visak / max(n, 1), 2)})
    finally:
        S.REP_ODMAK, S.REP_MAX = stari
    return out


RUB_POMACI = (-3.0, 0.0, 3.0)
RUB_TRAJANJA = ((0.05, 0.0), (0.3, 0.0), (0.3, 0.1), (0.4, 0.1), (0.5, 0.1))   # (najkraći niz, premoštena rupa) s
RUB_REPOVI = (0.15, 0.3)
# polovice skupa: prva 4 sastanka (M16.3) i druga 4 (M16.3b) — odluka mora vrijediti na obje
STARA = ("EN2002a", "ES2002a", "IS1009a", "TS3003a")


def _postotak(v, p):
    return round(float(np.percentile(v, p)), 2) if len(v) else None


def snimke_rub(rad, kljuc):
    """Sastanci s razinom zvuka i riječima (M16.3d) → [{ref, z (nađeni smijeh), db, thr, pocetci}]."""
    import analyze
    import smijeh as S
    out = []
    for s in ucitaj_rad(rad):
        if s.get("negativ") or not (Path(rad) / f"{s['sastanak']}__db.npy").exists():
            continue
        P, prozor, korak = P_grupe(rad, s, kljuc)
        db = dekvant_db(np.load(Path(rad) / f"{s['sastanak']}__db.npy"))
        rij = np.load(Path(rad) / f"{s['sastanak']}__rijeci.npy").astype(np.float64) / 100
        out.append({"sastanak": s["sastanak"], "ref": s["referenca"], "db": db,
                    "z": [x for x in S.nadji(P, s["trajanje"], prozor, korak) if x["vrsta"] == "smijeh"],
                    "thr": analyze.silence_threshold(db)[0], "pocetci": list(rij[:, 0])})
    return out


def _sljedeca(sn, t):
    import bisect
    i = bisect.bisect_left(sn["pocetci"], t)
    return sn["pocetci"][i] if i < len(sn["pocetci"]) else None


def ocijeni_rub(snimke, kraj_fn, mx):
    """kraj_fn(nađeni smijeh, snimka) → kraj_repa. Vidi rub()."""
    import smijeh as S
    kept = tot = 0.0
    visci, rubovi = [], []
    for sn in snimke:
        sm = sorted((x["od"], kraj_fn(x, sn)) for x in sn["z"])
        for od, k in sm:
            pr = [r for r in sn["ref"] if r["od"] < k + 0.5 and r["do"] > od]
            if pr:
                rubovi.append(k - max(r["do"] for r in pr))
        for r in sn["ref"]:
            if not vazan(r):
                continue
            tot += min(r["do"] - r["od"], mx)
            slj = _sljedeca(sn, r["do"])
            slj = r["do"] + 30 if slj is None else slj
            hi = S.rep_iza(r["od"], sm, slj)
            if hi <= r["od"]:
                continue
            kept += min(hi, r["do"], r["od"] + mx) - r["od"]
            visci.append(max(0.0, min(hi, slj) - r["do"]))
    v = np.array(visci)
    return {"nadeno": len(v), "zadrzano": round(kept / max(tot, 1e-9), 3),
            "visak": round(float(v.mean()), 2) if len(v) else 0.0, "visak_med": _postotak(v, 50),
            "visak_preko_05": round(float((v > 0.5).mean()), 3) if len(v) else 0.0,
            "rub_kraj": [_postotak(rubovi, p) for p in (10, 25, 50, 75, 90)]}


def rub(rad, kljuc=None, pomaci=RUB_POMACI, trajanja=RUB_TRAJANJA, repovi=RUB_REPOVI, mx=None):
    """M16.3d: kraj smijeha iz glasnoće (smijeh.kraj_iz_glasnoce) naspram kraja nađenog − REP_ODMAK (0.99.26),
    s PRAVIM riječima.

    Za svaki važni smijeh iz reference: poanta završi kad smijeh počne, sljedeća riječ = prva riječ (bilo čija) koja
    počne iza kraja smijeha. Montaža (smijeh.rep_iza) zadrži do `hi` → zadržano = udio prvih `mx` s smijeha,
    višak = tišina iza smijeha koja ostane (do sljedeće riječi). Rubovi = kraj_repa − kraj pravog smijeha.
    Svaki redak i za polovice skupa (`stara`, `nova`)."""
    import smijeh as S
    kljuc = kljuc or f"{S.CED} {S.PROZOR:g}:{S.KORAK:g}"
    mx = mx or S.REP_MAX
    snimke = snimke_rub(rad, kljuc)
    if not snimke:
        sys.exit("nema razine zvuka (mjerenje prije M16.3d?)")
    dijelovi = {"stara": [x for x in snimke if x["sastanak"] in STARA],
                "nova": [x for x in snimke if x["sastanak"] not in STARA]}

    def red(kraj_fn, **opis):
        r = {**opis, **ocijeni_rub(snimke, kraj_fn, mx)}
        for ime, sn in dijelovi.items():
            if sn:
                o = ocijeni_rub(sn, kraj_fn, mx)
                r[ime] = {k: o[k] for k in ("zadrzano", "visak", "visak_preko_05")}
        return r

    pauze = [p - r["do"] for sn in snimke for r in sn["ref"] if vazan(r)
             for p in [_sljedeca(sn, r["do"])] if p is not None]
    out = {"kljuc": kljuc, "max": mx, "pauza_iza": [_postotak(pauze, p) for p in (25, 50, 75, 90)],
           "zadano": {"pomak": S.RUB_PRAG, "traje": S.RUB_TRAJE, "most": S.RUB_MOST, "rep": S.RUB_REP},
           "tablica": [red(lambda x, sn: x["do"] - S.REP_ODMAK, nacin=f"nađeno − {S.REP_ODMAK:g} s (0.99.26)")]}
    for pomak in pomaci:
        for traje, most in trajanja:
            for rp in repovi:
                def kraj_fn(x, sn, pomak=pomak, traje=traje, most=most, rp=rp):
                    k = S.kraj_iz_glasnoce(x["od"], x["do"], sn["db"], 0.05, sn["thr"] + pomak, rp, traje, most)
                    return x["do"] - S.REP_ODMAK if k is None else min(k, x["do"])
                out["tablica"].append(red(kraj_fn, nacin="glasnoća", pomak=pomak, traje=traje, most=most, rep=rp))
    return out


def cmd_rub(a):
    r = rub(a.rad, a.kljuc)
    z = r["zadano"]
    print(f"## Kraj smijeha iz glasnoće (M16.3d) — {r['kljuc']}, najviše {r['max']:g} s smijeha iza poante\n")
    print(f"Pauza od kraja važnog smijeha do sljedeće riječi (percentili 25/50/75/90): {r['pauza_iza']} s. "
          f"Proizvod: {z['pomak']:g} dB iznad praga tišine, niz ≥ {z['traje']:g} s (rupe ≤ {z['most']:g} s premoštene), "
          f"rep {z['rep']:g} s (**).\n")
    print("| način | dB | niz s | most s | rep s | važnih s repom | zadržano | višak s (prosjek / medijan) | višak > 0,5 s "
          "| stara 4 / nova 4 (zadržano, višak, > 0,5 s) | kraj − pravi (p10/25/50/75/90) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    p = lambda v: f"{v:.0%}"  # noqa: E731
    for x in r["tablica"]:
        zad = "**" if (x.get("pomak"), x.get("traje"), x.get("most"), x.get("rep")) == tuple(z.values()) else ""
        pol = " · ".join(f"{p(x[k]['zadrzano'])} {x[k]['visak']:.2f} {p(x[k]['visak_preko_05'])}"
                         for k in ("stara", "nova") if k in x)
        print(f"| {zad}{x['nacin']}{zad} | {x.get('pomak', '–')} | {x.get('traje', '–')} | {x.get('most', '–')} | {x.get('rep', '–')} "
              f"| {x['nadeno']} | {p(x['zadrzano'])} | {x['visak']:.2f} / {x['visak_med']} | {p(x['visak_preko_05'])} "
              f"| {pol} | {x['rub_kraj']} |")


def cmd_rep(a):
    r = rep(a.rad, a.kljuc)
    print(f"{r['kljuc']}: nađeni smijeh − referenca (percentili 10/25/50/75/90): početak {r['rubovi']['pocetak']}, "
          f"kraj {r['rubovi']['kraj']}")
    print("| odmak | najviše s | važnih nađeno | zadržano smijeha | višak s po smijehu |")
    print("|---|---|---|---|---|")
    for x in r["tablica"]:
        print(f"| {x['odmak']:g} | {x['max']:g} | {x['nadeno']} | {x['zadrzano']:.0%} | {x['visak']:.2f} |")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("skini")
    s.add_argument("--izvor", required=True)
    s.add_argument("--sastanci", default=SASTANCI)
    s.add_argument("--najmanje", type=int, default=2, help="koliko sastanaka mora biti skinuto")
    s = sub.add_parser("mjeri")
    s.add_argument("--izvor", required=True)
    s.add_argument("--rad", required=True)
    s.add_argument("--postavke", default=POSTAVKE)
    s.add_argument("--modeli", default=MODELI)
    s.add_argument("--threads", type=int, default=2)
    s = sub.add_parser("negativ")
    s.add_argument("--wav", required=True)
    s.add_argument("--ime", required=True)
    s.add_argument("--rad", required=True)
    s.add_argument("--postavke", default=POSTAVKE)
    s.add_argument("--modeli", default=MODELI)
    s.add_argument("--threads", type=int, default=2)
    s = sub.add_parser("izvoz")
    s.add_argument("--rad", required=True)
    s.add_argument("--paket", required=True)
    s = sub.add_parser("uvoz")
    s.add_argument("log")
    s.add_argument("--rad", required=True)
    s = sub.add_parser("tablica")
    s.add_argument("--rad", required=True)
    s.add_argument("--json")
    s = sub.add_parser("rep", help="M16.3c: koliko smijeha iza poante ostaje u montaži")
    s.add_argument("--rad", required=True)
    s.add_argument("--kljuc", help="„model prozor:korak” (zadano: kao proizvod)")
    s = sub.add_parser("rub", help="M16.3d: kraj smijeha iz glasnoće, s pravim riječima iza smijeha")
    s.add_argument("--rad", required=True)
    s.add_argument("--kljuc", help="„model prozor:korak” (zadano: kao proizvod)")
    a = ap.parse_args()
    {"rep": cmd_rep, "rub": cmd_rub, "skini": cmd_skini, "mjeri": cmd_mjeri, "negativ": cmd_negativ, "tablica": cmd_tablica,
     "izvoz": lambda a: izvoz(a.rad, a.paket), "uvoz": lambda a: uvoz(a.log, a.rad)}[a.cmd](a)


if __name__ == "__main__":
    main()
