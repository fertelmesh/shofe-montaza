"""Boja slike iz uzorka (M5.8c2): tvoj video dobije boju reela koji ti se sviđa.

  python boja.py projekt                    koja boja slike ide u render (filter i mjere prije/poslije)
  styles/<ime>.json: "boja_slike": "uzorak", "boja_cilj": {zasicenost, kontrast, svjetlina, toplina, vinjeta}

uzorak.py izmjeri boju uzorka (medijan po sličicama). Pri renderu Shofe izmjeri istih 5 brojeva na tvojoj snimci
(8 sličica iz dijelova koji ostaju u videu) i složi filter koji tvoju sliku približi uzorku (statistički prijenos
boje kao Reinhard i sur., ali samo globalni pomaci koje ffmpeg radi brzo: colorchannelmixer za toplinu,
eq za kontrast/svjetlinu/zasićenost, vignette za tamne kutove). Filter se provjeri na tim istim sličicama
(ffmpeg) i jednom popravi, pa radi isto na svakoj verziji ffmpega. Pomak je 80 % puta do uzorka i ograničen:
loše osvijetljena snimka ne postane narančasta ni siva. Rezultat se pamti u projektu (boja_izvora.json).
Ručno: "boja_slike": "toplo" (ili drugo ime) u edit.json pobjeđuje uzorak.
"""
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

from common import GRADES, die, ffmpeg, load_json, save_json, video_info

KLJUCEVI = ("zasicenost", "kontrast", "svjetlina", "toplina", "vinjeta")
SNAGA = 0.8                 # koliki dio puta do uzorka
SIRINA = 320                # px za mjerenje
N_SLICICA = 8
GRANICE = {"saturation": (0.45, 1.7), "contrast": (0.75, 1.45), "brightness": (-0.06, 0.06), "toplo": (-0.16, 0.16)}


# ---------------------------------------------------------------- mjere (iste u uzorak.py)
def mjere(img, maska=None, bgr=True):
    """Slika (uint8, h×w×3) → zasićenost (HSV S), kontrast (std svjetline), svjetlina, toplina (R−B u srednjim
    tonovima), vinjeta (svjetlina kutova / sredine). maska > 0 = pikseli koji se broje (bez titlova)."""
    f = img.astype(np.float32)
    if bgr:
        b, g, r = f[..., 0], f[..., 1], f[..., 2]
    else:
        r, g, b = f[..., 0], f[..., 1], f[..., 2]
    ah, aw = img.shape[:2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    mx, mn = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    ok = np.ones((ah, aw), bool) if maska is None else maska > 0
    srednje = ok & (y > 40) & (y < 215)
    cy0, cy1, cx0, cx1 = int(ah * 0.3), int(ah * 0.7), int(aw * 0.3), int(aw * 0.7)
    kx, ky = max(2, int(aw * 0.12)), max(2, int(ah * 0.12))
    kut = np.concatenate([y[:ky, :kx].ravel(), y[:ky, -kx:].ravel(), y[-ky:, :kx].ravel(), y[-ky:, -kx:].ravel()])
    return {"zasicenost": float(s[ok].mean()) if ok.any() else 0.0,
            "kontrast": float(y[ok].std() / 255) if ok.any() else 0.0,
            "svjetlina": float(y[ok].mean() / 255) if ok.any() else 0.0,
            "toplina": float((r - b)[srednje].mean() / 255) if srednje.any() else 0.0,
            "vinjeta": float(kut.mean() / max(1.0, y[cy0:cy1, cx0:cx1].mean()))}


def medijan(uzorci):
    if not uzorci:
        return {}
    return {k: round(float(np.median([u[k] for u in uzorci])), 4) for k in KLJUCEVI}


# ---------------------------------------------------------------- sličice snimke
def _velicina(path):
    i = video_info(path)
    h = max(2, int(round(i["h"] * SIRINA / max(1, i["w"]) / 2)) * 2)
    return SIRINA, h, i["dur"]


def slicice_snimke(path, vremena, w, h):
    """Po jedna sličica u svakom trenutku (brzo traženje ispred -i) → [rgb uint8]."""
    out = []
    for t in vremena:
        cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i",
               str(path), "-map", "0:v:0", "-frames:v", "1", "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-"]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0 and len(r.stdout) >= w * h * 3:
            out.append(np.frombuffer(r.stdout[: w * h * 3], np.uint8).reshape(h, w, 3))
    return out


def primijeni_filter(slike, vf):
    """Isti ffmpeg filter na sličicama (rawvideo kroz cijev) → nove sličice; None ako filter ne radi."""
    if not slike:
        return []
    h, w = slike[0].shape[:2]
    cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", "1", "-i", "-", "-vf", f"format=yuv420p,{vf},format=rgb24", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-"]
    r = subprocess.run(cmd, input=b"".join(s.tobytes() for s in slike), capture_output=True)
    n = w * h * 3
    if r.returncode != 0 or len(r.stdout) < n * len(slike):
        return None
    return [np.frombuffer(r.stdout[k * n:(k + 1) * n], np.uint8).reshape(h, w, 3) for k in range(len(slike))]


