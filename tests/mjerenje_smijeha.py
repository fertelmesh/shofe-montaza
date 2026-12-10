"""M16.3: mjerenje smijeha iz zvuka (smijeh.py) na pravim razgovorima s ručno označenim smijehom.

Skup: AMI Meeting Corpus (CC BY 4.0, https://groups.inf.ed.ac.uk/ami/download/) — sastanci 4 osobe, zvuk
„Mix-Headset" (svi mikrofoni zajedno, kao podcast u autu) i ručne oznake `<vocalsound type="laugh">` po govorniku
iz ami_public_manual_1.6.2.zip. Ništa od toga ne ide u repozitorij (smijeh.yml skida u predmemoriju posla).

  python tests/mjerenje_smijeha.py skini --izvor ami --sastanci EN2002a,ES2002a,IS1009a,TS3003a
  python tests/mjerenje_smijeha.py mjeri --izvor ami --rad rad [--postavke 2:0.5,1:0.5,4:1]
  python tests/mjerenje_smijeha.py tablica --rad rad [--json rad/smijeh.json]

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
SASTANCI = "EN2002a,ES2002a,IS1009a,TS3003a"
POSTAVKE = "4:1,2:0.5,2:1"
PRAGOVI = (0.05, 0.07, 0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6)
TOL = 0.5


def _skini(url, dest, pokusaja=4):
    """Poslužitelj AMI-ja zna vratiti 503 kad se brzo traži više datoteka: ponovi s čekanjem."""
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
            time.sleep(10 * (k + 1))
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
    if len(ima) < 2:
        sys.exit("premalo sastanaka za mjerenje")


def ucitaj_zvuk(put):
    from common import ffmpeg
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(put),
                        "-ac", "1", "-ar", str(smijeh.SR), "-f", "s16le", "-acodec", "pcm_s16le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.int16)


def cmd_mjeri(a):
    import nastupi
    izv, rad = Path(a.izvor), Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    at = nastupi.tagger(nastupi.ensure_model(), threads=2)
    postavke = [tuple(float(x) for x in p.split(":")) for p in a.postavke.split(",")]
    zip_put = izv / "ami_public_manual_1.6.2.zip"
    for wav in sorted(izv.glob("*.Mix-Headset.wav")):
        m = wav.name.split(".")[0]
        ref, po_g = referenca(zip_put, m)
        print(f"{m}: smijeh po govorniku {po_g}, dogadaja {len(ref)} (vaznih {sum(map(vazan, ref))})", flush=True)
        if not ref:
            sys.exit(f"{m}: u oznakama nema smijeha — krivo čitanje XML-a?")
        x = ucitaj_zvuk(wav)
        traj = len(x) / smijeh.SR
        out = {"sastanak": m, "trajanje": round(traj, 1), "referenca": ref, "postavke": {}}
        for prozor, korak in postavke:
            t = time.perf_counter()
            P = smijeh.vjerojatnosti(x, at, prozor, korak)
            s = time.perf_counter() - t
            np.save(rad / f"{m}_{prozor:g}_{korak:g}.npy", P)
            out["postavke"][f"{prozor:g}:{korak:g}"] = {"sekundi": round(s, 1), "s_na_sat": round(s / traj * 3600, 1)}
            print(f"  prozor {prozor:g} s / korak {korak:g} s: {s:.0f} s ({s / traj * 3600:.0f} s na sat zvuka)", flush=True)
        (rad / f"{m}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def tablica(rad):
    rad = Path(rad)
    sastanci = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(rad.glob("*.json"))
                if not p.name.startswith("smijeh")]
    if not sastanci:
        sys.exit("nema mjerenja")
    rez = {"sastanci": [{"sastanak": s["sastanak"], "trajanje": s["trajanje"], "ref": len(s["referenca"]),
                         "ref_vazni": sum(map(vazan, s["referenca"]))} for s in sastanci],
           "postavke": {}, "zadano": {"prozor": smijeh.PROZOR, "korak": smijeh.KORAK, "prag": smijeh.PRAG["smijeh"]}}
    for kljuc in sastanci[0]["postavke"]:
        prozor, korak = (float(v) for v in kljuc.split(":"))
        po_pragu = {}
        for prag in PRAGOVI:
            redovi = []
            for s in sastanci:
                P = np.load(rad / f"{s['sastanak']}_{prozor:g}_{korak:g}.npy")
                nad = smijeh.nadji(P, s["trajanje"], prozor, korak, prag={"smijeh": prag})
                r = ocijeni(nad, s["referenca"], s["trajanje"] / 3600)
                r["sati"] = s["trajanje"] / 3600
                redovi.append(r)
            po_pragu[f"{prag:g}"] = {"ukupno": zbroj(redovi),
                                     "po_sastanku": {s["sastanak"]: r for s, r in zip(sastanci, redovi)}}
        brz = [s["postavke"][kljuc]["s_na_sat"] for s in sastanci]
        rez["postavke"][kljuc] = {"s_na_sat": round(float(np.mean(brz)), 1), "pragovi": po_pragu}
    return rez


def ispis(rez):
    L = ["## Smijeh iz zvuka (M16.3) — AMI sastanci, ručne oznake smijeha", ""]
    sat = sum(s["trajanje"] for s in rez["sastanci"]) / 3600
    L.append(f"{len(rez['sastanci'])} sastanaka, {sat * 60:.0f} min; smijeh u referenci "
             f"{sum(s['ref'] for s in rez['sastanci'])}, važnih (≥ 2 ljudi ili ≥ 1,5 s) "
             f"{sum(s['ref_vazni'] for s in rez['sastanci'])}. Zadano: prozor {rez['zadano']['prozor']:g} s, korak "
             f"{rez['zadano']['korak']:g} s, prag {rez['zadano']['prag']:g}.")
    L.append("")
    L.append("| prozor:korak | s / sat | prag | nađeno | preciznost | krivih / sat | odziv važni | odziv zajednički | odziv svi |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    f = lambda v: "–" if v is None else f"{v * 100:.0f} %"  # noqa: E731
    for k, p in rez["postavke"].items():
        for prag, r in p["pragovi"].items():
            u = r["ukupno"]
            L.append(f"| {k} | {p['s_na_sat']:.0f} | {prag} | {u['nadeno']} | {f(u['preciznost'])} | {u['krivih_na_sat']} "
                     f"| {f(u['odziv_vazni'])} | {f(u['odziv_zajednicki'])} | {f(u['odziv_svi'])} |")
    k = f"{rez['zadano']['prozor']:g}:{rez['zadano']['korak']:g}"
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


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("skini")
    s.add_argument("--izvor", required=True)
    s.add_argument("--sastanci", default=SASTANCI)
    s = sub.add_parser("mjeri")
    s.add_argument("--izvor", required=True)
    s.add_argument("--rad", required=True)
    s.add_argument("--postavke", default=POSTAVKE)
    s = sub.add_parser("tablica")
    s.add_argument("--rad", required=True)
    s.add_argument("--json")
    a = ap.parse_args()
    {"skini": cmd_skini, "mjeri": cmd_mjeri, "tablica": cmd_tablica}[a.cmd](a)


if __name__ == "__main__":
    main()
