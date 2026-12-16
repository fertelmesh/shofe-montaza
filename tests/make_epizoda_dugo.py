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

M14.2 — „isti auto" kao mjerenje sinkronizacije (M14.1): `zvuk … --auto 0` (SNR u govornom pojasu, dB; `bez` =
bez buke) uz diktafon napravi i zvuk kamera u uvjetima Renaulta 4 (`RAD/_auto/*.wav`): odjek kabine, pojas
mikrofona, AGC, odrezani vrhovi, buka auta (`--buka demand|unutrasnjost|sinteticka`, `--buka-izvor`), veliki
pomaci (−23,4 / +27,9 / +6,1 s) i drift sata (+85 / −97 / +40 ppm), široka kamera ugašena ~3 min prije kraja.
Uz to referenca dobije `teme` (granice tema na početku rečenice, za poglavlja) i `oznake`: u tim trenucima u
kabini „bljesne" (sve kamere: dvije bijele sličice) i diktafon čuje kratki ton 3 kHz — mjerenje u gotovom videu
izravno vidi je li slika s govorom (bljesak naspram tona) i stoje li poglavlja na početku teme. `kamere` tada
uzme zvuk iz `_auto/`, a vrijeme usta i bljeska preračuna satom kamere: t_kamera = (t_diktafon − pomak) × brzina.

M20.1b — `--diktafon-buka 10`: i diktafon snima u kabini (jedan mikrofon za sve) — buka auta (`--buka`, drugi mikrofon
DEMAND TCAR nego kamere) uz SNR u govornom pojasu, pa transkripcija i govornici u lancu idu putem „govor u buci” (M19).
Bez toga je diktafon čist, a buka je samo u kamerama.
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
# M14.2: iste kamere u uvjetima auta (profili zvuka kao mjerenje_sinkro.KAMERE; kraj = prema kraju diktafona,
# kod epizode kraće od 20 min razmjerno kraće)
KAMERE_AUTO = {
    "GOPR0001.MP4": dict(opis="akcijska kamera na armaturi (široka)", pomak=-23.4, ppm=85.0, kraj=-180.0,
                         rt60=0.12, udaljenost_m=0.7, pojas=(120.0, 7000.0), agc_db=6.0, rezanje=None, kanal=1),
    "MVI_0001.MP4": dict(opis="kamera na Marka", pomak=27.9, ppm=-97.0, kraj=12.0,
                         rt60=0.15, udaljenost_m=0.9, pojas=(90.0, 8000.0), agc_db=3.0, rezanje=None, kanal=5),
    "VID_ivan.mp4": dict(opis="Ivanov mobitel na stražnjem sjedalu", pomak=6.1, ppm=40.0, kraj=-9.0,
                         rt60=0.18, udaljenost_m=1.4, pojas=(300.0, 3400.0), agc_db=3.0, rezanje=0.35, kanal=9),
}
AUTO_RUB = 40.0          # s tišine (+ buke) oko diktafona u „svijetu" (kamera uključena prije diktafona)
TON_HZ = 3000.0          # oznaka u diktafonu: kratki ton (kao klapa), u kameri bljesak
TON_S = 0.08
TON_RAZINA = 0.25
BLJESAK_S = 0.08         # dvije sličice na 25 sl/s
OZNAKA_RECENICA_S = 2.0  # oznaka teme: sredina prve rečenice teme od barem 2 s (od prvog glasa) — usred govora,
                         # ne uz početak (prva riječ u transkriptu zna kasniti za glasom, render reže do nje)
GLAS_PRAG_DB = -30.0     # prvi glas = prvi prozor od 10 ms unutar 30 dB od vrha rečenice


def tema_period(trajanje):
    return 180.0 if trajanje < 1800 else 300.0


def prvi_glas(y, s, e):
    """Vrijeme (s) prvog glasa u rečenici [s, e): FLEURS snimke imaju i do sekunde tišine prije prve riječi
    (render je izreže kao stanku). Bez zvuka: s."""
    if y is None:
        return s
    a, b = int(s * SR), int(e * SR)
    L = int(0.01 * SR)
    seg = np.asarray(y[a:b], np.float64)
    n = len(seg) // L
    if n == 0:
        return s
    rms = np.sqrt((seg[: n * L].reshape(n, L) ** 2).mean(axis=1))
    i = int(np.argmax(rms >= rms.max() * 10 ** (GLAS_PRAG_DB / 20)))
    return round(s + i * L / SR, 3)


