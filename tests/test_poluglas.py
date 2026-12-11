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


def _paket(rad, sjeme, nacin="reel"):
    """Mali paket kao iz CI-ja: šum + dva „eee” (ton 150 Hz s harmonicima) koje referenca označi."""
    rng = np.random.default_rng(sjeme)
    x = rng.normal(0, 0.02, SR * 20).astype(np.float32)
    t = np.arange(int(0.5 * SR)) / SR
    eee = sum(0.2 / k * np.sin(2 * np.pi * 150 * k * t) for k in range(1, 6)).astype(np.float32)
    for s in (5.0, 13.0):
        x[int(s * SR):int(s * SR) + len(eee)] += eee
    db, mel = poluglas.znacajke(x)
    p = np.zeros(len(db), np.uint8)
    for s in (5.0, 13.0):
        p[int(s / 0.02):int((s + 0.5) / 0.02)] = 255
    rad.mkdir(parents=True)
    np.savez_compressed(rad / "znacajke.npz", db=db, mel=mel)
    np.save(rad / "p.npy", p)
    (rad / "poluglasovi.json").write_text(json.dumps({"poluglasovi": [{"s": 5.0, "e": 5.5}, {"s": 13.0, "e": 13.5}]}),
                                          encoding="utf-8")
    (rad / "projekti.json").write_text(json.dumps({"nacin": nacin, "projekti": [
        {"ime": "reel00", "pomak": 0.0, "trajanje": 20.0}]}), encoding="utf-8")
    d = rad / "reel00" / "projekt"
    d.mkdir(parents=True)
    words = [{"w": "dobar", "s": 1.0, "e": 1.4}, {"w": "dan", "s": 4.6, "e": 5.8}, {"w": "svima", "s": 9.0, "e": 9.5},
             {"w": "hvala", "s": 12.9, "e": 13.9}]
    (d / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    (d / "edit.json").write_text(json.dumps({"stil": "suncani", "odsjecci": [
        {"id": 1, "od": 1.0, "do": 13.9, "tekst": "dobar dan svima hvala", "zadrzi": True}]}), encoding="utf-8")
    return rad


def test_laki_okviri():
    import uci_poluglas as U
    p = np.zeros(100, np.float32)
    p[50:55] = 0.9
    p[10] = 0.05
    lak = U.laki(p, razmak=15)
    assert not lak[35:70].any()            # poluglas i 0,3 s oko njega nikad nisu „laki"
    assert not lak[10]                     # referenca nesigurna (≥ 0,02)
    assert lak[:10].all() and lak[71:].all()


def test_skup_udio_tezine(tmp_path):
    """M17.2c: lakih negativnih ~udio, s težinom 1 / udio; svi poluglasovi i okviri blizu njih ostaju."""
    import uci_poluglas as U
    rad = _paket(tmp_path / "a", 1)
    X1, y1 = U.skup([rad])
    X, y, t = U.skup([rad], udio=0.3, sjeme=2, tezine=True)
    assert len(X1) == 1000 and y.sum() == y1.sum() == 50
    assert 0.3 * 1000 < len(X) < 0.6 * 1000
    assert np.allclose(np.unique(t), [1.0, 1 / 0.3], atol=1e-3)
    assert (t[y == 1] == 1).all()
    assert abs(t.sum() - 1000) < 120       # težine vrate ukupnu masu okvira


def test_skupine():
    import uci_poluglas as U
    assert U.skupine(["160=a/r", "160=a/d", "250=b/r", "c/s300"]) == {"160": ["a/r", "a/d"], "250": ["b/r"],
                                                                       "s300": ["c/s300"]}


def test_unakrsno_skupina_nikad_u_ucenju(tmp_path, monkeypatch):
    """Svaki paket se mjeri modelom koji ga nije vidio (ni njegov par s bukom iz iste skupine)."""
    pytest.importorskip("sklearn")
    import uci_poluglas as U
    radovi = {"160": [_paket(tmp_path / "160r", 1), _paket(tmp_path / "160d", 2, "dugo")],
              "250": [_paket(tmp_path / "250r", 3)], "300": [_paket(tmp_path / "300r", 4)]}
    vidjeni = []
    pravi = U.uci

    def uci(r, **kw):
        vidjeni.append(sorted(Path(x).name for x in r))
        return pravi(r, **kw)
    monkeypatch.setattr(U, "uci", uci)
    rez, ukupno = U.unakrsno([f"{g}={r}" for g, rr in radovi.items() for r in rr], ispis=lambda *a, **k: None,
                             pragovi=[(0.5, 0.3), (0.99, 0.98)])
    assert vidjeni == [["250r", "300r"], ["160d", "160r", "300r"], ["160d", "160r", "250r"]]
    assert set(rez) == set(ukupno) == {(0.5, 0.3), (0.99, 0.98)}
    assert len(rez[(0.5, 0.3)]) == 4
    uk = ukupno[(0.5, 0.3)]
    assert set(uk) == {"reel", "dugo"}
    assert uk["reel"]["poluglasova"] == 6 and uk["dugo"]["poluglasova"] == 2
    assert all(0 <= u["cuje_se"] <= u["poluglasova"] for u in uk.values())
    # viši prag: nikad više rezova iz zvuka
    for r in rez[(0.5, 0.3)]:
        assert rez[(0.99, 0.98)][r]["iz_zvuka"] <= rez[(0.5, 0.3)][r]["iz_zvuka"]


def test_prag_u_modelu(tmp_path):
    """M17.2c: model nosi svoj prag / nastavak (izabran unakrsno); bez njih vrijede PRAG / NASTAVAK."""
    m = dict(poluglas.ucitaj())
    assert poluglas.pragovi(m) == pytest.approx(
        (float(m.get("prag", poluglas.PRAG)), float(m.get("nastavak", poluglas.NASTAVAK))))
    bez = {k: v for k, v in m.items() if k not in ("prag", "nastavak")}
    assert poluglas.pragovi(bez) == (poluglas.PRAG, poluglas.NASTAVAK)
    sa = dict(bez, prag=np.float32(0.8), nastavak=np.float32(0.6))
    assert poluglas.pragovi(sa) == pytest.approx((0.8, 0.6))
    p = np.zeros(100, np.float32)
    p[20:40] = 0.7
    words = [{"w": "eeeee", "s": 0.0, "e": 2.0}]
    assert poluglas.iz_vjerojatnosti(p, words, 0.0, 0.5, 0.3) == [(0.4, 0.8, 0.7)]
    assert poluglas.iz_vjerojatnosti(p, words, 0.0, 0.8, 0.6) == []


# --- M17.2d: drugi stupanj -------------------------------------------------------------------------------------

def test_znacajke_susjeda():
    """Višak susjednih riječi, stanka prije / iza riječi okvira (u stanci: do susjednih riječi), okvir u stanci."""
    words = [{"w": "dobar", "s": 0.2, "e": 0.6}, {"w": "dan", "s": 1.0, "e": 2.0}]
    F = poluglas.znacajke_susjeda(words, 120)
    vd, vn = poluglas.visak(words[0]), poluglas.visak(words[1])
    assert F[5] == pytest.approx([0, vd, 2.0, 0.09, 1], abs=1e-5)          # prije prve riječi
    assert F[20] == pytest.approx([0, vn, 2.0, 0.4, 0], abs=1e-5)          # u „dobar"
    assert F[40] == pytest.approx([vd, vn, 0.21, 0.19, 1], abs=1e-5)       # stanka između
    assert F[60] == pytest.approx([vd, 0, 0.4, 2.0, 0], abs=1e-5)          # u „dan", iza nema riječi
    assert F[110] == pytest.approx([vn, 0, 0.21, 2.0, 1], abs=1e-5)
    assert poluglas.znacajke_susjeda([], 3).tolist() == [[0, 0, 2, 2, 1]] * 3
    G = poluglas.znacajke_susjeda([{"w": "a", "s": 1.2, "e": 1.6}], 100, pomak=1.0)   # vrijeme riječi − pomak
    assert G[5, 3] == pytest.approx(0.09, abs=1e-5) and G[15, 4] == 0


def test_okvir_prosjek():
    a = np.arange(10, dtype=np.float32)
    b = poluglas._okvir_prosjek(a, 3)
    assert b.shape == a.shape and b[4] == pytest.approx(4) and b[0] == pytest.approx(1 / 3)
    M = np.random.default_rng(0).normal(size=(50, 4)).astype(np.float32)
    assert np.allclose(poluglas._okvir_prosjek(M, 5)[10], M[8:13].mean(0), atol=1e-5)


def test_matrica_drugog_vidi_prvi_stupanj_1_s_oko_okvira():
    rng = np.random.default_rng(5)
    db, mel = poluglas.znacajke(rng.normal(0, 0.05, SR * 4).astype(np.float32))
    words = [{"w": "aaaa", "s": 0.5, "e": 2.5}]
    osn = poluglas._osnova(db, mel, words)
    p1 = np.zeros(len(db), np.float32)
    p1[100] = 1.0
    F = poluglas.matrica_drugog(p1, osn, words)
    k = len(poluglas.D_POMACI)
    assert F.shape == (len(db), k + 3 + 3 + 3 + 1 + 5 + 5)
    assert F[50, k - 1] == 1.0 and F[150, 0] == 1.0 and F[100, k // 2] == 1.0   # pomak +50 / −50 / 0 okvira
    assert F[40, :k].sum() == 0                                                  # 1,2 s daleko: ne vidi


def test_model_s_drugim_stupnjem_u_komadima(monkeypatch):
    """Model s ključevima D_… → konačna vjerojatnost = drugi stupanj nad prvim; `prvi=True` samo prvi; komadi isto."""
    rng = np.random.default_rng(6)
    db, mel = poluglas.znacajke(rng.normal(0, 0.05, SR * 3).astype(np.float32))
    words = [{"w": "aaaaa", "s": 0.3, "e": 2.6}]
    m = {k: v for k, v in poluglas.ucitaj().items() if not k.startswith("D_")}
    D = poluglas.matrica_drugog(np.zeros(len(db)), poluglas._osnova(db, mel, words), words).shape[1]
    m.update(D_mu=np.zeros(D, np.float32), D_sd=np.ones(D, np.float32), D_W0=rng.normal(0, 0.3, (D, 4)).astype(
        np.float32), D_b0=np.zeros(4, np.float32), D_W1=rng.normal(0, 1, (4, 1)).astype(np.float32),
        D_b1=np.zeros(1, np.float32))
    assert poluglas.ima_drugi(m) and not poluglas.ima_drugi({"W0": 0})
    p1 = poluglas.vjerojatnosti_okvira(db, mel, words, model=m, prvi=True)
    p = poluglas.vjerojatnosti_okvira(db, mel, words, model=m)
    osn = poluglas._osnova(db, mel, words)
    assert np.allclose(p1, poluglas.vjerojatnosti(poluglas.matrica(db, mel, words), m), atol=1e-6)
    assert np.allclose(p, poluglas.vjerojatnosti(poluglas.matrica_drugog(p1, osn, words), m, "D_"), atol=1e-6)
    monkeypatch.setattr(poluglas, "KOMAD", 17)
    assert np.allclose(p, poluglas.vjerojatnosti_okvira(db, mel, words, model=m), atol=1e-6)


def test_uci_oba_i_unakrsno_s_drugim(tmp_path):
    """`uci --drugi`: prvi stupanj na svemu + drugi; `unakrsno --drugi` mjeri svaku skupinu modelom koji je nije
    vidio u prvom stupnju."""
    pytest.importorskip("sklearn")
    import uci_poluglas as U
    parovi = [f"{g}={_paket(tmp_path / g, s)}" for g, s in (("160", 1), ("250", 3), ("300", 4))]
    m = U.uci_oba(parovi, prag=(0.7, 0.5))
    assert poluglas.ima_drugi(m) and poluglas.pragovi(m) == pytest.approx((0.7, 0.5))
    U.spremi(m, tmp_path / "m.npz")
    m2 = poluglas.ucitaj(tmp_path / "m.npz")
    ((_, db, mel, _, words, _, _),) = U.projekti(tmp_path / "160")
    p = poluglas.vjerojatnosti_okvira(db, mel, words, model=m2)
    assert p.shape == (len(db),) and np.all((p >= 0) & (p <= 1))
    rez, ukupno = U.unakrsno(parovi, ispis=lambda *a, **k: None, pragovi=[(0.5, 0.3)], drugi=True)
    assert len(rez[(0.5, 0.3)]) == 3 and ukupno[(0.5, 0.3)]["reel"]["poluglasova"] == 6


# --- M17.2e: buka auta -----------------------------------------------------------------------------------------

def test_razina_govornog_pojasa_bez_brujanja():
    """Brujanje motora (80 Hz, glasno) prekrije širokopojasnu razinu; razina iz govornog pojasa i dalje vidi
    govor (ton 1 kHz) koji se pali i gasi."""
    rng = np.random.default_rng(2)
    x = 0.5 * _ton(80, 4.0, 1.0) + rng.normal(0, 0.003, SR * 4).astype(np.float32)
    x[SR:2 * SR] += _ton(1000, 1.0, 0.05)
    db, mel = poluglas.znacajke(x)
    _, razina = poluglas.bez_buke(mel.astype(np.float32) / 2 - 120, oduzmi=0)
    assert abs(float(db[75]) - float(db[25])) <= 1           # širokopojasno: govor se ne vidi
    assert razina[75] - razina[25] > 15                        # govorni pojas: vidi se


def test_podloga_buke_prati_promjenu():
    """Podloga = niski percentil snage po pojasu u prozorima od 10 s; prati skok buke, kratka snimka → jedan broj."""
    rng = np.random.default_rng(3)
    P = np.concatenate([np.full((1500, 2), 1.0), np.full((1500, 2), 100.0)]) * rng.uniform(1, 3, (3000, 2))
    N = poluglas.podloga_buke(P.astype(np.float32))
    assert N.shape == P.shape
    assert 0.9 < N[200, 0] < 1.5 and 90 < N[2800, 0] < 150
    k = poluglas.podloga_buke(P[:100].astype(np.float32))
    assert np.allclose(k, k[0]) and 0.9 < k[0, 0] < 1.5
    mel_db = 10 * np.log10(P.astype(np.float32))
    m, r = poluglas.bez_buke(mel_db, oduzmi=1.0)
    assert m.shape == mel_db.shape and r.shape == (3000,)
    assert np.all(m <= mel_db + 1e-3) and np.all(m >= mel_db - 10 * np.log10(1 / poluglas.BUKA_POD) - 25)


def test_model_cisti_trazi_ulaz_bez_buke():
    """Model s ključem `cisti` računa na ulazu bez buke (matrica(..., cisti=True)); bez njega kao prije."""
    rng = np.random.default_rng(4)
    x = 0.3 * _ton(90, 3.0, 1.0) + rng.normal(0, 0.05, SR * 3).astype(np.float32)
    db, mel = poluglas.znacajke(x)
    words = [{"w": "aaaaa", "s": 0.3, "e": 2.6}]
    m = {k: v for k, v in poluglas.ucitaj().items() if not k.startswith("D_") and k not in ("cisti", "oduzmi")}
    assert poluglas.model_cisti(m) is None
    assert poluglas.model_cisti(dict(m, cisti=np.float32(1), oduzmi=np.float32(0))) == 0.0
    assert poluglas.model_cisti(dict(m, cisti=np.float32(1))) == poluglas.BUKA_ODUZMI
    obicno = poluglas.vjerojatnosti_okvira(db, mel, words, model=m)
    assert np.allclose(obicno, poluglas.vjerojatnosti(poluglas.matrica(db, mel, words), m), atol=1e-6)
    mc = dict(m, cisti=np.float32(1))
    cisto = poluglas.vjerojatnosti_okvira(db, mel, words, model=mc)
    assert np.allclose(cisto, poluglas.vjerojatnosti(poluglas.matrica(db, mel, words, cisti=True), mc), atol=1e-6)
    assert not np.allclose(poluglas.matrica(db, mel, words), poluglas.matrica(db, mel, words, cisti=True))


def test_uci_cisti_zapise_u_model(tmp_path, monkeypatch):
    pytest.importorskip("sklearn")
    import uci_poluglas as U
    r = _paket(tmp_path / "a", 1)
    assert "cisti" not in U.uci([r])
    monkeypatch.setattr(U, "CISTI", 0.5)
    m = U.uci([r])
    assert poluglas.model_cisti(m) == 0.5
    ((_, db, mel, _, words, _, _),) = U.projekti(r)
    assert poluglas.vjerojatnosti_okvira(db, mel, words, model=m).shape == (len(db),)


# --- M17.2d2: konvolucijski prvi stupanj ----------------------------------------------------------------------

def _konv_model(rng, ulaz=41, C=6, razmaci=(1, 2, 4), J=5):
    m = {"C_mu": rng.normal(0, 0.1, ulaz).astype(np.float32), "C_sd": np.ones(ulaz, np.float32),
         "C_d": np.array(razmaci, np.int32), "C_Wo": rng.normal(0, 1, (C, 1)).astype(np.float32),
         "C_bo": np.zeros(1, np.float32)}
    for i, _ in enumerate(razmaci):
        m[f"C_W{i}"] = rng.normal(0, 0.3, (J, ulaz if i == 0 else C, C)).astype(np.float32)
        m[f"C_b{i}"] = rng.normal(0, 0.1, C).astype(np.float32)
    return m


def test_konv1d_kao_petlja():
    """Konvolucija s razmakom d i ponovljenim rubovima = izravna petlja po okvirima."""
    rng = np.random.default_rng(1)
    x = rng.normal(size=(30, 3)).astype(np.float32)
    W = rng.normal(size=(5, 3, 2)).astype(np.float32)
    b = np.array([0.5, -1], np.float32)
    for d in (1, 3):
        y = poluglas.konv1d(x, W, b, d)
        ref = np.zeros((30, 2), np.float32)
        for t in range(30):
            ref[t] = b + sum(x[min(29, max(0, t + (j - 2) * d))] @ W[j] for j in range(5))
        assert np.allclose(y, ref, atol=1e-5)


def test_konv_isto_kao_torch():
    """Težine iz torcha (Cout × Cin × k → k × Cin × Cout) daju u numpyju isti izlaz kao torch Conv1d (replicate)."""
    torch = pytest.importorskip("torch")
    rng = np.random.default_rng(2)
    m = _konv_model(rng, ulaz=7, C=5)
    x = rng.normal(size=(200, 7)).astype(np.float32)
    h = torch.from_numpy(((x - m["C_mu"]) / m["C_sd"]).T[None].copy())
    for i, d in enumerate(m["C_d"]):
        s = torch.nn.Conv1d(h.shape[1], 5, 5, dilation=int(d), padding=2 * int(d), padding_mode="replicate")
        with torch.no_grad():
            s.weight.copy_(torch.from_numpy(m[f"C_W{i}"].transpose(2, 1, 0).copy()))
            s.bias.copy_(torch.from_numpy(m[f"C_b{i}"]))
            y = torch.relu(s(h))
        h = h + y if i > 0 else y
    ref = (h[0].T.numpy() @ m["C_Wo"] + m["C_bo"])[:, 0]
    assert np.allclose(poluglas.konv_logiti(x, m), ref, atol=1e-4)


def test_model_s_konvolucijom_i_drugim_stupnjem():
    """Model s C_… → prvi stupanj je konvolucija nad `kanali`; drugi stupanj (D_…) nad njom kao i prije."""
    rng = np.random.default_rng(3)
    db, mel = poluglas.znacajke(rng.normal(0, 0.05, SR * 3).astype(np.float32))
    words = [{"w": "aaaaa", "s": 0.3, "e": 2.6}]
    osn = poluglas._osnova(db, mel, words)
    X = poluglas.kanali(osn)
    assert X.shape == (len(db), 41)
    m = _konv_model(rng)
    assert poluglas.ima_konv(m) and not poluglas.ima_konv({"W0": 0})
    p1 = poluglas.vjerojatnosti_okvira(db, mel, words, model=m)
    assert np.allclose(p1, poluglas.konv_vjerojatnosti(X, m), atol=1e-6) and np.all((p1 >= 0) & (p1 <= 1))
    D = poluglas.matrica_drugog(p1, osn, words).shape[1]
    m.update(D_mu=np.zeros(D, np.float32), D_sd=np.ones(D, np.float32), D_W0=rng.normal(0, 0.3, (D, 1)).astype(
        np.float32), D_b0=np.zeros(1, np.float32))
    p = poluglas.vjerojatnosti_okvira(db, mel, words, model=m)
    assert np.allclose(p, poluglas.vjerojatnosti(poluglas.matrica_drugog(p1, osn, words), m, "D_"), atol=1e-6)
    assert np.allclose(poluglas.vjerojatnosti_okvira(db, mel, words, model=m, prvi=True), p1)


def test_uci_konv_i_unakrsno(tmp_path, monkeypatch):
    """`--konv`: konvolucija naučena torchom, spremljena u npz, proizvod je računa numpyjem; unakrsno s drugim."""
    pytest.importorskip("torch")
    pytest.importorskip("sklearn")
    import uci_poluglas as U
    monkeypatch.setattr(U, "KONV", {"kanali": 8, "razmaci": [1, 2], "epohe": 2, "duljina": 200, "serija": 4})
    parovi = [f"{g}={_paket(tmp_path / g, s)}" for g, s in (("160", 1), ("250", 3), ("300", 4))]
    m = U.uci_oba(parovi, prag=(0.7, 0.5))
    assert poluglas.ima_konv(m) and poluglas.ima_drugi(m) and "W0" not in m
    U.spremi(m, tmp_path / "m.npz")
    m2 = poluglas.ucitaj(tmp_path / "m.npz")
    assert m2["C_W0"].shape == (5, 41, 8) and list(m2["C_d"]) == [1, 2]
    ((_, db, mel, _, words, _, _),) = U.projekti(tmp_path / "160")
    p = poluglas.vjerojatnosti_okvira(db, mel, words, model=m2)
    assert p.shape == (len(db),) and np.all((p >= 0) & (p <= 1))
    rez, ukupno = U.unakrsno(parovi, ispis=lambda *a, **k: None, pragovi=[(0.5, 0.3)], drugi=True)
    assert len(rez[(0.5, 0.3)]) == 3 and ukupno[(0.5, 0.3)]["reel"]["poluglasova"] == 6
