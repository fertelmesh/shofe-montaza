"""Demo za pregled prekretnice M15 (uvoz kakav stvarno stiže s mobitela i kamera) → demo/ (video ≤ 8 MB, slika).

  python tests/make_demo_m15.py                  sve (~6 min na 2 jezgre)
  python tests/make_demo_m15.py --radna MAPA     radna mapa ostaje (za provjeru)

Probne datoteke su one iz mjerenja uvoza (`make_uvoz.py`): 14 videa u formatima kakve daju iPhone (HDR HLG,
60 sl/s), Android (promjenjiv broj sličica, HDR10+), Insta360, GoPro, kamera (4:2:2 10-bit, 120 sl/s, MKV),
MOV / MP4 s pomaknutim zvukom ili slikom (edit list), stari mobitel (mono 44,1 kHz), video bez zvuka, i 4 zasebna
zvuka (WAV 24-bit, WAV 32-bit float 96 kHz, M4A, MP3). U svakoj: bijela strelica gore, sivi klin, četiri polja u
boji i dvaput bljesak + pisak 1 kHz (kao klapa).

Usporedba „prije" je stvarni stari kod (prepare.py prije M15.1b1, git 9e6292c~1) na istim datotekama: spoj 10
klipova i HDR iPhonea. „Zapis" je sličica točno kako je u datoteci (bez okreta i bez pretvorbe boja) — ono što
vidi alat koji ne čita metapodatke.

Što nastaje:
  demo/M15_uvoz.mp4    kartice: 14 formata prije/poslije · HDR iPhone (zapis / stari / sada / bez HDR-a) · spoj
                       10 klipova staro/novo · dijelovi spojenog videa (bljesak i pisak zajedno) · pitanje Marku
  demo/M15_uvoz.png    svih 14 formata: zapis → nakon uvoza, s izmjerenim okretom, slikom − zvukom i bojama
"""
import argparse
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m2 as M2  # noqa: E402
import make_demo_m4 as M4  # noqa: E402  (kartice, dijelovi videa, slaganje)
import make_uvoz as MU  # noqa: E402
import mjerenje_uvoza as MJ  # noqa: E402

ROOT, FONTS, DEMO = M2.ROOT, M2.FONTS, M2.DEMO
ff, load, e = M2.ff, M2.load, M2.e
EW, EH = M4.EW, M4.EH
TOP = "PREGLED M15 · UVOZ S MOBITELA I KAMERA"
STARI_GIT = "9e6292c~1"          # prepare.py prije M15.1b1 (spoj klipova i HDR)
T_SL = 0.5                       # s: sličica prije prvog bljeska

# kratko ime i opis za karticu (redom kao u make_uvoz.VIDEO)
IMENA = {
    "iphone_hlg": ("iPhone, HDR", "HEVC 10-bit HLG · uspravno (90°) · 2 zvučna zapisa"),
    "iphone_sdr60": ("iPhone, 60 sl/s", "H.264 · uspravno (−90°)"),
    "android_vfr": ("Android", "promjenjiv broj sličica · −90°"),
    "android_hdr10": ("Android HDR10+", "HEVC 10-bit PQ · naopako (180°)"),
    "insta360_9x16": ("Insta360 9:16", "izvoz iz Studija · H.264"),
    "insta360_16x9": ("Insta360 16:9", "H.265 · 29,97 sl/s"),
    "gopro": ("GoPro", "HEVC 59,94 · timecode + dodatni zapis"),
    "kamera_422": ("Kamera", "H.264 4:2:2 10-bit · 50 sl/s · PCM 24-bit"),
    "kamera_120": ("Usporena snimka", "H.264 · 120 sl/s"),
    "kamera_24_mkv": ("OBS / MKV", "23,976 sl/s · Opus"),
    "mov_zvuk_kasni": ("MOV, zvuk kasni", "zvuk počinje 0,5 s iza slike"),
    "mp4_slika_kasni": ("MP4, slika kasni", "slika počinje 0,3 s iza zvuka"),
    "mono_44k": ("Stariji mobitel", "25 sl/s · mono 44,1 kHz"),
    "bez_zvuka": ("Dron / snimka zaslona", "bez zvuka"),
}
MOBITELI = ["iphone_hlg", "iphone_sdr60", "android_vfr", "android_hdr10", "insta360_9x16", "insta360_16x9", "gopro"]
KAMERE = ["kamera_422", "kamera_120", "kamera_24_mkv", "mov_zvuk_kasni", "mp4_slika_kasni", "mono_44k", "bez_zvuka"]

