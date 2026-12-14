"""M19.1b3: druga provjera (refine) u buci — prag prebacivanja prema pouzdanosti glasa (mjerni prekidač
SHOFE_GOVORNICI_REFINE=pouzdanost; zadano ostaje prag 0,05)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import govornici  # noqa: E402
import mjerenje_grupiranja as mgr  # noqa: E402


def _razgovor(sum_, seed=0, n=120, dim=32, m=4, slicni=2.0, traj=(1.2, 6.0)):
    """m govornika naizmjence, savršeno grupirani (oznaka = pravi govornik); glasovi govornika međusobno slični
    (zajednički smjer, kao u buci auta), glas odsječka = pravi + šum."""
    rng = np.random.default_rng(seed)
    zaj = govornici._unit(rng.normal(size=dim))
    gl = [govornici._unit(slicni * zaj + govornici._unit(rng.normal(size=dim))) for _ in range(m)]
    raw, embs, t = [], [], 0.0
    for i in range(n):
        g = i % m
        d = float(rng.uniform(*traj))
        raw.append((t, t + d, g))
        embs.append(govornici._unit(gl[g] + sum_ * rng.normal(size=dim) / np.sqrt(dim)))
        t += d + 0.2
    return raw, embs


def _krivo(raw, out):
    return sum(a[2] != b[2] for a, b in zip(raw, out))


def test_slicnost_dugih_tisina_i_buka():
    tiho, et = _razgovor(0.4)
    buka, eb = _razgovor(1.2)
    st, sb = govornici.slicnost_dugih(tiho, et), govornici.slicnost_dugih(buka, eb)
    assert st > 0.85 and sb < 0.75
    assert govornici.slicnost_dugih(tiho[:4], et[:4]) is None       # premalo dugih odsječaka
    assert govornici.slicnost_dugih(tiho, [None] * len(tiho)) is None


def test_refine_u_buci_ne_kvari_savrseno_grupirane(monkeypatch):
    raw, embs = _razgovor(1.2, seed=2)
    monkeypatch.delenv(govornici.REFINE_ENV, raising=False)
    staro = _krivo(raw, govornici.refine(None, raw, None, embs=embs))      # zadano: prag 0,05
    monkeypatch.setenv(govornici.REFINE_ENV, "pouzdanost")
    info = {}
    novo = _krivo(raw, govornici.refine(None, raw, None, embs=embs, info=info))
    assert staro >= 4 and novo <= staro // 3
    r = info["refine"]
    assert r["nacin"] == "pouzdanost" and r["buka_dodatak"] > 0.1 and r["prebaceno"] == novo
    assert r["slicnost_dugih"] < 0.75


def test_refine_u_tisini_i_dalje_vrati_krivo_grupirani_odsjecak(monkeypatch):
    monkeypatch.setenv(govornici.REFINE_ENV, "pouzdanost")
    raw, embs = _razgovor(0.4, seed=5)
    krivo = list(raw)
    for i in (10, 31, 52):                       # tri odsječka pripisana drugome
        s, e, g = krivo[i]
        krivo[i] = (s, e, (g + 1) % 4)
    info = {}
    out = govornici.refine(None, krivo, None, embs=embs, info=info)
    assert [out[i][2] for i in (10, 31, 52)] == [raw[i][2] for i in (10, 31, 52)]
    assert info["refine"]["buka_dodatak"] == 0.0


def test_refine_kratki_odsjecak_treba_jasniju_razliku(monkeypatch):
    # dva govornika čista; odsječak od 1 s glasom tek malo bližim drugome (0,1) — u tišini ostaje (prag 0,05 + 0,2)
    a, b = np.zeros(8), np.zeros(8)
    a[0], b[1] = 1.0, 1.0
    raw = [(i * 5.0, i * 5.0 + 4.0, i % 2) for i in range(10)] + [(60.0, 61.0, 0)]
    embs = [a if i % 2 == 0 else b for i in range(10)]
    v = govornici._unit(np.array([0.66, 0.75, 0, 0, 0, 0, 0, 0]))
    embs.append(v)
    monkeypatch.setenv(govornici.REFINE_ENV, "pouzdanost")
    assert govornici.refine(None, raw, None, embs=embs)[-1][2] == 0
    monkeypatch.delenv(govornici.REFINE_ENV)
    assert govornici.refine(None, raw, None, embs=embs)[-1][2] == 1        # zadano: prag 0,05


def test_refine_postavke(monkeypatch):
    monkeypatch.delenv(govornici.REFINE_ENV, raising=False)
    assert govornici._refine_postavke() is None                            # zadano: Markov Shofe isti
    for v in ("1", "pouzdanost"):
        monkeypatch.setenv(govornici.REFINE_ENV, v)
        assert govornici._refine_postavke() == {"tiho": 0.8, "k": 2.0, "trajanje": 0.2}
    for v in ("0", "staro", "off"):
        monkeypatch.setenv(govornici.REFINE_ENV, v)
        assert govornici._refine_postavke() is None
    monkeypatch.setenv(govornici.REFINE_ENV, "0.75,3,0.1")
    assert govornici._refine_postavke() == {"tiho": 0.75, "k": 3.0, "trajanje": 0.1}
    raw, embs = _razgovor(0.4)
    monkeypatch.setenv(govornici.REFINE_ENV, "staro")
    info = {}
    govornici.refine(None, raw, None, embs=embs, info=info)
    assert info["refine"]["nacin"] == "staro" and info["refine"]["buka_dodatak"] == 0.0


def test_mjerenje_savrsene_skupine_i_nacin(tmp_path):
    raw, embs = _razgovor(1.2, seed=2)
    rec = [{"s": s, "e": e, "govornik": "ABCD"[g]} for s, e, g in raw]
    meta = {"ref": {"recenice": rec}, "odsjecci": [[s, e, "ABCD"[g]] for s, e, g in raw]}
    sitni = [(s, e, 7) for s, e, _ in raw]             # sitno grupiranje sve u jedan grozd
    sav = mgr.savrsene_skupine(meta, sitni)
    assert [g for *_, g in sav] == ["ABCD"[g] for *_, g in raw]
    dump = govornici.spremi_glasove(raw, embs, 4, put=str(tmp_path / "d.npz"))
    p = mgr.spremi_paket(tmp_path / "paket_y_savrseni.npz", dump, {"recenice": rec}, "y", "savrseni")
    tab, zapisi = mgr.usporedi([p], ["zadano", "refine_pouzdanost"])
    z = {x["nacin"]: x for x in zapisi}
    assert z["zadano"]["savrsene"] == 1.0
    assert z["refine_pouzdanost"]["savrsene_refine"] > z["zadano"]["savrsene_refine"]
    assert "savršene skupine → refine" in tab
    assert mgr._prekidaci("refine_pouzdanost") == {govornici.REFINE_ENV: "pouzdanost"}


def test_workflow_skill_i_diarize():
    wf = (ROOT / ".github" / "workflows" / "grupiranje.yml").read_text(encoding="utf-8")
    assert "zadano,refine_pouzdanost" in wf and """'["vox"]'""" in wf
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_REFINE" in skill
    src = (ROOT / "shofe-montaza" / "scripts" / "govornici.py").read_text(encoding="utf-8")
    assert "embs=embs, info=info)" in src.split("def diarize")[1].split("\ndef ")[0]
