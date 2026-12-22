"""HTML grafika (M5.4): HyperFrames renderira kratki odsječak grafike, ffmpeg ga umeće natrag u gotov video.

  python grafika.py instaliraj      Node.js mora postojati (22+); instalira HyperFrames (Apache-2.0) i Chrome za render
  python grafika.py provjera        je li sve spremno (verzije, putanje)
  python grafika.py proba [mapa]    probni render jedne kartice (2 s) → grafika_proba.mp4
  python grafika.py predlosci       10 gotovih predložaka (kartica, recenica, brojac, graf, popis, prije_poslije,
                                    komentar, mobitel, citat, poziv) s varijablama
  python grafika.py pokazi brojac [mapa] [--var broj=350 …] [--velicina 1080x1920] [--trajanje 3]
                                    predložak na probnoj podlozi → predlozak_brojac.png (4 trenutka)

U edit.json je grafika efekt kao i ostali (efekti.py dodaj grafika 0:12-0:15 --html kartica.html):
  {"tip": "grafika", "od", "do", "parametri": {"html": "grafika/kartica.html" ili "<div>…</div>",
   "varijable": {"naslov": "200 eura"}, "pozadina": false}}
ili gotov predložak (efekti.py dodaj brojac 0:12-0:15 --var broj=350 --var jedinica=eura):
  {"tip": "grafika", "parametri": {"predlozak": "brojac", "varijable": {…}, "lice": {x, y, h}}}
Predlošci su u <skill>/predlosci/ (_osnova.html = zajednički CSS/JS, predlosci.json = varijable); boja dolazi
iz stila (boja_isticanja), položaj bira mjesto bez lica unutar sigurnih zona reela.

Dva načina:
  * preko (zadano): HTML se renderira **proziran** (ProRes 4444 s alfom) i ffmpeg ga položi preko gotovog videa.
    Video ispod ostaje netaknut (bez gubitka boje), a komad ne ovisi o ostatku videa, pa se nepromijenjena
    grafika pri sljedećem renderu ne renderira ponovno (predmemorija u _tmp/grafika/).
  * pozadina: HTML dobije taj odsječak gotovog videa kao <video id="pozadina"> (pozadina.mp4) i smije ga
    mijenjati (smanjiti u mobitel, zamutiti iza kartice, podijeliti ekran); rezultat zamijeni taj dio videa.

HTML može biti cijela HyperFrames kompozicija (ima data-composition-id) ili samo komad koji Shofe umota:
korijen #shofe veličine videa, fontovi Montserrat i Anton (č ć š ž đ), window.SHOFE = {sirina, visina,
trajanje, fps, varijable} i CSS varijable --sirina, --visina, --trajanje. Animacije: CSS @keyframes ili
Web Animations; HyperFrames ih vrti po sličicama (svaki render isti).
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

from common import (
    FONTS_DIR,
    SKILL_DIR,
    data_dir,
    die,
    ffmpeg,
    ffprobe,
    find_tool,
    slobodni_ram_gb,
)

HF_VERZIJA = "0.9.104"        # zakucana verzija (isti izgled na svakom računalu); nova = provjera u CI-ju
VERZIJA_KOMADA = 1            # povećaj kad se promijeni omotač → stari komadi u predmemoriji ne vrijede
MAX_GRAFIKA = 20              # po renderu (svaka je jedan ulaz zadnjeg prolaza)
NODE_MIN = 22
ISTODOBNO_MAX = 4             # najviše HyperFrames rendera jednog videa odjednom (M7.3b4c)
RAM_PO_RENDERU_GB = 0.75      # slobodna memorija po istodobnom renderu (Chrome + ffmpeg; reel 1080×1920 ~0,45)
POMAK = 0.25                  # sličice: komad ide ¼ sličice ranije, overlay uzme točno pravu sličicu
FONTOVI = [("Montserrat", 600, "Montserrat-SemiBold.ttf"), ("Montserrat", 800, "Montserrat-ExtraBold.ttf"),
           ("Montserrat", 900, "Montserrat-Black.ttf"), ("Anton", 400, "Anton-Regular.ttf")]
PREDLOSCI_DIR = SKILL_DIR / "predlosci"
ZAJEDNICKE = {"polozaj": {"opis": "gore | sredina | dolje | auto (zadano: mjesto bez lica)"},
              "boja": {"opis": "boja isticanja (#RRGGBB; zadano iz stila)"}}
POLOZAJI = ("gore", "sredina", "dolje", "auto")
DATOTEKE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".css", ".js", ".mjs", ".json", ".ttf", ".otf",
            ".woff", ".woff2", ".mp4", ".webm", ".mov", ".wav", ".mp3"}


class Greska(Exception):
    pass


# ---------------------------------------------------------------- instalacija i pokretanje HyperFramesa
def hf_dir():
    """Gdje je HyperFrames: SHOFE_HYPERFRAMES ili <podaci>/hyperframes (preživi ponovnu instalaciju skilla)."""
    env = os.environ.get("SHOFE_HYPERFRAMES")
    return Path(env) if env else data_dir() / "hyperframes"


def node():
    """(putanja do node, glavna verzija) ili (None, None)."""
    p = find_tool("node")
    if not p and os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
            c = Path(base) / "nodejs" / "node.exe"
            if base and c.exists():
                p = str(c)
                break
    if not p:
        return None, None
    try:
        out = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
        return p, int(out.lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        return p, None


def cli():
    """Ulazna skripta HyperFramesa (pokreće se s node, bez .cmd omotača na Windowsu) ili None."""
    c = hf_dir() / "node_modules" / "hyperframes" / "bin" / "hyperframes.mjs"
    return c if c.exists() else None


def instalirana_verzija():
    pj = hf_dir() / "node_modules" / "hyperframes" / "package.json"
    try:
        return json.loads(pj.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def red_iskljucen(env=None):
    """HYPERFRAMES_RENDER_LOCK=off (usporedni testovi u CI-ju): HyperFrames ne čeka red ni na jednom mjestu."""
    v = ((env if env is not None else os.environ).get("HYPERFRAMES_RENDER_LOCK") or "").strip().lower()
    return v in ("off", "0", "false")


def mjesto_reda(mjesto):
    """Mapa brave za istodobni render broj `mjesto` (M7.3b4c). Mjesto 0 je HyperFramesov zadani red (isti kao
    prije, i za HyperFrames Studio); mjesta 1…3 su vlastite mape u mapi podataka. Isto mjesto dva Shofe posla
    (npr. render reela i render isječka sa stranice) i dalje čekaju jedan drugoga, pa odjednom nikad ne radi više
    od ISTODOBNO_MAX Chromeova za grafiku."""
    return None if not mjesto else hf_dir() / "red" / str(int(mjesto))


def okruzenje(mjesto=0):
    """Varijable okruženja za HyperFrames: bez telemetrije i provjera novih verzija, naš ffmpeg.
    mjesto = mjesto u redu za istodobne rendere (mjesto_reda)."""
    env = dict(os.environ)
    m = mjesto_reda(mjesto)
    if m is not None and not red_iskljucen(env):
        env["HYPERFRAMES_RENDER_LOCK_DIR"] = str(m)
    env.update({"HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1",
                "HYPERFRAMES_SKIP_SKILLS": "1", "HYPERFRAMES_NO_AUTO_INSTALL": "1", "NO_COLOR": "1",
                "HYPERFRAMES_FFMPEG_PATH": ffmpeg(), "HYPERFRAMES_FFPROBE_PATH": ffprobe()})
    if os.environ.get("SHOFE_PREGLEDNIK"):        # vlastiti Chrome/Chromium (npr. bez interneta)
        env["HYPERFRAMES_BROWSER_PATH"] = os.environ["SHOFE_PREGLEDNIK"]
    return env


def _npm(nodep):
    """npm kao (node, npm-cli.js) ako se nađe uz node (Windows instalacija, Linux), inače npm s PATH-a."""
    nd = Path(nodep).resolve().parent
    for c in (nd / "node_modules" / "npm" / "bin" / "npm-cli.js",
              nd.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js"):
        if c.exists():
            return [nodep, str(c)]
    p = shutil.which("npm")
    return [p] if p else None


def stanje():
    """→ (spremno, poruka) za doctor.py i provjeru prije rendera."""
    nodep, major = node()
    if not nodep:
        return False, "Node.js nije instaliran (treba za HTML grafiku; winget install OpenJS.NodeJS.LTS)"
    if major is None or major < NODE_MIN:
        return False, f"Node.js {major} je prestar (treba {NODE_MIN}+; winget install OpenJS.NodeJS.LTS)"
    v = instalirana_verzija()
    if not cli() or not v:
        return False, "HyperFrames nije instaliran (python grafika.py instaliraj)"
    if v != HF_VERZIJA:
        return False, f"HyperFrames {v}, treba {HF_VERZIJA} (python grafika.py instaliraj)"
    return True, f"HyperFrames {v}, Node.js {major} ({hf_dir()})"


def instaliraj(ispis=True):
    nodep, major = node()
    if not nodep or major is None or major < NODE_MIN:
        raise Greska(stanje()[1])
    npm = _npm(nodep)
    if not npm:
        raise Greska("npm nije pronađen (dolazi s Node.js; ponovno instaliraj Node.js LTS)")
    d = hf_dir()
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "package.json").exists():
        (d / "package.json").write_text('{"name": "shofe-hyperframes", "private": true}\n', encoding="utf-8")
    if instalirana_verzija() != HF_VERZIJA:
        if ispis:
            print(f"Instaliram HyperFrames {HF_VERZIJA} u {d} ...")
        # --omit=optional: bez sharpa (njegov libvips je LGPL); HyperFrames radi i bez njega
        r = subprocess.run([*npm, "install", f"hyperframes@{HF_VERZIJA}", "--omit=optional", "--no-audit",
                            "--no-fund", "--loglevel=error", "--save-exact"], cwd=d, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0 or instalirana_verzija() != HF_VERZIJA:
            raise Greska("npm install nije uspio:\n" + "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:]))
    if not os.environ.get("SHOFE_PREGLEDNIK"):
        if ispis:
            print("Provjeravam Chrome za render (prvi put se skine, ~150 MB) ...")
        r = hf(["browser", "ensure"], cwd=d, timeout=900)
        if r.returncode != 0:
            raise Greska("Chrome za HyperFrames nije skinut:\n" + _rep(r))
    ok, msg = stanje()
    if not ok:
        raise Greska(msg)
    return msg


def _rep(r, n=15):
    lines = [x for x in (r.stderr or "").splitlines() + (r.stdout or "").splitlines()
             if x.strip() and not x.startswith("@hf-progress")]
    return "\n".join(lines[-n:])


def hf(args, cwd, timeout=1800, mjesto=0):
    """Pokreni HyperFrames CLI (node hyperframes.mjs …) u mapi `cwd` (mjesto = mjesto u redu, okruzenje)."""
    nodep, _ = node()
    c = cli()
    if not nodep or not c:
        raise Greska(stanje()[1])
    return subprocess.run([nodep, str(c), *map(str, args)], cwd=cwd, env=okruzenje(mjesto), capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)


# ---------------------------------------------------------------- kompozicija
def fps_arg(fps):
    """HyperFrames prima cijeli broj ili razlomak (30000/1001)."""
    f = float(fps)
    if abs(f - round(f)) < 1e-3:
        return str(int(round(f)))
    fr = Fraction(f).limit_denominator(1001)
    return f"{fr.numerator}/{fr.denominator}"


def _f(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def ucitaj_html(spec, proj):
    """parametri.html → (tekst, mapa s datotekama uz HTML ili None). Tekst s '<' je sam HTML."""
    s = str(spec or "").strip()
    if not s:
        raise Greska("grafika nema HTML (parametar html: datoteka ili <div>…</div>)")
    if "<" in s:
        return s, None
    p = Path(s)
    if not p.is_absolute():
        p = Path(proj) / p
    if not p.exists():
        raise Greska(f"HTML grafike ne postoji: {s}")
    return p.read_text(encoding="utf-8"), p.parent


# ---------------------------------------------------------------- gotovi predlošci (M5.5)
def predlosci():
    """{ime: {naziv, opis, trajanje, varijable, primjer, pozadina?}} iz predlosci/predlosci.json."""
    return json.loads((PREDLOSCI_DIR / "predlosci.json").read_text(encoding="utf-8"))


def ime_predloska(ime):
    """'Prije/poslije', 'prije-poslije', 'brojač' → ključ predloška ili None."""
    k = str(ime or "").strip().lower().replace("-", "_").replace("/", "_").replace(" ", "_")
    k = k.translate(str.maketrans("čćšžđ", "ccszd"))
    k = {"kljucna_recenica": "recenica", "cta": "poziv", "poziv_na_akciju": "poziv", "lista": "popis",
         "brojka": "brojac", "telefon": "mobitel", "usporedba": "prije_poslije", "prijeposlije": "prije_poslije"
         }.get(k, k)
    return k if k in predlosci() else None


def html_predloska(ime):
    k = ime_predloska(ime)
    if not k:
        raise Greska(f"nema predloška '{ime}' (postoje: {', '.join(predlosci())})")
    return ((PREDLOSCI_DIR / "_osnova.html").read_text(encoding="utf-8") + "\n" +
            (PREDLOSCI_DIR / f"{k}.html").read_text(encoding="utf-8"))


def provjeri_varijable(ime, var):
    """→ (varijable, [greške]); popise iz teksta 'a|b|c' ostavlja kao tekst (predložak ih sam dijeli)."""
    k = ime_predloska(ime)
    if not k:
        return var, [f"nema predloška '{ime}' (postoje: {', '.join(predlosci())})"]
    meta = predlosci()[k]["varijable"]
    var = dict(var or {})
    gr = []
    for n, m in meta.items():
        if m.get("obavezno") and (var.get(n) in (None, "", [])):
            gr.append(f"predložak {k} treba \"{n}\" ({m.get('opis', '')})")
        if m.get("vrsta") == "popis" and n in var and not isinstance(var[n], (list, str)):
            gr.append(f"\"{n}\" mora biti popis, npr. {m.get('opis', '')}")
    nepoznate = [n for n in var if n not in meta and n not in ZAJEDNICKE]
    if nepoznate:
        gr.append(f"predložak {k} nema varijablu {', '.join(nepoznate)} (ima: {', '.join([*meta, *ZAJEDNICKE])})")
    if "polozaj" in var and str(var["polozaj"]).lower() not in POLOZAJI:
        gr.append(f"polozaj: {', '.join(POLOZAJI)}")
    if "boja" in var and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(var["boja"])):
        gr.append("boja: #RRGGBB, npr. #FF7A00")
    return var, gr


def boje_stila(st):
    """Iz stila za predloške: boja isticanja (ili hook podloga), font."""
    st = st or {}
    b = st.get("boja_isticanja") or st.get("hook_pozadina") or "#FFC21A"
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(b)):
        b = "#FFC21A"
    return {"isticanje": b, "naziv": st.get("naziv", "")}


def izvor(p, proj):
    """Parametri grafike → (HTML tekst, mapa s datotekama ili None): predložak ili Claudeov HTML."""
    if p.get("predlozak"):
        return html_predloska(p["predlozak"]), None
    return ucitaj_html(p.get("html"), proj)


def je_cijela(tekst):
    return "data-composition-id" in tekst


def _js_json(obj):
    """JSON za <script> (bez zatvaranja taga i bez problematičnih znakova)."""
    return (json.dumps(obj, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


def omotaj(fragment, W, H, fps, n, pozadina, varijable, dodatno=None):
    """Komad HTML-a → cijela HyperFrames kompozicija veličine videa, trajanja n sličica.
    dodatno: {stil: {isticanje}, lice: {x, y, h}} → window.SHOFE (predlošci po tome biraju boju i mjesto)."""
    d = n / float(fps)
    ff = "\n".join(f"@font-face{{font-family:'{a}';font-weight:{w};src:url('fonts/{f}')}}" for a, w, f in FONTOVI)
    shofe = {"sirina": W, "visina": H, "trajanje": round(d, 4), "fps": float(fps), "varijable": varijable or {},
             "pozadina": bool(pozadina), **(dodatno or {})}
    vid = (f'  <video id="pozadina" class="clip" src="pozadina.mp4" data-start="0" data-duration="{_f(d)}" '
           f'muted playsinline></video>\n') if pozadina else ""
    return f"""<!doctype html>
