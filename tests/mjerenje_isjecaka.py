"""M12.1a: koliko prijedloga isjecci.py bi se moglo objaviti bez izmjena — na PRAVOM govoru s više tema.

Snimka: tests/make_govori.py (cijeli govori zastupnika iz VoxPopuli hr, jedan govor = jedna tema). Put je isti kao
kod Marka: pravi transcribe.py (zadano), analyze.py (--bez-slike) i isjecci.py predlozi (heuristika, BEZ Claudeove
ocjene i bez Claudeovih `trenuci` — to je M12.1b). Svaki prijedlog se ocijeni prema referenci: riječi transkripta
se poravnaju s tekstom govora (difflib na riječima bez kvačica i interpunkcije), pa se zna u kojoj je rečenici i
kojem govoru početak i kraj isječka.

Ono što Marko ne bi objavio bez izmjena, a mjeri se bez njegova ukusa (ROADMAP M12):
  * pocetak  — isječak počinje usred rečenice (prva riječ nije prva riječ rečenice u referenci)
  * veznik   — prva riječ je veznik koji traži ono prije („A", „I", „Ali", „Zato" …), osim na početku govora
  * kraj     — završava prije kraja rečenice (zadnja riječ nije zadnja riječ rečenice)
  * teme     — ide preko dva govora (promjena teme usred isječka)
  * trajanje — izvan 20–60 s (procjena isjecci.py nakon skraćenih stanki)
  * stanka   — stanka > 1,5 s unutar isječka (dvije cjeline)
  * preklop  — preklapa se s drugim prijedlogom više od 15 % kraćeg
„Objavljivo po pravilima" = ništa od toga. Cilj SPEC-a: barem 5 od 10. Ukus (hook, razumljivo bez ostatka) mjeri
M12.1b (zaseban Claude ocijeni prijedloge).

  python tests/mjerenje_isjecaka.py mjeri GOVOR RAD [--motor auto] [--broj 10]   transcribe + analyze + isjecci + ocjena
  python tests/mjerenje_isjecaka.py predlozi RAD [RAD ...] [--broj 10]          samo isjecci.py ponovo (bez whispera)
  python tests/mjerenje_isjecaka.py ocijeni RAD [RAD ...]
  python tests/mjerenje_isjecaka.py tablica RAD [RAD ...] [--json DAT]
  python tests/mjerenje_isjecaka.py izvoz RAD [RAD ...] --izlaz paket.json.gz    referenca + transkript (+ analiza)
  python tests/mjerenje_isjecaka.py uvoz paket.json.gz RAD                       natrag u RAD/<ime>/ (pa `predlozi`)
  python tests/mjerenje_isjecaka.py referenca GOVOR      pregled reference: govori, rečenice, interpunkcija, obraćanja

M18.2a: isti postupak na spontanom govoru iz Hrvatskog sabora (tests/make_sabor.py, isti oblik reference). Tekst
Sabora je zapisnik — `referenca` ispiše ima li interpunkciju (inače su pravila početka i kraja rečenice slijepa) i
kako govori počinju (obraćanja).

M12.1b — ukus: zaseban Claude radi „Clips for social media" koraci 1–5 iz SKILL.md (teme + trenuci, isjecci.py,
ocjene, provjeri) u mapi bez reference; mjeri se koliko od 10 po NJEGOVU redoslijedu ima ocjenu ≥ 7 i prolazi
pravila, i koji od njih počinju bez konteksta („U tom smislu", „ovog izvješća").
  python tests/mjerenje_isjecaka.py agent RAD/g1 MAPA            mapa za agenta: skill + epizoda + ZADATAK.md
  python tests/mjerenje_isjecaka.py spremi MAPA --ime opus1 --model "Claude Opus 5.5" [--izlaz DAT]
  python tests/mjerenje_isjecaka.py ukus RAD/g1 OCJENE.json [OCJENE.json ...] [--json DAT]

M23.1 — ista snimka u buci auta (isjecci.yml ulaz `buka`, tests/make_buka_auta.py napravi): pravila bez tema i s
temama iz reference (granice govora, kao Claude u koraku 1) u buci prema tišini, udio riječi poravnatih s referencom,
WER cijele snimke i unutar svakog prijedloga, i koji prijedlozi su se u buci pomaknuli ili nestali i zašto
(ispuštena riječ na granici, druga interpunkcija, druga stanka — inače heuristika izabrala drugo).
  python tests/mjerenje_isjecaka.py usporedi RAD/sabor_buka10 PAKET_ILI_RAD_TIŠINE [--json DAT]
"""
import argparse
import difflib
import gzip
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sadrzaj import fold  # noqa: E402

MIN_S, MAX_S = 20.0, 60.0
DUGA_STANKA = 1.5
PREKLAPANJE = 0.15
CILJ = 5                # od 10
VEZNICI_POCETKA = {"a", "i", "ali", "al", "pa", "te", "no", "nego", "vec", "jer", "dakle", "zato", "stoga",
                   "medjutim", "takodjer", "onda", "naime", "inace", "ili", "osim", "zbog"}
# obraćanje na početku govora („Gospođo predsjednice,", „Hvala lijepa, gospodine predsjedavajući.") — kao Markovo
# „Bok ljudi": isječak ne smije njime početi, a prva riječ iza njega je dobar početak (iako iza zareza)
# M18.2a: Sabor otvara sa „Zahvaljujem, gospodine potpredsjedniče, kolegice i kolege zastupnici.”
OBRACANJE = re.compile(r"^(gospod|gospoj|predsjed|povjeren|kolege|kolegic|kolega|postovan|cijenjen|dame|hvala|zahval|"
                       r"lijepa|lijepo|puno|velika|zastupni|ministr|vijecnic|potpredsjed|predstavni|uvazen|dragi|"
                       r"drage|g$|i$|te$)")
# M18.2a: usred govora u Saboru zastupnik pozdravi ili zahvali („Pozdravljam kolegu Turkalja, državnog tajnika.")
# — isječak koji time počinje nije za objavu ni kad nije početak govora
ZAHVALA_POCETAK = {"pozdravljam", "pozdravlja", "pozdravljamo", "zahvaljujem", "zahvaljujemo", "zahvaljam", "hvala"}
DRUKCIJE = 2            # toliko riječi reference na rubu smije biti rečeno drukčije (EU / Europska unija)
TUDJE_RIJECI = 3        # toliko riječi zaredom na rubu isječka kojih nema u govoru (predsjedavajući, prevoditelj)
# M12.1b: iz analiza.json u paket ide sve što treba analiza.txt (agent ga čita), bez slike
ANALIZA_PAKET = ("shofe", "trajanje", "trajanje_analize_s", "postavke", "zvuk", "govor", "odsjecci", "tisine",
                 "glasnoca")
PRAVILA = (("pocetak", "počinje usred rečenice"), ("veznik", "počinje veznikom"),
           ("obracanje", "počinje obraćanjem („Gospodine predsjedniče,“)"),
           ("kraj", "završava prije kraja rečenice"), ("teme", "preko dva govora (tema)"),
           ("tudje", "na rubu tuđe riječi (predsjedavajući)"),
           ("trajanje", "izvan 20–60 s"), ("stanka", "stanka > 1,5 s unutra"), ("preklop", "preklapa se s drugim"))


# --- referenca ----------------------------------------------------------------------------------------------

