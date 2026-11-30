"""M7.1c: dugi sintetski hrvatski govor (espeak-ng) s poznatim tekstom i vremenom svake rečenice.

Za mjerenje brzine i točnosti transkripcije na dugoj snimci (tests/mjerenje_transkripcije.py, CI tjedno).
Dva „govornika" (različit glas, visina i brzina), stanke 0,2–1,6 s, tihi šum u pozadini. Rečenice se slažu
iz predložaka bez brojki (da „5" i „pet" ne kvare usporedbu) i ne ponavljaju se. Isti `--sjeme` = ista snimka.

  python tests/make_dugi_govor.py IZLAZNA_MAPA --minuta 10

Na četvrtini, polovici i tri četvrtine snimke umetnut je dio BEZ riječi (M7.1d): ~10 s glazbe (akordi,
bubanj), ~8 s šuma vožnje i ~6 s „mrmljanja" (rečenice puštene unatrag: zvuči kao govor pa ga VAD pusti, ali
nema riječi) — da se vidi izmišlja li whisper riječi gdje ih nema.

Izlaz: govor.wav (16 kHz mono) + referenca.json {trajanje, recenice: [{t, s, e, govornik}],
negovor: [{s, e, vrsta}]}.
Treba espeak-ng (Linux: apt install espeak-ng); na Windowsu se snimka napravi na Linuxu i prenese.
"""
import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 16000
GLASOVI = [  # (glas espeak-ng, visina, riječi u minuti)
    ("hr", 45, 150),
    ("hr+f3", 62, 162),
]

KO = ["Marko", "Ivana", "naš serviser", "moj susjed", "cijela ekipa", "gost iz Zagreba", "basist benda",
      "prijatelj iz Siska", "voditeljica radionice", "stari majstor", "kolegica s posla", "mama"]
RADNJA = ["redovito čisti", "prvi put popravlja", "polako slaže", "pažljivo provjerava", "rado snima",
          "uvijek hvali", "nikad ne zaboravi", "svako jutro pere", "ozbiljno proučava", "često spominje",
          "veselo pokazuje", "tiho podešava"]
STO = ["unutarnju jedinicu klime", "filter od prašine", "stari crveni Renault", "mikrofon za podcast",
       "kameru na ploči auta", "gitaru u prtljažniku", "kabel za punjenje", "plan za vikend",
       "novu pjesmu benda", "kartu Moslavine", "vanjsku jedinicu na balkonu", "kutiju s alatom"]
GDJE = ["u Kutini", "na putu prema moru", "ispred garaže", "u dnevnoj sobi", "na parkiralištu kod škole",
        "uz rijeku Ilovu", "kraj benzinske postaje", "na sajmu u Popovači", "u maloj radionici",
        "na terasi kafića", "pod starom lipom", "usred Moslavačke gore"]
ZASTO = ["jer ljeto dolazi brzo", "da zvuk bude čist", "kako bi sve radilo bez greške",
         "jer gledatelji to traže", "da uštedi struju", "jer se tako najbolje uči", "da vožnja bude ugodnija",
         "kako bi snimka izgledala lijepo", "jer prašina skuplja bakterije", "da nitko ne zakasni"]
POJEDINACNE = [
    "Dobrodošli u novu epizodu podcasta Sunčani četiri M.",
    "Danas vozimo po Moslavini i pričamo o svemu što nam padne na pamet.",
    "Prije svakog čišćenja klime obavezno isključite struju.",
    "Ako čujete čudan zvuk iz vanjske jedinice, nemojte čekati ljeto.",
    "Bend je svirao u autu i nitko nije mogao vjerovati da sve stane unutra.",
    "Kamera na vjetrobranu snima cestu, a druga snima nas dvoje.",
    "Hvala svima koji gledate i šaljete pitanja za sljedeću epizodu.",
    "Filter operite mlakom vodom i ostavite ga da se osuši u hladu.",
    "Najljepši dio puta uvijek je onaj koji nismo planirali.",
    "Pretplatite se na kanal i javite nam gdje da idemo idući put.",
    "Sunčani put vodi nas kroz sela gdje vrijeme teče sporije.",
    "Ovaj savjet može vam uštedjeti mnogo novca na računu za struju.",
]


def recenice(n, rnd):
    """n različitih rečenica: pojedinačne + predlošci (ko radnja što gdje [zašto])."""
    out = list(POJEDINACNE)
    rnd.shuffle(out)
    vidjeno = set(out)
    while len(out) < n:
        r = f"{rnd.choice(KO)} {rnd.choice(RADNJA)} {rnd.choice(STO)} {rnd.choice(GDJE)}"
        if rnd.random() < 0.5:
            r += f", {rnd.choice(ZASTO)}"
        r = r[0].upper() + r[1:] + "."
        if r not in vidjeno:
            vidjeno.add(r)
            out.append(r)
    return out[:n]


