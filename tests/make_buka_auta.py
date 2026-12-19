"""M7.5d: pravi hrvatski govor (FLEURS, make_fleurs_govor.py) s **bukom auta** — je li Parakeet (zadan za
epizode od #119) i u Renaultu 4 dovoljno dobar, ili u buci zaostaje za whisperom više od 2 boda?

Sunčani4M se snima u vožnji: motor, cesta, vjetar. FLEURS je čitan govor u tišini, a modeli se u buci
ponašaju različito (NVIDIA za Parakeet v2 navodi engleski WER 6,3 % → 7,1 / 8,2 / 11,7 % na SNR 10 / 5 / 0 dB,
whisper je učen na 680 000 h raznolikog zvuka). Ovdje se ista snimka izmjeri na više razina buke.

Buka:
  - `demand` (zadano): stvarna snimka unutrašnjosti osobnog auta u vožnji — DEMAND, set TCAR (Thiemann,
    Ito, Vincent 2013; Zenodo 1227121, CC BY 4.0 / CC BY-SA 3.0; 16 kHz, 16 mikrofona, 5 min). Uzme se
    mikrofon 1. Skida se samo u CI-ju u `--izvor`; ništa se ne sprema u repozitorij.
  - `sinteticka`: bez interneta (testovi) ili kad DEMAND nije dostupan — motor s 4 cilindra (osnovni ton
    80–120 Hz koji polako pluta, harmonici), šum ceste (smeđi, < 400 Hz) i vjetar (800–4000 Hz, tiše).
  - `unutrasnjost` (M7.5d2): bez interneta, ali spektrom kao DEMAND TCAR — snaga pada ~1/f⁴ iznad 30 Hz, pa je
    gotovo sva ispod 300 Hz (u govornom pojasu ~30 dB slabija nego ukupno). Na njoj se lokalno vidi isti kvar
    kao u CI-ju s pravom bukom (5 / 0 dB u pojasu → VAD bez govora), a `sinteticka` ga ne pokazuje.
Buka se ponavlja (s pretapanjem od 1 s) do duljine govora i ide i kroz stanke, kao u autu.

SNR = razina govora (samo dok se govori, unutar rečenica reference) prema buci, zadano **u govornom pojasu
300–3400 Hz** (`--mjera siroko` = širokopojasno). Buka auta je većinom ispod 300 Hz: prvo mjerenje (#121)
širokopojasno je 0 dB bilo 31 dB u govornom pojasu i nijedan model nije ni primijetio buku. Zapisuju se oba.

  python tests/make_buka_auta.py napravi GOVOR_DIR IZLAZ --snr 10 [--buka demand|sinteticka|unutrasnjost] [--izvor MAPA]
  python tests/make_buka_auta.py tablica MAPA [MAPA ...]   # mjerenje.json + buka.json iz svake razine
  python tests/make_buka_auta.py procjena GOVOR_DIR [--razine 20,15,10,7.5,5,0] [--buka ...] [--izvor MAPA]

M22.3b: `napravi … --u-stankama glazba|motor|oboje [--glazba-db -3]` — u duge stanke reference (make_pokusaji.py
--duge-stanke; samo njih, 0,1 s od govora, pretapanje 0,25 s) još i pjesma s radija (sintetska: bubanj, bas, akordi
i pjevač sa samoglasnicima — govoru najsličniji ne-govor; svaka stanka druga pjesma) i / ili motor u leru (26–32 Hz +
harmonici, u govornom pojasu na istom SNR-u kao buka). Buka auta ide preko svega; buka.json → `u_stankama`.

M7.5d3: Shofe procijeni SNR iz same snimke (transcribe.snr_procjena) i ispod 6 dB upozori na puno grešaka.
`napravi` zapisuje tu procjenu u buka.json (tablica je prikazuje uz točnost), a `procjena` samo umjerava
procjenu na više razina bez modela (brzo, u poslu `govor`).
"""
import argparse
import io
import json
import os
import shutil
import sys
import time
import urllib.request
import wave
import zipfile
from pathlib import Path

import numpy as np

SR = 16000
DEMAND_URL = "https://zenodo.org/records/1227121/files/TCAR_16k.zip?download=1"
DEMAND_ZIP = "TCAR_16k.zip"
DEMAND_IZVOR = "DEMAND TCAR (auto u vožnji, mikrofon 1; Zenodo 1227121, CC BY 4.0)"
PRETAPANJE_S = 1.0
GOVORNI_POJAS = (300.0, 3400.0)
PRAVILO_WER_BODOVA = 0.02      # isto kao pravilo za zadano (mjerenje_transkripcije.PRAVILO_WER_BODOVA)
OBA_NE_WER = 0.5               # oba motora iznad ovoga: snimka je neupotrebljiva za oba, usporedba ne vrijedi
# M21.1b6: Zenodo povremeno vrati 500 (run 50101907414: reel 1 tiho dobio sintetsku buku → drugi zvuk, mjerenje
# neusporedivo). Skidanje se ponovi, a u CI-ju (GITHUB_ACTIONS) nema tihe zamjene: bolje pao posao nego krivi broj.
DEMAND_POKUSAJA = 4
DEMAND_CEKANJE_S = 30.0        # 30, 60, 90 s između pokušaja
ZAMJENA_ENV = "SHOFE_DEMAND_ZAMJENA"   # 1 = i u CI-ju smije sintetska (izričito), 0 = ni lokalno


def _transcribe():
    """Procjena buke iz proizvoda (shofe-montaza/scripts/transcribe.py; treba samo numpy)."""
    skripte = str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts")
    if skripte not in sys.path:
        sys.path.insert(0, skripte)
    import transcribe
    return transcribe


def procjena(zvuk):
    """→ (procjena SNR-a iz snimke, bi li Shofe upozorio na vrlo bučnu snimku)."""
    T = _transcribe()
    snr = T.snr_procjena(zvuk)
    return snr, snr is not None and snr < T.VRLO_BUCNO_SNR_DB


