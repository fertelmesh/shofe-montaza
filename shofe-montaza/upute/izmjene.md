# Changes to a finished edit

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Revisions (no re-transcribing)

## Revisions (no re-transcribing)

Change `edit.json`, then run `render.py` again. Only rerun `prepare.py` + `transcribe.py` (+ `govornici.py`, `analyze.py`) if clips were added/replaced; rerun `prepare.py` alone (same clips) to change cropping — the transcript stays valid (then `kadar.py` again if the frame should follow the speaker).

| User says | Change in edit.json |
|---|---|
| veći / manji titlovi | `velicina_titlova`: 1.2 / 0.85 (relative) |
| titlovi gore / u sredini / dolje | `pozicija_titlova`: "gore" / "sredina" / "dolje" |
| titlovi neka stoje uvijek na istom mjestu (i preko lica) | `titlovi_lice`: false (default true: a caption that would cover a face moves below the chin) |
| titlovi smiju preko grafike (kartice) | `titlovi_grafika`: false (default true: captions move off an HTML graphic while it is on screen) |
| bez titlova | `titlovi`: false |
| velika / mala slova | `velika_slova`: true / false |
| druga boja, npr. plava | `boja`: "#2F8BFF" (accent: highlight, keywords, hook box) |
| drugi stil | `stil`: suncani / podcast / udarno / cisto / kino / kutija / neon / pisaci / elegantno / obris / rukopis / skok |
| pokaži sve stilove, koji stil, usporedi stilove, kako izgleda neon | `stilovi.py projekt galerija [--samo …]`, Read `stilovi.png` (`upute/stilovi.md`, "Style gallery") |
| više / manje / bez zumova | `montaza`: "jako" / "blago" / "mirno" (old key `zoom` still works) |
| zumovi na naglašenim riječima, polagani zum, kao dvije kamere, dinamičnije | `montaza`: "naglasak" / "prica" / "dvije_kamere" / "energija" (`upute/stilovi.md`, "Editing styles") |
| pokaži stilove montaže, koja montaža | `stilovi.py projekt montaza`, Read `montaza.png` |
| napravi stil kao ovaj reel, stil iz uzorka, montiraj kao ovaj video | `uzorak.py reel.mp4 --ime …`, Read `uzorak.png` (`upute/stilovi.md`, "Style from a sample reel") |
| usporedi s uzorkom, je li sličan uzorku, jedan do drugoga | `uzorak.py usporedi uzorak.mp4 projekt`, Read `usporedba.png` |
| toplije, hladnije, živje, filmski, crno-bijelo | `boja_slike`: toplo / hladno / zivo / kino / crnobijelo / neutralno (style from a sample: "uzorak") |
| vrati montažu iz uzorka, vlastita montaža | `"montaza": "vlastita"` (only for a style made from a sample) |
| brže / sporije | `brzina`: 1.1 (max ~1.25 for speech) / 1.0 |
| dodaj glazbu | `glazba`: path to an mp3/wav the user owns or has rights to |
| zvuk je loš, čuje se motor, šumi | nothing to switch on: every render already cuts rumble below 70 Hz, reduces steady noise and evens out the loudness of speech. Say so honestly; what helps next time is a mic close to the mouth and closed windows. A podcast with a separate recorder → use its sound (`upute/podcast.md`) |
| glazba tiša / glasnija | `glazba_glasnoca`: -24 / -16 (dB, default -20) |
| makni dio o X | `uredi.py makni --od … --do …` / `--tema` (`upute/naredbe.md`, "Commands by content") |
| makni 1:20–1:45 / zadrži samo 0:10–0:40 | `uredi.py` (`upute/naredbe.md`), never by hand |
| vrati dio o X / zadrži drugi pokušaj | `uredi.py dodaj --od … --cijele-recenice` (+ `makni` the other take) |
| pokaži verzije / vrati verziju 2 / što se promijenilo | `verzije.py` (`upute/naredbe.md`, "Versions") |
| skrati na 60 s / ispod minute / za 15 s | `uredi.py skrati 60 --proba`, rate thoughts and mark continuations, then `skrati 60 --ocjene … --nastavak …` (`upute/naredbe.md`, "Shorten") |
| promijeni naslov | `hook`; `hook_trajanje` for how long it shows |
| traka napretka | `traka_napretka`: true |
| dodaj efekte, dinamičnije, više/manje efekata, efekti po tekstu | `efekti.py predlozi [--gustoca …]`, review, `predlozi primijeni` (`upute/efekti.md`) |
| zumiraj na 0:12, zamrzni kadar, filmski efekt, makni efekt | `efekti.py` (`upute/efekti.md`), never by hand |
| kartica / natpis / brojka / popis / graf / prije-poslije / komentar / citat / mobitel / „zaprati" na 0:12, grafika | template: `efekti.py dodaj brojac 0:12-0:15 --var broj=350 --var jedinica=eura` (`grafika.py predlosci`); otherwise your HTML with `--html` (`upute/grafika.md`, "HTML graphics") |
| tekst iza mene / iza glave, naslov iza osobe | `efekti.py dodaj iza 0:01-0:04 --tekst "RIJEČ"` (`upute/osoba.md`, "Text behind the person") |
| zamuti pozadinu, druga pozadina, stavi me na sliku/video/boju, makni sobu iza mene | `efekti.py dodaj pozadina 0:00-0:08 [--zamuti 0.5 \| --boja #… \| --slika … \| --video …]` (`upute/osoba.md`, "New background") |
| kartica / rečenica iza mene | template + `--iza` (`upute/osoba.md`, "Templates behind the person") |
| kloniraj me, dvojnik, dvaput ja u kadru, klon iza mene | `efekti.py dodaj klon 0:05-0:09 [--iz 0:30] [--zamrzni] [--strana …]` (`upute/osoba.md`, "Clone") |
| treperi li rub maske na ovom klipu | `osoba.py treperenje klip.mp4 --od … --do …` (`upute/osoba.md`, "Mask flicker check") |
| pokaži sve efekte, galerija efekata, kako izgleda iris / brojač | `efekti.py galerija [--samo …]`, Read `galerija.png` (`upute/efekti.md`, "Effect gallery") |
| prijelaz na 0:12, iris, rolete, kroz crno, gdje su rezovi | `efekti.py rezovi` + `efekti.py dodaj TIP R2` (`upute/efekti.md`) |
| zvuk uz prijelaz, bez zvuka, udarac na 0:12, zvukovi preglasni | `efekti.py zvuk E2 …`, `dodaj zvuk 0:12 --zvuk …`, `zvucni_efekti_glasnoca` (`upute/efekti.md`) |
| kraće pauze / više zraka | pick a style with tighter/looser cuts, or edit `rezanje` in that style's JSON |

Null fields mean "use the style default". Keep `odsjecci` IDs unchanged.
