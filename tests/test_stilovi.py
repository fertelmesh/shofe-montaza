"""Stilovi titlova (M5.8b1): 12 stilova, novi načini titlova (kutija, sjaj, pisaći stroj, skok, šuplja slova,
nagib, kurziv), fontovi s č ć š ž đ koje libass stvarno nađe, mjerenje širine kao libass, galerija stilova."""
import json
import re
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

import render  # noqa: E402
import stilovi  # noqa: E402
import titlovi_lice  # noqa: E402
from common import FONTS_DIR, ass_em, ffmpeg, font_datoteka, list_styles, load_style  # noqa: E402

W, H = 1080, 1920
NOVI = ["kutija", "neon", "pisaci", "elegantno", "obris", "rukopis", "skok"]
HR = "čćšžđČĆŠŽĐ"


def rijeci():
    txt = "Danas ćemo vidjeti kako se čisti klima uređaj, a to je važno."
    ws, t = [], 0.3
    for w in txt.split():
        d = 0.12 + 0.05 * len(w)
        ws.append({"t": w, "s": round(t, 2), "e": round(t + d, 2), "hl": w.strip(",.") in ("klima", "važno")})
        t += d + 0.08
    return ws, t + 0.5


def stil(ime):
    st = load_style(ime)
    st.setdefault("boja_naglaska", st["boja_isticanja"])
    st.setdefault("boja_trake", st["boja_isticanja"])
    return st


def ass(tmp_path, ime, **edit):
    ws, total = rijeci()
    p = tmp_path / f"{ime}.ass"
    render.write_ass(p, ws, stil(ime), dict({"hook": ""}, **edit), W, H, total)
    return p, [x for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("Dialogue")]


