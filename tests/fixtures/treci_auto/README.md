# Treći slušatelj u buci auta (M21.1a)

Tekst koji su kandidati čuli na zadržanim odsječcima 5 reelova paketa M20.3c (`../ispravak_buka/m20_3c/`, FLEURS hr
test CC BY 4.0 + DEMAND TCAR 10 dB, isti zvuk kao run 49920462302), zvuk pripremljen kao u proizvodu
(`transcribe.pripremi_zvuk`: filtar niskih 200 Hz u buci). Iz loga `slusatelji_auto.yml` (PR #272), 4 vCPU.

| datoteka | model | s po minuti zvuka |
|---|---|---|
| `canary_int8_buka.json` / `_tisina.json` | Canary-1B-v2 int8 (onnx-asr) | 6,5 / 7,0 |
| `canary_fp32_buka.json` | Canary-1B-v2 fp32 (onnx-asr) | 17,5 |
| `large-v3_buka.json` / `_tisina.json` | whisper large-v3 int8 (faster-whisper, beam 5) | 83,6 / 88,0 |

    python tests/treci_auto.py ocijeni tests/fixtures/ispravak_buka/m20_3c/skup_buka.json \
        tests/fixtures/treci_auto/canary_fp32_buka.json tests/fixtures/treci_auto/large-v3_buka.json
