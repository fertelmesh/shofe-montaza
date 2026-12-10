"""M16.2a: „zadrži drugi pokušaj" Markovim riječima s pravim Claudeom — rečenica izgovorena dvaput ili triput,
plan.py ostavio zadnje uzimanje, Marko traži drugo („rečenicu o brani sam rekao dvaput — ostavi prvu", „kod
tipkovnice zadrži drugi pokušaj" kad je drugi već u videu). Skup `naredbe_pokusaji.json` (24 naredbe, 8 reelova iz
dva paketa), četiri zasebna agenta sa skillom 0.99.18 u tests/fixtures/naredbe/agent_m16d_*.json.gz.
Uz to: `titlovi.py --recenice` pokazuje tekst gotovog videa (i nakon izreza naredbom).
Bez interneta i bez whispera (plan.py, uredi.py i render.build_cuts su pravi)."""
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
PAKETI = [FIX / "paket_pokusaji170.json.gz", FIX / "paket_pokusaji175.json.gz"]
NAREDBE = FIX / "naredbe_pokusaji.json"
AGENTI = ["opus1", "opus2", "sonnet1", "sonnet2"]
ENV = dict(os.environ, PYTHONUTF8="1")


@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(",".join(str(p) for p in PAKETI), tmp_path_factory.mktemp("rad_m16d"))


@pytest.fixture(scope="module")
def nar():
    return mn._naredbe_dat(NAREDBE)


def _ref(radovi, reel):
    return json.loads((radovi[reel] / "referenca.json").read_text(encoding="utf-8"))


def _words(radovi, reel):
    return json.loads((radovi[reel] / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]


def _edit(radovi, reel):
    return json.loads((radovi[reel] / "projekt" / "edit.json").read_text(encoding="utf-8"))


def test_vise_paketa_kljucevi(radovi):
    """Dva paketa → ključ „<paket>:<reel>“, svaki reel svoja mapa (isti „reel_reel1“ u oba paketa)."""
    assert "pokusaji170:reel_reel1" in radovi and "pokusaji175:reel_reel1" in radovi
    assert radovi["pokusaji170:reel_reel1"] != radovi["pokusaji175:reel_reel1"]
    assert mn.kratko_ime(PAKETI[1]) == "pokusaji175"
    assert {k.split(":")[0] for k in radovi} == {"pokusaji170", "pokusaji175"}


def test_jedan_paket_kljucevi_kao_prije(tmp_path):
    assert "reel_reel1" in mn._radovi(str(PAKETI[1]), tmp_path)


def test_skup_naredbi(radovi, nar):
    assert len(nar) == 24 and len({n["id"] for n in nar}) == 24
    assert all(n["naredba"] == "uzmi" for n in nar)
    vrste = {n["vrsta"] for n in nar}
    assert {"tema", "parafraza", "mjesto", "po_rijecima", "dvije", "bez_promjene"} <= vrste
    for n in nar:
        ref = _ref(radovi, n["reel"])
        words, edit = _words(radovi, n["reel"]), _edit(radovi, n["reel"])
        prije = mp.zadrzani_rasponi(words, edit, ref["trajanje"])
        for m, k in zip(n["misli"], mn._uzmi_lista(n)):
            takes = mn.uzimanja_misli(ref, m)
            assert len(takes) >= 2 and 1 <= k <= len(takes), n["id"]
            u_videu = [i + 1 for i, u in enumerate(takes) if mn._udio(u, prije) > 0.5]
            assert u_videu == [len(takes)], (n["id"], u_videu)  # plan.py ostavio zadnje uzimanje
            # bez_promjene ⇔ traženo uzimanje je već u videu
            assert (k == len(takes)) == bool(n.get("bez_promjene")), n["id"]


def test_savrseni_citatelj(radovi, nar, tmp_path):
    sp = mn.savrseni_citatelj(radovi, nar, tmp_path / "savrseni")
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    assert all(r["pogodjeno"] for r in rez), [(r["id"], r["razlozi"]) for r in rez if not r["pogodjeno"]]


def _spremljeno_iz(radovi, ids, fn, tmp_path):
    """Lažni agent: kopija projekta, fn(mapa, n) radi uredi.py naredbe → {mape: {id: edit.json}}."""
    out = {"mape": {}}
    for n in ids:
        cilj = tmp_path / n["id"]
        shutil.copytree(radovi[n["reel"]] / "projekt", cilj, ignore=shutil.ignore_patterns("povijest*"))
        fn(cilj, n)
        out["mape"][n["id"]] = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
    return out


def test_ocjena_hvata_pogreske(radovi, nar, tmp_path):
    """Samo `dodaj` (rečenica dvaput) i nepromijenjeno nisu pogodak; bez_promjene nepromijenjen jest."""
    n = next(x for x in nar if x["id"] == "p13")  # brana, uzmi 1
    ref = _ref(radovi, n["reel"])
    words = _words(radovi, n["reel"])
    t1 = mn.uzimanja_misli(ref, n["misli"][0])[0]
    idx = mn._rijeci_u_uzimanju(words, t1)

    def samo_dodaj(cilj, _n):
        subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(cilj), "dodaj", "--rijeci",
                        f"{idx[0]}-{idx[-1]}"], check=True, capture_output=True, env=ENV)

    sp = _spremljeno_iz(radovi, [n], samo_dodaj, tmp_path / "a")
    r = mn.ocijeni_agenta(radovi, [n], sp)[0]
    assert not r["pogodjeno"] and r["razlozi"] == ["drugo_uzimanje_ostalo"]

    nista = _spremljeno_iz(radovi, [n], lambda c, x: None, tmp_path / "b")
    assert mn.ocijeni_agenta(radovi, [n], nista)[0]["razlozi"] == ["nepromijenjeno"]

    bp = next(x for x in nar if x["id"] == "p10")  # tipkovnica, drugi već u videu
    nista = _spremljeno_iz(radovi, [bp], lambda c, x: None, tmp_path / "c")
    assert mn.ocijeni_agenta(radovi, [bp], nista)[0]["pogodjeno"]

    # „uzmi" krivu misao (susjednu): traženo uzimanje nije u videu, susjed okrnjen
    krivo = dict(n, misli=[n["misli"][0] + 1 if n["misli"][0] + 1 in {u["misao"] for u in ref["uzimanja"]}
                           else n["misli"][0] - 1])
    sp = mn.savrseni_citatelj(radovi, [dict(krivo, uzmi=1, id="x", bez_promjene=False)], tmp_path / "d")
    r = mn.ocijeni_agenta(radovi, [n], {"mape": {"p13": sp["mape"]["x"]}})[0]
    assert not r["pogodjeno"]


