"""Demo za pregled prekretnice M23 (isječci iz epizode iz auta: Sabor + buka auta 10 dB) → demo/.

  python tests/make_demo_m23.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m23.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m23.py podaci           prijedlozi prije / sada (bez videa)
  python tests/make_demo_m23.py prije            (samo agent, jednom) prijedlozi Shofea 0.99.74 → fixtures
  python tests/make_demo_m23.py zvuk GOVOR --izlaz MAPA   (CI, demo_m23.yml) → isječci zvuka base64 u log
  python tests/make_demo_m23.py uvoz LOG                  log posla → tests/fixtures/demo_m23/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- snimka: 26 govora iz Hrvatskog sabora (ParlaSpeech-HR 2.0, CC BY-SA 4.0; `make_sabor.py`, 25 min, sjeme 5,
  datoteka 60) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB — ista snimka kao paket M23.1
  (`tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz`, run 50485913093). Zvuk tri prozora izreže CI
  (`demo_m23.yml`) jer ParlaSpeech i DEMAND iz agentova okruženja nisu dostupni; uz zvuk idu vremena govora pa
  `uvoz` provjeri da je ista snimka kao u paketu.
- riječi: Shofeov transkript iz paketa (Parakeet u buci, Shofe 0.99.74) — isti za obje verzije.
- „prije M23” = `isjecci.py predlozi` Shofea 0.99.74 (commit 72c6ccf, M23.1) bez tema; spremljeno jednom u
  `tests/fixtures/demo_m23/prijedlozi_prije.json` (`prije`), jer stari kod nije u ovom stablu.
- „sada” = `isjecci.py predlozi` ovog Shofea na istom transkriptu + `govornici.json` koji je govornici.py našao na
  zvuku te snimke (M23.4b2, run 50546483197) — kao kod Marka, bez Claudea (bez tema). Računa se svaki put.
- ocjena „po pravilima” = `mjerenje_isjecaka.ocijeni` prema zapisniku (cijela rečenica, jedan govor).
Imena zastupnika se ne prikazuju (govornik A / B).
"""
import argparse
import gzip
import hashlib
import json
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

FIX = ROOT / "tests" / "fixtures" / "demo_m23"
INFO = FIX / "zvuk.json"
PRIJE = FIX / "prijedlozi_prije.json"
F23 = ROOT / "tests" / "fixtures" / "isjecci_sabor_buka"
PAKET = F23 / "paket_sabor_buka10.json.gz"
GOVORNICI = F23 / "govornici_sabor_buka10.json"
SR = M20.SR
STARI_COMMIT = "72c6ccf"                 # M23.1, Shofe 0.99.74 (paket je transkribiran njime)
# prozori zvuka (s) koje CI izreže: primjer 1 (isti početak, prije preko dva govora), primjer 2 (lažna točka
# „Gubi pravo na.” i preko dva govora) i isječak koji je sada na njegovu mjestu među prijedlozima
PROZORI = {"p1": (903.0, 936.0), "p2": (1540.0, 1569.0), "p3": (616.0, 646.0)}
MARKERI = {"info": ("=== DEMO M23 INFO POCETAK ===", "=== DEMO M23 INFO KRAJ ===")}
for _k in PROZORI:
    MARKERI[_k] = (f"=== DEMO M23 {_k.upper()} POCETAK ===", f"=== DEMO M23 {_k.upper()} KRAJ ===")
IZVOR = ("ParlaSpeech-HR 2.0 (classla / CLARIN.SI; Hrvatski sabor, https://huggingface.co/datasets/classla/"
         "ParlaSpeech-HR), CC BY-SA 4.0; buka auta DEMAND TCAR (Thiemann, Ito, Vincent 2013; "
         "https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")


def zvuk_put(k):
    return FIX / f"{k}.opus"


# ============================================================================ CI: isječci zvuka u log
def govori_kljuc(ref):
    """Vremena govora snimke (za provjeru da je ista snimka kao u paketu)."""
    return [[round(g["s"], 2), round(g["e"], 2)] for g in ref.get("govori") or []]


