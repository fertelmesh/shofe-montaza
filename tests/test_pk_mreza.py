"""M7.5b4c3b: sigurnosna mreža za `--motor parakeet` — dio s govorom (VAD), a bez riječi, s premalo riječi ili s
duljim govorom bez riječi ponovno prepozna whisper.

Bez pravih modela: pravila (transcribe.mreza_razlog), zamjena riječi (primijeni_mrezu) i cijeli
`transcribe.py --motor parakeet` s lažnim sherpa-onnx i lažnim faster-whisperom (whisper se učita samo kad ima
posla, ne može se učitati → upozorenje, Ctrl+C u mreži duge snimke → nastavak). Pravi modeli: mjerenje.yml
(FLEURS hr i sintetski espeak glas, varijante `parakeet` i `parakeet-bez-mreze`).
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402
import transcribe  # noqa: E402


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": x, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3), "p": 0.9}
            for k, x in enumerate(tekst.split())]


RECENICA = "danas vozimo po Moslavini i pričamo o svemu što nam padne na pamet a onda idemo dalje"   # 16 riječi


def test_mreza_razlog():
    govor = [(10.0, 16.0), (16.5, 20.0)]                       # 9,5 s govora u dijelu [9,8; 20,2]
    od, do = 9.8, 20.2
    # normalan hrvatski govor (~2,5 riječi/s, cijeli dio pokriven) → Parakeet ostaje
    assert transcribe.mreza_razlog(_w(RECENICA + " " + RECENICA[:40], od=10.0, korak=0.4), govor, od, do) is None
    assert transcribe.mreza_razlog([], govor, od, do) == "prazno"
    assert transcribe.mreza_razlog(_w("dobar dan", od=10.0), govor, od, do) == "malo"          # 2 riječi u 9,5 s
    # 12 riječi (≥ 1/s), ali samo u prvih ~4,5 s, a govor traje do 20 s → Parakeet je stao usred dijela
    assert transcribe.mreza_razlog(_w(" ".join(RECENICA.split()[:12]), od=10.0, korak=0.35), govor, od, do) == "rupa"
    # kratak govor (< 3 s) bez riječi: uzdah, smijeh — ne ide whisperu
    assert transcribe.mreza_razlog([], [(10.0, 12.5)], od, do) is None
    # govor izvan dijela se ne broji
    assert transcribe.mreza_razlog([], [(0.0, 9.0), (21.0, 40.0)], od, do) is None
    # pragovi su u sekundama govora, ne trajanja dijela: dio od 30 s s 3 s govora i 4 riječi je u redu
    assert transcribe.mreza_razlog(_w("ja sam to rekao", od=20.0), [(20.0, 23.0)], 0.0, 30.0) is None


def test_oznaci_i_primijeni_mrezu():
    dijelovi = [(0.0, 6.0), (8.0, 14.0), (16.0, 27.0)]
    govor = [(0.5, 5.5), (8.5, 13.5), (16.5, 26.5)]
    words = _w("dobar dan svima u Kutini danas", od=0.6, korak=0.8) + _w("bok", od=17.0)
    oz = transcribe.oznaci_za_mrezu(words, dijelovi, govor)
    assert oz == [(1, "prazno"), (2, "malo")]
    # whisper: za dio 1 nađe riječi, za dio 2 manje nego Parakeet (glazba) → dio 2 ostaje Parakeetov
    whisper = {1: _w("vozimo po Moslavini", od=9.0), 2: []}
    novo, popis = transcribe.primijeni_mrezu(words, dijelovi, oz, whisper)
    assert [w["w"] for w in novo] == ["dobar", "dan", "svima", "u", "Kutini", "danas", "vozimo", "po", "Moslavini",
                                      "bok"]
    assert all(x["s"] <= y["s"] for x, y in zip(novo, novo[1:]))
    assert popis == [[8.0, 14.0, "prazno", 0, 3, True], [16.0, 27.0, "malo", 1, 0, False]]
    # whisper više riječi → Parakeetove riječi tog dijela nestanu (ne miješaju se dva teksta)
    novo, popis = transcribe.primijeni_mrezu(words, dijelovi, oz, {1: [], 2: _w("bok svima vozimo dalje", od=17.0)})
    assert [w["w"] for w in novo][-4:] == ["bok", "svima", "vozimo", "dalje"] and len(novo) == 10
    assert [p[5] for p in popis] == [False, True]


# --------------------------------------------------------------------------- M7.5b4c3b2: drugi jezik

POLJSKI = "dzisiaj jedziemy przez Moslawinę i rozmawiamy o wszystkim co nam przyjdzie do głowy"   # 14 riječi
CESKI = "dnes jedeme po Moslavině a já jsem rád že jsme tady"
SLOVENSKI = "danes se vozimo po Moslavini ker je zelo lepo"


def test_mreza_razlog_drugi_jezik():
    govor = [(10.0, 16.0), (16.5, 20.0)]
    od, do = 9.8, 20.2
    # dovoljno riječi, bez rupe — ali na drugom jeziku
    assert transcribe.mreza_razlog(_w(POLJSKI + " " + POLJSKI, od=10.0, korak=0.35), govor, od, do) == "slova"
    assert transcribe.mreza_razlog(_w(CESKI + " " + CESKI, od=10.0, korak=0.45), govor, od, do) == "slova"   # ě
    assert transcribe.mreza_razlog(_w("dnes jedeme a jsem rad ze jsme tady " * 3, od=10.0, korak=0.4),
                                   govor, od, do) == "rijeci"
    assert transcribe.mreza_razlog(_w(SLOVENSKI + " " + SLOVENSKI, od=10.0, korak=0.5), govor, od, do) == "rijeci"
    # isključeno (mjerenje: --mreza-bez-jezika) → kao prije
    assert transcribe.mreza_razlog(_w(POLJSKI + " " + POLJSKI, od=10.0, korak=0.35), govor, od, do,
                                   jezik=False) is None
    # hrvatska rečenica sa stranim imenima (slabi znakovi: w, y, ch, th) → Parakeet ostaje
    hr = "Mitchell je kupio Windows računalo u New Yorku pa smo ga Thomasu poslali u Kutinu sutra ujutro opet"
    assert transcribe.mreza_razlog(_w(hr + " " + hr, od=10.0, korak=0.3), govor, od, do) is None
    # kratak dio (1–3 s govora) na drugom jeziku: za prazninu premalo, za jezik dovoljno
    assert transcribe.mreza_razlog(_w("się bardzo", od=10.0), [(10.0, 11.5)], od, do) == "slova"
    assert transcribe.mreza_razlog([], [(10.0, 11.5)], od, do) is None
    assert transcribe.mreza_razlog(_w("się", od=10.0), [(10.0, 10.6)], od, do) is None     # < 1 s govora
    # kajkavski (Moslavina) nije drugi jezik
    kaj = "kaj bumo delali denes tak je to bilo vse se zna še malo pa idemo doma"
    assert transcribe.mreza_razlog(_w(kaj + " " + kaj, od=10.0, korak=0.3), govor, od, do) is None


def test_strani_jezik_na_hrvatskom_tekstu():
    """Obični hrvatski tekst (mock transkript, rječnik, imena) ne smije ići whisperu kao „drugi jezik"."""
    words = json.loads((ROOT / "tests" / "fixtures" / "mock_words.json").read_text(encoding="utf-8"))
    words = [w for ws in words.values() for w in ws] if isinstance(words, dict) else words
    assert len(words) > 20 and transcribe.strani_jezik(words) is None
    rj = (ROOT / "shofe-montaza" / "rjecnik.txt")
    if rj.exists():
        pojmovi = [x for x in rj.read_text(encoding="utf-8").split() if not x.startswith("#")]
        assert transcribe.strani_jezik([{"w": x} for x in pojmovi]) is None, pojmovi
    assert transcribe.strani_jezik(_w("Sunčani4M Fertelmeš Kutina Renault Instagram TikTok YouTube Shorts")) is None
    # jaki znak = slovo kojeg hrvatski nema ili česta strana riječ; samo q/w/x/y je slabo
    assert transcribe.strani_jezik(_w("Müller je došao")) == "slova"
    assert transcribe.strani_jezik(_w("to je the end")) == "rijeci"
    assert transcribe.strani_jezik(_w("Wi-Fi i Xbox")) is None
    # M7.5b4c3b3: strano ime s velikim slovom usred rečenice nije drugi jezik (FLEURS: Erdoğan, Asunción)
    assert transcribe.strani_jezik(_w("Predsjednik Erdoğan je jučer stigao u Asunción i Łódź")) is None
    assert transcribe.strani_jezik(_w("Bio je tu. Müller je došao")) == "slova"       # početak rečenice
    assert transcribe.strani_jezik(_w("Erdoğan je došao")) == "slova"
    assert transcribe.strani_jezik(_w("jedziemy do Łodzi bardzo szybko")) == "rijeci"  # poljski: riječ i dalje
    assert transcribe.strani_jezik(_w("jedziemy do Łodzi, będę tam")) == "slova"       # malo slovo se broji
    assert transcribe.mreza_razlog(_w((POLJSKI + " ") * 2, od=10.0, korak=0.35), [(10.0, 20.0)], 9.8, 20.2) == "slova"


