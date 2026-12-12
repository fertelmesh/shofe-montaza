"""M17.2d2g: kaskada malog i velikog modela poluglasa — simulacija na paketima `poluglasovi.yml` (bez zvuka).

Veliki model (w2v-BERT) je spor (11–30 s po minuti zvuka, M17.2d2f). Ideja: mali model (`poluglas.py`, numpy) na
NISKOM pragu nađe svako mjesto s ikakvim tragom poluglasa, veliki pogleda samo prozore oko tih mjesta
(`poluglas_bert.prozori_oko`). Koliko bi se poluglasova tada izgubilo i koliko bi posla otpalo?

Paket (`mjerenje_poluglasova.py izvoz` / `uvoz`) ima mel i razinu po 20 ms cijele snimke, transkripte projekata i
referencu (isti model u torchu, komadi ≤ 30 s). Za svaki projekt: mali model iz paketovih značajki → kandidati
(`poluglas.kandidati`) → referentni poluglas je „uhvaćen” ako ga jezgre kandidata pokriju cijelog (veliki model u
prozoru jezgra + 2 s konteksta = kao na cijeloj snimci, M17.2d2c). Posao = obrađeni zvuk s kontekstom prozora
prema cijeloj snimci kroz `komadi_s_preklopom` (`poluglas_bert.udio_obrade`).

  python tests/kaskada_poluglasa.py simuliraj RAD [RAD ...] [--pragovi 0.01,0.02,0.05] [--rubovi 0.3,1] [--md DAT]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import poluglas  # noqa: E402
import poluglas_bert  # noqa: E402

OKVIR = poluglas.OKVIR
SR = poluglas.SR


def projekti(rad, model=None):
    """Paket → [{ime, trajanje, p (mali model, konačna vjerojatnost), cilj [(od, do)] u vremenu projekta}]."""
    rad = Path(rad)
    z = np.load(rad / "znacajke.npz")
    db, mel = z["db"], z["mel"]
    meta = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    ref = json.loads((rad / "poluglasovi.json").read_text(encoding="utf-8"))["poluglasovi"]
    out = []
    for pr in meta["projekti"]:
        d = rad / pr["ime"] / "projekt"
        words = json.loads((d / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        od, T = float(pr["pomak"]), float(pr["trajanje"])
        i0, n = int(round(od / OKVIR)), int(math.ceil(T / OKVIR))
        p = poluglas.vjerojatnosti_okvira(db[i0:i0 + n], mel[i0:i0 + n], words, model=model)
        cilj = [(r["s"] - od, r["e"] - od) for r in ref if r["s"] >= od and r["e"] <= od + T]
        out.append({"ime": pr["ime"], "trajanje": T, "p": p, "cilj": cilj})
    return out


def pokriven(iv, jezgre):
    a, b = iv
    return sum(max(0.0, min(b, y) - max(a, x)) for x, y in jezgre) >= (b - a) - 1e-6


def simuliraj(prs, prag, rub):
    """→ {odziv, uhvaceno, poluglasova, udio (posla prema cijeloj snimci), pokrivenost (jezgre / trajanje)}."""
    uh = n = 0
    dio = cijelo = jezgre_s = T = 0.0
    for pr in prs:
        J = poluglas.kandidati(pr["p"], pr["trajanje"], prag, rub)
        nu = int(round(pr["trajanje"] * SR))
        c = sum(b - a for a, b, _, _ in poluglas_bert.komadi_s_preklopom(nu))
        cijelo += c
        dio += poluglas_bert.udio_obrade(J, nu) * c
        jezgre_s += sum(b - a for a, b in J)
        T += pr["trajanje"]
        n += len(pr["cilj"])
        uh += sum(pokriven(iv, J) for iv in pr["cilj"])
    return {"odziv": uh / n if n else None, "uhvaceno": uh, "poluglasova": n,
            "udio": dio / cijelo if cijelo else 0.0, "pokrivenost": jezgre_s / T if T else 0.0}


def _br(x, f="{:.2f}"):
    return "—" if x is None else f.format(x).replace(".", ",")


def tablica(rezultati):
    """rezultati: {ime: {(prag, rub): simuliraj(…)}} → markdown."""
    imena = list(rezultati)
    kljucevi = sorted({k for r in rezultati.values() for k in r})
    L = ["| prag malog | ± s | " + " | ".join(f"{i}: uhvaćeno / posao" for i in imena) + " |",
         "|---|---|" + "---|" * len(imena)]
    for k in kljucevi:
        cel = []
        for i in imena:
            r = rezultati[i].get(k)
            cel.append("—" if r is None else f"{r['uhvaceno']} / {r['poluglasova']} ({_br(100 * r['odziv'], '{:.0f}')} %)"
                       f" · {_br(100 * r['udio'], '{:.0f}')} %")
        L.append(f"| {_br(k[0], '{:g}')} | {_br(k[1], '{:g}')} | " + " | ".join(cel) + " |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("simuliraj")
    s.add_argument("rad", nargs="+")
    s.add_argument("--pragovi", default="0.01,0.02,0.05,0.1,0.3")
    s.add_argument("--rubovi", default=f"0.3,{poluglas.KASKADA_RUB:g}")
    s.add_argument("--md")
    a = ap.parse_args(argv)
    pragovi = [float(x) for x in a.pragovi.split(",")]
    rubovi = [float(x) for x in a.rubovi.split(",")]
    rez = {}
    for r in a.rad:
        prs = projekti(r)
        rez[Path(r).name] = {(pg, rb): simuliraj(prs, pg, rb) for pg in pragovi for rb in rubovi}
    md = tablica(rez)
    print(md)
    if a.md:
        Path(a.md).write_text(md + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
