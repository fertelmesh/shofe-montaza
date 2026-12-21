"""M10.1d: rupa iza ponovno prepisanog dijela (#131). Preduga riječ pokriva ponovljeni dio, pa ga popravak rupa
(koji ide prije) ne vidi. Whisper taj dio prepiše ponovno i opet zapiše samo prvo čitanje — pravo ponovno
uzimanje ostane bez riječi i plan.py ga izreže kao stanku, a pokušaj ostane. Zato se u zamijenjenim dijelovima još
jednom traže rupe. I: susjedne preduge riječi idu u jedan dio (inače „Pamela Pamela Ferguson Ferguson").

Lažni model (bez whispera); pravi whisper na pravom govoru mjeri `pokusaji.yml`.
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import transcribe  # noqa: E402

TIHO = {"ispis": lambda *a, **k: None}
OPCIJE = {"language": "hr", "word_timestamps": True, "vad_filter": True, "vad_parameters": {"x": 1},
          "condition_on_previous_text": False, "initial_prompt": None, "beam_size": 5}


def _bez_popisa(stat):
    """Brojke popravka bez popisa odluka (M25.3b)."""
    return {k: v for k, v in stat.items() if k != "popis"}


def _w(w, s, e, p=0.9):
    return {"w": w, "s": s, "e": e, "p": p}


class _Model:
    """Vraća zadane riječi (u vremenu isječka) redom i bilježi (početak isječka nije poznat → trajanje)."""

    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append((round(len(audio) / 16000, 2), kw))
        rijeci = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=0.02, avg_logprob=-0.2, compression_ratio=1.5)]), \
            NS(language="hr")


# #131, reel2 misao 9: prvi pokušaj zapisan, a „grafikonom, | Izložba(125,3–141,1 s) | je još uočljivije" —
# preduga riječ preko drugog pokušaja (126,2–134,7) i pravog ponovnog uzimanja (135,1–145,4)
PRIJE = [_w("svjetlucavim", 122.9, 123.7), _w("grafikonom,", 124.6, 125.3), _w("Izložba", 125.3, 141.1),
         _w("je", 141.1, 141.24), _w("još", 141.24, 141.46), _w("uočljivije", 141.46, 142.0)]
GOVOR = [(122.7, 125.9), (126.2, 134.8), (135.1, 142.2)]          # VAD (zadnja riječ ovdje 142,0)
AUDIO = np.zeros(150 * 16000, np.float32)
# ponovno prepisivanje dijela 125,3–141,1 (isječak od 125,05): opet samo drugi pokušaj, pa ništa
DRUGI_POKUSAJ = [("Izložba", 1.2, 1.9), ("zgrada", 1.9, 2.5), ("koje", 2.5, 2.9), ("čine", 2.9, 3.2),
                 ("panoramu", 3.2, 3.9), ("Hongkonga", 3.9, 4.6), ("usporediva", 4.6, 5.8), ("je", 5.8, 5.95),
                 ("sa", 5.95, 6.1), ("svjetlucavim", 6.1, 6.9), ("stupičastim", 6.9, 7.7), ("grafikonom,", 8.4, 9.1),
                 ("što", 9.3, 9.4)]
# rupa 134,8–141,1 (isječak od ~134,5): pravo ponovno uzimanje
PRAVO = [("Izložba", 0.7, 1.3), ("zgrada", 1.3, 1.8), ("koje", 1.8, 2.1), ("čine", 2.1, 2.4),
         ("panoramu", 2.4, 3.0), ("Hongkonga", 3.0, 3.6), ("grafikonom,", 5.3, 5.9), ("što", 6.1, 6.25),
         ("je", 6.6, 6.75)]


def test_rupa_poslije_skrivenog_se_prepise():
    m = _Model([DRUGI_POKUSAJ, PRAVO])
    words, info, *_, stat, skr = transcribe.obradi_dio(
        _Lazni(m), AUDIO, "serijski", 1, OPCIJE, None, 0.0, GOVOR, popravak=True, skriveno=True)
    tekst = [w["w"] for w in words]
    # prvo čitanje (do „grafikonom,") ostaje, drugi pokušaj iz ponovnog prepisivanja, pa pravo uzimanje iz rupe
    assert tekst[:2] == ["svjetlucavim", "grafikonom,"]
    assert tekst.count("Izložba") == 2 and tekst.count("Hongkonga") == 2
    assert tekst[-3:] == ["je", "još", "uočljivije"]
    pravo = [w for w in words if w["w"] == "Hongkonga"][1]
    assert 134.8 < pravo["s"] < 141.1
    assert skr["zamijenjeno"] == 1 and skr["rupa"] == 1 and skr["rupa_rijeci"] == 8      # „je" iz rupe preklapa
    # nijedan dio govora iza ponovnog prepisivanja nije ostao bez riječi
    assert transcribe.nadji_rupe(GOVOR, words) == []
    # rupa: samo dio od kraja zadnje nove riječi (+0,3) do početka „je" (−0,3) ± 0,25 s, bez VAD-a
    trajanje, kw = m.pozivi[1]
    assert abs(trajanje - ((141.1 - 0.3) - (134.45 + 0.3) + 0.5)) < 0.05 and kw["vad_filter"] is False
    assert stat == {"rupa": 0, "sekundi": 0, "rijeci": 0}        # prvi popravak rupa nije imao što raditi


class _Lazni:
    """Prvi poziv (s VAD-om) = transkripcija cijelog dijela; ostali idu lažnom modelu s odgovorima."""

    def __init__(self, m):
        self.m, self.prvi = m, True

    def transcribe(self, audio, **kw):
        if self.prvi:
            self.prvi = False
            ws = [NS(word=" " + w["w"], start=w["s"], end=w["e"], probability=0.9) for w in PRIJE]
            return iter([NS(start=0.0, end=150.0, text="x", words=ws, no_speech_prob=0.01, avg_logprob=-0.2)]), \
                NS(language="hr", duration=150.0)
        return self.m.transcribe(audio, **kw)


def test_bez_zamjene_nema_drugog_popravka():
    # whisper i zasebno čuje jednu riječ → preduga riječ ostaje, rupa se ne traži (nema poziva)
    m = _Model([[("Izložba", 1.0, 15.0)]])
    words, *_, skr = transcribe.obradi_dio(_Lazni(m), AUDIO, "serijski", 1, OPCIJE, None, 0.0, GOVOR,
                                           popravak=True, skriveno=True)
    assert len(m.pozivi) == 1 and _bez_popisa(skr) == {"dugih": 1, "zamijenjeno": 0, "rijeci": 0}
    assert [w["w"] for w in words] == [w["w"] for w in PRIJE]


def test_zamjena_pokrije_sve_nema_rupe():
    sve = DRUGI_POKUSAJ[:-1] + [(w, s + 9.6, e + 9.6) for w, s, e in PRAVO[:-1]]
    m = _Model([sve])
    words, *_, skr = transcribe.obradi_dio(_Lazni(m), AUDIO, "serijski", 1, OPCIJE, None, 0.0, GOVOR,
                                           popravak=True, skriveno=True)
    assert len(m.pozivi) == 1 and "rupa" not in skr


def test_bez_vad_nema_drugog_popravka():
    m = _Model([DRUGI_POKUSAJ])
    words, *_, skr = transcribe.obradi_dio(_Lazni(m), AUDIO, "serijski", 1, OPCIJE, None, 0.0, None,
                                           popravak=True, skriveno=True)
    assert len(m.pozivi) == 1 and "rupa" not in skr


def test_govor_u_podrucjima():
    g = transcribe.govor_u_podrucjima
    assert g(GOVOR, [(125.3, 141.1)]) == [(125.3, 125.9), (126.2, 134.8), (135.1, 141.1)]
    assert g(GOVOR, []) == [] and g(GOVOR, [(146.0, 148.0)]) == []
    assert g([(0.0, 10.0)], [(1.0, 2.0), (5.0, 6.0)]) == [(1.0, 2.0), (5.0, 6.0)]


# --- susjedne preduge riječi u jednom dijelu -------------------------------------------------------------

def test_skupi_duge():
    s = transcribe.skupi_duge
    assert s([(2, 21.2, 26.6)]) == [(2, 2, 21.2, 26.6)]
    assert s([(3, 10.0, 12.5), (4, 12.4, 14.0), (5, 14.0, 16.0), (8, 20.0, 22.0)]) == \
        [(3, 5, 10.0, 16.0), (8, 8, 20.0, 22.0)]
    assert s([]) == []


def test_susjedne_duge_bez_dvostrukih_rijeci():
    # #131 reel1: „Profesorica" i „Pamela" obje preduge, vremena se preklapaju → prije: dva dijela i
    # „Pamela Pamela Ferguson Ferguson"; sad jedan dio, jedno prepisivanje
    rijeci = [_w("minuta.", 116.9, 117.6), _w("Profesorica", 126.9, 128.6), _w("Pamela", 128.4, 130.2),
              _w("u", 130.2, 130.4)]
    m = _Model([[("Profesorica", 0.3, 1.1), ("Pamela", 1.1, 1.55), ("Ferguson", 1.55, 2.0), ("sa", 2.0, 2.3),
                 ("sveučilišta", 2.3, 3.0)]])
    out, stat = transcribe.popravi_skriveno(m, AUDIO, rijeci, OPCIJE, **TIHO)
    assert len(m.pozivi) == 1
    assert abs(m.pozivi[0][0] - (130.2 - 117.6 + 0.5)) < 0.05
    assert _bez_popisa(stat) == {"dugih": 2, "zamijenjeno": 2, "rijeci": 5}
    assert [w["w"] for w in out] == ["minuta.", "Profesorica", "Pamela", "Ferguson", "sa", "sveučilišta", "u"]


def test_podrucja_zamijenjenih():
    rijeci = [_w("a", 0.0, 2.0), _w("b", 2.1, 2.3), _w("c", 2.5, 5.0)]
    m = _Model([[("a", 0.25, 0.8), ("a", 1.0, 1.5)], [("c", 0.3, 0.6)]])
    pod = []
    transcribe.popravi_skriveno(m, np.zeros(6 * 16000, np.float32), rijeci, OPCIJE, podrucja=pod, **TIHO)
    assert pod == [(0.0, 2.1)]          # samo zamijenjeni („c" je ostao, jedna riječ)


def test_zbroji_skriveno_s_rupama():
    z = transcribe.zbroji_skriveno
    assert z([{"dugih": 2, "zamijenjeno": 1, "rijeci": 3, "rupa": 1, "rupa_rijeci": 9},
              {"dugih": 1, "zamijenjeno": 1, "rijeci": 2}]) == \
        {"dugih": 3, "zamijenjeno": 2, "rijeci": 5, "rupa": 1, "rupa_rijeci": 9}


# --- drugi krug: preduga riječ nastala tek ponovnim prepisivanjem ------------------------------------------

def test_drugi_krug_preduge_iz_zamjene():
    # #131 reel4: „Naravno, ako znate | neki (35,45–38,49 s) | romanski" — preduga riječ preko pravog ponovnog
    # uzimanja ostala je u transkriptu; ovdje nastaje tek u prvom krugu i drugi je krug prepiše
    rijeci = [_w("jezik,", 32.8, 33.2), _w("znate", 33.3, 38.5), _w("romanski", 38.5, 39.0)]
    govor = [(32.5, 35.7), (36.4, 39.2)]
    m = _Model([
        [("Naravno,", 0.3, 0.9), ("ako", 1.0, 1.1), ("znate", 1.1, 1.5), ("neki", 1.5, 4.55)],   # od 33,0
        [("ne", 0.2, 0.4), ("Naravno,", 1.2, 1.8), ("ako", 1.9, 2.0), ("znate", 2.0, 2.4), ("neki", 2.4, 2.8)],
    ])
    out, skr = transcribe.skriveno_i_rupe(m, AUDIO, rijeci, OPCIJE, govor, **TIHO)
    assert len(m.pozivi) == 2
    assert [w["w"] for w in out] == ["jezik,", "Naravno,", "ako", "znate", "ne", "Naravno,", "ako", "znate", "neki",
                                     "romanski"]
    assert max(w["e"] - w["s"] for w in out) <= transcribe.SKRIVENO_OD
    assert skr["zamijenjeno"] == 2 and skr["drugi_krug"] == 1 and "rupa" not in skr
    # samo jedan krug (kao prije M10.1d): preduga „neki" ostaje
    m = _Model([[("Naravno,", 0.3, 0.9), ("ako", 1.0, 1.1), ("znate", 1.1, 1.5), ("neki", 1.5, 4.55)]])
    out, skr = transcribe.skriveno_i_rupe(m, AUDIO, rijeci, OPCIJE, govor, krugova=1, **TIHO)
    assert any(w["e"] - w["s"] > transcribe.SKRIVENO_OD for w in out) and "drugi_krug" not in skr


def test_samo_u_dijelovima():
    rijeci = [_w("a", 0.0, 2.0), _w("b", 2.1, 2.3), _w("c", 2.5, 5.0)]
    m = _Model([[("c", 0.3, 0.6), ("d", 1.0, 1.4)]])
    out, st = transcribe.popravi_skriveno(m, np.zeros(6 * 16000, np.float32), rijeci, OPCIJE, samo=[(2.4, 6.0)],
                                          **TIHO)
    assert _bez_popisa(st) == {"dugih": 1, "zamijenjeno": 1, "rijeci": 2} and [w["w"] for w in out] == ["a", "b", "c", "d"]
