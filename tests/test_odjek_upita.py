"""M16.2d: odjek upita u glavnoj transkripciji (transcribe.popravi_odjek_upita).

Upit rječnika („Marko Fertelmeš, Kutina, SF klima, …") ide u glavnu transkripciju. Na nejasnom zvuku whisper ga
zna ponoviti umjesto govora. Riječi ovdje su doslovno iz CI logova:
  - tiny na klip2 (Linux, EPYC 7763; M16.2c): „Kutina, Kutina, SF klima uređaj, Sunčani4M, klima uređaj"
    umjesto „Drugi korak, skinite filter … vidimo se u Sunčanom putu!" — bez upita tiny čuje govor;
  - turbo skupno na mrmljanju (mjerenje.yml, run 48524343986): „Kutinaš, Kutinaš, Mousa, Zastopunoni, …",
    serijski bez upita „Miritiš i naš musa sa stvopunositi …".
Lažni model i VAD (bez whispera); pravi tiny: test_transcribe_smoke.test_transcribe_tiny_odjek_upita (CI).
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import transcribe as T  # noqa: E402

UPIT = ("Marko Fertelmeš, Kutina, SF klima, Sunčani put, Sunčano AJMO!, Sunčana Baraka, Sunčani4M, klima uređaj, "
        "inverter, dizalica topline, servis klime.")
OPCIJE = {"language": "hr", "word_timestamps": True, "vad_filter": True, "condition_on_previous_text": False,
          "initial_prompt": UPIT, "beam_size": 5}
AUDIO = np.zeros(12 * 16000, np.float32)

# tiny + upit na klip2 (cijeli govor 0,6–8,9 s)
KLIP2_ODJEK = [("Kutina,", 0.6, 1.4, 0.41), ("Kutina,", 1.4, 2.5, 0.52), ("SF", 2.5, 3.1, 0.38),
               ("klima", 3.1, 3.9, 0.47), ("uređaj,", 3.9, 4.9, 0.55), ("Sunčani4M,", 4.9, 6.3, 0.33),
               ("klima", 6.3, 7.4, 0.61), ("uređaj.", 7.4, 8.9, 0.58)]
# tiny bez upita na istom zvuku (CI, M16.2c)
KLIP2_GOVOR = [("Tog", 0.6, 0.9), ("je", 0.9, 1.1), ("kronak,", 1.1, 1.7), ("skini", 1.9, 2.3), ("trefi", 2.3, 2.7),
               ("otem,", 2.7, 3.1), ("i", 3.3, 3.4), ("opevite", 3.4, 4.0), ("kam", 4.0, 4.3), ("rakom", 4.3, 4.8),
               ("modom.", 4.8, 5.4), ("Tog", 6.0, 6.3), ("je", 6.3, 6.4), ("to,", 6.4, 6.7), ("vidimo", 6.9, 7.3),
               ("se", 7.3, 7.4), ("u", 7.4, 7.5), ("sunčanom", 7.5, 8.1), ("puto.", 8.1, 8.6)]
# turbo skupno na mrmljanju (govor unatrag)
MRMLJANJE = [("Kutinaš,", 2.0, 2.4, 0.31), ("Kutinaš,", 2.4, 2.9, 0.42), ("Mousa,", 3.0, 3.5, 0.2),
             ("Zastopunoni,", 3.5, 4.4, 0.12), ("peumonu,", 4.5, 5.0, 0.15)]


def _w(lista):
    return [{"w": x[0], "s": x[1], "e": x[2], "p": x[3] if len(x) > 3 else 0.9} for x in lista]


class _Model:
    """Odgovori redom; svaki odgovor = (riječi u vremenu isječka, avg_logprob)."""

    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append({"trajanje": round(len(audio) / 16000, 2), **kw})
        rijeci, sig = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=0.0, avg_logprob=sig, compression_ratio=1.3)] if ws else []), \
            NS(language="hr")


def _isjecak(rijeci, od):
    """Riječi u vremenu snimke → vrijeme isječka koji počinje u `od`."""
    return [(w, round(s - od, 3), round(e - od, 3)) for w, s, e in rijeci]


def _pokreni(monkeypatch, words, odgovori, sirovo=(), opcije=OPCIJE):
    monkeypatch.setattr(T, "ODJEK_ZAPIS", [])
    monkeypatch.setattr(T, "govor_vad", lambda audio, **kw: list(sirovo))
    monkeypatch.setattr(T, "_SIROVO", [None, None, None])
    m, log = _Model(odgovori), []
    out, stat = T.popravi_odjek_upita(m, AUDIO, _w(words), opcije, ispis=lambda *a, **k: log.append(a[0]),
                                      dijag=True)
    return out, stat, m, log


def test_rijeci_upita_i_prepoznavanje():
    r = T.rijeci_upita(UPIT)
    assert {"marko", "fertelmes", "kutina", "sf", "klima", "uredjaj", "suncani4m", "put", "ajmo"} <= r
    assert T.iz_upita("Kutina,", r) == "kutina"
    assert T.iz_upita("Kutinaš,", r) == "kutina"       # turbo na mrmljanju
    assert T.iz_upita("Kutini", r) == "kutina"         # padež
    assert T.iz_upita("klimi", r) == "klima"
    assert T.iz_upita("Sunčani4M.", r) == "suncani4m"
    assert T.iz_upita("SF", r) == "sf"
    assert T.iz_upita("puto", r) is None               # kratka riječ upita („put") samo ista
    assert T.iz_upita("kutija", r) is None
    assert T.iz_upita("Mousa", r) is None
    assert T.iz_upita("klimatizacija", r) is None      # preduga razlika
    assert T.rijeci_upita(None) == set()


def test_pojmovi_upita():
    P = T.pojmovi_upita(UPIT)
    assert P[:3] == [("marko", "fertelmes"), ("kutina",), ("sf", "klima")]
    assert ("suncano", "ajmo") in P and ("klima", "uredjaj") in P and ("dizalica", "topline") in P
    assert T.pojmovi_upita(None) == []


def test_nadji_odjek():
    P = T.pojmovi_upita(UPIT)
    assert T.nadji_odjek(_w(KLIP2_ODJEK), P) == [(0, 7)]
    assert T.nadji_odjek(_w(MRMLJANJE), P) == [(0, 1)]            # „Kutinaš, Kutinaš" (isti pojam dvaput)
    # skupno tiny na klip2 (CI ovog PR-a): „Fertelme" je dio pojma „Marko Fertelmeš"
    skupno = _w([("Kutina,", 0.6, 1.4), ("Kutina", 1.4, 2.0), ("Fertelme,", 2.0, 3.0), ("klima", 3.0, 4.0),
                 ("uređaj,", 4.0, 5.0), ("Sunčani4M.", 5.0, 6.0)])
    assert T.nadji_odjek(skupno, P) == [(0, 5)]
    # M11.1e: cijeli upit na ponovnom početku („Saturno Fertelmeš, Kutina, SF klima uređercu …") — 3 pojma
    pokusaj = _w([("Saturno", 0.0, 0.4), ("Fertelmeš,", 0.4, 1.0), ("Kutina,", 1.0, 1.5), ("SF", 1.5, 1.8),
                  ("klima", 1.8, 2.2), ("uređercu", 2.2, 2.8), ("je", 2.8, 2.9)])
    assert T.nadji_odjek(pokusaj, P) == [(1, 4)]
    # pravi govor: pojam od više riječi i dva različita pojma zaredom nisu sumnjivi
    recenica = _w([("Ja", 0.0, 0.2), ("sam", 0.2, 0.4), ("Marko", 0.4, 0.8), ("Fertelmeš,", 0.8, 1.4),
                   ("Kutina.", 1.5, 2.0), ("Gledate", 2.5, 3.0), ("Sunčani", 3.0, 3.5), ("put.", 3.5, 3.8)])
    assert T.nadji_odjek(recenica, P) == []
    for tekst in ("SF klima uređaj", "servis klime", "dizalica topline", "Sunčano AJMO!"):
        ws = _w([(x, 0.5 * k, 0.5 * k + 0.4) for k, x in enumerate(["Danas"] + tekst.split() + ["radimo."])])
        assert T.nadji_odjek(ws, P) == [], tekst
    # imena iz reference kao upit (mjerenje skupno-rjecnik): jedno ime od tri riječi nije sumnjivo
    imena = T.pojmovi_upita("Chandra Shekhar Solanki, Wong Kan Seng, Lee Hsien Loong")
    ime = _w([("rekao", 0.0, 0.4), ("je", 0.4, 0.5), ("Chandra", 0.6, 1.0), ("Shekhar", 1.0, 1.5),
              ("Solanki", 1.5, 2.1), ("da", 2.2, 2.3)])
    assert T.nadji_odjek(ime, imena) == []
    # stanka prekida niz
    sa_stankom = _w([("Kutina,", 0.0, 0.5), ("Kutina.", 3.0, 3.5)])
    assert T.nadji_odjek(sa_stankom, P) == []
    assert T.nadji_odjek(_w(KLIP2_ODJEK), []) == []


def test_klip2_cijeli_odjek_zamijenjen_govorom(monkeypatch):
    """Cijeli prijepis je upit → bez upita whisper čuje govor → govor umjesto upita."""
    # niz 0,6–8,9 s, prvi je u snimci → dio 0,35–9,15, isječak od 0,1
    out, stat, m, log = _pokreni(monkeypatch, KLIP2_ODJEK, [(_isjecak(KLIP2_GOVOR, 0.1), -0.6)])
    assert stat == {"nadeno": 1, "zamijenjeno": 1, "zadrzano": 0, "izbaceno": 0}
    tekst = " ".join(w["w"] for w in out)
    assert "Kutina" not in tekst and "vidimo se u sunčanom" in tekst
    assert len(out) == len(KLIP2_GOVOR)
    poziv = m.pozivi[0]
    assert poziv["initial_prompt"] is None                     # ponovno BEZ upita
    assert poziv["vad_filter"] is False and poziv["condition_on_previous_text"] is False
    assert 0 < poziv["max_new_tokens"] <= T.SKRIVENO_TOKENA_NAJVISE
    z = T.ODJEK_ZAPIS[0]
    assert z["odluka"] == "zamijenjeno" and z["tekst"].startswith("Kutina, Kutina") and z["slicno"] < 0.6
    assert any("[odjek upita]" in x for x in log) and any(x.startswith("Odjek upita") for x in log)


def test_mrmljanje_odjek_zamijenjen_ostalo_isto(monkeypatch):
    """„Kutinaš, Kutinaš" na mrmljanju → ono što whisper bez upita čuje; „Mousa, Zastopunoni" ostaje."""
    # niz 2,0–2,9; sljedeća riječ 3,0 → dio 1,75–3,0, isječak od 1,5
    out, stat, m, _ = _pokreni(monkeypatch, MRMLJANJE, [(_isjecak([("Miritiš", 1.8, 2.3), ("i", 2.3, 2.4),
                                                                    ("naš", 2.4, 2.9)], 1.5), -0.9)])
    assert stat["zamijenjeno"] == 1
    assert [w["w"] for w in out] == ["Miritiš", "i", "naš", "Mousa,", "Zastopunoni,", "peumonu,"]
    assert m.pozivi[0]["trajanje"] == pytest.approx(1.75, abs=0.02)


def test_pravo_izgovoreno_zadrzano(monkeypatch):
    """Marko stvarno kaže „SF klima, Kutina, Sunčani put": bez upita whisper čuje „Esef klima, Kutina, Sunčani
    put" → ostaje kako je."""
    words = [("Pozdrav", 0.0, 0.5), ("SF", 1.2, 1.5), ("klima,", 1.5, 1.9), ("Kutina,", 1.9, 2.4),
             ("Sunčani", 2.5, 2.9), ("put.", 2.9, 3.2), ("Danas", 3.6, 4.0)]
    out, stat, _, _ = _pokreni(monkeypatch, words, [(_isjecak([("Esef", 1.2, 1.5), ("klima,", 1.5, 1.9),
                                                               ("Kutina,", 1.9, 2.4), ("Sunčani", 2.5, 2.9),
                                                               ("put.", 2.9, 3.2)], 0.7), -0.3)])
    assert stat["zadrzano"] == 1 and [w["w"] for w in out] == [w for w, *_ in words]
    assert T.ODJEK_ZAPIS[0]["slicno"] >= T.ODJEK_SLICNO


