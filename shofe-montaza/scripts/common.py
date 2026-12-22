"""Zajedničke pomoćne funkcije za Shofe montažu."""
import errno
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import ljuska

ljuska.ugradi()   # M27.1b: tekst raspolovljen na „ ” u PowerShellu → jasna greška umjesto krivog rezultata

_UCITAN = time.time()        # kad je common učitan (rezerva kad se početak procesa ne da pročitati)

SKILL_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = SKILL_DIR / "fonts"
STYLES_DIR = SKILL_DIR / "styles"
REQUIREMENTS = SKILL_DIR / "requirements.txt"


def _pocetak_procesa():
    """Kad je ovaj proces pokrenut (time.time() sekunde), ili None. Windows: GetProcessTimes; Linux: /proc."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            nastao, kraj, jezgra, korisnik = (wintypes.FILETIME() for _ in range(4))
            proc = ctypes.c_void_p(k.GetCurrentProcess())
            if not k.GetProcessTimes(proc, ctypes.byref(nastao), ctypes.byref(kraj), ctypes.byref(jezgra),
                                     ctypes.byref(korisnik)):
                return None
            ft = (nastao.dwHighDateTime << 32) | nastao.dwLowDateTime     # 100 ns od 1. 1. 1601. (UTC)
            return ft / 1e7 - 11644473600.0
        stat = Path("/proc/self/stat")
        if stat.exists():
            polja = stat.read_text(encoding="ascii", errors="replace").rsplit(")", 1)[1].split()
            krenuo = int(polja[19]) / os.sysconf("SC_CLK_TCK")          # starttime: od pokretanja računala
            uptime = float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])
            return time.time() - (uptime - krenuo)
    except Exception:  # noqa: BLE001 — bilo što čudno → rezerva
        return None
    return None


def od_pocetka():
    """M18.1c: koliko ovaj proces već traje (s), od pokretanja Pythona — s učitavanjem modela, dekodiranjem
    i svim ostalim, kao štoperica izvana. Kad se početak procesa ne da pročitati (ili je čudan), od učitavanja
    common.py."""
    sad = time.time()
    p = _pocetak_procesa()
    if p is None or not (0.0 <= sad - p <= 7 * 86400) or p > _UCITAN + 1.0:
        p = _UCITAN
    return max(0.0, sad - p)


def slobodni_ram_gb():
    """Slobodna (raspoloživa) radna memorija u GB, ili None kad se ne da izmjeriti."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.ullAvailPhys / 1024 ** 3
            return None
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 ** 2
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return None


def data_dir():
    """Korisnikovi podaci koji moraju preživjeti ponovnu instalaciju skilla (npr. naučeni rječnik).
    %LOCALAPPDATA%\\Shofe na Windowsu, ~/.local/share/shofe drugdje; SHOFE_PODACI za testove."""
    env = os.environ.get("SHOFE_PODACI")
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Shofe"
    return Path.home() / ".local" / "share" / "shofe"


