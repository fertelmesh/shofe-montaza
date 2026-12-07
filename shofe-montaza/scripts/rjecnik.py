"""Rječnik koji uči iz ispravaka: što Claude ili Marko isprave u titlovima, Shofe sljedeći put ispravi sam.

Dva dijela:
  pojmovi  - imena i izrazi koje transkripcija (whisper) treba pisati točno: rjecnik.txt u skillu
             (osnovni popis) + ručno dodani + naučeni. Idu u whisperov početni upit (najviše ~200 tokena).
  ispravci - "krivo → točno" (npr. "Fertelmes → Fertelmeš", "esef klima → SF klima"). Uče se iz razlike
             između transkripta i ispravljenog `tekst` u edit.json nakon svakog rendera. Ispravak postaje
             aktivan kad je viđen barem 2 puta (u jednom ili više videa) ili kad je dodan ručno; aktivne
             plan.py sam primijeni na novi edit.json.

Naučeni rječnik je u %LOCALAPPDATA%\\Shofe\\rjecnik.json (ponovna instalacija ga ne briše).

  python rjecnik.py popis
  python rjecnik.py nauci shofe_projekt [--proba]       (render.py to radi sam)
  python rjecnik.py primijeni shofe_projekt [--proba]   (aktivne ispravke na postojeći edit.json)
  python rjecnik.py dodaj "Sunčana Baraka"              (pojam za transkripciju)
  python rjecnik.py dodaj "Fertelmes" "Fertelmeš"       (ispravak, odmah aktivan)
  python rjecnik.py zaboravi "Fertelmes"                (isključi ispravak ili makni pojam)
"""
import argparse
import difflib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

from common import SKILL_DIR, data_dir, die, load_json, norm_word, spoji_tekst

PRAG = 2          # koliko puta ispravak mora biti viđen da postane aktivan
MAX_RIJECI = 3    # najdulji ispravak (riječi s jedne strane)
MAX_TOKENA = 200  # whisper gleda najviše 224 tokena upita
HESITATION = re.compile(r"^(e+|ee+m+|m+|mhm|hm+|aa+|aa+m+)$")
SENT_END = re.compile(r"[.!?…:]+[\"'”“»)]*$")
EDGE = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


# ---------------------------------------------------------------- spremanje

def path():
    return data_dir() / "rjecnik.json"


def load():
    p = path()
    if p.exists():
        try:
            d = load_json(p)
            d.setdefault("pojmovi", [])
            d.setdefault("ispravci", {})
            return d
        except (OSError, ValueError):
            pass
    return {"verzija": 1, "pojmovi": [], "ispravci": {}}


