"""Demo za pregled prekretnice M18 (brzina do prvog prijedloga, isječci na spontanom govoru, govornik i titl na
pravom razgovoru s preklapanjem) → demo/.

  python tests/make_demo_m18.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m18.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m18.py zvuk AMI GOV --izlaz MAPA   (CI, demo_m18.yml) izbor isječka → Opus + podaci → log
  python tests/make_demo_m18.py uvoz LOG                    log posla → tests/fixtures/demo_m18/

Sve u demu je PRAVI razgovor i PRAVI rezultat alata, spremljen u tests/fixtures/demo_m18/:
- zvuk: isječak sastanka AMI Meeting Corpus (ES2002a, četiri osobe, Mix-Headset; CC BY 4.0), izrezan u CI-ju
  (`demo_m18.yml`) jer poslužitelj AMI-ja iz agentova okruženja nije dostupan;
- riječi s vremenom i pravim govornikom iz ručnih oznaka AMI-ja (kao „savršene riječi” u mjerenju M18.4b3b —
  titl ovdje ne ovisi o tome koliko dobro whisper čuje engleski);
- govornici: govornici.py (Shofe 0.99.48, bez --broj) na cijelom sastanku, u CI-ju.
Isječak bira `izaberi` (u CI-ju, na cijelom sastanku): ~50 s u kojem titl prije (0.99.45, bez govornika) miješa
ljude, a sada (0.99.48) ne — i Shofe pritom čuje prave govornike. To je najbolji dio sastanka, ne prosjek: prosjek
je na kartici s brojkama (mjerenje svih četiri sastanka, `govornici.yml` posao `ami`, run 49204218780).

Titl se računa ovdje istim kodom kao proizvod (`govornici.assign_words`, `titlovi.group_words`, `titlovi.retci_titla`,
vrijeme kao `titlovi.make_cues`). „Prije” = iste riječi bez govornika (titl do 0.99.45 nije gledao govornika).

Što nastaje:
  demo/M18_govornici.mp4   kartice (brzina, isječci Sabora, govornik na AMI-ju) + isti isječak razgovora dvaput
                           (prije / sada) s titlom obojenim po STVARNOM govorniku i trakama tko govori · brojke titla
                           · što probati
  demo/M18_govornici.png   kartica „sada” s titlom i kartica s brojkama (za brzi pogled bez videa)
"""
import argparse
import base64
import gzip
import hashlib
import html as _html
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
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
FIX = ROOT / "tests" / "fixtures" / "demo_m18"
ZVUK = FIX / "razgovor.opus"
PODACI = FIX / "razgovor.json.gz"

SR = 48000
DULJINA = 35.0                  # s isječka (otprilike: početak i kraj su u stanci)
RUB_PRIJE, RUB_POSLIJE = 0.3, 0.6
STANKA = 0.6                    # nitko ne govori barem toliko = granica isječka
IZVOR = ("AMI Meeting Corpus (University of Edinburgh i partneri; https://groups.inf.ed.ac.uk/ami/corpus/), "
         "Mix-Headset i ručne oznake riječi 1.6.2, CC BY 4.0")
OD, DO = "=== DEMO M18 ZVUK POCETAK ===", "=== DEMO M18 ZVUK KRAJ ==="
POD_OD, POD_DO = "=== DEMO M18 PODACI POCETAK ===", "=== DEMO M18 PODACI KRAJ ==="
SAV_OD, SAV_DO = "=== DEMO M18 SASTANAK POCETAK ===", "=== DEMO M18 SASTANAK KRAJ ==="


# ============================================================================ titl prije / sada (kod proizvoda)
def _rijeci(rijeci):
    return [{"t": _html.unescape(r["t"]), "s": float(r["s"]), "e": float(r["e"]), "_ref": str(r["govornik"]), "_i": i}
            for i, r in enumerate(rijeci)]


def s_govornicima(rijeci, odsjecci):
    """Riječi kao u proizvodu nakon govornici.load_words (0.99.48): 'g' (i 'g0') iz odsječaka."""
    import govornici
    return govornici.assign_words(_rijeci(rijeci), odsjecci) if odsjecci else _rijeci(rijeci)


def skupine(rijeci, odsjecci, verzija):
    """Skupine riječi titla: 'prije' = bez govornika (do 0.99.45), 'sada' = 0.99.48 (zadano, govornici iz
    govornici.py), 'savrseno' = isti kod 0.99.48 kad bi govornik svake riječi bio točan (ručne oznake)."""
    import titlovi
    if verzija == "prije":
        ws = _rijeci(rijeci)
    elif verzija == "savrseno":
        ws = [dict(w, g=w["_ref"]) for w in _rijeci(rijeci)]
    else:
        ws = s_govornicima(rijeci, odsjecci)
    return titlovi.group_words(ws, "izostavi")