<html lang="hr"><head><meta charset="utf-8">
<style>
{ff}
html,body{{margin:0;padding:0;background:transparent;overflow:hidden}}
#shofe{{position:relative;width:{W}px;height:{H}px;overflow:hidden;font-family:'Montserrat',sans-serif;
 --sirina:{W}px;--visina:{H}px;--trajanje:{_f(d)}s}}
#pozadina{{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:cover}}
</style>
<script>window.SHOFE = {_js_json(shofe)};</script>
</head><body>
<div id="shofe" data-composition-id="shofe" data-width="{W}" data-height="{H}" data-fps="{fps_arg(fps)}" data-start="0" data-duration="{_f(d)}">
{vid}{fragment}
</div>
</body></html>
"""


def _datoteke_uz(mapa):
    """Slike, fontovi, CSS … iz mape HTML-a (ne podmape, ne veće od 50 MB) → [(ime, putanja)]."""
    if not mapa:
        return []
    out = []
    for p in sorted(Path(mapa).iterdir()):
        if p.is_file() and p.suffix.lower() in DATOTEKE and p.stat().st_size < 50 * 2 ** 20:
            out.append((p.name, p))
    return out


def _sha(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:12]


def _sha_file(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(2 ** 20), b""):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- vrijeme gotovog videa
def plan(fx, speed, fps, sp_r=None, ukupno=None, stil=None):
    """Grafike iz efekti.plan (vrijeme prije brzine, bez špice) → [{id, s, n, p}] u vremenu gotovog videa:
    s = prva sličica (poravnata), n = broj sličica. Grafika koju bi prekinula uvodna špica završi na njoj."""
    import spica
    out, notes = [], []
    gx = [x for x in fx if x["tip"] in OSOBA_TIPOVI + ("grafika",)]   # iza, pozadina: osoba.py, isti prolaz
    if len(gx) > MAX_GRAFIKA:
        notes.append(f"grafika je {len(gx)}; u videu je prvih {MAX_GRAFIKA}")
        gx = gx[:MAX_GRAFIKA]
    for x in gx:
        s, e = x["s"] / speed, x["e"] / speed
        s0 = s                                              # vrijeme titlova (captions.ass, bez špice)
        if sp_r and sp_r.get("uvod") and s < sp_r["at"] - 1e-6 < e:
            e = sp_r["at"]
            notes.append(f"grafika {x['id']} skraćena: iza nje počinje špica")
        pred = bool(sp_r) and s < sp_r["at"] - 1e-6        # grafika prije uvodne špice ostaje gdje je
        s, e = spica.u_konacno(s, sp_r), (e if pred else spica.u_konacno(e, sp_r))
        k0 = int(round(s * fps))
        n = int(round(e * fps)) - k0
        if ukupno is not None:
            n = min(n, int(round(ukupno * fps)) - k0)
        if n < 2:
            notes.append(f"grafika {x['id']} preskočena: prekratka")
            continue
        kraj = ukupno is not None and k0 + n >= int(round(ukupno * fps)) - 1
        g = {"id": x["id"], "tip": x["tip"], "s": k0 / fps, "k0": k0, "n": n, "p": x["p"],
             "stil": boje_stila(stil), "fps": float(fps), "s0": round(k0 / fps - (s - s0), 4),
             "do_kraja": bool(kraj)}
        if x["tip"] == "klon":
            g.update(_klon_izvor(x, g, speed, fps, sp_r))
        out.append(g)
    return out, notes


def _klon_izvor(x, g, speed, fps, sp_r):
    """Odakle se uzima klon: iz_s0 (vrijeme slike bez titlova/špice) i iz_s (vrijeme gotovog videa, sa špicom).
    Zadano sekundu ranije (klon radi isto što ti, sekundu kasnije); na početku videa sekundu kasnije."""
    import osoba
    import spica
    if x["p"].get("_iz") is not None:
        iz0 = float(x["p"]["_iz"]) / speed
    else:
        iz0 = g["s0"] - osoba.KLON_KASNI
        if iz0 < 0:
            iz0 = g["s0"] + osoba.KLON_KASNI
    iz0 = round(max(0.0, iz0) * fps) / fps
    return {"iz_s0": iz0, "iz_s": round(spica.u_konacno(iz0, sp_r) * fps) / fps}


# ---------------------------------------------------------------- render komada
def _izvuci_pozadinu(video, g, fps, W, H, dst):
    """Taj dio gotovog videa (točno n sličica od sličice k0) → pozadina.mp4 u veličini kompozicije."""
    cmd = [ffmpeg(), "-y", "-v", "error", "-nostdin", "-ss", f"{max(0.0, g['s'] - 0.25 / fps):.4f}", "-i", str(video),
           "-an", "-vf", f"scale={W}:{H}:flags=bicubic,setsar=1", "-frames:v", str(g["n"]), "-r", fps_arg(fps),
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8", "-pix_fmt", "yuv420p", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise Greska(f"pozadina grafike {g['id']} nije izrezana:\n{r.stderr[-800:]}")


def broj_slicica(p):
    r = subprocess.run([ffprobe(), "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().split(",")[0])
    except ValueError:
        return 0


def obrisi_mapu(mapa, pokusaja=20, pauza=0.25):
    """Obriši mapu. Na Windowsu Chrome iz HyperFramesa zna još trenutak držati datoteke nakon što render
    završi (pogotovo kad je laptop zaposlen), pa se pokušava ponovo ~5 s. Vrati True ako je mapa nestala;
    ostatak ne smeta (index.html i fontovi se ionako pišu iznova)."""
    for i in range(pokusaja):
        shutil.rmtree(mapa, ignore_errors=True)
        if not Path(mapa).exists():
            return True
        time.sleep(pauza)
    return False


def radnici():
    """Broj Chromeova po jednom HyperFrames renderu (`-w`): zadano 1, SHOFE_HF_RADNICI = broj ili „auto"
    (HyperFrames sam bira). Mjerenje u CI-ju (M7.3b4, 4 pokretanja): na Windowsu je jedna grafika s `-w 1`
    uvijek brža od „auto" (test 8–10 naspram 11–12 s, reel 22–30 naspram 27–34 s), na Linuxu jednaka; a kad
    više rendera ide istodobno, jedan Chrome po renderu bolje dijeli jezgre (M7.3b4c)."""
    v = (os.environ.get("SHOFE_HF_RADNICI") or "").strip().lower()
    if v == "auto":
        return "auto"
    if v.isdigit() and int(v) > 0:
        return str(min(int(v), 16))
    return "1"


def istodobno(k, jezgre=None, ram_gb=-1.0):
    """Koliko od k HyperFrames rendera jednog videa ide odjednom (M7.3b4c): najviše ISTODOBNO_MAX, najviše dva
    po logičkoj jezgri (Chrome pri snimanju sličica većinom čeka: na 2 vCPU tri reel grafike odjednom 67 → 48 s,
    dvije 55 s) i ne više nego što stane u slobodnu memoriju (RAM_PO_RENDERU_GB po renderu; izmjereno ~0,45).
    SHOFE_HF_ISTODOBNO = broj (1 = jedan po jedan, kao prije)."""
    if k <= 1:
        return max(0, k)
    v = (os.environ.get("SHOFE_HF_ISTODOBNO") or "").strip()
    if v.isdigit() and int(v) > 0:
        return min(k, int(v), 16)
    j = jezgre if jezgre is not None else (os.cpu_count() or 1)
    n = min(k, ISTODOBNO_MAX, max(1, 2 * j))
    ram = slobodni_ram_gb() if ram_gb == -1.0 else ram_gb
    if ram is not None:
        n = min(n, max(1, int(ram // RAM_PO_RENDERU_GB)))
    return max(1, n)


def render_args(tmp, fps, pozadina):
    """Argumenti za `hyperframes render`. Bez `--no-wait`: HyperFrames dopušta jedan render po korisniku
    odjednom, pa drugi render (drugi Shofe posao, HyperFrames Studio, usporedni testovi) pričeka svoj red
    umjesto da padne s „Another render is running" (M7.3b3)."""
    args = ["render", ".", "-o", str(tmp), "-f", fps_arg(fps), "--quiet", "--frames-cache-dir", "off"]
    if pozadina:
        args += ["--format", "mp4", "-q", "delivery", "--video-frame-format", "png"]
    else:
        args += ["--format", "mov"]
    w = radnici()
    if w:
        args += ["-w", w]
    return args


