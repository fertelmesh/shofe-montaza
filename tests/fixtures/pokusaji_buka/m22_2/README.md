# Nestalnost whispera u buci auta na 0.99.71 (M22.2a)

`pokusaji.yml` na grani M22.2 (0.99.71, ulazi `buka`, `slusatelj` 1; Linux runneri), isti 5 reelova FLEURS hr
(CC BY 4.0; sjeme 11, `isto` sjeme 29), whisper turbo + Parakeet fp32 kao drugi slušatelj. Paket od M22.2 nosi
procesor runnera (`stroj`) i zapise drugog slušatelja (`drugi_izmisljotine`, `drugi_petlje`). Samo riječi i
reference uzimanja — bez zvuka.

| datoteka | run | procesor | ulaz |
|---|---|---|---|
| `paket_buka10_epyc.json.gz` | 50416259469 (whisper isti i u 50416268399) | AMD EPYC 9V74, 4 jezgre | DEMAND TCAR 10 dB |
| `paket_tisina_epyc.json.gz` | 50416259469 (isti i u 50416268399) | AMD EPYC 9V74, 4 jezgre | tišina |
| `paket_buka5_epyc.json.gz` | 50416286228 | AMD EPYC 9V74, 4 jezgre | DEMAND TCAR 5 dB |

    python tests/mjerenje_nestalnosti.py tablica b10=tests/fixtures/pokusaji_buka/m22_2/paket_buka10_epyc.json.gz \
        b5=tests/fixtures/pokusaji_buka/m22_2/paket_buka5_epyc.json.gz --rad rad
