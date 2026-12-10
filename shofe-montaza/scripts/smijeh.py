"""Smijeh i pljesak iz zvuka (M16.3) — za kartu videa.

  python smijeh.py shofe_projekt          → ispiše smijeh i pljesak u source.mp4 (analyze.py ih upiše u analiza.json)

Iz teksta se smijeh ne vidi (whisper ga ne piše), a baš je on znak poante. Zato analyze.py pusti isti mali model
oznaka zvuka kao nastupi.py (CED-tiny, AudioSet, Apache-2.0, 6 MB) preko cijele snimke u prozorima od PROZOR s
(korak KORAK s) i uzme vjerojatnost oznaka „smijeh" (Laughter, Giggle, Snicker, Belly laugh, Chuckle…) i
„pljesak" (Clapping, Cheering, Applause). Dio počne kad vjerojatnost prijeđe PRAG, traje dok je iznad
PRAG × NASTAVAK; rupe kraće od SPOJI se spajaju. Pragovi su izmjereni na pravim sastancima sa smijehom
(AMI, CC BY 4.0; tests/mjerenje_smijeha.py, smijeh.yml, ODLUKE.md 2026-12-10).

analiza.json "zvukovi": [{"vrsta": "smijeh"|"pljesak", "od", "do", "sigurnost", "iza": id odsječka prije}].
Model se skida pri prvom pokretanju (isti kao za nastupe). SHOFE_ZVUKOVI=0 isključi, `ako_postoji` = samo ako je
model već skinut (testovi), bez toga se skine.
"""
import os
import sys
import time
from pathlib import Path

import numpy as np

SR = 16000
# Izmjereno na AMI (smijeh.yml, 96 min, 188 smijeha): prozor 4 s / korak 1 s je bitno precizniji od 2 s / 0,5 s
# i 1 s / 0,5 s (91 % naspram 73 % i 55 % uz isti odziv) — model je učen na 10 s isječcima, kratki prozor
# ga zbunjuje. Model smijehu pod govorom daje malu vjerojatnost, zato je prag nizak.
PROZOR = 4.0       # s zvuka koje model gleda odjednom (isto kao nastupi.py)
KORAK = 1.0        # s između prozora
NASTAVAK = 0.6     # dio traje dok je vjerojatnost ≥ PRAG × NASTAVAK
SPOJI = 1.0        # s: kraće rupe između dva komada iste vrste se spajaju
PRAG = {"smijeh": 0.10, "pljesak": 0.40}

# AudioSet indeksi (class_labels_indices.csv uz model; isti poredak kao u nastupi.py)
GRUPE = {
    "smijeh": (16, 17, 18, 19, 20, 21),   # Laughter, Baby laughter, Giggle, Snicker, Belly laugh, Chuckle/chortle
    "pljesak": (63, 66, 67),              # Clapping, Cheering, Applause
}
VRSTE = tuple(GRUPE)


