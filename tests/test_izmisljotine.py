"""M10.8: poznata izmišljotina u glavnom prijepisu (transcribe.popravi_izmisljotine).

`pokusaji.yml` #141 (reel7, pravi whisper turbo): pokušaj „Mnogi ih ne doživljavaju kao o dinosaure jer imaju pe-"
(odrezan na 65 %) whisper je zapisao kao „Mnogi ih ne doživljavaju kao od Hvala što pratite kanal." — plan.py nije
vidio ponavljanje (pokušaj ostao), a izmišljeni tekst ide u video i titlove. Riječi ovdje su doslovno iz tog
transkripta (27,8–39 s). Lažni model i VAD (bez whispera); pravi whisper mjeri `pokusaji.yml`.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan  # noqa: E402
import transcribe  # noqa: E402

REEL7 = [
    ("kritike.", 25.6, 26.18, 1.0), ("Mnogi", 27.81, 29.07, 0.96), ("ih", 29.07, 29.19, 1.0),
    ("ne", 29.19, 29.31, 0.92), ("doživljavaju", 29.31, 30.03, 1.0), ("kao", 30.03, 30.43, 1.0),
    ("od", 30.43, 30.65, 0.72), ("Hvala", 30.7, 31.82, 0.64), ("što", 31.82, 32.04, 0.61),
    ("pratite", 32.04, 32.46, 0.9), ("kanal.", 32.46, 32.46, 0.74), ("Mnogi", 33.14, 33.72, 0.7),
    ("ih", 33.72, 33.82, 0.99), ("ne", 33.82, 33.96, 0.97), ("doživljavaju", 33.96, 34.7, 1.0),
    ("kao", 34.7, 35.06, 1.0), ("od", 35.06, 35.28, 0.59), ("dinosaure,", 35.28, 35.88, 0.72),
    ("jer", 35.88, 36.3, 0.96), ("imaju", 36.3, 36.66, 1.0), ("perije", 36.66, 37.16, 0.97),
    ("i", 37.16, 37.46, 1.0), ("mogu", 37.46, 37.74, 1.0), ("letjeti.", 37.74, 38.32, 1.0),
    ("Zapravo,", 39.42, 40.1, 0.98),
]
# pokušaj je u referenci 28,02–32,01 s (odrezani govor ide do 32,01), ponovno uzimanje od 32,31 s
SIROVO = [(28.02, 32.01), (32.31, 39.03), (39.54, 41.0)]
AUDIO = np.zeros(42 * 16000, np.float32)


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in lista]


class _Model:
    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append((round(len(audio) / 16000, 2), kw.get("vad_filter")))
        rijeci, sigurnost = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=0.0, avg_logprob=sigurnost, compression_ratio=1.2)]), \
            NS(language="hr")


def _pokreni(monkeypatch, odgovori, words=None, sirovo=SIROVO, dijag=False):
    monkeypatch.setattr(transcribe, "IZMISLJOTINE_ZAPIS", [])
    monkeypatch.setattr(transcribe, "govor_vad", lambda audio, **kw: sirovo)
    m, log = _Model(odgovori), []
    out, stat = transcribe.popravi_izmisljotine(m, AUDIO, _w(words or REEL7), {"vad_filter": True},
                                                ispis=lambda *a, **k: log.append(a[0]), dijag=dijag)
    return out, stat, m, log


def _tekst(words):
    return " ".join(w["w"] for w in words)


def test_nadji_izmisljotine():
    w = _w(REEL7)
    assert [(_tekst(w[i:j + 1])) for i, j in transcribe.nadji_izmisljotine(w)] == ["Hvala što pratite kanal."]
    # rečenica završi na samoj frazi → bez nastavka; bez kraja rečenice u 2 riječi → samo fraza
    kraj = _w([("Hvala", 1, 1.3, .9), ("što", 1.3, 1.5, .9), ("pratite.", 1.5, 2, .9), ("Bok.", 2.1, 2.4, .9)])
    assert [(i, j) for i, j in transcribe.nadji_izmisljotine(kraj)] == [(0, 2)]
    dalje = _w([("hvala", 1, 1.3, .9), ("što", 1.3, 1.5, .9), ("pratite", 1.5, 2, .9), ("i", 2.1, 2.2, .9),
                ("vidimo", 2.2, 2.5, .9), ("se.", 2.5, 2.7, .9)])
    assert transcribe.nadji_izmisljotine(dalje) == [(0, 2)]
    # stanka prije „kanal." → nije ista rečenica
    stanka = _w([("Hvala", 1, 1.3, .9), ("što", 1.3, 1.5, .9), ("pratite", 1.5, 2, .9), ("Kanal.", 3, 3.4, .9)])
    assert transcribe.nadji_izmisljotine(stanka) == [(0, 2)]
    # obični tekst: ništa (i „hvala" sama nije izmišljotina)
    assert transcribe.nadji_izmisljotine(_w([("Hvala", 1, 1.3, .9), ("lijepo.", 1.3, 1.8, .9)])) == []


def test_bez_izmisljotine_nista(monkeypatch):
    words = [w for w in REEL7 if w[0] not in ("Hvala", "što", "pratite", "kanal.")]
    out, stat, m, log = _pokreni(monkeypatch, [], words=words)
    assert stat is None and m.pozivi == [] and _tekst(out) == _tekst(_w(words)) and log == []


def test_sigurne_nove_rijeci_zamijene(monkeypatch):
    # dio od kraja „od" (30,65) do kraja fraze + 0,25 s (32,71; „Mnogi" je tek na 33,14), ±0,25 s zvuka →
    # isječak 30,40–32,96 s
    novo = ([("dinosaure", 0.35, 0.9), ("jer", 0.9, 1.1), ("imaju", 1.1, 1.5), ("Mnogi", 2.0, 2.3)], -0.4)
    out, stat, m, log = _pokreni(monkeypatch, [novo])
    assert m.pozivi == [(2.56, False)]
    assert stat == {"nadeno": 1, "zamijenjeno": 1, "zadrzano": 0, "izbaceno": 0}
    # „Mnogi" na kraju isječka je početak sljedeće riječi → ne ulazi dvaput
    assert _tekst(out[:10]) == "kritike. Mnogi ih ne doživljavaju kao od dinosaure jer imaju"
    assert _tekst(out[10:13]) == "Mnogi ih ne"
    z = transcribe.IZMISLJOTINE_ZAPIS[0]
    assert z["odluka"] == "zamijenjeno" and z["tekst"] == "Hvala što pratite kanal." and z["od"] == 30.7
    assert [r[0] for r in z["rijeci"]] == ["dinosaure", "jer", "imaju"]
    assert log == ["Izmišljotine („Hvala što pratite kanal.“): 1 — 1 zamijenjeno."]


def test_opet_izmisljotina_i_nesigurne_rijeci_izbaci(monkeypatch):
    # pod frazom je odrezani govor (30,70–32,01 + početak ponovnog do 32,46 = 83 %), ali riječi nisu sigurne (0,72) → van
    for odgovor in (([("Hvala", 0.4, 1.0), ("što", 1.0, 1.2), ("pratite.", 1.2, 1.6)], -0.6),
                    ([("Dinozaure", 0.4, 1.0), ("jerima", 1.0, 1.4)], -0.9), ([], -0.3)):
        out, stat, m, log = _pokreni(monkeypatch, [odgovor])
        assert stat["izbaceno"] == 1, odgovor
        assert "Hvala" not in _tekst(out) and "kanal." not in _tekst(out) and len(out) == len(REEL7) - 4
        assert transcribe.IZMISLJOTINE_ZAPIS[0]["govora"] == 1.46


def test_bez_izmisljotine_plan_izbaci_pokusaj(monkeypatch):
    """S frazom find_retakes pokušaj ne vidi (#141: ostao u videu); bez nje ga izbaci (mjerenje paketa #141:
    reel7 8 → 9 / 10, WER zadržanog 12 → 8 %)."""
    words = _w(REEL7)
    assert not any(words[i]["s"] == 27.81 for i, _ in plan.find_retakes(words))
    out, *_ = _pokreni(monkeypatch, [([], -0.3)])
    r = plan.find_retakes(out)
    assert [(out[i]["s"], out[j]["s"]) for i, j in r][:1] == [(27.81, 33.14)]


def test_stvarno_izgovoreno_ostaje(monkeypatch):
    """Marko na kraju reela: „Hvala što pratite kanal." — pod frazom je govor, riječi sigurne, whisper i
    ponovno čuje isto → ostaje."""
    kraj = [("letjeti.", 37.74, 38.32, 1.0), ("Hvala", 39.0, 39.4, 0.97), ("što", 39.4, 39.6, 0.99),
            ("pratite", 39.6, 40.1, 0.98), ("kanal.", 40.1, 40.6, 0.95)]
    out, stat, m, log = _pokreni(monkeypatch, [([("Hvala", 0.3, 0.7), ("što", 0.7, 0.9), ("pratite", 0.9, 1.4),
                                                 ("kanal.", 1.4, 1.9)], -0.2)], words=kraj,
                                 sirovo=[(37.7, 38.4), (38.98, 40.55)])
    assert stat["zadrzano"] == 1 and _tekst(out) == _tekst(_w(kraj))
    assert "zadržano (izgovoreno)" in log[-1]
    # isto, ali u stanci (bez govora): izbaci
    out, stat, *_ = _pokreni(monkeypatch, [([("Hvala", 0.3, 0.7), ("što", 0.7, 0.9), ("pratite.", 0.9, 1.4)],
                                            -0.7)], words=kraj, sirovo=[(37.7, 38.4)])
    assert stat["izbaceno"] == 1 and _tekst(out) == "letjeti."


def test_dijagnoza_ispise_odluku(monkeypatch):
    out, stat, m, log = _pokreni(monkeypatch, [([], -0.3)], dijag=True)
    assert log[0].startswith("  [izmišljotina] 30.70–32.46 „Hvala što pratite kanal.“ (sigurnost riječi 0.72, "
                             "govora 1.46 s od 1.76) → ponovno „“ (sigurnost –) · izbačeno")


def test_obradi_dio_i_iskljuceno(monkeypatch):
    poziv = []
    monkeypatch.setattr(transcribe, "transkribiraj", lambda *a, **k: (_w(REEL7), NS(language="hr")))
    monkeypatch.setattr(transcribe, "popravi_izmisljotine",
                        lambda model, audio, words, opc, **k: (poziv.append(1) or words[:3], {}))
    monkeypatch.delenv("SHOFE_IZMISLJOTINE", raising=False)
    words, *_ = transcribe.obradi_dio(None, AUDIO, "serijski", 1, {}, None, 0.0, None, True)
    assert poziv == [1] and len(words) == 3
    monkeypatch.setenv("SHOFE_IZMISLJOTINE", "0")
    words, *_ = transcribe.obradi_dio(None, AUDIO, "serijski", 1, {}, None, 0.0, None, True)
    assert poziv == [1] and len(words) == len(REEL7)
    monkeypatch.delenv("SHOFE_IZMISLJOTINE")
    words, *_ = transcribe.obradi_dio(None, AUDIO, "serijski", 1, {}, None, 0.0, None, False)   # --bez-popravka
    assert poziv == [1]


def test_zapis_u_obradi_i_pomak():
    z = {"od": 1.0, "do": 2.0, "tekst": "Hvala što pratite.", "odluka": "zamijenjeno", "rijeci": [["a", 1.1, 1.3]]}
    pom = transcribe.pomakni_izmisljotine([z, dict(z, odluka="izbačeno", rijeci=[])], 300.0)
    assert pom[0]["od"] == 301.0 and pom[0]["rijeci"] == [["a", 301.1, 301.3]] and z["od"] == 1.0
    ob = {}
    transcribe.zapisi_izmisljotine(ob, pom)
    assert ob["izmisljotine"]["nadeno"] == 2 and ob["izmisljotine"]["zamijenjeno"] == 1
    assert ob["izmisljotine"]["izbaceno"] == 1 and ob["izmisljotine"]["zadrzano"] == 0
    ob = {}
    transcribe.zapisi_izmisljotine(ob, [])
    assert ob == {}
    json.dumps(pom, ensure_ascii=False)


def test_mjerenje_ocijeni_i_tablica():
    import mjerenje_pokusaja as mp
    ref = {"uzimanja": [
        {"s": 28.024, "e": 32.014, "misao": 3, "uloga": "pokusaj",
         "recenica": "Mnogi ih ne doživljavaju kao o dinosaure jer imaju perije i mogu letjeti."},
        {"s": 32.306, "e": 39.026, "misao": 3, "uloga": "zadrzi",
         "recenica": "Mnogi ih ne doživljavaju kao o dinosaure jer imaju perije i mogu letjeti."}]}
    popis = [{"od": 30.7, "do": 32.46, "tekst": "Hvala što pratite kanal.", "p": 0.72, "govora": 1.46,
              "culo": "dinosaure jer imaju", "sigurnost": -0.4, "odluka": "zamijenjeno",
              "rijeci": [["dinosaure", 30.75, 31.3], ["jer", 31.3, 31.5], ["imaju", 31.5, 31.9]]},
             {"od": 170.0, "do": 171.0, "tekst": "Hvala što pratite.", "p": 0.6, "govora": 0.0, "culo": "",
              "sigurnost": None, "odluka": "izbačeno", "rijeci": []}]
    o = mp.ocijeni_izmisljotine(popis, ref)
    assert o[0]["izreceno"] is False and o[0]["zamjena_stvarna"] is True and o[0]["misao"] == 3
    assert o[1]["izreceno"] is False and o[1]["uloga"] == "stanka" and "zamjena_stvarna" not in o[1]
    t = "\n".join(mp.tablica_izmisljotina([{"ime": "reel7", "izmisljotine": o}, {"ime": "reel1"}]))
    assert "Nađeno 2: izbačeno 1, zamijenjeno 1; stvarno izgovoreno (prema referenci) 0." in t
    assert "reel7 30.70–32.46 s (pokusaj/zadrzi misao 3): „Hvala što pratite kanal.“" in t
    assert "→ zamijenjeno → „dinosaure jer imaju“ (stvarno)" in t
    assert "Nijedna" in "\n".join(mp.tablica_izmisljotina([{"ime": "reel1"}]))


def test_workflow():
    y = (ROOT / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "SHOFE_IZMISLJOTINE: ${{ inputs.izmisljotine || '' }}" in y


LAZNI_FW = '''
from types import SimpleNamespace as NS


class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0, **kw):
        pass

    def transcribe(self, audio, **kw):
        dur = len(audio) / 16000
        if kw.get("vad_filter") is False:            # ponovno prepisivanje: whisper ondje ništa ne čuje
            return iter([]), NS(language="hr", duration=dur)
        rijeci = [("Prvo", .99), ("drugo", .99), ("Hvala", .6), ("što", .6), ("pratite", .7), ("kanal.", .7),
                  ("treće", .99), ("kraj.", .99)]
        w = [NS(word=" " + t, start=1.0 + k, end=2.0 + k, probability=p) for k, (t, p) in enumerate(rijeci)]
        return iter([NS(start=1.0, end=9.0, text="x", words=w, no_speech_prob=0.0, avg_logprob=-0.2)]), \\
            NS(language="hr", duration=dur)
'''

LAZNI_VAD = '''
class VadOptions:
    def __init__(self, **kw):
        self.kw = kw


def get_speech_timestamps(audio, opc=None, **kw):
    return [{"start": 16000, "end": 9 * 16000}]
'''


def test_transcribe_reel_izbaci_izmisljotinu(tmp_path):
    import os
    import subprocess
    import wave
    d = tmp_path / "lazni"
    (d / "faster_whisper").mkdir(parents=True)
    (d / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    (d / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    t = np.arange(10 * 16000) / 16000
    ton = (0.5 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")
    with wave.open(str(proj / "ton.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(ton.tobytes())
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(proj / "ton.wav"), "-c:a", "aac",
                    "-b:a", "64k", str(proj / "source.mp4")], check=True, timeout=120)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(d), os.environ.get("PYTHONPATH", "")]),
               PYTHONUTF8="1")
    for k in ("SHOFE_KRATKE_RUPE", "SHOFE_DIJAGNOZA", "SHOFE_RUPA_BAREM", "SHOFE_MOTOR", "SHOFE_IZMISLJOTINE"):
        env.pop(k, None)
    arg = [sys.executable, str(ROOT / "shofe-montaza" / "scripts" / "transcribe.py"), str(proj), "--motor",
           "whisper", "--nacin", "serijski", "--device", "cpu", "--bez-pripreme", "--niti", "2"]
    r = subprocess.run(arg, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert _tekst(tr["words"]) == "Prvo drugo treće kraj."
    izm = tr["obrada"]["izmisljotine"]
    assert izm["nadeno"] == izm["izbaceno"] == 1 and izm["popis"][0]["tekst"] == "Hvala što pratite kanal."
    assert "Izmišljotine („Hvala što pratite kanal.“): 1 — 1 izbačeno." in r.stdout
    env["SHOFE_IZMISLJOTINE"] = "0"
    r = subprocess.run(arg, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert "Hvala" in _tekst(tr["words"]) and "izmisljotine" not in tr["obrada"]
