"""M26.3: stare i podijeljene upute na istim zadacima (tests/mjerenje_uputa.py; spremljeni rad 24 + 2 agenta) i ono što
su agenti našli: hook koji nakon izreza više ne stoji, početni veznik izrezan u isječku, pregled kadrova koji nestane.
"""
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import isjecci  # noqa: E402
import mjerenje_uputa as mu  # noqa: E402
import uredi  # noqa: E402

UPUTE = ROOT / "shofe-montaza" / "upute"


@pytest.fixture(scope="module")
def ocjena():
    return mu.ocijeni()


def _zbroj(o, pocetak, polje):
    return sum(v[polje] for k, v in o.items() if k[:-1] == pocetak)


# ---- spremljeno mjerenje -------------------------------------------------------------------------------------------

def test_naredbe_nove_upute_nisu_losije(ocjena):
    assert _zbroj(ocjena, "naredbe_prije", "pogodjeno") == _zbroj(ocjena, "naredbe_poslije", "pogodjeno") == 38
    assert _zbroj(ocjena, "naredbe_prije_haiku", "pogodjeno") == 34
    assert _zbroj(ocjena, "naredbe_poslije_haiku", "pogodjeno") == 35


def test_titl_nove_upute_jednako(ocjena):
    krivih = {k: v["krivih"]["jednakovrijedno"] for k, v in ocjena.items() if k.startswith("titl_")}
    assert krivih == {"titl_prije1": 13, "titl_prije2": 13, "titl_poslije1": 12, "titl_poslije2": 15}
    assert all(v["oznake"]["P"]["whisper"] == 0 for k, v in ocjena.items() if k.startswith("titl_"))


def test_isjecci_svi_iznad_cilja(ocjena):
    za = {k: v["za_objavu"] for k, v in ocjena.items() if k.startswith("isjecci_")}
    assert za == {"isjecci_prije1": 8, "isjecci_prije2": 7, "isjecci_poslije1": 5, "isjecci_poslije2": 8}


def test_nakon_sazimanja(ocjena):
    for u in mu.UVJETI:
        assert _zbroj(ocjena, f"sazeto_{u}", "prolazi") == 24                     # Opus 12 / 12 dvaput
    assert [ocjena[f"sazeto_prije_haiku{n}"]["pada"] for n in (1, 2)] == [["s1 efekti"]] * 2
    assert [ocjena[f"sazeto_poslije_haiku{n}"]["greske"] for n in (1, 2)] == [6, 6]


def test_manje_tokena():
    t = json.loads((mu.F / "tokeni.json").read_text(encoding="utf-8"))
    for skup in ("naredbe", "titl", "isjecci", "naredbe"):
        prije = min(t[f"{skup}_prije{n}"]["kontekst_max"] for n in (1, 2))
        poslije = max(t[f"{skup}_poslije{n}"]["kontekst_max"] for n in (1, 2))
        assert prije - poslije > 60_000
    assert all(not v["upute"] for k, v in t.items() if "_prije" in k)             # stare upute nemaju poglavlja
    assert all("ispravci" in v["upute"] for k, v in t.items() if k.startswith(("titl_poslije", "sazeto_poslije")))


def test_isti_zadatak_za_oba_uvjeta(tmp_path):
    n = mu.naredbe()
    assert len(n) == 19 and len({x["id"] for x in n}) == 19
    for u in mu.UVJETI:
        m = tmp_path / u
        m.mkdir()
        mu.pripremi_titl(m, tmp_path / "rad")
        mu.stavi_skill(m, u)
    a, b = tmp_path / "prije", tmp_path / "poslije"
    assert (a / "ZADATAK.md").read_bytes() == (b / "ZADATAK.md").read_bytes()
    assert not (a / "skill" / "upute").exists() and (b / "skill" / "upute" / "ispravci.md").exists()
    assert "Shofe" in (a / "skill" / "SKILL.md").read_text(encoding="utf-8")
    assert (a / "skill" / "scripts" / "uredi.py").read_bytes() == (b / "skill" / "scripts" / "uredi.py").read_bytes()


