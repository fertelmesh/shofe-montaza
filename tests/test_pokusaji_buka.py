"""M20.3b: ponovljeni pokušaj u buci auta — iskrivljen tekst i ponovni početak u istom odsječku.

U buci (DEMAND TCAR 10 dB) whisper isti početak zapiše iskrivljeno i s drugim granicama riječi („da bi sustav" /
„dapis ustav", „FAA" / „F .A .A.", „Profesoreća … dan diju" / „Profesorica … Dandiju"), pa usporedba po riječima
ne vidi ponavljanje; a „prašina." (kraj pokušaja) sliči „Površina" (početak ponovnog) pa je ponovni početak krenuo
riječ prerano i kraj pokušaja ostao u videu. plan.find_retakes sad traži i po slovima (bez razmaka) i pomakne
ponovni početak na istu riječ.

Paketi: run 49920462302 (pokusaji.yml, 0.99.60, buka 10 + slušatelj; PAKET i PAKET BUKA iz loga). Bez interneta i
whispera (plan.py i render.build_cuts su pravi).
"""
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

FIX = TESTS / "fixtures" / "pokusaji_buka"
BUKA = FIX / "paket_buka.json.gz"
TISINA = FIX / "paket_tisina.json.gz"
VOX = TESTS / "fixtures" / "isjecci" / "paket_g1.json.gz"
SABOR = TESTS / "fixtures" / "isjecci_sabor" / "paket_sabor.json.gz"
M17 = TESTS / "fixtures" / "demo_m17" / "govor.json.gz"
P170 = TESTS / "fixtures" / "naredbe" / "paket_pokusaji170.json.gz"
P175 = TESTS / "fixtures" / "naredbe" / "paket_pokusaji175.json.gz"


def rijeci(tekst, t0=0.0, korak=0.35):
    out, t = [], t0
    for w in tekst.split():
        out.append({"w": w, "s": round(t, 3), "e": round(t + korak - 0.05, 3), "p": 0.9})
        t += korak
    return out


def _paket(p, ime):
    d = json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))
    ws = d[ime]["words"] if isinstance(d.get(ime), dict) else d["words"]
    if ws and isinstance(ws[0], list):   # [w, s, e, p] (+ izvor od M20.3a)
        ws = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3]} for x in ws]
    return ws


def _bez_slova(fn):
    """Isto kao prije M20.3b: bez traženja po slovima i bez pomaka ponovnog početka."""
    stari = plan._najblizi_po_slovima, plan._tocan_pocetak
    plan._najblizi_po_slovima = lambda *a: None
    plan._tocan_pocetak = lambda words, n, i, j: j
    try:
        return fn()
    finally:
        plan._najblizi_po_slovima, plan._tocan_pocetak = stari


# --- sintetički primjeri (tekst iz pravog prijepisa u buci) -------------------------------------------------------

FAA = "FAA tvrdi da bi sustav NetGen NETGEN omogućio skračivanje letnih ruta zrakopolama?"
FAA2 = "F .A .A. tverdi dapis ustav netgen omogući skraćivanje letnih ruta zrakopola te tako uštedio gorivo."


def test_iskrivljene_granice_rijeci():
    """„da bi sustav" / „dapis ustav": po riječima se ne vidi (glava 2 od 3), po slovima da."""
    ws = rijeci(FAA) + rijeci(FAA2, t0=len(FAA.split()) * 0.35 + 0.6)
    assert _bez_slova(lambda: plan.find_retakes(ws)) == []
    assert plan.find_retakes(ws) == [(0, len(FAA.split()))]


def test_divlja_djeca():
    a = "Divlja djeca mogu doživjeti težkost do stavljenja ili traudi."
    b = "Divja dieća u doživjeti teško zastavljanje ili traumu prije nego što su napuštene ili pobjegla."
    ws = rijeci(a) + rijeci(b, t0=len(a.split()) * 0.35 + 0.15)
    assert plan.find_retakes(ws) == [(0, len(a.split()))]
    grupe = plan.split_segments(ws)
    assert any(g[0] == len(a.split()) for g in grupe)     # ponovni početak u svom odsječku


def test_ponovni_pocetak_na_istoj_rijeci():
    """„… stijena i prašina. Površina mjeseca …": „prašina" sliči „Površina" — ponovni početak je „Površina"."""
    a = "Površina mjeseca sastoji se od stijena i prašina."
    b = "Površina mjeseca sastoji se od stijena i prašine. Manje stijene mjeseca nazivamo kora."
    ws = rijeci(a) + rijeci(b, t0=len(a.split()) * 0.35)
    n = len(a.split())
    assert _bez_slova(lambda: plan.find_retakes(ws)) == [(0, n - 1)]
    assert plan.find_retakes(ws) == [(0, n)]


@pytest.mark.parametrize("a, b", [
    ("Poštovani predsjedniče Hrvatskog sabora,", "poštovani predsjedniče hrvatske Vlade, gospođe zastupnice"),
    ("koje dolaze kroz terorizam,", "koje dolaze kroz organizirani kriminal, kroz razne oblike nasilja"),
    ("donijeti rješenje ili ne", "donijeti rješenje, ali u svakom slučaju ta povjerenstva rade"),
    ("plaćaju svoje kredite i", "plaćaju svoje nekretnine to se vidi i prema prihodima"),
    ("treba podržati i koju svi zajedno", "trebamo podržati i koja je u interesu mladih ljudi"),
])
def test_usporedne_fraze_nisu_pokusaj(a, b):
    """Govor (Sabor, VoxPopuli): kratke usporedne fraze s istim početkom — po slovima bi bile slične (zajednički
    početak), ali su kratke (< 40 slova) ili im se druga polovica ne ponavlja."""
    ws = rijeci(a) + rijeci(b, t0=len(a.split()) * 0.35 + 0.2)
    assert all(j - i != len(a.split()) or i for i, j in plan.find_retakes(ws))
    n = [plan.norm_word(w["w"]) for w in ws]
    assert plan._najblizi_po_slovima(ws, n, len(a.split()), plan._Slova(n)) is None