def espeak(tekst, glas, visina, brzina, wav):
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        sys.exit("nema espeak-ng (Linux: sudo apt install espeak-ng)")
    subprocess.run([exe, "-v", glas, "-p", str(visina), "-s", str(brzina), "-w", str(wav), tekst], check=True)
    with wave.open(str(wav)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if sr != SR:  # espeak-ng daje 22 050 Hz → linearno na 16 kHz (dovoljno za govor)
        t = np.arange(int(len(x) * SR / sr)) / SR
        x = np.interp(t, np.arange(len(x)) / sr, x).astype(np.float32)
    return x


def glazba(sekundi, rng):
    """Sintetska glazba: akordi (osnovni ton + alikvoti) po taktu 120 BPM, bas i udarac bubnja."""
    t = np.arange(int(sekundi * SR)) / SR
    akordi = [(220.0, 277.2, 329.6), (196.0, 246.9, 293.7), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7)]
    x = np.zeros_like(t, dtype=np.float32)
    takt = 2.0
    for k, f in enumerate(akordi * int(np.ceil(sekundi / takt / len(akordi)) + 1)):
        a, b = k * takt, min(sekundi, (k + 1) * takt)
        if a >= sekundi:
            break
        m = (t >= a) & (t < b)
        tt = t[m] - a
        env = np.minimum(1, tt / 0.03) * np.exp(-tt * 0.6)
        for hz in f:
            for h, amp in ((1, 1.0), (2, 0.4), (3, 0.2)):
                x[m] += (amp * env * np.sin(2 * np.pi * hz * h * t[m])).astype(np.float32)
        x[m] += (0.8 * env * np.sin(2 * np.pi * f[0] / 2 * t[m])).astype(np.float32)
    for udarac in np.arange(0, sekundi, 0.5):  # bubanj na svaki dob
        i = int(udarac * SR)
        n = min(len(x) - i, int(0.12 * SR))
        tt = np.arange(n) / SR
        x[i:i + n] += (np.sin(2 * np.pi * 60 * tt) * np.exp(-tt * 30) * 1.5
                       + rng.normal(0, 0.3, n) * np.exp(-tt * 60)).astype(np.float32)
    return (0.35 * x / max(1e-6, float(np.abs(x).max()))).astype(np.float32)


def sum_voznje(sekundi, rng):
    """Šum vožnje: tamni šum (niske frekvencije) koji polako raste i pada."""
    n = int(sekundi * SR)
    x = np.cumsum(rng.normal(0, 1, n)).astype(np.float32)
    x -= np.convolve(x, np.ones(800) / 800, mode="same")  # makni pomak, ostavi tutnjavu
    env = 0.6 + 0.4 * np.sin(np.linspace(0, np.pi, n))
    x *= env
    return np.clip(0.02 * x / max(1e-9, float(np.sqrt(np.mean(x ** 2)))), -0.3, 0.3).astype(np.float32)  # RMS ~−34 dB


def mrmljanje(sekundi, rng):
    """Govor unatrag (espeak, oba glasa): ritam i boja govora bez ijedne riječi."""
    dijelovi, n = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for k, txt in enumerate(POJEDINACNE[:4]):
            glas, visina, brzina = GLASOVI[k % 2]
            x = espeak(txt, glas, visina, brzina, Path(tmp) / f"m{k}.wav")[::-1]
            dijelovi += [0.5 * x / max(1e-6, float(np.abs(x).max())), np.zeros(int(0.3 * SR), np.float32)]
            n += len(x) + int(0.3 * SR)
            if n >= sekundi * SR:
                break
    return np.concatenate(dijelovi)[:int(sekundi * SR)].astype(np.float32)


NEGOVOR = [("glazba", 10.0, glazba), ("šum vožnje", 8.0, sum_voznje), ("mrmljanje", 6.0, mrmljanje)]


def napravi(izlaz, minuta=10.0, sjeme=7):
    izlaz = Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(sjeme)
    cilj = minuta * 60
    dijelovi, rec, negovor = [], [], []
    rng = np.random.default_rng(sjeme + 1)
    t = 0.5
    umetnuto = 0.0
    dijelovi.append(np.zeros(int(0.5 * SR), np.float32))
    govornik = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, txt in enumerate(recenice(int(cilj / 2) + 20, rnd)):
            if t - umetnuto >= cilj:   # cilj = minute GOVORA; dijelovi bez riječi idu povrh
                break
            if len(negovor) < len(NEGOVOR) and t - umetnuto >= cilj * (len(negovor) + 1) / (len(NEGOVOR) + 1):
                vrsta, trajanje, fn = NEGOVOR[len(negovor)]
                x = fn(trajanje, rng)
                negovor.append({"s": round(t, 3), "e": round(t + len(x) / SR, 3), "vrsta": vrsta})
                dijelovi += [x, np.zeros(int(0.8 * SR), np.float32)]
                t += len(x) / SR + 0.8
                umetnuto += len(x) / SR + 0.8
            if rnd.random() < 0.35:  # govornik se mijenja otprilike svake tri rečenice
                govornik = 1 - govornik
            glas, visina, brzina = GLASOVI[govornik]
            x = espeak(txt, glas, visina, brzina + rnd.randint(-8, 8), Path(tmp) / f"r{i}.wav")
            x = 0.6 * x / max(1e-6, float(np.abs(x).max()))
            rec.append({"t": txt, "s": round(t, 3), "e": round(t + len(x) / SR, 3), "govornik": govornik + 1})
            dijelovi.append(x)
            t += len(x) / SR
            stanka = rnd.uniform(0.2, 1.6)
            dijelovi.append(np.zeros(int(stanka * SR), np.float32))
            t += stanka
    zvuk = np.concatenate(dijelovi)
    zvuk += np.random.default_rng(sjeme).normal(0, 0.002, len(zvuk)).astype(np.float32)  # ~-54 dB šum
    pcm = (np.clip(zvuk, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(izlaz / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    ref = {"trajanje": round(len(zvuk) / SR, 2), "sjeme": sjeme, "recenice": rec, "negovor": negovor}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    return ref


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--minuta", type=float, default=10.0)
    ap.add_argument("--sjeme", type=int, default=7)
    a = ap.parse_args()
    ref = napravi(a.izlaz, a.minuta, a.sjeme)
    rijeci = sum(len(r["t"].split()) for r in ref["recenice"])
    print(f"{ref['trajanje'] / 60:.1f} min, {len(ref['recenice'])} rečenica, {rijeci} riječi → {a.izlaz}")


if __name__ == "__main__":
    main()