def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/p1.opus … + zvuk.json, base64 u ispis."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    info = {"prozori": PROZORI, "izvor": IZVOR, "trajanje": ref.get("trajanje"), "sjeme": ref.get("sjeme"),
            "govori": govori_kljuc(ref)}
    for k, (od, do) in PROZORI.items():
        out = izlaz / f"{k}.opus"
        M21._opus(govor / "govor.wav", out, od, do, SR, 32)
        b = out.read_bytes()
        ispis(f"{k} {od:.1f}–{do:.1f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}", flush=True)
        M20._ispisi_b64(b, *MARKERI[k], ispis)
    (izlaz / "zvuk.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def paket():
    with gzip.open(PAKET, "rt", encoding="utf-8") as f:
        return json.load(f)["sabor_buka10"]


def provjeri_istu_snimku(info, tol=0.05):
    nasa = govori_kljuc(paket()["referenca"])
    a = info.get("govori") or []
    return len(a) == len(nasa) and all(abs(x - y) <= tol for p, q in zip(a, nasa) for x, y in zip(p, q))


def uvoz(log):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m23/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(b.pop("info").decode("utf-8"))
    if not provjeri_istu_snimku(info):
        sys.exit("snimka iz CI-ja nije ista kao u paketu M23.1")
    FIX.mkdir(parents=True, exist_ok=True)
    for k, v in b.items():
        zvuk_put(k).write_bytes(v)
    INFO.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(str(zvuk_put(k)) for k in b)



# ============================================================================ prijedlozi prije / sada
POLJA = ("id", "od", "do", "trajanje", "rijeci", "tekst")


def _sazmi(isj):
    return [{**{k: c.get(k) for k in POLJA},
             "heuristika": {k: (c.get("heuristika") or {}).get(k) for k in ("ocjena", "razlozi")}} for c in isj]


def _rad(tmp):
    import mjerenje_isjecaka as M
    return M.uvoz(PAKET, tmp)[0]


def _predlozi(rad, scripts=SCRIPTS, govornici=None):
    """isjecci.py predlozi (10) na kopiji rada s ovim skriptama → isjecci.json (dict)."""
    import mjerenje_isjecaka as M
    proj = Path(rad) / "projekt"
    g = proj / "govornici.json"
    if govornici:
        g.write_text(json.dumps(govornici, ensure_ascii=False), encoding="utf-8")
    elif g.exists():
        g.unlink()
    stari = M.SCRIPTS
    M.SCRIPTS = Path(scripts)
    try:
        M.predlozi(rad, 10, ispis=lambda *a, **k: None)
    finally:
        M.SCRIPTS = stari
    return json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))


def prije(izlaz=PRIJE):
    """Jednom (agent): `isjecci.py predlozi` Shofea 0.99.74 iz commita 72c6ccf (git archive) → fixtures."""
    import subprocess
    with tempfile.TemporaryDirectory(prefix="shofe_m23_") as tmp:
        tmp = Path(tmp)
        arh = subprocess.run(["git", "archive", STARI_COMMIT, "shofe-montaza"], cwd=ROOT, capture_output=True,
                             check=True).stdout
        (tmp / "a.tar").write_bytes(arh)
        subprocess.run(["tar", "-xf", "a.tar"], cwd=tmp, check=True)
        verzija = (tmp / "shofe-montaza" / "VERSION").read_text(encoding="utf-8").strip()
        d = _predlozi(_rad(tmp / "rad"), tmp / "shofe-montaza" / "scripts")
    out = {"shofe": verzija, "commit": STARI_COMMIT, "teme": None, "govornici": None, "isjecci": _sazmi(d["isjecci"])}
    Path(izlaz).parent.mkdir(parents=True, exist_ok=True)
    Path(izlaz).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def govornici():
    return json.loads(GOVORNICI.read_text(encoding="utf-8"))


def _boje_rijeci(words, mapa, rr, c):
    """Riječi transkripta u isječku s govorom iz zapisnika (riječ bez para dobije govor susjeda)."""
    out, zadnji = [], None
    for i, w in enumerate(words):
        if w["s"] < c["od"] - 0.05 or w["e"] > c["do"] + 0.05:
            continue
        g = rr[mapa[i]]["govor"] if mapa[i] is not None else None
        zadnji = g if g is not None else zadnji
        out.append([w["w"], zadnji])
    prvi = next((g for _, g in out if g is not None), None)
    for x in out:
        if x[1] is None:
            x[1] = prvi
    return out


