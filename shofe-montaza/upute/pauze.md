# Pauses, filled pauses („eee”) and repeated takes

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: What plan.py does · Repeated takes · Filled pauses from the sound · Large model

## What plan.py does

`python "<skill>/scripts/plan.py" shofe_projekt --stil <style>` writes `edit.json` and `transcript.txt`, cuts the pauses between segments, and marks retakes and filler-only segments with `"zadrzi": false` (`X` lines). It changes nothing you cannot undo: set `"zadrzi": true` to bring a segment back, then render again. "Makni eee i pauze" on an existing edit: all of this has already been done by plan.py; read `transcript.txt`, fix what is left (`izbaci`, `poluglasovi`) and render.

Podcast episode or live music in the recording: run `nastupi.py` first (`upute/pjesme.md`), so songs are never cut.

## Repeated takes

The speaker restarts a sentence (same first words, similar continuation, within ~120 words / 45 s, same speaker): the earlier attempt becomes its own segment `X … <- ponovljeno u #N? (auto)`, even when there was no pause or the restart began in the middle of a segment. So short segments like `X #13 Na posljedku, mnoge male mačke,` right before the full sentence are expected. In noise it also compares letter by letter, and with a second recognizer also its words: `<- ponovljeno u #N? (auto, čuo Parakeet)`, printed as `Ponovljeni pokušaji koje je u Parakeetovim riječima vidio samo drugi slušatelj: N …` (`SHOFE_DRUGI_POKUSAJI=0` turns only this off).

Check every one:

- Keep the **last complete** take. If a marked segment is really good speech, set its `zadrzi` to true.
- **A stylistic repetition is not a retake** (M23.4a): a speaker finishes a sentence and starts the next one with its last words (`… nego o najmu stana. Najam stana je …`). plan.py keeps it when the form differs; the same words in the same form (`… čovjek nije platio. Nije platio ovaj …`) are still marked. If an `X` line is the end of a complete sentence that the next one repeats on purpose, set its `zadrzi` to true.
- Parallel phrases (`koje dolaze kroz terorizam, koje dolaze kroz kriminal`) are not retakes.
- A retake plan.py missed: set `"zadrzi": false` on the earlier attempt yourself. "Zadrži drugi pokušaj" and similar commands: `upute/naredbe.md`.

## Filled pauses from the sound

whisper almost never writes „eee” / „mmm”; it stretches the neighbouring word over it. plan.py therefore finds them in the sound and writes `edit.json "poluglasovi": [{"od", "do", "p"}]` (source seconds); render.py cuts those spans **even inside a word**, and the word stays in the subtitles. It prints `Poluglasovi iz zvuka (N, ~X s)`.

- The user says something sounds clipped at a time → find the entry around that source time and set `"zadrzi": true` in it, then render again. About one false cut in 4 min of speech is normal (~0.2 s).
- `"zadrzi": true, "zastita": "rijec"` (listed as `N ostaje …`) = the cut would remove half or more of a normal word, so it is kept; set `"zadrzi": false` to cut it anyway.
- „eee” is still heard → cut it by time (`upute/naredbe.md`) or put it in that segment's `izbaci` if it is written in the text. About a third stays audible in a reel with the small model, more in car noise; then you may mention the large model.
- `plan.py --bez-poluglasova` or `SHOFE_POLUGLASOVI=0` turns it off. `python "<skill>/scripts/poluglas.py" shofe_projekt` lists what it finds. Projects without the key: nothing changes.

## Large model

Optional; offer it only when the user asks about better „eee” removal: `python "<skill>/scripts/doctor.py" --preuzmi poluglas` (~815 MB, once; the same command resumes; `[!!] poluglas: …` = download error; `[--] poluglas: … nije preuzet` is **not** an error). In a test on parliament speeches „eee” still heard in the reel fell from 31 % to 3 %. Once downloaded plan.py uses it by itself:

- **Recordings < 5 min:** the whole recording (`Poluglasovi velikim modelom (w2v-BERT, …)…`), ~10–30 s longer per minute of reel, ~1.9 GB RAM. The line `veliki model: N s (X s po minuti zvuka; …)` shows the speed: if the user finds it slow, quote it and offer `SHOFE_POLUGLAS_VELIKI=0`.
- **Longer recordings:** a cascade — the small model finds candidate spots, the large one checks them (`Poluglasovi kaskadom …`), most likely spots first, within a time budget that keeps the first proposal for a 60-min episode under 20 min. `[--] veliki model stigao do N % posla kaskade …` = the small model decided the rest; not an error, nothing to fix.
- `[!!] veliki model poluglasa nije uspio …` → it used the small one; continue.

| The user wants | Variable |
|---|---|
| never the large model | `SHOFE_POLUGLAS_VELIKI=0` |
| „veliki model samo za reel” | `SHOFE_POLUGLAS_VELIKI=reel` |
| the large model on the whole episode (~15 min more per hour) | `SHOFE_POLUGLAS_VELIKI=1` |
| the cascade without the time budget | `SHOFE_POLUGLAS_VELIKI=kaskada` or `SHOFE_POLUGLAS_PRORACUN=0` (a number = seconds per minute of audio) |
| „brži poluglas”, episodes too slow before the first proposal | `SHOFE_POLUGLAS_UDIO=brzo` (60 % of the work, a few more „eee” stay; or a share such as `75`) |

`edit.json` records which model decided (`poluglasovi_model`: `veliki` / `kaskada`) and the time (`poluglasovi_s`, `poluglasovi_udio`, `poluglasovi_proracun`, `poluglasovi_vaznost`). `python "<skill>/scripts/poluglas_bert.py" <video>` lists what the large model finds.
