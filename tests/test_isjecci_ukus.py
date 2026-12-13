"""M12.1b: Claudeova ocjena isječaka na pravom govoru (mjerenje_isjecaka.py agent / spremi / ukus) i popravak
heuristike koji je iz nje izašao — isječak ne počinje ni ne završava rečenicom koja je samo pozdrav/obraćanje
(isjecci.je_pozdrav, preskoci_pozdrav, odrezi_pozdrav).

Ocjene četiriju zasebnih agenata (2 × Opus 5.5, 2 × Sonnet 5.5) spremljene su u tests/fixtures/isjecci/ zajedno
s paketom transkripta iz loga isjecci.yml na PR-u #153, pa je mjerenje ponovljivo bez Claudea i bez whispera."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures" / "isjecci"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import isjecci as I  # noqa: E402
import mjerenje_isjecaka as mi  # noqa: E402

AGENTI = ("opus1", "opus2", "sonnet1", "sonnet2")


def rijeci(tekst, t=0.0, pauza=0.08):
    out = []
    for tok in tekst.split():
        d = 0.1 + 0.05 * len(tok)
        out.append({"w": tok, "s": round(t, 3), "e": round(t + d, 3), "p": 0.9})
        t += d + pauza
    return out


# --- pozdrav / obraćanje ------------------------------------------------------------------------------------

@pytest.mark.parametrize("tekst", [
    "Hvala lijepa.", "Poštovana gospođo predsjedavajuća.", "Grazie, onorevole prežidente.", "Tomašić.",
    "Bok ljudi.", "Evo.", "Dobar dan svima.", "Hvala vam.", "Gospodine predsjedniče, hvala.",
    # M18.2a: Sabor
    "Pozdravljam kolegu Turkalja, državnog tajnika.", "Zahvaljujem gospodine potpredsjedniče.",
    "Zahvaljujem se kolegi na pitanju.", "Hvala lijepa poštovani potpredsjedniče Hrvatskog sabora.",
])
def test_pozdrav(tekst):
    w = rijeci(tekst)
    assert I.je_pozdrav(w, 0, len(w) - 1)


@pytest.mark.parametrize("tekst", [
    "Zašto?", "Stop!", "Dugo je Bosna i Hercegovina bila tretirana kao protektorat.",
    "Hvala vam na pitanju o cijeni klime.", "Bok ljudi, danas čistimo filter klime.",
    "Nema organiziranog kriminala bez korupcije.", "Prvi savjet je jednostavan.",
    "Zahvaljujem se svima koji su sudjelovali u izradi zakona.", "Hvala što ste došli.",
    "Pozdravljam odluku Vlade da se porez na nekretnine ukine jer je to dobro za obitelji.",
])
def test_nije_pozdrav(tekst):
    w = rijeci(tekst)
    assert not I.je_pozdrav(w, 0, len(w) - 1)


def test_preskoci_i_odrezi_pozdrav():
    w = rijeci("Tomašić. Hvala lijepa. Dugo je Bosna bila protektorat. Gospođo predsjedavajuća.")
    a = I.preskoci_pozdrav(w, 0, len(w) - 1)
    assert w[a]["w"] == "Dugo"
    b = I.odrezi_pozdrav(w, a, len(w) - 1)
    assert w[b]["w"] == "protektorat."
    # bez pozdrava ništa se ne mijenja; rečenica koja nije cijela ostaje
    w2 = rijeci("Dugo je Bosna bila protektorat. Danas nije.")
    assert I.preskoci_pozdrav(w2, 0, len(w2) - 1) == 0
    assert I.odrezi_pozdrav(w2, 0, len(w2) - 1) == len(w2) - 1
    w3 = rijeci("Hvala lijepa. Gospođo predsjednice.")
    assert I.preskoci_pozdrav(w3, 0, len(w3) - 1) == 2  # zadnja rečenica ostaje (nema čega iza)
    assert I.samo_pozdrav(w3, 0, len(w3) - 1) and not I.samo_pozdrav(w, 0, len(w) - 1)


def _govor(t0, uvod, tijelo, kraj=""):
    w = rijeci(uvod, t0) if uvod else []
    t = (w[-1]["e"] + 0.4) if w else t0
    w2 = rijeci(tijelo, t, pauza=0.1)
    w += w2
    if kraj:
        w += rijeci(kraj, w[-1]["e"] + 0.5)
    return w


TIJELO = ("Cijene struje su prošle zime porasle za trećinu i mnoge obitelji nisu mogle platiti račune. "
          "Zato tražimo da Komisija hitno predloži mjere za zaštitu kućanstava. "
          "Svaka kuća mora imati toplinu, a nijedno dijete ne smije zimi učiti u hladnoj sobi. "
          "Ako ne djelujemo sada, iduća zima bit će još teža za sve nas.")


def test_prozori_bez_pozdrava():
    """Govor s obraćanjem na početku i pozdravom na kraju: nijedan prozor ne počinje „Hvala lijepa." niti
    završava „Gospođo predsjednice." — prije M12.1b je trenutak na početku govora povukao isječak na pozdrav."""
    w = _govor(0.5, "Hvala lijepa. Poštovana gospođo predsjedavajuća.", TIJELO, "Gospođo predsjednice.")
    an = {"trenuci": [{"od": w[5]["s"], "do": w[20]["e"], "vrsta": "hook", "ocjena": 5, "opis": "x"}]}
    sn = I.Snimka(w, an)
    pro = I.svi_prozori(sn, 10, 60)
    assert pro
    for _, a, b in pro:
        assert w[a]["w"] not in ("Hvala", "Poštovana", "lijepa.")
        assert not w[b]["w"].startswith("predsjednice")
    _, a, b = max(pro)
    assert w[a]["w"] == "Cijene" and w[b]["w"] == "nas."


