"""M7.1c: mjerenje transkripcije na dugoj snimci (tests/mjerenje_transkripcije.py) i dugi sintetski govor.

Pravi large-v3-turbo radi samo u CI-ju (.github/workflows/mjerenje.yml, tjedno). Ovdje: WER, vremena,
presuda, tablica i cijeli tijek s pravim transcribe.py i lažnim faster_whisperom koji „čuje" referencu.
"""
import json
import os
import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import make_dugi_govor as mdg  # noqa: E402
import mjerenje_transkripcije as mj  # noqa: E402

REC = [{"t": "Dobrodošli u novu epizodu podcasta Sunčani četiri M.", "s": 0.5, "e": 4.0, "govornik": 1},
       {"t": "Filter operite mlakom vodom.", "s": 5.0, "e": 7.0, "govornik": 2},
       {"t": "Marko redovito čisti filter od prašine u Kutini.", "s": 8.0, "e": 11.5, "govornik": 1}]


def _rijeci(recenice, kvari=None):
    """transcript words iz referenci: ravnomjerno po rečenici; kvari(i, riječ) → druga riječ ili None (ispusti)."""
    out = []
    i = 0
    for r in recenice:
        toks = r["t"].split()
        d = (r["e"] - r["s"]) / len(toks)
        for k, w in enumerate(toks):
            if kvari:
                w = kvari(i, w)
            i += 1
            if w:
                out.append({"w": w, "s": round(r["s"] + k * d, 3), "e": round(r["s"] + (k + 0.8) * d, 3), "p": 0.9})
    return out


def test_normaliziraj_i_wer():
    assert mj.normaliziraj("Sunčani četiri-M, Kutina!") == ["sunčani", "četiri", "m", "kutina"]
    assert mj.normaliziraj("Šđčćž", bez_kvacica=True) == ["sdccz"]
    assert mj.wer(["a", "b", "c", "d"], ["a", "b", "c", "d"]) == 0
    assert mj.wer(["a", "b", "c", "d"], ["a", "x", "c"]) == 0.5        # 1 zamjena + 1 brisanje
    assert mj.wer(["a", "b"], ["a", "b", "c", "d"]) == 1.0              # 2 umetanja na 2 riječi
    assert mj.wer([], []) == 0


def test_ocijeni_savrseno_i_pravopis():
    o = mj.ocijeni(REC, _rijeci(REC))
    assert o["wer"] == 0 and o["wer_bez_kvacica"] == 0 and o["vremena"] == 1.0
    assert o["rijeci_ref"] == o["rijeci"] == 20
    # č → c: pravopisna greška kvari WER, ali ne i WER bez kvačica
    o = mj.ocijeni(REC, _rijeci(REC, lambda i, w: w.replace("č", "c")))
    assert o["wer"] > 0.05 and o["wer_bez_kvacica"] == 0


def test_vremena_pomaknuta():
    w = _rijeci(REC)
    for x in w[-8:]:                     # zadnja rečenica 5 s prerano → izvan ±0,5 s
        x["s"] -= 5.0
    vr, n = mj.udio_vremena(REC, w)
    assert n == 20 and abs(vr - 12 / 20) < 1e-9


def _rez(wer_s, wer_b, brz_s=1.0, brz_b=2.0, vr=0.98, isp_s=0.0, isp_b=0.0):
    o = lambda wer, brz, isp: {"wer": wer, "wer_bez_kvacica": wer, "vremena": vr, "brzina": brz, "skupina": 1,  # noqa: E731
                               "niti": 4, "sekundi": 600 / brz, "sat_min": 60 / brz, "ram_gb": 2.1, "ispustene": isp}
    return {"model": "large-v3-turbo", "snimka_s": 600, "sustav": "Linux", "jezgri": 4,
            "nacini": {"serijski": o(wer_s, brz_s, isp_s), "skupno": o(wer_b, brz_b, isp_b)},
            "skupno_prema_serijskom": 0.02}


