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
import make_lazni_tdt  # noqa: E402
import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402


def test_dijelovi_govora_spaja_do_20_s_i_reze_u_tisini():
    govor = [(1.0, 4.0), (4.5, 9.0), (9.3, 15.0), (15.4, 22.0), (30.0, 31.0), (31.2, 55.0)]
    d = parakeet.dijelovi_govora(govor, 60.0, najvise=20.0, rez="pohlepno")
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


def test_brojka_iza_slova_je_nova_rijec():
    """M7.5b3: Parakeet zna napisati „završio je11" — brojka bez razmaka iza slova ipak je nova riječ;
    brojka iza brojke ili točke i slova iza brojke („1990-ih", „11.") ostaju zajedno."""
    tokens = [" završio", " je", "11", " u", " 19", "90", "-ih", " i", " 11", ".", "000", ",", " MP", "3"]
    t = [i * 0.1 for i in range(len(tokens))]
    w = [x["w"] for x in parakeet.rijeci_iz_tokena(tokens, t)]
    assert w == ["završio", "je", "11", "u", "1990-ih", "i", "11.000,", "MP", "3"]
    x = parakeet.rijeci_iz_tokena(tokens, t)
    assert x[2]["s"] == 0.2 and x[1]["e"] == 0.18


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
            st.result = NS(tokens=[" dio", f"_{len(self.vrhovi)}"], timestamps=[0.1, 0.3], durations=[0.2, n - 0.4],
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
    assert [x["w"] for x in w] == ["dio_1", "dio_2", "dio_3"]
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


def test_transcribe_motor_parakeet_int8(tmp_path):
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
                        "--pk-kvant", "int8", "--niti", "3", "--prompt", "Sunčani4M"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor parakeet-tdt-0.6b-v3 (int8, pokus)" in r.stdout
    kw = json.loads((tmp_path / "sherpa.json").read_text(encoding="utf-8"))
    assert kw["model_type"] == "nemo_transducer" and kw["num_threads"] == 3
    assert kw["encoder"].endswith("encoder.int8.onnx")
    assert json.loads((tmp_path / "vad.json").read_text(encoding="utf-8"))["max_speech_duration_s"] == 30.0   # M7.5b4b
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8" and t["language"] == "hr"
    ob = t["obrada"]
    assert ob["motor"] == "parakeet" and ob["kvantizacija"] == "int8" and ob["niti"] == 3 and ob["dijelova_modela"] == 2 and ob["brzina"]
    assert ob["dijelova"] == 1 and ob["nastavljeno"] == 0 and not (proj / "_tmp").exists()   # kratko: bez nastavka
    # M7.5b4c2: --prompt = pojmovi za rječnik nakon transkripcije (ovdje nijedan nije u snimci)
    assert ob["rjecnik"]["izvor"] == "prompt" and ob["rjecnik"]["imena"] == 1 and ob["rjecnik"]["zamjena"] == 0
    # dijelovi: 1–6 s (spojeno) i 9–11 s, rub 0,15 s → riječi u vremenu snimke
    assert [w["w"] for w in t["words"]] == ["Dobar", "dan.", "Dobar", "dan."]
    assert t["words"][0]["s"] == pytest.approx(0.85 + 0.2) and t["words"][2]["s"] == pytest.approx(8.85 + 0.2)
    assert t["words"][1]["e"] == pytest.approx(0.85 + 0.98)


# ---------------------------------------------------------------- M7.5b4: fp32 kroz onnx-asr

def _lazni_fp32(mapa):
    pytest.importorskip("onnx")
    pytest.importorskip("onnx_asr")
    return make_lazni_tdt.napravi(mapa)


def test_onnx_asr_fp32_trajanja_tokena(tmp_path):
    """Pravi onnx-asr na sićušnom lažnom TDT modelu: OnnxAsrRec zapiše korak dekodera za svaki token, pa
    riječ traje do kraja zadnjeg tokena (ne samo jedan okvir); vremena u vremenu snimke."""
    mapa = _lazni_fp32(tmp_path / "m")
    rec = parakeet.ucitaj(mapa, 2, "fp32")
    assert isinstance(rec, parakeet.OnnxAsrRec)
    audio = np.random.default_rng(1).normal(0, 0.1, 16000 * 6).astype(np.float32)
    dijelovi = [(0.5, 3.0), (3.2, 6.0)]
    po = parakeet.prepoznaj_dijelove(rec, audio, dijelovi, pomak=10.0)
    assert len(po) == 2 and all(po)
    for (od, do), ws in zip(dijelovi, po):
        for w in ws:
            assert 10 + od - 1e-6 <= w["s"] < w["e"] <= 10 + do + 0.4 and w["p"] is not None
    # zadnji dio: broj koraka = broj tokena, a trajanja nisu sva jedan okvir
    st = rec.create_stream()
    st.accept_waveform(16000, audio[:16000 * 2])
    rec.decode_streams([st])
    r = st.result
    assert r.tokens and len(r.durations) == len(r.tokens) == len(r.timestamps) == len(r.ys_log_probs)
    assert any(d > parakeet.OKVIR for d in r.durations)


def test_onnx_asr_bez_koraka_ne_pada():
    """Ako onnx-asr promijeni dekoder (nema `_decode`), riječi i dalje izlaze, samo bez trajanja."""
    class Model:
        asr = object()

        def with_timestamps(self):
            return NS(recognize=lambda x, sample_rate: NS(tokens=[" dan", "11"], timestamps=[0.0, 0.4],
                                                          logprobs=[0.0, 0.0]))
    rec = parakeet.OnnxAsrRec(Model())
    w = parakeet.prepoznaj(rec, np.ones(16000, np.float32) * 0.1, [(0.0, 1.0)])
    assert [x["w"] for x in w] == ["dan", "11"] and w[0]["e"] == 0.08


def test_ensure_model_fp32(tmp_path):
    pozivi = []

    def skini(repo, revision, local_dir, allow_patterns):
        pozivi.append((repo, revision, sorted(allow_patterns)))
        d = Path(local_dir)
        (d / ".cache").mkdir(exist_ok=True)
        for f in [*parakeet.DATOTEKE_FP32, "README.md"]:
            (d / f).write_text("x")
    ispis = []
    m = parakeet.ensure_model_fp32(tmp_path / "modeli", ispis=lambda *a, **k: ispis.append(a[0]), skini=skini)
    assert m == tmp_path / "modeli" / parakeet.MAPA_FP32 == parakeet.mapa_modela(tmp_path / "modeli", "fp32")
    assert pozivi == [(parakeet.HF_REPO, parakeet.HF_REV, sorted([*parakeet.DATOTEKE_FP32, "README.md"]))]
    assert not (m / ".cache").exists() and not m.with_name(m.name + ".dio").exists()
    assert "CC BY 4.0" in (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert "2,6 GB" in ispis[0] and "0,6b" not in ispis[0]
    assert parakeet.ensure_model(tmp_path / "modeli", kvant="fp32", ispis=None) == m and len(pozivi) == 1
    assert parakeet.ime_modela("fp32") == "parakeet-tdt-0.6b-v3" and parakeet.ime_modela("int8").endswith("-int8")


def test_ensure_model_fp32_prekinuto_i_nepotpuno(tmp_path):
    def prekid(repo, revision, local_dir, allow_patterns):
        (Path(local_dir) / "encoder-model.onnx.data").write_text("pola")
        raise OSError("veza prekinuta")
    with pytest.raises(SystemExit):
        parakeet.ensure_model_fp32(tmp_path, ispis=lambda *a, **k: None, skini=prekid)
    dio = tmp_path / (parakeet.MAPA_FP32 + ".dio")
    assert (dio / "encoder-model.onnx.data").exists()          # ostaje za nastavak
    assert not (tmp_path / parakeet.MAPA_FP32).exists()
    ispis = []
    with pytest.raises(SystemExit):                            # skinuto, ali bez dekodera → greška, ne „gotovo"
        parakeet.ensure_model_fp32(tmp_path, ispis=lambda *a, **k: ispis.append(a[0]),
                                   skini=lambda *a, **k: None)
    assert "nastavljam" in ispis[0] and not (tmp_path / parakeet.MAPA_FP32).exists()



def test_ensure_model_fp32_zakucana_verzija_nestala(tmp_path):
    """2026-12-17: zakucani commit istupakov/parakeet-tdt-0.6b-v3-onnx više ne postoji (prepisana povijest) →
    skine se trenutna verzija istog izvoza i zapiše u LICENCA.txt; prekid veze i dalje ne skida „main”."""
    class RevisionNotFoundError(Exception):
        pass

    pozivi = []

    def skini(repo, revision, local_dir, allow_patterns):
        pozivi.append(revision)
        if revision == parakeet.HF_REV:
            raise RevisionNotFoundError("404 Client Error. Revision Not Found for url: …")
        for f in [*parakeet.DATOTEKE_FP32, "README.md"]:
            (Path(local_dir) / f).write_text("x")
    ispis = []
    m = parakeet.ensure_model_fp32(tmp_path, ispis=lambda *a, **k: ispis.append(a[0]), skini=skini)
    assert pozivi == [parakeet.HF_REV, parakeet.HF_REV_ZAMJENA == "main" and "main"]
    assert "više ne postoji" in ispis[1] and parakeet.model_na_disku(tmp_path, "fp32")
    assert "/tree/main" in (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert parakeet.nema_revizije(OSError("404 Client Error. Revision Not Found for url: x"))
    assert not parakeet.nema_revizije(OSError("veza prekinuta"))
    pozivi.clear()

    def prekid(repo, revision, local_dir, allow_patterns):
        pozivi.append(revision)
        raise OSError("veza prekinuta")
    with pytest.raises(SystemExit):
        parakeet.ensure_model_fp32(tmp_path / "drugi", ispis=lambda *a, **k: None, skini=prekid)
    assert pozivi == [parakeet.HF_REV]

def test_transcribe_motor_parakeet_fp32(tmp_path):
    """Cijeli transcribe.py --motor parakeet (zadano fp32) kroz pravi onnx-asr i lažni sićušni model."""
    modeli = tmp_path / "modeli"
    _lazni_fp32(modeli / parakeet.MAPA_FP32)
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    proj = _projekt(tmp_path)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_VAD_LOG=str(tmp_path / "vad.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--niti", "2"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor parakeet-tdt-0.6b-v3 (fp32, pokus)" in r.stdout
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t["model"] == "parakeet-tdt-0.6b-v3" and t["obrada"]["kvantizacija"] == "fp32"
    assert t["obrada"]["dijelova_modela"] == 2 and t["words"]
    assert all(0.85 - 1e-6 <= w["s"] < w["e"] <= 12 for w in t["words"])
    f = t["obrada"]["parakeet_faze"]       # M20.1c1
    assert f["dekoder_poziva"] > 0 and f["niti"] == 2 and f["dek_niti"] == 2 and f["cjevovod"] is False
    # brzina (dekoder s 1 niti, cjevovod): iste riječi
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--niti", "2", "--pk-dek-niti", "1", "--pk-cjevovod", "da"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    t2 = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert t2["words"] == t["words"]
    assert t2["obrada"]["parakeet_faze"]["dek_niti"] == 1 and t2["obrada"]["parakeet_faze"]["cjevovod"] is True


def test_whisper_obrada_ima_motor():
    src = (SCRIPTS / "transcribe.py").read_text(encoding="utf-8")
    # M7.5b4c3c2: zadano je `auto` (whisper za reel, Parakeet za epizodu — test_motor_auto.py)
    assert '"motor": "whisper"' in src and 'ap.add_argument("--motor", default="auto"' in src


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
    # M7.5b4c2b: tekst svih rečenica testa (i prekratke), svaka jednom — za lažne zamjene rječnika
    assert json.loads((tmp_path / "govor" / "tekstovi.json").read_text(encoding="utf-8")) == \
        ["Prva rečenica, s točkom.", "Druga rečenica.", "Treća.", "Četvrta je ovdje."]
    # isto sjeme → isti redoslijed; kraće trajanje → manje rečenica
    assert mfg.napravi(tmp_path / "g2", minuta=10, izvor=izvor, sjeme=3)["recenice"] == rec
    assert len(mfg.napravi(tmp_path / "g3", minuta=0.03, izvor=izvor, sjeme=3)["recenice"]) == 1
    x = mfg.wav_u_niz(_wav(1.0, float32=True))
    assert len(x) == 16000 and abs(float(np.abs(x).max()) - 0.2) < 1e-3
    assert np.allclose(mfg.wav_u_niz(_wav(1.0)), x, atol=1e-3)


def test_mjerenje_pravilo_za_zadano():
    """M7.5b4: Parakeet fp32 postaje zadan tek uz ≤ 2 boda WER-a, ≥ 2× brzinu i RAM ≤ 4 GB."""
    assert mj.argumenti("parakeet-int8") == ["--motor", "parakeet", "--pk-kvant", "int8"]
    assert "parakeet-int8" in mj.POKUSI and "parakeet-int8" not in mj.NACINI
    wh = {"wer": 0.149, "wer_bez_kvacica": 0.12, "brzina": 3.0, "ram_gb": 3.2}
    dobar = {"wer": 0.162, "wer_bez_kvacica": 0.13, "brzina": 9.0, "ram_gb": 3.5}
    pz = mj.pravilo_zadano({"skupno": wh, "parakeet": dobar})
    assert pz["ok"] and pz["ubrzanje"] == 3.0 and pz["razlozi"] == []
    los = dict(dobar, wer=0.18, brzina=5.0, ram_gb=6.5)
    pz = mj.pravilo_zadano({"skupno": wh, "parakeet": los})
    assert not pz["ok"] and len(pz["razlozi"]) == 3 and pz["razlozi"][0] == "WER +3,1 bodova > 2"
    assert mj.pravilo_zadano({"skupno": wh}) is None
    rez = {"model": "large-v3-turbo", "snimka_s": 600, "sustav": "Linux", "jezgri": 4,
           "nacini": {"skupno": dict(wh, vremena=0.97, sekundi=200, sat_min=20, skupina=4, niti=4),
                      "parakeet": dict(dobar, vremena=0.97, sekundi=66, sat_min=7, skupina=1, niti=4)},
           "pravilo_zadano": mj.pravilo_zadano({"skupno": wh, "parakeet": dobar})}
    rez["presuda"] = mj.presuda(rez)
    assert "Pravilo za zadano (M7.5b4, parakeet): ispunjeno na ovom sustavu" in mj.tablica(rez)


def test_onnx_asr_cjevovod_i_dek_niti_isti_tekst(tmp_path):
    """M20.1c1: koder sljedećeg dijela u drugoj niti i dekoder s jednom niti daju posve iste riječi kao
    serijski put kroz model.recognize; mjere (značajke, koder, dekoder, pozivi) se zapišu, napredak po dijelu."""
    mapa = _lazni_fp32(tmp_path / "m")
    audio = np.random.default_rng(3).normal(0, 0.1, 16000 * 12).astype(np.float32)
    dijelovi = [(0.2, 2.5), (2.7, 6.0), (6.1, 8.0), (8.3, 11.9)]
    serijski = parakeet.ucitaj(mapa, 2, "fp32")
    assert serijski.cjevovod is False and serijski.dek_niti == 2
    a = parakeet.prepoznaj_dijelove(serijski, audio, dijelovi, pomak=5.0)
    javljeno = []
    cijev = parakeet.ucitaj(mapa, 2, "fp32", dek_niti=1, cjevovod=True)
    assert cijev.cjevovod is True and cijev.dek_niti == 1
    b = parakeet.prepoznaj_dijelove(cijev, audio, dijelovi, pomak=5.0, tijek=NS(javi=javljeno.append))
    assert a == b and all(a)
    assert javljeno == [5.0 + do for _od, do in dijelovi]
    for rec in (serijski, cijev):
        m = parakeet.mjere(rec)
        assert m["dekoder_poziva"] > 0 and m["koder_s"] >= 0 and m["znacajke_s"] >= 0
    assert parakeet.mjere(cijev)["cjevovod"] is True and parakeet.mjere(cijev)["dek_niti"] == 1
    # jedan dio: cjevovod se ne pali, rezultat isti
    assert parakeet.prepoznaj_dijelove(cijev, audio, dijelovi[:1]) == parakeet.prepoznaj_dijelove(
        serijski, audio, dijelovi[:1])


def test_mjere_samo_za_onnx_asr():
    assert parakeet.mjere(None) is None and parakeet.mjere(object()) is None


def test_mjerenje_brzina_parakeeta_tablica():
    """M20.1c1: mjerenje uspoređuje varijante samo za brzinu s „parakeet” na istom stroju i provjeri isti tekst."""
    assert all(k in mj.POKUSI and k not in mj.NACINI for k in mj.BRZINA_PK)
    assert mj.argumenti("parakeet-cjevovod") == ["--motor", "parakeet", "--pk-dek-niti", "1", "--pk-cjevovod", "da"]
    f = {"znacajke_s": 2.0, "koder_s": 90.0, "dekoder_s": 20.0, "dekoder_poziva": 10000, "niti": 4, "dek_niti": 4,
         "cjevovod": False, "parakeet_s": 115.0}
    nac = {"parakeet": {"parakeet_faze": f},
           "parakeet-dek1": {"parakeet_faze": dict(f, dekoder_s=10.0, dek_niti=1, parakeet_s=105.0)},
           "parakeet-cjevovod": {"parakeet_faze": dict(f, dekoder_s=11.0, dek_niti=1, cjevovod=True,
                                                       parakeet_s=92.0)}}
    w = [{"w": "dobar", "s": 0.0}, {"w": "dan", "s": 0.5}]
    bp = mj.brzina_parakeeta(nac, {"parakeet": w, "parakeet-dek1": w, "parakeet-cjevovod": w[:1]})
    assert [r["nacin"] for r in bp] == ["parakeet", "parakeet-dek1", "parakeet-cjevovod"]
    assert bp[0]["ms_po_pozivu"] == 2.0 and bp[0]["isti_tekst"] is None
    assert bp[1]["ubrzanje"] == 1.095 and bp[1]["isti_tekst"] is True and bp[2]["isti_tekst"] is False
    t = "\n".join(mj.tablica_brzine_parakeeta({"brzina_parakeeta": bp}))
    assert "| parakeet-cjevovod | 4 (1) | da | 92 s |" in t and "**ne**" in t and "1,25×" in t
    assert mj.brzina_parakeeta({"skupno": {}}, {}) is None


def test_niti_parakeeta_fizicke_jezgre():
    """M20.1c2: Parakeet fp32 = fizičke jezgre bez donje granice 4 (CI 4 vCPU: 2 niti 1,1–1,5× brže od 4)."""
    import procesor
    assert procesor.niti_parakeeta(4, 2) == 2          # CI: 4 vCPU = 2 fizičke
    assert procesor.niti_parakeeta(4, 4) == 4          # 4 jezgre bez hyper-threadinga: kao prije
    assert procesor.niti_parakeeta(12, 6) == 6 == procesor.broj_niti(12)   # laptop 6/12: isto kao prije
    assert procesor.niti_parakeeta(4, None) == 2 and procesor.niti_parakeeta(1, None) == 1
    assert procesor.niti_parakeeta(8, 16) == 4         # besmislen podatak → logičke // 2
    cpuinfo = "".join(f"processor\t: {i}\nphysical id\t: 0\ncore id\t\t: {i // 2}\n\n" for i in range(4))
    assert procesor._jezgre_linux(cpuinfo) == 2
    assert procesor._jezgre_linux("processor : 0\n\nprocessor : 1\n") is None
    f = procesor.fizicke_jezgre()
    assert f is None or 1 <= f <= (os.cpu_count() or 1)
    sys.path.insert(0, str(SCRIPTS))
    import transcribe
    assert transcribe.niti_parakeeta(NS(niti=3, pk_kvant="fp32")) == 3
    assert transcribe.niti_parakeeta(NS(niti=None, pk_kvant="int8")) == transcribe.broj_niti()
    assert transcribe.niti_parakeeta(NS(niti=None, pk_kvant="fp32")) == procesor.niti_parakeeta()
