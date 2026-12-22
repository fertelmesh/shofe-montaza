"""M27.1b: tekst s hrvatskim navodnicima u naredbi — isto u bashu, Windows PowerShellu 5.1 i PowerShellu 7.

PowerShell „ “ ” smatra običnim dvostrukim navodnicima (about_Quoting_Rules), pa se tekst u "…" s „…” unutra
prekine na navodniku (M26.4, fixtures/powershell_m26_4/sazetak.txt):
  --od "kaže „eee” pa"           → 'kaže ' + 'eee pa'                       (5.1 i 7)
  --hook "“Klima u 2 koraka”"   → 'Klima' 'u' '2' 'koraka' (5.1), '' 'Klima' 'u' '2' 'koraka' (7)
Zato:
  - pravilo u SKILL.md: takav tekst u jednostrukim navodnicima '…' (radi u sve tri ljuske; uživo na Windowsu);
  - svaka Shofeova skripta (common.py → ljuska.ugradi) prepozna raspolovljen tekst i javi grešku sa savjetom,
    umjesto da tiho izreže krivi dio ili spremi okrnjen odgovor; na Windowsu i višak riječi dobije isti savjet.
"""
import argparse
import base64
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parent
SCRIPTS = R.parent / "shofe-montaza" / "scripts"
SKILL = R.parent / "shofe-montaza"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(R))

import ljuska  # noqa: E402
import powershell_proba as pp  # noqa: E402

# (bash, ps51, ps7) iz mjerenja M26.4, run 50913178850
IZ_MJERENJA = [
    (['shofe_projekt', 'makni', '--od', 'kaže „eee” pa', '--do', 'kraj.'],
     ['shofe_projekt', 'makni', '--od', 'kaže ', 'eee pa', '--do', 'kraj.'],
     ['shofe_projekt', 'makni', '--od', 'kaže ', 'eee pa', '--do', 'kraj.']),
    (['gotovo', 'N3', 'Izrezao sam „eee” i pauze; nova verzija je reel_v2.mp4.'],
     ['gotovo', 'N3', 'Izrezao sam ', 'eee i pauze; nova verzija je reel_v2.mp4.'],
     ['gotovo', 'N3', 'Izrezao sam ', 'eee i pauze; nova verzija je reel_v2.mp4.']),
    (['shofe_projekt', '--hook', '“Klima u 2 koraka”'],
     ['shofe_projekt', '--hook', 'Klima', 'u', '2', 'koraka'],
     ['shofe_projekt', '--hook', '', 'Klima', 'u', '2', 'koraka']),
]


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"))


@pytest.mark.parametrize("bash,ps51,ps7", IZ_MJERENJA)
def test_raspolovljen_tekst_iz_mjerenja(bash, ps51, ps7):
    assert ljuska.raspolovljen_tekst(bash) is None
    assert ljuska.raspolovljen_tekst(ps7)
    if ps51[-1] != "koraka":                 # 5.1 “…”: same riječi, bez traga → višak riječi (vidi dolje)
        assert ljuska.raspolovljen_tekst(ps51)
    z = ljuska.raspolovljen_tekst(ps7)
    assert "'kaže '" in z or "'Izrezao sam '" in z or z.startswith("''")


def test_obicni_argumenti_nisu_raspolovljeni():
    r = ljuska.raspolovljen_tekst
    for argv in pp.naredbe():
        assert r(argv["posix"]) is None, argv["naredba"]
    for n in pp.dodatno():
        assert r(n["posix"]) is None, n["naredba"]
    assert r(["serija", "SF klima", "--potpis", ""]) is None            # prazan na kraju
    assert r(["serija", "SF klima", "--potpis", "", "--mreza", "youtube"]) is None
    assert r(["C:/Users/Marko/Videos/Reel (1)/klip 1.mp4", "--out", "X"]) is None
    assert r(["--potpis", "Pratite nas\nSF klima"]) is None             # novi red unutra je u redu


def test_skripta_javi_raspolovljen_citat():
    """uredi.py bi bez provjere 'eee pa' uzeo kao vremena i javio krivu grešku (ili izrezao krivo)."""
    r = run("uredi.py", "nema_projekta", "makni", "--od", "kaže ", "eee pa", "--do", "kraj.")
    assert r.returncode == 2, r.stderr
    assert "raspolovljen" in r.stderr and "jednostrukim navodnicima" in r.stderr and "'kaže '" in r.stderr
    assert "nedostaje" not in r.stderr          # provjera prije čitanja projekta


@pytest.mark.parametrize("script,argv", [
    ("naredbe.py", ['gotovo', 'N3', 'Izrezao sam ', 'eee i pauze; nova verzija je reel_v2.mp4.']),
    ("naslovna.py", ['shofe_projekt', '--tekst', '', 'Klima', 'u', '2', 'koraka']),
    ("objava.py", ['serija', 'SF klima', '--napomena', 'ton ', 'ti, poziv']),
    ("efekti.py", ['projekt', 'dodaj', 'iza', '0:01-0:03', '--tekst', 'kaže ', 'eee']),
    ("isjecci.py", ['projekt', 'dodaj', '--od', 'kaže ', 'eee pa', '--do', 'kraj.']),
])
def test_sve_skripte_s_tekstom(script, argv):
    r = run(script, *argv)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert ljuska.SAVJET_NAVODNICI in r.stderr


