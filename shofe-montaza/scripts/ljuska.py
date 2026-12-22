"""Naredbe iste u bashu, Windows PowerShellu 5.1 i PowerShellu 7 (M27.1).

Claude Code na Windowsu bez Gita naredbe pokreće u PowerShellu; na Windowsu 10 / 11 to je Windows PowerShell 5.1.
On drukčije preda argumente u kojima su navodnici unutar navodnika (M26.4, tests/powershell_proba.py):
  --varijable '{"broj": "350", "opis": "uštede godišnje"}'
    bash, PowerShell 7 → '{"broj": "350", "opis": "uštede godišnje"}'
    PowerShell 5.1     → '{broj: 350, opis: uštede'  'godišnje}'   (navodnici nestanu, razmak raspolovi)
Zato podaci grafike idu kao `--var kljuc=vrijednost` (ponovljivo, bez navodnika unutar argumenta), a stari JSON
oblik se i dalje prima: ispravan JSON, i ono što od njega preda PowerShell 5.1.
"""
import json
import re

POZNATE_JSON_OPCIJE = ("--varijable",)
_KLJUC = r"[^\s,:{}\[\]\"']+"
_RAZDJEL = re.compile(r",\s*(?=" + _KLJUC + r"\s*:)")
_SIGURNO = re.compile(r"[\w.:\-]+")
PRIMJER_VAR = '--var broj=350 --var "opis=uštede godišnje"'


def spoji_raspolovljeno(argv, opcije=POZNATE_JSON_OPCIJE):
    """argv → argv u kojem je JSON iza opcije opet jedan argument (PowerShell 5.1 ga raspolovi na razmaku).

    Spaja samo kad vrijednost počinje s '{', a ne završava s '}': tada slijedeće argumente do onog koji završava
    s '}' vrati u isti, s jednim razmakom (PowerShell razdvaja upravo na razmaku iz vrijednosti)."""
    argv = list(argv)
    out, i = [], 0
    while i < len(argv):
        t = argv[i]
        out.append(t)
        i += 1
        vrijednost_u_istom = any(t.startswith(o + "=") for o in opcije)
        if t in opcije or vrijednost_u_istom:
            if not vrijednost_u_istom:
                if i >= len(argv):
                    break
                out.append(argv[i])
                i += 1
            v = out[-1]
            vv = v.split("=", 1)[1] if vrijednost_u_istom else v
            if vv.lstrip().startswith("{") and not vv.rstrip().endswith("}"):
                j = i
                while j < len(argv) and not argv[j].rstrip().endswith("}"):
                    j += 1
                if j < len(argv):   # našao kraj: spoji; inače ostavi kako je (greška će reći što fali)
                    out[-1] = " ".join([v, *argv[i:j + 1]])
                    i = j + 1
    return out


def _vrijednost(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1]
    return s


def json_bez_navodnika(tekst):
    """'{broj: 350, opis: uštede godišnje}' (JSON kakav preda PowerShell 5.1) → dict ili None.

    Vrijednosti su tekst (predlošci primaju i '350'); ugniježđeno ([…], {…}) se ne pogađa → None."""
    s = tekst.strip()
    if not (s.startswith("{") and s.endswith("}")):
        return None
    unutra = s[1:-1].strip()
    if not unutra:
        return {}
    if any(z in unutra for z in "{}[]"):
        return None
    out = {}
    for dio in _RAZDJEL.split(unutra):
        if ":" not in dio:
            return None
        k, v = dio.split(":", 1)
        k = _vrijednost(k)
        if not k or not re.fullmatch(_KLJUC, k):
            return None
        out[k] = _vrijednost(v)
    return out


def parse_var(stavke):
    """['broj=350', 'opis=uštede godišnje'] → {'broj': '350', 'opis': 'uštede godišnje'}; ValueError."""
    out = {}
    for s in stavke or []:
        if "=" not in s:
            raise ValueError(f"--var {s}: treba kljuc=vrijednost, npr. {PRIMJER_VAR}")
        k, v = s.split("=", 1)
        k = k.strip()
        if not k:
            raise ValueError(f"--var {s}: nema imena prije '=' (npr. --var broj=350)")
        out[k] = v.strip()
    return out


