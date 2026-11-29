"""Stilovi titlova i montaže (M5.8b): popis i galerija stilova.

  python stilovi.py popis                                  svi stilovi: ime, naziv, za što
  python stilovi.py projekt galerija                       isti komad gotovog videa u svakom stilu, jedan za drugim
  python stilovi.py projekt galerija --samo neon,kutija    samo ti stilovi
  python stilovi.py projekt galerija --od 0:12 --brzo     komad od 0:12 gotovog videa; brzi pregled (pola rezolucije)
  python stilovi.py projekt montaza                        isti dulji komad (6–12 s, s rezovima) u svakom stilu
                                                           montaže (montaza.py): zumovi, ritam rezova, boja
  python stilovi.py projekt montaza --samo naglasak,prica [--od 0:20] [--brzo]
  python stilovi.py projekt montaza --samo vlastita,energija    vlastita = montaža izmjerena iz uzorka (uzorak.py)

Kako radi galerija: Shofe izabere jedan komad gotovog videa (2,2–4,2 s govora, cijela misao, bez reza unutra; isto
kao galerija efekata), izreže ga u projekt/_stilovi i renderira ga jednom u svakom stilu (titlovi, boja slike,
font, isticanje). Gore u kadru piše broj, naziv stila i za što je. Tvoj edit.json se ne mijenja: tvoj tekst,
ispravci i `naglasi` vrijede, ali boja, veličina i položaj titlova su od samog stila. Stil koji je već
renderiran za isti komad uzme se iz predmemorije.

Izlaz (u mapi projekta): stilovi.mp4, stilovi.png (po jedna sličica svakog stila s nazivom) i stilovi.txt (popis s
vremenom u galeriji i kako se stil uključi).

Galerija montaže: dulji komad (cijele rečenice, 6–12 s govora, s pauzama pa i rezovima; po mogućnosti s
naglašenom riječi), u tvom stilu titlova, jednom u svakom stilu montaže → montaza.mp4, montaza.png, montaza.txt.
Ako je tvoj stil titlova napravljen iz uzorka (uzorak.py) i ima vlastitu montažu (izmjerene brojeve zumova), ona
je prva u galeriji („Vlastita (iz uzorka)"), pa je vidiš uz 7 ugrađenih.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from common import STYLES_DIR, die, ffmpeg, fmt_time, list_styles, load_json, load_style, run, save_json

MAPA = "_stilovi"
MAPA_MONTAZE = "_montaza"
DULJI_MIN, DULJI_MAX, DULJI_IDEAL = 6.0, 12.0, 9.0     # s govora u komadu galerije montaže
REDOSLIJED = ["suncani", "podcast", "udarno", "cisto", "kino", "kutija", "neon", "pisaci", "elegantno", "obris",
              "rukopis", "skok"]


class Greska(Exception):
    pass


def svi():
    """Imena stilova po redu galerije (poznati prvo, pa novi koje je netko dodao u styles/)."""
    ima = list_styles()
    return [s for s in REDOSLIJED if s in ima] + [s for s in ima if s not in REDOSLIJED]


def kratki_opis(st, n=60):
    """Prva rečenica opisa stila, najviše n znakova (natpis u galeriji)."""
    o = str(st.get("opis", "")).split(". ")[0].split(";")[0].strip().rstrip(".")
    if len(o) > n:
        o = o[:n - 2].rsplit(" ", 1)[0] + " …"
    return o


def odaberi(samo=None):
    sve = svi()
    if not samo:
        return sve
    out = []
    for x in str(samo).replace(";", ",").split(","):
        x = x.strip().lower()
        if not x:
            continue
        if x not in sve:
            raise Greska(f"nepoznat stil '{x}'. Dostupni: {', '.join(sve)}")
        if x not in out:
            out.append(x)
    if not out:
        raise Greska("--samo: nijedan stil")
    return out


def popis():
    lines = []
    for ime in svi():
        st = load_style(ime)
        lines.append(f"{ime:10s} {st.get('naziv', ime):13s} {st.get('opis', '')}")
    return lines


# ---------------------------------------------------------------- galerija
def _kljuc(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:16]


def sastavi(proj, a):
    """Mini-projekt proj/_stilovi (samo komad) → (gal, stilovi, info, osnova edita)."""
    import efekti
    import galerija
    import uredi
    pj = load_json(proj / "project.json")
    words = load_json(proj / "transcript.json")["words"]
    edit = load_json(proj / "edit.json")
    fps = int(pj["fps"])
    sel = odaberi(a.samo)
    od = None
    if a.od:
        try:
            t0 = uredi.parse_time(a.od)
        except ValueError as ex:
            raise Greska(str(ex))
        od, _ = efekti.src_range_from_times(proj, words, edit, pj, t0, t0 + 0.2)
    try:
        i, j, ka, kb = galerija.odaberi_komad(words, edit, pj, od)
    except galerija.Greska as ex:
        raise Greska(str(ex))
    nf = int(round((kb - ka) * fps))
    L = nf / fps
    gal = proj / MAPA
    gal.mkdir(exist_ok=True)
    galerija.napravi_snimku(proj, gal, ka, nf, 1, fps, pj["width"], pj["height"], None)
    alt = uredi.corrected_forms(words, edit)
    gw, toks = [], []
    for k in range(i, j + 1):
        w = words[k]
        gw.append({"w": w["w"], "s": round(w["s"] - ka, 3), "e": round(w["e"] - ka, 3)})
        toks += alt.get(k) or [w["w"]]
    save_json(gal / "project.json", dict(pj, duration=round(L, 3), clips=[],
                                         stilovi={"projekt": proj.name, "od": round(ka, 3), "do": round(kb, 3)}))
    save_json(gal / "transcript.json", {"language": "hr", "model": "stilovi", "words": gw})
    (gal / "analiza.json").unlink(missing_ok=True)
    osnova = {k: edit.get(k) for k in ("naglasi", "titlovi_lice") if edit.get(k) is not None}
    osnova.update({"hook": "", "glazba": None, "brzina": 1.0, "titlovi": True, "zvucni_efekti": False,
                   "odsjecci": [{"id": 1, "od": gw[0]["s"], "do": gw[-1]["e"], "tekst": " ".join(toks),
                                 "zadrzi": True}]})
    info = {"komad": (ka, kb), "tekst": " ".join(toks), "trajanje": L}
    return gal, sel, info, osnova


def render_stila(gal, ime, n, N, osnova, brzo):
    """Komad u jednom stilu → (putanja videa, trajanje); predmemorija po stilu, komadu i postavkama."""
    import render
    st = load_style(ime)
    g = dict(osnova, stil=ime, galerija_natpisi=[{"broj": n, "ukupno": N, "naziv": st.get("naziv", ime),
                                                   "opis": kratki_opis(st), "od": 0.0, "do": 1e4}])
    snim = load_json(gal / "snimka.json") if (gal / "snimka.json").exists() else {}
    src = (STYLES_DIR / f"{ime}.json").read_bytes()
    key = _kljuc(snim.get("kljuc"), hashlib.sha1(src).hexdigest(), json.dumps(g, sort_keys=True, ensure_ascii=False),
                 brzo, (Path(render.__file__).stat().st_size))
    out = gal / "komadi" / f"{n:02d}_{ime}.mp4"
    meta = out.with_suffix(".json")
    if out.exists() and meta.exists() and load_json(meta).get("kljuc") == key:
        return out, load_json(meta)["trajanje"], True
    out.parent.mkdir(exist_ok=True)
    res = render.render(gal, g, izlaz=f"komadi/{out.name}", brzo=brzo, verzija=False, prevedi=False, ispis=False)
    for x in (".srt", ".fcpxml"):   # uz svaki render nastanu i titlovi / timeline; galeriji ne trebaju
        out.with_suffix(x).unlink(missing_ok=True)
    save_json(meta, {"kljuc": key, "trajanje": res["trajanje"]})
    return out, res["trajanje"], False


def spoji(dijelovi, dst, fps):
    lst = dst.parent / MAPA / "komadi" / "popis.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in dijelovi), encoding="utf-8")
    run([ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps),
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst.resolve())], cwd=lst.parent)


def zapisi_popis(dst, popis_, info):
    lines = [f"Galerija stilova ({len(popis_)}): komad „{info['tekst']}“ ({fmt_time(info['komad'][0])}–"
             f"{fmt_time(info['komad'][1])} izvorne snimke)", ""]
    for p in popis_:
        lines.append(f"{p['broj']:>3}. {fmt_time(p['s'])}  {p['naziv']} ({p['ime']})   →  \"stil\": \"{p['ime']}\""
                     f"  — {p['opis']}")
    Path(dst).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def cmd_galerija(proj, a):
    import galerija
    proj = Path(proj).resolve()
    for f in ("project.json", "transcript.json", "edit.json", "source.mp4"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    try:
        gal, sel, info, osnova = sastavi(proj, a)
    except Greska as ex:
        die(str(ex))
    pj = load_json(gal / "project.json")
    print(f"Galerija stilova: {len(sel)} stilova, komad „{info['tekst']}“ ({info['trajanje']:.1f} s)")
    if a.proba:
        for n, ime in enumerate(sel, 1):
            print(f"  {n:>3}. {ime}")
        return {"stilovi": sel, "info": info}
    dijelovi, popis_, t = [], [], 0.0
    for n, ime in enumerate(sel, 1):
        out, dur, iz_pred = render_stila(gal, ime, n, len(sel), osnova, a.brzo)
        st = load_style(ime)
        print(f"  {n:>3}. {st.get('naziv', ime):13s} {'(predmemorija)' if iz_pred else ''}".rstrip())
        dijelovi.append(out)
        popis_.append({"broj": n, "ime": ime, "naziv": st.get("naziv", ime), "opis": kratki_opis(st, 90),
                       "s": t, "slika": t + dur * 0.62, "predmemorija": iz_pred})
        t += dur
    dst = proj / "stilovi.mp4"
    spoji(dijelovi, dst, pj["fps"])
    W, H = pj["width"], pj["height"]
    if a.brzo:
        W, H = W // 2 // 2 * 2, H // 2 // 2 * 2
    png = galerija.slika_galerije(dst, popis_, proj / "stilovi.png", W, H, pj["fps"], mapa=MAPA)
    lines = zapisi_popis(proj / "stilovi.txt", popis_, info)
    print(f"\nGalerija stilova: {dst} ({fmt_time(t)})\nSlika svih stilova: {png}\nPopis: {proj / 'stilovi.txt'}")
    return {"video": dst, "slika": png, "popis": popis_, "info": info, "ispis": lines}


# ---------------------------------------------------------------- galerija montaže
def odaberi_dulji(words, edit, pj, od=None):
    """Dulji komad za galeriju montaže → (i, j): riječi i..j (sve u gotovom videu), cijele rečenice, 6–12 s;
    prednost: naglašena riječ i pauza (rez) unutra. od = najraniji početak (s izvornog videa)."""
    from galerija import _kraj_recenice
    from render import build_cuts, norm_word, resolve_style
    cuts, kept, _ = build_cuts(words, edit, resolve_style(edit), pj["fps"], pj["duration"])
    if not cuts:
        raise Greska("gotov video je prazan (nema zadržanih odsječaka)")
    zad = set()
    for item in kept:
        zad.update(item[0] if isinstance(item[0], list) else [item[0]])
    hl = {norm_word(x) for p in edit.get("naglasi", []) for x in p.split()}
    best = None
    for i in sorted(zad):
        if od is not None and words[i]["s"] < od - 0.3:
            continue
        poc = i == 0 or _kraj_recenice(words[i - 1]["w"]) or words[i]["s"] - words[i - 1]["e"] > 0.5
        j = i
        while j + 1 in zad and words[j + 1]["e"] - words[i]["s"] <= DULJI_MAX:
            j += 1
            d = words[j]["e"] - words[i]["s"]
            if d < DULJI_MIN:
                continue
            kraj = _kraj_recenice(words[j]["w"]) or j + 1 >= len(words) or words[j + 1]["s"] - words[j]["e"] > 0.5
            pauze = sum(1 for k in range(i, j) if words[k + 1]["s"] - words[k]["e"] >= 0.3)
            nag = any(norm_word(words[k]["w"]) in hl for k in range(i, j + 1))
            score = (2.0 * poc + 2.0 * kraj + 1.5 * nag + 0.5 * min(pauze, 3) - 0.3 * abs(d - DULJI_IDEAL)
                     - 0.002 * words[i]["s"])
            if od is not None:
                score -= 0.05 * max(0.0, words[i]["s"] - od)
            if best is None or score > best[0]:
                best = (score, i, j)
    if best is None:     # kratak video: najdulji niz zadržanih riječi (do 12 s)
        for i in sorted(zad):
            j = i
            while j + 1 in zad and words[j + 1]["e"] - words[i]["s"] <= DULJI_MAX:
                j += 1
            d = words[j]["e"] - words[i]["s"]
            if d >= 2.0 and (best is None or d > best[0]):
                best = (d, i, j)
        if best is None:
            raise Greska("u gotovom videu nema ni dvije sekunde govora za galeriju montaže")
    return best[1], best[2]


def sastavi_montazu(proj, a):
    """Mini-projekt proj/_montaza (dulji komad s pauzama) → (gal, stilovi montaže, info, osnova edita)."""
    import efekti
    import galerija
    import montaza
    import uredi
    from plan import split_segments
    pj = load_json(proj / "project.json")
    words = load_json(proj / "transcript.json")["words"]
    edit = load_json(proj / "edit.json")
    fps = int(pj["fps"])
    od = None
    if a.od:
        try:
            t0 = uredi.parse_time(a.od)
        except ValueError as ex:
            raise Greska(str(ex))
        od, _ = efekti.src_range_from_times(proj, words, edit, pj, t0, t0 + 0.2)
    i, j = odaberi_dulji(words, edit, pj, od)
    ka = max(0.0, words[i]["s"] - 0.3, words[i - 1]["e"] if i > 0 else 0.0)
    kb = min(pj["duration"], words[j]["e"] + 0.35, words[j + 1]["s"] if j + 1 < len(words) else 1e9)
    nf = int(round((kb - ka) * fps))
    L = nf / fps
    gal = proj / MAPA_MONTAZE
    gal.mkdir(exist_ok=True)
    galerija.napravi_snimku(proj, gal, ka, nf, 1, fps, pj["width"], pj["height"], None)
    alt = uredi.corrected_forms(words, edit)
    gw, toks = [], {}
    for k in range(i, j + 1):
        w = words[k]
        gw.append({"w": w["w"], "s": round(w["s"] - ka, 3), "e": round(min(w["e"], kb) - ka, 3)})
        toks[k - i] = alt.get(k) or [w["w"]]
    save_json(gal / "project.json", dict(pj, duration=round(L, 3), clips=[],
                                         montaza={"projekt": proj.name, "od": round(ka, 3), "do": round(kb, 3)}))
    save_json(gal / "transcript.json", {"language": "hr", "model": "montaza", "words": gw})
    (gal / "analiza.json").unlink(missing_ok=True)
    segs = []
    for n, g in enumerate(split_segments(gw, 0.30)):     # pauze kao u plan.py → pravi rezovi i u komadu
        segs.append({"id": n + 1, "od": gw[g[0]]["s"], "do": gw[g[-1]]["e"],
                     "tekst": " ".join(t for k in g for t in toks[k]), "zadrzi": True})
    osnova = {k: edit.get(k) for k in ("stil", "boja", "velicina_titlova", "pozicija_titlova", "velika_slova",
                                       "naglasi", "titlovi_lice") if edit.get(k) is not None}
    osnova.update({"hook": "", "glazba": None, "brzina": 1.0, "titlovi": True, "zvucni_efekti": False,
                   "odsjecci": segs})
    tekst = " ".join(t for k in sorted(toks) for t in toks[k])
    vl = vlastita_montaza(osnova)
    sel = odaberi_montaze(a.samo, vl)
    info = {"komad": (ka, kb), "tekst": tekst, "trajanje": L, "stil": osnova.get("stil") or "suncani",
            "vlastita": vl}
    return gal, sel, info, osnova


def vlastita_montaza(osnova):
    """Vlastita montaža stila titlova projekta (stil iz uzorka) kao rječnik pravila (montaza.stil), inače None."""
    import common
    import montaza
    p = common.STYLES_DIR / f"{osnova.get('stil') or 'suncani'}.json"
    st = load_json(p) if p.exists() else {}
    if not montaza.ocisti_vlastitu(st.get("montaza_vlastita")):
        return None
    m = montaza.stil(dict(st))
    v = {k: m[k] for k in montaza.GRANICE if k in m}
    try:
        import uzorak
        m["opis"] = "Izmjereno iz uzorka: " + uzorak.opis_vlastite(v) + "."
    except Exception:     # noqa: BLE001 — opis je samo natpis
        pass
    m["naziv"] = "Vlastita (iz uzorka)"
    return m


def odaberi_montaze(samo=None, vlastita=None):
    """Imena stilova montaže za galeriju; "vlastita" (montaža iz uzorka) prva kad je stil titlova ima."""
    import montaza
    if not samo:
        return (["vlastita"] if vlastita else []) + list(montaza.REDOSLIJED)
    out = []
    for x in str(samo).replace(";", ",").split(","):
        if not x.strip():
            continue
        if x.strip().lower() in montaza.VLASTITA:
            if not vlastita:
                raise Greska("tvoj stil titlova nema vlastitu montažu (napravi stil iz uzorka: "
                             "python uzorak.py reel.mp4 --ime moj_stil)")
            if "vlastita" not in out:
                out.append("vlastita")
            continue
        ime = montaza.ime_od(x)
        if not ime:
            raise Greska(f"nepoznat stil montaže '{x.strip()}'. Dostupni: {', '.join(montaza.REDOSLIJED)}")
        if ime not in out:
            out.append(ime)
    if not out:
        raise Greska("--samo: nijedan stil montaže")
    return out


def render_montaze(gal, ime, n, N, osnova, brzo, m=None):
    """Komad u jednom stilu montaže → (video, trajanje, pokreti, iz predmemorije). ime "vlastita" = montaža iz
    uzorka (m = njena pravila, za natpis i predmemoriju)."""
    import montaza
    import render
    m = m or montaza.STILOVI[ime]
    g = dict(osnova, montaza=ime, galerija_natpisi=[{"broj": n, "ukupno": N, "naziv": m["naziv"],
                                                     "opis": kratki_opis(m), "od": 0.0, "do": 1e4}])
    snim = load_json(gal / "snimka.json") if (gal / "snimka.json").exists() else {}
    key = _kljuc(snim.get("kljuc"), json.dumps(m, sort_keys=True), json.dumps(g, sort_keys=True, ensure_ascii=False),
                 brzo, Path(render.__file__).stat().st_size, Path(montaza.__file__).stat().st_size)
    out = gal / "komadi" / f"{n:02d}_{ime}.mp4"
    meta = out.with_suffix(".json")
    if out.exists() and meta.exists() and load_json(meta).get("kljuc") == key:
        mm = load_json(meta)
        return out, mm["trajanje"], mm, True
    out.parent.mkdir(exist_ok=True)
    res = render.render(gal, g, izlaz=f"komadi/{out.name}", brzo=brzo, verzija=False, prevedi=False, ispis=False)
    for x in (".srt", ".fcpxml"):
        out.with_suffix(x).unlink(missing_ok=True)
    mm = {"kljuc": key, "trajanje": res["trajanje"], "pokreti": res.get("pokreti", []),
          "krupno": res.get("krupno", [])}
    save_json(meta, mm)
    return out, res["trajanje"], mm, False


def trenutak_slike(mm, dur):
    """Za sliku galerije: usred pokreta kamere (zum na naglasku / kroz rečenicu), inače u krupnom kadru stila."""
    pok = [x for x in mm.get("pokreti", []) if x["tip"] != "pad"]
    if pok:
        x = pok[0]
        return min(x["s"] + min(0.8, (x["e"] - x["s"]) * 0.8), dur - 0.1)
    if mm.get("krupno"):
        a, b = mm["krupno"][0]
        return min((a + b) / 2, dur - 0.1)
    return dur * 0.62


def cmd_montaza(proj, a):
    import galerija
    import montaza
    proj = Path(proj).resolve()
    for f in ("project.json", "transcript.json", "edit.json", "source.mp4"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    try:
        gal, sel, info, osnova = sastavi_montazu(proj, a)
    except Greska as ex:
        die(str(ex))
    pj = load_json(gal / "project.json")
    print(f"Galerija montaže: {len(sel)} stilova, stil titlova {info['stil']}, komad „{info['tekst']}“ "
          f"({info['trajanje']:.1f} s)")
    if a.proba:
        for n, ime in enumerate(sel, 1):
            print(f"  {n:>3}. {ime}")
        return {"stilovi": sel, "info": info}
    dijelovi, popis_, t = [], [], 0.0
    for n, ime in enumerate(sel, 1):
        m = info["vlastita"] if ime == "vlastita" else montaza.STILOVI[ime]
        out, dur, mm, iz_pred = render_montaze(gal, ime, n, len(sel), osnova, a.brzo, m)
        print(f"  {n:>3}. {m['naziv']:13s} {'(predmemorija)' if iz_pred else ''}".rstrip())
        dijelovi.append(out)
        popis_.append({"broj": n, "ime": ime, "naziv": m["naziv"], "opis": kratki_opis(m, 90), "s": t,
                       "slika": t + trenutak_slike(mm, dur), "predmemorija": iz_pred, "pokreti": mm.get("pokreti", [])})
        t += dur
    dst = proj / "montaza.mp4"
    lst_dir = gal / "komadi"
    lst = lst_dir / "popis.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in dijelovi), encoding="utf-8")
    run([ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(pj["fps"]),
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst)], cwd=lst_dir)
    W, H = pj["width"], pj["height"]
    if a.brzo:
        W, H = W // 2 // 2 * 2, H // 2 // 2 * 2
    png = galerija.slika_galerije(dst, popis_, proj / "montaza.png", W, H, pj["fps"], mapa=MAPA_MONTAZE)
    lines = [f"Galerija montaže ({len(popis_)}): stil titlova {info['stil']}, komad „{info['tekst']}“ "
             f"({fmt_time(info['komad'][0])}–{fmt_time(info['komad'][1])} izvorne snimke)", ""]
    for p in popis_:
        lines.append(f"{p['broj']:>3}. {fmt_time(p['s'])}  {p['naziv']} ({p['ime']})   →  \"montaza\": "
                     f"\"{p['ime']}\"  — {p['opis']}")
    (proj / "montaza.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nGalerija montaže: {dst} ({fmt_time(t)})\nSlika svih stilova: {png}\nPopis: {proj / 'montaza.txt'}")
    return {"video": dst, "slika": png, "popis": popis_, "info": info, "ispis": lines}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["popis"]:
        print("\n".join(popis()))
        return
    ap = argparse.ArgumentParser(description="Galerija stilova: isti komad videa u svakom stilu")
    ap.add_argument("projekt")
    ap.add_argument("naredba", choices=["galerija", "montaza"])
    ap.add_argument("--samo", default=None, help="stilovi, npr. neon,kutija (montaža: naglasak,prica)")
    ap.add_argument("--od", default=None, help="komad od tog vremena gotovog videa (npr. 0:05)")
    ap.add_argument("--brzo", action="store_true", help="brzi pregled u pola rezolucije")
    ap.add_argument("--proba", action="store_true", help="samo popis, bez rendera")
    a = ap.parse_args(argv)
    if a.naredba == "montaza":
        cmd_montaza(Path(a.projekt), a)
    else:
        cmd_galerija(Path(a.projekt), a)


if __name__ == "__main__":
    main()