def retci_s_rijecima(g):
    """Retci titla (titlovi.retci_titla) kao popis riječi po retku — da se svaka riječ može obojiti."""
    import titlovi
    retci = titlovi.retci_titla(g)
    gov = list(dict.fromkeys(w.get("_gt") for w in g))
    if len(gov) == 2 and all(gov):
        return [(titlovi.CRTICA, [w for w in g if w.get("_gt") == x]) for x in gov]
    out, k = [], 0
    for r in retci:
        n = len(r.split())
        out.append(("", g[k:k + n]))
        k += n
    return out


def cues(grupe, total, fps=30):
    """Vrijeme titlova kao titlovi.make_cues, ali uz riječi."""
    import titlovi
    gap = 2.0 / fps
    out = []
    for n, g in enumerate(grupe):
        start = max(g[0]["s"], 0.0)
        nxt = grupe[n + 1][0]["s"] if n + 1 < len(grupe) else total
        last = g[-1]["e"]
        reading = len(titlovi._text(g)) / titlovi.CPS
        want = max(last + titlovi.LINGER, start + titlovi.MIN_DUR, min(start + reading, last + 1.0))
        end = min(want, start + titlovi.MAX_DUR, nxt - gap, total)
        end = max(end, min(last, nxt - gap, total), start + 0.1)
        out.append({"od": round(start, 3), "do": round(end, 3), "retci": retci_s_rijecima(g)})
    return out


def jedinice(grupe):
    """Jedinica titla = titl, ili redak s crticom u titlu izmjene dvojice (kao mjerenje_govornika)."""
    out = []
    for g in grupe:
        gov = list(dict.fromkeys(w.get("_gt") for w in g))
        if len(gov) == 2 and all(gov):
            out += [[w for w in g if w.get("_gt") == x] for x in gov]
        else:
            out.append(g)
    return out


def ocjena(rijeci, odsjecci, verzija):
    """Koliko jedinica titla miješa stvarne govornike, koliko riječi stoji u tuđem titlu, titlova, s crticom,
    izostavljenih potvrda."""
    gr = skupine(rijeci, odsjecci, verzija)
    jed = jedinice(gr)
    mij = tudih = 0
    for j in jed:
        refs = [w["_ref"] for w in j]
        vecina = max(sorted(set(refs)), key=refs.count)
        mij += len(set(refs)) > 1
        tudih += sum(r != vecina for r in refs)
    zadrzane = {w["_i"] for g in gr for w in g}
    izost = [r for i, r in enumerate(rijeci) if i not in zadrzane]
    return {"titlova": len(gr), "jedinica": len(jed), "mijesanih": mij, "tudih_rijeci": tudih,
            "s_crticom": sum(len({w.get("_gt") for w in g}) == 2 and all(w.get("_gt") for w in g) for g in gr),
            "izostavljeno": [{"t": r["t"], "govornik": r["govornik"], "s": r["s"]} for r in izost]}


def mapa_govornika(rijeci, odsjecci):
    """{G iz govornici.py: stvarni govornik po većini riječi}."""
    po = {}
    for w in s_govornicima(rijeci, odsjecci):
        if w.get("g"):
            po.setdefault(w["g"], {}).setdefault(w["_ref"], 0)
            po[w["g"]][w["_ref"]] += 1
    return {g: max(sorted(r), key=r.get) for g, r in po.items()}


# ============================================================================ izbor isječka (CI, cijeli sastanak)
def granice(rijeci, stanka=STANKA):
    """Trenuci u kojima nitko ne govori barem `stanka` s: [(kraj tišine = mogući početak, početak tišine)]."""
    iv = sorted((float(r["s"]), float(r["e"])) for r in rijeci)
    out, kraj = [], None
    for a, b in iv:
        if kraj is not None and a - kraj >= stanka:
            out.append((a, kraj))
        kraj = b if kraj is None else max(kraj, b)
    return out


def izrezi_podatke(rijeci, odsjecci, od, do):
    """Riječi i odsječci u [od, do], pomaknuti na 0."""
    rw = [dict(r, t=_html.unescape(r["t"]), s=round(float(r["s"]) - od, 3), e=round(float(r["e"]) - od, 3))
          for r in rijeci
          if float(r["s"]) >= od - 1e-6 and float(r["e"]) <= do + 1e-6]
    ods = [{"od": round(max(o["od"], od) - od, 3), "do": round(min(o["do"], do) - od, 3), "govornik": o["govornik"]}
           for o in odsjecci if o["do"] > od and o["od"] < do]
    return rw, [o for o in ods if o["do"] - o["od"] > 0.05]