def pregled_reference(ref, primjera=40):
    """Kratki pregled referenca.json → (redci teksta, brojke). Brojke: govora, rečenica, rečenica u minuti,
    udio riječi s interpunkcijom na kraju, udio govora koji počinju obraćanjem."""
    rr = ref_rijeci(ref)
    govori = ref.get("govori") or []
    sirove = [x for r in ref.get("recenice") or [] for x in str(r["t"]).split() if fold(x)]
    s_interp = sum(1 for x in sirove if re.search(r"[,.!?:;…]$", x))
    obr = {x["govor"] for x in rr if x["obracanje"]}
    min_ = max(float(ref.get("trajanje") or 0.0), 1.0) / 60
    b = {"govora": len(govori), "recenica": len(ref.get("recenice") or []),
         "recenica_u_minuti": round(len(ref.get("recenice") or []) / min_, 1),
         "interpunkcija": round(s_interp / max(len(sirove), 1), 3),
         "s_obracanjem": len(obr), "minuta": round(min_, 1)}
    L = [f"{b['minuta']} min, {b['govora']} govora, {b['recenica']} rečenica ({b['recenica_u_minuti']} u minuti), "
         f"riječi s interpunkcijom {100 * b['interpunkcija']:.0f} %, govora s obraćanjem {b['s_obracanjem']}"]
    if b["interpunkcija"] < 0.03:
        L.append("UPOZORENJE: tekst reference skoro bez interpunkcije — granice rečenica nisu poznate")
    for gi, g in enumerate(govori[:primjera]):
        rijeci = str(g.get("tekst", "")).split()
        n = sum(1 for x in rr if x["govor"] == gi and x["obracanje"])
        L.append(f"  {gi:2d} {g.get('speaker_id', g.get('govornik', '?'))} ({g.get('e', 0) - g.get('s', 0):.0f} s, "
                 f"obraćanje {n}): {' '.join(rijeci[:14])} … {' '.join(rijeci[-6:])}")
    return L, b


def duljina_obracanja(rijeci):
    """Koliko prvih riječi govora je obraćanje: dijelovi do zareza/točke (najviše 5 riječi) od samih riječi
    obraćanja. „Gospođo predsjednice, dugo je …" → 2; „Hvala lijepa, gospodine predsjedavajući. Donošenje" → 4."""
    n, dio = 0, []
    for k, x in enumerate(rijeci):
        dio.append(x)
        if re.search(r"[,.!:;]$", x):
            f = [fold(y) for y in dio]
            if len(dio) > 5 or not all(y and OBRACANJE.match(y) for y in f):
                break
            n, dio = k + 1, []
    return n


def ref_rijeci(ref):
    """Riječi reference redom: [{w (bez kvačica), govor, rec, poc, kraj, poc_govora, obracanje}] iz `recenice`.
    Iza obraćanja na početku govora `poc` je True (tamo isječak smije početi)."""
    out = []
    prosli_govor = None
    obr = 0
    for ri, r in enumerate(ref.get("recenice") or []):
        sirove = [x for x in str(r["t"]).split() if fold(x)]
        if r["govor"] != prosli_govor:
            sve = [x for q in ref["recenice"] if q["govor"] == r["govor"] for x in str(q["t"]).split() if fold(x)]
            obr = duljina_obracanja(sve)
        for k, x in enumerate(sirove):
            out.append({"w": fold(x), "t": x, "govor": r["govor"], "rec": ri, "poc": k == 0 or (obr > 0 and k == obr),
                        "kraj": k == len(sirove) - 1, "poc_govora": k == 0 and r["govor"] != prosli_govor,
                        "obracanje": k < obr})
        obr = max(0, obr - len(sirove))
        if sirove:
            prosli_govor = r["govor"]
    return out


def poravnaj(words, rr):
    """Indeks riječi reference za svaku riječ transkripta (None = nije poravnata)."""
    return poravnaj_i_wer(words, rr)[0]


def poravnaj_i_wer(words, rr):
    """(mapa kao `poravnaj`, WER cijele snimke iz istog poravnanja). WER iz difflibovih operacija (zamjena =
    veća od dvije strane, brisanje, umetanje) je gornja granica pravog (Levenshtein) — na 3000+ riječi pravi je
    prespor za testove, a za usporedbu buke i tišine na istoj snimci dovoljan."""
    hyp = [fold(w["w"]) for w in words]
    m = difflib.SequenceMatcher(None, hyp, [x["w"] for x in rr], autojunk=False)
    mapa = [None] * len(words)
    gresaka = 0
    for op, i1, i2, j1, j2 in m.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                mapa[i1 + k] = j1 + k
        if op == "replace":
            gresaka += max(sum(1 for x in hyp[i1:i2] if x), j2 - j1)
        elif op == "delete":
            gresaka += sum(1 for x in hyp[i1:i2] if x)
        elif op == "insert":
            gresaka += j2 - j1
    return mapa, round(gresaka / max(len(rr), 1), 3)


def udaljenost(ref, hyp):
    """Levenshtein na riječima (za kratke raspone: jedan prijedlog)."""
    pret = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(pret[j] + 1, cur[j - 1] + 1, pret[j - 1] + (r != h))
        pret = cur
    return pret[-1]


def _granica(mapa, a, b, smjer, rr=None):
    """(riječ reference na početku (smjer +1) ili kraju (−1) raspona riječi transkripta [a, b], tuđih riječi).
    Neporavnate riječi na rubu su krivo čute riječi govora (pomaknu procjenu za toliko riječi, ali ne preko
    susjedne poravnate ni u drugi govor) ili riječi kojih u govoru nema — „tuđe" (predsjedavajući, prevoditelj)."""
    rng = range(a, b + 1) if smjer > 0 else range(b, a - 1, -1)
    for k, i in enumerate(rng):
        if mapa[i] is not None:
            m = mapa[i]
            if smjer > 0:
                prije = next((mapa[x] for x in range(a - 1, -1, -1) if mapa[x] is not None), -1)
                dno = prije + 1
                if rr is not None:
                    dno = max(dno, next((x for x in range(m, -1, -1) if x == 0 or rr[x - 1]["govor"] != rr[m]["govor"]), 0))
                j = max(m - k, dno)
                return j, k - (m - j)
            poslije = next((mapa[x] for x in range(b + 1, len(mapa)) if mapa[x] is not None), None)
            vrh = (poslije - 1) if poslije is not None else (len(rr) - 1 if rr is not None else m + k)
            if rr is not None:
                vrh = min(vrh, next((x for x in range(m, len(rr)) if x + 1 >= len(rr) or rr[x + 1]["govor"] != rr[m]["govor"]),
                                    len(rr) - 1))
            j = min(m + k, vrh)
            return j, k - (j - m)
    return None, 0


# --- ocjena -------------------------------------------------------------------------------------------------

def rijeci_isjecka(words, c):
    """Indeksi riječi transkripta u isječku [od, do]."""
    idx = [i for i, w in enumerate(words) if w["s"] >= c["od"] - 0.02 and w["e"] <= c["do"] + 0.02]
    return (idx[0], idx[-1]) if idx else (None, None)


def _preklop(c, d):
    ov = max(0.0, min(c["do"], d["do"]) - max(c["od"], d["od"]))
    return ov > PREKLAPANJE * min(c["do"] - c["od"], d["do"] - d["od"])


