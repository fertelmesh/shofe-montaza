"""M25.2: kojim Pythonom Shofe radi (samo standardna biblioteka — mora raditi i kad nijedan paket nije instaliran).

  python python_izbor.py            koji je Python pokrenut, je li podržan i koji je zapisan
  python python_izbor.py --zapisi   zapamti OVAJ Python kao Shofeov (install.ps1) → <skill>/python.txt

Na Windowsu zna biti više Pythona, a `python` je kod Python install managera uvijek najnoviji — i kad za njega još
nema svih paketa (3.15: onnxruntime nema kotač). install.ps1 zato izabere podržani, u njega instalira pakete i
zapiše ga u python.txt. Kad se skripta ipak pokrene drugim Pythonom (`python render.py …`), `import python_izbor`
je pokrene ponovno zapisanim. Bez python.txt (repozitorij, CI, Mac / Linux) ne radi ništa.

Uvozi se prije numpyja: krivi Python nema pakete pa bi skripta inače pala na `import numpy`.
"""
import os
import subprocess
import sys
from pathlib import Path

# Provjereno od INSTALIRAJ.bat do transkripcije (instalacija.yml). Isti popis: install.ps1 ($podrzani).
PODRZANI = ((3, 11), (3, 12), (3, 13), (3, 14))
SCRIPTS = Path(__file__).resolve().parent
ZAPIS = SCRIPTS.parent / "python.txt"
ZASTAVICA = "SHOFE_PYTHON_PREBACEN"       # dijete ne prebacuje ponovno (nema petlje)


def podrzan(verzija=None, bita64=None):
    """Podržana verzija i 64-bitni Python (onnxruntime i ctranslate2 nemaju 32-bitne kotače)."""
    verzija = tuple(verzija or sys.version_info[:2])[:2]
    bita64 = sys.maxsize.bit_length() == 63 if bita64 is None else bita64
    return verzija in PODRZANI and bita64


def raspon():
    return f"{PODRZANI[0][0]}.{PODRZANI[0][1]}–{PODRZANI[-1][0]}.{PODRZANI[-1][1]}"


def zapisani():
    """Put do Pythona iz python.txt, ili None (nema zapisa ili je taj Python u međuvremenu deinstaliran)."""
    try:
        p = ZAPIS.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return p if p and os.path.lexists(p) else None


def isti(a, b):
    try:
        if os.path.samefile(a, b):
            return True
    except OSError:
        pass
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def zapisi(exe=None):
    exe = str(exe or sys.executable)
    ZAPIS.write_text(exe + "\n", encoding="utf-8")
    return exe


def treba_prebaciti():
    """→ put zapisanog Pythona kad je OVO Shofeova skripta pokrenuta drugim Pythonom, inače None."""
    if os.environ.get(ZASTAVICA) or not sys.argv or not sys.argv[0]:
        return None
    skripta = Path(sys.argv[0])
    try:
        nasa = skripta.suffix == ".py" and skripta.resolve().parent == SCRIPTS
    except OSError:
        return None
    if not nasa or skripta.name == Path(__file__).name:     # --zapisi zapisuje baš Python kojim je pokrenut
        return None
    p = zapisani()
    return p if p and not isti(p, sys.executable) else None


def prebaci():
    p = treba_prebaciti()
    if not p:
        return
    naredba = [p, *(getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv])[1:]]
    os.environ[ZASTAVICA] = "1"
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except (OSError, ValueError, AttributeError):
            pass
    try:
        if os.name != "nt":
            os.execv(p, naredba)
        # Windows: os.execv razbija argumente s razmacima i ne čeka kraj → dijete s istim ulazom / izlazom
        d = subprocess.Popen(naredba)
    except OSError:
        os.environ.pop(ZASTAVICA, None)      # zapisani Python se ne da pokrenuti: nastavi ovim, doctor.py kaže što dalje
        return
    while True:
        try:
            kod = d.wait()
            break
        except KeyboardInterrupt:            # Ctrl+C dobije i dijete; pričekaj da samo završi
            continue
    sys.exit(kod)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, AttributeError):
            pass
    v = sys.version.split()[0]
    if "--zapisi" in argv:
        print(f"Shofe radi s Pythonom {v} ({zapisi()})")
        return 0
    print(f"Python {v}: {sys.executable}")
    print(f"podržan: {'da' if podrzan() else 'ne'} (Shofe radi s 64-bitnim Pythonom {raspon()})")
    print(f"zapisan u python.txt: {zapisani() or '—'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
prebaci()
