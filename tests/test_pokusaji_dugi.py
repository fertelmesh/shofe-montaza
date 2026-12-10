"""M16.1c: cijela duga rečenica izgovorena dvaput (18 s, 50 riječi) — plan.py je tražio ponovni početak samo 40
riječi / 30 s unatrag, pa je u videu ostala dvaput (reel sjeme 55, misao 10, paket pokusaji #175). Sad 120 riječi /
45 s; dulji prozor ne smije donijeti nova lažna izbacivanja (26 min čistog govora VoxPopuli, 10 reelova #170 / #175).
Bez interneta i whispera (plan.py i render.build_cuts su pravi)."""
import difflib
import gzip
import json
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
import plan  # noqa: E402

FIX = TESTS / "fixtures" / "naredbe"
P170 = FIX / "paket_pokusaji170.json.gz"
P175 = FIX / "paket_pokusaji175.json.gz"
VOX = TESTS / "fixtures" / "isjecci" / "paket_g1.json.gz"


def _paket(p):
    d = json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))
    out = {}
    for ime, x in d.items():
        ws = x["words"]
        if ws and isinstance(ws[0], list):
            ws = [{"w": w, "s": s, "e": e, "p": pr} for w, s, e, pr in ws]
        out[ime] = ws
    return out


def _stari_prozor(fn):
    stari = plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S
    plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S = 40, 30.0
    try:
        return fn()
    finally:
        plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S = stari


def rijeci(tekst, t0=0.0, korak=0.35):
    out, t = [], t0
    for w in tekst.split():
        out.append({"w": w, "s": round(t, 3), "e": round(t + korak - 0.05, 3), "p": 0.9})
        t += korak
    return out


DUGA = ("Međutim, ti su planovi propali gotovo preko noći, kada je preko osamsto tisuća vojnika sovjetske Crvene "
        "armije ušlo u Poljsku i stvorilo bjelorusku i ukrajinsku frontu nakon invazije na istočne poljske regije, "
        "kršeći tako mirovni sporazum iz Rige, sovjetsko-poljski pakt o nenapadanju i druge međunarodne ugovore, "
        "kako bilateralne tako i multilateralne, a da nitko u Europi nije znao što slijedi.")


# --- uzrok i popravak -------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def reel2(tmp_path_factory):
    return mn._radovi(P175, tmp_path_factory.mktemp("m16c"))["reel_reel2"]


def test_uzrok_duljina_ne_tekst():
    """Pokušaj je 50 riječi / 18,7 s (> 40 riječi) a tekst je gotovo isti (LCS 0,94 > 0,6)."""
    ws = _paket(P175)["reel_reel2"]
    stari = set(_stari_prozor(lambda: plan.find_retakes(ws)))
    novi = set(plan.find_retakes(ws))
    assert stari < novi and len(novi - stari) == 1
    (i, j), = novi - stari
    assert j - i == 50 and 18 < ws[j]["s"] - ws[i]["s"] < 19 and ws[i]["w"] == ws[j]["w"] == "Međutim,"
    n = [plan.norm_word(w["w"]) for w in ws]
    att, rep = n[i:j], n[j:j + 51]
    assert 2 * plan._lcs(att, rep) / (len(att) + len(rep)) > 0.9


