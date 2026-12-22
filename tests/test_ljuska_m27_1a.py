"""M27.1a: podaci grafike i prazan argument isti u bashu, Windows PowerShellu 5.1 i PowerShellu 7.

Claude Code na Windowsu bez Gita naredbe pokreće u Windows PowerShellu 5.1 (M26.4). On iz
`--varijable '{"broj": "350", "opis": "uštede godišnje"}'` preda `{broj: 350, opis: uštede` + `godišnje}`, a prazan
argument (`--potpis ""`) izgubi. Zato:
  - `--var kljuc=vrijednost` (ponovljivo) u efekti.py i grafika.py — bez navodnika unutar argumenta;
  - stari JSON i dalje radi, a i ono što od njega preda PowerShell 5.1 (spojeno i pročitano, uz napomenu);
  - `objava.py --bez-potpisa` / `--bez-serije`, a `--potpis` / `--serija` bez vrijednosti znače isto;
  - upute i ispisi skripti nude samo `--var` (tests/powershell_proba.py: naredbe iz uputa bez navodnika unutra).
Oblici iz PowerShella 5.1 ovdje su prepisani iz mjerenja na windows-latest (fixtures/powershell_m26_4/sazetak.txt);
na Windowsu se isto provjeri i uživo.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parent
SCRIPTS = R.parent / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(R))

import grafika  # noqa: E402
import ljuska  # noqa: E402
from test_objava import projekt  # noqa: E402,F401  (projekt s reelom i isječcima)

# (bash, ps51) iz mjerenja M26.4, run 50913178850
IZ_MJERENJA = [
    (['--varijable', '{"broj": "200", "jedinica": "eura"}'],
     ['--varijable', '{broj: 200, jedinica: eura}']),
    (['--varijable', '{"tekst": "x", "polozaj": "gore"}', '--iza'],
     ['--varijable', '{tekst: x, polozaj: gore}', '--iza']),
    (['--varijable', '{"broj": "350", "jedinica": "eura", "opis": "uštede godišnje"}'],
     ['--varijable', '{broj: 350, jedinica: eura, opis: uštede', 'godišnje}']),
]


def _var(argv):
    a = ljuska.spoji_raspolovljeno(argv)
    return a, ljuska.varijable(a[a.index("--varijable") + 1])


@pytest.mark.parametrize("bash,ps51", IZ_MJERENJA)
def test_json_iz_powershella_51_procitan_isto_kao_iz_basha(bash, ps51):
    ab, (vb, nb) = _var(bash)
    ap, (vp, np_) = _var(ps51)
    assert ab == bash and nb is None
    assert len(ap) == len(bash)                      # raspolovljeno je opet jedan argument
    assert vp == {k: str(v) for k, v in vb.items()}  # vrijednosti kao tekst; predlošci primaju i "350"
    assert np_ and "PowerShell 5.1" in np_ and "--var" in np_


def test_spajanje_samo_kad_treba():
    s = ljuska.spoji_raspolovljeno
    assert s(["dodaj", "brojac", "1-3", "--varijable", "{broj: 1"]) == ["dodaj", "brojac", "1-3", "--varijable",
                                                                       "{broj: 1"]        # nema kraja: ne dira
    assert s(["--varijable={a: b", "c}", "--iza"]) == ["--varijable={a: b c}", "--iza"]
    assert s(["--html", "{a: b", "c}"]) == ["--html", "{a: b", "c}"]                     # druga opcija
    assert s(["--varijable"]) == ["--varijable"]


def test_citanje_bez_navodnika():
    j = ljuska.json_bez_navodnika
    assert j("{tekst: Pazi: vruće, sutra, polozaj: gore}") == {"tekst": "Pazi: vruće, sutra", "polozaj": "gore"}
    assert j("{}") == {}
    assert j("{stavke: [a, b]}") is None              # ugniježđeno se ne pogađa
    assert j("nije") is None and j("{bez dvotočke}") is None


def test_greske_nude_oblik_za_sve_ljuske():
    with pytest.raises(ValueError) as e:
        ljuska.varijable('{"broj": 2')
    assert "--var broj=350" in str(e.value) and "JSON" in str(e.value)
    with pytest.raises(ValueError) as e:
        ljuska.varijable("[1, 2]")
    assert "--var" in str(e.value)
    with pytest.raises(ValueError):
        ljuska.parse_var(["broj"])
    with pytest.raises(ValueError):
        ljuska.parse_var(["=5"])
    v, n = ljuska.varijable('{"broj": "1", "jedinica": "eura"}', ["broj=2", "opis=a=b"])
    assert v == {"broj": "2", "jedinica": "eura", "opis": "a=b"} and n is None   # --var ima prednost


@pytest.mark.parametrize("ime", list(grafika.predlosci()))
def test_primjer_svakog_predloska_kao_var(ime):
    prim = grafika.predlosci()[ime].get("primjer") or {}
    t = ljuska.var_argumenti(prim)
    argv = shlex.split(t)
    # bez navodnika unutar argumenta: ništa što PowerShell 5.1 može izgubiti
    assert not any(z in a for a in argv for z in "\"'„“”")
    assert argv[::2] == ["--var"] * len(prim)
    var = ljuska.parse_var(argv[1::2])
    assert list(var) == list(prim)
    assert grafika.provjeri_varijable(ime, var)[1] == []
    for k, v in prim.items():
        if not isinstance(v, list):
            assert var[k] == str(v)
    if ime == "graf":
        assert var["stupci"] == "Peć:180|Stara klima:120|Nova klima:65"
    if ime == "popis":
        assert var["stavke"] == "Filtere|Vanjsku jedinicu|Odvod kondenzata"


def run(script, *args, env=None):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def test_ispisi_nude_var():
    out = run("grafika.py", "predlosci").stdout
    assert "--var broj=350" in out and "'{" not in out
    pom = run("efekti.py", "x", "--help").stdout
    assert "--var" in pom
    dok = (SCRIPTS / "efekti.py").read_text(encoding="utf-8").split('"""')[1]
    assert "--varijable '{" not in dok
    import galerija
    assert galerija.naredba("grafika", "brojac").startswith("dodaj brojac 0:12-0:15 --var broj=350")


