# Demo — pregled M21 (titl iz auta)

M21 je radio na **titlu iz auta** — riječima koje buka motora pojede, bez tebe: **Shofe sad čisti buku auta prije
nego što sluša** (model DPDFNet2, lokalno, Apache-2.0; prepoznaje se pola očišćenog i pola izvornog zvuka — sam
očišćen zvuk prepoznavanju šteti), i to za whisper i za Parakeet. Na 5 reelova pravog hrvatskog govora s bukom auta
10 dB: pogrešnih riječi u minuti **prije Claudea 33,9 → 27,1**, **nakon Claudeova ispravka (korak 7) 9,5 → 6,5**
(prosjek zasebnih Claudea; bez razlika u zapisu 6,7 → 3,7, u tišini ~1,9). **Treći slušatelj** (NVIDIA Canary, 1,4 GB)
izmjeren je do kraja: s njegovim oznakama Claude 6,5 → 5,8 — premalo, ne ide u montažu (ne treba ga skidati).
**Ponovljeni pokušaji u buci 48 → 50 od 50** (whisperova petlja „Hvala i Hvala i …” i srednji pokušaj kraći od
prvog). Duga epizoda iz auta (60 min, Parakeet): krivih riječi 19,8 → 18,4 %, karta 16–18 min. Cijena: reel iz
auta ~25 s dulje. Cilj „najviše 2 riječi na reelu” u buci auta još nije dosegnut.

Demo pokazuje dvije stvari na **reelu 1 u buci auta** (isti zvuk kao u demu M20): **što Shofe sluša** — ista
rečenica dvaput, kako zvuči u autu i kako je Shofe sada sluša (glasnoća izjednačena; zvuk videa ostaje izvorni), uz
ono što je motor zapisao prije M21 („fotografiju, montažu, organik glazbu, … obrazu zoka, vikseljne zvuka”) i sada
(„kostimografiju, montažu, originalnu glazbu, produkciju, obradu zvuka, miksanje zvuka …”) — i **isti isječak dvaput**
(16–86 s izvorne snimke, četiri misli s lažnim početcima): Shofe + Claude prije M21 (0.99.61, ispravak titla iz
M20.3c) i sada (M21: riječi iz 0.99.63, ispravak iz M21.1b4; za ovaj reel 0.99.70 isto). Boje riječi: bijela = kao
izgovoreno, crvena = drukčije od izgovorenog. Na isječku: **prije 5 krivih riječi u titlu, sada 1** (Opus 1; od
četiri zasebna Claudea tri ostave 1, jedan 4). Na cijelom reelu 1: 26 → 17.

| Datoteka | Što pokazuje |
|---|---|
| `M21_auto.mp4` | uvod · što Shofe sluša (i što je motor zapisao) · slušaj: u autu / što Shofe sluša · titl iz auta nakon Claudea · pokušaji i duga epizoda · PRIJE M21 (isječak reela) · SADA (isti isječak) · što probati. |
| `M21_auto.png` | Kadar „prije” i „sada” na istoj rečenici („… miksanje zvuka i najbolju obradu.” / „… najbolji originalni scenarij.”). |

Što nam treba od tebe (issue „Pregled M21”): **reel snimljen u autu s upaljenim motorom** — koliko riječi titla
moraš ispraviti nakon koraka 7 i koje (imena, brojevi, obične riječi); traje li reel iz auta osjetno dulje. Ako ti je
titl iz auta gori nego prije: `SHOFE_CISCENJE_MODEL=spektar` vraća staro čišćenje — javi.

