"""M23.3: titl isječaka iz epizode iz auta nakon Claudeova koraka 7 (tests/titl_isjecaka.py)."""
import json
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import titl_isjecaka as ti  # noqa: E402

FIX = HERE / "fixtures" / "isjecci_sabor_buka"
T = FIX / "titl_m23_3"
OCJENE = [FIX / "ocjene_sabor_buka_opus1.json", FIX / "ocjene_sabor_buka_opus2.json"]


def _skup(ime):
    return ti.load(T / f"skup_{ime}.json")


def _isp(ime):
    return {f"opus{k}": ti.load(T / f"ispravci_{ime}_opus{k}.json") for k in (1, 2)}


@pytest.fixture(scope="module")
def rez():
    out = {}
    for ime in ("buka", "tisina"):
        out[ime] = ti.ocijeni(_skup(ime), _isp(ime))
    return out


# --- izbor isječaka ---------------------------------------------------------------------------------------

def test_izaberi_isti_trenutak_jednom():
    a = {"ime": "a", "isjecci": [
        {"id": "K1", "od": 10.0, "do": 40.0, "ocjena": 8},
        {"id": "K2", "od": 100.0, "do": 130.0, "ocjena": 6},          # ispod 7
        {"id": "K3", "od": 200.0, "do": 230.0, "ocjena": 9, "status": "odbacen"}]}
    b = {"ime": "b", "isjecci": [
        {"id": "K7", "od": 12.0, "do": 41.0, "ocjena": 9, "izrezi": [{"od": 20, "do": 22}]},   # isti kao a:K1
        {"id": "K8", "od": 300.0, "do": 330.0, "ocjena": 7}]}
    isj = ti.izaberi([a, b])
    assert [c["id"] for c in isj] == ["A1", "A2"]
    assert [c["izvor"] for c in isj] == ["a:K1", "b:K8"]         # prvi agent ima prednost
    assert isj[0]["izrezi"] == []


def test_izaberi_pravi_agenti():
    isj = ti.izaberi([ti.load(f) for f in OCJENE])
    # 7 + 7 isječaka ≥ 7, isti trenuci jednom → 8
    assert len(isj) == 8
    assert [c["id"] for c in isj] == [f"A{k}" for k in range(1, 9)]
    assert all(isj[k]["od"] < isj[k + 1]["od"] for k in range(7))
    assert sum(c["izvor"].startswith("sabor_buka_opus2") for c in isj) == 1      # samo Dalić (K3)


def test_poravnaj_granice_na_drugi_transkript():
    words = [{"w": "a", "s": 0.0, "e": 0.4}, {"w": "b", "s": 0.5, "e": 0.9}, {"w": "c", "s": 1.0, "e": 1.4},
             {"w": "d", "s": 1.6, "e": 2.0}]
    assert ti.poravnaj_granice({"od": 0.55, "do": 1.3}, words) == (1, 2)
    assert ti.poravnaj_granice({"od": 5.0, "do": 6.0}, words) == (None, None)


def test_trajanje_s_izrezima():
    assert ti.trajanje_s({"od": 10.0, "do": 40.0, "izrezi": [{"od": 20, "do": 25}, {"od": 38, "do": 50}]}) == 23.0


# --- titl kao render ----------------------------------------------------------------------------------------

def test_titl_isti_kao_spremljen():
    for ime in ("buka", "tisina"):
        s = _skup(ime)
        for c in s["isjecci"].values():
            assert ti.titl(c, None, s["postavke"]) == c["titl"]


def test_titl_samo_unutar_isjecka():
    """Prvi redak isječka A2 počinje riječima prije isječka („… Slavonija u pitanju i mnoge druge regije.”) —
    u titl ne idu; zadnji redak ima riječi iza („Njegdje podaci …”) — ni one."""
    s = _skup("buka")
    c = s["isjecci"]["A2"]
    assert c["titl"].startswith("Istina nije krivo ministarstvo")
    assert "regije" not in c["titl"] and "podaci" not in c["titl"]
    assert "regije" in c["transcript_txt"] and "podaci" in c["transcript_txt"]


