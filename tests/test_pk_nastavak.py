"""M7.5b4c1: Parakeet na dugoj snimci u ~5-min dijelovima, spremanje usput i nastavak nakon prekida (kao whisper, M7.2).

Lažni sherpa-onnx (int8 put, bez modela) broji pozive prepoznavanja i zna „pasti" na N-tom: tvrdo (os._exit, kao kad
laptop zaspi ili Claude prekine naredbu) ili Ctrl+C. Lažni VAD daje govor od 9 s svakih 10 s cijele snimke.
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

import parakeet  # noqa: E402
import transcribe  # noqa: E402

LAZNI_SHERPA = '''
import json, os
from types import SimpleNamespace as NS

def _broji(ime):
    p = os.environ["LAZNI_LOG"]
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    d[ime] = d.get(ime, 0) + 1
    json.dump(d, open(p, "w", encoding="utf-8"))
    return d[ime]

class _Rec:
    def create_stream(self):
        st = NS(n=0, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "n", len(x))
        return st
    def decode_streams(self, streams):
        n = _broji("prepoznavanje")
        if os.environ.get("LAZNI_PADNI") == str(n):
            os._exit(3)
        if os.environ.get("LAZNI_CTRLC") == str(n):
            raise KeyboardInterrupt
        for st in streams:
            st.result = NS(tokens=[" Dobar", " dan", "."], timestamps=[0.2, 0.6, 0.9], durations=[0.3, 0.3, 0.08],
                           ys_log_probs=[-0.05, -0.05, -0.01])

class OfflineRecognizer:
    @staticmethod
    def from_transducer(**kw):
        _broji("ucitavanje")
        return _Rec()
'''

LAZNI_VAD = '''
import json, os

class VadOptions:
    def __init__(self, **kw):
        self.kw = kw

def get_speech_timestamps(audio, opts=None, sampling_rate=16000):
    p = os.environ["LAZNI_LOG"]
    d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    d["vad"] = d.get("vad", 0) + 1
    json.dump(d, open(p, "w", encoding="utf-8"))
    dur = len(audio) / 16000
    return [{"start": int(t * 16000), "end": int((t + 9) * 16000)} for t in range(0, int(dur) - 9, 10)]
'''


@pytest.fixture(scope="module")
def lazni(tmp_path_factory):
    d = tmp_path_factory.mktemp("lazni_pk_nastavak")
    (d / "faster_whisper").mkdir()
    (d / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (d / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    (d / "sherpa_onnx.py").write_text(LAZNI_SHERPA, encoding="utf-8")
    m = d / "modeli" / parakeet.TAR
    m.mkdir(parents=True)
    for ime in parakeet.DATOTEKE:
        (m / ime).write_text("x")
    return d


@pytest.fixture(scope="module")
def zvuk(tmp_path_factory):
    """20 min zvuka (4 dijela po 5 min), napravljen jednom i kopiran u svaki projekt."""
    f = tmp_path_factory.mktemp("pk_zvuk") / "source.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=1200",
                    "-c:a", "aac", "-b:a", "16k", str(f)], check=True)
    return f


def _projekt(tmp_path, zvuk, ime):
    proj = tmp_path / ime
    proj.mkdir()
    shutil.copy2(zvuk, proj / "source.mp4")
    return proj


def _pokreni(lazni, proj, *args, padni=None, ctrlc=None):
    log = proj / "lazni.json"
    log.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(lazni / "modeli"), LAZNI_LOG=str(log), PYTHONUTF8="1",
               LAZNI_PADNI=str(padni or ""), LAZNI_CTRLC=str(ctrlc or ""))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--pk-kvant", "int8", "--niti", "2", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    broj = json.loads(log.read_text(encoding="utf-8")) if log.exists() else {}
    return r, broj


def _tr(proj):
    return json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def _po_dijelu(ob):
    """Koliko dijelova modela (poziva prepoznavanja) ima svaki ~5-min dio."""
    gr = transcribe.podijeli(ob["trajanje_snimke"], [(t, t + 9.0) for t in range(0, 1191, 10)])
    return [sum(1 for d in ob["dijelovi_modela_popis"] if a <= d[0] < b) for a, b in gr]


def test_otisak_parakeeta():
    """Spremljeni dijelovi vrijede samo za isti motor, kvantizaciju i pripremu dijelova (ne za whisper)."""
    import argparse
    src = Path(__file__)
    a = argparse.Namespace(pk_dio=30.0, pk_rub=0.15, pk_rez="tisina", pk_bez_glasnoce=False)
    o32 = transcribe.otisak_posla(src, parakeet.ime_modela("fp32"), None, None, False, 1200,
                                  dodatno=transcribe.postavke_parakeeta(a))
    o8 = transcribe.otisak_posla(src, parakeet.ime_modela("int8"), None, None, False, 1200,
                                 dodatno=transcribe.postavke_parakeeta(a))
    wh = transcribe.otisak_posla(src, "large-v3-turbo", "hr", "Sunčani4M", True, 1200)
    assert o32 != o8 and o32 != wh and o32["motor"] == "parakeet" and "motor" not in wh
    for k, v in {"pk_dio": 20.0, "pk_rub": 0.5, "pk_rez": "pohlepno", "pk_bez_glasnoce": True}.items():
        b = argparse.Namespace(**dict(vars(a), **{k: v}))
        assert transcribe.otisak_posla(src, parakeet.ime_modela("fp32"), None, None, False, 1200,
                                       dodatno=transcribe.postavke_parakeeta(b)) != o32, k


def test_pk_duga_snimka_u_dijelovima_pa_nastavak(lazni, zvuk, tmp_path):
    # bez prekida: 4 dijela, model učitan jednom, VAD jednom, mapa nastavka obrisana na kraju
    cijela = _projekt(tmp_path, zvuk, "cijela")
    r, broj = _pokreni(lazni, cijela)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "u 4 dijelova od ~5 min" in r.stdout
    t = _tr(cijela)
    ob = t["obrada"]
    assert ob["motor"] == "parakeet" and ob["dijelova"] == 4 and ob["nastavljeno"] == 0
    assert broj == {"vad": 1, "ucitavanje": 1, "prepoznavanje": ob["dijelova_modela"]}
    assert not (cijela / "_tmp" / "transkript").exists()
    po = _po_dijelu(ob)
    assert len(po) == 4 and all(po) and sum(po) == ob["dijelova_modela"]
    # svaki govor od 9 s ima svoje riječi, u vremenu cijele snimke, redom i bez preklapanja
    w = t["words"]
    assert len(w) == 2 * ob["dijelova_modela"] and w[-1]["e"] <= 1200
    assert all(x["s"] < x["e"] <= y["s"] for x, y in zip(w, w[1:]))
    assert all(d[1] - d[0] <= 30.0 + 2 * parakeet.RUB + 1e-6 for d in ob["dijelovi_modela_popis"])

    # tvrdi prekid usred trećeg dijela: prva dva su spremljena
    proj = _projekt(tmp_path, zvuk, "prekid")
    k = po[0] + po[1] + 2
    r, broj = _pokreni(lazni, proj, padni=k)
    assert r.returncode == 3 and not (proj / "transcript.json").exists()
    mapa = proj / "_tmp" / "transkript"
    assert sorted(p.name for p in mapa.iterdir()) == ["dio_000.json", "dio_001.json", "stanje.json"]

    # ista naredba nastavlja: samo dijelovi 3 i 4, bez novog VAD-a; rezultat isti kao bez prekida
    r, broj = _pokreni(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Nastavljam prekinutu transkripciju: gotovo 2 od 4 dijelova" in r.stdout
    assert "2 od 4 dijelova iz prekinutog pokretanja" in r.stdout
    assert broj == {"ucitavanje": 1, "prepoznavanje": po[2] + po[3]}
    t2 = _tr(proj)
    assert t2["words"] == t["words"]
    assert t2["obrada"]["dijelovi_modela_popis"] == ob["dijelovi_modela_popis"]
    assert t2["obrada"]["nastavljeno"] == 2 and t2["obrada"]["dijelova_modela"] == ob["dijelova_modela"]
    assert not mapa.exists()


def test_pk_ctrlc_druge_postavke_i_ispocetka(lazni, zvuk, tmp_path):
    proj = _projekt(tmp_path, zvuk, "ctrlc")
    r, _ = _pokreni(lazni, proj)
    po = _po_dijelu(_tr(proj)["obrada"])
    (proj / "transcript.json").unlink()

    r, _ = _pokreni(lazni, proj, ctrlc=po[0] + 1)
    assert r.returncode == 130 and "Prekinuto. Spremljeno 1 od 4 dijelova" in r.stdout
    mapa = proj / "_tmp" / "transkript"
    assert (mapa / "dio_000.json").exists() and not (mapa / "dio_001.json").exists()

    # druga priprema dijelova (--pk-dio 20) → spremljeno ne vrijedi, kreće ispočetka
    r, broj = _pokreni(lazni, proj, "--pk-dio", "20", ctrlc=1)
    assert r.returncode == 130 and "druge snimke ili postavki" in r.stdout and broj["vad"] == 1
    assert not (mapa / "dio_000.json").exists()

    # spremi prvi dio s --pk-dio 20, pa --ispocetka sve briše
    r, _ = _pokreni(lazni, proj, "--pk-dio", "20", ctrlc=2 * po[0])   # s 20 s ima ~1,5× više dijelova modela
    assert r.returncode == 130 and (mapa / "dio_000.json").exists()
    r, broj = _pokreni(lazni, proj, "--pk-dio", "20", "--ispocetka")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Spremljeni dijelovi obrisani (--ispocetka)" in r.stdout and "Nastavljam" not in r.stdout
    ob = _tr(proj)["obrada"]
    assert ob["nastavljeno"] == 0 and ob["dio_najvise"] == 20.0 and broj["vad"] == 1
    assert broj["prepoznavanje"] == ob["dijelova_modela"] and not mapa.exists()


def test_pk_ne_uzima_dijelove_whispera(lazni, zvuk, tmp_path):
    """Mapa nastavka prekinute whisper transkripcije iste snimke: Parakeet je ne uzima (drugi otisak)."""
    proj = _projekt(tmp_path, zvuk, "whisper")
    mapa = proj / "_tmp" / "transkript"
    mapa.mkdir(parents=True)
    otisak = transcribe.otisak_posla(proj / "source.mp4", "large-v3-turbo", "hr", "x", True, 1200.0)
    transcribe.spremi_atomski(mapa / "stanje.json", {"otisak": otisak, "dijelova": [[0.0, 300.0], [300.0, 1200.0]],
                                                     "dijelovi": [[0.0, 300.0], [300.0, 1200.0]], "govor": []})
    transcribe.spremi_atomski(mapa / "dio_000.json", {"od": 0.0, "do": 300.0, "words": [{"w": "whisper", "s": 1,
                                                                                         "e": 2, "p": 1}]})
    r, broj = _pokreni(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "druge snimke ili postavki" in r.stdout and broj["vad"] == 1
    t = _tr(proj)
    assert t["obrada"]["nastavljeno"] == 0 and all(w["w"] != "whisper" for w in t["words"])
