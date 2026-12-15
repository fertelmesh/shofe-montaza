"""M19.2c1: zašto je titl po govorniku s pravim prepoznavanjem miješan (mjerenje_govornika.py) — bez modela."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import mjerenje_govornika as mg  # noqa: E402


def _w(t, s, e, ref, g, i, par=0):
    return {"t": t, "w": t, "s": s, "e": e, "_ref": ref, "g": g, "_i": i, "_par": par}


def _niz(rijeci):
    return [_w(t, s, e, ref, g, i, par) for i, (t, s, e, ref, g, par) in enumerate(rijeci)]


def test_kriv_govornik_u_preklopu_i_bez_njega():
    # A govori, a B-ova riječ „right” dobije A-ova govornika (G1) — jednom u preklopu, jednom bez
    rijeci = [("So", 0.0, 0.3, "A", "G1", 0), ("we", 0.3, 0.5, "A", "G1", 1), ("right", 0.5, 0.8, "B", "G1", 2),
              ("should", 0.8, 1.1, "A", "G1", 3), ("go", 1.1, 1.4, "A", "G1", 4),
              ("Then", 3.0, 3.3, "B", "G2", 5), ("we", 3.3, 3.5, "B", "G2", 6), ("do", 3.5, 3.8, "B", "G2", 7),
              ("it.", 3.8, 4.1, "B", "G2", 8)]
    niz = _niz(rijeci)
    u = mg.razvrstaj_mijesane(niz, preklop=[False, False, True] + [False] * 6)
    assert u["mijesanih"] == 1
    assert u["po_uzroku"]["kriv_u_preklopu"] == 1 and u["rijeci_po_uzroku"]["kriv_u_preklopu"] == 1
    u = mg.razvrstaj_mijesane(niz, preklop=[False] * 9)
    assert u["po_uzroku"]["kriv_odsjecak"] == 1
    # s vremenom iz reference ista riječ dobije G2 (= B) → uzrok je vrijeme riječi u prepoznavanju
    u = mg.razvrstaj_mijesane(niz, preklop=[False] * 9, g_ref_vremena={2: "G2"})
    assert u["po_uzroku"]["kriv_vrijeme"] == 1 and u["po_uzroku"]["kriv_odsjecak"] == 0
    assert u["primjeri"]["kriv_vrijeme"][0].endswith("A: So we | B*: right | A: should go")


def test_bez_para_i_bez_nesigurnih():
    # „bet” prepoznavanja nema para u referenci, nagađan govornik B → titl miješan zbog nesigurnog poravnanja
    rijeci = [("I", 0.0, 0.2, "A", "G1", 0), ("bet", 0.2, 0.5, "B", "G1", None), ("you", 0.5, 0.7, "A", "G1", 2),
              ("know.", 0.7, 1.0, "A", "G1", 3),
              ("Sure", 3.0, 3.3, "B", "G2", 4), ("thing", 3.3, 3.6, "B", "G2", 5), ("now.", 3.6, 3.9, "B", "G2", 6)]
    u = mg.razvrstaj_mijesane(_niz(rijeci))
    assert u["mijesanih"] == 1 and u["po_uzroku"]["bez_para"] == 1
    assert u["jedinica"] == 2 and u["jedinica_bez_nesigurnih"] == 1
    assert u["mijesanih_bez_nesigurnih"] == 0 and u["udio_mijesanih_bez_nesigurnih"] == 0.0


def test_upadica_s_pravim_govornikom():
    # savršene riječi: B kaže „blue” usred A-ove nedovršene rečenice → pravilo upadice ga stavi u A-ov titl
    rijeci = [("I", 0.0, 0.2, "A", "A", 0), ("think", 0.2, 0.5, "A", "A", 1), ("that", 0.5, 0.7, "A", "A", 2),
              ("blue", 0.75, 1.0, "B", "B", 3), ("is", 1.05, 1.2, "A", "A", 4), ("fine.", 1.2, 1.6, "A", "A", 5),
              ("Okay", 3.0, 3.3, "B", "B", 6), ("then", 3.3, 3.6, "B", "B", 7), ("we", 3.6, 3.8, "B", "B", 8),
              ("go.", 3.8, 4.1, "B", "B", 9)]
    u = mg.razvrstaj_mijesane(_niz(rijeci))
    assert u["mijesanih"] == 1 and u["po_uzroku"]["upadica"] == 1


def test_vecina_kriva():
    # G1 je većinom A, ali u ovom titlu G1 nosi dvije B-ove riječi i jednu A-ovu → tuđa je A-ova (pravi govornik)
    rijeci = [("one", 0.0, 0.3, "A", "G1", 0), ("two", 0.3, 0.6, "A", "G1", 1), ("three", 0.6, 0.9, "A", "G1", 2),
              ("four.", 0.9, 1.2, "A", "G1", 3),
              ("red", 3.0, 3.3, "B", "G1", 4), ("blue", 3.3, 3.6, "B", "G1", 5), ("green.", 3.6, 3.9, "A", "G1", 6)]
    u = mg.razvrstaj_mijesane(_niz(rijeci))
    assert u["mijesanih"] == 1 and u["po_uzroku"]["vecina_kriva"] == 1


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


def test_titl_asr_kriv_zbog_vremena_rijeci():
    # A: „So we should go” (do 1,6 s), B: „Right then.” od 2,1 s; prepoznavanje „go” kasni 0,5 s pa uđe u B-ov
    # odsječak — s vremenom iz reference bio bi A-ov
    ref = [_r("So", 0.0, 0.4, "A"), _r("we", 0.4, 0.8, "A"), _r("should", 0.8, 1.2, "A"), _r("go", 1.2, 1.6, "A"),
           _r("Right", 2.1, 2.5, "B"), _r("then.", 2.5, 3.0, "B")]
    asr = [{"w": " " + r["t"], "s": r["s"], "e": r["e"]} for r in ref]
    asr[3] = {"w": " go", "s": 1.7, "e": 2.25}
    segs = [{"od": 0.0, "do": 1.65, "govornik": "G1"}, {"od": 1.9, "do": 3.0, "govornik": "G2"}]
    t = mg.titl_asr(ref, asr, segs)
    um = t["uzroci_mijesanih"]
    assert set(um) == {"sa", "savrseni_odsjecci", "savrsene_rijeci"}
    assert um["sa"]["mijesanih"] == 1 and um["sa"]["po_uzroku"]["kriv_vrijeme"] == 1
    assert um["savrsene_rijeci"]["mijesanih"] == 0
    zapis = {"ime": "EN2002a", "titl": t}
    tab = mg.tablica_uzroka([zapis])
    assert "| EN2002a | stvarni | " in tab and "savršene riječi" in tab
    assert "kriv: vrijeme" in tab.splitlines()[0]
    assert "kriv: vrijeme 1" in mg.redak_uzroka(um["sa"])
    assert any("EN2002a [sa] kriv: vrijeme" in p for p in mg.primjeri_uzroka([zapis]))


def test_asr_tablica_ispise_uzroke(tmp_path, capsys):
    ref = [_r("So", 0.0, 0.4, "A"), _r("we", 0.4, 0.8, "A"), _r("should", 0.8, 1.2, "A"), _r("go", 1.2, 1.6, "A"),
           _r("Right", 2.1, 2.5, "B"), _r("then.", 2.5, 3.0, "B")]
    asr = [{"w": " " + r["t"], "s": r["s"], "e": r["e"]} for r in ref]
    asr[3] = {"w": " go", "s": 1.7, "e": 2.25}
    segs = [{"od": 0.0, "do": 1.65, "govornik": "G1"}, {"od": 1.9, "do": 3.0, "govornik": "G2"}]
    rad = tmp_path / "EN2002a"
    rad.mkdir()
    zapis = {"ime": "EN2002a", "varijanta": None, "model": "x", "titl": mg.titl_asr(ref, asr, segs), "gubitak": None}
    (rad / "titl_asr.json").write_text(json.dumps(zapis, ensure_ascii=False), encoding="utf-8")
    assert mg.main(["asr-tablica", str(rad)]) == 0
    out = capsys.readouterr().out
    assert "Zašto je titl prepoznavanja miješan" in out
    assert "EN2002a [sa] kriv: vrijeme" in out
