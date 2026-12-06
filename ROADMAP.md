# ROADMAP

Agent uzima prvi neodrađeni zadatak odozgo. Oznake: `[čeka Marka]`, `[blokirano: razlog]`. Prevelik zadatak → podijeli ga ovdje na podzadatke.
Markovi zahtjevi iz GitHub issues idu na vrh, u odjeljak „Hitno".

## Hitno (Markovi zahtjevi)

(prazno)

## M1 Temelj

- [x] M1.1 Shofe v1: prepare, transcribe, plan, render, 5 stilova, glazba, hook, 4 formata
- [x] M1.2 pytest testovi + probne snimke (sintetski govor, mock transkript)
- [x] M1.3 CI: GitHub Actions na Linuxu i Windowsu (pytest) + dimni test prave transkripcije (whisper tiny); popraviti sve što na Windowsu padne (#1)
- [x] M1.4 `requirements.txt` za proizvod, `VERSION`, verzija u `doctor.py`; install.ps1 instalira iz `requirements.txt` (#2)
- [x] M1.5 Karta videa v1: `analyze.py` → `analiza.json` (tišine, glasnoća po odsječku, tempo govora, mutni/tamni kadrovi, promjene scene); SKILL.md: Claude iz transkripta dopisuje teme i najjače trenutke (#3)
- [x] M1.6 Govornici (diarizacija) na CPU-u, permisivna licenca; istraži opcije, zapiši u ODLUKE.md; test na sintetskom dvoglasju (#4)
- [x] M1.7 Pregled karte videa kao jedna lokalna HTML stranica (teme, govornici, trenuci, tišine na vremenskoj crti) (#5)
- [x] M1.8 Pregled M1: demo + issue za Marka (#6)

## M2 Montaža po naredbi

- [x] M2.1 `uredi.py`: naredbe po vremenu u vremenu gotovog videa („makni 1:20–1:45", „zadrži samo 0:10–0:40") → izmjene edit.json (#9)
- [x] M2.2 Naredbe po sadržaju: Claude u transkriptu nađe dio, alat ga izreže/zadrži po riječima; testni skup od 10 naredbi s očekivanim rezultatom (#10)
- [x] M2.3 „Skrati na N sekundi": rangiranje odsječaka po važnosti, zadržava zaokružene misli (#11)
- [x] M2.4 Verzije: popis verzija, „vrati verziju N", usporedba što se promijenilo (#12)
- M2.5 Titlovi (podijeljeno):
  - [x] M2.5a Izvoz SRT (uz svaki render) i VTT: fraze, 2 × 42 znaka, 0,83–7 s, ispravljeni tekst, vrijeme gotovog videa (#13)
  - [x] M2.5b Rječnik se sam nadopunjuje iz Markovih/Claudeovih ispravaka teksta (edit.json `tekst` vs transkript) (#14)
  - [x] M2.5c Engleski prijevod titlova (opcija): Claude prevodi po titlovima, `reel_vN.en.srt` (#15)
- [x] M2.6 Izvoz u DaVinci: FCPXML timeline s originalnim klipovima i istim rezovima + SRT; validacija XML-a u testu; upute u README (#16)
- [x] M2.7 Pregled M2: demo + issue (#17)

## M3 Isječci za mreže

- [x] M3.1 Kandidati za isječke iz dulje snimke: heuristike (jak početak, zaokružena misao, 20–60 s) + Claudeova ocjena → `isjecci.json` s ocjenom i razlogom (#19)
- [x] M3.2 Kadar 9:16 prati govornika: detekcija lica (permisivna licenca), zaglađeni pomak, test na vodoravnom klipu s dvije osobe (#20)
- [x] M3.3 Render odabranih isječaka u seriji, svaki sa stilom, titlovima i hookom (#21)
- M3.4 Tekstovi za objavu po mreži + naslovna sličica (podijeljeno):
  - [x] M3.4a Tekstovi za objavu: naslov, opis i hashtagovi posebno za Instagram, TikTok i YouTube, provjera pravila mreža, serije s potpisom (#22)
  - [x] M3.4b Naslovna sličica: najbolji kadar (lice, oštrina, otvorene oči) + tekst, 9:16 (sigurna zona 3:4 za Instagram mrežu) i 16:9 za YouTube (#23)
- [x] M3.5 Pregled M3: demo + issue (#24)

## M4 Podcast Sunčani4M

- [x] M4.1 Sinkronizacija više izvora po zvuku (unakrsna korelacija), test sa sintetskim pomakom ±10 s (#26)
- [x] M4.2 Tko govori → koja kamera; pravila (najkraći kadar, široki kadar kad pričaju svi) (#27)
- M4.2b Podcast dalje (podijeljeno):
  - [x] M4.2b1 DaVinci timeline podcasta: program iz originalnih kamera, ostale kamere na trakama iznad (isključene), glavni zvuk ispod (#28)
  - [x] M4.2b2 Isječci 9:16 iz podcasta: iz krupnih kadrova originalnih kamera (ne iz 16:9 programa), široki kadar → izrez po govorniku, podijeljen kadar za dvoje (#29)
  - M4.2b3 Uspravni isječci podcasta, dorada (podijeljeno):
    - [x] M4.2b3a Titlovi na spoju podijeljenog kadra; naslovna sličica uspravnog isječka iz kamere govornika (9:16 iz uspravnog izvora, radije jedno lice; 16:9 iz originalne kamere te osobe) (#32)
    - [x] M4.2b3b DaVinci 9:16 timeline uspravnog isječka iz originalnih kamera (sad iz uspravnog izvora): izrez po kadru, podijeljen kadar kao dvije trake (transform) (#33)
- M4.3 Nastupi bendova (podijeljeno):
  - [x] M4.3a Prepoznavanje pjesama (`nastupi.py`), pjesma kao nedjeljiv komad u plan/render/uredi/skrati/isječcima, bez titlova, glazbeni lanac zvuka umjesto govornog, pozadinska glazba šuti (#31)
  - M4.3b Pjesma dalje (podijeljeno):
    - [x] M4.3b1 Glasnoća pjesme naspram govora: mjerenje po dijelu (EBU R128), stalno pojačanje pjesme, video −14 LUFS bez dinamičkog loudnorma, `nastupi.py glasnoca` (#34)
    - [x] M4.3b2 Režija za vrijeme pjesme (široki kadar, sporiji rezovi na takt, `ritam.py`) + oznake pjesama u DaVinciju (marker + zvuk pjesme na vlastitoj traci) (#35)
    - [x] M4.3b3 Pjesme u pregled.html + isječak iz pjesme (najbolji refren 30–60 s) (#39)
    - [x] M4.3b4 Uspravni (9:16) isječak pjesme iz podcasta: režija u ritmu (bend/široki kadar izrezan, rez na takt) umjesto praćenja „govornika" za vrijeme pjevanja (#40)
- M4.4 Epizoda do kraja (podijeljeno):
  - [x] M4.4a Poglavlja za YouTube (teme + pjesme u vremenu gotovog videa, pravila YouTubea) + MP3 za podcast platforme (−16 LUFS, ID3 poglavlja) (#41)
  - [x] M4.4b Opis epizode: YouTube opis s poglavljima i tekst za podcast platforme (`objava.py` za epizodu) (#42)
  - [x] M4.4c Intro/outro/špice (Markove datoteke ili generirana špica), poglavlja i MP3 se pomaknu za intro (#43)
  - [x] M4.4d Poglavlja kao oznake u DaVinci timelineu (FCPXML chapter-marker + EDL sa zelenim oznakama za „Chapters from Markers") + špice u DaVinci timelineu (uvodna iza najave, odjavna) (#45)
- [x] M4.5 Pregled M4: demo + issue (uključiti provjeru u DaVinciju: špica na mjestu, uvoz `reel_vN.poglavlja.edl`, Deliver „Chapters from Markers") (#47)

## M5 Efekti i grafika (vidi EFEKTI.md)

- [x] M5.1 Sustav efekata u edit.json (`efekti: [{tip, od, do, parametri}]`) + ffmpeg efekti: zumovi (guranje, trzaj, pad, vertigo), zamrzni + oznaka, film/retro (#48)
- M5.2 Prijelazi i zvučni efekti (podijeljeno):
  - [x] M5.2a Prijelazi na rezovima: iris (oko lica), rolete, vrata, brisanje, klizanje, zamah, pretapanje, kroz crno/bijelo, prolaz, pikseli; centrirani na rezu s ručkama, trajanje videa isto; `efekti.py rezovi` (#49)
  - [x] M5.2b Zvučni efekti (vlastita biblioteka, CC0) s pravilima glasnoće: zvuk uz prijelaze, trzaj, zamrzni, vertigo, film; samostalan zvuk; nikad glasniji od glasa (#50)
  - M5.2c Prijelazi dalje (podijeljeno):
    - [x] M5.2c1 Manje memorije: svaki prijelaz pripremljen zasebno (s predmemorijom), u glavnom prolazu jedan ulaz za sve; slika iz zasebnog otvaranja snimke (#51)
    - [x] M5.2c2 Prijelazi u DaVinci timelineu: FCPXML transition (Cross Dissolve) na istom rezu s ručkama + oznaka koji je prijelaz i kako ga dobiti u DaVinciju; ostali efekti kao oznake (#52)
- [x] M5.3 Claude bira efekte po tekstu: pravila u SKILL.md + `efekti.py predlozi` (#53)
- [x] M5.4 HyperFrames integracija: render odsječka s pozadinskim videom i umetanje natrag; provjera na Windowsu u CI-ju (#54)
- [x] M5.5 10 HTML predložaka (kartica, ključna rečenica, brojač, graf, popis, prije/poslije, komentar, mobitel, citat, poziv na akciju) (#55)
- [x] M5.6 Galerija efekata (jedan render sa svim efektima) (#56)
- M5.7 Izdvajanje osobe (permisivni model) (podijeljeno):
  - [x] M5.7a Maska osobe (MODNet, Apache-2.0, cv2.dnn na CPU-u) + efekt „tekst iza osobe" (`iza`) u prolazu grafike, galerija, `osoba.py pokazi` (#57)
  - [x] M5.7b Zamjena pozadine: boja, slika, video ili zamućena pozadina iza osobe (`pozadina` efekt), uključujući HTML predloške iza osobe (`--iza`) (#58)
  - [x] M5.7c Klon: ista osoba dvaput u kadru (komad iz drugog vremena preko maske) + mjera treperenja maske (`osoba.py treperenje`) i zaglađivanje na mirnim pikselima (#59)
  - [ ] M5.7d Provjera treperenja maske na Markovim klipovima (`osoba.py treperenje`, tekst iza osobe / pozadina / klon) `[čeka Marka]`: treba pravi klip (issue #38)
- M5.8 Novi stilovi montaže i titlova + „stil iz uzorka" (podijeljeno):
  - [x] M5.8a Titlovi zaobilaze lice: karta lica (YuNet) u vremenu snimke, komad titla koji bi prekrio usta/lice ide ispod brade (ili iznad glave), unutar sigurne zone mreža; Udarno više ne prekriva usta (primijećeno u demu M3) (#60)
  - M5.8b Novi stilovi titlova i montaže (podijeljeno):
    - [x] M5.8b1 Sedam novih stilova titlova (ukupno 12: kutija, neon, pisaći stroj, elegantno, obris, rukopis, skok) s novim načinima titlova i OFL fontovima + galerija stilova (`stilovi.py galerija`) (#61)
    - [x] M5.8b2 Stilovi montaže s vlastitim ritmom (`montaza`: mirno, blago, jako, naglasak, prica, dvije_kamere, energija): zum na naglašenim riječima, kroz rečenicu i na početku rečenice, ritam rezova, boja; galerija montaže `stilovi.py projekt montaza` (#62)
  - M5.8c „Stil iz uzorka" (podijeljeno):
    - [x] M5.8c1 `uzorak.py`: iz reela izmjeri ritam rezova (scena/skok/zum na rezu), zumove (nagli, polagani, krupni kadar), boju slike, stanke, mjesto/veličinu/riječi/boje titlova → novi stil u `styles/` (najbliži stil titlova i montaže + izmjerene vrijednosti), `uzorak.png` za pregled (#63)
    - M5.8c2 Vlastiti parametri iz uzorka (podijeljeno):
      - [x] M5.8c2a Vlastita montaža (faktor i razmak zumova, ritam izmjene kadra, polagani zum, pad) i vlastita boja slike (mjerena na Markovoj snimci pri renderu, colorchannelmixer/eq/vignette, provjera kroz ffmpeg) (#64)
      - M5.8c2b Usporedba i dorade uzorka (podijeljeno):
        - [x] M5.8c2b1 Usporedba uzorka i Markova videa jedan do drugoga (`uzorak.py usporedi`: slika, video, ritam/zumovi/boja/titlovi u brojkama s ocjenom i savjetom, sličnost u %); stil pamti put do uzorka (#65)
        - [x] M5.8c2b2 Vlastita montaža u galeriji montaže; prepoznati svijetleće (neon) titlove bez tamnog ruba (uzorak i usporedba) (#66)
    - [ ] M5.8c3 Provjera na pravom reelu koji se Marku sviđa `[čeka Marka]`: issue #38
- [x] M5.9 Pregled M5: demo + issue #67 (#68)
- M5.10 Popravci nađeni pregledom M5 (demo `tests/make_demo_m5.py`):
  - [x] M5.10a HTML predlošci s karticom u donjoj polovici (ključna rečenica, brojač, graf, popis, prije/poslije, citat, komentar, poziv na akciju) prekrivaju titlove: za vrijeme grafike titlovi idu iznad kartice (ili kartica izbjegne pojas titla); provjera na galeriji efekata (#69)
  - [x] M5.10b Usporedba s uzorkom: kad je tvoj video projekt, dijelovi s efektima iz edit.json (zumovi, zamrzni, film) ne ulaze u mjere ritma/zumova/boje (u demu krupni kadar 90 % naspram 54 %, vinjeta 0,98 zbog filma); boja sjaja i isticanja ne smiju se zamijeniti kad istaknute riječi prevladavaju (demo: sjaj #DC59BD / isticanje #4DC3D9 umjesto obrnuto) (#70)

## M6 Sučelje i objava

- M6.1 Lokalna stranica: projekti, pregled videa s valnim oblikom i tišinama, kartice isječaka (odobri/odbij), naredbe (Markova ideja: tri stupca — materijali, 9:16 pregled s valnim oblikom i tišinama, kartice isječaka s tekstovima)
  - [x] M6.1a `stranica.py`: lokalni poslužitelj (samo 127.0.0.1, bez novih paketa), popis projekata (zapamćeni + mape), stranica projekta u tri stupca: materijali (snimke, verzije, isječci, slike, datoteke), pregled videa s valnim oblikom i tišinama (cijela snimka + uvećani dio, klik skače, sljedeća/prethodna tišina), isječci samo za gledanje; pokretanje u pozadini iz Claudea (#71)
  - [x] M6.1b Kartice isječaka: odobri / odbij / vrati s napomenom (isto kao `isjecci.py`), pusti isječak, tekstovi za mreže i naslovna na kartici, kopiraj tekst (#72)
  - M6.1c Naredbe sa stranice (podijeljeno):
    - [x] M6.1c1 Polje „Naredba za Claudea" (projekt + početna) uz video i trenutak koji gledaš → red čekanja `naredbe.json`; `naredbe.py` za Claudea (popis / radim / gotovo s odgovorom); stanje i odgovor na stranici, povuci, materijali se osvježe sami (#73)
    - [x] M6.1c2 Gumbi za radnje bez Claudea (render, brzi pregled, render odobrenih isječaka) s tijekom i zaustavljanjem (#74)
  - [x] M6.1d Epizoda Sunčani4M na stranici: kamere i zasebni zvuk iz `sinkro.json` u materijalima (klik = ista sekunda u originalnoj kameri), trake ispod valnog oblika (govornici, kamera u programu, pjesme, teme/poglavlja) u vremenu videa koji gledaš; provjera na demo epizodi (#75)
- [x] M6.3 Pregled M6 (Shofe stranica): demo (projekti, reel s valnim oblikom i naredbom, epizoda s kamerama i trakama, kartice isječaka, render s gumba) + issue #76 (#77)
- M6.4 Popravci nađeni pregledom M6 (demo `tests/make_demo_m6.py`):
  - [x] M6.4a Tekstovi za objavu uspravnog isječka iz vodoravne epizode dobiju samo YouTube: `objava.py` uzima format iz `project.json` (16:9) umjesto iz samog isječka (1080×1920) → nema Instagrama ni TikToka, a YouTube nije označen kao Shorts. Format i trajanje isječka iz datoteke (ffprobe) / `isjecci.json`; test s epizodom 16:9 i isječkom 9:16 (#78)
  - [x] M6.4b „Render odobrenih isječaka" (gumb i `isjecci.py render`) ponovo renderira i isječke koji su već gotovi i nepromijenjeni (u demu K1 i K5 uz novi K3): preskoči gotove čiji se edit/stil/kadar/hook nisu promijenili (otisak u `isjecci.json`), `--ponovo` za sve; na gumbu „(1 novi, 2 gotova)" (#79)
- [ ] M6.2 Objava i zakazivanje `[čeka Marka]`: samo uz Markovo izričito odobrenje za svaku uslugu

## M7 Brzina i pouzdanost na laptopu bez NVIDIA (duge epizode)

Cilj iz SPEC-a (modul 2): karta videa za epizodu od 60 min gotova za najviše 20 min, na procesoru. Najsporiji dio je transkripcija (large-v3-turbo na CPU-u).

- M7.1 Brzina transkripcije na procesoru:
  - [x] M7.1a `transcribe.py`: duga snimka (≥ 5 min) skupno (BatchedInferencePipeline, skupina po slobodnom RAM-u), niti = fizičke jezgre (faster-whisper sam uzme 4), tijek s preostalim vremenom umjesto svake rečenice, povratak na serijski kad ponestane memorije, brzina i procjena za 60 min u `transcript.json` → `obrada`; CI uspoređuje skupno i serijski s pravim modelom (#80)
  - [x] M7.1b `doctor.py --brzina`: na Markovu laptopu izmjeri transkripciju 2 min govora (turbo, skupno/serijski) + govornike + analizu + nastupe i procijeni kartu za epizodu od 60 min; preporuka modela (turbo / medium / small) kad cilj od 20 min nije dostižan; pitanje za Marka (issue) da pošalje ispis (#82)
    - [ ] M7.1b2 Ispis `doctor.py --brzina` s Markova laptopa `[čeka Marka]`: issue #81 — po njemu zadani model/skupina za dugu epizodu
  - [x] M7.1c Mjerenje u CI-ju: `mjerenje.yml` (ponedjeljkom + PR koji dira transcribe.py) — large-v3-turbo na 10 min sintetskog govora (espeak-ng, dva glasa), serijski/skupno, Linux i Windows: brzina, procjena za 60 min, WER, ispuštene rečenice, vremena riječi, RAM; tablica u sažetku posla (#83)
  - [x] M7.1d Ispuštene rečenice: uzrok nije whisperovo preskakanje „tihih" prozora (0 u dijagnozi) nego rano završeno dekodiranje → **popravak rupa** (govor po VAD-u bez teksta transkribira se ponovno): ispuštene rečenice 1–15 % → 0 % (Linux i Windows, serijski i skupno), 0 izmišljenih riječi u glazbi i šumu; skupina na procesoru najviše 4 (#84)
- [x] M7.2 Prekid i nastavak duge transkripcije: snimka > 7,5 min u dijelovima od ~5 min rezanima u tišini (VAD), svaki gotov dio (s popravkom rupa) spremljen u `_tmp/transkript/`, ista naredba nastavlja od prvog nedovršenog (laptop zaspi, Claude prekine naredbu, Ctrl+C); otisak posla, `--ispocetka` (#85)
- M7.3 Cijeli lanac na epizodi od 60 min (sintetska, 3 kamere + zvuk): vrijeme i RAM svakog koraka, popravci najsporijih (podijeljeno):
  - [x] M7.3a Mjerenje: `tests/make_epizoda_dugo.py` (diktafon + pjesma, 3 kamere 1080p iz ffmpega, usta se miču) + `tests/mjerenje_lanca.py` (pravi alati redom kao Marko: vrijeme, RAM, karta naspram 20 min, provjere točnosti) + `lanac.yml` (Linux i Windows, turbo); prvo mjerenje u ODLUKE: tri rezije = 83 od 125 min lanca za sat na 2 jezgre (#86)
  - [x] M7.3b Rezija kodira samo nove ili promijenjene kadrove (otisak kadra u `_tmp/rezija/`, spoj bez kodiranja, ista režija ne dira source.mp4, prekinuta nastavlja) i redoslijed rezija → transcribe → govornici → nastupi → rezija (jedna rezija manje): lanac za sat 125 → 93 min na 2 jezgre (#87)
  - [x] M7.3b2 Ponovna rezija bez ponovnog traženja lica: uloge kamera u `_tmp/rezija/lica.json` pod otiskom (datoteka kamere, sinkro, odsječci govornika bez imena, postavke); `--lica-iznova`; `rezija.py --analiza` 56 s → 1 s (#88)
  - [x] M7.3b3 CI usporedno: pytest-xdist (`-n auto --dist loadfile`), spore datoteke prve, probna epizoda podcasta jednom za sve radnike, tablica trajanja po datoteci; testovi Windows 46 → 22–31 min, Linux 32 → 17–24 min; usput popravci grafike: HyperFrames render čeka red umjesto pada (bez `--no-wait`), radna mapa se briše ponovo dok je Chrome drži (#89)
  - M7.3b4 Windows CI ispod 30 min i kad je runner sporiji (podijeljeno):
    - [x] M7.3b4a HyperFrames renderi iz 4 radnika istodobno (`HYPERFRAMES_RENDER_LOCK=off`, `SHOFE_HF_RADNICI=1` u test.yml) umjesto u redu jedan za drugim; `tests/mjerenje_grafike.py` + `grafika_brzina.yml` (Linux i Windows: `-w auto/1/2`, 4 rendera odjednom); stari CI posao se prekida novim commitom; usput: uzorak zvuka za `doctor.py --brzina` ne prelazi traženu duljinu; `make_predlozi` više ne ostavlja nepomično lice u probnom klipu drugih testova (pad `test_efekti` pod xdistom); stranica više ne vidi „gotovo” prije popisa novih videa (utrka u `poslovi.py`) (#90)
    - [x] M7.3b4b Windows testovi opet > 30 min (#101: pipeline 35 min, 133 min rada na 4 radnika) → manje ponovljenog posla u testovima, bez smanjivanja provjera: radna skica probne epizode i epizoda s bendom jednom za sve radnike (`zajednicka_skica`, `preseli`), duga snimka govornika 3× umjesto 6× (prag spušten u testu), `--izlaz` provjera s `--brzo` (#102)
    - [x] M7.3b4c Proizvod: više grafika jednog videa renderira se istodobno (`pripremi_sve`: do 4, 2 po jezgri, ~0,75 GB po renderu; svaka na svom mjestu u redu HyperFramesa, pa dva Shofe posla ne pokrenu više od 4 Chromea), zadano `-w 1`; `SHOFE_HF_ISTODOBNO`; tri grafike reela na 2 vCPU 67 → 48 s; mjerenje reela u `grafika_brzina.yml` (#94)
  - [x] M7.3c Prvi `source.mp4` je **radna skica**: široki kadar 640×360 samo iz ključnih sličica kamere (`-skip_frame nokey`), zvuk isti kao u gotovom programu; `project.json` → `podcast.skica`, `render.py` odbija skicu, `--puna` za puni program bez govornika; prva rezija za sat ~17 → ~4,5 min na 2 jezgre (#93)
  - M7.3d Render 60 min 16:9 i brojke s pravim turbom (podijeljeno):
    - [x] M7.3d1 `lanac.yml` pouzdan: modeli (govornici, glazba, whisper) na početku posla s predmemorijom kao u `test.yml` (`mjerenje_lanca.py --samo-modeli`), PR vrti 15 min govora (~45 min posla), ručno/mjesečno 60 min; popravak proizvoda: druga `rezija.py` na epizodi od sat vremena s pjesmom padala je u `rezija.png` (kadar od 1 s < 1 px) prije kodiranja programa — traka ≥ 1 px, oznake vremena se ne preklapaju, greška slike ne zaustavlja montažu; render epizode s > 100 rezova padao je u ffmpegu 8 (Windows) — dugi izrazi sad kao uravnoteženo stablo (#95)
    - M7.3d2 Render 60 min 16:9 (~26 min na 2 jezgre): gdje ide vrijeme, popravci najsporijeg dijela (podijeljeno):
      - [x] M7.3d2a Vrijeme rendera po fazama (`Vrijeme rendera: …`, `res["vremena"]`, redak u sažetku `lanac.yml` + ponovni render kao dodatni korak); kodiranje 72 % (x264 ~55 %, zum stila ~25 % slike), glasnoća 16 %, lica 12 %; glasnoća pjesama mjeri se u pozadini dok se traže lica i pamti pod otiskom zvuka (ponovni render ne mjeri), lica bez deblokiranja: priprema 98 → 61 s za 12,6 min, ponovni render ~1 s (#96)
      - [x] M7.3d2b Zum stila u jednom lancu: `sendcmd` prebacuje `scale@zum`/`crop@zum` točno na sličicu, sličice izvan zuma se ne obrađuju (bez split + overlay), slika bit-identična starom grafu; zum 1080p +3,1 → +1,0 s na 60 s (−68 %); kodiranje epizode za 60 min Windows 12,9 → 11,7 min, Linux 13,7 → 11,9 min; `SHOFE_ZUM=overlay` = stari graf (#97)
    - [x] M7.3d3 Brojke za 60 min s pravim turbom iz `lanac.yml` (ručno na mainu bfb9477, run 47124180367): karta Linux 21,5 min, Windows 44,9 min (transkripcija 14,1 / 32,4 min); tablica u ODLUKE; sljedeće ručno pokretanje nakon M7.4a+b (#99)
  - [x] M7.3e Gotov video epizode na Windowsu 53,2 min, na Linuxu 62,6 min iz iste epizode (M7.3d3): Windows je točan (procjena iz reference 55,4 min), kriv je bio zvuk iznad 250 rezova (`aselect` bira cijele AAC okvire: u 60. minuti zvuk kasni 0,57 s, na Linuxu ffmpeg 8.0.1 nije izrezan); sad `atrim` po grupama od 32 reza, točno na uzorak (sat 52 s, 17 min 3× brže nego prije); `render.py` nakon kodiranja provjeri slika = zvuk = plan (`PROVJERA TRAJANJA`); `lanac.yml` provjerava sliku, zvuk, plan i omjer prema referenci (#100)
    - [x] M7.3e2 Potvrda na 60 min iz ručnog `lanac.yml` (936ed94, run 47225127314): gotov video slika = zvuk = plan **53,1 min na oba sustava** (procjena iz reference 55,4); karta za 60 min Linux 34,3 / Windows 27,2 min (transkripcija 28,6 / 22,2, govornici 3,8 / 3,2, nastupi 1,0 / 0,8, analiza 1,0 / 0,9); cijeli lanac 71,8 / 57,3 min (#103)
- M7.4 Karta za 60 min bliže cilju od 20 min (bez transkripcije; transkripcija čeka #81). Iz `lanac.yml` za #97 (4 vCPU): karta Windows 41,2 min = transkripcija 29,4 + govornici 8,1 + analiza 2,6 + nastupi 1,2:
  - [x] M7.4a Govornici na snimci ≥ 5 min s pomakom prozora 2,5 s umjesto 1 s (`window_shift_ratio`, `--korak`, `postavke.korak`, `doctor.py --brzina` mjeri isto): sat govora 470 → 182 s na 2 jezgre, ista točnost (#98)
  - [x] M7.4b Analiza duge snimke ~3× brža: zvuk u jednom prolazu (ebur128 + uzorci) i u pozadini dok se čita slika; slika na snimci ≥ 5 min bez B-sličica (`-skip_frame bidir`, vremena iz `showinfo`, rez ≤ 0,1 s kasnije, s x264 scenecutom točno); `--sve-slicice`, `--brzo`; epizoda 8,7 min 41 → 13 s na 2 jezgre, isti rezovi i mjere (#99)
  - [x] M7.4c Transkripcija „na Windowsu 2,3× sporija” — nije Windows nego CI stroj (drugo pokretanje obrnuto: Linux 29,3, Windows 21,2 min): CTranslate2 množi matrice kroz MKL samo na Intelu, inače oneDNN. `procesor.py` (naziv, proizvođač, biblioteka), `transcribe.py --biblioteka auto|mkl|onednn` (+ ispis i `obrada`), `doctor.py --brzina` usporedi i zapamti ≥ 10 % bržu za taj procesor (sporiju od 2× zaustavi); `mjerenje.yml` varijanta druge biblioteke + stvarni „GEMM backend”, procesor u naslovu tablica. AMD EPYC: MKL 4,7–5,9× sporiji → zadano ostaje (#101)
    - [ ] M7.4c2 Intel s turbom: MKL ↔ oneDNN (iz tjednog `mjerenje.yml` kad dobije Intel, ili Markov `doctor.py --brzina`); ako je oneDNN dosljedno brži, pravilo u `procesor.zadana_biblioteka` `[čeka Marka]`: issue #81 ili Intel u tjednom mjerenju (CI je dosad davao samo AMD EPYC za turbo)
- M7.5 Brži motor transkripcije (bez transkripcije karta za 60 min je već ~6 min; turbo 22–29 min):
  - [x] M7.5a Parakeet TDT 0.6B v3 (sherpa-onnx, int8) kao pokus: `parakeet.py`, `transcribe.py --motor parakeet` (VAD → dijelovi ≤ 20 s u tišini, izjednačena glasnoća, riječi iz tokena); lokalno 10,6× stvarno vrijeme na 2 vCPU, 1,1 GB RAM-a; mjerenje na **pravom** hrvatskom govoru (FLEURS hr, `make_fleurs_govor.py`) u `mjerenje.yml` (poslovi `fleurs` + `motori`: whisper skupno ↔ Parakeet) (#103)
  - Prvo mjerenje (FLEURS hr, 10 min, 4 vCPU): Parakeet **6,5–8× brži** (sat 2,5–6 min) ali WER **47 % naspram 29 %** (whispera) — klizi u češki/slovački/slovenski. Ovako nije zamjena.
  - M7.5b Hibrid „brzo pa provjeri" (podijeljeno):
    - [x] M7.5b1 `transcribe.py --motor hibrid` (pokus): Parakeet na cijeloj snimci, a dijelovi ≤ 20 s koji ne izgledaju hrvatski (`parakeet.ocijeni_dio`: slova i riječi drugih jezika, ≥ 2 slaba znaka q/w/x/y/ch/th/cz/sz/-ou/ie, prosječna vjerojatnost < 0,6, premalo riječi, prazno) idu whisperu s jezikom hr i rječnikom (skupno, `clip_timestamps`, prazni još jednom serijski); `obrada.hibrid`. Mjerenje na FLEURS-u (`motori`): stvarni hibrid + Parakeet s dijelovima ≤ 10 s i bez izjednačenja glasnoće + **procjena 12 pravila** iz istih transkripata (WER, udio whispera, vrijeme), razlozi i razredi vjerojatnosti s WER-om oba motora (#104)
    - Mjerenje #104 (FLEURS hr): hibrid WER 43–44 % (Parakeet 47 %, whisper 28–29 %), 2,9–4,2× brži od whispera — klizanje u drugi jezik je rijetko (2–5 od 43 dijela), Parakeet je općenito slabiji na hrvatskom; „najbolje moguće" pravilo bi slalo whisperu ~80 % govora. **Hibrid ne vrijedi, ostaje pokus.** Parakeet: dijelovi ≤ 10 s −2 do −3 boda, bez izjednačenja glasnoće +2 do +5.
    - [x] M7.5b2 Zašto Parakeet na FLEURS hr 44–47 % (NVIDIA 12,5 %), a whisper 28–29 % (objavljeno ~12,7 %)? `mjerenje_recenica.py` + posao `recenice`: iste rečenice od „kao NVIDIA" (svaka zasebno) do „kao Shofe" (VAD, dijelovi ≤ 20 s), WER po glasnoći. Uzrok: dvije trećine FLEURS snimki su na −55 do −65 dBFS, a testni šum −70 dBFS → `make_fleurs_govor.py` sad izjednači rečenice na −26 dBFS. Ispravno: **whisper duga snimka 14,5–14,9 %** (= po rečenici 14,6 %), Parakeet po rečenici 23–25 %, kao Shofe 26 %, hibrid 25 %; Parakeet 3,5–4,5× brži (#105)
    - [x] M7.5b3 Parakeet **fp32** po rečenici kroz onnx-asr (izvoz istupakov, samo mjerenje u CI-ju, posao `recenice`): fp32 **16,2 %**, int8 istog izvoza 22,2 %, sherpa-onnx int8 24,4 %, whisper 14,9 % na istih 57 rečenica → **kriva je int8 kvantizacija (~6 bodova)**, ne implementacija; fp32 je unutar ~1 boda od whispera i ~25 % sporiji od int8 (7,1× stvarnog vremena na 4 vCPU), RAM +2,7 GB (#106)
    - M7.5b4 Parakeet fp32 kao motor u Shofeu (podijeljeno):
      - [x] M7.5b4a `--motor parakeet` = fp32 kroz onnx-asr (MIT; izvoz istupakov, zakucana verzija, ~2,6 GB u mapu modela, prekinuto skidanje se nastavlja, provjera diska), `--pk-kvant int8` = stari sherpa-onnx; trajanje tokena iz TDT koraka (`OnnxAsrRec`), brojka iza slova je nova riječ („je11" → „je 11"); `doctor.py` prikaže onnx-asr; `mjerenje.yml` → `motori`: whisper skupno / fp32 / int8 + **pravilo za zadano** (≤ 2 boda WER-a, ≥ 2× brže, RAM ≤ 4 GB) u tablici; test kroz pravi onnx-asr sa sićušnim lažnim TDT modelom (#107)
      - M7.5b4b fp32 na dugoj snimci +2,3–2,8 boda od whispera (pravilo ≤ 2; brzina i RAM prolaze; po rečenici samo +1,3) (podijeljeno):
        - [x] M7.5b4b1 gdje se gubi: `--pk-rub`, `--pk-rez pohlepno|tisina` (rez u najdulju stanku), varijante 10/15/20/30/45/60 s i rub 0,5 s u `motori`, tablica „Gdje su pogreške?" (imena, brojke, kratke, ostale, spojene/rastavljene, rub dijela ≤ 1 s prema sredini) i pravilo za svaku pripremu. Kraći dio = više rubova bez konteksta (10 s 18,9 %); **zadano sad dijelovi ≤ 30 s + rez u najdulju stanku: 16,2 % na oba sustava i u oba prolaza (+1,4–1,8 od whispera) → pravilo za zadano prvi put ispunjeno na Linuxu i Windowsu**; 45/60 s i rub 0,5 s lošiji. Ostatak razlike je model: imena 50 % pogrešno (whisper 41 %), brojke, opće riječi (#108)
        - M7.5b4c Parakeet fp32 zadan za dugu snimku (≥ 5 min)? (podijeljeno):
          - [x] M7.5b4c1 Nastavak prekinute transkripcije za `--motor parakeet`: snimka > 7,5 min u ~5-min dijelovima (isti `podijeli`/`_tmp/transkript/` kao whisper), otisak motora, kvantizacije i `--pk-*` postavki (dijelovi whispera i Parakeeta se ne miješaju), model se učita jednom, `--ispocetka`, Ctrl+C; `parakeet.transkribiraj(rec=, pomak=)` (#109)
          - [x] M7.5b4c2 Imena iz rječnika nakon transkripcije: `rjecnik.popravi_imena` (Parakeet i hibrid) — pojmovi s velikim slovom/znamenkom iz rječnika ili `--prompt`, osnova bez kvačica + hrvatski nastavak iz transkripta („Fertelmesu" → „Fertelmešu"), spojeno/rastavljeno, krivo slovo samo u riječi s velikim slovom usred rečenice, nikad samo veliko slovo; `obrada.rjecnik`, `--bez-rjecnika`; `motori`: `skupno-rjecnik` (whisper s imenima kao upitom) + izvedeni `parakeet+imena` / `skupno+imena`, tablica „Rječnik imena" i popis imena koja ostaju kriva. FLEURS (41 ime iz reference kao rječnik): Parakeet imena 50 → 44 % (3 zamjene, sve točne), WER 16,2 → 16,0 %; whisper s imenima kao upitom 41–43 → 24 %, WER 14,5–14,6 → 13,2–13,4 % → s rječnikom razlika raste na +2,5–2,7 boda (#110)
          - [x] M7.5b4c2b Rječnik imena i po izgovoru (FLEURS: imena pogrešno 50 → 35 %, WER 16,2 → 15,3 %, 0 lažnih zamjena na točnom tekstu cijelog testa; s rječnikom +2,0–2,3 boda od whispera s upitom — na granici cilja ≤ 2): `rjecnik.izgovor` (sh/ch/th/ph/kh, w, y, c ispred a/o/u, ee/oo, udvojena slova; „Šekar” → „Shekhar”, „Badja” → „Badya”, „Michael” → „Mitchell”, „Kazablanka” → „Casablanca”), dugo ime (≥ 9 slova, ≤ 1 glas) i na početku rečenice, nikad malim slovom („bulevar” ≠ „Boulevard”); popravljene stare greške: izvedenice („Fertelmešovu” → „Fertelmešu”), ime koje guta susjednu riječ, pojam u drugom padežu („Francusku” → „Francuskom”); `motori`: uz svako krivo ime razlog (`zasto_ne`) i **lažne zamjene na cijelom FLEURS hr testu** (mora biti 0) (#111)
          - M7.5b4c3 Lanac 60 min (`lanac.yml`) s Parakeetom; ako je margina i dalje ≥ 0,2 boda na oba sustava i brzina ≥ 2× → zadano za dugu snimku, whisper ostaje `--motor whisper` i za reel (< 5 min) (podijeljeno):
            - [x] M7.5b4c3a `mjerenje_lanca.py --motor M --usporedi N`: drugi motor na istom stroju prije transkripcije lanca (dodatno); za oba vrijeme, RAM, WER, vremena riječi i ispuštene rečenice naspram reference, karta za 60 min, ubrzanje (pravilo ≥ 2×); `lanac.yml` lanac whisperom + Parakeet fp32 kao usporedba, predmemorija Parakeeta. Prvo mjerenje (17,7 min, AMD EPYC): Parakeet **3,6× brži**, karta za 60 min **12,6 min** (whisper 30,8), ali na sintetskom espeak glasu **ispusti 56 % rečenica** (dijelovi od 30 s bez ijedne riječi) (#112)
            - [x] M7.5b4c3b Sigurnosna mreža za `--motor parakeet`: dio s govorom po VAD-u (≥ 3 s), a bez riječi ili s premalo riječi u sekundi → ponovno whisperom (kao `prazno`/`premalo riječi` iz hibrida); `obrada` broji takve dijelove; mjerenje: sintetski lanac (ispuštene → ~0) i FLEURS (koliko ide whisperu, WER, brzina); uz to `rupa` (≥ 3 s govora bez riječi), whisper samo kad nađe više riječi, Parakeet pušten iz memorije prije whispera, `--bez-mreze` (#114) — FLEURS: 0 od 33 dijela whisperu (oba sustava), sintetski glas: ispuštene 50 → 6 %
            - [x] M7.5b4c3b2 Mreža i za dijelove na drugom jeziku: jaki znakovi `slova`/`rijeci` (≥ 1 s govora) → whisper, njegov tekst vrijedi ako ima ≥ pola riječi; slabi znakovi (imena) i kajkavski ne; `--mreza-bez-jezika`; mjerenje: varijanta `parakeet-mreza-bez-jezika` + lažne uzbune na točnom tekstu FLEURS-a. FLEURS: 1 od 33 dijela whisperu, WER 16,2 → 16,0 % (oba sustava), 4,8× / 3,3× brže od whispera, RAM ≤ 3,0 GB, 4 od 349 točnih rečenica lažno (strana imena s kvačicama); sintetski glas: WER 65 → 61 % / 71 → 65 %, ali ispuštene ostaju 6,1 % (nisu bile „poljski"); `mjeri` timeout 60 → 75 min (#116)
            - [x] M7.5b4c3b3 Preostalih 6,1 % ispuštenih rečenica na sintetskom glasu s punom mrežom (whisper sam 0 %): koje rečenice i zašto — whisper u mreži bez popravka rupa (M7.1d: `nadji_rupe` + ponovno na rupama i za riječi iz mreže), ili rupe < 3 s unutar dijelova koje Parakeet djelomično pokrije; cilj ispuštene ≤ 1 % bez promjene na FLEURS-u. Usput po želji imena s velikim slovom ne broje kao `slova` (Erdoğan, Asunción — 4 lažne uzbune na FLEURS-u) (#117: whisper u mreži stao usred dijela → popravak rupa nakon mreže; ispuštene 6,1 → 0 %, FLEURS isti; lažne uzbune 4 → 1)
            - M7.5b4c3c Dugi **pravi** govor za lanac → odluka o zadanom (podijeljeno):
              - [x] M7.5b4c3c1 `make_epizoda_dugo.py zvuk --govor fleurs` (`make_fleurs_razgovor.py`: FLEURS hr složen u razgovor dvaju glasova, tišina oko snimki obrezana); `lanac.yml` ulaz `govor`, PR vrti 15 min FLEURS-a s Parakeetom u lancu i whisperom kao usporedbom; provjere po glasu na FLEURS-u ⚠️ (glas = spol); tablica: ispuštene rečenice, sigurnosna mreža (#118: 15 min FLEURS, Parakeet 2,7–2,8× brži, WER 11,7 vs 10,8 %, sve provjere ✅ na oba)
              - [x] M7.5b4c3c2 Ručni `lanac.yml` 60 min FLEURS na oba sustava (run 47484664555): Parakeet **2,5× / 4,0×** brži, WER +1,0 / +0,9 boda, RAM 3,0 / 2,9 GB, sve provjere ✅, karta za 60 min **9,0 / 10,5 min** (whisper 17,4 / 29,3) → `--motor auto` zadano (Parakeet za hrvatsku snimku ≥ 5 min na procesoru bez zadanog `--model`, inače whisper; bez onnx-asr / modela → whisper; `SHOFE_MOTOR`; `obrada.izbor`), `doctor.py --brzina` mjeri Parakeet kad je skinut i kartu računa s njim (#119)
          - [x] M7.5b4c2c Preostala kriva imena iz `motori`; samo uz 0 lažnih zamjena na točnom tekstu: kratka imena (2–4 slova) po posve istom izgovoru („Li” → „Lee”, „Cann” → „Kan”, ali „I” ≠ „II”, „Le” ≠ „Lee”) i kratke riječi višerječnih imena zasebno (ne kratice: „AJMO”). FLEURS: imena pogrešno **33,3 → 29,6 %**, WER 15,0 → **14,8 %** (oba sustava), 12 zamjena, sve točne, 0 lažnih na točnom tekstu. Ostatak (prvi glas 9–10, ispušteno, malo slovo, rimski brojevi) je pogreška modela → strop zamjene nakon transkripcije (ODLUKE) (#120)
    - [ ] M7.5b5 fp16 ili fp32 s int8 samo za dekoder/joiner (manje RAM-a, ista točnost?) — samo ako M7.5b4b prođe, a RAM je problem (fp32 vrh 2,6–2,9 GB)
  - M7.5d Buka auta (Sunčani4M se snima u vožnji): drži li `--motor auto` (Parakeet) pravilo za zadano i u buci? (podijeljeno):
    - [x] M7.5d1 `tests/make_buka_auta.py` + `buka.yml`: FLEURS hr + stvarna buka auta (DEMAND TCAR; bez interneta sintetska), SNR u govornom pojasu 300–3400 Hz bez / 10 / 5 / 0 dB, whisper skupno ↔ Parakeet usporedno, zajednička tablica (točnost; brzina ovisi o CI stroju). Rezultat: širokopojasno (TCAR gotovo sav < 300 Hz) ništa se ne mijenja; u pojasu 10 dB whisper 14,4 → 33,5 %, Parakeet 16,2 → 32,7 % (−0,8 boda, pravilo drži); **5 i 0 dB: oba motora 0 riječi — VAD ne nađe govor** (govor −45 dBFS ispod tutnjave 26–31 dB jače) (#121)
    - [x] M7.5d2 Priprema zvuka za transkripciju u buci auta: `transcribe.pripremi_zvuk` — tutnjava (20–250 Hz) ≥ 15 dB jača od govornog pojasa → filtar niskih 200 Hz (24 dB/okt.), tiha snimka (< −35 dBFS) → pojačanje na −23 dBFS; čista snimka ista. `buka.yml` (DEMAND TCAR, 2 prolaza): **10 dB 33,5 / 32,7 → 24,1 / 24,1 %, 5 dB 0 riječi → 37,4 / 40,1 %, 0 dB 0 riječi → 72 / 70 %** (whisper / Parakeet); čisti FLEURS (`motori`) isti (14,5 / 16,0 %) (#122)
    - [x] M7.5d3 Parakeet nakon d2 zaostaje > 2 boda na 5 dB? — `transcribe.snr_procjena` (SNR u govornom pojasu iz snimke, umjereno na FLEURS + TCAR ±0,3 dB) + upozorenje ispod 6 dB; `buka.yml` + razina 7,5 dB i procjena po razini. Mjerenje (4 prolaza): whisper nije dosljedno bolji (7,5 dB +3,0 / +1,9 / −0,8, 5 dB +2,7 / −1,2 / −3,1 / +2,3 — koleba ±4 boda po stroju; 0 dB lošiji) → **motor se zbog buke ne mijenja** (Parakeet ostaje) (#123)
  - [x] M7.5c Whisper na pravom govoru: rupe od 114–130 s i WER 29 % bili su od pretihog testnog govora (M7.5b2) — na izjednačenom FLEURS-u skupno 14,5–14,9 % (po rečenici 14,6 %), 1 rupa od 4 s: zadano za dugu snimku je dobro (#105)

## M8 Točniji hrvatski tekst (SPEC modul 4: „na testnom reelu Marko ispravlja najviše 2 riječi")

Reel (< 5 min), whisper u sigurnosnoj mreži Parakeeta i `--motor whisper` idu whisperom large-v3-turbo: na FLEURS hr ~14,5 % WER-a, tj. desetak i više pogrešnih riječi u minuti čitanog govora — daleko od 2 ispravka po reelu.

- M8.1 Hrvatski whisper: `GoranS/whisper-large-v3-turbo-hr-parla` (Apache-2.0, turbo dotreniran na ParlaSpeech-HR + ~400 h; autor: FLEURS hr 8,66 % naspram 12,73 % za turbo) (podijeljeno):
  - [x] M8.1a Mjerenje u CI-ju (`hr_model.yml`, `tests/pretvori_hr_whisper.py` pretvorba samo u CI-ju, `tests/mjerenje_modela.py` mjere titla): FLEURS hr 10 min, turbo / hr — serijski 14,1 / 14,6 % (Linux), 14,4 / 13,1 % (Windows), skupno 14,5 / 19,8 % i 14,6 / 18,6 % (ispuštene 7–9 %), veliko slovo na početku rečenice 92 → 72 %, izmišljeno „Hvala.", 2× sporiji → **ne prolazi, turbo ostaje** (ODLUKE) (#124)
  - M8.1b / M8.1c (model u proizvodu, epizoda) — otpadaju: model ne prolazi M8.1a. Isto mjerenje za novi hrvatski fine-tune: `hr_model.yml` ručno s `repo`.

## M9 Analiza na pravom govoru (SPEC modul 2: „govornik je točan u 9 od 10 rečenica")

Govornici su dosad provjereni samo na sintetskim glasovima (espeak) i na FLEURS-u (glas = spol, ne osoba).

- M9.1 Govornici na pravim glasovima (podijeljeno):
  - [x] M9.1a Mjerenje: `tests/make_voxpopuli_razgovor.py` (VoxPopuli hr, CC0, parquet s HF-a: dva muška glasa, muški + ženski, tri glasa, `--jedan-dan`, kratki upadi; + buka auta 10 / 5 dB) + `tests/mjerenje_govornika.py` (pravi `govornici.py` bez i sa `--broj`, točnost po rečenici jedan-na-jedan, matrica G × glas) + `govornici.yml`. **Rezultat: ne prolazi.** Bez `--broj` Shofe nađe 3–10 govornika umjesto 2–3 (čisti grozdovi — po većini 98–100 %, jedan-na-jedan 61–91 %); s `--broj` 2m 100 %, 3 glasa 98 %, buka 10 dB 96 %, ali **mz 52 % i 2m_dan 69 %: sve rečenice u jednom G-u**, drugi G dobije samo komadić (izdvojenica); buka 5 dB 89 % (#125)
  - [x] M9.1b Grupiranje glasova u `govornici.py` (M9.1a ne prolazi): (1) grozd s premalo govora (komadić < ~3 s / < 2 % govora) nije govornik — njegovi odsječci idu najbližem velikom grozdu; (2) `--broj N`: prvo sitnije grupiranje (bez zadanog broja), pa spajanje grozdova po prosječnom glasu (težina = trajanje) do N, bez izdvojenica — da jedan čudan komad ne postane „drugi čovjek"; (3) bez `--broj`: spajanje grozdova čiji su prosječni glasovi bliži od praga (umjeriti na `govornici.yml`: 2m/mz/3, `_dan`, buka). Provjera: `govornici.yml` na PR-u (cilj ≥ 90 % i točan broj na svim snimkama s `--broj`, bez `--broj` barem točan broj na 2m/mz/3), espeak testovi (`test_govornici.py`) i lanac ne smiju pasti — **Rezultat: prolazi.** S `--broj` sve snimke ✅ (98–100 %), bez `--broj` točan broj i 98–100 % na 2m/mz/3/2m_dan/buka; mz_dan bez `--broj` 3 / 2 (G3 od 7 s, rečenice 100 %); SPOJI 0,6 usred razmaka spajanja istog (≥ 0,77) i različitih (≤ 0,45) (#126)
- [x] M9.2 Govornici na satu razgovora (kao epizoda Sunčani4M): posao `sat` u `govornici.yml` — 60 min, 2m, 3 glasa, 2m + buka auta 10 dB; glasovi iz VoxPopuli test + dev (`validation`) + prve train datoteke (2,2 GB; u test dijelu glas ima najviše 12–22 min); točnost po trećinama, komadići, RAM. **Rezultat: s `--broj` sve ✅** (2m 98 %, 3 glasa 95 %, buka 10 dB 96 %; trećine 93–98 %, ne kvari se kroz sat); **bez `--broj` 3 glasa 4 / 3 ❌** — preostao grozd od ~20 s istog čovjeka (sličnost 0,52, odmah iznad granice komadića 20 s); kratki upadi 60–81 %; 19× stvarno vrijeme, RAM 0,8–0,9 GB (#127)
  - [x] M9.2b Mali grozd na dugoj snimci (bez `--broj`): grozd ispod 2 % govora (bez granice od 20 s) spaja se s drugim već od sličnosti 0,45 (`SPOJI_MALI`), veliki i dalje od 0,6; nova varijanta `2m_gost` (gost, treći muški glas, ~45 s u satu). **Rezultat: sve ✅ bez i sa `--broj`** — 3_sat 4 / 3 → **3 / 3, 95 %** (spojen komad istog čovjeka, 0,52), 2m_gost_sat **3 / 3, 98 %** (gost 46 s ostao, 0,35), 2m 98 %, buka 10 dB 96 %; 10-min snimke nepromijenjene (#128)

## M10 Montaža po naredbi na pravom govoru (SPEC modul 3: „automatski makne pauze, poluglasove i ponovljene pokušaje")

`plan.py` (ponovljeni pokušaji po tekstu) provjeren je samo na izmišljenom transkriptu i espeak glasu.

- M10.1 Ponovljeni pokušaji na pravom govoru (podijeljeno):
  - [x] M10.1a Mjerenje: `tests/make_pokusaji.py` (FLEURS hr: lažni početci, dva početka, cijela rečenica dvaput; pokušaj = drugo čitanje iste rečenice; + reel s istom snimkom) + `tests/mjerenje_pokusaja.py` (pravi transcribe.py + plan.py, ocjena po zvuku iz `render.build_cuts`; `izvoz`/`uvoz` paketa transkripata iz loga CI-ja) + `pokusaji.yml`. **Rezultat: ne prolazi** — 5 reelova (16 min), 50 pokušaja: izbačeno **17 (34 %)**, u videu se čuje dvaput **31**; krivo izbačenih misli 0 / 62. Glavni uzrok: whisper rečenicu zapiše **jednom** — riječi stavi na lažni početak, a ponovljeni dio „sakrije" u jednu predugu riječ („no" 22,1–26,4 s): **28 riječi > 1,5 s, 27 od njih u pokušajima**, nijedna drugdje; plan.py ponavljanje u tekstu ni ne vidi. Dvaput cijela rečenica 6 / 7 izbačeno (#129)
  - [x] M10.1b Skriveni govor: riječ dulja od 1,5 s → taj dio zvuka (od kraja prethodne do početka sljedeće riječi) whisper prepiše ponovno, zasebno; ≥ 2 nove riječi je zamijene (`transcribe.popravi_skriveno`, zaštita od petlje i ponovljenog upita, `--bez-skrivenog`). **Rezultat (`pokusaji.yml`, isti reelovi kao #129):** preduge riječi 28 → 3 (27 zamijenjeno s 266 riječi), pokušaja izbačeno **34 % → 64 %**, u videu dvaput **31 → 16**, krivo izbačenih misli 1 / 62 (2 %); transkripcija reela ~+40 s (3 min reel: 110–125 s naspram 61–85 s na CI-ju). Ponavljanje se sad vidi u tekstu → ostatak je na plan.py (M10.1c) (#130)
  - [x] M10.1c Ponovljeni pokušaj po riječima (`plan.find_retakes`): za svaku riječ najbliži raniji isti početak (3 riječi, jedna smije biti kriva, ≥ 6 slova, isti govornik, ≤ 40 riječi / 30 s) i sličan nastavak (LCS > 0,6); mekana usporedba riječi („uključuju"/„vključuju", „22"/„22h", ne „riječ1"/„riječ8"); pomaknute kopije se preskaču; `split_segments` dijeli odsječke na pokušajima (isti brojevi u analyze.py). **Rezultat (`pokusaji.yml`, pravi whisper, isti reelovi):** izbačeno **64 % → 92 % (46 / 50) ✅**, u videu dvaput **16 → 2**, krivo izbačenih misli **2 / 62 (3 %) ✅**; nijedan nađeni pokušaj u čistom govoru. Ostala 4 + obje krivo izbačene misli su whisper: **ponovno uzimanje uopće nije zapisano** (rupa bez riječi 3–7 s iza pokušaja → izreže se kao stanka, a ostane pokušaj), whisper zapisao rečenicu jednom bez preduge riječi, krivo čuo lažni početak (#131)
  - [x] M10.1d Rupa iza pokušaja: uzrok — popravak rupa ide prije skrivenog govora, kad je ponovljeni dio još pokriven predugom riječi; whisper ga pri ponovnom prepisivanju opet zapiše samo jednom i pravo ponovno uzimanje ostane bez riječi (3–7 s). `transcribe.skriveno_i_rupe`: u zamijenjenim dijelovima još jednom rupe (≥ 1,2 s govora bez riječi) + drugi krug predugih riječi samo ondje; susjedne preduge riječi u jednom dijelu (bez „Pamela Pamela"). **Rezultat (`pokusaji.yml`, isti reelovi):** izbačeno **92 % → 98 % (49 / 50)**, u videu dvaput **2 → 0 ✅**, krivo izbačenih misli **2 → 0 / 62 ✅**; rupe nakon zamjene 4 → +36 riječi (#132)
- M10.2 Naredbe po sadržaju na pravom govoru (SPEC modul 3: „9 od 10 naredbi po sadržaju pogodi pravi dio na testnim snimkama"): dosad provjereno na izmišljenom transkriptu (`naredbe_sadrzaj.json`) (podijeljeno):
  - [ ] M10.2a Mjerenje: reel od FLEURS hr (pravi whisper) + 10–20 naredbi po sadržaju s točnim dijelom iz reference („izreži dio gdje pričam o …", „makni rečenicu o …", „zadrži samo dio o …"), kroz isti put kao Claude (citat iz transkripta → alat provjeri citat i reže po riječima); ocjena po zvuku kao u `pokusaji.yml`
