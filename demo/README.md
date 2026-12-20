# Demo — pregled M23 (isječci iz epizode iz auta)

M23 je radio na **isječcima iz epizode snimljene u autu**. Dosad su mjereni samo u tišini; sad je ista snimka od 26
minuta pravog spontanog govora (26 govora iz Hrvatskog sabora) dobila buku auta u vožnji (10 dB) i prošla Shofeovim
putem. U buci je Shofe **krivo vidio kraj rečenice** (lažne točke usred rečenice 11 → 37, npr. „Gubi pravo na.”), pa
je prijedlog počinjao ili završavao usred misli, i **prelazio s govora jednog čovjeka na drugoga**. Sad Shofe zna tko
govori (govornici.py u buci pogodi 22 od 25 promjena govornika), točku iza prijedloga ili veznika ne smatra krajem
rečenice, a Claudeova tema je granica isječka. **Prijedlozi po pravilima (bez Claudea) 3 → 6 od 10**, s točnim temama
6 → 7; preko dva govora 4 → 1. S Claudeom (dva zasebna agenta) **5 i 5 od 10 za objavu ✅**, kao u tišini, i nijedan
Claudeov isječak za objavu više ne počinje ni ne završava usred rečenice (prije 1 i 1). Titl isječka nakon Claudea u
buci 11,4 krivih riječi u minuti (tišina 10,4) — na Saboru zapisnik nije doslovan govor; pravu mjeru daje tvoja snimka.

Demo pokazuje **deset prijedloga na istoj snimci u buci** prije M23 (Shofe 0.99.74) i sada (s govornicima iz zvuka,
bez Claudea), pa dva prava primjera sa zvukom: „Na kraju mladi ako želite jeftine kuće …” — **prije** isječak odlazi u
govor drugog čovjeka (29 s), **sada** završi na kraju svoje misli (22 s); „… Gubi pravo na.” — **prije** prijedlog
počinje i završava usred rečenice i prelazi preko dva govora, **sada** ga nema, a na popisu je cijela misao jednog
čovjeka. Riječi su obojene po tome tko govori prema zapisniku Sabora; imena zastupnika se ne prikazuju.

| Datoteka | Što pokazuje |
|---|---|
| `M23_isjecci_auto.mp4` | uvod · deset prijedloga prije / sada (✓ = po pravilima za objavu) · PRIMJER 1 prije / sada (sa zvukom) · PRIMJER 2 prije / sada (sa zvukom) · Claude i titl u buci · što probati. |
| `M23_isjecci_auto.png` | Deset prijedloga prije / sada i prijedlog „… Gubi pravo na.” prije M23. |

Što nam treba od tebe (issue „Pregled M23”): **prava epizoda Sunčani4M iz auta** (ili 20+ minuta razgovora u autu s
gostom) i „napravi isječke”: počinje li i završava svaki prijedlog cijelom rečenicom, je li to misao jednog čovjeka (ili
pitanje + odgovor), i **koliko od 10 bi objavio bez izmjena** — to je jedini pravi test modula 7.

