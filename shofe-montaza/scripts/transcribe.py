"""Korak 2: lokalna transkripcija (faster-whisper) s vremenom svake riječi.

Prvo pokretanje skida model (~1,6 GB za large-v3-turbo; prekinuto se nastavlja, modeli.py), poslije radi bez interneta.

  python transcribe.py shofe_projekt
  python transcribe.py shofe_projekt --model medium      (brže, malo lošije)
  python transcribe.py shofe_projekt --nacin serijski    (bez skupne obrade, najmanje RAM-a)

Duga snimka (≥ 5 min, epizoda) na procesoru ide **skupno** (BatchedInferencePipeline): govorni dijelovi
(VAD) obrađuju se po nekoliko odjednom (M7.1a). Koliko odjednom ovisi o slobodnom RAM-u; ako memorije ipak
ponestane, transkripcija sama krene ispočetka serijski.
Za dugu snimku ispisuje se tijek (postotak, preostalo vrijeme) umjesto svake rečenice.

Popravak rupa (M7.1d): whisper zna u prozoru od 30 s stati ranije i preskočiti 3–5 rečenica zaredom
(mjerenje M7.1c/d: 4–12 % rečenica, u oba načina). Nakon transkripcije Shofe usporedi govor koji je našao VAD
s riječima i svaki dio govora bez teksta (≥ 1,2 s) transkribira ponovno, zasebno. `--bez-popravka` = staro.
Dijagnoza (preskočeni „tihi" prozori, ponovna dekodiranja; za svaku rupu redak `[rupa]`: koliko je u njoj
govora, što je whisper čuo i što je prihvaćeno, i `[kratka rupa]` za one od 0,4 s do praga): okolina
SHOFE_DIJAGNOZA=1. Prag od 1,2 s nije slučajan (M10.6): na rupama od 0,5–0,85 s whisper u stanci izmisli
„Hvala što pratite." (5× na 16 min pravog govora); SHOFE_RUPA_BAREM postoji samo za to mjerenje.
Kratke rupe (M10.7 pokus → M10.7b zadano uz popravak rupa, samo motor whisper): rupa od 0,5 s do praga prepiše
se i prihvati samo uz dva ključa — ≥ 0,55 s govora po VAD-u bez ruba i sigurnost whispera ≥ −0,45 — i ako tekst
nije poznata izmišljotina („Hvala što pratite."); odluke idu u `obrada.kratke_rupe`. SHOFE_KRATKE_RUPE=0 ih
isključi (mjerenje), `--bez-popravka` isključi i njih; =1 ih uključi i u Parakeetovoj mreži (nije izmjereno).
Skriveni govor (M10.1b): whisper rečenicu s lažnim početkom zapiše jednom, a ponovljeni dio „sakrije" u jednu
predugu riječ (> 1,5 s). Nakon popravka rupa takva se riječ (zvuk od kraja prethodne do početka sljedeće riječi)
transkribira ponovno, zasebno; ≥ 2 nove riječi je zamijene. `--bez-skrivenog` = staro.
Ponovljeno bez trajanja (M10.4, svi motori): niz od ≥ 3 riječi po ≤ 30 ms koji ponavlja susjedni tekst je
whisperova petlja (ponovni početak zapisan dvaput) — izbaci se prije spremanja (`obrada.bez_trajanja`).
Izmišljotine u prijepisu (M10.8, motor whisper, uz popravak): poznata fraza s YouTube titlova („Hvala što pratite
kanal.") usred prijepisa — taj dio zvuka whisper prepiše ponovno; sigurne nove riječi je zamijene, a ako ih nema,
fraza se izbaci, osim kad je pod njom govor i riječi su sigurne (Marko je to stvarno rekao). `obrada.izmisljotine`;
SHOFE_IZMISLJOTINE=0 isključi (mjerenje).

Nastavak (M7.2): snimka dulja od 7,5 min transkribira se u dijelovima od ~5 min, rezanima usred tišine (VAD).
Svaki gotov dio (s popravkom rupa) odmah se spremi u `_tmp/transkript/`; kad se transkripcija prekine (laptop
zaspi, Claude prekine naredbu, Ctrl+C), ista naredba nastavlja od prvog nedovršenog dijela. Spremljeno vrijedi
samo za istu snimku, model, jezik i rječnik; `--ispocetka` sve briše. Na kraju se mapa obriše.
Isto vrijedi za `--motor parakeet` (M7.5b4c1): dijelovi se spremaju pod otiskom motora, kvantizacije i
pripreme dijelova (`--pk-*`), pa se dijelovi whispera i Parakeeta nikad ne miješaju.

Biblioteka (M7.4c): na procesoru CTranslate2 množi matrice kroz MKL (Intel) ili oneDNN (AMD i ostali).
`--biblioteka mkl|onednn` je nadjača; zadano `auto` = ono što je `doctor.py --brzina` izmjerio kao brže na
ovom procesoru, inače izbor CTranslate2. Procesor i biblioteka su u `transcript.json` → `obrada`.

Motor (M7.5a, pokus): `--motor parakeet` = NVIDIA Parakeet TDT 0.6B v3 (parakeet.py) umjesto whispera — na
procesoru nekoliko puta brži, ali ne prima jezik ni upit. Imena iz rječnika (M7.5b4c2) poprave se nakon
transkripcije po sličnosti, s hrvatskim nastavkom (rjecnik.popravi_imena; `--bez-rjecnika`). Od M7.5b4 u punoj preciznosti (fp32, onnx-asr,
~2,6 GB modela; na FLEURS hr ~1 bod WER-a od whispera); `--pk-kvant int8` = stari sherpa-onnx int8 (brži,
manje RAM-a, ~6 bodova netočniji).
Zadano (M7.5b4c3c2): `--motor auto` — hrvatska snimka ≥ 5 min na procesoru ide Parakeetom (lanac 60 min pravog
govora na Linuxu i Windowsu: ≥ 2× brže, ≤ 2 boda WER-a, ≤ 4 GB RAM-a, sve provjere lanca iste; ODLUKE.md), sve
ostalo (reel, drugi jezik, NVIDIA, zadan `--model`) whisperom. Bez onnx-asr ili kad se model Parakeeta ne može
pripremiti → whisper. SHOFE_MOTOR=whisper|parakeet nadjača `auto`.
Sigurnosna mreža (M7.5b4c3b): Parakeet na govoru koji ne prepozna šuti (dio od 30 s bez ijedne riječi); dio s
govorom po VAD-u (≥ 3 s), a bez riječi, s < 1 riječi u sekundi govora ili s ≥ 3 s govora bez riječi, ponovno prepozna
whisper (nakon što se Parakeet pusti iz memorije). Od M7.5b4c3b2 i dio (≥ 1 s govora) koji je Parakeet napisao
na drugom jeziku (slovo ili riječ kojih hrvatski nema: „się", „jsem", „the"). `--bez-mreze` za usporedbu,
`--mreza-bez-jezika` = mreža samo za ispuštene riječi (mjerenje). Od M7.5b4c3b3, kad je whisper za mrežu učitan,
popravak rupa (kao kod samog whispera) ide preko cijele snimke: whisper u mreži zna stati usred dijela od 30 s
(`--bez-popravka` isključuje).

Hibrid (M7.5b, pokus): `--motor hibrid` = Parakeet na cijeloj snimci, a svaki dio (≤ 20 s) koji ne izgleda
hrvatski (slova/riječi drugih jezika, niska vjerojatnost, premalo riječi; parakeet.ocijeni_dio) ponovno
prepozna whisper s jezikom hr i rječnikom. Brzina Parakeeta tamo gdje je dobar, točnost whispera gdje nije.

Priprema zvuka (M7.5d2): u autu u vožnji (Sunčani4M) motor i cesta tutnje ispod ~250 Hz i do 30 dB jače od
govora; snimač se stiša da ne reže pa je govor tih (~−45 dBFS) i VAD ga ne nađe — ni whisper ni Parakeet ne
napišu ništa (#121). Prije VAD-a i modela: kad su niski tonovi ≥ 15 dB jači od govornog pojasa 300–3400 Hz,
filtar niskih (200 Hz, 24 dB/okt.); kad je snimka tiha (glasni dio < −35 dBFS), pojačanje na ~−23 dBFS. Čista
snimka ostaje točno ista. Samo za prepoznavanje — zvuk videa se ne mijenja. `--bez-pripreme` = staro.

Buka (M7.5d3): priprema procijeni omjer govora i buke u govornom pojasu iz same snimke (`snr_procjena`: tihi
okviri = buka, glasni = govor, ~1 s za 60 min; `obrada.priprema_zvuka.snr_db`) i ispod 6 dB upozori da će tekst
imati puno grešaka. Motor se zbog buke ne mijenja: u `buka.yml` (FLEURS + DEMAND TCAR, više prolaza) whisper je
u jakoj buci tek na 7,5 dB bio bolji (+2–3 boda), na 5 dB koleba ±4 boda po stroju i češće je lošiji, na 0 dB
lošiji — a uvijek 2–4× sporiji (ODLUKE.md).
"""
import argparse
import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import modeli
import procesor
from common import (die, ffmpeg, fmt_time, makni_lazne_tocke, od_pocetka, probe, save_json, slobodni_ram_gb,
                    spoji_nastavke)

SAMPLE_RATE = 16000
NACINI = ("auto", "serijski", "skupno")
SKUPNO_OD = 300.0      # auto: skupna obrada za snimke od 5 min naviše (reel ostaje kao prije)
DUGA_OD = 300.0        # od te duljine ispisuje se tijek umjesto teksta svake rečenice
TIJEK_SVAKIH = 120.0   # ispis tijeka: svakih 10 % ili 2 min (sat od 60 min = ~10–30 redaka)
MOTORI = ("auto", "whisper", "parakeet", "hibrid")
ZADANI_MODEL = "large-v3-turbo"
PARAKEET_OD = 300.0    # M7.5b4c3c2: `--motor auto` (zadano) → Parakeet za snimku od 5 min naviše na procesoru
JEZICI_AUTO_PARAKEET = ("hr",)  # sigurnosna mreža (strani_jezik, rječnik) je napravljena za hrvatski
SKUPINA_CPU_NAJVISE = 4  # M7.1c/d: na procesoru skupina nije brža od serijskog, samo troši RAM (+0,2 GB/dio)


