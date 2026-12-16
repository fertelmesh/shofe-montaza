"""M7.5b: hibrid „brzo pa provjeri" — Parakeet na cijeloj snimci, dijelovi koji ne izgledaju hrvatski idu whisperu.

Bez pravih modela: provjera jezika na tekstu (parakeet.ocijeni_dio), spajanje riječi, cijeli
`transcribe.py --motor hibrid` s lažnim sherpa-onnx i lažnim faster-whisperom, te procjena pravila u mjerenju.
Pravi modeli na pravom hrvatskom govoru (FLEURS) su u CI-ju: mjerenje.yml → posao `motori`.
"""
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_dugi_govor as mdg  # noqa: E402
import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402
import transcribe  # noqa: E402


def _w(tekst, p=0.9, od=0.0, korak=0.4):
    return [{"w": x, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3), "p": p}
            for k, x in enumerate(tekst.split())]


def test_znak_rijeci():
    for hr in ("Kutina,", "dijete", "u", "brzo", "Sunčani4M", "đak", "Marko.", "kaj", "tak", "vse", "še", "nebo",
               "som", "ste", "smo", "pre", "sa", "zamenut", "konce", "123", "-"):
        assert parakeet.znak_rijeci(hr) is None, hr
    for jaka in ("singapulský", "premiéra", "člověk", "się", "jsou", "vključujuće", "the", "v", "Z", "ktorý",
                 "Müller", "привет"):
        assert parakeet.znak_rijeci(jaka) == "jaka", jaka
    for slaba in ("Windows", "pacienta", "Daniel", "raczu", "chmala", "kterou", "okay"):
        assert parakeet.znak_rijeci(slaba) == "slaba", slaba


def test_hrvatske_recenice_ostaju_parakeetu():
    """Sve rečenice sintetskog govora (hrvatski, s imenima i brojevima) prolaze bez whispera."""
    rnd = random.Random(1)
    recenice = [*mdg.POJEDINACNE, *(r if isinstance(r, str) else r[0] for r in mdg.recenice(40, rnd))]
    for t in recenice:
        words = _w(t)
        assert parakeet.ocijeni_dio(words, len(words) * 0.4 + 0.5) is None, t


def test_ocijeni_dio_razlozi():
    hr = "Danas vozimo po Moslavini i pričamo o svemu što nam padne na pamet"
    assert parakeet.ocijeni_dio(_w(hr), 6.0) is None
    assert parakeet.ocijeni_dio([], 3.0) == "prazno"
    assert parakeet.ocijeni_dio([], 0.5) is None                   # kratki šum bez riječi: nema što popraviti
    assert parakeet.ocijeni_dio(_w("singapulský zamenut premiéra na konce"), 4.0) == "slova"
    assert parakeet.ocijeni_dio(_w("on je v gradu in ostaje tamo"), 4.0) == "rijeci"
    assert parakeet.ocijeni_dio(_w("chmala Swimak i pitanja"), 4.0) == "slabo"
    assert parakeet.ocijeni_dio(_w("Windows je dobar"), 4.0) is None              # jedan slab znak = ime
    assert parakeet.ocijeni_dio(_w(hr, p=0.4), 6.0) == "vjerojatnost"
    assert parakeet.ocijeni_dio(_w("dobar dan"), 12.0) == "malo"                  # 2 riječi u 12 s govora
    assert parakeet.ocijeni_dio(_w("dobar dan"), 3.0) is None                     # kratak dio: ne broji
    # pragovi 0 isključuju znak (mjerenje uspoređuje pravila)
    assert parakeet.ocijeni_dio(_w(hr, p=0.4), 6.0, p_prag=0) is None
    assert parakeet.ocijeni_dio(_w("dobar dan"), 12.0, rijeci_u_s=0) is None
    assert parakeet.ocijeni_dio(_w("on je v gradu"), 4.0, rijeci=False) is None
    assert parakeet.ocijeni_dio(_w("chmala Swimak"), 2.0, slabih=0) is None
    assert parakeet.ocijeni_dio(_w("premiéra"), 1.0, znakovi=False) is None
    # bez vjerojatnosti (stariji sherpa-onnx): ne ruši se
    assert parakeet.ocijeni_dio([{"w": "dan", "s": 0, "e": 0.3, "p": None}], 1.0) is None
    assert parakeet.prosjek_p(_w("a b", p=0.5)) == 0.5 and parakeet.prosjek_p([]) is None


