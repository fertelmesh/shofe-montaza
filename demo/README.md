# Demo — pregled M24 (titl isječka iz epizode iz auta)

M24 je radio na **titlu isječka iz epizode**. Reel sluša dva motora (Parakeet i whisper) i Claude u koraku 7 vidi
gdje se ne slažu; epizoda (≥ 5 min) ide samo Parakeetom, jer bi whisper na sat razgovora trajao predugo — zato je titl
isječka iz epizode bio lošiji od titla reela. Sada **whisper sluša samo isječke koje odobriš** (`isjecci.py slusaj`,
10–40 s po isječku na procesoru), a u tekstu za Claudea je oznaka `[whisper: „Parakeet” → „whisper”]` tamo gdje je
whisper čuo drukčije, a Parakeet nije bio siguran.

Mjereno na epizodi iz auta s **doslovnim** tekstom (25 min razgovora iz FLEURS-a, buka auta 10 dB, deset isječaka iz
Shofeovih prijedloga): titl isječka samo Parakeetom 11,4 krivih riječi po isječku → **nakon Claudea s oznakama 1,9 i
3,1** (dva zasebna Claudea), **bez oznaka 3,0 i 2,4**; cilj „najviše 2” dosegnut na 9 i 6 od 10 isječaka. Oznake su
sigurne — krivu whisperovu riječ nije uzeo nijedan Claude (0 od 14 na obje snimke), točne uzmu sve — ali većinu istih
riječi Claude nađe i sam iz smisla, pa je dobit mala (1–2 riječi na deset isječaka). Na Saboru (spontani govor) titl
isječka ostaje ~6 krivih po isječku nakon Claudea jer zapisnik nije doslovan govor.

Demo pokazuje tablicu svih deset isječaka, **što Claude vidi** (oznake whispera u retcima isječka: točne zeleno, krive
crveno) i **dva isječka sa zvukom** — „Sundarbans je najveći priobalni pojas mangrova …” (11 → 1) i „Visoravan Giza ili
nekropola u Gizi …” (12 → 2) — svaki dvaput: samo Parakeet, pa nakon Claudea s oznakama. Titl je složen točno kao u
gotovom isječku (rezovi pauza, retci kao titlovi.py), riječ drukčija od izgovorene je crvena, a iznad piše što je
stvarno izgovoreno.

| Datoteka | Što pokazuje |
|---|---|
| `M24_titl_isjecka.mp4` | uvod · deset isječaka (samo Parakeet / Claude s oznakama / bez) · što Claude vidi (A2) · PRIMJER A2 samo Parakeet / nakon Claudea (sa zvukom) · PRIMJER A6 isto · koliko pomažu oznake (i Sabor) · što probati. |
| `M24_titl_isjecka.png` | Tablica deset isječaka i isti trenutak isječka A2 („… sve do Bangladeša i indijskog zaleđa.”) samo Parakeetom i nakon Claudea. |

Što nam treba od tebe (issue „Pregled M24”): **prava epizoda Sunčani4M** (ili 20+ minuta razgovora u autu), „napravi
isječke”, odobri 3–5 — prije rendera Claude pokrene `isjecci.py slusaj` (**koliko traje na tvom laptopu?**) — i u
gotovim isječcima **koliko riječi titla moraš još ispraviti** (koje: imena, brojeve, obične riječi).