def load_audio(path, sr=SAMPLE_RATE, filtar=None):
    """Decode audio with our own ffmpeg to mono float32 at `sr` Hz.

    faster-whisper's own decoder uses PyAV, whose API changes between releases
    (av 17+ dropped `metadata_errors`, breaking faster-whisper 1.2.x). ffmpeg is
    already a hard requirement, so we decode here and pass a numpy array.
    `filtar`: optional ffmpeg audio filter chain (-af), applied after resampling.
    """
    import numpy as np

    cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-map", "0:a:0", "-ac", "1", "-ar", str(sr)]
    if filtar:
        cmd += ["-af", filtar]
    cmd += ["-f", "s16le", "-acodec", "pcm_s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        die(f"ffmpeg ne može pročitati zvuk iz {path}: {r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


# --- M7.5d2: priprema zvuka za prepoznavanje (buka auta) ---------------------------------------------------
TUTNJAVA_DO_HZ = 250.0          # motor, cesta, kotači: ispod ovoga
GOVORNI_POJAS_HZ = (300.0, 3400.0)
TUTNJAVA_PRAG_DB = 15.0         # niski tonovi toliko jači od govornog pojasa → filtar (čist govor: −11 do +5 dB,
                                # auto u vožnji DEMAND TCAR: +26 do +31 dB)
FILTAR_HZ = 200                 # filtar niskih: 2 × 2-polni (24 dB/okt.); govor ostaje (whisper zna i telefon)
TIHO_DBFS = -35.0               # glasni dio snimke (95. percentil 30-ms okvira) ispod ovoga → pojačaj
CILJ_DBFS = -23.0               # … na ovu razinu (FLEURS u mjerenjima je −26 dBFS RMS govora)
OKVIR_ANALIZE = 1024            # uzorci po okviru spektra (64 ms)
OKVIRA_NAJVISE = 3000           # okvira za procjenu spektra (ravnomjerno kroz snimku; 60 min ≈ 0,2 s rada)


def _okviri(audio, n, najvise):
    import numpy as np
    if len(audio) < n:
        return np.zeros((0, n), np.float32)
    idx = np.linspace(0, len(audio) - n, min(najvise, len(audio) // n)).astype(np.int64)
    return np.stack([audio[i:i + n] for i in idx])


def tutnjava_db(audio, sr=SAMPLE_RATE):
    """Snaga niskih tonova (20–250 Hz) prema govornom pojasu (300–3400 Hz) u dB, kroz cijelu snimku. None za
    tišinu/prekratko. Čist govor je oko 0 dB ili manje, auto u vožnji +20 do +30 dB."""
    import numpy as np
    fr = _okviri(audio, OKVIR_ANALIZE, OKVIRA_NAJVISE)
    if not len(fr):
        return None
    P = (np.abs(np.fft.rfft(fr * np.hanning(OKVIR_ANALIZE).astype(np.float32), axis=1)) ** 2).sum(axis=0)
    f = np.fft.rfftfreq(OKVIR_ANALIZE, 1 / sr)
    nisko = float(P[(f >= 20) & (f < TUTNJAVA_DO_HZ)].sum())
    pojas = float(P[(f >= GOVORNI_POJAS_HZ[0]) & (f <= GOVORNI_POJAS_HZ[1])].sum())
    if pojas <= 1e-12 or nisko <= 1e-12:
        return None
    return round(10 * math.log10(nisko / pojas), 1)


def razina_dbfs(audio, sr=SAMPLE_RATE):
    """Razina glasnog dijela snimke: 95. percentil RMS-a okvira od 30 ms (dBFS). None za tišinu."""
    import numpy as np
    n = int(sr * 0.03)
    if len(audio) < n:
        return None
    fr = audio[:len(audio) // n * n].reshape(-1, n).astype(np.float64)
    p = float(np.percentile(np.sqrt((fr ** 2).mean(axis=1)), 95))
    return round(20 * math.log10(p), 1) if p > 1e-6 else None


# --- M7.5d3: procjena buke iz snimke → `--motor auto` ----------------------------------------------------------
SNR_OKVIR = 512                 # 32 ms: stanke među riječima su dulje, pa tihi okviri nose samo buku
SNR_OKVIRA_NAJVISE = 20000      # ravnomjerno kroz snimku (60 min: okvir svakih 0,18 s, ~1 s rada, < 100 MB)
SNR_BUKA_PCT = 10               # razina buke: 10. percentil snage okvira u govornom pojasu (stanke, buka auta je stalna)
SNR_GOVOR_PCT = 95              # govor (+ buka): 95. percentil
SNR_KOREKCIJA_DB = 7.9          # 95. percentil je ~7,9 dB iznad prosjeka govora na pravom govoru: FLEURS hr + DEMAND
                                # TCAR (buka.yml, #123) 5–12,5 dB → ±0,3 dB; sintetski glasovi (razgovor.m4a) čitaju
                                # se 1–2,5 dB niže
SNR_RASPON_NAJMANJE_DB = 3.0    # glasni i tihi okviri jednaki (ton, šum bez govora): procjena nema smisla → None
SNR_NAJVISE_DB = 60.0           # digitalna tišina u stankama → „čisto"
VRLO_BUCNO_SNR_DB = 6.0         # ispod ovoga upozorenje: tekst će imati puno grešaka s bilo kojim motorom (buka.yml:
                                # 5 dB ~40 % WER-a, 7,5 dB ~30 %, 10 dB ~24 %, bez buke ~15 %). Motor se zbog buke ne
                                # mijenja: whisper u jakoj buci nije dosljedno bolji (ODLUKE M7.5d3)


def snr_procjena(audio, sr=SAMPLE_RATE):
    """Procjena omjera govora i buke u govornom pojasu 300–3400 Hz (dB) iz same snimke, bez VAD-a: buka = tihi
    okviri (stanke), govor = glasni okviri minus buka. Ista mjera kao `make_buka_auta` (govor dok se govori prema
    buci u pojasu). None: prekratko, tišina ili nema ničega što se ističe iz pozadine (ton, šum bez govora)."""
    import numpy as np
    n = SNR_OKVIR
    fr = _okviri(audio, n, SNR_OKVIRA_NAJVISE)
    if len(fr) < 50:
        return None
    f = np.fft.rfftfreq(n, 1 / sr)
    pojas = (f >= GOVORNI_POJAS_HZ[0]) & (f <= GOVORNI_POJAS_HZ[1])
    prozor = np.hanning(n).astype(np.float32)
    p = np.concatenate([(np.abs(np.fft.rfft(fr[i:i + 2000] * prozor, axis=1)[:, pojas]) ** 2).sum(axis=1)
                        for i in range(0, len(fr), 2000)])
    S = float(np.percentile(p, SNR_GOVOR_PCT))
    if S <= 1e-12:
        return None
    N = max(float(np.percentile(p, SNR_BUKA_PCT)), S * 10 ** (-(SNR_NAJVISE_DB + SNR_KOREKCIJA_DB) / 10))
    if 10 * math.log10(S / N) < SNR_RASPON_NAJMANJE_DB:
        return None
    return round(min(10 * math.log10((S - N) / N) - SNR_KOREKCIJA_DB, SNR_NAJVISE_DB), 1)


def filtar_niskih(hz=FILTAR_HZ):
    """ffmpeg lanac: dva 2-polna Butterwortha = 24 dB po oktavi ispod `hz` (kašnjenje u govoru < 1 ms)."""
    return f"highpass=f={hz}:p=2,highpass=f={hz}:p=2"


def pripremi_zvuk(src, audio, ispis=print, ucitaj=None):
    """Zvuk za VAD i modele (M7.5d2): filtar niskih kad tutnjava (motor, cesta) nadjača govor, pojačanje kad je
    snimka tiha. Čista snimka normalne glasnoće vraća se nepromijenjena (isti objekt). → (zvuk, podaci).
    M7.5d3: zapisuje i procjenu SNR-a u govornom pojasu i upozori na vrlo bučnu snimku."""
    import numpy as np
    t = time.perf_counter()
    ucitaj = ucitaj or load_audio
    tut = tutnjava_db(audio)
    snr = snr_procjena(audio)
    podaci = {"tutnjava_db": tut, "snr_db": snr, "filtar_hz": None, "razina_dbfs": None, "pojacano_db": 0.0}
    poruke = []
    if tut is not None and tut >= TUTNJAVA_PRAG_DB:
        audio = ucitaj(src, SAMPLE_RATE, filtar_niskih())
        podaci["filtar_hz"] = FILTAR_HZ
        poruke.append(f"jaka tutnjava niskih tonova (motor, cesta: +{tut:.0f} dB iznad govora) → filtar niskih "
                      f"{FILTAR_HZ} Hz")
    raz = razina_dbfs(audio)
    podaci["razina_dbfs"] = raz
    if raz is not None and raz < TIHO_DBFS:
        vrh = float(np.percentile(np.abs(audio), 99.99)) if len(audio) else 0.0
        poj = CILJ_DBFS - raz
        if vrh > 0:
            poj = min(poj, 20 * math.log10(0.99 / vrh))   # vrhovi govora ne smiju preko 0 dBFS
        if poj >= 1.0:
            audio = np.clip(audio * np.float32(10 ** (poj / 20)), -1.0, 1.0).astype(np.float32)
            podaci["pojacano_db"] = round(poj, 1)
            poruke.append(f"tiho ({raz:.0f} dBFS) → pojačano +{poj:.0f} dB")
    podaci["sekundi"] = round(time.perf_counter() - t, 2)
    if poruke:
        ispis("Zvuk za prepoznavanje: " + "; ".join(poruke) + " (zvuk videa ostaje isti).", flush=True)
    if snr is not None and snr < VRLO_BUCNO_SNR_DB:
        ispis(f"UPOZORENJE: snimka je vrlo bučna (govor tek ~{snr:.0f} dB iznad buke) — tekst će imati puno grešaka "
              "s bilo kojim motorom. Idući put: mikrofon bliže ustima (bubica na reveru) ili zatvoreni prozori.",
              flush=True)
    return audio, podaci


def promjena_pripreme(podaci):
    """Za otisak nastavka: samo ako je priprema promijenila zvuk (inače stari spremljeni dijelovi vrijede)."""
    if not podaci or (not podaci.get("filtar_hz") and not podaci.get("pojacano_db")):
        return {}
    out = {"priprema": [podaci.get("filtar_hz"), podaci.get("pojacano_db")]}
    if podaci.get("u_buci"):         # M19.2b2b: drugi VAD → drugi dijelovi
        out["u_buci"] = podaci["u_buci"]
    return out


def ucitaj_za_prepoznavanje(a, src):
    """load_audio + priprema (osim s `--bez-pripreme`). → (zvuk, podaci pripreme ili None).
    M19.2b1: mjerni prekidači pripreme (`mjerni_prekidaci`) dodaju se na kraj i bilježe u podacima.
    M19.2b2b: uz jaku tutnjavu VAD sluša očišćen zvuk (`nacin_u_buci`)."""
    t0 = time.perf_counter()
    audio = load_audio(src)
    ucitavanje_s = round(time.perf_counter() - t0, 2)
    if getattr(a, "bez_pripreme", False):
        audio, podaci = audio, None
    else:
        audio, podaci = pripremi_zvuk(src, audio)
    if not ukljuci_mjerni_vad():      # M19.2b2: samo uz mjerne prekidače VAD-a
        nacin = ukljuci_u_buci(podaci, motor=getattr(a, "motor", None), trajanje=len(audio) / SAMPLE_RATE)
        if nacin and nacin.get("ulaz") == "ciscenje":   # M19.2b2b2: Parakeet uz tutnjavu prepoznaje očišćen zvuk
            import govornici
            import numpy as np
            t1 = time.perf_counter()
            cist = ocisti_u_buci(audio, nacin)
            udio = nacin.get("mijes") or 0.0
            if udio > 0:               # M21.1b: dio izvornog zvuka natrag (observation adding)
                audio = govornici.pomijesaj_s_izvornim(audio, cist, udio)
                if nacin.get("vad_zvuk") == "ciscenje":
                    _MJ_VAD["ocisceno"] = (audio, cist)   # VAD i dalje sluša potpuno očišćen zvuk
            else:
                audio = cist
            podaci["ciscenje_s"] = round(time.perf_counter() - t1, 2)   # M20.1a: faze transkripcije u lancu
    if podaci is not None:
        podaci["ucitavanje_s"] = ucitavanje_s      # M20.1a: dekodiranje zvuka (ffmpeg) prije pripreme
    return mjerna_priprema(src, audio, podaci)


# --- M19.2b2b: prepoznavanje uz jaku tutnjavu (auto u vožnji) ----------------------------------------------------
# Kad priprema nađe jaku tutnjavu (filtar niskih uključen), VAD (Silero) sluša zvuk s oduzetom stalnom bukom
# (govornici.ocisti_spektar, isto čišćenje kao za govornike u buci), a whisper / Parakeet i dalje
# prepoznaju neočišćen (samo filtriran) zvuk — čišćenje ulaza modernom ASR-u šteti, VAD-u u buci pomaže.
# AMI u buci auta 10 dB (M19.2b2a): napisanih riječi +6 / +3, u tišini +2; FLEURS hr u buci: buka.yml `varijante`
# (ODLUKE 2026-12-15). Bez tutnjave ništa. SHOFE_PREPOZNAVANJE_BUKA=0 = do 0.99.54; uz bilo koji mjerni prekidač
# (M19.2b1/b2) isključeno — mjerenje je točno ono što prekidači kažu.
BUKA_VAD_ZVUK = "ciscenje"
BUKA_VAD_PRAG = None             # Silero zadano 0,5; 0,3 na FLEURS-u u buci whisper ±0,7 boda gore (ODLUKE)
# M19.2b2b2: Parakeet uz tutnjavu prepoznaje (i VAD sluša) zvuk s oduzetom stalnom bukom — FLEURS hr u buci
# −1,2 / −1,7 / −3,9 boda WER-a prema 0.99.54 (VAD na očišćenom samo −0,9 / −0,4 / −2,2), whisperu isti ulaz šteti
# (+0,3 / +0,4); AMI u buci auta isto napisanih riječi, krivih ne više. ODLUKE 2026-12-15 (M19.2b2b2).
# None = Parakeet kao whisper (samo VAD na očišćenom).
BUKA_PARAKEET_ULAZ = "ciscenje"
_U_BUCI = {"vad_prag": None, "nacin": None}
# M21.1b: miješanje izvornog i očišćenog zvuka (observation adding, Iwamoto i sur. 2022): motor dobije
# udio·izvorni + (1 − udio)·očišćeni — isto kao pojačanje po binu udio + (1 − udio)·G (STFT je linearan), pa
# artefakti spektralnog oduzimanja (glazbeni šum, izbrisani tihi suglasnici) ostanu prigušeni ispod izvornog govora.
# Zadano 0 (Parakeet prepoznaje potpuno očišćen zvuk, kao do sada). Mjerni prekidači (ne isključuju put u buci — mjeri se baš on):
# SHOFE_CISCENJE_MIJES=0.5 (udio izvornog u zvuku koji motor prepoznaje, 0–1) i SHOFE_BUKA_WHISPER_ULAZ=ciscenje
# (whisper / hibrid u buci prepoznaju očišćen ili pomiješan zvuk, VAD i dalje sluša potpuno očišćen).
BUKA_MIJES = 0.0


# M21.1b2: SHOFE_CISCENJE_MODEL=gtcrn | dpdfnet_baseline | dpdfnet2 | dpdfnet4 — put „govor u buci” čisti
# neuronskim modelom (ciscenje.py, sherpa-onnx OfflineSpeechDenoiser) umjesto spektralnog oduzimanja;
# SHOFE_CISCENJE_PRIGUSENJE=dB granica prigušenja DPDFNet-a; SHOFE_CISCENJE_MODEL=spektar = spektralno oduzimanje.
# M21.1b3 (0.99.63): bez prekidača snimka do BUKA_MODEL_DO_S čisti se DPDFNet2-om i OBA motora prepoznaju
# 50 % izvornog + 50 % očišćenog (VAD whispera sluša potpuno očišćen). FLEURS hr + DEMAND (buka.yml run
# 50051536970, isti stroj), WER whisper / Parakeet prema 0.99.62 na 10 / 7,5 / 5 dB: −0,4 / −0,5, −2,5 / −2,1,
# −5,7 / −1,7 (prag M21.1b: prosjek ≤ −1 bod, nijedna razina gora od +1). Čisti DPDFNet2 bez izvornog i GTCRN
# gori (+1,6 do +16,8). Dulje snimke ostaju na spektralnom oduzimanju: DPDFNet2 na procesoru ~0,1–0,15 × stvarnog
# vremena, a karta 60 min mora ostati ≤ 20 min (SPEC modul 2). Model (10 MB, Apache-2.0) se skine prvi put; ako
# se ne može, put u buci ostaje kao u 0.99.62 (spektralno oduzimanje, whisper neočišćen).
BUKA_MODEL = "dpdfnet2"
BUKA_MODEL_MIJES = 0.5
BUKA_MODEL_DO_S = 15 * 60
_MODEL_DOSTUPAN = {}
# M21.1b5 (0.99.65): i dulja snimka (epizoda iz auta) uz Parakeet (zadani motor duge snimke) / hibrid dobije
# DPDFNet2 + 50 % izvornog, ako ga ovo računalo očisti u BUKA_MODEL_UDIO trajanja snimke. Brzina se izmjeri
# probom (ciscenje.brzina, ~1–2 s, istim modelima koji poslije čiste) — od 0.99.64 blokovi se čiste usporedno
# (lokalno 2 jezgre 4,5 s po minuti zvuka = 0,075). Whisper na dugoj snimci ostaje na spektralnom oduzimanju (na
# pomiješanom zvuku ~30–40 % sporiji). SHOFE_CISCENJE_DUGO=da (bez probe) / ne (kao 0.99.64).
# Granica 6 % (0.99.66, M21.1b5b2; 0.99.65 8 %): lanac 60 min s bučnim diktafonom (run 50170020742, oba runnera
# AMD EPYC 9V74) — proba 3,2 s / min (5,3 %) → karta 16,2 min, do prvog prijedloga 19,9 min ✅; proba 3,9 s / min
# (6,5 %) → karta 17,8, ali kaskada poluglasa na donjoj granici (3 s / min) → do prvog prijedloga 21,0 min ✗ (isti
# procesor bez čišćenja 19,9, M20.1b5b). Proba je točna (±0,1 s / min), a sporije čišćenje znači i sporije sve
# ostalo, pa granica ide između: ≤ 3,6 s po minuti zvuka.
BUKA_MODEL_UDIO = 0.06
BUKA_MODEL_DUGO_MOTORI = ("parakeet", "hibrid")
_BRZINA = {}


def ciscenje_duge(ime, trajanje, motor=None, ispis=print, podaci=None):
    """Smije li snimka dulja od BUKA_MODEL_DO_S (uz `motor`) čistiti modelom `ime`: motor iz
    BUKA_MODEL_DUGO_MOTORI i procjena (proba brzine × trajanje) ≤ BUKA_MODEL_UDIO × trajanje.
    Proba jednom po procesu; procjena se zapiše u `podaci["ciscenje_procjena"]`."""
    v = (os.environ.get("SHOFE_CISCENJE_DUGO") or "").strip().lower()
    if v in ("ne", "0", "staro"):
        return False
    if motor not in BUKA_MODEL_DUGO_MOTORI:
        return False
    if not model_dostupan(ime, ispis=ispis):
        return False
    if v in ("da", "1"):
        return True
    import ciscenje
    if ime not in _BRZINA:
        t0 = time.perf_counter()
        try:
            _BRZINA[ime] = (ciscenje.brzina(ime), round(time.perf_counter() - t0, 2))
        except Exception as e:  # noqa: BLE001
            ispis(f"Proba brzine uklanjanja buke nije uspjela ({e}); u buci koristim oduzimanje stalne buke.",
                  flush=True)
            _BRZINA[ime] = (None, None)
    b, proba_s = _BRZINA[ime]
    if b is None:
        return False
    procjena, granica = b * trajanje, BUKA_MODEL_UDIO * trajanje
    ok = procjena <= granica
    if podaci is not None:
        podaci["ciscenje_procjena"] = {"model": ime, "s_po_min": round(b * 60, 2), "procjena_s": round(procjena, 1),
                                       "granica_s": round(granica, 1), "niti": ciscenje.niti_ciscenja(), "proba_s": proba_s,
                                       "ok": ok}
    zarez = lambda x: f"{x / 60:.1f}".replace(".", ",")  # noqa: E731
    ispis(f"Uklanjanje buke ({ime}) za {trajanje / 60:.0f} min snimke: procjena {zarez(procjena)} min na ovom "
          f"računalu (granica {zarez(granica)} min) → "
          + ("čistim modelom." if ok else "presporo, koristim oduzimanje stalne buke."), flush=True)
    return ok


def model_dostupan(ime, ispis=print):
    """Zadani model na disku (skine ga prvi put) i sherpa-onnx ga može učitati; inače (bez mreže, stariji
    sherpa-onnx bez DPDFNet-a) → False i jedna poruka po procesu."""
    if ime not in _MODEL_DOSTUPAN:
        import ciscenje
        try:
            ciscenje.ensure_model(ime, ispis=ispis)
            ciscenje.provjeri(ime)
            _MODEL_DOSTUPAN[ime] = True
        except (Exception, SystemExit) as e:  # noqa: BLE001  (govornici._download / die bez mreže)
            ispis(f"Model za uklanjanje buke ({ime}) nije dostupan ({e}); u buci koristim oduzimanje stalne "
                  "buke.", flush=True)
            _MODEL_DOSTUPAN[ime] = False
    return _MODEL_DOSTUPAN[ime]


def model_ciscenja(trajanje=None, motor=None, podaci=None, ispis=print):
    """→ (ime modela ili None, prigušenje dB ili None, zadano). `zadano` = model nije izabran prekidačem.
    Bez prekidača: BUKA_MODEL za snimku poznatog trajanja do BUKA_MODEL_DO_S (ako je model dostupan); dulju
    (M21.1b5) uz Parakeet / hibrid ako ga ovo računalo očisti dovoljno brzo (`ciscenje_duge`)."""
    import ciscenje
    zadano = not (os.environ.get("SHOFE_CISCENJE_MODEL") or "").strip()
    ime = ciscenje.model_iz_okoline()
    if zadano and BUKA_MODEL and trajanje is not None and (
            (trajanje <= BUKA_MODEL_DO_S and model_dostupan(BUKA_MODEL, ispis=ispis))
            or (trajanje > BUKA_MODEL_DO_S
                and ciscenje_duge(BUKA_MODEL, trajanje, motor=motor, ispis=ispis, podaci=podaci))):
        ime = BUKA_MODEL
    dpdf = ime and ciscenje.MODELI[ime][3] == "dpdfnet"      # granicu prigušenja ima samo DPDFNet
    return ime, (ciscenje.prigusenje_iz_okoline() if dpdf else None), zadano


def ocisti_u_buci(audio, nacin=None):
    """Zvuk za put „govor u buci”: model iz načina (`nacin_u_buci`) ili, bez načina, iz prekidača; inače
    govornici.ocisti_spektar. float32."""
    import numpy as np
    if nacin is not None:
        ime, prig = nacin.get("model"), nacin.get("prigusenje_db")
    else:
        ime, prig, _ = model_ciscenja()
    if ime:
        import ciscenje
        return ciscenje.ocisti(audio, ime, prig).astype(np.float32)
    import govornici
    return govornici.ocisti_spektar(audio).astype(np.float32)


def udio_mijesanja(zadano=None):
    """SHOFE_CISCENJE_MIJES (0–1, zarez ili točka) → udio izvornog zvuka; inače `zadano` (None → BUKA_MIJES)."""
    zadano = BUKA_MIJES if zadano is None else zadano
    v = (os.environ.get("SHOFE_CISCENJE_MIJES") or "").strip().replace(",", ".")
    if not v:
        return zadano
    try:
        u = float(v)
    except ValueError:
        return zadano
    return min(1.0, max(0.0, u))


def whisper_ulaz_u_buci(zadano=None):
    """SHOFE_BUKA_WHISPER_ULAZ=ciscenje → "ciscenje" (whisper prepoznaje očišćen / pomiješan zvuk);
    =izvorni → None (neočišćen); bez prekidača `zadano`."""
    v = (os.environ.get("SHOFE_BUKA_WHISPER_ULAZ") or "").strip().lower()
    if not v:
        return zadano
    return "ciscenje" if v in ("ciscenje", "čišćenje", "spektar", "1") else None


def nacin_u_buci(podaci, motor=None, trajanje=None, ispis=print):
    """Podaci pripreme → {"vad_zvuk", "vad_prag", "ulaz"} kad je tutnjava uključila filtar niskih; inače None.
    Whisper (i hibrid): VAD na očišćenom, prepoznavanje neočišćenog zvuka (ulaz None). Parakeet: i prepoznavanje
    očišćenog zvuka (ulaz "ciscenje"; VAD tada sluša isti, već očišćen zvuk, vad_zvuk None)."""
    if (os.environ.get("SHOFE_PREPOZNAVANJE_BUKA") or "").strip() == "0":
        return None
    if not podaci or not podaci.get("filtar_hz"):
        return None
    if mjerni_prekidaci():          # mjerenje: točno ono što je zadano prekidačima, bez ovoga
        return None
    ime, prig, zadano = model_ciscenja(trajanje, motor=motor, podaci=podaci, ispis=ispis)
    neuronski = bool(ime and zadano)   # M21.1b3: zadani model → 50 % izvornog i whisper sluša pomiješan zvuk
    udio = udio_mijesanja(BUKA_MODEL_MIJES if neuronski else None)
    if motor == "parakeet" and BUKA_PARAKEET_ULAZ:
        n = {"vad_zvuk": None, "vad_prag": BUKA_VAD_PRAG, "ulaz": BUKA_PARAKEET_ULAZ}
    else:
        n = {"vad_zvuk": BUKA_VAD_ZVUK, "vad_prag": BUKA_VAD_PRAG,
             "ulaz": whisper_ulaz_u_buci("ciscenje" if neuronski else None)}
    if n["ulaz"] and udio > 0:     # M21.1b: samo kad postoji (otisak nastavka zadanog puta ostaje isti)
        n["mijes"] = round(udio, 3)
    if ime:                        # M21.1b2: isto — samo kad je model izabran
        n["model"] = ime
        if prig:
            n["prigusenje_db"] = prig
    return n


def ukljuci_u_buci(podaci, ispis=print, motor=None, trajanje=None):
    """Uz jaku tutnjavu zamijeni VAD (Silero na očišćenom zvuku) i zapiše način u podatke pripreme; inače vrati
    izvorni VAD (proces koji obradi više snimaka). Parakeet: VAD ostaje izvorni, a zvuk očisti pozivatelj
    (`ucitaj_za_prepoznavanje`, ulaz "ciscenje"). → način ili None."""
    nacin = nacin_u_buci(podaci, motor=motor, trajanje=trajanje, ispis=ispis)
    _U_BUCI["nacin"] = nacin
    if not nacin:
        _U_BUCI["vad_prag"] = None
        vrati_vad()
        return None
    _U_BUCI["vad_prag"] = nacin["vad_prag"]
    prag = f", prag govora {nacin['vad_prag']:g}".replace(".", ",") if nacin["vad_prag"] else ""
    mijes = (f" (pomiješan s {nacin['mijes'] * 100:.0f} % izvornog)" if nacin.get("mijes") else "")
    if nacin.get("model"):         # M21.1b2: neuronski model umjesto spektralnog oduzimanja
        mijes += f" [model {nacin['model']}" + (f", najviše {nacin['prigusenje_db']:g} dB" if
                                                nacin.get("prigusenje_db") else "") + "]"
    if nacin.get("ulaz") == "ciscenje" and not nacin.get("vad_zvuk"):
        vrati_vad()                 # zvuk je već očišćen — VAD ga ne čisti još jednom
        podaci["u_buci"] = nacin
        ispis(f"Govor u buci: Parakeet prepoznaje zvuk s oduzetom stalnom bukom{mijes}{prag}.", flush=True)
        return nacin
    if not _zamijeni_vad(nacin["vad_zvuk"]):
        _U_BUCI["vad_prag"] = None
        _U_BUCI["nacin"] = None
        return None
    podaci["u_buci"] = nacin
    tekst = (f"iz zvuka s oduzetom stalnom bukom{mijes}" if nacin.get("ulaz") == "ciscenje"
             else "iz neočišćenog zvuka")
    ispis(f"Govor u buci: govor se traži u zvuku s oduzetom stalnom bukom{prag}; tekst se prepoznaje {tekst}.",
          flush=True)
    return nacin


# --- M19.2b1: mjerni prekidači za prepoznavanje u buci (samo mjerenje; bez njih proizvod je isti) --------------
# Na pravom razgovoru u buci auta (AMI EN2002a + DEMAND TCAR 10 dB) prepoznavanje napiše 24 % riječi reference
# (u tišini 63 %), a VAD nađe ~3 od 7 min govora (M19.2a). Za usporedbu načina (`mjerenje_govornika.py asr
# --varijanta`): SHOFE_VAD_PRAG (Silero, zadano 0,5; i za glavnu transkripciju i za popravak rupa), SHOFE_VAD=0
# (whisper bez VAD-a na cijelom dijelu, serijski), SHOFE_PRIPREMA_FILTAR_HZ (filtar niskih na drugoj frekvenciji, uvijek),
# SHOFE_PRIPREMA_CISCENJE=spektar (oduzimanje stalne buke iz govornici.py), SHOFE_PRIPREMA_AF (dodatni ffmpeg
# lanac, npr. dynaudnorm za tihog sugovornika). SHOFE_ZAPISI_VAD=1: govor po VAD-u u transcript.json (dijagnoza).
MJERNI_PREKIDACI = ("SHOFE_VAD_PRAG", "SHOFE_VAD", "SHOFE_PRIPREMA_FILTAR_HZ", "SHOFE_PRIPREMA_CISCENJE",
                    "SHOFE_PRIPREMA_AF", "SHOFE_VAD_ZVUK", "SHOFE_VAD_ODSJECCI")


def mjerni_prekidaci():
    """Postavljeni mjerni prekidači M19.2b1 → {ime: vrijednost} (prazno = proizvod)."""
    return {k: os.environ[k].strip() for k in MJERNI_PREKIDACI if (os.environ.get(k) or "").strip()}


# --- M19.2b2: mjerni VAD — Silero na očišćenom zvuku ili „savršeni VAD” iz zadanih odsječaka --------------------
# SHOFE_VAD_ZVUK=ciscenje: VAD (Silero) gleda zvuk s oduzetom stalnom bukom (govornici.ocisti_spektar), a whisper /
# Parakeet prepoznaju neočišćen (pripremljen) zvuk. SHOFE_VAD_ODSJECCI=put.json ([[od, do], …] u s cijele snimke):
# VAD vrati baš te odsječke (s istim rubom i spajanjem kratkih stanki kao Silero) — gornja granica onoga što bolji
# VAD može donijeti (mjerenje_govornika.py: `vad_odsjecci=referenca` = govor iz oznaka AMI-ja). Oba zamijene
# get_speech_timestamps u faster-whisperu (unutarnji VAD glavne transkripcije, skupno i serijski) i u govor_vad
# (popravak rupa, dijelovi, Parakeet), pa ostatak lanca ostaje isti. Dio snimke (duga snimka u dijelovima) javi
# svoj početak (`mjerni_vad_pomak`), da odsječci stoje na pravom mjestu.
_MJ_VAD = {"izvorni": None, "pomaci": {}, "ocisceno": None}


def mjerni_vad_nacin():
    """→ "ciscenje" | "odsjecci" | None (proizvod)."""
    if (os.environ.get("SHOFE_VAD_ODSJECCI") or "").strip():
        return "odsjecci"
    if (os.environ.get("SHOFE_VAD_ZVUK") or "").strip().lower() in ("ciscenje", "čišćenje", "spektar"):
        return "ciscenje"
    return None


def ucitaj_odsjecke_vad(put):
    """[[od, do], …] (ili {"odsjecci": […]}, ili [{"od", "do"}]) → sortirani [(od, do)] u s."""
    p = json.loads(Path(put).read_text(encoding="utf-8"))
    if isinstance(p, dict):
        p = p.get("odsjecci") or p.get("govor") or []
    out = []
    for x in p:
        a, b = (x.get("od"), x.get("do")) if isinstance(x, dict) else (x[0], x[1])
        if float(b) > float(a):
            out.append((float(a), float(b)))
    return sorted(out)


def odsjecci_kao_vad(odsjecci, pomak, trajanje_s, opc, sr=SAMPLE_RATE):
    """Zadani odsječci (u s cijele snimke) → izlaz get_speech_timestamps za zvuk od `pomak` duljine `trajanje_s`:
    isti rub (speech_pad_ms), spajanje stanki kraćih od min_silence_duration_ms, rez dugih na max_speech_duration_s
    (na jednake komade — Parakeet), u uzorcima."""
    rub = (getattr(opc, "speech_pad_ms", 400) or 0) / 1000.0
    stanka = (getattr(opc, "min_silence_duration_ms", 2000) or 0) / 1000.0
    najdulje = getattr(opc, "max_speech_duration_s", float("inf")) or float("inf")
    iv = []
    for a, b in odsjecci:
        a, b = max(0.0, a - pomak - rub), min(trajanje_s, b - pomak + rub)
        if b <= a:
            continue
        if iv and a - iv[-1][1] < stanka:
            iv[-1][1] = max(iv[-1][1], b)
        else:
            iv.append([a, b])
    out = []
    for a, b in iv:
        k = max(1, math.ceil((b - a) / najdulje)) if najdulje != float("inf") else 1
        d = (b - a) / k
        for i in range(k):
            out.append({"start": int(round((a + i * d) * sr)), "end": int(round((a + (i + 1) * d) * sr))})
    return out


def mjerni_vad_pomak(audio, pomak):
    """Dio cijele snimke (`audio`) počinje na `pomak` s — za SHOFE_VAD_ODSJECCI (bez toga pomak 0)."""
    if mjerni_vad_nacin():
        _MJ_VAD["pomaci"][id(audio)] = (audio, float(pomak))


def _ocisceno(audio):
    """ocisti_u_buci uz predmemoriju zadnjeg zvuka (VAD cijele snimke pa popravak rupa na istom zvuku)."""
    z = _MJ_VAD.get("ocisceno")
    if z and z[0] is audio:
        return z[1]
    c = ocisti_u_buci(audio, _U_BUCI.get("nacin"))   # isti model kao glavni zvuk puta u buci
    _MJ_VAD["ocisceno"] = (audio, c)
    return c


def _zamijeni_vad(nacin, odsjecci=None):
    """Zamijeni get_speech_timestamps (faster_whisper.vad i .transcribe): "ciscenje" = Silero na očišćenom zvuku,
    "odsjecci" = zadani odsječci. → True / False (nema faster-whispera)."""
    try:
        import faster_whisper.transcribe as fwt
        import faster_whisper.vad as fwv
    except ImportError:
        return False
    izvorni = _MJ_VAD["izvorni"] or fwv.get_speech_timestamps
    _MJ_VAD["izvorni"] = izvorni

    def zamjena(audio, vad_options=None, sampling_rate=SAMPLE_RATE, **kwargs):
        if vad_options is None:
            vad_options = fwv.VadOptions(**kwargs)
        elif isinstance(vad_options, dict):
            vad_options = fwv.VadOptions(**vad_options)
        if nacin == "ciscenje":
            return izvorni(_ocisceno(audio), vad_options, sampling_rate)
        zapis = _MJ_VAD["pomaci"].get(id(audio))
        pomak = zapis[1] if zapis and zapis[0] is audio else 0.0
        return odsjecci_kao_vad(odsjecci, pomak, len(audio) / sampling_rate, vad_options, sampling_rate)

    fwv.get_speech_timestamps = zamjena
    fwt.get_speech_timestamps = zamjena
    return True


def vrati_vad():
    """Izvorni get_speech_timestamps (ako je bio zamijenjen)."""
    if not _MJ_VAD["izvorni"]:
        return
    try:
        import faster_whisper.transcribe as fwt
        import faster_whisper.vad as fwv
    except ImportError:
        return
    fwv.get_speech_timestamps = fwt.get_speech_timestamps = _MJ_VAD["izvorni"]
    _MJ_VAD["ocisceno"] = None


def ukljuci_mjerni_vad():
    """Uz SHOFE_VAD_ZVUK / SHOFE_VAD_ODSJECCI zamijeni get_speech_timestamps (faster_whisper.vad i .transcribe).
    Bez njih ništa. → način ili None."""
    nacin = mjerni_vad_nacin()
    if not nacin:
        return None
    odsjecci = ucitaj_odsjecke_vad(os.environ["SHOFE_VAD_ODSJECCI"]) if nacin == "odsjecci" else None
    if not _zamijeni_vad(nacin, odsjecci):
        return None
    opis = ("VAD na očišćenom zvuku" if nacin == "ciscenje"
            else f"VAD = zadani odsječci ({len(odsjecci)}, {sum(b - a for a, b in odsjecci) / 60:.1f} min)")
    print(f"Mjerni VAD (M19.2b2): {opis}.", flush=True)
    return nacin


def vad_prag_opcije():
    """SHOFE_VAD_PRAG → {"threshold": p} za Silero (faster-whisper VadOptions); inače {} (zadano 0,5)."""
    v = (os.environ.get("SHOFE_VAD_PRAG") or "").strip()
    if not v:
        return {"threshold": _U_BUCI["vad_prag"]} if _U_BUCI["vad_prag"] else {}   # M19.2b2b: uz jaku tutnjavu
    try:
        p = float(v.replace(",", "."))
    except ValueError:
        return {}
    return {"threshold": p} if 0.0 < p < 1.0 else {}


def vad_ukljucen():
    """SHOFE_VAD=0: glavna transkripcija bez VAD-a (mjerenje); zadano uključen."""
    return (os.environ.get("SHOFE_VAD") or "").strip() != "0"


def zapisi_mjerno(obrada, govor):
    """M19.2b1: mjerni prekidači u `obrada.mjerni`; uz SHOFE_ZAPISI_VAD=1 i govor po VAD-u (`obrada.vad_govor`)."""
    if mjerni_prekidaci():
        obrada["mjerni"] = mjerni_prekidaci()
    if os.environ.get("SHOFE_ZAPISI_VAD") == "1" and govor is not None:
        obrada["vad_govor"] = [[round(float(x), 2), round(float(y), 2)] for x, y in govor]


def mjerna_priprema(src, audio, podaci, ucitaj=None):
    """M19.2b1: mjerni prekidači pripreme na zvuk za prepoznavanje. Bez njih vrati isti zvuk i podatke."""
    import numpy as np
    mp = mjerni_prekidaci()
    hz = mp.get("SHOFE_PRIPREMA_FILTAR_HZ")
    af = mp.get("SHOFE_PRIPREMA_AF")
    cisc = mp.get("SHOFE_PRIPREMA_CISCENJE")
    if not (hz or af or cisc):
        return audio, podaci
    podaci = dict(podaci or {})
    ucitaj = ucitaj or load_audio
    if hz or af:
        filt = int(float(hz)) if hz else (podaci.get("filtar_hz") or 0)   # bez hz: filtar kao priprema
        lanac = [filtar_niskih(filt)] if filt > 0 else []
        if af:
            lanac.append(af)
        novi = ucitaj(src, SAMPLE_RATE, ",".join(lanac) if lanac else None)
        poj = float(podaci.get("pojacano_db") or 0.0)
        if poj and not af:          # isto pojačanje tihe snimke kao priprema (af sam namješta glasnoću)
            novi = np.clip(novi * np.float32(10 ** (poj / 20)), -1.0, 1.0).astype(np.float32)
        audio = novi
        if hz:                      # „0” = bez filtra niskih (i kad ga je priprema uključila)
            podaci["filtar_hz"] = int(float(hz)) or None
    if cisc:
        import govornici
        audio = govornici.ocisti_spektar(audio).astype(np.float32)
    podaci["mjerni"] = mp
    print("Zvuk za prepoznavanje (mjerenje M19.2b1): " + ", ".join(f"{k}={v}" for k, v in mp.items()), flush=True)
    return audio, podaci


def vocabulary_prompt(model=None):
    """Pojmovi iz rječnika (rjecnik.txt + ručno dodani + naučeni) kao početni upit, ≤ 200 tokena."""
    import rjecnik
    count = None
    tok = getattr(model, "hf_tokenizer", None)
    if tok is not None:
        try:
            tok.encode(" test", add_special_tokens=False)
            count = lambda s: len(tok.encode(" " + s, add_special_tokens=False).ids)  # noqa: E731
        except Exception:  # noqa: BLE001  (druga inačica tokenizera: procjena po znakovima)
            count = None
    return rjecnik.build_prompt(rjecnik.prompt_terms(), count)


def broj_niti(logickih=None):
    """Niti za procesor (pravilo je u procesor.broj_niti: fizičke jezgre, barem 4)."""
    return procesor.broj_niti(logickih)


def odaberi_nacin(nacin, trajanje, uredaj, ram_gb):
    """(način, koliko odjednom). Skupno na procesoru: 4 uz ≥ 4,5 GB slobodnog RAM-a, 2 uz ≥ 3 GB; NVIDIA 8.
    Na procesoru (M7.1c, 4 vCPU) skupina 8 nije brža od serijskog (0,87–1,04×), a troši +1,2–1,7 GB RAM-a
    (turbo int8: ~2 GB serijski, ~3,8 GB po 8) → najviše 4."""
    if nacin == "serijski":
        return "serijski", 1
    if uredaj == "cuda":
        skupina = 8
    elif ram_gb is None:
        skupina = 4
    elif ram_gb >= 4.5:
        skupina = 4
    elif ram_gb >= 3:
        skupina = 2
    else:
        skupina = 1
    if uredaj != "cuda":
        skupina = min(skupina, SKUPINA_CPU_NAJVISE)
    if nacin == "skupno":
        return "skupno", max(2, skupina)
    if trajanje < SKUPNO_OD or skupina < 2:
        return "serijski", 1
    return "skupno", skupina


# M16.2c: kad dekodiranje s temperaturom 0 ne prođe whisperove pragove (sigurnost < −1, ponavljanje > 2,4),
# serijski faster-whisper pokuša ponovno UZORKOVANJEM (temperatura 0,2 … 1,0). CTranslate2 bez zadanog sjemena
# svaki put uzme nasumično (std::random_device) → ista snimka na istom računalu mogla je dati drukčiji prijepis.
# Fiksno sjeme prije prvog dekodiranja: isti zvuk + isti model + isto računalo = isti prijepis (lakše
# ponoviti ono što Marko prijavi, nastavak dijelova dosljedan). Kvaliteta ista: sjeme ne mijenja razdiobu.
SJEME = 4242


def postavi_sjeme(sjeme=SJEME):
    """ctranslate2.set_random_seed prije prvog dekodiranja u procesu (generator svake niti uzme sjeme pri prvoj
    upotrebi). True ako je postavljeno."""
    try:
        import ctranslate2
        ctranslate2.set_random_seed(int(sjeme))
        return True
    except Exception:  # noqa: BLE001  (stara inačica bez te funkcije: kao prije, nasumično)
        return False


def load_model(name, device, niti):
    from faster_whisper import WhisperModel

    # M25.3: prvi put skine model (1,6 GB) tako da se prekinuto skidanje nastavi; modeli.Greska = nije skinut
    name = modeli.whisper(name)
    postavi_sjeme()
    if device in ("auto", "cuda"):
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                return WhisperModel(name, device="cuda", compute_type="float16"), "cuda"
        except Exception as e:
            if device == "cuda":
                print(f"CUDA ne radi ({e}), prelazim na procesor.")
    return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=niti), "cpu"


def je_nestasica_memorije(e):
    if isinstance(e, MemoryError):
        return True
    t = str(e).lower()
    return any(k in t for k in ("bad_alloc", "out of memory", "cannot allocate", "failed to allocate", "not enough memory"))


def fmt_trajanje(s):
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s} s"
    m = (s + 30) // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


class Tijek:
    """Za dugu snimku: „[ 42 %] 25:10 od 60:00 · još ~8 min" svakih 10 % ili 2 min."""

    def __init__(self, trajanje, ispis=print, sat=time.time, pocetak=0.0):
        """`pocetak` = sekunde snimke gotove u prijašnjem pokretanju (nastavak, M7.2): ne ulaze u procjenu."""
        self.trajanje, self.ispis, self.sat = trajanje, ispis, sat
        self.t0 = sat()
        self.p0 = min(1.0, max(0.0, pocetak / trajanje)) if trajanje > 0 else 0.0
        self.zadnji_t, self.zadnji_p = self.t0, self.p0

    def javi(self, do_sekunde):
        if self.trajanje <= 0:
            return
        p = min(1.0, max(0.0, do_sekunde / self.trajanje))
        sad = self.sat()
        if p < 1.0 and sad - self.zadnji_t < TIJEK_SVAKIH and p - self.zadnji_p < 0.10:
            return
        if p <= self.zadnji_p:
            return
        self.zadnji_t, self.zadnji_p = sad, p
        proslo = sad - self.t0
        gotovo = p - self.p0
        jos = f" · još ~{fmt_trajanje(proslo * (1 - p) / gotovo)}" \
            if gotovo >= 0.03 and p < 1.0 and proslo > 0 else ""
        self.ispis(f"  [{p * 100:3.0f} %] {fmt_time(do_sekunde)[:-3]} od {fmt_time(self.trajanje)[:-3]}{jos}",
                   flush=True)


RUPA_BAREM = 1.2       # dio govora (VAD) bez ijedne riječi barem ovoliko sekundi → ponovna transkripcija
RUPA_RUB = 0.3         # riječ „pokriva" i 0,3 s oko sebe (stanke među riječima, netočna vremena)
RUPA_SPOJI = 0.6       # rupe bliže od ovoga idu u jedan komad
RUPA_OKVIR = 0.25      # zvuk oko rupe koji se doda (da prva i zadnja riječ ne budu odrezane)


def _spoji(intervali, razmak):
    out = []
    for a, b in sorted(intervali):
        if out and a - out[-1][1] <= razmak:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def nadji_rupe(govor, words, barem=RUPA_BAREM, rub=RUPA_RUB, spoji=RUPA_SPOJI):
    """Dijelovi govora (VAD, [(od, do)] u s) koje ne pokriva nijedna riječ (±rub). → [(od, do)] ≥ barem s.
    Tako se vidi kad je whisper preskočio rečenice: VAD čuje govor, a u transkriptu ga nema."""
    pokriveno = _spoji([(w["s"] - rub, w["e"] + rub) for w in words], 0.0)
    rupe = []
    for a, b in _spoji(govor, 0.3):
        t = a
        for pa, pb in pokriveno:
            if pb <= t:
                continue
            if pa >= b:
                break
            if pa > t:
                rupe.append((t, pa))
            t = max(t, pb)
            if t >= b:
                break
        if t < b:
            rupe.append((t, b))
    return [(round(a, 3), round(b, 3)) for a, b in _spoji(rupe, spoji) if b - a >= barem]


def govor_vad(audio, min_tisina_ms=300, najdulje_s=None, rub_ms=None):
    """Govor po Sileru (isti VAD koji faster-whisper koristi) → [(od, do)] u sekundama; None bez VAD-a.
    `najdulje_s`: dulji komad govora VAD reže na najtišem mjestu (za Parakeet, dijelovi ≤ 20 s).
    `rub_ms`: koliko VAD proširi svaki komad govora (zadano faster-whisperovih 400 ms; 0 = samo govor)."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return None
    opc = {"min_silence_duration_ms": min_tisina_ms, **vad_prag_opcije()}
    if najdulje_s:
        opc["max_speech_duration_s"] = najdulje_s
    if rub_ms is not None:
        opc["speech_pad_ms"] = rub_ms
    ts = get_speech_timestamps(audio, VadOptions(**opc))
    return [(t["start"] / SAMPLE_RATE, t["end"] / SAMPLE_RATE) for t in ts]


RUPA_DIJAGNOZA_OD = 0.4   # SHOFE_DIJAGNOZA=1: ispiši i kraće rupe (od ovoliko s) koje se ne prepisuju


def _prag_rupe():
    """RUPA_BAREM, ili okolina SHOFE_RUPA_BAREM (samo mjerenje: `pokusaji.yml`)."""
    try:
        return float(os.environ.get("SHOFE_RUPA_BAREM") or RUPA_BAREM)
    except ValueError:
        return RUPA_BAREM


def _oko_rupe(words, a, b):
    """Zadnja riječ prije rupe i prva iza nje (za dijagnozu)."""
    prije = [w["w"] for w in words if w["e"] <= a + RUPA_RUB + 0.01][-1:]
    poslije = [w["w"] for w in words if w["s"] >= b - RUPA_RUB - 0.01][:1]
    return f"iza „{(prije or ['—'])[0]}“, prije „{(poslije or ['—'])[0]}“"


def _preklop_s(a, b, intervali):
    return sum(max(0.0, min(b, q) - max(a, p)) for p, q in intervali)


# --- M10.7 / M10.7b: kratke rupe (0,5 s do praga) — zadano uz popravak rupa (whisper) ---------------------------
KRATKA_OD = 0.5            # kraće od ovoga ne ide whisperu ni u pokusu (dijagnoza ih samo ispiše od 0,4 s)
KRATKA_GOVORA = 0.55       # ključ 1: barem ovoliko govora u rupi po VAD-u BEZ ruba (M10.6: stvarne 0,55–0,74 s,
                           # izmišljene ≤ 0,50 s)
KRATKA_SIGURNOST = -0.45   # ključ 2: avg_logprob segmenta (stvarne −0,31 do −0,41, izmišljene ≤ −0,67)
# osigurač: whisperove poznate izmišljotine u stanci (M10.6: 5× „Hvala što pratite."; Barański i sur. 2025,
# „bag of hallucinations" — izlaz na ne-govoru je mali skup ponavljanih fraza s YouTube titlova)
IZMISLJOTINE = ("hvala što pratite", "hvala što ste pratili", "hvala na gledanju", "hvala na pažnji",
                "pretplatite se", "titlov", "prijevod", "prevod", "amara org")
KRATKE_ZAPIS = []          # odluke ovog pokretanja (vremena u vremenu zvuka koji je popravak rupa dobio) → obrada
_SIROVO = [None, None, None]  # [zvuk, vad, govor bez ruba]: VAD bez ruba jednom po zvuku i samo kad zatreba


def kratke_ukljucene(zadano=True):
    """M10.7b: kratke rupe su zadano uključene (uz popravak rupa); SHOFE_KRATKE_RUPE=0 isključi, =1 uključi i
    tamo gdje nisu zadane (`zadano=False`: Parakeetova mreža — tamo nisu mjerene)."""
    v = os.environ.get("SHOFE_KRATKE_RUPE", "").strip()
    if v == "0":
        return False
    if v == "1":
        return True
    return zadano


def govor_bez_ruba(audio):
    """govor_vad(audio, rub_ms=0), zapamćen za isti zvuk (popravak rupa se zove više puta: skriveni govor)."""
    if _SIROVO[0] is not audio or _SIROVO[1] is not govor_vad:
        _SIROVO[:] = [audio, govor_vad, govor_vad(audio, rub_ms=0) or []]
    return _SIROVO[2]


def je_izmisljotina(tekst):
    t = " " + " ".join("".join(c if c.isalnum() else " " for c in tekst.lower()).split()) + " "
    return any(f" {x}" in t for x in IZMISLJOTINE)


def prepisi_kratke(model, audio, words, opc, kratke, sirovo, dijag=False, ispis=print):
    """M10.7: kratke rupe [(od, do)] (0,5 s do praga) — whisper ih prepiše zasebno, a riječi se prihvate samo uz
    oba ključa (govor bez ruba ≥ KRATKA_GOVORA, avg_logprob ≥ KRATKA_SIGURNOST) i ako tekst nije poznata
    izmišljotina. Bez dijagnoze rupa s premalo govora ni ne ide whisperu. → nove riječi; odluke u KRATKE_ZAPIS."""
    nove = []
    for a, b in kratke:
        govora = round(_preklop_s(a, b, sirovo), 3)
        zap = {"od": a, "do": b, "govora": govora, "culo": "", "sigurnost": None, "odluka": "", "rijeci": []}
        if govora < KRATKA_GOVORA and not dijag:
            zap["odluka"] = "premalo govora"
            KRATKE_ZAPIS.append(zap)
            continue
        od = max(0.0, a - RUPA_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((b + RUPA_OKVIR) * SAMPLE_RATE)]
        segs, _ = model.transcribe(isj, vad_filter=False, **opc)
        kandidati, culo, sig = [], [], []
        for sg in segs:
            culo.append(" ".join(w.word.strip() for w in sg.words or []))
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            moje = []
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                if txt and a - RUPA_OKVIR <= (s + e) / 2 <= b + RUPA_OKVIR and \
                        not any(x["s"] < e and s < x["e"] for x in words + nove):
                    moje.append({"w": txt, "s": s, "e": e, "p": round(w.probability, 2)})
            if moje:
                kandidati += moje
                sig.append(getattr(sg, "avg_logprob", 0))
        zap["culo"] = " ".join(x for x in culo if x)
        zap["sigurnost"] = round(min(sig), 3) if sig else None
        tekst = " ".join(w["w"] for w in kandidati)
        if not kandidati:
            zap["odluka"] = "ništa"
        elif govora < KRATKA_GOVORA:
            zap["odluka"] = "premalo govora"
        elif zap["sigurnost"] < KRATKA_SIGURNOST:
            zap["odluka"] = "nesigurno"
        elif je_izmisljotina(tekst):
            zap["odluka"] = "izmišljotina"
        else:
            zap["odluka"] = "prihvaćeno"
            nove += kandidati
        zap["rijeci"] = [[w["w"], w["s"], w["e"]] for w in kandidati] if zap["odluka"] == "prihvaćeno" else []
        KRATKE_ZAPIS.append(zap)
        if dijag:
            sg_txt = "–" if zap["sigurnost"] is None else f"{zap['sigurnost']:.2f}"
            ispis(f"  [kratka rupa] {a:.2f}–{b:.2f} ({b - a:.2f} s, govora {govora:.2f} s) "
                  f"{_oko_rupe(words, a, b)} → „{zap['culo']}“ (sigurnost {sg_txt}) · {zap['odluka']}", flush=True)
    if nove:
        uzeto = [" ".join(w[0] for w in z["rijeci"]) for z in KRATKE_ZAPIS[-len(kratke):] if z["rijeci"]]
        primjeri = ", ".join(f"„{t}“" for t in uzeto[:3]) + (" …" if len(uzeto) > 3 else "")
        prag = f"{_prag_rupe():.1f}".replace(".", ",")
        ispis(f"Kratke rupe (0,5–{prag} s): +{len(nove)} riječi u {len(uzeto)} od {len(kratke)} ({primjeri}).",
              flush=True)
    return nove


def pomakni_kratke(popis, pomak):
    """Odluke o kratkim rupama iz vremena dijela u vrijeme snimke (duga snimka ide u dijelovima)."""
    out = []
    for z in popis:
        z = dict(z, od=round(z["od"] + pomak, 3), do=round(z["do"] + pomak, 3))
        z["rijeci"] = [[w, round(s + pomak, 3), round(e + pomak, 3)] for w, s, e in z.get("rijeci") or []]
        out.append(z)
    return out


def zapisi_kratke(obrada, popis=None, ukljuceno=None):
    """M10.7b: odluke o kratkim rupama u `obrada.kratke_rupe` (kad su uključene; `popis` = odluke svih dijelova,
    zadano KRATKE_ZAPIS)."""
    if not (kratke_ukljucene() if ukljuceno is None else ukljuceno):
        return
    pop = [dict(z) for z in (KRATKE_ZAPIS if popis is None else popis)]
    obrada["kratke_rupe"] = {"pregledano": len(pop), "prihvaceno": sum(z["odluka"] == "prihvaćeno" for z in pop),
                             "rijeci": sum(len(z["rijeci"]) for z in pop), "popis": pop}


def popravi_rupe(model, audio, words, opcije, govor=None, ispis=print, kratke=None):
    """Svaki dio govora bez teksta transkribira se ponovno, zasebno (serijski, bez VAD-a — već je govor).
    Prihvaća se samo ono što whisper ne smatra tišinom (no_speech_prob ≤ 0,6 ili avg_logprob ≥ −1) i nove
    riječi koje padaju u rupu, a ne preklapaju postojeće. → (words, {rupa, sekundi, rijeci})
    SHOFE_DIJAGNOZA=1: za svaku rupu redak `[rupa]` (koliko je u njoj govora bez VAD-ova ruba, što je whisper
    čuo, što je prihvaćeno) i `[kratka rupa]` za one ispod praga (M10.6).
    `kratke` (M10.7b): i rupe od 0,5 s do praga, uz dva ključa (prepisi_kratke); None = kratke_ukljucene()."""
    if govor is None:
        govor = govor_vad(audio)
        if govor is None:
            return words, None
    barem = _prag_rupe()
    rupe = nadji_rupe(govor, words, barem=barem)
    stat = {"rupa": len(rupe), "sekundi": round(sum(b - a for a, b in rupe), 1), "rijeci": 0}
    dijag = os.environ.get("SHOFE_DIJAGNOZA") == "1"
    kratke_pokus = kratke_ukljucene() if kratke is None else kratke
    kratke, sirovo = [], []
    if dijag or kratke_pokus:
        kandidati = [(a, b) for a, b in nadji_rupe(govor, words, barem=min(barem, RUPA_DIJAGNOZA_OD))
                     if b - a < barem and (dijag or b - a >= KRATKA_OD)]
        if kandidati or dijag:
            sirovo = govor_bez_ruba(audio)
        for a, b in kandidati:
            if kratke_pokus and b - a >= KRATKA_OD:
                kratke.append((a, b))      # M10.7: ispis uz odluku, nakon prepisivanja
            elif dijag:
                ispis(f"  [kratka rupa] {a:.2f}–{b:.2f} ({b - a:.2f} s, govora {_preklop_s(a, b, sirovo):.2f} s) "
                      f"{_oko_rupe(words, a, b)} — ne prepisujem (< {(KRATKA_OD if kratke_pokus else barem):.1f} s)",
                      flush=True)
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters")}
    if not rupe:
        if kratke:
            nove = prepisi_kratke(model, audio, words, opc, kratke, sirovo, dijag, ispis)
            stat["kratke_rijeci"] = len(nove)
            words = sorted(words + nove, key=lambda w: (w["s"], w["e"]))
        return words, stat
    ispis(f"Popravak: {len(rupe)} dio(va) govora bez teksta ({stat['sekundi']:.0f} s) — transkribiram ponovno...",
          flush=True)
    nove = []
    for a, b in rupe:
        od = max(0.0, a - RUPA_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((b + RUPA_OKVIR) * SAMPLE_RATE)]
        segs, _ = model.transcribe(isj, vad_filter=False, **opc)
        culo, uzeto = [], 0
        for sg in segs:
            tiho = getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0
            if dijag:
                culo.append(f"„{' '.join(w.word.strip() for w in sg.words or [])}“ "
                            f"(tišina {getattr(sg, 'no_speech_prob', 0):.2f}, sigurnost "
                            f"{getattr(sg, 'avg_logprob', 0):.2f}{', odbačeno' if tiho else ''})")
            if tiho:
                continue
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                sred = (s + e) / 2
                if txt and a - RUPA_OKVIR <= sred <= b + RUPA_OKVIR and \
                        not any(x["s"] < e and s < x["e"] for x in words):
                    nove.append({"w": txt, "s": s, "e": e, "p": round(w.probability, 2)})
                    uzeto += 1
        if dijag:
            ispis(f"  [rupa] {a:.2f}–{b:.2f} ({b - a:.2f} s, govora {_preklop_s(a, b, sirovo):.2f} s) "
                  f"{_oko_rupe(words, a, b)} → {'; '.join(culo) or 'ništa'} · prihvaćeno {uzeto} riječi",
                  flush=True)
    stat["rijeci"] = len(nove)
    ispis(f"Popravak: +{len(nove)} riječi.", flush=True)
    if kratke:
        dodano = prepisi_kratke(model, audio, sorted(words + nove, key=lambda w: (w["s"], w["e"])), opc,
                                kratke, sirovo, dijag, ispis)
        stat["kratke_rijeci"] = len(dodano)
        nove += dodano
    return sorted(words + nove, key=lambda w: (w["s"], w["e"])), stat


# --- M10.8: poznata izmišljotina u glavnom prijepisu ------------------------------------------------------------
# Whisper zna i usred prijepisa, preko odrezanog kraja pokušaja, zapisati frazu s YouTube titlova (#141 reel7:
# „Mnogi ih ne doživljavaju kao od Hvala što pratite kanal." — stvarno „… kao o dinosaure jer imaju pe-"). Tada
# plan.py ne vidi ponavljanje (pokušaj ostaje), a izmišljeni tekst ide u video i titlove. Ali Marko stvarno može
# reći „hvala što pratite" na kraju reela — tada je pod frazom govor, a riječi su sigurne.
IZM_RIJECI = 6            # izraz je unutar ovoliko riječi zaredom
IZM_DO_KRAJA = 2          # + najviše ovoliko riječi do kraja rečenice („kanal.") — samo ako rečenica tu završi
IZM_RAZMAK = 0.5          # …i samo bez stanke dulje od ovoga
IZM_OKVIR = 0.25          # zvuk oko dijela za ponovno prepisivanje (kao skriveni govor)
IZM_GOVOR_UDIO = 0.6      # zadrži kao stvarno izgovoreno: barem ovaj udio dijela je govor (VAD bez ruba)…
IZM_P = 0.85              # …i prosječna sigurnost riječi izraza barem ovoliko (#141: 0,72)
IZMISLJOTINE_ZAPIS = []   # odluke ovog pokretanja (vrijeme zvuka koji je obradi_dio dobio) → obrada.izmisljotine


def izmisljotine_ukljucene():
    """M10.8: zadano uključeno uz popravak; SHOFE_IZMISLJOTINE=0 isključi (mjerenje: usporedba bez)."""
    return os.environ.get("SHOFE_IZMISLJOTINE", "").strip() != "0"


# --- M11.1e: rječnik u whisperovu upitu ------------------------------------------------------------------------
# Upit rječnika (Marko Fertelmeš, Kutina, SF klima, …) whisper na nejasnom zvuku zna prepisati u tekst: „kućne
# mačke" → „Kutine mačke", „Pamela Ferguson" → „Pamela Mark Ferguson", a na ponovnom početku cijeli upit
# („Saturno Fertelmeš, Kutina, SF klima uređercu je jedinstvena kultura"). Sva takva mjesta (pokusaji.yml, 4 u
# ~524 min) nastala su u PONOVNOM prepisivanju kratkih dijelova (rupe, skriveni govor) — kratak, nejasan zvuk bez
# konteksta, pa upit prevlada. Zato (M11.1e, zadano 'glavni'): upit rječnika samo u glavnoj transkripciji, a
# rupe, skriveni govor i izmišljotine prepisuju se bez upita; imena iz rječnika zatim se poprave po sličnosti
# (rjecnik.popravi_imena, kao Parakeet). SHOFE_UPIT (mjerenje): 'svi' = kao do M11.1e (upit u svakom prolazu),
# 'bez' = bez upita rječnika i u glavnoj transkripciji.
UPIT_NACINI = ("svi", "glavni", "bez")
UPIT_ZADANO = "glavni"


def upit_nacin():
    v = os.environ.get("SHOFE_UPIT", "").strip().lower()
    return v if v in UPIT_NACINI else UPIT_ZADANO


def upit_glavni(a, model):
    """Upit za glavnu transkripciju: izričiti --prompt, inače rječnik (osim SHOFE_UPIT=bez)."""
    if a.prompt:
        return a.prompt
    return None if upit_nacin() == "bez" else vocabulary_prompt(model)


def opcije_popravka(opcije):
    """Opcije za ponovno prepisivanje kratkih dijelova (rupe, skriveni govor, izmišljotine)."""
    if upit_nacin() in ("glavni", "bez"):
        return {**opcije, "initial_prompt": None}
    return opcije


def _kraj_recenice(txt):
    return txt.rstrip("\"'“”»)").endswith((".", "!", "?", "…"))


def nadji_izmisljotine(words, najvise=IZM_RIJECI):
    """Poznate izmišljotine (je_izmisljotina) u prijepisu → [(i, j)] (indeksi riječi, j uključen): od prve riječi
    izraza do kraja izraza, + do IZM_DO_KRAJA riječi ako ondje rečenica završi („pratite kanal.")."""
    out, n, i = [], len(words), 0
    tekst = lambda p, q: " ".join(w["w"] for w in words[p:q + 1])  # noqa: E731
    while i < n:
        nadeno = None
        for j in range(i, min(n, i + najvise)):
            if je_izmisljotina(tekst(i, j)):
                p = max(k for k in range(i, j + 1) if je_izmisljotina(tekst(k, j)))
                nadeno = (p, j)
                break
        if not nadeno:
            i += 1
            continue
        p, j = nadeno
        if not _kraj_recenice(words[j]["w"]):
            for k in range(j + 1, min(n, j + 1 + IZM_DO_KRAJA)):
                if words[k]["s"] - words[k - 1]["e"] > IZM_RAZMAK:
                    break
                if _kraj_recenice(words[k]["w"]):
                    j = k
                    break
        out.append((p, j))
        i = j + 1
    return out


def popravi_izmisljotine(model, audio, words, opcije, ispis=print, dijag=None):
    """M10.8: za svaku poznatu izmišljotinu u prijepisu taj dio zvuka (od kraja prethodne do početka sljedeće
    riječi) whisper prepiše ponovno, zasebno, i odluči:
      - „zamijenjeno": nove riječi nisu izmišljotina i sigurne su (avg_logprob ≥ KRATKA_SIGURNOST) → zamijene izraz;
      - „zadržano": pod izrazom je govor (VAD bez ruba ≥ IZM_GOVOR_UDIO) i riječi su sigurne (≥ IZM_P) — Marko je
        to stvarno rekao;
      - „izbačeno": inače (stanka ili nerazgovijetan odrezani govor; plan.py tada vidi ponavljanje pokušaja).
    → (words, {nadeno, zamijenjeno, zadrzano, izbaceno}); odluke u IZMISLJOTINE_ZAPIS."""
    dijelovi = nadji_izmisljotine(words)
    if not dijelovi:
        return words, None
    dijag = os.environ.get("SHOFE_DIJAGNOZA") == "1" if dijag is None else dijag
    sirovo = govor_bez_ruba(audio)
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters")}
    opc["condition_on_previous_text"] = False
    from common import norm_word
    zamjene, stat = {}, {"nadeno": len(dijelovi), "zamijenjeno": 0, "zadrzano": 0, "izbaceno": 0}
    for i, j in dijelovi:
        izraz = words[i:j + 1]
        a, b = izraz[0]["s"], izraz[-1]["e"]
        p = round(max(words[i - 1]["e"], a - IZM_OKVIR), 3) if i > 0 else max(0.0, a - IZM_OKVIR)
        q = round(min(words[j + 1]["s"], b + IZM_OKVIR), 3) if j + 1 < len(words) else b + IZM_OKVIR
        p, q = min(p, a), max(q, b)
        od = max(0.0, p - IZM_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((q + IZM_OKVIR) * SAMPLE_RATE)]
        tokena = min(SKRIVENO_TOKENA_NAJVISE, int(SKRIVENO_TOKENA_U_S * (q - p + 2 * IZM_OKVIR)) + 10)
        segs, _ = model.transcribe(isj, vad_filter=False, max_new_tokens=tokena, **opc)
        nove, sig, culo = [], [], []
        for sg in segs:
            culo.append(" ".join(w.word.strip() for w in sg.words or []))
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            if (getattr(sg, "compression_ratio", 0) or 0) > SKRIVENO_KOMPRESIJA:
                continue
            moje = []
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                if txt and p <= (s + e) / 2 <= q:
                    moje.append({"w": txt, "s": round(max(s, p), 3), "e": round(min(e, q), 3),
                                 "p": round(w.probability, 2)})
            if moje:
                nove += moje
                sig.append(getattr(sg, "avg_logprob", 0))
        # whisper zna čuti početak sljedeće riječi prerano („… imaju Mnogi" + „Mnogi ih ne") → bez dvaput
        if nove and j + 1 < len(words) and norm_word(nove[-1]["w"]) == norm_word(words[j + 1]["w"]):
            nove.pop()
        govora = round(_preklop_s(a, b, sirovo), 3)
        udio = govora / (b - a) if b > a else 0.0
        prosjek_p = sum(w.get("p", 1.0) for w in izraz) / len(izraz)
        sigurnost = round(min(sig), 3) if sig else None
        novi_tekst = " ".join(w["w"] for w in nove)
        if nove and not je_izmisljotina(novi_tekst) and sigurnost >= KRATKA_SIGURNOST:
            odluka, zamjena = "zamijenjeno", nove
        elif udio >= IZM_GOVOR_UDIO and prosjek_p >= IZM_P:
            odluka, zamjena = "zadržano", None
        else:
            odluka, zamjena = "izbačeno", []
        if zamjena is not None:
            zamjene[i] = (j, zamjena)
        stat[{"zamijenjeno": "zamijenjeno", "zadržano": "zadrzano", "izbačeno": "izbaceno"}[odluka]] += 1
        zap = {"od": a, "do": b, "tekst": " ".join(w["w"] for w in izraz), "p": round(prosjek_p, 2),
               "govora": govora, "culo": " ".join(x for x in culo if x), "sigurnost": sigurnost, "odluka": odluka,
               "rijeci": [[w["w"], w["s"], w["e"]] for w in zamjena or []]}
        IZMISLJOTINE_ZAPIS.append(zap)
        if dijag:
            sg_txt = "–" if sigurnost is None else f"{sigurnost:.2f}"
            ispis(f"  [izmišljotina] {a:.2f}–{b:.2f} „{zap['tekst']}“ (sigurnost riječi {prosjek_p:.2f}, govora "
                  f"{govora:.2f} s od {b - a:.2f}) → ponovno „{zap['culo']}“ (sigurnost {sg_txt}) · {odluka}",
                  flush=True)
    out, preskoci = [], -1
    for k, w in enumerate(words):
        if k <= preskoci:
            continue
        if k in zamjene:
            preskoci, nove = zamjene[k]
            out.extend(nove)
        else:
            out.append(w)
    dio = [f"{stat[k]} {t}" for k, t in (("zamijenjeno", "zamijenjeno"), ("izbaceno", "izbačeno"),
                                         ("zadrzano", "zadržano (izgovoreno)")) if stat[k]]
    primjer = IZMISLJOTINE_ZAPIS[-len(dijelovi)]["tekst"]
    ispis(f"Izmišljotine („{primjer}“{' …' if len(dijelovi) > 1 else ''}): {len(dijelovi)} — {', '.join(dio)}.",
          flush=True)
    return sorted(out, key=lambda w: (w["s"], w["e"])), stat


def pomakni_izmisljotine(popis, pomak):
    return pomakni_kratke(popis, pomak)


def zapisi_izmisljotine(obrada, popis):
    """M10.8: odluke svih dijelova u `obrada.izmisljotine` (samo kad ih je bilo)."""
    if popis:
        obrada["izmisljotine"] = {"nadeno": len(popis),
                                  **{k: sum(z["odluka"] == o for z in popis) for k, o in
                                     (("zamijenjeno", "zamijenjeno"), ("zadrzano", "zadržano"),
                                      ("izbaceno", "izbačeno"))},
                                  "popis": [dict(z) for z in popis]}


# --- M16.2d: odjek upita u glavnoj transkripciji -----------------------------------------------------------------
# Upit rječnika ide u glavnu transkripciju (M11.1e). Na nejasnom zvuku whisper zna umjesto govora ponoviti upit:
# tiny na klip2 („Drugi korak, skinite filter … vidimo se u Sunčanom putu!") na nekim procesorima napiše samo
# „Kutina, Kutina, SF klima uređaj, Sunčani4M, klima uređaj" (M16.2c, 38 CI poslova), a turbo skupno na
# mrmljanju „Kutinaš, Kutinaš, Mousa, …" (mjerenje.yml, M7.2 i dalje). Takve riječi idu u titl, kartu videa i
# naredbe po sadržaju („izreži dio o Kutini"). Sumnjiv je niz riječi upita zaredom u kojem se isti pojam upita
# ponovi („Kutina, Kutina") ili ima ≥ ODJEK_POJMOVA različitih pojmova („Fertelmeš, Kutina, SF klima"). Jedan pojam
# od više riječi („Chandra Shekhar Solanki", „dizalica topline") nije sumnjiv: u mjerenju s imenima iz reference
# kao upitom (motori, skupno-rjecnik, prvi CI ovog PR-a) whisper je bez upita na stvarno izgovorenom „Chandra
# Shekhar Solanki" čuo „Ďakujem za pozornosť." — pravo ime ne smije se slušati bez upita. Sumnjiv niz se prepiše
# ponovno BEZ upita:
#   - „zadržano": bez upita whisper čuje isto (slova ≥ ODJEK_SLICNO) — Marko je to stvarno rekao („SF klima uređaj");
#   - „zamijenjeno": bez upita čuje nešto drugo → te riječi umjesto niza;
#   - „izbačeno": bez upita ne čuje ništa, a pod nizom nije siguran govor (kao izmišljotine).
ODJEK_POJMOVA = 3         # toliko različitih pojmova upita zaredom (bez ijedne druge riječi između) — ili pojam dvaput
ODJEK_RAZMAK = 1.5        # stanka dulja od ovoga prekida niz
ODJEK_OKVIR = 0.25        # zvuk oko niza za ponovno prepisivanje (kao izmišljotine)
ODJEK_SLICNO = 0.6        # difflib omjer slova (bez kvačica, razmaka i interpunkcije): niz = ono što se čuje bez upita
ODJEK_ZAPIS = []          # odluke ovog pokretanja (vrijeme zvuka koji je obradi_dio dobio) → obrada.odjek_upita


def odjek_ukljucen():
    """M16.2d: zadano uključeno; SHOFE_ODJEK=0 isključi (mjerenje: usporedba bez)."""
    return os.environ.get("SHOFE_ODJEK", "").strip() != "0"


def rijeci_upita(upit):
    """Riječi upita za usporedbu („Marko Fertelmeš, Kutina, SF klima." → {marko, fertelmes, kutina, sf, klima})."""
    import rjecnik
    return {f for f in (rjecnik.fold(x) for x in re.split(r"[\s,;]+", str(upit or ""))) if len(f) >= 2}


def pojmovi_upita(upit):
    """Pojmovi upita kao nizovi riječi („Marko Fertelmeš, Kutina, SF klima." → [(marko, fertelmes), (kutina,),
    (sf, klima)])."""
    import rjecnik
    out = []
    for dio in re.split(r"[,;]", str(upit or "")):
        t = tuple(f for f in (rjecnik.fold(x) for x in dio.split()) if f)
        if t and t not in out:
            out.append(t)
    return out


def _isti_token(f, t):
    return f == t or (len(t) >= 4 and f.startswith(t[:-1]) and abs(len(f) - len(t)) <= 3)


def iz_upita(rijec, rijeci):
    """Je li riječ iz upita: ista, ili (riječ upita ≥ 4 slova) ista osnova + drugi nastavak, do 3 slova razlike
    („Kutine", „Kutinaš", „klimi"). Kratke riječi upita („put", „sf") samo iste. → riječ upita ili None."""
    import rjecnik
    f = rjecnik.fold(rijec)
    if not f:
        return None
    if f in rijeci:
        return f
    for t in sorted(rijeci):
        if _isti_token(f, t):
            return t
    return None


def pojmovi_niza(niz, pojmovi):
    """Riječi niza (sve iz upita) → pojmovi redom: najdulji pojam koji počinje na toj riječi. Riječ koja nije
    početak cijelog pojma broji se kao prvi pojam u kojem je („Fertelme" bez „Marko" → „Marko Fertelmeš"), osim
    kad nastavlja pojam koji se preklapa s prethodnim („SF klima uređaj" = „SF klima" + „klima uređaj")."""
    import rjecnik
    f = [rjecnik.fold(w["w"]) for w in niz]
    po_duljini = sorted(pojmovi, key=len, reverse=True)
    out, k = [], 0
    while k < len(f):
        nadjen = next((t for t in po_duljini if k + len(t) <= len(f)
                       and all(_isti_token(f[k + m], t[m]) for m in range(len(t)))), None)
        if nadjen is not None:
            out.append(nadjen)
            k += len(nadjen)
            continue
        prije = out[-1] if out else None
        nastavak = prije and next((t for t in po_duljini if len(t) >= 2 and _isti_token(prije[-1], t[0])
                                   and k + len(t) - 1 <= len(f)
                                   and all(_isti_token(f[k + m - 1], t[m]) for m in range(1, len(t)))), None)
        if nastavak:
            k += len(nastavak) - 1
            continue
        out.append(next((t for t in pojmovi if any(_isti_token(f[k], x) for x in t)), (f[k],)))
        k += 1
    return out


def nadji_odjek(words, pojmovi, najmanje=ODJEK_POJMOVA, razmak=ODJEK_RAZMAK):
    """Sumnjivi nizovi riječi iz upita → [(i, j)] (j uključen): isti pojam dvaput ili ≥ `najmanje` različitih
    pojmova zaredom. Bez pojmova → []."""
    rijeci = {x for t in pojmovi for x in t if len(x) >= 2}
    if not rijeci:
        return []
    out, n, i = [], len(words), 0
    while i < n:
        if not iz_upita(words[i]["w"], rijeci):
            i += 1
            continue
        j = i
        while j + 1 < n and words[j + 1]["s"] - words[j]["e"] <= razmak and iz_upita(words[j + 1]["w"], rijeci):
            j += 1
        nadjeni = pojmovi_niza(words[i:j + 1], pojmovi)
        if len(set(nadjeni)) < len(nadjeni) or len(set(nadjeni)) >= najmanje:
            out.append((i, j))
        i = j + 1
    return out


def _slova(ws):
    import rjecnik
    return "".join(rjecnik.fold(w["w"]) for w in ws)


def popravi_odjek_upita(model, audio, words, opcije, ispis=print, dijag=None):
    """M16.2d: sumnjive nizove riječi iz upita (nadji_odjek) prepiši ponovno bez upita i odluči (vidi gore).
    `opcije` su opcije glavne transkripcije (s upitom). → (words, stat ili None); odluke u ODJEK_ZAPIS."""
    upit = opcije.get("initial_prompt")
    dijelovi = nadji_odjek(words, pojmovi_upita(upit)) if upit else []
    if not dijelovi:
        return words, None
    import difflib
    dijag = os.environ.get("SHOFE_DIJAGNOZA") == "1" if dijag is None else dijag
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters")}
    opc["condition_on_previous_text"] = False
    opc["initial_prompt"] = None
    zamjene, stat = {}, {"nadeno": len(dijelovi), "zamijenjeno": 0, "zadrzano": 0, "izbaceno": 0}
    for i, j in dijelovi:
        niz = words[i:j + 1]
        a, b = niz[0]["s"], niz[-1]["e"]
        p = round(max(words[i - 1]["e"], a - ODJEK_OKVIR), 3) if i > 0 else max(0.0, a - ODJEK_OKVIR)
        q = round(min(words[j + 1]["s"], b + ODJEK_OKVIR), 3) if j + 1 < len(words) else b + ODJEK_OKVIR
        p, q = min(p, a), max(q, b)
        od = max(0.0, p - ODJEK_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((q + ODJEK_OKVIR) * SAMPLE_RATE)]
        tokena = min(SKRIVENO_TOKENA_NAJVISE, int(SKRIVENO_TOKENA_U_S * (q - p + 2 * ODJEK_OKVIR)) + 10)
        segs, _ = model.transcribe(isj, vad_filter=False, max_new_tokens=tokena, **opc)
        nove, culo, petlja = [], [], False
        for sg in segs:
            culo.append(" ".join(w.word.strip() for w in sg.words or []))
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            if (getattr(sg, "compression_ratio", 0) or 0) > SKRIVENO_KOMPRESIJA:
                petlja = True
                continue
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                if txt and p <= (s + e) / 2 <= q:
                    nove.append({"w": txt, "s": round(max(s, p), 3), "e": round(min(e, q), 3),
                                 "p": round(w.probability, 2)})
        if len(nove) > SKRIVENO_RIJECI_U_S * (q - p) + 2:
            petlja, nove = True, []
        if nove and je_izmisljotina(" ".join(w["w"] for w in nove)):
            nove = []   # bez upita „Hvala što pratite kanal." (CI, pravo ime) — to nije ono što se čuje
        slicno = round(difflib.SequenceMatcher(None, _slova(niz), _slova(nove), autojunk=False).ratio(), 2) \
            if nove else 0.0
        prosjek_p = sum(w.get("p", 1.0) for w in niz) / len(niz)
        govora = None
        if slicno >= ODJEK_SLICNO:
            odluka, zamjena = "zadržano", None
        elif nove:
            odluka, zamjena = "zamijenjeno", nove
        else:
            govora = round(_preklop_s(a, b, govor_bez_ruba(audio)), 3)
            if not petlja and b > a and govora / (b - a) >= IZM_GOVOR_UDIO and prosjek_p >= IZM_P:
                odluka, zamjena = "zadržano", None   # siguran govor, a bez upita kratki dio ne čuje ništa
            else:
                odluka, zamjena = "izbačeno", []
        if zamjena is not None:
            zamjene[i] = (j, zamjena)
        kljuc = {"zamijenjeno": "zamijenjeno", "zadržano": "zadrzano", "izbačeno": "izbaceno"}[odluka]
        stat[kljuc] += 1
        zap = {"od": a, "do": b, "tekst": " ".join(w["w"] for w in niz), "p": round(prosjek_p, 2),
               "culo": " ".join(x for x in culo if x), "slicno": slicno, "odluka": odluka,
               "rijeci": [[w["w"], w["s"], w["e"]] for w in zamjena or []]}
        if govora is not None:
            zap["govora"] = govora
        ODJEK_ZAPIS.append(zap)
        if dijag:
            ispis(f"  [odjek upita] {a:.2f}–{b:.2f} „{zap['tekst']}“ (sigurnost riječi {prosjek_p:.2f}) → bez upita "
                  f"„{zap['culo']}“ (sličnost {slicno:.2f}) · {odluka}", flush=True)
    out, preskoci = [], -1
    for k, w in enumerate(words):
        if k <= preskoci:
            continue
        if k in zamjene:
            preskoci, nove = zamjene[k]
            out.extend(nove)
        else:
            out.append(w)
    dio = [f"{stat[k]} {t}" for k, t in (("zamijenjeno", "zamijenjeno"), ("izbaceno", "izbačeno"),
                                         ("zadrzano", "zadržano (izgovoreno)")) if stat[k]]
    primjer = ODJEK_ZAPIS[-len(dijelovi)]["tekst"]
    ispis(f"Odjek upita („{primjer}“{' …' if len(dijelovi) > 1 else ''}): {len(dijelovi)} — {', '.join(dio)}.",
          flush=True)
    return sorted(out, key=lambda w: (w["s"], w["e"])), stat


def zapisi_odjek(obrada, popis):
    """M16.2d: odluke svih nizova u `obrada.odjek_upita` (samo kad ih je bilo)."""
    if popis:
        obrada["odjek_upita"] = {"nadeno": len(popis),
                                 **{k: sum(z["odluka"] == o for z in popis) for k, o in
                                    (("zamijenjeno", "zamijenjeno"), ("zadrzano", "zadržano"),
                                     ("izbaceno", "izbačeno"))},
                                 "popis": [dict(z) for z in popis]}


# --- M10.1b: skriveni govor u predugoj riječi -------------------------------------------------------------
SKRIVENO_OD = 1.5      # riječ dulja od ovoga: whisper je preko nje razvukao govor koji nije zapisao (M10.1a)
SKRIVENO_OKVIR = 0.25  # zvuk oko dijela koji se doda (kao kod rupa), riječi se ipak uzimaju samo iz dijela
SKRIVENO_RIJECI_U_S = 6.0   # više riječi u sekundi dijela = whisper se zavrtio u petlji (#130: „između 22 i 23 sata"
                            # 25 puta u 3,4 s) → dio se odbaci; hrvatski govor ima ~2–4 riječi u sekundi
SKRIVENO_TOKENA_U_S = 15    # najviše tokena za dio (petlja inače dekodira do 448 tokena, sporo na procesoru)
SKRIVENO_TOKENA_NAJVISE = 200  # upit (rječnik) zauzme najviše ~228 od 448 mjesta; upit + tokeni > 448 = greška
SKRIVENO_KOMPRESIJA = 2.4   # segment čiji se tekst sažme više od ovoga ponavlja se u krug (whisperov prag)
# M25.3b: riječ je preduga i kad ju je whisper samo razvukao preko stanke („Policijski" s 0,8 s govora u 2,3 s). Tada
# nema što biti skriveno, a ponovno prepisivanje bez konteksta točnu riječ zamijeni krivom („Politys 15", „Hvala što
# pratite"). Skriveni govor traži se samo ako je u dijelu (VAD bez ruba) barem ovoliko govora više nego što ga riječ
# treba (0,16 s + 0,05 s po slovu, kao poluglas.py). Mjereno: svih 9 zamjena ispod praga kvari, iznad skoro sve pomažu
SKRIVENO_VISAK_GOVORA = 0.9
SKRIVENO_RAZLOMLJENO = 0.85  # nova slova ≈ slova stare riječi: ništa skriveno, samo razlomljeno („super ve slalomu")
SKRIVENO_RUB = 0.2           # rub oko govora kad se razvučena riječ suzi na govor (VAD tihi početak riječi čuje kasno)
SKRIVENO_KOMAD = 0.15        # kraći komad govora je šum
SKRIVENO_SPOJI = 0.3         # tiši prekid unutar iste riječi
SKRIVENO_UPITI = {
    # doslovni upit (M10.1b, za mjerenje): whisper bolje zadrži ponavljanja kad ih vidi u upitu
    "doslovno": "Ovaj, mi smo, mi smo išli... išli smo u, u grad. Pa, pa smo onda, onda smo se vratili.",
    "bez": None,
}


# --- M10.4: ponovljeni tekst bez trajanja ----------------------------------------------------------------------
BEZ_TRAJANJA_S = 0.03     # riječ „bez trajanja": whisper vrijeme broji u koracima od 20 ms → 0 ili 1 korak
BEZ_TRAJANJA_NIZ = 3      # toliko takvih riječi zaredom ne može biti izgovoreno…
BEZ_TRAJANJA_SLICNO = 0.6  # …a ako barem ovoliko njih ponavlja susjedni tekst, to je whisperova petlja


def _ista(a, b):
    import difflib
    return a == b or (min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def _lcs(x, y):
    prev = [0] * (len(y) + 1)
    for a in x:
        cur = [0]
        for k, b in enumerate(y):
            cur.append(prev[k] + 1 if _ista(a, b) else max(prev[k + 1], cur[k]))
        prev = cur
    return prev[-1]


def nizovi_bez_trajanja(words, do=BEZ_TRAJANJA_S, barem=BEZ_TRAJANJA_NIZ):
    """[(i, j)]: riječi i..j-1 su ≥ `barem` riječi zaredom, svaka kraća od `do` s."""
    out, i = [], 0
    while i < len(words):
        j = i
        while j < len(words) and words[j]["e"] - words[j]["s"] <= do:
            j += 1
        if j - i >= barem:
            out.append((i, j))
        i = max(j, i + 1)
    return out


def izbaci_ponovljeno_bez_trajanja(words, do=BEZ_TRAJANJA_S, barem=BEZ_TRAJANJA_NIZ, slicno=BEZ_TRAJANJA_SLICNO):
    """M10.4 (demo M10, #136): whisper zna ponovni početak zapisati dvaput — drugi put kao niz riječi bez
    trajanja („moraju nositi hlače koje prikrasne slično muškarci", svih 7 na 14,43 s), a pravi govor već
    pokrivaju susjedne riječi. plan.py taj „ponovljeni" tekst shvati kao novi početak, pa pravi početak
    rečenice izbaci kao pokušaj. Niz od ≥ 3 riječi bez trajanja koji ponavlja tekst neposredno prije ili
    poslije sebe nije izgovoren → van. Niz bez trajanja koji ništa ne ponavlja ostaje (možda je stvaran govor
    kojem je whisper izgubio vrijeme). → (words, koliko riječi je izbačeno)"""
    from common import norm_word
    van = set()
    for i, j in nizovi_bez_trajanja(words, do, barem):
        niz = [x for x in (norm_word(w["w"]) for w in words[i:j]) if x]
        if len(niz) < barem:
            continue
        k = len(niz) + 3
        prije = [x for x in (norm_word(w["w"]) for w in words[max(0, i - k):i]) if x]
        poslije = [x for x in (norm_word(w["w"]) for w in words[j:j + k]) if x]
        if max(_lcs(niz, prije), _lcs(niz, poslije)) >= slicno * len(niz):
            van.update(range(i, j))
    if not van:
        return words, 0
    return [w for n, w in enumerate(words) if n not in van], len(van)


def ocisti_bez_trajanja(words, obrada, ispis=print):
    """Zadnji korak prije transcript.json (svi motori): izbaci_ponovljeno_bez_trajanja, (M11.1c) spoji
    nastavke riječi („10" + „.000" → „10.000", „SAD" + „-a" → „SAD-a") i (M11.1f) makni lažne točke usred
    rečenice („traumu. prije" → „traumu prije", „bolnicu. no" → „bolnicu, no"); brojevi idu u `obrada`."""
    words, n = izbaci_ponovljeno_bez_trajanja(words)
    if n:
        obrada["bez_trajanja"] = n
        ispis(f"Izbačeno {n} riječi bez trajanja koje ponavljaju susjedni tekst (whisperova petlja).")
    prije = len(words)
    words = spoji_nastavke(words)
    if prije > len(words):
        obrada["spojeni_nastavci"] = prije - len(words)
    words, n = makni_lazne_tocke(words)  # M11.1f: „traumu. prije nego" → „traumu prije nego"
    if n:
        obrada["lazne_tocke"] = n
    return words


def nadji_duge(words, od=SKRIVENO_OD):
    """Indeksi riječi duljih od `od` s → [(i, početak dijela, kraj dijela)]; dio ide od kraja prethodne do
    početka sljedeće riječi (sav zvuk koji je whisper „pripisao" toj riječi)."""
    out = []
    for i, w in enumerate(words):
        if w["e"] - w["s"] <= od:
            continue
        a = words[i - 1]["e"] if i > 0 else w["s"]
        b = words[i + 1]["s"] if i + 1 < len(words) else w["e"]
        out.append((i, round(min(a, w["s"]), 3), round(max(b, w["e"]), 3)))
    return out


def skupi_duge(duge):
    """Preduge riječi jedna do druge (i, i+1, …) idu u jedan dio: inače se dijelovi preklapaju (whisperova
    vremena susjednih riječi se znaju preklopiti) i ista riječ uđe dvaput (#131: „Pamela Pamela Ferguson
    Ferguson"). → [(prvi i, zadnji i, početak dijela, kraj dijela)]"""
    out = []
    for i, a, b in duge:
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i, min(out[-1][2], a), max(out[-1][3], b))
        else:
            out.append((i, i, a, b))
    return out


def treba_govora(words):
    """Koliko sekundi govora riječi otprilike trebaju (0,16 s + 0,05 s po slovu, kao poluglas.py)."""
    from common import norm_word
    return sum(0.16 + 0.05 * len(norm_word(w["w"])) for w in words)


def razlomljeno(staro, nove):
    """Nove riječi su ista slova kao stara („superveslalomu" → „super ve slalomu") → nije bilo skrivenog govora."""
    import difflib
    from common import norm_word
    a, b = ("".join(norm_word(w["w"]) for w in x) for x in (staro, nove))
    return bool(a) and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= SKRIVENO_RAZLOMLJENO


def suzi_na_govor(prije, w, a, b, govor):
    """Riječ razvučena preko stanke → vrijeme govora u dijelu [a, b] (±0,2 s), da stanka ne ostane u videu kao
    „riječ". Govor na samom početku dijela je kraj prethodne rečenice (whisper joj prerano završi zadnju riječ) i
    pripada riječi `prije`; ostatak, od prvog do zadnjeg komada, pripada `w` — nijedan komad govora ne ostane bez
    riječi (inače bi ga plan.py izrezao). Kad to nije jasno, oboje ostaje kako je. → (prije, w)"""
    komadi = []
    for p, q in govor:
        p, q = max(a, p), min(b, q)
        if q <= p:
            continue
        if komadi and p - komadi[-1][1] <= SKRIVENO_SPOJI:
            komadi[-1][1] = q
        else:
            komadi.append([p, q])
    komadi = [k for k in komadi if k[1] - k[0] >= SKRIVENO_KOMAD]
    if not komadi:
        return prije, w
    novi_prije = prije
    if komadi[0][0] - a <= SKRIVENO_SPOJI and prije is not None and _kraj_recenice(prije["w"]):
        if len(komadi) < 2:
            return prije, w              # samo rep prethodne rečenice: gdje je ova riječ, VAD ne zna
        novi_prije = dict(prije, e=round(max(prije["e"], komadi[0][1]), 3))
        komadi = komadi[1:]
    s = max(a, novi_prije["e"] if novi_prije is not None else a, komadi[0][0] - SKRIVENO_RUB)
    e = min(b, komadi[-1][1] + SKRIVENO_RUB)
    if e <= w["s"] or s >= w["e"] or e - s >= w["e"] - w["s"]:
        return prije, w
    return novi_prije, dict(w, s=round(s, 3), e=round(e, 3))


def _kratko(words):
    return [[w["w"], round(w["s"], 3), round(w["e"], 3), round(w.get("p", 1.0), 2)] for w in words]


def pomakni_skriveno(skr, pomak):
    """Odluke o predugim riječima (skriveno.popis) iz vremena dijela u vrijeme snimke (duga snimka ide u dijelovima)."""
    if not skr or not skr.get("popis"):
        return skr
    pop = [dict(z, od=round(z["od"] + pomak, 3), do=round(z["do"] + pomak, 3),
                **{k: [[w, round(s + pomak, 3), round(e + pomak, 3), p] for w, s, e, p in z[k]]
                   for k in ("staro", "novo")}) for z in skr["popis"]]
    return dict(skr, popis=pop)


def popravi_skriveno(model, audio, words, opcije, ispis=print, upit=None, podrucja=None, samo=None):
    """Riječ dulja od 1,5 s (M10.1a: whisper lažni početak zapiše jednom, a ponovljeni dio „sakrije" u jednu
    predugu riječ — „no" 22,1–26,4 s) → taj dio zvuka transkribira se ponovno, zasebno (serijski, bez VAD-a i
    bez prethodnog teksta). Kad whisper ondje sad čuje više od jedne riječi, one zamijene predugu riječ; inače
    (otegnuta riječ, pjesma) ostaje kako je bilo. `upit`: None = isti upit kao prije (rječnik), ključ iz
    SKRIVENO_UPITI ili okolina SHOFE_SKRIVENI_UPIT (mjerenje). Whisper se na kratkom dijelu zna zavrtjeti u petlji
    (isti izraz 25 puta): segment koji se sažima > 2,4 ili > 6 riječi u sekundi → dio se odbaci, a tokeni su
    ograničeni po duljini dijela; isto kad su sve nove riječi iz upita (ponovljen upit). M25.3b: dio u kojem govora ima
    samo za tu riječ (SKRIVENO_VISAK_GOVORA) ne prepisuje se — riječ ostaje, a vrijeme joj se suzi na govor; ostaje i
    kad je nova samo razlomljena stara. `podrucja` (lista):
    dodaju se (od, do) zamijenjenih dijelova — ondje se poslije traže nove rupe (M10.1d). `samo` [(od, do)]:
    gledaju se samo preduge riječi čija je sredina unutar tih dijelova (drugi krug, M10.1d).
    → (words, {dugih, zamijenjeno, rijeci[, odbaceno]})"""
    duge = nadji_duge(words)
    if samo is not None:
        duge = [d for d in duge if any(p <= (words[d[0]]["s"] + words[d[0]]["e"]) / 2 <= q for p, q in samo)]
    stat = {"dugih": len(duge), "zamijenjeno": 0, "rijeci": 0}
    if not duge:
        return words, stat
    ispis(f"Popravak: {len(duge)} preduga(ih) riječi (> {SKRIVENO_OD:.1f} s) — tamo provjeravam skriveni govor...",
          flush=True)
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters")}
    opc["condition_on_previous_text"] = False
    upit = upit or os.environ.get("SHOFE_SKRIVENI_UPIT") or None
    if upit:
        opc["initial_prompt"] = SKRIVENO_UPITI.get(upit, upit)
    zamjene, petlji, popis = {}, 0, []
    sirovo = govor_bez_ruba(audio)
    from common import norm_word
    iz_upita = {norm_word(x) for x in str(opc.get("initial_prompt") or "").split()} - {""}
    suzeno = {}
    for i, j, a, b in skupi_duge(duge):
        staro = words[i:j + 1]
        govora = round(_preklop_s(a, b, sirovo), 2)
        if sirovo and govora - treba_govora(staro) < SKRIVENO_VISAK_GOVORA:
            if i == j:
                prije, rijec = suzi_na_govor(suzeno.get(i - 1, words[i - 1]) if i else None, words[i], a, b, sirovo)
                suzeno[i] = rijec
                if i:
                    suzeno[i - 1] = prije
            popis.append({"od": a, "do": b, "staro": _kratko(staro), "novo": [], "govora": govora,
                          "odluka": "samo ta riječ", "sigurnost": None})
            continue
        od = max(0.0, a - SKRIVENO_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((b + SKRIVENO_OKVIR) * SAMPLE_RATE)]
        tokena = min(SKRIVENO_TOKENA_NAJVISE, int(SKRIVENO_TOKENA_U_S * (b - a + 2 * SKRIVENO_OKVIR)) + 10)
        segs, _ = model.transcribe(isj, vad_filter=False, max_new_tokens=tokena, **opc)
        nove, petlja, sig = [], False, []
        for sg in segs:
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            if (getattr(sg, "compression_ratio", 0) or 0) > SKRIVENO_KOMPRESIJA:
                petlja = True
                continue
            sig.append(getattr(sg, "avg_logprob", 0))
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                if txt and a <= (s + e) / 2 <= b:
                    nove.append({"w": txt, "s": round(max(s, a), 3), "e": round(min(e, b), 3),
                                 "p": round(w.probability, 2)})
        odluka = "ostaje"        # ≤ 1 nova riječ: otegnuta riječ
        samo_upit = bool(nove) and bool(iz_upita) and all(norm_word(w["w"]) in iz_upita for w in nove)
        if petlja or samo_upit or len(nove) > SKRIVENO_RIJECI_U_S * (b - a) + 2:
            # izmišljeno: petlja ili samo riječi iz upita (slab model na kratkom zvuku ponovi upit: „Kutina,
            # Kutina, klima uređaj") → ostaje preduga riječ (bolje nego 25 lažnih rečenica)
            petlji += 1
            odluka = "petlja"
        elif len(nove) >= 2 and razlomljeno(staro, nove):
            odluka = "razlomljeno"
            if i == j:
                suzeno[i] = dict(words[i], s=nove[0]["s"], e=nove[-1]["e"])
        elif len(nove) >= 2:
            odluka = "zamijenjeno"
            zamjene[i] = (j, nove)
            if podrucja is not None:
                podrucja.append((a, b))
        popis.append({"od": a, "do": b, "staro": _kratko(staro), "novo": _kratko(nove), "govora": govora, "odluka": odluka,
                      "sigurnost": round(min(sig), 3) if sig else None})
    stat["zamijenjeno"] = sum(j - i + 1 for i, (j, _) in zamjene.items())
    if petlji:
        stat["odbaceno"] = petlji
    stat["rijeci"] = sum(len(v) for _, v in zamjene.values())
    stat["popis"] = popis
    n = sum(z["odluka"] == "samo ta riječ" for z in popis)
    if n:
        stat["samo_rijec"] = n
    if suzeno:
        words = [suzeno.get(i, w) for i, w in enumerate(words)]
    if not zamjene:
        ispis("Popravak: skrivenog govora nema.", flush=True)
        return words, stat
    out, preskoci = [], -1
    for i, w in enumerate(words):
        if i <= preskoci:
            continue
        if i in zamjene:
            preskoci, nove = zamjene[i]
            out.extend(nove)
        else:
            out.append(w)
    primjeri = "; ".join(f"„{' '.join(w['w'] for w in words[i:j + 1])}“ → „{' '.join(w['w'] for w in v)[:60]}“"
                         for i, (j, v) in list(zamjene.items())[:3])
    ispis(f"Popravak: {stat['zamijenjeno']} preduga(ih) riječi → {stat['rijeci']} riječi ({primjeri}"
          f"{'; …' if len(zamjene) > 3 else ''}).", flush=True)
    return sorted(out, key=lambda w: (w["s"], w["e"])), stat


class Dijagnoza(logging.Handler):
    """Broji poruke faster-whispera (SHOFE_DIJAGNOZA=1): preskočeni prozori, ponovna dekodiranja."""

    VRSTE = {"No speech threshold is met": "preskoceni_prozori",
             "Log probability threshold is not met": "ponovno_logprob",
             "Compression ratio threshold is not met": "ponovno_ponavljanje"}

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.broj = {v: 0 for v in self.VRSTE.values()}

    def emit(self, record):
        poruka = record.getMessage()
        for k, v in self.VRSTE.items():
            if poruka.startswith(k):
                self.broj[v] += 1


def ukljuci_dijagnozu():
    if os.environ.get("SHOFE_DIJAGNOZA") != "1":
        return None
    d = Dijagnoza()
    log = logging.getLogger("faster_whisper")
    log.addHandler(d)
    log.setLevel(logging.DEBUG)
    log.propagate = False
    return d


def transkribiraj(model, audio, nacin, skupina, opcije, tijek=None, pomak=0.0):
    """Riječi [{w, s, e, p}] u vremenu `audio` + info. Segmenti stižu redom; kratka snimka ispisuje tekst,
    duga tijek (`tijek`, u vremenu cijele snimke: `pomak` = gdje ovaj dio počinje)."""
    if nacin == "skupno":
        from faster_whisper import BatchedInferencePipeline
        segs, info = BatchedInferencePipeline(model=model).transcribe(audio, batch_size=skupina, **opcije)
    else:
        segs, info = model.transcribe(audio, **opcije)
    words = []
    for s in segs:
        for w in s.words or []:
            txt = w.word.strip()
            if txt:
                words.append({"w": txt, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 2)})
        if tijek:
            tijek.javi(pomak + s.end)
        else:
            print(f"  {fmt_time(pomak + s.start)}  {s.text.strip()}")
    words.sort(key=lambda w: (w["s"], w["e"]))
    return words, info


# --- M7.2: dijelovi, spremanje usput i nastavak prekinute transkripcije -------------------------------------
DIO_CILJ = 300.0       # duga snimka ide u dijelovima od ~5 min; svaki gotov dio se odmah spremi
DIO_RASPON = 60.0      # rez usred najdulje tišine (VAD) unutar ±60 s od cilja (inače ±2,5 min, inače na cilju)
STANJE_VERZIJA = 1
NASTAVAK_MAPA = Path("_tmp") / "transkript"


def podijeli(trajanje, govor, cilj=DIO_CILJ, raspon=DIO_RASPON):
    """Granice dijelova [(od, do)] u s. Snimka do 1,5 × cilj ostaje jedan dio. Rez je usred najdulje tišine
    između govora (VAD, s njegovim rubom) blizu svakih `cilj` s, pa nijedna riječ ne pada na rez."""
    if trajanje <= cilj * 1.5:
        return [(0.0, round(trajanje, 3))]
    g = _spoji([tuple(x) for x in (govor or [])], 0.0)
    tisine = [(g[k][1], g[k + 1][0]) for k in range(len(g) - 1) if g[k + 1][0] > g[k][1]]
    granice = [0.0]
    while trajanje - granice[-1] > cilj * 1.5:
        meta = granice[-1] + cilj
        rez = meta
        for r in (raspon, cilj / 2):
            kand = [(round(b - a, 2), -abs((a + b) / 2 - meta), (a + b) / 2) for a, b in tisine
                    if abs((a + b) / 2 - meta) <= r]
            if kand:
                rez = max(kand)[2]
                break
        granice.append(round(rez, 3))
    granice.append(round(trajanje, 3))
    return list(zip(granice[:-1], granice[1:]))


def govor_u_dijelu(govor, od, do):
    """Govor (VAD) unutar dijela, u vremenu dijela."""
    return [(round(max(a, od) - od, 3), round(min(b, do) - od, 3)) for a, b in govor if b > od and a < do]


def otisak_posla(src, model, jezik, upit, popravak, trajanje, dodatno=None):
    """Što mora biti isto da se spremljeni dijelovi smiju uzeti: snimka (veličina + vrijeme izmjene), model,
    jezik, početni upit (rječnik), popravak. Način (serijski/skupno), skupina i niti smiju se promijeniti.
    `dodatno`: postavke drugog motora (Parakeet: kvantizacija je u imenu modela, priprema dijelova ovdje)."""
    st = Path(src).stat()
    o = {"verzija": STANJE_VERZIJA, "izvor": [st.st_size, st.st_mtime_ns], "trajanje": round(trajanje, 3),
         "model": model, "jezik": jezik,
         "upit": hashlib.sha256(str(upit or "").encode("utf-8")).hexdigest()[:16], "popravak": bool(popravak)}
    if dodatno:
        o.update(dodatno)
    return o


def spremi_atomski(p, data):
    """Prvo u .tmp, pa zamjena: prekid usred pisanja ne ostavi pola datoteke."""
    tmp = p.with_name(p.name + ".tmp")
    save_json(tmp, data)
    os.replace(tmp, p)


def _citaj(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ucitaj_nastavak(mapa, otisak):
    """→ (stanje, {i: dio}, razlog). razlog: None (nema ničega), "nastavak", "drugi" (spremljeno je od druge
    snimke ili postavki — obrisano)."""
    stanje = _citaj(mapa / "stanje.json") if mapa.exists() else None
    if stanje is None:
        if mapa.exists():
            shutil.rmtree(mapa, ignore_errors=True)
        return None, {}, None
    if stanje.get("otisak") != otisak:
        shutil.rmtree(mapa, ignore_errors=True)
        return None, {}, "drugi"
    gotovi = {}
    for i, (od, do) in enumerate(stanje["dijelovi"]):
        d = _citaj(mapa / f"dio_{i:03d}.json")
        if d and d.get("od") == od and d.get("do") == do and isinstance(d.get("words"), list):
            gotovi[i] = d
    return stanje, gotovi, "nastavak"


def pripremi_nastavak(mapa, otisak, trajanje, vad):
    """Duga snimka (M7.2): spremljeno stanje prekinute transkripcije ili novo — govor (`vad()`) i granice ~5-min
    dijelova, odmah spremljeno. → (dijelovi, govor, {i: gotov dio}, vad_sekundi, razlog iz ucitaj_nastavak)"""
    stanje, gotovi, razlog = ucitaj_nastavak(mapa, otisak)
    if stanje is None:
        tv = time.perf_counter()
        govor = vad()
        vad_sekundi = time.perf_counter() - tv
        stanje = {"otisak": otisak, "dijelovi": [list(d) for d in podijeli(trajanje, govor)],
                  "govor": None if govor is None else [[round(x, 3), round(y, 3)] for x, y in govor],
                  "vad_sekundi": round(vad_sekundi, 1)}
        mapa.mkdir(parents=True, exist_ok=True)
        spremi_atomski(mapa / "stanje.json", stanje)
    return ([tuple(d) for d in stanje["dijelovi"]], stanje["govor"], gotovi, stanje.get("vad_sekundi") or 0.0,
            razlog)


def javi_pocetak(dijelovi, gotovi, trajanje, ispis=print):
    n = len(dijelovi)
    if gotovi:
        do_sad = sum(dijelovi[i][1] - dijelovi[i][0] for i in gotovi)
        ispis(f"Nastavljam prekinutu transkripciju: gotovo {len(gotovi)} od {n} dijelova "
              f"({fmt_time(do_sad)[:-3]} od {fmt_time(trajanje)[:-3]}).", flush=True)
    elif n > 1:
        ispis(f"Transkribiram u {n} dijelova od ~{DIO_CILJ / 60:.0f} min; svaki gotov dio se sprema, pa prekinuta "
              f"transkripcija (laptop zaspi, prekid) nastavlja gdje je stala — ista naredba.", flush=True)
    else:
        ispis("Transkribiram...", flush=True)


def obradi_dio(model, audio, nacin, skupina, opcije, tijek, pomak, govor, popravak, skriveno=False):
    """Jedan dio (ili cijela kratka snimka): transkripcija (+ povratak na serijski kad ponestane memorije)
    + popravak rupa + skriveni govor u predugim riječima (M10.1b).
    → (riječi u vremenu dijela, info, način, skupina, popravak, skriveno)"""
    try:
        words, info = transkribiraj(model, audio, nacin, skupina, opcije, tijek, pomak)
    except Exception as e:  # noqa: BLE001
        if nacin != "skupno" or not je_nestasica_memorije(e):
            raise
        print(f"Skupnoj obradi ponestalo je memorije ({str(e)[:80]}). Krećem ispočetka serijski "
              f"(sporije, ali s manje RAM-a; sljedeći put: --nacin serijski).", flush=True)
        nacin, skupina = "serijski", 1
        words, info = transkribiraj(model, audio, nacin, skupina, opcije, tijek, pomak)
    stat = None
    if odjek_ukljucen():   # M16.2d: prije popravaka — rupe se traže oko pravih riječi, ne oko odjeka upita
        words, _ = popravi_odjek_upita(model, audio, words, opcije)
    opcije = opcije_popravka(opcije)   # M11.1e: pokus bez upita u ponovnom prepisivanju
    if popravak and govor is not None:
        words, stat = popravi_rupe(model, audio, words, opcije, govor=govor)
    skr = None
    if skriveno:
        words, skr = skriveno_i_rupe(model, audio, words, opcije, govor)
    if popravak and izmisljotine_ukljucene():
        n = len(IZMISLJOTINE_ZAPIS)
        words, _ = popravi_izmisljotine(model, audio, words, opcije)   # M10.8 (odluke u IZMISLJOTINE_ZAPIS)
        if skr and skr.get("popis") and len(IZMISLJOTINE_ZAPIS) > n:
            words = vrati_staru_rijec(words, skr["popis"], IZMISLJOTINE_ZAPIS[n:], govor_bez_ruba(audio))
    return words, info, nacin, skupina, stat, skr


SKRIVENO_KRUGOVA = 2   # drugi krug: preduga riječ koja je nastala tek ponovnim prepisivanjem (#131: „neki" 3 s
                       # preko pravog ponovnog uzimanja) — samo unutar zamijenjenih dijelova, pa ne ponavlja odbijene


def skriveno_i_rupe(model, audio, words, opcije, govor, ispis=print, krugova=SKRIVENO_KRUGOVA):
    """Skriveni govor (M10.1b) + rupe u zamijenjenim dijelovima (M10.1d), najviše `krugova` puta: drugi krug
    gleda samo preduge riječi u dijelovima koje je prvi zamijenio. → (words, zbrojena statistika)"""
    skr, samo = None, None
    for krug in range(krugova):
        podrucja = []
        words, st = popravi_skriveno(model, audio, words, opcije, ispis=ispis, podrucja=podrucja, samo=samo)
        if skr is not None:
            words, n = makni_ostatke_fraze(words, skr.get("popis"), st.get("popis"))
            if n:
                st["ostaci_fraze"] = n
            for z in st.get("popis") or []:
                z["krug"] = krug + 1
        if podrucja and govor is not None:
            words, st = rupe_poslije_skrivenog(model, audio, words, opcije, govor, podrucja, st, ispis=ispis)
        if skr is None:
            skr = st
        else:
            skr = zbroji_skriveno([skr, st])
            if st["zamijenjeno"]:
                skr["drugi_krug"] = st["zamijenjeno"]
        if not podrucja:
            break
        samo = podrucja
    return words, skr


def makni_ostatke_fraze(words, prije, poslije):
    """M25.3c: prvi krug predugu riječ prepiše u „Hvala što pratite kanal.", a drugi krug predugu „Hvala" i predugu
    „kanal." zamijeni pravim govorom — između ostane „što pratite" („… značajno velika što pratite Civilizacija je …",
    i u tišini). Taj ostatak ne vidi ni M10.8 (traži cijelu frazu). Zato: kad je drugi krug (`poslije`) zamijenio
    dio fraze koju je napisao prvi (`prije`), ostale riječi iste fraze se izbace, osim ako su sigurne (≥ IZM_P) ili
    su i dalje cijela fraza („Hvala što pratite" bez „kanal." → M10.8).
    → (words, broj izbačenih riječi)"""
    zamijenjene = {(x[0], x[1], x[2]) for z in poslije or [] if z["odluka"] == "zamijenjeno" for x in z["staro"]}
    if not zamijenjene:
        return words, 0
    van = set()
    for z in prije or []:
        if z["odluka"] != "zamijenjeno":
            continue
        nove = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3]} for x in z["novo"]]
        for i, j in nadji_izmisljotine(nove):
            fraza = nove[i:j + 1]
            ostatak = [w for w in fraza if (w["w"], w["s"], w["e"]) not in zamijenjene]
            if not ostatak or len(ostatak) == len(fraza) or sum(w["p"] for w in ostatak) / len(ostatak) >= IZM_P:
                continue
            if nadji_izmisljotine(ostatak):
                continue             # zamijenjen je samo „kanal.": cijelu frazu M10.8 vidi i zvuk ispod nje prepiše
            for f in ostatak:
                van |= {k for k, w in enumerate(words) if w["w"] == f["w"]
                        and f["s"] - 0.01 <= (w["s"] + w["e"]) / 2 <= f["e"] + 0.01}
    return ([w for k, w in enumerate(words) if k not in van], len(van)) if van else (words, 0)


def vrati_staru_rijec(words, popis, zapisi, govor):
    """M25.3c: predugu riječ („koju", „je", „Dravid") popravak je zamijenio izmišljotinom, a M10.8 je izmišljotinu
    izbacio — tada nestane i riječ koju je whisper prvi put, s kontekstom, čuo točno. Kad je izmišljotina bila prva
    u tom dijelu, stara riječ se vrati na prvi govor u dijelu, ali samo onoliko dugo koliko joj treba: ostatak govora
    ostaje bez riječi, da ga popuni drugi slušatelj. Zapis izmišljotine dobije "vraceno". → words"""
    from common import norm_word
    vracene = []
    for z in popis or []:
        if z["odluka"] != "zamijenjeno" or z.get("krug") or len(z["staro"]) != 1:
            continue
        unutra = [w for w in words if z["od"] <= (w["s"] + w["e"]) / 2 <= z["do"]]
        prva = min((w["s"] for w in unutra), default=z["do"])
        izb = [x for x in zapisi if x["odluka"] == "izbačeno" and z["od"] <= (x["od"] + x["do"]) / 2 <= z["do"]
               and x["od"] < prva]
        komadi = [(max(z["od"], p), min(prva, q)) for p, q in govor or []]
        komadi = [(p, q) for p, q in komadi if q - p >= SKRIVENO_KOMAD]
        w, _, _, p = z["staro"][0]
        if not izb or not komadi or norm_word(w) in {norm_word(x["w"]) for x in unutra}:
            continue          # (već je tu: riječ je pripadala govoru iza izmišljotine)
        s = komadi[0][0]
        e = min(komadi[0][1], s + treba_govora([{"w": w}]))
        vracene.append({"w": w, "s": round(s, 3), "e": round(e, 3), "p": p})
        min(izb, key=lambda x: x["od"])["vraceno"] = w
    if not vracene:
        return words
    print("Izmišljotine: vraćeno " + ", ".join(f"„{w['w']}“" for w in vracene[:4])
          + (" …" if len(vracene) > 4 else "") + " (riječ koju je whisper prvi put čuo).", flush=True)
    return sorted(words + vracene, key=lambda w: (w["s"], w["e"]))


def govor_u_podrucjima(govor, podrucja):
    """Govor (VAD) samo unutar zadanih dijelova [(od, do)] — u istom vremenu."""
    out = []
    for a, b in govor:
        for p, q in podrucja:
            if b > p and a < q:
                out.append((round(max(a, p), 3), round(min(b, q), 3)))
    return sorted(out)


def rupe_poslije_skrivenog(model, audio, words, opcije, govor, podrucja, skr, ispis=print):
    """M10.1d: skriveni dio je bio „pokriven" predugom riječi, pa ga popravak rupa (prije) nije vidio. Kad ga
    whisper prepiše ponovno, zna opet zapisati samo prvo čitanje — riječi pokriju početak dijela, a pravo
    ponovno uzimanje ostane bez riječi (#131: „Izložba zgrada … grafikonom, što je" pa 6,6 s ništa do „je još
    uočljivije"). plan.py tu rupu izreže kao stanku, a pokušaj ostane. Zato se u zamijenjenim dijelovima još
    jednom traže rupe (govor po VAD-u bez riječi ≥ 1,2 s) i prepisuju kao i inače. → (words, skr + rupa, rupa_rijeci)"""
    g = govor_u_podrucjima(govor, podrucja)
    if not g:
        return words, skr
    words, st = popravi_rupe(model, audio, words, opcije, govor=g, ispis=ispis)
    if st and st["rupa"]:
        skr = dict(skr, rupa=st["rupa"], rupa_rijeci=st["rijeci"])
    return words, skr


def zbroji_popravke(stats):
    if not stats or any(s is None for s in stats):
        return None
    return {"rupa": sum(s["rupa"] for s in stats), "sekundi": round(sum(s["sekundi"] for s in stats), 1),
            "rijeci": sum(s["rijeci"] for s in stats)}


def zbroji_skriveno(stats):
    if not stats or any(s is None for s in stats):
        return None
    out = {k: sum(s[k] for s in stats) for k in ("dugih", "zamijenjeno", "rijeci")}
    for k in ("odbaceno", "samo_rijec", "rupa", "rupa_rijeci", "drugi_krug", "ostaci_fraze"):
        z = sum(s.get(k, 0) for s in stats)
        if z:
            out[k] = z
    popis = [z for s in stats for z in s.get("popis") or []]
    if popis:
        out["popis"] = popis
    return out


def provjeri_onnx_asr(kvant):
    if kvant != "fp32":
        return
    try:
        import onnx_asr  # noqa: F401
    except ImportError:
        die("onnx-asr nije instaliran (treba za Parakeet fp32). Pokreni: python doctor.py --popravi "
            "— ili za sada --pk-kvant int8")


def postavke_parakeeta(a):
    """Postavke koje mijenjaju riječi Parakeeta (za otisak nastavka); kvantizacija je u imenu modela."""
    return {"motor": "parakeet", "dio_najvise": a.pk_dio, "rub_s": a.pk_rub, "rez": a.pk_rez,
            "izjednaci": not a.pk_bez_glasnoce}


def niti_parakeeta(a):
    """M20.1c2: niti Parakeeta fp32 = fizičke jezgre bez donje granice 4 (procesor.niti_parakeeta; `--niti`
    nadjača). int8 (sherpa-onnx) nije mjeren → staro pravilo. Whisper u mreži ostaje na broj_niti."""
    n = getattr(a, "niti", None)
    if n and n > 0:
        return n
    return procesor.niti_parakeeta() if getattr(a, "pk_kvant", "fp32") == "fp32" else broj_niti()


def brzina_parakeeta(a):
    """M20.1c1: postavke koje mijenjaju samo brzinu Parakeeta fp32 (ne riječi, pa nisu u otisku nastavka)."""
    c = getattr(a, "pk_cjevovod", None)
    return {"dek_niti": getattr(a, "pk_dek_niti", None), "cjevovod": None if c is None else c == "da"}


def imena_iz_rjecnika(a, words):
    """M7.5b4c2: Parakeet nema upit kao whisper — imena iz rječnika (rjecnik.txt + dodana + naučena, ili
    --prompt) poprave se u gotovom transkriptu po sličnosti. → (riječi, podaci za obrada.rjecnik ili None)."""
    if a.bez_rjecnika:
        return words, None
    import rjecnik
    pojmovi = rjecnik.pojmovi_iz_upita(a.prompt) if a.prompt else rjecnik.prompt_terms()
    imena = [p for p in pojmovi if rjecnik.je_ime(p)]
    words, zamjene = rjecnik.popravi_imena(words, imena)
    if zamjene:
        primjeri = ", ".join(f"{z['iz']} → {z['u']}" for z in zamjene[:5])
        print(f"Rječnik: {len(zamjene)} imena ispravljeno po sličnosti ({primjeri}"
              f"{', …' if len(zamjene) > 5 else ''}).")
    return words, {"izvor": "prompt" if a.prompt else "rjecnik", "imena": len(imena), "zamjena": len(zamjene),
                   "zamjene": zamjene[:200]}


# --- M7.5b4c3b: sigurnosna mreža za Parakeet ---------------------------------------------------------------
# Parakeet na govoru koji ne prepozna (#112: sintetski espeak glas) ne griješi nego ŠUTI — dio od 30 s vrati bez
# ijedne riječi, a render bi taj govor izrezao iz videa. Dio modela s govorom po VAD-u, a bez riječi, s premalo
# riječi ili s duljim govorom bez riječi ponovno prepozna whisper (jezik hr, rječnik kao upit).
MREZA_GOVOR_BAREM = 3.0   # s govora (VAD) u dijelu: kraći dio bez riječi je uzdah ili šum, ne ispuštena rečenica
MREZA_RIJECI_U_S = 1.0    # riječi u sekundi govora; hrvatski razgovor ~2–3 (FLEURS hr ~2,5)
MREZA_RUPA_S = 3.0        # s govora bez ijedne riječi unutar dijela (Parakeet stao usred dijela)
# M7.5b4c3b2: Parakeet ne prima jezik — na nepoznatom glasu ili lošem zvuku hrvatsku rečenicu napiše kao poljsku,
# češku ili slovensku (sintetski lanac #114: nakon mreže 6 % rečenica i dalje krivo, „na poljskom"). Jaki znakovi
# iz hibrida (parakeet.znak_rijeci: slovo kojeg hrvatski nema, česta riječ drugog jezika) → whisper s jezikom hr.
# Slabi znakovi (w/x/y, „ch", „-ou") ne: to su i strana imena u hrvatskoj rečenici (Windows, Mitchell).
MREZA_JEZIK_BAREM = 1.0   # s govora: kratak dio na drugom jeziku je isto krivo napisan, a whisperu je jeftin
MREZA_JEZIK_UDIO = 0.5    # whisper zamijeni tekst na drugom jeziku ako napiše barem pola toliko riječi
RAZLOZI_JEZIK = ("slova", "rijeci")


def govor_s_u(govor, od, do):
    """Govor (VAD) unutar [od, do], u vremenu snimke."""
    return [(max(a, od), min(b, do)) for a, b in govor if b > od and a < do]


def rijeci_po_dijelovima(words, dijelovi):
    """Riječi → indeks dijela (po sredini riječi; dijelovi se ne preklapaju). Riječ izvan svih dijelova → None."""
    out = []
    for w in words:
        sred = (w["s"] + w["e"]) / 2
        out.append(next((i for i, (a, b) in enumerate(dijelovi) if a - 0.05 <= sred <= b + 0.05), None))
    return out


def strani_jezik(words):
    """M7.5b4c3b2: "slova" (riječ sa slovom kojeg hrvatski nema: ę, ł, ř, ü…), "rijeci" (česta riječ drugog jezika:
    się, jsem, the…) ili None. Isto kao jaki znakovi u parakeet.ocijeni_dio (hibrid)."""
    import parakeet
    slova = rijeci = 0
    for k, w in enumerate(words):
        if parakeet.znak_rijeci(w["w"]) == "jaka":
            r = parakeet._cisto(w["w"])
            if any(c not in parakeet.HR_SLOVA and c not in parakeet.SLABA_SLOVA for c in r):
                # M7.5b4c3b3: ime s velikim slovom usred rečenice (Erdoğan, Asunción, Müllerova) je strano ime u
                # hrvatskoj rečenici, ne drugi jezik (FLEURS: 4 lažne uzbune). Na početku rečenice se broji.
                if not (w["w"][:1].isupper() and k and not words[k - 1]["w"].rstrip("\"'»”)").endswith(
                        (".", "?", "!", "…"))):
                    slova += 1
            else:
                rijeci += 1
    return "slova" if slova else "rijeci" if rijeci else None


def mreza_razlog(words, govor, od, do, barem=MREZA_GOVOR_BAREM, rijeci_u_s=MREZA_RIJECI_U_S, rupa_s=MREZA_RUPA_S,
                 jezik=True):
    """Riječi jednog dijela modela [od, do] + govor (VAD) snimke → razlog da ga prepozna whisper ili None.
    "prazno" (govor bez ijedne riječi), "malo" (< rijeci_u_s riječi u sekundi govora), "rupa" (≥ rupa_s s
    govora koji ne pokriva nijedna riječ, kao popravak rupa kod whispera), "slova"/"rijeci" (tekst na drugom
    jeziku, strani_jezik; `jezik=False` isključuje)."""
    g = govor_s_u(govor, od, do)
    govor_s = sum(b - a for a, b in g)
    if jezik and words and govor_s >= MREZA_JEZIK_BAREM:
        z = strani_jezik(words)
        if z:
            return z
    if govor_s < barem:
        return None
    if not words:
        return "prazno"
    if len(words) / govor_s < rijeci_u_s:
        return "malo"
    if sum(b - a for a, b in nadji_rupe(g, words)) >= rupa_s:
        return "rupa"
    return None


def oznaci_za_mrezu(words, dijelovi, govor, jezik=True):
    """→ [(i, razlog)] dijelova modela koje treba prepoznati whisperom."""
    kome = rijeci_po_dijelovima(words, dijelovi)
    po = {i: [] for i in range(len(dijelovi))}
    for w, i in zip(words, kome):
        if i is not None:
            po[i].append(w)
    out = []
    for i, (a, b) in enumerate(dijelovi):
        r = mreza_razlog(po[i], govor, a, b, jezik=jezik)
        if r:
            out.append((i, r))
    return out


def primijeni_mrezu(words, dijelovi, oznaceni, whisper):
    """Whisperove riječi umjesto Parakeetovih u označenim dijelovima — samo ako je whisper našao VIŠE riječi
    (na glazbi ili smijehu ni whisper ne nađe ništa, pa ostaje što je bilo). Dio na drugom jeziku
    ("slova"/"rijeci"): Parakeet je napisao riječi, ali krive — whisper vrijedi ako napiše barem pola toliko
    (manje: whisper je ispustio govor, pa je i krivi tekst bolji od rupe u videu). → (words, popis po dijelu)."""
    kome = rijeci_po_dijelovima(words, dijelovi)
    zamijeni, popis = set(), []
    for i, r in oznaceni:
        pk = sum(1 for k in kome if k == i)
        wh = whisper.get(i) or []
        if r in RAZLOZI_JEZIK:
            uzeto = bool(wh) and len(wh) >= MREZA_JEZIK_UDIO * pk
        else:
            uzeto = len(wh) > pk
        if uzeto:
            zamijeni.add(i)
        popis.append([dijelovi[i][0], dijelovi[i][1], r, pk, len(wh), uzeto])
    out = [w for w, k in zip(words, kome) if k not in zamijeni]
    for i in zamijeni:
        out += whisper[i]
    out.sort(key=lambda w: (w["s"], w["e"]))
    return out, popis


MREZA_TEKSTOVA = 60   # najviše dijelova s tekstom u obrada.mreza.tekstovi (transcript.json ostaje malen)


def tekstovi_mreze(words, dijelovi, oznaceni, whisper, najvise=MREZA_TEKSTOVA):
    """M20.1b4a: [[Parakeetov tekst, whisperov tekst], …] za označene dijelove (redom kao `popis`) — samo zapis
    za mjerenje (je li whisper u mreži bliže izgovorenom; lanac ga uspoređuje s referencom po dijelu)."""
    kome = rijeci_po_dijelovima(words, dijelovi)
    out = []
    for i, _r in oznaceni[:najvise]:
        pk = " ".join(w["w"] for w, k in zip(words, kome) if k == i)
        wh = " ".join(w["w"] for w in (whisper.get(i) or []))
        out.append([pk, wh])
    return out


def sigurnosna_mreza(a, audio, words, dijelovi, govor, niti, trajanje, ispis=print):
    """M7.5b4c3b: označeni dijelovi (oznaci_za_mrezu) → whisper (učita se samo kad ima posla). Ako se whisper
    ne može učitati (nema modela ni interneta), riječi ostaju Parakeetove uz upozorenje. → (words, info)."""
    oznaceni = oznaci_za_mrezu(words, dijelovi, govor, jezik=not getattr(a, "mreza_bez_jezika", False))
    razlozi = {}
    for _i, r in oznaceni:
        razlozi[r] = razlozi.get(r, 0) + 1
    govor_s = round(sum(b - x for i, _r in oznaceni for x, b in govor_s_u(govor, *dijelovi[i])), 1)
    info = {"dijelova": len(oznaceni), "od": len(dijelovi), "govor_s": govor_s, "razlozi": razlozi,
            "zamijenjeno": 0, "rijeci_prije": 0, "rijeci_poslije": 0, "ucitavanje_s": 0.0, "whisper_s": 0.0,
            "model": a.model, "popis": []}
    if not oznaceni:
        return words, info
    raz = ", ".join(f"{k} {v}" for k, v in sorted(razlozi.items(), key=lambda x: -x[1]))
    jezik_n = sum(1 for _i, r in oznaceni if r in RAZLOZI_JEZIK)
    sto = ("nije napisao (dovoljno) riječi" if not jezik_n else
           "ih je napisao na drugom jeziku" if jezik_n == len(oznaceni) else
           "nije napisao (dovoljno) riječi ili ih je napisao na drugom jeziku")
    ispis(f"Sigurnosna mreža: {len(oznaceni)} od {len(dijelovi)} dijelova ima govor, a Parakeet u njima {sto} "
          f"({raz}; {govor_s / 60:.1f} min govora) — prepoznajem ih whisperom {a.model}...", flush=True)
    t1 = time.perf_counter()
    try:
        model, dev = load_model(a.model, a.device, niti)
    except Exception as e:  # noqa: BLE001
        ispis(f"Upozorenje: whisper se ne može učitati ({str(e)[:160]}). Tih {len(oznaceni)} dijelova ostaje kako ih "
              f"je napisao Parakeet — provjeri transkript ili pokreni s --motor whisper.", flush=True)
        info["greska"] = str(e)[:300]
        return words, info
    info["ucitavanje_s"] = round(time.perf_counter() - t1, 1)
    _n, skupina = odaberi_nacin("serijski" if a.nacin == "serijski" else "skupno", trajanje, dev, slobodni_ram_gb())
    if a.skupina:
        skupina = max(1, a.skupina)
    if a.nacin == "serijski":
        skupina = 1
    opcije = dict(language=None if a.jezik == "auto" else a.jezik, word_timestamps=True,
                  condition_on_previous_text=False, initial_prompt=upit_glavni(a, model), beam_size=5)
    t2 = time.perf_counter()
    n_odj = len(ODJEK_ZAPIS)
    rez = whisper_za_dijelove(model, audio, [dijelovi[i] for i, _r in oznaceni], opcije, skupina)
    whisper = {i: rez[k] for k, (i, _r) in enumerate(oznaceni)}
    info["whisper_s"] = round(time.perf_counter() - t2, 1)
    zapisi_odjek(info, ODJEK_ZAPIS[n_odj:])
    novo, popis = primijeni_mrezu(words, dijelovi, oznaceni, whisper)
    # M20.1b4a: tekst oba motora za svaki označeni dio (samo zapis) — da mjerenje vidi pomaže li whisper
    info["tekstovi"] = tekstovi_mreze(words, dijelovi, oznaceni, whisper)
    info.update({"zamijenjeno": sum(1 for p in popis if p[5]), "rijeci_prije": sum(p[3] for p in popis),
                 "rijeci_poslije": sum(p[4] if p[5] else p[3] for p in popis), "popis": popis, "skupina": skupina,
                 "uredaj": dev})
    ispis(f"Sigurnosna mreža: whisper je dopunio {info['zamijenjeno']} od {len(oznaceni)} dijelova "
          f"({info['rijeci_prije']} → {info['rijeci_poslije']} riječi) za {fmt_trajanje(info['whisper_s'])}.",
          flush=True)
    # M7.5b4c3b3: whisper u mreži radi skupno, svaki dio je jedan prozor od ≤ 30 s, i zna stati usred prozora
    # (M7.1d) — rečenice iza toga nestanu (#116: 6 % rečenica sintetskog glasa). Model je već učitan, pa popravak
    # rupa kao kod samog whispera (nadji_rupe → svaka rupa ≥ 1,2 s ponovno, serijski) ide preko cijele snimke:
    # hvata i rupe iza whispera i kraće rupe u Parakeetovim dijelovima koje mreža nije označila (< 3 s).
    if not getattr(a, "bez_popravka", False):
        t3 = time.perf_counter()
        # M10.7b: kratke rupe ovdje samo uz SHOFE_KRATKE_RUPE=1 — mjerene su na whisperovim riječima, a
        # Parakeetova vremena riječi su drukčija (više kratkih „rupa" uz stvarne riječi → dvostruke riječi?)
        novo, stat = popravi_rupe(model, audio, novo, opcije_popravka(opcije), govor=govor, ispis=ispis,
                                  kratke=kratke_ukljucene(zadano=False))
        info["popravak"] = stat
        info["popravak_s"] = round(time.perf_counter() - t3, 1)
    return novo, info


def drugi_slusatelj(a, audio, trajanje, niti, ispis=print, okolina=None, ucitaj=None, prepoznaj=None):
    """M17.3b: Parakeet na istom (pripremljenom) zvuku reela nakon whispera → {"motor", "kvant", "sekundi",
    "words"} za transcript.json "drugi" ili None. plan.py iz toga označi mjesta gdje motori ne čuju isto
    (slusatelj.py). Samo whisper, snimka < 5 min, hrvatski; zadano samo kad je model Parakeeta već na disku
    (SHOFE_DRUGI_SLUSATELJ=0 isključi, =1 skine model ako treba). Greška → None (transkript ostaje whisperov)."""
    import parakeet
    import slusatelj
    da, razlog = slusatelj.treba(a.motor, trajanje, a.jezik, parakeet.model_na_disku(kvant=a.pk_kvant),
                                 onnx_asr=ima_onnx_asr(a.pk_kvant), okolina=okolina, kratko_do=PARAKEET_OD)
    if not da:
        return None
    t0 = time.perf_counter()
    try:
        govor = govor_vad(audio, najdulje_s=a.pk_dio)   # dijelovi za Parakeet (≤ --pk-dio), kao main_parakeet
        if not govor:
            return None
        mapa = parakeet.ensure_model(kvant=a.pk_kvant, ispis=ispis)
        pk_niti = niti_parakeeta(a)
        rec = (ucitaj or parakeet.ucitaj)(mapa, pk_niti, a.pk_kvant)
        words, _ = (prepoznaj or parakeet.transkribiraj)(audio, govor, pk_niti, rec=rec, najvise=a.pk_dio,
                                                        kvant=a.pk_kvant, rub=a.pk_rub, rez=a.pk_rez)
    except (Exception, SystemExit) as e:  # noqa: BLE001  (die() kod skidanja)
        ispis(f"Drugi slušatelj (Parakeet) nije uspio ({str(e)[:120] or type(e).__name__}) — transkript je "
              f"whisperov, bez oznaka [Parakeet: …].", flush=True)
        return None
    sek = round(time.perf_counter() - t0, 1)
    ispis(f"Drugi slušatelj: Parakeet ({a.pk_kvant}) na istom zvuku, {len(words)} riječi za {fmt_trajanje(sek)} — "
          f"plan.py označi gdje je čuo drukčije (SHOFE_DRUGI_SLUSATELJ=0 isključi).", flush=True)
    return {"motor": "parakeet", "kvant": a.pk_kvant, "sekundi": sek,
            "words": [{"w": w["w"], "s": w["s"], "e": w["e"], **({"p": w["p"]} if "p" in w else {})}
                      for w in words]}


def _izrezi_zvuk(src, a, b, dst):
    """Raspon [a, b] s izvorne snimke → mono 16 kHz WAV (ulaz za ucitaj_za_prepoznavanje kao kod reela)."""
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{a:.3f}",
                        "-t", f"{max(0.05, b - a):.3f}", "-i", str(src), "-map", "0:a:0", "-ac", "1",
                        "-ar", str(SAMPLE_RATE), str(dst)], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-200:] or "ffmpeg")


