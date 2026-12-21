"""M25.4a: Windows (Smart App Control) blokira dijelove Shofea; instalacija jednim retkom i INSTALIRAJ.bat iz ZIP-a."""
import json
import os
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "shofe-montaza"
sys.path.insert(0, str(SKILL / "scripts"))

import blokada  # noqa: E402
import doctor  # noqa: E402
import upute_skilla  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "sac_m25_4a" / "rezultat.json"
HR = "Pravilnik kontrole aplikacija blokirao je ovu datoteku"      # Windows ispiše na jeziku sustava


def dll(tekst=None):
    return ImportError(f"DLL load failed while importing _bundle: {tekst or blokada.poruka_sustava()}.")


# --- prepoznavanje ---------------------------------------------------------------------------------------------

def test_je_blokada():
    assert blokada.je_blokada(dll())
    assert not blokada.je_blokada(ModuleNotFoundError("No module named 'av'"))
    assert not blokada.je_blokada(ImportError("DLL load failed while importing x: The specified module could not be found."))
    ex = OSError("bilo što")
    ex.winerror = 4551
    assert blokada.je_blokada(ex)
    # numpy i cv2 grešku DLL-a zamotaju u svoju
    try:
        try:
            raise dll()
        except ImportError as unutra:
            raise ImportError("import numpy failed") from unutra
    except ImportError as vani:
        assert blokada.je_blokada(vani)


def test_poruka_na_jeziku_sustava(monkeypatch):
    monkeypatch.setattr(blokada, "poruka_sustava", lambda: HR)
    assert blokada.je_blokada(dll(HR)) and blokada.je_blokada(dll(blokada.ENGLESKI))


@pytest.mark.skipif(os.name != "nt", reason="tekst greške 4551 daje samo Windows")
def test_windows_zna_poruku():
    import ctypes
    assert ctypes.FormatError(blokada.KOD).strip().rstrip(".") == blokada.poruka_sustava()
    assert blokada.stanje() in (None, "isključen", "uključen", "proba")


@pytest.mark.skipif(os.name == "nt", reason="izvan Windowsa nema Smart App Controla")
def test_stanje_izvan_windowsa():
    assert blokada.stanje() is None


# --- doctor.py --------------------------------------------------------------------------------------------------

def blokiraj(monkeypatch, *imena):
    """`import ime` digne istu grešku kao kad Windows blokira DLL paketa."""
    import builtins
    pravi = builtins.__import__

    def uvoz(ime, *a, **k):
        if ime.split(".")[0] in imena:
            raise dll()
        return pravi(ime, *a, **k)
    for i in imena:
        for m in [m for m in sys.modules if m.split(".")[0] == i]:
            monkeypatch.delitem(sys.modules, m)
    monkeypatch.setattr(builtins, "__import__", uvoz)


def pokreni(monkeypatch, capsys, *arg):
    monkeypatch.setattr(sys, "argv", ["doctor.py", *arg])
    try:
        doctor.main()
        kod = 0
    except SystemExit as ex:
        kod = ex.code
    return kod, capsys.readouterr().out


def test_doctor_kaze_blokirano_a_ne_nije_instaliran(monkeypatch, capsys):
    blokiraj(monkeypatch, "faster_whisper", "sherpa_onnx", "onnx_asr")
    pip = []
    monkeypatch.setattr(doctor, "pokreni_install", lambda: pip.append("install.ps1") or 0)
    for arg in ([], ["--popravi"]):             # ni --popravi ne instalira ponovno: ne pomaže
        kod, t = pokreni(monkeypatch, capsys, *arg)
        assert kod == blokada.IZLAZ == 3
        assert f"[!!] whisper: faster-whisper: {doctor.BLOKIRANO}" in t
        assert "faster-whisper nije instaliran" not in t and "[OK] python" in t
        assert blokada.UPUTA in t and "Instaliram" not in t
    assert not pip


