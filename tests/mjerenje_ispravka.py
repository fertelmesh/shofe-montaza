"""M11.1a: koliko pogrešnih riječi ostane u TITLU reela nakon Claudeova ispravka (SKILL.md korak 7).

SPEC modul 4: „na testnom reelu Marko ispravlja najviše 2 riječi". U titlu reela je `tekst` zadržanih odsječaka
iz edit.json (whisper turbo → plan.py), a prije rendera ga Claude ispravlja prema koraku 7 u SKILL.md („Fix
misheard words in `tekst` …"). Ovo mjeri oba stanja prema referenci (rečenice koje su stvarno izgovorene i
zadržane — FLEURS hr iz `pokusaji.yml`), bez whispera i bez Claudea u CI-ju:

  python tests/mjerenje_ispravka.py pripremi RAD [RAD ...] --izlaz skup.json
      RAD = mapa iz `mjerenje_pokusaja.py uvoz` + `plan` (projekt/edit.json, projekt/transcript.txt,
      referenca.json). U skup.json idu zadržani odsječci (što ide u titl), transcript.txt (što Claude vidi)
      i referenca. Reference Claude koji ispravlja NE smije vidjeti.
  python tests/mjerenje_ispravka.py zadatak skup.json --izlaz zadatak.md
      tekst za Claudea koji ispravlja: korak 7 iz SKILL.md doslovno + transcript.txt svakog reela, bez reference
  python tests/mjerenje_ispravka.py drugo skup.json --ispravci prvi.json --izlaz zadatak2.md
      M11.1i: zadatak za DRUGO čitanje — korak 7 + gotove rečenice titla nakon prvog prolaza (`titlovi.recenice`,
      kao `titlovi.py --recenice`), bez transcript.txt; ocjena: --ispravci NAZIV=prvi.json+drugo.json
  python tests/mjerenje_ispravka.py ocijeni skup.json [--ispravci NAZIV=ispravci.json ...] [--json DAT]
      ispravci.json = {reel: {id odsječka: ispravljeni tekst}} (samo promijenjeni). Tablica: pogrešnih riječi
      po reelu i po minuti prije / poslije, vrste pogrešaka, koje je promjene Claude napravio (popravio /
      pokvario / bez učinka) i greške oblika koje WER ne vidi („10 .000", „SAD -a", razmak prije točke).

Pogrešne riječi = Levenshtein na razini riječi (mala slova, bez interpunkcije — kao WER u ostalim mjerenjima):
toliko bi riječi Marko morao ispraviti, dodati ili maknuti. Granica: FLEURS čitači ponekad pročitaju drukčije
od teksta (to se broji kao pogreška, iako je titl vjeran govoru), pa je ovo gornja granica.

M11.1d — dno mjerenja (odjeljak „Dno mjerenja" u tablici):
  * „bez jednakovrijednih zapisa": `jednakovrijedno` svede referencu i titl na isti zapis (13 = trinaest,
    trećem = 3., 24½ = 24,5 = 24 i pol, 22:00 = 22, km/h = kilometara na sat, sv. = svetog, itd. = i tako dalje,
    tsunami = cunami, Schengen = Šengen, Hong Kong = Hongkong, poznati tipfeleri u FLEURS tekstu) — to Marko ne
    bi ispravljao;
  * drugi čitač (`citac`): `pripremi` iz referenca.json uzme pokušaje koje je pročitao DRUGI čitač iste rečenice
    (`druga_citanja`: što je whisper tamo zapisao). Pogreška koju whisper na drugom glasu ima JEDNAKO („drugi
    isto") vjerojatno je do teksta/čitača, ne do whispera ni Claudea; „drugi kao tekst" je samo ova snimka;
    „nema" = rečenica nema drugog čitanja (ili lažni početak ne stiže do tog mjesta).

M11.1g — svi čitači (`sva_citanja` iz `mjerenje_citaca.py`, CI `citaci.yml`): whisper na SVAKOM FLEURS čitanju
zadržane rečenice zasebno → `citaci` (svi / neki drugi isto, drugi kao tekst, treće, nema), `ista_snimka`
(glavno čitanje bez pokušaja ispred) i `odstupanja_teksta` (svi čitači jednako drukčije od teksta — na skupu #143
gotovo uvijek sustavna whisperova pogreška, ne tekst). Očite pogreške teksta na razini fraze: `_ISPRAVCI_TEKSTA`.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_transkripcije as mt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "shofe-montaza" / "SKILL.md"
CILJ = 2  # SPEC modul 4: najviše 2 ispravka po reelu

# greške oblika koje normalizirani WER ne vidi, a u titlu se vide
OBLIK = (
    ("razmak u broju", re.compile(r"\d \.\d|\d \,\d")),
    ("razmak pred nastavkom", re.compile(r"\w -\w")),
    ("razmak pred interpunkcijom", re.compile(r"\w [.,!?;:](?!\d)")),
    ("malo slovo iza točke", lambda t: _malo_iza_tocke(t)),
)


def _malo_iza_tocke(tekst):
    """„jedu. jedu", „kora. nakon" — kraj rečenice pa malo slovo. M11.1f: redni broj („1940. sklopili"),
    kratica („itd. osumničenih") i tri točke nisu pogreška."""
    from common import je_kraj_recenice
    tok = tekst.split()
    return sum(1 for a, b in zip(tok, tok[1:]) if je_kraj_recenice(a) and b[:1].isalpha() and b[:1].islower())


# --- priprema ---------------------------------------------------------------------------------------------

def _kept(edit):
    return [s for s in sorted(edit["odsjecci"], key=lambda s: s["od"]) if s.get("zadrzi", True)]


def pripremi_reel(rad):
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    edit = json.loads((rad / "projekt" / "edit.json").read_text(encoding="utf-8"))
    txt = (rad / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    rec = ref["recenice"]
    titl = _titl(rad / "projekt", edit)
    return {
        **({"titl": titl} if titl is not None else {}),
        "minuta": round(sum(r["e"] - r["s"] for r in rec) / 60, 2),
        "referenca": " ".join(r["t"] for r in rec),
        "recenice": [r["t"] for r in rec],
        "druga_citanja": druga_citanja(rad / "projekt", ref),
        "odsjecci": [{"id": s["id"], "od": s["od"], "do": s["do"], "tekst": s["tekst"]} for s in _kept(edit)],
        "transcript_txt": txt,
        "izvor": ref.get("izvor"),
    }


def druga_citanja(proj, ref):
    """M11.1d: što je whisper zapisao u pokušajima koje je pročitao DRUGI čitač iste rečenice (make_pokusaji.py:
    pokušaj je drugo čitanje kad FLEURS ga ima). → [{recenica: indeks zadržane rečenice, tekst, udio}]. Pokušaj
    iz iste snimke se preskače (isti glas — ne govori ništa o čitaču)."""
    t = proj / "transcript.json"
    if not t.exists():
        return []
    words = json.loads(t.read_text(encoding="utf-8")).get("words") or []
    uzimanja = ref.get("uzimanja") or []
    zadrzane = [u for u in uzimanja if u["uloga"] == "zadrzi"]
    indeks = {u["misao"]: k for k, u in enumerate(zadrzane)}
    out = []
    for u in uzimanja:
        if u["uloga"] != "pokusaj" or u.get("isto_citanje") or u["misao"] not in indeks:
            continue
        tekst = " ".join(w["w"] for w in words if (w["s"] + w["e"]) / 2 >= u["s"] and (w["s"] + w["e"]) / 2 < u["e"])
        out.append({"recenica": indeks[u["misao"]], "tekst": tekst, "udio": u.get("udio", 1.0)})
    return out


def _titl(proj, edit):
    """M11.1f: tekst titla točno kako ga render složi (render.build_cuts + out_words: izrezani dijelovi, veliko
    slovo iza reza) — ne samo spojeni `tekst` odsječaka. None ako nema transcript.json."""
    t = proj / "transcript.json"
    if not t.exists():
        return None
    import render
    words = json.loads(t.read_text(encoding="utf-8")).get("words") or []
    if not words:
        return None
    cuts, kept, _ = render.build_cuts(words, edit, {}, 30, words[-1]["e"] + 1.0)
    return " ".join(w["t"] for w in render.out_words(words, kept, cuts, set()))


def pripremi(radovi):
    return {Path(r).name: pripremi_reel(r) for r in radovi}


def korak7(skill=None):
    """Upute za ispravak titla iz SKILL.md (redak „Fix misheard words …" i njegove podtočke, M11.1b) —
    doslovno, kao kod Marka. Vraća retke bez zajedničkog uvlačenja (podtočke ostaju uvučene)."""
    lines = (skill or SKILL).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if "Fix misheard words" in line:
            uvuceno = len(line) - len(line.lstrip())
            out = [line.strip()]
            for nxt in lines[i + 1:]:
                if not nxt.strip() or len(nxt) - len(nxt.lstrip()) <= uvuceno:
                    break
                out.append(nxt[uvuceno:].rstrip())
            return "\n".join(out)
    raise SystemExit("SKILL.md: nema koraka „Fix misheard words“")


def zadatak(skup, upute=None):
    """`upute` = tekst koraka 7 umjesto onog iz SKILL.md (M17.3d2: inačica s oznakom drugog motora)."""
    dijelovi = [
        "Ti si Claude u Shofeu (montaža reelova na hrvatskom). Whisper je transkribirao reel, plan.py je složio",
        "edit.json. Prije rendera radiš korak iz SKILL.md:",
        "",
        *("> " + l for l in (upute or korak7()).splitlines()),
        "",
        "Redci s „X“ na početku su izbačeni (ponovljeni pokušaji) i NE idu u titl — njih ne ispravljaj.",
        "Vrati samo JSON: {\"<reel>\": {\"<id odsječka>\": \"<ispravljeni tekst>\"}} — samo odsječke koje mijenjaš.",
        "",
    ]
    for ime, r in skup.items():
        dijelovi += [f"## {ime}", "", "```", r["transcript_txt"].rstrip(), "```", ""]
    return "\n".join(dijelovi)


DRUGO_CITANJE = "Read it again as the viewer will"


def drugo_citanje(skup, ispravci):
    """M11.1i: zadatak za DRUGO čitanje — Claude dobije samo gotove rečenice titla nakon prvog ispravka
    (`titlovi.recenice`, isto što ispiše `titlovi.py --recenice`), bez transcript.txt, i radi zadnju podtočku
    koraka 7. `ispravci` = prvi prolaz {reel: {id: tekst}}."""
    import titlovi
    upute = korak7()
    if DRUGO_CITANJE not in upute:
        raise SystemExit("SKILL.md korak 7: nema podtočke „Read it again as the viewer will“")
    dijelovi = [
        "Ti si Claude u Shofeu (montaža reelova na hrvatskom). Whisper je transkribirao reel, a ti si već ispravio",
        "riječi u `tekst` odsječaka prema koraku 7 iz SKILL.md (upute ispod). Sad radiš ZADNJU podtočku koraka 7,",
        f"„{DRUGO_CITANJE}“: ispod je ispis `titlovi.py shofe_projekt --recenice` za svaki reel.",
        "",
        *("> " + l for l in upute.splitlines()),
        "",
        "Vrati samo JSON: {\"<reel>\": {\"<id odsječka>\": \"<cijeli novi tekst tog odsječka>\"}} — samo odsječke",
        "koje mijenjaš (tekst odsječka je dio retka od njegove oznake #N do sljedeće oznake, bez same oznake).",
        "",
    ]
    for ime, r in skup.items():
        isp = {str(k): v for k, v in (ispravci.get(ime) or {}).items()}
        segs = [{"id": s["id"], "tekst": isp.get(str(s["id"]), s["tekst"])} for s in r["odsjecci"]]
        dijelovi += [f"## {ime}", "", "```", *titlovi.recenice(segs), "```", ""]
    return "\n".join(dijelovi)


def spoji_ispravke(prvi, drugi):
    """Prvi prolaz + drugo čitanje → jedan {reel: {id: tekst}} (drugo čitanje pregazi prvi za isti odsječak)."""
    out = {ime: {str(k): v for k, v in isp.items()} for ime, isp in (prvi or {}).items()}
    for ime, isp in (drugi or {}).items():
        out.setdefault(ime, {}).update({str(k): v for k, v in isp.items()})
    return out


# --- ocjena -----------------------------------------------------------------------------------------------

def _tekst(r, ispravci=None):
    isp = {str(k): v for k, v in (ispravci or {}).items()}
    return " ".join(isp.get(str(s["id"]), s["tekst"]) for s in r["odsjecci"])


# M11.1h: pravopisna pogreška = whisper je čuo dobro, ali napisao po zvuku (ije/je, dž/đ, lj/nj bez j,
# jednačenje po zvučnosti, strano ime po izgovoru). Obje riječi se svedu na „izgovor" i usporede.
_STRANO = (("sch", "š"), ("sh", "š"), ("ch", "č"), ("th", "t"), ("ph", "f"), ("ck", "k"), ("ee", "i"),
           ("oo", "u"), ("w", "v"), ("y", "j"), ("x", "ks"), ("q", "k"))
_ZVUCNI = str.maketrans({"b": "p", "d": "t", "g": "k", "z": "s", "ž": "š", "đ": "ć"})


def izgovor(rijec):
    """Približan izgovor riječi za usporedbu zapisa (ne za WER): „kandže" = „kanđe", „stražnjim" = „stražnim",
    „dvjema" = „dvijema", „dolasku" = „dolazku", „Victoria" = „Viktorija", „Apia" = „Apija"."""
    w = rijec.lower()
    for a, b in _STRANO:
        w = w.replace(a, b)
    w = re.sub(r"c(?=[aoulrtk])", "k", w)  # strano c ispred a/o/u/suglasnika („Victoria")
    w = w.replace("dž", "đ").replace("ije", "je").replace("lj", "l").replace("nj", "n")
    w = re.sub(r"ij(?=[aou])", "i", w)  # „Apija" = „Apia"
    # jednačenje po zvučnosti samo ispred suglasnika („dolazku" = „dolasku"); „obratu" ≠ „obradu" (krivo čuto)
    w = re.sub(r"[bdgzžđ](?=[^aeiou])", lambda m: m.group().translate(_ZVUCNI), w)
    w = w.translate(mt._KVACICE)
    return re.sub(r"(.)\1+", r"\1", w)


def je_pravopis(x, y):
    """Ista riječ različito napisana (ne samo kvačice): pravopisna pogreška ili strano ime po izgovoru."""
    return x != y and x.translate(mt._KVACICE) != y.translate(mt._KVACICE) and izgovor(x) == izgovor(y)


def vrste(ref, hyp):
    """Pogreške po vrsti iz poravnanja riječi (difflib): kvačice, pravopis (isti izgovor, M11.1h),
    spojeno/rastavljeno, broj, zamjena, ispušteno, višak. Zbroj ≈ Levenshtein (difflib nije uvijek najkraći put)."""
    r, h = mt.normaliziraj(ref), mt.normaliziraj(hyp)
    out = {"kvacice": 0, "pravopis": 0, "spojeno_rastavljeno": 0, "broj": 0, "zamjena": 0, "ispusteno": 0,
           "visak": 0}
    primjeri = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ra, hb = r[a1:a2], h[b1:b2]
        if op == "delete":
            out["ispusteno"] += len(ra)
        elif op == "insert":
            out["visak"] += len(hb)
        elif "".join(ra) == "".join(hb):
            out["spojeno_rastavljeno"] += max(len(ra), len(hb))
        else:
            for x, y in zip(ra, hb):
                if any(c.isdigit() for c in x + y):
                    out["broj"] += 1
                elif x.translate(mt._KVACICE) == y.translate(mt._KVACICE):
                    out["kvacice"] += 1
                elif je_pravopis(x, y):
                    out["pravopis"] += 1
                else:
                    out["zamjena"] += 1
            out["ispusteno"] += max(0, len(ra) - len(hb))
            out["visak"] += max(0, len(hb) - len(ra))
        primjeri.append(f"{' '.join(ra) or '∅'} → {' '.join(hb) or '∅'}")
    return out, primjeri


def oblik(tekst):
    return {ime: rx(tekst) if callable(rx) else len(rx.findall(tekst)) for ime, rx in OBLIK}


# --- M11.1d: jednakovrijedni zapisi -------------------------------------------------------------------------
# Titl koji kaže „13" umjesto „trinaest", „tsunami" umjesto „cunami" ili „svetog" umjesto „sv." vjeran je
# govoru i Marko ga ne bi ispravljao — to nije pogreška. Obje strane (referenca i titl) se svedu na isti zapis.
# Namjerno NE: kvačice, padeži, strana imena po izgovoru („Viktorija" za Victoria — SKILL.md traži izvorno),
# „jedan/drugi" (i „jedni druge" ≠ „jedne druge"), „i ako"/„iako".

_JEDINICE = {
    "nula": 0, "dva": 2, "dvije": 2, "dvaju": 2, "dviju": 2, "dvama": 2, "dvjema": 2, "dvijema": 2, "dvoje": 2,
    "tri": 3, "triju": 3, "trima": 3, "troje": 3, "četiri": 4, "četiriju": 4, "četirima": 4, "četvero": 4,
    "pet": 5, "šest": 6, "sedam": 7, "osam": 8, "devet": 9, "deset": 10, "jedanaest": 11, "dvanaest": 12,
    "trinaest": 13, "četrnaest": 14, "petnaest": 15, "šesnaest": 16, "sedamnaest": 17, "osamnaest": 18,
    "devetnaest": 19,
}
_DESETICE = {"dvadeset": 20, "trideset": 30, "četrdeset": 40, "pedeset": 50, "šezdeset": 60, "sedamdeset": 70,
             "osamdeset": 80, "devedeset": 90}
_STOTICE = {"sto": 100, "stotinu": 100, "dvjesto": 200, "dvjesta": 200, "tristo": 300, "trista": 300,
            "četiristo": 400, "petsto": 500, "šeststo": 600, "sedamsto": 700, "osamsto": 800, "devetsto": 900}
_PUTA = {**dict.fromkeys(["tisuća", "tisuće", "tisuću", "tisuci", "tisućama"], 1000),
         **dict.fromkeys(["milijun", "milijuna", "milijuni", "milijunima"], 10 ** 6),
         **dict.fromkeys(["milijarda", "milijarde", "milijardi", "milijardu"], 10 ** 9)}
_JEDAN = {"jedan", "jedna", "jedno", "jednu", "jednog", "jednoga", "jednom", "jednoj"}  # samo iza desetice
# redni brojevi: osnova + pridjevski nastavak („trećem stoljeću" = „3. stoljeću"); „drugi" namjerno ne
_REDNI = {"prv": 1, "treć": 3, "četvrt": 4, "pet": 5, "šest": 6, "sedm": 7, "osm": 8, "devet": 9, "deset": 10,
          **{k: v for k, v in _JEDINICE.items() if v > 10}, **_DESETICE, "stot": 100, "tisućit": 1000}
_NASTAVCI = ("i", "a", "o", "e", "og", "oga", "om", "ome", "omu", "oj", "u", "ih", "im", "ima",
             "eg", "ega", "em", "emu")
_KRATICE = {"itd": ["i", "tako", "dalje"], "tj": ["to", "jest"], "npr": ["na", "primjer"]}
_SVETI = {"sv", "sveti", "svetog", "svetoga", "svetom", "svetome", "svetu", "sveta", "svete", "svetoj", "svetih",
          "svetim"}
_KM = {"kilometar", "kilometra", "kilometara", "kilometre", "kilometrima", "kilometru"}
# poznate tipfelere u FLEURS tekstu (čitač je rekao ispravno, titl je ispravan)
_TIPFELERI_REFERENCE = {"spemni": "spremni"}
# M11.1g: očite pogreške FLEURS teksta na razini fraze (riječ sama nije pogrešna, „gotove" postoji). Samo kad je
# rečenica bez njih negramatična i whisper na svakom prijepisu čuje ispravno — svaka je provjerena ručno.
_ISPRAVCI_TEKSTA = ((re.compile(r"\bgotove sve su plaže\b"), "gotovo sve su plaže"),)
_VARIJANTE = (  # pravopisne inačice istog (Hrvatski jezični portal / Hrvatski pravopis IHJJ)
    (re.compile(r"^tsunam"), "cunam"),
    (re.compile(r"^schengen"), "šengen"),
    (re.compile(r"^bishkek"), "biškek"),
    # M17.3a: dvostruki oblici priloga (Hrvatski pravopis: „kad” i „kada”, „sad” i „sada” …) — zapisnik Sabora
    # piše duži, govornik često kaže kraći
    (re.compile(r"^(kad|sad|nikad|ikad|uvijek|katkad|ponekad|svagd)a$"), r"\1"),
)
# M17.3a: zapisnik Sabora piše kraticu, a govornik izgovori cijeli naziv (u bilo kojem padežu) → ista kratica
_KRATICE_FRAZE = (
    (re.compile(r"\brepubli(?:k[aeiu]|kom|ci) hrvatsk\w*"), "rh"),  # M17.3c: i „Republici Hrvatskoj”
    (re.compile(r"\beuropsk\w* unij\w*"), "eu"),
    (re.compile(r"\bporez\w* na dodan\w* vrijednost\w*"), "pdv"),
    (re.compile(r"\bhrvatsk\w* narodn\w* bank\w*"), "hnb"),
    (re.compile(r"\btakozvan\w*"), "tzv"),
    # M17.3c: padežni nastavak kratice („EU-a”, „PDV-om”, „RH-u”) = puni naziv u tom padežu
    (re.compile(r"\b(rh|eu|pdv|hnb)-(a|u|om|e|i)\b"), r"\1"),
    # M17.3c: približan broj „desetak” = „10-ak”, „osamdesetak” = „80-ak”, „stotinjak” = „100-injak”
    (re.compile(r"\b(\d+)-?(?:ak|injak)\b"), r"\1 ak"),
    (re.compile(r"\b(deset|petnaest|dvadeset|trideset|četrdeset|pedeset|šezdeset|sedamdeset|osamdeset|devedeset"
                r"|stotinj)ak(?:a|u|om)?\b"),
     lambda m: {"stotinj": "100"}.get(m.group(1), str({"deset": 10, "petnaest": 15, "dvadeset": 20, "trideset": 30,
                                                        "četrdeset": 40, "pedeset": 50, "šezdeset": 60,
                                                        "sedamdeset": 70, "osamdeset": 80, "devedeset": 90}
                                                       .get(m.group(1), m.group(1)))) + " ak"),
)


def _redni(tok):
    for osnova, v in _REDNI.items():
        if tok.startswith(osnova) and tok[len(osnova):] in _NASTAVCI:
            return v
    return None


def _broj_rijecima(tokeni, i):
    """Broj napisan riječima od tokeni[i] → (vrijednost, sljedeći indeks) ili None. „dvadeset i tri" = 23,
    „tisuću devetsto četrdesete" = 1940, „šesto" bez broja iza = 6. (redni)."""
    ukupno, cur, j, zadnje = 0, 0, i, None
    while j < len(tokeni):
        t = tokeni[j]
        nxt = tokeni[j + 1] if j + 1 < len(tokeni) else ""
        if t == "šesto" and not (nxt in _JEDINICE or nxt in _DESETICE or nxt in _PUTA):
            t = "šesti"  # „šesto" = redni (6.), osim ispred broja (600)
        if t in _STOTICE or t == "šesto":
            cur += _STOTICE.get(t, 600)
            zadnje = "sto"
        elif t in _DESETICE and zadnje in (None, "sto"):
            cur += _DESETICE[t]
            zadnje = "des"
        elif t in _JEDINICE and zadnje in (None, "sto", "des") and not (zadnje == "des" and _JEDINICE[t] >= 10):
            cur += _JEDINICE[t]
            zadnje = "jed"
        elif t in _JEDAN and (zadnje == "des" or (zadnje is None and not cur and nxt in _PUTA)):
            cur += 1        # M23.3: i „jedna tisuća devetsto” = 1900 (Parakeet tako piše broj)
            zadnje = "jed"
        elif t == "i" and zadnje == "des" and (nxt in _JEDAN or _JEDINICE.get(nxt, 99) < 10 or
                                                 (_redni(nxt) or 99) < 10):
            j += 1
            continue
        elif t in _PUTA and (cur or zadnje is None):
            ukupno += max(cur, 1) * _PUTA[t]
            cur, zadnje = 0, None
            j += 1
            if nxt in _JEDINICE or nxt in _DESETICE or nxt in _STOTICE or _redni(nxt):
                continue
            return ukupno, j
        elif _redni(t) is not None and not (zadnje == "jed") and not (zadnje == "des" and _redni(t) >= 10):
            return ukupno + cur + _redni(t), j + 1
        else:
            break
        j += 1
    if j == i:
        return None
    return ukupno + cur, j


def jednakovrijedno(tekst):
    """Riječi za usporedbu kao `mt.normaliziraj`, ali jednakovrijedni zapisi svedeni na isti: brojevi riječima
    → znamenke (i redni), „10.000" = „10000", „24,5" = „24½" = „24 i pol", „29¾" = „29 i tri četvrtine",
    „22:00" = „22", „23 sata" = „23 h", „10 – 60" = „10 do 60", „km/h" = „kilometara na sat", „%" = „posto", „itd." = „i tako dalje",
    „sv." = „svetog", „Hong Kong" = „Hongkong", „tsunami" = „cunami", „Schengen" = „Šengen"; M17.3a (Sabor):
    „kada" = „kad", „RH" = „Republike Hrvatske", „EU" = „Europska unija", „PDV", „HNB", „tzv." = „takozvani"."""
    import unicodedata
    t = unicodedata.normalize("NFC", tekst.lower())
    for rx, zamjena in _ISPRAVCI_TEKSTA:
        t = rx.sub(zamjena, t)
    for rx, zamjena in _KRATICE_FRAZE:
        t = rx.sub(zamjena, t)
    t = re.sub(r"(\d) (?:i )?([13])/4(?!\d)", lambda m: m.group(1) + ("¼" if m.group(2) == "1" else "¾"), t)  # M24.3
    t = re.sub(r"(?<![\d,.])0(\d)(?=[:.]\d\d\b)", r"\1", t)  # M24.3: „06:30" = „6:30"
    t = re.sub(r"(\d)\s?([¼½¾])", r"\1\2", t)
    t = re.sub(r"(?<!\d)([¼½¾])", r"0\1", t)
    t = t.replace("¼", ",25").replace("½", ",5").replace("¾", ",75")
    for _ in range(3):
        t = re.sub(r"(\d) ?\. ?(\d{3})(?!\d)", r"\1\2", t)  # 10.000 / 10 .000
        t = re.sub(r"(?<![\d,])(\d{1,3}) (\d{3})(?![\d,])", r"\1\2", t)  # 10 000
    t = re.sub(r"(\d) ?, ?(\d)", r"\1,\2", t)  # decimalni zarez (i whisperov „29 ,3")
    t = re.sub(r"\b(\d{1,2})[:.]00\b", r"\1", t)  # 22:00
    t = re.sub(r"(\d) ?[–—-] ?(\d)", r"\1 do \2", t)  # 10 – 60 minuta = 10 do 60
    t = re.sub(r"(\d) ?%", r"\1 posto", t)
    t = re.sub(r"\bkm ?/ ?h\b", "km na sat", t)
    tok = re.findall(r"\d+(?:,\d+)?|[^\W\d_]+", t)
    # riječi → zapis
    out = []
    for w in tok:
        w = _TIPFELERI_REFERENCE.get(w, w)
        for rx, zamjena in _VARIJANTE:
            w = rx.sub(zamjena, w)
        if w in _KRATICE:
            out.extend(_KRATICE[w])
        elif w in _SVETI:
            out.append("sv")
        elif w in _KM:
            out.append("km")
        else:
            out.append(w)
    # Hong Kong(a) → hongkong(a)
    tok, out = out, []
    for w in tok:
        if out and out[-1] == "hong" and w.startswith("kong"):
            out[-1] = "hong" + w
        else:
            out.append(w)
    # brojevi riječima
    tok, out, i = out, [], 0
    while i < len(tok):
        b = _broj_rijecima(tok, i)
        if b is None:
            out.append(tok[i])
            i += 1
        else:
            out.append(str(b[0]))
            i = b[1]
    # „N i pol", „N i 3 četvrtine", „N sata" / „N h"
    tok, out, i = out, [], 0
    while i < len(tok):
        w = tok[i]
        if w.isdigit() and tok[i + 1:i + 3] == ["i", "pol"]:
            out.append(w + ",5")
            i += 3
        elif w.isdigit() and len(tok) > i + 3 and tok[i + 1] == "i" and tok[i + 2] in ("1", "3") \
                and tok[i + 3].startswith("četvrtin"):
            out.append(w + (",25" if tok[i + 2] == "1" else ",75"))
            i += 4
        elif w in ("h", "sat", "sata", "sati") and out and out[-1][:1].isdigit():
            out.append("h")
            i += 1
        else:
            out.append(w)
            i += 1
    return out


# --- M11.1d: drugi čitač iste rečenice ----------------------------------------------------------------------

def _ref_po_recenicama(r):
    """[(token, indeks rečenice, indeks u rečenici)] — referenca po rečenicama (jednakovrijedni zapis)."""
    rec = r.get("recenice") or [r["referenca"]]
    return [(w, k, i) for k, t in enumerate(rec) for i, w in enumerate(jednakovrijedno(t))]


def _poravnaj(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def _sto_kaze_drugi(rec_tok, a1, a2, drugi_tok, udio=1.0):
    """Što je drugi čitač (whisperom) rekao na mjestu rec_tok[a1:a2] (a1 == a2: između a1-1 i a1).
    → („nema" | lista tokena). „nema" = pokušaj nije stigao do tog mjesta (lažni početak)."""
    ops = _poravnaj(rec_tok, drugi_tok)
    if udio < 0.999:  # lažni početak: samo do zadnjeg dijela koji se poklapa s tekstom
        pokriveno = max((op[2] for op in ops if op[0] == "equal"), default=0)
        if a2 > pokriveno or (a1 == a2 and a1 >= pokriveno):
            return "nema"
    out = []
    for op, i1, i2, j1, j2 in ops:
        if a1 == a2:
            if op in ("insert", "replace") and i1 <= a1 <= i2 and (op == "insert" or i1 == a1 == i2):
                out.extend(drugi_tok[j1:j2])
            continue
        if i2 <= a1 or i1 >= a2:
            continue
        if op == "equal":
            out.extend(drugi_tok[j1 + max(a1, i1) - i1:j1 + min(a2, i2) - i1])
        elif op == "replace" and i2 - i1 == j2 - j1:  # riječ za riječ
            out.extend(drugi_tok[j1 + max(a1, i1) - i1:j1 + min(a2, i2) - i1])
        elif op == "replace":
            out.extend(drugi_tok[j1:j2])  # cijela zamjena (ne zna se koja riječ ide kojoj)
    return out


def citac(r, ispravci=None):
    """M11.1d: svaka preostala pogreška titla (jednakovrijedni zapis) prema DRUGOM čitaču iste rečenice:
      * „drugi isto" — whisper na drugom glasu zapisao je ISTO što piše u titlu → čitači tu rečenicu ne čitaju
        kao u tekstu (ili whisper to uvijek tako piše): vjerojatno nije pogreška titla nego teksta/čitača;
      * „drugi kao tekst" — drugi čitač je zapisan točno kao tekst → pogreška je samo u ovoj snimci (whisper je
        krivo čuo ili je ovaj čitač pogriješio — iz teksta se ne razlikuje);
      * „drugi treće" — drugi čitač ni kao tekst ni kao titl; „nema" — nema drugog čitanja tog mjesta.
    → {vrsta: broj riječi}, primjeri."""
    ref = _ref_po_recenicama(r)
    rt = [w for w, _, _ in ref]
    hyp = jednakovrijedno(_tekst(r, ispravci))
    drugi = {}
    for d in r.get("druga_citanja") or []:
        drugi.setdefault(d["recenica"], []).append((jednakovrijedno(d["tekst"]), d.get("udio", 1.0)))
    rec_tok = {}
    for w, k, _ in ref:
        rec_tok.setdefault(k, []).append(w)
    zbroj = {"drugi isto": 0, "drugi kao tekst": 0, "drugi treće": 0, "nema": 0}
    primjeri = {k: [] for k in zbroj}
    for op, a1, a2, b1, b2 in _poravnaj(rt, hyp):
        if op == "equal":
            continue
        n = max(a2 - a1, b2 - b1)
        if a1 < len(ref):
            k, i1 = ref[a1][1], ref[a1][2]
        else:  # višak iza zadnje riječi
            k = ref[-1][1]
            i1 = len(rec_tok[k])
        i2 = i1 + sum(1 for x in range(a1, a2) if ref[x][1] == k)  # preko granice rečenica: dio u prvoj
        nasi = hyp[b1:b2]
        vrsta = "nema"
        for dt, udio in drugi.get(k, []):
            kaze = _sto_kaze_drugi(rec_tok[k], i1, i2, dt, udio)
            if kaze == "nema":
                continue
            if kaze == nasi:
                vrsta = "drugi isto"
                break
            v = "drugi kao tekst" if kaze == rec_tok[k][i1:i2] else "drugi treće"
            if vrsta == "nema" or v == "drugi kao tekst":
                vrsta = v
        zbroj[vrsta] += n
        primjeri[vrsta].append(f"{' '.join(rt[a1:a2]) or '∅'} → {' '.join(nasi) or '∅'}")
    return zbroj, primjeri


# --- M11.1g: svi čitači iste rečenice ------------------------------------------------------------------------

CITACI = ("svi drugi isto", "neki drugi isto", "drugi kao tekst", "drugi treće", "nema")


def _drugi_citaci(r):
    """{indeks rečenice: [tokeni whispera na DRUGOM čitanju]} iz `sva_citanja` (M11.1g) i
    {indeks: tokeni na glavnom čitanju prepisanom zasebno}."""
    drugi, glavna = {}, {}
    for c in r.get("sva_citanja") or []:
        tok = jednakovrijedno(c["tekst"])
        if c.get("glavna"):
            glavna[c["recenica"]] = tok
        elif tok:
            drugi.setdefault(c["recenica"], []).append(tok)
    return drugi, glavna


def citaci(r, ispravci=None):
    """M11.1g: svaka preostala pogreška titla (jednakovrijedni zapis) prema SVIM drugim čitačima iste rečenice
    (whisper na svakom FLEURS čitanju zasebno, `sva_citanja`):
      * „svi drugi isto" — svaki drugi čitač zapisan je isto kao titl → tekst/čitač ILI sustavna whisperova
        pogreška (na skupu #143 većinom ovo drugo: „kanđe", „stražnim", „Dandiju") — gornja granica „do čitača";
      * „neki drugi isto" — barem jedan (ne svi) zapisan je isto kao titl;
      * „drugi kao tekst" — nijedan isto, barem jedan točno kao tekst → pogreška ove snimke;
      * „drugi treće" — drugi čitači ni kao tekst ni kao titl; „nema" — rečenica ima samo jedno čitanje.
    Uz to `ista_snimka`: glavno čitanje prepisano zasebno (bez pokušaja ispred) — „isto" = whisper ponovi istu
    pogrešku, „drukčije" = pogreška ovisi o okolini (pokušaj ispred, stanka) ili slučaju.
    → ({vrsta: broj riječi}, {vrsta: primjeri}, {"isto": n, "drukčije": n})"""
    ref = _ref_po_recenicama(r)
    rt = [w for w, _, _ in ref]
    hyp = jednakovrijedno(_tekst(r, ispravci))
    drugi, glavna = _drugi_citaci(r)
    rec_tok = {}
    for w, k, _ in ref:
        rec_tok.setdefault(k, []).append(w)
    zbroj = {k: 0 for k in CITACI}
    primjeri = {k: [] for k in CITACI}
    ista = {"isto": 0, "drukčije": 0}
    for op, a1, a2, b1, b2 in _poravnaj(rt, hyp):
        if op == "equal":
            continue
        n = max(a2 - a1, b2 - b1)
        if a1 < len(ref):
            k, i1 = ref[a1][1], ref[a1][2]
        else:
            k = ref[-1][1]
            i1 = len(rec_tok[k])
        i2 = i1 + sum(1 for x in range(a1, a2) if ref[x][1] == k)
        nasi = hyp[b1:b2]
        kazu = [_sto_kaze_drugi(rec_tok[k], i1, i2, dt) for dt in drugi.get(k, [])]
        if not kazu:
            vrsta = "nema"
        elif all(x == nasi for x in kazu):
            vrsta = "svi drugi isto"
        elif any(x == nasi for x in kazu):
            vrsta = "neki drugi isto"
        elif any(x == rec_tok[k][i1:i2] for x in kazu):
            vrsta = "drugi kao tekst"
        else:
            vrsta = "drugi treće"
        zbroj[vrsta] += n
        primjeri[vrsta].append(f"{' '.join(rt[a1:a2]) or '∅'} → {' '.join(nasi) or '∅'}"
                               + (f" ({len(kazu)} drugih)" if kazu else ""))
        if k in glavna:
            ista["isto" if _sto_kaze_drugi(rec_tok[k], i1, i2, glavna[k]) == nasi else "drukčije"] += n
    return zbroj, primjeri, ista


def odstupanja_teksta(r, najmanje=2):
    """M11.1g: mjesta gdje SVI čitači rečenice (glavni prepisan zasebno + drugi, barem `najmanje`) odstupaju od
    FLEURS teksta jednako. Kandidati za pogrešku u tekstu reference — ali na skupu #143 to su gotovo sve
    SUSTAVNE whisperove pogreške (pravopis: „dolazku", „Njemcima", „namjenjeno", „spiste"; strana imena po
    izgovoru), koje Marko ispravlja. → [„tekst → svi"] za ručnu provjeru (u `_TIPFELERI_REFERENCE` ide samo
    očita pogreška teksta)."""
    drugi, glavna = _drugi_citaci(r)
    rec = r.get("recenice") or []
    out = []
    for k, t in enumerate(rec):
        svi = ([glavna[k]] if k in glavna else []) + drugi.get(k, [])
        if len(svi) < najmanje:
            continue
        rt = jednakovrijedno(t)
        mjesta = None
        for dt in svi:
            m = set()
            for op, i1, i2, j1, j2 in _poravnaj(rt, dt):
                if op == "replace" and i2 - i1 == j2 - j1:  # riječ za riječ (drugi čitač može imati i susjednu)
                    m |= {(i1 + x, i1 + x + 1, (dt[j1 + x],)) for x in range(i2 - i1)}
                elif op != "equal":
                    m.add((i1, i2, tuple(dt[j1:j2])))
            mjesta = m if mjesta is None else mjesta & m
        for i1, i2, kaze in sorted(mjesta or ()):
            out.append(f"{' '.join(rt[i1:i2]) or '∅'} → {' '.join(kaze) or '∅'} ({len(svi)} čitača; „{t}“)")
    return out


def promjene(r, ispravci):
    """Svaka Claudeova promjena odsječka: koliko pogrešaka reela promijeni sama (−2 = popravila dvije)."""
    ref = mt.normaliziraj(r["referenca"])
    prije = mt.udaljenost(ref, mt.normaliziraj(_tekst(r)))
    out = []
    for s in r["odsjecci"]:
        novo = {str(k): v for k, v in (ispravci or {}).items()}.get(str(s["id"]))
        if novo is None or novo == s["tekst"]:
            continue
        d = mt.udaljenost(ref, mt.normaliziraj(_tekst(r, {s["id"]: novo}))) - prije
        out.append({"id": s["id"], "iz": s["tekst"], "u": novo, "pogresaka": d})
    return _spoji_susjedne(r, out, ref, prije)


def _spoji_susjedne(r, out, ref, prije):
    """M11.1b: promjena preko granice odsječaka („magnitude 6" + „,5." → „magnitude" + „6,5.") pojedinačno
    izgleda kao dvije pokvarene, a zajedno ne mijenja ništa. Uzastopne promijenjene odsječke ocijeni zajedno
    kad je njihov zajednički učinak bolji od zbroja pojedinačnih (tada su jedna promjena)."""
    redoslijed = {str(s["id"]): i for i, s in enumerate(r["odsjecci"])}
    skupine = []
    for p in out:
        if skupine and redoslijed[str(p["id"])] == redoslijed[str(skupine[-1][-1]["id"])] + 1:
            skupine[-1].append(p)
        else:
            skupine.append([p])
    rez = []
    for sk in skupine:
        if len(sk) > 1:
            d = mt.udaljenost(ref, mt.normaliziraj(_tekst(r, {p["id"]: p["u"] for p in sk}))) - prije
            if d < sum(p["pogresaka"] for p in sk):
                rez.append({"id": "+".join(str(p["id"]) for p in sk), "iz": " | ".join(p["iz"] for p in sk),
                            "u": " | ".join(p["u"] for p in sk), "pogresaka": d})
                continue
        rez.extend(sk)
    return rez


def ocijeni_reel(r, ispravci=None):
    ref = mt.normaliziraj(r["referenca"])
    tekst = _tekst(r, ispravci)
    n = mt.udaljenost(ref, mt.normaliziraj(tekst))
    v, primjeri = vrste(r["referenca"], tekst)
    # oblik prije Claudea: titl kako ga render složi (M11.1f), ako je spremljen u skupu
    izgled = r["titl"] if ispravci is None and r.get("titl") else tekst
    # M11.1d: bez jednakovrijednih zapisa (13 = trinaest, tsunami = cunami …) i prema drugom čitaču
    jed = mt.udaljenost(jednakovrijedno(r["referenca"]), jednakovrijedno(tekst))
    out = {"pogresaka": n, "rijeci": len(ref), "wer": round(n / max(1, len(ref)), 4),
           "u_minuti": round(n / max(1e-6, r["minuta"]), 1), "vrste": v, "oblik": oblik(izgled),
           "primjeri": primjeri, "jednakovrijedno": jed}
    if r.get("druga_citanja") is not None:
        out["citac"], out["citac_primjeri"] = citac(r, ispravci)
    if r.get("sva_citanja"):
        out["citaci"], out["citaci_primjeri"], out["ista_snimka"] = citaci(r, ispravci)
    return out


def ocijeni(skup, ispravci_po_nazivu):
    rez = {}
    for ime, r in skup.items():
        o = {"minuta": r["minuta"], "prije": ocijeni_reel(r)}
        for naziv, isp in ispravci_po_nazivu.items():
            o[naziv] = ocijeni_reel(r, isp.get(ime))
            o[naziv]["promjene"] = promjene(r, isp.get(ime))
        if r.get("sva_citanja"):
            o["odstupanja_teksta"] = odstupanja_teksta(r)
        rez[ime] = o
    return rez


# --- M20.2b: razredi pogrešaka koje ostanu nakon Claudea (titl iz auta) --------------------------------------

VRSTE_RAZREDA = (
    ("pokušaj u titlu", "višak riječi koje ponavljaju izgovoreni tekst — lažni početak / ponovljeni pokušaj "
                        "ostao u zadržanom odsječku (posao montaže, ne titla)"),
    ("izmišljeno", "višak riječi kojih nema u govoru (buka, halucinacija)"),
    ("ispušteno", "izgovorene riječi kojih nema u titlu"),
    ("zamjena", "druga riječ na mjestu izgovorene"),
    ("pokvareno", "Claude je promijenio riječ koja je bila točna"),
)
PARAKEET_STUPCI = ("Parakeet točno", "oba motora krivo isto", "Parakeet drukčije krivo")
# M21.2c2a: iza oznake Parakeeta smije doći oznaka Canaryja (`[Canary: …]`)
_OZNAKA_PK = re.compile(r"\[Parakeet: (.*?)\](?=\s*(?:\[|$))")
_PAR_PK = re.compile(r"„(.*?)” → „(.*?)”")
_RED_TXT = re.compile(r"^\s*(X\s+)?#(\d+)\s")


def oznake_parakeeta(r):
    """transcript.txt reela → {id odsječka: [(whisper, Parakeet)]} iz oznaka `[Parakeet: „a” → „b”, …]`."""
    out = {}
    for line in r.get("transcript_txt", "").splitlines():
        m, o = _RED_TXT.match(line), _OZNAKA_PK.search(line)
        if m and o:
            out[int(m.group(2))] = _PAR_PK.findall(o.group(1))
    return out


def parakeet_tokeni(r):
    """Tekst koji je Parakeet čuo na zadržanim odsječcima (jednakovrijedni zapis): whisperove riječi, a na svakom
    označenom mjestu Parakeetove. Oznaka pripada odsječku svoje prve riječi i smije prijeći u sljedeći, pa se traži
    u cijelom reelu od početka svog odsječka. → (tokeni, nađenih oznaka, svih oznaka)."""
    oznake = oznake_parakeeta(r)
    tok, pocetak = [], {}
    for s in r["odsjecci"]:
        pocetak[s["id"]] = len(tok)
        tok += jednakovrijedno(s["tekst"])
    zamjene, nadeno, sve = [], 0, 0
    for s in r["odsjecci"]:
        kursor = pocetak[s["id"]]
        for w, d in oznake.get(s["id"], []):
            sve += 1
            wt, dt = jednakovrijedno(w), jednakovrijedno(d)
            for i in range(kursor, len(tok) - len(wt) + 1):
                if wt and tok[i:i + len(wt)] == wt:
                    zamjene.append((i, i + len(wt), dt))
                    kursor = i + len(wt)
                    nadeno += 1
                    break
    out, i = [], 0
    for a, b, dt in sorted(zamjene):
        if a < i:
            continue
        out += tok[i:a] + dt
        i = b
    return out + tok[i:], nadeno, sve


def _ponavlja_govor(nasi, ref):
    """Višak koji ponavlja izgovoreni tekst: barem pola parova susjednih riječi (ili riječ, kad je jedna) ima i
    referenca reela — whisperov zapis lažnog početka iste rečenice, ne izmišljotina."""
    if len(nasi) < 2:
        return False
    parovi = set(zip(ref, ref[1:]))
    n = list(zip(nasi, nasi[1:]))
    return sum(p in parovi for p in n) * 2 >= len(n)


def razredi_reel(r, ispravci=None):
    """Svaka pogreška titla nakon Claudea (jednakovrijedni zapis, poravnanje s referencom reela) → (vrsta, što je
    na tom mjestu čuo Parakeet), ponderirano brojem pogrešnih riječi. → {"zbroj": {vrsta: {stupac: n}},
    "primjeri": {vrsta: [...]}, "oznake": (nađeno, sve)}."""
    ref = jednakovrijedno(r["referenca"])
    prije = jednakovrijedno(_tekst(r))
    poslije = jednakovrijedno(_tekst(r, ispravci))
    pk, nadeno, sve = parakeet_tokeni(r)
    krivo, utori = set(), set()
    for op, a1, a2, b1, b2 in _poravnaj(ref, prije):
        if op != "equal":
            krivo.update(range(a1, a2))
            if a1 == a2:
                utori.add(a1)
    zbroj = {v: {s: 0 for s in PARAKEET_STUPCI} for v, _ in VRSTE_RAZREDA}
    primjeri = {v: [] for v, _ in VRSTE_RAZREDA}
    for op, a1, a2, b1, b2 in _poravnaj(ref, poslije):
        if op == "equal":
            continue
        n = max(a2 - a1, b2 - b1)
        nasi = poslije[b1:b2]
        bilo_krivo = (any(k in krivo for k in range(a1, a2)) if a2 > a1
                      else a1 in utori or (a1 - 1) in krivo or a1 in krivo)
        if not bilo_krivo:
            vrsta = "pokvareno"
        elif op == "insert":
            vrsta = "pokušaj u titlu" if _ponavlja_govor(nasi, ref) else "izmišljeno"
        elif op == "delete":
            vrsta = "ispušteno"
        else:
            vrsta = "zamjena"
        kaze_pk = _sto_kaze_drugi(ref, a1, a2, pk)
        kaze_w = _sto_kaze_drugi(ref, a1, a2, prije)
        if kaze_pk == ref[a1:a2]:
            stupac = "Parakeet točno"
        elif kaze_pk == kaze_w or kaze_pk == nasi:
            stupac = "oba motora krivo isto"
        else:
            stupac = "Parakeet drukčije krivo"
        zbroj[vrsta][stupac] += n
        primjeri[vrsta].append(f"{' '.join(ref[a1:a2]) or '∅'} → {' '.join(nasi) or '∅'}"
                               + (f" (Parakeet: {' '.join(kaze_pk) or '∅'})" if stupac != "oba motora krivo isto"
                                  else ""))
    return {"zbroj": zbroj, "primjeri": primjeri, "oznake": (nadeno, sve)}


def razredi(skup, ispravci_po_nazivu):
    """{naziv: {"zbroj": {vrsta: {stupac: n}}, "ukupno": n, "u_minuti": x, "oblik": n, "primjeri": {…}}};
    naziv "prije" = bez Claudea."""
    minuta = sum(r["minuta"] for r in skup.values())
    out = {}
    for naziv, isp in {"prije": {}, **ispravci_po_nazivu}.items():
        z = {v: {s: 0 for s in PARAKEET_STUPCI} for v, _ in VRSTE_RAZREDA}
        pr = {v: [] for v, _ in VRSTE_RAZREDA}
        obl, oz = 0, [0, 0]
        for ime, r in skup.items():
            x = razredi_reel(r, (isp or {}).get(ime))
            for v in z:
                for s in PARAKEET_STUPCI:
                    z[v][s] += x["zbroj"][v][s]
                pr[v] += [f"{ime}: {p}" for p in x["primjeri"][v]]
            obl += sum(oblik(_tekst(r, (isp or {}).get(ime))).values())
            oz = [oz[0] + x["oznake"][0], oz[1] + x["oznake"][1]]
        uk = sum(sum(d.values()) for d in z.values())
        out[naziv] = {"zbroj": z, "ukupno": uk, "u_minuti": round(uk / max(minuta, 1e-6), 2), "oblik": obl,
                      "primjeri": pr, "oznake": oz}
    return {"minuta": round(minuta, 2), "stanja": out}


def tablica_razreda(rz, primjera=6):
    """Markdown: po stanju (prije / svaki ispravak) vrsta × što je čuo Parakeet, u riječima i u minuti."""
    minuta = rz["minuta"]
    red = ["## Razredi pogrešaka (M20.2b; jednakovrijedni zapis, u riječima)", "",
           "Stupci: što je na tom mjestu čuo Parakeet (iz oznaka u transcript.txt; neoznačeno = isto kao whisper).",
           ""]
    for naziv, st in rz["stanja"].items():
        red += [f"### {naziv}: {st['ukupno']} riječi ({st['u_minuti']} / min), oblik {st['oblik']}, "
                f"oznaka Parakeeta nađeno {st['oznake'][0]} / {st['oznake'][1]}", "",
                "| vrsta | " + " | ".join(PARAKEET_STUPCI) + " | ukupno | / min |", "|---|---|---|---|---|---|"]
        for v, _ in VRSTE_RAZREDA:
            d = st["zbroj"][v]
            n = sum(d.values())
            red.append(f"| {v} | " + " | ".join(str(d[s]) for s in PARAKEET_STUPCI)
                       + f" | {n} | {n / max(minuta, 1e-6):.1f} |")
        red.append("")
        if naziv != "prije":
            for v, _ in VRSTE_RAZREDA:
                if st["primjeri"][v]:
                    red.append(f"- {v}: " + "; ".join(st["primjeri"][v][:primjera]))
            red.append("")
    red += ["Vrste: " + "; ".join(f"**{v}** — {o}" for v, o in VRSTE_RAZREDA)]
    return "\n".join(red)


def _zbroj(rez, stanje, polje):
    return sum(o[stanje][polje] for o in rez.values() if stanje in o)


def tablica(rez, nazivi):
    stanja = ["prije", *nazivi]
    red = ["## Titl reela prije i nakon Claudeova ispravka (M11; SPEC modul 4: ≤ 2 ispravka po reelu)", ""]
    zag = "| reel | min | riječi | " + " | ".join(f"pogrešaka {s}" for s in stanja) + " |"
    red += [zag, "|" + "---|" * (3 + len(stanja))]
    for ime, o in rez.items():
        red.append(f"| {ime} | {o['minuta']:.1f} | {o['prije']['rijeci']} | "
                   + " | ".join(f"{o[s]['pogresaka']} ({o[s]['wer']:.0%}, {o[s]['u_minuti']}/min)" for s in stanja)
                   + " |")
    minuta = sum(o["minuta"] for o in rez.values())
    rijeci = _zbroj(rez, "prije", "rijeci")
    red.append(f"| **ukupno** | {minuta:.1f} | {rijeci} | "
               + " | ".join(f"{_zbroj(rez, s, 'pogresaka')} ({_zbroj(rez, s, 'pogresaka') / max(1, rijeci):.0%}, "
                            f"{_zbroj(rez, s, 'pogresaka') / max(1e-6, minuta):.1f}/min)" for s in stanja) + " |")
    red += ["", f"Cilj: ≤ {CILJ} pogrešne riječi po reelu.", ""]
    red += _tablica_dna(rez, stanja, minuta)
    red += ["", "### Vrste pogrešaka", ""]
    kljucevi = list(next(iter(rez.values()))["prije"]["vrste"])
    red += ["| vrsta | " + " | ".join(stanja) + " |", "|" + "---|" * (1 + len(stanja))]
    for k in kljucevi:
        red.append(f"| {k} | " + " | ".join(str(sum(o[s]["vrste"][k] for o in rez.values())) for s in stanja) + " |")
    for ime, _ in OBLIK:
        red.append(f"| oblik: {ime} (WER ne broji) | "
                   + " | ".join(str(sum(o[s]["oblik"][ime] for o in rez.values())) for s in stanja) + " |")
    for naziv in nazivi:
        pr = [p for o in rez.values() for p in o[naziv]["promjene"]]
        bolje = [p for p in pr if p["pogresaka"] < 0]
        gore = [p for p in pr if p["pogresaka"] > 0]
        red += ["", f"### Promjene: {naziv}", "",
                f"Promijenjeno odsječaka {len(pr)}: popravljeno {len(bolje)} ({-sum(p['pogresaka'] for p in bolje)} "
                f"riječi), pokvareno {len(gore)} (+{sum(p['pogresaka'] for p in gore)}), bez učinka na WER "
                f"{len(pr) - len(bolje) - len(gore)}.", ""]
        for p in gore:
            red.append(f"- pokvareno #{p['id']} (+{p['pogresaka']}): „{p['iz']}“ → „{p['u']}“")
    red += ["", "### Preostale pogreške (zadnje stanje)", ""]
    zadnje = stanja[-1]
    for ime, o in rez.items():
        red.append(f"- {ime}: " + "; ".join(o[zadnje]["primjeri"]))
    return "\n".join(red)


def _tablica_dna(rez, stanja, minuta):
    """M11.1d: koliko je od pogrešaka stvarno za ispraviti — bez jednakovrijednih zapisa, i koliko ih drugi
    čitač iste rečenice ima jednako (vjerojatno čitač/tekst, ne whisper ni Claude)."""
    n = len(rez)
    red = ["### Dno mjerenja (M11.1d)", "",
           "| | " + " | ".join(stanja) + " |", "|" + "---|" * (1 + len(stanja))]

    def po_reelu(x):
        return f"{x} ({x / max(1, n):.1f}/reel, {x / max(1e-6, minuta):.1f}/min)"

    red.append("| pogrešnih riječi | " + " | ".join(po_reelu(_zbroj(rez, s, "pogresaka")) for s in stanja) + " |")
    red.append("| bez jednakovrijednih zapisa | "
               + " | ".join(po_reelu(_zbroj(rez, s, "jednakovrijedno")) for s in stanja) + " |")
    if all("citac" in o["prije"] for o in rez.values()):
        for vrsta in ("drugi isto", "drugi kao tekst", "drugi treće", "nema"):
            red.append(f"| — {vrsta} | " + " | ".join(str(sum(o[s]["citac"][vrsta] for o in rez.values()))
                                                    for s in stanja) + " |")
        red.append("| = procjena bez čitača (bez „drugi isto\") | " + " | ".join(
            po_reelu(_zbroj(rez, s, "jednakovrijedno") - sum(o[s]["citac"]["drugi isto"] for o in rez.values()))
            for s in stanja) + " |")
        red += ["", "„drugi isto\": whisper je na DRUGOM glasu iste rečenice zapisao isto što piše u titlu — čitači "
                "tu ne čitaju kao tekst (ili whisper to uvijek tako piše). „drugi kao tekst\": samo ova snimka "
                "(whisper ili ovaj čitač — ne razlikuje se). Primjeri „drugi isto\" (zadnje stanje): "
                + "; ".join(p for o in rez.values() for p in o[stanja[-1]]["citac_primjeri"]["drugi isto"])]
    if all("citaci" in o["prije"] for o in rez.values()):
        red += ["", "#### Svi čitači iste rečenice (M11.1g)", "",
                "| | " + " | ".join(stanja) + " |", "|" + "---|" * (1 + len(stanja))]
        for vrsta in CITACI:
            red.append(f"| — {vrsta} | " + " | ".join(str(sum(o[s]["citaci"][vrsta] for o in rez.values()))
                                                    for s in stanja) + " |")
        for opis, vrste in (("bez „svi drugi isto\" (sigurno)", ("svi drugi isto",)),
                            ("bez „svi\" i „neki drugi isto\" (najviše)", ("svi drugi isto", "neki drugi isto"))):
            red.append(f"| = procjena {opis} | " + " | ".join(
                po_reelu(_zbroj(rez, s, "jednakovrijedno")
                         - sum(o[s]["citaci"][v] for o in rez.values() for v in vrste)) for s in stanja) + " |")
        red.append("| ista snimka prepisana zasebno: ista pogreška / drukčije | " + " | ".join(
            f"{sum(o[s]['ista_snimka']['isto'] for o in rez.values())} / "
            f"{sum(o[s]['ista_snimka']['drukčije'] for o in rez.values())}" for s in stanja) + " |")
        z = stanja[-1]
        red += ["", "Whisper na SVAKOM FLEURS čitanju iste rečenice zasebno. „svi drugi isto\": svaki drugi glas je "
                "zapisan isto kao titl — ILI tekst/čitač ILI sustavna whisperova pogreška (pravopis „kanđe\", "
                "„stražnim\"; strano ime po izgovoru „Dandiju\") koju Marko ipak ispravlja; zato je „sigurno\" "
                "gornja granica onoga što je do čitača, a ne procjena titla. „ista snimka\": glavno čitanje "
                "prepisano bez pokušaja ispred — „drukčije\" = pogreška ovisi o okolini ili slučaju.", ""]
        for v in ("svi drugi isto", "neki drugi isto"):
            red.append(f"- {v} ({z}): " + ("; ".join(p for o in rez.values() for p in o[z]["citaci_primjeri"][v])
                                         or "—"))
        odst = [x for o in rez.values() for x in o.get("odstupanja_teksta", [])]
        if odst:
            red += ["", "Svi čitači jednako drukčije od teksta (pogreška u FLEURS tekstu ILI sustavna whisperova "
                    "pogreška — provjeriti ručno): " + "; ".join(odst)]
    return red


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("rad", nargs="+")
    p.add_argument("--izlaz", required=True)
    z = sub.add_parser("zadatak")
    z.add_argument("skup")
    z.add_argument("--izlaz", required=True)
    d = sub.add_parser("drugo")
    d.add_argument("skup")
    d.add_argument("--ispravci", required=True, help="prvi prolaz (ispravci.json)")
    d.add_argument("--izlaz", required=True)
    o = sub.add_parser("ocijeni")
    o.add_argument("skup")
    o.add_argument("--ispravci", action="append", default=[],
                   help="NAZIV=ispravci.json ili NAZIV=prvi.json+drugo.json (drugo čitanje, M11.1i)")
    o.add_argument("--json")
    o.add_argument("--razredi", action="store_true",
                   help="M20.2b: razredi preostalih pogrešaka (pokušaj u titlu, izmišljeno, ispušteno, zamjena, "
                        "pokvareno) × što je čuo Parakeet (iz oznaka u transcript.txt)")
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        Path(a.izlaz).write_text(json.dumps(pripremi(a.rad), ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "zadatak":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        Path(a.izlaz).write_text(zadatak(skup), encoding="utf-8")
    elif a.cmd == "drugo":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        prvi = json.loads(Path(a.ispravci).read_text(encoding="utf-8"))
        Path(a.izlaz).write_text(drugo_citanje(skup, prvi), encoding="utf-8")
    else:
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        isp = {}
        for x in a.ispravci:
            naziv, _, put = x.partition("=")
            dijelovi = [json.loads(Path(d).read_text(encoding="utf-8")) for d in put.split("+")]
            isp[naziv] = dijelovi[0] if len(dijelovi) == 1 else spoji_ispravke(*dijelovi)
        rez = ocijeni(skup, isp)
        print(tablica(rez, list(isp)))
        if a.razredi:
            rz = razredi(skup, isp)
            print()
            print(tablica_razreda(rz))
            rez = {"reelovi": rez, "razredi": rz}
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