def u_glasu(y, a, e, prag_db=-25.0, rupa_s=0.25, min_s=0.4, rub_s=0.15):
    """Trenutak blizu sredine [a, e) koji je usred govora, ne u stanci: render reže stanke > 0,3 s između riječi
    (plan.py), pa oznaka u stanci na zarezu FLEURS rečenice ispadne iz gotovog videa (M14.2b2, 1 / 25 u lancu
    60 min). Zvučni dio = prozori od 10 ms unutar 25 dB od vrha, rupe < 0,25 s spojene, barem 0,4 s; oznaka
    ≥ 0,15 s od ruba. Bez zvuka ili bez takvog dijela: sredina."""
    mid = (a + e) / 2
    if y is None:
        return mid
    L = int(0.01 * SR)
    i0 = int(a * SR)
    seg = np.asarray(y[i0:int(e * SR)], np.float64)
    n = len(seg) // L
    if n == 0:
        return mid
    rms = np.sqrt((seg[: n * L].reshape(n, L) ** 2).mean(axis=1))
    glas = rms >= rms.max() * 10 ** (prag_db / 20)
    dijelovi, k = [], 0
    while k < n:
        if not glas[k]:
            k += 1
            continue
        j = k
        while j < n and glas[j]:
            j += 1
        if dijelovi and (k - dijelovi[-1][1]) * 0.01 < rupa_s:
            dijelovi[-1][1] = j
        else:
            dijelovi.append([k, j])
        k = j
    dijelovi = [(a + p * 0.01, a + q * 0.01) for p, q in dijelovi if (q - p) * 0.01 >= min_s]
    if not dijelovi:
        return mid
    s, t = min(dijelovi, key=lambda d: 0.0 if d[0] <= mid <= d[1] else min(abs(d[0] - mid), abs(d[1] - mid)))
    return min(max(mid, s + rub_s), t - rub_s)


def teme_i_oznake(ref, y=None):
    """Granice tema (početak rečenice gdje se mijenja glas, najbliže svakih 3–5 min, ne u pjesmi) → `teme`
    [{od, do, naslov}] u vremenu diktafona, od prvog glasa (kao što Claude uzme vrijeme prve riječi); `oznake`
    [{t, tema, od}] = sredina prve rečenice svake teme (od = početak teme) i sredina duže rečenice na sredini svake teme i u zadnjoj minuti
    (drift je tamo najveći). `y` = diktafon (16 kHz) za prvi glas; bez njega početak rečenice."""
    rec = ref["recenice"]
    p = ref.get("pjesma")
    T = ref["trajanje"]
    u_pjesmi = (lambda t: p and p["od"] - 10 <= t <= p["do"] + 10)
    promjene = [i for i in range(1, len(rec)) if rec[i]["govornik"] != rec[i - 1]["govornik"]
                and not u_pjesmi(rec[i]["s"])] or list(range(1, len(rec)))
    per = tema_period(T)
    granice = [0]
    k = 1
    while k * per < T - per / 2:
        i = min(promjene, key=lambda j: abs(rec[j]["s"] - k * per))
        if rec[i]["s"] - rec[granice[-1]]["s"] >= per / 2:
            granice.append(i)
        k += 1
    glas = [prvi_glas(y, rec[i]["s"], rec[i]["e"]) for i in granice]
    teme = []
    for n, i in enumerate(granice):
        do = glas[n + 1] if n + 1 < len(granice) else T
        teme.append({"od": round(glas[n], 3), "do": round(do, 3), "naslov": f"Tema {n + 1}",
                     "sazetak": f"Razgovor, dio {n + 1}."})
    oznake = []
    for n, i in enumerate(granice):
        kraj = granice[n + 1] if n + 1 < len(granice) else len(rec)
        t = None
        for j in range(i, kraj):
            a = glas[n] if j == i else rec[j]["s"]
            if rec[j]["e"] - a >= OZNAKA_RECENICA_S and not u_pjesmi(rec[j]["s"]):
                t = u_glasu(y, a, rec[j]["e"])
                break
        if t is None:
            t = u_glasu(y, glas[n], rec[i]["e"])
        oznake.append({"t": round(t, 3), "tema": n + 1, "od": round(glas[n], 3)})
    duge = [r for r in rec if r["e"] - r["s"] >= 2.5 and not u_pjesmi(r["s"])]
    ciljevi = [(t["od"] + t["do"]) / 2 for t in teme] + [T - 45.0]
    for c in ciljevi:
        r = min(duge, key=lambda x: abs((x["s"] + x["e"]) / 2 - c), default=None)
        if r is None:
            continue
        t = round(u_glasu(y, r["s"], r["e"]), 3)
        if all(abs(t - o["t"]) > 20 for o in oznake):
            oznake.append({"t": t, "tema": None})
    oznake.sort(key=lambda o: o["t"])
    return teme, oznake