def test_primijeni_mrezu_drugi_jezik():
    dijelovi = [(0.0, 6.0), (8.0, 14.0)]
    words = _w("dobar dan svima", od=0.6) + _w("dzisiaj jedziemy się bardzo szybko", od=8.5)
    oz = [(1, "slova")]
    # whisper (hr) napiše manje riječi, ali barem pola → zamijeni krivi jezik (ne treba VIŠE kao za prazninu)
    novo, popis = transcribe.primijeni_mrezu(words, dijelovi, oz, {1: _w("danas vozimo vrlo brzo", od=8.5)})
    assert [w["w"] for w in novo] == ["dobar", "dan", "svima", "danas", "vozimo", "vrlo", "brzo"]
    assert popis == [[8.0, 14.0, "slova", 5, 4, True]]
    # whisper napiše manje od pola (ispustio je govor) ili ništa → ostaje Parakeetov tekst (bolje nego rupa)
    for wh in (_w("danas vozimo", od=8.5), []):
        novo, popis = transcribe.primijeni_mrezu(words, dijelovi, oz, {1: wh})
        assert novo == words and popis[0][5] is False
    # praznina i dalje traži VIŠE riječi
    novo, popis = transcribe.primijeni_mrezu(words, dijelovi, [(1, "rupa")], {1: _w("danas vozimo vrlo brzo", od=8.5)})
    assert novo == words and popis[0][5] is False


