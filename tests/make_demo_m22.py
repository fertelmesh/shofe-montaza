"""Demo za pregled prekretnice M22 (whisperove izmišljotine u buci auta: „Hvala što pratite kanal” u titlu,
propušten ponovljeni pokušaj, jaka buka 5 dB, duge stanke i radio u stankama) → demo/.

  python tests/make_demo_m22.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m22.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m22.py podaci           titl i ocjena isječka prije / sada (bez videa)
  python tests/make_demo_m22.py zvuk REEL --izlaz MAPA [--od 114 --do 161]   (CI, demo_m22.yml) → log
  python tests/make_demo_m22.py uvoz LOG                                     log posla → tests/fixtures/demo_m22/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- zvuk: reel „isto” iz `pokusaji.yml` (FLEURS hr test, CC BY 4.0, `make_pokusaji.py isto --reelova 1 --minuta 3
  --isto-citanje --sjeme 29`) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB u govornom pojasu
  (`make_buka_auta.py napravi`) — isti zvuk kao run 50357932608 (M21.4b, paket `tests/fixtures/pokusaji_buka/
  m21_4b/`); oba skripta su deterministička (sjeme). Izrezan u CI-ju (`demo_m22.yml`) jer FLEURS i DEMAND iz
  agentova okruženja nisu dostupni; uz zvuk idu vremena uzimanja pa `uvoz` provjeri da je isti reel kao u paketu.
- riječi: whisper turbo + Parakeet (drugi slušatelj) iz tog runa (Shofe 0.99.70, put „govor u buci”) — iste za
  obje verzije; razlika je samo ono što Shofe s njima napravi:
  „prije M22” = obrada 0.99.70 (`SHOFE_DRUGI_IZMISLJOTINE=0`, `SHOFE_DRUGI_POKUSAJI=0`),
  „sada” = obrada ovog Shofea (0.99.71+: YouTube izmišljotina → riječi drugog slušatelja, M22.1; pokušaji i po
  tekstu drugog slušatelja, M22.2b). Oboje kroz pravi transcribe / slusatelj / plan.py (`mjerenje_naredbi._radovi`).
- titl = tekst koji Shofe zadrži, PRIJE Claudeova koraka 7 (M22 je radio na tome što Shofe da Claudeu).
Boje riječi kao u demu M20 (`make_demo_m20.oboji`): bijela = kao izgovoreno, crvena = drukčije od izgovorenog,
narančasta = ponovljeni pokušaj ostao u videu. Isječak (isto_reel1, 116,6–158,4 s, misli 7–9, svaka s lažnim
početkom) počinje i završava u stanci; u misli 8 whisper je u buci ponovni početak „Udarači srednjeg reda Sachin
Tendulkar” zapisao kao „Hvala što pratite kanal”, pa plan.py prije M22 nije vidio ponavljanje.
"""
import argparse
import contextlib
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_demo_m20 as M20  # noqa: E402
import make_demo_m21 as M21  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m22"
ZVUK = FIX / "reel_buka.opus"
INFO = FIX / "reel_buka.json"
PAKET = ROOT / "tests" / "fixtures" / "pokusaji_buka" / "m21_4b" / "paket_buka.json.gz"
REEL = "isto_reel1"
SR = M20.SR
ZVUK_OD, ZVUK_DO = 114.0, 161.0         # što CI izreže (s izvornog reela)
OD, DO = 116.6, 158.4                   # isječak demoa (misli 7, 8, 9)
MISAO = 8                               # misao s izmišljotinom i propuštenim pokušajem
MARKERI = {"zvuk": ("=== DEMO M22 ZVUK POCETAK ===", "=== DEMO M22 ZVUK KRAJ ==="),
           "info": ("=== DEMO M22 INFO POCETAK ===", "=== DEMO M22 INFO KRAJ ===")}
