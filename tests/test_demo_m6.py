"""Pomoćne funkcije demo skripte za pregled M6 (tests/make_demo_m6.py); sama snimka stranice se ne radi u CI-ju."""
import shutil
import subprocess

import pytest

import make_demo_m5 as M5
import make_demo_m6 as demo


def test_scenarij():
    assert demo.MAKNI in [t for t, _ in M5.MARKO]           # rečenica koju Marko kaže maknuti postoji u reelu
    assert M5.MARKO.index(next(x for x in M5.MARKO if x[0] == demo.MAKNI)) < len(M5.MARKO) - 1   # ima i iza nje
    assert all(0 < p <= 1.0 for _, p in demo.LJETO)
    assert len({demo.REEL, demo.REEL2, demo.EPIZODA}) == 3
    for fn in ("__brzo", "demoKursor", "pointer-events:none"):
        assert fn in demo.DEMO_JS
    assert set(demo.OBJAVA) == set(demo.NASLOVNA) <= set(demo.M4.ODOBRI)    # isječci koje demo M4 odobri
    for mreze in demo.OBJAVA.values():
        assert set(mreze) == {"instagram", "tiktok", "youtube"} and mreze["youtube"]["naslov"]


def test_natpisi_ass():
    ass = demo.natpisi_ass([(0.0, "Prvi <b>važno</b>", "objašnjenje {x}"), (2.5, "", ""), (4.0, "Drugi", "")], 9.0)
    assert f"PlayResY: {demo.VH + demo.BAR}" in ass
    redovi = [r for r in ass.splitlines() if r.startswith("Dialogue")]
    assert len(redovi) == 3                                   # naslov + tekst, prazan preskočen, drugi bez teksta
    assert "0:00:00.00,0:00:02.50,N" in redovi[0] and r"{\c&H24BFFB&}važno{\c&HFFFFFF&}" in redovi[0]
    assert "objašnjenje (x)" in redovi[1] and ",T," in redovi[1]
    assert "0:00:04.00,0:00:09.00,N" in redovi[2] and rf"\pos(28,{demo.VH + 40})" in redovi[2]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="nema ffmpega")
def test_ubrzani_dijelovi(tmp_path):
    src = tmp_path / "snimka.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x200:rate=25:duration=10",
                    "-c:v", "libvpx", "-b:v", "300k", str(src)], check=True)
    out = tmp_path / "out.mp4"
    demo.u_mp4(src, out, [(2.0, 6.0, 8)], [(1.0, "Natpis", "ispod")])     # 2 + 4/8 + 4 = 6,5 s
    assert demo.M2.dur(out) == pytest.approx(6.5, abs=0.2)
    assert demo.demo_velicina(out) == (320, 200 + demo.BAR)              # traka natpisa ispod stranice
    demo.u_mp4(src, out, [])
    assert demo.M2.dur(out) == pytest.approx(10.0, abs=0.2)
