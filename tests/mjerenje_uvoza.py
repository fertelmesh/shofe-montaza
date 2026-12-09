"""M15.1a: mjerenje uvoza (SPEC modul 1: „svaki testni klip učita se bez ručnog rada").

Na datotekama iz `make_uvoz.py` (formati kakve daju iPhone, Android, Insta360, GoPro, kamere i diktafoni):

Video → `prepare.py <klip> --format 9:16|16:9` (format prema prikazu klipa, pa se ništa ne reže) → source.mp4:
  učitan        prepare.py završi bez greške
  okret         bijela „strelica" je gore (kao na mobitelu), ne dolje / lijevo / desno
  slika − zvuk  bljesak − pisak u source.mp4 za oba bljeska ≤ 1 kadar (34 ms)
  vrijeme       bljesak na 1,0 / 3,0 s ±1 kadar izvora + 1 kadar projekta (sadržaj nije pomaknut)
  trajanje      5,0 s ±1 kadar izvora + 1 kadar projekta
  boje          sivi klin (8 polja) u source.mp4 = isti klin snimljen bez HDR-a (BT.709): polja do RGB 219 ±12,
                bijela ≥ 220; u HDR snimci i dva polja svjetlija od bijele (500 / 1000 cd/m²): svjetlija od bijele
                klina i međusobno različita (ne odrezana u istu bijelu)
  boje (M15.1b2) četiri polja u boji (crvena, zelena, plava, koža; BT.709) = SDR istina: ton ±8°, zasićenje
                0,85–1,15 istine, svaki kanal RGB ±24
Zasebni zvuk → `sinkro.decode` (kako sinkro.py čita diktafon): oba piska na 1,0 / 3,0 s ±2 ms.

Više kamera (M15.1b2, `mjeri --kamere`): podcast čita ORIGINALE kamera, ne source.mp4 iz prepare.py. Za svaki video
isti klin i polja u boji na svakom putu koji čita original: kadar programa (`rezija.encode_shot`), analiza lica
(`rezija.window_frames`), sličica u izvještaju (`rezija.thumb`), uspravni isječak (`uspravno.vf_dio`), mozaik
provjere sinkronizacije (`sinkro.render_check`), špica iz Markove datoteke (`spica.napravi_iz_datoteke`) i video
pozadine iza osobe (`osoba._citaj_video_pozadine`).

  python tests/mjerenje_uvoza.py napravi IZLAZ               → probne datoteke (make_uvoz.py)
  python tests/mjerenje_uvoza.py mjeri IZLAZ [--samo a,b]    → IZLAZ/mjerenje.json + tablica
  python tests/mjerenje_uvoza.py mjeri IZLAZ --kamere         → i putovi više kamera (IZLAZ/mjerenje.json)
  python tests/mjerenje_uvoza.py tablica IZLAZ [--md]
Exit 1 kad neka datoteka ne prođe.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import make_uvoz as MU  # noqa: E402

KADAR_PROJEKTA = 1 / 30
TOL_SLIKA_ZVUK = 0.034        # s, jedan kadar na 30 sl/s
TOL_KLIN_Y = 12.0             # svjetlina 0–255; ≈ 5 %
MIN_BIJELA = 220.0            # SDR bijela (RGB 255) iz HDR snimke najmanje ovoliko (86 %)
MIN_RAZLIKA_SVJETALA = 4.0    # svjetlina; 500 i 1000 cd/m² ne smiju postati ista bijela
TOL_BOJA_TON = 8.0            # stupnjeva (HSV ton); bez pretvorbe HLG zelena ode −33°, PQ −35°
ZASICENJE = (0.85, 1.15)      # zasićenje / zasićenje istine; bez pretvorbe HLG zelena 0,67, PQ koža 0,41
TOL_BOJA_RGB = 24.0           # svaki kanal 0–255 (koža iznad ~190 mobius malo stisne: 224 → 214)
TOL_ZVUK_S = 0.002            # s, zasebni zvuk
PRAG_BLJESAK = 150.0          # srednja svjetlina slike za vrijeme bljeska (bijela 255, pozadina 80; i kad HDR → SDR
                              # potamni bijelu, bljesak ostane jasno iznad)
SR_ZVUK = 48000
MALA = (36, 64)               # analiza na maloj slici (š × v za uspravno; zamijeni za položeno)


def y_ocekivan(g):
    """Svjetlina (siva 0–255, kao `format=gray` iz BT.709 TV) za sivu RGB g — isti klin snimljen bez HDR-a."""
    return float(g)


def _run(cmd, cwd=None):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def ffprobe_json(path):
    r = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path])
    return json.loads(r.stdout or "{}")


def slicice(video, w, h):
    """Sve sličice kao siva slika w × h (Y 8 bit) + vremena (s) iz zapisa."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-map", "0:v:0", "-fps_mode", "passthrough",
                        "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    sl = np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)
    t = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
              "-of", "csv=p=0", video]).stdout.split()
    ts = np.array([float(x.split(",")[0]) for x in t if x.split(",")[0] not in ("", "N/A")])
    n = min(len(ts), len(sl))
    return sl[:n], ts[:n]