def version():
    try:
        return (SKILL_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"

# Windows konzola zna pasti na č/ć/š/ž/đ
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


class _IzlazBezPrekida:
    """M16.1b2: stdout koji ne pada kad čitatelj zatvori cijev (`uredi.py … | head`). Prije: BrokenPipeError
    usred ispisa — naredba prekinuta (s duljim ispisom i prije upisa u edit.json) ili upisana uz traceback, pa
    Claude misli da nije uspjela i ponovi je. Ostatak ispisa ide u prazno, posao se dovrši."""

    def __init__(self, s):
        self._s = s
        self.prekinut = False

    def _prekini(self):
        self.prekinut = True
        try:  # da ni završni flush pri izlasku Pythona ne javi grešku
            fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(fd, self._s.fileno())
            os.close(fd)
        except (OSError, ValueError, AttributeError):
            pass

    def write(self, t):
        if self.prekinut:
            return len(t)
        try:
            return self._s.write(t)
        except OSError as e:  # BrokenPipeError; na Windowsu zatvorena cijev zna biti EINVAL
            if not isinstance(e, BrokenPipeError) and e.errno not in (errno.EPIPE, errno.EINVAL):
                raise
            self._prekini()
            return len(t)

    def flush(self):
        if self.prekinut:
            return
        try:
            self._s.flush()
        except OSError as e:
            if not isinstance(e, BrokenPipeError) and e.errno not in (errno.EPIPE, errno.EINVAL):
                raise
            self._prekini()

    def __getattr__(self, ime):
        return getattr(self._s, ime)


def izlaz_bez_prekida():
    """sys.stdout → _IzlazBezPrekida (jednom; za alate čiji ispis Claude zna presjeći s `| head`)."""
    if not isinstance(sys.stdout, _IzlazBezPrekida):
        sys.stdout = _IzlazBezPrekida(sys.stdout)
    return sys.stdout

# HDR snimka (iPhone HLG, Android HDR10 / PQ) → obične (SDR, BT.709) boje. SDR bijela HDR snimke je 203 cd/m²
# (ITU-R BT.2408), pa je to 1,0 nakon linearizacije: sve do bijele ostaje kakvo jest (sivi klin ±7, M15.1b),
# a svjetlije (nebo, lampe, do 1000 cd/m² = peak 4,93) se mobiusom stisne iznad ~50 % bez odrezanog ruba.
# Prije (M1): npl=100 + hable — sve tamnije za trećinu, bijela na 75 % (M15.1a; ODLUKE.md).
# 4:4:4 na ulazu i izlazu zscale-a: zscale ne prima 4:2:0 neparne veličine („divisible by subsampling factor"), a
# sličica 9:16 kamere smanjena u mozaik / izvještaj ima neparnu širinu (101 × 180); 4:2:0 na kraju radi swscale.
HDR_CHAIN = (
    "format=yuv444p16le,zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
    "tonemap=tonemap=mobius:param=0.5:peak=4.93:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv444p,format=yuv420p"
)
_HDR_TRC = ("arib-std-b67", "smpte2084")     # HLG, PQ (HDR10 / HDR10+ / Dolby Vision 8.4 osnovni sloj)
_hdr_cache = {}


def je_hdr(path):
    """Je li video HDR (HLG / PQ) → treba HDR_CHAIN gdje god se čita original (prepare, rezija, uspravno, sinkro
    provjera, špica, pozadina). Zapamćeno po putanji, veličini i vremenu izmjene; datoteka koje nema → False."""
    if not path:
        return False
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return False
    key = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if key not in _hdr_cache:
        try:
            d = probe(p)
        except (SystemExit, Exception):
            d = {}
        v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
        _hdr_cache[key] = bool(v and v.get("color_transfer") in _HDR_TRC)
    return _hdr_cache[key]


def hdr_vf(path):
    """Dio lanca filtara za original: "HDR_CHAIN," za HDR snimku, inače "". Stavlja se IZA scale/crop na veličinu
    izlaza: ista slika (zscale čita boje HDR-a iz sličice i nakon skaliranja), a 4K → 1080p 2× brže nego
    pretvorba u punoj veličini (M15.1b2)."""
    return HDR_CHAIN + "," if je_hdr(path) else ""

# Zvuk gotovog videa (AAC, ugrađeni ffmpeg koder). TNS (temporal noise shaping) isključen: na udarcima bubnja
# ugrađeni koder s TNS-om povremeno napravi pojedinačni skok (klik) i do +3,6 dB iznad ulaza, nemonotono s
# razinom (limiter −2 dBTP → AAC −0,4 dBTP); bez TNS-a ≤ 0,3 dB na istom zvuku (M14.2b4a, ODLUKE.md).
AAC_GOTOVO = ["-c:a", "aac", "-aac_tns", "0", "-b:a", "192k"]
VRH_CILJ = -1.0          # dBTP gotovog videa nakon kodiranja (EBU R128 / mreže)


def izmjeri_zvuk(path, af=None, cwd=None):
    """(integrirana glasnoća LUFS, true peak dBTP) zvuka datoteke (EBU R128); −120 kad nema zvuka/mjere."""
    chain = (af + "," if af else "") + "ebur128=peak=true"
    r = run([ffmpeg(), "-hide_banner", "-nostats", "-nostdin", "-i", path, "-map", "0:a:0",
             "-af", chain, "-f", "null", "-"], cwd=cwd)
    txt = r.stderr
    summ = txt[txt.rfind("Summary:"):] if "Summary:" in txt else txt
    mi = re.search(r"I:\s*(-?[\d.]+|-inf)\s*LUFS", summ)
    mp = re.search(r"Peak:\s*(-?[\d.]+|-inf)\s*dBFS", summ)
    if not mi:
        die(f"ne mogu izmjeriti glasnoću: {path}")
    val = lambda m: -120.0 if (m is None or "inf" in m.group(1)) else float(m.group(1))  # noqa: E731
    return val(mi), val(mp)


def popravi_vrh(path, cilj=VRH_CILJ, rezerva=0.3, pokusaja=3, cwd=None):
    """True peak kodiranog zvuka ≤ cilj (dBTP). Kad AAC ipak preskoči granicu limitera, zvuk se ponovo kodira
    toliko tiše koliko treba (slika i ostalo kopirano), najviše `pokusaja` puta.
    Vrati None kad je vrh u redu, inače {"prije", "poslije", "stisano" (dB, pozitivno), "lufs"}."""
    path = Path(path)
    _, tp0 = izmjeri_zvuk(path, cwd=cwd)
    if tp0 <= cilj:
        return None
    src = path.with_name(path.stem + "_prije_vrha" + path.suffix)
    path.replace(src)
    tp, dole, lufs = tp0, 0.0, None
    try:
        for _ in range(pokusaja):
            dole = round(dole + tp - cilj + rezerva, 2)
            run([ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", src, "-map", "0", "-c", "copy",
                 "-af", f"volume=-{dole:.2f}dB", *AAC_GOTOVO, "-movflags", "+faststart", path], cwd=cwd)
            lufs, tp = izmjeri_zvuk(path, cwd=cwd)
            if tp <= cilj:
                break
    finally:
        if path.exists():
            src.unlink(missing_ok=True)
        else:
            src.replace(path)
    return {"prije": tp0, "poslije": tp, "stisano": dole, "lufs": lufs}

FORMATS = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}

