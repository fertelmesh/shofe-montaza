"""M21.3: dva preostala propuštena pokušaja u buci auta (M20.3b, run 49920462302).

1. Whisperova petlja „Hvala i Hvala i Hvala i …” preko ponovnog početka („Udarači srednjeg reda Sachin Tendulkar
   i Rahul Dravid”) — drugi slušatelj (Parakeet) je čuo pravi tekst → slusatelj.zamijeni_petlje / transcribe
   (`obrada.drugi_petlje`), pa plan.py vidi ponavljanje.
2. Srednji pokušaj kraći od prvog („Ako znate neki romanski jezik, | naravno ako znate neki, | naravno ako znate
   neki romanski jezik, lakše …”) → plan._prije_srednjeg.

Bez gubitka u tišini i na govoru (#170 / #175, tišina, VoxPopuli 26 min, Sabor, M17: posve isti pokušaji).
"""
import gzip
import json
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
import plan  # noqa: E402
import slusatelj  # noqa: E402

FIX = TESTS / "fixtures"
BUKA = FIX / "pokusaji_buka" / "paket_buka.json.gz"
TISINA = FIX / "pokusaji_buka" / "paket_tisina.json.gz"
BUKA_M21 = FIX / "ispravak_buka" / "m21_1b3" / "paket_buka.json.gz"
GOVOR = [(FIX / "isjecci" / "paket_g1.json.gz", "g1"), (FIX / "isjecci_sabor" / "paket_sabor.json.gz", "sabor"),
         (FIX / "demo_m17" / "govor.json.gz", "govor")]
REELOVI = [FIX / "naredbe" / "paket_pokusaji170.json.gz", FIX / "naredbe" / "paket_pokusaji175.json.gz", TISINA,
           BUKA, BUKA_M21]


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": t, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3), "p": 0.9}
            for k, t in enumerate(tekst.split())]


def _paket(p):
    d = json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))
    out = {}
    for ime, v in d.items():
        if not isinstance(v, dict) or "words" not in v:
            continue
        ws = v["words"]
        if ws and isinstance(ws[0], list):
            ws = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3]} for x in ws]
        out[ime] = (ws, (v.get("drugi") or {}).get("words"))
    if "words" in d:
        out["_"] = (d["words"], None)
    return out


def _bez_srednjeg(fn):
    staro = plan._prije_srednjeg
    plan._prije_srednjeg = lambda *a: None
    try:
        return fn()
    finally:
        plan._prije_srednjeg = staro


# --- 1. petlja whispera ---------------------------------------------------------------------------------------

PETLJA = "Hvala i Hvala i Hvala i Saču te dukar i i Hvala i Hvala igrali su dobro"
PARAKEET = "Toracje srednjeg reda, sacrum Kendulkar, i Rahulder Dravid. Igrali su dobro"


def test_petlja_zamijenjena_rijecima_drugog():
    w = _w("Dorači srednjeg reda Sačin Tendulkar i Rahul") + _w(PETLJA, od=4.0)
    d = _w("porache srednja reda, sašian tentu car i Rulder Dravid.") + _w(PARAKEET, od=4.0, korak=0.52)
    nadjene = slusatelj.petlje(w, d)
    assert [(i0, i1, t) for i0, i1, t, _ in nadjene] == [(7, 20, "hvala")]
    nove, zapis = slusatelj.zamijeni_petlje(w, d)
    assert zapis["petlji"] == 1 and zapis["popis"][0]["petlja"] == "hvala"
    assert zapis["popis"][0]["whisper"].startswith("Hvala i Hvala i Hvala")
    tekst = " ".join(x["w"] for x in nove)
    assert "Hvala" not in tekst and "Toracje srednjeg reda, sacrum Kendulkar," in tekst
    assert tekst.endswith("igrali su dobro")              # whisperove riječi iza petlje ostaju
    zam = [x for x in nove if x.get("izvor") == "parakeet"]
    assert len(zam) == zapis["rijeci"] >= 7
    # vremena ne prelaze susjedne whisperove riječi, redoslijed po vremenu
    assert all(a["e"] <= b["s"] + 1e-6 for a, b in zip(nove, nove[1:]))


@pytest.mark.parametrize("whisper, drugi", [
    # pravo ponavljanje: oba motora čuju „hvala” više puta
    ("Hvala, hvala, hvala svima na dolasku", "Hvala, hvala, hvala svima na dolasku"),
    # ponovljeni pokušaji (razmak > 2 riječi) — Parakeet čuje slično (m21_1b3 reel4)
    ("Naravno, ako znate neki romanski jezik, naravno ako znate neki, naravno ako znate",
     "Naravno ako znate neki romanski jezik, Navno ako"),
    # drugi slušatelj nije čuo ništa korisno (manje od 3 riječi)
    ("Hvala i Hvala i Hvala i", "eee mhm"),
    # kratka riječ („i i i i”) i broj nisu petlja
    ("i i i i i ovo je to", "pa onda ovo je to sad"),
    ("17 17 17 osoba", "sedamnaest osoba je poginulo"),
])
def test_nije_petlja(whisper, drugi):
    w, d = _w(whisper), _w(drugi, korak=0.5)
    assert slusatelj.petlje(w, d) == []
    assert slusatelj.zamijeni_petlje(w, d)[0] == w


