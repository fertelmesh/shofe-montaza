"""Render odabranih isječaka u seriji (M3.3): svaki isječak iz isjecci.json → isjecci/K1_naslov.mp4.

Pozva ga `isjecci.py shofe_projekt render [K1,K3]`. Za svaki isječak napravi zaseban edit (kopija
glavnog edit.json: ispravljeni tekst, izbačene poštapalice, ponovljeni pokušaji, stil, glazba) u kojem
je sve izvan isječka izrezano, s Claudeovim hookom i naslovom isječka, i montira ga istim render.py
kao glavni video (titlovi, stil, zum, glazba, SRT, FCPXML). Glavni edit.json i verzije se ne mijenjaju.
"""
import copy
import datetime as _dt
import hashlib
import json
import re
from pathlib import Path

import smijeh
from common import STYLES_DIR, die, ffmpeg, fmt_time, load_json, run, save_json
from sadrzaj import fold

MAPA = "isjecci"
# ključevi koje isječak smije imati sam za sebe (inače vrijedi glavni edit.json)
PREUZMI = ("stil", "hook", "hook_trajanje", "naglasi", "boja", "velicina_titlova", "pozicija_titlova",
           "velika_slova", "zoom", "montaza", "boja_slike", "glazba", "glazba_glasnoca", "brzina", "traka_napretka", "titlovi",
           "titlovi_lice")


class Greska(Exception):
    pass


