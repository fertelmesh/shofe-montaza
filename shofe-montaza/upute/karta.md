# Video map: topics, moments, laughter, what is said and when

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Running analyze.py · Topics and moments (you write them) · Laughter · Overview for the user · Using the map

## Running analyze.py

`python "<skill>/scripts/analyze.py" shofe_projekt` after transcribe (and after `govornici.py`) → `analiza.json` and a short readable `analiza.txt`. Always for videos longer than ~3 min, podcasts and clip hunting; for a short reel it is optional, but read its `Loši kadrovi` line.

- It measures each speaker's share (if `govornici.json` exists), silences, loudness (whole video and per segment), speech tempo, scene cuts, blurry / dark / overexposed shots, clip joins, laughter and applause. Segment numbers match `edit.json` (same `--pauza` as plan.py, default 0.3).
- ~8× faster than real time on a weak laptop for a short clip, ~25–40× on a recording ≥ 5 min. `--bez-slike` skips the picture part, `--bez-zvukova` laughter; `--sve-slicice` = every frame (slower, a scene cut is exact instead of ≤ 0.1 s late), `--brzo` = the fast way on a short clip too.

## Topics and moments (you write them)

**You** add the meaning in `analiza.json`; rerunning analyze.py keeps it. Times are source seconds (from the word times in `transcript.json` / segment times).

- `teme`: `[{"od": s, "do": s, "naslov": "3–6 words", "sazetak": "one sentence"}]` — consecutive topics covering the talk.
  - Topics are **hard bounds for clips** (M23.4b3c): `isjecci.py` proposes clips inside one topic and crosses a boundary only when no room is left inside topics. So a topic is one thought about one thing.
  - Several people: when one person's longer statement (≥ ~15 s) follows another's — a reply in a debate, two monologues in a row — start a new topic there even if the subject is the same, unless the second person directly answers the first one's question. A back-and-forth conversation on one subject stays one topic.
  - Put the boundary where the speaker or the content changes (`transcript.txt` shows who speaks), not at a full stop that splits a sentence: in car noise the transcript puts full stops mid-sentence. Shofe moves a boundary to the nearest sentence start within 3 s.
- `trenuci`: `[{"od": s, "do": s, "vrsta": "hook|poanta|smijeh|emocija|savjet|citat|akcija|ostalo", "ocjena": 1-5, "opis": "why it is strong"}]` — the strongest moments: a promise / question that makes people stay (hook), the payoff, laughs, emotional or quotable lines, concrete tips. 5 = would open a reel with it. Quality over quantity (for 1 min ~2–4, for 60 min ~20–40).
- Then check: `python "<skill>/scripts/analyze.py" shofe_projekt --provjeri` (refreshes `analiza.txt`; on mistakes exits 1 and lists them — fix and rerun).

## Laughter

The transcript has no laughs, so analyze.py hears them in the sound (first run downloads ~100 MB once) and writes `zvukovi`: `[{"vrsta": "smijeh"|"pljesak", "od", "do", "sigurnost" 0–1, "iza": segment id, "kraj_zvuka"}]`.

- `iza` is the sentence the laugh follows (that segment gets `"smijeh": true`, shown as `! smijeh iza` in `analiza.txt`). The sentence before a laugh, often the one or two before it, is usually the punchline → a `poanta` / `smijeh` moment ending where the laugh ends, so a clip keeps the laugh. Laughter during someone's own sentence = they are laughing while telling it.
- Read the text before trusting it: ~9 of 10 detections are real laughs, but one with nothing funny before it is probably noise (a cough, rustling) — skip it. About 3 of 10 laughs are missed, so no laugh in `zvukovi` does not mean a line is not funny. `sigurnost` 0.06–0.3 is normal. `pljesak` (applause, cheering) marks the end of a performance or a toast.
- **A laugh is not a pause:** plan.py copies the laughs into `edit.json` `"smijeh": [{"od", "do"}]`, and the cut keeps up to 3 s of a laugh that starts right after the last kept word, until it goes quiet (`utihne` in `analiza.txt`), never into the next word. The same holds in clips and in `skrati` (a thought followed by a laugh gets more importance, `smijeh iza`).
- The user hears dead air or noise after a sentence that is not laughter → set that item `"zadrzi": false` (or `"smijeh": []` for none); `uredi.py makni` on that range also cuts it.
- `"zvukovi": null` = not measured; `zvukovi_napomena` says why (e.g. no internet on the first run — rerun analyze.py later).

## Overview for the user

analyze.py (and `--provjeri`) also writes `pregled.html` in the project folder: one offline page with the video, a timeline (loudness, silences, speakers, topics, moments, laughter, bad shots, cuts), lists of moments and topics, speaker shares and a searchable transcript; clicking anything jumps the video there. After you add `teme` / `trenuci` and run `--provjeri`, tell the user they can open it by double-clicking. "Pokaži kartu", "otvori pregled", "pokaži mi analizu" → `python "<skill>/scripts/pregled.py" shofe_projekt --otvori` (rebuilds it and opens the browser).

## Using the map

- What is in the video, when, who talks how much → answer from `analiza.txt`.
- Cut or avoid `losi_kadrovi` (blurry / dark parts), consider `tiho` segments (mic problem?) and `brzo` tempo when choosing `brzina`, and pick `hook` / `naglasi` from the best `trenuci`.
