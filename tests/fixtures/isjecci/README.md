# Isječci na pravom govoru (M12.1b)

- `paket_g1.json.gz` — paket iz loga `isjecci.yml` na PR-u #153 (run 48041528317): referenca (tekst govora po
  rečenicama, granice govora) i transkript (Parakeet kroz pravi transcribe.py) snimke od 25 cijelih govora
  zastupnika iz VoxPopuli hr (CC0, https://huggingface.co/datasets/facebook/voxpopuli), 26,4 min. Zvuk se ne sprema.
  `python tests/mjerenje_isjecaka.py uvoz tests/fixtures/isjecci/paket_g1.json.gz RAD` → `RAD/g1/`.
- `ocjene_*.json` — rad zasebnog agenta koji je dobio samo `mjerenje_isjecaka.py agent` (kopija skilla + projekt
  bez reference + ZADATAK.md: „Clips for social media" koraci 1–5): njegove `teme`, `trenuci` i isječci s
  ocjenom, razlogom, naslovom, hookom i promijenjenim granicama/izrezima (`spremi`). `opus1`, `opus2` = Claude
  Opus 5.5, `sonnet1`, `sonnet2` = Claude Sonnet 5.5 (shofe 0.99.3).

Ocjena: `python tests/mjerenje_isjecaka.py ukus RAD/g1 tests/fixtures/isjecci/ocjene_*.json`
- `ocjene_m12c_*.json` — isto za M12.1c (shofe 0.99.5: `provjeri` traži jedan krug `novi` kad je < 5 ocjena ≥ 7;
  polje `novi_pokrenut`). `m12c_opus1`, `m12c_opus2` = Opus 5.5; `m12c_sonnet1`, `m12c_sonnet2` = Sonnet 5.5 prije
  upozorenja na početak („Naime", pozdrav do zareza); `m12c_sonnet3`, `m12c_sonnet4` = Sonnet 5.5 s konačnom verzijom.
  Ocjena: `python tests/mjerenje_isjecaka.py ukus RAD/g1 tests/fixtures/isjecci/ocjene_m12c_*.json`
- `ispravci_demo_m12.json` — korak 7 (ispravak teksta) na projektu dema M12.2 (tri dijela snimke oko K4, K3, K9): zaseban Claude
  (Opus 5.5) koji je vidio samo upute koraka 7 iz SKILL.md i `transcript.txt` projekta, bez reference.
  `{id odsječka: tekst}`; koristi ga `tests/make_demo_m12.py video`.