def _yuv(slike):
    """Sličice kroz yuv420p i natrag (kao u renderu), da je usporedba pošteno bez filtera."""
    return primijeni_filter(slike, "null") or slike


# ---------------------------------------------------------------- filter
def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def filter_iz(p):
    """Parametri → ffmpeg filter (redom: toplina, eq, vinjeta)."""
    dij = []
    if p.get("sivo"):
        dij.append("hue=s=0")
    a = 0.0 if p.get("sivo") else p.get("toplo", 0.0)      # crno-bijelo: bez boje (toplina ne vrijedi)
    if abs(a) >= 0.004:
        dij.append(f"colorchannelmixer=rr={1 + a:.3f}:bb={1 - a:.3f}")
    eq = []
    if abs(p.get("contrast", 1.0) - 1) >= 0.005:
        eq.append(f"contrast={p['contrast']:.3f}")
    if abs(p.get("brightness", 0.0)) >= 0.003:
        eq.append(f"brightness={p['brightness']:.3f}")
    if not p.get("sivo") and abs(p.get("saturation", 1.0) - 1) >= 0.005:
        eq.append(f"saturation={p['saturation']:.3f}")
    if eq:
        dij.append("eq=" + ":".join(eq))
    if p.get("vinjeta"):
        dij.append(f"vignette=angle={p['vinjeta']:.3f}")
    return ",".join(dij) or "null"


def _korak(p, cilj, sad, snaga):
    """Jedan korak prema cilju: omjeri za kontrast/zasićenost, razlike za svjetlinu/toplinu."""
    p = dict(p)
    if cilj["zasicenost"] < 0.06:
        p["sivo"] = True
    elif sad["zasicenost"] > 0.01:
        r = (cilj["zasicenost"] / sad["zasicenost"]) ** snaga
        p["saturation"] = _clamp(p.get("saturation", 1.0) * r, *GRANICE["saturation"])
    if sad["kontrast"] > 0.01:
        r = (cilj["kontrast"] / sad["kontrast"]) ** snaga
        p["contrast"] = _clamp(p.get("contrast", 1.0) * r, *GRANICE["contrast"])
    p["brightness"] = _clamp(p.get("brightness", 0.0) + snaga * (cilj["svjetlina"] - sad["svjetlina"]),
                             *GRANICE["brightness"])
    # colorchannelmixer rr=1+a, bb=1−a: R−B poraste za ~a·(R+B); R+B ≈ 2·svjetlina
    rb = max(0.2, 2 * sad["svjetlina"])
    p["toplo"] = _clamp(p.get("toplo", 0.0) + snaga * (cilj["toplina"] - sad["toplina"]) / rb, *GRANICE["toplo"])
    return p


# kut ffmpegova vignette filtra → omjer vinjete (kutovi/sredina) prije i poslije; izmjereno na pločicama 9:16
VINJETA_KUT = [(0.0, 1.0), (0.2, 0.93), (0.3, 0.85), (0.4, 0.75), (0.5, 0.63), (0.6, 0.50), (0.7, 0.36),
               (0.8, 0.24)]


def vinjeta_kut(cilj, izvor, snaga=SNAGA):
    """Tamni kutovi uzorka koje snimka nema → kut vignette filtra (veći kut = tamniji kutovi) ili None."""
    if izvor["vinjeta"] <= 0.05:
        return None
    meta = izvor["vinjeta"] + snaga * (cilj["vinjeta"] - izvor["vinjeta"])
    r = meta / izvor["vinjeta"]
    if r > 0.95:
        return None
    for (a0, r0), (a1, r1) in zip(VINJETA_KUT[:-1], VINJETA_KUT[1:]):
        if r1 <= r <= r0:
            return round(a0 + (a1 - a0) * (r0 - r) / (r0 - r1), 3)
    return VINJETA_KUT[-1][0]


def izracunaj(cilj, slike, snaga=SNAGA):
    """Ciljne mjere + sličice snimke → (filter, parametri, mjere prije, mjere poslije)."""
    slike = _yuv(slike)
    prije = medijan([mjere(s, bgr=False) for s in slike])
    p = {"vinjeta": vinjeta_kut(cilj, prije, snaga)}
    sad = prije
    if p["vinjeta"]:                  # vinjeta potamni sliku: ostali koraci kreću od slike s vinjetom
        v = primijeni_filter(slike, filter_iz(p))
        if v:
            sad = medijan([mjere(s, bgr=False) for s in v])
    vf = "null"
    poslije = prije
    for korak in range(4):            # prvi korak + provjere na pravim sličicama kroz ffmpeg
        # cilj koraka: SNAGA puta od izvora do uzorka (ne do kraja, da loša snimka ne ode u krajnost)
        meta = {k: prije[k] + snaga * (cilj[k] - prije[k]) for k in KLJUCEVI}
        p = _korak(p, meta, sad, 1.0)
        vf = filter_iz(p)
        nove = primijeni_filter(slike, vf)
        if nove is None:
            return "null", {}, prije, prije
        poslije = medijan([mjere(s, bgr=False) for s in nove])
        sad = poslije
        if all(abs(poslije[k] - meta[k]) < 0.01 for k in ("zasicenost", "kontrast", "svjetlina", "toplina")):
            break
    return vf, p, prije, poslije


