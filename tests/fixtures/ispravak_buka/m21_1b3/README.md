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

## M21.2c2a — oznaka `[Canary: …]` u koraku 7

- `skup_buka_canary.json` — isti skup, redci zadržanih odsječaka u transcript.txt dobiju `[Canary: „whisper” → „Canary”]`
  (`tests/canary_oznake.py oznake`, tekst izdanja `canary-int8pc-v2` po komadu iz
  `../../treci_auto/m21_2c2a/canary_v2_mijes_buka.json`, run 50312870486). 159 oznaka (15,8 / min).
- `ispravci_buka_canary_opus{1..4}.json` — četiri nova zasebna Opus agenta, korak 7 doslovno + odlomak o oznaci
  (`canary_oznake.py zadatak`), bez reference.
- `ispravci_buka_opus{3,4}.json` — dva nova Opus agenta BEZ oznake (isti zadatak kao M21.1b4), za 4 + 4 usporedbu.

Nakon Claudea (pogrešnih riječi u minuti): bez oznake 7,9 / 6,3 / 5,6 / 6,4 (prosjek 6,5; jednakovrijedno 3,7),
s oznakom 5,7 / 6,1 / 5,3 / 6,1 (**prosjek 5,8**; jednakovrijedno 3,3) → −0,75 / min (−0,4 jednakovrijedno), prag
M21.2 je −1 / min. Pokvareno 3 / 2 odsječka.

    python tests/canary_oznake.py korisnost tests/fixtures/ispravak_buka/m21_1b3/skup_buka_canary.json
    python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak_buka/m21_1b3/skup_buka_canary.json \
        --ispravci c1=tests/fixtures/ispravak_buka/m21_1b3/ispravci_buka_canary_opus1.json --razredi
