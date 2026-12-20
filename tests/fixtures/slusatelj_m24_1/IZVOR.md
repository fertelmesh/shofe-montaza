# Izvor i licenca (M24.1: whisper na rasponima isječaka iz epizode)

`slusatelj_isjecaka.yml` run 50624108453 (grana M24.1, Shofe 0.99.78), `tests/slusatelj_isjecaka.py`. Samo riječi
transkripta i tekst reference — bez zvuka. Nije dio Shofea (`shofe-montaza/`).

- `sabor_buka10_whisper.json`, `sabor_whisper.json` — whisper (large-v3-turbo, `transcribe.py --motor whisper`,
  put reela, bez drugog slušatelja) na rasponima ±1 s osam isječaka M23.3 (`tests/fixtures/isjecci_sabor_buka/
  titl_m23_3/skup_buka.json` i `skup_tisina.json`) na istoj snimci kao paketi M23.1 / M18.2 (ParlaSpeech-HR 2.0,
  datoteka 60, 25 min, sjeme 5; s bukom auta DEMAND TCAR 10 dB i bez nje; `provjeri-zvuk`: ista vremena svih 26
  govora). ParlaSpeech-HR (classla / CLARIN.SI, https://huggingface.co/datasets/classla/ParlaSpeech-HR) je
  **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/) → ove datoteke dijele se pod istom licencom.
- `fleurs_buka10_skup.json`, `fleurs_buka10_whisper.json` — epizoda od 25 min iz FLEURS hr test (Google,
  **CC BY 4.0**, https://huggingface.co/datasets/google/fleurs; `tests/make_fleurs_razgovor.py`, sjeme 7, 142 rečenice,
  dva glasa) s bukom auta DEMAND TCAR (Thiemann, Ito, Vincent 2013; Zenodo 1227121, CC BY 4.0) na 10 dB u govornom
  pojasu; Parakeet (motor auto, put „govor u buci”) → `isjecci.py predlozi` (10 prijedloga, bez Claudea) → skup kao
  M23.3 (`slusatelj_isjecaka.py skup`); whisper na rasponima kao gore. Licenca CC BY 4.0.

Ponovno: `python tests/slusatelj_isjecaka.py mjeri SKUP WHISPER`. ODLUKE.md 2026-12-20 M24.1.