def save(d):
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def base_terms():
    p = SKILL_DIR / "rjecnik.txt"
    if not p.exists():
        return []
    return [l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")]


# ---------------------------------------------------------------- pomoćno

def core(tok):
    """Riječ bez interpunkcije na rubovima (unutarnja ostaje: "l'", "4M")."""
    return EDGE.match(tok).group(2)


def key_of(toks):
    return " ".join(norm_word(t) for t in toks)


def strip_diacritics(s):
    s = s.replace("đ", "dj").replace("Đ", "Dj")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def learnable(wrong, right):
    """Je li zamjena riječi `wrong` → `right` vjerojatno pogrešno prepoznata riječ/ime (a ne gramatički
    ili stilski ispravak koji se ne smije primjenjivati na sve buduće videe)."""
    w = " ".join(wrong)
    r = " ".join(right)
    if not w or not r or w == r:
        return False
    wl, rl = w.lower(), r.lower()
    if wl == rl:  # samo velika slova: uči se samo prema velikom (ime), nikad prema malom
        return r != w and sum(c.isupper() for c in r) > sum(c.isupper() for c in w)
    if len(wrong) == 1 and HESITATION.match(norm_word(wrong[0])):
        return False
    if all(len(norm_word(t)) <= 3 for t in wrong + right):  # "je" → "sam", "i" → "a": gramatika
        return False
    if difflib.SequenceMatcher(None, wl.replace(" ", ""), rl.replace(" ", "")).ratio() < 0.5:
        return False  # preformulirano, ne krivo čuto
    if len(wrong) == 1 and len(right) == 1 and r == r.lower() and strip_diacritics(wl) != strip_diacritics(rl):
        n = min(len(wl), len(rl))
        pre = len(os.path.commonprefix([wl, rl]))
        if pre >= n - 2:  # drugi padež / nastavak ("klime" → "klima"): gramatika, ne rječnik
            return False
    return True


def segment_words(words, seg, starts=None):
    import render
    return render.words_in(words, seg["od"], seg["do"], starts)


def find_corrections(words, segs):
    """Ispravci u zadržanim odsječcima: [(krivo_riječi, točno_riječi, id_odsječka)]."""
    import render
    starts = render.word_starts(words)
    out = []
    for seg in segs:
        if not seg.get("zadrzi", True) or not seg.get("tekst"):
            continue
        idx = segment_words(words, seg, starts)
        # M11.1c: „SAD", „-a" iz starog transkripta plan.py piše „SAD-a" — to nije ispravak za rječnik
        orig = spoji_tekst([words[i]["w"] for i in idx]).split()
        corr = seg["tekst"].split()
        if not orig or orig == corr:
            continue
        a = [norm_word(t) for t in orig]
        b = [norm_word(t) for t in corr]
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal":
                for k in range(i2 - i1):
                    co, cc = core(orig[i1 + k]), core(corr[j1 + k])
                    if co == cc or not cc:
                        continue
                    j = j1 + k
                    initial = j == 0 or bool(SENT_END.search(corr[j - 1]))
                    if initial and cc == co[:1].upper() + co[1:]:
                        continue  # veliko slovo na početku rečenice nije ime
                    if learnable([co], [cc]):
                        out.append(([co], [cc], seg["id"]))
            elif op == "replace" and i2 - i1 <= MAX_RIJECI and j2 - j1 <= MAX_RIJECI:
                wrong = [core(t) for t in orig[i1:i2]]
                right = [core(t) for t in corr[j1:j2]]
                wrong, right = [t for t in wrong if t], [t for t in right if t]
                if wrong and right and learnable(wrong, right):
                    out.append((wrong, right, seg["id"]))
    return out


def rejections(segs):
    """Ispravci koje je rječnik sam primijenio (plan.py), a netko ih je vratio na staro: kljuc → broj."""
    out = {}
    for seg in segs:
        if not seg.get("zadrzi", True):
            continue
        toks = seg.get("tekst", "").split()
        cores = [core(t) for t in toks]
        normed = [norm_word(t) for t in toks]
        for ap in seg.get("rjecnik", []):
            right = ap["u"].split()
            wrong_key = ap["iz"].split()
            n, m = len(right), len(wrong_key)
            has_right = any(cores[i:i + n] == right for i in range(len(cores) - n + 1))
            has_wrong = any(normed[i:i + m] == wrong_key for i in range(len(normed) - m + 1))
            if not has_right and has_wrong:
                out[ap["iz"]] = out.get(ap["iz"], 0) + 1
    return out


# ---------------------------------------------------------------- stanje ispravaka

def counts(entry):
    """{točno: broj potvrda} po svim projektima."""
    res = {}
    for var, info in entry.get("varijante", {}).items():
        res[var] = sum(info.get("projekti", {}).values())
    return res


def status(entry):
    """(aktivan, točno, broj potvrda, razlog)."""
    c = counts(entry)
    best = max(c, key=lambda v: (c[v], v == entry.get("rucno")), default=None)
    if entry.get("rucno"):
        best = entry["rucno"]
    best = best or entry.get("bilo")  # isključen ručni ispravak: pokaži što je bio
    n = c.get(best, 0) if best else 0
    if entry.get("iskljuceno"):
        return False, best, n, "isključen"
    if entry.get("rucno"):
        return True, best, n, "ručno"
    if sum(entry.get("odbijeno", {}).values()):
        return False, best, n, "vraćen na staro u videu"
    if n >= PRAG:
        return True, best, n, ""
    return False, best, n, f"viđen {n}/{PRAG}"


def active(d=None):
    """{kljuc (riječi bez interpunkcije, mala slova): točno}."""
    d = d if d is not None else load()
    res = {}
    for k, e in d["ispravci"].items():
        ok, best, _, _ = status(e)
        if ok and best:
            res[k] = best
    return res


def learn(proj, edit, words, dry=False):
    """Zapamti ispravke iz ovog projekta (zamjenjuje prijašnje brojanje istog projekta, pa ponovljeni
    render ne broji dvaput). Vraća (novo_aktivni [(krivo, točno)], svi_ispravci_projekta)."""
    proj = Path(proj).resolve()
    pkey = str(proj)
    d = load()
    before = active(d)
    found = find_corrections(words, edit.get("odsjecci", []))
    rej = rejections(edit.get("odsjecci", []))
    for e in d["ispravci"].values():  # ovaj projekt se broji ispočetka
        for info in e.get("varijante", {}).values():
            info.get("projekti", {}).pop(pkey, None)
        e.get("odbijeno", {}).pop(pkey, None)
    for wrong, right, _sid in found:
        k = key_of(wrong)
        e = d["ispravci"].setdefault(k, {"krivo": " ".join(wrong), "varijante": {}})
        var = e["varijante"].setdefault(" ".join(right), {"projekti": {}})
        var["projekti"][pkey] = var["projekti"].get(pkey, 0) + 1
        e["zadnje"] = datetime.now().isoformat(timespec="seconds")
    for k, n in rej.items():
        if k in d["ispravci"]:
            d["ispravci"][k].setdefault("odbijeno", {})[pkey] = n
    # počisti prazno (ispravak koji više nigdje nije viđen i nije ručni)
    for k in list(d["ispravci"]):
        e = d["ispravci"][k]
        e["varijante"] = {v: i for v, i in e.get("varijante", {}).items() if i.get("projekti")}
        e["odbijeno"] = {p: n for p, n in e.get("odbijeno", {}).items() if n}
        if not e["varijante"] and not e.get("rucno") and not e.get("iskljuceno") and not e["odbijeno"]:
            del d["ispravci"][k]
    after = active(d)
    if not dry:
        save(d)
    new = [(d["ispravci"][k]["krivo"], v) for k, v in after.items() if before.get(k) != v]
    lost = [(k, before[k]) for k in before if k not in after]
    return new, lost, found


# ---------------------------------------------------------------- primjena

def match_case(src_first, target):
    if src_first[:1].isupper() and target[:1].islower():
        return target[:1].upper() + target[1:]
    return target


def apply_text(text, act):
    """Primijeni aktivne ispravke na tekst odsječka. Vraća (novi_tekst, [{"iz": kljuc, "u": točno}])."""
    toks = text.split()
    if not toks or not act:
        return text, []
    by_len = {}
    for k, v in act.items():
        by_len.setdefault(len(k.split()), {})[k] = v
    out, applied, i = [], [], 0
    while i < len(toks):
        hit = False
        for n in sorted(by_len, reverse=True):
            if i + n > len(toks):
                continue
            k = key_of(toks[i:i + n])
            target = by_len[n].get(k)
            if not target:
                continue
            lead = EDGE.match(toks[i]).group(1)
            trail = EDGE.match(toks[i + n - 1]).group(3)
            new = match_case(core(toks[i]), target)
            if " ".join(core(t) for t in toks[i:i + n]) == new:
                continue  # već točno
            out += (lead + new + trail).split()
            applied.append({"iz": k, "u": target})
            i += n
            hit = True
            break
        if not hit:
            out.append(toks[i])
            i += 1
    return " ".join(out), applied


def apply_edit(edit, act=None):
    """Primijeni na sve odsječke edit.json (na mjestu). Vraća popis (id, staro, novo)."""
    act = active() if act is None else act
    changes = []
    for seg in edit.get("odsjecci", []):
        new, applied = apply_text(seg.get("tekst", ""), act)
        if applied:
            changes.append((seg["id"], seg["tekst"], new))
            seg["tekst"] = new
            seg["rjecnik"] = seg.get("rjecnik", []) + applied
    return changes


# ---------------------------------------------------------------- whisper upit

def prompt_terms(d=None):
    """Pojmovi za whisper: osnovni rjecnik.txt, ručno dodani, pa naučeni (najčešći prvi)."""
    d = d if d is not None else load()
    terms = base_terms() + list(d.get("pojmovi", []))
    learned = []
    for k, e in d["ispravci"].items():
        ok, best, n, _ = status(e)
        if ok and best and (any(c.isupper() or c.isdigit() for c in best) or " " in best):
            learned.append((n, best))
    terms += [t for _, t in sorted(learned, key=lambda x: -x[0])]
    seen, res = set(), []
    for t in terms:
        if t.lower() not in seen:
            seen.add(t.lower())
            res.append(t)
    return res


def build_prompt(terms, count_tokens=None, limit=MAX_TOKENA):
    """", ".join(terms) + "." uz najviše `limit` tokena (bez brojača: ~3 znaka po tokenu)."""
    count = count_tokens or (lambda s: len(s) // 3 + 1)
    picked = []
    for t in terms:
        if count(", ".join(picked + [t]) + ".") > limit:
            break
        picked.append(t)
    return ", ".join(picked) + "." if picked else None


# ---------------------------------------------------------------- imena nakon transkripcije (M7.5b4c2)
# Parakeet nema početni upit kao whisper, pa se imena iz rječnika popravljaju u gotovom transkriptu: riječ (ili
# 2–3 riječi) dovoljno slična pojmu postaje pojam. Hrvatski mijenja imena po padežima („Fertelmeša", „u Kutini"),
# pa se uspoređuje osnova, a nastavak riječi iz transkripta se zadrži: „Fertelmesa" → „Fertelmeša".
# Oprezno, jer krivo „ispravljena" riječ je gora od neispravljene:
#   - samo pojmovi koji izgledaju kao ime (veliko slovo ili znamenka); „klima uređaj" se ne dira (padeži),
#   - prvo slovo mora biti isto, a krivih slova osnove (po duljini imena): 0 do 5 slova, 1 od 6, 2 od 9, 3 od 13,
#   - nastavak samo iz popisa hrvatskih nastavaka,
#   - krivo slovo (ne samo kvačica ili nastavak) ispravlja se samo u riječi koju je model sam napisao velikim
#     slovom usred rečenice — „kutija" i „Kutija" na početku rečenice ne postaju „Kutina",
#   - promjena samo velikog slova („marka" → „Marka") se ne radi, osim za pojmove s posebnim pisanjem („AJMO", „4M").
# M7.5b4c2b: Parakeet strana imena piše po izgovoru („Shekhar" → „Šekar", „Badya" → „Badja", „Bumthang" →
# „Buntang"), pa se osim slova uspoređuje i izgovor (`izgovor`: sh/ch/th/ph/kh, w, y, c ispred a/o/u, ee/oo,
# udvojena slova) i uzme manja razlika. Promjena pisanja po izgovoru (bez ijednog krivog glasa) i dalje je
# promjena slova: samo u riječi s velikim slovom usred rečenice. Iznimka: dugo ime (≥ 9 slova) s najviše jednim
# krivim glasom ispravlja se i na početku rečenice („Kazablanka je…" → „Casablanca je…"), ali nikad riječ
# napisana malim slovom („bulevar" ostaje, iako je na jedan glas od „Boulevard").
# Riječ koja je ime + nastavak tvorbe („Sundarbanski", „Fertelmešovu") nije krivo napisano ime: ne dira se.
NASTAVCI = ("", "a", "e", "i", "o", "u", "om", "em", "oj", "og", "ga", "ju", "ih", "im", "ima", "ama",
            "ome", "omu", "oga", "emu", "ega", "ovi", "ova", "ove", "ovima", "ovih")
SAMOGLASNICI = "aeiou"


def fold(s):
    """Za usporedbu: mala slova bez kvačica, samo slova i znamenke („Sunčani4M" → „suncani4m")."""
    return "".join(c for c in strip_diacritics(s.lower()) if c.isalnum())


def lev(a, b):
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    pret = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(pret[j] + 1, cur[j - 1] + 1, pret[j - 1] + (ca != cb)))
        pret = cur
    return pret[-1]


# redom: dulje skupine prije kraćih; c ispred a/o/u/suglasnika i na kraju je k („Casablanca" ~ „Kazablanka"),
# ispred e/i ostaje c (č i ć su nakon `fold` također c; ch → č)
_IZGOVOR = (("sch", "s"), ("tch", "ç"), ("ch", "ç"), ("sh", "s"), ("zh", "z"), ("kh", "k"), ("ph", "f"),
            ("th", "t"), ("gh", "g"), ("ck", "k"), ("qu", "kv"), ("q", "k"), ("x", "ks"), ("w", "v"))
DUGO_IME = 9      # od toliko slova (bez kvačica) ime se ispravlja i na početku rečenice, uz najviše 1 krivi glas


def izgovor(f):
    """Ključevi izgovora riječi nakon `fold` (mala slova, bez kvačica): engleski ee/oo kao i/u ili samo jedno
    slovo („Lee" ~ „Li", „Loong" ~ „Long") → skup od 1–2 ključa."""
    for a, b in _IZGOVOR:
        f = f.replace(a, b)
    f = re.sub(r"y(?=[aeiou])", "j", f).replace("y", "i")
    f = re.sub(r"c(?![eij])", "k", f).replace("ç", "c")     # ç = č iz ch/tch (ne postaje k)
    kljucevi = set()
    for g in (f.replace("ee", "i").replace("oo", "u").replace("ou", "u"), f):
        kljucevi.add(re.sub(r"(.)\1+", r"\1", g))
    return kljucevi


def glavni_izgovor(f):
    """Jedan ključ izgovora (ee/oo/ou kao i/u, udvojena slova jednom): „lee" → „li", „cann" → „kan", „le" → „le"."""
    for a, b in _IZGOVOR:
        f = f.replace(a, b)
    f = re.sub(r"y(?=[aeiou])", "j", f).replace("y", "i")
    f = re.sub(r"c(?![eij])", "k", f).replace("ç", "c")
    return re.sub(r"(.)\1+", r"\1", f.replace("ee", "i").replace("oo", "u").replace("ou", "u"))


KRATKO_IME = 4    # ispod toliko slova izgovor vrijedi samo kad je posve isti (i ≥ 2 slova)


def razlika(a, b):
    """Krivih slova između dviju riječi (nakon `fold`): manje od razlike u slovima i u izgovoru.
    Kratke riječi (< KRATKO_IME slova) samo kad im je glavni izgovor isti i obje imaju ≥ 2 slova: „Li" ~ „Lee",
    „Cann" ~ „Kan" (M7.5b4c2c), ali „I" ≁ „II" i „Le" ≁ „Lee"."""
    d = lev(a, b)
    if not d:
        return 0
    if min(len(a), len(b)) >= KRATKO_IME:
        return min(d, *(lev(x, y) for x in izgovor(a) for y in izgovor(b)))
    if min(len(a), len(b)) >= 2 and glavni_izgovor(a) == glavni_izgovor(b):
        return 0
    return d


# glasovne promjene na kraju osnove u padežima: Afrika → Africi, Riga → Rizi, Čeh → Česi
_SIBILARIZACIJA = {"k": "c", "g": "z", "h": "s"}


def _osnove(x):
    """Moguće osnove riječi (mala slova, s kvačicama): bez nastavka iz popisa, osnova ≥ 4 slova; zadnji
    suglasnik osnove i u obliku nakon sibilarizacije (k → c, g → z, h → s)."""
    out = set()
    for e in NASTAVCI:
        if x.endswith(e) and len(x) - len(e) >= 4:
            o = x[:len(x) - len(e)]
            out.add(o)
            if o[-1] in _SIBILARIZACIJA:
                out.add(o[:-1] + _SIBILARIZACIJA[o[-1]])
    return out


def isti_oblik(t, w):
    """Riječ transkripta je drugi padež iste riječi kao pojam („Francusku" ↔ „Francuskom", „Afrike" ↔ „Africi",
    „Znanstvenike" ↔ „Znanstvenici") — s istim kvačicama, pa „Fertelmesu" ↔ „Fertelmeš" nije isti oblik."""
    return bool(_osnove(t.lower()) & _osnove(w.lower()))


def izvedenica(osnova_t, osnova_w):
    """Osnova riječi = cijela osnova imena + još slova („sundarbansk" od „Sundarbans", „fertelmesov" od
    „Fertelmeš"): pridjev ili posvojni oblik imena, ne krivo napisano ime."""
    return any(len(y) > len(x) and y.startswith(x)
               for x, y in ((osnova_t, osnova_w), *((a, b) for a in izgovor(osnova_t) for b in izgovor(osnova_w))))


def prvi_glasovi(f):
    """Prvo slovo i prvi glas(ovi) riječi nakon `fold` — za brzo traženje pojmova istog početka."""
    return {f[:1]} | {k[:1] for k in izgovor(f)} if f else set()


def isti_pocetak(a, b):
    """Prvo slovo isto, ili prvi glas isti („Casablanca" ~ „Kazablanka", „Wong" ~ „Vong")."""
    return a[:1] == b[:1] or bool({x[:1] for x in izgovor(a)} & {y[:1] for y in izgovor(b)})


def dopusteno(duljina):
    """Koliko slova osnove smije biti krivo."""
    return 0 if duljina < 6 else 1 if duljina < 9 else 2 if duljina < 13 else 3


def je_ime(pojam):
    return any(c.isupper() or c.isdigit() for c in pojam)


def posebno_pisanje(pojam):
    """„AJMO", „SF", „Sunčani4M": veliko slovo ili znamenka nakon prvog znaka neke riječi."""
    return any(any(c.isupper() or c.isdigit() for c in t[1:]) or t[:1].isdigit() for t in pojam.split())


def _rijec_prema_pojmu(t, w, oblik=True):
    """Riječ transkripta `w` prema riječi pojma `t` (obje bez interpunkcije) → (razlika, nova riječ) ili None.
    Nova riječ = osnova pojma + nastavak iz transkripta. Razlika je u glasovima (`razlika`), pa je 0 i kad se
    pisanje mijenja po izgovoru („Šekar" → „Shekhar") — to kaže `promjena_slova`."""
    tf, wf = fold(t), fold(w)
    if not tf or not wf or not isti_pocetak(tf, wf):
        return None
    if not tf.isalpha() or not wf.isalpha():         # „4M", „Sunčani4M": samo točno (bez kvačica i velikih slova)
        return (0, t) if tf == wf else None
    if oblik and isti_oblik(t, w):                    # pojam u drugom padežu: riječ je već točna
        return (0, w)
    najbolje = None
    for k in (0, 1):
        if k and (t[-1:].lower() not in SAMOGLASNICI or len(tf) - k < 4):
            continue
        osnova_t = tf[:len(tf) - k]
        for e in NASTAVCI:
            if (k and not e) or not wf.endswith(e) or (e and len(wf) - len(e) < 3):
                continue
            osnova_w = wf[:len(wf) - len(e)]
            smije = dopusteno(len(tf))           # po duljini cijelog imena, ne osnove
            if abs(len(osnova_t) - len(osnova_w)) > smije and \
                    min(abs(len(x) - len(y)) for x in izgovor(osnova_t) for y in izgovor(osnova_w)) > smije:
                continue
            if izvedenica(osnova_t, osnova_w):
                continue
            d = razlika(osnova_t, osnova_w)
            if d > smije or (e and len(osnova_t) < 4):
                continue
            kljuc = (d, k + len(e))
            if najbolje is None or kljuc < najbolje[0]:
                nastavak = w[len(w) - len(e):] if e else ""
                najbolje = (kljuc, t[:len(t) - k] + nastavak.lower())
    return (najbolje[0][0], najbolje[1]) if najbolje else None


def promjena_slova(stara, nova):
    """Mijenja li se pisanje više od kvačica i velikih slova („Kotine" → „Kutine", „Šekar" → „Shekhar")."""
    return fold(stara) != fold(nova)


def _po_rijecima(pojam_t, prozor):
    """→ ([krivih glasova po riječi], nove riječi) ili None. Jednorječni pojam u drugom padežu („Francuskom" ↔
    „Francusku") je već točan; u višerječnom se nastavak pridjeva smije uskladiti („Južno Africi" → „Južnoj")."""
    nove, ds = [], []
    for t, w in zip(pojam_t, prozor):
        r = _rijec_prema_pojmu(t, w, oblik=len(pojam_t) == 1)
        if r is None:
            return None
        ds.append(r[0])
        nove.append(r[1])
    return ds, nove


def _spojeno(pojam_t, prozor):
    """Pojam i prozor s različitim brojem riječi („Fertel meš" ↔ „Fertelmeš"): bez padeža, cijelo uspoređeno."""
    tf, wf = fold("".join(pojam_t)), fold("".join(prozor))
    if not tf or not wf or not isti_pocetak(tf, wf) or len(tf) < 5:
        return None
    d = razlika(tf, wf)
    # prozor s riječi više: zadnja riječ mora biti dio imena, a ne susjedna riječ koju je ime „progutalo"
    # („Chandra šekar Solanki i" → „Chandra Shekhar Solanki" bez „i")
    if len(prozor) > len(pojam_t) and razlika(tf, fold("".join(prozor[:-1]))) <= d:
        return None
    # prozor s riječi manje: riječ ne smije biti samo ime bez zadnje riječi („Mjesecu" ≠ „Mjesecu IT")
    if len(prozor) < len(pojam_t) and razlika(fold("".join(pojam_t[:-1])), wf) <= d:
        return None
    return ([d] + [0] * (len(prozor) - 1), list(pojam_t)) if d <= dopusteno(len(tf)) else None


def _vremena(stare, n):
    """n riječi u vremenu starih (razdijeljeno po broju slova kad se broj riječi mijenja)."""
    if n == len(stare):
        return [(w["s"], w["e"], w.get("p")) for w in stare]
    s, e = stare[0]["s"], stare[-1]["e"]
    p = min((w["p"] for w in stare if w.get("p") is not None), default=None)
    return [(round(s + (e - s) * i / n, 3), round(s + (e - s) * (i + 1) / n, 3), p) for i in range(n)]


def _pocetak(words, j):
    return j == 0 or bool(SENT_END.search(words[j - 1]["w"]))


def smije_promijeniti(p, toks, prozor, r, words, i):
    """Krivo slovo smije se ispraviti samo u riječi koju je model napisao kao ime (veliko slovo usred rečenice):
    „kutija" i „Kutija." na početku rečenice nisu „Kutina". Dugo ime (≥ DUGO_IME slova) s najviše jednim krivim
    glasom ispravlja se i na početku rečenice, ali nikad u riječi napisanoj malim slovom."""
    ds, nove = r
    if len(prozor) == len(nove):
        promjene = [promjena_slova(a, b) for a, b in zip(prozor, nove)]
    else:                                                 # spojeno / rastavljeno: cijeli prozor
        promjene = [promjena_slova("".join(prozor), "".join(nove))] + [False] * (len(prozor) - 1)
    if not any(promjene):
        return True
    dugo = len(fold("".join(toks))) >= DUGO_IME and sum(ds) <= 1
    return all(not pr or (prozor[k][:1].isupper() and (dugo or not _pocetak(words, i + k)))
               for k, pr in enumerate(promjene))


def zasto_ne(pojam, rijec, pocetak=False):
    """Za mjerenje (M7.5b4c2b): zašto riječ transkripta nije postala riječ pojma → kratki razlog ili None
    (bila bi ispravljena). `pocetak` = riječ je prva u rečenici."""
    t, w = core(pojam), core(rijec)
    tf, wf = fold(t), fold(w)
    if not tf or not wf:
        return "prazno"
    if not isti_pocetak(tf, wf):
        return "prvi glas"
    r = _rijec_prema_pojmu(t, w)
    if r is None:
        ks = (0, 1) if tf[-1:] in SAMOGLASNICI and len(tf) > 4 else (0,)    # kao `_rijec_prema_pojmu`
        if any(izvedenica(tf[:len(tf) - k], wf[:len(wf) - e]) for k in ks for e in (0, 1, 2)):
            return "izvedenica"
        d = razlika(tf, wf)
        return f"predaleko ({d} od {dopusteno(len(tf))})"
    if promjena_slova(w, r[1]):
        if not w[:1].isupper():
            return "malo slovo"
        if pocetak and not (len(tf) >= DUGO_IME and r[0] <= 1):
            return "početak rečenice"
    return None


def popravi_imena(words, pojmovi):
    """Imena iz rječnika u transkriptu (riječi {w, s, e, p}) → (nove riječi, [{s, iz, u, pojam}]).
    Ulazni popis se ne mijenja."""
    pojmovi = [p for p in dict.fromkeys(x.strip() for x in pojmovi) if p and je_ime(p)]
    # i svaka dulja riječ višerječnog imena zasebno („Fertelmešu" bez „Marko")
    pojmovi += [t for p in list(pojmovi) if " " in p for t in (core(x) for x in p.split())
                if t[:1].isupper() and len(fold(t)) >= 5 and t not in pojmovi]
    # M7.5b4c2c: i kratka riječ višerječnog imena (2–4 slova, „Lee" iz „Lee Hsien Loong", „Kan" iz „Wong Kan
    # Seng") — kad je ostatak imena model čuo drukčije. Kratka smije samo kvačice ili posve isti izgovor
    # (`razlika`), i to u riječi s velikim slovom usred rečenice. Ne kratice ni posebna pisanja („AJMO", „SF"):
    # „ajmo" malim slovom je obična riječ.
    pojmovi += [t for p in list(pojmovi) if " " in p for t in (core(x) for x in p.split())
                if t[:1].isupper() and t.isalpha() and 2 <= len(fold(t)) < 5 and not posebno_pisanje(t)
                and t not in pojmovi]
    pojmovi = list(dict.fromkeys(pojmovi))
    pripremljeni = sorted(((p, [core(t) for t in p.split() if core(t)]) for p in pojmovi),
                          key=lambda x: -len(x[1]))
    pripremljeni = [(p, toks) for p, toks in pripremljeni if toks]
    prvo = {}
    for n, (p, toks) in enumerate(pripremljeni):
        for g in prvi_glasovi(fold(toks[0])):
            prvo.setdefault(g, []).append(n)
    out, zamjene, i = [], [], 0
    while i < len(words):
        w0 = core(words[i]["w"])
        pogodak = None
        kandidati = sorted({n for g in prvi_glasovi(fold(w0)) for n in prvo.get(g, [])})   # dulji pojmovi prvi
        for p, toks in (pripremljeni[n] for n in kandidati):
            n = len(toks)
            for m in (n, n - 1, n + 1):
                if m < 1 or i + m > len(words):
                    continue
                prozor = [core(x["w"]) for x in words[i:i + m]]
                if not all(prozor) or any("/" in x for x in prozor):          # „Jakar/Bumthang" je već točno
                    continue
                # spajanje ili rastavljanje riječi samo kad model prvu riječ piše kao ime („zemlji na" ≠ „Zemljina")
                if m != n and not prozor[0][:1].isupper():
                    continue
                r = _po_rijecima(toks, prozor) if m == n else _spojeno(toks, prozor)
                if r is None:
                    continue
                if not smije_promijeniti(p, toks, prozor, r, words, i):
                    continue
                nove = r[1]
                if nove == prozor:
                    break                                   # već točno
                samo_velika = [x.lower() for x in nove] == [x.lower() for x in prozor]
                if samo_velika and not posebno_pisanje(p):
                    break                                   # „marka" ≠ „Marka": ne nagađaj ime
                pogodak = (p, m, nove, prozor)
                break
            if pogodak:
                break
        if not pogodak:
            out.append(dict(words[i]))
            i += 1
            continue
        p, m, nove, prozor = pogodak
        stare = words[i:i + m]
        lead = EDGE.match(stare[0]["w"]).group(1)
        trail = EDGE.match(stare[-1]["w"]).group(3)
        for k, (tok, (s, e, pr)) in enumerate(zip(nove, _vremena(stare, len(nove)))):
            novo = dict(stare[min(k, m - 1)], w=(lead if k == 0 else "") + tok + (trail if k == len(nove) - 1 else ""),
                        s=s, e=e)
            if pr is not None:
                novo["p"] = pr
            out.append(novo)
        zamjene.append({"s": stare[0]["s"], "iz": " ".join(prozor), "u": " ".join(nove), "pojam": p})
        i += m
    return out, zamjene


def pojmovi_iz_upita(upit):
    """„A, B, C." (upit za whisper / --prompt) → ["A", "B", "C"]."""
    return [t.strip().rstrip(".").strip() for t in (upit or "").split(",") if t.strip().rstrip(".").strip()]


# ---------------------------------------------------------------- naredbe

def cmd_popis(_a):
    d = load()
    print(f"Rječnik: {path()}")
    print(f"\nPojmovi za transkripciju ({len(prompt_terms(d))}):")
    print("  " + ", ".join(prompt_terms(d)))
    items = sorted(d["ispravci"].values(), key=lambda e: (not status(e)[0], -status(e)[2], e["krivo"].lower()))
    if not items:
        print("\nIspravci: još nijedan (uči se iz ispravaka u titlovima nakon svakog rendera).")
        return
    print(f"\nIspravci (aktivan = plan.py ga sam primijeni; postaje aktivan kad je viđen {PRAG}×):")
    for e in items:
        ok, best, n, why = status(e)
        mark = "✓" if ok else "·"
        projs = len({p for v in e.get("varijante", {}).values() for p in v.get("projekti", {})})
        extra = f"  ({why})" if why else ""
        print(f"  {mark} {e['krivo']} → {best}   {n}× u {projs} vid.{extra}")


def load_project(p):
    proj = Path(p)
    for f in ("transcript.json", "edit.json"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    return proj, load_json(proj / "transcript.json")["words"], load_json(proj / "edit.json")


def cmd_nauci(a):
    proj, words, edit = load_project(a.projekt)
    new, lost, found = learn(proj, edit, words, dry=a.proba)
    if not found:
        print("U ovom videu nema ispravaka imena ni krivo čutih riječi.")
    for wrong, right, sid in found:
        print(f"  #{sid}: {' '.join(wrong)} → {' '.join(right)}")
    report_learned(new, lost)
    if a.proba:
        print("(proba: ništa nije spremljeno)")


def report_learned(new, lost):
    for w, r in new:
        print(f"Rječnik naučio: {w} → {r} (sljedeći put se ispravlja samo)")
    for k, r in lost:
        print(f"Rječnik više ne ispravlja: {k} → {r}")


def cmd_primijeni(a):
    from common import save_json
    proj, _words, edit = load_project(a.projekt)
    changes = apply_edit(edit)
    if not changes:
        print("Nema ničega za ispraviti.")
        return
    for sid, old, new in changes:
        print(f"  #{sid}: {old}\n     → {new}")
    if a.proba:
        print("(proba: edit.json nije promijenjen)")
    else:
        save_json(proj / "edit.json", edit)
        print(f"Ispravljeno odsječaka: {len(changes)}. Sljedeće: render.py")


def cmd_dodaj(a):
    d = load()
    if a.tocno is None:
        term = a.krivo.strip()
        if term.lower() in {t.lower() for t in base_terms() + d["pojmovi"]}:
            print(f"„{term}“ je već u rječniku.")
            return
        d["pojmovi"].append(term)
        save(d)
        print(f"Dodan pojam za transkripciju: {term}")
        return
    wrong, right = a.krivo.split(), a.tocno.split()
    if not wrong or not right or len(wrong) > MAX_RIJECI:
        die(f"ispravak treba 1–{MAX_RIJECI} riječi s lijeve strane")
    k = key_of(wrong)
    e = d["ispravci"].setdefault(k, {"krivo": " ".join(core(t) for t in wrong), "varijante": {}})
    e["rucno"] = " ".join(core(t) for t in right)
    e.pop("iskljuceno", None)
    e["odbijeno"] = {}
    save(d)
    print(f"Dodan ispravak: {e['krivo']} → {e['rucno']} (aktivan odmah)")


def cmd_zaboravi(a):
    d = load()
    k = key_of(a.krivo.split())
    hit = False
    if k in d["ispravci"]:
        e = d["ispravci"][k]
        e["iskljuceno"] = True
        e["bilo"] = status(e)[1]
        e.pop("rucno", None)
        hit = True
        print(f"Isključen ispravak: {e['krivo']} (više se neće ni učiti ni primjenjivati)")
    before = len(d["pojmovi"])
    d["pojmovi"] = [t for t in d["pojmovi"] if t.lower() != a.krivo.strip().lower()]
    if len(d["pojmovi"]) != before:
        hit = True
        print(f"Maknut pojam: {a.krivo}")
    if not hit:
        if a.krivo.strip().lower() in {t.lower() for t in base_terms()}:
            die(f"„{a.krivo}“ je u osnovnom popisu {SKILL_DIR / 'rjecnik.txt'}; makni ga tamo")
        die(f"„{a.krivo}“ nije u rječniku (popis: python rjecnik.py popis)")
    save(d)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rječnik koji uči iz ispravaka titlova.")
    sub = ap.add_subparsers(dest="naredba", required=True)
    sub.add_parser("popis", help="pojmovi i naučeni ispravci")
    p = sub.add_parser("nauci", help="nauči iz ispravaka u projektu (render.py to radi sam)")
    p.add_argument("projekt")
    p.add_argument("--proba", action="store_true")
    p = sub.add_parser("primijeni", help="aktivne ispravke primijeni na edit.json projekta")
    p.add_argument("projekt")
    p.add_argument("--proba", action="store_true")
    p = sub.add_parser("dodaj", help='"Pojam" ili "krivo" "točno"')
    p.add_argument("krivo")
    p.add_argument("tocno", nargs="?")
    p = sub.add_parser("zaboravi", help="isključi ispravak / makni pojam")
    p.add_argument("krivo")
    a = ap.parse_args(argv)
    {"popis": cmd_popis, "nauci": cmd_nauci, "primijeni": cmd_primijeni,
     "dodaj": cmd_dodaj, "zaboravi": cmd_zaboravi}[a.naredba](a)


if __name__ == "__main__":
    sys.exit(main())