def test_petlja_slicna_drugom_ostaje():
    """Parakeet čuje drukčije samo pokoju riječ (sličnost ≥ 0,5) — whisper nije izmislio, nego zamuckuje."""
    w = _w("idemo idemo idemo naprijed svi zajedno sada")
    d = _w("idemo naprijed svi zajedno sada odmah")
    assert slusatelj.petlje(w, d) == []


def test_petlje_u_transcribe():
    import transcribe
    w = _w("Dorači srednjeg reda Sačin") + _w(PETLJA, od=3.0)
    drugi = {"motor": "parakeet", "words": _w(PARAKEET, od=3.0, korak=0.52)}
    obrada, ispis = {}, []
    nove = transcribe.petlje_drugog_slusatelja(w, drugi, obrada, ispis=lambda *x, **k: ispis.append(x[0]),
                                               okolina="")
    assert obrada["drugi_petlje"]["petlji"] == 1 and any(x.get("izvor") == "parakeet" for x in nove)
    assert "whisperova petlja zamijenjena" in ispis[0] and "Hvala i Hvala" in ispis[0]
    obrada = {}
    assert transcribe.petlje_drugog_slusatelja(w, drugi, obrada, okolina="0") == w and obrada == {}
    assert transcribe.petlje_drugog_slusatelja(w, {"words": []}, obrada, okolina="") == w and obrada == {}


def test_transcribe_zove_petlje_iza_rupa():
    src = (SCRIPTS / "transcribe.py").read_text(encoding="utf-8")
    a = src.index("words = rupe_drugog_slusatelja(words, drugi, obrada)")
    b = src.index("words = petlje_drugog_slusatelja(words, drugi, obrada)")
    assert 0 < b - a < 120


def test_petlje_na_paketima():
    """Jedina petlja u svim paketima s drugim slušateljem je „Hvala i …” (isto_reel1 u buci, run 49920462302)."""
    nadjeno = []
    for p in (BUKA, TISINA, BUKA_M21):
        for ime, (ws, d) in _paket(p).items():
            nadjeno += [(p.parent.name, ime, x["petlja"]) for x in slusatelj.zamijeni_petlje(ws, d)[1]["popis"]]
    assert nadjeno == [("pokusaji_buka", "isto_reel1", "hvala")]


def test_petlje_kandidati_na_govoru():
    """Na govoru bez drugog slušatelja (VoxPopuli, Sabor, M17, reelovi) whisper „petlju” po ovom pravilu napravi
    samo na pravom „Hvala, Hvala, Hvala, Hvala.” (VoxPopuli) — a nju bi Parakeet čuo isto, pa ostaje."""
    kand = []
    for p, _ime in GOVOR:
        for ime, (ws, _d) in _paket(p).items():
            lazni = [{"w": f"x{k}", "s": w["s"], "e": w["e"]} for k, w in enumerate(ws)]   # drugi čuje drugo
            kand += [(ime, t) for _a, _b, t, _i in slusatelj.petlje(ws, lazni)]
            isti = slusatelj.petlje(ws, ws)                                                  # drugi čuje isto
            assert isti == []
    assert kand == [("g1", "hvala")]


def test_isto_reel1_oba_uzimanja(tmp_path):
    """isto_reel1 misao 8: pokušaj izbačen (prije M21.3 ostao 69 %), cijela rečenica ostaje."""
    r = mn._radovi(str(BUKA), tmp_path / "b")["isto_reel1"]
    t = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert t["obrada"]["drugi_petlje"]["petlji"] == 1
    u = [x for x in mp.ocijeni_rad(r)["uzimanja"] if x["misao"] == 8]
    assert [x["uloga"] for x in u] == ["pokusaj", "zadrzi"]
    # u videu: „Udarači” iz pokušaja (whisper „Dorači”) + „srednjeg reda … Dravid igrali …” iz ponovnog početka —
    # ponovni početak je nađen od „srednjeg” jer se prve riječi ne slažu („Dorači” / „Toracje”); 73 % ≥ okrnjeno
    assert u[0]["ostalo"] <= mp.IZBACEN_DO and u[1]["ostalo"] >= mp.OKRNJENO_ISPOD
    assert "Hvala" not in u[1]["tekst"]


# --- 2. srednji pokušaj kraći od prvog ------------------------------------------------------------------------

