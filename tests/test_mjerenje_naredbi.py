"""M10.2a: mjerenje naredbi po sadržaju (tests/mjerenje_naredbi.py) — bez interneta i bez whispera.

Lažni FLEURS i lažni transcribe iz test_pokusaji.py (riječi iz reference raspoređene po uzimanju); plan.py, uredi.py i
render.build_cuts su pravi."""
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mj  # noqa: E402
from test_pokusaji import lazni_fleurs, lazni_transcribe, reelovi  # noqa: E402,F401


@pytest.fixture(scope="module")
def rad(reelovi, tmp_path_factory):
    out, _ = reelovi
    rad = tmp_path_factory.mktemp("rad_naredbe")
    for n in (1, 2):
        mj.mjeri(out / f"reel{n}", rad / f"reel{n}", transkribiraj=lazni_transcribe, ispis=lambda *a, **k: None)
    return rad


@pytest.fixture(scope="module")
def izmjereno(rad):
    return [mn.mjeri_rad(rad / f"reel{n}", po_vrsti=2, ispis=lambda *a, **k: None) for n in (1, 2)]


def test_naredbe_razlicite_misli_i_sve_vrste():
    ref = {"sjeme": 3, "recenice": [{"misao": k, "t": f"Rečenica broj {k}."} for k in range(1, 15)]}
    ref["recenice"][4]["t"] = "Prva rečenica. Druga rečenica."
    cmds = mn.naredbe(ref, po_vrsti=2)
    assert {c["vrsta"] for c in cmds} == set(mn.VRSTE)
    misli = [k for c in cmds for k in c["misli"]]
    assert len(misli) == len(set(misli)), "svaka misao najviše u jednoj naredbi"
    for c in cmds:
        assert len(c["misli"]) == mn.VRSTE[c["vrsta"]][1]
        assert c["misli"] == list(range(c["misli"][0], c["misli"][0] + len(c["misli"]))), "uzastopne misli"
        if c["vrsta"] == "makni_cijele":
            assert c["misli"] != [5], "„makni rečenicu“ s --cijele-recenice samo za misao od jedne rečenice"
    assert mn.naredbe(ref, po_vrsti=2) == cmds, "isto sjeme → iste naredbe"


def test_jedna_recenica():
    assert mn.jedna_recenica("Koze su pripitomljene prije otprilike 10.000 godina.")
    assert mn.jedna_recenica("„Zemlja tisuću jezera“ ima i tisuće otoka.")
    assert not mn.jedna_recenica("Apia je glavni grad Samoe. Nalazi se na otoku Upolu.")
    assert not mn.jedna_recenica("Je li to istina? Jest.")


def test_citati_doslovno_iz_transkripta():
    words = [{"w": t, "s": i, "e": i + 0.5} for i, t in enumerate("Nakon nesreće Gibson je prevezan u bolnicu, no ubrzo je umro.".split())]
    idx = list(range(len(words)))
    od, do, cijele = mn.citati({"vrsta": "makni_recenicu"}, words, idx)
    assert (od, do, cijele) == ("Nakon nesreće Gibson je", "ubrzo je umro.", False)
    od, do, cijele = mn.citati({"vrsta": "makni_cijele"}, words, idx)
    assert cijele and do is None and len(od.split()) == mn.SREDINA and od in " ".join(w["w"] for w in words)
    # kratka misao: samo --od
    assert mn.citati({"vrsta": "makni_recenicu"}, words, idx[:3]) == ("Nakon nesreće Gibson", None, False)