@pytest.fixture
def podaci(tmp_path):
    e = dict(os.environ, SHOFE_PODACI=str(tmp_path / "podaci"), PYTHONUTF8="1")
    return e


def _serije(env):
    return json.loads((Path(env["SHOFE_PODACI"]) / "objava_serije.json").read_text(encoding="utf-8"))


def test_objava_potpis_bez_praznog_argumenta(podaci):
    assert run("objava.py", "serija", "SF klima", "--potpis", "SF klima Kutina", env=podaci).returncode == 0
    f = next(Path(podaci["SHOFE_PODACI"]).glob("*.json"))
    assert "SF klima Kutina" in f.read_text(encoding="utf-8")
    # --potpis "" u PowerShellu 5.1 stigne kao samo --potpis: i to makne potpis (prije: argparse greška)
    r = run("objava.py", "serija", "SF klima", "--potpis", env=podaci)
    assert r.returncode == 0, r.stderr
    assert "SF klima Kutina" not in f.read_text(encoding="utf-8")
    run("objava.py", "serija", "SF klima", "--potpis", "Opet", env=podaci)
    r = run("objava.py", "serija", "SF klima", "--bez-potpisa", env=podaci)
    assert r.returncode == 0 and "Opet" not in f.read_text(encoding="utf-8")
    r = run("objava.py", "serija", "SF klima", "--potpis", "x", "--bez-potpisa", env=podaci)
    assert r.returncode != 0 and "--bez-potpisa" in r.stderr


def test_objava_bez_serije(podaci, projekt):
    proj = projekt
    run("objava.py", "serija", "SF klima", "--potpis", "SF", env=podaci)
    run("objava.py", proj, "--serija", "SF klima", env=podaci)
    d = json.loads((proj / "objava.json").read_text(encoding="utf-8"))
    assert d["serija"] == "SF klima"
    for argv in (["--bez-serije"], ["--serija"]):          # --serija "" u PowerShellu 5.1 = samo --serija
        run("objava.py", proj, "--serija", "SF klima", env=podaci)
        run("objava.py", proj, *argv, env=podaci)
        assert json.loads((proj / "objava.json").read_text(encoding="utf-8"))["serija"] is None, argv


def test_upute_za_objavu_bez_praznog_argumenta():
    t = (SCRIPTS.parent / "upute" / "objava.md").read_text(encoding="utf-8")
    assert '--potpis ""' not in t and '--serija ""' not in t and "--bez-potpisa" in t and "--bez-serije" in t


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 postoji samo na Windowsu")
def test_powershell_51_uzivo(tmp_path):
    import powershell_proba as pp
    ps51 = shutil.which("powershell.exe") or shutil.which("powershell")
    odjek = tmp_path / "odjek.py"
    odjek.write_text(pp.ODJEK, encoding="utf-8")
    izlaz = tmp_path / "argv.json"

    def u(exe, args):
        return pp._ps(exe, sys.executable, odjek, args, izlaz)

    stari = """--varijable '{"broj": "350", "jedinica": "eura", "opis": "uštede godišnje"}'"""
    _, (v, n) = _var(u(ps51, stari))
    assert v == {"broj": "350", "jedinica": "eura", "opis": "uštede godišnje"} and n
    for ime, m in grafika.predlosci().items():
        t = ljuska.var_argumenti(m.get("primjer") or {})
        assert u(ps51, t) == shlex.split(t), ime
    assert u(ps51, "--bez-potpisa") == ["--bez-potpisa"]
    pwsh = shutil.which("pwsh")
    if pwsh:
        _, (v7, n7) = _var(u(pwsh, stari))
        assert v7 == {"broj": "350", "jedinica": "eura", "opis": "uštede godišnje"} and n7 is None
