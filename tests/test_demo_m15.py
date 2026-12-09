"""M15.2: demo za pregled M15 (tests/make_demo_m15.py) — uvoz s mobitela i kamera, prije/poslije."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import make_demo_m15 as D  # noqa: E402


def test_broj_bez_minus_nule():
    assert D.broj(-0.04) == "0"
    assert D.broj(-100.0) == "−100"
    assert D.broj(1.004, 2) == "1,00"


def test_svaki_format_ima_ime_i_mjesto_na_kartici():
    video = [k for k in D.MU.VIDEO]
    assert set(D.IMENA) == set(video)
    assert sorted(D.MOBITELI + D.KAMERE) == sorted(video)          # svaki format točno na jednoj kartici
    assert set(D.IMENA_ZVUK) == set(D.MU.ZVUK)


def test_po_klipu_preskace_klip_bez_zvuka():
    istina = {"bljesci": [1.0, 3.0], "datoteke": {"a": {"zvuk": "aac48"}, "b": {"zvuk": None},
                                                  "c": {"zvuk": "opus"}}}
    r = {"klipovi": ["a", "b", "c"], "slika_zvuk_ms": [-0.0, -0.1, -22.0, -21.5]}
    assert D.po_klipu(r, istina) == [-0.0, None, -22.0]


def test_celija():
    r = {"ucitan": True, "okret_ok": True, "strelica": "gore", "klin_ok": True, "slika_zvuk_ok": True,
         "slika_zvuk_ms": [-0.0, 0.6], "vrijeme_ok": True, "bljesci": [1.0, 3.0], "svjetla": [247, 255],
         "bijela": 228.0}
    h = D.celija("iphone_hlg", r, (Path("a_zapis.png"), Path("a_shofe.png")))
    assert "iPhone, HDR" in h and "a_zapis.png" in h and "a_shofe.png" in h
    assert "iz HDR-a" in h and "slika − zvuk 1 ms" in h and "1,00 s" in h and "class='ne'" not in h
    r2 = dict(r, slika_zvuk_ms=None, svjetla=None, okret_ok=False, strelica="lijevo")
    h2 = D.celija("bez_zvuka", r2, (Path("z.png"), Path("s.png")))
    assert "dodana tišina" in h2 and "class='ne'" in h2 and "HDR" not in h2
    assert "ne učita se" in D.celija("gopro", {"ucitan": False}, None)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_slicica_zapis_bez_okreta(tmp_path):
    """Zapis = kako je u datoteci (položeno), Shofe/player = okrenuto prema metapodatku."""
    from PIL import Image
    v = tmp_path / "v.mp4"
    t = tmp_path / "t.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=30:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(t)], check=True)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-display_rotation:v:0", "90", "-i", str(t), "-c", "copy",
                        str(v)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("ffmpeg ne zna -display_rotation")
    a = D.slicica(v, tmp_path / "zapis.png", t=0.2, zapis=True)
    b = D.slicica(v, tmp_path / "prikaz.png", t=0.2)
    wa, ha = Image.open(a).size
    wb, hb = Image.open(b).size
    assert wa > ha and hb > wb


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_dio_spoja_uspravno_na_sredini(tmp_path):
    from PIL import Image
    v = tmp_path / "u.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=360x640:r=30:d=3",
                    "-f", "lavfi", "-i", "sine=f=1000:d=3", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(v)], check=True)
    shutil.copy(D.FONTS / "Montserrat-ExtraBold.ttf", tmp_path / "f.ttf")
    out = tmp_path / "d.mp4"
    D.dio_spoja(v, 0.5, 2.5, "uspravno · proba", tmp_path, "n", uspravno=True)(out)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                        "-of", "json", str(out)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    assert (s["width"], s["height"]) == (D.EW, D.EH)
    f = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", str(f)], check=True)
    im = Image.open(f).convert("RGB")
    assert im.getpixel((D.EW // 2, D.EH // 3))[0] > 180       # uspravni kadar na sredini
    assert im.getpixel((60, D.EH // 3))[0] < 60                # sa strane pozadina


def test_demo_datoteke():
    for ime in ("M15_uvoz.mp4", "M15_uvoz.png"):
        p = D.DEMO / ime
        assert p.exists() and p.stat().st_size / 1e6 <= D.M2.MAX_MB, ime
    readme = (D.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M15_uvoz.mp4" in readme and "make_demo_m15.py" in readme
    assert not list(D.DEMO.glob("M14_*"))
