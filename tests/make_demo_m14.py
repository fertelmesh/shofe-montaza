"""Demo za pregled prekretnice M14 (podcast iz tri kamere u autu) → demo/ (video ≤ 8 MB, slika).

  python tests/make_demo_m14.py                  sve (epizoda + lanac + demo, ~40 min na 2 jezgre)
  python tests/make_demo_m14.py --ep MAPA        epizoda je već izmjerena (make_epizoda_dugo + mjerenje_lanca)
  python tests/make_demo_m14.py --radna MAPA     radna mapa ostaje (za provjeru)

Epizoda je ista kao u mjerenju lanca M14.2 (`make_epizoda_dugo.py zvuk --auto 0`): diktafon (čist) i tri kamere
u Renaultu 4 — buka motora i ceste u govornom pojasu jaka kao govor (0 dB), odjek kabine, svaka kamera svojim
mikrofonom (pojas, AGC), uključene u drugom trenutku (−23,4 / +27,9 / +6,1 s), satovi idu različito
(+85 / −97 / +40 ppm), široka se ugasi prije kraja. Pet puta „bljesne" u svim kamerama, a diktafon čuje kratki
ton: u gotovom videu bljesak i ton moraju biti zajedno (slika = zvuk), a poglavlje na početku teme.
Lokalno su glasovi sintetski (espeak), FLEURS (pravi govor) ide u CI-ju — njegove brojke su u CI_MJERENJA.

Cijeli lanac je onaj iz mjerenja (sinkro → rezija → govornici → nastupi → analiza → plan → render → MP3), s
transkriptom iz scenarija (`--model referenca`, modeli nisu u sandboxu).

Što nastaje:
  demo/M14_auto.mp4    kartice + isti trenutak u tri kamere (prije/poslije sinkronizacije) + mozaik (tri kamere
                       i program: bljesak i ton zajedno, kamera prati govornika) + dijelovi gotove epizode s
                       poglavljem + brojke s pravog govora (CI)
  demo/M14_auto.png    isti trenutak (bljesak) u tri kamere: vrijeme u svakoj datoteci i što je Shofe izračunao
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m2 as M2  # noqa: E402
import make_demo_m4 as M4  # noqa: E402  (kartice, dijelovi videa, slaganje)

ROOT, FONTS, DEMO = M2.ROOT, M2.FONTS, M2.DEMO
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import sinkro as S  # noqa: E402

ff, load, e, dur = M2.ff, M2.load, M2.e, M2.dur
ln = M2.ln
EW, EH = M4.EW, M4.EH
TOP = "PREGLED M14 · PODCAST IZ TRI KAMERE U AUTU"
MINUTA, SJEME, SNR = 4, 7, "0"
OPIS = {"GOPR": "široka (akcijska na armaturi)", "MVI": "krupni Marko", "VID": "krupni Ivan (mobitel straga)"}

# Brojke s pravim hrvatskim govorom (FLEURS hr, CC BY 4.0) u autu (buka DEMAND TCAR, 0 dB), Parakeet, CI
# Linux + Windows (lanac.yml). Izvor: DNEVNIK.md (M14.2b2–M14.2b5) i log posla na GitHubu.
CI_MJERENJA = [
    {"naslov": "60 min, ručno (0.99.13)", "run": 48384630926,
     "redci": ["sinkro najviše 4,2 ms (cilj 33 ms = 1 kadar), sat kamere točan na ±1 ppm",
               "slika − zvuk prosjek +1 ms, najviše 36 ms (25 / 25 oznaka)",
               "14 poglavlja, svako −0,00…0,94 s od početka teme",
               "kamera prati govornika: 340 rečenica, svoj krupni 95 %, tuđi 0 %",
               "karta 12–13 min (cilj 20), cijeli lanac 51 min (Linux i Windows, 4 jezgre)"]},
    {"naslov": "15 min, PR #167", "run": None,
     "redci": ["sinkro najviše 5,9 ms",
               "slika − zvuk najviše 18 ms (13 / 13 oznaka)",
               "poglavlja −0,00…1,02 s od početka teme"]},
]

CSS14 = """
.thumbs{display:flex;gap:18px;align-items:flex-start}
.thumbs figure{margin:0;display:flex;flex-direction:column;gap:8px;flex:1}
.thumbs img{width:100%;border-radius:8px}
.thumbs figcaption{font-size:20px;line-height:1.3;color:#cfd8e0}
.thumbs figcaption b{color:#fff}
.thumbs figcaption .ok{color:#4caf7a;font-weight:900}
.ci{display:flex;gap:26px}
.ci>div{flex:1;background:#0b0f14;border-radius:12px;padding:14px 18px}
.ci h3{margin:0 0 8px;font-size:22px;color:#f4a259}
.ci div div{font-size:20px;line-height:1.45;color:#e9eef3}
"""


def fmt(t, dec=1):
    """65.43 → „1:05,4"."""
    t = max(0.0, t)
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:0{3 + dec}.{dec}f}".replace(".", ",")


def broj(x, dec=1):
    return f"{x:.{dec}f}".replace(".", ",").replace("-", "−")


def opis_kamere(ime):
    return next((v for k, v in OPIS.items() if ime.startswith(k)), ime)


def pokreni(*args, cwd=ROOT):
    r = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"{args[0]} pao:\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    return r.stdout


def napravi_epizodu(ep):
    """Ista epizoda kao mjerenje lanca M14.2, kraća (4 min govora + pjesma), espeak, sintetska buka auta."""
    t = ROOT / "tests"
    print("epizoda: zvuk", flush=True)
    pokreni(t / "make_epizoda_dugo.py", "zvuk", ep, "--minuta", MINUTA, "--sjeme", SJEME, "--auto", SNR,
            "--buka", "sinteticka")
    print("epizoda: kamere (~5 min)", flush=True)
    pokreni(t / "make_epizoda_dugo.py", "kamere", ep)
    print("lanac (~25 min)", flush=True)
    r = subprocess.run([sys.executable, str(t / "mjerenje_lanca.py"), str(ep), "--model", "referenca",
                        "--motor", "whisper", "--usporedi", "nista"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    (ep / "lanac_ispis.txt").write_text(r.stdout + r.stderr, encoding="utf-8")


# ------------------------------------------------------------------ podaci iz izmjerene epizode
def izvori(proj):
    return [s for s in load(proj / "sinkro.json")["izvori"] if s.get("vrsta") == "video"]


def provjere(ep):
    rez = load(ep / "lanac.json")
    return {p["provjera"]: p for p in rez.get("provjere", [])}


def kamere_u_trenutku(proj, t, rad, ime):
    """Za svaku kameru traka od tri sličice oko trenutka t (na crti diktafona): 0,12 s prije · t · 0,12 s poslije
    (bljesak je bijela sličica u sredini) → [(ime, png, vrijeme u datoteci)]."""
    out = []
    for i, s in enumerate(izvori(proj)):
        ft = S.to_source(s, t)
        dijelovi = []
        for j, dt in enumerate((-0.12, -0.01, 0.12)):
            f = rad / f"{ime}_{i}_{j}.png"
            ff("-ss", f"{max(0.0, ft + dt):.3f}", "-i", Path(s["datoteka"]).resolve(), "-frames:v", "1",
               "-vf", "scale=212:120:force_original_aspect_ratio=decrease,pad=212:120:(ow-iw)/2:(oh-ih)/2:color=black",
               f.resolve())
            dijelovi.append(f)
        png = rad / f"{ime}_{i}.png"
        ff(*[x for f in dijelovi for x in ("-i", f.resolve())], "-filter_complex",
           "[0:v]pad=216:120:0:0:color=0x11161d[a];[1:v]pad=216:120:0:0:color=0x11161d[b];[a][b][2:v]hstack=3",
           png.resolve())
        out.append((s["ime"], png, ft))
    return out


def sinkro_linije(ref, proj):
    kam = ref["kamere"]
    out = []
    for s in izvori(proj):
        k = kam[s["ime"]]
        greska = abs(s["pomak"] - k["pomak"]) * 1000
        smjer = "krenula nakon diktafona" if s["pomak"] > 0 else "krenula prije diktafona"
        out.append(ln("plus", f"<q>{e(s['ime'])}</q> {smjer} {broj(abs(s['pomak']), 2)} s, sat "
                              f"{'+' if s['drift_ppm'] > 0 else '−'}{broj(abs(s['drift_ppm']), 0)} ppm "
                              f"<span style='color:#7f8c99'>· stvarno {broj(abs(k['pomak']), 2)} s, "
                              f"{'+' if k['ppm'] > 0 else '−'}{broj(abs(k['ppm']), 0)} ppm · razlika "
                              f"{broj(greska, 0)} ms</span>"))
    return out


# ------------------------------------------------------------------ mozaik: tri kamere + program
def aktivne(kadrovi, od, do, imena):
    return M4.aktivne(kadrovi, od, do, imena)


def mozaik(proj, od, do, naslov, opis, out, rad):
    """Tri kamere (svaka iz svoje datoteke, vrijeme preračunato satom kamere: pomak + drift) i program
    (source.mp4) za dio od–do na crti programa; zvuk = diktafon iz programa."""
    rez = load(proj / "rezija.json")
    poc = float(rez.get("pocetak", 0.0))
    src = izvori(proj)
    imena = [s["ime"] for s in src]
    d = do - od
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    ins, fc = [], [f"color=c=0x11161d:s={EW}x{EH}:r=30:d={d:.3f}[bg]"]
    for i, s in enumerate(src):
        t0 = S.to_source(s, od + poc)
        pad = max(0.0, -t0 / s.get("brzina", 1.0))
        ins += ["-ss", f"{max(0.0, t0):.3f}", "-t", f"{d:.3f}", "-i", Path(s["datoteka"]).resolve()]
        # sat kamere: 1 s datoteke = 1/brzina s na crti diktafona
        fc.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{s.get('brzina', 1.0):.8f},fps=30:start_time=0,"
                  f"scale=384:216:force_original_aspect_ratio=decrease,pad=384:216:(ow-iw)/2:(oh-ih)/2:"
                  f"color=black,tpad=start_duration={pad:.3f}:color=black,setpts=PTS-STARTPTS[c{i}]")
    n = len(src)
    ins += ["-ss", f"{od:.3f}", "-t", f"{d:.3f}", "-i", (proj / "source.mp4").resolve()]
    x, y, w, h = M4.MOZ_PROG
    fc.append(f"[{n}:v]scale={w}:{h}[pr]")
    cur = "bg"
    for i, (cx, cy) in enumerate(M4.MOZ_KAM[:n]):
        fc.append(f"[{cur}][c{i}]overlay={cx}:{cy}:eof_action=pass[m{i}]")
        cur = f"m{i}"
    boxes = ",".join(f"drawbox=x={M4.MOZ_KAM[k][0] - 5}:y={M4.MOZ_KAM[k][1] - 5}:w=394:h=226:color=0xf4a259:t=5:"
                     f"enable='between(t,{a},{b})'" for a, b, k in aktivne(rez["kadrovi"], od, do, imena))
    lab = "drawtext=fontfile=f.ttf:textfile={f}:x={x}:y={y}:fontsize={s}:fontcolor={c}"
    tf = M4.tekst_datoteka
    fc.append(f"[{cur}][pr]overlay={x}:{y}" + (f",{boxes}" if boxes else "") + ","
              + lab.format(f=tf(rad, "moz_t.txt", naslov), x=x, y=38, s=22, c="0x7f8c99") + ","
              + lab.format(f=tf(rad, "moz_o.txt", opis), x=x, y=80, s=24, c="0xe9eef3") + ","
              + lab.format(f=tf(rad, "moz_p.txt", "PROGRAM (gotova režija)"), x=x, y=y + h + 16, s=20,
                           c="0xf4a259") + ","
              + lab.format(f=tf(rad, "moz_k.txt", "narančasto = kamera u programu"), x=x + w - 330,
                           y=y + h + 16, s=20, c="0x7f8c99")
              + f",fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25[v]")
    ff(*ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", f"{n}:a",
       "-af", f"afade=in:d=0.15,afade=out:st={d - 0.25:.3f}:d=0.25", *M4.ENC4, out.resolve(), cwd=rad)


def razgovor_prozor(proj, ref, duljina=15.0):
    """Dio razgovora (prije pjesme) s najviše izmjena krupnih kadrova dvaju govornika — na crti programa."""
    rez = load(proj / "rezija.json")
    poc = float(rez.get("pocetak", 0.0))
    kraj = (ref.get("pjesma") or {}).get("od", ref["trajanje"]) - poc - 2.0
    # samo dok snimaju sve kamere (mobitel može krenuti tek pola minute nakon diktafona)
    src = izvori(proj)
    pocetak = max([3.0] + [float(x.get("od", 0.0)) - poc + 1.0 for x in src])
    kraj = min([kraj] + [float(x["do"]) - poc - 1.0 for x in src if x.get("do") is not None])
    kad = [k for k in rez["kadrovi"] if k["do"] <= kraj]
    best, best_od = -1, 5.0
    for k in kad:
        od = k["od"] - 0.5
        if od < pocetak or od + duljina > kraj:
            continue
        u = [x for x in kad if od <= x["od"] < od + duljina]
        ocjena = len({x["kamera"] for x in u}) * 10 + len(u)
        if ocjena > best:
            best, best_od = ocjena, od
    return best_od, best_od + duljina


# ------------------------------------------------------------------ demo
def kartice(ep, rad, slicice, oznaka):
    ref = load(ep / "referenca.json")
    proj = ep / "projekt"
    pr = provjere(ep)
    sk = [float(m.group(1)) for n, p in pr.items() if n.startswith("sinkro ")
          for m in [re.search(r"najviše ([\d.]+) ms", p.get("opis", ""))] if m]
    oz = pr.get("slika = zvuk (bljesak/ton)", {})
    pg = pr.get("poglavlja na početku teme", {})
    kg = pr.get("kamera prati govornika", {})
    ch = load(proj / "reel_v1.chapters.json")["chapters"]
    pog_txt = "\n".join(f"{int(c['startTime'] // 60):02d}:{int(c['startTime'] % 60):02d} {c['title']}" for c in ch)
    mp3 = proj / "reel_v1.mp3"
    figs = []
    for ime, png, ft in slicice:
        shutil.copy(png, rad / "kartice" / png.name)
        figs.append(f"<figure><img src='{png.name}'><figcaption><b>{e(ime)}</b> · {e(opis_kamere(ime))}<br>"
                    f"bljesak u datoteci na <b>{fmt(ft, 2)}</b></figcaption></figure>")
    thumbs = f"<div class='thumbs'>{''.join(figs)}</div>"
    ud = kg.get("udio", {})
    av = oz.get("av_ms") or []
    ci = "".join(f"<div><h3>{e(c['naslov'])}</h3>" + "".join(f"<div>{e(r)}</div>" for r in c["redci"]) + "</div>"
                 for c in CI_MJERENJA)
    k = [
        M4.kartica("PROBNA EPIZODA U AUTU", "Tri kamere i diktafon u Renaultu 4",
                   ["Motor i cesta glasni kao govor, odjek kabine, svaka kamera svojim mikrofonom. Kamere su "
                    "uključene u <b>drugom trenutku</b>, satovi im idu različito (do 0,35 s na sat), a široka se "
                    "ugasila prije kraja.",
                    "Pet puta u epizodi „bljesne” u svim kamerama i diktafon pipne — u gotovom videu bljesak i "
                    "pisak moraju biti <b>zajedno</b>. Glasovi su sintetski; isto na pravom govoru mjeri GitHub "
                    "(zadnja kartica)."], top=TOP),
        M4.kartica("1 · ISTI TRENUTAK, TRI RAZLIČITA VREMENA",
                   tekst=[f"Bljesak na {fmt(oznaka, 1)} diktafona — u svakoj datoteci je na drugom mjestu:"],
                   extra=thumbs + f"<div><div class='tko'>SHOFE (samo po zvuku, bez pljeska)</div>"
                                  f"<div class='odg'>{''.join(sinkro_linije(ref, proj))}</div></div>", top=TOP),
        M4.kartica("2 · KAMERA PRATI GOVORNIKA", naredba="Montiraj epizodu, kamera neka prati onoga tko priča.",
                   linije=[ln("plus", f"svoj krupni kadar {ud.get('svoja', 0):.0%}, široki {ud.get('siroki', 0):.0%}"
                                      f", tuđi krupni {ud.get('tudja', 0):.0%} "
                                      "<span style='color:#7f8c99'>(rečenice od 1,5 s)</span>"),
                           ln("i", "široka kamera ugašena prije kraja → dalje samo krupni kadrovi"),
                           ln("i", "Marko i Ivan na snimci nisu pravi: usta se miču po glasu")], top=TOP),
        M4.kartica("3 · GOTOVA EPIZODA", naredba="Napravi epizodu, poglavlja i MP3.",
                   linije=[ln("plus", f"slika = zvuk: {len(av)} / {len(ref.get('oznake', []))} bljeskova, "
                                      f"slika − zvuk najviše {broj(max((abs(v) for v in av), default=0), 0)} ms "
                                      "(1 kadar = 33 ms)"),
                           ln("plus", "poglavlje teme stoji na prvoj riječi teme"
                                      + (f" ({broj(min(pg.get('razmak_s') or [0]), 2)}…"
                                         f"{broj(max(pg.get('razmak_s') or [0]), 2)} s prije)"
                                         if pg.get("razmak_s") else "")),
                           ln("plus", f"<q>reel_v1.mp3</q> za Spotify/Apple"
                                      + (f" · {mp3.stat().st_size / 1e6:.1f} MB".replace(".", ",")
                                         if mp3.exists() else "")),
                           ln("plus", f"sinkro sve tri kamere: najviše {broj(max(sk), 1)} ms od prave slike"
                              if sk else "sinkro: —")],
                   extra=f'<div class="mono">{e(pog_txt)}</div>', top=TOP),
        M4.kartica("PRAVI HRVATSKI GOVOR (FLEURS) U AUTU · GITHUB, LINUX I WINDOWS",
                   tekst=["Isti lanac na snimkama pravih ljudi, s bukom snimljenom u pravom autu (DEMAND), "
                          "kamere kao u ovom videu:"],
                   extra=f"<div class='ci'>{ci}</div>"
                         "<p>Probaj na svom: kratki isječak iz Renaulta, dvije kamere + zasebni zvuk, "
                         "sve u jednu mapu → „napravi epizodu iz ovih snimki”.</p>", top=TOP),
    ]
    d = rad / "kartice"
    land = ['<i class="land"></i>' + x for x in k]
    return M2.snimi_kartice(land, d, size=(EW, EH), extra_css=M4.CSS4 + CSS14)


def ep_dio(proj, od, do, rad):
    ch = load(proj / "reel_v1.chapters.json")["chapters"]
    total = dur(proj / "reel_v1.mp4")

    def f(out):
        parts = []
        for i, c in enumerate(ch):
            a = c["startTime"]
            z = ch[i + 1]["startTime"] if i + 1 < len(ch) else total + 1
            if z <= od or a >= do:
                continue
            tf = M4.tekst_datoteka(rad, f"pog_{i}.txt", f"{int(a // 60):02d}:{int(a % 60):02d} • {c['title']}")
            parts.append(f"drawtext=fontfile=f.ttf:textfile={tf}:x=24:y=h-56:fontsize=24:fontcolor=white:"
                         f"box=1:boxcolor=black@0.6:boxborderw=10:enable='between(t+{od:.3f},{a},{z})'")
        M4.dio_video(proj / "reel_v1.mp4", od, do, out, (EW, EH), "," + ",".join(parts) if parts else "", cwd=rad)
    return f


def napravi_demo(ep, rad):
    ref = load(ep / "referenca.json")
    proj = ep / "projekt"
    rez = load(proj / "rezija.json")
    poc = float(rez.get("pocetak", 0.0))
    (rad / "kartice").mkdir(exist_ok=True)
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    # oznaka bez teme, u razgovoru prije pjesme (sve tri kamere snimaju)
    oz = [o for o in ref["oznake"] if not o.get("tema")]
    t_oz = oz[0]["t"]
    slicice = kamere_u_trenutku(proj, t_oz, rad, "bljesak")
    png = kartice(ep, rad, slicice, t_oz)
    shutil.copy(png[1], DEMO / "M14_auto.png")
    r_od, r_do = razgovor_prozor(proj, ref)
    ch = load(proj / "reel_v1.chapters.json")["chapters"]
    t2 = next(c["startTime"] for c in ch if c["title"] == "Tema 2")
    total = dur(proj / "reel_v1.mp4")
    plan = [("k", png[0], 9.0), ("k", png[1], 11.0),
            ("f", lambda f: mozaik(proj, t_oz - poc - 3.0, t_oz - poc + 3.5, "1 · POSLIJE SINKRONIZACIJE",
                                   "Bljesak u sve tri kamere i pisak diktafona zajedno.", f, rad)),
            ("k", png[2], 7.0),
            ("f", lambda f: mozaik(proj, r_od, r_do, "2 · REŽIJA", "Marko i Ivan: kamera na onome tko govori.",
                                   f, rad)),
            ("k", png[3], 9.0),
            ("f", ep_dio(proj, max(0.0, t2 - 3.0), t2 + 7.0, rad)),
            ("f", ep_dio(proj, total - 12.0, total - 4.0, rad)),
            ("k", png[4], 10.0)]
    M4.slozi(plan, DEMO / "M14_auto.mp4", rad, (EW, EH))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep", help="već izmjerena epizoda (make_epizoda_dugo + mjerenje_lanca)")
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m14_"))
    rad.mkdir(parents=True, exist_ok=True)
    ep = Path(a.ep) if a.ep else rad / "ep"
    if not (ep / "lanac.json").exists():
        napravi_epizodu(ep)
    if not (ep / "projekt" / "reel_v1.mp4").exists():
        sys.exit(f"lanac nije napravio gotov video — vidi {ep / 'lanac_ispis.txt'}")
    DEMO.mkdir(exist_ok=True)
    napravi_demo(ep, rad)
    if not a.radna and not a.ep:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
