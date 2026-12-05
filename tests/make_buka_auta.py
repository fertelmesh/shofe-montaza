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

M7.5d3: `--motor auto` procijeni SNR iz same snimke (transcribe.snr_procjena) i ispod 7,5 dB bira whisper.
`napravi` zapisuje tu procjenu i izbor u buka.json (tablica ih uspoređuje s točnošću), a `procjena` samo
umjerava procjenu na više razina bez modela (brzo, u poslu `govor`).
"""
import argparse
import io
import json
import os
import shutil
import sys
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


def _transcribe():
    """Procjena buke iz proizvoda (shofe-montaza/scripts/transcribe.py; treba samo numpy)."""
    skripte = str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts")
    if skripte not in sys.path:
        sys.path.insert(0, skripte)
    import transcribe
    return transcribe


def procjena_auto(zvuk):
    """→ (procjena SNR-a, motor koji bi `--motor auto` izabrao za dugu hrvatsku snimku)."""
    T = _transcribe()
    snr = T.snr_procjena(zvuk)
    return snr, (T.motor_po_buci(snr) or ("parakeet", "duga"))[0]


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


def preuzmi_demand(mapa):
    """TCAR_16k.zip u `mapa` (preskoči ako već postoji — predmemorija CI-ja)."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    cilj = mapa / DEMAND_ZIP
    if cilj.exists() and cilj.stat().st_size:
        return cilj
    print(f"skidam {DEMAND_URL}", flush=True)
    tmp = cilj.with_name(DEMAND_ZIP + ".dio")
    with urllib.request.urlopen(urllib.request.Request(DEMAND_URL, headers={"User-Agent": "shofe-ci"}),
                                timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(cilj)
    return cilj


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


def napravi(govor_dir, izlaz, snr_db, buka="demand", izvor=None, sjeme=11, mjera="pojas"):
    """Kopija mape govora (referenca.json, tekstovi.json) s bukom u govor.wav i buka.json. `snr_db` None = bez
    buke (ista mapa, za usporedbu u istom poslu)."""
    govor_dir, izlaz = Path(govor_dir), Path(izlaz)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor_dir / "govor.wav")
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
            try:
                zp = preuzmi_demand(Path(izvor) if izvor else izlaz.parent / "demand_izvor")
                b, datoteka = buka_demand(zp)
                opis = DEMAND_IZVOR
            except Exception as e:  # noqa: BLE001 — bez interneta / Zenodo ne radi → sintetska, ali zapisano
                print(f"UPOZORENJE: DEMAND nije dostupan ({e}) → sintetska buka auta", flush=True)
                buka = "sinteticka"
        if buka == "sinteticka":
            b = buka_sinteticka(min(len(x) / SR, 300.0), sjeme)
            opis = "sintetska (motor 4 cilindra + cesta + vjetar)"
        elif buka == "unutrasnjost":
            b = buka_unutrasnjost(min(len(x) / SR, 300.0), sjeme)
            opis = "sintetska unutrašnjost auta (spektar kao DEMAND TCAR)"
        zvuk, podaci = pomijesaj(x, ref["recenice"], razvuci(b, len(x), sjeme), snr_db, mjera)
        podaci.update({"buka": buka, "izvor_buke": opis, "datoteka": datoteka, "trazeni_snr_db": snr_db})
    podaci["snr_procjena_db"], podaci["auto_motor"] = procjena_auto(zvuk)
    pisi_wav(izlaz / "govor.wav", zvuk)
    ref = dict(ref, izvor=(ref.get("izvor") or "govor") + (f" + buka auta {podaci['snr_db']} dB" if snr_db is not None
                                                            else ""), buka=podaci)
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    (izlaz / "buka.json").write_text(json.dumps(podaci, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{izlaz}: {podaci.get('izvor_buke') or 'bez buke'}, SNR u govornom pojasu "
          f"{podaci.get('snr_govorni_pojas_db')} dB, širokopojasno {podaci.get('snr_siroko_db')} dB, "
          f"stišano {podaci.get('smanjeno_db')} dB; procjena iz snimke {podaci['snr_procjena_db']} dB → "
          f"auto: {podaci['auto_motor']}")
    return podaci


def umjeri(govor_dir, razine, buka="demand", izvor=None, sjeme=11):
    """Procjena SNR-a (transcribe.snr_procjena) na istom govoru s bukom na više razina — bez modela. → redci."""
    govor_dir = Path(govor_dir)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor_dir / "govor.wav")
    opis = None
    if buka == "demand":
        try:
            b, _ = buka_demand(preuzmi_demand(Path(izvor) if izvor else govor_dir.parent / "demand_izvor"))
            opis = DEMAND_IZVOR
        except Exception as e:  # noqa: BLE001
            print(f"UPOZORENJE: DEMAND nije dostupan ({e}) → sintetska buka auta", flush=True)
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
            zvuk, pod = pomijesaj(x, ref["recenice"], b, snr)
            stvarni = pod["snr_govorni_pojas_db"]
        p, motor = procjena_auto(zvuk)
        redci.append({"snr_db": stvarni, "procjena_db": p, "auto_motor": motor, "buka": opis,
                      "razlika_db": None if p is None or stvarni is None else round(p - stvarni, 1)})
    return redci


