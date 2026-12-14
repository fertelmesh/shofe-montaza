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
  python tests/mjerenje_grupiranja.py granice PAKET [PAKET ...] [--nacin N] [--json IZLAZ] (M19.1b2b: granice glasa)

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
# Načini grupiranja koji se uspoređuju: ime → mjerni prekidači govornici.py (prazno = zadano). Niz umjesto
# rječnika = SHOFE_GOVORNICI_GRUPIRANJE (kao do M19.1c1). M19.1c2: centar_* = SHOFE_GOVORNICI_CENTAR.
NACINI = {"zadano": {}, "staro": {"SHOFE_GOVORNICI_GRUPIRANJE": "staro"},
          "centar_svi": {"SHOFE_GOVORNICI_CENTAR": "svi"},
          "centar_sitni": {"SHOFE_GOVORNICI_CENTAR": "sitni"},
          "centar_grupe": {"SHOFE_GOVORNICI_CENTAR": "grupe"},
          # uvjetno: samo kad su govornici prvog grupiranja međusobno slični (buka), vidi govornici.CENTAR_PRAG_ENV
          "uvjet_svi": {"SHOFE_GOVORNICI_CENTAR": "svi", "SHOFE_GOVORNICI_CENTAR_PRAG": "0.45"},
          "uvjet_sitni": {"SHOFE_GOVORNICI_CENTAR": "sitni", "SHOFE_GOVORNICI_CENTAR_PRAG": "0.45"},
          # M19.1b3: druga provjera (refine) s pragom prema pouzdanosti glasa (zadano je prag 0,05)
          "refine_pouzdanost": {"SHOFE_GOVORNICI_REFINE": "pouzdanost"}}
ZADANI_NACINI = ("zadano", "refine_pouzdanost")


def _prekidaci(nacin):
    """Način (None, ime iz NACINI, niz za SHOFE_GOVORNICI_GRUPIRANJE ili rječnik) → rječnik prekidača."""
    import govornici
    if not nacin:
        return {}
    if isinstance(nacin, dict):
        return dict(nacin)
    if nacin in NACINI:
        return dict(NACINI[nacin])
    return {govornici.GRUPIRANJE_ENV: nacin}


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
    prek = _prekidaci(nacin)
    imena = (govornici.GRUPIRANJE_ENV, govornici.CENTAR_ENV, govornici.CENTAR_PRAG_ENV, govornici.REFINE_ENV,
             *prek)
    stari = {k: os.environ.get(k) for k in imena}
    for k in imena:
        os.environ.pop(k, None)
    os.environ.update({k: str(v) for k, v in prek.items()})
    try:
        info = {}
        eg = govornici.centriraj(raw, embs, n=broj)   # kao diarize(): prije grupiraj() i refine()
        gr = govornici.grupiraj(raw, eg, n=broj, info=info)
        ko = govornici.refine(None, gr, None, embs=eg)
        savrsene = savrsene_skupine(meta, raw)
        ko_sav = govornici.refine(None, savrsene, None, embs=eg)
    finally:
        for k, v in stari.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    rb = meta["ref"]
    ods = lambda xs: [{"od": s, "do": e, "govornik": str(k)} for s, e, k in xs]
    out = {"grupirano": mg._sazetak_razine(rb, ods(gr)), "konacno": mg._sazetak_razine(rb, ods(ko)),
           "govornika": len({k for *_, k in ko}),
           "savrsene": mg._sazetak_razine(rb, ods(savrsene)), "savrsene_refine": mg._sazetak_razine(rb, ods(ko_sav))}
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


SUSJEDI_K = 10


def savrsene_skupine(meta, raw):
    """M19.1b3: svaki sitni odsječak dobije svog pravog govornika (oznake AMI-ja; bez oznake: većina njegovog
    sitnog grozda) — „savršeno grupiranje”, na koje se pusti refine(): koliko druga provjera sama pokvari."""
    import mjerenje_govornika as mg
    refs = [tuple(x) for x in meta.get("odsjecci") or
            sorted((float(r["s"]), float(r["e"]), r["govornik"]) for r in meta["ref"]["recenice"])]
    glas = mg.glas_odsjecka(raw, refs)
    po = {}
    for (s, e, k), g in zip(raw, glas):
        if g is not None:
            po.setdefault(k, {}).setdefault(g, 0.0)
            po[k][g] += e - s
    vecina = {k: max(sorted(d, key=str), key=d.get) for k, d in po.items()}
    return [(s, e, str(g if g is not None else vecina.get(k, "?"))) for (s, e, k), g in zip(raw, glas)]


