"""M13.1b: točnost tekstova za objavu — zaseban Claude kao Marko („sudac") ocijeni anonimne skupove tekstova.

Sudac vidi samo titl isječka, Markov kontekst i tekstove (skupovi A–D, nasumičan redoslijed); za svaki (skup, isječak)
zapiše netočnosti (`necujeno`, `pripisano`) s dokazom i bi li objavio. Ocjene su u tests/fixtures/objava/sudac_*.json:
`m13b_*` = tekstovi M13.1a (stare upute), `m13b2_*` = novi pisci s pravilima „Say only what is said" / „Whose words"
u SKILL.md (0.99.7)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "objava"
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_objave as M  # noqa: E402

STARI = sorted(FIX.glob("tekstovi_m13a_*.json"))
NOVI = sorted(FIX.glob("tekstovi_m13b_*.json"))


def suci(prefiks):
    return [M.load(f) for f in sorted(FIX.glob(f"sudac_{prefiks}_sudac_*.json"))]


def test_fixtures_postoje():
    assert len(STARI) == 4 and len(NOVI) == 4
    assert len(suci("m13b")) == 2 and len(suci("m13b2")) == 2


def test_sudac_mapa_anonimna(tmp_path):
    mapa = M.sudac(tmp_path / "s", STARI, seed=13)
    imena = {f.name for f in mapa.iterdir()}
    assert imena == {"SUDAC.md", "ulaz.md", "ocjene.json"}
    sve = "".join(f.read_text(encoding="utf-8") for f in mapa.iterdir())
    for x in ("opus", "sonnet", "m13a", "Claude Opus", "Claude Sonnet"):
        assert x.lower() not in sve.lower(), x
    kljuc = M.load(tmp_path / "s.kljuc.json")       # ključ je izvan mape
    assert sorted(kljuc) == list("ABCD") and sorted(kljuc.values()) == sorted(f.stem[9:] for f in STARI)
    ocjene = M.load(mapa / "ocjene.json")
    assert len(ocjene) == 12 and {o["id"] for o in ocjene} == {"K4", "K3", "K9"}
    ulaz = (mapa / "ulaz.md").read_text(encoding="utf-8")
    assert "Vratimo nogomet onima koji ga igraju" in ulaz and ulaz.count("## Skup ") == 12
    assert "### TikTok" in ulaz and "Naslov:" in ulaz
    sud = (mapa / "SUDAC.md").read_text(encoding="utf-8")
    assert "Europskom parlamentu" in sud and "necujeno" in sud and "pripisano" in sud


def test_sudac_redoslijed_ovisi_o_seedu(tmp_path):
    M.sudac(tmp_path / "a", STARI, seed=13)
    M.sudac(tmp_path / "b", STARI, seed=14)
    M.sudac(tmp_path / "c", STARI, seed=13)
    a, b, c = (M.load(tmp_path / f"{x}.kljuc.json") for x in "abc")
    assert a == c and a != b


def test_provjeri_ocjene():
    dobro = {"skup": "A", "id": "K4", "necujeno": [{"tekst": "x", "zasto": "y"}], "pripisano": [],
             "objavio": "sitne izmjene"}
    assert M.provjeri_ocjene([dobro]) == []
    assert M.provjeri_ocjene([dobro | {"objavio": None}])
    assert M.provjeri_ocjene([dobro | {"necujeno": ["samo tekst"]}])
    assert M.provjeri_ocjene([dobro | {"pripisano": [{"zasto": "bez teksta"}]}])


def test_spremi_suca(tmp_path):
    mapa = M.sudac(tmp_path / "s", STARI, seed=13)
    oc = M.load(mapa / "ocjene.json")
    with pytest.raises(SystemExit):
        M.spremi_suca(mapa, "t", "test", tmp_path / "out.json")       # neispunjeno → odbij
    for o in oc:
        o["objavio"] = "bez izmjena"
    oc[0]["pripisano"] = [{"tekst": "Europski parlament traži", "zasto": "govori jedan zastupnik"}]
    M.save(mapa / "ocjene.json", oc)
    d = M.load(M.spremi_suca(mapa, "t", "test", tmp_path / "out.json"))
    kljuc = M.load(tmp_path / "s.kljuc.json")
    assert all(o["agent"] == kljuc[o["skup"]] for o in d["ocjene"])
    rez, svi = M.presudi([d])
    prvi = kljuc[oc[0]["skup"]]
    assert rez[prvi]["t"]["prolazi"] == 2 and rez[prvi]["t"]["tocno"] == 2 and rez[prvi]["t"]["objavio"] == 3
    assert svi


@pytest.mark.parametrize("o, ok", [
    ({"objavio": "bez izmjena"}, True),
    ({"objavio": "sitne izmjene"}, True),
    ({"objavio": "ne"}, False),
    ({"objavio": "bez izmjena", "necujeno": [{"tekst": "x"}]}, False),
    ({"objavio": "sitne izmjene", "pripisano": [{"tekst": "x"}]}, False),
])
def test_prolazi(o, ok):
    assert M.prolazi(o) is ok


def test_stare_upute_padaju():
    """M13.1a (prije pravila): oba suca — Sonnetovi pisci 0 / 3; ukupno cilj ≥ 2 / 3 nije dosegnut."""
    rez, svi = M.presudi(suci("m13b"))
    assert not svi
    for s in ("m13b_sudac_opus", "m13b_sudac_sonnet"):
        assert rez["m13a_sonnet1"][s]["prolazi"] == 0 and rez["m13a_sonnet2"][s]["prolazi"] == 0
        assert rez["m13a_opus1"][s]["prolazi"] == 2
    # tipične greške koje su oba suca našla: institucija umjesto govornika, izostavljen uvjet
    tekstovi = " ".join(x["tekst"] for s in suci("m13b") for o in s["ocjene"]
                        for x in o["necujeno"] + o["pripisano"])
    assert "Europski parlament" in tekstovi and "nitko ne pita" in tekstovi


def test_nove_upute_prolaze():
    """Novi pisci (SKILL.md 0.99.7): kod oba suca svaki ≥ 2 / 3, nijedna krivo pripisana riječ."""
    rez, svi = M.presudi(suci("m13b2"))
    assert svi
    assert sum(v["prolazi"] for a in rez.values() for v in a.values()) >= 22    # od 24
    assert not any(o["pripisano"] for s in suci("m13b2") for o in s["ocjene"])
    assert all(o["objavio"] != "ne" for s in suci("m13b2") for o in s["ocjene"])


def test_novi_tekstovi_i_dalje_po_pravilima():
    for f in NOVI:
        r = M.ocijeni(M.load(f))
        assert r["objavljivo"] == 3 and r["poziv"] == 3, (f.name, r)


def test_novi_tekstovi_imenuju_govornika_na_svakoj_mrezi():
    for f in NOVI:
        for cid, v in M.load(f)["videi"].items():
            for m, n in v["mreze"].items():
                t = ((n.get("naslov") or "") + " " + (n.get("opis") or "")).lower()
                assert "zastupnik" in t or "eurozastupnik" in t, (f.name, cid, m)
                assert "europski parlament kaže" not in t and "europski parlament o " not in t


def test_skill_pravila():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "Say only what is said" in s and "Whose words" in s
    assert "each network on its own" in s
    # primjeri u pravilu nisu iz testnog isječka (inače mjerenje mjeri samo sebe)
    for x in ("Dayton", "FIFA", "kriminalca", "Europski parlament traži"):
        assert x not in s.split("Say only what is said")[1].split("3. Run the same command")[0], x


def test_cli_presudi(capsys):
    assert M.main(["presudi", *map(str, sorted(FIX.glob("sudac_m13b2_*.json")))]) == 0
    out = capsys.readouterr().out
    assert "✅" in out and "#korupcija" in out
    assert M.main(["presudi", *map(str, sorted(FIX.glob("sudac_m13b_sudac_*.json")))]) == 1
