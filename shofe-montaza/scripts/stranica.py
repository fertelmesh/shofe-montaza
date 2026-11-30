"""Lokalna stranica Shofea (M6.1a): projekti i pregled videa u pregledniku.

  python stranica.py                       pokreni (u pozadini) i otvori http://127.0.0.1:8765
  python stranica.py "C:/Videi" projekt2   dodaj mape s projektima (zapamti ih) i otvori
  python stranica.py --zaustavi            zaustavi stranicu
  python stranica.py --stanje              radi li stranica, adresa, projekti koje vidi
  python stranica.py --zaboravi "C:/stari" makni mapu/projekt s popisa (datoteke ostaju)
  python stranica.py --posluzi             poslužitelj u ovom prozoru (za testove; Ctrl+C)

Stranica radi samo na ovom računalu (127.0.0.1), bez interneta i bez novih paketa (Pythonov http.server).
Projekti: svaki koji je napravio prepare.py ili sinkro.py (pamte se sami) + projekti u zapamćenim mapama
(do dvije razine dublje). Projekt = mapa s project.json ili sinkro.json.

Stranica projekta ima tri stupca (Markova ideja aplikacije za Sunčani4M):
  materijali — videi projekta (izvorna snimka, verzije reel_vN, renderirani isječci), izvorne snimke,
               naslovne i ostale slike, datoteke (karta videa, tekstovi, SRT, DaVinci);
  pregled    — video (9:16 ili 16:9) s valnim oblikom zvuka i sivim tišinama: cijela snimka i uvećani
               dio oko glave za reprodukciju, klik skače, ‹ › skače na prethodnu/sljedeću tišinu;
  isječci    — kartice isječaka iz isjecci.json (ocjena, razlog, status, naslovna), „pusti" svira isječak u
               izvornoj snimci; odobri / odbij / vrati Claudeu s napomenom (M6.1b, isto što isjecci.py
               odobri/odbaci/vrati); tekstovi za mreže iz objava.json s gumbom „Kopiraj"; bez isječaka
               najjači trenuci iz analiza.json.
Sigurnost: samo 127.0.0.1, provjera zaglavlja Host (DNS rebinding), datoteke samo iz mape projekta,
naredbe koje mijenjaju nešto samo POST sa zaglavljem X-Shofe (druge stranice ga ne mogu poslati).
Naredbe (M6.1c1): polje „Naredba za Claudea" na projektu i na početnoj upiše naredbu (uz video i trenutak
koji Marko gleda) u red čekanja naredbe.json; Claude ga čita s naredbe.py, a stranica pokaže stanje i odgovor.
Radnje bez Claudea (M6.1c2, poslovi.py): Render, Brzi pregled i Render odobrenih isječaka pokreću render.py /
isjecci.py render kao zaseban proces, s tijekom (napredak.py) i zaustavljanjem.
Stranica sama mijenja samo: status i napomenu isječka u isjecci.json (+ isjecci.txt) i red naredbi; sve ostalo
rade alati koje pokrenu gumbi, isto kao kad ih pokrene Claude.
"""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import data_dir, ffmpeg, load_json, natural_key, save_json, version

PORT = 8765
HOST = "127.0.0.1"
REGISTAR = "projekti.json"
DUBINA = 2                 # koliko razina ispod zapamćene mape tražimo projekte
NAJVISE_PROJEKATA = 300
PRESKOCI = {"_tmp", "verzije", "povijest", "isjecci", "node_modules", "$recycle.bin"}
MIN_TISINA = 0.5           # s, tišina na valnom obliku (kao analyze.py)
TOCAKA_NAJVISE = 150_000   # valni oblik: 10 stupaca u sekundi do ~4 h snimke
KOMAD = 256 * 1024         # slanje datoteka u komadima
NAREDBI_GOTOVIH = 15       # koliko gotovih naredbi stranica pokaže

VRSTE = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".aac": "audio/aac", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".txt": "text/plain; charset=utf-8",
    ".srt": "text/plain; charset=utf-8", ".vtt": "text/vtt; charset=utf-8", ".edl": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".html": "text/html; charset=utf-8",
    ".fcpxml": "application/xml; charset=utf-8", ".xml": "application/xml; charset=utf-8",
}
VIDEO = {".mp4", ".m4v", ".mov", ".webm", ".mkv"}
ZVUK = {".m4a", ".mp3", ".wav", ".aac"}
SLIKA = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
TEKST = {".txt", ".srt", ".vtt", ".edl", ".fcpxml", ".html"}


# ---------------------------------------------------------------- registar projekata

def registar_path():
    return data_dir() / REGISTAR


def ucitaj_registar():
    p = registar_path()
    try:
        d = load_json(p) if p.exists() else {}
    except (ValueError, OSError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d["projekti"] = [x for x in d.get("projekti") or [] if isinstance(x, str)]
    d["mape"] = [x for x in d.get("mape") or [] if isinstance(x, str)]
    return d


def spremi_registar(d):
    registar_path().parent.mkdir(parents=True, exist_ok=True)
    save_json(registar_path(), d)


def _norm(p):
    try:
        return str(Path(p).resolve())
    except OSError:
        return str(Path(p).absolute())


def zapamti(putevi, vrsta):
    """Dodaj projekte ili mape u registar (bez duplikata). Vrati broj novih."""
    d = ucitaj_registar()
    lst = d[vrsta]
    have = {os.path.normcase(x) for x in lst}
    n = 0
    for p in putevi:
        s = _norm(p)
        if os.path.normcase(s) not in have:
            lst.append(s)
            have.add(os.path.normcase(s))
            n += 1
    if n:
        spremi_registar(d)
    return n


def zaboravi(putevi):
    d = ucitaj_registar()
    makni = {os.path.normcase(_norm(p)) for p in putevi}
    prije = len(d["projekti"]) + len(d["mape"])
    for k in ("projekti", "mape"):
        d[k] = [x for x in d[k] if os.path.normcase(x) not in makni]
    spremi_registar(d)
    return prije - len(d["projekti"]) - len(d["mape"])


def zapamti_projekt(proj):
    """prepare.py / sinkro.py: novi projekt se sam pojavi na stranici. Nikad ne ruši alat koji ga zove."""
    try:
        zapamti([proj], "projekti")
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- traženje projekata

def je_projekt(d):
    d = Path(d)
    return (d / "project.json").is_file() or (d / "sinkro.json").is_file()


def _trazi(mapa, dubina, out):
    if len(out) >= NAJVISE_PROJEKATA:
        return
    try:
        if je_projekt(mapa):
            out.append(mapa)
            return
        if dubina <= 0:
            return
        djeca = sorted((c for c in mapa.iterdir() if c.is_dir()), key=lambda c: natural_key(c.name))
    except OSError:
        return
    for c in djeca:
        if c.name.startswith((".", "_")) or c.name.lower() in PRESKOCI:
            continue
        _trazi(c, dubina - 1, out)


def nadi_projekte(reg=None):
    """Svi projekti: zapamćeni projekti + projekti u zapamćenim mapama. [(id, Path)] bez duplikata."""
    reg = reg or ucitaj_registar()
    found = []
    for p in reg["projekti"]:
        if je_projekt(p):
            found.append(Path(p))
    for m in reg["mape"]:
        if Path(m).is_dir():
            _trazi(Path(m), DUBINA, found)
    out, seen = [], set()
    for p in found:
        key = os.path.normcase(_norm(p))
        if key in seen:
            continue
        seen.add(key)
        out.append((proj_id(p), Path(_norm(p))))
    return out


def proj_id(p):
    return hashlib.sha1(os.path.normcase(_norm(p)).encode("utf-8")).hexdigest()[:10]


# ---------------------------------------------------------------- podaci o projektu

def _json(p):
    try:
        return load_json(p) if Path(p).is_file() else None
    except (ValueError, OSError):
        return None


def _mtime(p):
    try:
        return Path(p).stat().st_mtime
    except OSError:
        return 0.0


def _rel(proj, p):
    return Path(p).relative_to(proj).as_posix()


def _vrijeme(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts)) if ts else ""


def verzije(proj):
    """[{v, datoteka, naziv, datum, trajanje, brzi}] od najnovije, samo one kojima video postoji."""
    import verzije as V
    meta = V.load_meta(proj)
    nums = set(V.found_versions(proj))
    for f in proj.glob("reel_v*.mp4"):
        m = re.match(r"reel_v(\d+)", f.stem)
        if m:
            nums.add(int(m.group(1)))
    out = []
    for v in sorted(nums, reverse=True):
        f = V.video_file(proj, v)
        if not f:
            continue
        info = meta["verzije"].get(str(v), {})
        out.append({"v": v, "datoteka": Path(f).as_posix(), "naziv": info.get("naziv") or "",
                    "datum": info.get("datum") or _vrijeme(_mtime(proj / f)),
                    "trajanje": info.get("trajanje"), "brzi": bool(info.get("brzi_pregled")) or "_pregled" in f,
                    "gledano": meta.get("gledano") == v})
    return out


def tekstovi_objave(proj):
    """{id videa: {mreze: [{mreza, ime, naslov, tekst, znakova, najvise, hashtagova}], fali, greske, upozorenja}}
    iz objava.json (tekstove piše Claude; ovdje samo složeni gotovi tekst kao u <video>.objava.txt)."""
    import objava as O
    try:
        d = O.ucitaj(proj)
    except O.Greska:
        return {}
    if not d.get("videi"):
        return {}
    _, serija = O.nadi_seriju(O.ucitaj_serije(), d.get("serija"))
    out = {}
    for vid, e in d["videi"].items():
        if not isinstance(e, dict) or not e.get("video"):
            continue
        mreze = []
        for m in e.get("mreze_popis") or []:
            n = (e.get("mreze") or {}).get(m) or {}
            if m not in O.IME_MREZE or not (n.get("opis") or "").strip():
                continue
            try:
                naslov, full, tags = O.slozi(e, m, serija)
            except Exception:  # noqa: BLE001 — ručno pokvaren unos ne smije srušiti stranicu
                continue
            ime = O.IME_MREZE[m]
            if m == "youtube" and e.get("format") != "16:9" and float(e.get("trajanje") or 0) <= O.SHORTS_MAX:
                ime = "YouTube Shorts"
            mreze.append({"mreza": m, "ime": ime, "naslov": naslov or "", "tekst": full,
                          "znakova": len(full), "najvise": O.MAX_OPIS.get(m), "hashtagova": len(tags)})
        try:
            fali, gr, up = O.provjeri(e, serija) if mreze else ([], [], [])
        except Exception:  # noqa: BLE001
            fali, gr, up = [], [], []
        fali = [f"{O.IME_MREZE.get(f.split('.')[0], f)}: " + ("još nema naslova" if f.endswith(".naslov") else
                "još nema teksta") for f in fali]
        out[str(vid)] = {"video": Path(e["video"]).as_posix(), "mreze": mreze, "fali": fali, "greske": gr,
                         "upozorenja": up}
    return out


def naslovne_videa(proj, rel):
    """Naslovne sličice uz video (naslovna.py): [{datoteka, oblik, za}] (9x16 prva)."""
    out = []
    if not rel:
        return out
    stem = Path(rel).with_suffix("").as_posix()
    for suf, oblik, za in (("9x16", "9:16", "Instagram, TikTok, Shorts"), ("16x9", "16:9", "YouTube")):
        f = f"{stem}.naslovna_{suf}.jpg"
        if (Path(proj) / f).is_file():
            out.append({"datoteka": f, "oblik": oblik, "za": za})
    return out


def isjecci(proj, tekstovi=None):
    d = _json(proj / "isjecci.json") or {}
    if tekstovi is None:
        tekstovi = tekstovi_objave(proj) if (proj / "objava.json").is_file() else {}
    out = []
    for c in d.get("isjecci") or []:
        if not isinstance(c, dict) or "od" not in c or "do" not in c:
            continue
        r = c.get("render") or {}
        f = r.get("datoteka")
        video = Path(f).as_posix() if f and (proj / f).is_file() else ""
        tekst = c.get("tekst") or ""
        cid = str(c.get("id", ""))
        tx = tekstovi.get(cid)
        if tx and video and tx["video"] != video:   # tekstovi su za stariji render istog isječka
            tx = dict(tx, stari=True)
        status = c.get("status") or "prijedlog"
        out.append({
            "id": cid, "od": float(c["od"]), "do": float(c["do"]),
            "trajanje": c.get("trajanje"), "ocjena": c.get("ocjena"), "razlog": c.get("razlog") or "",
            "naslov": c.get("naslov") or "", "hook": c.get("hook") or "", "status": status,
            "vrsta": c.get("vrsta") or "", "napomena": c.get("napomena_marka") or "",
            "vraceno": bool(c.get("vraceno")) and status == "prijedlog",
            "tekst": tekst[:400] + ("…" if len(tekst) > 400 else ""),
            "video": video, "brzi": bool(r.get("brzo")) if video else False,
            "naslovne": naslovne_videa(proj, video),
            "objava": tx,
        })
    return out


def _koraci(proj, pj, sk):
    return {
        "priprema": (proj / "source.mp4").is_file(),
        "sinkro": sk is not None,
        "transkript": (proj / "transcript.json").is_file(),
        "govornici": (proj / "govornici.json").is_file(),
        "analiza": (proj / "analiza.json").is_file(),
        "plan": (proj / "edit.json").is_file(),
        "render": any(proj.glob("reel_v*.mp4")),
        "isjecci": (proj / "isjecci.json").is_file(),
        "objava": (proj / "objava.json").is_file(),
        "davinci": any(proj.glob("*.fcpxml")),
    }


def sazetak(pid, proj):
    """Kartica projekta na početnoj stranici."""
    proj = Path(proj)
    pj = _json(proj / "project.json") or {}
    sk = _json(proj / "sinkro.json")
    edit = _json(proj / "edit.json") or {}
    cs = isjecci(proj, tekstovi={})
    vs = verzije(proj)
    kljucne = ["project.json", "sinkro.json", "transcript.json", "analiza.json", "edit.json", "isjecci.json",
               "objava.json"]
    izm = max([_mtime(proj / k) for k in kljucne] + [_mtime(proj / v["datoteka"]) for v in vs] + [0.0])
    traj = pj.get("duration")
    if traj is None and sk:
        traj = sk.get("trajanje")
    return {
        "id": pid, "naziv": proj.name, "put": str(proj), "format": pj.get("format") or edit.get("format") or "",
        "trajanje": traj, "izmijenjeno": _vrijeme(izm), "izmijenjeno_ts": izm,
        "vrsta": "epizoda" if sk else "reel",
        "hook": edit.get("hook") or "", "stil": edit.get("stil") or "",
        "verzija": vs[0]["v"] if vs else None, "verzija_trajanje": vs[0]["trajanje"] if vs else None,
        "isjecci": {"ukupno": len(cs), "odobreno": sum(c["status"] == "odobren" for c in cs),
                    "odbaceno": sum(c["status"] == "odbacen" for c in cs)},
        "koraci": _koraci(proj, pj, sk),
        "slicica": bool(slicica_izvor(proj)),
    }


def _velicina(p):
    try:
        return Path(p).stat().st_size
    except OSError:
        return 0