def test_spoji_hibrid():
    po_dijelu = [((0.0, 5.0), _w("dobar dan", od=0.5)), ((6.0, 10.0), _w("vključujuće pacienta", od=6.5)),
                 ((11.0, 14.0), _w("hvala", od=11.5)), ((15.0, 18.0), [])]
    razlozi = [None, "slova", None, "prazno"]
    whisper = {1: _w("uključujući pacijenta", od=6.4), 3: _w("kraj", od=15.2)}
    words, broj = transcribe.spoji_hibrid(po_dijelu, razlozi, whisper)
    assert [w["w"] for w in words] == ["dobar", "dan", "uključujući", "pacijenta", "hvala", "kraj"]
    assert broj == {"slova": 1, "prazno": 1}
    assert [w["s"] for w in words] == sorted(w["s"] for w in words)
    # whisper nije ništa našao za dio → dio ostaje prazan (ne vraća se strani tekst Parakeeta)
    words, _ = transcribe.spoji_hibrid(po_dijelu, razlozi, {})
    assert [w["w"] for w in words] == ["dobar", "dan", "hvala"]


# --------------------------------------------------------------------------- cijeli transcribe.py

LAZNI_SHERPA = '''
from types import SimpleNamespace as NS

class _Rec:
    def create_stream(self):
        st = NS(n=0, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "n", len(x))
        return st
    def decode_streams(self, streams):
        for st in streams:
            # dio 1 (~5 s): hrvatski; dio 2 (~2 s): „češki"; dio 3 (~4 s): ništa
            if st.n > 4.5 * 16000:
                t = [" Dobar", " dan", " svima", " u", " Kutini", "."]
            elif st.n > 3 * 16000:
                t = []
            else:
                t = [" vklju", "čujuće", " pacienta"]
            st.result = NS(tokens=t, timestamps=[0.2 + 0.4 * k for k in range(len(t))],
                           durations=[0.3] * len(t), ys_log_probs=[-0.05] * len(t))

class OfflineRecognizer:
    @staticmethod
    def from_transducer(**kw):
        return _Rec()
'''

LAZNI_VAD = '''
class VadOptions:
    def __init__(self, **kw):
        pass

def get_speech_timestamps(audio, opts=None, sampling_rate=16000):
    return [{"start": 1 * 16000, "end": 6 * 16000}, {"start": 9 * 16000, "end": 11 * 16000},
            {"start": 14 * 16000, "end": 18 * 16000}]
'''

LAZNI_FW = '''
import json, os
from types import SimpleNamespace as NS
__version__ = "0-lazni"

def _log(x):
    p = os.environ["LAZNI_FW_LOG"]
    stari = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    json.dump(stari + [x], open(p, "w", encoding="utf-8"))

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0):
        _log({"model": name, "device": device})
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        _log({"serijski": round(len(audio) / 16000, 2), "language": kw.get("language")})
        w = [NS(word=" kraj", start=0.5, end=0.9, probability=0.8)]
        return iter([NS(words=w, no_speech_prob=0.1, avg_logprob=-0.2)]), NS(language="hr")

class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, clip_timestamps=None, **kw):
        _log({"clips": clip_timestamps, "batch": batch_size, "language": kw.get("language"),
              "prompt": kw.get("initial_prompt"), "vad": kw.get("vad_filter")})
        segs = []
        for c in clip_timestamps:
            if c["end"] - c["start"] < 3:     # kratki „češki" dio → whisper ga zna
                w = [NS(word=" uključujući", start=c["start"] + 0.2, end=c["start"] + 0.7, probability=0.9),
                     NS(word=" pacijenta", start=c["start"] + 0.8, end=c["start"] + 1.3, probability=0.9)]
                segs.append(NS(words=w))
            else:                              # prazni dio: skupno ništa → ide još jednom serijski
                segs.append(NS(words=[]))
        return iter(segs), NS(language="hr")
'''


def _lazni_paketi(tmp_path):
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    (lazni / "sherpa_onnx.py").write_text(LAZNI_SHERPA, encoding="utf-8")
    modeli = tmp_path / "modeli"
    (modeli / parakeet.TAR).mkdir(parents=True)
    for ime in parakeet.DATOTEKE:
        (modeli / parakeet.TAR / ime).write_text("x")
    return lazni, modeli


