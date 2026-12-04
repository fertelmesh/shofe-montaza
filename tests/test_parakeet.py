"""M7.5a: drugi motor transkripcije — Parakeet TDT 0.6B v3 kroz sherpa-onnx (parakeet.py, transcribe.py --motor).

Bez pravog modela (~490 MB): dijelovi govora, slaganje riječi iz tokena, skupine, skidanje modela iz lokalne
arhive i cijeli transcribe.py s lažnim sherpa_onnx i lažnim VAD-om. Pravi model radi u CI-ju
(mjerenje.yml → usporedba motora na pravom hrvatskom govoru iz FLEURS-a).
"""
import io
import json
import os
import subprocess
import sys
import tarfile
import wave
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_fleurs_govor as mfg  # noqa: E402
import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402


def test_dijelovi_govora_spaja_do_20_s_i_reze_u_tisini():
    govor = [(1.0, 4.0), (4.5, 9.0), (9.3, 15.0), (15.4, 22.0), (30.0, 31.0), (31.2, 55.0)]
    d = parakeet.dijelovi_govora(govor, 60.0)
    # 1–15 stane (14 s), 15,4–22 bi s početkom 1 bilo 21 s → novi dio; 30 je > 2 s od 22 → novi;
    # 31,2–55 (VAD ga inače reže) ostaje sam, ne spaja se s 30–31 jer bi bio 25 s
    assert [(round(a, 2), round(b, 2)) for a, b in d] == [(0.85, 15.15), (15.25, 22.15), (29.85, 31.1), (31.1, 55.15)]
    for (a, b), (c, _e) in zip(d, d[1:]):
        assert b <= c   # rub ne prelazi u susjedni dio
    assert parakeet.dijelovi_govora([], 10.0) == []
    assert parakeet.dijelovi_govora([(0.05, 3.0)], 3.05) == [(0.0, 3.05)]


def test_rijeci_iz_tokena():
    tokens = [" Dob", "ro", "došli", " u", " Kut", "inu", ",", " Mar", "ko", "."]
    t = [0.0, 0.24, 0.4, 0.8, 1.04, 1.2, 1.36, 1.6, 1.84, 2.0]
    d = [0.24, 0.16, 0.24, 0.16, 0.16, 0.16, 0.08, 0.24, 0.16, 0.08]
    lp = [-0.1] * 10
    w = parakeet.rijeci_iz_tokena(tokens, t, d, lp, pomak=10.0)
    assert [x["w"] for x in w] == ["Dobrodošli", "u", "Kutinu,", "Marko."]
    assert w[0]["s"] == 10.0 and w[0]["e"] == 10.64 and w[2]["s"] == 11.04 and w[2]["e"] == 11.44
    assert w[0]["p"] == round(float(np.exp(-0.1)), 2)
    # bez trajanja i vjerojatnosti (stariji sherpa-onnx): token traje jedan okvir kodera, p = None
    w = parakeet.rijeci_iz_tokena(["▁dan", "▁je"], [0.5, 1.0])
    assert w == [{"w": "dan", "s": 0.5, "e": 0.58, "p": None}, {"w": "je", "s": 1.0, "e": 1.08, "p": None}]
    # prvi token bez razmaka i prazan token
    assert [x["w"] for x in parakeet.rijeci_iz_tokena(["a", " ", "b"], [0, 0.1, 0.2])] == ["ab"]


class LazniRec:
    """Lažni OfflineRecognizer: svaki dio „čuje" jednu riječ s duljinom dijela; bilježi vrh zvuka i skupine."""

    def __init__(self):
        self.skupine, self.vrhovi = [], []

    def create_stream(self):
        st = NS(x=None, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "x", x)
        return st

    def decode_streams(self, streams):
        self.skupine.append(len(streams))
        for st in streams:
            self.vrhovi.append(float(np.abs(st.x).max()))
            n = len(st.x) / 16000
            st.result = NS(tokens=[" dio", f"{len(self.vrhovi)}"], timestamps=[0.1, 0.3], durations=[0.2, n - 0.4],
                           ys_log_probs=[0.0, 0.0])