def detalji(pid, proj):
    """Sve za stranicu projekta."""
    proj = Path(proj)
    s = sazetak(pid, proj)
    pj = _json(proj / "project.json") or {}
    sk = _json(proj / "sinkro.json")
    an = _json(proj / "analiza.json") or {}

    videi = []
    vs = verzije(proj)
    for v in vs:
        naslov = f"v{v['v']}" + (f" · {v['naziv']}" if v["naziv"] else "")
        videi.append({"datoteka": v["datoteka"], "naslov": naslov, "vrsta": "verzija", "v": v["v"],
                      "datum": v["datum"], "trajanje": v["trajanje"], "brzi": v["brzi"], "gledano": v["gledano"]})
    cs = isjecci(proj)
    for c in cs:
        if c["video"]:
            videi.append({"datoteka": c["video"], "naslov": f"{c['id']} · {c['naslov'] or c['hook'] or 'isječak'}",
                          "vrsta": "isjecak", "id": c["id"], "trajanje": c["trajanje"]})
    if (proj / "source.mp4").is_file():
        videi.append({"datoteka": "source.mp4", "naslov": "Izvorna snimka", "vrsta": "izvor",
                      "trajanje": pj.get("duration") or an.get("trajanje")})
    uzeto = {v["datoteka"] for v in videi}
    for f in sorted(proj.glob("*.mp4"), key=lambda f: natural_key(f.name)):
        r = _rel(proj, f)
        if r not in uzeto and not f.name.startswith("_"):
            videi.append({"datoteka": r, "naslov": f.stem, "vrsta": "ostalo"})

    snimke = []
    for c in pj.get("clips") or []:
        f = c.get("file") or ""
        snimke.append({"ime": Path(f).name, "put": f, "trajanje": c.get("dur"), "postoji": Path(f).is_file(),
                       "w": c.get("w"), "h": c.get("h")})
    for e in (sk or {}).get("izvori") or []:
        f = e.get("datoteka") or ""
        snimke.append({"ime": e.get("ime") or Path(f).name, "put": f, "trajanje": e.get("trajanje"),
                       "postoji": Path(f).is_file(), "glavni": bool(e.get("glavni")),
                       "vrsta": e.get("vrsta") or ""})

    slike, datoteke = [], []
    for f in sorted(proj.iterdir(), key=lambda f: natural_key(f.name)):
        if not f.is_file() or f.name.startswith(("_", ".")):
            continue
        ext = f.suffix.lower()
        if ext in SLIKA:
            slike.append({"datoteka": f.name, "velicina": _velicina(f)})
        elif ext in TEKST or f.name in ("analiza.txt", "isjecci.txt", "objava.txt", "transcript.txt"):
            datoteke.append({"datoteka": f.name, "velicina": _velicina(f)})
    for sub in ("isjecci",):
        d = proj / sub
        if d.is_dir():
            for f in sorted(d.iterdir(), key=lambda f: natural_key(f.name)):
                if f.is_file() and f.suffix.lower() in SLIKA:
                    slike.append({"datoteka": _rel(proj, f), "velicina": _velicina(f)})
                elif f.is_file() and f.suffix.lower() in TEKST:
                    datoteke.append({"datoteka": _rel(proj, f), "velicina": _velicina(f)})

    trenuci = [m for m in an.get("trenuci") or [] if isinstance(m, dict) and "od" in m]
    trenuci.sort(key=lambda m: (-(m.get("ocjena") or 0), m.get("od", 0)))
    s.update({
        "videi": videi, "snimke": snimke, "slike": slike, "datoteke": datoteke,
        "isjecci_popis": cs,
        "trenuci": trenuci[:30],
        "teme": [t for t in an.get("teme") or [] if isinstance(t, dict) and "od" in t],
        "karta": (proj / "pregled.html").is_file(),
        "epizoda": epizoda(proj),
    })
    return s


# ---------------------------------------------------------------- sličica i valni oblik

def slicica_izvor(proj):
    """Naslovna ako postoji (najnovija), inače None (sličica se izvadi iz videa)."""
    proj = Path(proj)
    nasl = sorted(proj.glob("*.naslovna_9x16.jpg"), key=_mtime) or sorted(proj.glob("*.naslovna_16x9.jpg"), key=_mtime)
    if nasl:
        return nasl[-1]
    for name in ("source.mp4",):
        if (proj / name).is_file():
            return proj / name
    vs = sorted(proj.glob("reel_v*.mp4"), key=_mtime)
    return vs[-1] if vs else None


def slicica(proj):
    """JPEG (bytes) za karticu projekta: naslovna ili kadar iz trećine videa, širine 360 px; predmemorija u _tmp."""
    proj = Path(proj)
    src = slicica_izvor(proj)
    if src is None:
        return None
    if src.suffix.lower() == ".jpg":
        return src.read_bytes()
    cache = proj / "_tmp" / "stranica" / "slicica.jpg"
    key = proj / "_tmp" / "stranica" / "slicica.kljuc"
    k = f"{src.name}|{_velicina(src)}|{_mtime(src)}"
    if cache.is_file() and key.is_file() and key.read_text(encoding="utf-8") == k:
        return cache.read_bytes()
    cache.parent.mkdir(parents=True, exist_ok=True)
    dur = _trajanje(src)
    t = max(0.0, min(dur / 3, dur - 0.1)) if dur else 0.0
    cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(src),
           "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(cache)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not cache.is_file():
        return None
    key.write_text(k, encoding="utf-8")
    return cache.read_bytes()


def _trajanje(path):
    from common import ffprobe
    r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def valni_oblik(proj, rel):
    """{trajanje, korak, v (0–100 po stupcu), tisine [{od, do, trajanje}], izvor_tisina} za video ili zvuk u
    projektu. Za source.mp4 tišine iz analiza.json (iste kao u karti videa), inače izmjerene ovdje.
    Predmemorija: _tmp/stranica/<ime>.valni.json (ključ: veličina + vrijeme izmjene)."""
    import numpy as np
    import analyze as A
    import pregled as P
    proj = Path(proj)
    iz = izvor_epizode(proj, rel)
    f = iz[2] if iz else siguran_put(proj, rel)
    if f is None or (not iz and f.suffix.lower() not in VIDEO | ZVUK):
        return None
    cache = proj / "_tmp" / "stranica" / (re.sub(r"[^\w.-]+", "_", rel) + (f"_{f.name}" if iz else "") + ".valni.json")
    an_p = proj / "analiza.json"
    k = f"{_velicina(f)}|{_mtime(f)}|{_mtime(an_p) if rel == 'source.mp4' else 0}"
    c = _json(cache)
    if c and c.get("kljuc") == k:
        return c["podaci"]
    samples = A.decode_audio(f, A.SR)
    if samples is None or len(samples) == 0:
        d = {"trajanje": _trajanje(f), "korak": 0, "v": [], "tisine": [], "izvor_tisina": "nema zvuka"}
    else:
        db = A.window_db(samples, A.SR, A.WIN)
        dur = len(samples) / A.SR
        env = P.envelope(db, A.WIN, dur, najvise=TOCAKA_NAJVISE)   # 10 stupaca/s i za dugu epizodu (uvećani dio)
        an = _json(an_p) if rel == "source.mp4" else None
        if an and an.get("tisine") is not None:
            tis, izvor = an["tisine"], "analiza.json"
        else:
            tis = A.find_silences(db, A.silence_threshold(db)[0], MIN_TISINA, A.WIN) if len(db) else []
            izvor = "izmjereno"
        d = {"trajanje": round(dur, 3), "korak": env["korak"], "v": env["v"],
             "tisine": [{"od": float(t["od"]), "do": float(t["do"]),
                         "trajanje": round(float(t["do"]) - float(t["od"]), 2)} for t in tis],
             "izvor_tisina": izvor}
        if not np.isfinite(d["trajanje"]):
            d["trajanje"] = 0
    cache.parent.mkdir(parents=True, exist_ok=True)
    save_json(cache, {"kljuc": k, "podaci": d})
    return d


def izvor_epizode(proj, rel):
    """'izvor:N' → (N, zapis iz sinkro.json, Path) za kameru ili zasebni zvuk epizode, inače None.
    Stranica smije pustiti samo datoteke koje su upisane u sinkro.json tog projekta (Markove originalne snimke)."""
    m = re.fullmatch(r"izvor:(\d{1,3})", rel or "")
    if not m:
        return None
    sk = _json(Path(proj) / "sinkro.json") or {}
    izv = [e for e in sk.get("izvori") or [] if isinstance(e, dict)]
    n = int(m.group(1))
    if n >= len(izv) or not izv[n].get("datoteka"):
        return None
    f = Path(izv[n]["datoteka"])
    return (n, izv[n], f) if f.is_file() else None


def datoteka_za(proj, rel):
    """Datoteka u projektu (siguran_put) ili izvor epizode ('izvor:N')."""
    iz = izvor_epizode(proj, rel)
    return iz[2] if iz else siguran_put(proj, rel)


# ---------------------------------------------------------------- epizoda (sinkro.json) i trake na valnom obliku

ULOGE = {"krupni": "krupni kadar", "siroki": "široki kadar", "bez_lica": "bez lica", "crno": "crno"}


