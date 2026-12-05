"""M8.1a: hrvatski whisper (fine-tune) → CTranslate2 za faster-whisper — SAMO za mjerenje u CI-ju.

GoranS/whisper-large-v3-turbo-hr-parla (Apache-2.0): large-v3-turbo dotreniran na ParlaSpeech-HR + ~400 h
hrvatskog govora; autor javlja FLEURS hr test WER 8,66 % naspram 12,73 % za large-v3-turbo. Na HF-u je samo u
formatu transformersa (safetensors F32), a Shofe čita CTranslate2. Pretvorba ovdje treba torch + transformers
(nisu ovisnosti proizvoda) — ako model prođe mjerenje, proizvod dobiva vlastiti put (M8.1b).

    python tests/pretvori_hr_whisper.py hr-model [--repo …] [--kvant int8]

Ono što fine-tune repozitorij ne nosi uzima se iz openai/whisper-large-v3-turbo (ista arhitektura i tokenizator):
tokenizer.json i preprocessor_config.json (128 mel; bez njih faster-whisper uzme 80 mel i tokenizator
whisper-tiny → krivi tokeni) i glave za poravnanje riječi (alignment_heads; bez njih CTranslate2 uzme sve glave
zadnje polovice dekodera → lošija vremena riječi). Što je uzeto odakle piše u `pretvorba.json`.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO = "GoranS/whisper-large-v3-turbo-hr-parla"
OSNOVA = "openai/whisper-large-v3-turbo"
POTREBNE = ("tokenizer.json", "preprocessor_config.json")
# openai/whisper-large-v3-turbo generation_config.json (dekoder 4 sloja × 20 glava); rezerva kad nema mreže
TURBO_GLAVE = [[2, 4], [2, 11], [3, 3], [3, 6], [3, 11], [3, 14]]


def glave_za_poravnanje(gen_fine, gen_osnova, cfg_fine, cfg_osnova=None):
    """→ (glave, izvor). Fine-tune ih rijetko nosi; iste dimenzije dekodera kao turbo → glave turba."""
    if gen_fine and gen_fine.get("alignment_heads"):
        return gen_fine["alignment_heads"], "fine-tune"
    dim = (cfg_fine.get("decoder_layers"), cfg_fine.get("decoder_attention_heads"))
    if cfg_osnova and dim != (cfg_osnova.get("decoder_layers"), cfg_osnova.get("decoder_attention_heads")):
        return None, f"dekoder {dim[0]}×{dim[1]} ≠ osnova — zadano CTranslate2 (zadnja polovica)"
    if gen_osnova and gen_osnova.get("alignment_heads"):
        return gen_osnova["alignment_heads"], OSNOVA
    if dim == (4, 20):
        return TURBO_GLAVE, f"{OSNOVA} (ugrađeno)"
    return None, "zadano CTranslate2 (zadnja polovica)"


def dopuni_config(ct2_dir, glave):
    """Upiše glave za poravnanje u config.json CTranslate2 modela (faster-whisper ih čita odande)."""
    p = Path(ct2_dir) / "config.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    if glave:
        cfg["alignment_heads"] = glave
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def _json(p):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pretvori(izlaz, repo=REPO, kvant="int8"):
    from huggingface_hub import HfApi, snapshot_download
    from ctranslate2.converters import TransformersConverter

    izlaz = Path(izlaz)
    info = HfApi().model_info(repo)
    izvor = Path(snapshot_download(repo, revision=info.sha, allow_patterns=["*.json", "*.safetensors", "*.txt"]))
    osnova = Path(snapshot_download(OSNOVA, allow_patterns=["*.json", "*.txt"]))
    uzeto = {}
    for ime in POTREBNE:          # tokenizator i mel iz osnove kad ih fine-tune nema
        if not (izvor / ime).exists():
            shutil.copy(osnova / ime, izvor / ime)
            uzeto[ime] = OSNOVA
        else:
            uzeto[ime] = repo
    cfg = _json(izvor / "config.json") or {}
    cfg_osnova = _json(osnova / "config.json") or {}
    glave, glave_izvor = glave_za_poravnanje(_json(izvor / "generation_config.json"),
                                             _json(osnova / "generation_config.json"), cfg, cfg_osnova)
    if izlaz.exists():
        shutil.rmtree(izlaz)
    TransformersConverter(str(izvor), copy_files=list(POTREBNE)).convert(str(izlaz), quantization=kvant)
    dopuni_config(izlaz, glave)
    zapis = {"repo": repo, "revizija": info.sha, "licenca": (info.card_data or {}).get("license")
             if isinstance(info.card_data, dict) else getattr(info.card_data, "license", None),
             "kvantizacija": kvant, "uzeto": uzeto, "glave": glave, "glave_izvor": glave_izvor,
             "dekoder": [cfg.get("decoder_layers"), cfg.get("decoder_attention_heads")],
             "koder": [cfg.get("encoder_layers"), cfg.get("encoder_attention_heads")],
             "mel": (_json(izvor / "preprocessor_config.json") or {}).get("feature_size"),
             "velicina_mb": round(sum(f.stat().st_size for f in izlaz.iterdir()) / 2 ** 20)}
    (izlaz / "pretvorba.json").write_text(json.dumps(zapis, ensure_ascii=False, indent=1), encoding="utf-8")
    return zapis


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--kvant", default="int8", help="int8 (CPU ionako računa u int8) | float16")
    a = ap.parse_args(argv)
    z = pretvori(a.izlaz, a.repo, a.kvant)
    print(json.dumps(z, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