# ---------------------------------------------------------------- za render
def vremena_iz_rezova(cuts, n=N_SLICICA):
    """Trenuci snimke koji ostaju u videu, ravnomjerno po gotovom videu."""
    if not cuts:
        return []
    total = sum(c["b"] - c["a"] for c in cuts)
    out = []
    for k in range(n):
        t = (k + 0.5) / n * total
        for c in cuts:
            d = c["b"] - c["a"]
            if t <= d or c is cuts[-1]:
                out.append(c["a"] + min(t, d))
                break
            t -= d
    return out


def _kljuc(path, vremena, cilj):
    st = Path(path).stat()
    s = json.dumps([str(Path(path).name), st.st_size, int(st.st_mtime), [round(t, 2) for t in vremena], cilj,
                    SNAGA, Path(__file__).stat().st_size], sort_keys=True)   # nova verzija = novo mjerenje
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def iz_uzorka(st):
    return st.get("boja_slike") == "uzorak" and isinstance(st.get("boja_cilj"), dict) and \
        all(k in st["boja_cilj"] for k in KLJUCEVI)


def grade(st, proj=None, cuts=None, izvor=None, ispis=False):
    """Filter boje slike za render: ime (GRADES) ili „uzorak" (izmjereno na snimci). → (filter, napomena)."""
    ime = st.get("boja_slike", "neutralno")
    if not iz_uzorka(st):
        return GRADES.get(ime, GRADES["neutralno"]), None
    zamjena = GRADES.get(st.get("boja_najbliza") or "neutralno", GRADES["neutralno"])
    if proj is None:
        return zamjena, None
    proj = Path(proj)
    path = Path(izvor["datoteka"]) if izvor else proj / "source.mp4"
    pomak = float(izvor["pomak"]) if izvor else 0.0
    if not path.exists():
        return zamjena, "nema snimke za mjerenje boje — boja najbliža uzorku"
    cilj = {k: float(st["boja_cilj"][k]) for k in KLJUCEVI}
    vremena = [t - pomak for t in vremena_iz_rezova(cuts or [])] or None
    try:
        w, h, dur = _velicina(path)
    except SystemExit:
        return zamjena, "snimka se ne da izmjeriti — boja najbliža uzorku"
    if vremena is None:
        vremena = [(k + 0.5) / N_SLICICA * dur for k in range(N_SLICICA)]
    vremena = [_clamp(t, 0.0, max(0.0, dur - 0.1)) for t in vremena]
    kl = _kljuc(path, vremena, cilj)
    cache = proj / "boja_izvora.json"
    try:
        c = load_json(cache) if cache.exists() else {}
    except (OSError, ValueError):
        c = {}
    if not isinstance(c.get("mjerenja"), dict):
        c = {"mjerenja": {}}
    if kl in c["mjerenja"]:
        z = c["mjerenja"][kl]
        return z["filter"], z.get("napomena")
    slike = slicice_snimke(path, vremena, w, h)
    if not slike:
        return zamjena, "sličice snimke se ne daju pročitati — boja najbliža uzorku"
    vf, p, prije, poslije = izracunaj(cilj, slike)
    nap = opis(cilj, prije, poslije)
    try:
        m = {k: v for k, v in list(c["mjerenja"].items())[-5:]}       # render, naslovna, isječci: par mjerenja
        m[kl] = {"filter": vf, "parametri": p, "prije": prije, "poslije": poslije, "cilj": cilj, "napomena": nap}
        save_json(cache, {"mjerenja": m})
    except OSError:
        pass
    return vf, nap


def opis(cilj, prije, poslije):
    def r(naziv, k, fmt):
        return f"{naziv} {fmt.format(prije[k])}→{fmt.format(poslije[k])} (uzorak {fmt.format(cilj[k])})"
    return "boja slike iz uzorka: " + ", ".join([r("zasićenost", "zasicenost", "{:.2f}"),
                                                  r("kontrast", "kontrast", "{:.2f}"),
                                                  r("toplina", "toplina", "{:+.2f}")])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        die("upotreba: python boja.py projekt")
    proj = Path(argv[0])
    import render
    edit = load_json(proj / "edit.json")
    st = render.resolve_style(edit)
    vf, nap = grade(st, proj)        # sličice ravnomjerno kroz snimku (render uzima samo dijelove koji ostaju)
    print(f"Boja slike: {st.get('boja_slike', 'neutralno')}")
    print(f"Filter: {vf}")
    if nap:
        print(nap)


if __name__ == "__main__":
    main()
