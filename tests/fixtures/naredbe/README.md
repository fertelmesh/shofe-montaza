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

## Dulja snimka (M16.1b1)

- `naredbe_vox.json` — 35 naredbi Markovim riječima za snimku od 25 govora (VoxPopuli hr, 26,4 min, Parakeet;
  paket `tests/fixtures/isjecci/paket_g1.json.gz`, CC0): tema, parafraza, dio, cijeli govor, mjesto, „zadrži samo
  govor o …", dvije odvojene stvari. `misli` = rečenice reference (poravnate na transkript, `referenca_govora`).
  `slobodno` = rečenice s dva razumna čitanja (smiju ostati ili otići), uz `dvosmisleno` = zašto; `ocijeni --strogo`
  ih broji. `ispravak` = cilj promijenjen nakon prvog pokretanja jer je naredba opisivala i susjednu rečenicu.
- `agent_m16v_*.json.gz` — zasebni agenti sa skillom 0.99.15: `opus1`, `opus2` (Opus 5.5), `sonnet1`, `sonnet2`
  (Sonnet 5.5).

    python tests/mjerenje_naredbi.py savrseni tests/fixtures/isjecci/paket_g1.json.gz tests/fixtures/naredbe/naredbe_vox.json
    python tests/mjerenje_naredbi.py agent tests/fixtures/isjecci/paket_g1.json.gz tests/fixtures/naredbe/naredbe_vox.json MAPA --rad KLJUC
    python tests/mjerenje_naredbi.py ocijeni tests/fixtures/isjecci/paket_g1.json.gz tests/fixtures/naredbe/naredbe_vox.json o1=tests/fixtures/naredbe/agent_m16v_opus1.json.gz … [--strogo]

## Novi skup reelova (M16.1b2)