def slug(text, n=40):
    s = fold_keep_spaces(text or "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:n].rstrip("-")


def fold_keep_spaces(s):
    return " ".join(fold(x) for x in s.split())


def ime_datoteke(c, brzo=False):
    base = str(c["id"])
    sl = slug(c.get("naslov") or "")
    if sl:
        base += "_" + sl
    return f"{MAPA}/{base}{'_pregled' if brzo else ''}.mp4"


def granice(words, c):
    """Indeksi prve i zadnje riječi isječka u transcript.json (po `rijeci`, provjereno po vremenu)."""
    od, do = float(c["od"]), float(c["do"])
    a, b = (c.get("rijeci") or [None, None])[:2]
    ok = (isinstance(a, int) and isinstance(b, int) and 0 <= a <= b < len(words)
          and abs(words[a]["s"] - od) < 0.06 and abs(words[b]["e"] - do) < 0.06)
    if not ok:
        idx = [i for i, w in enumerate(words) if w["s"] >= od - 0.06 and w["e"] <= do + 0.06]
        if not idx:
            raise Greska(f"{c['id']}: između {fmt_time(od)} i {fmt_time(do)} nema riječi u transkriptu")
        a, b = idx[0], idx[-1]
    return a, b


PRETAPANJE_SMIJEHA = 0.5         # s: isječak koji završava smijehom utiša se na kraju (M16.3c)
PRETAPANJE_PJESME = (0.08, 1.2)   # s: isječak iz pjesme krene na udarac (kratko) i lagano se utiša na kraju


def edit_za_isjecak(base, words, c, duration, stil=None):
    """→ (edit, napomene). Sve izvan isječka ide u `izrezi`; vlastiti rezovi isječka (`izrezi` u
    isjecci.json, sekunde snimke) dodaju se; rezovi glavnog videa (uredi.py) se ne prenose.
    Isječak iz pjesme (vrsta „pjesma") je po vremenu: pjesma u editu je samo dio od–do isječka."""
    pjesma = c.get("vrsta") == "pjesma"
    e = copy.deepcopy(base)
    e.pop("spica", None)          # špica je samo za glavni video
    notes = []
    glavni = e.pop("izrezi", None) or []
    if pjesma:
        od, do = float(c["od"]), float(c["do"])
    else:
        a, b = granice(words, c)
        od, do = words[a]["s"], words[b]["e"]
    preklop = [r for r in glavni if float(r["do"]) > od and float(r["od"]) < do]
    if preklop and not pjesma:
        notes.append(f"{len(preklop)} rez(ova) iz glavnog videa (uredi.py) unutar isječka nije preneseno "
                     f"— isječak ima cijeli tekst kakav je Marko odobrio")
    # pjesme: render pjesmu uzima cijelu (izrezi je ne diraju), pa isječak smije imati samo dio pjesme unutar
    # svojih granica (prije se u isječak govora uvukla cijela pjesma iz glavnog edit.json)
    songs = []
    for n in e.get("nastupi") or []:
        lo, hi = max(od, float(n["od"])), min(do, float(n["do"]))
        if hi - lo > 0.5 and n.get("zadrzi", True) and (not pjesma or str(n.get("id")) == str(c.get("nastup"))):
            songs.append(dict(n, od=round(lo, 3), do=round(hi, 3), zadrzi=True,
                              titlovi=bool(n.get("titlovi", False))))
    if songs:
        e["nastupi"] = songs
    else:
        e.pop("nastupi", None)
    izrezi = []
    if pjesma:
        if od > 0:
            izrezi.append({"od": 0.0, "do": round(od, 3), "naredba": f"isječak {c['id']}: prije"})
        izrezi.append({"od": round(do, 3), "do": round(max(duration, words[-1]["e"] if words else 0) + 1, 3),
                       "naredba": f"isječak {c['id']}: poslije"})
        e["pretapanje_zvuka"] = list(c.get("pretapanje_zvuka") or PRETAPANJE_PJESME)
    else:
        if a > 0:
            izrezi.append({"od": 0.0, "do": round(words[a - 1]["e"], 3), "naredba": f"isječak {c['id']}: prije"})
        if b + 1 < len(words):
            izrezi.append({"od": round(words[b + 1]["s"], 3), "do": round(max(duration, words[-1]["e"]) + 1, 3),
                           "naredba": f"isječak {c['id']}: poslije"})
    for r in c.get("izrezi") or []:
        try:
            x, y = float(r["od"]), float(r["do"])
        except (KeyError, TypeError, ValueError):
            raise Greska(f"{c['id']}: 'izrezi' moraju biti [{{\"od\": s, \"do\": s}}] u sekundama snimke")
        if y > x:
            izrezi.append({"od": x, "do": y, "naredba": r.get("naredba") or f"isječak {c['id']}"})
    e["izrezi"] = izrezi
    if not pjesma and "smijeh" in e:
        # samo smijeh unutar isječka (otisak ne ovisi o smijehu drugdje); isječak koji završava smijehom
        # se na kraju kratko utiša, da rez ne presiječe smijeh naglo (M16.3c)
        e["smijeh"] = [z for z in e["smijeh"] if float(z["do"]) > od - 0.5 and float(z["od"]) <= do + smijeh.REP_POCETAK]
        sljedeca = words[b + 1]["s"] if b + 1 < len(words) else None
        if smijeh.rep_iza(do, smijeh.iz_edita(e), sljedeca) - do >= 0.5 and not e.get("pretapanje_zvuka"):
            e["pretapanje_zvuka"] = [0.0, PRETAPANJE_SMIJEHA]
            notes.append("završava smijehom — smijeh ostaje, zvuk se na kraju kratko utiša")
    for k in PREUZMI:
        if k in c and c[k] not in (None, "") and not (k == "naglasi" and not c[k]):
            e[k] = c[k]
    if stil:
        e["stil"] = stil
    e["hook"] = (c.get("hook") or "").strip()
    # odsječci glavnog edita koji su unutar isječka a isključeni (ponovljeni pokušaj, poštapalica, Claude)
    for s in e.get("odsjecci", []):
        if not s.get("zadrzi", True) and float(s["do"]) > od + 0.05 and float(s["od"]) < do - 0.05:
            why = f" ({s['napomena']})" if s.get("napomena") else ""
            notes.append(f"odsječak #{s['id']} isključen u edit.json{why}: „{_kratko(s.get('tekst', ''))}”")
    e["isjecak"] = {"id": c["id"], "od": c["od"], "do": c["do"], "naslov": c.get("naslov", "")}
    if pjesma:
        e["isjecak"].update(vrsta="pjesma", nastup=c.get("nastup"))
    return e, notes


def _kratko(t, n=60):
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[: n - 1] + "…"


def odaberi_isjecke(data, ids=None, find=None):
    """ids = 'K1,K3' ili None (svi odobreni). → popis isječaka."""
    if ids:
        return find(data, ids)
    cs = [c for c in data.get("isjecci", []) if c.get("status") == "odobren"]
    if not cs:
        raise Greska("nijedan isječak nije odobren. Marko bira: isjecci.py <projekt> odobri K1,K3 "
                     "(ili navedi isječke: isjecci.py <projekt> render K1,K3)")
    return cs


def provjeri_spremnost(cs, bez_hooka=False):
    """Greške prije rendera (bez hooka, odbačen, nepoznat stil…) → popis poruka."""
    from common import list_styles
    stilovi = set(list_styles())
    gr = []
    for c in cs:
        if c.get("stil") and c["stil"] not in stilovi:
            gr.append(f"{c['id']}: nepoznat stil '{c['stil']}' (postoje: {', '.join(sorted(stilovi))})")
        if c.get("status") == "odbacen":
            gr.append(f"{c['id']} je odbačen (vrati ga: isjecci.py <projekt> vrati {c['id']})")
        if not bez_hooka and not (c.get("hook") or "").strip():
            gr.append(f"{c['id']}: nema \"hook\" (3–7 riječi za prve sekunde) — Claude ga upiše u isjecci.json")
    return gr


def ukloni_stare(proj, c, novo):
    """Ako je isječak prije renderiran pod drugim imenom (promijenjen naslov), makni stare datoteke."""
    old = (c.get("render") or {}).get("datoteka")
    if not old or old == novo:
        return
    p = Path(proj) / old
    for ext in (".mp4", ".srt", ".fcpxml"):
        q = p.with_suffix(ext)
        if q.exists() and q.resolve().parent == (Path(proj) / MAPA).resolve():
            q.unlink()


# ---------------------------------------------------------------- otisak: je li gotov isječak još dobar (M6.4b)
# Datoteke projekta o kojima ovisi slika ili zvuk isječka (osim edit.json, koji je već u editu isječka).
ULAZI = ("project.json", "analiza.json", "govornici.json", "kadar.json", "boja_izvora.json", "nastupi.json")
ULAZI_KAMERE = ("sinkro.json", "rezija.json")   # uspravni isječak podcasta iz originalnih kamera
RANG = {"brzo": 0, "dobra": 1, "visoka": 2}


def _kanon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


_SAZETCI = {}   # (put, mtime_ns, veličina) → sažetak sadržaja; stranica pita za stanje isječaka često


def _datoteka(h, p):
    h.update(p.name.encode("utf-8") + b"\0")
    try:
        st = p.stat()
    except OSError:
        h.update(b"-\0")
        return
    kljuc = (str(p), st.st_mtime_ns, st.st_size)
    if kljuc not in _SAZETCI:
        if len(_SAZETCI) > 256:
            _SAZETCI.clear()
        _SAZETCI[kljuc] = hashlib.sha256(p.read_bytes()).hexdigest()
    h.update(_SAZETCI[kljuc].encode() + b"\0")


def otisak(proj, e, words, kamere=False):
    """Otisak svega o čemu ovisi render isječka: njegov edit (granice, rezovi, hook, naslov, stil, glazba…),
    riječi transkripta u njegovom vremenu, datoteka stila, podaci projekta (analiza, govornici, kadar…),
    izvorna snimka (veličina i vrijeme) i, za 9:16 iz kamera, sinkro.json i rezija.json. Isti otisak = isti video."""
    proj = Path(proj)
    h = hashlib.sha256()
    h.update(_kanon(e).encode("utf-8"))
    isj = e.get("isjecak") or {}
    try:
        od, do = float(isj.get("od", 0)) - 1.0, float(isj.get("do", 1e12)) + 1.0
    except (TypeError, ValueError):
        od, do = -1e12, 1e12
    h.update(_kanon([w for w in words if w.get("e", 0) >= od and w.get("s", 0) <= do]).encode("utf-8"))
    if e.get("stil"):
        _datoteka(h, STYLES_DIR / f"{e['stil']}.json")
    for f in ULAZI + (ULAZI_KAMERE if kamere else ()):
        _datoteka(h, proj / f)
    src = proj / "source.mp4"
    if src.is_file():
        st = src.stat()
        h.update(f"source.mp4:{st.st_size}:{int(st.st_mtime)}".encode())
    h.update(b"kamere" if kamere else b"projekt")
    return h.hexdigest()[:20]


def rang(brzo=False, kvaliteta="dobra"):
    return RANG["brzo"] if brzo else RANG.get(kvaliteta, 1)


def _stari_isti(proj, r, e, kamere):
    """Render iz vremena prije otiska (Shofe < 0.59): isti je ako je spremljeni .edit.json isti kao novi edit i
    video je noviji od transkripta, stila i podataka projekta."""
    proj = Path(proj)
    video = proj / r["datoteka"]
    ed = video.with_suffix(".edit.json")
    try:
        if _kanon(load_json(ed)) != _kanon(json.loads(_kanon(e))):
            return False
    except (OSError, ValueError):
        return False
    t = video.stat().st_mtime
    deps = [proj / f for f in ("transcript.json", "source.mp4") + ULAZI + (ULAZI_KAMERE if kamere else ())]
    if e.get("stil"):
        deps.append(STYLES_DIR / f"{e['stil']}.json")
    return all(not d.exists() or d.stat().st_mtime <= t + 1 for d in deps)


def je_gotov(proj, c, e, words, kamere=False, brzo=False, kvaliteta="dobra", oznaci=True):
    """Je li isječak c već renderiran iz istog (edit isječka, transkript, stil, projekt) u barem traženoj
    kvaliteti i postoji li video? oznaci=True: stari zapis bez otiska koji je ipak isti dobije otisak."""
    r = c.get("render") or {}
    if not r.get("datoteka") or not (Path(proj) / r["datoteka"]).is_file():
        return False
    stari = rang(r.get("brzo"), r.get("kvaliteta") or "dobra")
    if stari < rang(brzo, kvaliteta):
        return False
    o = otisak(proj, e, words, kamere)
    if r.get("otisak"):
        return r["otisak"] == o
    if _stari_isti(proj, r, e, kamere):
        if oznaci:
            r["otisak"] = o
        return True
    return False


def kamere_za(pj, oblik=None, proj=None):
    """Hoće li isječak biti 9:16 iz originalnih kamera (podcast)? Bez provjere samih snimki (to radi
    uspravno.ucitaj pri renderu)."""
    ok = pj["width"] > pj["height"] and bool(pj.get("podcast")) and (oblik or "9:16") == "9:16"
    if ok and proj is not None:
        ok = all((Path(proj) / f).is_file() for f in ULAZI_KAMERE)
    return ok


def stanje(proj, cs, oblik=None):
    """Za stranicu i ispis: ({id: "novi" | "gotov"}) za isječke cs, bez rendera. Greška → svi novi."""
    proj = Path(proj)
    out = {str(c.get("id")): "novi" for c in cs}
    try:
        base = load_json(proj / "edit.json")
        pj = load_json(proj / "project.json")
        words = load_json(proj / "transcript.json")["words"]
        kamere = kamere_za(pj, oblik, proj)
        for c in cs:
            try:
                e, _ = edit_za_isjecak(base, words, c, pj["duration"])
            except (Greska, KeyError, TypeError, ValueError):
                continue
            if je_gotov(proj, c, e, words, kamere, oznaci=False):
                out[str(c.get("id"))] = "gotov"
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out


def sliku_iz(proj, video, t, png):
    run([ffmpeg(), "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
         "-vf", "scale=360:-2", str(png)], cwd=proj)


def pregled(proj, gotovi):
    """isjecci/pregled.png: prva sekunda (s hookom) i sredina svakog isječka, jedan stupac po isječku."""
    proj = Path(proj).resolve()
    if not gotovi:
        return None
    tmp = proj / "_tmp"
    tmp.mkdir(exist_ok=True)
    cols = []
    for n, (c, res) in enumerate(gotovi):
        p1, p2 = tmp / f"pr_{n}_a.png", tmp / f"pr_{n}_b.png"
        sliku_iz(proj, res["video"], min(1.0, res["trajanje"] / 3), p1)
        sliku_iz(proj, res["video"], res["trajanje"] / 2, p2)
        cols.append((p1, p2))
    args, fc = [], []
    for i, (p1, p2) in enumerate(cols):
        args += ["-i", p1.name, "-i", p2.name]
        fc.append(f"[{2 * i}:v][{2 * i + 1}:v]vstack=inputs=2,pad=iw+12:ih:6:0:white[c{i}]")
    if len(cols) > 1:
        fc.append("".join(f"[c{i}]" for i in range(len(cols))) + f"hstack=inputs={len(cols)}[out]")
    else:
        fc[-1] = fc[-1].replace("[c0]", "[out]")
    out = proj / MAPA / "pregled.png"
    run([ffmpeg(), "-y", "-v", "error", *args, "-filter_complex", ";".join(fc), "-map", "[out]",
         "-frames:v", "1", out.resolve().as_posix()], cwd=tmp)
    return out


def renderiraj(proj, data, cs, brzo=False, kvaliteta="dobra", stil=None, kadar=None, ispis=True, oblik=None,
               gotov=None, ponovo=True, preskoceni=None):
    """Renderiraj isječke `cs` (dio data["isjecci"]) → [(isječak, rezultat)]. Upisuje c["render"].
    gotov(c) = poziva se odmah nakon svakog gotovog isječka (isjecci.py ga tada upiše u isjecci.json, pa
    zaustavljen render sa stranice ne izgubi već gotove isječke).
    oblik = "9:16" | "16:9" | None. Podcast (rezija.py, 16:9 program): zadano 9:16 iz originalnih kamera
    (uspravno.py); kod ostalih projekata isječak ima oblik projekta.
    ponovo=False: isječak koji je već renderiran iz istog (otisak) se preskače i dodaje u `preskoceni`
    [(isječak, {"video", "trajanje"})]."""
    import render  # tek ovdje: render uvozi ffmpeg-alate
    proj = Path(proj).resolve()
    if not (proj / "edit.json").exists():
        raise Greska(f"nema edit.json. Prvo: python plan.py {proj.name} --stil podcast (i pregledaj ga), "
                     f"pa ponovo render isječaka")
    base = load_json(proj / "edit.json")
    smijeh.dopuni_edit(proj, base)   # M16.3c: smijeh iza poante ostaje i u isječku
    pj = load_json(proj / "project.json")
    words = load_json(proj / "transcript.json")["words"]
    usp = None
    if pj["width"] > pj["height"] and pj.get("podcast") and (oblik or "9:16") == "9:16":
        import uspravno
        try:
            usp = uspravno.ucitaj(proj)
        except uspravno.Greska as e:
            if ispis:
                print(f"Napomena: uspravni isječci iz kamera nisu mogući ({e}) — isječci će biti vodoravni (16:9).")
        else:
            if ispis:
                print("Podcast: isječci 9:16 iz originalnih kamera (lice onoga tko govori; podijeljen kadar kad "
                      "pričaju dvoje). Vodoravno: --format 16:9")
    elif ispis and pj["width"] > pj["height"] and not pj.get("podcast"):
        print(f"Napomena: projekt je vodoravan ({pj['width']}×{pj['height']}); za Instagram/TikTok/Shorts "
              f"pripremi snimku u 9:16 (prepare.py --format 9:16, pa kadar.py) — isječci će biti vodoravni.")
    (proj / MAPA).mkdir(exist_ok=True)
    gotovi = []
    import napredak  # tijek za Shofe stranicu
    for k, c in enumerate(cs, 1):
        napredak.korak(k, len(cs), f"{c['id']}: pripremam")
        e, notes = edit_za_isjecak(base, words, c, pj["duration"], stil)
        kamere = usp is not None
        if not kadar and not ponovo and je_gotov(proj, c, e, words, kamere, brzo, kvaliteta):
            r = c["render"]
            if gotov:
                gotov(c)   # stari zapis je možda upravo dobio otisak
            if ispis:
                print(f"[{k}/{len(cs)}] {c['id']} već gotov i nepromijenjen → {r['datoteka']} (preskačem)")
            if preskoceni is not None:
                preskoceni.append((c, {"video": proj / r["datoteka"], "trajanje": r.get("trajanje") or 0.0}))
            continue
        izvor = None
        if usp is not None:
            import uspravno
            napredak.faza(f"{c['id']}: slažem 9:16 iz kamera", izlaz=proj / MAPA / "izvor_9x16" / f"{c['id']}.mp4")
            izvor = uspravno.pripremi(usp, c, proj / MAPA / "izvor_9x16" / f"{c['id']}.mp4",
                                      fps=int(round(pj["fps"])))
            napredak.gotov_izlaz(izvor["datoteka"])
            if ispis:
                print(f"{c['id']}: {uspravno.sazetak(izvor['kadrovi'])}")
        if kadar:
            if ispis:
                print(f"{c['id']}: kadrovi na {kadar} s")
            res = render.render(proj, e, kadar=kadar, verzija=False, prevedi=False, ispis=False, izvor=izvor)
            zadnja = Path(res["slike"][-1])
            cilj = proj / MAPA / f"{c['id']}_kadrovi.png"
            zadnja.replace(cilj)
            res["slike"][-1] = cilj
            if ispis:
                print(f"     → {cilj}")
            gotovi.append((c, res))
            continue
        izlaz = ime_datoteke(c, brzo)
        oti = otisak(proj, e, words, kamere)   # prije rendera: render dobije svoju kopiju edita
        if ispis:
            print(f"[{k}/{len(cs)}] {c['id']} {fmt_time(c['od'])}–{fmt_time(c['do'])} "
                  f"„{c.get('naslov') or _kratko(c.get('pocetak', ''), 40)}” → {izlaz}")
            for n in notes:
                print(f"     napomena: {n}")
        res = render.render(proj, e, izlaz=izlaz, brzo=brzo, kvaliteta=kvaliteta, verzija=False,
                            prevedi=False, ispis=False, izvor=izvor)
        save_json((proj / izlaz).with_suffix(".edit.json"), e)
        if not brzo:
            ukloni_stare(proj, c, izlaz)
        c["render"] = {"datoteka": izlaz, "trajanje": round(res["trajanje"], 1), "stil": e.get("stil"),
                       "hook": e["hook"], "brzo": brzo, "kvaliteta": "brzo" if brzo else kvaliteta,
                       "oblik": "9:16" if izvor else f"{pj['width']}x{pj['height']}",
                       "otisak": oti,
                       "datum": _dt.datetime.now().isoformat(timespec="seconds")}
        if gotov:
            gotov(c)
        if ispis:
            print(f"     gotovo: {res['trajanje']:.1f} s, {res['kadrova']} kadrova, stil {e.get('stil')}, "
                  f"hook „{e['hook'] or '—'}”, titlovi {Path(res['srt']).name}"
                  + "".join(f"\n     {x}" for x in res["ispis"]))
        gotovi.append((c, res))
    return gotovi


def jedan_redak(c):
    r = c.get("render") or {}
    if not r:
        return ""
    return f"  ▶ {r['datoteka']} ({r['trajanje']:.0f} s, {r.get('stil')})"


def provjera_trajanja(gotovi, lo=20.0, hi=60.0):
    up = []
    for c, res in gotovi:
        t = res.get("trajanje")
        a, b = (30.0, 60.0) if c.get("vrsta") == "pjesma" else (lo, hi)
        if t is not None and not a - 1 <= t <= b + 1:
            up.append(f"{c['id']} traje {t:.0f} s (cilj {a:.0f}–{b:.0f} s)")
    return up


def die_greska(e):
    die(str(e))
