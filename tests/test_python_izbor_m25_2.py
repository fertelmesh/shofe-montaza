"""M25.2: podržani Python (python_izbor.py), doctor.py bez paketa i izbor u install.ps1."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "shofe-montaza"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))
import doctor  # noqa: E402
import instalacija as ins  # noqa: E402
import python_izbor as pi  # noqa: E402
import upute_skilla  # noqa: E402

PS1 = (SKILL / "install.ps1").read_text(encoding="utf-8-sig")


def _okolina():
    env = {k: v for k, v in os.environ.items() if k not in (pi.ZASTAVICA, "PYTHONPATH")}
    env["PYTHONUTF8"] = "1"
    return env


def _pokreni(*naredba, **k):
    return subprocess.run([str(x) for x in naredba], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=_okolina(), timeout=120, **k)


@pytest.fixture
def kopija(tmp_path):
    """Instalirana kopija skilla (put s razmakom i kvačicom, kao C:/Users/Marko Šimić)."""
    s = tmp_path / "Marko Šimić" / "shofe-montaza"
    shutil.copytree(SCRIPTS, s / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    for x in ("VERSION", "requirements.txt", "install.ps1"):
        shutil.copy(SKILL / x, s / x)
    for x in ("fonts", "styles"):
        shutil.copytree(SKILL / x, s / x)
    return s


def _lazni_python(mapa, kod=0):
    """„Python” koji samo ispiše da je pokrenut i s čime."""
    if os.name == "nt":
        p = mapa / "lazni python.bat"
        p.write_bytes(f"@echo off\r\necho PREBACEN %*\r\nexit /b {kod}\r\n".encode())
    else:
        p = mapa / "lažni python"
        p.write_text(f'#!/bin/sh\necho "PREBACEN $@"\nexit {kod}\n', encoding="utf-8")
        p.chmod(0o755)
    return p


# --- podržane verzije -------------------------------------------------------------------------------------------

def test_podrzan():
    for v in ((3, 11), (3, 12), (3, 13), (3, 14)):
        assert pi.podrzan(v, True)
    for v in ((3, 9), (3, 10), (3, 15), (3, 16)):
        assert not pi.podrzan(v, True)
    assert not pi.podrzan((3, 12), False)            # 32-bitni: onnxruntime nema kotač
    assert pi.raspon() == "3.11–3.14"


def test_isti_popis_u_install_ps1():
    m = re.search(r"\$podrzani = @\(([^)]*)\)", PS1)
    popis = re.findall(r'"([\d.]+)"', m.group(1))
    assert popis == [f"{a}.{b}" for a, b in reversed(pi.PODRZANI)]      # najnoviji prvi


# --- zapis i prebacivanje ---------------------------------------------------------------------------------------

def test_zapisi_i_zapisani(monkeypatch, tmp_path):
    monkeypatch.setattr(pi, "ZAPIS", tmp_path / "python.txt")
    assert pi.zapisani() is None
    assert pi.zapisi() == sys.executable and pi.zapisani() == sys.executable
    pi.ZAPIS.write_text(str(tmp_path / "nema" / "python.exe"), encoding="utf-8")   # deinstaliran
    assert pi.zapisani() is None
    pi.ZAPIS.write_text(f"\ufeff{sys.executable}\r\n", encoding="utf-8")           # Notepad / PowerShell: BOM, CRLF
    assert pi.zapisani() == sys.executable


def test_bez_zapisa_i_s_istim_pythonom_ne_prebacuje(kopija):
    r = _pokreni(sys.executable, kopija / "scripts" / "doctor.py", "--verzija")
    assert r.returncode == 0 and r.stdout.startswith("Shofe ")
    r = _pokreni(sys.executable, kopija / "scripts" / "python_izbor.py", "--zapisi")
    assert r.returncode == 0 and "Shofe radi s Pythonom" in r.stdout
    assert (kopija / "python.txt").read_text(encoding="utf-8").strip() == sys.executable
    r = _pokreni(sys.executable, kopija / "scripts" / "doctor.py", "--verzija")
    assert r.returncode == 0 and r.stdout.startswith("Shofe ")


def test_prebaci_argumenti_i_izlazni_kod(kopija):
    lazni = _lazni_python(kopija, kod=7)
    (kopija / "python.txt").write_text(f"{lazni}\n", encoding="utf-8")
    r = _pokreni(sys.executable, "-X", "utf8", kopija / "scripts" / "doctor.py", "--verzija")
    assert r.returncode == 7, r.stderr
    assert "PREBACEN" in r.stdout and "doctor.py" in r.stdout and "--verzija" in r.stdout and "-X utf8" in r.stdout
    # --zapisi zapisuje Python kojim je pokrenut, ne stari zapis
    r = _pokreni(sys.executable, kopija / "scripts" / "python_izbor.py", "--zapisi")
    assert "PREBACEN" not in r.stdout
    assert (kopija / "python.txt").read_text(encoding="utf-8").strip() == sys.executable


def test_nema_petlje_kad_se_put_ne_poklapa(kopija, monkeypatch):
    """Dijete naslijedi zastavicu pa se ne prebacuje ponovno, i kad zapisani put nije sys.executable."""
    monkeypatch.setattr(sys, "argv", [str(SCRIPTS / "doctor.py")])
    monkeypatch.setattr(pi, "zapisani", lambda: "/drugi/python")
    monkeypatch.delenv(pi.ZASTAVICA, raising=False)
    assert pi.treba_prebaciti() == "/drugi/python"
    monkeypatch.setenv(pi.ZASTAVICA, "1")
    assert pi.treba_prebaciti() is None
    monkeypatch.delenv(pi.ZASTAVICA)
    monkeypatch.setattr(sys, "argv", ["-c"])
    assert pi.treba_prebaciti() is None               # uvoz iz testa ili `python -c`


def _pokretne():
    return sorted(p.name for p in SCRIPTS.glob("*.py")
                  if "__main__" in p.read_text(encoding="utf-8") and p.name != "python_izbor.py")


def test_svaka_skripta_se_prebaci_prije_paketa(kopija):
    """Python bez ijednog paketa (-S) i zapisani Python: nijedna skripta ne padne na `import numpy`."""
    (kopija / "python.txt").write_text(f"{_lazni_python(kopija)}\n", encoding="utf-8")
    skripte = _pokretne()
    assert len(skripte) >= 35
    lose = {}
    for s in skripte:
        r = _pokreni(sys.executable, "-S", kopija / "scripts" / s, "--help")
        if r.returncode or not r.stdout.startswith("PREBACEN") or r.stderr.strip():
            lose[s] = (r.returncode, r.stdout[-200:], r.stderr[-300:])
    assert not lose


# --- doctor.py bez paketa / na nepodržanom Pythonu -----------------------------------------------------------------

def test_doctor_bez_paketa_nema_tracebacka(kopija):
    r = _pokreni(sys.executable, "-S", kopija / "scripts" / "doctor.py")
    assert r.returncode == 1
    assert "Traceback" not in r.stderr + r.stdout, r.stderr
    assert "[!!] whisper: faster-whisper nije instaliran" in r.stdout
    assert "[--] osoba: provjera čeka Python pakete (nema: numpy)" in r.stdout
    assert "Nedostaje:" in r.stdout and "--popravi" in r.stdout


def test_doctor_python_poruka(monkeypatch):
    monkeypatch.setattr(pi, "podrzan", lambda *a: False)
    ok, msg = doctor.check_python(False)
    assert not ok and "3.11–3.14" in msg and "transkripciju" in msg
    ok, msg = doctor.check_python(True)              # 3.15 jednom dobije sve pakete: ne smetaj
    assert ok and "paketi rade" in msg
    monkeypatch.setattr(pi, "podrzan", lambda *a: True)
    assert doctor.check_python(False)[0]             # paketi su zaseban redak


def test_popravi_na_nepodrzanom_ne_zove_pip(monkeypatch, capsys):
    """pip u Python 3.15 ne može uspjeti: na Windowsu ide install.ps1, drugdje poruka."""
    zvano = []
    monkeypatch.setattr(doctor, "check_python", lambda p: (False, "Python 3.15.3 …"))
    monkeypatch.setattr(doctor, "pokreni_install", lambda: zvano.append("install") or 0)
    pravi = subprocess.run

    def run(cmd, *a, **k):
        assert "pip" not in [str(x) for x in cmd]
        return pravi(cmd, *a, **k)
    monkeypatch.setattr(doctor.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["doctor.py", "--popravi"])
    with pytest.raises(SystemExit) as e:
        doctor.main()
    if os.name == "nt":
        assert zvano == ["install"] and e.value.code == 0
    else:
        assert e.value.code == 1 and "Instaliraj Python 3.11–3.14" in capsys.readouterr().out


# --- install.ps1 -----------------------------------------------------------------------------------------------

def test_install_ps1_redoslijed_i_poruke():
    f = PS1[PS1.index("function Find-Python"):PS1.index("$nadjen = @(Find-Python)")]
    assert f.index("$zapis") < f.index('Test-Python "python"') < f.index('Test-Python "py"')
    assert "bit_length" in PS1                                          # 64-bitni
    assert PS1.index("& pymanager install -y") < PS1.index("Python.Python.$novi")
    assert "Python.Python.3.12" not in PS1
    assert "python_izbor.py" in PS1 and "--zapisi" in PS1
    # svaki poziv Pythona ide izabranim (s argumentima za `py -3.14`)
    assert not re.search(r"& \$py (?!@pyArg)", PS1)
    # greška pipa: ne vrti „jos jednom” bez kraja
    assert "$pip = $LASTEXITCODE" in PS1 and "slikaj ovaj prozor" in PS1
    # ispis instalatera ne smije postati povratna vrijednost
    for l in PS1.splitlines():
        if "pymanager install" in l or "winget install -e --id \"Python" in l:
            assert l.rstrip().endswith("| Out-Host"), l
    raw = (SKILL / "install.ps1").read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n")


def test_instaliraj_bat_vrati_kod():
    b = (SKILL / "INSTALIRAJ.bat").read_text(encoding="ascii")
    assert b.index("set KOD=%ERRORLEVEL%") < b.index("pause") < b.index("exit /b %KOD%")


def test_skill_md_i_readme():
    s = upute_skilla.sve()
    assert "python.txt" in s and "install.ps1" in s
    r = (SKILL / "README.md").read_text(encoding="utf-8")
    assert "Python 3.15 zasad ne radi" not in r and "3.11–3.14" in r


def test_python_izbor_samo_standardna_biblioteka():
    drvo = ast.parse((SCRIPTS / "python_izbor.py").read_text(encoding="utf-8"))
    imena = {a.name.split(".")[0] for n in ast.walk(drvo) if isinstance(n, ast.Import) for a in n.names}
    imena |= {n.module.split(".")[0] for n in ast.walk(drvo) if isinstance(n, ast.ImportFrom)}
    assert imena <= set(sys.stdlib_module_names)


# --- mjerenje na Windowsu (instalacija.yml) ------------------------------------------------------------------------

def _mjerenje():
    p = ROOT / "tests" / "fixtures" / "instalacija_m25_2" / "rezultat.json"
    return json.loads(p.read_text(encoding="utf-8"))


def test_pravo_mjerenje_svih_osam():
    """Run 50700232281 (windows-latest, 21. 12. 2026.): svih osam scenarija od dvoklika do transkripcije, i kad je
    `python` na PATH-u 3.15 (doctor i dimni test idu tom naredbom → skripta se prebaci na zapisani)."""
    rez = _mjerenje()
    po = {r["scenarij"]: r for r in rez}
    assert set(po) == set(ins.REDOSLIJED) and ins.ne_rade(rez) == []
    for r in rez:
        assert ins.korak(r, "instaliraj")["zeleno_gotovo"] and not ins.korak(r, "doctor")["traceback"]
        assert f"Python {r['python']}" in ins.korak(r, "doctor")["python"]        # doctor radi zapisanim
    assert {s: po[s]["python"][:4] for s in ("3.15", "3.15+3.12", "upravitelj", "nema")} == {
        "3.15": "3.14", "3.15+3.12": "3.12", "upravitelj": "3.14", "nema": "3.14"}
    for s in ("3.15", "3.15+3.12", "upravitelj"):
        assert po[s]["python_pathu"].startswith("3.15.") and po[s]["python_naredba"] == "python"
    assert "python_pathu" not in po["nema"]
    assert ins.novi_podrzani(rez) == []


def test_novi_podrzani_i_ne_rade():
    rez = _mjerenje()
    r315 = next(r for r in rez if r["scenarij"] == "3.15")
    r315["paketi"] = {k: "da" for k in r315["paketi"]}              # onnxruntime jednom dobije kotač za 3.15
    assert ins.novi_podrzani(rez) == ["3.15"]
    r315["koraci"]["whisper"]["rijeci"] = 0
    assert ins.ne_rade([r for r in rez if r["scenarij"] != "nema"]) == ["3.15", "nema"]    # i kad rezultat nedostaje


def test_sazetak_trazi_sve(tmp_path):
    rez = _mjerenje()
    for i, r in enumerate(rez):
        (tmp_path / f"{i}.json").write_text(json.dumps(r), encoding="utf-8")
    naredba = (sys.executable, ROOT / "tests" / "instalacija.py", "sazetak", tmp_path, "--trazi-sve")
    assert _pokreni(*naredba).returncode == 0
    (tmp_path / "0.json").unlink()
    r = _pokreni(*naredba)
    assert r.returncode == 1 and "::error::prva instalacija ne radi: 3.11" in r.stdout
