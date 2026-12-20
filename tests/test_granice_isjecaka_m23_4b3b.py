"""M23.4b3b: Claudeova provjera granica isječka u buci auta — popravi li (uputa 0.99.77, korak 2 SKILL.md) početak ili
kraj isječka koji je pao na lažnu točku („I to je po meni. | Jedan od ključnih razloga …”)?"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import granice_isjecaka as G  # noqa: E402
import mjerenje_isjecaka as M  # noqa: E402

F = ROOT / "tests" / "fixtures" / "isjecci_sabor_buka"
PAKET = F / "paket_sabor_buka10.json.gz"


def _X(tekst_ref, rijeci):
    """Mali rad: referenca s rečenicama i transkript (riječ, točka) poravnat s njom."""
    recenice, s = [], 0.0
    for r in tekst_ref:
        recenice.append({"s": s, "e": s + 1.0, "t": r, "govor": 0})
        s += 1.0
    ref = {"trajanje": s, "govori": [{"s": 0.0, "e": s}], "recenice": recenice}
    words = [{"w": w, "s": 0.3 * i, "e": 0.3 * i + 0.25, "p": 0.9} for i, w in enumerate(rijeci)]
    return M.stanje(ref, words)


def test_lazna_tocka_prema_referenci():
    X = _X(["I to je po meni jedan od ključnih razloga.", "Hvala."],
           ["I", "to", "je", "po", "meni.", "Jedan", "od", "ključnih", "razloga.", "Hvala."])
    assert G.lazna_tocka(X, 4)                       # „meni." — u zapisniku nije kraj
    assert not G.lazna_tocka(X, 8)                   # „razloga." — pravi kraj
    assert not G.lazna_tocka(X, 2)                   # bez točke
    assert not G.lazna_tocka(X, None) and not G.lazna_tocka(X, 99)


def test_uzrok_i_rub():
    X = _X(["I to je po meni jedan od ključnih razloga.", "Hvala."],
           ["I", "to", "je", "po", "meni.", "Jedan", "od", "ključnih", "razloga.", "Hvala."])
    c = {"od": 1.5, "do": 2.65}                       # „Jedan … razloga."
    assert G.uzrok(X, c, "pocetak") == "lazna_tocka"
    assert G.uzrok(X, c, "kraj") == "drugo"
    assert G.rub_teksta(X, c, "pocetak", n=2) == "po meni. | Jedan od"
    assert G.rub_teksta(X, c, "kraj", n=2) == "ključnih razloga. | Hvala."


@pytest.fixture(scope="module")
def rad(tmp_path_factory):
    return M.uvoz(PAKET, tmp_path_factory.mktemp("b3b"))[0]


def _an(rad, ime):
    return G.analiziraj(rad, json.loads((F / f"ocjene_sabor_buka_{ime}.json").read_text(encoding="utf-8")))


def test_bez_tema_prijedlozi_na_lazn_toc(rad):
    """Agentu dani prijedlozi (isjecci.py bez tema, 0.99.77): tri počinju iza lažne točke, među njima K4."""
    z = _an(rad, "b3b_bez_tema_opus3")
    lazne = {r["id"]: r for r in z["prijedlozi_na_rubu"] if r["uzrok"] == "lazna_tocka"}
    assert set(lazne) == {"K4", "K8", "K9"}
    assert "I to je po meni. | Jedan od ključnih" in lazne["K4"]["rub"]


@pytest.mark.parametrize("ime", ["b3b_bez_tema_opus3", "b3b_bez_tema_opus4"])
def test_s_uputom_popravi_ili_spusti(rad, ime):
    z = _an(rad, ime)
    assert z["lazna_ukupno"] == 3 and z["lazna_popravljeno"] == 2 and z["lazna_ostavio_visoko"] == 0
    k4 = next(r for r in z["prijedlozi_na_rubu"] if r["id"] == "K4")
    assert k4["ishod"] == "popravio"
    assert not any(v["uzrok"] == "lazna_tocka" and v["ocjena"] >= 7 for v in z["konacni_na_rubu"])


def test_kontrola_bez_upute(rad):
    """Isti zadatak, SKILL.md bez rečenice 0.99.77: jedan od dva agenta K4 ostavi s 7 (počinje usred rečenice)."""
    a, b = _an(rad, "b3b_kontrola_opus5"), _an(rad, "b3b_kontrola_opus6")
    assert a["lazna_popravljeno"] == 2 and a["lazna_ostavio_visoko"] == 0
    assert b["lazna_popravljeno"] == 0 and b["lazna_ostavio_visoko"] == 1
    assert next(r for r in b["prijedlozi_na_rubu"] if r["id"] == "K4")["ishod"] == "ostavio ≥ 7"


@pytest.mark.parametrize("ime", ["b3b_opus1", "b3b_opus2"])
def test_cijeli_put_s_temama(rad, ime):
    """Pravi put (agent piše teme i trenutke, 0.99.77): lažna točka na rubu prijedloga rijetka (0–2 / 10), nijedan
    konačni isječak ≥ 7 ne počinje ni ne završava usred rečenice; ukus 5 / 10 kao M23.2."""
    z = _an(rad, ime)
    assert z["lazna_ukupno"] <= 2 and z["lazna_ostavio_visoko"] == 0 and z["konacni_visoko_na_rubu"] == 0
    o = json.loads((F / f"ocjene_sabor_buka_{ime}.json").read_text(encoding="utf-8"))
    X = M._ucitaj_rad(rad)
    u = M.ocijeni_ukus(o["isjecci"], X["words"], X["ref"])
    assert u["za_objavu"] == 5


def test_m23_2_konacni_preko_ruba(rad):
    """Usporedba (0.99.74, M23.2): svaki agent je imao jedan isječak ≥ 7 koji počinje usred rečenice (Claudeov
    K11 iza obraćanja „Poštovani kolega Hrg,”) — u M23.4b3b s temama 0."""
    for ime in ("opus1", "opus2"):
        z = _an(rad, ime)
        assert z["konacni_visoko_na_rubu"] == 1


def test_cli(rad, tmp_path, capsys):
    izlaz = tmp_path / "g.json"
    G.main([str(rad), str(F / "ocjene_sabor_buka_b3b_bez_tema_opus3.json"), "--json", str(izlaz)])
    assert "na lažnoj točki popravio 2 / 3" in capsys.readouterr().out
    assert json.loads(izlaz.read_text(encoding="utf-8"))[0]["ime"] == "sabor_buka_b3b_bez_tema_opus3"


def test_licenca_i_uputa():
    izvor = (F / "IZVOR.md").read_text(encoding="utf-8")
    assert "M23.4b3b" in izvor
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "I to je po meni. | Jedan od ključnih razloga" in skill
