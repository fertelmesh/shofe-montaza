"""M10.6: dijagnoza popravka rupa (SHOFE_DIJAGNOZA=1) i prag za mjerenje (SHOFE_RUPA_BAREM).

Promašaj „Ovo nije zbogom." u `pokusaji.yml` javlja se samo u nekim pokretanjima (whisper na CI-ju nije isti iz
pokretanja u pokretanje), pa u log ide što je popravak rupa vidio i čuo. Pokus s pragom 0,5 s (umjesto 1,2 s) je
odbačen: whisper u stanci izmisli „Hvala što pratite." — zato je prag samo okolina za mjerenje, ne postavka.

Lažni model (bez whispera); pravi whisper na pravom govoru mjeri `pokusaji.yml`.
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_pokusaja as mp  # noqa: E402
import transcribe  # noqa: E402

AUDIO = np.zeros(30 * 16000, np.float32)
# „… zbogom." | pokušaj stane, ponovni početak 10,95 s, a whisper prvu riječ stavi tek na 12,06 s (kao #139) |
# dalje stanka od 1,3 s (VAD je s rubom premosti: rupa 0,7 s bez govora) | duga rupa 20–26 s
RIJECI = [{"w": w, "s": s, "e": e, "p": 1.0} for w, s, e in (
    ("zbogom.", 8.98, 9.52), ("Ovo", 12.06, 12.94), ("je", 12.94, 13.06), ("kraj", 13.06, 13.38),
    ("jednog", 13.38, 13.7), ("poglavlja", 13.7, 14.24), ("i", 14.24, 14.36), ("početak", 14.36, 14.88),
    ("novog.", 14.88, 15.34), ("Njegovi", 16.64, 17.2), ("radovi", 17.2, 19.7), ("kraj.", 26.3, 26.9))]
GOVOR = [(8.6, 10.45), (10.55, 15.74), (16.24, 27.2)]        # VAD s rubom od 0,4 s
SIROVO = [(9.0, 10.05), (10.95, 15.34), (16.64, 19.7), (20.4, 26.9)]   # samo govor (rub 0)


class _Model:
    def __init__(self, odgovori):
        self.odgovori, self.pozivi = list(odgovori), []

    def transcribe(self, audio, **kw):
        self.pozivi.append(round(len(audio) / 16000, 2))
        rijeci, tisina, sigurnost = self.odgovori.pop(0)
        ws = [NS(word=" " + w, start=s, end=e, probability=0.8) for w, s, e in rijeci]
        return iter([NS(words=ws, no_speech_prob=tisina, avg_logprob=sigurnost)]), NS(language="hr")


def _pokreni(monkeypatch, odgovori, dijagnoza=True, prag=None, kratke="0"):
    monkeypatch.delenv("SHOFE_DIJAGNOZA", raising=False)
    monkeypatch.delenv("SHOFE_RUPA_BAREM", raising=False)
    # M10.6 bez kratkih rupa (M10.7b ih je uključio zadano; njih provjerava test_kratke_rupe.py)
    monkeypatch.setenv("SHOFE_KRATKE_RUPE", kratke)
    if dijagnoza:
        monkeypatch.setenv("SHOFE_DIJAGNOZA", "1")
    if prag is not None:
        monkeypatch.setenv("SHOFE_RUPA_BAREM", prag)
    vad = []
    monkeypatch.setattr(transcribe, "govor_vad", lambda audio, **kw: vad.append(kw) or SIROVO)
    m, log = _Model(odgovori), []
    words, stat = transcribe.popravi_rupe(m, AUDIO, [dict(w) for w in RIJECI], {}, govor=GOVOR,
                                          ispis=lambda *a, **k: log.append(a[0]))
    return words, stat, m, log, vad


DUGA = ([("Izložba", 0.6, 1.2), ("zgrada", 1.2, 1.8)], 0.0, -0.2)
POCETAK = ([("Ovo", 1.3, 1.5), ("nije", 1.5, 1.75), ("zbogom.", 1.75, 2.2)], 0.0, -0.3)


def test_dijagnoza_ispise_sto_je_vidio_i_cuo(monkeypatch):
    words, stat, m, log, vad = _pokreni(monkeypatch, [POCETAK, DUGA])
    assert stat == {"rupa": 2, "sekundi": 7.9, "rijeci": 5}
    assert vad == [{"rub_ms": 0}]                       # govor bez VAD-ova ruba samo za dijagnozu, jednom
    rupe = [x for x in log if "[rupa]" in x]
    assert len(rupe) == 2
    # rupa 9,82–11,76: u njoj 0,23 s kraja pokušaja + 0,81 s ponovnog početka; što je whisper čuo i uzeo
    assert "[rupa] 9.82–11.76 (1.94 s, govora 1.04 s) iza „zbogom.“, prije „Ovo“" in rupe[0]
    assert "„Ovo nije zbogom.“ (tišina 0.00, sigurnost -0.30)" in rupe[0] and "prihvaćeno 3 riječi" in rupe[0]
    assert "[rupa] 20.00–26.00 (6.00 s, govora 5.60 s) iza „radovi“, prije „kraj.“" in rupe[1]
    # stanka od 1,3 s koju VAD s rubom premosti: rupa 0,7 s bez govora → ispod praga, samo zapisana
    kratke = [x for x in log if "[kratka rupa]" in x]
    assert len(kratke) == 1
    assert "15.64–16.34 (0.70 s, govora 0.00 s) iza „novog.“, prije „Njegovi“ — ne prepisujem (< 1.2 s)" in kratke[0]
    assert [w["w"] for w in words][:5] == ["zbogom.", "Ovo", "nije", "zbogom.", "Ovo"]


def test_odbaceno_kao_tisina_pise_u_dijagnozi(monkeypatch):
    tiho = ([("Hvala.", 0.5, 0.9)], 0.9, -1.4)
    words, stat, m, log, _ = _pokreni(monkeypatch, [tiho, ([], 0.0, 0.0)])
    rupe = [x for x in log if "[rupa]" in x]
    assert "„Hvala.“ (tišina 0.90, sigurnost -1.40, odbačeno)" in rupe[0] and "prihvaćeno 0 riječi" in rupe[0]
    assert "→ „“" in rupe[1] and stat["rijeci"] == 0 and len(words) == len(RIJECI)


def test_bez_dijagnoze_isto_kao_prije(monkeypatch):
    words, stat, m, log, vad = _pokreni(monkeypatch, [POCETAK, DUGA], dijagnoza=False)
    assert stat == {"rupa": 2, "sekundi": 7.9, "rijeci": 5}
    assert vad == [] and not any("rupa]" in x for x in log)
    assert log == ["Popravak: 2 dio(va) govora bez teksta (8 s) — transkribiram ponovno...", "Popravak: +5 riječi."]
    assert m.pozivi == [2.44, 6.5]
    # M10.7b (kratke rupe zadano): kratka rupa 15,64–16,34 nema govora po VAD-u bez ruba → ne ide whisperu
    words, stat, m, log, vad = _pokreni(monkeypatch, [POCETAK, DUGA], dijagnoza=False, kratke="")
    assert m.pozivi == [2.44, 6.5] and stat["rijeci"] == 5 and stat.get("kratke_rijeci") == 0
    assert vad == [{"rub_ms": 0}] and not any("Kratke rupe" in x for x in log)


def test_prag_iz_okoline_samo_za_mjerenje(monkeypatch):
    # prag 0,5 s: i stanka bez govora ide whisperu, a on izmisli „Hvala što pratite." (pokusaji.yml, #140) —
    # tekst se prihvati (tišina 0,00), zato prag u proizvodu ostaje 1,2 s
    hvala = ([("Hvala", 0.3, 0.5), ("što", 0.5, 0.6), ("pratite.", 0.6, 0.9)], 0.0, -0.45)
    words, stat, m, log, _ = _pokreni(monkeypatch, [POCETAK, hvala, DUGA], prag="0.5")
    assert stat["rupa"] == 3 and "Hvala" in [w["w"] for w in words]
    assert any("[rupa] 15.64–16.34 (0.70 s, govora 0.00 s)" in x and "Hvala što pratite." in x for x in log)
    assert not any("[kratka rupa]" in x for x in log)
    # neispravna vrijednost = zadani prag
    words, stat, m, log, _ = _pokreni(monkeypatch, [POCETAK, DUGA], prag="pola")
    assert stat["rupa"] == 2 and transcribe._prag_rupe() == transcribe.RUPA_BAREM == 1.2


def test_govor_vad_rub(monkeypatch):
    # rub_ms ide VAD-u kao speech_pad_ms; bez njega ostaje faster-whisperovo zadano
    import types
    vidio = []
    fw = types.ModuleType("faster_whisper")
    vadm = types.ModuleType("faster_whisper.vad")
    vadm.VadOptions = lambda **kw: vidio.append(kw) or kw
    vadm.get_speech_timestamps = lambda audio, opc: [{"start": 16000, "end": 32000}]
    fw.vad = vadm
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setitem(sys.modules, "faster_whisper.vad", vadm)
    assert transcribe.govor_vad(AUDIO, rub_ms=0) == [(1.0, 2.0)]
    assert transcribe.govor_vad(AUDIO) == [(1.0, 2.0)]
    assert vidio == [{"min_silence_duration_ms": 300, "speech_pad_ms": 0}, {"min_silence_duration_ms": 300}]


def test_mjerenje_prenosi_dijagnozu_u_log(monkeypatch, tmp_path):
    ispis = ["Model učitan", "  [kratka rupa] 1.00–1.80 (0.80 s, govora 0.03 s) iza „a“, prije „b“ — ne prepisujem",
             "  00:01  neki tekst", "  [rupa] 5.00–7.00 (2.00 s, govora 1.50 s) iza „c“, prije „d“ → „x“ · prihvaćeno 1 riječi",
             *[f"redak {i}" for i in range(8)]]
    monkeypatch.setattr(mp, "_pokreni", lambda argv, ispis_=print: "\n".join(ispis))
    log = []
    mp.transkribiraj(tmp_path, ispis=lambda *a, **k: log.append(a[0]))
    redci = log[0].splitlines()
    assert [x.strip()[:13] for x in redci[:2]] == ["[kratka rupa]", "[rupa] 5.00–7"]
    assert [x.strip() for x in redci[2:]] == [f"redak {i}" for i in range(2, 8)]


def test_workflow():
    y = (ROOT / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert 'SHOFE_DIJAGNOZA: "1"' in y and "SHOFE_RUPA_BAREM: ${{ inputs.rupa || '' }}" in y
    assert "matrix" not in y           # pokus s pragom 0,5 s je bio jednokratan