def ocijeni_popis(isj, words, ref):
    import mjerenje_isjecaka as M
    rr = M.ref_rijeci(ref)
    mapa, _ = M.poravnaj_i_wer(words, rr)
    rez = M.ocijeni(isj, words, ref)
    for c, r in zip(isj, rez["isjecci"]):
        r["tekst"] = c.get("tekst") or ""
        r["rijeci_boje"] = _boje_rijeci(words, mapa, rr, c)
        r["razlozi"] = (c.get("heuristika") or {}).get("razlozi") or []
    rez["isjecci"].sort(key=lambda r: r["od"])
    rez["preko_dva_govora"] = sum("teme" in r["pogreske"] for r in rez["isjecci"])
    rez["usred_recenice"] = sum(bool({"pocetak", "kraj"} & set(r["pogreske"])) for r in rez["isjecci"])
    return rez


def podaci():
    p = paket()
    ref = p["referenca"]
    words = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3]} for x in p["words"]]
    stari = json.loads(PRIJE.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="shofe_m23_") as tmp:
        sada = _predlozi(_rad(tmp), govornici=govornici())
    d = {"prije": ocijeni_popis(stari["isjecci"], words, ref),
         "sada": ocijeni_popis(_sazmi(sada["isjecci"]), words, ref),
         "verzije": {"prije": stari["shofe"], "sada": sada.get("shofe")}}
    d["primjeri"] = primjeri(d)
    return d


def _u(rez, od, do):
    """Isječak popisa koji počinje u [od, do]."""
    return next((r for r in rez["isjecci"] if od <= r["od"] <= do), None)


def primjeri(d):
    """Isti početak (Na kraju mladi …: prije preko dva govora, sada samo svoj), lažna točka (prije „Gubi pravo na.”
    preko dva govora, sada ga nema) i što je sada na njegovu mjestu (Ustavna osnova …, govor 9)."""
    p1, s1 = _u(d["prije"], 903, 906), _u(d["sada"], 903, 906)
    p2 = _u(d["prije"], 1540, 1545)
    s3 = _u(d["sada"], 616, 620)
    return {"p1": {"prije": p1, "sada": s1}, "p2": {"prije": p2, "sada": _u(d["sada"], 1500, 1600)},
            "p3": {"sada": s3}}



# ============================================================================ video
TOP = "PREGLED M23 · ISJEČCI IZ EPIZODE IZ AUTA"
BOJE_GOVORA = ("#ffffff", "#f4a259", "#7fc8f8")
GRESKE = {"pocetak": "počinje usred rečenice", "kraj": "završava usred rečenice",
          "teme": "prelazi s govora jednog čovjeka na drugoga", "veznik": "počinje veznikom",
          "obracanje": "počinje obraćanjem", "tudje": "tuđe riječi na rubu", "trajanje": "prekratak / predug",
          "stanka": "duga stanka", "preklop": "preklapa se s drugim"}
KRATKO = {"pocetak": "početak usred rečenice", "kraj": "kraj usred rečenice", "teme": "dva govora"}
# brojke M23 (ROADMAP M23.1–M23.4b3d, ODLUKE.md); prijedlozi po pravilima se računaju iz podataka
M23 = {"teme_prije": 6, "teme_sada": 7, "tisina_teme": 9, "claude_ok": (5, 5), "claude_usred_prije": (1, 1),
       "claude_usred_sada": (0, 0), "gov_pogodeno": (22, 25), "titl_buka": 11.4, "titl_tisina": 10.4,
       "lazne_prije": 37, "lazne_sada": 29, "lazne_tisina": 11}
