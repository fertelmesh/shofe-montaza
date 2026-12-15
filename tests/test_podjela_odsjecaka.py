"""M19.1b4c2: podjela dugih odsječaka po drugom govorniku — segmentation-3.0 (powerset) vlastitim pokretanjem samo
unutar dugih odsječaka; komad gdje govori drugi lokalni govornik dobije drugog govornika ako mu je glas jasno
bliži (mjerni prekidač SHOFE_GOVORNICI_PODJELA)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import govornici as G  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


def test_postavke(monkeypatch):
    monkeypatch.delenv(G.PODJELA_ENV, raising=False)
    zadano = {"prag": G.PODJELA_PRAG, "razlika": G.PODJELA_RAZLIKA, "preklop": G.PODJELA_PREKLOP}
    assert G._podjela_postavke() is None
    assert G._podjela_postavke(u_buci=True) == (zadano if G.PODJELA_ZADANO_U_BUCI else None)
    for v in ("0", "ne", "staro"):
        monkeypatch.setenv(G.PODJELA_ENV, v)
        assert G._podjela_postavke() is None and G._podjela_postavke(u_buci=True) is None
    monkeypatch.setenv(G.PODJELA_ENV, "1")
    assert G._podjela_postavke() == zadano
    monkeypatch.setenv(G.PODJELA_ENV, "0.3")
    assert G._podjela_postavke()["prag"] == 0.3
    # „/” jer zarez dijeli prekidače u mjerenju (--varijanta)
    monkeypatch.setenv(G.PODJELA_ENV, "0.3/0/2")
    assert G._podjela_postavke() == {"prag": 0.3, "razlika": 0.0, "preklop": 2.0}
    monkeypatch.setenv(G.PODJELA_ENV, "0.4;0.1")
    assert G._podjela_postavke() == {"prag": 0.4, "razlika": 0.1, "preklop": G.PODJELA_PREKLOP}
    monkeypatch.setenv(G.PODJELA_ENV, "5")   # besmislen prag → zadani
    assert G._podjela_postavke()["prag"] == G.PODJELA_PRAG


# Lažni segmentation-3.0: razina zvuka određuje razred powerseta. 0,1 → razred 1 (lokalni 0), 0,3 → razred 2
# (lokalni 1), 0,5 → razred 4 (oba), ~0 → nitko. `zamijeni`: lokalni govornici obrnuto (permutacija po prozoru).
RAZINE = ((0.5, 4), (0.3, 2), (0.1, 1))


class _Sesija:
    class _Ulaz:
        name = "x"

    def __init__(self, zamijeni=False):
        self.zamijeni = zamijeni

    def get_inputs(self):
        return [self._Ulaz()]

    def run(self, _, ulaz):
        x = ulaz["x"][0, 0]
        n = (len(x) - G.SEG_POLJE) // G.SEG_POMAK + 1
        y = np.full((n, 7), np.log(1e-4), np.float32)
        for i in range(n):
            a = i * G.SEG_POMAK
            m = float(np.abs(x[a:a + G.SEG_POLJE]).mean())
            r = 0
            for razina, razred in RAZINE:
                if m > razina - 0.05:
                    r = razred
                    break
            if self.zamijeni and r in (1, 2):
                r = 3 - r
            y[i, r] = np.log(0.97)
        return [y[None]]


def test_vjerojatnost_drugog():
    """„Njegov” lokalni govornik je onaj koji u odsječku prevladava, bez obzira na oznaku u prozoru."""
    sr = G.SR
    x = np.zeros(sr * 20, np.float32)
    x[sr * 2:sr * 14] = 0.1
    x[int(6 * sr):int(7 * sr)] = 0.3     # drugi lokalni govornik sam
    x[int(10 * sr):int(10.8 * sr)] = 0.5  # oba
    for zamijeni in (False, True):
        t, pd, pn = G.vjerojatnost_drugog(_Sesija(zamijeni), x, 2.0, 14.0)
        assert len(t) == len(pd) == len(pn) and t[0] >= 2.0 and t[-1] < 14.0
        sam = (t > 6.1) & (t < 6.9)
        preko = (t > 10.1) & (t < 10.7)
        mirno = (t > 3) & (t < 5.5)
        assert pd[sam].min() > 0.9 and pn[sam].max() < 0.1
        assert pd[preko].min() > 0.9 and pn[preko].min() > 0.9
        assert pd[mirno].max() < 0.1 and pn[mirno].min() > 0.9


def _glas(vektori):
    """Lažni CAM++: glas komada = govornik razine koja prevladava u [od, do) (0,3 → 1, inače 0)."""
    vidio = []

    def glas(ex, samples, od, do):
        vidio.append((round(od, 2), round(do, 2)))
        d = samples[int(od * G.SR):int(do * G.SR)]
        drugi = float((np.abs(d - 0.3) < 0.01).mean() + (np.abs(d - 0.5) < 0.01).mean())
        return vektori[1] if drugi >= 0.5 else vektori[0]
    return glas, vidio


def test_podijeli_izreze_kratki_odgovor(monkeypatch):
    sr = G.SR
    x = np.zeros(sr * 30, np.float32)
    x[0:sr * 12] = 0.1
    x[int(5 * sr):int(5.8 * sr)] = 0.3    # „da” drugoga unutar odsječka govornika 0
    x[int(9 * sr):int(9.6 * sr)] = 0.5    # „mhm” preko njegova govora
    x[sr * 15:sr * 25] = 0.1
    raw = [(0.0, 12.0, 0), (12.5, 14.0, 1), (15.0, 25.0, 1)]
    e = np.eye(4, dtype=np.float32)
    cent = {0: e[0], 1: e[1]}
    glas, vidio = _glas(e)
    monkeypatch.setattr(G, "_embed", glas)
    monkeypatch.setenv(G.PODJELA_ENV, "1")
    info = {}
    out = G.podijeli(x, x, raw, cent, sesija=_Sesija(), ex=object(), info=info)
    od = [s for s in out if s[2] == 0]
    novi = [s for s in out if s not in raw and s[2] == 1]
    # sam → izrezan iz odsječka; preko → dodan u preklopu, odsječak 0 ostaje cijel od 5,8 s dalje
    assert len(novi) == 2
    rez = min(novi)
    assert abs(rez[0] - 5.0) < 0.1 and abs(rez[1] - 5.8) < 0.1
    assert od[0][0] == 0.0 and abs(od[0][1] - rez[0]) < 1e-6 and abs(od[1][0] - rez[1]) < 1e-6 and od[1][1] == 12.0
    preko = max(novi)
    assert abs(preko[0] - 9.0) < 0.1 and abs(preko[1] - 9.6) < 0.1
    assert info["podjela"]["komada"] == 2 and info["podjela"]["u_preklopu"] == 1
    assert info["podjela"]["pregledano_s"] == 22.0   # 12,5–14 je kratak (< 2 s); odsječak 15–25 nema drugoga
    # glas kratkog komada (0,6–0,8 s) iz 1 s, unutar odsječka
    assert all(0.0 <= a and b <= 12.0 and b - a >= 0.99 for a, b in vidio)
    json.dumps(info)
    # preklop > 1 = uvijek izreži
    monkeypatch.setenv(G.PODJELA_ENV, "0.5/0.05/2")
    out2 = G.podijeli(x, x, raw, cent, sesija=_Sesija(), ex=object())
    assert len([s for s in out2 if s[2] == 0 and s[0] < 12]) == 3
    # isključeno: isti odsječci
    monkeypatch.delenv(G.PODJELA_ENV)
    assert G.podijeli(x, x, raw, cent, sesija=_Sesija(), ex=object()) == raw


def test_podijeli_oprezno(monkeypatch):
    """Ne dijeli kad je glas komada njegov (drugi lokalni govornik je ista osoba), kad tuđi odsječak već pokriva
    komad, kad odsječak nije u `samo` (npr. dopunjen), ni s jednim govornikom."""
    sr = G.SR
    x = np.zeros(sr * 20, np.float32)
    x[0:sr * 12] = 0.1
    x[int(5 * sr):int(5.8 * sr)] = 0.3
    e = np.eye(4, dtype=np.float32)
    raw = [(0.0, 12.0, 0), (14.0, 19.0, 1)]
    monkeypatch.setenv(G.PODJELA_ENV, "1")
    # glas komada isti kao njegov → ostaje
    monkeypatch.setattr(G, "_embed", lambda ex, s, od, do: e[0])
    info = {}
    assert G.podijeli(x, x, raw, {0: e[0], 1: e[1]}, sesija=_Sesija(), ex=object(), info=info) == raw
    assert info["podjela"]["kandidata"] == 1 and info["podjela"]["odbijeno"] == 1
    # glas tek malo bliži drugome (< razlika) → ostaje
    v = G._unit(e[0] + 1.05 * e[1])
    monkeypatch.setattr(G, "_embed", lambda ex, s, od, do: v)
    assert G.podijeli(x, x, raw, {0: e[0], 1: e[1]}, sesija=_Sesija(), ex=object()) == raw
    glas, _ = _glas(e)
    monkeypatch.setattr(G, "_embed", glas)
    # tuđi odsječak već pokriva komad (preklop iz prve segmentacije)
    raw2 = raw + [(4.9, 5.9, 1)]
    assert G.podijeli(x, x, raw2, {0: e[0], 1: e[1]}, sesija=_Sesija(), ex=object()) == sorted(raw2)
    # samo odsječci iz `samo`
    assert G.podijeli(x, x, raw, {0: e[0], 1: e[1]}, sesija=_Sesija(), ex=object(), samo=[raw[1]]) == raw
    # jedan govornik: nema kome dati
    assert G.podijeli(x, x, raw, {0: e[0]}, sesija=_Sesija(), ex=object()) == raw


def test_diarize_podjela_samo_s_prekidacem(monkeypatch):
    raw = [(0.0, 2.0, 0), (3.0, 5.0, 1)]
    monkeypatch.setattr(G, "_sherpa", lambda *a, **k: list(raw))
    monkeypatch.setattr(G, "_embedder", lambda *a: None)
    monkeypatch.setattr(G, "_segment_embeddings", lambda ex, s, r: [np.eye(2, dtype=np.float32)[k] for *_, k in r])
    monkeypatch.setattr(G, "refine", lambda s, r, *a, **k: r)
    monkeypatch.setattr(G, "_sesija_segmentacije", lambda *a: "sesija")
    zvali = []

    def lazna(samples, z, r, cent, *a, **k):
        zvali.append((z, sorted(cent), k.get("samo"), k.get("sesija")))
        return r + [(1.0, 1.5, 1)]
    monkeypatch.setattr(G, "podijeli", lazna)
    monkeypatch.setattr(G, "dopuni", lambda s, z, r, *a, **k: r + [(2.2, 2.8, 0)])
    x = np.zeros(G.SR * 6, np.float32)
    y = np.ones(G.SR * 6, np.float32)
    monkeypatch.delenv(G.PODJELA_ENV, raising=False)
    monkeypatch.delenv(G.DOPUNA_ENV, raising=False)
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"))) == 2 and not zvali
    monkeypatch.setenv(G.PODJELA_ENV, "1")
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"), samples_seg=y)) == 3
    assert zvali[0][0] is y and zvali[0][1] == [0, 1] and zvali[0][2] == raw and zvali[0][3] is None
    # uz dopunu: dijele jednu sesiju, a dijele se samo odsječci prije dopune
    out = G.diarize(x, n_speakers=2, models=("s", "e"), dopuna={"prag": 0.3, "min_slicnost": 0.1})
    assert len(out) == 4 and zvali[1][2] == raw and zvali[1][3] == "sesija"
    # main predaje postavke; False = ne, bez obzira na prekidač
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"), podjela=False)) == 2 and len(zvali) == 2


def _modeli():
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return None
    p = G.models_dir()
    return p if (p / "segmentacija.onnx").exists() and (p / "glas_campplus.onnx").exists() else None


@pytest.mark.skipif(_modeli() is None, reason="modeli za govornike nisu skinuti")
def test_pravi_model_tisina_bez_lazne_podjele(monkeypatch):
    """Pravi modeli na razgovoru iz fixtures (tišina, rečenice odvojene pauzom): odsječci se pregledaju, ali nijedan
    se ne dijeli."""
    from transcribe import load_audio
    x = load_audio(FIX / "razgovor.m4a", G.SR)
    monkeypatch.setenv(G.PODJELA_ENV, "1")
    monkeypatch.delenv(G.DOPUNA_ENV, raising=False)
    info = {}
    G.diarize(x, n_speakers=3, info=info, dopuna=False)
    assert info["podjela"]["pregledano_s"] > 30 and info["podjela"]["komada"] == 0


@pytest.mark.skipif(_modeli() is None, reason="modeli za govornike nisu skinuti")
def test_pravi_model_upad_u_buci(monkeypatch):
    """Kratki „Točno tako.” trećeg glasa bez pauze usred tuđeg govora, u tutnjavi (crveni šum) 5 dB: prva
    segmentacija ga spoji u tuđi odsječak; podjela ne smije dodati ništa izvan upada, a ono što doda je drugi glas."""
    from transcribe import load_audio
    x = load_audio(FIX / "razgovor.m4a", G.SR)
    c = lambda a, b: x[int(a * G.SR):int(b * G.SR)]   # noqa: E731
    y = np.concatenate([c(0.3, 5.2), c(31.25, 32.5), c(9.6, 13.6), c(32.85, 37.3), c(5.5, 54.6)])
    upad = (4.9, 6.15)
    w = np.random.default_rng(0).standard_normal(len(y))
    n = np.empty(len(y))
    acc = 0.0
    for i, v in enumerate(w):   # crveni šum (tutnjava): n[i] = 0,98 · n[i−1] + w[i], bez scipyja
        acc = 0.98 * acc + v
        n[i] = acc
    n = n.astype(np.float32)
    y = (y + n / np.sqrt((n ** 2).mean()) * np.sqrt((y ** 2).mean()) / 10 ** (5 / 20)).astype(np.float32)
    monkeypatch.setenv(G.PODJELA_ENV, "0.5/0.05/2")
    info = {}
    out = G.diarize(y, n_speakers=3, info=info, dopuna=False)
    monkeypatch.setenv(G.PODJELA_ENV, "0")
    prije = G.diarize(y, n_speakers=3, dopuna=False)
    novi = [s for s in out if s not in prije]
    dug = [k for s, e, k in prije if s <= upad[0] and e >= upad[1]]
    for s, e, k in novi:
        if (e - s) < 3:   # novi komad drugoga, ne ostatak izrezanog odsječka
            assert s >= upad[0] - 0.5 and e <= upad[1] + 0.5 and (not dug or k != dug[0])


def test_skill_i_mjerenje():
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_PODJELA" in skill
    mj = (ROOT / "tests" / "mjerenje_govornika.py").read_text(encoding="utf-8")
    assert 'gr["podjela"]' in mj


def test_mjerenje_podjela_kratkih():
    import mjerenje_govornika as M
    popis = [{"s": 5.0, "e": 5.8, "uzrok": "u tuđem odsječku"}, {"s": 9.0, "e": 9.5, "uzrok": "u tuđem odsječku"},
             {"s": 20.0, "e": 20.6, "uzrok": "u tuđem odsječku"}, {"s": 30.0, "e": 30.5, "uzrok": "svoj odsječak"}]
    kand = [[4.9, 5.7, 0, 1, 0.12, True], [9.3, 9.4, 0, 0, 0.0, False], [19.9, 20.5, 1, 0, 0.01, False],
            [30.0, 30.5, 0, 1, 0.3, True]]
    pk = M.podjela_kratkih(popis, kand)
    assert {k: pk[k] for k in ("u_tudjem", "nadeno", "prihvaceno")} == {"u_tudjem": 3, "nadeno": 2, "prihvaceno": 1}
    pk = M.podjela_kratkih(popis, None)
    assert {k: pk[k] for k in ("u_tudjem", "nadeno", "prihvaceno")} == {"u_tudjem": 3, "nadeno": 0, "prihvaceno": 0}
    # bez oznake preklopa (VoxPopuli) nijedna se ne broji kao „bez preklopa”
    assert pk["u_tudjem_bez_preklopa"] == 0