def whisper_rasponi(src, rasponi, model_ime=None, jezik="hr", device="auto", prompt=None, ispis=print,
                    ucitaj_model=None, obradi=None):
    """M24.2: whisper (put reela: priprema zvuka i put u buci, VAD, popravak rupa, skriveni govor, izmišljotine
    M10.8, imena iz rječnika, ocisti_bez_trajanja; bez drugog slušatelja) samo na rasponima [(od, do)] duge snimke.
    Model se učita JEDNOM za sve raspone. → [{"od", "do", "sekundi", "words" (vrijeme snimke), "obrada"}] istim
    redom; raspon koji ne uspije ima "greska" i prazne riječi. Model se ne može učitati → RuntimeError."""
    import tempfile
    from types import SimpleNamespace
    a = SimpleNamespace(motor="whisper", model=model_ime or ZADANI_MODEL, jezik=jezik, device=device, prompt=prompt,
                        bez_pripreme=False, bez_rjecnika=False)
    if ucitaj_model is None:
        cpu = procesor.podaci()
        procesor.postavi("auto", cpu)        # prije prvog uvoza ctranslate2 (kao main)
    niti = broj_niti()
    t0 = time.perf_counter()
    try:
        model, dev = (ucitaj_model or load_model)(a.model, device, niti)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"whisper {a.model} se ne može učitati: {str(e)[:200]}") from e
    ucitavanje = round(time.perf_counter() - t0, 1)
    ispis(f"Whisper {a.model} učitan ({ucitavanje:.0f} s) — sluša {len(rasponi)} "
          f"{'raspon' if len(rasponi) == 1 else 'raspona'}.", flush=True)
    upit = upit_glavni(a, model)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, (od, do) in enumerate(rasponi):
            t1 = time.perf_counter()
            zapis = {"od": round(float(od), 3), "do": round(float(do), 3), "words": []}
            try:
                wav = Path(tmp) / f"raspon_{k:02d}.wav"
                _izrezi_zvuk(src, float(od), float(do), wav)
                audio, priprema = ucitaj_za_prepoznavanje(a, wav)
                opcije = dict(language=None if jezik == "auto" else jezik, word_timestamps=True,
                              vad_filter=vad_ukljucen(),
                              vad_parameters={"min_silence_duration_ms": 300, **vad_prag_opcije()},
                              condition_on_previous_text=False, initial_prompt=upit, beam_size=5)
                govor = govor_vad(audio)
                words, *_ = (obradi or obradi_dio)(model, audio, "serijski", 1, opcije, None, 0.0, govor, True,
                                                   True)
                ob = {"motor": "whisper", "model": a.model, "uredaj": dev}
                if upit_nacin() != "svi":
                    words, ob["rjecnik"] = imena_iz_rjecnika(a, words)
                words = ocisti_bez_trajanja(words, ob, ispis=ispis)
                if priprema and priprema.get("u_buci"):
                    ob["u_buci"] = {k2: v for k2, v in priprema["u_buci"].items() if k2 in ("model", "mijes", "ulaz")}
                zapis["words"] = [{"w": w["w"], "s": round(w["s"] + od, 3), "e": round(w["e"] + od, 3),
                                   **({"p": w["p"]} if "p" in w else {})} for w in words]
                zapis["obrada"] = ob
            except Exception as e:  # noqa: BLE001  (jedan raspon ne smije srušiti ostale)
                zapis["greska"] = str(e)[:200] or type(e).__name__
            zapis["sekundi"] = round(time.perf_counter() - t1, 1)
            out.append(zapis)
    if ucitaj_model is None:
        vrati_vad()
    return out


