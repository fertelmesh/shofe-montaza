"""M19.1b4c3: dijagnoza krivih kratkih rečenica „u tuđem odsječku” — koliko ih je u preklopu (posao govornika
riječi u preklopu, M19.2) i koliko ih je bez preklopa podjela (M19.1b4c2) uopće našla."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_govornika as M  # noqa: E402

TUDJI, SVOJ, BEZ = M.UZROCI_KRIVIH[1], M.UZROCI_KRIVIH[2], M.UZROCI_KRIVIH[0]


def _k(s, e, uzrok, preklop):
    return {"s": s, "e": e, "uzrok": uzrok, "preklop": preklop}


def test_preklop_kratkih_po_uzroku():
    popis = [_k(1, 1.5, TUDJI, 0.9), _k(2, 2.5, TUDJI, 0.1), _k(3, 3.5, TUDJI, 0.2), _k(4, 4.5, SVOJ, 0.0),
             _k(5, 5.5, BEZ, None)]
    out = M.preklop_kratkih(popis)
    assert out == {BEZ: [1, 0], TUDJI: [3, 2], SVOJ: [1, 0]}   # 0,2 = na pragu → u preklopu
    assert M.preklop_kratkih(popis, prag_preklopa=0.5)[TUDJI] == [3, 1]


def test_podjela_kratkih_bez_preklopa():
    popis = [_k(5.0, 5.8, TUDJI, 0.0), _k(9.0, 9.5, TUDJI, 0.6), _k(20.0, 20.6, TUDJI, 0.05)]
    kand = [[4.9, 5.7, 0, 1, 0.12, True], [9.0, 9.5, 0, 1, 0.2, True]]
    pk = M.podjela_kratkih(popis, kand)
    assert pk == {"u_tudjem": 3, "nadeno": 2, "prihvaceno": 2,
                  "u_tudjem_bez_preklopa": 2, "nadeno_bez_preklopa": 1, "prihvaceno_bez_preklopa": 1}


def _ref_gov():
    # dva govornika; B kratko kaže „da” (0,5 s) usred A-ova odsječka — jednom preko A-a, jednom u A-ovoj pauzi
    rec = [{"s": 0.0, "e": 9.0, "govornik": "A", "preklop": 0.06},
           {"s": 3.0, "e": 3.5, "govornik": "B", "preklop": 1.0},
           {"s": 9.2, "e": 9.7, "govornik": "B", "preklop": 0.0},
           {"s": 10.0, "e": 20.0, "govornik": "A", "preklop": 0.0},
           {"s": 21.0, "e": 30.0, "govornik": "B", "preklop": 0.0}]
    gov = {"govornici": ["G0", "G1"],
           "odsjecci": [{"od": 0.0, "do": 20.0, "govornik": "G0"}, {"od": 21.0, "do": 30.0, "govornik": "G1"}],
           "grupiranje": {"podjela": {"komada": 0, "s": 0, "u_preklopu": 0, "odbijeno": 1, "kandidata": 1,
                                      "kandidati": [[9.1, 9.7, 0, 1, 0.02, False]]}}}
    return {"recenice": rec, "trajanje": 30.0}, gov


def test_ocijeni_dijagnoza_u_tudjem():
    ref, gov = _ref_gov()
    o = M.ocijeni(ref, gov)
    assert o["kratke_uzroci"][TUDJI] == 2
    assert o["kratke_preklop"][TUDJI] == [2, 1]
    pk = o["podjela_kratkih"]
    assert pk["u_tudjem_bez_preklopa"] == 1 and pk["nadeno_bez_preklopa"] == 1 and pk["prihvaceno_bez_preklopa"] == 0
    assert M._tudji_odsjecak(o) == "1 / 2 · 1 / 1"


def test_ocijeni_bez_oznake_preklopa():
    """VoxPopuli: bez `preklop` u rečenicama nema ni dijagnoze preklopa."""
    ref, gov = _ref_gov()
    for r in ref["recenice"]:
        r.pop("preklop")
    o = M.ocijeni(ref, gov)
    assert "kratke_preklop" not in o
    assert M._tudji_odsjecak(o).startswith("— · 0 / ")


def test_tablica_nacina_stupac():
    ref, gov = _ref_gov()
    o = M.ocijeni(ref, gov)
    o["broj"] = "zadan"
    t = M.tablica_nacina([{"ime": "EN2002a_buka10", "rezultati": [o]},
                          {"ime": "EN2002a_buka10", "nacin": "podjela_niski", "rezultati": [o]}])
    assert "u tuđem: u preklopu · podjela našla (bez preklopa)" in t.splitlines()[0]
    assert "| 1 / 2 · 1 / 1 |" in t


def test_workflow_dijagnoza():
    yml = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "M19.1b4c3" in yml
