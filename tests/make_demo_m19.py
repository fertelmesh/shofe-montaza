"""Demo za pregled prekretnice M19 (govornik i tekst u buci auta; titl po govorniku s pravim prepoznavanjem) → demo/.

  python tests/make_demo_m19.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m19.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m19.py pokreni AMI RAD [--minuta 8 --broj 4]   (CI, demo_m19.yml) Shofe prije i sada
  python tests/make_demo_m19.py zvuk AMI RAD --izlaz MAPA               (CI) izbor isječka → Opus + podaci → log
  python tests/make_demo_m19.py uvoz LOG                                log posla → tests/fixtures/demo_m19/

Sve u demu je PRAVI razgovor i PRAVI rezultat alata, spremljen u tests/fixtures/demo_m19/:
- zvuk: sastanak AMI Meeting Corpus EN2002a (četiri osobe, Mix-Headset; CC BY 4.0) s bukom auta DEMAND TCAR
  (CC BY 4.0) na 10 dB u govornom pojasu (`make_buka_auta.py`, isto kao posao `asr` u `govornici.yml`), prvih
  `--minuta` minuta; izrezan u CI-ju (`demo_m19.yml`) jer poslužitelj AMI-ja iz agentova okruženja nije dostupan;
- tekst: transcribe.py (whisper large-v3-turbo, `--jezik en`, kao posao `asr`) — riječi koje Shofe stvarno napiše;
- govornici: govornici.py `--broj 4` (podcast iz auta se radi s `--broj`, SKILL.md);
- „prije” = isti Shofe s prekidačima koji vraćaju ponašanje do 0.99.48 (početak M19): grupiranje bez zamjene,
  bez pravila različitih, bez filtra niskih / čišćenja za govornike, bez dopune propuštenog govora, Silero na
  neočišćenom zvuku (`PRIJE`); „sada” = 0.99.56 zadano.
- pravi govornik svake napisane riječi: poravnanje s ručnim oznakama AMI-ja (`mjerenje_govornika.poravnaj_asr`,
  isto kao mjerenje M19.2); riječ bez para u blizini nikoga je siva.
Isječak bira `izaberi` (u CI-ju): ~30–40 s s barem tri govornika u kojem je razlika prije → sada najveća. To je
najbolji dio, ne prosjek — prosjek prvih minuta je u `ukupno` (i na kartici), prosjek mjerenja na kartici M19.
"""
import argparse
import gzip
import hashlib
import html as _html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))
import make_demo_m18 as M18  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m19"
ZVUK = FIX / "razgovor.opus"
PODACI = FIX / "razgovor.json.gz"
SR = M18.SR
DULJINA = 35.0
IZVOR = ("AMI Meeting Corpus (University of Edinburgh i partneri; https://groups.inf.ed.ac.uk/ami/corpus/), "
         "Mix-Headset i ručne oznake riječi 1.6.2, CC BY 4.0; buka auta DEMAND TCAR (Thiemann, Ito, Vincent "
         "2013; https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")
OD, DO = "=== DEMO M19 ZVUK POCETAK ===", "=== DEMO M19 ZVUK KRAJ ==="
POD_OD, POD_DO = "=== DEMO M19 PODACI POCETAK ===", "=== DEMO M19 PODACI KRAJ ==="
VERZIJE = ("prije", "sada")
# ponašanje do 0.99.48 (početak M19); 0.99.54 (prozori ≤ 30 s mreže) i 0.99.56 (samo Parakeet) whisper ne mijenjaju
PRIJE = {"SHOFE_GOVORNICI_GRUPIRANJE": "staro",     # 0.99.49 zamjena skupina
         "SHOFE_GOVORNICI_RAZLICITI": "0",          # 0.99.51 mali govornik u buci
         "SHOFE_GOVORNICI_PRIPREMA": "0",           # 0.99.52 filtar niskih + čišćenje za segmentaciju
         "SHOFE_GOVORNICI_DOPUNA": "0",             # 0.99.53 dopuna propuštenog govora
         "SHOFE_PREPOZNAVANJE_BUKA": "0"}           # 0.99.55 Silero na očišćenom zvuku
