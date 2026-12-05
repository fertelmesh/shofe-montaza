"""M7.5d2: priprema zvuka za prepoznavanje (transcribe.pripremi_zvuk) — buka auta u vožnji.

U mjerenju #121 (DEMAND TCAR, SNR 5 i 0 dB u govornom pojasu) VAD nije našao ni jednu rečenicu: tutnjava ispod
250 Hz bila je ~30 dB jača od govora, a snimka stišana da ne reže. Ovdje isti kvar na sintetskoj unutrašnjosti auta
(make_buka_auta.buka_unutrasnjost, spektar kao TCAR) i hrvatskom govoru iz fixtures/razgovor.m4a: bez pripreme
VAD ne čuje ništa, s pripremom čuje sve. Čista snimka mora ostati ista. Bez interneta i bez modela (Silero VAD
dolazi s faster-whisperom; bez njega se ti testovi preskaču). Pravi modeli na pravoj buci: `buka.yml`.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_buka_auta as mb  # noqa: E402
import transcribe as T  # noqa: E402
from test_pk_mreza import _tr, lazni  # noqa: E402,F401  (lazni = fixture)

SR = T.SAMPLE_RATE


@pytest.fixture(scope="module")
def govor():
    """Hrvatski govor (sintetski glasovi, 55 s) i rečenice reference u formatu make_buka_auta."""
    x = T.load_audio(FIX / "razgovor.m4a")
    ref = json.loads((FIX / "razgovor.json").read_text(encoding="utf-8"))
    return x, [{"s": r["od"], "e": r["do"]} for r in ref["recenice"]]


def _u_autu(govor, snr, tmp_path, ime="auto.wav"):
    x, rec = govor
    b = mb.razvuci(mb.buka_unutrasnjost(len(x) / SR), len(x))
    z, info = mb.pomijesaj(x, rec, b, snr)
    p = tmp_path / ime
    mb.pisi_wav(p, z)
    return p, info


def _pokrivenost(govor_vad, rec):
    """Udio govora reference koji je VAD našao."""
    uk = sum(r["e"] - r["s"] for r in rec)
    return sum(max(0.0, min(b, r["e"]) - max(a, r["s"])) for r in rec for a, b in govor_vad) / uk


def test_unutrasnjost_auta_kao_tcar():
    b = mb.buka_unutrasnjost(20.0)
    assert len(b) == 20 * SR and np.sqrt(np.mean(b ** 2)) == pytest.approx(1.0, rel=1e-3)
    assert T.tutnjava_db(b) > 25                     # TCAR: +26 do +31 dB ispod 250 Hz


def test_tutnjava_cist_govor_i_glazba_ispod_praga(govor):
    assert T.tutnjava_db(govor[0]) < 0
    assert T.tutnjava_db(T.load_audio(FIX / "glazba.mp3")) < T.TUTNJAVA_PRAG_DB
    assert T.tutnjava_db(np.zeros(SR * 5, np.float32)) is None
    assert T.tutnjava_db(np.zeros(100, np.float32)) is None


def test_cista_snimka_ostaje_ista(govor):
    pozivi = []
    y, p = T.pripremi_zvuk("x.wav", govor[0], ispis=pozivi.append,
                           ucitaj=lambda *a: pytest.fail("čista snimka se ne smije ponovno čitati"))
    assert y is govor[0]
    assert p["filtar_hz"] is None and p["pojacano_db"] == 0.0 and p["razina_dbfs"] > T.TIHO_DBFS
    assert pozivi == [] and T.promjena_pripreme(p) == {}


@pytest.mark.parametrize("snr", [10.0, 5.0, 0.0])
def test_buka_auta_filtar_niskih(govor, tmp_path, snr):
    src, info = _u_autu(govor, snr, tmp_path)
    assert info["snr_siroko_db"] < -15              # tutnjava puno jača od govora (kao TCAR)
    z = T.load_audio(src)
    ispis = []
    y, p = T.pripremi_zvuk(src, z, ispis=lambda *a, **k: ispis.append(a[0]))
    assert p["tutnjava_db"] >= T.TUTNJAVA_PRAG_DB and p["filtar_hz"] == T.FILTAR_HZ
    assert len(y) == len(z) and y.dtype == np.float32 and float(np.abs(y).max()) <= 1.0
    assert T.tutnjava_db(y) < T.tutnjava_db(z) - 15  # filtar je stvarno skinuo tutnjavu
    assert "filtar niskih 200 Hz" in ispis[0] and "zvuk videa ostaje isti" in ispis[0]
    assert T.promjena_pripreme(p)["priprema"][0] == 200


def test_buka_auta_vad_cuje_govor_tek_nakon_pripreme(govor, tmp_path):
    """Kvar iz #121: 0 dB u govornom pojasu → VAD bez ijedne rečenice; s pripremom gotovo sav govor."""
    pytest.importorskip("faster_whisper")
    x, rec = govor
    src, _ = _u_autu(govor, 0.0, tmp_path)
    z = T.load_audio(src)
    prije = T.govor_vad(z)
    y, p = T.pripremi_zvuk(src, z, ispis=lambda *a, **k: None)
    poslije = T.govor_vad(y)
    assert _pokrivenost(prije, rec) < 0.2
    assert _pokrivenost(poslije, rec) > 0.95
    assert sum(b - a for a, b in poslije) < 1.25 * sum(r["e"] - r["s"] for r in rec)   # ne „čuje" buku kao govor
    assert p["pojacano_db"] > 5                      # bez tutnjave je govor tih


