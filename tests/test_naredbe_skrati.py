"""M16.2b: „skrati na N sekundi" Markovim riječima s pravim Claudeom na pravom govoru. Skup `naredbe_skrati.json`
(24 naredbe na 8 reelova iz paketa #170 i #175: samo trajanje, „za 15 s", „… ali ostavi X", „… a Y izbaci",
početak / kraj, „već je kraće"), četiri zasebna agenta sa skillom 0.99.21 u tests/fixtures/naredbe/agent_m16e_*.json.gz.
Uz to popravci alata koje su agenti našli (0.99.22): rečenica preko „1940." + stanke ostaje cijela, `--nebitno` i
ocjena 1 nisu punilo, riječ nulte duljine na granici odsječaka nije dvaput u `uredi.timeline`.
Bez interneta i bez whispera (plan.py, uredi.py i render.build_cuts su pravi)."""
import json
import os
import shutil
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

FIX = TESTS / "fixtures" / "naredbe"
PAKETI = [FIX / "paket_pokusaji170.json.gz", FIX / "paket_pokusaji175.json.gz"]
NAREDBE = FIX / "naredbe_skrati.json"
AGENTI = ["opus1", "opus2", "sonnet1", "sonnet2"]
ENV = dict(os.environ, PYTHONUTF8="1")


@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(",".join(str(p) for p in PAKETI), tmp_path_factory.mktemp("rad_m16e"))


@pytest.fixture(scope="module")
def nar():
    return mn._naredbe_dat(NAREDBE)


@pytest.fixture(scope="module")
def savrseni(radovi, nar, tmp_path_factory):
    sp = mn.savrseni_citatelj(radovi, nar, tmp_path_factory.mktemp("sav_m16e"))
    return mn.ocijeni_agenta(radovi, nar, sp)


@pytest.fixture(scope="module")
def alat(radovi, nar, tmp_path_factory):
    sp = mn.savrseni_citatelj(radovi, nar, tmp_path_factory.mktemp("alat_m16e"), samo_alat=True)
    return mn.ocijeni_agenta(radovi, nar, sp)


def _projekt(radovi, reel, mapa):
    cilj = Path(mapa) / reel.replace(":", "_")
    shutil.copytree(radovi[reel] / "projekt", cilj, ignore=shutil.ignore_patterns("povijest*"))
    return cilj


def _uredi(proj, *argv):
    p = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), *argv], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=ENV)
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


def test_skup_naredbi(nar, radovi):
    """24 naredbe, 8 reelova (bez duplikata `isto_reel1`), sve vrste; `vazno`/`nebitno` su misli reference; ono što
    mora ostati stane u N."""
    assert len(nar) == 24 and len({n["id"] for n in nar}) == 24
    assert len({n["reel"] for n in nar}) == 8 and all("reel_reel" in n["reel"] for n in nar)
    assert {"samo", "za", "ostavi", "glavno", "nebitno", "pocetak", "kraj", "bez_promjene"} <= {n["vrsta"] for n in nar}
    for n in nar:
        assert n["naredba"] == "skrati" and ("n" in n) != ("za" in n)
        ref = json.loads((radovi[n["reel"]] / "referenca.json").read_text(encoding="utf-8"))
        misli = {r["misao"] for r in ref["recenice"]}
        assert set(n.get("vazno") or ()) <= misli and set(n.get("nebitno") or ()) <= misli
        if n.get("vazno"):
            dug = sum(u["e"] - u["s"] for u in ref["uzimanja"] if u["misao"] in n["vazno"] and u["uloga"] == "zadrzi")
            assert dug < n["n"] * 0.8


def test_savrseni_citatelj_24_od_24(savrseni):
    """Čitatelj koji zna cilj (`skrati N --obavezno … --nebitno …`, bez ocjena) pogodi sve: skup i alat su ispravni.
    Na 0.99.21 bilo je 16 / 24 — 8 rečenica prerezano („1940. | sklopili", „1963. | zaustavljene", „učinjen | je")."""
    assert [r["id"] for r in savrseni if not r["pogodjeno"]] == []


def bez_visecih(rez):
    """M16.2e: ocjena bez novog uvjeta „viseći nastavak" (kako je mjereno do 0.99.22)."""
    out = []
    for r in rez:
        r = dict(r, razlozi=[x for x in r["razlozi"] if x != "viseci_nastavak"])
        r["pogodjeno"] = not r["razlozi"]
        out.append(r)
    return out