def test_presuda():
    p = mj.presuda(_rez(0.10, 0.11))
    assert p["ok"] and "ostaje zadano (brže" in p["preporuka"] and not p["upozorenja"]
    p = mj.presuda(_rez(0.50, 0.57))                       # unutar šuma espeaka (CI: ±4 boda)
    assert p["ok"]
    p = mj.presuda(_rez(0.10, 0.20))
    assert not p["ok"] and "zadano serijski" in p["preporuka"] and "skupno WER 20.0%" in p["razlozi"][0]
    p = mj.presuda(_rez(0.10, 0.10, brz_s=1.0, brz_b=1.05))
    assert p["ok"] and "ni brzinu ni točnost" in p["preporuka"]
    # CI 2026-11-30: skupno nije brže, ali serijski ispušta rečenice → upozorenje, skupno ostaje
    p = mj.presuda(_rez(0.54, 0.57, brz_s=4.6, brz_b=4.0, isp_s=0.08, isp_b=0.0))
    assert p["ok"] and "serijski ispušta" in p["preporuka"] and "serijski: ispušteno 8.0%" in p["upozorenja"][0]
    p = mj.presuda(_rez(0.5, 0.5, isp_b=0.12))             # zadani način za dugu snimku ispušta → crveno
    assert not p["ok"] and "skupno: ispušteno" in p["razlozi"][0] and "skupno ispušta" in p["preporuka"]
    p = mj.presuda(_rez(0.5, 0.5, isp_b=0.07))             # 5–10 %: samo upozorenje
    assert p["ok"] and "skupno: ispušteno 7.0%" in p["upozorenja"][0] and "skupno ispušta" in p["preporuka"]
    # M7.1d: serijski je zadan za reel → i on crveno iznad 10 %; usporedbe (staro ponašanje) samo upozorenje
    p = mj.presuda(_rez(0.5, 0.5, isp_s=0.12))
    assert not p["ok"] and "serijski: ispušteno 12.0%" in p["razlozi"][0]
    r = _rez(0.5, 0.5)
    r["nacini"]["serijski-bez-popravka"] = dict(r["nacini"]["serijski"], ispustene=0.12)
    p = mj.presuda(r)
    assert p["ok"] and "serijski-bez-popravka: ispušteno 12.0%" in p["upozorenja"][0]
    r = _rez(0.5, 0.5)
    r["nacini"]["skupno"]["izmisljene"] = {"glazba": 2, "šum vožnje": 2, "mrmljanje": 13}
    r["nacini"]["skupno-bez-popravka"] = dict(r["nacini"]["skupno"])
    p = mj.presuda(r)
    assert not p["ok"] and p["razlozi"] == ["skupno: 4 izmišljenih riječi u glazbi/šumu (> 3)"]
    r["nacini"]["skupno"]["izmisljene"] = {"glazba": 0, "šum vožnje": 0, "mrmljanje": 13}   # mrmljanje se ne broji
    assert mj.presuda(r)["ok"]
    p = mj.presuda(_rez(0.90, 0.90))
    assert not p["ok"] and len(p["razlozi"]) == 2
    p = mj.presuda(_rez(0.1, 0.1, vr=0.5))
    assert not p["ok"] and "vremena" in p["razlozi"][0]


def test_tablica():
    r = _rez(0.1234, 0.13, isp_s=0.0612)
    r["presuda"] = mj.presuda(r)
    t = mj.tablica(r)
    assert "| serijski | – | 1 | 4 | 600 s | 1,00× | 60 min | 12,3 % | 12,3 % | 6,1 % | – | – | – | – | 98,0 % | 2,1 GB |" in t
    r["nacini"]["serijski"].update(izmisljene={"glazba": 0, "mrmljanje": 2}, izmisljene_rijeci={"mrmljanje": "hvala vam"},
                                   dijagnoza={"preskoceni_prozori": 3, "ponovno_logprob": 4, "ponovno_ponavljanje": 1},
                                   popravak={"rupa": 2, "sekundi": 9.6, "rijeci": 21})
    t = mj.tablica(r)
    assert "| 6,1 % | 0 + 2 | 2 rupa, 10 s, +21 | 3 | 5 | 98,0 % |" in t
    assert "Izmišljeno (serijski, mrmljanje): _hvala vam_" in t
    assert "| skupno |" in t and "razlikuje u 2,0 %" in t and "**U redu.** Upozorenje: serijski: ispušteno" in t