def frame(ass_path, t, cwd, color="0x3a4f63"):
    fd = Path(cwd) / "fonts"
    fd.mkdir(exist_ok=True)
    for f in FONTS_DIR.glob("*.ttf"):
        (fd / f.name).write_bytes(f.read_bytes())
    b = subprocess.run([ffmpeg(), "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={W}x{H}:d=6:r=10",
                        "-vf", f"subtitles=filename={Path(ass_path).name}:fontsdir=fonts", "-ss", f"{t:.2f}",
                        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, cwd=cwd).stdout
    return np.frombuffer(b[:W * H * 3], np.uint8).reshape(H, W, 3).astype(int)


# ---------------------------------------------------------------- stilovi i fontovi
def test_dvanaest_stilova():
    imena = list_styles()
    assert len(imena) >= 12
    for n in NOVI:
        assert n in imena
    assert stilovi.svi()[:12] == stilovi.REDOSLIJED
    for ime in imena:
        st = load_style(ime)
        for k in ("naziv", "opis", "font", "velicina", "nacin", "max_rijeci", "boja_teksta", "boja_isticanja",
                  "pozicija", "zoom", "boja_slike", "rezanje"):
            assert k in st, f"{ime}: nema {k}"
        assert st["nacin"] in ("karaoke", "linija", "rijec", "kutija", "pisaci", "skok"), ime
        for f in (st["font"], st.get("hook_font", st["font"])):
            assert font_datoteka(f, zadano=None) is not None, f"{ime}: nema datoteke za font {f}"


def test_fontovi_imaju_hrvatska_slova():
    tt = pytest.importorskip("fontTools.ttLib")
    for f in FONTS_DIR.glob("*.ttf"):
        cmap = tt.TTFont(str(f)).getBestCmap()
        nema = [c for c in HR + "„“–…" if ord(c) not in cmap]
        assert not nema, f"{f.name}: nema {nema}"
        # licenca uz svaki font (OFL)
        obitelj = f.stem.split("-")[0]
        assert (FONTS_DIR / f"OFL-{obitelj}.txt").exists(), f"nema licence za {f.name}"


def test_libass_nade_fontove(tmp_path):
    """Isti tekst s imenom fonta iz stila i s nepostojećim imenom (libass uzme zamjenski font) mora izgledati
    drukčije — inače libass font nije našao (krivo ime u stilu)."""
    imena = sorted({load_style(s)["font"] for s in list_styles()} | {load_style(s).get("hook_font", "") for s in
                                                                     list_styles()} - {""})
    for ime in imena + ["DM Serif Display"]:
        lines = []
        for k, font in enumerate((ime, "Nepostojeci Font XYZ")):
            lines.append(f"Style: S{k},{font},90,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,"
                         f"0,5,0,0,0,1")
        txt = "\n".join(["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "",
                         "[V4+ Styles]", "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                         "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
                         "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                         *lines, "", "[Events]",
                         "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                         "Dialogue: 0,0:00:00.00,0:00:05.00,S0,,0,0,0,,{\\pos(540,600)}Ćuk Đuro ŠĆŽ",
                         "Dialogue: 0,0:00:00.00,0:00:05.00,S1,,0,0,0,,{\\pos(540,1300)}Ćuk Đuro ŠĆŽ", ""])
        p = tmp_path / "f.ass"
        p.write_text(txt, encoding="utf-8")
        im = frame(p, 0.5, tmp_path, color="black")
        a = im[500:700].max(axis=2) > 128
        b = im[1200:1400].max(axis=2) > 128
        assert a.sum() > 500, ime
        assert abs(int(a.sum()) - int(b.sum())) > 0.05 * a.sum() or (a != b).sum() > 0.1 * a.sum(), \
            f"libass nije našao font {ime}"


def test_ass_em_i_sirina_kao_libass(tmp_path):
    assert 0.62 < ass_em(FONTS_DIR / "Montserrat-Black.ttf") < 0.66
    assert 0.55 < ass_em(FONTS_DIR / "Anton-Regular.ttf") < 0.6
    for ime in ("Montserrat Black", "Bebas Neue", "Courier Prime Bold", "DM Serif Display", "Caveat Brush"):
        tekst = "OVO JE ČAŠA ŠĐŽ"
        p = tmp_path / "w.ass"
        p.write_text("\n".join([
            "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "ScaledBorderAndShadow: yes",
            "", "[V4+ Styles]", "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: S,{ime},90,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
            "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            f"Dialogue: 0,0:00:00.00,0:00:05.00,S,,0,0,0,,{{\\pos(540,900)}}{tekst}", ""]), encoding="utf-8")
        im = frame(p, 0.5, tmp_path, color="black")
        xs = np.where((im[800:1000].max(axis=2) > 128).any(axis=0))[0]
        izmjereno = xs.max() - xs.min()
        procjena = titlovi_lice.sirina_teksta(tekst, ime, 90)
        assert abs(procjena - izmjereno) < 0.07 * izmjereno, (ime, procjena, izmjereno)


# ---------------------------------------------------------------- načini titlova (ASS)
def test_kutija(tmp_path):
    """Kutija je nacrtana (\\p1) iza trenutne riječi, a svaka riječ ima svoje mjesto — ne ovisi o tome kako
    libass crta BorderStyle 3 (ffmpeg 9 kod Marka ga ne crta po riječi)."""
    p, ev = ass(tmp_path, "kutija")
    box = [x for x in ev if ",CapBox," in x]
    cap = [x for x in ev if ",Cap," in x]
    assert len(box) > 5 and len(cap) > len(box)
    pos = re.compile(r"\\pos\((\d+),(\d+)\)")
    vise = 0
    for b in box:
        assert b.startswith("Dialogue: 0,") and "\\p1" in b
        t = b.split(",")[1:3]
        rijeci = [c for c in cap if c.split(",")[1:3] == t]
        assert rijeci and all(c.startswith("Dialogue: 1,") for c in rijeci)
        vise += len(rijeci) >= 2
        u_kutiji = [c for c in rijeci if pos.search(c).group(1) == pos.search(b).group(1)]
        assert len(u_kutiji) == 1 and "\\bord0" in u_kutiji[0]       # točno jedna riječ, bez obruba
        assert len({pos.search(c).group(2) for c in rijeci}) == 1       # cijeli komad u istom retku
    assert vise > 3
    im = frame(p, 0.4, tmp_path)
    # ljubičasto (#7B5CFF) bez točne vrijednosti: ffmpeg 9 miješa titlove u drugoj matrici boja (TV.709)
    R, G, B = im[..., 0], im[..., 1], im[..., 2]
    ljub = (B > 170) & (B - R > 60) & (B - G > 80)
    assert ljub.sum() > 3000, f"kutija: {ljub.sum()} px; boje oko 1417: {im[1400:1430, 300:400].reshape(-1, 3)[::97][:6]}"
    ys, xs = np.where(ljub)
    bijelo = (im.min(axis=2) > 235)
    # bijela slova prve riječi „Danas“ unutar kutije (kutija stoji iza riječi)
    unutra = bijelo[ys.min():ys.max() + 1, xs.min():xs.max() + 1].sum()
    assert unutra > 800


def test_neon_sjaj(tmp_path):
    p, ev = ass(tmp_path, "neon")
    glow = [x for x in ev if x.startswith("Dialogue: 0,") and ",Cap," in x]
    cap = [x for x in ev if x.startswith("Dialogue: 1,") and ",Cap," in x]
    assert len(glow) == len(cap) > 5
    for g in glow:
        assert "\\1a&HFF&" in g and "\\blur" in g
        assert "\\1a&H00&" not in g
    im = frame(p, 0.4, tmp_path, color="black")
    cyan = (im[..., 2] > 150) & (im[..., 1] > 120) & (im[..., 0] < 120)
    assert cyan.sum() > 3000                            # plavi sjaj oko slova


def test_pisaci_stroj(tmp_path):
    p, ev = ass(tmp_path, "pisaci")
    assert ",&HFF000000," in p.read_text(encoding="utf-8").split("Style: Cap,")[1].split("\n")[0]
    ws, _ = rijeci()
    prvi = ev[0]
    kos = [int(x) for x in re.findall(r"\\ko(\d+)", prvi)]
    slova = re.sub(r"\{[^}]*\}", "", prvi.split(",,", 1)[1].split(",", 4)[-1])
    assert len(kos) >= len(slova)
    # zadnje slovo prve riječi natipkano do kraja izgovora riječi
    n0 = len(ws[0]["t"])
    assert sum(kos[:n0 - 1]) / 100 <= ws[0]["e"] - ws[0]["s"] + 0.02
    # druga riječ počinje kad se izgovara
    t2 = sum(kos[:n0 + 1]) / 100          # n0 slova + razmak
    assert abs(t2 - (ws[1]["s"] - ws[0]["s"])) < 0.03
    a = frame(p, ws[0]["s"] + 0.05, tmp_path, color="black")
    b = frame(p, ws[2]["e"], tmp_path, color="black")
    assert (b.max(axis=2) > 200).sum() > 2 * (a.max(axis=2) > 200).sum() > 0   # traka raste s tekstom


def test_skok_i_obris_i_rukopis_i_elegantno(tmp_path):
    _, ev = ass(tmp_path, "skok")
    assert any("\\alpha&HFF&" in x for x in ev) and any("\\fscy35" in x for x in ev)
    p, ev = ass(tmp_path, "obris")
    cap = p.read_text(encoding="utf-8").split("Style: Cap,")[1].split(",")
    assert cap[2].startswith("&HFF")                     # šuplja slova
    assert all("\\1a&H00&" in x for x in ev)             # izgovorena riječ puna
    _, ev = ass(tmp_path, "rukopis")
    kutovi = {re.search(r"\\frz(-?[\d.]+)", x).group(1) for x in ev}
    assert len(kutovi) >= 3
    _, ev = ass(tmp_path, "elegantno", naglasi=["klima"])
    assert all("\\fad(" in x for x in ev)
    assert any("\\i1" in x for x in ev)


def test_spoj_seli_i_kutiju(tmp_path):
    ws, total = rijeci()
    p = tmp_path / "s.ass"
    render.write_ass(p, ws, stil("kutija"), {"hook": ""}, W, H, total, spoj=[(0.0, total)])
    ev = [x for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("Dialogue")]
    cap = [x for x in ev if ",Cap" in x]
    assert cap and all(re.search(rf"\\pos\(\d+,{H // 2}\)", x) for x in cap)
    assert len({re.search(r"\\pos\((\d+),", x).group(1) for x in cap}) >= 3    # riječi ostaju jedna do druge


# ---------------------------------------------------------------- galerija stilova
@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    import make_predlozi as M
    return M.make_projekt(tmp_path_factory.mktemp("stilovi čž"), SCRIPTS)


def test_popis_i_odabir():
    r = subprocess.run([sys.executable, str(SCRIPTS / "stilovi.py"), "popis"], capture_output=True, text=True,
                       encoding="utf-8")
    assert r.returncode == 0
    assert len(r.stdout.strip().splitlines()) >= 12 and "Pisaći stroj" in r.stdout
    assert stilovi.odaberi("neon, kutija,neon") == ["neon", "kutija"]
    with pytest.raises(stilovi.Greska):
        stilovi.odaberi("nepostojeci")
    assert stilovi.kratki_opis({"opis": "Prva rečenica; nešto. Druga."}) == "Prva rečenica"


def test_galerija_stilova(projekt):
    edit_prije = (projekt / "edit.json").read_text(encoding="utf-8")
    a = SimpleNamespace(samo="neon,kutija,pisaci", od=None, brzo=True, proba=False)
    res = stilovi.cmd_galerija(projekt, a)
    assert (projekt / "edit.json").read_text(encoding="utf-8") == edit_prije
    assert [p["ime"] for p in res["popis"]] == ["neon", "kutija", "pisaci"]
    for f in ("stilovi.mp4", "stilovi.png", "stilovi.txt"):
        assert (projekt / f).exists()
    txt = (projekt / "stilovi.txt").read_text(encoding="utf-8")
    assert '"stil": "kutija"' in txt and "Pisaći stroj" in txt
    from common import probe
    d = float(probe(projekt / "stilovi.mp4")["format"]["duration"])
    L = res["info"]["trajanje"]
    dur = [json.loads(f.read_text(encoding="utf-8"))["trajanje"]
           for f in sorted((projekt / "_stilovi" / "komadi").glob("0*.json"))]
    assert len(dur) == 3 and all(0.5 * L < x <= L + 0.05 for x in dur)
    assert abs(d - sum(dur)) < 0.3
    assert [p["s"] for p in res["popis"]] == pytest.approx([0, dur[0], dur[0] + dur[1]])
    # titlovi su u videu (galerija prisili titlove i kad ih edit.json isključi)
    ass_ = (projekt / "_stilovi" / "captions.ass").read_text(encoding="utf-8")
    assert ",Cap," in ass_ and "3/3" in ass_
    assert not any(p["predmemorija"] for p in res["popis"])
    # drugi put iz predmemorije
    res2 = stilovi.cmd_galerija(projekt, a)
    assert all(p["predmemorija"] for p in res2["popis"])
    meta = json.loads((projekt / "_stilovi" / "komadi" / "01_neon.json").read_text(encoding="utf-8"))
    assert meta["trajanje"] > 1.0
