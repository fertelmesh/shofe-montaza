"""M19.1b4c: dopuna propuštenog govora — segmentation-3.0 vlastitim pokretanjem samo u rupama između odsječaka,
s nižim pragom govora, i pripisivanje nađenog komada najbližem prosječnom glasu (mjerni prekidač
SHOFE_GOVORNICI_DOPUNA; zadano isključeno)."""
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
    monkeypatch.delenv(G.DOPUNA_ENV, raising=False)
    assert G._dopuna_postavke() is None
    # 0.99.53: zadano samo u buci (kad se uključi filtar zbog tutnjave)
    assert G._dopuna_postavke(u_buci=True) == {"prag": G.DOPUNA_PRAG, "min_slicnost": G.DOPUNA_MIN_SLICNOST}
    for v in ("0", "ne", "staro"):
        monkeypatch.setenv(G.DOPUNA_ENV, v)
        assert G._dopuna_postavke() is None and G._dopuna_postavke(u_buci=True) is None
    monkeypatch.setenv(G.DOPUNA_ENV, "1")
    assert G._dopuna_postavke() == {"prag": G.DOPUNA_PRAG, "min_slicnost": G.DOPUNA_MIN_SLICNOST}
    monkeypatch.setenv(G.DOPUNA_ENV, "0.2")
    assert G._dopuna_postavke()["prag"] == 0.2
    monkeypatch.setenv(G.DOPUNA_ENV, "0.25;0.3")
    assert G._dopuna_postavke() == {"prag": 0.25, "min_slicnost": 0.3}
    monkeypatch.setenv(G.DOPUNA_ENV, "7")   # besmislen prag → zadani
    assert G._dopuna_postavke()["prag"] == G.DOPUNA_PRAG


def test_rupe_i_prozori():
    raw = [(1.0, 3.0, 0), (2.5, 4.0, 1), (4.2, 6.0, 0), (9.0, 30.0, 1)]
    assert G.rupe(raw, 31.0) == [(0.0, 1.0), (6.0, 9.0), (30.0, 31.0)]   # 4,0–4,2 prekratka
    assert G.rupe([], 5.0) == [(0.0, 5.0)]
    # kratka rupa: jedan prozor u sredini; na početku i kraju snimke ne izlazi van
    assert G._prozori_rupe(6.0, 9.0, 60.0) == [2.5]
    assert G._prozori_rupe(0.0, 1.0, 60.0) == [0.0]
    assert G._prozori_rupe(55.0, 59.0, 60.0) == [50.0]
    assert G._prozori_rupe(1.0, 3.0, 4.0) == [0.0]   # snimka kraća od prozora
    # duga rupa: prozori s pomakom 5 s pokriju je cijelu
    p = G._prozori_rupe(20.0, 47.0, 100.0)
    assert p[0] == 19.0 and p[-1] + 10 >= 48.0 and all(b - a == 5.0 for a, b in zip(p, p[1:]))


def test_komadi_govora():
    k = G.SEG_POMAK / G.SR
    t = np.arange(0, 3, k)
    p = np.zeros_like(t)
    p[(t > 0.5) & (t < 1.0)] = 0.35     # tihi govor iznad praga 0,3
    p[(t > 1.15) & (t < 1.5)] = 0.9     # nakon prekida 0,15 s → isti komad
    p[(t > 2.0) & (t < 2.2)] = 0.9      # prekratko
    kom = G.komadi_govora(t, p, 0.3)
    assert len(kom) == 1 and abs(kom[0][0] - 0.5) < 0.03 and abs(kom[0][1] - 1.5) < 0.03
    assert G.komadi_govora(t, p, 0.5) == []   # bez spajanja s tihim dijelom prvi komad je < 0,4 s


class _Sesija:
    """Lažni segmentation-3.0: govor (1 − p(nitko)) = 0,4 gdje je zvuk glasan, inače ~0."""

    class _Ulaz:
        name = "x"

    def get_inputs(self):
        return [self._Ulaz()]

    def run(self, _, ulaz):
        x = ulaz["x"][0, 0]
        n = (len(x) - G.SEG_POLJE) // G.SEG_POMAK + 1
        y = np.full((n, 7), -30.0, np.float32)
        for i in range(n):
            a = i * G.SEG_POMAK
            glasno = float(np.abs(x[a:a + G.SEG_POLJE]).mean()) > 0.05
            y[i, 0] = np.log(0.6 if glasno else 0.999)
        return [y[None]]


