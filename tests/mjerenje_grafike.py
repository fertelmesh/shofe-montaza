"""Koliko traje HyperFrames render grafike (M7.3b4): broj Chromeova po renderu (`-w`) i više rendera odjednom.

CI (`grafika_brzina.yml`, Linux i Windows) ovo pokreće kad se mijenja grafika.py; tablica ide u sažetak posla.
Pitanja:
  1. jedna grafika veličine iz testova (270×480, 75 sličica) i jedna kao u pravom reelu (1080×1920, 150 sličica):
     je li `-w 1` ili `-w 2` brži od HyperFramesova „auto"?
  2. četiri grafike odjednom (kao 4 usporedna testa): red čekanja (jedan po jedan) ili bez reda
     (HYPERFRAMES_RENDER_LOCK=off) s jednim Chromeom po renderu?
  3. proizvod (M7.3b4c): četiri grafike jednog reela (1080×1920) kroz `pripremi_sve` — jedna po jedna
     (SHOFE_HF_ISTODOBNO=1) ili zadano (više odjednom, svaka na svom mjestu u redu); koliko memorije uzmu.

    python tests/mjerenje_grafike.py [--mapa DIR] [--json out.json]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import grafika  # noqa: E402

PREDLOSCI = ["kartica", "brojac", "citat", "popis"]


def _okolina(radnici=None, bez_reda=False, istodobno=None):
    for k in ("SHOFE_HF_RADNICI", "HYPERFRAMES_RENDER_LOCK", "SHOFE_HF_ISTODOBNO"):
        os.environ.pop(k, None)
    if radnici:
        os.environ["SHOFE_HF_RADNICI"] = str(radnici)
    if bez_reda:
        os.environ["HYPERFRAMES_RENDER_LOCK"] = "off"
    if istodobno:
        os.environ["SHOFE_HF_ISTODOBNO"] = str(istodobno)


class Memorija:
    """Najveći pad slobodne memorije sustava dok traje blok (GB) — Chromeovi i ffmpeg zajedno."""

    def __enter__(self):
        self.pocetak = grafika.slobodni_ram_gb() or 0.0
        self.najmanje, self._stop = self.pocetak, threading.Event()
        self._t = threading.Thread(target=self._mjeri, daemon=True)
        self._t.start()
        return self

    def _mjeri(self):
        while not self._stop.wait(0.2):
            r = grafika.slobodni_ram_gb()
            if r is not None:
                self.najmanje = min(self.najmanje, r)

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()
        self.gb = max(0.0, self.pocetak - self.najmanje)


def jedna(mapa, oznaka, ime, W, H, n, fps=30):
    """Renderiraj jednu grafiku u novu mapu (bez predmemorije) → sekunde."""
    m = grafika.predlosci()[ime]
    g = {"id": oznaka, "s": 0.0, "n": n, "p": {"predlozak": ime, "varijable": m["primjer"]},
         "stil": grafika.boje_stila(None)}
    d = Path(mapa) / oznaka
    shutil.rmtree(d, ignore_errors=True)
    t = time.perf_counter()
    f, nov = grafika.pripremi(d, g, W, H, fps)
    s = time.perf_counter() - t
    if not nov or grafika.broj_slicica(f) < n:
        raise RuntimeError(f"{oznaka}: render nije valjan")
    return s


def reel(mapa, oznaka, k=4, W=1080, H=1920, n=90, fps=30):
    """k grafika jednog videa kroz pripremi_sve (kao render.py) → (sekunde, GB memorije)."""
    d = Path(mapa) / oznaka
    shutil.rmtree(d, ignore_errors=True)
    gs = []
    for i in range(k):
        ime = PREDLOSCI[i % len(PREDLOSCI)]
        gs.append({"id": f"E{i + 1}", "s": 2.0 * i, "n": n,
                   "p": {"predlozak": ime, "varijable": grafika.predlosci()[ime]["primjer"]},
                   "stil": grafika.boje_stila(None)})
    with Memorija() as m:
        t = time.perf_counter()
        rez = grafika.pripremi_sve(d, gs, W, H, fps)
        s = time.perf_counter() - t
    for g in gs:
        r = rez[g["id"]]
        if not isinstance(r, tuple) or not r[1] or grafika.broj_slicica(r[0]) < n:
            raise RuntimeError(f"{oznaka}/{g['id']}: render nije valjan ({r})")
    return s, m.gb


def mjeri(mapa):
    red = []

    def zapis(pitanje, postavka, sekunde, renderi=1, ram=None):
        red.append({"pitanje": pitanje, "postavka": postavka, "sekunde": round(sekunde, 1), "renderi": renderi,
                    **({"ram_gb": round(ram, 2)} if ram is not None else {})})
        print(f"{pitanje:<28} {postavka:<30} {sekunde:7.1f} s" + (f"  {ram:.2f} GB" if ram is not None else ""),
              flush=True)

    _okolina()
    jedna(mapa, "zagrijavanje", "kartica", 270, 480, 30)          # prvi Chrome je uvijek sporiji
    for naziv, W, H, n in (("test 270×480, 75 sl.", 270, 480, 75), ("reel 1080×1920, 150 sl.", 1080, 1920, 150)):
        for w in ("auto", "1", "2"):
            _okolina(radnici=w)
            zapis(naziv, f"-w {w}", jedna(mapa, f"j_{W}_{w}", "kartica", W, H, n))

    # 3. proizvod: grafike jednog reela (zadani red čekanja, kao kod Marka)
    _okolina(istodobno=1)
    s, ram = reel(mapa, "reel1")
    zapis("4 grafike reela 1080×1920", "jedna po jedna", s, 4, ram)
    _okolina()
    n = grafika.istodobno(4)
    s, ram = reel(mapa, "reelN")
    zapis("4 grafike reela 1080×1920", f"zadano ({n} odjednom)", s, 4, ram)

    def cetiri(oznaka):
        with ThreadPoolExecutor(4) as ex:
            t = time.perf_counter()
            list(ex.map(lambda i: jedna(mapa, f"{oznaka}{i}", PREDLOSCI[i], 270, 480, 75), range(4)))
            return time.perf_counter() - t

    _okolina(radnici="auto")
    zapis("4 odjednom (test veličina)", "red čekanja, -w auto", cetiri("red"), 4)
    _okolina(radnici=1, bez_reda=True)
    zapis("4 odjednom (test veličina)", "bez reda, -w 1", cetiri("bez1"), 4)
    _okolina(radnici=2, bez_reda=True)
    zapis("4 odjednom (test veličina)", "bez reda, -w 2", cetiri("bez2"), 4)
    _okolina()
    return red


def tablica(red, sustav=""):
    out = [f"### HyperFrames render grafike {sustav}".rstrip(), "",
           "| pitanje | postavka | sekunde | memorija |", "|---|---|---:|---:|"]
    for r in red:
        mem = f"{r['ram_gb']:.2f} GB" if "ram_gb" in r else ""
        out.append(f"| {r['pitanje']} | {r['postavka']} | {r['sekunde']:.1f} | {mem} |")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mapa", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--sustav", default=sys.platform)
    a = ap.parse_args()
    ok, msg = grafika.stanje()
    if not ok:
        sys.exit(f"HyperFrames nije spreman: {msg}")
    mapa = Path(a.mapa) if a.mapa else Path(tempfile.mkdtemp(prefix="shofe_hf_"))
    mapa.mkdir(parents=True, exist_ok=True)
    print(f"{msg}; jezgre: {os.cpu_count()}", flush=True)
    red = mjeri(mapa)
    print()
    print(tablica(red, a.sustav))
    if a.json:
        Path(a.json).write_text(json.dumps({"sustav": a.sustav, "jezgre": os.cpu_count(), "red": red},
                                           ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
