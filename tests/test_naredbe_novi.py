"""M16.1b2: naredbe po sadržaju Markovim riječima na NOVOM skupu reelova (pokusaji.yml sjeme 53, PR #175) — skup
napisan i `slobodno` odlučen prije agenata; četiri zasebna agenta (Opus, Sonnet) sa skillom 0.99.16 spremljena u
tests/fixtures/naredbe/agent_m16c_*.json.gz. Uz to: uzimanje koje plan.py nije prepoznao kao ponovljeno (u videu
dvaput) u ocjeni, napomena „usred rečenice" prema susjedu u videu i `uredi.py … | head` bez prekida.
Bez interneta i bez whispera (plan.py, uredi.py i render.build_cuts su pravi)."""
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402

FIX = TESTS / "fixtures" / "naredbe"
PAKET = FIX / "paket_pokusaji175.json.gz"
NAREDBE = FIX / "naredbe_novi.json"
AGENTI = ["opus1", "opus2", "sonnet1", "sonnet2"]
ENV = dict(os.environ, PYTHONUTF8="1")


@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(PAKET, tmp_path_factory.mktemp("rad_m16c"))


@pytest.fixture(scope="module")
def radovi16(tmp_path_factory):
    """Isti reelovi s planom koji su agenti dobili (plan.py 0.99.16, spremljen u agent_m16c_*: `prije`) — u njemu je
    rečenica o Crvenoj armiji još dvaput (M16.1c je to popravio u plan.py)."""
    out = mn._radovi(PAKET, tmp_path_factory.mktemp("rad_m16c_0_99_16"))
    prije = mn.ucitaj_spremljeno(FIX / "agent_m16c_opus1.json.gz")["prije"]
    for k, r in out.items():
        (r / "projekt" / "edit.json").write_text(json.dumps(prije[k], ensure_ascii=False), encoding="utf-8")
    return out


@pytest.fixture(scope="module")
def nar():
    return mn._naredbe_dat(NAREDBE)


def _ref(radovi, reel):
    return json.loads((radovi[reel] / "referenca.json").read_text(encoding="utf-8"))


def _prije(radovi, reel):
    r = radovi[reel]
    ref = _ref(radovi, reel)
    words = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    edit = json.loads((r / "projekt" / "edit.json").read_text(encoding="utf-8"))
    return ref, mp.zadrzani_rasponi(words, edit, ref["trajanje"])


def _bez(rasponi, a, b):
    out = []
    for x, y in rasponi:
        if y <= a or x >= b:
            out.append((x, y))
            continue
        if x < a:
            out.append((x, a))
        if y > b:
            out.append((b, y))
    return out


def _samo(rasponi, dijelovi):
    out = []
    for x, y in rasponi:
        for a, b in dijelovi:
            if min(y, b) > max(x, a):
                out.append((max(x, a), min(y, b)))
    return sorted(out)


# --- paket i skup naredbi ---------------------------------------------------------------------------------------

def test_paket_novi_reelovi(radovi):
    assert not mn.je_paket_govora(PAKET)
    sjeme = {k: _ref(radovi, k)["sjeme"] for k in radovi}
    assert sjeme == {"isto_reel1": 30, "reel_reel1": 54, "reel_reel2": 55, "reel_reel3": 56, "reel_reel4": 57}
    stari = json.loads(gzip.decompress((FIX / "paket_pokusaji170.json.gz").read_bytes()).decode("utf-8"))
    assert {d["referenca"]["sjeme"] for k, d in stari.items() if k.startswith("reel_")}.isdisjoint({54, 55, 56, 57})


def test_skup_naredbi(radovi, nar):
    assert [n["id"] for n in nar] == [f"r{i:02d}" for i in range(1, 36)]
    vrste = {n["vrsta"] for n in nar}
    assert vrste == {"tema", "parafraza", "mjesto", "dio", "dvije", "zadrzi", "ponovljeno"}
    stari = {n["tekst"] for n in mn._naredbe_dat(FIX / "naredbe_marko.json")}
    for n in nar:
        assert n["tekst"] not in stari or n["vrsta"] == "mjesto"  # „zadnje dvije rečenice" je ista riječima
        misli = {r["misao"] for r in _ref(radovi, n["reel"])["recenice"]}
        assert set(n["misli"]) <= misli and n["naredba"] in ("makni", "zadrzi")
        assert not n.get("slobodno")  # odlučeno unaprijed: nijedna nema dva razumna čitanja


