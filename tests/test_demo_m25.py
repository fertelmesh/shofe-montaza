"""M25.4b: demo za pregled M25 (tests/make_demo_m25.py) — reel koji je Shofe napravio na svježem Windowsu
(prvo_pokretanje.yml), i probna snimka s nacrtanim vozačem (tests/prvo_pokretanje.py)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m20 as M20  # noqa: E402
import make_demo_m25 as D  # noqa: E402
import prvo_pokretanje as PP  # noqa: E402


@pytest.fixture(scope="module")
def d():
    return D.podaci()


def test_sve_radi_na_svjezem_windowsu(d):
    assert d["radi"] == {"reel": True, "epizoda": True, "prekid": True}
    assert 1.6 < d["skinuto_gb"] < 1.9 and d["instalacija_s"] < 300
    # drugi reel ne skida ništa, pa nije sporiji od prvog
    assert d["reel"]["drugi"]["tekst iz govora"] < d["reel"]["prvi"]["tekst iz govora"]


def test_claude_popravlja_a_ne_kvari(d):
    assert d["claude"]["nema"] == [] and len(d["claude"]["ispravljeno"]) == 7
    assert d["poslije"] <= d["prije"] / 2
    # što je ostalo krivo bilo je krivo i prije: ispravak nije dodao novu krivu riječ, osim zadržanog „jer”
    prije = {tuple(x) for x in d["prije_popis"]}
    assert all(tuple(x) in prije or x == ["", "jer"] for x in d["poslije_popis"])


def test_odluke_bez_reference():
    """claude.json je napisan prije reference: riječi koje je Claude previdio smiju ostati krive, i demo ih pokazuje."""
    o = json.loads(PP.CLAUDE.read_text(encoding="utf-8"))
    assert "bez reference" in o["opis"] and 3 <= len(o["hook"].split()) <= 7 and 2 <= len(o["naglasi"]) <= 6


def test_claude_uredi(tmp_path):
    e = {"odsjecci": [{"tekst": "ide i šalica s nožnog paru."}, {"tekst": "uvjereni u suprotku,"}], "hook": ""}
    (tmp_path / "edit.json").write_text(json.dumps(e), encoding="utf-8")
    r = PP.claude_uredi(tmp_path)
    n = json.loads((tmp_path / "edit.json").read_text(encoding="utf-8"))
    assert [o["tekst"] for o in n["odsjecci"]] == ["ide i šalica snažne kave.", "uvjereni u suprotno,"]
    assert ["šalica s nožnog paru", "šalica snažne kave"] in r["ispravljeno"] and "sadržaju" in r["nema"]
    assert n["hook"] and n["naglasi"]


def test_sazetak_bez_paketa():
    """Posao `sazetak` ima samo Python: prvo_pokretanje.py se mora učitati bez numpyja i OpenCV-a."""
    r = subprocess.run([sys.executable, "-S", "-c", "import sys; sys.modules['numpy'] = sys.modules['cv2'] = None; "
                        "sys.path.insert(0, sys.argv[1]); import prvo_pokretanje", str(ROOT / "tests")], capture_output=True)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")


def test_krivih():
    rec = [[0, 1, "Broj prisutnih bio je velik."]]
    assert D.krivih([{"tekst": "Broj prisutnih bio je velik."}], rec) == (0, [])
    n, popis = D.krivih([{"tekst": "Broj prisutni bio je velik."}, {"tekst": "eee", "zadrzi": False}], rec)
    assert n == 1 and popis == [["prisutnih", "prisutni"]]


def test_minute():
    assert [D._min(x) for x in (13.1, 59.6, 60, 72.5, 179.5)] == ["13 s", "1 min", "1 min", "1 min 12 s", "3 min"]


def test_nacrtani_vozac():
    """Usta se otvaraju s glasom, cesta se kreće, lice je na istom mjestu (kadar i titlovi ga traže)."""
    pytest.importorskip("cv2")
    a, b, c = PP.nacrtaj_auto(30, 0.0, 30), PP.nacrtaj_auto(30, 1.0, 30), PP.nacrtaj_auto(45, 0.0, 30)
    assert a.shape == (1920, 1080, 3)
    razlika = np.argwhere(np.abs(a.astype(int) - b).sum(2) > 0)
    assert 850 < razlika[:, 0].min() and razlika[:, 0].max() < 1050      # samo usta
    assert (np.abs(a[250:700, 80:300].astype(int) - c[250:700, 80:300]).sum(2) > 0).mean() > 0.02


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_snimka_i_izvoz_demoa(tmp_path):
    pytest.importorskip("cv2")
    ep, reel = tmp_path / "ep", tmp_path / "Moji reelovi"
    (ep / "snimke").mkdir(parents=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(ROOT / "tests" / "fixtures" / "razgovor.m4a"), "-ar", "48000",
                    str(ep / "snimke" / "ZOOM0001.WAV")], check=True)
    (ep / "referenca.json").write_text(json.dumps({"recenice": [{"s": 0.6, "e": 1.8, "t": "Prva."}]}), encoding="utf-8")
    f = PP.snimke(ep, reel, trajanje=2, fps=30)
    for p in ("shofe_projekt", "shofe_projekt_2"):
        (reel / p).mkdir()
        (reel / p / "edit.json").write_text(json.dumps(
            {"hook": "Naslov", "odsjecci": [{"id": 1, "od": 0, "do": 1, "tekst": "Prva.", "zadrzi": True}]}), encoding="utf-8")
    shutil.copy(f, reel / "shofe_projekt" / "reel_v2.mp4")
    log = []
    info = PP.demo(ep, reel / "shofe_projekt", tmp_path / "demo", {"ispravljeno": [], "nema": []},
                   ispis=lambda *a, **k: log.append(f"2026-12-21T10:00:00Z {a[0]}"))
    t = "\n".join(log)
    assert M20._iz_loga(t, *PP.DEMO_OZNAKE["reel"]) == (tmp_path / "demo" / "reel.mp4").read_bytes()
    assert json.loads(M20._iz_loga(t, *PP.DEMO_OZNAKE["info"]).decode("utf-8")) == info
    assert info["recenice"] == [[0.5, 1.7, "Prva."]]


def test_demo_i_upute():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M25_prvi_reel.mp4" in t and "make_demo_m25.py" in t and "CC BY 4.0" in t and D.REDAK in t
    assert (M2.DEMO / "M25_prvi_reel.mp4").stat().st_size < 8e6 and (M2.DEMO / "M25_prvi_reel.png").exists()
    assert not list(M2.DEMO.glob("M24_*"))
    assert D.REDAK in (ROOT / "README.md").read_text(encoding="utf-8")      # isti redak kao u uputama
