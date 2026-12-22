"""M27.1c: ljuska u doctoru i ishod (što skripta razumije) u mjerenju PowerShella."""
import importlib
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
sys.path.insert(0, str(R))
sys.path.insert(0, str(SCRIPTS))

import ljuska  # noqa: E402
import powershell_proba as pp  # noqa: E402


# --- ljuska u doctoru ----------------------------------------------------------------------------------------------

def _v(_exe):
    return "5.1.26100.2161"


def test_powershell_51_iz_claudea_kroz_cmd():
    # Claude Code: claude.exe → cmd.exe (pokretač) → powershell.exe → py.exe → python.exe (ovaj proces)
    preci = [r"C:\Users\Marko\AppData\Local\Programs\Python\Python312\python.exe", r"C:\Windows\py.exe",
             r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", r"C:\Windows\System32\cmd.exe",
             r"C:\Users\Marko\.local\bin\claude.exe"]
    p = ljuska.prepoznaj(preci, {"CLAUDECODE": "1"}, True, verzija=_v)
    assert (p["ljuska"], p["verzija"], p["claude"]) == ("Windows PowerShell", "5.1", True)
    ok, poruka = ljuska.opis(p)
    assert ok and poruka.startswith("Claude radi u: Windows PowerShell 5.1")
    assert "jednostrukim navodnicima" in poruka and "$env:" in poruka


def test_powershell_7_i_git_bash():
    p = ljuska.prepoznaj([r"C:\Program Files\PowerShell\7\pwsh.exe", "claude.exe"], {}, True,
                         verzija=lambda e: "7.5.1")
    assert (p["ljuska"], p["verzija"], p["claude"]) == ("PowerShell", "7.5", True)
    p = ljuska.prepoznaj([r"C:\Program Files\Git\usr\bin\bash.exe", "claude.exe"], {"MSYSTEM": "MINGW64"}, True)
    assert p["ljuska"] == "Git Bash" and ljuska.opis(p) == (True, "Claude radi u: Git Bash")
    # isti bash na Linuxu / Macu nije Git Bash
    assert ljuska.prepoznaj(["/usr/bin/bash", "/opt/claude"], {}, False)["ljuska"] == "bash"
    assert ljuska.prepoznaj(["-zsh"], {}, False)["ljuska"] == "zsh"


def test_bez_claudea_i_nepoznato():
    # dvoklik na INSTALIRAJ.bat: cmd, bez CLAUDECODE
    p = ljuska.prepoznaj([r"C:\Windows\System32\cmd.exe", r"C:\Windows\explorer.exe"], {}, True)
    ok, poruka = ljuska.opis(p)
    assert p["ljuska"] == "cmd" and not p["claude"] and ok and "nije pokrenuo Claude" in poruka
    ok, poruka = ljuska.opis(ljuska.prepoznaj([], {}, True))
    assert ok is None and "ne vidim" in poruka
    ok, poruka = ljuska.opis(ljuska.prepoznaj(["node.exe", "Code.exe"], {"CLAUDECODE": "1"}, True))
    assert ok is None and "node" in poruka


def test_verzija_bez_powershella_ne_rusi():
    p = ljuska.prepoznaj([r"C:\x\powershell.exe"], {}, True, verzija=lambda e: None)
    assert p["verzija"] == "5.1"     # Windows PowerShell je na Windowsu 10 / 11 uvijek 5.1
    assert ljuska.verzija_powershella(str(R / "nema_ove_ljuske.exe")) is None


def test_preci_ovog_procesa():
    preci = ljuska.preci()
    assert isinstance(preci, list) and all(isinstance(x, str) for x in preci)
    if sys.platform.startswith("linux"):
        assert preci, "na Linuxu /proc uvijek daje roditelja"
        assert "python" in ljuska._ime(preci[0]) or ljuska._ime(preci[0]) in ljuska.LJUSKE or preci[0]


def test_doctor_ispise_redak_ljuske():
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, env=dict(os.environ, CLAUDECODE="1"))
    redovi = [x for x in r.stdout.splitlines() if " ljuska: " in x]
    assert len(redovi) == 1, r.stdout[-2000:]
    assert redovi[0].startswith(("[OK] ljuska: Claude radi u: ", "[--] ljuska: ne vidim"))


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell 5.1 i Git Bash postoje samo na Windowsu")
def test_ljuska_uzivo_na_windowsu():
    kod = (f"import sys, os, json; sys.path.insert(0, r'{SCRIPTS}'); import ljuska; "
           "print(json.dumps(ljuska.prepoznaj(ljuska.preci(), os.environ, True)))")

    def u(cmd):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=dict(os.environ, CLAUDECODE="1"))
        return json.loads(r.stdout.strip().splitlines()[-1])

    py = sys.executable
    ps51 = shutil.which("powershell.exe") or shutil.which("powershell")
    p = u([ps51, "-NoProfile", "-NonInteractive", "-Command", f"& '{py}' -c \"{kod}\""])
    assert (p["ljuska"], p["verzija"]) == ("Windows PowerShell", "5.1"), p
    pwsh = shutil.which("pwsh")
    if pwsh:
        p = u([pwsh, "-NoProfile", "-NonInteractive", "-Command", f"& '{py}' -c \"{kod}\""])
        assert p["ljuska"] == "PowerShell" and p["verzija"].startswith("7."), p
    bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
    if bash.exists():
        p = u([str(bash), "-lc", f"'{Path(py).as_posix()}' -c \"{kod}\""])
        assert p["ljuska"] == "Git Bash", p


