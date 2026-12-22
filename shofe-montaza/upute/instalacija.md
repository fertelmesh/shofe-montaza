# Setup: installation, Python, downloads, speed, errors

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Setup check · Which Python · Blocked by Windows · Updating Shofe · First downloads · Speed check · Canary model · Troubleshooting

## Setup check

`python "<skill>/scripts/doctor.py"` once per session. `[OK]` fine, `[--]` optional or not downloaded yet (**not an error**), `[!!]` must be fixed: run it with `--popravi`. It installs only what is missing, too old or does not load (ffmpeg, single Python packages); packages that work stay as they are, and optional parts are not downloaded: HTML graphics (~150 MB) with `grafika.py instaliraj` when the user wants them, the person model (26 MB) by itself at the first effect that needs it. If ffmpeg was just installed, tell the user to restart Claude. The first line shows the Shofe version (`doctor.py --verzija` prints only that): tell it to the user when they ask which version they have or report a bug. Python packages come from `<skill>/requirements.txt`. The `ljuska` line says which shell your commands run in: in Windows PowerShell 5.1 / PowerShell 7 text with „…” goes in single quotes and a one-run environment variable is `$env:IME=1; python …`; in Git Bash or bash `IME=1 python …`. `[--] ljuska: ne vidim …` is not an error.

## Which Python

Shofe's packages live in one specific Python (64-bit 3.11–3.14; 3.15 has no onnxruntime yet). `install.ps1` picks or installs it and writes its full path to `<skill>/python.txt`.

- If `python` in your shell is not that interpreter (or is missing), use the path from the file in every command: `"C:/Users/.../python.exe" "<skill>/scripts/render.py" …`. Scripts started with another Python re-run themselves with the recorded one, so plain `python` also works when it exists.
- No `python.txt` and no working `python`, or doctor says `[!!] python: … nema sve pakete`: run `powershell -NoProfile -ExecutionPolicy Bypass -File "<skill>/install.ps1"` (finds or installs a supported Python next to the existing one, then all packages; `doctor.py --popravi` does the same).
- Never pip-install packages into an unsupported Python and never ask the user to uninstall theirs.

## Blocked by Windows

`doctor.py` exits with 3 and prints „Windows ga ne pušta (Smart App Control)”, or any command fails with `WinError 4551` / „An Application Control policy has blocked this file” (Windows prints it in its own language) → the package **is** installed, Windows refuses to load it.

- Do not reinstall, do not try other versions, do not edit the registry or turn the protection off yourself.
- Run `doctor.py`, show the user its explanation and let them decide; turning Smart App Control off is their own step in Windows Security.
- „Smart App Control: uključen” with everything else `[OK]` needs no action.

## Updating Shofe

„nadogradi Shofe”: the user pastes `irm https://raw.githubusercontent.com/fertelmesh/shofe-montaza/main/instaliraj.ps1 | iex` into Windows PowerShell, then restarts Claude desktop.

## First downloads

Models download by themselves when first needed, once. doctor's `modeli` line says how much is still to come (`[--] modeli: prvi reel skida još ~1,7 GB, sve skupa ~…`).

| First … | Downloads |
|---|---|
| reel | whisper 1.6 GB + small models ~110 MB |
| episode (≥ 5 min) | Parakeet 2.6 GB, small models ~65 MB, almost always whisper too: ~4.4 GB when there was no reel before |

- When the line names more than ~100 MB: tell the user the size and that it happens once, then **run the command that downloads in the background** (`transcribe.py`, or everything ahead of time with `doctor.py --preuzmi reel` / `--preuzmi sve`). At home 1.6 GB takes several minutes, longer than the default time limit of one command. Check its output now and then (`  30 % (485 MB / 1,6 GB, još ~3 min)`).
- Stopped, or the connection dropped → run **the same command** again: whisper and Parakeet continue from the last byte. Do not start it twice; a second process waits for the first (`Isti model već skida drugi proces`).
- `GREŠKA: model whisper … nije skinut` = no internet or no disk space: the message says which; pass it on in plain words.
- "skini sve unaprijed", "pripremi za rad bez interneta" → `doctor.py --preuzmi sve`. `python "<skill>/scripts/modeli.py"` lists every model, its size and whether it is on the disk.
- Optional large model for filled pauses („eee”), ~815 MB: `doctor.py --preuzmi poluglas`, only when the user asks about better „eee” removal (`upute/pauze.md`, "Large model").

## Speed check

When the user asks how fast Shofe is on their laptop, which model to use, why transcription is slow, or before the first long episode: `python "<skill>/scripts/doctor.py" --brzina` (sample from the remembered project with the most speech) or `--brzina "<video or project>"`. A few minutes, so run it in the background. Projects are not touched.

- It runs the real steps on a 2-min speech sample (`--uzorak 60` = shorter; `--model small` measures another model and downloads it) and prints a table per step, the **video-map estimate for 60 min against the 20-min goal** and a recommendation. **Tell the user the estimate and the recommendation in 2 lines.** The last 10 results are in `%LOCALAPPDATA%/Shofe/brzina.json`.
- Recommendations: goal met → stay on the default; a bit slower → stay on the default and run episodes in the background; much slower but `small` would make it → `--model small` for long episodes only (more wrong words; reels stay on turbo); not even small → background, overnight. **`medium` is not faster than turbo on a CPU**: never suggest it for speed.
- `Na ovom procesoru … transcribe.py ga odsad koristi sam` = it found a faster setting and remembered it: tell the user in one line. If batched was slower than serial it says to use `--nacin serijski`.
- `Parakeet … nije izmjeren: model još nije skinut` → tell the user the first episode will be faster than the estimate (usually 2–4× faster transcription).

## Canary model

`doctor.py --preuzmi canary` (~1.4 GB) downloads a third recognizer that **no editing step uses**: `[--] canary: Canary nije preuzet …` is not an error, do not offer the download. Only if the user asks about it: `python "<skill>/scripts/canary.py" <video> [--od S --do S]` prints its Croatian text. `staro izdanje možeš obrisati (ne koristi se): <path>` = the user may delete that folder themselves. `[!!] canary: …` during the download says what is wrong (checksum, disk space); the same command resumes.

## Troubleshooting

- `ffmpeg nije pronađen` right after installing → restart Claude so PATH updates, or run doctor again (it also searches the winget folder).
- Transcription very slow → run `doctor.py --brzina` and follow its recommendation (`--model small` is ~2× faster on a CPU; `medium` is slower than turbo there); an NVIDIA GPU is used automatically if CUDA libraries are present.
- Empty transcript → the clip has no speech or the wrong language; try `--jezik auto`.
- Subtitles in a wrong font → make sure `shofe_projekt/fonts` exists (render.py copies it) and the style's `font` name matches one of the bundled fonts in `<skill>/fonts` exactly.
- `govornici.py` cannot download models (no internet / firewall) → it needs internet once; models live in `%LOCALAPPDATA%/Shofe/modeli` (or `SHOFE_MODELI`).
- Never delete the user's original clips; all work happens in the project folder.