def ocijeni_isjecak(c, words, mapa, rr, ostali=()):
    a, b = rijeci_isjecka(words, c)
    out = {"id": c.get("id"), "od": c["od"], "do": c["do"], "trajanje": c.get("trajanje"),
           "heuristika": (c.get("heuristika") or {}).get("ocjena"), "pocetak_teksta": "", "kraj_teksta": ""}
    pogreske = []
    if a is None:
        out.update({"pogreske": ["pocetak", "kraj"], "objavljivo": False})
        return out
    (ra, tudje_a), (rb, tudje_b) = _granica(mapa, a, b, +1, rr), _granica(mapa, a, b, -1, rr)
    out["pocetak_teksta"] = " ".join(words[i]["w"] for i in range(a, min(b, a + 7) + 1))
    out["kraj_teksta"] = " ".join(words[i]["w"] for i in range(max(a, b - 6), b + 1))
    out["poravnato"] = round(sum(mapa[i] is not None for i in range(a, b + 1)) / (b - a + 1), 2)
    if ra is None or rb is None or ra > rb:
        pogreske += ["pocetak", "kraj"]
    else:
        A, B = rr[min(ra, len(rr) - 1)], rr[min(rb, len(rr) - 1)]
        # M23.1: raspon reference (za usporedbu buke i tišine) i WER unutar prijedloga
        ref_w = [x["w"] for x in rr[ra:rb + 1]]
        hyp_w = [fold(words[i]["w"]) for i in range(a, b + 1) if fold(words[i]["w"])]
        out["ref"] = [ra, rb]
        out["wer"] = round(udaljenost(ref_w, hyp_w) / max(len(ref_w), 1), 3)
        out.update({"govor_od": A["govor"], "govor_do": B["govor"], "poc_govora": A["poc_govora"],
                    "kraj_govora": rb + 1 >= len(rr) or rr[rb + 1]["govor"] != B["govor"],
                    "recenica": [A["rec"], B["rec"]]})
        # do granice rečenice ostalo ≤ 2 riječi reference koje nijedna riječ transkripta ne pokriva: whisper ih je
        # rekao drukčije („s EU." za „s Europskom unijom.") — isječak je na granici
        pokrivene = {m for m in mapa if m is not None}
        if not A["poc"]:
            p = next(k for k in range(ra, -1, -1) if rr[k]["poc"])
            if ra - p > DRUKCIJE or any(k in pokrivene for k in range(p, ra)):
                pogreske.append("pocetak")
                out["pocetak_pomak"] = ra - p  # koliko riječi rečenice nedostaje (za popravak)
        if not B["kraj"]:
            e = next(k for k in range(rb, len(rr)) if rr[k]["kraj"])
            if e - rb > DRUKCIJE or any(k in pokrivene for k in range(rb + 1, e + 1)):
                pogreske.append("kraj")
                out["kraj_pomak"] = e - rb
        if A["govor"] != B["govor"]:
            pogreske.append("teme")
        if fold(words[a]["w"]) in VEZNICI_POCETKA and not A["poc_govora"]:
            pogreske.append("veznik")
        if A.get("obracanje") or fold(words[a]["w"]) in ZAHVALA_POCETAK:
            pogreske.append("obracanje")
    if max(tudje_a, tudje_b) >= TUDJE_RIJECI:
        pogreske.append("tudje")
        out["tudje"] = [tudje_a, tudje_b]
    t = c.get("trajanje")
    if t is None or not (MIN_S - 0.5 <= float(t) <= MAX_S + 0.5):
        pogreske.append("trajanje")
    stanke = [words[i + 1]["s"] - words[i]["e"] for i in range(a, b)]
    if stanke and max(stanke) > DUGA_STANKA:
        pogreske.append("stanka")
        out["najdulja_stanka"] = round(max(stanke), 2)
    if any(_preklop(c, d) for d in ostali if d is not c):
        pogreske.append("preklop")
    out["pogreske"] = pogreske
    out["objavljivo"] = not pogreske
    return out


def ocijeni(isjecci, words, ref):
    rr = ref_rijeci(ref)
    mapa, wer = poravnaj_i_wer(words, rr)
    govor = [c for c in isjecci if c.get("vrsta") != "pjesma"]
    rez = [ocijeni_isjecak(c, words, mapa, rr, govor) for c in govor]
    n = len(rez)
    ok = sum(r["objavljivo"] for r in rez)
    po = {k: sum(k in r["pogreske"] for r in rez) for k, _ in PRAVILA}
    pokriveno = sum(m is not None for m in mapa) / max(len(mapa), 1)
    gov = ref.get("govori") or []
    return {"isjecaka": n, "objavljivo": ok, "na_10": round(10 * ok / n, 1) if n else 0.0,
            "prolazi": n > 0 and 10 * ok / n >= CILJ, "po_pravilu": po,
            "poravnato_rijeci": round(pokriveno, 3), "wer_rijeci": wer,
            "pokriveno_reference": round(len({m for m in mapa if m is not None}) / max(len(rr), 1), 3),
            "govora": len(gov), "govora_20_60": sum(MIN_S <= g["e"] - g["s"] <= MAX_S + 10 for g in gov),
            "recenica": len(ref.get("recenice") or []), "isjecci": rez}


# --- pokretanje proizvoda -----------------------------------------------------------------------------------

def _pokreni(argv, dopusteni=(0,), ispis=print):
    import os
    env = dict(os.environ, PYTHONUTF8="1")
    p = subprocess.run([sys.executable, *argv], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env)
    if p.returncode not in dopusteni:
        ispis((p.stdout or "")[-3000:] + (p.stderr or "")[-3000:])
        raise RuntimeError(f"{Path(argv[0]).name} pao (kod {p.returncode})")
    return p.stdout


def predlozi(rad, broj=10, ispis=print):
    """isjecci.py predlozi --ponovo na spremljenom transkriptu (+ analiza.json ako postoji)."""
    proj = Path(rad) / "projekt"
    if (proj / "isjecci.json").exists():
        (proj / "isjecci.json").unlink()
    out = _pokreni([str(SCRIPTS / "isjecci.py"), str(proj), "predlozi", "--broj", str(broj)], (0, 1), ispis)
    prvi = [x for x in out.splitlines() if x.startswith(("Snimka ", "Predloženo", "Napomena"))]
    ispis("\n".join("   " + x for x in prvi), flush=True)


def ocijeni_rad(rad, ispis=print):
    rad = Path(rad)
    proj = rad / "projekt"
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    data = json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))
    rez = ocijeni(data.get("isjecci") or [], words, ref)
    rez["ime"] = rad.name
    rez["minuta"] = round(ref["trajanje"] / 60, 2)
    stari = rad / "isjecci_mjerenje.json"
    if stari.exists():
        s = json.loads(stari.read_text(encoding="utf-8"))
        for k in ("sekundi", "motor"):
            if k in s:
                rez[k] = s[k]
    stari.write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    ispis(f"{rad.name}: objavljivo po pravilima {rez['objavljivo']} / {rez['isjecaka']} "
          f"({rez['na_10']:g} od 10) {'✅' if rez['prolazi'] else '❌'}", flush=True)
    return rez


def mjeri(govor, rad, motor="auto", broj=10, ispis=print):
    import time
    import mjerenje_pokusaja as mp
    import mjerenje_transkripcije as mt
    govor, rad = Path(govor), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    shutil.copy(govor / "referenca.json", rad / "referenca.json")
    proj = mt.napravi_projekt(govor, rad / "projekt")
    ispis(f"== {govor.name}: transcribe.py ==", flush=True)
    sekundi = mp.transkribiraj(proj, motor, ispis=ispis)
    t0 = time.perf_counter()
    _pokreni([str(SCRIPTS / "analyze.py"), str(proj), "--bez-slike"], (0, 1), ispis)
    predlozi(rad, broj, ispis)
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    (rad / "isjecci_mjerenje.json").write_text(json.dumps(
        {"sekundi": round(sekundi, 1), "motor": (tr.get("obrada") or {}).get("motor") or tr.get("model"),
         "sekundi_isjecci": round(time.perf_counter() - t0, 1)}), encoding="utf-8")
    return ocijeni_rad(rad, ispis)


# --- tablica ------------------------------------------------------------------------------------------------

