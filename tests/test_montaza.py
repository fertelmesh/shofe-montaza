"""Stilovi montaže (M5.8b2): izbor stila (edit.montaza > zoom > stil), rečenice, krupni kadar na rezu i na
početku rečenice, pokreti kamere (zum na naglasku, kroz rečenicu, pad na prvoj riječi), stari stilovi isti kao
prije, pravi render (lice veće za vrijeme zuma) i galerija montaže."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import efekti  # noqa: E402
import montaza  # noqa: E402
import render  # noqa: E402
from common import list_styles, load_style  # noqa: E402

FPS = 30


def ws_iz(recenice, nag=(), rijec=0.36, razmak=0.06, pauza=0.9):
    ws, t = [], 0.3
    for r in recenice:
        for w in r.split():
            ws.append({"t": w, "s": round(t, 3), "e": round(t + rijec, 3), "hl": w.strip(",.!?") in nag})
            t += rijec + razmak
        t += pauza
    return ws, round(t, 3)


REC = ["Bok, ja sam Marko iz Kutine.", "Danas čistimo klimu bez majstora.",
       "Prvo skinete poklopac i izvadite filter.", "Filter operete toplom vodom, to je najvažnije.",
       "I gotovo, klima radi kao nova!"]


def st_m(ime):
    return render.resolve_style({"stil": "cisto", "montaza": ime})


def test_izbor_stila_montaze():
    assert montaza.odaberi({"montaza": "naglasak"}, {"zoom": "jako"}) == ("naglasak", True)
    assert montaza.odaberi({"montaza": "Priča"}, {}) == ("prica", True)               # alias, veliko slovo
    assert montaza.odaberi({"zoom": "blago"}, {"montaza": "energija"}) == ("blago", False)
    assert montaza.odaberi({}, {"montaza": "dvije_kamere", "zoom": "jako"}) == ("dvije_kamere", False)
    assert montaza.odaberi({"zoom": None}, {"zoom": "jako"}) == ("jako", False)
    assert montaza.odaberi({}, {}) == ("mirno", False)
    with pytest.raises(SystemExit):
        montaza.odaberi({"montaza": "nepostoji"}, {})
    # svi stari stilovi titlova bez "montaza" ključa: montaža iz zoom (izgleda isto kao prije)
    for ime in list_styles():
        st = render.resolve_style({"stil": ime})
        assert st["montaza"] == montaza.IZ_ZOOMA[load_style(ime)["zoom"]]
    assert len(montaza.STILOVI) == 7 and set(montaza.REDOSLIJED) == set(montaza.STILOVI)
    assert len(montaza.popis()) == 7


def test_izricita_montaza_donosi_rezanje_i_boju():
    st = render.resolve_style({"stil": "cisto", "montaza": "prica"})
    assert st["rezanje"] == [0.08, 0.22] and st["boja_slike"] == "toplo"
    st = render.resolve_style({"stil": "cisto", "montaza": "prica", "boja_slike": "hladno"})
    assert st["boja_slike"] == "hladno"                       # tvoja boja slike pobjeđuje
    st = render.resolve_style({"stil": "udarno"})              # montaža iz stila: rezanje i boja od stila
    assert st["rezanje"] == load_style("udarno")["rezanje"] and st["boja_slike"] == load_style("udarno")["boja_slike"]


def test_recenice():
    ws, _ = ws_iz(REC)
    rec = montaza.recenice(ws)
    assert len(rec) == 5
    assert [ws[i0]["t"] for i0, _, _, _ in rec] == ["Bok,", "Danas", "Prvo", "Filter", "I"]
    # bez interpunkcije: tišina dulja od 0,7 s je kraj rečenice
    ws2 = [dict(w, t=w["t"].strip(".,!")) for w in ws]
    assert len(montaza.recenice(ws2)) == 5
    ws3, _ = ws_iz(["jedan dva tri četiri"], pauza=0.0)
    assert len(montaza.recenice(ws3)) == 1


def stari_zoom_ranges(cuts, z):
    factor, min_gap = render.ZOOM[z]
    on, last, res = False, 0.0, []
    for n, c in enumerate(cuts):
        if n > 0 and c["o"] - last >= min_gap:
            on, last = not on, c["o"]
        if on:
            s, e = c["o"], c["o"] + (c["b"] - c["a"])
            if res and abs(res[-1][1] - s) < 1e-6:
                res[-1][1] = e
            else:
                res.append([s, e])
    return factor, res


def test_krupni_kadar_na_rezu_isti_kao_prije():
    cuts, o = [], 0.0
    for d in (1.2, 0.5, 2.0, 0.4, 0.9, 3.1, 1.0):
        cuts.append({"a": o + 5, "b": o + 5 + d, "o": o})
        o += d
    for z in ("blago", "jako"):
        assert render.zoom_ranges(cuts, render.resolve_style({"stil": "cisto", "zoom": z})) == stari_zoom_ranges(cuts, z)
    assert render.zoom_ranges(cuts, render.resolve_style({"stil": "cisto"})) == (None, [])


def test_dvije_kamere_na_pocetku_recenice():
    ws, total = ws_iz(REC)
    cuts = [{"a": 0.0, "b": total, "o": 0.0}]          # bez ijednog reza
    f, zr = montaza.rasponi(cuts, ws, st_m("dvije_kamere"), FPS)
    assert f == 1.12 and zr
    pocetci = [s for _, _, s, _ in montaza.recenice(ws)]
    for a, b in zr:
        assert any(abs(a - (s - montaza.UNAPRIJED)) < 1.5 / FPS for s in pocetci)   # mijenja se na početku rečenice
        assert b - a >= 2.5 - 1e-6 or abs(b - total) < 1e-6
    # bez riječi nema izmjene
    assert montaza.rasponi(cuts, [], st_m("dvije_kamere"), FPS) == (None, [])


def test_naglasak_zum_na_naglasenoj_rijeci():
    ws, total = ws_iz(REC, nag=("klimu", "najvažnije", "gotovo"))
    mx = montaza.pokreti(ws, st_m("naglasak"), FPS, total)
    assert mx and all(x["tip"] == "trzaj" and x["p"]["zum"] == 1.15 and x["p"]["zvuk"] == "ne" for x in mx)
    klimu = next(w for w in ws if w["t"] == "klimu")
    assert abs(mx[0]["s"] - (klimu["s"] - montaza.UNAPRIJED)) < 1.5 / FPS      # zum na riječi
    for a, b in zip(mx, mx[1:]):
        assert b["s"] - a["s"] >= 6.0 - 1e-6 and b["s"] >= a["e"]                # rijetko
    for x in mx:
        assert abs(x["s"] * FPS - round(x["s"] * FPS)) < 1e-6 and x["e"] <= total
        assert montaza.DRZI_MIN - 1e-6 <= x["e"] - x["s"] <= montaza.DRZI_MAX + 1e-6
    # naglašena riječ na kraju rečenice: zum krene na početku njene fraze (iza zareza), ne na zadnjoj riječi
    ws2, total2 = ws_iz(REC, nag=("najvažnije",))
    x = montaza.pokreti(ws2, st_m("naglasak"), FPS, total2)[0]
    to = next(w for w in ws2 if w["t"] == "to")
    assert abs(x["s"] - (to["s"] - montaza.UNAPRIJED)) < 1.5 / FPS
    # bez naglasaka: zum na početku dovoljno duge rečenice
    ws3, total3 = ws_iz(REC)
    mx3 = montaza.pokreti(ws3, st_m("naglasak"), FPS, total3)
    pocetci = [s for _, _, s, _ in montaza.recenice(ws3)]
    assert mx3 and all(any(abs(x["s"] - (s - montaza.UNAPRIJED)) < 1.5 / FPS for s in pocetci) for x in mx3)


def test_pokreti_postuju_efekte_prijelaze_i_lice():
    ws, total = ws_iz(REC, nag=("klimu", "najvažnije"))
    sve = montaza.pokreti(ws, st_m("naglasak"), FPS, total)
    prvi = sve[0]
    bez = montaza.pokreti(ws, st_m("naglasak"), FPS, total, zauzeto=[(prvi["s"] + 0.2, prvi["s"] + 0.5)])
    assert all(abs(x["s"] - prvi["s"]) > 0.1 for x in bez)            # efekt iz edit.json pobjeđuje
    lf = {"x": 0.4, "y": 0.3, "h": 0.2}
    s_licem = montaza.pokreti(ws, st_m("naglasak"), FPS, total, lice=lambda t: lf)
    assert all(x["p"]["lice"] == lf for x in s_licem)
    # trzaj u krupnom kadru stila: krene od tog zuma; polagani zum u krupnom kadru se ne radi
    kr = [(prvi["s"] - 1.0, prvi["s"] + 2.0)]
    x = montaza.pokreti(ws, st_m("naglasak"), FPS, total, krupno=kr, faktor=1.1)[0]
    assert x["p"]["od"] == 1.1
    assert efekti.zoom_expr(dict(x), "T").startswith("(1.1+")
    assert not montaza.pokreti(ws, st_m("naglasak"), FPS, total, krupno=kr)[0]["s"] == prvi["s"]
    rec = montaza.pokreti(ws, st_m("prica"), FPS, total, krupno=[(0, total)], faktor=1.1)
    assert rec == []


def test_prica_i_energija():
    ws, total = ws_iz(REC, nag=("najvažnije",))
    mx = montaza.pokreti(ws, st_m("prica"), FPS, total)
    assert mx and all(x["tip"] == "guranje" and x["p"]["zum"] == 1.08 for x in mx)
    for a, b in zip(mx, mx[1:]):
        assert b["s"] - a["e"] >= 3.0 - 1e-6                         # između dva zuma barem 3 s široko
    rec = montaza.recenice(ws)
    for x in mx:                                                     # zum traje kroz rečenicu, ne preko iduće
        nxt = [s for _, _, s, _ in rec if s > x["s"] + 0.1]
        assert not nxt or x["e"] <= nxt[0]
    en = montaza.pokreti(ws, st_m("energija"), FPS, total)
    assert en[0]["tip"] == "pad" and abs(en[0]["s"] - (ws[0]["s"] - montaza.UNAPRIJED)) < 1.5 / FPS and en[0]["p"]["zum"] == 1.35
    assert any(x["tip"] == "trzaj" and x["p"]["zum"] == 1.22 for x in en)
    assert montaza.pokreti(ws, st_m("mirno"), FPS, total) == []
    assert montaza.pokreti(ws, st_m("jako"), FPS, total) == []


def test_ispis_mnozina():
    st = st_m("naglasak")
    mx = [{"tip": "trzaj"}] * 3 + [{"tip": "pad"}]
    o = montaza.opis(st, [[0, 1]] * 21, mx)
    assert "Naglasak" in o and "21 krupni kadar" in o and "3 nagla zuma" in o and "pada" in o
    assert "5 polaganih zumova" in montaza.opis(st_m("prica"), [], [{"tip": "guranje"}] * 5)
    out = subprocess.run([sys.executable, str(SCRIPTS / "montaza.py"), "popis"], capture_output=True, text=True,
                         encoding="utf-8")
    assert out.returncode == 0 and "dvije_kamere" in out.stdout and "Priča" in out.stdout


# ---------------------------------------------------------------- pravi render
@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    pytest.importorskip("cv2")
    import make_montaza_klip as MK
    return MK.make_projekt(tmp_path_factory.mktemp("montaza čž"), SCRIPTS)


def frames(path, w=270, h=480):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                        "-pix_fmt", "bgr24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3)


def face(img):
    import kadar
    h, w = img.shape[:2]
    _, res = kadar.detector(w, h).detect(img)
    assert res is not None and len(res), "lice nije nađeno"
    d = max(res, key=lambda r: r[2] * r[3])
    return (d[0] + d[2] / 2) / w, (d[1] + d[3] / 2) / h, d[3] / h


def test_render_naglasak_lice_vece_na_mjestu(projekt):
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    ref = render.render(projekt, edit, izlaz="ref.mp4", verzija=False, prevedi=False, ispis=False)
    assert ref["montaza"] == "mirno" and ref["pokreti"] == []
    res = render.render(projekt, dict(edit, montaza="naglasak"), izlaz="nag.mp4", verzija=False, prevedi=False,
                        ispis=False)
    assert res["montaza"] == "naglasak" and res["pokreti"]
    assert abs(res["trajanje"] - ref["trajanje"]) < 0.05               # montaža ne mijenja rezove (isto rezanje)
    assert any("Montaža: Naglasak" in x for x in res["ispis"])
    a, b = frames(projekt / "ref.mp4"), frames(projekt / "nag.mp4")
    x = res["pokreti"][0]
    t = int(round((x["s"] + min(0.5, (x["e"] - x["s"]) / 2)) * FPS))
    rx, ry, rh = face(a[t])
    fx_, fy_, fh = face(b[t])
    assert 1.08 < fh / rh < 1.25, fh / rh                              # ×1,15
    assert abs(fx_ - rx) < 0.03 and abs(fy_ - ry) < 0.03              # lice ostaje na mjestu (zum prema licu)
    t0 = int(round(x["s"] * FPS)) - 3
    assert np.abs(a[t0].astype(int) - b[t0].astype(int)).mean() < 4    # prije zuma isto kao bez montaže
    t1 = int(round(x["e"] * FPS)) + 3
    if t1 < len(a):
        assert np.abs(a[t1].astype(int) - b[t1].astype(int)).mean() < 4  # poslije zuma natrag na široki


def test_render_izricita_montaza_mijenja_rezanje(projekt):
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    mir = render.render(projekt, edit, izlaz="k1.mp4", kadar="1.0", verzija=False, prevedi=False, ispis=False)
    assert mir["slike"]
    words = json.loads((projekt / "transcript.json").read_text(encoding="utf-8"))["words"]
    pj = json.loads((projekt / "project.json").read_text(encoding="utf-8"))
    tot = {}
    for m in ("energija", "mirno", "prica"):
        e = dict(edit, montaza=m)
        _, _, tot[m] = render.build_cuts(words, e, render.resolve_style(e), pj["fps"], pj["duration"])
    assert tot["energija"] < tot["mirno"] < tot["prica"]              # tijesni rezovi / rezovi s dahom


def test_galerija_montaze(projekt):
    import stilovi
    a = SimpleNamespace(samo="mirno,naglasak,dvije_kamere", od=None, brzo=True, proba=False)
    res = stilovi.cmd_montaza(projekt, a)
    assert res["video"].exists() and res["slika"].exists() and (projekt / "montaza.txt").exists()
    assert [p["ime"] for p in res["popis"]] == ["mirno", "naglasak", "dvije_kamere"]
    assert "najvažnije" in res["info"]["tekst"] and 6.0 <= res["info"]["trajanje"] <= 13.0
    assert res["popis"][1]["pokreti"]                                  # naglasak ima zum u komadu
    txt = (projekt / "montaza.txt").read_text(encoding="utf-8")
    assert '"montaza": "naglasak"' in txt and "Dvije kamere" in txt
    res2 = stilovi.cmd_montaza(projekt, a)
    assert all(p["predmemorija"] for p in res2["popis"])
    with pytest.raises(SystemExit):
        stilovi.cmd_montaza(projekt, SimpleNamespace(samo="nepostoji", od=None, brzo=True, proba=False))
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    assert "montaza" not in edit                                       # galerija ne dira edit.json


def test_galerija_montaze_vlastita(projekt, tmp_path, monkeypatch):
    """Stil titlova iz uzorka s vlastitom montažom → prva u galeriji montaže, s izmjerenim zumom (M5.8c2b2)."""
    import shutil

    import common
    import stilovi
    sty = tmp_path / "styles"
    shutil.copytree(common.STYLES_DIR, sty)
    st = load_style("cisto")
    st.update(montaza="naglasak", montaza_vlastita={"naglasak": {"tip": "trzaj", "zum": 1.28, "razmak": 3.0}})
    (sty / "moj_zum.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(common, "STYLES_DIR", sty)
    ep = projekt / "edit.json"
    staro = ep.read_text(encoding="utf-8")
    try:
        ep.write_text(json.dumps(dict(json.loads(staro), stil="moj_zum"), ensure_ascii=False), encoding="utf-8")
        a = SimpleNamespace(samo=None, od=None, brzo=True, proba=True)
        res = stilovi.cmd_montaza(projekt, a)
        assert res["stilovi"][0] == "vlastita" and len(res["stilovi"]) == 8
        vl = res["info"]["vlastita"]
        assert vl["naziv"] == "Vlastita (iz uzorka)" and "×1.28" in vl["opis"]
        a = SimpleNamespace(samo="vlastita,naglasak", od=None, brzo=True, proba=False)
        res = stilovi.cmd_montaza(projekt, a)
        assert [p["ime"] for p in res["popis"]] == ["vlastita", "naglasak"]
        z = [x for x in res["popis"][0]["pokreti"] if x["tip"] == "trzaj"]
        z2 = [x for x in res["popis"][1]["pokreti"] if x["tip"] == "trzaj"]
        assert z and z2
        assert all(abs(x["zum"] - 1.28) < 1e-6 for x in z) and all(abs(x["zum"] - 1.15) < 1e-6 for x in z2)
        txt = (projekt / "montaza.txt").read_text(encoding="utf-8")
        assert '"montaza": "vlastita"' in txt and "Vlastita (iz uzorka)" in txt
        assert stilovi.cmd_montaza(projekt, a)["popis"][0]["predmemorija"]
    finally:
        ep.write_text(staro, encoding="utf-8")
    # stil bez vlastite montaže: "vlastita" u --samo je greška, a galerija je kao prije (7)
    with pytest.raises(SystemExit):
        stilovi.cmd_montaza(projekt, SimpleNamespace(samo="vlastita", od=None, brzo=True, proba=True))
    res = stilovi.cmd_montaza(projekt, SimpleNamespace(samo=None, od=None, brzo=True, proba=True))
    assert res["stilovi"] == montaza.REDOSLIJED


# ---------------------------------------------------------------- vlastita montaža (stil iz uzorka, M5.8c2)
def test_vlastita_montaza_iz_stila():
    v = {"naglasak": {"tip": "trzaj", "zum": 1.27, "razmak": 3.0}, "rez": {"zum": 9.0, "razmak": 0.1},
         "recenica": {"zum": "x"}, "nepoznato": {"zum": 1.1}}
    c = montaza.ocisti_vlastitu(v)
    assert c["naglasak"] == {"zum": 1.27, "razmak": 3.0, "tip": "trzaj"}
    assert c["rez"] == {"zum": 1.35, "razmak": 0.4}             # granice
    assert "recenica" not in c and "nepoznato" not in c
    st = dict(load_style("cisto"), montaza="naglasak", montaza_vlastita=v)
    m = montaza.stil(st)
    assert m.get("vlastita") and m["naglasak"]["zum"] == 1.27 and "recenica" not in m
    # stil s vlastitom montažom: vrijedi dok edit.json ne izabere drugu montažu ili stari zoom
    s1 = montaza.primijeni(dict(st), {})
    assert s1["montaza"] == "naglasak" and s1["montaza_vlastita"]["naglasak"]["zum"] == 1.27
    s2 = montaza.primijeni(dict(st), {"montaza": "energija"})
    assert s2["montaza"] == "energija" and "montaza_vlastita" not in s2
    assert montaza.stil(s2)["naglasak"]["zum"] == 1.22
    assert "montaza_vlastita" not in montaza.primijeni(dict(st), {"zoom": "jako"})
    s3 = montaza.primijeni(dict(st), {"montaza": "vlastita"})
    assert s3["montaza_vlastita"]["naglasak"]["zum"] == 1.27
    with pytest.raises(SystemExit):
        montaza.primijeni(dict(load_style("cisto")), {"montaza": "vlastita"})
    # pokreti: vlastiti faktor i razmak
    ws, total = ws_iz(REC, nag=("Bok", "Danas", "Prvo", "Filter", "I"))
    mx = montaza.pokreti(ws, s1, FPS, total)
    assert mx and all(x["p"]["zum"] == 1.27 for x in mx)
    rijetko = montaza.primijeni(dict(st, montaza_vlastita={"naglasak": {"zum": 1.27, "razmak": 9.0}}), {})
    assert len(mx) > len(montaza.pokreti(ws, rijetko, FPS, total))             # razmak 3 s umjesto 9 s
    assert "vlastita" in montaza.opis(s1, [], mx)


def test_izmjena_na_frazama():
    ws, total = ws_iz(REC)
    st = dict(load_style("cisto"), montaza="dvije_kamere",
              montaza_vlastita={"izmjena": {"zum": 1.1, "min": 1.0, "na": "fraze"}})
    st = montaza.primijeni(st, {})
    f, r = montaza.rasponi([{"o": 0.0, "a": 0.0, "b": total}], ws, st, FPS)
    _, r0 = montaza.rasponi([{"o": 0.0, "a": 0.0, "b": total}], ws, st_m("dvije_kamere"), FPS)
    assert f == 1.1 and len(r) > len(r0)                         # i iza zareza („Bok, ja sam…")
    assert montaza.fraze(ws)[0] == ws[1]["s"]
