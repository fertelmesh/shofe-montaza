"""M19.2b2: mjerni VAD u transcribe.py — SHOFE_VAD_ODSJECCI („savršeni VAD” iz zadanih odsječaka) i
SHOFE_VAD_ZVUK=ciscenje (Silero na očišćenom zvuku) — te `vad_odsjecci=referenca` u mjerenje_govornika.py asr."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import mjerenje_govornika as mg  # noqa: E402
import transcribe  # noqa: E402

SR = transcribe.SAMPLE_RATE


class Opc:
    def __init__(self, pad=400, stanka=300, najdulje=float("inf")):
        self.speech_pad_ms, self.min_silence_duration_ms, self.max_speech_duration_s = pad, stanka, najdulje


@pytest.fixture
def cist_vad(monkeypatch):
    """Bez mjernih prekidača; zamjena get_speech_timestamps se nakon testa vrati."""
    fwv = pytest.importorskip("faster_whisper.vad")
    import faster_whisper.transcribe as fwt
    for k in transcribe.MJERNI_PREKIDACI:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(fwv, "get_speech_timestamps", fwv.get_speech_timestamps)
    monkeypatch.setattr(fwt, "get_speech_timestamps", fwt.get_speech_timestamps)
    monkeypatch.setitem(transcribe._MJ_VAD, "izvorni", None)
    monkeypatch.setitem(transcribe._MJ_VAD, "pomaci", {})
    return fwv, fwt


def test_nacin_i_prekidaci(monkeypatch, cist_vad):
    assert transcribe.mjerni_vad_nacin() is None and transcribe.ukljuci_mjerni_vad() is None
    monkeypatch.setenv("SHOFE_VAD_ZVUK", "ciscenje")
    assert transcribe.mjerni_vad_nacin() == "ciscenje"
    assert transcribe.mjerni_prekidaci() == {"SHOFE_VAD_ZVUK": "ciscenje"}
    monkeypatch.setenv("SHOFE_VAD_ODSJECCI", "x.json")
    assert transcribe.mjerni_vad_nacin() == "odsjecci"
    monkeypatch.setenv("SHOFE_VAD_ZVUK", "nesto")
    monkeypatch.delenv("SHOFE_VAD_ODSJECCI")
    assert transcribe.mjerni_vad_nacin() is None


def test_odsjecci_kao_vad_rub_spajanje_pomak_rez():
    ods = [(1.0, 2.0), (2.5, 3.0), (10.0, 31.0)]
    # rub 0,4 s: 0,6–2,4 i 2,1–3,4 se preklope → jedan; 9,6–31,4
    v = transcribe.odsjecci_kao_vad(ods, 0.0, 60.0, Opc())
    assert [(x["start"] / SR, x["end"] / SR) for x in v] == [(0.6, 3.4), (9.6, 31.4)]
    # bez ruba, stanka 0,3 s: 2,0–2,5 je dulje od stanke → odvojeni
    v = transcribe.odsjecci_kao_vad(ods, 0.0, 60.0, Opc(pad=0))
    assert len(v) == 3 and v[0] == {"start": SR, "end": 2 * SR}
    # dio snimke od 9 s, duljine 5 s: samo treći odsječak, u vremenu dijela, odrezan na kraju dijela
    v = transcribe.odsjecci_kao_vad(ods, 9.0, 5.0, Opc(pad=0))
    assert [(x["start"] / SR, x["end"] / SR) for x in v] == [(1.0, 5.0)]
    # Parakeet: dulji od 20 s na jednake komade
    v = transcribe.odsjecci_kao_vad([(10.0, 52.0)], 0.0, 60.0, Opc(pad=0, najdulje=20))
    assert len(v) == 3 and all(abs((x["end"] - x["start"]) / SR - 14.0) < 1e-3 for x in v)


def test_ucitaj_odsjecke_oblici(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps([[3, 4], [1, 2], [5, 5]]), encoding="utf-8")
    assert transcribe.ucitaj_odsjecke_vad(p) == [(1.0, 2.0), (3.0, 4.0)]
    p.write_text(json.dumps({"odsjecci": [{"od": 1, "do": 2.5}]}), encoding="utf-8")
    assert transcribe.ucitaj_odsjecke_vad(p) == [(1.0, 2.5)]


def test_zadani_odsjecci_zamijene_vad_whispera_i_govor_vad(monkeypatch, tmp_path, cist_vad, capsys):
    fwv, fwt = cist_vad
    p = tmp_path / "v.json"
    p.write_text(json.dumps([[1.0, 2.0], [7.0, 8.0]]), encoding="utf-8")
    monkeypatch.setenv("SHOFE_VAD_ODSJECCI", str(p))
    assert transcribe.ukljuci_mjerni_vad() == "odsjecci"
    assert "zadani odsječci (2" in capsys.readouterr().out
    audio = np.zeros(10 * SR, np.float32)          # tišina: Silero ne bi našao ništa
    assert fwt.get_speech_timestamps is fwv.get_speech_timestamps
    v = fwt.get_speech_timestamps(audio, {"min_silence_duration_ms": 300})   # faster-whisper predaje dict
    assert [(x["start"] / SR, x["end"] / SR) for x in v] == [(0.6, 2.4), (6.6, 8.4)]
    # govor_vad (popravak rupa, dijelovi, Parakeet) bez ruba
    assert transcribe.govor_vad(audio, rub_ms=0) == [(1.0, 2.0), (7.0, 8.0)]
    # dio snimke od 5 s javi svoj početak
    dio = audio[5 * SR:]
    transcribe.mjerni_vad_pomak(dio, 5.0)
    assert transcribe.govor_vad(dio, rub_ms=0) == [(2.0, 3.0)]
    # drugi poziv ne gomila zamjene (izvorni ostaje Silero)
    izvorni = transcribe._MJ_VAD["izvorni"]
    transcribe.ukljuci_mjerni_vad()
    assert transcribe._MJ_VAD["izvorni"] is izvorni


def test_vad_na_ociscenom_zvuku(monkeypatch, cist_vad):
    fwv, fwt = cist_vad
    vidio = []

    def lazni_silero(audio, vad_options=None, sampling_rate=SR, **kw):
        vidio.append((audio, vad_options))
        return [{"start": 0, "end": SR}]

    monkeypatch.setattr(fwv, "get_speech_timestamps", lazni_silero)
    monkeypatch.setenv("SHOFE_VAD_ZVUK", "ciscenje")
    assert transcribe.ukljuci_mjerni_vad() == "ciscenje"
    rng = np.random.default_rng(1)
    audio = (rng.standard_normal(4 * SR) * 0.05).astype(np.float32)
    v = fwt.get_speech_timestamps(audio, {"threshold": 0.3})
    assert v == [{"start": 0, "end": SR}]
    a, opc = vidio[-1]
    assert a is not audio and len(a) == len(audio) and a.dtype == np.float32
    assert float(np.abs(a).mean()) < float(np.abs(audio).mean())      # stalna buka oduzeta
    assert opc.threshold == 0.3


def test_vad_iz_reference_i_mjeri_asr(tmp_path, monkeypatch):
    ref = [{"t": "So", "s": 0.0, "e": 0.4, "govornik": "A"}, {"t": "yes", "s": 0.3, "e": 0.8, "govornik": "B"},
           {"t": "um", "s": 2.0, "e": 2.3, "govornik": "B"}, {"t": "late", "s": 700.0, "e": 700.5, "govornik": "A"}]
    p = mg.vad_iz_reference(ref, tmp_path / "v.json", do_s=600)
    assert json.loads(p.read_text(encoding="utf-8")) == [[0.0, 0.8], [2.0, 2.3]]

    govor = tmp_path / "ami" / "EN2002a_buka10"
    govor.mkdir(parents=True)
    (govor / "referenca.json").write_text(json.dumps({"rijeci": ref}), encoding="utf-8")
    rad = tmp_path / "rad" / "EN2002a_buka10"
    rad.mkdir(parents=True)
    (rad / "govornici_auto.json").write_text(json.dumps({"odsjecci": [{"od": 0, "do": 3, "govornik": "G1"}]}),
                                             encoding="utf-8")
    pozivi = []

    def lazni_run(cmd, check=False, env=None, **kw):
        pozivi.append((cmd, env))
        if "transcribe.py" in str(cmd[1]):
            (Path(cmd[2]) / "transcript.json").write_text(json.dumps({"model": "x", "words": []}), encoding="utf-8")
        else:
            Path(cmd[-1]).write_bytes(b"")

        class R:
            returncode = 0
        return R()

    monkeypatch.setattr(mg.subprocess, "run", lazni_run)
    z = mg.mjeri_asr(govor, rad, minuta=10, nacin="vadref:vad_odsjecci=referenca")
    _, env = next((c, e) for c, e in pozivi if "transcribe.py" in str(c[1]))
    put = Path(env["SHOFE_VAD_ODSJECCI"])
    assert put.is_absolute() and put == (rad / "vad_referenca.json").resolve()
    assert json.loads(put.read_text(encoding="utf-8")) == [[0.0, 0.8], [2.0, 2.3]]
    assert z["varijanta"] == "vadref"


def test_prozori_do_30():
    assert transcribe.prozori_do_30([(0, 20), (40, 71)]) == [(0.0, 20.0), (40.0, 55.5), (55.5, 71.0)]
    assert transcribe.prozori_do_30([(5, 34.5)]) == [(5.0, 34.5)]
    p = transcribe.prozori_do_30([(0.0, 95.0)])
    assert len(p) == 4 and all(b - a <= transcribe.PROZOR_NAJVISE + 1e-6 for a, b in p) and p[-1][1] == 95.0


def test_mreza_whisper_dio_dulji_od_30s_ne_rusi(monkeypatch):
    """0.99.54: Parakeetov dio od 31 s u sigurnosnoj mreži srušio je skupni whisper (3100 > 3000 okvira)."""
    fw = pytest.importorskip("faster_whisper")
    vidio = {}

    class W:
        def __init__(self, word, start, end):
            self.word, self.start, self.end, self.probability = word, start, end, 0.9

    class S:
        def __init__(self, words):
            self.words = words

    class LazniBatched:
        def __init__(self, model):
            pass

        def transcribe(self, audio, batch_size=1, vad_filter=False, clip_timestamps=None, **kw):
            vidio["clip"] = clip_timestamps
            if any(c["end"] - c["start"] > 30.0 for c in clip_timestamps):
                raise ValueError("Invalid num_frames value (3100): expected at most 3000 frames")
            return iter([S([W(" a", c["start"] + 1, c["start"] + 1.5)]) for c in clip_timestamps]), None

    monkeypatch.setattr(fw, "BatchedInferencePipeline", LazniBatched)
    monkeypatch.setenv("SHOFE_ODJEK", "0")
    audio = np.zeros(80 * SR, np.float32)
    rez = transcribe.whisper_za_dijelove(object(), audio, [(0.0, 20.0), (30.0, 61.0)], {"language": "hr"}, 4)
    assert [round(c["end"] - c["start"], 2) for c in vidio["clip"]] == [20.0, 15.5, 15.5]
    assert len(rez[0]) == 1 and len(rez[1]) == 2          # riječi oba prozora vraćene svom dijelu


def test_skill_spominje_mjerni_vad():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_VAD_ODSJECCI" in s and "SHOFE_VAD_ZVUK" in s


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
