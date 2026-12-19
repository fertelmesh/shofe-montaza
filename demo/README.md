# Demo — pregled M22 (izmišljotine u buci auta)

M22 je radio na **riječima koje nitko nije rekao**: kad motor tutnji, whisper ponekad „čuje” **„Hvala što pratite
kanal”** — rečenicu s YouTube titlova na kojima je učio — umjesto onoga što si stvarno rekao. Kad se to dogodi baš na
mjestu gdje si krenuo ispočetka, Shofe ne vidi ponavljanje i **misao ostane dvaput u videu**. Sad Shofe takvu frazu
prepozna i, ako je drugi slušatelj (Parakeet) na istom mjestu čuo govor, uzme njegove riječi; ponovljene pokušaje traži
i u tekstu drugog slušatelja. Na 5 reelova pravog hrvatskog govora s bukom auta (10 dB): **YouTube fraza u titlu na 2
od 5 reelova → 0** (mjereno na 3 računala), **ponovljeni pokušaji 49 → 50 od 50**, u jakoj buci (5 dB) **44 → 49**, u
tišini 49 → 50; krivo izbačenih rečenica 0. **Duge stanke** (3–15 s) između rečenica: 0 izmišljenih riječi, od stanke u
videu ostane ≤ 0,2 s; kad u stanci **svira radio**, Parakeet je pjevača „čuo” kao „Señor Besha.” i to je bilo u titlu —
sad riječi drugog slušatelja iz stanke ulaze samo kad je siguran (pravi govor na svih 70 testnih reelova jest, pjevač
nije), pa je titl prazan i pjesma izrezana.

Demo pokazuje **isti reel iz auta dvaput** (42 s snimke, tri misli, svaka s lažnim početkom): Shofe **prije M22**
(0.99.70) i **sada** — iste riječi whispera i Parakeeta, razlika je samo u tome što Shofe s njima napravi. U misli
„Udarači srednjeg reda Sachin Tendulkar i Rahul Dravid…” whisper je ponovni početak zapisao kao „kanal i Hvala što
pratite”: **prije** misao dvaput u videu + fraza u titlu (25 s videa), **sada** jednom, bez fraze (20 s). Titl je
tekst koji Shofe zadrži, **prije Claudeova koraka 7**; boje: bijela = kao izgovoreno, crvena = drukčije, narančasta =
pokušaj ostao u videu. Imena („Sachin Tendulkar”) u buci krivo čuju oba slušatelja — to ispravlja korak 7.

| Datoteka | Što pokazuje |
|---|---|
| `M22_auto.mp4` | uvod · Shofeov popis za Claudea prije / sada (fraza → riječi drugog slušatelja) · pokušaji i jaka buka · duge stanke i radio · PRIJE M22 (isječak reela) · SADA (isti isječak) · što probati. |
| `M22_auto.png` | Kadar „prije” i „sada” na istom mjestu („kanal i Hvala što pratite igrali su dobro…” / „kendu car i rachul da”). |

Što nam treba od tebe (issue „Pregled M22”): **reel snimljen u autu s upaljenim motorom** — namjerno zapni 2–3 puta i
napravi koju dulju stanku: je li svaka misao u videu jednom, i ima li u titlu riječi koje nisi rekao („Hvala što
pratite”, „Pozdrav” …)? Ako možeš, jednom pusti **radio tiho** dok šutiš između rečenica. Ako ti je nešto gore nego
prije: `SHOFE_DRUGI_IZMISLJOTINE=0` ili `SHOFE_DRUGI_POKUSAJI=0` vraća staro — javi.