def test_bez_upita_nista_siguran_govor_zadrzan(monkeypatch):
    """Bez upita kratki dio ne čuje ništa, ali pod nizom je govor i riječi su sigurne → zadržano."""
    words = [("Kutina,", 1.0, 1.5, 0.95), ("Kutina,", 1.6, 2.1, 0.93), ("Kutina!", 2.2, 2.8, 0.97)]
    out, stat, _, _ = _pokreni(monkeypatch, words, [([], -0.3)], sirovo=[(0.9, 2.9)])
    assert stat["zadrzano"] == 1 and len(out) == 3
    assert T.ODJEK_ZAPIS[0]["govora"] == pytest.approx(1.8)


def test_bez_upita_nista_bez_govora_izbaceno(monkeypatch):
    """Odjek na šumu (VAD bez govora) i bez upita ništa → riječi upita van."""
    words = [("Bok.", 0.0, 0.4, 0.9), ("Kutina,", 4.0, 4.5, 0.4), ("Kutina,", 4.5, 5.0, 0.4), ("SF", 5.0, 5.3, 0.3),
             ("klima.", 5.3, 5.8, 0.3)]
    out, stat, _, _ = _pokreni(monkeypatch, words, [([], -1.2)], sirovo=[(0.0, 0.4)])
    assert stat["izbaceno"] == 1 and [w["w"] for w in out] == ["Bok."]


