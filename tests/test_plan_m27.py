"""M26.4 (plan M27): naredbe iz uputa kad ih Claude pokrene u PowerShellu.

Claude Code na Windowsu bez Gita radi u Windows PowerShellu 5.1 (code.claude.com/docs/en/setup, 2026-12). Mjerenje
`tests/powershell_proba.py` na windows-latest (run 50913178850, `fixtures/powershell_m26_4/sazetak.txt`): od 175
naredbi iz SKILL.md i upute/*.md bash i PowerShell 5.1 različito razdvoje samo 3, sve tri `--varijable '{"…": …}'`
(navodnici unutar argumenta nestanu, a s razmakom u vrijednosti argument se i raspolovi); PowerShell 7.6: 0.
Zarez (`--kadar 1,5,12`), hrvatska slova, `$`, apostrof, zagrade i razmaci u putu stignu isto kao u bashu.
Od 11 argumenata kakve Claude sam piše razlikuje se 5 u PowerShellu 5.1 i 3 u PowerShellu 7: hrvatski navodnici
„…” / “…” unutar "…" raspadnu tekst u oba (PowerShell ih smatra navodnicima), a prazan argument (`--potpis ""`)
PowerShell 5.1 izgubi.

Dio na Windowsu provjerava to ponašanje uživo (powershell.exe postoji na svakom Windowsu); ostalo gleda zapis.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))

import powershell_proba as pp  # noqa: E402

F = R / "fixtures" / "powershell_m26_4" / "sazetak.txt"
CITAT = '--od "kaže „eee” pa"'
JSON_ARG = """--varijable '{"broj": "350", "opis": "uštede godišnje"}'"""


def test_naredbe_iz_uputa_se_daju_izvaditi():
    ns = pp.naredbe()
    assert len(ns) >= 150, len(ns)
    imena = {n["skripta"] for n in ns}
    assert {"prepare.py", "transcribe.py", "plan.py", "render.py", "efekti.py", "isjecci.py", "uredi.py"} <= imena
    kadar = [n for n in ns if n["datoteka"] == "SKILL.md" and "--kadar" in n["posix"]]
    assert kadar and kadar[0]["posix"][-1] == "1,5,12"
    # izborno s izborom (`[--format 9:16|16:9]`) se izostavi, zamjensko ime postane X
    prep = next(n for n in ns if n["datoteka"] == "SKILL.md" and n["skripta"] == "prepare.py")
    assert prep["posix"] == ["X", "--out", "X/shofe_projekt"]


def test_zapis_mjerenja():
    t = F.read_text(encoding="utf-8")
    assert "Naredbi iz uputa: 175" in t
    assert "ps51 (PowerShell 5.1." in t and "drukčije nego bash 3 / 175" in t
    assert "ps7 (PowerShell 7." in t and "drukčije nego bash 0 / 175" in t
    # sve tri su JSON u jednostrukim navodnicima
    assert t.split("ps7 (")[0].count("ps51 → [") == 3 and t.count("--varijable") >= 6
    dod = t.split("Argumenti kakve Claude sam napiše: 11", 1)[1]
    assert dod.count("ps51 → isto") == 6 and dod.count("ps7 → isto") == 8
    assert "ps51 → ['shofe_projekt', 'makni', '--od', 'kaže ', 'eee pa', '--do', 'kraj.']" in dod
    assert "'{broj: 350, jedinica: eura, opis: uštede', 'godišnje}'" in t


def test_upute_vise_nemaju_json_u_navodnicima():
    """M27.1a: oblik koji PowerShell 5.1 kvari više ne stoji u uputama (sad `--var kljuc=vrijednost`)."""
    ns = [n for n in pp.naredbe() if any('"' in a for a in n["posix"]) or "--varijable" in n["posix"]]
    assert ns == [], [n["naredba"] for n in ns]
    assert sum("--var" in n["posix"] for n in pp.naredbe()) >= 4


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell 5.1 postoji samo na Windowsu")
def test_powershell_uzivo(tmp_path):
    ps51 = shutil.which("powershell.exe") or shutil.which("powershell")
    assert ps51
    odjek = tmp_path / "odjek.py"
    odjek.write_text(pp.ODJEK, encoding="utf-8")
    izlaz = tmp_path / "argv.json"
    py = sys.executable

    def u(exe, args):
        return pp._ps(exe, py, odjek, args, izlaz)

    # JSON u jednostrukim navodnicima: navodnici nestanu, razmak raspolovi argument
    dobiveno = u(ps51, JSON_ARG)
    assert dobiveno == ["--varijable", "{broj: 350, opis: uštede", "godišnje}"], dobiveno
    # ono što radi isto kao bash
    assert u(ps51, "shofe_projekt --kadar 1,5,12") == ["shofe_projekt", "--kadar", "1,5,12"]
    assert u(ps51, '--imena "G1=Marko,G2=Ivan"') == ["--imena", "G1=Marko,G2=Ivan"]
    # prazan argument nestane (samo 5.1)
    assert u(ps51, '--potpis ""') == ["--potpis"]
    # hrvatski navodnici „…” i “…” su za PowerShell (5.1 i 7) navodnici: tekst se raspadne
    assert u(ps51, CITAT) == ["--od", "kaže ", "eee pa"]
    pwsh = shutil.which("pwsh")
    if pwsh:
        assert json.loads(u(pwsh, JSON_ARG)[1]) == {"broj": "350", "opis": "uštede godišnje"}
        assert u(pwsh, '--potpis ""') == ["--potpis", ""]
        assert u(pwsh, CITAT) == ["--od", "kaže ", "eee pa"]
