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
    assert poluglas.nacin_za(dugo, ima_model=True) is None               # zadano: duga snimka malim modelom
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