def tablica_procjene(redci):
    T = _transcribe()
    red = ["### Procjena buke iz snimke (`--motor auto`)", "",
           f"Isti govor + {next((r['buka'] for r in redci if r['buka']), '–')}. Prag: ispod "
           f"{_br(T.BUCNO_SNR_DB)} dB procjene → whisper.", "",
           "| SNR u pojasu | procjena | razlika | auto |", "|---|---|---|---|"]
    for r in redci:
        red.append(f"| {'bez buke' if r['snr_db'] is None else _br(r['snr_db']) + ' dB'} | "
                   f"{'–' if r['procjena_db'] is None else _br(r['procjena_db']) + ' dB'} | "
                   f"{'–' if r['razlika_db'] is None else ('+' if r['razlika_db'] >= 0 else '') + _br(r['razlika_db'])} | "
                   f"{r['auto_motor']} |")
    return "\n".join(red)


# --- tablica iz više razina ---------------------------------------------------------------------------------
def _pc(x):
    return "–" if x is None else f"{x * 100:.1f} %".replace(".", ",")


def _br(x, d=1):
    if x is None:
        return "–"
    t = f"{x:.{d}f}"
    return (t[1:] if t.startswith("-") and float(t) == 0 else t).replace(".", ",")   # bez „-0"


def _ucitaj(mapa):
    """mjerenje.json + buka.json iz mape artefakta (traži i u podmapama)."""
    mapa = Path(mapa)
    m = next(iter(sorted(mapa.rglob("mjerenje.json"))), None)
    b = next(iter(sorted(mapa.rglob("buka.json"))), None)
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
            "snr_procjena_db": bk.get("snr_procjena_db"), "auto_motor": bk.get("auto_motor"),
            "ok": None if raz is None or min(wh["wer"], pk["wer"]) >= OBA_NE_WER else raz <= PRAVILO_WER_BODOVA}


