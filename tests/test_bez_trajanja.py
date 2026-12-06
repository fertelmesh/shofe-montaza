"""M10.4: ponovljeni tekst bez trajanja (transcribe.izbaci_ponovljeno_bez_trajanja).

Pregled M10 (#136, demo_m10.yml, pravi whisper turbo): ponovni početak 2. misli whisper je zapisao dvaput —
drugi put 7 riječi bez trajanja (sve na 14,43 s), a pravi govor pokrivaju susjedne riječi. plan.py je taj tekst
shvatio kao još jedan ponovni početak i izbacio pravi početak rečenice („… nositi hlače koje prekrivaju
koljena."). Riječi ovdje su doslovno iz tog transkripta."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_pokusaja as mj  # noqa: E402
import plan  # noqa: E402
import transcribe as T  # noqa: E402

# (riječ, početak, kraj) — demo M10, 2. misao: pokušaj 8,62–12,39 s, pravo uzimanje 12,59–17,63 s
DEMO = [
    ("svijeta.", 6.6, 7.09),
    ("Slično,", 9.36, 10.0), ("muškarci", 10.32, 10.9), ("moraju", 10.9, 11.19), ("nositi", 11.19, 11.53),
    ("hlače", 11.53, 11.99), ("koje", 11.99, 12.15), ("prikrasne", 12.15, 12.71),
    ("slično", 12.71, 13.89), ("muškarci", 13.89, 14.43),
    # whisperova petlja: ponovljeni tekst bez trajanja
    ("moraju", 14.43, 14.43), ("nositi", 14.43, 14.43), ("hlače", 14.43, 14.43), ("koje", 14.43, 14.43),
    ("prikrasne", 14.43, 14.43), ("slično", 14.43, 14.43), ("muškarci", 14.43, 14.45),
    ("moraju", 14.45, 14.77), ("nositi", 14.78, 15.2), ("hlače", 15.2, 15.64), ("koje", 15.64, 15.82),
    ("prekrivaju", 15.82, 16.4), ("koljena.", 16.4, 16.9),
    ("Obično", 18.56, 19.24), ("se", 19.24, 19.4), ("čuju", 19.4, 19.8), ("zvuci.", 19.8, 20.4),
]


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": 0.9} for w, s, e in lista]


def _tekst(words):
    return " ".join(w["w"] for w in words)


def test_petlja_iz_demo_m10_van():
    words, n = T.izbaci_ponovljeno_bez_trajanja(_w(DEMO))
    assert n == 7
    assert "slično muškarci moraju nositi hlače koje prekrivaju koljena." in _tekst(words)
    assert all(w["e"] - w["s"] > T.BEZ_TRAJANJA_S for w in words)


def test_plan_ne_izbaci_pravi_pocetak():
    """Prije: find_retakes vidi dva ponovna početka (#2 → #3 → petlja) i izbaci „slično muškarci" (12,71–14,43 s)
    pravog uzimanja. Poslije: samo pokušaj 9,36–12,71 s."""
    prije = _w(DEMO)
    r = plan.find_retakes(prije)
    assert any(prije[i]["s"] == 12.71 for i, _ in r)          # kvar: pravi početak je „pokušaj"
    poslije, _ = T.izbaci_ponovljeno_bez_trajanja(_w(DEMO))
    r = plan.find_retakes(poslije)
    assert [(poslije[i]["s"], poslije[j]["s"]) for i, j in r] == [(9.36, 12.71)]


def test_dvije_rijeci_bez_trajanja_ostaju():
    """pokusaji.yml (#135, reel2): „što je učinjena." — 2 riječi bez trajanja, ništa ne ponavljaju."""
    lista = [("grafikonom,", 133.46, 134.16), ("što", 134.36, 134.44), ("je", 134.44, 134.44),
             ("učinjena.", 134.44, 134.44), ("Izložba", 134.49, 135.63)]
    words, n = T.izbaci_ponovljeno_bez_trajanja(_w(lista))
    assert n == 0 and len(words) == 5


def test_niz_bez_trajanja_koji_nista_ne_ponavlja_ostaje():
    """Stvaran govor kojem je whisper izgubio vrijeme — tekst se ne ponavlja → ostaje (titlovi ga trebaju)."""
    lista = [("Danas", 1.0, 1.4), ("idemo", 1.4, 1.8), ("u", 1.8, 1.8), ("Kutinu", 1.8, 1.8),
             ("autom", 1.8, 1.8), ("brzo.", 1.8, 2.3)]
    words, n = T.izbaci_ponovljeno_bez_trajanja(_w(lista))
    assert n == 0 and len(words) == 6


def test_ponavlja_tekst_iza_sebe():
    """Petlja može ponoviti i ono što tek slijedi."""
    lista = [("Bus", 1.0, 1.3), ("vozi", 2.0, 2.0), ("za", 2.0, 2.0), ("Sintru", 2.0, 2.0),
             ("vozi", 2.0, 2.3), ("za", 2.3, 2.5), ("Sintru.", 2.5, 3.1)]
    words, n = T.izbaci_ponovljeno_bez_trajanja(_w(lista))
    assert n == 3 and _tekst(words) == "Bus vozi za Sintru."


def test_kratke_ali_ne_nulte_rijeci_ostaju():
    """„22h i 23h" (0,04 s, 0,02 s) — prava brza riječ nije petlja; niz mora imati ≥ 3 riječi ≤ 30 ms."""
    lista = [("između", 88.78, 89.35), ("22h", 89.35, 89.39), ("i", 89.39, 89.41), ("23h,", 89.41, 89.79),
             ("između", 90.05, 90.87), ("22h", 90.87, 91.59)]
    assert T.izbaci_ponovljeno_bez_trajanja(_w(lista))[1] == 0
    assert T.nizovi_bez_trajanja(_w(DEMO)) == [(10, 17)]


def test_ocisti_zapise_u_obradu():
    obrada, ispis = {}, []
    words = T.ocisti_bez_trajanja(_w(DEMO), obrada, ispis=ispis.append)
    assert obrada == {"bez_trajanja": 7} and len(words) == len(DEMO) - 7 and "7 riječi bez trajanja" in ispis[0]
    obrada = {}
    T.ocisti_bez_trajanja(_w(DEMO[:8]), obrada, ispis=ispis.append)
    assert obrada == {}


def test_mjerenje_okrnjena_misao():
    """mjerenje_pokusaja: zadržana misao s 50–70 % zvuka je „okrnjena" (demo M10: 51 %, prije nije se vidjelo)."""
    ref = {"trajanje": 10.0, "recenice": [{"t": "jedan dva tri četiri", "s": 1.0, "e": 5.0}],
           "uzimanja": [{"s": 1.0, "e": 5.0, "misao": 1, "vrsta": "cisto", "uloga": "zadrzi", "oblik": "cijelo",
                         "isto_citanje": True, "stanka_prije": 1.0},
                        {"s": 6.0, "e": 7.0, "misao": 2, "vrsta": "cisto", "uloga": "pokusaj", "oblik": "pocetak",
                         "isto_citanje": True, "stanka_prije": 1.0}]}
    words = [{"w": "jedan", "s": 1.0, "e": 2.0}, {"w": "dva", "s": 2.0, "e": 3.0}, {"w": "tri", "s": 3.0, "e": 4.0},
             {"w": "četiri", "s": 4.0, "e": 5.0}, {"w": "pet", "s": 6.0, "e": 7.0}]
    edit = {"stil": "suncani", "odsjecci": [
        {"id": 1, "od": 1.0, "do": 2.4, "tekst": "jedan dva", "zadrzi": False},
        {"id": 2, "od": 2.4, "do": 5.0, "tekst": "tri četiri", "zadrzi": True},
        {"id": 3, "od": 6.0, "do": 7.0, "tekst": "pet", "zadrzi": False}]}
    r = mj.ocijeni(ref, words, edit)
    o = r["uzimanja"][0]
    assert not o["krivo"] and o["okrnjeno"] and r["okrnjeno"] == 1 and r["krivo"] == 0
    t = mj.tablica([dict(r, ime="x", minuta=0.2)])
    assert "0 / 1 (+1 okrnjena)" in t and "Okrnjene misli (1)" in t
    assert mj.ukupno([dict(r, bez_trajanja=7)])["bez_trajanja"] == 7


LAZNI_FW = '''
from types import SimpleNamespace as NS
__version__ = "0-lazni"
RIJECI = %r

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0):
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        w = [NS(word=" " + x, start=s, end=e, probability=0.9) for x, s, e in RIJECI]
        return iter([NS(words=w, start=0.0, end=21.0, text=" ".join(x for x, _, _ in RIJECI))]), NS(language="hr")
''' % (DEMO,)


def test_transcribe_whisper_izbaci_petlju(tmp_path):
    """Cijeli transcribe.py (lažni faster-whisper vrati riječi iz demo M10) → transcript.json bez petlje."""
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=21", "-c:a", "aac", "-b:a", "16k",
                    str(proj / "source.mp4")], check=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               PYTHONUTF8="1", LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "whisper",
                        "--niti", "2", "--device", "cpu", "--bez-popravka", "--bez-pripreme"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if r.returncode != 0 and "faster-whisper nije instaliran" in r.stdout + r.stderr:
        pytest.skip("transcribe.py ne vidi lažni faster-whisper")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Izbačeno 7 riječi bez trajanja" in r.stdout
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert tr["obrada"]["bez_trajanja"] == 7 and len(tr["words"]) == len(DEMO) - 7
