"""Demo za pregled prekretnice M17 (poluglasovi i titl na pravom spontanom govoru) → demo/.

  python tests/make_demo_m17.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m17.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m17.py zvuk GOVOR --izlaz MAPA   (CI, demo_m17.yml) govor demoa → Opus → base64 u log
  python tests/make_demo_m17.py uvoz LOG                  log posla → tests/fixtures/demo_m17/govor.opus

Sve u demu je PRAVI govor i PRAVI rezultat alata, spremljen u tests/fixtures/demo_m17/:
- zvuk: jedan govor zastupnika u Hrvatskom saboru (ParlaSpeech-HR 2.0, datoteka 60, isti zvuk kao
  `poluglasovi.yml`; 48 s, spontano, 6 „eee”), izrezan u CI-ju (`demo_m17.yml`) jer HuggingFace iz agentova
  okruženja nije dostupan. CC BY-SA 4.0 (CLARIN.SI) — zato je i demo video pod CC BY-SA 4.0 (demo/README.md).
- whisperove riječi, plan.py (edit.json) s malim i velikim modelom poluglasa i referentni poluglasovi
  (classla/wav2vecbert2-filledPause) iz paketa mjerenja `poluglasovi.yml` (run 48980233257, Shofe 0.99.38);
- transcript.txt s oznakama drugog slušatelja (Parakeet, `mjerenje_titla_govora.py pripremi --slusatelj`);
- ispravak titla: zasebni Claude agent (Opus 5.5) dobio je korak 7 iz SKILL.md i transcript.txt — bez reference.

Montaža se računa ovdje istim kodom kao render (`render.build_cuts`), zvuk se reže kao u renderu (rez + 8 / 12 ms
pretapanja). „Prije” = isti plan bez `poluglasovi` (Shofe prije M17.2b, 0.99.28: whisper „eee” upije u susjednu
riječ, pa ostaje u videu).

Što nastaje:
  demo/M17_poluglasovi.mp4   kartice + isti govor dvaput (prije / sada s velikim modelom), valni oblik s
                             oznakama „eee”, titl (whisper / nakon Claudea) · brojke 32 min Sabora · titl spontanog
                             govora: što Claude vidi i što ispravi · što probati
  demo/M17_poluglasovi.png   tablica poluglasova i kartica titla (za brzi pogled bez videa)
"""
import argparse
import base64
import difflib
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "demo_m17"
ZVUK = FIX / "govor.opus"
PODACI = FIX / "govor.json.gz"

# Govor demoa u snimci `make_sabor.py govor --minuta 30 --sjeme 5 --datoteka 60` (reel12 u paketima)
GOVOR_ID = "ParlaMint-HR_2017-06-21-0.u38671_0"
RUB = 0.3                       # kao mjerenje_poluglasova.RUB_REELA
SR = 48000
ZVUK_OD, ZVUK_DO = "=== DEMO M17 ZVUK POCETAK ===", "=== DEMO M17 ZVUK KRAJ ==="


# ============================================================================ zvuk (CI) i uvoz (lokalno)
def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_sabor.py) → izlaz/govor.opus (govor demoa ± RUB s) + base64 u ispis."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    g = next((x for x in ref["govori"] if x["id"] == GOVOR_ID), None)
    if g is None:
        sys.exit(f"u snimci nema govora {GOVOR_ID}")
    od, do = max(0.0, g["s"] - RUB), min(ref["trajanje"], g["e"] + RUB)
    out = izlaz / "govor.opus"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str((govor / "govor.wav").resolve()), "-ac", "1", "-ar", str(SR), "-c:a", "libopus",
                    "-b:a", "48k", str(out.resolve())], check=True)
    b = out.read_bytes()
    ispis(f"govor {GOVOR_ID}: {od:.3f}–{do:.3f} s ({do - od:.3f} s), {len(b)} B, sha256 "
          f"{hashlib.sha256(b).hexdigest()[:16]}; tekst: {g.get('tekst', '')[:80]}", flush=True)
    ispis(ZVUK_OD, flush=True)
    t = base64.b64encode(b).decode("ascii")
    for i in range(0, len(t), 76):
        ispis(t[i:i + 76])
    ispis(ZVUK_DO, flush=True)
    return {"od": round(od, 3), "do": round(do, 3), "datoteka": out}


def uvoz(log, cilj=ZVUK):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m17/govor.opus."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(ZVUK_OD)
    j = tekst.find(ZVUK_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema zvuka demoa")
    redci = [re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(ZVUK_OD):j].splitlines()]
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", "".join(redci)))
    cilj = Path(cilj)
    cilj.parent.mkdir(parents=True, exist_ok=True)
    cilj.write_bytes(base64.b64decode(b64))
    return cilj


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("govor")
        ap.add_argument("--izlaz", required=True)
        a = ap.parse_args()
        zvuk(a.govor, a.izlaz)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    raise SystemExit("demo još nije gotov")


if __name__ == "__main__":
    main()
