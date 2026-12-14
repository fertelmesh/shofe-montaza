"""M19.1b2: grupiranje glasova (govornici.grupiraj + refine) bez zvuka i bez modela.

M19.1b1 je pokazao da u buci auta `grupiraj()` s `--broj` izgubi cijelog govornika i kad su odsječci savršeni
(AMI EN2002a + 10 dB: sitno 93 % → grupirano 67 %, govornik B 0 %), a u tišini isto na TS3003a (84 %).
Svaki pokušaj popravka kroz cijeli govornici.py traje ~40 min CI-ja. Zato se ulaz u grupiraj() (sitni odsječci
i glas svakog, mjerni prekidač SHOFE_GOVORNICI_GLASOVI) jednom spremi u CI-ju u „paket” zajedno s rečenicama
reference, ispiše u log kao base64, a grupiranje se zatim mjeri lokalno za sve načine u sekundi.

  python tests/mjerenje_grupiranja.py skupi GOVOR_DIR RAD [--lanac stvarni,savrseni]   (CI: pokrene govornici.py)
  python tests/mjerenje_grupiranja.py ispis PAKET [PAKET ...]                          (CI: base64 u log)
  python tests/mjerenje_grupiranja.py uvoz LOG MAPA                                     (lokalno: iz loga posla)
  python tests/mjerenje_grupiranja.py usporedi PAKET [PAKET ...] [--nacini a,b] [--json IZLAZ]

Paket (.npz): raw (od, do, sitni grozd), emb (float16), ima (ima li odsječak glas), broj (--broj), ref (JSON
rečenica reference bez riječi). Lanac `stvarni` = segmentacija i sitno grupiranje sherpa-onnxa, `savrseni` =
odsječci iz oznaka AMI-ja i isto sitno grupiranje (SHOFE_GOVORNICI_ODSJECCI, grozdovi „sherpa”).
"""
import argparse
import base64
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

OZNAKA = "SHOFE_PAKET"
KOMAD = 3000
LANCI = ("stvarni", "savrseni")
# Načini grupiranja koji se uspoređuju: ime → SHOFE_GOVORNICI_GRUPIRANJE (prazno = zadano u govornici.py)
NACINI = {"zadano": None, "staro": "staro"}


def _ref_bez_rijeci(ref):
    return {k: v for k, v in ref.items() if k != "rijeci"}


def spremi_paket(put, dump, ref, ime, lanac):
    """Dump govornici.spremi_glasove + rečenice reference (i odsječci govornika iz oznaka) → jedan .npz paket."""
    import numpy as np
    import mjerenje_govornika as mg
    d = dict(np.load(dump))
    meta = {"ime": ime, "lanac": lanac, "ref": _ref_bez_rijeci(ref),
            "odsjecci": [[round(s, 3), round(e, 3), str(g)] for s, e, g in mg._referentni_odsjecci(ref)]}
    d["meta"] = np.frombuffer(json.dumps(meta, ensure_ascii=False).encode("utf-8"), dtype=np.uint8)
    np.savez_compressed(put, **d)
    return put


def ucitaj_paket(put):
    """(meta {ime, lanac, ref}, raw, embs, broj)."""
    import numpy as np
    import govornici
    d = np.load(put)
    meta = json.loads(bytes(d["meta"]).decode("utf-8"))
    raw, embs, broj = govornici.ucitaj_glasove(put)
    return meta, raw, embs, broj


