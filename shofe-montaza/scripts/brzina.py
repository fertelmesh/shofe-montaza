"""M7.1b: koliko brzo ovo računalo napravi kartu videa (doctor.py --brzina).

  python doctor.py --brzina                     uzorak od 2 min iz zapamćenog projekta s najviše govora
  python doctor.py --brzina "C:/Videi/ep12.mp4" uzorak iz te snimke (ili mape projekta)
  python doctor.py --brzina --model small       izmjeri drugi model (skida ga prvi put)

Izreže uzorak govora (zadano 2 min), na njemu pokrene prave korake karte (transkripcija serijski i
skupno, govornici, analiza, nastupi), izmjeri vrijeme svakog i procijeni kartu za epizodu od 60 min.
Cilj iz SPEC-a: ≤ 20 min. Kad cilj nije dostižan, preporuči model. Rezultat ide i u
%LOCALAPPDATA%/Shofe/brzina.json (zadnjih 10 mjerenja). Uzorak se na kraju obriše.

M7.4c: na Intel/AMD procesoru skupna transkripcija se izmjeri i s drugom bibliotekom za množenje matrica
(MKL ↔ oneDNN, vidi procesor.py). Ako je druga barem 10 % brža, zapamti se za ovaj procesor
(%LOCALAPPDATA%/Shofe/transkripcija.json) i transcribe.py je odonda koristi sam.

M7.5b4c3c2: epizoda (≥ 5 min) se zadano transkribira Parakeetom (`transcribe.py --motor auto`). Kad je Parakeet
spreman (onnx-asr + skinut model), izmjeri se i on, a karta za 60 min računa se s njim (kao što će raditi
epizoda); whisper ostaje u tablici za reel. Model Parakeeta (~2,6 GB) se ovdje ne skida — skine ga prva epizoda.
"""
import datetime as _dt
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import procesor
from common import data_dir, ffmpeg, ffprobe, fmt_time, load_json, save_json, version

SCRIPTS = Path(__file__).resolve().parent
UZORAK = 120.0          # zadana duljina uzorka (s)
MIN_UZORAK = 30.0       # kraći uzorak ne daje smislenu procjenu
SAT = 3600.0            # procjena za epizodu od 60 min
CILJ = 20 * 60.0        # SPEC modul 2: karta za 60 min u ≤ 20 min
TOLERANCIJA = 1.5       # do 1,5× cilja ostajemo na turbu (točnost je važnija od 10 min)
MALO_GOVORA = 0.35      # uzorak s manje govora daje preoptimističnu procjenu transkripcije
# Odnos brzine na procesoru u odnosu na large-v3-turbo (> 1 = brži). Procjena iz objavljenih mjerenja
# (ODLUKE.md, M7.1b): small ~2× brži, medium ~1,3–1,6× SPORIJI (24 sloja dekodera naspram 4 u turbu).
ODNOS = {"large-v3-turbo": 1.0, "turbo": 1.0, "large-v3": 0.4, "medium": 0.7, "small": 2.0, "base": 3.5}
KORACI = [  # (ključ, naziv za ispis, skripta, argumenti)
    ("serijski", "transkripcija serijski", "transcribe.py", ["--nacin", "serijski"]),
    ("skupno", "transkripcija skupno", "transcribe.py", ["--nacin", "skupno"]),
    # M7.4c: ista skupna transkripcija s drugom bibliotekom (MKL ↔ oneDNN); samo na Intel/AMD procesoru
    ("druga", "skupno, druga biblioteka", "transcribe.py", ["--nacin", "skupno"]),
    # M7.5b4c3c2: zadani motor za epizodu (≥ 5 min); samo kad je model već skinut (parakeet_spreman)
    ("parakeet", "transkripcija Parakeet", "transcribe.py", ["--motor", "parakeet", "--nacin", "skupno"]),
    # uzorak je kratak, a epizoda duga: govornici na uzorku rade s pomakom prozora kao na epizodi
    ("govornici", "govornici", "govornici.py", ["--korak", "2.5"]),
    # i analiza: slika bez B-sličica kao na snimci ≥ 5 min (M7.4b)
    ("analiza", "analiza (zvuk + slika)", "analyze.py", ["--brzo"]),
    ("nastupi", "nastupi (pjesme)", "nastupi.py", []),
]