def test_nakon_sazimanja_ostane_put():
    assert mu.sazeti_skill("prije").endswith("[… odrezano …]")
    novo = mu.sazeti_skill("poslije")
    assert "odrezano" not in novo and "10. **Report**" in novo


# ---- proizvod: ono što su agenti našli ---------------------------------------------------------------------------

def _tl(tekst):
    return [{"t": w} for w in tekst.split()]


def test_uredi_podsjeti_na_hook_i_naglaske():
    e = {"hook": "Klima čista u 2 koraka", "naglasi": ["klimu", "Filter"]}
    out = uredi.provjeri_hook(e, _tl("Danas vam pokazujem kako očistiti klimu."))
    assert "Klima čista u 2 koraka" in out[0] and "edit.json" in out[0]
    assert "Filter" in out[1] and "klimu" not in out[1]


def test_uredi_bez_hooka_ne_govori_nista():
    assert uredi.provjeri_hook({"hook": "", "naglasi": []}, _tl("Bok.")) == []
    assert uredi.provjeri_hook({"naglasi": ["bok"]}, _tl("Bok.")) == []


class _Snimka:
    def __init__(self, words):
        self.words = words
    nastavlja = isjecci.Snimka.nastavlja if hasattr(isjecci, "Snimka") else None

    def pause_before(self, a):
        return self.words[a]["s"] - self.words[a - 1]["e"] if a > 0 else 99.0


def _rijeci(tekst):
    return [{"w": w, "s": round(0.4 * i, 2), "e": round(0.4 * i + 0.35, 2)} for i, w in enumerate(tekst.split())]


def test_izrezani_veznik_nije_upozorenje():
    w = _rijeci("To je sve. No, kad imovina naglo poraste, pitaju za porez.")
    c = {"id": "K1", "rijeci": [3, len(w) - 1], "od": w[3]["s"], "do": w[-1]["e"]}
    sn = _Snimka(w)
    up = isjecci.upozorenja_pocetka(sn, c)
    assert len(up) == 1 and "„No,“" in up[0] and '"izrezi"' in up[0]
    c["izrezi"] = json.loads("{" + up[0][up[0].index('"izrezi"'):].strip() + "}")["izrezi"]
    assert isjecci.prva_u_videu(w, 3, len(w) - 1, c) == 4
    assert isjecci.upozorenja_pocetka(sn, c) == []


def test_veznik_iza_izrezanog_i_dalje_upozorenje():
    w = _rijeci("To je sve. No, ali kad imovina poraste, pitaju za porez.")
    c = {"id": "K1", "rijeci": [3, len(w) - 1], "izrezi": [{"od": w[3]["s"], "do": w[3]["e"]}]}
    assert "„ali“" in isjecci.upozorenja_pocetka(_Snimka(w), c)[0]


def test_popis_pokazuje_trajanje_bez_izrezanog():
    c = {"id": "K1", "od": 0.0, "do": 63.0, "trajanje": 63.0, "status": "prijedlog", "ocjena": 8, "tekst": "Tekst.",
         "izrezi": [{"od": 10.0, "do": 20.0}], "heuristika": {"ocjena": 7, "pocetak": 1, "zaokruzenost": 1, "sadrzaj": 1,
                                                                 "energija": 1, "razlozi": []}}
    assert "  53 s (bez izreza 63 s)" in isjecci.tekst_popisa({"isjecci": [c]})
    c.pop("izrezi")
    assert "bez izreza" not in isjecci.tekst_popisa({"isjecci": [c]})


def test_upute_nose_nalaze():
    ispravci = (UPUTE / "ispravci.md").read_text(encoding="utf-8")
    assert "rjecnik.txt" in ispravci and "u Sunčanom putu" in ispravci and "[whisper:" in ispravci
    assert "Sunčani put" in (ROOT / "shofe-montaza" / "rjecnik.txt").read_text(encoding="utf-8")
    assert "Ništa za skratiti" in (UPUTE / "naredbe.md").read_text(encoding="utf-8")
    assert "kadar.json" in mu.upute_skilla.tijelo()
