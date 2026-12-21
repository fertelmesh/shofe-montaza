"""M26.2a (0.99.86): poglavlja iza „First edit” su u shofe-montaza/upute/, a SKILL.md na početku kaže koju datoteku
pročitati. Ništa se pri podjeli nije izgubilo, svaka poveznica vodi na datoteku koja postoji, i install.ps1 staru
mapu uputa zamijeni cijelu."""
import json
import re

import pytest

import upute_skilla as u

SKILLDIR = u.SKILL.parent
DAT = {p.stem: p for p in u.poglavlja()[1:]}
CITANJE = 25_000      # tokena: najviše što Claude Codeov Read vrati odjednom; upute imaju ~2,5 znaka po tokenu


def test_tablica_vodi_na_svaku_datoteku():
    t = u.tablica()
    assert set(t) == set(DAT) and len(t) == 13
    assert all(len(opis) > 20 for opis in t.values())


def test_pocetak_i_tablica_prezive_sazimanje():
    """Claude Code nakon sažimanja vrati prvih 5000 tokena skilla; hrvatski i naredbe ~2,4 znaka po tokenu."""
    p = u.pocetak()
    assert len(p) < 5000 * 2.4 * 0.75                           # ostaje mjesta i za prvi korak
    assert "again if the conversation was summarized since" in p and "upute/davinci.md" in p


def test_svaka_datoteka_stane_u_jedno_citanje():
    for p in DAT.values():
        assert len(p.read_text(encoding="utf-8")) / 2 < CITANJE, p.name


def test_sadrzaj_na_vrhu():
    for p in DAT.values():
        t = p.read_text(encoding="utf-8")
        glava, tijelo = t.split("\n## ", 1)
        assert glava.startswith("# ") and "First edit" in glava, p.name
        popis = next(r for r in glava.splitlines() if r.startswith("In this file: "))[len("In this file: "):].split(" · ")
        naslovi = re.findall(r"^###? (.+)$", "## " + tijelo, re.M)
        assert len(popis) == len(naslovi), p.name
        assert all(n.startswith(s) for s, n in zip(popis, naslovi)), p.name


def test_poveznice_postoje():
    for p in u.poglavlja():
        t = p.read_text(encoding="utf-8")
        for ime, naslov in re.findall(r'`upute/(\w+)\.md`(?:, "([^"]+)")?', t):
            assert ime in DAT, (p.name, ime)
            if naslov and "→" not in naslov:                       # „izmjene”: naslov stupca tablice
                assert re.search(r"^###? .*" + re.escape(naslov) + r"|\*\*" + re.escape(naslov),
                                 DAT[ime].read_text(encoding="utf-8"), re.M), (p.name, ime, naslov)
        # `(see "Effects")` bez datoteke vrijedi samo unutar iste datoteke
        for naslov in re.findall(r'see "([A-Z][^"]+)"', t):
            if naslov != "First edit":
                assert re.search(re.escape(naslov), t.replace(f'see "{naslov}"', "")), (p.name, naslov)


def test_nijedno_poglavlje_dvaput_ni_izgubljeno():
    naslovi = re.findall(r"^## (.+)$", u.sve(), re.M)
    assert len(naslovi) == len(set(naslovi))
    # svako poglavlje iz 0.99.85 (popis naslova prije podjele) i dalje postoji
    prije = json.loads((u.F / "poglavlja_0_99_85.json").read_text(encoding="utf-8"))
    assert set(prije) <= set(naslovi)
    # svaka skripta koju Claude smije pokrenuti i dalje je negdje opisana
    assert set(re.findall(r"scripts/(\w+\.py)", u.sve())) <= {p.name for p in (SKILLDIR / "scripts").glob("*.py")}


def test_install_zamijeni_cijelu_mapu_uputa():
    ps = (SKILLDIR / "install.ps1").read_text(encoding="utf-8-sig")
    brisanje = ps.index("Remove-Item $stare -Recurse")
    assert '$stare = Join-Path $dst "upute"' in ps
    assert ps.index("Skill je vec u $dst") < brisanje < ps.index("Copy-Item -Destination $dst -Recurse")


@pytest.mark.parametrize("ime,pogodeno", [("haiku_1", 46), ("opus_1", 48), ("haiku_2", 47)])
def test_claude_nade_datoteku(ime, pogodeno):
    """Agent vidi samo početak SKILL.md (kao nakon sažimanja) i 48 zahtjeva; očekivano je zapisano prije odgovora."""
    odg = json.loads((u.F / "odgovori.json").read_text(encoding="utf-8"))
    r = u.ocijeni(odg[ime])
    assert r["n"] == 48 and r["pogodeno"] == pogodeno


def test_zadatak_ne_odaje_rjesenje():
    z = u.zadatak()
    assert '"treba"' not in z and "montiraj ovo" in z and "## First edit" not in z