def test_ocjena_kaznjava_pozdrav_na_pocetku():
    w = _govor(0.5, "Hvala lijepa.", TIJELO)
    sn = I.Snimka(w, {})
    s_pozdravom = I.ocijeni(sn, 0, len(w) - 1)
    bez = I.ocijeni(sn, 2, len(w) - 1)
    assert any("počinje pozdravom/obraćanjem" in r for r in s_pozdravom[2])
    assert s_pozdravom[0] < bez[0]


# --- kontekst, izrezi, redoslijed ---------------------------------------------------------------------------

@pytest.mark.parametrize("tekst,ocekivano", [
    ("U tom smislu smatram iznimno važnim da se položaj promijeni.", ["tom"]),
    ("Naslov ovog izvješća obuhvaća tri aspekta. Nema kriminala bez korupcije.", ["ovog"]),
    ("Kao što sam rekao, filter se čisti jednom mjesečno.", ["kao sto sam rekao"]),
    ("Njihov prijedlog je loš za ribare.", ["njihov"]),
    ("Dugo je Bosna i Hercegovina bila tretirana kao protektorat. To je loše.", []),
    ("Prvi savjet: filter klime očisti svaka dva tjedna.", []),
])
def test_treba_kontekst(tekst, ocekivano):
    assert mi.treba_kontekst(tekst) == ocekivano


def test_s_izrezima():
    c = {"od": 10.0, "do": 70.0, "trajanje": 63.0, "izrezi": [{"od": 10.0, "do": 14.0}, {"od": 40.0, "do": 42.0}]}
    d = mi.s_izrezima(c)
    assert d["od"] == 14.0 and d["do"] == 70.0 and d["trajanje"] == 57.0
    assert c["od"] == 10.0  # izvornik netaknut
    e = mi.s_izrezima({"od": 10.0, "do": 70.0, "trajanje": 60.0, "izrezi": [{"od": 66.0, "do": 70.0}]})
    assert e["do"] == 66.0 and e["trajanje"] == 56.0
    assert mi.s_izrezima({"od": 1.0, "do": 2.0}) == {"od": 1.0, "do": 2.0}


def _ref_i_rijeci():
    ref = {"trajanje": 200.0, "govori": [{"s": 0.0, "e": 100.0}, {"s": 100.0, "e": 200.0}], "recenice": [
        {"t": "Cijene struje su porasle za trećinu.", "govor": 0},
        {"t": "Obitelji ne mogu platiti račune.", "govor": 0},
        {"t": "Ribari love sve manje ribe.", "govor": 1},
        {"t": "Gorivo je sve skuplje.", "govor": 1}]}
    w, t = [], 0.0
    for r in ref["recenice"]:
        w += rijeci(r["t"], t)
        t = w[-1]["e"] + 1.0
    return ref, w


def test_ukus_redoslijed_i_preklop():
    ref, w = _ref_i_rijeci()
    c1 = {"id": "K1", "od": w[0]["s"], "do": w[10]["e"], "trajanje": 30, "ocjena": 6, "tekst": "Cijene struje …"}
    c2 = {"id": "K2", "od": w[0]["s"], "do": w[10]["e"], "trajanje": 30, "ocjena": 8, "tekst": "Cijene struje …"}
    c3 = {"id": "K3", "od": w[11]["s"], "do": w[-1]["e"], "trajanje": 25, "ocjena": 9,
          "tekst": "Ribari love sve manje ribe."}
    c4 = {"id": "K4", "od": w[11]["s"], "do": w[-1]["e"], "trajanje": 25, "ocjena": 10, "status": "odbacen"}
    z = mi.ocijeni_ukus([c1, c2, c3, c4], w, ref)
    assert [r["id"] for r in z["isjecci"]] == ["K3", "K2", "K1"]  # po ocjeni, odbačeni van
    # od dva ista isječka kažnjen je samo niže ocijenjeni (Marko uzme bolji)
    assert z["isjecci"][1]["pogreske"] == [] and z["isjecci"][2]["pogreske"] == ["preklop"]
    assert z["za_objavu"] == 2 and z["visoko"] == 2 and z["nisko_dobro"] == []
    assert z["isjecaka"] == 3 and z["prolazi"]


