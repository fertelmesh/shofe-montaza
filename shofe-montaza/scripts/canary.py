"""Treći slušatelj za titl iz auta: NVIDIA Canary-1B-v2, int8 po kanalu (M21.2c1, 0.99.67; izdanje v2 0.99.69).

Mjerenje M21.2b (run 50224618271): u buci auta 10 dB, na zvuku koji whisper u proizvodu sluša (DPDFNet2 + 50 %
izvornog), Canary od riječi koje ni whisper ni Parakeet ne čuju točno pogodi 33 %, WER 12,6 % (whisper 19,7,
Parakeet 21,7), ~11,6 s po minuti zvuka na 4 vCPU, 1,37 GB. onnx-asr-ov int8 (po tenzoru) u buci ne napiše ništa,
zato Shofe ima svoj izvoz: fp32 (istupakov/canary-1b-v2-onnx, revizija zakucana) → `quantize_dynamic(MatMul,
per_channel=True)` u CI-ju (`.github/workflows/canary_izdanje.yml`), provjeren kroz OVAJ kod na skupu m21_1b3 i
objavljen kao datoteke izdanja na GitHubu, uz SHA256SUMS, LICENSE (CC BY 4.0) i README. Od 0.99.69 izdanje
`canary-int8pc-v2`: težine u 7 bita (`reduce_range`) — v1 (puni int8) je na procesoru bez VNNI-ja (AMD Zen 3,
Intel prije Ice Lakea) pisao „tone, tone, …” jer onnxruntime U8S8 tamo zasiti zbroj u int16 (PR #285); v2 je prije
objave provjeren na 5 runnera s VNNI-jem i bez njega (PR #286).

Model se ne skida sam (velik je): samo `python doctor.py --preuzmi canary`. Montaža ga ne koristi: oznaka
`[Canary: …]` u koraku 7 na putu „govor u buci” (M21.2c2a, tests/canary_oznake.py, 4 + 4 Opus agenta na skupu
m21_1b3) smanji titl iz auta nakon Claudea za samo ~0,4–0,8 krive riječi u minuti (prag 1 / min). Bez njega sve
radi kao prije.

  python canary.py                   stanje modela
  python canary.py snimka.wav|mp4    tekst snimke (hrvatski) [--od S --do S] [--niti N] [--mjeri m.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)

SR = 16000
KOMAD = 30              # s: najdulji komad za naredbeni redak
IZDANJE = "canary-int8pc-v2"
REPO = "fertelmesh/shofe-montaza"
URL = f"https://github.com/{REPO}/releases/download/{IZDANJE}"
POPIS = "SHA256SUMS"
# kontrolna suma datoteke SHA256SUMS objavljenog izdanja (kao poluglas_bert.SHA256): izdanje v2 objavio run
# 50296635074 (`canary_izdanje.yml` s main, cec2c92, težine u 7 bita; provjera kroz ovaj kod na 5 runnera: AMD EPYC
# 7763 bez VNNI-ja ×3 oba krivo → točno 66 / 193, WER 13,1 %; EPYC 9V74 i Xeon 6973P-C s VNNI-jem 59 / 193, WER
# 13,4 %; tekst ≥ 96,2 % isti); kopija popisa u tests/fixtures/canary/SHA256SUMS. Drugi popis na istom tagu =
# odbijeno. (v1, 0.99.67–0.99.68: 63e08ab0…0d4c — bez VNNI-ja „tone, tone, …”.)
POPIS_SHA256 = "6c2304693532cc178264e9443c4c3cebc9048c003258d137b80c8f634fea2fa1"
ONNX_ASR_IME = "nemo-canary-1b-v2"
KVANT = "int8pc"        # onnx-asr traži `<dio>-model.<kvantizacija>.onnx`
NUZNE = ("config.json", "vocab.txt", f"encoder-model.{KVANT}.onnx", f"decoder-model.{KVANT}.onnx")
VELICINA_MB = 1400
SLOBODNO_MB = VELICINA_MB + 600            # skidanje ide uz datoteke, pa malo rezerve
MODEL_HF = "nvidia/canary-1b-v2"
IZVOZ_HF = "istupakov/canary-1b-v2-onnx"
LICENCA = (f"CC BY 4.0 — težine: NVIDIA, {MODEL_HF} (https://huggingface.co/{MODEL_HF}); ONNX izvoz: {IZVOZ_HF}; "
           "int8 po kanalu: Shofe. Model je izmijenjen (kvantiziran). "
           "https://creativecommons.org/licenses/by/4.0/")
_IME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class Greska(Exception):
    pass


# --- gdje je ---------------------------------------------------------------------------------------------------

def mapa_modela(d=None):
    if d is None:
        import govornici   # ista mapa modela kao govornici / Parakeet / poluglas (SHOFE_MODELI, %LOCALAPPDATA%)
        d = govornici.models_dir()
    return Path(d) / IZDANJE


def citaj_popis(tekst):
    """`sha256sum` ispis → {ime: sha256}. Samo obična imena (bez mapa i „..”), sve nužne datoteke moraju biti tu."""
    out = {}
    for red in str(tekst).splitlines():
        red = red.strip()
        if not red:
            continue
        dijelovi = red.split()
        if len(dijelovi) != 2:
            raise Greska(f"{POPIS}: neispravan redak {red[:60]!r}")
        sha, ime = dijelovi[0].lower(), dijelovi[1].lstrip("*")
        if not re.fullmatch(r"[0-9a-f]{64}", sha) or not _IME.match(ime) or ".." in ime:
            raise Greska(f"{POPIS}: neispravan redak {red[:60]!r}")
        out[ime] = sha
    nema = [n for n in NUZNE if n not in out]
    if nema:
        raise Greska(f"{POPIS} nema {', '.join(nema)} — izdanje nije potpuno; javi agentu (issue)")
    return out


def popis_na_disku(d=None):
    """{ime: sha} iz preuzete mape ili None. Popis se upisuje ZADNJI, pa njegovo postojanje znači gotovo."""
    p = mapa_modela(d) / POPIS
    if not p.is_file():
        return None
    try:
        return citaj_popis(p.read_text(encoding="utf-8"))
    except Greska:
        return None


def ima_model(d=None):
    popis = popis_na_disku(d)
    m = mapa_modela(d)
    return bool(popis) and all((m / ime).is_file() for ime in popis)


def velicina(d=None):
    popis = popis_na_disku(d) or {}
    m = mapa_modela(d)
    return sum((m / ime).stat().st_size for ime in popis if (m / ime).is_file())


def stara_izdanja(d=None):
    """Mape starih izdanja uz trenutno (v1 do 0.99.68: bez VNNI-ja piše „tone, tone, …”) — samo zauzimaju mjesto."""
    m = mapa_modela(d)
    if not m.parent.is_dir():
        return []
    return sorted(p for p in m.parent.glob("canary-int8pc-v*") if p.is_dir() and p.name != IZDANJE)


def stanje(d=None):
    """(ok, poruka) za doctor.py. Bez modela nije greška: sve radi kao prije."""
    stara = stara_izdanja(d)
    napomena = ("" if not stara else
                f"; staro izdanje možeš obrisati (ne koristi se): {', '.join(str(s) for s in stara)}")
    if ima_model(d):
        return True, (f"Canary-1B-v2 int8 {velicina(d) / 1e6:.0f} MB ({mapa_modela(d)}) — treći slušatelj za titl "
                      "iz auta (montaža ga još ne koristi)" + napomena)
    return False, (f"Canary nije preuzet (~{VELICINA_MB / 1000:.1f} GB; `python doctor.py --preuzmi canary`) — "
                   "zasad ne treba, montaža radi i bez njega" + napomena)


# --- preuzimanje -----------------------------------------------------------------------------------------------

def _sha256(put):
    h = hashlib.sha256()
    with open(put, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _ua():
    try:
        from common import version
        return f"shofe/{version()}"
    except Exception:  # noqa: BLE001
        return "shofe"


def _otvori(url, timeout=60):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": _ua()}), timeout=timeout)


def _skini(url, dest, ispis=print):
    """Isto kao poluglas_bert: preko `dest.dio`, prekinuto skidanje nastavi (HTTP Range)."""
    import poluglas_bert
    poluglas_bert._skini(url, dest, ispis=ispis)


def slobodno_mb(m):
    p = Path(m)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 1e6
    except OSError:
        return None


def ensure_model(d=None, ispis=print, url=URL, skini=_skini, otvori=_otvori, slobodno=slobodno_mb):
    """Mapa modela; skine izdanje (SHA256SUMS pa svaku datoteku s provjerom) kad nedostaje. Kriva suma = greška
    (ta datoteka se ne zadrži). Već skinute ispravne datoteke se ne skidaju ponovo; prekinuta nastavlja."""
    m = mapa_modela(d)
    if ima_model(d):
        return m
    m.mkdir(parents=True, exist_ok=True)
    try:
        with otvori(f"{url}/{POPIS}") as r:
            sirovo = r.read()
    except Exception as e:  # noqa: BLE001
        raise Greska(f"ne mogu skinuti {url}/{POPIS}: {e}. Provjeri internet (treba samo prvi put).") from e
    if POPIS_SHA256 and hashlib.sha256(sirovo).hexdigest() != POPIS_SHA256:
        raise Greska(f"{POPIS} izdanja {IZDANJE} nije onaj s kojim je Shofe provjeren — javi agentu (issue)")
    popis = citaj_popis(sirovo.decode("utf-8", "replace"))
    fali = [ime for ime, sha in popis.items() if not ((m / ime).is_file() and _sha256(m / ime) == sha)]
    slob = slobodno(m)
    if fali and slob is not None and slob < SLOBODNO_MB:
        raise Greska(f"na disku je {slob / 1000:.1f} GB slobodno, a Canary treba ~{SLOBODNO_MB / 1000:.1f} GB "
                     f"({m}) — oslobodi mjesta pa ponovi")
    if fali:
        ispis(f"Skidam Canary-1B-v2 int8 (~{VELICINA_MB / 1000:.1f} GB, {len(fali)} datoteka) u {m} — samo jednom.",
              flush=True)
    for ime in fali:
        dl = m / (ime + ".skinuto")
        ispis(f" {ime}", flush=True)
        try:
            skini(f"{url}/{ime}", dl, ispis=ispis)
        except Exception as e:  # noqa: BLE001
            raise Greska(f"ne mogu skinuti {url}/{ime}: {e}. Provjeri internet; ako se skidanje prekinulo, ista "
                         "naredba nastavlja.") from e
        dobiveno = _sha256(dl)
        if dobiveno != popis[ime]:
            dl.unlink(missing_ok=True)
            raise Greska(f"{ime}: kontrolna suma ne odgovara ({dobiveno[:12]}… umjesto {popis[ime][:12]}…) — "
                         "datoteka obrisana; pokušaj ponovo, a ako se ponovi, javi agentu (issue).")
        dl.replace(m / ime)
    for ime in ("README.md", "LICENSE"):
        try:
            with otvori(f"{url}/{ime}") as r:
                (m / ime).write_bytes(r.read())
        except Exception:  # noqa: BLE001 — samo zapis
            pass
    (m / "LICENCA.txt").write_text(LICENCA + f"\nhttps://github.com/{REPO}/releases/tag/{IZDANJE}\n",
                                   encoding="utf-8")
    (m / POPIS).write_bytes(sirovo)          # zadnje: znak da je sve tu
    return m


# --- prepoznavanje ---------------------------------------------------------------------------------------------

def zadane_niti():
    try:
        import procesor
        return procesor.broj_niti()
    except Exception:  # noqa: BLE001
        return min(4, os.cpu_count() or 1)


def ucitaj(mapa=None, niti=None):
    """→ prepoznaj(zvuk float32 16 kHz) → tekst (hrvatski, s interpunkcijom). `mapa`: preuzeta mapa izdanja (ili
    mapa koju je CI upravo kvantizirao — ista imena datoteka)."""
    import onnxruntime as rt
    try:
        import onnx_asr
    except ImportError as e:
        raise Greska("nema paketa onnx-asr (`python doctor.py --popravi`)") from e
    m = Path(mapa) if mapa else mapa_modela()
    nema = [n for n in NUZNE if not (m / n).is_file()]
    if nema:
        raise Greska(f"Canary nije preuzet ({m}: nema {', '.join(nema)}; `python doctor.py --preuzmi canary`)")
    so = rt.SessionOptions()
    so.intra_op_num_threads = int(niti or zadane_niti())
    asr = onnx_asr.load_model(ONNX_ASR_IME, path=str(m), quantization=KVANT, sess_options=so,
                              providers=["CPUExecutionProvider"])

    def prepoznaj(x):
        import numpy as np
        x = np.asarray(x, np.float32).reshape(-1)
        if len(x) < SR // 10:
            return ""
        return str(asr.recognize(x, sample_rate=SR, language="hr")).strip()
    return prepoznaj


def mjerenje(ucit, dt, minuta, niti, tekst):
    """Zapis za `--mjeri` (M21.2c1b, kao poluglas_bert.izmjeri): vremena, vrh RAM-a, procesor, tekst."""
    import poluglas_bert            # vrh_ram_mb / opis_procesora (isto mjerenje za oba velika modela)
    ram = poluglas_bert.vrh_ram_mb()
    return {"ucitavanje_s": round(ucit, 1), "s": round(dt, 2), "minuta_zvuka": round(minuta, 3),
            "s_po_minuti": round(dt / max(minuta, 1e-6), 2), "niti": int(niti or zadane_niti()),
            "jezgri": os.cpu_count(), "sustav": sys.platform, "vrh_ram_mb": None if ram is None else round(ram),
            **poluglas_bert.opis_procesora(), "tekst": tekst}


def _citaj_zvuk(put):
    import transcribe
    return transcribe.load_audio(str(put))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("snimka", nargs="?")
    ap.add_argument("--od", type=float, default=0.0)
    ap.add_argument("--do", dest="do_", type=float, default=None)
    ap.add_argument("--niti", type=int, default=None)
    ap.add_argument("--mapa", default=None, help="mapa modela (zadano: preuzeto izdanje)")
    ap.add_argument("--mjeri", default=None, help="zapiši učitavanje, s po minuti zvuka i tekst u JSON")
    a = ap.parse_args(argv)
    if not a.snimka:
        ok, poruka = stanje()
        print(f"{'[OK]' if ok else '[--]'} canary: {poruka}")
        return 0
    try:
        t = time.perf_counter()
        f = ucitaj(a.mapa, a.niti)
        ucit = time.perf_counter() - t
        x = _citaj_zvuk(a.snimka)
        x = x[int(a.od * SR):int(a.do_ * SR) if a.do_ else None]
        t = time.perf_counter()
        # Canary sluša komade do ~40 s (u montaži zadržane odsječke ≤ 30 s); dulja snimka ide po 30 s
        tekst = " ".join(s for s in (f(x[i:i + KOMAD * SR]) for i in range(0, len(x), KOMAD * SR)) if s)
        dt = time.perf_counter() - t
    except Greska as ex:
        print(f"[!!] canary: {ex}")
        return 1
    print(tekst)
    minuta = len(x) / SR / 60
    print(f"(učitavanje {ucit:.1f} s; {dt:.1f} s za {minuta:.2f} min zvuka = "
          f"{dt / max(minuta, 1e-6):.1f} s po minuti)", file=sys.stderr)
    if a.mjeri:
        mj = mjerenje(ucit, dt, minuta, a.niti, tekst)
        Path(a.mjeri).parent.mkdir(parents=True, exist_ok=True)
        Path(a.mjeri).write_text(json.dumps(mj, ensure_ascii=False, indent=1), encoding="utf-8")
        ram = "?" if mj["vrh_ram_mb"] is None else f"{mj['vrh_ram_mb'] / 1024:.1f} GB"
        print(f"(vrh RAM-a {ram}; {mj.get('procesor') or '?'}, {mj['niti']} niti)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
