"""Demo za pregled prekretnice M5 (efekti i grafika) → demo/ (videi ≤ 8 MB, slike).

  python tests/make_demo_m5.py                 sve
  python tests/make_demo_m5.py --radna MAPA    radna mapa ostaje (za provjeru); --samo-demo: samo složi demo

Dva izmišljena reela (sintetski glas espeak-ng, nacrtana osoba kojoj se usta miču po glasu):
  * Markov reel „SF klima: čišćenje klime" — soba s klimom na zidu; 8 rečenica u kojima ima predstavljanja,
    brojki, nabrajanja, naglaska, prošlosti i otkrivanja (pa Shofe ima što predložiti).
  * tuđi reel „Tri greške kod kave" — reel koji se Marku sviđa: druga osoba, kuhinja, svijetleći (neon) titlovi,
    energična montaža, filmska boja. Iz njega uzorak.py napravi stil.

Put kao na laptopu: prepare.py → (transkript iz scenarija: modeli nisu u sandboxu) → plan.py → efekti.py predlozi
(Claudeov pregled: sve uzeto, oznaka s imenom) → predlozi primijeni → efekti.py dodaj iza (tekst iza osobe) →
render.py → efekti.py galerija → stilovi.py galerija + montaza → uzorak.py (stil iz tuđeg reela) → render u tom stilu
→ uzorak.py usporedi.

Što nastaje:
  demo/M5_efekti.mp4     reel s efektima koje je Claude izabrao po tekstu + galerija svih efekata
                         (zumovi, zamrzni, boja, zvuk, 11 prijelaza, 10 HTML predložaka, osoba: tekst iza, pozadina, klon)
  demo/M5_stilovi.mp4    isti komad u 12 stilova titlova, pa dulji komad u 7 stilova montaže
  demo/M5_uzorak.mp4     stil iz uzorka: tuđi reel → izmjereno → Markov reel u tom stilu → jedan do drugoga
  demo/M5_galerija.png   sličica svakog efekta (galerija.png)
  demo/M5_usporedba.png  usporedba uzorka i Markova videa (usporedba.png)

Treba ffmpeg, espeak-ng, opencv-python-headless, Pillow, Playwright s Chromiumom, HyperFrames (grafika.py ga
instalira) i model osobe (osoba.py preuzmi) (~25 min na 2 jezgre).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m2 as M2  # noqa: E402  (run, ff, spoji, kartice)
import make_demo_m4 as M4  # noqa: E402  (kartice, slaganje, zvuk)

ROOT, FONTS, DEMO = M2.ROOT, M2.FONTS, M2.DEMO
SCRIPTS = M2.SCRIPTS
run, load, save, e, dur, ff = M2.run, M2.load, M2.save, M2.e, M2.dur, M2.ff

SR = 48000
FPS = 30
W, H = 720, 1280
SIZE = (W, H)
TOP = "PREGLED M5 · EFEKTI I GRAFIKA"
STIL_UZORKA = "demo_m5_uzorak"       # stil koji uzorak.py napravi u styles/ (na kraju se briše)

# Markov reel: (tekst, pauza poslije). Svaka rečenica ima nešto za pravila prijedloga efekata.
MARKO = [
    ("Bok, ja sam Marko iz Kutine.", 0.7),                         # predstavljanje → zamrzni s oznakom
    ("Danas čistimo klimu za samo deset minuta.", 0.8),            # brojka → trzaj
    ("Prvo skinete poklopac i izvadite filter.", 0.8),             # nabrajanje na rezu → prijelaz
    ("Filter operete toplom vodom, to je najvažnije.", 0.8),       # naglasak → guranje
    ("Nekad sam to radio cijelo jutro.", 0.8),                     # prošlost → film
    ("Zamisli, onda klima troši trideset posto manje struje.", 0.8),   # iznenađenje / brojka
    ("I gotovo, klima radi kao nova!", 0.7),                       # otkrivanje → pad
    ("Zapratite za još savjeta.", 0.6),                            # → tekst iza osobe
]
UZORAK = [
    ("Tri greške kod kave koje svi rade.", 0.35),
    ("Prva, voda ne smije kipjeti.", 0.3),
    ("Druga, kava mora biti svježe samljevena.", 0.3),
    ("Treća, nikad ne pij kavu odmah nakon buđenja.", 0.3),
    ("Probaj sutra i javi mi razliku!", 0.4),
]
GLAS = {"marko": ["-v", "hr", "-s", "150", "-p", "40"], "uzorak": ["-v", "hr+f3", "-s", "165", "-p", "62"]}
# boja kože, kose, majice (BGR), položaj/veličina lica (udio širine, visine, px), duga kosa
OSOBA = {"marko": ((140, 170, 215), (40, 50, 60), (150, 80, 60), 0.5, 0.39, 140, False),
         "uzorak": ((130, 160, 210), (30, 45, 95), (70, 125, 75), 0.5, 0.37, 130, True)}
OZNAKA = "Marko, SF klima"
IZA = ("Zapratite", "ZAPRATI")      # rečenica → tekst iza osobe
MONTAZA_UZORKA = {"stil": "neon", "montaza": "energija", "boja_slike": "kino"}


# ------------------------------------------------------------------ snimke
def soba(vrsta):
    """Pozadina: Markova soba s klimom na zidu ili kuhinja s pločicama (da se vidi zamjena/zamućenje)."""
    import cv2
    bg = np.zeros((H, W, 3), np.uint8)
    if vrsta == "marko":
        bg[:] = (170, 195, 215)                                            # topli zid
        cv2.rectangle(bg, (60, 70), (660, 250), (245, 245, 242), -1)        # klima na zidu
        cv2.rectangle(bg, (60, 70), (660, 250), (200, 200, 198), 3)
        for y in (205, 220, 235):
            cv2.line(bg, (90, y), (630, y), (190, 190, 188), 3)
        cv2.circle(bg, (620, 110), 9, (80, 200, 90), -1)                    # lampica
        cv2.rectangle(bg, (520, 330), (700, 760), (225, 205, 150), -1)      # prozor
        cv2.rectangle(bg, (520, 330), (700, 760), (110, 120, 130), 8)
        cv2.line(bg, (610, 330), (610, 760), (110, 120, 130), 6)
        cv2.rectangle(bg, (20, 520), (190, 535), (60, 90, 120), -1)         # polica s kutijama
        rng = np.random.default_rng(3)
        x = 28
        for _ in range(5):
            w = int(rng.integers(22, 36))
            h = int(rng.integers(50, 110))
            cv2.rectangle(bg, (x, 520 - h), (x + w, 520), tuple(int(v) for v in rng.integers(40, 220, 3)), -1)
            x += w + 4
        cv2.ellipse(bg, (110, 1000), (90, 160), 0, 0, 360, (60, 140, 70), -1)   # biljka
        cv2.rectangle(bg, (70, 1120), (150, 1280), (60, 80, 120), -1)
        cv2.rectangle(bg, (0, 1180), (W, H), (90, 110, 140), -1)            # pod
    else:
        bg[:] = (160, 170, 120)                                             # tirkizne pločice
        for y in range(0, 700, 60):
            for x in range(0, W, 60):
                cv2.rectangle(bg, (x + 2, y + 2), (x + 57, y + 57), (175, 190, 135), -1)
        cv2.rectangle(bg, (0, 700), (W, 760), (70, 110, 150), -1)           # radna ploča
        cv2.rectangle(bg, (0, 760), (W, H), (60, 70, 85), -1)
        cv2.rectangle(bg, (560, 560), (650, 700), (40, 40, 45), -1)         # aparat za kavu
        cv2.circle(bg, (605, 600), 14, (200, 200, 200), -1)
        cv2.rectangle(bg, (60, 620), (110, 700), (240, 240, 240), -1)       # šalica
    return bg


def _sjencaj(img, maska, boja, jacina):
    """Ispuni masku bojom sa svjetlom odozgo lijevo (MODNet ravnu „naljepnicu“ ne vidi kao osobu, sjenu da)."""
    ys, xs = np.nonzero(maska)
    if not len(xs):
        return
    r = max(np.ptp(xs), np.ptp(ys)) / 2 + 1
    d = ((xs - xs.mean()) * 0.35 - (ys - ys.mean()) * 0.45) / r
    img[ys, xs] = np.clip(np.array(boja, float)[None, :] * (1 - jacina * d)[:, None], 0, 255).astype(np.uint8)


def nacrtaj_osobu(img, cx, cy, s, koza, kosa, majica, usta, duga_kosa=False):
    """Osoba u kameru: zaobljena ramena, vrat, kosa oko glave, uši, sjena. YuNet nađe lice (~0,77), MODNet
    izdvoji glavu i tijelo (provjereno: tekst iza osobe, nova pozadina, klon)."""
    import cv2
    h = img.shape[0]
    prazno = np.zeros(img.shape[:2], np.uint8)
    t = prazno.copy()
    cv2.ellipse(t, (cx, cy + int(s * 2.3)), (int(s * 1.55), int(s * 1.1)), 0, 180, 360, 255, -1)
    cv2.rectangle(t, (cx - int(s * 1.55), cy + int(s * 2.3)), (cx + int(s * 1.55), h), 255, -1)
    _sjencaj(img, t > 0, majica, 0.25)
    v = prazno.copy()
    cv2.rectangle(v, (cx - int(s * .3), cy + int(s * .6)), (cx + int(s * .3), cy + int(s * 1.35)), 255, -1)
    _sjencaj(img, v > 0, tuple(int(c * .85) for c in koza), 0.2)
    k = prazno.copy()
    cv2.ellipse(k, (cx, cy - int(s * .15)), (int(s * .9), int(s * 1.08)), 0, 0, 360, 255, -1)
    if duga_kosa:
        cv2.rectangle(k, (cx - int(s * .95), cy), (cx + int(s * .95), cy + int(s * 1.9)), 255, -1)
    _sjencaj(img, k > 0, kosa, 0.4)
    for dx in (-1, 1):
        cv2.ellipse(img, (cx + dx * int(s * .78), cy + int(s * .05)), (int(s * .13), int(s * .22)), 0, 0, 360,
                    tuple(int(c * .9) for c in koza), -1)
    f = prazno.copy()
    cv2.ellipse(f, (cx, cy + int(s * .08)), (int(s * .75), int(s * .95)), 0, 0, 360, 255, -1)
    sisak = prazno.copy()
    cv2.ellipse(sisak, (cx, cy - int(s * .55)), (int(s * .85), int(s * .55)), 0, 180, 360, 255, -1)
    _sjencaj(img, (f > 0) & ~(sisak > 0), koza, 0.3)
    for dx in (-1, 1):
        ex = cx + dx * int(s * .3)
        cv2.ellipse(img, (ex, cy - int(s * .08)), (int(s * .14), int(s * .075)), 0, 0, 360, (245, 245, 245), -1)
        cv2.circle(img, (ex, cy - int(s * .08)), int(s * .065), (50, 40, 30), -1)
        cv2.line(img, (cx + dx * int(s * .15), cy - int(s * .3)), (cx + dx * int(s * .45), cy - int(s * .32)),
                 tuple(int(c * .7) for c in kosa), max(3, int(s * .06)))
    cv2.line(img, (cx, cy - int(s * .02)), (cx - int(s * .08), cy + int(s * .3)), tuple(int(c * .72) for c in koza),
             max(2, int(s * .05)))
    cv2.ellipse(img, (cx, cy + int(s * .55)), (int(s * .24), max(3, int(s * (.04 + .2 * usta)))), 0, 0, 360,
                (60, 50, 140), -1)
    if usta > 0.3:
        cv2.ellipse(img, (cx, cy + int(s * .5)), (int(s * .17), max(1, int(s * .05 * usta))), 0, 0, 360,
                    (235, 235, 235), -1)


def napravi_zvuk(recenice, glas, rad):
    """espeak-ng rečenice → (zvuk, riječi s vremenima po slovima, [(od, do)] rečenica)."""
    komadi, words, govor, t = [], [], [], 0.5
    for n, (txt, pauza) in enumerate(recenice):
        f = rad / f"{glas}_{n}.wav"
        subprocess.run(["espeak-ng", *GLAS[glas], "-w", str(f), txt], check=True)
        y = M4.decode(f)
        y = 0.5 * y / (np.abs(y).max() + 1e-9)
        d = len(y) / SR
        toks = txt.split()
        tot = sum(len(x) for x in toks)
        a0, a1, acc = t + 0.08, t + d - 0.12, 0
        for x in toks:
            s = a0 + (a1 - a0) * acc / tot
            acc += len(x)
            words.append({"w": x, "s": round(s, 3), "e": round(a0 + (a1 - a0) * acc / tot - 0.03, 3), "p": 0.95})
        govor.append((a0, a1))
        komadi.append((t, y))
        t += d + pauza
    total = t + 0.4
    x = np.zeros(int(total * SR))
    for a, y in komadi:
        i = int(a * SR)
        x[i:i + len(y)] += y[:len(x) - i]
    x += np.random.default_rng(2).normal(0, 0.0015, len(x))     # šum sobe
    return x, words, govor


def napravi_snimku(vrsta, recenice, rad, dst):
    x, words, govor = napravi_zvuk(recenice, vrsta, rad)
    wav = rad / f"{vrsta}.wav"
    M4.write_wav(wav, x)
    hop = SR // FPS
    n = len(x) // hop
    env = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1))
    env = env / (np.percentile(env, 95) + 1e-6)
    u_govoru = np.zeros(n + 1, bool)
    for a, b in govor:
        u_govoru[int(a * FPS):int(b * FPS) + 1] = True
    koza, kosa, majica, fx, fy, s, duga = OSOBA[vrsta]
    bg = soba(vrsta)
    trajanje = len(x) / SR
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-i", str(wav), "-t", f"{trajanje:.3f}", "-map", "0:v",
                          "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-g", "60",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(dst)], stdin=subprocess.PIPE)
    rng = np.random.default_rng(len(vrsta))
    sumovi = [rng.integers(-3, 4, bg.shape, dtype=np.int16) for _ in range(6)]
    for k in range(int(trajanje * FPS)):
        t = k / FPS
        img = bg.copy()
        m = min(1.0, 1.4 * float(env[min(k, n - 1)])) if u_govoru[min(k, n)] else 0.0
        sway = 8 * np.sin(2 * np.pi * 0.13 * t)
        nacrtaj_osobu(img, int(fx * W + sway), int(fy * H + abs(sway) / 3), s, koza, kosa, majica, m, duga)
        img = np.clip(img.astype(np.int16) + sumovi[k % 6], 0, 255).astype(np.uint8)
        p.stdin.write(img.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"ffmpeg nije uspio: {vrsta}")
    return words


def napravi_projekt(base, vrsta, recenice, ime_klipa, ime_projekta, stil):
    clips = base / f"klipovi {vrsta}"
    clips.mkdir(parents=True, exist_ok=True)
    rad = base / "tts"
    rad.mkdir(exist_ok=True)
    words = napravi_snimku(vrsta, recenice, rad, clips / ime_klipa)
    proj = base / ime_projekta
    run("prepare.py", clips, "--out", proj)
    save(proj / "transcript.json", {"language": "hr", "model": "mock", "words": words})
    run("analyze.py", proj, check=False)
    run("plan.py", proj, "--stil", stil, "--prepisi")
    return proj


# ------------------------------------------------------------------ Markov reel: efekti po tekstu
def claude_pregled(proj):
    """Ono što bi Claude napravio u efekti_prijedlog.json: pregleda svaki prijedlog po smislu, ispravi oznaku
    (ime + tvrtka), a „I gotovo“ (pad, ✗ zbog gustoće) mu je jači od drugog trzaja na brojci → zamijeni ih."""
    f = proj / "efekti_prijedlog.json"
    pr = load(f)
    lista = pr["prijedlozi"]
    for p in lista:
        if p["tip"] == "zamrzni":
            p["parametri"]["oznaka"] = OZNAKA
    pad = next((p for p in lista if p["tip"] == "pad" and not p["uzmi"]), None)
    trzaji = [p for p in lista if p["tip"] == "trzaj" and p["uzmi"]]
    if pad and len(trzaji) > 1:
        pad["uzmi"], trzaji[-1]["uzmi"] = True, False
    pr["pregledao_claude"] = True
    save(f, pr)
    return [p for p in lista if p["uzmi"]]


def markov_reel(proj, log):
    log["predlozi"] = run("efekti.py", proj, "predlozi").stdout
    uzeti = claude_pregled(proj)
    log["primijeni"] = run("efekti.py", proj, "predlozi", "primijeni").stdout
    log["iza"] = run("efekti.py", proj, "dodaj", "iza", "--na", IZA[0], "--do", "savjeta.", "--tekst", IZA[1]).stdout
    log["popis"] = run("efekti.py", proj, "popis").stdout
    log["render"] = run("render.py", proj).stdout
    log["uzeti"] = len(uzeti)


# ------------------------------------------------------------------ uzorak (tuđi reel) i stil iz njega
def tudji_reel(base, log):
    proj = napravi_projekt(base, "uzorak", UZORAK, "kava.mp4", "tuđi reel kava", MONTAZA_UZORKA["stil"])
    ed = load(proj / "edit.json")
    ed.update({k: v for k, v in MONTAZA_UZORKA.items() if k != "stil"})
    ed["naglasi"] = ["nikad", "svježe"]
    save(proj / "edit.json", ed)
    run("render.py", proj)
    reel = base / "Preuzimanja" / "reel_koji_mi_se_svida.mp4"
    reel.parent.mkdir(exist_ok=True)
    shutil.copy(proj / "reel_v1.mp4", reel)
    stil = SCRIPTS.parent / "styles" / f"{STIL_UZORKA}.json"
    if stil.exists():
        stil.unlink()
    log["uzorak"] = run("uzorak.py", reel, "--ime", STIL_UZORKA, "--naziv", "Kao reel o kavi").stdout
    return reel


def markov_u_stilu_uzorka(proj, reel, log):
    ed = load(proj / "edit.json")
    ed["stil"] = STIL_UZORKA
    save(proj / "edit.json", ed)
    log["render_uzorak"] = run("render.py", proj).stdout
    log["usporedi"] = run("uzorak.py", "usporedi", reel, proj).stdout


# ------------------------------------------------------------------ slaganje demo videa
def ln(kind, text):
    return M4.ln(kind, text)


def linije_iz(ispis, uzorak, najvise=8):
    out = []
    for r in ispis.splitlines():
        r = r.strip()
        if r and re.search(uzorak, r):
            out.append(r)
    return out[:najvise]


def kartice(rad, ime, lista):
    """[(korak, naslov, {tekst, naredba, linije})] → PNG kartice."""
    return M4.snimi([M4.kartica(korak, naslov, top=TOP, **kw) for korak, naslov, kw in lista], rad, SIZE, ime)


def dio_siroki(src, od, do, out):
    """Vodoravni video (usporedba jedan do drugoga) u uspravni okvir demo videa: gore natpis, dolje prazno."""
    d = do - od
    vf = (f"scale={W}:-2,pad={W}:{H}:0:(oh-ih)/2:color=0x11161d,"
          f"fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25")
    ff("-ss", f"{od:.3f}", "-t", f"{d:.3f}", "-i", Path(src).resolve(), "-vf", vf,
       "-af", f"afade=in:d=0.15,afade=out:st={d - 0.25:.3f}:d=0.25", *M4.ENC4, Path(out).resolve())


def efekti_linije(popis):
    """„E1   00:00.87-00:02.30  zamrzni  oznaka „Marko“, zum …" (efekti.py popis) → „E1 0:00,9 zamrzni „Marko“"."""
    out = []
    for r in popis.splitlines():
        m = re.match(r"\s*(E\d+)\s+(\d+):(\d+\.\d+)-\S+\s+(\S+)\s*(.*)", r)
        if m:
            t = int(m.group(2)) * 60 + float(m.group(3))
            natpis = re.search(r"„[^“]+“", m.group(5))
            out.append(ln("plus", e(f"{m.group(1)} {M4.mmss(t).replace('.', ',')} {m.group(4)}"
                                    + (f" {natpis.group(0)}" if natpis else ""))))
    return out[:6]


def demo_efekti(proj, log, rad):
    reel = proj / "reel_v1.mp4"
    gal = proj / "galerija.mp4"
    k = kartice(rad, "k_efekti", [
        ("1 · EFEKTI PO TEKSTU", "Reel „SF klima: čišćenje klime“", dict(
            tekst=["8 rečenica u kameru (glas i osoba su sintetski). Shofe predloži efekte po tekstu, Claude "
                   "pregleda svaki i primijeni ih jednom naredbom."],
            naredba="Montiraj ga i ubaci efekte po tekstu",
            linije=efekti_linije(log["popis"]))),
        ("2 · GALERIJA EFEKATA", "Svi efekti na istom komadu", dict(
            tekst=["Isti komad tvoje snimke ponavlja se; svako ponavljanje dobije jedan efekt, prijelazi su na "
                   "rezovima. Gore piše broj i ime.",
                   "Zumovi, zamrzni, film/retro, zvuk, 11 prijelaza, 10 HTML predložaka, tekst iza osobe, "
                   "nova pozadina i klon."],
            naredba="Pokaži sve efekte")),
    ])
    plan = [("k", k[0], 7.0), ("v", reel, 0.0, dur(reel)), ("k", k[1], 5.0), ("v", gal, 0.0, dur(gal))]
    M4.slozi(plan, DEMO / "M5_efekti.mp4", rad, SIZE)
    shutil.copy(proj / "galerija.png", DEMO / "M5_galerija.png")


def demo_stilovi(proj, log, rad):
    sti, mon = proj / "stilovi.mp4", proj / "montaza.mp4"
    k = kartice(rad, "k_stilovi", [
        ("3 · STILOVI TITLOVA", "12 stilova, isti komad", dict(
            tekst=["Titlovi zaobilaze lice (idu ispod brade ako bi prekrili usta).",
                   "Odgovori brojem: „uzmi 7“."], naredba="Pokaži sve stilove")),
        ("4 · STILOVI MONTAŽE", "Što radi „kamera“", dict(
            tekst=["Isti dulji komad u 7 stilova montaže: zum na naglašenoj riječi, polagani zum kroz rečenicu, "
                   "izmjena kadra kao dvije kamere, energični ritam…"],
            naredba="Pokaži stilove montaže")),
    ])
    plan = [("k", k[0], 4.5), ("v", sti, 0.0, dur(sti)), ("k", k[1], 4.5), ("v", mon, 0.0, dur(mon))]
    M4.slozi(plan, DEMO / "M5_stilovi.mp4", rad, SIZE)


def demo_uzorak(proj, reel, log, rad):
    usp = proj / f"{last_reel(proj).stem}_usporedba"
    v_usp = usp / "usporedba.mp4"
    nov = last_reel(proj)
    mjereno = [ln("i", e(r)) for r in linije_iz(log["uzorak"], r"^(Ritam|Vlastita montaža|Boja|Titlovi)\b", 4)]
    slicnost = linije_iz(log["usporedi"], r"^(Sličnost|Montaža):", 2)
    k = kartice(rad, "k_uzorak", [
        ("5 · STIL IZ UZORKA", "Reel koji ti se sviđa", dict(
            tekst=["Tuđi reel s neon titlovima, energičnom montažom i filmskom bojom. Skineš ga i daš Shofeu."],
            naredba="Napravi mi stil kao ovaj reel")),
        ("6 · IZMJERENO", "Shofe izmjeri uzorak", dict(linije=mjereno or [ln("i", "stil napravljen")],
                                                       tekst=["Novi stil: <b>Kao reel o kavi</b>"])),
        ("7 · TVOJ REEL U TOM STILU", "Isti Markov reel, novi stil", dict(
            tekst=["Titlovi, sjaj, zumovi, ritam rezova i boja slike iz uzorka (boja se mjeri na tvojoj snimci)."],
            naredba="Montiraj moj reel u tom stilu")),
        ("8 · JEDAN DO DRUGOGA", "Usporedba s uzorkom", dict(
            tekst=[e(s) for s in slicnost] or ["Lijevo uzorak, desno tvoj video."],
            naredba="Usporedi s uzorkom")),
    ])
    plan = [("k", k[0], 4.5), ("v", reel, 0.0, min(9.0, dur(reel))), ("k", k[1], 6.0),
            ("k", k[2], 4.0), ("v", nov, 0.0, min(14.0, dur(nov))), ("k", k[3], 4.5),
            ("f", lambda out: dio_siroki(v_usp, 0.0, min(12.0, dur(v_usp)), out))]
    M4.slozi(plan, DEMO / "M5_uzorak.mp4", rad, SIZE)
    shutil.copy(usp / "usporedba.png", DEMO / "M5_usporedba.png")


def last_reel(proj):
    rr = [p for p in proj.glob("reel_v*.mp4") if re.fullmatch(r"reel_v\d+", p.stem)]
    return max(rr, key=lambda p: int(p.stem[6:]))


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radna", type=Path, default=None, help="radna mapa (ostaje nakon kraja)")
    ap.add_argument("--samo-demo", action="store_true", help="radna mapa već ima projekte: samo složi demo")
    a = ap.parse_args()
    if not shutil.which("espeak-ng"):
        sys.exit("Treba espeak-ng (sintetski govor): apt install espeak-ng")
    DEMO.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shofe demo m5 ") as tmp:
        base = a.radna or Path(tmp)
        stanje = base / "stanje.json"
        import common
        os.environ.setdefault("SHOFE_HYPERFRAMES", str(common.data_dir() / "hyperframes"))   # ne instaliraj ponovo
        os.environ["SHOFE_PODACI"] = str(base / "podaci")      # rječnik i ostali podaci demo projekta
        try:
            if a.samo_demo and stanje.exists():
                s = load(stanje)
                proj, reel, log = Path(s["proj"]), Path(s["reel"]), s["log"]
            else:
                if a.radna:
                    shutil.rmtree(base, ignore_errors=True)
                base.mkdir(parents=True, exist_ok=True)
                log = {}
                proj = napravi_projekt(base, "marko", MARKO, "IMG_4471.MOV.mp4", "SF klima čišćenje", "suncani")
                markov_reel(proj, log)
                log["galerija"] = run("efekti.py", proj, "galerija").stdout
                log["stilovi"] = run("stilovi.py", proj, "galerija").stdout
                log["montaza"] = run("stilovi.py", proj, "montaza").stdout
                reel = tudji_reel(base, log)
                markov_u_stilu_uzorka(proj, reel, log)
                save(stanje, {"proj": str(proj), "reel": str(reel), "log": log})
            rad = base / "demo_rad"
            shutil.rmtree(rad, ignore_errors=True)
            rad.mkdir()
            for f in DEMO.glob("M4_*"):        # stari demo ostaje u povijesti (link u demo/README.md)
                f.unlink()
            demo_efekti(proj, log, rad)
            demo_stilovi(proj, log, rad)
            demo_uzorak(proj, reel, log, rad)
        finally:
            if not a.radna:
                (SCRIPTS.parent / "styles" / f"{STIL_UZORKA}.json").unlink(missing_ok=True)
    print("Gotovo →", DEMO)


if __name__ == "__main__":
    main()
