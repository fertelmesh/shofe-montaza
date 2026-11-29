"""Stilovi titlova i montaže (M5.8b): popis i galerija stilova.

  python stilovi.py popis                                  svi stilovi: ime, naziv, za što
  python stilovi.py projekt galerija                       isti komad gotovog videa u svakom stilu, jedan za drugim
  python stilovi.py projekt galerija --samo neon,kutija    samo ti stilovi
  python stilovi.py projekt galerija --od 0:12 --brzo     komad od 0:12 gotovog videa; brzi pregled (pola rezolucije)

Kako radi galerija: Shofe izabere jedan komad gotovog videa (2,2–4,2 s govora, cijela misao, bez reza unutra; isto
kao galerija efekata), izreže ga u projekt/_stilovi i renderira ga jednom u svakom stilu (titlovi, boja slike,
font, isticanje). Gore u kadru piše broj, naziv stila i za što je. Tvoj edit.json se ne mijenja: tvoj tekst,
ispravci i `naglasi` vrijede, ali boja, veličina i položaj titlova su od samog stila. Stil koji je već
renderiran za isti komad uzme se iz predmemorije.

Izlaz (u mapi projekta): stilovi.mp4, stilovi.png (po jedna sličica svakog stila s nazivom) i stilovi.txt (popis s
vremenom u galeriji i kako se stil uključi).
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from common import STYLES_DIR, die, ffmpeg, fmt_time, list_styles, load_json, load_style, run, save_json

MAPA = "_stilovi"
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


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["popis"]:
        print("\n".join(popis()))
        return
    ap = argparse.ArgumentParser(description="Galerija stilova: isti komad videa u svakom stilu")
    ap.add_argument("projekt")
    ap.add_argument("naredba", choices=["galerija"])
    ap.add_argument("--samo", default=None, help="stilovi, npr. neon,kutija")
    ap.add_argument("--od", default=None, help="komad od tog vremena gotovog videa (npr. 0:05)")
    ap.add_argument("--brzo", action="store_true", help="brzi pregled u pola rezolucije")
    ap.add_argument("--proba", action="store_true", help="samo popis, bez rendera")
    a = ap.parse_args(argv)
    cmd_galerija(Path(a.projekt), a)


if __name__ == "__main__":
    main()
