"""M25.3: modeli koje Shofe skida pri prvom videu — što, koliko i čemu; whisper s nastavljivim skidanjem.

  python modeli.py             popis: što je na disku, što se još skida i kada
  python modeli.py preuzmi     skini sve unaprijed (~4,4 GB; isto: python doctor.py --preuzmi sve)
  python modeli.py preuzmi reel       samo ono što treba reelu (~1,7 GB)

Bez ovoga se svaki model skine sam kad prvi put zatreba. Prekinuto skidanje whispera i Parakeeta se nastavlja
(skidanje.py). Whisper se traži redom: mapa modela Shofea, predmemorija HuggingFacea (skinut prije 0.99.81), pa
HuggingFace.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

import python_izbor  # noqa: F401  (prije svega: podržani Python)
import common  # noqa: F401  (UTF-8 ispis na Windowsu)
import skidanje
from skidanje import Greska

ZADANI_WHISPER = "large-v3-turbo"
WHISPER_MB = {"tiny": 78, "base": 148, "small": 486, "medium": 1530, "large-v3": 3090, "large-v2": 3090,
              "large-v3-turbo": 1620, "turbo": 1620}
WHISPER_UZORCI = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
WHISPER_LICENCA = "MIT (OpenAI Whisper; CTranslate2 izvoz za faster-whisper)"
REZERVA_MB = 500          # toliko mora ostati slobodno nakon skidanja


def _mapa():
    import govornici
    return Path(govornici.models_dir())


# ---------------------------------------------------------------- whisper

def whisper_potpun(m):
    m = Path(m)
    return all((m / f).is_file() for f in ("config.json", "model.bin", "tokenizer.json"))


def mapa_whispera(ime, d=None):
    return Path(d or _mapa()) / ("whisper-" + ime.replace("/", "--"))


def whisper_na_disku(ime=ZADANI_WHISPER, d=None):
    """Mapa skinutog modela (Shofeova ili predmemorija HuggingFacea) ili None. Ne ide na internet."""
    m = mapa_whispera(ime, d)
    if whisper_potpun(m):
        return m
    try:
        from faster_whisper import download_model
        p = download_model(ime, local_files_only=True)
        return Path(p) if whisper_potpun(p) else None
    except Exception:  # noqa: BLE001  (LocalEntryNotFoundError, nepoznato ime, faster-whisper bez te funkcije)
        return None


def _repo(ime):
    if "/" in ime:
        return ime
    try:
        from faster_whisper.utils import _MODELS
        return _MODELS.get(ime)
    except Exception:  # noqa: BLE001
        return None


def slobodno_mb(m):
    p = Path(m)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 1e6
    except OSError:
        return None


def whisper(ime=ZADANI_WHISPER, d=None, ispis=print, skini=None, slobodno=slobodno_mb):
    """Ono što ide u WhisperModel(): mapa modela na disku; skine ga ako ga nema (poruka, mjesto na disku, tijek,
    nastavak). Nepoznato ime ili već zadana mapa vraća se nepromijenjeno. Greska = nije skinut (za čovjeka)."""
    if os.path.isdir(ime):
        return ime
    na_disku = whisper_na_disku(ime, d)
    if na_disku:
        return str(na_disku)
    repo = _repo(ime)
    if not repo:
        return ime
    m = mapa_whispera(ime, d)
    dio = m.with_name(m.name + ".dio")
    mb = WHISPER_MB.get(ime)
    with skidanje.brava(m.with_name(m.name + ".brava"), ispis):
        if whisper_potpun(m):                    # drugi proces ga je upravo skinuo
            return str(m)
        if mb:
            slob = slobodno(m.parent)
            jos = mb - skidanje.vec_skinuto(dio) / 1e6
            if slob is not None and slob < jos + REZERVA_MB:
                raise Greska(f"za model whisper {ime} treba {skidanje._mb(mb * 1e6)}, a na disku je slobodno "
                             f"{skidanje._mb(slob * 1e6)} ({m.parent}). Oslobodi mjesta pa pokreni ponovno.")
        ispis(f"Prvo pokretanje: skidam model za prepoznavanje govora whisper {ime}"
              + (f" ({skidanje._mb(mb * 1e6)}, samo jednom)" if mb else " (samo jednom)") + f" u {m.parent}", flush=True)
        try:
            (skini or skidanje.skini_ili_hub)(repo, None, dio, WHISPER_UZORCI, ispis=ispis)
        except Exception as e:  # noqa: BLE001
            raise Greska(f"model whisper {ime} nije skinut: {e}. Provjeri internet (treba samo prvi put) i pokreni "
                         f"istu naredbu — nastavlja gdje je stalo.") from e
        if not whisper_potpun(dio):
            raise Greska(f"{repo} nema sve datoteke modela — javi agentu (issue).")
        shutil.rmtree(dio / ".cache", ignore_errors=True)
        (dio / "LICENCA.txt").write_text(f"{WHISPER_LICENCA}\n{skidanje.adresa()}/{repo}\n", encoding="utf-8")
        shutil.rmtree(m, ignore_errors=True)
        dio.replace(m)
    return str(m)


# ---------------------------------------------------------------- popis svih modela

def _ima(*imena):
    return lambda: all((_mapa() / i).exists() for i in imena)


def _parakeet_ima():
    import parakeet
    return parakeet.model_na_disku(kvant="fp32")


def _parakeet():
    import parakeet
    return parakeet.ensure_model(kvant="fp32")


def _modul(ime, funkcija="ensure_model", *arg):
    return lambda: getattr(__import__(ime), funkcija)(*arg)


# (ime, MB skidanja, kada se skine, čemu, ima, skini)
KADA = {"reel": "pri prvom reelu", "epizoda": "pri prvoj epizodi", "efekt": "pri prvom takvom efektu"}
POPIS = [
    ("whisper", 1620, "reel", "tekst reela i isječaka", lambda: whisper_na_disku() is not None, whisper),
    ("smijeh", 100, "reel", "smijeh i pljesak u karti videa", _ima("smijeh_ced_small.onnx"), _modul("smijeh")),
    ("buka", 10, "reel", "čišćenje buke za tekst snimke iz auta", _ima("ciscenje/dpdfnet2.onnx"),
     _modul("ciscenje", "ensure_model", "dpdfnet2")),
    ("osoba", 26, "efekt", "tekst iza tebe, nova pozadina", _ima("osoba_modnet.onnx"), _modul("osoba")),
    ("parakeet", 2600, "epizoda", "tekst epizode (snimka od 5 min naviše)", _parakeet_ima, _parakeet),
    ("govornici", 36, "epizoda", "tko govori", _ima("segmentacija.onnx", "glas_campplus.onnx"),
     _modul("govornici", "ensure_models")),
    ("glazba", 29, "epizoda", "pjesme benda u epizodi", _ima("glazba_ced_tiny.onnx"), _modul("nastupi")),
]


def fali(samo_reel=False):
    """[(ime, MB, čemu, skini)] modela kojih još nema na disku."""
    out = []
    for ime, mb, kada, cemu, ima, skini in POPIS:
        if samo_reel and kada != "reel":
            continue
        try:
            na = ima()
        except Exception:  # noqa: BLE001
            na = False
        if not na:
            out.append((ime, mb, cemu, skini))
    return out


def stanje():
    """(ok, poruka) za doctor.py — ne nedostaje ništa: modeli se skinu sami, ali Marko zna koliko će čekati."""
    f = fali()
    if not f:
        return True, "svi modeli za reel i epizodu su na disku"
    r = sum(x[1] for x in fali(samo_reel=True)) * 1e6
    e = sum(x[1] for x in f) * 1e6
    dio = f"prvi reel skida još ~{skidanje._mb(r)}, sve skupa" if r else "za reel je sve na disku, za epizodu i efekte"
    return False, (f"{dio} ~{skidanje._mb(e)} (jednom, samo od sebe; unaprijed: python doctor.py --preuzmi sve)")


def preuzmi(samo_reel=False, ispis=print):
    """Skini sve što fali; jedan neuspjeh ne zaustavlja ostale. → izlazni kod."""
    f = fali(samo_reel)
    if not f:
        ispis("[OK] modeli: sve je već na disku")
        return 0
    ispis(f"Skidam {len(f)} {'model' if len(f) == 1 else 'modela'}, ukupno ~{skidanje._mb(sum(x[1] for x in f) * 1e6)} "
          f"(samo jednom; prekinuto možeš nastaviti istom naredbom).", flush=True)
    lose = []
    for ime, mb, cemu, skini in f:
        ispis(f"— {ime}: {cemu} (~{skidanje._mb(mb * 1e6)})", flush=True)
        try:
            skini()
        except SystemExit:                # die(): poruka je već ispisana
            lose.append(ime)
        except Exception as e:  # noqa: BLE001
            lose.append(ime)
            ispis(f"GREŠKA: {e}", flush=True)
    if lose:
        ispis(f"[!!] modeli: nije skinuto {', '.join(lose)} — pokreni istu naredbu ponovno, nastavlja gdje je stalo")
        return 1
    ispis("[OK] modeli: sve je na disku, montaža dalje radi bez interneta")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("naredba", nargs="?", default="popis", choices=["popis", "preuzmi"])
    ap.add_argument("sto", nargs="?", default="sve", choices=["sve", "reel"])
    a = ap.parse_args()
    if a.naredba == "preuzmi":
        sys.exit(preuzmi(a.sto == "reel"))
    nema = {x[0] for x in fali()}
    for ime, mb, kada, cemu, _i, _s in POPIS:
        print(f"{'[--]' if ime in nema else '[OK]'} {ime}: {cemu} — "
              + (f"skine se {KADA[kada]}, ~{skidanje._mb(mb * 1e6)}"
                 if ime in nema else "na disku"))
    print(f"Mapa: {_mapa()}")


if __name__ == "__main__":
    main()