def test_alat_sam_bez_claudea(alat):
    """Samo `skrati N` (bez ocjena i citata): nijedna rečenica prerezana, uvijek ≤ N i ne prekratko; promašuje samo
    ono što traži razumijevanje (Markovo „ostavi X" / „izbaci Y", i od M16.2e rečenicu koja bez prethodne nema
    smisla — „Nalazi se na otoku…"). 0.99.21: 8 / 24, 0.99.22: 17 / 24 (bez uvjeta viseći)."""
    for r in alat:
        assert not {"prekinuta_recenica", "predugo", "prekratko", "vracen_pokusaj", "promijenjeno"} & set(r["razlozi"]), r
    stari = bez_visecih(alat)
    assert sum(r["pogodjeno"] for r in stari) >= 17
    assert all(r["pogodjeno"] for r in stari if r["vrsta"] in ("samo", "za", "bez_promjene"))


@pytest.mark.parametrize("agent", AGENTI)
def test_spremljeni_agenti(radovi, nar, agent):
    """Zasebni Claude (Opus 5.5 × 2, Sonnet 5.5 × 2, skill 0.99.21): ≥ 22 / 24 (cilj 90 %), i nijedan ne ostavi Markovo
    „ostavi" van, „izbaci" u videu, video dulji od N ili vrati pokušaj. Dva agenta prerezala su „1940. | sklopili"
    (alat to tada nije znao) — popravljeno u 0.99.22."""
    sp = mn.ucitaj_spremljeno(FIX / f"agent_m16e_{agent}.json.gz")
    assert sp.get("prije") and len(sp["mape"]) == 24
    rez = bez_visecih(mn.ocijeni_agenta(radovi, nar, sp))  # M16.2e: sonnet2 ostavio 2 viseća nastavka (20 / 24)
    assert sum(r["pogodjeno"] for r in rez) >= 22
    for r in rez:
        assert not {"vazno_van", "nebitno_ostalo", "predugo", "vracen_pokusaj", "promijenjeno"} & set(r["razlozi"]), r


