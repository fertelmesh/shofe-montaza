"""Stil iz uzorka (M5.8c1): mjerenje reela (rezovi, zumovi, boja, stanke, titlovi) i novi stil u styles/.
Krug: naši renderi s poznatim stilom titlova i montaže → uzorak.py → isti stil montaže, mjesto i veličina titla."""
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import boja  # noqa: E402
import uzorak  # noqa: E402
from common import STYLES_DIR, load_json  # noqa: E402


# ---------------------------------------------------------------- bez videa
def test_slug_i_rezanje():
    assert uzorak.slug("Moj Stil Čđž!") == "moj_stil_cdjz"
    assert uzorak.rezanje_iz_stanki(None) == (None, None)
    assert uzorak.rezanje_iz_stanki([0.08, 0.1, 0.12, 0.1])[0] == [0.02, 0.06]
    assert uzorak.rezanje_iz_stanki([0.4, 0.6, 0.65, 0.5])[0] == [0.08, 0.2]
    assert uzorak.rezanje_iz_stanki([1.0, 1.2])[0] == [0.1, 0.25]


def _p(nagli=(), polagani=(), krupno=0.0, pad=False, dur=13.0):
    return {"nagli": [{"t": t, "faktor": f, "na_rezu": True} for t, f in nagli],
            "polagani": [{"t": a, "do": b, "faktor": f} for a, b, f in polagani],
            "krupno_udio": krupno, "pad": pad, "trajanje": dur}


def test_najbliza_montaza_pravila():
    assert uzorak.najbliza_montaza(_p())[0] == "mirno"
    assert uzorak.najbliza_montaza(_p(polagani=[(0.3, 2.5, 1.07), (8, 10.5, 1.06)]))[0] == "prica"
    assert uzorak.najbliza_montaza(_p(nagli=[(2, 1.16), (4, 0.86), (7, 1.16)], krupno=0.4))[0] == "jako"
    assert uzorak.najbliza_montaza(_p(nagli=[(2, 1.08), (4, 0.92)], krupno=0.45))[0] == "blago"
    assert uzorak.najbliza_montaza(_p(nagli=[(2, 1.12), (6, 0.89)], krupno=0.55))[0] == "dvije_kamere"
    assert uzorak.najbliza_montaza(_p(nagli=[(9, 1.15), (10.5, 0.87)], krupno=0.1))[0] == "naglasak"
    assert uzorak.najbliza_montaza(_p(nagli=[(0.05, 0.9), (3, 1.1)], krupno=0.5, pad=True))[0] == "energija"


def test_boja_iz_mjera():
    u = {"zasicenost": 0.3, "kontrast": 0.15, "svjetlina": 0.5, "toplina": 0.0, "vinjeta": 0.98}
    assert uzorak.boja_iz_mjera([u])[0] == "neutralno"
    assert uzorak.boja_iz_mjera([dict(u, zasicenost=0.02)])[0] == "crnobijelo"
    assert uzorak.boja_iz_mjera([dict(u, vinjeta=0.6)])[0] == "kino"
    assert uzorak.boja_iz_mjera([dict(u, toplina=0.2)])[0] == "toplo"
    assert uzorak.boja_iz_mjera([dict(u, toplina=-0.15)])[0] == "hladno"
    assert uzorak.boja_iz_mjera([dict(u, zasicenost=0.6, kontrast=0.25)])[0] == "zivo"
    assert uzorak.boja_iz_mjera([])[0] == "neutralno"


