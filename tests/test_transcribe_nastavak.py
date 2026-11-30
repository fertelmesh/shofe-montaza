"""M7.2: duga transkripcija u dijelovima od ~5 min, spremanje usput i nastavak nakon prekida.

Lažni faster_whisper (bez modela) bilježi pozive i zna „pasti" na N-tom pozivu: tvrdo (os._exit, kao kad
laptop zaspi ili Claude prekine naredbu) ili Ctrl+C. Pravi model na 10 min govora (2 dijela) ide u CI-ju
(mjerenje.yml na PR-u koji dira transcribe.py).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import transcribe  # noqa: E402

LAZNI = '''
import json, os
from types import SimpleNamespace as NS

def _log(**kw):
    p = os.environ["LAZNI_LOG"]
    old = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    old.append(kw)
    json.dump(old, open(p, "w", encoding="utf-8"))
    return sum(1 for x in old if x["sto"] != "model")

def _segs(audio):
    dur = len(audio) / 16000
    t = 0.0
    while t + 2 < dur:
        w = [NS(word=" riječ", start=t + 0.2, end=t + 0.6, probability=0.9),
             NS(word=" druga", start=t + 0.7, end=t + 1.2, probability=0.8)]
        yield NS(start=t, end=min(dur, t + 20), text="riječ druga", words=w)
        t += 20

def _poziv(sto, audio, kw):
    n = _log(sto=sto, sekundi=round(len(audio) / 16000, 2), language=kw.get("language"),
             prompt=kw.get("initial_prompt"))
    if os.environ.get("LAZNI_PADNI") == str(n):
        os._exit(3)
    if os.environ.get("LAZNI_CTRLC") == str(n):
        raise KeyboardInterrupt
    return _segs(audio), NS(language=kw.get("language") or "sr", duration=len(audio) / 16000)

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        _log(sto="model", name=name)
    def transcribe(self, audio, **kw):
        return _poziv("serijski", audio, kw)

class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, **kw):
        return _poziv("skupno", audio, kw)
'''


@pytest.fixture(scope="module")
def lazni(tmp_path_factory):
    d = tmp_path_factory.mktemp("lazni_nastavak")
    (d / "faster_whisper").mkdir()
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI, encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def zvuk(tmp_path_factory):
    """20 min zvuka (4 dijela po 5 min), napravljen jednom i kopiran u svaki projekt."""
    f = tmp_path_factory.mktemp("zvuk") / "source.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=1200",
                    "-c:a", "aac", "-b:a", "16k", str(f)], check=True)
    return f


def _projekt(tmp_path, zvuk, ime):
    import shutil
    proj = tmp_path / ime
    proj.mkdir()
    shutil.copy2(zvuk, proj / "source.mp4")
    return proj


def _pokreni(lazni, proj, *args, padni=None, ctrlc=None, rjecnik=None):
    log = proj / "lazni.json"
    if log.exists():
        log.unlink()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               LAZNI_LOG=str(log), PYTHONUTF8="1", LAZNI_PADNI=str(padni or ""), LAZNI_CTRLC=str(ctrlc or ""))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--prompt", rjecnik or "Sunčani4M",
                        *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    pozivi = [x for x in json.loads(log.read_text(encoding="utf-8")) if x["sto"] != "model"] if log.exists() else []
    return r, pozivi


def _tr(proj):
    return json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def test_podijeli():
    p = transcribe.podijeli
    assert p(60, None) == [(0.0, 60.0)]
    assert p(450, None) == [(0.0, 450.0)]                         # do 1,5 × cilj: jedan dio
    assert p(1200, None) == [(0.0, 300.0), (300.0, 600.0), (600.0, 900.0), (900.0, 1200.0)]   # bez VAD-a
    assert p(3600, None)[-1] == (3300.0, 3600.0) and len(p(3600, None)) == 12
    # govor svakih 10 s s tišinom od 1 s; oko 5. minute jedna duža tišina (3 s, 318–321) → rez usred nje
    govor = [(t, t + 9.0) for t in range(0, 1200, 10) if t not in (310, 320)] + [(310.0, 318.0), (321.0, 329.0)]
    d = p(1200, govor)
    assert d[0] == (0.0, 319.5) and len(d) == 4
    for (a, b), (c, _) in zip(d, d[1:]):
        assert b == c and not any(x < b < y for x, y in govor)     # nijedan rez usred govora
    # bez tišine unutar ±60 s, ali ima unutar ±150 s → ta
    d = p(1000, [(0.0, 399.0), (401.0, 1000.0)])
    assert d[0] == (0.0, 400.0)
    # nimalo tišine → rez na cilju
    assert p(1000, [(0.0, 1000.0)])[0] == (0.0, 300.0)


def test_govor_u_dijelu():
    g = [(0.0, 5.0), (290.0, 310.0), (400.0, 420.0)]
    assert transcribe.govor_u_dijelu(g, 300.0, 600.0) == [(0.0, 10.0), (100.0, 120.0)]
    assert transcribe.govor_u_dijelu(g, 0.0, 300.0) == [(0.0, 5.0), (290.0, 300.0)]


def test_tijek_nastavak_procjena_samo_iz_novog():
    sat = [0.0]
    redci = []
    t = transcribe.Tijek(3600, ispis=lambda s, flush=False: redci.append(s), sat=lambda: sat[0], pocetak=1800)
    sat[0] = 360
    t.javi(2160)                         # 6 min snimke za 6 min sata → još 24 min (ne 6 min × 40/60)
    assert redci == ["  [ 60 %] 36:00 od 60:00 · još ~24 min"]
    t.javi(1900)                         # unatrag se ne ispisuje
    assert len(redci) == 1


def test_ucitaj_nastavak(tmp_path):
    mapa = tmp_path / "_tmp" / "transkript"
    assert transcribe.ucitaj_nastavak(mapa, {"a": 1}) == (None, {}, None)
    mapa.mkdir(parents=True)
    st = {"otisak": {"a": 1}, "dijelovi": [[0.0, 300.0], [300.0, 600.0], [600.0, 700.0]], "govor": None}
    transcribe.spremi_atomski(mapa / "stanje.json", st)
    transcribe.spremi_atomski(mapa / "dio_000.json", {"od": 0.0, "do": 300.0, "words": []})
    (mapa / "dio_001.json").write_text('{"od": 300.0, "do": 6', encoding="utf-8")      # prekinuto pisanje
    transcribe.spremi_atomski(mapa / "dio_002.json", {"od": 600.0, "do": 650.0, "words": []})  # druge granice
    stanje, gotovi, razlog = transcribe.ucitaj_nastavak(mapa, {"a": 1})
    assert razlog == "nastavak" and stanje["dijelovi"] == st["dijelovi"] and list(gotovi) == [0]
    assert not list(mapa.glob("*.tmp"))
    # druga snimka/postavke → obrisano
    assert transcribe.ucitaj_nastavak(mapa, {"a": 2}) == (None, {}, "drugi") and not mapa.exists()
    # pokvareno stanje → kao da ga nema
    mapa.mkdir(parents=True)
    (mapa / "stanje.json").write_text("{", encoding="utf-8")
    assert transcribe.ucitaj_nastavak(mapa, {"a": 1}) == (None, {}, None) and not mapa.exists()


def test_otisak(tmp_path):
    f = tmp_path / "source.mp4"
    f.write_bytes(b"x" * 10)
    o = transcribe.otisak_posla(f, "large-v3-turbo", "hr", "Sunčani4M", True, 1200.0)
    assert o == transcribe.otisak_posla(f, "large-v3-turbo", "hr", "Sunčani4M", True, 1200.0)
    assert o != transcribe.otisak_posla(f, "small", "hr", "Sunčani4M", True, 1200.0)
    assert o != transcribe.otisak_posla(f, "large-v3-turbo", "hr", "Sunčani4M, Kutina", True, 1200.0)
    assert o != transcribe.otisak_posla(f, "large-v3-turbo", "hr", "Sunčani4M", False, 1200.0)
    json.dumps(o)
    f.write_bytes(b"y" * 11)
    assert o != transcribe.otisak_posla(f, "large-v3-turbo", "hr", "Sunčani4M", True, 1200.0)


def test_prekid_pa_nastavak(lazni, zvuk, tmp_path):
    # cijela, bez prekida (za usporedbu)
    cijela = _projekt(tmp_path, zvuk, "cijela")
    r, pozivi = _pokreni(lazni, cijela, "--nacin", "serijski")
    assert r.returncode == 0, r.stdout + r.stderr
    assert [x["sekundi"] for x in pozivi] == [300.0] * 4
    assert "u 4 dijelova od ~5 min" in r.stdout
    tr_cijela = _tr(cijela)
    o = tr_cijela["obrada"]
    assert o["dijelova"] == 4 and o["nastavljeno"] == 0 and o["trajanje_snimke"] == 1200.0
    s = [w["s"] for w in tr_cijela["words"]]
    assert s == sorted(s) and len(s) == 4 * 15 * 2 and 300.2 in s and 900.2 in s   # vremena u cijeloj snimci
    assert not (cijela / "_tmp" / "transkript").exists()

    # laptop zaspi / proces ubijen usred trećeg dijela
    proj = _projekt(tmp_path, zvuk, "prekinuta")
    r, pozivi = _pokreni(lazni, proj, "--nacin", "serijski", padni=3)
    assert r.returncode != 0 and len(pozivi) == 3 and not (proj / "transcript.json").exists()
    mapa = proj / "_tmp" / "transkript"
    assert sorted(x.name for x in mapa.iterdir()) == ["dio_000.json", "dio_001.json", "stanje.json"]

    # ista naredba (i drugi način — smije) nastavlja od trećeg dijela
    r, pozivi = _pokreni(lazni, proj, "--nacin", "skupno", "--skupina", "2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nastavljam prekinutu transkripciju: gotovo 2 od 4 dijelova (10:00 od 20:00)" in r.stdout
    assert [(x["sto"], x["sekundi"]) for x in pozivi] == [("skupno", 300.0)] * 2
    tr = _tr(proj)
    assert tr["words"] == tr_cijela["words"] and tr["language"] == "hr"
    assert tr["obrada"]["nastavljeno"] == 2 and tr["obrada"]["nacin"] == "skupno"
    assert "2 od 4 dijelova iz prekinutog pokretanja" in r.stdout
    assert not mapa.exists()
    # tijek ide dalje od 50 %, ne od nule
    assert "[ 50 %]" not in r.stdout and "[100 %] 20:00 od 20:00" in r.stdout


def test_ctrl_c_poruka(lazni, zvuk, tmp_path):
    proj = _projekt(tmp_path, zvuk, "ctrlc")
    r, pozivi = _pokreni(lazni, proj, "--nacin", "serijski", ctrlc=2)
    assert r.returncode == 130, r.stdout + r.stderr
    assert "Prekinuto. Spremljeno 1 od 4 dijelova — ista naredba nastavlja odande" in r.stdout
    assert (proj / "_tmp" / "transkript" / "dio_000.json").exists()


def test_druge_postavke_i_ispocetka(lazni, zvuk, tmp_path):
    proj = _projekt(tmp_path, zvuk, "postavke")
    _pokreni(lazni, proj, "--nacin", "serijski", padni=2)
    assert (proj / "_tmp" / "transkript" / "dio_000.json").exists()
    # drugi rječnik (početni upit) → spremljeno ne vrijedi
    r, pozivi = _pokreni(lazni, proj, "--nacin", "serijski", padni=3, rjecnik="Sunčani4M, Kutina")
    assert "od druge snimke ili postavki" in r.stdout and len(pozivi) == 3
    assert pozivi[0]["prompt"] == "Sunčani4M, Kutina"
    # --ispocetka briše i ono što bi vrijedilo
    r, pozivi = _pokreni(lazni, proj, "--nacin", "serijski", "--ispocetka", rjecnik="Sunčani4M, Kutina")
    assert r.returncode == 0 and "obrisani (--ispocetka)" in r.stdout and len(pozivi) == 4
    assert "Nastavljam" not in r.stdout


def test_jezik_auto_iz_prvog_dijela(lazni, zvuk, tmp_path):
    proj = _projekt(tmp_path, zvuk, "auto")
    r, pozivi = _pokreni(lazni, proj, "--nacin", "serijski", "--jezik", "auto")
    assert r.returncode == 0, r.stdout + r.stderr
    assert [x["language"] for x in pozivi] == [None, "sr", "sr", "sr"] and _tr(proj)["language"] == "sr"


def test_kratka_snimka_bez_spremanja(lazni, tmp_path):
    proj = tmp_path / "reel"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=40", "-c:a", "aac", str(proj / "source.mp4")],
                   check=True)
    r, pozivi = _pokreni(lazni, proj)
    assert r.returncode == 0 and len(pozivi) == 1 and "dijelova" not in r.stdout.split("Transkribiram")[0]
    assert not (proj / "_tmp").exists()
    assert _tr(proj)["obrada"]["dijelova"] == 1
