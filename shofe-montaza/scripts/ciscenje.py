"""M21.1b2: neuronsko uklanjanje buke (sherpa-onnx OfflineSpeechDenoiser) — samo mjerni prekidač.

Put „govor u buci” (transcribe.py, uz jaku tutnjavu) zadano čisti zvuk spektralnim oduzimanjem stalne buke
(`govornici.ocisti_spektar`). Za mjerenje M21.1b2 isti put može umjesto toga koristiti neuronski model:

    SHOFE_CISCENJE_MODEL=gtcrn | dpdfnet_baseline | dpdfnet2 | dpdfnet4
    SHOFE_CISCENJE_PRIGUSENJE=12   (samo DPDFNet: najviše toliko dB prigušenja, 0 = bez granice)

Modeli su ONNX izvozi iz izdanja sherpa-onnx „speech-enhancement-models” (16 kHz, procesor):
GTCRN (Rong i sur., ICASSP 2024; MIT, ~48 K parametara) i DPDFNet (Ceva, 2025; Apache-2.0, 2,3–2,8 M parametara).
sherpa-onnx (Apache-2.0) je već ovisnost Shofea; skida se samo model (0,5–12 MB) u mapu modela, prvi put.
Bez prekidača se ništa ne mijenja i ništa ne skida.
"""
import os
from pathlib import Path

SR = 16000
IZDANJE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/"
# ime → (datoteka, sha256, licenca, vrsta)
MODELI = {
    "gtcrn": ("gtcrn_simple.onnx", "e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534",
              "MIT (github.com/Xiaobin-Rong/gtcrn)", "gtcrn"),
    "dpdfnet_baseline": ("dpdfnet_baseline.onnx",
                         "debaf0e8893479fca91b8b4c1eae8db195aa8980ccc9012f5809fde2b738151a",
                         "Apache-2.0 (huggingface.co/Ceva-IP/DPDFNet)", "dpdfnet"),
    "dpdfnet2": ("dpdfnet2.onnx", "ce35d6025fc71df0ef10d1540e1b7916837bbfe5f6896deb744508d2cad487a9",
                 "Apache-2.0 (huggingface.co/Ceva-IP/DPDFNet)", "dpdfnet"),
    "dpdfnet4": ("dpdfnet4.onnx", "71b588bc26163941aa82a592cce924b08c1fbdc0879fe44f5a2d4eac44bd8420",
                 "Apache-2.0 (huggingface.co/Ceva-IP/DPDFNet)", "dpdfnet"),
}
# zvuk se čisti u blokovima (cijela epizoda odjednom = stotine MB značajki); preklop se pretapa linearno
BLOK_S = 30.0
PREKLOP_S = 0.5


def model_iz_okoline():
    """SHOFE_CISCENJE_MODEL → ime iz MODELI ili None (spektralno oduzimanje, proizvod). Nepoznato → ValueError."""
    v = (os.environ.get("SHOFE_CISCENJE_MODEL") or "").strip().lower().replace("-", "_")
    if not v or v in ("spektar", "0"):
        return None
    if v in ("gtcrn_simple",):
        v = "gtcrn"
    if v not in MODELI:
        raise ValueError(f"SHOFE_CISCENJE_MODEL={v}: poznati su {', '.join(MODELI)}")
    return v


def prigusenje_iz_okoline():
    """SHOFE_CISCENJE_PRIGUSENJE (dB, ≥ 0; zarez ili točka) → float ili None."""
    v = (os.environ.get("SHOFE_CISCENJE_PRIGUSENJE") or "").strip().replace(",", ".")
    if not v:
        return None
    try:
        return max(0.0, float(v))
    except ValueError:
        return None


