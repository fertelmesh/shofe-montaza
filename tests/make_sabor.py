"""M17.2a2: dulja snimka SPONTANIJEG pravog govora — govori zastupnika u Hrvatskom saboru iz ParlaSpeech-HR 2.0.

M17.2a je mjerio poluglasove na VoxPopuliju (govori u Europskom parlamentu) i našao samo 3 u 21 min: tamo se čita.
U Saboru se raspravlja i replicira napamet, pa „eee” ima. ParlaSpeech-HR (classla / CLARIN.SI, CC BY-SA 4.0) na
HuggingFaceu je 326 parquet datoteka po ~450 MB (`data/train-NNNNN-of-00326.parquet`, ~2600 snimki = ~9 h po
datoteci, redom po datumu sjednice). Skida se SAMO JEDNA datoteka (`--datoteka`), u CI-ju; ništa se ne sprema u
repozitorij i ništa se ne isporučuje (licenca vrijedi samo za mjerenje).

Snimka (8–30 s) ima id iz ParlaMint-HR: „ParlaMint-HR_2015-12-03-0.u1_9555-9678” = istup (utterance) „…-0.u1”,
riječi 9555–9678 u njemu. Snimke istog istupa idu redom; ako iduća počinje najviše `RAZMAK_RIJECI` riječi iza kraja
prethodne, nastavak su istog govora bez izbačenog komada (ParlaSpeech izbaci komade koje nije dobro poravnao). Takav
neprekinut niz od barem 3 snimke = jedan govor, presječen na ~`NAJDULJE_S` (dulji istup = više govora). Govornici
se miješaju (`--sjeme`), najviše `PO_GOVORNIKU` govora po zastupniku, da snimka nije jedan čovjek.

Slaganje, stanke, razina i referenca.json isti su kao tests/make_govori.py (`slozi`) — tests/mjerenje_poluglasova.py
i ostala mjerenja čitaju isti oblik: {trajanje, izvor, govori: [{id, govornik, s, e, snimki, tekst}], snimke,
recenice}. Tekst: `text_normalised` (bez „(Upadica)”, „(Pljesak)”).

  python tests/make_sabor.py IZLAZ --minuta 30 [--izvor sabor_izvor] [--datoteka 160] [--sjeme 5]
  python tests/make_sabor.py popis --izvor sabor_izvor [--datoteka 160]   # datumi, govornici, govori u datoteci
"""
import argparse
import json
import random
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_govori as mg  # noqa: E402
import make_voxpopuli_razgovor as vp  # noqa: E402
from make_fleurs_govor import CILJ_DB  # noqa: E402

SR = vp.SR
REPO = "classla/ParlaSpeech-HR"
IZVOR_OPIS = "ParlaSpeech-HR 2.0 (classla / CLARIN.SI; Hrvatski sabor, CC BY-SA 4.0, samo za mjerenje)"
DATOTEKA = 160            # sredina skupa (~2019./2020.) — prve datoteke su konstituirajuća sjednica 2015. (svečano)
UKUPNO_DATOTEKA = 326     # ako API stabla ne radi: ime po obrascu
RAZMAK_RIJECI = 3         # iduća snimka počinje ≤ 3 riječi iza kraja prethodne → isti neprekinut govor
NAJMANJE_SNIMKI = 3
NAJDULJE_S = 150.0
PO_GOVORNIKU = 2
_ID = re.compile(r"^(?P<istup>.+\.u\d+)_(?P<od>\d+)-(?P<do>\d+)$")


def kljuc(rid):
    """(istup, prva riječ, zadnja riječ) iz ParlaMint id-a snimke; (None, None, None) ako nije tog oblika."""
    m = _ID.match(str(rid))
    if not m:
        return None, None, None
    return m.group("istup"), int(m.group("od")), int(m.group("do"))


# ---------------------------------------------------------------- skidanje

def stablo():
    """{put: bajtova} parquet datoteka skupa (API stabla HF-a); prazno ako API nije dostupan."""
    url = f"{vp.HF}/api/datasets/{REPO}/tree/main/data?recursive=true"
    try:
        with vp._get(url, 60) as r:
            return {x["path"]: int(x.get("size") or 0) for x in json.load(r)
                    if x.get("type") == "file" and x["path"].endswith(".parquet")}
    except Exception as e:  # noqa: BLE001
        print(f"napomena: popis {url} nije dostupan ({e})", flush=True)
        return {}


