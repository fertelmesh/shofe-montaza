"""Demo za pregled M12 / M11 (isječci i titl na PRAVOM govoru) → demo/ (video ≤ 8 MB, slika).

Dva koraka, jer pravi govor (VoxPopuli hr CC0, FLEURS hr CC BY 4.0) treba internet, a agentovo okruženje ga nema:

  python tests/make_demo_m12.py govor RAD --voxpopuli voxpopuli_izvor --reel reel/reel1      (CI, demo_m12.yml)
      a) ista snimka od 25 cijelih govora zastupnika kao u M12.1 (make_govori.py, 25 min, sjeme 5); provjeri da je
         ista kao u `tests/fixtures/isjecci/paket_g1.json.gz` (trajanje, govori) → zvuk samo oko isječaka ISJECCI
         (± RUB s) kao Opus;
      b) reel1 iz mjernog skupa titla #143 (make_pokusaji.py reel, isti scenarij kao citaci.yml); provjeri da su
         rečenice iste kao u `skup_pokusaji143.json` → zvuk cijelog reela kao Opus.
      → RAD/paket.json.gz; CI ga ispiše u log (base64 između oznaka), jer se artefakti odavde ne mogu skinuti.
  python tests/make_demo_m12.py paket LOG PAKET                    izvuče paket iz loga CI-ja
  python tests/make_demo_m12.py video PAKET [--ispravci JSON] [--radna MAPA]   (lokalno, bez interneta)
      Isječci: snimka od tri dijela oko isječaka (zvuk iz paketa, slika je zamjena — VoxPopuli nema sliku) →
      prepare.py (9:16) → transkript iz paketa_g1 (Parakeet kroz pravi transcribe.py, M12.1a) → pravi plan.py →
      Claudeovi ispravci teksta (korak 7, --ispravci) → isjecci.json s granicama, ocjenom, razlogom, naslovom i
      hookom koje je zasebni Claude dao u M12.1c (ocjene_m12c_opus1) → pravi `isjecci.py render`.
      Titl: reel1 — zadržani odsječci kako ih je plan.py ostavio, titl prije Claudea (whisper) i poslije (prvi
      prolaz M11.1h + drugo čitanje M11.1i, Opus), Claudeovi ispravci zeleno.

Što nastaje:
  demo/M12_isjecci.mp4   kartica (ocjena + razlog) i gotov 9:16 isječak, za tri najbolje ocijenjena; zatim titl reela
  demo/M12_titl.png      cijeli titl reela1: što je whisper napisao → što je Claude ispravio
"""
import argparse
import base64
import gzip
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FONTS = ROOT / "shofe-montaza" / "fonts"
FIX_ISJ = TESTS / "fixtures" / "isjecci"
FIX_ISP = TESTS / "fixtures" / "ispravak"
DEMO = ROOT / "demo"
sys.path.insert(0, str(TESTS))

PAKET_G1 = FIX_ISJ / "paket_g1.json.gz"
OCJENE = FIX_ISJ / "ocjene_m12c_opus1.json"
# korak 7 (ispravak teksta) na projektu isječaka: zasebni Claude (Opus 5.5) koji je vidio samo upute koraka 7 iz
# SKILL.md i transcript.txt projekta, bez reference (kao mjerenje_ispravka.py zadatak)
ISPRAVCI_ISJECAKA = FIX_ISJ / "ispravci_demo_m12.json"
SKUP = FIX_ISP / "skup_pokusaji143.json"
ISPRAVCI_TITLA = (FIX_ISP / "ispravci_m11h_opus.json", FIX_ISP / "drugo_m11i_opus.json")
REEL = "reel_reel1"
ISJECCI = ("K4", "K3", "K9")    # ocjene_m12c_opus1: K4 9, K3 8, K9 7 (kratak); K1 (8) počinje „ovog izvješća"
RUB = 2.0                       # s zvuka prije i poslije isječka
MINUTA, SJEME = 25.0, 5          # isto kao isjecci.yml na PR-u #153
PAKET_OD, PAKET_DO = "=== PAKET POCETAK ===", "=== PAKET KRAJ ==="


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def paket_g1():
    return json.loads(gzip.decompress(PAKET_G1.read_bytes()).decode("utf-8"))


