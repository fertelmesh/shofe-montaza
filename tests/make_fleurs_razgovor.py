"""M7.5b4c3c: dugi PRAVI hrvatski govor za lanac podcasta — FLEURS hr test (Google, CC BY 4.0) složen u
„razgovor" dvaju glasova umjesto sintetskog espeak glasa (make_dugi_govor), da se o Parakeetu kao zadanom motoru
za dugu snimku odluči na pravom govoru.

Glas 1 = muški, glas 2 = ženski (FLEURS nema oznaku govornika, samo spol — unutar glasa govori više ljudi);
glasovi se izmjenjuju u nizovima od 1–5 rečenica, tišina oko svake snimke je obrezana (FLEURS ima 0,5–2 s prije
i poslije rečenice), razina izjednačena na −26 dBFS kao u make_fleurs_govor. Izlaz isti kao make_dugi_govor:
govor.wav (16 kHz mono) + referenca.json {trajanje, govor: "fleurs", recenice: [{t, s, e, govornik}], negovor: []}.
Poziva ga make_epizoda_dugo.py zvuk --govor fleurs. Ništa od FLEURS-a se ne sprema u repozitorij.

  python tests/make_fleurs_razgovor.py IZLAZNA_MAPA --minuta 60 [--izvor fleurs_izvor] [--sjeme 7]
"""
import argparse
import json
import random
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_fleurs_govor import (CILJ_DB, JEZIK, SR, SUM, citaj_tsv, izjednaci, preuzmi,  # noqa: E402
                               razina_db, ucitaj_snimke)


def obrezi(x, prag_db=-40.0, rub=0.15):
    """Tišina na početku i kraju FLEURS snimke (često 0,5–2 s prije i poslije rečenice) → najviše `rub` s.
    Prag je relativan prema najglasnijem okviru od 20 ms; snimka s glasnim šumom (nema okvira ispod praga)
    ostaje cijela. Bez ovoga bi referenca rečenice uključivala tišinu koju render ionako izreže."""
    x = np.asarray(x, np.float32)
    n = int(0.02 * SR)
    k = len(x) // n
    if k < 3:
        return x
    e = np.sqrt(np.mean(x[:k * n].reshape(k, n).astype(np.float64) ** 2, axis=1))
    vrh = float(e.max())
    if vrh <= 0:
        return x
    glas = np.nonzero(e >= vrh * 10 ** (prag_db / 20))[0]
    a = max(0, int(glas[0]) * n - int(rub * SR))
    b = min(len(x), (int(glas[-1]) + 1) * n + int(rub * SR))
    return x[a:b]


def odaberi_dvoglasno(redci, minuta, sjeme=7, zaliha=1.3):
    """Rečenice za „razgovor" dvaju glasova: muški (1) i ženski (2) glas se izmjenjuju u nizovima od 1–5
    rečenica (kao make_dugi_govor: govornik se mijenja otprilike svake tri rečenice). Svaka rečenica (id)
    jednom, i to snimkom jednog spola (id s oba spola: nasumično); kad nestane rečenica, ide druga snimka iste
    rečenice (drugi govornik). FLEURS nema oznaku govornika, pa je „glas" ovdje spol: unutar glasa govori
    više ljudi. Bira se `zaliha` × minuta (snimke se poslije obrežu, pa su kraće) — složi() stane na cilju."""
    rnd = random.Random(sjeme)
    po_id = {}
    for r in sorted(redci, key=lambda r: (r["id"], r["datoteka"])):
        if r["tekst"] and r["govornik"] in (1, 2) and 1.5 * SR <= r["uzoraka"] <= 30 * SR:
            po_id.setdefault(r["id"], []).append(r)
    prvi, drugi = {1: [], 2: []}, {1: [], 2: []}
    for i in sorted(po_id):
        snimke = po_id[i]
        izbor = rnd.choice(snimke)
        prvi[izbor["govornik"]].append(izbor)
        for r in snimke:
            if r is not izbor:
                drugi[r["govornik"]].append(r)
    for g in (1, 2):
        rnd.shuffle(prvi[g])
        rnd.shuffle(drugi[g])
    bazen = {g: prvi[g] + drugi[g] for g in (1, 2)}
    out, ukupno, g = [], 0.0, 1
    while ukupno < minuta * 60 * zaliha and (bazen[1] or bazen[2]):
        if not bazen[g]:
            g = 3 - g
        for _ in range(rnd.randint(1, 5)):
            if not bazen[g] or ukupno >= minuta * 60 * zaliha:
                break
            r = bazen[g].pop(0)
            out.append(r)
            ukupno += r["uzoraka"] / SR + 0.6
        g = 3 - g
    return out


