"""M5.8a: titlovi zaobilaze lice — komad titla koji bi stajao preko usta ide ispod brade (ili iznad glave)."""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import render  # noqa: E402
import titlovi_lice as TL  # noqa: E402

W, H = 1080, 1920
POS = re.compile(r"\\an5\\pos\((\d+),(-?\d+)\)")


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ok:
        assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


def lice(cy, h=0.2, cx=0.5):
    """Lice (udio kadra) kao iz karte: okvir, oči i usta."""
    return {"x": cx - h * 0.4, "y": cy - h / 2, "w": h * 0.8, "h": h, "oci": cy - 0.1 * h, "usta": cy + 0.3 * h}


# ---------------------------------------------------------------- odabir mjesta
def test_mjesto_ispod_brade_iznad_glave_i_mirno():
    bw, bh = 500, 200
    # bez lica i lice daleko od titla → ostaje gdje kaže stil
    assert TL.mjesto([], H / 2, bw, bh, W, H) is None
    z = TL.Zastita({0.0: [lice(0.3)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    assert TL.mjesto(z, H / 2 + 200, bw, bh, W, H) is None
    # lice u sredini, riječ u sredini (Udarno) → ispod brade, unutar sigurne zone
    z = TL.Zastita({0.0: [lice(0.45)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    y = TL.mjesto(z, H / 2, bw, bh, W, H)
    brada = max(r[3] for r in z)
    assert y - bh / 2 >= brada and y + bh / 2 <= (1 - TL.SIGURNO_DOLJE) * H
    assert y - bh / 2 - brada < 0.05 * H                     # odmah ispod, ne na dnu kadra
    # lice nisko: ispod nema mjesta → iznad glave (i ne u gornjih 10 %)
    z = TL.Zastita({0.0: [lice(0.66)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    y = TL.mjesto(z, H - 0.24 * H - bh / 2, bw, bh, W, H)
    assert y + bh / 2 <= min(r[1] for r in z) and y - bh / 2 >= TL.SIGURNO_GORE * H
    # hook na ekranu: titl ne ide pod hook
    y2 = TL.mjesto(z, H - 0.24 * H - bh / 2, bw, bh, W, H, hook_dno=0.4 * H)
    assert y2 - bh / 2 >= 0.4 * H - 1
    # lice sa strane (vodoravno se ne preklapa s titlom) → ne miče se
    z = TL.Zastita({0.0: [lice(0.5, cx=0.08)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    assert TL.mjesto(z, H / 2, 400, bh, W, H) is None
    # mirno: prošli komad je bio pomaknut i mjesto je i dalje slobodno → isto mjesto
    z = TL.Zastita({0.0: [lice(0.45)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    y = TL.mjesto(z, H / 2, bw, bh, W, H)
    assert TL.mjesto(z, H / 2, bw, bh, W, H, prije=y + 25) == y + 25
    # lice preko cijelog kadra: ne prekriva usta ako ikako može
    z = TL.Zastita({0.0: [lice(0.5, h=0.75)]}, [{"a": 0, "b": 10, "o": 0}], W, H).zone(0, 0.4)
    y = TL.mjesto(z, H / 2, bw, bh, W, H)
    usta = z[0][4]
    assert abs(y - usta) > bh / 2


def test_okvir_teksta():
    st = render.resolve_style({"stil": "udarno"})
    w1, h1 = TL.okvir("BOK", st, W, H, 170, 9, 86)
    w2, h2 = TL.okvir("ČISTIMO", st, W, H, 170, 9, 86)
    assert 150 < w1 < w2 < W and h1 == h2 and 170 < h1 < 260
    # jedna duga riječ ne lomi se u dva retka; više riječi da
    _, h3 = TL.okvir("JEDNOSTAVNOJEDNOSTAVNO", st, W, H, 170, 9, 86)
    _, h4 = TL.okvir("DANAS ČISTIMO KLIMU ZAJEDNO", st, W, H, 170, 9, 86)
    assert h3 == h1 and h4 > 1.8 * h1 - 20


def test_zastita_rezovi_zum_i_efekt():
    cuts = [{"a": 10.0, "b": 12.0, "o": 0.0}, {"a": 20.0, "b": 24.0, "o": 2.0}]
    lica = {10.0: [lice(0.4)], 10.5: [lice(0.4)], 20.5: [lice(0.6)], 21.0: [lice(0.6)], 22.5: [lice(0.6)]}
    z = TL.Zastita(lica, cuts, W, H)
    a = z.zone(0.0, 0.6)
    b = z.zone(2.5, 3.0)                     # 2,5 s gotovog videa = 20,5 s snimke
    assert a and b and b[0][4] > a[0][4] + 0.15 * H
    assert z.zone(5.0, 5.2) == []            # na snimci nema lica u tom trenutku
    # zum stila na tom dijelu: lice niže i veće (rez 38 % okomito)
    zz = TL.Zastita(lica, cuts, W, H, zr=[[2.0, 6.0]], factor=1.16)
    c = zz.zone(2.5, 3.0)[0]
    assert c[3] - c[1] == pytest.approx((b[0][3] - b[0][1]) * 1.16, rel=1e-3)
    assert c[4] == pytest.approx(lice(0.6)["usta"] * 1.16 * H - 0.16 * 0.38 * H, rel=1e-3)
    # efekt kamere: lice veće oko svog središta
    ze = TL.Zastita(lica, cuts, W, H, kamera=[(2.0, 4.0)])
    d = ze.zone(2.5, 3.0)[0]
    assert d[3] - d[1] == pytest.approx((b[0][3] - b[0][1]) * TL.POVECANJE_EFEKTA, rel=1e-3)


class Lazna:
    """Zastita s istim licem u sredini kadra cijelo vrijeme."""

    def __init__(self, cy=0.48):
        self.z = TL.Zastita({0.0: [lice(cy)]}, [{"a": 0, "b": 1, "o": 0}], W, H)

    def zone(self, s, e):
        return self.z.zone(0, 0.4)


def _ws(n=12):
    return [{"t": t, "s": i * 0.4, "e": i * 0.4 + 0.34, "hl": i == 3}
            for i, t in enumerate(("Bok ja sam Marko iz Kutine danas čistimo klimu. Evo kako ide").split()[:n])]


def _cap(path):
    return [x for x in Path(path).read_text(encoding="utf-8").splitlines() if x.startswith("Dialogue") and ",Cap," in x]


@pytest.mark.parametrize("stil", ["udarno", "suncani", "cisto"])
def test_write_ass_mice_komade_s_lica(tmp_path, stil):
    st = render.resolve_style({"stil": stil})
    ass = tmp_path / "c.ass"
    edit = {"hook": ""}
    assert render.write_ass(ass, _ws(), st, edit, W, H, 6.0) == (0, 0)
    assert not any(POS.search(x) for x in _cap(ass))
    cy = 0.48 if stil == "udarno" else 0.66          # lice tamo gdje stil stavlja titl
    n, _ = render.write_ass(ass, _ws(), st, edit, W, H, 6.0, lica=Lazna(cy))
    cap = _cap(ass)
    assert n > 0 and cap and all(POS.search(x) for x in cap)
    z = Lazna(cy).zone(0, 1)[0]
    for x in cap:
        y = int(POS.search(x).group(2))
        assert y > z[3] or y < z[1]                      # središte titla nije na licu
        assert x.count("\\pos(") == 1
    # komad s više riječi (karaoke): svi događaji komada na istom mjestu
    ys = {int(POS.search(x).group(2)) for x in cap}
    assert len(ys) <= 2


def test_write_ass_spoj_i_hook(tmp_path):
    st = render.resolve_style({"stil": "podcast"})
    ass = tmp_path / "c.ass"
    render.write_ass(ass, _ws(), st, {"hook": "Hook"}, W, H, 6.0, spoj=[(0.0, 2.0)], lica=Lazna(0.7))
    cap = _cap(ass)
    for x in cap:
        assert x.count("\\pos(") == 1, x               # na spoju: samo mjesto spoja, ne dva \pos
    assert any("\\pos(540,960)" in x for x in cap) and any("\\pos(540,960)" not in x for x in cap)
    ev = Path(ass).read_text(encoding="utf-8")
    assert not re.search(r",Hook,.*\\pos", ev)


# ---------------------------------------------------------------- pravi YuNet i render
@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    pytest.importorskip("cv2")
    pytest.importorskip("PIL")
    import make_efekti_klip as MK
    old = MK.LICE
    MK.LICE = (0.5, 0.5)                      # lice u sredini kadra: riječ stila Udarno bi stajala na ustima
    try:
        proj = MK.make_projekt(tmp_path_factory.mktemp("lice čž"), SCRIPTS)
    finally:
        MK.LICE = old
    e = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    e.update(titlovi=True, stil="udarno", zoom="nema", hook="")
    (proj / "edit.json").write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    return proj


def _sl(path, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=270:480", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(480, 270, 3).astype(np.int16)


def test_pravo_lice_i_render(projekt):
    e = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    res = render.render(projekt, e, izlaz="s.mp4", verzija=False, prevedi=False, ispis=False)
    assert res["titlovi_s_lica"] > 0
    karta = json.loads((projekt / "_tmp" / "lica_titlova.json").read_text(encoding="utf-8"))
    mem = next(iter(karta.values()))
    lica = [v[0] for v in mem.values() if v]
    assert len(lica) >= len(mem) - 1
    brada = max(f["y"] + f["h"] for f in lica)
    usta = np.mean([f["usta"] for f in lica])
    assert 0.5 < usta < 0.62
    bez = render.render(projekt, dict(e, titlovi_lice=False), izlaz="bez.mp4", verzija=False, prevedi=False,
                        ispis=False)
    assert bez["titlovi_s_lica"] == 0
    nula = render.render(projekt, dict(e, titlovi=False), izlaz="nula.mp4", verzija=False, prevedi=False,
                         ispis=False)
    for t in (1.1, 3.3, 5.5):
        ref = _sl(nula["video"], t)
        for vid, na_licu in ((res["video"], False), (bez["video"], True)):
            d = np.abs(_sl(vid, t) - ref).sum(axis=2) > 60
            ys = np.nonzero(d.any(axis=1))[0] / 480
            ys = ys[ys > 0.02]                    # traka napretka gore
            assert len(ys), (vid, t)
            u = (ys > usta - 0.03) & (ys < usta + 0.03)
            assert u.any() == na_licu, (vid, t, ys.min(), ys.max(), usta)
            if not na_licu:
                assert ys.min() > brada - 0.01 and ys.max() < 1 - TL.SIGURNO_DOLJE
    # --kadar koristi istu kartu (predmemorija) i iste titlove
    sl = render.render(projekt, e, kadar="3.3", verzija=False, prevedi=False, ispis=False)["slike"]
    assert Path(sl[0]).exists()
    assert "an5\\pos(540," in (projekt / "captions.ass").read_text(encoding="utf-8")