def zvuk(path, sr=SR_ZVUK):
    """Zvuk u vremenu datoteke (kao sinkro.decode: first_pts=0 doda tišinu kad zvuk kreće kasnije)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
                        "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, np.float32)


def pocetci_piska(x, sr, oko=MU.BLJESCI, prozor=0.4):
    """Početak svakog piska (s): prvi uzorak ovojnice (1 ms) iznad pola vrha u prozoru oko očekivanog."""
    out = []
    blok = max(1, sr // 1000)
    for t0 in oko:
        a, b = int(max(0, (t0 - prozor) * sr)), int(min(len(x), (t0 + prozor) * sr))
        seg = np.abs(x[a:b])
        if len(seg) < blok or seg.max() < 0.02:
            out.append(None)
            continue
        env = seg[: len(seg) // blok * blok].reshape(-1, blok).max(axis=1)
        i = int(np.argmax(env > 0.5 * env.max()))
        # unutar bloka: prvi uzorak iznad četvrtine vrha (sinus kreće od nule)
        s = seg[i * blok:(i + 1) * blok]
        j = int(np.argmax(s > 0.25 * env.max())) if (s > 0.25 * env.max()).any() else 0
        out.append((a + i * blok + j) / sr)
    return out


def pocetci_bljeska(sl, ts, oko=MU.BLJESCI, prozor=0.4):
    sr = sl.mean(axis=(1, 2))
    out = []
    for t0 in oko:
        m = (ts > t0 - prozor) & (ts < t0 + prozor) & (sr > PRAG_BLJESAK)
        out.append(float(ts[m][0]) if m.any() else None)
    return out


def gdje_strelica(slika, istina):
    """Gdje je strelica u slici: gore / dolje / lijevo / desno / nema. Uspoređuje četiri mjesta na kojima bi
    bila uz svaki mogući okret; strelica je bijela (Y 235), pozadina siva."""
    h, w = slika.shape
    sx, sy, sw, sh = istina["strelica"]

    def sredina(x0, y0, x1, y1):
        return float(slika[int(y0 * h):max(int(y0 * h) + 1, int(y1 * h)),
                           int(x0 * w):max(int(x0 * w) + 1, int(x1 * w))].mean())
    # mjesta u slici (x0, y0, x1, y1) — središnji dio strelice da rub/skaliranje ne smeta
    cx0, cx1 = sx + sw * 0.25, sx + sw * 0.75
    cy0, cy1 = sy + sh * 0.25, sy + sh * 0.75
    mjesta = {"gore": (cx0, cy0, cx1, cy1), "dolje": (cx0, 1 - cy1, cx1, 1 - cy0),
              "lijevo": (cy0, cx0, cy1, cx1), "desno": (1 - cy1, cx0, 1 - cy0, cx1)}
    vr = {k: sredina(*v) for k, v in mjesta.items()}
    k = max(vr, key=vr.get)
    return (k if vr[k] > 180 else "nema"), vr


def klin(slika, istina):
    """Srednji Y svakog polja klina (sredina polja)."""
    h, w = slika.shape
    x0, x1 = istina["klin_x"]
    y0, y1 = istina["klin_y"]
    n = len(istina["klin_rgb"])
    sir = (x1 - x0) / n
    ys = slice(int((y0 + (y1 - y0) * 0.3) * h), int((y0 + (y1 - y0) * 0.7) * h) + 1)
    out = []
    for i in range(n):
        a = x0 + sir * (i + 0.3)
        b = x0 + sir * (i + 0.7)
        out.append(float(slika[ys, int(a * w):max(int(a * w) + 1, int(b * w))].mean()))
    return out


def svjetla(slika, istina):
    """Srednja svjetlina dva polja svjetlija od SDR bijele (samo HDR snimke)."""
    h, w = slika.shape
    out = []
    for x, y, sw, sh in istina.get("svjetla_mjesta", []):
        a, b = int((x + sw * 0.25) * w), int((x + sw * 0.75) * w)
        c, d = int((y + sh * 0.25) * h), int((y + sh * 0.75) * h)
        out.append(float(slika[c:max(c + 1, d), a:max(a + 1, b)].mean()))
    return out


def slicica_rgb(video, t, w, h, vf=None):
    """Jedna sličica kao RGB (h × w × 3, float). Pretvorba YUV → RGB prema oznakama boja u datoteci (kao player)."""
    lanac = (vf + "," if vf else "") + f"scale={w}:{h}:flags=area,format=rgb24"
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", lanac, "-f", "rawvideo", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8)[: w * h * 3].reshape(h, w, 3).astype(np.float32)


def polja(slika, istina, okvir=None):
    """Srednji RGB polja klina i polja u boji. `okvir` (x, y, š, v) u pikselima: gdje je slika kamere unutar
    `slika` (mozaik, sličica s rubom); bez okvira cijela slika."""
    H, W = slika.shape[:2]
    ox, oy, ow, oh = okvir or (0, 0, W, H)

    def sredina(x0, y0, x1, y1):
        a, b = int(ox + x0 * ow), int(ox + x1 * ow)
        c, d = int(oy + y0 * oh), int(oy + y1 * oh)
        return slika[c:max(c + 1, d), a:max(a + 1, b)].reshape(-1, 3).mean(axis=0)
    out = {"klin": [], "boje": {}}
    x0, x1 = istina["klin_x"]
    n = len(istina["klin_rgb"])
    sir = (x1 - x0) / n
    y0, y1 = istina["klin_y"]
    for i in range(n):
        out["klin"].append(float(sredina(x0 + sir * (i + 0.3), y0 + (y1 - y0) * 0.3,
                                         x0 + sir * (i + 0.7), y0 + (y1 - y0) * 0.7).mean()))
    if istina.get("boje"):
        by0, by1 = istina["boje_y"]
        bs = (x1 - x0) / len(istina["boje"])
        for i, k in enumerate(istina["boje"]):
            out["boje"][k] = [round(float(v), 1) for v in sredina(x0 + bs * (i + 0.25), by0 + (by1 - by0) * 0.25,
                                                                  x0 + bs * (i + 0.75), by0 + (by1 - by0) * 0.75)]
    return out


def _hsv(rgb):
    import colorsys
    return colorsys.rgb_to_hsv(*(np.clip(np.asarray(rgb, float), 0, 255) / 255.0))


def ocjena_boja(izmjereno, istina):
    """Za svako polje u boji: ton (°), zasićenje prema istini, najveća razlika kanala → (ok, {ime: opis})."""
    out, ok = {}, True
    for k, ref in istina.get("boje", {}).items():
        m = izmjereno.get(k)
        if m is None:
            out[k] = {"ok": False}
            ok = False
            continue
        hm, sm, _ = _hsv(m)
        hr, sr_, _ = _hsv(ref)
        ton = ((hm - hr + 0.5) % 1.0 - 0.5) * 360.0
        zas = sm / max(sr_, 1e-6)
        drgb = float(np.max(np.abs(np.asarray(m) - np.asarray(ref))))
        dobro = abs(ton) <= TOL_BOJA_TON and ZASICENJE[0] <= zas <= ZASICENJE[1] and drgb <= TOL_BOJA_RGB
        out[k] = {"rgb": [round(v) for v in m], "ton": round(ton, 1), "zasicenje": round(zas, 2),
                  "drgb": round(drgb, 1), "ok": dobro}
        ok = ok and dobro
    return ok, out


def ocjena_klina(k, istina):
    """(odstupanje polja do RGB 219, bijela, ok) — isto pravilo kao source.mp4 iz prepare.py."""
    ocek = [y_ocekivan(g) for g in istina["klin_rgb"]]
    odst = round(max(abs(a - b) for a, b in zip(k[:-1], ocek[:-1])), 1)
    return odst, round(k[-1], 1), odst <= TOL_KLIN_Y and k[-1] >= MIN_BIJELA


def mjeri_video(ime, c, izlaz, istina):
    izlaz = Path(izlaz)
    f = izlaz / c["datoteka"]
    uspravno = c["h"] > c["w"]
    fmt = "9:16" if uspravno else "16:9"
    rez = {"ime": ime, "vrsta": "video", "opis": c["opis"], "format": fmt}
    proj = Path(tempfile.mkdtemp(prefix=f"uvoz_{ime}_", dir=izlaz))
    t0 = time.time()
    r = _run([sys.executable, SCRIPTS / "prepare.py", f, "--out", proj, "--format", fmt])
    rez["sekunde"] = round(time.time() - t0, 1)
    src = proj / "source.mp4"
    rez["ucitan"] = r.returncode == 0 and src.exists()
    if not rez["ucitan"]:
        rez["greska"] = (r.stderr or r.stdout).strip().splitlines()[-6:]
        rez["prolaz"] = False
        return rez
    fps_src = MU.fps_broj(c["fps"]) if not c.get("vfr") else 27.0
    tol_t = 1 / fps_src + KADAR_PROJEKTA + 0.002

    d = ffprobe_json(src)
    rez["trajanje"] = round(float(d["format"]["duration"]), 3)
    rez["trajanje_ok"] = abs(rez["trajanje"] - istina["trajanje"]) <= tol_t
    vs = [s for s in d["streams"] if s["codec_type"] == "video"]
    as_ = [s for s in d["streams"] if s["codec_type"] == "audio"]
    rez["slika"] = f"{vs[0]['width']}x{vs[0]['height']}" if vs else None
    rez["zvuk"] = f"{as_[0].get('sample_rate')} Hz, {as_[0].get('channels')} kan." if as_ else None
    rez["pocetak_slike"] = float(vs[0].get("start_time") or 0) if vs else None
    rez["pocetak_zvuka"] = float(as_[0].get("start_time") or 0) if as_ else None

    w, h = MALA if uspravno else MALA[::-1]
    sl, ts = slicice(src, w, h)
    # okret i klin na sličici oko 0,5 s (prije prvog bljeska)
    i = int(np.argmin(np.abs(ts - 0.5)))
    veca = slicica(src, ts[i], 4 * w, 4 * h)
    rez["strelica"], _ = gdje_strelica(veca, istina)
    rez["okret_ok"] = rez["strelica"] == "gore"
    rez["klin"] = [round(v, 1) for v in klin(veca, istina)]
    ocek = [y_ocekivan(g) for g in istina["klin_rgb"]]
    # polja do RGB 219 (sjene i srednji tonovi) ±12; zadnje polje = SDR bijela smije malo pasti (HDR → SDR ostavi
    # mjesta svjetlima iznad bijele), ali ne ispod MIN_BIJELA
    rez["klin_odstupanje"] = round(max(abs(a - b) for a, b in zip(rez["klin"][:-1], ocek[:-1])), 1)
    rez["bijela"] = rez["klin"][-1]
    rez["klin_ok"] = rez["okret_ok"] and rez["klin_odstupanje"] <= TOL_KLIN_Y and rez["bijela"] >= MIN_BIJELA
    if c.get("boje"):
        # svjetla (500–1000 cd/m²) moraju ostati svjetlija od SDR bijele klina i međusobno različita, ne odrezana
        # u jednu ravnu bijelu plohu (inače nebo i lampe izgube oblik)
        sv = [round(v, 1) for v in svjetla(veca, istina)]
        rez["svjetla"] = sv
        rez["svjetla_ok"] = (rez["okret_ok"] and sv[0] >= rez["klin"][-1] - 2 and sv[1] - sv[0] >= MIN_RAZLIKA_SVJETALA)
        rez["klin_ok"] = rez["klin_ok"] and rez["svjetla_ok"]
    if istina.get("boje"):
        pb = polja(slicica_rgb(src, ts[i], 4 * w, 4 * h), istina)
        rez["boje_ok"], rez["boje"] = ocjena_boja(pb["boje"], istina)
        rez["klin_ok"] = rez["klin_ok"] and rez["boje_ok"]

    bl = pocetci_bljeska(sl, ts)
    rez["bljesci"] = [None if b is None else round(b, 3) for b in bl]
    rez["vrijeme_ok"] = all(b is not None and abs(b - t) <= tol_t for b, t in zip(bl, istina["bljesci"]))
    if c.get("zvuk"):
        x = zvuk(src)
        ps = pocetci_piska(x, SR_ZVUK)
        rez["pisci"] = [None if p is None else round(p, 4) for p in ps]
        razl = [None if (b is None or p is None) else round((b - p) * 1000, 1) for b, p in zip(bl, ps)]
        rez["slika_zvuk_ms"] = razl
        rez["slika_zvuk_ok"] = all(v is not None and abs(v) <= TOL_SLIKA_ZVUK * 1000 for v in razl)
    else:
        rez["slika_zvuk_ok"] = True   # nema zvuka: provjera je da se učita (dodana tišina)
        rez["pisci"] = None
    rez["prolaz"] = all(rez[k] for k in ("ucitan", "okret_ok", "klin_ok", "vrijeme_ok", "slika_zvuk_ok",
                                         "trajanje_ok"))
    return rez


def slicica(video, t, w, h):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8)[: w * h].reshape(h, w).astype(np.float32)


def mjeri_zvuk(ime, c, izlaz, istina):
    import sinkro
    f = Path(izlaz) / c["datoteka"]
    rez = {"ime": ime, "vrsta": "zvuk", "opis": c["opis"]}
    try:
        x = sinkro.decode(f).astype(np.float32) / 32768.0
        rez["ucitan"] = True
    except SystemExit as e:
        rez.update(ucitan=False, greska=[str(e)], prolaz=False)
        return rez
    sr = sinkro.SR
    ps = pocetci_piska(x, sr) if sr >= 2 * MU.PISAK_HZ else [None, None]
    rez["pisci"] = [None if p is None else round(p, 4) for p in ps]
    rez["pisak_ms"] = [None if p is None else round((p - t) * 1000, 1) for p, t in zip(ps, istina["bljesci"])]
    rez["trajanje"] = round(len(x) / sr, 3)
    rez["prolaz"] = all(v is not None and abs(v) <= TOL_ZVUK_S * 1000 for v in rez["pisak_ms"])
    return rez


def mjeri(izlaz, samo=None, kamere=False):
    izlaz = Path(izlaz)
    istina = json.loads((izlaz / "uvoz.json").read_text(encoding="utf-8"))
    rez = []
    for ime, c in istina["datoteke"].items():
        if samo and ime not in samo:
            continue
        r = (mjeri_video if c["vrsta"] == "video" else mjeri_zvuk)(ime, c, izlaz, istina)
        rez.append(r)
        print(redak(r), flush=True)
    if not samo:
        for fmt in ("16:9", "9:16"):
            r = mjeri_spoj(izlaz, istina, fmt)
            if r:
                rez.append(r)
                print(redak(r), flush=True)
    if kamere:
        rez += mjeri_kamere(izlaz, istina, samo)
    (izlaz / "mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    return rez


def mjeri_spoj(izlaz, istina, fmt):
    """Svi klipovi iste orijentacije u JEDNOM prepare.py (kao reel iz više klipova): bljesak − pisak svakog klipa
    u spojenom source.mp4 (pomak na spojevima se zbraja) i početak klipa prema project.json."""
    izlaz = Path(izlaz)
    klipovi = [(ime, c) for ime, c in istina["datoteke"].items() if c["vrsta"] == "video" and not c.get("kvar")
               and (c["h"] > c["w"]) == (fmt == "9:16")]
    if len(klipovi) < 2:
        return None
    ime = f"spoj_{fmt.replace(':', 'x')}"
    rez = {"ime": ime, "vrsta": "spoj", "opis": f"{len(klipovi)} klipova {fmt} u jednom prepare.py",
           "klipovi": [k for k, _ in klipovi]}
    proj = Path(tempfile.mkdtemp(prefix=f"uvoz_{ime}_", dir=izlaz))
    t0 = time.time()
    r = _run([sys.executable, SCRIPTS / "prepare.py", *[izlaz / c["datoteka"] for _, c in klipovi],
              "--out", proj, "--format", fmt])
    rez["sekunde"] = round(time.time() - t0, 1)
    src = proj / "source.mp4"
    rez["ucitan"] = r.returncode == 0 and src.exists()
    if not rez["ucitan"]:
        rez.update(greska=(r.stderr or r.stdout).strip().splitlines()[-6:], prolaz=False)
        return rez
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    w, h = (MALA if fmt == "9:16" else MALA[::-1])
    sl, ts = slicice(src, w, h)
    x = zvuk(src)
    razl, pomak = [], []
    for cl in pj["clips"]:
        oko = [cl["start"] + t for t in istina["bljesci"]]
        bl = pocetci_bljeska(sl, ts, oko)
        ps = pocetci_piska(x, SR_ZVUK, oko)
        for b, p, o in zip(bl, ps, oko):
            pomak.append(None if b is None else round((b - o) * 1000, 1))
            if p is not None:       # klip bez zvuka: samo bljesak
                razl.append(None if b is None else round((b - p) * 1000, 1))
    rez["slika_zvuk_ms"] = razl
    rez["bljesak_od_pocetka_klipa_ms"] = pomak
    rez["slika_zvuk_ok"] = all(v is not None and abs(v) <= TOL_SLIKA_ZVUK * 1000 for v in razl)
    rez["vrijeme_ok"] = all(v is not None and abs(v) <= 1000 * (KADAR_PROJEKTA * 2 + 0.002) for v in pomak)
    zbroj = sum(cl["dur"] for cl in pj["clips"])
    rez["trajanje"] = round(float(ffprobe_json(src)["format"]["duration"]), 3)
    rez["trajanje_ok"] = abs(rez["trajanje"] - zbroj) <= 2 * KADAR_PROJEKTA
    rez["vise_od_izvora_s"] = round(rez["trajanje"] - istina["trajanje"] * len(klipovi), 3)
    rez["prolaz"] = rez["slika_zvuk_ok"] and rez["vrijeme_ok"] and rez["trajanje_ok"]
    return rez


# ---------------------------------------------------------------- više kamera (M15.1b2)
T_KAMERE = 0.5                 # s u originalu: prije prvog bljeska


def _okvir_unutra(w0, h0, W, H):
    """Gdje je slika w0 × h0 smanjena da stane u W × H (force_original_aspect_ratio=decrease + pad na sredini)."""
    k = min(W / w0, H / h0)
    w, h = w0 * k, h0 * k
    return ((W - w) / 2, (H - h) / 2, w, h)


def putovi_kamere(f, c, rad, master_zvuk):
    """Svi putovi koji čitaju original kamere → {put: (RGB slika, okvir ili None)}. Isti pozivi kao proizvod."""
    import osoba
    import rezija
    import sinkro
    import spica
    import uspravno
    w, h = c["w"], c["h"]
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    out = {}
    # kadar programa: kamera na veličini kadra, bez izreza (cx/cy sredina, isti omjer)
    job = {"nfr": 3, "kamera": "k", "datoteka": Path(f).resolve(), "ts": T_KAMERE, "cx": 0.5, "cy": 0.5,
           "ime": "kadar.mp4"}
    rezija.encode_shot(job, rad, w, h, 30)
    out["rezija_kadar"] = (slicica_rgb(rad / "kadar.mp4", 0.0, w, h), None)
    # analiza lica: sličice male veličine (BGR) kao u analyse_camera
    fr = rezija.window_frames(f, T_KAMERE, 0.25, w // 2, h // 2, fps=10)
    out["rezija_analiza"] = (fr[0][:, :, ::-1].astype(np.float32) if fr else np.zeros((h // 2, w // 2, 3)), None)
    # sličica kamere u izvještaju režije
    th = rezija.thumb({"datoteka": f}, T_KAMERE, 320, 180)
    out["rezija_slicica"] = (th.astype(np.float32) if th is not None else np.zeros((180, 320, 3)),
                             _okvir_unutra(w, h, 320, 180))
    # uspravni isječak: jedan dio cijele kamere (bez zuma) kroz isti filtar kao uspravno.pripremi
    cam = {"datoteka": f, "w": w, "h": h}
    fc = f"[0:v]{uspravno.vf_dio(cam, (0, None, 0.5, 0.5, None), w, h, 'jedan', 30)}[d0];[d0]format=yuv420p[v]"
    run_ok([("ffmpeg"), "-y", "-v", "error", "-ss", f"{T_KAMERE:.4f}", "-i", Path(f).resolve(), "-filter_complex", fc,
            "-map", "[v]", "-frames:v", "3", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            "-pix_fmt", "yuv420p", "uspravno.mp4"], cwd=rad)
    out["uspravno"] = (slicica_rgb(rad / "uspravno.mp4", 0.0, w, h), None)
    # mozaik provjere sinkronizacije (jedna kamera, zvuk diktafona)
    data = {"izvori": [{"ime": "kamera", "datoteka": str(Path(f).resolve()), "vrsta": "video", "pomak": 0.0,
                        "trajanje": MU.TRAJANJE, "od": 0.0, "do": MU.TRAJANJE},
                       {"ime": "diktafon", "datoteka": str(Path(master_zvuk).resolve()), "vrsta": "zvuk",
                        "pomak": 0.0, "trajanje": MU.TRAJANJE, "glavni": True, "od": 0.0, "do": MU.TRAJANJE}]}
    mz = sinkro.render_check(rad, data, T_KAMERE, dur=0.4)
    out["sinkro_provjera"] = (slicica_rgb(mz, 0.05, 640, 360), _okvir_unutra(w, h, 640, 360))
    # špica iz Markove datoteke (na veličini kamere)
    sp = rad / "_tmp" / "spica.mkv"
    sp.parent.mkdir(exist_ok=True)
    spica.napravi_iz_datoteke(rad, Path(f).resolve(), w, h, 30, 0.6, sp)
    out["spica"] = (slicica_rgb(sp, T_KAMERE, w, h), None)
    # video pozadine iza osobe (prva sličica, prije bljeska)
    g = next(osoba._citaj_video_pozadine(Path(f).resolve(), 1, w, h, 30), None)
    out["osoba_pozadina"] = (g.astype(np.float32) if g is not None else np.zeros((h, w, 3)), None)
    return out


def run_ok(cmd, cwd=None):
    r = _run(cmd, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return r


def mjeri_kameru(ime, c, izlaz, istina, master_zvuk):
    """Klin i polja u boji na svakom putu koji čita original kamere → {ime, vrsta: "kamera", putovi, prolaz}."""
    izlaz = Path(izlaz)
    rez = {"ime": ime, "vrsta": "kamera", "opis": c["opis"], "hdr": c.get("boje") or "", "putovi": {}}
    rad = Path(tempfile.mkdtemp(prefix=f"kamera_{ime}_", dir=izlaz))
    t0 = time.time()
    try:
        putovi = putovi_kamere(izlaz / c["datoteka"], c, rad, master_zvuk)
    except (RuntimeError, SystemExit, OSError) as e:
        rez.update(ucitan=False, greska=str(e).strip().splitlines()[-4:], prolaz=False)
        return rez
    rez["ucitan"] = True
    for put, (slika, okvir) in putovi.items():
        pb = polja(slika, istina, okvir)
        odst, bijela, klin_ok = ocjena_klina(pb["klin"], istina)
        boje_ok, boje = ocjena_boja(pb["boje"], istina)
        rez["putovi"][put] = {"klin_odstupanje": odst, "bijela": bijela, "boje": boje, "prolaz": klin_ok and boje_ok}
    rez["sekunde"] = round(time.time() - t0, 1)
    rez["prolaz"] = all(v["prolaz"] for v in rez["putovi"].values())
    return rez


def mjeri_kamere(izlaz, istina, samo=None):
    izlaz = Path(izlaz)
    zvukovi = [c for c in istina["datoteke"].values() if c["vrsta"] == "zvuk"]
    master = izlaz / (zvukovi[0]["datoteka"] if zvukovi else "")
    if not zvukovi:          # bez zasebnog zvuka: diktafon na brzinu (isti pisci)
        master = izlaz / "_diktafon.wav"
        MU.napravi_zvuk("_diktafon", {"ext": ".wav", "sr": 48000, "ch": 1, "kodek": ["-c:a", "pcm_s16le"]}, izlaz)
    rez = []
    for ime, c in istina["datoteke"].items():
        if c["vrsta"] != "video" or c.get("kvar") or (samo and ime not in samo):
            continue
        r = mjeri_kameru(ime, c, izlaz, istina, master)
        rez.append(r)
        print(redak(r), flush=True)
    return rez


def _ok(v):
    return "✅" if v else "❌"


def redak(r):
    if not r.get("ucitan"):
        return f"❌ {r['ime']:18s} NE UČITA SE: {' / '.join(r.get('greska', []))[-300:]}"
    if r["vrsta"] == "zvuk":
        return f"{_ok(r['prolaz'])} {r['ime']:18s} pisci {r['pisak_ms']} ms od istine, {r['trajanje']} s"
    if r["vrsta"] == "kamera":
        dijelovi = []
        for put, v in r["putovi"].items():
            zas = [b.get("zasicenje") for b in v["boje"].values() if b.get("zasicenje") is not None]
            ton = [abs(b.get("ton", 0)) for b in v["boje"].values()]
            dijelovi.append(f"{put} {_ok(v['prolaz'])} klin ±{v['klin_odstupanje']:.0f} bijela {v['bijela']:.0f} "
                            f"zas. {min(zas, default=0):.2f}–{max(zas, default=0):.2f} ton ≤{max(ton, default=0):.0f}°")
        return f"{_ok(r['prolaz'])} {r['ime']:18s} [{r['hdr'] or 'sdr'}] " + " · ".join(dijelovi)
    if r["vrsta"] == "spoj":
        sz = [v for v in r["slika_zvuk_ms"] if v is not None]
        po = [v for v in r["bljesak_od_pocetka_klipa_ms"] if v is not None]
        return (f"{_ok(r['prolaz'])} {r['ime']:18s} {len(r['klipovi'])} klipova · slika−zvuk {_ok(r['slika_zvuk_ok'])} "
                f"{min(sz, default=0):+.1f}…{max(sz, default=0):+.1f} ms · bljesak od početka klipa "
                f"{_ok(r['vrijeme_ok'])} {min(po, default=0):+.1f}…{max(po, default=0):+.1f} ms · trajanje "
                f"{_ok(r['trajanje_ok'])} {r['trajanje']} s (izvori +{r['vise_od_izvora_s']} s) · {r['sekunde']} s")
    sz = r.get("slika_zvuk_ms")
    return (f"{_ok(r['prolaz'])} {r['ime']:18s} okret {_ok(r['okret_ok'])} ({r['strelica']}) · "
            f"slika−zvuk {_ok(r['slika_zvuk_ok'])} {sz if sz is not None else 'bez zvuka'} ms · "
            f"bljesci {_ok(r['vrijeme_ok'])} {r['bljesci']} · trajanje {_ok(r['trajanje_ok'])} {r['trajanje']} s · "
            f"klin {_ok(r['klin_ok'])} ±{r['klin_odstupanje']}, bijela {r['bijela']:.0f}"
            + (f", svjetla {r['svjetla']}" if r.get("svjetla") else "")
            + (" · boje " + _ok(r["boje_ok"]) + " " + ", ".join(f"{k} {v['zasicenje']:.2f}/{v['ton']:+.0f}°"
                                                             for k, v in r["boje"].items()) if r.get("boje") else "")
            + f" · {r['sekunde']} s")


def tablica(rez, md=False):
    if not md:
        return "\n".join(redak(r) for r in rez)
    red = ["| datoteka | učita se | okret | slika − zvuk (ms) | bljesak (s) | trajanje | klin (najviše ΔY) |",
           "|---|---|---|---|---|---|---|"]
    for r in rez:
        if r["vrsta"] == "kamera":
            red.append(f"| {r['ime']} (više kamera) | {_ok(r.get('ucitan'))} | — | — | — | — | "
                       + " ".join(f"{p} {_ok(v['prolaz'])}" for p, v in r.get("putovi", {}).items()) + " |")
        elif r["vrsta"] == "spoj":
            sz = [v for v in r.get("slika_zvuk_ms", []) if v is not None]
            red.append(f"| {r['ime']} ({len(r['klipovi'])} klipova) | {_ok(r.get('ucitan'))} | — | "
                       f"{_ok(r.get('slika_zvuk_ok'))} {min(sz, default=0):+.1f}…{max(sz, default=0):+.1f} | "
                       f"{_ok(r.get('vrijeme_ok'))} | {_ok(r.get('trajanje_ok'))} {r.get('trajanje')} s | — |")
        elif r["vrsta"] == "zvuk":
            red.append(f"| {r['ime']} (zvuk) | {_ok(r.get('ucitan'))} | — | pisak {r.get('pisak_ms')} | — | "
                       f"{r.get('trajanje')} s | — |")
        elif not r.get("ucitan"):
            red.append(f"| {r['ime']} | ❌ | | | | | |")
        else:
            red.append(f"| {r['ime']} | ✅ | {_ok(r['okret_ok'])} {r['strelica']} | {_ok(r['slika_zvuk_ok'])} "
                       f"{r.get('slika_zvuk_ms') or 'bez zvuka'} | {_ok(r['vrijeme_ok'])} {r['bljesci']} | "
                       f"{_ok(r['trajanje_ok'])} {r['trajanje']} s | {_ok(r['klin_ok'])} {r['klin_odstupanje']} |")
    return "\n".join(red)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("napravi")
    p.add_argument("izlaz")
    p.add_argument("--samo", default="")
    p = sub.add_parser("mjeri")
    p.add_argument("izlaz")
    p.add_argument("--samo", default="")
    p.add_argument("--kamere", action="store_true", help="i putovi koji u podcastu čitaju original kamere")
    p = sub.add_parser("tablica")
    p.add_argument("izlaz")
    p.add_argument("--md", action="store_true")
    a = ap.parse_args()
    samo = {s.strip() for s in getattr(a, "samo", "").split(",") if s.strip()} or None
    if a.cmd == "napravi":
        MU.napravi(a.izlaz, samo)
        return 0
    if a.cmd == "mjeri":
        rez = mjeri(a.izlaz, samo, kamere=a.kamere)
    else:
        rez = json.loads((Path(a.izlaz) / "mjerenje.json").read_text(encoding="utf-8"))
    print()
    print(tablica(rez, md=getattr(a, "md", False)))
    pad = [r["ime"] for r in rez if not r.get("prolaz")]
    print(f"\n{len(rez) - len(pad)} / {len(rez)} prolazi" + (f"; ne prolazi: {', '.join(pad)}" if pad else ""))
    return 1 if pad else 0


if __name__ == "__main__":
    sys.exit(main())
