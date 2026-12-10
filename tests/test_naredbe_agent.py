"""M16.1a: naredbe po sadržaju Markovim riječima s pravim Claudeom (tests/mjerenje_naredbi.py agent/spremi/ocijeni)
i riječ na rubu reza zaokruženog na okvir (render.rijec_out) — bez interneta i bez whispera.

Paket transkripata (`pokusaji.yml`, PR #170, whisper turbo na FLEURS hr) i ono što su zasebni agenti (Opus, Sonnet)
napravili pravim uredi.py spremljeni su u tests/fixtures/naredbe/; ovdje se samo ponovo ocjenjuju (plan.py i
render.build_cuts su pravi)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402
import render  # noqa: E402

FIX = TESTS / "fixtures" / "naredbe"
PAKET = FIX / "paket_pokusaji170.json.gz"
NAREDBE = FIX / "naredbe_marko.json"


# --- riječ na rubu reza ---------------------------------------------------------------------------------------

CUTS = [{"a": 6.5667, "b": 12.6667, "o": 0.0}, {"a": 18.8333, "b": 25.1, "o": 6.1}]


def test_rijec_tik_prije_reza_je_u_videu():
    # whisper: „Broj" 18,830–20,130 s; rez zaokružen na okvir počinje 18,833 s → riječ se čuje
    assert render.to_out(18.83, CUTS) is None
    s, e = render.rijec_out(18.83, 20.13, CUTS)
    assert s == pytest.approx(6.1) and e == pytest.approx(6.1 + 20.13 - 18.8333)


def test_rijec_tik_iza_kraja_reza_je_u_videu():
    s, e = render.rijec_out(12.0, 12.68, CUTS)
    assert s == pytest.approx(5.4333) and e == pytest.approx(6.1)


def test_rijec_izvan_reza_ostaje_vani():
    assert render.rijec_out(13.0, 14.0, CUTS) == (None, None)           # u rupi između rezova
    assert render.rijec_out(18.70, 19.0, CUTS) == (None, None)          # počinje 0,13 s prije reza: izrezan početak
    assert render.rijec_out(12.6, 12.75, CUTS) == (None, None)          # završava 0,08 s iza kraja reza
    assert render.rijec_out(7.0, 8.0, CUTS) == (pytest.approx(0.4333), pytest.approx(1.4333))


# --- pravi uredi.py na paketu -------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(PAKET, tmp_path_factory.mktemp("rad_m16"))


def _rijec(words, w, s):
    return next(i for i, x in enumerate(words) if x["w"] == w and abs(x["s"] - s) < 0.01)


def test_zalutala_rijec_na_rubu_reza(radovi, tmp_path):
    """M16.1a (agent Opus): „Broj" počinje 3 ms prije reza → uredi.py ga nije vidio, `makni` ga je ostavio u videu
    (1,3 s), a titl ga nije imao."""
    import shutil
    proj = tmp_path / "projekt"
    shutil.copytree(radovi["reel_reel2"] / "projekt", proj)
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    i = _rijec(words, "Broj", 18.83)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    import uredi
    assert i in {w["i"] for w in uredi.timeline(words, edit, pj)[0]}
    st = render.resolve_style(edit)
    cuts, kept, _ = render.build_cuts(words, edit, st, pj["fps"], pj["duration"])
    assert "Broj" in [w["t"] for w in render.out_words(words, kept, cuts, set())]
    env = dict(os.environ, PYTHONUTF8="1")
    p = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), "makni", "--od", "Broj prisutnih bio je",
                        "--cijele-recenice"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert p.returncode == 0, p.stdout + p.stderr
    novi = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    rasponi = mp.zadrzani_rasponi(words, novi, pj["duration"])
    assert mp._preklop(words[i]["s"], words[i]["e"], rasponi) < 0.05


def test_naredbe_marko_ispravne():
    nar = mn._naredbe_dat(NAREDBE)
    assert len(nar) == 35 and len({n["id"] for n in nar}) == 35
    assert {n["vrsta"] for n in nar} == {"tema", "parafraza", "zadrzi", "mjesto", "dio", "dvije"}
    for n in nar:
        assert n["naredba"] in ("makni", "zadrzi") and n["misli"] and n["tekst"]


def test_pripremi_agenta_bez_reference(tmp_path):
    mapa = mn.pripremi_agenta(PAKET, NAREDBE, tmp_path / "agent", rad=tmp_path / "kljuc")
    assert (mapa / "skill" / "SKILL.md").exists() and (mapa / "ZADATAK.md").exists()
    zad = (mapa / "ZADATAK.md").read_text(encoding="utf-8")
    assert "makni dio o Gibsonu" in zad and "n35" in zad
    assert not list(mapa.rglob("referenca.json")), "agent ne smije vidjeti referencu"
    assert sorted(p.name for p in (mapa / "n01").iterdir()) == ["edit.json", "project.json", "transcript.json",
                                                                "transcript.txt"]
    d = mn.spremi_agenta(mapa, tmp_path / "s.json.gz")
    assert len(d["mape"]) == 35


def test_nepromijenjeno_nije_pogodak(radovi, tmp_path):
    nar = mn._naredbe_dat(NAREDBE)[:3]
    sp = {"mape": {n["id"]: json.loads((radovi[n["reel"]] / "projekt" / "edit.json").read_text(encoding="utf-8"))
                   for n in nar}}
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    assert [r["razlozi"] for r in rez] == [["nepromijenjeno"]] * 3


@pytest.mark.parametrize("ime,barem", [("m16a_opus1", 34), ("m16a_opus2", 33), ("m16a_sonnet1", 33),
                                        ("m16a_sonnet2", 32), ("m16b_opus3", 34), ("m16b_opus4", 34),
                                        ("m16b_sonnet3", 34), ("m16b_sonnet4", 35)])
def test_spremljeni_agenti(radovi, ime, barem):
    """Ponovljiva ocjena spremljenih agenata (zvuk po render.build_cuts): cilj SPEC modula 3 je ≥ 9 / 10."""
    rez = mn.ocijeni_agenta(radovi, mn._naredbe_dat(NAREDBE), mn.ucitaj_spremljeno(FIX / f"agent_{ime}.json.gz"))
    ok = sum(r["pogodjeno"] for r in rez)
    assert ok >= barem, mn.tablica_agenata({ime: rez})
    assert ok / len(rez) >= mn.CILJ
    assert not any("susjed_okrnjen" in (r.get("razlozi") or []) for r in rez)
