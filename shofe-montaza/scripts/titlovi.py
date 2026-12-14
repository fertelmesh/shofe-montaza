"""Titlovi kao datoteka: SRT (YouTube, Facebook, DaVinci, VLC) i VTT (web).

  python titlovi.py shofe_projekt                  SRT za verziju koju gledaš → reel_vN.srt uz video
  python titlovi.py shofe_projekt --format oba     SRT + VTT
  python titlovi.py shofe_projekt --verzija 2      za reel_v2
  python titlovi.py shofe_projekt --trenutno       iz trenutnog edit.json (još nerenderirane izmjene)
  python titlovi.py shofe_projekt --ispis          ispiši titlove u konzolu
  python titlovi.py shofe_projekt --recenice       tekst titla iz trenutnog edit.json, rečenica po retku, „#N" gdje
                                                   počinje odsječak N (Claudeovo drugo čitanje, SKILL.md korak 7)

render.py sam napravi reel_vN.srt uz svaki video, pa ovo treba samo za VTT, stariju verziju ili ispis.
Engleski prijevod: prijevod.py (reel_vN.en.srt).

Za razliku od titlova upisanih u video (karaoke, 2–4 riječi), ovo su klasični titlovi za čitanje:
cijele fraze, najviše 2 retka po 42 znaka, 0,83–7 s na ekranu, rez na kraju rečenice ili stanci,
tekst onakav kakav je ispravljen u edit.json (pravopis, imena), velika/mala slova kao u govoru.
Vremena su vremena gotovog videa (nakon rezova i brzine).
"""
import argparse
import os
import re
import sys
from pathlib import Path

from common import die, fmt_time, je_kraj_recenice, load_json

MAX_LINE = 42          # znakova po retku (Netflix/BBC praksa za latinicu)
MAX_LINES = 2
MAX_DUR = 7.0          # s na ekranu najviše
MIN_DUR = 5 / 6        # s na ekranu najmanje (20 sličica pri 24 fps)
CPS = 17               # znakova u sekundi: ugodna brzina čitanja
LINGER = 0.3           # titl ostaje još malo nakon zadnje riječi
PAUSE_BREAK = 0.7      # stanka u govoru koja uvijek počinje novi titl
# M18.4b3: titl po govorniku (samo kad govornici.py nađe ≥ 2 govornika). Novi govornik = novi titl; dvije kratke
# izmjene jedna do druge = jedan titl s crticom po retku („- Je li to istina?” / „- Je.”). Kratka upadica
# drugoga (≤ 2 riječi, ≤ 1 s: „da”, „aha”) dok prvi nije završio rečenicu ne lomi njegov titl.
UPADICA_RIJECI = 2
UPADICA_S = 1.0
CRTICA = "- "
# M18.4b3d: takva upadica koja je samo potvrda slušatelja („aha”, „mhm”, „Da.”, „Yeah.”) izostavi se iz titla
# (praksa titlova za čujuće: BBC — „ums/ers samo ako su bitni”, OpenSubtitles ima znatno manje potvrda od
# spontanog govora; ODLUKE.md 2026-12-14). Uvijek potvrda: glasovi koji nisu riječ rečenice. Riječi koje mogu biti
# i dio rečenice („da”, „je”, „tako”, „yeah”) samo kad nose svoju interpunkciju (ASR ih tad čuje kao zaseban
# iskaz). Upitnik („Da?”, „Stvarno?”) i niječno („Ne.”) nisu potvrda — to je reakcija sa značenjem.
# SHOFE_TITL_POTVRDE=zadrzi = kao do 0.99.47 (potvrda ostaje u titlu onoga tko govori).
POTVRDE_UVIJEK = {"aha", "ahaa", "aham", "mhm", "mhmm", "mmhm", "mmhmm", "mm", "mmm", "hm", "hmm", "hmmm",
                  "uhu", "uhuh", "uhhuh", "umhum", "uhhum", "mhmhm"}
POTVRDE_S_INTERPUNKCIJOM = {"da", "dada", "je", "tako", "točno", "dobro", "ok", "okej", "jasno", "naravno",
                            "super", "sigurno", "yeah", "yes", "yep", "yup", "yea", "okay", "right", "sure",
                            "exactly", "true", "oh", "ah", "uh", "um", "wow", "cool"}

