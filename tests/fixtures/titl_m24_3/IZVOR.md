# Izvor i licenca (M24.3: titl isječka iz epizode nakon Claudea, s oznakama whispera i bez njih)

Samo riječi transkripta, tekst reference i Claudeovi ispravci — bez zvuka. Nije dio Shofea (`shofe-montaza/`).

- `skup_sabor_buka.json` — `tests/titl_isjecaka.py pripremi` (Shofe 0.99.79) na paketu
  `tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz` s ocjenama `ocjene_sabor_buka_opus1/2.json` (isti
  isječci A1–A8 kao M23.3) + `tests/titl_oznake.py pripremi` s whisperom M24.1 (`sabor_buka10_whisper.json`).
  ParlaSpeech-HR (classla / CLARIN.SI, https://huggingface.co/datasets/classla/ParlaSpeech-HR) je **CC BY-SA 4.0**
  (https://creativecommons.org/licenses/by-sa/4.0/), buka auta DEMAND TCAR (Zenodo 1227121, CC BY 4.0) →
  `skup_sabor_buka.json` i `ispravci_sabor_*.json` dijele se pod CC BY-SA 4.0.
- `skup_fleurs_buka.json` — `tests/fixtures/slusatelj_m24_1/fleurs_buka10_skup.json` + `fleurs_buka10_whisper.json`
  kroz `titl_oznake.py pripremi`. FLEURS hr (Google, **CC BY 4.0**, https://huggingface.co/datasets/google/fleurs) +
  DEMAND TCAR (CC BY 4.0) → `skup_fleurs_buka.json` i `ispravci_fleurs_*.json` pod CC BY 4.0.
- `ispravci_<ref>_<oznake|bez>_opus<N>.json` — četiri nova zasebna agenta Claude Opus (2026-12-20), svaki je dobio
  samo `titl_oznake.py zadatak` (FLEURS i Sabor), bez reference: opus1 i opus2 s oznakama, opus3 i opus4 bez.

Ponovno: `python tests/titl_oznake.py ocijeni tests/fixtures/titl_m24_3/skup_fleurs_buka.json --ispravci
oznake1=tests/fixtures/titl_m24_3/ispravci_fleurs_oznake_opus1.json …`. ODLUKE.md 2026-12-20 M24.3.