@pytest.mark.parametrize("prvi", ["Ako znate neki romanski jezik,", "Naravno, ako znate neki romanski jezik,"])
def test_prije_srednjeg(prvi):
    a = _w(prvi)
    b = _w("naravno ako znate neki,", od=3.0)
    c = _w("naravno ako znate neki romanski jezik, lakše ćete naučiti portugalski.", od=5.5)
    ws = a + b + c
    n1, n2 = len(a), len(a) + len(b)
    assert _bez_srednjeg(lambda: plan.find_retakes(ws)) == [(n1, n2)]
    assert sorted(plan.find_retakes(ws)) == [(0, n1), (n1, n2)]
    grupe = plan.split_segments(ws)
    assert any(g[0] == n2 for g in grupe) and any(g[0] == n1 for g in grupe)


def test_prije_srednjeg_ne_bez_ponavljanja():
    """Prva rečenica nije pokušaj ako se ne ponovi u zadnjem uzimanju (drugi sadržaj)."""
    a = _w("Ako imate vremena posjetite i Lisabon,")
    b = _w("naravno ako znate neki,", od=3.0)
    c = _w("naravno ako znate neki romanski jezik, lakše ćete naučiti portugalski.", od=5.5)
    ws = a + b + c
    assert plan.find_retakes(ws) == [(len(a), len(a) + len(b))]


@pytest.mark.parametrize("paket", REELOVI, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_reelovi_samo_reel4(paket):
    """Pokušaji u tišini (#170, #175, tišina) isti kao bez _prije_srednjeg; u buci samo reel4 misao 3."""
    promjene = {}
    for ime, (ws, _d) in _paket(paket).items():
        novo, staro = plan.find_retakes(ws), _bez_srednjeg(lambda: plan.find_retakes(ws))
        if novo != staro:
            promjene[ime] = sorted(set(novo) - set(staro))
            assert set(staro) <= set(novo)
    ocek = {BUKA: {"reel_reel4": [(54, 59)]}, BUKA_M21: {"reel_reel4": [(54, 60)]}}.get(paket, {})
    assert promjene == ocek


@pytest.mark.parametrize("paket, ime", GOVOR, ids=lambda x: str(x)[-20:])
def test_govor_isti(paket, ime):
    """26 min VoxPopuli, Sabor (spontan govor), reel napamet (M17): posve isti pokušaji."""
    for _ime, (ws, _d) in _paket(paket).items():
        assert plan.find_retakes(ws) == _bez_srednjeg(lambda: plan.find_retakes(ws))


def test_reel4_dva_pocetka(tmp_path):
    """reel4 misao 3 (dva pokušaja, srednji kraći): oba izbačena, cijela rečenica ostaje — i u novom paketu."""
    for p in (BUKA, BUKA_M21):
        r = mn._radovi(str(p), tmp_path / p.parent.name)["reel_reel4"]
        u = [x for x in mp.ocijeni_rad(r)["uzimanja"] if x["misao"] == 3]
        assert [x["uloga"] for x in u] == ["pokusaj", "pokusaj", "zadrzi"]
        assert all(x["ostalo"] <= mp.IZBACEN_DO for x in u[:2]) and u[2]["ostalo"] > 0.75   # 0,77 / 0,89


# --- ukupno ---------------------------------------------------------------------------------------------------

def _ukupno(paket, rad):
    z = {"pokusaja": 0, "izbaceno": 0, "krivo": 0, "okrnjeno": 0}
    for _ime, r in mn._radovi(str(paket), rad).items():
        rez = mp.ocijeni_rad(r)
        for k in z:
            z[k] += rez[k]
    return z


def test_ukupno(tmp_path):
    """Buka (0.99.60): 48 → 50 / 50; buka (0.99.63) i tišina 50 / 50 bez krivo izbačenih i okrnjenih."""
    assert _ukupno(BUKA, tmp_path / "b") == {"pokusaja": 50, "izbaceno": 50, "krivo": 0, "okrnjeno": 5}
    assert _ukupno(BUKA_M21, tmp_path / "m") == {"pokusaja": 50, "izbaceno": 50, "krivo": 0, "okrnjeno": 0}
    assert _ukupno(TISINA, tmp_path / "t") == {"pokusaja": 50, "izbaceno": 50, "krivo": 0, "okrnjeno": 0}


def test_plan_cli_s_petljom(tmp_path):
    """Pravi plan.py na isto_reel1: transcript.txt pokaže zamijenjene riječi kao `[čuo samo Parakeet: …]`."""
    r = mn._radovi(str(BUKA), tmp_path / "c")["isto_reel1"]
    txt = (r / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    assert "Hvala i" not in txt
    assert "[čuo samo Parakeet: „Toracje" in txt or "čuo samo Parakeet" in txt
    res = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(r / "projekt"), "--bez-poluglasova",
                          "--prepisi"],
                         capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
