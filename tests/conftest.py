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
# M7.5b4c3c2: zadani `--motor auto` bira Parakeet za snimku ≥ 5 min (prvi put skida ~2,6 GB). Testovi koji ne
# zadaju motor provjeravaju whisper (lažni faster_whisper) → whisper; `auto` ima svoje testove (test_motor_auto.py).
os.environ.setdefault("SHOFE_MOTOR", "whisper")
# M16.3: analyze.py traži smijeh i pljesak modelom oznaka zvuka (prvi put ga skida). U testovima samo ako je model
# već skinut (CI: predmemorija modela) — usporedni radnici ne skidaju isti model istodobno.
os.environ.setdefault("SHOFE_ZVUKOVI", "ako_postoji")
# M17.3b: drugi slušatelj (Parakeet uz whisper u reelu) radi kad je model Parakeeta na disku — u testovima samo
# kad ga test uključi (test_slusatelj.py), da lažni whisper testovi ostanu isti i na stroju s modelom.
os.environ.setdefault("SHOFE_DRUGI_SLUSATELJ", "0")


# Najsporije datoteke (CI, Windows, M7.3b3 — vidi sažetak posla „Trajanje testova po datoteci").
# Kad se testovi vrte usporedno (pytest-xdist, `-n auto --dist loadfile`), ove idu prve, da na kraju
# ne ostane jedan radnik s dugom datotekom dok ostali čekaju. Bez xdista redoslijed je uobičajen.
SPORE_DATOTEKE = [
    "test_rezija.py", "test_uzorak.py", "test_predlosci_grafika.py", "test_pozadina.py", "test_galerija.py",
    "test_titlovi_grafika.py", "test_klon.py", "test_uspravna_pjesma.py", "test_verzije.py",
    "test_davinci_podcast.py", "test_grafika.py", "test_rjecnik.py", "test_glasnoca_pjesme.py",
    "test_rezija_pjesme.py", "test_nastupi.py", "test_prijevod.py", "test_refren.py", "test_epizoda.py",
    "test_uvoz.py",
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


def napravi_skicu(base):
    """Prvi korak probne epizode u `base`: kamere i zvuk (make_rezija) u „Sunčani4M snimke", sinkronizacija i prva
    režija bez govornika (radna skica). Ispis režije u `base/rezija.txt`. Vrati mapu projekta."""
    sys.path.insert(0, str(ROOT / "tests"))
    import make_rezija as MR
    MR.make(base / "Sunčani4M snimke")
    proj = base / "epizoda"
    run_script("sinkro.py", base / "Sunčani4M snimke", "--out", proj, "--bez-provjere")
    (base / "rezija.txt").write_text(run_script("rezija.py", proj), encoding="utf-8")
    return proj


def preseli(proj, snimke, base, ime_projekta="epizoda", ime_snimki="Sunčani4M snimke"):
    """Kopija projekta i snimki u `base`; sinkro.json pokazuje na kopije snimki (ne na izvorne), pa kopija smije
    mijenjati svoje snimke. Vrati mapu kopije projekta."""
    novo_snim, novi = base / ime_snimki, base / ime_projekta
    shutil.copytree(snimke, novo_snim)
    shutil.copytree(proj, novi)
    sp = novi / "sinkro.json"
    s = json.loads(sp.read_text(encoding="utf-8"))
    for e in s["izvori"]:
        e["datoteka"] = str((novo_snim / Path(e["datoteka"]).name).resolve())
    sp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return novi


def zajednicka_skica(tmp_path_factory):
    """Radna skica probne epizode jednom za sve radnike (xdist; M7.3b4b). Vrati mapu projekta ili None (bez
    xdista ili kad je prvi pao): onda pozivatelj radi sam."""
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return None
    return jednom_za_sve(tmp_path_factory.getbasetemp().parent / "skica čž zajednicko", napravi_skicu)


def napravi_podcast(base, skica=None):
    """Probna epizoda podcasta u `base` (vidi `podcast`); vrati mapu projekta. `skica` = gotova radna skica
    (napravi_skicu) koja se kopira umjesto da se snimke, sinkronizacija i prva režija rade ponovo."""
    sys.path.insert(0, str(ROOT / "tests"))
    import make_rezija as MR
    if skica is None:
        proj = napravi_skicu(base)
    else:
        proj = preseli(skica, skica.parent / "Sunčani4M snimke", base)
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
                try:
                    return Path(gotovo.read_text(encoding="utf-8"))
                except PermissionError:
                    # Windows: oznaka upravo preimenovana (os.replace) ili je antivirus drži otvorenu →
                    # kratko „access denied” (PR #280, test_jednom_za_sve_radi_samo_prvi); pokušaj ponovo
                    time.sleep(korak)
                    continue
            if greska.exists():
                return None
            time.sleep(korak)
        return None
    try:
        rez = napravi(zajednicko)
    except BaseException:
        _upisi_odjednom(greska, "x")
        raise
    _upisi_odjednom(gotovo, str(rez))
    return rez


def _upisi_odjednom(put, tekst):
    """Oznaka se pojavi tek s cijelim sadržajem (os.replace): `write_text` prvo napravi praznu datoteku, pa je
    radnik koji čeka na Windowsu znao pročitati "" → Path('.') (test_ci_brzina, PR #174)."""
    tmp = put.with_name(put.name + ".tmp")
    tmp.write_text(tekst, encoding="utf-8")
    os.replace(tmp, put)


@pytest.fixture(scope="session")
def podcast(tmp_path_factory):
    """Probna epizoda podcasta iz make_rezija (zasebni zvuk + široka, kamA, uspravni kamB do 45 s), mapa s
    kvačicama, režija s govornicima iz scenarija, transkript iz razgovor.json, plan stila Podcast.
    Treba je šest testnih datoteka (~1 min za napraviti). Kad testovi idu usporedno (xdist), radi se
    jednom za sve radnike, a svaki radnik dobije svoju kopiju projekta (snimke kamera su zajedničke)."""
    pytest.importorskip("cv2")
    if os.environ.get("PYTEST_XDIST_WORKER"):
        zajednicko = tmp_path_factory.getbasetemp().parent / "podcast čž zajednicko"
        skica = zajednicka_skica(tmp_path_factory)
        gotov = jednom_za_sve(zajednicko, lambda b: napravi_podcast(b, skica))
        if gotov is not None:       # kopija cijele mape (snimke ~8 MB + projekt ~8 MB): test_rezija_pjesme
            base = tmp_path_factory.mktemp("podcast čž")          # treba i podcast.parent / "Sunčani4M snimke"
            for d in (gotov.parent / "Sunčani4M snimke", gotov):
                shutil.copytree(d, base / d.name)
            return base / gotov.name
    return napravi_podcast(tmp_path_factory.mktemp("podcast čž"))