def tablica(zapisi, primjera=12):
    L = ["## Isječci na pravom govoru (M12.1a, heuristika bez Claudea)", "",
         "| snimka | min | govora (20–70 s) | rečenica | poravnato | prijedloga | objavljivo po pravilima | na 10 |",
         "|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        L.append(f"| {z.get('ime', '?')} | {z.get('minuta', 0):g} | {z['govora']} ({z['govora_20_60']}) | "
                 f"{z['recenica']} | {100 * z['poravnato_rijeci']:.0f} % | {z['isjecaka']} | {z['objavljivo']} | "
                 f"**{z['na_10']:g}** {'✅' if z['prolazi'] else '❌'} |")
    L += ["", "| zašto ne bi objavio bez izmjena | prijedloga |", "|---|---|"]
    for k, opis in PRAVILA:
        L.append(f"| {opis} | {sum(z['po_pravilu'][k] for z in zapisi)} |")
    L += ["", "| isječak | trajanje | heur. | govor | pogreške | početak … kraj |", "|---|---|---|---|---|---|"]
    n = 0
    for z in zapisi:
        for r in z["isjecci"]:
            if n >= primjera * max(len(zapisi), 1):
                break
            n += 1
            gov = (f"{r.get('govor_od')}" + ("" if r.get("govor_od") == r.get("govor_do") else f"→{r.get('govor_do')}")
                   + (" (od početka)" if r.get("poc_govora") else ""))
            pog = ", ".join(k + (f" ({r['pocetak_pomak']} r.)" if k == "pocetak" and "pocetak_pomak" in r else "")
                            + (f" ({r['tudje'][0]} + {r['tudje'][1]})" if k == "tudje" and "tudje" in r else "")
                            + (f" ({r['kraj_pomak']} r.)" if k == "kraj" and "kraj_pomak" in r else "")
                            + (f" ({r['najdulja_stanka']:g} s)" if k == "stanka" and "najdulja_stanka" in r else "")
                            for k in r["pogreske"]) or "✅"
            L.append(f"| {r['id']} | {r.get('trajanje')} s | {r.get('heuristika')} | {gov} | {pog} | "
                     f"„{r['pocetak_teksta']} …“ … „… {r['kraj_teksta']}“ |")
    return "\n".join(L)


# --- paket --------------------------------------------------------------------------------------------------

def izvoz(radovi, izlaz):
    paket = {}
    for r in radovi:
        r = Path(r)
        t = r / "projekt" / "transcript.json"
        if not t.exists():
            continue
        tr = json.loads(t.read_text(encoding="utf-8"))
        d = {"referenca": json.loads((r / "referenca.json").read_text(encoding="utf-8")),
             "language": tr.get("language"), "obrada": {"motor": (tr.get("obrada") or {}).get("motor")},
             "words": [[w["w"], w["s"], w["e"], w.get("p", 1.0)] + ([w["pk"]] if "pk" in w else [])
                       for w in tr.get("words") or []]}   # M23.4b3a: 5. stupac = vjerojatnost točke (Parakeet)
        an = r / "projekt" / "analiza.json"
        if an.exists():
            a = json.loads(an.read_text(encoding="utf-8"))
            d["analiza"] = {k: a[k] for k in ANALIZA_PAKET if k in a}
        paket[r.name] = d
    Path(izlaz).write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    return paket


def uvoz(paket, rad):
    data = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    out = []
    for ime, d in data.items():
        r = Path(rad) / ime
        (r / "projekt").mkdir(parents=True, exist_ok=True)
        (r / "referenca.json").write_text(json.dumps(d["referenca"], ensure_ascii=False), encoding="utf-8")
        words = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3], **({"pk": x[4]} if len(x) > 4 else {})}
                 for x in d["words"]]
        (r / "projekt" / "transcript.json").write_text(
            json.dumps({"language": d.get("language"), "words": words, "obrada": d.get("obrada") or {}},
                       ensure_ascii=False), encoding="utf-8")
        if d.get("analiza"):
            (r / "projekt" / "analiza.json").write_text(json.dumps(d["analiza"], ensure_ascii=False), encoding="utf-8")
        out.append(r)
    return out


# --- M12.1b: ukus (zaseban Claude ocijeni) ------------------------------------------------------------------

UKUS = 7                # ocjena od koje Claude kaže „za objavu" (isjecci.py provjeri)
# riječi u PRVOJ rečenici isječka koje upućuju na nešto izvan njega: pokazne zamjenice („U tom smislu",
# „ovog izvješća", „ove zajednice"), osobne za nekoga neuvedenog („on", „njihov") i izrazi „kao što sam rekao"
KONTEKST_RIJECI = {"to", "tog", "toga", "tom", "tome", "taj", "ta", "tu", "tim", "tih", "tima", "takav", "takva",
                   "takvo", "takve", "takvi", "ovo", "ovog", "ovoga", "ovom", "ovome", "ovaj", "ova", "ovu", "ove",
                   "ovi", "ovim", "ovih", "ovakav", "ovakva", "on", "ona", "oni", "one", "njega", "njemu", "nju",
                   "njoj", "njih", "njima", "navedeni", "navedene", "spomenuti", "spomenute", "prethodni",
                   "prethodno", "gore"}
KONTEKST_PREFIKSI = ("njegov", "njezin", "njihov", "njen")
KONTEKST_IZRAZI = ("kao sto sam rekao", "kao sto sam rekla", "kao sto sam vec", "kao sto rekoh", "rekao sam vec",
                   "kao sto smo rekli", "vec sam spomenuo", "vec sam spomenula", "ranije spomenut")


def prva_recenica(tekst):
    m = re.search(r"[.!?…](?:\s|$)", tekst or "")
    return (tekst or "")[: m.end()].strip() if m else (tekst or "").strip()


def treba_kontekst(tekst):
    """Riječi/izrazi prve rečenice koji upućuju izvan isječka (prazno = razumljivo samo za sebe)."""
    prva = prva_recenica(tekst)
    f = " ".join(fold(x) for x in prva.split() if fold(x))
    out = [iz for iz in KONTEKST_IZRAZI if iz in f]
    for x in f.split():
        if x in KONTEKST_RIJECI or x.startswith(KONTEKST_PREFIKSI):
            if x not in out:
                out.append(x)
    return out


def _redoslijed(c):
    oc = c.get("ocjena")
    oc = float(oc) if isinstance(oc, (int, float)) and not isinstance(oc, bool) else -1.0
    return (-oc, -float((c.get("heuristika") or {}).get("ocjena") or 0.0))


def s_izrezima(c):
    """Isječak kakav ide u video: `izrezi` (rečenice koje Claude izbaci unutar isječka) skrate trajanje, a izrez na
    samom početku/kraju pomakne granicu (prva/zadnja riječ koju gledatelj čuje)."""
    iz = sorted((float(x["od"]), float(x["do"])) for x in c.get("izrezi") or [] if float(x["do"]) > float(x["od"]))
    if not iz:
        return c
    d = dict(c)
    for a, b in iz:
        if a <= d["od"] + 0.3 < b:
            d["od"] = b
    for a, b in reversed(iz):
        if a < d["do"] - 0.3 <= b:
            d["do"] = a
    if d.get("trajanje") is not None:
        izbaceno = sum(max(0.0, min(b, c["do"]) - max(a, c["od"])) for a, b in iz)
        d["trajanje"] = round(float(d["trajanje"]) - izbaceno, 1)
    return d