def _govornici(proj):
    """([{id, ime, boja}], [{od, do, g}]) iz govornici.json (vrijeme source.mp4)."""
    g = _json(Path(proj) / "govornici.json") or {}
    imena = {}
    for x in g.get("govornici") or []:
        if isinstance(x, dict) and x.get("id"):
            imena[str(x["id"])] = x.get("ime") or ""
    seg = []
    for s in g.get("odsjecci") or []:
        try:
            a, b, gid = float(s["od"]), float(s["do"]), str(s["govornik"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            seg.append({"od": a, "do": b, "g": gid})
            imena.setdefault(gid, "")
    seg.sort(key=lambda s: s["od"])
    ids = sorted(imena, key=natural_key)
    return [{"id": i, "ime": imena[i], "boja": k} for k, i in enumerate(ids)], seg


def _pjesme(proj):
    import nastupi as N
    try:
        d = N.load(proj)
    except (ValueError, OSError):
        return []
    out = []
    for k, n in enumerate(N.active(d)):
        try:
            a, b = float(n["od"]), float(n["do"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"od": a, "do": b, "id": str(n.get("id") or f"P{k + 1}"), "naziv": n.get("naziv") or ""})
    return out


def epizoda(proj):
    """None ili {pocetak, glavni, izvori: [{n, ime, vrsta, glavni, uloga, opis, govornik, pomak, sigurnost,
    od, do (vrijeme epizode = source.mp4), trajanje, postoji, pusti, w, h}]} za projekt iz sinkro.py."""
    proj = Path(proj)
    sk = _json(proj / "sinkro.json")
    if not sk:
        return None
    rz = _json(proj / "rezija.json") or {}
    try:
        poc = float(rz.get("pocetak") or 0.0)
    except (TypeError, ValueError):
        poc = 0.0
    uloge = {str(r.get("ime")): r for r in rz.get("kamere") or [] if isinstance(r, dict)}
    gov, _ = _govornici(proj)
    imena = {g["id"]: g["ime"] for g in gov}
    out = []
    for n, e in enumerate(x for x in sk.get("izvori") or [] if isinstance(x, dict)):
        f = Path(e.get("datoteka") or "")
        ime = e.get("ime") or f.name
        r = uloge.get(ime) or {}
        uloga = r.get("uloga") or ""
        gid = r.get("govornik")
        if e.get("vrsta") == "zvuk":
            opis = "zasebni zvuk"
        else:
            opis = ULOGE.get(uloga, "kamera")
            if uloga == "krupni" and gid:
                opis += " · " + (imena.get(gid) or gid)
        if e.get("glavni"):
            opis += " · glavni zvuk"
        pronaden = e.get("pronaden", True)
        try:
            od, do = float(e.get("od", 0.0)) - poc, float(e.get("do", e.get("trajanje") or 0.0)) - poc
        except (TypeError, ValueError):
            od = do = None
        postoji = f.is_file()
        out.append({
            "n": n, "ime": ime, "put": str(f), "vrsta": e.get("vrsta") or "", "glavni": bool(e.get("glavni")),
            "uloga": uloga, "govornik": gid, "opis": opis, "pronaden": bool(pronaden),
            "pomak": e.get("pomak"), "sigurnost": e.get("sigurnost") or "", "rucno": bool(e.get("rucno")),
            "od": round(od, 3) if pronaden and od is not None else None,
            "do": round(do, 3) if pronaden and do is not None else None,
            "trajanje": e.get("trajanje"), "postoji": postoji,
            "pusti": postoji and f.suffix.lower() in VIDEO | ZVUK,
            "w": e.get("w"), "h": e.get("h"),
        })
    return {"pocetak": poc, "glavni": sk.get("glavni") or "", "izvori": out}


def _segmenti_verzije(proj, v):
    """Dijelovi gotovog videa reel_vN: [(f_od, f_do, ep_od, nagib)] — u videu od f_od do f_do je izvorna
    snimka od ep_od (nagib = s snimke po s videa, tj. brzina) — i [(od, do, vrsta)] špica. None ako ne ide."""
    import render
    import spica
    import verzije as V
    p = V.found_versions(proj).get(v)
    if not p or not (proj / "transcript.json").is_file() or not (proj / "project.json").is_file():
        return None
    edit = load_json(p)
    pj = load_json(proj / "project.json")
    words = load_json(proj / "transcript.json")["words"]
    st = render.resolve_style(edit)
    cuts, kept, total = render.build_cuts(words, edit, st, pj["fps"], pj["duration"])
    speed = float(edit.get("brzina") or 1.0)
    sp_r = None
    if spica.aktivna(edit):
        sp_r = spica.raspored(edit, cuts, speed, pj["fps"], total / speed,
                              render.out_words(words, kept, cuts, set()))
    seg = []
    for c in cuts:
        m0, m1 = c["o"] / speed, (c["o"] + c["b"] - c["a"]) / speed     # vrijeme glavnog videa
        dijelovi = [(m0, m1)]
        if sp_r and sp_r["uvod"] and m0 < sp_r["at"] < m1:
            dijelovi = [(m0, sp_r["at"]), (sp_r["at"], m1)]
        for x0, x1 in dijelovi:
            ep0 = c["a"] + (x0 - m0) * speed
            f0 = spica.u_konacno(x0, sp_r) if sp_r else x0
            seg.append((f0, f0 + (x1 - x0), ep0, speed))
    spice = []
    if sp_r:
        if sp_r["uvod"]:
            spice.append((sp_r["at"], sp_r["at"] + sp_r["uvod"], "uvodna špica"))
        if sp_r["odjava"]:
            spice.append((sp_r["glavni"] + sp_r["uvod"], sp_r["ukupno"], "odjavna špica"))
    return seg, spice, edit


def _mapiraj(intervali, seg):
    """Intervali u vremenu epizode → komadi u vremenu datoteke (jedan interval može postati više komada)."""
    out = []
    for x in intervali:
        a, b = x["od"], x["do"]
        for f0, f1, e0, k in seg:
            e1 = e0 + (f1 - f0) * k
            lo, hi = max(a, e0), min(b, e1)
            if hi - lo > 1e-3:
                out.append(dict(x, od=round(f0 + (lo - e0) / k, 3), do=round(f0 + (hi - e0) / k, 3)))
    out.sort(key=lambda x: x["od"])
    return out


def trake(proj, rel):
    """Trake ispod valnog oblika za video `rel`, u vremenu TE datoteke:
    {vrijeme: izvor|verzija|kamera|nema, govornici, govori [{od, do, g}], kadrovi [{od, do, kamera, n, uloga,
    zasto}], pjesme [{od, do, id, naziv}], teme [{od, do, naslov, vrsta}], segmenti [[f_od, f_do, ep_od, nagib]]}.
    segmenti preslikavaju vrijeme datoteke u vrijeme epizode (source.mp4), za „isti trenutak u drugoj kameri".
    Isječci (isjecci/…) nemaju traka: imaju svoje kartice."""
    proj = Path(proj)
    gov, govori = _govornici(proj)
    prazno = {"vrijeme": "nema", "govornici": gov, "govori": [], "kadrovi": [], "pjesme": [], "teme": [],
              "segmenti": [], "napomena": ""}
    f = datoteka_za(proj, rel)
    if f is None:
        return None
    rz = _json(proj / "rezija.json") or {}
    ep = epizoda(proj)
    br = {i["ime"]: i["n"] for i in (ep or {}).get("izvori") or []}
    kadrovi = []
    for k in rz.get("kadrovi") or []:
        try:
            a, b = float(k["od"]), float(k["do"])
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            kadrovi.append({"od": a, "do": b, "kamera": k.get("kamera"), "n": br.get(k.get("kamera")),
                            "uloga": k.get("uloga") or "", "zasto": k.get("zasto") or ""})
    pjesme = _pjesme(proj)
    an = _json(proj / "analiza.json") or {}
    teme = []
    for t in an.get("teme") or []:
        try:
            teme.append({"od": float(t["od"]), "do": float(t["do"]), "naslov": t.get("naslov") or "Tema",
                         "vrsta": "tema"})
        except (KeyError, TypeError, ValueError):
            continue
    dur = None
    iz = izvor_epizode(proj, rel)
    if rel == "source.mp4":
        seg, vrijeme = None, "izvor"
    elif iz:
        _, e, _ = iz
        if not e.get("pronaden", True):
            return dict(prazno, napomena="ovaj izvor nije sinkroniziran (sinkro.py ga nije našao)")
        poc = float(rz.get("pocetak") or 0.0)
        brz = float(e.get("brzina") or 1.0)
        dur = float(e.get("trajanje") or 0.0)
        # t_datoteke = (t_ep + pocetak − pomak) × brzina
        seg, vrijeme = [(0.0, dur, float(e.get("pomak") or 0.0) - poc, 1.0 / brz)], "kamera"
    else:
        m = re.fullmatch(r"reel_v(\d+)(?:_pregled)?\.mp4", rel)
        if not m:
            return prazno
        try:
            r = _segmenti_verzije(proj, int(m.group(1)))
        except Exception as e:  # noqa: BLE001 — pokvaren edit ne smije srušiti stranicu
            return dict(prazno, napomena=f"vremena verzije nisu izračunata: {e}")
        if r is None:
            return dict(prazno, napomena="za ovu verziju nema verzije/edit_vN.json ili transkripta")
        seg, spice, edit = r
        vrijeme = "verzija"
        try:   # poglavlja točno kao za YouTube (teme + pjesme + špice), već u vremenu gotovog videa
            import epizoda as EP
            ch, final, _ = EP.poglavlja_za(proj, edit)
        except Exception:  # noqa: BLE001
            ch, final = [], None
        if ch:
            teme = [{"od": c["od"], "do": (ch[i + 1]["od"] if i + 1 < len(ch) else final), "naslov": c["naslov"],
                     "vrsta": c.get("vrsta") or "tema"} for i, c in enumerate(ch)]
        else:
            teme = _mapiraj(teme, seg) + [{"od": a, "do": b, "naslov": t, "vrsta": "spica"} for a, b, t in spice]
            teme.sort(key=lambda x: x["od"])
        pjesme = _mapiraj(pjesme, seg)     # pjesma se ne reže iznutra: ostane jedan komad
    if seg is not None:
        govori, kadrovi = _mapiraj(govori, seg), _mapiraj(kadrovi, seg)
        if vrijeme == "kamera":
            pjesme, teme = _mapiraj(pjesme, seg), _mapiraj(teme, seg)
    else:
        seg = [(0.0, float((_json(proj / "project.json") or {}).get("duration") or 0.0) or 1e9, 0.0, 1.0)]
    if dur:
        clip = lambda xs: [x for x in xs if x["do"] > 0 and x["od"] < dur]  # noqa: E731
        govori, kadrovi, pjesme, teme = clip(govori), clip(kadrovi), clip(pjesme), clip(teme)
    return {"vrijeme": vrijeme, "govornici": gov, "govori": govori, "kadrovi": kadrovi, "pjesme": pjesme,
            "teme": teme, "segmenti": [[round(a, 3), round(b, 3), round(c, 3), d] for a, b, c, d in seg],
            "napomena": ""}


def siguran_put(proj, rel):
    """Datoteka unutar mape projekta (bez ../, bez apsolutnih putova, bez skrivenih mapa), inače None."""
    if not rel or "\\" in rel or rel.startswith("/") or ":" in rel:
        return None
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    base = Path(proj).resolve()
    f = (base / Path(*parts)).resolve()
    try:
        f.relative_to(base)
    except ValueError:
        return None
    return f if f.is_file() else None


# ---------------------------------------------------------------- poslužitelj

class Shofe(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return   # preglednik je prekinuo vezu (premotavanje, zatvorena kartica): nije greška
        super().handle_error(request, client_address)

    daemon_threads = True
    # Linux/macOS: ponovno pokretanje odmah na istom portu (TIME_WAIT); na Windowsu SO_REUSEADDR bi dopustio
    # dva poslužitelja na istom portu, a tamo TIME_WAIT ionako ne smeta
    allow_reuse_address = os.name != "nt"

    def __init__(self, addr):
        super().__init__(addr, Rukovatelj)
        self.projekti = {}
        self.lock = threading.Lock()
        self.pisanje = threading.Lock()   # jedno pisanje u isjecci.json u isto vrijeme
        import poslovi
        self.poslovi = poslovi.Poslovi()   # render / brzi pregled / isječci sa stranice (M6.1c2)
        self.osvjezi()

    def osvjezi(self):
        with self.lock:
            self.projekti = dict(nadi_projekte())
        return self.projekti

    def projekt(self, pid):
        p = self.projekti.get(pid)
        if p is None:
            p = self.osvjezi().get(pid)
        return p


class Rukovatelj(BaseHTTPRequestHandler):
    server_version = "Shofe"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):   # tiho (Claude čita samo što ispiše pokretanje)
        pass

    # --- sigurnost
    def _host_ok(self):
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _odbij(self, code, poruka):
        self._posalji(code, poruka.encode("utf-8"), "text/plain; charset=utf-8")

    # --- odgovori
    def _posalji(self, code, body, vrsta, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", vrsta)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, code=200):
        self._posalji(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass   # preglednik je prekinuo (npr. premotavanje videa)

    def _get(self):
        if not self._host_ok():
            return self._odbij(403, "Shofe stranica radi samo na http://127.0.0.1")
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        if not parts:
            return self._posalji(200, STRANICA.replace("__VERZIJA__", html.escape(version())).encode("utf-8"),
                                 "text/html; charset=utf-8",
                                 {"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                                  "media-src 'self'; style-src 'self' 'unsafe-inline'; "
                                  "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
        if parts == ["api", "ping"]:
            return self._json({"shofe": version(), "pid": os.getpid()})
        if parts == ["api", "projekti"]:
            ps = self.server.osvjezi()
            lst = [sazetak(pid, p) for pid, p in ps.items()]
            lst.sort(key=lambda s: -s["izmijenjeno_ts"])
            reg = ucitaj_registar()
            return self._json({"shofe": version(), "projekti": lst, "mape": reg["mape"]})
        if parts == ["api", "naredbe"]:
            return self._naredbe((q.get("p") or [""])[0])
        if parts == ["api", "posao"]:
            return self._json({"posao": self.server.poslovi.stanje()})
        if len(parts) >= 2 and parts[0] in ("api", "slicica", "f", "izvor"):
            pid = parts[2] if parts[0] == "api" and len(parts) >= 3 else parts[1]
            proj = self.server.projekt(pid)
            if proj is None:
                return self._odbij(404, "nema tog projekta")
            if parts[0] == "slicica":
                b = slicica(proj)
                if b is None:
                    return self._odbij(404, "nema sličice")
                return self._posalji(200, b, "image/jpeg")
            if parts[0] == "f":
                return self._datoteka(proj, "/".join(parts[2:]))
            if parts[0] == "izvor":   # /izvor/<pid>/<n>[/ime]: kamera ili zvuk iz sinkro.json (samo za gledanje)
                iz = izvor_epizode(proj, f"izvor:{parts[2]}") if len(parts) >= 3 else None
                if iz is None or iz[2].suffix.lower() not in VIDEO | ZVUK:
                    return self._odbij(404, "nema te snimke")
                return self._datoteka(proj, None, iz[2])
            if parts[1] == "projekt" and len(parts) == 3:
                import poslovi
                d = detalji(pid, proj)
                d["radnje"] = poslovi.mogucnosti(proj)
                return self._json(d)
            if parts[1] == "trake" and len(parts) == 3:
                d = trake(proj, (q.get("f") or [""])[0])
                if d is None:
                    return self._odbij(404, "nema te datoteke")
                return self._json(d)
            if parts[1] == "valni" and len(parts) == 3:
                d = valni_oblik(proj, (q.get("f") or [""])[0])
                if d is None:
                    return self._odbij(404, "nema te datoteke")
                return self._json(d)
        return self._odbij(404, "nema te stranice")

    def _datoteka(self, proj, rel, f=None):
        f = f or siguran_put(proj, rel)
        if f is None or f.suffix.lower() not in VRSTE:
            return self._odbij(404, "nema te datoteke")
        size = f.stat().st_size
        vrsta = VRSTE[f.suffix.lower()]
        rng = self.headers.get("Range")
        start, end, code = 0, size - 1, 200
        if rng:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
            if not m or (m.group(1) == "" and m.group(2) == ""):
                return self._raspon_greska(size)
            if m.group(1) == "":            # zadnjih N bajtova
                n = int(m.group(2))
                start, end = max(0, size - n), size - 1
            else:
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            if start >= size or start > end:
                return self._raspon_greska(size)
            code = 206
        length = end - start + 1 if size else 0
        self.send_response(code)
        self.send_header("Content-Type", vrsta)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if f.suffix.lower() == ".html":   # karta videa (pregled.html) smije svoj inline JS, ništa izvana
            self.send_header("Content-Security-Policy", "default-src 'self'; media-src 'self'; img-src 'self' data:; "
                             "style-src 'self' 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        if self.command == "HEAD" or not length:
            return
        with open(f, "rb") as fh:
            fh.seek(start)
            left = length
            while left > 0:
                b = fh.read(min(KOMAD, left))
                if not b:
                    break
                self.wfile.write(b)
                left -= len(b)

    def _raspon_greska(self, size):
        self._posalji(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})

    def do_POST(self):
        try:
            self._post()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _post(self):
        if not self._host_ok():
            return self._odbij(403, "Shofe stranica radi samo na http://127.0.0.1")
        if self.headers.get("X-Shofe") != "1":   # druge stranice ne mogu poslati ovo zaglavlje bez CORS-a
            return self._odbij(403, "nedostaje X-Shofe")
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1 << 20:
            return self._odbij(413, "prevelik zahtjev")
        body = self.rfile.read(n) if n else b""
        path = urllib.parse.urlsplit(self.path).path
        parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
        if len(parts) == 3 and parts[:2] == ["api", "isjecak"]:
            return self._isjecak(parts[2], body)
        if parts == ["api", "naredba"]:
            return self._nova_naredba(body)
        if len(parts) == 4 and parts[:2] == ["api", "naredba"] and parts[3] == "povuci":
            return self._povuci_naredbu(parts[2], body)
        if parts == ["api", "posao"]:
            return self._novi_posao(body)
        if len(parts) == 4 and parts[:2] == ["api", "posao"] and parts[3] in ("zaustavi", "makni"):
            return self._posao_radnja(parts[2], parts[3])
        if path == "/api/zaustavi":
            self._json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if path == "/api/osvjezi":
            return self._json({"ok": True, "projekata": len(self.server.osvjezi())})
        return self._odbij(404, "nema te naredbe")


    def _isjecak(self, pid, body):
        """Odobri / odbaci / vrati isječke: {"ids": ["K1"], "radnja": "odobri", "napomena": "…"} (napomena po želji)."""
        import isjecci as I
        import sadrzaj
        proj = self.server.projekt(pid)
        if proj is None:
            return self._odbij(404, "nema tog projekta")
        try:
            d = json.loads(body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        ids, radnja, napomena = d.get("ids"), d.get("radnja"), d.get("napomena")
        if isinstance(ids, str):
            ids = [ids]
        if (not isinstance(ids, list) or not ids or not all(isinstance(x, str) and re.fullmatch(r"[\w-]{1,20}", x)
                                                            for x in ids)
                or radnja not in I.RADNJE or (napomena is not None and not isinstance(napomena, str))):
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        with self.server.pisanje:
            try:
                _, cs = I.oznaci(proj, ",".join(ids), radnja, napomena)
            except sadrzaj.Greska as e:
                return self._json({"ok": False, "greska": str(e)}, 409)
            except (OSError, ValueError) as e:
                return self._json({"ok": False, "greska": f"isjecci.json se ne može spremiti ({e})"}, 500)
        import poslovi
        return self._json({"ok": True, "promijenjeno": [c["id"] for c in cs], "isjecci": isjecci(Path(proj)),
                           "radnje": poslovi.mogucnosti(proj)})


    # --- naredbe sa stranice (M6.1c1): red čekanja koji Claude pročita (naredbe.py)
    def _naredbe_odgovor(self, pid):
        import naredbe as N
        if pid:
            proj = self.server.projekt(pid)
            if proj is None:
                return None
            ns = N.popis(proj, sve=True)
            ns = [n for n in ns if n["status"] != "gotovo"] + [n for n in ns if n["status"] == "gotovo"][-NAREDBI_GOTOVIH:]
        else:
            ns = N.popis(sve=True)
            ns = [n for n in ns if n["status"] != "gotovo"] + \
                 [n for n in ns if n["status"] == "gotovo" and not n.get("projekt")][-NAREDBI_GOTOVIH:]
        out = []
        for n in ns:
            n = dict(n)
            n["pid"] = proj_id(n["projekt"]) if n.get("projekt") else ""
            n["gledao"] = N.opis_konteksta(n)
            n.pop("projekt", None)   # puni put ne treba stranici
            out.append(n)
        otvorene = sum(n["status"] != "gotovo" for n in N.popis())
        return {"naredbe": out, "otvorene_sve": otvorene}

    def _naredbe(self, pid):
        d = self._naredbe_odgovor(pid)
        if d is None:
            return self._odbij(404, "nema tog projekta")
        return self._json(d)

    def _tijelo_json(self, body):
        try:
            d = json.loads(body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            return None
        return d if isinstance(d, dict) else None

    def _nova_naredba(self, body):
        """{"tekst": "…", "p": "<id projekta>" ili "", "kontekst": {video, vrijeme, isjecak}}"""
        import naredbe as N
        d = self._tijelo_json(body)
        if d is None or not isinstance(d.get("tekst"), str) or not isinstance(d.get("p", ""), str):
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        proj = None
        if d.get("p"):
            proj = self.server.projekt(d["p"])
            if proj is None:
                return self._json({"ok": False, "greska": "nema tog projekta"}, 404)
        try:
            n = N.dodaj(d["tekst"], proj, d.get("kontekst") if proj else None)
        except N.Greska as e:
            return self._json({"ok": False, "greska": str(e)}, 400 if "prazna" in str(e) or "preduga" in str(e) else 409)
        except OSError as e:
            return self._json({"ok": False, "greska": f"naredba se ne može spremiti ({e})"}, 500)
        return self._json({"ok": True, "id": n["id"], **self._naredbe_odgovor(d.get("p") or "")})

    # --- radnje bez Claudea (M6.1c2): render, brzi pregled, render odobrenih isječaka
    def _novi_posao(self, body):
        """{"p": "<id projekta>", "vrsta": "render" | "pregled" | "isjecci"}"""
        import poslovi
        d = self._tijelo_json(body)
        if d is None or not isinstance(d.get("p"), str) or d.get("vrsta") not in poslovi.VRSTE:
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        proj = self.server.projekt(d["p"])
        if proj is None:
            return self._json({"ok": False, "greska": "nema tog projekta"}, 404)
        try:
            st = self.server.poslovi.pokreni(proj, d["vrsta"], d["p"])
        except poslovi.Greska as e:
            return self._json({"ok": False, "greska": str(e), "posao": self.server.poslovi.stanje()}, e.kod)
        return self._json({"ok": True, "posao": st})

    def _posao_radnja(self, pid_posla, radnja):
        import poslovi
        if not re.fullmatch(r"P\d{1,20}", pid_posla):
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        try:
            if radnja == "zaustavi":
                st = self.server.poslovi.zaustavi(pid_posla)
            else:
                self.server.poslovi.makni(pid_posla)
                st = None
        except poslovi.Greska as e:
            return self._json({"ok": False, "greska": str(e), "posao": self.server.poslovi.stanje()}, e.kod)
        return self._json({"ok": True, "posao": st})

    def _povuci_naredbu(self, nid, body):
        import naredbe as N
        d = self._tijelo_json(body)
        if d is None or not N.ID_RE.fullmatch(nid) or not isinstance(d.get("p", ""), str):
            return self._json({"ok": False, "greska": "loš zahtjev"}, 400)
        proj = self.server.projekt(d["p"]) if d.get("p") else None
        if d.get("p") and proj is None:
            return self._json({"ok": False, "greska": "nema tog projekta"}, 404)
        try:
            N.povuci(nid, proj if proj is not None else None)
        except N.Greska as e:
            return self._json({"ok": False, "greska": str(e)}, 404 if str(e).startswith("nema naredbe") else 409)
        except OSError as e:
            return self._json({"ok": False, "greska": f"ne može se spremiti ({e})"}, 500)
        return self._json({"ok": True, **self._naredbe_odgovor(d.get("p") or "")})


def posluzi(port=PORT, ispis=True):
    """Pokreni poslužitelj (blokira). Ako je port zauzet, probaj sljedećih 10."""
    srv = None
    for p in range(port, port + 11):
        try:
            srv = Shofe((HOST, p))
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"GREŠKA: portovi {port}–{port + 10} su zauzeti")
    stanje_path().parent.mkdir(parents=True, exist_ok=True)
    save_json(stanje_path(), {"port": srv.server_address[1], "pid": os.getpid(), "shofe": version()})
    if ispis:
        print(f"Shofe stranica: http://{HOST}:{srv.server_address[1]}  ({len(srv.projekti)} projekata)", flush=True)
    try:
        srv.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        srv.poslovi.zaustavi_sve()   # render sa stranice ne ostaje raditi bez stranice
        srv.server_close()
        try:
            st = _json(stanje_path()) or {}
            if st.get("pid") == os.getpid():
                stanje_path().unlink()
        except OSError:
            pass
    return 0


# ---------------------------------------------------------------- pokretanje iz Claudea

def stanje_path():
    return data_dir() / "stranica.json"


def ping(port, timeout=1.0):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://{HOST}:{port}/api/ping"), timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
            return d if isinstance(d, dict) and "shofe" in d else None
    except Exception:  # noqa: BLE001 — OSError, prekinut odgovor (http.client.IncompleteRead), loš JSON
        return None


def _bez_proxyja():
    # urllib bi na računalu s proxyjem i 127.0.0.1 slao kroz proxy
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))


def radi():
    """(port, ping) ako stranica radi, inače None."""
    st = _json(stanje_path()) or {}
    for p in [st.get("port"), PORT]:
        if isinstance(p, int):
            d = ping(p)
            if d:
                return p, d
    return None


def zaustavi():
    r = radi()
    if not r:
        return False
    port = r[0]
    req = urllib.request.Request(f"http://{HOST}:{port}/api/zaustavi", data=b"", method="POST",
                                 headers={"X-Shofe": "1"})
    try:
        urllib.request.urlopen(req, timeout=2).read()
    except OSError:
        pass
    for _ in range(30):
        if not ping(port, 0.3):
            return True
        time.sleep(0.1)
    return True


def pokreni_u_pozadini(port=PORT):
    """Pokreni `stranica.py --posluzi` kao zaseban proces koji ostaje kad Claude završi. Vrati port."""
    log = data_dir() / "stranica.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).resolve()), "--posluzi", "--port", str(port)]
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                               | subprocess.CREATE_NO_WINDOW)
    else:
        kw["start_new_session"] = True
    with open(log, "a", encoding="utf-8") as lf:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf, close_fds=True,
                         cwd=str(Path(__file__).resolve().parent), **kw)
    for _ in range(100):   # do 10 s
        time.sleep(0.1)
        r = radi()
        if r:
            return r[0]
    return None


def main():
    _bez_proxyja()
    ap = argparse.ArgumentParser(description="Shofe lokalna stranica")
    ap.add_argument("mape", nargs="*", help="projekti ili mape s projektima (zapamte se)")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--posluzi", action="store_true", help="poslužitelj u ovom prozoru (blokira)")
    ap.add_argument("--zaustavi", action="store_true")
    ap.add_argument("--stanje", action="store_true")
    ap.add_argument("--zaboravi", nargs="+", metavar="MAPA")
    ap.add_argument("--bez-otvaranja", action="store_true", help="ne otvaraj preglednik")
    a = ap.parse_args()

    if a.zaboravi:
        n = zaboravi(a.zaboravi)
        print(f"Maknuto s popisa: {n} (datoteke nisu dirane)")
        return 0
    if a.zaustavi:
        print("Stranica zaustavljena." if zaustavi() else "Stranica nije radila.")
        return 0
    for m in a.mape:
        if not Path(m).is_dir():
            raise SystemExit(f"GREŠKA: nema mape {m}")
    if a.mape:
        pro = [m for m in a.mape if je_projekt(m)]
        ostalo = [m for m in a.mape if not je_projekt(m)]
        zapamti(pro, "projekti")
        zapamti(ostalo, "mape")
    if a.posluzi:
        return posluzi(a.port)

    projekti = nadi_projekte()
    if a.stanje:
        r = radi()
        print(f"Stranica radi: http://{HOST}:{r[0]}  (Shofe {r[1]['shofe']})" if r else "Stranica ne radi.")
        reg = ucitaj_registar()
        print(f"Mape: {', '.join(reg['mape']) or 'nijedna'}")
        import poslovi
        po = poslovi.opis_za_claudea()
        if po:
            print(f"Posao sa stranice: {po}")
        print(f"Projekti ({len(projekti)}):")
        for _, p in projekti:
            print(f"  {p}")
        return 0

    r = radi()
    if r and r[1].get("shofe") != version():   # stara verzija nakon nadogradnje → pokreni novu
        zaustavi()
        r = None
    port = r[0] if r else pokreni_u_pozadini(a.port)
    if not port:
        raise SystemExit(f"GREŠKA: stranica se nije pokrenula; pogledaj {data_dir() / 'stranica.log'}")
    if r:
        req = urllib.request.Request(f"http://{HOST}:{port}/api/osvjezi", data=b"", method="POST",
                                     headers={"X-Shofe": "1"})
        try:
            urllib.request.urlopen(req, timeout=5).read()
        except OSError:
            pass
    url = f"http://{HOST}:{port}"
    print(f"Shofe stranica: {url}  ({'već radi' if r else 'pokrenuta u pozadini'})")
    print(f"Projekata: {len(projekti)}" + ("" if projekti else
          " — dodaj mapu: python stranica.py \"C:/Users/.../Videi\""))
    if not a.bez_otvaranja:
        try:
            webbrowser.open(url)
        except Exception as e:  # noqa: BLE001
            print(f"Ne mogu otvoriti preglednik ({e}); otvori {url} ručno.")
    try:
        import naredbe as N
        otv = N.popis()
        if otv:
            print(f"Naredbe sa stranice koje čekaju: {len(otv)} — pročitaj ih: python naredbe.py")
    except Exception:  # noqa: BLE001 — pokvaren red naredbi ne smije spriječiti otvaranje stranice
        pass
    print("Zaustavi: python stranica.py --zaustavi")
    return 0


# ---------------------------------------------------------------- stranica (HTML + JS)

STRANICA = r"""<!doctype html>
<html lang="hr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shofe</title>
<style>
:root {
  --bg: #f6f5f2; --panel: #ffffff; --ink: #1d1d1b; --muted: #6b6a66; --line: #e3e1dc; --chip: #efede8;
  --wave: #8a99ad; --wave-dim: #c3cad4; --silence: rgba(120, 120, 120, .20); --silence-edge: rgba(90, 90, 90, .55);
  --accent: #e0661f; --accent-soft: rgba(224, 102, 31, .12); --ok: #2e9d5b; --ok-soft: rgba(46, 157, 91, .14);
  --bad: #c83a3a; --bad-soft: rgba(200, 58, 58, .12); --sel: rgba(224, 102, 31, .22); --song: #2e9d5b;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #161615; --panel: #1f1f1d; --ink: #ecebe7; --muted: #9c9a94; --line: #34332f; --chip: #2b2a27;
    --wave: #7d8ba0; --wave-dim: #4b5462; --silence: rgba(200, 200, 200, .12); --silence-edge: rgba(220, 220, 220, .35);
    --accent-soft: rgba(224, 102, 31, .18); --ok-soft: rgba(46, 157, 91, .2); --bad-soft: rgba(200, 58, 58, .2);
  }
}
* { box-sizing: border-box; }
html, body { margin: 0; background: var(--bg); color: var(--ink);
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
a { color: inherit; }
button { font: inherit; color: inherit; background: var(--chip); border: 1px solid var(--line); border-radius: 8px;
  padding: 5px 10px; cursor: pointer; }
button:hover { border-color: var(--accent); }
button:disabled { opacity: .45; cursor: default; }
header { display: flex; align-items: center; gap: 14px; padding: 12px 20px; border-bottom: 1px solid var(--line);
  background: var(--panel); position: sticky; top: 0; z-index: 5; }
header .logo { font-weight: 800; font-size: 18px; letter-spacing: .5px; text-decoration: none; }
header .logo span { color: var(--accent); }
header .put { color: var(--muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
header .desno { margin-left: auto; display: flex; gap: 8px; align-items: center; }
.muted { color: var(--muted); }
.small { font-size: 12px; }
main { padding: 18px 20px 40px; }
input[type=search] { font: inherit; color: inherit; background: var(--panel); border: 1px solid var(--line);
  border-radius: 8px; padding: 6px 10px; width: 260px; max-width: 100%; }

/* početna */
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px; margin-top: 14px; }
.pk { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; cursor: pointer;
  display: flex; flex-direction: column; text-decoration: none; }
.pk:hover { border-color: var(--accent); }
.pk .sl { height: 150px; background: #111 center/cover no-repeat; position: relative; }
.pk .sl .fmt { position: absolute; left: 8px; top: 8px; background: rgba(0,0,0,.6); color: #fff; font-size: 11px;
  padding: 2px 7px; border-radius: 10px; }
.pk .sl .tr { position: absolute; right: 8px; bottom: 8px; background: rgba(0,0,0,.6); color: #fff; font-size: 11px;
  padding: 2px 7px; border-radius: 10px; font-variant-numeric: tabular-nums; }
.pk .tijelo { padding: 10px 12px 12px; display: flex; flex-direction: column; gap: 6px; }
.pk .ime { font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pk .hook { color: var(--muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-height: 17px; }
.koraci { display: flex; flex-wrap: wrap; gap: 4px; }
.k { font-size: 11px; padding: 1px 6px; border-radius: 9px; background: var(--chip); color: var(--muted); }
.k.da { background: var(--ok-soft); color: var(--ok); }
.prazno { background: var(--panel); border: 1px dashed var(--line); border-radius: 12px; padding: 22px; max-width: 640px; }
code { background: var(--chip); padding: 1px 5px; border-radius: 4px; font-size: 12px; }

/* projekt: tri stupca */
.tri { display: grid; grid-template-columns: 270px minmax(0, 1fr) 340px; gap: 16px; align-items: start; }
@media (max-width: 1150px) { .tri { grid-template-columns: 240px minmax(0, 1fr); } .tri > .isj { grid-column: 1 / -1; } }
@media (max-width: 760px) { .tri { grid-template-columns: 1fr; } .tri > .pregled { order: -1; } }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 12px; }
.panel h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); margin: 4px 0 8px; font-weight: 650; }
.panel h2:not(:first-child) { margin-top: 16px; }
.lista { list-style: none; margin: 0; padding: 0; }
.lista li { padding: 6px 8px; border-radius: 8px; cursor: pointer; display: flex; gap: 8px; align-items: baseline; }
.lista li:hover { background: var(--accent-soft); }
.lista li.akt { background: var(--sel); }
.lista li .n { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lista li .t { color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.lista li.ne { cursor: default; } .lista li.ne:hover { background: none; }
.lista li .fali { color: var(--bad); font-size: 11px; }
.slike { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
.slike a { display: block; aspect-ratio: 1; background: #111 center/cover no-repeat; border-radius: 6px; }

.pregled { display: flex; flex-direction: column; gap: 10px; }
.player { background: #000; border-radius: 12px; display: flex; justify-content: center; overflow: hidden; }
.player video { display: block; max-width: 100%; max-height: 62vh; }
.vrh { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.vrh .naslov { font-weight: 650; }
.vrijeme { font-variant-numeric: tabular-nums; font-size: 13px; }
.val { position: relative; }
.val canvas { display: block; width: 100%; border-radius: 8px; background: var(--panel); border: 1px solid var(--line); cursor: pointer; }
#valCijeli { height: 64px; } #valDio { height: 110px; margin-top: 6px; }
.val canvas.trake { margin-top: 3px; border-radius: 6px; height: 0; }
.val canvas.trake[hidden] { display: none; }
.legenda .gov i { border-radius: 50%; }
.lista li.izv { flex-wrap: wrap; row-gap: 1px; }
.lista li.izv .sub { flex-basis: 100%; font-size: 11.5px; color: var(--muted); padding-left: 18px; }
.lista li.izv .sub.upoz { color: var(--bad); }
.lista li .tocka { width: 10px; height: 10px; border-radius: 3px; flex: none; align-self: center; }
.val .tip { position: absolute; bottom: calc(100% + 4px); transform: translateX(-50%); background: var(--ink); color: var(--bg);
  font-size: 11px; padding: 2px 6px; border-radius: 6px; pointer-events: none; width: max-content; max-width: 100%;
  display: none; z-index: 2; }
.kontrole { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.legenda { display: flex; gap: 14px; font-size: 12px; color: var(--muted); flex-wrap: wrap; }
.legenda i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -2px; margin-right: 5px; }

.kartica { border: 1px solid var(--line); border-radius: 10px; padding: 10px; margin-bottom: 10px; }
.kartica.odobren { border-color: var(--ok); background: var(--ok-soft); }
.kartica.odbacen > :not(.odluka) { opacity: .55; }
.kartica .gl { display: flex; gap: 8px; align-items: baseline; }
.kartica .id { font-weight: 800; }
.kartica .nsl { font-weight: 600; flex: 1; min-width: 0; }
.kartica .oc { font-weight: 700; color: var(--accent); font-variant-numeric: tabular-nums; }
.kartica .raz { font-size: 12.5px; margin: 4px 0; }
.kartica .tx { font-size: 12px; color: var(--muted); display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.kartica .dno { display: flex; gap: 6px; align-items: center; margin-top: 8px; flex-wrap: wrap; }
.status { font-size: 11px; padding: 1px 7px; border-radius: 9px; background: var(--chip); color: var(--muted); }
.status.odobren { background: var(--ok); color: #fff; } .status.odbacen { background: var(--bad-soft); color: var(--bad); }
.greska { color: var(--bad); }
.kartica.svira { box-shadow: 0 0 0 2px var(--accent); }
.kartica.vraceno { border-color: var(--accent); }
.kartica .sred { display: flex; gap: 10px; align-items: flex-start; }
.kartica .sred > div { flex: 1; min-width: 0; }
.kartica .nsl-sl { flex: none; width: 54px; height: 96px; border-radius: 6px; background: #111 center/cover no-repeat;
  display: block; border: 1px solid var(--line); }
.kartica .nsl-sl.siroka { width: 96px; height: 54px; }
.kartica .napomena { font-size: 12px; margin-top: 6px; padding: 5px 8px; border-radius: 8px; background: var(--chip); }
.kartica .napomena b { font-weight: 650; }
.kartica .napomena .vr { color: var(--accent); font-weight: 650; }
.odluka { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
.odluka button { flex: 1; min-width: 0; padding: 6px 4px; font-weight: 600; font-size: 13px; white-space: nowrap; }
.odluka .odobri.akt { background: var(--ok); border-color: var(--ok); color: #fff; }
.odluka .odbaci.akt { background: var(--bad); border-color: var(--bad); color: #fff; }
.odluka .odobri:hover { border-color: var(--ok); } .odluka .odbaci:hover { border-color: var(--bad); }
.odluka button.ceka { opacity: .6; cursor: progress; }
.forma { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
.forma textarea { font: inherit; font-size: 13px; color: inherit; background: var(--panel); border: 1px solid var(--line);
  border-radius: 8px; padding: 6px 8px; min-height: 56px; resize: vertical; width: 100%; }
.forma textarea:focus { outline: 2px solid var(--accent-soft); border-color: var(--accent); }
.forma .gumbi { display: flex; gap: 6px; flex-wrap: wrap; }
details.tekstovi { margin-top: 8px; border-top: 1px solid var(--line); padding-top: 6px; }
details.tekstovi summary { cursor: pointer; font-size: 12.5px; font-weight: 600; color: var(--muted); list-style: none;
  display: flex; gap: 6px; align-items: center; }
details.tekstovi summary::-webkit-details-marker { display: none; }
details.tekstovi summary::before { content: "▸"; font-size: 10px; }
details.tekstovi[open] summary::before { content: "▾"; }
.tabovi { display: flex; gap: 4px; margin: 8px 0 6px; flex-wrap: wrap; }
.tabovi button { font-size: 12px; padding: 3px 9px; border-radius: 14px; }
.tabovi button.akt { background: var(--accent); border-color: var(--accent); color: #fff; }
.tekst-mreze .polje { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .5px; margin: 6px 0 2px;
  display: flex; align-items: center; gap: 6px; }
.tekst-mreze .polje button { margin-left: auto; font-size: 11.5px; padding: 2px 8px; text-transform: none; letter-spacing: 0; }
.tekst-mreze pre { margin: 0; white-space: pre-wrap; word-break: break-word; font: 12.5px/1.45 system-ui, -apple-system,
  "Segoe UI", Roboto, sans-serif; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 7px 9px;
  max-height: 220px; overflow: auto; }
.tekst-mreze .info { font-size: 11.5px; color: var(--muted); margin-top: 3px; }
.tekst-mreze .info.prek { color: var(--bad); }
.upoz { font-size: 11.5px; color: var(--muted); margin: 6px 0 0; padding-left: 16px; }
.upoz li.gr { color: var(--bad); }
.savjet { font-size: 12px; color: var(--muted); margin-top: 8px; }
/* naredbe za Claudea */
.naredbe textarea { font: inherit; font-size: 13.5px; color: inherit; background: var(--bg); border: 1px solid var(--line);
  border-radius: 8px; padding: 7px 9px; min-height: 52px; resize: vertical; width: 100%; display: block; }
.naredbe textarea:focus { outline: 2px solid var(--accent-soft); border-color: var(--accent); }
.naredbe .red { display: flex; gap: 8px; align-items: center; margin-top: 6px; flex-wrap: wrap; }
.naredbe .uz { display: flex; gap: 6px; align-items: center; color: var(--muted); cursor: pointer; min-width: 0; }
.naredbe .uz span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.naredbe .posalji { margin-left: auto; background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
.naredbe .savjet-nar { font-size: 12.5px; margin-top: 8px; padding: 6px 9px; border-radius: 8px; background: var(--accent-soft);
  display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.naredbe .savjet-nar button { font-size: 12px; padding: 2px 8px; margin-left: auto; }
.nar-lista { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.nar-lista li { border: 1px solid var(--line); border-radius: 8px; padding: 7px 9px; }
.nar-lista li.gotovo { opacity: .8; }
.nar-lista .gl { display: flex; gap: 8px; align-items: baseline; }
.nar-lista .gl .tx { flex: 1; min-width: 0; white-space: pre-wrap; word-break: break-word; }
.nar-lista .st { font-size: 11px; padding: 1px 7px; border-radius: 9px; background: var(--chip); color: var(--muted); white-space: nowrap; }
.nar-lista .st.ceka { background: var(--accent-soft); color: var(--accent); }
.nar-lista .st.radi { background: var(--accent); color: #fff; }
.nar-lista .st.gotovo { background: var(--ok-soft); color: var(--ok); }
.nar-lista .meta { font-size: 11.5px; color: var(--muted); margin-top: 2px; }
.nar-lista .odg { font-size: 12.5px; margin-top: 5px; padding: 5px 8px; border-radius: 6px; background: var(--chip); white-space: pre-wrap; }
.nar-lista .odg b { font-weight: 650; }
.nar-lista .povuci { font-size: 11.5px; padding: 1px 8px; }
.pocetna-nar { max-width: 760px; margin-top: 16px; }
/* radnje bez Claudea (render, brzi pregled, isječci) */
.radnje .gumbi { display: flex; gap: 8px; flex-wrap: wrap; }
.radnje .gumbi button { font-weight: 600; }
.radnje .gumbi button.glavni { background: var(--accent); border-color: var(--accent); color: #fff; }
.radnje .zasto { font-size: 12px; color: var(--muted); margin: 6px 0 0; padding-left: 16px; }
.posao { margin-top: 10px; border: 1px solid var(--line); border-radius: 10px; padding: 9px 10px; }
.posao.gotovo { border-color: var(--ok); background: var(--ok-soft); }
.posao.greska { border-color: var(--bad); background: var(--bad-soft); color: var(--ink); }   /* ne globalni .greska */
.posao .gl { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.posao .gl b { font-weight: 650; }
.posao .gl .t { margin-left: auto; font-variant-numeric: tabular-nums; color: var(--muted); font-size: 12.5px; }
.traka { height: 8px; border-radius: 4px; background: var(--chip); overflow: hidden; margin: 8px 0 6px; position: relative; }
.traka > i { display: block; height: 100%; background: var(--accent); border-radius: 4px; transition: width .6s; }
.traka.neodredeno > i { width: 30% !important; position: absolute; animation: klizi 1.4s ease-in-out infinite; }
@keyframes klizi { from { left: -30%; } to { left: 100%; } }
@media (prefers-reduced-motion: reduce) { .traka.neodredeno > i { animation: none; left: 0; width: 100% !important; opacity: .4; } }
.posao .faza { font-size: 12.5px; color: var(--muted); }
.posao .red { display: flex; gap: 8px; align-items: center; margin-top: 8px; flex-wrap: wrap; }
.posao .red .desno { margin-left: auto; display: flex; gap: 6px; }
.posao .zaustavi { border-color: var(--bad); color: var(--bad); font-weight: 600; }
.posao .gr { color: var(--bad); font-size: 12.5px; margin-top: 4px; white-space: pre-wrap; word-break: break-word; }
.posao details { margin-top: 6px; font-size: 12px; }
.posao details summary { cursor: pointer; color: var(--muted); }
.posao pre { margin: 4px 0 0; white-space: pre-wrap; word-break: break-word; font: 11.5px/1.4 ui-monospace, Consolas, monospace;
  background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 6px 8px; max-height: 200px; overflow: auto; }
.posao .rez { font-size: 12.5px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.posao .rez button { font-size: 12px; padding: 2px 8px; }
header .posao-chip { font-size: 12px; padding: 3px 9px; border-radius: 12px; background: var(--accent); color: #fff;
  text-decoration: none; white-space: nowrap; font-variant-numeric: tabular-nums; }
header .posao-chip[hidden] { display: none; }
@media (max-width: 600px) { header .put { display: none; } }
#poruka { position: fixed; left: 50%; bottom: 22px; transform: translateX(-50%); background: var(--ink); color: var(--bg);
  padding: 8px 14px; border-radius: 10px; font-size: 13px; box-shadow: 0 4px 18px rgba(0,0,0,.25); z-index: 20;
  opacity: 0; pointer-events: none; transition: opacity .2s; max-width: calc(100% - 32px); }
#poruka.vidi { opacity: 1; }
#poruka.greska { background: var(--bad); color: #fff; }
</style>
</head>
<body>
<header>
  <a class="logo" href="#/">SHO<span>FE</span></a>
  <div class="put" id="put"></div>
  <div class="desno"><a class="posao-chip" id="posaoChip" hidden></a><span class="muted small">Shofe __VERZIJA__</span></div>
</header>
<main id="app"><p class="muted">Učitavam…</p></main>
<div id="poruka" role="status" aria-live="polite"></div>
<script>
"use strict";
const $ = (s, r = document) => r.querySelector(s);
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function fmt(t) {
  if (t == null || !isFinite(t)) return "–";
  t = Math.max(0, t);
  const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60, s = Math.floor(t % 60);
  const p = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${p(m)}:${p(s)}` : `${m}:${p(s)}`;
}
function fmtTocno(t) { t = Math.floor(Math.max(0, t || 0) * 10 + 1e-6) / 10; return fmt(t) + "." + Math.round((t % 1) * 10) % 10; }
function datum(s) {
  if (!s) return "";
  const d = new Date(s);
  if (isNaN(d)) return s;
  return d.toLocaleDateString("hr-HR", {day: "numeric", month: "numeric", year: "numeric"}) + " " +
         d.toLocaleTimeString("hr-HR", {hour: "2-digit", minute: "2-digit"});
}
function enc(rel) { return rel.split("/").map(encodeURIComponent).join("/"); }
async function api(path) {
  const r = await fetch(path, {cache: "no-store"});
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}
const KORACI = [["priprema", "priprema"], ["sinkro", "kamere"], ["transkript", "transkript"], ["govornici", "govornici"],
  ["analiza", "analiza"], ["plan", "plan"], ["render", "render"], ["isjecci", "isječci"], ["objava", "tekstovi"],
  ["davinci", "DaVinci"]];

// ------------------------------------------------------------ početna: projekti
let PROJEKTI = null;
async function pocetna() {
  $("#put").textContent = "";
  const app = $("#app");
  let d;
  try { d = await api("/api/projekti"); } catch (e) { app.replaceChildren(el("p", {class: "greska"}, "Greška: " + e.message)); return; }
  PROJEKTI = d.projekti;
  const trazi = el("input", {type: "search", placeholder: "Traži projekt…", id: "trazi"});
  const grid = el("div", {class: "grid", id: "projekti"});
  const crtaj = () => {
    const q = trazi.value.trim().toLowerCase();
    grid.replaceChildren(...PROJEKTI.filter((p) => !q || (p.naziv + " " + p.hook + " " + p.put).toLowerCase().includes(q)).map(kartica));
  };
  trazi.addEventListener("input", crtaj);
  if (!PROJEKTI.length) {
    app.replaceChildren(el("div", {class: "prazno"},
      el("h2", {}, "Još nema projekata"),
      el("p", {}, "Projekt se ovdje pojavi sam čim Claude pripremi snimke (prepare.py ili sinkro.py). Stare projekte dodaj tako da Claudeu kažeš „dodaj mapu C:/…/Videi na stranicu”, ili:"),
      el("p", {}, el("code", {}, 'python stranica.py "C:/Users/…/Videi"')),
      d.mape.length ? el("p", {class: "muted small"}, "Mape koje gledam: " + d.mape.join(", ")) : null),
      el("div", {class: "pocetna-nar"}, naredbePanel("")));
    ucitajNaredbe();
    return;
  }
  app.replaceChildren(el("div", {class: "vrh"}, el("h1", {style: "font-size:20px;margin:0"}, "Projekti"),
    el("span", {class: "muted"}, `${PROJEKTI.length}`), trazi), grid, el("div", {class: "pocetna-nar"}, naredbePanel("")));
  crtaj();
  ucitajNaredbe();
}
function kartica(p) {
  const sl = el("div", {class: "sl"}, p.format ? el("span", {class: "fmt"}, p.vrsta === "epizoda" ? "epizoda" : p.format) : null,
    el("span", {class: "tr"}, fmt(p.verzija_trajanje || p.trajanje)));
  if (p.slicica) sl.style.backgroundImage = `url("/slicica/${p.id}")`;
  const k = KORACI.filter(([key]) => p.koraci[key]).map(([, n]) => el("span", {class: "k da"}, n));
  const isj = p.isjecci.ukupno ? el("span", {class: "k"}, `isječci ${p.isjecci.odobreno}/${p.isjecci.ukupno - p.isjecci.odbaceno} odobreno`) : null;
  return el("a", {class: "pk", href: `#/p/${p.id}`, "data-id": p.id}, sl,
    el("div", {class: "tijelo"},
      el("div", {class: "ime", title: p.put}, p.naziv),
      el("div", {class: "hook"}, p.hook || (p.verzija ? `verzija v${p.verzija}` : "")),
      el("div", {class: "koraci"}, k, isj),
      el("div", {class: "muted small"}, datum(p.izmijenjeno))));
}

// ------------------------------------------------------------ projekt
let P = null, VAL = null, ODABRANO = null, KRAJ = null;
async function projekt(id) {
  const app = $("#app");
  ODABRANO = null; VAL = null; TR = null; ISJ = null; KRAJ = null;
  try { P = await api(`/api/projekt/${id}`); } catch (e) {
    app.replaceChildren(el("p", {class: "greska"}, "Nema tog projekta. "), el("a", {href: "#/"}, "Natrag na projekte"));
    return;
  }
  $("#put").textContent = P.put;
  const video = el("video", {id: "video", controls: true, preload: "metadata", playsinline: true});
  const lijevo = el("aside", {class: "panel mat"}, materijali());
  const sredina = el("section", {class: "pregled"},
    el("div", {class: "vrh"}, el("a", {href: "#/"}, "‹ Projekti"), el("span", {class: "naslov", id: "naslovVidea"}, P.naziv),
      el("span", {class: "muted small", id: "opisVidea"}),
      P.karta ? el("a", {href: `/f/${P.id}/pregled.html`, target: "_blank", style: "margin-left:auto"}, "Karta videa ↗") : null),
    el("div", {class: "player"}, video),
    el("div", {class: "kontrole"},
      el("button", {id: "prethodna", title: "prethodna tišina", onclick: () => skokTisina(-1)}, "‹ tišina"),
      el("button", {id: "sljedeca", title: "sljedeća tišina", onclick: () => skokTisina(1)}, "tišina ›"),
      el("span", {class: "vrijeme", id: "vrijeme"}, "0:00 / 0:00"),
      el("span", {class: "muted small", id: "tisineInfo"})),
    el("div", {class: "val"}, el("canvas", {id: "valCijeli"}), el("canvas", {id: "trCijeli", class: "trake", hidden: true}),
      el("div", {class: "tip", id: "tipCijeli"})),
    el("div", {class: "val"}, el("canvas", {id: "valDio"}), el("canvas", {id: "trDio", class: "trake", hidden: true}),
      el("div", {class: "tip", id: "tipDio"})),
    el("div", {class: "legenda"}, el("span", {}, el("i", {style: "background:var(--wave)"}), "zvuk"),
      el("span", {}, el("i", {style: "background:var(--silence);border:1px solid var(--silence-edge)"}), "tišina ≥ 0,5 s"),
      el("span", {}, el("i", {style: "background:var(--accent)"}), "reprodukcija"),
      el("span", {id: "legIsj", hidden: true}, el("i", {style: "background:var(--sel)"}), "isječak"),
      el("span", {id: "legTrake", style: "display:contents"})),
    radnjePanel(), naredbePanel(P.id));
  const desno = el("aside", {class: "panel isj"}, isjecciPanel());
  app.replaceChildren(el("div", {class: "tri"}, lijevo, sredina, desno));
  video.addEventListener("timeupdate", () => { provjeriKraj(); crtaj(); });
  video.addEventListener("seeked", crtaj);
  video.addEventListener("error", () => {   // npr. HEVC (H.265) s GoPra bez hardverskog dekodera u pregledniku
    if (!ODABRANO || !$("#opisVidea")) return;
    $("#opisVidea").textContent = "preglednik ne može pustiti ovu snimku (vjerojatno H.265/HEVC) — Shofe s njom i dalje radi";
  });
  video.addEventListener("loadedmetadata", crtaj);
  for (const c of ["valCijeli", "valDio", "trCijeli", "trDio"]) postaviCanvas(c);
  const prvi = P.videi.find((v) => v.gledano) || P.videi[0];
  if (prvi) odaberi(prvi.datoteka);
  else $(".pregled").replaceChildren(el("div", {class: "panel"}, "Ovaj projekt još nema video (prepare.py ili sinkro.py + montaža)."),
    radnjePanel(), naredbePanel(P.id));
  ucitajNaredbe();
  crtajPosao();
}
function materijali() {
  const out = [el("h2", {}, "Videi")];
  out.push(el("ul", {class: "lista", id: "videi"}, P.videi.map((v) => el("li", {"data-f": v.datoteka, title: v.datoteka,
      onclick: () => (ODABRANO || "").startsWith("izvor:") ? prebaci(v.datoteka) : odaberi(v.datoteka)},
    el("span", {class: "n"}, v.naslov + (v.brzi ? " (brzi pregled)" : "")),
    el("span", {class: "t"}, fmt(v.trajanje))))));
  if (P.epizoda && P.epizoda.izvori.length) {
    out.push(el("h2", {}, "Kamere i zvuk"));
    out.push(el("ul", {class: "lista", id: "izvori"}, P.epizoda.izvori.map((s) => {
      const f = "izvor:" + s.n, sub = [s.opis];
      if (s.pronaden && !s.glavni && s.pomak != null) sub.push(pomakTekst(s));
      if (s.od != null && P.trajanje) sub.push(`snima ${fmt(Math.max(0, s.od))}–${fmt(Math.min(P.trajanje, s.do))}`);
      const upoz = !s.postoji ? "nema datoteke na disku" : !s.pronaden ? "nije sinkroniziran" :
        s.sigurnost === "niska" ? "sinkronizacija nesigurna — provjeri" : "";
      return el("li", {class: "izv" + (s.pusti ? "" : " ne"), "data-f": f, title: s.put + (s.pusti ? "\nklik: isti trenutak u ovoj snimci" : ""),
          onclick: s.pusti ? () => prebaci(f) : null},
        el("i", {class: "tocka", style: `background:${bojaKamere(s)}`}),
        el("span", {class: "n"}, s.ime + (s.glavni ? " ★" : "")),
        s.postoji ? el("span", {class: "t"}, fmt(s.trajanje)) : el("span", {class: "fali"}, "nema datoteke"),
        el("div", {class: "sub"}, sub.join(" · ")),
        upoz ? el("div", {class: "sub upoz"}, upoz) : (!s.pusti && s.postoji ? el("div", {class: "sub"}, "preglednik ne može pustiti ovu vrstu datoteke") : null));
    })));
  }
  const snimke = P.epizoda ? P.snimke.filter((s) => !P.epizoda.izvori.some((e) => e.put === s.put)) : P.snimke;
  if (snimke.length) {
    out.push(el("h2", {}, "Izvorne snimke"));
    out.push(el("ul", {class: "lista"}, snimke.map((s) => el("li", {class: "ne", title: s.put},
      el("span", {class: "n"}, s.ime + (s.glavni ? " ★" : "")),
      s.postoji ? el("span", {class: "t"}, fmt(s.trajanje)) : el("span", {class: "fali"}, "nema datoteke")))));
  }
  if (P.slike.length) {
    out.push(el("h2", {}, "Slike"));
    out.push(el("div", {class: "slike"}, P.slike.map((s) => el("a", {href: `/f/${P.id}/${enc(s.datoteka)}`, target: "_blank",
      title: s.datoteka, style: `background-image:url("/f/${P.id}/${enc(s.datoteka)}")`}))));
  }
  if (P.datoteke.length) {
    out.push(el("h2", {}, "Datoteke"));
    out.push(el("ul", {class: "lista"}, P.datoteke.map((f) => el("li", {},
      el("a", {class: "n", href: `/f/${P.id}/${enc(f.datoteka)}`, target: "_blank"}, f.datoteka)))));
  }
  return out;
}
function isjecciPanel() {
  const cs = P.isjecci_popis;
  if (cs.length) {
    const od = cs.filter((c) => c.status === "odobren").length, odb = cs.filter((c) => c.status === "odbacen").length;
    const vr = cs.filter((c) => c.vraceno).length;
    return [el("h2", {id: "isjNaslov"}, `Isječci · ${od} odobreno od ${cs.length - odb}`),
      vr ? el("p", {class: "small", style: "margin:0 0 8px;color:var(--accent)"},
        `${vr} vraćeno Claudeu s napomenom — reci mu „popravi isječke koje sam vratio”.`) : null,
      el("div", {id: "isjecci"}, cs.map(karticaIsj)),
      el("p", {class: "muted small"}, od ? "Odobrene isječke renderiraj gumbom „Render odobrenih isječaka” (ispod videa) ili reci Claudeu „renderiraj odobrene isječke”."
        : "Odobri isječke koje bi objavio; odbij ostale ili ih vrati Claudeu s napomenom (npr. „počni rečenicu ranije”).")];
  }
  if (P.trenuci.length) {
    return [el("h2", {}, "Najjači trenuci"), el("ul", {class: "lista", id: "trenuci"}, P.trenuci.map((m) => el("li", {
      onclick: () => pustiIzvor(m.od, m.do)},
      el("span", {class: "t"}, fmt(m.od)), el("span", {class: "n", title: m.opis || ""}, `${m.vrsta || ""} · ${m.opis || ""}`),
      el("span", {class: "oc"}, m.ocjena ? "★" + m.ocjena : ""))))];
  }
  return [el("h2", {}, "Isječci"), el("p", {class: "muted"}, "Nema isječaka. Za dulju snimku reci Claudeu „napravi isječke”.")];
}
const OTVORENO = {tekstovi: new Set(), tab: {}, forma: new Set()};   // stanje kartica preživi osvježavanje
function karticaIsj(c) {
  const imaIzvor = P.videi.some((v) => v.datoteka === "source.mp4");
  const stat = {odobren: "odobren", odbacen: "odbačen"}[c.status] || (c.vraceno ? "vraćeno Claudeu" : "prijedlog");
  const nsl = c.naslovne && c.naslovne[0];
  const k = el("div", {class: "kartica " + c.status + (c.vraceno ? " vraceno" : "") + (ISJ_ID === c.id ? " svira" : ""),
      "data-id": c.id},
    el("div", {class: "gl"}, el("span", {class: "id"}, c.id), el("span", {class: "nsl"}, c.naslov || c.hook || ""),
      el("span", {class: "oc"}, c.ocjena != null ? c.ocjena + "/10" : "")),
    el("div", {class: "sred"},
      el("div", {},
        c.razlog ? el("div", {class: "raz"}, c.razlog) : null,
        c.tekst ? el("div", {class: "tx"}, c.tekst) : null),
      nsl ? el("a", {class: "nsl-sl" + (nsl.oblik === "16:9" ? " siroka" : ""), href: `/f/${P.id}/${enc(nsl.datoteka)}`,
        target: "_blank", title: `Naslovna (${nsl.za}) — otvori u punoj veličini`,
        style: `background-image:url("/f/${P.id}/${enc(nsl.datoteka)}")`}) : null),
    c.napomena ? el("div", {class: "napomena"}, el("b", {}, "Tvoja napomena: "), c.napomena,
      c.vraceno ? el("span", {class: "vr"}, " · čeka Claudea") : null) : null,
    el("div", {class: "dno"},
      el("span", {class: "status " + c.status}, stat),
      el("span", {class: "muted small"}, `${fmt(c.od)}–${fmt(c.do)} · ${Math.round(c.trajanje || (c.do - c.od))} s`),
      imaIzvor ? el("button", {class: "pusti", title: "pusti isječak iz izvorne snimke", onclick: () => pustiIzvor(c.od, c.do, c.id)}, "▶ pusti") : null,
      c.video ? el("button", {class: "gotov", onclick: () => odaberi(c.video)}, c.brzi ? "brzi pregled" : "gotov video") : null),
    el("div", {class: "odluka"},
      el("button", {class: "odobri" + (c.status === "odobren" ? " akt" : ""), title: c.status === "odobren" ? "makni odobrenje" : "objavio bih ga",
        onclick: (e) => oznaci([c.id], c.status === "odobren" ? "vrati" : "odobri", null, e.currentTarget)},
        c.status === "odobren" ? "✓ Odobren" : "✓ Odobri"),
      el("button", {class: "odbaci" + (c.status === "odbacen" ? " akt" : ""), title: c.status === "odbacen" ? "vrati u prijedloge" : "ne želim ovaj isječak",
        onclick: (e) => oznaci([c.id], c.status === "odbacen" ? "vrati" : "odbaci", null, e.currentTarget)},
        c.status === "odbacen" ? "✗ Odbijen" : "✗ Odbij"),
      el("button", {class: "napisi", title: "napomena za Claudea", onclick: () => {
        OTVORENO.forma.has(c.id) ? OTVORENO.forma.delete(c.id) : OTVORENO.forma.add(c.id); osvjeziKarticu(c.id, true); }},
        "✎ Napomena")),
    OTVORENO.forma.has(c.id) ? formaNapomene(c) : null,
    tekstoviKartice(c));
  return k;
}
function formaNapomene(c) {
  const ta = el("textarea", {placeholder: "Npr. počni od „Znate li…”, skrati kraj, drugi naslov…", maxlength: "500"});
  ta.value = c.napomena || "";
  const posalji = (radnja, btn) => {
    const t = ta.value.trim();
    if (radnja === "vrati" && !t) { poruka("Napiši što Claude treba popraviti.", true); ta.focus(); return; }
    OTVORENO.forma.delete(c.id); oznaci([c.id], radnja, t, btn);
  };
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); posalji("vrati", null); }
    else if (e.key === "Escape") { OTVORENO.forma.delete(c.id); osvjeziKarticu(c.id); }
  });
  setTimeout(() => ta.focus(), 0);
  return el("div", {class: "forma"}, ta, el("div", {class: "gumbi"},
    el("button", {class: "vrati", title: "Ctrl+Enter", onclick: (e) => posalji("vrati", e.currentTarget)}, "↩ Vrati Claudeu s napomenom"),
    el("button", {class: "odbaci-n", onclick: (e) => posalji("odbaci", e.currentTarget)}, "✗ Odbij s napomenom"),
    c.napomena ? el("button", {class: "makni", title: "obriši napomenu", onclick: (e) => { ta.value = "";
      OTVORENO.forma.delete(c.id); oznaci([c.id], {odobren: "odobri", odbacen: "odbaci"}[c.status] || "vrati", "", e.currentTarget); }}, "Obriši") : null,
    el("button", {onclick: () => { OTVORENO.forma.delete(c.id); osvjeziKarticu(c.id); }}, "Odustani")));
}
const IKONA_MREZE = {instagram: "Instagram", tiktok: "TikTok", youtube: "YouTube", podcast: "Podcast"};
function tekstoviKartice(c) {
  const o = c.objava;
  if (!o || !o.mreze.length) {
    if (!c.video || c.status === "odbacen") return null;
    return el("div", {class: "savjet"}, c.brzi ? "Za tekstove i naslovnu prvo pravi render (ovo je brzi pregled)." :
      `Tekstove za mreže i naslovnu napiše Claude: reci „napiši tekstove i naslovnu za ${c.id}”.`);
  }
  const det = el("details", {class: "tekstovi"});
  if (OTVORENO.tekstovi.has(c.id)) det.open = true;
  det.addEventListener("toggle", () => { det.open ? OTVORENO.tekstovi.add(c.id) : OTVORENO.tekstovi.delete(c.id); });
  const nGr = o.greske.length + o.fali.length;
  det.append(el("summary", {}, `Tekstovi za mreže · ${o.mreze.map((m) => m.ime).join(", ")}`,
    nGr ? el("span", {class: "status odbacen"}, `${nGr} za popraviti`) : null,
    o.stari ? el("span", {class: "status"}, "za stariji render") : null));
  const tijelo = el("div", {class: "tekst-mreze"});
  const tabovi = el("div", {class: "tabovi"});
  let akt = OTVORENO.tab[c.id];
  if (!o.mreze.some((m) => m.mreza === akt)) akt = o.mreze[0].mreza;
  const crtajTab = () => {
    const m = o.mreze.find((x) => x.mreza === akt);
    for (const b of tabovi.children) b.classList.toggle("akt", b.dataset.m === akt);
    const prek = m.najvise && m.znakova > m.najvise;
    tijelo.replaceChildren(...[
      m.naslov ? el("div", {class: "polje"}, m.mreza === "podcast" ? "Naslov epizode" : "Naslov",
        el("button", {class: "kopiraj", onclick: (e) => kopiraj(m.naslov, e.currentTarget)}, "Kopiraj")) : null,
      m.naslov ? el("pre", {class: "naslov-tekst"}, m.naslov) : null,
      el("div", {class: "polje"}, m.mreza === "youtube" || m.mreza === "podcast" ? "Opis" : "Tekst objave",
        el("button", {class: "kopiraj", onclick: (e) => kopiraj(m.tekst, e.currentTarget)}, "Kopiraj")),
      el("pre", {class: "opis-tekst"}, m.tekst),
      el("div", {class: "info" + (prek ? " prek" : "")}, `${m.znakova}${m.najvise ? "/" + m.najvise : ""} znakova` +
        (m.mreza !== "podcast" ? ` · ${m.hashtagova} ${m.hashtagova === 1 ? "hashtag" : m.hashtagova < 5 && m.hashtagova > 1 ? "hashtaga" : "hashtagova"}` : ""))
    ].filter(Boolean));
  };
  for (const m of o.mreze) tabovi.append(el("button", {"data-m": m.mreza, onclick: () => { akt = m.mreza; OTVORENO.tab[c.id] = akt; crtajTab(); }}, m.ime));
  crtajTab();
  det.append(tabovi, tijelo);
  const sve = [...o.fali.map((f) => ["gr", f]), ...o.greske.map((g) => ["gr", g]), ...o.upozorenja.map((u) => ["", u])];
  if (sve.length) det.append(el("ul", {class: "upoz"}, sve.slice(0, 6).map(([k, t]) => el("li", {class: k}, t))));
  if (c.naslovne && c.naslovne.length) det.append(el("div", {class: "savjet"}, "Naslovna: ",
    c.naslovne.flatMap((n, i) => [i ? " · " : "", el("a", {href: `/f/${P.id}/${enc(n.datoteka)}`, download: n.datoteka.split("/").pop()}, `${n.oblik} (${n.za})`)])));
  return det;
}
async function kopiraj(tekst, btn) {
  let ok = false;
  try { await navigator.clipboard.writeText(tekst); ok = true; } catch (e) {
    const ta = el("textarea", {style: "position:fixed;left:-9999px;top:0"}); ta.value = tekst; document.body.append(ta);
    ta.select(); try { ok = document.execCommand("copy"); } catch (e2) { ok = false; } ta.remove();
  }
  if (btn) { const st = btn.textContent; btn.textContent = ok ? "Kopirano ✓" : "Nije uspjelo"; setTimeout(() => { btn.textContent = st; }, 1500); }
  if (!ok) poruka("Kopiranje nije uspjelo — označi tekst mišem i Ctrl+C.", true);
}
let porukaTimer = null;
function poruka(t, greska) {
  const p = $("#poruka"); p.textContent = t; p.classList.toggle("greska", !!greska); p.classList.add("vidi");
  clearTimeout(porukaTimer); porukaTimer = setTimeout(() => p.classList.remove("vidi"), greska ? 5000 : 2200);
}
function osvjeziKarticu(id, fokus) {
  const stara = document.querySelector(`#isjecci .kartica[data-id="${CSS.escape(id)}"]`);
  const c = P.isjecci_popis.find((x) => x.id === id);
  if (stara && c) stara.replaceWith(karticaIsj(c));
}
async function oznaci(ids, radnja, napomena, btn) {
  if (btn) { btn.classList.add("ceka"); btn.disabled = true; }
  const tijelo = {ids, radnja}; if (napomena != null) tijelo.napomena = napomena;
  let d;
  try {
    const r = await fetch(`/api/isjecak/${P.id}`, {method: "POST", headers: {"Content-Type": "application/json", "X-Shofe": "1"},
      body: JSON.stringify(tijelo)});
    d = await r.json().catch(() => ({ok: false, greska: `greška ${r.status}`}));
  } catch (e) { d = {ok: false, greska: "stranica ne odgovara — je li Shofe pokrenut?"}; }
  if (!d.ok) { poruka("Nije spremljeno: " + d.greska, true); if (btn) { btn.classList.remove("ceka"); btn.disabled = false; } return; }
  P.isjecci_popis = d.isjecci;
  if (d.radnje) { P.radnje = d.radnje; osvjeziRadnje(); }
  const scroll = $(".isj") ? $(".isj").scrollTop : 0;
  $(".isj").replaceChildren(...isjecciPanel().filter(Boolean));
  $(".isj").scrollTop = scroll;
  const c = d.isjecci.find((x) => x.id === ids[0]);
  const rijec = {odobren: "odobren", odbacen: "odbačen"}[c && c.status] || (c && c.vraceno ? "vraćen Claudeu s napomenom" : "vraćen u prijedloge");
  poruka(`${ids.join(", ")} ${rijec}` + (napomena === "" ? " · napomena obrisana" : ""));
}
function pustiIzvor(od, doo, id) {
  const go = () => { const v = $("#video"); v.currentTime = od; KRAJ = doo; v.play().catch(() => {}); };
  if (ODABRANO !== "source.mp4") { odaberi("source.mp4", go); } else go();
  ISJ = [od, doo]; ISJ_ID = id || null;
  for (const k of document.querySelectorAll("#isjecci .kartica")) k.classList.toggle("svira", k.dataset.id === ISJ_ID);
}
let ISJ_ID = null;
let ISJ = null;
function provjeriKraj() {
  const v = $("#video");
  if (KRAJ != null && v.currentTime >= KRAJ) { v.pause(); KRAJ = null; }
}
function izvorMeta(f) {
  const m = /^izvor:(\d+)$/.exec(f);
  return m && P.epizoda ? P.epizoda.izvori.find((s) => s.n === +m[1]) : null;
}
async function odaberi(f, posle, tEp) {
  // tEp: trenutak epizode (vrijeme source.mp4) na koji skočiti u novoj datoteci (kamere: „isti trenutak")
  ODABRANO = f; KRAJ = null; ISJ = null; ISJ_ID = null;
  for (const k of document.querySelectorAll("#isjecci .kartica.svira")) k.classList.remove("svira");
  const iz = izvorMeta(f);
  const meta = iz ? {naslov: iz.ime} : (P.videi.find((v) => v.datoteka === f) || {naslov: f});
  for (const li of document.querySelectorAll("#videi li, #izvori li")) li.classList.toggle("akt", li.dataset.f === f);
  $("#naslovVidea").textContent = meta.naslov;
  $("#opisVidea").textContent = iz ? [iz.opis, iz.glavni ? "" : pomakTekst(iz)].filter(Boolean).join(" · ")
    : [meta.datum ? datum(meta.datum) : "", meta.brzi ? "brzi pregled" : ""].filter(Boolean).join(" · ");
  const v = $("#video");
  v.src = iz ? `/izvor/${P.id}/${iz.n}` : `/f/${P.id}/${enc(f)}`;
  const meta_ = new Promise((ok) => v.addEventListener("loadedmetadata", ok, {once: true}));
  if (posle) meta_.then(posle);
  VAL = null; TR = null; crtaj(); legendaTraka();
  api(`/api/trake/${P.id}?f=${encodeURIComponent(f)}`).then(async (d) => {
    if (ODABRANO !== f) return;
    TR = d; legendaTraka(); crtaj();
    if (tEp != null && TR.segmenti.length) {   // nesinkronizirana kamera počinje od 0
      const t = uDatoteci(tEp);
      await meta_;
      if (ODABRANO === f && t != null) { v.currentTime = Math.max(0, Math.min(t, (v.duration || t + 1) - 0.05)); }
    }
  }).catch(() => {});
  $("#tisineInfo").textContent = "valni oblik…";
  try {
    const d = await api(`/api/valni/${P.id}?f=${encodeURIComponent(f)}`);
    if (ODABRANO !== f || !$("#tisineInfo")) return;   // u međuvremenu drugi video ili druga stranica
    VAL = d;
    const uk = d.tisine.reduce((a, t) => a + (t.do - t.od), 0);
    $("#tisineInfo").textContent = d.v.length ? `${d.tisine.length} tišina, ukupno ${uk.toFixed(1).replace(".", ",")} s` : "video nema zvuka";
  } catch (e) { if (ODABRANO === f && $("#tisineInfo")) $("#tisineInfo").textContent = "valni oblik nije uspio"; }
  crtaj();
}
// ------------------------------------------------------------ epizoda: kamere i trake (M6.1d)
let TR = null;
const SPK = ["#2f7de1", "#8a5cd6", "#16a3a3", "#9a7b4f", "#5d8f2b", "#c2549d", "#5a6b85", "#b07c00"];
function bojaGovornika(g) {
  const x = TR && TR.govornici.find((y) => y.id === g);
  return SPK[(x ? x.boja : 0) % SPK.length];
}
function imeGovornika(g) {
  const x = TR && TR.govornici.find((y) => y.id === g);
  return (x && x.ime) || g;
}
function bojaKamere(s) {
  if (!s) return boja("--muted");
  if (s.vrsta === "zvuk") return boja("--muted");
  if (s.uloga === "krupni" && s.govornik) {
    const gs = (TR && TR.govornici) || [];
    const x = gs.find((y) => y.id === s.govornik);
    return SPK[(x ? x.boja : (parseInt(String(s.govornik).replace(/\D/g, "")) || 1) - 1) % SPK.length];
  }
  if (s.uloga === "siroki") return "#6f7f99";
  return "#9a9890";
}
function kameraPoImenu(ime) { return P.epizoda ? P.epizoda.izvori.find((s) => s.ime === ime) : null; }
function pomakTekst(s) {
  if (s.pomak == null) return "";
  const p = Math.abs(s.pomak).toFixed(1).replace(".", ",");
  return Math.abs(s.pomak) < 0.05 ? "kreće s glavnim" : `kreće ${p} s ${s.pomak > 0 ? "nakon" : "prije"} glavnog`;
}
function uEpizodi(t) {     // vrijeme ove datoteke → vrijeme epizode (source.mp4); špica → najbliži rub
  if (!TR || !TR.segmenti.length) return t;
  let best = null, bd = Infinity;
  for (const [f0, f1, e0, k] of TR.segmenti) {
    if (t >= f0 - 1e-3 && t <= f1 + 1e-3) return e0 + (t - f0) * k;
    const d = t < f0 ? f0 - t : t - f1;
    if (d < bd) { bd = d; best = t < f0 ? e0 : e0 + (f1 - f0) * k; }
  }
  return best;
}
function uDatoteci(tEp) {  // vrijeme epizode → vrijeme ove datoteke; izrezan dio → prvi sljedeći kadar
  if (!TR || !TR.segmenti.length) return tEp;
  let sljedeci = null;
  for (const [f0, f1, e0, k] of TR.segmenti) {
    const e1 = e0 + (f1 - f0) * k;
    if (tEp >= e0 - 1e-3 && tEp <= e1 + 1e-3) return f0 + (tEp - e0) / k;
    if (e0 > tEp && (sljedeci == null || e0 < sljedeci[0])) sljedeci = [e0, f0];
  }
  return sljedeci ? sljedeci[1] : null;
}
function prebaci(f) {      // druga datoteka u isti trenutak (kamera ↔ program ↔ gotova verzija)
  const v = $("#video");
  const tEp = ODABRANO && TR ? uEpizodi(v.currentTime || 0) : null;
  const svira = !v.paused;
  odaberi(f, svira ? () => v.play().catch(() => {}) : null, tEp);
}
function redoviTraka() {
  if (!TR) return [];
  const r = [];
  if (TR.govori.length) r.push(["govori", "Govori"]);
  if (TR.kadrovi.length) r.push(["kadrovi", "Kamera"]);
  if (TR.pjesme.length) r.push(["pjesme", "Pjesma"]);
  if (TR.teme.length) r.push(["teme", TR.vrijeme === "verzija" ? "Poglavlja" : "Teme"]);
  return r;
}
function legendaTraka() {
  const l = $("#legTrake"); if (!l) return;
  const out = [];
  if (TR && TR.govori.length) {
    const ima = new Set(TR.govori.map((x) => x.g));
    for (const g of TR.govornici.filter((x) => ima.has(x.id)))
      out.push(el("span", {class: "gov"}, el("i", {style: `background:${SPK[g.boja % SPK.length]}`}), g.ime || g.id));
  }
  if (TR && TR.kadrovi.some((k) => k.uloga === "siroki")) out.push(el("span", {}, el("i", {style: "background:#6f7f99"}), "široki kadar"));
  if (TR && TR.pjesme.length) out.push(el("span", {}, el("i", {style: "background:var(--song)"}), "pjesma"));
  if (TR && TR.napomena) out.push(el("span", {class: "small"}, TR.napomena));
  l.replaceChildren(...out);
  for (const id of ["trCijeli", "trDio"]) {
    const c = $("#" + id); if (!c) continue;
    const n = redoviTraka().length, h = id === "trDio" ? 17 : 11;
    c.hidden = !n; c.style.height = n ? (n * h + 2) + "px" : "0";
  }
}
function naTrenutku(t) {   // opis traka u trenutku t (za oblačić)
  if (!TR) return [];
  const u = (xs) => xs.filter((x) => t >= x.od && t < x.do);
  const out = [];
  const g = u(TR.govori);
  if (g.length) out.push([...new Set(g.map((x) => imeGovornika(x.g)))].join(" + ") + " govori");
  const k = u(TR.kadrovi)[0];
  if (k) out.push(k.kamera ? `kamera ${k.kamera.replace(/\.[^.]+$/, "")} (${k.uloga === "krupni" ? "krupni" : k.uloga === "siroki" ? "široki" : k.uloga})` : "crno");
  const p = u(TR.pjesme)[0];
  if (p) out.push(p.id + (p.naziv ? " " + p.naziv : ""));
  const c = u(TR.teme)[0];
  if (c) out.push(c.naslov);
  return out;
}
function crtajTrake(id) {
  const c = $("#" + id); if (!c || c.hidden) return;
  const dpr = window.devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight;
  if (!W || !H) return;
  if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const D = trajanje(); if (!D || !TR) return;
  const veliko = id === "trDio";
  const [a, b] = prozor(veliko ? "valDio" : "valCijeli"), sx = (t) => (t - a) / (b - a) * W;
  const rh = veliko ? 17 : 11, pad = 1;
  g.font = (veliko ? "11px" : "9px") + " system-ui, sans-serif"; g.textBaseline = "middle";
  const redovi = redoviTraka();
  let lijevo = 0;   // tekst komada ne ide ispod naziva reda
  if (veliko) { g.font = "10px system-ui, sans-serif"; lijevo = Math.max(0, ...redovi.map(([, ime]) => g.measureText(ime).width + 8)); }
  g.font = (veliko ? "11px" : "9px") + " system-ui, sans-serif";
  const tekst = (s, x0, x1, y, h, boja_) => {
    if (!veliko) return;
    const w = g.measureText(s).width, p = Math.max(x0, lijevo) + 4;
    if (Math.min(x1, W) - p < w + 4) return;
    g.fillStyle = boja_; g.fillText(s, p, y + h / 2 + .5);
  };
  redovi.forEach(([kljuc], r) => {
    const y = r * rh + pad, h = rh - 2;
    for (const [i, x] of TR[kljuc].entries()) {
      if (x.do < a || x.od > b) continue;
      const x0 = sx(x.od), x1 = Math.max(x0 + 1, sx(x.do));
      let fill, ink = "#fff", s = "";
      if (kljuc === "govori") { fill = bojaGovornika(x.g); s = imeGovornika(x.g); }
      else if (kljuc === "kadrovi") {
        const cam = kameraPoImenu(x.kamera);
        fill = x.kamera ? (cam ? bojaKamere(cam) : (x.uloga === "siroki" ? "#6f7f99" : "#9a9890")) : "#222";
        s = x.kamera ? x.kamera.replace(/\.[^.]+$/, "") : "crno";
      } else if (kljuc === "pjesme") { fill = boja("--song"); s = x.id + (x.naziv ? " · " + x.naziv : ""); }
      else {
        fill = x.vrsta === "pjesma" ? boja("--ok-soft") : x.vrsta === "spica" || /špica/i.test(x.naslov) ? boja("--accent-soft")
          : (i % 2 ? boja("--line") : boja("--chip"));
        ink = boja("--ink"); s = x.naslov;
      }
      g.fillStyle = fill;
      g.fillRect(x0, y, x1 - x0 - (kljuc === "kadrovi" || kljuc === "teme" ? .5 : 0), h);
      tekst(s, x0, x1, y, h, ink);
    }
  });
  if (veliko) {   // naziv reda (lijevo, na podlozi)
    g.font = "10px system-ui, sans-serif";
    redovi.forEach(([, ime], r) => {
      const y = r * rh + pad, w = g.measureText(ime).width + 8;
      g.fillStyle = boja("--panel"); g.globalAlpha = .85; g.fillRect(0, y, w, rh - 2); g.globalAlpha = 1;
      g.fillStyle = boja("--muted"); g.fillText(ime, 4, y + (rh - 2) / 2 + .5);
    });
  }
  const t = $("#video").currentTime || 0;
  g.fillStyle = boja("--accent"); g.fillRect(Math.round(sx(t)) - 1, 0, 2, H);
}
function trajanje() { const v = $("#video"); return (VAL && VAL.trajanje) || (v && isFinite(v.duration) ? v.duration : 0); }
function skokTisina(smjer) {
  if (!VAL || !VAL.tisine.length) return;
  const v = $("#video"), t = v.currentTime;
  const ts = VAL.tisine;
  const PRIJE = 0.4;   // skoči malo prije tišine da se čuje kraj rečenice
  const cilj = smjer > 0 ? ts.find((x) => x.od - PRIJE > t + 0.05) : [...ts].reverse().find((x) => x.od - PRIJE < t - 0.3);
  if (cilj) { KRAJ = null; v.currentTime = Math.max(0, cilj.od - PRIJE); }
}

// ------------------------------------------------------------ valni oblik
const PROZOR = 20;   // s u uvećanom dijelu
function boja(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function prozor(id) {
  const D = trajanje();
  if (id === "valCijeli") return [0, D];
  const t = $("#video").currentTime || 0, w = Math.min(PROZOR, D || PROZOR);
  let a = Math.max(0, t - w * 0.35);
  if (a + w > D) a = Math.max(0, D - w);
  return [a, a + w];
}
function postaviCanvas(id) {
  const osn = id.replace("tr", "val");   // trake dijele prozor i oblačić s valnim oblikom iznad sebe
  const c = $("#" + id), tip = $("#" + osn.replace("val", "tip"));
  const vrijemeNa = (e) => { const r = c.getBoundingClientRect(), [a, b] = prozor(osn); return a + (e.clientX - r.left) / r.width * (b - a); };
  c.addEventListener("click", (e) => { const v = $("#video"); KRAJ = null; v.currentTime = Math.max(0, Math.min(trajanje(), vrijemeNa(e))); });
  c.addEventListener("mousemove", (e) => {
    const t = vrijemeNa(e), r = c.getBoundingClientRect();
    let s = fmtTocno(t);
    const tis = VAL && VAL.tisine.find((x) => t >= x.od && t <= x.do);
    if (tis) s += ` · tišina ${(tis.do - tis.od).toFixed(1).replace(".", ",")} s`;
    for (const x of naTrenutku(t)) s += " · " + x;
    tip.textContent = s; tip.style.display = "block";
    const pw = tip.parentElement.clientWidth, tw = tip.offsetWidth;   // oblačić ne izlazi iz širine valnog oblika
    tip.style.left = Math.max(tw / 2, Math.min(pw - tw / 2, e.clientX - r.left)) + "px";
  });
  c.addEventListener("mouseleave", () => { tip.style.display = "none"; });
  new ResizeObserver(crtaj).observe(c);
}
let crtajZakazano = false;
function crtaj() {
  if (crtajZakazano) return;
  crtajZakazano = true;
  requestAnimationFrame(() => { crtajZakazano = false; crtajCanvas("valCijeli"); crtajCanvas("valDio");
    crtajTrake("trCijeli"); crtajTrake("trDio"); vrijeme(); });
}
function vrijeme() {
  const v = $("#video"); if (!v || !$("#vrijeme")) return;
  $("#legIsj").hidden = !ISJ;
  $("#vrijeme").textContent = `${fmtTocno(v.currentTime || 0)} / ${fmt(trajanje())}`;
  const ima = VAL && VAL.tisine.length;
  $("#prethodna").disabled = $("#sljedeca").disabled = !ima;
  const uz = $("#naredbaUzTekst");
  if (uz && ODABRANO) uz.textContent = `uz ${fmtTocno(v.currentTime || 0)} u ${kratkoIme(ODABRANO)}` + (ISJ_ID ? ` (isječak ${ISJ_ID})` : "");
}
function crtajCanvas(id) {
  const c = $("#" + id); if (!c) return;
  const dpr = window.devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight;
  if (!W || !H) return;
  if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
  const g = c.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const D = trajanje();
  if (!D) return;
  const [a, b] = prozor(id), sx = (t) => (t - a) / (b - a) * W;
  // isječak koji svira
  if (ISJ) { g.fillStyle = boja("--sel"); g.fillRect(sx(ISJ[0]), 0, sx(ISJ[1]) - sx(ISJ[0]), H); }
  // tišine
  if (VAL) {
    g.fillStyle = boja("--silence");
    for (const t of VAL.tisine) {
      if (t.do < a || t.od > b) continue;
      g.fillRect(sx(t.od), 0, Math.max(1, sx(t.do) - sx(t.od)), H);
    }
    if (id === "valDio") {
      g.strokeStyle = boja("--silence-edge"); g.lineWidth = 1;
      g.font = "11px system-ui, sans-serif"; g.fillStyle = boja("--muted"); g.textBaseline = "top";
      for (const t of VAL.tisine) {
        if (t.do < a || t.od > b) continue;
        const x0 = sx(t.od), x1 = sx(t.do);
        g.beginPath(); g.moveTo(x0 + .5, 0); g.lineTo(x0 + .5, H); g.moveTo(x1 - .5, 0); g.lineTo(x1 - .5, H); g.stroke();
        const s = (t.do - t.od).toFixed(1).replace(".", ",") + " s";
        if (x1 - x0 > g.measureText(s).width + 6) g.fillText(s, (x0 + x1) / 2 - g.measureText(s).width / 2, 4);
        g.fillStyle = boja("--muted");
      }
    }
  }
  // valni oblik (simetrično oko sredine)
  if (VAL && VAL.v.length && VAL.korak) {
    const now = $("#video").currentTime || 0;
    const mid = H / 2, amp = (id === "valDio" ? H - 22 : H - 8) / 2;
    const n = VAL.v.length, k = VAL.korak;
    const i0 = Math.max(0, Math.floor(a / k)), i1 = Math.min(n, Math.ceil(b / k));
    const cols = Math.max(1, Math.floor(W));
    const perCol = (i1 - i0) / cols;
    for (const pass of [0, 1]) {
      g.fillStyle = boja(pass === 0 ? "--wave-dim" : "--wave");
      for (let x = 0; x < cols; x++) {
        const t = a + (x + .5) / cols * (b - a);
        if ((pass === 0) !== (t < now)) continue;   // odsvirano tamnije
        let m = 0;
        if (perCol >= 1) { const s = i0 + Math.floor(x * perCol), e = Math.max(s + 1, i0 + Math.floor((x + 1) * perCol)); for (let i = s; i < e && i < n; i++) m = Math.max(m, VAL.v[i]); }
        else m = VAL.v[Math.min(n - 1, Math.floor(t / k))] || 0;
        const h = Math.max(1, m / 100 * amp);
        g.fillRect(x, mid - h, 1, h * 2);
      }
    }
  }
  // oznake vremena u uvećanom dijelu
  if (id === "valDio") {
    g.fillStyle = boja("--muted"); g.font = "10px system-ui, sans-serif"; g.textBaseline = "bottom";
    const korak = (b - a) > 30 ? 10 : 5;
    for (let t = Math.ceil(a / korak) * korak; t <= b; t += korak) { g.fillRect(sx(t), H - 4, 1, 4); g.fillText(fmt(t), sx(t) + 3, H - 1); }
  } else if (id === "valCijeli") {
    const [pa, pb] = prozor("valDio");
    g.strokeStyle = boja("--accent"); g.globalAlpha = .5; g.lineWidth = 1;
    g.strokeRect(sx(pa) + .5, .5, Math.max(2, sx(pb) - sx(pa) - 1), H - 1); g.globalAlpha = 1;
  }
  // glava reprodukcije
  const t = $("#video").currentTime || 0;
  g.fillStyle = boja("--accent"); g.fillRect(Math.round(sx(t)) - 1, 0, 2, H);
}

// ------------------------------------------------------------ naredbe za Claudea (red čekanja, naredbe.py)
let NAR = null, NAR_PID = "", NAR_GEN = 0, narTimer = null;
const IME_STATUSA = {ceka: "čeka Claudea", radi: "Claude radi", gotovo: "gotovo"};
const RECI = "napravi što sam napisao na stranici";
function kratkoIme(f) {
  const m = f.match(/^reel_v(\d+)(_pregled)?\.mp4$/);
  if (m) return `v${m[1]}` + (m[2] ? " (brzi)" : "");
  if (f === "source.mp4") return "izvornoj snimci";
  return f.split("/").pop();
}
function opisKonteksta(k) {
  if (!k || !k.video) return "";
  return (k.vrijeme != null ? `kod ${fmtTocno(k.vrijeme)} u ${kratkoIme(k.video)}` : `u ${kratkoIme(k.video)}`) +
    (k.isjecak ? ` (isječak ${k.isjecak})` : "");
}
function naredbePanel(pid) {
  NAR_PID = pid;
  const ta = el("textarea", {id: "naredbaTekst", maxlength: "1000", "aria-label": "Naredba za Claudea",
    placeholder: pid ? "Npr. makni ovaj dio, skrati na 45 sekundi, napiši tekstove za K2…"
                     : "Npr. napravi reel od klipova u mapi C:/…/Snimke, stil udarno"});
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); posaljiNaredbu(); } });
  const uz = pid ? el("label", {class: "uz small", title: "Claude dobije i video i trenutak koji gledaš (npr. za „makni ovo”)"},
    el("input", {type: "checkbox", id: "naredbaUz", checked: true}), el("span", {id: "naredbaUzTekst"}, "uz trenutak videa")) : null;
  return el("div", {class: "panel naredbe", id: "naredbe"},
    el("h2", {}, "Naredba za Claudea"), ta,
    el("div", {class: "red"}, uz, el("button", {class: "posalji", id: "naredbaPosalji", title: "Ctrl+Enter", onclick: () => posaljiNaredbu()},
      "Pošalji Claudeu")),
    el("div", {id: "naredbeSavjet"}), el("ul", {class: "nar-lista", id: "naredbeLista"}));
}
async function ucitajNaredbe() {
  const gen = NAR_GEN, pid = NAR_PID;
  clearTimeout(narTimer);
  if (document.visibilityState !== "hidden" || !NAR) {
    try {
      const d = await api(`/api/naredbe${pid ? "?p=" + pid : ""}`);
      if (gen !== NAR_GEN || !$("#naredbeLista")) return;
      primiNaredbe(d);
    } catch (e) { /* stranica je možda zaustavljena; probaj opet */ }
  }
  if (gen !== NAR_GEN) return;
  const otvorene = NAR && NAR.naredbe.some((n) => n.status !== "gotovo");
  narTimer = setTimeout(ucitajNaredbe, otvorene ? 3000 : 15000);
}
function primiNaredbe(d) {
  const staro = new Map((NAR ? NAR.naredbe : []).map((n) => [n.id, n.status]));
  const gotove = NAR ? d.naredbe.filter((n) => n.status === "gotovo" && staro.has(n.id) && staro.get(n.id) !== "gotovo") : [];
  NAR = d;
  crtajNaredbe();
  if (gotove.length) {
    const n = gotove[gotove.length - 1];
    poruka(`Claude: ${n.id} gotovo` + (n.odgovor ? ` — ${n.odgovor.slice(0, 120)}` : ""));
    if (P && $(".mat")) osvjeziProjekt();
  }
}
function crtajNaredbe() {
  const lst = $("#naredbeLista"); if (!lst || !NAR) return;
  // Claude radi → čekaju → gotove; unutar toga najnovija gore
  const red = {radi: 0, ceka: 1, gotovo: 2}, broj = (n) => parseInt(n.id.slice(1), 10) || 0;
  const ns = [...NAR.naredbe].sort((a, b) => (red[a.status] - red[b.status]) || (broj(b) - broj(a)));
  lst.replaceChildren(...ns.map((n) => el("li", {class: n.status, "data-id": n.id},
    el("div", {class: "gl"}, el("span", {class: "tx"}, n.tekst), el("span", {class: "st " + n.status}, IME_STATUSA[n.status] || n.status)),
    el("div", {class: "meta"},
      !NAR_PID && n.pid ? [el("a", {href: `#/p/${n.pid}`}, n.naziv || "projekt"), " · "] : null,
      [n.id, datum(n.vrijeme), opisKonteksta(n.kontekst)].filter(Boolean).join(" · "),
      n.status === "ceka" ? [" ", el("button", {class: "povuci", title: "Claude je još nije počeo", onclick: (e) => povuciNaredbu(n.id, e.currentTarget)}, "Povuci")] : null),
    n.odgovor ? el("div", {class: "odg"}, el("b", {}, "Claude: "), n.odgovor) : null)));
  const ceka = NAR.naredbe.filter((n) => n.status === "ceka").length;
  const malo = ceka % 10 >= 2 && ceka % 10 <= 4 && !(ceka % 100 >= 12 && ceka % 100 <= 14);
  const sav = $("#naredbeSavjet");
  sav.replaceChildren(...(ceka ? [el("div", {class: "savjet-nar"},
    el("span", {}, `${ceka === 1 ? "Naredba čeka" : ceka + (malo ? " naredbe čekaju" : " naredbi čeka")} — reci Claudeu: „${RECI}”`),
    el("button", {onclick: (e) => kopiraj(RECI, e.currentTarget)}, "Kopiraj"))] : []));
}
async function posaljiNaredbu() {
  const ta = $("#naredbaTekst"), btn = $("#naredbaPosalji");
  const tekst = ta.value.trim();
  if (!tekst) { poruka("Napiši naredbu.", true); ta.focus(); return; }
  const tijelo = {tekst, p: NAR_PID};
  const v = $("#video");
  if (NAR_PID && ODABRANO && $("#naredbaUz") && $("#naredbaUz").checked) {
    tijelo.kontekst = {video: ODABRANO, vrijeme: v ? v.currentTime || 0 : 0};
    if (ISJ_ID) tijelo.kontekst.isjecak = ISJ_ID;
  }
  btn.disabled = true;
  const d = await post("/api/naredba", tijelo);
  btn.disabled = false;
  if (!d.ok) { poruka("Nije poslano: " + d.greska, true); return; }
  ta.value = "";
  primiNaredbe(d);
  poruka(`${d.id} poslano — reci Claudeu: „${RECI}”`);
  ucitajNaredbe();
}
async function povuciNaredbu(id, btn) {
  if (btn) btn.disabled = true;
  const d = await post(`/api/naredba/${id}/povuci`, {p: NAR_PID});
  if (!d.ok) { poruka("Nije povučeno: " + d.greska, true); if (btn) btn.disabled = false; ucitajNaredbe(); return; }
  primiNaredbe(d);
  poruka(`${id} povučeno`);
}
async function post(path, tijelo) {
  try {
    const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-Shofe": "1"}, body: JSON.stringify(tijelo)});
    return await r.json().catch(() => ({ok: false, greska: `greška ${r.status}`}));
  } catch (e) { return {ok: false, greska: "stranica ne odgovara — je li Shofe pokrenut?"}; }
}
async function osvjeziProjekt() {
  // Claude je nešto napravio (nova verzija, isječci…): osvježi materijale i isječke, video ostaje
  let d;
  try { d = await api(`/api/projekt/${P.id}`); } catch (e) { return; }
  if (!P || d.id !== P.id || !$(".mat")) return;
  P = d;
  $(".mat").replaceChildren(...materijali());
  for (const li of document.querySelectorAll("#videi li, #izvori li")) li.classList.toggle("akt", li.dataset.f === ODABRANO);
  const scroll = $(".isj").scrollTop;
  $(".isj").replaceChildren(...isjecciPanel().filter(Boolean));
  $(".isj").scrollTop = scroll;
  osvjeziRadnje();
}
function osvjeziRadnje() {
  const staro = $("#radnje");
  if (!staro || !P) return;
  const otv = staro.querySelector("details") && staro.querySelector("details").open;
  staro.replaceWith(radnjePanel());
  crtajPosao();
  if (otv && $("#radnje details")) $("#radnje details").open = true;
}

document.addEventListener("keydown", (e) => {
  const v = $("#video");
  if (!v || e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
  if (e.key === " ") { e.preventDefault(); v.paused ? v.play() : v.pause(); }
  else if (e.key === "ArrowLeft") { v.currentTime = Math.max(0, v.currentTime - (e.shiftKey ? 5 : 1)); }
  else if (e.key === "ArrowRight") { v.currentTime = Math.min(trajanje(), v.currentTime + (e.shiftKey ? 5 : 1)); }
  else if (e.key === "[") skokTisina(-1);
  else if (e.key === "]") skokTisina(1);
});

// ------------------------------------------------------------ radnje bez Claudea (poslovi.py): render, brzi pregled, isječci
let POSAO = null, posTimer = null, POSAO_ZADNJE = null;
const RADNJE = ["render", "pregled", "isjecci"];
function radnjePanel() {
  const r = P.radnje || {};
  const gumbi = RADNJE.filter((v) => r[v]).map((v) => {
    const x = r[v];
    const n = v === "isjecci" && x.odobreno && x.odobreno.length
      ? `${x.naziv} (${x.oznaka || x.odobreno.length})` : x.naziv;
    return el("button", {class: "radnja" + (v === "render" ? " glavni" : ""), "data-v": v, title: x.moze ? x.opis : x.zasto,
      disabled: !x.moze, onclick: (e) => pokreniPosao(v, e.currentTarget)}, n);
  });
  // zašto gumb ne radi: render ima prednost (bez njega ni isječci); isječci samo ako ima isječaka
  const zasto = [];
  if (r.render && !r.render.moze) zasto.push(r.render.zasto);
  else if (r.isjecci && !r.isjecci.moze && P.isjecci_popis.length) zasto.push("Isječci: " + r.isjecci.zasto);
  return el("div", {class: "panel radnje", id: "radnje"},
    el("h2", {}, "Napravi bez Claudea"),
    el("div", {class: "gumbi"}, gumbi),
    zasto.length ? el("ul", {class: "zasto"}, zasto.map((z) => el("li", {}, z))) : null,
    el("div", {id: "posao"}));
}
function trajanjeTekst(s) {
  if (s == null) return "";
  s = Math.round(s);
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
}
function procjena(s) {
  if (s == null) return "";
  if (s < 50) return "još manje od minute";
  return `još oko ${Math.round(s / 60)} min`;
}
async function ucitajPosao() {
  clearTimeout(posTimer);
  try { primiPosao((await api("/api/posao")).posao); } catch (e) { /* stranica ne radi; probaj kasnije */ }
  posTimer = setTimeout(ucitajPosao, POSAO && POSAO.stanje === "radi" ? 1000 : 10000);
}
function primiPosao(p) {
  const prije = POSAO_ZADNJE;
  POSAO = p;
  POSAO_ZADNJE = p ? p.id + ":" + p.stanje : null;
  if (prije && p && prije === p.id + ":radi" && p.stanje !== "radi") zavrsen(p);
  crtajPosao();
}
function zavrsen(p) {
  if (p.stanje === "gotovo") poruka(`${p.naziv} gotov` + (p.rezultat.length ? `: ${p.rezultat.map((f) => f.split("/").pop()).join(", ")}` : ""));
  else if (p.stanje === "greska") poruka(`${p.naziv} nije uspio`, true);
  if (P && $(".mat") && p.pid === P.id) osvjeziProjekt();
}
function crtajPosao() {
  const p = POSAO, chip = $("#posaoChip");
  if (chip) {
    const radi = p && p.stanje === "radi";
    chip.hidden = !radi;
    if (radi) {
      chip.textContent = `${p.naziv} · ${p.projekt_ime}` + (p.udio != null ? ` · ${Math.floor(p.udio * 100)} %` : " · radi");
      chip.href = p.pid ? `#/p/${p.pid}` : "#/";
      chip.title = p.faza || "";
    }
  }
  const box = $("#posao");
  if (!box || !P) return;
  const radiDrugdje = p && p.stanje === "radi" && p.pid !== P.id;
  for (const b of document.querySelectorAll("#radnje .radnja")) {
    const x = (P.radnje || {})[b.dataset.v];
    b.disabled = !x || !x.moze || (p && p.stanje === "radi");
  }
  if (!p || (p.pid !== P.id && !radiDrugdje)) { box.replaceChildren(); return; }
  if (radiDrugdje) {
    box.replaceChildren(el("div", {class: "posao"}, el("div", {class: "gl"},
      el("span", {}, `Radi ${p.naziv.toLowerCase()} za projekt `, el("a", {href: `#/p/${p.pid}`}, p.projekt_ime),
        " — novi posao kad on završi."))));
    return;
  }
  const kraj = p.stanje !== "radi";
  const dio = [];
  dio.push(el("div", {class: "gl"}, el("b", {}, p.naziv), el("span", {class: "status-posla"}, p.ime_stanja),
    el("span", {class: "t"}, (kraj ? "trajalo " : "") + trajanjeTekst(p.proteklo))));
  if (!kraj) {
    const traka = el("div", {class: "traka" + (p.udio == null ? " neodredeno" : ""), role: "progressbar",
      "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": p.udio == null ? null : String(Math.floor(p.udio * 100))},
      el("i", {style: `width:${p.udio == null ? 30 : Math.max(1, p.udio * 100)}%`}));
    dio.push(traka);
    const k = p.koraka > 1 ? `isječak ${p.korak} od ${p.koraka} · ` : "";
    dio.push(el("div", {class: "faza"}, k + (p.faza || "pokrećem…") +
      (p.udio != null ? ` · ${Math.floor(p.udio * 100)} %` : "") + (p.preostalo != null ? ` · ${procjena(p.preostalo)}` : "")));
    dio.push(el("div", {class: "red"}, el("span", {class: "muted small"}, "Možeš gledati i raditi dalje; Claude za to vrijeme ne pokreće drugi render."),
      el("span", {class: "desno"}, el("button", {class: "zaustavi", onclick: (e) => zaustaviPosao(p.id, e.currentTarget)}, "■ Zaustavi"))));
  } else {
    if (p.stanje === "greska") dio.push(el("div", {class: "gr"}, p.greska || "nije uspjelo"));
    if (p.poruka) dio.push(el("div", {class: "faza"}, p.poruka));
    const rez = p.stanje === "gotovo" && p.rezultat.length ? el("div", {class: "rez"}, "Novo:", p.rezultat.map((f) => el("button", {title: f,
        onclick: () => { if (P.videi.some((v) => v.datoteka === f)) odaberi(f); else osvjeziProjekt().then(() => odaberi(f)); }},
        "▶ " + kratkoIme(f)))) : null;
    const gumbi = [];
    if (p.stanje === "greska") gumbi.push(el("button", {onclick: (e) => greskaClaudeu(p, e.currentTarget)}, "Pošalji Claudeu"));
    gumbi.push(el("button", {onclick: (e) => makniPosao(p.id, e.currentTarget)}, "U redu"));
    dio.push(el("div", {class: "red"}, rez, el("span", {class: "desno"}, gumbi)));
  }
  if (p.ispis && p.ispis.length) {
    const otv = box.querySelector("details") && box.querySelector("details").open;
    dio.push(el("details", {open: otv || null}, el("summary", {}, "Ispis alata"), el("pre", {}, p.ispis.join("\n"))));
  }
  box.replaceChildren(el("div", {class: "posao " + p.stanje, "data-stanje": p.stanje}, dio));
}
async function pokreniPosao(v, btn) {
  if (btn) btn.disabled = true;
  const d = await post("/api/posao", {p: P.id, vrsta: v});
  if (!d.ok) { poruka("Nije pokrenuto: " + d.greska, true); primiPosao(d.posao || POSAO); return; }
  primiPosao(d.posao);
  ucitajPosao();
}
async function zaustaviPosao(id, btn) {
  if (btn) { btn.disabled = true; btn.textContent = "Zaustavljam…"; }
  const d = await post(`/api/posao/${id}/zaustavi`, {});
  if (!d.ok) poruka("Nije zaustavljeno: " + d.greska, true);
  else poruka("Zaustavljeno" + (d.posao && d.posao.poruka ? ` — ${d.posao.poruka}` : ""));
  POSAO_ZADNJE = null;   // zaustavljeno nije „gotovo”: bez poruke o završetku
  primiPosao(d.posao || null);
  if (P && $(".mat")) osvjeziProjekt();
  ucitajPosao();
}
async function makniPosao(id, btn) {
  if (btn) btn.disabled = true;
  const d = await post(`/api/posao/${id}/makni`, {});
  if (!d.ok) poruka(d.greska, true);
  primiPosao(null);
}
async function greskaClaudeu(p, btn) {
  if (btn) btn.disabled = true;
  const tekst = `${p.naziv} sa stranice nije uspio: ${(p.greska || "").slice(0, 600)} — pogledaj što je krivo i popravi.`;
  const d = await post("/api/naredba", {tekst, p: P.id});
  if (!d.ok) { poruka("Nije poslano: " + d.greska, true); if (btn) btn.disabled = false; return; }
  primiNaredbe(d);
  poruka(`${d.id} poslano — reci Claudeu: „${RECI}”`);
  await makniPosao(p.id);
}

// ------------------------------------------------------------ usmjeravanje
function ruta() {
  NAR_GEN++; clearTimeout(narTimer); NAR = null;
  const m = location.hash.match(/^#\/p\/([0-9a-f]+)/);
  if (m) projekt(m[1]); else pocetna();
}
window.addEventListener("hashchange", ruta);
ruta();
ucitajPosao();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main() or 0)