def rupe_drugog_slusatelja(words, drugi, obrada, ispis=print, okolina=None):
    """M20.3a: stanke whispera (≥ 1 s) u kojima je drugi slušatelj čuo barem 2 riječi → te riječi uđu u transkript
    ("izvor": "parakeet"); zapis u `obrada.drugi_rupe`. U buci auta whisper tako ispusti ponovni početak, a VAD
    na očišćenom zvuku tamo ne vidi dovoljno govora za popravak rupa. SHOFE_DRUGI_RUPE=0 isključi."""
    import slusatelj
    v = (os.environ.get("SHOFE_DRUGI_RUPE", "") if okolina is None else okolina).strip().lower()
    if v in ("0", "ne"):
        return words
    nove, zapis = slusatelj.popuni_rupe(words, drugi.get("words") or [])
    if zapis["rupa"] or zapis.get("nesigurno"):
        obrada["drugi_rupe"] = zapis
    if zapis["rupa"]:
        primjeri = "; ".join(f"{fmt_time(x['od'])} „{x['tekst'][:40]}”" for x in zapis["popis"][:3])
        ispis(f"Drugi slušatelj: +{zapis['rijeci']} riječi iz stanki whispera (stanki: {zapis['rupa']}; {primjeri}) — "
              f"whisper ih nije zapisao, a bez riječi bi se izrezale kao stanka (SHOFE_DRUGI_RUPE=0 isključi).",
              flush=True)
    if zapis.get("nesigurno"):
        # M22.3b: glazba s radija u stanci — Parakeet „čuje” riječi, ali nesigurno → stanka ostaje stanka
        primjeri = "; ".join(f"{fmt_time(x['od'])} „{x['tekst'][:30]}” ({x['p']:.2f})" for x in zapis["nesigurno"][:3])
        ispis(f"Drugi slušatelj: {len(zapis['nesigurno'])} stanki whispera s nesigurnim riječima ostaje bez riječi "
              f"({primjeri}) — najsigurnija riječ ispod {slusatelj.RUPA_P:g}, najčešće glazba ili buka, ne govor.",
              flush=True)
    return nove