VERZIJE = ("prije", "sada")
PRIJE_ENV = {"SHOFE_DRUGI_IZMISLJOTINE": "0", "SHOFE_DRUGI_POKUSAJI": "0"}
IZVOR = M20.IZVOR
TOP = "PREGLED M22 · IZMIŠLJOTINE U BUCI AUTA"
BIJELA, CRVENA, NARANCASTA = M20.BIJELA, M20.CRVENA, M20.NARANCASTA
LX, LY = M20.LX, M20.LY
broj, mnozina = M20.broj, M20.mnozina

# brojke M22 (ROADMAP M21.4b, M22.1, M22.2a, M22.2b, M22.3a, M22.3b; ODLUKE.md)
FRAZE = {"reelova_prije": 2, "reelova_sada": 0, "od": 5, "runova": 3}
POKUSAJI = {"10_prije": 49, "10_sada": 50, "5_prije": 44, "5_sada": 49, "tisina_prije": 49, "tisina_sada": 50,
            "od": 50, "krivo": 0}
STANKE = {"stanki": 19, "sekundi": 151, "ostalo_s": 0.2, "glazba_ostalo_s": 0.27, "glazba_prije_s": 1.2,
          "pjevac": "Señor Besha."}
TITL = {"prije_claudea_10": 27.1, "prije_claudea_5": (46.4, 43.2)}


