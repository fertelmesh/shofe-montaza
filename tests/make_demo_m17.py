"""Demo za pregled prekretnice M17 (poluglasovi i titl na pravom spontanom govoru) → demo/.

  python tests/make_demo_m17.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m17.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m17.py zvuk GOVOR --izlaz MAPA   (CI, demo_m17.yml) govor demoa → Opus → base64 u log
  python tests/make_demo_m17.py uvoz LOG                  log posla → tests/fixtures/demo_m17/govor.opus

Sve u demu je PRAVI govor i PRAVI rezultat alata, spremljen u tests/fixtures/demo_m17/:
- zvuk: jedan govor zastupnika u Hrvatskom saboru (ParlaSpeech-HR 2.0, datoteka 60, isti zvuk kao
  `poluglasovi.yml`; 48 s, spontano, 6 „eee”), izrezan u CI-ju (`demo_m17.yml`) jer HuggingFace iz agentova
  okruženja nije dostupan. CC BY-SA 4.0 (CLARIN.SI) — zato je i demo video pod CC BY-SA 4.0 (demo/README.md).
- whisperove riječi, plan.py (edit.json) s malim i velikim modelom poluglasa i referentni poluglasovi
  (classla/wav2vecbert2-filledPause) iz paketa mjerenja `poluglasovi.yml` (run 48980233257, Shofe 0.99.38);
- transcript.txt s oznakama drugog slušatelja (Parakeet, `mjerenje_titla_govora.py pripremi --slusatelj`);
- ispravak titla: zasebni Claude agent (Opus 5.5) dobio je korak 7 iz SKILL.md i transcript.txt — bez reference.

Montaža se računa ovdje istim kodom kao render (`render.build_cuts`), zvuk se reže kao u renderu (rez + 8 / 12 ms
pretapanja). „Prije” = isti plan bez `poluglasovi` (Shofe prije M17.2b, 0.99.28: whisper „eee” upije u susjednu
riječ, pa ostaje u videu).

Što nastaje:
  demo/M17_poluglasovi.mp4   kartice + isti govor dvaput (prije / sada s velikim modelom), valni oblik s
                             oznakama „eee”, titl (whisper / nakon Claudea) · brojke 32 min Sabora · titl spontanog
                             govora: što Claude vidi i što ispravi · što probati
  demo/M17_poluglasovi.png   tablica poluglasova i kartica titla (za brzi pogled bez videa)
"""
import argparse
import base64
import difflib
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "demo_m17"
ZVUK = FIX / "govor.opus"
PODACI = FIX / "govor.json.gz"

# Govor demoa u snimci `make_sabor.py govor --minuta 30 --sjeme 5 --datoteka 60` (reel12 u paketima)
GOVOR_ID = "ParlaMint-HR_2017-06-21-0.u38671_0"
RUB = 0.3                       # kao mjerenje_poluglasova.RUB_REELA
SR = 48000
ZVUK_OD, ZVUK_DO = "=== DEMO M17 ZVUK POCETAK ===", "=== DEMO M17 ZVUK KRAJ ==="


# ============================================================================ zvuk (CI) i uvoz (lokalno)
def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_sabor.py) → izlaz/govor.opus (govor demoa ± RUB s) + base64 u ispis."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    g = next((x for x in ref["govori"] if x["id"] == GOVOR_ID), None)
    if g is None:
        sys.exit(f"u snimci nema govora {GOVOR_ID}")
    od, do = max(0.0, g["s"] - RUB), min(ref["trajanje"], g["e"] + RUB)
    out = izlaz / "govor.opus"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str((govor / "govor.wav").resolve()), "-ac", "1", "-ar", str(SR), "-c:a", "libopus",
                    "-b:a", "48k", str(out.resolve())], check=True)
    b = out.read_bytes()
    ispis(f"govor {GOVOR_ID}: {od:.3f}–{do:.3f} s ({do - od:.3f} s), {len(b)} B, sha256 "
          f"{hashlib.sha256(b).hexdigest()[:16]}; tekst: {g.get('tekst', '')[:80]}", flush=True)
    ispis(ZVUK_OD, flush=True)
    t = base64.b64encode(b).decode("ascii")
    for i in range(0, len(t), 76):
        ispis(t[i:i + 76])
    ispis(ZVUK_DO, flush=True)
    return {"od": round(od, 3), "do": round(do, 3), "datoteka": out}


