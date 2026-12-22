# Text, graphic, background or clone behind the person

Part of the Shofe skill. `<skill>` = the folder with SKILL.md; "First edit" and its step numbers are in SKILL.md; `upute/…` files are next to this one.

In this file: Text behind the person · New background behind the person · Clone: the same person twice in the shot · Mask flicker check · Templates behind the person

## Text behind the person (`efekti.py dodaj iza`, `osoba.py`)

"tekst iza mene", "naslov iza glave", "da ja stojim ispred teksta", "text behind": a big word (Anton, upper case) stands **behind** the person — the head and shoulders cover the lower part of the letters, like a magazine cover. Shofe cuts the person out of each frame with MODNet (Apache-2.0, 26 MB model, downloaded once into the models folder; runs in OpenCV on the CPU, no new package, no cloud).

- `python "<skill>/scripts/efekti.py" shofe_projekt dodaj iza 0:03-0:06 --tekst "SUNČANO"` (or `--na "citat"`; aliases `tekst_iza`, `iza_osobe`). `--tekst "SUNČANI|PUT"` = two lines (a longer text with a space is split into two balanced lines by itself). Max 40 characters — one to three words; the user's word, spelled with č ć š ž đ, never invented. `--boja #FFC21A` (default white with a soft shadow; use the style's accent for a branded look), `--polozaj auto|gore|sredina|dolje`.
- `auto` (default): from the person mask of the middle frame Shofe finds the top of the head and puts the text so ~40 % of its height is behind the head, inside the reel safe zone (not in the top ~11.5 %, above the subtitles). If the person would cover more than 45 % of the letters (a tight close-up), it moves the text / makes it smaller (down to half) until it reads; with no room at all it takes the least covered place — then tell the user this shot is too close and suggest a wider shot or `--polozaj gore`.
- Timing: the text rises in from below in 0.35 s and fades out in the last 0.25 s; 0.5–15 s; best on the hook or a title moment (first 1–3 s of a reel, or a topic change), 1 per reel, 2–4 s, on a shot where the person is still and has space above the head. Not under the hook title (both sit at the top).
- Render: the same extra pass as HTML graphics (`Grafika: 1 (E3; renderirao 1, …)`), **no HyperFrames needed**: that part of the finished video is read, masked (`maska osobe za N sličica`) and composited; masks and the finished piece are cached in `_tmp/grafika/`, so a re-render without changes there costs <1 s. Cost: ~15 s per 3 s of 1080×1920 on 2 CPU cores (first time). If the model cannot be downloaded the video is rendered without it and says `tekst iza osobe E3 nije u videu: …`.
- `efekti.py pokazi E3` / `render.py --kadar 0:04` show it exactly (mask computed from that frame). `python "<skill>/scripts/osoba.py" pokazi slika.png|video.mp4 [--t 0:03] [--tekst …]` → `*_osoba.png`: left the mask (green = background), right the text behind the person — **Read it** when the user asks whether the effect will work on a clip. `osoba.py provjera` / `preuzmi`; `doctor.py` shows `[--] osoba` until the model is downloaded.
- Limits: the mask is per frame (neighbouring masks are blended where they barely differ, against flicker); fast motion or a busy background with similar colours can make edges shimmer — Read `pokazi` frames. A mask finds people, not objects. DaVinci: a marker (`Efekt E3: iza`).
- In the effect gallery as `iza` (text „SHOFE“).
- Subtitles, the hook title and effect labels stay **in front of** the text (Shofe renders the subtitle layer for that part and puts it back over the result).

## New background behind the person (`efekti.py dodaj pozadina`, M5.7b)

"zamuti pozadinu", "makni pozadinu", "stavi me na plavu pozadinu", "iza mene neka bude slika/video X", "green screen bez platna": the person (MODNet mask, same as "Text behind the person") stays, the room behind is replaced. No HyperFrames needed.