**Licenca zvuka:** govor u `M23_isjecci_auto.mp4` (i `tests/fixtures/demo_m23/`) je iz **ParlaSpeech-HR 2.0**
(classla / CLARIN.SI; snimke Hrvatskog sabora, https://huggingface.co/datasets/classla/ParlaSpeech-HR),
**CC BY-SA 4.0**, složen u snimku od 26 govora (`make_sabor.py`, sjeme 5) s dodanom bukom auta iz **DEMAND** (TCAR; Thiemann,
Ito, Vincent 2013, https://zenodo.org/records/1227121), **CC BY 4.0** — izrezano i pomiješano, s tekstom transkripta;
nije dio Shofea. Video se dijeli pod licencom **CC BY-SA 4.0**.

Ranije: [demo M22](https://github.com/fertelmesh/shofe-montaza/tree/3d52750/demo) (izmišljotine u buci auta — „Hvala što pratite” i misao dvaput u videu, duge stanke i radio; isti reel prije i sada; pitanja u issueu #300 i dalje vrijede; `make_demo_m22.py`), [demo M21](https://github.com/fertelmesh/shofe-montaza/tree/9efc353/demo) (titl iz auta — Shofe čisti buku prije nego što sluša, što Shofe sluša, isti reel prije i sada nakon Claudea; pitanja u issueu #292 i dalje vrijede; `make_demo_m21.py`), [demo M20](https://github.com/fertelmesh/shofe-montaza/tree/92ce0f3/demo) (epizoda iz auta od početka do kraja — brzina karte 60 min u buci, ponovljeni pokušaji u buci, titl iz auta nakon Claudea; isti reel prije i sada; pitanja u issueu #270 i dalje vrijede; `make_demo_m20.py`), [demo M19](https://github.com/fertelmesh/shofe-montaza/tree/4dd011a/demo) (govornik i tekst u buci auta, titl po govorniku s pravim prepoznavanjem — isti razgovor prije i sada; pitanja u issueu #253 i dalje vrijede; `make_demo_m19.py`), [demo M18](https://github.com/fertelmesh/shofe-montaza/tree/8bae525/demo) (brzina do prvog prijedloga, isječci na spontanom govoru, titl po govorniku na pravom razgovoru — isti isječak triput; pitanja u issueu #230 i dalje vrijede; `make_demo_m18.py`), [demo M17](https://github.com/fertelmesh/shofe-montaza/tree/d571bc6/demo) (poluglasovi i titl na pravom spontanom govoru iz Sabora — „eee” 6 / 6 → 0 / 6, titl nakon Claudea s drugim slušateljem; pitanja u issueu #212 i dalje vrijede; `make_demo_m17.py`), [demo M16](https://github.com/fertelmesh/shofe-montaza/tree/ef4f487/demo) (naredbe tvojim riječima s pravim Claudeom, 556 / 564; smijeh iza poante; pitanja u issueu #188 i dalje vrijede; `make_demo_m16.py`), [demo M15](https://github.com/fertelmesh/shofe-montaza/tree/a55d55e/demo) (uvoz s mobitela i kamera — 14 formata, HDR, spoj klipova; pitanje u issueu #173 i dalje vrijedi; `make_demo_m15.py`), [demo M14](https://github.com/fertelmesh/shofe-montaza/tree/4b241c8/demo) (podcast iz tri kamere u autu — sinkro, kamera prati govornika, poglavlja; sat razgovora na pravom govoru 25 / 25 oznaka; pitanja u issueu #166 i dalje vrijede; `make_demo_m14.py`), [demo M13](https://github.com/fertelmesh/shofe-montaza/tree/acd9648/demo) (tekstovi za objavu na pravom govoru — pitanja u issueu #162 i dalje vrijede; `make_demo_m13.py`), [demo M12 / M11](https://github.com/fertelmesh/shofe-montaza/tree/4c891e9/demo) (isječci i titl na pravom govoru — pitanja u issueu #157 i dalje vrijede), [demo M10](https://github.com/fertelmesh/shofe-montaza/tree/c0af020/demo) (ponovljeni početci i naredbe po sadržaju na pravom govoru), [demo M6](https://github.com/fertelmesh/shofe-montaza/tree/f8a759e/demo) (Shofe stranica), [demo M5](https://github.com/fertelmesh/shofe-montaza/tree/580a7a5/demo) (efekti, stilovi titlova i montaže, stil iz uzorka), [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti (lokalno, bez Claudea; treba ffmpeg i Playwright s Chromiumom): `python tests/make_demo_m23.py` (bez interneta i modela, ~30 s; zvuk tri prozora je u `tests/fixtures/demo_m23/`, izvađen iz CI-ja — `demo_m23.yml` i `make_demo_m23.py uvoz`; transkript i govornici su u `tests/fixtures/isjecci_sabor_buka/`, prijedlozi „prije” iz Shofea 0.99.74 u `tests/fixtures/demo_m23/prijedlozi_prije.json`, „sada” računa ovaj Shofe). Ranije: `make_demo_m22.py`, `make_demo_m21.py`, `make_demo_m20.py`, `make_demo_m19.py`, `make_demo_m18.py`, `make_demo_m17.py`, `make_demo_m16.py` (model smijeha ~100 MB), `make_demo_m15.py`, `make_demo_m14.py` (~40 min), `make_demo_m13.py`, `make_demo_m12.py`, `make_demo_m10.py`, `make_demo_m6.py`, `make_demo_m5.py`, `make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