def dodaj_tonove(y, oznake):
    """Kratki ton 3 kHz (5 ms rampe) na svakoj oznaci — „klapa" koju čuje diktafon."""
    n = int(TON_S * SR)
    t = np.arange(n) / SR
    env = np.minimum(1.0, np.minimum(t, TON_S - t) / 0.005)
    ton = (TON_RAZINA * env * np.sin(2 * np.pi * TON_HZ * t)).astype(np.float32)
    for o in oznake:
        i = int(round(o["t"] * SR))
        y[i:i + n] += ton[:max(0, len(y) - i)]
    return y


def kraj_kamere(kraj, trajanje):
    return kraj if trajanje >= 1200 else kraj * trajanje / 1200


def zvuk_kamera_auto(rad, y, ref, snr_db, buka="demand", izvor=None, sjeme=3, ispis=print):
    """Zvuk triju kamera u autu (16 kHz WAV u RAD/_auto/) iz diktafona y; vrati istinu {ime: {pomak, brzina…}}."""
    import make_buka_auta as MB
    import mjerenje_sinkro as MS
    out_dir = Path(rad) / "_auto"
    out_dir.mkdir(parents=True, exist_ok=True)
    rub = np.zeros(int(AUTO_RUB * SR), np.float32)
    w = np.concatenate([rub, y.astype(np.float32), rub])
    T = len(y) / SR
    rec_w = [{"s": r["s"] + AUTO_RUB, "e": r["e"] + AUTO_RUB} for r in ref["recenice"]]
    istina = {}
    for i, (ime, k) in enumerate(KAMERE_AUTO.items()):
        h, d0 = MS.odjek(k["rt60"], k["udaljenost_m"], sjeme + 10 * i)
        x = MS.konvolucija(w, h)
        x = x / (np.abs(x).max() + 1e-9) * 0.5
        buka_opis = None
        if snr_db is not None:
            b, buka_opis = MS.buka_izvor(buka, k["kanal"], izvor, len(w) / SR, sjeme + i)
            b = MB.razvuci(b, len(x), sjeme + 100 * (i + 1))
            akt = MS.aktivni_uzorak(x, rec_w)
            uz = b[: len(akt)] if len(b) >= len(akt) else b
            sk = np.sqrt(MS.snaga_pojas(akt) / max(MS.snaga_pojas(uz), 1e-20) / 10 ** (snr_db / 10))
            x = x + b * np.float32(sk)
        x = MS.pojas(x, *k["pojas"])
        x = x * MS.agc(len(x), k["agc_db"], sjeme + 7 * i)
        x = x / (np.sqrt(np.mean(x[:: 7].astype(np.float64) ** 2)) + 1e-9) * 0.1
        if k["rezanje"]:
            x = np.tanh(x / k["rezanje"]).astype(np.float32) * k["rezanje"]
        brzina = 1 + k["ppm"] * 1e-6
        od_m = k["pomak"]
        do_m = min(T + kraj_kamere(k["kraj"], T), T + AUTO_RUB - 1.0)
        trajanje = (do_m - od_m) * brzina
        z = MS.preuzorkuj(x, AUTO_RUB + od_m, brzina, trajanje)
        _wav(out_dir / (Path(ime).stem + ".wav"), z)
        istina[ime] = {"opis": k["opis"], "pomak": od_m, "brzina": brzina, "ppm": k["ppm"], "od": round(od_m, 3),
                       "do": round(do_m, 3), "trajanje_datoteke": round(trajanje, 3), "snr_db": snr_db,
                       "buka": buka_opis, "kasnjenje_zvuka_ms": round(d0 * 1000, 2)}
        ispis(f"  {ime}: {od_m:+.1f} s, {k['ppm']:+.0f} ppm, {trajanje / 60:.1f} min"
              + (f", buka {snr_db} dB ({buka_opis})" if snr_db is not None else ", bez buke"), flush=True)
    return istina


DIKTAFON_KANAL = 13      # M20.1b: drugi mikrofon DEMAND TCAR nego kamere (1, 5, 9) — druga točka kabine
DIKTAFON_VRH = 0.9       # buka auta je većinom ispod 300 Hz: uz SNR u govornom pojasu cijeli signal se smanji ispod 0 dBFS


