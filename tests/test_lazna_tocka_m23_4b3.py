"""M23.4b3a: lažna točka u buci auta — Parakeet uz riječ koja završava rečenicu zapiše i koliko je bio siguran u
točku (`pk`), a paket isječaka je nosi kao 5. stupac."""
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import common  # noqa: E402
import parakeet  # noqa: E402
import mjerenje_isjecaka as M  # noqa: E402


def test_pk_je_vjerojatnost_tocke():
    tokens = [" Dob", "ro", "došli", " u", " Kut", "inu", ",", " Mar", "ko", ".", " Kako", " si", "?"]
    t = [i * 0.1 for i in range(len(tokens))]
    lp = [-0.1] * len(tokens)
    lp[9], lp[12] = float(np.log(0.42)), float(np.log(0.9))
    w = parakeet.rijeci_iz_tokena(tokens, t, None, lp)
    assert [x["w"] for x in w] == ["Dobrodošli", "u", "Kutinu,", "Marko.", "Kako", "si?"]
    assert w[3]["pk"] == 0.42 and w[5]["pk"] == 0.9
    assert all("pk" not in x for x in w[:3] + [w[4]])        # zarez i riječ bez interpunkcije: nema pk
    # bez vjerojatnosti (stariji sherpa-onnx): nema ni pk
    assert all("pk" not in x for x in parakeet.rijeci_iz_tokena(tokens, t))


def test_pk_tocka_unutar_broja_nije_kraj():
    """„11" „." „000" „," → „11.000," — točka je dio broja, riječ ne završava točkom → nema pk; „2016" „." ima."""
    tokens = [" i", " 11", ".", "000", ",", " 2016", "."]
    lp = [float(np.log(0.5))] * len(tokens)
    w = parakeet.rijeci_iz_tokena(tokens, [i * 0.1 for i in range(len(tokens))], None, lp)
    assert [x["w"] for x in w] == ["i", "11.000,", "2016."]
    assert "pk" not in w[1] and w[2]["pk"] == 0.5


def test_pk_s_navodnikom():
    tokens = [" kraj", ".", "”"]
    w = parakeet.rijeci_iz_tokena(tokens, [0, 0.1, 0.2], None, [-0.1, float(np.log(0.3)), -0.1])
    assert w[0]["w"] == "kraj.”" and w[0]["pk"] == 0.3


def test_lazna_tocka_maknuta_bez_pk():
    words = [{"w": "traumu.", "s": 0.0, "e": 0.5, "p": 0.9, "pk": 0.3},
             {"w": "prije", "s": 0.55, "e": 0.9, "p": 0.9}]
    out, n = common.makni_lazne_tocke(words)
    assert n == 1 and out[0]["w"] == "traumu" and "pk" not in out[0]
    assert words[0]["pk"] == 0.3                         # ulaz se ne mijenja


def test_nastavak_nosi_pk_zadnjeg_dijela():
    words = [{"w": "SAD", "s": 0.0, "e": 0.3, "p": 0.9, "pk": 0.2}, {"w": "-a.", "s": 0.3, "e": 0.5, "p": 0.8, "pk": 0.7}]
    out = common.spoji_nastavke(words)
    assert len(out) == 1 and out[0]["w"] == "SAD-a." and out[0]["pk"] == 0.7
    out = common.spoji_nastavke([{"w": "10", "s": 0.0, "e": 0.3, "pk": 0.2}, {"w": ".000", "s": 0.3, "e": 0.5}])
    assert out[0]["w"] == "10.000" and "pk" not in out[0]