# --------------------------------------------------------------------------- cijeli transcribe.py

LAZNI_SHERPA = '''
import os
from types import SimpleNamespace as NS
_N = [0]

class _Rec:
    def create_stream(self):
        st = NS(n=0, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "n", len(x))
        return st
    def decode_streams(self, streams):
        for st in streams:
            _N[0] += 1
            k = (_N[0] - 1) % 3
            # 1. dio: hrvatski; 2.: ništa (robotski glas); 3. (10 s govora): samo dvije riječi
            t = [[" Dobar", " dan", " svima", " u", " Kutini", " danas", " opet", "."], [], [" bok", " svima"]][k]
            st.result = NS(tokens=t, timestamps=[0.2 + 0.5 * i for i in range(len(t))],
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
    dur = len(audio) / 16000
    out = []
    for t in range(0, int(dur) - 29, 30):    # svakih 30 s: govor 5 s, 5 s, 10 s (stanke 3 s → tri dijela)
        for a, b in ((1, 6), (9, 14), (17, 27)):
            out.append({"start": (t + a) * 16000, "end": (t + b) * 16000})
    return out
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
        if os.environ.get("LAZNI_FW_NEMA"):
            raise RuntimeError("nema modela i nema interneta")
        _log({"model": name, "device": device})
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        _log({"serijski": round(len(audio) / 16000, 2)})
        if os.environ.get("LAZNI_FW_RUPA"):      # M7.5b4c3b3: popravak rupa nađe riječi
            w = [NS(word=" " + x, start=0.3 + 0.3 * i, end=0.5 + 0.3 * i, probability=0.8)
                 for i, x in enumerate(["i", "onda", "dalje"])]
            return iter([NS(words=w, no_speech_prob=0.1, avg_logprob=-0.3)]), NS(language="hr")
        return iter([]), NS(language="hr")

class BatchedInferencePipeline:
    def __init__(self, model):
        self.model = model
    def transcribe(self, audio, batch_size=8, clip_timestamps=None, **kw):
        if os.environ.get("LAZNI_FW_CTRLC"):
            raise KeyboardInterrupt
        _log({"clips": clip_timestamps, "batch": batch_size, "language": kw.get("language"),
              "prompt": kw.get("initial_prompt")})
        segs = []
        for c in clip_timestamps:
            w = [NS(word=" " + x, start=c["start"] + 0.3 + 0.5 * i, end=c["start"] + 0.7 + 0.5 * i, probability=0.9)
                 for i, x in enumerate(["vozimo", "po", "Moslavini"])]
            segs.append(NS(words=w))
        return iter(segs), NS(language="hr")
'''