def ime_datoteke(putevi, datoteka=DATOTEKA):
    """Put `datoteka`-te parquet datoteke (po redu imena; indeks se omota ako je veći od broja datoteka)."""
    putevi = sorted(putevi)
    if putevi:
        return putevi[int(datoteka) % len(putevi)]
    return f"data/train-{int(datoteka) % UKUPNO_DATOTEKA:05d}-of-{UKUPNO_DATOTEKA:05d}.parquet"


def preuzmi(mapa, datoteka=DATOTEKA):
    """Skine jednu parquet datoteku u `mapa` (postojeću ne skida ponovo) → opis {"parquet": put, "datoteka": ime}."""
    mapa = Path(mapa)
    velicine = stablo()
    put = ime_datoteke(list(velicine), datoteka)
    if velicine:
        print(f"{REPO}: {len(velicine)} datoteka; {put} {velicine.get(put, 0) / 1e6:.0f} MB", flush=True)
    cilj = vp._skini(f"{vp.HF}/datasets/{REPO}/resolve/main/{urllib.parse.quote(put)}", mapa / Path(put).name)
    return {"parquet": str(cilj), "datoteka": Path(put).name}


# ---------------------------------------------------------------- čitanje

def redak(r):
    """Redak parqueta (bez zvuka) → {id, tekst, govornik, spol, trajanje, datum}."""
    tekst = (r.get("text_normalised") or r.get("text") or "").strip()
    return {"id": str(r["id"]), "tekst": tekst, "govornik": str(r.get("speaker_name") or "?"),
            "spol": vp._spol(r.get("speaker_gender")), "trajanje": float(r.get("audio_length") or 0.0),
            "datum": str(r.get("date") or "")}


def ucitaj(parquet, ids=None, serija=128):
    """(redci, {id: zvuk}) — zvuk samo za `ids`; datoteka se čita u serijama (~450 MB zvuka ne ide cijela u RAM)."""
    import pyarrow.parquet as pq  # samo u CI-ju
    f = pq.ParquetFile(parquet)
    imena = f.schema_arrow.names
    stupci = [c for c in ("id", "text", "text_normalised", "speaker_name", "speaker_gender", "audio_length", "date")
              if c in imena]
    redci = [redak(r) for b in f.iter_batches(batch_size=4096, columns=stupci) for r in b.to_pylist()]
    snimke = {}
    ids = set(ids or ())
    if ids:
        for b in f.iter_batches(batch_size=serija, columns=["id", "audio"]):
            for r in b.to_pylist():
                rid = str(r["id"])
                if rid in ids and isinstance(r.get("audio"), dict) and r["audio"].get("bytes"):
                    snimke[rid] = vp.dekodiraj(r["audio"]["bytes"])
    return redci, snimke


# ---------------------------------------------------------------- govori

def cijeli_govori(redci, najmanje=NAJMANJE_SNIMKI, razmak=RAZMAK_RIJECI, najdulje_s=NAJDULJE_S):
    """{govor: [redak, …]} — neprekinuti nizovi snimki istog istupa (iduća počinje ≤ `razmak` riječi iza kraja
    prethodne, isti govornik, ima teksta), presječeni na ~`najdulje_s`; samo nizovi od ≥ `najmanje` snimki.
    Ključ govora: „<istup>_<prva riječ>”."""
    po = {}
    for r in redci:
        istup, a, b = kljuc(r["id"])
        if istup is not None and r.get("tekst"):
            po.setdefault(istup, []).append((a, b, r))
    out = {}

    def zatvori(istup, niz):
        if len(niz) >= najmanje:
            out[f"{istup}_{niz[0][0]}"] = [r for _, _, r in niz]

    for istup, sn in po.items():
        sn.sort(key=lambda x: x[0])
        niz, t = [], 0.0
        for a, b, r in sn:
            if niz and (a - niz[-1][1] > razmak or a <= niz[-1][1] or r["govornik"] != niz[-1][2]["govornik"]
                        or t + r.get("trajanje", 0.0) > najdulje_s):
                zatvori(istup, niz)
                niz, t = [], 0.0
            niz.append((a, b, r))
            t += r.get("trajanje", 0.0)
        zatvori(istup, niz)
    return out


def trajanje_govora(rs):
    return sum(r.get("trajanje") or 12.0 for r in rs)