def pripremi(proj, g, W, H, fps, video=None, ispis=False, mjesto=0):
    """Jedna grafika → _tmp/grafika/<ključ>.mov (proziran) ili .mp4 (s pozadinom). Vraća (putanja komada, nov).
    video = gotov video (za način s pozadinom); mjesto = mjesto u redu kad ih ide više odjednom (pripremi_sve)."""
    proj = Path(proj)
    d = proj / "_tmp" / "grafika"
    d.mkdir(parents=True, exist_ok=True)
    p = g["p"]
    tekst, mapa = izvor(p, proj)
    pozadina = bool(p.get("pozadina"))
    var = p.get("varijable") or {}
    if isinstance(var, str):
        try:
            var = json.loads(var)
        except ValueError:
            raise Greska(f"grafika {g['id']}: varijable nisu JSON")
    extra = _datoteke_uz(mapa)
    bg_hash = None
    work = d / f"_rad_{g['id']}"
    obrisi_mapu(work)
    work.mkdir(parents=True, exist_ok=True)
    if pozadina:
        if not video:
            shutil.rmtree(work, ignore_errors=True)
            raise Greska(f"grafika {g['id']} s pozadinom treba gotov video")
        _izvuci_pozadinu(video, g, fps, W, H, work / "pozadina.mp4")
        bg_hash = _sha_file(work / "pozadina.mp4")
    dodatno = {"stil": g.get("stil") or boje_stila(None), "lice": p.get("lice")}
    if g.get("titl") and not pozadina:      # mjesto za titlove (M5.10a): predložak ne ide u taj pojas
        dodatno["titl"] = g["titl"]
    key = _sha(tekst, var, dodatno, [W, H, fps_arg(fps), g["n"], pozadina], bg_hash,
               [[n, f.stat().st_size, int(f.stat().st_mtime)] for n, f in extra], VERZIJA_KOMADA, HF_VERZIJA)
    out = d / f"grafika_{key}{'.mp4' if pozadina else '.mov'}"
    if out.exists() and out.stat().st_size > 0:
        shutil.rmtree(work, ignore_errors=True)
        return out, False
    (work / "fonts").mkdir(exist_ok=True)
    for _, _, f in FONTOVI:
        shutil.copy2(FONTS_DIR / f, work / "fonts" / f)
    for n, f in extra:
        shutil.copy2(f, work / n)
    page = tekst if je_cijela(tekst) else omotaj(tekst, W, H, fps, g["n"], pozadina, var, dodatno)
    if je_cijela(tekst):  # vlastita kompozicija: varijable i podaci ipak dostupni kao window.SHOFE
        shofe = {"sirina": W, "visina": H, "trajanje": round(g["n"] / float(fps), 4), "fps": float(fps),
                 "varijable": var, "pozadina": pozadina, **dodatno}
        page = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + f"<script>window.SHOFE = {_js_json(shofe)};</script>",
                      page, count=1)
    (work / "index.html").write_text(page, encoding="utf-8")
    tmp = d / f"_{g['id']}_{out.name}"      # dvije iste grafike (isti ključ) odjednom ne pišu u istu datoteku
    args = render_args(tmp, fps, pozadina)
    if ispis:
        print(f"  grafika {g['id']}: HyperFrames renderira {g['n']} sličica"
              f"{' (s pozadinom)' if pozadina else ''} ...")
    r = hf(args, cwd=work, mjesto=mjesto)
    if r.returncode != 0 or not tmp.exists():
        raise Greska(f"HyperFrames nije renderirao grafiku {g['id']} (izlazni kod {r.returncode}); "
                     f"HTML je u {work}:\n{_rep(r)}")
    tmp.replace(out)
    obrisi_mapu(work)       # Windows: Chrome zna još trenutak držati datoteke (ostatak ne smeta, M7.3b3)
    return out, True


