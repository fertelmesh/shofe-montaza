# Ispravak titla (M11.1a)

- `skup_pokusaji143.json` — 5 reelova pravog govora iz `pokusaji.yml` na PR-u #143 (whisper large-v3-turbo +
  plan.py, zadane postavke): zadržani odsječci (što ide u titl), transcript.txt (što Claude vidi) i referenca.
  Govor i tekst: FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs).
  Napravljeno: `mjerenje_pokusaja.py uvoz` paketa iz loga → `plan` → `mjerenje_ispravka.py pripremi`.
- `ispravci_*.json` — Claudeov korak 7 iz SKILL.md na tim reelovima (zasebni agent koji je vidio samo
  `mjerenje_ispravka.py zadatak`, bez reference): `opus` i `opus2` = Claude Opus 5.5 (dva neovisna pokretanja),
  `sonnet` = Claude Sonnet 5.5.

Ocjena: `python tests/mjerenje_ispravka.py ocijeni tests/fixtures/ispravak/skup_pokusaji143.json
--ispravci opus=tests/fixtures/ispravak/ispravci_opus.json …`
