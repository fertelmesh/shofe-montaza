"""Dugi ffmpeg izrazi (rez, pjesma, prijelaz za svaki dio videa) moraju proći i u ffmpegu 8.

ffmpeg 8 (libavutil/eval.c, MAX_DEPTH 100) odbija izraz dublji od 100 razina; ravan zbroj
between(...)+between(...)+... je lanac, pa je podcast sa 150 rezova na Windowsu padao
(„Error while parsing expression … Cannot allocate memory", lanac.yml za #95).
`common.zbroj_izraza` slaže dugi zbroj kao uravnoteženo stablo."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import common  # noqa: E402
import prijelazi  # noqa: E402
import render  # noqa: E402
from common import ffmpeg, zbroj_izraza  # noqa: E402

MAX_DEPTH = 100   # libavutil/eval.c


# ---------------------------------------------------------------- dubina kao u ffmpegu (eval.c)
def dubina(izraz):
    """Dubina stabla izraza po pravilima eval.c: broj/ime 0, funkcija = max(argumenti)+1,
    binarni operator = max(lijevo, desno)+1 (lijevo asocijativno), zagrade ne dodaju razinu."""
    tok = re.findall(r"\d+\.?\d*(?:e-?\d+)?|[A-Za-z_]\w*|[()+\-*/^,]", izraz.replace(" ", ""))
    i = 0

    def primarni():
        nonlocal i
        t = tok[i]
        if t == "(":
            i += 1
            d = izraz_()
            assert tok[i] == ")"
            i += 1
            return d
        if t == "-" or t == "+":
            i += 1
            return primarni() + 1
        i += 1
        if i < len(tok) and tok[i] == "(" and re.match(r"[A-Za-z_]", t):  # funkcija
            i += 1
            ds = [izraz_()]
            while tok[i] == ",":
                i += 1
                ds.append(izraz_())
            assert tok[i] == ")"
            i += 1
            return max(ds) + 1
        return 0

    def potencija():
        nonlocal i
        d = primarni()
        while i < len(tok) and tok[i] == "^":
            i += 1
            d = max(d, primarni()) + 1
        return d

    def clan():
        nonlocal i
        d = potencija()
        while i < len(tok) and tok[i] in "*/":
            i += 1
            d = max(d, potencija()) + 1
        return d

    def izraz_():
        nonlocal i
        d = clan()
        while i < len(tok) and tok[i] in "+-":
            i += 1
            d = max(d, clan()) + 1
        return d

    d = izraz_()
    assert i == len(tok), izraz
    return d


def rezovi(n, korak=0.5, duljina=0.3):
    return [{"a": k * korak, "b": k * korak + duljina, "o": 0.0} for k in range(n)]


def between(n):
    return [f"between(t,{c['a']:.4f},{c['b']:.4f})" for c in rezovi(n)]


def test_ravan_zbroj_150_rezova_je_predubok():
    """Provjera mjere: upravo izraz koji je pao u CI-ju (150 between) ffmpeg 8 ne bi pročitao."""
    assert dubina("+".join(between(150))) > MAX_DEPTH
    assert dubina("+".join(between(100))) <= MAX_DEPTH


@pytest.mark.parametrize("n", [1, 2, 31, 32, 33, 101, 150, 500, 3000])
def test_zbroj_izraza_ostaje_plitak(n):
    izraz = zbroj_izraza(between(n))
    assert dubina(izraz) <= common.ZBROJ_RAVNO + 16 < MAX_DEPTH
    assert izraz.count("between(") == n


def test_zbroj_izraza_kratki_je_isti_tekst_kao_prije():
    for n in (1, 5, common.ZBROJ_RAVNO):
        assert zbroj_izraza(between(n)) == "+".join(between(n))
    assert zbroj_izraza([]) == ""


def test_zbroj_izraza_isti_zbroj():
    for n in (3, 33, 257):
        clanovi = [f"{k}.5" for k in range(n)]
        assert eval(zbroj_izraza(clanovi)) == pytest.approx(sum(k + 0.5 for k in range(n)))


def test_izrazi_proizvoda_plitki_za_dugu_epizodu():
    """Izrazi koje render i prijelazi stvarno grade za epizodu s puno rezova, pjesama i prijelaza."""
    spans = [(k * 10.0, k * 10.0 + 6.0) for k in range(200)]
    assert dubina(render.song_gain_expr(spans)) < MAX_DEPTH
    assert dubina(render.song_gain_expr(spans, gains=[1.5] * 200)) < MAX_DEPTH
    g, _ = render.audio_graph(rezovi(400), {"zvuk_ciscenje": False}, {}, 200.0, [], None, None)
    assert "aselect" not in ";".join(g)   # M7.3e: zvuk se reže atrimom po grupama, bez dugog izraza
    px = [{"s": k * 0.5, "e": k * 0.5 + 0.2, "n": 2} for k in range(300)]
    assert dubina(prijelazi.vremena_expr(px, 10)) < MAX_DEPTH
    en = re.search(r"enable='([^']*)'", prijelazi.graf(px, 1, "[a]", "[b]", 10)[1]).group(1)
    assert dubina(en) < MAX_DEPTH


# ---------------------------------------------------------------- pravi ffmpeg
def _ffmpeg_graf(ulazi, graf, izlazi, tmp_path):
    f = tmp_path / "graf.txt"
    f.write_text(graf, encoding="utf-8")
    cmd = [ffmpeg(), "-v", "error", "-nostdin", *ulazi, *common.filter_script_args(f.name)]
    for o in izlazi:
        cmd += ["-map", o]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp_path)


def test_ffmpeg_cita_duge_izraze(tmp_path):
    """select, aselect, volume (pjesme), overlay enable i setpts (prijelazi) s po nekoliko stotina članova
    kroz pravi ffmpeg (u CI-ju na Windowsu je to ffmpeg 8)."""
    n = 300
    sel = zbroj_izraza(between(n))
    gm = render.song_gain_expr([(k * 0.5, k * 0.5 + 0.3) for k in range(n)])
    px = [{"s": k * 0.5, "e": k * 0.5 + 0.2, "n": 2} for k in range(n)]
    graf = ";".join([
        f"[0:v]select='{sel}',setpts=N/FRAME_RATE/TB[v]",
        f"[1:a]aselect='{sel}',asetpts=N/SR/TB,volume='1-({gm})':eval=frame[a]",
        *prijelazi.graf(px, 2, "[3:v]", "[p]", 10),
    ])
    trajanje = n * 0.5 + 1
    ulazi = ["-f", "lavfi", "-i", f"testsrc=s=64x36:r=10:d={trajanje}",
             "-f", "lavfi", "-i", f"sine=d={trajanje}",
             "-f", "lavfi", "-i", f"testsrc=s=64x36:r=10:d={n * 2 / 10}",
             "-f", "lavfi", "-i", f"testsrc=s=64x36:r=10:d={trajanje}"]
    r = _ffmpeg_graf(ulazi, graf, ["[v]", "[a]", "[p]"], tmp_path)
    assert r.returncode == 0, r.stderr[-2000:]


def _ffmpeg_verzija():
    """(major, minor) instaliranog ffmpega; (0, 0) ako se ne da pročitati (npr. git build bez broja)."""
    try:
        out = subprocess.run([ffmpeg(), "-version"], capture_output=True, text=True).stdout
    except Exception:
        return (0, 0)
    m = re.search(r"ffmpeg version n?(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


# MAX_DEPTH u libavutil/eval.c stigao je u ffmpeg 8.1: Ubuntu 8.0.1 (CI) prihvaća ravan zbroj od 150,
# gyan.dev 9.1 (Windows, Marko) ga odbija.
@pytest.mark.skipif(_ffmpeg_verzija() < (8, 1), reason="ograničenje dubine izraza postoji tek od ffmpega 8.1")
def test_ffmpeg_8_odbija_ravan_zbroj(tmp_path):
    """Dokaz da je gornji test pravi: isti ravan zbroj kakav je render slao prije pada u ffmpegu 8."""
    sel = "+".join(between(150))
    r = _ffmpeg_graf(["-f", "lavfi", "-i", "testsrc=s=64x36:r=10:d=5"],
                     f"[0:v]select='{sel}'[v]", ["[v]"], tmp_path)
    assert r.returncode != 0