SENT_END = re.compile(r"[.!?…]+[\"'”»)]*$")
CLAUSE_END = re.compile(r"[,;:–—]+[\"'”»)]*$")
# riječi kojima redak ne bi trebao završiti (prijedlozi, veznici, nenaglašeni oblici)
WEAK_END = {"i", "a", "u", "na", "za", "od", "do", "s", "sa", "k", "ka", "o", "po", "pri", "iz", "uz", "bez",
            "kroz", "prema", "da", "ali", "ili", "te", "pa", "ni", "niti", "nego", "je", "se", "su", "sam", "smo",
            "ste", "si", "će", "ću", "bi", "što", "kad", "kada", "ako", "jer", "kao", "the", "a", "an", "to", "of"}
# isto za engleski prijevod (članovi, prijedlozi, veznici, posvojne zamjenice)
WEAK_END_EN = {"a", "an", "the", "and", "or", "but", "nor", "so", "of", "to", "in", "on", "at", "for", "with", "from",
               "by", "into", "onto", "about", "as", "than", "that", "if", "when", "because", "your", "my", "our",
               "his", "her", "their", "its", "this", "these", "those", "is", "are", "was", "were", "be", "i", "you",
               "we", "it's", "i'm", "you're", "don't", "can't", "will", "would", "can", "not", "very", "just"}


def _plain(t):
    return re.sub(r"[^\w]", "", t.lower())


def _text(ws):
    return " ".join(w["t"] for w in ws)


# ---------------------------------------------------------------- titl po govorniku (M18.4b3)
def _upadice(ws, tekst="t", izvorni=False):
    """(govornik po riječi ili None, [(i, j)] kratkih upadica): otok drugoga od ≤ UPADICA_RIJECI riječi i
    ≤ UPADICA_S između riječi istog govornika koji nije završio rečenicu. None kad nema barem dva govornika.
    `izvorni`: govornik prije izglađivanja u govornici.assign_words ('g0'), inače 'g'."""
    gs = [(w.get("g0") if izvorni else None) or w.get("g") for w in ws]
    if len({g for g in gs if g}) < 2:
        return None, []
    for k in range(1, len(gs)):   # riječ bez govornika (ispravak teksta) = govornik prije nje
        if gs[k] is None:
            gs[k] = gs[k - 1]
    runs = []
    n, i = len(gs), 0
    while i < n:
        j = i
        while j + 1 < n and gs[j + 1] == gs[i]:
            j += 1
        if (0 < i and j < n - 1 and gs[i - 1] and gs[i - 1] == gs[j + 1] != gs[i]
                and j - i + 1 <= UPADICA_RIJECI and ws[j]["e"] - ws[i]["s"] <= UPADICA_S
                and not je_kraj_recenice(ws[i - 1].get(tekst, ""))):
            runs.append((i, j))
        i = j + 1
    return gs, runs


def govornici_titla(ws, tekst="t"):
    """Govornik svake riječi za titl: [G-id ili None]. Svi None kad riječi nemaju barem dva govornika ('g' iz
    govornici.load_words) — reel jednog čovjeka ostaje točno kakav je bio. Kratka upadica drugoga (≤ UPADICA_RIJECI
    riječi, ≤ UPADICA_S) između riječi istog govornika koji nije završio rečenicu pripada njemu: potvrda preko tuđe
    rečenice („mislim da je — aha — to bitno”) ne lomi titl. Ako je prvi završio rečenicu, to je odgovor („Je li to
    istina?” „Je.”) i ostaje drugome."""
    gs, runs = _upadice(ws, tekst)
    if gs is None:
        return [None] * len(ws)
    out = list(gs)
    for i, j in runs:
        for k in range(i, j + 1):
            out[k] = gs[i - 1]
    return out


def je_potvrda(tok):
    """Je li riječ titla samo potvrda slušatelja („aha”, „mhm”, „Da.”, „Yeah,”) — vidi POTVRDE_*."""
    t = (tok or "").strip()
    if not t or "?" in t:
        return False
    p = _plain(t)
    if p in POTVRDE_UVIJEK:
        return True
    return p in POTVRDE_S_INTERPUNKCIJOM and bool(re.search(r"[.,!…;]+[\"'”»)]*$", t))


def nacin_potvrda(potvrde=None):
    """'izostavi' (zadano od 0.99.48) ili 'zadrzi' (SHOFE_TITL_POTVRDE=zadrzi / 0 / staro = kao do 0.99.47)."""
    v = (potvrde if potvrde is not None else os.environ.get("SHOFE_TITL_POTVRDE", "")).strip().lower()
    return "zadrzi" if v in ("zadrzi", "zadrži", "0", "staro", "ne") else "izostavi"