def vjerojatnosti_oznaka(samples, at, prozor=PROZOR, korak=KORAK, idx=None):
    """Po prozoru vjerojatnost svake oznake AudioSeta iz `idx` (None = svih 527) → (n, len(idx));
    prozor i = [i*korak, i*korak+prozor]."""
    x = samples.astype(np.float32)
    if samples.dtype == np.int16:
        x /= 32768.0
    idx = np.arange(527) if idx is None else np.asarray(idx)
    win, hop = int(prozor * SR), int(korak * SR)
    n = max(1, int(np.ceil(max(len(x) - win, 0) / hop)) + 1)
    out = np.zeros((n, len(idx)), np.float32)
    p = np.zeros(527, np.float32)
    for i in range(n):
        seg = x[i * hop: i * hop + win]
        if len(seg) < SR // 2:
            seg = np.pad(seg, (0, SR // 2 - len(seg)))
        if not np.any(seg):           # digitalna tišina: model bi svejedno nešto rekao, a tu sigurno nema smijeha
            continue
        st = at.create_stream()
        st.accept_waveform(SR, seg)
        p[:] = 0
        for e in at.compute(st, top_k=527):
            p[e.index] = e.prob
        out[i] = p[idx]
    return out


def vjerojatnosti(samples, at, prozor=PROZOR, korak=KORAK, grupe=GRUPE):
    """Po prozoru najveća vjerojatnost svake grupe oznaka → (n, len(grupe)); prozor i = [i*korak, i*korak+prozor]."""
    sve = sorted({i for g in grupe.values() for i in g})
    P = vjerojatnosti_oznaka(samples, at, prozor, korak, sve)
    return np.stack([P[:, [sve.index(i) for i in g]].max(axis=1) for g in grupe.values()], axis=1)


def nadji(P, trajanje, prozor=PROZOR, korak=KORAK, prag=None, nastavak=NASTAVAK, spoji=SPOJI, vrste=VRSTE):
    """P iz vjerojatnosti() → [{"vrsta", "od", "do", "sigurnost"}] poredano po vremenu.

    Prozor u kojem model čuje smijeh pokriva prozor s; dio je srednja polovica prvog do srednje polovice zadnjeg
    prozora u nizu (smijeh je negdje unutra, ne nužno na rubu)."""
    prag = {**PRAG, **(prag or {})}
    out = []
    n = len(P)
    if not n:
        return out
    for k, vrsta in enumerate(vrste):
        v = P[:, k]
        jak = v >= prag[vrsta]
        dalje = v >= prag[vrsta] * nastavak
        on = np.zeros(n, bool)
        i = 0
        while i < n:
            if jak[i]:
                a = i
                while a > 0 and dalje[a - 1] and not on[a - 1]:
                    a -= 1
                b = i
                while b + 1 < n and dalje[b + 1]:
                    b += 1
                on[a:b + 1] = True
                i = b + 1
            else:
                i += 1
        dijelovi = []
        i = 0
        while i < n:
            if on[i]:
                j = i
                while j + 1 < n and on[j + 1]:
                    j += 1
                od = i * korak + prozor / 4
                do = j * korak + prozor * 3 / 4
                sig = float(v[i:j + 1].max())
                if dijelovi and od - dijelovi[-1][1] < spoji:
                    dijelovi[-1][1] = do
                    dijelovi[-1][2] = max(dijelovi[-1][2], sig)
                else:
                    dijelovi.append([od, do, sig])
                i = j + 1
            else:
                i += 1
        for od, do, sig in dijelovi:
            od, do = max(0.0, od), min(trajanje, do)
            if do > od:
                out.append({"vrsta": vrsta, "od": round(od, 2), "do": round(do, 2), "sigurnost": round(sig, 2)})
    out.sort(key=lambda z: (z["od"], z["vrsta"]))
    return out


def uz_odsjecke(zvukovi, odsjecci, iza_najvise=2.0):
    """Svakom zvuku `iza` = id odsječka (rečenice) nakon kojeg se čuje (kraj ≤ 2 s prije početka zvuka ili zvuk
    unutar odsječka); odsječak dobije `smijeh: true` / `pljesak: true` — poanta je obično rečenica prije smijeha."""
    for z in zvukovi:
        prije = [s for s in odsjecci if s["od"] <= z["od"] + 0.5 and s["do"] >= z["od"] - iza_najvise]
        if not prije:
            continue
        s = max(prije, key=lambda s: s["od"])   # zadnja rečenica koja je počela prije smijeha
        if s.get("id") is not None:
            z["iza"] = s["id"]
        s[z["vrsta"]] = True
    return zvukovi


# ---------------------------------------------------------------- iz analyze.py

def nacin():
    v = (os.environ.get("SHOFE_ZVUKOVI") or "").strip().lower()
    if v in ("0", "ne", "false", "off"):
        return "ne"
    if v == "ako_postoji":
        return "ako_postoji"
    return "da"


def model_put(skini=True):
    import govornici as G
    import nastupi
    p = Path(G.models_dir()) / nastupi.MODEL
    if p.exists():
        return p
    return nastupi.ensure_model() if skini else None


def analiziraj(samples, trajanje, threads=2):
    """→ (zvukovi ili None, napomena, sekunde). None = nije mjereno (isključeno / nema modela)."""
    t = time.perf_counter()
    nc = nacin()
    if nc == "ne":
        return None, "isključeno (SHOFE_ZVUKOVI=0)", 0.0
    try:
        model = model_put(skini=nc == "da")
        if model is None:
            return None, "model nije skinut", 0.0
        import nastupi
        at = nastupi.tagger(model, threads=threads)
        P = vjerojatnosti(samples, at)
        z = nadji(P, trajanje)
    except SystemExit as e:  # die() iz ensure_model (nema interneta): karta vrijedi i bez smijeha
        return None, f"nije mjereno ({e})", time.perf_counter() - t
    except Exception as e:  # noqa: BLE001
        return None, f"nije mjereno ({type(e).__name__}: {e})", time.perf_counter() - t
    return z, "", time.perf_counter() - t


def main():
    import argparse
    from analyze import audio_pass, decode_audio
    from common import die, fmt_time
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    a = ap.parse_args()
    src = Path(a.projekt) / "source.mp4"
    if not src.exists():
        die(f"nema {src}. Prvo pokreni prepare.py")
    samples, _ = audio_pass(src)
    if samples is None:
        samples = decode_audio(src)
    if samples is None:
        die("ne mogu pročitati zvuk")
    os.environ.setdefault("SHOFE_ZVUKOVI", "da")
    z, nap, s = analiziraj(samples, len(samples) / SR)
    if z is None:
        die(nap)
    for x in z:
        print(f"{x['vrsta']:8} {fmt_time(x['od'])}-{fmt_time(x['do'])}  {x['sigurnost']:.2f}")
    print(f"{len(z)} ({s:.0f} s)")


if __name__ == "__main__":
    sys.exit(main())
