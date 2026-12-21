# Transcription: engines, repairs, noise, second listener

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Running transcribe.py · When the user complains · Which engine · Messages transcribe.py prints · Second listener · Noise and car recordings · Names from the dictionary (Parakeet) · What the repairs do

`transcribe.py` needs no options for an ordinary Croatian recording. Read this file when something it printed is unclear, when the user complains about the text or the speed, or for another language / engine. Switches that exist only for measurements are not listed: a `SHOFE_…` variable you do not find in `upute/` is not for the user.

## Running transcribe.py

`python "<skill>/scripts/transcribe.py" shofe_projekt` → `transcript.json` (words with times; `obrada` records engine, speed and every repair).

- **Language:** Croatian by default; `--jezik sr|bs|en|auto`.
- **First run downloads the model** (whisper ~1.6 GB; the first recording ≥ 5 min Parakeet ~2.6 GB): run it in the background, warn the user once (`upute/instalacija.md`, "First downloads").
- **Long recording (≥ 5 min):** run it in the background; it prints `[ 40 %] 24:00 od 60:00 · još ~18 min` every 10 % or 2 min. Tell the user the remaining time in one line. The end line gives the speed (`× brže od stvarnog vremena`) and an estimate for a 60-min episode: mention it once.
- **Interrupted** (laptop slept, the command timed out, Ctrl+C): run **the same command** again. Recordings > 7.5 min are done in ~5-min parts saved in `_tmp/transkript/`; it prints `Nastavljam prekinutu transkripciju: gotovo 7 od 12 dijelova …` and at most ~5 min of work is lost. Never delete `_tmp/transkript` while a transcription is unfinished. `--ispocetka` discards the parts; they are reused only for the same source, engine, model, language and dictionary.
- **Reproducible:** the same recording, model and computer always give the same text, so "transcribe again, maybe it comes out better" changes nothing. Fix the words in step 7, or offer another engine or model.
- **Memory / speed options:** `--nacin serijski` = least RAM (the user is editing in DaVinci at the same time, or it ran out of memory; batched restarts serially by itself when that happens), `--nacin skupno` = batched also for a short clip, `--skupina N` (batch size), `--niti N` (threads), `--biblioteka mkl|onednn` (matrix library; by default what `doctor.py --brzina` measured as faster on this CPU). `--model small` = ~2× faster on a CPU, more wrong words; `medium` is **slower** than turbo on a CPU, never suggest it for speed.

## When the user complains

| The user says | Do |
|---|---|
| "transkripcija je spora" | `doctor.py --brzina` (`upute/instalacija.md`, "Speed check"). A reel also goes through the second listener: `SHOFE_DRUGI_SLUSATELJ=0` turns it off |
| the text of an episode is wrong or in another language (Polish / English words) | rerun with `--motor whisper` (2–4× slower) |
| "transkribiraj ponovno" | same command = same text; correct it in step 7, or offer another engine (`--motor whisper` / `--motor parakeet`) |
| their real outro („hvala što pratite”) vanished from the subtitles | look at `obrada.izmisljotine` (decision and times); rerun with `SHOFE_IZMISLJOTINE=0` |
| a dictionary name they really said vanished or changed | look at `obrada.odjek_upita`; rerun with `SHOFE_ODJEK=0` |
| the text of a car recording got worse after an update | `SHOFE_CISCENJE_MODEL=spektar` (short recording: older noise removal), then `SHOFE_PREPOZNAVANJE_BUKA=0` (no noise removal), then `--bez-pripreme` (sound untouched) |
| an old Shofe crashed with `Invalid num_frames value (3100)` | fixed since 0.99.54; rerun the same command |
| a sentence is missing from the video | first look for it in `transcript.txt`: an `X` line was dropped as a retake (`upute/pauze.md`); not there at all = not recognised, try the other engine |