# --- ishod: što skripta razumije ---------------------------------------------------------------------------------

def _ishod(skripta, argv, tmp_path):
    return pp.ishod_bash(skripta, argv, tmp_path / "ishod.json")


def test_omotac_stane_prije_rada(tmp_path):
    projekt = tmp_path / "projekt"
    i = _ishod("uredi.py", [str(projekt), "makni", "--od", "Prvo, koliko košta", "--do", "tristo eura."], tmp_path)
    assert i["ishod"]["ns"]["od"] == "Prvo, koliko košta" and i["ishod"]["ns"]["do"] == "tristo eura."
    assert not projekt.exists() and list(tmp_path.iterdir()) == [tmp_path / "ishod.json"]


def test_prazan_potpis_iz_51_isti_ishod(tmp_path):
    # bash: --potpis "" ; PowerShell 5.1 prazan argument izgubi → samo --potpis (const="")
    bash = _ishod("objava.py", shlex.split('serija "SF klima" --potpis ""'), tmp_path)
    ps51 = _ishod("objava.py", ["serija", "SF klima", "--potpis"], tmp_path)
    assert bash["argv"] != ps51["argv"]
    assert pp.vrsta_razlike(bash, ps51) == "isto"


def test_stari_json_grafike_iz_51_isti_ishod(tmp_path):
    t = """projekt dodaj brojac 0:12-0:15 --varijable '{"broj": "350", "opis": "uštede godišnje"}'"""
    bash = _ishod("efekti.py", shlex.split(t), tmp_path)
    ps51 = _ishod("efekti.py", ["projekt", "dodaj", "brojac", "0:12-0:15", "--varijable",
                                "{broj: 350, opis: uštede", "godišnje}"], tmp_path)   # oblik iz mjerenja M26.4
    assert bash["ishod"]["ns"]["varijable"] == {"broj": "350", "opis": "uštede godišnje"}
    assert pp.vrsta_razlike(bash, ps51) == "isto"
    # --var ima isti ishod kao JSON
    var = _ishod("efekti.py", shlex.split('projekt dodaj brojac 0:12-0:15 --var broj=350 --var "opis=uštede '
                                          'godišnje"'), tmp_path)
    assert pp.isti_ishod(bash, var)


def test_raspolovljen_tekst_je_greska_sa_savjetom(tmp_path):
    bash = _ishod("uredi.py", shlex.split('p makni --od "kaže „eee” pa" --do "kraj."'), tmp_path)
    ps = _ishod("uredi.py", ["p", "makni", "--od", "kaže ", "eee pa", "--do", "kraj."], tmp_path)
    assert pp.vrsta_razlike(bash, ps) == "greška sa savjetom"
    # isti argv kao bash, a druga skripta: tiho drukčije bi se vidjelo
    drugo = _ishod("uredi.py", ["p", "makni", "--od", "kaže", "--do", "kraj."], tmp_path)
    assert pp.vrsta_razlike(bash, drugo) == "tiho drukčije"


def test_nepostojeca_opcija_greska_u_obje(tmp_path):
    # nađeno u CI-ju (PR #337): titlovi.py nema --hook; 5.1 raspolovi “…” pa je poruka drukčija, ali nije tiho
    bash = _ishod("titlovi.py", shlex.split('p --hook "“Klima u 2 koraka”"'), tmp_path)
    ps51 = _ishod("titlovi.py", ["p", "--hook", "Klima", "u", "2", "koraka"], tmp_path)   # iz powershell.yml
    assert "greska" in bash["ishod"] and "greska" in ps51["ishod"]
    assert pp.vrsta_razlike(bash, ps51) == "greška i u bashu"
    d = _d([("s1", True, ps51)])
    d["naredbe"][0]["posix_ishod"] = bash
    assert pp.prekrsaji(d) == []
    d["naredbe"][0].pop("stari")
    assert pp.prekrsaji(d) == [("ps51", "s1", "greška i u bashu")]    # u uputama ni to ne smije