# Kolor korekcije (ffmpeg filteri)
GRADES = {
    "neutralno": "eq=contrast=1.03:saturation=1.04",
    "toplo": "eq=contrast=1.06:saturation=1.12:gamma=1.02,colorbalance=rs=0.04:gs=0.01:bs=-0.05:rm=0.03:bm=-0.03",
    "hladno": "eq=contrast=1.05:saturation=1.0,colorbalance=rs=-0.03:bs=0.05:rm=-0.02:bm=0.03",
    "zivo": "eq=contrast=1.10:saturation=1.28:gamma=1.01",
    "kino": "eq=contrast=1.08:saturation=0.86:gamma=0.98,colorbalance=rs=-0.04:gs=0.0:bs=0.06:rh=0.06:gh=0.02:bh=-0.05,vignette=angle=PI/5",
    "crnobijelo": "hue=s=0,eq=contrast=1.15",
}


def die(msg, code=1):
    print(f"GREŠKA: {msg}", file=sys.stderr)
    sys.exit(code)


def find_tool(name):
    p = shutil.which(name)
    if p:
        return p
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        pats = [
            os.path.join(local, "Microsoft", "WinGet", "Links", f"{name}.exe"),
            os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "**", "bin", f"{name}.exe"),
            os.path.join("C:\\", "ffmpeg", "bin", f"{name}.exe"),
            os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "ffmpeg", "bin", f"{name}.exe"),
        ]
        for pat in pats:
            hits = glob.glob(pat, recursive=True)
            if hits:
                return hits[0]
    return None


def ffmpeg():
    p = find_tool("ffmpeg")
    if not p:
        die("ffmpeg nije pronađen. Pokreni: python scripts/doctor.py --popravi")
    return p


