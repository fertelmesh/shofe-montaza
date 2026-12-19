# Izvor i licenca

`paket_sabor_buka10.json.gz` (tekst govora iz zapisnika i Shofeov transkript, bez zvuka) je ista snimka kao
`tests/fixtures/isjecci_sabor/paket_sabor.json.gz`: ParlaSpeech-HR 2.0 (classla / CLARIN.SI,
https://huggingface.co/datasets/classla/ParlaSpeech-HR; snimke Hrvatskog sabora, sjednice 2017-06-21, 2017-06-27 i
2017-06-28, datoteka `train-00060-of-00326.parquet`, `tests/make_sabor.py`, 26 govora, 26,2 min, sjeme 5), licenca
**CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/). Prije transkripcije dobila je buku auta u vožnji
DEMAND TCAR (Thiemann, Ito, Vincent 2013; Zenodo 1227121, mikrofon 1, CC BY 4.0) na SNR 10 dB u govornom pojasu
(`tests/make_buka_auta.py napravi`); zvuk buke nije u paketu. Transkribirano Shofeom 0.99.74 (motor auto → Parakeet,
put „govor u buci”, model dpdfnet2) u `isjecci.yml` (ulaz `buka` 10, run 50485913093, M23.1). Paket se dijeli pod
istom licencom (CC BY-SA 4.0) i nije dio Shofea (`shofe-montaza/`). ODLUKE.md 2026-12-19 M23.1.

**M23.2 (ukus u buci):** `ocjene_sabor_buka_opus1.json` i `ocjene_sabor_buka_opus2.json` — teme, trenuci i
ocijenjeni isječci (s tekstom transkripta) dvaju zasebnih agenata (Claude Opus 5.5) koji su na ovom paketu radili
„Clips for social media” korake 1–5 iz SKILL.md (Shofe 0.99.74, `mjerenje_isjecaka.py agent` / `spremi`).
`sudac_sabor_sudac1.json` i `sudac_sabor_sudac2.json` — ocjene dvaju slijepih sudaca (Claude Opus 5.5,
`tests/sudac_isjecaka.py`, sjeme 23 i 7) s tekstom zapisnika u rasponu svakog isječka. Sve se dijeli pod istom
licencom (CC BY-SA 4.0) i nije dio Shofea. ODLUKE.md 2026-12-19 M23.2.