**Licenca zvuka:** govor u `M22_auto.mp4` (i `tests/fixtures/demo_m22/`) je iz **FLEURS** (Google, hr_hr test,
https://huggingface.co/datasets/google/fleurs), **CC BY 4.0**, složen u reel s ponovljenim pokušajima
(`make_pokusaji.py isto`, sjeme 29) s dodanom bukom auta iz **DEMAND** (TCAR; Thiemann, Ito, Vincent 2013,
https://zenodo.org/records/1227121), **CC BY 4.0** — izrezano, pomiješano i montirano, s titlom i trakama; nije dio
Shofea. Video je pod istom licencom.

Ranije: [demo M21](https://github.com/fertelmesh/shofe-montaza/tree/9efc353/demo) (titl iz auta — Shofe čisti buku prije nego što sluša, što Shofe sluša, isti reel prije i sada nakon Claudea; pitanja u issueu #292 i dalje vrijede; `make_demo_m21.py`), [demo M20](https://github.com/fertelmesh/shofe-montaza/tree/92ce0f3/demo) (epizoda iz auta od početka do kraja — brzina karte 60 min u buci, ponovljeni pokušaji u buci, titl iz auta nakon Claudea; isti reel prije i sada; pitanja u issueu #270 i dalje vrijede; `make_demo_m20.py`), [demo M19](https://github.com/fertelmesh/shofe-montaza/tree/4dd011a/demo) (govornik i tekst u buci auta, titl po govorniku s pravim prepoznavanjem — isti razgovor prije i sada; pitanja u issueu #253 i dalje vrijede; `make_demo_m19.py`), [demo M18](https://github.com/fertelmesh/shofe-montaza/tree/8bae525/demo) (brzina do prvog prijedloga, isječci na spontanom govoru, titl po govorniku na pravom razgovoru — isti isječak triput; pitanja u issueu #230 i dalje vrijede; `make_demo_m18.py`), [demo M17](https://github.com/fertelmesh/shofe-montaza/tree/d571bc6/demo) (poluglasovi i titl na pravom spontanom govoru iz Sabora — „eee” 6 / 6 → 0 / 6, titl nakon Claudea s drugim slušateljem; pitanja u issueu #212 i dalje vrijede; `make_demo_m17.py`), [demo M16](https://github.com/fertelmesh/shofe-montaza/tree/ef4f487/demo) (naredbe tvojim riječima s pravim Claudeom, 556 / 564; smijeh iza poante; pitanja u issueu #188 i dalje vrijede; `make_demo_m16.py`), [demo M15](https://github.com/fertelmesh/shofe-montaza/tree/a55d55e/demo) (uvoz s mobitela i kamera — 14 formata, HDR, spoj klipova; pitanje u issueu #173 i dalje vrijedi; `make_demo_m15.py`), [demo M14](https://github.com/fertelmesh/shofe-montaza/tree/4b241c8/demo) (podcast iz tri kamere u autu — sinkro, kamera prati govornika, poglavlja; sat razgovora na pravom govoru 25 / 25 oznaka; pitanja u issueu #166 i dalje vrijede; `make_demo_m14.py`), [demo M13](https://github.com/fertelmesh/shofe-montaza/tree/acd9648/demo) (tekstovi za objavu na pravom govoru — pitanja u issueu #162 i dalje vrijede; `make_demo_m13.py`), [demo M12 / M11](https://github.com/fertelmesh/shofe-montaza/tree/4c891e9/demo) (isječci i titl na pravom govoru — pitanja u issueu #157 i dalje vrijede), [demo M10](https://github.com/fertelmesh/shofe-montaza/tree/c0af020/demo) (ponovljeni početci i naredbe po sadržaju na pravom govoru), [demo M6](https://github.com/fertelmesh/shofe-montaza/tree/f8a759e/demo) (Shofe stranica), [demo M5](https://github.com/fertelmesh/shofe-montaza/tree/580a7a5/demo) (efekti, stilovi titlova i montaže, stil iz uzorka), [demo M4](https://github.com/fertelmesh/shofe-montaza/tree/915d079/demo) (podcast: sinkronizacija kamera, režija, pjesma, špice, poglavlja, MP3, isječci), [demo M3](https://github.com/fertelmesh/shofe-montaza/tree/a6504b8/demo) (isječci za mreže, kadar 9:16, objava, naslovne), [demo M2](https://github.com/fertelmesh/shofe-montaza/tree/8e13791/demo) (naredbe, engleski titlovi, verzije, DaVinci), [demo M1](https://github.com/fertelmesh/shofe-montaza/tree/d322cb95f66afc3efe74ee8e4a33de2c4f3063a0/demo) (reel, 5 stilova, karta videa).

Ponovno napraviti (lokalno, bez Claudea; treba ffmpeg i Playwright s Chromiumom): `python tests/make_demo_m22.py` (bez interneta i modela, ~1 min; zvuk isječka je u `tests/fixtures/demo_m22/`, izvađen iz CI-ja — `demo_m22.yml` i `make_demo_m22.py uvoz`; riječi whispera i Parakeeta su u `tests/fixtures/pokusaji_buka/m21_4b/`, a obrada prije / sada je pravi Shofe). Ranije: `make_demo_m21.py`, `make_demo_m20.py`, `make_demo_m19.py`, `make_demo_m18.py`, `make_demo_m17.py`, `make_demo_m16.py` (model smijeha ~100 MB), `make_demo_m15.py`, `make_demo_m14.py` (~40 min), `make_demo_m13.py`, `make_demo_m12.py`, `make_demo_m10.py`, `make_demo_m6.py`, `make_demo_m5.py`, `make_demo_m4.py`, `make_demo_m3.py`, `make_demo_m2.py`, `make_demo.py`.
