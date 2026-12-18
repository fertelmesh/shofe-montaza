# Pravi whisper u buci auta na 0.99.70 (M21.4b → polazište M22)

`pokusaji.yml` run 50357932608 (`main`, 0.99.70, ulazi `buka` 10, `slusatelj` 1; Linux runner): isti 5 reelova
FLEURS hr (CC BY 4.0; sjeme 11, `isto` sjeme 29) u tišini (`paket_tisina.json.gz` = PAKET) i s bukom auta DEMAND TCAR
10 dB u govornom pojasu (`paket_buka.json.gz` = PAKET BUKA), whisper turbo + Parakeet fp32 kao drugi slušatelj, na
putu „govor u buci” DPDFNet2 + 50 % izvornog. Samo riječi i reference uzimanja — bez zvuka.

Iz loga runa: pokušaji buka **49 / 50** (isto_reel1 misao 8), tišina 50 / 50, krivo 0; titl prije Claudea buka
26,0 / min (M21.1b3 27,1), tišina 16,6; naredbe 32 / 33.

Whisperove izmišljotine („Hvala što pratite”) u buci: 3 nađene na isto_reel1 — dvije izbačene, iako je ispod njih
bio pravi ponovni početak („Dorači srednjeg reći”, „Satu tijetu” = „Udarači srednjeg reda Sachin Tendulkar”), pa
plan.py nije vidio ponavljanje; treća zadržana (ispod je „i Rahul Dravid”). Na reel_reel2 „izmanjuju što pratite
kanal.” — bez „Hvala” je popis `transcribe.IZMISLJOTINE` ne prepozna. Parakeet na oba mjesta čuje pravi tekst.

    python tests/mjerenje_pokusaja.py uvoz tests/fixtures/pokusaji_buka/m21_4b/paket_buka.json.gz rad_buka
    python tests/mjerenje_pokusaja.py plan rad_buka/*