@pytest.mark.parametrize("ime", AGENTI)
def test_spremljeni_agenti(radovi, nar, ime):
    sp = mn.ucitaj_spremljeno(FIX / f"agent_m16d_{ime}.json.gz")
    assert set(sp["mape"]) == {n["id"] for n in nar}
    assert set(sp["prije"]) == set(radovi)
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    ok = sum(r["pogodjeno"] for r in rez)
    assert ok / len(rez) >= mn.CILJ, [(r["id"], r["razlozi"]) for r in rez if not r["pogodjeno"]]
    assert ok == 24  # izmjereno 0.99.18: sva četiri 24 / 24
    # bez_promjene: agent ništa nije mijenjao
    for n in nar:
        if n.get("bez_promjene"):
            assert sp["mape"][n["id"]] == sp["prije"][n["reel"]], (ime, n["id"])


def _recenice(proj):
    p = subprocess.run([sys.executable, str(SCRIPTS / "titlovi.py"), str(proj), "--recenice"], capture_output=True,
                       text=True, encoding="utf-8", env=ENV)
    assert p.returncode == 0, p.stderr
    return p.stdout


def test_recenice_prate_izreze(radovi, nar, tmp_path):
    """Greška koju je našao agent (0.99.18): `titlovi.py --recenice` gledao je samo `zadrzi`, pa je nakon `makni`
    (izrezi) i dalje pokazivao maknutu verziju — rečenica dvaput u „drugom čitanju"."""
    n = next(x for x in nar if x["id"] == "p03")  # Keopsova piramida
    sp = mn.ucitaj_spremljeno(FIX / "agent_m16d_opus2.json.gz")
    cilj = tmp_path / "p03"
    shutil.copytree(radovi[n["reel"]] / "projekt", cilj, ignore=shutil.ignore_patterns("povijest*"))
    prije = _recenice(cilj)
    assert prije.lower().count("keopsova piramida") == 1
    (cilj / "edit.json").write_text(json.dumps(sp["mape"]["p03"], ensure_ascii=False), encoding="utf-8")
    poslije = _recenice(cilj)
    assert poslije.lower().count("keopsova piramida") == 1  # prije popravka: 2
    # to je baš PRVO uzimanje (sad u videu) — vrijeme njegovih riječi
    ref = _ref(radovi, n["reel"])
    t1, t2 = mn.uzimanja_misli(ref, n["misli"][0])
    words = _words(radovi, n["reel"])
    tl, _ = __import__("uredi").timeline(words, sp["mape"]["p03"],
                                          json.loads((cilj / "project.json").read_text(encoding="utf-8")))
    u = {w["i"] for w in tl}
    assert set(mn._rijeci_u_uzimanju(words, t1)) <= u and not (set(mn._rijeci_u_uzimanju(words, t2)) & u)


def test_recenice_bez_izreza_isto(radovi):
    """Bez naredbi (samo plan): isti tekst kao prije (riječi istim redom)."""
    import titlovi
    for k, r in radovi.items():
        e = _edit(radovi, k)
        a = " ".join(titlovi.recenice(titlovi.kept_segments(e)))
        b = " ".join(titlovi.recenice(titlovi.segments_in_video(r / "projekt", e)))
        strip = (lambda s: " ".join(w for w in s.split() if not w.startswith("#")))
        assert strip(a) == strip(b), k


def test_recenice_bez_transkripta(tmp_path):
    """Mapa samo s edit.json: kao prije (kept_segments)."""
    import titlovi
    e = {"odsjecci": [{"id": 1, "od": 0, "do": 1, "tekst": "Prva."}, {"id": 2, "od": 1, "do": 2, "tekst": "X",
                                                                       "zadrzi": False}]}
    assert titlovi.recenice(titlovi.segments_in_video(tmp_path, e)) == ["#1 Prva."]