def test_ispravak_ulazi_u_titl():
    s = _skup("buka")
    c = s["isjecci"]["A4"]
    seg = next(x for x in c["odsjecci"] if "četriak" in x["tekst"])
    novo = seg["tekst"].replace("četriak", "četrdesetak")
    t = ti.titl(c, {seg["id"]: novo}, s["postavke"])
    assert "četrdesetak" in t and "četriak" not in t
    assert ti.ocjena_titla(c["referenca"], t)["pogresaka"] < ti.ocjena_titla(c["referenca"], c["titl"])["pogresaka"]


def test_izrez_unutar_isjecka_nije_u_titlu():
    s = _skup("buka")
    c = dict(s["isjecci"]["A4"])
    w = c["words"][c["rijeci"][0] + 5: c["rijeci"][0] + 8]
    c["izrezi"] = [{"od": w[0]["s"] - 0.01, "do": w[-1]["e"] + 0.01}]
    t = ti.titl(c, None, s["postavke"])
    assert len(t.split()) == len(c["titl"].split()) - 3


def test_izbaceni_odsjecak_nije_u_titlu():
    """A3: plan.py je #135 „najmu stana.” označio kao ponovljeni pokušaj (X) — u titlu ga nema (M23.3: lažni
    pokušaj — govornik ponavlja namjerno „… nego o najmu stana. Najam stana je …”)."""
    s = _skup("buka")
    c = s["isjecci"]["A3"]
    assert " X #135" in c["transcript_txt"]
    assert "nego Najam stana" in c["titl"]
    assert "nego o najmu stana. Najam stana" in c["referenca"]


# --- zadatak ---------------------------------------------------------------------------------------------

def test_zadatak_bez_reference_i_bez_buke():
    zb, zt = ti.zadatak(_skup("buka")), ti.zadatak(_skup("tisina"))
    for z, s in ((zb, _skup("buka")), (zt, _skup("tisina"))):
        assert mi.korak7() in "\n".join(l[2:] for l in z.splitlines() if l.startswith("> "))
        assert all(f"## {k} (" in z for k in s["isjecci"])
        assert "buk" not in z.lower() and "auto" not in z.lower().replace("(auto)", "")
        for c in s["isjecci"].values():
            assert c["referenca"] not in z
    # isti tekst zadatka osim redaka transkripta
    glava = lambda z: z.split("## A1")[0]  # noqa: E731
    assert glava(zb) == glava(zt)


# --- rezultat (pravi agenti, M23.3) ---------------------------------------------------------------------------

def test_isti_isjecci_u_buci_i_tisini():
    b, t = _skup("buka")["isjecci"], _skup("tisina")["isjecci"]
    assert list(b) == list(t)
    for k in b:
        assert abs(b[k]["od"] - t[k]["od"]) < 0.5 and abs(b[k]["do"] - t[k]["do"]) < 0.6
    assert sum(b[k]["referenca"] == t[k]["referenca"] for k in b) == 7       # A7: dvije riječi razlike na rubu


def test_rezultat_buka(rez):
    z = {n: ti.zbroj(rez["buka"], n) for n in ("prije", "opus1", "opus2")}
    assert z["prije"]["jednakovrijedno"] == 83 and z["prije"]["do_cilja"] == 0
    assert (z["opus1"]["jednakovrijedno"], z["opus2"]["jednakovrijedno"]) == (55, 53)
    assert 10.5 < z["opus1"]["jed_u_minuti"] < 12 and 10.5 < z["opus2"]["jed_u_minuti"] < 12
    assert z["opus1"]["do_cilja"] == z["opus2"]["do_cilja"] == 2               # cilj ≤ 2: 2 / 8
    assert z["opus1"]["popravila"] > 5 * z["opus1"]["pokvarila"]


def test_rezultat_tisina_i_razlika(rez):
    zt = {n: ti.zbroj(rez["tisina"], n) for n in ("prije", "opus1", "opus2")}
    zb = {n: ti.zbroj(rez["buka"], n) for n in ("prije", "opus1", "opus2")}
    assert zt["prije"]["jednakovrijedno"] == 64
    assert (zt["opus1"]["jednakovrijedno"], zt["opus2"]["jednakovrijedno"]) == (50, 49)
    assert zt["opus1"]["do_cilja"] == zt["opus2"]["do_cilja"] == 0          # ni tišina ne doseže ≤ 2
    # buka prije Claudea ~4 / min više, nakon Claudea ~1 / min više
    assert 3 < zb["prije"]["jed_u_minuti"] - zt["prije"]["jed_u_minuti"] < 5
    for n in ("opus1", "opus2"):
        assert 0 < zb[n]["jed_u_minuti"] - zt[n]["jed_u_minuti"] < 1.5