CSS15 = """
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px 16px;margin-top:-6px}
.cell{background:#0b0f14;border-radius:12px;padding:9px 11px;display:flex;flex-direction:column;gap:5px}
.par{display:flex;align-items:center;gap:6px;justify-content:center}
.box{width:112px;height:112px;display:flex;align-items:center;justify-content:center;background:#05080b;
 border-radius:6px;overflow:hidden}
.box img{max-width:112px;max-height:112px}
.par span{color:#f4a259;font-weight:900;font-size:22px}
.ime{font-size:17px;color:#fff;font-weight:900;line-height:1.15}
.ime small{display:block;font-size:12.5px;color:#9fb0bf;font-weight:600}
.br{font-size:14px;line-height:1.3;color:#cfd8e0}
.br .ok{color:#4caf7a;font-weight:900}.br .ne{color:#e07a5f;font-weight:900}
.leg{justify-content:center;gap:10px}
.leg div{font-size:16px;line-height:1.35;color:#cfd8e0}
.hdr{display:flex;gap:16px;align-items:flex-start}
.hdr figure{margin:0;flex:1;display:flex;flex-direction:column;gap:6px;align-items:center}
.hdr img{height:300px;border-radius:6px}
.hdr .lezi{height:168px;margin:66px 0}
.hdr figcaption{font-size:18px;line-height:1.3;color:#cfd8e0;text-align:center}
.hdr figcaption b{color:#fff}
.bars{display:flex;flex-direction:column;gap:5px}
.bar{display:grid;grid-template-columns:270px 1fr 1fr;gap:12px;align-items:center;font-size:17px}
.bar .n{color:#e9eef3;white-space:nowrap;overflow:hidden}
.bar .t{height:20px;position:relative;background:#0b0f14;border-radius:4px}
.bar .t i{position:absolute;left:0;top:0;bottom:0;border-radius:4px}
.bar .t em{position:absolute;left:6px;top:0;font-style:normal;font-size:15px;line-height:20px;color:#fff;font-weight:800}
.bar.h{font-size:16px;color:#9fb0bf;font-weight:800;letter-spacing:.06em}
"""


def broj(x, dec=0):
    x = round(x, dec) + 0.0          # bez „−0"
    return f"{x:.{dec}f}".replace(".", ",").replace("-", "−")


def ok(v):
    return "<span class='ok'>✓</span>" if v else "<span class='ne'>✗</span>"


# ------------------------------------------------------------------ mjerenje (novi i stari kod)
def stari_kod(rad):
    """prepare.py i common.py prije M15.1b1 (git archive) → mapa sa scripts/."""
    d = rad / "stari"
    if not (d / "shofe-montaza" / "scripts" / "prepare.py").exists():
        tar = subprocess.run(["git", "archive", STARI_GIT, "shofe-montaza/scripts"], cwd=ROOT, capture_output=True,
                             check=True).stdout
        d.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(d)
    return d / "shofe-montaza" / "scripts"


def nova_mapa(izlaz, prije):
    nove = [p for p in izlaz.iterdir() if p.is_dir() and p not in prije]
    return nove[0] if len(nove) == 1 else None