def g1_iz_paketa(pk=None):
    """→ (referenca, riječi [{w, s, e, p}], analiza) snimke g1 iz paketa M12.1a."""
    r = (pk or paket_g1())["g1"]
    return r["referenca"], [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in r["words"]], r.get("analiza") or {}


def odabrani_isjecci(ocjene=OCJENE, ids=ISJECCI):
    po_id = {c["id"]: c for c in load(ocjene)["isjecci"]}
    return [po_id[i] for i in ids]


def prozori(isjecci, trajanje, rub=RUB):
    """[(id, od, do)] — dio snimke oko svakog isječka (s izrezima unutar njega)."""
    return [(c["id"], round(max(0.0, c["od"] - rub), 3), round(min(trajanje, c["do"] + rub), 3)) for c in isjecci]


def ista_snimka(ref, ref_paketa):
    """Snimka iz make_govori.py mora biti ista kao u M12.1a, inače vremena transkripta ne vrijede."""
    if abs(ref["trajanje"] - ref_paketa["trajanje"]) > 0.01:
        raise SystemExit(f"druga snimka: {ref['trajanje']} s, u paketu {ref_paketa['trajanje']} s")
    a = [(g["id"], g["s"], g["e"]) for g in ref["govori"]]
    b = [(g["id"], g["s"], g["e"]) for g in ref_paketa["govori"]]
    if a != b:
        raise SystemExit("drugi govori nego u paketu M12.1a")


def citaj_wav(p):
    with wave.open(str(p), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return x, sr


def u_ogg(wav_ili_niz, out, sr=None, bitrate="40k"):
    if isinstance(wav_ili_niz, (str, Path)):
        src = ["-i", str(wav_ili_niz)]
        ulaz = None
    else:
        src = ["-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-"]
        ulaz = np.asarray(wav_ili_niz, np.int16).tobytes()
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-c:a", "libopus", "-b:a", bitrate, str(out)],
                   input=ulaz, check=True)
    return base64.b64encode(Path(out).read_bytes()).decode("ascii")


# ============================================================================ 1) govor (CI)
def govor(rad, voxpopuli=None, reel=None, napravi=None):
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref_pk = g1_iz_paketa()[0]
    if napravi is None:
        import make_govori
        napravi = make_govori.napravi
    ref = napravi(rad / "g1", MINUTA, voxpopuli, sjeme=SJEME)
    ista_snimka(ref, ref_pk)
    x, sr = citaj_wav(rad / "g1" / "govor.wav")
    isj = []
    for cid, od, do in prozori(odabrani_isjecci(), ref["trajanje"]):
        dio = x[int(od * sr):int(do * sr)]
        isj.append({"id": cid, "od": od, "do": do, "ogg": u_ogg(dio, rad / f"{cid}.ogg", sr)})
        print(f"{cid}: {od:.1f}–{do:.1f} s", flush=True)
    paket = {"isjecci": isj}
    if reel:
        import mjerenje_citaca as mc
        rref = load(Path(reel) / "referenca.json")
        mc.provjeri_skup(rref, load(SKUP)[REEL])
        paket["reel"] = {"ime": REEL, "ogg": u_ogg(Path(reel) / "govor.wav", rad / "reel.ogg"),
                         "trajanje": round(_trajanje_wav(Path(reel) / "govor.wav"), 3)}
        print(f"{REEL}: {paket['reel']['trajanje']:.1f} s", flush=True)
    out = rad / "paket.json.gz"
    out.write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    print(f"paket: {out.stat().st_size / 1e3:.0f} kB → {out}", flush=True)
    return paket


def _trajanje_wav(p):
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / w.getframerate()