def test_recenice_razlicite_bez_brojki():
    import random
    a = mdg.recenice(200, random.Random(7))
    assert a == mdg.recenice(200, random.Random(7)) and len(set(a)) == 200
    assert not any(ch.isdigit() for r in a for ch in r)
    assert all(r[0].isupper() and r.endswith(".") for r in a)


@pytest.mark.skipif(not (shutil.which("espeak-ng") or shutil.which("espeak")), reason="nema espeak-ng")
def test_dugi_govor_espeak(tmp_path):
    ref = mdg.napravi(tmp_path, minuta=0.5, sjeme=3)
    with wave.open(str(tmp_path / "govor.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    assert abs(len(x) / 16000 - ref["trajanje"]) < 0.05 and 50 <= ref["trajanje"] < 75   # 30 s govora + 24 s bez riječi
    rec, neg = ref["recenice"], ref["negovor"]
    assert len(rec) >= 4 and {r["govornik"] for r in rec} <= {1, 2}
    assert [n["vrsta"] for n in neg] == ["glazba", "šum vožnje", "mrmljanje"]
    assert [round(n["e"] - n["s"]) for n in neg] == [10, 8, 6]
    for a, b in zip(rec, rec[1:]):
        assert a["s"] < a["e"] <= b["s"] - 0.19
    for n in neg:   # dio bez riječi nikad ne preklapa rečenicu
        assert all(r["e"] <= n["s"] or r["s"] >= n["e"] for r in rec)
    # govor je glasan unutar rečenica, tišina (samo šum) između njih, osim gdje je umetnut dio bez riječi
    rms = lambda s, e: float(np.sqrt(np.mean(x[int(s * 16000):int(e * 16000)] ** 2)))  # noqa: E731
    assert all(rms(r["s"], r["e"]) > 0.03 for r in rec)
    assert all(rms(n["s"] + 0.5, n["e"] - 0.5) > 0.01 for n in neg)
    for a, b in zip(rec, rec[1:]):
        if not any(a["e"] <= n["s"] < b["s"] for n in neg):
            assert rms(a["e"] + 0.02, b["s"] - 0.02) < 0.005


def test_izmisljene():
    neg = [{"s": 10.0, "e": 20.0, "vrsta": "glazba"}, {"s": 30.0, "e": 36.0, "vrsta": "mrmljanje"}]
    w = [{"w": "a", "s": 9.5, "e": 10.2}, {"w": "hvala", "s": 12.0, "e": 12.5}, {"w": "b", "s": 19.8, "e": 20.4},
         {"w": "vam", "s": 33.0, "e": 33.4}, {"w": "c", "s": 40.0, "e": 40.5}]
    assert mj.izmisljene(neg, w) == {"glazba": ["hvala"], "mrmljanje": ["vam"]}   # rubovi ±0,3 s se ne broje
    assert mj.izmisljene([], w) == {}


LAZNI = '''
import json, logging, os
from types import SimpleNamespace as NS

def _segs(kvari, preskoci=True, samo=None, od=0.0):
    ref = json.load(open(os.environ["LAZNI_REF"], encoding="utf-8"))
    i = 0
    for n, r in enumerate(ref["recenice"]):
        if samo is not None and n != samo:
            i += len(r["t"].split())
            continue
        if preskoci and n == 1:   # kao whisper: prozor završi ranije, rečenica 1 nestane
            logging.getLogger("faster_whisper").debug("No speech threshold is met (%f > %f)", 0.7, 0.6)
            i += len(r["t"].split())
            continue
        r = dict(r, s=r["s"] - od, e=r["e"] - od)
        toks = r["t"].split()
        d = (r["e"] - r["s"]) / len(toks)
        ws = []
        for k, w in enumerate(toks):
            if kvari and i % 5 == 0:
                w = "krivo"
            i += 1
            ws.append(NS(word=" " + w, start=r["s"] + k * d, end=r["s"] + (k + 0.8) * d, probability=0.9))
        yield NS(start=r["s"], end=r["e"], text=r["t"], words=ws, no_speech_prob=0.1, avg_logprob=-0.3)

class WhisperModel:
    def __init__(self, *a, **kw):
        pass
    def transcribe(self, audio, **kw):
        if kw.get("vad_filter") is False:   # popravak rupe: isječak oko rečenice 1, od 0,25 s prije nje
            ref = json.load(open(os.environ["LAZNI_REF"], encoding="utf-8"))
            od = ref["recenice"][1]["s"] - 0.25
            return _segs(False, preskoci=False, samo=1, od=od), NS(language="hr", duration=len(audio) / 16000)
        logging.getLogger("faster_whisper").debug("Log probability threshold is not met with temperature 0.0")
        return _segs(False), NS(language="hr", duration=len(audio) / 16000)

class BatchedInferencePipeline:
    def __init__(self, model):
        pass
    def transcribe(self, audio, batch_size=8, **kw):
        return _segs(os.environ.get("LAZNI_KVARI") == "1"), NS(language="hr", duration=len(audio) / 16000)
'''

LAZNI_VAD = '''
import json, os

class VadOptions:
    def __init__(self, **kw):
        pass

def get_speech_timestamps(audio, opts=None, sampling_rate=16000):
    ref = json.load(open(os.environ["LAZNI_REF"], encoding="utf-8"))
    return [{"start": int(r["s"] * 16000), "end": int(r["e"] * 16000)} for r in ref["recenice"]]
'''


def _govor(d):
    d.mkdir()
    sr, n = 16000, 13 * 16000
    t = np.arange(n) / sr
    x = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16)
    with wave.open(str(d / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    (d / "referenca.json").write_text(json.dumps({"trajanje": 13.0, "recenice": REC}, ensure_ascii=False),
                                      encoding="utf-8")
    return d


@pytest.mark.parametrize("kvari", [False, True])
def test_cijeli_tijek_lazni_whisper(tmp_path, monkeypatch, kvari):
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text(LAZNI, encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(LAZNI_VAD, encoding="utf-8")
    govor = _govor(tmp_path / "govor")
    sazetak = tmp_path / "summary.md"
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]))
    monkeypatch.setenv("LAZNI_REF", str(govor / "referenca.json"))
    monkeypatch.setenv("LAZNI_KVARI", "1" if kvari else "0")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(sazetak))
    monkeypatch.setenv("PYTHONUTF8", "1")
    kod = mj.main([str(tmp_path / "rad"), "--govor", str(govor), "--model", "tiny"])
    rez = json.loads((tmp_path / "rad" / "mjerenje.json").read_text(encoding="utf-8"))
    s, b = rez["nacini"]["serijski"], rez["nacini"]["skupno"]
    assert s["wer"] == 0 and s["vremena"] == 1.0 and s["nacin_stvarno"] == "serijski"
    assert b["nacin_stvarno"] == "skupno" and b["skupina"] >= 2
    assert s["brzina"] and s["sat_min"] is not None and "ram_gb" in s   # vrh RAM-a: lažni proces živi prekratko
    assert (tmp_path / "rad" / "transcript_skupno.json").exists()
    # M7.1d: whisper baci rečenicu 1; bez popravka ostaje ispuštena, s popravkom se vrati (isto vrijeme)
    p = rez["nacini"]["serijski-bez-popravka"]
    assert p["dijagnoza"] == {"preskoceni_prozori": 1, "ponovno_logprob": 1, "ponovno_ponavljanje": 0}
    assert abs(p["ispustene"] - 1 / 3) < 1e-3 and p["popravak"] is None
    assert s["popravak"] == {"rupa": 1, "sekundi": 2.0, "rijeci": 4} and s["ispustene"] == 0
    assert abs(rez["nacini"]["skupno-bez-popravka"]["ispustene"] - 1 / 3) < 1e-3 and b["popravak"]["rijeci"] == 4
    assert b["skupina"] <= 4
    assert "Ispuštene rečenice (serijski-bez-popravka): 1" in sazetak.read_text(encoding="utf-8")
    assert "| serijski |" in sazetak.read_text(encoding="utf-8")
    if kvari:   # svaka 5. riječ kriva u skupnom; rečenica 1 dolazi iz popravka (ispravna) → 3/20 = 15 % > +8 bodova
        assert kod == 1 and not rez["presuda"]["ok"] and abs(b["wer"] - 3 / 20) < 1e-3
        assert abs(rez["skupno_prema_serijskom"] - 0.15) < 1e-3 and "zadano serijski" in rez["presuda"]["preporuka"]
    else:
        assert kod == 0 and rez["presuda"]["ok"] and b["wer"] == 0 and rez["skupno_prema_serijskom"] == 0
        assert "serijski-bez-popravka: ispušteno 33.3%" in rez["presuda"]["upozorenja"][0]
        assert s["ispustene"] == b["ispustene"] == 0
    # M7.4c: skupno s drugom bibliotekom (MKL ↔ oneDNN), procesor u naslovu tablice
    import procesor
    cpu = procesor.podaci()
    zad = procesor.zadana_biblioteka(cpu.get("proizvodjac"))
    d = rez["nacini"]["skupno-druga-biblioteka"]
    assert b["biblioteka"] == zad and d["biblioteka"] == procesor.druga(zad)
    assert rez["procesor"] == cpu["naziv"] and rez["druga_biblioteka"]["druga"] == procesor.druga(zad)
    tekst = sazetak.read_text(encoding="utf-8")
    assert cpu["naziv"] in tekst.splitlines()[0] and "Druga biblioteka: " in tekst


