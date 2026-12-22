"""Montaža po naredbi: vremena iz GOTOVOG videa → izmjene edit.json.

  python uredi.py shofe_projekt makni 1:20-1:45            makni taj dio gotovog videa
  python uredi.py shofe_projekt makni 0:05-0:08 1:20-1:45  više dijelova odjednom
  python uredi.py shofe_projekt zadrzi 0:10-0:40           zadrži samo taj dio (ostalo van)
  python uredi.py shofe_projekt popis                      što je gdje u gotovom videu
  python uredi.py shofe_projekt vrati                      poništi zadnju naredbu

Po sadržaju (Claude pronađe dio u transcript.txt i citira ga doslovno):
  python uredi.py shofe_projekt trazi "cijena"                       gdje se spominje (riječi, vremena)
  python uredi.py shofe_projekt makni --od "Koliko košta" --do "eura."  od citata do citata
  python uredi.py shofe_projekt makni --od "Radimo i subotom" --cijele-recenice
  python uredi.py shofe_projekt zadrzi --odsjecak 5-7 | --rijeci 40-62 | --tema "cijena"
  python uredi.py shofe_projekt dodaj --odsjecak 3                   vrati izbačeni dio (npr. drugi pokušaj)

Pjesme (nastupi.py) se nikad ne režu iznutra: dio koji pokriva cijelu pjesmu (≥ 80 %) makne je cijelu,
dio unutar pjesme je ne dira (napomena). Izričito:
  python uredi.py shofe_projekt makni --nastup P1        cijela pjesma van (dodaj --nastup P1 je vraća)
  python uredi.py shofe_projekt zadrzi --nastup P1       samo ta pjesma
  python uredi.py shofe_projekt makni 3:10-3:20 --u-pjesmi   ipak izreži dio pjesme (samo kad Marko to izričito traži)

Skraćivanje (izbacuje najmanje važne cijele misli, nikad pola rečenice):
  python uredi.py shofe_projekt skrati 60 --proba        popis misli s važnošću i što bi ostalo
  python uredi.py shofe_projekt skrati 1:00 --ocjene "3:5,7-9:1" --obavezno "Pratite SF klimu"
  python uredi.py shofe_projekt skrati za 15             kraće za 15 s
  python uredi.py shofe_projekt skrati 45 --ocjene "…" --nastavak 8 --zajedno 11-13

Vremena su ona koja korisnik vidi u zadnjem renderiranom videu (reel_vN.mp4), jer on gleda taj video.
--verzija N  → vremena iz reel_vN;  --trenutno → vremena prema trenutnom edit.json (sljedeći render).
Rezovi se poravnaju na granice riječi (riječ ide van ako joj je sredina u dijelu), nikad usred riječi.
U edit.json se upisuju u `izrezi` kao vremena izvornog videa, pa ih kasnije izmjene ne pomiču.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

import copy

from common import die, fmt_time, izlaz_bez_prekida, load_json, save_json
from render import align_tokens, build_cuts, resolve_style, rijec_out, song_out_spans, word_starts, words_in
import sadrzaj
import skrati as sk
import smijeh
import spica
import verzije

TIME = r"\d+(?::\d{1,2}){0,2}(?:[.,]\d+)?s?"
RANGE = re.compile(rf"(?:od\s+)?({TIME})\s*(?:-|do)\s*({TIME})")
NAREDBE = {"makni": "makni", "izrezi": "makni", "izreži": "makni", "obrisi": "makni", "obriši": "makni",
           "zadrzi": "zadrzi", "zadrži": "zadrzi", "popis": "popis", "vrati": "vrati", "ponisti": "vrati",
           "poništi": "vrati", "dodaj": "dodaj", "ubaci": "dodaj", "trazi": "trazi", "traži": "trazi",
           "nadji": "trazi", "nađi": "trazi", "skrati": "skrati", "skrati_na": "skrati"}


# ---------------------------------------------------------------- vrijeme
def parse_time(s):
    """'1:20', '1:20.5', '1:20,5', '0:01:20', '80', '80.5s' → sekunde."""
    s = s.strip().lower().rstrip("s").replace(",", ".")
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}(?:\.\d+)?", s):
        raise ValueError(f"ne razumijem vrijeme '{s}'")
    parts = s.split(":")
    sec = float(parts[-1])
    if len(parts) > 1 and sec >= 60:
        raise ValueError(f"sekunde moraju biti manje od 60: '{s}'")
    mult = 1
    total = 0.0
    for p in reversed(parts):
        total += float(p) * mult
        mult *= 60
    return total


def parse_ranges(args):
    """['1:20-1:45', 'i', 'od', '2:00', 'do', '2:10'] → [(80, 105), (120, 130)]"""
    text = " ".join(args).lower()
    text = text.replace("–", "-").replace("—", "-").replace("−", "-")
    text = re.sub(r"\s*-\s*", "-", text)
    res = []
    for m in RANGE.finditer(text):
        a, b = parse_time(m.group(1)), parse_time(m.group(2))
        if b <= a:
            raise ValueError(f"kraj mora biti iza početka: '{m.group(0)}'")
        res.append((a, b))
    rest = RANGE.sub(" ", text)
    rest = re.sub(r"\b(od|do|i|te|dio|dijela)\b|[,;]", " ", rest).strip()
    if rest:
        raise ValueError(f"ne razumijem '{rest}' (primjer: 1:20-1:45 ili od 1:20 do 1:45)")
    if not res:
        raise ValueError("nema vremena (primjer: 1:20-1:45)")
    return res


# ---------------------------------------------------------------- vremenska crta gotovog videa
def segment_of(words, edit):
    owner = {}
    starts = word_starts(words)
    for seg in edit["odsjecci"]:
        for i in words_in(words, seg["od"], seg["do"], starts):
            owner.setdefault(i, seg["id"])
    return owner


def timeline(words, edit, pj):
    """Riječi koje su u gotovom videu: [{i, s, e, t, seg}] s vremenima gotovog videa (nakon brzine)."""
    st = resolve_style(edit)
    speed = float(edit.get("brzina") or 1.0)
    cuts, kept, total = build_cuts(words, edit, st, pj["fps"], pj["duration"])
    owner = segment_of(words, edit)
    starts = [c["a"] for c in cuts]
    out = []
    for item in kept:
        if isinstance(item[0], list):
            idxs, tokens = item
            pairs = [(i, " ".join(tokens) if k == 0 else "") for k, i in enumerate(idxs)]
        else:
            pairs = [item]
        for i, tok in pairs:
            s, e = rijec_out(words[i]["s"], words[i]["e"], cuts, starts)
            if s is None or e is None:
                continue
            out.append({"i": i, "s": s / speed, "e": e / speed, "t": tok, "seg": owner.get(i)})
    out.sort(key=lambda w: w["s"])
    # M16.2b: riječ nulte duljine na granici dvaju odsječaka (whisper „je učinjen" 141,03–141,03) words_in stavi u
    # oba, pa je bila u popisu dvaput — skrati je tada vidio dvije misli i rezao usred rečenice. Jednom, s tekstom.
    prvi, uniq = {}, []
    for w in out:
        p = prvi.get(w["i"])
        if p is None:
            prvi[w["i"]] = w
            uniq.append(w)
        elif not p["t"] and w["t"]:
            p["t"] = w["t"]
    out = uniq
    r = spica.raspored(edit, cuts, speed, pj["fps"], total / speed, spica_rijeci(words, edit, kept, cuts))
    if r:  # vremena kao u videu koji korisnik gleda (sa špicom)
        for w in out:
            w["s"], w["e"] = spica.u_konacno(w["s"], r), spica.u_konacno(w["e"], r)
        return out, r["ukupno"]
    return out, total / speed


def spica_rijeci(words, edit, kept, cuts):
    if not spica.aktivna(edit):
        return None
    from render import out_words
    return out_words(words, kept, cuts, set())


def spica_of(words, edit, pj):
    st = resolve_style(edit)
    speed = float(edit.get("brzina") or 1.0)
    cuts, kept, total = build_cuts(words, edit, st, pj["fps"], pj["duration"])
    return spica.raspored(edit, cuts, speed, pj["fps"], total / speed, spica_rijeci(words, edit, kept, cuts))


def song_timeline(words, edit, pj):
    """Zadržane pjesme u gotovom videu: [{id, s, e, od, do}] (s/e vrijeme gotovog videa nakon brzine)."""
    st = resolve_style(edit)
    speed = float(edit.get("brzina") or 1.0)
    cuts, kept, total = build_cuts(words, edit, st, pj["fps"], pj["duration"])
    r = spica.raspored(edit, cuts, speed, pj["fps"], total / speed, spica_rijeci(words, edit, kept, cuts))
    res = []
    for n in edit.get("nastupi") or []:
        if not n.get("zadrzi", True):
            continue
        spans = song_out_spans({"nastupi": [dict(n, zadrzi=True)]}, cuts)
        if spans:
            res.append({"id": n["id"], "s": spica.u_konacno(spans[0][0] / speed, r),
                        "e": spica.u_konacno(spans[-1][1] / speed, r),
                        "od": float(n["od"]), "do": float(n["do"])})
    return res


def out_to_source(t, cuts, speed=1.0):
    """Vrijeme gotovog videa → vrijeme izvornog videa (None ako ga nema)."""
    t *= speed
    for c in cuts:
        if c["o"] - 1e-6 <= t <= c["o"] + (c["b"] - c["a"]) + 1e-6:
            return c["a"] + t - c["o"]
    return None


def set_songs(edit, ids, zadrzi, label):
    """Uključi/isključi cijele pjesme; vrati id-eve koji su se promijenili."""
    changed = []
    for n in edit.get("nastupi") or []:
        if n["id"] in ids and n.get("zadrzi", True) != zadrzi:
            n["zadrzi"] = zadrzi
            n["napomena"] = label
            changed.append(n["id"])
    return changed


def song_ids(edit, spec):
    """'P1' / 'P1,P3' / 'sve' → popis postojećih id-eva pjesama."""
    have = [n["id"] for n in edit.get("nastupi") or []]
    if not have:
        die("u ovom projektu nema pjesama (python nastupi.py projekt)")
    if spec.strip().lower() in ("sve", "svi", "all"):
        return have
    ids = [x.strip().upper() for x in spec.split(",") if x.strip()]
    ids = [x if x.startswith("P") else f"P{x}" for x in ids]
    bad = [x for x in ids if x not in have]
    if bad:
        die(f"nema pjesme {bad[0]} (postoje: {', '.join(have)})")
    return ids


def source_spans(words, idxs):
    """Indeksi riječi za izbaciti → dijelovi izvornog videa, granice u pauzama između riječi."""
    idxs = sorted(set(idxs))
    groups = []
    for i in idxs:
        if groups and i == groups[-1][-1] + 1:
            groups[-1].append(i)
        else:
            groups.append([i])
    spans = []
    for g in groups:
        first, last = words[g[0]], words[g[-1]]
        if g[0] > 0:
            od = first["s"] - min(0.3, max(first["s"] - words[g[0] - 1]["e"], 0) / 2)
        else:
            od = max(first["s"] - 0.3, 0.0)
        if g[-1] + 1 < len(words):
            do = last["e"] + min(0.3, max(words[g[-1] + 1]["s"] - last["e"], 0) / 2)
        else:
            do = last["e"] + 0.3
        spans.append((round(od, 3), round(do, 3), g))
    return spans


def n_rijeci(n):
    return f"{n} riječ" if n % 10 == 1 and n % 100 != 11 else f"{n} riječi"


def excerpt(ws, n=4):
    toks = [w["t"] for w in ws if w["t"]]
    if len(toks) <= 2 * n:
        return " ".join(toks)
    return " ".join(toks[:n]) + " … " + " ".join(toks[-n:])


# ---------------------------------------------------------------- povijest (za "vrati")
def save_history(proj, naredba, extra=None):
    """Spremi trenutni edit.json u povijest/ prije naredbe. `extra` (npr. koju verziju korisnik gleda)
    sprema se pod ključem "_shofe" i vraća se kod `vrati`, ali ne ide natrag u edit.json."""
    hist = proj / "povijest"
    hist.mkdir(exist_ok=True)
    nums = [int(m.group(1)) for p in hist.glob("*.json") if (m := re.match(r"(\d+)", p.stem))]
    n = max(nums, default=0) + 1
    slug = re.sub(r"[^\w]+", "_", naredba, flags=re.UNICODE).strip("_")[:40]
    dst = hist / f"{n:03d}_{slug}.json"
    if extra:
        data = load_json(proj / "edit.json")
        data["_shofe"] = extra
        save_json(dst, data)
    else:
        shutil.copy2(proj / "edit.json", dst)


def undo(proj):
    hist = proj / "povijest"
    files = sorted(hist.glob("*.json"), key=lambda p: int(re.match(r"(\d+)", p.stem).group(1))) if hist.exists() else []
    if not files:
        die("nema ništa za vratiti (povijest je prazna)")
    last = files[-1]
    data = load_json(last)
    extra = data.pop("_shofe", None)
    save_json(proj / "edit.json", data)
    if extra and "gledano" in extra:
        verzije.set_viewed(proj, extra["gledano"])
    last.unlink()
    label = last.stem.split("_", 1)[1].replace("_", " ") if "_" in last.stem else last.stem
    print(f"Vraćeno stanje prije naredbe: {label}")
    print(f"Preostalo koraka za vratiti: {len(files) - 1}")


# ---------------------------------------------------------------- po sadržaju
def corrected_forms(words, edit):
    """Claudeovi ispravci teksta iz edit.json po riječi (da citat iz ispravljenog teksta isto radi)."""
    alt = {}
    for seg in edit["odsjecci"]:
        idx = [i for i, w in enumerate(words) if w["s"] >= seg["od"] - 0.01 and w["e"] <= seg["do"] + 0.01]
        toks = (seg.get("tekst") or "").split()
        if not idx or not toks:
            continue
        for t, o in zip(toks, align_tokens(toks, [words[i]["w"] for i in idx])):
            alt.setdefault(idx[o], []).append(t)
    return alt


def transkript(words, edit, pj, naredba="makni", u_videu=None):
    """Transkript za citate: kad se citat ponavlja, prednost ima pojava u videu (makni/zadrži/skrati) — izbačeni
    ponovljeni pokušaj s istim tekstom ne traži --pojava; kod `dodaj` prednost ima ono što NIJE u videu."""
    if u_videu is None:
        u_videu = {w["i"] for w in timeline(words, edit, pj)[0]}
    if naredba == "dodaj":
        return sadrzaj.Transkript(words, corrected_forms(words, edit),
                                  set(range(len(words))) - set(u_videu), "već je u videu")
    return sadrzaj.Transkript(words, corrected_forms(words, edit), u_videu, "nije u videu")


def select(words, edit, proj, a, pj=None, naredba="makni", u_videu=None):
    """Odabir riječi po sadržaju → (indeksi, opis). Više odabira se zbraja."""
    if pj is not None:
        tr = transkript(words, edit, pj, naredba, u_videu)
    else:
        tr = sadrzaj.Transkript(words, corrected_forms(words, edit))
    sel, opis = [], []
    if a.od:
        i, j = sadrzaj.by_quote(tr, a.od, a.do, a.pojava)
        sel += range(i, j + 1)
        opis.append(f"„{a.od}“" + (f" … „{a.do}“" if a.do else ""))
    elif a.do:
        raise sadrzaj.Greska("--do ide uz --od (početak citata)")
    if a.rijeci:
        nums = sadrzaj.parse_nums(a.rijeci, "riječ")
        bad = [n for n in nums if n >= len(words)]
        if bad:
            raise sadrzaj.Greska(f"nema riječi #{bad[0]} (riječi su 0–{len(words) - 1})")
        sel += nums
        opis.append(f"riječi {a.rijeci}")
    if a.odsjecak:
        sel += sadrzaj.by_segments(words, edit, a.odsjecak)
        opis.append(f"odsječak {a.odsjecak}")
    if a.tema:
        an = load_json(proj / "analiza.json") if (proj / "analiza.json").exists() else None
        got, t = sadrzaj.by_topic(words, an, a.tema)
        sel += got
        opis.append(f"tema „{t.get('naslov', '')}“")
    sel = sorted(set(sel))
    if not sel:
        raise sadrzaj.Greska("odabrani dio nema riječi")
    if a.cijele_recenice:
        full = set()
        for g in groups_of(sel):
            lo, hi = sadrzaj.sentence_bounds(words, g[0], g[-1])
            full.update(range(lo, hi + 1))
        sel = sorted(full)
    return sel, ", ".join(opis)


def groups_of(idxs):
    groups = []
    for i in sorted(set(idxs)):
        if groups and i == groups[-1][-1] + 1:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


def segment_ids_of(words, edit, i):
    w = words[i]
    return [s["id"] for s in edit["odsjecci"] if w["s"] >= s["od"] - 0.01 and w["e"] <= s["do"] + 0.01]


def apply_target(words, edit, pj, target, label_cmd):
    """Novi edit.json u kojem gotovi video ima točno riječi iz `target` (osim poštapalica iz `izbaci`).

    Riječi koje se vraćaju: njihov odsječak dobiva zadrzi=true, a izrezi koji ih pokrivaju se skrate.
    Riječi koje odlaze: novi izrezi (vrijeme izvornog videa), kao kod naredbi po vremenu.
    """
    target = set(target)
    e2 = copy.deepcopy(edit)
    n = max((r.get("n", 0) for r in edit.get("izrezi") or []), default=0) + 1
    # 1) izrezi ne smiju pokrivati riječi koje trebaju ostati
    izrezi = []
    for r in e2.get("izrezi") or []:
        inside = [i for i, w in enumerate(words) if r["od"] <= (w["s"] + w["e"]) / 2 < r["do"]]
        if not any(i in target for i in inside):
            izrezi.append(r)
            continue
        for od, do, g in source_spans(words, [i for i in inside if i not in target]):
            izrezi.append(dict(r, od=od, do=do, tekst=excerpt([{"t": words[i]["w"]} for i in g], 3)))
    e2["izrezi"] = izrezi
    # 2) odsječci s riječima koje trebaju ostati moraju biti uključeni
    bez = []
    for i in sorted(target):
        ids = segment_ids_of(words, e2, i)
        if not ids:
            bez.append(i)
        for s in e2["odsjecci"]:
            if s["id"] in ids and not s.get("zadrzi", True):
                s["zadrzi"] = True
                s["napomena"] = (s.get("napomena", "") + f" | vraćeno [{n}]").strip(" |")
    # 3) sve ostalo van
    tl, _ = timeline(words, e2, pj)
    remove = [w["i"] for w in tl if w["i"] not in target]
    by_i = {w["i"]: w for w in tl}
    for od, do, g in source_spans(words, remove):
        e2["izrezi"].append({"od": od, "do": do, "n": n, "naredba": label_cmd,
                             "tekst": excerpt([by_i[i] for i in g if i in by_i], 3)})
    if not e2["izrezi"]:
        e2.pop("izrezi")
    return e2, bez


def cmd_trazi(words, edit, pj, ref, label, query, proj):
    tr = sadrzaj.Transkript(words, corrected_forms(words, edit))
    hits = tr.find(query)
    if not hits:  # cijeli citat nije pronađen → svaka riječ posebno
        for t in sadrzaj.tokens(query):
            hits += tr.find(t)
        hits = sorted(set(hits))
    if not hits:
        sug = tr.nearest(query)
        print(f"„{query}“ nije pronađeno." + (" Najsličnije:\n  " + "\n  ".join(sug) if sug else ""))
        return
    ref_t = {w["i"]: w["s"] for w in timeline(words, ref, pj)[0]}
    cur = {w["i"] for w in timeline(words, edit, pj)[0]}
    print(f"„{query}“: {len(hits)} pojava. Vrijeme u videu prema: {label}")
    for a, b, _ in hits:
        vid = f"video {fmt_time(ref_t[a])}" if a in ref_t else "video —   "
        state = "" if a in cur else "  (nije u videu)"
        seg = ",".join(f"#{x}" for x in segment_ids_of(words, edit, a))
        print(f"  riječ {a:<5} izvor {fmt_time(words[a]['s'])}  {vid}  {seg:<5} {tr.context(a, b)}{state}")
    print(f"Za rez: python uredi.py {proj.name} makni --od \"…\" --do \"…\"  (ili --rijeci {hits[0][0]}-…)")


def provjeri_hook(edit, tl):
    """M26.3: naredba je promijenila što se u videu kaže, a `hook` i `naglasi` su ostali od prije („Klima čista u 2
    koraka“, a drugi korak je izrezan) → retci koji Claudea podsjete. Bez hooka i naglasaka ništa."""
    out = []
    hook = " ".join(str(edit.get("hook") or "").split())
    if hook:
        out.append(f"Provjeri hook „{hook}“: stoji li i za ono što je sad u videu (broj koraka, najava izrezanog)? "
                   "Ako ne, promijeni ga u edit.json i reci to korisniku.")
    cuje = set(sadrzaj.tokens(" ".join(w["t"] for w in tl if w["t"])))
    nema = [n for n in edit.get("naglasi") or [] if not set(sadrzaj.tokens(str(n))) & cuje]
    if nema:
        out.append(f"Naglašenih riječi više nema u videu: {', '.join(map(str, nema))} (naglasi u edit.json)")
    return out


def cmd_sadrzaj(proj, naredba, words, edit, pj, a):
    cur_tl, cur_dur = timeline(words, edit, pj)
    cur = [w["i"] for w in cur_tl]
    cur_set = set(cur)
    try:
        sel, opis = select(words, edit, proj, a, pj, naredba, cur_set)
    except sadrzaj.Greska as e:
        die(str(e))
    sel_set = set(sel)
    izvan = []  # „zadrži": riječi odabira koje nisu u videu (pokušaji, poštapalice, ranije izrezano) ostaju van
    if naredba == "makni":
        target = [i for i in cur if i not in sel_set]
        changed = [i for i in sel if i in cur_set]
        if not changed:
            print(f"Ništa za promijeniti: {opis} već nije u videu.")
            return
    elif naredba == "zadrzi":
        # „zadrži samo dio" sužava video: ono što je plan.py ili ranija naredba izbacila unutar dijela ne vraća se
        # (za to je `dodaj`). Samo kad ništa od odabira nije u videu, korisnik očito želi baš taj dio → vraća se.
        target = [i for i in sel if i in cur_set] or sel
        izvan = [i for i in sel if i not in cur_set] if len(target) < len(sel) else []
        changed = [i for i in cur if i not in sel_set] + [i for i in target if i not in cur_set]
    else:  # dodaj
        target = sorted(cur_set | sel_set)
        changed = [i for i in sel if i not in cur_set]
        if not changed:
            print(f"Ništa za promijeniti: {opis} je već u videu.")
            return
    label_cmd = f"{naredba} {opis}"
    edit2, bez = apply_target(words, edit, pj, target, label_cmd)
    # pjesme: cijele unutar odabira idu s odabirom (makni/dodaj); kod „zadrži" ostaju samo one u odabiru
    lo, hi = words[sel[0]]["s"], words[sel[-1]]["e"]
    inside = [n["id"] for n in edit2.get("nastupi") or [] if n["od"] >= lo - 1.0 and n["do"] <= hi + 1.0]
    if naredba == "makni":
        song_msg = set_songs(edit2, inside, False, label_cmd)
    elif naredba == "dodaj":
        song_msg = set_songs(edit2, inside, True, label_cmd)
    else:
        song_msg = set_songs(edit2, [n["id"] for n in edit2.get("nastupi") or [] if n["id"] not in inside],
                             False, label_cmd)
    new_tl, new_dur = timeline(words, edit2, pj)
    new_set = {w["i"] for w in new_tl}
    by_i = {w["i"]: w for w in cur_tl}
    disp = lambda i: by_i.get(i, {"t": words[i]["w"]})  # noqa: E731
    gone = [i for i in cur if i not in new_set]
    added = [i for i in sorted(new_set) if i not in cur_set]

    print(f"Odabrano ({opis}): izvor {fmt_time(words[sel[0]]['s'])}-{fmt_time(words[sel[-1]]['e'])}, "
          f"{n_rijeci(len(sel))}: „{excerpt([disp(i) for i in sel], 6)}“")
    for g in groups_of(gone):
        print(f"  van:   video {fmt_time(by_i[g[0]]['s'])}-{fmt_time(by_i[g[-1]]['e'])}  „{excerpt([by_i[i] for i in g], 5)}“")
    new_by = {w["i"]: w for w in new_tl}
    for g in groups_of(added):
        print(f"  vraća: video {fmt_time(new_by[g[0]]['s'])}-{fmt_time(new_by[g[-1]]['e'])}  „{excerpt([new_by[i] for i in g], 5)}“")
    if izvan:
        rr = ",".join(f"{g[0]}-{g[-1]}" if len(g) > 1 else f"{g[0]}" for g in groups_of(izvan))
        print(f"  napomena: {n_rijeci(len(izvan))} iz odabira nije bilo u videu (izbačeni pokušaji, poštapalice, "
              f"ranije izrezano) — ostaju van; vratiti ih: dodaj --rijeci {rr}")
    elif naredba == "zadrzi" and not any(i in cur_set for i in sel):
        print("  napomena: ništa od odabira nije bilo u videu — vraćen je cijeli odabrani dio")
    for i in bez:
        print(f"  napomena: riječ „{words[i]['w']}“ nije ni u jednom odsječku (od/do su skraćeni) — proširi odsječak ručno")
    edges = target if naredba == "zadrzi" else sel if naredba != "makni" else [i for i in sel if i in cur_set]
    # susjed odabira u videu (makni / zadrži: video prije naredbe, dodaj: video poslije), ne riječ izbačenog pokušaja
    red = [w["i"] for w in (new_tl if naredba == "dodaj" else cur_tl)]
    for note in sadrzaj.edge_notes(words, edges, red):
        print(f"  napomena: odabir {note} — ako je to cijela misao, dodaj --cijele-recenice")
    for sid in song_msg:
        n = next(x for x in edit2["nastupi"] if x["id"] == sid)
        print(f"  pjesma {sid} ({fmt_time(n['od'])}-{fmt_time(n['do'])}): {'ostaje' if n['zadrzi'] else 'ide van'} cijela")
    print(f"Trajanje: {fmt_time(cur_dur)} → {fmt_time(new_dur)} ({new_dur - cur_dur:+.1f} s)")
    if new_dur <= 0.1:
        die("nakon ovoga u videu ne bi ostalo ništa")
    if a.proba:
        print("(proba: edit.json nije promijenjen)")
        return
    save_history(proj, label_cmd)
    save_json(proj / "edit.json", edit2)
    print(f"Upisano u edit.json. Poništi: python uredi.py {proj.name} vrati")
    print(*provjeri_hook(edit2, new_tl), f"Sljedeće: python render.py {proj.name} --kadar ... ili render", sep="\n")


# ---------------------------------------------------------------- skrati na N sekundi
def parse_target(args, cur_dur):
    """['60'] | ['1:00'] | ['na', '60'] | ['za', '15'] → ciljno trajanje u sekundama."""
    text = " ".join(args).lower().replace("sekundi", "").replace("sek", "").strip()
    m = re.fullmatch(rf"(na|za)?\s*({TIME})", text)
    if not m:
        raise ValueError(f"ne razumijem trajanje '{' '.join(args)}' (primjer: skrati 60, skrati 1:00, skrati za 15)")
    t = parse_time(m.group(2))
    if m.group(1) == "za":
        t = cur_dur - t
    if t <= 0:
        raise ValueError("ciljno trajanje mora biti veće od nule")
    return t


def _quote_thoughts(words, edit, misli, quotes, what, u_videu=None):
    """Citati → brojevi misli koje ih sadrže (prednost: pojava u videu)."""
    if not quotes:
        return set()
    if u_videu is None:
        u_videu = {i for m in misli for i in m.idx}
    tr = sadrzaj.Transkript(words, corrected_forms(words, edit), u_videu, "nije u videu")
    out = set()
    for q in quotes:
        i, j = sadrzaj.by_quote(tr, q)
        hit = {m.n for m in misli if set(m.idx) & set(range(i, j + 1))}
        if not hit:
            raise sadrzaj.Greska(f"{what} „{q}“: taj dio već nije u videu")
        out |= hit
    return out


def cmd_skrati(proj, words, edit, pj, a):
    cur_tl, cur_dur = timeline(words, edit, pj)
    if not cur_tl:
        die("u videu nema govora")
    if not a.vremena:
        die("na koliko? primjer: python uredi.py projekt skrati 60  (ili 1:00, ili: skrati za 15)")
    try:
        N = parse_target(a.vremena, cur_dur)
    except ValueError as e:
        die(str(e))
    if cur_dur <= N + 1e-3:
        print(f"Video već traje {fmt_time(cur_dur)}, što je unutar {fmt_time(N)}. Ništa za skratiti.")
        return
    songs = song_timeline(words, edit, pj)
    if songs:
        tot = sum(sg["e"] - sg["s"] for sg in songs)
        ids = ",".join(sg["id"] for sg in songs)
        print(f"Pjesme {ids} ({fmt_time(tot)}) ostaju cijele; skraćuje se samo govor. "
              f"Bez pjesme: python uredi.py {proj.name} makni --nastup {songs[0]['id']}")
        if tot >= N:
            die(f"same pjesme traju {fmt_time(tot)}, dulje od {fmt_time(N)}: prvo makni pjesmu (--nastup) pa skrati")
    speed = float(edit.get("brzina") or 1.0)
    pre, post = resolve_style(edit).get("rezanje", [0.05, 0.12])
    misli, lanci = sk.build_thoughts(words, sorted(w["i"] for w in cur_tl), pre + post)
    sk.uz_smijeh(misli, words, smijeh.iz_edita(edit), post)   # M16.3c: smijeh iza misli ide s njom
    an = load_json(proj / "analiza.json") if (proj / "analiza.json").exists() else None
    try:
        ocjene = sk.parse_ocjene(a.ocjene, len(misli))
        obavezno = _quote_thoughts(words, edit, misli, a.obavezno, "obavezno")
        nebitno = _quote_thoughts(words, edit, misli, a.nebitno, "nebitno")
        nastavci = sk.parse_nastavci(a.nastavak, len(misli))
        zajedno = sk.parse_zajedno(a.zajedno, len(misli))
        samostalno = sk.parse_samostalno(a.samostalno, len(misli))
        if samostalno & nastavci:
            raise sadrzaj.Greska(f"misao #{min(samostalno & nastavci)} je i --nastavak i --samostalno")
    except sadrzaj.Greska as e:
        die(str(e))
    lanci = sk.povezi(misli, lanci, nastavci, zajedno, samostalno)
    sk.score(misli, words, an, ocjene, obavezno, nebitno)

    # procjena trajanja misli nije točna do okvira (rubovi rezova, spojeni rezovi) → proračun se
    # podešava dok pravo trajanje gotovog videa ne bude tik ispod cilja
    budget = max(N - sum(sg["e"] - sg["s"] for sg in songs), 0.5) * speed  # pjesme ostaju cijele
    lo_b, hi_b = 0.0, float("inf")
    tol = max(0.5, 0.01 * N)   # gotovo: N - tol ≤ trajanje ≤ N
    # M16.1c: ciljaj sredinu tog prozora, ne sam N — inače se odozgo prilazi koracima od 0,1 s (trajanje je
    # stepenasto u proračunu) i 10 pokušaja ostane tik iznad N (600,1 s), pa pobijedi prvi, prekratki (560 s)
    aim = N - tol / 2
    best, seen = None, {}
    for _ in range(10):
        keep = sk.choose(misli, lanci, budget)
        if not keep:
            lo_b = budget
            if hi_b == float("inf"):
                break
            budget = (lo_b + hi_b) / 2
            continue
        key = frozenset(keep)
        if key not in seen:
            target = sorted(i for k in keep for i in misli[k].idx)
            e2, _ = apply_target(words, edit, pj, target, f"skrati na {fmt_time(N)}")
            seen[key] = (e2, timeline(words, e2, pj)[1])
        e2, dur = seen[key]
        if dur <= N + 1e-3:
            if best is None or dur > best[2]:
                best = (keep, e2, dur)
            if N - dur <= tol:
                break
            lo_b = budget
        else:
            hi_b = budget
        nxt = budget * aim / max(dur, 0.1)
        if not lo_b < nxt < hi_b:
            nxt = (lo_b + hi_b) / 2 if hi_b < float("inf") else budget * 1.1
        if abs(nxt - budget) < 0.05:
            break
        budget = nxt
    if best is None:
        need = sum(m.trajanje for m in misli if m.obavezno) / speed
        if obavezno and need > N:
            die(f"obavezni dijelovi sami traju ~{need:.0f} s, više od {N:.0f} s")
        shortest = min(m.trajanje for m in misli) / speed
        die(f"u {fmt_time(N)} ne stane ni jedna cijela misao (najkraća ima ~{shortest:.1f} s)")
    keep, edit2, new_dur = best

    dep = {k for lanac in lanci for k in lanac[1:]}
    vt = {w["i"]: w["s"] for w in cur_tl}
    za = " ".join(a.vremena).lower().startswith("za")
    naslov = f"Skrati za {fmt_time(cur_dur - N)} (na {fmt_time(N)})" if za else f"Skrati na {fmt_time(N)}"
    print(f"{naslov}: {len(misli)} misli u videu ({fmt_time(cur_dur)}). "
          f"Vrijeme u trenutnom videu; važnost 1–5; X = ide van; ^ = ne može bez prethodne; "
          f"= = ostaje ili ide zajedno s prethodnom.")
    for k, m in enumerate(misli):
        mark = "   " if k in keep else " X "
        link = "=" if k and misli[k - 1].uz_sljedecu else ("^" if k in dep else " ")
        txt = m.tekst if len(m.tekst) <= 70 else m.tekst[:67] + "…"
        why = f" ({', '.join(m.razlog)})" if m.razlog else ""
        print(f"{mark}#{m.n:<3}{link} {fmt_time(vt[m.idx[0]])}  {(m.do - m.od) / speed:4.1f}s  {m.vaznost:.1f}{why}  {txt}")
    out = [m for k, m in enumerate(misli) if k not in keep]
    print(f"Van: {len(out)} misli, {sum(m.do - m.od for m in out) / speed:.1f} s govora.")
    print(f"Trajanje: {fmt_time(cur_dur)} → {fmt_time(new_dur)} (cilj {fmt_time(N)}, {new_dur - cur_dur:+.1f} s)")
    if new_dur < N * 0.85 and N - new_dur > 3:
        print("  napomena: kraće od cilja jer se misli ne režu na pola; za više materijala daj više ocjene "
              "ili --obavezno, ili skrati na veći broj")
    if a.proba:
        print("(proba: edit.json nije promijenjen)")
        return
    save_history(proj, f"skrati na {fmt_time(N)}")
    save_json(proj / "edit.json", edit2)
    print(f"Upisano u edit.json. Poništi: python uredi.py {proj.name} vrati")
    print(*provjeri_hook(edit2, timeline(words, edit2, pj)[0]), f"Sljedeće: python render.py {proj.name}", sep="\n")


# ---------------------------------------------------------------- glavno
def reference_edit(proj, edit, a):
    """Prema kojoj verziji se čitaju vremena: ona koju korisnik gleda (zadnji render ili „vrati verziju N")."""
    if a.trenutno:
        return edit, "trenutni edit.json (sljedeći render)"
    found = verzije.found_versions(proj)
    if a.verzija is not None:
        if a.verzija not in found:
            die(f"nema verzije {a.verzija} (postoje: {', '.join(map(str, sorted(found))) or 'nijedna'})")
        return load_json(found[a.verzija]), f"reel_v{a.verzija}"
    if not found:
        return edit, "trenutni edit.json (još nije renderiran)"
    n = verzije.viewed(proj)
    why = "zadnji render" if n == max(found) else "vraćena verzija"
    return load_json(found[n]), f"reel_v{n} ({why})"


def cmd_nastup(proj, naredba, words, edit, pj, a):
    """makni/dodaj/zadrzi --nastup P1: cijela pjesma van, natrag, ili samo ona."""
    if naredba not in ("makni", "dodaj", "zadrzi"):
        die("--nastup ide uz makni, dodaj ili zadrzi")
    if a.vremena or any([a.od, a.do, a.rijeci, a.odsjecak, a.tema]):
        die("--nastup ide sam (bez vremena i citata)")
    ids = song_ids(edit, a.nastup)
    label_cmd = f"{naredba} pjesmu {','.join(ids)}"
    _, cur_dur = timeline(words, edit, pj)
    if naredba == "zadrzi":
        edit2, _ = apply_target(words, edit, pj, [], label_cmd)
        set_songs(edit2, ids, True, label_cmd)
        set_songs(edit2, [n["id"] for n in edit2.get("nastupi") or [] if n["id"] not in ids], False, label_cmd)
    else:
        edit2 = copy.deepcopy(edit)
        if not set_songs(edit2, ids, naredba == "dodaj", label_cmd):
            print(f"Ništa za promijeniti: {', '.join(ids)} {'je već u videu' if naredba == 'dodaj' else 'već nije u videu'}.")
            return
    _, new_dur = timeline(words, edit2, pj)
    for n in edit2.get("nastupi") or []:
        if n["id"] in ids:
            print(f"Pjesma {n['id']} ({fmt_time(n['od'])}-{fmt_time(n['do'])}"
                  + (f", „{n['naziv']}“" if n.get("naziv") else "") + f"): {'ostaje' if n['zadrzi'] else 'ide van'} cijela")
    print(f"Trajanje: {fmt_time(cur_dur)} → {fmt_time(new_dur)} ({new_dur - cur_dur:+.1f} s)")
    if new_dur <= 0.1:
        die("nakon ovoga u videu ne bi ostalo ništa")
    if a.proba:
        print("(proba: edit.json nije promijenjen)")
        return
    save_history(proj, label_cmd)
    save_json(proj / "edit.json", edit2)
    print(f"Upisano u edit.json. Poništi: python uredi.py {proj.name} vrati")


def cmd_popis(words, edit, pj, label):
    tl, dur = timeline(words, edit, pj)
    print(f"Gotovi video prema: {label}, trajanje {fmt_time(dur)}")
    rows, cur = [], None
    for w in tl:
        if cur is None or w["seg"] != cur["seg"] or w["s"] - cur["e"] > 0.6:
            cur = {"seg": w["seg"], "s": w["s"], "e": w["e"], "ws": []}
            rows.append(cur)
        cur["e"] = w["e"]
        cur["ws"].append(w)
    for sg in song_timeline(words, edit, pj):
        rows.append({"s": sg["s"], "e": sg["e"], "pjesma": sg["id"]})
    sr = spica_of(words, edit, pj)
    if sr:
        if sr["uvod"]:
            rows.append({"s": sr["at"], "e": sr["at"] + sr["uvod"], "spica": "UVODNA ŠPICA"})
        if sr["odjava"]:
            rows.append({"s": sr["ukupno"] - sr["odjava"], "e": sr["ukupno"], "spica": "ODJAVNA ŠPICA"})
    rows.sort(key=lambda r: r["s"])
    for r in rows:
        if r.get("spica"):
            print(f"  {fmt_time(r['s'])}-{fmt_time(r['e'])}  ▶ {r['spica']} (spica.py)")
            continue
        if r.get("pjesma"):
            print(f"  {fmt_time(r['s'])}-{fmt_time(r['e'])}  ♪ PJESMA {r['pjesma']} (ide cijela)")
            continue
        sid = f"#{r['seg']}" if r["seg"] is not None else ""
        print(f"  {fmt_time(r['s'])}-{fmt_time(r['e'])}  {sid:<4} {' '.join(w['t'] for w in r['ws'] if w['t'])}")
    out_songs = [n for n in edit.get("nastupi") or [] if not n.get("zadrzi", True)]
    for n in out_songs:
        print(f"  (izbačena pjesma {n['id']}: izvor {fmt_time(n['od'])}-{fmt_time(n['do'])}; vrati: dodaj --nastup {n['id']})")
    iz = edit.get("izrezi") or []
    if iz:
        print("\nIzrezano naredbama (makni/zadrži; vrijeme izvornog videa):")
        for r in iz:
            print(f"  [{r.get('n', '?')}] {fmt_time(r['od'])}-{fmt_time(r['do'])}  {r.get('naredba', '')}  „{r.get('tekst', '')}“")


def main():
    ap = argparse.ArgumentParser(description="Montaža po naredbi s vremenima iz gotovog videa")
    ap.add_argument("projekt")
    ap.add_argument("naredba", help="makni | zadrzi | dodaj | trazi | skrati | popis | vrati")
    ap.add_argument("vremena", nargs="*",
                    help="npr. 1:20-1:45 (vrijeme u gotovom videu); za trazi: riječi; za skrati: 60 / 1:00 / za 15")
    g = ap.add_argument_group("po sadržaju (umjesto vremena)")
    g.add_argument("--od", help="doslovni citat iz transkripta: početak dijela (ili cijeli dio bez --do)")
    g.add_argument("--do", help="doslovni citat: kraj dijela (traži se iza --od)")
    g.add_argument("--pojava", type=int, default=None, help="koja pojava citata --od, ako ih ima više (1, 2, …)")
    g.add_argument("--rijeci", help="brojevi riječi iz 'trazi', npr. 40-62 ili 40-62,70")
    g.add_argument("--odsjecak", help="brojevi odsječaka iz transcript.txt, npr. 5 ili 5-7,9")
    g.add_argument("--tema", help="tema iz analiza.json: broj ili riječi iz naslova")
    g.add_argument("--cijele-recenice", action="store_true", help="proširi odabir na cijele rečenice")
    k = ap.add_argument_group("skrati")
    k.add_argument("--ocjene", help="Claudeove ocjene važnosti misli, npr. \"3:5,7-9:1\" (misao:1–5)")
    k.add_argument("--obavezno", action="append", default=[], help="citat koji mora ostati (može više puta)")
    k.add_argument("--nebitno", action="append", default=[], help="citat koji prvi ide van (može više puta)")
    k.add_argument("--nastavak", action="append", default=[],
                   help="misli koje ne smiju ostati bez prethodne, npr. \"8,12\" (Claude, iz popisa --proba)")
    k.add_argument("--samostalno", action="append", default=[],
                   help="misli s ^ koje ipak smiju ostati same, npr. \"10\" (^ je bio kriv)")
    k.add_argument("--zajedno", action="append", default=[],
                   help="misli koje ostaju ili idu zajedno, npr. \"7-9\" (priča od više misli)")
    p_ = ap.add_argument_group("pjesme (nastupi.py)")
    p_.add_argument("--nastup", help="cijela pjesma: P1 ili P1,P3 ili sve (uz makni, dodaj, zadrzi)")
    p_.add_argument("--u-pjesmi", action="store_true",
                    help="dopusti rez unutar pjesme (samo na izričit zahtjev; inače se pjesma ne reže iznutra)")
    ap.add_argument("--verzija", type=int, default=None, help="vremena iz reel_vN (zadano: zadnji render)")
    ap.add_argument("--trenutno", action="store_true", help="vremena prema trenutnom edit.json")
    ap.add_argument("--proba", action="store_true", help="samo pokaži što bi se promijenilo")
    a = ap.parse_args()

    proj = Path(a.projekt).resolve()
    for f in ("project.json", "transcript.json", "edit.json"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    naredba = NAREDBE.get(a.naredba.lower())
    if not naredba:
        die(f"nepoznata naredba '{a.naredba}' (makni, zadrzi, dodaj, trazi, skrati, popis, vrati)")
    if naredba == "vrati":
        undo(proj)
        return
    pj = load_json(proj / "project.json")
    words = load_json(proj / "transcript.json")["words"]
    edit = load_json(proj / "edit.json")
    smijeh.dopuni_edit(proj, edit)   # M16.3c: kao render (stari edit.json bez "smijeh")
    ref, label = reference_edit(proj, edit, a)
    content = any([a.od, a.do, a.rijeci, a.odsjecak, a.tema])
    if naredba == "skrati":
        if content:
            die("skrati ne ide uz --od/--rijeci/--odsjecak/--tema (za to: makni); za dijelove koji moraju "
                "ostati koristi --obavezno \"citat\"")
        cmd_skrati(proj, words, edit, pj, a)
        return
    if a.nastup:
        cmd_nastup(proj, naredba, words, edit, pj, a)
        return
    if naredba == "trazi":
        if not a.vremena:
            die("što tražiti? primjer: python uredi.py projekt trazi cijena")
        cmd_trazi(words, edit, pj, ref, label, " ".join(a.vremena), proj)
        return
    if content:
        if naredba not in ("makni", "zadrzi", "dodaj"):
            die("--od/--rijeci/--odsjecak/--tema idu uz makni, zadrzi ili dodaj")
        if a.vremena:
            # M27.1b: --od “Prvo koliko” u PowerShellu 5.1 stigne kao --od Prvo + višak 'koliko' (u vremena)
            rijeci = [v for v in a.vremena if not re.fullmatch(r"[\d:.,\-–]+", v)]
            import ljuska
            die("navedi ili vremena ili sadržaj (--od/--rijeci/--odsjecak/--tema), ne oboje"
                + (f". Višak riječi ({' '.join(rijeci)}) iza citata: {ljuska.SAVJET_NAVODNICI}" if rijeci else ""))
        cmd_sadrzaj(proj, naredba, words, edit, pj, a)
        return
    if naredba == "dodaj":
        die("dodaj radi po sadržaju: --od \"citat\" [--do \"citat\"], --odsjecak N, --rijeci a-b ili --tema")
    if naredba == "popis":
        cmd_popis(words, ref if (a.verzija is not None) else edit, pj,
                  label if a.verzija is not None else "trenutni edit.json (sljedeći render)")
        return

    try:
        ranges = parse_ranges(a.vremena)
    except ValueError as e:
        die(str(e))
    ref_tl, ref_dur = timeline(words, ref, pj)
    cur_tl, cur_dur = timeline(words, edit, pj)
    cur_idx = {w["i"] for w in cur_tl}

    def inside(w, lo, hi):
        return lo <= (w["s"] + w["e"]) / 2 < hi

    print(f"Vremena prema: {label}, trajanje {fmt_time(ref_dur)}")
    sr = spica_of(words, ref, pj)
    for lo, hi in ranges:
        d1, d2 = spica.iz_konacnog(lo, sr)[1], spica.iz_konacnog(max(lo, hi - 0.01), sr)[1]
        if d1 and d1 == d2:
            ime = "uvodna" if d1 == "uvod" else "odjavna"
            die(f"{fmt_time(lo)}-{fmt_time(hi)} je {ime} špica. Bez nje: python spica.py {proj.name} dodaj "
                f"--{d1} nema (ili spica.py {proj.name} makni za obje)")
    for lo, hi in ranges:
        if lo >= ref_dur:
            die(f"{fmt_time(lo)} je iza kraja videa ({fmt_time(ref_dur)})")
        if hi > ref_dur + 0.5:
            print(f"  napomena: {fmt_time(hi)} je iza kraja videa, uzimam do kraja ({fmt_time(ref_dur)})")
        for t in (lo, hi):
            for w in ref_tl:
                if w["s"] < t < w["e"] and w["t"]:
                    side = "ide van" if inside(w, lo, hi) else "ostaje"
                    print(f"  napomena: {fmt_time(t)} pada usred riječi „{w['t']}“ → cijela riječ {side}")

    picked = [w for w in ref_tl if any(inside(w, lo, hi) for lo, hi in ranges)]
    # pjesme u gotovom videu: koliko ih dio pokriva (cijela ≥ 80 %, inače se ne reže iznutra)
    ref_songs = song_timeline(words, ref, pj)

    def cover(sg):
        return max(max(0.0, min(hi, sg["e"]) - max(lo, sg["s"])) for lo, hi in ranges) / max(sg["e"] - sg["s"], 1e-3)

    whole = [sg["id"] for sg in ref_songs if cover(sg) >= 0.8]
    partial = [sg for sg in ref_songs if 0 < cover(sg) < 0.8 and sg["id"] not in whole]
    label_cmd = f"{naredba} " + " ".join(f"{fmt_time(lo)}-{fmt_time(hi)}" for lo, hi in ranges)
    n = max((r.get("n", 0) for r in edit.get("izrezi") or []), default=0) + 1
    edit2 = copy.deepcopy(edit)
    in_song = []
    if naredba == "makni":
        song_ch = set_songs(edit2, whole, False, label_cmd)
        if partial and a.u_pjesmi:  # izričito: rez unutar pjesme (vrijeme izvornog videa)
            st_ = resolve_style(ref)
            rcuts, _, _ = build_cuts(words, ref, st_, pj["fps"], pj["duration"])
            sp = float(ref.get("brzina") or 1.0)
            for sg in partial:
                for lo, hi in ranges:
                    a_, b_ = max(lo, sg["s"]), min(hi, sg["e"])
                    if b_ - a_ <= 0.05:
                        continue
                    sr = spica_of(words, ref, pj)
                    a_, b_ = spica.iz_konacnog(a_, sr)[0], spica.iz_konacnog(b_ - 1e-3, sr)[0]
                    if a_ is None or b_ is None:
                        continue
                    so, sd = out_to_source(a_, rcuts, sp), out_to_source(b_, rcuts, sp)
                    if so is not None and sd is not None and sd > so:
                        in_song.append({"od": round(so, 3), "do": round(sd, 3), "n": n, "naredba": label_cmd,
                                        "u_pjesmi": True, "tekst": f"dio pjesme {sg['id']}"})
        elif partial:
            for sg in partial:
                print(f"  napomena: {fmt_time(sg['s'])}-{fmt_time(sg['e'])} je pjesma {sg['id']} — pjesma se ne reže "
                      f"iznutra, ostaje cijela. Cijela van: --nastup {sg['id']}; ipak izrezati dio: --u-pjesmi")
        if not picked and not song_ch and not in_song:
            if partial:
                die("taj dio je unutar pjesme, a pjesma se ne reže iznutra (vidi napomenu)")
            die("u tom dijelu nema govora koji bi se mogao maknuti (provjeri vremena: python uredi.py "
                f"{proj.name} popis)")
        remove = [w["i"] for w in picked if w["i"] in cur_idx]
        shown = picked
    else:  # zadrzi: ostaju pjesme koje dio pokriva barem napola
        keep_songs = [sg["id"] for sg in ref_songs if cover(sg) >= 0.5]
        song_ch = set_songs(edit2, [x["id"] for x in edit2.get("nastupi") or [] if x["id"] not in keep_songs],
                            False, label_cmd)
        for sg in partial:
            if sg["id"] in keep_songs:
                print(f"  napomena: pjesma {sg['id']} ostaje cijela ({fmt_time(sg['s'])}-{fmt_time(sg['e'])})")
        if not picked and not keep_songs:
            die("u tom dijelu nema govora; ništa ne bi ostalo")
        keep = {w["i"] for w in picked}
        remove = [w["i"] for w in cur_tl if w["i"] not in keep]
        shown = [w for w in cur_tl if w["i"] not in keep]
    if not remove and not song_ch and not in_song:
        print("Ništa za promijeniti: taj dio je već izrezan.")
        return

    by_i = {w["i"]: w for w in cur_tl}
    new = []
    for od, do, g in source_spans(words, remove):
        new.append({"od": od, "do": do, "n": n, "naredba": label_cmd,
                    "tekst": excerpt([by_i[i] for i in g if i in by_i], 3)})
    new += in_song
    if new:
        edit2["izrezi"] = list(edit.get("izrezi") or []) + new
    _, new_dur = timeline(words, edit2, pj)
    for sid in song_ch:
        x = next(v for v in edit2["nastupi"] if v["id"] == sid)
        print(f"Pjesma {sid} ({fmt_time(x['od'])}-{fmt_time(x['do'])} izvornog videa) ide van cijela")
    for r in in_song:
        print(f"Izričito izrezan dio pjesme: izvor {fmt_time(r['od'])}-{fmt_time(r['do'])}")

    if new_dur <= 0.1:
        die("nakon ovoga u videu ne bi ostalo ništa")
    if naredba == "makni":
        for lo, hi in ranges:
            part = [w for w in picked if inside(w, lo, hi)]
            if part:
                print(f"Makni {fmt_time(lo)}-{fmt_time(hi)}: stvarno {fmt_time(part[0]['s'])}-{fmt_time(part[-1]['e'])}, "
                      f"{n_rijeci(len(part))}: „{excerpt(part)}“")
    elif picked:
        print(f"Zadrži samo: „{excerpt(picked)}“ ({fmt_time(picked[0]['s'])}-{fmt_time(picked[-1]['e'])})")
        print(f"Ide van {len(shown)} riječi: „{excerpt(shown)}“")
    else:
        print(f"Zadrži samo pjesmu: {', '.join(keep_songs)}; ide van {len(shown)} riječi")
    print(f"Trajanje: {fmt_time(cur_dur)} → {fmt_time(new_dur)} (−{cur_dur - new_dur:.1f} s), rezova u izvornom videu: {len(new)}")
    if a.proba:
        print("(proba: edit.json nije promijenjen)")
        return
    save_history(proj, label_cmd)
    save_json(proj / "edit.json", edit2)
    print(f"Upisano u edit.json (izrezi, naredba [{n}]). Poništi: python uredi.py {proj.name} vrati")
    print(*provjeri_hook(edit2, timeline(words, edit2, pj)[0]),
          f"Sljedeće: python render.py {proj.name} --kadar ... ili render", sep="\n")


if __name__ == "__main__":
    izlaz_bez_prekida()  # `uredi.py … | head` ne smije prekinuti naredbu prije upisa (M16.1b2)
    sys.exit(main())