def skupi(govor_dir, rad, lanci=LANCI):
    """CI: govornici.py s --broj (stvarni lanac i/ili savršeni odsječci) uz spremanje ulaza u grupiraj()."""
    import mjerenje_govornika as mg
    import govornici
    govor_dir, rad = Path(govor_dir), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref = mg._load(govor_dir / "referenca.json")
    n = len({r["govornik"] for r in ref["recenice"]})
    proj = mg.napravi_projekt(govor_dir, rad / "projekt")
    out = []
    for lanac in lanci:
        dump = (rad / f"glasovi_{lanac}.npz").resolve()
        env = {govornici.GLASOVI_ENV: str(dump)}
        if lanac == "savrseni":
            if not ref.get("rijeci"):
                continue
            put = rad / "savrseni_odsjecci_sherpa.json"
            put.write_text(json.dumps({"grozdovi": "sherpa", "odsjecci": [[s, e, g] for s, e, g in
                                                                          mg._referentni_odsjecci(ref)]},
                                      ensure_ascii=False), encoding="utf-8")
            env[govornici.ODSJECCI_ENV] = str(put.resolve())
        gov, sek, _ = mg.pokreni(proj, n, env)
        p = spremi_paket(rad / f"paket_{govor_dir.name}_{lanac}.npz", dump, ref, govor_dir.name, lanac)
        dump.unlink(missing_ok=True)
        rl = mg.razine_lanca(ref, gov) or {}
        print(f"{govor_dir.name} [{lanac}, --broj {n}]: " + " → ".join(
            f"{k} {mg._pc(rl[k]['tocno_duge_bez_preklopa'])}" for k in mg.RAZINE if k in rl)
              + f" ({sek:.0f} s, paket {p.stat().st_size // 1024} kB)", flush=True)
        out.append(p)
    return out


def ispis(pakete, pisi=print):
    """Paket → retci `SHOFE_PAKET|ime_datoteke|i|n|base64` (komadi od KOMAD znakova, log ne voli duge retke)."""
    for p in pakete:
        p = Path(p)
        b = base64.b64encode(p.read_bytes()).decode("ascii")
        dijelovi = [b[i:i + KOMAD] for i in range(0, len(b), KOMAD)] or [""]
        for i, x in enumerate(dijelovi):
            pisi(f"{OZNAKA}|{p.name}|{i}|{len(dijelovi)}|{x}")


