"""M19.1b2: paketi grupiranja (ulaz u grupiraj() bez zvuka i modela) i lokalna usporedba načina."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import govornici  # noqa: E402
import mjerenje_grupiranja as mgr  # noqa: E402


def _glasovi(seed=0, dim=32):
    rng = np.random.default_rng(seed)
    return {g: govornici._unit(rng.normal(size=dim)) for g in "ABC"}


def sinteticki(seed=0, sum_=0.35):
    """Tri govornika, svaki u dva sitna grozda; odsječci od 3 s jedan za drugim; rečenice = odsječci."""
    rng = np.random.default_rng(seed + 1)
    gl = _glasovi(seed)
    raw, embs, rec = [], [], []
    t = 0.0
    for i in range(60):
        g = "ABC"[i % 3]
        k = "ABC".index(g) * 2 + (i // 3) % 2
        v = govornici._unit(gl[g] + sum_ * rng.normal(size=len(gl[g])))
        raw.append((t, t + 3.0, k))
        embs.append(v)
        rec.append({"s": t, "e": t + 3.0, "govornik": g})
        t += 3.2
    ref = {"recenice": rec, "trajanje": t}
    return raw, embs, ref


def _paket(tmp_path, seed=0, sum_=0.35):
    raw, embs, ref = sinteticki(seed, sum_)
    dump = govornici.spremi_glasove(raw, embs, 3, put=str(tmp_path / "d.npz"))
    return mgr.spremi_paket(tmp_path / "paket_x_savrseni.npz", dump, ref, "x", "savrseni")


def test_spremi_i_ucitaj_glasove(tmp_path, monkeypatch):
    raw, embs, _ = sinteticki()
    embs[3] = None
    monkeypatch.delenv(govornici.GLASOVI_ENV, raising=False)
    assert govornici.spremi_glasove(raw, embs, 3) is None          # bez prekidača ništa (Markov Shofe)
    monkeypatch.setenv(govornici.GLASOVI_ENV, str(tmp_path / "g.npz"))
    assert govornici.spremi_glasove(raw, embs, 3)
    r2, e2, n = govornici.ucitaj_glasove(tmp_path / "g.npz")
    assert n == 3 and len(r2) == len(raw) and r2[5] == raw[5]
    assert e2[3] is None and float(e2[0] @ embs[0]) > 0.999


def test_paket_ispis_uvoz(tmp_path):
    p = _paket(tmp_path)
    redovi = []
    mgr.ispis([p], pisi=redovi.append)
    assert all(r.startswith(mgr.OZNAKA + "|paket_x_savrseni.npz|") for r in redovi)
    log = "\n".join(f"2026-12-14T10:00:00.0000000Z {r}" for r in redovi)   # vremenske oznake loga
    out = mgr.uvoz(log + "\nnešto drugo\n", tmp_path / "uvoz")
    assert len(out) == 1 and out[0].read_bytes() == p.read_bytes()
    meta, raw, embs, broj = mgr.ucitaj_paket(out[0])
    assert meta["ime"] == "x" and meta["lanac"] == "savrseni" and broj == 3 and len(meta["ref"]["recenice"]) == 60
    assert "rijeci" not in meta["ref"]


def test_uvoz_nepotpun_paket_preskoci(tmp_path):
    p = _paket(tmp_path)
    redovi = []
    mgr.ispis([p], pisi=redovi.append)
    if len(redovi) > 1:
        assert mgr.uvoz("\n".join(redovi[:-1]), tmp_path / "u") == []


def test_usporedi_tablica(tmp_path):
    p = _paket(tmp_path)
    tab, zapisi = mgr.usporedi([p], ["zadano", "staro"])
    assert "| x · savrseni | sitno | 100 % |" in tab
    assert {z["nacin"] for z in zapisi} == {"zadano", "staro"}
    for z in zapisi:
        assert z["sitno"] == 1.0 and z["grupirano"] == 1.0 and z["govornika"] == 3
    (tmp_path / "u.json").write_text(json.dumps(zapisi), encoding="utf-8")


def test_workflow_i_skripta():
    wf = (ROOT / ".github" / "workflows" / "grupiranje.yml").read_text(encoding="utf-8")
    assert "mjerenje_grupiranja.py skupi" in wf and "mjerenje_grupiranja.py ispis" in wf
    assert "mjerenje_grupiranja.py usporedi" in wf and "mjerenje_grupiranja.py granice" in wf


# ---------------------------------------------------------------- M19.1b2b: granice glasa

def test_granice_glasa_cisto(tmp_path):
    """Jasni glasovi: prosjek pravog glasa i susjedi pogode sve, cilj F istine = cilj grupiranja."""
    p = _paket(tmp_path, sum_=0.05)
    meta, raw, embs, broj = mgr.ucitaj_paket(p)
    gg = mgr.granice_glasa(meta, raw, embs)
    assert gg["prosjek_odsjecak"] == 1.0 and gg["prosjek_sitni"] == 1.0 and gg["susjedi"] == 1.0
    assert set(gg["prosjek_odsjecak_po_glasu"]) == {"A", "B", "C"}
    tab, zapisi = mgr.granice([p])
    assert "| x · savrseni | 100 % | 100 % | 100 % | 100 % | 100 % | 100 % |" in tab
    z = zapisi[0]
    assert abs(z["cilj_istina"] - z["cilj_grupirano"]) < 0.5


def test_granice_glasa_odsjecak_bez_glasa_i_mijesani_sitni(tmp_path):
    """Odsječak bez glasa dobije glas svog sitnog grozda; miješani sitni grozd: prosjek po odsječku pogodi,
    prosjek po sitnom grozdu ne (zato se mjere oba)."""
    raw, embs, ref = sinteticki(sum_=0.05)
    raw = [(s, e, 2 if i in (0, 3) else k) for i, (s, e, k) in enumerate(raw)]   # dva A-odsječka u B-ov grozd 2
    assert raw[1][2] == 2
    embs[1] = None                                   # B bez glasa: glas grozda 2 (većinom B)
    meta = {"ref": ref}
    gg = mgr.granice_glasa(meta, raw, embs)
    assert gg["prosjek_odsjecak"] == 1.0
    assert gg["prosjek_sitni"] < 1.0


def test_granice_glasa_bucni_glasovi(tmp_path):
    """Bučni glasovi (kao AMI u buci): pojedini odsječak promaši prosjek, sitni grozd ne — granice < 100 %."""
    p = _paket(tmp_path)
    meta, raw, embs, _ = mgr.ucitaj_paket(p)
    gg = mgr.granice_glasa(meta, raw, embs)
    assert gg["prosjek_sitni"] == 1.0 and 0.9 <= gg["prosjek_odsjecak"] < 1.0 and gg["susjedi"] < 1.0


def test_granice_cilj_f():
    raw = [(0, 2, 0), (2, 4, 0), (4, 6, 1)]
    e = [np.array([1.0, 0.0]), np.array([1.0, 0.0]), np.array([0.0, 1.0])]
    assert mgr._cilj_f(raw, e, ["a", "a", "b"]) == 6.0
    assert abs(mgr._cilj_f(raw, e, ["a", "a", "a"]) - np.hypot(4, 2)) < 1e-9


def test_granice_cli(tmp_path, capsys):
    p = _paket(tmp_path)
    assert mgr.main(["granice", str(p), "--json", str(tmp_path / "g.json")]) == 0
    assert "10 susjeda" in capsys.readouterr().out
    assert json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))[0]["ime"] == "x"


# ---------------------------------------------------------------- M19.1b2: zamjena skupina (govornici.zamijeni_skupine)

def _baza(dim=64, seed=3):
    q, _ = np.linalg.qr(np.random.default_rng(seed).normal(size=(dim, 8)))
    return q.T


def _par(q0, q1, sim):
    """Dva jedinična vektora međusobne sličnosti `sim`."""
    t = np.arccos(sim) / 2
    return np.cos(t) * q0 + np.sin(t) * q1, np.cos(t) * q0 - np.sin(t) * q1


def _odsjecci(grozdovi, seed=5, sum_=0.05):
    """grozdovi: [(sitni grozd, glas, vektor, sekundi)] → raw, embs, pravi glas po odsječku (odsječci od 5 s)."""
    rng = np.random.default_rng(seed)
    raw, embs, glas, t = [], [], [], 0.0
    for k, g, v, sek in grozdovi:
        for _ in range(int(sek // 5)):
            raw.append((t, t + 5.0, k))
            embs.append(govornici._unit(v + sum_ * rng.normal(size=len(v))))
            glas.append(g)
            t += 5.5
    return raw, embs, glas


def _tocno(out, glas):
    """Udio odsječaka s pravim govornikom uz najbolje pridruživanje skupina (većina) — i koliko govornika ima svoju."""
    po = {}
    for (_, _, k), g in zip(out, glas):
        po.setdefault(k, []).append(g)
    vecina = {k: max(set(v), key=v.count) for k, v in po.items()}
    return sum(vecina[k] == g for (_, _, k), g in zip(out, glas)) / len(glas), len(set(vecina.values()))


def test_zamjena_vrati_izgubljenog_govornika(monkeypatch):
    """Kao AMI EN2002a u buci: mali grozd (10 s) drugačijeg glasa ostane svoja skupina, pa pohlepno spajanje do 3
    spoji B i C (0,60) — B izgubljen; zamjena ga vrati, a mali grozd ode najbližem."""
    q = _baza()
    b, c = _par(q[0], q[1], 0.60)
    a1, a2 = _par(q[2], q[3], 0.66)
    raw, embs, glas = _odsjecci([(0, "A", a1, 100), (1, "A", a2, 100), (2, "B", b, 100), (3, "C", c, 100),
                                 (4, "A", 0.3 * q[2] + q[4], 10)])
    monkeypatch.setenv(govornici.GRUPIRANJE_ENV, "staro")
    staro = govornici.grupiraj(raw, embs, n=3, tihi=False)
    assert _tocno(staro, glas)[1] == 2                      # B i C u istoj skupini
    monkeypatch.delenv(govornici.GRUPIRANJE_ENV)
    info = {}
    novo = govornici.grupiraj(raw, embs, n=3, tihi=False, info=info)
    tocno, ima = _tocno(novo, glas)
    assert ima == 3 and tocno > 0.98 and len({k for *_, k in novo}) == 3
    assert info["zamjene"] and info["zamjene"][0]["dobitak"] > info["zamjene"][0]["gubitak"]


def test_zamjena_tihi_raspršen_govornik():
    """Kao TS3003a: glavni govornik u dvije skupine (0,93), tihi sudionik raspršen u komadiće unutar njih."""
    q = _baza(seed=7)
    a1, a2 = _par(q[0], q[1], 0.93)
    t = govornici._unit(0.45 * q[0] + q[2])
    raw, embs, glas = _odsjecci([(0, "A", a1, 300), (1, "A", a2, 60), (2, "D", q[3], 60), (5, "B", t, 10),
                                 (6, "B", t, 10)])
    # komadići tihoga su svoji sitni grozdovi, ali ih je grupiranje dalo skupinama glavnog govornika
    out = govornici.zamijeni_skupine(raw, embs, [(s, e, {5: 0, 6: 1}.get(k, k)) for s, e, k in raw], 3)[0]
    assert _tocno(out, glas) == (1.0, 3)


def test_zamjena_ne_dira_gosta_ni_bez_broja():
    """Gost od 30 s jasno drugačijeg glasa ostaje govornik; isti čovjek se ne cijepa; bez --broj ništa."""
    q = _baza(seed=11)
    a1, a2 = _par(q[0], q[1], 0.9)
    raw, embs, glas = _odsjecci([(0, "A", a1, 300), (1, "A", a2, 300), (2, "B", q[2], 300), (3, "G", q[3], 30)])
    info = {}
    out = govornici.grupiraj(raw, embs, n=3, tihi=False, info=info)
    assert _tocno(out, glas) == (1.0, 3) and not info.get("zamjene")
    i2 = {}
    govornici.grupiraj(raw, embs, n=None, info=i2)
    assert "zamjene" not in i2


# ---------------------------------------------------------------- M19.1c2: centriranje glasova (mjerni prekidač)

def _bucni_s_zajednickim_smjerom(seed=7, dim=48, buka=2.2):
    """Tri govornika kao sinteticki(), ali svakom glasu dodan isti smjer (buka): sirove sličnosti različitih
    ljudi ~0,8, pa grupiranje s --broj spaja krive; bez zajedničkog smjera glasovi su jasno različiti."""
    rng = np.random.default_rng(seed)
    gl = {g: govornici._unit(rng.normal(size=dim)) for g in "ABC"}
    n = govornici._unit(rng.normal(size=dim))
    raw, embs, rec = [], [], []
    t = 0.0
    for i in range(60):
        g = "ABC"[i % 3]
        k = "ABC".index(g) * 2 + (i // 3) % 2
        embs.append(govornici._unit(gl[g] + buka * n + 0.3 * rng.normal(size=dim)))
        raw.append((t, t + 3.0, k))
        rec.append({"s": t, "e": t + 3.0, "govornik": g})
        t += 3.2
    return raw, embs, {"recenice": rec, "trajanje": t}, n


def test_centriraj_bez_prekidaca_isti_glasovi(monkeypatch):
    raw, embs, _ = sinteticki()
    monkeypatch.delenv(govornici.CENTAR_ENV, raising=False)
    assert govornici.nacin_centra() == ""
    assert govornici.centriraj(raw, embs, n=3) is embs                 # Markov Shofe: isti popis
    monkeypatch.setenv(govornici.CENTAR_ENV, "nešto")
    assert govornici.nacin_centra() == "" and govornici.centriraj(raw, embs) is embs
    for v in ("svi", "SITNI", " grupe "):
        monkeypatch.setenv(govornici.CENTAR_ENV, v)
        assert govornici.nacin_centra() == v.strip().lower()


def test_centriraj_makne_zajednicki_smjer():
    raw, embs, _, n = _bucni_s_zajednickim_smjerom()
    embs[4] = None
    assert np.mean([float(v @ n) for v in embs if v is not None]) > 0.6
    for nacin in govornici.CENTRI:
        info = {}
        c = govornici.centriraj(raw, embs, nacin=nacin, n=3, info=info)
        assert c[4] is None and len(c) == len(embs)
        assert all(abs(float(np.linalg.norm(v)) - 1.0) < 1e-5 for v in c if v is not None)
        assert abs(np.mean([float(v @ n) for v in c if v is not None])) < 0.3, nacin   # bilo ~0,7
        assert info["centar"]["nacin"] == nacin and info["centar"]["duljina"] > 0.6


def test_centar_sitni_i_grupe_ne_vuce_prema_glavnom_govorniku():
    """Glavni govornik s 10× više govora: prosjek `svi` mu je blizu, `sitni` / `grupe` jednako daleko od svih."""
    rng = np.random.default_rng(11)
    gl = [govornici._unit(rng.normal(size=40)) for _ in range(3)]
    raw, embs, t = [], [], 0.0
    for g, n in ((0, 40), (1, 4), (2, 4)):
        for i in range(n):
            raw.append((t, t + 3.0, g * 2 + i % 2))
            embs.append(govornici._unit(gl[g] + 0.1 * rng.normal(size=40)))
            t += 3.2
    m_svi = govornici.prosjecni_glas(raw, embs, "svi")
    blizina = lambda m: [float(govornici._unit(m) @ x) for x in gl]
    assert blizina(m_svi)[0] > 0.9
    for nacin in ("sitni", "grupe"):
        b = blizina(govornici.prosjecni_glas(raw, embs, nacin, n=3))
        assert max(b) - min(b) < 0.15, (nacin, b)
    assert govornici.prosjecni_glas(raw, [None] * len(raw), "svi") is None


def test_usporedi_centar_vrati_izgubljenog_govornika(tmp_path, monkeypatch):
    raw, embs, ref, _ = _bucni_s_zajednickim_smjerom(buka=4.0)
    dump = govornici.spremi_glasove(raw, embs, 3, put=str(tmp_path / "d.npz"))
    p = mgr.spremi_paket(tmp_path / "paket_b_savrseni.npz", dump, ref, "b", "savrseni")
    monkeypatch.setenv(govornici.CENTAR_ENV, "svi")                     # ocijeni_paket ga mora ignorirati …
    _, zapisi = mgr.usporedi([p], ["zadano", "centar_svi", "centar_sitni", "centar_grupe"])
    assert govornici.os.environ[govornici.CENTAR_ENV] == "svi"           # … i vratiti kako je bilo
    r = {z["nacin"]: z for z in zapisi}
    for nacin in ("centar_svi", "centar_sitni", "centar_grupe"):
        assert r[nacin]["grupirano"] == 1.0 and r[nacin]["govornika"] == 3, nacin
    tab, gz = mgr.granice([p], "centar_sitni")
    assert gz[0]["prosjek_odsjecak"] == 1.0 and "| b · savrseni |" in tab


def test_prekidaci_nacina():
    assert mgr._prekidaci(None) == {} and mgr._prekidaci("zadano") == {}
    assert mgr._prekidaci("staro") == {govornici.GRUPIRANJE_ENV: "staro"}
    assert mgr._prekidaci("centar_grupe") == {govornici.CENTAR_ENV: "grupe"}
    assert mgr._prekidaci("nesto") == {govornici.GRUPIRANJE_ENV: "nesto"}   # kao do M19.1c1
    assert mgr._prekidaci({"A": "1"}) == {"A": "1"}


def test_workflow_centar_i_predmemorija():
    wf = (ROOT / ".github" / "workflows" / "grupiranje.yml").read_text(encoding="utf-8")
    assert "centar_svi,centar_sitni,centar_grupe" in wf
    assert "actions/cache/save@v5" in wf and "matrix.glas" in wf.split("actions/cache/save@v5")[1].split("- name")[0]
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_CENTAR" in skill
    src = (ROOT / "shofe-montaza" / "scripts" / "govornici.py").read_text(encoding="utf-8")
    assert "embs = centriraj(raw, embs" in src.split("def diarize")[1].split("def ")[0]


def test_centar_uvjetno_samo_kad_su_govornici_slicni(monkeypatch):
    bucni, eb, _, _ = _bucni_s_zajednickim_smjerom(buka=4.0)
    cisti, ec, _ = sinteticki()
    assert govornici.slicnost_govornika(bucni, eb, n=3) > 0.45 > govornici.slicnost_govornika(cisti, ec, n=3)
    ib, ic = {}, {}
    assert govornici.centriraj(bucni, eb, nacin="svi", n=3, prag=0.45, info=ib) is not eb
    assert govornici.centriraj(cisti, ec, nacin="svi", n=3, prag=0.45, info=ic) is ec
    assert ib["centar"]["centrirano"] and not ic["centar"]["centrirano"] and ic["centar"]["prag"] == 0.45
    monkeypatch.setenv(govornici.CENTAR_PRAG_ENV, "0,45")
    assert govornici.prag_centra() == 0.45
    monkeypatch.setenv(govornici.CENTAR_PRAG_ENV, "x")
    assert govornici.prag_centra() is None
    assert govornici.slicnost_govornika([(0, 3, 0)], [ec[0]]) is None
    assert mgr._prekidaci("uvjet_sitni")[govornici.CENTAR_PRAG_ENV] == "0.45"
