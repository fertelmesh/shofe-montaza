"""M17.2d2d2: sažetak CI posla `poluglas_preuzimanje.yml` — pravo skidanje velikog modela poluglasa
(`doctor.py --preuzmi poluglas`) i `poluglas_bert.py --mjeri` na kratkoj snimci iz Sabora, na Linuxu i Windowsu.

Ulaz: po jedna mapa po poslu s `mjerenje.json` (iz `poluglas_bert.py --mjeri`), `skidanje.json`
({"sekundi": …, "mb": …}) i (M17.2d2f) `mjerenje_niti2.json` (isto s 2 niti). Izlaz: tablica po poslu, tablica po
procesoru (brzina ovisi o stroju koji runner dobije, ponajviše o VNNI-ju) + provjere:
  - na svakom sustavu nađen barem `najmanje` poluglas (Sabor ima ~2 u minuti; 0 = model ili ulaz pokvaren),
  - Linux i Windows se slažu (F1 po preklapanju intervala ≥ `f1_min`; int8 ovisi malo o procesoru).

  python tests/poluglas_preuzimanje.py skini MAPA        doctor.py --preuzmi poluglas (vrijeme → MAPA/skidanje.json),
                                                       pa još jednom: drugi put ne smije skidati
  python tests/poluglas_preuzimanje.py sazetak MAPA [MAPA …] [--najmanje 1] [--f1 0.9] [--md sazetak.md]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "shofe-montaza" / "scripts"


def slaganje(a, b):
    """F1 po preklapanju: pogodak iz `a` = preklapa se s nekim iz `b` i obrnuto. Oba prazna = 1."""
    if not a and not b:
        return 1.0

    def ima(x, L):
        return any(min(x[1], y[1]) - max(x[0], y[0]) > 0 for y in L)
    odziv = sum(ima(x, b) for x in a) / len(a) if a else 0.0
    prec = sum(ima(y, a) for y in b) / len(b) if b else 0.0
    return 0.0 if odziv + prec == 0 else 2 * odziv * prec / (odziv + prec)


def ucitaj(mapa):
    mapa = Path(mapa)
    m = json.loads((mapa / "mjerenje.json").read_text(encoding="utf-8"))
    sk = mapa / "skidanje.json"
    m["skidanje"] = json.loads(sk.read_text(encoding="utf-8")) if sk.is_file() else {}
    n2 = mapa / "mjerenje_niti2.json"
    m["niti2"] = json.loads(n2.read_text(encoding="utf-8")) if n2.is_file() else {}
    m["ime"] = mapa.name.removeprefix("mjerenje-")
    return m


def _br(x, f="{:.1f}"):
    return "?" if x is None else f.format(x).replace(".", ",")


def _vnni(v):
    return "da" if v is True else ("ne" if v is False else "?")


def po_procesoru(mjerenja):
    """M17.2d2f: [(procesor, vnni, sustavi, broj poslova, prosjek s / min, prosjek s / min s 2 niti)]."""
    grupe = {}
    for m in mjerenja:
        k = (m.get("procesor") or "?", m.get("vnni"))
        grupe.setdefault(k, []).append(m)
    out = []
    for (cpu, vnni), L in grupe.items():
        s = [m["s_po_minuti"] for m in L if m.get("s_po_minuti") is not None]
        s2 = [m["niti2"]["s_po_minuti"] for m in L if (m.get("niti2") or {}).get("s_po_minuti") is not None]
        out.append((cpu, vnni, sorted({str(m.get("sustav")) for m in L}), len(L),
                    sum(s) / len(s) if s else None, sum(s2) / len(s2) if s2 else None))
    return sorted(out, key=lambda r: (r[4] is None, r[4] or 0))


def sazetak(mjerenja, najmanje=1, f1_min=0.9):
    """→ (markdown, [greške])."""
    red = ["| posao | procesor | VNNI | jezgri / niti | skidanje | učitavanje | s po minuti zvuka | s 2 niti | "
           "vrh RAM-a | poluglasova |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    greske = []
    for m in mjerenja:
        sk = m.get("skidanje") or {}
        mb_s = (sk["mb"] / sk["sekundi"]) if sk.get("sekundi") and sk.get("mb") else None
        skid = (f"{_br(sk.get('sekundi'), '{:.0f}')} s ({_br(mb_s, '{:.0f}')} MB/s)" if sk.get("sekundi") is not None
                else "?")
        ram = None if m.get("vrh_ram_mb") is None else m["vrh_ram_mb"] / 1024
        red.append(f"| {m['ime']} ({m.get('sustav')}) | {m.get('procesor') or '?'} | {_vnni(m.get('vnni'))} | "
                   f"{m.get('jezgri')} / {m.get('niti')} | {skid} | "
                   f"{_br(m.get('ucitavanje_s'))} s | {_br(m.get('s_po_minuti'))} s | "
                   f"{_br((m.get('niti2') or {}).get('s_po_minuti'))} s | {_br(ram)} GB | "
                   f"{m['poluglasova']} u {_br(m.get('minuta'))} min |")
        if m["poluglasova"] < najmanje:
            greske.append(f"{m['ime']}: {m['poluglasova']} poluglasova (očekivano ≥ {najmanje})")
    red += ["", "| procesor | VNNI | sustav | poslova | s po minuti (prosjek) | s 2 niti |", "|---|---|---|---|---|---|"]
    for cpu, vnni, sustavi, n, s, s2 in po_procesoru(mjerenja):
        red.append(f"| {cpu} | {_vnni(vnni)} | {', '.join(sustavi)} | {n} | {_br(s)} s | {_br(s2)} s |")
    out = red[:]
    parovi = []
    for a, b in itertools.combinations(mjerenja, 2):
        f1 = slaganje([tuple(x) for x in a["poluglasovi"]], [tuple(x) for x in b["poluglasovi"]])
        parovi.append((f1, a["ime"], b["ime"]))
        if f1 < f1_min:
            greske.append(f"{a['ime']} ↔ {b['ime']}: F1 {f1:.3f} < {f1_min}")
    if parovi:
        f1, a, b = min(parovi)
        out += ["", f"Slaganje poslova ({len(parovi)} parova): najmanji F1 {_br(f1, '{:.3f}')} ({a} ↔ {b})"]
    if greske:
        out += ["", "**Greške:**"] + [f"- {g}" for g in greske]
    return "\n".join(out) + "\n", greske


def _doctor(*arg):
    env = dict(os.environ, PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py"), *arg], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    print(r.stdout + r.stderr, flush=True)
    return r


def skini(mapa):
    """Pravo skidanje kroz proizvod (kao Marko): `doctor.py --preuzmi poluglas`, vrijeme i veličina; drugi poziv
    mora odmah reći [OK] bez skidanja. → 0 / 1."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    r = _doctor("--preuzmi", "poluglas")
    sek = time.perf_counter() - t0
    if r.returncode or "[OK] poluglas" not in r.stdout:
        print("skidanje nije uspjelo")
        return 1
    put = Path(r.stdout.strip().splitlines()[-1].strip())
    mb = put.stat().st_size / 1e6 if put.is_file() else None
    (mapa / "skidanje.json").write_text(json.dumps({"sekundi": round(sek, 1), "mb": mb and round(mb)}),
                                        encoding="utf-8")
    t0 = time.perf_counter()
    r2 = _doctor("--preuzmi", "poluglas")
    if r2.returncode or "Skidam" in r2.stdout or time.perf_counter() - t0 > 30:
        print("drugi poziv je ponovo skidao ili pukao")
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="naredba", required=True)
    s1 = sp.add_parser("skini")
    s1.add_argument("mapa")
    s2 = sp.add_parser("sazetak")
    s2.add_argument("mape", nargs="+")
    s2.add_argument("--najmanje", type=int, default=1)
    s2.add_argument("--f1", type=float, default=0.9)
    s2.add_argument("--md")
    a = ap.parse_args(argv)
    if a.naredba == "skini":
        return skini(a.mapa)
    md, greske = sazetak([ucitaj(m) for m in a.mape], a.najmanje, a.f1)
    print(md)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    return 1 if greske else 0


if __name__ == "__main__":
    sys.exit(main())
