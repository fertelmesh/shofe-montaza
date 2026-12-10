"""M16.1b1: naredbe Markovim riječima na duljoj snimci (VoxPopuli hr, 25 govora, 26,4 min, Parakeet).

Isti postupak kao M16.1a (tests/test_naredbe_agent.py), ali projekt je paket iz isjecci.yml
(tests/fixtures/isjecci/paket_g1.json.gz) — referenca su govori i rečenice bez vremena, pa se rečenice poravnaju na
transkript. Agenti (Opus / Sonnet, shofe 0.99.15) spremljeni su u tests/fixtures/naredbe/agent_m16v_*.json.gz.
"""
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / "shofe-montaza" / "scripts"))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402

FIX = TESTS / "fixtures" / "naredbe"
PAKET = TESTS / "fixtures" / "isjecci" / "paket_g1.json.gz"
NAREDBE = FIX / "naredbe_vox.json"


@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(PAKET, tmp_path_factory.mktemp("rad_vox"))


def test_paket_govora_prepoznat():
    assert mn.je_paket_govora(PAKET)
    assert not mn.je_paket_govora(FIX / "paket_pokusaji170.json.gz")


def test_referenca_poravnata(radovi):
    ref = json.loads((radovi["g1"] / "referenca.json").read_text(encoding="utf-8"))
    assert len(ref["recenice"]) == 139 and len(ref["izvorne_recenice"]) == 139
    uz = ref["uzimanja"]
    assert {u["misao"] for u in uz} == set(range(139)), "svaka rečenica ima vrijeme u transkriptu"
    assert all(a["e"] <= b["s"] + 1e-6 for a, b in zip(uz, uz[1:])), "rečenice se ne preklapaju"
    # „Gospodine predsjedniče, nogomet je dijete industrijske revolucije…" je na ~15:17
    assert 900 < uz[72]["s"] < 925 and ref["recenice"][72]["govor"] == 14
    words = json.loads((radovi["g1"] / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    edit = json.loads((radovi["g1"] / "projekt" / "edit.json").read_text(encoding="utf-8"))
    prije = mp.zadrzani_rasponi(words, edit, ref["trajanje"])
    nisko = [u["misao"] for u in uz if mn._udio(u, prije) < 0.6]
    assert not nisko, f"plan.py je izrezao veći dio rečenica {nisko}"


def test_naredbe_vox_ispravne():
    nar = mn._naredbe_dat(NAREDBE)
    assert len(nar) == 35 and len({n["id"] for n in nar}) == 35
    assert {n["vrsta"] for n in nar} == {"tema", "parafraza", "dio", "govor", "mjesto", "zadrzi", "dvije"}
    for n in nar:
        assert n["reel"] == "g1" and n["naredba"] in ("makni", "zadrzi") and n["misli"] and n["tekst"]
        assert all(0 <= m < 139 for m in n["misli"] + n.get("slobodno", []))
        assert not set(n["misli"]) & set(n.get("slobodno", [])), n["id"]
        if n.get("slobodno"):
            assert n.get("dvosmisleno"), f"{n['id']}: slobodno bez obrazloženja"


def test_skupine():
    assert mn._skupine([9, 3, 4, 5, 10]) == [[3, 4, 5], [9, 10]]


def test_savrseni_citatelj(radovi, tmp_path):
    """Čitatelj koji zna cilj pogodi sve: skup naredbi i alat su ispravni (cijeli skup lokalno 35 / 35)."""
    nar = [n for n in mn._naredbe_dat(NAREDBE) if n["id"] in ("v01", "v13", "v18", "v23", "v27", "v31")]
    sp = mn.savrseni_citatelj(radovi, nar, tmp_path / "sav")
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    assert all(r["pogodjeno"] for r in rez), mn.tablica_agenata({"savrseni": rez})


def test_spremi_mape_v(tmp_path):
    for ime in ("v01", "n02", "skill"):
        (tmp_path / ime).mkdir()
        (tmp_path / ime / "edit.json").write_text("{}", encoding="utf-8")
    assert sorted(mn.spremi_agenta(tmp_path, tmp_path / "s.json.gz")["mape"]) == ["n02", "v01"]


def test_slobodno_se_ne_broji(radovi):
    """v10: agent je maknuo i nastavak „Pritom, naravno, …" (38) — s `slobodno` pogodak, strogo promašaj."""
    nar = [n for n in mn._naredbe_dat(NAREDBE) if n["id"] == "v10"]
    sp = mn.ucitaj_spremljeno(FIX / "agent_m16v_opus1.json.gz")
    assert mn.ocijeni_agenta(radovi, nar, sp)[0]["pogodjeno"]
    strogo = mn.ocijeni_agenta(radovi, nar, sp, strogo=True)[0]
    assert not strogo["pogodjeno"] and strogo["razlozi"] == ["susjed_okrnjen"]


@pytest.mark.parametrize("ime,barem,strogo", [("opus1", 35, 31), ("opus2", 33, 29), ("sonnet1", 34, 29),
                                               ("sonnet2", 33, 29)])
def test_spremljeni_agenti_vox(radovi, ime, barem, strogo):
    """Ponovljiva ocjena (zvuk po render.build_cuts). Cilj SPEC modula 3: ≥ 9 / 10."""
    nar = mn._naredbe_dat(NAREDBE)
    sp = mn.ucitaj_spremljeno(FIX / f"agent_m16v_{ime}.json.gz")
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    ok = sum(r["pogodjeno"] for r in rez)
    assert ok >= barem and ok / len(rez) >= mn.CILJ, mn.tablica_agenata({ime: rez})
    assert sum(r["pogodjeno"] for r in mn.ocijeni_agenta(radovi, nar, sp, strogo=True)) >= strogo