def uvoz(log, cilj=ZVUK):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m17/govor.opus."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(ZVUK_OD)
    j = tekst.find(ZVUK_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema zvuka demoa")
    redci = [re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(ZVUK_OD):j].splitlines()]
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", "".join(redci)))
    cilj = Path(cilj)
    cilj.parent.mkdir(parents=True, exist_ok=True)
    cilj.write_bytes(base64.b64decode(b64))
    return cilj


def _ocjena_prije(rad):
    """Isti paket bez `poluglasovi` u edit.json = Shofe prije M17.2b (0.99.28)."""
    import mjerenje_poluglasova as mpg
    _, projekti = mpg.ucitaj_projekte(rad)
    for p in projekti:
        p["edit"].pop("poluglasovi", None)
    pol = json.loads((Path(rad) / "poluglasovi.json").read_text(encoding="utf-8"))["poluglasovi"]
    return mpg.ocijeni(pol, projekti)


def pripremi(pakiranja, titl, ispravci, reel="reel12", cilj=PODACI):
    """Paketi `poluglasovi.yml` (uvezeni `mjerenje_poluglasova.py uvoz` u mape reel-mali, reel-veliki, dugo-mali,
    dugo-kaskada), skup `mjerenje_titla_govora.py pripremi --slusatelj` i ispravak agenta → govor.json.gz.
    Samo jedan govor (reel) i zbirne brojke cijele snimke."""
    pk = Path(pakiranja)
    meta = json.loads((pk / "reel-mali" / "projekti.json").read_text(encoding="utf-8"))
    p = next(x for x in meta["projekti"] if x["ime"] == reel)
    od, T = p["pomak"], p["trajanje"]
    pol = json.loads((pk / "reel-mali" / "poluglasovi.json").read_text(encoding="utf-8"))["poluglasovi"]
    d = {"govor": GOVOR_ID, "reel": reel, "pomak": od, "trajanje": T,
         "izvor": "ParlaSpeech-HR 2.0 (classla / CLARIN.SI; Hrvatski sabor, CC BY-SA 4.0), "
                  "train-00060-of-00326.parquet; mjerenje poluglasovi.yml run 48980233257 (Shofe 0.99.38)",
         "poluglasovi": [{"s": round(x["s"] - od, 3), "e": round(x["e"] - od, 3), "p": x["p"]}
                         for x in pol if od <= x["s"] < od + T]}
    for v in ("mali", "veliki"):
        pr = pk / f"reel-{v}" / reel / "projekt"
        d[f"edit_{v}"] = json.loads((pr / "edit.json").read_text(encoding="utf-8"))
        if v == "mali":
            d["words"] = json.loads((pr / "transcript.json").read_text(encoding="utf-8"))["words"]
    zb = {}
    for n in ("reel-mali", "reel-veliki", "dugo-mali", "dugo-kaskada"):
        o = json.loads((pk / n / "ocjena.json").read_text(encoding="utf-8"))
        zb[n] = {k: o[k] for k in ("cuje_se", "poluglasova", "minuta", "iz_zvuka_lazno")}
        zb[n]["pokvarenih"] = len(o["pokvarene_rijeci"])
    for n in ("reel", "dugo"):
        o = _ocjena_prije(pk / f"{n}-mali")
        zb[f"{n}-prije"] = {k: o[k] for k in ("cuje_se", "poluglasova", "minuta", "iz_zvuka_lazno")}
        zb[f"{n}-prije"]["pokvarenih"] = 0
    ed = json.loads((pk / "dugo-kaskada" / "dugo" / "projekt" / "edit.json").read_text(encoding="utf-8"))
    zb["dugo-kaskada"]["udio"] = ed.get("poluglasovi_udio")
    zb["dugo-kaskada"]["s"] = ed.get("poluglasovi_s")
    d["zbirno"] = zb
    t = json.loads(Path(titl).read_text(encoding="utf-8"))[reel]
    d["titl"] = {k: t[k] for k in ("transcript_txt", "referenca", "odsjecci", "minuta")}
    isp = json.loads(Path(ispravci).read_text(encoding="utf-8"))
    d["titl"]["ispravci"] = isp.get(reel, isp)
    d["titl"]["agent"] = "Claude Opus 5.5 (zasebni agent, korak 7 iz SKILL.md, bez reference)"
    cilj = Path(cilj)
    cilj.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(cilj, "wt", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    return cilj


# ============================================================================ montaža i zvuk (isto kao render)
FPS = 30
CUJE_OD = 0.15                  # kao mjerenje_poluglasova: neprekinut komad poluglasa ≥ 0,15 s u videu = čuje se
VERZIJE = {"prije": "Shofe 0.99.28 (prije M17)", "mali": "mali model (zadano)",
           "veliki": "veliki model (doctor.py --preuzmi poluglas)"}


def ucitaj(put=PODACI):
    with gzip.open(put, "rt", encoding="utf-8") as f:
        return json.load(f)


def edit_za(d, verzija):
    if verzija == "prije":
        e = dict(d["edit_mali"])
        e.pop("poluglasovi", None)
        return e
    return d[f"edit_{verzija}"]


def montaza(d, verzija):
    """Rezovi gotovog videa (render.build_cuts) + koji se referentni poluglasovi čuju (u vremenu videa)."""
    sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
    import render
    e = edit_za(d, verzija)
    cuts, _, ukupno = render.build_cuts(d["words"], e, render.resolve_style(e), FPS, d["trajanje"])
    cuje = []
    for p in d["poluglasovi"]:
        komadi = [(max(p["s"], c["a"]), min(p["e"], c["b"]), c) for c in cuts if min(p["e"], c["b"]) > max(p["s"], c["a"])]
        naj = max(((b - a), a, c) for a, b, c in komadi) if komadi else None
        if naj and naj[0] >= CUJE_OD:
            a, c = naj[1], naj[2]
            cuje.append({"s": round(c["o"] + a - c["a"], 3), "e": round(c["o"] + a - c["a"] + naj[0], 3),
                         "izvor": p["s"]})
    return {"verzija": verzija, "cuts": cuts, "trajanje": round(ukupno, 3), "cuje": cuje,
            "rezano": len(e.get("poluglasovi") or [])}


def dekodiraj(put):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(Path(put).resolve()), "-f", "f32le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def izrezi(x, cuts, sr=SR):
    """Kao render (atrim + afade 8 ms na ulazu, 12 ms na izlazu svakog komada, concat)."""
    out = []
    for c in cuts:
        k = x[int(round(c["a"] * sr)):int(round(c["b"] * sr))].copy()
        n_in, n_out = min(len(k), int(0.008 * sr)), min(len(k), int(0.012 * sr))
        if n_in:
            k[:n_in] *= np.linspace(0, 1, n_in, dtype=np.float32)
        if n_out:
            k[-n_out:] *= np.linspace(1, 0, n_out, dtype=np.float32)
        out.append(k)
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def pisi_wav(put, x, sr=SR):
    import wave
    y = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(y.tobytes())
    return put


def odsjecci_u_videu(odsjecci, cuts, tekstovi=None):
    """[(od, do, tekst)] u vremenu videa za zadržane odsječke (tekst = ispravak ako postoji)."""
    tekstovi = {str(k): v for k, v in (tekstovi or {}).items()}
    out = []
    for s in odsjecci:
        if not s.get("zadrzi", True):
            continue
        dijelovi = [(c["o"] + max(s["od"], c["a"]) - c["a"], c["o"] + min(s["do"], c["b"]) - c["a"])
                    for c in cuts if min(s["do"], c["b"]) > max(s["od"], c["a"])]
        if dijelovi:
            out.append((min(a for a, _ in dijelovi), max(b for _, b in dijelovi),
                        tekstovi.get(str(s["id"]), s["tekst"])))
    return out


# ============================================================================ titl: što je Claude promijenio
def _tok(t):
    return re.findall(r"[^\W_]+(?:-[^\W_]+)*", t)


def promjene_claudea(titl):
    """Promjene po riječima (whisper → Claude) i jesu li prema zapisniku Sabora: [{prije, poslije, ocjena}]
    ocjena: „ispravljeno” (Claude = zapisnik), „drukcije” (Claude ≠ zapisnik). + preostale razlike."""
    import mjerenje_transkripcije as mt
    isp = {str(k): v for k, v in titl["ispravci"].items()}
    prije = " ".join(s["tekst"] for s in titl["odsjecci"])
    poslije = " ".join(isp.get(str(s["id"]), s["tekst"]) for s in titl["odsjecci"])
    a, b, ref = _tok(prije), _tok(poslije), mt.normaliziraj(titl["referenca"])
    bn = [" ".join(mt.normaliziraj(x)) for x in b]
    jednako = set()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, bn, ref, autojunk=False).get_opcodes():
        if op == "equal":
            jednako.update(range(i1, i2))
    out = []
    an = [" ".join(mt.normaliziraj(x)) for x in a]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, an, bn, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ok = j2 > j1 and all(j in jednako for j in range(j1, j2))
        out.append({"prije": " ".join(a[i1:i2]), "poslije": " ".join(b[j1:j2]),
                    "ocjena": "ispravljeno" if ok else "drukcije"})
    return out