def buka_diktafona(y, ref, snr_db, buka="demand", izvor=None, sjeme=7, ispis=print):
    """M20.1b: diktafon u kabini — buka auta (`buka`, mikrofon DIKTAFON_KANAL) uz SNR u govornom pojasu (300–3400 Hz)
    mjeren na govoru rečenica, kao kamere (zvuk_kamera_auto) i buka.yml. Cijeli signal se po potrebi smanji
    (bez rezanja vrhova) — kao diktafon s nižim pojačanjem. → (y s bukom, opis)."""
    import make_buka_auta as MB
    import mjerenje_sinkro as MS
    y = np.asarray(y, np.float32)
    b, opis = MS.buka_izvor(buka, DIKTAFON_KANAL, izvor, len(y) / SR, sjeme + 13)
    b = MB.razvuci(b, len(y), sjeme + 1300)
    akt = MS.aktivni_uzorak(y, ref["recenice"])
    uz = b[: len(akt)] if len(b) >= len(akt) else b
    sk = np.sqrt(MS.snaga_pojas(akt) / max(MS.snaga_pojas(uz), 1e-20) / 10 ** (snr_db / 10))
    z = y + b * np.float32(sk)
    vrh = float(np.abs(z).max())
    if vrh > DIKTAFON_VRH:
        z = z * np.float32(DIKTAFON_VRH / vrh)
    ispis(f"  {GLAVNI}: buka {snr_db:g} dB u govornom pojasu ({opis}), "
          f"razina × {min(1.0, DIKTAFON_VRH / max(vrh, 1e-9)):.2f}", flush=True)
    return z.astype(np.float32), opis


LICA = {"A":((140, 170, 215), (40, 50, 60), (150, 80, 60)), "B": ((120, 150, 200), (30, 60, 110), (70, 110, 60)),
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


def zvuk(rad, minuta=60.0, sjeme=7, govor="espeak", izvor=None, auto=False, snr_db=None, buka="demand",
         buka_izvor=None, diktafon_snr=None):
    """Diktafon (48 kHz) + referenca.json. Pjesma se umetne u stanku iza rečenice najbliže polovici.
    `govor` espeak = sintetski glas (make_dugi_govor, treba espeak-ng); fleurs = pravi hrvatski govor iz FLEURS-a
    (make_fleurs_razgovor.napravi_epizodu, skida se s HuggingFacea u `izvor`; M7.5b4c3c).
    `diktafon_snr` (M20.1b): i diktafon snima u kabini — buka auta i u njemu (kamere se rade iz čistog govora i
    imaju svoju buku, kao do sada), pa transkripcija i govornici idu putem „govor u buci” (M19)."""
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
    ref.update(trajanje=round(len(y) / SR, 2), recenice=rec, pjesma=pjesma)
    if auto:
        ref["teme"], ref["oznake"] = teme_i_oznake(ref, y)
        y = dodaj_tonove(y, ref["oznake"])
        ref["kamere"] = zvuk_kamera_auto(rad, y, ref, snr_db, buka, buka_izvor, sjeme)
        ref["auto"] = {"snr_db": snr_db, "buka": buka}
    if diktafon_snr is not None:
        y, opis = buka_diktafona(y, ref, diktafon_snr, buka, buka_izvor, sjeme)
        ref["diktafon_buka"] = {"snr_db": diktafon_snr, "buka": opis, "kanal": DIKTAFON_KANAL}
    _wav(tmp / "dikt16.wav", y)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp / "dikt16.wav"), "-ar", "48000",
                    "-c:a", "pcm_s16le", str(snim / GLAVNI)], check=True)
    ref.update(glavni=GLAVNI, govornici={"1": "Marko", "2": "Ivan"})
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


def sendcmd(usta, govori, pomak, trajanje, sjeme, brzina=1.0):
    """Naredbe za drawbox po vremenu u datoteci kamere: usta se otvaraju i zatvaraju ~5× u sekundi dok govori.
    Vrijeme u datoteci = (vrijeme diktafona − pomak) × brzina (sat kamere, M14.2)."""
    rnd = random.Random(sjeme)
    redci = []
    for g, x, y, w, h_zatv, h_otv in usta:
        for a, b in govori[g]:
            a, b = (a - pomak) * brzina, (b - pomak) * brzina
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


