"""M7.4c: koji je procesor i koju biblioteku za množenje matrica whisper koristi na njemu.

faster-whisper računa preko CTranslate2. Na procesoru int8 množenje matrica (gotovo sve vrijeme
transkripcije) ide kroz jednu od dvije biblioteke ugrađene u CTranslate2:
  - **MKL** (Intel) — CTranslate2 je sam uključi samo kad je procesor „GenuineIntel",
  - **oneDNN** — na svemu ostalom (AMD Ryzen/EPYC ...).
Okolina CT2_USE_MKL=1/0 to nadjača, ali samo ako je postavljena *prije* učitavanja ctranslate2.

Zato se ista epizoda na dva računala s istim brojem jezgri može transkribirati 2× različito brzo
(CI: isti posao Linux 14 ↔ 29 min, Windows 32 ↔ 21 min za 60 min, ovisno o tome koji je stroj dodijeljen).
`doctor.py --brzina` na Markovu laptopu izmjeri obje biblioteke; ako je druga barem 10 % brža, zapamti je
u %LOCALAPPDATA%/Shofe/transkripcija.json i transcribe.py je odonda koristi sam (samo na tom procesoru).

M17.2d2f: `int8_ubrzanje` — ima li procesor VNNI (int8 množenje u jednoj instrukciji), za ispis uz mjerenje
velikog modela poluglasa (onnxruntime, int8). Brzina tog modela ovisi o generaciji procesora (CI, isti kod, 4 vCPU:
AMD Zen 5 11,5 s, Intel Xeon 6975P 17 s, AMD Zen 4 / Xeon 8573C 22–23 s, AMD Zen 3 bez VNNI-ja ~30 s po minuti
zvuka), više nego o samom VNNI-ju. `broj_niti` — isto pravilo niti za whisper i veliki model poluglasa
(2 niti = 4 niti na 4 vCPU = 2 fizičke jezgre: broje se fizičke). M20.1c2: Parakeet fp32 `niti_parakeeta` —
fizičke jezgre bez donje granice 4 (na 2 fizičke jezgre 2 niti su brže od 4).

  python procesor.py          ispiše procesor, biblioteku i VNNI
"""
import datetime as _dt
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from common import data_dir, load_json, save_json

IZBORI = ("auto", "mkl", "onednn")
NAZIV = {"mkl": "MKL", "onednn": "oneDNN"}
DATOTEKA = "transkripcija.json"
BOLJE_BAREM = 1.10   # druga biblioteka se pamti tek kad je barem 10 % brža (manje je šum mjerenja)


def _proizvodjac(tekst):
    t = (tekst or "").lower()
    if "genuineintel" in t or "intel" in t:
        return "Intel"
    if "authenticamd" in t or "amd" in t or "ryzen" in t or "epyc" in t:
        return "AMD"
    if "apple" in t or "arm" in t or "aarch64" in t:
        return "ARM"
    return None


def _linux():
    naziv = vendor = None
    p = Path("/proc/cpuinfo")
    try:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition(":")
            k = k.strip()
            if k == "model name" and not naziv:
                naziv = v.strip()
            elif k == "vendor_id" and not vendor:
                vendor = v.strip()
            if naziv and vendor:
                break
    except OSError:
        pass
    return naziv, vendor


def _windows():
    naziv = vendor = None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            naziv = winreg.QueryValueEx(k, "ProcessorNameString")[0]
            vendor = winreg.QueryValueEx(k, "VendorIdentifier")[0]
    except (ImportError, OSError):
        pass
    return naziv, vendor or platform.processor()


def _mac():
    try:
        r = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or None, None
    except (OSError, subprocess.SubprocessError):
        return None, None


def podaci():
    """{naziv, proizvodjac (Intel/AMD/ARM/None), vendor, logickih}."""
    if sys.platform == "win32":
        naziv, vendor = _windows()
    elif sys.platform == "darwin":
        naziv, vendor = _mac()
    else:
        naziv, vendor = _linux()
    naziv = re.sub(r"\s+", " ", naziv).strip() if naziv else (platform.processor() or platform.machine() or None)
    return {"naziv": naziv, "proizvodjac": _proizvodjac(vendor) or _proizvodjac(naziv), "vendor": vendor,
            "logickih": os.cpu_count()}


