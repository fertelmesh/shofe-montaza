"""M7.1b: doctor.py --brzina — uzorak govora, mjerenje koraka karte, procjena za 60 min i preporuka modela.

Pravi whisper ovdje ne radi (HuggingFace), pa transkripciju glumi lažni faster_whisper koji „radi" 1 s;
ostali koraci (govornici, analiza, nastupi) su pravi kad su modeli tu.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import brzina as B  # noqa: E402

LAZNI = '''
import time
from types import SimpleNamespace as NS

def _segs(audio):
    dur = len(audio) / 16000
    t = 0.0
    while t + 2 < dur:
        time.sleep(0.1)
        w = [NS(word=" riječ", start=t + 0.2, end=t + 1.6, probability=0.9),
             NS(word=" druga", start=t + 1.7, end=t + 3.2, probability=0.8)]
        yield NS(start=t, end=min(dur, t + 4), text="riječ druga", words=w)
        t += 4

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        time.sleep(0.3)
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        return _segs(audio), NS(language="hr", duration=len(audio) / 16000)

class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, **kw):
        return _segs(audio), NS(language="hr", duration=len(audio) / 16000)
'''


def ispis_u(lst):
    def ispis(*a, end="\n", flush=False):
        lst.append(" ".join(str(x) for x in a) + ("" if end == "" else "\n"))
    return ispis


def _m(sek, start=1.0, **kw):
    return dict({"sekundi": sek, "start": start, "ok": True}, **kw)


def _trans(wall, t, **kw):
    return dict({"sekundi": wall, "start": 1.0, "ok": True, "transkripcija": t, "uredaj": "cpu", "niti": 6,
                 "govor": 90.0}, **kw)


# ---------------------------------------------------------------- prozor

def test_prozor_s_najvise_govora():
    words = [{"s": 205 + i * 0.5, "e": 205.4 + i * 0.5} for i in range(200)]   # 205–305 s gusto
    words += [{"s": 40 + i * 5, "e": 41 + i * 5} for i in range(10)]           # malo na početku
    assert 180 <= B.prozor(words, 900, 120) <= 205
    # bez riječi: četvrtina snimke, ali ne prije 30 s; kratka snimka od nule
    assert B.prozor([], 900, 120) == 225
    assert B.prozor([], 100, 120) == 0
    assert B.prozor([], 140, 120) == 20      # četvrtina (35 s) ne stane: do kraja
    assert B.prozor([], 200, 120) == 50
    # kraj snimke: prozor ne izlazi van
    words = [{"s": 590 + i * 0.1, "e": 590.1 + i * 0.1} for i in range(90)]
    assert B.prozor(words, 600, 120) <= 480


# ---------------------------------------------------------------- procjena i preporuka

MJERENJA = {
    "serijski": _trans(70.0, 60.0),            # učitavanje 10 s
    "skupno": _trans(48.0, 40.0, skupina=8),   # učitavanje 8 s (model već skinut)
    "govornici": _m(12.0, 2.0),
    "analiza": _m(6.0, 1.0),
    "nastupi": _m(3.0, 1.0),
}


def test_procjena_za_sat():
    pr = B.procjena(MJERENJA, 120.0)
    t = pr["transkripcija"]
    assert t["nacin"] == "skupno" and t["ucitavanje"] == 8.0 and t["skupno_ubrzanje"] == 1.5
    assert t["sat"] == 40 * 30 + 8                       # 1208 s
    assert pr["koraci"]["serijski"]["sat"] == 60 * 30 + 8
    assert pr["koraci"]["skupno"]["brzina"] == 3.0
    assert pr["koraci"]["govornici"]["sat"] == 10 * 30 + 2   # pokretanje Pythona se ne množi
    assert pr["koraci"]["analiza"]["sat"] == 5 * 30 + 1
    assert pr["koraci"]["nastupi"]["sat"] == 2 * 30 + 1
    assert pr["ostalo"] == 302 + 151 + 61
    assert pr["karta"] == 1208 + 514
    assert pr["udio_govora"] == 0.75


def test_procjena_bez_transkripcije_i_s_greskom():
    mj = dict(MJERENJA, serijski={"ok": False, "sekundi": 3, "start": 1, "greska": "x"},
              skupno={"ok": False, "sekundi": 3, "start": 1}, nastupi={"ok": False, "sekundi": 1, "start": 1})
    pr = B.procjena(mj, 120.0)
    assert pr["karta"] is None and "nastupi" not in pr["koraci"]
    oznaka, redci = B.preporuka(pr)
    assert oznaka == "?" and "nije uspjela" in redci[0]
    # samo jedan način uspio
    mj = dict(MJERENJA, serijski={"ok": False, "sekundi": 3, "start": 1})
    pr = B.procjena(mj, 120.0)
    assert pr["transkripcija"]["nacin"] == "skupno" and "skupno_ubrzanje" not in pr["transkripcija"]


def _pr(trans_sat, ostalo=300.0, ucitavanje=10.0, nacin="skupno", ubrzanje=1.6):
    return {"karta": trans_sat + ostalo, "ostalo": ostalo,
            "transkripcija": {"nacin": nacin, "sat": trans_sat, "ucitavanje": ucitavanje, "skupno_ubrzanje": ubrzanje}}


def test_preporuka():
    # cilj dostignut
    oznaka, redci = B.preporuka(_pr(800))
    assert oznaka == "turbo" and "dostignut" in redci[0]
    oznaka, redci = B.preporuka(_pr(800), uredaj="cuda")
    assert oznaka == "gpu" and "NVIDIA" in redci[0]
    # malo iznad cilja (≤ 1,5×): ostani na turbu, pusti u pozadini
    oznaka, redci = B.preporuka(_pr(1300))
    assert oznaka == "turbo" and "ostani" in redci[0]
    assert any("medium" in r and "nije brži" in r for r in redci)
    assert any("small" in r and "nije izmjereno" in r for r in redci)
    # puno iznad cilja, small stiže: (2000 − 10) / 2 + 10 + 300 = 1305 > 1200 → ne; 1700 → 855 + 10 + 300 ✓
    oznaka, redci = B.preporuka(_pr(1700, ostalo=200))     # karta 1900 > 1800
    assert oznaka == "small" and "--model small" in redci[0]
    assert any("doctor.py --brzina --model small" in r for r in redci)
    # ni small ne stiže
    oznaka, redci = B.preporuka(_pr(4000))
    assert oznaka == "pozadina" and "nije dostižan" in redci[0]
    # izmjeren small, cilj promašen: nema preporuke za small
    oznaka, redci = B.preporuka(_pr(2000), model="small")
    assert oznaka == "pozadina" and not any("doctor.py --brzina --model small" in r for r in redci)
    # serijski brži od skupnog → savjet
    _o, redci = B.preporuka(_pr(800, nacin="serijski", ubrzanje=0.7))
    assert any("--nacin serijski" in r for r in redci)


def test_fmt():
    assert B.fmt_min(45) == "45 s"
    assert B.fmt_min(190) == "3 min 10 s"
    assert B.fmt_min(1650) == "28 min"
    assert B.fmt_min(3900) == "1 h 05 min"
    assert B.fmt_x(3.04) == "3,0×" and B.fmt_x(None) == "–"


# ---------------------------------------------------------------- izvor i uzorak

def _video(path, sekundi, zvuk=True, slika=True, velicina="320x180"):
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
    if slika:
        cmd += ["-f", "lavfi", "-i", f"testsrc=s={velicina}:r=10:d={sekundi}"]
    if zvuk:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=220:sample_rate=48000:duration={sekundi}"]
    if slika:
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if zvuk:
        cmd += ["-c:a", "aac"]
    subprocess.run(cmd + [str(path)], check=True)
    return path


def test_napravi_uzorak_tri_vrste(tmp_path):
    # sirova snimka 1440p → smanjena na ≤ 1920 px, ~40 s od 10. sekunde
    src = _video(tmp_path / "kamera čž.mp4", 52, velicina="2560x1440")
    d = B.napravi_uzorak(src, 10.0, 40.0, tmp_path / "a", iz_projekta=False)
    assert 39 <= d <= 41
    out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json",
                                     str(tmp_path / "a" / "source.mp4")], capture_output=True, text=True).stdout)
    v = next(s for s in out["streams"] if s["codec_type"] == "video")
    assert v["width"] == 1920 and v["height"] == 1080
    # projekt: samo izrezano (kopija)
    d = B.napravi_uzorak(src, 0.0, 40.0, tmp_path / "b", iz_projekta=True)
    assert 38 <= d <= 42
    # samo zvuk (diktafon) → crna slika
    zv = tmp_path / "diktafon.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=50", "-c:a", "aac", str(zv)], check=True)
    d = B.napravi_uzorak(zv, 5.0, 40.0, tmp_path / "c", iz_projekta=False)
    assert 39 <= d <= 41
    assert B.trajanje_datoteke(tmp_path / "c" / "source.mp4")[1:] == (True, True)
    # bez zvuka / prekratko
    with pytest.raises(B.Greska, match="nema zvuka"):
        B.napravi_uzorak(_video(tmp_path / "nijemo.mp4", 40, zvuk=False), 0, 40, tmp_path / "d", False)
    with pytest.raises(B.Greska, match="prekratak"):
        B.napravi_uzorak(_video(tmp_path / "kratko.mp4", 10), 0, 40, tmp_path / "e", False)


def test_nadi_izvor(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path / "podaci"))
    import stranica
    with pytest.raises(B.Greska, match="nisam našao"):
        B.nadi_izvor()
    reel, ep = tmp_path / "reel", tmp_path / "epizoda"
    for p, sek in ((reel, 100), (ep, 100)):
        p.mkdir()
        (p / "project.json").write_text("{}", encoding="utf-8")
        _video(p / "source.mp4", sek)
    words = [{"w": "a", "s": 1.0, "e": 1.5}, {"w": "b", "s": 95.0, "e": 95.5}]
    for p in (reel, ep):
        (p / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    (ep / "govornici.json").write_text("{}", encoding="utf-8")
    stranica.zapamti([reel, ep], "projekti")
    src, proj, w = B.nadi_izvor()
    assert proj == ep and src == ep / "source.mp4" and len(w) == 2      # epizoda s govornicima ima prednost
    # izričito zadano: mapa projekta, datoteka, pogreške
    assert B.nadi_izvor(str(reel))[1] == reel
    assert B.nadi_izvor(str(reel / "source.mp4"))[1] is None
    with pytest.raises(B.Greska, match="source.mp4"):
        B.nadi_izvor(str(tmp_path / "podaci"))
    with pytest.raises(B.Greska, match="nema datoteke"):
        B.nadi_izvor(str(tmp_path / "nema.mp4"))


# ---------------------------------------------------------------- cijeli tijek

def test_main_s_laznim_koracima(tmp_path, monkeypatch):
    """Lažni koraci: transkripcija upiše obrada (serijski 45 s, skupno 30 s na uzorku), ostali vrate vrijeme."""
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path / "podaci"))
    monkeypatch.setattr(B, "pripremi_modele", lambda ispis=print: None)
    proj = tmp_path / "ep"
    proj.mkdir()
    _video(proj / "source.mp4", 75)
    pozivi = []
    uzorci = []

    def lazni(skripta, args):
        pozivi.append((skripta, [str(a) for a in args]))
        if args == ["--help"]:
            return 0, 0.5, ""
        uz = Path(args[0])
        uzorci.append(uz)
        assert (uz / "source.mp4").is_file()
        if skripta == "transcribe.py":
            nacin = args[args.index("--nacin") + 1]
            t = 45.0 if nacin == "serijski" else 30.0
            (uz / "transcript.json").write_text(json.dumps({"words": [{"w": "x", "s": 0, "e": 50}], "obrada": {
                "nacin": nacin, "sekundi": t, "uredaj": "cpu", "niti": 6, "skupina": 4}}), encoding="utf-8")
            return 0, t + 6.0, ""
        if skripta == "nastupi.py":
            return 1, 2.0, "Traceback...\nRuntimeError: nema modela"
        return 0, {"govornici.py": 8.5, "analyze.py": 4.5}[skripta], ""

    out = []
    rez = B.main(str(proj), duljina=60, ispis=ispis_u(out), pokreni=lazni, biblioteke=None)
    tekst = "".join(out)
    assert [s for s, a in pozivi if a != ["--help"]] == ["transcribe.py", "transcribe.py", "govornici.py",
                                                       "analyze.py", "nastupi.py"]
    assert ["--model", "large-v3-turbo", "--nacin", "serijski"] == pozivi[1][1][1:]
    # govornici na uzorku s pomakom prozora kao na dugoj epizodi (M7.4a), inače procjena za sat preoštra
    assert [a for s, a in pozivi if s == "govornici.py" and a != ["--help"]][0][1:] == ["--korak", "2.5"]
    # i analiza čita sliku bez B-sličica kao na dugoj snimci (M7.4b)
    assert [a for s, a in pozivi if s == "analyze.py" and a != ["--help"]][0][1:] == ["--brzo"]
    assert not uzorci[0].exists()                         # uzorak obrisan
    pr = rez["procjena"]
    k = 3600 / pr["trajanje_uzorka"]
    assert pr["transkripcija"]["nacin"] == "skupno" and pr["transkripcija"]["ucitavanje"] == 6.0
    assert abs(pr["transkripcija"]["sat"] - (30 * k + 6)) < 1
    assert abs(pr["koraci"]["govornici"]["sat"] - (8 * k + 0.5)) < 1
    assert "nastupi" not in pr["koraci"]
    assert rez["preporuka"] == "pozadina"     # 30 s na ~1 min uzorka = ~30 min samo za transkripciju
    assert "nastupi (pjesme)" in tekst and "greška" in tekst and "RuntimeError: nema modela" in tekst
    assert "karta za epizodu od 60 min" in tekst and ", 6 niti" in tekst
    assert "medium" in tekst
    s = json.loads((tmp_path / "podaci" / "brzina.json").read_text(encoding="utf-8"))
    assert s["zadnje"]["preporuka"] == "pozadina" and len(s["povijest"]) == 1
    B.main(str(proj), duljina=60, ispis=ispis_u([]), pokreni=lazni, biblioteke=None)
    s = json.loads((tmp_path / "podaci" / "brzina.json").read_text(encoding="utf-8"))
    assert len(s["povijest"]) == 2


def _lazni_s_bibliotekom(pozivi, sekundi):
    """Lažni koraci: transkripcija traje `sekundi[(način, biblioteka)]`."""
    def lazni(skripta, args, najdulje=None):
        args = [str(a) for a in args]
        pozivi.append((skripta, args))
        if args == ["--help"]:
            return 0, 0.5, ""
        uz = Path(args[0])
        if skripta == "transcribe.py":
            nacin = args[args.index("--nacin") + 1]
            bib = args[args.index("--biblioteka") + 1] if "--biblioteka" in args else None
            t = sekundi[(nacin, bib)]
            if najdulje is not None and t + 6.0 > najdulje:
                return B.PREKINUTO, najdulje, ""
            (uz / "transcript.json").write_text(json.dumps({"words": [{"w": "x", "s": 0, "e": 50}], "obrada": {
                "nacin": nacin, "sekundi": t, "uredaj": "cpu", "niti": 4, "skupina": 4, "biblioteka": bib}}),
                encoding="utf-8")
            return 0, t + 6.0, ""
        return 0, 3.0, ""
    return lazni


@pytest.mark.parametrize("druga_s, pamti", [(20.0, True), (29.0, False), (200.0, False)])
def test_main_usporedi_biblioteke(tmp_path, monkeypatch, druga_s, pamti):
    """M7.4c: na Intel/AMD procesoru serijski i skupno idu izričito sa zadanom bibliotekom, pa još skupno s
    drugom. Druga ≥ 10 % brža → zapamti se za ovaj procesor (transkripcija.json) i ulazi u procjenu;
    inače se stari izbor obriše i procjena ostaje na zadanoj."""
    import procesor
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path / "podaci"))
    monkeypatch.setattr(B, "pripremi_modele", lambda ispis=print: None)
    monkeypatch.setattr(procesor, "podaci", lambda: {"naziv": "AMD EPYC 7763 64-Core Processor",
                                                     "proizvodjac": "AMD", "logickih": 4})
    # stari izbor (npr. s prošlog mjerenja) ne smije utjecati na mjerenje zadane biblioteke
    procesor.zapamti("AMD EPYC 7763 64-Core Processor", "mkl", 1.5)
    proj = tmp_path / "ep"
    proj.mkdir()
    _video(proj / "source.mp4", 75)
    pozivi = []
    lazni = _lazni_s_bibliotekom(pozivi, {("serijski", "onednn"): 45.0, ("skupno", "onednn"): 30.0,
                                          ("skupno", "mkl"): druga_s})
    out = []
    rez = B.main(str(proj), duljina=60, ispis=ispis_u(out), pokreni=lazni)
    tekst = "".join(out)
    trans = [a for s, a in pozivi if s == "transcribe.py" and a != ["--help"]]
    assert [a[a.index("--nacin") + 1:] for a in trans] == [["serijski", "--biblioteka", "onednn"],
                                                           ["skupno", "--biblioteka", "onednn"],
                                                           ["skupno", "--biblioteka", "mkl"]]
    assert "skupno, MKL" in tekst and "AMD EPYC 7763" in tekst
    pr = rez["procjena"]
    if druga_s > 2 * 36:   # 6× sporiji (kao MKL na AMD EPYC u CI-ju): zaustavljen nakon 2× vremena skupnog
        assert rez["mjerenja"]["druga"]["prekinuto"] and not rez["mjerenja"]["druga"]["ok"]
        assert rez["mjerenja"]["druga"]["sekundi"] == 72.0
        assert "druga" not in pr["koraci"] and "više od 2× sporije" in tekst
        assert "zadana oneDNN je dobra (MKL je više od 2× sporiji" in tekst
        assert procesor.zapamceno("AMD EPYC 7763 64-Core Processor") is None
        assert pr["transkripcija"]["nacin"] == "skupno"
        return
    assert pr["transkripcija"]["druga_ubrzanje"] == round(30.0 / druga_s, 2)
    s = procesor.zapamceno("AMD EPYC 7763 64-Core Processor")
    k = 3600 / pr["trajanje_uzorka"]
    if pamti:
        assert s == "mkl" and rez["biblioteka"] == "mkl"
        assert pr["transkripcija"]["nacin"] == "druga" and abs(pr["transkripcija"]["sat"] - (20 * k + 6)) < 1
        assert "MKL transkribira 1.50× brže od oneDNN" in tekst
    else:
        assert s is None and rez["biblioteka"] == "onednn"
        assert pr["transkripcija"]["nacin"] == "skupno"
        assert "zadana oneDNN je dobra" in tekst
    # drugi procesor ne vidi tuđi izbor
    assert procesor.zapamceno("Intel(R) Xeon(R) Platinum 8370C") is None


def test_brzina_bez_usporedbe_na_armu(tmp_path, monkeypatch):
    """Na ARM-u (Mac) nema MKL-a: bez usporedbe biblioteka i bez --biblioteka u pozivima."""
    import procesor
    monkeypatch.setattr(procesor, "podaci", lambda: {"naziv": "Apple M2", "proizvodjac": "ARM"})
    assert B.biblioteke_za(procesor.podaci()) is None
    assert B.biblioteke_za({"naziv": "Intel", "proizvodjac": "Intel"}) == ("mkl", "onednn")
    monkeypatch.setenv("CT2_USE_MKL", "0")
    assert B.biblioteke_za({"naziv": "Intel", "proizvodjac": "Intel"}) == ("onednn", "mkl")


@pytest.fixture()
def lazni_whisper(tmp_path):
    d = tmp_path / "lazni"
    (d / "faster_whisper").mkdir(parents=True)
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI, encoding="utf-8")
    return d


def test_doctor_brzina_pravi_koraci(tmp_path, lazni_whisper):
    """doctor.py --brzina kao kod Marka: pravi transcribe.py (s lažnim modelom), analyze.py, nastupi.py,
    govornici.py; ispis tablice, procjene i preporuke; ništa ne ostaje u projektu."""
    proj = tmp_path / "Sunčani4M ep"
    proj.mkdir()
    (proj / "project.json").write_text("{}", encoding="utf-8")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=s=640x360:r=25:d=45", "-i", str(FIX / "razgovor.m4a"), "-map", "0:v", "-map", "1:a",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(proj / "source.mp4")], check=True)
    prije = sorted(p.name for p in proj.iterdir())
    env = dict(os.environ, PYTHONUTF8="1",
               PYTHONPATH=os.pathsep.join([str(lazni_whisper), os.environ.get("PYTHONPATH", "")]),
               SHOFE_PODACI=str(tmp_path / "podaci"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py"), "--brzina", str(proj), "--uzorak", "40"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    print(r.stdout, r.stderr)
    assert r.returncode == 0, r.stderr
    assert "transkripcija serijski" in r.stdout and "transkripcija skupno" in r.stdout
    assert "analiza (zvuk + slika)" in r.stdout
    assert "karta za epizodu od 60 min" in r.stdout and "cilj ≤ 20 min" in r.stdout
    assert sorted(p.name for p in proj.iterdir()) == prije
    s = json.loads((tmp_path / "podaci" / "brzina.json").read_text(encoding="utf-8"))
    m = s["zadnje"]["mjerenja"]
    assert m["serijski"]["ok"] and m["skupno"]["ok"] and m["analiza"]["ok"], m
    assert m["skupno"]["nacin"] == "skupno" and m["serijski"]["transkripcija"] > 0.5
    assert s["zadnje"]["procjena"]["karta"] > 0


def test_doctor_brzina_bez_izvora(tmp_path):
    env = dict(os.environ, PYTHONUTF8="1", SHOFE_PODACI=str(tmp_path / "podaci"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py"), "--brzina", str(tmp_path / "nema.mp4")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 1 and "[!!] brzina: nema datoteke" in r.stdout
