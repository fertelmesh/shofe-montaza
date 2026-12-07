"""M11.1a: mjerenje pogrešaka u titlu prije i nakon Claudeova ispravka (tests/mjerenje_ispravka.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_ispravka as mi  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ispravak"


def _reel():
    return {"minuta": 0.5, "referenca": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu sv. Petra.",
            "odsjecci": [{"id": 5, "od": 0, "do": 4, "tekst": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti s provodu na trgu"},
                         {"id": 6, "od": 4, "do": 5, "tekst": "Svetog Petra."}],
            "transcript_txt": "   #5 …\n   #6 …\n"}


def test_ocjena_prije_i_poslije():
    r = _reel()
    prije = mi.ocijeni_reel(r)
    assert prije["pogresaka"] == 3  # „s provodu" (2 → 1) + „svetog" ≠ „sv"
    assert prije["vrste"]["spojeno_rastavljeno"] == 2
    poslije = mi.ocijeni_reel(r, {"5": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu"})
    assert poslije["pogresaka"] == 1
    pr = mi.promjene(r, {5: "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu"})
    assert [p["pogresaka"] for p in pr] == [-2]


def test_pokvareno_se_vidi():
    r = _reel()
    pr = mi.promjene(r, {"5": "Broj prisutnih bio je tolik da su svi mogli pristupiti s provodu na trgu"})
    assert pr[0]["pogresaka"] > 0
    assert "pokvareno" in mi.tablica(mi.ocijeni({"r": r}, {"x": {"r": {"5": pr[0]["u"]}}}), ["x"])


def test_oblik_koji_wer_ne_vidi():
    o = mi.oblik("otprilike 10 .000 godina. pismo SAD -a i dalje")
    assert o["razmak u broju"] == 1 and o["razmak pred nastavkom"] == 1 and o["malo slovo iza točke"] == 1
    assert mi.oblik("10.000 godina. Pismo SAD-a, 24,5 inča")["razmak u broju"] == 0


def test_zadatak_ima_korak7_bez_reference():
    skup = {"r": _reel()}
    z = mi.zadatak(skup)
    assert "Fix misheard words" in z and "#5" in z
    assert "pristupiti sprovodu" not in z  # referenca ne smije u zadatak


def test_pripremi_iz_rada(tmp_path):
    rad = tmp_path / "reel_x"
    (rad / "projekt").mkdir(parents=True)
    (rad / "referenca.json").write_text(json.dumps({"recenice": [{"s": 0, "e": 30, "t": "Dobar dan."}]}), encoding="utf-8")
    (rad / "projekt" / "edit.json").write_text(json.dumps({"odsjecci": [
        {"id": 2, "od": 3, "do": 4, "tekst": "dan."}, {"id": 1, "od": 0, "do": 1, "tekst": "Dobar", "zadrzi": True},
        {"id": 0, "od": 0, "do": 0.5, "tekst": "Do", "zadrzi": False}]}), encoding="utf-8")
    (rad / "projekt" / "transcript.txt").write_text(" X #0 Do\n   #1 Dobar\n   #2 dan.\n", encoding="utf-8")
    s = mi.pripremi([rad])
    assert [o["id"] for o in s["reel_x"]["odsjecci"]] == [1, 2]
    assert s["reel_x"]["minuta"] == 0.5
    assert mi.ocijeni_reel(s["reel_x"])["pogresaka"] == 0


@pytest.mark.parametrize("naziv", ["opus", "opus2", "sonnet"])
def test_spremljeni_ispravci_smanje_pogreske(naziv):
    """Rezultat M11.1a ostaje ponovljiv: Claudeov ispravak bitno smanji pogreške i rijetko pokvari."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    isp = json.loads((FIX / f"ispravci_{naziv}.json").read_text(encoding="utf-8"))
    rez = mi.ocijeni(skup, {naziv: isp})
    prije = sum(o["prije"]["pogresaka"] for o in rez.values())
    poslije = sum(o[naziv]["pogresaka"] for o in rez.values())
    assert prije == 174
    assert poslije < prije * 0.6
    pokvareno = sum(p["pogresaka"] for o in rez.values() for p in o[naziv]["promjene"] if p["pogresaka"] > 0)
    assert pokvareno <= 5


def test_cli(tmp_path, capsys):
    skup = FIX / "skup_pokusaji143.json"
    mi.main(["zadatak", str(skup), "--izlaz", str(tmp_path / "z.md")])
    assert "## reel_reel2" in (tmp_path / "z.md").read_text(encoding="utf-8")
    mi.main(["ocijeni", str(skup), "--ispravci", f"opus={FIX / 'ispravci_opus.json'}", "--json", str(tmp_path / "o.json")])
    out = capsys.readouterr().out
    assert "pogrešaka opus" in out and "Vrste pogrešaka" in out
    assert json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))["reel_reel4"]["opus"]["pogresaka"] == 5
