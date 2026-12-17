# Paketi ponovljenih pokušaja u tišini i u buci auta (M20.3b)

`pokusaji.yml` run 49920462302 (grana M20.3a, 0.99.60, ulazi `buka` 10, `slusatelj` 1): isti 5 reelova FLEURS hr
(CC BY 4.0; sjeme 11, `isto` sjeme 29) u tišini (`paket_tisina.json.gz` = PAKET) i s bukom auta DEMAND TCAR 10 dB
u govornom pojasu (`paket_buka.json.gz` = PAKET BUKA), whisper turbo + Parakeet fp32 kao drugi slušatelj.
Samo riječi whispera (`[w, s, e, p, izvor?]`), reference uzimanja i riječi drugog slušatelja — bez zvuka.

    python tests/mjerenje_pokusaja.py uvoz tests/fixtures/pokusaji_buka/paket_buka.json.gz rad_buka
    python tests/mjerenje_pokusaja.py plan rad_buka/*