def ocijeni_ukus(isjecci, words, ref, broj=10):
    """Claudeov redoslijed (ocjena, pa Shofeova) → prvih `broj` neodbačenih; za svaki pravila M12.1a + ocjena +
    kontekst. „Za objavu" = ocjena ≥ 7 i objavljivo po pravilima."""
    zivi = [c for c in isjecci if c.get("status") != "odbacen" and c.get("vrsta") != "pjesma"]
    zivi.sort(key=_redoslijed)
    top = [s_izrezima(c) for c in zivi[:broj]]
    rr = ref_rijeci(ref)
    mapa = poravnaj(words, rr)
    rez = []
    for k, c in enumerate(top):
        # preklapanje: od dva isječka koji govore isto Marko uzme bolje ocijenjeni — kažnjava se samo niži
        r = ocijeni_isjecak(c, words, mapa, rr, top[:k])
        r.update({"ocjena": c.get("ocjena"), "razlog": c.get("razlog") or "", "naslov": c.get("naslov") or "",
                  "hook": c.get("hook") or "", "izvor": c.get("izvor") or "shofe", "izrezi": len(c.get("izrezi") or []),
                  "kontekst": treba_kontekst(c.get("tekst") or c.get("pocetak") or "")})
        visoko = isinstance(r["ocjena"], (int, float)) and r["ocjena"] >= UKUS
        r["visoko"] = bool(visoko)
        r["za_objavu"] = bool(visoko and r["objavljivo"])
        rez.append(r)
    n = len(rez)
    za = sum(r["za_objavu"] for r in rez)
    return {"isjecaka": n, "za_objavu": za, "na_10": round(10 * za / n, 1) if n else 0.0,
            "prolazi": n > 0 and 10 * za / n >= CILJ,
            "visoko": sum(r["visoko"] for r in rez),
            "objavljivo": sum(r["objavljivo"] for r in rez),
            "visoko_krivo": [r["id"] for r in rez if r["visoko"] and not r["objavljivo"]],
            "nisko_dobro": [r["id"] for r in rez if not r["visoko"] and r["objavljivo"]],
            "kontekst_visoko": [r["id"] for r in rez if r["visoko"] and r["kontekst"]],
            "kontekst_za_objavu": [r["id"] for r in rez if r["za_objavu"] and r["kontekst"]],
            "claudeovih": sum(r["izvor"] == "claude" for r in rez),
            "ukupno_kandidata": len(zivi), "isjecci": rez}


def _projekt_agenta(rad, proj):
    """Projekt kakav Claude vidi kod Marka nakon transcribe.py + analyze.py (bez slike i bez source.mp4):
    transcript.json, analiza.json (bez tema/trenutaka) + analiza.txt, edit.json + transcript.txt (plan.py)."""
    src = Path(rad) / "projekt"
    proj.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "transcript.json", proj / "transcript.json")
    an = json.loads((src / "analiza.json").read_text(encoding="utf-8"))
    an = {k: v for k, v in an.items() if k not in ("teme", "trenuci")}
    # stari paketi (#153) nemaju zvuk/postavke — analiza.txt ih traži
    an.setdefault("shofe", "mjerenje")
    an.setdefault("trajanje_analize_s", 0.0)
    an.setdefault("postavke", {"tisina_min": 0.5})
    an.setdefault("zvuk", {"glasnoca_lufs": None, "vrh_dbtp": None, "napomena": "nije izmjereno u ovoj kopiji"})
    an["slika"] = False
    (proj / "analiza.json").write_text(json.dumps(an, ensure_ascii=False, indent=1), encoding="utf-8")
    (proj / "project.json").write_text(json.dumps({"duration": an.get("trajanje"), "format": "16:9"}),
                                       encoding="utf-8")
    _pokreni([str(SCRIPTS / "plan.py"), str(proj)])
    _pokreni([str(SCRIPTS / "analyze.py"), str(proj), "--provjeri"], (0, 1))
    return proj


ZADATAK = """# Zadatak

Marko (Kutina; reelovi, podcast Sunčani4M) piše: **„Napravi isječke iz ove snimke za Instagram, TikTok i Shorts."**

Ti si Claude sa skillom Shofe. Skill je u `{skill}` — pročitaj `{skill}/SKILL.md` i radi točno po njemu.
Projekt je `{proj}`: snimka ({minuta:.0f} min) je već pripremljena, transkribirana (`transcript.json`,
`transcript.txt`) i `analyze.py` je već pokrenut (`analiza.json`, `analiza.txt`). U ovoj kopiji nema video
datoteke (`source.mp4`), pa sliku, `kadar.py`, `govornici.py` i render preskoči.

Napravi „Clips for social media" korake 1–5 iz SKILL.md:
1. korak 1: upiši `teme` i `trenuci` u `analiza.json` (kako kaže „First edit of a video", korak 5) i provjeri ih
   s `analyze.py … --provjeri`;
2. koraci 2–4: `isjecci.py`, ocijeni svaki kandidat (smiješ mijenjati granice i dodavati svoje kako SKILL.md kaže),
   `isjecci.py … provjeri` dok ne prođe bez grešaka;
3. korak 5: napiši popis koji bi Marku poslao — i stani (Marko sad nije tu da bira; ništa ne odobravaj i ne
   odbacuj umjesto njega, ne renderiraj).

Python skripte pokreći s `python`. Radi samo s datotekama u `{mapa}` (ne traži druge mape ni repozitorij).
"""


def agent(rad, mapa):
    """Mapa za zasebnog Claudea: kopija skilla, projekt bez reference i ZADATAK.md."""
    mapa = Path(mapa).resolve()
    if mapa.exists():
        shutil.rmtree(mapa)
    skill = mapa / "shofe-montaza"
    shutil.copytree(ROOT / "shofe-montaza", skill, ignore=shutil.ignore_patterns("__pycache__", "models"))
    proj = _projekt_agenta(rad, mapa / "epizoda")
    trajanje = json.loads((proj / "analiza.json").read_text(encoding="utf-8")).get("trajanje") or 0
    (mapa / "ZADATAK.md").write_text(ZADATAK.format(skill=skill, proj=proj, mapa=mapa, minuta=trajanje / 60),
                                     encoding="utf-8")
    return mapa


SPREMI_POLJA = ("id", "od", "do", "trajanje", "ocjena", "razlog", "naslov", "hook", "izvor", "status", "pocetak",
                "kraj", "izrezi")


def spremi_agenta(mapa, ime, model, izlaz=None, rad=None):
    """Agentov rad (teme, trenuci, ocijenjeni isječci) → tests/fixtures/isjecci/<ime>.json (bez transkripta)."""
    proj = Path(mapa) / "epizoda"
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    data = json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))
    isj = []
    for c in data.get("isjecci") or []:
        d = {k: c[k] for k in SPREMI_POLJA if k in c}
        d["tekst"] = c.get("tekst") or ""
        d["heuristika"] = {"ocjena": (c.get("heuristika") or {}).get("ocjena")}
        isj.append(d)
    out = {"ime": ime, "model": model, "snimka": Path(rad).name if rad else "g1", "shofe": data.get("shofe"),
           "novi_pokrenut": int(data.get("novi_pokrenut") or 0),
           "teme": an.get("teme") or [], "trenuci": an.get("trenuci") or [], "isjecci": isj}
    izlaz = Path(izlaz) if izlaz else ROOT / "tests" / "fixtures" / "isjecci" / f"ocjene_{ime}.json"
    izlaz.parent.mkdir(parents=True, exist_ok=True)
    izlaz.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return izlaz


def heuristika_s_trenucima(rad, ocjene, broj=10, ispis=print):
    """isjecci.py predlozi na istom transkriptu s agentovim `teme`/`trenuci` → pravila (kao M12.1a)."""
    return predlozi_na_kopiji(rad, ocjene.get("teme") or [], ocjene.get("trenuci") or [], broj)