def varijable(json_tekst=None, var=None):
    """--varijable (JSON ili oblik iz PowerShella 5.1) + --var kljuc=vrijednost → (dict, napomena ili None).

    --var ima prednost pred istim ključem iz --varijable. ValueError s porukom koja nudi oblik za sve ljuske."""
    out, napomena = {}, None
    if json_tekst is not None:
        try:
            v = json.loads(json_tekst)
        except ValueError as ex:
            v = json_bez_navodnika(json_tekst)
            if v is None:
                raise ValueError(f"--varijable nije JSON ({ex}). Oblik koji radi u svakoj ljusci (i u PowerShellu "
                                 f"na Windowsu): {PRIMJER_VAR}; popis: --var \"stavke=a|b|c\"")
            napomena = ("--varijable je stigao bez navodnika (Windows PowerShell 5.1 ih makne); pročitano kao "
                        f"{json.dumps(v, ensure_ascii=False)}. Sigurnije: {var_argumenti(v)}")
        if not isinstance(v, dict):
            raise ValueError(f"--varijable mora biti objekt s imenima, npr. {PRIMJER_VAR}")
        out.update(v)
    out.update(parse_var(var))
    return out, napomena


def _tekst(v):
    if isinstance(v, list):
        return "|".join(
            ":".join(str(x.get(k, "")) for k in ("oznaka", "vrijednost")) if isinstance(x, dict) else str(x)
            for x in v)
    return str(v)


def var_argumenti(varijable_):
    """{'broj': '350', 'opis': 'uštede godišnje'} → '--var broj=350 --var "opis=uštede godišnje"'.

    Bez navodnika unutar argumenta, pa isto stigne iz basha, PowerShella 5.1 i 7. Popis → 'a|b|c', stupci grafa
    → 'Stara:1200|Nova:350' (predlošci to sami podijele)."""
    dijelovi = []
    for k, v in (varijable_ or {}).items():
        t = f"{k}={_tekst(v)}"
        dijelovi.append("--var " + (t if _SIGURNO.fullmatch(t.replace("=", "", 1)) else f'"{t}"'))
    return " ".join(dijelovi)


# --- M27.1b: tekst s hrvatskim navodnicima -------------------------------------------------------------------
# PowerShell (5.1 i 7) „ “ ” smatra običnim dvostrukim navodnicima, a ‘ ’ ‚ ‛ jednostrukima (about_Quoting_Rules).
# Tekst u "…" s „…” unutra zato se prekine na navodniku (M26.4):
#   --od "kaže „eee” pa"            → 'kaže ' + 'eee pa'               (5.1 i 7)
#   --tekst "“Klima u 2 koraka”"   → 'Klima' 'u' '2' 'koraka' (5.1),  '' 'Klima' 'u' '2' 'koraka' (7)
# U jednostrukim navodnicima '…' isti tekst stigne cijel u bashu i u oba PowerShella (tests/powershell_proba.py).
NAVODNICI = "„“”"
APOSTROFI = "‘’‚‛"
SAVJET_NAVODNICI = ("PowerShell (Claude na Windowsu) navodnike „ “ ” smatra običnim navodnicima i na njima prekine "
                    "tekst. Napiši cijeli tekst u jednostrukim navodnicima, npr. --od 'kaže „eee” pa' (bez apostrofa "
                    "' ’ unutra), ili ga napiši bez „ ”.")


def raspolovljen_tekst(argv):
    """argv → opis znaka da je ljuska raspolovila tekst, ili None.

    Znakovi (ni bash ni PowerShell ih ne daju kad je tekst cijel): argument s razmakom na početku ili kraju
    ('kaže ' + 'eee pa'), i prazan argument iza kojeg slijedi riječ, ne opcija ('' 'Klima' …, PowerShell 7)."""
    argv = [str(a) for a in argv]
    for i, t in enumerate(argv):
        if t.strip() and t != t.strip(" "):
            dalje = [repr(x) for x in argv[i + 1:i + 3] if not x.startswith("-")]
            return " + ".join([repr(t), *dalje])
        if t == "" and i + 1 < len(argv) and argv[i + 1] and not argv[i + 1].startswith("-"):
            return " + ".join(repr(x) for x in argv[i:i + 3])
    return None


