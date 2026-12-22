"""Provjera i popravak okruženja.

  python doctor.py            provjeri sve
  python doctor.py --popravi  instaliraj samo ono što nedostaje ili ne radi (ffmpeg preko wingeta, Python pakete iz
                              requirements.txt); ispravne pakete ne dira i ne skida neobavezne dijelove;
                              na Windowsu s nepodržanim Pythonom, npr. 3.15: install.ps1, koji uzme podržani
  Izlazni kod: 0 = sve radi, 1 = nešto nedostaje, 3 = Windows (Smart App Control) blokira dijelove (blokada.py)
  python doctor.py --verzija  samo ispiši verziju Shofea
  python doctor.py --brzina [snimka ili projekt] [--model small] [--uzorak 120]
                              izmjeri koliko brzo ovo računalo radi kartu videa i procijeni epizodu od 60 min
  python doctor.py --preuzmi sve
                              skini unaprijed sve modele koje prvi reel i prva epizoda inače skinu sami (~4,4 GB;
                              --preuzmi reel: samo za reel, ~1,7 GB); prekinuto se nastavlja istom naredbom
  python doctor.py --preuzmi poluglas
                              skini veliki model poluglasa (w2v-BERT, ~815 MB, jednom) — „eee” u reelu točnije
  python doctor.py --preuzmi canary
                              skini Canary-1B-v2 int8 (~1,4 GB, jednom) — treći slušatelj za titl iz auta
                              (priprema; montaža ga još ne koristi)
"""
import argparse
import importlib
import os
import re
import subprocess
import sys

import blokada
import ljuska
import python_izbor
from common import FONTS_DIR, REQUIREMENTS, SKILL_DIR, STYLES_DIR, find_tool, ffmpeg_major, version

OK, BAD = "[OK]", "[!!]"
PREUZIMANJA = ("sve", "reel", "poluglas", "canary")


def preuzmi(sto, ispis=print):
    """Modeli koji se ne skidaju sami (veliki, po želji) ili svi obični unaprijed. → 0 / 1 (izlazni kod)."""
    if sto in ("sve", "reel"):
        import modeli
        return modeli.preuzmi(samo_reel=sto == "reel", ispis=ispis)
    if sto == "poluglas":
        import poluglas_bert
        try:
            put = poluglas_bert.ensure_model(ispis=ispis)
        except poluglas_bert.Greska as ex:
            ispis(f"{BAD} poluglas: {ex}")
            return 1
        ispis(f"{OK} poluglas: {poluglas_bert.stanje()[1]}")
        ispis(f"   {put}")
        return 0
    if sto == "canary":
        import canary
        try:
            mapa = canary.ensure_model(ispis=ispis)
        except canary.Greska as ex:
            ispis(f"{BAD} canary: {ex}")
            return 1
        ispis(f"{OK} canary: {canary.stanje()[1]}")
        ispis(f"   {mapa}")
        return 0
    ispis(f"{BAD} ne znam preuzeti „{sto}” (mogu: {', '.join(PREUZIMANJA)})")
    return 1


BLOKIRANO = "Windows ga ne pušta (Smart App Control)"


def nema_ili_blokiran(ime, ex, poruka):
    """M25.4a: ImportError je i kad Windows blokira DLL paketa koji JEST instaliran."""
    return False, f"{ime}: {BLOKIRANO}" if blokada.je_blokada(ex) else poruka


def check_ffmpeg():
    p = find_tool("ffmpeg")
    if not p or not find_tool("ffprobe"):
        return False, "ffmpeg/ffprobe nije pronađen"
    try:
        return _check_ffmpeg(p)
    except OSError as ex:
        return nema_ili_blokiran("ffmpeg", ex, f"ffmpeg se ne da pokrenuti: {ex}")


