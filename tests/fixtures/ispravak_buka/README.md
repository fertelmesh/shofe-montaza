# Titl iz auta nakon Claudeova ispravka (M20.2)

- `skup_tisina.json`, `skup_buka.json` — isti 5 reelova pravog govora (4 reela s pokušajima, sjeme 11, + 1 „isto
  čitanje”, sjeme 29) iz `pokusaji.yml` ručno s ulazima `buka` = 10 i `slusatelj` = 1 (run 49700150424, proizvod
  0.99.56, whisper large-v3-turbo + drugi slušatelj Parakeet fp32 + plan.py, zadane postavke): u tišini i s bukom
  auta DEMAND TCAR na 10 dB u govornom pojasu (`make_buka_auta.py napravi`), na istom stroju. Zadržani odsječci
  (što ide u titl), transcript.txt s oznakama `[Parakeet: …]` (što Claude vidi) i referenca.
  Napravljeno: paketi PAKET / PAKET BUKA iz loga → `mjerenje_pokusaja.py uvoz` → `plan` → `mjerenje_ispravka.py pripremi`.
- Govor i tekst: FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs); buka u
  zvuku (nije u repozitoriju): DEMAND TCAR (CC BY 4.0, https://zenodo.org/records/1227121).

Prije Claudea (M20.2a): tišina 167 pogrešnih riječi (13 %, 16,6 / min), buka 10 dB 361 (29 %, 35,9 / min).
Ocjena: `python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak_buka/skup_buka.json --ispravci …`

M20.2b: `ispravci_tisina_opus1/2.json`, `ispravci_buka_opus1/2.json` — ispravci četiri zasebna Opus agenta (korak 7 iz
SKILL.md doslovno, `mjerenje_ispravka.py zadatak`, bez reference; svaki agent vidi samo svoj skup). Nakon Claudea:
tišina 44 / 45, buka 116 / 121 pogrešnih riječi. Razredi:
`python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak_buka/skup_buka.json --ispravci opus1=tests/fixtures/ispravak_buka/ispravci_buka_opus1.json --razredi`
