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


# Što klip2 stvarno govori (tests/make_fixtures.py, espeak-ng): „Drugi korak, skinite filter i operite ga mlakom
# vodom. To je to, vidimo se u Sunčanom putu!" Riječi koje tiny bez upita sigurno čuje (CI, svi procesori):
KLIP2_GOVOR = {"to", "je", "i", "vidimo", "se", "u", "sunčanom"}


def _rijeci(words):
    return [w["w"].lower().strip(".,!?") for w in words]


def _odjek_upita(words):
    """Udio riječi koje su iz rječnika (početni upit). „Kutina, Kutina, SF klima uređaj, Sunčani4M" = 1,0."""
    sys.path.insert(0, str(SCRIPTS))
    import rjecnik
    pojmovi = {d.lower().strip(".,!?") for t in rjecnik.prompt_terms() for d in t.split()}
    r = _rijeci(words)
    return sum(x in pojmovi for x in r) / max(1, len(r))


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny_skupno_isto_kao_serijski(tmp_path):
    """M7.1a: skupna obrada (BatchedInferencePipeline) s pravim modelom daje iste riječi i vremena kao serijska.

    M16.2c: uspoređuje se dekodiranje BEZ upita rječnika (SHOFE_UPIT=bez). S upitom tiny na klip2 ili čuje govor
    („Tog je kronak, skini trefi otem, i opevite kam rakom modom. Tog je to, vidimo se u sunčanom puto.") ili
    samo ponovi upit („Kutina, Kutina, SF klima uređaj, Sunčani4M, klima uređaj") — a što od toga, ovisi o
    procesoru i biblioteci, ne o slučaju (38 CI poslova: isti tekst na istom stroju svaki put). Test je padao
    točno na Windowsu s Intel Xeon 8573C + MKL (4 / 4): serijski govor, skupno upit. Bez upita oba načina
    moraju čuti GOVOR (nijedan ne smije biti odjek upita), pa je provjera skupno = serijski stroža nego prije,
    kad su znala oba ponoviti upit i „slagati se". Upit u skupnom načinu ide kao i prije (test_transcribe_nacin).
    """
    pytest.importorskip("faster_whisper")
    clips = tmp_path / "k"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "klip2.mp4")
    proj = tmp_path / "p"
    r = subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    env = dict(os.environ, SHOFE_UPIT="bez", SHOFE_DIJAGNOZA="1", PYTHONUTF8="1")
    rez = {}
    for nacin in ("serijski", "skupno"):
        # --bez-skrivenog: tiny razvuče riječi na različitim mjestima u dva načina, a ponovno prepisivanje
        # predugih riječi (M10.1b) onda doda različite riječi — ovdje se uspoređuje samo dekodiranje
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", "tiny",
                            "--nacin", nacin, "--bez-skrivenog"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        assert r.returncode == 0, r.stderr
        rez[nacin] = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
        o = rez[nacin]["obrada"]
        assert o["nacin"] == nacin
        print(nacin, {k: o.get(k) for k in ("procesor", "biblioteka", "upit", "dijagnoza")},
              " ".join(w["w"] for w in rez[nacin]["words"]))
    a, b = rez["serijski"]["words"], rez["skupno"]["words"]
    assert len(a) >= 5 and len(b) >= 5
    for nacin, w in (("serijski", a), ("skupno", b)):
        assert _odjek_upita(w) < 0.5, (nacin, _rijeci(w))          # nije „Kutina, Kutina, SF klima…"
        assert len(KLIP2_GOVOR & set(_rijeci(w))) >= 4, (nacin, _rijeci(w))
    sa, sb = set(_rijeci(a)), set(_rijeci(b))
    assert len(sa & sb) >= 5, (sa, sb)
    starts = [w["s"] for w in b]
    assert starts == sorted(starts) and all(0 <= w["s"] <= w["e"] <= 10.0 for w in b)
    # ista riječ na istom mjestu u nizu ≈ isto vrijeme (±0,5 s); niz poravnan difflibom (riječi se ponavljaju)
    import difflib
    na, nb = _rijeci(a), _rijeci(b)
    parovi = [(a[m.a + k], b[m.b + k]) for m in difflib.SequenceMatcher(None, na, nb, autojunk=False).get_matching_blocks()
              for k in range(m.size)]
    assert len(parovi) >= 5
    assert sum(abs(x["s"] - y["s"]) <= 0.5 for x, y in parovi) >= 0.8 * len(parovi), parovi


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny_odjek_upita(tmp_path):
    """M16.2d: zadana transkripcija (S upitom rječnika) ne smije ostaviti odjek upita. Na Linuxu (EPYC 7763) tiny s
    upitom na klip2 u oba načina napiše samo „Kutina, Kutina, SF klima uređaj, Sunčani4M, klima uređaj" (M16.2c);
    popravak odjeka taj dio prepiše bez upita → govor. Na procesorima gdje tiny i s upitom čuje govor nema što
    popraviti, a provjera je ista."""
    pytest.importorskip("faster_whisper")
    clips = tmp_path / "k"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "klip2.mp4")
    proj = tmp_path / "p"
    r = subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    env = {k: v for k, v in os.environ.items() if k not in ("SHOFE_UPIT", "SHOFE_ODJEK")}
    env.update(SHOFE_DIJAGNOZA="1", PYTHONUTF8="1")
    for nacin in ("serijski", "skupno"):
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", "tiny",
                            "--nacin", nacin], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env)
        assert r.returncode == 0, r.stderr
        t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
        words, odj = t["words"], t["obrada"].get("odjek_upita")
        print(nacin, t["obrada"].get("procesor"), " ".join(w["w"] for w in words), "| odjek:",
              [(z["tekst"], z["culo"], z["odluka"]) for z in (odj or {}).get("popis", [])])
        assert t["obrada"]["upit"] == "glavni"
        assert _odjek_upita(words) < 0.5, (nacin, _rijeci(words))
        assert len(KLIP2_GOVOR & set(_rijeci(words))) >= 3, (nacin, _rijeci(words))
        assert all(z["odluka"] != "zadržano" for z in (odj or {}).get("popis", [])), odj


