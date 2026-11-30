# Demo — pregled M6 (Shofe stranica)

Snimka ekrana **Shofe stranice** (`stranica.py`) kako radi na laptopu: Chromium klikće po njoj, a crveni kružić je miš. Projekti su izmišljeni (nacrtane osobe, sintetski glasovi): reel **„SF klima čišćenje"** (iz demo M5), tek pripremljeni reel **„SF klima ljeto"** i epizoda **„Sunčani4M ep12"** (iz demo M4: tri kamere i diktafon, pjesma benda, špice, poglavlja, isječci). Claudea glumi skripta: kad na stranici napišeš naredbu, napravi isto što bi Claude (`naredbe.py radim` → `uredi.py` → `render.py` → `naredbe.py gotovo`). Dugo čekanje (render) je ubrzano — tada gore desno piše **×8** / **×16**. Snimke nemaju zvuk. Pravu provjeru napravi na svojoj snimci (upute u issueu „Pregled M6").

| Datoteka | Što pokazuje |
|---|---|
| `M6_reel.mp4` | **Početna** sa svim projektima i traženjem → **projekt u tri stupca** (materijali · video s valnim oblikom i tišinama · isječci): klik na valni oblik, ⏭ sljedeća tišina → gledaš rečenicu koju ne želiš i napišeš **„makni ovu rečenicu"** (uz trenutak koji gledaš) → Claude je makne, odgovori na stranici, **v2** se sama pojavi → gumb **Brzi pregled** bez Claudea s trakom napretka i ▶ za novi video. |
| `M6_epizoda.mp4` | **Epizoda**: kamere i zvuk iz sinkronizacije, **trake ispod valnog oblika** (tko govori, kamera u programu, pjesma, poglavlja) s opisom pod mišem, **klik na kameru = ista sekunda** u originalnoj snimci i natrag → **kartice isječaka**: pusti, tekstovi za mreže + Kopiraj, odobri / odbij / vrati s napomenom → **Render odobrenih isječaka** s gumba. |
| `M6_pocetna.png` | Početna: projekti s naslovnom, hookom i koracima. |
| `M6_reel.png` | Projekt reela s naredbom koja čeka Claudea. |
| `M6_epizoda.png` | Epizoda: kamere lijevo, trake ispod valnog oblika, kartice isječaka. |
| `M6_mobitel.png` | Ista stranica na uskom ekranu (mobitel/pola ekrana). |

Ranije: [demo M5](https://github.com/fertelmesh/shofe-montaza/tree/580a7a5/demo) (efekti, stilovi titlova i montaže, stil iz uzorka), [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti: `python tests/make_demo_m6.py` (treba ffmpeg, espeak-ng, OpenCV, Pillow, Playwright s Chromiumom; ~20 min na 2 jezgre). Ranije: `python tests/make_demo_m5.py`, `make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