def test_transcribe_motor_hibrid(tmp_path):
    lazni, modeli = _lazni_paketi(tmp_path)
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=20", "-c:a", "aac", "-b:a", "24k",
                    str(proj / "source.mp4")], check=True)
    log = tmp_path / "fw.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_FW_LOG=str(log), PYTHONUTF8="1",
               LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "hibrid", "--pk-kvant", "int8",
                        "--niti", "2", "--prompt", "Sunčani4M", "--skupina", "3", "--device", "cpu"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Hibrid (pokus)" in r.stdout and "whisperu ide 2" in r.stdout
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8+large-v3-turbo" and t["language"] == "hr"
    # dio 1 Parakeet, dio 2 whisper skupno (hrvatski umjesto „češkog"), dio 3 whisper serijski (skupno prazno)
    assert [w["w"] for w in t["words"]] == ["Dobar", "dan", "svima", "u", "Kutini.", "uključujući", "pacijenta",
                                            "kraj"]
    assert t["words"][5]["s"] == pytest.approx(8.85 + 0.2) and t["words"][7]["s"] == pytest.approx(13.85 + 0.5)
    h = t["obrada"]["hibrid"]
    assert t["obrada"]["motor"] == "hibrid" and h["dijelova"] == 3 and h["whisperu"] == 2
    assert h["razlozi"] == {"rijeci": 1, "prazno": 1} and h["whisperu_s"] == pytest.approx(2.3 + 4.3, abs=0.01)
    assert [d[2] for d in t["obrada"]["dijelovi_modela_popis"]] == [None, "rijeci", "prazno"]
    pozivi = json.loads(log.read_text(encoding="utf-8"))
    skupno = next(p for p in pozivi if "clips" in p)
    assert skupno["clips"] == [{"start": 8.85, "end": 11.15}, {"start": 13.85, "end": 18.15}]
    assert skupno["batch"] == 3 and skupno["language"] == "hr" and skupno["prompt"] == "Sunčani4M"
    assert skupno["vad"] is False
    assert {"serijski": 4.3, "language": "hr"} in pozivi


def test_transcribe_hibrid_bez_sumnjivih_ne_ucitava_whisper(tmp_path):
    lazni, modeli = _lazni_paketi(tmp_path)
    # svi dijelovi ~5 s → svi hrvatski
    vad = LAZNI_VAD.split("def get_speech")[0] + (
        "def get_speech_timestamps(audio, opts=None, sampling_rate=16000):\n"
        "    return [{'start': 1 * 16000, 'end': 6 * 16000}, {'start': 9 * 16000, 'end': 14 * 16000}]\n")
    (lazni / "faster_whisper" / "vad.py").write_text(vad, encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=16", "-c:a", "aac", "-b:a", "24k",
                    str(proj / "source.mp4")], check=True)
    log = tmp_path / "fw.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_FW_LOG=str(log), PYTHONUTF8="1",
               LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "hibrid", "--pk-kvant", "int8",
                        "--device", "cpu"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not log.exists()                  # whisper se ni ne učita
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t["obrada"]["hibrid"]["whisperu"] == 0 and [w["w"] for w in t["words"]] == ["Dobar", "dan", "svima", "u", "Kutini."] * 2


# --------------------------------------------------------------------------- mjerenje

def test_mjerenje_varijante_hibrida_su_pokusi():
    for k in ("hibrid", "parakeet-10s", "parakeet-bez-glasnoce"):
        assert k in mj.POKUSI and k not in mj.NACINI
    assert mj.argumenti("hibrid") == ["--motor", "hibrid"]
    assert mj.argumenti("parakeet-10s") == ["--motor", "parakeet", "--pk-dio", "10"]
    assert mj.argumenti("parakeet-bez-glasnoce") == ["--motor", "parakeet", "--pk-bez-glasnoce"]
    wf = (ROOT / ".github" / "workflows" / "mjerenje.yml").read_text(encoding="utf-8")
    # M7.5b4: na PR-u samo whisper / fp32 / int8, sve pokuse kad se pokrene ručno
    assert "'skupno,parakeet,skupno-rjecnik,parakeet-int8,hibrid,parakeet-10s," in wf and "parakeet-bez-glasnoce,parakeet-bez-mreze,parakeet-mreza-bez-jezika," in wf
    # M7.5b4c2: na PR-u whisper, fp32 i whisper s imenima kao upitom (pripreme fp32 su odgovorene u M7.5b4b)
    # M7.5b4c3b: + Parakeet bez sigurnosne mreže (usporedba)
    assert "|| 'skupno,parakeet,skupno-rjecnik,parakeet-bez-mreze,parakeet-mreza-bez-jezika,parakeet-dek1,parakeet-cjevovod,parakeet-niti2' }}" in wf