def test_petlja_bez_upita_ne_zamjenjuje(monkeypatch):
    """Bez upita whisper se zavrti (previše riječi za dio) → to nije zamjena; bez govora niz van."""
    petlja = [(f"da{k}", 0.25 + k * 0.05, 0.28 + k * 0.05) for k in range(30)]
    out, stat, _, _ = _pokreni(monkeypatch, MRMLJANJE[:2], [(_isjecak(petlja, 0.0), -0.5)])
    assert stat["izbaceno"] == 1 and out == []


def test_bez_sumnjivih_nema_poziva(monkeypatch):
    words = [("Ja", 0.0, 0.2), ("sam", 0.2, 0.4), ("Marko", 0.4, 0.8), ("Fertelmeš,", 0.8, 1.4), ("SF", 1.5, 1.8),
             ("klima", 1.8, 2.2), ("uređaj.", 2.2, 2.8)]
    out, stat, m, _ = _pokreni(monkeypatch, words, [])
    assert stat is None and m.pozivi == [] and [w["w"] for w in out] == [w for w, *_ in words]
    # bez upita (SHOFE_UPIT=bez, --prompt nije zadan) nema što ponoviti
    out, stat, m, _ = _pokreni(monkeypatch, KLIP2_ODJEK, [], opcije={**OPCIJE, "initial_prompt": None})
    assert stat is None and m.pozivi == []


