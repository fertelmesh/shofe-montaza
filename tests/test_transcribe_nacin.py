"""M7.1a: transcribe.py — skupna obrada duge snimke, niti, tijek i povratak na serijski kad ponestane RAM-a.

Lažni faster_whisper (bez modela) bilježi s kojim je postavkama pozvan; pravi model ide u CI-ju
(test_transcribe_smoke.py, tiny, oba načina).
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

def _segs(audio, oom=False):
    dur = len(audio) / 16000
    t = 0.0
    k = 0
    while t + 2 < dur:
        if oom and k == 3:
            raise RuntimeError("std::bad_alloc")
        w = [NS(word=" riječ", start=t + 0.2, end=t + 0.6, probability=0.9),
             NS(word=" druga", start=t + 0.7, end=t + 1.2, probability=0.8)]
        yield NS(start=t, end=min(dur, t + 20), text="riječ druga", words=w)
        t += 20
        k += 1

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        _log(sto="model", name=name, device=device, cpu_threads=cpu_threads)
    def transcribe(self, audio, **kw):
        _log(sto="serijski", beam_size=kw.get("beam_size"), word_timestamps=kw.get("word_timestamps"),
             no_speech=kw.get("no_speech_threshold", "zadano"))
        return _segs(audio), NS(language="hr", duration=len(audio) / 16000)

class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, **kw):
        _log(sto="skupno", batch_size=batch_size, word_timestamps=kw.get("word_timestamps"),
             no_speech=kw.get("no_speech_threshold", "zadano"))
        return _segs(audio, oom=os.environ.get("LAZNI_OOM") == "1"), NS(language="hr", duration=len(audio) / 16000)
'''


@pytest.fixture(scope="module")
def lazni(tmp_path_factory):
    d = tmp_path_factory.mktemp("lazni")
    (d / "faster_whisper").mkdir()
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI, encoding="utf-8")
    return d


def _projekt(tmp_path, sekundi):
    proj = tmp_path / f"p{sekundi}"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=220:sample_rate=16000:duration={sekundi}",
                    "-c:a", "aac", "-b:a", "24k", str(proj / "source.mp4")], check=True)
    return proj


def _pokreni(lazni, proj, *args, oom=False):
    log = proj / "lazni.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               LAZNI_LOG=str(log), LAZNI_OOM="1" if oom else "0", PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout, json.loads(log.read_text(encoding="utf-8")), \
        json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def test_odaberi_nacin():
    o = transcribe.odaberi_nacin
    assert o("auto", 60, "cpu", 16) == ("serijski", 1)          # reel: kao prije
    assert o("auto", 3600, "cpu", 16) == ("skupno", 4)           # M7.1d: na procesoru najviše 4
    assert o("auto", 3600, "cpu", 5) == ("skupno", 4)
    assert o("auto", 3600, "cpu", 3.2) == ("skupno", 2)
    assert o("auto", 3600, "cpu", 2) == ("serijski", 1)          # premalo RAM-a
    assert o("auto", 3600, "cpu", None) == ("skupno", 4)         # ne zna se: oprezno
    assert o("auto", 3600, "cuda", 2) == ("skupno", 8)
    assert o("serijski", 3600, "cpu", 32) == ("serijski", 1)
    assert o("skupno", 30, "cpu", 2) == ("skupno", 2)            # izričito: barem 2


def test_broj_niti():
    b = transcribe.broj_niti
    assert b(2) == 2 and b(4) == 4 and b(8) == 4 and b(12) == 6 and b(16) == 8 and b(1) == 1
    assert 1 <= b() <= (os.cpu_count() or 4)


def test_slobodni_ram():
    r = transcribe.slobodni_ram_gb()
    assert r is None or 0 < r < 4096


def test_nestasica_memorije():
    n = transcribe.je_nestasica_memorije
    assert n(MemoryError()) and n(RuntimeError("std::bad_alloc")) and n(RuntimeError("CUDA failed: out of memory"))
    assert not n(RuntimeError("Invalid input features shape")) and not n(ValueError("x"))


def test_tijek_ispis():
    sat = [0.0]
    redci = []
    t = transcribe.Tijek(3600, ispis=lambda s, flush=False: redci.append(s), sat=lambda: sat[0])
    for kraj in range(20, 3601, 20):        # svakih 20 s snimke prođe 5 s
        sat[0] += 5
        t.javi(kraj)
    assert 9 <= len(redci) <= 12, redci     # svakih 10 % (2 min sata ne prođu prije 10 %)
    assert redci[0].startswith("  [ 10 %] 06:00 od 60:00 · još ~")
    assert "još ~14 min" in redci[0]          # 90 s za 10 % → 810 s
    assert redci[-1].startswith("  [100 %] 60:00 od 60:00") and "još" not in redci[-1]
    assert transcribe.fmt_trajanje(42) == "42 s" and transcribe.fmt_trajanje(3700) == "1 h 02 min"


def test_kratki_reel_serijski_s_tekstom(lazni, tmp_path):
    out, log, tr = _pokreni(lazni, _projekt(tmp_path, 45))
    assert [x["sto"] for x in log] == ["model", "serijski"]
    assert log[0]["cpu_threads"] == transcribe.broj_niti() and log[1]["beam_size"] == 5
    assert "riječ druga" in out and "[" not in out.split("Transkribiram...")[1].split("\n\n")[0]
    assert tr["obrada"]["nacin"] == "serijski" and tr["obrada"]["skupina"] == 1
    assert tr["language"] == "hr" and len(tr["words"]) == 6
    # whisperove postavke tišine ostaju zadane; lažni paket nema VAD → bez popravka rupa
    assert log[1]["no_speech"] == "zadano" and tr["obrada"]["popravak"] is None
    assert "dijagnoza" not in tr["obrada"]


def test_dijagnoza_u_obradi(lazni, tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_DIJAGNOZA", "1")
    _, log, tr = _pokreni(lazni, _projekt(tmp_path, 45), "--bez-popravka")
    assert tr["obrada"]["dijagnoza"] == {"preskoceni_prozori": 0, "ponovno_logprob": 0, "ponovno_ponavljanje": 0}
    assert tr["obrada"]["popravak"] is None


def _w(s, e, w="x"):
    return {"w": w, "s": s, "e": e, "p": 0.9}


def test_nadji_rupe():
    r = transcribe.nadji_rupe
    govor = [(0.0, 10.0), (12.0, 20.0)]
    rijeci = [_w(0.2, 0.6), _w(0.7, 1.2), _w(6.0, 6.4), _w(12.1, 19.9)]
    # 1,5–5,7 bez riječi → rupa; 6,7–10 = 3,3 s → rupa; drugi govor pokriven
    assert r(govor, rijeci) == [(1.5, 5.7), (6.7, 10.0)]
    assert r(govor, rijeci, barem=3.5) == [(1.5, 5.7)]
    assert r(govor, []) == [(0.0, 10.0), (12.0, 20.0)]
    assert r([], rijeci) == []
    assert r([(0.0, 3.0)], [_w(0.2, 0.5), _w(1.3, 1.7), _w(2.5, 2.9)]) == []      # stanke < 1,2 s nisu rupe
    # dvije kratke rupe razdvojene jednom riječju (< 0,6 s pokrivenosti) spoje se u jednu
    assert r([(0.0, 4.0)], [_w(2.0, 2.0)], barem=1.0) == [(0.0, 4.0)]


class _Model:
    """Lažni WhisperModel za popravak: vraća zadane riječi (u vremenu isječka) i bilježi pozive."""

    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        from types import SimpleNamespace as NS
        self.pozivi.append((len(audio) / 16000, kw))
        rijeci, nsp, lp = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=nsp, avg_logprob=lp)]), NS(language="hr")


def test_popravi_rupe():
    import numpy as np
    audio = np.zeros(30 * 16000, np.float32)
    words = [_w(0.5, 1.0, "prva"), _w(1.1, 1.5, "druga"), _w(20.0, 20.5, "zadnja")]
    govor = [(0.4, 9.0), (19.8, 21.0)]
    m = _Model([([("nova", 0.5, 0.9), ("rečenica", 1.0, 1.6), ("van", 9.0, 9.4)], 0.1, -0.4)])
    out, stat = transcribe.popravi_rupe(m, audio, words, {"vad_filter": True, "vad_parameters": {}, "beam_size": 5},
                                        govor=govor, ispis=lambda *a, **k: None)
    assert stat == {"rupa": 1, "sekundi": 7.2, "rijeci": 2}
    dur, kw = m.pozivi[0]
    assert abs(dur - 7.7) < 0.01 and kw["vad_filter"] is False and "vad_parameters" not in kw and kw["beam_size"] == 5
    # isječak počinje 0,25 s prije rupe (1,8 → 1,55); „van" je izvan rupe i ne ulazi
    assert [(w["w"], w["s"]) for w in out] == [("prva", 0.5), ("druga", 1.1), ("nova", 2.05),
                                               ("rečenica", 2.55), ("zadnja", 20.0)]
    # whisper misli da je tišina (no_speech > 0,6 i logprob < −1) → ništa se ne dodaje
    m = _Model([([("hvala", 0.5, 0.9)], 0.9, -1.5)])
    out, stat = transcribe.popravi_rupe(m, audio, words, {}, govor=govor, ispis=lambda *a, **k: None)
    assert stat["rupa"] == 1 and stat["rijeci"] == 0 and out == words
    # bez rupa nema poziva
    m = _Model([])
    out, stat = transcribe.popravi_rupe(m, audio, words, {}, govor=[(0.4, 1.6)], ispis=lambda *a, **k: None)
    assert stat == {"rupa": 0, "sekundi": 0, "rijeci": 0} and out == words and not m.pozivi


def test_dijagnoza_broji():
    import logging
    d = transcribe.Dijagnoza()
    log = logging.getLogger("faster_whisper_test_dijagnoza")
    log.addHandler(d)
    log.setLevel(logging.DEBUG)
    log.debug("No speech threshold is met (%f > %f)", 0.7, 0.6)
    log.debug("Log probability threshold is not met with temperature %.1f (%f < %f)", 0.0, -1.2, -1.0)
    log.debug("Compression ratio threshold is not met with temperature %.1f (%f > %f)", 0.2, 2.6, 2.4)
    log.debug("Processing segment at 00:30.000")
    assert d.broj == {"preskoceni_prozori": 1, "ponovno_logprob": 1, "ponovno_ponavljanje": 1}


def test_duga_snimka_skupno_s_tijekom(lazni, tmp_path, monkeypatch):
    out, log, tr = _pokreni(lazni, _projekt(tmp_path, 330), "--skupina", "3", "--niti", "6")
    assert log[0]["cpu_threads"] == 6
    assert log[1] == {"sto": "skupno", "batch_size": 3, "word_timestamps": True, "no_speech": "zadano"}
    assert "skupno po 3" in out and "procesor " in out and ", 6 niti" in out
    assert "[100 %] 05:30 od 05:30" in out and "riječ druga" not in out   # tijek, ne tekst
    assert "Procjena za epizodu od 60 min" in out
    o = tr["obrada"]
    assert o["nacin"] == "skupno" and o["skupina"] == 3 and o["niti"] == 6 and o["trajanje_snimke"] == 330.0
    s = [w["s"] for w in tr["words"]]
    assert s == sorted(s) and len(s) == 2 * 17


def test_ponestane_memorije_pa_serijski(lazni, tmp_path):
    out, log, tr = _pokreni(lazni, _projekt(tmp_path, 330), "--nacin", "skupno", oom=True)
    assert [x["sto"] for x in log] == ["model", "skupno", "serijski"]
    assert "ponestalo je memorije" in out
    assert tr["obrada"]["nacin"] == "serijski" and len(tr["words"]) == 2 * 17   # bez ostataka prvog pokušaja


def test_izricito_serijski(lazni, tmp_path):
    _, log, tr = _pokreni(lazni, _projekt(tmp_path, 330), "--nacin", "serijski")
    assert [x["sto"] for x in log] == ["model", "serijski"] and tr["obrada"]["nacin"] == "serijski"


def test_load_model_postavi_sjeme_prije_modela(monkeypatch):
    """M16.2c: fiksno sjeme CTranslate2 prije učitavanja whispera — uzorkovanje pri ponovnom dekodiranju
    (temperatura > 0) je isto u svakom pokretanju. Pravo uzorkovanje: test_transcribe_smoke (CI)."""
    from types import SimpleNamespace as NS
    redom = []
    ct2 = NS(set_random_seed=lambda s: redom.append(("sjeme", s)), get_cuda_device_count=lambda: 0)
    fw = NS(WhisperModel=lambda name, **kw: redom.append(("model", name, kw.get("device"))) or "M")
    monkeypatch.setitem(sys.modules, "ctranslate2", ct2)
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    assert transcribe.load_model("tiny", "auto", 4) == ("M", "cpu")
    assert redom == [("sjeme", transcribe.SJEME), ("model", "tiny", "cpu")]
    # stara inačica bez set_random_seed: model se ipak učita (kao prije, nasumično)
    redom.clear()
    monkeypatch.setitem(sys.modules, "ctranslate2", NS(get_cuda_device_count=lambda: 0))
    assert transcribe.postavi_sjeme() is False
    assert transcribe.load_model("tiny", "cpu", 4) == ("M", "cpu")
    assert redom == [("model", "tiny", "cpu")]