def slozi_dvoglasno(odabrane, snimke, minuta, sjeme=7, cilj_db=CILJ_DB):
    """Kao slozi(), ali svaka snimka obrezana (obrezi), stanka 0,25–0,8 s unutar niza istog glasa i 0,4–1,2 s
    kad se glas promijeni, 0,5 s tišine na početku; stane kad ima `minuta` minuta (zvuk sa stankama)."""
    rnd = random.Random(sjeme + 1)
    dijelovi, recenice = [np.zeros(int(0.5 * SR), np.float32)], []
    t, prosli = 0.5, None
    for r in odabrane:
        if t >= minuta * 60:
            break
        x = snimke.get(Path(r["datoteka"]).name)
        if x is None:
            continue
        if prosli is not None:
            st = rnd.uniform(0.25, 0.8) if r["govornik"] == prosli else rnd.uniform(0.4, 1.2)
            dijelovi.append(np.zeros(int(st * SR), np.float32))
            t += int(st * SR) / SR
        izv = razina_db(x)
        x = izjednaci(obrezi(x), cilj_db)
        recenice.append({"t": r["tekst"], "s": round(t, 3), "e": round(t + len(x) / SR, 3), "govornik": r["govornik"],
                         "id": r["id"], "datoteka": Path(r["datoteka"]).name, "fleurs": r.get("normalizirano", ""),
                         "razina_izvorna_db": izv})
        dijelovi.append(x)
        t += len(x) / SR
        prosli = r["govornik"]
    dijelovi.append(np.zeros(int(0.8 * SR), np.float32))
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, SUM, len(zvuk)).astype(np.float32)
    return zvuk, recenice


def napravi_epizodu(izlaz, minuta=60.0, izvor=None, sjeme=7, cilj_db=CILJ_DB):
    """Dugi pravi govor za lanac podcasta (make_epizoda_dugo.py zvuk --govor fleurs): isti izlaz kao
    make_dugi_govor.napravi (govor.wav 16 kHz + referenca.json, govornik 1 = muški, 2 = ženski glas)."""
    izlaz = Path(izlaz)
    izvor = preuzmi(Path(izvor) if izvor else izlaz.parent / "fleurs_izvor")
    redci = citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    odabrane = odaberi_dvoglasno(redci, minuta, sjeme)
    snimke = ucitaj_snimke(izvor, {Path(r["datoteka"]).name for r in odabrane})
    zvuk, recenice = slozi_dvoglasno(odabrane, snimke, minuta, sjeme, cilj_db)
    izlaz.mkdir(parents=True, exist_ok=True)
    with wave.open(str(izlaz / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(zvuk, -1, 1) * 32767).astype(np.int16).tobytes())
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme, "izvor": f"FLEURS {JEZIK} test (CC BY 4.0)",
           "govor": "fleurs", "razina_db": cilj_db, "recenice": recenice, "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    ponovljene = len(recenice) - len({r["id"] for r in recenice})
    print(f"{ref['trajanje'] / 60:.1f} min razgovora, {len(recenice)} rečenica ({ponovljene} drugom snimkom), "
          f"glas 1 {sum(r['govornik'] == 1 for r in recenice)} / glas 2 {sum(r['govornik'] == 2 for r in recenice)}"
          f" → {izlaz}")
    return ref


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--minuta", type=float, default=60.0)
    ap.add_argument("--izvor", help="mapa s test.tsv i test.tar.gz (što nedostaje, skine se u nju)")
    ap.add_argument("--sjeme", type=int, default=7)
    a = ap.parse_args(argv)
    napravi_epizodu(a.izlaz, a.minuta, a.izvor, a.sjeme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
