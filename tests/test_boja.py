"""Boja slike iz uzorka (M5.8c2): mjere boje, filter koji tvoju snimku približi uzorku (provjeren kroz ffmpeg),
granice, predmemorija u projektu, imena boja kao prije."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import boja  # noqa: E402
from common import GRADES  # noqa: E402


def slika(seed=1, w=320, h=568, sat=0.5, topl=0.0):
    """Šarene pločice (RGB) s malo šuma: zasićenost i toplina po želji."""
    rng = np.random.default_rng(seed)
    t = rng.uniform(60, 200, (h // 40 + 1, w // 40 + 1, 3))
    img = np.kron(t, np.ones((40, 40, 1)))[:h, :w]
    g = img.mean(axis=2, keepdims=True)
    img = g + sat * (img - g)
    img[..., 0] += 255 * topl / 2
    img[..., 2] -= 255 * topl / 2
    img += rng.normal(0, 4, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def test_mjere():
    sivo = np.full((100, 100, 3), 128, np.uint8)
    m = boja.mjere(sivo, bgr=False)
    assert m["zasicenost"] == 0 and m["kontrast"] == 0 and abs(m["svjetlina"] - 128 / 255) < 1e-3
    assert abs(m["vinjeta"] - 1) < 1e-6
    toplo = boja.mjere(slika(topl=0.2), bgr=False)
    assert toplo["toplina"] > 0.15 and boja.mjere(slika(topl=-0.2), bgr=False)["toplina"] < -0.15
    # BGR i RGB: ista slika, iste mjere
    s = slika()
    assert boja.mjere(s[..., ::-1], bgr=True) == pytest.approx(boja.mjere(s, bgr=False))
    v = s.copy()
    v[:60, :60] //= 3
    assert boja.mjere(v, bgr=False)["vinjeta"] < boja.mjere(s, bgr=False)["vinjeta"]


def test_filter_priblizi_uzorku():
    slike = [slika(k, sat=0.45) for k in range(4)]
    cilj = {"zasicenost": 0.42, "kontrast": 0.13, "svjetlina": 0.5, "toplina": 0.09, "vinjeta": 0.97}
    vf, p, prije, poslije = boja.izracunaj(cilj, slike)
    assert "colorchannelmixer" in vf and "eq=" in vf and "vignette" not in vf
    for k in ("zasicenost", "kontrast", "toplina", "svjetlina"):
        assert abs(poslije[k] - cilj[k]) <= 0.35 * abs(prije[k] - cilj[k]) + 0.012, (k, prije, poslije, cilj)
    # filter radi u ffmpegu kao u renderu: iste brojke kad ga ponovno primijenimo
    nove = boja.primijeni_filter(boja._yuv(slike), vf)
    assert boja.medijan([boja.mjere(s, bgr=False) for s in nove]) == pytest.approx(poslije, abs=0.01)


def test_granice_i_crnobijelo():
    slike = [slika(k, sat=0.3) for k in range(3)]
    ludo = {"zasicenost": 0.99, "kontrast": 0.9, "svjetlina": 0.95, "toplina": 0.9, "vinjeta": 0.2}
    vf, p, prije, poslije = boja.izracunaj(ludo, slike)
    assert p["saturation"] <= boja.GRANICE["saturation"][1] and p["contrast"] <= boja.GRANICE["contrast"][1]
    assert p["toplo"] <= boja.GRANICE["toplo"][1] and p["brightness"] <= boja.GRANICE["brightness"][1]
    assert p["vinjeta"] and "vignette=angle=" in vf                 # tamni kutovi uzorka
    sivo, _, _, posl = boja.izracunaj(dict(ludo, zasicenost=0.02, vinjeta=1.0), slike)
    assert sivo.startswith("hue=s=0") and posl["zasicenost"] < 0.02


def test_grade_imena_i_zamjena(tmp_path):
    assert boja.grade({"boja_slike": "toplo"}) == (GRADES["toplo"], None)
    assert boja.grade({}) == (GRADES["neutralno"], None)
    st = {"boja_slike": "uzorak", "boja_najbliza": "kino",
          "boja_cilj": {"zasicenost": 0.3, "kontrast": 0.2, "svjetlina": 0.45, "toplina": 0.0, "vinjeta": 0.7}}
    assert boja.grade(st) == (GRADES["kino"], None)                  # bez projekta: najbliža boja
    vf, nap = boja.grade(st, tmp_path)                               # nema source.mp4
    assert vf == GRADES["kino"] and "najbliža" in nap
    assert boja.grade(dict(st, boja_cilj={"zasicenost": 1}))[0] == GRADES["neutralno"]   # nepotpune mjere


def test_vremena_iz_rezova():
    cuts = [{"a": 10.0, "b": 12.0, "o": 0.0}, {"a": 20.0, "b": 26.0, "o": 2.0}]
    v = boja.vremena_iz_rezova(cuts, n=4)
    assert len(v) == 4 and all(10 <= t <= 12 or 20 <= t <= 26 for t in v)
    assert v[0] == pytest.approx(11.0) and v[-1] == pytest.approx(25.0)
    assert boja.vremena_iz_rezova([]) == []


def test_grade_na_snimci_i_predmemorija(tmp_path, monkeypatch):
    import make_montaza_klip as MK
    words, dur = MK.rijeci()
    MK.make(tmp_path / "source.mp4", min(dur, 4.0))
    st = {"boja_slike": "uzorak", "boja_najbliza": "toplo",
          "boja_cilj": {"zasicenost": 0.55, "kontrast": 0.2, "svjetlina": 0.5, "toplina": 0.12, "vinjeta": 0.95}}
    cuts = [{"a": 0.5, "b": 3.5, "o": 0.0}]
    vf, nap = boja.grade(st, tmp_path, cuts)
    assert vf != GRADES["toplo"] and "colorchannelmixer" in vf and nap.startswith("boja slike iz uzorka")
    assert (tmp_path / "boja_izvora.json").exists()

    def ne_smije(*a, **k):
        raise AssertionError("predmemorija nije iskorištena")
    monkeypatch.setattr(boja, "slicice_snimke", ne_smije)
    assert boja.grade(st, tmp_path, cuts) == (vf, nap)
