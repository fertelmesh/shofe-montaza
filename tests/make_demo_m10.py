"""Demo za pregled prekretnice M10 (montaža po naredbi na PRAVOM govoru) → demo/ (video ≤ 8 MB, slika).

Dva koraka, jer pravi govor (FLEURS hr, CC BY 4.0) i whisper trebaju internet, a agentovo okruženje ga nema:

  python tests/make_demo_m10.py govor RAD [--izvor fleurs_izvor]     (CI, demo_m10.yml)
      kratki reel (~1,5 min) od pravih hrvatskih rečenica s ponovljenim početcima, dva početka i cijelom
      rečenicom dvaput, većinom BEZ stanke prije ponovnog početka; pravi transcribe.py (zadano, whisper turbo)
      → RAD/paket.json.gz: zvuk (Opus), referenca (gdje su pokušaji), transcript.json. CI ga ispiše u log
      (base64 između oznaka) jer se artefakti odavde ne mogu skinuti.
  python tests/make_demo_m10.py video PAKET [--radna MAPA]            (lokalno, bez interneta)
      klip (zvuk iz paketa, na slici vremenski kod izvorne snimke) → prepare.py → transkript iz paketa →
      pravi plan.py → render.py → naredbe po sadržaju kroz pravi uredi.py → render.py; slaže
      demo/M10_pokusaji.mp4 i demo/M10_transkript.png.
  python tests/make_demo_m10.py paket LOG PAKET                        izvuče paket iz loga CI-ja

Što nastaje:
  demo/M10_pokusaji.mp4    sirova snimka s oznakama „pokušaj / ponovni početak" (iz reference, ne iz Shofea) →
                           automatski plan (v1) → „makni rečenicu o …" (v2) → „zadrži samo dio od … do …" (v3)
  demo/M10_transkript.png  ono što Claude vidi: transcript.txt s odsječcima koje je plan.py izbacio
"""
import argparse
import base64
import gzip
import html
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FONTS = ROOT / "shofe-montaza" / "fonts"
DEMO = ROOT / "demo"
sys.path.insert(0, str(TESTS))

import make_fleurs_govor as fg  # noqa: E402
import make_pokusaji as mp  # noqa: E402

SR = fg.SR
SJEME = 10
# Scenarij reela: (vrsta, stanke prije ponovnog početka u s). Većina ponovnih početaka bez stanke (≤ 0,3 s) —
# najteži slučaj: pokušaj i ponovni početak su u istom odsječku, pa ih Shofe mora razdvojiti po riječima.
SCENARIJ = [
    ("cisto", []),
    ("pocetak", [0.2]),
    ("cisto", []),
    ("dva_pocetka", [0.25, 0.15]),
    ("cisto", []),
    ("dvaput", [0.7]),
    ("pocetak", [0.15]),
    ("cisto", []),
    ("pocetak", [0.3]),
    ("cisto", []),
]
STANKA_MISLI = 0.6
PAKET_OD, PAKET_DO = "=== PAKET POCETAK ===", "=== PAKET KRAJ ==="


# ============================================================================ 1) govor (CI)
def odaberi(redci, sjeme=SJEME):
    """→ [misao]: muški glasovi (Marko), rečenice 3–8 s; za pokušaj drugo čitanje iste rečenice (muško)."""
    rnd = random.Random(sjeme)
    po_id = mp.citanja(redci, najkrace=3.0, najdulje=8.0)
    muski = {i: [r for r in rs if r["govornik"] == 1] for i, rs in po_id.items()}
    vise = sorted(i for i, rs in muski.items() if len(rs) > 1)
    jedno = sorted(i for i, rs in muski.items() if len(rs) == 1)
    if len(vise) < 8:  # malo muških ponavljanja: bilo koji glas
        muski = po_id
        vise = sorted(i for i, rs in po_id.items() if len(rs) > 1)
        jedno = sorted(i for i, rs in po_id.items() if len(rs) == 1)
    rnd.shuffle(vise)
    rnd.shuffle(jedno)
    misli = []
    for vrsta, stanke in SCENARIJ:
        i = (jedno or vise).pop() if vrsta == "cisto" else vise.pop()
        rs = muski[i]
        misli.append({"id": i, "vrsta": vrsta, "glavna": rs[0], "stanke": stanke,
                      "pokusaji": [rs[1 + k % (len(rs) - 1)] if len(rs) > 1 else rs[0] for k in range(len(stanke))]})
    return misli


