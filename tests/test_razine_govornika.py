"""M19.1b: gdje se u buci gubi točnost govornika — razine lanca govornici.py i savršeni odsječci (mjerni prekidač)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import govornici  # noqa: E402
import mjerenje_govornika as M  # noqa: E402

# četiri duge rečenice bez preklopa: A 0–4 s, B 5–9 s, A 10–14 s, C 15–19 s
REC = [{"s": 0.0, "e": 4.0, "govornik": "A", "preklop": 0.0}, {"s": 5.0, "e": 9.0, "govornik": "B", "preklop": 0.0},
       {"s": 10.0, "e": 14.0, "govornik": "A", "preklop": 0.0}, {"s": 15.0, "e": 19.0, "govornik": "C", "preklop": 0.0}]
RIJECI = [{"t": "x", "s": r["s"] + i, "e": r["s"] + i + 0.9, "govornik": r["govornik"]} for r in REC for i in range(4)]
REF = {"trajanje": 20.0, "preklop_prag": 0.2, "recenice": REC, "rijeci": RIJECI}


def _gov(sitni, grupirani, konacni):
    return {"govornici": [{"id": g} for g in sorted({x[2] for x in konacni})],
            "odsjecci": [{"od": a, "do": b, "govornik": g} for a, b, g in konacni],
            "grupiranje": {"sitni_odsjecci": [list(x) for x in sitni],
                           "grupirani_odsjecci": [list(x) for x in grupirani]}}


def test_glas_odsjecka():
    refs = [(0.0, 4.0, "A"), (3.0, 9.0, "B"), (10.0, 14.0, "A")]
    assert M.glas_odsjecka([(0.5, 3.5), (3.6, 8.0), (9.0, 9.9), (10.0, 30.0, 7)], refs) == ["A", "B", None, "A"]
    # savršeni odsječci iz riječi (pauze < 0,5 s spojene) — granice rečenica
    assert M._referentni_odsjecci(REF) == [(0.0, 3.9, "A"), (5.0, 8.9, "B"), (10.0, 13.9, "A"), (15.0, 18.9, "C")]
    assert M._referentni_odsjecci({"recenice": REC})[1] == (5.0, 9.0, "B")


def test_razine_lanca_pokazu_korak_koji_gubi():
    # segmentacija ne nađe C (15–19 s); sitni grozd 1 miješa B i drugi A; grupiraj spoji 0 i 2 (A) pa refine ništa
    sitni = [(0.0, 4.0, 0), (5.0, 9.0, 1), (10.0, 14.0, 1)]
    grupirani = [(0.0, 4.0, 0), (5.0, 9.0, 1), (10.0, 14.0, 1)]
    konacni = [(0.0, 4.0, "G1"), (5.0, 9.0, "G2"), (10.0, 14.0, "G1")]
    r = M.razine_lanca(REF, _gov(sitni, grupirani, konacni))
    assert r["segmentacija"]["tocno_duge_bez_preklopa"] == 0.75 and r["segmentacija"]["bez_govornika"] == 1
    assert r["sitno"]["tocno_duge_bez_preklopa"] == 0.5        # grozd 1 → po većini jedan glas, druga rečenica kriva
    assert r["grupirano"]["tocno_duge_bez_preklopa"] == 0.5
    assert r["konacno"]["tocno_duge_bez_preklopa"] == 0.75     # refine je popravio
    assert r["konacno"]["po_glasu"] == {"A": 1.0, "B": 1.0, "C": 0.0}
    assert r["sitnih_grozdova"] == 2 and r["sitnih_odsjecaka"] == 3 and r["govora_s"] == pytest.approx(15.6)
    assert "segmentacija 75 % · 1 → sitno 50 % · 1 → grupirano 50 % · 1 → konacno 75 % · 1" in M.ispis_razina(r)
    # bez dijagnostike (stari govornici.json) nema razina; bez grupirani_odsjecci nema te razine
    assert M.razine_lanca(REF, {"odsjecci": []}) is None
    g = _gov(sitni, grupirani, konacni)
    del g["grupiranje"]["grupirani_odsjecci"]
    assert "grupirano" not in M.razine_lanca(REF, g)


def test_tablica_razina():
    sitni = [(0.0, 4.0, 0), (5.0, 9.0, 1), (10.0, 14.0, 0), (15.0, 19.0, 2)]
    gov = _gov(sitni, sitni, [(a, b, f"G{k + 1}") for a, b, k in sitni])
    r = M.razine_lanca(REF, gov)
    z = {"ime": "EN2002a_buka10", "rezultati": [{"broj": "zadan", "razine": r}, {"broj": "auto"}],
         "savrseni": [{"grozdovi": "sherpa", "broj": "zadan", "razine": r},
                      {"grozdovi": "savrseni", "broj": "zadan", "razine": None}]}
    t = M.tablica_razina([z])
    assert "| EN2002a_buka10 | zadan | 100 % (0) | 100 % (0) | 100 % (0) | 100 % (0) | 100 % | — | " \
           "A100 B100 C100 | A100 B100 C100 | 3 |" in t
    assert t.count("\n") == 2   # zaglavlje, crta, jedan redak (auto bez razina se preskače)
    assert M.tablica_razina([{"ime": "x", "rezultati": [{"broj": "auto"}]}]) == ""


def test_zadani_odsjecci_prekidac(tmp_path, monkeypatch):
    monkeypatch.delenv(govornici.ODSJECCI_ENV, raising=False)
    assert govornici.zadani_odsjecci() is None      # Markov Shofe: segmentacija sherpa-onnxa
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"grozdovi": "savrseni", "odsjecci": [[5, 9, "B"], [0, 4, "A"]]}), encoding="utf-8")
    monkeypatch.setenv(govornici.ODSJECCI_ENV, str(p))
    assert govornici.zadani_odsjecci() == {"odsjecci": [(0.0, 4.0, "A"), (5.0, 9.0, "B")], "grozdovi": "savrseni"}


def _lazni_glas(monkeypatch, glas_u):
    """Glas odsječka = jedinični vektor govornika koji govori u sredini odsječka (bez modela)."""
    baza = {"A": np.array([1, 0, 0, 0], np.float32), "B": np.array([0, 1, 0, 0], np.float32),
            "C": np.array([0, 0, 1, 0], np.float32)}
    monkeypatch.setattr(govornici, "_embedder", lambda *a, **k: None)
    monkeypatch.setattr(govornici, "_embed", lambda ex, x, od, do, **k: baza[glas_u((od + do) / 2)])


def test_sitno_iz_odsjecaka(monkeypatch):
    pytest.importorskip("sherpa_onnx")
    glas_u = lambda t: "A" if t < 4.5 or 10 <= t < 14.5 else ("B" if t < 10 else "C")
    _lazni_glas(monkeypatch, glas_u)
    x = np.zeros(20 * govornici.SR, np.float32)
    ods = [(0.0, 4.0, "A"), (5.0, 9.0, "B"), (10.0, 14.0, "A"), (14.2, 14.4, "A"), (14.5, 14.9, "C"),
           (15.0, 19.0, "C")]
    info = {}
    raw = govornici.sitno_iz_odsjecaka(x, {"odsjecci": ods, "grozdovi": "sherpa"}, "m", 1, info=info)
    # prekratki (< MIN_GOVOR) izbačen, kratki (< 1 s) ide najbližem prosječnom glasu
    assert len(raw) == 5 and info["zadani_odsjecci"] == {"broj": 5, "grozdovi": "sherpa", "sitnih": 3}
    lab = {s: k for s, e, k in raw}
    assert lab[0.0] == lab[10.0] != lab[5.0] and lab[14.5] == lab[15.0] != lab[0.0]
    sav = govornici.sitno_iz_odsjecaka(x, {"odsjecci": ods, "grozdovi": "savrseni"}, "m", 1)
    assert [k for *_, k in sav] == [0, 1, 0, 2, 2]


def test_diarize_sa_savrsenim_odsjeccima(tmp_path, monkeypatch):
    """Cijeli lanac (sitno → grupiraj → refine) sa zadanim odsječcima i bez sherpa segmentacije."""
    pytest.importorskip("sherpa_onnx")
    glas_u = lambda t: "A" if t < 4.5 or 10 <= t < 14.5 else ("B" if t < 10 else "C")
    _lazni_glas(monkeypatch, glas_u)
    monkeypatch.setattr(govornici, "_sherpa", lambda *a, **k: pytest.fail("segmentacija se ne smije zvati"))
    p = tmp_path / "o.json"
    ods = [[0, 4, "A"], [5, 9, "B"], [10, 14, "A"], [15, 19, "C"]] * 1
    p.write_text(json.dumps({"grozdovi": "sherpa", "odsjecci": ods}), encoding="utf-8")
    monkeypatch.setenv(govornici.ODSJECCI_ENV, str(p))
    monkeypatch.setenv("SHOFE_GOVORNICI_DIJAG", "1")
    info = {}
    raw = govornici.diarize(np.zeros(20 * govornici.SR, np.float32), n_speakers=3, models=("s", "e"), threads=1,
                            info=info)
    seg = govornici.relabel(raw)
    assert [s["govornik"] for s in seg] == ["G1", "G2", "G1", "G3"]
    assert info["zadani_odsjecci"]["broj"] == 4 and len(info["grupirani_odsjecci"]) == 4
    assert len(info["sitni_odsjecci"]) == 4


def test_workflow_savrseni():
    w = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert 'SAV="--savrseni"' in w and "$AMI_BUCNI $PRVI" in w
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_ODSJECCI" in s
