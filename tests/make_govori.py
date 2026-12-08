"""M12.1a: dulja snimka PRAVOG govora s više tema — cijeli govori zastupnika iz VoxPopuli hr (CC0) jedan za drugim.

SPEC modul 7 („od 10 prijedloga barem 5 bi objavio bez izmjena"): isjecci.py je dosad provjeren na sintetskom
govoru i izmišljenom transkriptu. Za isječke treba ono što FLEURS nema — povezan govor u kojem misao traje više
rečenica, a tema se mijenja. VoxPopuli (Europski parlament) dijeli svaki govor na snimke od ~5–25 s; id snimke
nosi govor i redni broj („20180313-0900-PLENARY-15-hr_20180313-16:14:53_3" = govor „…16:14:53", snimka 3). Govor
se ovdje složi natrag: snimke redom, samo govori kojima su sve snimke od 0 nadalje u skupu (bez rupe) — jedan
govor (~1–2 min) = jedna tema. Govori istog zastupnika idu zaredom (prednost onima s najviše govora), kao kad
Marko priča o više stvari zaredom.

Stanke: unutar govora 0,15–0,5 s (VoxPopuli reže snimke na stankama), između govora 0,6–1,5 s (promjena teme bez
duge tišine — teže nego jasna stanka). Svaka snimka obrezana na govor ±0,15 s i izjednačena na −26 dBFS (kao
make_voxpopuli_razgovor.py), tihi šum ispod svega.

Izlaz: IZLAZ/govor.wav (16 kHz mono) + referenca.json:
  {trajanje, izvor, govori: [{id, govornik, s, e, snimki, tekst}],
   snimke: [{id, govor, s, e, t}],
   recenice: [{t, govor, prva_snimka, zadnja_snimka}]}
Rečenice: raw_text VoxPopulija ima interpunkciju; rečenica završava na . ! ? … ispred velikog slova/broja ili na
kraju govora (snimka sama po sebi nije kraj rečenice). Mjerenje: tests/mjerenje_isjecaka.py.
Ništa od VoxPopulija se ne sprema u repozitorij.

  python tests/make_govori.py IZLAZ --minuta 20 [--izvor voxpopuli_izvor] [--dio test] [--sjeme 5]
  python tests/make_govori.py popis --izvor voxpopuli_izvor [--dio test]   # cijeli govori u izvoru po zastupniku
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_voxpopuli_razgovor as vp  # noqa: E402
from make_fleurs_govor import CILJ_DB, SUM, izjednaci  # noqa: E402
from make_fleurs_razgovor import obrezi  # noqa: E402

SR = vp.SR
STANKA_UNUTAR = (0.15, 0.5)
STANKA_IZMEDU = (0.6, 1.5)
NAJMANJE_SNIMKI = 3          # govor od barem 3 snimke (~30 s+): kraći ne nosi zaokruženu misao za isječak
_KRAJ = re.compile(r"[.!?…]+[\"'»“”)]*$")


def kljuc_govora(rid):
    """(govor, redni broj snimke) iz VoxPopuli id-a; (None, None) ako id nije tog oblika."""
    rid = str(rid)
    if "_" not in rid:
        return None, None
    g, n = rid.rsplit("_", 1)
    return (g, int(n)) if n.isdigit() else (None, None)


_KVACICE = set("čćžšđČĆŽŠĐ")


_KRATICE = {"g", "gđa", "gđo", "gđe", "tj", "npr", "itd", "itsl", "br", "dr", "st", "sv", "mr", "prof", "god", "tzv",
            "odn", "usp", "str", "čl", "toč", "mil", "mlrd", "kn", "min", "sl"}


def citljiv_tekst(tekst):
    """False za pokvaren raw_text snimke (dio VoxPopulija: mala slova, slova s kvačicama izbačena — „gospoo
    predsjednice granini spor", „Europu. ove zemlje jo uvijek", „two. thousand and nine"): malo slovo iza točke
    (osim iza kratice „g.", „tj." …) ili, na tekstu od 60 znakova naviše, ni velikog slova ni kvačice."""
    t = str(tekst)
    for m in re.finditer(r"(\S*)[.!?] [a-zčćžšđ]", t):
        prije = m.group(1).lower().strip("(\"'„“")
        if prije not in _KRATICE and not prije.isdigit():  # „g. predsjedniče", „2. sjednica" su u redu
            return False
    return len(t) < 60 or any(c.isupper() or c in _KVACICE for c in t)


def govor_citljiv(snimke_teksta):
    """Sve snimke govora čitljive, a dulji govor ima barem jednu kvačicu (cijeli govor bez kvačica = pokvaren)."""
    t = " ".join(snimke_teksta)
    return all(citljiv_tekst(x) for x in snimke_teksta) and (len(t) < 150 or any(c in _KVACICE for c in t))


def cijeli_govori(redci, najmanje=NAJMANJE_SNIMKI):
    """{govor: [redak, …]} — samo govori sa snimkama 0, 1, …, n-1 bez rupe (n ≥ `najmanje`), jednim govornikom i
    čitljivim tekstom. Isti govor pod dva id-a („…PLENARY-13-hr_20180612-16:32:33" i „…PLENARY-hr_20180612-16:32:33",
    isti tekst) ostaje jednom."""
    po = {}
    for r in redci:
        g, n = kljuc_govora(r["id"])
        if g is not None and r.get("tekst"):
            po.setdefault(g, {})[n] = r
    out = {}
    for g, d in po.items():
        n = len(d)
        if n < najmanje or sorted(d) != list(range(n)):
            continue
        rs = [d[i] for i in range(n)]
        if len({r["govornik"] for r in rs}) != 1 or not govor_citljiv([r["tekst"] for r in rs]):
            continue
        out[g] = rs
    vidjeni, jednom = set(), {}
    for g in sorted(out):
        k = (out[g][0]["govornik"], " ".join(r["tekst"] for r in out[g]))
        if k not in vidjeni:
            vidjeni.add(k)
            jednom[g] = out[g]
    return jednom


def odaberi_govore(govori, minuta, sjeme=5, prosjek_s=12.0):
    """Govori za ~`minuta` min: zastupnici s najviše cijelih govora prvi, njihovi govori po vremenu; redoslijed
    zastupnika iza prvoga po `sjeme`. Trajanje se procjenjuje (`prosjek_s` po snimci) — zvuk se još ne čita.
    → [govor, …]"""
    po_glasu = {}
    for g, rs in govori.items():
        po_glasu.setdefault(rs[0]["govornik"], []).append(g)
    glasovi = sorted(po_glasu, key=lambda k: (-sum(len(govori[g]) for g in po_glasu[k]), k))
    if len(glasovi) > 1:
        ostali = glasovi[1:]
        random.Random(sjeme).shuffle(ostali)
        glasovi = glasovi[:1] + ostali
    out, t = [], 0.0
    for k in glasovi:
        for g in sorted(po_glasu[k]):
            if t >= minuta * 60:
                return out
            out.append(g)
            t += len(govori[g]) * prosjek_s
    return out


def recenice_govora(snimke_teksta):
    """[(tekst, prva, zadnja)] — rečenice preko snimki jednog govora (indeksi snimki). Kraj rečenice: riječ s
    . ! ? … iza koje dolazi riječ velikim slovom ili broj, ili kraj govora."""
    rijeci = []
    for i, t in enumerate(snimke_teksta):
        rijeci += [(w, i) for w in str(t).split()]
    out, cur = [], []
    for k, (w, i) in enumerate(rijeci):
        cur.append((w, i))
        iduca = rijeci[k + 1][0] if k + 1 < len(rijeci) else None
        if iduca is None or (_KRAJ.search(w) and (iduca.lstrip("\"'«„“(")[:1].isupper()
                                                   or iduca.lstrip("\"'«„“(")[:1].isdigit())):
            out.append((" ".join(x for x, _ in cur), cur[0][1], cur[-1][1]))
            cur = []
    return out


def slozi(govori, odabrani, snimke, sjeme=5, cilj_db=CILJ_DB):
    """(zvuk, referenca bez trajanja) — govori redom, snimke svakog govora redom."""
    rnd = random.Random(sjeme)
    dijelovi, t = [np.zeros(int(0.5 * SR), np.float32)], 0.5
    ref_gov, ref_sn, ref_rec = [], [], []
    glasovi = {}

    def stanka(a, b):
        nonlocal t
        n = int(rnd.uniform(a, b) * SR)
        dijelovi.append(np.zeros(n, np.float32))
        t += n / SR

    for gi, g in enumerate(odabrani):
        rs = govori[g]
        if gi:
            stanka(*STANKA_IZMEDU)
        s0 = t
        prva_sn = len(ref_sn)
        for k, r in enumerate(rs):
            if k:
                stanka(*STANKA_UNUTAR)
            x = izjednaci(obrezi(np.asarray(snimke[r["id"]], np.float32)), cilj_db)
            ref_sn.append({"id": r["id"], "govor": gi, "s": round(t, 3), "e": round(t + len(x) / SR, 3),
                           "t": r["tekst"]})
            dijelovi.append(x)
            t += len(x) / SR
        gov = glasovi.setdefault(rs[0]["govornik"], len(glasovi) + 1)
        ref_gov.append({"id": g, "govornik": gov, "speaker_id": rs[0]["govornik"], "spol": rs[0].get("spol"),
                        "s": round(s0, 3), "e": round(t, 3), "snimki": len(rs),
                        "tekst": " ".join(r["tekst"] for r in rs)})
        for tekst, a, b in recenice_govora([r["tekst"] for r in rs]):
            ref_rec.append({"t": tekst, "govor": gi, "prva_snimka": prva_sn + a, "zadnja_snimka": prva_sn + b})
    dijelovi.append(np.zeros(int(0.8 * SR), np.float32))
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, SUM, len(zvuk)).astype(np.float32)
    return zvuk, {"govori": ref_gov, "snimke": ref_sn, "recenice": ref_rec}


def napravi(izlaz, minuta=20.0, izvor=None, dio="test", sjeme=5, opis=None):
    izlaz = Path(izlaz)
    opis = opis or vp.preuzmi_vise(Path(izvor) if izvor else izlaz.parent / "voxpopuli_izvor", dio)
    redci, _ = vp.ucitaj_vise(opis)
    govori = cijeli_govori(redci)
    if not govori:
        raise SystemExit("nema nijednog cijelog govora u izvoru (id-ovi nisu oblika …_N?)")
    odabrani = odaberi_govore(govori, minuta, sjeme)
    ids = {r["id"] for g in odabrani for r in govori[g]}
    _, snimke = vp.ucitaj_vise(opis, ids)
    nema = [g for g in odabrani if any(r["id"] not in snimke for r in govori[g])]
    odabrani = [g for g in odabrani if g not in nema]
    zvuk, ref = slozi(govori, odabrani, snimke, sjeme)
    izlaz.mkdir(parents=True, exist_ok=True)
    vp.pisi_wav(izlaz / "govor.wav", zvuk)
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme,
           "izvor": f"{vp.IZVOR_OPIS}, {'+'.join(vp.dijelovi(dio))}", "govor": "voxpopuli_govori",
           "razina_db": CILJ_DB, "cijelih_govora_u_izvoru": len(govori), **ref, "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    gl = sorted({g["speaker_id"] for g in ref["govori"]})
    print(f"{ref['trajanje'] / 60:.1f} min, {len(ref['govori'])} govora ({len(gl)} zastupnika, "
          f"{len(govori)} cijelih govora u izvoru), {len(ref['snimke'])} snimki, {len(ref['recenice'])} rečenica; "
          f"govor {min(g['e'] - g['s'] for g in ref['govori']):.0f}–{max(g['e'] - g['s'] for g in ref['govori']):.0f} s"
          + (f"; bez zvuka preskočeno {len(nema)}" if nema else "") + f" → {izlaz}", flush=True)
    if ref["trajanje"] < minuta * 60 * 0.8:
        print(f"napomena: u izvoru premalo cijelih govora za {minuta:g} min", flush=True)
    return ref


def popis(izvor, dio="test"):
    redci, _ = vp.ucitaj_vise(vp.preuzmi_vise(Path(izvor), dio))
    govori = cijeli_govori(redci)
    po = {}
    for g, rs in govori.items():
        p = po.setdefault(rs[0]["govornik"], [0, 0])
        p[0] += 1
        p[1] += len(rs)
    print(f"{len(redci)} snimki, {len({kljuc_govora(r['id'])[0] for r in redci})} govora, "
          f"{len(govori)} cijelih (≥ {NAJMANJE_SNIMKI} snimke, bez rupe)")
    for k, (n, s) in sorted(po.items(), key=lambda kv: -kv[1][1])[:30]:
        print(f"  {k}: {n} govora, {s} snimki")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("izlaz", help="izlazna mapa ili „popis\"")
    ap.add_argument("--minuta", type=float, default=20.0)
    ap.add_argument("--izvor", default=None)
    ap.add_argument("--dio", default="test")
    ap.add_argument("--sjeme", type=int, default=5)
    a = ap.parse_args(argv)
    if a.izlaz == "popis":
        popis(a.izvor or "voxpopuli_izvor", a.dio)
        return 0
    napravi(a.izlaz, a.minuta, a.izvor, a.dio, a.sjeme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