def petlje_drugog_slusatelja(words, drugi, obrada, ispis=print, okolina=None):
    """M21.3: whisperova petlja („Hvala i Hvala i Hvala i …”) preko govora koji je drugi slušatelj čuo drukčije →
    whisperove riječi petlje zamijene se njegovima ("izvor": "parakeet"); zapis u `obrada.drugi_petlje`. U buci
    auta whisper tako zna „prepisati” ponovni početak, pa plan.py ne vidi ponavljanje, a petlja ide u titl.
    SHOFE_DRUGI_PETLJE=0 isključi."""
    import slusatelj
    v = (os.environ.get("SHOFE_DRUGI_PETLJE", "") if okolina is None else okolina).strip().lower()
    if v in ("0", "ne"):
        return words
    nove, zapis = slusatelj.zamijeni_petlje(words, drugi.get("words") or [])
    if zapis["petlji"]:
        obrada["drugi_petlje"] = zapis
        primjeri = "; ".join(f"{fmt_time(x['od'])} „{x['whisper'][:30]}” → „{x['drugi'][:30]}”"
                             for x in zapis["popis"][:3])
        ispis(f"Drugi slušatelj: {zapis['petlji']} whisperova petlja zamijenjena njegovim riječima ({primjeri}) "
              f"(SHOFE_DRUGI_PETLJE=0 isključi).", flush=True)
    return nove


