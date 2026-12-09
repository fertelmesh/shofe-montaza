"""M14.2b4a: true peak gotovog videa ≤ −1 dBTP i nakon AAC kodiranja.

Limiter (render.final_gain) drži vrh na −2 dB prije kodiranja, ali ugrađeni AAC koder ffmpega s TNS-om na udarcima
bubnja zna napraviti pojedinačni skok i do +3,6 dB (nemonotono s razinom: −2 dB tiše → −0,4 dBTP). Zato:
(1) common.AAC_GOTOVO kodira bez TNS-a, (2) common.popravi_vrh izmjeri kodirani zvuk i, ako treba, ponovo ga
kodira tiše (slika kopirana)."""
import hashlib
import json
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import common  # noqa: E402
import make_nastup as MN  # noqa: E402

SONG = [{"id": "P1", "od": 19.74, "do": 68.75, "izvor": "auto", "sigurnost": 0.85}]
FF = ["ffmpeg", "-v", "error", "-nostdin", "-y"]


def tp(path):
    return common.izmjeri_zvuk(path)[1]


def video_md5(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "md5", "-"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def napravi_video(path, peak_db, sekundi=4.0):
    """Mala slika + ton 997 Hz (između uzoraka: true peak ~ +0,4 dB iznad vrha uzorka) zadanog vrha uzorka."""
    sr = 48000
    t = np.arange(int(sekundi * sr)) / sr
    x = 10 ** (peak_db / 20) * np.sin(2 * np.pi * 997 * t)
    wav = path.with_suffix(".raw")
    wav.write_bytes(np.stack([x, x], 1).astype("<f4").tobytes())
    subprocess.run([*FF, "-f", "lavfi", "-i", f"testsrc2=s=160x90:r=25:d={sekundi}",
                    "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", str(wav),
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "pcm_s24le", "-shortest", str(path.with_suffix(".mov"))], check=True)
    wav.unlink()
    # kao render: AAC u MP4 (ton sam po sebi preko −1 dBTP)
    subprocess.run([*FF, "-i", str(path.with_suffix(".mov")), "-c:v", "copy", *common.AAC_GOTOVO,
                    "-movflags", "+faststart", str(path)], check=True)
    return path


def test_glasan_ton_stisan_ispod_granice(tmp_path):
    v = napravi_video(tmp_path / "glasno čž.mp4", -0.2)
    prije_md5, prije_tp = video_md5(v), tp(v)
    assert prije_tp > -0.5                                    # kontrola: stvarno preko granice
    r = common.popravi_vrh(v, cwd=tmp_path)
    assert r and abs(r["prije"] - prije_tp) < 0.05
    assert r["poslije"] <= common.VRH_CILJ and tp(v) <= common.VRH_CILJ
    assert r["stisano"] < (prije_tp - common.VRH_CILJ) + 1.0  # ne više nego treba (+ rezerva)
    assert video_md5(v) == prije_md5                          # slika samo kopirana
    assert [p.name for p in tmp_path.glob("*prije_vrha*")] == []
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json",
                                    str(v)], capture_output=True, text=True, check=True).stdout)
    assert abs(float(pr["format"]["duration"]) - 4.0) < 0.1


def test_tihi_ton_ostaje_netaknut(tmp_path):
    v = napravi_video(tmp_path / "tiho.mp4", -6.0)
    h = hashlib.sha1(v.read_bytes()).hexdigest()
    assert common.popravi_vrh(v, cwd=tmp_path) is None
    assert hashlib.sha1(v.read_bytes()).hexdigest() == h


def test_pokvareno_kodiranje_vraca_original(tmp_path, monkeypatch):
    """Ako ponovno kodiranje padne, gotov video ostaje kakav je bio (ne nestane)."""
    v = napravi_video(tmp_path / "glasno.mp4", -0.2)
    h = hashlib.sha1(v.read_bytes()).hexdigest()
    monkeypatch.setattr(common, "AAC_GOTOVO", ["-c:a", "nepostojeci_koder"])
    with pytest.raises(SystemExit):
        common.popravi_vrh(v, cwd=tmp_path)
    assert v.exists() and hashlib.sha1(v.read_bytes()).hexdigest() == h
    assert [p.name for p in tmp_path.glob("*prije_vrha*")] == []


@pytest.fixture(scope="module")
def zvuk_prije_aac(tmp_path_factory):
    """Zvuk gotovog videa prije AAC-a (pjesma s bubnjem + govor, limiter −2 dB): render u .mov s PCM-om."""
    base = tmp_path_factory.mktemp("vrh")
    proj = MN.make(base / "glasna", pjesma_db=8.0)
    (proj / "nastupi.json").write_text(json.dumps({"nastupi": SONG}), encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--stil", "podcast"], check=True,
                   capture_output=True)
    import render
    mp = pytest.MonkeyPatch()
    mp.setattr(render, "AAC_GOTOVO", ["-c:a", "pcm_f32le"])
    mp.setattr(render, "popravi_vrh", lambda *a, **k: None)
    try:
        edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
        render.render(proj, edit, izlaz="prije_aac.mov", verzija=False, prevedi=False, ispis=False)
    finally:
        mp.undo()
    src = proj / "prije_aac.mov"
    assert tp(src) <= -1.9                                    # limiter drži vrh prije kodiranja
    return src


def test_render_vrh_nakon_aac(zvuk_prije_aac, tmp_path):
    """Isti zvuk na pet razina (ondje gdje je stari koder skakao): AAC_GOTOVO + popravi_vrh uvijek ≤ −1 dBTP."""
    src = zvuk_prije_aac
    redak = []
    for g in (0.0, -0.5, -1.0, -2.0, -3.0):
        pre = tp(src) + g
        out = {}
        for ime, args in (("staro", ["-c:a", "aac", "-b:a", "192k"]), ("novo", common.AAC_GOTOVO)):
            p = tmp_path / f"{ime}_{-g:.1f}.mp4"
            subprocess.run([*FF, "-i", str(src), "-map", "0:a", "-af", f"volume={g}dB", *args, str(p)], check=True)
            out[ime] = tp(p) - pre
            if ime == "novo":
                r = common.popravi_vrh(p, cwd=tmp_path)
                assert tp(p) <= common.VRH_CILJ, (g, r)
                if r:
                    assert r["stisano"] < 1.5, r                   # popravak je mali, ne „tišina"
        redak.append(f"{g:+.1f} dB: staro +{out['staro']:.1f} / bez TNS +{out['novo']:.1f}")
    # brojke za ODLUKE.md (ffmpeg na Linuxu i Windowsu u CI-ju): koliko AAC preskoči vrh ulaza
    warnings.warn("AAC preko vrha ulaza: " + "; ".join(redak))
