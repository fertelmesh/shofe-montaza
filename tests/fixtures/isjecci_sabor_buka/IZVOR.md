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

**M23.3 (titl isječaka nakon Claudea):** `titl_m23_3/skup_buka.json` i `titl_m23_3/skup_tisina.json` — za 8
isječaka koje su agenti M23.2 ocijenili ≥ 7 (isti trenuci i na snimci bez buke, `paket_sabor.json.gz`): riječi
transkripta oko isječka, odsječci iz plan.py, retci transcript.txt, titl kako ga render složi i tekst zapisnika u
rasponu isječka (`tests/titl_isjecaka.py pripremi`). `titl_m23_3/ispravci_{buka,tisina}_opus{1,2}.json` —
ispravci teksta četiriju zasebnih agenata (Claude Opus 5.5) po koraku 7 SKILL.md (Shofe 0.99.74). Sve se dijeli
pod istom licencom (CC BY-SA 4.0) i nije dio Shofea. ODLUKE.md 2026-12-19 M23.3.

**M23.4b2 (pravi govornici):** `govornici_sabor_buka10.json` — odsječci govornika koje je govornici.py (Shofe 0.99.76,
zadano: sherpa-onnx, pyannote segmentation-3.0 MIT, CAM++ VoxCeleb Apache-2.0; filtar tutnjave i čišćenje za
segmentaciju sami se upalili) našao na zvuku ove snimke s bukom (`isjecci.yml` ulaz `govornici` samo, run
50546483197; `tests/govori_isjecaka.py zvuk`). Samo vremena i oznake G1…; dijeli se pod istom licencom (CC BY-SA 4.0)
i nije dio Shofea. ODLUKE.md 2026-12-19 M23.4b2.

**M23.4b3a (vjerojatnost točke):** `tocke_pk_m23_4b3a.json` — za svaki kraj rečenice koji Shofe vidi u transkriptu
ove snimke s bukom (`sabor_buka10`), iste snimke bez buke (`sabor`) i VoxPopuli g1 (`g1`, CC0) samo tri broja:
Parakeetova vjerojatnost točke, stanka iza nje i je li kraj rečenice u referenci (`isjecci.yml`, runovi 50558166651 i
50558168474, Shofe 0.99.77 grana; `tests/tocke_buka.py pk`). Dijeli se pod istom licencom (CC BY-SA 4.0) i nije dio
Shofea. ODLUKE.md 2026-12-20 M23.4b3a.

**M23.4b3b (Claudeova provjera granica):** `ocjene_sabor_buka_b3b_opus{1,2}.json` (cijeli put: teme, trenuci, ocjene),
`ocjene_sabor_buka_b3b_bez_tema_opus{3,4}.json` (ocjene prijedloga isjecci.py bez tema, uputa 0.99.77) i
`ocjene_sabor_buka_b3b_kontrola_opus{5,6}.json` (isto, SKILL.md bez rečenice o provjeri granica) — rad šest zasebnih
agenata (Claude Opus 5.5) na ovom paketu, Shofe 0.99.77 (`mjerenje_isjecaka.py spremi`; tekst isječaka je iz
transkripta ove snimke). Dijeli se pod istom licencom (CC BY-SA 4.0) i nije dio Shofea. ODLUKE.md 2026-12-20 M23.4b3b.