ENV = {"prije": PRIJE, "sada": {}}


def _mg():
    import mjerenje_govornika as MG
    return MG


# ============================================================================ CI: Shofe prije i sada
def pokreni(ami, rad, minuta=8.0, broj=4, jezik="en"):
    """Za svaku verziju: projekt iz prvih `minuta` govor.wav, govornici.py --broj i transcribe.py (kao posao `asr`,
    ali govornici na istom izrezu), s prekidačima verzije. rad/<verzija>/{govornici.json, transcript.json, vrijeme}."""
    MG = _mg()
    ami, rad = Path(ami), Path(rad)
    out = {}
    for v in VERZIJE:
        proj = MG.asr_projekt(ami, rad / v, minuta)
        t0 = time.time()
        gov, sek_g, _ = MG.pokreni(proj, broj, env=ENV[v])
        if not (proj / "transcript.json").exists():
            t1 = time.time()
            subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--jezik", jezik,
                            "--bez-rjecnika"], check=True, env={**os.environ, "PYTHONUTF8": "1", **ENV[v]})
            sek_t = time.time() - t1
        else:
            sek_t = None
        out[v] = {"govornici_s": round(sek_g, 1), "prepoznavanje_s": round(sek_t, 1) if sek_t else None,
                  "ukupno_s": round(time.time() - t0, 1), "govornika": len({o["govornik"] for o in gov["odsjecci"]})}
        print(f"{v}: {out[v]}", flush=True)
    (rad / "vrijeme.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


# ============================================================================ ocjena (CI i lokalno, bez modela)
def _ref(r):
    return {"t": _html.unescape(r["t"]), "s": float(r["s"]), "e": float(r["e"]), "govornik": str(r["govornik"])}


def poravnaj(rijeci, asr):
    """Riječi prepoznavanja s pravim govornikom (`_ref`, „?” = nitko blizu) i skup pogođenih riječi reference
    (indeksi u poretku po (s, e))."""
    ws, pog, _ = _mg().poravnaj_asr(asr, rijeci)
    return ws, pog


def mapa_govornika(rijeci, odsjecci):
    """{G iz govornici.py: stvarni govornik po većini riječi reference}."""
    return M18.mapa_govornika(rijeci, odsjecci)


def skupine(ws, odsjecci):
    import govornici
    import titlovi
    sa = govornici.assign_words([dict(w) for w in ws], odsjecci) if odsjecci else [dict(w) for w in ws]
    return titlovi.group_words(sa, "izostavi")


def ocjena(rijeci, asr, odsjecci, mapa=None):
    """Isti prozor: napisano (riječi reference bez poštapalica koje prepoznavanje napiše), govornik točan (riječi
    reference čiji odsječak govornici.py pripada pravom čovjeku, po `mapa`), titlovi i miješani (jedinica s riječima
    ≥ 2 stvarna govornika; „?” se ne broji), riječi u tuđem titlu."""
    MG = _mg()
    rijeci = sorted((_ref(r) for r in rijeci), key=lambda r: (r["s"], r["e"]))
    mapa = mapa if mapa is not None else mapa_govornika(rijeci, odsjecci)
    ws, pog = poravnaj(rijeci, asr)
    pravi = [i for i, r in enumerate(rijeci) if MG._norm_rijec(r["t"]) not in MG.POSTAPALICE]
    napisano = sum(i in pog for i in pravi)
    sa = M18.s_govornicima(rijeci, odsjecci)
    tocnih = sum(mapa.get(w.get("g")) == w["_ref"] for w in sa)
    bez = sum(not w.get("g") for w in sa)
    gr = skupine(ws, odsjecci)
    jed = M18.jedinice(gr)
    mij = tudih = 0
    for j in jed:
        refs = [w["_ref"] for w in j if w["_ref"] != "?"]
        if not refs:
            continue
        vecina = max(sorted(set(refs)), key=refs.count)
        mij += len(set(refs)) > 1
        tudih += sum(r != vecina for r in refs)
    return {"rijeci": len(pravi), "napisano": napisano, "rijeci_svih": len(rijeci), "tocan_govornik": tocnih,
            "bez_govornika": bez, "asr_rijeci": len(ws), "titlova": len(gr), "jedinica": len(jed),
            "mijesanih": mij, "tudih_rijeci": tudih,
            "s_crticom": sum(len({w.get("_gt") for w in g}) == 2 and all(w.get("_gt") for w in g) for g in gr)}


def _pc(a, b):
    return round(100.0 * a / b, 1) if b else None


def izrezi(rijeci, asr, odsjecci, od, do):
    """Riječi reference, riječi prepoznavanja (po početku) i odsječci u [od, do], pomaknuti na 0."""
    rw, ods = M18.izrezi_podatke(rijeci, odsjecci, od, do)
    aw = [{"t": (w.get("w") if w.get("w") is not None else w.get("t", "")).strip(),
           "s": round(float(w["s"]) - od, 3), "e": round(min(float(w["e"]), do) - od, 3)}
          for w in asr if od - 1e-6 <= float(w["s"]) < do]
    return rw, [w for w in aw if w["t"]], ods


def bodovi(o):
    """Koliko je „sada” bolje od „prije” na isječku: napisane riječi + ½ riječi s točnim govornikom + 3 × manje
    miješanih titlova."""
    p, s = o["prije"], o["sada"]
    return (s["napisano"] - p["napisano"]) + 0.5 * (s["tocan_govornik"] - p["tocan_govornik"]) + \
        3 * (p["mijesanih"] - s["mijesanih"])


def izaberi(rijeci, verzije, duljina=DULJINA, do_s=None):
    """Isječak (od, do) ~duljina s (± 5 s), početak i kraj u tišini, ≥ 3 stvarna govornika i ≥ 40 riječi, s
    najviše `bodovi`. `verzije` = {v: {"asr": [...], "odsjecci": [...], "mapa": {...}}}."""
    gr = M18.granice([r for r in rijeci if do_s is None or float(r["e"]) <= do_s])
    poceci, krajevi = [a for a, _ in gr], [k for _, k in gr]
    naj = None
    for od in poceci:
        kand = [k for k in krajevi if duljina - 5 <= k - od <= duljina + 5]
        if not kand:
            continue
        do = min(kand, key=lambda k: abs(k - od - duljina))
        o = {}
        for v, x in verzije.items():
            rw, aw, ods = izrezi(rijeci, x["asr"], x["odsjecci"], od, do)
            if len(rw) < 40 or len({r["govornik"] for r in rw}) < 3:
                break
            o[v] = ocjena(rw, aw, ods, x["mapa"])
        if len(o) < len(verzije):
            continue
        b = bodovi(o)
        if naj is None or b > naj[0]:
            naj = (b, od, do, o)
    if naj is None:
        raise SystemExit("nema isječka s barem 3 govornika i 40 riječi")
    b, od, do, o = naj
    return {"od": round(od, 3), "do": round(do, 3), "bodova": round(b, 1), **o}


# ============================================================================ zvuk (CI) i uvoz (lokalno)
def zvuk(ami, rad, izlaz, sastanak="EN2002a", ispis=print, od_do=None, minuta=8.0):
    """ami/<snimka> (s bukom) + rad/<verzija>/ (pokreni) → izbor isječka, izlaz/razgovor.opus (zvuk u buci) +
    razgovor.json.gz (isječak: riječi reference, po verziji riječi prepoznavanja i odsječci; i cijeli izrez za
    lokalni izbor i prosjek), oboje base64 u ispis."""
    ami, rad, izlaz = Path(ami), Path(rad), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ami / "referenca.json").read_text(encoding="utf-8"))
    ver = {}
    do_s = float(minuta) * 60
    for v in VERZIJE:
        tr = json.loads((rad / v / "transcript.json").read_text(encoding="utf-8"))
        g = json.loads((rad / v / "govornici.json").read_text(encoding="utf-8"))
        asr = [{"t": (w.get("w") if w.get("w") is not None else w.get("t", "")).strip(), "s": round(float(w["s"]), 3),
                "e": round(float(w["e"]), 3)} for w in tr.get("words") or []]
        ver[v] = {"asr": [w for w in asr if w["t"]], "odsjecci": g.get("odsjecci", []),
                  "postavke": g.get("postavke"), "obrada": {k: (tr.get("obrada") or {}).get(k)
                                                            for k in ("priprema_zvuka", "sekundi", "ukupno_s")}}
    rijeci = [_ref(r) for r in ref["rijeci"] if float(r["e"]) <= do_s]
    for v, x in ver.items():
        x["mapa"] = mapa_govornika(rijeci, x["odsjecci"])
    ukupno = {v: ocjena(rijeci, x["asr"], x["odsjecci"], x["mapa"]) for v, x in ver.items()}
    if od_do:
        iz = {"od": od_do[0], "do": od_do[1], "bodova": None}
        for v, x in ver.items():
            rw, aw, ods = izrezi(rijeci, x["asr"], x["odsjecci"], *od_do)
            iz[v] = ocjena(rw, aw, ods, x["mapa"])
    else:
        iz = izaberi(rijeci, ver, do_s=do_s)
    od, do = max(0.0, iz["od"] - M18.RUB_PRIJE), min(do_s, iz["do"] + M18.RUB_POSLIJE)
    out = izlaz / "razgovor.opus"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str((ami / "govor.wav").resolve()), "-ac", "1", "-ar", str(SR), "-c:a", "libopus",
                    "-b:a", "40k", str(out.resolve())], check=True)
    vrijeme = rad / "vrijeme.json"
    d = {"sastanak": sastanak, "od": round(od, 3), "do": round(do, 3), "trajanje": round(do - od, 3),
         "izvor": IZVOR, "shofe": (SCRIPTS.parent / "VERSION").read_text(encoding="utf-8").strip(),
         "minuta": round(do_s / 60, 2), "izbor": {"bodova": iz["bodova"]},
         "vrijeme": json.loads(vrijeme.read_text(encoding="utf-8")) if vrijeme.exists() else None,
         "ukupno": ukupno, "isjecak": {v: iz[v] for v in VERZIJE}, "env_prije": PRIJE,
         "cijeli": {"rijeci": rijeci, **{v: {k: x[k] for k in ("asr", "odsjecci", "mapa")} for v, x in ver.items()}}}
    rw = None
    for v, x in ver.items():
        rw, aw, ods = izrezi(rijeci, x["asr"], x["odsjecci"], od, do)
        d[v] = {"asr": aw, "odsjecci": ods, "mapa": x["mapa"], "postavke": x["postavke"], "obrada": x["obrada"],
                "govornika": len({o["govornik"] for o in x["odsjecci"]})}
    d["rijeci"] = rw
    pod = izlaz / "razgovor.json.gz"
    with gzip.open(pod, "wt", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    b = out.read_bytes()
    ispis(f"{sastanak} {od:.2f}–{do:.2f} s ({do - od:.1f} s), bodova {iz['bodova']}; " + "; ".join(
        f"{v}: napisano {iz[v]['napisano']}/{iz[v]['rijeci']}, govornik {iz[v]['tocan_govornik']}/"
        f"{iz[v]['rijeci_svih']}, miješanih {iz[v]['mijesanih']}/{iz[v]['jedinica']}" for v in VERZIJE)
        + f"; {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}", flush=True)
    for v in VERZIJE:
        u = ukupno[v]
        ispis(f"  ukupno {v} ({d['minuta']} min): napisano {_pc(u['napisano'], u['rijeci'])} %, govornik točan "
              f"{_pc(u['tocan_govornik'], u['rijeci_svih'])} % (bez govornika {u['bez_govornika']}), miješanih "
              f"{u['mijesanih']}/{u['jedinica']}", flush=True)
    M18._ispisi_b64(b, OD, DO, ispis)
    M18._ispisi_b64(pod.read_bytes(), POD_OD, POD_DO, ispis)
    return d


def uvoz(log, zvuk_=ZVUK, podaci=PODACI):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m19/razgovor.opus + razgovor.json.gz."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    z, p = M18._iz_loga(tekst, OD, DO), M18._iz_loga(tekst, POD_OD, POD_DO)
    if z is None or p is None:
        sys.exit("u logu nema zvuka ili podataka demoa")
    Path(zvuk_).parent.mkdir(parents=True, exist_ok=True)
    Path(zvuk_).write_bytes(z)
    Path(podaci).write_bytes(p)
    return zvuk_, podaci


def ucitaj(put=PODACI):
    with gzip.open(put, "rt", encoding="utf-8") as f:
        return json.load(f)


# ============================================================================ brojke iz mjerenja (CI, ODLUKE.md)
# Govornik: govornici.yml posao `ami`, EN2002a + buka auta, --broj 4, duge rečenice bez preklopa (M19.1b4b / c1,
# ručna pokretanja 49427027778 i 49445510163); sat: posao `sat` (2m_sat_buka10). Tekst: buka.yml FLEURS hr
# (49586635815), AMI posao `asr` (49611933066). Titl: posao `asr` / `preklop` (49671382167).
GOVORNIK = [  # snimka, do 0.99.48, sada (0.99.56)
    ("Sastanak 4 osobe, buka auta 10 dB", "duge rečenice bez preklopa", 64, 81),
    ("— najtiši govornik", "duge rečenice bez preklopa", 17, 70),
    ("Isti sastanak, buka auta 5 dB", "duge rečenice bez preklopa", 34, 55),
    ("Sat razgovora 2 čovjeka, buka 10 dB", "kratke rečenice (< 2 s)", 70, 78),
]
TEKST = {"whisper_10": -0.8, "whisper_5": -1.2, "parakeet_10": -1.2, "parakeet_5": -3.9,
         "ami_prije": 24, "ami_sada": 29, "ami_tisina": 65, "es_u_buci": 87}
TITL = {"mijesanih": "1–4 %", "en2002a": 12, "referenca_en2002a": 28, "ukupno": (67, 1115)}
TOP = "PREGLED M19 · GOVORNIK I TEKST U BUCI AUTA"
SIVA = "#9fb0bf"


def podaci_verzije(d, v):
    """d iz ucitaj() → oblik koji čitaju make_demo_m18.trake / cues (riječi reference, odsječci i mapa verzije)."""
    return {"trajanje": d["trajanje"], "rijeci": d["rijeci"], "odsjecci": d[v]["odsjecci"], "mapa": d[v]["mapa"]}


def rijeci_titla(d, v):
    ws, _ = poravnaj(sorted((_ref(r) for r in d["rijeci"]), key=lambda r: (r["s"], r["e"])), d[v]["asr"])
    return ws


def cues_verzije(d, v):
    return M18.cues(skupine(rijeci_titla(d, v), d[v]["odsjecci"]), d["trajanje"])


def trake(d, v):
    html, y = M18.trake(podaci_verzije(d, v))
    return html.replace("ŠTO ČUJE SHOFE (GOVORNICI.PY, BEZ --BROJ)", "ŠTO ČUJE SHOFE (GOVORNICI.PY --BROJ 4)"), y


def najvise_govori(d, v):
    """(stvarni govornik s najviše riječi na isječku, koliko mu riječi Shofe pripiše, koliko ih ima)."""
    rijeci = sorted((_ref(r) for r in d["rijeci"]), key=lambda r: (r["s"], r["e"]))
    sa = M18.s_govornicima(rijeci, d[v]["odsjecci"])
    po = {}
    for w in sa:
        x = po.setdefault(w["_ref"], [0, 0])
        x[1] += 1
        x[0] += d[v]["mapa"].get(w.get("g")) == w["_ref"]
    g = max(sorted(po), key=lambda k: po[k][1])
    return g, po[g][0], po[g][1]


def _p(a, b):
    return M18.broj(100.0 * a / b) if b else "—"


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    k = []
    oc = d["isjecak"]
    uk = d["ukupno"]
    # 0 uvod
    k.append(M4.kartica("M19 · EPIZODA IZ AUTA S GOSTOM", "Tko govori i što je rečeno — u buci auta", [
        "1. <b>Tko govori</b> kad motor i cesta tutnje, a gost priča tiše.",
        "2. <b>Tekst</b> u istoj buci (whisper i Parakeet).",
        "3. <b>Titl po govorniku s pravim prepoznavanjem</b> — ne s ručno napisanim tekstom kao u M18.",
        "Na kraju: isti razgovor u buci auta, Shofe kakav je bio prije M19 i kakav je sada."], top=TOP))
    # 1 govornik u buci
    kol = "2.2fr 1.5fr 1fr 1fr"
    red = "".join(
        f"<div class='trr' style='grid-template-columns:{kol}'><span>{e(a)}</span><span><small>{e(b)}</small></span>"
        f"<span>{p} %</span><span><b class='{'ok' if s >= 90 else ''}'>{s} %</b></span></div>"
        for a, b, p, s in GOVORNIK)
    tab = (f"<div class='tab'><div class='th' style='grid-template-columns:{kol}'><span>SNIMKA</span><span>MJERA</span>"
           f"<span>PRIJE M19</span><span>SADA</span></div>{red}</div>")
    k.append(M4.kartica("1 · TKO GOVORI U BUCI AUTA", "Duge rečenice 64 → 81 % točno", extra=(
        "<p style='font-size:20px'>AMI: pravi sastanak četiri osobe s jednim mikrofonom, dodana snimljena buka auta "
        "(DEMAND). Shofe s <b>--broj 4</b>, kao za podcast.</p>" + tab +
        "<div class='kut' style='margin-top:8px'>• Kad je tutnjava jaka, govornici.py traži govor u zvuku bez niskih "
        "frekvencija i bez stalne buke, pa u rupama još jednom traži tihi govor. Snimka bez tutnjave ide kao "
        "prije.<br>• Cilj 90 % u buci nije dosegnut: ostatak su kratke upadice preko tuđeg govora, a najtiši čovjek "
        "je samo ~4 dB iznad buke.</div>"), top=TOP))
    # 2 tekst u buci
    t = TEKST
    k.append(M4.kartica("2 · TEKST U BUCI AUTA", "Manje krivih riječi, posebno Parakeet", extra=(
        "<p style='font-size:20px'>Hrvatski čitani govor (FLEURS) s bukom auta, postotak krivih riječi (WER) — "
        "manje je bolje, razlika prema 0.99.54:</p>"
        f"<div class='niz'><div class='zad'><b>{M18.broj(t['whisper_10'], 1)}</b>whisper, buka 10 dB</div>"
        f"<div class='zad'><b>{M18.broj(t['whisper_5'], 1)}</b>whisper, buka 5 dB</div>"
        f"<div class='zad'><b>{M18.broj(t['parakeet_10'], 1)}</b>Parakeet, buka 10 dB</div>"
        f"<div class='zad'><b>{M18.broj(t['parakeet_5'], 1)}</b>Parakeet, buka 5 dB</div></div>"
        "<div class='kut' style='margin-top:8px'>• Silero (tko uopće govori) sluša zvuk s oduzetom stalnom bukom; "
        "whisper čita izvorni zvuk, Parakeet očišćen.<br>• Na engleskom sastanku u buci whisper napiše "
        f"{t['ami_prije']} → {t['ami_sada']} % riječi (u tišini {t['ami_tisina']} %): tihi govornik u buci je i dalje "
        "teško čitljiv — i sa savršenim prepoznavanjem govora.<br>• Popravak: duga bučna epizoda s Parakeetom više "
        "ne pada („Invalid num_frames value”).</div>"), top=TOP))
    # 3 titl s pravim prepoznavanjem
    k.append(M4.kartica("3 · TITL PO GOVORNIKU S PRAVIM PREPOZNAVANJEM", "Miješa ljude u 1–4 % titlova", extra=(
        "<p style='font-size:20px'>U M18 je titl mjeren na ručno napisanim riječima. Sada na tekstu koji Shofe "
        "stvarno napiše (whisper, kao kod tebe):</p>"
        f"<div class='niz'><div class='zad'><b>{TITL['mijesanih']}</b>miješanih titlova na tri od četiri "
        "sastanka</div>"
        f"<div><b>{TITL['en2002a']} %</b>najgušći preklop (EN2002a; s ručnim tekstom bilo bi "
        f"{TITL['referenca_en2002a']} %)</div>"
        f"<div><b>{TITL['ukupno'][0]} / {M18.broj(TITL['ukupno'][1])}</b>miješanih ukupno, nijedno pravilo nije "
        "bolje</div></div>"
        "<div class='kut' style='margin-top:8px'>• whisper većinu kratkih upadica preko tuđe rečenice ni ne "
        "napiše, pa ih nema ni u titlu.<br>• Ostatak su mjesta gdje dvoje istodobno govore.</div>"), top=TOP))
    # 4, 5 reprodukcije
    for i, v in enumerate(VERZIJE):
        o = oc[v]
        korak = (f"ISTI RAZGOVOR U BUCI AUTA · {i + 1} / 2 · "
                 + ("PRIJE M19 (0.99.48)" if v == "prije" else f"SADA ({d['shofe']})"))
        nasl = f"Napisano {o['napisano']} / {o['rijeci']} · točan govornik {_p(o['tocan_govornik'], o['rijeci_svih'])} %"
        g, a, b = najvise_govori(d, v)
        txt = (f"Titl iz teksta koji Shofe napiše, boja = tko je riječ stvarno rekao (siva = nitko). Miješanih "
               f"titlova {o['mijesanih']} / {o['jedinica']}. Govornik {g} (najviše govora): {_p(a, b)} % riječi "
               f"Shofe pripiše njemu.")
        k.append(M4.kartica(korak, nasl, [f"<span style='font-size:20px;line-height:1.3'>{e(txt)}</span>"],
                            extra=trake(d, v)[0], top=TOP))
    # 6 prosjek prvih minuta
    kol6 = "2fr 1fr 1fr"
    redovi = [("Napisano riječi (bez „um”, „uh”)", _p(uk["prije"]["napisano"], uk["prije"]["rijeci"]),
               _p(uk["sada"]["napisano"], uk["sada"]["rijeci"])),
              ("Riječi s točnim govornikom", _p(uk["prije"]["tocan_govornik"], uk["prije"]["rijeci_svih"]),
               _p(uk["sada"]["tocan_govornik"], uk["sada"]["rijeci_svih"])),
              ("Miješanih titlova", _p(uk["prije"]["mijesanih"], uk["prije"]["jedinica"]),
               _p(uk["sada"]["mijesanih"], uk["sada"]["jedinica"]))]
    tab6 = (f"<div class='tab'><div class='th' style='grid-template-columns:{kol6}'><span>PRVIH "
            f"{M18.broj(d['minuta'])} MIN SASTANKA U BUCI AUTA</span><span>PRIJE M19</span><span>SADA</span></div>"
            + "".join(f"<div class='trr' style='grid-template-columns:{kol6}'><span>{e(a)}</span><span>{b} %</span>"
                      f"<span><b>{c} %</b></span></div>" for a, b, c in redovi) + "</div>")
    k.append(M4.kartica("ISTI SASTANAK, PROSJEK", "Ne samo izabrani isječak", extra=(
        tab6 + "<div class='kut' style='margin-top:8px'>• Isječak je izabran kao mjesto gdje se razlika najbolje "
        "vidi; ovo je cijelih prvih minuta.<br>• Engleski sastanak s četiri osobe i jednim mikrofonom je teži od "
        "tvog auta s dvojicom — tvoja snimka bi rekla više.</div>"), top=TOP))
    # 7 probaj
    k.append(M4.kartica("PROBAJ", "Epizoda iz auta s gostom", [
        "1. Snimka iz auta s gostom (i motor upaljen): <b>govornici.py --broj 2</b> (ili 3) → je li svaka rečenica "
        "pravog čovjeka, posebno tiši gost?",
        "2. Pogledaj <b>tekst i titl</b>: koliko riječi moraš ispraviti, je li svaki titl jedan čovjek?",
        "3. Ako je nešto gore nego prije: SHOFE_GOVORNICI_PRIPREMA=0 / SHOFE_PREPOZNAVANJE_BUKA=0 vraća staro — "
        "javi u issue."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + M18.CSS18 % {"x": M18.LX, "w": M18.LW, "r": M18.RED, "kol": "1fr 1fr"}
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css), trake(d, "sada")[1]


def reprodukcija(rad, d, x, v, kartica_png, kraj_trake):
    import wave
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    import numpy as np
    T = d["trajanje"]
    cs = cues_verzije(d, v)
    ime = f"rep_{v}"
    M18.ass_titl(rad / f"{ime}.ass", cs, {**M18.boje_govornika(d), "?": SIVA})
    wav = rad / "razgovor.wav"
    if not wav.exists():
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(x * 1.2, -1, 1) * 32767).astype("<i2").tobytes())
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)
    D = len(x) / SR
    vis = kraj_trake - M18.LY + 8

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=white@0.9:s=3x{vis}:r=30[k];"
              f"[bg][k]overlay=x='{M18.LX}+{M18.LW}*t/{T:.3f}-1':y={M18.LY - 4}:shortest=1,"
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
    x = M18.dekodiraj(ZVUK)
    png, kraj = kartice(rad, d)
    dijelovi = {}
    for i, v in enumerate(VERZIJE):
        _, dijelovi[v] = reprodukcija(rad, d, x, v, png[4 + i], kraj)
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    cs = cues_verzije(d, "sada")
    c = max(cs, key=lambda c: sum(len(r) for _, r in c["retci"]))
    t = (c["od"] + c["do"]) / 2
    kadar, tmp = rad / "kadar_sada.png", rad / "kadar_sada.mp4"
    dijelovi["sada"](tmp)
    M2.ff("-ss", f"{t:.2f}", "-i", tmp.resolve(), "-frames:v", "1", kadar.resolve())
    M2.ff("-i", kadar.resolve(), "-i", png[6].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M19_buka_auta.png").resolve())
    plan = [("k", png[0], 9.0), ("k", png[1], 14.0), ("k", png[2], 14.0), ("k", png[3], 12.0)]
    for i, v in enumerate(VERZIJE):
        plan += [("k", png[4 + i], 6.0), ("f", dijelovi[v])]
    plan += [("k", png[6], 12.0), ("k", png[7], 11.0)]
    M4.slozi(plan, DEMO / "M19_buka_auta.mp4", rad, (M4.EW, M4.EH))
    return {"isjecak": {"sastanak": d["sastanak"], "od": d["od"], "do": d["do"]}, "isjecak_ocjena": d["isjecak"],
            "ukupno": d["ukupno"], "trajanje_zvuka": round(len(x) / SR, 2)}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "pokreni":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("ami")
        ap.add_argument("rad")
        ap.add_argument("--minuta", type=float, default=8.0)
        ap.add_argument("--broj", type=int, default=4)
        a = ap.parse_args()
        pokreni(a.ami, a.rad, a.minuta, a.broj)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("ami", help="mapa make_buka_auta.py / make_ami_razgovor.py (govor.wav, referenca.json)")
        ap.add_argument("rad", help="mapa `pokreni` (prije/, sada/)")
        ap.add_argument("--izlaz", required=True)
        ap.add_argument("--sastanak", default="EN2002a")
        ap.add_argument("--od", type=float)
        ap.add_argument("--do", type=float)
        ap.add_argument("--minuta", type=float, default=8.0)
        a = ap.parse_args()
        zvuk(a.ami, a.rad, a.izlaz, a.sastanak, od_do=(a.od, a.do) if a.od is not None else None, minuta=a.minuta)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m19_"))
    rad.mkdir(parents=True, exist_ok=True)
    print(json.dumps(napravi_demo(rad, ucitaj()), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
