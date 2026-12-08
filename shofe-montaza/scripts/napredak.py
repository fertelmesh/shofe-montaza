"""Tijek dugih radnji (M6.1c2) za Shofe stranicu: koja je faza i koliko je ffmpeg napravio.

Kad stranica pokrene render (render.py / isjecci.py render), postavi varijablu okoline SHOFE_NAPREDAK na
mapu posla. Tada:
  faza(tekst, trajanje, izlaz, raspon)
                                upiše faza.json (što se sada radi; trajanje = koliko sekundi videa ffmpeg
                                treba napraviti; izlaz = datoteka koja nastaje, da se kod zaustavljanja makne;
                                raspon = (od, do): koji dio cijelog posla (koraka) je ova faza, npr. glavni
                                prolaz (0, 0.97), dovršavanje (0.97, 0.97))
  korak(k, n, tekst)            serija isječaka: k-ti od n
  ffmpeg_args()                 ["-progress", <mapa>/ffmpeg.txt] za ffmpeg dok faza ima trajanje
                                (common.run ih doda sam), ffmpeg tamo piše out_time_us=… i progress=…
  procitaj(mapa)                stranica: {"faza", "korak", "koraka", "udio" 0–1 ili None, "izlazi"}
Bez SHOFE_NAPREDAK sve su ovo prazne radnje (Claude iz razgovora ne vidi razliku).
"""
import json
import os
import time
from pathlib import Path

VARIJABLA = "SHOFE_NAPREDAK"
FAZA = "faza.json"
FFMPEG = "ffmpeg.txt"

_stanje = {"faza": "", "trajanje": None, "korak": 1, "koraka": 1, "izlazi": [], "od": 0.0, "raspon": None}


def mapa():
    m = os.environ.get(VARIJABLA)
    return Path(m) if m else None


def _spremi():
    m = mapa()
    if m is None:
        return
    try:
        m.mkdir(parents=True, exist_ok=True)
        tmp = m / (FAZA + ".tmp")
        tmp.write_text(json.dumps(_stanje, ensure_ascii=False), encoding="utf-8")
        # Windows: zamjena ne uspije (PermissionError) dok stranica baš čita faza.json — kratko ponovi, inače bi
        # ostala stara faza i postotak zapne (npr. na „Pripremam" s 0 %)
        for i in range(20):
            try:
                os.replace(tmp, m / FAZA)
                break
            except PermissionError:
                if i == 19:
                    raise
                time.sleep(0.01 * (i + 1))
    except OSError:
        pass   # tijek je samo prikaz; render ne smije pasti zbog njega


def faza(tekst, trajanje=None, izlaz=None, raspon=None):
    if mapa() is None:
        return
    _stanje["faza"] = str(tekst)
    _stanje["trajanje"] = float(trajanje) if trajanje and trajanje > 0 else None
    _stanje["raspon"] = [float(raspon[0]), float(raspon[1])] if raspon else None
    _stanje["od"] = time.time()
    if izlaz is not None:
        s = str(Path(izlaz).resolve())
        if s not in _stanje["izlazi"]:
            _stanje["izlazi"].append(s)
    try:   # stari tijek ffmpega ne smije vrijediti za novu fazu
        (mapa() / FFMPEG).unlink()
    except OSError:
        pass
    _spremi()


def korak(k, n, tekst=None):
    if mapa() is None:
        return
    _stanje["korak"], _stanje["koraka"] = int(k), max(1, int(n))
    if tekst:
        faza(tekst)
    else:
        _spremi()


def gotov_izlaz(izlaz):
    """Datoteka je dovršena: kod zaustavljanja kasnije se ne briše."""
    if mapa() is None:
        return
    s = str(Path(izlaz).resolve())
    if s in _stanje["izlazi"]:
        _stanje["izlazi"].remove(s)
        _spremi()


def ffmpeg_args():
    m = mapa()
    if m is None or not _stanje["trajanje"]:
        return []
    return ["-progress", str(m / FFMPEG)]


def _ffmpeg_sekundi(path):
    """Zadnji out_time_us iz ffmpegove -progress datoteke (u sekundama), ili None."""
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    t = None
    for line in txt.splitlines():
        k, _, v = line.partition("=")
        if k in ("out_time_us", "out_time_ms"):   # oba su u mikrosekundama (stara greška u imenu)
            try:
                t = int(v) / 1e6
            except ValueError:
                pass
    return t


def procitaj(m):
    m = Path(m)
    try:
        st = json.loads((m / FAZA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"faza": "", "korak": 1, "koraka": 1, "udio": None, "izlazi": []}
    udio_faze = None
    if st.get("trajanje"):
        t = _ffmpeg_sekundi(m / FFMPEG)
        if t is not None and t >= 0:
            udio_faze = min(1.0, t / st["trajanje"])
    r = st.get("raspon")
    if isinstance(r, list) and len(r) == 2:   # faza je dio koraka: od r[0] do r[1]
        udio_faze = r[0] + (r[1] - r[0]) * (udio_faze or 0.0)
    k, n = int(st.get("korak") or 1), max(1, int(st.get("koraka") or 1))
    udio = None
    if udio_faze is not None:
        udio = ((k - 1) + udio_faze) / n
    elif n > 1:
        udio = (k - 1) / n
    return {"faza": st.get("faza") or "", "korak": k, "koraka": n, "udio": udio,
            "izlazi": [x for x in st.get("izlazi") or [] if isinstance(x, str)]}
