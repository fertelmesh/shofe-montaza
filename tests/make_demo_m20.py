"""Demo za pregled prekretnice M20 (epizoda iz auta od početka do kraja: brzina karte 60 min u buci, ponovljeni
pokušaji u buci auta, titl iz auta nakon Claudea) → demo/.

  python tests/make_demo_m20.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m20.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m20.py zvuk REEL --izlaz MAPA [--od 94 --do 156]   (CI, demo_m20.yml) isječak → Opus → log
  python tests/make_demo_m20.py uvoz LOG                                    log posla → tests/fixtures/demo_m20/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- zvuk: reel 1 iz `pokusaji.yml` (FLEURS hr test, CC BY 4.0, `make_pokusaji.py reel --reelova 4 --minuta 3
  --sjeme 11`) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB u govornom pojasu (`make_buka_auta.py napravi`) — isti
  zvuk kao runovi 49700150424 (M20.2a) i 49920462302 (M20.3a); oba skripta su deterministička (sjeme). Izrezan u
  CI-ju (`demo_m20.yml`) jer FLEURS i DEMAND iz agentova okruženja nisu dostupni; uz zvuk se ispišu vremena uzimanja
  pa `uvoz` provjeri da je isti reel kao u paketu (`tests/fixtures/pokusaji_buka/`).
- „prije M20” = Shofe 0.99.56 (run 49700150424: whisper + Parakeet, plan.py) + Claudeov korak 7 (M20.2b, Opus 1):
  `tests/fixtures/ispravak_buka/skup_buka.json` + `ispravci_buka_opus1.json`;
- „sada” = Shofe 0.99.61 (run 49920462302 + plan.py 0.99.61) + Claudeov korak 7 (M20.3c, Opus 1):
  `tests/fixtures/ispravak_buka/m20_3c/`.
U videu ostaje točno ono što zadržava plan.py (zadržani odsječci skupa) i titl je Claudeov ispravljeni tekst
svakog odsječka. Boje riječi: bijela = kao izgovoreno, crvena = drukčije od izgovorenog (usporedba s tekstom
FLEURS-a), narančasta = ponovljeni pokušaj koji je ostao u videu (odsječak je u vremenu uzimanja „pokušaj”).
Isječak (reel 1, 96–154 s) je izabran ručno jer je tu M20.3 najvidljiviji (misao „Profesorica Pamela Ferguson…”
s dva lažna početka u buci); prosjek svih reelova je na kartici.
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
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

FIX = ROOT / "tests" / "fixtures" / "demo_m20"
ZVUK = FIX / "reel_buka.opus"
INFO = FIX / "reel_buka.json"
ISP = ROOT / "tests" / "fixtures" / "ispravak_buka"
PAKET = ROOT / "tests" / "fixtures" / "pokusaji_buka" / "paket_buka.json.gz"
REEL = "reel_reel1"
SR = 48000
ZVUK_OD, ZVUK_DO = 94.0, 156.0          # što CI izreže (s izvornog reela)
OD, DO = 96.0, 154.0                    # isječak demoa (misli 7, 8, 9)
OD_M, DO_M = "=== DEMO M20 ZVUK POCETAK ===", "=== DEMO M20 ZVUK KRAJ ==="
INFO_OD, INFO_DO = "=== DEMO M20 INFO POCETAK ===", "=== DEMO M20 INFO KRAJ ==="
VERZIJE = ("prije", "sada")
SKUP = {"prije": (ISP / "skup_buka.json", ISP / "ispravci_buka_opus1.json"),
        "sada": (ISP / "m20_3c" / "skup_buka.json", ISP / "m20_3c" / "ispravci_buka_opus1.json")}
IZVOR = ("FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs); buka auta DEMAND "
         "TCAR (Thiemann, Ito, Vincent 2013; https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")
TOP = "PREGLED M20 · EPIZODA IZ AUTA OD POČETKA DO KRAJA"
BIJELA, CRVENA, NARANCASTA, ZELENA, SIVA = "#ffffff", "#ff6b5b", "#f4a259", "#4caf7a", "#56616d"
LX, LY, LW = 64, 352, 1152
RED, RAZMAK = 18, 6

# brojke M20 (ROADMAP M20.1c3b, M20.3a–c, M20.2b; ODLUKE.md)
BRZINA = [  # diktafon, OS, procesor, do prvog prijedloga (min), karta (min), prije (min) ili None
    ("bučan (10 dB)", "Linux", "Xeon 8573C", 19.3, 11.3, None),
    ("bučan (10 dB)", "Windows", "EPYC 7763", 19.9, 16.5, None),
    ("čist", "Windows", "Xeon 8573C", 19.9, 10.6, 21.1),
    ("čist", "Linux", "EPYC 9V74", 19.9, 10.4, None)]
POKUSAJI = {"prije": 40, "m20_3a": 43, "sada": 48, "od": 50, "dvaput_prije": 5, "dvaput_sada": 1,
            "krivo_prije": 1, "krivo_sada": 0, "tisina_sada": 50}
TITL = {"tisina_prije_claudea": 16.6, "tisina": 4.4, "buka_prije_claudea": 35.9, "buka_m20_2b": 11.5,
        "buka": 9.4, "pokusaj_prije": 30, "pokusaj_sada": 5, "oba_krivo": (3.4, 4.3)}


# ============================================================================ CI: isječak zvuka u log
def _ispisi_b64(b, a, z, ispis):
    ispis(a, flush=True)
    t = base64.b64encode(b).decode("ascii")
    for i in range(0, len(t), 76):
        ispis(t[i:i + 76])
    ispis(z, flush=True)


def uzimanja_u_prozoru(ref, od=ZVUK_OD, do=ZVUK_DO):
    return [[round(u["s"], 3), round(u["e"], 3), u["uloga"], u["misao"]] for u in ref["uzimanja"]
            if u["e"] > od and u["s"] < do]


def zvuk(reel, izlaz, od=ZVUK_OD, do=ZVUK_DO, ispis=print):
    """REEL (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/reel_buka.opus i reel_buka.json
    (vremena uzimanja u prozoru, za provjeru da je isti reel kao u paketu), oboje base64 u ispis."""
    reel, izlaz = Path(reel), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((reel / "referenca.json").read_text(encoding="utf-8"))
    out = izlaz / "reel_buka.opus"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str((reel / "govor.wav").resolve()), "-ac", "1", "-ar", str(SR), "-c:a", "libopus",
                    "-b:a", "40k", str(out.resolve())], check=True)
    info = {"od": od, "do": do, "izvor": IZVOR, "trajanje_reela": ref.get("trajanje"), "sjeme": ref.get("sjeme"),
            "uzimanja": uzimanja_u_prozoru(ref, od, do)}
    (izlaz / "reel_buka.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    b = out.read_bytes()
    ispis(f"reel {reel} {od:.1f}–{do:.1f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}, "
          f"uzimanja {info['uzimanja']}", flush=True)
    _ispisi_b64(b, OD_M, DO_M, ispis)
    _ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), INFO_OD, INFO_DO, ispis)
    return info


def _iz_loga(tekst, a, z):
    i = tekst.rfind(a)
    j = tekst.find(z, i)
    if i < 0 or j < 0:
        return None
    redci = [re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(a):j].splitlines()]
    return base64.b64decode("".join(re.findall(r"[A-Za-z0-9+/=]+", "".join(redci))))


def provjeri_isti_reel(info, paket=PAKET):
    """Vremena uzimanja iz CI-ja = vremena u paketu runa 49920462302 (isti zvuk, iste riječi)."""
    with gzip.open(paket, "rt", encoding="utf-8") as f:
        ref = json.load(f)[REEL]["referenca"]
    nasa = uzimanja_u_prozoru(ref, info["od"], info["do"])
    return nasa == info["uzimanja"], nasa


def uvoz(log, zvuk_=ZVUK, info_=INFO):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m20/reel_buka.opus + reel_buka.json."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    z, i = _iz_loga(tekst, OD_M, DO_M), _iz_loga(tekst, INFO_OD, INFO_DO)
    if z is None or i is None:
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(i.decode("utf-8"))
    isti, nasa = provjeri_isti_reel(info)
    if not isti:
        sys.exit(f"reel iz CI-ja nije isti kao u paketu: {info['uzimanja']} ≠ {nasa}")
    Path(zvuk_).parent.mkdir(parents=True, exist_ok=True)
    Path(zvuk_).write_bytes(z)
    Path(info_).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return zvuk_, info_


# ============================================================================ podaci (lokalno, bez modela)
def _norm(w):
    w = w.lower().replace("’", "'")
    return re.sub(r"[^\w']", "", w)


def tokeni(tekst):
    return [t for t in (_norm(x) for x in tekst.split()) if t]


def uzimanja(paket=PAKET):
    with gzip.open(paket, "rt", encoding="utf-8") as f:
        return json.load(f)[REEL]["referenca"]["uzimanja"]


def uzimanje(o, uz):
    """Uzimanje s kojim se odsječak najviše preklapa (None = nijedno)."""
    best, kk = 0.0, None
    for u in uz:
        p = min(o["do"], u["e"]) - max(o["od"], u["s"])
        if p > best:
            best, kk = p, u
    return kk


def ponavlja(tekst, drugi):
    """Udio riječi odsječka koje se (redom) ponove u tekstu drugog odsječka iste misli."""
    a, b = tokeni(tekst), tokeni(drugi)
    if not a:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(m.size for m in sm.get_matching_blocks()) / len(a)


def uloge(ods, uz):
    """„pokusaj” = odsječak iz vremena lažnog početka / pokušaja čije se riječi ponove u zadržanom uzimanju iste
    misli (≥ 50 %) — misao je dvaput u videu; inače „zadrzi” (i kad je riječ iz pokušaja, a ne ponavlja se: npr.
    „Prekid spavanja” iz pokušaja + „je postupak …” iz zadržanog uzimanja čuje se kao jedna rečenica)."""
    u = [uzimanje(o, uz) for o in ods]
    for i, o in enumerate(ods):
        if u[i] is None or u[i]["uloga"] != "pokusaj":
            o["uloga"] = "zadrzi"
            continue
        zad = " ".join(ods[j]["tekst"] for j in range(len(ods)) if j != i and u[j] is not None
                       and u[j]["misao"] == u[i]["misao"] and u[j]["uloga"] == "zadrzi")
        o["uloga"] = "pokusaj" if ponavlja(o["tekst"], zad) >= 0.5 else "zadrzi"
    return ods


def odsjecci_verzije(v, od=OD, do=DO, uz=None):
    """Zadržani odsječci verzije u isječku: {id, od, do, tekst (Claudeov ispravak ili izvorni), izvorni, uloga}."""
    uz = uz if uz is not None else uzimanja()
    sk, ispr = SKUP[v]
    s = json.loads(Path(sk).read_text(encoding="utf-8"))[REEL]
    c = json.loads(Path(ispr).read_text(encoding="utf-8")).get(REEL, {})
    out = []
    for o in s["odsjecci"]:
        if o["do"] <= od or o["od"] >= do:
            continue
        t = c.get(str(o["id"]), o["tekst"]).strip()
        out.append({"id": o["id"], "od": max(o["od"], od), "do": min(o["do"], do), "tekst": t,
                    "izvorni": o["tekst"].strip()})
    return uloge(out, uz)


def referenca_teksta(od=OD, do=DO, uz=None):
    """Tekst koji treba ostati u isječku: zadržana uzimanja (FLEURS) redom."""
    uz = uz if uz is not None else uzimanja()
    return " ".join(u["t"] for u in u_prozoru(uz, od, do) if u["uloga"] == "zadrzi")


def u_prozoru(uz, od=OD, do=DO):
    """Uzimanja čija je sredina u isječku."""
    return [u for u in uz if od <= (u["s"] + u["e"]) / 2 <= do]


def oboji(ods, ref_tekst):
    """Svaka riječ titla: boja (bijela = kao izgovoreno, crvena = drukčije, narančasta = ponovljeni pokušaj u videu)
    + brojke: krivih riječi (zamjena / višak u zadržanim odsječcima), ispuštenih riječi reference, riječi pokušaja."""
    import mjerenje_ispravka as I
    rijeci = []          # [i odsječka, riječ, tokeni (jednakovrijedni zapis), boja]
    for i, o in enumerate(ods):
        for w in o["tekst"].split():
            rijeci.append([i, w, I.jednakovrijedno(w), BIJELA])
    zad = [(k, t) for k, r in enumerate(rijeci) if ods[r[0]]["uloga"] != "pokusaj" for t in r[2]]
    ref = I.jednakovrijedno(ref_tekst)
    sm = difflib.SequenceMatcher(None, [t for _, t in zad], ref, autojunk=False)
    krive, krivih, ispustenih = set(), 0, 0
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        if op == "equal":
            continue
        krive.update(k for k, _ in zad[a1:a2])
        krivih += a2 - a1
        ispustenih += max(0, (b2 - b1) - (a2 - a1))
    for k in krive:
        rijeci[k][3] = CRVENA
    pok = 0
    for r in rijeci:
        if ods[r[0]]["uloga"] == "pokusaj":
            r[3] = NARANCASTA
            pok += 1
    po_odsjecku = [[(w, b) for i, w, _, b in rijeci if i == k] for k in range(len(ods))]
    return po_odsjecku, {"krivih": len(krive), "krivih_tokena": krivih, "ispustenih": ispustenih, "rijeci_pokusaja": pok,
                         "pokusaja": sum(o["uloga"] == "pokusaj" for o in ods), "rijeci_ref": len(ref),
                         "odsjecaka": len(ods), "trajanje": round(sum(o["do"] - o["od"] for o in ods), 2)}


def podaci():
    uz = uzimanja()
    ref = referenca_teksta(uz=uz)
    d = {"od": OD, "do": DO, "referenca": ref,
         "uzimanja": u_prozoru(uz)}
    for v in VERZIJE:
        ods = odsjecci_verzije(v, uz=uz)
        boje, oc = oboji(ods, ref)
        d[v] = {"odsjecci": ods, "boje": boje, "ocjena": oc}
    return d


# ============================================================================ video
def izlazna_vremena(ods):
    """[(početak u videu, odsječak)] — odsječci jedan za drugim, kao render."""
    t, out = 0.0, []
    for o in ods:
        out.append((round(t, 3), o))
        t += o["do"] - o["od"]
    return out


def izraz_glave(ods, x0=LX, w=LW, od=OD, do=DO):
    """ffmpeg izraz za x glave reprodukcije: vrijeme videa → mjesto u IZVORNOM zvuku (preskače izrezano)."""
    iv = izlazna_vremena(ods)
    k = w / (do - od)
    izraz = f"{x0 + k * (iv[-1][1]['od'] - od):.2f}+{k:.4f}*(t-{iv[-1][0]:.3f})"
    for t0, o in reversed(iv[:-1]):
        sljedeci = t0 + (o["do"] - o["od"])
        izraz = f"if(lt(t,{sljedeci:.3f}),{x0 + k * (o['od'] - od):.2f}+{k:.4f}*(t-{t0:.3f}),{izraz})"
    return izraz


def ass_titl(put, ods, boje):
    import make_demo_m18 as M18
    zag = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           "Style: T,Montserrat ExtraBold,31,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,9,0,"
           "2,80,80,28,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for (t0, o), ws in zip(izlazna_vremena(ods), boje):
        t1 = t0 + (o["do"] - o["od"]) - 0.02
        tekst = " ".join("{\\c" + M18.ass_boja(b) + "}" + w for w, b in ws)
        if o["uloga"] == "pokusaj":
            tekst = "{\\c" + M18.ass_boja(NARANCASTA) + "}[PONOVLJENO] " + tekst
        ev.append(f"Dialogue: 0,{M18.ass_vrijeme(t0)},{M18.ass_vrijeme(t1)},T,,0,0,0,,{tekst}")
    Path(put).write_text(zag + "\n".join(ev) + "\n", encoding="utf-8")
    return put


def trake(d, v):
    """HTML: što je izgovoreno (uzimanja: zadrži / pokušaj) i što Shofe zadrži (odsječci verzije), u izvornom
    vremenu isječka."""
    T0, T = d["od"], d["do"] - d["od"]
    html, y = [], LY

    def x(t):
        return LX + LW * (max(t, T0) - T0) / T

    def red(naslov, iv):
        nonlocal y
        html.append(f"<div class='tn' style='top:{y}px'>{naslov}</div>")
        y += 22
        html.append(f"<div class='tr0' style='top:{y}px'></div>")
        for a, b, boja in iv:
            html.append(f"<i class='tb' style='top:{y}px;left:{x(a):.1f}px;width:{max(2, x(b) - x(a)):.1f}px;"
                        f"background:{boja}'></i>")
        y += RED + RAZMAK + 6

    red("IZGOVORENO: <span style='color:#4caf7a'>■ ZADRŽATI</span> &nbsp; <span style='color:#56616d'>■ "
        "LAŽNI POČETAK / POKUŠAJ</span>",
        [(u["s"], min(u["e"], d["do"]), ZELENA if u["uloga"] == "zadrzi" else SIVA) for u in d["uzimanja"]])
    red("ŠTO SHOFE OSTAVI U VIDEU: <span style='color:#4caf7a'>■ DOBRO</span> &nbsp; <span style='color:#f4a259'>"
        "■ POKUŠAJ OSTAO U VIDEU</span>",
        [(o["od"], o["do"], NARANCASTA if o["uloga"] == "pokusaj" else ZELENA) for o in d[v]["odsjecci"]])
    return "".join(html), y


CSS20 = """
.tn{position:absolute;left:%(x)dpx;font-size:14px;letter-spacing:.08em;color:#9fb0bf;font-weight:800}
.tr0{position:absolute;left:%(x)dpx;width:%(w)dpx;height:%(r)dpx;background:#0b0f14;border-radius:4px}
.tb{position:absolute;height:%(r)dpx;border-radius:3px}
.kut{background:#0b0f14;border-radius:12px;padding:12px 16px;font-size:19px;line-height:1.4;color:#e9eef3}
.kut b{color:#f4a259}
.tab{display:flex;flex-direction:column;gap:5px}
.th,.trr{display:grid;gap:12px;align-items:center}
.th{font-size:13.5px;letter-spacing:.06em;color:#9fb0bf;font-weight:800}
.trr{background:#0b0f14;border-radius:10px;padding:7px 14px;font-size:19px;color:#e9eef3}
.trr small{display:block;font-size:13px;color:#9fb0bf}
.trr b{font-size:22px;color:#f4a259}.trr b.ok{color:#4caf7a}.trr b.lose{color:#e07a5f}
.niz{display:flex;gap:10px;align-items:stretch}
.niz div{flex:1;background:#0b0f14;border-radius:10px;padding:10px 12px;font-size:16px;color:#9fb0bf;line-height:1.3}
.niz b{display:block;font-size:34px;color:#e9eef3;font-weight:900}
.niz .zad b{color:#4caf7a}.niz .los b{color:#e07a5f}
"""


def broj(x, dec=0):
    s = f"{x:.{dec}f}".replace(".", ",").replace("-", "−")
    return "0" if s in ("−0", "−0,0") else s


def mnozina(n, jedan, dva, pet):
    """Hrvatski: 1 kriva riječ, 2–4 krive riječi, 5+ krivih riječi (11–14 = pet)."""
    if n % 10 == 1 and n % 100 != 11:
        return jedan
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return dva
    return pet


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    k = []
    # 0 uvod
    k.append(M4.kartica("M20 · EPIZODA IZ AUTA OD POČETKA DO KRAJA", "Sat u autu, motor upaljen — brzo i čisto", [
        "1. <b>Brzina:</b> karta epizode od 60 min s bučnim diktafonom — do prvog prijedloga ≤ 20 min.",
        "2. <b>Ponovljeni pokušaji</b> u buci auta: zapneš, kreneš ispočetka — u videu ostaje jednom.",
        "3. <b>Titl iz auta nakon Claudea</b>: koliko krivih riječi ostane kad motor tutnji.",
        "Na kraju: isti reel u buci auta, Shofe + Claude prije M20 i sada."], top=TOP))
    # 1 brzina
    kol = "1.5fr 1.6fr 1.2fr 1fr"
    red = "".join(
        f"<div class='trr' style='grid-template-columns:{kol}'><span>{e(a)}</span><span>{e(b)} · <small "
        f"style='display:inline'>{e(c)}</small></span><span>{broj(kar, 1)} min</span><span><b class='ok'>"
        f"{broj(m, 1)} min</b>{f' <small>prije {broj(p, 1)}</small>' if p else ''}</span></div>"
        for a, b, c, m, kar, p in BRZINA)
    tab = (f"<div class='tab'><div class='th' style='grid-template-columns:{kol}'><span>DIKTAFON</span>"
           f"<span>RAČUNALO (4 PROCESORA)</span><span>KARTA</span><span>DO PRVOG PRIJEDLOGA</span></div>{red}</div>")
    k.append(M4.kartica("1 · BRZINA: EPIZODA OD 60 MIN U BUCI AUTA", "≤ 20 min na sva četiri stroja", extra=(
        "<p style='font-size:20px'>Tri kamere u autu + diktafon, Parakeet, cijela karta (tekst, govornici, kamere, "
        "pjesma, poglavlja). Cilj iz specifikacije: karta ≤ 20 min.</p>" + tab +
        "<div class='kut' style='margin-top:8px'>• Najsporiji stroj bio je 21,1 min — sad 19,9: Parakeet i "
        "govornici broje <b>fizičke jezgre</b> (2 niti brže od 4 na istom stroju, isti tekst).<br>• U buci: tekst "
        "19,8 % krivih riječi (čisto 11,8 %), govornik 100 %, kamera 95 %, <b>pjesma benda nađena 99 %</b> (prije "
        "M20 u buci nije).</div>"), top=TOP))
    # 2 pokušaji
    p = POKUSAJI
    k.append(M4.kartica("2 · PONOVLJENI POKUŠAJI U BUCI AUTA", f"Izbačeno {p['prije']} → {p['sada']} od {p['od']}",
                        extra=(
        "<p style='font-size:20px'>5 reelova pravog hrvatskog govora s lažnim početcima i ponovljenim rečenicama, "
        "buka auta 10 dB:</p>"
        f"<div class='niz'><div class='los'><b>{p['prije']} / {p['od']}</b>prije M20 izbačeno</div>"
        f"<div class='zad'><b>{p['sada']} / {p['od']}</b>sada (96 %)</div>"
        f"<div><b>{p['dvaput_prije']} → {p['dvaput_sada']}</b>misli dvaput u videu</div>"
        f"<div><b>{p['krivo_sada']}</b>krivo izbačenih (dobra rečenica)</div></div>"
        "<div class='kut' style='margin-top:8px'>• Kad whisper u buci pokušaj ne zapiše, sad ga čuje "
        "<b>Parakeet</b> (drugi slušatelj) — prije je to bila „stanka” pa je pokušaj ostao.<br>• Kad ga zapiše "
        "iskrivljeno („Profesoreca … dan diju” / „Profesorica … Dandiju”), pokušaj se sad traži i "
        f"<b>po slovima</b>, ne samo po riječima.<br>• U tišini isto kao prije ({p['tisina_sada']} / {p['od']}).</div>"),
        top=TOP))
    # 3 titl
    t = TITL
    k.append(M4.kartica("3 · TITL IZ AUTA NAKON CLAUDEA", "Pogrešnih riječi u minuti: 35,9 → 9,4", extra=(
        "<p style='font-size:20px'>Isti reelovi, korak 7 (Claude ispravlja titl uz drugog slušatelja), četiri "
        "zasebna Claudea bez ključa:</p>"
        f"<div class='niz'><div class='los'><b>{broj(t['buka_prije_claudea'], 1)}</b>buka, prije Claudea</div>"
        f"<div><b>{broj(t['buka_m20_2b'], 1)}</b>buka, Claude, prije M20.3</div>"
        f"<div class='zad'><b>{broj(t['buka'], 1)}</b>buka, Claude, sada</div>"
        f"<div><b>{broj(t['tisina'], 1)}</b>tišina, Claude (prije Claudea {broj(t['tisina_prije_claudea'], 1)})</div>"
        "</div><div class='kut' style='margin-top:8px'>• Najveći razred u buci bio je ponovljeni pokušaj u titlu: "
        f"<b>{t['pokusaj_prije']} → {t['pokusaj_sada']} riječi</b> — riješeno montažom, ne titlom.<br>• Ostatak "
        f"(~{broj(t['oba_krivo'][0], 1)}–{broj(t['oba_krivo'][1], 1)} / min) su riječi koje <b>ni whisper ni "
        "Parakeet</b> nisu čuli točno — tu ni Claude ne može znati što je rečeno.<br>• Cilj „najviše 2 riječi "
        "na reelu” u buci auta još nije dosegnut.</div>"), top=TOP))
    # 4, 5 reprodukcije
    for i, v in enumerate(VERZIJE):
        oc = d[v]["ocjena"]
        korak = (f"ISTI REEL U BUCI AUTA · {i + 1} / 2 · "
                 + ("PRIJE M20 (0.99.56 + CLAUDE)" if v == "prije" else "SADA (0.99.61 + CLAUDE)"))
        nasl = ((f"{oc['pokusaja']} {mnozina(oc['pokusaja'], 'pokušaj', 'pokušaja', 'pokušaja')} u videu"
                 if oc["pokusaja"] else "Bez pokušaja u videu")
                + f" · {oc['krivih']} {mnozina(oc['krivih'], 'kriva riječ', 'krive riječi', 'krivih riječi')}")
        txt = (f"{broj(d['do'] - d['od'])} s snimke → {broj(oc['trajanje'])} s videa. Titl = Claudeov ispravak "
               f"teksta koji Shofe zadrži. Bijelo = kao izgovoreno, crveno = drukčije, narančasto = pokušaj ostao "
               f"u videu" + (f" ({oc['rijeci_pokusaja']} riječi)." if oc["rijeci_pokusaja"] else "."))
        k.append(M4.kartica(korak, nasl, [f"<span style='font-size:20px;line-height:1.3'>{e(txt)}</span>"],
                            extra=trake(d, v)[0], top=TOP))
    # 6 probaj
    k.append(M4.kartica("PROBAJ", "Reel ili epizoda iz auta, motor upaljen", [
        "1. Snimi reel u autu i <b>namjerno zapni</b> 2–3 puta (kreni, stani, počni ispočetka) → je li svaka misao "
        "u videu jednom?",
        "2. Pusti korak 7 (Claude ispravlja titl): <b>koliko riječi</b> moraš još ispraviti?",
        "3. Duga epizoda iz auta: koliko traje do prvog prijedloga na tvom laptopu? (i #81: doctor.py --brzina)",
        "4. Ako je nešto gore nego prije: SHOFE_DRUGI_RUPE=0 vraća staro — javi u issue."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + CSS20 % {"x": LX, "w": LW, "r": RED}
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css), trake(d, "sada")[1]


def dekodiraj(put):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(Path(put).resolve()), "-f", "f32le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


def zvuk_verzije(x, ods, pocetak=ZVUK_OD, rub=0.012):
    """Zadržani odsječci jedan za drugim (kao render), s kratkim pretapanjem na rubu da rez ne pucne."""
    import numpy as np
    dijelovi = []
    n = int(rub * SR)
    for o in ods:
        a, b = int(round((o["od"] - pocetak) * SR)), int(round((o["do"] - pocetak) * SR))
        y = np.array(x[max(a, 0):min(b, len(x))], np.float32)
        if len(y) > 2 * n:
            r = np.linspace(0, 1, n, dtype=np.float32)
            y[:n] *= r
            y[-n:] *= r[::-1]
        dijelovi.append(y)
    return np.concatenate(dijelovi) if dijelovi else np.zeros(1, np.float32)


def reprodukcija(rad, d, x, v, kartica_png, kraj_trake):
    import numpy as np
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    ods = d[v]["odsjecci"]
    ime = f"rep_{v}"
    ass_titl(rad / f"{ime}.ass", ods, d[v]["boje"])
    y = zvuk_verzije(x, ods)
    wav = rad / f"{ime}.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y * 1.3, -1, 1) * 32767).astype("<i2").tobytes())
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)
    D = len(y) / SR
    vis = kraj_trake - LY + 4
    glava = izraz_glave(ods)

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=white@0.9:s=3x{vis}:r=30[k];"
              f"[bg][k]overlay=x='{glava}-1':y={LY - 2}:shortest=1,"
              f"subtitles=f={ime}.ass:fontsdir=fonts,fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or podaci()
    x = dekodiraj(ZVUK)
    png, kraj = kartice(rad, d)
    dijelovi = {v: reprodukcija(rad, d, x, v, png[4 + i], kraj) for i, v in enumerate(VERZIJE)}
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    # slika: kadar „prije” usred prvog pokušaja koji je ostao u videu + kadar „sada” usred „Profesorica …”
    kadrovi = []
    for v, uvjet in (("prije", lambda o: o["uloga"] == "pokusaj"),
                     ("sada", lambda o: o["tekst"].startswith("Profesorica"))):
        iv = izlazna_vremena(d[v]["odsjecci"])
        t0, o = next((p for p in iv if uvjet(p[1])), max(iv, key=lambda p: len(p[1]["tekst"])))
        kadar, tmp = rad / f"kadar_{v}.png", rad / f"kadar_{v}.mp4"
        dijelovi[v](tmp)
        M2.ff("-ss", f"{t0 + (o['do'] - o['od']) / 2:.2f}", "-i", tmp.resolve(), "-frames:v", "1", kadar.resolve())
        kadrovi.append(kadar)
    M2.ff("-i", kadrovi[0].resolve(), "-i", kadrovi[1].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M20_auto.png").resolve())
    plan = [("k", png[0], 9.0), ("k", png[1], 14.0), ("k", png[2], 14.0), ("k", png[3], 14.0)]
    for i, v in enumerate(VERZIJE):
        plan += [("k", png[4 + i], 6.0), ("f", dijelovi[v])]
    plan += [("k", png[6], 12.0)]
    M4.slozi(plan, DEMO / "M20_auto.mp4", rad, (M4.EW, M4.EH))
    return {"isjecak": {"reel": REEL, "od": d["od"], "do": d["do"]},
            **{v: d[v]["ocjena"] for v in VERZIJE}}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("reel", help="mapa make_buka_auta.py napravi (govor.wav, referenca.json)")
        ap.add_argument("--izlaz", required=True)
        ap.add_argument("--od", type=float, default=ZVUK_OD)
        ap.add_argument("--do", type=float, default=ZVUK_DO)
        a = ap.parse_args()
        zvuk(a.reel, a.izlaz, a.od, a.do)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "podaci":
        d = podaci()
        for v in VERZIJE:
            print(v, json.dumps(d[v]["ocjena"], ensure_ascii=False))
            for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
                print(f"  {o['od']:7.2f}–{o['do']:7.2f} {o['uloga']:8s} "
                      + " ".join(w if b == BIJELA else f"[{w}]" for w, b in ws))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m20_"))
    rad.mkdir(parents=True, exist_ok=True)
    print(json.dumps(napravi_demo(rad), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