@pytest.fixture()
def lazni(tmp_path):
    d = tmp_path / "lazni"
    (d / "faster_whisper").mkdir(parents=True)
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    (d / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    (d / "sherpa_onnx.py").write_text(LAZNI_SHERPA, encoding="utf-8")
    m = tmp_path / "modeli" / parakeet.TAR
    m.mkdir(parents=True)
    for ime in parakeet.DATOTEKE:
        (m / ime).write_text("x")
    return d


def _projekt(tmp_path, sekundi, ime="p"):
    proj = tmp_path / ime
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=220:sample_rate=16000:duration={sekundi}", "-c:a", "aac", "-b:a", "16k",
                    str(proj / "source.mp4")], check=True)
    return proj


def _pokreni(lazni, proj, *args, **env_dodatno):
    log = proj / "fw.json"
    log.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(lazni.parent / "modeli"), LAZNI_FW_LOG=str(log), PYTHONUTF8="1",
               LOCALAPPDATA=str(proj.parent / "appdata"), XDG_CONFIG_HOME=str(proj.parent / "cfg"),
               **env_dodatno)
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--pk-kvant", "int8", "--niti", "2", "--device", "cpu", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    pozivi = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    return r, pozivi


def _tr(proj):
    return json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def test_parakeet_mreza_dopuni_tihe_dijelove(lazni, tmp_path):
    proj = _projekt(tmp_path, 30)
    r, pozivi = _pokreni(lazni, proj, "--prompt", "Sunčani4M", "--skupina", "2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Sigurnosna mreža: 2 od 3 dijelova" in r.stdout and "whisper je dopunio 2 od 2" in r.stdout
    t = _tr(proj)
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8+large-v3-turbo"
    assert [w["w"] for w in t["words"]] == ["Dobar", "dan", "svima", "u", "Kutini", "danas", "opet.",
                                            "vozimo", "po", "Moslavini", "vozimo", "po", "Moslavini"]
    assert all(x["s"] < x["e"] <= y["s"] for x, y in zip(t["words"], t["words"][1:]))
    mr = t["obrada"]["mreza"]
    assert mr["dijelova"] == 2 and mr["od"] == 3 and mr["razlozi"] == {"prazno": 1, "malo": 1}
    assert mr["zamijenjeno"] == 2 and mr["rijeci_prije"] == 2 and mr["rijeci_poslije"] == 6
    assert mr["govor_s"] == pytest.approx(15.0) and mr["model"] == "large-v3-turbo"
    assert [p[2] for p in mr["popis"]] == ["prazno", "malo"]
    # whisper samo na ta dva dijela, s jezikom hr i rječnikom
    assert pozivi[0] == {"model": "large-v3-turbo", "device": "cpu"}
    skupno = next(p for p in pozivi if "clips" in p)
    assert skupno["clips"] == [{"start": 8.85, "end": 14.15}, {"start": 16.85, "end": 27.15}]
    assert skupno["batch"] == 2 and skupno["language"] == "hr" and skupno["prompt"] == "Sunčani4M"
    assert t["obrada"]["sekundi"] >= mr["whisper_s"]


def test_parakeet_mreza_popravak_rupa(lazni, tmp_path):
    """M7.5b4c3b3: whisper u mreži stane usred dijela (lažni: 3 riječi na početku prozora, a govor traje 5–10 s)
    → popravak rupa ponovno prepozna svaku rupu ≥ 1,2 s, serijski; --bez-popravka ga isključuje."""
    proj = _projekt(tmp_path, 30)
    r, pozivi = _pokreni(lazni, proj, LAZNI_FW_RUPA="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Popravak:" in r.stdout and "transkribiram ponovno" in r.stdout
    t = _tr(proj)
    mr, pop = t["obrada"]["mreza"], t["obrada"]["popravak"]
    assert pop == mr["popravak"] and pop["rupa"] >= 2 and pop["rijeci"] == 3 * pop["rupa"]
    assert mr["popravak_s"] >= 0 and t["obrada"]["sekundi"] >= mr["whisper_s"] + mr["popravak_s"]
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8+large-v3-turbo"
    rijeci = [w["w"] for w in t["words"]]
    assert rijeci.count("onda") == pop["rupa"] and len(rijeci) == 13 + pop["rijeci"]
    # nove riječi su unutar govora, ne preklapaju se sa starima, redoslijed po vremenu
    assert all(x["s"] < x["e"] <= y["s"] for x, y in zip(t["words"], t["words"][1:]))
    assert sum(1 for p in pozivi if "serijski" in p) == pop["rupa"]
    # rupa u dijelu kojeg mreža nije dala whisperu (Parakeet stao nakon ~3 s od 5 s) se isto popravi
    prvi = [w for w in t["words"] if w["s"] < 7.0]
    assert [w["w"] for w in prvi][:7] == ["Dobar", "dan", "svima", "u", "Kutini", "danas", "opet."]

    r, pozivi = _pokreni(lazni, proj, "--bez-popravka", LAZNI_FW_RUPA="1")
    assert r.returncode == 0, r.stdout + r.stderr
    t = _tr(proj)
    assert t["obrada"]["popravak"] is None and "popravak" not in t["obrada"]["mreza"]
    assert not any("serijski" in p for p in pozivi) and len(t["words"]) == 13


def test_parakeet_bez_mreze_i_bez_posla(lazni, tmp_path):
    proj = _projekt(tmp_path, 30)
    r, pozivi = _pokreni(lazni, proj, "--bez-mreze")
    assert r.returncode == 0, r.stdout + r.stderr
    assert pozivi == [] and "Sigurnosna mreža" not in r.stdout
    t = _tr(proj)
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8" and t["obrada"]["mreza"] is None
    assert [w["w"] for w in t["words"]] == ["Dobar", "dan", "svima", "u", "Kutini", "danas", "opet.", "bok", "svima"]

    # svi dijelovi dobri → whisper se ni ne učita
    (lazni / "sherpa_onnx.py").write_text(LAZNI_SHERPA.replace("[], [\" bok\", \" svima\"]][k]",
                                                               "[\" a\"] * 6, [\" b\"] * 25][k]"), encoding="utf-8")
    r, pozivi = _pokreni(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert pozivi == [] and "Sigurnosna mreža" not in r.stdout
    mr = _tr(proj)["obrada"]["mreza"]
    assert mr["dijelova"] == 0 and mr["od"] == 3 and mr["zamijenjeno"] == 0


def test_parakeet_mreza_bez_whispera_upozori(lazni, tmp_path):
    proj = _projekt(tmp_path, 30)
    r, _ = _pokreni(lazni, proj, LAZNI_FW_NEMA="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Upozorenje: whisper se ne može učitati" in r.stdout and "--motor whisper" in r.stdout
    t = _tr(proj)
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8" and len(t["words"]) == 9
    assert t["obrada"]["mreza"]["zamijenjeno"] == 0 and "nema modela" in t["obrada"]["mreza"]["greska"]


def test_parakeet_mreza_duga_snimka_ctrlc_pa_nastavak(lazni, tmp_path):
    """Ctrl+C u mreži: svi dijelovi Parakeeta su spremljeni, ista naredba ponovi samo whisper."""
    proj = _projekt(tmp_path, 480)                 # 8 min → 2 dijela po ~4 min
    r, _ = _pokreni(lazni, proj, LAZNI_FW_CTRLC="1")
    assert r.returncode == 130, r.stdout + r.stderr
    assert "Prekinuto u sigurnosnoj mreži" in r.stdout
    mapa = proj / "_tmp" / "transkript"
    assert (mapa / "dio_000.json").exists() and (mapa / "dio_001.json").exists()
    r, pozivi = _pokreni(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nastavljam prekinutu transkripciju: gotovo 2 od 2 dijelova" in r.stdout
    t = _tr(proj)
    mr = t["obrada"]["mreza"]
    assert t["obrada"]["dijelova"] == 2 and mr["od"] == 48 and mr["dijelova"] == 32 and mr["zamijenjeno"] == 32
    assert len(next(p for p in pozivi if "clips" in p)["clips"]) == 32
    assert not mapa.exists()


def test_parakeet_mreza_drugi_jezik(lazni, tmp_path):
    """Cijeli transcribe.py: prvi dio Parakeet napiše na poljskom → whisper; --mreza-bez-jezika ga ostavlja."""
    (lazni / "sherpa_onnx.py").write_text(LAZNI_SHERPA.replace(
        '[" Dobar", " dan", " svima", " u", " Kutini", " danas", " opet", "."]',
        '[" Dzień", " dobry", " w", " Kutini", " się", "."]'), encoding="utf-8")
    proj = _projekt(tmp_path, 30)
    r, pozivi = _pokreni(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Sigurnosna mreža: 3 od 3 dijelova" in r.stdout and "na drugom jeziku" in r.stdout
    mr = _tr(proj)["obrada"]["mreza"]
    assert mr["razlozi"] == {"slova": 1, "prazno": 1, "malo": 1} and mr["zamijenjeno"] == 3
    assert [p[2] for p in mr["popis"]] == ["slova", "prazno", "malo"]
    # lažni whisper napiše 3 hrvatske riječi umjesto 5 poljskih (≥ pola) → poljski tekst nestane
    assert [w["w"] for w in _tr(proj)["words"]] == ["vozimo", "po", "Moslavini"] * 3
    assert mr["popis"][0][3:] == [5, 3, True]
    # M20.1b4a: tekst oba motora po dijelu (za mjerenje), redom kao popis
    assert len(mr["tekstovi"]) == 3
    assert mr["tekstovi"][0] == ["Dzień dobry w Kutini się.", "vozimo po Moslavini"]
    assert mr["tekstovi"][1][1] == "vozimo po Moslavini"
    skupno = next(p for p in pozivi if "clips" in p)
    assert len(skupno["clips"]) == 3 and skupno["language"] == "hr"

    r, pozivi = _pokreni(lazni, proj, "--mreza-bez-jezika")
    assert r.returncode == 0, r.stdout + r.stderr
    t = _tr(proj)
    mr = t["obrada"]["mreza"]
    assert mr["razlozi"] == {"prazno": 1, "malo": 1} and "na drugom jeziku" not in r.stdout
    assert [w["w"] for w in t["words"]][:5] == ["Dzień", "dobry", "w", "Kutini", "się."]


# --------------------------------------------------------------------------- mjerenje

def test_mjerenje_mreze():
    assert "parakeet-bez-mreze" in mj.POKUSI and mj.argumenti("parakeet-bez-mreze") == [
        "--motor", "parakeet", "--bez-mreze"]
    wf = (ROOT / ".github" / "workflows" / "mjerenje.yml").read_text(encoding="utf-8")
    # FLEURS: Parakeet s mrežom i bez nje; sintetski glas: isto (ispuštene rečenice → ~0)
    assert "|| 'skupno,parakeet,skupno-rjecnik,parakeet-bez-mreze,parakeet-mreza-bez-jezika,parakeet-dek1,parakeet-cjevovod,parakeet-niti2' }}" in wf
    assert ("serijski,skupno,serijski-bez-popravka,skupno-bez-popravka,skupno-druga-biblioteka,parakeet,"
            "parakeet-bez-mreze,parakeet-mreza-bez-jezika\n") in wf
    assert "parakeet-mreza-bez-jezika" in mj.POKUSI and mj.argumenti("parakeet-mreza-bez-jezika") == [
        "--motor", "parakeet", "--mreza-bez-jezika"]
    rez = {"nacini": {"parakeet": {"wer": 0.2, "ispustene": 0.0, "brzina": 10.0,
                                   "mreza": {"dijelova": 4, "od": 40, "govor_s": 90.0, "razlozi": {"prazno": 3, "malo": 1},
                                             "zamijenjeno": 3, "rijeci_prije": 2, "rijeci_poslije": 40,
                                             "ucitavanje_s": 5.0, "whisper_s": 30.0}},
                       "parakeet-bez-mreze": {"wer": 0.5, "ispustene": 0.4, "brzina": 14.0}}}
    tekst = "\n".join(mj.tablica_mreze(rez))
    assert "Sigurnosna mreža" in tekst and "4 od 40" in tekst and "prazno 3" in tekst
    assert "40,0 %" in tekst and "0,0 %" in tekst
    # M7.5b4c3b2: + mreža bez drugog jezika i RAM; lažni „drugi jezik" na točnom tekstu
    rez["nacini"]["parakeet"]["ram_gb"] = 3.7
    rez["nacini"]["parakeet-mreza-bez-jezika"] = {"wer": 0.25, "ispustene": 0.06, "brzina": 11.0, "ram_gb": 3.6}
    rez["mreza_tocno"] = mj.jezik_na_tocnom(["Danas vozimo po Moslavini.", "Mitchell ima Windows u New Yorku.",
                                             "To je the end.", "Kaj bumo delali denes?", "Müller je došao."])
    assert rez["mreza_tocno"]["oznaceno"] == 2 and rez["mreza_tocno"]["skupina_oznaceno"] == 2
    assert rez["mreza_tocno"]["primjeri"] == ["the", "Müller"]
    tekst = "\n".join(mj.tablica_mreze(rez))
    assert "| parakeet-mreza-bez-jezika (mreža bez drugog jezika) | 25,0 % | 6,0 % | 11,00× | 3,6 GB |" in tekst
    assert "| parakeet (puna mreža) | 20,0 % | 0,0 % | 10,00× | 3,7 GB |" in tekst
    assert "| parakeet-bez-mreze (bez mreže) | 50,0 % | 40,0 % | 14,00× | – |" in tekst
    # M7.5b4c3b3: popravak rupa nakon mreže
    rez["nacini"]["parakeet"]["mreza"].update(popravak={"rupa": 2, "sekundi": 7.4, "rijeci": 16}, popravak_s=9.0)
    tekst = "\n".join(mj.tablica_mreze(rez))
    assert "Popravak rupa nakon mreže (M7.5b4c3b3): 2 rupa, 7 s govora, +16 riječi za 9 s." in tekst
    assert "na točnom tekstu** (sve 5 rečenice" in tekst and "2 rečenica" in tekst and "Riječi: the; Müller" in tekst


def test_tekstovi_mreze_najvise():
    words = _w("jedan dva", 0.0) + _w("tri", 5.0)
    dijelovi = [(0.0, 2.0), (4.0, 7.0)]
    t = transcribe.tekstovi_mreze(words, dijelovi, [(1, "malo"), (0, "rijeci")], {1: _w("tri četiri", 5.0)})
    assert t == [["tri", "tri četiri"], ["jedan dva", ""]]
    assert transcribe.tekstovi_mreze(words, dijelovi, [(1, "malo"), (0, "rijeci")], {}, najvise=1) == [["tri", ""]]