def poruka_raspolovljeno(argv):
    z = raspolovljen_tekst(argv)
    return f"tekst u naredbi je raspolovljen ({z}). {SAVJET_NAVODNICI}" if z else None


def _visak_rijeci(poruka):
    """'unrecognized arguments: u 2 koraka' → True kad je višak samo riječi (ne opcije)."""
    m = re.search(r"unrecognized arguments: (.*)$", poruka)
    return bool(m) and not any(t.startswith("-") for t in m.group(1).split())


def ugradi(argparse_modul=None):
    """Svaki ArgumentParser u Shofeovim skriptama: raspolovljen tekst u sys.argv → greška sa savjetom (prije
    čitanja argumenata, i na Linuxu); višak riječi na Windowsu → ista greška argparsea + savjet. Jednom po procesu.
    Skripta koja argumente preda sama (efekti.py: spoji_raspolovljeno) zove provjeri(ap, argv)."""
    import argparse as _ap
    ap_ = argparse_modul or _ap
    P = ap_.ArgumentParser
    if getattr(P, "_shofe_ljuska", False):
        return
    izvorni_parse, izvorni_error = P.parse_known_args, P.error

    def parse_known_args(self, args=None, namespace=None):
        import sys
        poruka = poruka_raspolovljeno(sys.argv[1:]) if args is None else None   # popis iz koda se ne dira
        if poruka:
            self.error(poruka)
        return izvorni_parse(self, args, namespace)

    def error(self, message):
        import sys
        if sys.platform == "win32" and _visak_rijeci(message) and SAVJET_NAVODNICI not in message:
            message = (f"{message}\nAko je tekst imao navodnike „…” ili “…”: {SAVJET_NAVODNICI}")
        return izvorni_error(self, message)

    P.parse_known_args, P.error, P._shofe_ljuska = parse_known_args, error, True


def provjeri(ap, argv):
    """Za skriptu koja parse_args dobiva popis (ne sys.argv): ista provjera kao ugradi()."""
    poruka = poruka_raspolovljeno(argv)
    if poruka:
        ap.error(poruka)
    return argv


# --- M27.1c: u kojoj ljusci Claude pokreće naredbe (redak u doctor.py) -----------------------------------------
# Claude Code na Windowsu s Gitom radi u Git Bashu, bez njega u PowerShellu (Windows 10 / 11: Windows PowerShell 5.1;
# PowerShell 7 samo ako je instaliran). Naredbu iz alata PowerShell pokrene kroz cmd.exe (claude → cmd → powershell
# → python), a svakom procesu koji pokrene postavi CLAUDECODE=1 (code.claude.com/docs/en/env-vars).
# Ljuska = najbliži predak procesa koji je ljuska; pokretači Pythona (py.exe, python.exe, uv) se preskaču.
# Samo standardna biblioteka: doctor mora raditi i kad nijedan paket nije instaliran.
POKRETACI = re.compile(r"^(py|pyw|python|pythonw|python3(\.\d+)?|uv|uvx|conhost|winpty|timeout|env|nice)$")
LJUSKE = {"powershell": "Windows PowerShell", "pwsh": "PowerShell", "bash": "bash", "sh": "sh", "zsh": "zsh",
          "fish": "fish", "dash": "dash", "cmd": "cmd"}


def _ime(put):
    ime = re.split(r"[\\/]", str(put or ""))[-1].lower().lstrip("-")   # login ljuska: "-zsh"
    return ime[:-4] if ime.endswith(".exe") else ime


def _preci_windows(najvise):
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    snap = k.CreateToolhelp32Snapshot(0x2, 0)    # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    procesi = {}
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            procesi[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)

    def put(pid, ime):
        h = k.OpenProcess(0x1000, False, pid)    # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ime
        try:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ime
        finally:
            k.CloseHandle(h)

    import os
    out, pid = [], os.getpid()
    for _ in range(najvise):
        roditelj = procesi.get(pid, (0, ""))[0]
        if not roditelj or roditelj == pid or roditelj not in procesi:
            break
        out.append(put(roditelj, procesi[roditelj][1]))
        pid = roditelj
    return out


