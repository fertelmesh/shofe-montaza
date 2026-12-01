"""M7.3b3: testovi u CI-ju idu usporedno (pytest-xdist), spore datoteke prve, trajanje po datoteci u sažetku."""
from pathlib import Path

import conftest
import trajanje_testova as TT

ROOT = Path(__file__).resolve().parent.parent

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="5">
  <testcase classname="tests.test_rezija" name="test_a" time="40.5"/>
  <testcase classname="tests.test_rezija" name="test_b" time="2.0"/>
  <testcase classname="tests.test_audio" name="test_c" time="1.25"/>
  <testcase classname="tests.test_klon.TestKlon" name="test_d" time="10"/>
  <testcase classname="tests.test_audio" name="test_e"><skipped message="x"/></testcase>
</testsuite></testsuites>
"""


def test_po_datoteci_zbraja_i_sortira(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT, encoding="utf-8")
    d = TT.po_datoteci(p)
    assert list(d) == ["test_rezija.py", "test_klon.py", "test_audio.py"]
    assert d["test_rezija.py"] == (42.5, 2)
    assert d["test_audio.py"] == (1.25, 2)        # preskočen test bez vremena se broji, 0 s


def test_tablica_i_main(tmp_path, capsys):
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT, encoding="utf-8")
    t = TT.tablica(TT.po_datoteci(p), top=2, radnika=4)
    assert "ukupno 0.9 min rada (4 radnika usporedno)" in t
    assert "| test_rezija.py | 2 | 42 s | 79 % |" in t
    assert "test_audio" not in t                  # samo top 2
    assert TT.main([str(tmp_path / "nema.xml")]) == 0
    assert "nema" in capsys.readouterr().out


def test_spore_datoteke_prve_stabilno():
    imena = ["test_a.py", "test_a.py", "test_uzorak.py", "test_b.py", "test_rezija.py", "test_uzorak.py"]
    k = conftest.spore_prve(imena)
    poredano = [i for _, i in sorted(zip(k, imena), key=lambda p: p[0])]
    assert poredano == ["test_uzorak.py", "test_uzorak.py", "test_rezija.py", "test_a.py", "test_a.py", "test_b.py"]


def test_popis_spore_postoji():
    for ime in conftest.SPORE_DATOTEKE:            # preimenovana datoteka ne smije tiho ispasti s popisa
        assert (ROOT / "tests" / ime).exists(), ime
    assert len(set(conftest.SPORE_DATOTEKE)) == len(conftest.SPORE_DATOTEKE)


def test_ci_usporedno():
    yml = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "-n auto --dist loadfile --no-loadscope-reorder" in yml
    assert "trajanje_testova.py" in yml
    req = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest-xdist" in req