def test_usporedi_samo_u_buci(rez):
    prije = ti.usporedi(rez["buka"], rez["tisina"], "prije", "prije")
    assert sum(x["samo_u_buci"] for x in prije.values()) == 20
    assert "A7" not in prije                                                     # druga referenca → preskočen
    for n in ("opus1", "opus2"):
        u = ti.usporedi(rez["buka"], rez["tisina"], n, n)
        samo = sum(x["samo_u_buci"] for x in u.values())
        isto = sum(x["isto_u_tisini"] for x in u.values())
        assert 8 <= samo <= 12 and isto > 3 * samo                               # Claude pola krivih iz buke
        assert u["A4"]["samo_u_buci"] == 0                                       # „bezpostavno”, „četriak” popravljeni


def test_pokvareno_je_govornikova_gramatika(rez):
    """Što Claude pokvari: govornikov oblik „u pravilnu gramatiku” („jedan od famoznih povjerenstva” →
    „jedno od famoznih povjerenstava”) — u buci i u tišini."""
    for ime in ("buka", "tisina"):
        p = [x for x in rez[ime]["A5"]["opus1"]["promjene"] if x["pogresaka"] > 0]
        assert any("povjerenstava" in x["u"] and "povjerenstva" in x["iz"] for x in p)


def test_jednakovrijedno_jedna_tisuca():
    assert mi.jednakovrijedno("jedna tisuća devetsto eura") == ["1900", "eura"]
    assert mi.jednakovrijedno("jedan milijun") == ["1000000"]
    assert mi.jednakovrijedno("jedna kuća") == ["jedna", "kuća"]
    assert mi.jednakovrijedno("jedan od tisuću") == ["jedan", "od", "1000"]


def test_cli(tmp_path, capsys):
    ti.main(["zadatak", str(T / "skup_buka.json"), "--izlaz", str(tmp_path / "Z.md")])
    assert "Fix misheard words" in (tmp_path / "Z.md").read_text(encoding="utf-8")
    ti.main(["ocijeni", str(T / "skup_buka.json"), "--ispravci", f"opus1={T / 'ispravci_buka_opus1.json'}",
             "--json", str(tmp_path / "r.json"), "--md", str(tmp_path / "r.md")])
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert r["zbroj"]["opus1"]["jednakovrijedno"] == 55
    assert "≤ 2 po isječku" in (tmp_path / "r.md").read_text(encoding="utf-8")
    capsys.readouterr()


@pytest.mark.parametrize("ime,paket", [("buka", FIX / "paket_sabor_buka10.json.gz"),
                                       ("tisina", HERE / "fixtures" / "isjecci_sabor" / "paket_sabor.json.gz")])
def test_pripremi_iz_paketa_isto(ime, paket):
    """Skup se iz paketa i ocjena agenata složi ponovno isto (plan.py + render na pravom transkriptu)."""
    s = ti.pripremi(paket, OCJENE)
    f = _skup(ime)
    assert list(s["isjecci"]) == list(f["isjecci"])
    bez_broja = lambda x: re.sub(r"#\d+", "#", x)   # noqa: E731
    for k, c in s["isjecci"].items():
        # M23.4a (0.99.75): u A3 „najmu stana.” više nije lažni ponovljeni pokušaj → titl drukčiji, a od A3 dalje
        # jedan odsječak manje (brojevi odsječaka i indeksi `rijeci` pomaknuti; isti tekst)
        for polje in ("od", "do", "referenca"):
            assert c[polje] == f["isjecci"][k][polje], (k, polje)
        if k in ("A1", "A2"):
            assert c["rijeci"] == f["isjecci"][k]["rijeci"]
        if k != "A3":
            assert c["titl"] == f["isjecci"][k]["titl"], k
            assert bez_broja(c["transcript_txt"]) == bez_broja(f["isjecci"][k]["transcript_txt"]), k
    a3 = s["isjecci"]["A3"]
    assert "nego Najam" not in a3["titl"] and "najmu stana. Najam stana je" in a3["titl"]
    assert " X " not in a3["transcript_txt"]


def test_izvor_licenca():
    t = (FIX / "IZVOR.md").read_text(encoding="utf-8")
    assert "M23.3" in t and "titl_m23_3" in t
