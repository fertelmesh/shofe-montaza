---
name: shofe-montaza
description: 'Shofe Video Editor - cuts and finishes the user''s own recordings on this computer: phone clips and talking-head reels (9:16), YouTube videos (16:9), multi-camera podcast episodes, band performances. Use for any request to edit, analyse or fix a video or audio recording, usually in Croatian: "montiraj ovo", "napravi reel", "izreži pauze", "makni od 1:20 do 1:45", "izreži dio gdje pričam o cijeni", "skrati na 60 s", "vrati kako je bilo", razlika između verzija; titlovi (stil, SRT, engleski, "zapamti ime"); isječci za Instagram, TikTok, Shorts; opis, hashtagovi, naslov, naslovna sličica; podcast (sinkroniziraj kamere i zvuk, tko govori, poglavlja, MP3, špica, pjesma); efekti, zumovi, prijelazi, zvukovi, glazba, grafika, tekst ili pozadina iza osobe, klon; stil iz uzorka; karta videa; izvoz za DaVinci; "otvori Shofe" (stranica s projektima i korisnikovim napomenama); instalacija, rad bez interneta, brzina, greške. Not for generating a new video or animation without footage.'
---

# Shofe montaža

You film, Claude edits. Everything runs locally and free with Python + ffmpeg. Talk to the user in Croatian. Scripts live in `scripts/` next to this file (`<skill>` below = this skill's base directory). On Windows use forward slashes and quote every path: `python "<skill>/scripts/render.py" "C:/Users/.../shofe_projekt"`. If `python` is missing or is not the interpreter named in `<skill>/python.txt`, use the path from that file. Text in a command (a quote, a reply, a title) that contains „…” or “…” goes in single quotes, `--od 'kaže „eee” pa'`, with no apostrophe inside: PowerShell takes „ “ ” as quote marks and splits such text inside "…".

- **This file is the route, not the detail.** Before the first command of a kind, Read the whole file the table names; in "First edit", the files a step tells you to Read (once per conversation, **again if the conversation was summarized since**). An ordinary reel needs only `upute/ispravci.md` and `upute/efekti.md`. Never guess a command, a flag or a field name from this file or from memory. A request that needs two chapters = read both.
- **Never continue an edit from memory.** What is already done is in the project folder: `transcript.json` → step 3 done, `kadar.json` → 4b, `edit.json` → 6 (with a `hook` → 7, with `efekti` → 7b), `verzije/` and `reel_vN.mp4` → 9.
- Never delete or change the user's original clips; all work happens in the project folder.
- A long command (first download, episode) runs in the background; if it is interrupted, the same command continues where it stopped. A line with `[--]` is information, `[!!]` is a problem.

## Which file to read

| The user wants | Read |
|---|---|
| setup: Python, ffmpeg, "Windows ga ne pušta", update, version, downloads and work without internet, how fast Shofe is here, an error message | `upute/instalacija.md` |
| import and join clips, format, crop; the frame follows a person who moves or speaks (landscape → vertical) | `upute/uvoz.md` |
| transcription: slow, wrong, other language, other engine; noisy recording (engine, wind) | `upute/transkripcija.md` |
| who talks when, number and names of speakers | `upute/govornici.md` |
| what is said in the video and when, topics, strongest moments, laughter, who talks how much, overview page | `upute/karta.md` |
| pauses, „eee”, repeated takes: what was cut and why, something sounds clipped | `upute/pauze.md` |
| wrong words in the subtitles, hook, highlighted words, choice of style | `upute/ispravci.md` |
| a change to an edit that already exists: subtitle size / position / colour / capitals, other style, colours of the picture, music, tempo, hook title, zooms on or off, progress bar | `upute/izmjene.md` (table "User says → change"; start here when unsure) |
| cut or keep something by time or by what is said, bring a part back, shorten to N seconds, undo, versions and what changed between them | `upute/naredbe.md` |
| clips for Instagram / TikTok / Shorts out of a longer recording, more or other clips, render the chosen ones | `upute/isjecci.md` |
| title, description, hashtags for a post; thumbnail | `upute/objava.md` |
| podcast episode: sync several cameras and a separate recorder, camera on whoever speaks, YouTube chapters and episode description, MP3, intro / outro | `upute/podcast.md` |
| a band plays in the recording: the song stays whole, its loudness, chorus as a clip | `upute/pjesme.md` |
| effects chosen from the text, zoom / freeze frame / film look at a time, transitions, sound effects, effect gallery | `upute/efekti.md` |
| something drawn on screen: name card, number, list, chart, before / after, comment, quote, phone | `upute/grafika.md` |
| something behind the person: text, graphic, blurred or replaced background; the same person twice; flickering mask edge | `upute/osoba.md` |
| see all subtitle styles side by side, editing styles (`montaza`), a style copied from a sample reel, compare with the sample, make a new style | `upute/stilovi.md` |
| SRT / VTT files, English subtitles, names Shofe must remember (vocabulary), subtitles and faces | `upute/titlovi.md` |
| "otvori Shofe": the local page with projects, notes and tasks the user left there | `upute/stranica.md` |
| DaVinci Resolve timeline | `upute/davinci.md` |

## First edit of a video

"Montiraj ovo", "napravi reel": do all steps in this order, without asking in between unless a step says so. `shofe_projekt` = the path of the project folder.

1. **Setup**, once per session: `python "<skill>/scripts/doctor.py"`. `[!!]` → run it with `--popravi` (installs only what is missing). Exit code 3 or "Windows ga ne pušta" → `upute/instalacija.md`, change nothing yourself. If the `modeli` line says more than ~100 MB are still to come, tell the user the size and that it happens once. The `ljuska` line names the shell your commands run in (Windows PowerShell 5.1, PowerShell 7, Git Bash).
2. **Prepare**: `python "<skill>/scripts/prepare.py" <clips or folder> --out "<folder with the clips>/shofe_projekt" [--format 9:16|16:9|1:1|4:5]`. Default 9:16; "YouTube" / "dugi video" → 16:9. Clips are joined in the given order (a folder: by name); ask only if the order is not obvious. Several cameras or a separate recorder → `upute/podcast.md` instead.
3. **Transcribe**: `python "<skill>/scripts/transcribe.py" shofe_projekt`, no options for Croatian. Recording ≥ 5 min or first download → in the background, tell the user the remaining time. A line you don't understand → `upute/transkripcija.md`.
4. **Speakers**, only if more than one person talks: `python "<skill>/scripts/govornici.py" shofe_projekt [--broj N]`, then name them with `--imena "G1=Marko,G2=Ivan"`; Read `upute/govornici.md`.
4b. **Frame**, for landscape clips going into 9:16 / 4:5 / 1:1: `python "<skill>/scripts/kadar.py" shofe_projekt` (the frame follows the face; no face found → the centre stays, which is fine).
5. **Video map**: `python "<skill>/scripts/analyze.py" shofe_projekt`. Short solo reel: read only `Loši kadrovi` in `analiza.txt`. Longer than ~3 min, podcast or clips: Read `upute/karta.md` and write `teme` + `trenuci` yourself.
6. **Plan**: `python "<skill>/scripts/plan.py" shofe_projekt --stil <style>` → `edit.json`, `transcript.txt`; pauses, „eee” and retakes are marked by itself. A band plays in the recording → first `upute/pjesme.md`. Style if the user didn't say: energetic / selling `suncani`, podcast `podcast`, punchy hook `udarno`, calm advice, explainer or YouTube `cisto`, story / atmosphere `kino`. Changing it later: `stil` in `edit.json`, no need to run plan.py again.
7. **Edit `edit.json` yourself: Read `upute/ispravci.md` first, every time.** The most important step: check every segment marked `X` (keep the last complete take), fix misheard words in `tekst` of **every** kept segment sentence by sentence, write `hook` and `naglasi`, then read the result once more with `python "<skill>/scripts/titlovi.py" shofe_projekt --recenice`.
7b. **Effects**: reels by default, unless the user wants none; long videos only when asked. After step 7: Read `upute/efekti.md` ("Choosing effects from the text"), `python "<skill>/scripts/efekti.py" shofe_projekt predlozi`, review, `predlozi primijeni`.
8. **Look before rendering**: `python "<skill>/scripts/render.py" shofe_projekt --kadar 1,5,12` (seconds of the finished video) → open `kadrovi.png`: face not cut off, subtitles not over the face or mouth, hook readable, text fits. Fix (crop: `upute/uvoz.md`; `pozicija_titlova`, `velicina_titlova`) and repeat. A caption moved below the chin or above the head is intended.
9. **Render**: `python "<skill>/scripts/render.py" shofe_projekt` → `reel_vN.mp4` (with `.srt` and the DaVinci timeline `.fcpxml`), a new version each time. `--brzo` = fast half-size preview, `--kvaliteta visoka` = final YouTube upload.
10. **Report** in 4–5 short lines: file path, length before → after, what was cut (a few words each; the user never sees segment numbers), style and effects, a word you were not sure about with its time. Offer the one most useful next tweak, not a list.