def izmisljotine_drugog_slusatelja(words, drugi, obrada, ispis=print, okolina=None):
    """M22.1: whisperova YouTube izmišljotina („kanal i Hvala što pratite”, „što pratite kanal.”) preko govora koji
    je drugi slušatelj čuo (a nijednu takvu frazu) → whisperove riječi zamijene se njegovima ("izvor": "parakeet");
    zapis u `obrada.drugi_izmisljotine`. M10.8 (popravi_izmisljotine) radi prije drugog slušatelja i ostaje za
    snimke bez njega. SHOFE_DRUGI_IZMISLJOTINE=0 isključi."""
    import slusatelj
    v = (os.environ.get("SHOFE_DRUGI_IZMISLJOTINE", "") if okolina is None else okolina).strip().lower()
    if v in ("0", "ne"):
        return words
    nove, zapis = slusatelj.zamijeni_izmisljotine(words, drugi.get("words") or [])
    if zapis["izmisljotina"]:
        obrada["drugi_izmisljotine"] = zapis
        primjeri = "; ".join(f"{fmt_time(x['od'])} „{x['whisper'][:30]}” → „{x['drugi'][:30]}”"
                             for x in zapis["popis"][:3])
        ispis(f"Drugi slušatelj: {zapis['izmisljotina']} whisperova izmišljotina s YouTube titlova zamijenjena "
              f"njegovim riječima ({primjeri}) (SHOFE_DRUGI_IZMISLJOTINE=0 isključi).", flush=True)
    return nove


