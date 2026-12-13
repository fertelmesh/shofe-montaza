"""M17.2d2g: kaskada malog i velikog modela poluglasa — prozori oko kandidata, odabir načina, plan.py ispis,
simulacija na paketu (tests/kaskada_poluglasa.py)."""
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))
import poluglas  # noqa: E402
import poluglas_bert as pb  # noqa: E402

SR = pb.SR
UZ = pb.UZ_OKVIR


# --- prozori oko kandidata ------------------------------------------------------------------------------------

def test_prozori_oko_spoji_podijeli_rub():
    n = 60 * SR
    P = pb.prozori_oko([(10.0, 11.0), (10.5, 12.0), (30.0, 53.0), (59.5, 70.0)], n)
    # 10–12 spojeno; 30–53 (23 s) u 3 jezgre ≤ 10 s; 59,5–60 odrezano na kraj snimke
    jezgre = [(ja / SR, jb / SR) for _, _, ja, jb in P]
    assert jezgre[0] == (10.0, 12.0)
    assert len(jezgre) == 5 and all(jb - ja <= pb.SREDINA + 1e-9 for ja, jb in jezgre)
    assert jezgre[1][0] == 30.0 and jezgre[3][1] == 53.0
    assert all(jezgre[i][1] == jezgre[i + 1][0] for i in (1, 2))          # bez rupe unutar spojene jezgre
    assert jezgre[-1] == (59.5, 60.0)
    for a, b, ja, jb in P:
        assert a % UZ == 0 and ja % UZ == 0 and (jb % UZ == 0 or jb == n)  # mreža okvira od 20 ms
        assert ja - a == min(ja, int(pb.RUB * SR)) and b - jb == min(n - jb, int(pb.RUB * SR))
    assert pb.prozori_oko([], n) == [] and pb.prozori_oko([(1.0, 2.0)], 0) == []
    assert pb.prozori_oko([(5.0, 5.0)], n) == []


def test_vjerojatnosti_snimke_s_jezgrama_kao_cijela_u_jezgri():
    """Model koji vidi samo svoj prozor (normira glasnoću po prozoru): u jezgri isto kao na cijeloj snimci,
    izvan jezgri 0; model dobije samo prozore (manje zvuka)."""
    rng = np.random.default_rng(1)
    x = 0.05 * rng.normal(size=40 * SR).astype(np.float32)
    x[int(7.0 * SR):int(7.5 * SR)] += 0.6
    x[int(25.0 * SR):int(25.4 * SR)] += 0.6
    vidio = []

    def f(y):
        vidio.append(len(y))
        n = pb.broj_okvira(len(y))
        e = np.array([np.abs(y[i * UZ:(i + 1) * UZ]).mean() for i in range(n)], np.float32)
        return (e > 3 * np.median(e)).astype(np.float32)

    cijela = pb.vjerojatnosti_snimke(x, f)
    vidio_cijela = sum(vidio)
    vidio.clear()
    J = [(6.0, 8.5), (24.0, 26.0)]
    dio = pb.vjerojatnosti_snimke(x, f, jezgre=J)
    assert sum(vidio) < vidio_cijela / 2
    for a, b in J:
        i, j = int(a / pb.OKVIR), int(b / pb.OKVIR)
        assert np.array_equal(dio[i:j], cijela[i:j])
    izvan = np.ones(len(dio), bool)
    for a, b in J:
        izvan[int(a / pb.OKVIR):int(b / pb.OKVIR)] = False
    assert not dio[izvan].any()
    assert pb.intervali(dio) == pb.intervali(cijela)
    pol, _ = pb.poluglasovi(x, vjerojatnosti=f, jezgre=J)
    assert len(pol) == 2


def test_udio_obrade():
    n = 120 * SR
    assert pb.udio_obrade([], n) == 0.0
    assert pb.udio_obrade([(0.0, 120.0)], n) == pytest.approx(1.0, abs=0.02)
    u = pb.udio_obrade([(30.0, 31.0)], n)          # 1 s + 2 × 2 s konteksta od ~1,4 × 120 s
    assert u == pytest.approx(5.0 / sum(b - a for a, b, _, _ in pb.komadi_s_preklopom(n)) * SR, rel=0.01)