def slozi(misli, snimke, sjeme=SJEME):
    """Kao make_pokusaji.slozi, ali stanke iz scenarija. → (zvuk, uzimanja, recenice)."""
    rnd = random.Random(sjeme + 1)
    dijelovi, uzimanja, recenice, t = [], [], [], 0.0

    def dodaj(x, stanka, **info):
        nonlocal t
        if stanka > 0:
            dijelovi.append(np.zeros(int(stanka * SR), np.float32))
            t += int(stanka * SR) / SR
        x = fg.izjednaci(x)
        dijelovi.append(x)
        uzimanja.append({"s": round(t, 3), "e": round(t + len(x) / SR, 3), "stanka_prije": round(stanka, 3), **info})
        t += len(x) / SR
        return uzimanja[-1]

    for k, m in enumerate(misli, 1):
        g = mp.obrezi(snimke[Path(m["glavna"]["datoteka"]).name])
        stanka = STANKA_MISLI if k > 1 else 0.4
        for p, st in zip(m["pokusaji"], m["stanke"]):
            x = mp.obrezi(snimke[Path(p["datoteka"]).name])
            udio = 1.0
            if m["vrsta"] in ("pocetak", "dva_pocetka"):
                ga, gb = mp.govorni_raspon(x)
                x, rez = mp.rez_pocetka(x, rnd)
                udio = (rez * SR - ga) / max(1, gb - ga)
                oblik = "pocetak"
            else:
                oblik = "cijelo"
            dodaj(x, stanka, misao=k, vrsta=m["vrsta"], uloga="pokusaj", oblik=oblik, id=m["id"],
                  recenica=m["glavna"]["tekst"], udio=round(float(udio), 3))
            stanka = st
        u = dodaj(g, stanka, misao=k, vrsta=m["vrsta"], uloga="zadrzi", oblik="cijelo", id=m["id"],
                  recenica=m["glavna"]["tekst"], udio=1.0)
        recenice.append({"t": m["glavna"]["tekst"], "s": u["s"], "e": u["e"], "misao": k})
    dijelovi.append(np.zeros(int(0.6 * SR), np.float32))
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, fg.SUM, len(zvuk)).astype(np.float32)
    return zvuk, uzimanja, recenice


def govor(rad, izvor=None, transkribiraj=None):
    import mjerenje_pokusaja as mjp
    import mjerenje_transkripcije as mt
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    izvor = fg.preuzmi(Path(izvor) if izvor else rad / "fleurs_izvor")
    redci = fg.citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    misli = odaberi(redci)
    imena = {Path(r["datoteka"]).name for m in misli for r in [m["glavna"], *m["pokusaji"]]}
    snimke = fg.ucitaj_snimke(izvor, imena)
    zvuk, uzimanja, recenice = slozi(misli, snimke)
    mp.spremi_wav(rad / "govor.wav", zvuk)
    ref = {"trajanje": round(len(zvuk) / SR, 3), "izvor": f"FLEURS {fg.JEZIK} test (CC BY 4.0)",
           "uzimanja": uzimanja, "recenice": recenice}
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"reel: {ref['trajanje']:.1f} s, {len(recenice)} misli, "
          f"{sum(u['uloga'] == 'pokusaj' for u in uzimanja)} pokušaja", flush=True)
    proj = mt.napravi_projekt(rad, rad / "projekt")
    (transkribiraj or mjp.transkribiraj)(proj)
    return spakiraj(rad, rad / "paket.json.gz")


def spakiraj(rad, izlaz):
    rad = Path(rad)
    ogg = rad / "govor.ogg"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(rad / "govor.wav"), "-c:a", "libopus", "-b:a", "40k",
                    str(ogg)], check=True)
    paket = {"referenca": json.loads((rad / "referenca.json").read_text(encoding="utf-8")),
             "transcript": json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8")),
             "zvuk_ogg": base64.b64encode(ogg.read_bytes()).decode("ascii")}
    Path(izlaz).write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    print(f"paket: {Path(izlaz).stat().st_size / 1e3:.0f} kB → {izlaz}", flush=True)
    return paket


def dur_ogg(podaci, rad):
    p = Path(rad) / "_provjera.ogg"
    p.write_bytes(podaci)
    try:
        return dur(p)
    finally:
        p.unlink()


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


# ============================================================================ 2) video (lokalno)
W, H = 720, 1280
MAX_MB = 8.0
ENC = ["-c:v", "libx264", "-crf", "28", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]


