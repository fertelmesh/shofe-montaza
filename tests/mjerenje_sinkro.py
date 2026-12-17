"""M14.1: sinkronizacija tri izvora (sinkro.py) na PRAVOM govoru u uvjetima Renaulta 4 — mjerenje.

Do sada (M4.1) je sinkro.py provjeren na sintetskom govoru s čistim pomakom ±10 s. Ovdje se iz dugog govora
(FLEURS hr razgovor, `make_fleurs_razgovor.py`, u CI-ju; lokalno bilo koji govor.wav + referenca.json, npr.
`make_dugi_govor.py`) složi „snimanje u autu" s poznatom istinom:

  glavni.wav   zasebni zvuk (lav mikrofon): čist govor, 48 kHz WAV                   → vremenska crta epizode
  kamera1.mp4  „akcijska kamera" na armaturi: uključena PRIJE glavnog (pomak −23,4 s), sat brži +85 ppm,
               ugašena ~3 min prije kraja; odjek male kabine (RT60 ≈ 0,12 s), pojas 120–7000 Hz, AGC
               (pojačanje pluta ±6 dB), buka auta (DEMAND TCAR kanal 1 ili sintetska unutrašnjost)
  kamera2.mp4  „mobitel" na stražnjem sjedalu: uključen 27,9 s NAKON glavnog, sat sporiji −97 ppm, radi
               ~12 s dulje od glavnog; jači odjek (RT60 ≈ 0,18 s), pojas 300–3400 Hz, meko odrezani vrhovi,
               buka auta (drugi kanal / drugo mjesto iste vožnje)
Kamere su prave MP4 datoteke (sitna slika 1 sl/s + AAC 48 kHz), pa ide isti put kao kod Marka (ffmpeg, AAC
kašnjenje kodera). Buka je zadana kao SNR u govornom pojasu 300–3400 Hz (kao make_buka_auta.py, M7.5d).

Mjerenje: sinkro.sync na tri datoteke → za svaku kameru u svakoj minuti crte glavnog (gdje kamera snima)
pogreška = izračunato vrijeme u datoteci kamere − pravo vrijeme (ms). Cilj ≤ 1 kadar (33 ms) u svakoj minuti,
i drift izmjeren (ppm). Uz to: sigurnost, složni prozori, vrijeme računanja.

  python tests/mjerenje_sinkro.py napravi GOVOR_DIR IZLAZ --snr 5 [--buka demand|unutrasnjost|sinteticka]
                                   [--izvor demand_izvor] [--sjeme 3]
  python tests/mjerenje_sinkro.py mjeri IZLAZ [IZLAZ ...]      → IZLAZ/mjerenje.json (+ sinkro.png), tablica
  python tests/mjerenje_sinkro.py tablica IZLAZ [IZLAZ ...] [--md]
Exit 1 kad neka kamera na razini s ciljem (SNR ≥ --cilj-snr, zadano 0 dB) promaši više od 33 ms.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_buka_auta as MB  # noqa: E402

SR = 16000                 # govor i obrada (FLEURS je 16 kHz)
SR_IZLAZ = 48000           # kamere i snimač snimaju na 48 kHz
KADAR_MS = 1000 / 30       # cilj: najviše jedan kadar na 30 sl/s
CILJ_SNR_DB = 0.0          # razine s ciljem; ispod (−5 dB) samo zapis
SVAKIH_S = 60.0            # pogreška se mjeri u svakoj minuti crte glavnog

# Kamere: pomak (s, gdje na crti glavnog počinje datoteka), drift (ppm), kraj prema kraju glavnog (s; negativno =
# ugašena prije), odjek, pojas, AGC, odrezani vrhovi, DEMAND kanal (TCAR ima 16 mikrofona u istom autu).
KAMERE = {
    "kamera1.mp4": {"opis": "akcijska kamera na armaturi", "pomak": -23.4, "ppm": 85.0, "kraj": -180.0,
                    "rt60": 0.12, "udaljenost_m": 0.7, "pojas": (120.0, 7000.0), "agc_db": 6.0, "rezanje": None,
                    "kanal": 1},
    "kamera2.mp4": {"opis": "mobitel na stražnjem sjedalu", "pomak": 27.9, "ppm": -97.0, "kraj": 12.0,
                    "rt60": 0.18, "udaljenost_m": 1.4, "pojas": (300.0, 3400.0), "agc_db": 3.0, "rezanje": 0.35,
                    "kanal": 9},
}
RUB_S = 30.0               # glavni počinje RUB_S nakon početka govora (kamera1 je uključena prije njega)
BRZINA_ZVUKA = 343.0


# --------------------------------------------------------------------------------------------------- zvuk
def odjek(rt60, udaljenost_m, sjeme):
    """Impulsni odziv male kabine: izravni zvuk (s kašnjenjem puta) + rane refleksije od stakla i krova
    (1–6 ms) + eksponencijalno gušeni šum s RT60. Izravni zvuk ima najveći vrh."""
    rng = np.random.default_rng(sjeme)
    n = int(rt60 * 1.2 * SR)
    h = np.zeros(n, np.float64)
    d0 = udaljenost_m / BRZINA_ZVUKA
    h[int(round(d0 * SR))] = 1.0
    for _ in range(6):
        d = d0 + rng.uniform(0.001, 0.006)
        h[int(d * SR)] += rng.uniform(0.25, 0.6) * rng.choice([-1, 1])
    t = np.arange(n) / SR
    rep = rng.standard_normal(n) * np.exp(-6.9 * t / rt60) * (t > d0 + 0.002)
    h += 0.35 * rep / (np.sqrt(np.sum(rep ** 2)) + 1e-12)
    return h, d0


def konvolucija(x, h, blok=1 << 18):
    """x * h preko FFT-a u blokovima (overlap-add), dužina = len(x)."""
    x = np.asarray(x, np.float32)
    m = len(h)
    n = 1 << int(np.ceil(np.log2(blok + m)))
    H = np.fft.rfft(h, n)
    out = np.zeros(len(x) + m, np.float32)
    for a in range(0, len(x), blok):
        y = np.fft.irfft(np.fft.rfft(x[a:a + blok], n) * H, n)[: min(blok, len(x) - a) + m - 1]
        out[a:a + len(y)] += y.astype(np.float32)
    return out[: len(x)]


def pojas(x, od, do, blok=1 << 20):
    """Pojasni filtar u blokovima s preklapanjem (dugi signal; mekani rub od 1/6 oktave)."""
    x = np.asarray(x, np.float32)
    rub = 1 << 12
    out = np.empty_like(x)
    for a in range(0, len(x), blok):
        lo, hi = max(0, a - rub), min(len(x), a + blok + rub)
        seg = x[lo:hi]
        X = np.fft.rfft(seg)
        f = np.fft.rfftfreq(len(seg), 1 / SR)
        g = np.clip(np.log2(np.maximum(f, 1) / od) * 6 + 1, 0, 1) * np.clip(np.log2(do / np.maximum(f, 1)) * 6 + 1, 0, 1)
        y = np.fft.irfft(X * g, len(seg)).astype(np.float32)
        out[a:min(len(x), a + blok)] = y[a - lo: a - lo + min(blok, len(x) - a)]
    return out


def snaga_pojas(x):
    X = np.abs(np.fft.rfft(np.asarray(x, np.float64))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return float(X[(f >= MB.GOVORNI_POJAS[0]) & (f <= MB.GOVORNI_POJAS[1])].sum() / len(x) ** 2)


def aktivni_uzorak(x, recenice, najvise_s=300.0):
    """Do `najvise_s` s govora iz rečenica (bez stanki unutar rečenice) — za SNR bez FFT-a cijelog sata."""
    dijelovi, ukupno = [], 0
    korak = max(1, len(recenice) // 60)
    for r in recenice[::korak]:
        y = x[int(r["s"] * SR):int(r["e"] * SR)]
        if len(y):
            vrh = float(np.abs(y).max())
            y = y[np.abs(y) > vrh * 10 ** (-40 / 20)] if vrh > 0 else y[:0]
            dijelovi.append(y)
            ukupno += len(y)
        if ukupno >= najvise_s * SR:
            break
    return np.concatenate(dijelovi) if dijelovi else x[:0]


def buka_izvor(vrsta, kanal, izvor, trajanje_s, sjeme):
    """→ (buka RMS 1, opis). DEMAND TCAR (CI) ili sintetska; lokalno bez interneta pada na sintetsku unutrašnjost,
    u CI-ju (M21.1b6) prekid umjesto tihe zamjene (`make_buka_auta.demand_ili_zamjena`)."""
    if vrsta == "demand":
        d = MB.demand_ili_zamjena(Path(izvor) if izvor else Path("demand_izvor"), kanal,
                                  zamjena_opis="sintetska unutrašnjost auta")
        if d:
            b, ime = d
            return b, f"{MB.DEMAND_IZVOR.split(' (')[0]} {Path(ime).name}"
        vrsta = "unutrasnjost"
    if vrsta == "sinteticka":
        return MB.buka_sinteticka(min(trajanje_s, 300.0), sjeme), "sintetska (motor + cesta + vjetar)"
    return MB.buka_unutrasnjost(min(trajanje_s, 300.0), sjeme), "sintetska unutrašnjost (spektar kao DEMAND TCAR)"


def agc(n, dubina_db, sjeme):
    """Automatsko pojačanje kamere: glasnoća pluta sporo (periodi 20–60 s), ±dubina_db."""
    if not dubina_db:
        return np.ones(n, np.float32)
    rng = np.random.default_rng(sjeme)
    t = np.arange(0, n + SR, SR) / 1.0
    db = sum(np.sin(2 * np.pi * t / rng.uniform(20, 60) + rng.uniform(0, 6)) for _ in range(3)) / 3 * dubina_db
    return (10 ** (np.interp(np.arange(n) / SR, t, db) / 20)).astype(np.float32)


def preuzorkuj(w, pocetak_s, brzina, trajanje_s, blok_s=60.0):
    """Kamera sa svojim satom: uzorak n datoteke = svijet u trenutku pocetak + n/(SR·brzina)."""
    n = int(trajanje_s * SR)
    out = np.zeros(n, np.float32)
    idx = np.arange(len(w))
    for a in range(0, n, int(blok_s * SR)):
        b = min(n, a + int(blok_s * SR))
        t = (pocetak_s + np.arange(a, b) / (SR * brzina)) * SR
        lo, hi = max(0, int(t[0]) - 2), min(len(w), int(t[-1]) + 3)
        out[a:b] = np.interp(t, idx[lo:hi], w[lo:hi], left=0.0, right=0.0)
    return out


def pisi(put, x, sr=SR):
    """WAV/MP4 iz float32 16 kHz: preuzorkovano na 48 kHz; MP4 dobije sićušnu sliku (1 sl/s) i AAC."""
    put = Path(put)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-"]
    if put.suffix == ".mp4":
        dur = len(x) / sr
        cmd += ["-f", "lavfi", "-i", f"color=c=0x303038:s=64x36:r=1:d={dur:.3f}",
                "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "96k", "-ar", str(SR_IZLAZ), "-shortest", str(put)]
    else:
        cmd += ["-ar", str(SR_IZLAZ), "-c:a", "pcm_s16le", str(put)]
    subprocess.run(cmd, input=pcm, check=True)


# --------------------------------------------------------------------------------------------------- napravi
def napravi(govor_dir, izlaz, snr_db, buka="demand", izvor=None, sjeme=3, kamere=None):
    """Glavni + dvije kamere iz govor.wav (+ referenca.json) → IZLAZ s istina.json. `snr_db` None = bez buke."""
    govor_dir, izlaz = Path(govor_dir), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    w = MB.citaj_wav(govor_dir / "govor.wav").astype(np.float32)
    T = len(w) / SR
    kamere = kamere or KAMERE
    pocetak = RUB_S                                  # glavni = svijet [RUB_S, T − RUB_S]
    traj_glavni = T - 2 * RUB_S
    if traj_glavni < 120:
        raise SystemExit(f"govor je prekratak ({T:.0f} s) — treba barem {2 * RUB_S + 120:.0f} s")
    glavni = w[int(pocetak * SR): int(pocetak * SR) + int(traj_glavni * SR)]
    pisi(izlaz / "glavni.wav", glavni)
    istina = {"glavni": "glavni.wav", "trajanje_glavnog": round(traj_glavni, 3), "snr_db": snr_db, "buka": None,
              "izvor_govora": ref.get("izvor") or ref.get("govor") or "govor", "kamere": {}}
    for i, (ime, k) in enumerate(kamere.items()):
        h, d0 = odjek(k["rt60"], k["udaljenost_m"], sjeme + 10 * i)
        x = konvolucija(w, h)
        x = x / (np.abs(x).max() + 1e-9) * 0.5
        podaci = {}
        if snr_db is not None:
            b, opis = buka_izvor(buka, k["kanal"], izvor, T, sjeme + i)
            b = MB.razvuci(b, len(x), sjeme + 100 * (i + 1))
            akt = aktivni_uzorak(x, ref["recenice"])
            # buka na govornom pojasu: snaga u pojasu iz uzorka buke iste duljine kao uzorak govora
            uz = b[: len(akt)] if len(b) >= len(akt) else b
            sk = np.sqrt(snaga_pojas(akt) / max(snaga_pojas(uz), 1e-20) / 10 ** (snr_db / 10))
            x = x + b * np.float32(sk)
            podaci = {"izvor_buke": opis,
                      "snr_siroko_db": round(float(20 * np.log10(MB._rms(akt) / (MB._rms(b) * sk))), 1)}
            istina["buka"] = opis if not istina["buka"] else f"{istina['buka']}; {opis.split()[-1]}"
        x = pojas(x, *k["pojas"])
        x = x * agc(len(x), k["agc_db"], sjeme + 7 * i)
        x = x / (np.sqrt(np.mean(x[:: 7].astype(np.float64) ** 2)) + 1e-9) * 0.1     # razina kamere −20 dBFS
        if k["rezanje"]:
            x = np.tanh(x / k["rezanje"]).astype(np.float32) * k["rezanje"]
        brzina = 1 + k["ppm"] * 1e-6
        # datoteka: od svijeta pocetak+pomak do kraja glavnog + kraj (na crti glavnog), u vremenu sata kamere
        od_m = k["pomak"]
        do_m = traj_glavni + (k["kraj"] if traj_glavni > 600 else k["kraj"] * traj_glavni / 1200)
        do_m = min(do_m, T - pocetak - 1.0)
        trajanje = (do_m - od_m) * brzina
        y = preuzorkuj(x, pocetak + od_m, brzina, trajanje)
        pisi(izlaz / ime, y)
        istina["kamere"][ime] = {"opis": k["opis"], "pomak": od_m, "brzina": brzina, "ppm": k["ppm"],
                                 "od": round(od_m, 3), "do": round(do_m, 3), "rt60": k["rt60"],
                                 "kasnjenje_zvuka_ms": round(d0 * 1000, 2), "pojas": list(k["pojas"]),
                                 "agc_db": k["agc_db"], "rezanje": k["rezanje"], **podaci}
    (izlaz / "istina.json").write_text(json.dumps(istina, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{izlaz}: glavni {traj_glavni / 60:.1f} min, kamere "
          + ", ".join(f"{n} {v['pomak']:+.1f} s {v['ppm']:+.0f} ppm" for n, v in istina["kamere"].items())
          + (f", buka {snr_db} dB u govornom pojasu ({istina['buka']})" if snr_db is not None else ", bez buke"),
          flush=True)
    return istina


# --------------------------------------------------------------------------------------------------- mjeri
def pogreske(procjena, istina, korak=SVAKIH_S):
    """Pogreška (ms) izračunatog vremena u datoteci kamere u svakoj minuti crte glavnog gdje kamera snima.
    Istina je SLIKA (usne): zvuk do mikrofona kamere putuje još 2–4 ms (udaljenost), a slika ne — to kašnjenje
    sinkro.py ne može znati, pa je uključeno u pogrešku (iznosom je daleko ispod kadra)."""
    od = max(0.0, istina["od"]) + 1.0
    do = min(istina["trajanje_glavnog"], istina["do"]) - 1.0
    ts = np.unique(np.concatenate([np.arange(np.ceil(od / korak) * korak, do, korak), [od, do]]))
    pravo = (ts - istina["pomak"]) * istina["brzina"]
    izr = (ts - procjena["pomak"]) * procjena.get("brzina", 1.0)
    return ts, (izr - pravo) * 1000


def mjeri(mapa, crtaj=True):
    sys.path.insert(0, str(SCRIPTS))
    import sinkro as S

    mapa = Path(mapa)
    istina = json.loads((mapa / "istina.json").read_text(encoding="utf-8"))
    datoteke = [mapa / istina["glavni"]] + [mapa / n for n in istina["kamere"]]
    t0 = time.time()
    data, envs, _ = S.sync(datoteke, log=lambda *_: None)
    sekundi = time.time() - t0
    if crtaj:
        S.draw_png(data, envs, mapa / "sinkro.png")
    rez = {"snr_db": istina["snr_db"], "buka": istina["buka"], "trajanje_glavnog": istina["trajanje_glavnog"],
           "glavni": data["glavni"], "sekundi": round(sekundi, 1), "kamere": {}}
    for ime, ist in istina["kamere"].items():
        e = next(x for x in data["izvori"] if x["ime"] == ime)
        r = {"sigurnost": e["sigurnost"], "pronaden": e.get("pronaden", False),
             "pomak_pravi": ist["pomak"],
             "pomak": e.get("pomak"), "ppm_pravi": ist["ppm"], "ppm": e.get("drift_ppm"),
             "slozni": e.get("slozni"), "prozora": e.get("ukupno"), "z": e.get("z"),
             "snr_siroko_db": ist.get("snr_siroko_db")}
        if e.get("pronaden"):
            ts, err = pogreske(e, dict(ist, trajanje_glavnog=istina["trajanje_glavnog"]))
            r.update(najveca_ms=round(float(np.abs(err).max()), 2), srednja_ms=round(float(np.abs(err).mean()), 2),
                     po_minuti_ms=[round(float(v), 1) for v in err], minute=[round(float(t), 1) for t in ts],
                     ppm_greska=round(float(e["drift_ppm"] - ist["ppm"]), 1))
            r["unutar_kadra"] = bool(np.abs(err).max() <= KADAR_MS)
        else:
            r.update(najveca_ms=None, unutar_kadra=False)
        rez["kamere"][ime] = r
    (mapa / "mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    return rez


def _snr_txt(v):
    return "bez buke" if v is None else f"{v:g} dB"


def tablica(rezultati, md=False):
    redci = []
    zag = ["buka (govorni pojas)", "kamera", "sigurnost", "prozora", "pomak greška ms", "najveća ms",
           "srednja ms", "drift ppm (pravi)", "≤ 1 kadar"]
    for rez in sorted(rezultati, key=lambda r: -1e9 if r["snr_db"] is None else -r["snr_db"]):
        for ime, k in rez["kamere"].items():
            pg = (k["pomak"] - k["pomak_pravi"]) * 1000 if k.get("pomak") is not None else None
            redci.append([_snr_txt(rez["snr_db"]), ime, k["sigurnost"], f"{k.get('slozni')}/{k.get('prozora')}",
                          "—" if pg is None else f"{pg:+.1f}",
                          "—" if k.get("najveca_ms") is None else f"{k['najveca_ms']:.1f}",
                          "—" if k.get("srednja_ms") is None else f"{k['srednja_ms']:.1f}",
                          f"{k['ppm'] if k.get('ppm') is not None else '—'} ({k['ppm_pravi']:+g})",
                          "✅" if k["unutar_kadra"] else "❌"])
    if md:
        out = ["| " + " | ".join(zag) + " |", "|" + "---|" * len(zag)]
        out += ["| " + " | ".join(r) + " |" for r in redci]
    else:
        sir = [max(len(z), *(len(r[i]) for r in redci)) for i, z in enumerate(zag)] if redci else [len(z) for z in zag]
        out = ["  ".join(z.ljust(s) for z, s in zip(zag, sir))]
        out += ["  ".join(c.ljust(s) for c, s in zip(r, sir)) for r in redci]
    if rezultati:
        r0 = rezultati[0]
        out.append("")
        buka = next((r["buka"] for r in rezultati if r.get("buka")), "—")
        out.append(f"Glavni {r0['trajanje_glavnog'] / 60:.1f} min; buka: {buka}; "
                   f"računanje {', '.join(str(r['sekundi']) + ' s' for r in rezultati)}; cilj ≤ {KADAR_MS:.1f} ms "
                   f"(1 kadar) u svakoj minuti za SNR ≥ {CILJ_SNR_DB:g} dB")
    return "\n".join(out)


def prolazi(rezultati, cilj_snr=CILJ_SNR_DB):
    return all(k["unutar_kadra"] for r in rezultati if r["snr_db"] is None or r["snr_db"] >= cilj_snr
               for k in r["kamere"].values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("napravi")
    n.add_argument("govor_dir")
    n.add_argument("izlaz")
    n.add_argument("--snr", default="bez", help="SNR u govornom pojasu (dB) ili 'bez'")
    n.add_argument("--buka", default="demand", choices=["demand", "unutrasnjost", "sinteticka"])
    n.add_argument("--izvor", help="mapa za DEMAND TCAR zip (predmemorija)")
    n.add_argument("--sjeme", type=int, default=3)
    m = sub.add_parser("mjeri")
    m.add_argument("mape", nargs="+")
    m.add_argument("--cilj-snr", type=float, default=CILJ_SNR_DB)
    m.add_argument("--md", help="tablica u Markdownu i u ovu datoteku (npr. $GITHUB_STEP_SUMMARY)")
    t = sub.add_parser("tablica")
    t.add_argument("mape", nargs="+")
    t.add_argument("--cilj-snr", type=float, default=CILJ_SNR_DB)
    t.add_argument("--md", help="i u ovu datoteku kao Markdown")
    a = ap.parse_args(argv)
    if a.cmd == "napravi":
        napravi(a.govor_dir, a.izlaz, None if a.snr == "bez" else float(a.snr), a.buka, a.izvor, a.sjeme)
        return 0
    if a.cmd == "mjeri":
        rez = [mjeri(p) for p in a.mape]
    else:
        rez = [json.loads((Path(p) / "mjerenje.json").read_text(encoding="utf-8")) for p in a.mape]
    print(tablica(rez))
    if a.md:
        with open(a.md, "a", encoding="utf-8") as f:
            f.write("## Sinkronizacija tri izvora na pravom govoru (M14.1)\n\n" + tablica(rez, md=True) + "\n\n")
    ok = prolazi(rez, a.cilj_snr)
    print("\nCILJ " + ("DOSEGNUT" if ok else "NIJE DOSEGNUT"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