def potvrde_preko(ws, tekst="t"):
    """Indeksi riječi koje su kratka upadica drugoga preko nedovršene rečenice i pritom samo potvrda (M18.4b3d).
    Gleda i izvorni glas riječi koju je govornici.assign_words izgladio onome tko govori ('g0'): kratak odsječak
    drugoga s „aha” usred tuđe rečenice izgladi se kao promašena granica, ali to je i dalje potvrda drugoga."""
    _, runs = _upadice(ws, tekst, izvorni=True)
    return {k for i, j in runs if all(je_potvrda(ws[x].get(tekst, "")) for x in range(i, j + 1))
            for k in range(i, j + 1)}


def bez_potvrda(ws, potvrde=None, tekst="t"):
    """Riječi titla bez potvrda slušatelja preko tuđe nedovršene rečenice (M18.4b3d). Reel jednog čovjeka i
    SHOFE_TITL_POTVRDE=zadrzi: iste riječi."""
    if nacin_potvrda(potvrde) == "zadrzi":
        return ws
    izb = potvrde_preko(ws, tekst)
    return [w for k, w in enumerate(ws) if k not in izb] if izb else ws


def _govornik(g):
    return g[0].get("_gt") if g else None


def spoji_izmjene(groups):
    """Dvije kratke izmjene govornika jedna do druge → jedan titl, svaki govornik u svom retku (s crticom)."""
    out = []
    for g in groups:
        p = out[-1] if out else None
        if (p and _govornik(p) and _govornik(g) and _govornik(p) != _govornik(g)
                and len({w.get("_gt") for w in p}) == 1 and len({w.get("_gt") for w in g}) == 1
                and len(CRTICA + _text(p)) <= MAX_LINE and len(CRTICA + _text(g)) <= MAX_LINE
                and g[0]["s"] - p[-1]["e"] <= PAUSE_BREAK and g[-1]["e"] - p[0]["s"] <= MAX_DUR):
            out[-1] = p + g
        else:
            out.append(g)
    return out


def retci_titla(g):
    """Tekst titla u retke: izmjena dvojice = redak po govorniku s crticom, inače split_lines."""
    gov = list(dict.fromkeys(w.get("_gt") for w in g))
    if len(gov) == 2 and all(gov):
        return [CRTICA + _text([w for w in g if w.get("_gt") == x]) for x in gov]
    return split_lines(g)


# ---------------------------------------------------------------- titlovi iz riječi
def group_words(ws, potvrde=None):
    """Riječi gotovog videa [{t, s, e, (g)}] → skupine riječi, svaka postaje jedan titl. S govornicima: novi
    govornik = novi titl (riječi dobiju '_gt', govornika za titl), kratke izmjene spojene u titl s crticama,
    potvrda slušatelja preko tuđe nedovršene rečenice izostavljena (M18.4b3d; `potvrde`='zadrzi' = do 0.99.47)."""
    ws = bez_potvrda(ws, potvrde)
    gt = govornici_titla(ws)
    if any(gt):
        ws = [dict(w, _gt=g) for w, g in zip(ws, gt)]
    cap = MAX_LINE * MAX_LINES
    groups, cur = [], []

    def split_overflow(cur, w):
        """cur je pun: prekini na zadnjem zarezu u drugoj polovici ako postoji, inače ispred w."""
        n = len(cur)
        for k in range(n - 2, 0, -1):
            if CLAUSE_END.search(cur[k]["t"]) and len(_text(cur[:k + 1])) >= 0.4 * cap:
                return cur[:k + 1], cur[k + 1:]
        return cur, []

    for w in ws:
        if cur:
            prev = cur[-1]
            txt = _text(cur + [w])
            hard = (SENT_END.search(prev["t"]) or w["s"] - prev["e"] > PAUSE_BREAK
                    or prev.get("_gt") != w.get("_gt"))
            soft = CLAUSE_END.search(prev["t"]) and len(_text(cur)) >= MAX_LINE
            if hard or soft:
                groups.append(cur)
                cur = []
            elif len(txt) > cap or w["e"] - cur[0]["s"] > MAX_DUR:
                done, cur = split_overflow(cur, w)
                groups.append(done)
        cur.append(w)
    if cur:
        groups.append(cur)
    return spoji_izmjene(groups) if any(gt) else groups


def split_lines(ws):
    """Tekst titla u 1–2 retka: što ravnomjerniji, prekid po mogućnosti iza interpunkcije,
    redak ne završava prijedlogom ili veznikom."""
    return split_tokens([w["t"] for w in ws])