def ff(*args, cwd=None):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True, cwd=cwd)


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def run(script, *args, check=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        sys.exit(f"{script} {args} pao:\n{r.stdout}\n{r.stderr}")
    return r


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def mmss(t):
    return f"{int(t // 60)}:{t % 60:04.1f}".replace(".", ",")


def napravi_klip(paket, base):
    """klipovi/reel.mp4: 1080×1920, zvuk iz paketa, na slici vremenski kod izvorne snimke."""
    klipovi = base / "klipovi"
    klipovi.mkdir(parents=True)
    rad = base / "klip_rad"
    rad.mkdir()
    (rad / "govor.ogg").write_bytes(base64.b64decode(paket["zvuk_ogg"]))
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    d = paket["referenca"]["trajanje"]
    src = f"gradients=s=1080x1920:r=30:d={d:.3f}:speed=0.012:c0=0x1b4965:c1=0x5fa8a0"
    vf = ("drawgrid=w=120:h=120:t=2:c=white@0.18,"
          "drawtext=fontfile=f.ttf:text='izvorna snimka':x=(w-tw)/2:y=h*0.36:fontsize=56:fontcolor=white@0.7,"
          "drawtext=fontfile=f.ttf:text='%{pts\\:hms}':x=(w-tw)/2:y=h*0.36+80:fontsize=72:"
          "fontcolor=white:box=1:boxcolor=black@0.45:boxborderw=16")
    ff("-f", "lavfi", "-i", src, "-i", "govor.ogg", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
       "-crf", "24", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-t", f"{d:.3f}",
       (klipovi / "reel.mp4").resolve(), cwd=rad)
    return klipovi


def napravi_projekt(paket, base):
    klipovi = napravi_klip(paket, base)
    proj = base / "Reel pokusaji"
    run("prepare.py", klipovi, "--out", proj)
    pj = load(proj / "project.json")
    pomak = pj["clips"][0]["start"]
    tr = dict(paket["transcript"])
    tr["words"] = [dict(w, s=round(w["s"] + pomak, 3), e=round(w["e"] + pomak, 3)) for w in tr["words"]]
    save(proj / "transcript.json", tr)
    run("plan.py", proj, "--stil", "suncani", "--prepisi")
    edit = load(proj / "edit.json")
    edit["hook"] = "Ponovljeni početci? Shofe ih makne"
    save(proj / "edit.json", edit)
    return proj, pomak


def render(proj):
    before = set(proj.glob("reel_v*.mp4"))
    run("render.py", proj)
    novi = sorted(set(proj.glob("reel_v*.mp4")) - before)
    assert len(novi) == 1, novi
    return novi[0]


def trajanje(r):
    m = re.search(r"Trajanje: (\d\d):(\d\d\.\d\d) → (\d\d):(\d\d\.\d\d)", r.stdout)
    assert m, r.stdout
    return mmss(int(m[1]) * 60 + float(m[2])), mmss(int(m[3]) * 60 + float(m[4]))


def rijeci_misli(words, ref, misao, uloga="zadrzi"):
    """Riječi transkripta (indeksi) čija je sredina u zadržanom uzimanju misli."""
    u = next(x for x in ref["uzimanja"] if x["misao"] == misao and x["uloga"] == uloga)
    return [i for i, w in enumerate(words) if u["s"] - 0.05 <= (w["s"] + w["e"]) / 2 <= u["e"] + 0.05]


def citat(words, idx, n, kraj=False):
    sel = idx[-n:] if kraj else idx[:n]
    return " ".join(words[i]["w"] for i in sel)


def zadrzani_rasponi(proj):
    import mjerenje_pokusaja as mjp
    edit = load(proj / "edit.json")
    words = load(proj / "transcript.json")["words"]
    return mjp.zadrzani_rasponi(words, edit, load(proj / "project.json")["duration"])


def ostalo(rasponi, a, b):
    return sum(max(0.0, min(b, y) - max(a, x)) for x, y in rasponi) / max(1e-6, b - a)


# Naredbe kao da ih je Marko rekao. Misli su iz SCENARIJ-a (redni broj od 1): makni rečenicu rečenu dvaput
# cijelu (citat je i u izbačenom prvom čitanju), zadrži dio preko dvaju lažnih početaka. Marko kaže temu, Claude
# u transcript.txt nađe rečenicu i citira je doslovno. Teme po FLEURS id-u rečenice (scenarij uz SJEME = 10);
# za drugu rečenicu (drugo sjeme / izvor) opis su njezine prve riječi.
MAKNI_MISAO = 6
ZADRZI_OD, ZADRZI_DO = 7, 9
TEME = {"1879": "tipkovnici", "1887": "bolnici", "1700": "Mjesecu"}


def opis(tekst, n=5):
    r = tekst.split()
    return "„" + " ".join(r[:n]) + (" …" if len(r) > n else "") + "“"


def tema(ref, misao):
    u = next(x for x in ref["uzimanja"] if x["misao"] == misao and x["uloga"] == "zadrzi")
    return TEME.get(u["id"]) or opis(u["recenica"])


def koraci(proj, paket, pomak):
    ref = paket["referenca"]
    for u in ref["uzimanja"]:  # vremena reference u vremenu projekta
        u["s"], u["e"] = round(u["s"] + pomak, 3), round(u["e"] + pomak, 3)
    words = load(proj / "transcript.json")["words"]
    k = {"ref": ref}
    edit = load(proj / "edit.json")
    k["plan_van"] = [s for s in edit["odsjecci"] if not s["zadrzi"]]
    ras = zadrzani_rasponi(proj)
    pok = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj"]
    k["pokusaja"] = len(pok)
    k["izbaceno"] = sum(ostalo(ras, u["s"], u["e"]) <= 0.25 for u in pok)
    k["krivo"] = sum(ostalo(ras, u["s"], u["e"]) < 0.5 for u in ref["uzimanja"] if u["uloga"] == "zadrzi")
    k["nula_rijeci"] = sum(w["e"] - w["s"] < 0.01 for w in words)
    k["v1"] = render(proj)
    k["sirovo_dur"] = load(proj / "project.json")["duration"]
    k["v1_dur"] = dur(k["v1"])
    # 2) „makni rečenicu o …": Claude citira prve 4 i zadnje 3 riječi rečenice iz transkripta
    idx = rijeci_misli(words, ref, MAKNI_MISAO)
    od, do = citat(words, idx, 4), citat(words, idx, 3, kraj=True)
    r = run("uredi.py", proj, "makni", "--od", od, "--do", do)
    k["makni"] = {"od": od, "do": do, "ispis": r.stdout, "tekst": " ".join(words[i]["w"] for i in idx)}
    k["makni_u_pokusaju"] = any(od in " ".join(w["w"] for w in words if u["s"] - 0.05 <= (w["s"] + w["e"]) / 2
                                               <= u["e"] + 0.05)
                                for u in ref["uzimanja"] if u["uloga"] == "pokusaj" and u["misao"] == MAKNI_MISAO)
    k["v2_od"], k["v2_do"] = trajanje(r)
    k["v2"] = render(proj)
    k["v2_rez"] = rez_u_videu(proj, k["v2"], ref, MAKNI_MISAO)
    # 3) „zadrži samo dio od … do …" preko misli s ponovljenim početkom: pokušaj mora ostati van
    i1, i2 = rijeci_misli(words, ref, ZADRZI_OD), rijeci_misli(words, ref, ZADRZI_DO)
    od, do = citat(words, i1, 4), citat(words, i2, 3, kraj=True)
    r = run("uredi.py", proj, "zadrzi", "--od", od, "--do", do)
    k["zadrzi"] = {"od": od, "do": do, "ispis": r.stdout,
                   "prvi": " ".join(words[i]["w"] for i in i1), "zadnji": " ".join(words[i]["w"] for i in i2)}
    k["v3_od"], k["v3_do"] = trajanje(r)
    k["v3"] = render(proj)
    ras = zadrzani_rasponi(proj)
    k["v3_pokusaji_van"] = all(ostalo(ras, u["s"], u["e"]) <= 0.25 for u in pok
                               if ZADRZI_OD <= u["misao"] <= ZADRZI_DO)
    k["v3_misli"] = [m for m in range(ZADRZI_OD, ZADRZI_DO + 1)]
    k["transkript"] = (proj / "transcript.txt").read_text(encoding="utf-8") \
        if (proj / "transcript.txt").exists() else ""
    return k


def rez_u_videu(proj, video, ref, misao):
    """Vrijeme u v2 gdje je bila maknuta misao (kraj prethodne misli u gotovom videu)."""
    import render as rnd_mod
    edit = load(proj / "edit.json")
    words = load(proj / "transcript.json")["words"]
    cuts, _, _ = rnd_mod.build_cuts(words, edit, rnd_mod.resolve_style(edit), 30,
                                    load(proj / "project.json")["duration"])
    u = next(x for x in ref["uzimanja"] if x["misao"] == misao and x["uloga"] == "zadrzi")
    t_out = 0.0
    for c in cuts:
        if c["b"] <= u["s"]:
            t_out += c["b"] - c["a"]
    return t_out


# ---------------------------------------------------------------- oznake na sirovoj snimci (ASS)
def ass_vrijeme(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t // 60) % 60:02d}:{t % 60:05.2f}"


def oznake_ass(ref, words, od, do, out):
    """Natpisi na sirovoj snimci (od–do): za svako uzimanje misli s pokušajem što je (iz reference — scenarij
    demo-snimke, ne iz Shofea) i što je whisper u tom dijelu zapisao."""
    st = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\nWrapStyle: 0\n\n[V4+ Styles]\n"
          "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
          "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
          "MarginL, MarginR, MarginV, Encoding\n"
          "Style: Van,Montserrat ExtraBold,54,&H00FFFFFF,&H00FFFFFF,&H003D55C8,&H003D55C8,0,0,0,0,100,100,0,0,3,"
          "16,0,8,40,40,140,1\n"
          "Style: Ost,Montserrat ExtraBold,54,&H00FFFFFF,&H00FFFFFF,&H007AAF4C,&H007AAF4C,0,0,0,0,100,100,0,0,3,"
          "16,0,8,40,40,140,1\n"
          "Style: Txt,Montserrat SemiBold,38,&H00FFFFFF,&H00FFFFFF,&H00000000,&H99000000,0,0,0,0,100,100,0,0,3,"
          "10,0,2,50,50,170,1\n"
          "Style: Gore,Montserrat ExtraBold,32,&H0059A2F4,&H00FFFFFF,&H00000000,&HAA000000,0,0,0,0,100,100,0,0,3,"
          "10,0,8,40,40,60,1\n\n"
          "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = [f"Dialogue: 0,{ass_vrijeme(0)},{ass_vrijeme(do - od)},Gore,,0,0,0,,PRIJE · SIROVA SNIMKA (zvuk uključen)"]
    pok_misli = {u["misao"] for u in ref["uzimanja"] if u["uloga"] == "pokusaj"}
    for u in ref["uzimanja"]:
        if u["e"] <= od or u["s"] >= do:
            continue
        a, b = max(u["s"], od) - od, min(u["e"], do) - od
        txt = " ".join(w["w"] for w in words if u["s"] - 0.05 <= (w["s"] + w["e"]) / 2 <= u["e"] + 0.05)
        if u["uloga"] == "pokusaj":
            natpis, stil = ("✗ POKUŠAJ" if u["oblik"] == "pocetak" else "✗ PRVI PUT CIJELA"), "Van"
        elif u["misao"] in pok_misli:
            natpis, stil = "✓ PONOVNI POČETAK", "Ost"
        else:
            natpis, stil = "", ""
        if natpis:
            ev.append(f"Dialogue: 0,{ass_vrijeme(a)},{ass_vrijeme(b)},{stil},,0,0,0,,{natpis}")
        if txt:
            ev.append(f"Dialogue: 0,{ass_vrijeme(a)},{ass_vrijeme(b)},Txt,,0,0,0,,whisper: „{txt}“")
    Path(out).write_text(st + "\n".join(ev) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- kartice (HTML → PNG, kao demo M2)
CSS = """
@font-face{font-family:M;src:url('%(f)s/Montserrat-SemiBold.ttf');font-weight:600}
@font-face{font-family:M;src:url('%(f)s/Montserrat-ExtraBold.ttf');font-weight:800}
@font-face{font-family:M;src:url('%(f)s/Montserrat-Black.ttf');font-weight:900}
*{box-sizing:border-box;margin:0;padding:0}
body{width:%(w)dpx;height:%(h)dpx;background:#11161d;color:#e9eef3;font-family:M,sans-serif;font-weight:600;
 padding:70px 48px;display:flex;flex-direction:column;gap:32px;overflow:hidden}
.top{font-size:22px;letter-spacing:.14em;color:#7f8c99;font-weight:800}
.korak{font-size:30px;color:#f4a259;font-weight:800;letter-spacing:.04em}
h1{font-size:58px;line-height:1.12;font-weight:900}
.tko{font-size:22px;color:#7f8c99;font-weight:800;letter-spacing:.1em;margin-bottom:12px}
.bubble{align-self:flex-end;max-width:94%%;background:#f4a259;color:#1b1206;font-size:40px;line-height:1.22;
 font-weight:800;padding:24px 28px;border-radius:30px 30px 6px 30px}
.odg{display:flex;flex-direction:column;gap:16px}
.ln{font-size:29px;line-height:1.3;padding-left:46px;position:relative;color:#d5dde5}
.ln b{position:absolute;left:0;top:1px;width:34px;height:34px;border-radius:17px;text-align:center;
 font-weight:900;font-size:26px;line-height:34px}
.van b{background:#c8553d;color:#fff}.plus b{background:#4caf7a;color:#fff}.i b{background:#3d5a80;color:#fff}
q{quotes:none}.ln q{color:#fff}.ln strong{color:#fff;font-weight:900}
.dno{margin-top:auto;display:flex;justify-content:space-between;align-items:flex-end;border-top:2px solid #26303b;
 padding-top:26px}
.ver{font-size:30px;font-weight:900;color:#f4a259}
.dur{font-size:44px;font-weight:900}
.dur small{font-size:24px;color:#7f8c99;font-weight:600;display:block;text-align:right}
p{font-size:32px;line-height:1.35;color:#cfd8e0}
.big{display:flex;gap:18px}.big div{flex:1;background:#1a2230;border-radius:18px;padding:20px 18px}
.big b{display:block;font-size:56px;font-weight:900;color:#fff}.big span{font-size:22px;color:#9aa7b4}
pre{font-family:'DejaVu Sans Mono',Consolas,monospace;font-size:15px;line-height:1.45;color:#d5dde5;
 white-space:pre-wrap;background:#0b0f14;border-radius:14px;padding:18px 20px}
.x{color:#e07a5f}
"""


def e(s):
    return html.escape(s)


def ln(kind, text):
    znak = {"van": "−", "plus": "+", "i": "i"}[kind]
    return f'<div class="ln {kind}"><b>{znak}</b>{text}</div>'


def q(s, n=9):
    r = s.split()
    s = " ".join(r[:n]) + (" …" if len(r) > n else "")
    return f"<q>„{e(s)}“</q>"


def kartica(korak, naredba=None, linije=(), verzija=None, od_do=None, naslov=None, tekst=(), extra=""):
    body = f'<div class="top">PREGLED M10 · POKUŠAJI I NAREDBE NA PRAVOM GOVORU</div><div class="korak">{e(korak)}</div>'
    if naslov:
        body += f"<h1>{e(naslov)}</h1>"
    body += "".join(f"<p>{t}</p>" for t in tekst) + extra
    if naredba:
        body += f'<div><div class="tko" style="text-align:right">MARKO</div><div class="bubble">{e(naredba)}</div></div>'
    if linije:
        body += f'<div><div class="tko">SHOFE</div><div class="odg">{"".join(linije)}</div></div>'
    if verzija:
        od, do = od_do
        body += (f'<div class="dno"><div class="ver">{e(verzija)}</div>'
                 f'<div class="dur"><small>trajanje</small>{e(f"{od} → {do}" if od else do)}</div></div>')
    return body


def snimi_kartice(kartice, out_dir, size=(W, H), extra_css="", full=False):
    from playwright.sync_api import sync_playwright
    css = CSS % {"f": FONTS.resolve().as_uri(), "w": size[0], "h": size[1]} + extra_css
    paths = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": size[0], "height": size[1]})
        for i, body in enumerate(kartice):
            f = out_dir / f"kartica_{i}.html"
            f.write_text(f"<!doctype html><meta charset='utf-8'><style>{css}</style><body>{body}</body>",
                         encoding="utf-8")
            pg.goto(f.resolve().as_uri())
            pg.wait_for_timeout(150)
            png = out_dir / f"kartica_{i}.png"
            pg.screenshot(path=str(png), full_page=full)
            paths.append(png)
        b.close()
    return paths


# ---------------------------------------------------------------- slaganje
def dio_kartica(png, sekundi, out):
    ff("-loop", "1", "-framerate", "30", "-t", sekundi, "-i", png, "-f", "lavfi", "-t", sekundi,
       "-i", "anullsrc=r=48000:cl=stereo", "-vf", f"scale={W}:{H},fade=in:d=0.25", "-shortest", *ENC, out)


def dio_video(src, od, do, out, ass=None, cwd=None):
    d = do - od
    vf = f"scale={W}:{H}"
    if ass:
        vf += f",subtitles={ass}:fontsdir=fonts"
    vf += f",fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25"
    ff("-ss", f"{od:.3f}", "-t", f"{d:.3f}", "-i", Path(src).resolve(), "-vf", vf,
       "-af", f"afade=in:d=0.15,afade=out:st={d - 0.25:.3f}:d=0.25", *ENC, Path(out).resolve(), cwd=cwd)


def spoji(dijelovi, out, rad):
    lst = rad / "dijelovi.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in dijelovi), encoding="utf-8")
    ff("-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", "-movflags", "+faststart", out.resolve(), cwd=rad)


def raspon_misli(ref, m1, m2, rub=0.3):
    us = [u for u in ref["uzimanja"] if m1 <= u["misao"] <= m2]
    return max(0.0, min(u["s"] for u in us) - rub), max(u["e"] for u in us) + rub


def odgovor_linije(ispis, n=4):
    """Retci iz ispisa uredi.py koje Claude prepriča (izbačeno / vraćeno / napomene)."""
    out = []
    for r in ispis.splitlines():
        r = r.strip()
        if r and not r.startswith(("Trajanje", "Sada", "→", "Render", "Spremljeno")):
            out.append(r)
    return out[:n]


def demo_video(proj, k, rad):
    ref, words = k["ref"], load(proj / "transcript.json")["words"]
    shutil.copytree(FONTS, rad / "fonts", dirs_exist_ok=True)
    pok_misli = sorted({u["misao"] for u in ref["uzimanja"] if u["uloga"] == "pokusaj"})
    # prije: misli 1–4 (čisto, lažni početak, čisto, dva početka) na sirovoj snimci
    p_od, p_do = raspon_misli(ref, 1, 4)
    oznake_ass(ref, words, p_od, p_do, rad / "prije.ass")
    v1_do = min(k["v1_dur"], 26.0)
    mk, zd = k["makni"], k["zadrzi"]
    kartice = [
        kartica("PRAVI HRVATSKI GOVOR", naslov="Ponovljeni početci i naredbe po sadržaju",
                tekst=[f"Reel od {len(ref['recenice'])} misli složen od pravih snimki (FLEURS hr, čitani govor; "
                       "glas se mijenja od rečenice do rečenice).",
                       f"<b>{k['pokusaja']} pokušaja</b>: zapne pa krene ispočetka, dvaput zapne, jednom cijelu "
                       "rečenicu kaže dvaput — većinom <b>bez stanke</b> prije ponovnog početka.",
                       "Pravi whisper (kao na tvom laptopu), pravi plan.py i uredi.py. Oznake „pokušaj“ na sirovoj "
                       "snimci su iz scenarija, ne iz Shofea."]),
        kartica("1 · AUTOMATSKI PLAN (plan.py)",
                linije=[ln("van", f"izbačeno <strong>{k['izbaceno']} od {k['pokusaja']}</strong> pokušaja"),
                        ln("plus" if not k["krivo"] else "i", f"krivo izbačenih misli: <strong>{k['krivo']}</strong>"
                           + (" — whisper je ponovni početak zapisao dvaput u isti trenutak (riječi bez trajanja), "
                              "pa je s pokušajem otišao i početak prave rečenice; popravak je sljedeći zadatak"
                              if k["krivo"] and k["nula_rijeci"] else "")),
                        ln("i", "pokušaj se nađe po riječima i kad nema stanke: isti početak + sličan nastavak"),
                        ln("i", "whisper ponovljeni dio često „sakrije“ u jednu predugu riječ — Shofe taj dio "
                                "prepiše ponovno")],
                verzija="verzija 1", od_do=(mmss(k["sirovo_dur"]), mmss(k["v1_dur"]))),
        kartica("2 · NAREDBA PO SADRŽAJU", naredba=f"Makni rečenicu o {tema(ref, MAKNI_MISAO)}.",
                linije=[ln("i", f"Claude nađe rečenicu u transkriptu i citira: {q(mk['od'])} … {q(mk['do'])}"),
                        ln("van", q(mk["tekst"], 12))]
                + ([ln("i", "isti citat je i u izbačenom prvom pokušaju — Shofe sam uzme onaj koji je u videu")]
                   if k["makni_u_pokusaju"] else []),
                verzija="verzija 2", od_do=(k["v2_od"], k["v2_do"])),
        kartica("3 · ZADRŽI SAMO DIO", naredba=f"Zadrži samo dio od {tema(ref, ZADRZI_OD)} do {tema(ref, ZADRZI_DO)}.",
                linije=[ln("plus", f"zadržane misli {ZADRZI_OD}–{ZADRZI_DO}, ostalo van"),
                        ln("van" if k["v3_pokusaji_van"] else "i",
                           "ponovljeni početci unutar dijela <strong>ostaju van</strong>" if k["v3_pokusaji_van"]
                           else "pozor: dio pokušaja se vratio"),
                        ln("i", "vratiti ih možeš izričito: „dodaj onaj prvi pokušaj“")],
                verzija="verzija 3", od_do=(k["v3_od"], k["v3_do"])),
        kartica("PROBAJ NA SVOM REELU", naslov="Snimi kao inače — i kad zapneš, samo kreni ispočetka",
                tekst=["Reci Claudeu: <b>„napravi reel od ovoga“</b> — pokušaji odu sami.",
                       "Pa: <b>„makni rečenicu o …“</b>, <b>„zadrži samo dio o …“</b>, <b>„vrati kako je bilo“</b>.",
                       "Javi u issueu „Pregled M10“ koliko je pokušaja ostalo i koja naredba je promašila."]),
    ]
    png = snimi_kartice(kartice, rad)
    v2_od = max(0.0, k["v2_rez"] - 6.0)
    plan = [("k", png[0], 7.0), ("v", proj / "source.mp4", p_od, p_do, "prije.ass"),
            ("k", png[1], 6.5), ("v", k["v1"], 0.0, v1_do, None),
            ("k", png[2], 6.5), ("v", k["v2"], v2_od, min(dur(k["v2"]), k["v2_rez"] + 6.0), None),
            ("k", png[3], 6.5), ("v", k["v3"], 0.0, dur(k["v3"]), None),
            ("k", png[4], 6.0)]
    src = proj / "source.mp4"
    if not src.exists():  # prepare.py drži izvor u project.json
        src = Path(load(proj / "project.json")["clips"][0]["path"])
    dijelovi = []
    for i, p in enumerate(plan):
        out = rad / f"dio_{i:02d}.mp4"
        if p[0] == "k":
            dio_kartica(p[1], p[2], out)
        else:
            dio_video(src if p[1] == proj / "source.mp4" else p[1], p[2], p[3], out, p[4], cwd=rad)
        dijelovi.append(out)
    out = DEMO / "M10_pokusaji.mp4"
    spoji(dijelovi, out, rad)
    mb = out.stat().st_size / 1e6
    assert mb <= MAX_MB, f"{out.name} ima {mb:.1f} MB"
    print(f"  {out.relative_to(ROOT)}  {dur(out):.1f} s  {mb:.2f} MB  (pokušaji u misli {pok_misli})")
    return out


def demo_transkript(proj, k, rad):
    """Ono što Claude vidi: transcript.txt (odsječci; X = izbačeno, crveno) — prvih ~40 redaka."""
    redci = k["transkript"].splitlines()[:44]
    tekst = "\n".join(f'<span class="x">{e(r)}</span>' if r.lstrip().startswith("X ") else e(r)
                      for r in redci)
    body = ('<div class="top">PREGLED M10 · ŠTO CLAUDE VIDI: transcript.txt NAKON plan.py</div>'
            f'<pre>{tekst}</pre>')
    png = snimi_kartice([body], rad, size=(1280, 400), full=True,
                        extra_css="body{height:auto;padding:36px 40px;gap:14px;overflow:visible}")[0]
    out = DEMO / "M10_transkript.png"
    shutil.copy(png, out)
    print(f"  {out.relative_to(ROOT)}")
    return out


def video(paket_put, radna=None):
    paket = json.loads(gzip.decompress(Path(paket_put).read_bytes()).decode("utf-8"))
    DEMO.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shofe demo m10 ") as tmp:
        base = Path(radna) if radna else Path(tmp)
        if radna:
            shutil.rmtree(base, ignore_errors=True)
        base.mkdir(parents=True, exist_ok=True)
        proj, pomak = napravi_projekt(paket, base)
        k = koraci(proj, paket, pomak)
        rad = base / "demo_rad"
        rad.mkdir()
        out = demo_video(proj, k, rad)
        demo_transkript(proj, k, rad)
        (base / "koraci.json").write_text(json.dumps(
            {x: (str(y) if isinstance(y, Path) else y) for x, y in k.items() if x != "ref"}, ensure_ascii=False,
            indent=1), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("govor")
    g.add_argument("rad")
    g.add_argument("--izvor")
    v = sub.add_parser("video")
    v.add_argument("paket")
    v.add_argument("--radna")
    p = sub.add_parser("paket")
    p.add_argument("log")
    p.add_argument("paket")
    a = ap.parse_args(argv)
    if a.cmd == "govor":
        govor(a.rad, a.izvor)
    elif a.cmd == "video":
        video(a.paket, a.radna)
    else:
        paket_iz_loga(a.log, a.paket)
        print(a.paket)
    return 0


if __name__ == "__main__":
    sys.exit(main())