def ocjene_titla(titl):
    import mjerenje_ispravka as mi
    r = {"referenca": titl["referenca"], "odsjecci": titl["odsjecci"], "minuta": titl["minuta"]}
    o0, o1 = mi.ocijeni_reel(r), mi.ocijeni_reel(r, titl["ispravci"])
    return {"prije": o0["pogresaka"], "poslije": o1["pogresaka"], "rijeci": o0["rijeci"],
            "ostalo": o1["primjeri"]}


# ============================================================================ kartice i video
TOP = "PREGLED M17 · POLUGLASOVI I TITL NA PRAVOM GOVORU"
VX, VY, VW_, VH_ = 64, 392, 1152, 130          # valni oblik na kartici reprodukcije (px)

CSS17 = """
.val{position:absolute;left:%(x)dpx;top:%(y)dpx;width:%(w)dpx;height:%(h)dpx;background:#0b0f14;border-radius:8px}
.val img{position:absolute;left:0;top:0;width:100%%;height:100%%}
.val .m{position:absolute;top:-6px;bottom:-6px;border:3px solid #e63946;border-radius:6px;background:#e6394633}
.val .m b{position:absolute;top:-30px;left:50%%;transform:translateX(-50%%);font-size:17px;color:#ff6b6b;
 font-weight:900;white-space:nowrap}
.os{position:absolute;left:%(x)dpx;top:%(os)dpx;width:%(w)dpx;display:flex;justify-content:space-between;
 font-size:15px;color:#7f8c99}
.kut{background:#0b0f14;border-radius:12px;padding:12px 16px;font-size:19px;line-height:1.4;color:#e9eef3}
.kut b{color:#f4a259}
.tab{display:flex;flex-direction:column;gap:6px}
.th,.tr{display:grid;grid-template-columns:2.1fr 1fr .9fr .9fr;gap:14px;align-items:center}
.th{font-size:15px;letter-spacing:.08em;color:#9fb0bf;font-weight:800}
.tr{background:#0b0f14;border-radius:10px;padding:8px 14px;font-size:20px;color:#e9eef3}
.tr small{display:block;font-size:14px;color:#9fb0bf}
.tr b{font-size:24px;color:#f4a259}.tr b.ok{color:#4caf7a}.tr b.lose{color:#e07a5f}
.sk{font-size:15px;color:#9fb0bf;letter-spacing:.06em;font-weight:800;margin-top:6px}
.tx{font-family:'DejaVu Sans Mono',Consolas,monospace;font-size:13.5px;line-height:1.42;color:#d5dde5;
 background:#0b0f14;border-radius:10px;padding:10px 12px;white-space:pre-wrap}
.tx i{font-style:normal;color:#f4a259}
.pr{display:grid;grid-template-columns:1.25fr 1fr;gap:24px}
.lst{display:flex;flex-direction:column;gap:5px}
.lst div{font-size:17px;background:#0b0f14;border-radius:8px;padding:5px 11px;color:#e9eef3}
.lst s{color:#e9a08d}.lst .ok{border-left:5px solid #4caf7a}.lst .dr{border-left:5px solid #f4a259}
.lst .os{position:static;border-left:5px solid #56616d;color:#9fb0bf;width:auto;display:block}
.niz{display:flex;gap:10px;align-items:stretch}
.niz div{flex:1;background:#0b0f14;border-radius:10px;padding:10px 12px;font-size:16px;color:#9fb0bf}
.niz b{display:block;font-size:34px;color:#e9eef3;font-weight:900}
.niz .zad b{color:#4caf7a}
"""