def test_plan_ostavio_ponovljenu_recenicu(radovi16):
    """reel2, misao 10: plan.py 0.99.16 nije prepoznao ponovljeni pokušaj — oba uzimanja su u videu (zato r14)."""
    ref, prije = _prije(radovi16, "reel_reel2")
    u = [x for x in ref["uzimanja"] if x["misao"] == 10]
    assert {x["uloga"] for x in u} == {"pokusaj", "zadrzi"}
    assert all(mn._udio(x, prije) > 0.9 for x in u)


# --- ocjena s uzimanjem u videu ---------------------------------------------------------------------------------

def test_makni_prvu_od_dvije(radovi16):
    ref, prije = _prije(radovi16, "reel_reel2")
    cmd = {"naredba": "makni", "misli": [10], "uloga": "pokusaj"}
    pok, zad = [next(x for x in ref["uzimanja"] if x["misao"] == 10 and x["uloga"] == u) for u in ("pokusaj", "zadrzi")]
    assert mn.ocijeni(ref, cmd, prije, _bez(prije, pok["s"] - 0.2, pok["e"] + 0.05))["pogodjeno"]
    obje = mn.ocijeni(ref, cmd, prije, _bez(prije, pok["s"] - 0.2, zad["e"] + 0.1))
    assert obje["razlozi"] == ["susjed_okrnjen"]
    druga = mn.ocijeni(ref, cmd, prije, _bez(prije, zad["s"] - 0.05, zad["e"] + 0.1))
    assert set(druga["razlozi"]) == {"cilj_ostao", "susjed_okrnjen"}


def test_makni_recenicu_koja_je_dvaput(radovi16):
    """Bez `uloga`: „makni rečenicu o Crvenoj armiji" — moraju otići obje kopije."""
    ref, prije = _prije(radovi16, "reel_reel2")
    cmd = {"naredba": "makni", "misli": [10]}
    zad = next(x for x in ref["uzimanja"] if x["misao"] == 10 and x["uloga"] == "zadrzi")
    assert mn.ocijeni(ref, cmd, prije, _bez(prije, zad["s"] - 0.05, zad["e"] + 0.1))["razlozi"] == ["cilj_ostao"]
    pok = next(x for x in ref["uzimanja"] if x["misao"] == 10 and x["uloga"] == "pokusaj")
    assert mn.ocijeni(ref, cmd, prije, _bez(prije, pok["s"] - 0.2, zad["e"] + 0.1))["pogodjeno"]


def test_zadrzi_samo_bez_kopije_u_videu(radovi16):
    ref, prije = _prije(radovi16, "reel_reel2")
    cmd = {"naredba": "zadrzi", "misli": [3, 4, 5]}
    u = [x for x in ref["uzimanja"] if x["misao"] in (3, 4, 5) and x["uloga"] == "zadrzi"]
    dio = (u[0]["s"] - 0.1, u[-1]["e"] + 0.1)
    assert mn.ocijeni(ref, cmd, prije, _samo(prije, [dio]))["pogodjeno"]
    pok = next(x for x in ref["uzimanja"] if x["misao"] == 10 and x["uloga"] == "pokusaj")
    s_kopijom = mn.ocijeni(ref, cmd, prije, _samo(prije, [dio, (pok["s"], pok["e"])]))
    assert s_kopijom["razlozi"] == ["drugo_ostalo"]


def test_savrseni_citatelj(radovi16, nar, tmp_path):
    izbor = [n for n in nar if n["id"] in ("r06", "r12", r"r14", "r16", "r20", "r34")]
    sp = mn.savrseni_citatelj(radovi16, izbor, tmp_path / "sav")
    rez = mn.ocijeni_agenta(radovi16, izbor, sp)
    assert [r["id"] for r in rez if not r["pogodjeno"]] == []


# --- spremljeni agenti -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("strogo", [False, True])
def test_agenti_novi_skup(radovi, nar, strogo):
    for ime in AGENTI:
        rez = mn.ocijeni_agenta(radovi, nar, mn.ucitaj_spremljeno(FIX / f"agent_m16c_{ime}.json.gz"), strogo)
        ok = sum(r["pogodjeno"] for r in rez)
        assert ok / len(rez) >= mn.CILJ, (ime, [(r["id"], r["razlozi"]) for r in rez if not r["pogodjeno"]])
        assert ok == 35, ime  # izmjereno 0.99.16: 35 / 35 kod sva četiri
        r14 = next(r for r in rez if r["id"] == "r14")
        assert r14["pogodjeno"] and r14["cilj_ostalo"] == [0.0]