def izmjeri(fn, izlaz, *args, scripts=None):
    """Pozovi mjerenje (mjeri_video / mjeri_spoj) sa zadanim scripts/ → (rezultat, mapa projekta)."""
    stari = MJ.SCRIPTS
    MJ.SCRIPTS = scripts or stari
    prije = set(p for p in izlaz.iterdir() if p.is_dir())
    try:
        r = fn(*args)
    finally:
        MJ.SCRIPTS = stari
    return r, nova_mapa(izlaz, prije)


def mjerenja(uvoz, rad):
    istina = MU.napravi(uvoz) if not (uvoz / "uvoz.json").exists() else load(uvoz / "uvoz.json")
    rez = {"video": {}, "zvuk": {}, "mape": {}}
    for ime, c in istina["datoteke"].items():
        if c["vrsta"] == "video":
            r, m = izmjeri(MJ.mjeri_video, uvoz, ime, c, uvoz, istina)
            rez["video"][ime], rez["mape"][ime] = r, m
        else:
            rez["zvuk"][ime] = MJ.mjeri_zvuk(ime, c, uvoz, istina)
        print(MJ.redak(rez["video"].get(ime) or rez["zvuk"][ime]), flush=True)
    for fmt in ("16:9", "9:16"):
        r, m = izmjeri(MJ.mjeri_spoj, uvoz, uvoz, istina, fmt)
        rez[f"spoj {fmt}"], rez["mape"][f"spoj {fmt}"] = r, m
        print(MJ.redak(r), flush=True)
    st = stari_kod(rad)
    r, m = izmjeri(MJ.mjeri_spoj, uvoz, uvoz, istina, "16:9", scripts=st)
    rez["stari spoj"], rez["mape"]["stari spoj"] = r, m
    print("stari:", MJ.redak(r), flush=True)
    c = istina["datoteke"]["iphone_hlg"]
    r, m = izmjeri(MJ.mjeri_video, uvoz, "iphone_hlg", c, uvoz, istina, scripts=st)
    rez["stari hdr"], rez["mape"]["stari hdr"] = r, m
    print("stari:", MJ.redak(r), flush=True)
    rez["istina"] = istina
    return rez


# ------------------------------------------------------------------ sličice
def slicica(src, out, t=T_SL, zapis=False, vf=None):
    """PNG sličica; zapis=True → kako je u datoteci (bez okreta, bez pretvorbe boja)."""
    args = ["-y", "-v", "error"] + (["-noautorotate"] if zapis else []) + ["-ss", f"{t:.3f}", "-i", Path(src).resolve(),
                                                                         "-frames:v", "1"]
    f = "scale=360:360:force_original_aspect_ratio=decrease:flags=bicubic"
    args += ["-vf", (vf + "," if vf else "") + f, Path(out).resolve()]
    ff(*args)
    return Path(out)


def slicice(rez, rad):
    d = rad / "kartice"
    d.mkdir(parents=True, exist_ok=True)
    uvoz = rad / "uvoz"
    out = {}
    for ime, c in rez["istina"]["datoteke"].items():
        if c["vrsta"] != "video" or not rez["mape"].get(ime):
            continue
        out[ime] = (slicica(uvoz / c["datoteka"], d / f"{ime}_zapis.png", zapis=True),
                    slicica(rez["mape"][ime] / "source.mp4", d / f"{ime}_shofe.png"))
    if rez["mape"].get("stari hdr"):
        out["stari hdr"] = slicica(rez["mape"]["stari hdr"] / "source.mp4", d / "iphone_hlg_stari.png")
    return out


# ------------------------------------------------------------------ kartice
def po_klipu(r, istina):
    """Rezultat mjeri_spoj → slika − zvuk (ms) na prvom bljesku svakog klipa; None za klip bez zvuka.
    mjeri_spoj daje po dvije vrijednosti (oba bljeska) samo za klipove sa zvukom."""
    out, i = [], 0
    for k in r["klipovi"]:
        if istina["datoteke"][k].get("zvuk"):
            out.append(r["slika_zvuk_ms"][i])
            i += len(istina["bljesci"])
        else:
            out.append(None)
    return out


