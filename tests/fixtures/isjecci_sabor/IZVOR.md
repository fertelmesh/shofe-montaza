# Izvor i licenca

`paket_sabor.json.gz` (tekst govora iz zapisnika i Shofeov transkript, bez zvuka) i tekst isječaka u
`ocjene_sabor_*.json` potječu iz ParlaSpeech-HR 2.0 (classla / CLARIN.SI,
https://huggingface.co/datasets/classla/ParlaSpeech-HR; snimke Hrvatskog sabora, sjednice 2017-06-21, 2017-06-27 i
2017-06-28, datoteka `train-00060-of-00326.parquet`), licenca **CC BY-SA 4.0**
(https://creativecommons.org/licenses/by-sa/4.0/). Složeno (`tests/make_sabor.py`, 26 govora, 26,2 min, sjeme 5),
transkribirano Shofeom 0.99.42 (Parakeet) u `isjecci.yml` na PR-u #218; ocjene i teme napisala su dva zasebna
agenta (Claude Opus 5.5) po SKILL.md „Clips for social media” koraci 1–5. Ove datoteke dijele se pod istom licencom
i nisu dio Shofea (`shofe-montaza/`). ODLUKE.md 2026-12-13 M18.2.

**M23.4b2 (pravi govornici):** `govornici_sabor.json` — odsječci govornika koje je govornici.py (Shofe 0.99.76,
zadano) našao na zvuku ove snimke (`isjecci.yml` ulaz `govornici` samo, run 50546481444; `tests/govori_isjecaka.py
zvuk`). Samo vremena i oznake G1…; dijeli se pod istom licencom (CC BY-SA 4.0) i nije dio Shofea. ODLUKE.md
2026-12-19 M23.4b2.
