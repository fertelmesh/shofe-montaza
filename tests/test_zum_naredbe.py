"""Zum stila u jednom lancu (M7.3d2b): `sendcmd` prebacuje `scale@zum`/`crop@zum` točno na sličicu.

Prije: split + scale + crop + overlay na svakoj sličici videa (~25 % vremena slike, ODLUKE M7.3d2a).
Sad se sličice bez zuma ne obrađuju. Slika mora biti **ista** kao sa starim grafom (`SHOFE_ZUM=overlay`):
iste sličice u zumu, isti piksel. Provjera s pravim ffmpegom (u CI-ju Linux 8.0, Windows 9.1)."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import render  # noqa: E402
from common import ffmpeg, filter_script_args  # noqa: E402

FPS = 30


def _velicina_ffmpeg(W, H, factor):
    """Prava veličina nakon `scale` iz zoom_chain (ffmpeg) na ulazu W×H."""
    scale = render.zoom_chain(factor, W, H).split(",crop=")[0]
    r = subprocess.run([ffmpeg(), "-v", "info", "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:d=0.04:r=25",
                        "-vf", f"{scale},showinfo", "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    import re
    m = re.search(r" s:(\d+)x(\d+) ", r.stderr)
    assert m, r.stderr[-500:]
    return int(m.group(1)), int(m.group(2))


@pytest.mark.parametrize("W,H,f", [(1080, 1920, 1.15), (1920, 1080, 1.1), (1080, 1080, 1.22),
                                   (1080, 1350, 1.08), (540, 960, 1.16), (1080, 1920, 1.35), (720, 1280, 1.03)])
def test_velicina_kao_ffmpeg(W, H, f):
    sw, sh, x, y = render.zum_velicina(f, W, H)
    assert (sw, sh) == _velicina_ffmpeg(W, H, f)
    assert x == (sw - W) / 2 and y == pytest.approx((sh - H) * 0.38)


def test_rasponi():
    eps = 0.5 / FPS
    r = render.zum_rasponi([[2.0, 3.0], [0.0, 1.0], [1.0, 1.5], [4.0, 4.0]], FPS)
    # početak ≥ 0, pola sličice unatrag, dodirni spojeni, prazni ispušteni, poredano
    assert r == [[0.0, pytest.approx(1.5 - eps)], [pytest.approx(2.0 - eps), pytest.approx(3.0 - eps)]]
    assert render.zum_rasponi([], FPS) == []
    lanac, txt = render.zum_naredbe([[0.0, 1.0]], 1.15, 1080, 1920, FPS)
    assert lanac.startswith("sendcmd=f=_tmp/zum.txt,scale@zum=w=1080:h=1920") and "crop@zum=" in lanac
    assert txt.startswith("0.0000-0.9833 [enter] scale@zum w 1242, [enter] scale@zum h 2208,")
    assert "," not in txt.split("\n")[0].split(";")[0].replace(", [", "|[")   # zarez samo između naredbi


def _md5(cwd, graf, src):
    gf = Path(cwd) / "_tmp" / "graf_test.txt"
    gf.write_text(graf, encoding="utf-8")
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", src.name, *filter_script_args("_tmp/graf_test.txt"),
                        "-map", "[v]", "-f", "framemd5", "-"], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr[-800:]
    return [ln.split(",")[-1].strip() for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("#")]


def test_iste_slicice_kao_overlay(tmp_path):
    W, H, f = 360, 640, 1.16
    src = tmp_path / "izvor.mp4"
    subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d=4",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True)
    (tmp_path / "_tmp").mkdir()
    # od početka; dodirni; jedna sličica; početak točno na sličici (3,1 = 93/30) i između sličica
    zr = [[0.0, 0.5], [1.0, 1.5], [1.5, 2.0], [2.1, 2.1 + 1 / FPS], [3.1, 3.3], [3.4567, 3.9]]
    lanac, txt = render.zum_naredbe(zr, f, W, H, FPS)
    (tmp_path / "_tmp" / "zum.txt").write_text(txt, encoding="utf-8")
    novi = _md5(tmp_path, f"[0:v]setpts=N/FRAME_RATE/TB,{lanac}[v]", src)
    en = "+".join(f"between(t,{a:.4f},{b - 1e-4:.4f})" for a, b in render.zum_rasponi(zr, FPS))
    stari = _md5(tmp_path, f"[0:v]setpts=N/FRAME_RATE/TB,split=2[b][z];[z]{render.zoom_chain(f, W, H)}[zz];"
                           f"[b][zz]overlay=0:0:enable='{en}'[v]", src)
    bez = _md5(tmp_path, "[0:v]setpts=N/FRAME_RATE/TB[v]", src)
    assert len(novi) == len(stari) == len(bez) == 4 * FPS
    ocekivano = [k for k in range(4 * FPS) if any(s <= k / FPS + 1e-9 < e for s, e in zr)]
    assert [k for k in range(len(bez)) if novi[k] != bez[k]] == ocekivano     # točno na sličicu
    assert novi == stari                                                     # isti pikseli


@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    sys.path.insert(0, str(ROOT / "tests"))
    import make_montaza_klip as MK
    return MK.make_projekt(tmp_path_factory.mktemp("zum čž"), SCRIPTS)


def _slike(path, w=270, h=480):
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                        "-pix_fmt", "gray", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.int16)


def test_render_isti_kao_overlay(projekt, monkeypatch):
    edit = dict(json.loads((projekt / "edit.json").read_text(encoding="utf-8")), montaza="jako")
    novi = render.render(projekt, edit, izlaz="zum_novi.mp4", verzija=False, prevedi=False, ispis=False)
    graf = (projekt / "_tmp" / "graf.txt").read_text(encoding="utf-8")
    assert "scale@zum" in graf and "overlay=0:0:enable" not in graf
    assert "[enter] scale@zum" in (projekt / "_tmp" / "zum.txt").read_text(encoding="utf-8")
    monkeypatch.setenv("SHOFE_ZUM", "overlay")
    stari = render.render(projekt, edit, izlaz="zum_stari.mp4", verzija=False, prevedi=False, ispis=False)
    assert "overlay=0:0:enable" in (projekt / "_tmp" / "graf.txt").read_text(encoding="utf-8")
    assert abs(novi["trajanje"] - stari["trajanje"]) < 1e-6
    assert novi["trajanja"]["ok"], novi["trajanja"]   # M7.3e: slika = zvuk = plan
    a, b = _slike(projekt / "zum_novi.mp4"), _slike(projekt / "zum_stari.mp4")
    assert a.shape == b.shape
    razlika = np.abs(a - b).mean(axis=(1, 2))
    assert razlika.max() < 0.5, (int(razlika.argmax()), float(razlika.max()))   # ista slika, isti trenuci zuma
    _, zr = render.zoom_ranges(*_rez_i_stil(projekt, edit))
    assert zr, "stil 'jako' mora imati zum na rezu"


def _rez_i_stil(projekt, edit):
    words = json.loads((projekt / "transcript.json").read_text(encoding="utf-8"))["words"]
    pj = json.loads((projekt / "project.json").read_text(encoding="utf-8"))
    st = render.resolve_style(edit)
    cuts, _, _ = render.build_cuts(words, edit, st, pj["fps"], pj["duration"])
    return cuts, st, None, pj["fps"]