def celija(ime, r, sl):
    naziv, opis = IMENA[ime]
    if not r.get("ucitan"):
        return f"<div class='cell'><div class='ime'>{e(naziv)}</div><div class='br'>{ok(False)} ne učita se</div></div>"
    sz = r.get("slika_zvuk_ms")
    sz_txt = (f"slika − zvuk {broj(max(abs(v) for v in sz))} ms" if sz else "bez zvuka → dodana tišina")
    hdr = " iz HDR-a" if r.get("svjetla") else ""
    br = (f"{ok(r['okret_ok'])} okret ({r['strelica']}) · {ok(r['klin_ok'])} boje{hdr}<br>"
          f"{ok(r['slika_zvuk_ok'])} {sz_txt}<br>{ok(r['vrijeme_ok'])} bljesak na {broj(r['bljesci'][0], 2)} s")
    a, b = sl
    return (f"<div class='cell'><div class='par'><div class='box'><img src='{a.name}'></div><span>→</span>"
            f"<div class='box'><img src='{b.name}'></div></div>"
            f"<div class='ime'>{e(naziv)}<small>{e(opis)}</small></div><div class='br'>{br}</div></div>")


def kartice(rez, sl, rad):
    v, istina = rez["video"], rez["istina"]
    sve = list(v.values()) + list(rez["zvuk"].values()) + [rez["spoj 16:9"], rez["spoj 9:16"]]
    prolaz = sum(1 for r in sve if r.get("prolaz"))
    zv = rez["zvuk"]
    zv_ms = max(abs(x) for r in zv.values() for x in r["pisak_ms"] if x is not None)
    leg1 = ("<div class='cell leg'><div><b>lijevo</b>: sličica kako je zapisana u datoteci (bez okreta i boja — "
            "tako je vidi alat koji ne čita metapodatke)</div><div><b>desno</b>: nakon uvoza u Shofe "
            "(<q>prepare.py</q>)</div></div>")
    zv_txt = ", ".join(e(IMENA_ZVUK[k]) for k in zv)
    leg2 = (f"<div class='cell leg'><div><b>Zasebni zvuk</b> (diktafon): {zv_txt}</div>"
            f"<div>{ok(all(r['prolaz'] for r in zv.values()))} pisak na mjestu ±{broj(zv_ms, 1)} ms</div></div>")
    g1 = "<div class='grid'>" + "".join(celija(i, v[i], sl[i]) for i in MOBITELI if i in v) + leg1 + "</div>"
    g2 = "<div class='grid'>" + "".join(celija(i, v[i], sl[i]) for i in KAMERE if i in v) + leg2 + "</div>"

    # HDR: zapis / stari / sada / bez HDR-a
    sh = rez["stari hdr"]
    nh = v["iphone_hlg"]
    ist = sl["insta360_9x16"][1]

    def zel(r):
        return f"sivi klin ±{broj(r['klin_odstupanje'])} od cilja"
    figs = [(sl["iphone_hlg"][0], "lezi", "<b>Zapis u datoteci</b><br>položeno, isprano"),
            (sl["stari hdr"], "", f"<b>Stari Shofe (0.99.11)</b><br>bijela {broj(sh['bijela'])} / 255<br>{zel(sh)}"),
            (sl["iphone_hlg"][1], "", f"<b>Shofe sada</b><br>bijela {broj(nh['bijela'])} / 255<br>{zel(nh)}"),
            (ist, "", "<b>Isti kadar bez HDR-a</b><br>(cilj)")]
    hdr = "<div class='hdr'>" + "".join(f"<figure><img class='{c}' src='{p.name}'><figcaption>{t}</figcaption></figure>"
                                        for p, c, t in figs) + "</div>"

    # spoj: slika − zvuk po klipu, staro / sada (prvi bljesak svakog klipa sa zvukom)
    ns, ss = rez["spoj 16:9"], rez["stari spoj"]
    nk, sk = po_klipu(ns, istina), po_klipu(ss, istina)
    mx = max([abs(x) for x in nk + sk if x is not None] + [40.0])

    def t(x, boja):
        if x is None:
            return "<div class='t'><em style='color:#7f8c99'>bez zvuka</em></div>"
        w = max(2.0, abs(x) / mx * 100)
        return (f"<div class='t'><i style='width:{w:.1f}%;background:{boja}'></i>"
                f"<em>{broj(x)} ms</em></div>")
    redci = ["<div class='bar h'><div>KLIP U SPOJU</div><div>STARI SHOFE</div><div>SHOFE SADA</div></div>"]
    for i, (k, a, b) in enumerate(zip(ns["klipovi"], sk, nk), 1):
        redci.append(f"<div class='bar'><div class='n'>{i:2d}. {e(IMENA[k][0])}</div>"
                     f"{t(a, '#c8553d' if a is not None and abs(a) > 34 else '#3d5a80')}{t(b, '#4caf7a')}</div>")
    bars = "<div class='bars'>" + "".join(redci) + "</div>"

    k = [
        M4.kartica("UVOZ KAKAV STVARNO STIŽE", "14 vrsta videa i 4 vrste zvuka, bez ručnog rada",
                   [f"Probne snimke u istim formatima kao iPhone, Android, Insta360, GoPro, kamera i diktafon: "
                    f"isti kodek, HDR, okret u metapodacima, promjenjiv broj sličica, pomaknut zvuk. U svakoj su "
                    f"strelica gore, sivi klin, četiri boje i dvaput <b>bljesak + pisak</b> (kao klapa).",
                    f"<b>{prolaz} / {len(sve)}</b> prolazi: okret, boje, slika = zvuk, trajanje — i kad se 10 klipova "
                    f"spoji u jedan video."], top=TOP),
        M4.kartica("1 · MOBITELI I INSTA360", extra=g1, top=TOP),
        M4.kartica("2 · KAMERE I POSEBNI SLUČAJEVI", extra=g2, top=TOP),
        M4.kartica("3 · iPHONE HDR (HLG) U OBIČNE BOJE", extra=hdr +
                   "<p style='font-size:21px'>Isto i u podcastu iz više kamera: kadar programa, uspravni isječak, "
                   "mozaik sinkronizacije, špica i pozadina čitaju original kamere — svih 7 mjesta sada pretvara "
                   "HDR (prije: zelena maslinasta, koža siva).</p>", top=TOP),
        M4.kartica("4 · 10 KLIPOVA SPOJENO: SLIKA − ZVUK NA BLJESKU",
                   extra=bars + f"<p style='font-size:21px'>Stari kod: zvuk je od spoja do spoja sve više kasnio "
                                f"(do {broj(max(abs(x) for x in sk if x is not None))} ms — vidi se na usnama). Sada najviše "
                                f"{broj(max(abs(x) for x in nk if x is not None))} ms; 1 kadar = 33 ms.</p>", top=TOP),
        M4.kartica("PROBAJ NA SVOJIM SNIMKAMA",
                   "Koje mobitele i kamere stvarno koristiš?",
                   ["Do sada pretpostavljam <b>iPhone + Insta360 + GoPro</b> (i diktafon za podcast). Napiši u "
                    "issueu „Pregled M15” što snimaš i pošalji po jedan kratki klip (5–10 s) sa svakog — kamo, "
                    "piše u issueu #38.",
                    "Na laptopu: stavi nekoliko klipova s mobitela u jednu mapu i reci Claudeu „napravi reel iz "
                    "ovih klipova”. Jesu li svi uspravni, jesu li boje kao na mobitelu, je li zvuk s usnama?"],
                   top=TOP),
    ]
    d = rad / "kartice"
    land = ['<i class="land"></i>' + x for x in k]
    return M2.snimi_kartice(land, d, size=(EW, EH), extra_css=M4.CSS4 + CSS15)