def test_ocjena():
    ref = {"uzimanja": [
        {"s": 0, "e": 2, "misao": 1, "uloga": "zadrzi"},
        {"s": 2.5, "e": 3.5, "misao": 2, "uloga": "pokusaj"},
        {"s": 4, "e": 6, "misao": 2, "uloga": "zadrzi"},
        {"s": 7, "e": 9, "misao": 3, "uloga": "zadrzi"}]}
    prije = [(0, 2), (4, 6), (7, 9)]  # pokušaj je plan.py već izbacio
    makni = {"naredba": "makni", "misli": [2]}
    assert mn.ocijeni(ref, makni, prije, [(0, 2), (7, 9)])["pogodjeno"]
    o = mn.ocijeni(ref, makni, prije, [(0, 2), (5.5, 6), (7, 9)])          # rub cilja ostao (25 %)
    assert o["pogodjeno"]
    o = mn.ocijeni(ref, makni, prije, [(0, 2), (5, 6), (7, 9)])            # pola cilja ostalo
    assert o["razlozi"] == ["cilj_ostao"]
    o = mn.ocijeni(ref, makni, prije, [(0, 1.5), (7, 9)])                  # susjed izgubio 25 %
    assert o["razlozi"] == ["susjed_okrnjen"]
    zadrzi = {"naredba": "zadrzi", "misli": [2, 3]}
    assert mn.ocijeni(ref, zadrzi, prije, [(4, 6), (7, 9)])["pogodjeno"]
    o = mn.ocijeni(ref, zadrzi, prije, [(2.5, 6), (7, 9)])                 # „zadrži" vratio izbačeni pokušaj
    assert o["razlozi"] == ["vracen_pokusaj"] and o["vraceno_pokusaja"] == 1
    o = mn.ocijeni(ref, zadrzi, prije, [(0, 2), (4, 6), (7, 9)])
    assert o["razlozi"] == ["drugo_ostalo"]
    o = mn.ocijeni(ref, zadrzi, prije, [(4, 5), (7, 9)])
    assert o["razlozi"] == ["cilj_okrnjen"]


def test_mjerenje_kroz_pravi_uredi(rad, izmjereno):
    for z in izmjereno:
        assert (rad / z["ime"] / "naredbe_mjerenje.json").exists()
        assert z["naredbi"] >= 4
        assert {r["vrsta"] for r in z["naredbe"]} >= {"makni_recenicu", "makni_dio"}
        for r in z["naredbe"]:
            assert "greska" not in r, r
            # s točnim transkriptom jedna rečenica uvijek pogodi; poznati promašaji (M10.2a, popravak M10.2b/c):
            # --do citat koji se ponavlja u izbačenom pokušaju (kraj padne u pokušaj) i „zadrži" vraća pokušaje
            if r["vrsta"] in ("makni_recenicu", "makni_cijele"):
                assert r["pogodjeno"], r
            assert set(r["razlozi"]) <= {"vracen_pokusaj", "cilj_okrnjen", "cilj_ostao"}, r
    # edit.json je nakon mjerenja isti kao prije (svaka naredba kreće od plana)
    for n in (1, 2):
        e = json.loads((rad / f"reel{n}" / "projekt" / "edit.json").read_text(encoding="utf-8"))
        assert "izrezi" not in e
        assert not (rad / f"reel{n}" / "projekt" / "povijest").exists()


def test_pojava_kad_se_citat_ponavlja(rad):
    """Pokušaj ima iste prve riječi kao ponovno uzimanje → citat se pojavljuje dvaput; „Claude" bira onu koja
    počinje na ciljnoj riječi (u videu)."""
    nadjeno = 0
    for n in (1, 2):
        proj = rad / f"reel{n}" / "projekt"
        words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
        edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
        ref = json.loads((rad / f"reel{n}" / "referenca.json").read_text(encoding="utf-8"))
        rasponi = mj.zadrzani_rasponi(words, edit, ref["trajanje"])
        for k in sorted({u["misao"] for u in ref["uzimanja"] if u["uloga"] == "pokusaj"}):
            idx = mn.ciljne_rijeci(ref, words, rasponi, [k])
            if not idx:
                continue
            od = " ".join(words[i]["w"] for i in idx[:2])
            p, pojava = mn.pojava(words, edit, od, None, idx[0])
            assert p and p >= 2 and pojava == p, (k, od)
            nadjeno += 1
    assert nadjeno


def test_tablica_i_main(rad, izmjereno, tmp_path):
    t = mn.tablica(izmjereno)
    assert "M10.2a" in t and "| reel1 |" in t and "makni rečenicu o …" in t
    out = tmp_path / "n.json"
    assert mn.main(["tablica", str(rad / "reel1"), str(rad / "reel2")]) == 0
    assert mn.main(["mjeri", str(rad / "reel1"), "--po-vrsti", "1", "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))[0]["ime"] == "reel1"


def test_workflow():
    y = (TESTS.parent / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    for s in ("mjerenje_naredbi.py mjeri", "shofe-montaza/scripts/uredi.py", "shofe-montaza/scripts/sadrzaj.py",
              "tests/mjerenje_naredbi.py", "naredbe_mjerenje.json"):
        assert s in y, s
