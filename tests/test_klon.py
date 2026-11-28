"""Klon (M5.7c): ista osoba dvaput u kadru (efekt `klon`) i mjera treperenja maske (`osoba.py treperenje`).

Bez modela: raspored klona (strana, veličina, dno/vrh kadra, zrcalo), slaganje (ti ispred klona), efekti.py dodaj,
umetanje na točne sličice uz lažni maskirač, odakle se uzima klon, treperenje na nacrtanim maskama. S pravim
modelom (SHOFE_OSOBA_TEST=1 u CI-ju) render s klonom ne pada."""
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import grafika  # noqa: E402
import osoba  # noqa: E402
from test_osoba import LazniMaskirac, audio_md5, frames, maska_osobe, model_spreman, run  # noqa: E402

FPS = 30


@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    pytest.importorskip("cv2")
    import make_efekti_klip as MK
    proj = MK.make_projekt(tmp_path_factory.mktemp("klon čž"), SCRIPTS)
    run("render.py", proj, "--izlaz", "ref.mp4")
    return proj


# ---------------------------------------------------------------- bez modela
def test_parametri():
    p = osoba.klon_parametri({})
    assert p == {"strana": "auto", "velicina": osoba.KLON_VELICINA, "zrcalo": None, "zamrzni": False, "iz": None}
    p = osoba.klon_parametri({"strana": "LIJEVO", "velicina": 5, "zrcalo": 1, "iz": "12.5"})
    assert p["strana"] == "lijevo" and p["velicina"] == 1.2 and p["zrcalo"] and p["iz"] == 12.5
    assert osoba.klon_parametri({"strana": "gore", "velicina": "x"})["strana"] == "auto"


def _okvir_warp(M, m, W, H):
    import cv2
    w = cv2.warpAffine(m, M, (W, H))
    return osoba.okvir(w)


def test_raspored_klona():
    W, H = 540, 960
    ti = maska_osobe(W, H, cx=0.4, vrh=0.3, glava_r=0.12)              # odrezan dnom, lijevo od sredine
    M, op = osoba.raspored_klona(ti, ti, W, H, osoba.klon_parametri({}))
    assert op["strana"] == "desno" and abs(op["velicina"] - osoba.KLON_VELICINA) < 0.01
    b, k = osoba.okvir(ti), _okvir_warp(M, ti, W, H)
    assert k["cx"] > b["cx"] + 0.15 * W                                 # sa strane
    assert k["x0"] < b["x1"]                                            # malo zalazi iza tebe
    assert k["y1"] >= H - 2                                             # i klon do dna (nema lebdećeg poprsja)
    assert k["y0"] > b["y0"]                                            # manji (dalje)
    # ručno lijevo i zrcalo
    M2, op2 = osoba.raspored_klona(ti, ti, W, H, osoba.klon_parametri({"strana": "lijevo", "zrcalo": True}))
    assert op2["strana"] == "lijevo" and M2[0, 0] < 0
    k2 = _okvir_warp(M2, ti, W, H)
    assert k2["cx"] < b["cx"] and k2["x1"] > 0.45 * (k2["x1"] - k2["x0"])   # barem dio klona u kadru
    # cijela osoba (stopala u kadru): klon na istoj liniji poda
    malo = np.zeros((H, W), np.float32)
    malo[400:800, 300:380] = 1.0
    M3, op3 = osoba.raspored_klona(malo, malo, W, H, osoba.klon_parametri({"velicina": 0.7}))
    k3 = _okvir_warp(M3, malo, W, H)
    assert op3["strana"] == "lijevo" and abs(k3["y1"] - 800) <= 2 and abs((k3["y1"] - k3["y0"]) - 280) <= 3
    # glava odrezana vrhom kadra: klon ne smije imati ravan rez iznad glave → vrh klona na vrhu kadra
    vrh = np.zeros((H, W), np.float32)
    vrh[0:H, 150:330] = 1.0
    M4, _ = osoba.raspored_klona(vrh, vrh, W, H, osoba.klon_parametri({}))
    k4 = _okvir_warp(M4, vrh, W, H)
    assert k4["y0"] <= 1 and k4["y1"] >= H - 2
    with pytest.raises(osoba.Greska, match="ne vidi osobu"):
        osoba.raspored_klona(np.zeros((H, W), np.float32), ti, W, H, osoba.klon_parametri({}))


