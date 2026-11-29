"""M5.10a: titlovi ne stoje ispod HTML grafike (kartica, brojač, popis …).

Predložak ostavi pojas za titl (S.titl), a titl zaobiđe izmjereni okvir grafike (alfa prozirnog komada).
Test s pravim HyperFramesom traži `python grafika.py instaliraj`; bez toga se preskoči (osim SHOFE_GRAFIKA_TEST=1)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import grafika  # noqa: E402
import render  # noqa: E402
import titlovi_lice as TL  # noqa: E402

W, H = 1080, 1920
POS = re.compile(r"Dialogue: 1,([\d:.]+),([\d:.]+),Cap,,0,0,0,,\{\\an5\\pos\(\d+,(-?\d+)\)\}")


def run(script, *args):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r.stdout


def sek(t):
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


# ---------------------------------------------------------------- mjesto titla uz karticu
def test_titl_zaobilazi_karticu():
    bw, bh = 600, 90
    cy0 = H - 0.24 * H - bh / 2                       # titl dolje (stil)
    pad = TL.RAZMAK * H
    # kartica daleko od titla → ostaje gdje kaže stil
    assert TL.mjesto([], cy0, bw, bh, W, H, karte=[(100, 400, 980, 900)]) is None
    # kartica preko titla, ispod nje ima mjesta → odmah ispod kartice, unutar sigurne zone
    k = (100, 900, 980, 1380)
    y = TL.mjesto([], cy0, bw, bh, W, H, karte=[k])
    assert y - bh / 2 >= k[3] + pad - 1 and y + bh / 2 <= (1 - TL.SIGURNO_DOLJE) * H + 1
    # kartica do dna sigurne zone → iznad kartice
    k = (100, 1000, 980, 1500)
    y = TL.mjesto([], cy0, bw, bh, W, H, karte=[k])
    assert y + bh / 2 <= k[1] - pad + 1
    # kartica sa strane (vodoravno se ne preklapa s titlom) → ne miče se
    assert TL.mjesto([], cy0, 300, bh, W, H, karte=[(0, 1200, 380, 1500)]) is None
    # mirno: prošli komad je bio pomaknut, ali bi sad stajao na kartici → ne ostaje
    k = (100, 1250, 980, 1500)
    y = TL.mjesto([], cy0, bw, bh, W, H, prije=1300, karte=[k])
    assert y is not None and not (y - bh / 2 < k[3] + pad and y + bh / 2 > k[1] - pad)
    # lice i kartica: titl ne ide ni na usta ni na karticu
    z = TL.Zastita({0.0: [{"x": 0.4, "y": 0.25, "w": 0.2, "h": 0.15, "oci": 0.3, "usta": 0.37}]},
                   [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    k = (100, 900, 980, 1380)
    y = TL.mjesto(z, cy0, bw, bh, W, H, karte=[k])
    assert not (y - bh / 2 < k[3] + pad and y + bh / 2 > k[1] - pad)


def test_raspored_samo_dok_je_grafika():
    st = render.resolve_style({"stil": "cisto"})
    m = render.mjere_titla(st, W, H)
    komadi = [(0.0, 1.0, "prije kartice"), (1.0, 2.0, "za vrijeme kartice."), (3.5, 4.5, "nakon kartice")]
    ys = TL.raspored(komadi, None, st, W, H, m["fs"], m["outline"], m["ml"], m["align"], m["mv"],
                     prepreke=[(1.2, 3.0, (100, 1100, 980, 1480))])
    assert ys[0] is None and ys[2] is None and ys[1] is not None
    assert ys[1] < 1100                                # dolje nema mjesta → iznad kartice


# ---------------------------------------------------------------- pojas za titl u predlošku
def _gx(tip="grafika", pozadina=False, s=1.0, e=3.0):
    return ([{"id": "E1", "tip": tip, "s": s, "n": 60, "p": {"predlozak": "brojac", "pozadina": pozadina}}],
            [{"id": "E1", "tip": tip, "s": s, "e": e, "p": {}}])


def test_mjesto_za_titl():
    ws = [{"t": w, "s": 0.4 * i, "e": 0.4 * i + 0.35, "hl": False}
          for i, w in enumerate("Bok ja sam Marko iz Kutine danas čistimo klimu i pokazujem kako".split())]
    for stil, kljuc in (("cisto", "dno"), ("neon", "dno")):
        st = render.resolve_style({"stil": stil})
        gx, fx = _gx()
        render.mjesto_za_titl(ws, st, W, H, 6.0, gx, fx)
        t = gx[0]["titl"]
        assert t[kljuc] == pytest.approx(1 - TL.SIGURNO_DOLJE) and 0.03 <= t["h"] <= 0.2
    # veći titl (Neon) traži više mjesta od malog (Čisto)
    hs = []
    for stil in ("cisto", "neon"):
        gx, fx = _gx()
        render.mjesto_za_titl(ws, render.resolve_style({"stil": stil}), W, H, 6.0, gx, fx)
        hs.append(gx[0]["titl"]["h"])
    assert hs[1] > hs[0]
    st = render.resolve_style({"stil": "cisto"})
    # titl gore → pojas gore
    gx, fx = _gx()
    render.mjesto_za_titl(ws, dict(st, pozicija="gore"), W, H, 6.0, gx, fx)
    assert gx[0]["titl"]["vrh"] == pytest.approx(TL.SIGURNO_GORE)
    # bez pojasa: titl u sredini (Udarno), vodoravni video, grafika s pozadinom, grafika bez titlova u to vrijeme
    for args in ((render.resolve_style({"stil": "udarno"}), W, H, _gx()),
                 (st, H, W, _gx()), (st, W, H, _gx(pozadina=True)), (st, W, H, _gx(s=20.0, e=22.0))):
        s_, w_, h_, (gx, fx) = args
        render.mjesto_za_titl(ws, s_, w_, h_, 30.0, gx, fx)
        assert "titl" not in gx[0]
    # pojas ide u HTML (window.SHOFE.titl) i u ključ predmemorije
    page = grafika.omotaj("<div></div>", W, H, 30, 60, False, {}, {"titl": {"dno": 0.8, "h": 0.05}})
    assert '"titl": {"dno": 0.8, "h": 0.05}' in page
    osnova = (SCRIPTS.parent / "predlosci" / "_osnova.html").read_text(encoding="utf-8")
    assert "S.titl" in osnova and "titl.dno" in osnova and "titl.vrh" in osnova


# ---------------------------------------------------------------- okvir prozirnog komada
def test_okvir_komada_bez_ulaza(tmp_path):
    """Kartica ulazi odozdo (prvih 0,4 s niže) pa stoji: okvir je mjesto gdje stoji, ne gdje je ulazila."""
    f = tmp_path / "k.mov"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black@0.0:s=270x480:r=30,format=rgba",
                    "-vf", "drawbox=x=40:y='if(lt(t,0.4),300,200)':w=190:h=100:color=white@1:t=fill:replace=1,"
                    "drawbox=x=0:y=0:w=270:h=20:color=black@0.3:t=fill:replace=1",
                    "-frames:v", "75", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", str(f)],
                   check=True)
    x0, y0, x1, y1 = grafika.okvir_komada(f, 270, 480, 30)
    assert abs(x0 - 40) <= 4 and abs(x1 - 230) <= 4 and abs(y0 - 200) <= 4 and abs(y1 - 300) <= 4
    prazan = tmp_path / "p.mov"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black@0.0:s=270x480:r=30,format=rgba",
                    "-frames:v", "10", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                    str(prazan)], check=True)
    assert grafika.okvir_komada(prazan, 270, 480, 30) is None


# ---------------------------------------------------------------- pravi HyperFrames
def test_render_titlovi_ispod_kartice(tmp_path):
    import os
    ok, msg = grafika.stanje()
    if not ok:
        if os.environ.get("SHOFE_GRAFIKA_TEST"):
            pytest.fail(f"SHOFE_GRAFIKA_TEST=1, a HyperFrames nije spreman: {msg}")
        pytest.skip(f"HyperFrames nije spreman: {msg}")
    pytest.importorskip("cv2")
    import make_efekti_klip as MK
    proj = MK.make_projekt(tmp_path, SCRIPTS)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    edit.update(titlovi=True, stil="cisto")
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    run("efekti.py", proj, "dodaj", "brojac", "1-3.5", "--varijable",
        '{"broj": "348", "jedinica": "eura", "opis": "uštede godišnje"}')
    run("efekti.py", proj, "dodaj", "popis", "4-7.5", "--varijable",
        '{"naslov": "Prije ljeta provjeri", "stavke": ["Filtere", "Vanjsku jedinicu", "Odvod kondenzata"]}')
    out = run("render.py", proj, "--izlaz", "a.mp4")
    assert "Titlovi zaobilaze HTML grafiku: 2 grafika" in out and "renderirao 2, 0 iz predmemorije" in out
    okv = [tuple(v) for v in json.loads((proj / "_tmp" / "grafika" / "okviri.json").read_text()).values() if v]
    assert len(okv) == 2
    ass = (proj / "captions.ass").read_text(encoding="utf-8")
    H_ = int(re.search(r"PlayResY: (\d+)", ass).group(1))
    fs = render.mjere_titla(render.resolve_style({"stil": "cisto"}), 1080, H_)["fs"]
    za_vrijeme = 0
    for a, b, y in POS.findall(ass):
        a, b, y = sek(a), sek(b), int(y)
        if b <= 1.0 or a >= 7.5:
            continue
        za_vrijeme += 1
        for k in okv:   # komad titla (visina ~ 1,6 × fs) nikad ne dira karticu
            assert y + 0.8 * fs <= k[1] or y - 0.8 * fs >= k[3], (a, y, k)
    assert za_vrijeme >= 2
    # kartice ostavljaju mjesto za titl ispod sebe: dno kartice iznad 75 % visine, a titl ispod kartice
    assert all(k[3] <= 0.75 * H_ for k in okv), okv
    # drugi render: komadi i okviri iz predmemorije
    out2 = run("render.py", proj, "--izlaz", "b.mp4")
    assert "renderirao 0, 2 iz predmemorije" in out2
    # isključeno: titlovi stoje gdje kaže stil
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    edit["titlovi_grafika"] = False
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    out3 = run("render.py", proj, "--izlaz", "c.mp4", "--brzo")
    assert "zaobilaze" not in out3
