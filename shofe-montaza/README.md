# Shofe montaža

Ti snimaš, Claude montira. Ubaciš sirove klipove s mobitela, napišeš "montiraj ovo" i dobiješ gotov reel: izrezane pauze, poštapalice i loše pokušaje, titlove na hrvatskom riječ po riječ, zumove, korekciju boje, naslov na početku i glazbu koja se sama stiša kad pričaš.

Sve radi na tvom računalu: transkripcija je besplatna i bez interneta (nakon prvog skidanja modela).

## Instalacija (Windows, jednom)

**Jednim retkom (preporučeno):** Start → upiši `PowerShell` → otvori **Windows PowerShell**, zalijepi ovo i pritisni Enter:

```
irm https://raw.githubusercontent.com/fertelmesh/shofe-montaza/main/instaliraj.ps1 | iex
```

Skine najnoviji Shofe, instalira Python (ako ga nema), ffmpeg i transkripciju i kopira skill u `%USERPROFILE%\.claude\skills\shofe-montaza`. Traje nekoliko minuta. Kad na kraju piše zeleno „Gotovo”, zatvori i ponovno otvori Claude desktop.

**Ili iz ZIP-a:**

1. Skini [ZIP](https://github.com/fertelmesh/shofe-montaza/archive/refs/heads/main.zip). Desni klik na njega → **Svojstva** (Properties) → pri dnu označi **Deblokiraj** (Unblock) → U redu. Bez toga Windows zna zaustaviti INSTALIRAJ.bat jer je „s interneta”.
2. Desni klik → **Izdvoji sve** (Extract All), pa u mapi `shofe-montaza` dvoklik na **INSTALIRAJ.bat**.
3. Zatvori i ponovno otvori Claude desktop.

Treba ti Claude desktop s plaćenim planom (Pro je dovoljan) i Code dio aplikacije.

**Koji Python?** Ne moraš birati. Shofe radi s Pythonom 3.11–3.14, a INSTALIRAJ.bat sam nađe takav ili instalira 3.14 (0.99.80). Ako već imaš Python 3.15 (python.org ga nudi od listopada 2026.), može ostati: jedan paket za transkripciju za njega još ne postoji, pa Shofe uz njega dobije svoj 3.14 i sam ga koristi. Ako ti je instalacija prije završavala crvenim „Nešto nedostaje”, samo opet pokreni novi INSTALIRAJ.bat.

**Nova verzija Shofea:** isti redak u PowerShellu (ili novi ZIP i opet dvoklik na **INSTALIRAJ.bat**) — prepisat će stari skill i nadograditi pakete. Koju verziju imaš piše u prvom retku provjere (ili reci Claudeu „koja je verzija Shofea"). Ako na kraju instalacije piše crveno „Nešto nedostaje", zatvori prozor i pokreni instalaciju još jednom. Ako opet piše isto, slikaj prozor i pošalji sliku Claudeu.

**Piše „Windows ga ne pušta (Smart App Control)”?** Na nekim računalima s Windowsom 11 uključena je zaštita Smart App Control: ne pušta programe bez digitalnog potpisa ako ih Microsoft ne poznaje. ffmpeg i većina dijelova za transkripciju nemaju potpis, pa ih zna zaustaviti (0.99.83 to prepozna i kaže; prije je pisalo da „nisu instalirani”). Pojedini program se ne može dopustiti, pa Shofe na takvom računalu radi tek kad tu zaštitu isključiš: Start → upiši `Windows Security` → App & browser control → Smart App Control settings → Off, pa opet pokreni instalaciju. To je tvoja odluka, jer zaštita prestaje raditi za cijelo računalo; antivirus (Microsoft Defender) ostaje. Ponovno se može uključiti samo na novijem, ažuriranom Windowsu 11.

## Korištenje

U Claude desktopu otvori **Code**, odaberi mapu u kojoj su klipovi i napiši npr.:

- `montiraj ovo` (Claude sam bira stil)
- `montiraj klipove 1-3 u stilu podcast, hook neka bude "Zašto klima smrdi"`
- `napravi YouTube video 16:9 iz ovih snimki, stil čisto`
- `dodaj glazbu C:/Glazba/ljeto.mp3`

Prvi put se skida model za tekst (~1,6 GB), pa traje dulje — vidi „Prvi put: što se skida”. Poslije reel od minute traje 1–3 minute, uz to što Claude čita i ispravlja.

**Ako Claude ne krene sa Shofeom**, napiši `/shofe-montaza` pa svoj zahtjev. Isto pomaže u jako dugom razgovoru, kad Claude počne zaboravljati korake: ono što je već napravljeno sačuvano je u mapi projekta.

### Prvi put: što se skida

Sve je besplatno i skida se samo jednom; poslije montaža radi bez interneta. Izmjereno na svježem Windowsu (0.99.81):

| Kada | Što | Skidanje | Na disku |
|---|---|---|---|
| INSTALIRAJ.bat | Python paketi, preglednik za grafiku | ~300 MB | ~1 GB |
| Prvi reel | tekst (whisper), buka auta, smijeh | ~1,75 GB | ~1,65 GB |
| Prva epizoda | tekst epizode (Parakeet), tko govori, pjesme | još ~2,7 GB | još ~2,6 GB |
| Epizoda prije ijednog reela | sve gore zajedno: whisper provjerava mjesta gdje je Parakeet nesiguran | ~4,4 GB | ~4,3 GB |

INSTALIRAJ.bat po potrebi skine i Python, ffmpeg i Node.js (to nije u tablici).

- **Koliko traje:** 1,6 GB je na internetu od 50 Mbit/s oko 5 minuta, na 20 Mbit/s oko 11 minuta. Claude ti kaže koliko još.
- **Prekinulo se?** Reci Claudeu da nastavi, ili opet napiši isto. Veliki modeli nastave od mjesta gdje su stali (prije 0.99.81 sve je kretalo ispočetka).
- **Sve unaprijed**, npr. navečer ili prije puta: reci Claudeu „skini sve modele unaprijed” (`python doctor.py --preuzmi sve`, ~4,4 GB). Samo za reel: `--preuzmi reel`.
- **Slobodnog mjesta** neka bude barem 6 GB. Kad ga nema dovoljno za veliki model, Shofe to kaže prije skidanja.

**Novo: „35 mm” i „100 m” ostaju u videu.** Shofe sam izbacuje poluglasove („eee”, „mmm”, „hm”). Jedinica iza broja („objektiv je 35 mm”, „trčao je 100 m”) i inicijal („M. Horvat”) zapisani su istim slovima, pa ih je prije izbacivao kao poluglas — i s njima pola sekunde govora („milimetara”). Sad ostaju; pravi „mmm” i „eee” i dalje idu van.

**Novo: klipovi s mobitela i kamera.** Shofe smo provjerili na datotekama kakve daju iPhone (HDR, uspravno, 60 sl/s), Android (promjenjiv broj sličica, HDR10), Insta360 izvoz, GoPro, kamera (4:2:2 10-bit, 50 i 120 sl/s), MKV, video bez zvuka i zasebni zvuk (WAV 24-bit i 32-bit float, M4A, MP3) — sve se učita samo, okrenuto kako treba. Dvije stvari su popravljene:
- **Reel iz više klipova više ne gubi sinkronizaciju.** Prije je zvuk na svakom spoju klipova kasnio ~20 ms više, pa je u reelu od 10 klipova na zadnjem klipu kasnio za usnama desetinku sekunde. Sad je slika = zvuk na svakom spoju (u mjerenju najviše 7 ms). Ako na **starom** projektu pokreneš „kadar prati govornika” (`kadar.py`), Shofe će reći da ponoviš transkripciju — stari tekst je pratio zvuk koji je kasnio.
- **HDR snimke s iPhonea (i Samsunga) više nisu tamne.** Prije je HDR video u Shofeu bio za trećinu tamniji (bijela kao svijetlosiva). Sad su sjene i srednji tonovi isti kao na mobitelu, bijela gotovo puna, a nebo i lampe svjetliji od bijele i dalje imaju oblik (nisu jedna ravna bijela ploha). Isto vrijedi za naslovnu sličicu.

**Novo: iPhone HDR kamera u podcastu više nije isprana.** Kad epizodu snimaš s više kamera, Shofe kadrove slaže iz originalnih snimki kamera — i tu HDR snimka s iPhonea ili Samsunga sad dobije iste boje kao na mobitelu. Prije su kadrovi s HDR kamere bili sivkasti i blijedi (zelena je postala maslinasta, koža siva), pa se ta kamera vidno razlikovala od ostalih. Isto vrijedi za uspravne isječke za mreže, provjeru sinkronizacije, tvoju špicu ako je snimljena mobitelom u HDR-u i video pozadine iza osobe. Na starom projektu samo ponovo pokreni „režiju” — Shofe sam ponovo složi kadrove s HDR kamere, ostali ostaju kakvi jesu.

Duga snimka (epizoda, snimka od 5 minuta naviše) transkribira se **skupno**: Shofe obrađuje nekoliko dijelova govora odjednom i iskoristi sve jezgre procesora (koliko brzo na tvom laptopu, Shofe ispiše na kraju; na procesoru je skupno otprilike jednako brzo kao serijski, ali rjeđe preskoči rečenicu).

Whisper ponekad tiho preskoči nekoliko rečenica zaredom. Zato Shofe nakon transkripcije provjeri ima li govora za koji nema teksta i te dijelove prepiše još jednom — u ispisu to izgleda kao `Popravak: 2 dio(va) govora bez teksta (11 s)` pa `+31 riječi`. Traje nekoliko sekundi i ne moraš ništa raditi. Slično i kad ponoviš početak rečenice: whisper ga zna „progutati“ u jednu predugu riječ, pa Shofe takvu riječ posluša još jednom i upiše što je stvarno rečeno (`Popravak: 2 preduge riječi … → 9 riječi`) — tek tako se ponovljeni pokušaj vidi i može izrezati. Od 0.99.82 to radi samo kad u tom dijelu stvarno ima više govora: riječ koju je whisper samo razvukao preko stanke ostaje kakva je bila (prije je „Policijski inspektor“ u snimci iz auta znalo postati „Politys 15 inspektor“). Od 0.99.84 u titlu više ne ostaje ni komadić izmišljene fraze s YouTubea („… velika **što pratite** Civilizacija …“), a točna riječ koju je ta fraza istisnula vrati se natrag. Ako pritom opet ostane govor bez teksta (najčešće baš tvoje pravo, zadnje uzimanje), Shofe i taj dio prepiše još jednom, da se ne izreže kao stanka. Novo: whisper zna tvoj ponovni početak zapisati dvaput, drugi put kao riječi „bez trajanja” (sve u istom trenutku) — Shofe ih izbaci (`Izbačeno 7 riječi bez trajanja …`), pa se više ne događa da s pokušajem ode i početak tvoje prave rečenice. Ponovljeni početak Shofe sad traži riječ po riječ: i kad nakon lažnog početka nisi napravio stanku („Na posljedku, mnoge male… Na posljedku, mnoge male mačke…“), izbaci se prvi pokušaj, a ostane zadnji. Novo: i kad whisper u jednom čitanju dvije riječi zapiše kao jednu („Tanji je …” pa „Tanije …”), izbaci se cijeli prvi pokušaj — prije je znalo ostati „Tanji je” iz pokušaja spojeno s ostatkom zadnjeg. Novo: i kratak ponovljeni početak (pola sekunde do sekunde, npr. „Prekid spavanja… Prekid spavanja je česta pojava“) koji whisper zapiše samo jednom Shofe sad posluša još jednom (`Kratke rupe (0,5–1,2 s): +2 riječi …`), pa se pokušaj vidi i izreže. Uzima samo ono što se jasno čuje i u čemu je whisper siguran — izmišljene fraze iz tišine poput „Hvala što pratite.“ ne ulaze u titlove. Novo: whisper zna takvu frazu („Hvala što pratite kanal.“) napisati i usred teksta, preko odrezanog kraja pokušaja — Shofe taj dio posluša još jednom pa frazu zamijeni onim što se stvarno čuje ili je izbaci (`Izmišljotine („Hvala što pratite kanal.“): 1 — 1 izbačeno.`). Ako tvoju pravu odjavu („hvala što pratite“) izgovoriš jasno, ona ostaje; ako ti ipak nestane iz titlova, javi. Umjesto svake rečenice vidiš tijek, npr. `[ 40 %] 24:00 od 60:00 · još ~18 min`, a na kraju koliko je trajalo i procjenu za epizodu od sat vremena na tvom laptopu. Ako laptopu ponestane memorije, Shofe sam nastavi sporijim načinom. Kad radiš još nešto teško uz transkripciju (npr. DaVinci), reci „transkribiraj serijski“ — sporije, ali troši najmanje memorije.

**Govornici u buci auta** (0.99.52, prosinac): kad u snimci motor i cesta tutnje jače od govora, Shofe za prepoznavanje govornika (ne za video!) odreže najniže tonove i oduzme stalnu buku, pa lakše čuje tko govori. Na snimljenom sastanku četvero ljudi s bukom auta duge rečenice imaju točnog govornika 64 → 80 % (najtiši sudionik 17 → 70 %), na satu razgovora dvojice u buci auta kratki odgovori 70 → 78 %. Na snimci bez tutnjave ništa se ne mijenja. Ako ti se na snimci iz auta govornici čine lošiji nego prije, reci Claudeu — staro je `SHOFE_GOVORNICI_PRIPREMA=0`.

**Tekst iz auta u vožnji: Shofe bolje čuje gdje se govori** (0.99.55, prosinac): kad u snimci motor i cesta tutnje jače od govora, Shofe sad govor *traži* u zvuku iz kojeg je oduzeta stalna buka auta (isto čišćenje kao kod govornika), a sam tekst i dalje prepoznaje iz neočišćenog zvuka. Na snimljenom razgovoru četvero ljudi s bukom auta napiše oko 6 % više izgovorenih riječi, a na hrvatskom čitanom govoru u buci pogrešaka je malo manje (oko pola do jednog boda), ne više. U ispisu piše `Govor u buci: govor se traži u zvuku s oduzetom stalnom bukom …`. Na snimci bez tutnjave ništa se ne mijenja. Ako ti se tekst snimke iz auta učini lošiji nego prije, reci Claudeu — staro je `SHOFE_PREPOZNAVANJE_BUKA=0`.

**Titl isječka iz epizode: drugi slušatelj** (0.99.79, prosinac): epizodu Shofe prepisuje Parakeetom, a reel sluša dvama motorima (whisper i Parakeet) — gdje čuju različito, Claude zna gdje pogledati kad ispravlja titl. Sad i isječci iz epizode dobiju drugog slušatelja: kad odobriš isječke, prije montaže whisper posluša **samo te isječke** (svaki ±1 s, model se učita jednom — oko 10–40 sekundi po isječku na procesoru s 4 jezgre, Shofe ispiše vrijeme), a ne cijelu epizodu. Tekst ostaje Parakeetov; whisper samo označi mjesta gdje je čuo drukčije (`[whisper: „Sengensku” → „šengensku”]`), a Claude na svakom odluči po cijeloj rečenici. Mjesta gdje je Parakeet bio posve siguran Shofe ne označava (tu je gotovo uvijek Parakeet bio u pravu), pa je krivih tragova trećina od prije. Naredba je `isjecci.py … slusaj` (Claude je sam pokrene); ako ti je važnija brzina od točnosti titla, reci mu da je preskoči (`SHOFE_SLUSATELJ_ISJECAKA=0`).

**Isječci iz epizode: jedan isječak = jedna tema** (0.99.78, prosinac): teme koje Claude zapiše za snimku (isto što postanu poglavlja na YouTubeu) sad su čvrsta granica isječka — Shofe predlaže isječke samo unutar jedne teme, a preko granice teme tek kad unutar tema više nema mjesta (i tada s nižom ocjenom). Prije je takav isječak dobio tek malu kaznu, pa je u buci auta prošao prijedlog koji na kraju ima 6 sekundi govora sljedećeg čovjeka. Na 25 minuta Sabora s bukom auta dobrih prijedloga po pravilima 6 → 7 od 10, a s temama koje su napisali pravi Claude agenti u tišini 7–8 → 9 od 10; nigdje gore. Kad Claude sam pomakne granice isječka preko svoje teme, Shofe ga upozori. Claude je dobio i uputu da novi govor drugog čovjeka (odgovor u raspravi, dva monologa zaredom) počne kao nova tema.

**Isječci iz epizode iz auta: rečenica ne završava s „na.”** (0.99.77, prosinac): u buci auta Shofe češće „čuje” točku usred rečenice („… potvrđuje se ugovor između. Vlade Republike Hrvatske …”, „Gubi pravo na. Na raspravu …”), pa je isječak znao početi ili završiti usred misli. Sad točka iza prijedloga ili veznika („na”, „između”, „i”, „ali”, „jer” …) nije kraj rečenice, pa isječak tu ne počinje ni ne završava. Na 25 minuta Sabora s bukom auta lažnih krajeva rečenice 32 → 29, a dobrih prijedloga po pravilima 3 → 4 od 10; bez buke ništa se ne mijenja. Ostale lažne točke model zapiše jednako sigurno kao prave (izmjereno), pa ih Shofe sam ne može razlikovati — Claude to vidi u tekstu.

**Isječci iz epizode: jedan isječak = jedan čovjek s jednom mišlju** (0.99.76, prosinac): kad Shofe zna tko govori (Claude pokrene „tko govori” za svaku snimku s više ljudi), isječak koji s duljeg govora jednog čovjeka prelazi na govor drugoga više se gotovo ne predlaže — to su dvije misli, i kad pričaju o istoj temi. Pitanje i odgovor te kratke upadice u razgovoru ostaju kao prije. U tekstu isječka koji Claude ocjenjuje sad piše `[G1] … [G2] …` (ili vaša imena) gdje se mijenja glas, a ako sam napravi takav isječak, Shofe ga upozori. Na 25 minuta Sabora, kad su govornici točno označeni: prijedloga preko dva govora 5 → 0 od 10 (u buci auta 4 → 0), dobrih po pravilima 4 → 9 (u buci 3 → 7). Radi samo koliko dobro Shofe razazna govornike — u jakoj buci auta dio rečenica ostane bez govornika i tada pomaže manje.

**Namjerno ponavljanje više se ne reže** (0.99.75, prosinac): kad završiš rečenicu i iduću namjerno počneš istim riječima („… nego o najmu stana. Najam stana je nešto što …”), Shofe je to znao shvatiti kao krivi početak i izbaciti „najmu stana.”, pa bi u videu i titlu ostalo „nego Najam stana je …”. Sad takav kraj rečenice ostaje. Ako zapneš i ponoviš iste riječi u istom obliku („nije platio. Nije platio …”), to se i dalje izbacuje. Na snimci Sabora (25 min) vraćena oba takva mjesta, svih pet pravih ponavljanja i dalje izbačeno; na svim ostalim testnim snimkama ništa se ne mijenja.

**Reel iz auta: radio u stanci ne ulazi u titl** (0.99.74, prosinac): kad u autu između tvojih rečenica svira radio (pjesma s pjevačem), drugi slušatelj (Parakeet) je znao pjevanje „čuti” kao riječi („Señor Besha.”) i staviti ih u titl, pa bi i komad pjesme ostao u reelu. Sad Shofe riječi drugog slušatelja iz takve stanke uzme samo ako je barem jedna sigurno prepoznata — iz pjesme nije, iz pravog govora (tvoj ponovljeni početak koji whisper nije zapisao) jest. Na 5 reelova iz auta s pjesmama u dugim stankama: 0 riječi iz pjesme u titlu, od stanke u reelu ostane najviše 0,3 s, i kad uz glasan radio u leru bruji motor. U ispisu piše `Drugi slušatelj: N stanki whispera s nesigurnim riječima ostaje bez riječi …`. Staro: `SHOFE_DRUGI_RUPE=0` isključi cijeli dodatak riječi iz stanki.

**Reel iz auta u jakoj buci: krivi početci se i dalje izbacuju** (0.99.73, prosinac): kad motor tutnji skoro glasno kao tvoj glas, whisper isti početak rečenice zapiše svaki put drukčije pa ne vidi da si krenuo ispočetka. Shofe sad ponavljanje traži i u tekstu koji je čuo drugi slušatelj (Parakeet) — on griješi na drugim mjestima. U `transcript.txt` takav izbačen dio ima oznaku „(auto, čuo Parakeet)”. Na 5 reelova iz vrlo bučnog auta izbačeno 49 od 50 krivih početaka (prije 44), u tišini 50 od 50 (i „Ovo nije zbogom.” koji je dosad ostajao), nijedan dobar dio rečenice nije izbačen. Ako ti ipak izbaci nešto što treba ostati, u `edit.json` stavi tom odsječku `"zadrzi": true`; `SHOFE_DRUGI_POKUSAJI=0` isključi.

**Reel iz auta: i „H Hvala što” nestaje iz titla** (0.99.72, prosinac): kad whisper uz frazu s YouTube titlova napiše i odsječen početak riječi („Hvala što pratite kanal, H Hvala što ugljika.”), Shofe i taj komadić smatra dijelom fraze, pa Parakeet na tom mjestu stigne čuti pravu riječ („… smanjuje emisiju ugljika.”). Na 4 pokretanja istih 5 reelova iz auta (10 dB) sada nijedna takva fraza u titlu i 50 od 50 krivih pokušaja izbačeno.

**Reel iz auta: bez „Hvala što pratite kanal” u titlu** (0.99.71, prosinac): u buci auta whisper ponekad preko tvog govora napiše frazu s YouTube titlova („kanal i Hvala što pratite”, „što pratite kanal.”). Ako je na laptopu Parakeet (drugi slušatelj), Shofe takvu frazu sad zamijeni onim što je Parakeet na tom mjestu čuo (u ispisu `Drugi slušatelj: 1 whisperova izmišljotina s YouTube titlova zamijenjena …`; u `transcript.txt` te riječi imaju oznaku `[čuo samo Parakeet: …]`). Kad ti stvarno kažeš „hvala što pratite”, čuju to oba i ostaje. Na 5 reelova s bukom auta fraza je nestala iz titla na oba reela gdje je bila, a krivi pokušaj koji je zbog nje ostajao u videu sad ispadne (49 → 50 od 50); u tišini i na ostalim snimkama sve isto. Staro ponašanje: `SHOFE_DRUGI_IZMISLJOTINE=0`.

**Reel iz auta: zadnja dva kriva pokušaja koja su ostajala u videu** (0.99.70, prosinac): (1) u buci auta whisper zna ponovni početak rečenice zapisati kao „Hvala i Hvala i Hvala i …” (fraza s YouTube titlova u petlji) — tada Shofe nije vidio ponavljanje, krivi pokušaj je ostao, a „Hvala i …” išlo u titl. Ako je na laptopu Parakeet (drugi slušatelj), Shofe takvu petlju sad zamijeni onim što je Parakeet na tom mjestu čuo (u ispisu `Drugi slušatelj: 1 whisperova petlja zamijenjena …`; pravo ponavljanje koje čuju oba ostaje; staro je `SHOFE_DRUGI_PETLJE=0`). (2) Kad dvaput krivo kreneš, a drugi pokušaj je kraći od prvog („Ako znate neki romanski jezik, … naravno ako znate neki, … naravno ako znate neki romanski jezik, lakše …”), sad ispadnu oba. Na 5 reelova s bukom auta krivih pokušaja izbačeno je 48 → 50 od 50; u tišini, na govoru iz Sabora i na 26 min VoxPopulija posve isto kao prije.

**Priprema za titl iz auta: treći „slušatelj” Canary — zasad ne treba ništa** (0.99.67, prosinac): u buci auta ostaju riječi koje ni whisper ni Parakeet ne čuju točno. NVIDIA-in model Canary u našem mjerenju trećinu takvih riječi čuje točno. Shofe ga sad zna skinuti (`python doctor.py --preuzmi canary`, ~1,4 GB, jednom, s provjerom kontrolnih suma), ali **montaža ga ne koristi**. Izmjerili smo (M21.2c2a, prosinac) koliko bi pomogao: s njegovim oznakama Claude u titlu iz auta ostavi tek ~0,4–0,8 krive riječi u minuti manje (otprilike jednu riječ po reelu od 2 minute), a reel bi trajao ~20 s dulje — premalo da bi ga Shofe uključio. Pravi test bit će tvoja snimka iz auta (#253, #270). Dok ga nemaš, provjera piše `[--] canary: Canary nije preuzet` — to nije greška. Licenca modela je CC BY 4.0 (© NVIDIA), zapisana uz model. Od 0.99.68 Shofe skida samo točno ono izdanje koje je provjereno (kontrolna suma popisa zapisana je u kodu), a skidanje je isprobano na čistom Linuxu i Windowsu. Ta proba je otkrila grešku: na procesorima bez „VNNI” int8 naredbi (npr. stariji AMD Ryzen / EPYC, Intel prije 11. generacije) prvo izdanje pisalo je besmislice. **Od 0.99.69 Shofe skida popravljeno izdanje v2**, provjereno prije objave na procesorima s VNNI-jem i bez njega (na oba čuje trećinu riječi koje whisper i Parakeet promaše), pa ga **smiješ skinuti** ako želiš — ali ne treba, montaža ga ne koristi. Ako si skinuo staro izdanje, provjera ti napiše da mapu `canary-int8pc-v1` možeš obrisati (~1,4 GB).

**Epizoda iz auta: čišćenje buke samo na dovoljno brzom računalu** (0.99.66, prosinac): probali smo sat epizode iz auta s 0.99.65 na dva jednaka procesora. Tekst je bolji (krivih riječi 19,8 → 18,4–18,7 %), a govornici, kamere, pjesma i poglavlja isti. Ali na sporijem od njih prvi prijedlog montaže stigao je za 21 minutu umjesto 20, jer čišćenje traje dulje baš na sporijim računalima. Zato je granica sad 6 % trajanja snimke (za sat ~3,6 min čišćenja): brže računalo i dalje čisti, sporije radi kao prije 0.99.65. Reel (do 15 min) se ne mijenja.

**Epizoda iz auta: i sat razgovora dobije čišćenje buke** (0.99.65, prosinac): čišćenje buke auta iz 0.99.63 (DPDFNet2, pola očišćenog i pola izvornog zvuka) dosad je radilo samo na snimkama do 15 minuta, jer je za sat epizode bilo presporo. Otkad čisti na više jezgri, sat zvuka očisti se za nekoliko minuta, pa ga sad dobije i epizoda iz auta. Prije toga Shofe u sekundi-dvije izmjeri koliko brzo tvoje računalo čisti i uključi ga samo ako čišćenje stane u 6 % trajanja snimke (za sat najviše ~3,6 minuta; do 0.99.65 bilo je 8 %), da prvi prijedlog montaže epizode stigne za 20 minuta. U ispisu piše `Uklanjanje buke (dpdfnet2) za 60 min snimke: procjena … min na ovom računalu (granica 3,6 min) → čistim modelom.` (ili `presporo …` — tada je sve kao prije). Na snimci bez tutnjave ništa se ne mijenja. Ako ti se tekst epizode iz auta učini lošiji nego prije, reci Claudeu — staro je `SHOFE_CISCENJE_DUGO=ne`.

**Reel iz auta: brže čišćenje buke i manje ispravaka u titlu** (0.99.64, prosinac): čišćenje buke auta iz 0.99.63 sad radi na više jezgri odjednom — isti zvuk, a 2–4 puta brže (reel od 2 minute čeka se još samo nekoliko sekundi za čišćenje; prepoznavanje iz pomiješanog zvuka i dalje je malo sporije). Izmjereno na pet reelova iz auta s ponovljenim pokušajima: nakon Claudeova ispravka u titlu ostaje oko 4 krive riječi u minuti umjesto oko 7 (prije 0.99.63), a svi ponovljeni pokušaji izrezani su.

**Reel iz auta: tekst iz buke čišći** (0.99.63, prosinac): kad u kraćoj snimci (reel, isječak — do 15 minuta) motor i cesta tutnje jače od govora, Shofe sad buku auta uklanja malim modelom umjetne inteligencije (DPDFNet2, 10 MB, skine se jednom) i prepoznaje tekst iz mješavine pola očišćenog i pola izvornog zvuka. Na hrvatskom čitanom govoru s pravom snimkom buke auta pogrešnih riječi je manje: kod umjerene buke malo (pola boda), kod jake buke 2–6 bodova. Čišćenje traje otprilike desetinu trajanja snimke (reel od 2 minute ~10–20 sekundi dulje). Epizode (dulje od 15 minuta) i snimke bez tutnjave ostaju kao prije. U ispisu piše `Govor u buci: … (pomiješan s 50 % izvornog) [model dpdfnet2]`. Ako ti se tekst reela iz auta učini lošiji nego prije, reci Claudeu — staro je `SHOFE_CISCENJE_MODEL=spektar`.

**Reel iz auta: krivi pokušaj se prepozna i kad ga whisper iskrivi** (0.99.61, prosinac): u buci auta whisper istu rečenicu dvaput zapiše različito i s drugim razmacima („da bi sustav” / „dapis ustav”, „Divlja djeca” / „Divja dieća”), pa Shofe nije vidio da je to isti početak i krivi pokušaj je ostao u videu. Sad pokušaj uspoređuje i slovo po slovo (samo dulje pokušaje, od ~6 riječi naviše, da kratke slične fraze u govoru — „koje dolaze kroz terorizam, koje dolaze kroz kriminal” — ne ispadnu). Na 5 reelova s bukom auta krivih pokušaja izbačeno je 86 → 96 %, nijedna dobra misao nije izrezana; u tišini i na govoru iz Sabora isto kao prije.

**Parakeet se opet skida** (0.99.62, prosinac): verzija ONNX izvoza Parakeeta koju je Shofe zakucao više ne postoji na HuggingFaceu (autor je vjerojatno prepisao povijest repozitorija). Na novoj instalaciji (ili ako model još nisi skinuo) Shofe ga nije mogao skinuti i epizode su išle sporijim whisperom. Sad u tom slučaju ispiše „Zakucana verzija modela … više ne postoji … skidam trenutnu” i skine trenutnu verziju istog modela. Ako je Parakeet već na tvom laptopu, ništa se ne mijenja.

**Reel iz auta: ponovljeni početak više ne nestaje** (0.99.60, prosinac): u buci auta whisper zna ispustiti cijeli komad govora — najčešće baš ponovni početak rečenice nakon krivog pokušaja (isti tekst drugi put „preskoči”). Bez riječi Shofe je taj zvuk rezao kao stanku, pa je u videu ostao krivi pokušaj, a dobra rečenica bez početka. Ako je na laptopu model Parakeet (drugi slušatelj, vidi „Titl reela: drugi slušatelj” niže), Shofe sad u svakoj whisperovoj stanci od barem 1 s u kojoj je Parakeet čuo barem 2 riječi te riječi doda u transkript. Na 5 reelova s bukom auta krivih pokušaja izbačeno je 80 → 86 %, nijedna dobra misao više nije izrezana (prije 1), a okrnjenih misli je 10 → 5; u tišini isto kao prije (98 %). Claude te riječi u transkriptu vidi kao `[čuo samo Parakeet: …]` i ispravi ih kao i ostale. U ispisu piše `Drugi slušatelj: +N riječi iz stanki whispera …`. Staro je `SHOFE_DRUGI_RUPE=0`.

**Govornici: isto pravilo niti kao Parakeet** (0.99.59, prosinac): prepoznavanje govornika sad koristi onoliko niti koliko procesor ima pravih (fizičkih) jezgri, najviše 8 (prije: sve niti procesora, najviše 8). Na računalu s 2 jezgre i 4 niti to je 1,1–1,2 puta brže, a govornici su posve isti. Laptop s 4 jezgre i 8 niti sad uzme 4 niti — kao što i sam onnxruntime radi kad mu se ništa ne kaže. U ispisu piše `Vrijeme govornika (N niti): …`. Ako ti se govornici na laptopu učine sporiji nego prije, reci Claudeu — staro je npr. `SHOFE_GOVORNICI_NITI=8`.

**Parakeet na laptopu s dvije jezgre** (0.99.58, prosinac): Parakeet (motor za epizode) sad koristi onoliko niti koliko procesor ima pravih (fizičkih) jezgri, a ne barem 4. Na računalu s 2 jezgre i 4 niti to je 1,1–1,5 puta brže uz isti tekst. Na laptopu s 4 ili više jezgri ništa se ne mijenja.

**Pjesma benda u autu u vožnji** (0.99.57, prosinac): kad motor i cesta tutnje jače od govora, model koji traži glazbu je „čuo” samo auto, pa pjesmu benda nije našao (onda bi je montaža rezala kao govor). Sad `nastupi.py` uz jaku tutnjavu glazbu traži u zvuku bez najnižih tonova i bez stalne buke auta (zvuk videa ostaje isti). Na probnoj snimci s bukom auta jačom od govora pjesma je prije bila nenađena, a sad je nađena s istim granicama kao u tišini; radio ispod razgovora i kratki džingl i dalje nisu pjesme. U ispisu piše `Zvuk za model glazbe: jaka tutnjava … → filtar niskih 200 Hz i čišćenje buke`. Na snimci bez tutnjave ništa se ne mijenja. Staro je `SHOFE_NASTUPI_PRIPREMA=0`.

**Epizoda iz auta: Parakeet sluša očišćen zvuk** (0.99.56, prosinac): duge snimke (epizode) Shofe prepoznaje Parakeetom, a on — za razliku od whispera — u buci bolje razumije zvuk iz kojeg je oduzeta stalna buka auta. Zato uz jaku tutnjavu Parakeet sad i tekst prepoznaje iz očišćenog zvuka. Na hrvatskom čitanom govoru s bukom auta pogrešaka je oko 1–4 boda manje nego do 0.99.54 (prema 0.99.55 još 0,3–1,7), a na snimljenom razgovoru u buci auta riječi je isto toliko napisano. U ispisu piše `Govor u buci: Parakeet prepoznaje zvuk s oduzetom stalnom bukom.` Reel (whisper) i snimke bez tutnjave ostaju isti. Staro je, kao i gore, `SHOFE_PREPOZNAVANJE_BUKA=0`.

**Ispravak: duga bučna snimka više ne pada pri prepoznavanju** (0.99.54, prosinac): kad Parakeet u epizodi nešto ne razumije (jaka buka), Shofe taj dio prepiše whisperom — a dio dulji od 30 sekundi rušio je cijelu transkripciju greškom „Invalid num_frames value (3100)”. Sad se takav dio prepisuje u dva kraća prozora. Ako si to već vidio na snimci iz auta, samo ponovi istu naredbu.

**Tihi govor u buci auta** (0.99.53, prosinac): u istoj bučnoj snimci Shofe još jednom posluša dijelove gdje u prvom prolazu nije čuo nikoga i tihe rečenice pripiše onome čiji je glas najsličniji. Na sastanku s bukom auta rečenica bez ikakvog govornika 144 → 61, uz jaču buku duge rečenice 49 → 55 % (najtiši sudionik 10 → 47 %); prepoznavanje govornika u buci traje ~20 % dulje. Ako ti se riječi jednog čovjeka u autu počnu pripisivati drugome, reci Claudeu — staro je `SHOFE_GOVORNICI_DOPUNA=0`.

**Tihi govornik u buci auta s `--broj`** (0.99.51, prosinac): u buci glas jednog čovjeka zna zvučati kao dva malo različita glasa, pa je Shofe s `--broj 4` dao dva mjesta istom čovjeku, a netko tko je rekao tek par rečenica ostao je bez svog imena. Sad, kad postoji kratak komad govora (barem 5 s) glasa jasno drugačijeg od svih, on dobije mjesto, a ta dva skoro ista glasa se spoje. Na snimljenom sastanku četvero ljudi s bukom auta duge rečenice su točne 95 → 99 % (tihi sudionik prije 0 %, sad ima svoje rečenice). Bez `--broj` sve je isto. Ako se s `--broj` pojavi „govornik” koji je zapravo buka, reci Claudeu — staro je `SHOFE_GOVORNICI_RAZLICITI=0`.

**Govornici s `--broj`: nitko se više ne izgubi** (0.99.49, prosinac): kad Claudeu kažeš koliko ljudi govori, Shofe je ponekad jednog čovjeka podijelio na dvojicu, a dvojicu drugih spojio u jednog — najviše u buci auta, gdje svi glasovi zvuče sličnije, i kad netko tih kaže samo par rečenica. Sad nakon grupiranja provjeri bi li se grupe bolje složile da se takav par razmijeni. Na snimljenom sastanku četvero ljudi tihi sudionik, koji je prije bio pripisan drugome, sad ima svoje rečenice (duge rečenice točno 82 → 100 %). U buci auta to pomaže tek kad Shofe dobro nađe gdje tko govori (sljedeći korak) — na snimci iz auta danas je rezultat isti. Bez `--broj` sve je isto. Ako ti se s `--broj` govornici učine gori, reci Claudeu — staro je `SHOFE_GOVORNICI_GRUPIRANJE=staro`.

**Titlovi po govorniku: „aha” drugoga više nije u tvojoj rečenici** (0.99.48, prosinac): kad gost kaže „aha”, „mhm” ili „Da.” dok ti još pričaš, to se više ne upisuje usred tvog titla („Mislim da je aha to bitno.” → „Mislim da je to bitno.”) — tako rade i titlovi na televiziji. U zvuku i transkriptu ostaje; pitanje („Da?”) i „Ne.” ostaju u titlu. Reel u kojem pričaš sam isti je. Ako želiš svaki „aha” u titlu, reci Claudeu — staro je `SHOFE_TITL_POTVRDE=zadrzi`.

**Titlovi po govorniku: riječ izgovorena preko tuđe rečenice** (0.99.47, prosinac): kad netko kaže „aha” ili ubaci pola rečenice dok drugi još priča, Shofe tu riječ sad daje onome u čiji kratki dio govora cijela stane, a ne onome tko govori dulje — pa manje titlova miješa dvojicu (na snimljenim sastancima četvero ljudi npr. 32 → 29 %). Rečenice po govorniku i reel u kojem pričaš sam ostaju isti. Ako ti se u razgovoru čini da riječi u titlu sad skaču krivom čovjeku, reci Claudeu — staro je `SHOFE_GOVORNICI_PREKLOP=najvece`.

**Titlovi po govorniku** (0.99.46, prosinac): kad u snimci govori više ljudi (epizoda, intervju), novi govornik uvijek počinje novi titl — više se ne događa da kraj tvoje rečenice i početak gostove stoje u istom titlu. Kratka izmjena („Je li to istina?” „Je.”) dobije jedan titl s crticom za svakoga, kao na televiziji, a kratko „aha” ili „da” dok ti još pričaš ne lomi tvoj titl. Reel u kojem pričaš sam ostaje točno kakav je bio.

**Govornici: tihi sudionik kojem je trebalo još malo govora** (0.99.45, prosinac): bez `--broj` tihom sudioniku sad je dovoljno 15 sekundi govora u kratkim komadićima (prije na dugoj snimci 20 s) — na snimljenom sastanku četvero ljudi Shofe tako nađe 3 osobe umjesto 2. Glas i dalje mora biti jasno drugačiji od ostalih, pa se tvoj glas ne razbija na dvoje; razgovori dvoje-troje ljudi i sat razgovora ostali su isti.

**Govornici: tihi sudionik više ne nestaje, a `--broj` ne dijeli glavnog govornika na dvoje** (0.99.44, prosinac): kad netko u razgovoru govori tiho i malo (gost dalje od mikrofona), Shofe je njegov glas nalazio samo u kratkim komadićima od par sekundi i pripisao ih drugima; ako si mu rekao koliko vas ima, znao je radije prepoloviti glavnog govornika. Sad komadiće istog glasa zbroji i, ako ih je dovoljno i glas je jasno drugačiji, tihi sudionik dobije svoje ime (`Tihi sudionik: … → svoj govornik`). Na snimljenim sastancima četvero ljudi: bez `--broj` jedan sastanak sad nađe sve 4 osobe umjesto 3, a s `--broj 4` drugi sastanak točno pripiše 80 % dugih rečenica umjesto 69 %; razgovori dvoje-troje ljudi ostali su isti. Ako se ikad pojavi „govornik” koji je zapravo smijeh ili buka, reci Claudeu — staro ponašanje je `SHOFE_GOVORNICI_TIHI=0`.

**Isječci ne počinju pozdravom ni kad je usred govora** (0.99.43, prosinac): rečenice poput „Pozdravljam kolegu …, državnog tajnika.” ili „Zahvaljujem, gospodine potpredsjedniče.” Shofe sad prepozna kao pozdrav i isječak počne prvom rečenicom sa sadržajem. Isprobano na spontanim saborskim raspravama (uz čitane govore iz Europskog parlamenta).

**Epizoda: granica od 20 minuta do prvog prijedloga sad računa sve** (0.99.42, prosinac): kad Shofe odlučuje koliko vremena smije dati velikom modelu za „eee”, sad zna i koliko su trajali učitavanje modela i sam plan, a ne samo prepoznavanje — pa se na sporom računalu drži 20 minuta. Na brzom se ništa ne mijenja. Ako ti epizoda prije prvog prijedloga traje predugo, reci Claudeu „brži poluglas” (`SHOFE_POLUGLAS_UDIO=brzo`): veliki model tada gleda samo najvjerojatnijih 60 % mjesta (~40 % kraće), ali u videu ostane koji „eee” više (na saborskim govorima 9 od 64 umjesto 7 od 64).

**Epizoda: prvi prijedlog montaže unutar 20 minuta i na sporijem računalu** (0.99.41, prosinac): s velikim modelom za „eee” epizoda od sata na našem sporijem testnom računalu do prvog prijedloga montaže trajala je 22 minute (cilj je 20). Sad veliki model gleda mjesta redom od onih gdje je „eee” najvjerojatniji i staje kad potroši vrijeme koje je ostalo do 20 minuta (Shofe zna koliko su trajali transkripcija, govornici i analiza). Mjesta do kojih nije stigao odluči mali model — to su ona gdje „eee” gotovo sigurno nema, pa se gubi malo. Na brzom računalu se ništa ne mijenja (sat epizode: 12,5–16,7 min do prvog prijedloga, sve velikim modelom). Ako vidiš poruku „veliki model stigao do 70 % posla”, to nije greška. Ako ti je svejedno koliko čekaš, reci Claudeu „poluglas bez granice” (`SHOFE_POLUGLAS_VELIKI=kaskada`).

**Titl reela: manje lažnih oznaka** (0.99.40, prosinac): Parakeet kratice piše kako se izgovaraju („HDZ” kao „hadeze”, „Republike Hrvatske” kao „erha”). To više nije oznaka `[Parakeet: …]` — na 31 minuti Sabora takvih je bilo ~1 u minuti i gotovo nijedna nije bila pogreška titla. Usput sam razvrstao što ostaje u titlu spontanog govora nakon Claudea: otprilike pola „pogrešaka” su mjesta gdje i whisper i Parakeet čuju isto, a službeni zapisnik Sabora piše drukčije (zapisnik nije doslovan), pa pravi broj pogrešaka u titlu je bliže 4 nego 8 riječi u minuti. Točan broj na tvom glasu mogu izmjeriti tek s tvojim reelom i titlom koji si odobrio (#38).

**Titl reela: drugi slušatelj** (0.99.39, prosinac): ako si već radio epizodu (pa je model Parakeet na laptopu), Shofe reel sad sluša i Parakeetom, uz whisper. Gdje dva programa ne čuju isto, Claude u transkriptu vidi oznaku `[Parakeet: „rešenje” → „rješenje”]` i ta mjesta posebno provjeri prije titla. Na 31 minuti govora iz Sabora (spontan govor, kao tvoj) oznake pokažu otprilike 2 od 3 whisperove pogreške (dosadašnja oznaka `[nesigurno]` samo 1 od 7), a nakon Claudeova ispravka u titlu ostane oko 10 % manje pogrešnih riječi (8,7 umjesto 9,5 u minuti — spontani govor je i dalje težak, radim dalje na tome). Cijena: nekoliko sekundi po minuti reela. Ništa se ne skida: bez Parakeeta sve je kao prije. Ako ti je transkripcija reela presporo: reci Claudeu „bez drugog slušatelja” (`SHOFE_DRUGI_SLUSATELJ=0`).

**Veliki model za „eee” sad radi i u epizodi** (0.99.38, prosinac): ako si skinuo veliki model (`python doctor.py --preuzmi poluglas`), Shofe ga sad sam koristi i za duge snimke, na način opisan ispod (mali model nađe mjesta, veliki pogleda samo njih). Na 32 minute govora iz Sabora koje nijedan model nije čuo u videu je s malim modelom ostajalo **36 % „eee”, sad 9 %** (uz buku auta 44 → 19 %), s manje krivih rezova (3 → 2, u buci 5 → 2). Cijena: u našem mjerenju 5–8 sekundi po minuti snimke (sat epizode ~5–8 minuta dulje; na sporijem procesoru do ~13). Ako tvoje računalo za to bude presporo (procjena preko 20 s po minuti snimke), Shofe to sam primijeti nakon prve minute posla, napiše `[--] kaskada bi trajala ~N min … ide mali model` i nastavi s malim — ništa ne moraš raditi. Ako želiš veliki i onda: „poluglasove u epizodi kaskadom” (`SHOFE_POLUGLAS_VELIKI=kaskada`). Ako ga u epizodi ne želiš: „veliki model samo za reel” (`SHOFE_POLUGLAS_VELIKI=reel`). Bez skinutog velikog modela sve je kao prije.

**Veliki model za „eee” i u dugoj snimci — po želji** (0.99.37, prosinac): epizoda podcasta i dalje ide malim modelom (s velikim bi sat snimke trajao 15–30 minuta dulje). Novo je srednje rješenje: mali model označi svako mjesto gdje ima ikakav trag „eee”, a veliki pogleda samo ta mjesta. U našoj probi to je trećina do pola posla velikog modela (sat epizode otprilike 5–15 minuta dulje, ovisno o procesoru i buci), a nađe se oko 9 od 10 „eee” koje bi veliki našao na cijeloj snimci. Zasad se uključuje samo kad to kažeš: reci Claudeu „poluglasove u epizodi kaskadom” (`SHOFE_POLUGLAS_VELIKI=kaskada`), uz preuzet veliki model. Plan tada napiše npr. `Poluglasovi kaskadom (mali model → 140 mjesta, veliki w2v-BERT na 35 % od 60.0 min zvuka)…`. Reel se ne mijenja (veliki model gleda cijeli reel).

**Koliko traje veliki model za „eee”** (0.99.36, prosinac): nakon plana Shofe sad napiše npr. `veliki model: 34 s (30 s po minuti zvuka; AMD Ryzen …, 4 niti, VNNI)`. Izmjerili smo zašto je reel s velikim modelom trajao dulje nego što smo očekivali: nije do Shofea, nego do procesora — isti posao na različitim računalima s 4 jezgre traje od 11 do 30 sekundi po minuti zvuka (noviji procesori su brži). Na laptopu s više jezgri Shofe sad koristi sve prave jezgre (kao i za transkripciju), pa kod tebe može biti brže nego u našem mjerenju. Ako ti je presporo, pošalji mi taj redak (#81) ili reci Claudeu „bez velikog modela za poluglasove”.

**Veliki model za „eee” sad radi u reelu** (0.99.35, prosinac): ako si skinuo veliki model (`python doctor.py --preuzmi poluglas`, ~815 MB, jednom), Shofe ga sam koristi za svaki reel (snimka kraća od 5 minuta). Na govorima iz Sabora koje nikad nije čuo u reelu je s malim modelom ostajalo otprilike 3 od 10 „eee”, s velikim **manje od 1 od 20** — i bez ijednog krivog reza. Cijena: reel traje dulje, u našem mjerenju (računalo s 4 jezgre) otprilike pola minute više po minuti reela (ovisi o procesoru, vidi gore). Duge snimke (epizoda podcasta) i dalje idu malim modelom, jer bi sat snimke trajao 15–30 minuta dulje. Ako veliki model ne bi radio, Shofe to napiše i nastavi s malim. Ako ga ne želiš koristiti iako je skinut: reci Claudeu „bez velikog modela za poluglasove” (`SHOFE_POLUGLAS_VELIKI=0`). Ako ti nešto zvuči odrezano, reci vrijeme (npr. „vrati ono kod 0:23”).

**Veliki model za „eee” — po želji** (0.99.33–0.99.34, prosinac): uz mali model koji „eee” traži uvijek, Shofe sad može skinuti i veliki (onaj kojim smo mjerili: w2v-BERT, ~815 MB, jednom). Skida se samo kad ti to kažeš: `python doctor.py --preuzmi poluglas` (ili reci Claudeu „skini veliki model za poluglasove”). Dok ga nemaš, provjera piše `[--] poluglas: … nije preuzet` — to nije greška, sve radi kao prije. Montaža ga još ne koristi: sljedeći korak je da ga reel koristi umjesto malog (na laptopu bi reel trajao ~10–15 s dulje po minuti, a „eee” bi trebalo ostati puno manje). Ako se skidanje prekine, ista naredba nastavlja. Model je sad objavljen i provjeren na čistom Windowsu i Linuxu (skine se, provjeri kontrolnu sumu, nađe „eee” u govoru iz Sabora). Ako ga skineš, `python poluglas_bert.py tvoja_snimka.mp4 --mjeri mjerenje.json` pokaže koje je „eee” našao, koliko je trajalo po minuti i koliko je RAM-a trebalo — taj ispis mi pošalji (#81) pa ću znati koliko bi reel na tvom laptopu trajao dulje.

**„Eee” i u buci auta** (0.99.32, prosinac): model koji traži „eee” sad je učen i na govorima iz Sabora s dodanom bukom auta (5, 10 i 15 dB) za svih šest sjednica, ne samo za dvije. U buci u reelu sad ostane otprilike 1 od 2 poluglasa (prije 6 od 10), u dugoj snimci 4 od 10 (prije 4,5), a krivih rezova je u buci upola manje. To je otprilike koliko i na čistom govoru (1 od 3) uz malu razliku. Buka je bila iz jednog auta s ulice — tvoj Renault 4 može zvučati drukčije, pa ako ti u epizodi iz auta „eee” ostaje ili nešto zvuči odrezano, javi vrijeme (#166).

**„Eee” se bolje nađe** (0.99.31, prosinac): model sad u drugom koraku gleda i sekundu prije i poslije svakog mjesta (gdje „eee” počinje i završava, je li usred riječi ili u stanci). Na govorima iz Sabora koje nikad nije čuo u reelu ostane otprilike 1 od 3 poluglasa (prije 4 od 10), u dugoj snimci isto toliko, a krivih rezova je malo manje (otprilike jedan u 4–5 minuta govora). U glasnoj buci auta još uvijek propusti više od pola.

**Manje krivih rezova kod „eee”** (0.99.30, prosinac): model koji traži „eee” u zvuku sad je učen na govorima iz šest različitih godina Sabora (i s bukom auta), ne na dvije sjednice. Na govorima koje nikad nije čuo u reelu ostane otprilike 4 od 10 poluglasova (prije 4,5–5), a krivih rezova je upola manje: otprilike jedan u 4–5 minuta govora. U glasnoj buci auta i dalje propusti većinu — na tome se radi.

**„Eee” se reže i usred riječi** (0.99.29, prosinac): transkripcija „eee” i „mmm” gotovo nikad ne zapiše — riječ uz njega samo razvuče (npr. „usluge” traje 4 sekunde jer je u sredini „eeee”), pa ga Shofe dosad nije mogao izrezati. Na govorima iz Sabora 9 od 10 poluglasova ostalo je u reelu. Sad ih Shofe traži i iz zvuka (mali model, radi na laptopu u sekundi-dvije) i izreže ih i usred riječi; riječ ostaje u titlu. Na tim govorima u reelu ostane još otprilike svaki drugi (prije 9 od 10), u dugoj snimci svaki treći (prije 6 od 10). Ponekad izreže i komadić koji nije „eee” (otprilike jednom u dvije minute, ~0,25 s, uglavnom u razvučenoj riječi ili kratkoj stanci). Ako ti nešto zvuči odrezano, reci „vrati ono kod 0:23” ili isključi: `plan.py … --bez-poluglasova`. Još nije isprobano na tvojim snimkama — javi kako zvuči.

**Iza smijeha manje mrtve tišine** (0.99.27, prosinac): Shofe smijeh čuje u komadima od 4 sekunde, pa je mislio da smijeh traje ~1,5 s dulje nego što stvarno traje, i u videu je iza smijeha ponekad ostala tišina. Sad u analizi iz glasnoće zvuka gleda gdje je smijeh stvarno utihnuo (u `analiza.txt` piše „utihne 01:23.4”) i tamo reže. Na 3 sata pravih razgovora: tišine iza smijeha u prosjeku 0,22 s umjesto 0,26 s, a iza 17 % smijeha (prije 20 %) ostane više od pola sekunde; smijeha ostane isto ili malo više. Vrijedi za videe koje ponovno analiziraš (`analyze.py`); stari projekti rade kao prije. Od 0.99.28 „utihne” nikad nije iza početka sljedeće rečenice (prije je glasnu rečenicu iza kratke tišine znao brojati kao smijeh), pa su i procjene trajanja isječaka i „skrati” točnije.

**Smijeh više ne ide van s pauzama** (0.99.26, prosinac): Shofe reže pauze između rečenica, a smijeh iza poante je upravo u takvoj pauzi — pa je dosad bio izrezan. Sad smijeh koji se čuje odmah iza rečenice ostaje u videu (najviše 3 s), i u reelu, i u isječcima, i kad kažeš „skrati na 60”. Isječak koji završava smijehom dobije višu ocjenu i na kraju se zvuk lagano utiša, a „skrati” rečenicu iza koje se ljudi smiju smatra važnom. Ako negdje ostane tišina ili šum koji nije smijeh, reci „makni smijeh iza …” i Claude ga isključi.

**Shofe čuje više smijeha** (0.99.25, prosinac): smijeh u karti videa sad traži malo veći model (CED-small) koji gleda sve vrste smijeha zajedno (smijeh, hihot, cerekanje…). Na 3 sata pravih razgovora nađe oko 7 od 10 zajedničkih ili dužih smijeha (prije manje od pola), a i dalje su ~9 od 10 nađenih pravi smijeh; na hrvatskom govoru u buci auta nije izmislio nijedan. Prvo pokretanje jednom skine ~100 MB (na disku ostane 23 MB). Ništa ne moraš mijenjati.

**Karta videa čuje smijeh** (0.99.24, prosinac): iz teksta se ne vidi kad se netko nasmijao, a baš je to znak da je rečenica prije bila poanta. Shofe sad u analizi pusti mali model koji prepoznaje zvukove (isti kao za pjesme benda) i u kartu upiše gdje se čuje smijeh i pljesak, uz rečenicu nakon koje dolazi. Claude to koristi kad bira najjače trenutke i isječke, a u `pregled.html` vidiš novu traku „Smijeh”. Prvo pokretanje jednom skine model (~29 MB; ako je već skinut za pjesme, ništa). Ako ne želiš: `analyze.py … --bez-zvukova`.

**„Skrati na 60 sekundi“ ne ostavlja rečenicu bez one na koju se odnosi** (0.99.23, prosinac): kad skraćuješ, prije je znala ostati rečenica poput „Nalazi se na otoku Upolu…“, a ispasti „Apia je glavni grad Samoe.“ ispred nje, ili „Zatim je pala tuča.“ bez početka priče o oluji. Shofe sad sam prepozna više takvih nastavaka („Zatim…“, „Nakon toga…“, „Na njima je…“, „Ima i…“), a Claude označi ostale koje razumije samo po smislu (rečenica bez subjekta, „Zemlja tisuću jezera“ iza „Finska…“), i priču koja mora ostati cijela. Dva zasebna Claudea (Opus i Sonnet) izvršila su istih 24 naredbi skraćivanja tvojim riječima: obojica 24 od 24, bez ijedne viseće rečenice (prije je jedan ostavio dvije).

**„Skrati na 60 sekundi“ više ne reže rečenicu na pola** (0.99.22, prosinac): četiri zasebna Claudea (dva Opusa, dva Sonneta) izvršila su 24 naredbe skraćivanja tvojim riječima na 8 reelova pravog govora („skrati na 45 s, ali ostavi ono o lavovima“, „skrati za 15 sekundi“, „ono o rasolu izbaci“) — sve pogođene, ali su prijavili tri greške alata, sad popravljene: (1) whisper iza godine stavi točku („koji su 1940.“ — stanka — „sklopili mir…“), pa je `skrati` znao ostaviti samo pola rečenice; (2) ono što kažeš da izbaci („--nebitno“) i misli s ocjenom 1 alat je znao vratiti kao „punilo“ do ciljnog trajanja; sad uvijek idu van; (3) riječ bez trajanja na granici dvaju odsječaka bila je u popisu dvaput, pa je rečenica bila podijeljena. Sam alat (bez Claudeovih ocjena) sad pogodi 17 od 24 umjesto 8.

**Imena iz rječnika samo kad ih stvarno kažeš** (0.99.21, prosinac): whisper unaprijed dobije tvoj rječnik (Kutina, SF klima, Sunčani4M …) da bi imena pisao točno. Na nejasnom zvuku (mrmljanje, buka, slab model) zna ga zato samo ponoviti — umjesto onoga što si rekao napiše „Kutina, Kutina, SF klima uređaj, Sunčani4M…“, i to bi završilo u titlu. Sad Shofe svaki takav niz posluša još jednom bez rječnika: ako se opet čuje isto, ostaje (stvarno si rekao „SF klima uređaj“); ako se čuje nešto drugo, upiše to; ako se ne čuje ništa, niz izbaci. U ispisu: `Odjek upita („Kutina, Kutina …“): 1 — 1 zamijenjeno.` Ako ti neko ime koje si stvarno izgovorio nestane iz titla, javi.

**Isti video → isti tekst** (0.99.20, prosinac): kad whisperu prvo čitanje nekog dijela ne uspije, pokuša još jednom s malo „slučajnosti” — dosad je ta slučajnost bila svaki put drukčija, pa je ista snimka na istom laptopu znala dati malo drukčiji tekst. Sad je uvijek ista: ako ti neka riječ ispadne krivo i javiš to, ponovno pokretanje pokazat će točno isto, pa se greška može pronaći i popraviti. Kvaliteta je ista. Zato „transkribiraj još jednom, možda bude bolje” ne mijenja ništa — krive riječi ispravi Claude u titlu (ili probaj drugi motor).

Ako se transkripcija duge snimke prekine (laptop zaspi, zatvoriš poklopac, nestane struje, Claude prekine naredbu), **ništa ne gubiš**: Shofe epizodu prepisuje u dijelovima od oko 5 minuta (rezanima u stanci, ne usred riječi) i svaki gotov dio odmah spremi. Reci Claudeu „nastavi transkripciju“ (ili pokreni istu naredbu) i ispiše npr. `Nastavljam prekinutu transkripciju: gotovo 7 od 12 dijelova (35:00 od 60:00)` pa nastavi odande. Ako želiš ipak sve ispočetka: „transkribiraj ispočetka“ (`--ispocetka`).

**Novo: snimke iz auta u vožnji.** Motor i cesta tutnje u niskim tonovima, a kad je auto jako bučan, Shofe prije nije napisao ni riječ (nije ni „čuo” da netko govori). Sad prije prepisivanja sam primijeti jaku tutnjavu i za prepisivanje je odreže (filtar niskih tonova), a pretihu snimku pojača. U ispisu piše npr. `Zvuk za prepoznavanje: jaka tutnjava niskih tonova (motor, cesta …) → filtar niskih 200 Hz`. To vrijedi samo za tekst — zvuk u videu ostaje točno kakav je bio. Na snimci bez buke ništa se ne mijenja.

**Novo: upozorenje na vrlo bučnu vožnju.** Shofe prije prepisivanja procijeni koliko je govor glasniji od buke auta. Kad je buka toliko jaka da će tekst imati puno grešaka (u mjerenju s pravom snimkom auta u vožnji tad je kriva otprilike svaka druga do treća riječ), napiše `UPOZORENJE: snimka je vrlo bučna …`. Tada nijedan motor ne pomaže — pomaže bubica na reveru, bliže ustima, ili zatvoreni prozori. Provjerili smo i bi li whisper u buci bio bolji od Parakeeta: nije dosljedno (malo bolji samo na jednoj razini buke, inače jednak ili lošiji, a uvijek 2–4 puta sporiji), pa epizode i u autu prepisuje Parakeet.

**Novo: epizode prepisuje Parakeet — oko 3 puta brže.** Snimku od 5 minuta naviše (epizoda, dulji video) na hrvatskom Shofe sad sam prepisuje motorom Parakeet umjesto whisperom; reel i kratki klipovi ostaju na whisperu. Na satu pravog hrvatskog govora kroz cijeli podcast (dva glasa, tri kamere, pjesma) Parakeet je bio 2,5–4 puta brži, griješi otprilike jednu riječ na sto više od whispera, a sve ostalo (tko govori, kamere, pjesma, gotov video, MP3) ispalo je jednako. Karta epizode od sat vremena tako je gotova za ~9–11 minuta umjesto 17–29. U ispisu piše npr. `Motor: Parakeet TDT 0.6B v3 (fp32) — snimka od 5 min naviše…`. **Prva** epizoda jednom skine model (~2,6 GB, nekoliko minuta); ako to ne ide (nema interneta ili mjesta na disku), Shofe to kaže i prepiše whisperom kao prije. Ako ti se tekst neke epizode ne sviđa, reci Claudeu „prepiši epizodu whisperom” (`--motor whisper`). Ako imaš NVIDIA grafičku, ostaje whisper (na njoj je ionako brz). `doctor.py --brzina` sad mjeri i Parakeet (kad je model već skinut) i po njemu procjenjuje sat epizode.

**Kako radi Parakeet.** Uz whisper Shofe ima i drugi motor, NVIDIA Parakeet (`--motor parakeet`), koji na procesoru prepisuje nekoliko puta brže. Novo u prosincu: Parakeet sad radi u **punoj preciznosti** — ranija „sažeta” verzija griješila je u svakoj četvrtoj riječi, a puna na pravom hrvatskom govoru griješi gotovo jednako rijetko kao whisper (oko svake šeste riječi, whisper svake sedme). Cijena: prvi put skine **~2,6 GB** (ako se skidanje prekine, sljedeći put nastavi) i treba više memorije. Ne zna da pričaš hrvatski (sam pogađa jezik) i ne koristi rječnik imena. Novo: govor sad reže u dulje komade (do 30 s, u najdulju stanku umjesto usred rečenice) i time je postao točniji — na pravom hrvatskom govoru griješi samo ~1,7 boda više od whispera, 2,3–3,9 puta je brži (sat govora za 3–6 min) i staje u 3 GB memorije. Time je prvi put prošao granicu koju smo postavili za zamjenu. Novo: kao i whisper, Parakeet sad dugu snimku prepisuje u komadima od ~5 min koje usput sprema — ako laptop zaspi ili se transkripcija prekine, ista naredba nastavi gdje je stala. Novo: Parakeet sad koristi i **rječnik imena** — odmah nakon prepisivanja ispravi imena iz rječnika koja je krivo čuo, i to s pravim padežom („Fertelmesu” → „Fertelmešu”, „Fertel meš” → „Fertelmeš”, „sunčani4m” → „Sunčani4M”). Oprezan je: obične riječi ne dira („kutija” ne postaje „Kutina”), a pojmove pisane malim slovom („klima uređaj”) ne koristi. Novo: strana imena prepoznaje i po izgovoru, jer ih Parakeet piše onako kako ih čuje („Šekar” → „Shekhar”, „Kazablanka” → „Casablanca”, „Michael” → „Mitchell”, a od prosinca i kratka: „Li” → „Lee”, „Cann” → „Kan”), a pridjeve i posvojne oblike imena („Fertelmešovu”) više ne dira. Na pravom hrvatskom govoru s imenima u rječniku krivih imena je sad trećina umjesto polovice, a Parakeet je s rječnikom ~2 boda iza whispera. Novo: Parakeet ima **sigurnosnu mrežu** — na glasu koji ne prepozna (robotski glas, jaka buka) ne griješi nego ne napiše ništa, pa bi montaža taj govor izrezala. Sad Shofe nakon Parakeeta pogleda gdje se govor čuje, a riječi nema (ili ih je premalo), i samo te komade još jednom prepiše whisper. Na običnom govoru to se gotovo nikad ne dogodi, pa brzina ostaje. Novo: mreža hvata i komade koje je Parakeet napisao **na drugom jeziku** (poljski, češki, slovenski — slova poput „ę”, „ř” ili riječi poput „się”, „jsem”): i njih prepiše whisper na hrvatskom. Strana imena u hrvatskoj rečenici („Windows”, „Mitchell”) i kajkavski („kaj”, „tak”, „vse”) ostaju kako jesu. Novo: kad whisper već pomaže, Shofe na kraju još jednom pogleda cijelu snimku i svaki komad govora koji je ostao bez teksta (i u whisperovim i u Parakeetovim komadima) prepiše ponovno — kao što to whisper radi i sam, jer i on zna stati usred komada. Strana imena s kvačicama usred rečenice („Erdoğan”) više se ne smatraju drugim jezikom. Od prosinca je zadan za epizode (gore). Stara sažeta verzija (manje memorije, ~490 MB) je `--pk-kvant int8`. Također pokus: **hibrid** (`--motor hibrid`) — Parakeet prepiše sve, a komadić koji ne izgleda hrvatski ponovo prepiše whisper; sa sažetim Parakeetom nije donio ništa, pa ga ne nudimo.

Ispravci se traže običnim riječima, novi render traje oko minutu:
"povećaj titlove", "titlovi gore", "bez zumova", "toplije boje", "malo brže", "makni dio o cijeni", "promijeni naslov u ...", "plava boja", "glazba tiša", "probaj stil udarno".

Možeš reći i **vremena iz gotovog videa** — onako kako ih vidiš dok ga gledaš:

- `makni od 1:20 do 1:45` ili `izreži 0:05-0:08 i 1:10-1:12`
- `zadrži samo 0:10-0:40`
- `što je na 1:20?`
- `vrati kako je bilo` (poništi zadnju naredbu, može i više puta)

Vremena se uvijek čitaju iz zadnjeg videa koji si dobio, pa možeš reći nekoliko naredbi zaredom dok gledaš isti video. Rez nikad ne pada usred riječi: Claude ti javi koje su riječi otišle i koliko je video sad dug.

Možeš reći i **što** želiš maknuti ili zadržati, bez vremena — Claude to pronađe u tekstu snimke:

- `izreži dio gdje pričam o cijeni` ili `makni rečenicu o suboti`
- `zadrži drugi pokušaj uvoda` (vraća pokušaj koji je Shofe izbacio, a zadnji makne)
- `zadrži samo savjet o filteru`
- `makni cijenu, ali ostavi rečenicu o tisuću eura`
- `vrati dio o održavanju`

Claude ti kaže točno koje su rečenice otišle ili se vratile i koliko je video sad dug. Ako isto spominješ na dva mjesta, pita te koje misliš. Novo: ako je drugo mjesto samo tvoj ponovljeni početak koji je Shofe već izbacio, ne pita — uzme ono što je u videu. I `zadrži samo dio o …` više ne vraća u video ponovljene početke i poštapalice iz tog dijela (ako ih ipak želiš, reci „vrati i prvi pokušaj”). Novo: kad kažeš „makni rečenicu o …”, ode cijela rečenica i kad je whisper usred nje krivo stavio točku („… 10.000 godina. planinama Zagros u Iranu.”) — točka iza koje rečenica teče malim slovom bez stanke ne smatra se krajem (isto za redne brojeve „3. stoljeće” i kratice „npr.”). Isto vrijedi kad Shofe skraćuje video na zadano vrijeme i kad bira isječke. Režu se samo riječi koje stvarno postoje u snimci, pa nema krivih rezova od nagađanja.

Možeš govoriti posve slobodno: „makni rečenicu o dinosaurima” (iako riječ „dinosaur” nigdje ne izgovoriš), „makni zadnje dvije rečenice”, „makni rečenicu odmah nakon one o Hong Kongu”, „makni rečenicu o bubrezima i onu o pergamentu”. Izmjereno u prosincu (0.99.15) na 35 takvih naredbi na četiri reela pravog govora: zasebni Claude (Opus i Sonnet, po četiri pokretanja) pogodi pravi dio u **32–35 od 35** (cilj je 9 od 10). Jedina naredba koju su gotovo svi „promašili” bila je dvosmislena („makni ono ‚ovo nije zbogom’” — maknuli su samo tu rečenicu, a ne i rečenicu iza nje). Novo: Claude sad pazi i na to da whisper zna rečenicu prekinuti točkom prerano („…čopori vukova ili pasa. Životinja koje su slične lavovima…”) ili krivo čuti baš riječ koju spominješ („Sve u svemu” umjesto „Sve u svemiru”) — takav nastavak makne zajedno s rečenicom i kaže ti što je još maknuo. Popravljeno: riječ koja počinje točno na mjestu reza (nekoliko tisućinki prije sličice na kojoj rez počinje) prije nije bila ni u titlu ni u Claudeovu popisu, pa bi „makni rečenicu …” ostavio tu jednu riječ u videu.

Isto vrijedi i za dulje snimke (epizoda, više govornika): izmjereno na 26 minuta pravog govora (25 govora zastupnika, VoxPopuli) s 35 naredbi poput „makni dio gdje se priča o nogometu i FIFA-i”, „makni govor o Kubi i govor o Azerbajdžanu”, „zadrži samo govor o samozapošljavanju”, „makni zadnju rečenicu govora o nogometu” — zasebni Claude pogodi **33–35 od 35** (Opus i Sonnet, po dva pokretanja; kad naredba ima dva razumna čitanja, npr. „dio o poreznim oazama” = ta rečenica ili cijeli govor o porezima, oba se računaju). Novo (0.99.16): kad kažeš „rečenicu o …”, Claude makne cijelu rečenicu, ne samo dio koji spominje to što si rekao; kad kažeš „dio/govor o …” na duljoj snimci, makne cijeli taj dio zajedno s pozdravom ispred njega („Hvala lijepa, gospodine …”) i pazi da na rubu reza ne ostane pola rečenice.

Provjereno i na **novim** reelovima (0.99.16, prosinac): 35 novih naredbi napisanih prije mjerenja („makni ono o Walesu”, „makni rečenicu o državnom novcu za borbu protiv opscenosti”, „makni pretposljednju rečenicu”, „zadrži samo dio od otkazivanja zbog korone do kraja onog o brani”) — sva četiri zasebna Claudea (dva Opusa, dva Sonneta) pogodila su **35 od 35**. Jedna od tih naredbi bila je „rečenica o Crvenoj armiji ostala je dvaput zaredom, makni prvu” — kad Shofe ne prepozna da si rečenicu ponovio, samo to reci i ode samo prvi put. Popravljeno (0.99.17): Claude je dobivao lažnu napomenu „odabir počinje usred rečenice” kad je ispred odabira bio tvoj već izbačeni ponovljeni početak; i naredba više ne može pasti napola ako Claude skrati njezin ispis. Popravljeno (0.99.18): Shofe sad i sam prepozna kad cijelu dugu rečenicu (do oko 45 sekundi) izgovoriš dvaput, pa prvi put izbaci kao ponovljeni pokušaj — prije je gledao samo 40 riječi unatrag i rečenica o Crvenoj armiji (50 riječi, 19 s) ostala je u videu dvaput. Na 26 minuta govora bez ponavljanja i na 10 reelova to nije izbacilo ništa što treba ostati. I „skrati na 10 minuta” na satu snimke više ne završi pola minute prekratko.

**Naslov nakon izreza** (0.99.89): kad izrežeš dio zbog kojeg naslov na početku više ne stoji (npr. piše „u 2 koraka”, a ostao je jedan), Shofe na to podsjeti Claudea, a on naslov promijeni i to ti kaže.

**Drugi pokušaj** (0.99.19, prosinac): kad rečenicu snimiš dvaput ili triput, Shofe ostavi zadnji pokušaj. Ako ti je raniji bolji, samo reci: „rečenicu o brani sam rekao dvaput — ostavi prvu”, „za ono o atomima uzmi prvi pokušaj”, „prvu rečenicu u videu uzmi kako sam je rekao prvi put”, „u rečenici o savjetima uzmi verziju gdje kažem ‚no savjeti…‘”. Claude vrati taj pokušaj i makne onaj koji je bio u videu, pa je rečenica opet samo jednom. Ako je traženi pokušaj već u videu („zadrži drugi pokušaj”, a drugi je već tu), ništa ne mijenja i kaže ti to. Izmjereno na 24 takve naredbe na 8 reelova pravog govora: sva četiri zasebna Claudea (dva Opusa, dva Sonneta) pogodila su **24 od 24**, bez ijedne okrnjene susjedne rečenice. Popravljeno: kad Claude nakon naredbe još jednom pročita cijeli tekst titla, sad vidi točno ono što je u videu — prije je u tom ispisu ostajao i dio maknut naredbom (npr. obje verzije rečenice).

Možeš tražiti i **trajanje**:

- `skrati na 60 sekundi`, `neka bude ispod minute`, `treba mi verzija od 30 s`
- `skrati za 15 sekundi`
- `skrati na 45, ali ostavi dio o garanciji`

Shofe izbacuje cijele misli, nikad pola rečenice: pitanje ostaje sa svojim odgovorom, „Drugo, ugradnja." s onim što najavljuje, a rečenica koja počinje s „A…", „Zato…", „To…" ne ostaje bez one prije. Claude ocijeni koliko je svaka misao važna za taj video (i pazi na ono što si rekao da je glavno), a Shofe izračuna koja kombinacija stane u zadano vrijeme. Gotovi video je uvijek najviše toliko dug, obično tik ispod. Dijelove koji su već izrezani ne vraća.

## Efekti

Efekti se traže riječima, kao i sve ostalo — Claude ih stavi na pravo mjesto i prije rendera ti pokaže sliku efekta:

- `trzaj na „nikad više"` ili `zumiraj na 0:12` — nagli zum (0,1 s) prema licu, drži do kraja rečenice
- `polako zumiraj dok govorim o cijeni` — polagani zum kroz cijelu rečenicu
- `pad na 0:20` — kadar krene jako zumiran i „padne" natrag (iznenađenje)
- `vertigo na 0:31` — lice stoji, a pozadina se rasteže prema rubovima (šok)
- `zamrzni kadar na 0:05 i napiši „Ivan, gitara"` — slika stane (zvuk ide dalje), bljesak, oznaka iznad lica sa strelicom
- `stari film od 1:00 do 1:10`, `retro / VHS na uvodu` — boja i tekstura starog filma ili VHS kasete
- `koji efekti postoje`, `pokaži efekte`, `makni efekt E2`, `makni sve efekte`, `vrati kako je bilo`

**Efekti po tekstu:** reci `dodaj efekte` (ili `napravi ga dinamičnije`, `više efekata`, `manje efekata`) i Shofe sam pročita što govoriš i predloži efekte, a Claude svaki provjeri prije nego ga stavi. Kod prve montaže reela to radi sam, osim ako kažeš da ne želiš efekte.

- brojka ili cijena („200 eura", „30 posto") → trzaj točno na tim riječima
- predstavljanje („ja sam Marko iz Kutine", „ovo je Ivan") → zamrzni kadar s imenom
- „najvažnije", „zapamti", „nikad", „trik" → polagani zum kroz rečenicu
- „čekaj", „zamisli", „nevjerojatno" → vertigo · „i gotovo", „eto ga" → pad · „nekad", „sjećam se" → stari film
- „prvo", „drugi korak", „na kraju" na rezu → rolete / vrata / klizanje · nova tema → zamah (ili pretapanje u mirnom stilu)

Nije previše: najviše jedan zum na ~8 sekundi (barem 3 s razmaka), jedan prijelaz na ~20 sekundi, ništa za vrijeme pjesme. Claude makne ono što ne paše uz smisao (npr. vertigo uz tužnu priču) i provjeri ime na oznaci. Svi dodani efekti su jedan korak: `vrati` ih makne sve odjednom, a `makni efekt E2` samo jedan. Popis prijedloga s razlozima je u `efekti_prijedlog.txt` u mapi projekta.

**Prijelazi** idu na rez između dva kadra: `iris na 0:12`, `rolete prije „drugi korak"`, `kroz crno na kraju priče`, `gdje su rezovi?`

- `iris` — novi kadar se otvori u krugu oko lica · `rolete` — novi kadar se spusti kroz vodoravne rolete · `vrata` — stari kadar se otvori po sredini kao dvoja vrata
- `brisanje`, `klizanje`, `zamah` (brzi zamah kamere s mutnim tragom) — lijevo, desno, gore ili dolje
- `pretapanje`, `crno` (kroz crno), `bljesak` (kroz bijelo), `prolaz` (zum kroz rez), `pikseli`
- trajanje po želji: `iris na 0:12, sporije` (0,2–1,5 s)

Prijelaz ne produljuje i ne skraćuje video: pola je na kraju jednog kadra, pola na početku drugog, a sličice koje fale uzme iz snimke odmah uz rez (kao DaVinci). Zato titlovi, glazba i zvuk ostaju na istim mjestima, a govor na rezu ostaje čisti rez. Jedan do tri prijelaza po reelu su dovoljni — na svakom rezu izgledaju jeftino. Kad je mjesta samo za jedan, Shofe radije uzme spoj dvaju tvojih klipova nego rez unutar istog klipa, a kad zum i prijelaz dođu preblizu jedan drugom, Claude dobije upozorenje i razmakne ih (0.99.88).

Svaki prijelaz Shofe pripremi zasebno i zapamti ga, pa sljedeći render (npr. nakon „povećaj titlove") ne radi nepromijenjene prijelaze ponovno. Prijelazi više ne troše dodatnu memoriju: reel 1080×1920 sa 16 prijelaza treba oko 0,5 GB RAM-a, kao i bez njih (prije 2,7 GB).

**Zvučni efekti** idu sami uz efekte: fijuk uz zamah (najglasniji točno na rezu), kratki fijuk uz klizanje, brisanje i vrata, „pop" uz iris, klikovi uz rolete, udarac uz trzaj i pad, okidač fotoaparata uz zamrzni i bljesak, zvuk koji raste uz vertigo i tiho kloparanje projektora uz stari film. Pretapanje, kroz crno, polagani zum i retro idu bez zvuka.

- `koji zvukovi postoje` — popis i datoteka `zvukovi_pregled.wav` sa svim zvukovima jedan za drugim (poslušaj)
- `bez zvuka na prijelazu E2`, `uz E3 stavi fijuk`, `udarac na 0:12`, `ding na „točno tako"`
- `zvukovi su preglasni` / `pretihi`, `bez zvučnih efekata`
- svoj zvuk: stavi datoteku u mapu projekta i reci `na 0:12 stavi moj zvuk.wav`

Zvuk efekta je uvijek tiši od glasa: Shofe prvo izmjeri koliko glasno govoriš (i oko samog efekta, ako tamo govoriš tiše) i stavi zvuk ispod toga — fijuk otprilike 9 dB tiše, projektor 20 dB. I kad tražiš „glasnije", zvuk ostaje barem 3 dB ispod glasa. Za vrijeme pjesme benda nema zvučnih efekata. Zvukove smo napravili sami (sintetizirani u Shofeu), pa ih smiješ koristiti bilo gdje, i u plaćenim objavama.

Zumovi idu prema licu i lice ostaje na istom mjestu u kadru, pa titlovi i oznake ne skaču. Efekt je vezan za riječi, a ne za sekundu: kad kasnije nešto izrežeš, efekt ostaje na istoj rečenici. Dva zuma ne idu jedan preko drugog; stari film i retro mogu ići preko zuma. Render s efektima traje malo dulje (reel od 15 s sa sedam efekata otprilike dvostruko). **U DaVinciju:** prijelazi su u timelineu pravi prijelazi (Cross Dissolve na istom rezu, iste duljine), a na svakom rezu s prijelazom je oznaka koji je prijelaz bio u Shofeu i koji DaVincijev daje isti izgled (npr. iris → Effects > Video Transitions > Iris > Oval Iris, rolete → Wipe > Venetian Blind Wipe, vrata → Motion > Barn Door) — povuci ga na rez preko pretapanja ako želiš isto. Ostali efekti (zumovi, zamrzni, stari film, retro) i zvučni efekti u timelineu su samo **oznake** cijelom duljinom efekta („Efekt E1: trzaj“) — ondje ih dodaješ sam.

### Galerija efekata (svi efekti u jednom videu)

Reci **„pokaži sve efekte"** (ili „galerija efekata"). Shofe uzme jednu rečenicu iz tvog videa (oko 3 sekunde, cijela misao) i složi jedan video u kojem se ta rečenica ponavlja, svaki put s drugim efektom: prvo bez efekta (za usporedbu), zatim zumovi, zamrzni kadar s oznakom, stari film, retro, zvučni efekt, svih 11 prijelaza (na rezu između dva ponavljanja; svako drugo ponavljanje je krupni kadar, kao druga kamera, da se prijelaz vidi) i 10 gotovih predložaka grafike. Gore u kadru piše broj i ime efekta („7/30 TRZAJ") i što radi. Sve je u tvom stilu, s tvojim titlovima i zvukovima, točno kako bi izgledalo u pravom reelu.

- dobiješ `galerija.mp4`, sliku `galerija.png` (po jedna sličica svakog efekta s imenom i vremenom) i `galerija.txt` (popis s naredbom za svaki efekt)
- samo dio: „pokaži samo prijelaze" (`--samo prijelazi`; skupine: kamera, boja, zvuk, prijelazi, grafika), „pokaži trzaj, iris i brojač" (`--samo trzaj,iris,brojac`)
- druga rečenica: „galerija od 0:12" (`--od 0:12`); brže: „galerija bez grafike" ili „brza galerija" (pola rezolucije)
- tvoj video se ne mijenja; galerija radi u mapi `_galerija` unutar projekta, pa drugi put ide brže (prijelazi i grafike iz predmemorije)

Ovdje (2 jezgre, bez grafičke) cijela galerija bez predložaka (20 efekata, 31 s) renderira se oko 2,5 minute, s predlošcima još ~3 minute. Na tvom laptopu bi trebalo biti brže. Kod predloška „mobitel" natpis s imenom efekta ode u mobitel zajedno s videom (vidi se mali) — to je zato što mobitel prikazuje gotov video.

Ono što ti se ne sviđa javi po broju: „7 je prejak", „iris neka bude sporiji", „brojač mi je presitan" — po tome dorađujem efekte.

### Grafika (kartice, brojke, mobitel)

Grafiku koju ffmpeg ne zna nacrtati (animirana kartica s cijenom, popis koraka, video koji se smanji u mobitel) Claude napiše kao malu HTML stranicu, a **HyperFrames** (besplatan, radi na tvom laptopu, bez računa i bez interneta) od nje napravi taj komad videa sličicu po sličicu. Shofe ga zatim položi točno na to mjesto u gotovom videu; ostatak videa i zvuk ostaju isti.

- `na 0:12 stavi karticu „200 eura uštede"`, `od 0:20 do 0:24 pokaži video u mobitelu`, `makni grafiku E3`
- Claude ti prije gotovog videa pokaže sliku grafike (`pokaži efekt E3`) da provjeriš tekst, slova č ć š ž đ i da ne prekriva lice ni titlove
- grafika koja se nije mijenjala ne renderira se ponovno (npr. nakon „povećaj titlove")
- **Windows bez Gita** (0.99.90): Claude tada naredbe pokreće u PowerShellu, koji je tekst grafike znao pokvariti (nestali navodnici, „uštede” i „godišnje” kao dvije naredbe). Sad Claude podatke grafike piše oblikom koji jednako radi u svakoj ljusci, a i stari oblik Shofe pročita ispravno. Isto za „bez potpisa” i „bez serije” kod tekstova za objavu.
- **Hrvatski navodnici u PowerShellu** (0.99.91): tekst s „…” (citat za rez, odgovor na stranici, naslov na sličici) PowerShell bi prepolovio. Claude ga sad piše u jednostrukim navodnicima, a ako se ipak raspolovi, Shofe to javi i ne izreže krivi dio.
- **Koja ljuska** (0.99.92): provjera (`doctor.py`) ima redak „ljuska: Claude radi u: Windows PowerShell 5.1” (ili PowerShell 7, Git Bash), da Claude zna kako pisati naredbe na tvom laptopu. Ako mi javljaš grešku, pošalji i taj redak.

Jednom treba instalirati Node.js i HyperFrames — `INSTALIRAJ.bat` to sada radi sam (prvi put skine i Chrome za render, ~150 MB). Ako nešto fali, Shofe i dalje montira, samo javi „grafika nije u videu". Provjera: `python scripts\grafika.py provjera`, probna kartica: `python scripts\grafika.py proba`. Kartica od 3 sekunde u 1080×1920 renderira se otprilike 15–20 s. Kad video ima više grafika, Shofe ih renderira **nekoliko odjednom** (do 4, koliko stane u memoriju laptopa) pa tri kartice ne traju triput dulje: na slabom računalu s 2 jezgre 67 → 48 s. Ako u isto vrijeme radi i drugi posao s grafikom, pričeka slobodno mjesto umjesto da javi grešku.

**Gotovi predlošci** (dovoljno je reći što želiš, Claude bira predložak i upiše tekst):

| predložak | za što | primjer naredbe |
|---|---|---|
| kartica | tema, savjet, naziv | „na 0:05 kartica *Očisti filter svaka 3 mjeseca*" |
| ključna rečenica | glavna rečenica riječ po riječ | „istakni rečenicu o čišćenju" |
| brojač | cijena, ušteda, postotak | „kad kažem 350 eura, neka se odbroji" |
| graf | usporedba 2–6 vrijednosti | „graf: peć 180, stara klima 120, nova 65" |
| popis | koraci, kvačice | „popis tri stvari koje provjeriti" |
| prije/poslije | stari i novi račun | „prije 180 €, poslije 65 €" |
| komentar | odgovor na komentar gledatelja | „stavi komentar od ane_kutina: …" |
| mobitel | video se smanji u mobitel | „od 0:20 pokaži to na mobitelu" |
| citat | rečenica gosta s imenom | „citat Ivana iz benda" |
| poziv na akciju | „zaprati", „spremi" na kraju | „na kraju gumb Zaprati" |

Boja grafike je boja tvog stila (žuta u Sunčanom, zelena u Udarnom…), a može i druga („kartica u narančastoj"). Grafika sama sjedne tamo gdje ne prekriva lice ni titlove (gore/dolje; na YouTube videu sa strane), a možeš reći i „kartica gore". Na reelu kartica ostavi mjesto za titl: stane odmah ispod brade (po potrebi malo manja), a titlovi dok je kartica na ekranu stoje ispod nje; kad su titlovi veliki pa ispod nema mjesta, idu iznad glave. Titl nikad ne ostane skriven ispod kartice. Ako baš želiš titlove preko grafike, reci „titlovi smiju preko grafike". Slova č ć š ž đ i brojevi na hrvatski način (1.200 eura, 2,5 %). Sliku predloška bez projekta: `python scripts\grafika.py pokazi brojac`.

### Tekst iza osobe

Veliki natpis iza tebe, kao na naslovnici časopisa: ti stojiš ispred slova, a glava ti malo zalazi u njih. Shofe na svakoj sličici izreže osobu iz pozadine (model MODNet, besplatan, radi na tvom laptopu; prvi put se skine sam, 26 MB) i tekst stavi između pozadine i tebe.

- „na početku napiši SUNČANO iza mene", „od 0:02 do 0:05 tekst *SUNČANI PUT* iza glave", „isto, ali u žutoj"
- tekst uđe odozdo i na kraju se utiša; sam sjedne iznad glave, u dio kadra koji Instagram i TikTok ne prekrivaju
- najbolje izgleda na mirnom kadru s malo prostora iznad glave (npr. prve 2–3 sekunde reela); kod jako krupnog kadra tekst se smanji ili spusti da se čita
- ne treba HyperFrames; 3 sekunde u 1080×1920 ovdje se računaju ~15 s, drugi put iz predmemorije odmah
- da vidiš hoće li raditi na nekom klipu: „probaj tekst iza mene na ovoj snimci" (`python scripts\osoba.py pokazi klip.mp4 --t 0:03`) — lijevo maska (zeleno je pozadina), desno efekt

Titlovi i naslov ostaju ispred teksta.

### Nova pozadina iza tebe

Ista maska osobe, ali umjesto teksta Shofe zamijeni cijelu sobu iza tebe — bez zelenog platna.

- „zamuti pozadinu" — tvoja soba ostane, ali mekano zamućena (kao portret na mobitelu); boja osobe ne curi u zamućenje, pa nema svijetlog ruba oko glave
- „stavi me na tamnoplavu pozadinu" — jedna boja s blagim prijelazom (`--boja #1E3A5F`)
- „iza mene neka bude slika ured.jpg" / „video more.mp4" — slika ili video pokrije cijeli kadar; kraći video se vrti u krug; uz malo zamućenja (`--zamuti 0.3`) izgleda prirodnije jer se svjetlo ne mora poklapati
- može za dio videa („od 0:05 do 0:12") ili za cijeli reel; na početku i kraju dijela pozadina se pretopi
- rub kose se očisti od stare pozadine i dobije malo svjetla nove, da ne izgleda izrezano; titlovi ostaju ispred
- tekst iza osobe i grafika stoje ispred nove pozadine; kartica ili rečenica može i **iza tebe**: „rečenica *Čista klima, zdrav dom* gore iza mene" (`--iza`)
- ako u tom dijelu nema osobe u kadru (ruke, uređaj), pozadina se ne mijenja i Shofe to kaže
- traje ~0,45 s po sličici prvi put (3 sekunde ≈ 40–45 s ovdje na 2 jezgre; cijeli reel od 60 s ~15 min), drugi put iz predmemorije
- probaj u galeriji efekata (broj „pozadina") i javi kako izgleda rub kose i ruke

### Klon: dvaput ti u kadru

Shofe izreže tebe iz drugog trenutka snimke i stavi te pokraj i malo iza samoga sebe — kao da te je dvoje.

- „kloniraj me od 0:05 do 0:09" — klon radi isto što i ti, sekundu kasnije (kao jeka)
- „klon iz 0:30" — klon je ono što si radio na 0:30 (npr. kimaš, smiješ se, prekrižiš ruke dok ti pričaš)
- „klon neka samo stoji" — mirna poza iz tog trenutka (`--zamrzni`)
- sam ode na stranu gdje ima više mjesta (ili „klon lijevo"), malo je manji od tebe (dalje u sobi, `--velicina 0.85`), ti si uvijek ispred; ima mekanu sjenu, pojavi se i nestane pretapanjem
- ako ti je rame odrezano rubom kadra, Shofe klona zrcali da taj rez ostane na rubu (inače bi se vidjela ravna crta); ako imaš natpis na majici, reci „klon bez zrcala"
- najbolje radi kad mobitel stoji na stalku i pokraj tebe ima malo mjesta; ako se kamera miče, pozadina klona se ne poklapa
- titlovi ostaju ispred; nova pozadina i klon idu zajedno (klon stoji na novoj pozadini)
- probaj u galeriji efekata (broj „klon")

### Treperi li rub?

`python scripts\osoba.py treperenje moj_klip.mp4 --od 0:10 --do 0:16` izmjeri koliko rub maske titra (ispod 4 % mirno, iznad 8 % vidi se) i spremi sliku `moj_klip_treperenje.png`. Shofe sad masku zaglađuje kroz vrijeme gdje se slika ne mijenja, pa rub i tijelo manje titraju. Ako ti se učini da rub kose ili ramena „pleše", pokreni ovo na tom klipu i pošalji mi broj.

## Isječci za mreže

Iz dulje snimke (epizoda podcasta, dulji YouTube video) Shofe predloži kratke isječke od 20 do 60 sekundi:

- `napravi isječke iz ove epizode` ili `predloži 10 klipova za Instagram i TikTok`
- `daj još isječaka` (novi se ne preklapaju s onima koje već imaš ni s odbačenima)
- `uzmi K1 i K3`, `K2 ne, preduga je uvodna priča`

Shofe isproba svaki niz cijelih misli koji traje 20–60 s i ocijeni ga: počinje li jako (pitanje, broj, obraćanje gledatelju, prijelaz s pauzom), završava li zaokruženo (kraj rečenice, misao ne ide dalje, nema pozdrava ni promjene teme u sredini), koliko je sadržajan i živ. Isječak nikad ne počinje rečenicom kojoj treba ona prije („A onda…", „To je zato…"). Od verzije 0.99.4 ne počinje ni završava rečenicom koja je samo pozdrav ili obraćanje („Bok ljudi.", „Hvala lijepa.", „Poštovani gosti.") — isječak kreće od prve rečenice sa sadržajem. Izmjereno na 26 minuta pravog govora (govori zastupnika): kad Claude upiše najjače trenutke, Shofeovi prijedlozi po pravilima (cijele rečenice, bez pozdrava i tuđih riječi na rubu, 20–60 s) prolaze 8–10 od 10 umjesto 6–7, a od 10 prijedloga Claude (Opus) za objavu preporuči njih 5 koji i po pravilima stoje. Zatim Claude pročita svaki prijedlog i da mu ocjenu 1–10 s jednom rečenicom zašto, plus naslov i hook za one dobre. Dobiješ popis od najboljeg prema slabijem; cijeli tekst svakog isječka je u `shofe_projekt/isjecci.txt`. Od verzije 0.99.5: ako Claude nađe manje od 5 isječaka koje bi objavio (ocjena 7 ili više), sam još jednom potraži 5 novih i ocijeni ih prije nego ti pošalje popis — ali ocjene ne diže da bi ih bilo 5. Ako snimka ni tada nema više jakih dijelova, reći će ti iskreno koliko ih ima (na suhim govorima zastupnika to je bilo 3–6). Uz to te Claude više ne bi trebao iznenaditi isječkom koji počinje s „Naime, …“ ili pozdravom („Hvala lijepa gospodine …, “) — Shofe ga na to upozori, a pozdrav na početku rečenice izreže.

Od verzije 0.99.8 naslov i hook isječka (velik tekst u prvim sekundama) kažu samo ono što se u isječku čuje: tvoje ili govornikove riječi skraćene, opis teme ili pitanje — nikad suprotno od rečenog, bez ispuštenog uvjeta i bez slike prebačene na drugu stvar. Hook u navodnicima („…“) mora biti doslovno iz isječka, inače Shofe upozori. Zaseban Claude u ulozi tebe pregledao je naslove i hookove za isti govor zastupnika: sa starim uputama bez ispravka bi prošlo oko polovice do dvije trećine, s novima 84–92 %, i nijedan koji bi trebalo prepisati. Isto vrijedi za hashtagove u tekstovima za objavu: samo teme o kojima se u videu govori.

Kad odabereš, reci `napravi odabrane isječke` (ili `napravi K1 i K3`, `K2 u stilu udarno`). Shofe ih montira jedan za drugim u mapu `shofe_projekt/isjecci/`:

- `K1_najveca-greska-kod-klime.mp4` — isti stil, titlovi i zvuk kao tvoj reel, s Claudeovim hookom u prvim sekundama; pauze, poštapalice i ispravci imena iz glavnog projekta vrijede i ovdje
- uz svaki: `.srt` (titlovi za YouTube), `.fcpxml` (DaVinci) i `pregled.png` (prva sekunda i sredina svakog isječka na jednoj slici, za brzi pogled)
- glavni video i njegove verzije ostaju netaknuti; ako promijeniš naslov ili stil i ponovno napraviš isječak, stari se zamijeni
- kad odobriš još jedan isječak i opet kažeš `napravi odabrane isječke`, Shofe napravi samo novi i one koje si u međuvremenu mijenjao; gotovi i nepromijenjeni se preskaču (piše „K1 već gotov i nepromijenjen"). Za sve ispočetka: `napravi isječke ponovo`

Za vertikalne isječke iz vodoravne snimke razgovora prvo neka kadar prati govornika (vidi niže), pa tek onda isječci. Kod podcasta s više kamera (Sunčani4M) to ne treba: isječci su sami uspravni iz kamera (vidi „Podcast").

## Tekstovi za objavu

Za gotov reel ili isječke reci `napiši tekstove za objavu` (ili `opis za Instagram`, `naslov za YouTube`). Claude napiše poseban tekst za svaku mrežu:

- **Instagram**: prvi redak koji uvuče (to se vidi prije „više"), kratki savjet iz videa, poziv (spremi, pošalji, komentiraj) i 3–5 hashtagova
- **TikTok**: kraće, s riječima koje ljudi traže, često pitanje za komentare
- **YouTube**: naslov do ~60 znakova (tema na početku) i kratki opis; za uspravni video do 3 min to je Short

Koje mreže dobiju tekst ovisi o samom videu: uspravni (9:16) ili kvadratni do 3 minute → Instagram, TikTok i YouTube Shorts; vodoravni → samo YouTube. Uspravni isječak iz vodoravne epizode Sunčani4M zato dobije sve tri mreže.

Shofe provjeri pravila mreža (Instagram i TikTok dopuštaju najviše 5 hashtagova, YouTube naslov do 100 znakova…) i upozori na broj ili cijenu koja se ne čuje u videu, da ništa ne bude izmišljeno. Od verzije 0.99.6 upozori i kad u navodnicima („…“) piše nešto što u videu nije rečeno točno tim riječima — citat mora biti doslovan, inače se prepričava bez navodnika. Izmjereno na tri isječka govora zastupnika: tekstovi četiri Claudea (Opus i Sonnet) svi su prošli pravila mreža, bez izmišljenih brojeva i imena i s pravim kvačicama. Od verzije 0.99.7 Claude piše samo ono što se u videu čuje i onako kako je rečeno (uvjeti i ograde ostaju, ništa dopisano), a kad u videu ne govoriš ti (gost, političar, intervju), u tekstu svake mreže piše tko to kaže — nikad kao tvoja tvrdnja ni kao stav institucije („Europski parlament traži…" za govor jednog zastupnika). Zaseban Claude u ulozi tebe pročitao je tekstove za ista tri isječka: sa starim uputama objavio bi bez ispravka 0–3 od 3 (ovisno o piscu), s novima 2–3 od 3 kod svakog pisca. Gotovo je u `reel_v3.objava.txt` (ili `isjecci/K1_….objava.txt`) uz video: tekst za svaku mrežu između crta, samo kopiraš. Sve zajedno je u `shofe_projekt/objava.txt`. Shofe ništa ne objavljuje sam.

**Serije**: reci jednom `za SF klimu uvijek dodaj #sfklima i #kutina, a na kraju napiši „SF klima Kutina — montaža i servis"` i Claude to zapamti kao seriju (vrijedi u svim budućim projektima, i nakon ponovne instalacije). Isto za Sunčani put, Sunčano AJMO! i Sunčani4M, s napomenom o tonu („opuštenije", „uvijek pozovi na poruku za ponudu").

## Naslovna sličica

Reci `napravi naslovnu sličicu` (ili `thumbnail za K1`, `cover za reel`). Shofe pregleda video svakih pola sekunde i izabere najbolji kadar: lice veliko, oštro, otvorene oči, dobro osvijetljeno, okrenuto prema kameri. Claude napiše kratki tekst (2–5 riječi, ključna riječ u boji stila), pogleda rezultat i napravi:

- `reel_v3.naslovna_9x16.jpg` — za Instagram, TikTok i YouTube Shorts; lice i tekst su u sredini koju Instagram pokazuje na tvom profilu (3:4), daleko od gumba aplikacija
- `reel_v3.naslovna_16x9.jpg` — za YouTube; iz vodoravne snimke uzme širi kadar s krupnim licem, a tekst stavi sa strane
- `reel_v3.naslovna_kandidati.jpg` — 6 najboljih kadrova s ocjenom; reci `uzmi treći kadar` ili `naslovna iz 0:12`
- `reel_v3.naslovna_pregled.jpg` — obje sličice na jednoj slici (crvene crtice = što Instagram odreže na profilu)

Možeš reći i `drugi tekst na naslovnoj: …` (kadar ostaje) ili `naslovna bez teksta`. Za isječke: `napravi naslovne za sve isječke`. Shofe ništa ne objavljuje sam: na Instagramu i TikToku izabereš „Uredi naslovnicu → iz galerije", na YouTubeu u Studiju „Sličica → Prenesi".

## Verzije

Svaki render je nova verzija: `reel_v1.mp4`, `reel_v2.mp4`... u mapi `shofe_projekt`. Ništa se ne briše, a originalni klipovi se nikad ne diraju. Možeš reći:

- `pokaži verzije` — popis s datumom, trajanjem, stilom i jednim retkom što se promijenilo prema prethodnoj
- `vrati verziju 2` ili `vrati kako je bilo u prvoj verziji` — montaža se vrati na tu verziju; video te verzije već postoji, pa nema čekanja na render. Novije verzije ostaju, a i ovo se može poništiti („ipak ne").
- `što se promijenilo od verzije 2?` ili `usporedi verziju 1 i 3` — koje su rečenice otišle ili se vratile (s vremenom u videu i zašto), promijenjeni stil, titlovi, boje, naslov i ispravci teksta
- `nazovi verziju 3 „za Instagram"` — da je poslije lakše nađeš

Nakon „vrati verziju 2" vremena u sljedećim naredbama čitaju se iz `reel_v2`, jer tu verziju gledaš.

## Titlovi za YouTube (SRT)

Uz svaki video Shofe sam napravi i datoteku titlova istog imena: `reel_v3.mp4` → `reel_v3.srt`. To su klasični titlovi za čitanje (cijele fraze, najviše dva retka), s ispravljenim imenima i pravopisom, točno u vremenu gotovog videa — i nakon rezova i ubrzanja.

- **YouTube:** u YouTube Studiju → Titlovi → Dodaj → Prenesi datoteku → „S vremenskim oznakama" → odaberi `.srt`. YouTube ih tada pokazuje kao prave titlove (gledatelj ih uključi/isključi), a pomažu i pretrazi.
- **Dulji YouTube video:** reci „bez titlova u videu" pa prenesi samo `.srt`, inače se vide dvaput.
- **VLC** ih sam učita jer imaju isto ime kao video; **DaVinci**: File > Import > Subtitle.
- Za web stranicu reci „napravi i VTT titlove"; za stariju verziju „titlovi za verziju 2".

### Engleski titlovi

Reci „napravi i engleske titlove" (ili „prevedi titlove na engleski"). Claude prevede svaki titl i Shofe napiše `reel_v3.en.srt` — isto vrijeme kao hrvatski, najviše dva retka, imena (Sunčani4M, SF klima, Kutina) ostaju kako jesu.

- Od tada **svaki novi render sam napravi i `.en.srt`**: Shofe pamti prijevode, pa nakon rezova Claude prevodi samo rečenice koje su nove ili promijenjene.
- **YouTube:** Studio → Titlovi → Dodaj jezik → engleski → Prenesi datoteku → `reel_v3.en.srt`. Gledatelj tada bira hrvatske ili engleske titlove.
- **VLC** ih nađe sam (Titlovi → Podnaslovna traka); prijevode možeš pročitati i ispraviti u `prijevod_en.json` u mapi projekta.
- Može i drugi jezik: „prevedi titlove na njemački" → `reel_v3.de.srt`.

## DaVinci Resolve

Uz svaki video Shofe napravi i **timeline za DaVinci**: `reel_v3.mp4` → `reel_v3.fcpxml` (+ `reel_v3.srt`). U njemu su tvoje **originalne snimke** s mobitela s istim rezovima kao u Shofeovu videu, isto kadriranje i zumovi, glazba na zasebnoj traci, prijelazi (kao pretapanje) i oznake (stil, naslov, zumovi, prijelazi, efekti). Zvuk i boja su neobrađeni — to doradiš sam. Radi i s besplatnim DaVincijem (verzija 18 ili novija).

1. U DaVinciju otvori novi projekt (u postavkama projekta stavi 30 fps i rezoluciju videa, npr. 1080×1920 za reel).
2. **File > Import > Timeline** → odaberi `reel_v3.fcpxml` (ostavi uključeno „Automatically import source clips into media pool").
3. **File > Import > Subtitle** → `reel_v3.srt`, pa titlove povuci na timeline (počinju na 00:00).

- Ako si originalne snimke premjestio, DaVinci pita gdje su (Relink). Ako ih više nema, Shofe sam koristi pripremljeni `source.mp4`.
- Za stariju verziju reci „DaVinci za verziju 2".
- Ako u DaVinciju kadar vodoravne snimke nije isti kao u Shofeu, reci „DaVinci iz pripremljenog videa" (koristi već izrezani `source.mp4`).

**Špica i poglavlja u DaVinciju.** Timeline epizode ima **špicu na istom mjestu** kao Shofeov video: uvodnu (i iza najave), odjavnu na kraju. Tvoj intro/outro je ondje kao original (zvuk neobrađen), a generirana kartica je u mapi projekta `spica/` (ne briši je). **Poglavlja** (ista kao u opisu za YouTube) su oznake u timelineu, a uz timeline dobiješ i `reel_vN.poglavlja.edl` — tako ih DaVinci upiše kao poglavlja u izvezeni video:

1. U Media Poolu desni klik na timeline > **Timelines > Import > Timeline Markers from EDL** → `reel_vN.poglavlja.edl` (dobiješ zelene oznake s imenima poglavlja).
2. Na stranici **Deliver** (format MP4 ili QuickTime) uključi **Chapters from Markers** i odaberi boju **Green**.

Ako ti zelene oznake sjednu sat vremena iza videa, timeline u DaVinciju počinje od 01:00:00:00 — javi Shofeu.

**Podcast u DaVinciju.** Za epizodu Sunčani4M timeline nije gotov video nego tvoje **originalne kamere**:

- **V1** — program kakav je Shofe montirao: na svakom kadru originalna snimka kamere koju je Shofe izabrao (isti izrez, i za uspravni mobitel), bez zvuka kamere.
- **V2, V3, V4…** — iznad svakog kadra ostale kamere u istom trenutku, svaka kamera uvijek na svojoj traci. **Isključene su** (sive). Ako želiš drugu kameru na nekom mjestu, klikni taj komad i pritisni **D** (Enable Clip) — on prekrije kadar ispod. Ili ga razreži (B) pa uključi samo dio.
- **A1** — zvuk glavnog snimača (ili glavne kamere) ispod cijele epizode; glazba, ako je ima, ispod njega.
- Postavke projekta: 1920×1080, 30 fps. Ako se ipak pojavi i zvuk kamera, utišan je (−96 dB) — možeš ga pojačati ako želiš zvuk prostora.

**Uspravni isječak epizode u DaVinciju.** I `isjecci/K1.fcpxml` je iz **originalnih kamera** (postavke projekta 1080×1920, 30 fps):

- **V1** — kadar po kadar kamera onoga tko govori, isto uokvirena kao u Shofeovu isječku (i zumovi).
- **Podijeljen kadar** (gore/dolje) su dva komada: gornja osoba na **V1**, donja na **V2**, svaka izrezana na svoju polovicu (Inspector > Cropping), s tamnom crtom između.
- **V3** — Shofeova gotova uspravna slika (bez titlova), **isključena**. Ako ti podijeljen kadar u DaVinciju izgleda krivo (npr. obje osobe preko cijelog kadra), klikni komad na V3 i pritisni **D** — to je točno slika iz Shofea.
- **A1** — zvuk glavnog snimača. Titlovi: File > Import > Subtitle > `K1.srt`.
- Ne briši mapu `isjecci/izvor_9x16/` (V3 je iz nje; ako originalne kamere premjestiš, cijeli timeline je iz nje).

## Karta videa

Prije montaže Shofe napravi „kartu videa" (`analiza.txt` u mapi `shofe_projekt`): gdje su tišine, koliko je glasno, koliko brzo pričaš, gdje su rezovi, i koji su dijelovi mutni, pretamni ili presvijetli. Claude zatim iz teksta dopiše teme i najjače trenutke (hook, poanta, smijeh, savjet). Pitaj npr.:

- `što je u ovom videu?` ili `koji su najjači trenuci?`
- `ima li mutnih ili tamnih dijelova?`

Kartu možeš i **vidjeti**: u mapi `shofe_projekt` je `pregled.html` — dvoklik i otvori se u pregledniku (radi bez interneta). Gore je video i popis najjačih trenutaka, ispod vremenska crta: glasnoća s tišinama, tko kad govori (u boji), teme, trenuci (veći krug = bolja ocjena) i loši kadrovi. Klik bilo gdje (trenutak, tema, rečenica u transkriptu, mjesto na crti) skoči na to mjesto u videu. Gumbi **+ / −** zumiraju crtu (ili Ctrl + kotačić miša), a u transkriptu možeš tražiti riječ. Možeš reći i `pokaži kartu videa`.

Za dulje snimke i podcast karta se radi uvijek; za kratki reel po potrebi.

Na snimci od 5 minuta i dulje analiza je oko 3× brža (od verzije 0.70): zvuk se mjeri istodobno sa slikom, a slika se čita bez „B-sličica" (svaka treća-četvrta sličica je dovoljna za rezove i mutne kadrove). Rez se tada može pokazati najviše desetinku sekunde kasnije; na epizodi iz Shofeove režije rezovi su točni. Ako ti zatreba svaka sličica, reci `analiziraj sve sličice` (`--sve-slicice`).

### Koliko brzo radi na mom laptopu?

Reci Claudeu `koliko brzo Shofe radi na mom laptopu?` (ili sam: `python doctor.py --brzina`). Shofe uzme 2 minute govora iz tvog projekta (prednost ima epizoda s više govornika; možeš dati i snimku: `python doctor.py --brzina "C:/Videi/ep12.mp4"`), na kopiji izvrši sve korake karte — transkripciju na dva načina, govornike, analizu i pjesme — i ispiše tablicu: koliko je trajao svaki korak i **koliko bi trajala karta za epizodu od sat vremena** (cilj: najviše 20 minuta). Traje nekoliko minuta; tvoji projekti se ne mijenjaju, a kopija se na kraju obriše.

Na kraju dobiješ preporuku:
- ako je Parakeet već skinut (nakon prve epizode), izmjeri se i on (red „transkripcija Parakeet ← epizoda”) i procjena za sat epizode je s njim, jer epizode idu Parakeetom; ako još nije skinut, Shofe to napiše, a procjena je za whisper (prva epizoda bit će brža od nje);
- cilj dostignut ili blizu → ostani na modelu large-v3-turbo (najtočniji hrvatski), dugu epizodu pusti u pozadini;
- puno sporije → za duge epizode `--model small` (oko 2× brži, ali više krivih riječi); provjeri ga s `python doctor.py --brzina --model small`;
- model „medium" na procesoru **nije brži** od turba, pa ga Shofe ne preporučuje.

Usput isproba i **drugu biblioteku za računanje** (red „skupno, MKL" ili „skupno, oneDNN"). Transkripcija na Intelovim procesorima zadano koristi Intelov MKL, a na AMD-ovim (npr. Ryzen) oneDNN — a na nekim procesorima je ona druga osjetno brža. Ako je druga barem 10 % brža, Shofe je zapamti za tvoj laptop i odonda je koristi sam (ispiše npr. `Na ovom procesoru MKL transkribira 1.30× brže od oneDNN … transcribe.py ga odsad koristi sam`). Ne moraš ništa namještati.

Ako možeš, pošalji mi (agentu) taj ispis u issue na GitHubu — to je prvo pravo mjerenje na tvom laptopu.

## Shofe stranica (projekti u pregledniku)

Reci Claudeu `otvori Shofe` (ili `pokaži projekte`) i u pregledniku se otvori Shofeova stranica — radi samo na tvom laptopu (`http://127.0.0.1:8765`), bez interneta.

- **Projekti:** svaki projekt sa sličicom, formatom, trajanjem, hookom i koracima koji su gotovi (transkript, analiza, render, isječci…). Gore možeš tražiti po imenu. Novi projekti se pojave sami; stare dodaš rečenicom `dodaj mapu C:/Users/…/Videi na stranicu`.
- **Projekt** ima tri stupca:
  - lijevo **materijali**: verzije videa (v3, v2… s nazivom i datumom), gotovi isječci, izvorna snimka, originalni klipovi (crveno „nema datoteke" ako si ih premjestio), naslovne i ostale slike, tekstovi i datoteke za DaVinci;
  - u sredini **video s valnim oblikom zvuka**: sive pruge su tišine (pola sekunde i dulje). Gornja traka je cijeli video, donja uvećanih 20 sekundi oko mjesta koje gledaš, s duljinom svake tišine. Klik na valni oblik skoči tamo; **‹ tišina / tišina ›** (ili tipke `[` i `]`) skaču na prethodnu/sljedeću tišinu, razmaknica pokreće i zaustavlja, strelice ±1 s (sa Shiftom ±5 s);
  - desno **kartice isječaka**: ocjena, zašto, naslovna sličica, status (odobren zeleno, odbačen blijedo, vraćen narančasto); **▶ pusti** odsvira isječak iz izvorne snimke, **gotov video** pusti renderirani isječak. Bez isječaka su tu najjači trenuci.
- **Odobri / odbij na kartici:** **✓ Odobri** i **✗ Odbij** (drugi klik poništi). **✎ Napomena** → napiši što ne valja („počni od pitanja", „skrati kraj") i **Vrati Claudeu s napomenom** (ili Ctrl+Enter); zatim Claudeu reci `popravi isječke koje sam vratio`. Može i **Odbij s napomenom**. Sve se odmah spremi u projekt — Claude vidi isto što i ti.
- **Tekstovi za mreže na kartici:** kad je Claude napisao tekstove za isječak, otvori **Tekstovi za mreže**, odaberi Instagram / TikTok / YouTube i klikni **Kopiraj** (YouTube ima i naslov). Ispod piše broj znakova i hashtagova i što treba popraviti. Naslovnu sličicu otvoriš klikom na nju. Ako tekstova još nema, kartica ti kaže što reći Claudeu.
- **Naredba za Claudea:** ispod valnog oblika napiši što želiš, običnim riječima („makni ovaj dio", „skrati na 45 sekundi", „napiši tekstove za K2") i klikni **Pošalji Claudeu** (ili Ctrl+Enter). Uz naredbu ide i video i trenutak koji gledaš (kvačica „uz 0:42 u v3"), pa „makni ovo" znači baš to mjesto. Na početnoj stranici je isto polje za stvari bez projekta („napravi reel od klipova u mapi …"). Stranica ne može sama pozvati Claudea, pa mu zatim reci **`napravi što sam napisao na stranici`** (gumb Kopiraj ti to kopira). Na stranici vidiš stanje svake naredbe — *čeka Claudea*, *Claude radi*, *gotovo* — i Claudeov kratak odgovor; nova verzija se sama pojavi u materijalima. Dok Claude nije počeo, naredbu možeš **povući**.
- **Epizoda Sunčani4M na stranici:** lijevo su **Kamere i zvuk** — svaka kamera i diktafon s ulogom (široki kadar, krupni kadar · Marko, zasebni zvuk ★ glavni), koliko je kasnije ili ranije krenula i koji dio epizode snima; crveno piše ako je sinkronizacija nesigurna ili datoteke nema. **Klik na kameru pusti tu originalnu snimku u istom trenutku** koji gledaš (dobro za provjeru sinkronizacije i kadrova), a klik natrag na verziju vrati te na isti trenutak u gotovoj epizodi. Ispod valnog oblika su **trake**: tko govori (svaki govornik svoja boja), koja je kamera u programu (krupni kadar ima boju svog govornika), pjesme i teme — na gotovoj verziji to su poglavlja za YouTube sa špicama. Prijeđi mišem preko trake: „Marko govori · kamera MVI_2203 (krupni) · P1 …". Ako se kamera s GoPra ne pušta (H.265), stranica to kaže; Shofe s njom i dalje radi.
- **Napravi bez Claudea:** ispod valnog oblika su gumbi **Render** (nova verzija u punoj kvaliteti), **Brzi pregled** (nova verzija u pola rezolucije, brzo) i **Render odobrenih isječaka**. Rade isto što i Claude kad mu to kažeš, ali bez razgovora: vidiš što se radi („Renderiram reel_v4.mp4", „isječak 2 od 5"), traku s postotkom i koliko je još otprilike ostalo, a gore desno je narančasta oznaka posla i dok si na drugom projektu. **■ Zaustavi** odmah prekine i makne samo nedovršeni video (ništa staro se ne dira; zaustavljeni render ne postaje verzija). Kad završi, novi video se pojavi u materijalima, a gumb **▶ v4** ga pusti. **Render odobrenih isječaka** radi samo nove i promijenjene isječke: na gumbu piše npr. „(1 novi, 2 gotova)". Isječak koji je već renderiran i nije se mijenjao (granice, hook, naslov, stil, glazba, ispravljene riječi) se preskače; kad su svi gotovi, gumb je siv i piše zašto. Ako ih ipak želiš ponovo (npr. nakon nadogradnje Shofea), reci Claudeu „renderiraj isječke ponovo". Ako nešto ne valja (npr. isječak nema hook ili je prekratak), piše zašto — gumb **Pošalji Claudeu** pošalje mu tu poruku kao naredbu. Radi jedan posao u isto vrijeme; ako gumb nije dostupan, ispod piše zašto (npr. „nijedan isječak nije odobren").
- Zaustavi je s `zaustavi stranicu` (ili samo zatvori laptop — ne smeta).

## Tko govori

Kad u snimci govori više ljudi (podcast, intervju, gost u autu), Shofe prepozna tko govori i svaku rečenicu pripiše govorniku. Claude iz razgovora zaključi tko je tko (ili te pita) i upiše imena, pa u transkriptu piše `Marko: …`, `Ivan: …`. Pitaj npr.:

- `tko sve govori u ovoj epizodi i koliko?`
- `u snimci smo nas trojica, prvi je Marko, drugi Ivan`

Radi na procesoru, bez interneta (prvi put skine dva mala modela, ~36 MB), oko 7× brže od trajanja kratke snimke, a dugu snimku (epizodu) još 2–3 puta brže: za sat razgovora nekoliko minuta. Ako znaš koliko vas govori, reci Claudeu — tada je točnije. Vrlo kratki odgovori („Da.", „Točno.") ponekad dobiju krivog govornika.

Izmjereno na pravim hrvatskim glasovima (zastupnici iz Europskog parlamenta, 10 minuta razgovora): dva muška glasa, muški i ženski, trojica, pa i dva muška glasa u buci auta — 98–100 % rečenica s pravim govornikom i gotovo uvijek točan broj govornika, i bez da kažeš koliko vas je. Kratki komadić nečijeg glasa (smijeh, kašalj, dvoje u isti glas) više ne postaje „novi govornik". Na satu razgovora (kao epizoda) Shofe više ne izmisli četvrtog govornika od pola minute nečijeg glasa koji je zvučao malo drukčije: mali „govornik" (manje od 2 % govora, u satu ispod minute) ostaje samo ako mu je glas jasno drugačiji. Zato gost koji u cijeloj epizodi kaže samo par rečenica ponekad dobije glas najsličnijeg od vas — ako je bio gost, reci Claudeu koliko vas je govorilo. Ako ipak vidiš govornika kojeg nema ili su dvojica spojena u jednog, reci Claudeu koliko vas je.

## Kadar prati govornika

Kad od vodoravne snimke (podcast, intervju, dvoje u autu) radiš reel ili isječak 9:16, Shofe može sam pomicati kadar na onoga tko govori. Reci npr.:

- `kadar neka prati onoga tko priča`
- `vrati kadar na sredinu`

Shofe nađe lica u originalnim snimkama, iz govornika i pokreta usana zaključi tko kada govori i ponovno složi video. Ponaša se kao montažer: na drugog govornika prelazi rezom (ne švenkom), kratko „da" ili smijeh ne mijenja kadar, kamera miruje dok se samo njišeš, a ide za tobom kad se pomakneš. Kad govori netko koga nema u slici, kadar ostaje gdje je. Najbolje radi nakon „tko govori" (vidi gore). Rezovi, titlovi i verzije ostaju isti, a i DaVinci timeline dobije rez na svakoj promjeni govornika. Radi na procesoru, bez interneta.

## Podcast: više kamera i zasebni zvuk

Kad epizodu snimaš s 2–3 kamere i možda zasebnim snimačem zvuka, Shofe ih sam poravna po zvuku — bez klapne i bez ručnog pomicanja. Kamere smiju krenuti u različito vrijeme. Reci npr.:

- `ovo su snimke epizode 12, sinkroniziraj kamere i zvuk` (i daj mapu sa snimkama)
- `kamera 3 nije dobro sjela, počinje otprilike 12 sekundi prije zvuka`

Glavna vremenska crta je zasebni zvuk (ako ga ima), inače najdulja kamera. Shofe za svaku kameru izmjeri gdje počinje (na tisućinku sekunde) i koliko joj sat žuri ili kasni (kamere znaju odlutati i desetinku-dvije na sat; Shofe to ispravi). Dobiješ `sinkro_provjera.mp4` — 10 sekundi svih kamera jedna uz drugu sa zvukom: usne moraju pratiti glas — i `sinkro.png`, gdje se vrhovi glasnoće svih izvora moraju poklapati. Snimka koja nije iz iste epizode ili nema zvuka bit će označena za provjeru. Za sat snimke treba oko minutu (najviše traje čitanje zvuka iz videa).

Od verzije 0.99.9 sinkronizacija je provjerena i na pravom hrvatskom govoru u uvjetima auta u vožnji: dvije kamere s bukom motora i ceste, odjekom kabine, različitim mikrofonima (akcijska kamera, mobitel), uključene pola minute prije ili poslije zvuka, s satom koji žuri ili kasni ~0,3 s na sat. Na epizodi od sat vremena svaka minuta je točna na nekoliko tisućinki sekunde (cilj je jedan kadar, 33 ms), i kad je buka motora glasnija od govora. Prije je kamera s jako glasnim motorom znala ostati „nije pronađena".

Od verzije 0.99.10 govor u gotovom videu više ne kasni za slikom: čišćenje šuma govora (ffmpeg-ov afftdn) pomicalo je zvuk 25 tisućinki sekunde iza slike u svakom videu (reel, epizoda, isječak). Malo, ali uz ostale sitne pomake usne su znale „zaostajati”. Isto tako slika kamere u epizodi iz više kamera i u uspravnom isječku znala je biti do 40 tisućinki sekunde *ispred* zvuka (svaki kadar počinjao je od prve sličice kamere iza reza, a kamera snima 25 ili 50 sličica u sekundi, a video 30); sad svaki kadar počinje točno u trenutku reza. Provjereno na cijeloj epizodi iz tri kamere u autu: u kabini bljesne i u istom trenutku se čuje kratki ton (kao klapa), a u gotovom videu bljesak i ton stoje zajedno (najviše jedan kadar), i poglavlja za YouTube počinju točno na početku teme.

### Kamera na onoga tko govori

Nakon sinkronizacije reci npr.:

- `montiraj epizodu, kamera neka prati onoga tko priča`
- `kamera 2 snima Ivana` (ako Shofe krivo pogodi)
- `manje širokih kadrova` / `više širokih kadrova` / `brži rezovi`

Shofe prvo složi epizodu u širokom kadru, prepozna tko govori (transkript + govornici), pa sam pogleda svaku kameru: kamera s jednim licem je krupni kadar te osobe (prepozna je po usnama dok govori), kamera s dvoje-troje ljudi je široki kadar. Onda montira kao režiser: dok netko govori, vidi se njegova kamera; kad pričate u isti glas ili se brzo dobacujete, široki kadar; gost bez svoje kamere i dulja tišina također idu u široki kadar; kratko „aha" ne prebacuje kameru, a svaki kadar traje barem 2 sekunde. U dugom monologu svakih 30-ak sekundi na tren uskoči široki kadar. Kamera koja je u tom trenutku ugašena se ne bira. Zvuk je uvijek onaj najbolji (zasebni snimač). Dobiješ `rezija.png` (koja kamera kad) i gotov 16:9 video epizode, na kojem dalje radi sve ostalo: rezanje, titlovi, isječci, DaVinci. Timeline za DaVinci je iz originalnih kamera, s ostalim kamerama na trakama iznad (vidi „Podcast u DaVinciju").

**Prvi korak je samo skica.** Da bi Shofe znao tko govori, prvo mu treba zvuk epizode, pa prvi put složi brzu **radnu skicu**: široki kadar u maloj slici koja se mijenja svake sekunde-dvije, a zvuk je pravi. Za sat epizode to je nekoliko minuta umjesto dvadesetak. Pravi video epizode (puna slika, kamera prati govornika) složi se kad Shofe zna tko govori. Iz skice se ne može renderirati — ako je slučajno pogledaš, nije pokvarena, samo još nije gotova.

**Promjene režije su brze.** Prvi pravi video epizode Shofe kodira cijeli (na laptopu s 2 jezgre otprilike koliko traje epizoda). Kad poslije kažeš `kamera 2 snima Ivana`, `manje širokih kadrova` ili popraviš granice pjesme, ponovno se kodiraju samo kadrovi koji su se promijenili, a ostali se samo spoje — umjesto pola sata to je često minuta-dvije. Ispiše npr. „Kadrova 412: 380 već kodiranih, kodiram 32". Shofe pamti i tko je na kojoj kameri, pa kod takvih promjena ne traži lica ponovo (ispiše „zapamćeno"); traži ih iznova tek kad se promijene govornici, sinkronizacija ili snimka kamere. Ako se pjesme traže prije montaže epizode (Shofe to radi sam), cijela epizoda se kodira samo dvaput umjesto triput.

**Isječci iz epizode (9:16).** Kad iz epizode napraviš isječke (`napravi odabrane isječke`), Shofe ih ne reže iz 16:9 epizode nego ih ponovno složi iz originalnih kamera, uspravno: dok netko govori, cijeli kadar je njegovo lice iz njegove kamere (mobitel snimljen uspravno ide kakav jest); ako nema svoju kameru, Shofe izreže njegovo lice iz širokog kadra. Kad pričate u isti glas ili se brzo dobacujete, kadar se podijeli: gore jedan, dolje drugi. Kad govori gost kojeg nijedna kamera ne snima, vidite se vas dvojica kako slušate. Zvuk, titlovi, hook i rezovi isti su kao inače; samo dok je kadar podijeljen, titlovi stoje na sredini, na spoju gornjeg i donjeg dijela, da ne prekriju usta onoga dolje. Naslovna sličica takvog isječka (`napravi naslovne za isječke`) uzima lice iz kamere govornika, radije kadar s jednim licem nego podijeljen, a 16:9 za YouTube iz originalne kamere te osobe. Ako ipak želiš vodoravne isječke (npr. za YouTube), reci `isječke vodoravno` (`--format 16:9`). Za svaki isječak u mapi `isjecci/izvor_9x16/` ostaje njegov uspravni izvor; ne briši ga ako ćeš isječak otvarati u DaVinciju.

### Nastupi bendova: pjesma se ne reže

Kad u autu svira bend, Shofe pjesmu pronađe sam (prvi put skine mali model od 6 MB) i nikad je ne reže iznutra: pauze između strofa, instrumentalni dijelovi i pljesak na kraju ostaju, nema titlova preko pjesme, a zvuk pjesme ne prolazi kroz čišćenje šuma i kompresor za govor (oni pojedu činele i bas) nego kroz blagu obradu za glazbu. Pozadinska glazba šuti dok bend svira. Radio koji svira ispod razgovora i kratki džinglovi nisu pjesme. Reci npr.:

- `u epizodi svira bend` / `gdje su pjesme?` — dobiješ popis i `nastupi.png` (zeleno = pjesma)
- `pjesma počinje na 12:28, ne na 12:30` / `ono na 40:00 nije pjesma` / `prva pjesma je „Kutina" od benda X`
- `makni drugu pjesmu` / `vrati pjesmu` / `ostavi samo pjesmu` (npr. za zaseban video pjesme)
- `pjesma je preglasna` / `prva pjesma neka bude malo glasnija od razgovora` / `sve pjesme malo tiše`

Naredba „makni 3:10–3:20" koja pada usred pjesme ne reže pjesmu (Shofe javi da pjesma ostaje cijela); dio koji pokriva cijelu pjesmu makne je cijelu. Ako stvarno želiš izrezati dio pjesme (npr. solo), reci to izričito: `izreži solo iz pjesme od 3:10 do 3:40`. „Skrati na N minuta" skraćuje samo razgovor, a isječci razgovora za mreže nikad ne idu preko pjesme (pjesma ima svoj isječak, vidi dolje).

Kamera za vrijeme pjesme (podcast): Shofe ne prati „govornika" (pjevanje nije razgovor) nego režira kao koncert — pjesma počne i završi u **širokom kadru**, a između se široki kadar izmjenjuje s vašim kamerama, **sporo** (prosječno 8 sekundi po kadru, nikad kraće od 4). Shofe izmjeri tempo pjesme i reže **na udarac, na početku takta**, pa rezovi idu u ritmu. Nakon što Shofe nađe pjesme, Claude još jednom pokrene režiju epizode. Reci npr. `sporiji rezovi u pjesmi` ili `cijela pjesma u širokom kadru`. U DaVinciju svaka pjesma ima oznaku cijelom duljinom („Pjesma P1: naziv"), a zvuk pjesme je na **svojoj traci** ispod govora (A1 govor, A2 pjesma), pa pjesmu možeš obraditi kao glazbu, a razgovor kao govor.

Glasnoću pjesme Shofe namjesti sam: izmjeri koliko je glasan razgovor, a koliko svaka pjesma, i pjesmu pojača ili stiša tako da bude **jednako glasna kao razgovor** (bend u autu zna biti puno glasniji od vas). Pjesma pritom zadrži svoje tiše i glasnije dijelove — ne „pumpa". Cijeli video je na −14 LUFS, kao što traže mreže. Vrhovi zvuka ostaju ispod −1 dB i u gotovoj datoteci: Shofe nakon kodiranja izmjeri vrh i, ako ga je koder preskočio (zna se dogoditi na udarcu bubnja), zvuk ponovo kodira malo tiše — tada u ispisu vidiš „vrh zvuka nakon kodiranja bio … → zvuk ponovo kodiran … dB tiše". Ništa ne trebaš raditi. Pri renderu napiše npr. „Glasnoća P1: u snimci 5,4 LU glasnija od govora → stišana". Ako ti se ne sviđa, reci npr. `pjesma neka bude malo glasnija` (2 LU) ili točno `pjesma 1 glasnija za 3`. Mjerenje glasnoće za sat epizode traje nekoliko minuta, ali ide usporedno s ostalom pripremom i pamti se: ako ponovo renderiraš s istim zvukom (npr. samo drugi titlovi ili naslov), Shofe ne mjeri iznova.

**Isječak iz pjesme.** Kad tražiš isječke za mreže, Shofe iz svake pjesme sam predloži jedan: **najbolji refren, 30–60 sekundi**. Pronađe dio pjesme koji se najčešće ponavlja i najjači je (refren), isječak krene točno na udarac na kojem refren počinje, traje cijele taktove i završi na kraju refrena ili na kraju pjesme s pljeskom. Najčešće je to zadnji, dupli refren. Isječak iz pjesme nema titlova, a zvuk je obrađen za glazbu. Claude pjesmu ne čuje, pa o njoj odlučuje tvoje uho. Reci npr.:

- `isječak pjesme neka krene od drugog refrena` / `isječak pjesme od 12:40 do 13:25`
- `nađi ponovo refren prve pjesme`

U `pregled.html` pjesme su na vremenskoj crti (zeleno; tamnije = refren, narančasti okvir = isječak), a ispod je popis pjesama s gumbom ▶ koji pusti isječak iz pjesme.

Kod podcasta je isječak pjesme **uspravan (9:16) i u ritmu**: počne i završi na **bendu** iz širokog kadra, a između se izmjenjuju vaše krupne kamere, rez je točno na udarac na početku takta (prosječno svakih 6 s, malo brže nego u epizodi jer je isječak za mreže). Kad u širokom kadru svi ne stanu u uski uspravni kadar, Shofe pokaže **cijeli bend u širini**, malo iznad sredine, a iznad i ispod je ista slika zamućena i potamnjena — nitko nije odrezan. Za vrijeme pjesme kadar se ne dijeli i ne prati onoga tko pjeva. Ako želiš cijelu pjesmu na bendu, reci `cijela pjesma u širokom kadru`. U DaVinciju je bend na dvije trake: V2 cijeli bend, V1 ista kamera kao pozadina (ondje nije zamućena — ako želiš kao u Shofeu, na V1 dodaj efekt Gaussian Blur).

### Poglavlja za YouTube i MP3 za podcast

Kad Claude napravi kartu epizode, upiše i **teme** (npr. „Kako smo kupili Renault 4"). Iz njih Shofe sam složi **poglavlja za YouTube**: pri svakom renderu vodoravnog videa duljeg od 3 minute uz video dobiješ `reel_vN.poglavlja.txt` s redovima poput `00:00 Uvod`, `12:40 Pjesma: Bend – Ljeto`, `14:05 Kako smo kupili Renault 4` — samo ih zalijepi u opis videa na YouTubeu. Vremena su iz **gotovog** videa (nakon svih rezova), svaka pjesma je svoje poglavlje, prvo je uvijek 00:00 i nijedno nije kraće od 10 sekundi (to traži YouTube; kraći dio ide u susjedno poglavlje, a kratki razgovor iza pjesme u sljedeću temu, ne u pjesmu). Ako tema počne samo nekoliko sekundi prije pjesme („a sad, bend Kutina!”), ta najava ide u poglavlje pjesme, koje onda počinje s najavom, a razgovor iza pjesme dobije ime te teme (od 0.99.11; prije je ta tema znala nestati iz popisa, a iza pjesme je stajao samo „(nastavak)”). Reci npr.:

- `poglavlja za YouTube` — dobiješ popis za kopiranje
- `preimenuj treće poglavlje u „Gost iz Zagreba"` / `spoji prva dva poglavlja` / `novo poglavlje na 23:10`

**MP3 za podcast platforme** (Spotify, Apple Podcasts…): reci `napravi MP3` (ili `napravi MP3, naslov „Gost iz Zagreba"`). Shofe iz gotove epizode napravi `reel_vN.mp3`: glasnoća **−16 LUFS** (što traže podcast platforme; video ostaje na −14 za mreže), vrhovi ispod −1 dB, 128 kbps stereo, a **poglavlja su upisana u MP3**, pa ih aplikacije za podcaste pokažu. Pjesme su jednako glasne kao u videu. Ako želiš, Shofe u MP3 stavi i naslovnu sliku (kvadratnu). Za sat epizode treba oko minutu. MP3 zatim sam učitaš na svoju podcast platformu — Shofe ništa ne objavljuje.

**Opis epizode** — reci `napiši opis epizode` (ili `tekst za YouTube i Spotify`). Claude napiše dva teksta, a Shofe ih provjeri i složi u `reel_vN.objava.txt`:

- **YouTube**: naslov, opis i hashtagovi; **poglavlja Shofe sam doda na kraj opisa** (iz gotovog videa, nikad ručno upisana vremena koja bi nakon nove montaže bila kriva).
- **Podcast platforme** (Spotify for Creators, Apple Podcasts…): naslov epizode, opis s poglavljima u obliku koji Spotify pretvori u poglavlja (svako barem 30 s) i **broj epizode zasebno** — Apple traži da broj i ime podcasta ne budu u naslovu epizode, nego u svom polju (Shofe upozori ako jesu). Bez hashtagova, jer ih podcast aplikacije ne koriste.

Ako je MP3 već napravljen s drugim naslovom, Shofe kaže kako ga ponovno napraviti s istim naslovom kao na platformama. Potpis serije (npr. `za Sunčani4M na kraju napiši „Slušaj nas svaki petak"`) dodaje se i na podcast tekst; za samo podcast reci `potpis samo za Spotify`.

**Zvuk prati usne do kraja epizode.** Epizoda od sat vremena ima ~800 rezova (izbačene stanke); zvuk se reže točno na uzorak, pa i u 60. minuti usta i glas idu zajedno (do verzije 0.70.0 zvuk je na kraju sata kasnio oko pola sekunde). Nakon svakog rendera Shofe provjeri da slika i zvuk traju jednako i koliko plan kaže; ako ne, Claude ti javi `PROVJERA TRAJANJA` — tada pošalji ispis meni (agentu) kao GitHub issue.

### Uvodna i odjavna špica

Reci `dodaj špicu` i Shofe epizodi doda **uvodnu špicu** (kratka kartica: SUNČANI4M, naslov epizode i broj, preko mutnog kadra iz epizode) i **odjavnu špicu** (15 s: „Hvala što ste gledali!" i „Pretplati se" u gornjem dijelu — donji dio je prazan za YouTube završni zaslon, gdje dodaješ sljedeći video i gumb za pretplatu; YouTube ga dopušta u zadnjih 5–20 s). Prije rendera dobiješ sliku obje kartice.

Imaš li svoj intro ili outro video, reci `moj intro je C:\…\intro.mp4, zapamti ga` — Shofe ga zapamti za sve epizode, prilagodi veličini videa i izjednači mu glasnoću s epizodom. Ostalo što možeš reći:

- `špica iza najave na 0:25` — epizoda krene najjačim trenutkom, pa dođe špica (Shofe je stavi u stanku, na kraj rečenice)
- `špica s glazbom spica.mp3`, `naslov na špici „Bend iz Kutine"`, `epizoda 12`
- `bez odjavne špice`, `makni špicu`

Špica je samo u cijeloj epizodi, ne u isječcima. Titlovi, poglavlja, MP3 i naredbe poput „makni 5:00–5:10" sami se pomaknu za špicu — uvijek govoriš vremena iz videa koji gledaš. I DaVinci timeline ima špicu na istom mjestu (vidi „Špica i poglavlja u DaVinciju").

## Stilovi

| Stil | Za što |
|---|---|
| **suncani** | Energično: velika slova, trenutna riječ žuta, topla slika, česti zumovi |
| **podcast** | Isječci Sunčani4M: riječi se pojavljuju dok se izgovaraju, narančasto |
| **udarno** | Viralni hook: jedna ogromna riječ u sredini, agresivni zumovi, traka napretka |
| **cisto** | Savjeti i YouTube: mirni titlovi na tamnoj podlozi, bez zumova |
| **kino** | Priče i atmosfera: filmske boje, vinjeta, razmaknuta slova |
| **kutija** | Savjeti i edukacija: trenutna riječ u ljubičastoj kutiji, dobro se čita i na šarenoj pozadini |
| **neon** | Večer, glazba, lifestyle: uska slova koja svijetle plavo, izgovorena riječ ružičasto |
| **pisaci** | Priče, iza kulisa, dnevnik: slova se tipkaju dok govoriš, tamna slova na svijetloj traci |
| **elegantno** | Putovanja (Sunčani put), emotivno: serifna slova, istaknute riječi ukošene i zlatne |
| **obris** | Hook kad je Udarno preglasno: šuplja slova, izgovorena riječ se ispuni crveno |
| **rukopis** | Osobni reelovi, Sunčano AJMO!: rukom pisana, malo nakrivljena slova |
| **skok** | Energični savjeti i popisi: riječi iskaču jedna po jedna i ostaju |

**Naglašene riječi** (0.99.88): ključne riječi koje Claude istakne (npr. „200”) ostaju u svojoj boji i dok ih izgovaraš. Prije su baš u tom trenutku izgledale kao svaka druga riječ (Sunčani, Obris, Skok, Kutija), a u stilu Neon bile su ružičasta mrlja koja se nije mogla pročitati; sad su bijele s ružičastim sjajem.

**Galerija stilova.** Reci Claudeu „pokaži sve stilove" (ili „koji stil da uzmem"): Shofe uzme jedan komad tvog videa (3–4 sekunde) i pokaže ga u svih 12 stilova, jedan za drugim, s brojem i imenom stila gore u kadru. Dobiješ `stilovi.mp4` i `stilovi.png` (sve na jednoj slici). Odgovori brojem: „uzmi 7" i video se napravi u tom stilu. Traje oko minute; tvoj video se ne mijenja. Samo neke: „pokaži neon i kutiju".

**Titlovi ne prekrivaju lice.** Shofe u svakom videu pazi da titl ne stoji preko usta ni očiju: kad bi riječ (npr. u stilu Udarno, gdje je jedna velika riječ u sredini) pala na lice, pomakne je odmah ispod brade, a ako ispod nema mjesta, iznad glave — uvijek unutar dijela kadra koji Instagram i TikTok ne prekrivaju svojim gumbima. Riječi iste rečenice ostaju na istom mjestu, ne skaču. Ako baš želiš da titlovi stoje uvijek na istom mjestu, reci „titlovi neka stoje uvijek na istom mjestu".

Novi stil: reci Claudeu "napravi mi stil kao suncani, ali plavi i s manjim slovima" i on će napraviti novu datoteku u `styles/`.

### Stilovi montaže (što radi „kamera")

Stil titlova bira kako izgledaju titlovi; **stil montaže** bira zumove i ritam. Bez izbora vrijedi kao i dosad (stil titlova kaže koliko zumira). Reci Claudeu što želiš:

| Montaža | Što radi | Reci npr. |
|---|---|---|
| **mirno** | bez zumova | „bez zumova" |
| **blago** | na svakom drugom rezu blagi krupni kadar | „manje zumova" |
| **jako** | na rezovima se brzo izmjenjuju široki i krupni kadar | „više zumova" |
| **naglasak** | nagli zum na naglašenoj riječi, drži do kraja rečenice, pa natrag (najviše svakih 6 s) | „zumovi na naglašenim riječima" |
| **prica** | polagani zum prema licu kroz dugu rečenicu, rezovi s dahom, topla slika | „mirnije, kao priča" |
| **dvije_kamere** | na početku rečenice široki/krupni kadar, kao da snimaju dvije kamere | „kao da snima više kamera" |
| **energija** | tijesni rezovi, izmjena kadra, jaki zum na naglascima, prva riječ „padne" iz krupnog | „dinamičnije", „više energije" |

Zum uvijek ide prema tvom licu i nikad ne krene usred riječi. Efekti koje dodaš (trzaj, guranje …) imaju prednost.

**Galerija montaže.** „Pokaži stilove montaže": Shofe uzme dulji komad tvog videa (6–12 sekundi, s rezovima) i pokaže ga u svih 7 montaža, jedan za drugim, s brojem i imenom gore. Dobiješ `montaza.mp4` i `montaza.png`. Odgovori brojem („uzmi 4") i video se napravi s tom montažom. Tvoj video se ne mijenja. Ako ti je stil titlova napravljen iz uzorka (vidi dolje), prva u galeriji je **Vlastita (iz uzorka)** — montaža s izmjerenim zumovima uzorka — pa je vidiš uz ostalih 7 („uzmi 1" je vraća).

### Stil iz uzorka (reel koji ti se sviđa)

Vidio si reel kojem ti se sviđa ritam i titlovi? Skini ga (mp4) i reci Claudeu: **„napravi mi stil kao ovaj reel"** (i daj mu put do datoteke). Shofe ga izmjeri:

- **ritam**: koliko rezova u minuti, koliko traje prosječni kadar, je li rez nova scena, „skok" ili zum na rezu;
- **zumove**: nagli zumovi (koliko jaki), polagani zumovi kroz rečenicu, koliko vremena je krupni kadar;
- **boju slike**: zasićenost, kontrast, toplina, vinjeta;
- **stanke** između riječi (koliko je tijesno rezano);
- **titlove**: gdje stoje (gore, sredina, dolje), koliko su veliki, koliko riječi odjednom, boja slova i boja isticanja.

Od toga složi **novi stil** s tvojim imenom (npr. `moj_stil`): najbliži od naših 12 stilova titlova (njegov font) s izmjerenim mjestom, veličinom i bojama, plus **vlastita montaža** i **vlastita boja slike** iz uzorka:

- montaža uzima izmjerene brojeve, ne samo najbliži od 7 stilova: koliko jako zumira na rezu i na naglašenoj riječi, koliko često, polagani zum kroz rečenicu, pada li prva riječ iz krupnog kadra;
- boja: kod svakog rendera Shofe izmjeri tvoju snimku i približi je boji uzorka (zasićenost, kontrast, toplina, tamni kutovi). Pri renderu piše npr. „Boja slike iz uzorka: zasićenost 0.40→0.37 (uzorak 0.37)". Jako loše osvijetljena snimka ne ode u krajnost (pomak je ograničen).

Ako ipak želiš jedan od naših 7 stilova montaže, reci npr. „montaža energija" — za povratak na izmjerenu reci „vrati montažu iz uzorka". „Toplije" ili „crno-bijelo" i dalje vrijedi i pobjeđuje boju uzorka. Claude ti kaže što je izmjereno i pokaže sliku `uzorak.png` (sličice reela s označenim titlovima i crtom zumova i rezova). Onda reci „montiraj u tom stilu" ili „pokaži ga uz Udarno".

**Usporedi s uzorkom.** Kad napraviš video u novom stilu, reci „usporedi s uzorkom" (ili „pokaži uzorak i moj video jedan do drugoga"). Shofe izmjeri oba videa na isti način i napravi:

- `usporedba.png` — lijevo uzorak, desno tvoj video: po 4 sličice s istih dijelova videa, crta zumova i rezova, i tablica brojki (ritam, zumovi, boja, titlovi) s točkom: zeleno isto, žuto blizu, crveno razlika. Ispod crvenih redaka piše što promijeniti (npr. „titlovi dolje", „više rezova").
- `usporedba.mp4` — oba videa jedan do drugoga, istodobno, sa zvukom tvog videa.
- postotak sličnosti, npr. „Sličnost s uzorkom: 82 %".

Ništa se ne mijenja samo od sebe: Claude ti kaže najveće razlike i pita želiš li ih popraviti.

Tvoji efekti ne kvare usporedbu: kad je tvoj video iz Shofe projekta, dijelovi na kojima si stavio efekt (trzaj, pad, zamrzni, stari film, prijelaz, kartica, tekst iza tebe…) i špica ne ulaze u mjere zumova i boje — usporedba gleda tvoju osnovnu montažu, ne efekte. Na crti zuma ti su dijelovi sivi, a izvještaj ih nabroji („E1 trzaj 0:01.5–0:02.4 …").

Font se ne prepoznaje: ako ti se čini da bi drugi naš stil bolje pasao (npr. kutija), reci „isto, ali na osnovi kutije". Svijetleći (neon) titlovi bez tamnog ruba se sad nađu: Shofe izmjeri boju sjaja i boju istaknute riječi, a novi stil dobije osnovu Neon s bojom sjaja iz uzorka. Koja je boja sjaj, a koja istaknuta riječ, Shofe gleda po riječima (istaknuta je jedna riječ u retku, a kod karaoke se seli s riječi na riječ), pa se ne zamijene ni kad su komadi titla od dvije riječi. Stil koji napraviš ostaje i kad ponovno instaliraš Shofe; ugrađeni stilovi se nikad ne prepisuju. Uzorak se samo mjeri — ništa iz tuđeg reela ne ide u tvoj video.

## Rječnik

Shofe pamti tvoje ispravke. Kad u titlovima ispraviš krivo čuto ime (ili ga Claude ispravi), nakon rendera to zapamti; kad isti ispravak vidi **dvaput** (u jednom ili više videa), sljedeći put ga radi sam i javi „Rječnik naučio: Fertelmes → Fertelmeš". Uči samo krivo čute riječi i imena (kvačice, velika slova imena, „esef → SF"), ne gramatiku ni preformulirane rečenice.

Prije rendera Claude pročita cijeli titl, rečenicu po rečenicu, i ispravi krivo čute riječi: padeže i nastavke, spojene ili rastavljene riječi („u opće“ → „uopće“), strana imena u izvornom obliku („u Seattleu“), a pomaže si i odbačenim pokušajem iste rečenice. Od verzije 0.99.2 posebno provjeri i pravopis: whisper piše po zvuku, pa riječ koju je dobro čuo zna krivo napisati („snjeg“, „kanđe“, „dolazku“, „stražnim“) ili strano ime napisati kako se izgovara („Viktorija“ za luku Victoria) — to je ista pogreška na svakom glasu, pa izgleda „sigurno“. Ono što si stvarno rekao ne preformulira. Brojke i nastavke koje whisper razlomi („25 .000“, „SAD -a“) Shofe od verzije 0.98.0 spoji sam, već pri transkripciji („25.000“, „SAD-a“) — i u starim projektima kad ponovno pokreneš plan. Od verzije 0.99.0 Shofe sam makne i točku koju whisper stavi usred rečenice („traumu. prije nego“ → „traumu prije nego“, „bolnicu. no“ → „bolnicu, no“), a kad izreže ponovljeni početak, rečenicu koja ostane započne velikim slovom („kora. Nakon …“ umjesto „kora. nakon …“); redni brojevi i kratice („1991. godine“, „itd.“) ostaju kako jesu. Izmjereno na 10 minuta govora: whisper griješi ~17 riječi u minuti, nakon Claudea ostane ~5 (Opus) odnosno ~8–9 (Sonnet) — za titlove je bolje raditi s Opusom. Otprilike polovica tih Opusovih „pogrešaka“ zapravo su jednako dobri zapisi („13“ za „trinaest“, „tsunami“ za „cunami“, „svetog“ za „sv.“, „24,5“ za „24½“) koje ne bi trebao ispravljati — stvarno za ispraviti ostane ~2 riječi u minuti s Opusom (na reelu od minute oko 2), ~5,5 sa Sonnetom (0.99.2: krivo napisanih riječi nakon Opusa 4–8 → 5 na 10 minuta govora; Sonnet ukupno 60–66 → 55–56). Usporedbom s drugim ljudima koji su čitali iste rečenice vidi se da su to većinom pravi promašaji (padež, krivo napisano ime ili riječ), a ne krivo pročitan tekst. Od verzije 0.99.3 Claude nakon ispravaka titl pročita još jednom, kako ga čita gledatelj — samo gotove rečenice, bez vremena i odbačenih pokušaja (`titlovi.py shofe_projekt --recenice`) — i uhvati ono što se ne vidi redak po redak: padež preko granice dvaju odsječaka, riječ koja nema smisla tek kad pročitaš cijelu rečenicu. Izmjereno: s Opusom ~2 riječi manje na 10 minuta govora (stvarno za ispraviti ~1,6–1,9 u minuti), sa Sonnetom 3–8 manje. Tu naredbu možeš pokrenuti i sam kad želiš brzo pročitati cijeli tekst titla prije rendera.

- Ako rječnik nešto krivo ispravi, samo vrati staru riječ u titlovima; Shofe to primijeti i više ne radi taj ispravak.
- Reci Claudeu: „pokaži rječnik" (što je naučio), „zapamti ime Ivan Horvat" (prije transkripcije gosta), „uvijek piši SF klima umjesto esef klima", „zaboravi ispravak X".
- `rjecnik.txt` u skillu je osnovni popis imena (Sunčani put, SF klima, Kutina...). Ono što Shofe nauči i što dodaš čuva se u `%LOCALAPPDATA%\Shofe\rjecnik.json`, pa ostaje i kad ponovno instaliraš Shofe.
- Od verzije 0.99.1: imena iz rječnika whisper dobije kao savjet samo u glavnom prepisivanju. Kad kratak, nejasan komadić (ponovljeni početak, rupa) prepisuje još jednom, radi bez rječnika — tamo je znao napisati riječ iz rječnika umjesto izgovorene („Kutine mačke“ umjesto „kućne mačke“, „Pamela Mark Ferguson“) ili cijeli popis („Fertelmeš, Kutina, SF klima“ usred rečenice). Na 30 minuta govora takvih mjesta je bilo 3, sad 0. Imena koja je whisper ipak malo krivo napisao Shofe nakon prepisivanja ispravi po sličnosti, s pravim padežom („Fertelmesu“ → „Fertelmešu“), kao kod Parakeeta.

## Glazba

Koristi samo glazbu za koju imaš prava; Instagram i TikTok mogu utišati reel s tuđom glazbom. Glazba se sama stišava ispod glasa.

## Fontovi

Montserrat i Anton, oba pod SIL Open Font License (u mapi `fonts/`), smiju se slobodno koristiti i u komercijalnim videima.
