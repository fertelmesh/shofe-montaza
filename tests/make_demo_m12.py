"""Demo za pregled M12 / M11 (isječci i titl na PRAVOM govoru) → demo/ (video ≤ 8 MB, slika).

Dva koraka, jer pravi govor (VoxPopuli hr CC0, FLEURS hr CC BY 4.0) treba internet, a agentovo okruženje ga nema:

  python tests/make_demo_m12.py govor RAD --voxpopuli voxpopuli_izvor --reel reel/reel1      (CI, demo_m12.yml)
      a) ista snimka od 25 cijelih govora zastupnika kao u M12.1 (make_govori.py, 25 min, sjeme 5); provjeri da je
         ista kao u `tests/fixtures/isjecci/paket_g1.json.gz` (trajanje, govori) → zvuk samo oko isječaka ISJECCI
         (± RUB s) kao Opus;
      b) reel1 iz mjernog skupa titla #143 (make_pokusaji.py reel, isti scenarij kao citaci.yml); provjeri da su
         rečenice iste kao u `skup_pokusaji143.json` → zvuk cijelog reela kao Opus.
      → RAD/paket.json.gz; CI ga ispiše u log (base64 između oznaka), jer se artefakti odavde ne mogu skinuti.
  python tests/make_demo_m12.py paket LOG PAKET                    izvuče paket iz loga CI-ja
  python tests/make_demo_m12.py video PAKET [--ispravci JSON] [--radna MAPA]   (lokalno, bez interneta)
      Isječci: snimka od tri dijela oko isječaka (zvuk iz paketa, slika je zamjena — VoxPopuli nema sliku) →
      prepare.py (9:16) → transkript iz paketa_g1 (Parakeet kroz pravi transcribe.py, M12.1a) → pravi plan.py →
      Claudeovi ispravci teksta (korak 7, --ispravci) → isjecci.json s granicama, ocjenom, razlogom, naslovom i
      hookom koje je zasebni Claude dao u M12.1c (ocjene_m12c_opus1) → pravi `isjecci.py render`.
      Titl: reel1 — zadržani odsječci kako ih je plan.py ostavio, titl prije Claudea (whisper) i poslije (prvi
      prolaz M11.1h + drugo čitanje M11.1i, Opus), Claudeovi ispravci zeleno.

Što nastaje:
  demo/M12_isjecci.mp4   kartica (ocjena + razlog) i gotov 9:16 isječak, za tri najbolje ocijenjena; zatim titl reela
  demo/M12_titl.png      cijeli titl reela1: što je whisper napisao → što je Claude ispravio
"""
import argparse
import base64
import gzip
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FONTS = ROOT / "shofe-montaza" / "fonts"
FIX_ISJ = TESTS / "fixtures" / "isjecci"
FIX_ISP = TESTS / "fixtures" / "ispravak"
DEMO = ROOT / "demo"
sys.path.insert(0, str(TESTS))

PAKET_G1 = FIX_ISJ / "paket_g1.json.gz"
OCJENE = FIX_ISJ / "ocjene_m12c_opus1.json"
SKUP = FIX_ISP / "skup_pokusaji143.json"
ISPRAVCI_TITLA = (FIX_ISP / "ispravci_m11h_opus.json", FIX_ISP / "drugo_m11i_opus.json")
REEL = "reel_reel1"
ISJECCI = ("K4", "K3", "K9")    # ocjene_m12c_opus1: K4 9, K3 8, K9 7 (kratak); K1 (8) počinje „ovog izvješća"
RUB = 2.0                       # s zvuka prije i poslije isječka
MINUTA, SJEME = 25.0, 5          # isto kao isjecci.yml na PR-u #153
PAKET_OD, PAKET_DO = "=== PAKET POCETAK ===", "=== PAKET KRAJ ==="


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def paket_g1():
    return json.loads(gzip.decompress(PAKET_G1.read_bytes()).decode("utf-8"))


def g1_iz_paketa(pk=None):
    """→ (referenca, riječi [{w, s, e, p}], analiza) snimke g1 iz paketa M12.1a."""
    r = (pk or paket_g1())["g1"]
    return r["referenca"], [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in r["words"]], r.get("analiza") or {}


def odabrani_isjecci(ocjene=OCJENE, ids=ISJECCI):
    po_id = {c["id"]: c for c in load(ocjene)["isjecci"]}
    return [po_id[i] for i in ids]


