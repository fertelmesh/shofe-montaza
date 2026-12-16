"""M20.1b2: pjesma benda u buci auta — model glazbe sluša zvuk s filtrom niskih, čišćenjem i razinom samo uz jaku
tutnjavu; čista snimka ide kao prije (isti objekt).

Logika pripreme se testira bez modela; pravi model (CED-tiny) kad je skinut ili SHOFE_GOVORNICI_TEST=1.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import nastupi as NA  # noqa: E402
import make_nastup as MN  # noqa: E402
import make_buka_auta as MB  # noqa: E402
from test_nastupi import _model_ready  # noqa: E402

SR = 16000


def _govor(n, sjeme=1):
    """Govorni pojas: šum 300–3400 Hz u slogovima (4 Hz), RMS ~0,05."""
    rng = np.random.default_rng(sjeme)
    X = np.fft.rfft(rng.normal(0, 1, n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < 300) | (f > 3400)] = 0
    x = np.fft.irfft(X, n)
    x *= (np.sin(2 * np.pi * 4 * np.arange(n) / SR) > 0)
    return (x / np.sqrt(np.mean(x ** 2)) * 0.05).astype(np.float32)


def test_cista_snimka_ista():
    x = _govor(30 * SR)
    poziv = []
    z, podaci = NA.pripremi_zvuk("x.mp4", x, ucitaj=lambda *a: poziv.append(a))
    assert z is x and podaci is None and not poziv
    xi = (x * 32767).astype(np.int16)           # i int16 iz analyze.decode_audio
    z, podaci = NA.pripremi_zvuk("x.mp4", xi, ucitaj=lambda *a: poziv.append(a))
    assert z is xi and podaci is None and not poziv


def test_tutnjava_filtar_ciscenje_razina(monkeypatch):
    monkeypatch.delenv("SHOFE_NASTUPI_PRIPREMA", raising=False)
    n = 30 * SR
    b = MB.buka_unutrasnjost(30.0, 3).astype(np.float32)[:n]
    x = (_govor(n) + b * 0.4) * 0.2       # tutnjava jaka, cijeli signal tih (kao diktafon u lancu: × 0,17)
    pozivi = []

    def ucitaj(src, sr, filtar):
        pozivi.append((src, sr, filtar))
        return _govor(n) * 0.2            # „filtrirano”: ostao samo govorni pojas, tih

    z, podaci = NA.pripremi_zvuk("ep.mp4", x, ucitaj=ucitaj)
    assert pozivi == [("ep.mp4", SR, "highpass=f=200:p=2,highpass=f=200:p=2")]
    assert podaci["filtar_hz"] == 200 and podaci["ciscenje"] == "spektar" and podaci["tutnjava_db"] >= 15
    assert podaci["pojacano_db"] > 5                              # tih zvuk nakon filtra → razina −23 dBFS
    import transcribe as T
    assert abs(T.razina_dbfs(z, SR) - NA.PRIPREMA_CILJ_DBFS) < 1.5
    assert len(z) == n and z.dtype == np.float32 and np.abs(z).max() <= 1.0


def test_prekidac_bez_pripreme(monkeypatch):
    monkeypatch.setenv("SHOFE_NASTUPI_PRIPREMA", "0")
    n = 20 * SR
    x = _govor(n) + MB.buka_unutrasnjost(20.0, 3).astype(np.float32)[:n] * 0.4
    z, podaci = NA.pripremi_zvuk("ep.mp4", x, ucitaj=lambda *a: pytest.fail("ne smije čitati"))
    assert z is x and podaci is None


def test_u_autu_snr():
    y = MN.audio()
    z = MN.u_autu(y, 10)
    assert len(z) == len(y) and np.abs(z).max() <= 0.9 + 1e-6
    import transcribe as T
    assert T.tutnjava_db(z.astype(np.float32), SR) >= T.TUTNJAVA_PRAG_DB
    assert T.tutnjava_db(y.astype(np.float32), SR) < T.TUTNJAVA_PRAG_DB


def _run(proj, env=None):
    import os
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run([sys.executable, str(SCRIPTS / "nastupi.py"), str(proj)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=e)
    assert r.returncode == 0, r.stdout + r.stderr
    return r, json.loads((proj / "nastupi.json").read_text(encoding="utf-8"))


@pytest.mark.skipif(not _model_ready(), reason="model za glazbu nije skinut (postavi SHOFE_GOVORNICI_TEST=1)")
def test_pravi_model_pjesma_u_autu(tmp_path):
    # 0 dB u govornom pojasu: bez pripreme model ne vidi pjesmu (M20.1b1 u lancu, 10 dB DEMAND), s pripremom da;
    # radio ispod razgovora i džingl od 10 s i dalje nisu pjesme
    proj = MN.make(tmp_path / "auto", buka_db=0)
    r, d = _run(proj, {"SHOFE_NASTUPI_PRIPREMA": "0"})
    assert NA.active(d) == [] and d["priprema"] is None, r.stdout
    r, d = _run(proj)
    assert "filtar niskih 200 Hz" in r.stdout
    assert d["priprema"]["filtar_hz"] == 200 and d["priprema"]["tutnjava_db"] >= 15
    act = NA.active(d)
    assert len(act) == 1, r.stdout
    s = act[0]
    assert 18.9 <= s["od"] <= 20.3 and 67.5 <= s["do"] <= 71.5, s     # iste granice kao u tišini
    assert s["sigurnost"] >= 0.6
