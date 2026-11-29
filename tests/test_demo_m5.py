"""Pomoćne funkcije i podaci demo skripte za pregled M5 (tests/make_demo_m5.py); sam demo se ne renderira u CI-ju."""
import json
from pathlib import Path

import numpy as np
import pytest

import make_demo_m5 as demo

ROOT = Path(__file__).resolve().parent.parent


def test_scenarij_ima_sto_predloziti():
    tekst = " ".join(t for t, _ in demo.MARKO).lower()
    for okidac in ("ja sam marko", "deset minuta", "prvo", "najvažnije", "nekad", "zamisli", "i gotovo"):
        assert okidac in tekst
    assert all(0 < p <= 1.0 for _, p in demo.MARKO + demo.UZORAK)
    assert any(t.startswith(demo.IZA[0]) for t, _ in demo.MARKO)
    assert demo.STIL_UZORKA not in {p.stem for p in (ROOT / "shofe-montaza" / "styles").glob("*.json")}


def test_claudeov_pregled(tmp_path):
    pr = {"pregledao_claude": False, "prijedlozi": [
        {"id": "P1", "tip": "zamrzni", "parametri": {"oznaka": "Marko iz Kutine"}, "uzmi": True},
        {"id": "P2", "tip": "trzaj", "parametri": {}, "uzmi": True},
        {"id": "P7", "tip": "trzaj", "parametri": {}, "uzmi": True},
        {"id": "P8", "tip": "pad", "parametri": {}, "uzmi": False}]}
    (tmp_path / "efekti_prijedlog.json").write_text(json.dumps(pr), encoding="utf-8")
    uzeti = demo.claude_pregled(tmp_path)
    novo = json.loads((tmp_path / "efekti_prijedlog.json").read_text(encoding="utf-8"))
    assert novo["pregledao_claude"] is True
    assert [p["id"] for p in uzeti] == ["P1", "P2", "P8"]          # pad umjesto drugog trzaja, gustoća ista
    assert novo["prijedlozi"][0]["parametri"]["oznaka"] == demo.OZNAKA


def test_linije_i_zadnji_reel(tmp_path):
    ispis = "Rezovi: 12/min\n\n  Zumovi: nagli 4\nnešto drugo\nBoja slike: kino\n"
    assert demo.linije_iz(ispis, r"(Rez|Zum|Boja)") == ["Rezovi: 12/min", "Zumovi: nagli 4", "Boja slike: kino"]
    assert demo.linije_iz(ispis, r"(Rez|Zum|Boja)", najvise=1) == ["Rezovi: 12/min"]
    for ime in ("reel_v1.mp4", "reel_v2.mp4", "reel_v10.mp4", "reel_v10_K1.mp4"):
        (tmp_path / ime).write_bytes(b"")
    assert demo.last_reel(tmp_path).name == "reel_v10.mp4"
    popis = "Efekti:\n  E1   00:00.87-00:02.30  zamrzni  oznaka „Marko“\n  E2   00:04.07-00:05.10  trzaj\n"
    assert len(demo.efekti_linije(popis)) == 2


def test_nacrtana_osoba_ima_lice():
    cv2 = pytest.importorskip("cv2")
    img = demo.soba("marko")
    pozadina = img.copy()
    demo.nacrtaj_osobu(img, 360, 500, 140, *demo.OSOBA["marko"][:3], 0.5)
    assert (np.abs(img.astype(int) - pozadina).sum(axis=2) > 0).mean() > 0.15     # osoba zauzme dio kadra
    yunet = ROOT / "shofe-montaza" / "models" / "yunet.onnx"
    d = cv2.FaceDetectorYN.create(str(yunet), "", (img.shape[1], img.shape[0]), 0.6)
    _, lica = d.detect(img)
    assert lica is not None and len(lica) == 1
    x, y, w, h = lica[0][:4]
    assert x < 360 < x + w and y < 500 < y + h
