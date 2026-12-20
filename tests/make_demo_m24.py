"""Demo za pregled prekretnice M24 (titl isječka iz epizode iz auta: drugi slušatelj samo na isječcima) → demo/.

  python tests/make_demo_m24.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m24.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m24.py podaci           brojke i obojeni titlovi primjera (bez videa)
  python tests/make_demo_m24.py zvuk GOVOR --izlaz MAPA   (CI, demo_m24.yml) → zvuk primjera base64 u log
  python tests/make_demo_m24.py uvoz LOG                  log posla → tests/fixtures/demo_m24/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- snimka: epizoda iz lanca M24.1 — FLEURS hr test (Google, CC BY 4.0) složen u razgovor dvaju glasova
  (`make_fleurs_razgovor.py`, 25 min, sjeme 7) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB; referenca je
  doslovna. Zvuk dvaju primjera izreže CI (`demo_m24.yml`) jer FLEURS i DEMAND iz agentova okruženja nisu dostupni;
  uz zvuk idu rečenice reference s vremenima pa `uvoz` provjeri da je ista snimka kao u skupu M24.3.
- riječi i oznake: `tests/fixtures/titl_m24_3/skup_fleurs_buka.json` (Parakeet u buci → isjecci.py predlozi →
  oznake `[whisper: …]` točno kako ih piše plan.py 0.99.79 iz whisperovih riječi M24.1).
- „samo Parakeet” = titl isječka bez Claudea; „Claude s oznakama” = ispravci agenta opus1 (M24.3), „bez oznaka” =
  opus3 / opus4 — sve kroz `titl_isjecaka.titl` (točno kako render složi titl isječka).
- krive riječi = `titl_oznake.ocijeni` (jednakovrijedni zapis prema doslovnoj referenci FLEURS-a).
"""
import argparse
import difflib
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

FIX = ROOT / "tests" / "fixtures" / "demo_m24"
INFO = FIX / "zvuk.json"
F243 = ROOT / "tests" / "fixtures" / "titl_m24_3"
SKUP = F243 / "skup_fleurs_buka.json"
ISPRAVCI = {"oznake1": F243 / "ispravci_fleurs_oznake_opus1.json", "oznake2": F243 / "ispravci_fleurs_oznake_opus2.json",
            "bez3": F243 / "ispravci_fleurs_bez_opus3.json", "bez4": F243 / "ispravci_fleurs_bez_opus4.json"}
SR = M20.SR
RUB = 0.5
# primjeri: A2 (oznake whispera: „Bangladeša”, „zaleđa”, „videoigara” uzete; „podpisao”, „izmjegljanje” ne) i
# A6 (Claude sam: „Visoravan Giza ili nekropola u Gizi …”); prozori zvuka = isječak ±0,5 s
PRIMJERI = ("A2", "A6")
PROZORI = {"A2": (237.014, 279.502), "A6": (906.934, 933.454)}
MARKERI = {"info": ("=== DEMO M24 INFO POCETAK ===", "=== DEMO M24 INFO KRAJ ===")}
for _k in PROZORI:
    MARKERI[_k] = (f"=== DEMO M24 {_k} POCETAK ===", f"=== DEMO M24 {_k} KRAJ ===")
IZVOR = ("FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs); buka auta DEMAND "
         "TCAR (Thiemann, Ito, Vincent 2013; https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def zvuk_put(k):
    return FIX / f"{k}.opus"


# ============================================================================ CI: zvuk primjera u log
def recenice_u_prozorima(ref, prozori=PROZORI):
    """Rečenice reference (FLEURS razgovor) koje dodiruju prozore: [[s, e, tekst]]."""
    out = []
    for r in ref.get("recenice") or []:
        if any(r["e"] > od and r["s"] < do for od, do in prozori.values()):
            out.append([round(float(r["s"]), 3), round(float(r["e"]), 3), str(r["t"])])
    return out


def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/A2.opus, A6.opus + zvuk.json, base64."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = load(govor / "referenca.json")
    info = {"prozori": PROZORI, "izvor": IZVOR, "trajanje": ref.get("trajanje"),
            "recenice": recenice_u_prozorima(ref)}
    for k, (od, do) in PROZORI.items():
        out = izlaz / f"{k}.opus"
        M21._opus(govor / "govor.wav", out, od, do, SR, 32)
        b = out.read_bytes()
        ispis(f"{k} {od:.3f}–{do:.3f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}", flush=True)
        M20._ispisi_b64(b, *MARKERI[k], ispis)
    (izlaz / "zvuk.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def _tokeni(t):
    import mjerenje_ispravka as I
    return I.jednakovrijedno(t.replace('""', '"'))


def provjeri_istu_snimku(info, skup=None, prag=0.95):
    """Rečenice CI-ja unutar svakog isječka primjera = referenca tog isječka u skupu M24.3 (≥ 95 % tokena)."""
    skup = skup or load(SKUP)
    rec = info.get("recenice") or []
    for k in PRIMJERI:
        c = skup["isjecci"][k]
        t = " ".join(x[2] for x in rec if x[0] >= c["od"] - 1.0 and x[1] <= c["do"] + 1.0)
        a, b = _tokeni(t), _tokeni(c["referenca"])
        if not a or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < prag:
            return False
    return True


def uvoz(log):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m24/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(b.pop("info").decode("utf-8"))
    if not provjeri_istu_snimku(info):
        sys.exit("snimka iz CI-ja nije ista kao u skupu M24.3")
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
    sys.exit("video: još nije")


if __name__ == "__main__":
    main()
