"""M19.1a: mjerenje modela glasa (tests/mjerenje_glasa.py) — ocjena bez modela, sintetski glasovi."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_glasa as mg  # noqa: E402


def _seg(s, d, g):
    return {"s": s, "e": s + d, "govornik": g}


def _skup(sum_=0.0, sjeme=0, n=40):
    """Tri govornika, glas = smjer govornika + šum; duljine 0,6–6 s."""
    rng = np.random.default_rng(sjeme)
    smjer = {g: rng.normal(size=16) for g in "ABC"}
    segs, E, t = [], [], 0.0
    for i in range(n):
        g = "ABC"[i % 3]
        d = [0.6, 1.5, 3.0, 6.0][i % 4]
        segs.append(_seg(t, d, g))
        v = smjer[g] + sum_ * rng.normal(size=16)
        E.append(v / np.linalg.norm(v))
        t += d + 0.5
    return segs, np.array(E)


def test_odsjecci_bez_preklopa_i_prekratkih():
    ref = {"preklop_prag": 0.2, "recenice": [
        {"s": 0, "e": 3, "govornik": "A", "preklop": 0.0},
        {"s": 3, "e": 3.3, "govornik": "B", "preklop": 0.0},     # prekratko
        {"s": 4, "e": 8, "govornik": "B", "preklop": 0.5},       # u preklopu
        {"s": 9, "e": 10, "govornik": "C", "preklop": 0.1}]}
    assert [x["govornik"] for x in mg.odsjecci(ref)] == ["A", "C"]


def test_eer():
    assert mg.eer([0.9, 0.8, 0.7], [0.1, 0.2, 0.3]) == 0.0
    assert mg.eer([0.1, 0.2], [0.8, 0.9]) == 1.0
    assert mg.eer([], [0.1]) is None
    assert 0.3 < mg.eer(np.linspace(0, 1, 100), np.linspace(0, 1, 100)) < 0.7


def test_cisti_glasovi_savrseni():
    segs, E = _skup(0.0)
    o = mg.ocijeni(segs, E, razine={"A": -30.0, "B": -45.0, "C": -35.0})
    assert o["dugi"]["udio"] == 1.0 and o["kratki"]["udio"] == 1.0
    assert o["dugi"]["eer"] == 0.0
    assert o["najtisi"] == "B" and o["po_govorniku"]["B"]["udio"] == 1.0
    assert o["parovi"]["isti_medijan"] > 0.99 and o["parovi"]["razliciti_medijan"] < 0.9
    assert sum(k["ukupno"] for k in o["kante"].values()) == len(segs)


def test_sum_kvari_ocjenu():
    segs, E = _skup(0.0)
    _, En = _skup(3.0, sjeme=0)
    a, b = mg.ocijeni(segs, E), mg.ocijeni(segs, En)
    assert b["svi"]["udio"] < a["svi"]["udio"]
    assert b["svi"]["eer"] > a["svi"]["eer"]


def test_bez_sebe_u_prosjeku():
    """Jedini dugi odsječak govornika ne smije sam sebi biti prosjek (kao refine): preskoči se."""
    segs = [_seg(0, 3, "A"), _seg(4, 3, "A"), _seg(8, 3, "B")]
    E = np.array([[1.0, 0], [1.0, 0], [0, 1.0]])
    o = mg.ocijeni(segs, E)
    assert o["dugi"]["ukupno"] == 2 and o["dugi"]["udio"] == 1.0


def test_odsjecak_bez_glasa():
    segs, E = _skup(0.0, n=12)
    E[0] = np.nan
    o = mg.ocijeni(segs, E)
    assert o["s_glasom"] == 11
    assert sum(k["ukupno"] for k in o["kante"].values()) == 11


def test_glasovi_kao_govornici(monkeypatch):
    import govornici
    pozvano = []
    monkeypatch.setattr(govornici, "_embedder", lambda model, n: "ex")

    def emb(ex, x, s, e):
        pozvano.append((s, e))
        if e - s < 0.7:
            raise RuntimeError("prekratko")
        return np.ones(4, dtype=np.float32) / 2

    monkeypatch.setattr(govornici, "_embed", emb)
    E, sek = mg.glasovi("m.onnx", np.zeros(16000 * 10, np.float32), [_seg(0, 0.6, "A"), _seg(1, 2, "B")])
    assert pozvano == [(0, 0.6), (1, 3)]
    assert np.isnan(E[0]).all() and np.allclose(E[1], 0.5) and sek >= 0


def test_mjeri_mapu_i_tablica(tmp_path, monkeypatch):
    from make_buka_auta import pisi_wav
    rng = np.random.default_rng(1)
    segs, E = _skup(0.5, n=24)
    rec = [dict(x, preklop=0.0) for x in segs]
    for ime, snr in (("ES", None), ("ES_buka10", 10)):
        d = tmp_path / ime
        d.mkdir()
        pisi_wav(d / "govor.wav", (0.05 * rng.normal(size=int(16000 * (segs[-1]["e"] + 1)))).astype(np.float32))
        ref = {"recenice": rec, "preklop_prag": 0.2}
        if snr:
            ref["buka"] = {"snr_db": snr}
        (d / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    it = iter(list(E) * 2)
    import govornici
    monkeypatch.setattr(govornici, "_embedder", lambda model, n: "ex")
    monkeypatch.setattr(govornici, "_embed", lambda ex, x, s, e: next(it))
    model = tmp_path / "glas.onnx"
    model.write_bytes(b"0" * 2_000_000)
    z = mg.mjeri(str(model), [tmp_path / "ES", tmp_path / "ES_buka10"], tmp_path / "modeli", niti=1)
    assert [mg.uvjet(o) for o in z["mape"]] == ["tišina", "buka auta 10 dB"]
    assert z["mape"][0]["dugi"]["udio"] > 0.8 and z["mape"][0]["s_po_minuti"] is not None
    z2 = dict(z, model="campplus_vox", licenca="Apache-2.0")
    t = mg.tablica([z, z2]) + mg.tablica_snimki([z, z2])
    assert "**tišina**" in t and "**buka auta 10 dB**" in t and "campplus_vox ← danas" in t
    assert "| ES | ES_buka10 |" in t


def test_popis_modela():
    assert mg.ZADANI in mg.MODELI
    for dat, lic, _ in mg.MODELI.values():
        assert dat.endswith(".onnx")
        assert any(x in lic for x in ("Apache-2.0", "CC BY 4.0"))
    assert mg.main(["modeli"]) == 0