IMENA_ZVUK = {"diktafon_wav24": "WAV 24-bit", "diktafon_f32_96k": "WAV 32-bit float 96 kHz",
              "mobitel_m4a": "M4A s mobitela", "mp3_44k": "MP3 44,1 kHz"}


# ------------------------------------------------------------------ video
def natpis(rad, ime, tekst):
    tf = M4.tekst_datoteka(rad, ime, tekst)
    return (f"drawtext=fontfile=f.ttf:textfile={tf}:x=24:y=h-60:fontsize=26:fontcolor=white:"
            f"box=1:boxcolor=black@0.65:boxborderw=12")


def dio_spoja(src, od, do, tekst, rad, ime, uspravno=False):
    def f(out):
        d = do - od
        sc = f"scale=-2:{EH},pad={EW}:{EH}:(ow-iw)/2:0:color=0x11161d" if uspravno else f"scale={EW}:{EH}"
        vf = (f"{sc},{natpis(rad, ime + '.txt', tekst)},fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25")
        ff("-ss", f"{od:.3f}", "-t", f"{d:.3f}", "-i", Path(src).resolve(), "-vf", vf,
           "-af", f"afade=in:d=0.1,afade=out:st={d - 0.2:.3f}:d=0.2", *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def mmss(t):
    return f"{int(t // 60)}:{t % 60:04.1f}".replace(".", ",")


def napravi_demo(rez, rad):
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    sl = slicice(rez, rad)
    png = kartice(rez, sl, rad)
    # slika: oba popisa formata jedan ispod drugog
    ff("-y", "-v", "error", "-i", png[1].resolve(), "-i", png[2].resolve(), "-filter_complex", "vstack=inputs=2",
       (DEMO / "M15_uvoz.png").resolve())
    plan = [("k", png[0], 9.0), ("k", png[1], 13.0), ("k", png[2], 13.0), ("k", png[3], 11.0), ("k", png[4], 11.0)]
    # spojeni 16:9 video: prvi, sedmi i zadnji klip sa zvukom, oko oba bljeska
    m = rez["mape"]["spoj 16:9"]
    pj = load(m / "project.json")
    klipovi = rez["spoj 16:9"]["klipovi"]
    sa_zvukom = [i for i, k in enumerate(klipovi) if rez["istina"]["datoteke"][k].get("zvuk")]
    for i in (sa_zvukom[0], sa_zvukom[len(sa_zvukom) // 2], sa_zvukom[-1]):
        cl = pj["clips"][i]
        k = klipovi[i]
        plan.append(("f", dio_spoja(m / "source.mp4", cl["start"] + 0.4, cl["start"] + 3.6,
                                    f"spoj 10 klipova · klip {i + 1}: {IMENA[k][0]} · od {mmss(cl['start'])} "
                                    f"· bljesak i pisak zajedno", rad, f"spoj_{i}")))
    m9 = rez["mape"]["spoj 9:16"]
    pj9 = load(m9 / "project.json")
    k9 = rez["spoj 9:16"]["klipovi"]
    i = k9.index("iphone_hlg") if "iphone_hlg" in k9 else 0
    cl = pj9["clips"][i]
    plan.append(("f", dio_spoja(m9 / "source.mp4", cl["start"] + 0.4, cl["start"] + 3.6,
                                f"uspravno · {IMENA[k9[i]][0]} → obične boje", rad, "spoj9", uspravno=True)))
    plan.append(("k", png[5], 11.0))
    M4.slozi(plan, DEMO / "M15_uvoz.mp4", rad, (EW, EH))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m15_"))
    rad.mkdir(parents=True, exist_ok=True)
    uvoz = rad / "uvoz"
    uvoz.mkdir(exist_ok=True)
    rez = mjerenja(uvoz, rad)
    (rad / "mjerenje_demo.json").write_text(json.dumps({k: v for k, v in rez.items() if k != "mape"},
                                                       ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    DEMO.mkdir(exist_ok=True)
    napravi_demo(rez, rad)
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
