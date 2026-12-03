"""Titlovi zaobilaze lice (M5.8a): titl nikad ne stoji preko usta ni očiju.

Kako radi:
1. Karta lica: YuNet (kadar.py) na sličicama izvorne snimke svakih 0,5 s, samo u dijelovima koji ostaju u
   videu (1 s kad je gotovi video dulji od 10 min). Lice: okvir (x, y, w, h), visina usta i očiju (0–1).
   Spremljeno u `_tmp/lica_titlova.json` (po datoteci, veličini i vremenu izmjene), drugi render ne traži ponovno.
2. Lice u gotovom videu: vrijeme gotovog videa → vrijeme snimke po rezovima; zum stila na rezu (×f, rez
   centriran vodoravno, 38 % okomito) pomakne i poveća lice isto kao u videu; efekt kamere (guranje, trzaj …)
   drži lice na mjestu ali ga povećava → zona lica ×1,35.
3. Za svaki komad titla (riječi koje stoje zajedno) Shofe procijeni okvir teksta (Pillow, isti font i veličina)
   i, ako dira zonu lica (od kose do brade), pomakne cijeli komad na najbliže slobodno mjesto: prvo ispod
   brade, pa iznad glave, unutar sigurne zone mreže (reel: gornjih 10 % i donjih 20 % kadra ostaje slobodno; dok
   je hook na ekranu, titl ne ide pod hook). Kad nigdje nema mjesta (lice preko cijelog kadra), ide tamo gdje
   najmanje prekriva usta.
4. Mirno: komad koji slijedi odmah iza pomaknutog ostaje na istom mjestu ako je ondje i dalje slobodno
   (titl ne skače gore-dolje između riječi).

Isključi: `"titlovi_lice": false` u edit.json. Bez OpenCV-a ili modela titlovi stoje gdje kaže stil.
"""
import json
import math
import subprocess
from pathlib import Path

from common import ass_em, ffmpeg, font_datoteka

KORAK = 0.5             # s između sličica karte lica
KORAK_DUGO = 1.0        # za gotov video dulji od DUGO
DUGO = 600.0
MIN_VISINA = 0.05       # lica manja od 5 % visine kadra (ljudi u pozadini) ne smetaju
SIGURNO_GORE = 0.10     # reel: gornjih 10 % kadra (ime profila, kamera) ostaje slobodno
SIGURNO_DOLJE = 0.20    # reel: donjih 20 % (opis, gumbi mreže)
RAZMAK = 0.015          # razmak titla od brade / tjemena (udio visine)
POVECANJE_EFEKTA = 1.35
VERZIJA_KARTE = 1


# ---------------------------------------------------------------- karta lica (vrijeme snimke)
def _kljuc(video, pomak, aw):
    st = Path(video).stat()
    return f"{Path(video).name}|{st.st_size}|{int(st.st_mtime)}|{pomak:.3f}|{aw}|{VERZIJA_KARTE}"


def _spoji(rasponi, praznina=2.0):
    out = []
    for a, b in sorted(rasponi):
        if out and a - out[-1][1] <= praznina:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _lica_na_slici(det, fr, aw, ah):
    _, res = det.detect(fr)
    lica = []
    for d in (res if res is not None else []):
        x, y, w, h = map(float, d[:4])
        if h / ah < MIN_VISINA:
            continue
        oci = (float(d[5]) + float(d[7])) / 2 / ah
        usta = (float(d[11]) + float(d[13])) / 2 / ah
        lica.append({"x": round(x / aw, 4), "y": round(y / ah, 4), "w": round(w / aw, 4), "h": round(h / ah, 4),
                     "oci": round(oci, 4), "usta": round(usta, 4)})
    return lica