def paket_iz_loga(log, izlaz):
    """Log posla (gh api …/jobs/N/logs) → paket.json.gz."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(PAKET_OD)
    j = tekst.find(PAKET_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema paketa")
    redci = tekst[i + len(PAKET_OD):j].splitlines()
    b64 = "".join(re.sub(r"^\S+Z\s", "", r).strip() for r in redci if r.strip())
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", b64))
    Path(izlaz).write_bytes(base64.b64decode(b64))
    return izlaz


# ============================================================================ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("govor")
    g.add_argument("rad")
    g.add_argument("--voxpopuli", default=None)
    g.add_argument("--reel", default=None, help="mapa reel1 iz make_pokusaji.py (isti scenarij kao citaci.yml)")
    p = sub.add_parser("paket")
    p.add_argument("log")
    p.add_argument("izlaz")
    v = sub.add_parser("video")
    v.add_argument("paket")
    v.add_argument("--ispravci", default=str(ISPRAVCI_ISJECAKA), help="korak 7 za projekt isječaka (prazno = bez)")
    v.add_argument("--radna", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "govor":
        govor(a.rad, a.voxpopuli, a.reel)
    elif a.cmd == "paket":
        paket_iz_loga(a.log, a.izlaz)
    else:
        video(a.paket, a.ispravci, a.radna)
    return 0


# ============================================================================ 2) video (lokalno)
W, H = 720, 1280
MAX_MB = 8.0
ENC = ["-c:v", "libx264", "-crf", "28", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]


def _m10():
    import make_demo_m10 as M10   # ff, dur, run, kartice, slaganje (isti izgled kao pregled M10)
    return M10


def mmss(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def napravi_klipove(paket, base):
    """klipovi/N_Kx.mp4: 1080×1920, zvuk iz paketa, valni oblik i vrijeme izvorne snimke (slika je zamjena)."""
    M10 = _m10()
    klipovi, rad = base / "klipovi", base / "klip_rad"
    klipovi.mkdir(parents=True)
    rad.mkdir()
    import shutil
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    out = []
    for n, d in enumerate(paket["isjecci"], 1):
        ogg = rad / f"{d['id']}.ogg"
        ogg.write_bytes(base64.b64decode(d["ogg"]))
        t = d["do"] - d["od"]
        fc = (f"gradients=s=1080x1920:r=30:d={t:.3f}:speed=0.008:c0=0x14213d:c1=0x3d5a80[bg];"
              "[1:a]aformat=channel_layouts=mono,showwaves=s=900x260:mode=cline:rate=30:scale=cbrt:colors=0xf4a259,"
              "format=rgba,colorchannelmixer=aa=0.85[wv];"
              "[bg][wv]overlay=(W-w)/2:H*0.40,"
              "drawtext=fontfile=f.ttf:text='EUROPSKI PARLAMENT':x=(w-tw)/2:y=h*0.31:fontsize=50:"
              "fontcolor=white@0.75,"
              f"drawtext=fontfile=f.ttf:text='izvorna snimka %{{pts\\:hms\\:{d['od']:.2f}}}':x=(w-tw)/2:"
              "y=h*0.56:fontsize=40:fontcolor=white@0.8,"
              "drawtext=fontfile=f.ttf:text='zvuk VoxPopuli (CC0) - slika je zamjena':x=(w-tw)/2:y=h*0.60:"
              "fontsize=32:fontcolor=white@0.55[v]")
        dst = (klipovi / f"{n}_{d['id']}.mp4").resolve()
        M10.ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-i", ogg.name, "-filter_complex", fc,
               "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-t", f"{t:.3f}", dst,
               cwd=rad)
        out.append(dst)
    return klipovi


def rijeci_prozora(words, od, do, pomak):
    """Riječi snimke g1 unutar [od, do], pomaknute u vrijeme projekta."""
    return [dict(w, s=round(w["s"] + pomak, 3), e=round(w["e"] + pomak, 3)) for w in words
            if w["s"] >= od - 1e-6 and w["e"] <= do + 1e-6]


def primijeni_ispravke(edit, ispravci):
    """Claudeov korak 7: {id odsječka: novi tekst} → `tekst` odsječaka u edit.json. → broj promijenjenih."""
    n = 0
    for s in edit.get("odsjecci") or []:
        t = ispravci.get(str(s.get("id")))
        if t is not None and t != s.get("tekst"):
            s["tekst"] = t
            n += 1
    return n


def isjecci_json(odabrani, pomaci, min_s=20.0, max_s=60.0):
    """isjecci.json s Claudeovim granicama, ocjenom, razlogom, naslovom i hookom (M12.1c), odobreni."""
    out = []
    for c in odabrani:
        p = pomaci[c["id"]]
        x = {"id": c["id"], "od": round(c["od"] + p, 3), "do": round(c["do"] + p, 3), "izvor": "shofe",
             "status": "odobren"}
        for k in ("ocjena", "razlog", "naslov", "hook"):
            x[k] = c[k]
        if c.get("izrezi"):
            x["izrezi"] = [[round(a + p, 3), round(b + p, 3)] for a, b in c["izrezi"]]
        out.append(x)
    return {"shofe": "demo", "postavke": {"min_s": min_s, "max_s": max_s}, "isjecci": out}


def projekt_isjecaka(paket, base, ispravci=None):
    M10 = _m10()
    proj = base / "Govori zastupnika"
    if (proj / "isjecci.json").exists():   # --radna od prije: render je gotov, samo slaganje dema
        data = load(proj / "isjecci.json")
        if all((c.get("render") or {}).get("datoteka") for c in data["isjecci"]):
            return proj, {c["id"]: c for c in data["isjecci"]}
    klipovi = napravi_klipove(paket, base)
    proj = base / "Govori zastupnika"
    M10.run("prepare.py", klipovi, "--out", proj)
    pj = load(proj / "project.json")
    _, words, _ = g1_iz_paketa()
    nove, pomaci = [], {}
    for d, cl in zip(paket["isjecci"], pj["clips"]):
        pomaci[d["id"]] = round(cl["start"] - d["od"], 3)
        nove += rijeci_prozora(words, d["od"], d["do"], pomaci[d["id"]])
    save(proj / "transcript.json", {"language": "hr", "words": nove, "obrada": {"motor": "parakeet"}})
    M10.run("plan.py", proj, "--stil", "podcast", "--prepisi")
    if ispravci:
        edit = load(proj / "edit.json")
        n = primijeni_ispravke(edit, load(ispravci))
        save(proj / "edit.json", edit)
        print(f"Claudeovi ispravci teksta: {n} odsječaka", flush=True)
    odabrani = odabrani_isjecci()
    save(proj / "isjecci.json", isjecci_json(odabrani, pomaci))
    r = M10.run("isjecci.py", proj, "provjeri", check=False)
    print(r.stdout[-1500:], flush=True)
    r = M10.run("isjecci.py", proj, "render", ",".join(c["id"] for c in odabrani), check=False)
    if r.returncode:
        sys.exit(f"render isječaka pao:\n{r.stdout}\n{r.stderr}")
    data = load(proj / "isjecci.json")
    return proj, {c["id"]: c for c in data["isjecci"]}


# ---------------------------------------------------------------- titl reela (M11)
def _norm(t):
    return re.sub(r"[^\wčćđšž]", "", t.lower())


def razlike(prije, poslije):
    """Riječi → (prije: [(riječ, promijenjena)], poslije: [(riječ, nova)]) po difflibu na normaliziranim riječima
    (samo interpunkcija ili veliko slovo nije promjena)."""
    import difflib
    a, b = prije.split(), poslije.split()
    sm = difflib.SequenceMatcher(None, [_norm(x) for x in a], [_norm(x) for x in b], autojunk=False)
    pa, pb = [(x, False) for x in a], [(x, False) for x in b]
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal":
            for i in range(i1, i2):
                pa[i] = (a[i], True)
            for j in range(j1, j2):
                pb[j] = (b[j], True)
    return pa, pb


def ispravci_titla():
    prvi, drugi = (load(p).get(REEL, {}) for p in ISPRAVCI_TITLA)
    return {**{str(k): v for k, v in prvi.items()}, **{str(k): v for k, v in drugi.items()}}


def odsjecci_titla():
    """[{id, od, do, prije, poslije}] zadržanih odsječaka reela1: whisper → Claude (M11.1h + M11.1i, Opus)."""
    isp = ispravci_titla()
    return [{"id": o["id"], "od": o["od"], "do": o["do"], "prije": o["tekst"],
             "poslije": isp.get(str(o["id"]), o["tekst"])} for o in load(SKUP)[REEL]["odsjecci"]]


def ocjena_titla():
    """Pogreške titla reela1 prema tekstu čitača, prije i poslije Claudea (kao mjerenje_ispravka.py)."""
    import mjerenje_ispravka as mi
    r = load(SKUP)[REEL]
    prije, poslije = mi.ocijeni_reel(r), mi.ocijeni_reel(r, ispravci_titla())
    return {"minuta": r["minuta"], "prije": prije["pogresaka"], "poslije": poslije["pogresaka"],
            "prije_jed": prije["jednakovrijedno"], "poslije_jed": poslije["jednakovrijedno"],
            "rijeci": prije["rijeci"]}


def ass_vrijeme(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _ass_esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def titl_ass(segmenti, out):
    """ASS: gore mali sivi redak „whisper" (promijenjeno crveno, precrtano), dolje titl nakon Claudea
    (ispravljeno zeleno)."""
    zag = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           "Style: Glavni,Montserrat ExtraBold,46,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,"
           "1,3,0,8,50,50,720,1\n"
           "Style: Whisper,Montserrat SemiBold,31,&H00C8C0B8,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,"
           "1,2,0,8,60,60,470,1\n"
           "Style: Oznaka,Montserrat ExtraBold,24,&H0059A2F4,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,"
           "1,0,0,8,60,60,425,1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for s in segmenti:
        a, b = ass_vrijeme(s["t0"]), ass_vrijeme(s["t1"])
        pa, pb = razlike(s["prije"], s["poslije"])
        gore = " ".join(r"{\c&H5D5DE0&\s1}" + _ass_esc(x) + r"{\s0\c&HC8C0B8&}" if ch else _ass_esc(x)
                        for x, ch in pa)
        dolje = " ".join(r"{\c&H7AAF4C&}" + _ass_esc(x) + r"{\c&HFFFFFF&}" if ch else _ass_esc(x)
                         for x, ch in pb)
        ev.append(f"Dialogue: 0,{a},{b},Oznaka,,0,0,0,,WHISPER JE NAPISAO")
        ev.append(f"Dialogue: 0,{a},{b},Oznaka,,0,0,670,,TITL")
        ev.append(f"Dialogue: 0,{a},{b},Whisper,,0,0,0,,{gore}")
        ev.append(f"Dialogue: 0,{a},{b},Glavni,,0,0,0,,{dolje}")
    Path(out).write_text(zag + "\n".join(ev) + "\n", encoding="utf-8")


def zvuk_titla(paket, rad):
    """Zadržani odsječci reela1 jedan za drugim (kao montaža) → (wav, [segment s t0/t1 u novom zvuku])."""
    M10 = _m10()
    ogg = rad / "reel.ogg"
    ogg.write_bytes(base64.b64decode(paket["reel"]["ogg"]))
    wav = rad / "reel.wav"
    M10.ff("-i", ogg, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", wav)
    x, sr = citaj_wav(wav)
    dijelovi, segs, t = [], [], 0.0
    for s in odsjecci_titla():
        d = x[int(s["od"] * sr):int(s["do"] * sr)]
        segs.append({**s, "t0": round(t, 3), "t1": round(t + len(d) / sr, 3)})
        dijelovi.append(d)
        t += len(d) / sr
    out = rad / "titl.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.concatenate(dijelovi).astype(np.int16).tobytes())
    return out, segs


def demo_titl(paket, rad):
    """demo/M11_titl.mp4: zadržani dio reela1 s titlom nakon Claudea, gore što je whisper napisao."""
    import shutil
    M10 = _m10()
    rad.mkdir(parents=True, exist_ok=True)
    wav, segs = zvuk_titla(paket, rad)
    (rad / "fonts").mkdir(exist_ok=True)
    for f in ("Montserrat-ExtraBold.ttf", "Montserrat-SemiBold.ttf"):
        shutil.copy(FONTS / f, rad / "fonts" / f)
    titl_ass(segs, rad / "titl.ass")
    t = segs[-1]["t1"]
    vf = ("drawtext=fontfile=fonts/Montserrat-ExtraBold.ttf:text='TITL NAKON CLAUDEA':x=(w-tw)/2:y=110:"
          "fontsize=40:fontcolor=white,"
          "drawtext=fontfile=fonts/Montserrat-SemiBold.ttf:text='reel 1 iz mjernog skupa - pravi govor (FLEURS)':"
          "x=(w-tw)/2:y=170:fontsize=24:fontcolor=white@0.6,"
          "drawtext=fontfile=fonts/Montserrat-SemiBold.ttf:text='zeleno = Claude ispravio':x=(w-tw)/2:y=1170:"
          "fontsize=24:fontcolor=0x4caf7a,"
          "subtitles=titl.ass:fontsdir=fonts")
    tijelo = rad / "titl_tijelo.mp4"
    M10.ff("-f", "lavfi", "-i", f"color=c=0x11161d:s={W}x{H}:r=30:d={t:.3f}", "-i", wav.name, "-vf", vf,
           "-map", "0:v", "-map", "1:a", "-shortest", *ENC, tijelo.name, cwd=rad)
    oc = ocjena_titla()
    k = M10.snimi_kartice([kartica_titla(oc, len(segs), t)], rad)
    uvod = rad / "titl_uvod.mp4"
    M10.dio_kartica(k[0], 7, uvod)
    out = DEMO / "M11_titl.mp4"
    M10.spoji([uvod, tijelo], out, rad)
    return out, oc


# ---------------------------------------------------------------- kartice
def _e(s):
    import html
    return html.escape(str(s))


def kartica_uvod():
    return ('<div class="top">PREGLED M12 · ISJEČCI NA PRAVOM GOVORU</div><div class="korak">ŠTO GLEDAŠ</div>'
            "<h1>Tri isječka koja je Claude sam odabrao</h1>"
            "<p>Snimka: 25 min cijelih govora 9 zastupnika u Europskom parlamentu (VoxPopuli, CC0). "
            "To su suhi politički govori, ne tvoj podcast — zato je ovo stroži test ukusa.</p>"
            "<p>Shofe je predložio 10 isječaka, zaseban Claude (Opus) ih je ocijenio kao kod tebe. "
            "Ovo su tri s najvišom ocjenom: rez, titl, hook i stil su pravi Shofeov render.</p>"
            '<p class="x">Slika je zamjena: snimka je samo zvuk, pa nema lica ni kadriranja.</p>')


def kartica_isjecka(n, c, trajanje):
    return (f'<div class="top">PREGLED M12 · ISJEČAK {n} / 3</div>'
            f'<div class="korak">{_e(c["id"])} · CLAUDE: {c["ocjena"]} / 10</div>'
            f"<h1>{_e(c['naslov'])}</h1>"
            f'<div><div class="tko">ZAŠTO (CLAUDE)</div><p>{_e(c["razlog"])}</p></div>'
            f'<div><div class="tko">HOOK</div><div class="bubble" style="align-self:flex-start">'
            f'{_e(c["hook"])}</div></div>'
            f'<div class="dno"><div class="ver">Bi li ovo objavio?</div>'
            f'<div class="dur"><small>trajanje</small>{_e(mmss(trajanje))}</div></div>')


def kartica_titla(oc, n_seg, t):
    return ('<div class="top">PREGLED M11 · TITL NAKON CLAUDEA</div><div class="korak">ŠTO GLEDAŠ</div>'
            "<h1>Titl reela kakav izlazi iz Shofea</h1>"
            f"<p>{mmss(t)} pravog govora (FLEURS, CC BY 4.0) nakon automatske montaže. Gore sitno: što je "
            "whisper napisao (crveno = Claude promijenio). Dolje: titl nakon Claudeova ispravka (zeleno).</p>"
            '<div class="big">'
            f'<div><b>{oc["prije_jed"]}</b><span>riječi drukčije od teksta prije Claudea</span></div>'
            f'<div><b>{oc["poslije_jed"]}</b><span>poslije (cilj: ≤ 2 na reelu)</span></div></div>'
            "<p>Dio preostalih su čitačeve riječi (rekao je drukčije od teksta). "
            "Javi koju riječ u titlu bi ti ispravio.</p>")


def kartica_kraj(rez):
    return ('<div class="top">PREGLED M12 · REZULTAT MJERENJA</div><div class="korak">ISJEČCI</div>'
            "<h1>Što kaže mjerenje</h1>"
            '<div class="big">'
            '<div><b>9–10</b><span>od 10 prijedloga po pravilima (cijela misao, bez pozdrava)</span></div>'
            f'<div><b>{_e(rez)}</b><span>od 10 i Claude bi ih objavio (ocjena ≥ 7)</span></div></div>'
            "<p>Cilj iz specifikacije: od 10 prijedloga barem 5 bi ti objavio bez izmjena. "
            "To može reći samo tvoje oko — i na tvom podcastu, ne na govorima zastupnika.</p>"
            "<p>Javi u issueu: koje od ova tri bi objavio, i zašto ne ostale.</p>")


def video_isjecka(proj, c):
    return Path(proj) / c["render"]["datoteka"]


def demo_isjecci(proj, gotovi, rad, rez="3–6"):
    M10 = _m10()
    odabrani = odabrani_isjecci()
    kart = [kartica_uvod()]
    for n, c in enumerate(odabrani, 1):
        kart.append(kartica_isjecka(n, c, M10.dur(video_isjecka(proj, gotovi[c["id"]]))))
    kart.append(kartica_kraj(rez))
    png = M10.snimi_kartice(kart, rad)
    dijelovi = []
    for i, p in enumerate(png):
        d = rad / f"k{i}.mp4"
        M10.dio_kartica(p, 6 if i in (0, len(png) - 1) else 5, d)
        dijelovi.append(d)
    out_dij = [dijelovi[0]]
    for n, c in enumerate(odabrani, 1):
        v = video_isjecka(proj, gotovi[c["id"]])
        d = rad / f"v{n}.mp4"
        M10.dio_video(v, 0.0, M10.dur(v), d)
        out_dij += [dijelovi[n], d]
    out_dij.append(dijelovi[-1])
    out = DEMO / "M12_isjecci.mp4"
    M10.spoji(out_dij, out, rad)
    return out


def slika_titla(rad):
    """demo/M11_titl.png: cijeli titl reela1 — whisper → Claude, po odsječcima."""
    M10 = _m10()
    redci = []
    for s in odsjecci_titla():
        pa, pb = razlike(s["prije"], s["poslije"])
        if not any(ch for _, ch in pb) and not any(ch for _, ch in pa):
            redci.append(f'<tr><td class="n">#{s["id"]}</td><td colspan="2">{_e(s["poslije"])}</td></tr>')
            continue
        a = " ".join(f'<del>{_e(x)}</del>' if ch else _e(x) for x, ch in pa)
        b = " ".join(f'<ins>{_e(x)}</ins>' if ch else _e(x) for x, ch in pb)
        redci.append(f'<tr><td class="n">#{s["id"]}</td><td class="a">{a}</td><td class="b">{b}</td></tr>')
    css = ("table{border-collapse:collapse;font-size:21px;line-height:1.35}td{padding:9px 12px;"
           "border-bottom:1px solid #26303b;vertical-align:top}td.n{color:#7f8c99;font-weight:800;width:56px}"
           "td.a{color:#9aa7b4;width:48%}del{color:#e07a5f}ins{color:#4caf7a;text-decoration:none;font-weight:800}"
           "body{height:auto!important}")
    body = ('<div class="top">PREGLED M11 · CIJELI TITL REELA 1</div>'
            "<h1 style='font-size:40px'>Whisper → nakon Claudea (zeleno ispravljeno)</h1>"
            "<table><tr><td></td><td class='n' style='width:auto'>WHISPER</td><td class='n' style='width:auto'>"
            "TITL</td></tr>" + "".join(redci) + "</table>")
    png = M10.snimi_kartice([body], rad, size=(1400, 900), extra_css=css, full=True)[0]
    out = DEMO / "M11_titl.png"
    import shutil
    shutil.copy(png, out)
    return out


def provjeri_velicinu(p):
    mb = Path(p).stat().st_size / 1e6
    if mb > MAX_MB:
        raise SystemExit(f"{p.name}: {mb:.1f} MB > {MAX_MB} MB")
    return mb


def video(paket_put, ispravci=None, radna=None, rez="3–6"):
    import tempfile
    paket = json.loads(gzip.decompress(Path(paket_put).read_bytes()).decode("utf-8"))
    base = Path(radna) if radna else Path(tempfile.mkdtemp(prefix="demo_m12_"))
    base.mkdir(parents=True, exist_ok=True)
    DEMO.mkdir(exist_ok=True)
    proj, gotovi = projekt_isjecaka(paket, base, ispravci)
    (base / "kartice").mkdir(exist_ok=True)
    v1 = demo_isjecci(proj, gotovi, base / "kartice", rez)
    v2, oc = demo_titl(paket, base / "titl")
    png = slika_titla(base / "titl")
    for p in (v1, v2):
        print(f"{p.name}: {provjeri_velicinu(p):.1f} MB, {_m10().dur(p):.0f} s")
    print(f"{png.name}; titl reela1: {oc}")
    return v1, v2, png


if __name__ == "__main__":
    sys.exit(main())
