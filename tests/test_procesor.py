"""M7.4c: procesor i biblioteka za množenje matrica u CTranslate2 (MKL na Intelu, oneDNN drugdje)."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import procesor as P  # noqa: E402


@pytest.mark.parametrize("tekst, ocekivano", [
    ("GenuineIntel", "Intel"), ("AuthenticAMD", "AMD"),
    ("Intel64 Family 6 Model 85 Stepping 7, GenuineIntel", "Intel"),
    ("AMD64 Family 25 Model 1 Stepping 1, AuthenticAMD", "AMD"),
    ("AMD Ryzen 7 5800H with Radeon Graphics", "AMD"), ("Apple M2", "ARM"), ("x86_64", None), (None, None)])
def test_proizvodjac(tekst, ocekivano):
    assert P._proizvodjac(tekst) == ocekivano


def test_podaci_na_ovom_racunalu():
    cpu = P.podaci()
    assert cpu["naziv"] and cpu["logickih"] == os.cpu_count()
    if sys.platform.startswith("linux") or sys.platform == "win32":
        # CI i Markov laptop su x86: proizvođač se mora prepoznati (o njemu ovisi biblioteka)
        import platform
        if platform.machine().lower() in ("x86_64", "amd64"):
            assert cpu["proizvodjac"] in ("Intel", "AMD"), cpu


def test_zadana_biblioteka_kao_ctranslate2():
    assert P.zadana_biblioteka("Intel", {}) == "mkl"
    assert P.zadana_biblioteka("AMD", {}) == "onednn"
    assert P.zadana_biblioteka(None, {}) == "onednn"
    assert P.zadana_biblioteka("AMD", {"CT2_USE_MKL": "1"}) == "mkl"
    assert P.zadana_biblioteka("Intel", {"CT2_USE_MKL": "0"}) == "onednn"
    assert P.zadana_biblioteka("Intel", {"CT2_USE_MKL": ""}) == "mkl"


def test_postavi(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path))
    amd = {"naziv": "AMD Ryzen 5 5600U", "proizvodjac": "AMD"}
    env = {}
    assert P.postavi("auto", amd, env) == ("onednn", "zadano") and "CT2_USE_MKL" not in env
    env = {}
    assert P.postavi("mkl", amd, env) == ("mkl", "rucno") and env["CT2_USE_MKL"] == "1"
    env = {}
    assert P.postavi("onednn", {"naziv": "x", "proizvodjac": "Intel"}, env) == ("onednn", "rucno")
    assert env["CT2_USE_MKL"] == "0"
    # izmjereno brže (doctor.py --brzina) → auto ga uzme, ali samo na istom procesoru
    assert P.zapamti("AMD Ryzen 5 5600U", "mkl", 1.31, {"skupno": 30, "druga": 23})
    d = json.loads((tmp_path / P.DATOTEKA).read_text(encoding="utf-8"))
    assert d["biblioteka"] == "mkl" and d["ubrzanje"] == 1.31
    env = {}
    assert P.postavi("auto", amd, env) == ("mkl", "zapamceno") and env["CT2_USE_MKL"] == "1"
    env = {}
    assert P.postavi("auto", {"naziv": "AMD Ryzen 7 7840U", "proizvodjac": "AMD"}, env) == ("onednn", "zadano")
    # okolina koju je netko sam postavio ima prednost pred zapamćenim
    env = {"CT2_USE_MKL": "0"}
    assert P.postavi("auto", amd, env) == ("onednn", "okolina") and env["CT2_USE_MKL"] == "0"
    # brisanje izbora
    P.zapamti("AMD Ryzen 5 5600U", None, 1.02)
    assert not (tmp_path / P.DATOTEKA).exists()
    assert P.postavi("auto", amd, {}) == ("onednn", "zadano")
    # pokvarena datoteka ne ruši transkripciju
    (tmp_path / P.DATOTEKA).write_text("{nije json", encoding="utf-8")
    assert P.postavi("auto", amd, {}) == ("onednn", "zadano")


def test_opis():
    cpu = {"naziv": "AMD EPYC 7763 64-Core Processor"}
    assert P.opis(cpu, "onednn", "zadano") == "AMD EPYC 7763 64-Core Processor (oneDNN)"
    assert P.opis(cpu, "mkl", "zapamceno") == "AMD EPYC 7763 64-Core Processor (MKL, izmjereno brže)"
    assert P.opis({}, None) == "nepoznat procesor"


def test_transcribe_postavi_okolinu_prije_uvoza(tmp_path):
    """transcribe.py postavi CT2_USE_MKL prije `import faster_whisper` (lažni paket zapiše što je vidio)
    i zapiše procesor i biblioteku u obrada."""
    import subprocess
    lazni = tmp_path / "lazni" / "faster_whisper"
    lazni.mkdir(parents=True)
    (lazni / "__init__.py").write_text('''
import os, time
from types import SimpleNamespace as NS
VIDIO = os.environ.get("CT2_USE_MKL")
class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        w = [NS(word=" mkl" if VIDIO == "1" else " drugo", start=0.2, end=0.8, probability=0.9)]
        return iter([NS(start=0.0, end=1.0, text="x", words=w)]), NS(language="hr", duration=len(audio) / 16000)
class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, **kw):
        return self.model.transcribe(audio)
''', encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=3", "-f", "lavfi", "-i", "color=c=gray:s=64x36:r=5:d=3",
                    "-shortest", "-c:a", "aac", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(proj / "source.mp4")],
                   check=True)
    env = {k: v for k, v in os.environ.items() if k != "CT2_USE_MKL"}
    env.update(PYTHONUTF8="1", SHOFE_PODACI=str(tmp_path / "podaci"),
               PYTHONPATH=os.pathsep.join([str(lazni.parent), env.get("PYTHONPATH", "")]))
    for bib, rijec in (("mkl", "mkl"), ("onednn", "drugo")):
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--device", "cpu",
                            "--biblioteka", bib, "--bez-popravka"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
        assert [w["w"].strip() for w in t["words"]] == [rijec]
        assert t["obrada"]["biblioteka"] == bib and t["obrada"]["biblioteka_razlog"] == "rucno"
        assert t["obrada"]["procesor"]["naziv"] == P.podaci()["naziv"]
        assert P.NAZIV[bib] in r.stdout


# --- M17.2d2f: niti i VNNI ------------------------------------------------------------------------------------

def test_broj_niti():
    assert [P.broj_niti(n) for n in (1, 2, 4, 6, 8, 12, 16, 32)] == [1, 2, 4, 4, 4, 6, 8, 16]
    assert P.broj_niti() >= 1


def test_int8_ubrzanje_iz_zastavica():
    zen3 = "fpu sse4_2 avx avx2 fma bmi2".split()
    assert P.int8_ubrzanje(zastavice=zen3) == {"avx2": True, "avx512": False, "vnni": False}
    zen4 = zen3 + ["avx512f", "avx512_vnni"]
    assert P.int8_ubrzanje(zastavice=zen4) == {"avx2": True, "avx512": True, "vnni": True}
    alder = zen3 + ["avx_vnni"]                       # Alder Lake: VNNI bez AVX-512
    assert P.int8_ubrzanje(zastavice=alder)["vnni"] is True


def test_int8_ubrzanje_iz_numpyja():
    """Windows / Mac: numpy vidi samo AVX512-VNNI — bez njega se ne zna (AVX-VNNI se ne može provjeriti)."""
    assert P.int8_ubrzanje(numpy_znacajke={"AVX2": True, "AVX512F": True, "AVX512VNNI": True})["vnni"] is True
    u = P.int8_ubrzanje(numpy_znacajke={"AVX2": True, "AVX512F": False, "AVX512VNNI": False})
    assert u == {"avx2": True, "avx512": False, "vnni": None}
    assert P.int8_ubrzanje(numpy_znacajke={}) == {"avx2": None, "avx512": None, "vnni": None}


def test_int8_ubrzanje_na_ovom_racunalu():
    u = P.int8_ubrzanje()
    assert set(u) == {"avx2", "avx512", "vnni"} and all(v in (True, False, None) for v in u.values())
    assert P.opis_int8(u) in ("VNNI", "bez VNNI-ja", "VNNI ?")
