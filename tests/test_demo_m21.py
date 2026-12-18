"""M21.4a: demo za pregled M21 (tests/make_demo_m21.py) — titl iz auta prije i sada, i što Shofe sluša."""
import json
import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m21 as D  # noqa: E402


def test_podaci_iz_fixtures():
    """Isječak reela 1 (misli 2–5): prije M21 5 krivih / ispuštenih riječi, sada 1; bez pokušaja u videu."""
    d = D.podaci()
    p, s = d["prije"]["ocjena"], d["sada"]["ocjena"]
    assert p["krivih"] + p["ispustenih"] == 5 and s["krivih"] + s["ispustenih"] == 1
    assert p["pokusaja"] == s["pokusaja"] == 0
    assert d["referenca"].startswith("Za tu tradiciju") and d["referenca"].endswith("originalni scenarij.")
    # A / B: ista rečenica kako ju je motor zapisao prije i sada (prije Claudea)
    assert d["prije"]["ab_izvorni"].startswith("fotografiju, montažu, organik")
    assert d["sada"]["ab_izvorni"].startswith("kostimografiju, montažu, originalnu glazbu, produkciju, obradu zvuka")
    for v in D.VERZIJE:
        for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
            assert [w for w, _ in ws] == o["tekst"].split()


def test_isjecak_ne_reze_odsjecak():
    """Rubovi isječka su u stanci: nijedan zadržani odsječak ni prije ni sada ne prelazi OD / DO (inače bi tekst
    odsječka bio u titlu, a zvuk samo djelomično)."""
    for v in D.VERZIJE:
        s = json.loads(Path(D.SKUP[v][0]).read_text(encoding="utf-8"))[D.REEL]
        for o in s["odsjecci"]:
            for t in (D.OD, D.DO):
                assert not (o["od"] < t < o["do"]), (v, o)
    assert D.ZVUK_OD <= D.OD < D.AB_OD < D.AB_DO <= D.DO <= D.ZVUK_DO


def test_cijeli_reel_isto_kao_brojke():
    """Isječak nije iznimka: na cijelom reelu 1 Opus 1 prije > sada (26 → 17 u M21.4a)."""
    uz = D.uzimanja()
    kraj = max(u["e"] for u in uz) + 1
    ref = D.M20.referenca_teksta(0.0, kraj, uz)
    n = {}
    for v in D.VERZIJE:
        _, oc = D.M20.oboji(D.odsjecci_verzije(v, 0.0, kraj, uz), ref)
        n[v] = oc["krivih"] + oc["ispustenih"]
    assert n["sada"] < n["prije"]


def test_ab_jednako_glasno():
    sr = D.SR
    t = np.arange(int((D.ZVUK_DO - D.ZVUK_OD) * sr)) / sr
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    c = (0.05 * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
    y1, y2 = D.ab_isjecci(x, c)
    assert len(y1) == len(y2) == int(round((D.AB_DO - D.AB_OD) * sr))
    assert D.rms(y2) == pytest.approx(D.rms(y1), rel=0.02)


def _reel(tmp_path, uz, sekundi=8, korak=0.05):
    reel = tmp_path / "reel1"
    reel.mkdir()
    sr = 16000
    with wave.open(str(reel / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(sekundi * sr) * korak) * 8000).astype("<i2").tobytes())
    (reel / "referenca.json").write_text(json.dumps({"trajanje": float(sekundi), "sjeme": 11, "uzimanja": uz}),
                                         encoding="utf-8")
    return reel


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path):
    """CI ispiše isječak, zvuk koji Shofe sluša i vremena uzimanja; uvoz ih vrati i odbije drukčiji reel."""
    uz = D.uzimanja()
    reel = _reel(tmp_path, uz)
    linije = []

    def cuje(govor, ispis=print):           # umjesto DPDFNet2 (test bez modela)
        return np.zeros(8 * 16000, np.float32) + 0.01, {"model": "dpdfnet2", "mijes": 0.5}

    info = D.zvuk(reel, tmp_path / "izlaz", od=2.0, do=6.0, cuje=cuje,
                  ispis=lambda *a, **k: linije.append(" ".join(map(str, a))))
    assert info["nacin"]["model"] == "dpdfnet2"
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-18T18:20:00.0000000Z {x}" for x in linije), encoding="utf-8")
    f = tmp_path / "f"
    z, c, i = D.uvoz(log, f / "r.opus", f / "c.opus", f / "r.json")
    assert Path(z).read_bytes() == (tmp_path / "izlaz" / "reel_buka.opus").read_bytes()
    assert Path(c).read_bytes() == (tmp_path / "izlaz" / "reel_cuje.opus").read_bytes()
    assert json.loads(Path(i).read_text(encoding="utf-8"))["uzimanja"] == info["uzimanja"]
    assert not D.provjeri_isti_reel(dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO, uzimanja=[[1.0, 2.0, "zadrzi", 1]]))[0]
    assert D.provjeri_isti_reel(dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO,
                                     uzimanja=D.M20.uzimanja_u_prozoru({"uzimanja": uz}, D.ZVUK_OD, D.ZVUK_DO)))[0]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_bez_tutnjave_nije_put_u_buci(tmp_path):
    """Zvuk bez buke auta ne ide putem „govor u buci” → CI posao pada umjesto da pokaže krivi zvuk."""
    reel = _reel(tmp_path, [], sekundi=3, korak=0.4)     # ~1 kHz, bez tutnjave
    with pytest.raises(SystemExit):
        D.zvuk_koji_shofe_slusa(reel / "govor.wav", ispis=lambda *a, **k: None)


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M21_auto.mp4" in t and "CC BY 4.0" in t and "make_demo_m21.py" in t and "FLEURS" in t and "DEMAND" in t
    assert "demo M20" in t and "#270" in t
    for ime in ("M21_auto.mp4", "M21_auto.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime


def test_zvuk_u_fixtures():
    """Zvuk isječka iz CI-ja: isti reel kao paket (vremena uzimanja), pokriva isječak, put „govor u buci”."""
    if not D.ZVUK.exists():
        pytest.skip("zvuk još nije uvezen")
    info = json.loads(D.INFO.read_text(encoding="utf-8"))
    assert D.provjeri_isti_reel(info)[0]
    assert info["od"] <= D.OD and info["do"] >= D.DO and D.ZVUK.stat().st_size < 500_000
    assert info["nacin"]["model"] == "dpdfnet2" and info["nacin"]["mijes"] == 0.5
    assert D.CUJE.exists() and D.CUJE.stat().st_size < 400_000