def test_drugi_brojevi_nisu_pokusaj():
    """Po slovima brojevi moraju biti isti, kao po riječima („riječ0 … riječ7” / „riječ8 … riječ15”: test_naslovna)."""
    ws = [{"w": "Riječ." if i % 8 == 7 else f"riječ{i}", "s": round(i * 0.5 + 0.02, 3),
           "e": round(i * 0.5 + 0.42, 3)} for i in range(20)]
    assert plan.find_retakes(ws) == []
    a = "Cijena je pala na 22 eura po komadu u svim trgovinama u gradu"
    b = "Cijena je pala na 23 eura po komadu u svim trgovinama u gradu i okolici."
    ws = rijeci(a) + rijeci(b, t0=6.0)
    n = [plan.norm_word(w["w"]) for w in ws]
    assert plan._najblizi_po_slovima(ws, n, len(a.split()), plan._Slova(n)) is None


def test_kraj_snimke_nije_pokusaj():
    """Ponovni početak kraći od pokušaja (snimka tu završi) se po slovima ne uspoređuje."""
    ws = rijeci(FAA) + rijeci("F .A .A. tverdi dapis", t0=5.0)
    n = [plan.norm_word(w["w"]) for w in ws]
    assert plan._najblizi_po_slovima(ws, n, len(FAA.split()), plan._Slova(n)) is None


# --- pravi govor bez namjernih pokušaja: ništa novo ---------------------------------------------------------------

@pytest.mark.parametrize("paket, ime", [(VOX, "g1"), (SABOR, "sabor"), (M17, "govor")])
def test_govor_bez_novih_pokusaja(paket, ime):
    """26 min VoxPopuli, Sabor (spontan govor), reel napamet (M17): isto kao prije M20.3b."""
    ws = _paket(paket, ime)
    assert plan.find_retakes(ws) == _bez_slova(lambda: plan.find_retakes(ws))


def test_paketi_pokusaja_isti(tmp_path):
    """Reelovi u tišini (#170, #175 i tišina runa 49920462302): isti pokušaji kao prije M20.3b — osim jednog koji
    je sad točniji: „Lavni čopor ponašaju se …" / „Lavlji čopori ponašaju se …" („lavni" / „lavlji" 0,73 < 0,75 po
    riječi) — prije je pokušaj krenuo od „čopor" i završio s „Lavlji" (početak ponovnog izrezan, „Lavni" ostao)."""
    promjene = {}
    for p in (P170, P175, TISINA):
        d = json.loads(gzip.decompress(p.read_bytes()).decode("utf-8"))
        for ime in d:
            ws = _paket(p, ime)
            novo, staro = plan.find_retakes(ws), _bez_slova(lambda: plan.find_retakes(ws))
            if novo != staro:
                promjene[(p.name, ime)] = (sorted(set(novo) - set(staro)), sorted(set(staro) - set(novo)))
    assert promjene == {("paket_tisina.json.gz", "reel_reel4"): ([(251, 266)], [(252, 267)])}
    ws = _paket(TISINA, "reel_reel4")
    assert ws[251]["w"] == "Lavni" and ws[266]["w"] == "Lavlji"


# --- mjerenje: buka 43 → 48 / 50, tišina 50 / 50 ------------------------------------------------------------------

def _ukupno(paket, rad):
    z = {"pokusaja": 0, "izbaceno": 0, "krivo": 0, "okrnjeno": 0}
    for _ime, r in mn._radovi(paket, rad).items():
        rez = mp.ocijeni_rad(r)
        for k in z:
            z[k] += rez[k]
    return z


def test_buka_auta_50_od_50(tmp_path, monkeypatch):
    """M20.3b 43 → 48 / 50; M21.3 (petlja whispera → riječi Parakeeta, pokušaj prije kraćeg srednjeg) → 50 / 50."""
    z = _ukupno(BUKA, tmp_path / "buka")
    assert (z["izbaceno"], z["pokusaja"]) == (50, 50)
    assert z["krivo"] == 0 and z["okrnjeno"] <= 5
    # bez petlje (riječi iz paketa; plan.py ide kao zaseban proces, pa _prije_srednjeg ostaje): 49 / 50
    monkeypatch.setenv("SHOFE_DRUGI_PETLJE", "0")
    z = _ukupno(BUKA, tmp_path / "bez")
    assert (z["izbaceno"], z["pokusaja"], z["krivo"]) == (49, 50, 0)


def test_tisina_50_od_50(tmp_path):
    z = _ukupno(TISINA, tmp_path / "tisina")
    assert (z["izbaceno"], z["pokusaja"], z["krivo"], z["okrnjeno"]) == (50, 50, 0, 0)


def test_profesorica_tri_uzimanja(tmp_path):
    """reel1 misao 8 (dva pokušaja pa cijela rečenica, sve iskrivljeno): oba pokušaja izbačena, cijela ostaje."""
    r = mn._radovi(BUKA, tmp_path / "b")["reel_reel1"]
    u = [x for x in mp.ocijeni_rad(r)["uzimanja"] if x["misao"] == 8]
    assert [x["uloga"] for x in u] == ["pokusaj", "pokusaj", "zadrzi"]
    assert all(x["ostalo"] <= mp.IZBACEN_DO for x in u[:2]) and u[2]["ostalo"] > 0.75