def split_tokens(toks, weak=WEAK_END):
    """Riječi (bez vremena) → 1–2 retka; weak = riječi kojima redak ne bi trebao završiti."""
    full = " ".join(toks)
    if len(full) <= MAX_LINE or len(toks) < 2:
        return [full]
    weak_p = {_plain(x) for x in weak}
    best, best_score = None, None
    for i in range(1, len(toks)):
        l1, l2 = " ".join(toks[:i]), " ".join(toks[i:])
        over = max(len(l1) - MAX_LINE, 0) + max(len(l2) - MAX_LINE, 0)
        score = over * 100 + abs(len(l1) - len(l2))
        if CLAUSE_END.search(toks[i - 1]) or SENT_END.search(toks[i - 1]):
            score -= 20
        if _plain(toks[i - 1]) in weak_p:
            score += 10
        if best_score is None or score < best_score:
            best, best_score = [l1, l2], score
    return best


def make_cues(ws, total, fps=30):
    """Riječi gotovog videa (s, e u sekundama gotovog videa) → [{od, do, retci}]."""
    ws = [w for w in ws if w["t"].strip()]
    groups = group_words(ws)
    gap = 2.0 / fps
    cues = []
    for n, g in enumerate(groups):
        start = max(g[0]["s"], 0.0)
        nxt = groups[n + 1][0]["s"] if n + 1 < len(groups) else total
        last = g[-1]["e"]
        reading = len(_text(g)) / CPS
        # dovoljno dugo za čitanje, ali ne više od sekunde iza zadnje izgovorene riječi
        want = max(last + LINGER, start + MIN_DUR, min(start + reading, last + 1.0))
        end = min(want, start + MAX_DUR, nxt - gap, total)
        end = max(end, min(last, nxt - gap, total), start + 0.1)  # nikad prije kraja zadnje riječi
        cues.append({"od": round(start, 3), "do": round(end, 3), "retci": retci_titla(g)})
    return cues


# ---------------------------------------------------------------- zapis
def _ts(t, sep):
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def srt_text(cues):
    return "".join(f"{i}\n{_ts(c['od'], ',')} --> {_ts(c['do'], ',')}\n" + "\n".join(c["retci"]) + "\n\n"
                   for i, c in enumerate(cues, 1))


def vtt_text(cues):
    body = "".join(f"{i}\n{_ts(c['od'], '.')} --> {_ts(c['do'], '.')}\n" + "\n".join(c["retci"]) + "\n\n"
                   for i, c in enumerate(cues, 1))
    return "WEBVTT\n\n" + body


def write_srt(path, cues):
    # UTF-8 s BOM-om i CRLF (klasični SubRip) na svakom sustavu: YouTube ga prihvaća, a Windows
    # programi (DaVinci, Premiere, Notepad) tada sigurno čitaju č ć š ž đ
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:  # Path.write_text(newline=) tek od 3.10
        f.write(srt_text(cues))


def write_vtt(path, cues):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(vtt_text(cues))


# ---------------------------------------------------------------- rečenice za drugo čitanje (M11.1i)
def recenice(segs):
    """Zadržani odsječci [{id, tekst}] → retci „#3 Na drugom kraju … koji misli da se #4 mora promijeniti …"
    — jedna rečenica po retku (redak završava kad odsječak završi rečenicom: . ! ?, ali ne redni broj ni
    kratica — „u 3." | „stoljeću" ostaje jedan redak), `#N` gdje počinje odsječak N.
    Tako Claude pročita titl kako ga gledatelj čita: cijele rečenice preko granica odsječaka, bez vremena,
    izbačenih pokušaja i oznaka iz transcript.txt."""
    out, cur = [], []
    for s in segs:
        t = " ".join(str(s.get("tekst") or "").split())
        if not t:
            continue
        cur.append(f"#{s['id']} {t}")
        if je_kraj_recenice(t.split()[-1]):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def segments_in_video(proj, edit):
    """M16.2a: odsječci kakvi su u GOTOVOM videu — [{id, tekst}] iz riječi koje render zadrži (zadrzi, izrezi
    naredbi makni/zadrži/skrati, izbaci, ispravci), redom gotovog videa. Odsječak djelomično izrezan naredbom
    nosi samo riječi koje ostaju. Bez transcript.json / project.json → kept_segments (samo `zadrzi`)."""
    proj = Path(proj)
    if not ((proj / "transcript.json").exists() and (proj / "project.json").exists()):
        return kept_segments(edit)
    import uredi  # tek ovdje: uredi → render → titlovi
    words = load_json(proj / "transcript.json").get("words") or []
    tl, _ = uredi.timeline(words, edit, load_json(proj / "project.json"))
    out = []
    for w in tl:
        if not w["t"]:
            continue
        if out and out[-1]["id"] == w["seg"]:
            out[-1]["tekst"] += " " + w["t"]
        else:
            out.append({"id": w["seg"] if w["seg"] is not None else "?", "tekst": w["t"]})
    return out