def uvoz(log_tekst, mapa):
    """Retci iz ispis() (i s vremenskim oznakama loga GitHub Actionsa ispred) → paketi u mapi."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    dijelovi = {}
    for red in log_tekst.splitlines():
        j = red.find(OZNAKA + "|")
        if j < 0:
            continue
        try:
            _, ime, i, n, x = red[j:].strip().split("|", 4)
        except ValueError:
            continue
        dijelovi.setdefault(Path(ime).name, {})[int(i)] = (int(n), x)
    out = []
    for ime, d in sorted(dijelovi.items()):
        n = next(iter(d.values()))[0]
        if sorted(d) != list(range(n)):
            print(f"{ime}: nepotpun ({len(d)} / {n} komada)", file=sys.stderr)
            continue
        p = mapa / ime
        p.write_bytes(base64.b64decode("".join(d[i][1] for i in range(n))))
        out.append(p)
    return out


def ocijeni_paket(meta, raw, embs, broj, nacin=None):
    """Grupiranje i refine na paketu za jedan način; vrati razine grupirano / konacno kao mjerenje_govornika."""
    import mjerenje_govornika as mg
    import govornici
    stari = os.environ.get(govornici.GRUPIRANJE_ENV)
    if nacin:
        os.environ[govornici.GRUPIRANJE_ENV] = nacin
    else:
        os.environ.pop(govornici.GRUPIRANJE_ENV, None)
    try:
        info = {}
        gr = govornici.grupiraj(raw, embs, n=broj, info=info)
        ko = govornici.refine(None, gr, None, embs=embs)
    finally:
        if stari is None:
            os.environ.pop(govornici.GRUPIRANJE_ENV, None)
        else:
            os.environ[govornici.GRUPIRANJE_ENV] = stari
    rb = meta["ref"]
    ods = lambda xs: [{"od": s, "do": e, "govornik": str(k)} for s, e, k in xs]
    out = {"grupirano": mg._sazetak_razine(rb, ods(gr)), "konacno": mg._sazetak_razine(rb, ods(ko)),
           "govornika": len({k for *_, k in ko})}
    # sitno (gornja granica grupiranja): svaki sitni grozd s govornikom po većini
    refs = [tuple(x) for x in meta.get("odsjecci") or
            sorted((float(r["s"]), float(r["e"]), r["govornik"]) for r in rb["recenice"])]
    glas = mg.glas_odsjecka(raw, refs)
    po = {}
    for (s, e, k), v in zip(raw, glas):
        if v is not None:
            po.setdefault(k, {}).setdefault(v, 0.0)
            po[k][v] += e - s
    vecina = {k: max(sorted(d, key=str), key=d.get) for k, d in po.items()}
    out["sitno"] = mg._sazetak_razine(rb, [{"od": s, "do": e, "govornik": str(vecina[k])}
                                           for s, e, k in raw if k in vecina])
    return out


def _pc(x):
    return "—" if x is None else f"{x * 100:.0f} %"


def _najlosiji(r):
    pg = {g: v for g, v in (r.get("po_glasu") or {}).items() if v is not None}
    if not pg:
        return "—"
    g = min(sorted(pg), key=pg.get)
    return f"{g} {_pc(pg[g])}"


def usporedi(pakete, nacini=None):
    """Tablica: za svaki paket i način grupirano / konačno (duge bez preklopa) i najlošiji govornik."""
    nacini = nacini or list(NACINI)
    redovi, zapisi = [], []
    for p in pakete:
        meta, raw, embs, broj = ucitaj_paket(p)
        prvi = None
        for ime in nacini:
            r = ocijeni_paket(meta, raw, embs, broj, NACINI.get(ime, ime))
            if prvi is None:
                prvi = r
                redovi.append(f"| {meta['ime']} · {meta['lanac']} | sitno | {_pc(r['sitno']['tocno_duge_bez_preklopa'])}"
                              f" | | {_najlosiji(r['sitno'])} | |")
            redovi.append(f"| | {ime} | {_pc(r['grupirano']['tocno_duge_bez_preklopa'])} | "
                          f"{_pc(r['konacno']['tocno_duge_bez_preklopa'])} | {_najlosiji(r['grupirano'])} | "
                          f"{_najlosiji(r['konacno'])} |")
            zapisi.append({"paket": Path(p).name, "ime": meta["ime"], "lanac": meta["lanac"], "nacin": ime,
                           "sitno": r["sitno"]["tocno_duge_bez_preklopa"],
                           "grupirano": r["grupirano"]["tocno_duge_bez_preklopa"],
                           "konacno": r["konacno"]["tocno_duge_bez_preklopa"],
                           "po_glasu_grupirano": r["grupirano"]["po_glasu"],
                           "po_glasu_konacno": r["konacno"]["po_glasu"], "govornika": r["govornika"]})
    zag = ("| snimka · lanac | način | grupirano | konačno (refine) | najlošiji govornik grupirano | konačno |\n"
           "|---|---|---|---|---|---|")
    return zag + "\n" + "\n".join(redovi), zapisi


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("skupi")
    s.add_argument("govor")
    s.add_argument("rad")
    s.add_argument("--lanac", default=",".join(LANCI))
    i = sub.add_parser("ispis")
    i.add_argument("pakete", nargs="+")
    u = sub.add_parser("uvoz")
    u.add_argument("log")
    u.add_argument("mapa")
    c = sub.add_parser("usporedi")
    c.add_argument("pakete", nargs="+")
    c.add_argument("--nacini", default=None)
    c.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "skupi":
        skupi(a.govor, a.rad, [x for x in a.lanac.split(",") if x])
    elif a.cmd == "ispis":
        ispis(a.pakete)
    elif a.cmd == "uvoz":
        for p in uvoz(Path(a.log).read_text(encoding="utf-8", errors="replace"), a.mapa):
            print(p)
    else:
        tab, zapisi = usporedi(a.pakete, a.nacini.split(",") if a.nacini else None)
        print(tab)
        if a.json:
            Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