CSS23 = """
.tx{background:#0b0f14;border-radius:12px;padding:14px 18px;font-size:23px;line-height:1.45;color:#e9eef3}
.tx .los{outline:3px solid #ff6b5b;outline-offset:1px;border-radius:3px}
.leg{font-size:17px;color:#9fb0bf;margin-top:6px}.leg i{display:inline-block;width:14px;height:14px;border-radius:3px;
margin:0 6px 0 14px;vertical-align:-1px}
.gr{font-size:21px;font-weight:800;margin-top:4px}.gr.ok{color:#4caf7a}.gr.los{color:#ff6b5b}
.sp{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px}
.sp h3{margin:0 0 4px;font-size:16px;letter-spacing:.06em;color:#9fb0bf}
.rd{background:#0b0f14;border-radius:8px;padding:4px 10px;font-size:15.5px;color:#e9eef3;margin-bottom:4px;
white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rd b{display:inline-block;width:22px}.rd b.ok{color:#4caf7a}.rd b.los{color:#ff6b5b}.rd small{color:#9fb0bf}
.rd em{font-style:normal;color:#ff6b5b;font-size:13.5px}
"""


def vrijeme(t):
    return f"{int(t // 60)}:{t % 60:04.1f}".replace(".", ",")


def greske_txt(c):
    return ", ".join(GRESKE.get(g, g) for g in c["pogreske"])


def tekst_html(c):
    """Riječi isječka obojene po govorniku iz zapisnika; prva / zadnja riječ uokvirena ako je granica usred
    rečenice. → (html, legenda, broj govornika)."""
    import make_demo_m2 as M2
    red = []
    for _, g in c["rijeci_boje"]:
        if g not in red:
            red.append(g)
    n = len(c["rijeci_boje"])
    h = []
    for k, (w, g) in enumerate(c["rijeci_boje"]):
        los = (k == 0 and "pocetak" in c["pogreske"]) or (k == n - 1 and "kraj" in c["pogreske"])
        h.append(f"<span style='color:{BOJE_GOVORA[min(red.index(g), 2)]}'"
                 + (" class='los'" if los else "") + f">{M2.e(w)}</span>")
    leg = "".join(f"<i style='background:{BOJE_GOVORA[min(k, 2)]}'></i>govornik {'ABC'[min(k, 2)]}"
                  for k in range(len(red)))
    return " ".join(h), leg, len(red)


def kartica_isjecka(korak, naslov, c, napomena=""):
    import make_demo_m4 as M4
    h, leg, n = tekst_html(c)
    gr = (f"<div class='gr los'>✗ {greske_txt(c)}</div>" if c["pogreske"]
          else "<div class='gr ok'>✓ cijela misao jednog čovjeka — po pravilima za objavu</div>")
    extra = (f"<div class='tx'>{h}</div><div class='leg'>{vrijeme(c['od'])}–{vrijeme(c['do'])} · "
             f"{broj(c['do'] - c['od'])} s · tko govori (iz zapisnika Sabora):{leg}"
             + (" · uokvireno = rub usred rečenice" if {"pocetak", "kraj"} & set(c["pogreske"]) else "")
             + f"</div>{gr}" + (f"<p style='font-size:19px;margin:2px 0'>{napomena}</p>" if napomena else ""))
    return M4.kartica(korak, naslov, extra=extra, top=TOP)


def broj(x, dec=0):
    return M20.broj(x, dec)