def test_paket_nosi_pk(tmp_path):
    rad = tmp_path / "rad" / "r1"
    (rad / "projekt").mkdir(parents=True)
    (rad / "referenca.json").write_text(json.dumps({"recenice": []}), encoding="utf-8")
    words = [{"w": "Dobar", "s": 0.0, "e": 0.3, "p": 0.9}, {"w": "dan.", "s": 0.3, "e": 0.6, "p": 0.8, "pk": 0.55}]
    (rad / "projekt" / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    M.izvoz([rad], tmp_path / "p.json.gz")
    sirovo = json.loads(gzip.decompress((tmp_path / "p.json.gz").read_bytes()))
    assert sirovo["r1"]["words"] == [["Dobar", 0.0, 0.3, 0.9], ["dan.", 0.3, 0.6, 0.8, 0.55]]
    r = M.uvoz(tmp_path / "p.json.gz", tmp_path / "uvoz")[0]
    back = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert back == words


def test_stari_paket_bez_pk():
    """Paketi prije M23.4b3a (4 stupca) uvezu se kao i prije."""
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        r = M.uvoz(ROOT / "tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz", Path(t))[0]
        w = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert len(w) == 3243 and all("pk" not in x for x in w)


# --- pravilo: točka iza prijedloga ili veznika nije kraj rečenice ---------------------------------------------

import sadrzaj  # noqa: E402
import tocke_buka  # noqa: E402

BUKA = ROOT / "tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz"
TISINA = ROOT / "tests/fixtures/isjecci_sabor/paket_sabor.json.gz"


def _w(*toks, stanka=0.1):
    out, t = [], 0.0
    for x in toks:
        out.append({"w": x, "s": round(t, 2), "e": round(t + 0.3, 2)})
        t += 0.3 + stanka
    return out


def test_lazna_po_rijeci():
    assert all(sadrzaj.lazna_po_rijeci(x) for x in ("na.", "između.", "Na.", "i.”", "temeljem.", "jer."))
    assert not any(sadrzaj.lazna_po_rijeci(x) for x in ("na?", "i...", "posao.", "Da.", "je.", "protiv.", "prije.",
                                                         "iza.", "na"))


def test_kraj_recenice_iza_prijedloga(monkeypatch):
    w = _w("Gubi", "pravo", "na.", "Na", "raspravu", "gospodin", "Borić.", "Hvala.")
    assert not sadrzaj.kraj_recenice(w, 2)
    assert sadrzaj.kraj_recenice(w, 6) and sadrzaj.kraj_recenice(w, 7)
    # i uz dugu stanku: rečenica ne završava s „na"
    assert not sadrzaj.kraj_recenice(_w("pravo", "na.", "Na", "raspravu.", stanka=1.2), 1)
    # kraj transkripta je uvijek kraj
    assert sadrzaj.kraj_recenice(_w("pravo", "na."), 1)
    monkeypatch.setenv("SHOFE_TOCKA_RIJEC", "0")
    assert sadrzaj.kraj_recenice(w, 2)


def test_granice_isjecka_preko_lazne_tocke():
    """sentence_bounds ne staje na „između." — isječak ne počinje „Vlade Republike Hrvatske …"."""
    w = _w("Zakonom", "se", "potvrđuje", "ugovor", "između.", "Vlade", "Republike", "Hrvatske", "i", "Poljske.")
    assert sadrzaj.sentence_bounds(w, 6, 6) == (0, 9)


def test_sabor_u_buci_tri_lazne_manje():
    """Paket M23.1 (Sabor + buka auta 10 dB): lažnih krajeva rečenice 32 → 29, pravih isto 103; bez tema po
    pravilima 3 → 4 / 10, s temama 6 / 10 (od 0.99.78, tema kao tvrda granica M23.4b3c: 7 / 10 s pravilom i bez);
    snimka bez buke i VoxPopuli bez promjene."""
    z = tocke_buka.predlozi(BUKA)["sabor_buka10"]
    assert z["bez"]["tocke"] == {"tocnih": 103, "laznih": 32}
    assert z["s_pravilom"]["tocke"] == {"tocnih": 103, "laznih": 29}
    assert (z["bez"]["bez_tema"]["objavljivo"], z["s_pravilom"]["bez_tema"]["objavljivo"]) == (3, 4)
    assert (z["bez"]["s_temama"]["objavljivo"], z["s_pravilom"]["s_temama"]["objavljivo"]) == (7, 7)
    t = tocke_buka.predlozi(TISINA)["sabor"]
    assert t["bez"]["tocke"] == t["s_pravilom"]["tocke"] == {"tocnih": 90, "laznih": 11}
    assert [t[k][v]["objavljivo"] for k in ("bez", "s_pravilom") for v in ("bez_tema", "s_temama")] == [4, 9, 4, 9]


def test_pk_ne_razdvaja_lazne_od_pravih():
    """Pravi Parakeet (runovi M23.4b3a): u buci je model siguran u lažnu točku kao u pravu (medijan 0,98 / 0,999);
    svaki prag pk koji makne više od jedne lažne izgubi barem toliko pravih (i bez buke, i na VoxPopuli) → pravilo
    po pk nije u proizvodu."""
    d = json.loads((ROOT / "tests/fixtures/isjecci_sabor_buka/tocke_pk_m23_4b3a.json").read_text(encoding="utf-8"))
    assert set(d["radovi"]) == {"sabor_buka10", "sabor", "g1"}
    b = [{"pk": pk, "pauza": pa, "prava": pr} for pk, pa, pr in d["radovi"]["sabor_buka10"]]
    assert (sum(t["prava"] for t in b), sum(not t["prava"] for t in b)) == (103, 32)
    r = tocke_buka.razdvajanje(b)
    assert r["pk_lazne"]["medijan"] >= 0.95 and r["pk_prave"]["medijan"] >= 0.95
    for ime, tt in d["radovi"].items():
        r = tocke_buka.razdvajanje([{"pk": pk, "pauza": pa, "prava": pr} for pk, pa, pr in tt])
        for red in r["pragovi"]:
            assert red["pravih_izgubljeno"] + 1 >= red["laznih_maknuto"], (ime, red)


def test_kraj_recenice_bez_pk_ovisnosti():
    """Pravilo ne gleda pk: ista riječ s pk ili bez njega daje isti kraj rečenice."""
    w = _w("Dobar", "dan.", "Kako", "ste?")
    w2 = [dict(x, pk=0.1) if x["w"].endswith(".") else x for x in w]
    assert [sadrzaj.kraj_recenice(w, i) for i in range(4)] == [sadrzaj.kraj_recenice(w2, i) for i in range(4)]