def test_filtar_cuva_govorni_pojas_bez_pomaka(tmp_path):
    """60 Hz (motor) pada > 40 dB, 1 kHz ostaje (±0,5 dB) i ne kasni (riječi ostaju na mjestu)."""
    t = np.arange(SR * 4) / SR
    for f, ime in ((60, "nisko.wav"), (1000, "govor.wav")):
        x = 0.3 * np.sin(2 * np.pi * f * t) * (t >= 1.0)
        mb.pisi_wav(tmp_path / ime, x.astype(np.float32))
    nisko = T.load_audio(tmp_path / "nisko.wav", SR, T.filtar_niskih())
    govor = T.load_audio(tmp_path / "govor.wav", SR, T.filtar_niskih())
    rms = lambda y: float(np.sqrt(np.mean(y[2 * SR:] ** 2)))   # noqa: E731
    assert 20 * np.log10(rms(nisko) / (0.3 / np.sqrt(2))) < -40
    assert abs(20 * np.log10(rms(govor) / (0.3 / np.sqrt(2)))) < 0.5
    pocetak = int(np.argmax(np.abs(govor) > 0.05))
    assert abs(pocetak / SR - 1.0) < 0.002


def test_tiha_cista_snimka_pojacana_bez_rezanja(govor):
    x = govor[0] * np.float32(10 ** (-30 / 20))      # ~ −45 dBFS
    y, p = T.pripremi_zvuk("x.wav", x, ispis=lambda *a, **k: None, ucitaj=lambda *a: pytest.fail("bez filtra"))
    assert p["filtar_hz"] is None and p["razina_dbfs"] < T.TIHO_DBFS
    assert p["pojacano_db"] == pytest.approx(T.CILJ_DBFS - p["razina_dbfs"], abs=0.2)
    assert T.razina_dbfs(y) == pytest.approx(T.CILJ_DBFS, abs=0.5)
    assert float(np.abs(y).max()) <= 1.0


def test_pojacanje_ne_tjera_vrhove_preko_nule():
    """Tiha snimka s jednim glasnim mjestom: pojačanje staje da vrh ostane ispod 0 dBFS."""
    x = (0.003 * np.sin(2 * np.pi * 500 * np.arange(SR * 10) / SR)).astype(np.float32)
    x[SR * 5:SR * 5 + 800] = 0.5                      # 50 ms udarac (vrata)
    y, p = T.pripremi_zvuk("x.wav", x, ispis=lambda *a, **k: None, ucitaj=lambda *a: pytest.fail("bez filtra"))
    assert 0 < p["pojacano_db"] < T.CILJ_DBFS - p["razina_dbfs"]
    assert float(np.abs(y).max()) <= 0.991


def test_bez_pripreme(tmp_path):
    src = tmp_path / "a.wav"
    mb.pisi_wav(src, np.zeros(SR, np.float32))
    a, p = T.ucitaj_za_prepoznavanje(NS(bez_pripreme=True), src)
    assert p is None and len(a) == SR
    a, p = T.ucitaj_za_prepoznavanje(NS(bez_pripreme=False), src)
    assert p is not None and p["filtar_hz"] is None


def _projekt_u_autu(govor, tmp_path):
    proj = tmp_path / "auto"
    proj.mkdir()
    wav, _ = _u_autu(govor, 0.0, tmp_path)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "64k",
                    str(proj / "source.mp4")], check=True)
    return proj


@pytest.mark.parametrize("motor", ["whisper", "parakeet"])
def test_transcribe_zapisuje_pripremu(lazni, govor, tmp_path, motor):  # noqa: F811
    """Cijeli transcribe.py (lažni modeli): priprema se ispiše i zapiše u transcript.json → obrada."""
    proj = _projekt_u_autu(govor, tmp_path)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(lazni.parent / "modeli"), LAZNI_FW_LOG=str(proj / "fw.json"), PYTHONUTF8="1",
               LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    osnovno = [sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", motor, "--niti", "2",
               "--device", "cpu"] + (["--pk-kvant", "int8"] if motor == "parakeet" else [])
    r = subprocess.run(osnovno, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Zvuk za prepoznavanje: jaka tutnjava" in r.stdout
    pz = _tr(proj)["obrada"]["priprema_zvuka"]
    assert pz["filtar_hz"] == 200 and pz["tutnjava_db"] >= T.TUTNJAVA_PRAG_DB
    r = subprocess.run(osnovno + ["--bez-pripreme"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Zvuk za prepoznavanje" not in r.stdout
    assert _tr(proj)["obrada"]["priprema_zvuka"] is None


def test_napravi_unutrasnjost(tmp_path):
    """`make_buka_auta.py napravi … --buka unutrasnjost` (lokalno, bez interneta): SNR u pojasu točan."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_buka_auta import _govor_dir
    d, x, rec = _govor_dir(tmp_path)
    p = mb.napravi(d, tmp_path / "u5", 5.0, buka="unutrasnjost")
    assert p["buka"] == "unutrasnjost" and "TCAR" in p["izvor_buke"]
    assert p["snr_db"] == pytest.approx(5.0, abs=0.15) and p["snr_siroko_db"] < -15