def pripremi_sve(proj, gs, W, H, fps, video=None, ispis=False):
    """Sve HTML grafike (HyperFrames) jednog videa → {id: (komad, nov) ili iznimka} (M7.3b4c). Do istodobno()
    rendera odjednom, svaki s jednim Chromeom i svojim mjestom u redu; prije je išla jedna za drugom (render
    male grafike je uglavnom stalni trošak pokretanja Chromea, a snimanje sličica je jednonitno). Iznimka jedne
    grafike ne zaustavlja ostale; pozivatelj odluči (render pada, okviri za titlove samo napomena)."""
    gs = [g for g in gs if treba_hyperframes(g)]
    n = istodobno(len(gs))
    rez = {}
    if not gs:
        return rez
    slobodna = list(range(n))
    brava = threading.Lock()

    def jedna(g):
        with brava:
            m = slobodna.pop(0)
        try:
            return pripremi(proj, g, W, H, fps, video=video, ispis=ispis, mjesto=m)
        except (Greska, subprocess.TimeoutExpired, OSError) as ex:
            return ex
        finally:
            with brava:
                slobodna.append(m)

    t0 = time.perf_counter()
    if n <= 1:
        for g in gs:
            rez[g["id"]] = jedna(g)
    else:
        with ThreadPoolExecutor(n) as ex:
            for g, r in zip(gs, ex.map(jedna, gs)):
                rez[g["id"]] = r
    novih = sum(1 for r in rez.values() if isinstance(r, tuple) and r[1])
    if ispis and novih > 1:
        print(f"  grafika: {novih} renderirano za {time.perf_counter() - t0:.0f} s "
              f"({min(n, novih)} odjednom)")
    return rez


