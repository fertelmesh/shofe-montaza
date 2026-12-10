# Naredbe po sadržaju Markovim riječima (M16.1a)

- `paket_pokusaji170.json.gz` — transkripti 5 reelova pravog govora iz `pokusaji.yml` na PR-u #170 (run 48384577297,
  whisper large-v3-turbo; FLEURS hr_hr test, Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs),
  ispis `mjerenje_pokusaja.py izvoz`. `mjerenje_naredbi.py` ga uveze i pokrene pravi plan.py.
- `naredbe_marko.json` — 35 naredbi kako bi ih Marko rekao (tema, parafraza bez riječi iz snimke, dvije susjedne
  misli, „zadrži samo …", po mjestu u videu, dvije odvojene misli) za reel_reel1–4; `misli` = cilj iz reference.
  n13 je dvosmislena (vidi polje `dvosmisleno`).
- `agent_m16a_*.json.gz` — edit.json svake od 35 mapa nakon zasebnog agenta (vidio samo kopiju skilla 0.99.14,
  projekte i ZADATAK.md, bez reference): `opus1`, `opus2` = Claude Opus 5.5, `sonnet1`, `sonnet2` = Claude Sonnet 5.5.
- `agent_m16b_*.json.gz` — isto sa skillom 0.99.15 (riječ na rubu reza + podtočka u „Commands by content" o
  prerano završenoj rečenici i krivo čutoj ključnoj riječi): `opus3`, `opus4`, `sonnet3`, `sonnet4`.

Priprema i ocjena:

    python tests/mjerenje_naredbi.py agent tests/fixtures/naredbe/paket_pokusaji170.json.gz tests/fixtures/naredbe/naredbe_marko.json MAPA --rad KLJUC
    (zasebni Claude: „radi samo u MAPA, pročitaj ZADATAK.md i napravi što piše")
    python tests/mjerenje_naredbi.py spremi MAPA --izlaz agent_X.json.gz
    python tests/mjerenje_naredbi.py ocijeni tests/fixtures/naredbe/paket_pokusaji170.json.gz tests/fixtures/naredbe/naredbe_marko.json o3=tests/fixtures/naredbe/agent_m16b_opus3.json.gz …
