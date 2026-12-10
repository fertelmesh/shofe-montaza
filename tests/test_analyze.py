"""Testovi karte videa (analyze.py).

Sintetski video s poznatim događajima (generira se ffmpegom, ~13 s, 320x180):
  0–3 s testsrc2 | 3–6 s trake (rez u 3.0) | 6–9 s testsrc2 (rez u 6.0), 7–8 s jako zamućen
  9–11 s skoro crno (tamno) | 11–13 s testsrc2
  zvuk: ton, tišine 4.0–5.5 s i 10.0–11.0 s
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ok:
        assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


def near(a, b, tol):
    return abs(a - b) <= tol


@pytest.fixture(scope="module")
def sint(tmp_path_factory):
    proj = tmp_path_factory.mktemp("analiza čćž") / "moj projekt"
    proj.mkdir()
    src = lambda kind, d: ["-f", "lavfi", "-i", f"{kind}=s=320x180:r=30:d={d}"]
    cmd = ["ffmpeg", "-y", "-v", "error",
           *src("testsrc2", 3), *src("smptehdbars", 3), *src("testsrc2", 1), *src("testsrc2", 1),
           *src("testsrc2", 1), *src("testsrc2", 2), *src("testsrc2", 2),
           "-f", "lavfi", "-i",
           "aevalsrc=0.3*sin(2*PI*440*t)*gt(t\\,0.3)*(1-between(t\\,4\\,5.5))*(1-between(t\\,10\\,11)):s=48000:d=13",
           "-filter_complex",
           "[3:v]boxblur=8:2[b];[5:v]eq=brightness=-0.75[d];"
           "[0:v][1:v][2:v][b][4:v][d][6:v]concat=n=7:v=1:a=0,format=yuv420p[v]",
           "-map", "[v]", "-map", "7:a", "-c:v", "libx264", "-crf", "20", "-c:a", "aac", "-shortest",
           str(proj / "source.mp4")]
    subprocess.run(cmd, check=True)
    (proj / "project.json").write_text(json.dumps({
        "format": "16:9", "width": 320, "height": 180, "fps": 30, "duration": 13.0,
        "clips": [{"file": "a.mp4", "start": 0.0, "dur": 6.0}, {"file": "b.mp4", "start": 6.0, "dur": 7.0}]}),
        encoding="utf-8")
    run("analyze.py", proj)
    return proj


def load(proj):
    return json.loads((proj / "analiza.json").read_text(encoding="utf-8"))


def test_tisine(sint):
    t = load(sint)["tisine"]
    assert len(t) == 2, t
    assert near(t[0]["od"], 4.0, 0.1) and near(t[0]["do"], 5.5, 0.1)
    assert near(t[1]["od"], 10.0, 0.1) and near(t[1]["do"], 11.0, 0.1)


def test_rezovi_i_kadrovi(sint):
    an = load(sint)
    cuts = an["promjene_scene"]
    for expected in (3.0, 6.0):
        assert any(near(c, expected, 0.1) for c in cuts), cuts
    # nema lažnih rezova usred mirnih dijelova
    assert not any(0.2 < c < 2.8 or 11.2 < c < 12.8 for c in cuts), cuts
    assert an["spojevi_klipova"] == [6.0]
    k = an["kadrovi"]
    assert k[0]["od"] == 0.0 and near(k[-1]["do"], 13.0, 0.05)
    assert all(a["do"] == b["od"] for a, b in zip(k, k[1:]))


def test_losi_kadrovi(sint):
    bad = load(sint)["losi_kadrovi"]
    mutno = [b for b in bad if b["razlog"] == "mutno"]
    tamno = [b for b in bad if b["razlog"] == "tamno"]
    assert len(mutno) == 1 and near(mutno[0]["od"], 7.0, 0.25) and near(mutno[0]["do"], 8.0, 0.25), bad
    assert len(tamno) == 1 and near(tamno[0]["od"], 9.0, 0.1) and near(tamno[0]["do"], 11.0, 0.1), bad
    assert not [b for b in bad if b["razlog"] == "presvijetlo"]


def test_zvuk_i_sazetak(sint):
    an = load(sint)
    z = an["zvuk"]
    assert z["glasnoca_lufs"] is not None and -30 < z["glasnoca_lufs"] < -5
    assert z["prag_tisine_db"] < z["govor_db"]
    # bez transkripta: odsječci = dijelovi sa zvukom
    assert an["govor"] is None and len(an["odsjecci"]) == 3
    txt = (sint / "analiza.txt").read_text(encoding="utf-8")
    assert "KARTA VIDEA" in txt and "tamno" in txt and "mutno" in txt


def test_bez_slike(sint, tmp_path):
    p = tmp_path / "p"
    p.mkdir()
    shutil.copy(sint / "source.mp4", p / "source.mp4")
    run("analyze.py", p, "--bez-slike")
    an = load(p)
    assert an["slika"] is None and an["kadrovi"] == [] and len(an["tisine"]) == 2


# ---- s transkriptom (probne snimke + mock riječi, kao test_pipeline)

@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    base = tmp_path_factory.mktemp("karta s govorom")
    proj = base / "shofe_projekt"
    run("prepare.py", FIX / "klip1.mp4", FIX / "klip2.mp4", "--out", proj)
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    mock = json.loads((FIX / "mock_words.json").read_text(encoding="utf-8"))
    off = pj["clips"][1]["start"]
    words = mock["w1"] + [dict(w, s=round(w["s"] + off, 3), e=round(w["e"] + off, 3)) for w in mock["w2"]]
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")
    run("plan.py", proj)
    run("analyze.py", proj)
    return proj


def test_odsjecci_kao_edit(projekt):
    an = load(projekt)
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    assert [(s["id"], s["tekst"]) for s in an["odsjecci"]] == [(s["id"], s["tekst"]) for s in edit["odsjecci"]]
    for s in an["odsjecci"]:
        assert -60 < s["glasnoca_db"] < 0
    g = an["govor"]
    assert 3.0 < g["slogova_u_s"] < 8.0 and g["tempo"] in ("sporo", "normalno", "brzo")
    assert 0.3 < g["udio_govora"] <= 1.0
    assert len(an["spojevi_klipova"]) == 1
    # klip 2 (rešetka) ima manje detalja od klipa 1, ali nije mutan
    assert not [b for b in an["losi_kadrovi"] if b["razlog"] == "mutno"], an["losi_kadrovi"]


def test_claude_dopune_se_cuvaju_i_provjeravaju(projekt):
    p = projekt / "analiza.json"
    an = load(projekt)
    an["teme"] = [{"od": 0.4, "do": 9.3, "naslov": "Uvod i čišćenje klime", "sazetak": "Marko najavljuje temu."}]
    an["trenuci"] = [{"od": 6.4, "do": 9.3, "vrsta": "hook", "ocjena": 4, "opis": "obećanje: očistiti klimu"}]
    p.write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    r = run("analyze.py", projekt, "--provjeri")
    assert "U redu" in r.stdout
    run("analyze.py", projekt, "--bez-slike")      # ponovna analiza čuva Claudeove dopune
    an2 = load(projekt)
    assert an2["teme"] == an["teme"] and an2["trenuci"] == an["trenuci"]
    assert "Uvod i čišćenje klime" in (projekt / "analiza.txt").read_text(encoding="utf-8")
    an2["trenuci"].append({"od": 50, "do": 40, "vrsta": "vic", "opis": ""})
    p.write_text(json.dumps(an2, ensure_ascii=False), encoding="utf-8")
    r = run("analyze.py", projekt, "--provjeri", ok=False)
    assert r.returncode == 1 and "vrsta" in r.stdout and "od" in r.stdout and "opis" in r.stdout


@pytest.mark.parametrize("rijec,slogova", [
    ("Kutine.", 3), ("prst", 1), ("krv", 1), ("trgovina", 4), ("rijeka", 2), ("Hrvatska", 3),
    ("grlo", 2), ("očistiti", 4), ("isključiti", 4), ("je", 1), ("Sunčanom", 3), ("2026", 8)])
def test_slogovi(rijec, slogova):
    from analyze import syllables
    assert syllables(rijec) == slogova


def test_detect_cuts_ignores_motion():
    from analyze import detect_cuts
    # stalno kretanje (~10) bez reza; jedan skok na 60 usred mirnog dijela
    diff = [0.0] + [10.0] * 60 + [1.0] * 30 + [60.0] + [1.0] * 30
    assert detect_cuts(diff, 30) == [round(91 / 30, 2)]


# ---- M7.4b: brža analiza duge snimke (zvuk u jednom prolazu i u pozadini, slika bez B-sličica)

def test_zvuk_u_jednom_prolazu_isti_kao_prije(sint):
    """audio_pass = decode_audio + ebur128 iz jednog dekodiranja: isti uzorci (±1) i iste brojke."""
    import numpy as np
    from analyze import audio_pass, decode_audio, ebur128
    src = sint / "source.mp4"
    samples, ebur = audio_pass(src)
    old = decode_audio(src)
    assert len(samples) == len(old)
    assert int(np.abs(samples.astype(np.int32) - old.astype(np.int32)).max()) <= 1
    assert ebur == ebur128(src) and ebur[0] is not None


def test_zvuk_bez_zvucnog_zapisa(tmp_path):
    from analyze import audio_pass
    v = tmp_path / "bez zvuka.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=1",
                    "-c:v", "libx264", str(v)], check=True)
    assert audio_pass(v) == (None, (None, None, None))


def test_cijeli_mutan_kadar_isto_sa_i_bez_b_slicica():
    """M7.4b: cijeli mutan kadar (rezovi oko njega) ima samo šum kodiranja, a P sličice ga imaju više od B.
    Brojke s CI-ja (Windows, ffmpeg 9.1) za testni mutni kadar 7–8 s: sve sličice 2,2–2,8, bez B 2,2–4,6.
    Kadar je mutan cijeli kad su i njegovi najoštriji trenuci ispod MUTNO_KADAR — isto u oba čitanja."""
    import numpy as np
    from analyze import MUTNO_ABS, MUTNO_KADAR, bad_shots
    t = np.arange(0, 4, 0.2, dtype=np.float32)
    kadar = (t >= 1) & (t < 2)
    scan = {"fps": 30.0, "bright": np.full(120, 120, np.float32), "sharp_t": t}
    sve = np.where(kadar, 0, 1000.0).astype(np.float32)
    sve[kadar] = [2.17, 2.38, 2.80, 2.78, 2.82]
    brzo = sve.copy()
    brzo[kadar] = [2.17, 2.36, 4.01, 4.38, 4.60]
    assert MUTNO_ABS < 4.01 and 4.60 < MUTNO_KADAR
    for sharp in (sve, brzo):
        m = bad_shots(dict(scan, sharp=sharp), 4.0, bounds=[1.0, 2.0])
        assert [(b["razlog"], b["od"], b["do"]) for b in m] == [("mutno", 1.0, 2.0)], m
    # samo prag po sličici (bez pravila kadra) bez B-sličica izgubi kadar: 2 uzorka = 0,4 s < 0,5 s
    assert bad_shots(dict(scan, sharp=brzo), 4.0, bounds=[1.0, 2.0], blur_shot=0) == []
    # kadar bez detalja, ali ne mutan (90. percentil ≥ MUTNO_KADAR) ostaje; mutni trenutak unutar njega se vidi
    jednolik = np.where(kadar, 0, 1000.0).astype(np.float32)
    jednolik[kadar] = [9.0, 2.0, 2.5, 2.2, 11.0]
    m = bad_shots(dict(scan, sharp=jednolik), 4.0, bounds=[1.0, 2.0])
    assert [(b["razlog"], b["od"], b["do"]) for b in m] == [("mutno", 1.2, 1.8)], m
    # mutni kadar bez rezova oko njega nalazi relativni prag kao prije
    assert [b["od"] for b in bad_shots(dict(scan, sharp=brzo), 4.0)] == [1.0]


def test_detect_cuts_s_indeksima_sličica():
    """Bez B-sličica promjena postoji samo za nove sličice; rez je u vremenu svoje sličice."""
    from analyze import detect_cuts
    diff = [0.0] + [1.0] * 20 + [60.0] + [1.0] * 20
    idx = [3 * k for k in range(len(diff))]          # svaka treća sličica je nova (I/P)
    assert detect_cuts(diff, 30, idx=idx) == [round(63 / 30, 2)]
    # najmanji razmak rezova (0,5 s) broji se u sličicama, ne u vrijednostima
    diff2 = [0.0] + [1.0] * 5 + [60.0] + [1.0] * 5 + [60.0] + [1.0] * 10
    assert detect_cuts(diff2, 30, idx=[3 * k for k in range(len(diff2))]) == [0.6, 1.2]
    assert detect_cuts(diff2, 30, idx=[k for k in range(len(diff2))]) == [0.2]


def test_brzo_bez_b_slicica_isti_nalazi(sint, tmp_path):
    """Isti sintetski video čitan bez B-sličica: rezovi, kadrovi i loši dijelovi kao kad se čita sve."""
    from analyze import analyze, scan_video, video_stream_info
    p = tmp_path / "brzo"
    p.mkdir()
    for f in ("source.mp4", "project.json"):
        shutil.copy(sint / f, p / f)
    src = p / "source.mp4"
    info = video_stream_info(src)
    sve, brzo = scan_video(src, info), scan_video(src, info, brzo=True)
    assert len(brzo["bright"]) == len(sve["bright"])            # isti broj sličica → ista vremena
    assert len(brzo["nove"]) < 0.6 * len(sve["nove"])           # B-sličice stvarno preskočene
    assert len(brzo["sharp"]) == len(sve["sharp"])

    an, old = analyze(p, brzo=True), load(sint)
    assert an["slika"]["citanje"] == "bez B-sličica" and old["slika"]["citanje"] == "sve sličice"
    assert len(an["promjene_scene"]) == len(old["promjene_scene"])
    for a, b in zip(an["promjene_scene"], old["promjene_scene"]):
        assert 0 <= a - b <= 0.1 + 1e-9, (an["promjene_scene"], old["promjene_scene"])
    m = (brzo["sharp_t"] > 6.5) & (brzo["sharp_t"] < 8.5)          # oštrina oko mutnog kadra, za poruku pada
    assert [b["razlog"] for b in an["losi_kadrovi"]] == [b["razlog"] for b in old["losi_kadrovi"]], (
        an["losi_kadrovi"], old["losi_kadrovi"], brzo["sharp"][m].round(2).tolist(), sve["sharp"][m].round(2).tolist())
    for a, b in zip(an["losi_kadrovi"], old["losi_kadrovi"]):
        assert near(a["od"], b["od"], 0.2) and near(a["do"], b["do"], 0.2), (an["losi_kadrovi"], old["losi_kadrovi"])
    assert an["tisine"] == old["tisine"] and an["zvuk"] == old["zvuk"]
    assert set(an["vremena"]) - {"smijeh_pljesak"} == {"slika", "zvuk"}   # smijeh_pljesak: ako je model skinut (M16.3)


def test_duga_snimka_sama_bira_brzo(tmp_path):
    """≥ 5 min: slika bez B-sličica; --sve-slicice vraća čitanje svih sličica."""
    p = tmp_path / "duga"
    p.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=96x54:r=10:d=302",
                    "-f", "lavfi", "-i", "sine=f=300:d=302", "-c:v", "libx264", "-preset", "ultrafast",
                    "-bf", "2", "-c:a", "aac", "-shortest", str(p / "source.mp4")], check=True)
    r = run("analyze.py", p)
    an = load(p)
    assert an["slika"]["citanje"] == "bez B-sličica" and "bez B-sličica" in r.stdout
    assert an["kadrovi"] and an["zvuk"]["glasnoca_lufs"] is not None
    run("analyze.py", p, "--sve-slicice")
    assert load(p)["slika"]["citanje"] == "sve sličice"


def test_brzo_rez_na_b_slicici(tmp_path):
    """Bez x264 scenecuta rez padne i na B-sličicu: bez B-sličica vidi se na prvoj I/P nakon njega —
    nikad ranije, najviše 0,1 s kasnije, ni jedan propušten ni lažan; s scenecutom (kao prepare/rezija) točno."""
    import numpy as np
    from analyze import detect_cuts, scan_video, video_stream_info
    segs = [("testsrc2", 2.3), ("mandelbrot", 1.7), ("testsrc2", 2.1), ("smptebars", 1.3),
            ("testsrc2", 2.6), ("mandelbrot", 1.4), ("cellauto=rule=110", 2.2), ("testsrc2", 2.0)]
    args, filt = [], ""
    for j, (k, d) in enumerate(segs):
        args += ["-f", "lavfi", "-t", str(d), "-i", k + (":" if "=" in k else "=") + "s=320x180:r=30"]
        filt += f"[{j}:v]scale=320:180,setsar=1,fps=30,format=yuv420p[v{j}];"
    filt += "".join(f"[v{j}]" for j in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[v]"
    truth = np.cumsum([d for _, d in segs])[:-1]
    for scenecut in ("40", "0"):
        out = tmp_path / f"rezovi {scenecut}.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", filt, "-map", "[v]",
                        "-c:v", "libx264", "-preset", "veryfast", "-x264-params", f"scenecut={scenecut}",
                        str(out)], check=True)
        info = video_stream_info(out)
        sc = scan_video(out, info, brzo=True)
        assert len(sc["bright"]) == info["frames"] and len(sc["nove"]) < 0.6 * info["frames"]
        cuts = np.array(detect_cuts(sc["diff"], sc["fps"], idx=sc["nove"]))
        assert len(cuts) == len(truth), (scenecut, cuts, truth)
        kasni = cuts - truth
        assert (kasni >= -1e-6).all() and (kasni <= 0.1 + 1e-6).all(), (scenecut, cuts, truth)
        if scenecut == "40":
            assert np.allclose(cuts, truth), (cuts, truth)


def test_slot_indices():
    from analyze import slot_indices
    err = ("[Parsed_showinfo_2 @ 0x1] n:   0 pts:      0 pts_time:0       duration: 512\\n"
           "[Parsed_showinfo_2 @ 0x1] n:   1 pts:   1536 pts_time:0.1     duration: 512\\n"
           "[Parsed_showinfo_2 @ 0x1] n:   2 pts:   1600 pts_time:0.104   duration: 512\\n"
           "[Parsed_showinfo_2 @ 0x1] n:   3 pts:   3584 pts_time:0.2333  duration: 512\\n")
    assert slot_indices(err, 30, 4).tolist() == [0, 3, 4, 7]     # strogo rastuće i kad se dvije zaokruže isto
    assert slot_indices("bez ispisa", 30, 3).tolist() == [0, 1, 2]
