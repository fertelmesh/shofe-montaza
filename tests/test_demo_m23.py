"""M23.5a: demo za pregled M23 (tests/make_demo_m23.py) — prijedlozi isječaka iz epizode iz auta (Sabor + buka
auta 10 dB, paket M23.1) prije M23 (Shofe 0.99.74) i sada (s govornicima iz zvuka, M23.4b2)."""
import json
import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m23 as D  # noqa: E402


@pytest.fixture(scope="module")
def d():
    return D.podaci()


def test_prije_iz_starog_shofea():
    """Prijedlozi prije = isjecci.py Shofea 0.99.74 (commit M23.1), 10 prijedloga bez tema i govornika."""
    p = json.loads(D.PRIJE.read_text(encoding="utf-8"))
    assert p["shofe"] == "0.99.74" and p["commit"] == D.STARI_COMMIT
    assert len(p["isjecci"]) == 10 and p["teme"] is None and p["govornici"] is None


def test_po_pravilima_3_na_6(d):
    """ROADMAP M23.1 / M23.4b3a: u buci bez tema 3 / 10 → s pravim govornicima 6 / 10; preko dva govora 4 → 1."""
    assert d["prije"]["objavljivo"] == 3 and d["sada"]["objavljivo"] == 6
    assert d["prije"]["preko_dva_govora"] == 4 and d["sada"]["preko_dva_govora"] == 1
    assert d["sada"]["usred_recenice"] < d["prije"]["usred_recenice"]
    assert d["verzije"]["sada"] == (ROOT / "shofe-montaza" / "VERSION").read_text(encoding="utf-8").strip()


def test_primjer_1_isti_pocetak(d):
    """„Na kraju mladi …”: prije prelazi u govor drugog čovjeka, sada završi na kraju svoje misli."""
    p, s = d["primjeri"]["p1"]["prije"], d["primjeri"]["p1"]["sada"]
    assert p["pogreske"] == ["teme"] and s["pogreske"] == []
    assert abs(p["od"] - s["od"]) < 0.1 and s["do"] < p["do"] - 5
    assert len({g for _, g in p["rijeci_boje"]}) == 2 and len({g for _, g in s["rijeci_boje"]}) == 1
    assert s["kraj_teksta"].endswith("izbore.")


def test_primjer_2_lazna_tocka(d):
    """„Gubi pravo na.”: prije prijedlog s lažnom točkom preko dva govora; sada ga nema, umjesto njega cijela
    misao jednog čovjeka (Ustavna osnova …)."""
    p = d["primjeri"]["p2"]["prije"]
    assert p["kraj_teksta"].endswith("Gubi pravo na.") and {"pocetak", "kraj", "teme"} <= set(p["pogreske"])
    assert d["primjeri"]["p2"]["sada"] is None
    s3 = d["primjeri"]["p3"]["sada"]
    assert s3["pogreske"] == [] and s3["pocetak_teksta"].startswith("Ustavna osnova")
    assert not any(616 <= c["od"] <= 620 for c in d["prije"]["isjecci"])


def test_primjeri_u_prozorima_zvuka(d):
    for k, v in (("p1", d["primjeri"]["p1"]["prije"]), ("p1", d["primjeri"]["p1"]["sada"]),
                 ("p2", d["primjeri"]["p2"]["prije"]), ("p3", d["primjeri"]["p3"]["sada"])):
        od, do = D.PROZORI[k]
        assert od <= v["od"] - 0.15 and v["do"] + 0.25 <= do, k


def test_tekst_html_uokviri_rub(d):
    h, leg, n = D.tekst_html(d["primjeri"]["p2"]["prije"])
    assert n == 2 and h.count("class='los'") == 2 and "govornik B" in leg
    h, leg, n = D.tekst_html(d["primjeri"]["p1"]["sada"])
    assert n == 1 and "class='los'" not in h


def _govor(tmp_path, ref, sekundi=1700, sr=16000):
    g = tmp_path / "govor"
    g.mkdir()
    with wave.open(str(g / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(sekundi * sr) * 0.05) * 8000).astype("<i2").tobytes())
    (g / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return g


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path, monkeypatch):
    """CI ispiše tri prozora i vremena govora; uvoz ih vrati i odbije drukčiju snimku."""
    ref = D.paket()["referenca"]
    g = _govor(tmp_path, {"trajanje": ref["trajanje"], "sjeme": 5, "govori": ref["govori"]})
    linije = []
    info = D.zvuk(g, tmp_path / "izlaz", ispis=lambda *a, **k: linije.append(" ".join(map(str, a))))
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-20T08:20:00.0000000Z {x}" for x in linije), encoding="utf-8")
    monkeypatch.setattr(D, "FIX", tmp_path / "f")
    monkeypatch.setattr(D, "INFO", tmp_path / "f" / "zvuk.json")
    D.uvoz(log)
    for k in D.PROZORI:
        assert (tmp_path / "f" / f"{k}.opus").read_bytes() == (tmp_path / "izlaz" / f"{k}.opus").read_bytes()
    assert D.provjeri_istu_snimku(info)
    krivo = dict(info, govori=[[x + 1, y + 1] for x, y in info["govori"]])
    assert not D.provjeri_istu_snimku(krivo)


def test_workflow():
    t = (ROOT / ".github" / "workflows" / "demo_m23.yml").read_text(encoding="utf-8")
    assert "make_sabor.py govor/sabor --minuta 25 --sjeme 5 --izvor sabor_izvor --datoteka 60" in t
    assert "--snr 10" in t and "make_demo_m23.py zvuk govor/sabor_buka10" in t
    y = (ROOT / ".github" / "workflows" / "isjecci.yml").read_text(encoding="utf-8")
    assert "inputs.datoteka || '60'" in y and "inputs.minuta || '25'" in y and "inputs.sjeme || '5'" in y


def test_zvuk_u_fixtures():
    """Zvuk iz CI-ja: ista snimka kao paket M23.1 (vremena govora), mali."""
    if not D.INFO.exists():
        pytest.skip("zvuk još nije uvezen")
    info = json.loads(D.INFO.read_text(encoding="utf-8"))
    assert D.provjeri_istu_snimku(info) and "CC BY-SA 4.0" in info["izvor"]
    for k in D.PROZORI:
        assert D.zvuk_put(k).stat().st_size < 200_000


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    if "M23_isjecci_auto.mp4" not in t:
        pytest.skip("demo M23 još nije napravljen")
    assert "CC BY-SA 4.0" in t and "make_demo_m23.py" in t and "ParlaSpeech" in t and "DEMAND" in t
    assert "demo M22" in t and "#300" in t
    for ime in ("M23_isjecci_auto.mp4", "M23_isjecci_auto.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime
