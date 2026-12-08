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
OBRACANJE = re.compile(r"^(gospod|gospoj|predsjed|povjeren|kolege|kolegic|kolega|postovan|cijenjen|dame|hvala|"
                       r"lijepa|lijepo|puno|velika|zastupni|ministr|vijecnic|potpredsjed|predstavni|uvazen|dragi|"
                       r"drage|g$|i$|te$)")
DRUKCIJE = 2            # toliko riječi reference na rubu smije biti rečeno drukčije (EU / Europska unija)
TUDJE_RIJECI = 3        # toliko riječi zaredom na rubu isječka kojih nema u govoru (predsjedavajući, prevoditelj)
PRAVILA = (("pocetak", "počinje usred rečenice"), ("veznik", "počinje veznikom"),
           ("obracanje", "počinje obraćanjem („Gospodine predsjedniče,“)"),
           ("kraj", "završava prije kraja rečenice"), ("teme", "preko dva govora (tema)"),
           ("tudje", "na rubu tuđe riječi (predsjedavajući)"),
           ("trajanje", "izvan 20–60 s"), ("stanka", "stanka > 1,5 s unutra"), ("preklop", "preklapa se s drugim"))


# --- referenca ----------------------------------------------------------------------------------------------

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
            out.append({"w": fold(x), "govor": r["govor"], "rec": ri, "poc": k == 0 or (obr > 0 and k == obr),
                        "kraj": k == len(sirove) - 1, "poc_govora": k == 0 and r["govor"] != prosli_govor,
                        "obracanje": k < obr})
        obr = max(0, obr - len(sirove))
        if sirove:
            prosli_govor = r["govor"]
    return out


def poravnaj(words, rr):
    """Indeks riječi reference za svaku riječ transkripta (None = nije poravnata)."""
    hyp = [fold(w["w"]) for w in words]
    m = difflib.SequenceMatcher(None, hyp, [x["w"] for x in rr], autojunk=False)
    mapa = [None] * len(words)
    for op, i1, i2, j1, j2 in m.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                mapa[i1 + k] = j1 + k
    return mapa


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
        if A.get("obracanje"):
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
    mapa = poravnaj(words, rr)
    govor = [c for c in isjecci if c.get("vrsta") != "pjesma"]
    rez = [ocijeni_isjecak(c, words, mapa, rr, govor) for c in govor]
    n = len(rez)
    ok = sum(r["objavljivo"] for r in rez)
    po = {k: sum(k in r["pogreske"] for r in rez) for k, _ in PRAVILA}
    pokriveno = sum(m is not None for m in mapa) / max(len(mapa), 1)
    gov = ref.get("govori") or []
    return {"isjecaka": n, "objavljivo": ok, "na_10": round(10 * ok / n, 1) if n else 0.0,
            "prolazi": n > 0 and 10 * ok / n >= CILJ, "po_pravilu": po,
            "poravnato_rijeci": round(pokriveno, 3),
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
             "words": [[w["w"], w["s"], w["e"], w.get("p", 1.0)] for w in tr.get("words") or []]}
        an = r / "projekt" / "analiza.json"
        if an.exists():
            a = json.loads(an.read_text(encoding="utf-8"))
            d["analiza"] = {k: a[k] for k in ("trajanje", "odsjecci", "tisine", "glasnoca") if k in a}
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
        words = [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in d["words"]]
        (r / "projekt" / "transcript.json").write_text(
            json.dumps({"language": d.get("language"), "words": words, "obrada": d.get("obrada") or {}},
                       ensure_ascii=False), encoding="utf-8")
        if d.get("analiza"):
            (r / "projekt" / "analiza.json").write_text(json.dumps(d["analiza"], ensure_ascii=False), encoding="utf-8")
        out.append(r)
    return out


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
    a = ap.parse_args(argv)
    if a.cmd == "mjeri":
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