def test_spremljeni_odgovori():
    for ime in AGENTI:
        d = mn.ucitaj_spremljeno(FIX / f"agent_m16c_{ime}.json.gz")
        assert sorted(d["mape"]) == [f"r{i:02d}" for i in range(1, 36)]
        assert "r35" in d["odgovori"]


# --- napomena „usred rečenice" prema susjedu u videu --------------------------------------------------------------

def _w(t, s, e):
    return {"w": t, "s": s, "e": e}


def test_edge_notes_susjed_u_videu():
    import sadrzaj
    words = [_w("kraj.", 0.0, 0.5), _w("Ovo", 1.0, 1.2), _w("otkriće", 1.2, 1.6), _w("također", 1.6, 2.0),
             _w("Ovo", 2.3, 2.5), _w("otkriće", 2.5, 2.9), _w("pruža", 2.9, 3.2), _w("uvid.", 3.2, 3.6)]
    sel = [4, 5, 6, 7]
    assert any("počinje" in n for n in sadrzaj.edge_notes(words, sel))           # izvor: „također | Ovo"
    assert sadrzaj.edge_notes(words, sel, red=[0, 4, 5, 6, 7]) == []              # video: „kraj. | Ovo"
    assert any("počinje" in n for n in sadrzaj.edge_notes(words, [6, 7], red=[0, 4, 5, 6, 7]))


def _kopija(radovi, reel, tmp_path):
    proj = tmp_path / reel
    shutil.copytree(radovi[reel] / "projekt", proj)
    return proj


def _uredi(proj, *argv):
    p = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), *argv], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=ENV)
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


def test_bez_lazne_napomene_iza_izbacenog_pokusaja(radovi, tmp_path):
    """r12 / r23 (agenti): ispred odabira je izbačeni pokušaj → prije „počinje usred rečenice (… posvjedočiti | Od)"."""
    p2 = _kopija(radovi, "reel_reel2", tmp_path)
    assert "usred" not in _uredi(p2, "makni", "--od", "Od 1988.", "--do", "ovlašteni birači.", "--proba")
    p3 = _kopija(radovi, "reel_reel3", tmp_path)
    assert "usred" not in _uredi(p3, "makni", "--od", "Ovo otkriće također", "--cijele-recenice", "--proba")
    # prava sredina rečenice i dalje javlja
    out = _uredi(p2, "makni", "--od", "kako bi glasači", "--do", "nema omotnica", "--proba")
    assert "počinje usred rečenice" in out and "završava usred rečenice" in out
    out = _uredi(p2, "zadrzi", "--od", "kako bi glasači", "--do", "ovlašteni birači.", "--proba")
    assert "počinje usred rečenice" in out


# --- `uredi.py … | head` -----------------------------------------------------------------------------------------

def test_zatvoren_izlaz_ne_prekida_naredbu(radovi, tmp_path):
    proj = _kopija(radovi, "reel_reel4", tmp_path)
    prije = (proj / "edit.json").read_text(encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), "makni", "--od", "Olovka je tako",
                          "--cijele-recenice"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
    p.stdout.close()  # čitatelj (head) je otišao prije ispisa
    err = p.stderr.read().decode("utf-8", "replace")
    p.stderr.close()
    assert p.wait(timeout=120) == 0, err
    assert "Traceback" not in err and "BrokenPipe" not in err
    assert (proj / "edit.json").read_text(encoding="utf-8") != prije
    assert (proj / "povijest").exists()


def test_izlaz_bez_prekida_jedinica():
    import common

    class Cijev(io.StringIO):
        def write(self, t):
            raise BrokenPipeError(32, "Broken pipe")

        def fileno(self):
            raise ValueError("nema")

    iz = common._IzlazBezPrekida(Cijev())
    assert iz.write("abc") == 3 and iz.prekinut
    assert iz.write("još") == 3
    iz.flush()

    class Druga(io.StringIO):
        def write(self, t):
            raise OSError(28, "No space left on device")

    with pytest.raises(OSError):
        common._IzlazBezPrekida(Druga()).write("x")