def test_doctor_numpy_blokiran_bez_tudjih_poruka(monkeypatch, capfd):
    """OpenCV i onnxruntime bez numpyja sami ispišu traceback i „pip install numpy” — do njih se ne smije doći."""
    blokiraj(monkeypatch, "numpy")
    assert doctor.check_opencv() == (False, f"OpenCV: {doctor.BLOKIRANO}")
    assert doctor.check_onnx_asr() == (False, f"onnx-asr: {doctor.BLOKIRANO}")
    o = capfd.readouterr()
    assert "Traceback" not in o.err and "pip install" not in o.out + o.err


def test_doctor_ffmpeg_blokiran(monkeypatch):
    def run(*a, **k):
        ex = OSError("blokirano")
        ex.winerror = 4551
        raise ex
    monkeypatch.setattr(doctor, "find_tool", lambda i: i)
    monkeypatch.setattr(doctor, "subprocess", types.SimpleNamespace(run=run))
    assert doctor.check_ffmpeg() == (False, f"ffmpeg: {doctor.BLOKIRANO}")


def test_doctor_paket_stvarno_nedostaje(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    kod, t = pokreni(monkeypatch, capsys)
    assert kod == 1 and "faster-whisper nije instaliran" in t and "Smart App Control" not in t


def test_uputa_posteno():
    """Isključivanje zaštite je Markova odluka: piše što gubi i da povratak nije uvijek moguć."""
    u = blokada.UPUTA
    assert "tvoja odluka" in u and "cijelo računalo" in u and "Ponovno uključivanje" in u
    s = upute_skilla.sve()
    assert "WinError 4551" in s and "turn the protection off yourself" in s


# --- instalacija ------------------------------------------------------------------------------------------------

def test_install_ps1_cita_izlaz_3():
    ps = (SKILL / "install.ps1").read_text(encoding="utf-8-sig")
    assert f"$doctor -eq {blokada.IZLAZ}" in ps and blokada.VRIJEDNOST in ps
    assert ps.index(f"$doctor -eq {blokada.IZLAZ}") < ps.index("$pip -ne 0")      # blokada nije greška pipa


def test_jedan_redak():
    raw = (ROOT / "instaliraj.ps1").read_bytes()
    raw.decode("ascii")                                                    # irm | iex: bez BOM-a i kvačica
    kod = "\n".join(l for l in raw.decode("ascii").splitlines() if not l.lstrip().startswith("#"))
    assert not re.search(r"\bexit\b", kod)                                 # zatvorio bi Markov prozor
    assert "install.ps1" in kod and "-ExecutionPolicy Bypass" in kod
    redak = "irm https://raw.githubusercontent.com/fertelmesh/shofe-montaza/main/instaliraj.ps1 | iex"
    for p in (ROOT / "README.md", SKILL / "README.md", SKILL / "upute" / "instalacija.md", ROOT / "instaliraj.ps1"):
        assert redak in p.read_text(encoding="utf-8"), p


@pytest.mark.skipif(os.name != "nt", reason=".bat")
def test_bat_iz_neraspakiranog_zipa(tmp_path):
    """Dvoklik na .bat unutar ZIP-a: Windows ga sam kopira u privremenu mapu, bez install.ps1."""
    b = tmp_path / "INSTALIRAJ.bat"
    b.write_bytes((SKILL / "INSTALIRAJ.bat").read_bytes())
    r = subprocess.run(["cmd.exe", "/c", str(b)], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    assert r.returncode == 2 and "Izdvoji sve" in r.stdout, r.stdout + r.stderr


# --- pravo mjerenje (sac.yml) ----------------------------------------------------------------------------------

def test_pravo_mjerenje():
    for r in json.loads(FIX.read_text(encoding="utf-8")):
        assert r["pravilo"]["ukljuceno"]
        assert all(v["kod"] == 0 for v in r["bez"].values())
        assert r["uz"]["python"]["kod"] == 0 and r["uz"]["node"]["kod"] == 0        # potpisani prolaze
        assert r["uz"]["numpy"]["kod"] != 0 and r["uz"]["ffmpeg"]["kod"] != 0
        d = r["uz"]["doctor"]
        assert d["kod"] == 3 and "Traceback" not in d["ispis"]
        assert r["instalacija"]["kod"] == 3 and not r["instalacija"]["traceback"]
