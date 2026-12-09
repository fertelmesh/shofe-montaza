"""M15.1: uvoz datoteka kakve stvarno stižu s mobitela i kamera (prepare.py, sinkro.decode).

Probne datoteke iz make_uvoz.py (iPhone HLG s okretom, Android promjenjiv fps, GoPro s timecodeom, kamera 4:2:2
10-bit, MOV sa zvukom iza slike, diktafon 32-bit float 96 kHz …), mjerenje iz mjerenje_uvoza.py."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import make_uvoz as MU  # noqa: E402
import mjerenje_uvoza as MJ  # noqa: E402

PODSKUP = ["iphone_hlg", "android_vfr", "android_hdr10", "kamera_422", "insta360_16x9", "mov_zvuk_kasni",
           "mono_44k", "bez_zvuka", "gopro", "diktafon_f32_96k", "mp3_44k"]


@pytest.fixture(scope="module")
def uvoz(tmp_path_factory):
    d = tmp_path_factory.mktemp("uvoz")
    istina = MU.napravi(d, set(PODSKUP))
    return d, istina


def _streams(f):
    return MJ.ffprobe_json(f)["streams"]


def test_probne_datoteke_kao_prave(uvoz):
    d, ist = uvoz
    dat = ist["datoteke"]
    s = _streams(d / dat["iphone_hlg"]["datoteka"])
    v = s[0]
    assert v["codec_name"] == "hevc" and v["pix_fmt"] == "yuv420p10le" and v["color_transfer"] == "arib-std-b67"
    assert (v["width"], v["height"]) == (1280, 720)          # zapisano položeno …
    rot = [sd["rotation"] for sd in v.get("side_data_list", []) if "rotation" in sd]
    assert rot and abs(rot[0]) == 90                           # … a prikaz je uspravan
    assert [x["channels"] for x in s if x["codec_type"] == "audio"] == [2, 4]   # AAC pa „prostorni" zapis
    assert any(x["codec_type"] == "data" for x in s)            # timecode
    assert _streams(d / dat["android_hdr10"]["datoteka"])[0]["color_transfer"] == "smpte2084"
    k = _streams(d / dat["kamera_422"]["datoteka"])
    assert k[0]["pix_fmt"] == "yuv422p10le" and k[1]["codec_name"] == "pcm_s24le"
    m = _streams(d / dat["mov_zvuk_kasni"]["datoteka"])
    assert float(m[1]["start_time"]) > 0.4                      # zvuk počinje iza slike (edit list)
    a = _streams(d / dat["android_vfr"]["datoteka"])[0]
    assert a["avg_frame_rate"] != a["r_frame_rate"]             # promjenjiv broj sličica
    assert not [x for x in _streams(d / dat["bez_zvuka"]["datoteka"]) if x["codec_type"] == "audio"]
    z = _streams(d / dat["diktafon_f32_96k"]["datoteka"])[0]
    assert z["codec_name"] == "pcm_f32le" and z["sample_rate"] == "96000"


@pytest.mark.parametrize("ime", ["iphone_hlg", "android_vfr", "android_hdr10", "kamera_422", "mov_zvuk_kasni",
                                 "bez_zvuka", "gopro"])
def test_klip_se_ucita_kako_treba(uvoz, ime):
    """Okret, slika = zvuk (≤ 1 kadar), vrijeme bljeska, trajanje, boje (i HDR → SDR) — svaki format."""
    d, ist = uvoz
    r = MJ.mjeri_video(ime, ist["datoteke"][ime], d, ist)
    assert r["ucitan"], r.get("greska")
    assert r["strelica"] == "gore"
    assert r["slika_zvuk_ok"], r.get("slika_zvuk_ms")
    assert r["vrijeme_ok"] and r["trajanje_ok"], (r["bljesci"], r["trajanje"])
    assert r["klin_ok"], (r["klin"], r.get("svjetla"))
    assert r["prolaz"]


def test_hdr_iste_boje_kao_sdr(uvoz):
    """iPhone HLG: srednji tonovi kao snimljeni bez HDR-a (±12), SDR bijela ≥ 220, svjetla 500 / 1000 cd/m²
    iznad bijele i različita. Stari lanac (npl=100 + hable) bio je za trećinu tamniji — mjerenje to vidi."""
    d, ist = uvoz
    r = MJ.mjeri_video("iphone_hlg", ist["datoteke"]["iphone_hlg"], d, ist)
    assert r["klin_odstupanje"] <= MJ.TOL_KLIN_Y and r["bijela"] >= MJ.MIN_BIJELA
    assert r["svjetla"][0] >= r["bijela"] - 2 and r["svjetla"][1] - r["svjetla"][0] >= MJ.MIN_RAZLIKA_SVJETALA
    stari = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
             "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    w, h = 144, 256
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(d / "iphone_hlg.mov"), "-frames:v", "1",
                        "-vf", f"{stari},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    slika = np.frombuffer(p.stdout, np.uint8)[: w * h].reshape(h, w).astype(np.float32)
    k = MJ.klin(slika, ist)
    assert k[-1] < MJ.MIN_BIJELA                                  # bijela je bila siva (~192)


def test_spojeni_klipovi_slika_i_zvuk_zajedno(uvoz):
    """Više klipova u jednom prepare.py: na svakom spoju slika i zvuk ostaju zajedno i klip počinje gdje kaže
    project.json. Prije (concat -c copy) zvuk je kasnio ~22 ms više na svakom spoju (10 klipova → 100 ms)."""
    d, ist = uvoz
    r = MJ.mjeri_spoj(d, ist, "16:9")
    assert r and r["ucitan"], r and r.get("greska")
    assert len(r["klipovi"]) >= 6
    sz = [v for v in r["slika_zvuk_ms"] if v is not None]
    assert len(sz) >= 10 and max(abs(v) for v in sz) <= 10, sz
    assert max(abs(v) for v in r["bljesak_od_pocetka_klipa_ms"]) <= 10, r["bljesak_od_pocetka_klipa_ms"]
    assert abs(r["vise_od_izvora_s"]) <= 0.05                     # spojeno traje koliko izvori


@pytest.mark.parametrize("ime", ["diktafon_f32_96k", "mp3_44k"])
def test_zasebni_zvuk(uvoz, ime):
    d, ist = uvoz
    r = MJ.mjeri_zvuk(ime, ist["datoteke"][ime], d, ist)
    assert r["prolaz"], r


def test_mjerenje_vidi_kriv_okret_i_pomak_zvuka(tmp_path):
    """Kontrola mjerenja: okret koji nije zapisan i zvuk 100 ms iza slike moraju pasti."""
    cfg = dict(MU.VIDEO["iphone_sdr60"], kvar_bez_okreta=True)
    MU.VIDEO["_kvar_okret"] = cfg
    MU.VIDEO["_kvar_zvuk"] = dict(MU.VIDEO["insta360_16x9"], kodek="h264", kvar_zvuk_s=0.1)
    try:
        ist = MU.napravi(tmp_path, {"_kvar_okret", "_kvar_zvuk"})
    finally:
        del MU.VIDEO["_kvar_okret"], MU.VIDEO["_kvar_zvuk"]
    a = MJ.mjeri_video("_kvar_okret", ist["datoteke"]["_kvar_okret"], tmp_path, ist)
    assert a["ucitan"] and not a["okret_ok"] and not a["prolaz"]
    b = MJ.mjeri_video("_kvar_zvuk", ist["datoteke"]["_kvar_zvuk"], tmp_path, ist)
    assert b["okret_ok"] and not b["slika_zvuk_ok"]
    assert all(-110 <= v <= -90 for v in b["slika_zvuk_ms"])      # slika 100 ms prije zvuka


def test_strelica_i_pisak_jedinicno():
    ist = {"strelica": list(MU.STRELICA)}
    h, w = 128, 72
    slika = np.full((h, w), 80.0)
    sx, sy, sw, sh = MU.STRELICA
    slika[int(sy * h):int((sy + sh) * h), int(sx * w):int((sx + sw) * w)] = 255
    assert MJ.gdje_strelica(slika, ist)[0] == "gore"
    assert MJ.gdje_strelica(slika[::-1], ist)[0] == "dolje"
    assert MJ.gdje_strelica(np.rot90(slika), ist)[0] == "lijevo"
    assert MJ.gdje_strelica(np.rot90(slika, -1), ist)[0] == "desno"
    assert MJ.gdje_strelica(np.full((h, w), 80.0), ist)[0] == "nema"
    sr = 48000
    t = np.arange(5 * sr) / sr
    x = np.where(((t >= 1.0123) & (t < 1.1123)) | ((t >= 3.0) & (t < 3.1)), 0.5 * np.sin(2 * np.pi * 1000 * t), 0)
    p = MJ.pocetci_piska(x.astype(np.float32), sr)
    assert abs(p[0] - 1.0123) < 0.0005 and abs(p[1] - 3.0) < 0.0005


def test_spoj_stari_dio_bez_wav(tmp_path):
    """concat() i za dio koji ima zvuk u istoj datoteci (bez norm_NN.wav) — npr. stari _tmp."""
    import prepare
    dio = tmp_path / "norm_01.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=64x64:r=30:d=2", "-f", "lavfi",
                    "-i", "sine=f=500:d=2", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(dio)], check=True)
    src = tmp_path / "source.mp4"
    prepare.concat([dio, dio], tmp_path, src)
    s = MJ.ffprobe_json(src)
    assert abs(float(s["format"]["duration"]) - 4.0) < 0.05
    assert {x["codec_type"] for x in s["streams"]} == {"video", "audio"}
    assert json.dumps(s)  # čitljivo


def test_stari_projekt_pomak_klipova():
    """kadar.py na projektu iz Shofea < 0.99.12: trajanja su bila AAC trajanja (dulja), novi početci se upišu,
    a pomak > 40 ms znači da treba ponovo transkribirati."""
    import kadar
    pj = {"clips": [{"start": 0.0, "dur": 5.021}, {"start": 5.021, "dur": 5.013}, {"start": 10.034, "dur": 5.013}]}
    pomak = kadar.prepare_spoj_pomak(pj, [5.0, 5.0, 5.0])
    assert [c["start"] for c in pj["clips"]] == [0.0, 5.0, 10.0]
    assert [c["dur"] for c in pj["clips"]] == [5.0, 5.0, 5.0]
    assert abs(pomak - 0.034) < 1e-6 and pomak <= kadar.SPOJ_TOL
    pj = {"clips": [{"start": 0.021 * i + 5.0 * i, "dur": 5.021} for i in range(5)]}
    assert kadar.prepare_spoj_pomak(pj, [5.0] * 5) > kadar.SPOJ_TOL