def test_izvorne_opcije_netaknute(monkeypatch):
    op = dict(OPCIJE)
    _pokreni(monkeypatch, KLIP2_ODJEK, [(_isjecak(KLIP2_GOVOR, 0.1), -0.6)], opcije=op)
    assert op == OPCIJE


def _obradi(monkeypatch, odjek_env):
    vidjeli = []

    def transkribiraj(model, audio, nacin_, skupina, opcije, tijek, pomak):
        return _w(KLIP2_ODJEK), NS(language="hr")

    def rupe(model, audio, words, opcije, govor=None, **k):
        vidjeli.append(("rupe", " ".join(w["w"] for w in words)))
        return words, {}

    if odjek_env is None:
        monkeypatch.delenv("SHOFE_ODJEK", raising=False)
    else:
        monkeypatch.setenv("SHOFE_ODJEK", odjek_env)
    monkeypatch.setenv("SHOFE_IZMISLJOTINE", "0")
    monkeypatch.setattr(T, "transkribiraj", transkribiraj)
    monkeypatch.setattr(T, "popravi_rupe", rupe)
    monkeypatch.setattr(T, "ODJEK_ZAPIS", [])
    m = _Model([(_isjecak(KLIP2_GOVOR, 0.1), -0.6)])
    words, *_ = T.obradi_dio(m, AUDIO, "serijski", 1, OPCIJE, None, 0.0, [(0.6, 8.9)], True)
    return words, vidjeli, m


def test_obradi_dio_odjek_prije_rupa(monkeypatch):
    words, vidjeli, m = _obradi(monkeypatch, None)
    assert "Kutina" not in " ".join(w["w"] for w in words)
    assert len(m.pozivi) == 1 and "Kutina" not in vidjeli[0][1]   # rupe se traže oko pravih riječi
    assert len(T.ODJEK_ZAPIS) == 1


def test_obradi_dio_iskljuceno(monkeypatch):
    words, vidjeli, m = _obradi(monkeypatch, "0")
    assert words[0]["w"] == "Kutina," and m.pozivi == [] and T.ODJEK_ZAPIS == []


