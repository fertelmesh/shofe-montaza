"""M13.1c: naslov i hook isječka vjerni govoru — sudac (tests/mjerenje_naslova.py), spremljene presude, pravila u
SKILL.md i upozorenje isjecci.py na naslov/hook u navodnicima koji nije doslovan."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import mjerenje_naslova as N  # noqa: E402
import mjerenje_isjecaka as MI  # noqa: E402

FIX = TESTS / "fixtures" / "isjecci"
STARI = sorted(p for p in FIX.glob("ocjene_*.json") if not p.name.startswith("ocjene_m13c_"))
NOVI = sorted(FIX.glob("ocjene_m13c_*.json"))
SUCI = sorted(FIX.glob("naslovi_sudac_m13c_mix_*.json"))


@pytest.fixture(scope="module")
def rad(tmp_path_factory):
    return MI.uvoz(FIX / "paket_g1.json.gz", tmp_path_factory.mktemp("rad"))[0]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_tekst_isjecka_bez_izreza():
    words = [{"w": w, "s": i, "e": i + 0.9} for i, w in enumerate("Jedan dva tri četiri pet šest".split())]
    assert N.tekst_isjecka(words, {"od": 1, "do": 4.9}) == "dva tri četiri pet"
    assert N.tekst_isjecka(words, {"od": 1, "do": 4.9, "izrezi": [{"od": 1.9, "do": 3.0}]}) == "dva četiri pet"


def test_stavke_samo_dobri_s_naslovom(rad):
    sv = N.stavke(rad, STARI + NOVI)
    assert len(sv) == 74   # 49 starih (M12.1b/c) + 25 novih (M13.1c)
    assert sum(1 for s in sv if s["pisac"].startswith("m13c_")) == 25
    assert all(s["tekst"] and s["naslov"] and s["hook"] for s in sv)
    # izrezani pozdrav/rečenica ne ulazi u tekst koji sudac vidi
    opus2 = load(FIX / "ocjene_m13c_opus2.json")
    k1 = next(c for c in opus2["isjecci"] if c["id"] == "K1")
    s = next(s for s in sv if s["pisac"] == "m13c_opus2" and s["id"] == "K1")
    assert k1.get("izrezi") and len(s["tekst"].split()) < len(k1["tekst"].split())


def test_sudac_anonimno_i_nasumicno(rad, tmp_path):
    m = N.sudac(rad, tmp_path / "s1", STARI + NOVI, seed=41)
    ulaz = (m / "ulaz.md").read_text(encoding="utf-8")
    upute = (m / "SUDAC.md").read_text(encoding="utf-8")
    for x in ("opus", "sonnet", "m13c", "m12c", "Opus", "Sonnet"):
        assert x not in ulaz and x not in upute
    kljuc = load(tmp_path / "s1.kljuc.json")
    assert not (m / "s1.kljuc.json").exists() and len(kljuc["stavke"]) == 74
    ocjene = load(m / "ocjene.json")
    assert [o["stavka"] for o in ocjene] == [f"S{i:02d}" for i in range(1, 75)]
    assert "74 stavki" in upute and "tretirana kao" in upute
    # isto sjeme → isti redoslijed, drugo sjeme → drugi
    N.sudac(rad, tmp_path / "s2", STARI + NOVI, seed=41)
    N.sudac(rad, tmp_path / "s3", STARI + NOVI, seed=57)
    k2, k3 = load(tmp_path / "s2.kljuc.json"), load(tmp_path / "s3.kljuc.json")
    assert k2["stavke"] == kljuc["stavke"] and k3["stavke"] != kljuc["stavke"]


def test_spremi_suca_i_provjera(rad, tmp_path):
    m = N.sudac(rad, tmp_path / "s", NOVI, seed=1)
    oc = load(m / "ocjene.json")
    with pytest.raises(SystemExit):
        N.spremi_suca(m, "t", "test", tmp_path / "out.json")
    for o in oc:
        o["objavio"] = "bez izmjena"
    oc[0]["netocno"] = [{"polje": "hook", "vrsta": "krivo", "tekst": "x"}]
    N.save(m / "ocjene.json", oc)
    assert any("vrsta" in g for g in N.provjeri_ocjene(oc))
    oc[0]["netocno"] = [{"polje": "hook", "vrsta": "necujeno", "tekst": "x", "zasto": "y"}]
    N.save(m / "ocjene.json", oc)
    out = load(N.spremi_suca(m, "t", "test", tmp_path / "out.json"))
    assert len(out["ocjene"]) == 25 and all(o["pisac"].startswith("m13c_") for o in out["ocjene"])
    assert all(o["naslov"] and o["hook"] for o in out["ocjene"])
    rez, svi = N.presudi([out])
    pis = out["ocjene"][0]["pisac"]
    assert rez[pis]["t"]["prolazi"] == rez[pis]["t"]["n"] - 1 and rez[pis]["t"]["netocno"]["hook"] == 1


def test_prolazi():
    assert N.prolazi({"objavio": "sitne izmjene", "netocno": []})
    assert not N.prolazi({"objavio": "ne", "netocno": []})
    assert not N.prolazi({"objavio": "bez izmjena", "netocno": [{"polje": "hook"}]})


def _udio(sudac, novi):
    oc = [o for o in sudac["ocjene"] if o["pisac"].startswith("m13c_") == novi]
    return sum(N.prolazi(o) for o in oc) / len(oc), oc


def test_spremljene_presude_novi_bolji():
    """Oba suca su vidjela stare (M12.1b/c) i nove (SKILL.md 0.99.8) naslove/hookove izmiješane, bez imena."""
    assert len(SUCI) == 2
    for p in SUCI:
        s = load(p)
        assert len(s["ocjene"]) == 74
        stari, _ = _udio(s, False)
        novi, oc_novi = _udio(s, True)
        assert stari < 0.7 and novi >= 0.84, (p.name, stari, novi)
        assert not any(o["objavio"] == "ne" for o in oc_novi)
    rez, svi = N.presudi([load(p) for p in SUCI], 0.8, "m13c_")
    assert svi and len(rez) == 4
    rez_stari, svi_stari = N.presudi([load(p) for p in SUCI], 0.8)
    assert not svi_stari


def test_novi_bez_poznatih_gresaka():
    """Ono što su pisci tekstova javili u M13.1b: metafora na Daytonu i hook suprotan rečenom."""
    for p in NOVI:
        for c in load(p)["isjecci"]:
            if (c.get("ocjena") or 0) < 7:
                continue
            t = f"{c.get('naslov')} | {c.get('hook')}".lower()
            assert "nije protektorat" not in t and "bila protektorat" not in t, (p.name, t)
            assert not ("dayton" in (c.get("naslov") or "").lower() and "kuhinj" in (c.get("naslov") or "").lower())
    stari = [f"{c.get('naslov')} | {c.get('hook')}" for p in STARI for c in load(p)["isjecci"]
             if (c.get("ocjena") or 0) >= 7]
    assert any("nije protektorat" in t for t in stari)   # mjerenje bi to uhvatilo


def test_pravila_u_skillu():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    dio = s.split("**Title and hook say only what the clip says.**")[1].split("4. `python")[0]
    for x in ("opposite", "condition", "own subject", "word for word", "Before `provjeri`", "fragment"):
        assert x in dio, x
    # primjeri nisu iz testne snimke (inače mjerenje mjeri samo sebe)
    for x in ("Dayton", "protektorat", "kriminal", "korupcij", "nogomet", "porezn", "Kanad"):
        assert x.lower() not in dio.lower(), x
    tekstovi = s.split("## Texts for posting")[1].split("## Thumbnails")[0]
    assert "Hashtags are claims too" in tekstovi and "#korupcija" not in tekstovi
    assert "same rules as step 3" in s


def test_cli_presudi(capsys):
    assert N.main(["presudi", *map(str, SUCI), "--pisac", "m13c_"]) == 0
    assert "✅" in capsys.readouterr().out
    assert N.main(["presudi", *map(str, SUCI)]) == 1


# ---------------------------------------------------------------- isjecci.py: navodnici u naslovu/hooku
def test_isjecci_navodnici_doslovno(tmp_path):
    sys.path.insert(0, str(TESTS))
    import test_isjecci as TI
    proj = tmp_path / "p"
    TI.write_project(proj)
    TI.run(proj, code=1)
    TI.ocijeni_sve(proj)
    data = TI.load(proj / "isjecci.json")
    c0, c1 = data["isjecci"][0], data["isjecci"][1]
    rijeci = c0["tekst"].split()
    c0["hook"] = "„" + " ".join(rijeci[:4]).strip(".,!?") + "“"            # doslovno → bez upozorenja
    c1["naslov"] = "„Ovo nitko nikad nije rekao“"                           # nije u isječku
    c1["hook"] = "Ovo nitko nikad nije rekao"                               # bez navodnika → ne provjerava
    TI.save(proj / "isjecci.json", data)
    r = TI.run(proj, "provjeri", code=0)
    assert f"{c1['id']}: naslov „Ovo nitko nikad nije rekao” je u navodnicima" in r.stdout
    assert f"{c0['id']}: hook" not in r.stdout and f"{c1['id']}: hook „" not in r.stdout