class Greska(Exception):
    pass


def fmt_min(s):
    """Kratko trajanje za ljude: „45 s", „3 min 10 s", „27 min", „1 h 05 min"."""
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s} s"
    if s < 600:
        return f"{s // 60} min {s % 60:02d} s"
    m = (s + 30) // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


def fmt_x(x):
    return f"{x:.1f}×".replace(".", ",") if x else "–"


# ---------------------------------------------------------------- izvor i uzorak

def prozor(words, trajanje, duljina=UZORAK, korak=10.0):
    """Početak prozora od `duljina` sekundi s najviše izgovorenih riječi (bez prvih 30 s ako se da:
    na početku se često namješta kamera). Bez riječi: četvrtina snimke."""
    if trajanje <= duljina:
        return 0.0
    kraj = trajanje - duljina
    prvi = 30.0 if kraj > 30.0 else 0.0
    if not words:
        return round(min(kraj, max(prvi, trajanje * 0.25)), 1)
    starts = sorted(float(w["s"]) for w in words if "s" in w)
    best, best_n = prvi, -1
    t = prvi
    import bisect
    while t <= kraj + 1e-6:
        n = bisect.bisect_left(starts, t + duljina) - bisect.bisect_left(starts, t)
        if n > best_n:
            best, best_n = t, n
        t += korak
    return round(best, 1)


def trajanje_datoteke(path):
    r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                        "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise Greska(f"ffprobe ne može pročitati {path}")
    import json
    d = json.loads(r.stdout or "{}")
    vrste = {s.get("codec_type") for s in d.get("streams", [])}
    return float((d.get("format") or {}).get("duration") or 0), "video" in vrste, "audio" in vrste


def _rijeci(proj):
    p = Path(proj) / "transcript.json"
    try:
        return load_json(p).get("words") or [] if p.is_file() else []
    except (ValueError, OSError):
        return []


def kandidati_projekti():
    """Zapamćeni projekti sa source.mp4: [(projekt, ocjena)] — prednost epizodi s više govornika,
    pa projektu s transkriptom, pa duljoj snimci."""
    try:
        import stranica
        projekti = [p for _id, p in stranica.nadi_projekte()]
    except Exception:  # noqa: BLE001  (registar pokvaren ili ga nema)
        return []
    out = []
    for p in projekti[:40]:
        src = p / "source.mp4"
        if not src.is_file():
            continue
        words = _rijeci(p)
        dur = words[-1]["e"] if words else 0.0
        ocjena = (1 if (p / "govornici.json").is_file() else 0, 1 if words else 0, dur)
        out.append((p, ocjena))
    out.sort(key=lambda x: x[1], reverse=True)
    return [p for p, _ in out]


def nadi_izvor(arg=None, duljina=UZORAK):
    """(datoteka, projekt ili None, riječi). arg = video/zvuk ili mapa projekta; bez arg-a zapamćeni projekt
    koji je barem malo dulji od uzorka."""
    if arg:
        p = Path(arg)
        if p.is_dir():
            if not (p / "source.mp4").is_file():
                raise Greska(f"u mapi {p} nema source.mp4 (to nije Shofe projekt). Daj put do snimke.")
            return p / "source.mp4", p, _rijeci(p)
        if p.is_file():
            return p, None, []
        raise Greska(f"nema datoteke ni mape {p}")
    kratki = None
    for proj in kandidati_projekti():
        try:
            dur, _v, a = trajanje_datoteke(proj / "source.mp4")
        except Greska:
            continue
        if not a:
            continue
        if dur >= min(duljina, 90.0):
            return proj / "source.mp4", proj, _rijeci(proj)
        kratki = kratki or proj
    if kratki:
        return kratki / "source.mp4", kratki, _rijeci(kratki)
    raise Greska("nisam našao nijedan projekt sa snimkom. Daj snimku s govorom (najbolje epizodu):\n"
                 '  python doctor.py --brzina "C:/put/do/epizode.mp4"')