def ffprobe():
    p = find_tool("ffprobe")
    if not p:
        die("ffprobe nije pronađen. Pokreni: python scripts/doctor.py --popravi")
    return p


def ffmpeg_major():
    try:
        out = subprocess.run([ffmpeg(), "-version"], capture_output=True, text=True).stdout
        m = re.search(r"ffmpeg version n?(\d+)", out)
        return int(m.group(1)) if m else 6
    except Exception:
        return 6


def filter_script_args(path):
    """ffmpeg 7+ koristi -/filter_complex <datoteka>, starije -filter_complex_script."""
    if ffmpeg_major() >= 7:
        return ["-/filter_complex", str(path)]
    return ["-filter_complex_script", str(path)]


ZBROJ_RAVNO = 32   # do ovoliko članova zbroj ostaje ravan lanac a+b+c...


def zbroj_izraza(terms):
    """ffmpeg izraz: zbroj članova (npr. between(t,a,b) za svaki rez) koji ffmpeg 8 može pročitati.

    ffmpeg 8 (libavutil/eval.c, MAX_DEPTH 100) odbija izraz dublji od 100 razina, a ravan zbroj
    a+b+c+... je lanac — svaki '+' jedna razina. Epizoda sa 150 rezova padala je s
    „Error while parsing expression … Cannot allocate memory". Dugi zbroj se zato slaže kao
    uravnoteženo stablo u zagradama: dubina ~ 32 + log2(n), za bilo koji broj rezova.
    Kratki zbroj (≤ 32) ostaje isti tekst kao prije."""
    terms = [str(t) for t in terms]
    if len(terms) <= ZBROJ_RAVNO:
        return "+".join(terms)
    pola = len(terms) // 2
    return f"({zbroj_izraza(terms[:pola])})+({zbroj_izraza(terms[pola:])})"


def run(cmd, cwd=None, quiet=True):
    cmd = [str(c) for c in cmd]
    if cmd and Path(cmd[0]).stem.lower() == "ffmpeg" and "-progress" not in cmd:
        import napredak  # tijek za Shofe stranicu (samo kad je stranica pokrenula render)
        cmd[1:1] = napredak.ffmpeg_args()
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-25:])
        die(f"naredba nije uspjela ({Path(cmd[0]).name}, izlazni kod {r.returncode}):\n{tail}")
    if not quiet:
        print(r.stdout)
    return r


