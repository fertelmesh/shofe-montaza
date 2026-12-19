"""M22.2: koliko je whisper u buci auta nestalan — isti reelovi, isti kod, različiti runneri (i SNR).

Whisper turbo na CPU-u ne da iste riječi iz pokretanja u pokretanje (drugi procesor, druge niti): na istom mjestu
(isto_reel1 misao 8) je dosad bila petlja „Hvala i …” (M20.3), ništa (M21.1b3) i YouTube izmišljotina (M21.4b).
`pokusaji.yml` (ulazi `buka`, `slusatelj` = 1) pokrenut nekoliko puta na istom commitu → po jedan PAKET BUKA iz
loga; paket od M22.2 nosi i procesor (`stroj`). Za svaki paket isto što bi Marko dobio (plan.py je pravi):

  * pokušaji izbačeni / ukupno, krivo izbačenih misli, okrnjenih, promašeni pokušaji (reel, misao);
  * whisperove izmišljotine i petlje: M10.8 (`obrada.izmisljotine`: zamijenjeno / izbačeno / zadržano), drugi
    slušatelj (`obrada.drugi_izmisljotine`, `obrada.drugi_petlje`) i **YouTube fraze koje su ostale u titlu**
    (titl kako ga render složi, `slusatelj.IZM_FRAZE`);
  * titl prije Claudea: krivih riječi u minuti (Levenshtein prema referenci, kao `mjerenje_ispravka.py`) i
    bez jednakovrijednih zapisa.

Cilj (ROADMAP M22.2): 0 YouTube fraza u titlu, pokušaji ≥ 49 / 50 na svakom pokretanju.

  python tests/mjerenje_nestalnosti.py tablica NAZIV=paket_buka.json.gz [NAZIV=…] --rad RAD [--json DAT]
"""
import argparse
import gzip
import json
import re
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402
import slusatelj  # noqa: E402

CILJ_POKUSAJI = 49 / 50
_SNR = re.compile(r"buka auta ([\d.]+) dB")


def _paket(p):
    return json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))


def fraze_u_tekstu(tekst, fraze=slusatelj.IZM_FRAZE):
    """YouTube fraze u tekstu (po tokenima, kao `slusatelj.ima_frazu`) → popis pronađenih (s ponavljanjem).
    Kraća fraza unutar dulje pronađene („što pratite” u „hvala što pratite”) se ne broji dvaput."""
    t = " " + " ".join(slusatelj.tokeni(tekst)) + " "
    out = []
    for f in sorted(fraze, key=len, reverse=True):
        while f" {f}" in t:
            out.append(f)
            t = t.replace(f" {f}", " ⋯", 1)
    return out


def stroj(paket):
    """Procesor iz paketa (od M22.2) → dict ili None (stariji paket)."""
    for d in paket.values():
        if d.get("stroj"):
            return d["stroj"]
    return None


def snr(paket):
    for d in paket.values():
        m = _SNR.search((d.get("referenca") or {}).get("izvor") or "")
        if m:
            return float(m.group(1))
    return None