def izaberi(rijeci, odsjecci, duljina=DULJINA, korak=1):
    """Isječak (od, do) od ~duljina s (± 5 s), početak i kraj u tišini, ≥ 3 stvarna govornika i ≥ 25 riječi, u kojem
    se titl po govorniku najbolje vidi. Bodovi: miješanih titlova prije − savršeno (×2) + prije − sada + titlovi s
    crticom i izostavljene potvrde (savršeno). Na ES2002a sa stvarnim govornicima razlika prije → sada nigdje nije
    veća od 2 titla (CI, #229) — zato demo pokazuje i „savršeno”, a bodovi gledaju oboje."""
    mapa = mapa_govornika(rijeci, odsjecci)
    gr = granice(rijeci)
    poceci = [a for a, _ in gr]
    krajevi = [k for _, k in gr]
    naj = None
    for i in range(0, len(poceci), korak):
        od = poceci[i]
        kandidati = [k for k in krajevi if duljina - 5 <= k - od <= duljina + 5]
        if not kandidati:
            continue
        do = min(kandidati, key=lambda k: abs(k - od - duljina))
        rw, ods = izrezi_podatke(rijeci, odsjecci, od, do)
        if len(rw) < 25 or len({r["govornik"] for r in rw}) < 3:
            continue
        pr, sa, sv = (ocjena(rw, ods, v) for v in ("prije", "sada", "savrseno"))
        if pr["mijesanih"] < 2:
            continue
        krivih = sum(mapa.get(w.get("g")) != w["_ref"] for w in s_govornicima(rw, ods))
        bod = (2 * (pr["mijesanih"] - sv["mijesanih"]) + pr["mijesanih"] - sa["mijesanih"] + sv["s_crticom"]
               + len(sv["izostavljeno"]))
        if naj is None or bod > naj[0]:
            naj = (bod, od, do, pr, sa, krivih)
    if naj is None:
        raise SystemExit("nema isječka s barem 3 govornika i 2 miješana titla")
    bod, od, do, pr, sa, krivih = naj
    return {"od": round(od, 3), "do": round(do, 3), "bodova": bod, "prije": pr, "sada": sa, "krivih": krivih,
            "mapa": mapa}


# ============================================================================ zvuk (CI) i uvoz (lokalno)
def _ispisi_b64(b, a, z, ispis):
    ispis(a, flush=True)
    t = base64.b64encode(b).decode("ascii")
    for i in range(0, len(t), 76):
        ispis(t[i:i + 76])
    ispis(z, flush=True)