def _preci_posix(najvise):
    import os
    import subprocess
    from pathlib import Path
    out, pid = [], os.getpid()
    for _ in range(najvise):
        try:
            if Path(f"/proc/{pid}/stat").exists():
                roditelj = int(Path(f"/proc/{pid}/stat").read_text(errors="replace").rsplit(")", 1)[1].split()[1])
                if roditelj <= 1:
                    break
                try:
                    ime = os.readlink(f"/proc/{roditelj}/exe")
                except OSError:
                    ime = Path(f"/proc/{roditelj}/comm").read_text(errors="replace").strip()
            else:   # Mac
                r = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
                roditelj = int(r.stdout.strip() or 0)
                if roditelj <= 1:
                    break
                ime = subprocess.run(["ps", "-o", "comm=", "-p", str(roditelj)], capture_output=True, text=True,
                                     timeout=5).stdout.strip()
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            break
        out.append(ime.lstrip("-"))     # login ljuska: "-bash"
        pid = roditelj
    return out


def preci(najvise=8):
    """Putovi (ili imena) izvršnih datoteka roditelja ovog procesa, od najbližeg prema gore; [] ako ne ide."""
    import sys
    try:
        return _preci_windows(najvise) if sys.platform == "win32" else _preci_posix(najvise)
    except Exception:  # noqa: BLE001 — samo za ispis u doctoru; nikad ne ruši provjeru
        return []


def verzija_powershella(exe, timeout=20):
    """'5.1.26100.…' / '7.5.1' ili None (exe = put iz preci())."""
    import subprocess
    try:
        r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", "$PSVersionTable.PSVersion.ToString()"],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    v = r.stdout.strip()
    return v if re.fullmatch(r"\d+(\.\d+)*(-\S+)?", v) else None


def prepoznaj(preci_, env, windows, verzija=verzija_powershella):
    """→ {"ljuska": "Windows PowerShell" / "PowerShell" / "Git Bash" / "bash" / "cmd" / … ili None,
          "verzija": "5.1" / "7.5" / None, "put": exe ili None, "claude": bool, "lanac": [imena]}"""
    lanac = [_ime(p) for p in preci_]
    claude = str(env.get("CLAUDECODE", "")) == "1" or any(i.startswith("claude") for i in lanac)
    out = {"ljuska": None, "verzija": None, "put": None, "claude": claude, "lanac": lanac}
    for put, ime in zip(preci_, lanac):
        if POKRETACI.match(ime):
            continue
        if ime in LJUSKE:
            lj = LJUSKE[ime]
            if windows and ime in ("bash", "sh"):
                lj = "Git Bash" if env.get("MSYSTEM") or "git" in str(put).lower() else "bash"
            out.update(ljuska=lj, put=str(put))
            if ime in ("powershell", "pwsh"):
                v = verzija(str(put)) if verzija else None
                out["verzija"] = ".".join(v.split(".")[:2]) if v else ("5.1" if ime == "powershell" else None)
        break
    return out


def opis(p):
    """(ok, poruka) za redak „ljuska” u doctor.py."""
    if not p.get("ljuska"):
        return None, "ne vidim u kojoj ljusci radi" + (f" ({' → '.join(p['lanac'][:3])})" if p.get("lanac") else "")
    ime = p["ljuska"] + (f" {p['verzija']}" if p.get("verzija") else "")
    if not p.get("claude"):
        return True, f"{ime} (ovu provjeru nije pokrenuo Claude; Claude sam bira ljusku)"
    if "PowerShell" in p["ljuska"]:
        return True, (f"Claude radi u: {ime} — tekst s „…” u naredbi u jednostrukim navodnicima; varijabla okoline "
                      "samo za jednu naredbu: $env:IME=1; python …")
    if p["ljuska"] == "cmd":
        return True, f"Claude radi u: {ime} — jednostruki navodnici ovdje nisu navodnici, tekst piši u \"…\" bez „ ”"
    return True, f"Claude radi u: {ime}"