def bljesak_filter(oznake, pomak, brzina, trajanje):
    """Bijela slika preko cijelog kadra na svakoj oznaci (vrijeme sata kamere), dvije sličice; početak se
    zaokruži na najbližu sličicu (±20 ms). '' kad nijedna oznaka nije u datoteci."""
    dijelovi = []
    for o in oznake:
        t = (o["t"] - pomak) * brzina
        if 0 < t < trajanje - 1:
            a = t - 0.5 / FPS
            dijelovi.append(f"between(t,{a:.3f},{a + BLJESAK_S:.3f})")
    if not dijelovi:
        return ""
    return f"drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='{'+'.join(dijelovi)}'"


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
    auto = (ref.get("kamere") or {}).get(ime)     # M14.2: pomak, drift i kraj iz zvuka kamere u autu
    zvuk_auto = Path(rad) / "_auto" / (Path(ime).stem + ".wav")
    if auto:
        pomak, brzina = auto["pomak"], auto["brzina"]
        trajanje = round(auto["trajanje_datoteke"], 3)
    else:
        pomak, brzina = k["pomak"], 1.0
        kraj = total + 1.0 if k["kraj"] is None else total + k["kraj"]
        trajanje = round(kraj - pomak, 3)
    usta = _pozadina(k, tmp / "bg.png")
    (tmp / "usta.cmd").write_text(sendcmd(usta, _govori(ref), pomak, trajanje, len(ime), brzina), encoding="utf-8")
    shutil.copy(FONT, tmp / "f.ttf")
    fs = 34 if k["w"] > k["h"] else 40
    boxes = ",".join(f"drawbox@{g}=x={x}:y={y - hz // 2}:w={w}:h={hz}:color={USTA}:t=fill"
                     for g, x, y, w, hz, _ in usta)
    px, py, pw, ph = prozor(k)
    vf = (f"[0:v][2:v]overlay=x={px}:y={py}:shortest=1,sendcmd=f=usta.cmd,{boxes},"
          f"drawtext=fontfile=f.ttf:text='{k['oznaka']}  %{{pts\\:hms}}':x=30:y=26:fontsize={fs}:"
          f"fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=8")
    bljesak = bljesak_filter(ref.get("oznake") or [], pomak, brzina, trajanje)
    if bljesak:
        vf += "," + bljesak
    # zvuk kamere: diktafon od trenutka kad je kamera krenula (prije diktafona: tišina), boja mikrofona + šum
    dikt = str((snim / GLAVNI).resolve())
    if auto:
        if not zvuk_auto.exists():
            raise SystemExit(f"nema {zvuk_auto} — prvo: make_epizoda_dugo.py zvuk {rad} --auto …")
        a_in = ["-i", str(zvuk_auto.resolve())]
        af = "[1:a]anull[a]"
    elif pomak >= 0:
        a_in = ["-ss", f"{pomak:.3f}", "-i", dikt]
        af = f"[1:a]{_audio_filter(k['zvuk'])},volume=0.7[g]"
    else:
        a_in = ["-i", dikt]
        ms = int(round(-pomak * 1000))
        af = f"[1:a]adelay={ms}:all=1,{_audio_filter(k['zvuk'])},volume=0.7[g]"
    if not auto:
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
    ap.add_argument("--auto", metavar="SNR",
                    help="M14.2: kamere u uvjetima auta — SNR buke u govornom pojasu (dB) ili 'bez'; uz to teme i "
                         "oznake (bljesak + ton)")
    ap.add_argument("--buka", default="demand",
                    help="--auto / --diktafon-buka: demand (snimka auta), unutrasnjost ili sinteticka")
    ap.add_argument("--buka-izvor", default="demand_izvor", help="--buka demand: mapa DEMAND TCAR")
    ap.add_argument("--diktafon-buka", metavar="SNR",
                    help="M20.1b: buka auta i u diktafonu — SNR u govornom pojasu (dB, npr. 10) ili 'bez' (čist)")
    a = ap.parse_args()
    if a.sto in ("zvuk", "sve"):
        snr = None if a.auto in (None, "bez") else float(a.auto)
        d_snr = None if a.diktafon_buka in (None, "", "bez") else float(a.diktafon_buka)
        ref = zvuk(a.rad, a.minuta, a.sjeme, a.govor, a.izvor, auto=a.auto is not None, snr_db=snr, buka=a.buka,
                   buka_izvor=a.buka_izvor, diktafon_snr=d_snr)
        print(f"diktafon {ref['trajanje'] / 60:.1f} min, {len(ref['recenice'])} rečenica, "
              f"pjesma {ref['pjesma']['od']:.0f}–{ref['pjesma']['do']:.0f} s"
              + (f", buka {d_snr:g} dB" if d_snr is not None else "") + f" → {a.rad}")
        if a.auto is not None:
            print(f"auto: {len(ref['teme'])} tema, {len(ref['oznake'])} oznaka (bljesak + ton)")
    if a.sto in ("kamere", "sve"):
        for p in kamere(a.rad, a.preset):
            print(f"{p.name}: {p.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