def _redak(c):
    import make_demo_m2 as M2
    ok = not c["pogreske"]
    poc = " ".join(w for w, _ in c["rijeci_boje"][:7])
    return (f"<div class='rd'><b class='{'ok' if ok else 'los'}'>{'✓' if ok else '✗'}</b>"
            f"<small>{vrijeme(c['od'])}</small> {M2.e(poc)} …"
            + ("" if ok else f" <em>{M2.e(', '.join(KRATKO.get(g, g) for g in c['pogreske']))}</em>") + "</div>")


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    P, S, m = d["prije"], d["sada"], M23
    pr = d["primjeri"]
    k = []
    # 0 uvod
    k.append(M4.kartica("M23 · ISJEČCI IZ EPIZODE IZ AUTA", "Isječak = cijela misao jednog čovjeka", [
        "Epizoda se snima u autu, a isječci su dosad mjereni samo u tišini. Uzeo sam 26 minuta pravog "
        "spontanog govora (Hrvatski sabor, 26 govornika) i dodao buku auta u vožnji.",
        f"1. U buci je Shofe <b>krivo vidio kraj rečenice</b> (lažne točke {m['lazne_tisina']} → "
        f"{m['lazne_prije']}) i isječak je počinjao ili završavao usred misli.",
        "2. Isječak je <b>prelazio s jednog čovjeka na drugoga</b> — dvije misli u 30 sekundi.",
        f"3. Sada: Shofe zna tko govori i gdje su teme → prijedlozi po pravilima <b>{P['objavljivo']} → "
        f"{S['objavljivo']} od 10</b> (s točnim temama {m['teme_prije']} → {m['teme_sada']}).",
        "Na kraju: dva prava prijedloga prije M23 i sada, sa zvukom."], top=TOP))
    # 1 tablica
    k.append(M4.kartica("1 · DESET PRIJEDLOGA, ISTA SNIMKA U BUCI", f"Po pravilima {P['objavljivo']} → "
                        f"{S['objavljivo']} od 10 za objavu", extra=(
        f"<p style='font-size:20px;margin:0'>Bez Claudea, samo Shofeova pravila. Preko dva govora "
        f"{P['preko_dva_govora']} → {S['preko_dva_govora']}, usred rečenice {P['usred_recenice']} → "
        f"{S['usred_recenice']}. ✓ = po pravilima za objavu (cijela rečenica, jedan govor).</p>"
        + "<div class='sp'><div><h3>PRIJE M23 (" + d["verzije"]["prije"] + ")</h3>"
        + "".join(_redak(c) for c in P["isjecci"]) + "</div><div><h3>SADA (" + str(d["verzije"]["sada"])
        + ", s govornicima iz zvuka)</h3>" + "".join(_redak(c) for c in S["isjecci"]) + "</div></div>"),
        top=TOP))
    # 2–3 primjer 1
    k.append(kartica_isjecka("PRIMJER 1 · PRIJE M23", "Prijedlog odlazi u tuđi govor", pr["p1"]["prije"]))
    k.append(kartica_isjecka("PRIMJER 1 · SADA", "Isti početak, kraj na kraju njegove misli", pr["p1"]["sada"]))
    # 4–5 primjer 2
    k.append(kartica_isjecka("PRIMJER 2 · PRIJE M23", "„Gubi pravo na.” — u buci lažna točka", pr["p2"]["prije"],
                             "Točka iza prijedloga „na” nije kraj rečenice — sada to Shofe zna, a promjenu "
                             "govornika čuje iz zvuka."))
    k.append(kartica_isjecka("PRIMJER 2 · SADA", "Toga prijedloga više nema — na popisu je ovaj",
                             pr["p3"]["sada"]))
    # 6 Claude i titl
    k.append(M4.kartica("2 · S CLAUDEOM I TITL", "Claude u buci: 5 od 10 za objavu ✅", extra=(
        "<div class='niz'>"
        f"<div class='zad'><b>{m['claude_ok'][0]} i {m['claude_ok'][1]} / 10</b>Claude ocijeni ≥ 7 i po pravilima "
        "za objavu (dva zasebna agenta, buka 10 dB) — kao u tišini</div>"
        f"<div class='zad'><b>{m['claude_usred_prije'][0]} → {m['claude_usred_sada'][0]}</b>Claudeovih isječaka "
        "za objavu koji počnu ili završe usred rečenice</div>"
        f"<div class='zad'><b>{m['gov_pogodeno'][0]} / {m['gov_pogodeno'][1]}</b>promjena govornika koje Shofe "
        "čuje u buci auta</div>"
        f"<div class='los'><b>{broj(m['titl_buka'], 1)} / min</b>krivih riječi u titlu isječka nakon Claudea "
        f"(tišina {broj(m['titl_tisina'], 1)})</div></div>"
        "<div class='kut' style='margin-top:10px'>• Titl isječka iz Sabora nije dobar ni u tišini: zapisnik nije "
        "doslovan govor, a imena i brojke u spontanom govoru oba slušatelja čuju krivo. Buka dodaje ~1 riječ u "
        "minuti.<br>• Pravi odgovor daje samo tvoja snimka: na reelovima iz auta (M21–M22) titl je bio "
        "5,8–6,5 krivih riječi u minuti nakon Claudea (čitan tekst).</div>"), top=TOP))
    # 7 probaj
    k.append(M4.kartica("PROBAJ", "Isječci iz prave epizode iz auta", [
        "1. Uzmi epizodu Sunčani4M (ili 20+ min razgovora u autu s gostom) i reci Claudeu <b>„napravi isječke”</b>.",
        "2. Za svaki prijedlog: počinje li i završava cijelom rečenicom? Je li to <b>misao jednog čovjeka</b> "
        "(ili pitanje + odgovor)? Bi li ga objavio bez izmjena?",
        "3. Javi u issueu koliko od 10 bi objavio i zašto ne ostale — to je jedini pravi test modula 7.",
        "4. Pitanja iz ranijih pregleda (#300, #292, #270, #81) i dalje vrijede."], top=TOP))
    dk = rad / "kartice"
    dk.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + M20.CSS20 % {"x": M20.LX, "w": M20.LW, "r": M20.RED} + CSS23
    return M2.snimi_kartice(land, dk, size=(M4.EW, M4.EH), extra_css=css)


