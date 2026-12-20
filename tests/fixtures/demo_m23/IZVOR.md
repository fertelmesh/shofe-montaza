# Izvor i licenca

`p1.opus`, `p2.opus`, `p3.opus` (prozori 903–936 s, 1540–1569 s i 616–646 s) i `zvuk.json` su zvuk iste snimke kao
paket `tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz`: 26 govora iz **ParlaSpeech-HR 2.0** (classla /
CLARIN.SI, https://huggingface.co/datasets/classla/ParlaSpeech-HR; snimke Hrvatskog sabora, datoteka
`train-00060-of-00326.parquet`, `tests/make_sabor.py`, 25 min, sjeme 5), licenca **CC BY-SA 4.0**
(https://creativecommons.org/licenses/by-sa/4.0/), s bukom auta **DEMAND TCAR** (Thiemann, Ito, Vincent 2013;
https://zenodo.org/records/1227121, CC BY 4.0) na 10 dB u govornom pojasu (`tests/make_buka_auta.py napravi`).
Izrezano u CI-ju (`.github/workflows/demo_m23.yml`, run 50600502898) i uvezeno `tests/make_demo_m23.py uvoz`; vremena
govora provjerena prema paketu (ista snimka). Dijeli se pod licencom CC BY-SA 4.0 i nije dio Shofea (`shofe-montaza/`).

`prijedlozi_prije.json` — prijedlozi isječaka koje je na transkriptu tog paketa složio `isjecci.py predlozi` Shofea
0.99.74 (commit 72c6ccf, M23.1; `make_demo_m23.py prije`), s tekstom transkripta; ista licenca (CC BY-SA 4.0).
ODLUKE.md 2026-12-20 M23.5a.