def odaberi_govore(govori, minuta, sjeme=5, po_govorniku=PO_GOVORNIKU):
    """Govori za ~`minuta` min: zastupnici nasumičnim redom (`sjeme`), u krugovima po jedan govor svakome (njegov
    sljedeći po redu sjednice), najviše `po_govorniku` govora po zastupniku. → [govor, …]"""
    po_glasu = {}
    for g in sorted(govori):
        po_glasu.setdefault(govori[g][0]["govornik"], []).append(g)
    glasovi = sorted(po_glasu)
    random.Random(sjeme).shuffle(glasovi)
    out, t = [], 0.0
    for krug in range(po_govorniku):
        for k in glasovi:
            if krug < len(po_glasu[k]):
                if t >= minuta * 60:
                    return out
                g = po_glasu[k][krug]
                out.append(g)
                t += trajanje_govora(govori[g])
    return out


def napravi(izlaz, minuta=30.0, izvor=None, datoteka=DATOTEKA, sjeme=5, opis=None):
    izlaz = Path(izlaz)
    opis = opis or preuzmi(Path(izvor) if izvor else izlaz.parent / "sabor_izvor", datoteka)
    redci, _ = ucitaj(opis["parquet"])
    govori = cijeli_govori(redci)
    if not govori:
        raise SystemExit("nema nijednog neprekinutog govora u datoteci (id-ovi nisu oblika …u<N>_<od>-<do>?)")
    odabrani = odaberi_govore(govori, minuta, sjeme)
    ids = {r["id"] for g in odabrani for r in govori[g]}
    _, snimke = ucitaj(opis["parquet"], ids)
    nema = [g for g in odabrani if any(r["id"] not in snimke for r in govori[g])]
    odabrani = [g for g in odabrani if g not in nema]
    zvuk, ref = mg.slozi(govori, odabrani, snimke, sjeme)
    for g, k in zip(ref["govori"], odabrani):
        g["datum"] = govori[k][0].get("datum")
    izlaz.mkdir(parents=True, exist_ok=True)
    vp.pisi_wav(izlaz / "govor.wav", zvuk)
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme, "izvor": f"{IZVOR_OPIS}, {opis.get('datoteka')}",
           "govor": "sabor_govori", "razina_db": CILJ_DB, "cijelih_govora_u_izvoru": len(govori), **ref,
           "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    gl = sorted({g["speaker_id"] for g in ref["govori"]})
    datumi = sorted({g.get("datum") for g in ref["govori"] if g.get("datum")})
    print(f"{ref['trajanje'] / 60:.1f} min, {len(ref['govori'])} govora ({len(gl)} zastupnika, "
          f"{len(govori)} neprekinutih govora u datoteci), {len(ref['snimke'])} snimki, {len(ref['recenice'])} "
          f"rečenica; sjednice {', '.join(datumi)}"
          + (f"; bez zvuka preskočeno {len(nema)}" if nema else "") + f" → {izlaz}", flush=True)
    if ref["trajanje"] < minuta * 60 * 0.8:
        print(f"napomena: u datoteci premalo govora za {minuta:g} min", flush=True)
    return ref


def popis(izvor, datoteka=DATOTEKA, opis=None, ispis=print):
    opis = opis or preuzmi(Path(izvor), datoteka)
    redci, _ = ucitaj(opis["parquet"])
    govori = cijeli_govori(redci)
    po = {}
    for g, rs in govori.items():
        p = po.setdefault(rs[0]["govornik"], [0, 0.0])
        p[0] += 1
        p[1] += trajanje_govora(rs)
    datumi = sorted({r["datum"] for r in redci if r.get("datum")})
    ispis(f"{opis.get('datoteka')}: {len(redci)} snimki ({sum(r['trajanje'] for r in redci) / 3600:.1f} h), "
          f"sjednice {', '.join(datumi)}; {len(govori)} neprekinutih govora (≥ {NAJMANJE_SNIMKI} snimke), "
          f"{len(po)} zastupnika, {sum(p[1] for p in po.values()) / 60:.0f} min")
    for k, (n, s) in sorted(po.items(), key=lambda kv: -kv[1][1])[:30]:
        ispis(f"  {k}: {n} govora, {s / 60:.1f} min")
    return po


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("izlaz", help="izlazna mapa ili „popis\"")
    ap.add_argument("--minuta", type=float, default=30.0)
    ap.add_argument("--izvor", default=None)
    ap.add_argument("--datoteka", type=int, default=DATOTEKA)
    ap.add_argument("--sjeme", type=int, default=5)
    a = ap.parse_args(argv)
    if a.izlaz == "popis":
        popis(a.izvor or "sabor_izvor", a.datoteka)
        return 0
    napravi(a.izlaz, a.minuta, a.izvor, a.datoteka, a.sjeme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
