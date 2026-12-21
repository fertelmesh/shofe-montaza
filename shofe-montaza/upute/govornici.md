# Speakers: who talks when

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Running govornici.py · Wrong number of speakers · Messages govornici.py prints · Car recordings

## Running govornici.py

`python "<skill>/scripts/govornici.py" shofe_projekt` after transcribe, before analyze / plan, whenever more than one person talks (podcast, interview, a guest). Skip it for a solo reel. → `govornici.json`.

- If the user knows how many people talk, add `--broj N`: it is more reliable, above all in a car.
- Speakers are `G1`, `G2`… in order of first appearance. It prints a transcript by speaker: read it, work out who is who (e.g. the host introduces the guest), confirm with the user if unsure, then name them: `--imena "G1=Marko,G2=Ivan"` (instant, no re-analysis; names survive reruns).
- After this `plan.py` and `analyze.py` put the speaker on every segment (`"govornik"`), a segment never spans two speakers, and `transcript.txt` shows `Ime: tekst`.
- CPU, ~7× faster than real time on a short clip, ~15–20× on a recording ≥ 5 min; `--korak 1` = slower and finer, if a long recording gets clearly wrong speakers. The first run downloads two small models (~36 MB).
- A wrong speaker on a reply shorter than ~1 s ("Da.", "Točno.") is expected; fix that segment's `govornik` by hand if it matters.

## Wrong number of speakers

| Problem | Do |
|---|---|
| one person split into two | rerun with `--broj N`, or `--spoji 0.5` |
| two people merged into one | rerun with `--broj N`, or `--spoji 0.7` (higher → more speakers; default 0.6) |
| a guest who said very little is missing | `--broj N` with the real number of people |
| a new speaker who is really noise or laughter | without `--broj`: `SHOFE_GOVORNICI_TIHI=0`; with `--broj`: `SHOFE_GOVORNICI_RAZLICITI=0` |
| a speaker with `--broj` is worse than in an older Shofe | `SHOFE_GOVORNICI_GRUPIRANJE=staro` |

`govornici.json` → `grupiranje` shows the voice groups and how they were joined.

## Messages govornici.py prints

- `Tihi sudionik: N s govora u K kratkih komada jednog glasa → svoj govornik` (also `(umjesto dva skoro ista glasa, …)`): a quiet participant heard only in short pieces got their own speaker. Check in the printed transcript that it is a person.
- `Zvuk za govornike: …`, `Tihi govor u buci: dopunjeno N komada (X s) …`: see "Car recordings".

## Car recordings

With strong engine / road rumble it filters low tones, removes the steady noise while looking for speech, and searches the gaps once more for quiet speech. The video's sound is never changed; a quiet recording is not affected. If the user says speakers on a car recording got worse after an update, try in this order: `SHOFE_GOVORNICI_DOPUNA=0` (words of one person given to another), `SHOFE_GOVORNICI_CISCENJE=0` (only the low-tone filter), `SHOFE_GOVORNICI_PRIPREMA=0` (neither). Other `SHOFE_GOVORNICI_…` variables are for measurements, not for the user.
