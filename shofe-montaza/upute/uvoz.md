# Import, joining, cropping, frame that follows the speaker

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Prepare clips · Formats · Frame follows the speaker

## Prepare clips

`python "<skill>/scripts/prepare.py" <clips or folder> --out shofe_projekt [--format 9:16|16:9|1:1|4:5]`

- Clips are joined in the given order (a folder → sorted by file name). Ask about the order only if the names don't make it obvious.
- Default 9:16. Use 16:9 for "YouTube"/"dugi video". Landscape clips get centre-cropped; adjust with `--crop-x 0.3` (0 left … 1 right) after checking a frame. When landscape footage shows **people talking** (podcast, interview, two people in the car) and the format is narrower (9:16, 4:5, 1:1), use `kadar.py` instead ("Frame follows the speaker" below).
- Put the project folder next to the clips unless the user says otherwise.
- Several cameras of the same event or a separate sound recorder are not joined but synced: `upute/podcast.md`.

## Formats

All of these load without manual work: iPhone HEVC HLG / Dolby Vision (rotation metadata), Android VFR and HDR10, Insta360 exports, GoPro, 4:2:2 10-bit cameras, 120 fps, MKV, MOV with audio starting after the picture (silence is added), clips without audio (silent track). HDR becomes normal colour with mid-tones, white and saturation as the phone shows them, also in every podcast camera; shots of an HDR camera encoded before 0.99.14 are redone by the next `rezija.py`. If `kadar.py` on an old project (Shofe < 0.99.12) prints that clips moved, rerun `transcribe.py` (and `govornici.py` / `analyze.py`) before plan / render.

## Frame follows the speaker

Step 4b. Landscape clips with faces → 9:16 / 4:5 / 1:1; after step 4 when several people talk, or right after transcribe for one person: `python "<skill>/scripts/kadar.py" shofe_projekt`.

- It finds faces in the **original clips**, decides who speaks when (speaker from `govornici.json` matched to the face whose lips move; without it: whose lips move most), writes `kadar.json` and rebuilds `source.mp4` with a moving crop. Timing does not change, so transcript, govornici.json, analiza.json and edit.json stay valid and it can run at any point before render (`render.py` again afterwards).
- It prints the people (`O1` left …, with matched speaker) and the shots (`od–do`, person, `miruje`/`prati`, crop_x).
- Behaviour: a switch between people is a hard cut, never a pan; a shot lasts ≥ 1.5 s (a short "da" does not switch); the camera stays still while the face sways and follows smoothly only when the person moves; a voice with no face in the picture keeps the current shot; one person → always centred on them; no faces → the fixed `--crop-x` crop stays. Vertical clips are skipped.
- Check with `render.py --kadar` (step 8) at a couple of speaker changes. Wrong person → usually the speakers are wrong: fix `govornici.py` (e.g. `--broj`), then rerun `kadar.py`.
- `--analiza` = only `kadar.json` + printout (video unchanged); `--vrati` = back to the fixed crop. Re-running `prepare.py` drops the tracking (run `kadar.py` again).
