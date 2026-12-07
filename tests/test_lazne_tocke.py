"""M11.1f: točka usred rečenice („jedu. jedu puno", „traumu. prije nego") i malo slovo iza reza („kora." |
izrezani lažni početak | „nakon učinkovite …") — u titlu bez Claudea.

U 30 paketa transkripata iz `pokusaji.yml` (155 reelova pravog govora, FLEURS hr) svaka točka iza koje whisper
nastavi malim slovom bez stanke (≤ 0,24 s) bila je lažna — osim iza rednog broja („1940. sklopili", „3. stoljeću")
i kratice („itd. osumničenih"). Iza izrezanog ponovljenog početka whisper novi pokušaj zapiše malim slovom jer ga
čuje kao nastavak. Primjeri ovdje su doslovno iz tih paketa.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_ispravka as mi  # noqa: E402
import render  # noqa: E402
import sadrzaj  # noqa: E402
import transcribe as T  # noqa: E402
from common import (bez_tocke, je_kraj_recenice, je_lazna_tocka, makni_lazne_tocke, spoji_tekst,  # noqa: E402
                    veliko_prvo)


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in lista]


@pytest.mark.parametrize("tok,sljedeca", [
    ("jedu.", "jedu"), ("traumu.", "prije"), ("području.", "i"), ("bolnicu.", "no"), ("Fatimske.", "oltar,"),
    ("glazbu.", "produkciju,"), ("pojedinačno.", "što"), ("godina.", "planinama"), ("uvijek.", "je"),
    ("zakopla.", "tako"), ("mtd.", "zatvorenici"), ("je.", "„nešto"),
])
def test_lazna_tocka(tok, sljedeca):
    assert je_lazna_tocka(tok, sljedeca)


@pytest.mark.parametrize("tok,sljedeca", [
    ("1940.", "sklopili"), ("3.", "stoljeću"), ("1100.", "godine"), ("2017.", "kada"), ("23.35.", "sati"),
    ("23h.", "sata"),                                   # broj s oznakom: ostaje
    ("itd.", "osumničenih"), ("npr.", "ovo"), ("tj.", "da"), ("sv.", "ivan"), ("Mj.", "sj."), ("Dr.", "ivić"),
    ("II.", "svjetski"), ("n.e.", "kada"), ("A.", "b."), ("lavovima...", "ali"),   # kratice, inicijal, tri točke
    ("kora.", "Nakon"), ("kora.", "123"), ("zašto?", "pa"), ("stani!", "kaže"), ("riječ", "dalje"),
    ("kraj.", ""), ("kraj.", "—"),
])
def test_nije_lazna_tocka(tok, sljedeca):
    assert not je_lazna_tocka(tok, sljedeca)


def test_zarez_pred_suprotnim_veznikom():
    assert bez_tocke("bolnicu.", "no") == "bolnicu,"
    assert bez_tocke("tako.", "ali") == "tako,"
    assert bez_tocke("pojedinačno.", "što") == "pojedinačno"
    assert bez_tocke("traumu.", "prije") == "traumu"


def test_makni_lazne_tocke_stanka():
    """Iz paketa (reel_reel1): „bolnicu." 0,02 s prije „no" → „bolnicu,"; „umro." pa „Tamo" ostaje.
    Sa stankom ≥ 0,5 s (= sadrzaj.KRAJ_STANKA) točka ostaje i pred malim slovom."""
    w = _w([["Gibson", 38.52, 38.78, 0.6], ["je", 38.78, 39.04, 0.99], ["prevezan", 39.04, 39.46, 0.5],
            ["u", 39.46, 39.54, 0.99], ["bolnicu.", 39.54, 40.14, 1.0], ["no", 40.16, 40.44, 0.98],
            ["ubrzo", 40.44, 40.86, 1.0], ["je", 40.86, 40.96, 0.99], ["umro.", 40.96, 41.26, 0.96],
            ["Tamo", 42.67, 43.25, 0.94], ["su", 43.25, 43.35, 1.0], ["sna.", 43.4, 43.8, 1.0],
            ["je", 44.3, 44.6, 1.0]])
    out, n = makni_lazne_tocke(w)
    assert n == 1
    assert [x["w"] for x in out] == ["Gibson", "je", "prevezan", "u", "bolnicu,", "no", "ubrzo", "je", "umro.",
                                     "Tamo", "su", "sna.", "je"]
    assert [(x["s"], x["e"], x["p"]) for x in out] == [(x["s"], x["e"], x["p"]) for x in w]
    assert w[4]["w"] == "bolnicu."   # ulaz nepromijenjen


def test_kraj_recenice_isti():
    """sadrzaj.kraj_recenice (--cijele-recenice, isječci) daje isto prije i poslije: lažna točka bez stanke
    ni prije nije bila kraj rečenice."""
    w = _w([["mačke", 0.0, 0.3, 1], ["jedu.", 0.3, 0.6, 1], ["jedu", 0.6, 0.9, 1], ["puno.", 0.9, 1.2, 1],
            ["Kraj", 1.3, 1.6, 1], ["u", 1.6, 1.7, 1], ["1940.", 1.7, 2.2, 1], ["sklopili", 2.3, 2.7, 1],
            ["sna.", 2.7, 3.0, 1], ["je", 3.6, 3.8, 1], ["bolnicu.", 3.8, 4.1, 1], ["no", 4.1, 4.3, 1]])
    out, _ = makni_lazne_tocke(w)
    assert [sadrzaj.kraj_recenice(w, i) for i in range(len(w))] == \
        [sadrzaj.kraj_recenice(out, i) for i in range(len(out))]


def test_spoji_tekst_stari_transkript():
    assert spoji_tekst("male mačke jedu. jedu puno 10 .000 godina. planinama u 1940. sklopili".split()) == \
        "male mačke jedu jedu puno 10.000 godina planinama u 1940. sklopili"
    assert spoji_tekst("u bolnicu. no ubrzo je umro.".split()) == "u bolnicu, no ubrzo je umro."


def test_transcribe_zadnji_korak_broji():
    obrada = {}
    w = _w([["ili", 0.0, 0.2, 1], ["traumu.", 0.2, 0.7, 1], ["prije", 0.7, 0.9, 1], ["nego", 0.9, 1.1, 1]])
    out = T.ocisti_bez_trajanja(w, obrada, ispis=lambda *a: None)
    assert [x["w"] for x in out] == ["ili", "traumu", "prije", "nego"]
    assert obrada["lazne_tocke"] == 1
    obrada = {}
    T.ocisti_bez_trajanja(_w([["Kraj.", 0.0, 0.3, 1], ["Novo", 0.4, 0.7, 1]]), obrada, ispis=lambda *a: None)
    assert "lazne_tocke" not in obrada


@pytest.mark.parametrize("tok,da", [("kora.", True), ("zašto?", True), ("kraj!“", True), ("1940.", False),
                                    ("itd.", False), ("tako...", False), ("organizacije,", False), ("riječ", False)])
def test_je_kraj_recenice(tok, da):
    assert je_kraj_recenice(tok) is da


def test_veliko_prvo():
    assert veliko_prvo("nakon") == "Nakon"
    assert veliko_prvo("„tamo") == "„Tamo"
    assert veliko_prvo("čak") == "Čak"
    assert veliko_prvo("22h") == "22h"


# isto_reel1 (#146): „… nazivamo kora." · lažni početak „Nakon učinkovita potrošnja … organizacije," (plan.py ga
# izbaci) · ponovni početak „nakon učinkovita …" — whisper ga je zapisao malim slovom
KORA = [["Vanski", 155.38, 155.86, 0.75], ["sloj", 155.86, 156.1, 0.98], ["mjeseca", 156.1, 156.56, 1.0],
        ["nazivamo", 156.56, 157.1, 1.0], ["kora.", 157.1, 157.46, 0.96], ["Nakon", 159.12, 159.42, 1.0],
        ["učinkovita", 159.42, 160.06, 0.99], ["potrošnja", 160.06, 160.64, 0.9], ["svih", 160.64, 160.84, 1.0],
        ["dostupnih", 160.84, 161.4, 0.99], ["resursa", 161.4, 161.88, 1.0], ["u", 161.88, 162.04, 0.99],
        ["svim", 162.04, 162.18, 1.0], ["funkcionalnim", 162.18, 162.84, 0.99], ["odjelima", 162.84, 163.26, 0.85],
        ["organizacije,", 163.26, 164.14, 1.0], ["nakon", 164.35, 165.53, 0.54], ["učinkovita", 165.53, 166.17, 1.0],
        ["potrošnja", 166.17, 166.75, 1.0], ["svih", 166.75, 166.95, 1.0], ["dostupnih", 166.95, 167.49, 1.0],
        ["resursa", 167.49, 167.99, 1.0], ["u", 167.99, 168.13, 1.0], ["svim", 168.13, 168.31, 1.0],
        ["funkcionalnim", 168.31, 168.95, 1.0], ["odjelima", 168.95, 169.39, 1.0],
        ["organizacije,", 169.39, 170.23, 1.0], ["kreativnosti", 170.57, 171.17, 0.93],
        ["domeštato", 171.17, 171.73, 0.58], ["dođu", 171.73, 172.23, 0.98], ["do", 172.23, 172.33, 1.0],
        ["izražaja.", 172.33, 172.93, 1.0]]


def _plan(tmp_path, words):
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-rjecnika"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONUTF8="1"))
    assert r.returncode == 0, r.stdout + r.stderr
    return proj, json.loads((proj / "edit.json").read_text(encoding="utf-8"))


def _titl(words, edit):
    cuts, kept, _ = render.build_cuts(words, edit, {}, 30, words[-1]["e"] + 1.0)
    return " ".join(w["t"] for w in render.out_words(words, kept, cuts, set()))


def test_veliko_slovo_iza_izrezanog_pocetka(tmp_path):
    words = _w(KORA)
    proj, edit = _plan(tmp_path, words)
    assert [s["zadrzi"] for s in edit["odsjecci"]][:2] == [True, False]   # lažni početak izbačen
    titl = _titl(words, edit)
    assert "nazivamo kora. Nakon učinkovita potrošnja" in titl
    assert titl.count("akon") == 1
    # isto mjeri i mjerenje_ispravka (titl kako ga render složi)
    assert mi._titl(proj, edit) == titl


def test_bez_velikog_slova_kad_nista_nije_izrezano(tmp_path):
    """Isti odsječci, sve zadržano: „organizacije," nije kraj rečenice → „nakon" ostaje malo."""
    words = _w(KORA)
    _, edit = _plan(tmp_path, words)
    for s in edit["odsjecci"]:
        s["zadrzi"] = True
    assert "organizacije, nakon učinkovita" in _titl(words, edit)


def test_bez_velikog_slova_iza_rednog_broja():
    """„1940." | izrezano | „sklopili" — redni broj nije kraj rečenice."""
    words = _w([["koji", 0.0, 0.3, 1], ["su", 0.3, 0.5, 1], ["1940.", 0.5, 1.2, 1], ["hm", 1.6, 1.9, 1],
                ["sklopili", 2.3, 2.8, 1], ["mir.", 2.8, 3.2, 1]])
    edit = {"odsjecci": [{"id": 1, "od": 0.0, "do": 1.2, "tekst": "koji su 1940.", "zadrzi": True},
                         {"id": 2, "od": 1.6, "do": 1.9, "tekst": "hm", "zadrzi": False},
                         {"id": 3, "od": 2.3, "do": 3.2, "tekst": "sklopili mir.", "zadrzi": True}]}
    assert _titl(words, edit) == "koji su 1940. sklopili mir."
    edit["odsjecci"][0]["tekst"] = "koji su tada."
    assert _titl(words, edit) == "koji su tada. Sklopili mir."


def test_ispravljeni_tekst_proporcionalno():
    """Claude je odsječak ispravio u drukčiji broj riječi (raspodjela po slovima) — rubovi i dalje znaju
    izvornu riječ, pa veliko slovo iza reza radi i tada."""
    words = _w([["Kraj", 0.0, 0.3, 1], ["priče.", 0.3, 0.8, 1], ["Ovo", 1.5, 1.8, 1], ["ne", 1.8, 2.0, 1],
                ["drugi", 2.6, 2.9, 1], ["put", 2.9, 3.1, 1], ["kreće", 3.1, 3.5, 1]])
    edit = {"odsjecci": [{"id": 1, "od": 0.0, "do": 0.8, "tekst": "Kraj priče.", "zadrzi": True},
                         {"id": 2, "od": 1.5, "do": 2.0, "tekst": "Ovo ne", "zadrzi": False},
                         {"id": 3, "od": 2.6, "do": 3.5, "tekst": "drugi put sad kreće", "zadrzi": True}]}
    assert _titl(words, edit) == "Kraj priče. Drugi put sad kreće"


def test_mjerenje_ne_broji_redni_broj_ni_kraticu():
    assert mi.oblik("u 1940. sklopili mir itd. osumničenih")["malo slovo iza točke"] == 0
    assert mi.oblik("mačke jedu. jedu puno; kora. nakon")["malo slovo iza točke"] == 2


def test_skup_143_manje_tocaka():
    """Skup #143 (spremljeni tekst odsječaka, stari transkript): plan.py sad piše tekst bez lažnih točaka."""
    skup = json.loads((ROOT / "tests" / "fixtures" / "ispravak" / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    prije = sum(mi.oblik(mi._tekst(r))["malo slovo iza točke"] for r in skup.values())
    for r in skup.values():
        for o in r["odsjecci"]:
            o["tekst"] = spoji_tekst(o["tekst"].split())
    poslije = sum(mi.oblik(mi._tekst(r))["malo slovo iza točke"] for r in skup.values())
    # ostaju granice odsječaka: 4 iza izrezanog početka (veliko slovo daje render) i 2 lažne točke na granici
    # („godina." | „planinama") koje u novom transkriptu makne već transcribe.py (stanka 0,24 s)
    assert prije == 10 and poslije == 6
