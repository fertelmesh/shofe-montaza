"""M25.1: tablica prve instalacije na Windowsu (tests/instalacija.py) i instalacija.yml / instalacija_windows.ps1."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import instalacija as ins  # noqa: E402

WF = ROOT / ".github" / "workflows" / "instalacija.yml"
PS1 = ROOT / "tests" / "instalacija_windows.ps1"
REZ = ROOT / "tests" / "fixtures" / "instalacija_m25_1" / "rezultat.json"


def _ok(s=10, **k):
    return {"kod": 0, "s": s, "zadnji": "", **k}


def _radi(scen="3.12", py="3.12.10"):
    return {"scenarij": scen, "python": py, "koraci": {
        "python": _ok(40),
        "instaliraj": _ok(300, pip_greske=[], kopija=True, crveno_nedostaje=False, zeleno_gotovo=True,
                          zadnji="[OK] python: Python 3.12.10\nSve spremno za montažu.\n"
                                 "Gotovo. Zatvori i ponovno otvori Claude desktop, otvori Code …\nPress any key to continue . . ."),
        "doctor": _ok(5, nedostaje=[]),
        "whisper": _ok(30, rijeci=14),
        "parakeet": _ok(60, rijeci=15)}}


def _bez_paketa(scen="3.15", py="3.15.3"):
    r = _radi(scen, py)
    r["koraci"]["instaliraj"] = {
        "kod": 1, "s": 50, "kopija": True, "crveno_nedostaje": True, "zeleno_gotovo": False,
        "pip_greske": ["ERROR: Could not find a version that satisfies the requirement onnxruntime<2,>=1.14 "
                       "(from faster-whisper) (from versions: none)",
                       "ERROR: No matching distribution found for onnxruntime<2,>=1.14",
                       "ModuleNotFoundError: No module named 'numpy'. Did you mean: 'runpy'?"],
        "zadnji": "[!!] whisper: faster-whisper nije instaliran\nNesto nedostaje (vidi [!!] gore). Zatvori i ponovno "
                  "otvori ovaj prozor pa pokreni INSTALIRAJ.bat jos jednom.\nPress any key to continue . . ."}
    r["koraci"]["doctor"] = {"kod": 1, "s": 3, "zadnji": "",
                             "nedostaje": ["[!!] whisper: faster-whisper nije instaliran",
                                           "[!!] govornici: sherpa-onnx nije instaliran (treba za prepoznavanje govornika)"]}
    r["koraci"]["whisper"] = {"kod": 1, "s": 2, "rijeci": 0, "zadnji": "ModuleNotFoundError: faster_whisper"}
    r["koraci"]["parakeet"] = {"kod": 1, "s": 2, "rijeci": 0, "zadnji": ""}
    r["paketi"] = {"numpy": "da", "onnxruntime": "ERROR: No matching distribution found for onnxruntime",
                   "faster-whisper": "ERROR: ResolutionImpossible"}
    return r


def test_ishod_po_koraku():
    assert ins.ishod(_radi()) == "radi"
    assert ins.ishod(_bez_paketa()) == "paketi"
    r = _radi()
    del r["python"]
    r["koraci"]["python"]["kod"] = 1603
    assert ins.ishod(r) == "python"
    r = _radi()
    r["koraci"]["instaliraj"]["kopija"] = False
    assert ins.ishod(r) == "kopija"
    r = _radi()
    r["koraci"]["doctor"] = {"kod": 1, "nedostaje": ["[!!] ffmpeg: ffmpeg/ffprobe nije pronađen"]}
    assert ins.ishod(r) == "doctor"
    r = _radi()
    r["koraci"]["whisper"]["rijeci"] = 2      # prošao, ali čuo premalo: nije radio kako treba
    assert ins.ishod(r) == "whisper"
    r = _radi()
    r["koraci"]["parakeet"]["kod"] = "isteklo"
    assert ins.ishod(r) == "parakeet"


def test_sto_marko_vidi_bez_pause():
    assert "Gotovo" in ins.sto_marko_vidi(_radi())
    assert "jos jednom" in ins.sto_marko_vidi(_bez_paketa())
    r = _radi()
    r["koraci"]["instaliraj"].update(zeleno_gotovo=False, zadnji="neki redak\nPress any key to continue . . .")
    assert ins.sto_marko_vidi(r) == "neki redak"


def test_tablica_redoslijed_i_greska_pipa(tmp_path):
    for i, r in enumerate([_bez_paketa("upravitelj"), _bez_paketa(), _radi("3.11", "3.11.9"), _radi()]):
        (tmp_path / f"r{i}.json").write_text(json.dumps(r), encoding="utf-8-sig")   # pwsh 5 piše BOM
    rez = ins.ucitaj_mapu(tmp_path)
    assert [r["scenarij"] for r in rez] == ["3.11", "3.12", "3.15", "upravitelj"]
    t = ins.tablica(rez)
    retci = t.splitlines()
    assert retci[2].startswith("| 3.11 | 3.11.9 | OK, 300 s | OK |")
    assert "**radi**" in retci[3] and "**Python paketi se ne instaliraju**" in retci[4]
    assert "doctor.py | " in retci[0] and "kod 1 (whisper, govornici)" in retci[4]
    assert "- 3.15: `ERROR: Could not find a version that satisfies the requirement onnxruntime" in t
    assert retci[4].endswith("| onnxruntime, faster-whisper |") and retci[3].endswith("| — |")
    assert "ModuleNotFoundError" not in t   # traceback doctora nije greška pipa


def test_sazetak_paket_uvoz(tmp_path):
    for i, r in enumerate([_radi(), _bez_paketa()]):
        (tmp_path / f"r{i}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "tests" / "instalacija.py"), "sazetak", str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    assert "| 3.15 | 3.15.3 |" in p.stdout
    assert ins.OZNAKA in p.stderr and ins.OZNAKA not in p.stdout   # paket samo u logu, ne u sažetku posla
    log = tmp_path / "log.txt"
    log.write_text("2026-12-20T22:40:01.1Z " + p.stderr.strip() + "\n2026-12-20T22:40:01.2Z kraj\n", encoding="utf-8")
    izlaz = tmp_path / "rez.json"
    ins.main(["uvoz", str(log), "--izlaz", str(izlaz)])
    assert [r["scenarij"] for r in json.loads(izlaz.read_text(encoding="utf-8"))] == ["3.12", "3.15"]


def test_workflow_scenariji_i_instalirana_kopija():
    wf = WF.read_text(encoding="utf-8")
    for s in ins.REDOSLIJED:
        assert f'scenarij: "{s}"' in wf
    assert "runs-on: windows-latest" in wf and "fail-fast: false" in wf
    assert "tests/instalacija.py sazetak" in wf
    # tjedno: novi Python ili onnxruntime promijeni ishod bez commita
    assert "schedule:" in wf and "workflow_dispatch:" in wf
    for p in ("shofe-montaza/install.ps1", "shofe-montaza/requirements.txt", "shofe-montaza/INSTALIRAJ.bat"):
        assert f"- {p}" in wf
    ps = PS1.read_text(encoding="utf-8")
    assert r".claude\skills\shofe-montaza" in ps            # doctor i dimni test iz INSTALIRANE kopije
    assert "INSTALIRAJ.bat" in ps and "RedirectStandardInput" in ps   # dvoklik; `pause` dobije prazan ulaz
    assert "RUNNER_TOOL_CACHE" in ps and r"HKLM:\Software\Python" in ps   # Python runnera sakriven
    assert '"--model", "tiny", "--motor", "whisper"' in ps and '"--motor", "parakeet"' in ps
    assert "PrependPath=1" in ps and "InstallAllUsers=0" in ps and "python-manager-" in ps
    # M25.2: Python koji je install.ps1 zapisao; naredbe kao Claude (`python …`), popravak traži sve scenarije
    assert "python.txt" in ps and '"python" } else { $py }' in ps
    assert "--trazi-sve" in wf and "set -o pipefail" in wf


@pytest.mark.skipif(not REZ.exists(), reason="mjerenje još nije uvezeno")
def test_pravo_mjerenje():
    """Run 50688357162 (windows-latest, Windows Server 2025, 20. 12. 2026.): 3.11–3.14 rade od dvoklika do
    transkripcije; svaki put do Pythona 3.15 (sam, preko 3.12, upravitelj s python.org) ne instalira ni jedan paket."""
    rez = json.loads(REZ.read_text(encoding="utf-8"))
    po = {r["scenarij"]: r for r in rez}
    assert set(po) == set(ins.REDOSLIJED) - {"nema"}          # „nema” (bez Pythona) od M25.2
    for s in ("3.11", "3.12", "3.13", "3.14"):
        r = po[s]
        assert ins.ishod(r) == "radi", s
        assert r["python"].startswith(s + ".")
        assert ins.korak(r, "instaliraj")["zeleno_gotovo"]
        assert ins.korak(r, "whisper")["rijeci"] >= 15 and ins.korak(r, "parakeet")["rijeci"] == 15
        assert not ins.ne_ide(r)
        assert ins.korak(r, "instaliraj")["s"] < 180          # dvoklik → zeleno: 1,5–2 min (bez wingeta)
    for s in ("3.15", "3.15+3.12", "upravitelj"):
        r = po[s]
        assert ins.ishod(r) == "paketi", s
        assert r["python"].startswith("3.15.")                  # install.ps1 uzme `python` = 3.15
        # jedini paket bez kotača za 3.15 je onnxruntime; faster-whisper pada samo zbog njega
        assert ins.ne_ide(r) == ["onnxruntime", "faster-whisper"]
        assert "No matching distribution found for onnxruntime" in r["paketi"]["onnxruntime"]
        assert "(line 4)" in ins.pip_greske(r)[0]              # requirements.txt redak 4 = faster-whisper
        ins_k, doc = ins.korak(r, "instaliraj"), ins.korak(r, "doctor")
        assert ins_k["crveno_nedostaje"] and ins_k["kod"] == 0  # pause u INSTALIRAJ.bat: izlazni kod uvijek 0
        # doctor.py pada tracebackom (osoba.py → numpy) umjesto da kaže što napraviti → M25.2
        assert "Traceback" in doc["zadnji"] and "No module named 'numpy'" in doc["zadnji"]
    # 3.12 je pored 3.15 i `py -3.12` bi ga našao, ali install.ps1 uzme `python`
    assert "-V:3.12" in po["3.15+3.12"]["py_popis"]
    # upravitelj (python.org, pymanager): `python` = najnoviji stabilni, sam instaliran u %LOCALAPPDATA%\Python
    assert "pythoncore-3.15-64" in po["upravitelj"]["python_exe"]
