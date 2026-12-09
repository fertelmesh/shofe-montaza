"""M15.1a: probne datoteke kakve stvarno stižu s mobitela, Insta360, GoPro, kamera i diktafona.

Prave snimke još nisu stigle (#38), pa se uvoz (`prepare.py`, `sinkro.decode`) mjeri na sintetskim datotekama
u ISTIM formatima: isti kodek, dubina boje, boje (HLG / PQ), okret u metapodacima (slika zapisana položeno,
prikaz uspravan), promjenjiv broj sličica, pomak zvuka u MOV-u (edit list), više zvučnih zapisa, dodatni
zapisi (timecode, titl), mono 44,1 kHz, bez zvuka. Izvori za formate: ODLUKE.md (M15.1a).

Svaki video (5 s, u orijentaciji kako ga čovjek vidi na mobitelu):
  - siva pozadina, bijela „strelica gore" (pravokutnik pri vrhu, na sredini) → provjera okreta
  - sivi klin od 8 polja na sredini slike (RGB 0, 36, … 255) → provjera boja (HDR → SDR)
  - četiri polja u boji iznad klina (crvena, zelena, plava, koža; BT.709) → zasićenje i ton nakon HDR → SDR
  - bljesak (cijela slika bijela 100 ms) na 1,0 s i 3,0 s, istodobno pisak 1 kHz 100 ms → slika − zvuk
Zasebni zvuk (5 s): samo pisci na 1,0 s i 3,0 s.

  python tests/make_uvoz.py IZLAZ [--samo iphone_hlg,android_vfr]   → IZLAZ/<ime>.<ext> + IZLAZ/uvoz.json
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

TRAJANJE = 5.0
BLJESCI = (1.0, 3.0)          # s; bljesak slike i pisak zvuka počinju istodobno
BLJESAK_S = 0.1
PISAK_HZ = 1000.0
KLIN_RGB = (0, 36, 73, 109, 146, 182, 219, 255)
KLIN_Y = (0.45, 0.55)         # visina klina (dio slike, u prikazu)
KLIN_X = (0.20, 0.80)
STRELICA = (0.45, 0.03, 0.10, 0.09)   # x, y, širina, visina (dio slike, u prikazu)
# Polja u boji (M15.1b2): zasićene boje kakve su u kadru podcasta (crvena jakna, zeleno lišće, plavo nebo /
# majica) i koža. RGB u BT.709 (SDR istina); u HDR snimci ista boja u BT.2020 (hdr_filtar).
BOJE = {"crvena": (200, 40, 40), "zelena": (40, 170, 60), "plava": (40, 70, 200), "koza": (224, 172, 140)}
BOJE_Y = (0.30, 0.38)         # visina reda polja (dio slike, u prikazu); polja dijele KLIN_X na 4 jednaka dijela
POZADINA = 0x50               # siva pozadina (RGB), tamnija od svijetlih polja klina

# Okret: slika se zapiše okrenuta, a metapodatak (display matrix) kaže playeru kako je vratiti.
# ffmpeg `-display_rotation` je kut u smjeru suprotnom od kazaljke; ffprobe ga ispisuje kao „rotation".
OKRET = {
    0: None,
    90: "transpose=1",          # zapis = prikaz okrenut u smjeru kazaljke → prikaz = zapis okrenut natrag
    -90: "transpose=2",
    180: "hflip,vflip",
}

# Matrica probnih datoteka. w × h = prikaz (kako čovjek vidi), okret = kut u metapodacima.
VIDEO = {
    "iphone_hlg": {"opis": "iPhone (Kamera, HDR uključen): HEVC 10-bit HLG BT.2020, uspravno (okret 90°), MOV, "
                           "AAC 48 kHz + drugi zvučni zapis (kao APAC prostorni zvuk iza AAC-a) + timecode",
                   "ext": ".mov", "w": 720, "h": 1280, "fps": "30", "okret": 90, "kodek": "hevc10",
                   "boje": "hlg", "zvuk": "aac48", "drugi_zvuk": True, "timecode": True},
    "iphone_sdr60": {"opis": "iPhone bez HDR-a: H.264 60 sl/s, uspravno naopako (okret −90°), MOV",
                     "ext": ".mov", "w": 720, "h": 1280, "fps": "60", "okret": -90, "kodek": "h264",
                     "zvuk": "aac48"},
    "android_vfr": {"opis": "Android: H.264 promjenjiv broj sličica (≈ 27 sl/s, sličice ispadaju nepravilno), uspravno "
                            "(okret −90°), MP4, AAC 48 kHz",
                    "ext": ".mp4", "w": 720, "h": 1280, "fps": "60", "vfr": True, "okret": -90, "kodek": "h264",
                    "zvuk": "aac48"},
    "android_hdr10": {"opis": "Android (Samsung HDR10+): HEVC 10-bit PQ BT.2020, položeno naopako (okret 180°), MP4",
                      "ext": ".mp4", "w": 1280, "h": 720, "fps": "30", "okret": 180, "kodek": "hevc10",
                      "boje": "pq", "zvuk": "aac48"},
    "insta360_9x16": {"opis": "Insta360 Studio izvoz 9:16: H.264 30 sl/s, bez okreta, MP4", "ext": ".mp4",
                      "w": 720, "h": 1280, "fps": "30", "okret": 0, "kodek": "h264", "zvuk": "aac48"},
    "insta360_16x9": {"opis": "Insta360 Studio izvoz 16:9: H.265 29,97 sl/s, MP4", "ext": ".mp4",
                      "w": 1280, "h": 720, "fps": "30000/1001", "okret": 0, "kodek": "hevc8", "zvuk": "aac48"},
    "gopro": {"opis": "GoPro: HEVC 59,94 sl/s, MP4 s timecode zapisom i dodatnim (ne-AV) zapisom iza zvuka",
              "ext": ".mp4", "w": 1280, "h": 720, "fps": "60000/1001", "okret": 0, "kodek": "hevc8",
              "zvuk": "aac48", "timecode": True, "titl": True},
    # 1920 × 1080 kao prava kamera (1280 × 720 10-bit 4:2:2 mov muxer označi kao AVC-Intra „ai1q", a PCM 24-bit
    # u MP4 („ipcm") ffmpeg 6.1 krivo pročita kao 32-bit — oboje greška pri pisanju probne datoteke, ne kamere)
    "kamera_422": {"opis": "Kamera (Panasonic / Canon / Sony): H.264 4:2:2 10-bit 50 sl/s, MOV, PCM 24-bit 48 kHz",
                   "ext": ".mov", "w": 1920, "h": 1080, "fps": "50", "okret": 0, "kodek": "h264_422",
                   "zvuk": "pcm24"},
    "kamera_120": {"opis": "Usporena snimka: H.264 120 sl/s, MP4", "ext": ".mp4", "w": 1280, "h": 720,
                   "fps": "120", "okret": 0, "kodek": "h264", "zvuk": "aac48"},
    "kamera_24_mkv": {"opis": "Filmskih 23,976 sl/s u MKV-u (OBS / neke kamere), Opus zvuk", "ext": ".mkv",
                      "w": 1280, "h": 720, "fps": "24000/1001", "okret": 0, "kodek": "h264", "zvuk": "opus"},
    "mov_zvuk_kasni": {"opis": "MOV u kojem zvuk počinje 0,5 s iza slike (edit list; neke kamere i snimke zaslona)",
                       "ext": ".mov", "w": 1280, "h": 720, "fps": "30", "okret": 0, "kodek": "h264",
                       "zvuk": "aac48", "zvuk_pomak": 0.5},
    "mp4_slika_kasni": {"opis": "MP4 u kojem slika počinje 0,3 s iza zvuka (edit list)", "ext": ".mp4",
                        "w": 1280, "h": 720, "fps": "30", "okret": 0, "kodek": "h264", "zvuk": "aac48",
                        "slika_pomak": 0.3},
    "mono_44k": {"opis": "Stariji mobitel / kamera: H.264 25 sl/s, AAC mono 44,1 kHz", "ext": ".mp4",
                 "w": 1280, "h": 720, "fps": "25", "okret": 0, "kodek": "h264", "zvuk": "aac44_mono"},
    "bez_zvuka": {"opis": "Video bez zvuka (dron, snimka zaslona)", "ext": ".mp4", "w": 1280, "h": 720,
                  "fps": "30", "okret": 0, "kodek": "h264", "zvuk": None},
}

ZVUK = {
    "diktafon_wav24": {"opis": "Zasebni zvuk (Zoom / Tascam / lav): WAV 24-bit 48 kHz stereo", "ext": ".wav",
                       "kodek": ["-c:a", "pcm_s24le"], "sr": 48000, "ch": 2},
    "diktafon_f32_96k": {"opis": "WAV 32-bit float 96 kHz (Zoom F3 / H1 XLR)", "ext": ".wav",
                         "kodek": ["-c:a", "pcm_f32le"], "sr": 96000, "ch": 2},
    "mobitel_m4a": {"opis": "Diktafon na mobitelu: M4A (AAC) 48 kHz mono", "ext": ".m4a",
                    "kodek": ["-c:a", "aac", "-b:a", "128k"], "sr": 48000, "ch": 1},
    "mp3_44k": {"opis": "MP3 44,1 kHz stereo", "ext": ".mp3", "kodek": ["-c:a", "libmp3lame", "-b:a", "192k"],
                "sr": 44100, "ch": 2},
}


def fps_broj(fps):
    a, _, b = str(fps).partition("/")
    return float(a) / float(b or 1)


def bljesak_izraz(pomak=0.0):
    """Izraz za `enable`/zvuk: 1 za vrijeme bljeskova (u vremenu sadržaja, pomaknuto za `pomak`)."""
    return "+".join(f"between(t,{t - pomak:.3f},{t - pomak + BLJESAK_S - 1e-4:.4f})" for t in BLJESCI)


def slika_filtar(w, h, pomak=0.0):
    """Sadržaj u prikazu (w × h): pozadina, klin, strelica, bljeskovi. `pomak` (s): sadržaj kasni (edit list)."""
    f = []
    x0, x1 = int(w * KLIN_X[0]), int(w * KLIN_X[1])
    y0, y1 = int(h * KLIN_Y[0]), int(h * KLIN_Y[1])
    sir = (x1 - x0) / len(KLIN_RGB)
    for i, g in enumerate(KLIN_RGB):
        f.append(f"drawbox=x={int(x0 + i * sir)}:y={y0}:w={int(sir) + 1}:h={y1 - y0}:c=0x{g:02x}{g:02x}{g:02x}:t=fill")
    by0, by1 = int(h * BOJE_Y[0]), int(h * BOJE_Y[1])
    bsir = (x1 - x0) / len(BOJE)
    for i, (r, g, b) in enumerate(BOJE.values()):
        f.append(f"drawbox=x={int(x0 + i * bsir)}:y={by0}:w={int(bsir) + 1}:h={by1 - by0}:c=0x{r:02x}{g:02x}{b:02x}:t=fill")
    sx, sy, sw, sh = STRELICA
    f.append(f"drawbox=x={int(w * sx)}:y={int(h * sy)}:w={int(w * sw)}:h={int(h * sh)}:c=white:t=fill")
    f.append(f"drawbox=x=0:y=0:w={w}:h={h}:c=white:t=fill:enable='{bljesak_izraz(pomak)}'")
    return ",".join(f)


def zvuk_izraz(pomak=0.0):
    return f"0.5*sin(2*PI*{PISAK_HZ:g}*t)*({bljesak_izraz(pomak)})"


def ffmpeg_run(cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg nije uspio: {' '.join(map(str, cmd))}\n{r.stderr[-1500:]}")
    return r


def video_kodek(k, boje=None):
    if k == "h264":
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    if k == "h264_422":
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv422p10le",
                "-profile:v", "high422", "-tag:v", "avc1"]
    if k in ("hevc8", "hevc10"):
        pix = "yuv420p10le" if k == "hevc10" else "yuv420p"
        x265 = "log-level=error"
        boj = []
        if boje:
            trc = {"hlg": "arib-std-b67", "pq": "smpte2084"}[boje]
            x265 += f":colorprim=bt2020:transfer={trc}:colormatrix=bt2020nc"
            boj = ["-color_primaries", "bt2020", "-color_trc", trc, "-colorspace", "bt2020nc", "-color_range", "tv"]
        return ["-c:v", "libx265", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", pix, "-tag:v", "hvc1",
                "-x265-params", x265] + boj
    raise ValueError(k)


# Svjetla iznad SDR bijele (nebo, lampa, odsjaj) — samo u HDR snimci: dva polja ispod klina, zadana izravno kao
# HDR signal (dio 0–1). HLG 0,88 ≈ 500 cd/m², 1,0 = 1000 cd/m²; PQ 0,70 ≈ 600, 0,75 ≈ 1000 cd/m².
SVJETLA = {"hlg": (0.88, 1.0), "pq": (0.70, 0.75)}
SVJETLA_MJESTA = ((0.30, 0.68, 0.15, 0.08), (0.55, 0.68, 0.15, 0.08))   # x, y, š, v (dio slike, u prikazu)


def hdr_filtar(boje, w, h):
    """SDR sadržaj → HDR signal kako ga snima mobitel: SDR bijela = 203 cd/m² (BT.2408: HLG 75 %, PQ 58 %),
    plus dva polja svjetlija od SDR bijele (SVJETLA)."""
    trc = {"hlg": "arib-std-b67", "pq": "smpte2084"}[boje]
    f = ("format=gbrpf32le,zscale=tin=bt709:pin=bt709:min=gbr:rin=full:t=linear:p=bt2020:m=gbr:r=full:npl=203,"
         f"zscale=tin=linear:pin=bt2020:min=gbr:rin=full:t={trc}:p=bt2020:m=bt2020nc:r=tv:npl=203,format=yuv420p10le")
    for (x, y, sw, sh), sig in zip(SVJETLA_MJESTA, SVJETLA[boje]):
        g = int(round(sig * 255))        # siva RGB g → Y = 16 + g·219/255 (TV) = signal `sig`
        f += f",drawbox=x={int(w * x)}:y={int(h * y)}:w={int(w * sw)}:h={int(h * sh)}:c=0x{g:02x}{g:02x}{g:02x}:t=fill"
    return f


def zvuk_kodek(z):
    return {
        "aac48": ["-c:a:0", "aac", "-b:a:0", "192k", "-ar:a:0", "48000", "-ac:a:0", "2"],
        "aac44_mono": ["-c:a:0", "aac", "-b:a:0", "96k", "-ar:a:0", "44100", "-ac:a:0", "1"],
        "pcm24": ["-c:a:0", "pcm_s24le", "-ar:a:0", "48000", "-ac:a:0", "2"],
        "opus": ["-c:a:0", "libopus", "-b:a:0", "128k", "-ar:a:0", "48000", "-ac:a:0", "2"],
    }[z]


def napravi_video(ime, c, izlaz):
    izlaz = Path(izlaz)
    dst = izlaz / f"{ime}{c['ext']}"
    w, h, fps = c["w"], c["h"], c["fps"]
    sp = float(c.get("slika_pomak", 0.0))
    zp = float(c.get("zvuk_pomak", 0.0))
    traj_s = TRAJANJE - sp
    vf = [slika_filtar(w, h, sp)]
    if c.get("vfr"):
        # sličice ispadaju nepravilno (kao Android pri slabom svjetlu): ostaje ≈ 27 od 60 u sekundi
        vf.append("select='not(eq(mod(n\\,5)\\,2))*not(eq(mod(n\\,7)\\,3))*not(eq(mod(n\\,3)\\,1))'")
    if c.get("boje"):
        vf.append(hdr_filtar(c["boje"], w, h))
    if OKRET[c["okret"]]:
        vf.append(OKRET[c["okret"]])
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
           "-i", f"color=c=0x{POZADINA:02x}{POZADINA:02x}{POZADINA:02x}:s={w}x{h}:r={fps}:d={traj_s:.3f}"]
    n_ul = 1
    a_idx = None
    if c.get("zvuk"):
        traj_z = TRAJANJE - zp
        if zp:
            cmd += ["-itsoffset", f"{zp:.3f}"]
        # kvar_zvuk_s (samo testovi mjerenja): pisak stvarno kasni za bljeskom, a metapodaci to ne kažu
        kvar = float(c.get("kvar_zvuk_s", 0.0))
        cmd += ["-f", "lavfi", "-i", f"aevalsrc='{zvuk_izraz(zp - kvar)}':s=48000:d={traj_z:.3f}"]
        a_idx = n_ul
        n_ul += 1
    if c.get("drugi_zvuk"):
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=quad:d={TRAJANJE:.3f}"]
        a2 = n_ul
        n_ul += 1
    if c.get("titl"):
        srt = izlaz / f"_{ime}.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:04,000\nGPS 45.48N 16.78E\n", encoding="utf-8")
        cmd += ["-i", srt.resolve()]
        t_idx = n_ul
        n_ul += 1
    cmd += ["-vf", ",".join(vf), "-map", "0:v"]
    if a_idx is not None:
        cmd += ["-map", f"{a_idx}:a"]
    if c.get("drugi_zvuk"):
        cmd += ["-map", f"{a2}:a"]
    if c.get("titl"):
        cmd += ["-map", f"{t_idx}:s", "-c:s", "mov_text"]
    cmd += video_kodek(c["kodek"], c.get("boje"))
    if c.get("vfr"):
        cmd += ["-fps_mode", "vfr"]
    if c.get("zvuk"):
        cmd += zvuk_kodek(c["zvuk"])
        if c.get("drugi_zvuk"):
            cmd += ["-c:a:1", "aac", "-b:a:1", "64k"]
    if c.get("timecode"):
        cmd += ["-timecode", "00:00:00:00"]
        if c["ext"] == ".mp4":
            cmd += ["-write_tmcd", "1"]
    cmd += ["-movflags", "+faststart"] if c["ext"] in (".mp4", ".mov") else []
    tmp = izlaz / f"_{ime}_tmp{c['ext']}"
    cmd.append(tmp.resolve())
    ffmpeg_run(cmd)

    # drugi prolaz (bez ponovnog kodiranja): okret u metapodacima i pomak slike (edit list)
    cmd2 = ["ffmpeg", "-y", "-v", "error"]
    if c["okret"] and not c.get("kvar_bez_okreta"):   # kvar (samo testovi): slika okrenuta, okret nije zapisan
        cmd2 += ["-display_rotation:v:0", str(c["okret"])]
    if sp:
        cmd2 += ["-itsoffset", f"{sp:.3f}"]
    cmd2 += ["-i", tmp.resolve()]
    if sp:
        cmd2 += ["-i", tmp.resolve(), "-map", "0:v", "-map", "1:a"]
    else:
        cmd2 += ["-map", "0"]
    cmd2 += ["-c", "copy"]
    if c["ext"] in (".mp4", ".mov"):
        # bez oznake mov bi 10-bit 4:2:2 H.264 označio kao AVC-Intra (ai1q) i ne bi se dao dekodirati
        cmd2 += ["-tag:v", "hvc1" if c["kodek"].startswith("hevc") else "avc1", "-movflags", "+faststart"]
    if c.get("timecode"):
        # tmcd zapis se ne da kopirati (ffmpeg ga čita kao „codec none", trac #8338) → napravi se ponovo
        cmd2 += ["-map", "-0:d", "-timecode", "00:00:00:00"]
        if c["ext"] == ".mp4":
            cmd2 += ["-write_tmcd", "1"]
    cmd2.append(dst.resolve())
    ffmpeg_run(cmd2)
    tmp.unlink()
    for s in izlaz.glob(f"_{ime}.srt"):
        s.unlink()
    return dst


def napravi_zvuk(ime, c, izlaz):
    dst = Path(izlaz) / f"{ime}{c['ext']}"
    cl = "mono" if c["ch"] == 1 else "stereo"
    ffmpeg_run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                "-i", f"aevalsrc='{zvuk_izraz()}':s={c['sr']}:d={TRAJANJE:.3f}:c={cl}",
                *c["kodek"], "-ar", str(c["sr"]), "-ac", str(c["ch"]), dst.resolve()])
    return dst


def napravi(izlaz, samo=None):
    izlaz = Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    popis = {}
    stari = izlaz / "uvoz.json"
    if samo and stari.exists():   # dopuna: ostale datoteke ostaju u popisu
        popis = json.loads(stari.read_text(encoding="utf-8")).get("datoteke", {})
    for ime, c in VIDEO.items():
        if samo and ime not in samo:
            continue
        f = napravi_video(ime, c, izlaz)
        popis[ime] = {"datoteka": f.name, "vrsta": "video", **{k: v for k, v in c.items() if k != "ext"}}
        print(f"  {f.name:24s} {c['opis']}")
    for ime, c in ZVUK.items():
        if samo and ime not in samo:
            continue
        f = napravi_zvuk(ime, c, izlaz)
        popis[ime] = {"datoteka": f.name, "vrsta": "zvuk", "opis": c["opis"], "sr": c["sr"], "ch": c["ch"]}
        print(f"  {f.name:24s} {c['opis']}")
    istina = {"trajanje": TRAJANJE, "bljesci": list(BLJESCI), "bljesak_s": BLJESAK_S, "pisak_hz": PISAK_HZ,
              "klin_rgb": list(KLIN_RGB), "klin_y": list(KLIN_Y), "klin_x": list(KLIN_X),
              "boje": {k: list(v) for k, v in BOJE.items()}, "boje_y": list(BOJE_Y),
              "strelica": list(STRELICA), "pozadina": POZADINA, "svjetla_mjesta": [list(m) for m in SVJETLA_MJESTA],
              "datoteke": popis}
    (izlaz / "uvoz.json").write_text(json.dumps(istina, ensure_ascii=False, indent=1), encoding="utf-8")
    return istina


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("izlaz")
    ap.add_argument("--samo", default="", help="samo ove (zarezom): iphone_hlg,android_vfr,…")
    a = ap.parse_args()
    samo = {s.strip() for s in a.samo.split(",") if s.strip()} or None
    napravi(a.izlaz, samo)


if __name__ == "__main__":
    sys.exit(main())