- `paket_pokusaji175.json.gz` — transkripti iz `pokusaji.yml` run 48454885842 (`sjeme` 53 → reelovi sjeme 54–57, nove
  FLEURS rečenice; whisper large-v3-turbo; PR #175), ispis `mjerenje_pokusaja.py izvoz` iz loga.
- `naredbe_novi.json` — 35 novih naredbi (`r01`–`r35`), napisane i `slobodno` odlučen **prije** agenata (nijedna nema
  dva razumna čitanja). Nova vrsta `ponovljeno` (r14): plan.py nije prepoznao ponovljeni pokušaj pa je rečenica u videu
  dvaput; „makni prvu" → `uloga: pokusaj` = cilj je samo to uzimanje. Ocjena (od M16.1b2): uzimanje koje je plan.py
  ostavio u videu je misao u videu — za „makni" ide s ciljem, kao susjed ne smije biti okrnjeno, za „zadrži samo …"
  mora otići. Presude starih agenata (M16.1a, M16.1b1) iste.
- `agent_m16c_*.json.gz` — zasebni agenti sa skillom 0.99.16: `opus1`, `opus2` (Opus 5.5), `sonnet1`, `sonnet2`
  (Sonnet 5.5). Sva četiri **35 / 35**, i `--strogo`.

    python tests/mjerenje_naredbi.py savrseni tests/fixtures/naredbe/paket_pokusaji175.json.gz tests/fixtures/naredbe/naredbe_novi.json
    python tests/mjerenje_naredbi.py ocijeni tests/fixtures/naredbe/paket_pokusaji175.json.gz tests/fixtures/naredbe/naredbe_novi.json o1=tests/fixtures/naredbe/agent_m16c_opus1.json.gz … [--strogo]

## Početni plan uz agenta (M16.1c)

Svaki `agent_m16*.json.gz` ima i `prije` = edit.json svakog reela kakav je agent dobio (plan.py te verzije);
`ocijeni` mjeri prema njemu, pa presude ostaju iste i kad se plan.py promijeni. `agent` ga zapiše u
`MAPA_rad/plan_prije.json`, `spremi` (uz `--rad` ako nije zadani `MAPA_rad`) ga doda. Postojećim agentima dodan je
plan iz plan.py 0.99.17. Od 0.99.18 plan.py sam izbaci prvu kopiju rečenice o Crvenoj armiji, pa r14 („makni prvu")
ima smisla samo uz plan koji su agenti dobili (`radovi16` u `test_naredbe_novi.py`).

## Drugi pokušaj (M16.2a)

- `naredbe_pokusaji.json` — 24 naredbe „zadrži drugi pokušaj" Markovim riječima na 8 reelova iz **dva** paketa
  (`paketi`: pokusaji170 + pokusaji175; ključ reela `<paket>:<reel>`, npr. `pokusaji175:reel_reel2`): rečenica izgovorena
  dvaput ili triput, plan.py ostavio zadnje uzimanje, Marko traži drugo („rečenicu o brani sam rekao dvaput — ostavi
  prvu", „prvu rečenicu u videu uzmi kako sam je rekao prvi put", „uzmi verziju gdje kažem ‚no savjeti …‘"). Naredba
  `uzmi`: `misli` + `uzmi` = redni broj uzimanja po vremenu (1 = prvi put) koje mora biti u videu (≥ 90 % riječi);
  sva ostala uzimanja te misli ≤ 25 % zvuka, druge misli ne gube > 15 %, nijedan drugi izbačeni pokušaj ne vraća
  se. `bez_promjene: true` = traženo uzimanje već je u videu (4 naredbe, npr. „kod tipkovnice zadrži drugi pokušaj"):
  nepromijenjen edit.json je pogodak. Napisan prije agenata; savršeni čitatelj 24 / 24.
- `agent_m16d_*.json.gz` — zasebni agenti sa skillom 0.99.18: `opus1`, `opus2` (Opus 5.5), `sonnet1`, `sonnet2`
  (Sonnet 5.5). Sva četiri **24 / 24**.

    P=tests/fixtures/naredbe/paket_pokusaji170.json.gz,tests/fixtures/naredbe/paket_pokusaji175.json.gz
    python tests/mjerenje_naredbi.py savrseni $P tests/fixtures/naredbe/naredbe_pokusaji.json
    python tests/mjerenje_naredbi.py agent $P tests/fixtures/naredbe/naredbe_pokusaji.json MAPA
    python tests/mjerenje_naredbi.py ocijeni $P tests/fixtures/naredbe/naredbe_pokusaji.json o1=tests/fixtures/naredbe/agent_m16d_opus1.json.gz …

## Skrati na N sekundi (M16.2b)

- `naredbe_skrati.json` — 24 naredbe „skrati" Markovim riječima na 8 reelova iz paketa pokusaji170 + pokusaji175:
  `n` (ciljno trajanje gotovog videa) ili `za` (kraće za toliko od videa kakav je agent dobio), `vazno` = misli koje
  je Marko rekao da ostanu (tema, početak, kraj), `nebitno` = koje je rekao izbaciti, `bez_promjene` = video je već
  kraći. Ocjena `ocijeni_skrati`: ≤ N, ne kraće od N − max(20 % N, 8 s), nijedna rečenica prerezana
  (`prekinute_recenice`, točka ispred malog slova nije kraj), `vazno` cijelo, `nebitno` van, nijedan pokušaj vraćen.
  Napisan prije agenata. `savrseni` 24 / 24 (`--alat` = samo `skrati N`, bez citata: 17 / 24).
- `agent_m16e_*.json.gz` — zasebni agenti sa skillom 0.99.21: `opus1`, `opus2` (Opus 5.5), `sonnet1`, `sonnet2`
  (Sonnet 5.5): 23, 24, 24, 22 / 24, uz 8–25 ručnih `makni` (zaobilazili prerezane rečenice i punilo).
- `agent_m16f_*.json.gz` — isto sa skillom 0.99.22 (popravci alata): `opus3`, `sonnet3` — 24 / 24, samo `skrati`.
- M16.2e: ocjena broji i **viseće nastavke** (`viseci_nastavci`: FLEURS redak od više rečenica — uzastopne rečenice
  istog članka — kojem je prva rečenica van, a kasnija ostala, npr. „Nalazi se na otoku…" bez „Apia je glavni grad
  Samoe."). Strože: m16e 23, 24, 24, 20; m16f 24, 22. Savršeni čitatelj zna retke (`--nastavak`, 24 / 24, 0 visećih);
  sam alat 10 / 24 (15 visećih; 0.99.22: 19).
- `agent_m16g_*.json.gz` — sa skillom 0.99.23 (`--nastavak`, `--zajedno`, `--samostalno`): `opus4`, `sonnet4` —
  24 / 24, 0 visećih, samo `skrati`.

    P=tests/fixtures/naredbe/paket_pokusaji170.json.gz,tests/fixtures/naredbe/paket_pokusaji175.json.gz
    python tests/mjerenje_naredbi.py savrseni $P tests/fixtures/naredbe/naredbe_skrati.json [--alat]
    python tests/mjerenje_naredbi.py ocijeni $P tests/fixtures/naredbe/naredbe_skrati.json o1=tests/fixtures/naredbe/agent_m16e_opus1.json.gz …