Set an environment variable only for that one run (PowerShell: `$env:SHOFE_ODJEK=0; python …`; bash: `SHOFE_ODJEK=0 python …`), not permanently, unless the user asks.

## Which engine

`--motor auto` (default) chooses by itself and prints why:

- **Parakeet** (NVIDIA Parakeet TDT 0.6B v3, full precision): Croatian recordings **≥ 5 min** on the CPU. ~3× faster than whisper with almost the same number of wrong words. Tell the user once that a long recording goes through Parakeet.
- **whisper** large-v3-turbo: everything else — reels and clips < 5 min, another `--jezik`, an NVIDIA GPU, an explicit `--model`.
- `--motor whisper` / `--motor parakeet` force one engine for one run. `SHOFE_MOTOR=whisper` (or `parakeet`) makes it permanent: only if the user asks for that. `transcript.json` → `obrada.izbor` holds the reason (`duga`, `kratka`, `jezik`, `model`, `nvidia`, `onnx-asr`, `model-parakeeta`, `okolina`).
- **Noise does not change the choice:** do not suggest `--motor whisper` just because a recording is noisy.
- Parakeet cannot be prepared (no internet, disk full, onnx-asr missing): it says why and uses whisper. For onnx-asr run `doctor.py --popravi`.
- `Zakucana verzija modela (…) više ne postoji na HuggingFaceu — skidam trenutnu (main) istog izvoza.` is information, not an error.
- `--pk-kvant int8` = a small old Parakeet (~490 MB, ~1 GB RAM, clearly more wrong words): only when RAM or disk is short.
- `--motor hibrid` is an experiment that is less accurate than whisper in Croatian. **Do not offer it**; if the user asks for it by name, say so.
- **Safety net:** Parakeet writes nothing where it does not recognise speech. Every part with speech but (almost) no words, or written in another language, is recognised again by whisper: `Sigurnosna mreža: K od N dijelova ima govor, a Parakeet u njima nije napisao … — prepoznajem ih whisperom …`, `whisper je dopunio …` (`obrada.mreza`). If whisper cannot be loaded it warns and keeps Parakeet's text: suggest `--motor whisper` when there is internet. `--bez-mreze` and `--mreza-bez-jezika` turn it (partly) off, only for comparisons.

## Messages transcribe.py prints

None of these needs an action from you; they explain why the text differs from the raw recognizer output.

| Line | Meaning | In `obrada` |
|---|---|---|
| `Popravak: N dio(va) govora bez teksta … +K riječi` | speech without words was recognised again | `popravak` |
| `Kratke rupe (0,5–1,2 s): +N riječi …` | short false starts whisper skipped | `kratke_rupe` |
| `Popravak: N preduga(ih) riječi … → K riječi` | one word stretched over a repeated sentence was opened up, so `plan.py` can see the retake | `skriveno` |
| `Izbačeno N riječi bez trajanja …` | whisper wrote the same words twice | `bez_trajanja` |
| `Izmišljotine („Hvala što pratite kanal.“): 1 — 1 izbačeno.` / `vraćeno „koju“` | a YouTube-subtitle phrase nobody said was removed; a real word it had replaced came back | `izmisljotine` |
| `Odjek upita („Kutina, Kutina, …“): 1 — 1 zamijenjeno.` | whisper wrote dictionary names instead of unclear speech | `odjek_upita` |
| `Rječnik: N imena ispravljeno po sličnosti (X → Y, …)` | names fixed from the dictionary (Parakeet) | `rjecnik` |
| `Drugi slušatelj: …` | see "Second listener" | `drugi_…` |
| `Zvuk za prepoznavanje: …`, `Govor u buci: …`, `Uklanjanje buke (dpdfnet2) …` | see "Noise and car recordings" | `priprema_zvuka` |

## Second listener

A reel (< 5 min, Croatian, whisper) is also recognised by Parakeet when its model is already on the disk (nothing is downloaded for this); a few seconds per minute. The transcript and timings stay whisper's; `plan.py` marks every spot where the two differ in `transcript.txt` as `[Parakeet: „whisper's words” → „Parakeet's words”]`. How to use the marks: `upute/ispravci.md`.