def test_crvena_armija_jednom_u_videu(reel2):
    ref = json.loads((reel2 / "referenca.json").read_text(encoding="utf-8"))
    rez = mp.ocijeni_rad(reel2)
    u = [x for x in rez["uzimanja"] if x["misao"] == 10]
    assert {x["uloga"]: round(x["ostalo"], 2) <= mp.IZBACEN_DO for x in u} == {"pokusaj": True, "zadrzi": False}
    assert next(x for x in u if x["uloga"] == "zadrzi")["ostalo"] > 0.9
    assert rez["krivo"] == 0 and ref["sjeme"] == 55
    txt = (reel2 / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    red = next(x for x in txt.splitlines() if "800.000 vojnika Sovjetske" in x)
    assert red.startswith(" X ") and "ponovljeno u #" in red


def test_paketi_bez_novih_laznih_izbacivanja(tmp_path):
    """Oba paketa pravog govora: nijedna misao krivo izbačena, nijedan pokušaj vraćen, ukupno 90 / 92 (prije 89)."""
    pokusaja = izbaceno = 0
    for p in (P170, P175):
        for ime, r in mn._radovi(p, tmp_path / p.stem).items():
            rez = mp.ocijeni_rad(r)
            assert rez["krivo"] == 0, (p.name, ime)
            pokusaja += rez["pokusaja"]
            izbaceno += rez["izbaceno"]
    assert (izbaceno, pokusaja) == (90, 92)


def test_cist_govor_isti_s_duljim_prozorom():
    """26 min VoxPopuli (25 govora, bez namjernih pokušaja): ni prozor od 300 riječi / 120 s ne nađe ništa novo."""
    ws = _paket(VOX)["g1"]
    stari = _stari_prozor(lambda: plan.find_retakes(ws))
    assert plan.find_retakes(ws) == stari
    sad = plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S
    plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S = 300, 120.0
    try:
        assert plan.find_retakes(ws) == stari
    finally:
        plan.RETAKE_MAX_WORDS, plan.RETAKE_MAX_S = sad
    for ime, ws in {**_paket(P170), **_paket(P175)}.items():
        stari = set(_stari_prozor(lambda: plan.find_retakes(ws)))
        novi = set(plan.find_retakes(ws))
        assert stari <= novi and len(novi - stari) == (ime == "reel_reel2" and len(ws) == 413), ime


# --- sintetički primjeri ----------------------------------------------------------------------------------------

def test_duga_recenica_dvaput():
    pok = DUGA.split()
    assert len(pok) > 40
    ws = rijeci(DUGA) + rijeci(DUGA.replace("kršeći tako", "kršeći tim"),
                               t0=len(pok) * 0.35 + 0.4)
    assert plan.find_retakes(ws) == [(0, len(pok))]
    assert _stari_prozor(lambda: plan.find_retakes(ws)) == []
    grupe = plan.split_segments(ws)
    assert grupe[0][0] == 0 and any(g[0] == len(pok) for g in grupe)


def test_preduga_za_prozor():
    """Pokušaj dulji od 45 s (spor govor) se ne traži — preko toga je to već drugi dio snimke."""
    ws = rijeci(DUGA, korak=0.75) + rijeci(DUGA, t0=len(DUGA.split()) * 0.75 + 0.4, korak=0.75)
    assert ws[len(DUGA.split())]["s"] > plan.RETAKE_MAX_S
    assert plan.find_retakes(ws) == []


def test_isti_pocetak_druga_misao():
    """Anafora („Imamo pravo na …" dvaput s drugim sadržajem) u dugoj rečenici nije pokušaj."""
    a = ("Imamo pravo na čist zrak u gradovima, na vodu koju možemo piti iz slavine, na rijeke u kojima se može "
         "kupati i na šume koje neće nestati zbog požara svakog ljeta, na tlo koje nije otrovano pesticidima, "
         "na hranu koja dolazi s naših polja i na posao koji nas ne tjera iz zemlje.")
    b = ("Imamo pravo na škole koje uče djecu misliti, na bolnice u kojima se ne čeka mjesecima, na mirovine od "
         "kojih se može živjeti, na prijevoz koji vozi i nedjeljom, na suce koji sude brzo i pošteno, i na državu "
         "koja nas sluša kad govorimo.")
    ws = rijeci(a) + rijeci(b, t0=len(a.split()) * 0.35 + 0.5)
    assert plan.find_retakes(ws) == []


def test_slicno_isto_kao_difflib():
    """Brzi _slicno (gornje granice prije ratio) daje isti odgovor kao difflib ratio na svim parovima riječi."""
    ws = _paket(P175)["reel_reel2"] + _paket(P170)["reel_reel1"]
    n = sorted({plan.norm_word(w["w"]) for w in ws} - {""})
    for prag in (0.75, 0.8):
        for k, a in enumerate(n):
            for b in n[k + 1:k + 60]:
                assert plan._slicno(a, b, prag) == (difflib.SequenceMatcher(None, a, b).ratio() >= prag), (a, b)


# --- ocjena agenata prema planu koji su dobili -----------------------------------------------------------------

def test_spremljeni_agenti_imaju_plan_prije():
    for f in sorted(FIX.glob("agent_m16*.json.gz")):
        d = mn.ucitaj_spremljeno(f)
        reelovi = {"isto_reel1", "reel_reel1", "reel_reel2", "reel_reel3", "reel_reel4"}
        if "m16v" in f.name:
            reelovi = {"g1"}
        elif any(x in f.name for x in ("m16d", "m16e", "m16f", "m16g")):  # M16.2a/b: dva paketa, ključ „<paket>:<reel>"
            reelovi = {f"{p}:{r}" for p in ("pokusaji170", "pokusaji175") for r in reelovi}
        assert set(d["prije"]) == reelovi, f.name
    stari = mn.ucitaj_spremljeno(FIX / "agent_m16c_opus1.json.gz")["prije"]["reel_reel2"]
    red = next(s for s in stari["odsjecci"] if s["tekst"].startswith("Međutim, ti su planovi"))
    assert red["zadrzi"]   # 0.99.16: prva kopija ostala u videu (zato r14 „makni prvu")


def test_spremi_uzima_plan_iz_rada(tmp_path):
    rad = tmp_path / "A_rad"
    rad.mkdir()
    (rad / mn.PRIJE).write_text(json.dumps({"reel_reel1": {"odsjecci": []}}), encoding="utf-8")
    (tmp_path / "A" / "r01").mkdir(parents=True)
    (tmp_path / "A" / "r01" / "edit.json").write_text("{}", encoding="utf-8")
    d = mn.spremi_agenta(tmp_path / "A", tmp_path / "s.json.gz")
    assert d["prije"] == {"reel_reel1": {"odsjecci": []}}
    assert mn.ucitaj_spremljeno(tmp_path / "s.json.gz")["prije"] == d["prije"]