# --- kandidati malog modela --------------------------------------------------------------------------------------

def test_kandidati_prag_rub_spajanje():
    p = np.zeros(1000, np.float32)        # 20 s
    p[100:110] = 0.05                      # 2,0–2,2 s
    p[150:155] = 0.5                       # 3,0–3,1 s → s rubom 1 s spojeno s prethodnim
    p[600:601] = 0.019                     # ispod praga
    p[990:1000] = 0.9                      # 19,8–20 s → do kraja snimke
    K = poluglas.kandidati(p, 20.0)
    assert K == [(1.0, 4.1), (18.8, 20.0)]
    assert all(type(v) is float for iv in K for v in iv)       # JSON / ispis bez numpy tipova
    assert poluglas.kandidati(p, 20.0, prag=0.3, rub=0.0) == [(3.0, 3.1), (19.8, 20.0)]
    assert poluglas.kandidati(np.zeros(10), 0.2) == []
    assert poluglas.kandidati(np.full(10, 0.9), 0.2, rub=1.0) == [(0.0, 0.2)]


def test_kandidati_zvuka_mali_model():
    rng = np.random.default_rng(2)
    x = 0.03 * rng.normal(size=12 * SR).astype(np.float32)
    words = [{"w": "dobar", "s": 0.5, "e": 3.0}, {"w": "dan", "s": 3.2, "e": 6.0}]
    K = poluglas.kandidati_zvuka(x, words)
    assert isinstance(K, list) and all(0.0 <= a < b <= 12.0 for a, b in K)
    assert poluglas.kandidati_zvuka(np.zeros(100, np.float32), words) == []


# --- odabir načina ---------------------------------------------------------------------------------------------

def test_nacin_za(monkeypatch):
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    dugo = poluglas.VELIKI_DO + 1
    assert poluglas.nacin_za(60.0, ima_model=True) == "cijeli"
    assert poluglas.nacin_velikog() == "auto"
    assert poluglas.nacin_za(dugo, ima_model=True) == "kaskada"          # M17.2d2g2: zadano duga kaskadom
    assert poluglas.nacin_za(dugo, ima_model=False) is None              # …samo kad je veliki preuzet
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "reel")                  # staro zadano
    assert poluglas.nacin_za(60.0, ima_model=True) == "cijeli"
    assert poluglas.nacin_za(dugo, ima_model=True) is None
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "kaskada")
    assert poluglas.nacin_velikog() == "kaskada"
    assert poluglas.nacin_za(60.0, ima_model=True) == "cijeli"           # reel i dalje cijeli
    assert poluglas.nacin_za(dugo, ima_model=True) == "kaskada"
    assert poluglas.nacin_za(dugo, ima_model=False) is None
    assert poluglas.koristi_veliki(dugo, ima_model=True)
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "1")
    assert poluglas.nacin_za(dugo, ima_model=True) == "cijeli"
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "0")
    assert poluglas.nacin_za(60.0, ima_model=True) is None


