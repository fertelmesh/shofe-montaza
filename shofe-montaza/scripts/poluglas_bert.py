"""Referentni model poluglasa: w2v-BERT 2.0 (classla/wav2vecbert2-filledPause) u ONNX-u (M17.2d2): reel cijeli,
duga snimka samo oko kandidata malog modela (kaskada, M17.2d2g).

Mali model u `poluglas.py` (numpy MLP, 47 kB) radi uvijek i za sve. Ovaj je velik (~815 MB, int8 po kanalu) i
točniji (mjerenje M17.2d2b: 62 / 62 poluglasa kao torch na 31 min Sabora), ali spor (11–30 s po minuti govora na
4 vCPU, ovisno o generaciji procesora — M17.2d2f) — zato cijelu snimku samo za reel, za dugu samo prozore oko
mjesta gdje mali model vidi ikakav trag poluglasa (`prozori_oko`, ~⅓–½ posla), i samo kad ga je korisnik sam
preuzeo: `python doctor.py --preuzmi poluglas`.
Bez preuzetog modela sve radi kao prije.

Ulaz modela računa numpy (`znacajke`: Kaldi log-mel 80 pojasa, Poveyev prozor, normiranje po pojasu, dva okvira
od 10 ms u jedan od 160 — isto kao transformersov SeamlessM4TFeatureExtractor do 0,0002); treba samo
onnxruntime (dolazi s faster-whisperom). Izlaz: vjerojatnost poluglasa po 20 ms. Snimka ide kroz prozore s
preklopom (M17.2d2c: jezgra 10 s + 2 s konteksta sa svake strane → vrh RAM-a ~1,9 GB umjesto 5,3 GB s komadima
od 30 s, odziv isti).

Model je izvezen u CI-ju (`.github/workflows/poluglas_izdanje.yml`: torch → ONNX → int8) i objavljen kao datoteka
izdanja `poluglas-w2vbert-v1` na GitHubu, uz LICENSE (Apache-2.0) i README s izvorom.

  python poluglas_bert.py                 stanje modela
  python poluglas_bert.py snimka.wav|mp4  poluglasovi u snimci (vremena u sekundama)
      [--mjeri mjerenje.json]             + koliko je trajalo (učitavanje, s po minuti govora) i vrh RAM-a
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

SR = 16000
OKVIR = 0.02                       # s: jedan izlazni okvir modela
UZ_OKVIR = int(round(OKVIR * SR))  # 320 uzoraka
N_MEL = 80
N_FFT = 512
DULJINA = 400                      # 25 ms
KORAK = 160                        # 10 ms
PREEMFAZA = 0.97
POD_MEL = 1.192092955078125e-07

# M17.2d2c: prozori s preklopom (jezgra 10 s + 2 s konteksta sa svake strane): prema komadima od 30 s odziv
# 103 / 103, preciznost 0,98, vrh RAM-a 1,8–1,9 GB, brzina ista
SREDINA = 10.0
RUB = 2.0
# naknadna obrada kao u kartici modela (frames_to_intervals): prag 0,5, kraći od 0,08 s van
PRAG = 0.5
NAJKRACI = 0.08

MODEL_HF = "classla/wav2vecbert2-filledPause"
IZDANJE = "poluglas-w2vbert-v1"
DATOTEKA = "poluglas-w2vbert-int8pc.onnx"
REPO = "fertelmesh/shofe-montaza"
URL = f"https://github.com/{REPO}/releases/download/{IZDANJE}/{DATOTEKA}"
# kontrolna suma objavljene datoteke (izdanje objavljeno 2026-12-12, M17.2d2d2); upisana u kod, pa datoteka koju
# netko zamijeni u izdanju ne prođe. Bez nje (None) provjera ide prema `<DATOTEKA>.sha256` iz istog izdanja.
SHA256 = "a2bdfb79d906e45f4f85ba91c2bafb6b736386087a138731cdf9cfebe173e064"
VELICINA_MB = 815
LICENCA = (f"Apache-2.0 (težine: CLASSLA, {MODEL_HF}, na osnovi facebook/w2v-bert-2.0, MIT); "
           "izvoz u ONNX i int8: Shofe")


class Greska(Exception):
    pass


# --- ulaz modela (numpy) --------------------------------------------------------------------------------------

def _kaldi_mel(f):
    return 1127.0 * np.log(1.0 + np.asarray(f, np.float64) / 700.0)


def mel_filtri(n_mel=N_MEL, n_fft=N_FFT, fmin=20.0, fmax=SR / 2):
    """(n_fft/2+1, n_mel) trokuti u Kaldijevoj mel ljestvici (kao mel_filter_bank(mel_scale="kaldi",
    triangularize_in_mel_space=True, norm=None))."""
    n_bin = n_fft // 2 + 1
    mel = np.linspace(_kaldi_mel(fmin), _kaldi_mel(fmax), n_mel + 2)
    fft = _kaldi_mel(SR / n_fft * np.arange(n_bin))
    dolje = (fft[:, None] - mel[None, :-2]) / (mel[1:-1] - mel[:-2])[None, :]
    gore = (mel[None, 2:] - fft[:, None]) / (mel[2:] - mel[1:-1])[None, :]
    return np.maximum(0.0, np.minimum(dolje, gore))


_FILTRI = None


def log_mel(x):
    """Zvuk 16 kHz (float, −1…1) → (T, 80) Kaldi log-mel po 10 ms (bez centriranja: T = 1 + (n − 400) // 160)."""
    global _FILTRI
    if _FILTRI is None:
        _FILTRI = mel_filtri().astype(np.float32)
    x = np.asarray(x, np.float64).reshape(-1) * 32768.0
    if len(x) < DULJINA:
        return np.zeros((0, N_MEL), np.float32)
    T = 1 + (len(x) - DULJINA) // KORAK
    idx = np.arange(DULJINA)[None, :] + KORAK * np.arange(T)[:, None]
    y = x[idx]
    y = y - y.mean(axis=1, keepdims=True)
    y[:, 1:] = y[:, 1:] - PREEMFAZA * y[:, :-1]
    y[:, 0] *= 1.0 - PREEMFAZA
    y *= np.power(np.hanning(DULJINA), 0.85)
    snaga = np.abs(np.fft.rfft(y, n=N_FFT, axis=1)) ** 2
    return np.log(np.maximum(POD_MEL, snaga.astype(np.float32) @ _FILTRI)).astype(np.float32)


def znacajke(x):
    """→ (T // 2, 160) float32: normirano po pojasu (std s ddof=1, kao transformers), pa po dva okvira od 10 ms.
    Neparan zadnji okvir se izostavi (transformers ga dopuni nulama i maskira)."""
    m = log_mel(x)
    if len(m) == 0:
        return np.zeros((0, 2 * N_MEL), np.float32)
    var = m.var(axis=0, ddof=1) if len(m) > 1 else np.zeros(N_MEL, np.float32)
    m = (m - m.mean(axis=0, keepdims=True)) / np.sqrt(var[None, :] + 1e-7)
    T = len(m) // 2
    return np.ascontiguousarray(m[:2 * T].reshape(T, 2 * N_MEL), np.float32)


def broj_okvira(n_uzoraka):
    """Koliko okvira od 20 ms vrati transformers (s dopunom)."""
    if n_uzoraka < DULJINA:
        return 0
    return int(math.ceil((1 + (n_uzoraka - DULJINA) // KORAK) / 2))


def dopuni(p, n):
    """Izlaz bez zadnjeg (maskiranog) okvira → n okvira (zadnja vrijednost ponovljena)."""
    p = np.asarray(p, np.float32).reshape(-1)
    if len(p) >= n:
        return p[:n]
    if len(p) == 0:
        return np.zeros(n, np.float32)
    return np.concatenate([p, np.full(n - len(p), p[-1], np.float32)])


# --- prozori s preklopom (M17.2d2c) ------------------------------------------------------------------------------

def komadi_s_preklopom(n_uzoraka, sredina=SREDINA, rub=RUB):
    """Snimka → prozori [(a, b, ja, jb)] u uzorcima. Iz prozora [a, b) zadrži se samo jezgra [ja, jb): jezgre se
    nižu bez rupa i preklopa i duge su ≤ `sredina` s; prozor ima još do `rub` s sa svake strane (na početku i kraju
    snimke ruba nema). Sve granice su višekratnici okvira od 20 ms, pa izlaz prozora pada točno na zajedničku mrežu
    okvira. Model na rubu prozora ne vidi kontekst (i normiranje ulaza je po prozoru) → poluglas koji jezgru
    dodiruje i dalje ima ≥ `rub` s konteksta. Kratka snimka (≤ sredina + 2·rub) = jedan prozor."""
    n = int(n_uzoraka)
    if n <= 0:
        return []
    r = int(round(rub / OKVIR)) * UZ_OKVIR
    s = max(1, int(round(sredina / OKVIR))) * UZ_OKVIR
    if n <= s + 2 * r:
        return [(0, n, 0, n)]
    n_okv = int(math.ceil(n / UZ_OKVIR))
    k = int(math.ceil(n / s))
    gr = [min(n, int(round(i * n_okv / k)) * UZ_OKVIR) for i in range(k + 1)]
    gr[-1] = n
    return [(max(0, gr[i] - r), min(n, gr[i + 1] + r), gr[i], gr[i + 1]) for i in range(k) if gr[i + 1] > gr[i]]


def prozori_oko(jezgre, n_uzoraka, sredina=SREDINA, rub=RUB):
    """M17.2d2g (kaskada): samo dijelovi snimke [(od, do)] u sekundama (kandidati malog modela, već s rubom) →
    prozori [(a, b, ja, jb)] u uzorcima kao `komadi_s_preklopom`: jezgre poravnate na mrežu okvira od 20 ms,
    preklopljene spojene, svaka dulja od `sredina` podijeljena, prozor = jezgra + do `rub` s konteksta sa svake
    strane. Ostatak snimke se ne računa (p = 0)."""
    n = int(n_uzoraka)
    if n <= 0:
        return []
    n_okv = int(math.ceil(n / UZ_OKVIR))
    r = int(round(rub / OKVIR)) * UZ_OKVIR
    s_okv = max(1, int(round(sredina / OKVIR)))
    spojene = []
    for od, do in sorted((float(a), float(b)) for a, b in jezgre or []):
        o0, o1 = max(0, int(math.floor(od / OKVIR))), min(n_okv, int(math.ceil(do / OKVIR)))
        if o1 <= o0:
            continue
        if spojene and o0 <= spojene[-1][1]:
            spojene[-1][1] = max(spojene[-1][1], o1)
        else:
            spojene.append([o0, o1])
    out = []
    for o0, o1 in spojene:
        k = int(math.ceil((o1 - o0) / s_okv))
        gr = [o0 + int(round(i * (o1 - o0) / k)) for i in range(k + 1)]
        for g0, g1 in zip(gr, gr[1:]):
            ja, jb = g0 * UZ_OKVIR, min(n, g1 * UZ_OKVIR)
            if jb > ja:
                out.append((max(0, ja - r), min(n, jb + r), ja, jb))
    return out


def vjerojatnosti_snimke(x, vjerojatnosti, sredina=SREDINA, rub=RUB, mjeri=None, tijek=None, jezgre=None):
    """Cijela snimka kroz prozore s preklopom → p po 20 ms za cijelu snimku (iz svakog prozora samo njegova
    jezgra). `mjeri(uzoraka, sekundi)` se pozove po prozoru (brzina), `tijek(i, n)` za napredak.
    `jezgre` [(od, do)] s (M17.2d2g, kaskada): samo prozori oko tih dijelova (`prozori_oko`), ostalo p = 0."""
    import time
    x = np.asarray(x)
    n_okv = int(math.ceil(len(x) / UZ_OKVIR))
    P = np.zeros(n_okv, np.float32)
    prozori = (komadi_s_preklopom(len(x), sredina, rub) if jezgre is None
               else prozori_oko(jezgre, len(x), sredina, rub))
    for i, (a, b, ja, jb) in enumerate(prozori):
        t0 = time.perf_counter()
        p = np.asarray(vjerojatnosti(x[a:b]), np.float32).reshape(-1)
        if mjeri:
            mjeri(b - a, time.perf_counter() - t0)
        if tijek:
            tijek(i + 1, len(prozori))
        o0, o1 = (ja - a) // UZ_OKVIR, (ja - a) // UZ_OKVIR + int(math.ceil((jb - ja) / UZ_OKVIR))
        g0 = ja // UZ_OKVIR
        dio = p[o0:min(o1, len(p))]
        if len(dio) < o1 - o0:      # prozor kraći od 400 uzoraka ili zadnji okvir — ponovi zadnju vrijednost
            dio = dopuni(dio, o1 - o0)
        m = min(len(dio), n_okv - g0)
        P[g0:g0 + m] = dio[:m]
    return P


def intervali(p, prag=PRAG, najkraci=NAJKRACI, bez_ruba=True):
    """Vjerojatnosti po okviru → [(od, do)] u sekundama (kao frames_to_intervals iz kartice modela: kraći od
    `najkraci` van; s `bez_ruba` i onaj koji počinje u prvom ili završava u zadnjem okviru snimke)."""
    on = np.asarray(p) >= prag
    out, i, n = [], 0, len(on)
    while i < n:
        if not on[i]:
            i += 1
            continue
        j = i
        while j < n and on[j]:
            j += 1
        s, e = i * OKVIR, j * OKVIR
        if not (e - s < najkraci - 1e-9 or (bez_ruba and (i == 0 or j == n))):
            out.append((round(s, 3), round(e, 3)))
        i = j
    return out


# --- model: gdje je, preuzimanje, učitavanje ----------------------------------------------------------------------

def mapa_modela(d=None):
    if d is None:
        import govornici   # ista mapa modela kao govornici / Parakeet (SHOFE_MODELI, %LOCALAPPDATA%\Shofe\modeli)
        d = govornici.models_dir()
    return Path(d) / IZDANJE


def put_modela(d=None):
    return mapa_modela(d) / DATOTEKA


def ima_model(d=None):
    return put_modela(d).is_file()


def stanje(d=None):
    """(ok, poruka) za doctor.py. Bez modela nije greška: mali model radi."""
    p = put_modela(d)
    if p.is_file():
        return True, f"w2v-BERT {p.stat().st_size / 1e6:.0f} MB ({p.parent}) — poluglasovi u reelu točnije"
    return False, (f"veliki model poluglasa nije preuzet (~{VELICINA_MB} MB; `python doctor.py --preuzmi poluglas`)"
                   " — mali radi i bez toga")


def _sha256(put):
    import hashlib
    h = hashlib.sha256()
    with open(put, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _ua():
    try:
        from common import version
        return f"shofe/{version()}"
    except Exception:  # noqa: BLE001
        return "shofe"


def _otvori(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _ua()}), timeout=timeout)


def _skini(url, dest, ispis=print):
    """Skini u `dest` preko `dest.dio`; prekinuto skidanje nastavi (HTTP Range) ako poslužitelj to dopušta."""
    tmp = dest.with_name(dest.name + ".dio")
    vec = tmp.stat().st_size if tmp.exists() else 0
    zahtjev = urllib.request.Request(url, headers={"User-Agent": _ua()})
    if vec:
        zahtjev.add_header("Range", f"bytes={vec}-")
    try:
        r = urllib.request.urlopen(zahtjev, timeout=60)
    except urllib.error.HTTPError as e:
        if vec and e.code == 416:      # već sve skinuto (prekid prije preimenovanja)
            tmp.replace(dest)
            return
        raise
    with r:
        nastavak = vec and getattr(r, "status", 200) == 206
        ukupno = int(r.headers.get("Content-Length") or 0) + (vec if nastavak else 0)
        imam = vec if nastavak else 0
        zadnje = -1
        with open(tmp, "ab" if nastavak else "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                imam += len(b)
                if ukupno:
                    pos = int(100 * imam / ukupno) // 10 * 10
                    if pos != zadnje:
                        zadnje = pos
                        ispis(f"  {pos} % ({imam / 1e6:.0f} / {ukupno / 1e6:.0f} MB)", flush=True)
    tmp.replace(dest)


def ocekivani_sha(url=URL, otvori=_otvori):
    if SHA256:
        return SHA256
    with otvori(url + ".sha256") as r:
        return r.read().decode("utf-8", "replace").split()[0].strip().lower()


def ensure_model(d=None, ispis=print, url=URL, skini=_skini, otvori=_otvori):
    """Putanja modela; skine ga (s kontrolnom sumom, README i licencom) kad nedostaje. Kriva suma = greška
    (datoteka se ne zadrži): model je velik, a pokvaren bi tiho davao krive rezove."""
    m = mapa_modela(d)
    p = m / DATOTEKA
    if p.is_file():
        return p
    m.mkdir(parents=True, exist_ok=True)
    ispis(f"Skidam veliki model poluglasa (~{VELICINA_MB} MB) u {m} — samo jednom.", flush=True)
    try:
        sha = ocekivani_sha(url, otvori)
        dl = m / (DATOTEKA + ".skinuto")
        skini(url, dl, ispis=ispis)
    except Greska:
        raise
    except Exception as e:  # noqa: BLE001
        raise Greska(f"ne mogu skinuti {url}: {e}. Provjeri internet (treba samo prvi put); ako se skidanje "
                     "prekinulo, ista naredba nastavlja.") from e
    dobiveno = _sha256(dl)
    if dobiveno != sha:
        dl.unlink(missing_ok=True)
        raise Greska(f"{DATOTEKA}: kontrolna suma ne odgovara ({dobiveno[:12]}… umjesto {sha[:12]}…) — datoteka "
                     "obrisana; pokušaj ponovo, a ako se ponovi, javi agentu (issue).")
    for ime in ("README.md", "LICENSE"):
        try:
            with otvori(url.rsplit("/", 1)[0] + "/" + ime) as r:
                (m / ime).write_bytes(r.read())
        except Exception:  # noqa: BLE001
            pass
    (m / "LICENCA.txt").write_text(LICENCA + f"\nhttps://huggingface.co/{MODEL_HF}\n"
                                   f"https://github.com/{REPO}/releases/tag/{IZDANJE}\n", encoding="utf-8")
    dl.replace(p)
    return p


def zadane_niti():
    """Isto pravilo kao whisper / Parakeet (procesor.broj_niti: fizičke jezgre, barem 4)."""
    try:
        import procesor
        return procesor.broj_niti()
    except Exception:  # noqa: BLE001
        return min(4, os.cpu_count() or 1)


def opis_procesora():
    """{"procesor": naziv, "vnni": True/False/None, "avx512": …} za mjerenje i ispis (bez greške ako ne ide)."""
    try:
        import procesor
        u = procesor.int8_ubrzanje()
        return {"procesor": procesor.podaci().get("naziv"), "vnni": u.get("vnni"), "avx512": u.get("avx512")}
    except Exception:  # noqa: BLE001
        return {"procesor": None, "vnni": None, "avx512": None}


def ucitaj(put=None, niti=None):
    """→ f(zvuk 16 kHz float) = vjerojatnost poluglasa po 20 ms (broj okvira kao transformers)."""
    import onnxruntime as ort
    put = Path(put) if put else put_modela()
    if not put.is_file():
        raise Greska(f"nema modela {put} (`python doctor.py --preuzmi poluglas`)")
    so = ort.SessionOptions()
    so.intra_op_num_threads = int(niti or zadane_niti())
    so.inter_op_num_threads = 1
    s = ort.InferenceSession(str(put), so, providers=["CPUExecutionProvider"])
    ulaz = s.get_inputs()[0].name
    izlaz = s.get_outputs()[0].name

    def f(x):
        z = znacajke(x)
        n = broj_okvira(len(x))
        if len(z) == 0:
            return np.zeros(n, np.float32)
        return dopuni(s.run([izlaz], {ulaz: z[None]})[0][0], n)
    return f


def poluglasovi(x, vjerojatnosti=None, put=None, niti=None, tijek=None, jezgre=None, mjeri=None):
    """Zvuk 16 kHz → ([(od, do)] u sekundama, p po 20 ms). `jezgre` [(od, do)]: samo ti dijelovi (kaskada).
    `mjeri(uzoraka, sekundi)` po prozoru (brzina; smije prekinuti iznimkom)."""
    f = vjerojatnosti or ucitaj(put, niti)
    p = vjerojatnosti_snimke(x, f, tijek=tijek, jezgre=jezgre, mjeri=mjeri)
    return intervali(p), p


def udio_obrade(jezgre, n_uzoraka, sredina=SREDINA, rub=RUB):
    """Koliko zvuka model obradi s `jezgre` (kaskada) prema cijeloj snimci (oba s kontekstom prozora): 0–1+."""
    cijela = sum(b - a for a, b, _, _ in komadi_s_preklopom(n_uzoraka, sredina, rub))
    dio = sum(b - a for a, b, _, _ in prozori_oko(jezgre, n_uzoraka, sredina, rub))
    return dio / cijela if cijela else 0.0


def _citaj_zvuk(put):
    import subprocess
    try:
        from common import find_tool
        ff = find_tool("ffmpeg") or "ffmpeg"
    except Exception:  # noqa: BLE001
        ff = "ffmpeg"
    r = subprocess.run([ff, "-v", "error", "-i", str(put), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode:
        raise Greska(f"ffmpeg ne može pročitati {put}: {r.stderr.decode('utf-8', 'replace')[-300:]}")
    return np.frombuffer(r.stdout, np.float32)


def vrh_ram_mb():
    """Najveći RAM ovog procesa dosad, MB (Linux / Mac: ru_maxrss; Windows: PeakWorkingSetSize); None ako ne ide."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return None
            return pmc.PeakWorkingSetSize / 2 ** 20
        import resource
        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return kb / 2 ** 20 if sys.platform == "darwin" else kb / 1024.0
    except Exception:  # noqa: BLE001
        return None


def izmjeri(x, put=None, niti=None, vjerojatnosti=None):
    """Poluglasovi + mjerenje (M17.2d2d2): → (intervali, rječnik s vremenima i vrhom RAM-a)."""
    t0 = time.perf_counter()
    f = vjerojatnosti or ucitaj(put, niti)
    t1 = time.perf_counter()
    pol, _ = poluglasovi(x, vjerojatnosti=f)
    t2 = time.perf_counter()
    minuta = len(x) / SR / 60
    ram = vrh_ram_mb()
    return pol, {"minuta": round(minuta, 3), "ucitavanje_s": round(t1 - t0, 2), "sekundi": round(t2 - t1, 2),
                 "s_po_minuti": round((t2 - t1) / max(minuta, 1e-9), 2),
                 "vrh_ram_mb": None if ram is None else round(ram),
                 "niti": int(niti or zadane_niti()), "jezgri": os.cpu_count(),
                 "sustav": sys.platform, **opis_procesora(), "poluglasova": len(pol),
                 "poluglasovi": [[round(s, 3), round(e, 3)] for s, e in pol]}


def _vnni(v):
    return "VNNI" if v is True else ("bez VNNI-ja" if v is False else "VNNI ?")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("snimka", nargs="?")
    ap.add_argument("--niti", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--mjeri", metavar="JSON", help="zapiši trajanje, s po minuti govora i vrh RAM-a")
    a = ap.parse_args(argv)
    ok, poruka = stanje()
    if not a.snimka:
        print(("[OK] " if ok else "[--] ") + poruka)
        return 0
    try:
        x = _citaj_zvuk(a.snimka)
        pol, mj = izmjeri(x, niti=a.niti)
    except Greska as e:
        print(f"[!!] {e}")
        return 1
    if a.mjeri:
        Path(a.mjeri).write_text(json.dumps(mj, ensure_ascii=False, indent=1), encoding="utf-8")
        ram = "?" if mj["vrh_ram_mb"] is None else f"{mj['vrh_ram_mb'] / 1024:.1f} GB"
        print(f"Mjerenje: {mj['minuta']:.1f} min zvuka, učitavanje {mj['ucitavanje_s']:.1f} s, "
              f"{mj['sekundi']:.0f} s = {mj['s_po_minuti']:.1f} s po minuti, vrh RAM-a {ram}; "
              f"{mj.get('procesor') or '?'}, {mj['niti']} niti, {_vnni(mj.get('vnni'))}",
              file=sys.stderr if a.json else sys.stdout)
    if a.json:
        print(json.dumps([{"od": s, "do": e} for s, e in pol]))
    else:
        print(f"Poluglasovi (w2v-BERT, {len(pol)}, ~{sum(e - s for s, e in pol):.1f} s):")
        for s, e in pol:
            print(f"  {int(s // 60):02d}:{s % 60:05.2f} – {int(e // 60):02d}:{e % 60:05.2f}")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main())