def prozori(isjecci, trajanje, rub=RUB):
    """[(id, od, do)] — dio snimke oko svakog isječka (s izrezima unutar njega)."""
    return [(c["id"], round(max(0.0, c["od"] - rub), 3), round(min(trajanje, c["do"] + rub), 3)) for c in isjecci]


def ista_snimka(ref, ref_paketa):
    """Snimka iz make_govori.py mora biti ista kao u M12.1a, inače vremena transkripta ne vrijede."""
    if abs(ref["trajanje"] - ref_paketa["trajanje"]) > 0.01:
        raise SystemExit(f"druga snimka: {ref['trajanje']} s, u paketu {ref_paketa['trajanje']} s")
    a = [(g["id"], g["s"], g["e"]) for g in ref["govori"]]
    b = [(g["id"], g["s"], g["e"]) for g in ref_paketa["govori"]]
    if a != b:
        raise SystemExit("drugi govori nego u paketu M12.1a")


def citaj_wav(p):
    with wave.open(str(p), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return x, sr


def u_ogg(wav_ili_niz, out, sr=None, bitrate="40k"):
    if isinstance(wav_ili_niz, (str, Path)):
        src = ["-i", str(wav_ili_niz)]
        ulaz = None
    else:
        src = ["-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-"]
        ulaz = np.asarray(wav_ili_niz, np.int16).tobytes()
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-c:a", "libopus", "-b:a", bitrate, str(out)],
                   input=ulaz, check=True)
    return base64.b64encode(Path(out).read_bytes()).decode("ascii")


# ============================================================================ 1) govor (CI)
def govor(rad, voxpopuli=None, reel=None, napravi=None):
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref_pk = g1_iz_paketa()[0]
    if napravi is None:
        import make_govori
        napravi = make_govori.napravi
    ref = napravi(rad / "g1", MINUTA, voxpopuli, sjeme=SJEME)
    ista_snimka(ref, ref_pk)
    x, sr = citaj_wav(rad / "g1" / "govor.wav")
    isj = []
    for cid, od, do in prozori(odabrani_isjecci(), ref["trajanje"]):
        dio = x[int(od * sr):int(do * sr)]
        isj.append({"id": cid, "od": od, "do": do, "ogg": u_ogg(dio, rad / f"{cid}.ogg", sr)})
        print(f"{cid}: {od:.1f}–{do:.1f} s", flush=True)
    paket = {"isjecci": isj}
    if reel:
        import mjerenje_citaca as mc
        rref = load(Path(reel) / "referenca.json")
        mc.provjeri_skup(rref, load(SKUP)[REEL])
        paket["reel"] = {"ime": REEL, "ogg": u_ogg(Path(reel) / "govor.wav", rad / "reel.ogg"),
                         "trajanje": round(_trajanje_wav(Path(reel) / "govor.wav"), 3)}
        print(f"{REEL}: {paket['reel']['trajanje']:.1f} s", flush=True)
    out = rad / "paket.json.gz"
    out.write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    print(f"paket: {out.stat().st_size / 1e3:.0f} kB → {out}", flush=True)
    return paket


def _trajanje_wav(p):
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / w.getframerate()


def paket_iz_loga(log, izlaz):
    """Log posla (gh api …/jobs/N/logs) → paket.json.gz."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(PAKET_OD)
    j = tekst.find(PAKET_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema paketa")
    redci = tekst[i + len(PAKET_OD):j].splitlines()
    b64 = "".join(re.sub(r"^\S+Z\s", "", r).strip() for r in redci if r.strip())
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", b64))
    Path(izlaz).write_bytes(base64.b64decode(b64))
    return izlaz


# ============================================================================ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("govor")
    g.add_argument("rad")
    g.add_argument("--voxpopuli", default=None)
    g.add_argument("--reel", default=None, help="mapa reel1 iz make_pokusaji.py (isti scenarij kao citaci.yml)")
    p = sub.add_parser("paket")
    p.add_argument("log")
    p.add_argument("izlaz")
    v = sub.add_parser("video")
    v.add_argument("paket")
    v.add_argument("--ispravci", default=None)
    v.add_argument("--radna", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "govor":
        govor(a.rad, a.voxpopuli, a.reel)
    elif a.cmd == "paket":
        paket_iz_loga(a.log, a.izlaz)
    else:
        video(a.paket, a.ispravci, a.radna)
    return 0


def video(paket_put, ispravci=None, radna=None):  # lokalni dio — dolje u datoteci
    raise SystemExit("video: još nije napisano")


if __name__ == "__main__":
    sys.exit(main())
