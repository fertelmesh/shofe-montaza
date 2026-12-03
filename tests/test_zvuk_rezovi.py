"""M7.3e: zvuk izrezan na rezove mora točno pratiti sliku i na epizodi sa stotinama rezova.

Prije: iznad 250 rezova zvuk je išao kroz `aselect='between(t,…)+…'`, koji bira cijele zvučne okvire
(AAC 1024 uzorka = 21 ms) — na satu sa 818 rezova zvuk je na kraju kasnio ~0,5 s za slikom (izmjereno
lokalno, ffmpeg 6.1), a u `lanac.yml` na Linuxu (ffmpeg 8.0.1) gotov video bio je 62,6 min umjesto ~53.
Sad: `atrim` + `concat` po grupama (`render.audio_cut_lines`), točno na uzorak."""
import json
import random
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import common  # noqa: E402
import render  # noqa: E402
from common import ffmpeg, ffprobe  # noqa: E402

SR = 48000
FPS = 30
TIMEOUT = 300   # s: zapeli ffmpeg = jasna greška testa, a ne prekinut cijeli posao u CI-ju


def rezovi_epizode(trajanje, sjeme=3):
    """Rezovi kao u podcastu: odsječci 2,5–5 s, između izbačene stanke 0,2–1,5 s, granice na sličicu."""
    rnd = random.Random(sjeme)
    out, t, o = [], 0.6, 0.0
    while True:
        k = rnd.uniform(2.5, 5.0)
        if t + k > trajanje - 1:
            return out
        a, b = round(t * FPS) / FPS, round((t + k) * FPS) / FPS
        out.append({"a": a, "b": b, "o": o})
        o += b - a
        t += k + rnd.uniform(0.2, 1.5)


# ---------------------------------------------------------------- oblik grafa
def test_malo_rezova_isti_graf_kao_prije():
    cuts = rezovi_epizode(60)[:5]
    g = render.audio_cut_lines(cuts)
    assert g[0] == "[0:a]asplit=5[s0][s1][s2][s3][s4]"
    assert g[1] == (f"[s0]atrim={cuts[0]['a']:.4f}:{cuts[0]['b']:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.008,"
                    f"afade=t=out:st={cuts[0]['b'] - cuts[0]['a'] - 0.012:.4f}:d=0.012[c0]")
    assert g[-1] == "[c0][c1][c2][c3][c4]concat=n=5:v=0:a=1[vraw]"


@pytest.mark.parametrize("n", [33, 64, 65, 300, 818])
def test_mnogo_rezova_u_grupama_bez_aselecta(n):
    cuts = rezovi_epizode(5 * n + 10)[:n]
    assert len(cuts) == n
    g = render.audio_cut_lines(cuts)
    txt = ";".join(g)
    assert "aselect" not in txt and "between(" not in txt
    grupe = -(-n // render.REZOVI_GRUPA)
    assert g[0].startswith(f"[0:a]asplit={grupe}[g0]")
    for i, c in enumerate(cuts):   # svaki rez točno jednom, svojim točnim vremenima
        assert txt.count(f"[s{i}]atrim={c['a']:.4f}:{c['b']:.4f},") == 1
    assert g[-1].endswith(f"concat=n={n}:v=0:a=1[vraw]")
    # grubi rez grupe obuhvaća sve njene rezove
    for k in range(grupe):
        dio = cuts[k * render.REZOVI_GRUPA:(k + 1) * render.REZOVI_GRUPA]
        red = next(x for x in g if x.startswith(f"[g{k}]atrim="))
        a, b = (float(v) for v in red.split("atrim=")[1].split(",")[0].split(":"))
        assert a <= dio[0]["a"] and b >= dio[-1]["b"]


def test_audio_graph_koristi_isti_rez():
    cuts = rezovi_epizode(400)
    g, last = render.audio_graph(cuts, {"zvuk_ciscenje": False}, {}, 300.0, [], None, False)
    assert last == "[voice]"
    assert g[:len(render.audio_cut_lines(cuts))] == render.audio_cut_lines(cuts)


# ---------------------------------------------------------------- pravi ffmpeg: sinkronizacija
def _izvor_s_bipovima(path, trajanje, bipovi):
    """AAC 48 kHz (kao source.mp4) s kratkim bipom od 1 kHz na zadanim mjestima, inače tihi šum (−60 dB).
    Windows CI (ffmpeg 9.1, #100): kodiranje 12 min gotovo čiste digitalne tišine zadanim AAC koderom
    (twoloop) nije završilo ni za 300 s; brzi koder i šum ispod praga bipa daju iste AAC okvire (1024)."""
    x = (np.random.default_rng(1).standard_normal(int(trajanje * SR)) * 0.001).astype(np.float32)
    tt = np.arange(int(0.02 * SR)) / SR
    for t in bipovi:
        i = int(round(t * SR))
        x[i:i + len(tt)] = 0.5 * np.sin(2 * np.pi * 1000 * tt)
    wav = path.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", str(wav), "-c:a", "aac", "-aac_coder", "fast",
                    "-b:a", "192k", str(path)], check=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    wav.unlink()


