# Duge stanke bez govora u buci auta na 0.99.73 (M22.3a)

`pokusaji.yml` run 50442142213 (grana M22.3a, proizvod 0.99.73; ulazi `buka` 10, `slusatelj` 1, `duge_stanke` 0.4;
Linux, AMD EPYC 9V74, 4 jezgre): isti 5 reelova FLEURS hr (CC BY 4.0; sjeme 11, `isto` sjeme 29) kao dosad, ali
prije ~40 % misli stanka od 3–15 s (ukupno 19 stanki, 151 s). U tišini je stanka tišina, u buci samo buka auta
DEMAND TCAR (SNR 10 dB mjeren na govoru). Whisper turbo + Parakeet fp32 kao drugi slušatelj. Samo riječi i
reference uzimanja (`duge_stanke`: s, e, misao) — bez zvuka.

| datoteka | ulaz |
|---|---|
| `paket_tisina.json.gz` | tišina |
| `paket_buka10.json.gz` | DEMAND TCAR 10 dB |

    python tests/mjerenje_pokusaja.py uvoz tests/fixtures/pokusaji_buka/m22_3a/paket_buka10.json.gz rad
    python tests/mjerenje_pokusaja.py plan rad/*
    python tests/mjerenje_pokusaja.py tablica rad/*      # tablica „Duge stanke bez govora (M22.3a)”