def _cilj_f(raw, embs, oznake):
    """Cilj sfernog k-meansa F = Σ |zbroj glasova skupine × trajanje| (isti kao u govornici.zamijeni_skupine)."""
    import numpy as np
    z = {}
    for (s, e, *_), v, g in zip(raw, embs, oznake):
        if v is not None and g is not None:
            z[g] = z.get(g, 0) + v * (e - s)
    return float(sum(np.linalg.norm(x) for x in z.values()))


def granice_glasa(meta, raw, embs, k=SUSJEDI_K):
    """M19.1b2b: koliko grupiranje uopće može postići s ovim glasovima. Za razliku od `sitno` (većina oznaka unutar
    sitnog grozda — gornja granica raste s brojem sitnih grozdova, pa nije granica grupiranja u N skupina):
    - prosjek_odsjecak: svaki odsječak ide govorniku čiji je PRAVI prosječni glas (iz oznaka) najbliži
      (odsječak bez glasa: glas svog sitnog grozda) — najbolje što može refine / bilo koje grupiranje po prosjeku;
    - prosjek_sitni: isto, ali cijeli sitni grozd zajedno (jedinica grupiraj());
    - susjedi: oznaka po k najbližih odsječaka s glasom (bez sebe; glas × trajanje) — grupiranje koje gleda
      susjedstvo, a ne prosjek (spektralno, aglomerativno s prosjekom parova);
    - cilj_istina / cilj_grupirano: F za podjelu po oznakama i za grupiraj(): ako je F grupiranja već veći,
      bolja optimizacija istog cilja ne može vratiti pravu podjelu.
    Vrati {ime: točnost duge bez preklopa ili broj}, uz po_glasu za prve tri."""
    import numpy as np
    import mjerenje_govornika as mg
    import govornici
    rb = meta["ref"]
    refs = [tuple(x) for x in meta.get("odsjecci") or
            sorted((float(r["s"]), float(r["e"]), r["govornik"]) for r in rb["recenice"])]
    glas = mg.glas_odsjecka(raw, refs)
    zg, zs = {}, {}
    for (s, e, ks), v, g in zip(raw, embs, glas):
        if v is not None:
            zs[ks] = zs.get(ks, 0) + v * (e - s)
            if g is not None:
                zg[g] = zg.get(g, 0) + v * (e - s)
    if not zg:
        return {}
    imena = sorted(zg, key=str)
    C = np.stack([govornici._unit(zg[g]) for g in imena])

    def najblizi(x):
        return imena[int(np.argmax(C @ govornici._unit(x)))]

    def razina(oznake):
        return mg._sazetak_razine(rb, [{"od": s, "do": e, "govornik": str(o)}
                                       for (s, e, *_), o in zip(raw, oznake) if o is not None])

    po_odsjecku = [najblizi(v if v is not None else zs[ks]) if (v is not None or ks in zs) else None
                   for (s, e, ks), v in zip(raw, embs)]
    po_sitnom = [najblizi(zs[ks]) if ks in zs else None for s, e, ks in raw]
    idx = [i for i, v in enumerate(embs) if v is not None]
    X = np.stack([govornici._unit(embs[i]) for i in idx])
    sim = X @ X.T
    np.fill_diagonal(sim, -np.inf)
    traj = np.array([raw[i][1] - raw[i][0] for i in idx])
    susjedi = [None] * len(raw)
    for a, i in enumerate(idx):
        glasovi = {}
        for b in np.argsort(-sim[a])[:k]:
            g = glas[idx[b]]
            if g is not None:
                glasovi[g] = glasovi.get(g, 0.0) + max(float(sim[a, b]), 0.0) * traj[b]
        susjedi[i] = max(sorted(glasovi, key=str), key=glasovi.get) if glasovi else None
    out = {}
    for ime, oz in (("prosjek_odsjecak", po_odsjecku), ("prosjek_sitni", po_sitnom), ("susjedi", susjedi)):
        r = razina(oz)
        out[ime] = r["tocno_duge_bez_preklopa"]
        out[ime + "_po_glasu"] = r["po_glasu"]
    out["cilj_istina"] = round(_cilj_f(raw, embs, glas), 1)
    return out