def zvuk(ami, gov, izlaz, sastanak="ES2002a", ispis=print, od_do=None):
    """ami/<sastanak> (make_ami_razgovor.py) + govornici_auto.json (mjerenje_govornika.py) → izbor isječka (ili
    zadani `od_do`), izlaz/razgovor.opus + razgovor.json.gz, oboje base64 u ispis; i riječi + odsječci cijelog
    sastanka (za izbor lokalno: `sastanak_iz_loga`)."""
    ami, izlaz = Path(ami), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ami / "referenca.json").read_text(encoding="utf-8"))
    g = json.loads(Path(gov).read_text(encoding="utf-8"))
    rijeci, odsjecci = ref["rijeci"], g.get("odsjecci", [])
    if od_do:
        iz = {"od": od_do[0], "do": od_do[1], "bodova": None, "krivih": None,
              "mapa": mapa_govornika(rijeci, odsjecci)}
        rw0, ods0 = izrezi_podatke(rijeci, odsjecci, *od_do)
        iz["prije"], iz["sada"] = ocjena(rw0, ods0, "prije"), ocjena(rw0, ods0, "sada")
    else:
        iz = izaberi(rijeci, odsjecci)
    od, do = max(0.0, iz["od"] - RUB_PRIJE), min(ref["trajanje"], iz["do"] + RUB_POSLIJE)
    rw, ods = izrezi_podatke(rijeci, odsjecci, od, do)
    out = izlaz / "razgovor.opus"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str((ami / "govor.wav").resolve()), "-ac", "1", "-ar", str(SR), "-c:a", "libopus",
                    "-b:a", "40k", str(out.resolve())], check=True)
    d = {"sastanak": sastanak, "od": round(od, 3), "do": round(do, 3), "trajanje": round(do - od, 3),
         "izvor": IZVOR, "shofe": (SCRIPTS.parent / "VERSION").read_text(encoding="utf-8").strip(),
         "govornika_shofe": len({o["govornik"] for o in odsjecci}), "mapa": iz["mapa"],
         "izbor": {k: iz[k] for k in ("bodova", "krivih")}, "rijeci": rw, "odsjecci": ods}
    pod = izlaz / "razgovor.json.gz"
    with gzip.open(pod, "wt", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    b = out.read_bytes()
    ispis(f"{sastanak} {od:.2f}–{do:.2f} s ({do - od:.1f} s), bodova {iz['bodova']}, krivih {iz['krivih']}; "
          f"prije {iz['prije']['mijesanih']}/{iz['prije']['jedinica']} miješanih, sada {iz['sada']['mijesanih']}/"
          f"{iz['sada']['jedinica']} ({iz['sada']['s_crticom']} s crticom, izostavljeno "
          f"{[x['t'] for x in iz['sada']['izostavljeno']]}); {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}",
          flush=True)
    _ispisi_b64(b, OD, DO, ispis)
    _ispisi_b64(pod.read_bytes(), POD_OD, POD_DO, ispis)
    sav = gzip.compress(json.dumps({"trajanje": ref["trajanje"], "rijeci": rijeci, "odsjecci": odsjecci},
                                   ensure_ascii=False).encode("utf-8"))
    _ispisi_b64(sav, SAV_OD, SAV_DO, ispis)
    return d


def sastanak_iz_loga(log):
    """Riječi i odsječci cijelog sastanka iz loga posla (za lokalni izbor isječka, `izaberi`)."""
    b = _iz_loga(Path(log).read_text(encoding="utf-8", errors="replace"), SAV_OD, SAV_DO)
    return json.loads(gzip.decompress(b).decode("utf-8")) if b else None


def _iz_loga(tekst, a, z):
    i = tekst.rfind(a)
    j = tekst.find(z, i)
    if i < 0 or j < 0:
        return None
    redci = [re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(a):j].splitlines()]
    return base64.b64decode("".join(re.findall(r"[A-Za-z0-9+/=]+", "".join(redci))))


def uvoz(log, zvuk_=ZVUK, podaci=PODACI):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m18/razgovor.opus + razgovor.json.gz."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    z, p = _iz_loga(tekst, OD, DO), _iz_loga(tekst, POD_OD, POD_DO)
    if z is None or p is None:
        sys.exit("u logu nema zvuka ili podataka demoa")
    Path(zvuk_).parent.mkdir(parents=True, exist_ok=True)
    Path(zvuk_).write_bytes(z)
    Path(podaci).write_bytes(p)
    return zvuk_, podaci


def ucitaj(put=PODACI):
    with gzip.open(put, "rt", encoding="utf-8") as f:
        return json.load(f)


# ============================================================================ brojke iz mjerenja (CI)
# `govornici.yml` posao `ami` uz PR #228 (run 49204218780, Shofe 0.99.48), bez --broj; ODLUKE.md 2026-12-13/14.
AMI = [  # sastanak, min, govora u preklopu, duge bez preklopa, kratke, rečenice u preklopu,
         # miješanih titlova bez govornika (0.99.45) → 0.99.48, savršene riječi: potvrda u titlu → izostavljena
    ("EN2002a", 35.7, 27, 98, 36, 35, 35, 29, 23, 16),
    ("ES2002a", 21.2, 10, 100, 50, 35, 21, 17, 17, 10),
    ("IS1009a", 14.0, 14, 97, 34, 35, 32, 27, 24, 16),
    ("TS3003a", 25.1, 5, 99, 49, 31, 10, 9, 8, 4),
]
AMI_BUKA = {"EN2002a_buka10": 64, "ES2002a_buka10": 94}   # duge bez preklopa u buci auta 10 dB (M18.4b1 blokiran)
REPRODUKCIJE = ("prije", "sada", "savrseno")
BRZINA = {"najsporiji": 19.9, "linux": 16.7, "windows": 12.5, "cilj": 20, "prije": 22.0, "lazni_poluglas": 0.02}


# ============================================================================ kartice i video
TOP = "PREGLED M18 · BRZINA, ISJEČCI, GOVORNIK I TITL NA PRAVOM RAZGOVORU"
BOJE = ["#f4a259", "#5fb3f9", "#7bd389", "#e98fd0"]        # A, B, C, D (stvarni govornici)
LX, LY, LW = 64, 286, 1152
RED, RAZMAK = 15, 5


def boje_govornika(d):
    gov = sorted({r["govornik"] for r in d["rijeci"]})
    return {g: BOJE[i % len(BOJE)] for i, g in enumerate(gov)}