def main_parakeet(a, proj, src):
    """Transkripcija Parakeetom (parakeet.py): VAD → dijelovi ≤ 30 s → riječi; isti transcript.json kao whisper.
    Duga snimka (> 7,5 min) ide u ~5-min dijelovima koji se spremaju usput, pa prekinuta transkripcija
    nastavlja gdje je stala (kao whisper, M7.2 → M7.5b4c1)."""
    import parakeet
    try:
        import faster_whisper  # noqa: F401  (VAD)
    except ImportError:
        die("faster-whisper nije instaliran (treba za VAD). Pokreni: python doctor.py --popravi")
    provjeri_onnx_asr(a.pk_kvant)
    cpu = procesor.podaci()
    t0 = time.time()
    mapa_modela = parakeet.ensure_model(kvant=a.pk_kvant)
    audio, priprema = ucitaj_za_prepoznavanje(a, src)
    trajanje = len(audio) / SAMPLE_RATE
    niti = a.niti if a.niti and a.niti > 0 else broj_niti()      # whisper u sigurnosnoj mreži
    pk_niti = niti_parakeeta(a)                                     # M20.1c2
    if a.jezik not in ("hr", "auto"):
        print(f"Napomena: Parakeet ne prima jezik (--jezik {a.jezik} se ne koristi) — sam ga prepozna.")
    duga = trajanje >= DUGA_OD
    mapa = proj / NASTAVAK_MAPA
    if a.ispocetka and mapa.exists():
        shutil.rmtree(mapa, ignore_errors=True)
        print("Spremljeni dijelovi obrisani (--ispocetka).")
    vad = lambda: govor_vad(audio, najdulje_s=a.pk_dio)  # noqa: E731
    gotovi = {}
    if trajanje > DIO_CILJ * 1.5:
        otisak = otisak_posla(src, parakeet.ime_modela(a.pk_kvant), None, None, False, trajanje,
                              dodatno={**postavke_parakeeta(a), **promjena_pripreme(priprema)})
        dijelovi, govor, gotovi, vad_sekundi, razlog = pripremi_nastavak(mapa, otisak, trajanje, vad)
        if razlog == "drugi":
            print("Spremljeni dijelovi prekinute transkripcije su od druge snimke ili postavki "
                  "(motor, model, priprema dijelova) — krećem ispočetka.")
    else:
        tv = time.perf_counter()
        govor = vad()
        vad_sekundi = time.perf_counter() - tv
        dijelovi = [(0.0, trajanje)]
    n = len(dijelovi)
    print(f"Motor {parakeet.IME} ({a.pk_kvant}, pokus). Snimka {fmt_time(trajanje)[:-3]} · procesor "
          f"{cpu.get('naziv') or '?'}, {pk_niti} niti · govor {sum(b - x for x, b in govor) / 60:.1f} min.", flush=True)
    javi_pocetak(dijelovi, gotovi, trajanje)
    pocetak = sum(dijelovi[i][1] - dijelovi[i][0] for i in gotovi)
    tijek = Tijek(trajanje, pocetak=pocetak) if duga else None
    rezultati, rec, ucitavanje_s = dict(gotovi), None, 0.0
    try:
        for i, (od, do) in enumerate(dijelovi):
            if i in rezultati:
                continue
            if rec is None:            # model se učita tek kad ima posla (sve spremljeno → bez učitavanja)
                t1 = time.perf_counter()
                rec = parakeet.ucitaj(mapa_modela, pk_niti, a.pk_kvant, **brzina_parakeeta(a))
                ucitavanje_s = round(time.perf_counter() - t1, 1)
            t1 = time.perf_counter()
            isj = audio[int(round(od * SAMPLE_RATE)):int(round(do * SAMPLE_RATE))] if n > 1 else audio
            words, info = parakeet.transkribiraj(isj, govor_u_dijelu(govor, od, do), pk_niti, rec=rec, tijek=tijek,
                                                 pomak=od, najvise=a.pk_dio, izjednaci=not a.pk_bez_glasnoce,
                                                 kvant=a.pk_kvant, rub=a.pk_rub, rez=a.pk_rez)
            dio = {"od": od, "do": do, "words": words, "dijelovi_modela": info["dijelovi"],
                   "prepoznavanje_s": info["prepoznavanje_s"], "sekundi": round(time.perf_counter() - t1, 2)}
            rezultati[i] = dio
            if n > 1:
                spremi_atomski(mapa / f"dio_{i:03d}.json", dio)
            if tijek:
                tijek.javi(do)
    except KeyboardInterrupt:
        if n > 1:
            print(f"\nPrekinuto. Spremljeno {len(rezultati)} od {n} dijelova — ista naredba nastavlja odande "
                  f"(--ispocetka = sve ponovno).", flush=True)
            sys.exit(130)
        raise
    if tijek:
        tijek.javi(trajanje)
    redom = [rezultati[i] for i in range(n)]
    words = sorted((w for d in redom for w in d["words"]), key=lambda w: (w["s"], w["e"]))
    dijelovi_modela = [x for d in redom for x in d["dijelovi_modela"]]
    mr = None
    pk_mjere = parakeet.mjere(rec) if rec is not None else None   # M20.1c1: značajke / koder / dekoder
    if not a.bez_mreze and govor:
        rec = None                 # Parakeet (~2,8 GB) se pusti prije whispera: oba odjednom bi prešla 4 GB
        import gc
        gc.collect()
        try:
            words, mr = sigurnosna_mreza(a, audio, words, [(d[0], d[1]) for d in dijelovi_modela], govor, niti,
                                         trajanje)
        except KeyboardInterrupt:
            if n > 1:
                print(f"\nPrekinuto u sigurnosnoj mreži. Svih {n} dijelova Parakeeta je spremljeno — ista naredba "
                      f"nastavlja (ponovi se samo whisper na sumnjivim dijelovima).", flush=True)
                sys.exit(130)
            raise
    words, rj = imena_iz_rjecnika(a, words)
    sekundi = vad_sekundi + sum(d["prepoznavanje_s"] for d in redom)
    if mr:
        sekundi += mr["ucitavanje_s"] + mr["whisper_s"] + mr.get("popravak_s", 0.0)
    brzina = trajanje / sekundi if sekundi > 0 else None
    obrada = {"motor": "parakeet", "nacin": "skupno", "skupina": parakeet.SKUPINA, "uredaj": "cpu", "niti": pk_niti,
              "trajanje_snimke": round(trajanje, 1), "sekundi": round(sekundi, 1),
              "brzina": round(brzina, 2) if brzina else None, "popravak": (mr or {}).get("popravak"), "dijelova": n,
              "nastavljeno": len(gotovi),
              "dijelova_modela": len(dijelovi_modela), "ucitavanje_s": ucitavanje_s,
              "dio_najvise": a.pk_dio, "izjednacena_glasnoca": not a.pk_bez_glasnoce, "kvantizacija": a.pk_kvant,
              "rub_s": a.pk_rub, "rez": a.pk_rez, "rjecnik": rj, "mreza": mr,
              "dijelovi_modela_popis": dijelovi_modela, "izbor": getattr(a, "izbor_motora", None),
              "procesor": {"naziv": cpu.get("naziv"), "proizvodjac": cpu.get("proizvodjac")}}
    obrada["priprema_zvuka"] = priprema
    obrada["vad_s"] = round(vad_sekundi, 1)          # M20.1a: faze transkripcije u lancu
    obrada["parakeet_s"] = round(sum(d["prepoznavanje_s"] for d in redom), 1)
    obrada["parakeet_faze"] = pk_mjere
    zapisi_mjerno(obrada, govor)
    words = ocisti_bez_trajanja(words, obrada)
    obrada["ukupno_s"] = round(od_pocetka(), 1)   # M18.1c: cijeli korak (modeli, zvuk) za plan.py
    zapisi_kratke(obrada, ukljuceno=kratke_ukljucene(zadano=False) and bool((mr or {}).get("popravak")))
    model_ime = parakeet.ime_modela(a.pk_kvant)
    if mr and (mr["zamijenjeno"] or (mr.get("popravak") or {}).get("rijeci")):
        model_ime += f"+{a.model}"
    save_json(proj / "transcript.json", {"language": a.jezik if a.jezik != "auto" else None,
                                         "model": model_ime, "words": words, "obrada": obrada})
    if mapa.exists():
        shutil.rmtree(mapa, ignore_errors=True)
    brz = f", {brzina:.1f}× brže od stvarnog vremena" if brzina else ""
    nast = f"; {len(gotovi)} od {n} dijelova iz prekinutog pokretanja" if gotovi else ""
    mre = f"; whisper dopunio {mr['zamijenjeno']} od {mr['od']} dijelova" if mr and mr["zamijenjeno"] else ""
    print(f"\n{len(words)} riječi za {fmt_trajanje(time.time() - t0)} (transkripcija {fmt_trajanje(sekundi)}{brz}"
          f"{nast}{mre}) → {proj / 'transcript.json'}")
    if brzina and duga:
        print(f"Procjena za epizodu od 60 min na ovom računalu: transkripcija ~{fmt_trajanje(3600 / brzina)}.")
    print(f"Sljedeće: python plan.py {proj}")


PROZOR_NAJVISE = 29.5   # s; whisperov prozor je 30 s (3000 okvira)


def prozori_do_30(dijelovi, najvise=PROZOR_NAJVISE):
    """0.99.54: skupna obrada s clip_timestamps zahtijeva prozore ≤ 30 s — dio dulji od toga (Parakeetov dio s rubom,
    31 s) srušio je poravnanje riječi („Invalid num_frames value (3100): expected at most 3000”) i cijelu
    transkripciju. Dulji dio → jednaki komadi ≤ `najvise` s (riječi se dijelu vrate po sredini, kao i prije)."""
    out = []
    for a, b in dijelovi:
        a, b = float(a), float(b)
        k = max(1, math.ceil((b - a) / najvise - 1e-9))
        d = (b - a) / k
        out += [(round(a + i * d, 3), round(a + (i + 1) * d, 3) if i < k - 1 else b) for i in range(k)]
    return out


def whisper_za_dijelove(model, audio, dijelovi, opcije, skupina):
    """Whisper (jezik i rječnik iz `opcije`) samo na zadanim dijelovima [(od, do)] → {i: riječi} (dio dulji od 30 s
    ide u prozorima ≤ 29,5 s: `prozori_do_30`).
    Skupno (BatchedInferencePipeline s clip_timestamps: svaki dio je svoj prozor) po `skupina`; dio bez ijedne
    riječi još jednom serijski (skupno zna rano stati, M7.1d), a ako ni tada nema riječi, dio ostaje prazan
    (whisper ga smatra tišinom ili glazbom)."""
    from faster_whisper import BatchedInferencePipeline
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters", "condition_on_previous_text")}
    rez = {i: [] for i in range(len(dijelovi))}
    if not dijelovi:
        return rez
    segs, _ = BatchedInferencePipeline(model=model).transcribe(
        audio, batch_size=max(1, skupina), vad_filter=False,
        clip_timestamps=[{"start": a, "end": b} for a, b in prozori_do_30(dijelovi)], **opc)
    for sg in segs:
        for w in sg.words or []:
            txt = w.word.strip()
            if not txt:
                continue
            sred = (w.start + w.end) / 2
            i = next((k for k, (a, b) in enumerate(dijelovi) if a - 0.05 <= sred <= b + 0.05), None)
            if i is not None:
                rez[i].append({"w": txt, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 2)})
    for i, (a, b) in enumerate(dijelovi):
        if rez[i]:
            continue
        isj = audio[int(round(a * SAMPLE_RATE)):int(round(b * SAMPLE_RATE))]
        segs, _ = model.transcribe(isj, vad_filter=False, **{k: v for k, v in opcije.items()
                                                              if k not in ("vad_filter", "vad_parameters")})
        for sg in segs:
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            for w in sg.words or []:
                txt = w.word.strip()
                if txt:
                    rez[i].append({"w": txt, "s": round(w.start + a, 3), "e": round(w.end + a, 3),
                                   "p": round(w.probability, 2)})
    if odjek_ukljucen():   # M16.2d: kratki nejasni dijelovi s upitom — upravo tu whisper zna ponoviti upit
        for i in rez:
            if rez[i]:
                rez[i], _ = popravi_odjek_upita(model, audio, rez[i], opcije)
    return rez


def spoji_hibrid(po_dijelu, razlozi, whisper):
    """Konačne riječi: Parakeet za dobre dijelove, whisper za dijelove s razlogom. → (words, {razlog: broj})."""
    words, broj = [], {}
    for i, ((_od, _do), ws) in enumerate(po_dijelu):
        r = razlozi[i]
        if r is None:
            words += ws
        else:
            broj[r] = broj.get(r, 0) + 1
            words += whisper.get(i, [])
    words.sort(key=lambda w: (w["s"], w["e"]))
    return words, broj