def _ref_i_transkripti():
    """Četiri rečenice u četiri dijela; Parakeet griješi u 2. (češki) i 4. (preskočio), whisper je točan."""
    recenice = [{"t": "dobar dan svima", "s": 1.0, "e": 3.0, "govornik": 1},
                {"t": "uključujući i pacijenta", "s": 6.0, "e": 8.0, "govornik": 2},
                {"t": "vozimo po Moslavini", "s": 11.0, "e": 13.0, "govornik": 1},
                {"t": "hvala na gledanju i doviđenja", "s": 16.0, "e": 22.0, "govornik": 2}]
    pk_words = (_w("dobar dan svima", od=1.0, p=0.95) + _w("včetně i pacienta", od=6.0, p=0.7)
                + _w("vozimo po moslavini", od=11.0, p=0.65) + _w("hvala", od=16.0, p=0.9))
    dij = [[0.8, 3.2], [5.8, 8.2], [10.8, 13.2], [15.8, 22.2]]
    pk = {"words": pk_words, "obrada": {"sekundi": 10.0, "dijelovi_modela_popis": [
        [a, b, None, None] for a, b in dij]}}
    for d in pk["obrada"]["dijelovi_modela_popis"]:
        ws = [w for w in pk_words if d[0] <= (w["s"] + w["e"]) / 2 < d[1]]
        d[2], d[3] = parakeet.ocijeni_dio(ws, d[1] - d[0]), parakeet.prosjek_p(ws)
    wh = {"words": [w for r in recenice for w in _w(r["t"], od=r["s"])], "obrada": {"sekundi": 100.0}}
    return recenice, pk, wh


def test_simulacija_hibrida():
    recenice, pk, wh = _ref_i_transkripti()
    sim = mj.simulacija_hibrida(recenice, pk, wh)
    r = {x["pravilo"]: x for x in sim["pravila"]}
    n = 14
    assert sim["dijelova"] == 4 and sim["rijeci_izvan"] == 0
    assert r["nijedan (samo Parakeet)"]["wer"] == pytest.approx(round((2 + 4) / n, 4))
    assert r["svi (samo skupno)"]["wer"] == 0 and r["svi (samo skupno)"]["udio_dijelova"] == 1
    assert r["slova"]["wer"] == pytest.approx(round(4 / n, 4)) and r["slova"]["udio_dijelova"] == 0.25
    # 4. dio: 1 riječ u 6,4 s → „premalo riječi"
    assert r["+ premalo riječi"]["wer"] == 0 and r["+ premalo riječi"]["udio_dijelova"] == 0.5
    # p < 0,7 šalje i dobar 3. dio (p 0,65): isti WER, više whispera
    assert r["+ p < 0,7"]["udio_dijelova"] == 0.75
    assert r["najbolje moguće (gdje je whisper bolji)"]["udio_dijelova"] == 0.5
    assert r["+ premalo riječi"]["sekundi_procjena"] == pytest.approx(10 + 100 * (2.4 + 6.4) / 13.6, abs=0.1)
    assert sim["razlozi"]["slova"] == {"dijelova": 1, "wer_pk": pytest.approx(2 / 3, abs=1e-3), "wer_wh": 0.0}
    assert sim["razlozi"]["malo"]["wer_pk"] == pytest.approx(0.8)
    assert sim["razlozi"]["dobar"]["dijelova"] == 2
    assert [x["dijelova"] for x in sim["razredi_p"]] == [0, 0, 1, 0, 0, 2]
    assert sim["promaseni"][0]["razlog"] == "malo"
    rez = {"model": "m", "snimka_s": 600, "sustav": "Linux", "jezgri": 4, "nacini": {},
           "presuda": {"ok": True, "razlozi": [], "preporuka": None}, "simulacija_hibrida": sim}
    t = mj.tablica(rez)
    assert "#### Hibrid: koje dijelove dati whisperu?" in t and "| slova | 28,6 % | 25,0 % |" in t
    assert "| 0,6–0,7 | 1 |" in t


def test_mjerenje_hibrid_u_tablici():
    o = {"wer": 0.29, "wer_bez_kvacica": 0.2, "vremena": 0.99, "ispustene": 0.0, "brzina": 3.0, "sekundi": 200,
         "sat_min": 20, "skupina": 4, "niti": 4, "ram_gb": 2.0}
    hib = dict(o, wer=0.31, brzina=9.0, hibrid={"dijelova": 60, "whisperu": 15, "whisperu_s": 150.0, "govor_s": 560.0,
                                                "razlozi": {"slova": 9, "malo": 6}, "parakeet_s": 30.0,
                                                "whisper_s": 40.0, "whisper_ucitavanje_s": 3.0})
    rez = {"model": "m", "snimka_s": 600, "sustav": "Linux", "jezgri": 4, "nacini": {"skupno": o, "hibrid": hib}}
    rez["pokusi_prema_whisperu"] = {"hibrid": mj.usporedba_motora(rez["nacini"], "hibrid")}
    rez["presuda"] = mj.presuda(rez)
    assert rez["presuda"]["ok"]
    t = mj.tablica(rez)
    assert "hibrid prema whisperu (skupno): 3,0× brži, WER +2,0 bodova." in t
    assert "hibrid: whisperu 15 od 60 dijelova (27 % govora; slova 9, malo 6)" in t