def granice(pakete, nacin=None):
    """Tablica granica glasa po paketu (vidi granice_glasa) uz sitno / grupirano / konačno načina `nacin`
    (None = zadano; M19.1c2: s centar_* granice se računaju na centriranim glasovima)."""
    import govornici
    redovi, zapisi = [], []
    prek = _prekidaci(nacin)
    centar, prag = prek.get(govornici.CENTAR_ENV, ""), prek.get(govornici.CENTAR_PRAG_ENV)
    for p in pakete:
        meta, raw, embs0, broj = ucitaj_paket(p)
        r = ocijeni_paket(meta, raw, embs0, broj, nacin)
        embs = govornici.centriraj(raw, embs0, nacin=centar, n=broj, prag=None if prag is None else float(prag))
        gg = granice_glasa(meta, raw, embs)
        if not gg:
            continue
        gr = govornici.grupiraj(raw, embs, n=broj)
        f_gr = round(_cilj_f(raw, embs, [g for *_, g in gr]), 1)
        redovi.append(f"| {meta['ime']} · {meta['lanac']} | {_pc(r['sitno']['tocno_duge_bez_preklopa'])} | "
                      f"{_pc(gg['prosjek_odsjecak'])} | {_pc(gg['prosjek_sitni'])} | {_pc(gg['susjedi'])} | "
                      f"{_pc(r['grupirano']['tocno_duge_bez_preklopa'])} | "
                      f"{_pc(r['konacno']['tocno_duge_bez_preklopa'])} | {gg['cilj_istina']:.0f} / {f_gr:.0f} |")
        zapisi.append({"paket": Path(p).name, "ime": meta["ime"], "lanac": meta["lanac"],
                       "sitno": r["sitno"]["tocno_duge_bez_preklopa"],
                       "grupirano": r["grupirano"]["tocno_duge_bez_preklopa"],
                       "konacno": r["konacno"]["tocno_duge_bez_preklopa"], "cilj_grupirano": f_gr, **gg})
    zag = ("| snimka · lanac | sitno (većina u sitnom grozdu) | pravi prosjek glasa: odsječak | sitni grozd | "
           f"{SUSJEDI_K} susjeda | grupirano | konačno | cilj F istina / grupirano |\n|---|---|---|---|---|---|---|---|")
    return zag + "\n" + "\n".join(redovi), zapisi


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
    nacini = nacini or list(ZADANI_NACINI)
    redovi, zapisi = [], []
    for p in pakete:
        meta, raw, embs, broj = ucitaj_paket(p)
        prvi = None
        for ime in nacini:
            r = ocijeni_paket(meta, raw, embs, broj, ime)
            if prvi is None:
                prvi = r
                redovi.append(f"| {meta['ime']} · {meta['lanac']} | sitno | {_pc(r['sitno']['tocno_duge_bez_preklopa'])}"
                              f" | | {_najlosiji(r['sitno'])} | | |")
            redovi.append(f"| | {ime} | {_pc(r['grupirano']['tocno_duge_bez_preklopa'])} | "
                          f"{_pc(r['konacno']['tocno_duge_bez_preklopa'])} | {_najlosiji(r['grupirano'])} | "
                          f"{_najlosiji(r['konacno'])} | {_pc(r['savrsene']['tocno_duge_bez_preklopa'])} → "
                          f"{_pc(r['savrsene_refine']['tocno_duge_bez_preklopa'])} |")
            zapisi.append({"paket": Path(p).name, "ime": meta["ime"], "lanac": meta["lanac"], "nacin": ime,
                           "sitno": r["sitno"]["tocno_duge_bez_preklopa"],
                           "grupirano": r["grupirano"]["tocno_duge_bez_preklopa"],
                           "konacno": r["konacno"]["tocno_duge_bez_preklopa"],
                           "po_glasu_grupirano": r["grupirano"]["po_glasu"],
                           "po_glasu_konacno": r["konacno"]["po_glasu"], "govornika": r["govornika"],
                           "savrsene": r["savrsene"]["tocno_duge_bez_preklopa"],
                           "savrsene_refine": r["savrsene_refine"]["tocno_duge_bez_preklopa"]})
    zag = ("| snimka · lanac | način | grupirano | konačno (refine) | najlošiji govornik grupirano | konačno | "
           "savršene skupine → refine |\n|---|---|---|---|---|---|---|")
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
    g = sub.add_parser("granice")
    g.add_argument("pakete", nargs="+")
    g.add_argument("--nacin", default=None)
    g.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "skupi":
        skupi(a.govor, a.rad, [x for x in a.lanac.split(",") if x])
    elif a.cmd == "ispis":
        ispis(a.pakete)
    elif a.cmd == "uvoz":
        for p in uvoz(Path(a.log).read_text(encoding="utf-8", errors="replace"), a.mapa):
            print(p)
    elif a.cmd == "granice":
        tab, zapisi = granice(a.pakete, a.nacin)
        print(tab)
        if a.json:
            Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        tab, zapisi = usporedi(a.pakete, a.nacini.split(",") if a.nacini else None)
        print(tab)
        if a.json:
            Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
