"""M10.1b: skriveni govor — whisper lažni početak zapiše jednom, a ponovljeni dio „sakrije" u jednu predugu riječ
(M10.1a: „no" 22,1–26,4 s). transcribe.py taj dio zvuka transkribira ponovno, zasebno, i umetne riječi.

Lažni model (bez whispera); pravi whisper na pravom govoru mjeri `pokusaji.yml`.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import transcribe  # noqa: E402

TIHO = {"ispis": lambda *a, **k: None}


def _bez_popisa(stat):
    """Brojke popravka bez popisa odluka (M25.3b)."""
    return {k: v for k, v in stat.items() if k != "popis"}


def _w(w, s, e, p=0.9):
    return {"w": w, "s": s, "e": e, "p": p}


class _Model:
    """Vraća zadane riječi (u vremenu isječka) i bilježi pozive (trajanje isječka, opcije)."""

    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append((len(audio) / 16000, kw))
        rijeci, nsp, lp, *kr = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.7) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=nsp, avg_logprob=lp, compression_ratio=(kr or [1.5])[0])]), \
            NS(language="hr")


AUDIO = np.zeros(40 * 16000, np.float32)
# „Francuzi su | no(22,1–26,4 s, preko ponovnog početka) | došli" — kao u M10.1a
RIJECI = [_w("Francuzi", 20.0, 20.8), _w("su", 20.9, 21.2), _w("no", 22.1, 26.4), _w("došli", 26.6, 27.0)]
OPCIJE = {"language": "hr", "word_timestamps": True, "vad_filter": True, "vad_parameters": {"x": 1},
          "condition_on_previous_text": False, "initial_prompt": "Sunčani4M, Kutina", "beam_size": 5}


def test_nadji_duge():
    assert transcribe.nadji_duge(RIJECI) == [(2, 21.2, 26.6)]       # od kraja „su" do početka „došli"
    assert transcribe.nadji_duge([_w("a", 0.0, 1.5)]) == []            # točno 1,5 s nije preduga
    # prva i zadnja riječ: dio je sama riječ
    assert transcribe.nadji_duge([_w("a", 1.0, 3.0), _w("b", 3.1, 3.3), _w("c", 4.0, 6.0)]) == \
        [(0, 1.0, 3.1), (2, 3.3, 6.0)]


def test_zamijeni_predugu_rijec():
    # isječak počinje 0,25 s prije dijela (21,2 → 20,95): „no Francuzi su" je skriveno ponavljanje
    m = _Model([([("su", 0.0, 0.2), ("no", 1.1, 1.4), ("Francuzi", 2.9, 3.6), ("su", 3.7, 4.0), ("došli", 5.7, 6.0)],
                 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert _bez_popisa(stat) == {"dugih": 1, "zamijenjeno": 1, "rijeci": 3}
    # „su" (sredina 21,05) je prije dijela, „došli" iza → ne ulaze dvaput
    assert [(w["w"], w["s"], w["e"]) for w in out] == [
        ("Francuzi", 20.0, 20.8), ("su", 20.9, 21.2), ("no", 22.05, 22.35), ("Francuzi", 23.85, 24.55),
        ("su", 24.65, 24.95), ("došli", 26.6, 27.0)]
    dur, kw = m.pozivi[0]
    assert abs(dur - (26.6 - 21.2 + 0.5)) < 0.01
    assert kw["vad_filter"] is False and "vad_parameters" not in kw and kw["condition_on_previous_text"] is False
    assert kw["initial_prompt"] == "Sunčani4M, Kutina" and kw["beam_size"] == 5 and kw["word_timestamps"]


def test_rijec_na_rubu_dijela_odrezana():
    m = _Model([([("no", 0.2, 1.4), ("Francuzi", 2.9, 3.6)], 0.05, -0.3)])   # „no" počinje prije 21,2
    out, _ = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert [(w["w"], w["s"]) for w in out][2:4] == [("no", 21.2), ("Francuzi", 23.85)]


def test_petlja_se_odbaci():
    # #130: whisper se na 3,4 s zavrtio — „između 22 i 23 sata" 25 puta → ostaje preduga riječ
    rijeci = [_w("od", 87.0, 88.5), _w("23", 88.8, 92.2), _w("sata", 92.2, 92.6)]
    petlja = [("između", 0.3 + 0.1 * k, 0.35 + 0.1 * k) for k in range(30)]
    m = _Model([(petlja, 0.05, -0.3, 1.8)])
    out, stat = transcribe.popravi_skriveno(m, np.zeros(100 * 16000, np.float32), rijeci, OPCIJE, **TIHO)
    assert out == rijeci and _bez_popisa(stat) == {"dugih": 1, "zamijenjeno": 0, "rijeci": 0, "odbaceno": 1}
    # isto kad whisper sam javi da se tekst ponavlja (sažimanje > 2,4), i kad je riječi malo
    m = _Model([([("između", 0.5, 1.0), ("sata", 1.1, 1.5)], 0.05, -0.3, 3.1)])
    out, stat = transcribe.popravi_skriveno(m, np.zeros(100 * 16000, np.float32), rijeci, OPCIJE, **TIHO)
    assert out == rijeci and stat["odbaceno"] == 1
    # granica: 6 riječi u sekundi dijela (3,4 s → do 22 riječi) još je govor
    brzo = [(f"r{k}", 0.3 + 0.15 * k, 0.4 + 0.15 * k) for k in range(22)]
    m = _Model([(brzo, 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, np.zeros(100 * 16000, np.float32), rijeci, OPCIJE, **TIHO)
    assert _bez_popisa(stat) == {"dugih": 1, "zamijenjeno": 1, "rijeci": 22}


def test_ponovljen_upit_se_odbaci():
    # slab model na kratkom zvuku napiše samo riječi iz upita (CI, tiny: „Kutina, Kutina, SF klima uređaj")
    m = _Model([([("Kutina,", 0.5, 1.0), ("Kutina,", 1.2, 1.6), ("Sunčani4M.", 2.0, 2.6)], 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert out == RIJECI and stat["odbaceno"] == 1
    # riječ iz upita uz pravi govor je u redu
    m = _Model([([("Kutina,", 0.5, 1.0), ("Francuzi", 2.9, 3.6)], 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert stat["zamijenjeno"] == 1 and "odbaceno" not in stat
    # bez upita to pravilo ne vrijedi
    m = _Model([([("Kutina,", 0.5, 1.0), ("Kutina,", 1.2, 1.6)], 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, dict(OPCIJE, initial_prompt=None), **TIHO)
    assert stat["zamijenjeno"] == 1


def test_najvise_tokena():
    m = _Model([([("a", 1.0, 1.2), ("b", 2.0, 2.2)], 0.05, -0.3)])
    transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert m.pozivi[0][1]["max_new_tokens"] == int(15 * (26.6 - 21.2 + 0.5)) + 10      # 98
    # dug dio (whisper progutao cijelu rečenicu): najviše 200, da upit + tokeni ne prijeđu 448
    m = _Model([([("a", 1.0, 1.2), ("b", 2.0, 2.2)], 0.05, -0.3)])
    transcribe.popravi_skriveno(m, np.zeros(40 * 16000, np.float32), [_w("sa", 1.0, 25.0)], OPCIJE, **TIHO)
    assert m.pozivi[0][1]["max_new_tokens"] == 200


def test_otegnuta_rijec_ostaje():
    # whisper i zasebno čuje samo jednu riječ (otegnuto „nooo", pjesma) → ništa se ne mijenja
    m = _Model([([("no", 0.8, 5.2)], 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert out == RIJECI and _bez_popisa(stat) == {"dugih": 1, "zamijenjeno": 0, "rijeci": 0}
    # whisper misli da je tišina (no_speech > 0,6 i logprob < −1) → ne izmišlja
    m = _Model([([("hvala", 1.0, 1.5), ("vam", 1.6, 2.0)], 0.9, -1.5)])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert out == RIJECI and stat["zamijenjeno"] == 0


def test_bez_dugih_nema_poziva():
    m = _Model([])
    kratke = [w for w in RIJECI if w["w"] != "no"]
    out, stat = transcribe.popravi_skriveno(m, AUDIO, kratke, OPCIJE, **TIHO)
    assert out == kratke and _bez_popisa(stat) == {"dugih": 0, "zamijenjeno": 0, "rijeci": 0} and not m.pozivi


def test_upit_za_mjerenje(monkeypatch):
    odg = ([("a", 1.0, 1.2), ("b", 2.0, 2.2)], 0.05, -0.3)
    m = _Model([odg])
    transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, upit="doslovno", **TIHO)
    assert m.pozivi[0][1]["initial_prompt"] == transcribe.SKRIVENO_UPITI["doslovno"]
    m = _Model([odg])
    transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, upit="bez", **TIHO)
    assert m.pozivi[0][1]["initial_prompt"] is None
    monkeypatch.setenv("SHOFE_SKRIVENI_UPIT", "Moj upit, moj upit.")
    m = _Model([odg])
    transcribe.popravi_skriveno(m, AUDIO, RIJECI, OPCIJE, **TIHO)
    assert m.pozivi[0][1]["initial_prompt"] == "Moj upit, moj upit."


def test_vise_dugih_redom():
    rijeci = [_w("a", 0.0, 2.0), _w("b", 2.1, 2.3), _w("c", 2.5, 5.0)]
    m = _Model([([("a", 0.25, 0.8), ("a", 1.0, 1.5), ("b", 2.35, 2.5)], 0.05, -0.3),
                ([("c", 0.3, 0.6), ("d", 1.0, 1.4)], 0.05, -0.3)])
    out, stat = transcribe.popravi_skriveno(m, np.zeros(6 * 16000, np.float32), rijeci, OPCIJE, **TIHO)
    assert _bez_popisa(stat) == {"dugih": 2, "zamijenjeno": 2, "rijeci": 4}
    assert [w["w"] for w in out] == ["a", "a", "b", "c", "d"]
    assert all(x["s"] <= y["s"] for x, y in zip(out, out[1:]))


def test_zbroji_skriveno():
    z = transcribe.zbroji_skriveno
    assert z([{"dugih": 2, "zamijenjeno": 1, "rijeci": 3}, {"dugih": 1, "zamijenjeno": 1, "rijeci": 2}]) == \
        {"dugih": 3, "zamijenjeno": 2, "rijeci": 5}
    assert z([{"dugih": 0, "zamijenjeno": 0, "rijeci": 0}, None]) is None and z([]) is None
    assert z([{"dugih": 2, "zamijenjeno": 0, "rijeci": 0, "odbaceno": 1}, {"dugih": 1, "zamijenjeno": 1, "rijeci": 2}]) \
        == {"dugih": 3, "zamijenjeno": 1, "rijeci": 2, "odbaceno": 1}


# --- cijeli transcribe.py s lažnim faster_whisperom -------------------------------------------------------

LAZNI = '''
import json, os
from types import SimpleNamespace as NS

def _log(**kw):
    p = os.environ["LAZNI_LOG"]
    old = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    old.append(kw)
    json.dump(old, open(p, "w", encoding="utf-8"))

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        pass
    def transcribe(self, audio, **kw):
        dur = len(audio) / 16000
        _log(trajanje=round(dur, 2), vad=kw.get("vad_filter"), upit=kw.get("initial_prompt"))
        if kw.get("vad_filter") is False:      # ponovno, samo dio preduge riječi
            w = [NS(word=" no", start=0.3, end=0.6, probability=0.6),
                 NS(word=" Francuzi", start=1.5, end=2.1, probability=0.8),
                 NS(word=" su", start=2.2, end=2.5, probability=0.8)]
        else:
            w = [NS(word=" Francuzi", start=2.0, end=2.8, probability=0.9),
                 NS(word=" su", start=2.9, end=3.2, probability=0.9),
                 NS(word=" no", start=4.1, end=8.4, probability=0.3),
                 NS(word=" došli.", start=8.6, end=9.0, probability=0.9)]
        return iter([NS(start=0.0, end=dur, text="x", words=w, no_speech_prob=0.01, avg_logprob=-0.2)]), \\
            NS(language="hr", duration=dur)
'''


@pytest.fixture(scope="module")
def lazni(tmp_path_factory):
    d = tmp_path_factory.mktemp("lazni_skriveno")
    (d / "faster_whisper").mkdir()
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI, encoding="utf-8")
    return d


def _pokreni(lazni, tmp_path, *args, okolina=None):
    proj = tmp_path / "p"
    proj.mkdir(exist_ok=True)
    if not (proj / "source.mp4").exists():
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=220:sample_rate=16000:duration=12", "-c:a", "aac", "-b:a", "24k",
                        str(proj / "source.mp4")], check=True)
    log = proj / "lazni.json"
    if log.exists():
        log.unlink()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               LAZNI_LOG=str(log), PYTHONUTF8="1", **(okolina or {}))
    if not okolina:
        env.pop("SHOFE_SKRIVENI_UPIT", None)
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "whisper", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout, json.loads(log.read_text(encoding="utf-8")), \
        json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def test_transcribe_umetne_skriveni_govor(lazni, tmp_path):
    out, log, tr = _pokreni(lazni, tmp_path)
    assert [x["vad"] for x in log] == [True, False]
    assert abs(log[1]["trajanje"] - (8.6 - 3.2 + 0.5)) < 0.05          # samo dio preduge riječi (+ 0,25 s oko)
    assert [w["w"] for w in tr["words"]] == ["Francuzi", "su", "no", "Francuzi", "su", "došli."]
    assert max(w["e"] - w["s"] for w in tr["words"]) <= transcribe.SKRIVENO_OD
    assert _bez_popisa(tr["obrada"]["skriveno"]) == {"dugih": 1, "zamijenjeno": 1, "rijeci": 3}
    assert "1 preduga(ih) riječi → 3 riječi" in out


def test_transcribe_bez_skrivenog(lazni, tmp_path):
    _, log, tr = _pokreni(lazni, tmp_path, "--bez-skrivenog")
    assert [x["vad"] for x in log] == [True]
    assert [w["w"] for w in tr["words"]] == ["Francuzi", "su", "no", "došli."]
    assert tr["obrada"]["skriveno"] is None
    _, log, tr = _pokreni(lazni, tmp_path, "--bez-popravka")             # bez popravka = bez oba
    assert [x["vad"] for x in log] == [True] and tr["obrada"]["skriveno"] is None


def test_transcribe_upit_iz_okoline(lazni, tmp_path):
    _, log, _ = _pokreni(lazni, tmp_path, okolina={"SHOFE_SKRIVENI_UPIT": "doslovno"})
    assert log[1]["upit"] == transcribe.SKRIVENO_UPITI["doslovno"] and log[0]["upit"] != log[1]["upit"]


# --- mjerenje (pokusaji.yml) prikazuje popravak --------------------------------------------------------------

def test_mjerenje_tablica_skriveno():
    import mjerenje_pokusaja as mp
    z = {"ime": "r1", "minuta": 3.0, "pokusaja": 2, "izbaceno": 2, "uhvaceno": 1.0, "zadrzanih": 5, "krivo": 0,
         "krivo_udio": 0.0, "ostalo_zadrzanih": 1.0, "razlozi": {"plan": 2}, "ponovljeno": 0, "dugih_rijeci": 0,
         "dugih_u_pokusajima": 0, "wer_zadrzano": 0.1, "wer_sve": 0.2, "uzimanja": [], "prolazi": True,
         "skriveno": {"dugih": 3, "zamijenjeno": 2, "rijeci": 7}}
    u = mp.ukupno([z, dict(z, ime="r2", skriveno=None)])
    assert u["skriveno"] == {"dugih": 3, "zamijenjeno": 2, "rijeci": 7, "odbaceno": 0, "rupa": 0, "rupa_rijeci": 0}
    t = mp.tablica([z])
    assert ("Skriveni govor (M10.1b): preduge riječi u transkripciji 3, ponovno prepisano i zamijenjeno 2 → 7 riječi, "
            "odbačeno kao izmišljeno (petlja, ponovljen upit) 0") in t
    assert "Skriveni govor" not in mp.tablica([dict(z, skriveno=None)])
