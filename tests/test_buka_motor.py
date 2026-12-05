"""M7.5d3: procjena buke iz snimke (transcribe.snr_procjena), upozorenje na vrlo bučnu snimku — a motor ostaje.

Hipoteza zadatka bila je: u jakoj buci auta whisper je točniji od Parakeeta, pa `--motor auto` za bučnu snimku
treba birati whisper. `buka.yml` (FLEURS + DEMAND TCAR, više prolaza, #122/#123) to nije potvrdio dosljedno:
whisper je bolji samo oko 7,5 dB (+2–3 boda), na 5 dB koleba ±4 boda po stroju i češće je lošiji, na 0 dB lošiji
(ODLUKE M7.5d3). Zato ostaje Parakeet, a procjena služi za upozorenje (< 6 dB) i `obrada.priprema_zvuka.snr_db`.
Procjena je umjerena na pravom govoru (FLEURS u CI-ju: ±0,3 dB na 5–12,5 dB); sintetski glasovi iz fixtures
čitaju se 1–2,5 dB niže. Ovdje: hrvatski govor (fixtures/razgovor.m4a, gust i sa stankama) i dvije buke auta iz
make_buka_auta (unutrašnjost kao TCAR, sintetska) na poznatom SNR-u; slučajevi bez procjene (ton, šum, tišina);
cijeli transcribe.py bez `--motor` s lažnim modelima.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_buka_auta as mb  # noqa: E402
import transcribe as T  # noqa: E402
from test_motor_auto import _pokreni_auto  # noqa: E402
from test_pk_mreza import _tr, lazni  # noqa: E402,F401  (lazni = fixture)

SR = T.SAMPLE_RATE


@pytest.fixture(scope="module")
def govor():
    x = T.load_audio(FIX / "razgovor.m4a")
    ref = json.loads((FIX / "razgovor.json").read_text(encoding="utf-8"))
    return x, [{"s": r["od"], "e": r["do"]} for r in ref["recenice"]]


def _sa_stankama(govor, stanka=0.8):
    """Iste rečenice sa stankom između (kao FLEURS / razgovor s predasima)."""
    x, rec = govor
    dijelovi, nove, t = [], [], 0.0
    for r in rec:
        y = x[int(r["s"] * SR):int(r["e"] * SR)]
        dijelovi += [y, np.zeros(int(stanka * SR), np.float32)]
        nove.append({"s": t, "e": t + len(y) / SR})
        t += len(y) / SR + stanka
    return np.concatenate(dijelovi), nove


def _mijesaj(x, rec, buka, snr):
    b = mb.razvuci(getattr(mb, "buka_" + buka)(len(x) / SR), len(x))
    return mb.pomijesaj(x, rec, b, snr)[0]


@pytest.mark.parametrize("buka", ["unutrasnjost", "sinteticka"])
@pytest.mark.parametrize("stanke", [False, True])
def test_procjena_blizu_stvarnog_snr(govor, buka, stanke):
    x, rec = _sa_stankama(govor) if stanke else govor
    procjene = []
    for snr in (20.0, 10.0, 7.5, 5.0, 0.0):
        p = T.snr_procjena(_mijesaj(x, rec, buka, snr))
        assert p is not None and -3.0 <= p - snr <= 1.0, (snr, p)   # sintetski glas: niže od pravog govora
        procjene.append(p)
    assert procjene == sorted(procjene, reverse=True)           # što više buke, to niža procjena


@pytest.mark.parametrize("buka", ["unutrasnjost", "sinteticka"])
def test_upozorenje_od_5_db_ne_na_10(govor, buka):
    """buka.yml: 5 dB ~40 % WER-a (upozori), 10 dB ~24 % (ne)."""
    x, rec = govor
    for snr, upozori in ((20.0, False), (10.0, False), (5.0, True), (0.0, True)):
        assert (T.snr_procjena(_mijesaj(x, rec, buka, snr)) < T.VRLO_BUCNO_SNR_DB) is upozori, snr


def test_procjena_ne_ovisi_o_glasnoci(govor):
    z = _mijesaj(*govor, "unutrasnjost", 7.5)
    assert T.snr_procjena(z * np.float32(0.01)) == pytest.approx(T.snr_procjena(z), abs=0.2)


def test_bez_procjene_i_cisto(govor):
    t = np.arange(SR * 60) / SR
    assert T.snr_procjena((0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)) is None     # ton
    assert T.snr_procjena(np.random.default_rng(1).normal(0, 0.1, SR * 60).astype(np.float32)) is None  # samo šum
    assert T.snr_procjena(np.zeros(SR * 60, np.float32)) is None                              # tišina
    assert T.snr_procjena(govor[0][:SR]) is None                                              # prekratko
    assert T.snr_procjena(govor[0]) >= 40                                                     # čist govor
    assert T.snr_procjena(T.load_audio(FIX / "glazba.mp3")) is None


def test_procjena_brza_za_sat(govor):
    """60 min: procjena iz ≤ 20 000 okvira, bez kopije cijele snimke po okvirima."""
    import time
    x, rec = govor
    z = np.tile(_mijesaj(x, rec, "unutrasnjost", 7.5), 66)[:SR * 3600]
    t = time.perf_counter()
    p = T.snr_procjena(z)
    assert time.perf_counter() - t < 10
    assert -3.0 <= p - 7.5 <= 1.0


def test_upozorenje_vrlo_bucno(govor):
    z = _mijesaj(*govor, "unutrasnjost", 0.0)
    ispis = []
    _, p = T.pripremi_zvuk("x.wav", z, ispis=lambda *a, **k: ispis.append(a[0]), ucitaj=lambda *a: z)
    assert p["snr_db"] < T.VRLO_BUCNO_SNR_DB
    assert any(r.startswith("UPOZORENJE: snimka je vrlo bučna") for r in ispis)
    ispis.clear()
    _, p = T.pripremi_zvuk("x.wav", govor[0], ispis=lambda *a, **k: ispis.append(a[0]))
    assert p["snr_db"] >= 40 and ispis == []


# ---------------------------------------------------------------- cijeli transcribe.py bez --motor

def _projekt_auto(tmp_path, govor, snr, ime):
    """Projekt od ~5,5 min: razgovor 6× zaredom (ponovljen) + buka unutrašnjosti auta na zadanom SNR-u."""
    x, rec = govor
    trajanje = len(x) / SR
    xx = np.tile(x, 6)
    rr = [{"s": r["s"] + k * trajanje, "e": r["e"] + k * trajanje} for k in range(6) for r in rec]
    z = _mijesaj(xx, rr, "unutrasnjost", snr) if snr is not None else xx
    proj = tmp_path / ime
    proj.mkdir()
    mb.pisi_wav(proj / "a.wav", z)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(proj / "a.wav"), "-c:a", "aac",
                    "-b:a", "64k", str(proj / "source.mp4")], check=True)
    (proj / "a.wav").unlink()
    return proj


def test_auto_bucna_epizoda_ostaje_parakeet_s_upozorenjem(lazni, tmp_path, govor):
    proj = _projekt_auto(tmp_path, govor, 5.0, "bucno")
    r, _ = _pokreni_auto(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor: Parakeet" in r.stdout
    assert "UPOZORENJE: snimka je vrlo bučna (govor tek ~" in r.stdout
    t = _tr(proj)
    assert t["obrada"]["izbor"] == {"zadano": "auto", "motor": "parakeet", "razlog": "duga"}
    assert t["obrada"]["priprema_zvuka"]["snr_db"] < T.VRLO_BUCNO_SNR_DB


def test_auto_umjereno_bucna_bez_upozorenja(lazni, tmp_path, govor):
    proj = _projekt_auto(tmp_path, govor, 20.0, "umjereno")
    r, _ = _pokreni_auto(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor: Parakeet" in r.stdout and "UPOZORENJE" not in r.stdout
    assert _tr(proj)["obrada"]["priprema_zvuka"]["snr_db"] > 15