def _gotova(gotovo, g):
    """Rezultat iz pripremi_sve za grafiku g (iznimka se baci), ili None ako je nema."""
    r = (gotovo or {}).get(g["id"])
    if isinstance(r, BaseException):
        raise r
    return r


def graf(gp, fps, Wo, Ho, W, H):
    """Filteri: komadi grafike (ulazi 1…n) preko gotovog videa (ulaz 0) → [v]."""
    g_, prev = [], "[0:v]"
    for i, (g, _) in enumerate(gp, start=1):
        t0 = g["s"] - POMAK / fps
        sc = f",scale={Wo}:{Ho}" if (Wo, Ho) != (W, H) else ""
        lab = f"[g{i}]"
        g_.append(f"[{i}:v]setpts=PTS-STARTPTS+{_f(t0)}/TB{sc}{lab}")
        en = f"between(t,{_f(t0)},{_f(t0 + g['n'] / fps - 1e-4)})"
        nxt = f"[v{i}]" if i < len(gp) else "[v]"
        g_.append(f"{prev}{lab}overlay=0:0:format=auto:eof_action=repeat:repeatlast=1:enable='{en}'{nxt}")
        prev = nxt
    g_[-1] = g_[-1][:-3] + ",format=yuv420p[v]"
    return g_


OSOBA_TIPOVI = ("iza", "pozadina", "klon")   # efekti s maskom osobe (osoba.py), ne trebaju HyperFrames
FAZE = (("pozadina",), ("klon",))       # redom: nova pozadina, klon (stoji na novoj pozadini), pa sve ostalo


def faze(gx):
    """Grafike po prolazima: pozadine, klonovi, ostalo (tekst i grafika iza osobe stoje ispred nove pozadine)."""
    out = [[g for g in gx if g.get("tip") in f] for f in FAZE]
    out.append([g for g in gx if not any(g.get("tip") in f for f in FAZE)])
    return out


def treba_hyperframes(g):
    return g.get("tip") not in OSOBA_TIPOVI


def treba_cisto(fx):
    """Ima li efekata s maskom osobe (render tada zapiše i sliku bez titlova, za masku)."""
    return any(x["tip"] in OSOBA_TIPOVI or (x["tip"] == "grafika" and (x.get("p") or {}).get("iza")
                                            and not (x.get("p") or {}).get("pozadina")) for x in fx or [])


def _komad(proj, g, out, W, H, fps, ispis, napomene, cisto=None, gotovo=None):
    """Jedna grafika → (komad, nov) ili None (napomena). iza/pozadina iz osoba.py; grafika --iza: HyperFrames
    komad pa osoba ispred grafike."""
    import osoba
    try:
        if g.get("tip") == "iza":
            return osoba.komad(proj, g, out, W, H, fps, ispis=ispis, cisto=cisto)
        if g.get("tip") == "pozadina":
            return osoba.komad_pozadine(proj, g, out, W, H, fps, ispis=ispis, cisto=cisto)
        if g.get("tip") == "klon":
            return osoba.komad_klona(proj, g, out, W, H, fps, ispis=ispis, cisto=cisto)
    except osoba.Greska as ex:
        ime = {"iza": "tekst iza osobe", "pozadina": "pozadina", "klon": "klon"}[g["tip"]]
        napomene.append(f"! {ime} {g['id']} nije u videu: {ex}")
        return None
    f, nov = _gotova(gotovo, g) or pripremi(proj, g, W, H, fps, video=out, ispis=ispis)
    if g["p"].get("iza") and not g["p"].get("pozadina"):
        try:
            f2, nov2 = osoba.komad_grafike_iza(proj, g, out, f, W, H, fps, ispis=ispis, cisto=cisto)
            return f2, nov or nov2
        except osoba.Greska as ex:
            napomene.append(f"! grafika {g['id']} je preko osobe (ne iza): {ex}")
    return f, nov


