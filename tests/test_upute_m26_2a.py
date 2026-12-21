"""M26.2 (0.99.86–0.99.87): SKILL.md je put (koraci prve montaže i tablica „koju datoteku pročitati”), a sve pojedinosti
su u shofe-montaza/upute/. Ništa se pri podjeli nije izgubilo, svaka poveznica vodi na datoteku koja postoji, i install.ps1 staru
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
    assert set(t) == set(DAT) and len(t) == 20
    assert all(len(opis) > 20 for opis in t.values())


def test_cijeli_skill_prezivi_sazimanje():
    """Claude Code nakon sažimanja vrati prvih 5000 tokena skilla; hrvatski i naredbe ~2,4 znaka po tokenu (M26.1).
    Nova naredba ide u svoje poglavlje; ako ovaj test padne, nešto je dodano u SKILL.md umjesto u `upute/`."""
    cijeli = u.SKILL.read_text(encoding="utf-8")
    assert len(cijeli) < 5000 * 2.4 * 0.85
    assert "again if the conversation was summarized since" in u.tijelo() and "upute/davinci.md" in u.tijelo()


def test_skill_je_put_a_ne_pojedinosti():
    """M26.2b: bez varijabli okruženja, brojeva zadataka i povijesti inačica u datoteci koja se učita uvijek."""
    assert not re.findall(r"SHOFE_[A-Z_]+|\bM\d+\.\d|\b0\.\d+\.\d+", u.tijelo())


def test_svaki_prekidac_je_opisan():
    """Svaka opcija i varijabla iz uputa 0.99.86 i dalje je negdje opisana; mjerne su samo u tests/PREKIDACI.md."""
    def z(t):
        return set(re.findall(r"SHOFE_[A-Z_]+|(?<![\w-])--[a-z][\w-]+", t))
    prije = set(json.loads((u.F / "prekidaci_0_99_86.json").read_text(encoding="utf-8")))
    assert len(prije) > 90 and prije <= z(u.sve()) | z(u.prekidaci())
    for samo_mjerenje in ("SHOFE_VAD_PRAG", "SHOFE_GOVORNICI_ODSJECCI", "SHOFE_CISCENJE_MIJES", "--pk-cjevovod"):
        assert samo_mjerenje in u.prekidaci() and samo_mjerenje not in u.sve()


def test_varijable_iz_uputa_postoje_u_kodu():
    kod = "\n".join(p.read_text(encoding="utf-8") for p in (SKILLDIR / "scripts").glob("*.py"))
    for v in set(re.findall(r"SHOFE_[A-Z_]*[A-Z]\b", u.sve())):
        assert v in kod, v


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
    """0.99.86: agent vidi samo početak SKILL.md i 48 zahtjeva; očekivano je zapisano prije odgovora."""
    odg = json.loads((u.F / "odgovori.json").read_text(encoding="utf-8"))
    r = u.ocijeni(odg[ime], podjela="0.99.86")
    assert r["n"] == 48 and r["pogodeno"] == pogodeno


def test_zadatak_ne_odaje_rjesenje():
    z = u.zadatak()
    assert '"treba"' not in z and "montiraj ovo" in z and "## First edit" in z


@pytest.mark.parametrize("ime,pogodeno", [("m26_2b_haiku", 47), ("m26_2b_opus", 48)])
def test_claude_nade_datoteku_nakon_m26_2b(ime, pogodeno):
    """0.99.87: 20 datoteka umjesto 13, i koraci prve montaže su putokaz — pravu datoteku i dalje nađe."""
    odg = json.loads((u.F / "odgovori.json").read_text(encoding="utf-8"))
    r = u.ocijeni(odg[ime])
    assert r["n"] == 48 and r["pogodeno"] == pogodeno
