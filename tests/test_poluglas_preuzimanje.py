"""M17.2d2d2: tests/poluglas_preuzimanje.py (sažetak CI posla koji stvarno skine veliki model poluglasa)."""
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / "shofe-montaza" / "scripts"))
import poluglas_preuzimanje as pp  # noqa: E402


def test_slaganje():
    assert pp.slaganje([], []) == 1.0
    assert pp.slaganje([(1, 2)], []) == 0.0
    assert pp.slaganje([(1, 2), (5, 6)], [(1.5, 2.2), (5.1, 5.4)]) == 1.0
    # jedan od dva pogođen, jedini drugi točan → odziv 0,5, preciznost 1
    assert pp.slaganje([(1, 2), (5, 6)], [(1.5, 2.2)]) == pytest.approx(2 / 3)
    assert pp.slaganje([(1, 2)], [(2, 3)]) == 0.0     # samo dodir nije preklapanje


def _mapa(tmp_path, ime, pol, sustav="linux", skidanje=True):
    m = tmp_path / ime
    m.mkdir()
    (m / "mjerenje.json").write_text(json.dumps({
        "minuta": 3.0, "ucitavanje_s": 2.1, "sekundi": 45.0, "s_po_minuti": 15.0, "vrh_ram_mb": 1900,
        "niti": 4, "jezgri": 4, "sustav": sustav, "poluglasova": len(pol), "poluglasovi": pol}), encoding="utf-8")
    if skidanje:
        (m / "skidanje.json").write_text(json.dumps({"sekundi": 40.0, "mb": 815}), encoding="utf-8")
    return m


def test_sazetak_slazu_se(tmp_path, capsys):
    a = _mapa(tmp_path, "Linux", [[1.0, 1.4], [70.2, 70.9]])
    b = _mapa(tmp_path, "Windows", [[1.02, 1.38], [70.3, 70.8]], sustav="win32", skidanje=False)
    md, greske = pp.sazetak([pp.ucitaj(a), pp.ucitaj(b)])
    assert greske == []
    assert "| Linux (linux) | 4 / 4 | 40 s (20 MB/s) | 2,1 s | 15,0 s | 1,9 GB | 2 u 3,0 min |" in md
    assert "| Windows (win32) | 4 / 4 | ? |" in md
    assert "F1 1,000" in md
    assert pp.main(["sazetak", str(a), str(b), "--md", str(tmp_path / "s.md")]) == 0
    assert (tmp_path / "s.md").read_text(encoding="utf-8") == md


def test_sazetak_greske(tmp_path):
    a = _mapa(tmp_path, "Linux", [[1.0, 1.4], [70.2, 70.9]])
    b = _mapa(tmp_path, "Windows", [[30.0, 30.5]], sustav="win32")
    c = _mapa(tmp_path, "Prazno", [])
    md, greske = pp.sazetak([pp.ucitaj(a), pp.ucitaj(b), pp.ucitaj(c)])
    assert any("Prazno: 0 poluglasova" in g for g in greske)
    assert any("Linux ↔ Windows: F1 0.000" in g for g in greske)
    assert "**Greške:**" in md
    assert pp.main(["sazetak", str(a), str(b)]) == 1


def test_skini_kad_je_model_vec_tu(tmp_path, monkeypatch):
    """Kroz pravi doctor.py: model već u SHOFE_MODELI → oba poziva [OK] bez skidanja, veličina zapisana."""
    import poluglas_bert as pb
    modeli = tmp_path / "modeli"
    put = pb.put_modela(modeli)
    put.parent.mkdir(parents=True)
    put.write_bytes(b"x" * 2_000_000)
    monkeypatch.setenv("SHOFE_MODELI", str(modeli))
    assert pp.main(["skini", str(tmp_path / "izlaz")]) == 0
    sk = json.loads((tmp_path / "izlaz" / "skidanje.json").read_text(encoding="utf-8"))
    assert sk["mb"] == 2 and sk["sekundi"] >= 0


def test_skini_bez_interneta(tmp_path, monkeypatch):
    """Skidanje koje ne uspije (URL koji ne postoji, bez mreže) → 1, ništa zapisano."""
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path / "modeli"))
    monkeypatch.setattr(pp, "_doctor", lambda *a: type("R", (), {"returncode": 1, "stdout": "[!!] poluglas: x"})())
    assert pp.skini(tmp_path / "izlaz") == 1
    assert not (tmp_path / "izlaz" / "skidanje.json").exists()