**Licenca zvuka:** govor u `M21_auto.mp4` (i `tests/fixtures/demo_m21/`) je iz **FLEURS** (Google, hr_hr test,
https://huggingface.co/datasets/google/fleurs), **CC BY 4.0**, složen u reel s ponovljenim pokušajima
(`make_pokusaji.py`, sjeme 11) s dodanom bukom auta iz **DEMAND** (TCAR; Thiemann, Ito, Vincent 2013,
https://zenodo.org/records/1227121), **CC BY 4.0** — izrezano, pomiješano, očišćeno (DPDFNet2) i montirano, s titlom i
trakama; nije dio Shofea. Video je pod istom licencom.

Ranije: [demo M20](https://github.com/fertelmesh/shofe-montaza/tree/92ce0f3/demo) (epizoda iz auta od početka do kraja — brzina karte 60 min u buci, ponovljeni pokušaji u buci, titl iz auta nakon Claudea; isti reel prije i sada; pitanja u issueu #270 i dalje vrijede; `make_demo_m20.py`), [demo M19](https://github.com/fertelmesh/shofe-montaza/tree/4dd011a/demo) (govornik i tekst u buci auta, titl po govorniku s pravim prepoznavanjem — isti razgovor prije i sada; pitanja u issueu #253 i dalje vrijede; `make_demo_m19.py`), [demo M18](https://github.com/fertelmesh/shofe-montaza/tree/8bae525/demo) (brzina do prvog prijedloga, isječci na spontanom govoru, titl po govorniku na pravom razgovoru — isti isječak triput; pitanja u issueu #230 i dalje vrijede; `make_demo_m18.py`), [demo M17](https://github.com/fertelmesh/shofe-montaza/tree/d571bc6/demo) (poluglasovi i titl na pravom spontanom govoru iz Sabora — „eee” 6 / 6 → 0 / 6, titl nakon Claudea s drugim slušateljem; pitanja u issueu #212 i dalje vrijede; `make_demo_m17.py`), [demo M16](https://github.com/fertelmesh/shofe-montaza/tree/ef4f487/demo) (naredbe tvojim riječima s pravim Claudeom, 556 / 564; smijeh iza poante; pitanja u issueu #188 i dalje vrijede; `make_demo_m16.py`), [demo M15](https://github.com/fertelmesh/shofe-montaza/tree/a55d55e/demo) (uvoz s mobitela i kamera — 14 formata, HDR, spoj klipova; pitanje u issueu #173 i dalje vrijedi; `make_demo_m15.py`), [demo M14](https://github.com/fertelmesh/shofe-montaza/tree/4b241c8/demo) (podcast iz tri kamere u autu — sinkro, kamera prati govornika, poglavlja; sat razgovora na pravom govoru 25 / 25 oznaka; pitanja u issueu #166 i dalje vrijede; `make_demo_m14.py`), [demo M13](https://github.com/fertelmesh/shofe-montaza/tree/acd9648/demo) (tekstovi za objavu na pravom govoru — pitanja u issueu #162 i dalje vrijede; `make_demo_m13.py`), [demo M12 / M11](https://github.com/fertelmesh/shofe-montaza/tree/4c891e9/demo) (isječci i titl na pravom govoru — pitanja u issueu #157 i dalje vrijede), [demo M10](https://github.com/fertelmesh/shofe-montaza/tree/c0af020/demo) (ponovljeni početci i naredbe po sadržaju na pravom govoru), [demo M6](https://github.com/fertelmesh/shofe-montaza/tree/f8a759e/demo) (Shofe stranica), [demo M5](https://github.com/fertelmesh/shofe-montaza/tree/580a7a5/demo) (efekti, stilovi titlova i montaže, stil iz uzorka), [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti (lokalno, bez Claudea; treba ffmpeg i Playwright s Chromiumom): `python tests/make_demo_m21.py` (bez interneta i modela, ~1 min; zvuk isječka i zvuk koji Shofe sluša su u `tests/fixtures/demo_m21/`, izvađeni iz CI-ja — `demo_m21.yml` i `make_demo_m21.py uvoz`; riječi, odsječci i Claudeovi ispravci su u `tests/fixtures/ispravak_buka/m20_3c/` i `m21_1b3/`). Ranije: `make_demo_m20.py`, `make_demo_m19.py`, `make_demo_m18.py`, `make_demo_m17.py`, `make_demo_m16.py` (model smijeha ~100 MB), `make_demo_m15.py`, `make_demo_m14.py` (~40 min), `make_demo_m13.py`, `make_demo_m12.py`, `make_demo_m10.py`, `make_demo_m6.py`, `make_demo_m5.py`, `make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