def broj(x, dec=0):
    s = f"{x:.{dec}f}".replace(".", ",").replace("-", "−")
    return "0" if s in ("−0", "−0,0") else s


def pct(a, b):
    return broj(100 * a / max(1, b)) + " %"


def sat(t):
    return f"{int(t // 60)}:{t % 60:04.1f}".replace(".", ",")


def valni_oblik(wav, out):
    import make_demo_m2 as M2
    M2.ff("-i", Path(wav).resolve(), "-filter_complex",
          f"aformat=channel_layouts=mono,compand=gain=4,showwavespic=s={VW_}x{VH_}:colors=0xf4a259",
          "-frames:v", "1", Path(out).resolve())
    return out


def html_val(img, trajanje, oznake):
    m = "".join(f"<i class='m' style='left:{VW_ * a / trajanje - 4:.1f}px;width:{VW_ * (b - a) / trajanje + 8:.1f}px'>"
                f"</i>" for a, b in oznake)
    os_ = "".join(f"<span>{sat(t)}</span>" for t in np.linspace(0, trajanje, 6))
    return (f"<div class='val'><img src='{Path(img).resolve().as_uri()}'>{m}</div>"
            f"<div class='os'>{os_}</div>")


def ass_vrijeme(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_titl(put, redci, oznaci=None):
    """Titl za reprodukciju (1280×720, dolje). `oznaci` = {indeks retka: {riječi koje su ispravljene}} → zeleno."""
    zag = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           "Style: T,Montserrat ExtraBold,36,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,3,10,0,"
           "2,90,90,46,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for i, (a, b, t) in enumerate(redci):
        zelene = (oznaci or {}).get(i, set())
        rijeci = []
        for w in t.split():
            if re.sub(r"[^\w-]", "", w) in zelene:
                rijeci.append("{\\c&H7AC54C&}" + w + "{\\c&HFFFFFF&}")
            else:
                rijeci.append(w)
        ev.append(f"Dialogue: 0,{ass_vrijeme(a)},{ass_vrijeme(b)},T,,0,0,0,,{' '.join(rijeci)}")
    Path(put).write_text(zag + "\n".join(ev) + "\n", encoding="utf-8")
    return put


def oznake_ispravaka(odsjecci, ispravci):
    """{id odsječka: {riječi u Claudeovu tekstu koje se razlikuju od whisperova}}."""
    isp = {str(k): v for k, v in ispravci.items()}
    out = {}
    for s in odsjecci:
        n = isp.get(str(s["id"]))
        if n is None:
            continue
        a, b = _tok(s["tekst"]), _tok(n)
        r = set()
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [x.lower() for x in a], [x.lower() for x in b],
                                                          autojunk=False).get_opcodes():
            if op != "equal":
                r.update(b[j1:j2])
        out[str(s["id"])] = r
    return out


