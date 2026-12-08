# Tekstovi za objavu na pravom govoru (M13.1)

- `kontekst_m13.json` — tri isječka dema M12 (K4, K3, K9; govori zastupnika iz VoxPopuli hr, CC0): pravi titl
  (`.srt` nakon `plan.py` + Claudeova koraka 7 + `isjecci.py render`), granice, ocjena, razlog, naslov, hook i
  zapis rendera, plus ono što bi Marko rekao uz zadatak (`marko`). Napravljeno s
  `python tests/mjerenje_objave.py projekt RAD` (zvuk je šum iste duljine — tekst ne ovisi o zvuku).
- `tekstovi_*.json` — `objava.json` zasebnog agenta koji je dobio samo `mjerenje_objave.py agent` (kopija skilla +
  projekt + ZADATAK.md „Napiši tekstove za objavu") i radio „Texts for posting" iz SKILL.md (`spremi`).
  `m13a_opus1`, `m13a_opus2` = Claude Opus 5.5, `m13a_sonnet1`, `m13a_sonnet2` = Claude Sonnet 5.5 (shofe 0.99.5).

Ocjena: `python tests/mjerenje_objave.py ocijeni tests/fixtures/objava/tekstovi_*.json`
- `tekstovi_m13b_*.json` — isto, četiri nova pisca (2 × Opus 5.5, 2 × Sonnet 5.5) s pravilima „Say only what is said" i
  „Whose words" u SKILL.md (shofe 0.99.7).
- `sudac_*.json` — zaseban Claude kao Marko (M13.1b; `mjerenje_objave.py sudac` → `spremi-suca`): vidi samo titl, Markov
  kontekst i anonimne skupove A–D; po skupu × isječku `necujeno`, `pripisano` (s dokazom iz titla) i `objavio`; `kljuc`
  i `agent` dodani pri spremanju. `sudac_m13b_*` ocjenjuju `tekstovi_m13a_*`, `sudac_m13b2_*` ocjenjuju `tekstovi_m13b_*`.

Točnost: `python tests/mjerenje_objave.py presudi tests/fixtures/objava/sudac_m13b2_*.json`