def ensure_model(ime, d=None, skini=None, ispis=print):
    """Putanja modela `ime` u mapi modela; skine ga prvi put (kriva kontrolna suma → upozorenje, kao govornici)."""
    import govornici
    datoteka, digest, licenca, _ = MODELI[ime]
    d = Path(d or govornici.models_dir()) / "ciscenje"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / datoteka
    if not dest.exists():
        ispis(f"Prvo pokretanje: skidam model za uklanjanje buke ({ime}) u {d}", flush=True)
        (skini or govornici._download)(IZDANJE + datoteka, dest)
        if govornici.sha256(dest) != digest:
            ispis(f"  Upozorenje: {datoteka} ima drugu kontrolnu sumu nego što je Shofe provjerio. Nastavljam.",
                  flush=True)
        (d / f"{Path(datoteka).stem}-LICENCA.txt").write_text(
            f"{datoteka}: {licenca}\nIzvor: {IZDANJE}{datoteka}\n", encoding="utf-8")
    return dest


_DENOISER = {}


def _denoiser(ime, prigusenje=None, niti=None):
    kljuc = (ime, prigusenje, niti)
    if kljuc not in _DENOISER:
        import sherpa_onnx as so
        put = str(ensure_model(ime))
        mc = so.OfflineSpeechDenoiserModelConfig(num_threads=int(niti or min(4, os.cpu_count() or 1)))
        vrsta = MODELI[ime][3]
        if vrsta == "gtcrn":
            mc.gtcrn.model = put
        else:
            mc.dpdfnet.model = put
            if prigusenje:
                mc.dpdfnet.attenuation_limit_db = float(prigusenje)
        cfg = so.OfflineSpeechDenoiserConfig(model=mc)
        if not cfg.validate():
            raise RuntimeError(f"sherpa-onnx ne prihvaća model {put}")
        _DENOISER.clear()
        _DENOISER[kljuc] = so.OfflineSpeechDenoiser(cfg)
    return _DENOISER[kljuc]


def provjeri(ime, prigusenje=None):
    """sherpa-onnx učita model (OfflineSpeechDenoiser s GTCRN / DPDFNet-om); inače iznimka."""
    _denoiser(ime, prigusenje)


def po_blokovima(x, fn, sr=SR, blok_s=BLOK_S, preklop_s=PREKLOP_S):
    """fn(dio) → očišćen dio iste duljine, na blokovima `blok_s` s preklopom `preklop_s` (linearno pretapanje).
    Ista duljina kao x, float32."""
    import numpy as np
    x = np.asarray(x, np.float32)
    n, p = int(blok_s * sr), int(preklop_s * sr)
    if len(x) <= n + p:
        return _ista_duljina(fn(x), len(x))
    out = np.zeros(len(x), np.float32)
    korak = n
    pocetak = 0
    prije = None                   # zadnjih p uzoraka prethodnog bloka (za pretapanje)
    while pocetak < len(x):
        a = pocetak
        b = min(len(x), pocetak + korak + p)
        y = _ista_duljina(fn(x[a:b]), b - a)
        if prije is not None:
            k = min(p, len(y))
            w = np.linspace(0.0, 1.0, k, dtype=np.float32)
            y[:k] = prije[:k] * (1 - w) + y[:k] * w
        kraj = b if b == len(x) else b - p
        out[a:kraj] = y[:kraj - a]
        prije = y[kraj - a:] if b < len(x) else None
        pocetak = kraj
    return out


def _ista_duljina(y, n):
    import numpy as np
    y = np.asarray(y, np.float32)
    if len(y) >= n:
        return y[:n].copy()
    return np.concatenate([y, np.zeros(n - len(y), np.float32)])


def ocisti(x, ime, prigusenje=None, sr=SR):
    """Neuronsko uklanjanje buke modelom `ime` (16 kHz). Ista duljina, float32."""
    if sr != SR:
        raise ValueError(f"čišćenje očekuje {SR} Hz, dobilo {sr}")
    d = _denoiser(ime, prigusenje)
    return po_blokovima(x, lambda dio: d.run(dio, SR).samples)
