"""M7.5a: dugi PRAVI hrvatski govor iz FLEURS-a (Google, CC BY 4.0) s poznatim tekstom — za usporedbu motora
transkripcije (whisper / Parakeet) u CI-ju. espeak-ng (make_dugi_govor.py) nije pravi glas: turbo na njemu ima
WER ~55 %, a Parakeet, koji jezik ne prima nego ga sam prepozna, gotovo ništa ne razumije — za točnost na
stvarnom govoru treba stvarni govor.

FLEURS hr_hr, dio „test": ~10 s čitanih rečenica (Wikipedija), mnogo govornika. Rečenice se slože jedna za
drugom (svaka rečenica jednom, redoslijed po `--sjeme`), sa stankama 0,3–1,2 s i vrlo tihim šumom, dok se ne
skupi `--minuta`. M7.5b2: svaka rečenica se prije slaganja izjednači na razinu govora −26 dBFS (kao normalno
snimljen govor). FLEURS snimke su vrlo različito glasne — dvije trećine na −55 do −65 dBFS — pa je šum od
−70 dBFS bio samo ~10 dB ispod govora i složeni govor bio je bitno lošiji od izvornih snimki (Parakeet po
rečenici 24 % → na složenom govoru 44 %, whisper 15 % → 29 %). `--izvorna-glasnoca` = staro ponašanje. Izlaz je isti kao iz make_dugi_govor.py: govor.wav (16 kHz mono) + referenca.json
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
        redci.append({"id": p[0], "datoteka": p[1], "tekst": p[2].strip(), "normalizirano": p[3].strip(),
                      "uzoraka": n, "govornik": SPOL.get(p[6].strip().upper(), 3)})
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
    """WAV (16-bitni PCM ili 32-bitni float — FLEURS je float, a `wave` iz Pythona ga ne čita) → mono float32 16 kHz."""
    import struct
    if podaci[:4] != b"RIFF" or podaci[8:12] != b"WAVE":
        raise ValueError("nije WAV")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(podaci):
        ime, vel = podaci[pos:pos + 4], struct.unpack("<I", podaci[pos + 4:pos + 8])[0]
        tijelo = podaci[pos + 8:pos + 8 + vel]
        if ime == b"fmt ":
            fmt = struct.unpack("<HHIIHH", tijelo[:16])
            if fmt[0] == 0xFFFE and len(tijelo) >= 26:      # WAVE_FORMAT_EXTENSIBLE: pravi format u podformatu
                fmt = (struct.unpack("<H", tijelo[24:26])[0],) + fmt[1:]
        elif ime == b"data":
            data = tijelo
        pos += 8 + vel + (vel & 1)
    if fmt is None or data is None:
        raise ValueError("WAV bez fmt/data")
    oznaka, kanala, sr, _bps, _blok, bitova = fmt
    if oznaka == 3 and bitova == 32:
        x = np.frombuffer(data[:len(data) // 4 * 4], dtype="<f4").astype(np.float32)
    elif oznaka == 1 and bitova == 16:
        x = np.frombuffer(data[:len(data) // 2 * 2], dtype="<i2").astype(np.float32) / 32768
    else:
        raise ValueError(f"nepoznat WAV: format {oznaka}, {bitova} bita")
    if kanala > 1:
        x = x[:len(x) // kanala * kanala].reshape(-1, kanala).mean(axis=1)
    if sr != SR:      # FLEURS je 16 kHz; za svaki slučaj linearno
        n = int(len(x) * SR / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


CILJ_DB = -26.0      # razina govora svake rečenice u složenom govoru (dBFS, RMS govora)
SUM = 3e-4           # tihi šum ispod svega (−70 dBFS): da tišina ne bude digitalna nula


def razina_db(x):
    """RMS govora u dBFS (samo uzorci iznad −50 dB od vrha, da stanke ne spuste razinu); None za tišinu."""
    x = np.asarray(x, np.float32)
    if not len(x):
        return None
    vrh = float(np.abs(x).max())
    if vrh <= 0:
        return None
    y = x[np.abs(x) > vrh * 10 ** (-50 / 20)].astype(np.float64)
    rms = float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0
    return round(20 * np.log10(rms), 1) if rms > 0 else None


def izjednaci(x, cilj_db=CILJ_DB, vrh=0.95):
    """Pojačanje na `cilj_db` (RMS govora), vrh najviše `vrh`."""
    d = razina_db(x)
    if d is None or cilj_db is None:
        return x
    y = x * np.float32(10 ** ((cilj_db - d) / 20))
    p = float(np.abs(y).max())
    return (y * np.float32(vrh / p) if p > vrh else y).astype(np.float32)


def slozi(odabrane, snimke, sjeme=7, cilj_db=CILJ_DB):
    """Snimke (ime → float32) jedna za drugom sa stankama → (zvuk, recenice). `cilj_db` None: izvorna glasnoća."""
    rnd = random.Random(sjeme + 1)
    dijelovi, recenice, t = [], [], 0.0
    for r in odabrane:
        x = snimke.get(Path(r["datoteka"]).name)
        if x is None:
            continue
        stanka = np.zeros(int(rnd.uniform(0.3, 1.2) * SR), np.float32)
        izv = razina_db(x)
        x = izjednaci(x, cilj_db)
        dijelovi += [x, stanka]
        # id, datoteka i FLEURS-ov normalizirani tekst: mjerenje po rečenici (tests/mjerenje_recenica.py, M7.5b2)
        recenice.append({"t": r["tekst"], "s": round(t, 3), "e": round(t + len(x) / SR, 3), "govornik": r["govornik"],
                         "id": r["id"], "datoteka": Path(r["datoteka"]).name, "fleurs": r.get("normalizirano", ""),
                         "razina_izvorna_db": izv})
        t += (len(x) + len(stanka)) / SR
    zvuk = np.concatenate(dijelovi) if dijelovi else np.zeros(SR, np.float32)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, SUM, len(zvuk)).astype(np.float32)
    return zvuk, recenice


def ucitaj_snimke(izvor, imena):
    """{ime datoteke: float32 16 kHz} iz izvor/test.tar.gz, samo za tražena imena."""
    out = {}
    with tarfile.open(Path(izvor) / "test.tar.gz", "r:gz") as t:
        for m in t:
            ime = Path(m.name).name
            if m.isfile() and ime in imena:
                out[ime] = wav_u_niz(t.extractfile(m).read())
    return out


def napravi(izlaz, minuta=10.0, izvor=None, sjeme=7, cilj_db=CILJ_DB):
    izlaz = Path(izlaz)
    izvor = preuzmi(Path(izvor) if izvor else izlaz.parent / "fleurs_izvor")   # skine samo što nedostaje
    redci = citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    odabrane = odaberi(redci, minuta, sjeme)
    snimke = ucitaj_snimke(izvor, {Path(r["datoteka"]).name for r in odabrane})
    zvuk, recenice = slozi(odabrane, snimke, sjeme, cilj_db)
    izlaz.mkdir(parents=True, exist_ok=True)
    with wave.open(str(izlaz / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(zvuk, -1, 1) * 32767).astype(np.int16).tobytes())
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme, "izvor": f"FLEURS {JEZIK} test (CC BY 4.0)",
           "razina_db": cilj_db,
           "recenice": recenice, "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    # M7.5b4c2b: tekst svih rečenica testa (jednom po id-u) — rječnik imena na točnom tekstu ne smije ništa mijenjati
    tekstovi = list(dict.fromkeys(r["tekst"] for r in sorted(redci, key=lambda r: r["id"]) if r["tekst"]))
    (izlaz / "tekstovi.json").write_text(json.dumps(tekstovi, ensure_ascii=False), encoding="utf-8")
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
    ap.add_argument("--izvorna-glasnoca", action="store_true",
                    help="bez izjednačenja rečenica (staro: tihe FLEURS snimke ~10 dB iznad šuma)")
    a = ap.parse_args(argv)
    napravi(a.izlaz, a.minuta, a.izvor, a.sjeme, None if a.izvorna_glasnoca else CILJ_DB)
    return 0


if __name__ == "__main__":
    sys.exit(main())
