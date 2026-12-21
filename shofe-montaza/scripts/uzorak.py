"""Stil iz uzorka (M5.8c1): iz reela koji ti se sviđa izmjeri ritam montaže, zumove, boju slike i titlove,
pa složi novi stil u styles/.

  python uzorak.py reel_koji_mi_se_svida.mp4 --ime moj_stil [--naziv "Moj stil"] [--osnova kutija]
  python uzorak.py reel.mp4 --samo-mjeri          samo mjerenja (uzorak.json, uzorak.png), bez stila
  python uzorak.py reel.mp4 --ime moj_stil --prepisi    zamijeni svoj stari stil istog imena

Što mjeri (jedan prolaz kroz video u maloj slici, 15 sličica/s, plus zvuk):
  * rezovi    — nagla promjena slike (kao analyze.py); svaki rez je: nova scena (druga slika), skok (ista
                slika, osoba se pomaknula: jump cut) ili zum na rezu (ista slika, veća/manja);
  * zumovi    — ORB točke + estimateAffinePartial2D između susjednih sličica daju faktor zuma: nagli zum
                (≥ 4 % za ≤ 0,6 s), polagani zum (≥ 3 % kroz ≥ 0,8 s), pad (prva riječ krene zumirano);
  * boja      — zasićenost, kontrast, toplina (crveno − plavo), vinjeta (kutovi/sredina) → najbliža boja slike;
  * tišine    — koliko daha ostaje između riječi → `rezanje`;
  * titlovi   — svijetla slova uz tamni obrub/sjenu/kutiju ili svijetleća slova (bijela jezgra uz obojeni sjaj,
                neon) koja se mijenjaju kroz vrijeme (ne mirni predmeti): mjesto (gore/sredina/dolje), visina
                slova → `velicina`, riječi u retku, boja slova, isticanja i sjaja.
Font se ne prepoznaje: najbliži od naših 12 stilova je `osnova` (Claude pogleda uzorak.png i može dati
--osnova). Stil montaže je najbliži od 7 (montaza.py); izmjereni brojevi stoje u stilu pod "uzorak".
Izlaz: <reel>_uzorak/uzorak.json + uzorak.png (sličice s okvirom titla + crta zuma i rezova) i
styles/<ime>.json. Ugrađeni stilovi se nikad ne prepisuju.
"""
import argparse
import datetime
import math
import re
import subprocess
import unicodedata
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

from common import STYLES_DIR, die, ffmpeg, load_json, save_json

AFPS = 15.0              # sličica/s za analizu
DUZA = 640               # dulja stranica slike za analizu (px)
UGRADJENI = {"cisto", "elegantno", "kino", "kutija", "neon", "obris", "pisaci", "podcast", "rukopis", "skok",
             "suncani", "udarno"}
# visina retka titla (px, s obrubom) / veličina fonta (velicina u stilu, ASS px na 1080): izmjereno na našim
# renderima (Čisto, Sunčani, Udarno, Kutija; tests/test_uzorak.py)
K_VISINA = 0.58
LOG_KORAK = math.log(1.04)       # nagli zum: barem 4 %
LOG_BRZO = math.log(1.012)       # po sličici (15/s): brže od ~18 %/s je nagli pokret
LOG_POLAKO = math.log(1.03)      # polagani zum: barem 3 % ukupno
POLAKO_BRZINA = 0.012            # log/s: sporije od 1,2 %/s je mirno
REZANJE = [(0.18, [0.02, 0.06]), (0.30, [0.04, 0.1]), (0.45, [0.06, 0.14]), (0.70, [0.08, 0.2]),
           (9e9, [0.1, 0.25])]


class Greska(Exception):
    pass


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        die("uzorak treba OpenCV (opencv-python-headless): python doctor.py --popravi")


# ---------------------------------------------------------------- video
def info(path):
    from analyze import video_stream_info
    i = video_stream_info(path)
    if not i:
        raise Greska(f"{path} nema sliku")
    s = DUZA / max(i["w"], i["h"])
    i["aw"], i["ah"] = max(16, int(round(i["w"] * s / 2)) * 2), max(16, int(round(i["h"] * s / 2)) * 2)
    return i


def slicice(path, aw, ah, fps=AFPS):
    cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path), "-map", "0:v:0",
           "-vf", f"fps={fps},scale={aw}:{ah}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = aw * ah * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n:
                break
            yield np.frombuffer(buf, np.uint8).reshape(ah, aw, 3)
    finally:
        p.stdout.close()
        p.wait()


