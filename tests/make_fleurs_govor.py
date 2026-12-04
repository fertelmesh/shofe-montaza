"""M7.5a: dugi PRAVI hrvatski govor iz FLEURS-a (Google, CC BY 4.0) s poznatim tekstom — za usporedbu motora
transkripcije (whisper / Parakeet) u CI-ju. espeak-ng (make_dugi_govor.py) nije pravi glas: turbo na njemu ima
WER ~55 %, a Parakeet, koji jezik ne prima nego ga sam prepozna, gotovo ništa ne razumije — za točnost na
stvarnom govoru treba stvarni govor.

FLEURS hr_hr, dio „test": ~10 s čitanih rečenica (Wikipedija), mnogo govornika. Rečenice se slože jedna za
drugom (svaka rečenica jednom, redoslijed po `--sjeme`), sa stankama 0,3–1,2 s i vrlo tihim šumom, dok se ne
skupi `--minuta`. Izlaz je isti kao iz make_dugi_govor.py: govor.wav (16 kHz mono) + referenca.json
{trajanje, recenice: [{t, s, e, govornik}], negovor: []}; govornik 1 = muški, 2 = ženski glas (FLEURS).

Snimke se skidaju s HuggingFacea (samo u CI-ju) u `--izvor` (ili uz izlaznu mapu); što tamo već postoji
(predmemorija CI-ja), ne skida se ponovo.
Ništa od FLEURS-a se ne sprema u repozitorij.

  python tests/make_fleurs_govor.py IZLAZNA_MAPA --minuta 10 [--izvor MAPA] [--sjeme 7]
"""
import argparse
import io
import json
import random
import shutil
import sys
import tarfile
import urllib.request
import wave
from pathlib import Path

import numpy as np

SR = 16000
JEZIK = "hr_hr"
HF = "https://huggingface.co/datasets/google/fleurs/resolve/main/data"
SPOL = {"MALE": 1, "FEMALE": 2}


def preuzmi(mapa, jezik=JEZIK):
    """test.tsv + audio/test.tar.gz u `mapa` (preskoči što već postoji)."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    for ime, url in (("test.tsv", f"{HF}/{jezik}/test.tsv"), ("test.tar.gz", f"{HF}/{jezik}/audio/test.tar.gz")):
        cilj = mapa / ime
        if cilj.exists() and cilj.stat().st_size:
            continue
        print(f"skidam {url}", flush=True)
        tmp = cilj.with_name(ime + ".dio")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "shofe-ci"}), timeout=120) as r, \
                open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        tmp.replace(cilj)
    return mapa


def citaj_tsv(tekst):
    """FLEURS tsv (bez zaglavlja): id, datoteka, izvorni tekst, normalizirani tekst, znakovi, uzoraka, spol."""
    redci = []
    for line in tekst.splitlines():
        p = line.rstrip("\n").split("\t")
        if len(p) < 7 or not p[1].endswith(".wav"):
            continue
        try:
            n = int(p[5])
        except ValueError:
            continue
        redci.append({"id": p[0], "datoteka": p[1], "tekst": p[2].strip(), "uzoraka": n,
                      "govornik": SPOL.get(p[6].strip().upper(), 3)})
    return redci


def odaberi(redci, minuta, sjeme=7):
    """Svaka rečenica (id) jednom, prva snimka po imenu datoteke; nasumičan, ali ponovljiv redoslijed."""
    po_id = {}
    for r in sorted(redci, key=lambda r: (r["id"], r["datoteka"])):
        if r["tekst"] and 1.5 * SR <= r["uzoraka"] <= 30 * SR:
            po_id.setdefault(r["id"], r)
    izbor = sorted(po_id.values(), key=lambda r: r["id"])
    random.Random(sjeme).shuffle(izbor)
    out, ukupno = [], 0.0
    for r in izbor:
        if ukupno >= minuta * 60:
            break
        out.append(r)
        ukupno += r["uzoraka"] / SR + 0.75
    return out


def wav_u_niz(podaci):
    with wave.open(io.BytesIO(podaci)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("FLEURS wav nije 16-bitni")
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1:
            x = x.reshape(-1, w.getnchannels()).mean(axis=1)
        if w.getframerate() != SR:      # FLEURS je 16 kHz; za svaki slučaj linearno
            n = int(len(x) * SR / w.getframerate())
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


def slozi(odabrane, snimke, sjeme=7):
    """Snimke (ime → float32) jedna za drugom sa stankama → (zvuk, recenice)."""
    rnd = random.Random(sjeme + 1)
    dijelovi, recenice, t = [], [], 0.0
    for r in odabrane:
        x = snimke.get(Path(r["datoteka"]).name)
        if x is None:
            continue
        stanka = np.zeros(int(rnd.uniform(0.3, 1.2) * SR), np.float32)
        dijelovi += [x, stanka]
        recenice.append({"t": r["tekst"], "s": round(t, 3), "e": round(t + len(x) / SR, 3), "govornik": r["govornik"]})
        t += (len(x) + len(stanka)) / SR
    zvuk = np.concatenate(dijelovi) if dijelovi else np.zeros(SR, np.float32)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, 3e-4, len(zvuk)).astype(np.float32)
    return zvuk, recenice


def napravi(izlaz, minuta=10.0, izvor=None, sjeme=7):
    izlaz = Path(izlaz)
    izvor = preuzmi(Path(izvor) if izvor else izlaz.parent / "fleurs_izvor")   # skine samo što nedostaje
    redci = citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    odabrane = odaberi(redci, minuta, sjeme)
    trebaju = {Path(r["datoteka"]).name for r in odabrane}
    snimke = {}
    with tarfile.open(izvor / "test.tar.gz", "r:gz") as t:
        for m in t:
            ime = Path(m.name).name
            if m.isfile() and ime in trebaju:
                snimke[ime] = wav_u_niz(t.extractfile(m).read())
    zvuk, recenice = slozi(odabrane, snimke, sjeme)
    izlaz.mkdir(parents=True, exist_ok=True)
    with wave.open(str(izlaz / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(zvuk, -1, 1) * 32767).astype(np.int16).tobytes())
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme, "izvor": f"FLEURS {JEZIK} test (CC BY 4.0)",
           "recenice": recenice, "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    rijeci = sum(len(r["t"].split()) for r in recenice)
    print(f"{ref['trajanje'] / 60:.1f} min, {len(recenice)} rečenica, {rijeci} riječi, "
          f"{len({r['govornik'] for r in recenice})} vrste glasa → {izlaz}")
    return ref


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--minuta", type=float, default=10.0)
    ap.add_argument("--izvor", help="mapa s test.tsv i test.tar.gz (što nedostaje, skine se u nju)")
    ap.add_argument("--sjeme", type=int, default=7)
    a = ap.parse_args(argv)
    napravi(a.izlaz, a.minuta, a.izvor, a.sjeme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
