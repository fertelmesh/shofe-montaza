"""M14.2: čišćenje šuma govora (afftdn) ne smije pomaknuti govor prema slici.

ffmpeg-ov afftdn vrati zvuk zakašnjen za pola prozora (6.1: 25 ms) i to ne nadoknađuje; lanac.yml je to izmjerio
bljeskom i tonom u gotovom videu (slika ~25 ms ispred govora u svakom videu). render.cisti_govor() izmjeri
kašnjenje i oduzme ga.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import render  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
SR = 48000


def _kroz(af, x):
    r = subprocess.run([FFMPEG, "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", af,
                        "-f", "f32le", "-"], input=x.astype(np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def _kasnjenje(x, y):
    n = 1 << int(np.ceil(np.log2(2 * len(x))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)
    return int(np.argmax(c[: SR // 4]))


def _signal():
    rng = np.random.default_rng(4)
    x = (rng.standard_normal(2 * SR) * 0.005).astype(np.float32)
    x[SR // 2: SR // 2 + SR // 5] += rng.standard_normal(SR // 5).astype(np.float32) * 0.3
    return x


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_afftdn_kasni_a_mjerenje_to_vidi():
    d = render.afftdn_kasnjenje()
    assert 0.0 <= d <= 0.1
    x = _signal()
    assert _kasnjenje(x, _kroz(render.AFFTDN, x)) == pytest.approx(d * SR, abs=2)


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_govorni_lanac_bez_kasnjenja_iste_duljine():
    x = _signal()
    st = {"zvuk_ciscenje": True}
    g, _ = render.audio_graph([], st, {}, 2.0, [], None, None)
    lanac = next(line for line in g if line.startswith("[vraw]")).split("]", 1)[1].rsplit("[", 1)[0]
    assert "afftdn" in lanac and "atrim" in lanac
    y = _kroz(lanac, x)
    assert len(y) == len(x)
    assert _kasnjenje(x, y) <= 1                  # ≤ 1 uzorak (prije: 1200 = 25 ms)