def test_zapisi_odjek_i_pomak():
    obrada = {}
    T.zapisi_odjek(obrada, [])
    assert obrada == {}
    z = [{"od": 0.6, "do": 8.9, "tekst": "Kutina, Kutina", "odluka": "zamijenjeno", "rijeci": [["Tog", 0.6, 0.9]]},
         {"od": 1.0, "do": 2.0, "tekst": "SF klima uređaj", "odluka": "zadržano", "rijeci": []}]
    pomaknuto = T.pomakni_kratke(z, 300.0)
    assert pomaknuto[0]["od"] == 300.6 and pomaknuto[0]["rijeci"][0][1] == 300.6
    T.zapisi_odjek(obrada, pomaknuto)
    assert obrada["odjek_upita"]["nadeno"] == 2
    assert obrada["odjek_upita"]["zamijenjeno"] == 1 and obrada["odjek_upita"]["zadrzano"] == 1


def test_whisper_za_dijelove_provjeri_odjek(monkeypatch):
    """Sigurnosna mreža / hibrid: whisper s upitom na kratkim dijelovima → isti popravak (vrijeme snimke)."""
    pytest.importorskip("faster_whisper")
    import faster_whisper

    class _Skupno:
        def __init__(self, model):
            pass

        def transcribe(self, audio, **kw):
            ws = [NS(word=" " + w, start=s + 2.0, end=e + 2.0, probability=p) for w, s, e, p in MRMLJANJE[:2]]
            ws += [NS(word=" Mousa", start=5.0, end=5.4, probability=0.2)]
            return iter([NS(words=ws)]), None

    monkeypatch.setattr(faster_whisper, "BatchedInferencePipeline", _Skupno)
    monkeypatch.delenv("SHOFE_ODJEK", raising=False)
    monkeypatch.setattr(T, "ODJEK_ZAPIS", [])
    # niz 4,0–4,9; sljedeća „Mousa" 5,0 → isječak od 3,5
    m = _Model([(_isjecak([("Miritiš", 4.0, 4.5), ("naš", 4.5, 4.9)], 3.5), -0.9)])
    rez = T.whisper_za_dijelove(m, AUDIO, [(3.5, 6.0)], OPCIJE, 4)
    assert [w["w"] for w in rez[0]] == ["Miritiš", "naš", "Mousa"]
    assert m.pozivi[0]["initial_prompt"] is None


def test_mjerenje_odjek_na_snimci():
    """mjerenje_transkripcije: svaka odluka s vrstom zvuka (govor / mrmljanje …) i redak u tablici."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import mjerenje_transkripcije as MT
    odj = {"nadeno": 2, "zamijenjeno": 1, "zadrzano": 1, "izbaceno": 0, "popis": [
        {"od": 2.0, "do": 2.9, "tekst": "Kutinaš, Kutinaš,", "culo": "Miritiš i naš", "slicno": 0.2,
         "odluka": "zamijenjeno", "rijeci": []},
        {"od": 40.0, "do": 41.0, "tekst": "SF klima uređaj", "culo": "Esef klima uređaj", "slicno": 0.86,
         "odluka": "zadržano", "rijeci": []}]}
    rez = MT.odjek_na_snimci(odj, [{"vrsta": "mrmljanje", "s": 1.0, "e": 6.0}])
    assert [z["gdje"] for z in rez["popis"]] == ["mrmljanje", "govor"]
    assert rez["zamijenjeno"] == 1 and "rijeci" not in rez["popis"][0]


def test_bez_upita_izmisljotina_nije_zamjena(monkeypatch):
    """Bez upita whisper na kratkom isječku zna čuti „Hvala što pratite kanal." (CI motori, Linux, na pravom imenu)
    → to nije zamjena; siguran govor ispod niza ostaje."""
    words = [("Kutina,", 1.0, 1.5, 0.95), ("Kutina!", 1.6, 2.1, 0.93)]
    out, stat, _, _ = _pokreni(monkeypatch, words, [(_isjecak([("Hvala", 1.0, 1.3), ("što", 1.3, 1.5),
                                                               ("pratite", 1.5, 1.8), ("kanal.", 1.8, 2.1)], 0.5),
                                                     -0.3)], sirovo=[(0.9, 2.2)])
    assert stat["zadrzano"] == 1 and [w["w"] for w in out] == ["Kutina,", "Kutina!"]
