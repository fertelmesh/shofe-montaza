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


def _mapa(tmp_path, ime, pol, sustav="linux", skidanje=True, s_po_minuti=15.0, procesor=None, vnni=None,
          niti2=None):
    m = tmp_path / ime
    m.mkdir()
    dod = {} if procesor is None else {"procesor": procesor, "vnni": vnni}
    (m / "mjerenje.json").write_text(json.dumps({
        "minuta": 3.0, "ucitavanje_s": 2.1, "sekundi": 45.0, "s_po_minuti": s_po_minuti, "vrh_ram_mb": 1900,
        "niti": 4, "jezgri": 4, "sustav": sustav, **dod, "poluglasova": len(pol), "poluglasovi": pol}),
        encoding="utf-8")
    if niti2 is not None:
        (m / "mjerenje_niti2.json").write_text(json.dumps({"s_po_minuti": niti2, "niti": 2}), encoding="utf-8")
    if skidanje:
        (m / "skidanje.json").write_text(json.dumps({"sekundi": 40.0, "mb": 815}), encoding="utf-8")
    return m


def test_sazetak_slazu_se(tmp_path, capsys):
    a = _mapa(tmp_path, "Linux", [[1.0, 1.4], [70.2, 70.9]])
    b = _mapa(tmp_path, "Windows", [[1.02, 1.38], [70.3, 70.8]], sustav="win32", skidanje=False)
    md, greske = pp.sazetak([pp.ucitaj(a), pp.ucitaj(b)])
    assert greske == []
    assert "| Linux (linux) | ? | ? | 4 / 4 | 40 s (20 MB/s) | 2,1 s | 15,0 s | ? s | 1,9 GB | 2 u 3,0 min |" in md
    assert "| Windows (win32) | ? | ? | 4 / 4 | ? |" in md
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


def test_sazetak_po_procesoru(tmp_path):
    """M17.2d2f: više poslova istog sustava (mape mjerenje-Linux-1 …), tablica po procesoru, 2 niti, najmanji F1."""
    pol = [[1.0, 1.4], [70.2, 70.9]]
    a = _mapa(tmp_path, "mjerenje-Linux-1", pol, s_po_minuti=30.0, procesor="AMD EPYC 7763", vnni=False, niti2=40.0)
    b = _mapa(tmp_path, "mjerenje-Linux-2", pol, s_po_minuti=12.0, procesor="AMD EPYC 9V74", vnni=True, niti2=16.0)
    c = _mapa(tmp_path, "mjerenje-Windows-1", pol, sustav="win32", s_po_minuti=28.0, procesor="AMD EPYC 7763",
              vnni=None, niti2=None)
    d = _mapa(tmp_path, "mjerenje-Linux-3", pol, s_po_minuti=32.0, procesor="AMD EPYC 7763", vnni=False, niti2=44.0)
    M = [pp.ucitaj(x) for x in (a, b, c, d)]
    assert M[0]["ime"] == "Linux-1" and M[0]["niti2"]["s_po_minuti"] == 40.0 and M[2]["niti2"] == {}
    md, greske = pp.sazetak(M)
    assert greske == []
    assert "| Linux-1 (linux) | AMD EPYC 7763 | ne | 4 / 4 |" in md and "| 30,0 s | 40,0 s |" in md
    assert "| Windows-1 (win32) | AMD EPYC 7763 | ? |" in md
    g = pp.po_procesoru(M)
    assert g[0][:4] == ("AMD EPYC 9V74", True, ["linux"], 1) and g[0][4] == 12.0
    lin = [r for r in g if r[1] is False][0]
    assert lin[3] == 2 and lin[4] == pytest.approx(31.0) and lin[5] == pytest.approx(42.0)
    assert "| AMD EPYC 7763 | ne | linux | 2 | 31,0 s | 42,0 s |" in md
    assert "Slaganje poslova (6 parova): najmanji F1 1,000" in md