def auto_ok(r):
    """Je li `--motor auto` (procjena iz snimke) izabrao dobro: Parakeet gdje drži pravilo, whisper gdje ga gubi.
    None: nema procjene u buka.json ili oba motora ne čuju (svejedno)."""
    if not r.get("auto_motor") or r.get("ok") is None:
        return None
    return r["auto_motor"] == ("parakeet" if r["ok"] else "whisper")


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
           "| SNR | WER whisper | WER Parakeet | razlika | ispuštene (w / P) | mreža → whisper | ubrzanje | RAM P | stroj | WER ≤ 2 boda | procjena → auto |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in redci:
        snr = "bez buke" if r["snr_db"] is None else f"{_br(r['snr_db'], 0)} dB ({_br(r['snr_drugi_db'], 0)} dB)"
        stroj = (r.get("procesor") or "–").replace("(R)", "").replace("Processor", "").replace("  ", " ").strip()
        red.append(f"| {snr} | {_pc(r['wer_whisper'])} | {_pc(r['wer_parakeet'])} | "
                   f"{'–' if r['razlika'] is None else ('+' if r['razlika'] >= 0 else '') + _br(r['razlika'] * 100)} | "
                   f"{_pc(r['ispustene_whisper'])} / {_pc(r['ispustene_parakeet'])} | {r['mreza'] or '–'} | "
                   f"{_br(r['ubrzanje'], 1)}× | {_br(r['ram_gb'], 1)} GB | {stroj} | "
                   f"{'⚠️ oba ne čuju' if r.get('oba_ne') else '–' if r['ok'] is None else ('✅' if r['ok'] else '❌')} | "
                   + ("–" if not r.get("auto_motor") else
                      f"{'–' if r.get('snr_procjena_db') is None else _br(r['snr_procjena_db']) + ' dB'} → "
                      f"{r['auto_motor']} {'' if auto_ok(r) is None else '✅' if auto_ok(r) else '❌'}".rstrip())
                   + " |")
    if z["pada_na_db"] is None and z["drzi_do_db"] is None:
        red += ["", "**Nema razine buke na kojoj oba motora rade** — usporedba ne vrijedi."]
    elif z["pada_na_db"] is None:
        red += ["", f"**Parakeet drži pravilo točnosti na svim razinama buke na kojima motori rade** "
                    f"(do {_br(z['drzi_do_db'], 0)} dB) → `--motor auto` ostaje Parakeet i za snimke iz auta."]
    else:
        red += ["", f"**Parakeet gubi pravilo na {_br(z['pada_na_db'], 0)} dB** (+{_br(z['razlika_pada'] * 100)} boda)"
                + (f", drži do {_br(z['drzi_do_db'], 0)} dB" if z["drzi_do_db"] is not None else "")
                + " → za bučnu snimku `--motor auto` treba birati whisper (procjena SNR-a iz snimke)."]
    if z["oba_ne_od_db"] is not None:
        red += ["", f"**Na {_br(z['oba_ne_od_db'], 0)} dB i manje ni whisper ni Parakeet ne čuju govor** (WER ≥ "
                    f"{_br(OBA_NE_WER * 100, 0)} %; 0 riječi = VAD nije našao govor) — tu ne odlučuje motor nego "
                    "priprema zvuka prije VAD-a (niske frekvencije buke, glasnoća)."]
    ocj = [auto_ok(r) for r in redci if auto_ok(r) is not None]
    if ocj:
        z["auto_dobro"], z["auto_ocijenjeno"] = sum(ocj), len(ocj)
        red += ["", f"**`--motor auto` po procjeni buke iz snimke: {sum(ocj)} od {len(ocj)} razina dobro** "
                    "(Parakeet gdje drži pravilo, whisper gdje ga gubi)."]
    return "\n".join(red), redci, z


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("napravi")
    n.add_argument("govor")
    n.add_argument("izlaz")
    n.add_argument("--snr", required=True, help="dB (širokopojasno) ili „bez”")
    n.add_argument("--buka", choices=("demand", "sinteticka", "unutrasnjost"), default="demand")
    n.add_argument("--izvor", help="mapa za TCAR_16k.zip (predmemorija)")
    n.add_argument("--sjeme", type=int, default=11)
    n.add_argument("--mjera", choices=MJERE, default="pojas",
                   help="SNR u govornom pojasu 300–3400 Hz (zadano) ili širokopojasno")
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
    if a.cmd == "napravi":
        snr = None if a.snr.strip().lower() in ("bez", "none", "inf") else float(a.snr)
        napravi(a.govor, a.izlaz, snr, a.buka, a.izvor, a.sjeme, a.mjera)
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
        Path(a.json).write_text(json.dumps({"redci": redci, "zakljucak": z}, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(tab + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
