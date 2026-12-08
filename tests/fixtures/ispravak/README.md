# Ispravak titla (M11.1a)

- `skup_pokusaji143.json` — 5 reelova pravog govora iz `pokusaji.yml` na PR-u #143 (whisper large-v3-turbo +
  plan.py, zadane postavke): zadržani odsječci (što ide u titl), transcript.txt (što Claude vidi) i referenca.
  Govor i tekst: FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs).
  Napravljeno: `mjerenje_pokusaja.py uvoz` paketa iz loga → `plan` → `mjerenje_ispravka.py pripremi`.
  M11.1d: dodana polja `recenice` (referenca po rečenicama) i `druga_citanja` (whisper na pokušajima koje je pročitao
  drugi čitač iste rečenice) — iz istog paketa #143 (`mjerenje_pokusaja.py uvoz` → `mjerenje_ispravka.py pripremi`),
  ostala polja nepromijenjena (spremljeni ispravci vrijede).
  M11.1g: dodano polje `sva_citanja` — whisper (transcribe.py, whisper turbo kao reel) na SVIM FLEURS čitanjima
  svake zadržane rečenice (138 čitanja 62 rečenice, svako zasebno, „u krug"), `glavna` = snimka koja je u titlu;
  iz `citaci.yml` na PR-u #150 (`mjerenje_citaca.py slozi` → `prepisi` → `razvrstaj` → `dopuni`), ostala polja
  nepromijenjena.
- `ispravci_*.json` — Claudeov korak 7 iz SKILL.md na tim reelovima (zasebni agent koji je vidio samo
  `mjerenje_ispravka.py zadatak`, bez reference): `opus` i `opus2` = Claude Opus 5.5 (dva neovisna pokretanja),
  `sonnet` = Claude Sonnet 5.5.
- `ispravci_m11b_*.json` — isto, s izričitijim korakom 7 iz M11.1b (redak „Fix misheard words" s podtočkama, verzija
  0.97.0): `m11b_opus`, `m11b_opus2` = Opus 5.5, `m11b_sonnet`, `m11b_sonnet2` = Sonnet 5.5 (po dva neovisna pokretanja).
- `ispravci_m11h_*.json` — isto, s podtočkom „Spelling" (pravopis po zvuku) i stranim imenima koja model prepozna iz
  rečenice (M11.1h, verzija 0.99.2): `m11h_opus`, `m11h_opus2` = Opus 5.5, `m11h_sonnet`, `m11h_sonnet2` = Sonnet 5.5.

Ocjena: `python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak/skup_pokusaji143.json
--ispravci opus=tests/fixtures/ispravak/ispravci_opus.json …`
- `drugo_m11i_*.json` — DRUGO čitanje (M11.1i, verzija 0.99.3): zasebni agent dobio je samo `mjerenje_ispravka.py drugo`
  (korak 7 s podtočkom „Read it again as the viewer will" + gotove rečenice titla nakon prvog prolaza
  `ispravci_m11h_<isti naziv>.json`, kako ih ispiše `titlovi.py --recenice`), bez transcript.txt i bez reference.
  Sadrži samo odsječke koje je drugo čitanje promijenilo; ocjena zajedno s prvim prolazom:
  `--ispravci o1=ispravci_m11h_opus.json+drugo_m11i_opus.json`.