def reprodukcija(rad, d, x, verzija, kartica_png, ime, s_claudeom=False):
    """Dio videa: kartica + valni oblik + klizač + zvuk montaže + titl."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    m = montaza(d, verzija)
    y = izrezi(x, m["cuts"])
    wav = pisi_wav(rad / f"{ime}.wav", y)
    D = len(y) / SR
    ods = d["titl"]["odsjecci"]
    isp = d["titl"]["ispravci"] if s_claudeom else None
    redci = odsjecci_u_videu(ods, m["cuts"], isp)
    oznaci = None
    if s_claudeom:
        po_id = oznake_ispravaka(ods, isp)
        zadrzani = [s for s in ods if s.get("zadrzi", True)]
        oznaci = {i: po_id.get(str(s["id"]), set()) for i, s in enumerate(zadrzani)}
    ass_titl(rad / f"{ime}.ass", redci, oznaci)
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=white:s=4x{VH_ + 16}:r=30[k];"
              f"[bg][k]overlay=x='{VX}+{VW_}*t/{D:.3f}-2':y={VY - 8}:shortest=1,"
              f"subtitles=f={ime}.ass:fontsdir=fonts,fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return m, wav, D, f


def kartice(rad, d, rep):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    zb = d["zbirno"]
    T = d["trajanje"]
    n_pol = len(d["poluglasovi"])
    k = []
    # 0 uvod
    k.append(M4.kartica("POLUGLASOVI I TITL NA PRAVOM SPONTANOM GOVORU", "„Eee” iz zvuka, titl s drugim slušateljem", [
        "Dosad je Shofe bio mjeren uglavnom na čitanom govoru. U M17 je izmjeren na <b>spontanom</b> govoru: "
        "32 min rasprava u Hrvatskom saboru (ParlaSpeech-HR), gdje se priča napamet — s „eee”, „ovaj”, "
        "omaškama i ponavljanjima, kao u autu.",
        "Što slijedi: jedan pravi govor od 48 s <b>dvaput</b> (prije M17 i sada), brojke na svih 32 min, pa titl: "
        "što Claude vidi i što ispravi."], top=TOP))
    # 1 govor i referenca
    ref_img = valni_oblik(rad / "izvor.wav", rad / "val_izvor.png")
    k.append(M4.kartica("JEDAN GOVOR IZ SABORA, 48 S", f"{n_pol} „eee” u 48 sekundi", [
        f"Referentni model (classla w2v-BERT) čuje {n_pol} poluglasova — <b style='color:#ff6b6b'>crveno</b>. "
        "Whisper ih ne zapisuje, nego „eee” prilijepi uz susjednu riječ („Iako” traje 0,7 s), pa ga montaža "
        "prije nije mogla izrezati."],
        extra=html_val(ref_img, T, [(p["s"], p["e"]) for p in d["poluglasovi"]]), top=TOP))
    # 2, 3 pozadine reprodukcija
    for v, m, img in rep:
        cuje = len(m["cuje"])
        if v == "prije":
            nasl = f"{cuje} od {n_pol} „eee” ostaje u videu"
            txt = (f"{VERZIJE[v]}: montaža reže stanke, a „eee” upijen u riječ ostaje. Titl je whisperov, kako je "
                   f"bio prije koraka 7. Video {sat(m['trajanje'])}.")
        else:
            nasl = f"{cuje} od {n_pol} „eee” ostaje u videu" if cuje else f"Svih {n_pol} „eee” izrezano"
            txt = (f"Sada, {VERZIJE[v]}: Shofe čuje „eee” iz zvuka i reže ga i usred riječi; riječ ostaje u titlu. "
                   f"Titl je nakon Claudeova ispravka (zeleno = Claude promijenio). Video {sat(m['trajanje'])}.")
        k.append(M4.kartica("PRIJE" if v == "prije" else "SADA", nasl, [txt],
                            extra=html_val(img, m["trajanje"], [(c["s"], c["e"]) for c in m["cuje"]]), top=TOP))
    # 4 tablica
    def red(naziv, mal, x, opis=""):
        o = zb[x]
        klasa = "ok" if o["cuje_se"] / o["poluglasova"] <= 0.2 else "lose" if o["cuje_se"] / o["poluglasova"] > 0.5 else ""
        return (f"<div class='tr'><span>{naziv}<small>{mal}</small></span><span><b class='{klasa}'>"
                f"{o['cuje_se']} / {o['poluglasova']}</b> ({pct(o['cuje_se'], o['poluglasova'])})</span>"
                f"<span>{o['iz_zvuka_lazno']}</span><span>{o['pokvarenih']}{opis}</span></div>")
    kas = zb["dugo-kaskada"]
    tab = ("<div class='tab'><div class='th'><span>32 MIN SABORA, 64 „EEE”</span><span>ČUJE SE U VIDEU</span>"
           "<span>LAŽNI REZ</span><span>POKVARENA RIJEČ</span></div>"
           "<div class='sk'>REEL (svaki govor svoj projekt, whisper)</div>"
           + red("prije M17", "Shofe 0.99.28", "reel-prije")
           + red("mali model", "zadano, ugrađen (47 kB)", "reel-mali")
           + red("veliki model", "doctor.py --preuzmi poluglas (815 MB)", "reel-veliki")
           + "<div class='sk'>EPIZODA (cijela snimka, Parakeet)</div>"
           + red("prije M17", "Shofe 0.99.28", "dugo-prije")
           + red("mali model", "zadano", "dugo-mali")
           + red("kaskada", f"veliki model samo oko sumnjivih mjesta ({pct(kas['udio'] or 0, 1)} snimke)", "dugo-kaskada")
           + "</div>")
    k.append(M4.kartica("POLUGLASOVI NA SVIH 32 MINUTE", extra=(
        tab + "<p style='font-size:19px;margin-top:6px'>Veliki model traje ~12 s po minuti reela na novijem "
        "procesoru (do ~30 s na starijem); u epizodi gleda samo ~⅓ snimke (u CI-ju "
        f"{broj(kas['s'] / kas['minuta'], 1)} s po minuti) i sam odustane ako bi trajalo predugo. U buci auta "
        "(10 dB) epizoda: 44 % → 19 %. Bez velikog modela sve radi kao s malim.</p>"), top=TOP))
    # 5 titl: što Claude vidi i što napiše
    titl = d["titl"]
    tx = e(titl["transcript_txt"].rstrip())
    tx = re.sub(r"(\[Parakeet:[^\]]*\])", r"<i>\1</i>", tx)
    tx = "\n".join(re.sub(r"^\s+", "", r) for r in tx.splitlines())
    pr = promjene_claudea(titl)
    oc = ocjene_titla(titl)
    lst = "".join(f"<div class='{'ok' if p['ocjena'] == 'ispravljeno' else 'dr'}'><s>{e(p['prije'] or '∅')}</s> → "
                  f"<b>{e(p['poslije'] or '∅')}</b></div>" for p in pr)
    k.append(M4.kartica("TITL: ŠTO CLAUDE VIDI I ŠTO NAPIŠE", extra=(
        "<div class='pr'><div><div class='tko'>ŠTO CLAUDE VIDI (TRANSCRIPT.TXT)</div>"
        f"<div class='tx'>{tx}</div></div>"
        f"<div><div class='tko'>ŠTO NAPIŠE (OPUS 5.5, KORAK 7)</div><div class='lst'>{lst}</div>"
        "<p style='font-size:16px;line-height:1.35;margin-top:8px'><b style='color:#4caf7a'>zeleno</b> = kao "
        "zapisnik Sabora; <b style='color:#f4a259'>žuto</b> = drukčije od zapisnika: Claude je ispravio "
        "govornikove omaške u gramatici („jedan od povjerenstva” → „jedno od povjerenstava”, „lijek … dostupno” → "
        "„dostupan”) i napisao lijek hrvatski (dinutuksimab). "
        f"Prema doslovnom zapisniku: {oc['prije']} → {oc['poslije']} razlika na {oc['rijeci']} riječi; "
        "ostalo su izgovorene poštapalice („evo”, „sad”) koje titl ne mora imati.</p></div></div>"), top=TOP))
    # 6 titl brojke
    k.append(M4.kartica("TITL SPONTANOG GOVORA: 31 MIN, 29 REELOVA", extra=(
        "<div class='niz'><div><b>15,8</b>pogrešnih riječi u minuti — whisper</div>"
        "<div><b>9,6</b>nakon Claudea (M11, bez oznaka)</div>"
        "<div class='zad'><b>7,8</b>nakon Claudea s oznakom drugog slušatelja (Parakeet)</div>"
        "<div><b>~4</b>od toga stvarnih — ostalo zapisnik nije doslovan</div></div>"
        "<div class='kut' style='margin-top:6px'>• <b>Drugi slušatelj:</b> kad je Parakeet na disku (već ga imaš za "
        "epizode), reel ga pusti uz whisper i označi riječi koje su čuli drukčije. Oznaka pogodi ~2 od 3 pogreške."
        "<br>• <b>Zapisnik nije doslovan:</b> 3,3 pogreške u minuti oba motora čuju isto — zapisničar je "
        "„uredio” govor. Cilj iz specifikacije (≤ 2 ispravka na reelu, ~1,6 u minuti) na Saboru se zato ne može ni "
        "pokazati; pravo mjerilo je tvoj reel.<br>• <b>Treći slušatelj (NVIDIA Canary)</b> čuje hrvatski najbolje "
        "(10,0 u minuti), ali Claudeu pomogne samo 0,2–0,4 u minuti za još 1 GB → nije ušao u Shofe.</div>"), top=TOP))
    # 7 probaj
    k.append(M4.kartica("PROBAJ NA SVOM REELU", "Jednom skini veliki model, pa snimi spontano", [
        "1. <b>python doctor.py --preuzmi poluglas</b> (815 MB, jednom). Bez toga radi mali model.",
        "2. Reel koji pričaš napamet (ne čitaš): poslušaj ima li u gotovom videu još „eee” ili je negdje "
        "odrezan dio riječi. Za epizodu iz auta: isto, i koliko je dulje trajala obrada.",
        "3. Titl: koliko si riječi morao ispraviti? Ako mi pošalješ reel i titl koji si odobrio (#38), izmjerit "
        "ću sve ovo na tvom glasu."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + CSS17 % {"x": VX, "y": VY, "w": VW_, "h": VH_, "os": VY + VH_ + 10}
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css)


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or ucitaj()
    x = dekodiraj(ZVUK)
    pisi_wav(rad / "izvor.wav", x)
    rep = []
    for v in ("prije", "veliki"):
        m = montaza(d, v)
        y = izrezi(x, m["cuts"])
        img = valni_oblik(pisi_wav(rad / f"{v}.wav", y), rad / f"val_{v}.png")
        rep.append((v, m, img))
    png = kartice(rad, d, rep)
    dijelovi = []
    for i, (v, _, _) in enumerate(rep):
        _, _, _, f = reprodukcija(rad, d, x, v, png[2 + i], f"rep_{v}", s_claudeom=v != "prije")
        dijelovi.append(f)
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    M2.ff("-i", png[4].resolve(), "-i", png[5].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M17_poluglasovi.png").resolve())
    plan = [("k", png[0], 10.0), ("k", png[1], 11.0), ("k", png[2], 5.0), ("f", dijelovi[0]),
            ("k", png[3], 5.0), ("f", dijelovi[1]), ("k", png[4], 14.0), ("k", png[5], 18.0),
            ("k", png[6], 14.0), ("k", png[7], 11.0)]
    M4.slozi(plan, DEMO / "M17_poluglasovi.mp4", rad, (M4.EW, M4.EH))
    return {"prije": {"trajanje": rep[0][1]["trajanje"], "cuje": len(rep[0][1]["cuje"])},
            "veliki": {"trajanje": rep[1][1]["trajanje"], "cuje": len(rep[1][1]["cuje"])},
            "mali": {"cuje": len(montaza(d, "mali")["cuje"])},
            "titl": ocjene_titla(d["titl"])}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "pripremi":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("paketi", help="mapa s reel-mali, reel-veliki, dugo-mali, dugo-kaskada")
        ap.add_argument("--titl", required=True)
        ap.add_argument("--ispravci", required=True)
        a = ap.parse_args()
        print(pripremi(a.paketi, a.titl, a.ispravci))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("govor")
        ap.add_argument("--izlaz", required=True)
        a = ap.parse_args()
        zvuk(a.govor, a.izlaz)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m17_"))
    rad.mkdir(parents=True, exist_ok=True)
    sazetak = napravi_demo(rad)
    print(json.dumps(sazetak, ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