def test_klon_odrezan_bocnim_rubom():
    """Rame izvan kadra: rez ne smije završiti usred slike — klon se zrcali (auto) i rez ostane na rubu kadra;
    s --bez-zrcala rez se mekano utiša."""
    W, H = 540, 960
    ti = np.zeros((H, W), np.float32)
    ti[300:H, 0:300] = 1.0                                                 # odrezan lijevim rubom i dnom
    M, op = osoba.raspored_klona(ti, ti, W, H, osoba.klon_parametri({}))
    assert op["strana"] == "desno" and op["zrcalo"] and M[0, 0] < 0
    k = _okvir_warp(M, ti, W, H)
    assert k["x1"] >= W - 2                                                # rez je na desnom rubu kadra
    assert not op["ublazi"]["lijevo"] and not op["ublazi"]["desno"]
    M2, op2 = osoba.raspored_klona(ti, ti, W, H, osoba.klon_parametri({"zrcalo": False}))
    assert not op2["zrcalo"] and op2["ublazi"]["lijevo"]                    # rez prema tebi → utišan
    ub = osoba.ublazi_rez(ti, dict(op2["ublazi"], w=W))
    assert ub[500, 0] == 0 and ub[500, 200] == 1.0 and 0 < ub[500, 10] < 1


def test_slaganje_ti_ispred():
    W, H = 270, 480
    fr = np.zeros((H, W, 3), np.uint8)
    fr[:] = (40, 160, 40)                                                # zelena pozadina
    m = maska_osobe(W, H, cx=0.4, vrh=0.3, glava_r=0.12)
    fr[m > 0.5] = (200, 30, 30)                                          # crvena osoba
    M, _ = osoba.raspored_klona(m, m, W, H, osoba.klon_parametri({}))
    src = fr.copy()
    src[m > 0.5] = (30, 30, 220)                                         # klon je plav (iz „drugog trenutka")
    ks, km = osoba.postavi_klon(src, m, M, W, H)
    out = osoba.slozi_klon(fr, m, ks, km, sjena=0.0)
    assert (out[m > 0.99] == fr[m > 0.99]).all()                        # ti ispred
    plavo = (np.abs(out.astype(int) - (30, 30, 220)).max(axis=-1) < 30) & (m < 0.01)
    assert plavo.mean() > 0.05                                           # klon se vidi na pozadini
    sa = osoba.slozi_klon(fr, m, ks, km)                                 # sjena: pozadina uz klon malo tamnija
    zona = (km < 0.01) & (m < 0.01)
    assert sa[zona].astype(int).sum() < fr[zona].astype(int).sum()
    assert (osoba.slozi_klon(fr, m, ks, km, a=0.0) == fr).all()


def test_efekti_dodaj_klon(projekt):
    def ne(*args, poruka):
        r = run("efekti.py", projekt, "dodaj", *args, ok=False)
        assert r.returncode != 0 and poruka in r.stderr, r.stderr

    ne("klon", "1-3", "--strana", "gore", poruka="auto")
    ne("klon", "1-3", "--velicina", "2", poruka="0.4")
    ne("trzaj", "1-2", "--zrcalo", poruka="uz klon")
    ne("trzaj", "1-2", "--iz", "0:03", poruka="uz klon")
    ne("klon", "1-3", "--zrcalo", "--bez-zrcala", poruka="--zrcalo ili --bez-zrcala")
    out = run("efekti.py", projekt, "dodaj", "dvojnik", "1-3").stdout                 # alias
    assert "klon (klon kasni 1 s)" in out
    ne("klon", "2-4", poruka="već je")                                               # dva klona jedan preko drugog
    run("efekti.py", projekt, "dodaj", "klon", "1-3", "--iz", "0:05", "--strana", "lijevo", "--velicina", "0.7",
        "--zrcalo", "--zamrzni", "--zamijeni")
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    e = [x for x in edit["efekti"] if x["tip"] == "klon"]
    assert len(e) == 1
    p = e[0]["parametri"]
    assert p["strana"] == "lijevo" and p["velicina"] == 0.7 and p["zrcalo"] and p["zamrzni"]
    assert 4.5 < p["iz"] < 5.5                                                       # izvorno vrijeme
    pop = run("efekti.py", projekt, "popis").stdout
    assert "klon iz 00:05" in pop and "zamrznut" in pop and "zrcaljen" in pop and "veličina 0.7" in pop
    run("efekti.py", projekt, "makni", "sve")