def test_prepoznaj_skupine_pomak_i_glasnoca():
    audio = np.zeros(16000 * 30, np.float32)
    audio[16000 * 2:16000 * 4] = 0.01          # vrlo tih govor → izjednači se na 0,9
    audio[16000 * 10:16000 * 12] = 0.5
    rec = LazniRec()
    dijelovi = [(1.0, 5.0), (9.0, 13.0), (20.0, 21.0)]
    w = parakeet.prepoznaj(rec, audio, dijelovi, skupina=2, pomak=100.0)
    assert rec.skupine == [2, 1]
    assert rec.vrhovi[0] == pytest.approx(0.9, abs=1e-3) and rec.vrhovi[1] == pytest.approx(0.9, abs=1e-3)
    assert rec.vrhovi[2] == 0.0                  # tišina ostaje tišina (bez dijeljenja s nulom)
    assert [x["w"] for x in w] == ["dio1", "dio2", "dio3"]
    assert w[0]["s"] == 101.1 and w[0]["e"] == 104.9 and w[1]["s"] == 109.1 and w[2]["e"] == 120.9


def _tar_modela(put, s_readme=True):
    with tarfile.open(put, "w:bz2") as t:
        for ime in (*parakeet.DATOTEKE, "README.md", "test_wavs/en.wav"):
            if ime == "README.md" and not s_readme:
                continue
            b = f"lazni {ime}".encode()
            i = tarfile.TarInfo(f"{parakeet.TAR}/{ime}")
            i.size = len(b)
            t.addfile(i, io.BytesIO(b))


def test_ensure_model_iz_arhive(tmp_path, monkeypatch):
    izvor = tmp_path / "izvor.tar.bz2"
    _tar_modela(izvor)
    skinuto = []

    def lazno_skidanje(url, dest):
        skinuto.append(url)
        dest.write_bytes(izvor.read_bytes())

    monkeypatch.setattr(parakeet.govornici, "_download", lazno_skidanje)
    ispis = []
    m = parakeet.ensure_model(tmp_path / "modeli", ispis=lambda *a, **k: ispis.append(a[0]))
    assert m == tmp_path / "modeli" / parakeet.TAR
    assert sorted(p.name for p in m.iterdir()) == sorted([*parakeet.DATOTEKE, "README.md", "LICENCA.txt"])
    assert "CC BY 4.0" in (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert skinuto == [parakeet.URL] and not list((tmp_path / "modeli").glob("*.tar.bz2"))
    assert any("kontrolnu sumu" in x for x in ispis)          # lažna arhiva ≠ prava suma → samo upozorenje
    assert parakeet.ensure_model(tmp_path / "modeli") == m and len(skinuto) == 1   # drugi put bez skidanja


def _projekt(tmp_path, sekundi=12):
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=220:sample_rate=16000:duration={sekundi}",
                    "-c:a", "aac", "-b:a", "24k", str(proj / "source.mp4")], check=True)
    return proj


LAZNI_SHERPA = '''
import json, os
from types import SimpleNamespace as NS

class _Rec:
    def create_stream(self):
        st = NS(n=0, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "n", len(x))
        return st
    def decode_streams(self, streams):
        for st in streams:
            st.result = NS(tokens=[" Dobar", " dan", "."], timestamps=[0.2, 0.6, 0.9], durations=[0.3, 0.3, 0.08],
                           ys_log_probs=[-0.05, -0.05, -0.01])

class OfflineRecognizer:
    @staticmethod
    def from_transducer(**kw):
        json.dump(kw, open(os.environ["LAZNI_LOG"], "w", encoding="utf-8"))
        return _Rec()
'''

