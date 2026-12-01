"""Koliko traje koja testna datoteka (iz JUnit XML-a koji napravi `pytest --junitxml=…`).

CI (test.yml) ovo upisuje u sažetak posla, da se vidi koje datoteke drže cijeli skup (M7.3b3). Zbraja
vrijeme poziva testova po datoteci; postavljanje modulskih pomagala (fixture) JUnit pribraja prvom testu
datoteke, pa je i to uključeno.

    python tests/trajanje_testova.py junit.xml [--top 25]
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def po_datoteci(xml_path):
    """{datoteka: (sekunde, broj testova)} iz JUnit XML-a, sortirano od najsporije."""
    root = ET.parse(xml_path).getroot()
    zbroj, broj = defaultdict(float), defaultdict(int)
    for tc in root.iter("testcase"):
        if tc.get("file"):
            ime = Path(tc.get("file").replace("\\", "/")).name
        else:   # classname = "tests.test_rezija" ili "tests.test_x.TestRazred"
            dijelovi = [d for d in (tc.get("classname") or "?").split(".") if d.startswith("test")]
            ime = (dijelovi[-1] if dijelovi else tc.get("classname") or "?") + ".py"
        zbroj[ime] += float(tc.get("time") or 0)
        broj[ime] += 1
    return dict(sorted(((k, (zbroj[k], broj[k])) for k in zbroj), key=lambda kv: -kv[1][0]))


def tablica(podaci, top=25, radnika=None):
    ukupno = sum(s for s, _ in podaci.values())
    red = [f"### Trajanje testova po datoteci — ukupno {ukupno / 60:.1f} min rada"
           + (f" ({radnika} radnika usporedno)" if radnika else ""), "",
           "| datoteka | testova | vrijeme | udio |", "|---|---|---|---|"]
    for ime, (s, n) in list(podaci.items())[:top]:
        red.append(f"| {ime} | {n} | {s:.0f} s | {100 * s / ukupno:.0f} % |" if ukupno else f"| {ime} | {n} | 0 s | |")
    return "\n".join(red) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("xml")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--radnika", type=int)
    a = ap.parse_args(argv)
    if not Path(a.xml).exists():
        print(f"(nema {a.xml} — testovi se nisu pokrenuli)")
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    print(tablica(po_datoteci(a.xml), a.top, a.radnika))
    return 0


if __name__ == "__main__":
    sys.exit(main())