def broj_niti(logickih=None):
    """Niti za procesor: fizičke jezgre (logičkih je obično 2× više zbog hyper-threadinga), barem 4 (ali ne više
    od logičkih). faster-whisper sam uzme 4; laptop sa 6–8 jezgri tako ostaje napola prazan (M7.1)."""
    n = logickih if logickih is not None else (os.cpu_count() or 4)
    return max(1, min(n, max(4, n // 2)))


def _jezgre_linux(tekst=None):
    """Fizičke jezgre iz /proc/cpuinfo: različiti parovi (physical id, core id) → broj ili None."""
    try:
        tekst = tekst if tekst is not None else Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    parovi, fid, cid = set(), None, None
    for line in tekst.splitlines() + [""]:
        k, _, v = line.partition(":")
        k = k.strip()
        if k == "physical id":
            fid = v.strip()
        elif k == "core id":
            cid = v.strip()
        elif not k:
            if cid is not None:
                parovi.add((fid, cid))
            fid, cid = None, None
    return len(parovi) or None


def _jezgre_windows():
    """Fizičke jezgre kroz GetLogicalProcessorInformationEx(RelationProcessorCore) → broj ili None."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    f = k32.GetLogicalProcessorInformationEx
    f.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    f.restype = wintypes.BOOL
    duljina = wintypes.DWORD(0)
    f(0, None, ctypes.byref(duljina))            # 0 = RelationProcessorCore; prvi poziv kaže veličinu
    if not duljina.value:
        return None
    buf = ctypes.create_string_buffer(duljina.value)
    if not f(0, buf, ctypes.byref(duljina)):
        return None
    n, pomak = 0, 0
    while pomak + 8 <= duljina.value:              # zapis: Relationship (DWORD), Size (DWORD), ...
        vel = int.from_bytes(buf.raw[pomak + 4:pomak + 8], "little")
        if vel <= 0:
            break
        n += 1
        pomak += vel
    return n or None


def fizicke_jezgre():
    """Broj fizičkih jezgri (bez hyper-threadinga) ili None kad se ne može saznati (M20.1c2)."""
    try:
        if sys.platform.startswith("linux"):
            return _jezgre_linux()
        if sys.platform == "win32":
            return _jezgre_windows()
        if sys.platform == "darwin":
            r = subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True, timeout=5)
            return int(r.stdout.strip()) or None
    except Exception:  # noqa: BLE001 — samo procjena niti; bez nje vrijedi logičke // 2
        return None
    return None


def niti_parakeeta(logickih=None, fizickih="?"):
    """M20.1c2: niti za Parakeet fp32 (onnxruntime) = fizičke jezgre, **bez** donje granice 4 iz broj_niti.
    CI (4 vCPU = 2 fizičke jezgre, isti tekst): 2 niti 1,49× brže od 4 na EPYC 9V74, 1,11× na EPYC 7763 —
    dvije niti na istoj jezgri (AVX) jedna drugoj smetaju. Laptop s ≥ 4 fizičke jezgre dobije isto kao prije;
    4 jezgre bez hyper-threadinga ostaju na 4 (prepoznato), a nepoznato → logičke // 2."""
    n = logickih if logickih is not None else (os.cpu_count() or 4)
    f = fizicke_jezgre() if fizickih == "?" else fizickih
    if not f or f > n:
        f = n // 2
    return max(1, min(n, f))


def _zastavice_linux():
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition(":")
            if k.strip() in ("flags", "Features"):
                return set(v.split())
    except OSError:
        pass
    return None


def _numpy_znacajke():
    try:
        from numpy._core._multiarray_umath import __cpu_features__ as f
    except ImportError:
        try:
            from numpy.core._multiarray_umath import __cpu_features__ as f
        except ImportError:
            return None
    return dict(f)


def int8_ubrzanje(zastavice=None, numpy_znacajke=None):
    """{"avx2", "avx512", "vnni"}: True / False / None (ne zna se). VNNI = AVX512-VNNI ili AVX-VNNI (Intel od
    Ice Lakea / Alder Lakea, AMD od Zen 4). Linux: /proc/cpuinfo; drugdje numpy (vidi samo AVX512-VNNI, pa bez
    njega vnni = None: AVX-VNNI se tamo ne može provjeriti)."""
    if zastavice is None and numpy_znacajke is None:
        zastavice = _zastavice_linux() if sys.platform.startswith("linux") else None
        if zastavice is None:
            numpy_znacajke = _numpy_znacajke()
    if zastavice is not None:
        z = set(zastavice)
        return {"avx2": "avx2" in z, "avx512": "avx512f" in z,
                "vnni": bool(z & {"avx512_vnni", "avx_vnni", "avx512vnni"})}
    if numpy_znacajke:
        f = numpy_znacajke
        vnni = bool(f.get("AVX512VNNI"))
        return {"avx2": bool(f.get("AVX2")), "avx512": bool(f.get("AVX512F")), "vnni": True if vnni else None}
    return {"avx2": None, "avx512": None, "vnni": None}


def opis_int8(u):
    """„VNNI” / „bez VNNI-ja” / „VNNI ?” za ispis."""
    v = (u or {}).get("vnni")
    return "VNNI" if v is True else ("bez VNNI-ja" if v is False else "VNNI ?")


def zadana_biblioteka(proizvodjac, okolina=None):
    """Što CTranslate2 sam izabere: MKL samo na Intelu (ili kad CT2_USE_MKL kaže drukčije)."""
    env = (okolina if okolina is not None else os.environ).get("CT2_USE_MKL")
    if env is not None and env.strip() != "":
        return "mkl" if env.strip().lower() in ("1", "true", "on", "yes") else "onednn"
    return "mkl" if proizvodjac == "Intel" else "onednn"


def druga(biblioteka):
    return "onednn" if biblioteka == "mkl" else "mkl"


def zapamceno(naziv_procesora):
    """Biblioteka koju je `doctor.py --brzina` izmjerio kao bržu na *ovom* procesoru, ili None."""
    p = data_dir() / DATOTEKA
    try:
        d = load_json(p) if p.is_file() else {}
    except (ValueError, OSError):
        return None
    if d.get("procesor") and d.get("procesor") == naziv_procesora and d.get("biblioteka") in NAZIV:
        return d["biblioteka"]
    return None


def zapamti(naziv_procesora, biblioteka, ubrzanje, mjerenje=None):
    """Spremi izbor (ili ga obriši kad je zadana biblioteka najbolja: biblioteka=None)."""
    p = data_dir() / DATOTEKA
    try:
        if biblioteka is None:
            if p.is_file():
                p.unlink()
            return None
        p.parent.mkdir(parents=True, exist_ok=True)
        save_json(p, {"procesor": naziv_procesora, "biblioteka": biblioteka, "ubrzanje": round(ubrzanje, 2),
                      "mjerenje": mjerenje or {}, "vrijeme": _dt.datetime.now().isoformat(timespec="seconds")})
        return p
    except OSError:
        return None


def postavi(izbor="auto", cpu=None, okolina=None):
    """Odluči biblioteku i postavi CT2_USE_MKL u okolini (prije `import faster_whisper`!).
    → (biblioteka, razlog) — razlog: zadano | zapamceno | rucno | okolina."""
    okolina = os.environ if okolina is None else okolina
    cpu = cpu or podaci()
    if izbor in NAZIV:
        okolina["CT2_USE_MKL"] = "1" if izbor == "mkl" else "0"
        return izbor, "rucno"
    if (okolina.get("CT2_USE_MKL") or "").strip():
        return zadana_biblioteka(cpu.get("proizvodjac"), okolina), "okolina"
    zap = zapamceno(cpu.get("naziv"))
    if zap:
        okolina["CT2_USE_MKL"] = "1" if zap == "mkl" else "0"
        return zap, "zapamceno"
    return zadana_biblioteka(cpu.get("proizvodjac"), okolina), "zadano"


def opis(cpu, biblioteka=None, razlog=None):
    """„Intel Xeon … (MKL)" za ispis."""
    naziv = cpu.get("naziv") or "nepoznat procesor"
    if not biblioteka:
        return naziv
    dod = {"zapamceno": ", izmjereno brže", "rucno": ", ručno", "okolina": ", CT2_USE_MKL"}.get(razlog, "")
    return f"{naziv} ({NAZIV.get(biblioteka, biblioteka)}{dod})"


def main():
    cpu = podaci()
    b, r = postavi("auto", cpu, okolina=dict(os.environ))
    print(f"Procesor: {opis(cpu, b, r)}; proizvođač {cpu.get('proizvodjac') or '?'}, {cpu.get('logickih')} logičkih jezgri"
          f", {opis_int8(int8_ubrzanje())}")


if __name__ == "__main__":
    main()
