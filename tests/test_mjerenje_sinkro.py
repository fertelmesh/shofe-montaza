"""M14.1: mjerenje sinkronizacije tri izvora u uvjetima auta (tests/mjerenje_sinkro.py) i popravci sinkro.py
koje je našlo — ovojnica samo iz govornog pojasa (buka motora) i pravac kroz izravan zvuk, ne refleksiju."""
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_sinkro as MSK  # noqa: E402
import mjerenje_sinkro as M  # noqa: E402
import sinkro as S  # noqa: E402


def govor_dir(d, trajanje=420.0, sjeme=5):
    """Govoru sličan zvuk bez ponavljanja (slogovi + stanke, make_sinkro.zamor) s „rečenicama" od 4 s."""
    x = MSK.zamor(trajanje, sjeme, M.SR).astype(np.float32)
    x = x / np.abs(x).max() * 0.5
    d.mkdir(parents=True, exist_ok=True)
    with wave.open(str(d / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(M.SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    rec = [{"t": "", "s": float(s), "e": float(s + 4)} for s in np.arange(0.5, trajanje - 5, 5)]
    (d / "referenca.json").write_text(json.dumps({"trajanje": trajanje, "recenice": rec}), encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def snimanje(tmp_path_factory):
    d = tmp_path_factory.mktemp("sinkro_auto")
    g = govor_dir(d / "govor")
    ist = M.napravi(g, d / "0", 0.0, buka="unutrasnjost")
    return d / "0", ist


def test_odjek_izravan_zvuk_najjaci():
    h, d0 = M.odjek(0.15, 1.0, 3)
    assert int(np.argmax(np.abs(h))) == int(round(d0 * M.SR))
    assert abs(d0 - 1.0 / 343) < 1e-9
    assert np.abs(h[int(0.1 * M.SR):]).max() < 0.05      # rep se gasi (RT60)


def test_preuzorkuj_drift_i_pomak():
    t = np.arange(int(100 * M.SR)) / M.SR
    w = np.sin(2 * np.pi * 0.5 * t).astype(np.float32)       # 0,5 Hz: vrijednost = položaj u vremenu
    b = 1 + 200e-6
    y = M.preuzorkuj(w, 10.0, b, 80.0)
    n = np.array([0, int(40 * M.SR), int(79 * M.SR)])
    assert np.allclose(y[n], np.sin(2 * np.pi * 0.5 * (10.0 + n / (M.SR * b))), atol=1e-4)


def test_pojas_i_govorni_pojas_sinkra():
    t = np.arange(4 * M.SR) / M.SR
    x = (np.sin(2 * np.pi * 60 * t) + np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    for y in (M.pojas(x, 300, 3400), ):
        X = np.abs(np.fft.rfft(y))
        f = np.fft.rfftfreq(len(y), 1 / M.SR)
        assert X[np.argmin(np.abs(f - 60))] < 0.01 * X[np.argmin(np.abs(f - 1000))]
    t8 = np.arange(4 * S.SR) / S.SR
    x8 = (np.sin(2 * np.pi * 60 * t8) + np.sin(2 * np.pi * 1000 * t8)).astype(np.float32)
    y = S.speech_band(x8)
    X = np.abs(np.fft.rfft(y))
    f = np.fft.rfftfreq(len(y), 1 / S.SR)
    assert X[np.argmin(np.abs(f - 60))] < 0.01 * X[np.argmin(np.abs(f - 1000))]
    assert abs(X[np.argmin(np.abs(f - 1000))] / (len(y) / 2) - 1) < 0.05


def test_napravi_istina_i_datoteke(snimanje):
    d, ist = snimanje
    assert {p.name for p in d.iterdir()} >= {"glavni.wav", "kamera1.mp4", "kamera2.mp4", "istina.json"}
    k1, k2 = ist["kamere"]["kamera1.mp4"], ist["kamere"]["kamera2.mp4"]
    assert k1["pomak"] < 0 < k2["pomak"] and k1["ppm"] > 0 > k2["ppm"]
    assert k1["do"] < ist["trajanje_glavnog"] < k2["do"]           # jedna ugašena prije, druga poslije glavnog
    assert k1["snr_siroko_db"] < -20                                # buka auta: širokopojasno daleko jača
    for ime, k in ist["kamere"].items():
        info = S.source_info(d / ime)
        assert info["vrsta"] == "video"
        assert abs(info["trajanje"] - (k["do"] - k["od"]) * k["brzina"]) < 0.1


def test_mjeri_unutar_kadra(snimanje):
    d, _ = snimanje
    r = M.mjeri(d, crtaj=False)
    assert r["glavni"] == "glavni.wav"
    for ime, k in r["kamere"].items():
        assert k["pronaden"] and k["sigurnost"] in ("visoka", "srednja"), (ime, k)
        assert k["najveca_ms"] <= 10, (ime, k)                       # cilj je 33 ms; ovdje i odjek i buka
        assert abs(k["ppm_greska"]) < 30, (ime, k)
    assert M.prolazi([r])
    assert (d / "mjerenje.json").exists()


def test_pogreske_i_prolazi():
    ist = {"pomak": -20.0, "brzina": 1.0001, "od": -20.0, "do": 500.0, "trajanje_glavnog": 600.0}
    ts, e = M.pogreske({"pomak": -20.0, "brzina": 1.0001}, ist)
    assert np.allclose(e, 0) and ts[0] == 1.0 and ts[-1] == 499.0
    ts, e = M.pogreske({"pomak": -20.0, "brzina": 1.0}, ist)          # drift zanemaren: raste s vremenom
    assert abs(e[-1] + (499.0 + 20.0) * 0.1) < 1e-6
    dobar = {"snr_db": 0.0, "kamere": {"a": {"unutar_kadra": True}}}
    los = {"snr_db": -10.0, "kamere": {"a": {"unutar_kadra": False}}}
    assert M.prolazi([dobar, los]) and not M.prolazi([dobar, los], cilj_snr=-10)


def test_tablica_i_cli(snimanje, tmp_path):
    d, _ = snimanje
    if not (d / "mjerenje.json").exists():
        M.mjeri(d, crtaj=False)
    md = tmp_path / "sazetak.md"
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "mjerenje_sinkro.py"), "tablica", str(d), "--md", str(md)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "kamera1.mp4" in r.stdout and "CILJ DOSEGNUT" in r.stdout
    assert "| 0 dB | kamera2.mp4 |" in md.read_text(encoding="utf-8")


def test_sinkro_buka_motora_ne_skriva_govor():
    """Kamera u autu: širokopojasno 35 dB više buke motora (ispod 200 Hz) nego govora. Prije M14.1 je ovojnica
    pratila motor i izvor nije bio pronađen; s ovojnicom iz govornog pojasa pomak je točan."""
    sr = S.SR
    g = MSK.zamor(120.0, 9, sr)
    rng = np.random.default_rng(1)
    n = len(g)
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / sr)
    X *= np.where((f > 20) & (f < 200), 1 / np.maximum(f, 30), 0)
    motor = np.fft.irfft(X, n)
    motor *= np.sqrt(np.mean(g ** 2)) / np.sqrt(np.mean(motor ** 2)) * 10 ** (35 / 20)
    motor *= 1 + 0.5 * np.sin(2 * np.pi * np.arange(n) / sr / 7.0)          # motor pojačava i stišava
    pomak = 12.345
    k = int(pomak * sr)
    cam = g[k:] + motor[: n - k]

    def i16(x):
        return np.clip(x / np.abs(x).max() * 20000, -32767, 32767).astype(np.int16)

    r = S.align(i16(g), i16(cam))
    assert r["pronaden"] and r["sigurnost"] in ("visoka", "srednja"), r
    assert abs(r["pomak"] - pomak) < 0.002, r


def test_pravac_kroz_izravan_zvuk_ne_refleksiju():
    """8 prozora uhvati izravan zvuk, 5 ranu refleksiju 3 ms kasnije: pravac (drift) ide kroz izravne."""
    ts = np.linspace(20, 560, 13)
    b, a = 1 / (1 - 97e-6), 27.9
    tr = a + b * ts
    refl = np.array([2, 5, 6, 8, 10])
    tr_m = tr.copy()
    tr_m[refl] -= 0.003 * b          # izvor kasni 3 ms → u glavnom ranije
    line = S.robust_line(ts, tr_m)
    assert line["slozni"] == 13                                  # sigurnost računa sve složne na 4 ms
    assert abs(line["a"] - a) < 2e-4 and abs((1 / line["b"] - 1) * 1e6 + 97) < 0.5, line


def test_workflow():
    y = (ROOT / ".github" / "workflows" / "sinkro.yml").read_text(encoding="utf-8")
    assert "mjerenje_sinkro.py napravi" in y and "mjerenje_sinkro.py mjeri" in y
    assert "make_fleurs_razgovor.py" in y and "demand" in y
    assert "shofe-montaza/scripts/sinkro.py" in y