def reprodukcija(rad, kartica_png, prozor, c):
    """Kartica isječka + zvuk isječka [c.od, c.do] iz prozora `prozor` (fixtures) + traka napretka."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    od_p = PROZORI[prozor][0]
    a, D = max(0.0, c["od"] - od_p - 0.15), c["do"] - c["od"] + 0.4

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=0x4caf7a:s={M4.EW}x8:r=30[t];"
              f"[bg][t]overlay=x='-W+W*t/{D:.3f}':y={M4.EH - 8}:shortest=1,"
              f"fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-ss", f"{a:.3f}", "-t", f"{D:.3f}", "-i", zvuk_put(prozor).resolve(), "-filter_complex", vf,
              "-map", "[v]", "-map", "1:a", "-af", f"afade=in:d=0.05,afade=out:st={D - 0.25:.3f}:d=0.25",
              "-t", f"{D:.3f}", *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or podaci()
    pr = d["primjeri"]
    png = kartice(rad, d)
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    M2.ff("-i", Path(png[1]).resolve(), "-i", Path(png[4]).resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M23_isjecci_auto.png").resolve())
    plan = [("k", png[0], 13.0), ("k", png[1], 16.0),
            ("k", png[2], 5.0), ("f", reprodukcija(rad, png[2], "p1", pr["p1"]["prije"])),
            ("k", png[3], 3.0), ("f", reprodukcija(rad, png[3], "p1", pr["p1"]["sada"])),
            ("k", png[4], 6.0), ("f", reprodukcija(rad, png[4], "p2", pr["p2"]["prije"])),
            ("k", png[5], 3.0), ("f", reprodukcija(rad, png[5], "p3", pr["p3"]["sada"])),
            ("k", png[6], 14.0), ("k", png[7], 12.0)]
    M4.slozi(plan, DEMO / "M23_isjecci_auto.mp4", rad, (M4.EW, M4.EH))
    return {v: {k: d[v][k] for k in ("objavljivo", "isjecaka", "preko_dva_govora", "usred_recenice")}
            for v in ("prije", "sada")}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("govor", help="mapa make_buka_auta.py napravi (govor.wav, referenca.json)")
        ap.add_argument("--izlaz", required=True)
        a = ap.parse_args()
        zvuk(a.govor, a.izlaz)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "prije":
        print(json.dumps(prije(), ensure_ascii=False)[:400])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "podaci":
        d = podaci()
        for v in ("prije", "sada"):
            r = d[v]
            print(f"== {v} ({d['verzije'][v]}): po pravilima {r['objavljivo']} / {r['isjecaka']}, preko dva govora "
                  f"{r['preko_dva_govora']}, usred rečenice {r['usred_recenice']}")
            for c in r["isjecci"]:
                print(f"  {c['id']:4s} {c['od']:7.1f}–{c['do']:7.1f} {','.join(c['pogreske']) or 'OK':22s} "
                      f"{c['pocetak_teksta'][:40]} … {c['kraj_teksta'][-40:]}")
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    ap.add_argument("--samo-kartice", action="store_true", help="samo PNG kartica (bez zvuka)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m23_"))
    rad.mkdir(parents=True, exist_ok=True)
    if a.samo_kartice:
        print(kartice(rad, podaci()))
        return
    print(json.dumps(napravi_demo(rad), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
