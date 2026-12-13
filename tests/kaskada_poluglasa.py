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
                                    [--udjeli 1,0.75,0.6,0.5,0.25]

M18.1b: kaskada s granicom vremena ide po važnosti (najveći p malog modela prvi) i stane; preskočena mjesta odluči
mali model. `simuliraj_granicu`: za udio posla kaskade (1 = sve) koliko referentnih poluglasova ostaje uhvaćeno
(jezgra obrađena — veliki model; ili mali model na preskočenom mjestu pokrije barem pola poluglasa) i koliko
rezova malog modela na preskočenim mjestima nema poluglasa u referenci (lažni).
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
        out.append({"ime": pr["ime"], "trajanje": T, "p": p, "cilj": cilj, "words": words})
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


def _preklop(a, b, x, y):
    return max(0.0, min(b, y) - max(a, x))


def simuliraj_granicu(prs, udio, prag=poluglas.KASKADA_PRAG, rub=poluglas.KASKADA_RUB, pravilo="granica"):
    """M18.1b: kaskada po važnosti do `udio` posla (0–1) → {uhvaceno, poluglasova, odziv, velikim, malim, lazni,
    minuta}. `pravilo`: "granica" (granica vremena: preskoči jezgru koja bi prešla, idi dalje) ili "udio"
    (M18.1c, zadani udio u proizvodu: radi dok obrađeno < udio, poluglas.kaskada(udio=))."""
    pm, nm = poluglas.pragovi()
    uh = n = vel = mal = laz = 0
    T = 0.0
    for pr in prs:
        J = poluglas.kandidati(pr["p"], pr["trajanje"], prag, rub)
        nu = int(round(pr["trajanje"] * SR))
        posao = [sum(b - a for a, b, _, _ in poluglas_bert.prozori_oko([j], nu)) for j in J]
        vaz = poluglas.vaznost(J, pr["p"])
        red = sorted(range(len(J)), key=lambda i: (-vaz[i], J[i][0]))
        ukupno, gotovo, obr, presk = sum(posao), 0, [], []
        for i in red:   # kao poluglas.kaskada: preskoči jezgru koja bi prešla granicu, idi dalje
            if pravilo == "udio":
                preko = ukupno and gotovo >= udio * ukupno - 1e-9
            else:
                preko = ukupno and gotovo + posao[i] > udio * ukupno + 1e-9
            if preko:
                presk.append(J[i])
                continue
            gotovo += posao[i]
            obr.append(J[i])
        mali = [(a, b) for a, b, _ in poluglas.iz_vjerojatnosti(pr["p"], pr.get("words") or [], 0.0, pm, nm)
                if any(_preklop(a, b, x, y) > 0 for x, y in presk)]
        for a, b in pr["cilj"]:
            n += 1
            if pokriven((a, b), obr):
                uh += 1
                vel += 1
            elif sum(_preklop(a, b, x, y) for x, y in mali) >= 0.5 * (b - a):
                uh += 1
                mal += 1
        laz += sum(1 for a, b in mali if not any(_preklop(a, b, x, y) > 0 for x, y in pr["cilj"]))
        T += pr["trajanje"]
    return {"udio": udio, "pravilo": pravilo, "uhvaceno": uh, "poluglasova": n, "odziv": uh / n if n else None, "velikim": vel,
            "malim": mal, "lazni": laz, "minuta": T / 60}


def tablica_granice(rezultati):
    """rezultati: {ime: [simuliraj_granicu(…)]} → markdown."""
    L = ["| paket | udio posla kaskade | uhvaćeno | od toga malim | lažni rezovi malog (u minuti) |",
         "|---|---|---|---|---|"]
    for ime, rr in rezultati.items():
        for r in rr:
            zad = " (SHOFE_POLUGLAS_UDIO=brzo)" if r.get("pravilo") == "udio" else ""
            L.append(f"| {ime} | {_br(100 * r['udio'], '{:.0f}')} %{zad} | {r['uhvaceno']} / {r['poluglasova']} "
                     f"({_br(100 * (r['odziv'] or 0), '{:.0f}')} %) | {r['malim']} | {r['lazni']} "
                     f"({_br(r['lazni'] / r['minuta'] if r['minuta'] else 0)}) |")
    return "\n".join(L)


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
    s.add_argument("--udjeli", default="1,0.75,0.6,0.5,0.25",
                   help="M18.1b: udjeli posla kaskade po važnosti (granica vremena); prazno = bez te tablice")
    s.add_argument("--md")
    a = ap.parse_args(argv)
    pragovi = [float(x) for x in a.pragovi.split(",")]
    rubovi = [float(x) for x in a.rubovi.split(",")]
    udjeli = [float(x) for x in a.udjeli.split(",") if x.strip()]
    rez, gran = {}, {}
    for r in a.rad:
        prs = projekti(r)
        rez[Path(r).name] = {(pg, rb): simuliraj(prs, pg, rb) for pg in pragovi for rb in rubovi}
        if udjeli:
            gran[Path(r).name] = [simuliraj_granicu(prs, u) for u in udjeli] + [
                simuliraj_granicu(prs, poluglas.UDIO_BRZO, pravilo="udio")]   # M18.1c: SHOFE_POLUGLAS_UDIO=brzo
    md = tablica(rez)
    if gran:
        md += ("\n\n**Kaskada s granicom vremena (M18.1b): po važnosti do udjela posla, ostatak mali model**\n\n"
               + tablica_granice(gran))
    print(md)
    if a.md:
        Path(a.md).write_text(md + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