def test_po_recenicama_i_glasu():
    w = _rijeci(REC, lambda i, x: "krivo" if 8 <= i < 12 else x)   # cijela druga rečenica (glas 2) kriva
    rec = mj.po_recenicama(REC, w)
    assert [r["hyp"] for r in rec][0] == REC[0]["t"] and rec[1]["hyp"] == "krivo krivo krivo krivo"
    assert [r["wer"] for r in rec] == [0, 1.0, 0]
    o = mj.ocijeni(REC, w)
    assert o["wer_po_glasu"] == {"1": 0, "2": 1.0} and o["ispustene"] == 0   # krive riječi nisu ispuštena rečenica
    r = _rez(0.1, 0.1)
    r["nacini"]["serijski"].update(wer_po_glasu=o["wer_po_glasu"], recenice=rec)
    r["presuda"] = mj.presuda(r)
    t = mj.tablica(r)
    assert "glas 1 0,0 %, glas 2 100,0 %" in t and "[1, glas 2, 100,0 %] Filter operite mlakom vodom. → _krivo" in t


def test_gemm_iz_ispisa_i_argumenti():
    """M7.4c: što je CTranslate2 stvarno uzeo (ispis s CT2_VERBOSE=1) i argumenti druge biblioteke."""
    redci = ["[2026-12-03 22:00:00.000] [ctranslate2] [thread 1] [info] CPU: AuthenticAMD (SSE4.1=true, AVX=true, AVX2=true, AVX512=false)",
             "[2026-12-03 22:00:00.000] [ctranslate2] [thread 1] [info]  - GEMM_S16 backend: none (packed: false)",
             "[2026-12-03 22:00:00.000] [ctranslate2] [thread 1] [info]  - GEMM_S8 backend: DNNL (packed: false, u8s8 preferred: false)"]
    assert mj.gemm_iz_ispisa(redci) == "DNNL"
    assert mj.gemm_iz_ispisa(["nešto drugo"]) is None
    assert mj.argumenti("skupno-druga-biblioteka", {"proizvodjac": "AMD"})[-2:] == ["--biblioteka", "mkl"]
    assert mj.argumenti("skupno-druga-biblioteka", {"proizvodjac": "Intel"})[-2:] == ["--biblioteka", "onednn"]
    assert mj.argumenti("serijski", {"proizvodjac": "Intel"}) == ["--nacin", "serijski"]