def test_sve_naredbe_iz_uputa_dobiju_ishod_u_bashu(tmp_path):
    """Omotač radi za svaku naredbu iz uputa (i bez paketa na Windowsu u CI-ju: prazni moduli)."""
    izlaz = tmp_path / "ishod.json"
    sve = pp.naredbe() + pp.dodatno()
    pali, ns = [], 0
    for n in sve:
        i = pp.ishod_bash(n["skripta"], n["posix"], izlaz)
        if "pao" in i["ishod"]:
            pali.append((n["naredba"], i["ishod"]["pao"]))
        ns += "ns" in i["ishod"]
    assert not pali, pali[:3]
    assert ns >= 0.8 * len(sve), (ns, len(sve))


def test_zamjena_paketa_koji_fali():
    import powershell_ishod as pi
    pi.ZAMJENJIVI.add("shofe_nema_paketa")
    z = pi._Zamjena()
    sys.meta_path.append(z)
    try:
        m = importlib.import_module("shofe_nema_paketa.pod")
        assert not m.nesto().jos(1)       # sve je prazno i ne ruši se

        class K(m.Klasa):                 # nasljeđivanje iz zamijenjenog paketa
            pass
        assert K
    finally:
        sys.meta_path.remove(z)
        pi.ZAMJENJIVI.discard("shofe_nema_paketa")
        for k in [k for k in sys.modules if k.startswith("shofe_nema_paketa")]:
            del sys.modules[k]


def _d(vrste):
    """Lažno mjerenje: [(naredba, stari, ishod_ps)] s istim bash ishodom."""
    b = {"argv": ["a"], "ishod": {"ns": {"x": 1}, "visak": []}}
    out = {"ljuske": {"ps51": {"verzija": "5.1"}}, "naredbe": []}
    for naredba, stari, ps in vrste:
        red = {"naredba": naredba, "posix": ["a"], "ps51": ["a"], "posix_ishod": b, "ps51_ishod": ps,
               "datoteka": "SKILL.md"}
        if stari:
            red.update(dodatno=True, stari=True)
        out["naredbe"].append(red)
    return out


def test_prekrsaji_i_sazetak():
    isto = {"argv": ["a"], "ishod": {"ns": {"x": 1}, "visak": []}}
    savjet = {"argv": ["b"], "ishod": {"greska": "tekst u naredbi je raspolovljen (…). … u jednostrukim navodnicima"}}
    krivo = {"argv": ["c"], "ishod": {"ns": {"x": 2}, "visak": []}}
    assert pp.prekrsaji(_d([("u1", False, isto), ("s1", True, savjet)])) == []
    assert pp.prekrsaji(_d([("u1", False, savjet)])) == [("ps51", "u1", "greška sa savjetom")]
    assert pp.prekrsaji(_d([("s1", True, krivo)])) == [("ps51", "s1", "tiho drukčije")]
    t = pp.sazetak(_d([("u1", False, isto), ("s1", True, krivo)]))
    assert "ps51 upute: isto 1, greška sa savjetom 0, greška i u bashu 0, tiho drukčije 0 / 1" in t
    assert "!! ps51: tiho drukčije: s1" in t
    # staro mjerenje (prije M27.1c, bez ishoda) i dalje ima sažetak
    staro = _d([("u1", False, isto)])
    for n in staro["naredbe"]:
        del n["posix_ishod"], n["ps51_ishod"]
    assert "Ishod" not in pp.sazetak(staro) and pp.prekrsaji(staro) == []


def test_stari_oblici_postoje_u_dodatnom():
    dod = {n["naredba"]: n for n in pp.dodatno()}
    assert pp.STARI <= set(dod), pp.STARI - set(dod)
    assert all(dod[t].get("stari") for t in pp.STARI)


def test_workflow_strogo_i_putovi():
    import yaml
    y = yaml.safe_load((R.parent / ".github" / "workflows" / "powershell.yml").read_text(encoding="utf-8"))
    on = y.get("on") or y.get(True)
    putovi = on["pull_request"]["paths"]
    for p in ("tests/powershell_ishod.py", "shofe-montaza/scripts/ljuska.py"):
        assert p in putovi
    koraci = y["jobs"]["windows"]["steps"]
    run = next(k["run"] for k in koraci if k.get("name") == "Mjerenje")
    assert "--strogo" in run and "exit $kod" in run


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell 5.1 postoji samo na Windowsu")
def test_ishod_uzivo_u_powershellu(tmp_path):
    izlaz = tmp_path / "ishod.json"
    ljuske = [x for x in (shutil.which("powershell.exe") or shutil.which("powershell"), shutil.which("pwsh")) if x]
    for exe in ljuske:
        for n in pp.dodatno():
            bash = pp.ishod_bash(n["skripta"], n["posix"], izlaz)
            ps = pp._ps_ishod(exe, sys.executable, n["skripta"], n["argumenti"], izlaz)
            vrsta = pp.vrsta_razlike(bash, ps)
            if n.get("stari"):
                assert vrsta != "tiho drukčije", (exe, n["naredba"], ps)   # greška (i bez savjeta) nije tiha
            else:
                assert vrsta == "isto", (exe, n["naredba"], bash, ps)
