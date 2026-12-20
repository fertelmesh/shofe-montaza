"""M23.4b3a: lažna točka u buci auta — je li Parakeetova vjerojatnost točke (`pk`) razdvaja od prave?

Na paketu isječaka (`mjerenje_isjecaka.py izvoz`, Shofe ≥ 0.99.77: riječi s 5. stupcem `pk`) svaki kraj rečenice
kako ga vidi Shofe (`sadrzaj.kraj_recenice` bez pravila prijedloga / veznika) usporedi se s referencom: prava točka
(kraj rečenice zapisnika) ili lažna (usred rečenice). Za pragove `pk` i stanke: koliko lažnih bi nestalo, koliko
pravih bi se izgubilo (rezultat M23.4b3a: ne razdvaja, pravilo nije u proizvodu).
`predlozi` pusti isjecci.py predlozi bez pravila prijedloga / veznika (SHOFE_TOCKA_RIJEC=0) i s njim (zadano) i
ocijeni po pravilima M12.1a; uz to koliko lažnih i pravih krajeva rečenice pravilo makne.

    python tests/tocke_buka.py pk PAKET [--json IZLAZ]
    python tests/tocke_buka.py predlozi PAKET [--json IZLAZ]
"""
import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_isjecaka as M  # noqa: E402
import sadrzaj  # noqa: E402

PRAGOVI = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
STANKE = (0.5, 1.0, 99.0)


@contextmanager
def okolina(**kv):
    staro = {k: os.environ.get(k) for k in kv}
    try:
        for k, v in kv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in staro.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def tocke_s_pk(X):
    """Svaki kraj rečenice koji Shofe vidi (bez pravila pk) na riječi poravnatoj s referencom →
    [{i, pk, pauza, prava, tekst}]."""
    W = X["words"]
    out = []
    with okolina(SHOFE_TOCKA_RIJEC="0"):
        for i, j in enumerate(X["mapa"]):
            if j is None or not sadrzaj.kraj_recenice(W, i):
                continue
            pauza = round(W[i + 1]["s"] - W[i]["e"], 2) if i + 1 < len(W) else 99.0
            out.append({"i": i, "pk": W[i].get("pk"), "pauza": pauza, "prava": bool(X["rr"][j]["kraj"]),
                        "tekst": " ".join(x["w"] for x in W[max(0, i - 5):i + 1]) + " | "
                        + " ".join(x["w"] for x in W[i + 1:i + 4])})
    return out


def _kvantili(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    q = lambda f: xs[min(len(xs) - 1, int(f * len(xs)))]  # noqa: E731
    return {"n": len(xs), "min": xs[0], "q25": q(0.25), "medijan": q(0.5), "q75": q(0.75), "max": xs[-1]}


def razdvajanje(tocke, pragovi=PRAGOVI, stanke=STANKE):
    """Za svaki (prag, stanka): koliko lažnih točaka pravilo makne i koliko pravih izgubi."""
    prave = [t for t in tocke if t["prava"]]
    lazne = [t for t in tocke if not t["prava"]]
    red = []
    for st in stanke:
        for p in pragovi:
            makne = lambda t: t["pk"] is not None and t["pk"] < p and t["pauza"] < st  # noqa: E731
            red.append({"prag": p, "stanka": st, "laznih_maknuto": sum(map(makne, lazne)),
                        "pravih_izgubljeno": sum(map(makne, prave))})
    return {"pravih": len(prave), "laznih": len(lazne), "s_pk": sum(t["pk"] is not None for t in tocke),
            "pk_prave": _kvantili([t["pk"] for t in prave]), "pk_lazne": _kvantili([t["pk"] for t in lazne]),
            "pragovi": red}


def analiziraj_paket(paket):
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for r in M.uvoz(paket, Path(tmp)):
            X = M._ucitaj_rad(r)
            t = tocke_s_pk(X)
            out[r.name] = {"tocke": t, **razdvajanje(t)}
    return out


def ispis_pk(rez, ispis=print):
    for ime, z in rez.items():
        ispis(f"\n#### {ime}: krajeva rečenice {z['pravih']} pravih / {z['laznih']} lažnih (s pk: {z['s_pk']})")
        ispis(f"pk pravih: {z['pk_prave']}\npk lažnih: {z['pk_lazne']}")
        ispis("| prag pk | stanka < | lažnih maknuto | pravih izgubljeno |\n|---|---|---|---|")
        for r in z["pragovi"]:
            ispis(f"| {r['prag']} | {r['stanka']} | {r['laznih_maknuto']} / {z['laznih']} | "
                  f"{r['pravih_izgubljeno']} / {z['pravih']} |")


def predlozi(paket, broj=10):
    """isjecci.py predlozi bez pravila prijedloga / veznika i s njim (bez tema i s temama iz reference) →
    pravila M12.1a i krajevi rečenice (pravih / lažnih prema referenci)."""
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for r in M.uvoz(paket, Path(tmp)):
            X = M._ucitaj_rad(r)
            teme = M.teme_iz_reference(X["ref"])
            z = {}
            for ime, env in (("bez", {"SHOFE_TOCKA_RIJEC": "0"}), ("s_pravilom", {"SHOFE_TOCKA_RIJEC": None})):
                with okolina(**env):
                    z[ime] = {var: M.predlozi_na_kopiji(r, tm, None, broj)
                              for var, tm in (("bez_tema", None), ("s_temama", teme))}
                    W, mapa, rr = X["words"], X["mapa"], X["rr"]
                    tt = {"tocnih": 0, "laznih": 0}
                    for i, j in enumerate(mapa):
                        if j is not None and sadrzaj.kraj_recenice(W, i):
                            tt["tocnih" if rr[j]["kraj"] else "laznih"] += 1
                    z[ime]["tocke"] = tt
            out[r.name] = z
    return out


def ispis_predloga(rez, ispis=print):
    for ime, z in rez.items():
        ispis(f"\n#### {ime}")
        ispis("| | bez pravila | s pravilom prijedloga / veznika |\n|---|---|---|")
        for var in ("bez_tema", "s_temama"):
            a, b = z["bez"][var], z["s_pravilom"][var]
            ispis(f"| po pravilima, {var.replace('_', ' ')} | {a['objavljivo']} / {a['isjecaka']} | "
                  f"{b['objavljivo']} / {b['isjecaka']} |")
        ispis(f"| krajevi rečenice: pravih / lažnih | {z['bez']['tocke']['tocnih']} / {z['bez']['tocke']['laznih']} | "
              f"{z['s_pravilom']['tocke']['tocnih']} / {z['s_pravilom']['tocke']['laznih']} |")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("pk")
    a.add_argument("paket")
    a.add_argument("--json")
    b = sub.add_parser("predlozi")
    b.add_argument("paket")
    b.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "pk":
        rez = analiziraj_paket(a.paket)
        ispis_pk(rez)
    else:
        rez = predlozi(a.paket)
        ispis_predloga(rez)
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
