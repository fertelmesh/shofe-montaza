# Titl iz auta nakon Claudea poslije M20.3 (M20.3c)

- `skup_tisina.json`, `skup_buka.json` — isti 5 reelova FLEURS hr (CC BY 4.0) kao M20.2b, ali iz paketa runa
  49920462302 (`../../pokusaji_buka/`, whisper turbo + Parakeet fp32 s riječima u stankama whispera, 0.99.60) i
  složeni s plan.py 0.99.61 (pokušaji po slovima): `mjerenje_pokusaja.py uvoz` → `plan` → `mjerenje_ispravka.py pripremi`.
- `ispravci_{tisina,buka}_opus{1,2}.json` — četiri nova zasebna Opus agenta (korak 7 iz SKILL.md doslovno,
  `mjerenje_ispravka.py zadatak`, bez reference; svaki vidi samo svoj skup).

Prije Claudea: tišina 163, buka 341 pogrešnih riječi. Nakon Claudea: tišina 45 / 44, buka 95 / 97
(M20.2b: 116 / 121); ponovljeni pokušaj u titlu 30 → 5 riječi.

    python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak_buka/m20_3c/skup_buka.json \
        --ispravci opus1=tests/fixtures/ispravak_buka/m20_3c/ispravci_buka_opus1.json --razredi