- `python "<skill>/scripts/efekti.py" shofe_projekt dodaj pozadina 0:00-0:08` → **blurred** own background (default, `--zamuti 0.5`; 0 = sharp … 1 = very soft). The blur is masked: the person's colours do not leak into it (no bright halo around the head).
- `--boja #1E3A5F` → one colour with a soft top-to-bottom gradient; use the style's accent or a calm dark tone. `--slika pozadine/ured.jpg` → an image (jpg/png/webp, inside the project folder or an absolute path) scaled to **cover** the frame, centred; `--video more.mp4` → a video, covering the frame, **looped** if shorter, starting from its beginning at the start of the effect. With an image or video `--zamuti 0.2–0.4` adds a little depth (recommended: it hides that the light does not match). One of `--boja`/`--slika`/`--video`. Aliases: `zamuti`, `nova_pozadina`, `green_screen`, `blur`.
- 0.5–600 s (a whole reel is fine); two backgrounds may not overlap (`--zamijeni`). It fades in/out over 0.2 s, except at the very start/end of the video (a background for the whole reel starts on frame 1).
- Edges: the mask is slightly tightened and the old background colour is removed from soft edges (hair), and a little light of the new background wraps the edge (light wrap), so the person does not look cut out. Subtitles, hook title and labels stay in front.
- Order: new backgrounds are laid first, then text behind the person and HTML graphics — `iza` text and `--iza` templates stand on the new background, in front of it.
- If MODNet does not see a person in that part (no one in shot, a drawing, a product shot), the background is **not** changed and render says `pozadina E2 nije u videu: u tom dijelu Shofe ne vidi osobu …` — tell the user. If the image/video file is missing: `… ne postoji`.
- Mask: computed at 512 px (MODNet's training size — at 384 it loses the lower body in wider shots) from a **subtitle-free copy** of the picture that render writes alongside the video when such effects exist (`_tmp/grafika/cisto.mp4`, deleted afterwards): burned-in subtitles and labels confuse the model. Text behind the person uses the same clean copy (384 px, only the head matters).
- Cost on 2 CPU cores, 1080×1920: ~0.45 s per frame the first time (mask ~0.22 + composite ~0.22; a 3 s background ~40–45 s), cached afterwards. Long backgrounds (a whole 60 s reel ≈ 15 min the first time) — say so before rendering, suggest a shorter part or `--brzo` preview first.
- `efekti.py pokazi E2` / `render.py --kadar 0:04` show it exactly (mask from that frame). **Read the image**: hair edge clean, no hole in the body (e.g. a dark jacket against a dark wall), hands not cut off. A mask finds people; things the person holds (a remote, a filter) may disappear when they are away from the body — then suggest blur instead of a colour/image.
- DaVinci: a marker (`Efekt E2: pozadina`); the composited piece is in `_tmp/grafika/grafika_pozadina_*.mp4`.
- In the effect gallery as `pozadina` (colour #1E3A5F — shows the cut-out edge best).

## Clone: the same person twice in the shot (`efekti.py dodaj klon`, M5.7c)

"kloniraj me", "dvojnik", "dvaput ja u kadru", "neka moj klon stoji iza mene", "klon koji kima": the person (MODNet mask, 512 px, from the subtitle-free copy) is taken from **another moment** and stands beside/behind them. No HyperFrames needed.

- `python "<skill>/scripts/efekti.py" shofe_projekt dodaj klon 0:05-0:09` → by default the clone is the person **one second earlier** (one second later if the effect starts in the first second): it repeats what they did, like an echo. `--iz 0:30` = the clone plays from 0:30 of the finished video (pick a moment where the person reacts: nods, laughs, crosses arms, looks at "himself"; stored as source time, so it survives later cuts). `--zamrzni` = a still pose from that moment (good for "the clone listens, I talk").
- Placement: the side with more room (`--strana lijevo|desno`), `--velicina 0.85` × the person's height (0.4–1.2; smaller = further back), overlapping ~30 % behind the person, the person always in front. If the person is cut by the bottom of the frame, so is the clone (no floating torso); if they stand full-height, the clone stands on the same floor line; a head cut by the top of the frame keeps the clone full size. A clone whose shoulder is cut by the side of the frame is mirrored automatically so that cut stays at the frame edge (`--bez-zrcala` keeps it unmirrored with a soft fade instead — use it when the shirt has a logo/text; `--zrcalo` always mirrors, "facing each other").
- A soft shadow behind the clone, fade in/out 0.25 s. Subtitles, hook title and labels stay in front. 0.5–20 s; two clones may not overlap (`--zamijeni`). Aliases: `dvojnik`, `blizanac`, `kloniraj`, `clone`.
- Works best with a **static camera** (tripod/phone on a stand) and room beside the person; in a tight 9:16 talking head the clone peeks from behind the shoulder. With a moving camera the clone's background does not match — say so. If MODNet sees no person in the effect or in the clone's moment: `klon E3 nije u videu: … ne vidi osobu` (try another `--iz`).
- Order: new background → clone → text/graphics behind the person (the clone stands on the new background; `iza` text is masked only by the original person).
- `pokazi E3` / `--kadar` show the clone from the **last render** (the clone needs other moments of the finished video); before the first render they say so. Read the image: clone fully in frame or cut only at the frame edge, no straight cut through the clone, faces not covered by subtitles.
- Cost ≈ like a new background (two mask passes + composite): ~45 s for 3 s of 1080×1920 here the first time, cached afterwards.
- In the effect gallery as `klon` (mirrored, from the same piece).

### Mask flicker check (`osoba.py treperenje`)

`python "<skill>/scripts/osoba.py" treperenje klip.mp4 --od 0:10 --do 0:16 [--tijelo]` measures how much the person mask flickers at the edge where the picture itself does not change (head/hair = default 384 px as for text behind; `--tijelo` = 512 px as for background/clone) and writes `klip_treperenje.png` (first, middle and worst frame; green = background). Under 4 % calm, 4–8 % the edge shimmers a little, over 8 % visible flicker. Shofe smooths the mask over time on still pixels (motion keeps the new mask), which roughly halves the number. Use it when the user asks whether an effect will flicker on a clip, and report both numbers.

### Templates behind the person (`--iza`)

Any HTML graphic or template (except `mobitel` and other `--pozadina` ones) can stand behind the person: `efekti.py dodaj recenica 0:01-0:04 --var "tekst=…" --var polozaj=gore --iza` (also `dodaj grafika … --html … --iza`). HyperFrames renders the graphic as usual, then the person (and the subtitles) are put back in front. Use it for a big sentence or number that the head overlaps a little at the top (`polozaj: gore`), like a magazine cover; keep `auto` (beside the face) when the text must be fully readable. Needs HyperFrames and the MODNet model; if the mask fails the graphic is laid over the person and render says so.