# ---------------------------------------------------------------- titlovi u slici
def _redci(cv2, m, ah, aw, keep, redci, uvjet=None):
    """Spojeni potezi u maski m → redci nalik tekstu (dodaju se u keep i redci)."""
    spoj = cv2.dilate(m, np.ones((1, max(3, aw // 40)), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(spoj, connectivity=8)
    for k in range(1, n):
        x, y, w, h, a = stats[k]
        if not (0.012 * ah <= h <= 0.14 * ah) or w < 1.2 * h or w < aw * 0.06:
            continue
        sub = m[y:y + h, x:x + w]
        fill = float(sub.mean())
        if not 0.06 <= fill <= 0.65:
            continue
        sred = sub[h // 2]
        prijelazi = int(np.count_nonzero(np.diff(sred.astype(np.int8)) == 1))
        if prijelazi < max(3, 0.8 * w / h):      # slova = puno poteza u retku (oči, prozori: malo)
            continue
        if keep[y:y + h, x:x + w].any() or (uvjet and not uvjet(x, y, w, h)):
            continue
        ys, xs = np.nonzero(sub)
        redci.append((int(x + xs.min()), int(y + ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)))
        keep[y:y + h, x:x + w] |= sub


def sabranost_nijansi(hue):
    """Koliko je nijansi u dvije najjače susjedne skupine (OpenCV H 0–179) → 0–1. Sjaj titla ima jednu ili dvije
    boje (Neon: plavo + ružičasto istaknute riječi); šarena pozadina iza šupljih slova ima mnogo boja."""
    if len(hue) < 10:
        return 0.0
    c = np.bincount((np.asarray(hue, int) * 18) // 180, minlength=18)
    c3 = c + np.roll(c, 1) + np.roll(c, -1)          # košara ± susjedne (60°)
    k1 = int(c3.argmax())
    c3b = c3.copy()
    for d in range(-2, 3):
        c3b[(k1 + d) % 18] = 0
    return float((c3[k1] + c3b.max()) / c.sum())


def maska_teksta(cv2, img, sjaj_out=None):
    """Kandidati za slova titla → (maska, [(x, y, w, h)] redaka nalik tekstu). Dvije vrste slova:
      * svijetlo (bijelo ili jarka boja) uz tamni piksel unutar 2 px (obrub, sjena, kutija);
      * svijetleća (neon), samo gdje nema prvih: bijela jezgra uz jarko obojeni sjaj unutar 2 px, bez tamnog
        ruba; sjaj oko retka ima jednu ili dvije boje (ne šarena pozadina) i blijedi prema van (ne kutija).
    sjaj_out (dict): upiše maske `sjaj` (svijetleća slova) i `oreol` (obojeni sjaj oko njih)."""
    ah, aw = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    svijetlo = (g >= 185) | ((hsv[..., 2] >= 170) & (hsv[..., 1] >= 110))
    tamno = cv2.erode(g, np.ones((5, 5), np.uint8)) <= 70
    m = (svijetlo & tamno).astype(np.uint8)
    redci = []
    keep = np.zeros_like(m)
    _redci(cv2, m, ah, aw, keep, redci)
    bijelo = (g >= 200) & (hsv[..., 1] <= 70)
    jarko = (hsv[..., 1] >= 110) & (hsv[..., 2] >= 150) & ~bijelo
    sj = (bijelo & (cv2.dilate(jarko.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & (m == 0)).astype(np.uint8)
    oreol = jarko & (cv2.dilate(sj, np.ones((7, 7), np.uint8)) > 0)

    def je_sjaj(x, y, w, h):
        """Sjaj, ne kutija ni šarena pozadina: oko slova jedna ili dvije boje, a svjetlina pada od slova prema
        van (kutija iza riječi je jednako jarka do ruba)."""
        p = max(2, h // 4)
        y0, y1, x0, x1 = max(0, y - p), y + h + p, max(0, x - p), x + w + p
        if sabranost_nijansi(hsv[y0:y1, x0:x1][oreol[y0:y1, x0:x1], 0]) < 0.75:
            return False
        c = sj[y0:y1, x0:x1]
        d1 = (cv2.dilate(c, np.ones((3, 3), np.uint8)) > 0) & (c == 0)
        d2 = (cv2.dilate(c, np.ones((9, 9), np.uint8)) > 0) & ~(cv2.dilate(c, np.ones((5, 5), np.uint8)) > 0)
        v = hsv[y0:y1, x0:x1, 2].astype(np.float32)
        return bool(d1.any() and d2.any() and float(v[d1].mean()) - float(v[d2].mean()) >= 15.0)
    prije = keep.copy()
    if sj.any():
        _redci(cv2, sj, ah, aw, keep, redci, je_sjaj)
    if sjaj_out is not None:
        s8 = (keep > 0) & (prije == 0) & (sj > 0)
        sjaj_out["sjaj"] = s8.astype(np.uint8)
        sjaj_out["oreol"] = oreol & (cv2.dilate(sjaj_out["sjaj"], np.ones((7, 7), np.uint8)) > 0)
    return keep, redci


def sjaj_retka(sj, img, m, r):
    """Udio svijetlećih slova (bijela jezgra uz obojeni sjaj, bez tamnog ruba) u retku i uzorak boja sjaja oko
    njih (BGR) → (udio, [px])."""
    x, y, w, h = r
    svi = int(np.count_nonzero(sj["sjaj"][y:y + h, x:x + w]))
    if not svi:
        return 0.0, []
    pad = max(2, h // 4)
    y0, y1, x0, x1 = max(0, y - pad), y + h + pad, max(0, x - pad), x + w + pad
    px = img[y0:y1, x0:x1][sj["oreol"][y0:y1, x0:x1]]
    return svi / max(1, int(np.count_nonzero(m[y:y + h, x:x + w]))), px[::max(1, len(px) // 300)].tolist()


def rijeci_stupci(m, r):
    """Riječi u retku kao stupci [(x0, x1)]: praznine među stupcima s tekstom; razmak riječi je puno veći od
    razmaka slova."""
    x, y, w, h = r
    col = np.flatnonzero(m[y:y + h, x:x + w].any(axis=0))
    if not len(col):
        return [(x, x + w)]
    skok = np.flatnonzero(np.diff(col) > 1)
    gaps = (col[skok + 1] - col[skok] - 1).tolist()
    if not gaps:
        return [(x + int(col[0]), x + int(col[-1]) + 1)]
    prag = max(2.0, 0.3 * h, 2.2 * float(np.median(gaps)))
    out, st = [], int(col[0])
    for j, g in zip(skok.tolist(), gaps):
        if g >= prag:
            out.append((x + st, x + int(col[j]) + 1))
            st = int(col[j + 1])
    out.append((x + st, x + int(col[-1]) + 1))
    return out


def rijeci_u_retku(m, r):
    return len(rijeci_stupci(m, r))


def sjaj_rijeci(sj, hsv, m, r, aw):
    """Boja sjaja svake riječi u retku → [[sredina x (0–1), košara nijanse 0–17 ili -1]]. Iz toga se vidi koja
    boja stoji na jednoj riječi (isticanje), a koja na ostalima (sjaj)."""
    x, y, w, h = r
    pad = max(2, h // 4)
    y0, y1 = max(0, y - pad), y + h + pad
    out = []
    for a, b in rijeci_stupci(m, r):
        hh = hsv[y0:y1, a:b, 0][sj["oreol"][y0:y1, a:b] > 0]
        k = int(np.bincount((hh.astype(int) * 18) // 180, minlength=18).argmax()) if len(hh) >= 6 else -1
        out.append([round((a + b) / 2 / aw, 4), k])
    return out


def boje_retka(cv2, img, m, r):
    x, y, w, h = r
    px = img[y:y + h, x:x + w][m[y:y + h, x:x + w] > 0]
    if len(px) == 0:
        return np.zeros((0, 3), np.uint8)
    return px


# ---------------------------------------------------------------- zum između sličica
class Zum:
    """Faktor zuma između sličica: ORB točke + estimateAffinePartial2D (RANSAC). Uz susjednu sličicu mjeri i
    prema sličici `LAG` unatrag: polagani zum je po sličici premalen za točno mjerenje (točke su zaokružene)."""
    LAG = 5

    def __init__(self, cv2):
        self.cv2 = cv2
        self.orb = cv2.ORB_create(nfeatures=700, fastThreshold=12)
        self.bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.proslo = []

    def _par(self, prev, kp, des, g):
        cv2 = self.cv2
        if prev is None or des is None or prev[1] is None or len(kp) < 12 or len(prev[0]) < 12:
            return False, 1.0, None
        mt = self.bf.match(prev[1], des)
        if len(mt) < 15:
            return False, 1.0, None
        a = np.float32([prev[0][x.queryIdx].pt for x in mt])
        b = np.float32([kp[x.trainIdx].pt for x in mt])
        M, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2.0)
        if M is None or inl is None:
            return False, 1.0, None
        ni = int(inl.sum())
        if ni < 20 or ni < 0.15 * len(mt):      # nova scena: slučajni parovi, malo ih se slaže
            return False, 1.0, None
        s = float(math.hypot(M[0, 0], M[1, 0]))
        if not 0.6 < s < 1.7:
            return False, 1.0, None
        w = cv2.warpAffine(prev[2], M, (g.shape[1], g.shape[0]))
        ost = float(np.abs(w.astype(np.int16) - g.astype(np.int16))[8:-8, 8:-8].mean())
        return True, s, ost

    def korak(self, g, maska):
        """→ (ok, faktor, preostala razlika, faktor prema LAG unatrag ili None); faktor > 1 = zum prema unutra."""
        kp, des = self.orb.detectAndCompute(g, maska)
        prev = self.proslo[-1] if self.proslo else None
        ok, s, ost = self._par(prev, kp, des, g)
        s5 = None
        if len(self.proslo) >= self.LAG:
            ok5, v, _ = self._par(self.proslo[-self.LAG], kp, des, g)
            s5 = v if ok5 else None
        self.proslo = (self.proslo + [(kp, des, g)])[-self.LAG:]
        return ok, s, ost, s5


# ---------------------------------------------------------------- mjerenje
def mjeri(path, ispis=True):
    """Jedan prolaz kroz video → sirova mjerenja (nizovi po sličici + uzorci titlova i boje)."""
    cv2 = _cv2()
    from analyze import detect_cuts
    i = info(path)
    aw, ah = i["aw"], i["ah"]
    zum = Zum(cv2)
    dl, dl5, ok_, ost_, diff = [], [], [], [], []
    tit, boja, slike = [], [], []
    prev_small = None
    n = 0
    for img in slicice(path, aw, ah):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sj = {}
        tm, redci = maska_teksta(cv2, img, sj)
        maska = np.full_like(g, 255)
        if redci:
            maska[cv2.dilate(tm, np.ones((9, 9), np.uint8)) > 0] = 0
        ok, s, ost, s5 = zum.korak(g, maska)
        dl.append(math.log(s) if ok else 0.0)
        dl5.append(math.log(s5) if s5 else float("nan"))
        ok_.append(ok)
        ost_.append(ost if ost is not None else -1.0)
        bh, bw = ah // 8, aw // 8
        small = g[: bh * 8, : bw * 8].reshape(bh, 8, bw, 8).mean(axis=(1, 3))
        diff.append(float(np.abs(small - prev_small).mean()) if prev_small is not None else 0.0)
        prev_small = small
        t = n / AFPS
        if n % 3 == 0:      # titlovi i boja 5×/s
            red = []
            hsv_img = None
            for r in redci:
                px = boje_retka(cv2, img, tm, r)
                hsv = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3) if len(px) else px
                sjaj, oreol = sjaj_retka(sj, img, tm, r)
                if sjaj > 0 and hsv_img is None:
                    hsv_img = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
                red.append({"x": r[0], "y": r[1], "w": r[2], "h": r[3], "rijeci": rijeci_u_retku(tm, r),
                            "sjaj": round(sjaj, 3), "oreol": oreol,
                            "sjaj_rijeci": sjaj_rijeci(sj, hsv_img, tm, r, aw) if sjaj > 0 else [],
                            "px": px[::max(1, len(px) // 300)].tolist(),
                            "sat": hsv[::max(1, len(hsv) // 300), 1].tolist() if len(hsv) else []})
            tit.append({"t": round(t, 2), "redci": red, "m": cv2.resize(tm, (aw // 4, ah // 4),
                                                                         interpolation=cv2.INTER_AREA) > 0})
            boja.append(mjere_boje(cv2, img, maska))
        if n % int(AFPS) == 0:
            slike.append((t, img.copy()))
        n += 1
    if n < 3:
        raise Greska(f"{path}: premalo slike za mjerenje ({n} sličica)")
    trajanje = n / AFPS
    rez = detect_cuts(np.array(diff, np.float32), AFPS, min_scene=0.3)
    if ispis:
        print(f"Slika: {n} sličica ({trajanje:.1f} s), {len(rez)} rezova")
    return {"info": i, "trajanje": trajanje, "dl": np.array(dl), "dl5": np.array(dl5), "ok": np.array(ok_), "ost": np.array(ost_),
            "rezovi": rez, "titlovi": tit, "boja": boja, "slike": slike}


def mjere_boje(cv2, img, maska):
    import boja
    return boja.mjere(img, maska, bgr=True)       # iste mjere kao pri renderu (boja.py)


# ---------------------------------------------------------------- montaža iz mjerenja
def _grupe(idx, praznina=1):
    out = []
    for k in idx:
        if out and k - out[-1][-1] <= praznina + 1:
            out[-1].append(k)
        else:
            out.append([k])
    return out


def pokreti(dl, ok, rezovi, trajanje, fps=AFPS, dl5=None, izuzeto=None):
    """Nizovi po sličici → nagli zumovi, polagani zumovi, rezovi po vrsti, udio vremena u krupnom kadru.
    izuzeto: bool po sličici (dijelovi s efektima iz edit.json): ne broje se u krupni kadar ni u polagani zum;
    trajanje je tada trajanje izmjerenog dijela."""
    n = len(dl)
    izu = np.zeros(n, bool) if izuzeto is None else np.asarray(izuzeto, bool)
    rez_i = {int(round(t * fps)) for t in rezovi}
    scena = [k for k in sorted(rez_i) if k < n and not ok[k]]
    nagli = []
    brzo = [k for k in range(n) if abs(dl[k]) >= LOG_BRZO]
    for grp in _grupe(brzo):
        for znak in (1, -1):
            g = [k for k in grp if np.sign(dl[k]) == znak]
            if not g:
                continue
            tot = float(sum(dl[k] for k in g))
            dur = (g[-1] - g[0] + 1) / fps
            if abs(tot) >= LOG_KORAK and dur <= 0.6:
                nagli.append({"t": round(g[0] / fps, 2), "faktor": round(math.exp(tot), 3),
                              "na_rezu": any(abs(k - r) <= 1 for k in g for r in rez_i), "_i": g})
    u_naglom = {k for x in nagli for k in x["_i"]}
    skokovi = [k for k in sorted(rez_i) if k < n and ok[k] and k not in u_naglom]
    # polagani zum: brzina zuma iz mjerenja prema sličici LAG unatrag (bez naglih pokreta i rezova u prozoru)
    L = Zum.LAG
    zabrana = u_naglom | set(scena) | set(np.flatnonzero(izu).tolist())
    v = np.full(n, np.nan)
    if dl5 is not None:
        for k in range(L, n):
            if not np.isnan(dl5[k]) and not any(j in zabrana for j in range(k - L + 1, k + 1)):
                v[k] = dl5[k] * fps / L
    h = max(1, int(round(0.2 * fps)))
    der = np.array([np.nanmean(v[max(0, k - h): k + h + 1]) if np.any(~np.isnan(v[max(0, k - h): k + h + 1]))
                    else 0.0 for k in range(n)])
    polagani = []
    for znak in (1, -1):
        idx = [k for k in range(n) if der[k] * znak >= POLAKO_BRZINA]
        for g in _grupe(idx, praznina=2):
            dur = (g[-1] - g[0] + 1) / fps
            tot = float(np.nansum(v[g[0]: g[-1] + 1]) / fps)
            if dur >= 0.8 and abs(tot) >= LOG_POLAKO:
                t0 = max(0.0, (g[0] - L / 2) / fps)
                polagani.append({"t": round(t0, 2), "do": round(t0 + dur, 2), "faktor": round(math.exp(tot), 3)})
    # udio vremena u krupnom kadru: zum u kadru iznad najšireg dijela tog kadra
    Zc = np.cumsum(np.array(dl))
    granice = [0] + scena + [n]
    krupno = 0
    for a, b in zip(granice[:-1], granice[1:]):
        if b > a:
            z = Zc[a:b] - Zc[a:b].min()
            krupno += int(np.count_nonzero((z > LOG_KORAK * 0.8) & ~izu[a:b]))
    zc_min = np.zeros(n)
    for a, b in zip(granice[:-1], granice[1:]):
        if b > a:
            zc_min[a:b] = Zc[a:b].min()
    for x in nagli:
        k1 = x["_i"][-1]
        x["razina"] = round(math.exp(Zc[k1] - zc_min[k1]), 3)       # zum nakon pokreta prema najširem u kadru
        x.pop("_i")
    pad = any(x["faktor"] <= 1 / 1.08 and x["t"] <= 1.0 for x in nagli) and not any(
        x["faktor"] > 1 and x["t"] <= 1.0 for x in nagli)   # prva riječ krene zumirano i padne
    return {"nagli": nagli, "polagani": sorted(polagani, key=lambda x: x["t"]),
            "rezovi": {"ukupno": len(rez_i), "scena": len(scena), "skok": len(skokovi),
                       "zum": sum(1 for x in nagli if x["na_rezu"])},
            "krupno_udio": round(krupno / max(1, n - int(izu.sum())), 3), "pad": pad, "trajanje": round(trajanje, 2)}


def najbliza_montaza(p):
    """Mjerenja → (ime stila montaže, zašto). Pravila u ODLUKE.md (2026-11-29, stil iz uzorka)."""
    dur = max(1.0, p["trajanje"])
    unutra = [x for x in p["nagli"] if x["faktor"] > 1]
    f = float(np.median([x["faktor"] for x in unutra])) if unutra else 1.0
    pol = [x for x in p["polagani"] if x["faktor"] > 1]
    pol_udio = sum(x["do"] - x["t"] for x in pol) / dur
    po_min = len(unutra) / dur * 60
    if pol and pol_udio >= 0.2 and len(unutra) <= len(pol):
        return "prica", f"polagani zumovi kroz {pol_udio:.0%} vremena"
    if not unutra and not pol:
        return "mirno", "nema zumova"
    if p["pad"] or (f >= 1.19 and po_min >= 6):
        return "energija", ("prva riječ pada iz krupnog" if p["pad"] else f"jaki zumovi ×{f:.2f}")
    if p["krupno_udio"] >= 0.38:
        if f < 1.10:
            return "blago", f"krupni kadar {p['krupno_udio']:.0%} vremena, blagi zum ×{f:.2f}"
        if f < 1.14:
            return "dvije_kamere", f"izmjena široki/krupni ({p['krupno_udio']:.0%} krupno), ×{f:.2f}"
        return "jako", f"česta izmjena široki/krupni ({p['krupno_udio']:.0%} krupno), ×{f:.2f}"
    return "naglasak", f"rijetki nagli zumovi (×{f:.2f}, {p['krupno_udio']:.0%} vremena krupno)"


def _med(xs, default=None):
    return float(np.median(xs)) if len(xs) else default


def _razmaci(ts):
    ts = sorted(ts)
    return [b - a for a, b in zip(ts[:-1], ts[1:]) if b - a > 0.05]


def vlastita_montaza(p, ime, prosjek_kadra=None):
    """Mjerenja → vlastita montaža (isti dijelovi kao montaza.STILOVI, izmjereni brojevi). Dijelovi:
    rez/izmjena (krupni kadar: faktor iz zumova na rezu, razmak iz ritma), naglasak (nagli zum izvan reza:
    razina zuma u kadru i razmak), recenica (polagani zum: faktor i trajanje), hook (pad prve riječi)."""
    import montaza
    v = {}
    nagli = p["nagli"]
    unutra = [x for x in nagli if x["faktor"] > 1 and not (p["pad"] and x["t"] <= 1.0)]
    na_rezu = [x for x in unutra if x["na_rezu"]]
    osnova = montaza.STILOVI[ime]
    krupni = []           # zumovi koji su krupni kadar stila (rez/izmjena), ostali su naglasci
    if osnova.get("rez") or osnova.get("izmjena") or len(na_rezu) >= 2:
        izm = bool(osnova.get("izmjena")) or (not na_rezu and p["krupno_udio"] >= 0.3)
        kand = unutra if izm else na_rezu
        if kand:
            dno = min(x["razina"] for x in kand)
            krupni = [x for x in kand if x["razina"] <= dno * 1.05]    # jači zum na rezu = naglasak (energija)
        izvor = [x for x in nagli if izm or x["na_rezu"]]
        izvor = [x for x in izvor if x in krupni or x["faktor"] < 1]
        f = _med([x["razina"] for x in krupni]) or osnova.get("rez", osnova.get("izmjena", {})).get("zum", 1.1)
        razm = _med(_razmaci([x["t"] for x in izvor]))
        if izm:
            hold = razm * 0.8 if razm else (osnova.get("izmjena") or {}).get("min", 2.5)
            v["izmjena"] = {"zum": f, "min": hold, "na": "fraze" if hold < 2.0 else "recenice"}
        else:
            v["rez"] = {"zum": f, "razmak": razm * 0.6 if razm else (osnova.get("rez") or {}).get("razmak", 1.0)}
    izvan = [x for x in unutra if x not in krupni]
    if izvan and (osnova.get("naglasak") or len(izvan) >= 2) and not v.get("izmjena"):
        razm = _med(_razmaci([x["t"] for x in izvan]))
        v["naglasak"] = {"tip": "trzaj", "zum": _med([x["razina"] for x in izvan]),
                         "razmak": razm * 0.8 if razm else (osnova.get("naglasak") or {}).get("razmak", 6.0)}
    pol = [x for x in p["polagani"] if x["faktor"] > 1]
    if pol:
        d = _med([x["do"] - x["t"] for x in pol])
        razm = _med(_razmaci([x["t"] for x in pol]))
        v["recenica"] = {"tip": "guranje", "zum": _med([x["faktor"] for x in pol]), "min": max(0.8, d * 0.8),
                         "razmak": razm * 0.8 if razm else 3.0}
    if p["pad"]:
        prvi = [x for x in nagli if x["faktor"] < 1 and x["t"] <= 1.0]
        v["hook"] = {"tip": "pad", "zum": 1 / min(x["faktor"] for x in prvi) if prvi else 1.3}
    return montaza.ocisti_vlastitu(v)


def opis_vlastite(v):
    if not v:
        return "bez zumova"
    dij = []
    if v.get("rez"):
        dij.append(f"krupni kadar na rezu ×{v['rez']['zum']:.2f} (razmak {v['rez']['razmak']:.1f} s)")
    if v.get("izmjena"):
        dij.append(f"izmjena kadra ×{v['izmjena']['zum']:.2f} svakih ≥{v['izmjena']['min']:.1f} s "
                   f"({'i na frazama' if v['izmjena']['na'] == 'fraze' else 'na rečenicama'})")
    if v.get("naglasak"):
        dij.append(f"nagli zum ×{v['naglasak']['zum']:.2f} (razmak ≥{v['naglasak']['razmak']:.1f} s)")
    if v.get("recenica"):
        dij.append(f"polagani zum ×{v['recenica']['zum']:.2f} kroz rečenicu ≥{v['recenica']['min']:.1f} s")
    if v.get("hook"):
        dij.append(f"prva riječ pada iz ×{v['hook']['zum']:.2f}")
    return ", ".join(dij)


# ---------------------------------------------------------------- boja slike
def boja_iz_mjera(uzorci):
    if not uzorci:
        return "neutralno", {}
    m = {k: round(float(np.median([u[k] for u in uzorci])), 3) for k in uzorci[0]}
    if m["zasicenost"] < 0.06:
        ime = "crnobijelo"
    elif m["vinjeta"] < 0.75 and m["zasicenost"] < 0.38:
        ime = "kino"
    elif m["toplina"] > 0.14:
        ime = "toplo"
    elif m["toplina"] < -0.10:
        ime = "hladno"
    elif m["zasicenost"] > 0.5 and m["kontrast"] > 0.22:
        ime = "zivo"
    else:
        ime = "neutralno"
    return ime, m


# ---------------------------------------------------------------- tišine → rezanje
def stanke(path):
    """Stanke između riječi (s) iz zvuka; None kad nema govora/tišina (glazba ispod svega)."""
    from analyze import WIN, decode_audio, find_silences, silence_threshold, window_db
    a = decode_audio(path)
    if a is None or len(a) < 16000:
        return None
    db = window_db(a)
    thr, floor, speech = silence_threshold(db)
    if speech - floor < 15:
        return None
    sil = find_silences(db, thr, 0.06, win=WIN, bridge=0.0)
    gov = np.flatnonzero(db >= thr)
    if not len(gov):
        return None
    a0, a1 = gov[0] * WIN, (gov[-1] + 1) * WIN
    unutra = [s["trajanje"] for s in sil if s["od"] > a0 + 0.01 and s["do"] < a1 - 0.01]
    return unutra or None


def rezanje_iz_stanki(st):
    if not st:
        return None, None
    p75 = float(np.percentile(st, 75))
    return next(v for g, v in REZANJE if p75 <= g), round(p75, 2)


# ---------------------------------------------------------------- titlovi iz uzoraka
def _hex(bgr):
    b, g, r = (int(round(v)) for v in bgr)
    if min(b, g, r) >= 220 and max(b, g, r) - min(b, g, r) <= 18:   # skoro bijelo = bijelo (ffmpeg 7+ miješa
        # boje titlova malo drukčije, a obrub posivi rub slova)
        return "#FFFFFF"
    return f"#{r:02X}{g:02X}{b:02X}"


def _glavna_boja(px):
    """Najčešća nijansa među jarkim pikselima (boja isticanja je ista kroz cijeli video, a pozadina šarena)."""
    import cv2
    hsv = cv2.cvtColor(px.astype(np.uint8).reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    kos = (hsv[:, 0].astype(int) * 18) // 180
    glavni = int(np.bincount(kos, minlength=18).argmax())
    return _hex(np.median(px[kos == glavni], axis=0))


def _boje_sjaja(px, kose=False):
    """Boje sjaja oko svijetlećih slova → (glavna, druga ili None, udio druge). Druga nijansa (≥ 8 % piksela,
    ≥ 40° od glavne) je sjaj izgovorene/istaknute riječi (Neon: plavo, istaknuto ružičasto). Koja je koja
    odlučuje poslije _uloge_sjaja (po riječima); kose=True doda i košare nijansi (k1, k2)."""
    import cv2
    if len(px) < 10:
        return (None, None, 0.0, None, None) if kose else (None, None, 0.0)
    px = np.asarray(px, np.float32)
    hsv = cv2.cvtColor(px.astype(np.uint8).reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    kos = (hsv[:, 0].astype(int) * 18) // 180          # 18 košara po 20°
    cnt = np.bincount(kos, minlength=18)
    k1 = int(cnt.argmax())
    glavna = _hex(np.median(px[kos == k1], axis=0))
    dalje = [k for k in range(18) if min(abs(k - k1), 18 - abs(k - k1)) >= 2]
    if not dalje:
        return (glavna, None, 0.0, k1, None) if kose else (glavna, None, 0.0)
    k2 = max(dalje, key=lambda k: cnt[k])
    udio = float(cnt[k2] / max(1, cnt.sum()))
    if udio < 0.08:
        return (glavna, None, round(udio, 3), k1, None) if kose else (glavna, None, round(udio, 3))
    druga = _hex(np.median(px[kos == k2], axis=0))
    return (glavna, druga, round(udio, 3), k1, k2) if kose else (glavna, druga, round(udio, 3))


def _blizu_kos(k, k1, k2):
    """Košara nijanse riječi → 1 (glavna), 2 (druga) ili 0 (ni jedna, ± 20°)."""
    if k is None or k < 0:
        return 0
    d1 = min(abs(k - k1), 18 - abs(k - k1))
    d2 = min(abs(k - k2), 18 - abs(k - k2))
    if min(d1, d2) > 1:
        return 0
    return 1 if d1 <= d2 else 2


def _uloge_sjaja(po_uzorku, k1, k2):
    """Koja od dvije boje sjaja je isticanje → (1 ili 2, kako). Brojanje piksela ne radi kad komad titla ima
    2 riječi (karaoke: pola riječi svijetli bojom isticanja) ili kad naglašenih riječi ima puno. Po redu:
      * retci s 3+ riječi i obje boje: boja na manje riječi je isticanje (istaknuta je jedna riječ);
      * karaoke (boja riječi se mijenja dok komad stoji): isticanje je u gotovo svakom retku (uvijek jedna
        izgovorena riječ), sjaj ne (komad od jedne riječi, naglasak);
      * inače boja s manje piksela (druga)."""
    glasovi, prisutno, retci, promjene, parovi = {1: 0, 2: 0}, {1: 0, 2: 0}, 0, 0, 0
    prije = None
    for k in sorted(po_uzorku):
        rijeci = []
        for r in sorted(po_uzorku[k], key=lambda r: r["y"]):
            for cx, kos in r.get("sjaj_rijeci") or []:
                rijeci.append((round(r["y"] + r["h"] / 2), r["h"], cx, _blizu_kos(kos, k1, k2)))
        # retci: riječi na istoj visini (svaki komad retka je zaseban redak u maski)
        skupine = []
        for w in sorted(rijeci):
            if skupine and abs(w[0] - skupine[-1][-1][0]) <= 0.4 * w[1]:
                skupine[-1].append(w)
            else:
                skupine.append([w])
        sada = {}
        for sk in skupine:
            oz = [w[3] for w in sk if w[3]]
            if not oz:
                continue
            retci += 1
            for c in (1, 2):
                prisutno[c] += c in oz
            n1, n2 = oz.count(1), oz.count(2)
            if n1 and n2 and len(oz) >= 3 and n1 != n2:
                glasovi[1 if n1 < n2 else 2] += 1
            sada[round(sk[0][0] / max(1, sk[0][1]))] = sorted((w[2], w[3]) for w in sk if w[3])
        if prije is not None and k == prije[0] + 1:      # uzastopni uzorci (0,2 s): isti komad, druga boja?
            for red_, ww in sada.items():
                st_ = prije[1].get(red_)
                if st_ and len(st_) == len(ww) >= 2 and all(abs(a[0] - b[0]) < 0.02 for a, b in zip(st_, ww)):
                    parovi += 1
                    promjene += any(a[1] != b[1] for a, b in zip(st_, ww))
        prije = (k, sada)
    sve = glasovi[1] + glasovi[2]
    if sve >= 4 and max(glasovi.values()) >= 0.7 * sve:
        return (1 if glasovi[1] > glasovi[2] else 2), "retci"
    if promjene >= 2 and parovi and promjene >= 0.15 * parovi and prisutno[1] != prisutno[2]:
        return (1 if prisutno[1] > prisutno[2] else 2), "karaoke"
    return 2, "pikseli"


def _broj_redaka(rr):
    """Komadi na istoj visini (riječi s većim razmakom) su jedan redak."""
    n, dno = 0, -1e9
    for r in sorted(rr, key=lambda r: r["y"]):
        if r["y"] >= dno - 0.3 * r["h"]:
            n += 1
            dno = r["y"] + r["h"]
        else:
            dno = max(dno, r["y"] + r["h"])
    return n


def titlovi_iz_uzoraka(tit, aw, ah):
    """Grupa redaka na istoj visini koja se pojavljuje često i mijenja se (titl, ne mirni natpis u kadru)."""
    sv = [(k, r) for k, u in enumerate(tit) for r in u["redci"]]
    if not sv or len(tit) < 3:
        return {"nadeno": False, "pokrivenost": 0.0, "mijena": 0.0}
    cy = np.array([(r["y"] + r["h"] / 2) / ah for _, r in sv])
    bins = np.zeros(20, int)          # u koliko uzoraka ima teksta na toj visini (ne koliko redaka)
    for k in {k for k, _ in sv}:
        bins[sorted({min(19, int(y * 20)) for (kk, _), y in zip(sv, cy) if kk == k})] += 1

    def ocjena(c):
        uzorci = {k for (k, _), y in zip(sv, cy) if abs(y - c) <= 0.12}
        pokr = len(uzorci) / len(tit)
        # mijenja li se: maske pojasa u uzorcima 1 s razmaka (titlovi u rečenicama stoje 2–3 s)
        y0, y1 = max(0, int((c - 0.12) * ah / 4)), int((c + 0.12) * ah / 4) + 1
        prom, lag = [], 5
        for k0 in range(len(tit) - lag):
            a, b = tit[k0]["m"][y0:y1], tit[k0 + lag]["m"][y0:y1]
            uni = np.count_nonzero(a | b)
            if uni:
                prom.append(np.count_nonzero(a ^ b) / uni)
        mij = float(np.mean([p > 0.25 for p in prom])) if prom else 0.0
        return pokr * min(1.0, mij / 0.3), pokr, mij

    kand = [(int(i) + 0.5) / 20 for i in range(20) if bins[i]]
    best = max(((ocjena(c), c) for c in kand), key=lambda x: x[0][0])
    (_, pokrivenost, mijena), c = best
    u_pojasu = [(k, r) for (k, r), y in zip(sv, cy) if abs(y - c) <= 0.12]
    if pokrivenost < 0.2 or mijena < 0.1:
        return {"nadeno": False, "pokrivenost": round(pokrivenost, 2), "mijena": round(mijena, 2)}
    cy_m = float(np.median([(r["y"] + r["h"] / 2) / ah for _, r in u_pojasu]))
    h_m = float(np.median([r["h"] for _, r in u_pojasu]))
    po_uzorku = {}
    for k, r in u_pojasu:
        po_uzorku.setdefault(k, []).append(r)
    rijeci = float(np.median([sum(r["rijeci"] for r in rr) for rr in po_uzorku.values()]))
    redaka = float(np.median([_broj_redaka(rr) for rr in po_uzorku.values()]))
    px = np.array([p for _, r in u_pojasu for p in r["px"]], np.float32)
    sat = np.array([s for _, r in u_pojasu for s in r["sat"]], np.float32)
    boja_t, boja_i, udio_i = None, None, 0.0
    if len(px) and len(sat) == len(px):
        jarko = sat >= 90
        udio_i = float(jarko.mean())
        if udio_i >= 0.75:
            boja_t = _glavna_boja(px[jarko])
        else:
            boja_t = _hex(np.median(px[~jarko], axis=0))
            if udio_i >= 0.04:
                boja_i = _glavna_boja(px[jarko])
    # svijetleći titlovi (neon): većina slova je bijela jezgra uz obojeni sjaj, bez tamnog ruba
    udio_sjaja = float(np.median([r.get("sjaj", 0.0) for _, r in u_pojasu]))
    sjaj = sjaj_po = None
    if udio_sjaja >= 0.5:
        oreol = [q for _, r in u_pojasu for q in r.get("oreol", [])]
        b_sj, b_druga, _, k1, k2 = _boje_sjaja(oreol, kose=True)
        if b_sj:
            sjaj = b_sj
            if b_druga and (not boja_i or udio_i < 0.04):
                uloga, sjaj_po = _uloge_sjaja(po_uzorku, k1, k2)
                if uloga == 1:             # više piksela ima isticanje (karaoke s 2 riječi, puno naglasaka)
                    sjaj, b_druga = b_druga, b_sj
                boja_i = b_druga           # neon: izgovorena riječ zasvijetli drugom bojom
    poz = "gore" if cy_m < 0.38 else ("dolje" if cy_m > 0.62 else "sredina")
    velicina = h_m / (min(aw, ah) / 1080) / K_VISINA
    return {"nadeno": True, "pokrivenost": round(pokrivenost, 2), "mijena": round(mijena, 2),
            "sredina_y": round(cy_m, 3), "pozicija": poz, "visina_retka": round(h_m / ah, 4),
            "velicina": int(round(velicina)), "rijeci": rijeci, "redaka": redaka,
            "boja_teksta": boja_t, "boja_isticanja": boja_i, "udio_isticanja": round(udio_i, 3),
            "sjaj": sjaj, "udio_sjaja": round(udio_sjaja, 3), **({"sjaj_po": sjaj_po} if sjaj_po else {})}


# ---------------------------------------------------------------- najbliži stil titlova
def najblizi_stil(t, stilovi_dir=STYLES_DIR):
    """Najbliži ugrađeni stil po broju riječi, mjestu i veličini titla; svijetleći titlovi (sjaj bez tamnog ruba)
    → Neon, jedini naš stil sa sjajem."""
    if t.get("sjaj") and (stilovi_dir / "neon.json").exists():
        return "neon"
    best = None
    for p in sorted(stilovi_dir.glob("*.json")):
        if p.stem not in UGRADJENI or p.stem == "podcast":
            continue
        s = load_json(p)
        prikaz = 1.0 if s.get("nacin") == "rijec" else max(1.0, s.get("max_rijeci", 3) * 0.8)
        c = abs(math.log(max(0.5, t["rijeci"]) / prikaz))
        c += 0.0 if s.get("pozicija", "dolje") == t["pozicija"] else 0.8
        c += 0.5 * abs(math.log(max(10, t["velicina"]) / s.get("velicina", 80)))
        if best is None or c < best[0]:
            best = (c, p.stem)
    return best[1] if best else "suncani"


# ---------------------------------------------------------------- stil
def slug(s):
    s = unicodedata.normalize("NFKD", str(s).lower().replace("đ", "dj"))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40]


ZOOM_IZ_MONTAZE = {"mirno": "nema", "blago": "blago"}


def slozi_stil(rez, ime, naziv=None, osnova=None, stilovi_dir=STYLES_DIR, izvor="", vlastito=True, putanja=None):
    """vlastito=False: samo najbliži od ugrađenih (montaža od 7, boja po imenu), kao u M5.8c1."""
    t = rez["titlovi"]
    if osnova:
        if not (stilovi_dir / f"{osnova}.json").exists():
            raise Greska(f"nepoznata osnova '{osnova}'")
    else:
        osnova = najblizi_stil(t, stilovi_dir) if t and t.get("nadeno") else "cisto"
    st = load_json(stilovi_dir / f"{osnova}.json")
    st["naziv"] = naziv or ime.replace("_", " ").capitalize()
    dij = []
    if t and t.get("nadeno"):
        st["pozicija"] = t["pozicija"]
        st["velicina"] = t["velicina"]
        if st.get("nacin") not in ("rijec",) and t["rijeci"] >= 1.5:
            st["max_rijeci"] = max(2, int(round(t["rijeci"] / 0.8)))
        if t["boja_teksta"] and not str(st.get("boja_teksta", "")).endswith("00"):
            st["boja_teksta"] = t["boja_teksta"]
        if t["boja_isticanja"] and st.get("nacin") == "kutija":
            st["boja_naglaska"] = t["boja_isticanja"]      # kutija iza riječi je pozadina, ne slova: ostaje
        elif t["boja_isticanja"]:
            if st.get("hook_pozadina") == st.get("boja_isticanja"):
                st["hook_pozadina"] = t["boja_isticanja"]
            for k in ("boja_isticanja", "boja_naglaska"):
                st[k] = t["boja_isticanja"]
        if t.get("sjaj") and isinstance(st.get("sjaj"), dict):
            stara = str(st["sjaj"].get("boja", "")).upper()
            st["sjaj"] = dict(st["sjaj"], boja=t["sjaj"])          # boja sjaja iz uzorka
            for k in ("boja_obruba", "hook_pozadina"):            # Neon: obrub i kartica hooka iste boje kao sjaj
                if str(st.get(k, "")).upper() == stara:
                    st[k] = t["sjaj"]
        dij.append(f"titlovi {t['pozicija']}, ~{t['rijeci']:g} riječi" + (", svijetleći" if t.get("sjaj") else ""))
    m = rez["montaza"]
    st["montaza"] = m["ime"]
    st["zoom"] = ZOOM_IZ_MONTAZE.get(m["ime"], "jako")
    st.pop("montaza_vlastita", None)
    if vlastito and m.get("vlastita"):
        st["montaza_vlastita"] = m["vlastita"]      # izmjereni brojevi; montaza = najbliža (za DaVinci, galeriju)
    bm = rez["boja"].get("mjere") or {}
    if vlastito and bm:
        st["boja_slike"] = "uzorak"                 # boja.py: tvoja snimka se izmjeri i približi uzorku
        st["boja_cilj"] = {k: bm[k] for k in ("zasicenost", "kontrast", "svjetlina", "toplina", "vinjeta")}
        st["boja_najbliza"] = rez["boja"]["ime"]
    else:
        st["boja_slike"] = rez["boja"]["ime"]
        st.pop("boja_cilj", None)
    if rez["rezanje"]:
        st["rezanje"] = rez["rezanje"]
    dij += [f"montaža {'vlastita (najbliže ' + m['ime'] + ')' if st.get('montaza_vlastita') else m['ime']}",
            f"boja {'iz uzorka (najbliže ' + rez['boja']['ime'] + ')' if st['boja_slike'] == 'uzorak' else rez['boja']['ime']}"]
    st["opis"] = f"Iz uzorka {izvor}: " + ", ".join(dij) + f" (osnova: {osnova})."
    st["uzorak"] = {"izvor": izvor, "putanja": putanja, "datum": datetime.date.today().isoformat(), "osnova": osnova,
                    "rezova_u_minuti": rez["ritam"]["rezova_u_minuti"],
                    "prosjek_kadra": rez["ritam"]["prosjek_kadra"], "montaza_zasto": m["zasto"],
                    "boja_mjere": rez["boja"]["mjere"]}
    return st, osnova


# ---------------------------------------------------------------- slika za pregled
def graf(raw, p, sirina, graf_h=120, natpis=True):
    """Crta zuma (kumulativno, svaka nova scena kreće od dna), rezovi i polagani zumovi → BGR slika
    sirina × (graf_h + 26)."""
    cv2 = _cv2()
    out = np.full((graf_h + 26, sirina, 3), 24, np.uint8)
    gy0 = 0
    W = sirina - 12
    dur = max(0.1, raw["trajanje"])
    zz = np.cumsum(raw["dl"])
    scene = [int(round(t * AFPS)) for t in raw["rezovi"] if int(round(t * AFPS)) < len(zz)
             and not raw["ok"][int(round(t * AFPS))]]
    for a, b in zip([0] + scene, scene + [len(zz)]):
        if b > a:
            zz[a:b] -= zz[a:b].min()
    lo, hi = (float(zz.min()), float(zz.max())) if len(zz) else (0.0, 0.0)
    hi = max(hi, lo + math.log(1.1))
    izu = raw.get("izuzeto")
    if izu is not None and izu.any():         # dijelovi s efektima iz edit.json (ne mjere se): sivo
        for g in _grupe(np.flatnonzero(izu).tolist()):
            cv2.rectangle(out, (6 + int(g[0] / AFPS / dur * W), gy0),
                          (6 + int((g[-1] + 1) / AFPS / dur * W), gy0 + graf_h - 1), (62, 62, 62), -1)
    cv2.rectangle(out, (6, gy0), (6 + W, gy0 + graf_h - 1), (60, 60, 60), 1)
    for tr in raw["rezovi"]:
        x = 6 + int(tr / dur * W)
        cv2.line(out, (x, gy0), (x, gy0 + graf_h - 1), (90, 90, 230), 1)
    if len(zz) > 1:
        pts = [(6 + int(i / AFPS / dur * W), gy0 + graf_h - 4 - int((zz[i] - lo) / (hi - lo) * (graf_h - 8)))
               for i in range(len(zz))]
        cv2.polylines(out, [np.array(pts, np.int32)], False, (80, 230, 120), 1, cv2.LINE_AA)
    for x in p["polagani"]:
        cv2.line(out, (6 + int(x["t"] / dur * W), gy0 + 3), (6 + int(x["do"] / dur * W), gy0 + 3), (0, 200, 255), 2)
    if natpis:
        cv2.putText(out, "zum (zeleno), rezovi (crveno), polagani zum (zuto)" +
                    (", efekt - ne mjeri se (sivo)" if izu is not None and izu.any() else ""), (10, gy0 + graf_h + 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1, cv2.LINE_AA)
    return out


def slika(raw, p, t, dst):
    cv2 = _cv2()
    aw, ah = raw["info"]["aw"], raw["info"]["ah"]
    sl = raw["slike"]
    if not sl:
        return None
    k = min(8, len(sl))
    izb = [sl[int(round(j * (len(sl) - 1) / max(1, k - 1)))] for j in range(k)]
    tw = 200
    th = int(round(ah * tw / aw))
    kol = 4
    red = (k + kol - 1) // kol
    graf_h = 120
    out = np.full((red * (th + 22) + graf_h + 36, kol * (tw + 6) + 6, 3), 24, np.uint8)
    for j, (tt, img) in enumerate(izb):
        im = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
        if t and t.get("nadeno"):
            y = int(t["sredina_y"] * th)
            hh = max(4, int(t["visina_retka"] * th * max(1.0, t["redaka"])))
            cv2.rectangle(im, (2, y - hh // 2 - 3), (tw - 3, y + hh // 2 + 3), (0, 220, 255), 1)
        x0, y0 = 6 + (j % kol) * (tw + 6), 6 + (j // kol) * (th + 22)
        out[y0:y0 + th, x0:x0 + tw] = im
        cv2.putText(out, f"{int(tt // 60)}:{int(tt % 60):02d}", (x0 + 2, y0 + th + 15), cv2.FONT_HERSHEY_SIMPLEX,
                    0.45, (230, 230, 230), 1, cv2.LINE_AA)
    gy0 = red * (th + 22) + 10
    out[gy0:gy0 + graf_h + 26, :] = graf(raw, p, out.shape[1], graf_h)
    ok, buf = cv2.imencode(".png", out)        # imwrite na Windowsu ne zna za č/ć u putu
    Path(dst).write_bytes(buf.tobytes())
    return dst


# ---------------------------------------------------------------- efekti tvog videa (M5.10b)
# Što efekt iz edit.json kvari u mjerenju: zum = zumovi (nagli, polagani, krupni kadar, pad), rez = rezovi
# (bljesak, film, prijelaz, kartica izgledaju kao rez; ostaju samo pravi rezovi montaže iz edit.json),
# boja = boja slike, titl = titlovi (tekst grafike, oznaka zamrznutog kadra). Zvuk ne mijenja sliku.
IZUZMI = {"kamera": {"zum", "rez", "boja"}, "boja": {"zum", "rez", "boja"},
          "grafika": {"zum", "rez", "boja", "titl"}, "prijelaz": {"zum", "rez", "boja"},
          "spica": {"zum", "rez", "boja", "titl"}}
RUB = 0.15                  # s oko efekta (ulaz/izlaz zuma, bljesak, povratak na kadar)
NAJMANJE_OSTAJE = 0.25      # ako bi ostalo manje od četvrtine videa (ili < 3 s), ne izuzimaj ništa


def efekti_videa(video):
    """Video iz Shofe projekta (reel_vN.mp4 u mapi s project.json i verzije/edit_vN.json) → {"efekti": [{id, tip,
    skupina, od, do}], "rezovi": [s], "napomena"}: dijelovi s efektima iz edit.json te verzije i špice, i pravi
    rezovi montaže, sve u vremenu tog videa. Drugi video → None."""
    video = Path(video)
    proj = video.parent
    if not all((proj / f).exists() for f in ("project.json", "transcript.json")):
        return None
    m = re.fullmatch(r"reel_v(\d+)(_pregled)?", video.stem)
    ed_p = proj / "verzije" / f"edit_v{m.group(1)}.json" if m else None
    if not (ed_p and ed_p.exists()):        # galerija, isječak, ručno imenovan render: ne znamo njegov edit
        return None
    napomena = None
    try:
        import efekti
        import spica
        from uredi import spica_of
        edit = load_json(ed_p)
        pj = load_json(proj / "project.json")
        words = load_json(proj / "transcript.json")["words"]
        cuts, total = efekti._ref_cuts(words, edit, pj)
        fx, _ = efekti.plan(edit, cuts, pj["fps"], total)
        r = spica_of(words, edit, pj)
        sp = float(edit.get("brzina") or 1.0)
        out = []
        for x in fx:
            sk = efekti.TIPOVI[x["tip"]]["skupina"]
            if sk not in IZUZMI:
                continue
            a, b = efekti.to_final(edit, words, pj, x)
            if x["tip"] == "zamrzni" and x["p"].get("oznaka"):
                sk = "grafika"                     # oznaka uz lice je tekst u slici
            out.append({"id": x["id"], "tip": x["tip"], "skupina": sk, "od": round(a, 3), "do": round(b, 3)})
        rezovi = [round(spica.u_konacno(c["o"] / sp, r), 3) for c0, c in zip(cuts[:-1], cuts[1:])
                  if abs(c["a"] - c0["b"]) > 1e-3]
        if r and r.get("uvod"):
            out.append({"id": "uvod", "tip": "špica", "skupina": "spica", "od": round(r["at"], 3),
                        "do": round(r["at"] + r["uvod"], 3)})
            rezovi += [round(r["at"], 3), round(r["at"] + r["uvod"], 3)]
        if r and r.get("odjava"):
            out.append({"id": "odjava", "tip": "špica", "skupina": "spica",
                        "od": round(r["ukupno"] - r["odjava"], 3), "do": round(r["ukupno"], 3)})
            rezovi.append(round(r["ukupno"] - r["odjava"], 3))
    except Exception as ex:  # noqa: BLE001  (usporedba radi i bez ovoga, samo s efektima u mjerama)
        return {"efekti": [], "rezovi": [], "napomena": f"efekti iz edit.json nisu pročitani ({ex}); mjerim cijeli video"}
    return {"efekti": sorted(out, key=lambda x: x["od"]), "rezovi": sorted(set(rezovi)), "napomena": napomena}


def maske_izuzeca(efekti_, n, fps=AFPS):
    """Efekti → bool nizovi po sličici {zum, rez, boja, titl}."""
    mk = {k: np.zeros(n, bool) for k in ("zum", "rez", "boja", "titl")}
    for x in efekti_:
        k0 = max(0, int(math.floor((x["od"] - RUB) * fps)))
        k1 = min(n, int(math.ceil((x["do"] + RUB) * fps)) + 1)
        for k in IZUZMI[x["skupina"]]:
            mk[k][k0:k1] = True
    return mk


def izuzmi(raw, efekti_, rezovi_montaze=()):
    """Iz sirovih mjerenja makni dijelove s efektima (raw se mijenja); od rezova u tim dijelovima ostaju samo
    pravi rezovi montaže (rezovi_montaze), ne bljesak, film ni kartica. → sažetak ili None."""
    n = len(raw["dl"])
    if not efekti_ or n < 3:
        return None
    mk = maske_izuzeca(efekti_, n)
    ostaje = 1.0 - float(mk["zum"].mean())
    if ostaje < NAJMANJE_OSTAJE or ostaje * n / AFPS < 3.0:
        return {"efekata": len(efekti_), "sekundi": 0.0, "preskoceno": True, "popis": efekti_,
                "razlog": f"efekti pokrivaju {1 - ostaje:.0%} videa; mjerim cijeli video"}
    z = mk["zum"]
    raw["dl"] = np.where(z, 0.0, raw["dl"])
    raw["dl5"] = np.where(z, np.nan, raw["dl5"])
    raw["ok"] = np.where(z, True, raw["ok"])
    k_ = lambda t: min(n - 1, max(0, int(round(t * AFPS))))  # noqa: E731
    # u efektu ostaje samo rez koji je i rez montaže (isto kao i drugdje: ono što se u slici vidi kao rez)
    raw["rezovi"] = [t for t in raw["rezovi"] if not mk["rez"][k_(t)] or
                     any(abs(t - c) <= 2.5 / AFPS for c in rezovi_montaze)]
    ti = [k_(u["t"]) for u in raw["titlovi"]]
    raw["boja"] = [b for b, k in zip(raw["boja"], ti) if not mk["boja"][k]]
    raw["titlovi"] = [u for u, k in zip(raw["titlovi"], ti) if not mk["titl"][k]]
    raw["izuzeto"] = z
    sek = float(z.sum()) / AFPS
    raw["trajanje_mjereno"] = max(1.0, raw["trajanje"] - sek)
    return {"efekata": len(efekti_), "sekundi": round(sek, 2), "preskoceno": False, "popis": efekti_}


def opis_izuzeca(iz, napomena=None):
    if not iz:
        return [f"Napomena: {napomena}"] if napomena else []
    if iz.get("preskoceno"):
        return [f"Efekti: {iz['razlog']}"]
    pop = ", ".join(f"{x['id']} {x['tip']} {_mmss(x['od'])}–{_mmss(x['do'])}" for x in iz["popis"][:6])
    if len(iz["popis"]) > 6:
        pop += f" i još {len(iz['popis']) - 6}"
    L = [f"Efekti iz edit.json ({iz['efekata']}, {iz['sekundi']:.1f} s) ne ulaze u mjere zumova i boje (rezovi "
         f"montaže se broje): {pop}"]
    if napomena:
        L.append(f"Napomena: {napomena}")
    return L


def _mmss(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


# ---------------------------------------------------------------- cijeli tijek
def analiziraj(path, ispis=True, projekt=True):
    """projekt=True: ako je video iz Shofe projekta, dijelovi s efektima iz edit.json ne ulaze u mjere
    (efekti_videa); može i gotov rječnik iz efekti_videa ili False (mjeri sve)."""
    path = Path(path)
    pv = efekti_videa(path) if projekt is True else (projekt or None)
    napomena = pv.get("napomena") if pv else None
    raw = mjeri(path, ispis=ispis)
    iz = izuzmi(raw, pv["efekti"], pv.get("rezovi") or []) if pv else None
    dur = raw.get("trajanje_mjereno", raw["trajanje"])          # zumovi: samo izmjereni dio
    p = pokreti(raw["dl"], raw["ok"], raw["rezovi"], dur, dl5=raw["dl5"], izuzeto=raw.get("izuzeto"))
    ime, zasto = najbliza_montaza(p)
    bime, bm = boja_iz_mjera(raw["boja"])
    st = stanke(path)
    rz, p75 = rezanje_iz_stanki(st)
    t = titlovi_iz_uzoraka(raw["titlovi"], raw["info"]["aw"], raw["info"]["ah"])
    n_kad = p["rezovi"]["ukupno"] + 1
    rez = {"video": path.name, "trajanje": round(raw["trajanje"], 2),
           "ritam": {"rezova": p["rezovi"],    # rezovi: cijeli video (u efektima pravi rezovi iz edit.json)
                     "rezova_u_minuti": round(p["rezovi"]["ukupno"] / raw["trajanje"] * 60, 1),
                     "prosjek_kadra": round(raw["trajanje"] / n_kad, 2)},
           "zumovi": {"nagli": p["nagli"], "polagani": p["polagani"], "krupno_udio": p["krupno_udio"],
                      "pad": p["pad"]},
           "montaza": {"ime": ime, "zasto": zasto, "vlastita": vlastita_montaza(p, ime)},
           "boja": {"ime": bime, "mjere": bm},
           "stanke": {"p75": p75, "broj": len(st) if st else 0}, "rezanje": rz,
           "titlovi": t}
    if iz and not iz.get("preskoceno"):
        rez["trajanje_mjereno"] = round(dur, 2)
    if iz or napomena:
        rez["izuzeto"] = dict(iz or {}, napomena=napomena)
    return rez, raw, p


def izvjestaj(rez):
    r, z, t = rez["ritam"], rez["zumovi"], rez["titlovi"]
    L = [f"Uzorak: {rez['video']} ({rez['trajanje']:.1f} s)",
         f"Ritam: {r['rezova']['ukupno']} rezova ({r['rezova_u_minuti']:g}/min, kadar prosječno "
         f"{r['prosjek_kadra']:.1f} s): nova scena {r['rezova']['scena']}, skok {r['rezova']['skok']}, "
         f"zum na rezu {r['rezova']['zum']}"]
    un = [x for x in z["nagli"] if x["faktor"] > 1]
    L.append(f"Zumovi: {len(un)} naglih" + (f" (×{np.median([x['faktor'] for x in un]):.2f})" if un else "") +
             f", {len([x for x in z['polagani'] if x['faktor'] > 1])} polaganih, krupni kadar "
             f"{z['krupno_udio']:.0%} vremena" + (", prva riječ pada iz krupnog" if z["pad"] else ""))
    L.append(f"Montaža: najbliže „{rez['montaza']['ime']}” — {rez['montaza']['zasto']}")
    if "vlastita" in rez["montaza"]:
        L.append(f"Vlastita montaža (izmjereno): {opis_vlastite(rez['montaza']['vlastita'])}")
    bm = rez["boja"]["mjere"]
    if bm:
        L.append(f"Boja: „{rez['boja']['ime']}” (zasićenost {bm['zasicenost']:.2f}, kontrast {bm['kontrast']:.2f}, "
                 f"toplina {bm['toplina']:+.2f}, vinjeta {bm['vinjeta']:.2f})")
    if rez["rezanje"]:
        L.append(f"Stanke: 75 % kraće od {rez['stanke']['p75']:.2f} s → rezanje {rez['rezanje']}")
    else:
        L.append("Stanke: nema jasnih tišina (glazba ili šum) → rezanje ostaje od osnove")
    if t and t.get("nadeno"):
        L.append(f"Titlovi: {t['pozicija']} (y={t['sredina_y']:.2f}), veličina ~{t['velicina']}, "
                 f"~{t['rijeci']:g} riječi u {t['redaka']:g} retku/a, slova {t['boja_teksta']}" +
                 (f", isticanje {t['boja_isticanja']}" if t["boja_isticanja"] else "") +
                 (f", svijetle (sjaj {t['sjaj']})" if t.get("sjaj") else "") +
                 f" (vidljivi {t['pokrivenost']:.0%} vremena)")
    else:
        L.append("Titlovi: nisam našao titlove u slici (stil titlova ostaje od osnove)")
    iz = rez.get("izuzeto")
    if iz:
        L += opis_izuzeca(iz if "efekata" in iz else None, iz.get("napomena"))
    return L


def _bez_niza(raw):
    return {k: v for k, v in raw.items() if k not in ("dl", "dl5", "ok", "ost", "titlovi", "boja", "slike")}


def napravi(video, ime=None, naziv=None, osnova=None, samo_mjeri=False, prepisi=False, izlaz=None,
            stilovi_dir=STYLES_DIR, ispis=True, vlastito=True):
    video = Path(video)
    if not video.exists():
        raise Greska(f"nema datoteke {video}")
    ime = slug(ime) if ime else "uzorak_" + (slug(video.stem) or "reel")
    if not samo_mjeri:
        if ime in UGRADJENI:
            raise Greska(f"'{ime}' je ugrađeni stil; izaberi drugo ime (--ime)")
        if (stilovi_dir / f"{ime}.json").exists() and not prepisi:
            raise Greska(f"stil '{ime}' već postoji; --prepisi za zamjenu ili drugo --ime")
    izlaz = Path(izlaz) if izlaz else video.parent / f"{video.stem}_uzorak"
    izlaz.mkdir(parents=True, exist_ok=True)
    rez, raw, p = analiziraj(video, ispis=ispis)
    save_json(izlaz / "uzorak.json", rez)
    png = slika(raw, p, rez["titlovi"], izlaz / "uzorak.png")
    L = izvjestaj(rez)
    out = {"mjerenja": rez, "slika": png, "json": izlaz / "uzorak.json", "ispis": L, "stil": None}
    if not samo_mjeri:
        st, osn = slozi_stil(rez, ime, naziv, osnova, stilovi_dir, izvor=video.name, vlastito=vlastito,
                               putanja=str(video.resolve()))
        save_json(stilovi_dir / f"{ime}.json", st)
        out.update(stil=stilovi_dir / f"{ime}.json", ime=ime, osnova=osn, stil_json=st)
        L.append(f"Novi stil: {ime} („{st['naziv']}”, osnova {osn}) → styles/{ime}.json")
        L.append(f"Probaj: \"stil\": \"{ime}\" u edit.json, ili python stilovi.py projekt galerija --samo {ime},{osn}")
    L.append(f"Pregled: {png}")
    if ispis:
        print("\n".join(L))
    return out


# ---------------------------------------------------------------- usporedba uzorka i tvog videa (M5.8c2b1)
# (isto do, blizu do): razlika u tim jedinicama; "omjer" = |log(a/b)|
TOLERANCIJE = {
    "rezova_u_minuti": ("omjer", 1.25, 1.6), "prosjek_kadra": ("omjer", 1.25, 1.6),
    "nagli_u_minuti": ("omjer", 1.35, 1.8), "faktor_zuma": ("razlika", 0.03, 0.07),
    "polagani_udio": ("razlika", 0.10, 0.20), "krupno_udio": ("razlika", 0.10, 0.20),
    "zasicenost": ("razlika", 0.04, 0.08), "kontrast": ("razlika", 0.02, 0.045),
    "svjetlina": ("razlika", 0.04, 0.08), "toplina": ("razlika", 0.025, 0.05), "vinjeta": ("razlika", 0.05, 0.10),
    "stanke": ("razlika", 0.08, 0.18), "velicina": ("omjer", 1.15, 1.3), "rijeci": ("razlika", 0.5, 1.2),
    "boja_teksta": ("rgb", 40, 90), "boja_isticanja": ("rgb", 50, 100), "sjaj": ("rgb", 50, 100),
}


def _ocjena(kljuc, a, b):
    """Uzorak a, tvoj b → 'isto' / 'blizu' / 'razlika'."""
    if a is None and b is None:
        return "isto"
    if a is None or b is None:
        return "razlika"
    if isinstance(a, (bool, str)) and kljuc not in ("boja_teksta", "boja_isticanja", "sjaj"):
        return "isto" if a == b else "razlika"
    vrsta, d_isto, d_blizu = TOLERANCIJE[kljuc]
    if vrsta == "omjer":
        pod = 1.0 if kljuc in ("rezova_u_minuti", "nagli_u_minuti") else 0.05     # 0 rezova ≈ 1 rez u minuti
        d = abs(math.log(max(pod, a) / max(pod, b)))
        d_isto, d_blizu = math.log(d_isto), math.log(d_blizu)
    elif vrsta == "rgb":
        ca = [int(a[k:k + 2], 16) for k in (1, 3, 5)]
        cb = [int(b[k:k + 2], 16) for k in (1, 3, 5)]
        d = math.dist(ca, cb)
    else:
        d = abs(a - b)
    return "isto" if d <= d_isto + 1e-9 else ("blizu" if d <= d_blizu + 1e-9 else "razlika")


def _brojke(rez):
    """Mjerenja iz analiziraj() → ravne brojke za usporedbu (iste jedinice za oba videa; kod tvog videa samo
    dijelovi bez efekata iz edit.json)."""
    dur = max(1.0, rez.get("trajanje_mjereno", rez["trajanje"]))
    z = rez["zumovi"]
    un = [x for x in z["nagli"] if x["faktor"] > 1]
    pol = [x for x in z["polagani"] if x["faktor"] > 1]
    t = rez["titlovi"] or {}
    b = rez["boja"]["mjere"] or {}
    return {"trajanje": rez["trajanje"], "rezova_u_minuti": rez["ritam"]["rezova_u_minuti"],
            "prosjek_kadra": rez["ritam"]["prosjek_kadra"],
            "nagli_u_minuti": round(len(un) / dur * 60, 1),
            "faktor_zuma": round(float(np.median([x.get("razina", x["faktor"]) for x in un])), 3) if un else None,
            "polagani_udio": round(sum(x["do"] - x["t"] for x in pol) / dur, 2),
            "krupno_udio": z["krupno_udio"], "pad": bool(z["pad"]),
            **{k: b.get(k) for k in ("zasicenost", "kontrast", "svjetlina", "toplina", "vinjeta")},
            "stanke": rez["stanke"]["p75"], "montaza": rez["montaza"]["ime"], "boja": rez["boja"]["ime"],
            "titlovi": bool(t.get("nadeno")), "pozicija": t.get("pozicija"), "velicina": t.get("velicina"),
            "rijeci": t.get("rijeci"), "boja_teksta": t.get("boja_teksta"), "boja_isticanja": t.get("boja_isticanja"),
            "sjaj": t.get("sjaj")}


def _f(v, fmt="{:.2f}", jed=""):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "da" if v else "ne"
    if isinstance(v, str):
        return v
    return fmt.format(v) + jed


def _savjet(k, a, b, u, tv):
    """Što promijeniti da tvoj video bude bliži uzorku (u = brojke uzorka, tv = tvoje)."""
    broj = isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool)
    vise = broj and a > b
    if k == "rezova_u_minuti":
        return ("više rezova: tješnje rezanje (\"rezanje\": [0.02, 0.06]) ili montaža energija/jako" if vise else
                "manje rezova: rezanje s dahom (\"rezanje\": [0.08, 0.2]) ili montaža mirno/priča")
    if k == "prosjek_kadra":
        return None             # ista stvar kao rezovi u minuti
    if k == "nagli_u_minuti":
        return ("više naglih zumova: montaža naglasak ili energija (ili stil iz uzorka s vlastitom montažom)" if vise
                else "manje naglih zumova: montaža blago ili mirno")
    if k == "faktor_zuma":
        if a is None:
            return "uzorak nema naglih zumova: montaža mirno ili priča"
        if b is None:
            return f"uzorak zumira ×{a:.2f}: montaža naglasak/jako ili stil iz uzorka (vlastita montaža)"
        return f"{'jači' if a > b else 'blaži'} zum (uzorak ×{a:.2f}): stil iz uzorka pamti točan faktor"
    if k == "polagani_udio":
        return ("više polaganog zuma kroz rečenicu: montaža priča" if vise else
                "manje polaganog zuma: montaža naglasak ili dvije kamere")
    if k == "krupno_udio":
        return ("više vremena u krupnom kadru: montaža dvije kamere ili jako" if vise else
                "manje krupnog kadra: montaža naglasak ili blago")
    if k == "pad":
        return ("uzorak počinje zumirano pa padne na prvoj riječi: montaža energija" if a else
                "uzorak ne pada na prvoj riječi: montaža bez pada (npr. jako ili naglasak)")
    if k in ("zasicenost", "kontrast", "svjetlina", "toplina", "vinjeta"):
        rijec = {"zasicenost": ("jače boje", "blaže boje"), "kontrast": ("više kontrasta", "manje kontrasta"),
                 "svjetlina": ("svjetlije", "tamnije"), "toplina": ("toplije", "hladnije"),
                 "vinjeta": ("svjetliji kutovi", "tamniji kutovi")}[k][0 if vise else 1]
        return f"{rijec}: stil iz uzorka (\"boja_slike\": \"uzorak\") približi boju, ostatak je svjetlo pri snimanju"
    if k == "stanke":
        return ("duže stanke: rezanje s dahom" if vise else "kraće stanke: tješnje rezanje") + \
            (f" (stil iz uzorka: \"rezanje\" iz uzorka)")
    if k == "titlovi":
        return ("uzorak ima titlove: \"titlovi\": true" if a else
                "u uzorku nisam našao titlove: ako ih nema, \"titlovi\": false")
    if k == "pozicija":
        return f"titlovi {a}: \"pozicija\": \"{a}\" u stilu" if a else None
    if k == "velicina":
        return f"{'veći' if vise else 'manji'} titlovi: \"velicina\": {a} u stilu" if a else None
    if k == "rijeci":
        return (f"{'više' if vise else 'manje'} riječi odjednom: \"max_rijeci\": {max(1, int(round(a / 0.8)))}"
                if a else None)
    if k == "boja_teksta":
        return f"slova {a}: \"boja_teksta\": \"{a}\" u stilu" if a else None
    if k == "boja_isticanja":
        return (f"isticanje {a}: \"boja_isticanja\": \"{a}\" u stilu" if a else
                "uzorak ne ističe riječi bojom: stil bez isticanja (npr. čisto, elegantno)")
    if k == "sjaj":
        if a is None:
            return "uzorak nema svijetleće titlove: stil s tamnim obrubom (npr. sunčani, udarno)"
        if b is None:
            return f"uzorak ima svijetleće titlove (sjaj {a}): stil neon ili stil iz uzorka"
        return f"sjaj {a}: \"sjaj\": {{\"boja\": \"{a}\"}} u stilu"
    return None


REDOVI = [  # (grupa, ključ, naziv, format, jedinica)
    ("Ritam", "rezova_u_minuti", "rezova u minuti", "{:.0f}", ""),
    ("Ritam", "prosjek_kadra", "prosječni kadar", "{:.1f}", " s"),
    ("Ritam", "stanke", "stanke (75 %)", "{:.2f}", " s"),
    ("Zumovi", "nagli_u_minuti", "nagli zumovi u minuti", "{:.1f}", ""),
    ("Zumovi", "faktor_zuma", "jačina zuma", "×{:.2f}", ""),
    ("Zumovi", "polagani_udio", "polagani zum (dio vremena)", "{:.0%}", ""),
    ("Zumovi", "krupno_udio", "krupni kadar (dio vremena)", "{:.0%}", ""),
    ("Zumovi", "pad", "pad na prvoj riječi", "{}", ""),
    ("Boja", "zasicenost", "zasićenost", "{:.2f}", ""),
    ("Boja", "kontrast", "kontrast", "{:.2f}", ""),
    ("Boja", "svjetlina", "svjetlina", "{:.2f}", ""),
    ("Boja", "toplina", "toplina", "{:+.2f}", ""),
    ("Boja", "vinjeta", "vinjeta (kutovi/sredina)", "{:.2f}", ""),
    ("Titlovi", "titlovi", "titlovi u slici", "{}", ""),
    ("Titlovi", "pozicija", "mjesto", "{}", ""),
    ("Titlovi", "velicina", "veličina", "{:.0f}", ""),
    ("Titlovi", "rijeci", "riječi odjednom", "{:g}", ""),
    ("Titlovi", "boja_teksta", "boja slova", "{}", ""),
    ("Titlovi", "boja_isticanja", "boja isticanja", "{}", ""),
    ("Titlovi", "sjaj", "sjaj slova (neon)", "{}", ""),
]


def usporedi_brojke(u, tv):
    """Brojke uzorka i tvog videa → redovi tablice + sličnost (0–1). Titlovi se uspoređuju samo kad ih
    uzorak ima; stanke samo kad ih oba imaju."""
    redovi = []
    for grupa, k, naziv, fmt, jed in REDOVI:
        a, b = u.get(k), tv.get(k)
        if grupa == "Titlovi" and k != "titlovi" and not (u["titlovi"] and tv["titlovi"]):
            continue
        if k == "stanke" and (a is None or b is None):
            continue
        if k in ("boja_isticanja", "sjaj") and a is None and b is None:
            continue
        oc = _ocjena(k, a, b)
        redovi.append({"grupa": grupa, "kljuc": k, "naziv": naziv, "uzorak": a, "tvoj": b, "ocjena": oc,
                       "uzorak_tekst": _f(a, fmt, jed), "tvoj_tekst": _f(b, fmt, jed),
                       "savjet": _savjet(k, a, b, u, tv) if oc != "isto" else None})
    bod = {"isto": 1.0, "blizu": 0.5, "razlika": 0.0}
    slicnost = sum(bod[r["ocjena"]] for r in redovi) / max(1, len(redovi))
    po_grupi = {}
    for r in redovi:
        po_grupi.setdefault(r["grupa"], []).append(bod[r["ocjena"]])
    return redovi, round(slicnost, 3), {g: round(sum(v) / len(v), 2) for g, v in po_grupi.items()}


def _izvjestaj_usporedbe(ime_u, ime_t, red, slicnost, grupe, u, tv):
    L = [f"Usporedba: uzorak {ime_u} ({u['trajanje']:.1f} s) ↔ tvoj video {ime_t} ({tv['trajanje']:.1f} s)",
         f"Sličnost: {slicnost:.0%} (" + ", ".join(f"{g.lower()} {v:.0%}" for g, v in grupe.items()) + ")",
         f"Montaža: uzorak najbliže „{u['montaza']}”, tvoj „{tv['montaza']}”; boja: uzorak „{u['boja']}”, "
         f"tvoj „{tv['boja']}”"]
    znak = {"isto": "=", "blizu": "~", "razlika": "≠"}
    for r in red:
        L.append(f"  {znak[r['ocjena']]} {r['grupa']:<7} {r['naziv']:<27} uzorak {r['uzorak_tekst']:<9} "
                 f"tvoj {r['tvoj_tekst']}")
    sav = [r for r in red if r["savjet"] and r["ocjena"] == "razlika"] + \
        [r for r in red if r["savjet"] and r["ocjena"] == "blizu"]
    if sav:
        L.append("Što promijeniti (najveće razlike prvo):")
        L += [f"  - {r['naziv']}: {r['savjet']}" for r in sav[:6]]
    else:
        L.append("Tvoj video je po svim mjerama isti ili blizu uzorka.")
    return L


BOJE_OCJENE = {"isto": (90, 200, 110), "blizu": (235, 190, 60), "razlika": (230, 90, 80)}  # RGB


def _okviri(raw, n=4):
    """n sličica na istim dijelovima videa (12 %, 37 %, 62 %, 87 % trajanja)."""
    sl = raw["slike"]
    if not sl:
        return []
    dur = max(0.1, raw["trajanje"])
    out = []
    for j in range(n):
        t = (j + 0.5) / n * dur
        out.append(min(sl, key=lambda x: abs(x[0] - t)))
    return out


def slika_usporedbe(raw_u, p_u, t_u, raw_t, p_t, t_t, redovi, slicnost, imena, dst):
    """Lijevo uzorak, desno tvoj video: 4 sličice na istim dijelovima (2×2, okvir titla), crta zuma i rezova,
    pa tablica brojki s ocjenom (zeleno isto, žuto blizu, crveno razlika)."""
    cv2 = _cv2()
    from PIL import Image, ImageDraw, ImageFont
    from common import FONTS_DIR
    gap = 8
    okv = []                                   # okvir sličice svake strane: uspravno 169×300, vodoravno 360×203
    for raw in (raw_u, raw_t):
        asp = raw["info"]["aw"] / raw["info"]["ah"]
        okv.append((int(round(300 * asp)), 300) if 300 * asp <= 360 else (360, int(round(360 / asp))))
    bh = max(b for _, b in okv)
    pole = [max(2 * bw_ + 3 * gap, 330) for bw_, _ in okv]          # širina jedne strane
    W = pole[0] + pole[1] + gap
    zag = 64
    graf_h = 90
    ima_efekt = any(r.get("izuzeto") is not None and r["izuzeto"].any() for r in (raw_u, raw_t))
    strana_h = 2 * (bh + 20) + graf_h + 26 + (16 if ima_efekt else 0)
    try:
        f_nas = ImageFont.truetype(str(FONTS_DIR / "Montserrat-ExtraBold.ttf"), 20)
        f_mal = ImageFont.truetype(str(FONTS_DIR / "Montserrat-SemiBold.ttf"), 13)
        f_tab = ImageFont.truetype(str(FONTS_DIR / "Montserrat-SemiBold.ttf"), 14)
        f_gru = ImageFont.truetype(str(FONTS_DIR / "Montserrat-ExtraBold.ttf"), 14)
    except OSError:
        f_nas = f_mal = f_tab = f_gru = ImageFont.load_default()
    # visina tablice: redak 24 px, savjet ispod razlike 18 px po retku teksta
    import textwrap
    sirina_savjeta = max(40, int((W - 60) / 7.4))
    tab_h = 40
    for r in redovi:
        tab_h += 24
        if r["savjet"] and r["ocjena"] == "razlika":
            tab_h += 18 * len(textwrap.wrap(r["savjet"], sirina_savjeta))
    H = zag + strana_h + tab_h + 20
    img = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(img)
    d.text((gap + 4, 10), f"Sličnost s uzorkom: {slicnost:.0%}", font=f_nas, fill=(240, 240, 240))
    d.text((gap + 4, 38), "zeleno = isto, žuto = blizu, crveno = razlika; sličice na istim dijelovima videa",
           font=f_mal, fill=(170, 170, 170))
    for s_i, (raw, p, t, nas) in enumerate([(raw_u, p_u, t_u, f"UZORAK · {imena[0]}"),
                                            (raw_t, p_t, t_t, f"TVOJ VIDEO · {imena[1]}")]):
        x0 = 0 if s_i == 0 else pole[0] + gap
        pol = pole[s_i]
        bw = okv[s_i][0]
        y0 = zag
        d.rectangle([x0 + gap // 2, y0 - 4, x0 + pol - gap // 2, y0 + strana_h], outline=(70, 70, 70))
        d.text((x0 + gap, y0), nas[:48], font=f_gru, fill=(255, 220, 0) if s_i == 0 else (120, 200, 255))
        y0 += 22
        for j, (tt, fr) in enumerate(_okviri(raw)):
            ah, aw = fr.shape[:2]
            sc = min(bw / aw, okv[s_i][1] / ah)
            fw, fh = max(2, int(aw * sc)), max(2, int(ah * sc))
            im = cv2.resize(fr, (fw, fh), interpolation=cv2.INTER_AREA)
            if t and t.get("nadeno"):
                y = int(t["sredina_y"] * fh)
                hh = max(4, int(t["visina_retka"] * fh * max(1.0, t["redaka"])))
                cv2.rectangle(im, (2, y - hh // 2 - 3), (fw - 3, y + hh // 2 + 3), (0, 220, 255), 1)
            px = x0 + gap + (j % 2) * (bw + gap) + (bw - fw) // 2
            py = y0 + (j // 2) * (bh + 20) + (bh - fh) // 2
            img.paste(Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)), (px, py))
            d.text((px + 2, py + fh + 2),
                   f"{int(tt // 60)}:{int(tt % 60):02d}", font=f_mal, fill=(220, 220, 220))
        g = graf(raw, p, pol - gap, graf_h, natpis=False)
        img.paste(Image.fromarray(cv2.cvtColor(g, cv2.COLOR_BGR2RGB)), (x0 + gap // 2, y0 + 2 * (bh + 20)))
        izu = raw.get("izuzeto")
        d.text((x0 + gap + 4, y0 + 2 * (bh + 20) + graf_h + 4), "zum (zeleno), rezovi (crveno), polagani (žuto)",
               font=f_mal, fill=(170, 170, 170))
        if izu is not None and izu.any():
            d.text((x0 + gap + 4, y0 + 2 * (bh + 20) + graf_h + 20), "sivo: efekt iz edit.json, ne mjeri se",
                   font=f_mal, fill=(170, 170, 170))
    # tablica
    y = zag + strana_h + 16
    kol = [gap + 30, gap + 120, gap + 360, gap + 520]
    d.text((kol[1], y), "mjera", font=f_mal, fill=(150, 150, 150))
    d.text((kol[2], y), "uzorak", font=f_mal, fill=(255, 220, 0))
    d.text((kol[3], y), "tvoj video", font=f_mal, fill=(120, 200, 255))
    y += 24
    zadnja = None
    for r in redovi:
        if r["grupa"] != zadnja:
            d.text((gap + 4, y), r["grupa"], font=f_gru, fill=(230, 230, 230))
            zadnja = r["grupa"]
        c = BOJE_OCJENE[r["ocjena"]]
        d.ellipse([kol[0] + 70, y + 4, kol[0] + 82, y + 16], fill=c)
        d.text((kol[1], y), r["naziv"], font=f_tab, fill=(225, 225, 225))
        for kx, v, txt in ((kol[2], r["uzorak"], r["uzorak_tekst"]), (kol[3], r["tvoj"], r["tvoj_tekst"])):
            if isinstance(v, str) and v.startswith("#") and len(v) == 7:
                d.rectangle([kx, y + 3, kx + 14, y + 17], fill=v, outline=(120, 120, 120))
                d.text((kx + 20, y), txt, font=f_tab, fill=(225, 225, 225))
            else:
                d.text((kx, y), txt, font=f_tab, fill=(225, 225, 225))
        y += 24
        if r["savjet"] and r["ocjena"] == "razlika":
            for line in textwrap.wrap(r["savjet"], sirina_savjeta):
                d.text((kol[1] + 10, y - 4), "→ " + line if line else line, font=f_mal, fill=(200, 160, 150))
                y += 18
    buf = __import__("io").BytesIO()
    img.save(buf, "PNG")
    Path(dst).write_bytes(buf.getvalue())       # Windows: č/ć u putu
    return dst


def video_usporedbe(uzorak_v, tvoj_v, dst, zvuk="tvoj", visina=854, najvise=90.0, ispis=True):
    """Uzorak lijevo, tvoj video desno (iste visine), natpis na vrhu, zvuk jednog od njih; trajanje kraćeg."""
    from common import FONTS_DIR, run, video_info
    dst = Path(dst).resolve()
    tmp = dst.parent
    iu, it = video_info(uzorak_v), video_info(tvoj_v)
    dur = min(iu["dur"], it["dur"], najvise)
    if dur <= 0.2:
        raise Greska("video je prekratak za usporedbu")
    font = tmp / "usporedba_font.ttf"
    font.write_bytes((FONTS_DIR / "Montserrat-ExtraBold.ttf").read_bytes())
    oz = []
    for k, txt in enumerate(("UZORAK", "TVOJ VIDEO")):
        f = tmp / f"usporedba_oznaka_{k}.txt"
        f.write_text(txt, encoding="utf-8")
        oz.append(f.name)
    fs = max(18, visina // 26)
    fc = []
    for k, boja_t in enumerate(("0xFFDC00", "0x78C8FF")):
        fc.append(f"[{k}:v]fps=30,scale=-2:{visina}:flags=bicubic,setsar=1,trim=duration={dur:.3f},"
                  f"setpts=PTS-STARTPTS,drawtext=fontfile={font.name}:textfile={oz[k]}:fontsize={fs}:"
                  f"fontcolor={boja_t}:box=1:boxcolor=black@0.55:boxborderw={fs // 3}:x=(w-tw)/2:y={fs // 2}[v{k}]")
    fc.append("[v0][v1]hstack=inputs=2,pad=ceil(iw/2)*2:ceil(ih/2)*2[vout]")
    izvor_zvuka = {"uzorak": (0, iu), "tvoj": (1, it)}.get(zvuk)
    mapa = ["-map", "[vout]"]
    if izvor_zvuka and izvor_zvuka[1]["has_audio"]:
        fc.append(f"[{izvor_zvuka[0]}:a]atrim=duration={dur:.3f},asetpts=PTS-STARTPTS,aresample=48000[aout]")
        mapa += ["-map", "[aout]", "-c:a", "aac", "-b:a", "128k"]
    script = tmp / "usporedba_filter.txt"
    script.write_text(";\n".join(fc), encoding="utf-8")
    from common import filter_script_args
    cmd = [ffmpeg(), "-y", "-v", "error", "-i", Path(uzorak_v).resolve(), "-i", Path(tvoj_v).resolve(),
           *filter_script_args(script.name), *mapa, "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
           "-pix_fmt", "yuv420p", "-t", f"{dur:.3f}", "-movflags", "+faststart", dst]
    run(cmd, cwd=tmp)
    for f in [font, script] + [tmp / o for o in oz]:
        try:
            f.unlink()
        except OSError:
            pass
    return dst


def _nadji_video(x, stilovi_dir=STYLES_DIR, uloga="video"):
    """Datoteka, mapa projekta (zadnja verzija reel_vN.mp4) ili ime stila iz uzorka (njegov uzorak)."""
    p = Path(x)
    if p.is_file():
        return p
    if p.is_dir():
        from common import natural_key
        vs = sorted(p.glob("reel_v*.mp4"), key=lambda q: natural_key(q.name))
        puni = [q for q in vs if not q.stem.endswith("_pregled")]
        if puni or vs:
            return (puni or vs)[-1]
        raise Greska(f"u mapi {p} nema reel_vN.mp4 (prvo render)")
    st = stilovi_dir / f"{slug(x)}.json"
    if uloga == "uzorak" and st.exists():
        u = load_json(st).get("uzorak") or {}
        put = u.get("putanja")
        if put and Path(put).is_file():
            return Path(put)
        raise Greska(f"stil '{slug(x)}' ne pamti gdje je uzorak ({u.get('izvor', '?')}); daj put do reela")
    raise Greska(f"nema datoteke {x}")


def usporedi(uzorak_v, tvoj_v, izlaz=None, zvuk="tvoj", video=True, stilovi_dir=STYLES_DIR, ispis=True):
    """Uzorak i tvoj video jedan do drugoga: usporedba.png, usporedba.mp4, usporedba.json/.txt."""
    uzorak_v = _nadji_video(uzorak_v, stilovi_dir, "uzorak")
    tvoj_v = _nadji_video(tvoj_v, stilovi_dir, "tvoj")
    izlaz = Path(izlaz) if izlaz else tvoj_v.parent / f"{tvoj_v.stem}_usporedba"
    izlaz.mkdir(parents=True, exist_ok=True)
    if ispis:
        print(f"Mjerim uzorak: {uzorak_v.name}")
    rez_u, raw_u, p_u = analiziraj(uzorak_v, ispis=False)
    if ispis:
        print(f"Mjerim tvoj video: {tvoj_v.name}")
    rez_t, raw_t, p_t = analiziraj(tvoj_v, ispis=False)
    u, tv = _brojke(rez_u), _brojke(rez_t)
    redovi, slicnost, grupe = usporedi_brojke(u, tv)
    L = _izvjestaj_usporedbe(uzorak_v.name, tvoj_v.name, redovi, slicnost, grupe, u, tv)
    for ime_, r_ in (("uzorak", rez_u), ("tvoj video", rez_t)):
        iz = r_.get("izuzeto")
        if iz:
            L[3:3] = [f"{ime_.capitalize()}: {x}" for x in opis_izuzeca(iz if "efekata" in iz else None,
                                                                         iz.get("napomena"))]
    png = slika_usporedbe(raw_u, p_u, rez_u["titlovi"], raw_t, p_t, rez_t["titlovi"], redovi, slicnost,
                          (uzorak_v.name, tvoj_v.name), izlaz / "usporedba.png")
    mp4 = None
    if video:
        if ispis:
            print("Slažem video jedan do drugoga…")
        mp4 = video_usporedbe(uzorak_v, tvoj_v, izlaz / "usporedba.mp4", zvuk=zvuk, ispis=ispis)
    save_json(izlaz / "usporedba.json", {"uzorak": str(uzorak_v), "tvoj": str(tvoj_v), "slicnost": slicnost,
                                         "izuzeto": {"uzorak": rez_u.get("izuzeto"), "tvoj": rez_t.get("izuzeto")},
                                         "grupe": grupe, "redovi": redovi, "brojke": {"uzorak": u, "tvoj": tv}})
    L.append(f"Pregled: {png}" + (f" i {mp4}" if mp4 else ""))
    (izlaz / "usporedba.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    if ispis:
        print("\n".join(L))
    return {"slicnost": slicnost, "grupe": grupe, "redovi": redovi, "slika": png, "video": mp4,
            "ispis": L, "brojke": {"uzorak": u, "tvoj": tv}, "izlaz": izlaz}


def main_usporedi(argv):
    ap = argparse.ArgumentParser(prog="uzorak.py usporedi",
                                 description="Uzorak i tvoj video jedan do drugoga: slika, video i brojke")
    ap.add_argument("uzorak", help="reel koji ti se sviđa (ili ime stila iz uzorka)")
    ap.add_argument("tvoj", help="tvoj gotov video (ili mapa projekta: zadnji reel_vN.mp4)")
    ap.add_argument("--izlaz", default=None, help="mapa za usporedba.png/.mp4/.json (zadano <tvoj>_usporedba)")
    ap.add_argument("--zvuk", choices=["tvoj", "uzorak", "bez"], default="tvoj", help="čiji zvuk u videu")
    ap.add_argument("--bez-videa", action="store_true", help="samo slika i brojke (brže)")
    a = ap.parse_args(argv)
    try:
        usporedi(a.uzorak, a.tvoj, a.izlaz, zvuk=a.zvuk, video=not a.bez_videa)
    except Greska as e:
        die(str(e))


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "usporedi":
        return main_usporedi(argv[1:])
    ap = argparse.ArgumentParser(description="Stil iz uzorka: izmjeri reel i složi novi stil")
    ap.add_argument("video", help="reel koji ti se sviđa (mp4, mov)")
    ap.add_argument("--ime", default=None, help="ime novog stila (datoteka styles/<ime>.json)")
    ap.add_argument("--naziv", default=None, help="naziv za ispis, npr. \"Moj stil\"")
    ap.add_argument("--osnova", default=None, help="stil čiji font i način titlova uzeti (npr. kutija)")
    ap.add_argument("--samo-mjeri", action="store_true", help="samo mjerenja i slika, bez novog stila")
    ap.add_argument("--prepisi", action="store_true", help="zamijeni svoj postojeći stil istog imena")
    ap.add_argument("--izlaz", default=None, help="mapa za uzorak.json i uzorak.png")
    ap.add_argument("--najblize", action="store_true",
                    help="bez vlastitih brojeva: samo najbliži od 7 stilova montaže i boja po imenu")
    a = ap.parse_args(argv)
    try:
        napravi(a.video, a.ime, a.naziv, a.osnova, a.samo_mjeri, a.prepisi, a.izlaz, vlastito=not a.najblize)
    except Greska as e:
        die(str(e))


if __name__ == "__main__":
    main()