def probe(path):
    r = run([ffprobe(), "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)])
    return json.loads(r.stdout)


def video_info(path):
    d = probe(path)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        die(f"{path} nema video zapis")
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    if "rotate" in (v.get("tags") or {}):
        rot = int(v["tags"]["rotate"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    dur = float(d["format"].get("duration") or v.get("duration") or 0)
    hdr = v.get("color_transfer") in _HDR_TRC
    return {"w": w, "h": h, "dur": dur, "has_audio": a is not None, "hdr": hdr}


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_json(p, data):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def list_styles():
    return sorted(p.stem for p in STYLES_DIR.glob("*.json"))


def load_style(name):
    p = STYLES_DIR / f"{name}.json"
    if not p.exists():
        die(f"nepoznat stil '{name}'. Dostupni: {', '.join(list_styles())}")
    return load_json(p)


# ime fonta u stilu (kako ga traži libass) → datoteka u fonts/
FONT_DATOTEKE = {
    "Montserrat SemiBold": "Montserrat-SemiBold.ttf", "Montserrat ExtraBold": "Montserrat-ExtraBold.ttf",
    "Montserrat Black": "Montserrat-Black.ttf", "Anton": "Anton-Regular.ttf",
    "Bebas Neue": "BebasNeue-Regular.ttf", "Courier Prime Bold": "CourierPrime-Bold.ttf",
    "Caveat Brush": "CaveatBrush-Regular.ttf", "DM Serif Display": "DMSerifDisplay-Regular.ttf",
}


def font_datoteka(ime, zadano="Montserrat-Black.ttf"):
    """Datoteka fonta za ime iz stila (Pillow: naslovna, mjerenje titlova)."""
    ime = (ime or "").strip()
    cands = [FONT_DATOTEKE.get(ime, ""), ime.replace(" ", "-") + ".ttf", ime.replace(" ", "") + "-Regular.ttf",
             ime + "-Regular.ttf"]
    for c in cands:
        if c and (FONTS_DIR / c).exists():
            return FONTS_DIR / c
    return FONTS_DIR / zadano if zadano else None


_EM = {}


def ass_em(path):
    """Veličina fonta u ASS-u (libass, kao VSFilter) je visina ćelije (usWinAscent + usWinDescent), a u Pillowu
    em. → koliko je em u jednoj ASS jedinici (Montserrat 0,64, Anton 0,58)."""
    import struct
    key = str(path)
    if key not in _EM:
        r = 1.0
        try:   # tablice 'head' (unitsPerEm) i 'OS/2' (usWinAscent, usWinDescent) čitane izravno, bez fontToolsa
            b = Path(key).read_bytes()
            n = struct.unpack(">H", b[4:6])[0]
            tab = {b[12 + 16 * i:16 + 16 * i]: struct.unpack(">I", b[20 + 16 * i:24 + 16 * i])[0] for i in range(n)}
            upm = struct.unpack(">H", b[tab[b"head"] + 18:tab[b"head"] + 20])[0]
            wa, wd = struct.unpack(">HH", b[tab[b"OS/2"] + 74:tab[b"OS/2"] + 78])
            if upm and wa + wd:
                r = upm / (wa + wd)
        except (OSError, KeyError, struct.error):
            r = 1.0
        _EM[key] = r
    return _EM[key]


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def fmt_time(t):
    m, s = divmod(max(t, 0), 60)
    return f"{int(m):02d}:{s:05.2f}"


def norm_word(w):
    return re.sub(r"[^\wčćšžđ]", "", w.lower())


# Poluglasovi koje plan sam izbacuje („eee", „mmm", „hm"). M14.2b4: „35 mm" (milimetara), „100 m" (metara) i „M."
# (inicijal) normaliziraju se u isto „mm" / „m", pa ih je plan izbacivao — s riječju je otišao i govor ispod nje.
HESITATION = re.compile(r"^(e+|ee+m+|m+|mhm|hm+|aa+|aa+m+)$")
_JEDINICA = {"m", "mm"}
_BROJ_NA_KRAJU = re.compile(r"\d\W*$")


def je_jedinica(tok, prev=""):
    """„m" / „mm" iza broja (jedinica) ili napisano samo velikim slovima („M", „MM": kratica, inicijal; „Mm" na početku rečenice je poluglas) — izgleda kao
    poluglas, a nije. `prev` = riječ odmah prije (u transkriptu ili u tekstu odsječka)."""
    return norm_word(tok) in _JEDINICA and (tok.isupper() or bool(_BROJ_NA_KRAJU.search(prev or "")))


def je_poluglas(tok, prev=""):
    """Je li riječ `tok` poluglas koji plan sam izbacuje (`izbaci` u edit.json)."""
    return bool(HESITATION.match(norm_word(tok))) and not je_jedinica(tok, prev)


def izbacena(tok, prev, cut):
    """Riječ iz `izbaci` odsječka (cut = skup norm_word) ide van — osim jedinice iza broja / kratice, jer se
    `izbaci` zadaje tekstom: „mm" poluglasa ne smije odnijeti i „35 mm" u istom odsječku."""
    return norm_word(tok) in cut and not je_jedinica(tok, prev)


# M11.1c: whisper (faster-whisper split_tokens_on_spaces) počne novu riječ na svakom tokenu interpunkcije, pa
# „10.000" dođe kao „10" + „.000", „SAD-a" kao „SAD" + „-a", „29,3" kao „29" + „,3". Nakon strip() i
# " ".join() u titlu piše „10 .000", „SAD -a". Takav dio nije zasebna riječ: ide uz prethodnu.
_NASTAVAK_BROJA = re.compile(r"^[.,:]\d")          # „.000", „,5", „:30" iza broja
_NASTAVAK_RIJECI = re.compile(r"^-[^\W_]")         # „-a", „-om", „-rex", „-19" iza riječi ili broja
NASTAVAK_STANKA = 0.5                              # dijelovi jedne riječi su jedan uz drugi (s)


def je_nastavak(prev, cur):
    """True ako je `cur` (tekst whisperove riječi) nastavak riječi `prev`, a ne nova riječ."""
    if not prev or not cur:
        return False
    if _NASTAVAK_BROJA.match(cur):
        return prev[-1].isdigit()
    if _NASTAVAK_RIJECI.match(cur):
        return prev[-1].isalnum()
    return False


def spoji_nastavke(words):
    """Riječi [{w, s, e, p, …}] → isti popis, a nastavci (je_nastavak, do NASTAVAK_STANKA iza) spojeni u
    prethodnu riječ: tekst zajedno, vrijeme od prve do zadnje, sigurnost manja. Ništa drugo se ne mijenja."""
    out = []
    for w in words:
        if out and je_nastavak(out[-1]["w"], w["w"]) and w["s"] - out[-1]["e"] <= NASTAVAK_STANKA:
            prev = out[-1]
            out[-1] = dict(prev, w=prev["w"] + w["w"], e=max(prev["e"], w["e"]))
            out[-1].pop("pk", None)                  # M23.4b3a: vjerojatnost točke ide s riječju koja je ima
            if "pk" in w:
                out[-1]["pk"] = w["pk"]
            if "p" in prev or "p" in w:
                out[-1]["p"] = min(prev.get("p", 1.0), w.get("p", 1.0))
            continue
        out.append(w)
    return out


def spoji_tekst(tokens):
    """Riječi → tekst titla, s nastavcima bez razmaka („SAD", „-a" → „SAD-a", M11.1c) i bez lažne točke
    usred rečenice („traumu. prije" → „traumu prije", M11.1f). Za transkripte prije M11.1c/M11.1f; u odsječku
    plan.py riječi su jedna uz drugu (stanka < 0,3 s), pa vrijedi isto što i `makni_lazne_tocke`."""
    out = []
    for t in tokens:
        if out and je_nastavak(out[-1], t):
            out[-1] += t
        else:
            out.append(t)
    for k in range(len(out) - 1):
        if je_lazna_tocka(out[k], out[k + 1]):
            out[k] = bez_tocke(out[k], out[k + 1])
    return " ".join(out)


# M11.1f: whisper ponekad stavi točku usred rečenice, a sljedeću riječ napiše malim slovom („jedu. jedu puno",
# „traumu. prije nego", „bolnicu. no ubrzo"). U 30 paketa `pokusaji.yml` svaka takva točka bez stanke (≤ 0,24 s)
# bila je lažna, osim iza rednog broja („1940. sklopili", „3. stoljeću") i kratice („itd. osumničenih").
LAZNA_TOCKA_STANKA = 0.5     # = sadrzaj.KRAJ_STANKA: s ovolikom stankom točka je kraj rečenice i pred malim slovom
KRATICE = frozenset((
    "npr", "tj", "itd", "sl", "dr", "sv", "st", "br", "god", "str", "tzv", "odn", "prof", "mr", "gđa", "gđica",
    "gđo", "gosp", "ul", "pr", "kr", "tis", "mil", "mlrd", "kn", "min", "sek", "cca", "ing", "dipl", "izv", "doc",
    "akad", "mn", "jd", "gl", "hrv", "engl", "njem", "lat", "tal", "fr", "usp", "op", "prev", "vl", "bl", "pok",
    "tel", "mob", "mjes", "n", "e", "g", "v", "s", "hr", "ur", "pril", "sur", "isl", "max",
))
ZAREZ_ISPRED = frozenset(("a", "ali", "no", "nego", "već"))   # suprotni veznici: pred njima uvijek zarez
_RIMSKI = re.compile(r"^[IVXLCDM]+$")


def je_kratica_ili_broj(tok):
    """True ako je točka na kraju `tok` dio riječi: redni broj („1940.", „3.", „II."), kratica („itd.", „Dr.",
    „Mj."), inicijal („A.") ili tri točke. Takva točka nije kraj rečenice ni pred malim slovom."""
    t = tok.rstrip("\"'“”»)")
    if not t.endswith("."):
        return False
    jezgra = t[:-1].lstrip("\"'„“«(")
    if not jezgra or "." in jezgra or any(c.isdigit() for c in jezgra):
        return True                      # „...", „n.e.", „pr.Kr.", „1940.", „23.35."
        return True
    if _RIMSKI.match(jezgra):
        return True
    if jezgra.lower() in KRATICE:
        return True
    return len(jezgra) <= 2 and jezgra[:1].isupper()   # „Mj.", „Sj.", „A." — kratica ili inicijal


def _prvo_slovo(tok):
    for c in tok:
        if c.isalpha():
            return c
        if c.isdigit():
            return None
    return None


def je_lazna_tocka(tok, sljedeca):
    """True ako je točka na kraju `tok` lažna: iza nje riječ malim slovom, a `tok` nije redni broj ni kratica.
    Samo „." (ne „?", „!", „…" — upitnik usred rečenice whisper ne izmišlja)."""
    if not tok.endswith(".") or tok.endswith("..") or je_kratica_ili_broj(tok):
        return False
    c = _prvo_slovo(sljedeca)
    return bool(c) and c.islower()


def bez_tocke(tok, sljedeca):
    """„bolnicu." + „no" → „bolnicu," (suprotni veznik traži zarez); inače samo bez točke."""
    return tok[:-1] + ("," if norm_word(sljedeca) in ZAREZ_ISPRED else "")


def makni_lazne_tocke(words, stanka=LAZNA_TOCKA_STANKA):
    """Riječi [{w, s, e, …}] → (isti popis, broj): lažna točka (`je_lazna_tocka`, stanka iza manja od `stanka`)
    maknuta iz teksta riječi. Vremena i ostalo ostaju."""
    out, n = list(words), 0
    for k in range(len(out) - 1):
        a, b = out[k], out[k + 1]
        if b["s"] - a["e"] < stanka and je_lazna_tocka(a["w"], b["w"]):
            out[k] = dict(a, w=bez_tocke(a["w"], b["w"]))
            out[k].pop("pk", None)                   # M23.4b3a: točke više nema
            n += 1
    return out, n


def je_kraj_recenice(tok):
    """True ako `tok` završava rečenicu po interpunkciji („kora.", „zašto?", „kraj!“"), a nije redni broj,
    kratica ni tri točke (te su usred rečenice moguće)."""
    t = tok.rstrip("\"'“”»)")
    if t.endswith(("?", "!")):
        return True
    return t.endswith(".") and not je_kratica_ili_broj(tok)


def veliko_prvo(tok):
    """„nakon" → „Nakon", „„tamo" → „„Tamo" (prvo slovo, interpunkcija ispred ostaje)."""
    for k, c in enumerate(tok):
        if c.isalpha():
            return tok[:k] + c.upper() + tok[k + 1:]
        if c.isdigit():
            return tok
    return tok


class Stoperica:
    """Vrijeme po fazama posla (M7.3d2: gdje ide vrijeme rendera). `s("faza")` zaključi fazu koja je upravo
    trajala; ista faza više puta se zbraja. `redak()` → „Vremena: priprema 3 s, kodiranje 4:12, …"."""

    def __init__(self):
        import time
        self._now = time.perf_counter
        self._t = self._now()
        self.faze = {}

    def __call__(self, faza):
        t = self._now()
        self.faze[faza] = self.faze.get(faza, 0.0) + (t - self._t)
        self._t = t

    def rjecnik(self):
        return {k: round(v, 2) for k, v in self.faze.items()}

    def redak(self, naslov="Vremena"):
        def f(s):
            return f"{s:.1f} s" if s < 60 else f"{int(s // 60)}:{int(s % 60):02d} min"
        return f"{naslov}: " + ", ".join(f"{k} {f(v)}" for k, v in self.faze.items() if v >= 0.05)