LAZNI_VAD = '''
class VadOptions:
    def __init__(self, **kw):
        import json, os
        json.dump(kw, open(os.environ["LAZNI_VAD_LOG"], "w", encoding="utf-8"))

def get_speech_timestamps(audio, opts=None, sampling_rate=16000):
    return [{"start": 1 * 16000, "end": 3 * 16000}, {"start": 4 * 16000, "end": 6 * 16000},
            {"start": 9 * 16000, "end": 11 * 16000}]
'''


def test_transcribe_motor_parakeet(tmp_path):
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    (lazni / "sherpa_onnx.py").write_text(LAZNI_SHERPA, encoding="utf-8")
    modeli = tmp_path / "modeli"
    (modeli / parakeet.TAR).mkdir(parents=True)
    for ime in parakeet.DATOTEKE:
        (modeli / parakeet.TAR / ime).write_text("x")
    proj = _projekt(tmp_path)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_LOG=str(tmp_path / "sherpa.json"),
               LAZNI_VAD_LOG=str(tmp_path / "vad.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--niti", "3", "--prompt", "Sunčani4M"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor parakeet-tdt-0.6b-v3 (pokus)" in r.stdout and "ne prima upit" in r.stdout
    kw = json.loads((tmp_path / "sherpa.json").read_text(encoding="utf-8"))
    assert kw["model_type"] == "nemo_transducer" and kw["num_threads"] == 3
    assert kw["encoder"].endswith("encoder.int8.onnx")
    assert json.loads((tmp_path / "vad.json").read_text(encoding="utf-8"))["max_speech_duration_s"] == 20.0
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t["model"] == "parakeet-tdt-0.6b-v3" and t["language"] == "hr"
    ob = t["obrada"]
    assert ob["motor"] == "parakeet" and ob["niti"] == 3 and ob["dijelova_modela"] == 2 and ob["brzina"]
    # dijelovi: 1–6 s (spojeno) i 9–11 s, rub 0,15 s → riječi u vremenu snimke
    assert [w["w"] for w in t["words"]] == ["Dobar", "dan.", "Dobar", "dan."]
    assert t["words"][0]["s"] == pytest.approx(0.85 + 0.2) and t["words"][2]["s"] == pytest.approx(8.85 + 0.2)
    assert t["words"][1]["e"] == pytest.approx(0.85 + 0.98)


def test_whisper_obrada_ima_motor():
    src = (SCRIPTS / "transcribe.py").read_text(encoding="utf-8")
    assert '"motor": "whisper"' in src and 'default="whisper"' in src


# ---------------------------------------------------------------- mjerenje: usporedba motora

def test_mjerenje_parakeet_samo_na_zahtjev_i_kao_upozorenje():
    assert "parakeet" not in mj.NACINI and mj.argumenti("parakeet") == ["--motor", "parakeet"]
    o = {"wer": 0.2, "wer_bez_kvacica": 0.15, "vremena": 0.97, "ispustene": 0.0, "brzina": 3.0, "sekundi": 200,
         "sat_min": 20, "skupina": 4, "niti": 4, "ram_gb": 2.0}
    pk = dict(o, wer=0.9, wer_bez_kvacica=0.88, vremena=0.6, ispustene=0.4, brzina=15.0, skupina=8)
    rez = {"model": "large-v3-turbo", "snimka_s": 600, "sustav": "Linux", "jezgri": 4,
           "nacini": {"skupno": o, "parakeet": pk}}
    rez["parakeet_prema_whisperu"] = mj.usporedba_motora(rez["nacini"])
    assert rez["parakeet_prema_whisperu"] == {"whisper": "skupno", "ubrzanje": 5.0, "wer_razlika": 0.7,
                                              "wer_bez_kvacica_razlika": 0.73}
    p = mj.presuda(rez)
    assert p["ok"] and len(p["upozorenja"]) == 3 and all(u.startswith("parakeet:") for u in p["upozorenja"])
    rez["presuda"] = p
    t = mj.tablica(rez)
    assert "| parakeet |" in t and "Parakeet prema whisperu (skupno): 5,0× brži, WER +70,0 bodova" in t
    assert mj.usporedba_motora({"skupno": o}) is None


# ---------------------------------------------------------------- FLEURS

def _wav(sekundi, f=200.0, float32=False):
    if float32:   # FLEURS: IEEE float (format 3), koji `wave` ne čita
        import struct
        x = (0.2 * np.sin(2 * np.pi * f * np.arange(int(sekundi * 16000)) / 16000)).astype("<f4").tobytes()
        fmt = struct.pack("<HHIIHH", 3, 1, 16000, 64000, 4, 32)
        return (b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(x)) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt))
                + fmt + b"data" + struct.pack("<I", len(x)) + x)
    b = io.BytesIO()
    x = (0.2 * np.sin(2 * np.pi * f * np.arange(int(sekundi * 16000)) / 16000) * 32767).astype(np.int16)
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(x.tobytes())
    return b.getvalue()