def _projekt_wav(proj, x):
    proj.mkdir(parents=True, exist_ok=True)
    with wave.open(str(proj / "source.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return proj


def test_dopuni_edit_kaskada(tmp_path, monkeypatch):
    """Duga snimka + SHOFE_POLUGLAS_VELIKI=kaskada → veliki model samo u prozorima oko kandidata malog modela;
    edit "poluglasovi_model": "kaskada", "poluglasovi_udio"; poluglas izvan kandidata se ne nađe."""
    monkeypatch.delenv("SHOFE_POLUGLASOVI", raising=False)
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "kaskada")
    monkeypatch.setattr(poluglas, "VELIKI_DO", 10.0)
    rng = np.random.default_rng(3)
    x = 0.03 * rng.normal(size=40 * SR).astype(np.float32)
    for a, b in ((8.0, 8.5), (30.0, 30.5)):
        x[int(a * SR):int(b * SR)] += 0.6
    proj = _projekt_wav(tmp_path / "p", x)
    monkeypatch.setattr(poluglas, "kandidati_zvuka", lambda x, words, **k: [(7.0, 9.5)])
    vidio = []

    def f(y):
        vidio.append(len(y))
        n = pb.broj_okvira(len(y))
        e = np.array([np.abs(y[i * UZ:(i + 1) * UZ]).mean() for i in range(n)], np.float32)
        return (e > 0.3).astype(np.float32)

    e, poruke = {"poluglasovi_s": 99}, []
    words = [{"w": "dobar", "s": 0.5, "e": 7.9}, {"w": "dan", "s": 8.6, "e": 29.9}]
    n = poluglas.dopuni_edit(proj, e, words, ispis=poruke.append, vjerojatnosti=f)
    assert e["poluglasovi_model"] == "kaskada" and n == 1, (e, poruke)
    assert abs(e["poluglasovi"][0]["od"] - 8.0) < 0.05 and abs(e["poluglasovi"][0]["do"] - 8.5) < 0.05
    assert sum(vidio) <= (2.5 + 2 * pb.RUB) * SR + UZ
    assert 0 < e["poluglasovi_udio"] < 0.2 and e["poluglasovi_s"] != 99
    assert any("kaskadom" in m and "1 mjesta" in m for m in poruke), poruke
    # bez malog modela (pokvarena instalacija) → greška kaskade → mali put kao i prije (ovdje: nema ni malog)
    monkeypatch.setattr(poluglas, "MODEL", tmp_path / "nema.npz")
    e2, poruke2 = {}, []
    assert poluglas.dopuni_edit(proj, e2, words, ispis=poruke2.append, vjerojatnosti=f) is None
    assert any(m.startswith("[!!] veliki model") for m in poruke2) and "poluglasovi_udio" not in e2


def test_plan_ispis_kaskade():
    """plan.py sažetak kaže „kaskada malog i velikog modela”."""
    import plan
    src = Path(plan.__file__).read_text(encoding="utf-8")
    assert '"kaskada": ", kaskada malog i velikog modela"' in src


# --- simulacija na paketu ----------------------------------------------------------------------------------------

def _paket(rad):
    """Sićušan paket kao iz mjerenje_poluglasova.py: 2 projekta, mel / razina cijele snimke, referenca."""
    import kaskada_poluglasa as kp
    rad.mkdir(parents=True)
    n = int(60 / kp.OKVIR)
    rng = np.random.default_rng(4)
    db = rng.integers(-60, -20, n).astype(np.int8)
    mel = rng.integers(60, 200, (n, 32)).astype(np.uint8)
    np.savez_compressed(rad / "znacajke.npz", db=db, mel=mel)
    pro = [{"ime": "reel00", "pomak": 0.0, "trajanje": 30.0}, {"ime": "reel01", "pomak": 30.0, "trajanje": 30.0}]
    (rad / "projekti.json").write_text(json.dumps({"nacin": "reel", "projekti": pro}), encoding="utf-8")
    ref = {"poluglasovi": [{"s": 5.0, "e": 5.4}, {"s": 40.0, "e": 40.3}, {"s": 29.9, "e": 30.2}]}
    (rad / "poluglasovi.json").write_text(json.dumps(ref), encoding="utf-8")
    for p in pro:
        d = rad / p["ime"] / "projekt"
        d.mkdir(parents=True)
        words = [{"w": "riječ", "s": 1.0, "e": 4.0}, {"w": "druga", "s": 6.0, "e": 9.0}]
        (d / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    return rad


def test_simulacija_paketa(tmp_path, monkeypatch):
    import kaskada_poluglasa as kp
    rad = _paket(tmp_path / "rad")
    prs = kp.projekti(rad)
    assert [len(p["cilj"]) for p in prs] == [1, 1]          # 29,9–30,2 preko granice projekata ne ulazi
    assert all(len(p["p"]) == math.ceil(30.0 / kp.OKVIR) for p in prs)
    # mali model „vidi” samo prvi poluglas
    for p in prs:
        p["p"] = np.zeros_like(p["p"])
    prs[0]["p"][int(5.1 / kp.OKVIR)] = 0.5
    r = kp.simuliraj(prs, 0.02, 1.0)
    assert r["uhvaceno"] == 1 and r["poluglasova"] == 2 and r["odziv"] == 0.5
    assert 0 < r["udio"] < 0.15
    r0 = kp.simuliraj(prs, 0.6, 1.0)
    assert r0["uhvaceno"] == 0 and r0["udio"] == 0
    md = kp.tablica({"x": {(0.02, 1.0): r, (0.6, 1.0): r0}})
    assert "| 0,02 | 1 | 1 / 2 (50 %)" in md and "| 0,6 | 1 | 0 / 2 (0 %) · 0 %" in md
    out = tmp_path / "k.md"
    assert kp.main(["simuliraj", str(rad), "--pragovi", "0.02", "--rubovi", "1", "--md", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("| prag malog")
    assert "| rad | 50 % |" in out.read_text(encoding="utf-8")


def test_simulacija_granice():
    """M18.1b: po važnosti do udjela posla; preskočeno mjesto uhvati mali model samo ako ga on sam reže."""
    import kaskada_poluglasa as kp
    n = int(60 / kp.OKVIR)
    p = np.zeros(n, np.float32)
    p[int(10.0 / kp.OKVIR):int(10.4 / kp.OKVIR)] = 0.95    # jako vjerojatno — i mali ga reže
    p[int(30.0 / kp.OKVIR):int(30.4 / kp.OKVIR)] = 0.9     # vjerojatno — i mali ga reže
    p[int(50.0 / kp.OKVIR):int(50.4 / kp.OKVIR)] = 0.05    # slab trag — mali ga ne reže
    prs = [{"ime": "x", "trajanje": 60.0, "p": p, "words": [],
            "cilj": [(10.0, 10.4), (30.0, 30.4), (50.0, 50.4)]}]
    sve = kp.simuliraj_granicu(prs, 1.0)
    assert (sve["uhvaceno"], sve["velikim"], sve["malim"], sve["lazni"]) == (3, 3, 0, 0)
    dvije = kp.simuliraj_granicu(prs, 0.67)     # 10 s i 30 s velikim, 50 s preskočen — mali ga ne vidi
    assert (dvije["uhvaceno"], dvije["velikim"], dvije["malim"]) == (2, 2, 0)
    jedna = kp.simuliraj_granicu(prs, 0.34)     # samo 10 s velikim; 30 s uhvati mali
    assert (jedna["uhvaceno"], jedna["velikim"], jedna["malim"]) == (2, 1, 1)
    prs[0]["cilj"] = [(10.0, 10.4)]              # 30 s nije poluglas u referenci → lažni rez malog
    assert kp.simuliraj_granicu(prs, 0.34)["lazni"] == 1
    md = kp.tablica_granice({"x": [sve, jedna]})
    assert "| x | 100 % | 3 / 3 (100 %) | 0 | 0 (0,00) |" in md and "| x | 34 % |" in md
    # M18.1c: pravilo proizvoda (udio) — radi dok obrađeno < udio: s 0,34 uzme 10 s, pa 30 s (1/3 < 0,34)
    prs[0]["cilj"] = [(10.0, 10.4), (30.0, 30.4), (50.0, 50.4)]
    zad = kp.simuliraj_granicu(prs, 0.34, pravilo="udio")
    assert (zad["uhvaceno"], zad["velikim"], zad["pravilo"]) == (2, 2, "udio")
    assert "| x | 34 % (SHOFE_POLUGLAS_UDIO=brzo) | 2 / 3 (67 %) |" in kp.tablica_granice({"x": [zad]})


# --- M17.2d2g2: kaskada zadana za dugu snimku, uz granicu vremena -------------------------------------------------

def test_proracun_postavka(monkeypatch):
    monkeypatch.delenv("SHOFE_POLUGLAS_PRORACUN", raising=False)
    assert poluglas.proracun() == poluglas.PRORACUN
    monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", "12,5")
    assert poluglas.proracun() == 12.5
    for v in ("0", "bez"):
        monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", v)
        assert poluglas.proracun() is None
    monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", "brzo")
    assert poluglas.proracun() == poluglas.PRORACUN


def _pisi(d, ime, podaci):
    d.mkdir(parents=True, exist_ok=True)
    (d / ime).write_text(json.dumps(podaci), encoding="utf-8")


def test_karta_s(tmp_path):
    """M18.1b: koliko je karta trajala = transkripcija + govornici + nastupi + analiza (što postoji)."""
    d = tmp_path / "p"
    _pisi(d, "govornici.json", {"trajanje_s": 100.0})
    assert poluglas.karta_s(d) is None                     # bez vremena transkripcije se ne zna
    _pisi(d, "transcript.json", {"words": [], "obrada": {"sekundi": 300.0}})
    assert poluglas.karta_s(d) == 400.0
    _pisi(d, "nastupi.json", {"obrada_s": 40.0})
    _pisi(d, "analiza.json", {"obrada_s": 60.5})
    assert poluglas.karta_s(d) == 500.5
    (d / "analiza.json").write_text("{pokvareno", encoding="utf-8")
    assert poluglas.karta_s(d) == 440.0
    _pisi(d, "nastupi.json", {"obrada_s": "?"})
    assert poluglas.karta_s(d) == 400.0


def test_karta_s_ukupno(tmp_path):
    """M18.1c: `ukupno_s` (cijeli korak od pokretanja Pythona) ima prednost — ako je razuman."""
    d = tmp_path / "p"
    _pisi(d, "transcript.json", {"obrada": {"sekundi": 300.0, "ukupno_s": 312.5}})
    _pisi(d, "govornici.json", {"trajanje_s": 100.0, "ukupno_s": 104.0})
    _pisi(d, "nastupi.json", {"obrada_s": 20.0, "ukupno_s": 21.5})
    _pisi(d, "analiza.json", {"obrada_s": 40.0, "ukupno_s": 42.0})
    assert poluglas.karta_s(d) == 480.0
    _pisi(d, "analiza.json", {"obrada_s": 40.0, "ukupno_s": 3000.0})     # u istom procesu s nečim drugim → staro
    assert poluglas.karta_s(d) == 478.0
    _pisi(d, "analiza.json", {"obrada_s": 40.0, "ukupno_s": 30.0})       # manje od dijela → staro
    assert poluglas.karta_s(d) == 478.0
    _pisi(d, "transcript.json", {"obrada": {"ukupno_s": 250.0}})        # samo novo polje
    assert poluglas.karta_s(d) == 250.0 + 104.0 + 21.5 + 40.0


def test_od_pocetka():
    """M18.1c: trajanje procesa (Windows GetProcessTimes, Linux /proc) — barem od učitavanja common.py."""
    import time
    import common
    a = common.od_pocetka()
    assert a >= time.time() - common._UCITAN - 0.01 and a < 7 * 86400
    time.sleep(0.05)
    assert common.od_pocetka() >= a + 0.04


def test_udio_kaskade(monkeypatch):
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.delenv("SHOFE_POLUGLAS_UDIO", raising=False)
    assert poluglas.udio_kaskade() is None and poluglas.UDIO_KASKADE is None     # zadano: sva mjesta (#216)
    for v, u in (("0,5", 0.5), ("50", 0.5), ("75 %", 0.75), ("1", None), ("100", None), ("sve", None),
                 ("brzo", 0.6), ("0", None), ("x", None)):
        monkeypatch.setenv("SHOFE_POLUGLAS_UDIO", v)
        assert poluglas.udio_kaskade() == u, v
    monkeypatch.setenv("SHOFE_POLUGLAS_UDIO", "0.3")
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "kaskada")                 # izričito: sve
    assert poluglas.udio_kaskade() is None


def test_granica_kaskade(tmp_path, monkeypatch):
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.delenv("SHOFE_POLUGLAS_PRORACUN", raising=False)
    d = tmp_path / "p"
    d.mkdir()
    sat = 3600.0
    assert poluglas.granica_kaskade(d, sat) == (poluglas.PRORACUN * 60, None, "zadano")   # bez karte: 20 min
    _pisi(d, "transcript.json", {"obrada": {"sekundi": 500.0}})
    rez = poluglas.REZERVA_PLAN * 60                                          # 9 s za plan.py nakon kaskade
    assert poluglas.granica_kaskade(d, sat) == (700.0 - rez, 500.0, "karta")   # 20 min − karta − rezerva
    # M18.1c: i ono što je plan.py već radio (dekodiranje, mali model)
    assert poluglas.granica_kaskade(d, sat, plan_s=40.0) == (660.0 - rez, 500.0, "karta")
    _pisi(d, "transcript.json", {"obrada": {"sekundi": 1150.0}})
    assert poluglas.granica_kaskade(d, sat) == (poluglas.PRORACUN_DONJI * 60, 1150.0, "karta")   # barem 3 min
    _pisi(d, "transcript.json", {"obrada": {"sekundi": 10.0}})
    assert poluglas.granica_kaskade(d, 1800.0)[0] == 590.0 - rez / 2          # 30 min: 10 min − karta − rezerva
    monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", "0,5")
    assert poluglas.granica_kaskade(d, sat) == (30.0, None, "postavka")
    monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", "bez")
    assert poluglas.granica_kaskade(d, sat) == (None, None, None)
    monkeypatch.delenv("SHOFE_POLUGLAS_PRORACUN")
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "kaskada")                 # izričito: bez granice
    assert poluglas.granica_kaskade(d, sat) == (None, None, None)


def test_vaznost():
    p = np.zeros(500, np.float32)
    p[100], p[300] = 0.9, 0.1
    assert poluglas.vaznost([(1.0, 3.0), (5.0, 7.0), (8.0, 9.0), (20.0, 30.0)], p) == pytest.approx(
        [0.9, 0.1, 0.0, 0.0])


class _Sat:
    """Lažni sat: model ga pomiče (sekunda računanja po sekundi zvuka)."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_kaskada_po_vaznosti_i_granica():
    """Najvjerojatnija mjesta prva; granica → ostala odluči mali model ("model": "mali"); bez granice sve."""
    rng = np.random.default_rng(3)
    x = 0.02 * rng.normal(size=60 * SR).astype(np.float32)
    for t in (10.0, 30.0, 50.0):
        x[int(t * SR):int((t + 0.5) * SR)] += 0.6
    p_mali = np.zeros(3000, np.float32)
    p_mali[int(10.0 / 0.02):int(10.5 / 0.02)] = 0.95       # mali: 10 s jako vjerojatno, 50 s srednje, 30 s slabo
    p_mali[int(50.0 / 0.02):int(50.5 / 0.02)] = 0.9
    p_mali[int(30.0 / 0.02):int(30.5 / 0.02)] = 0.05
    jezgre = [(9.0, 11.5), (29.0, 31.5), (49.0, 51.5)]
    words = [{"w": "a", "s": 0.5, "e": 8.0}, {"w": "b", "s": 52.0, "e": 59.0}]
    sat, vidio = _Sat(), []

    def f(y):
        vidio.append(len(y))
        sat.t += len(y) / SR
        n = pb.broj_okvira(len(y))
        e = np.array([np.abs(y[i * UZ:(i + 1) * UZ]).mean() for i in range(n)], np.float32)
        return (e > 0.3).astype(np.float32)

    sve, info = poluglas.kaskada(x, words, p_mali, jezgre, vjerojatnosti=f, sat=sat)
    assert info["preskoceno_mjesta"] == 0 and info["obradeno"] == 1.0
    assert [round(z["od"]) for z in sve] == [10, 30, 50] and not any("model" in z for z in sve)
    jedan = sum(vidio) / 3 / SR                  # s računanja po jezgri
    sat.t = 0.0
    dio, info = poluglas.kaskada(x, words, p_mali, jezgre, vjerojatnosti=f, granica_s=2.5 * jedan, sat=sat)
    # stigne do dvije najvjerojatnije (10 s pa 50 s); 30 s (mali: p 0,05 < prag) preskočena → bez reza
    assert info["preskoceno_mjesta"] == 1 and info["obradene"] == [(9.0, 11.5), (49.0, 51.5)]
    assert 0.6 < info["obradeno"] < 0.7
    assert [round(z["od"]) for z in dio] == [10, 50] and not any("model" in z for z in dio)
    sat.t = 0.0
    p_mali[int(30.0 / 0.02):int(30.5 / 0.02)] = 0.8         # sad je i 30 s malom modelu poluglas
    p_mali[int(50.0 / 0.02):int(50.5 / 0.02)] = 0.85
    dio, info = poluglas.kaskada(x, words, p_mali, jezgre, vjerojatnosti=f, granica_s=1.5 * jedan, sat=sat)
    assert info["obradene"] == [(9.0, 11.5)] and info["preskoceno_mjesta"] == 2
    mali = [z for z in dio if z.get("model") == "mali"]
    assert [round(z["od"]) for z in dio] == [10, 30, 50] and len(mali) == 2, dio
    assert all(29.0 <= z["od"] and z["do"] <= 51.5 for z in mali)


def test_kaskada_udio():
    """M18.1c: s `udio` kaskada stane kad je obradila toliki dio posla (najvažnija jezgra uvijek), ostalo mali."""
    rng = np.random.default_rng(4)
    x = 0.02 * rng.normal(size=60 * SR).astype(np.float32)
    for t in (10.0, 30.0, 50.0):
        x[int(t * SR):int((t + 0.5) * SR)] += 0.6
    p_mali = np.zeros(3000, np.float32)
    for t, v in ((10.0, 0.95), (30.0, 0.8), (50.0, 0.9)):
        p_mali[int(t / 0.02):int((t + 0.5) / 0.02)] = v
    jezgre = [(9.0, 11.5), (29.0, 31.5), (49.0, 51.5)]
    words = [{"w": "a", "s": 0.5, "e": 8.0}, {"w": "b", "s": 52.0, "e": 59.0}]

    def f(y):
        n = pb.broj_okvira(len(y))
        e = np.array([np.abs(y[i * UZ:(i + 1) * UZ]).mean() for i in range(n)], np.float32)
        return (e > 0.3).astype(np.float32)

    out, info = poluglas.kaskada(x, words, p_mali, jezgre, vjerojatnosti=f, udio=0.5)
    assert info["obradene"] == [(9.0, 11.5), (49.0, 51.5)]       # 1/3 < 0,5 → i druga po važnosti; 2/3 ≥ 0,5 stop
    assert info["preskoceno_udio"] == 1 and info["preskoceno_granica"] == 0 and info["preskoceno_mjesta"] == 1
    assert [round(z["od"]) for z in out] == [10, 30, 50]
    assert [z.get("model") for z in out] == [None, "mali", None]
    _, info = poluglas.kaskada(x, words, p_mali, [(5.0, 55.0)], vjerojatnosti=f, udio=0.1)
    assert info["obradeno"] == 1.0 and info["preskoceno_mjesta"] == 0   # jedna jezgra: ide uvijek


def _duga_snimka(tmp_path, monkeypatch):
    monkeypatch.delenv("SHOFE_POLUGLASOVI", raising=False)
    monkeypatch.setattr(poluglas, "VELIKI_DO", 10.0)
    rng = np.random.default_rng(5)
    x = 0.03 * rng.normal(size=120 * SR).astype(np.float32)
    x[int(30 * SR):int(30.5 * SR)] += 0.6
    proj = _projekt_wav(tmp_path / "p", x)
    # kandidati po cijeloj snimci → mnogo prozora (dovoljno za odluku)
    monkeypatch.setattr(poluglas, "kandidati_zvuka", lambda x, words, **k: [(5.0, 115.0)])
    words = [{"w": "dobar", "s": 0.5, "e": 29.9}, {"w": "dan", "s": 30.6, "e": 119.0}]
    return proj, words


def _model(spor=0.0):
    import time

    def f(y):
        if spor:
            time.sleep(spor)
        n = pb.broj_okvira(len(y))
        e = np.array([np.abs(y[i * UZ:(i + 1) * UZ]).mean() for i in range(n)], np.float32)
        return (e > 0.3).astype(np.float32)
    return f


def test_zadano_duga_kaskadom(tmp_path, monkeypatch):
    """Bez postavke, duga snimka, brzo računalo → kaskada (veliki model) — zadano od 0.99.38."""
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.delenv("SHOFE_POLUGLAS_PRORACUN", raising=False)
    proj, words = _duga_snimka(tmp_path, monkeypatch)
    e, poruke = {"poluglasovi_proracun": {"stari": 1}}, []
    n = poluglas.dopuni_edit(proj, e, words, ispis=poruke.append, vjerojatnosti=_model())
    assert e["poluglasovi_model"] == "kaskada" and n == 1, (e, poruke)
    assert "poluglasovi_proracun" not in e


def test_zadano_presporo_dio_malim(tmp_path, monkeypatch):
    """M18.1b: zadano + granica premala → kaskada staje, ostatak mjesta odluči mali model; edit
    "poluglasovi_proracun" i poruka. Izričito "kaskada" nema granicu."""
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.setenv("SHOFE_POLUGLAS_UDIO", "100")              # samo granica vremena
    monkeypatch.setenv("SHOFE_POLUGLAS_PRORACUN", "0.5")          # 0,5 s po minuti: 2 min → 1 s ukupno
    proj, words = _duga_snimka(tmp_path, monkeypatch)
    monkeypatch.setattr(poluglas, "kandidati_zvuka",
                        lambda x, words, **k: [(5.0, 25.0), (29.0, 32.0), (40.0, 60.0), (70.0, 115.0)])
    e, poruke = {"poluglasovi_udio": 0.3}, []
    n = poluglas.dopuni_edit(proj, e, words, ispis=poruke.append, vjerojatnosti=_model(spor=0.3))
    assert e["poluglasovi_model"] == "kaskada" and n == sum(z.get("zadrzi") is not True for z in e["poluglasovi"])
    pr = e["poluglasovi_proracun"]
    assert pr["granica_s"] == 1 and pr["izvor"] == "postavka" and pr["mjesta"] == 4
    assert 1 <= pr["preskoceno_mjesta"] <= 3 and 0 < pr["obradeno"] < 1
    assert 0 < e["poluglasovi_udio"] < 1 and e["poluglasovi_s"] > 0
    assert any(m.startswith("[--] veliki model stigao do") for m in poruke), poruke
    assert not any(m.startswith("[!!]") for m in poruke) and "poluglasovi_vaznost" not in e
    assert pr["plan_s"] >= 0
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "kaskada")
    e2 = {}
    poluglas.dopuni_edit(proj, e2, words, ispis=lambda *a: None, vjerojatnosti=_model(spor=0.05))
    assert e2["poluglasovi_model"] == "kaskada" and "poluglasovi_proracun" not in e2


def test_zadano_granica_iz_karte(tmp_path, monkeypatch):
    """Bez postavke: granica = cilj − karta (iz transcript.json); dovoljno vremena → sve velikim modelom."""
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.delenv("SHOFE_POLUGLAS_PRORACUN", raising=False)
    proj, words = _duga_snimka(tmp_path, monkeypatch)
    _pisi(proj, "transcript.json", {"words": words, "obrada": {"sekundi": 5.0}})
    poruke = []
    e = {}
    poluglas.dopuni_edit(proj, e, words, ispis=poruke.append, vjerojatnosti=_model())
    assert e["poluglasovi_model"] == "kaskada" and "poluglasovi_proracun" not in e
    assert any("karta je trajala 5 s" in m for m in poruke), poruke


def test_udio_brzo_po_vaznosti(tmp_path, monkeypatch):
    """M18.1c: SHOFE_POLUGLAS_UDIO=brzo → kaskada radi najviše 60 % posla po važnosti; ostatak mali model,
    edit "poluglasovi_vaznost" (bez "poluglasovi_proracun", granica vremena nije dirnuta). Zadano: sve."""
    for k in ("SHOFE_POLUGLAS_VELIKI", "SHOFE_POLUGLAS_PRORACUN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SHOFE_POLUGLAS_UDIO", "brzo")
    proj, words = _duga_snimka(tmp_path, monkeypatch)
    monkeypatch.setattr(poluglas, "kandidati_zvuka",
                        lambda x, words, **k: [(5.0, 25.0), (29.0, 32.0), (40.0, 100.0), (105.0, 115.0)])
    e, poruke = {"poluglasovi_vaznost": {"stari": 1}}, []
    poluglas.dopuni_edit(proj, e, words, ispis=poruke.append, vjerojatnosti=_model(), plan_s=1.0)
    assert e["poluglasovi_model"] == "kaskada" and "poluglasovi_proracun" not in e
    va = e["poluglasovi_vaznost"]
    assert va["udio"] == 0.6 and va["mjesta"] == 4 and va["preskoceno_mjesta"] == 1   # 105–115 s (najmanje važno)
    assert any("najviše 60 % posla" in m for m in poruke), poruke
    monkeypatch.delenv("SHOFE_POLUGLAS_UDIO")
    e2 = {}
    poluglas.dopuni_edit(proj, e2, words, ispis=lambda *a: None, vjerojatnosti=_model())
    assert "poluglasovi_vaznost" not in e2 and e2["poluglasovi_udio"] > e["poluglasovi_udio"]