UZORKUJ = """
import json, sys
sys.path.insert(0, sys.argv[1])
import transcribe
sjeme = sys.argv[3] == "da"
if sjeme:
    model, _ = transcribe.load_model("tiny", "cpu", 2)
else:
    from faster_whisper import WhisperModel
    model = WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)
# samo uzorkovanje (temperatura 1,0): ono što serijski radi kad dekodiranje s temperaturom 0 ne prođe pragove
audio = transcribe.load_audio(sys.argv[2])   # naš ffmpeg, kao proizvod (PyAV u CI-ju ne radi)
segs, _ = model.transcribe(audio, language="hr", temperature=1.0, best_of=1,
                           condition_on_previous_text=False, vad_filter=False)
print(json.dumps([s.text for s in segs], ensure_ascii=False))
"""


@pytest.mark.skipif(os.environ.get("SHOFE_WHISPER_TEST") != "1", reason="postavi SHOFE_WHISPER_TEST=1")
def test_transcribe_tiny_sjeme_uzorkovanja(tmp_path):
    """M16.2c: uzorkovanje (temperatura > 0) s Shofeovim sjemenom daje isti tekst u dva zasebna procesa; bez
    sjemena (kao do 0.99.19) CTranslate2 svaki put uzme drugo sjeme — samo se ispiše."""
    pytest.importorskip("faster_whisper")
    skripta = tmp_path / "uzorkuj.py"
    skripta.write_text(UZORKUJ, encoding="utf-8")

    def uzorak(sjeme):
        r = subprocess.run([sys.executable, str(skripta), str(SCRIPTS), str(FIX / "klip2.mp4"), sjeme],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONUTF8="1"))
        assert r.returncode == 0, r.stderr[-2000:]
        return json.loads(r.stdout.strip().splitlines()[-1])

    s1, s2 = uzorak("da"), uzorak("da")
    b1, b2 = uzorak("ne"), uzorak("ne")
    print("sa sjemenom:", s1, "|", s2)
    print("bez sjemena:", b1, "|", b2, "(isto)" if b1 == b2 else "(različito)")
    assert s1 and "".join(s1).strip()
    assert s1 == s2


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