def umetni(proj, gx, out, W, H, fps, preset="veryfast", crf=18, ispis=True, cisto=None, vec_nove=()):
    """Svaka grafika: komad (HyperFrames ili maska osobe, predmemorija), pa ffmpeg prolaz koji ih položi preko
    gotovog videa `out` (zvuk se samo kopira). Nova pozadina ide u prvi prolaz, sve ostalo u drugi, pa tekst i
    grafika iza osobe stoje ispred nove pozadine. cisto = ista slika bez titlova (render), za masku osobe.
    vec_nove = imena komada koje je ovaj render već renderirao (okviri za titlove) — broje se kao nove.
    Vraća popis linija za ispis."""
    proj, out = Path(proj), Path(out)
    (proj / "_tmp" / "grafika").mkdir(parents=True, exist_ok=True)
    svi, novi, napomene = [], 0, []
    for faza in faze(gx):
        if not faza:
            continue
        gp = []
        gotovo = pripremi_sve(proj, faza, W, H, fps, video=out, ispis=ispis)    # HyperFrames: više odjednom
        for g in faza:
            r = _komad(proj, g, out, W, H, fps, ispis, napomene, cisto=cisto, gotovo=gotovo)
            if r is None:
                continue
            f, nov = r
            k = broj_slicica(f)
            if k < g["n"]:
                raise Greska(f"grafika {g['id']}: komad ima {k} sličica, treba {g['n']}")
            gp.append((g, f))
            novi += bool(nov or f.name in vec_nove)
        if gp:
            _polozi(proj, gp, out, W, H, fps, preset, crf)
            svi += gp
    if not svi:
        return napomene
    keep = {f.name for _, f in svi}
    for old in (proj / "_tmp" / "grafika").glob("grafika_*.*"):   # komadi maknutih ili promijenjenih grafika
        if old.name not in keep and not _u_manifestu(proj, old.name):
            old.unlink()
    _zapisi_manifest(proj, out, svi, fps)
    svi.sort(key=lambda x: x[0]["s"])
    return [f"Grafika: {len(svi)} ({', '.join(g['id'] for g, _ in svi)}; renderirao {novi}, "
            f"{len(svi) - novi} iz predmemorije)", *napomene]