# ============================================================================ CI: isječak zvuka u log
def zvuk(reel, izlaz, od=ZVUK_OD, do=ZVUK_DO, ispis=print):
    """REEL (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/reel_buka.opus i reel_buka.json
    (vremena uzimanja u prozoru, za provjeru da je isti reel kao u paketu), oboje base64 u ispis."""
    reel, izlaz = Path(reel), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((reel / "referenca.json").read_text(encoding="utf-8"))
    out = izlaz / "reel_buka.opus"
    M21._opus(reel / "govor.wav", out, od, do, SR, 40)
    info = {"od": od, "do": do, "izvor": IZVOR, "trajanje_reela": ref.get("trajanje"), "sjeme": ref.get("sjeme"),
            "uzimanja": M20.uzimanja_u_prozoru(ref, od, do)}
    (izlaz / "reel_buka.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    b = out.read_bytes()
    ispis(f"reel {reel} {od:.1f}–{do:.1f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}, "
          f"uzimanja {info['uzimanja']}", flush=True)
    M20._ispisi_b64(b, *MARKERI["zvuk"], ispis)
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def uzimanja(paket=PAKET):
    with gzip.open(paket, "rt", encoding="utf-8") as f:
        return json.load(f)[REEL]["referenca"]["uzimanja"]


def provjeri_isti_reel(info, paket=PAKET):
    """Vremena uzimanja iz CI-ja = vremena u paketu runa 50357932608 (isti zvuk, iste riječi)."""
    nasa = M20.uzimanja_u_prozoru({"uzimanja": uzimanja(paket)}, info["od"], info["do"])
    return nasa == info["uzimanja"], nasa


def uvoz(log, zvuk_=ZVUK, info_=INFO):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m22/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(b["info"].decode("utf-8"))
    isti, nasa = provjeri_isti_reel(info)
    if not isti:
        sys.exit(f"reel iz CI-ja nije isti kao u paketu: {info['uzimanja']} ≠ {nasa}")
    Path(zvuk_).parent.mkdir(parents=True, exist_ok=True)
    Path(zvuk_).write_bytes(b["zvuk"])
    Path(info_).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return zvuk_, info_


# ============================================================================ podaci (lokalno, bez modela)
@contextlib.contextmanager
def _okolina(v):
    """„prije” = obrada 0.99.70 (bez M22.1 i M22.2b), „sada” = ovaj Shofe."""
    stari = {k: os.environ.get(k) for k in PRIJE_ENV}
    for k, x in PRIJE_ENV.items():
        if v == "prije":
            os.environ[k] = x
        else:
            os.environ.pop(k, None)
    try:
        yield
    finally:
        for k, x in stari.items():
            if x is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = x


def obrada(v, rad):
    """Riječi iz paketa kroz transcribe / slusatelj / plan.py verzije → (projekt, ocjena mjerenja pokušaja)."""
    import mjerenje_naredbi as mn
    import mjerenje_pokusaja as mp
    with _okolina(v):
        r = mn._radovi(str(PAKET), Path(rad) / v)[REEL]
        return r / "projekt", mp.ocijeni_rad(r)


def odsjecci_projekta(projekt, od=OD, do=DO, uz=None):
    """Zadržani odsječci (edit.json) u isječku: {id, od, do, tekst, izvorni, uloga}."""
    uz = uz if uz is not None else uzimanja()
    edit = json.loads((Path(projekt) / "edit.json").read_text(encoding="utf-8"))
    out = []
    for o in sorted(edit["odsjecci"], key=lambda s: s["od"]):
        if not o.get("zadrzi", True) or o["do"] <= od or o["od"] >= do:
            continue
        t = o["tekst"].strip()
        out.append({"id": o["id"], "od": max(o["od"], od), "do": min(o["do"], do), "tekst": t, "izvorni": t})
    return uloge(out, uz)


def uloge(ods, uz, najmanje_s=2.0):
    """„pokusaj” = odsječak iz vremena lažnog početka čije se riječi (≥ 50 %) ponove u onome što je IZGOVORENO u
    zadržanom uzimanju iste misli (referenca FLEURS-a), a od tog uzimanja video zadrži ≥ 2 s — misao se čuje
    dvaput. Za razliku od `make_demo_m20.uloge` (usporedba s whisperovim tekstom) ovo vidi i pokušaj čiji je
    ponovni početak whisper zapisao kao izmišljotinu („Hvala što pratite”) — baš onaj koji M22 popravlja."""
    for o in ods:
        u = M20.uzimanje(o, uz)
        o["uloga"] = "zadrzi"
        if u is None or u["uloga"] != "pokusaj":
            continue
        for z in uz:
            if z["misao"] != u["misao"] or z["uloga"] != "zadrzi":
                continue
            cuje = sum(max(0.0, min(x["do"], z["e"]) - max(x["od"], z["s"])) for x in ods)
            if cuje >= najmanje_s and M20.ponavlja(o["tekst"], z["t"]) >= 0.5:
                o["uloga"] = "pokusaj"
    return ods


FRAZA = {"hvala", "što", "pratite", "kanal"}


def izmisljenih(boje):
    """Crvene riječi titla iz YouTube fraze („kanal i Hvala što pratite”) — riječi koje nitko nije rekao."""
    return sum(b == CRVENA and M20._norm(w) in FRAZA for ws in boje for w, b in ws)


def redci_ispisa(projekt, od=OD, do=DO):
    """Redci transcript.txt (Shofeov popis za Claudea) čiji odsječak počinje u isječku misli 8."""
    import re
    out = []
    for r in (Path(projekt) / "transcript.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*X?\s*#\d+\s+(\d+):(\d+\.\d+)-", r)
        if m and od <= int(m.group(1)) * 60 + float(m.group(2)) < do:
            out.append(r.rstrip())
    return out


def podaci(rad=None):
    uz = uzimanja()
    ref = M20.referenca_teksta(OD, DO, uz)
    d = {"od": OD, "do": DO, "referenca": ref, "uzimanja": M20.u_prozoru(uz, OD, DO)}
    misao = [u for u in uz if u["misao"] == MISAO]
    m_od, m_do = min(u["s"] for u in misao) - 0.5, max(u["e"] for u in misao) + 0.3
    with tempfile.TemporaryDirectory(prefix="shofe_m22_") as tmp:
        for v in VERZIJE:
            projekt, oc = obrada(v, rad or tmp)
            ods = odsjecci_projekta(projekt, uz=uz)
            boje, ocj = M20.oboji(ods, ref)
            d[v] = {"odsjecci": ods, "boje": boje, "ocjena": ocj, "izmisljenih": izmisljenih(boje), "ispis": redci_ispisa(projekt, m_od, m_do),
                    "reel": {k: oc[k] for k in ("pokusaja", "izbaceno", "krivo", "okrnjeno", "wer_zadrzano")},
                    "misao": [{k: u.get(k) for k in ("uloga", "izbacen", "tekst")} for u in oc["uzimanja"]
                              if u["misao"] == MISAO]}
    return d


# ============================================================================ video
CSS22 = """
.isp{background:#0b0f14;border-radius:10px;padding:8px 12px;font:15px/1.45 'DejaVu Sans Mono',monospace;color:#cfd8e0;
white-space:pre-wrap;word-break:break-word}
.isp .x{color:#56616d}.isp .los{color:#ff6b5b;font-weight:700}.isp .ok{color:#4caf7a;font-weight:700}
.isp small{display:block;font:800 13px/1.6 sans-serif;letter-spacing:.06em;color:#9fb0bf}
"""


def _isp_html(redci):
    """Redci Shofeova popisa → HTML: izbačeni sivo, YouTube fraza crveno, „čuo samo Parakeet” zeleno."""
    import re
    import make_demo_m2 as M2
    out = []
    for r in redci:
        r = re.sub(r"\s{3,}", "  ", r.strip())
        h = M2.e(r)
        h = re.sub(r"(Hvala što pratite|kanal i)", r"<span class='los'>\1</span>", h)
        h = re.sub(r"(\[čuo samo Parakeet: [^\]]*\])", r"<span class='ok'>\1</span>", h)
        out.append(f"<span class='x'>{h}</span>" if r.startswith("X ") else h)
    return "\n".join(out)


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    k = []
    p, f, s = POKUSAJI, FRAZE, STANKE
    # 0 uvod
    k.append(M4.kartica("M22 · IZMIŠLJOTINE U BUCI AUTA", "Riječi koje nitko nije rekao", [
        "Kad motor tutnji, whisper ponekad „čuje” <b>„Hvala što pratite kanal”</b> — rečenicu s YouTube titlova "
        "na kojima je učio — umjesto onoga što si stvarno rekao.",
        f"1. <b>Izmišljotina u titlu:</b> {f['reelova_prije']} od {f['od']} reelova iz auta → {f['reelova_sada']}.",
        f"2. <b>Ponovljeni pokušaji u buci:</b> {p['10_prije']} → {p['10_sada']} od {p['od']}, u jakoj buci "
        f"{p['5_prije']} → {p['5_sada']}.",
        "3. <b>Duge stanke i radio</b> između rečenica: ni jedna izmišljena riječ.",
        "Na kraju: isti reel iz auta, Shofe prije M22 i sada."], top=TOP))
    # 1 kako: Shofeov popis za Claudea prije / sada
    k.append(M4.kartica("1 · ŠTO SHOFE ZAPIŠE", "Drugi slušatelj čuje što je rečeno — uzmu se njegove riječi",
                        extra=(
        "<p style='font-size:18px;margin:4px 0'>Misao „Udarači srednjeg reda Sachin Tendulkar i Rahul Dravid…” "
        "rečena dvaput (prvi put prekinuta). Whisper je ponovni početak u buci zapisao kao YouTube frazu; "
        "Parakeet (drugi slušatelj) je na istom mjestu čuo govor. Shofeov popis za Claudea (X = izbačeno):</p>"
        f"<div class='isp'><small>PRIJE M22</small>{_isp_html(d['prije']['ispis'])}</div>"
        f"<div class='isp' style='margin-top:6px'><small>SADA</small>{_isp_html(d['sada']['ispis'])}</div>"),
        top=TOP))
    # 2 brojke
    k.append(M4.kartica("2 · POKUŠAJI I JAKA BUKA", f"Pokušaji u buci {p['10_prije']} → {p['10_sada']} od "
                        f"{p['od']}", extra=(
        "<p style='font-size:20px'>5 reelova pravog hrvatskog govora s lažnim početcima, buka auta (DEMAND):</p>"
        f"<div class='niz'><div class='zad'><b>{p['10_sada']} / {p['od']}</b>buka 10 dB, na {f['runova']} "
        f"računala (prije {p['10_prije']})</div>"
        f"<div class='zad'><b>{p['5_sada']} / {p['od']}</b>jaka buka 5 dB (prije {p['5_prije']})</div>"
        f"<div class='zad'><b>{p['tisina_sada']} / {p['od']}</b>tišina (prije {p['tisina_prije']})</div>"
        f"<div><b>{p['krivo']}</b>krivo izbačenih (dobra rečenica)</div></div>"
        "<div class='kut' style='margin-top:8px'>• Kad whisper u jakoj buci lažni početak zapiše toliko krivo da se "
        "ponavljanje ne vidi, Shofe ga sad traži i <b>u tekstu drugog slušatelja</b> (napomena „auto, čuo "
        "Parakeet”).<br>• Whisper nije uvijek isti ni na istom procesoru — zato je mjereno na 3 računala; fraza "
        "„H Hvala što” s jednog od njih je sad popravljena.<br>• Titl prije Claudea u buci 10 dB: "
        f"{broj(TITL['prije_claudea_10'], 1)} krivih riječi u minuti; u jakoj buci "
        f"{broj(TITL['prije_claudea_5'][0], 1)} → {broj(TITL['prije_claudea_5'][1], 1)}.</div>"), top=TOP))
    # 3 duge stanke i radio
    k.append(M4.kartica("3 · DUGE STANKE I RADIO", "Stanka bez govora ostaje bez riječi — i izreže se", extra=(
        f"<p style='font-size:20px'>Isti reelovi s {s['stanki']} dugih stanki (3–15 s, ukupno {s['sekundi']} s) "
        "između rečenica — kao kad u autu razmišljaš što ćeš reći:</p>"
        f"<div class='niz'><div class='zad'><b>0</b>izmišljenih riječi u stankama (buka vožnje)</div>"
        f"<div class='zad'><b>≤ {broj(s['ostalo_s'], 1)} s</b>od svake stanke ostane u videu</div>"
        f"<div class='zad'><b>0</b>riječi kad u stanci svira radio (prije: „{e(s['pjevac'])}”)</div></div>"
        "<div class='kut' style='margin-top:8px'>• Glazba s radija je govoru najsličniji zvuk: Parakeet je "
        f"pjevača „čuo” kao „{e(s['pjevac'])}” i to je bilo u titlu, s {broj(s['glazba_prije_s'], 1)} s pjesme u "
        "videu.<br>• Sad riječi drugog slušatelja iz stanke ulaze samo kad je siguran; pravi govor je na svih 70 "
        "testnih reelova siguran, pjevač nije. Pjesma u stanci se izreže (ostane "
        f"≤ {broj(s['glazba_ostalo_s'], 2)} s).</div>"), top=TOP))
    # 4, 5 reprodukcije
    for i, v in enumerate(VERZIJE):
        oc = d[v]["ocjena"]
        korak = (f"ISTI REEL IZ AUTA · {i + 1} / 2 · "
                 + ("PRIJE M22 (0.99.70)" if v == "prije" else "SADA (M22)"))
        iz = d[v]["izmisljenih"]
        nasl = ((f"{oc['pokusaja']} {mnozina(oc['pokusaja'], 'pokušaj', 'pokušaja', 'pokušaja')} u videu"
                 if oc["pokusaja"] else "Bez pokušaja u videu")
                + (" · „Hvala što pratite” u titlu" if iz else " · bez izmišljene fraze"))
        txt = (f"{broj(d['do'] - d['od'])} s snimke → {broj(oc['trajanje'])} s videa. Titl = tekst koji Shofe "
               f"zadrži, prije Claudeova ispravka. Bijelo = kao izgovoreno, crveno = drukčije "
               f"({oc['krivih']}), narančasto = pokušaj ostao u videu"
               + (f" ({oc['rijeci_pokusaja']} riječi)." if oc["rijeci_pokusaja"] else ".")
               + ("" if iz else " Imena u buci ne čuje točno ni drugi slušatelj — to je posao koraka 7 "
                  "(Claude i rječnik imena)."))
        k.append(M4.kartica(korak, nasl, [f"<span style='font-size:20px;line-height:1.3'>{e(txt)}</span>"],
                            extra=M20.trake(d, v)[0], top=TOP))
    # 6 probaj
    k.append(M4.kartica("PROBAJ", "Reel iz auta — motor, radio, stanke", [
        "1. Snimi reel u autu s upaljenim motorom, <b>zapni 2–3 puta</b> i napravi koju dulju stanku → je li svaka "
        "misao u videu jednom i ima li u titlu riječi koje nisi rekao („Hvala što pratite”, „Pozdrav” …)?",
        "2. Pusti <b>radio tiho</b> dok šutiš između rečenica → ostane li pjesma ili koja „riječ” iz nje u videu?",
        "3. Ako je nešto gore nego prije: SHOFE_DRUGI_IZMISLJOTINE=0 ili SHOFE_DRUGI_POKUSAJI=0 vraća staro — javi.",
        "4. Pitanja iz ranijih pregleda (#292, #270, #81) i dalje vrijede."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + M20.CSS20 % {"x": LX, "w": M20.LW, "r": M20.RED} + CSS22
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css), M20.trake(d, "sada")[1]


def reprodukcija(rad, d, x, v, kartica_png, kraj_trake):
    """Kao make_demo_m20.reprodukcija, s isječkom M22."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    ods = d[v]["odsjecci"]
    ime = f"rep_{v}"
    M20.ass_titl(rad / f"{ime}.ass", ods, d[v]["boje"])
    y = M20.zvuk_verzije(x, ods, pocetak=ZVUK_OD)
    wav = M21._wav48(rad / f"{ime}.wav", y)
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)
    D = len(y) / SR
    vis = kraj_trake - LY + 4
    glava = M20.izraz_glave(ods, od=d["od"], do=d["do"])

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
    x = M20.dekodiraj(ZVUK)
    png, kraj = kartice(rad, d)
    dijelovi = {v: reprodukcija(rad, d, x, v, png[4 + i], kraj) for i, v in enumerate(VERZIJE)}
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    # slika: kadar „prije” na izmišljotini („… Hvala što pratite …”) i „sada” na istom mjestu (riječi drugog)
    kadrovi = []
    for v, uvjet in (("prije", lambda o: "pratite" in o["tekst"]), ("sada", lambda o: "rachul" in o["tekst"])):
        iv = M20.izlazna_vremena(d[v]["odsjecci"])
        t0, o = next((q for q in iv if uvjet(q[1])), max(iv, key=lambda q: len(q[1]["tekst"])))
        kadar, tmp = rad / f"kadar_{v}.png", rad / f"kadar_{v}.mp4"
        dijelovi[v](tmp)
        M2.ff("-ss", f"{t0 + (o['do'] - o['od']) / 2:.2f}", "-i", tmp.resolve(), "-frames:v", "1", kadar.resolve())
        kadrovi.append(kadar)
    M2.ff("-i", kadrovi[0].resolve(), "-i", kadrovi[1].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M22_auto.png").resolve())
    plan = [("k", png[0], 11.0), ("k", png[1], 18.0), ("k", png[2], 15.0), ("k", png[3], 15.0)]
    for i, v in enumerate(VERZIJE):
        plan += [("k", png[4 + i], 6.0), ("f", dijelovi[v])]
    plan += [("k", png[6], 12.0)]
    M4.slozi(plan, DEMO / "M22_auto.mp4", rad, (M4.EW, M4.EH))
    return {"isjecak": {"reel": REEL, "od": d["od"], "do": d["do"]}, **{v: d[v]["ocjena"] for v in VERZIJE},
            "reel": {v: d[v]["reel"] for v in VERZIJE}}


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
            print(v, json.dumps(d[v]["ocjena"], ensure_ascii=False), json.dumps(d[v]["reel"], ensure_ascii=False))
            for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
                print(f"  {o['od']:7.2f}–{o['do']:7.2f} {o['uloga']:8s} "
                      + " ".join(w if b == BIJELA else f"[{w}]" for w, b in ws))
            print("\n".join("    | " + r for r in d[v]["ispis"]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m22_"))
    rad.mkdir(parents=True, exist_ok=True)
    print(json.dumps(napravi_demo(rad), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