def test_dopuni_pripise_najblizem_glasu(monkeypatch):
    """Rupa s tihim govorom (lažna segmentacija: 0,4 > prag 0,3) dobije govornika najbližeg glasa; rupa bez
    govora ostane prazna; glas nesličan svima (< min_slicnost) se ne pripiše."""
    sr = G.SR
    x = np.zeros(sr * 30, np.float32)
    x[int(12.2 * sr):int(13.4 * sr)] = 0.2    # propušten govor u rupi 10–15 s
    x[int(21.0 * sr):int(21.8 * sr)] = 0.2    # još jedan u rupi 20–25 s, ali glas nikome sličan
    raw = [(0.0, 10.0, 0), (15.0, 20.0, 1), (25.0, 30.0, 0)]
    a, b = np.eye(4, dtype=np.float32)[0], np.eye(4, dtype=np.float32)[1]
    embs = [a, b, a]
    vidio = []

    def lazni_glas(ex, samples, od, do):
        vidio.append((round(od, 2), round(do, 2)))
        return b if od < 18 else np.eye(4, dtype=np.float32)[3]
    monkeypatch.setattr(G, "_embed", lazni_glas)
    monkeypatch.setenv(G.DOPUNA_ENV, "1")
    info = {}
    out = G.dopuni(x, x, raw, embs, None, None, sesija=_Sesija(), ex=object(), info=info)
    novi = [s for s in out if s not in raw]
    assert len(novi) == 1 and novi[0][2] == 1
    assert abs(novi[0][0] - 12.2) < 0.1 and abs(novi[0][1] - 13.4) < 0.1
    assert info["dopuna"]["komada"] == 1 and info["dopuna"]["odbijeno"] == 1 and info["dopuna"]["rupa_s"] == 10.0
    # kratki komad (0,8 s): glas iz 1 s, ali samo unutar rupe
    od, do = vidio[1]
    assert 20.0 <= od and do <= 25.0 and do - od >= 0.99
    json.dumps(info)   # ide u govornici.json
    # isključeno: isti odsječci
    monkeypatch.delenv(G.DOPUNA_ENV)
    assert G.dopuni(x, x, raw, embs, None, None, sesija=_Sesija(), ex=object()) == raw


def test_diarize_dopuna_samo_s_prekidacem(monkeypatch):
    raw = [(0.0, 2.0, 0), (3.0, 5.0, 1)]
    monkeypatch.setattr(G, "_sherpa", lambda *a, **k: list(raw))
    monkeypatch.setattr(G, "_embedder", lambda *a: None)
    monkeypatch.setattr(G, "_segment_embeddings", lambda ex, s, r: [np.eye(2, dtype=np.float32)[k] for *_, k in r])
    monkeypatch.setattr(G, "refine", lambda s, r, *a, **k: r)
    zvali = []
    monkeypatch.setattr(G, "dopuni", lambda s, z, r, *a, **k: zvali.append(z) or r + [(2.2, 2.8, 0)])
    x = np.zeros(G.SR * 6, np.float32)
    y = np.ones(G.SR * 6, np.float32)
    monkeypatch.delenv(G.DOPUNA_ENV, raising=False)
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"))) == 2 and not zvali
    monkeypatch.setenv(G.DOPUNA_ENV, "1")
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"), samples_seg=y)) == 3
    assert zvali[0] is y   # traži govor u zvuku za segmentaciju (očišćenom)
    # main predaje postavke (zadano u buci); False = ne, bez obzira na prekidač
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"), dopuna=False)) == 2 and len(zvali) == 1
    monkeypatch.delenv(G.DOPUNA_ENV)
    assert len(G.diarize(x, n_speakers=2, models=("s", "e"), dopuna={"prag": 0.3, "min_slicnost": 0.1})) == 3


def _modeli():
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return None
    p = G.models_dir() / "segmentacija.onnx"
    return p if p.exists() else None


@pytest.mark.skipif(_modeli() is None, reason="model segmentacije nije skinut")
def test_pravi_model_vjerojatnost_govora():
    """Pravi segmentation-3.0 na razgovoru iz fixtures: u rečenicama govor, u tišini između njih ne."""
    from transcribe import load_audio
    raz = json.loads((FIX / "razgovor.json").read_text(encoding="utf-8"))
    x = load_audio(FIX / "razgovor.m4a", G.SR)
    s = G._sesija_segmentacije(_modeli(), 2)
    t, p = G.vjerojatnost_govora(s, x, 0.0, len(x) / G.SR)
    assert len(t) == len(p) and np.all(np.diff(t) > 0)
    unutra = np.zeros(len(t), bool)
    blizu = np.zeros(len(t), bool)
    for r in raz["recenice"]:
        unutra |= (t >= r["od"] + 0.3) & (t <= r["do"] - 0.3)
        blizu |= (t >= r["od"] - 0.5) & (t <= r["do"] + 0.5)
    assert float(np.median(p[unutra])) > 0.8
    if (~blizu).sum() > 20:
        assert float(np.median(p[~blizu])) < 0.3


def test_workflow_i_skill():
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_DOPUNA" in skill
    src = (ROOT / "shofe-montaza" / "scripts" / "govornici.py").read_text(encoding="utf-8")
    assert "DOPUNA_ENV" in src and "import onnxruntime" in src