def karta(proj, video, rasponi, pomak=0.0, korak=KORAK, info=None):
    """Lica u trenucima k·korak (vrijeme source.mp4) unutar `rasponi` [(a, b)] → {k: [lice]}.
    video = datoteka slike; njena 0 s je `pomak` s source.mp4 (uspravni izvor podcasta)."""
    import numpy as np

    import kadar
    proj = Path(proj)
    W, H = (info or {}).get("W"), (info or {}).get("H")
    if not W:
        pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
        W, H = pj["width"], pj["height"]
    aw = 640 if W >= H else 360
    ah = int(round(aw * H / W / 2)) * 2
    cf = proj / "_tmp" / "lica_titlova.json"
    try:
        cache = json.loads(cf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    kl = _kljuc(video, pomak, aw)
    mem = cache.get(kl) or {}
    trazi = []
    for a, b in rasponi:
        k0, k1 = math.ceil((a - 1e-6) / korak), math.floor((b + 1e-6) / korak)
        ks = [k for k in range(k0, k1 + 1) if str(round(k * korak, 3)) not in mem]
        if ks:
            trazi.append(ks)
    det = None
    for ks in trazi:
        # neprekinuti nizovi trenutaka → jedno otvaranje snimke po nizu
        groups, cur = [], [ks[0]]
        for k in ks[1:]:
            if k == cur[-1] + 1:
                cur.append(k)
            else:
                groups.append(cur)
                cur = [k]
        groups.append(cur)
        for g in groups:
            t0 = g[0] * korak - pomak
            n = len(g)
            if det is None:
                det = kadar.detector(aw, ah)
            # bez deblokiranja (dekoder ~10 % brži, M7.3d2): za lica na 640 px nevažno
            cmd = [ffmpeg(), "-v", "error", "-skip_loop_filter", "all", "-ss", f"{max(0.0, t0):.3f}", "-i", str(video), "-an",
                   "-vf", f"fps={1 / korak:g},scale={aw}:{ah}:flags=area",
                   "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
            raw = subprocess.run(cmd, capture_output=True).stdout
            size = aw * ah * 3
            for i, k in enumerate(g):
                if (i + 1) * size > len(raw):
                    mem[str(round(k * korak, 3))] = []
                    continue
                fr = np.frombuffer(raw[i * size:(i + 1) * size], np.uint8).reshape(ah, aw, 3)
                mem[str(round(k * korak, 3))] = _lica_na_slici(det, fr, aw, ah)
    if trazi:
        cache = {kl: mem}          # samo zadnja snimka (karta ne raste u nedogled)
        cf.parent.mkdir(exist_ok=True)
        cf.write_text(json.dumps(cache), encoding="utf-8")
    return {float(t): v for t, v in mem.items()}


# ---------------------------------------------------------------- zaštićene zone u gotovom videu
class Zastita:
    """Zone lica u pikselima gotovog videa (prije `brzina`) za titlove: zone(s, e) → [(x0, y0, x1, y1, usta_y)]."""

    def __init__(self, lica_t, cuts, W, H, zr=(), factor=None, kamera=(), korak=KORAK):
        self.lica, self.cuts, self.W, self.H = lica_t, cuts, W, H
        self.zr, self.f, self.kamera, self.korak = list(zr or []), factor, list(kamera or []), korak

    def _src(self, t):
        for c in self.cuts:
            d = c["b"] - c["a"]
            if c["o"] - 1e-6 <= t < c["o"] + d + 1e-6:
                return c["a"] + (t - c["o"])
        return None

    def zone(self, s, e):
        out = []
        n = max(1, int(math.ceil((e - s) / (self.korak / 2))))
        seen = set()
        for i in range(n + 1):
            t = s + (e - s) * i / n
            src = self._src(min(t, e - 1e-3))
            if src is None:
                continue
            k = round(round(src / self.korak) * self.korak, 3)
            if k in seen:
                continue
            seen.add(k)
            for lf in self.lica.get(k, []):
                out.append(self._u_videu(lf, t))
        return out

    def _u_videu(self, lf, t):
        W, H = self.W, self.H
        x0, x1 = lf["x"], lf["x"] + lf["w"]
        y0 = min(lf["y"], lf["oci"] - 0.35 * lf["h"]) - 0.2 * lf["h"]   # obrve + čelo/kosa
        y1 = lf["y"] + lf["h"] * 1.02                           # brada
        u = lf["usta"]
        if self.f and any(a <= t < b for a, b in self.zr):      # zum stila na rezu
            f = self.f
            x0, x1 = x0 * f - (f - 1) / 2, x1 * f - (f - 1) / 2
            y0, y1, u = (v * f - (f - 1) * 0.38 for v in (y0, y1, u))
        if any(a <= t < b for a, b in self.kamera):              # efekt kamere: lice veće oko svog središta
            cx, cy, k = (x0 + x1) / 2, (y0 + y1) / 2, POVECANJE_EFEKTA
            x0, x1 = cx - (cx - x0) * k, cx + (x1 - cx) * k
            y0, y1 = cy - (cy - y0) * k, cy + (y1 - cy) * k
        return (x0 * W, y0 * H, x1 * W, y1 * H, u * H)


# ---------------------------------------------------------------- okvir teksta
_FONTOVI = {}


def _font(ime, px):
    from PIL import ImageFont
    key = (ime, px)
    if key not in _FONTOVI:
        f = font_datoteka(ime, zadano=None)
        try:
            _FONTOVI[key] = ImageFont.truetype(str(f), px) if f else None
        except OSError:
            _FONTOVI[key] = None
    return _FONTOVI[key]


def sirina_teksta(tekst, font, fs, razmak=0):
    """Širina u pikselima kako je nacrta libass: veličina u ASS-u je visina ćelije fonta, ne em."""
    f_path = font_datoteka(font, zadano=None)
    em = fs * (ass_em(f_path) if f_path else 0.64)
    try:
        f = _font(font, max(8, int(round(em))))
    except ImportError:
        f = None
    if f is None:
        return len(tekst) * fs * 0.42
    return f.getlength(tekst) + razmak * len(tekst)


def okvir(tekst, st, W, H, fs, outline, ml, skala=1.0):
    """Procijenjena (širina, visina) titla u pikselima: font, veličina, prelamanje u 2 retka."""
    w = sirina_teksta(tekst, st["font"], fs, st.get("razmak", 0)) * skala
    avail = W - 2 * ml
    rijeci = len(tekst.split())
    redaka = 1 if (w <= avail or rijeci < 2) else min(3, rijeci, math.ceil(w / avail))
    w = min(w, avail)
    h = redaka * fs * 1.12 * skala
    return w + 2 * outline, h + 2 * outline


# ---------------------------------------------------------------- odabir mjesta
def _preklop(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def granice(W, H, hook_dno=None):
    """Gdje titl smije stajati (gornji i donji rub, pikseli)."""
    if H > W:
        gore, dolje = SIGURNO_GORE * H, (1 - SIGURNO_DOLJE) * H
    else:
        gore, dolje = 0.04 * H, 0.96 * H
    if hook_dno:
        gore = max(gore, hook_dno)
    return gore, dolje


def mjesto(zone, cy0, bw, bh, W, H, hook_dno=None, prije=None, karte=()):
    """Središte titla (y) koje ne dira lica ni grafiku, ili None = ostaje gdje ga stavlja stil.
    zone = [(x0, y0, x1, y1, usta)], cy0 = središte titla po stilu, bw/bh = okvir, prije = y prošlog komada,
    karte = [(x0, y0, x1, y1)] HTML grafika na ekranu (kartica, brojač …): titl je ne smije dirati, kao ni usta."""
    bx0, bx1 = (W - bw) / 2, (W + bw) / 2
    zone = [z for z in zone if _preklop(bx0, bx1, z[0], z[2]) > 0]
    karte = [k for k in karte or () if _preklop(bx0, bx1, k[0], k[2]) > 0]
    gore, dolje = granice(W, H, hook_dno)
    pad = RAZMAK * H

    def lice_pr(cy):
        return sum(_preklop(cy - bh / 2, cy + bh / 2, z[1] - pad, z[3] + pad) for z in zone)

    def usta_pr(cy):
        r = [(z[4] - 0.12 * (z[3] - z[1]), z[4] + 0.12 * (z[3] - z[1])) for z in zone]
        return sum(_preklop(cy - bh / 2, cy + bh / 2, a, b) for a, b in r)

    def karta_pr(cy):
        return sum(_preklop(cy - bh / 2, cy + bh / 2, k[1] - pad, k[3] + pad) for k in karte)

    if (prije is not None and usta_pr(prije) == 0 and lice_pr(prije) <= 0.1 * bh and karta_pr(prije) == 0
            and gore + bh / 2 <= prije <= dolje - bh / 2):
        return prije if abs(prije - cy0) > 0.5 else None        # mirno: ostaje gdje je bio
    if (not zone or lice_pr(cy0) == 0) and karta_pr(cy0) == 0:
        return None
    lo, hi = gore + bh / 2, dolje - bh / 2
    if hi < lo:
        lo = hi = (gore + dolje) / 2
    best, best_c = None, None
    korak = max(2.0, H / 400)
    cy = lo
    while cy <= hi + 1e-6:
        c = (1000 * (usta_pr(cy) + karta_pr(cy)) + 30 * lice_pr(cy)) / max(bh, 1) + abs(cy - cy0) / H
        if zone and cy < min(z[1] for z in zone):   # iznad glave: tek kad ispod nema mjesta
            c += 0.25
        if best_c is None or c < best_c - 1e-9:
            best, best_c = cy, c
        cy += korak
    return round(best)


def raspored(komadi, zastita, st, W, H, fs, outline, ml, align, mv, hook_do=0.0, hook_dno=None, skala=1.15,
             prepreke=()):
    """komadi = [(s, e, tekst)] → [y ili None] (središte titla po komadu; None = gdje kaže stil).
    align/mv = poravnanje i okomiti rub stila (ASS: 2 dolje, 5 sredina, 8 gore).
    zastita = Zastita (lica) ili None; prepreke = [(s, e, (x0, y0, x1, y1))] HTML grafika u vremenu titlova."""
    out, prije, kraj, zadnji = [], None, -1.0, ""
    for s, e, tekst in komadi:
        bw, bh = okvir(tekst, st, W, H, fs, outline, ml, skala)
        cy0 = {5: H / 2, 8: mv + bh / 2}.get(align, H - mv - bh / 2)
        hd = hook_dno if s < hook_do else None
        zone = zastita.zone(s, e) if zastita else []
        nastavak = s - kraj < 0.6 and zadnji[-1:] not in (".", "!", "?")   # nova rečenica: smije se vratiti
        karte = [k for a, b, k in prepreke or () if _preklop(s, e, a, b) > 0]
        y = mjesto(zone, cy0, bw, bh, W, H, hd, prije if nastavak else None, karte)
        out.append(y)
        prije, kraj, zadnji = y, e, tekst
    return out


def karta_rendera(proj, cuts, total, izvor=None):
    """Karta lica za render (source.mp4 ili uspravni izvor, samo dijelovi koji ostaju) → (lica, korak, napomena)."""
    try:
        import cv2  # noqa: F401

        import kadar
        if not kadar.MODEL.exists():
            return None, None, "nema modela lica (models/yunet.onnx)"
    except ImportError:
        return None, None, "nema OpenCV-a (python doctor.py --popravi)"
    proj = Path(proj)
    korak = KORAK_DUGO if total > DUGO else KORAK
    if izvor:
        video, pomak, info = Path(izvor["datoteka"]), float(izvor["pomak"]), {"W": izvor["W"], "H": izvor["H"]}
    else:
        video, pomak, info = proj / "source.mp4", 0.0, None
    rasponi = _spoji([(c["a"], c["b"]) for c in cuts])
    try:
        return karta(proj, video, rasponi, pomak, korak, info), korak, None
    except SystemExit:
        return None, None, "lica nisu tražena (model se ne može učitati)"


def lice_u(lica, korak, cuts, t):
    """Najveće lice u trenutku t gotovog videa → {"x", "y", "h"} (središte, 0–1) ili None (zum stila montaže)."""
    if not lica:
        return None
    src = None
    for c in cuts:
        if c["o"] - 1e-6 <= t < c["o"] + (c["b"] - c["a"]) + 1e-6:
            src = c["a"] + (t - c["o"])
            break
    if src is None:
        return None
    k = round(round(src / korak) * korak, 3)
    for kk in (k, round(k + korak, 3), round(k - korak, 3)):
        fl = [f for f in lica.get(kk, []) if f["h"] >= MIN_VISINA]
        if fl:
            f = max(fl, key=lambda f: f["w"] * f["h"])
            return {"x": round(f["x"] + f["w"] / 2, 4), "y": round(f["y"] + f["h"] / 2, 4), "h": round(f["h"], 4)}
    return None


def iz_rendera(proj, cuts, total, W, H, zr, factor, fx, izvor=None, ispis=True, karta_=None):
    """Zastita za render: karta lica iz source.mp4 (ili uspravnog izvora) u dijelovima koji ostaju.
    karta_ = (lica, korak) već izračunata (render: i stil montaže treba lica)."""
    import efekti
    if karta_ and karta_[0] is not None:
        lica, korak = karta_
    else:
        lica, korak, nap = karta_rendera(proj, cuts, total, izvor)
        if lica is None:
            return None, nap
    return Zastita(lica, cuts, W, H, zr, factor, efekti.kamera_spans(fx) if fx else (), korak), None
