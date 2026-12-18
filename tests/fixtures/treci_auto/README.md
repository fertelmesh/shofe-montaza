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

## M21.2a — Canary fp32 na skupu `m21_1b3` (0.99.63)

`m21_2a/canary_fp32_{filtar,mijes}_buka.json`: isti 5 reelova, zadržani odsječci plan.py iz
`../ispravak_buka/m21_1b3/skup_buka.json`, `slusatelji_auto.yml` run 50207658108 (PR #282), 4 vCPU.
`filtar` = zvuk kao M21.1a; `mijes` = isti zvuk koji whisper u 0.99.63+ prepoznaje (DPDFNet2 + 50 % izvornog).

| zvuk | WER Canary (whisper / Parakeet 19,7 / 21,7 %) | oba motora krivo → Canary točno | šum / min (Parakeet 8,45) | s po minuti zvuka |
|---|---|---|---|---|
| filtar | 13,5 % | 57 / 193 (29,5 %) | 4,57 | 16,7 |
| **mijes** | 13,5 % | **63 / 193 (32,6 %) — prolazi** | 4,27 | 19,0 (+ čišćenje koje proizvod ionako radi) |

    python tests/treci_auto.py ocijeni tests/fixtures/ispravak_buka/m21_1b3/skup_buka.json \
        tests/fixtures/treci_auto/m21_2a/canary_fp32_filtar_buka.json tests/fixtures/treci_auto/m21_2a/canary_fp32_mijes_buka.json

## M21.2c2a — izdanje `canary-int8pc-v2` (proizvod) na skupu `m21_1b3`

`m21_2c2a/canary_v2_mijes_buka.json`: `treci_auto.py mjeri --model canary-v2 --zvuk mijes` (isti kod i datoteke kao
`canary.py` 0.99.69), s tekstom po komadu (`komadi`) za oznake `[Canary: …]`; `slusatelji_auto.yml` run 50312870486,
Xeon 6975P-C (VNNI), 4 vCPU: WER 13,4 % (whisper 19,7, Parakeet 21,7), oba krivo → Canary točno 59 / 193 = 31 %,
šum 4,2 / min (Parakeet 8,5), 10,7 s po minuti zvuka.