- Words Parakeet caught in a pause of whisper's are added (`Drugi slušatelj: +N riječi iz stanki whispera …`, marked `[čuo samo Parakeet: „…”]`) when at least one of them is confident; `… N stanki whispera s nesigurnim riječima ostaje bez riječi …` = most often singing on the car radio, not added. `SHOFE_DRUGI_RUPE=0` turns this off.
- A whisper loop (`Hvala i Hvala i …`) and a YouTube stock phrase over real speech are replaced by what Parakeet heard there (`N whisperova petlja zamijenjena …`, `N whisperova izmišljotina s YouTube titlova zamijenjena …`; `obrada.drugi_petlje`, `obrada.drugi_izmisljotine`). `SHOFE_DRUGI_PETLJE=0`, `SHOFE_DRUGI_IZMISLJOTINE=0` turn them off.
- `Drugi slušatelj (Parakeet) nije uspio … bez oznaka`: everything continues without marks.
- `SHOFE_DRUGI_SLUSATELJ=0` = off; `=1` = also download Parakeet's model (~2.6 GB) when it is missing, only if the user asks for it.

## Noise and car recordings

All of this changes only what the recognizer hears, **never the sound of the video**.

- Strong engine / road rumble or a very quiet recording: `Zvuk za prepoznavanje: jaka tutnjava niskih tonova … → filtar niskih 200 Hz; tiho … → pojačano +N dB (zvuk videa ostaje isti)`. Without it nothing is recognised in a loud car. `--bez-pripreme` turns it off.
- With that rumble the noise is also removed before recognition: recordings up to 15 min by a small neural model (DPDFNet2, 10 MB downloaded once; the line ends with `[model dpdfnet2]`); longer ones too when a short probe shows this computer is fast enough (`Uklanjanje buke (dpdfnet2) za N min snimke: procjena X min … → čistim modelom.`), otherwise by subtracting the steady noise (`→ presporo, koristim oduzimanje stalne buke.`, `Govor u buci: Parakeet prepoznaje zvuk s oduzetom stalnom bukom.`).
- `Model za uklanjanje buke (dpdfnet2) nije dostupan …; u buci koristim oduzimanje stalne buke.` → nothing to do.
- `UPOZORENJE: snimka je vrlo bučna (govor tek ~N dB iznad buke) …` → tell the user once that the text will have many errors with any engine, and that a lavalier mic close to the mouth or closed windows help next time.

## Names from the dictionary (Parakeet)

whisper gets the dictionary as its prompt. Parakeet takes no prompt, so after it names (terms with a capital letter or a digit, from `rjecnik.txt`, added and learned ones, or `--prompt "A, B, C"`) replace words that are close enough in letters or pronunciation, keeping the Croatian ending: `Fertelmesu` → `Fertelmešu`, `Šekar` → `Shekhar`. It is deliberately careful: lowercase terms are never used, an ordinary word never becomes a name (`kutija` stays), and a derived form (`Fertelmešovu`) is not touched — fix those in step 7. `--bez-rjecnika` turns it off (comparisons). Learned corrections ("krivo → točno") are applied by `plan.py` with both engines. The dictionary itself: `upute/titlovi.md`, "Vocabulary".

## What the repairs do

whisper silently drops sentences, writes a repeated sentence once, or invents a phrase in a pause; each repair listens to that spot again and accepts only what is confident. They are always on. For comparisons only: `--bez-popravka` (all of them), `--bez-skrivenog` (only stretched words), `SHOFE_KRATKE_RUPE=0` (only short gaps). Every decision, with times and what was heard, is in `obrada.<name>.popis`, so when the user asks "why does it say this here", look there first. Thresholds and measurements: ODLUKE.md in the Shofe repository.