def _spoji(iv, praznina=0.25):
    out = []
    for a, b in sorted(iv):
        if out and a - out[-1][1] <= praznina:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def trake(d):
    """HTML traka: tko stvarno govori (oznake AMI-ja) i što čuje Shofe (odsječci govornici.py, obojeni po govorniku
    kojem po većini pripadaju)."""
    T = d["trajanje"]
    boje = boje_govornika(d)
    gov = sorted(boje)
    html = []
    y = LY

    def naslov(t):
        nonlocal y
        html.append(f"<div class='tn' style='top:{y}px'>{t}</div>")
        y += 22

    def red(ime, boja, iv):
        nonlocal y
        html.append(f"<div class='ti' style='top:{y - 2}px;color:{boja}'>{ime}</div>")
        html.append(f"<div class='tr0' style='top:{y}px'></div>")
        for a, b in iv:
            html.append(f"<i class='tb' style='top:{y}px;left:{LX + LW * a / T:.1f}px;width:{max(2, LW * (b - a) / T):.1f}px;"
                        f"background:{boja}'></i>")
        y += RED + RAZMAK

    naslov("TKO STVARNO GOVORI (RUČNE OZNAKE AMI-JA)")
    for g in gov:
        red(g, boje[g], _spoji((r["s"], r["e"]) for r in d["rijeci"] if r["govornik"] == g))
    y += 8
    naslov("ŠTO ČUJE SHOFE (GOVORNICI.PY, BEZ --BROJ)")
    mapa = d["mapa"]
    shofe = sorted({o["govornik"] for o in d["odsjecci"]}, key=lambda g: (mapa.get(g, "Z"), g))
    for g in shofe:
        stv = mapa.get(g)
        red(f"{g}={stv}" if stv else g, boje.get(stv, "#9fb0bf"),
            [(o["od"], o["do"]) for o in d["odsjecci"] if o["govornik"] == g])
    return "".join(html), y


CSS18 = """
.tn{position:absolute;left:%(x)dpx;font-size:14px;letter-spacing:.1em;color:#9fb0bf;font-weight:800}
.ti{position:absolute;left:14px;width:46px;text-align:right;font-size:13px;font-weight:900}
.tr0{position:absolute;left:%(x)dpx;width:%(w)dpx;height:%(r)dpx;background:#0b0f14;border-radius:4px}
.tb{position:absolute;height:%(r)dpx;border-radius:3px}
.kut{background:#0b0f14;border-radius:12px;padding:12px 16px;font-size:19px;line-height:1.4;color:#e9eef3}
.kut b{color:#f4a259}
.tab{display:flex;flex-direction:column;gap:5px}
.th,.trr{display:grid;grid-template-columns:%(kol)s;gap:12px;align-items:center}
.th{font-size:13.5px;letter-spacing:.06em;color:#9fb0bf;font-weight:800}
.trr{background:#0b0f14;border-radius:10px;padding:7px 14px;font-size:19px;color:#e9eef3}
.trr small{display:block;font-size:13px;color:#9fb0bf}
.trr b{font-size:22px;color:#f4a259}.trr b.ok{color:#4caf7a}.trr b.lose{color:#e07a5f}
.niz{display:flex;gap:10px;align-items:stretch}
.niz div{flex:1;background:#0b0f14;border-radius:10px;padding:10px 12px;font-size:16px;color:#9fb0bf;line-height:1.3}
.niz b{display:block;font-size:34px;color:#e9eef3;font-weight:900}
.niz .zad b{color:#4caf7a}.niz .los b{color:#e07a5f}
.leg{display:flex;gap:18px;font-size:17px;font-weight:800}
"""


def broj(x, dec=0):
    s = f"{x:.{dec}f}".replace(".", ",").replace("-", "−")
    return "0" if s in ("−0", "−0,0") else s


