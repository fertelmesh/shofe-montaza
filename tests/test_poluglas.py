"""M17.2b: poluglas („eee") iz zvuka — značajke, model, rez usred razvučene riječi, titl, mjerenje."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import poluglas  # noqa: E402
import render  # noqa: E402

SR = poluglas.SR


def _ton(f, s, amp=0.3):
    t = np.arange(int(s * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def test_znacajke_oblik_i_mel():
    x = np.concatenate([np.zeros(SR // 2, np.float32), _ton(440, 1.0)])
    db, mel = poluglas.znacajke(x)
    assert len(db) == len(mel) == int(np.ceil(len(x) / (poluglas.OKVIR * SR)))
    assert mel.shape[1] == poluglas.N_MEL and mel.dtype == np.uint8 and db.dtype == np.int8
    assert db[5] < -100 and db[40] > -20
    pojas = int(np.argmax(poluglas._mel_filtri()[:, int(440 / (SR / poluglas.N_FFT))]))
    assert mel[40].argmax() == pojas


def test_znacajke_u_komadima_iste(monkeypatch):
    x = np.random.default_rng(1).normal(0, 0.1, SR * 3).astype(np.float32)
    a = poluglas.znacajke(x)
    monkeypatch.setattr(poluglas, "KOMAD", 7)
    b = poluglas.znacajke(x)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


def test_znacajke_rijeci_visak():
    F = poluglas.znacajke_rijeci([{"w": "Ne", "s": 0.2, "e": 1.0}, {"w": "", "s": 1.1, "e": 1.1}], 60)
    assert F[:10, 0].sum() == 0 and F[10:50, 0].all() and F[50:, 0].sum() == 0
    assert F[20, 1] == pytest.approx(0.8 - (0.16 + 0.05 * 2))
    assert 0 < F[10, 2] < 0.1 and 0.9 < F[49, 2] < 1


def test_intervali_histereza_spajanje_najkraci():
    p = np.zeros(100)
    p[10:20] = 0.4          # nikad ≥ PRAG → nije poluglas
    p[30:40] = 0.9
    p[40:43] = 0.35         # nastavak
    p[45:50] = 0.8          # rupa 2 okvira = 0,04 s ≤ SPOJI → spojeno
    p[70:74] = 0.9          # 0,08 s < NAJKRACI
    iv = poluglas.intervali(p)
    assert iv == [(0.6, 1.0, 0.9)]


def test_model_u_proizvodu_radi():
    m = poluglas.ucitaj()
    assert m["mu"].shape == m["sd"].shape == (m["W0"].shape[0],)
    x = np.random.default_rng(2).normal(0, 0.05, SR * 4).astype(np.float32)
    words = [{"w": "test", "s": 0.5, "e": 1.0}, {"w": "riječ", "s": 1.2, "e": 3.5}]
    X = poluglas.matrica(*poluglas.znacajke(x), words)
    assert X.shape[1] == m["W0"].shape[0]
    p = poluglas.vjerojatnosti(X)
    assert p.shape == (len(X),) and np.all((p >= 0) & (p <= 1))
    for od, do, q in poluglas.nadji(x, words):
        assert 0 <= od < do <= 4.01 and 0.5 <= q <= 1


def test_nadji_u_komadima_isto(monkeypatch):
    x = np.random.default_rng(3).normal(0, 0.05, SR * 3).astype(np.float32)
    words = [{"w": "aaaaa", "s": 0.3, "e": 2.6}]
    db, mel = poluglas.znacajke(x)
    p1 = poluglas.vjerojatnosti(poluglas.matrica(db, mel, words))
    monkeypatch.setattr(poluglas, "KOMAD", 13)
    osn = poluglas._osnova(db, mel, words)
    p2 = np.concatenate([poluglas.vjerojatnosti(poluglas._redci(osn, k, min(len(db), k + 13)))
                         for k in range(0, len(db), 13)])
    assert np.allclose(p1, p2, atol=1e-6)


def test_iz_edita():
    e = {"poluglasovi": [{"od": 2, "do": 2.3}, {"od": 1, "do": 1.2, "zadrzi": True}, {"od": 5, "do": 4},
                         {"od": "x"}, {"od": 3, "do": 3.2, "zadrzi": False}]}
    assert poluglas.iz_edita(e) == [(2.0, 2.3), (3.0, 3.2)]
    assert poluglas.iz_edita({}) == [] and poluglas.iz_edita(None) == []


def test_iskljuceno(monkeypatch, tmp_path):
    monkeypatch.setenv("SHOFE_POLUGLASOVI", "0")
    e = {}
    assert poluglas.dopuni_edit(tmp_path, e, []) is None and "poluglasovi" not in e
    monkeypatch.delenv("SHOFE_POLUGLASOVI")
    assert poluglas.dopuni_edit(tmp_path, e, []) is None    # nema source.mp4


# --- rez u renderu ----------------------------------------------------------------------------------------------

WORDS = [{"w": "Dobar", "s": 0.50, "e": 0.90}, {"w": "dan,", "s": 0.95, "e": 2.40},   # „dan" razvučen preko „eee"
         {"w": "ovo", "s": 2.45, "e": 2.70}, {"w": "je", "s": 2.75, "e": 2.90}, {"w": "test.", "s": 2.95, "e": 3.40}]


def _edit(pol=None):
    e = {"stil": "suncani", "odsjecci": [{"id": 1, "od": 0.5, "do": 3.4, "tekst": "Dobar dan, ovo je test.",
                                          "zadrzi": True}]}
    if pol is not None:
        e["poluglasovi"] = pol
    return e


def _cuts(edit):
    return render.build_cuts(WORDS, edit, render.resolve_style(edit), 25, 5.0)


def test_rez_usred_rijeci():
    c0, _, t0 = _cuts(_edit())
    c1, kept, t1 = _cuts(_edit([{"od": 1.3, "do": 2.3, "p": 0.9}]))
    assert len(c0) == 1 and len(c1) == 2
    assert c1[0]["b"] == pytest.approx(1.3, abs=0.021) and c1[1]["a"] == pytest.approx(2.3, abs=0.021)
    assert t0 - t1 == pytest.approx(1.0, abs=0.041)
    ws = render.out_words(WORDS, kept, c1, set())
    assert [w["t"] for w in ws] == ["Dobar", "dan,", "ovo", "je", "test."]   # riječ ostaje u titlu


def test_zadrzi_true_ne_reze():
    c, _, t = _cuts(_edit([{"od": 1.3, "do": 2.3, "zadrzi": True}]))
    assert len(c) == 1


def test_poluglas_na_pocetku_i_kraju_rijeci_titl():
    # „eee" prije „ovo" upijen na početak riječi (ovo 2,45–2,70 → stvarno 2,55) i „eee" na kraju „test." (3,2–3,4)
    words = [dict(w) for w in WORDS]
    words[2] = {"w": "ovo", "s": 2.10, "e": 2.70}
    words[1] = {"w": "dan,", "s": 0.95, "e": 1.30}
    e = _edit([{"od": 2.0, "do": 2.4}, {"od": 3.2, "do": 3.5}])
    cuts, kept, total = render.build_cuts(words, e, render.resolve_style(e), 25, 5.0)
    assert any(c.get("pp") for c in cuts) and any(c.get("pk") for c in cuts)
    ws = render.out_words(words, kept, cuts, set())
    assert [w["t"] for w in ws] == ["Dobar", "dan,", "ovo", "je", "test."]
    ovo = ws[2]
    assert ovo["e"] - ovo["s"] == pytest.approx(0.30, abs=0.05)     # 2,4–2,7 u videu
    assert ws[-1]["e"] <= total + 1e-6


def test_bez_poluglasa_isti_rezovi():
    """Edit bez "poluglasovi" (stari projekti) → rezovi i rubovi isti kao prije, bez oznaka."""
    c, _, _ = _cuts(_edit())
    assert all("pp" not in x and "pk" not in x for x in c)


# --- mjerenje ---------------------------------------------------------------------------------------------------

def test_mjerenje_iz_zvuka_lazno_i_pokvarena_rijec():
    import mjerenje_poluglasova as mpg
    pol = [{"s": 1.4, "e": 2.2}]
    proj = {"ime": "reel00", "pomak": 0.0, "trajanje": 5.0, "words": WORDS}
    bez = mpg.ocijeni(pol, [dict(proj, edit=_edit())])
    assert bez["cuje_se"] == 1 and bez["iz_zvuka"] == 0
    sa = mpg.ocijeni(pol, [dict(proj, edit=_edit([{"od": 1.35, "do": 2.3}, {"od": 2.75, "do": 2.9}]))])
    assert sa["cuje_se"] == 0
    assert sa["iz_zvuka"] == 2 and sa["iz_zvuka_lazno"] == 1
    assert sa["iz_zvuka_van_s"] == pytest.approx(0.15, abs=0.01)
    assert sa["pokvarene_rijeci"] == ["je 2.75–2.90"]


def test_primijeni_iz_paketa(tmp_path):
    """uci_poluglas `primijeni`: edit["poluglasovi"] iz značajki paketa, isti put kao plan.py."""
    import mjerenje_poluglasova as mpg
    import uci_poluglas as U
    rad = tmp_path / "rad"
    x = np.random.default_rng(4).normal(0, 0.05, SR * 6).astype(np.float32)
    db, mel = poluglas.znacajke(x)
    rad.mkdir()
    np.savez_compressed(rad / "znacajke.npz", db=db, mel=mel)
    np.save(rad / "p.npy", np.zeros(len(db), np.uint8))
    (rad / "poluglasovi.json").write_text(json.dumps({"poluglasovi": [{"s": 1.0, "e": 1.3}]}), encoding="utf-8")
    (rad / "projekti.json").write_text(json.dumps({"nacin": "reel", "projekti": [
        {"ime": "reel00", "pomak": 0.5, "trajanje": 5.0}]}), encoding="utf-8")
    d = rad / "reel00" / "projekt"
    d.mkdir(parents=True)
    words = [{"w": "w", "s": 0.1, "e": 0.4}, {"w": "duga", "s": 0.45, "e": 2.0}]
    (d / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    (d / "edit.json").write_text(json.dumps({"stil": "suncani", "odsjecci": [
        {"id": 1, "od": 0.1, "do": 2.0, "tekst": "w duga", "zadrzi": True}]}), encoding="utf-8")
    ((_, db2, mel2, p, w2, e2, pom),) = U.projekti(rad)
    assert len(db2) == 250 and pom == 0.5 and w2 == words
    X, y = U.skup([rad])
    assert len(X) == len(y) == 250 and y.sum() == 0
    rez = U.primijeni(rad, ispis=lambda *a, **k: None)
    e = json.loads((d / "edit.json").read_text(encoding="utf-8"))
    assert "poluglasovi" in e and rez["poluglasova"] == 1
    assert mpg.ocijeni_rad(rad, ispis=lambda *a, **k: None)["iz_zvuka"] == len(e["poluglasovi"])


def test_zastiti_normalnu_rijec():
    words = [{"w": "da", "s": 1.0, "e": 1.2}, {"w": "usluge", "s": 2.0, "e": 4.0}]
    n = [(1.0, 1.15, 0.9), (2.5, 3.0, 0.9), (1.18, 1.3, 0.8)]
    assert poluglas.zastiti(n, words) == [(2.5, 3.0, 0.9), (1.18, 1.3, 0.8)]
    assert poluglas.visak(words[1]) == pytest.approx(2.0 - 0.16 - 0.3)
