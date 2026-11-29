# Demo — pregled M5 (efekti i grafika)

Sve je napravljeno iz dva izmišljena reela (nacrtane osobe kojima se usta miču po glasu, sintetski glasovi — nisu tvoje snimke):
**„SF klima: čišćenje klime"** (Marko u sobi s klimom na zidu, 8 rečenica) i **tuđi reel „Tri greške kod kave"** koji ti se, recimo, sviđa (neon titlovi, energična montaža, filmska boja). Prijedloge efekata pregledao je Claude kao što bi na tvom laptopu (ime u oznaci, „I gotovo" umjesto drugog trzaja); sve ostalo je Shofe. Pravu kvalitetu provjeri na svojoj snimci (upute u issueu „Pregled M5").

| Datoteka | Što pokazuje |
|---|---|
| `M5_efekti.mp4` | **Reel s efektima po tekstu**: zamrzni s oznakom „Marko, SF klima" na predstavljanju, trzaj na „deset minuta", stari film na „Nekad…", pad na „I gotovo", **tekst ZAPRATI iza osobe** — svaki sa svojim zvukom. Zatim **galerija efekata**: isti komad u svakom efektu (zumovi, zamrzni, film/retro, zvuk, 11 prijelaza na rezovima, 10 HTML predložaka, tekst iza osobe, nova pozadina, klon); gore piše broj i ime. |
| `M5_stilovi.mp4` | Isti komad u **12 stilova titlova** (titlovi zaobilaze lice), pa dulji komad u **7 stilova montaže** (što radi „kamera": zum na naglašenoj riječi, polagani zum, dvije kamere, energija…). |
| `M5_uzorak.mp4` | **Stil iz uzorka**: tuđi reel → što je Shofe izmjerio → tvoj reel u tom stilu → oba jedan do drugoga. |
| `M5_galerija.png` | Po jedna sličica svakog efekta iz galerije (broj, ime, vrijeme). |
| `M5_usporedba.png` | Usporedba uzorka i tvog videa: sličice s istih mjesta, crta zumova i rezova, tablica ritma, zumova, boje i titlova (zeleno isto, žuto blizu, crveno razlika) sa savjetima. |

Ranije: [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti: `python tests/make_demo_m5.py` (treba ffmpeg, espeak-ng, OpenCV, Pillow, Playwright s Chromiumom, HyperFrames i model osobe; ~30 min na 2 jezgre). Ranije: `python tests/make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
