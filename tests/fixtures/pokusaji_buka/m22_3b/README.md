# Glazba s radija i motor u leru u dugim stankama, 0.99.73 (M22.3b)

`pokusaji.yml` dva runa istodobno (grana M22.3b, proizvod 0.99.73; ulazi `buka` 10, `slusatelj` 1, `duge_stanke` 0.4;
Linux, **Intel Xeon Platinum 8573C**, 4 jezgre — prvi put Intel): isti 5 reelova FLEURS hr (CC BY 4.0; sjeme 11,
`isto` sjeme 29) i iste 19 dugih stanki (151 s) kao M22.3a. U buci su u stankama uz buku auta DEMAND TCAR (10 dB)
još i sintetska pjesma s radija (`make_buka_auta.glazba_radio`: bubanj, bas, akordi, pjevač sa samoglasnicima;
svaka stanka druga pjesma) i / ili motor u leru (`motor_u_leru`, 26–32 Hz + harmonici, u govornom pojasu 10 dB
ispod govora). Tišina = isti reelovi bez buke (stanke tihe). Whisper turbo + Parakeet fp32. Samo riječi i reference.

| datoteka | run | u stankama |
|---|---|---|
| `paket_glazba_buka10.json.gz` | 50453474701 | glazba −3 dB prema govoru (`u_stankama` = glazba) |
| `paket_glazba_tisina.json.gz` | 50453474701 | tišina |
| `paket_oboje0_buka10.json.gz` | 50453476530 | glazba 0 dB + motor u leru (`u_stankama` = oboje:0) |
| `paket_oboje0_tisina.json.gz` | 50453476530 | tišina |

    python tests/mjerenje_pokusaja.py uvoz tests/fixtures/pokusaji_buka/m22_3b/paket_glazba_buka10.json.gz rad
    python tests/mjerenje_pokusaja.py plan rad/*
    python tests/mjerenje_pokusaja.py tablica rad/*      # „Duge stanke bez govora (M22.3a) — u stankama još: glazba”

`uvoz` paket prije 0.99.74 obradi kao proizvod (`rupe_kao_proizvod`: uvjet sigurnosti riječi drugog slušatelja).
