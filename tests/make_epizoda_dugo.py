"""M7.3: duga sintetska epizoda Sunčani4M (do 60 min): diktafon + 3 kamere, za mjerenje cijelog lanca.

  python tests/make_epizoda_dugo.py zvuk RAD --minuta 60      diktafon i referenca (treba espeak-ng, samo Linux)
  python tests/make_epizoda_dugo.py zvuk RAD --govor fleurs --izvor fleurs_izvor   pravi govor (FLEURS hr)
  python tests/make_epizoda_dugo.py kamere RAD                 tri kamere iz diktafona (ffmpeg + OpenCV, svaki OS)

Zvuk: dugi hrvatski govor dvaju glasova (make_dugi_govor; `--govor fleurs`: pravi govor, make_fleurs_razgovor):
poznat tekst i vrijeme svake rečenice (kod espeaka i dijelovi bez riječi — glazba, šum vožnje, mrmljanje);
na polovici bend odsvira pjesmu (~51 s + pljesak, make_nastup).
Diktafon ZOOM0001.WAV (48 kHz) je glavni izvor; RAD/referenca.json ima rečenice, govornike i pjesmu u vremenu
diktafona.

Kamere (kao u autu, svaka krenula u drugom trenutku, H.264 25 fps):
  GOPR0001.MP4   široka 1920×1080, sva trojica, krenula 4,2 s PRIJE diktafona, zvuk s jekom
  MVI_0001.MP4   krupni kadar Marka 1920×1080, krenula 2,5 s NAKON diktafona
  VID_ivan.mp4   Ivanov mobitel uspravno 1080×1920, krenuo 6,1 s nakon, ugasio se 9 s prije kraja
Lica su nacrtana (OpenCV) jednom; usta se miču u ffmpegu (drawbox + sendcmd) dok taj glas govori (bend pjeva u
pjesmi), pa rezija.py sam nađe tko je na kojoj kameri. U prozoru auta prolazi pokretna slika (testsrc2), da kodiranje i dekodiranje nisu nestvarno jeftini.
Video nastaje izravno u ffmpegu (bez Pythona po sličici): 4,6 min triju kamera ~1,5 min na 2 jezgre.
"""
import argparse
import json
import random
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ROOT = HERE.parent
FONT = ROOT / "shofe-montaza" / "fonts" / "Montserrat-ExtraBold.ttf"
SR = 16000          # govor iz make_dugi_govor; diktafon se zapiše na 48 kHz
FPS = 25
GLAVNI = "ZOOM0001.WAV"
PJESMA_NAZIV = "Bend Kutina – Ljeto u Renaultu"
# govornik 1 iz make_dugi_govor = Marko (A), 2 = Ivan (B), bend = C
KAMERE = {
    "GOPR0001.MP4": dict(pomak=-4.2, kraj=None, w=1920, h=1080, oznaka="KAM 1 · ŠIROKA",
                         osobe=[("C", 0.5, 0.36, 110), ("A", 0.24, 0.53, 150), ("B", 0.76, 0.54, 145)],
                         boja=(96, 108, 116), zvuk="jeka"),
    "MVI_0001.MP4": dict(pomak=2.5, kraj=None, w=1920, h=1080, oznaka="KAM 2 · MARKO",
                         osobe=[("A", 0.5, 0.47, 300)], boja=(92, 120, 100), zvuk="blizu"),
    "VID_ivan.mp4": dict(pomak=6.1, kraj=-9.0, w=1080, h=1920, oznaka="MOBITEL · IVAN",
                         osobe=[("B", 0.5, 0.42, 300)], boja=(100, 96, 132), zvuk="mobitel"),
}
LICA = {"A": ((140, 170, 215), (40, 50, 60), (150, 80, 60)), "B": ((120, 150, 200), (30, 60, 110), (70, 110, 60)),
        "C": ((110, 140, 190), (25, 25, 30), (60, 60, 150))}
USTA = "0x8C323C"   # boja usta iz make_kadar_klip (BGR 60,50,140)


