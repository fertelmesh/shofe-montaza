# Titl iz auta nakon Claudea s 0.99.63 (M21.1b4)

- `paket_buka.json.gz` — PAKET BUKA iz loga runa 50074174734 (`pokusaji.yml`, PR #275, 0.99.63: na putu „govor u buci”
  DPDFNet2 + 50 % izvornog zvuka za oba motora; ulazi `buka` 10, `slusatelj` 1): isti 5 reelova FLEURS hr (CC BY 4.0)
  s bukom auta DEMAND TCAR 10 dB u govornom pojasu, whisper turbo + Parakeet fp32 kao drugi slušatelj. Bez zvuka.
- `skup_buka.json` — `mjerenje_pokusaja.py uvoz` → `plan` (plan.py 0.99.63; pokušaji 50 / 50) →
  `mjerenje_ispravka.py pripremi`.
- `ispravci_buka_opus{1,2}.json` — dva nova zasebna Opus agenta (korak 7 iz SKILL.md doslovno,
  `mjerenje_ispravka.py zadatak`, bez reference). Tišina se nije ponavljala (put u tišini isti od M20.3c).

Prije Claudea 273 pogrešne riječi (27,1 / min; M20.3c 341 = 33,9 / min). Nakon Claudea **79 / 63 (7,9 / 6,3 / min;
jednakovrijedno 4,9 / 3,5)**, M20.3c 95 / 97 (9,4 / 9,6; jednakovrijedno 6,6 / 6,8).

    python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak_buka/m21_1b3/skup_buka.json \
        --ispravci opus1=tests/fixtures/ispravak_buka/m21_1b3/ispravci_buka_opus1.json --razredi