def napravi_uzorak(izvor, od, duljina, mapa, iz_projekta):
    """Uzorak kao Shofe projekt (mapa/source.mp4). Iz projekta se samo izreže (snimka je već pripremljena),
    sirova snimka s kamere se smanji na ≤ 1920 px i kodira kao u prepare.py (x264 veryfast, s B-sličicama:
    analiza ih na dugoj snimci preskače, M7.4b), zvuk bez slike dobije crnu sliku."""
    mapa.mkdir(parents=True, exist_ok=True)
    out = mapa / "source.mp4"
    _dur, ima_video, ima_zvuk = trajanje_datoteke(izvor)
    if not ima_zvuk:
        raise Greska(f"{izvor} nema zvuka")
    pocetak = ["-ss", f"{od:.2f}", "-t", f"{duljina:.2f}"]
    if iz_projekta and ima_video:
        cmd = [ffmpeg(), "-nostdin", "-y", "-loglevel", "error", *pocetak, "-i", str(izvor),
               "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", str(out)]
    elif ima_video:
        cmd = [ffmpeg(), "-nostdin", "-y", "-loglevel", "error", *pocetak, "-i", str(izvor),
               "-map", "0:v:0", "-map", "0:a:0",
               "-vf", "scale=w='min(iw,1920)':h='min(ih,1920)':force_original_aspect_ratio=decrease,"
                      "scale=trunc(iw/2)*2:trunc(ih/2)*2",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "160k", str(out)]
    else:
        # crna slika ograničena na duljinu uzorka: samo -shortest zna pod opterećenjem prebaciti i 5 s
        # (ffmpeg kodira sliku unaprijed), pa bi uzorak bio dulji od traženog
        cmd = [ffmpeg(), "-nostdin", "-y", "-loglevel", "error", *pocetak, "-i", str(izvor),
               "-f", "lavfi", "-i", f"color=c=black:s=640x360:r=25:d={duljina:.2f}", "-map", "1:v:0",
               "-map", "0:a:0", "-shortest", "-t", f"{duljina:.2f}", "-c:v", "libx264", "-preset", "ultrafast",
               "-c:a", "aac", "-b:a", "160k", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not out.is_file():
        raise Greska(f"ne mogu izrezati uzorak iz {izvor}: {r.stderr.strip()[-300:]}")
    dur, _v, _a = trajanje_datoteke(out)
    if dur < MIN_UZORAK * 0.9:
        raise Greska(f"uzorak je prekratak ({dur:.0f} s). Treba snimka od barem {MIN_UZORAK:.0f} s s govorom.")
    return dur


# ---------------------------------------------------------------- mjerenje

PREKINUTO = -9          # izlazni kod koraka zaustavljenog zbog `najdulje`


def pokreni(skripta, args, najdulje=None):
    """Pokreni korak kao pravi alat (isti proces kao kad ga pokrene Claude). (izlazni kod, sekunde, ispis).
    `najdulje` s: korak se zaustavi i vrati PREKINUTO (druga biblioteka koja je očito sporija)."""
    t0 = time.perf_counter()
    try:
        r = subprocess.run([sys.executable, str(SCRIPTS / skripta), *map(str, args)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"),
                           timeout=najdulje)
    except subprocess.TimeoutExpired:
        return PREKINUTO, time.perf_counter() - t0, ""
    return r.returncode, time.perf_counter() - t0, (r.stdout or "") + (r.stderr or "")


def pripremi_modele(ispis=print):
    """Mali modeli za govornike, glazbu i smijeh skinu se prije mjerenja (skidanje ne smije ući u vrijeme)."""
    try:
        import govornici
        govornici.ensure_models()
        import nastupi
        nastupi.ensure_model()
        import smijeh
        smijeh.ensure_model()
    except (SystemExit, Exception) as e:  # noqa: BLE001
        ispis(f"  (modeli za govornike/glazbu nisu skinuti: {e}; ti koraci će to pokušati sami)")


def biblioteke_za(cpu):
    """(zadana, druga) za usporedbu na ovom procesoru, ili None (ARM/nepoznat: nema dvije biblioteke)."""
    if (cpu or {}).get("proizvodjac") not in ("Intel", "AMD"):
        return None
    zad = procesor.zadana_biblioteka(cpu["proizvodjac"])
    return zad, procesor.druga(zad)


def parakeet_spreman():
    """(spreman, razlog): Parakeet fp32 se mjeri samo kad su onnx-asr i model već tu (bez skidanja ~2,6 GB)."""
    try:
        import onnx_asr  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "onnx-asr"
    try:
        import parakeet
        m = parakeet.mapa_modela(None, "fp32")
        if all((m / f).exists() for f in parakeet.DATOTEKE_FP32):
            return True, None
    except Exception:  # noqa: BLE001
        pass
    return False, "model"


def izmjeri(uzorak, model="large-v3-turbo", pokreni=pokreni, ispis=print, biblioteke=None, parakeet=False):
    """Pokreni sve korake na uzorku. {ključ: {sekundi, start, ok, greska, …}} — `start` je vrijeme
    pokretanja Pythona i učitavanja paketa (`skripta --help`), ne raste s duljinom snimke.
    `biblioteke` = (zadana, druga): serijski i skupno idu izričito sa zadanom (ne sa zapamćenom), „druga"
    skupno s drugom; None = bez usporedbe biblioteka. `parakeet` = izmjeri i Parakeet (na procesoru)."""
    rez = {}
    startovi = {}
    for kljuc, naziv, skripta, args in KORACI:
        if kljuc == "druga":
            if not biblioteke or (rez.get("skupno") or {}).get("uredaj") not in (None, "cpu") \
                    or not (rez.get("skupno") or {}).get("ok"):
                continue
            naziv = f"skupno, {procesor.NAZIV[biblioteke[1]]}"
        if kljuc == "parakeet" and (not parakeet or (rez.get("skupno") or {}).get("uredaj") not in (None, "cpu")):
            continue
        if skripta not in startovi:
            _rc, s, _o = pokreni(skripta, ["--help"])
            startovi[skripta] = s
        args = (["--model", model] + args) if skripta == "transcribe.py" else list(args)
        # whisper redci: zadan --model = whisper i kad bi --motor auto inače izabrao Parakeet
        if skripta == "transcribe.py" and biblioteke:
            args += ["--biblioteka", biblioteke[1] if kljuc == "druga" else biblioteke[0]]
        ispis(f"  {naziv} ...", end="", flush=True)
        if kljuc == "druga":
            # CI (AMD EPYC, turbo): MKL 6× sporiji od oneDNN — ne čekati minute za izbor koji ionako ne prolazi
            najdulje = max(60.0, 2.0 * float(rez["skupno"]["sekundi"]))
            rc, sek, out = pokreni(skripta, [uzorak, *args], najdulje=najdulje)
        else:
            rc, sek, out = pokreni(skripta, [uzorak, *args])
        m = {"sekundi": round(sek, 2), "start": round(startovi[skripta], 2), "ok": rc == 0}
        if rc == PREKINUTO:
            m.update(prekinuto=True, greska=f"zaustavljeno nakon {fmt_min(sek)} — više od 2× sporije")
            ispis(f" {m['greska']}")
        elif rc != 0:
            m["greska"] = (out.strip().splitlines() or ["?"])[-1][:200]
            ispis(f" nije uspjelo ({m['greska']})")
        else:
            if skripta == "transcribe.py":
                try:
                    t = load_json(Path(uzorak) / "transcript.json")
                    o = t.get("obrada") or {}
                    m.update(transkripcija=o.get("sekundi"), uredaj=o.get("uredaj"), niti=o.get("niti"),
                             biblioteka=o.get("biblioteka"), motor=o.get("motor"),
                             mreza=(o.get("mreza") or {}).get("dijelova"),
                             skupina=o.get("skupina"), nacin=o.get("nacin"), rijeci=len(t.get("words") or []),
                             govor=round(sum(max(0.0, w["e"] - w["s"]) for w in t.get("words") or []), 1))
                except (ValueError, OSError, KeyError, TypeError):
                    pass
                ispis(f" {fmt_min(m.get('transkripcija') or sek)}")
            else:
                ispis(f" {fmt_min(sek)}")
        rez[kljuc] = m
    return rez


def procjena(mjerenja, trajanje, sat=SAT):
    """Procjena za snimku od `sat` sekundi iz mjerenja na uzorku od `trajanje` sekundi.
    Transkripcija: bolji od dva načina × (sat/uzorak) + učitavanje modela (jednom). Ostali koraci:
    (vrijeme − pokretanje Pythona) × (sat/uzorak) + pokretanje. Linearno — govornici rastu malo brže
    (grupiranje glasova), ali na 60 min to su sekunde."""
    k = sat / trajanje
    out = {"koraci": {}, "trajanje_uzorka": round(trajanje, 1)}
    trans = {}
    ucitavanje = None
    pk = mjerenja.get("parakeet") or {}
    if pk.get("ok") and pk.get("transkripcija") is not None:
        # M7.5b4c3c2: epizoda ide Parakeetom (--motor auto) → karta s njim; učitavanje modela je njegovo
        t = max(0.01, float(pk["transkripcija"]))
        load = max(0.0, float(pk["sekundi"]) - t)
        out["koraci"]["parakeet"] = {"sat": round(t * k + load, 1), "brzina": round(trajanje / t, 2)}
        out["parakeet"] = {"nacin": "parakeet", "sat": out["koraci"]["parakeet"]["sat"], "ucitavanje": round(load, 1)}
    for kljuc in ("serijski", "skupno", "druga"):
        m = mjerenja.get(kljuc) or {}
        if not m.get("ok") or m.get("transkripcija") is None:
            continue
        t = max(0.01, float(m["transkripcija"]))
        load = max(0.0, float(m["sekundi"]) - t)
        ucitavanje = load if ucitavanje is None else min(ucitavanje, load)
        trans[kljuc] = t
    for kljuc, t in trans.items():
        out["koraci"][kljuc] = {"sat": round(t * k + (ucitavanje or 0.0), 1), "brzina": round(trajanje / t, 2)}
    if trans:
        # druga biblioteka ulazi u procjenu samo kad bi je transcribe.py stvarno koristio (≥ 10 % brža)
        izbor = {k: v for k, v in trans.items()
                 if k != "druga" or trans.get("skupno", 0) / v >= procesor.BOLJE_BAREM}
        bolji = min(izbor, key=izbor.get)
        out["transkripcija"] = {"nacin": bolji, "sat": out["koraci"][bolji]["sat"],
                                "ucitavanje": round(ucitavanje or 0.0, 1)}
        if "serijski" in trans and "skupno" in trans:
            out["transkripcija"]["skupno_ubrzanje"] = round(trans["serijski"] / trans["skupno"], 2)
        if "skupno" in trans and "druga" in trans:
            out["transkripcija"]["druga_ubrzanje"] = round(trans["skupno"] / trans["druga"], 2)
    ostalo = 0.0
    for kljuc in ("govornici", "analiza", "nastupi"):
        m = mjerenja.get(kljuc) or {}
        if not m.get("ok"):
            continue
        start = min(float(m.get("start") or 0.0), float(m["sekundi"]))
        rad = float(m["sekundi"]) - start
        s = rad * k + start
        out["koraci"][kljuc] = {"sat": round(s, 1), "brzina": round(trajanje / rad, 1) if rad > 0 else None}
        ostalo += s
    out["ostalo"] = round(ostalo, 1)
    if "parakeet" in out:
        if "transkripcija" in out:
            out["whisper"] = out["transkripcija"]
            out["karta_whisper"] = round(out["whisper"]["sat"] + ostalo, 1)
            out["parakeet"]["ubrzanje"] = round(out["whisper"]["sat"] / max(0.1, out["parakeet"]["sat"]), 2)
        out["transkripcija"] = out["parakeet"]
    out["karta"] = round(out["transkripcija"]["sat"] + ostalo, 1) if "transkripcija" in out else None
    m = mjerenja.get("skupno") or mjerenja.get("serijski") or {}
    if m.get("govor") is not None:
        out["udio_govora"] = round(float(m["govor"]) / trajanje, 2)
    return out


def preporuka(pr, model="large-v3-turbo", uredaj="cpu", cilj=CILJ):
    """Redci preporuke (hrvatski) + kratka oznaka: turbo / small / pozadina / gpu / ?"""
    if not pr.get("karta"):
        return "?", ["Transkripcija nije uspjela, pa karta nije procijenjena (pogledaj grešku iznad)."]
    karta, ostalo = pr["karta"], pr["ostalo"]
    t = pr["transkripcija"]
    redci = []
    if t["nacin"] == "serijski" and t.get("skupno_ubrzanje") and t["skupno_ubrzanje"] < 0.9:
        redci.append("Skupna obrada je ovdje sporija od serijske: za duge snimke koristi "
                     "transcribe.py --nacin serijski.")
    mjereni = ODNOS.get(model, 1.0)
    if t["nacin"] == "parakeet":
        kw = pr.get("karta_whisper")
        sw = f" (samo whisperom ~{fmt_min(kw)})" if kw else ""
        if karta <= cilj:
            redci.insert(0, f"Cilj (≤ {fmt_min(cilj)}) dostignut: epizoda ide Parakeetom (zadano za snimke ≥ 5 min), "
                            f"karta za 60 min ~{fmt_min(karta)}{sw}. Reel ostaje na {model}.")
            return "parakeet", redci
        redci.insert(0, f"I s Parakeetom (zadano za snimke ≥ 5 min) karta za 60 min je ~{fmt_min(karta)}{sw} — "
                        f"pusti epizodu u pozadini (npr. preko noći).")
        return "pozadina", redci
    if karta <= cilj:
        if uredaj == "cuda":
            oznaka = "gpu"
            redci.insert(0, f"Cilj dostignut na NVIDIA kartici: karta za 60 min ~{fmt_min(karta)}.")
        else:
            oznaka = "turbo" if mjereni <= 1.0 else model
            redci.insert(0, f"Cilj (≤ {fmt_min(cilj)}) dostignut s modelom {model}: ostani na njemu.")
        return oznaka, redci
    # procjena za small iz izmjerenog modela (odnos brzina na procesoru)
    trans_small = (t["sat"] - t["ucitavanje"]) * mjereni / ODNOS["small"] + t["ucitavanje"]
    karta_small = trans_small + ostalo
    if model != "small":
        redci.append(f"Procjena s modelom small (~2× brži od turba na procesoru, nije izmjereno): "
                     f"karta ~{fmt_min(karta_small)}.")
    if model not in ("medium",):
        redci.append("Model medium na procesoru nije brži od turba (sporiji je ~1,3–1,6×) — ne pomaže.")
    if karta <= cilj * TOLERANCIJA and mjereni <= 1.0:
        oznaka = "turbo"
        redci.insert(0, f"Malo iznad cilja (~{fmt_min(karta)} naspram {fmt_min(cilj)}). Preporuka: ostani na "
                        f"{model} (puno točniji hrvatski) i pusti epizodu u pozadini.")
    elif karta_small <= cilj and model != "small":
        oznaka = "small"
        redci.insert(0, f"Preporuka za brzu kartu duge epizode: --model small (karta ~{fmt_min(karta_small)}), "
                        f"ali s više krivih riječi. Za reel i kad je točnost važna ostani na {model}.")
        redci.append("Izmjeri small da budemo sigurni: python doctor.py --brzina --model small (skida ~480 MB).")
    else:
        oznaka = "pozadina"
        redci.insert(0, f"Cilj od {fmt_min(cilj)} na ovom računalu nije dostižan ni s manjim modelom. "
                        f"Preporuka: ostani na {model} i pusti epizodu u pozadini (npr. preko noći).")
    return oznaka, redci


# ---------------------------------------------------------------- ispis i spremanje

def tablica(mjerenja, pr):
    nazivi = {k: n for k, n, _s, _a in KORACI}
    b = (mjerenja.get("druga") or {}).get("biblioteka")
    if b:
        nazivi["druga"] = f"skupno, {procesor.NAZIV.get(b, b)}"
    t = pr.get("transkripcija") or {}
    redci = [f"  {'korak':<24}{'uzorak':>11}{'brzina':>9}{'60 min':>14}"]
    for kljuc, naziv in nazivi.items():
        m = mjerenja.get(kljuc) or {}
        if not m:
            continue
        if not m.get("ok"):
            redci.append(f"  {naziv:<24}{'> 2× sporije' if m.get('prekinuto') else 'greška':>11}")
            continue
        p = pr["koraci"].get(kljuc) or {}
        uz = m.get("transkripcija") or m["sekundi"]
        oznaka = ("  ← epizoda (zadano ≥ 5 min)" if kljuc == "parakeet" and t.get("nacin") == "parakeet" else
                  "  ← brži" if kljuc == (pr.get("whisper") or t).get("nacin")
                  and len(set(pr["koraci"]) & {"serijski", "skupno", "druga"}) > 1 else "")
        redci.append(f"  {naziv:<24}{fmt_min(uz):>11}{fmt_x(p.get('brzina')):>9}{'~' + fmt_min(p.get('sat', 0)):>14}"
                     f"{oznaka}")
    return redci


def spremi(rez):
    p = data_dir() / "brzina.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        stari = load_json(p) if p.is_file() else {}
    except (ValueError, OSError):
        stari = {}
    povijest = ([rez] + list(stari.get("povijest") or []))[:10]
    try:
        save_json(p, {"zadnje": rez, "povijest": povijest})
    except OSError:
        return None
    return p


def odluci_biblioteku(mjerenja, pr, cpu, biblioteke, bolje=procesor.BOLJE_BAREM):
    """Zapamti drugu biblioteku za ovaj procesor kad je barem 10 % brža, inače obriši stari izbor.
    → (zapamćena biblioteka ili None, redak za ispis ili None)."""
    if not biblioteke:
        return None, None
    zad, dr = (procesor.NAZIV[b] for b in biblioteke)
    ubrz = (pr.get("transkripcija") or {}).get("druga_ubrzanje")
    if not ubrz and (mjerenja.get("druga") or {}).get("prekinuto"):
        procesor.zapamti(cpu.get("naziv"), None, 0.0)
        return None, f"Biblioteka: zadana {zad} je dobra ({dr} je više od 2× sporiji, mjerenje zaustavljeno)."
    if not ubrz:
        return None, None
    if ubrz >= bolje:
        procesor.zapamti(cpu.get("naziv"), biblioteke[1], ubrz,
                         {k: (mjerenja.get(k) or {}).get("transkripcija") for k in ("skupno", "druga")})
        return biblioteke[1], (f"Na ovom procesoru {dr} transkribira {ubrz:.2f}× brže od {zad} "
                               f"(zadano za {cpu.get('proizvodjac')}) — transcribe.py ga odsad koristi sam.")
    procesor.zapamti(cpu.get("naziv"), None, ubrz)
    return None, f"Biblioteka: zadana {zad} je dobra ({dr} {ubrz:.2f}× — nije barem {bolje:.2f}×)."


def main(arg=None, model="large-v3-turbo", duljina=UZORAK, ispis=print, pokreni=pokreni, zadrzi=False,
         biblioteke="auto", parakeet="auto"):
    """doctor.py --brzina. Vrati rezultat (dict) ili digne Greska.
    `biblioteke`: "auto" = usporedi MKL/oneDNN na Intel/AMD procesoru, None = bez usporedbe, ili (zadana, druga)."""
    cpu = procesor.podaci()
    if biblioteke == "auto":
        biblioteke = biblioteke_za(cpu)
    duljina = max(MIN_UZORAK, float(duljina))
    izvor, proj, words = nadi_izvor(arg, duljina)
    ukupno, _v, _a = trajanje_datoteke(izvor)
    od = prozor(words, ukupno, duljina)
    ime = proj.name if proj else izvor.name
    ispis(f"\nMjerim brzinu karte videa (Shofe {version()}, model {model}).")
    ispis(f"Uzorak: {fmt_time(od)[:-3]}–{fmt_time(min(ukupno, od + duljina))[:-3]} iz „{ime}\". "
          f"Traje nekoliko minuta; ništa u tvojim projektima se ne mijenja.")
    mapa = Path(tempfile.mkdtemp(prefix="shofe_brzina_"))
    try:
        uzorak = mapa / "uzorak"
        trajanje = napravi_uzorak(izvor, od, min(duljina, ukupno), uzorak, proj is not None)
        pripremi_modele(ispis)
        pk_ok, pk_razlog = parakeet_spreman() if parakeet == "auto" else (bool(parakeet), None)
        mjerenja = izmjeri(uzorak, model, pokreni=pokreni, ispis=ispis, biblioteke=biblioteke, parakeet=pk_ok)
    finally:
        if not zadrzi:
            shutil.rmtree(mapa, ignore_errors=True)
    pr = procjena(mjerenja, trajanje)
    m = mjerenja.get("skupno") or mjerenja.get("serijski") or {}
    uredaj = m.get("uredaj") or "cpu"
    oznaka, redci = preporuka(pr, model, uredaj)

    ispis("")
    hw = (f"procesor {procesor.opis(cpu)}, {m.get('niti')} niti" if uredaj == "cpu" else "NVIDIA (cuda)") \
        if m.get("uredaj") else "?"
    ispis(f"Brzina na ovom računalu ({hw}; uzorak {fmt_min(trajanje)}, model {model}):")
    for r in tablica(mjerenja, pr):
        ispis(r)
    if pr.get("karta"):
        t = pr["transkripcija"]
        ispis(f"  {'karta za epizodu od 60 min':<44}{'~' + fmt_min(pr['karta']):>14}   (cilj ≤ {fmt_min(CILJ)})")
        ispis(f"  (transkripcija {t['nacin']} + učitavanje modela {fmt_min(t['ucitavanje'])}; "
              f"bez pripreme/sinkronizacije snimki i bez Claudeovih tema)")
    if pk_razlog and uredaj == "cpu":
        sto = ("nedostaje onnx-asr (python doctor.py --popravi)" if pk_razlog == "onnx-asr" else
               "model još nije skinut — skine ga prva epizoda (~2,6 GB, jednom)")
        ispis(f"  Parakeet (zadano za epizodu ≥ 5 min, obično 2–4× brža transkripcija) nije izmjeren: {sto}. "
              f"Procjena je za whisper.")
    if pr.get("udio_govora") is not None and pr["udio_govora"] < MALO_GOVORA:
        ispis(f"  Pazi: u uzorku je samo {pr['udio_govora'] * 100:.0f} % govora — prava epizoda s više "
              f"razgovora transkribira se sporije. Za točniju procjenu daj snimku razgovora.")
    bib, bib_redak = odluci_biblioteku(mjerenja, pr, cpu, biblioteke) if uredaj == "cpu" else (None, None)
    ispis("")
    for r in redci + ([bib_redak] if bib_redak else []):
        ispis(r)
    rez = {"vrijeme": _dt.datetime.now().isoformat(timespec="seconds"), "verzija": version(), "model": model,
           "izvor": str(izvor), "od": od, "uredaj": uredaj, "niti": m.get("niti"), "mjerenja": mjerenja,
           "procjena": pr, "preporuka": oznaka,
           "procesor": {"naziv": cpu.get("naziv"), "proizvodjac": cpu.get("proizvodjac")},
           "biblioteka": bib or (biblioteke[0] if biblioteke else None), "parakeet": pk_razlog or pk_ok}
    p = spremi(rez)
    if p:
        ispis(f"\nZapisano u {p}")
    return rez