# --- pravi govor: paket #153 + spremljene ocjene agenata ----------------------------------------------------

@pytest.fixture(scope="module")
def rad(tmp_path_factory):
    out = tmp_path_factory.mktemp("isjecci_ukus")
    (r,) = mi.uvoz(FIX / "paket_g1.json.gz", out)
    return r


def test_spremljene_ocjene_su_potpune():
    for ime in AGENTI:
        o = json.loads((FIX / f"ocjene_{ime}.json").read_text(encoding="utf-8"))
        assert o["model"].startswith("Claude ") and len(o["teme"]) >= 20 and len(o["trenuci"]) >= 10
        zivi = [c for c in o["isjecci"] if c.get("status") != "odbacen"]
        assert len(zivi) >= 10
        for c in zivi:
            assert isinstance(c["ocjena"], (int, float)) and 1 <= c["ocjena"] <= 10 and c["razlog"]
            if c["ocjena"] >= 7:
                assert c.get("naslov") and c.get("hook")


def test_ukus_na_pravom_govoru(rad):
    """Brojke iz ODLUKE.md (M12.1b): Claude ≥ 7 i po pravilima — Opus 5 / 5, Sonnet 3 / 5 od 10."""
    zapisi = {z["ime"]: z for z in mi.ukus(rad, [FIX / f"ocjene_{x}.json" for x in AGENTI], ispis=lambda *a, **k: None)}
    assert {k: z["za_objavu"] for k, z in zapisi.items()} == {"opus1": 5, "opus2": 5, "sonnet1": 3, "sonnet2": 5}
    assert {k: z["visoko"] for k, z in zapisi.items()} == {"opus1": 5, "opus2": 6, "sonnet1": 4, "sonnet2": 6}
    for z in zapisi.values():
        assert z["isjecaka"] == 10
        # heuristika s agentovim trenucima nakon popravka pozdrava: ≥ 8 / 10 po pravilima (prije 6–7)
        assert z["heuristika_s_trenucima"] >= 8
    t = mi.tablica_ukusa(list(zapisi.values()))
    assert "| opus1 |" in t and "**5 / 10** ✅" in t and "**3 / 10** ❌" in t


def test_heuristika_bez_trenutaka_ostaje(rad):
    """M12.1a (bez Claudea): 9 / 10 → s popravkom pozdrava 10 / 10 (predsjedavajući na kraju više ne ulazi)."""
    mi.predlozi(rad, ispis=lambda *a, **k: None)
    z = mi.ocijeni_rad(rad, ispis=lambda *a, **k: None)
    assert z["objavljivo"] >= 9 and z["isjecaka"] == 10
    for r in z["isjecci"]:
        assert not r["pocetak_teksta"].startswith(("Hvala", "Grazie", "Poštovana", "Tomašić"))


def test_mapa_za_agenta_bez_reference(rad, tmp_path):
    mapa = mi.agent(rad, tmp_path / "agent")
    z = (mapa / "ZADATAK.md").read_text(encoding="utf-8")
    assert "Clips for social media" in z and "SKILL.md" in z and "referenca" not in z
    proj = mapa / "epizoda"
    for f in ("transcript.json", "transcript.txt", "analiza.json", "analiza.txt", "edit.json"):
        assert (proj / f).exists(), f
    assert not list(mapa.rglob("referenca.json"))
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    assert "teme" not in an and "trenuci" not in an
    assert (mapa / "shofe-montaza" / "SKILL.md").exists()
    assert not (mapa / "shofe-montaza" / "models").exists()


def test_spremi_agenta(rad, tmp_path):
    mapa = mi.agent(rad, tmp_path / "agent")
    proj = mapa / "epizoda"
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    an["teme"] = [{"od": 0, "do": 60, "naslov": "Kanada", "sazetak": "x"}]
    an["trenuci"] = [{"od": 20, "do": 30, "vrsta": "hook", "ocjena": 4, "opis": "x"}]
    (proj / "analiza.json").write_text(json.dumps(an), encoding="utf-8")
    mi._pokreni([str(SCRIPTS / "isjecci.py"), str(proj), "predlozi"], (0, 1))
    data = json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))
    data["isjecci"][0].update({"ocjena": 8, "razlog": "Dobar.", "izrezi": [{"od": 1.0, "do": 2.0}]})
    (proj / "isjecci.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    f = mi.spremi_agenta(mapa, "proba", "Claude Test", izlaz=tmp_path / "o.json")
    o = json.loads(f.read_text(encoding="utf-8"))
    assert o["ime"] == "proba" and o["trenuci"][0]["vrsta"] == "hook"
    assert o["isjecci"][0]["ocjena"] == 8 and o["isjecci"][0]["izrezi"] == [{"od": 1.0, "do": 2.0}]
    assert "words" not in o and o["isjecci"][0]["tekst"]