**Licenca zvuka:** govor u `M24_titl_isjecka.mp4` (i `tests/fixtures/demo_m24/`) su rečenice **FLEURS hr_hr test**
(Google, https://huggingface.co/datasets/google/fleurs), **CC BY 4.0**, složene u razgovor dvaju glasova
(`make_fleurs_razgovor.py`, 25 min, sjeme 7), s dodanom bukom auta iz **DEMAND** (TCAR; Thiemann, Ito, Vincent 2013,
https://zenodo.org/records/1227121), **CC BY 4.0** — izrezano i pomiješano, s tekstom transkripta; nije dio Shofea.
Video se dijeli pod licencom **CC BY 4.0** (uz navod FLEURS-a i DEMAND-a).

Ranije: [demo M23](https://github.com/fertelmesh/shofe-montaza/tree/8fa4a7a/demo) (isječci iz epizode iz auta — misao jednog čovjeka, cijela rečenica; deset prijedloga prije / sada na istoj snimci Sabora u buci; pitanja u issueu #313 i dalje vrijede; `make_demo_m23.py`), [demo M22](https://github.com/fertelmesh/shofe-montaza/tree/3d52750/demo) (izmišljotine u buci auta — „Hvala što pratite” i misao dvaput u videu, duge stanke i radio; isti reel prije i sada; pitanja u issueu #300 i dalje vrijede; `make_demo_m22.py`), [demo M21](https://github.com/fertelmesh/shofe-montaza/tree/9efc353/demo) (titl iz auta — Shofe čisti buku prije nego što sluša, što Shofe sluša, isti reel prije i sada nakon Claudea; pitanja u issueu #292 i dalje vrijede; `make_demo_m21.py`), [demo M20](https://github.com/fertelmesh/shofe-montaza/tree/92ce0f3/demo) (epizoda iz auta od početka do kraja — brzina karte 60 min u buci, ponovljeni pokušaji u buci, titl iz auta nakon Claudea; isti reel prije i sada; pitanja u issueu #270 i dalje vrijede; `make_demo_m20.py`), [demo M19](https://github.com/fertelmesh/shofe-montaza/tree/4dd011a/demo) (govornik i tekst u buci auta, titl po govorniku s pravim prepoznavanjem — isti razgovor prije i sada; pitanja u issueu #253 i dalje vrijede; `make_demo_m19.py`), [demo M18](https://github.com/fertelmesh/shofe-montaza/tree/8bae525/demo) (brzina do prvog prijedloga, isječci na spontanom govoru, titl po govorniku na pravom razgovoru — isti isječak triput; pitanja u issueu #230 i dalje vrijede; `make_demo_m18.py`), [demo M17](https://github.com/fertelmesh/shofe-montaza/tree/d571bc6/demo) (poluglasovi i titl na pravom spontanom govoru iz Sabora — „eee” 6 / 6 → 0 / 6, titl nakon Claudea s drugim slušateljem; pitanja u issueu #212 i dalje vrijede; `make_demo_m17.py`), [demo M16](https://github.com/fertelmesh/shofe-montaza/tree/ef4f487/demo) (naredbe tvojim riječima s pravim Claudeom, 556 / 564; smijeh iza poante; pitanja u issueu #188 i dalje vrijede; `make_demo_m16.py`), [demo M15](https://github.com/fertelmesh/shofe-montaza/tree/a55d55e/demo) (uvoz s mobitela i kamera — 14 formata, HDR, spoj klipova; pitanje u issueu #173 i dalje vrijedi; `make_demo_m15.py`), [demo M14](https://github.com/fertelmesh/shofe-montaza/tree/4b241c8/demo) (podcast iz tri kamere u autu — sinkro, kamera prati govornika, poglavlja; sat razgovora na pravom govoru 25 / 25 oznaka; pitanja u issueu #166 i dalje vrijede; `make_demo_m14.py`), [demo M13](https://github.com/fertelmesh/shofe-montaza/tree/acd9648/demo) (tekstovi za objavu na pravom govoru — pitanja u issueu #162 i dalje vrijede; `make_demo_m13.py`), [demo M12 / M11](https://github.com/fertelmesh/shofe-montaza/tree/4c891e9/demo) (isječci i titl na pravom govoru — pitanja u issueu #157 i dalje vrijede), [demo M10](https://github.com/fertelmesh/shofe-montaza/tree/c0af020/demo) (ponovljeni početci i naredbe po sadržaju na pravom govoru), [demo M6](https://github.com/fertelmesh/shofe-montaza/tree/f8a759e/demo) (Shofe stranica), [demo M5](https://github.com/fertelmesh/shofe-montaza/tree/580a7a5/demo) (efekti, stilovi titlova i montaže, stil iz uzorka), [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti (lokalno, bez Claudea; treba ffmpeg i Playwright s Chromiumom): `python tests/make_demo_m24.py` (bez interneta i modela, ~45 s; zvuk dvaju isječaka je u `tests/fixtures/demo_m24/`, izvađen iz CI-ja — `demo_m24.yml` i `make_demo_m24.py uvoz`; riječi, oznake whispera i Claudeovi ispravci su u `tests/fixtures/titl_m24_3/`). Ranije: `python tests/make_demo_m23.py` (bez interneta i modela, ~30 s; zvuk tri prozora je u `tests/fixtures/demo_m23/`, izvađen iz CI-ja — `demo_m23.yml` i `make_demo_m23.py uvoz`; transkript i govornici su u `tests/fixtures/isjecci_sabor_buka/`, prijedlozi „prije” iz Shofea 0.99.74 u `tests/fixtures/demo_m23/prijedlozi_prije.json`, „sada” računa ovaj Shofe). `make_demo_m22.py`, `make_demo_m21.py`, `make_demo_m20.py`, `make_demo_m19.py`, `make_demo_m18.py`, `make_demo_m17.py`, `make_demo_m16.py` (model smijeha ~100 MB), `make_demo_m15.py`, `make_demo_m14.py` (~40 min), `make_demo_m13.py`, `make_demo_m12.py`, `make_demo_m10.py`, `make_demo_m6.py`, `make_demo_m5.py`, `make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
