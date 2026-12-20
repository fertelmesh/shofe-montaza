# Izvor i licenca

`A2.opus`, `A6.opus` (isječci A2 237,0–279,5 s i A6 906,9–933,5 s, ±0,5 s) i `zvuk.json` su zvuk iste epizode kao skup
`tests/fixtures/titl_m24_3/skup_fleurs_buka.json` (M24.1 / M24.3): rečenice **FLEURS hr_hr test** (Google,
https://huggingface.co/datasets/google/fleurs), licenca **CC BY 4.0** (https://creativecommons.org/licenses/by/4.0/),
složene u razgovor dvaju glasova od 25 min (`tests/make_fleurs_razgovor.py`, sjeme 7), s bukom auta **DEMAND TCAR**
(Thiemann, Ito, Vincent 2013; https://zenodo.org/records/1227121, CC BY 4.0) na 10 dB u govornom pojasu
(`tests/make_buka_auta.py napravi`). Izrezano u CI-ju (`.github/workflows/demo_m24.yml`) i uvezeno
`tests/make_demo_m24.py uvoz`; rečenice reference u oba prozora provjerene prema skupu (ista epizoda). Dijeli se pod
licencom CC BY 4.0 (navesti FLEURS i DEMAND) i nije dio Shofea (`shofe-montaza/`). ODLUKE.md 2026-12-20 M24.4a.