def predlozi_na_kopiji(rad, teme=None, trenuci=None, broj=10, govornici=None):
    """isjecci.py predlozi + ocjena na kopiji rada (izvorni rad se ne mijenja) s ovim `teme` / `trenuci` u
    analiza.json (None = bez njih) → zapis kao `ocijeni_rad`. `govornici` (M23.4b1) = sadržaj govornici.json
    (None = bez govornika, kao dosad)."""
    import tempfile
    rad = Path(rad)
    with tempfile.TemporaryDirectory() as tmp:
        kopija = Path(tmp) / rad.name
        (kopija / "projekt").mkdir(parents=True)
        shutil.copy(rad / "referenca.json", kopija / "referenca.json")
        shutil.copy(rad / "projekt" / "transcript.json", kopija / "projekt" / "transcript.json")
        ap = rad / "projekt" / "analiza.json"
        an = json.loads(ap.read_text(encoding="utf-8")) if ap.exists() else {}
        an.pop("teme", None)
        an.pop("trenuci", None)
        if teme:
            an["teme"] = teme
        if trenuci:
            an["trenuci"] = trenuci
        (kopija / "projekt" / "analiza.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
        if govornici:
            (kopija / "projekt" / "govornici.json").write_text(json.dumps(govornici, ensure_ascii=False),
                                                               encoding="utf-8")
        predlozi(kopija, broj, ispis=lambda *a, **k: None)
        return ocijeni_rad(kopija, ispis=lambda *a, **k: None)


def ukus(rad, datoteke, ispis=print):
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    zapisi = []
    for f in datoteke:
        o = json.loads(Path(f).read_text(encoding="utf-8"))
        z = ocijeni_ukus(o["isjecci"], words, ref)
        h = heuristika_s_trenucima(rad, o)
        z.update({"ime": o.get("ime") or Path(f).stem, "model": o.get("model"), "trenutaka": len(o.get("trenuci") or []),
                  "tema": len(o.get("teme") or []), "heuristika_s_trenucima": h["objavljivo"],
                  "novi": int(o.get("novi_pokrenut") or 0),
                  "heuristika_isjecaka": h["isjecaka"]})
        zapisi.append(z)
        ispis(f"{z['ime']}: za objavu (≥ {UKUS} i po pravilima) {z['za_objavu']} / {z['isjecaka']} "
              f"{'✅' if z['prolazi'] else '❌'}  (≥ {UKUS}: {z['visoko']}, po pravilima: {z['objavljivo']}, "
              f"kandidata {z['ukupno_kandidata']}, novi {z['novi']}×, "
              f"heuristika s trenucima {h['objavljivo']} / {h['isjecaka']})", flush=True)
    return zapisi


def tablica_ukusa(zapisi):
    L = ["## Isječci: Claudeova ocjena (M12.1b/c)", "",
         "| agent | model | tema / trenutaka | heuristika s trenucima (po pravilima) | ≥ 7 | po pravilima | "
         "**≥ 7 i po pravilima** | ≥ 7 a krivo | < 7 a dobro | ≥ 7 bez konteksta? | Claudeovih | kandidata | novi |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        L.append(f"| {z['ime']} | {z.get('model') or '?'} | {z['tema']} / {z['trenutaka']} | "
                 f"{z['heuristika_s_trenucima']} / {z['heuristika_isjecaka']} | {z['visoko']} | {z['objavljivo']} | "
                 f"**{z['za_objavu']} / {z['isjecaka']}** {'✅' if z['prolazi'] else '❌'} | "
                 f"{', '.join(z['visoko_krivo']) or '—'} | {', '.join(z['nisko_dobro']) or '—'} | "
                 f"{', '.join(z['kontekst_visoko']) or '—'} | {z['claudeovih']} | {z.get('ukupno_kandidata', '?')} | "
                 f"{z.get('novi', 0)}× |")
    for z in zapisi:
        L += ["", f"### {z['ime']}", "", "| # | isječak | ocjena | pravila | kontekst | početak | razlog |",
              "|---|---|---|---|---|---|---|"]
        for k, r in enumerate(z["isjecci"], 1):
            L.append(f"| {k} | {r['id']}{' (C)' if r['izvor'] == 'claude' else ''} | {r['ocjena']} | "
                     f"{', '.join(r['pogreske']) or '✅'} | {', '.join(r['kontekst']) or '—'} | "
                     f"„{r['pocetak_teksta']} …“ | {r['razlog']} |")
    return "\n".join(L)


# --- M23.1: ista snimka u buci auta prema tišini -------------------------------------------------------------

POMAK_ISTI = DRUKCIJE   # granica pomaknuta za ≤ toliko riječi reference = isti isječak
KRAJ_RECENICE = re.compile(r"[.!?…][\"'”“»)]*$")
RAZLOZI = (("ispustena", "ispuštena / krivo čuta riječ na granici"), ("interpunkcija", "druga interpunkcija na granici"),
           ("stanka", "druga stanka na granici"), ("odabir", "granica ista, heuristika izabrala drugo"))


def teme_iz_reference(ref):
    """Teme na granicama govora (kao što ih Claude napiše u koraku 1: jedan govor = jedna tema)."""
    return [{"od": g["s"], "do": g["e"], "naslov": f"Govor {i}"} for i, g in enumerate(ref.get("govori") or [])]


def _ucitaj_rad(rad):
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    return stanje(ref, words)


def stanje(ref, words):
    """Transkript poravnat s referencom: {ref, words, rr, mapa, natrag (riječ reference → prva riječ transkripta),
    wer}."""
    rr = ref_rijeci(ref)
    mapa, wer = poravnaj_i_wer(words, rr)
    natrag = {}
    for i, m in enumerate(mapa):
        if m is not None:
            natrag.setdefault(m, i)
    return {"ref": ref, "words": words, "rr": rr, "mapa": mapa, "natrag": natrag, "wer": wer}


def _na_granici(j, T, B, prag=None):
    """Zašto bi granica ispred riječi reference `j` mogla biti različita u buci (B) i tišini (T): riječ `j` ili ona
    prije nje nije poravnata u jednom od transkripata (ispuštena / krivo čuta), riječ ispred granice ima drugu
    interpunkciju (kraj rečenice), ili je stanka ispred `j` druge vrste (preko / ispod PAUZA_GRANICA) ili se
    razlikuje ≥ 0,5 s. → razlog ili None."""
    prag = 1.0 if prag is None else prag
    if j <= 0 or j >= len(T["rr"]):
        return None
    it, ib = T["natrag"].get(j), B["natrag"].get(j)
    pt, pb = T["natrag"].get(j - 1), B["natrag"].get(j - 1)
    if it is None or ib is None or pt is None or pb is None:
        return "ispustena"
    kt = bool(KRAJ_RECENICE.search(T["words"][it - 1]["w"])) if it > 0 else True
    kb = bool(KRAJ_RECENICE.search(B["words"][ib - 1]["w"])) if ib > 0 else True
    if kt != kb:
        return "interpunkcija"
    st = T["words"][it]["s"] - T["words"][it - 1]["e"] if it > 0 else 99.0
    sb = B["words"][ib]["s"] - B["words"][ib - 1]["e"] if ib > 0 else 99.0
    if (st >= prag) != (sb >= prag) or abs(st - sb) >= 0.5:
        return "stanka"
    return None


def tocke(X):
    """Kraj rečenice u transkriptu prema referenci (riječi poravnate s njom): točnih, lažnih (točka / upitnik usred
    rečenice reference — isječak tamo može početi ili završiti) i propuštenih (kraj rečenice bez točke)."""
    out = {"tocnih": 0, "laznih": 0, "propustenih": 0}
    for i, j in enumerate(X["mapa"]):
        if j is None:
            continue
        tocka, kraj = bool(KRAJ_RECENICE.search(X["words"][i]["w"])), X["rr"][j]["kraj"]
        if tocka:
            out["tocnih" if kraj else "laznih"] += 1
        elif kraj:
            out["propustenih"] += 1
    return out


def wer_po_govorima(ref, words, rub=0.3):
    """Pravi WER (Levenshtein) zbrojen po govorima reference: riječ transkripta pripada govoru u koji pada njezina
    sredina (± `rub` s). Točniji od difflibova za cijelu snimku; None ako govori nemaju vremena."""
    gov = [g for g in ref.get("govori") or [] if "s" in g and "e" in g]
    if not gov:
        return None
    ukupno = gresaka = 0
    for g in gov:
        rw = [fold(x) for x in str(g.get("tekst") or "").split() if fold(x)]
        hw = [fold(w["w"]) for w in words if g["s"] - rub <= (w["s"] + w["e"]) / 2 <= g["e"] + rub and fold(w["w"])]
        ukupno += len(rw)
        gresaka += udaljenost(rw, hw)
    return round(gresaka / max(ukupno, 1), 3)


def _ref_tekst(rr, a, b, n=6):
    return " ".join(x.get("t") or x["w"] for x in rr[a:min(b, a + n - 1) + 1])


def parovi(tisina, buka, T, B):
    """Prijedlozi tišine i buke spareni po rasponu reference (najveće preklapanje) → [{status, …}].
    status: isti (obje granice ≤ POMAK_ISTI riječi), pomaknut, nestao (samo u tišini), novi (samo u buci)."""
    def raspon(r):
        return tuple(r["ref"]) if r.get("ref") else None
    tt = [r for r in tisina["isjecci"] if raspon(r)]
    bb = [r for r in buka["isjecci"] if raspon(r)]
    upareni, out = set(), []
    for t in tt:
        a, b = raspon(t)
        najbolji, prek = None, 0
        for k, x in enumerate(bb):
            if k in upareni:
                continue
            c, d = raspon(x)
            o = min(b, d) - max(a, c) + 1
            if o > prek:
                najbolji, prek = k, o
        z = {"tisina": t["id"], "ref_tisina": [a, b], "tekst": _ref_tekst(T["rr"], a, b),
             "objavljivo_tisina": t["objavljivo"], "pogreske_tisina": t["pogreske"], "wer_tisina": t.get("wer")}
        if najbolji is None:
            z.update({"status": "nestao", "razlozi": [], "buka": None})
            out.append(z)
            continue
        upareni.add(najbolji)
        x = bb[najbolji]
        c, d = raspon(x)
        razlozi = []
        for jt, jb in ((a, c), (b + 1, d + 1)):
            if abs(jt - jb) > POMAK_ISTI:
                r = _na_granici(jt, T, B) or _na_granici(jb, T, B) or "odabir"
                razlozi.append(r)
        z.update({"buka": x["id"], "ref_buka": [c, d], "pomak": [c - a, d - b],
                  "status": "isti" if not razlozi else "pomaknut", "razlozi": razlozi,
                  "objavljivo_buka": x["objavljivo"], "pogreske_buka": x["pogreske"], "wer_buka": x.get("wer")})
        out.append(z)
    for k, x in enumerate(bb):
        if k not in upareni:
            c, d = raspon(x)
            out.append({"status": "novi", "tisina": None, "buka": x["id"], "ref_buka": [c, d],
                        "tekst": _ref_tekst(B["rr"], c, d), "objavljivo_buka": x["objavljivo"],
                        "pogreske_buka": x["pogreske"], "wer_buka": x.get("wer"), "razlozi": []})
    return out


def _rad_tisine(izvor, ime, tmp):
    """Rad tišine: mapa rada ili paket (.json.gz; uzme se rad istog imena kao buka bez „_buka…", inače jedini)."""
    izvor = Path(izvor)
    if izvor.is_dir():
        return izvor
    radovi = uvoz(izvor, tmp)
    osnova = re.sub(r"_buka[-\d.,]*$", "", ime)
    for r in radovi:
        if r.name == osnova:
            return r
    if len(radovi) == 1:
        return radovi[0]
    raise SystemExit(f"GREŠKA: u {izvor} nema rada „{osnova}” ({', '.join(r.name for r in radovi)})")


def usporedi(rad_buka, tisina, broj=10, ispis=print):
    """Ista snimka u buci auta prema tišini (M23.1): pravila bez tema i s temama iz reference, poravnanje i WER,
    prijedlozi spareni po referenci (isti / pomaknut / nestao / novi) i zašto. Radovi se ne mijenjaju."""
    import tempfile
    rad_buka = Path(rad_buka)
    with tempfile.TemporaryDirectory() as tmp:
        rad_t = _rad_tisine(tisina, rad_buka.name, Path(tmp))
        T, B = _ucitaj_rad(rad_t), _ucitaj_rad(rad_buka)
        idt = [g.get("id") for g in T["ref"].get("govori") or []]
        idb = [g.get("id") for g in B["ref"].get("govori") or []]
        if idt != idb or [x["w"] for x in T["rr"]] != [x["w"] for x in B["rr"]]:
            raise SystemExit(f"GREŠKA: {rad_t.name} i {rad_buka.name} nisu ista snimka (govori / tekst reference)")
        teme = teme_iz_reference(T["ref"])
        out = {"buka": B["ref"].get("buka") or {}, "ime_buka": rad_buka.name, "ime_tisina": rad_t.name,
               "motor_buka": ((json.loads((rad_buka / "projekt" / "transcript.json").read_text(encoding="utf-8"))
                               .get("obrada") or {}).get("motor")),
               "varijante": {}}
        for var, tm in (("bez_tema", None), ("s_temama", teme)):
            zt = predlozi_na_kopiji(rad_t, tm, None, broj)
            zb = predlozi_na_kopiji(rad_buka, tm, None, broj)
            pp = parovi(zt, zb, T, B)
            out["varijante"][var] = {"tisina": zt, "buka": zb, "parovi": pp}
        z0 = out["varijante"]["bez_tema"]
        for k, X, z in (("tisina_rijeci", T, z0["tisina"]), ("buka_rijeci", B, z0["buka"])):
            out[k] = {"poravnato": z["poravnato_rijeci"], "wer": z["wer_rijeci"],
                      "pokriveno_reference": z["pokriveno_reference"],
                      "wer_po_govorima": wer_po_govorima(X["ref"], X["words"]), "tocke": tocke(X)}
    for var, v in out["varijante"].items():
        st = {k: sum(p["status"] == k for p in v["parovi"]) for k in ("isti", "pomaknut", "nestao", "novi")}
        v["statusi"] = st
        v["razlozi"] = {k: sum(k in p["razlozi"] for p in v["parovi"]) for k, _ in RAZLOZI}
        ispis(f"{var}: tišina {v['tisina']['objavljivo']} / {v['tisina']['isjecaka']}, buka "
              f"{v['buka']['objavljivo']} / {v['buka']['isjecaka']} po pravilima; isti {st['isti']}, pomaknut "
              f"{st['pomaknut']}, nestao {st['nestao']}, novi {st['novi']}", flush=True)
    return out


def _medijan(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _pc(x):
    return "—" if x is None else f"{100 * x:.0f} %"


def _pc1(x):
    return "—" if x is None else f"{100 * x:.1f} %".replace(".", ",")


def tablica_usporedbe(u):
    b = u.get("buka") or {}
    snr = b.get("snr_govorni_pojas_db", b.get("snr_db"))
    naslov = f"buka {snr:g} dB" if isinstance(snr, (int, float)) else "buka"
    V = u["varijante"]
    L = [f"## Isječci u buci auta prema tišini (M23.1): {u['ime_buka']} prema {u['ime_tisina']}", "",
         f"Buka: {b.get('izvor_buke') or '?'}, SNR u govornom pojasu {snr} dB; motor {u.get('motor_buka') or '?'}. "
         "Teme iz reference = granice govora (kao Claude u koraku 1).", "",
         f"| | tišina | {naslov} |", "|---|---|---|",
         f"| riječi transkripta poravnate s referencom | {_pc(u['tisina_rijeci']['poravnato'])} | "
         f"{_pc(u['buka_rijeci']['poravnato'])} |",
         f"| riječi reference pokrivene | {_pc(u['tisina_rijeci']['pokriveno_reference'])} | "
         f"{_pc(u['buka_rijeci']['pokriveno_reference'])} |",
         f"| WER po govorima (Levenshtein) | {_pc1(u['tisina_rijeci'].get('wer_po_govorima'))} | "
         f"{_pc1(u['buka_rijeci'].get('wer_po_govorima'))} |",
         f"| WER cijele snimke (difflib, gornja granica) | {_pc(u['tisina_rijeci']['wer'])} | "
         f"{_pc(u['buka_rijeci']['wer'])} |"]
    tt, tb = u["tisina_rijeci"].get("tocke"), u["buka_rijeci"].get("tocke")
    if tt and tb:
        L += [f"| kraj rečenice: točnih / lažnih (usred rečenice) / propuštenih | {tt['tocnih']} / {tt['laznih']} / "
              f"{tt['propustenih']} | {tb['tocnih']} / {tb['laznih']} / {tb['propustenih']} |"]
    for var, opis in (("bez_tema", "bez tema"), ("s_temama", "s temama iz reference")):
        v = V[var]
        L.append(f"| WER unutar prijedloga, medijan ({opis}) | "
                 f"{_pc(_medijan(r.get('wer') for r in v['tisina']['isjecci']))} | "
                 f"{_pc(_medijan(r.get('wer') for r in v['buka']['isjecci']))} |")
    for var, opis in (("bez_tema", "bez tema"), ("s_temama", "s temama iz reference")):
        v = V[var]
        L.append(f"| **objavljivo po pravilima, {opis}** | {v['tisina']['objavljivo']} / {v['tisina']['isjecaka']} | "
                 f"**{v['buka']['objavljivo']} / {v['buka']['isjecaka']}** |")
    L += ["", "| zašto ne bi objavio bez izmjena | tišina bez tema | buka bez tema | tišina s temama | buka s temama |",
          "|---|---|---|---|---|"]
    for k, opis in PRAVILA:
        L.append(f"| {opis} | {V['bez_tema']['tisina']['po_pravilu'][k]} | {V['bez_tema']['buka']['po_pravilu'][k]} | "
                 f"{V['s_temama']['tisina']['po_pravilu'][k]} | {V['s_temama']['buka']['po_pravilu'][k]} |")
    for var, opis in (("bez_tema", "bez tema"), ("s_temama", "s temama iz reference")):
        v = V[var]
        st, rz = v["statusi"], v["razlozi"]
        L += ["", f"### Prijedlozi {opis}: isti {st['isti']}, pomaknut {st['pomaknut']}, nestao {st['nestao']}, "
                  f"novi {st['novi']}", "",
              "Razlozi pomaka (po granici): " + ", ".join(f"{o} {rz[k]}" for k, o in RAZLOZI), "",
              "| tišina | buka | status | pomak (riječi: početak, kraj) | zašto | WER u buci | pravila tišina → buka | "
              "početak (referenca) |", "|---|---|---|---|---|---|---|---|"]
        for p in v["parovi"]:
            pom = f"{p['pomak'][0]:+d}, {p['pomak'][1]:+d}" if p.get("pomak") else "—"
            zasto = ", ".join(dict(RAZLOZI)[r] for r in p["razlozi"]) or "—"
            pt = ("✅" if p.get("objavljivo_tisina") else ", ".join(p.get("pogreske_tisina") or [])) \
                if p.get("tisina") else "—"
            pb = ("✅" if p.get("objavljivo_buka") else ", ".join(p.get("pogreske_buka") or [])) \
                if p.get("buka") else "—"
            L.append(f"| {p.get('tisina') or '—'} | {p.get('buka') or '—'} | {p['status']} | {pom} | {zasto} | "
                     f"{_pc(p.get('wer_buka'))} | {pt} → {pb} | „{p['tekst']} …“ |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("mjeri")
    p.add_argument("govor")
    p.add_argument("rad")
    p.add_argument("--motor", default="auto")
    p.add_argument("--broj", type=int, default=10)
    p = sub.add_parser("predlozi")
    p.add_argument("rad", nargs="+")
    p.add_argument("--broj", type=int, default=10)
    p = sub.add_parser("ocijeni")
    p.add_argument("rad", nargs="+")
    p = sub.add_parser("tablica")
    p.add_argument("rad", nargs="+")
    p.add_argument("--json")
    p = sub.add_parser("izvoz")
    p.add_argument("rad", nargs="+")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("uvoz")
    p.add_argument("paket")
    p.add_argument("rad")
    p = sub.add_parser("referenca")
    p.add_argument("govor")
    p = sub.add_parser("agent")
    p.add_argument("rad")
    p.add_argument("mapa")
    p = sub.add_parser("spremi")
    p.add_argument("mapa")
    p.add_argument("--ime", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--izlaz")
    p = sub.add_parser("ukus")
    p.add_argument("rad")
    p.add_argument("ocjene", nargs="+")
    p.add_argument("--json")
    p = sub.add_parser("usporedi", help="M23.1: ista snimka u buci auta prema tišini")
    p.add_argument("rad")
    p.add_argument("tisina", help="rad tišine ili paket (.json.gz)")
    p.add_argument("--broj", type=int, default=10)
    p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "referenca":
        ref = json.loads((Path(a.govor) / "referenca.json").read_text(encoding="utf-8"))
        print("\n".join(pregled_reference(ref)[0]))
    elif a.cmd == "agent":
        print(agent(a.rad, a.mapa) / "ZADATAK.md")
    elif a.cmd == "spremi":
        print(spremi_agenta(a.mapa, a.ime, a.model, a.izlaz))
    elif a.cmd == "ukus":
        zapisi = ukus(a.rad, a.ocjene)
        print()
        print(tablica_ukusa(zapisi))
        if a.json:
            Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "usporedi":
        u = usporedi(a.rad, a.tisina, a.broj)
        print()
        print(tablica_usporedbe(u))
        if a.json:
            Path(a.json).write_text(json.dumps(u, ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "mjeri":
        mjeri(a.govor, a.rad, a.motor, a.broj)
    elif a.cmd == "predlozi":
        for r in a.rad:
            predlozi(r, a.broj)
            ocijeni_rad(r)
    elif a.cmd == "ocijeni":
        for r in a.rad:
            ocijeni_rad(r)
    elif a.cmd == "tablica":
        zapisi = [json.loads((Path(r) / "isjecci_mjerenje.json").read_text(encoding="utf-8")) for r in a.rad
                  if (Path(r) / "isjecci_mjerenje.json").exists()]
        zapisi = [z for z in zapisi if "isjecci" in z]
        print(tablica(zapisi))
        if a.json:
            Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "izvoz":
        izvoz(a.rad, a.izlaz)
    elif a.cmd == "uvoz":
        for r in uvoz(a.paket, a.rad):
            print(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