def test_odakle_klon():
    x = {"id": "E1", "tip": "klon", "s": 3.0, "e": 5.0, "p": {}}
    g, _ = grafika.plan([x], 1.0, FPS)
    assert abs(g[0]["iz_s0"] - 2.0) < 1e-6 and abs(g[0]["iz_s"] - 2.0) < 1e-6         # sekundu ranije
    g, _ = grafika.plan([dict(x, s=0.5, e=2.0)], 1.0, FPS)
    assert abs(g[0]["iz_s0"] - 1.5) < 1e-6                                           # na početku: sekundu kasnije
    g, _ = grafika.plan([dict(x, p={"_iz": 6.0})], 2.0, FPS)
    assert abs(g[0]["iz_s0"] - 3.0) < 1e-6                                           # --iz, brzina 2×


def _gx(p, s=1.0, n=60, iz=2.5):
    return {"id": "E1", "tip": "klon", "s": s, "s0": s, "k0": int(round(s * FPS)), "n": n, "p": p, "fps": 30.0,
            "iz_s": iz, "iz_s0": iz}


def test_umetanje_klona(projekt, monkeypatch, tmp_path):
    vid = tmp_path / "v.mp4"
    shutil.copy2(projekt / "ref.mp4", vid)
    monkeypatch.setattr(osoba, "Maskirac", LazniMaskirac)
    LazniMaskirac.poziva = 0
    D = {"strana": "desno"}
    lines = grafika.umetni(tmp_path, [_gx(D)], vid, 540, 960, FPS, ispis=False)
    assert "Grafika: 1" in lines[0] and "renderirao 1" in lines[0], lines
    a, b = frames(projekt / "ref.mp4"), frames(vid)
    assert len(a) == len(b)
    m = maska_osobe(135, 240, vrh=0.26, glava_r=0.14)
    ti = m > 0.99
    klon = (slice(int(240 * 0.55), int(240 * 0.75)), slice(112, 132))           # desno od tebe
    for i in range(45, 80):                                                        # iza pojavljivanja
        assert float(np.abs(b[i][ti] - a[i][ti]).mean()) < 4, i                    # ti netaknut
        assert float(np.abs(b[i][klon] - a[i][klon]).mean()) > 15, i                # klon desno
    assert float(np.abs(b[31][klon] - a[31][klon]).mean()) < float(np.abs(b[60][klon] - a[60][klon]).mean())
    izvan = [i for i in range(len(a)) if not 30 <= i < 90]
    assert max(float(np.abs(a[i] - b[i]).mean()) for i in izvan) < 1.0
    assert audio_md5(vid) == audio_md5(projekt / "ref.mp4")
    # predmemorija
    shutil.copy2(projekt / "ref.mp4", vid)
    LazniMaskirac.poziva = 0
    assert "renderirao 0" in grafika.umetni(tmp_path, [_gx(D)], vid, 540, 960, FPS, ispis=False)[0]
    assert LazniMaskirac.poziva == 0
    # zamrznut klon: klon ne mijenja sliku (crni „brojač" u izvoru putuje, u zamrznutom klonu stoji)
    shutil.copy2(projekt / "ref.mp4", vid)
    grafika.umetni(tmp_path, [_gx({"zamrzni": True, "strana": "lijevo"})], vid, 540, 960, FPS, ispis=False)
    c = frames(vid)
    lijevo = (slice(int(240 * 0.55), int(240 * 0.75)), slice(3, 23))
    assert float(np.abs(c[60][lijevo] - a[60][lijevo]).mean()) > 15
    # bez osobe: napomena, video isti
    class Prazna(LazniMaskirac):
        def __call__(self, rgb):
            return np.zeros(rgb.shape[:2], np.float32)
    monkeypatch.setattr(osoba, "Maskirac", Prazna)
    shutil.copy2(projekt / "ref.mp4", vid)
    lines = grafika.umetni(tmp_path, [_gx({}, s=3.0, iz=4.0)], vid, 540, 960, FPS, ispis=False)
    assert any("klon E1 nije u videu" in x and "ne vidi osobu" in x for x in lines), lines
    assert float(np.abs(frames(vid)[100] - a[100]).mean()) < 1.0