def test_ocjena_hvata_prerezanu_rečenicu_i_punilo(radovi, nar, tmp_path):
    """Ocjena nije slijepa: `makni` pola rečenice → prekinuta_recenica; `vazno` van → vazno_van; nepromijenjen video
    → predugo; nebitno ostavljeno → nebitno_ostalo."""
    n = next(x for x in nar if x["id"] == "s01")  # skrati na 60, reel 170:1 (m4 „… koji su 1940. sklopili mir …")
    proj = _projekt(radovi, n["reel"], tmp_path)
    ref = json.loads((radovi[n["reel"]] / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    prije = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    o = mn.ocijeni_skrati(ref, n, words, prije, prije, pj)
    assert "predugo" in o["razlozi"]
    i = next(k for k, w in enumerate(words) if w["w"].startswith("sklopili"))
    _uredi(proj, "makni", "--rijeci", f"{i}-{i + 12}")
    o = mn.ocijeni_skrati(ref, n, words, prije, json.loads((proj / "edit.json").read_text(encoding="utf-8")), pj)
    assert "prekinuta_recenica" in o["razlozi"] and any("1940." in x for x in o["prekinuto"])
    o = mn.ocijeni_skrati(ref, dict(n, vazno=[4], nebitno=[1]), words, prije,
                          json.loads((proj / "edit.json").read_text(encoding="utf-8")), pj)
    assert {"vazno_van", "nebitno_ostalo"} <= set(o["razlozi"])


def test_godina_s_tockom_i_stankom_jedna_misao(radovi, tmp_path):
    """Whisper: „… koji su 1940." ⏸ „sklopili mir s Nijemcima …" — `skrati --proba` to sad pokaže kao jednu misao
    (prije dvije, pa je ostajala samo pola rečenice)."""
    import skrati as sk
    import uredi
    proj = _projekt(radovi, "pokusaji170:reel_reel1", tmp_path)
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    tl, _ = uredi.timeline(words, edit, pj)
    misli, _ = sk.build_thoughts(words, sorted(w["i"] for w in tl), 0.17)
    u_videu = {w["i"] for w in tl}
    i = next(k for k, w in enumerate(words) if w["w"] == "1940." and k in u_videu)
    assert words[i + 1]["s"] - words[i]["e"] > 0.8  # stanka koja je prije dijelila misao
    m = next(m for m in misli if i in m.idx)
    assert i + 1 in m.idx


def test_timeline_rijec_nulte_duljine_jednom(radovi, tmp_path):
    """Reel 170:2: whisper „… što je učinjen je još uočljivije" — „je učinjen" 141,03–141,03 s na granici odsječaka
    26 i 27. `uredi.timeline` je tu riječ vraćao dvaput (oba odsječka), pa je skrati vidio misao „je učinjen" i rezao
    usred rečenice o Hong Kongu."""
    import uredi
    proj = _projekt(radovi, "pokusaji170:reel_reel2", tmp_path)
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    tl, _ = uredi.timeline(words, edit, pj)
    ids = [w["i"] for w in tl]
    assert len(ids) == len(set(ids))
    nulte = [k for k in ids if words[k]["e"] - words[k]["s"] < 1e-6]
    assert nulte  # baš ovaj slučaj je u reelu
    out = _uredi(proj, "skrati", "60", "--proba")
    assert "je učinjen\n" not in out and "  je učinjen" not in out


def test_nebitno_i_ocjena_1_nisu_punilo():
    """Agenti: „--nebitno ide prvo van" (SKILL.md) nije vrijedilo — naprtnjača je višak vremena punila baš kratkim
    nebitnim mislima. Sad nebitno nikad ne ostaje, ocjena 1 tek kad sve ostale stanu; ocjena 1 na početku lanca
    važnije misli i dalje se bira normalno."""
    import skrati as sk

    def mk(texts, gap=0.3):
        words, t = [], 0.0
        for txt in texts:
            for tok in txt.split():
                words.append({"w": tok, "s": t, "e": t + 0.4})
                t += 0.45
            t += gap
        return words

    words = mk(["Prva duga misao ima puno riječi u sebi.", "Druga duga misao ima isto puno riječi.",
                "Kratko nebitno.", "Treća duga misao koja je jako važna ovdje."], gap=1.0)
    misli, lanci = sk.build_thoughts(words, list(range(len(words))), 0.0)
    assert len(misli) == 4
    budget = misli[0].trajanje + misli[3].trajanje + misli[2].trajanje + 0.1
    sk.score(misli, words, ocjene={1: 3, 2: 3, 3: 5, 4: 4})
    assert 2 in sk.choose(misli, lanci, budget)          # visoka ocjena: kratka misao puni višak
    sk.score(misli, words, ocjene={1: 3, 2: 3, 3: 5, 4: 4}, nebitno={3})
    assert 2 not in sk.choose(misli, lanci, budget)      # Marko: „ono izbaci" — nikad punilo
    sk.score(misli, words, ocjene={1: 3, 2: 3, 3: 1, 4: 4})
    assert 2 not in sk.choose(misli, lanci, budget)      # ocjena 1: van dok druge ne stanu
    assert sk.choose(misli, lanci, 100.0) == {0, 1, 2, 3}  # sve stane → i ocjena 1 ostaje (dopuna)


@pytest.mark.parametrize("agent", ["opus3", "sonnet3"])
def test_agenti_na_popravljenom_alatu(radovi, nar, agent):
    """Isti zadatak, skill 0.99.22 (Opus 5.5, Sonnet 5.5): 24 / 24 i to SAMO naredbom `skrati` (ocjene + --obavezno /
    --nebitno) — na 0.99.21 agenti su trebali 8–25 ručnih `makni` da zaobiđu prerezane rečenice i punilo."""
    sp = mn.ucitaj_spremljeno(FIX / f"agent_m16f_{agent}.json.gz")
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    # M16.2e: strože (viseći nastavak) sonnet3 22 / 24 — „Neki se bave … njegovih radova" (s18), „Špilju koja …" (s23)
    viseci = {"opus3": [], "sonnet3": ["s18", "s23"]}[agent]
    assert [r["id"] for r in rez if not r["pogodjeno"]] == viseci
    assert all(r["razlozi"] == ["viseci_nastavak"] for r in rez if not r["pogodjeno"])
    rucno = [x for e in sp["mape"].values() for x in e.get("izrezi") or [] if not str(x.get("naredba")).startswith("skrati")]
    assert rucno == []