def kept_segments(edit):
    """Odsječci koji idu u titl, redom (zadrzi ≠ false), s tekstom kakav je u edit.json."""
    segs = [s for s in edit.get("odsjecci") or [] if s.get("zadrzi", True) is not False]
    return sorted(segs, key=lambda s: float(s.get("od") or 0))


# ---------------------------------------------------------------- iz projekta
def finished_words(proj, edit, pj, words):
    """Riječi u vremenu gotovog videa, s tekstom kakav je u titlovima (ispravci, izbaci, izrezi, brzina)."""
    import render  # tek ovdje: render.py uvozi ovaj modul

    st = render.resolve_style(edit)
    cuts, kept, total = render.build_cuts(words, edit, st, pj["fps"], pj["duration"])
    if not cuts:
        die("nema ničega za zadržati (svi odsječci su isključeni?)")
    speed = float(edit.get("brzina") or 1.0)
    ws = render.out_words(words, kept, cuts, set())
    return [dict(w, s=w["s"] / speed, e=w["e"] / speed) for w in ws], total / speed


def cues_for(proj, edit):
    proj = Path(proj)
    pj = load_json(proj / "project.json")
    from govornici import load_words  # s govornicima ('g') ako postoji govornici.json → titl po govorniku
    words = load_words(proj)
    ws, total = finished_words(proj, edit, pj, words)
    return make_cues(ws, total, pj["fps"]), total


def pick(proj, verzija=None, trenutno=False):
    """Koji edit.json: (edit, osnovno ime datoteke, opis). Zadano: verzija koju korisnik gleda."""
    import verzije

    proj = Path(proj)
    for f in ("project.json", "transcript.json", "edit.json"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    found = verzije.found_versions(proj)
    if trenutno or (not found and verzija is None):
        return load_json(proj / "edit.json"), "titlovi_trenutno", "trenutni edit.json"
    v = verzija if verzija is not None else verzije.viewed(proj)
    if v not in found:
        die(f"nema verzije {v}. Postoje: {', '.join(map(str, sorted(found))) or 'nijedna'}")
    vf = verzije.video_file(proj, v)
    return load_json(found[v]), (Path(vf).stem if vf else f"reel_v{v}"), f"verzija {v}"


def main():

    ap = argparse.ArgumentParser(description="Titlovi kao SRT/VTT datoteka")
    ap.add_argument("projekt")
    ap.add_argument("--format", default="srt", choices=["srt", "vtt", "oba"])
    ap.add_argument("--verzija", type=int, default=None, help="broj verzije (reel_vN); zadano: ona koju gledaš")
    ap.add_argument("--trenutno", action="store_true", help="iz trenutnog edit.json")
    ap.add_argument("--izlaz", default=None, help="ime datoteke bez nastavka (zadano reel_vN)")
    ap.add_argument("--ispis", action="store_true", help="ispiši titlove")
    ap.add_argument("--recenice", action="store_true",
                    help="samo ispiši tekst titla iz trenutnog edit.json po rečenicama (#N = odsječak), bez datoteka")
    a = ap.parse_args()

    if a.recenice:
        proj = Path(a.projekt).resolve()
        if not (proj / "edit.json").exists():
            die(f"nedostaje {proj / 'edit.json'}")
        redovi = recenice(segments_in_video(proj, load_json(proj / "edit.json")))
        if not redovi:
            die("nema zadržanog teksta (svi odsječci su isključeni?)")
        print("\n".join(redovi))
        return

    proj = Path(a.projekt).resolve()
    edit, base, what = pick(proj, a.verzija, a.trenutno)
    base = a.izlaz or base

    cues, total = cues_for(proj, edit)
    if not cues:
        die("nema riječi za titlove")
    outs = []
    if a.format in ("srt", "oba"):
        write_srt(proj / f"{base}.srt", cues)
        outs.append(proj / f"{base}.srt")
    if a.format in ("vtt", "oba"):
        write_vtt(proj / f"{base}.vtt", cues)
        outs.append(proj / f"{base}.vtt")
    if a.ispis:
        for i, c in enumerate(cues, 1):
            print(f"{i:3d}  {fmt_time(c['od'])}–{fmt_time(c['do'])}  {' / '.join(c['retci'])}")
        print()
    print(f"Titlovi ({what}): {len(cues)} titlova, video {fmt_time(total)}")
    for o in outs:
        print(f"  {o}")


if __name__ == "__main__":
    sys.exit(main())