def _wav(path, stanka, n=12, sr=16000):
    """Govor = ton 0,35 s, između riječi tišina `stanka` s."""
    x = []
    for k in range(n):
        t = np.arange(int(0.35 * sr)) / sr
        x.append(0.4 * np.sin(2 * np.pi * (180 + 20 * k) * t))
        x.append(np.zeros(int(stanka * sr)))
    a = (np.concatenate([np.zeros(sr // 4)] + x) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())
    return path


def test_stanke_iz_zvuka(tmp_path):
    tijesno = uzorak.stanke(_wav(tmp_path / "t.wav", 0.1))
    assert tijesno and abs(np.median(tijesno) - 0.1) < 0.06
    assert uzorak.rezanje_iz_stanki(tijesno)[0] == [0.02, 0.06]
    dah = uzorak.stanke(_wav(tmp_path / "d.wav", 0.6))
    assert uzorak.rezanje_iz_stanki(dah)[0] in ([0.08, 0.2], [0.1, 0.25])


# ---------------------------------------------------------------- naši renderi kao uzorci
@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    pytest.importorskip("cv2")
    import make_montaza_klip as MK
    return MK.make_projekt(tmp_path_factory.mktemp("uzorak čž"), SCRIPTS)


@pytest.fixture(scope="module")
def renderi(projekt):
    import render
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    out = {}
    for stil, mont, boja in [("udarno", "jako", None), ("kutija", "prica", None), ("suncani", "energija", None),
                             ("cisto", "mirno", "crnobijelo")]:
        e = dict(edit, stil=stil, montaza=mont, titlovi=True)
        if boja:
            e["boja_slike"] = boja
        ime = f"r_{stil}_{mont}.mp4"
        render.render(projekt, e, izlaz=ime, verzija=False, prevedi=False, ispis=False)
        out[(stil, mont)] = projekt / ime
    return out


@pytest.mark.parametrize("stil,mont", [("udarno", "jako"), ("kutija", "prica"), ("suncani", "energija"),
                                       ("cisto", "mirno")])
def test_krug_montaza_i_titlovi(renderi, stil, mont):
    rez, raw, p = uzorak.analiziraj(renderi[(stil, mont)], ispis=False)
    assert rez["montaza"]["ime"] == mont, (rez["montaza"], p)
    s = load_json(STYLES_DIR / f"{stil}.json")
    t = rez["titlovi"]
    assert t["nadeno"], t
    assert t["pozicija"] == s["pozicija"]
    assert abs(math.log(t["velicina"] / s["velicina"])) < math.log(1.3), (t["velicina"], s["velicina"])
    assert min(int(t["boja_teksta"][k:k + 2], 16) for k in (1, 3, 5)) >= 0xD8, t["boja_teksta"]   # bijela
    assert t["sjaj"] is None, t                    # obrub, sjena i kutija iza riječi nisu sjaj (neon)
    if stil == "udarno":
        assert t["rijeci"] == 1
        assert t["boja_isticanja"] and int(t["boja_isticanja"][3:5], 16) > 200     # zelena
    if mont == "jako":
        un = [x for x in p["nagli"] if x["faktor"] > 1]
        assert un and all(1.12 < x["faktor"] < 1.2 for x in un)                   # ×1,16
        assert rez["ritam"]["rezova"]["zum"] >= 2
    if mont == "prica":
        assert p["polagani"] and all(1.03 < x["faktor"] < 1.12 for x in p["polagani"])   # ×1,08
    if mont == "mirno":
        assert rez["boja"]["ime"] == "crnobijelo"
        assert not p["nagli"] and not p["polagani"]
    # vlastita montaža (M5.8c2): izmjereni brojevi blizu onih iz stila
    v = rez["montaza"]["vlastita"]
    if mont == "jako":
        assert set(v) == {"rez"} and 1.12 < v["rez"]["zum"] < 1.2
    if mont == "prica":
        assert set(v) == {"recenica"} and 1.03 < v["recenica"]["zum"] < 1.12
    if mont == "energija":
        assert set(v) == {"rez", "naglasak", "hook"}, v
        assert 1.06 < v["rez"]["zum"] < 1.14 and 1.17 < v["naglasak"]["zum"] < 1.27 and v["hook"]["zum"] > 1.15
    if mont == "mirno":
        assert v == {}


def test_sjaj_pomocne():
    assert uzorak.sabranost_nijansi([90] * 50 + [150] * 20) == 1.0        # plavo + ružičasto
    assert uzorak.sabranost_nijansi(list(range(0, 180, 3)) * 2) < 0.5      # šarena pozadina
    assert uzorak.sabranost_nijansi([90] * 5) == 0.0
    cijan, roza = [255, 225, 77], [210, 90, 255]                          # BGR
    g, d, u = uzorak._boje_sjaja([cijan] * 80 + [roza] * 20)
    assert g == "#4DE1FF" and d == "#FF5AD2" and abs(u - 0.2) < 0.01
    assert uzorak._boje_sjaja([cijan] * 98 + [roza] * 2)[1] is None
    r = lambda y, h=20: {"y": y, "h": h}  # noqa: E731
    assert uzorak._broj_redaka([r(100), r(101), r(99)]) == 1               # riječi u istom retku
    assert uzorak._broj_redaka([r(100), r(124)]) == 2


def test_neon_titlovi(projekt, renderi, tmp_path):
    """Svijetleći titlovi bez tamnog ruba (Neon: bijela slova, plavi sjaj, istaknuto ružičasto) → nađeni, sjaj i
    isticanje izmjereni, osnova Neon s bojom sjaja iz uzorka; usporedba sa stilom bez sjaja javi razliku."""
    import shutil

    import render
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    render.render(projekt, dict(edit, stil="neon", montaza="mirno", titlovi=True), izlaz="r_neon.mp4",
                  verzija=False, prevedi=False, ispis=False)
    rez, _, _ = uzorak.analiziraj(projekt / "r_neon.mp4", ispis=False)
    t = rez["titlovi"]
    s = load_json(STYLES_DIR / "neon.json")
    assert t["nadeno"] and t["pozicija"] == "dolje" and t["udio_sjaja"] >= 0.8, t
    assert abs(math.log(t["velicina"] / s["velicina"])) < math.log(1.3), t["velicina"]
    rgb = lambda h: [int(h[k:k + 2], 16) for k in (1, 3, 5)]  # noqa: E731
    assert math.dist(rgb(t["sjaj"]), rgb(s["sjaj"]["boja"])) < 60, t["sjaj"]
    assert t["boja_isticanja"] and math.dist(rgb(t["boja_isticanja"]), rgb(s["boja_isticanja"])) < 60, t
    assert t["boja_teksta"] == "#FFFFFF" and t["redaka"] <= 2
    assert any("svijetle (sjaj" in x for x in uzorak.izvjestaj(rez))
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    res = uzorak.napravi(projekt / "r_neon.mp4", ime="moj_neon", stilovi_dir=sty, izlaz=tmp_path / "u", ispis=False)
    st = res["stil_json"]
    assert st["uzorak"]["osnova"] == "neon" and st["sjaj"]["boja"] == t["sjaj"]
    assert st["boja_obruba"] == t["sjaj"] and st["boja_isticanja"] == t["boja_isticanja"]
    # usporedba: uzorak neon ↔ Udarno (tamni obrub) → sjaj je razlika sa savjetom
    u, tv = uzorak._brojke(rez), uzorak._brojke(uzorak.analiziraj(renderi[("udarno", "jako")], ispis=False)[0])
    red, _, _ = uzorak.usporedi_brojke(u, tv)
    r = next(x for x in red if x["kljuc"] == "sjaj")
    assert r["ocjena"] == "razlika" and "neon" in r["savjet"]
    red, sl, _ = uzorak.usporedi_brojke(u, u)
    assert sl == 1.0 and next(x for x in red if x["kljuc"] == "sjaj")["ocjena"] == "isto"


def test_bez_titlova(projekt):
    import render
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    render.render(projekt, dict(edit, stil="cisto", titlovi=False), izlaz="bez.mp4", verzija=False, prevedi=False,
                  ispis=False)
    rez, _, _ = uzorak.analiziraj(projekt / "bez.mp4", ispis=False)
    assert not rez["titlovi"]["nadeno"]                     # nacrtani lik i pločice nisu titl
    assert any("nisam našao titlove" in x for x in uzorak.izvjestaj(rez))


def test_napravi_stil(renderi, tmp_path, monkeypatch):
    import shutil

    import common
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    res = uzorak.napravi(renderi[("udarno", "jako")], ime="Moj Udarni", naziv="Moj udarni", stilovi_dir=sty,
                         izlaz=tmp_path / "izl", ispis=False)
    assert res["ime"] == "moj_udarni" and res["osnova"] == "udarno"
    st = load_json(sty / "moj_udarni.json")
    assert st["naziv"] == "Moj udarni" and st["montaza"] == "jako" and st["pozicija"] == "sredina"
    assert st["font"] == "Anton" and st["uzorak"]["izvor"] == "r_udarno_jako.mp4"
    assert 1.12 < st["montaza_vlastita"]["rez"]["zum"] < 1.2                    # vlastiti brojevi (M5.8c2)
    assert st["boja_slike"] == "uzorak" and set(st["boja_cilj"]) == set(boja.KLJUCEVI)
    assert any("Vlastita montaža" in x for x in res["ispis"])
    assert (tmp_path / "izl" / "uzorak.png").exists() and (tmp_path / "izl" / "uzorak.json").exists()
    assert any("Novi stil: moj_udarni" in x for x in res["ispis"])
    # ne prepisuje bez --prepisi, nikad ugrađeni stil
    with pytest.raises(uzorak.Greska):
        uzorak.napravi(renderi[("udarno", "jako")], ime="moj_udarni", stilovi_dir=sty, izlaz=tmp_path / "i2",
                       ispis=False)
    with pytest.raises(uzorak.Greska):
        uzorak.napravi(renderi[("udarno", "jako")], ime="udarno", stilovi_dir=sty, izlaz=tmp_path / "i3",
                       ispis=False, prepisi=True)
    # --osnova: font i način od drugog stila, mjerenja ista
    res2 = uzorak.napravi(renderi[("kutija", "prica")], ime="moja_prica", osnova="elegantno", stilovi_dir=sty,
                          izlaz=tmp_path / "i4", ispis=False)
    st2 = load_json(sty / "moja_prica.json")
    assert res2["osnova"] == "elegantno" and st2["font"] == "DM Serif Display" and st2["montaza"] == "prica"
    # novi stil radi kao svaki drugi: render ga učita, montaža iz stila
    import render
    monkeypatch.setattr(common, "STYLES_DIR", sty)
    rs = render.resolve_style({"stil": "moj_udarni", "zoom": None})
    assert rs["montaza"] == "jako" and rs["naziv"] == "Moj udarni" and rs["montaza_vlastita"]["rez"]
    # --najblize: samo najbliži od ugrađenih, kao prije
    uzorak.napravi(renderi[("udarno", "jako")], ime="samo_najblize", stilovi_dir=sty, izlaz=tmp_path / "i6",
                   ispis=False, vlastito=False)
    st6 = load_json(sty / "samo_najblize.json")
    assert "montaza_vlastita" not in st6 and "boja_cilj" not in st6 and st6["boja_slike"] in boja.GRADES
    # samo mjerenja: nema stila
    res3 = uzorak.napravi(renderi[("cisto", "mirno")], samo_mjeri=True, stilovi_dir=sty, izlaz=tmp_path / "i5",
                          ispis=False)
    assert res3["stil"] is None and res3["mjerenja"]["montaza"]["ime"] == "mirno"


# ---------------------------------------------------------------- vlastiti brojevi kroz render (M5.8c2)
def test_vlastita_montaza_kroz_render(projekt, tmp_path, monkeypatch):
    """Stil s vlastitim zumom koji nema nijedan od 7 (×1,28) → render → uzorak izmjeri ×1,28 natrag."""
    import shutil

    import common
    import render
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    st = load_json(sty / "cisto.json")
    st.update(montaza="naglasak", montaza_vlastita={"naglasak": {"tip": "trzaj", "zum": 1.28, "razmak": 3.0}})
    (sty / "moj_zum.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(common, "STYLES_DIR", sty)
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    e = {k: v for k, v in edit.items() if k not in ("montaza", "zoom")}
    res = render.render(projekt, dict(e, stil="moj_zum", titlovi=False), izlaz="r_vlastiti.mp4", verzija=False,
                        prevedi=False, ispis=False)
    assert res["montaza"] == "naglasak"
    rez, _, p = uzorak.analiziraj(projekt / "r_vlastiti.mp4", ispis=False)
    v = rez["montaza"]["vlastita"]
    assert rez["montaza"]["ime"] == "naglasak" and abs(v["naglasak"]["zum"] - 1.28) < 0.05, (v, p["nagli"])


def test_boja_iz_uzorka_kroz_render(renderi, projekt, tmp_path, monkeypatch):
    """Uzorak u toploj boji (Priča) → stil s bojom iz uzorka → tvoj video izmjeren je blizu uzorka."""
    import shutil

    import common
    import render
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    res = uzorak.napravi(renderi[("kutija", "prica")], ime="topli", stilovi_dir=sty, izlaz=tmp_path / "u",
                         ispis=False)
    cilj = res["stil_json"]["boja_cilj"]
    monkeypatch.setattr(common, "STYLES_DIR", sty)
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    e = {k: v for k, v in edit.items() if k not in ("montaza", "zoom", "boja_slike")}
    render.render(projekt, dict(e, stil="topli", titlovi=False), izlaz="r_topli.mp4", verzija=False,
                  prevedi=False, ispis=False)
    render.render(projekt, dict(e, stil="cisto", montaza="mirno", titlovi=False), izlaz="r_neutralno.mp4",
                  verzija=False, prevedi=False, ispis=False)
    m_topli = uzorak.analiziraj(projekt / "r_topli.mp4", ispis=False)[0]["boja"]["mjere"]
    m_neu = uzorak.analiziraj(projekt / "r_neutralno.mp4", ispis=False)[0]["boja"]["mjere"]
    for k in ("toplina", "zasicenost", "kontrast"):
        assert abs(m_topli[k] - cilj[k]) <= abs(m_neu[k] - cilj[k]) + 0.005, (k, m_topli, m_neu, cilj)
    assert abs(m_topli["toplina"] - cilj["toplina"]) < 0.025, (m_topli, cilj)
    assert (projekt / "boja_izvora.json").exists()


# ---------------------------------------------------------------- usporedba uzorka i tvog videa (M5.8c2b1)
def _brojke(**kw):
    b = {"trajanje": 20.0, "rezova_u_minuti": 20.0, "prosjek_kadra": 3.0, "nagli_u_minuti": 6.0,
         "faktor_zuma": 1.15, "polagani_udio": 0.0, "krupno_udio": 0.4, "pad": False, "zasicenost": 0.35,
         "kontrast": 0.15, "svjetlina": 0.45, "toplina": 0.02, "vinjeta": 0.95, "stanke": 0.2, "montaza": "jako",
         "boja": "neutralno", "titlovi": True, "pozicija": "dolje", "velicina": 80, "rijeci": 2.0,
         "boja_teksta": "#FFFFFF", "boja_isticanja": "#FFDC00"}
    b.update(kw)
    return b


def test_ocjena_i_tolerancije():
    assert uzorak._ocjena("rezova_u_minuti", 20, 22) == "isto"
    assert uzorak._ocjena("rezova_u_minuti", 20, 30) == "blizu"
    assert uzorak._ocjena("rezova_u_minuti", 24, 0) == "razlika"
    assert uzorak._ocjena("rezova_u_minuti", 0, 0.5) == "isto"           # oba bez rezova
    assert uzorak._ocjena("toplina", 0.0, 0.02) == "isto"
    assert uzorak._ocjena("toplina", 0.0, -0.07) == "razlika"
    assert uzorak._ocjena("faktor_zuma", 1.15, None) == "razlika"
    assert uzorak._ocjena("faktor_zuma", None, None) == "isto"
    assert uzorak._ocjena("pozicija", "dolje", "sredina") == "razlika"
    assert uzorak._ocjena("pad", True, True) == "isto"
    assert uzorak._ocjena("boja_teksta", "#FFFFFF", "#F0F0F0") == "isto"
    assert uzorak._ocjena("boja_teksta", "#FFFFFF", "#FFDC00") == "razlika"


def test_usporedi_brojke_i_savjeti():
    u = _brojke()
    red, sl, gr = uzorak.usporedi_brojke(u, dict(u))
    assert sl == 1.0 and all(r["ocjena"] == "isto" and r["savjet"] is None for r in red)
    assert {r["grupa"] for r in red} == {"Ritam", "Zumovi", "Boja", "Titlovi"}
    tv = _brojke(rezova_u_minuti=5.0, prosjek_kadra=12.0, nagli_u_minuti=0.0, faktor_zuma=None, toplina=-0.08,
                 pozicija="sredina", velicina=120, boja_isticanja=None)
    red, sl, gr = uzorak.usporedi_brojke(u, tv)
    po = {r["kljuc"]: r for r in red}
    assert 0.3 < sl < 0.85 and gr["Ritam"] < 1 and gr["Boja"] < 1
    assert po["rezova_u_minuti"]["ocjena"] == "razlika" and "više rezova" in po["rezova_u_minuti"]["savjet"]
    assert "naglasak" in po["nagli_u_minuti"]["savjet"]
    assert "toplije" in po["toplina"]["savjet"] and "uzorak" in po["toplina"]["savjet"]
    assert '"pozicija": "dolje"' in po["pozicija"]["savjet"]
    assert '"velicina": 80' in po["velicina"]["savjet"] and "manji" in po["velicina"]["savjet"]
    assert '"boja_isticanja": "#FFDC00"' in po["boja_isticanja"]["savjet"]
    L = uzorak._izvjestaj_usporedbe("u.mp4", "t.mp4", red, sl, gr, u, tv)
    assert any(x.startswith("Sličnost:") for x in L) and any("Što promijeniti" in x for x in L)
    # uzorak bez titlova: detalji titlova se ne uspoređuju; bez stanki: nema retka stanki
    red2, _, _ = uzorak.usporedi_brojke(_brojke(titlovi=False, stanke=None), tv)
    k2 = {r["kljuc"] for r in red2}
    assert "titlovi" in k2 and not k2 & {"pozicija", "velicina", "rijeci", "boja_teksta", "stanke"}


def test_nadji_video(tmp_path):
    proj = tmp_path / "projekt"
    proj.mkdir()
    for n in ("reel_v1.mp4", "reel_v2.mp4", "reel_v10.mp4", "reel_v11_pregled.mp4"):
        (proj / n).write_bytes(b"x")
    assert uzorak._nadji_video(proj).name == "reel_v10.mp4"           # zadnja puna verzija, ne pregled
    with pytest.raises(uzorak.Greska):
        uzorak._nadji_video(tmp_path / "nema.mp4")
    sty = tmp_path / "styles"
    sty.mkdir()
    (sty / "moj.json").write_text(json.dumps({"uzorak": {"izvor": "r.mp4", "putanja": str(proj / "reel_v1.mp4")}}),
                                  encoding="utf-8")
    assert uzorak._nadji_video("moj", sty, "uzorak").name == "reel_v1.mp4"
    (sty / "stari.json").write_text(json.dumps({"uzorak": {"izvor": "r.mp4"}}), encoding="utf-8")
    with pytest.raises(uzorak.Greska, match="ne pamti"):
        uzorak._nadji_video("stari", sty, "uzorak")


def test_usporedi_renderi(renderi, tmp_path):
    """Uzorak Udarno+jako ↔ tvoj Čisto+mirno: razlike u zumovima i titlovima; slika, video, json, txt."""
    import subprocess

    from common import ffprobe
    u, t = renderi[("udarno", "jako")], renderi[("cisto", "mirno")]
    res = uzorak.usporedi(u, t, izlaz=tmp_path / "usp čć", ispis=False)
    po = {r["kljuc"]: r for r in res["redovi"]}
    assert res["slicnost"] < 0.7, res["ispis"]
    assert po["nagli_u_minuti"]["ocjena"] == "razlika" and po["krupno_udio"]["ocjena"] == "razlika"
    assert po["pozicija"]["ocjena"] == "razlika" and '"pozicija": "sredina"' in po["pozicija"]["savjet"]
    assert po["velicina"]["tvoj"] < po["velicina"]["uzorak"]
    for f in ("usporedba.png", "usporedba.mp4", "usporedba.json", "usporedba.txt"):
        assert (tmp_path / "usp čć" / f).exists(), f
    assert "Sličnost" in (tmp_path / "usp čć" / "usporedba.txt").read_text(encoding="utf-8")
    from PIL import Image
    im = Image.open(res["slika"])
    assert im.width > 600 and im.height > 900
    r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json",
                        str(res["video"])], capture_output=True, text=True)
    st = json.loads(r.stdout)["streams"]
    v = next(s for s in st if s["codec_type"] == "video")
    assert v["height"] == 854 and v["width"] >= 2 * 470 and any(s["codec_type"] == "audio" for s in st)
    # isti video s obje strane: sve isto
    res2 = uzorak.usporedi(u, u, izlaz=tmp_path / "isto", video=False, ispis=False)
    assert res2["slicnost"] == 1.0 and res2["video"] is None
    assert any("isti ili blizu" in x for x in res2["ispis"])


def test_usporedi_cli_i_stil_pamti_uzorak(renderi, tmp_path):
    import shutil
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    res = uzorak.napravi(renderi[("kutija", "prica")], ime="pamti", stilovi_dir=sty, izlaz=tmp_path / "u",
                         ispis=False)
    assert Path(res["stil_json"]["uzorak"]["putanja"]) == renderi[("kutija", "prica")].resolve()
    out = uzorak.usporedi("pamti", renderi[("kutija", "prica")], izlaz=tmp_path / "c", video=False,
                          stilovi_dir=sty, ispis=False)
    assert out["slicnost"] == 1.0


# ---------------------------------------------------------------- M5.10b: efekti tvog videa, uloge boja sjaja
def test_rijeci_stupci():
    m = np.zeros((40, 200), np.uint8)
    for a, b in [(10, 20), (23, 33), (36, 50), (80, 95), (98, 110), (150, 190)]:   # 3 riječi, slova blizu
        m[10:30, a:b] = 1
    st = uzorak.rijeci_stupci(m, (0, 10, 200, 20))
    assert st == [(10, 50), (80, 110), (150, 190)]
    assert uzorak.rijeci_u_retku(m, (0, 10, 200, 20)) == 3
    assert uzorak.rijeci_stupci(m, (150, 10, 40, 20)) == [(150, 190)]


def _r(y, rijeci, h=40):
    return {"y": y, "h": h, "sjaj_rijeci": [[cx, k] for cx, k in rijeci]}


def test_uloge_sjaja():
    C, P = 9, 15                     # cijan (sjaj) i ružičasto (isticanje), košare po 20°
    # retci s 3 riječi: ružičasta na jednoj → isticanje je ružičasta, i kad je glavna (1) po pikselima
    po = {k: [_r(800, [(0.3, C), (0.5, C), (0.7, P)])] for k in range(6)}
    assert uzorak._uloge_sjaja(po, C, P) == (2, "retci")
    assert uzorak._uloge_sjaja(po, P, C) == (1, "retci")
    # karaoke s 2 riječi: boja se seli s riječi na riječ dok komad stoji; jedna riječ u retku je uvijek istaknuta
    po = {}
    for j in range(8):
        k = 4 * j
        po[k] = [_r(800, [(0.4, P), (0.6, C)])]
        po[k + 1] = [_r(800, [(0.4, C), (0.6, P)])]
        po[k + 2] = [_r(800, [(0.5, P)])]                    # komad od jedne riječi (ili kratka riječ bez sjaja)
    assert uzorak._uloge_sjaja(po, P, C) == (1, "karaoke")  # ružičasta ima više piksela, ali je isticanje
    assert uzorak._uloge_sjaja(po, C, P) == (2, "karaoke")
    # riječi u dva komada retka (svaka riječ svoj redak u maski) su jedan redak
    po = {k: [_r(800, [(0.3, C)]), _r(802, [(0.5, C)]), _r(799, [(0.7, P)])] for k in range(6)}
    assert uzorak._uloge_sjaja(po, C, P) == (2, "retci")
    # bez dokaza: druga boja (manje piksela) je isticanje
    assert uzorak._uloge_sjaja({0: [_r(800, [(0.5, C)])]}, C, P) == (2, "pikseli")
    assert uzorak._blizu_kos(10, C, P) == 1 and uzorak._blizu_kos(3, C, P) == 0 and uzorak._blizu_kos(-1, C, P) == 0


def test_izuzmi_sirova_mjerenja():
    n = int(10 * uzorak.AFPS)
    dl = np.zeros(n)
    dl[45:47] = 0.13                    # trzaj u efektu (3 s)
    dl[120:122] = 0.08                  # zum stila izvan efekta (8 s)
    raw = {"dl": dl, "dl5": np.zeros(n), "ok": np.ones(n, bool), "trajanje": 10.0,
           "rezovi": [2.0, 3.1, 5.0, 8.0],
           "titlovi": [{"t": k / 5, "redci": []} for k in range(50)],
           "boja": [{"x": k} for k in range(50)]}
    efekti_ = [{"id": "E1", "tip": "trzaj", "skupina": "kamera", "od": 2.0, "do": 3.0},
               {"id": "E2", "tip": "iza", "skupina": "grafika", "od": 6.0, "do": 7.0}]
    iz = uzorak.izuzmi(raw, efekti_, rezovi_montaze=[3.05])
    assert not iz["preskoceno"] and 2.6 < iz["sekundi"] < 3.1
    assert raw["dl"][45] == 0 and raw["dl"][120] > 0
    assert raw["rezovi"] == [3.1, 5.0, 8.0]               # 2.0 je početak trzaja, 3.1 je pravi rez montaže
    assert 12 <= 50 - len(raw["boja"]) <= 16              # boja: 2 × ~1,4 s po 5 uzoraka/s
    ts = [u["t"] for u in raw["titlovi"]]
    assert 2.4 in ts and 6.4 not in ts                     # tekst grafike ne ulazi u titlove; trzaj ne smeta titlu
    assert raw["trajanje_mjereno"] == pytest.approx(10.0 - iz["sekundi"], abs=0.01)
    p = uzorak.pokreti(raw["dl"], raw["ok"], raw["rezovi"], raw["trajanje_mjereno"], dl5=raw["dl5"],
                       izuzeto=raw["izuzeto"])
    assert [round(x["t"]) for x in p["nagli"]] == [8]
    # efekti preko gotovo cijelog videa: mjeri se sve
    raw2 = dict(raw, dl=dl.copy(), rezovi=[1.0])
    iz2 = uzorak.izuzmi(raw2, [{"id": "E1", "tip": "film", "skupina": "boja", "od": 0.0, "do": 9.0}])
    assert iz2["preskoceno"] and "mjerim cijeli video" in iz2["razlog"] and raw2["rezovi"] == [1.0]
    assert any("mjerim cijeli video" in x for x in uzorak.opis_izuzeca(iz2))


def test_neon_karaoke_dvije_rijeci(projekt, tmp_path, monkeypatch):
    """Neon s 2 riječi u komadu i puno naglasaka: ružičasto isticanje ima više piksela od plavog sjaja, ali uloge
    se ne smiju zamijeniti (demo M5: sjaj #DC59BD / isticanje #4DC3D9)."""
    import shutil

    import common
    import render
    sty = tmp_path / "styles"
    shutil.copytree(STYLES_DIR, sty)
    s = load_json(sty / "neon.json")
    (sty / "neon2.json").write_text(json.dumps(dict(s, max_rijeci=2), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(common, "STYLES_DIR", sty)
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    e = dict(edit, stil="neon2", montaza="mirno", titlovi=True,
             naglasi=["marko", "klimu", "filter", "toplom", "najvažnije", "gotovo", "nova"])
    render.render(projekt, e, izlaz="r_neon2.mp4", verzija=False, prevedi=False, ispis=False)
    t = uzorak.analiziraj(projekt / "r_neon2.mp4", ispis=False)[0]["titlovi"]
    rgb = lambda h: [int(h[k:k + 2], 16) for k in (1, 3, 5)]  # noqa: E731
    assert t["sjaj"] and math.dist(rgb(t["sjaj"]), rgb(s["sjaj"]["boja"])) < 60, t
    assert t["boja_isticanja"] and math.dist(rgb(t["boja_isticanja"]), rgb(s["boja_isticanja"])) < 60, t
    assert t.get("sjaj_po") in ("karaoke", "retci"), t


def test_usporedi_bez_efekata_iz_edit_json(projekt, tmp_path, monkeypatch):
    """Isti montirani reel bez efekata (v1) i s trzajem i starim filmom (v2): mjere zumova i boje kod v2 bez
    dijelova s efektima → isto kao v1; bez toga film pokvari vinjetu, a trzaj zumove."""
    import shutil
    import subprocess
    proj = tmp_path / "moj projekt"
    proj.mkdir()
    for f in ("project.json", "transcript.json", "edit.json", "source.mp4"):
        shutil.copy(projekt / f, proj / f)
    e = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    e.update(stil="suncani", montaza="naglasak", titlovi=True)
    (proj / "edit.json").write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")

    def run(*a):
        r = subprocess.run([sys.executable, str(SCRIPTS / a[0]), *map(str, a[1:])], capture_output=True,
                           text=True, encoding="utf-8")
        assert r.returncode == 0, r.stdout + r.stderr
    run("render.py", proj)
    run("efekti.py", proj, "dodaj", "trzaj", "0:01.5-0:02.4")
    run("efekti.py", proj, "dodaj", "film", "0:05-0:06.5")
    run("render.py", proj)
    assert uzorak.efekti_videa(proj / "reel_v1.mp4")["efekti"] == []
    pv = uzorak.efekti_videa(proj / "reel_v2.mp4")
    assert [(x["tip"], x["skupina"]) for x in pv["efekti"]] == [("trzaj", "kamera"), ("film", "boja")]
    assert abs(pv["efekti"][0]["od"] - 1.5) < 0.05 and abs(pv["efekti"][1]["do"] - 6.5) < 0.05
    assert len(pv["rezovi"]) == 4                         # 5 kadrova
    shutil.copy(proj / "reel_v2.mp4", proj / "kopija.mp4")
    assert uzorak.efekti_videa(proj / "kopija.mp4") is None     # ne znamo od kojeg edita je
    res = uzorak.usporedi(proj / "reel_v1.mp4", proj, izlaz=tmp_path / "s", video=False, ispis=False)
    po = {r["kljuc"]: r for r in res["redovi"]}
    assert po["vinjeta"]["ocjena"] == "isto" and po["faktor_zuma"]["ocjena"] == "isto", res["ispis"]
    assert po["rezova_u_minuti"]["ocjena"] == "isto" and res["slicnost"] >= 0.95, res["ispis"]
    assert any("E1 trzaj" in x and "ne ulaze u mjere" in x for x in res["ispis"])
    js = json.loads((tmp_path / "s" / "usporedba.json").read_text(encoding="utf-8"))
    assert js["izuzeto"]["tvoj"]["efekata"] == 2 and js["izuzeto"]["uzorak"] is None
    # bez izuzimanja (stari način): razlika
    monkeypatch.setattr(uzorak, "efekti_videa", lambda v: None)
    res0 = uzorak.usporedi(proj / "reel_v1.mp4", proj, izlaz=tmp_path / "s0", video=False, ispis=False)
    assert res0["slicnost"] < res["slicnost"] - 0.1, (res0["ispis"], res["ispis"])