# --- zvuk -------------------------------------------------------------------------------------------------
def citaj_wav(put):
    """16-bitni PCM WAV → float32 mono (16 kHz očekivano)."""
    with wave.open(put if hasattr(put, "read") else str(put), "rb") as w:
        sr, n, k, sirina = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        b = w.readframes(n)
    if sirina != 2:
        raise ValueError(f"{put}: samo 16-bitni WAV")
    x = np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768
    if k > 1:
        x = x[:len(x) // k * k].reshape(-1, k).mean(axis=1)
    if sr != SR:
        m = int(len(x) * SR / sr)
        x = np.interp(np.linspace(0, len(x) - 1, m), np.arange(len(x)), x).astype(np.float32)
    return x


def pisi_wav(put, x):
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def _pojas(x, od, do):
    """Filtar u frekvencijskoj domeni (cijeli niz odjednom; 10 min na 16 kHz je ~10 M uzoraka)."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X[(f < od) | (f > do)] = 0
    return np.fft.irfft(X, len(x)).astype(np.float32)


def _rms(x):
    return float(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2))) if len(x) else 0.0


def _norm(x):
    r = _rms(x)
    return (x / r).astype(np.float32) if r > 0 else x


def buka_sinteticka(trajanje_s, sjeme=11):
    """Auto u vožnji bez snimke: motor (4 cilindra, 4 takta → osnovni ton = 2 × okretaji/s, 2400–3600 o/min,
    polako pluta), šum ceste (smeđi, 20–400 Hz) i vjetar (800–4000 Hz, −12 dB). RMS = 1."""
    n = int(trajanje_s * SR)
    rng = np.random.default_rng(sjeme)
    # okretaji: nasumičan hod, uglađen na ~2 s, u 80–120 Hz
    korak = SR // 10
    tocke = np.cumsum(rng.normal(0, 1.5, n // korak + 2)) + 100
    tocke = np.clip(np.convolve(np.pad(tocke, 10, mode="edge"), np.ones(20) / 20, mode="same")[10:-10], 80, 120)
    f0 = np.interp(np.arange(n), np.arange(len(tocke)) * korak, tocke)
    faza = 2 * np.pi * np.cumsum(f0) / SR
    motor = sum(np.sin(k * faza + rng.uniform(0, 2 * np.pi)) / k for k in range(1, 9))
    motor = _norm(motor * (1 + 0.15 * np.sin(2 * np.pi * 0.7 * np.arange(n) / SR)))
    # smeđi šum oblikovan u spektru (1/f²), ne zbrojem bijelog — zbroj na rubovima daje skok glasnoće
    X = np.fft.rfft(rng.normal(0, 1, n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X *= np.where((f >= 20) & (f <= 400), 1 / np.maximum(f, 20), 0)
    cesta = _norm(np.fft.irfft(X, n).astype(np.float32))
    vjetar = _norm(_pojas(rng.normal(0, 1, n).astype(np.float32), 800, 4000))
    return _norm(motor + 1.4 * cesta + 0.25 * vjetar)


def buka_unutrasnjost(trajanje_s, sjeme=11):
    """Unutrašnjost auta u vožnji spektrom kao DEMAND TCAR (M7.5d2): obojeni šum sa snagom ~1/f⁴ iznad 30 Hz
    (tutnjava motora i ceste kroz karoseriju), ispod 15 Hz ništa. RMS = 1."""
    n = int(trajanje_s * SR)
    rng = np.random.default_rng(sjeme)
    X = np.fft.rfft(rng.normal(0, 1, n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X *= np.where(f >= 15, 1 / np.maximum(f, 30) ** 2, 0)
    return _norm(np.fft.irfft(X, n).astype(np.float32))


# --- M22.3b: što svira i bruji u dugim stankama (radio, motor u leru) -------------------------------------
U_STANKAMA = ("glazba", "motor", "oboje")
STANKE_GLAZBA_DB = -3.0     # glazba prema govoru (RMS, širokopojasno): radio u autu ~ −6 do 0 dB
GLAS_PREMA_GLAZBI = 2.0     # RMS pjevača prema pratnji (+6 dB; pop miks: glas naprijed). Silero VAD: ~18 % glazbe = govor
STANKE_RUB_S = 0.1          # od ruba stanke do početka / kraja zvuka u njoj
STANKE_PRETAPANJE_S = 0.25  # uključi / isključi radio bez klika
# samoglasnici (F1, F2, F3 u Hz; hrvatski, približno muški / ženski prosjek)
SAMOGLASNICI = {"a": (750, 1250, 2600), "e": (500, 1850, 2550), "i": (320, 2250, 3000),
                "o": (520, 950, 2500), "u": (360, 750, 2400)}
_DUR_ZVUCI = (0, 4, 7)      # dur: temeljni, velika terca, kvinta (polutonovi)
_MOL_ZVUCI = (0, 3, 7)


def _hz(midi):
    return 440.0 * 2 ** ((np.asarray(midi, np.float64) - 69) / 12)


def _anvelopa(n, napad, pad):
    """Brzi napad (uzorci) pa eksponencijalni pad (vremenska konstanta u uzorcima)."""
    t = np.arange(n, dtype=np.float64)
    a = np.minimum(1.0, t / max(napad, 1))
    return (a * np.exp(-np.maximum(t - napad, 0) / max(pad, 1))).astype(np.float32)


def _ton(f, n, harmonika=6, nagib=1.0, faza=0.0):
    t = np.arange(n) / SR
    return sum(np.sin(2 * np.pi * k * f * t + faza * k) / k ** nagib for k in range(1, harmonika + 1)
               if k * f < SR / 2 - 200).astype(np.float32)


def _formanti(f, samoglasnik):
    """Pojačanje harmonika na frekvenciji f kroz formante samoglasnika (rezonancije F1–F3)."""
    out = np.zeros_like(f, dtype=np.float64)
    for F, B, A in zip(SAMOGLASNICI[samoglasnik], (90, 110, 160), (1.0, 0.7, 0.35)):
        out += A / (1 + ((f - F) / B) ** 2)
    return out


# suglasnik prije samoglasnika: (vrsta, lokus F2 u Hz — odakle formanti klize u samoglasnik)
SUGLASNICI = {"": ("", None), "p": ("zatvor", 900), "t": ("zatvor", 1700), "k": ("zatvor", 2200),
              "s": ("sum", 1700), "š": ("sum", 1900), "m": ("nosni", 900), "n": ("nosni", 1700),
              "l": ("tekuci", 1200), "r": ("tekuci", 1400), "v": ("tekuci", 1000), "j": ("tekuci", 2200)}


def pjevanje(f0, samoglasnik, n, rng, suglasnik="", prije_f0=None):
    """Jedan pjevani slog (suglasnik + samoglasnik): harmonici osnovnog tona s vibratom (~5,5 Hz), sitnim
    podrhtavanjem i klizanjem s prethodnog tona, kroz formante koji 60 ms klize od lokusa suglasnika do
    samoglasnika; izvor −6 dB / oktavi (glotis + zračenje) + malo daha. Suglasnik: zatvor (tišina pa prasak),
    šum (s, š), nosni (prigušen, nizak F1) ili tekući (klizanje). RMS ~ 1."""
    t = np.arange(n) / SR
    # ton: klizanje s prethodnog (40 ms), vibrato koji se razvija, podrhtavanje (nasumični hod ~0,4 %)
    pocetak = f0 if prije_f0 is None else prije_f0
    f = f0 + (pocetak - f0) * np.exp(-t / 0.04)
    hod = np.cumsum(rng.normal(0, 1, n // 160 + 2))
    hod = np.interp(np.arange(n), np.arange(len(hod)) * 160, hod - np.linspace(0, hod[-1], len(hod)))
    f = f * (1 + 0.012 * np.sin(2 * np.pi * rng.uniform(5.0, 6.2) * t) * np.minimum(1, t / 0.2)
             + 0.004 * hod / max(np.abs(hod).max(), 1e-9))
    faza = 2 * np.pi * np.cumsum(f) / SR
    vrsta, lokus = SUGLASNICI[suglasnik]
    ks = int({"zatvor": 0.05, "sum": 0.08, "nosni": 0.07, "tekuci": 0.05, "": 0.0}[vrsta] * SR)
    ks = min(ks, n // 3)
    F1, F2, F3 = (np.full(n, float(v)) for v in SAMOGLASNICI[samoglasnik])
    if lokus:                                 # formanti klize od lokusa do samoglasnika (60 ms nakon suglasnika)
        klizi = np.clip((t - ks / SR) / 0.06, 0, 1)
        F2 = lokus + (F2 - lokus) * klizi
        F1 = 300 + (F1 - 300) * klizi
    y = np.zeros(n, np.float64)
    for k in range(1, int(5000 / f0) + 1):
        hk = k * f
        w = sum(A / (1 + ((hk - F) / B) ** 2) for F, B, A in zip((F1, F2, F3), (90, 110, 160), (1.0, 0.7, 0.35)))
        y += w / k * np.sin(k * faza)
    y += 0.05 * np.sqrt(np.mean(y ** 2)) * _norm(_pojas(rng.normal(0, 1, n).astype(np.float32), 1500, 6000))  # dah
    env = np.clip(np.minimum((t - ks / SR) / 0.02, 1) * np.minimum(1, (n / SR - t) / 0.05), 0, 1)
    if vrsta == "nosni":                      # zvučno, ali prigušeno i tamno
        nos = _ton(f0, ks, 4, 2.0) * 0.3 if ks else np.zeros(0, np.float32)
        env[:ks] = 0
        y[:ks] += nos * np.sqrt(np.mean(y[ks:] ** 2)) / max(_rms(nos), 1e-9) * 0.3 if ks else 0
    elif vrsta == "tekuci":
        env[:ks] = 0.5
    out = y * env
    if vrsta == "zatvor" and ks:              # tišina pa kratki prasak na kraju zatvora
        pr = int(0.012 * SR)
        out[ks - pr:ks] = _pojas(rng.normal(0, 1, pr).astype(np.float32), 1500, 7000) * np.sqrt(np.mean(y ** 2))
    elif vrsta == "sum" and ks:
        od = 3500 if suglasnik == "s" else 2200
        out[:ks] = 0.5 * _norm(_pojas(rng.normal(0, 1, ks).astype(np.float32), od, 7800)) * np.sqrt(np.mean(y ** 2))
    return _norm(out.astype(np.float32))


def glazba_radio(trajanje_s, sjeme=11, glas=True):
    """Pjesma s radija bez snimke (M22.3b): bubanj (bas bubanj 1 i 3, doboš 2 i 4, činela u osminkama), bas u
    osminkama, akordi I–V–vi–IV (ili slično) i — kad `glas` — pjevač: slogovi na tonovima akorda s vibratom i
    formantima hrvatskih samoglasnika, uz suglasnike (šum) na početku nekih slogova i stanku za dah svake
    dvije mjere. Glazba je govoru najsličniji ne-govor: harmonici s formantima i ritam slogova kao u govoru.
    Tempo, tonalitet, akordi i melodija iz `sjeme`. RMS = 1."""
    n = int(trajanje_s * SR)
    rng = np.random.default_rng(sjeme)
    dob = 60.0 / rng.uniform(92, 128)
    mjera = 4 * dob
    korijen = int(rng.integers(43, 52))           # G2–D#3
    slijed = [(0, 7, 9, 5), (9, 5, 0, 7), (0, 5, 9, 7), (0, 9, 5, 7)][int(rng.integers(0, 4))]
    mjera_n = int(mjera * SR)
    bed = np.zeros(n + 3 * mjera_n, np.float32)       # zadnja mjera (i fraza od dvije) smije prijeći kraj
    vokal = np.zeros(n + 3 * mjera_n, np.float32)
    for m in range(int(np.ceil(trajanje_s / mjera))):
        s = int(m * mjera * SR)
        stupanj = slijed[m % 4]
        zvuci = _MOL_ZVUCI if stupanj == 9 else _DUR_ZVUCI
        akord = [korijen + 12 + stupanj + z for z in zvuci]
        # akordi: harmonici, mekan napad, cijela mjera
        for nota in akord:
            bed[s:s + mjera_n] += 0.22 * _ton(_hz(nota), mjera_n, 8, 1.3) * _anvelopa(mjera_n, 0.04 * SR, 1.5 * SR)
        # bas u osminkama
        osm = int(dob / 2 * SR)
        for j in range(8):
            a = s + j * osm
            bed[a:a + osm] += 0.5 * _ton(_hz(korijen - 12 + stupanj), osm, 4, 1.5) * _anvelopa(osm, 80, 0.12 * SR)
        # bubanj
        for j in range(4):
            a = s + int(j * dob * SR)
            if j in (0, 2):
                k = int(0.25 * SR)
                tt = np.arange(k) / SR
                f = 45 + 110 * np.exp(-tt / 0.03)
                bed[a:a + k] += 0.9 * np.sin(2 * np.pi * np.cumsum(f) / SR).astype(np.float32) * _anvelopa(k, 20, 0.07 * SR)
            else:
                k = int(0.18 * SR)
                sum_ = _pojas(rng.normal(0, 1, k).astype(np.float32), 1000, 6000)
                bed[a:a + k] += 0.5 * (_norm(sum_) + 0.5 * _ton(180, k, 2)) * _anvelopa(k, 10, 0.05 * SR)
        for j in range(8):
            a = s + j * osm
            k = int(0.05 * SR)
            bed[a:a + k] += 0.12 * _norm(_pojas(rng.normal(0, 1, k).astype(np.float32), 6000, 7900)) * _anvelopa(k, 5, 0.012 * SR)
        # pjevač: dvije mjere pjeva, pola mjere diše
        if glas and m % 2 == 0:
            t = 0.0
            prije_f0 = None
            dulj = 2 * mjera - dob / 2
            while t < dulj:
                trajanje = float(rng.choice([dob / 4, dob / 2, dob / 2, dob / 2, dob, 1.5 * dob]))
                trajanje = min(trajanje, dulj - t)
                if trajanje < 0.12:
                    break
                ak = akord if (t < mjera) else [korijen + 12 + slijed[(m + 1) % 4] + z for z in
                                                (_MOL_ZVUCI if slijed[(m + 1) % 4] == 9 else _DUR_ZVUCI)]
                nota = ak[int(rng.integers(0, 3))] + 12 * int(rng.integers(0, 2))
                a = s + int(t * SR)
                k = int(trajanje * SR)
                fn = float(_hz(nota))
                slog = pjevanje(fn, str(rng.choice(list(SAMOGLASNICI))), k, rng,
                                str(rng.choice(list(SUGLASNICI))), prije_f0)
                vokal[a:a + k] += slog
                prije_f0 = fn
                t += trajanje
    y = _norm(bed[:n]) + GLAS_PREMA_GLAZBI * _norm(vokal[:n]) if glas else _norm(bed[:n])
    return _norm(y.astype(np.float32))


def motor_u_leru(trajanje_s, sjeme=11):
    """Motor u leru (M22.3b): 4 cilindra, 4 takta, 800–950 o/min → paljenje 26–32 Hz (pluta ± 20 o/min) s
    harmonicima do ~1 kHz, pola reda (neujednačeni cilindri, „grub” ler) i tutnjava ispod 200 Hz. RMS = 1."""
    n = int(trajanje_s * SR)
    rng = np.random.default_rng(sjeme)
    okr = rng.uniform(800, 950)
    korak = SR // 10
    tocke = okr + np.clip(np.cumsum(rng.normal(0, 4, n // korak + 2)), -20, 20)
    f0 = 2 * np.interp(np.arange(n), np.arange(len(tocke)) * korak, tocke) / 60
    faza = 2 * np.pi * np.cumsum(f0) / SR
    y = sum(np.sin(k * faza + rng.uniform(0, 2 * np.pi)) / k ** 0.8 for k in range(1, 33))
    y = y + 0.3 * np.sin(0.5 * faza) + 0.15 * np.sin(1.5 * faza)
    X = np.fft.rfft(rng.normal(0, 1, n))
    f = np.fft.rfftfreq(n, 1 / SR)
    X *= np.where((f >= 15) & (f <= 200), 1 / np.maximum(f, 15), 0)
    return _norm((_norm(y.astype(np.float32)) + 0.3 * _norm(np.fft.irfft(X, n).astype(np.float32))))


def zvuk_u_stankama(n, stanke, vrsta, akt, snr_db=10.0, glazba_db=STANKE_GLAZBA_DB, sjeme=11):
    """Zvuk samo u dugim stankama (`stanke` [{s, e}] iz reference) → (niz duljine n, popis stanki).
    glazba: svaka stanka druga pjesma (radio), RMS `glazba_db` prema govoru; motor: motor u leru, u govornom
    pojasu na `snr_db` prema govoru (kao buka auta; None → 10 dB); oboje: zbroj. Rubovi STANKE_RUB_S od govora,
    pretapanje STANKE_PRETAPANJE_S. `akt` = aktivni govor (govor_aktivan) za razinu."""
    if vrsta not in U_STANKAMA:
        raise ValueError(f"u stankama: {vrsta} (može: {', '.join(U_STANKAMA)})")
    g = _rms(akt)
    out = np.zeros(n, np.float32)
    popis = []
    for i, st in enumerate(stanke):
        a, b = int((st["s"] + STANKE_RUB_S) * SR), min(n, int((st["e"] - STANKE_RUB_S) * SR))
        if b - a < SR:
            continue
        d = (b - a) / SR
        y = np.zeros(b - a, np.float32)
        if vrsta in ("glazba", "oboje"):
            y += glazba_radio(d, sjeme * 1000 + i)[:b - a] * np.float32(g * 10 ** (glazba_db / 20))
        if vrsta in ("motor", "oboje"):
            m = motor_u_leru(d, sjeme * 1000 + 500 + i)[:b - a]
            sp = snr_pojas(akt, m)
            if sp is not None:
                y += m * np.float32(10 ** ((sp - (10.0 if snr_db is None else snr_db)) / 20))
        p = int(STANKE_PRETAPANJE_S * SR)
        if len(y) > 2 * p:
            y[:p] *= np.linspace(0, 1, p, dtype=np.float32)
            y[-p:] *= np.linspace(1, 0, p, dtype=np.float32)
        out[a:b] += y
        popis.append({"s": round(a / SR, 3), "e": round(b / SR, 3), "misao": st.get("misao")})
    return out, popis


def _ispravan_zip(put):
    """Cijeli DEMAND zip (prekinuto skidanje ili HTML stranica greške nisu)."""
    try:
        with zipfile.ZipFile(put) as z:
            return any(i.lower().endswith(".wav") for i in z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def preuzmi_demand(mapa, pokusaja=None, cekanje_s=None):
    """TCAR_16k.zip u `mapa` (preskoči ako već postoji — predmemorija CI-ja). Zenodo zna vratiti 500 ili prekinuti
    vezu → do `pokusaja` puta s rastućim čekanjem; neispravan zip (i u predmemoriji) se ne prihvaća."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    cilj = mapa / DEMAND_ZIP
    if cilj.exists() and cilj.stat().st_size:
        if _ispravan_zip(cilj):
            return cilj
        print(f"UPOZORENJE: {cilj} nije ispravan zip → skidam ponovno", flush=True)
        cilj.unlink()
    pokusaja = DEMAND_POKUSAJA if pokusaja is None else max(1, int(pokusaja))
    cekanje_s = DEMAND_CEKANJE_S if cekanje_s is None else float(cekanje_s)
    tmp = cilj.with_name(DEMAND_ZIP + ".dio")
    greska = None
    for i in range(1, pokusaja + 1):
        print(f"skidam {DEMAND_URL} (pokušaj {i} / {pokusaja})", flush=True)
        try:
            with urllib.request.urlopen(urllib.request.Request(DEMAND_URL, headers={"User-Agent": "shofe-ci"}),
                                        timeout=300) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            if not _ispravan_zip(tmp):
                raise ValueError("skinuta datoteka nije zip s WAV-ovima")
            tmp.replace(cilj)
            return cilj
        except Exception as e:  # noqa: BLE001 — HTTP 500, prekid veze, krnji zip
            greska = e
            print(f"  DEMAND nije skinut ({e})", flush=True)
            tmp.unlink(missing_ok=True)
            if i < pokusaja and cekanje_s > 0:
                time.sleep(cekanje_s * i)
    raise OSError(f"DEMAND TCAR nije skinut ni nakon {pokusaja} pokušaja: {greska}")


def zamjena_dopustena(env=None):
    """Smije li se bez DEMAND-a tiho uzeti sintetska buka? Lokalno (bez interneta, testovi) da; u CI-ju ne —
    sintetska buka je drugi zvuk i mjerenje se više ne može usporediti (M21.1b6). `SHOFE_DEMAND_ZAMJENA` = 1 / 0
    izričito odlučuje."""
    env = os.environ if env is None else env
    v = (env.get(ZAMJENA_ENV) or "").strip().lower()
    if v in ("1", "da", "true", "yes"):
        return True
    if v in ("0", "ne", "false", "no"):
        return False
    return (env.get("GITHUB_ACTIONS") or "").lower() != "true"


def demand_ili_zamjena(izvor, kanal=1, zamjena=None, zamjena_opis="sintetska buka auta"):
    """→ (buka RMS 1, ime WAV-a u zipu) ili None kad DEMAND nije dostupan, a zamjena je dopuštena (upozorenje).
    Kad nije dopuštena (CI), prekida s jasnom porukom umjesto da mjerenje tiho dobije drugi zvuk."""
    try:
        return buka_demand(preuzmi_demand(izvor), kanal)
    except Exception as e:  # noqa: BLE001 — bez interneta / Zenodo ne radi
        if not (zamjena_dopustena() if zamjena is None else zamjena):
            raise SystemExit(f"GREŠKA: DEMAND TCAR nije dostupan ({e}) — prekid umjesto sintetske buke "
                             f"(drugi zvuk, mjerenje ne bi bilo usporedivo). Pokreni posao ponovno; "
                             f"{ZAMJENA_ENV}=1 dopušta zamjenu.") from e
        print(f"UPOZORENJE: DEMAND nije dostupan ({e}) → {zamjena_opis}", flush=True)
        return None


def buka_demand(zip_put, kanal=1):
    """Mikrofon `kanal` iz DEMAND zipa (…/ch01.wav), RMS = 1."""
    with zipfile.ZipFile(zip_put) as z:
        imena = [i for i in z.namelist() if i.lower().endswith(".wav")]
        trazeno = f"ch{kanal:02d}.wav"
        ime = next((i for i in imena if i.lower().endswith(trazeno)), None) or (sorted(imena) or [None])[0]
        if not ime:
            raise ValueError(f"{zip_put}: nema WAV-a")
        x = citaj_wav(io.BytesIO(z.read(ime)))
    x = x - float(np.mean(x))
    return _norm(_pojas(x, 20, SR / 2)), ime


def razvuci(buka, n, sjeme=11):
    """Buka ponovljena do `n` uzoraka, od nasumičnog mjesta, s pretapanjem na spojevima (bez klika)."""
    p = int(PRETAPANJE_S * SR)
    if len(buka) <= 2 * p:
        raise ValueError("buka je prekratka")
    start = int(np.random.default_rng(sjeme).integers(0, len(buka) - p))
    buka = np.concatenate([buka[start:], buka[:start]])
    out = buka[:n].copy() if len(buka) >= n else buka.copy()
    ulaz, izlaz = np.linspace(0, 1, p, dtype=np.float32), np.linspace(1, 0, p, dtype=np.float32)
    while len(out) < n:
        rep = out[-p:] * izlaz + buka[:p] * ulaz
        out = np.concatenate([out[:-p], rep, buka[p:]])
    return out[:n].astype(np.float32)


def odsjecci_govora(ref):
    """Rasponi govora iz reference: rečenice (FLEURS: s, e) ili, kad rečenice nemaju vremena (make_govori /
    make_sabor: rečenica = raspon snimki), snimke pa govori (M17.2c)."""
    for kljuc in ("recenice", "snimke", "govori"):
        r = [x for x in ref.get(kljuc) or [] if "s" in x and "e" in x]
        if r:
            return r
    return []


def govor_aktivan(x, recenice):
    """Uzorci govora unutar rečenica reference, samo iznad −40 dB od vrha rečenice (bez stanki u rečenici)."""
    dijelovi = []
    for r in recenice:
        y = x[int(r["s"] * SR):int(r["e"] * SR)]
        if len(y):
            vrh = float(np.abs(y).max())
            dijelovi.append(y[np.abs(y) > vrh * 10 ** (-40 / 20)] if vrh > 0 else y[:0])
    return np.concatenate(dijelovi) if dijelovi else x[:0]


def snr_pojas(govor, buka, od=GOVORNI_POJAS[0], do=GOVORNI_POJAS[1]):
    """SNR (dB) samo u frekvencijskom pojasu od–do (snage iz spektra)."""
    def snaga(x):
        if not len(x):
            return 0.0
        X = np.abs(np.fft.rfft(np.asarray(x, np.float64))) ** 2
        f = np.fft.rfftfreq(len(x), 1 / SR)
        return float(X[(f >= od) & (f <= do)].sum() / len(x) ** 2)
    g, b = snaga(govor), snaga(buka)
    return round(float(10 * np.log10(g / b)), 1) if g > 0 and b > 0 else None


MJERE = ("pojas", "siroko")


def pomijesaj(govor, recenice, buka, snr_db, mjera="pojas"):
    """Govor + buka na zadanom SNR-u (govor samo dok se govori). `mjera` „pojas" (zadano): SNR u govornom pojasu
    300–3400 Hz — buka auta je većinom ispod 300 Hz, pa širokopojasni SNR govori malo o razumljivosti (prvo
    mjerenje #121: širokopojasno 0 dB = 31 dB u govornom pojasu, nijedan model nije ni primijetio buku);
    „siroko": širokopojasno. Ako zbroj prijeđe vrh 0,95, sve se stiša (kao snimač u glasnom autu). → (zvuk, podaci)."""
    akt = govor_aktivan(govor, recenice)
    g = _rms(akt)
    b = buka * np.float32(g / 10 ** (snr_db / 20) / max(_rms(buka), 1e-12))
    # govorni pojas: isti broj uzoraka buke kao aktivnog govora (iz sredine), da spektri budu usporedivi
    s = max(0, len(b) // 2 - len(akt) // 2)
    if mjera == "pojas":
        sp = snr_pojas(akt, b[s:s + len(akt)])
        if sp is not None:      # SNR je linearan u pojačanju buke
            b = b * np.float32(10 ** ((sp - snr_db) / 20))
    zvuk = govor + b
    vrh = float(np.abs(zvuk).max())
    poj = np.float32(0.95 / vrh) if vrh > 0.95 else np.float32(1)
    siroko = round(float(20 * np.log10(g / _rms(b))), 1) if g > 0 and _rms(b) > 0 else None
    pojas = snr_pojas(akt, b[s:s + len(akt)])
    podaci = {"snr_db": pojas if mjera == "pojas" else siroko, "mjera": mjera, "snr_siroko_db": siroko,
              "snr_govorni_pojas_db": pojas,
              "govor_dbfs": round(float(20 * np.log10(g * poj)), 1) if g > 0 else None,
              "buka_dbfs": round(float(20 * np.log10(_rms(b) * poj)), 1),
              "smanjeno_db": round(float(-20 * np.log10(poj)), 1)}
    return (zvuk * poj).astype(np.float32), podaci


def citaj_u_stankama(tekst, glazba_db=STANKE_GLAZBA_DB):
    """„glazba”, „oboje:-6” (glazba −6 dB prema govoru), „” → (vrsta ili None, glazba_db)."""
    tekst = (tekst or "").strip().lower()
    if not tekst:
        return None, glazba_db
    vrsta, _, db = tekst.partition(":")
    if vrsta not in U_STANKAMA:
        raise SystemExit(f"GREŠKA: --u-stankama {tekst} (može: {', '.join(U_STANKAMA)}, uz :dB za glazbu)")
    return vrsta, float(db.replace(",", ".")) if db.strip() else glazba_db


def napravi(govor_dir, izlaz, snr_db, buka="demand", izvor=None, sjeme=11, mjera="pojas", u_stankama=None,
            glazba_db=STANKE_GLAZBA_DB):
    """Kopija mape govora (referenca.json, tekstovi.json) s bukom u govor.wav i buka.json. `snr_db` None = bez
    buke (ista mapa, za usporedbu u istom poslu). M22.3b: `u_stankama` (glazba / motor / oboje) — u duge stanke
    reference (make_pokusaji.py --duge-stanke) još i radio i / ili motor u leru; buka auta ide preko svega."""
    govor_dir, izlaz = Path(govor_dir), Path(izlaz)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor_dir / "govor.wav")
    stanke_podaci = None
    if u_stankama:
        stanke = ref.get("duge_stanke") or []
        if not stanke:
            raise SystemExit(f"GREŠKA: {govor_dir} nema dugih stanki (make_pokusaji.py --duge-stanke) — "
                             f"zvuk „{u_stankama}” u stankama nema kamo")
        dodatak, popis = zvuk_u_stankama(len(x), stanke, u_stankama, govor_aktivan(x, odsjecci_govora(ref)),
                                         snr_db, glazba_db, sjeme)
        x = (x + dodatak).astype(np.float32)
        stanke_podaci = {"vrsta": u_stankama, "glazba_db": glazba_db if u_stankama != "motor" else None,
                         "motor_snr_db": (10.0 if snr_db is None else snr_db) if u_stankama != "glazba" else None,
                         "stanki": len(popis), "sekundi": round(sum(s["e"] - s["s"] for s in popis), 1),
                         "izvor": "sintetski (make_buka_auta.glazba_radio / motor_u_leru)"}
    izlaz.mkdir(parents=True, exist_ok=True)
    for ime in ("tekstovi.json",):
        if (govor_dir / ime).exists():
            shutil.copyfile(govor_dir / ime, izlaz / ime)
    if snr_db is None:
        podaci = {"snr_db": None, "buka": "bez buke", "izvor_buke": None}
        zvuk = x
    else:
        opis, datoteka = None, None
        if buka == "demand":
            d = demand_ili_zamjena(Path(izvor) if izvor else izlaz.parent / "demand_izvor")
            if d:
                b, datoteka = d
                opis = DEMAND_IZVOR
            else:                       # lokalno bez interneta → sintetska, ali zapisano u buka.json
                buka = "sinteticka"
        if buka == "sinteticka":
            b = buka_sinteticka(min(len(x) / SR, 300.0), sjeme)
            opis = "sintetska (motor 4 cilindra + cesta + vjetar)"
        elif buka == "unutrasnjost":
            b = buka_unutrasnjost(min(len(x) / SR, 300.0), sjeme)
            opis = "sintetska unutrašnjost auta (spektar kao DEMAND TCAR)"
        zvuk, podaci = pomijesaj(x, odsjecci_govora(ref), razvuci(b, len(x), sjeme), snr_db, mjera)
        podaci.update({"buka": buka, "izvor_buke": opis, "datoteka": datoteka, "trazeni_snr_db": snr_db})
    if stanke_podaci:
        podaci["u_stankama"] = stanke_podaci
    podaci["snr_procjena_db"], podaci["upozorenje"] = procjena(zvuk)
    pisi_wav(izlaz / "govor.wav", zvuk)
    ref = dict(ref, izvor=(ref.get("izvor") or "govor") + (f" + buka auta {podaci['snr_db']} dB" if snr_db is not None
                                                            else ""), buka=podaci)
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    (izlaz / "buka.json").write_text(json.dumps(podaci, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{izlaz}: {podaci.get('izvor_buke') or 'bez buke'}, SNR u govornom pojasu "
          f"{podaci.get('snr_govorni_pojas_db')} dB, širokopojasno {podaci.get('snr_siroko_db')} dB, "
          f"stišano {podaci.get('smanjeno_db')} dB; procjena iz snimke {podaci['snr_procjena_db']} dB"
          + (" (upozorenje)" if podaci["upozorenje"] else "")
          + (f"; u {stanke_podaci['stanki']} dugih stanki ({stanke_podaci['sekundi']} s): {u_stankama}"
             if stanke_podaci else ""))
    return podaci


def umjeri(govor_dir, razine, buka="demand", izvor=None, sjeme=11):
    """Procjena SNR-a (transcribe.snr_procjena) na istom govoru s bukom na više razina — bez modela. → redci."""
    govor_dir = Path(govor_dir)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor_dir / "govor.wav")
    opis = None
    if buka == "demand":
        d = demand_ili_zamjena(Path(izvor) if izvor else govor_dir.parent / "demand_izvor")
        if d:
            b, _ = d
            opis = DEMAND_IZVOR
        else:
            buka = "sinteticka"
    if buka != "demand":
        b = (buka_unutrasnjost if buka == "unutrasnjost" else buka_sinteticka)(min(len(x) / SR, 300.0), sjeme)
        opis = buka
    b = razvuci(b, len(x), sjeme)
    redci = []
    for snr in razine:
        if snr is None:
            zvuk, stvarni = x, None
        else:
            zvuk, pod = pomijesaj(x, odsjecci_govora(ref), b, snr)
            stvarni = pod["snr_govorni_pojas_db"]
        p, upoz = procjena(zvuk)
        redci.append({"snr_db": stvarni, "procjena_db": p, "upozorenje": upoz, "buka": opis,
                      "razlika_db": None if p is None or stvarni is None else round(p - stvarni, 1)})
    return redci


def tablica_procjene(redci):
    T = _transcribe()
    red = ["### Procjena buke iz snimke (transcribe.snr_procjena)", "",
           f"Isti govor + {next((r['buka'] for r in redci if r['buka']), '–')}. Ispod "
           f"{_br(T.VRLO_BUCNO_SNR_DB)} dB procjene Shofe upozori na puno grešaka.", "",
           "| SNR u pojasu | procjena | razlika | upozorenje |", "|---|---|---|---|"]
    for r in redci:
        red.append(f"| {'bez buke' if r['snr_db'] is None else _br(r['snr_db']) + ' dB'} | "
                   f"{'–' if r['procjena_db'] is None else _br(r['procjena_db']) + ' dB'} | "
                   f"{'–' if r['razlika_db'] is None else ('+' if r['razlika_db'] >= 0 else '') + _br(r['razlika_db'])} | "
                   f"{'⚠️' if r['upozorenje'] else '–'} |")
    return "\n".join(red)


# --- tablica iz više razina ---------------------------------------------------------------------------------
def _pc(x):
    return "–" if x is None else f"{x * 100:.1f} %".replace(".", ",")


def _br(x, d=1):
    if x is None:
        return "–"
    t = f"{x:.{d}f}"
    return (t[1:] if t.startswith("-") and float(t) == 0 else t).replace(".", ",")   # bez „-0"


def _db(x):
    """Razina buke: cijeli broj bez decimale („10"), inače jedna („7,5")."""
    return _br(x, 0 if x is not None and abs(x - round(x)) < 0.05 else 1)


def _bez_varijanti(putovi, mapa):
    return [p for p in putovi if VARIJANTE_MAPA not in p.relative_to(mapa).parts]


def _ucitaj(mapa):
    """mjerenje.json + buka.json iz mape artefakta (traži i u podmapama; mjerni načini M19.2b2b iz
    `varijante/` se ne miješaju u zadano)."""
    mapa = Path(mapa)
    m = next(iter(sorted(_bez_varijanti(mapa.rglob("mjerenje.json"), mapa))), None)
    b = next(iter(sorted(_bez_varijanti(mapa.rglob("buka.json"), mapa))), None)
    if not m:
        return None
    rez = json.loads(m.read_text(encoding="utf-8"))
    rez["_buka"] = json.loads(b.read_text(encoding="utf-8")) if b else {}
    return rez


def redak(rez, whisper="skupno", motor="parakeet"):
    n = rez.get("nacini", {})
    wh, pk = n.get(whisper) or {}, n.get(motor) or {}
    bk = rez.get("_buka", {})
    raz = round(pk["wer"] - wh["wer"], 4) if pk.get("wer") is not None and wh.get("wer") is not None else None
    ubrz = round(pk["brzina"] / wh["brzina"], 2) if pk.get("brzina") and wh.get("brzina") else None
    m = pk.get("mreza") or {}
    mjera = bk.get("mjera") or "siroko"     # prvo mjerenje (#121, 41d8bca) bilo je širokopojasno
    drugi = bk.get("snr_siroko_db") if mjera == "pojas" else bk.get("snr_govorni_pojas_db")
    return {"snr_db": bk.get("snr_db"), "mjera": mjera, "snr_drugi_db": drugi, "buka": bk.get("izvor_buke"),
            "stisano_db": bk.get("smanjeno_db"),
            "wer_whisper": wh.get("wer"), "wer_parakeet": pk.get("wer"), "razlika": raz,
            "ispustene_whisper": wh.get("ispustene"), "ispustene_parakeet": pk.get("ispustene"),
            "mreza": f"{m.get('dijelova')} / {m.get('od')}" if m else None, "ubrzanje": ubrz,
            "ram_gb": pk.get("ram_gb"), "procesor": rez.get("procesor"),
            # buka mijenja točnost; brzina ovisi o stroju (razine idu usporedno na različitim CI strojevima),
            # pa se pravilo brzine provjerava u `motori`/`lanac`, a ovdje samo WER
            "oba_ne": raz is not None and min(wh["wer"], pk["wer"]) >= OBA_NE_WER,
            "govor_s": (pk.get("mreza") or {}).get("govor_s"),
            "snr_procjena_db": bk.get("snr_procjena_db"), "upozorenje": bk.get("upozorenje"),
            "ok": None if raz is None or min(wh["wer"], pk["wer"]) >= OBA_NE_WER else raz <= PRAVILO_WER_BODOVA}



def zakljucak(redci):
    """Najniži SNR na kojem Parakeet još drži pravilo (≤ 2 boda od whispera) i prvi na kojem ga gubi."""
    s_bukom = sorted((r for r in redci if r["razlika"] is not None and r["snr_db"] is not None
                      and not r.get("oba_ne")), key=lambda r: -r["snr_db"])
    oba_ne = [r["snr_db"] for r in redci if r.get("oba_ne") and r["snr_db"] is not None]
    bez = next((r for r in redci if r["snr_db"] is None and r["razlika"] is not None), None)
    pada = next((r for r in s_bukom if r["razlika"] > PRAVILO_WER_BODOVA), None)
    drzi = [r for r in s_bukom if r["razlika"] <= PRAVILO_WER_BODOVA and (not pada or r["snr_db"] > pada["snr_db"])]
    return {"bez_buke": bez["razlika"] if bez else None, "drzi_do_db": drzi[-1]["snr_db"] if drzi else None,
            "pada_na_db": pada["snr_db"] if pada else None,
            "razlika_pada": pada["razlika"] if pada else None,
            "oba_ne_od_db": max(oba_ne) if oba_ne else None}


def tablica(rezultati):
    redci = sorted((redak(r) for r in rezultati if r), key=lambda r: -(r["snr_db"] if r["snr_db"] is not None else 1e9))
    if not redci:
        return "Nema mjerenja buke.", redci, {}
    z = zakljucak(redci)
    buka = next((r["buka"] for r in redci if r["buka"]), "–")
    pojas = any(r["mjera"] == "pojas" for r in redci if r["snr_db"] is not None)
    red = ["### Buka auta: whisper (skupno) ↔ Parakeet (zadano za epizode)", "",
           f"FLEURS hr (pravi govor) + {buka}. SNR "
           + ("u govornom pojasu 300–3400 Hz (u zagradi širokopojasno)" if pojas else
              "širokopojasno (u zagradi u govornom pojasu 300–3400 Hz)")
           + f"; buka i kroz stanke. Pravilo točnosti za zadano: Parakeet najviše {_br(PRAVILO_WER_BODOVA * 100, 0)} "
           "boda lošiji od whispera. Brzina ovisi o stroju (razine idu usporedno na različitim CI strojevima) — "
           "pravilo brzine (≥ 2×) provjeravaju `motori` i `lanac`.", "",
           "| SNR | WER whisper | WER Parakeet | razlika | ispuštene (w / P) | mreža → whisper | ubrzanje | RAM P | stroj | WER ≤ 2 boda | procjena iz snimke |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in redci:
        snr = "bez buke" if r["snr_db"] is None else f"{_db(r['snr_db'])} dB ({_br(r['snr_drugi_db'], 0)} dB)"
        stroj = (r.get("procesor") or "–").replace("(R)", "").replace("Processor", "").replace("  ", " ").strip()
        red.append(f"| {snr} | {_pc(r['wer_whisper'])} | {_pc(r['wer_parakeet'])} | "
                   f"{'–' if r['razlika'] is None else ('+' if r['razlika'] >= 0 else '') + _br(r['razlika'] * 100)} | "
                   f"{_pc(r['ispustene_whisper'])} / {_pc(r['ispustene_parakeet'])} | {r['mreza'] or '–'} | "
                   f"{_br(r['ubrzanje'], 1)}× | {_br(r['ram_gb'], 1)} GB | {stroj} | "
                   f"{'⚠️ oba ne čuju' if r.get('oba_ne') else '–' if r['ok'] is None else ('✅' if r['ok'] else '❌')} | "
                   + ("–" if r.get("snr_procjena_db") is None else
                      _br(r["snr_procjena_db"]) + " dB" + (" ⚠️" if r.get("upozorenje") else ""))
                   + " |")
    if z["pada_na_db"] is None and z["drzi_do_db"] is None:
        red += ["", "**Nema razine buke na kojoj oba motora rade** — usporedba ne vrijedi."]
    elif z["pada_na_db"] is None:
        red += ["", f"**Parakeet drži pravilo točnosti na svim razinama buke na kojima motori rade** "
                    f"(do {_db(z['drzi_do_db'])} dB) → `--motor auto` ostaje Parakeet i za snimke iz auta."]
    else:
        red += ["", f"**Parakeet gubi pravilo na {_db(z['pada_na_db'])} dB** (+{_br(z['razlika_pada'] * 100)} boda)"
                + (f", drži do {_db(z['drzi_do_db'])} dB" if z["drzi_do_db"] is not None else "")
                + ". Pazi: whisper (skupno) u jakoj buci koleba ±2–4 boda između CI strojeva, pa jedan prolaz ne "
                "odlučuje o motoru (ODLUKE M7.5d3)."]
    if z["oba_ne_od_db"] is not None:
        red += ["", f"**Na {_db(z['oba_ne_od_db'])} dB i manje ni whisper ni Parakeet ne čuju govor** (WER ≥ "
                    f"{_br(OBA_NE_WER * 100, 0)} %; 0 riječi = VAD nije našao govor) — tu ne odlučuje motor nego "
                    "priprema zvuka prije VAD-a (niske frekvencije buke, glasnoća)."]
    return "\n".join(red), redci, z


# --- M19.2b2b: mjerni načini prepoznavanja u buci (FLEURS hr, WER), na istom stroju kao zadano -------------------
# Na AMI-ju (engleski razgovor, M19.2b2a) „čišćenje + VAD 0,3” i „VAD na očišćenom” napišu +6–7 % riječi u buci
# auta, ali „krivo” raste. Prije nego postanu zadani uz jaku tutnjavu, isti načini na hrvatskom čitanom govoru u
# buci: WER (ne samo napisano), izmišljene riječi u stankama, ispuštene rečenice, oba motora. Whisper u jakoj buci
# koleba ±3–4 boda između CI strojeva (ODLUKE M7.5d3), zato se svaki način mjeri u istom poslu (istom stroju)
# kao zadano, u `<rad>/varijante/<oznaka>/`. Oblik kao `govornici.yml` `asr_varijante`:
#   "oznaka:KLJUC=V,KLJUC=V;oznaka2:…" — ključ bez „SHOFE_” dobije „SHOFE_” (vad_prag=0.3 → SHOFE_VAD_PRAG=0.3).
VARIJANTE_MAPA = "varijante"
ZADANE_VARIJANTE = ("cist03:priprema_ciscenje=spektar,vad_prag=0.3;vadcist:vad_zvuk=ciscenje;"
                    "vadcist03:vad_zvuk=ciscenje,vad_prag=0.3;cist:priprema_ciscenje=spektar")
VARIJANTA_TOLERANCIJA = 0.01   # način ne smije ni na jednoj razini buke biti > 1 bod WER-a lošiji od zadanog


def varijanta(tekst):
    """„oznaka:KLJUC=V,…” → (oznaka, env). Bez oznake: oznaka od ključeva. Prazno → (None, {})."""
    tekst = (tekst or "").strip()
    if not tekst:
        return None, {}
    oznaka, _, dio = tekst.partition(":")
    if not dio and "=" in oznaka:
        oznaka, dio = "", oznaka
    env = {}
    for par in dio.split(","):
        if not par.strip():
            continue
        k, jednako, v = par.partition("=")
        k, v = k.strip().upper(), v.strip()
        if not jednako or not k:
            raise ValueError(f"varijanta: „{par}” nije KLJUC=VRIJEDNOST")
        env[k if k.startswith("SHOFE_") else "SHOFE_" + k] = v
    oznaka = oznaka.strip() or "_".join(f"{k.removeprefix('SHOFE_').lower()}-{v}" for k, v in env.items())
    oznaka = "".join(c if c.isalnum() or c in "_.-" else "_" for c in oznaka)
    if not env:
        raise ValueError(f"varijanta „{tekst}” nema nijedan KLJUC=VRIJEDNOST")
    return oznaka, env


def varijante(tekst):
    """„a:…;b:…” → [(oznaka, env)], bez praznih; oznake jedinstvene."""
    out = [v for v in (varijanta(d) for d in (tekst or "").split(";")) if v[0]]
    oznake = [o for o, _ in out]
    if len(set(oznake)) != len(oznake) or "zadano" in oznake:
        raise ValueError(f"varijante: oznake moraju biti jedinstvene i ne „zadano” ({oznake})")
    return out


def _pokreni_mjerenje(rad, govor, nacini, env):
    import subprocess
    cmd = [sys.executable, str(Path(__file__).resolve().parent / "mjerenje_transkripcije.py"), str(rad),
           "--govor", str(govor), "--nacini", nacini]
    return subprocess.run(cmd, env=env).returncode


def mjeri_varijante(govor, rad, tekst, nacini="skupno,parakeet", pokreni=_pokreni_mjerenje, ispis=print):
    """Svaki način iz `tekst` → mjerenje_transkripcije u `rad/varijante/<oznaka>` s njegovim prekidačima (bez
    sažetka u GITHUB_STEP_SUMMARY: zajednička tablica je `varijante`). → {oznaka: postoji li mjerenje.json}."""
    gotovo = {}
    for oznaka, env in varijante(tekst):
        mapa = Path(rad) / VARIJANTE_MAPA / oznaka
        mapa.mkdir(parents=True, exist_ok=True)
        e = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY" and k not in MJERNI_KLJUCEVI}
        e.update(env, PYTHONUTF8="1")
        ispis(f"\n=== način {oznaka}: " + ", ".join(f"{k}={v}" for k, v in env.items()), flush=True)
        pokreni(mapa, govor, nacini, e)
        gotovo[oznaka] = (mapa / "mjerenje.json").exists()
    return gotovo


# prekidači koji se ne smiju naslijediti iz okoline posla (zadano mora ostati zadano, način samo svoje)
MJERNI_KLJUCEVI = ("SHOFE_VAD_PRAG", "SHOFE_VAD", "SHOFE_PRIPREMA_FILTAR_HZ", "SHOFE_PRIPREMA_CISCENJE",
                   "SHOFE_PRIPREMA_AF", "SHOFE_VAD_ZVUK", "SHOFE_VAD_ODSJECCI",
                   "SHOFE_CISCENJE_MIJES", "SHOFE_BUKA_WHISPER_ULAZ",
                   "SHOFE_CISCENJE_MODEL", "SHOFE_CISCENJE_PRIGUSENJE")

# M21.1b: miješanje izvornog i očišćenog zvuka (observation adding) na putu „govor u buci” (ne isključuje ga kao
# prekidači M19.2b1): udio izvornog 0,3 / 0,5 / 0,7 za oba motora (Parakeet zadano 0 = potpuno očišćen, whisper
# zadano neočišćen = 1). `buka.yml` ručno s `varijante` = ovo. Od 0.99.63 (M21.1b3) zadano je za kratke snimke
# DPDFNet2 → ciscenje_model=spektar drži mjerenje na spektralnom oduzimanju kao u M21.1b1.
VARIJANTE_M21_1B = ";".join(f"oa{int(u * 10):02d}:ciscenje_model=spektar,ciscenje_mijes={u},buka_whisper_ulaz=ciscenje"
                            for u in (0.3, 0.5, 0.7))

# M21.1b2: neuronsko čišćenje (ciscenje.py, sherpa-onnx) umjesto spektralnog oduzimanja na putu „govor u buci”,
# oba motora prepoznaju očišćen zvuk: GTCRN (MIT, 48 K parametara), DPDFNet-2 (Apache-2.0, 2,5 M) potpuno,
# s 50 % izvornog (observation adding — uz artefakte neuronskog čišćenja ima smisla) i s granicom prigušenja 12 dB.
VARIJANTE_M21_1B2 = ("gtcrn:ciscenje_model=gtcrn,buka_whisper_ulaz=ciscenje;"
                     "dpdf2:ciscenje_model=dpdfnet2,buka_whisper_ulaz=ciscenje;"
                     "dpdf2oa05:ciscenje_model=dpdfnet2,ciscenje_mijes=0.5,buka_whisper_ulaz=ciscenje;"
                     "dpdf2p12:ciscenje_model=dpdfnet2,ciscenje_prigusenje=12,buka_whisper_ulaz=ciscenje")

# M21.1b3 (0.99.63): zadano je za snimke do 15 min DPDFNet2 + 50 % izvornog za oba motora (= dpdf2oa05 iz
# M21.1b2). Ponovljeno mjerenje na drugom stroju uspoređuje ga sa starim putem (0.99.62: spektralno oduzimanje,
# Parakeet potpuno očišćen, whisper neočišćen) na ISTOM stroju. `buka.yml` ručno s `varijante` = ovo.
VARIJANTE_M21_1B3 = "spektar:ciscenje_model=spektar"


def ucitaj_varijante(mapa):
    """Mapa artefakta jedne razine → (zadano, {oznaka: rezultat}) — `varijante/<oznaka>/mjerenje.json`."""
    mapa = Path(mapa)
    zad = _ucitaj(mapa)
    out = {}
    for m in sorted(mapa.rglob("mjerenje.json")):
        dijelovi = m.relative_to(mapa).parts
        if VARIJANTE_MAPA in dijelovi[:-1]:
            i = dijelovi.index(VARIJANTE_MAPA)
            if i + 3 == len(dijelovi):          # varijante/<oznaka>/mjerenje.json
                out[dijelovi[i + 1]] = json.loads(m.read_text(encoding="utf-8"))
    return zad, out


def _motor(rez, k):
    return ((rez or {}).get("nacini") or {}).get(k) or {}


def redak_varijante(zad, var, oznaka, motori=("skupno", "parakeet")):
    """Jedna razina × jedan način: WER i razlika prema zadanom za svaki motor, ispuštene, izmišljene u stankama,
    trajanje prema zadanom (isti stroj)."""
    bk = (zad or {}).get("_buka", {})
    r = {"snr_db": bk.get("snr_db"), "oznaka": oznaka}
    for k in motori:
        z, v = _motor(zad, k), _motor(var, k)
        wz, wv = z.get("wer"), v.get("wer")
        izm_z, izm_v = sum((z.get("izmisljene") or {}).values()), sum((v.get("izmisljene") or {}).values())
        r[k] = {"wer": wv, "wer_zadano": wz,
                "razlika": None if wz is None or wv is None else round(wv - wz, 4),
                "ispustene": v.get("ispustene"), "ispustene_zadano": z.get("ispustene"),
                "izmisljene": izm_v if v else None, "izmisljene_zadano": izm_z if z else None,
                "trajanje": round(v["ukupno_s"] / z["ukupno_s"], 2) if v.get("ukupno_s") and z.get("ukupno_s")
                else None,
                "oba_ne": wz is not None and wz >= OBA_NE_WER}
    return r


def zakljucak_varijante(redci, motori=("skupno", "parakeet")):
    """Za zadano uz jaku tutnjavu: na svakoj razini buke (bez „bez buke” i razina gdje zadano ne čuje) način
    nijednim motorom nije > 1 bod gori, a barem jednim je u prosjeku bolji. → {oznaka: {...}}."""
    out = {}
    for oz in dict.fromkeys(r["oznaka"] for r in redci):
        rr = [r for r in redci if r["oznaka"] == oz and r["snr_db"] is not None]
        z = {"razine": sorted({r["snr_db"] for r in rr}, reverse=True)}
        for k in motori:
            d = [r[k]["razlika"] for r in rr if r[k]["razlika"] is not None and not r[k]["oba_ne"]]
            z[k] = {"prosjek": round(sum(d) / len(d), 4) if d else None, "najgore": max(d) if d else None,
                    "razina": len(d)}
        bez = next((r for r in redci if r["oznaka"] == oz and r["snr_db"] is None), None)
        z["bez_buke"] = {k: bez[k]["razlika"] for k in motori} if bez else None
        mjereno = [k for k in motori if z[k]["razina"]]
        z["ok"] = bool(mjereno) and all(z[k]["najgore"] <= VARIJANTA_TOLERANCIJA for k in mjereno) \
            and any(z[k]["prosjek"] < 0 for k in mjereno)
        out[oz] = z
    return out


def _d(x):
    return "–" if x is None else ("+" if x >= 0 else "") + _br(x * 100)


def tablica_varijanti(mape, motori=("skupno", "parakeet")):
    redci = []
    for m in mape:
        zad, var = ucitaj_varijante(m)
        if not zad:
            continue
        for oz, v in var.items():
            r = redak_varijante(zad, v, oz, motori)
            redci.append(r)
    if not redci:
        return "", redci, {}
    redci.sort(key=lambda r: (r["oznaka"], -(r["snr_db"] if r["snr_db"] is not None else 1e9)))
    z = zakljucak_varijante(redci, motori)
    ime = {"skupno": "whisper", "parakeet": "Parakeet"}
    red = ["### Mjerni načini prepoznavanja u buci auta (M19.2b2b): FLEURS hr, isti stroj kao zadano", "",
           "WER načina (u zagradi razlika prema zadanom u bodovima; − = bolje). Izmišljene = riječi u stankama "
           "bez govora. Trajanje = prema zadanom na istom stroju. Pravilo za zadano uz jaku tutnjavu: na svakoj "
           f"razini buke nijednim motorom > {_br(VARIJANTA_TOLERANCIJA * 100, 0)} bod gore, a barem jednim u "
           "prosjeku bolje (bez buke se način u proizvodu ne bi uključio).", "",
           "| način | SNR | " + " | ".join(f"WER {ime.get(k, k)}" for k in motori)
           + " | ispuštene (" + " / ".join(ime.get(k, k)[0] for k in motori) + ") | izmišljene | trajanje |",
           "|---|---|" + "---|" * len(motori) + "---|---|---|"]
    for r in redci:
        snr = "bez buke" if r["snr_db"] is None else f"{_db(r['snr_db'])} dB"
        red.append(f"| {r['oznaka']} | {snr} | "
                   + " | ".join(f"{_pc(r[k]['wer'])} ({_d(r[k]['razlika'])})" for k in motori)
                   + " | " + " / ".join(f"{_pc(r[k]['ispustene'])}" for k in motori)
                   + " | " + " / ".join(f"{'–' if r[k]['izmisljene'] is None else r[k]['izmisljene']} "
                                       f"({'–' if r[k]['izmisljene_zadano'] is None else r[k]['izmisljene_zadano']})"
                                       for k in motori)
                   + " | " + " / ".join(f"{_br(r[k]['trajanje'], 2)}×" for k in motori) + " |")
    red += ["", "| način | " + " | ".join(f"{ime.get(k, k)}: prosjek / najgore" for k in motori)
            + " | bez buke | zadano uz tutnjavu |", "|---|" + "---|" * len(motori) + "---|---|"]
    for oz, zz in z.items():
        bb = zz["bez_buke"]
        red.append(f"| {oz} | " + " | ".join(f"{_d(zz[k]['prosjek'])} / {_d(zz[k]['najgore'])}" for k in motori)
                   + " | " + (" / ".join(_d(bb[k]) for k in motori) if bb else "–")
                   + f" | {'✅' if zz['ok'] else '❌'} |")
    return "\n".join(red), redci, z


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("varijante-mjeri", help="M19.2b2b: mjerni načini na istoj razini, u RAD/varijante/")
    v.add_argument("govor")
    v.add_argument("rad")
    v.add_argument("--varijante", default=ZADANE_VARIJANTE)
    v.add_argument("--nacini", default="skupno,parakeet")
    vt = sub.add_parser("varijante", help="M19.2b2b: tablica načina prema zadanom iz mapa artefakata razina")
    vt.add_argument("mape", nargs="+")
    vt.add_argument("--json")
    pr = sub.add_parser("preuzmi", help="M21.1b6: samo skini DEMAND TCAR u MAPA (s ponavljanjem; greška = izlaz 1)")
    pr.add_argument("mapa", nargs="?", default="demand_izvor")
    pr.add_argument("--pokusaja", type=int, default=DEMAND_POKUSAJA)
    n = sub.add_parser("napravi")
    n.add_argument("govor")
    n.add_argument("izlaz")
    n.add_argument("--snr", required=True, help="dB (širokopojasno) ili „bez”")
    n.add_argument("--buka", choices=("demand", "sinteticka", "unutrasnjost"), default="demand")
    n.add_argument("--izvor", help="mapa za TCAR_16k.zip (predmemorija)")
    n.add_argument("--sjeme", type=int, default=11)
    n.add_argument("--mjera", choices=MJERE, default="pojas",
                   help="SNR u govornom pojasu 300–3400 Hz (zadano) ili širokopojasno")
    n.add_argument("--u-stankama", default="", help="M22.3b: glazba / motor / oboje u dugim stankama, glazbi može :dB (npr. oboje:-6); prazno = ništa")
    n.add_argument("--glazba-db", type=float, default=STANKE_GLAZBA_DB, help="glazba prema govoru (RMS, dB)")
    u = sub.add_parser("procjena")
    u.add_argument("govor")
    u.add_argument("--razine", default="bez,20,15,12.5,10,7.5,5,2.5,0,-5")
    u.add_argument("--buka", choices=("demand", "sinteticka", "unutrasnjost"), default="demand")
    u.add_argument("--izvor")
    u.add_argument("--json")
    t = sub.add_parser("tablica")
    t.add_argument("mape", nargs="+")
    t.add_argument("--json", help="spremi retke i zaključak")
    a = ap.parse_args(argv)
    if a.cmd == "varijante-mjeri":
        g = mjeri_varijante(a.govor, a.rad, a.varijante, a.nacini)
        print("Načini: " + ", ".join(f"{k} {'✓' if ok else '✗'}" for k, ok in g.items()))
        return 0
    if a.cmd == "varijante":
        tab, redci, z = tablica_varijanti(a.mape)
        print(tab or "Nema mjernih načina.")
        if a.json:
            Path(a.json).parent.mkdir(parents=True, exist_ok=True)
            Path(a.json).write_text(json.dumps({"redci": redci, "zakljucak": z}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
        if tab and os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write("\n" + tab + "\n")
        return 0
    if a.cmd == "preuzmi":
        try:
            print(f"DEMAND TCAR: {preuzmi_demand(a.mapa, a.pokusaja)}")
        except OSError as e:
            print(f"GREŠKA: {e}", flush=True)
            return 1
        return 0
    if a.cmd == "napravi":
        snr = None if a.snr.strip().lower() in ("bez", "none", "inf") else float(a.snr)
        vrsta, glazba_db = citaj_u_stankama(a.u_stankama, a.glazba_db)
        napravi(a.govor, a.izlaz, snr, a.buka, a.izvor, a.sjeme, a.mjera, vrsta, glazba_db)
        return 0
    if a.cmd == "procjena":
        razine = [None if r.strip().lower() == "bez" else float(r) for r in a.razine.split(",") if r.strip()]
        redci = umjeri(a.govor, razine, a.buka, a.izvor)
        tab, z = tablica_procjene(redci), {}
        if a.json:
            Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    else:
        tab, redci, z = tablica([_ucitaj(m) for m in a.mape])
    print(tab)
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)   # prekinuto pokretanje: nema mape rezultata
        Path(a.json).write_text(json.dumps({"redci": redci, "zakljucak": z}, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(tab + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