def main_hibrid(a, proj, src):
    """M7.5b: Parakeet na cijeloj snimci, dijelovi koji ne izgledaju hrvatski → whisper s jezikom hr."""
    import parakeet
    cpu = procesor.podaci()
    biblioteka, bib_razlog = procesor.postavi(a.biblioteka, cpu)
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        die("faster-whisper nije instaliran. Pokreni: python doctor.py --popravi")
    provjeri_onnx_asr(a.pk_kvant)
    t0 = time.time()
    mapa = parakeet.ensure_model(kvant=a.pk_kvant)
    audio, priprema = ucitaj_za_prepoznavanje(a, src)
    trajanje = len(audio) / SAMPLE_RATE
    niti = a.niti if a.niti and a.niti > 0 else broj_niti()
    duga = trajanje >= DUGA_OD
    tv = time.perf_counter()
    govor = govor_vad(audio, najdulje_s=a.pk_dio)
    vad_sekundi = time.perf_counter() - tv
    print(f"Hibrid (pokus): {parakeet.IME} ({a.pk_kvant}) + whisper {a.model} za dijelove koji ne izgledaju hrvatski. Snimka "
          f"{fmt_time(trajanje)[:-3]} · procesor {cpu.get('naziv') or '?'}, {niti} niti · "
          f"govor {sum(b - x for x, b in govor) / 60:.1f} min.", flush=True)
    tijek = Tijek(trajanje) if duga else None
    po_dijelu, info = parakeet.transkribiraj(audio, govor, niti, mapa=mapa, tijek=tijek, najvise=a.pk_dio,
                                             izjednaci=not a.pk_bez_glasnoce, po_dijelovima=True,
                                             kvant=a.pk_kvant, rub=a.pk_rub, rez=a.pk_rez)
    razlozi = [d[2] for d in info["dijelovi"]]
    za_whisper = [i for i, r in enumerate(razlozi) if r is not None]
    sek_w = sum(po_dijelu[i][0][1] - po_dijelu[i][0][0] for i in za_whisper)
    print(f"Parakeet: {len(po_dijelu)} dijelova za {fmt_trajanje(info['prepoznavanje_s'])}; whisperu ide "
          f"{len(za_whisper)} ({sek_w / 60:.1f} min govora).", flush=True)
    whisper, w_info = {}, {"ucitavanje_s": 0.0, "sekundi": 0.0, "skupina": None}
    if za_whisper:
        t1 = time.perf_counter()
        try:
            model, dev = load_model(a.model, a.device, niti)
        except modeli.Greska as e:
            die(str(e))
        w_info["ucitavanje_s"] = round(time.perf_counter() - t1, 1)
        _n, skupina = odaberi_nacin("serijski" if a.nacin == "serijski" else "skupno", trajanje, dev,
                                    slobodni_ram_gb())
        if a.skupina:
            skupina = max(1, a.skupina)
        if a.nacin == "serijski":
            skupina = 1
        opcije = dict(language=None if a.jezik == "auto" else a.jezik, word_timestamps=True,
                      condition_on_previous_text=False, initial_prompt=upit_glavni(a, model),
                      beam_size=5)
        t2 = time.perf_counter()
        dijelovi_w = [po_dijelu[i][0] for i in za_whisper]
        rez = whisper_za_dijelove(model, audio, dijelovi_w, opcije, skupina)
        whisper = {i: rez[k] for k, i in enumerate(za_whisper)}
        w_info.update({"sekundi": round(time.perf_counter() - t2, 1), "skupina": skupina, "uredaj": dev})
    words, broj = spoji_hibrid(po_dijelu, razlozi, whisper)
    words, rj = imena_iz_rjecnika(a, words)
    if tijek:
        tijek.javi(trajanje)
    sekundi = vad_sekundi + info["prepoznavanje_s"] + w_info["ucitavanje_s"] + w_info["sekundi"]
    brzina = trajanje / sekundi if sekundi > 0 else None
    obrada = {"motor": "hibrid", "nacin": "skupno", "skupina": w_info["skupina"], "uredaj": "cpu", "niti": niti,
              "trajanje_snimke": round(trajanje, 1), "sekundi": round(sekundi, 1),
              "brzina": round(brzina, 2) if brzina else None, "popravak": None, "dijelova": 1, "nastavljeno": 0,
              "dijelova_modela": info["dijelova_modela"], "ucitavanje_s": info["ucitavanje_s"],
              "dio_najvise": a.pk_dio, "izjednacena_glasnoca": not a.pk_bez_glasnoce, "kvantizacija": a.pk_kvant,
              "rub_s": a.pk_rub, "rez": a.pk_rez, "rjecnik": rj,
              "dijelovi_modela_popis": info["dijelovi"],
              "hibrid": {"dijelova": len(po_dijelu), "whisperu": len(za_whisper), "whisperu_s": round(sek_w, 1),
                         "govor_s": info["govor_s"], "razlozi": broj, "parakeet_s": info["prepoznavanje_s"],
                         "whisper_s": w_info["sekundi"], "whisper_ucitavanje_s": w_info["ucitavanje_s"],
                         "model": a.model},
              "biblioteka": biblioteka, "biblioteka_razlog": bib_razlog,
              "procesor": {"naziv": cpu.get("naziv"), "proizvodjac": cpu.get("proizvodjac")},
              "priprema_zvuka": priprema}
    words = ocisti_bez_trajanja(words, obrada)
    obrada["ukupno_s"] = round(od_pocetka(), 1)   # M18.1c
    save_json(proj / "transcript.json", {"language": a.jezik if a.jezik != "auto" else None,
                                         "model": f"{parakeet.ime_modela(a.pk_kvant)}+{a.model}", "words": words, "obrada": obrada})
    brz = f", {brzina:.1f}× brže od stvarnog vremena" if brzina else ""
    raz = ", ".join(f"{k} {v}" for k, v in sorted(broj.items(), key=lambda x: -x[1]))
    print(f"\n{len(words)} riječi za {fmt_trajanje(time.time() - t0)} (transkripcija {fmt_trajanje(sekundi)}{brz};"
          f" whisper {len(za_whisper)} od {len(po_dijelu)} dijelova{': ' + raz if raz else ''})"
          f" → {proj / 'transcript.json'}")
    if brzina and duga:
        print(f"Procjena za epizodu od 60 min na ovom računalu: transkripcija ~{fmt_trajanje(3600 / brzina)}.")
    print(f"Sljedeće: python plan.py {proj}")


RAZLOZI_MOTORA = {
    "duga": "snimka od {od} min naviše na procesoru — Parakeet je ~3× brži, a točnost ista (ODLUKE.md)",
    "kratka": "snimka kraća od {od} min (reel) — whisper",
    "jezik": "jezik {jezik} — Parakeet se zadano koristi samo za hrvatski",
    "model": "zadan je whisper model (--model {model})",
    "nvidia": "NVIDIA grafička — whisper je na njoj dovoljno brz",
    "onnx-asr": "nedostaje onnx-asr (Parakeet) — whisper; za ~3× bržu transkripciju epizode: python doctor.py --popravi",
    "model-parakeeta": "Parakeet se ne može pripremiti ({greska}) — whisper",
    "okolina": "SHOFE_MOTOR={motor}",
}


def odaberi_motor(trajanje, jezik="hr", model_zadan=False, cuda=False, onnx_asr=True, okolina=None):
    """`--motor auto` (M7.5b4c3c2) → (motor, razlog). Parakeet fp32 + sigurnosna mreža za dugu hrvatsku snimku
    na procesoru (lanac 60 min, pravi govor: ~3× brži, WER +0,9 boda, sve provjere iste), inače whisper.
    `okolina` = SHOFE_MOTOR (stalni izbor korisnika ili testova) ima prednost."""
    okolina = (okolina or "").strip().lower()
    if okolina in MOTORI and okolina != "auto":
        return okolina, "okolina"
    if model_zadan:
        return "whisper", "model"
    if trajanje < PARAKEET_OD:
        return "whisper", "kratka"
    if (jezik or "").lower() not in JEZICI_AUTO_PARAKEET:
        return "whisper", "jezik"
    if cuda:
        return "whisper", "nvidia"
    if not onnx_asr:
        return "whisper", "onnx-asr"
    return "parakeet", "duga"


def opis_razloga(razlog, a, motor, greska=""):
    return RAZLOZI_MOTORA.get(razlog, razlog).format(od=int(PARAKEET_OD // 60), jezik=a.jezik, model=a.model,
                                                     greska=greska, motor=motor)


def trajanje_snimke(src):
    """Trajanje zvuka u sekundama (ffprobe), bez dekodiranja; None ako se ne može pročitati."""
    try:
        info = probe(src)
    except (Exception, SystemExit):  # noqa: BLE001  (die() iz run)
        return None
    for st in info.get("streams", []):
        if st.get("codec_type") == "audio" and st.get("duration") not in (None, "N/A"):
            return float(st["duration"])
    try:
        return float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


def ima_cuda(device):
    if device == "cuda":
        return True
    if device != "auto":
        return False
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def ima_onnx_asr(kvant):
    if kvant != "fp32":
        return True
    try:
        import onnx_asr  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def razrijesi_motor(a, src):
    """Postavi a.motor (auto → whisper/parakeet), a.model i a.izbor_motora (za transcript.json → obrada.izbor)."""
    model_zadan = a.model is not None
    a.model = a.model or ZADANI_MODEL
    if a.motor != "auto":
        a.izbor_motora = None
        return
    trajanje = trajanje_snimke(src) or 0.0
    okolina = os.environ.get("SHOFE_MOTOR")
    kratko = model_zadan or trajanje < PARAKEET_OD or (a.jezik or "").lower() not in JEZICI_AUTO_PARAKEET
    motor, razlog = odaberi_motor(trajanje, a.jezik, model_zadan,
                                  cuda=False if kratko else ima_cuda(a.device),
                                  onnx_asr=True if kratko else ima_onnx_asr(a.pk_kvant), okolina=okolina)
    greska = ""
    if motor == "parakeet" and razlog == "duga":
        # model se priprema ovdje (prvi put skida ~2,6 GB): ako ne ide (nema interneta ni diska), epizoda ide
        # whisperom umjesto da transkripcija stane
        import parakeet
        try:
            parakeet.ensure_model(kvant=a.pk_kvant)
        except SystemExit:      # die(): poruka je već ispisana
            greska = "vidi poruku iznad"
            motor, razlog = "whisper", "model-parakeeta"
        except Exception as e:  # noqa: BLE001
            greska = str(e)[:200]
            motor, razlog = "whisper", "model-parakeeta"
    a.motor = motor
    a.izbor_motora = {"zadano": "auto", "motor": motor, "razlog": razlog}
    ime = {"whisper": f"whisper {a.model}", "parakeet": f"Parakeet TDT 0.6B v3 ({a.pk_kvant})"}.get(motor, motor)
    if motor == "parakeet" or razlog in ("onnx-asr", "model-parakeeta"):
        drugi = " (whisper: --motor whisper)" if motor == "parakeet" else ""
        print(f"Motor: {ime} — {opis_razloga(razlog, a, motor, greska)}.{drugi}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("--model", default=None, help="whisper model: large-v3-turbo (zadano) | large-v3 | medium | small "
                         "(zadan model = whisper i za dugu snimku)")
    ap.add_argument("--jezik", default="hr", help="hr | sr | bs | en ... ili auto")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--prompt", default=None, help="imena i pojmovi za bolji pravopis, odvojeni zarezom (inače rječnik: rjecnik.txt + naučeno); "
                         "whisper ih dobije kao upit, Parakeet ih popravi u transkriptu")
    ap.add_argument("--nacin", default="auto", choices=NACINI,
                    help="auto (skupno za snimke ≥ 5 min) | serijski (najmanje RAM-a) | skupno")
    ap.add_argument("--skupina", type=int, default=None, help="koliko dijelova odjednom u skupnom načinu (zadano po RAM-u)")
    ap.add_argument("--niti", type=int, default=None, help="niti procesora (zadano: fizičke jezgre, barem 4)")
    ap.add_argument("--biblioteka", default="auto", choices=procesor.IZBORI,
                    help="množenje matrica na procesoru: auto (izmjereno brže / zadano) | mkl | onednn")
    ap.add_argument("--bez-popravka", action="store_true",
                    help="ne transkribiraj ponovno dijelove govora koje je whisper preskočio")
    ap.add_argument("--motor", default="auto", choices=MOTORI,
                    help="auto (zadano: Parakeet za hrvatsku snimku ≥ 5 min na procesoru, inače whisper; SHOFE_MOTOR "
                         "nadjača) | whisper | parakeet (brži na procesoru, imena iz rječnika nakon transkripcije, "
                         "sigurnosna mreža whisperom) | hibrid (pokus; vidi ODLUKE.md)")
    ap.add_argument("--pk-dio", type=float, default=30.0,
                    help="Parakeet/hibrid: najdulji dio za model u sekundama (pokus, zadano 30)")
    ap.add_argument("--pk-kvant", default="fp32", choices=("fp32", "int8"),
                    help="Parakeet/hibrid: fp32 (zadano: točniji, ~2,6 GB modela, onnx-asr) | int8 (brži, "
                         "manje RAM-a, ~6 bodova WER-a lošiji; sherpa-onnx)")
    ap.add_argument("--pk-rub", type=float, default=0.15,
                    help="Parakeet/hibrid: sekundi zvuka prije i poslije govora u svakom dijelu (pokus, zadano 0,15)")
    ap.add_argument("--pk-rez", default="tisina", choices=("pohlepno", "tisina"),
                    help="Parakeet/hibrid: gdje rezati dulji govor u dijelove — tisina (zadano: u najdulju stanku u "
                         "drugoj polovici dijela) | pohlepno (kad sljedeći komad ne stane) (pokus)")
    ap.add_argument("--pk-bez-glasnoce", action="store_true",
                    help="Parakeet/hibrid: ne izjednačuj glasnoću dijela (pokus)")
    ap.add_argument("--pk-dek-niti", type=int, default=None,
                    help="Parakeet fp32: niti za mali dekoder (zadano kao koder; mjerenje brzine, tekst isti)")
    ap.add_argument("--pk-cjevovod", default=None, choices=("da", "ne"),
                    help="Parakeet fp32: koder sljedećeg dijela radi dok se ovaj dekodira (mjerenje brzine, "
                         "tekst isti)")
    ap.add_argument("--bez-rjecnika", action="store_true",
                    help="Parakeet/hibrid: ne popravljaj imena iz rječnika nakon transkripcije")
    ap.add_argument("--bez-mreze", action="store_true",
                    help="Parakeet: bez sigurnosne mreže (dijelove s govorom, a bez riječi, ne prepoznaje whisper)")
    ap.add_argument("--mreza-bez-jezika", action="store_true",
                    help="Parakeet: sigurnosna mreža samo za ispuštene riječi, ne i za tekst na drugom jeziku (mjerenje)")
    ap.add_argument("--bez-pripreme", action="store_true",
                    help="bez pripreme zvuka (filtar niskih kod buke auta, pojačanje tihe snimke) — staro, za usporedbu")
    ap.add_argument("--bez-skrivenog", action="store_true",
                    help="ne provjeravaj skriveni govor u predugim riječima (M10.1b) — staro, za usporedbu")
    ap.add_argument("--ispocetka", action="store_true",
                    help="zaboravi spremljene dijelove prekinute transkripcije i kreni od početka")
    a = ap.parse_args()

    proj = Path(a.projekt)
    src = proj / "source.mp4"
    if not src.exists():
        die(f"nema {src}. Prvo pokreni prepare.py")
    razrijesi_motor(a, src)
    if a.motor == "parakeet":
        return main_parakeet(a, proj, src)
    if a.motor == "hibrid":
        return main_hibrid(a, proj, src)
    # prije prvog uvoza ctranslate2 (CT2_USE_MKL se čita samo pri učitavanju)
    cpu = procesor.podaci()
    biblioteka, bib_razlog = procesor.postavi(a.biblioteka, cpu)
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        die("faster-whisper nije instaliran. Pokreni: python doctor.py --popravi")

    t0 = time.time()
    audio, priprema = ucitaj_za_prepoznavanje(a, src)
    trajanje = len(audio) / SAMPLE_RATE
    niti = a.niti if a.niti and a.niti > 0 else broj_niti()
    try:
        model, dev = load_model(a.model, a.device, niti)
    except modeli.Greska as e:
        die(str(e))
    ram = slobodni_ram_gb()
    nacin, skupina = odaberi_nacin(a.nacin, trajanje, dev, ram)
    if nacin == "skupno" and a.skupina:
        skupina = max(1, a.skupina)
    if not vad_ukljucen():          # M19.2b1: skupna obrada bez VAD-a traži clip_timestamps → serijski
        nacin = "serijski"
    duga = trajanje >= DUGA_OD
    opis = (f"skupno po {skupina}" if nacin == "skupno" else "serijski")
    ram_txt = f", slobodno {ram:.1f} GB RAM-a" if ram is not None else ""
    uredaj = (f"procesor {procesor.opis(cpu, biblioteka, bib_razlog)}, {niti} niti" if dev == "cpu"
              else "NVIDIA (cuda)")
    print(f"Model {a.model} učitan ({time.time() - t0:.0f}s). Snimka {fmt_time(trajanje)[:-3]} · {uredaj} · "
          f"{opis}{ram_txt}.", flush=True)

    upit = upit_glavni(a, model)
    opcije = dict(
        language=None if a.jezik == "auto" else a.jezik,
        word_timestamps=True,
        vad_filter=vad_ukljucen(),
        vad_parameters={"min_silence_duration_ms": 300, **vad_prag_opcije()},
        condition_on_previous_text=False,
        initial_prompt=upit,
        beam_size=5,
    )
    popravak = not a.bez_popravka
    skriveno = popravak and not a.bez_skrivenog
    mapa = proj / NASTAVAK_MAPA
    u_dijelovima = trajanje > DIO_CILJ * 1.5
    gotovi, vad_sekundi = {}, 0.0
    if a.ispocetka and mapa.exists():
        shutil.rmtree(mapa, ignore_errors=True)
        print("Spremljeni dijelovi obrisani (--ispocetka).")
    if u_dijelovima:
        otisak = otisak_posla(src, a.model, a.jezik, upit, popravak, trajanje,
                              dodatno={**promjena_pripreme(priprema),
                                       **({"skriveno": False} if popravak and not skriveno else {}),
                                       **({"kratke": False} if popravak and not kratke_ukljucene() else {}),
                                       **({"izmisljotine": False} if popravak and not izmisljotine_ukljucene()
                                          else {}),
                                       **({"odjek": False} if not odjek_ukljucen() else {}),
                                       **({"upit_nacin": upit_nacin()} if upit_nacin() != "svi" else {})} or None)
        dijelovi, govor, gotovi, vad_sekundi, razlog = pripremi_nastavak(mapa, otisak, trajanje,
                                                                         lambda: govor_vad(audio))
        if razlog == "drugi":
            print("Spremljeni dijelovi prekinute transkripcije su od druge snimke ili postavki "
                  "(motor, model, jezik, rječnik) — krećem ispočetka.")
    else:
        dijelovi = [(0.0, trajanje)]
        tv = time.perf_counter()
        govor = govor_vad(audio) if popravak else None
        vad_sekundi = time.perf_counter() - tv
    n = len(dijelovi)
    javi_pocetak(dijelovi, gotovi, trajanje)

    dijagnoza = ukljuci_dijagnozu()
    pocetak = sum(dijelovi[i][1] - dijelovi[i][0] for i in gotovi)
    tijek = Tijek(trajanje, pocetak=pocetak) if duga else None
    rezultati = dict(gotovi)
    try:
        for i, (od, do) in enumerate(dijelovi):
            if i in rezultati:
                continue
            t1 = time.perf_counter()   # na Windowsu time.time() ima korak ~16 ms
            isj = audio[int(round(od * SAMPLE_RATE)):int(round(do * SAMPLE_RATE))] if n > 1 else audio
            mjerni_vad_pomak(isj, od)
            gd = None if govor is None else govor_u_dijelu(govor, od, do)
            n_kratkih, n_izm, n_odj = len(KRATKE_ZAPIS), len(IZMISLJOTINE_ZAPIS), len(ODJEK_ZAPIS)
            words, info, nacin, skupina, stat, skr = obradi_dio(model, isj, nacin, skupina, opcije, tijek, od,
                                                                gd, popravak, skriveno)
            if opcije["language"] is None:      # --jezik auto: jezik prvog dijela vrijedi za ostale
                opcije["language"] = info.language
            for w in words:
                w["s"], w["e"] = round(w["s"] + od, 3), round(w["e"] + od, 3)
            dio = {"od": od, "do": do, "words": words, "jezik": info.language, "nacin": nacin, "skupina": skupina,
                   "popravak": stat, "skriveno": pomakni_skriveno(skr, od), "sekundi": round(time.perf_counter() - t1, 2),
                   "kratke": pomakni_kratke(KRATKE_ZAPIS[n_kratkih:], od),
                   "izmisljotine": pomakni_izmisljotine(IZMISLJOTINE_ZAPIS[n_izm:], od),
                   "odjek": pomakni_kratke(ODJEK_ZAPIS[n_odj:], od)}
            rezultati[i] = dio
            if n > 1:
                spremi_atomski(mapa / f"dio_{i:03d}.json", dio)
            if tijek:
                tijek.javi(do)
    except KeyboardInterrupt:
        if n > 1:
            print(f"\nPrekinuto. Spremljeno {len(rezultati)} od {n} dijelova — ista naredba nastavlja odande "
                  f"(--ispocetka = sve ponovno).", flush=True)
            sys.exit(130)
        raise
    if tijek:
        tijek.javi(trajanje)

    redom = [rezultati[i] for i in range(n)]
    words = sorted((w for d in redom for w in d["words"]), key=lambda w: (w["s"], w["e"]))
    zadnji = redom[-1]
    sekundi = vad_sekundi + sum(d["sekundi"] for d in redom)
    brzina = trajanje / sekundi if sekundi > 0 else None
    obrada = {"motor": "whisper", "nacin": zadnji["nacin"], "skupina": zadnji["skupina"], "uredaj": dev,
              "niti": niti if dev == "cpu" else None,
              "trajanje_snimke": round(trajanje, 1), "sekundi": round(sekundi, 1),
              "brzina": round(brzina, 2) if brzina else None,
              "popravak": zbroji_popravke([d["popravak"] for d in redom]) if popravak else None,
              "skriveno": zbroji_skriveno([d.get("skriveno") for d in redom]) if skriveno else None,
              "dijelova": n, "nastavljeno": len(gotovi), "izbor": getattr(a, "izbor_motora", None),
              "procesor": {"naziv": cpu.get("naziv"), "proizvodjac": cpu.get("proizvodjac")}}
    if dev == "cpu":
        obrada["biblioteka"] = biblioteka
        obrada["biblioteka_razlog"] = bib_razlog
    if dijagnoza:
        obrada["dijagnoza"] = dijagnoza.broj
    obrada["priprema_zvuka"] = priprema
    zapisi_mjerno(obrada, govor)
    obrada["upit"] = upit_nacin()
    if upit_nacin() != "svi":   # M11.1e: imena iz rječnika nakon transkripcije (i u dijelovima bez upita)
        words, obrada["rjecnik"] = imena_iz_rjecnika(a, words)
    words = ocisti_bez_trajanja(words, obrada)
    zapisi_kratke(obrada, [z for d in redom for z in d.get("kratke") or []],
                  ukljuceno=popravak and kratke_ukljucene())
    zapisi_izmisljotine(obrada, [z for d in redom for z in d.get("izmisljotine") or []])
    zapisi_odjek(obrada, [z for d in redom for z in d.get("odjek") or []])
    model = None                   # whisper se pusti prije Parakeeta (oba odjednom bi prešla ~4 GB)
    import gc
    gc.collect()
    drugi = drugi_slusatelj(a, audio, trajanje, niti)
    if drugi:
        obrada["drugi_slusatelj"] = {"motor": drugi["motor"], "kvant": drugi["kvant"], "sekundi": drugi["sekundi"]}
        words = rupe_drugog_slusatelja(words, drugi, obrada)
        words = petlje_drugog_slusatelja(words, drugi, obrada)
        words = izmisljotine_drugog_slusatelja(words, drugi, obrada)
    obrada["ukupno_s"] = round(od_pocetka(), 1)   # M18.1c
    save_json(proj / "transcript.json", {"language": redom[0]["jezik"], "model": a.model, "words": words,
                                         "obrada": obrada, **({"drugi": drugi} if drugi else {})})
    if mapa.exists():
        shutil.rmtree(mapa, ignore_errors=True)
    brz = f", {brzina:.1f}× brže od stvarnog vremena" if brzina else ""
    nast = f"; {len(gotovi)} od {n} dijelova iz prekinutog pokretanja" if gotovi else ""
    print(f"\n{len(words)} riječi za {fmt_trajanje(time.time() - t0)} (transkripcija {fmt_trajanje(sekundi)}{brz}"
          f"{nast}) → {proj / 'transcript.json'}")
    if dev == "cpu" and brzina and duga:
        sat = 3600 / brzina
        print(f"Procjena za epizodu od 60 min na ovom računalu: transkripcija ~{fmt_trajanje(sat)}.")
    print(f"Sljedeće: python plan.py {proj}")


if __name__ == "__main__":
    main()