def test_isti_tekst_u_jednostrukim_navodnicima_prolazi():
    """Oblik iz pravila: bash ga preda cijelog (PowerShell uživo dolje), a provjera ga pusti."""
    argv = shlex.split("shofe_projekt makni --od 'kaže „eee” pa' --do 'kraj.'")
    assert argv[3] == "kaže „eee” pa" and ljuska.raspolovljen_tekst(argv) is None
    r = run("uredi.py", "nema_projekta", "makni", "--od", "kaže „eee” pa")
    assert r.returncode == 1 and "nedostaje" in r.stderr and "raspolovljen" not in r.stderr


def test_visak_rijeci_na_windowsu_dobije_savjet(monkeypatch, capsys):
    """“Klima u 2 koraka” u PowerShellu 5.1 stigne kao same riječi; argparse javi višak, Shofe doda zašto."""
    ljuska.ugradi()
    ap = argparse.ArgumentParser(prog="naslovna.py")
    ap.add_argument("projekt")
    ap.add_argument("--tekst")
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(SystemExit) as e:
        ap.parse_args(['shofe_projekt', '--tekst', 'Klima', 'u', '2', 'koraka'])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "unrecognized arguments: u 2 koraka" in err and ljuska.SAVJET_NAVODNICI in err
    # višak opcija (krivo ime opcije) nije stvar navodnika
    with pytest.raises(SystemExit):
        ap.parse_args(['shofe_projekt', '--tekts', 'x'])
    assert ljuska.SAVJET_NAVODNICI not in capsys.readouterr().err
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit):
        ap.parse_args(['shofe_projekt', '--tekst', 'Klima', 'u'])
    assert ljuska.SAVJET_NAVODNICI not in capsys.readouterr().err


def test_uredi_visak_rijeci_uz_citat():
    """--od “Prvo koliko” u 5.1 → --od Prvo + 'koliko' u vremena: greška kaže i zašto."""
    src = (SCRIPTS / "uredi.py").read_text(encoding="utf-8")
    assert "ljuska.SAVJET_NAVODNICI" in src


def test_ugradi_jednom_i_ne_dira_popis_iz_koda(monkeypatch):
    ljuska.ugradi()
    pk = argparse.ArgumentParser.parse_known_args
    ljuska.ugradi()
    assert argparse.ArgumentParser.parse_known_args is pk
    ap = argparse.ArgumentParser()
    ap.add_argument("x", nargs="*")
    monkeypatch.setattr(sys, "argv", ["skripta.py", "ok"])
    assert ap.parse_args(["a ", "b"]).x == ["a ", "b"]          # popis iz koda: bez provjere
    monkeypatch.setattr(sys, "argv", ["skripta.py", "a ", "b"])
    with pytest.raises(SystemExit):
        ap.parse_args()


def test_pravilo_u_uputama():
    s = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "--od 'kaže „eee” pa'" in s and "single quotes" in s and "PowerShell" in s
    assert "single quotes" in (SKILL / "upute" / "naredbe.md").read_text(encoding="utf-8")
    assert "single quotes" in (SKILL / "upute" / "stranica.md").read_text(encoding="utf-8")
    dod = [n for n in pp.dodatno() if "'" in n["naredba"] and any(c in n["naredba"] for c in "„“”")]
    assert len(dod) >= 5
    for n in dod:
        assert any(c in a for a in n["posix"] for c in "„“”"), n["posix"]


def _ps_skripta(exe, script, args):
    cmd = f"& '{sys.executable}' '{SCRIPTS / script}' {args}; exit $LASTEXITCODE"
    enc = base64.b64encode(cmd.encode("utf-16-le")).decode()
    return subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                          capture_output=True, env=dict(os.environ, PYTHONUTF8="1"), timeout=120)


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell 5.1 postoji samo na Windowsu")
def test_powershell_uzivo(tmp_path):
    odjek = tmp_path / "odjek.py"
    odjek.write_text(pp.ODJEK, encoding="utf-8")
    izlaz = tmp_path / "argv.json"
    ljuske = [x for x in (shutil.which("powershell.exe") or shutil.which("powershell"), shutil.which("pwsh")) if x]
    assert ljuske
    for exe in ljuske:
        # jednostruki navodnici: isto kao bash
        for n in pp.dodatno():
            if "'" in n["naredba"] and any(c in n["naredba"] for c in "„“”"):
                assert pp._ps(exe, sys.executable, odjek, n["argumenti"], izlaz) == n["posix"], (exe, n["naredba"])
        # dvostruki: prava skripta javi savjet (ne tiho krivi rezultat)
        for script, args in [("uredi.py", 'nema_projekta makni --od "kaže „eee” pa" --do "kraj."'),
                             ("naredbe.py", 'gotovo N3 "Izrezao sam „eee” i pauze."'),
                             ("naslovna.py", 'nema_projekta --tekst "“Klima u 2 koraka”"')]:
            r = _ps_skripta(exe, script, args)
            err = r.stderr.decode("utf-8", "replace")
            assert r.returncode == 2 and "jednostrukim navodnicima" in err, (exe, script, r.returncode, err)
