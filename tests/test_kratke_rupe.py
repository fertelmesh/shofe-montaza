"""M10.7: kratke rupe (0,5–1,2 s) — pokus uz SHOFE_KRATKE_RUPE=1.

Whisper zna kratki početak ponovnog uzimanja („Prekid spavanja", „Ovo nije zbogom.") zapisati samo jednom, pa u
videu ostane rečenica spojena iz dva uzimanja. Prag popravka rupa od 1,2 s ga ne hvata, a niži prag izmišlja
„Hvala što pratite." u stankama (M10.6). Pokus: kratka rupa se prihvati samo uz dva ključa (govor bez VAD-ova
ruba ≥ 0,55 s, sigurnost whispera ≥ −0,45) i ako tekst nije poznata izmišljotina. Bez okoline ništa se ne mijenja.

Lažni model (bez whispera); pravi whisper na pravom govoru mjeri `pokusaji.yml` (ulaz `kratke` = 1).
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_pokusaja as mp  # noqa: E402
import transcribe  # noqa: E402

AUDIO = np.zeros(12 * 16000, np.float32)
RIJECI = [{"w": w, "s": s, "e": e, "p": 1.0} for w, s, e in (
    ("Prvo", 1.0, 2.0), ("drugo.", 3.5, 4.5), ("treće", 6.2, 7.0), ("kraj.", 8.5, 9.5))]
GOVOR = [(0.6, 9.9)]                     # VAD s rubom: sve jedan komad
# rupe (riječ pokriva ±0,3 s): 2,30–3,20 (govora 0,65 s), 4,80–5,90 (0,20 s), 7,30–8,20 (0,00 s)
SIROVO = [(1.0, 2.0), (2.4, 3.05), (3.5, 4.5), (5.5, 5.7), (6.2, 7.0), (8.5, 9.5)]

PREKID = ([("Prekid", 0.4, 0.7), ("spavanja", 0.7, 1.0)], 0.0, -0.35)
HVALA = ([("Hvala", 0.3, 0.5), ("što", 0.5, 0.6), ("pratite.", 0.6, 0.9)], 0.0, -0.3)


class _Model:
    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append(round(len(audio) / 16000, 2))
        rijeci, tisina, sigurnost = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=tisina, avg_logprob=sigurnost)]), NS(language="hr")


def _pokreni(monkeypatch, odgovori, kratke=True, dijagnoza=False, sirovo=SIROVO, rijeci=RIJECI):
    for k in ("SHOFE_DIJAGNOZA", "SHOFE_RUPA_BAREM", "SHOFE_KRATKE_RUPE"):
        monkeypatch.delenv(k, raising=False)
    if kratke:
        monkeypatch.setenv("SHOFE_KRATKE_RUPE", "1")
    if dijagnoza:
        monkeypatch.setenv("SHOFE_DIJAGNOZA", "1")
    monkeypatch.setattr(transcribe, "KRATKE_ZAPIS", [])
    monkeypatch.setattr(transcribe, "govor_vad", lambda audio, **kw: sirovo)
    m, log = _Model(odgovori), []
    words, stat = transcribe.popravi_rupe(m, AUDIO, [dict(w) for w in rijeci], {}, govor=GOVOR,
                                          ispis=lambda *a, **k: log.append(a[0]))
    return words, stat, m, log


def test_bez_okoline_kratke_rupe_ne_idu_whisperu(monkeypatch):
    words, stat, m, log = _pokreni(monkeypatch, [], kratke=False)
    assert m.pozivi == [] and words == RIJECI and stat == {"rupa": 0, "sekundi": 0, "rijeci": 0}
    assert transcribe.KRATKE_ZAPIS == []
    ob = {}
    transcribe.zapisi_kratke(ob)
    assert ob == {}


def test_dva_kljuca_prihvate_stvarni_pocetak(monkeypatch):
    words, stat, m, log = _pokreni(monkeypatch, [PREKID])
    # samo rupa s dovoljno govora ide whisperu (bez dijagnoze se ostale ni ne prepisuju)
    assert m.pozivi == [1.4]
    assert [w["w"] for w in words] == ["Prvo", "Prekid", "spavanja", "drugo.", "treće", "kraj."]
    assert words[1]["s"] == 2.45 and words[2]["e"] == 3.05
    assert stat["kratke_rijeci"] == 2
    zap = transcribe.KRATKE_ZAPIS
    assert [(z["od"], z["do"], z["govora"], z["odluka"]) for z in zap] == [
        (2.3, 3.2, 0.65, "prihvaćeno"), (4.8, 5.9, 0.2, "premalo govora"), (7.3, 8.2, 0.0, "premalo govora")]
    assert zap[0]["rijeci"] == [["Prekid", 2.45, 2.75], ["spavanja", 2.75, 3.05]] and zap[0]["sigurnost"] == -0.35
    ob = {}
    transcribe.zapisi_kratke(ob)
    assert ob["kratke_rupe"]["pregledano"] == 3 and ob["kratke_rupe"]["prihvaceno"] == 1
    assert ob["kratke_rupe"]["rijeci"] == 2
    assert "Kratke rupe (pokus): +2 riječi." in log


def test_nesiguran_tekst_odbijen(monkeypatch):
    nesigurno = (PREKID[0], 0.0, -0.7)
    words, stat, m, log = _pokreni(monkeypatch, [nesigurno])
    assert words == RIJECI and stat["kratke_rijeci"] == 0
    assert transcribe.KRATKE_ZAPIS[0]["odluka"] == "nesigurno" and transcribe.KRATKE_ZAPIS[0]["rijeci"] == []


def test_izmisljotina_odbijena_i_uz_dovoljno_govora(monkeypatch):
    # stanka s disanjem: VAD čuje 0,65 s „govora", whisper siguran — a tekst je „Hvala što pratite."
    words, stat, m, log = _pokreni(monkeypatch, [HVALA])
    assert words == RIJECI
    assert transcribe.KRATKE_ZAPIS[0]["odluka"] == "izmišljotina"
    assert transcribe.KRATKE_ZAPIS[0]["culo"] == "Hvala što pratite."


def test_je_izmisljotina():
    da = ["Hvala što pratite.", "hvala što pratite kanal", "Pretplatite se!", "Titlovi: Amara.org",
          "Prijevod i titlovi", "Hvala na gledanju."]
    ne = ["Prekid spavanja", "Ovo nije zbogom.", "hvala vam", "pratite znakove", "Broj prisutnih"]
    assert all(transcribe.je_izmisljotina(t) for t in da)
    assert not any(transcribe.je_izmisljotina(t) for t in ne)


def test_dijagnoza_prepise_sve_i_ispise_odluku(monkeypatch):
    words, stat, m, log = _pokreni(monkeypatch, [PREKID, HVALA, ([], 0.0, 0.0)], dijagnoza=True)
    assert m.pozivi == [1.4, 1.6, 1.4]       # i rupe s premalo govora — da se vidi što bi whisper čuo
    assert [w["w"] for w in words].count("Hvala") == 0
    kr = [x for x in log if "[kratka rupa]" in x]
    assert len(kr) == 3
    assert "2.30–3.20 (0.90 s, govora 0.65 s) iza „Prvo“, prije „drugo.“ → „Prekid spavanja“ " \
           "(sigurnost -0.35) · prihvaćeno" in kr[0]
    assert "→ „Hvala što pratite.“ (sigurnost -0.30) · premalo govora" in kr[1]
    assert "→ „“ (sigurnost –) · ništa" in kr[2]


def test_kratke_uz_dugu_rupu(monkeypatch):
    # duga rupa (≥ 1,2 s) prepiše se kao i prije, a kratka iza nje u istom pozivu
    rijeci = [{"w": w, "s": s, "e": e, "p": 1.0} for w, s, e in (
        ("Prvo", 1.0, 2.0), ("drugo.", 3.5, 4.5), ("kraj.", 8.5, 9.5))]
    sirovo = [(1.0, 2.0), (2.4, 3.05), (3.5, 4.5), (5.2, 7.9), (8.5, 9.5)]
    duga = ([("Njegovi", 0.5, 1.2), ("radovi", 1.2, 2.0)], 0.0, -0.2)
    words, stat, m, log = _pokreni(monkeypatch, [duga, PREKID], sirovo=sirovo, rijeci=rijeci)
    assert stat["rupa"] == 1 and stat["rijeci"] == 2 and stat["kratke_rijeci"] == 2
    assert [w["w"] for w in words] == ["Prvo", "Prekid", "spavanja", "drugo.", "Njegovi", "radovi", "kraj."]


# --- mjerenje ------------------------------------------------------------------------------------------------

REF = {"trajanje": 12.0, "uzimanja": [
    {"s": 0.9, "e": 2.1, "misao": 1, "uloga": "pokusaj", "recenica": "Prekid spavanja je česta pojava.", "t": ""},
    {"s": 2.35, "e": 4.6, "misao": 1, "uloga": "zadrzi", "recenica": "Prekid spavanja je česta pojava.",
     "t": "Prekid spavanja je česta pojava."},
    {"s": 6.1, "e": 7.1, "misao": 2, "uloga": "zadrzi", "recenica": "Kozmografiju proučava.", "t": ""}]}


def test_ocijeni_kratke_prema_referenci():
    pop = [{"od": 2.3, "do": 3.2, "govora": 0.65, "culo": "Prekid spavanja", "odluka": "prihvaćeno"},
           {"od": 4.8, "do": 5.9, "govora": 0.2, "culo": "Hvala što pratite.", "odluka": "premalo govora"},
           {"od": 6.3, "do": 6.9, "govora": 0.6, "culo": "kosimografiju", "odluka": "prihvaćeno"},
           {"od": 7.3, "do": 8.2, "govora": 0.0, "culo": "", "odluka": "ništa"}]
    o = mp.ocijeni_kratke(pop, REF)
    assert [z["stvarno"] for z in o] == [True, False, True, None]
    assert [z["uloga"] for z in o] == ["zadrzi", "stanka", "zadrzi", "stanka"] and o[0]["misao"] == 1


def test_bez_kratkih_makne_samo_dodane_rijeci(monkeypatch, tmp_path):
    rad = tmp_path / "rad" / "reel_reel1"
    (rad / "projekt").mkdir(parents=True)
    (rad / "referenca.json").write_text(json.dumps(REF), encoding="utf-8")
    (rad / "projekt" / "zvuk.wav").write_bytes(b"x")
    words = [{"w": "Prvo", "s": 1.0, "e": 2.0}, {"w": "Prekid", "s": 2.45, "e": 2.75},
             {"w": "spavanja", "s": 2.75, "e": 3.05}, {"w": "Prekid", "s": 3.5, "e": 3.9}]
    ob = {"kratke_rupe": {"popis": [{"od": 2.3, "do": 3.2, "odluka": "prihvaćeno",
                                     "rijeci": [["Prekid", 2.45, 2.75], ["spavanja", 2.75, 3.05]]}]}}
    (rad / "projekt" / "transcript.json").write_text(json.dumps({"words": words, "obrada": ob}), encoding="utf-8")
    planirano = []
    monkeypatch.setattr(mp, "planiraj", lambda proj, ispis=print: planirano.append(Path(proj)))
    monkeypatch.setattr(mp, "ocijeni_rad", lambda r: {"izbaceno": 1, "pokusaja": 1, "krivo": 0})
    bez = tmp_path / "rad_bez" / "reel_reel1"
    rez = mp.bez_kratkih(rad, bez, ispis=lambda *a, **k: None)
    t = json.loads((bez / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert [w["w"] for w in t["words"]] == ["Prvo", "Prekid"]       # isto „Prekid" drugdje ostaje
    assert (bez / "projekt" / "zvuk.wav").exists() and (bez / "referenca.json").exists()
    assert planirano == [bez / "projekt"] and rez["maknuto_rijeci"] == 2 and rez["ime"] == "reel_reel1"
    # original netaknut
    assert len(json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]) == 4


def _zapis(ime, kratke, bez=None, izbaceno=9):
    z = {"ime": ime, "minuta": 3.0, "pokusaja": 10, "izbaceno": izbaceno, "uhvaceno": izbaceno / 10,
         "zadrzanih": 12, "krivo": 0, "krivo_udio": 0.0, "okrnjeno": 0, "ostalo_zadrzanih": 0.9, "ponovljeno": 0,
         "wer_zadrzano": 0.1, "wer_sve": 0.3, "razlozi": {"plan": izbaceno}, "po_stanci": {}, "po_vrsti": {},
         "po_razmaku_whispera": {}, "po_citanju": {}, "prolazi": True, "uzimanja": [], "kratke_rupe": kratke}
    if bez:
        z["bez_kratkih"] = bez
    return z


def test_tablica_kratkih():
    k1 = [{"od": 2.3, "do": 3.2, "govora": 0.65, "sigurnost": -0.35, "culo": "Prekid spavanja",
           "odluka": "prihvaćeno", "stvarno": True, "uloga": "zadrzi", "misao": 7},
          {"od": 4.8, "do": 5.9, "govora": 0.2, "sigurnost": -0.3, "culo": "Hvala što pratite.",
           "odluka": "premalo govora", "stvarno": False, "uloga": "stanka", "misao": None}]
    bez = {"izbaceno": 8, "pokusaja": 10, "krivo": 0, "zadrzanih": 12, "okrnjeno": 1, "ponovljeno": 1,
           "wer_zadrzano": 0.12, "maknuto_rijeci": 2}
    z = [_zapis("reel_reel1", k1, bez), _zapis("reel_reel2", [])]
    k = mp.kratke_ukupno(z)
    assert (k["pregledano"], k["prihvaceno"], k["prihvaceno_stvarno"], k["prihvaceno_izmisljeno"]) == (2, 1, 1, 0)
    assert k["odbijeno_izmisljeno"] == 1 and k["razlozi"] == {"premalo govora": 1}
    t = mp.tablica(z)
    assert "### Kratke rupe (M10.7" in t
    assert "**Prihvaćeno 1: stvaran govor 1, izmišljeno 0.**" in t
    assert "| reel_reel1 | 2 | 8 → 9 / 10 | 1 → 0 | 0 → 0 | 1 → 0 | 12 % → 10 % |" in t
    assert "- reel_reel1 2.30–3.20 s (0.90 s, govora 0.65 s, sigurnost -0.35, zadrzi misao 7): " \
           "„Prekid spavanja“ → prihvaćeno · stvarno" in t
    assert "„Hvala što pratite.“ → premalo govora · **izmišljeno**" in t
    # bez pokusa: nema odjeljka
    z0 = [{k_: v for k_, v in _zapis("r", []).items() if k_ != "kratke_rupe"}]
    assert mp.kratke_ukupno(z0) is None and "Kratke rupe" not in mp.tablica(z0)


def test_workflow():
    y = (ROOT / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "SHOFE_KRATKE_RUPE: ${{ inputs.kratke || '' }}" in y
    assert '--bez-kratkih "rad_bez/$ime"' in y and "rad_bez/*" in y
