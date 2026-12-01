"""Zajedničko za sve testove: naučeni rječnik i ostali korisnikovi podaci idu u privremenu mapu,
nikad u pravi %LOCALAPPDATA%\\Shofe ili ~/.local/share/shofe."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"

os.environ["SHOFE_PODACI"] = tempfile.mkdtemp(prefix="shofe_podaci_")


# Najsporije datoteke (CI, Windows, M7.3b3 — vidi sažetak posla „Trajanje testova po datoteci").
# Kad se testovi vrte usporedno (pytest-xdist, `-n auto --dist loadfile`), ove idu prve, da na kraju
# ne ostane jedan radnik s dugom datotekom dok ostali čekaju. Bez xdista redoslijed je uobičajen.
SPORE_DATOTEKE = [
    "test_rezija.py", "test_uzorak.py", "test_predlosci_grafika.py", "test_pozadina.py", "test_galerija.py",
    "test_titlovi_grafika.py", "test_klon.py", "test_uspravna_pjesma.py", "test_verzije.py",
    "test_davinci_podcast.py", "test_grafika.py", "test_rjecnik.py", "test_glasnoca_pjesme.py",
    "test_rezija_pjesme.py", "test_nastupi.py", "test_prijevod.py", "test_refren.py", "test_epizoda.py",
]


def spore_prve(imena, spore=SPORE_DATOTEKE):
    """Ključ za stabilno sortiranje: spore datoteke prve (redom iz popisa), ostale iza u svom redu."""
    rang = {ime: i for i, ime in enumerate(spore)}
    return [rang.get(ime, len(spore)) for ime in imena]


def pytest_collection_modifyitems(config, items):
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    kljucevi = spore_prve([Path(str(it.fspath)).name for it in items])
    poredano = [it for _, it in sorted(zip(kljucevi, items), key=lambda p: p[0])]   # stabilno
    items[:] = poredano


def run_script(script, *args):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r.stdout


def napravi_podcast(base):
    """Probna epizoda podcasta u `base` (vidi `podcast`); vrati mapu projekta."""
    sys.path.insert(0, str(ROOT / "tests"))
    import make_rezija as MR
    MR.make(base / "Sunčani4M snimke")
    proj = base / "epizoda"
    run_script("sinkro.py", base / "Sunčani4M snimke", "--out", proj, "--bez-provjere")
    run_script("rezija.py", proj)
    MR.govornici_json(proj)
    raz = json.loads((ROOT / "tests" / "fixtures" / "razgovor.json").read_text(encoding="utf-8"))
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": raz["words"]},
                                                     ensure_ascii=False), encoding="utf-8")
    run_script("rezija.py", proj)
    run_script("plan.py", proj, "--stil", "podcast")
    return proj


def jednom_za_sve(zajednicko, napravi, cekaj=1800.0, korak=0.5):
    """Usporedni radnici (pytest-xdist): prvi koji zauzme bravu napravi `napravi(zajednicko)`, ostali čekaju
    oznaku gotovo. Vrati mapu koju je napravio bilo tko. Ako prvi padne, ostali rade sami (None)."""
    zajednicko.mkdir(parents=True, exist_ok=True)
    brava, gotovo, greska = (zajednicko / n for n in ("_brava", "_gotovo", "_greska"))
    try:
        os.close(os.open(brava, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        kraj = time.monotonic() + cekaj
        while time.monotonic() < kraj:
            if gotovo.exists():
                return Path(gotovo.read_text(encoding="utf-8"))
            if greska.exists():
                return None
            time.sleep(korak)
        return None
    try:
        rez = napravi(zajednicko)
    except BaseException:
        greska.write_text("x", encoding="utf-8")
        raise
    gotovo.write_text(str(rez), encoding="utf-8")
    return rez


@pytest.fixture(scope="session")
def podcast(tmp_path_factory):
    """Probna epizoda podcasta iz make_rezija (zasebni zvuk + široka, kamA, uspravni kamB do 45 s), mapa s
    kvačicama, režija s govornicima iz scenarija, transkript iz razgovor.json, plan stila Podcast.
    Treba je šest testnih datoteka (~1 min za napraviti). Kad testovi idu usporedno (xdist), radi se
    jednom za sve radnike, a svaki radnik dobije svoju kopiju projekta (snimke kamera su zajedničke)."""
    pytest.importorskip("cv2")
    if os.environ.get("PYTEST_XDIST_WORKER"):
        zajednicko = tmp_path_factory.getbasetemp().parent / "podcast čž zajednicko"
        gotov = jednom_za_sve(zajednicko, napravi_podcast)
        if gotov is not None:       # kopija cijele mape (snimke ~8 MB + projekt ~8 MB): test_rezija_pjesme
            base = tmp_path_factory.mktemp("podcast čž")          # treba i podcast.parent / "Sunčani4M snimke"
            for d in (gotov.parent / "Sunčani4M snimke", gotov):
                shutil.copytree(d, base / d.name)
            return base / gotov.name
    return napravi_podcast(tmp_path_factory.mktemp("podcast čž"))