def _check_ffmpeg(p):
    out = subprocess.run([p, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    enc = subprocess.run([p, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    missing = [f for f in ("subtitles", "loudnorm", "sidechaincompress", "afftdn", "zscale") if f" {f} " not in out]
    if "libx264" not in enc:
        missing.append("libx264")
    if missing:
        return False, f"ffmpeg {ffmpeg_major()} nema: {', '.join(missing)} (instaliraj puni build: winget install Gyan.FFmpeg)"
    return True, f"ffmpeg {ffmpeg_major()} ({p})"


def check_whisper():
    try:
        import faster_whisper
        return True, f"faster-whisper {faster_whisper.__version__}"
    except (ImportError, OSError) as ex:
        return nema_ili_blokiran("faster-whisper", ex, "faster-whisper nije instaliran")


def check_sherpa():
    try:
        import sherpa_onnx
        return True, f"sherpa-onnx {getattr(sherpa_onnx, '__version__', '?')} (prepoznavanje govornika)"
    except (ImportError, OSError) as ex:
        return nema_ili_blokiran("sherpa-onnx", ex, "sherpa-onnx nije instaliran (treba za prepoznavanje govornika)")


def check_onnx_asr():
    """Nije nužno: samo za `transcribe.py --motor parakeet` u punoj preciznosti (M7.5b4, pokus)."""
    try:
        import numpy  # noqa: F401 — prije onnxruntimea: on bez numpyja ispiše cijeli traceback i proguta pravi razlog
        import onnx_asr  # noqa: F401
        from importlib.metadata import version as _v
        return True, f"onnx-asr {_v('onnx-asr')} (Parakeet fp32, pokus)"
    except Exception as ex:  # noqa: BLE001
        return nema_ili_blokiran("onnx-asr", ex, "onnx-asr nije instaliran (samo za pokus --motor parakeet) — whisper radi i bez toga")


def check_opencv():
    try:
        import numpy  # noqa: F401 — prije OpenCV-a: on bez numpyja ispiše „pip install numpy”
        import cv2
        ok = hasattr(cv2, "FaceDetectorYN")
        return ok, f"OpenCV {cv2.__version__} (lica: kadar prati govornika)" + ("" if ok else " — prestar, treba 4.8+")
    except (ImportError, OSError) as ex:
        return nema_ili_blokiran("OpenCV", ex, "OpenCV nije instaliran (treba za kadar koji prati govornika)")


def check_pillow():
    try:
        import PIL
        import PIL.Image  # noqa: F401 — učita DLL; sam `import PIL` uspije i kad ga Windows blokira
        return True, f"Pillow {PIL.__version__} (naslovne sličice)"
    except (ImportError, OSError) as ex:
        return nema_ili_blokiran("Pillow", ex, "Pillow nije instaliran (treba za naslovne sličice)")


def check_python(paketi):
    """M25.2: nepodržani Python je greška samo kad paketi stvarno ne rade (novi Python jednom dobije sve pakete)."""
    v = sys.version.split()[0]
    if python_izbor.podrzan():
        return True, f"Python {v}"
    if paketi:
        return True, f"Python {v} (nije među provjerenima {python_izbor.raspon()}, ali paketi rade)"
    return False, (f"Python {v} nema sve pakete za transkripciju — Shofe radi s 64-bitnim Pythonom "
                   f"{python_izbor.raspon()}; ovaj može ostati, Shofe uz njega treba svoj")


def stanje_modula(ime):
    """stanje() modula koji pri uvozu traži numpy: kad paketi nedostaju, redak umjesto tracebacka."""
    try:
        return importlib.import_module(ime).stanje()
    except (ImportError, OSError) as ex:
        if blokada.je_blokada(ex):
            return False, f"provjera ne može: Python pakete {BLOKIRANO.replace('ga ', '')}"
        return False, f"provjera čeka Python pakete (nema: {ex.name or ex})"


def _brojevi(v):
    return [int(x) for x in re.findall(r"\d+", re.match(r"[\d.]*", v).group())]


def zadovoljava(v, uvjet):
    """Zadovoljava li verzija v uvjet iz requirements.txt (samo >= i <, npr. „>=1.13.6,<3”)."""
    for op, granica in re.findall(r"(>=|<)\s*([\d.]+)", uvjet):
        a, b = _brojevi(v), _brojevi(granica)
        n = max(len(a), len(b))
        a, b = a + [0] * (n - len(a)), b + [0] * (n - len(b))
        if (a < b) if op == ">=" else (a >= b):
            return False
    return True


def paketi_za_popravak(radi):
    """M26.2c: što pip stvarno mora napraviti → (instaliraj, ponovno) kao retci iz requirements.txt.
    radi = {ime paketa: učitava li se}. Paket koji radi i odgovara uvjetu se ne dira (prije je jedan paket koji
    fali nadogradio sve ostale); instaliran, a ne učitava se → instalira se ponovno."""
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as verzija_paketa
    novi, ponovno = [], []
    for redak in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        redak = redak.split("#")[0].strip()
        if not redak:
            continue
        ime = re.match(r"[A-Za-z0-9_.-]+", redak).group()
        try:
            v = verzija_paketa(ime)
        except PackageNotFoundError:
            if not radi.get(ime, False):       # radi i bez zapisa: npr. cv2 iz paketa opencv-python
                novi.append(redak)
            continue
        if not zadovoljava(v, redak[len(ime):]):
            novi.append(redak)
        elif not radi.get(ime, True):
            ponovno.append(redak)
    return novi, ponovno


def pokreni_install():
    """install.ps1 iz instalirane kopije: nađe ili instalira podržani Python i u njega sve pakete. → izlazni kod."""
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(SKILL_DIR / "install.ps1")]).returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--popravi", action="store_true")
    ap.add_argument("--verzija", action="store_true")
    ap.add_argument("--brzina", nargs="?", const="", default=None, metavar="SNIMKA",
                    help="izmjeri brzinu karte videa na uzorku govora (snimka/projekt; zadano: zapamćeni projekt)")
    ap.add_argument("--model", default="large-v3-turbo", help="model za --brzina (zadano large-v3-turbo)")
    ap.add_argument("--uzorak", type=float, default=None, help="duljina uzorka za --brzina u sekundama (zadano 120)")
    ap.add_argument("--preuzmi", choices=PREUZIMANJA, help="sve / reel: modeli za prvi video unaprijed; poluglas (~815 MB), canary (~1,4 GB): po želji")
    a = ap.parse_args()

    print(f"Shofe {version()}")
    if a.verzija:
        return
    if a.preuzmi:
        sys.exit(preuzmi(a.preuzmi))
    if a.brzina is not None:
        import brzina
        try:
            brzina.main(a.brzina or None, model=a.model, duljina=a.uzorak or brzina.UZORAK)
        except brzina.Greska as ex:
            print(f"{BAD} brzina: {ex}")
            sys.exit(1)
        return

    whisper, sherpa = check_whisper(), check_sherpa()
    checks = {
        # blokiran paket je instaliran: verzija Pythona nije razlog
        "python": check_python((whisper[0] or BLOKIRANO in whisper[1]) and (sherpa[0] or BLOKIRANO in sherpa[1])),
        "ffmpeg": check_ffmpeg(),
        "whisper": whisper,
        "govornici": sherpa,
        "lica": check_opencv(),
        "slike": check_pillow(),
        "fontovi": (len(list(FONTS_DIR.glob("*.ttf"))) >= 3, f"{len(list(FONTS_DIR.glob('*.ttf')))} fontova"),
        "stilovi": (len(list(STYLES_DIR.glob("*.json"))) >= 1, f"{len(list(STYLES_DIR.glob('*.json')))} stilova"),
    }
    for k, (ok, msg) in checks.items():
        print(f"{OK if ok else BAD} {k}: {msg}")
    # M27.1c: u kojoj ljusci Claude pokreće naredbe (PowerShell 5.1 / 7, Git Bash) — samo podatak, ne greška
    lj_ok, lj_msg = ljuska.opis(ljuska.prepoznaj(ljuska.preci(), os.environ, sys.platform == "win32"))
    print(f"{OK if lj_ok else '[--]'} ljuska: {lj_msg}")
    # HTML grafika (HyperFrames + Node.js) nije nužna za montažu: bez nje video izađe bez grafike
    import grafika
    try:
        g_ok, g_msg = grafika.stanje()
    except OSError as ex:
        g_ok, g_msg = nema_ili_blokiran("grafika", ex, f"provjera nije uspjela: {ex}")
    print(f"{OK if g_ok else '[--]'} grafika: {g_msg}" + ("" if g_ok else " — montaža radi i bez toga"))
    pk_ok, pk_msg = check_onnx_asr()
    print(f"{OK if pk_ok else '[--]'} parakeet: {pk_msg}")
    # M25.3: koliko će prvi video još skidati (modeli se skinu sami)
    m_ok, m_msg = stanje_modula("modeli")
    print(f"{OK if m_ok else '[--]'} modeli: {m_msg}")
    # model za izdvajanje osobe (tekst iza osobe): skine se sam pri prvom efektu
    o_ok, o_msg = stanje_modula("osoba")
    print(f"{OK if o_ok else '[--]'} osoba: {o_msg}")
    # veliki model poluglasa (M17.2d2d): samo po želji, mali model radi i bez njega
    pb_ok, pb_msg = stanje_modula("poluglas_bert")
    print(f"{OK if pb_ok else '[--]'} poluglas: {pb_msg}")
    # Canary-1B-v2 int8 (M21.2c1): treći slušatelj za titl iz auta, samo po želji
    c_ok, c_msg = stanje_modula("canary")
    print(f"{OK if c_ok else '[--]'} canary: {c_msg}")

    # M25.4a: Smart App Control. Uključen, ali ništa nije blokirao → samo napomena; blokirao → jedina pomoć je odluka
    # korisnika, pa ni --popravi ne pokreće pip (instalirano je, samo se ne smije učitati)
    sac = blokada.stanje()
    if sac in ("uključen", "proba"):
        print(f"[--] Smart App Control: {sac}" + (" — Windows zna blokirati nepotpisane dijelove Shofea" if sac == "uključen"
                                                 else " (zasad ništa ne blokira, ali Windows ga može sam uključiti)"))
    if any(BLOKIRANO in msg for _ok, msg in checks.values()):
        print(f"\n{blokada.UPUTA}")
        sys.exit(blokada.IZLAZ)

    if a.popravi and not checks["python"][0]:
        # pip u ovaj Python ne može instalirati sve pakete, koliko god puta pokušao
        if os.name == "nt":
            print("\nTražim podržani Python i instaliram pakete u njega (install.ps1)...")
            sys.exit(pokreni_install())
        print(f"\nInstaliraj Python {python_izbor.raspon()} i pokreni doctor.py --popravi njime.")
        sys.exit(1)
    if a.popravi:
        # neobavezno se ne skida: model osobe dođe sam pri prvom efektu, a za HTML grafiku redak gore kaže naredbu
        novi, ponovno = paketi_za_popravak({
            "faster-whisper": checks["whisper"][0], "sherpa-onnx": checks["govornici"][0],
            "opencv-python-headless": checks["lica"][0], "pillow": checks["slike"][0], "onnx-asr": pk_ok})
        if novi:
            print(f"\nInstaliram Python pakete: {', '.join(novi)}", flush=True)
            subprocess.run([sys.executable, "-m", "pip", "install", *novi])
        if ponovno:
            print(f"\nPonovno instaliram Python pakete (instalirani su, ali se ne učitavaju): {', '.join(ponovno)}",
                  flush=True)
            subprocess.run([sys.executable, "-m", "pip", "install", "--force-reinstall", *ponovno])
        if not novi and not ponovno:
            print("\nPython paketi su u redu, ne diram ih.")
        if not checks["ffmpeg"][0]:
            if os.name == "nt":
                print("\nInstaliram ffmpeg preko wingeta...")
                subprocess.run(["winget", "install", "-e", "--id", "Gyan.FFmpeg",
                                "--accept-source-agreements", "--accept-package-agreements"])
                print("Ako ffmpeg i dalje nije pronađen, zatvori i ponovno otvori Claude (novi PATH).")
            else:
                print("\nInstaliraj ffmpeg: brew install ffmpeg (Mac) ili sudo apt install ffmpeg (Linux)")
        print("\nPonovna provjera:")
        # ne os.execv: na Windowsu razbija putanje s razmacima
        sys.exit(subprocess.run([sys.executable, __file__]).returncode)

    bad = [k for k, (ok, _) in checks.items() if not ok]
    if "python" in bad:
        kako = ("Pokreni: python doctor.py --popravi (ili opet INSTALIRAJ.bat) — Shofe sam nađe ili instalira "
                "podržani Python." if os.name == "nt" else f"Instaliraj Python {python_izbor.raspon()}.")
        print(f"\nNedostaje: {', '.join(bad)}. {kako}")
        sys.exit(1)
    if bad:
        print(f"\nNedostaje: {', '.join(bad)}. Pokreni: python doctor.py --popravi")
        sys.exit(1)
    print("\nSve spremno za montažu.")


if __name__ == "__main__":
    main()