def _citaj_wav(path):
    with wave.open(str(path)) as w:
        n, ch = w.getnframes(), w.getnchannels()
        return np.frombuffer(w.readframes(n), np.int16).astype(np.float32).reshape(-1, ch)[:, 0] / 32767


def _pomaci_bipova(y, ocekivano):
    """Za svaki bip: gdje je u izlazu naspram gdje bi trebao biti (ms)."""
    out = []
    for e in ocekivano:
        i0 = max(0, int((e - 2.0) * SR))
        seg = np.abs(y[i0:i0 + 4 * SR])
        assert (seg > 0.05).any(), f"bip na {e:.2f} s nije u izlazu"
        out.append(((i0 + int(np.argmax(seg > 0.05))) / SR - e) * 1000)
    return np.array(out)


def test_zvuk_prati_rezove_na_uzorak(tmp_path):
    """~150 rezova (5 grupa) na 12 min snimke: zvuk traje točno koliko rezovi, svaki bip točno na mjestu."""
    trajanje = 720.0
    cuts = rezovi_epizode(trajanje)
    assert len(cuts) > 4 * render.REZOVI_GRUPA
    bipovi = [(c["a"] + c["b"]) / 2 for c in cuts[::7]]
    src = tmp_path / "izvor.m4a"
    _izvor_s_bipovima(src, trajanje, bipovi)
    g = render.audio_cut_lines(cuts)
    (tmp_path / "graf.txt").write_text(";\n".join(g), encoding="utf-8")
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", src.name,
                    *common.filter_script_args("graf.txt"), "-map", "[vraw]", "-ac", "1", "-c:a", "pcm_s16le",
                    "izlaz.wav"], check=True, cwd=tmp_path, stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    y = _citaj_wav(tmp_path / "izlaz.wav")
    ukupno = sum(c["b"] - c["a"] for c in cuts)
    assert abs(len(y) / SR - ukupno) < 0.005, (len(y) / SR, ukupno)
    ocekivano = []
    for t in bipovi:
        c = next(c for c in cuts if c["a"] <= t <= c["b"])
        ocekivano.append(c["o"] + t - c["a"])
    pomak = _pomaci_bipova(y, ocekivano)
    assert np.abs(pomak).max() < 3.0, f"zvuk odstupa od slike do {np.abs(pomak).max():.1f} ms: {pomak.round(1)}"


# ---------------------------------------------------------------- provjera trajanja gotovog videa
def _video(path, slika, zvuk):
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"color=s=64x36:r=30:d={slika}",
                    "-f", "lavfi", "-i", f"sine=d={zvuk}:sample_rate=48000", "-c:v", "libx264", "-preset",
                    "ultrafast", "-c:a", "aac", str(path)], check=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT)


def test_provjera_trajanja_prolazi_za_isti_zvuk_i_sliku(tmp_path):
    f = tmp_path / "v.mp4"
    _video(f, 6.0, 6.0)
    t, napomena = render.provjera_trajanja(f, 6.0)
    assert napomena is None and t["ok"]
    assert abs(t["slika"] - 6.0) < 0.05 and abs(t["zvuk"] - 6.0) < 0.05 and t["plan"] == 6.0


def test_provjera_trajanja_vidi_dulji_zvuk_i_krivi_plan(tmp_path):
    f = tmp_path / "v.mp4"
    _video(f, 6.0, 7.0)
    t, napomena = render.provjera_trajanja(f, 6.0)
    assert not t["ok"] and "zvuk traje" in napomena and "+1.00 s" in napomena
    t, napomena = render.provjera_trajanja(f, 5.0)
    assert "plan" in napomena


def test_provjera_trajanja_bez_datoteke_ne_pada(tmp_path):
    t, napomena = render.provjera_trajanja(tmp_path / "nema.mp4", 3.0)
    assert napomena is None and t == {"plan": 3.0, "ok": True}


def test_trajanja_toka_cita_ffprobe(tmp_path):
    f = tmp_path / "v.mp4"
    _video(f, 2.0, 2.0)
    r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(f)],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    assert abs(float(json.loads(r.stdout)["format"]["duration"]) - 2.0) < 0.1
    assert set(render.trajanja_toka(f)) == {"slika", "zvuk"}