def mjeri_paket(paket_put, rad):
    """Jedan PAKET BUKA → sažetak pokretanja (vidi docstring modula)."""
    paket = _paket(paket_put)
    radovi = mn._radovi(str(paket_put), rad)
    z = {"stroj": stroj(paket), "snr": snr(paket), "reelova": len(radovi), "pokusaja": 0, "izbaceno": 0,
         "krivo": 0, "okrnjeno": 0, "promaseni": [], "m10_8": {}, "drugi_izmisljotine": 0, "drugi_petlje": 0,
         "fraze_u_titlu": [], "pogresaka": 0, "jednakovrijedno": 0, "minuta": 0.0, "reelovi": {}}
    for ime, r in sorted(radovi.items()):
        rez = mp.ocijeni_rad(r)
        for k in ("pokusaja", "izbaceno", "krivo", "okrnjeno"):
            z[k] += rez[k]
        z["promaseni"] += [(ime, u["misao"]) for u in rez["uzimanja"]
                           if u["uloga"] == "pokusaj" and not u["izbacen"]]
        ob = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8")).get("obrada") or {}
        izm = ob.get("izmisljotine") or {}
        for x in (izm.get("popis") or []) if isinstance(izm, dict) else []:
            z["m10_8"][x.get("odluka", "?")] = z["m10_8"].get(x.get("odluka", "?"), 0) + 1
        z["drugi_izmisljotine"] += (ob.get("drugi_izmisljotine") or {}).get("izmisljotina", 0)
        z["drugi_petlje"] += (ob.get("drugi_petlje") or {}).get("petlji", 0)
        pr = mi.pripremi_reel(r)
        o = mi.ocijeni_reel(pr)
        fr = fraze_u_tekstu(pr.get("titl") or " ".join(s["tekst"] for s in pr["odsjecci"]))
        z["fraze_u_titlu"] += [(ime, f) for f in fr]
        z["pogresaka"] += o["pogresaka"]
        z["jednakovrijedno"] += o["jednakovrijedno"]
        z["minuta"] += pr["minuta"]
        z["reelovi"][ime] = {"izbaceno": rez["izbaceno"], "pokusaja": rez["pokusaja"], "krivo": rez["krivo"],
                             "pogresaka": o["pogresaka"], "minuta": pr["minuta"], "fraze": fr}
    z["minuta"] = round(z["minuta"], 2)
    z["u_minuti"] = round(z["pogresaka"] / max(1e-6, z["minuta"]), 1)
    z["jednakovrijedno_u_minuti"] = round(z["jednakovrijedno"] / max(1e-6, z["minuta"]), 1)
    z["prolazi"] = (not z["fraze_u_titlu"] and z["pokusaja"] > 0
                    and z["izbaceno"] / z["pokusaja"] >= CILJ_POKUSAJI - 1e-9)
    return z


def _opis_stroja(s):
    if not s:
        return "? (paket prije M22.2)"
    return f"{s.get('procesor', '?')}, {s.get('jezgri', '?')} jezgri"


def tablica(rezultati):
    """rezultati = [(naziv, mjeri_paket(...))] → markdown."""
    redci = ["| pokretanje | procesor | SNR | pokušaji | krivo / okrnjeno | M10.8 | drugi: izmišljotine / petlje | "
             "YouTube fraze u titlu | titl prije Claudea / min (jednakovrijedno) | cilj |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for naziv, z in rezultati:
        m108 = ", ".join(f"{k} {v}" for k, v in sorted(z["m10_8"].items())) or "–"
        fr = "; ".join(f"{i}: „{f}”" for i, f in z["fraze_u_titlu"]) or "0"
        snr_ = "–" if z["snr"] is None else f"{z['snr']:g} dB"
        redci.append(f"| {naziv} | {_opis_stroja(z['stroj'])} | {snr_} | {z['izbaceno']} / {z['pokusaja']} | "
                     f"{z['krivo']} / {z['okrnjeno']} | {m108} | {z['drugi_izmisljotine']} / {z['drugi_petlje']} | "
                     f"{fr} | {z['u_minuti']:.1f} ({z['jednakovrijedno_u_minuti']:.1f}) | "
                     f"{'✅' if z['prolazi'] else '❌'} |")
    prom = [(n, i, m) for n, z in rezultati for i, m in z["promaseni"]]
    redci += ["", "Cilj: 0 YouTube fraza u titlu i pokušaji ≥ 49 / 50 (98 %) na svakom pokretanju."]
    if prom:
        redci += ["", "Promašeni pokušaji: " + "; ".join(f"{n} {i} misao {m}" for n, i, m in prom)]
    return "\n".join(redci)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tablica")
    t.add_argument("paketi", nargs="+", help="NAZIV=paket_buka.json.gz")
    t.add_argument("--rad", required=True)
    t.add_argument("--json")
    a = ap.parse_args(argv)
    rez = []
    for x in a.paketi:
        naziv, _, put = x.rpartition("=")
        naziv = naziv or Path(put).parent.name
        rez.append((naziv, mjeri_paket(put, Path(a.rad) / naziv)))
    print(tablica(rez))
    if a.json:
        Path(a.json).write_text(json.dumps(dict(rez), ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