def ass_boja(hexc):
    h = hexc.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ass_vrijeme(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_titl(put, cs, boje):
    """Titl za reprodukciju (1280×720, dolje), svaka riječ u boji svog STVARNOG govornika."""
    zag = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           "Style: T,Montserrat ExtraBold,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,9,0,"
           "2,70,70,26,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for c in cs:
        retci = []
        for pref, ws in c["retci"]:
            dijelovi = [("{\\c" + ass_boja(boje.get(w["_ref"], "#ffffff")) + "}" + w["t"]) for w in ws]
            retci.append(("{\\c&HFFFFFF&}" + pref if pref else "") + " ".join(dijelovi))
        tekst = "\\N".join(retci)
        ev.append(f"Dialogue: 0,{ass_vrijeme(c['od'])},{ass_vrijeme(c['do'])},T,,0,0,0,,{tekst}")
    Path(put).write_text(zag + "\n".join(ev) + "\n", encoding="utf-8")
    return put


def dekodiraj(put):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(Path(put).resolve()), "-f", "f32le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def kartice(rad, d, oc):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    boje = boje_govornika(d)
    traka, kraj_trake = trake(d)
    leg = "<div class='leg'>" + "".join(f"<span style='color:{b}'>■ {g}</span>" for g, b in boje.items()) + "</div>"
    k = []
    # 0 uvod
    k.append(M4.kartica("TRI STVARI IZ M18", "Brže do prijedloga, isječci napamet, titl po govorniku", [
        "1. <b>Brzina:</b> epizoda od sat vremena do prvog prijedloga montaže za najviše 20 min, i s velikim modelom "
        "za „eee”.",
        "2. <b>Isječci na spontanom govoru</b> (rasprave u Saboru umjesto čitanih govora).",
        "3. <b>Tko govori na pravom razgovoru</b> — ljudi upadaju u riječ i potvrđuju preko tuđe rečenice. Novo: "
        "<b>titl po govorniku</b>. Glavni dio ovog videa."], top=TOP))
    # 1 brzina
    b = BRZINA
    k.append(M4.kartica("1 · BRZINA", "Sat epizode → prvi prijedlog montaže", [
        "Karta videa + plan.py (pauze, ponovljeni pokušaji, „eee” iz zvuka s velikim modelom). Cilj iz specifikacije: "
        f"≤ {b['cilj']} min (mjereno na CI računalima s 4 jezgre)."], extra=(
        f"<div class='niz'><div class='los'><b>{broj(b['prije'], 1)} min</b>prije M18 na sporijem procesoru (kaskada "
        "„eee” bez granice)</div>"
        f"<div class='zad'><b>{broj(b['najsporiji'], 1)} min</b>sada, najsporiji CI procesor (EPYC 7763)</div>"
        f"<div class='zad'><b>{broj(b['linux'], 1)} min</b>Linux, brži procesor</div>"
        f"<div class='zad'><b>{broj(b['windows'], 1)} min</b>Windows</div></div>"
        "<div class='kut' style='margin-top:8px'>• Veliki model „eee” sad zna koliko je vremena ostalo do cilja i "
        "najprije gleda najsumnjivija mjesta; ostala odluči mali model.<br>• Lažnih rezova „eee” "
        f"{broj(b['lazni_poluglas'], 2)} u minuti (cilj ≤ 0,3).<br>• Na tvom laptopu to još nismo izmjerili — "
        "<b>doctor.py --brzina</b> (#81).</div>"), top=TOP))
    # 2 isječci
    k.append(M4.kartica("2 · ISJEČCI NA SPONTANOM GOVORU", "Sabor: 5 od 10 bi objavili", [
        "Dosad su isječci mjereni na čitanim govorima (VoxPopuli). Sada na 30 min rasprave u Saboru, gdje se priča "
        "napamet i replike su kratke."], extra=(
        "<div class='niz'><div><b>4 / 10</b>samo pravila, bez Claudea: isječak preko dvije replike</div>"
        "<div><b>9 / 10</b>s Claudeovim temama na granicama govora</div>"
        "<div class='zad'><b>5 i 5 / 10</b>ukus dva zasebna Claudea (Opus): „objavio bih” — cilj 5</div></div>"
        "<div class='kut' style='margin-top:8px'>• Oba su izabrala iste jake trenutke: najam ili kupnja stana, "
        "„200 kuna poreza — zatvor, milijunski dugovi oprošteni”, „1900 eura po kvadratu na selu je znanstvena "
        "fantastika”.<br>• Popravak: isječak više ne počinje pozdravom usred govora („Zahvaljujem gospodine "
        "potpredsjedniče.”).<br>• Pravi ukus je tvoj — #157.</div>"), top=TOP))
    # 3 govornik na AMI-ju
    def red3(x):
        ime, mn, pre, duge, krat, upr = x[:6]
        return (f"<div class='trr'><span>{ime}<small>{broj(mn, 1)} min, 4 osobe</small></span><span>{pre} %</span>"
                f"<span><b class='{'ok' if duge >= 90 else 'lose'}'>{duge} %</b></span><span>{krat} %</span>"
                f"<span>{upr} %</span></div>")
    kol3 = "1.6fr 1fr 1fr 1fr 1fr"
    tab3 = ("<div class='tab'><div class='th' style='grid-template-columns:" + kol3 + "'><span>SASTANAK (AMI)</span>"
            "<span>GOVORA U PREKLOPU</span><span>DUGE REČENICE BEZ PREKLOPA</span><span>KRATKE (&lt; 2 S)</span>"
            "<span>REČENICE U PREKLOPU</span></div>"
            + "".join(red3(x).replace("class='trr'", f"class='trr' style='grid-template-columns:{kol3}'")
                      for x in AMI) + "</div>")
    k.append(M4.kartica("3 · TKO GOVORI NA PRAVOM RAZGOVORU", "Duge rečenice 97–100 % točno", extra=(
        "<p style='font-size:20px'>AMI: sastanci četiri osobe, jedan mikrofon za sve, ručno označeno tko je rekao "
        "koju riječ (engleski — govornici.py ne sluša riječi nego glas). Kratke upadice i preklop: oko ⅓.</p>" + tab3 +
        "<div class='kut' style='margin-top:6px'>• Novo u M18: tihi sudionik s malo govora više se ne izgubi "
        "(ES2002a i TS3003a 3 → 4 govornika).<br>• <b>U buci auta (10 dB) duge padnu na "
        f"{AMI_BUKA['EN2002a_buka10']} %</b> — dva pokušaja nisu pomogla; treba tvoja snimka iz auta s gostom "
        "(#212).</div>"), top=TOP))
    # 4, 5, 6 reprodukcije
    for v in REPRODUKCIJE:
        o = oc[v]
        nasl = f"{o['mijesanih']} od {o['jedinica']} titlova miješa ljude"
        izo = ", ".join(sorted({f"„{x['t'].strip('.,')}”" for x in o["izostavljeno"]}))
        if v == "prije":
            korak = "ISTI RAZGOVOR · 1 / 3 · PRIJE (DO 0.99.45)"
            txt = ("Titl ne gleda tko govori: rečenice dvoje ljudi i tuđe potvrde („Mm”, „Yeah”) završe u istom "
                   "titlu. Boja riječi = tko ju je stvarno rekao.")
        elif v == "sada":
            korak = "ISTI RAZGOVOR · 2 / 3 · SADA (0.99.48)"
            txt = (f"Novi govornik = novi titl, kratka izmjena s crticom ({o['s_crticom']}×)"
                   + (f", izostavljeno {izo}" if izo else "") + ". Ali gdje dvoje govore u isti glas, Shofe "
                   "riječ često pripiše krivom (trake dolje se razlikuju od gornjih).")
        else:
            korak = "ISTI RAZGOVOR · 3 / 3 · KAD BI SHOFE SAVRŠENO ČUO TKO GOVORI"
            txt = (f"Isti kod titla, govornik svake riječi iz ručnih oznaka: crtica {o['s_crticom']}×"
                   + (f", izostavljeno {izo}" if izo else "") + ". Ovo je cilj — fali bolje razdvajanje glasova "
                   "u preklopu.")
        k.append(M4.kartica(korak, nasl, [f"<span style='font-size:21px'>{e(txt)}</span>"],
                            extra=traka + f"<div style='position:absolute;right:64px;top:250px'>{leg}</div>", top=TOP))
    # 6 brojke titla
    def red6(x):
        ime, prije, sada, si = x[0], x[6], x[7], x[9]
        return (f"<div class='trr' style='grid-template-columns:{kol6}'><span>{ime}</span><span>{prije} % → "
                f"<b>{sada} %</b></span><span><b class='ok'>{si} %</b></span></div>")
    kol6 = "1.1fr 1.4fr 1.6fr"
    tab6 = (f"<div class='tab'><div class='th' style='grid-template-columns:{kol6}'><span>SASTANAK</span>"
            "<span>MIJEŠANIH TITLOVA: PRIJE → SADA</span><span>KAD BI SHOFE SAVRŠENO ČUO TKO GOVORI</span></div>"
            + "".join(red6(x) for x in AMI) + "</div>")
    k.append(M4.kartica("TITL PO GOVORNIKU NA SVA ČETIRI SASTANKA", "Sada malo bolje; cilj je razdvajanje glasova",
                        extra=(tab6 + "<div class='kut' style='margin-top:8px'>• Prosjek se pomakne 1–6 bodova. "
                               "Ostatak je u govornici.py: riječ izgovorenu dok drugi još priča često pripiše krivom "
                               "čovjeku. Kad bi to bilo savršeno, titl bi miješao 4–16 %.<br>• Potvrde („aha”, "
                               "„mhm”, „yeah”) preko tuđe rečenice izostave se iz titla, kao na televiziji; "
                               "„Da?” i „Ne.” ostaju. Od 14 620 riječi izgubljena je 1 riječ onoga tko govori.<br>"
                               "• Reel jednog čovjeka je isti kao prije.</div>"), top=TOP))
    # 7 probaj
    k.append(M4.kartica("PROBAJ", "Epizoda s gostom", [
        "1. Epizoda ili razgovor s gostom → pogledaj <b>titl</b>: je li svaki titl jedan čovjek, je li „- … / - …” "
        "s crticom u redu, fali li ti negdje „aha” (vraća se sa SHOFE_TITL_POTVRDE=zadrzi).",
        "2. <b>python doctor.py --brzina</b> i zalijepi ispis u #81 — koliko traje sat epizode na tvom laptopu.",
        "3. Snimka iz auta s gostom (#212 / #166) — u buci auta je govornik najslabiji, a bez tvoje snimke dalje ne "
        "mogu."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + CSS18 % {"x": LX, "w": LW, "r": RED, "kol": "1fr 1fr"}
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css), kraj_trake


def reprodukcija(rad, d, x, verzija, kartica_png, kraj_trake):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    T = d["trajanje"]
    cs = cues(skupine(d["rijeci"], d["odsjecci"], verzija), T)
    ime = f"rep_{verzija}"
    ass_titl(rad / f"{ime}.ass", cs, boje_govornika(d))
    import wave
    wav = rad / "razgovor.wav"
    if not wav.exists():
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(x * 1.6, -1, 1) * 32767).astype("<i2").tobytes())
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)
    D = len(x) / SR
    vis = kraj_trake - LY + 8

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=white@0.9:s=3x{vis}:r=30[k];"
              f"[bg][k]overlay=x='{LX}+{LW}*t/{T:.3f}-1':y={LY - 4}:shortest=1,"
              f"subtitles=f={ime}.ass:fontsdir=fonts,fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return cs, f


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or ucitaj()
    x = dekodiraj(ZVUK)
    oc = {v: ocjena(d["rijeci"], d["odsjecci"], v) for v in REPRODUKCIJE}
    png, kraj = kartice(rad, d, oc)
    dijelovi = {}
    for i, v in enumerate(REPRODUKCIJE):
        _, dijelovi[v] = reprodukcija(rad, d, x, v, png[4 + i], kraj)
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    # slika: kadar „sada” sa titlom (sredina prvog titla s crticom ili najduljeg titla) + brojke
    cs = cues(skupine(d["rijeci"], d["odsjecci"], "sada"), d["trajanje"])
    dash = [c for c in cs if any(p for p, _ in c["retci"])]
    c = dash[0] if dash else max(cs, key=lambda c: c["do"] - c["od"])
    t = (c["od"] + c["do"]) / 2
    kadar = rad / "kadar_sada.png"
    tmp = rad / "kadar_sada.mp4"
    dijelovi["sada"](tmp)
    M2.ff("-ss", f"{t:.2f}", "-i", tmp.resolve(), "-frames:v", "1", kadar.resolve())
    M2.ff("-i", kadar.resolve(), "-i", png[7].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M18_govornici.png").resolve())
    plan = [("k", png[0], 9.0), ("k", png[1], 12.0), ("k", png[2], 12.0), ("k", png[3], 14.0)]
    for i, v in enumerate(REPRODUKCIJE):
        plan += [("k", png[4 + i], 6.0), ("f", dijelovi[v])]
    plan += [("k", png[7], 15.0), ("k", png[8], 11.0)]
    M4.slozi(plan, DEMO / "M18_govornici.mp4", rad, (M4.EW, M4.EH))
    return {"isjecak": {"sastanak": d["sastanak"], "od": d["od"], "do": d["do"]},
            **{v: {k: o[k] for k in o if k != "izostavljeno"} | {"izostavljeno": len(o["izostavljeno"])}
               for v, o in oc.items()}, "trajanje_zvuka": round(len(x) / SR, 2)}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("ami", help="mapa make_ami_razgovor.py (govor.wav, referenca.json)")
        ap.add_argument("govornici", help="govornici_auto.json (mjerenje_govornika.py mjeri)")
        ap.add_argument("--izlaz", required=True)
        ap.add_argument("--sastanak", default="ES2002a")
        ap.add_argument("--od", type=float, help="početak isječka (s) umjesto izbora")
        ap.add_argument("--do", type=float, help="kraj isječka (s)")
        a = ap.parse_args()
        zvuk(a.ami, a.govornici, a.izlaz, a.sastanak, od_do=(a.od, a.do) if a.od is not None else None)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m18_"))
    rad.mkdir(parents=True, exist_ok=True)
    sazetak = napravi_demo(rad)
    print(json.dumps(sazetak, ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