def test_kadar_klona_iz_zadnjeg_rendera(projekt, monkeypatch, tmp_path):
    g = _gx({})
    hit, note = grafika.za_sliku(tmp_path, [g], 1.5, 540, 960, FPS)
    assert hit is None and "klon E1" in note and "nakon rendera" in note


def test_treperenje():
    import cv2
    W, H = 96, 160
    rng = np.random.default_rng(1)
    bg = rng.integers(0, 255, (H, W, 3)).astype(np.uint8)
    bg = cv2.GaussianBlur(bg, (0, 0), 2)
    fr, ms = [], []
    for j in range(12):                                 # osoba (tekstura) se pomiče 2 px po sličici, maska prati
        m = maska_osobe(W, H, cx=0.35 + 0.02 * j, vrh=0.3, glava_r=0.12)
        m = cv2.GaussianBlur(m, (0, 0), 1.0)
        f = bg.copy()
        f[m > 0.5] = (200, 120, 90)
        f = cv2.GaussianBlur(f, (0, 0), 0.8)
        fr.append(f)
        ms.append(m)
    mirno = osoba.treperenje(ms, np.stack(fr))
    sum_ = [np.clip(m + rng.normal(0, 0.25, m.shape).astype(np.float32) * ((m > 0.05) & (m < 0.95) | (
        cv2.dilate((m > 0.5).astype(np.uint8), np.ones((5, 5), np.uint8)) != cv2.erode(
            (m > 0.5).astype(np.uint8), np.ones((5, 5), np.uint8)))), 0, 1) for m in ms]
    trep = osoba.treperenje(sum_, np.stack(fr))
    assert mirno["treperenje"] < 4 and mirno["ocjena"] == "mirno", mirno
    assert trep["treperenje"] > 8 and trep["ocjena"] == "treperi", trep
    assert osoba.treperenje(ms[:2])["ocjena"] == "prekratko"


# ---------------------------------------------------------------- pravi model
def test_pravi_model_klon(projekt, tmp_path):
    """Pravi MODNet: naredba treperenje radi; render s klonom ne pada (na nacrtanoj osobi: napomena, video isti)."""
    model_spreman()
    r = run("osoba.py", "treperenje", projekt / "ref.mp4", "--od", "1", "--do", "2")
    assert "Treperenje maske" in r.stdout and "%" in r.stdout
    assert (projekt / "ref_treperenje.png").exists()
    run("efekti.py", projekt, "dodaj", "klon", "1-3")
    env = dict(os.environ, SHOFE_HYPERFRAMES=str(projekt / "nema_hf"))
    out = run("render.py", projekt, "--izlaz", "klon.mp4", env=env).stdout
    assert "ne vidi osobu" in out or "Grafika: 1" in out
    a, b = frames(projekt / "ref.mp4"), frames(projekt / "klon.mp4")
    assert len(a) == len(b) and max(float(np.abs(a[i] - b[i]).mean()) for i in range(28)) < 1.0
    assert run("render.py", projekt, "--kadar", "2", env=env).returncode == 0
    run("efekti.py", projekt, "makni", "sve")