def _wav(path, x, sr=SR):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _citaj(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


# ------------------------------------------------------------------ zvuk
GOVOR = ("espeak", "fleurs")


def zvuk(rad, minuta=60.0, sjeme=7, govor="espeak", izvor=None):
    """Diktafon (48 kHz) + referenca.json. Pjesma se umetne u stanku iza rečenice najbliže polovici.
    `govor` espeak = sintetski glas (make_dugi_govor, treba espeak-ng); fleurs = pravi hrvatski govor iz FLEURS-a
    (make_fleurs_razgovor.napravi_epizodu, skida se s HuggingFacea u `izvor`; M7.5b4c3c)."""
    import make_nastup as MN
    rad = Path(rad)
    tmp = rad / "_govor"
    if govor == "fleurs":
        import make_fleurs_razgovor as FR
        ref = FR.napravi_epizodu(tmp, minuta, izvor or rad.parent / "fleurs_izvor", sjeme)
    else:
        import make_dugi_govor as DG
        ref = DG.napravi(tmp, minuta, sjeme)
    x = _citaj(tmp / "govor.wav")
    rec = ref["recenice"]
    k = min(range(len(rec) - 1), key=lambda i: abs(rec[i]["e"] - ref["trajanje"] / 2))
    rez = rec[k]["e"] + 0.6
    MN.SR = SR
    song = (MN.pjesma_refren(seed=11, bpm=112, kraj=2.5) * 0.9).astype(np.float32)   # bend glasniji od govora
    pl = (MN.pljesak(3.5) * 1.4).astype(np.float32)
    umetak = np.zeros(int(0.8 * SR) + len(song) + int(3.2 * SR) + int(1.2 * SR), np.float32)
    i0 = int(0.8 * SR)
    umetak[i0:i0 + len(song)] += song
    j = i0 + len(song) - int(0.3 * SR)
    umetak[j:j + len(pl)] += pl[:len(umetak) - j]
    umetak += np.random.default_rng(sjeme).normal(0, 0.002, len(umetak)).astype(np.float32)
    ir = int(rez * SR)
    y = np.concatenate([x[:ir], umetak, x[ir:]])
    pomak = len(umetak) / SR
    for r in rec[k + 1:]:
        r["s"], r["e"] = round(r["s"] + pomak, 3), round(r["e"] + pomak, 3)
    for n in ref["negovor"]:
        if n["s"] > rez:
            n["s"], n["e"] = round(n["s"] + pomak, 3), round(n["e"] + pomak, 3)
    od = rez + 0.8
    pjesma = {"od": round(od, 3), "sviranje_do": round(od + len(song) / SR, 3),
              "do": round(od + len(song) / SR + 3.0, 3), "naziv": PJESMA_NAZIV}
    snim = rad / "snimke"
    snim.mkdir(parents=True, exist_ok=True)
    _wav(tmp / "dikt16.wav", y)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "dikt16.wav"), "-ar", "48000",
                    "-c:a", "pcm_s16le", str(snim / GLAVNI)], check=True)
    ref.update(trajanje=round(len(y) / SR, 2), recenice=rec, pjesma=pjesma, glavni=GLAVNI,
               govornici={"1": "Marko", "2": "Ivan"})
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    return ref


# ------------------------------------------------------------------ kamere
def _pozadina(k, dst):
    import cv2
    import make_kadar_klip as MK
    W, H = k["w"], k["h"]
    bg = np.zeros((H, W, 3), np.uint8)
    bg[:] = k["boja"]
    tamna = tuple(int(c * .62) for c in k["boja"])
    if W > H:
        cv2.rectangle(bg, (0, int(H * .8)), (W, H), tamna, -1)
    else:
        cv2.rectangle(bg, (0, int(H * .82)), (W, H), tamna, -1)
    stari_h, MK.H = MK.H, H      # draw_face crta majicu do dna slike (MK.H); vrati poslije (testovi dijele modul)
    usta = []
    try:
        for g, fx, fy, s in k["osobe"]:
            cx, cy = int(fx * W), int(fy * H)
            MK.draw_face(bg, cx, cy, s, *LICA[g], 0.0)
            # zatvorena usta = tanka crta; otvorena = viša kutija (drawbox mijenja y i h)
            usta.append((g, cx - int(s * .25), cy + int(s * .48), int(s * .5), max(3, int(s * .08)), int(s * .5)))
    finally:
        MK.H = stari_h
    cv2.imwrite(str(dst), bg)
    return usta


def prozor(k):
    """Prozor auta (x, y, w, h): u njemu prolazi „cesta" (testsrc2 u pokretu), da video nije samo mirna slika."""
    W, H = k["w"], k["h"]
    if W > H:
        return int(W * .38) // 2 * 2, int(H * .05) // 2 * 2, int(W * .24) // 2 * 2, int(H * .17) // 2 * 2
    return int(W * .1) // 2 * 2, int(H * .04) // 2 * 2, int(W * .8) // 2 * 2, int(H * .12) // 2 * 2


def _govori(ref):
    """{oznaka: [(od, do)]} na crti diktafona: A/B = rečenice glasa 1/2, C = bend pjeva u pjesmi."""
    out = {"A": [], "B": [], "C": []}
    for r in ref["recenice"]:
        out["A" if r["govornik"] == 1 else "B"].append((r["s"], r["e"]))
    p = ref["pjesma"]
    out["C"].append((p["od"] + 4.3, p["sviranje_do"]))
    return out


def sendcmd(usta, govori, pomak, trajanje, sjeme):
    """Naredbe za drawbox po vremenu u datoteci kamere: usta se otvaraju i zatvaraju ~5× u sekundi dok govori."""
    rnd = random.Random(sjeme)
    redci = []
    for g, x, y, w, h_zatv, h_otv in usta:
        for a, b in govori[g]:
            a, b = a - pomak, b - pomak
            if b <= 0 or a >= trajanje:
                continue
            t = max(0.0, a)
            while t < min(b, trajanje):
                otv = rnd.uniform(0.45, 1.0) * h_otv
                redci.append((t, f"drawbox@{g} y {y - int(otv / 2)}, drawbox@{g} h {int(otv)};"))
                t += rnd.uniform(0.09, 0.14)
                redci.append((t, f"drawbox@{g} y {y - h_zatv // 2}, drawbox@{g} h {h_zatv};"))
                t += rnd.uniform(0.06, 0.12)
    redci.sort(key=lambda r: r[0])
    return "".join(f"{t:.3f} {c}\n" for t, c in redci)


