"""M4.2: režija podcasta (rezija.py) — tko govori → koja kamera, pravila (najkraći kadar, široki kadar kad
pričaju svi, umetci u monologu, kamera koja ne snima) i cijeli put s tri probne kamere."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import rezija as R  # noqa: E402


# ---------------------------------------------------------------- pravila (bez videa)

def setup(cu=("G1", "G2"), wide=True, od=None, dur=200.0):
    """Lažne kamere na crti glavnog (pocetak 0): krupni po govorniku + široki."""
    od = od or {}
    cams, roles = [], []
    for g in cu:
        n = f"kam{g}.mp4"
        cams.append({"ime": n, "od": od.get(n, 0.0), "do": dur})
        roles.append({"ime": n, "uloga": "krupni", "govornik": g, "osobe": [{"x": .5, "w": .3}]})
    if wide:
        cams.append({"ime": "siroka.mp4", "od": od.get("siroka.mp4", 0.0), "do": dur})
        roles.append({"ime": "siroka.mp4", "uloga": "siroki", "govornik": None,
                      "osobe": [{"x": .3, "w": .1}, {"x": .7, "w": .1}]})
    return cams, roles


def at(shots, t):
    return next(s for s in shots if s["od"] <= t < s["do"])


def check_basic(shots, dur):
    assert shots[0]["od"] == 0 and shots[-1]["do"] == pytest.approx(dur)
    for a, b in zip(shots, shots[1:]):
        assert a["do"] == pytest.approx(b["od"]) and a["kamera"] != b["kamera"]


def test_izmjena_govornika_i_najkraci_kadar():
    segs = [(0.5, 6, "G1"), (6.3, 12, "G2"), (12.4, 18, "G1"), (18.2, 18.7, "G2"),   # „aha" od 0,5 s
            (18.9, 25, "G1"), (25.3, 31, "G2")]
    cams, roles = setup(dur=32)
    shots = R.direct(segs, cams, roles, 0.0, 32.0, {}, "nikad")
    check_basic(shots, 32)
    assert at(shots, 3)["kamera"] == "kamG1.mp4" and at(shots, 9)["kamera"] == "kamG2.mp4"
    assert at(shots, 18.5)["kamera"] == "kamG1.mp4"           # kratko dobacivanje ne prebacuje kadar
    assert at(shots, 28)["kamera"] == "kamG2.mp4"
    assert min(s["do"] - s["od"] for s in shots) >= R.MIN_KADAR - 1e-6
    # rez malo prije prve riječi novog govornika
    cut = next(s["od"] for s in shots if s["kamera"] == "kamG2.mp4")
    assert 6.3 - 0.35 <= cut <= 6.3
    assert "govori G2" in at(shots, 9)["zasto"]


def test_preklapanje_i_brza_izmjena_idu_u_siroki():
    segs = [(0, 8, "G1"), (6, 12, "G2"),                          # 2 s u isti glas
            (14, 20, "G1"),
            (20.2, 21.5, "G2"), (21.7, 23.0, "G1"), (23.2, 24.6, "G2"), (24.8, 26.0, "G1"),   # brza izmjena
            (26.2, 34, "G2")]
    cams, roles = setup(dur=35)
    shots = R.direct(segs, cams, roles, 0.0, 35.0, {}, "nikad")
    check_basic(shots, 35)
    assert at(shots, 7)["kamera"] == "siroka.mp4" and "isti glas" in at(shots, 7)["zasto"]
    assert at(shots, 17)["kamera"] == "kamG1.mp4"
    assert at(shots, 23)["kamera"] == "siroka.mp4" and "izmjena" in at(shots, 23)["zasto"]
    assert at(shots, 31)["kamera"] == "kamG2.mp4"


def test_umetci_u_dugom_monologu():
    segs = [(0.3 + 5 * k, 5 * k + 4.9, "G1") for k in range(28)] + [(140.5, 150, "G2")]
    cams, roles = setup(dur=151)
    n = {}
    for u in ("nikad", "rijetko", "povremeno", "cesto"):
        shots = R.direct(segs, cams, roles, 0.0, 151.0, {}, u)
        check_basic(shots, 151)
        cut = [s for s in shots if s["zasto"] == R.RAZLOZI[R.R_UMETAK]]
        assert all(s["kamera"] == "siroka.mp4" for s in cut)
        assert all(abs(s["do"] - s["od"] - R.UMETAK_TRAJANJE) < 0.11 for s in cut)
        n[u] = len(cut)
    assert n["nikad"] == 0 and 1 <= n["rijetko"] < n["povremeno"] < n["cesto"]
    assert n["rijetko"] == 2 and n["povremeno"] in (3, 4)    # 140 s monologa: svakih 45 / 30 s
    # umetak na pauzi između rečenica kad je ima blizu
    shots = R.direct(segs, cams, roles, 0.0, 151.0, {}, "povremeno")
    cut = [s for s in shots if s["zasto"] == R.RAZLOZI[R.R_UMETAK]]
    on_pause = [any(5 * k + 4.85 <= s["od"] <= 5 * k + 5.35 for k in range(28)) for s in cut]
    assert sum(on_pause) >= len(cut) - 1          # zadnji je preblizu kraju monologa da bi tražio pauzu


def test_bez_sirokog_umetak_je_reakcija_drugoga():
    segs = [(0.3, 70, "G1"), (70.3, 80, "G2"), (78, 80, "G1")]
    cams, roles = setup(wide=False, dur=81)
    shots = R.direct(segs, cams, roles, 0.0, 81.0, {}, "povremeno")
    check_basic(shots, 81)
    cut = [s for s in shots if s["zasto"] == R.RAZLOZI[R.R_UMETAK]]
    assert cut and all(s["kamera"] == "kamG2.mp4" for s in cut)
    assert all(s["kamera"] is not None for s in shots)


def test_gost_bez_kamere_tisina_i_kamera_koja_ne_snima():
    segs = [(0.5, 9, "G1"), (9.3, 15, "G3"), (15.3, 22, "G2"), (30, 40, "G1")]   # tišina 22–30
    cams, roles = setup(dur=41, od={"kamG1.mp4": 10.0})                          # kamera G1 krenula na 10 s
    shots = R.direct(segs, cams, roles, 0.0, 41.0, {"G1": "Marko"}, "nikad")
    check_basic(shots, 41)
    assert at(shots, 5)["kamera"] == "siroka.mp4"                                # G1 govori, njegova ne snima
    assert "ne snima" in at(shots, 5)["zasto"] and "Marko" in at(shots, 5)["zasto"]
    assert at(shots, 12)["kamera"] == "siroka.mp4"                               # G3 nema kameru
    assert at(shots, 18)["kamera"] == "kamG2.mp4"
    assert at(shots, 26)["kamera"] == "siroka.mp4" and at(shots, 26)["zasto"] == "tišina"
    assert at(shots, 35)["kamera"] == "kamG1.mp4"


def test_bez_govornika_sve_siroko_i_crno_bez_kamera():
    cams, roles = setup(dur=20)
    shots = R.direct([], cams, roles, 0.0, 20.0, {}, "povremeno")
    assert [s["kamera"] for s in shots] == ["siroka.mp4"]
    cams = [{"ime": "a.mp4", "od": 5.0, "do": 20.0}]
    roles = [{"ime": "a.mp4", "uloga": "krupni", "govornik": "G1", "osobe": []}]
    shots = R.direct([(1, 19, "G1")], cams, roles, 0.0, 20.0, {}, "nikad")
    assert shots[0]["kamera"] is None and shots[0]["uloga"] == "crno"
    assert at(shots, 10)["kamera"] == "a.mp4"


def test_rucne_kamere():
    cams = [{"ime": "kamera1.mp4"}, {"ime": "Kamera2.MP4"}, {"ime": "auto.mp4"}]
    names = {"G1": "Marko", "G2": "Ivan"}
    m = R.parse_manual("kamera1=marko, kamera2.mp4=G2 ,auto=siroki", cams, names)
    assert m == {"kamera1.mp4": ("krupni", "G1"), "Kamera2.MP4": ("krupni", "G2"), "auto.mp4": ("siroki", None)}
    assert R.parse_manual("auto.mp4=ostalo", cams, names) == {"auto.mp4": ("bez_lica", None)}
    with pytest.raises(SystemExit):
        R.parse_manual("kamera9=G1", cams, names)
    with pytest.raises(SystemExit):
        R.parse_manual("kamera1=Pero", cams, names)


def test_prozori_za_lica():
    segs = [(t, t + 4, "G1" if (t // 5) % 2 else "G2") for t in range(0, 300, 5)]
    w = R.pick_windows(10.0, 290.0, segs)
    assert len(w) == R.PROZORA and all(10 <= x <= 290 - R.PROZOR for x in w)
    assert w == sorted(w) and w[-1] - w[0] > 200                    # raspoređeni po cijeloj snimci
    assert R.pick_windows(3.0, 12.0, segs) == [3.0]


# ---------------------------------------------------------------- cijeli put s tri kamere

def run(script, *args):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r.stdout


def streams(video):
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(video)],
                                  capture_output=True, text=True, check=True).stdout)
    return (next(s for s in d["streams"] if s["codec_type"] == "video"),
            next(s for s in d["streams"] if s["codec_type"] == "audio"))


def pixel(video, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "crop=40:40:10:10,scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout[:3], np.uint8).astype(int)


@pytest.fixture(scope="module")
def podcast(tmp_path_factory):
    pytest.importorskip("cv2")
    """Probna epizoda podcasta poslije prve režije (radna skica, bez govornika). Kad testovi idu usporedno,
    skica je zajednička s probnom epizodom iz conftest.py (M7.3b4b): ovdje vlastita kopija snimki i projekta
    (test mijenja vrijeme izmjene kamere)."""
    import make_rezija as MR
    from conftest import napravi_skicu, preseli, zajednicka_skica
    base = tmp_path_factory.mktemp("rezija")
    skica = zajednicka_skica(tmp_path_factory)
    if skica is not None:
        proj = preseli(skica, skica.parent / "Sunčani4M snimke", base, "podcast", "snimke")
        return MR, proj, (skica.parent / "rezija.txt").read_text(encoding="utf-8")
    proj = napravi_skicu(base)
    return MR, proj, (base / "rezija.txt").read_text(encoding="utf-8")


def cam_at(proj, t):
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    return at(rez["kadrovi"], t)["kamera"]


def test_prvo_pokretanje_bez_govornika(podcast):
    MR, proj, first = podcast
    assert "transcribe.py" in first and "govornici.py" in first
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    assert pj["format"] == "16:9" and pj["clips"] == [] and pj["podcast"]["pocetak"] == 0.0
    assert pj["duration"] == pytest.approx(55.6, abs=0.05)
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    assert [s["kamera"] for s in rez["kadrovi"]] == ["siroka.mp4"]
    # M7.3c: bez govornika samo radna skica (mala slika), zvuk cijel; project.json ima punu veličinu programa
    assert "RADNA SKICA" in first and rez["skica"] is True and pj["podcast"]["skica"] is True
    assert (pj["width"], pj["height"]) == (1920, 1080)
    v, a = streams(proj / "source.mp4")
    assert (int(v["width"]), int(v["height"])) == (640, 360)
    assert float(v["duration"]) == pytest.approx(55.6, abs=0.05)
    assert float(a["duration"]) == pytest.approx(55.6, abs=0.06) and int(a["sample_rate"]) == 48000
    # render.py ne radi iz skice (Marko bi dobio mutnu epizodu); kopija da ostali testovi nemaju edit/transkript
    kop = proj.parent / "skica_render"
    kop.mkdir(exist_ok=True)
    for n in ("project.json", "source.mp4"):
        shutil.copy2(proj / n, kop / n)
    (kop / "transcript.json").write_text('{"words": []}', encoding="utf-8")
    (kop / "edit.json").write_text("{}", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "render.py"), str(kop)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode != 0 and "radna skica" in (r.stdout + r.stderr)


def test_kamere_prate_govornika(podcast):
    MR, proj, _ = podcast
    MR.govornici_json(proj)
    out = run("rezija.py", proj)
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    roles = {r["ime"]: (r["uloga"], r["govornik"]) for r in rez["kamere"]}
    assert roles == {"kamA.mp4": ("krupni", "G1"), "kamB.mp4": ("krupni", "G2"), "siroka.mp4": ("siroki", None)}
    assert "Marko (G1)" in out and "G3 nema svoju kameru" in out
    # svaka rečenica (sredina) na pravoj kameri
    for a, b, g in MR.truth():
        t = (a + b) / 2
        want = {"A": "kamA.mp4", "B": "kamB.mp4" if t < 44.9 else "siroka.mp4", "C": "siroka.mp4"}[g]
        if g == "C" and b - a < 2:
            continue                                            # kratka upadica ne mijenja kadar
        assert cam_at(proj, t) == want, (a, b, g, cam_at(proj, t))
    assert cam_at(proj, 1.0) == "siroka.mp4"                    # kamA krenula tek na 2 s
    for s in rez["kadrovi"]:
        e = next(r for r in rez["kamere"] if r["ime"] == s["kamera"])
        assert e["od"] - 1e-6 <= s["od"] and s["do"] <= e["do"] + 1e-6   # kamera stvarno snima
    assert min(s["do"] - s["od"] for s in rez["kadrovi"]) >= R.MIN_KADAR - 1e-6
    assert (proj / "rezija.png").stat().st_size > 10000 and (proj / "rezija.txt").exists()
    # program: trajanje, zvuk glavnog i boja pozadine kamere u sredini rečenica
    src = proj / "source.mp4"
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(src)],
                                  capture_output=True, text=True, check=True).stdout)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    a = next(s for s in d["streams"] if s["codec_type"] == "audio")
    assert (int(v["width"]), int(v["height"])) == (1920, 1080)
    assert float(v["duration"]) == pytest.approx(55.6, abs=0.05)
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    assert "skica" not in pj["podcast"] and "skica" not in rez                  # s govornicima puni program
    assert float(a["duration"]) == pytest.approx(55.6, abs=0.06)
    for t, cam in ((7.4, "kamB.mp4"), (11.6, "kamA.mp4"), (21.0, "siroka.mp4"), (48.4, "kamA.mp4"),
                   (52.6, "siroka.mp4")):
        want = np.array(MR.BOJE[cam][::-1])
        got = pixel(src, t)
        others = [np.abs(np.array(c[::-1]) - got).sum() for k, c in MR.BOJE.items() if k != cam]
        assert np.abs(want - got).sum() < min(others), (t, cam, got)


def kadrovi_u_tmp(proj):
    return sorted(p.name for p in (proj / "_tmp" / "rezija").glob("k_*.mp4"))


def test_ponovna_rezija_kodira_samo_promijenjene_kadrove(podcast, tmp_path):
    """M7.3b: ista režija ne dira source.mp4; promijenjena kodira samo nove kadrove, a program je isti kao da je
    sve kodirano iznova."""
    MR, proj, _ = podcast
    src = proj / "source.mp4"
    before = src.stat().st_mtime_ns
    n_before = len(kadrovi_u_tmp(proj))
    out = run("rezija.py", proj)
    assert "Program je isti kao zadnji put" in out and src.stat().st_mtime_ns == before
    assert "Kadrova" in out and "kodiram 0" in out
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    assert len(kadrovi_u_tmp(proj)) == n_before == len(rez["kadrovi"])

    # dulji najkraći kadar: dio kadrova se mijenja, ostali se uzmu spremljeni
    out = run("rezija.py", proj, "--min-kadar", "4")
    rez2 = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    m = re.search(r"Kadrova (\d+): (\d+) već kodiranih \(nepromijenjeni\), kodiram (\d+)", out)
    assert m, out
    ukupno, spremljeni, novi = map(int, m.groups())
    assert ukupno == len(rez2["kadrovi"]) and spremljeni >= 3 and 1 <= novi < ukupno
    stari = {(s["od"], s["do"], s["kamera"]) for s in rez["kadrovi"]}
    assert spremljeni == sum((s["od"], s["do"], s["kamera"]) in stari for s in rez2["kadrovi"])
    assert len(kadrovi_u_tmp(proj)) == len(rez2["kadrovi"])          # nekorišteni kadrovi obrisani
    assert src.stat().st_mtime_ns != before
    assert not list((proj / "_tmp" / "rezija").glob("_k_*")) and not (proj / "_tmp" / "rezija" / "slika.mp4").exists()

    # isti program kao iz prazne mape (sve kodirano iznova): iste sličice
    svjez = tmp_path / "svjez"
    shutil.copytree(proj, svjez, ignore=shutil.ignore_patterns("_tmp", "isjecci"))
    out = run("rezija.py", svjez)
    assert "već kodiranih" not in out

    def sl(p):
        return subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v:0", "-f", "framemd5", "-"],
                              capture_output=True, text=True, check=True).stdout.splitlines()[-1700:]
    a, b = sl(src), sl(svjez / "source.mp4")
    assert len(a) == len(b) and a == b
    for t, cam in ((7.4, "kamB.mp4"), (11.6, "kamA.mp4"), (48.4, "kamA.mp4")):
        want = np.array(MR.BOJE[cam][::-1])
        got = pixel(src, t)
        others = [np.abs(np.array(c[::-1]) - got).sum() for k, c in MR.BOJE.items() if k != cam]
        assert np.abs(want - got).sum() < min(others), (t, cam, got)
    run("rezija.py", proj, "--min-kadar", str(R.MIN_KADAR))          # vrati zadano za sljedeće testove


def test_prekinuto_kodiranje_kadra_se_ne_koristi(podcast):
    """Ostatak prekinutog kodiranja (_k_…) se briše, a kadar kojeg nema kodira se ponovo."""
    MR, proj, _ = podcast
    tmp = proj / "_tmp" / "rezija"
    imena = kadrovi_u_tmp(proj)
    (tmp / imena[0]).replace(tmp / ("_" + imena[0]))                 # kao da je laptop zaspao usred kodiranja
    out = run("rezija.py", proj)
    assert "kodiram 1 " in out, out
    assert kadrovi_u_tmp(proj) == imena and not list(tmp.glob("_k_*"))


def test_otisak_kadra():
    """Ime spremljenog kadra ovisi o svemu što mijenja sliku, i samo o tome."""
    cams = [{"ime": "a.mp4", "datoteka": __file__, "od": 0.0, "do": 100.0, "pomak": 0.0}]
    roles = [{"ime": "a.mp4", "crop_x": 0.5, "crop_y": 0.4}]
    shots = [{"od": 0.0, "do": 4.0, "kamera": "a.mp4"}, {"od": 4.0, "do": 6.0, "kamera": None},
             {"od": 6.0, "do": 9.0, "kamera": "a.mp4"}]
    j = R.shot_jobs(shots, cams, roles, 0.0, 1920, 1080, 30)
    assert [x["nfr"] for x in j] == [120, 60, 90] and len({x["ime"] for x in j}) == 3
    # isti kadar na drugom mjestu u popisu (npr. ispred njega umetnut novi kadar) = isto ime
    j2 = R.shot_jobs([{"od": 0.0, "do": 2.0, "kamera": None}] + shots[2:], cams, roles, 0.0, 1920, 1080, 30)
    assert j2[1]["ime"] == j[2]["ime"]
    assert R.shot_jobs(shots, cams, [{**roles[0], "crop_x": 0.3}], 0.0, 1920, 1080, 30)[0]["ime"] != j[0]["ime"]
    assert R.shot_jobs(shots, cams, roles, 0.0, 1280, 720, 30)[0]["ime"] != j[0]["ime"]
    assert R.shot_jobs(shots, cams, roles, 0.5, 1920, 1080, 30)[0]["ime"] != j[0]["ime"]    # drugi trenutak
    assert R.shot_jobs(shots, cams, roles, 0.5, 1920, 1080, 30)[1]["ime"] == j[1]["ime"]    # crno je crno
    drugi = [{**cams[0], "datoteka": str(Path(__file__).with_name("conftest.py"))}]
    assert R.shot_jobs(shots, drugi, roles, 0.0, 1920, 1080, 30)[0]["ime"] != j[0]["ime"]
    # radna skica (M7.3c) nikad ne zamijeni pravi kadar iste veličine; zadano = puni kod
    assert R.shot_jobs(shots, cams, roles, 0.0, 1920, 1080, 30, R.KOD_PUNI) == j
    sk = R.shot_jobs(shots, cams, roles, 0.0, 1920, 1080, 30, R.KOD_SKICA)
    assert not {x["ime"] for x in sk} & {x["ime"] for x in j}


def test_velicina_skice():
    assert R.velicina_skice(1920, 1080) == (640, 360)
    assert R.velicina_skice(1080, 1920) == (360, 640)
    assert R.velicina_skice(1080, 1080) == (360, 360)
    assert R.velicina_skice(1080, 1350) == (360, 450)


def test_skica_kljucne_slicice_u_pravom_trenutku(tmp_path):
    """Skica čita samo ključne sličice: u svakom trenutku stoji zadnja ključna do tog trenutka, nikad kasnija
    (s točnim traženjem slika bi kasnila do jednog GOP-a), a duljina je točna i kad je kadar duži od snimke."""
    boje = ["red", "green", "blue", "yellow", "white", "black"]
    ins = [a for b in boje for a in ("-f", "lavfi", "-i", f"color=c={b}:s=160x90:r=25:d=1")]
    src = tmp_path / "kam.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                    "".join(f"[{i}]" for i in range(6)) + "concat=n=6,format=yuv420p", "-c:v", "libx264",
                    "-g", "50", "-keyint_min", "50", "-sc_threshold", "0", str(src)], check=True)   # ključne 0, 2, 4 s
    job = {"ime": "k_test.mp4", "nfr": 240, "kamera": "kam.mp4", "datoteka": src, "ts": 3.0, "cx": 0.5, "cy": 0.5}
    R.encode_shot(job, tmp_path, 64, 36, 30, R.KOD_SKICA)
    out = tmp_path / "k_test.mp4"
    v, = [s for s in json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(out)],
        capture_output=True, text=True, check=True).stdout)["streams"]]
    assert int(v["nb_frames"]) == 240 and (int(v["width"]), int(v["height"])) == (64, 36)
    rgb = {"blue": (0, 0, 255), "white": (255, 255, 255)}
    for t, b in ((0.2, "blue"), (0.9, "blue"), (1.2, "white"), (2.5, "white"), (7.5, "white")):        # snimka traje do 3 s kadra
        got = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf",
                              "scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout[:3]
        assert np.abs(np.array(list(got)) - rgb[b]).sum() < 60, (t, b, list(got))


def test_kadar_slika_u_trenutku_zvuka(tmp_path):
    """M14.2b: kamera 25 sl/s, kadar 30 sl/s od trenutka ts koji nije na sličici kamere — bljesak u kadru mora biti
    na sličici najbližoj pravom trenutku (±½ sličice), a ne do 40 ms ranije (fps je krenuo od prve sličice kamere
    iza ts pa je mp4 to pomaknuo na 0 → slika ispred zvuka)."""
    src = tmp_path / "kam.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x404040:s=160x90:r=25:d=5",
                    "-vf", "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='between(t,2.0,2.03)'",
                    "-c:v", "libx264", "-g", "50", "-pix_fmt", "yuv420p", str(src)], check=True)   # bljesak 2,00 s
    greske = []
    for k in range(10):
        ts = round(1.0 + k * 0.0084, 4)
        job = {"ime": f"k_{k}.mp4", "nfr": 60, "kamera": "kam.mp4", "datoteka": src, "ts": ts, "cx": 0.5, "cy": 0.5}
        R.encode_shot(job, tmp_path, 64, 36, 30)
        y = np.frombuffer(subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(tmp_path / job["ime"]), "-vf", "scale=4:4,format=gray", "-f",
             "rawvideo", "-"], capture_output=True, check=True).stdout, np.uint8).reshape(-1, 16).mean(axis=1)
        assert len(y) == 60
        greske.append((int(np.argmax(y > 200)) - (2.0 - ts) * 30) / 30 * 1000)     # ms, + = slika kasni
    assert max(abs(g) for g in greske) <= 1000 / 30 / 2 + 1, greske
    assert abs(float(np.mean(greske))) <= 8, greske


def test_rucno_i_samo_analiza(podcast):
    MR, proj, _ = podcast
    before = (proj / "source.mp4").stat().st_mtime
    out = run("rezija.py", proj, "--kamere", "kamB.mp4=Marko", "--analiza", "--umetci", "nikad")
    assert "RUČNO" in out and (proj / "source.mp4").stat().st_mtime == before
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    assert rez["rucno"] == {"kamB.mp4": ["krupni", "G1"]} and rez["umetci"] == "nikad"
    assert cam_at(proj, 7.4) == "siroka.mp4"                    # Ivan više nema svoju kameru
    # ručna oznaka ostaje i kad se pokrene ponovno bez --kamere
    run("rezija.py", proj, "--analiza")
    rez = json.loads((proj / "rezija.json").read_text(encoding="utf-8"))
    assert next(r for r in rez["kamere"] if r["ime"] == "kamB.mp4")["govornik"] == "G1"


# ---------------------------------------------------------------- M7.3b2: zapamćeno traženje lica

def test_otisak_lica():
    """Otisak traženja lica ovisi o kameri, sinkronizaciji, odsječcima govornika i dijelu epizode — ne o imenima."""
    e = {"ime": "a.mp4", "datoteka": __file__, "od": 0.0, "do": 100.0, "pomak": 0.0, "w": 1920, "h": 1080}
    segs = [(1.0, 4.0, "G1"), (4.5, 9.0, "G2")]
    k = R.faces_key(e, segs, 0.0, 100.0)
    assert k == R.faces_key(dict(e), list(segs), 0.0, 100.0)
    assert R.faces_key({**e, "pomak": 0.5}, segs, 0.0, 100.0) != k                  # nova sinkronizacija
    assert R.faces_key(e, segs[:1], 0.0, 100.0) != k                                 # drugi govornici
    assert R.faces_key(e, [(1.0, 4.0, "G1"), (4.5, 9.0, "G1")], 0.0, 100.0) != k
    assert R.faces_key(e, segs, 0.5, 99.5) != k                                      # drugi dio epizode
    drugi = {**e, "datoteka": str(Path(__file__).with_name("conftest.py"))}
    assert R.faces_key(drugi, segs, 0.0, 100.0) != k


def lica_json(proj):
    return json.loads((proj / "_tmp" / "rezija" / "lica.json").read_text(encoding="utf-8"))


def trazeno(out):
    """Kamere za koje je ova režija stvarno tražila lica (ispis analyse_camera: „N prozora")."""
    return sorted(re.findall(r"^\s+(\S+\.mp4): \d+ prozora", out, re.M))


def test_ponovna_rezija_ne_trazi_lica_ponovo(podcast):
    """Iste kamere i isti odsječci govornika → uloge kamera iz _tmp/rezija/lica.json, bez traženja lica; promjena
    govornika, datoteke kamere, --lica-iznova ili pokvarena datoteka → traži se ponovo."""
    MR, proj, _ = podcast
    MR.govornici_json(proj)
    rp = proj / "rezija.json"
    rez0 = json.loads(rp.read_text(encoding="utf-8"))
    # ručna oznaka iz prethodnog testa se briše da sve tri kamere idu automatski
    rez0["rucno"] = {}
    rp.write_text(json.dumps(rez0, ensure_ascii=False), encoding="utf-8")
    out = run("rezija.py", proj, "--analiza", "--lica-iznova")
    assert trazeno(out) == ["kamA.mp4", "kamB.mp4", "siroka.mp4"]
    uloge = {r["ime"]: (r["uloga"], r["govornik"], r["osobe"], r["lice_y"])
             for r in json.loads(rp.read_text(encoding="utf-8"))["kamere"]}
    assert set(lica_json(proj)) == {"kamA.mp4", "kamB.mp4", "siroka.mp4"}

    # preimenovan govornik + druga postavka režije: lica se ne traže, uloge iste
    MR.govornici_json(proj, imena=False)
    out = run("rezija.py", proj, "--analiza", "--umetci", "cesto")
    assert trazeno(out) == [] and out.count("zapamćeno →") == 3, out
    assert "lica se ne traže ponovo" in out
    rez = json.loads(rp.read_text(encoding="utf-8"))
    assert {r["ime"]: (r["uloga"], r["govornik"], r["osobe"], r["lice_y"]) for r in rez["kamere"]} == uloge
    assert rez["umetci"] == "cesto"

    # promijenjena jedna kamera (nova datoteka / vrijeme izmjene) → samo ona se traži ponovo
    kam = next(e for e in json.loads((proj / "sinkro.json").read_text(encoding="utf-8"))["izvori"]
               if e["ime"] == "kamA.mp4")
    p = Path(kam["datoteka"])
    if not p.is_absolute():
        p = proj / p
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    out = run("rezija.py", proj, "--analiza")
    assert trazeno(out) == ["kamA.mp4"], out

    # drugi odsječci govornika (nova diarizacija) → sve kamere ponovo
    g = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    g["odsjecci"] = g["odsjecci"][:-1]
    (proj / "govornici.json").write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    out = run("rezija.py", proj, "--analiza")
    assert trazeno(out) == ["kamA.mp4", "kamB.mp4", "siroka.mp4"]

    # pokvarena datoteka ne ruši režiju
    (proj / "_tmp" / "rezija" / "lica.json").write_text("{ne valja", encoding="utf-8")
    out = run("rezija.py", proj, "--analiza")
    assert len(trazeno(out)) == 3 and set(lica_json(proj)) == {"kamA.mp4", "kamB.mp4", "siroka.mp4"}

    # vrati stanje za ostale testove (zadani umetci, imena)
    MR.govornici_json(proj)
    run("rezija.py", proj, "--analiza", "--umetci", "povremeno")


def test_slika_rezije_sat_s_kratkim_kadrovima(tmp_path, monkeypatch):
    """M7.3d1: u epizodi od sat vremena kadar od 1 s u pjesmi (rez na udarac) širok je ~0,4 px; rezija.png
    je padala s „x1 must be greater than or equal to x0" (lanac.yml, Windows). Sad svaka traka ima ≥ 1 px."""
    pytest.importorskip("PIL")
    monkeypatch.setattr(R, "thumb", lambda *a, **k: None)
    dur = 3600.0
    cams = [{"ime": "siroka.mp4", "datoteka": "x", "pomak": 0.0}, {"ime": "kamA.mp4", "datoteka": "x", "pomak": 0.0}]
    kadrovi, t, i = [], 0.0, 0
    while t < dur:
        d = 1.0 if 1800 <= t < 1920 else 30.0          # dvije minute pjesme s rezom svake sekunde
        kadrovi.append({"od": t, "do": min(dur, t + d), "kamera": cams[i % 2]["ime"],
                        "zasto": R.RAZLOZI[R.R_UMETAK if i % 7 == 0 else R.R_PJESMA]})
        t, i = t + d, i + 1
    kadrovi.append({"od": 100.0, "do": 100.0, "kamera": "kamA.mp4", "zasto": R.RAZLOZI[R.R_GOVORI]})  # prazan
    rez = {"trajanje": dur, "pocetak": 0.0, "kadrovi": kadrovi,
           "kamere": [{"ime": "siroka.mp4", "uloga": "siroki", "od": 0, "do": dur},
                      {"ime": "kamA.mp4", "uloga": "krupni", "govornik": "G1", "od": 0, "do": dur}],
           "pjesme": [{"id": "P1", "od": 1800.0, "do": 1920.0}, {"id": "P2", "od": 2000.0, "do": 2000.5}]}
    segs = [(10.0, 10.2, "G1"), (20.0, 50.0, "G2")]
    out = tmp_path / "rezija.png"
    R.draw_png(tmp_path, rez, cams, segs, {}, out)
    assert out.exists() and out.stat().st_size > 1000
    assert R._traka(150, 5.0, 5.0, 0.4) == (152.0, 152.0)
    x0, x1 = R._traka(150, 1800, 1801, 0.396)
    assert x1 >= x0