def test_fleurs_govor_iz_lokalnog_izvora(tmp_path):
    izvor = tmp_path / "izvor"
    izvor.mkdir()
    redci = [("1", "a1.wav", "Prva rečenica, s točkom.", "prva recenica", "x", 3.0, "MALE"),
             ("1", "a0.wav", "Prva rečenica, s točkom.", "prva recenica", "x", 3.0, "FEMALE"),  # isti id: uzme a0
             ("2", "b.wav", "Druga rečenica.", "druga", "x", 2.0, "FEMALE"),
             ("3", "c.wav", "Treća.", "treca", "x", 1.0, "MALE"),                     # prekratka (< 1,5 s)
             ("4", "d.wav", "Četvrta je ovdje.", "cetvrta", "x", 4.0, "OTHER")]
    tsv = "\n".join("\t".join([i, f, raw, norm, ch, str(int(s * 16000)), g]) for i, f, raw, norm, ch, s, g in redci)
    (izvor / "test.tsv").write_text(tsv + "\nloš redak\n", encoding="utf-8")
    with tarfile.open(izvor / "test.tar.gz", "w:gz") as t:
        for k, (_i, f, *_r, s, _g) in enumerate(redci):
            b = _wav(s, float32=k % 2 == 0)
            ti = tarfile.TarInfo(f"test/{f}")
            ti.size = len(b)
            t.addfile(ti, io.BytesIO(b))
    ref = mfg.napravi(tmp_path / "govor", minuta=10, izvor=izvor, sjeme=3)
    rec = ref["recenice"]
    assert sorted(r["t"] for r in rec) == ["Druga rečenica.", "Prva rečenica, s točkom.", "Četvrta je ovdje."]
    assert {r["t"]: r["govornik"] for r in rec} == {"Prva rečenica, s točkom.": 2, "Druga rečenica.": 2,
                                                    "Četvrta je ovdje.": 3}
    for r, slj in zip(rec, rec[1:]):
        assert 0.3 <= slj["s"] - r["e"] <= 1.2 + 1e-3
    trajanja = {r["t"]: round(r["e"] - r["s"], 2) for r in rec}
    assert trajanja == {"Prva rečenica, s točkom.": 3.0, "Druga rečenica.": 2.0, "Četvrta je ovdje.": 4.0}
    with wave.open(str(tmp_path / "govor" / "govor.wav")) as w:
        assert w.getframerate() == 16000 and abs(w.getnframes() / 16000 - ref["trajanje"]) < 1e-3
    assert ref["negovor"] == [] and "FLEURS" in ref["izvor"]
    # isto sjeme → isti redoslijed; kraće trajanje → manje rečenica
    assert mfg.napravi(tmp_path / "g2", minuta=10, izvor=izvor, sjeme=3)["recenice"] == rec
    assert len(mfg.napravi(tmp_path / "g3", minuta=0.03, izvor=izvor, sjeme=3)["recenice"]) == 1
    x = mfg.wav_u_niz(_wav(1.0, float32=True))
    assert len(x) == 16000 and abs(float(np.abs(x).max()) - 0.2) < 1e-3
    assert np.allclose(mfg.wav_u_niz(_wav(1.0)), x, atol=1e-3)