def _audio_filter(vrsta):
    if vrsta == "jeka":
        return "aecho=0.8:0.6:23:0.35,lowpass=f=6000"
    if vrsta == "mobitel":
        return "lowpass=f=3400,highpass=f=250,volume=1.4"
    return "anull"


def kamera(rad, ime, k, ref, preset="veryfast"):
    rad = Path(rad)
    snim = rad / "snimke"
    tmp = rad / f"_kam_{Path(ime).stem}"
    tmp.mkdir(parents=True, exist_ok=True)
    total = ref["trajanje"]
    pomak = k["pomak"]
    kraj = total + 1.0 if k["kraj"] is None else total + k["kraj"]
    trajanje = round(kraj - pomak, 3)
    usta = _pozadina(k, tmp / "bg.png")
    (tmp / "usta.cmd").write_text(sendcmd(usta, _govori(ref), pomak, trajanje, len(ime)), encoding="utf-8")
    shutil.copy(FONT, tmp / "f.ttf")
    fs = 34 if k["w"] > k["h"] else 40
    boxes = ",".join(f"drawbox@{g}=x={x}:y={y - hz // 2}:w={w}:h={hz}:color={USTA}:t=fill"
                     for g, x, y, w, hz, _ in usta)
    px, py, pw, ph = prozor(k)
    vf = (f"[0:v][2:v]overlay=x={px}:y={py}:shortest=1,sendcmd=f=usta.cmd,{boxes},"
          f"drawtext=fontfile=f.ttf:text='{k['oznaka']}  %{{pts\\:hms}}':x=30:y=26:fontsize={fs}:"
          f"fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=8")
    # zvuk kamere: diktafon od trenutka kad je kamera krenula (prije diktafona: tišina), boja mikrofona + šum
    dikt = str((snim / GLAVNI).resolve())
    if pomak >= 0:
        a_in = ["-ss", f"{pomak:.3f}", "-i", dikt]
        af = f"[1:a]{_audio_filter(k['zvuk'])},volume=0.7[g]"
    else:
        a_in = ["-i", dikt]
        ms = int(round(-pomak * 1000))
        af = f"[1:a]adelay={ms}:all=1,{_audio_filter(k['zvuk'])},volume=0.7[g]"
    af += (f";anoisesrc=c=white:a=0.006:r=48000:d={trajanje:.3f}:seed={len(ime)}[n]"
           f";[g][n]amix=inputs=2:duration=longest:normalize=0[a]")
    cesta = ["-f", "lavfi", "-i", f"testsrc2=s={pw}x{ph}:r={FPS}:d={trajanje:.3f}"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", "bg.png", *a_in, *cesta,
           "-filter_complex", f"{vf}[v];{af}", "-map", "[v]", "-map", "[a]", "-t", f"{trajanje:.3f}",
           "-c:v", "libx264", "-preset", preset, "-crf", "26", "-g", "50", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "48000", str((snim / ime).resolve())]
    subprocess.run(cmd, check=True, cwd=tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    return snim / ime


def kamere(rad, preset="veryfast", samo=None):
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    out = []
    for ime, k in KAMERE.items():
        if samo and ime not in samo:
            continue
        out.append(kamera(rad, ime, k, ref, preset))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sto", choices=["zvuk", "kamere", "sve"])
    ap.add_argument("rad")
    ap.add_argument("--minuta", type=float, default=60.0, help="minute govora (pjesma i dijelovi bez riječi povrh)")
    ap.add_argument("--sjeme", type=int, default=7)
    ap.add_argument("--preset", default="veryfast", help="x264 preset kamera")
    ap.add_argument("--govor", choices=GOVOR, default="espeak",
                    help="espeak = sintetski glas; fleurs = pravi hrvatski govor (FLEURS, CC BY 4.0, M7.5b4c3c)")
    ap.add_argument("--izvor", help="--govor fleurs: mapa s test.tsv i test.tar.gz (što nedostaje, skine se)")
    a = ap.parse_args()
    if a.sto in ("zvuk", "sve"):
        ref = zvuk(a.rad, a.minuta, a.sjeme, a.govor, a.izvor)
        print(f"diktafon {ref['trajanje'] / 60:.1f} min, {len(ref['recenice'])} rečenica, "
              f"pjesma {ref['pjesma']['od']:.0f}–{ref['pjesma']['do']:.0f} s → {a.rad}")
    if a.sto in ("kamere", "sve"):
        for p in kamere(a.rad, a.preset):
            print(f"{p.name}: {p.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
