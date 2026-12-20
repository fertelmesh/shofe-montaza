"""Demo za pregled prekretnice M23 (isječci iz epizode iz auta: Sabor + buka auta 10 dB) → demo/.

  python tests/make_demo_m23.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m23.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m23.py podaci           prijedlozi prije / sada (bez videa)
  python tests/make_demo_m23.py prije            (samo agent, jednom) prijedlozi Shofea 0.99.74 → fixtures
  python tests/make_demo_m23.py zvuk GOVOR --izlaz MAPA   (CI, demo_m23.yml) → isječci zvuka base64 u log
  python tests/make_demo_m23.py uvoz LOG                  log posla → tests/fixtures/demo_m23/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- snimka: 26 govora iz Hrvatskog sabora (ParlaSpeech-HR 2.0, CC BY-SA 4.0; `make_sabor.py`, 25 min, sjeme 5,
  datoteka 60) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB — ista snimka kao paket M23.1
  (`tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz`, run 50485913093). Zvuk tri prozora izreže CI
  (`demo_m23.yml`) jer ParlaSpeech i DEMAND iz agentova okruženja nisu dostupni; uz zvuk idu vremena govora pa
  `uvoz` provjeri da je ista snimka kao u paketu.
- riječi: Shofeov transkript iz paketa (Parakeet u buci, Shofe 0.99.74) — isti za obje verzije.
- „prije M23” = `isjecci.py predlozi` Shofea 0.99.74 (commit 72c6ccf, M23.1) bez tema; spremljeno jednom u
  `tests/fixtures/demo_m23/prijedlozi_prije.json` (`prije`), jer stari kod nije u ovom stablu.
- „sada” = `isjecci.py predlozi` ovog Shofea na istom transkriptu + `govornici.json` koji je govornici.py našao na
  zvuku te snimke (M23.4b2, run 50546483197) — kao kod Marka, bez Claudea (bez tema). Računa se svaki put.
- ocjena „po pravilima” = `mjerenje_isjecaka.ocijeni` prema zapisniku (cijela rečenica, jedan govor).
Imena zastupnika se ne prikazuju (govornik A / B).
"""
import argparse
import gzip
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_demo_m20 as M20  # noqa: E402
import make_demo_m21 as M21  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m23"
INFO = FIX / "zvuk.json"
PRIJE = FIX / "prijedlozi_prije.json"
F23 = ROOT / "tests" / "fixtures" / "isjecci_sabor_buka"
PAKET = F23 / "paket_sabor_buka10.json.gz"
GOVORNICI = F23 / "govornici_sabor_buka10.json"
SR = M20.SR
STARI_COMMIT = "72c6ccf"                 # M23.1, Shofe 0.99.74 (paket je transkribiran njime)
# prozori zvuka (s) koje CI izreže: primjer 1 (isti početak, prije preko dva govora), primjer 2 (lažna točka
# „Gubi pravo na.” i preko dva govora) i isječak koji je sada na njegovu mjestu među prijedlozima
PROZORI = {"p1": (903.0, 936.0), "p2": (1540.0, 1569.0), "p3": (616.0, 646.0)}
MARKERI = {"info": ("=== DEMO M23 INFO POCETAK ===", "=== DEMO M23 INFO KRAJ ===")}
for _k in PROZORI:
    MARKERI[_k] = (f"=== DEMO M23 {_k.upper()} POCETAK ===", f"=== DEMO M23 {_k.upper()} KRAJ ===")
IZVOR = ("ParlaSpeech-HR 2.0 (classla / CLARIN.SI; Hrvatski sabor, https://huggingface.co/datasets/classla/"
         "ParlaSpeech-HR), CC BY-SA 4.0; buka auta DEMAND TCAR (Thiemann, Ito, Vincent 2013; "
         "https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")


def zvuk_put(k):
    return FIX / f"{k}.opus"


# ============================================================================ CI: isječci zvuka u log
def govori_kljuc(ref):
    """Vremena govora snimke (za provjeru da je ista snimka kao u paketu)."""
    return [[round(g["s"], 2), round(g["e"], 2)] for g in ref.get("govori") or []]


def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/p1.opus … + zvuk.json, base64 u ispis."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    info = {"prozori": PROZORI, "izvor": IZVOR, "trajanje": ref.get("trajanje"), "sjeme": ref.get("sjeme"),
            "govori": govori_kljuc(ref)}
    for k, (od, do) in PROZORI.items():
        out = izlaz / f"{k}.opus"
        M21._opus(govor / "govor.wav", out, od, do, SR, 32)
        b = out.read_bytes()
        ispis(f"{k} {od:.1f}–{do:.1f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}", flush=True)
        M20._ispisi_b64(b, *MARKERI[k], ispis)
    (izlaz / "zvuk.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def paket():
    with gzip.open(PAKET, "rt", encoding="utf-8") as f:
        return json.load(f)["sabor_buka10"]


def provjeri_istu_snimku(info, tol=0.05):
    nasa = govori_kljuc(paket()["referenca"])
    a = info.get("govori") or []
    return len(a) == len(nasa) and all(abs(x - y) <= tol for p, q in zip(a, nasa) for x, y in zip(p, q))


def uvoz(log):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m23/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(b.pop("info").decode("utf-8"))
    if not provjeri_istu_snimku(info):
        sys.exit("snimka iz CI-ja nije ista kao u paketu M23.1")
    FIX.mkdir(parents=True, exist_ok=True)
    for k, v in b.items():
        zvuk_put(k).write_bytes(v)
    INFO.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(str(zvuk_put(k)) for k in b)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("govor", help="mapa make_buka_auta.py napravi (govor.wav, referenca.json)")
        ap.add_argument("--izlaz", required=True)
        a = ap.parse_args()
        zvuk(a.govor, a.izlaz)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return


if __name__ == "__main__":
    main()
