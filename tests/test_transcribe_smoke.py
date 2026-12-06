"""Dimni test prave transkripcije (faster-whisper, model tiny). Preskače se bez interneta/modela.

  SHOFE_WHISPER_TEST=1 python -m pytest tests/test_transcribe_smoke.py -q
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny(tmp_path):
    pytest.importorskip("faster_whisper")
    clips = tmp_path / "k"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "klip2.mp4")
    proj = tmp_path / "p"
    for cmd in (["prepare.py", clips, "--out", proj], ["transcribe.py", proj, "--model", "tiny"]):
        r = subprocess.run([sys.executable, str(SCRIPTS / cmd[0]), *map(str, cmd[1:])],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stderr
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    words = t["words"]
    assert t["language"] == "hr"
    assert len(words) >= 5
    # vremena riječi: rastu, unutar trajanja snimke (~9,2 s)
    starts = [w["s"] for w in words]
    assert starts == sorted(starts)
    assert all(0 <= w["s"] <= w["e"] <= 10.0 for w in words)


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny_skupno_isto_kao_serijski(tmp_path):
    """M7.1a: skupna obrada (BatchedInferencePipeline) s pravim modelom daje iste riječi i vremena kao serijska."""
    pytest.importorskip("faster_whisper")
    clips = tmp_path / "k"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "klip2.mp4")
    proj = tmp_path / "p"
    r = subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    rez = {}
    for nacin in ("serijski", "skupno"):
        # --bez-skrivenog: tiny razvuče riječi na različitim mjestima u dva načina, a ponovno prepisivanje
        # predugih riječi (M10.1b) onda doda različite riječi — ovdje se uspoređuje samo dekodiranje
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", "tiny",
                            "--nacin", nacin, "--bez-skrivenog"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        assert r.returncode == 0, r.stderr
        rez[nacin] = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
        assert rez[nacin]["obrada"]["nacin"] == nacin
        print(nacin, rez[nacin]["obrada"], " ".join(w["w"] for w in rez[nacin]["words"]))
    a, b = rez["serijski"]["words"], rez["skupno"]["words"]
    assert len(b) >= 5
    sa = {w["w"].lower().strip(".,!?") for w in a}
    sb = {w["w"].lower().strip(".,!?") for w in b}
    # tiny je preslab za usporedbu teksta: skupno zna prvu rečenicu čuti posve drukčije (CI 2026-11-30:
    # „Kutina, Kutina, Fertelme…" naspram „Doge kronak…"), i to na Linuxu i na Windowsu naizmjence.
    # Ovdje samo: isti kraj snimke i ista vremena zajedničkih riječi; kvaliteta turba skupno/serijski → M7.1c.
    assert len(sa & sb) >= 4, (sa, sb)
    starts = [w["s"] for w in b]
    assert starts == sorted(starts) and all(0 <= w["s"] <= w["e"] <= 10.0 for w in b)
    # ista riječ na istom mjestu u nizu ≈ isto vrijeme (±0,5 s); niz poravnan difflibom (riječi se ponavljaju)
    import difflib
    na = [w["w"].lower().strip(".,!?") for w in a]
    nb = [w["w"].lower().strip(".,!?") for w in b]
    parovi = [(a[m.a + k], b[m.b + k]) for m in difflib.SequenceMatcher(None, na, nb, autojunk=False).get_matching_blocks()
              for k in range(m.size)]
    assert len(parovi) >= 4
    assert sum(abs(x["s"] - y["s"]) <= 0.5 for x, y in parovi) >= 0.8 * len(parovi), parovi


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny_biblioteka(tmp_path):
    """M7.4c: `--biblioteka mkl|onednn` stvarno promijeni množenje matrica u CTranslate2 (njegov ispis s
    CT2_VERBOSE=1: „GEMM_S8 backend: MKL/DNNL"), obje daju riječi, a `obrada` pamti procesor i biblioteku."""
    pytest.importorskip("faster_whisper")
    sys.path.insert(0, str(SCRIPTS))
    import procesor
    cpu = procesor.podaci()
    if cpu.get("proizvodjac") not in ("Intel", "AMD"):
        pytest.skip(f"nije x86 ({cpu})")
    clips = tmp_path / "k"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "klip2.mp4")
    proj = tmp_path / "p"
    r = subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    env = {k: v for k, v in os.environ.items() if k != "CT2_USE_MKL"}
    env.update(CT2_VERBOSE="1", PYTHONUTF8="1")
    gemm = {"mkl": "MKL", "onednn": "DNNL"}
    for bib in ("auto", "mkl", "onednn"):
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", "tiny",
                            "--device", "cpu", "--biblioteka", bib], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        izlaz = r.stdout + r.stderr
        assert r.returncode == 0, izlaz[-2000:]
        t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
        o = t["obrada"]
        print(bib, cpu, {k: o.get(k) for k in ("biblioteka", "biblioteka_razlog", "procesor", "sekundi")})
        print("\n".join(line for line in izlaz.splitlines() if "backend" in line or "CPU:" in line))
        ocekivano = procesor.zadana_biblioteka(cpu["proizvodjac"], env) if bib == "auto" else bib
        assert o["biblioteka"] == ocekivano
        assert o["procesor"]["naziv"] == cpu["naziv"]
        assert len(t["words"]) >= 5
        # ono što CTranslate2 kaže da koristi = ono što Shofe misli da koristi
        assert f"GEMM_S8 backend: {gemm[ocekivano]}" in izlaz, izlaz[-2000:]
        assert procesor.NAZIV[ocekivano] in r.stdout   # ispis „procesor … (MKL), 4 niti"