def _polozi(proj, gp, out, W, H, fps, preset, crf):
    """Jedan ffmpeg prolaz: komadi gp preko gotovog videa out (zamijeni ga)."""
    from common import filter_script_args, video_info
    info = video_info(out)
    Wo, Ho = info["w"], info["h"]
    fc = proj / "_tmp" / "graf_grafika.txt"
    fc.write_text(";\n".join(graf(gp, fps, Wo, Ho, W, H)), encoding="utf-8")
    tmp = out.with_name(out.stem + "_grafika" + out.suffix)
    ins = []
    for _, f in gp:
        ins += ["-i", f.relative_to(proj).as_posix()]
    import napredak
    napredak.faza("Umećem HTML grafiku", info.get("dur"), izlaz=tmp, raspon=(0.85, 0.97))
    cmd = [ffmpeg(), "-y", "-v", "error", "-nostdin", *napredak.ffmpeg_args(), "-i", out.relative_to(proj).as_posix(), *ins,
           *filter_script_args(fc.relative_to(proj).as_posix()), "-map", "[v]", "-map", "0:a?", "-c:a", "copy",
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-profile:v", "high",
           "-r", fps_arg(fps), "-movflags", "+faststart", tmp.relative_to(proj).as_posix()]
    r = subprocess.run(cmd, cwd=proj, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not tmp.exists():
        raise Greska(f"grafika nije umetnuta (ffmpeg, izlazni kod {r.returncode}):\n{r.stderr[-1500:]}")
    tmp.replace(out)


def _manifest_path(proj):
    return Path(proj) / "_tmp" / "grafika" / "zadnje.json"


def _zapisi_manifest(proj, out, gp, fps):
    data = {"video": Path(out).name, "fps": float(fps),
            "grafike": [{"id": g["id"], "s": g["s"], "n": g["n"], "komad": f.name,
                         "pozadina": bool(g["p"].get("pozadina")) or g.get("tip") == "klon"} for g, f in gp]}
    _manifest_path(proj).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _u_manifestu(proj, name):
    try:
        m = json.loads(_manifest_path(proj).read_text(encoding="utf-8"))
        return any(x["komad"] == name for x in m.get("grafike", []))
    except (OSError, ValueError, KeyError):
        return False


# ---------------------------------------------------------------- gdje grafika stoji (za titlove, M5.10a)
OKVIR_KORAK = 0.2      # s između izmjerenih sličica komada
OKVIR_ALFA = 128       # piksel grafike: neprozirnost iznad pola (sjena kartice nije kartica)
OKVIR_VIDLJIVO = 0.5   # sličice na kojima je vidljiva barem polovica najveće površine grafike
VERZIJA_OKVIRA = 2     # povećaj kad se promijeni mjerenje → okviri.json se mjeri ponovno
OKVIR_UDIO = 0.3       # piksel je grafika kad je neproziran na barem 30 % tih sličica (ulaz kartice odozdo ne)


def _okviri_path(proj):
    return Path(proj) / "_tmp" / "grafika" / "okviri.json"


def okvir_komada(f, W, H, fps):
    """Prozirni komad grafike → (x0, y0, x1, y1) u pikselima videa ili None (prazan).
    Mjeri alfu sličica svakih OKVIR_KORAK s (¼ veličine); piksel pripada grafici kad je neproziran na barem
    OKVIR_UDIO sličica na kojima se grafika vidi — ulaz i izlaz (kartica klizi odozdo, ista površina) ne povećaju
    okvir, a riječ ključne rečenice koja se pojavi kasnije ipak uđe."""
    import numpy as np
    aw, ah = max(2, W // 4 // 2 * 2), max(2, H // 4 // 2 * 2)
    cmd = [ffmpeg(), "-v", "error", "-nostdin", "-i", str(f), "-an",
           "-vf", f"fps={1 / OKVIR_KORAK:g},alphaextract,scale={aw}:{ah}:flags=area",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (aw * ah)
    if n == 0:
        return None
    a = np.frombuffer(raw[:n * aw * ah], np.uint8).reshape(n, ah, aw) >= OKVIR_ALFA
    pov = a.reshape(n, -1).sum(1)
    if pov.max() < 4:
        return None
    vid = a[pov >= OKVIR_VIDLJIVO * pov.max()]
    m = vid.mean(0) >= OKVIR_UDIO
    ys, xs = np.nonzero(m)
    sx, sy = W / aw, H / ah
    return (round(float(xs.min()) * sx), round(float(ys.min()) * sy),
            round(float(xs.max() + 1) * sx), round(float(ys.max() + 1) * sy))


def okviri(proj, gx, W, H, fps, ispis=False):
    """Prozirne HTML grafike (ne s pozadinom videa) → ({id: (x0, y0, x1, y1)}, napomene, {nova imena komada}).
    Komad se renderira odmah (predmemorija; render ga poslije samo umetne), okvir se pamti u okviri.json."""
    proj = Path(proj)
    out, notes, nova = {}, [], set()
    hg = [g for g in gx if treba_hyperframes(g) and not g["p"].get("pozadina")]
    if not hg:
        return out, notes, nova
    ok, msg = stanje()
    if not ok:
        return out, notes, nova
    fp = _okviri_path(proj)
    try:
        mem = json.loads(fp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mem = {}
    novo = {}
    gotovo = pripremi_sve(proj, hg, W, H, fps, ispis=ispis)       # više odjednom (M7.3b4c)
    for g in hg:
        try:
            f, nov = _gotova(gotovo, g)
        except (Greska, subprocess.TimeoutExpired, OSError) as ex:
            notes.append(f"titlovi ne zaobilaze grafiku {g['id']}: {str(ex).splitlines()[0]}")
            continue
        kl = f"{f.name}|{VERZIJA_OKVIRA}"
        o = mem[kl] if kl in mem else okvir_komada(f, W, H, fps)
        novo[kl] = o
        if nov:
            nova.add(f.name)
        if o:
            out[g["id"]] = tuple(o)
    zive = {p.name for p in (proj / "_tmp" / "grafika").glob("grafika_*.*")}
    mem = {k: v for k, v in mem.items() if k.split("|")[0] in zive}
    mem.update(novo)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(mem), encoding="utf-8")
    return out, notes, nova


# ---------------------------------------------------------------- jedna sličica (--kadar, pokazi)
def za_sliku(proj, gx, t, W, H, fps):
    """Grafika vidljiva u trenutku t gotovog videa → (komad, indeks sličice) ili (None, poruka).
    Prozirna se renderira odmah ako je nema; ona s pozadinom samo iz zadnjeg rendera."""
    g = next((g for g in gx if g["s"] - 1e-6 <= t < g["s"] + g["n"] / fps - 1e-6), None)
    if not g:
        return None, None
    j = max(0, min(g["n"] - 1, math.floor((t - g["s"]) * fps + POMAK + 1e-6)))
    if g.get("tip") in OSOBA_TIPOVI and g.get("tip") != "klon":    # tekst iza osobe, nova pozadina: maska iz same slike (na_sliku)
        return (("osoba", g), j), None
    if g["p"].get("pozadina") or g.get("tip") == "klon":   # komad treba druge dijelove videa: iz zadnjeg rendera
        try:
            m = json.loads(_manifest_path(proj).read_text(encoding="utf-8"))
            x = next(x for x in m["grafike"] if x["id"] == g["id"] and abs(x["s"] - g["s"]) < 1e-3
                     and x["n"] == g["n"])
            f = Path(proj) / "_tmp" / "grafika" / x["komad"]
            if f.exists():
                return (f, j), None
        except (OSError, ValueError, KeyError, StopIteration):
            pass
        sto = "klon" if g.get("tip") == "klon" else "grafika"
        return None, f"{sto} {g['id']}{'' if sto == 'klon' else ' (s pozadinom)'} vidi se na slici tek nakon rendera"
    try:
        f, _ = pripremi(proj, g, W, H, fps)
    except Greska as ex:
        return None, str(ex)
    if g["p"].get("iza"):
        return (("grafika_iza", g, f), j), None
    return (f, j), None


def na_sliku(png, komad, j, cwd, cisto=None):
    """Sličica j komada grafike preko PNG-a (ista veličina) → isti PNG. komad ('osoba', g) = tekst iza osobe ili
    nova pozadina; ('grafika_iza', g, f) = HTML grafika iza osobe."""
    if isinstance(komad, tuple):
        import osoba
        g = komad[1]
        fps = g.get("fps") or 30
        try:
            if komad[0] == "grafika_iza":
                return osoba.grafika_iza_na_sliku(png, komad[2], j, cwd, g.get("s0", g["s"]) + j / float(fps), fps,
                                                  cisto=cisto)
            return osoba.na_sliku(png, g, j, fps, proj=cwd, cisto=cisto)
        except osoba.Greska:
            return False
    from PIL import Image
    png = Path(png)
    with Image.open(png) as im:
        w, h = im.size
    tmp = png.with_name("_g_" + png.name)
    cmd = [ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", png.name, "-i", str(Path(komad).resolve()),
           "-filter_complex", f"[1:v]select='eq(n,{j})',setpts=PTS-STARTPTS,scale={w}:{h}[g];"
                              f"[0:v][g]overlay=0:0:format=auto",
           "-frames:v", "1", tmp.name]
    r = subprocess.run(cmd, cwd=png.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0 and tmp.exists():
        tmp.replace(png)
        return True
    return False


# ---------------------------------------------------------------- naredbe
PROBA = """<div class="kartica">
  <div class="mali">Shofe grafika</div>
  <div class="veliki">Čćšžđ <span id="broj">0</span> eura</div>
</div>
<style>
.kartica{position:absolute;left:8%;right:8%;top:30%;padding:4% 5%;border-radius:28px;background:rgba(255,255,255,.94);
 color:#111;box-shadow:0 10px 40px rgba(0,0,0,.35);animation:ulaz .45s cubic-bezier(.2,.9,.3,1.2) both}
.mali{font-weight:600;font-size:calc(var(--sirina)*0.035);color:#FF7A00;text-transform:uppercase;letter-spacing:.06em}
.veliki{font-weight:900;font-size:calc(var(--sirina)*0.085);line-height:1.05}
@keyframes ulaz{from{transform:translateY(40%) scale(.9);opacity:0}to{transform:none;opacity:1}}
</style>
<script>document.getElementById('broj').textContent = (window.SHOFE.varijable.broj || '200');</script>
"""


def cmd_proba(mapa):
    mapa = Path(mapa or ".").resolve()
    mapa.mkdir(parents=True, exist_ok=True)
    g = {"id": "proba", "s": 0.0, "n": 60, "p": {"html": PROBA, "varijable": {"broj": "200"}}}
    import time
    t0 = time.time()
    f, _ = pripremi(mapa, g, 540, 960, 30, ispis=True)
    dst = mapa / "grafika_proba.mp4"
    cmd = [ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x3a6ea5:s=540x960:r=30:d=2", "-i", str(f),
           "-filter_complex", "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p", "-frames:v", "60", str(dst)]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"Probna grafika: {dst} ({time.time() - t0:.1f} s)")


def cmd_predlosci():
    import ljuska
    print("Gotovi predlošci HTML grafike (efekti.py projekt dodaj IME 0:12-0:15 --var kljuc=vrijednost …):")
    for k, m in predlosci().items():
        tr = m.get("trajanje") or []
        print(f"\n  {k:<14} {m['opis']}" + (f"  [{tr[0]:g}–{tr[1]:g} s]" if len(tr) == 2 else "")
              + ("  (s pozadinom)" if m.get("pozadina") else ""))
        for n, v in m["varijable"].items():
            print(f"      {n + (' *' if v.get('obavezno') else ''):<16} {v.get('opis', '')}")
        print(f"      primjer: {ljuska.var_argumenti(m.get('primjer', {}))}")
    print("\n  Svi: polozaj (gore | sredina | dolje | auto = mjesto bez lica), boja (#RRGGBB, zadano iz stila). "
          "* = obavezno. Popis: \"stavke=a|b|c\"; stupci grafa: \"stupci=Stara:1200|Nova:350\".")


LICE_PROBE = {"x": 0.5, "y": 0.34, "h": 0.15}


def _podloga(dst, W, H, lice=LICE_PROBE):
    """Probna podloga: tamni gradijent + siva „glava" na mjestu lica (da se vidi gdje predložak sjeda)."""
    import numpy as np
    from PIL import Image, ImageDraw
    k = np.linspace(0, 1, H)[:, None]
    rgb = np.stack([58 + 40 * k, 84 + 20 * k, 110 - 30 * k], axis=-1).repeat(W, axis=1)
    im = Image.fromarray(rgb.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    fh = lice["h"] * H
    cx, cy = lice["x"] * W, lice["y"] * H
    d.ellipse([cx - fh * 0.42, cy - fh * 0.6, cx + fh * 0.42, cy + fh * 0.6], fill=(205, 170, 150))
    d.rectangle([cx - fh * 0.9, cy + fh * 0.9, cx + fh * 0.9, H], fill=(60, 60, 70))
    for y0 in (0.80, 0.86):   # titlovi
        d.rounded_rectangle([W * 0.18, H * y0, W * 0.82, H * y0 + H * 0.045], radius=12, fill=(240, 240, 240))
    im.save(dst)


def cmd_pokazi(ime, mapa, varijable, velicina, trajanje, fps=30, var=None):
    k = ime_predloska(ime)
    if not k:
        raise Greska(f"nema predloška '{ime}' (postoje: {', '.join(predlosci())})")
    meta = predlosci()[k]
    import ljuska
    try:
        dod, napomena = ljuska.varijable(varijable or None, var)
    except ValueError as ex:
        raise Greska(str(ex))
    if napomena:
        print(napomena)
    var = dict(meta.get("primjer") or {}, **dod)
    var, gr = provjeri_varijable(k, var)
    if gr:
        raise Greska("; ".join(gr))
    W, H = (int(x) for x in str(velicina).lower().split("x"))
    mapa = Path(mapa or ".").resolve()
    mapa.mkdir(parents=True, exist_ok=True)
    tmp = mapa / "_tmp"
    tmp.mkdir(exist_ok=True)
    n = int(round(trajanje * fps))
    _podloga(tmp / "podloga.png", W, H)
    poz = bool(meta.get("pozadina"))
    vid = tmp / "podloga.mp4"
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-loop", "1", "-i", str(tmp / "podloga.png"), "-frames:v", str(n),
                    "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(vid)],
                   check=True, capture_output=True)
    g = {"id": k, "s": 0.0, "n": n, "p": {"predlozak": k, "varijable": var, "pozadina": poz, "lice": LICE_PROBE},
         "stil": boje_stila(None)}
    f, _ = pripremi(mapa, g, W, H, fps, video=vid, ispis=True)
    from PIL import Image, ImageDraw, ImageFont
    js = [int(n * x) for x in (0.08, 0.35, 0.7)] + [n - 4]
    slike = []
    for j in js:
        png = tmp / f"_p{j}.png"
        if poz:
            fc = f"[0:v]select='eq(n,{j})'"
            ins = ["-i", str(f)]
        else:
            fc = f"[1:v]select='eq(n,{j})',setpts=PTS-STARTPTS[g];[0:v][g]overlay=0:0:format=auto"
            ins = ["-i", str(tmp / "podloga.png"), "-i", str(f)]
        subprocess.run([ffmpeg(), "-y", "-v", "error", *ins, "-filter_complex", fc, "-frames:v", "1", str(png)],
                       check=True, capture_output=True)
        slike.append(Image.open(png).convert("RGB"))
    sw = 360 if H >= W else 480
    sh = int(round(sw * H / W))
    ploca = Image.new("RGB", (sw * 4 + 50, sh + 50), (24, 24, 26))
    d = ImageDraw.Draw(ploca)
    try:
        font = ImageFont.truetype(str(FONTS_DIR / "Montserrat-ExtraBold.ttf"), 20)
    except OSError:
        font = None
    for i, (im, j) in enumerate(zip(slike, js)):
        ploca.paste(im.resize((sw, sh)), (10 + i * (sw + 10), 40))
        d.text((10 + i * (sw + 10), 10), f"{k} · {j / fps:.2f} s", fill=(255, 255, 255), font=font)
    dst = mapa / f"predlozak_{k}.png"
    ploca.save(dst)
    print(f"Predložak {k}: {dst}")
    return dst


def main():
    ap = argparse.ArgumentParser(description="HTML grafika (HyperFrames)")
    ap.add_argument("naredba", help="instaliraj | provjera | proba | predlosci | pokazi")
    ap.add_argument("mapa", nargs="?", help="proba: mapa; pokazi: ime predloška")
    ap.add_argument("mapa2", nargs="?", help="pokazi: mapa za sliku")
    ap.add_argument("--var", action="append", default=None, metavar="KLJUC=VRIJEDNOST")
    ap.add_argument("--varijable", default=None, help="stari oblik (JSON); u PowerShellu 5.1 bolje --var")
    ap.add_argument("--velicina", default="1080x1920")
    ap.add_argument("--trajanje", type=float, default=3.0)
    import ljuska
    a = ap.parse_args(ljuska.spoji_raspolovljeno(sys.argv[1:]))
    try:
        if a.naredba == "predlosci":
            cmd_predlosci()
        elif a.naredba in ("pokazi", "pokaži"):
            if not a.mapa:
                die("koji predložak? (python grafika.py predlosci)")
            if not stanje()[0]:
                die(stanje()[1])
            cmd_pokazi(a.mapa, a.mapa2, a.varijable, a.velicina, a.trajanje, var=a.var)
        elif a.naredba == "instaliraj":
            print(instaliraj())
        elif a.naredba == "provjera":
            ok, msg = stanje()
            print(("[OK] " if ok else "[!!] ") + msg)
            sys.exit(0 if ok else 1)
        elif a.naredba == "proba":
            cmd_proba(a.mapa)
        else:
            die(f"nepoznata naredba '{a.naredba}' (instaliraj, provjera, proba, predlosci, pokazi)")
    except Greska as ex:
        die(str(ex))
    except subprocess.TimeoutExpired:
        die("HyperFrames predugo radi (prekinuto)")


if __name__ == "__main__":
    main()
