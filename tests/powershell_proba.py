"""M26.4 (plan M27): stignu li naredbe iz uputa do Shofeovih skripti kad ih Claude pokrene u PowerShellu?

Claude Code na Windowsu bez Gita (Git for Windows nije potreban od 2026.) sve naredbe pokreće alatom PowerShell,
a na Windowsu 10 / 11 bez dodatne instalacije to je Windows PowerShell 5.1 (`powershell.exe`); PowerShell 7
(`pwsh`) se uzme samo ako ga je korisnik sam instalirao. Upute (SKILL.md, upute/*.md) pisane su kao za bash.

Ovaj alat izvadi svaku naredbu iz uputa (`python "<skill>/scripts/x.py" …` ili `x.py …` u `…`), zamijeni
zamjenska imena (`<…>` → X, izborne `[…]` izostavi) i usporedi argumente koje skripta dobije:
  posix   — kako ih razdvoji bash (Git Bash, Linux; `shlex.split`) = ono što je pisac uputa mislio
  ps51    — Windows PowerShell 5.1 (`powershell.exe -EncodedCommand`, kao jedna naredba)
  ps7     — PowerShell 7 (`pwsh`), ako postoji
Skripta je zamijenjena odjekom (`sys.argv` u JSON datoteku), pa se ništa ne izvršava.

  python tests/powershell_proba.py popis            naredbe iz uputa i kako ih razdvoji bash (bilo koji sustav)
  python tests/powershell_proba.py mjeri [--out f]  Windows: usporedba posix / ps51 / ps7 → JSON + sažetak
  python tests/powershell_proba.py sazetak f.json   sažetak spremljenog mjerenja
"""
import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))

import upute_skilla  # noqa: E402

KOD = re.compile(r"`([^`\n]+)`")
POCETAK = re.compile(r'^(?:python "<skill>/scripts/(\w+\.py)"|(\w+\.py))(?=\s)')
ODJEK = "import json, os, sys\nopen(os.environ['SHOFE_ODJEK_IZLAZ'], 'w', encoding='utf-8').write(json.dumps(sys.argv[1:]))\n"


def _sredi(ostatak):
    """Argumenti naredbe kako bi ih Claude napisao: zamjenska imena → stvarne vrijednosti, izborno izostavljeno."""
    s = re.sub(r"\s*\[[^\[\]]*\|[^\[\]]*\]", "", ostatak)  # [--format 9:16|16:9] → izostavi (izbor)
    s = re.sub(r"\[([^\[\]]*)\]", r"\1", s)                # [--samo naglasak,prica] → uzmi
    s = re.sub(r"<[^<>]+>", "X", s)                      # <clips or folder> → X
    s = s.replace("…", "x")
    if any(z in s for z in "|[]<>") or "..." in s:
        return None
    return s.strip()


def naredbe():
    """[{datoteka, naredba, skripta, argumenti, posix}] — svaka izvršiva naredba iz uputa (jednom)."""
    out, vidjeno = [], set()
    for p in upute_skilla.poglavlja():
        for m in KOD.finditer(p.read_text(encoding="utf-8")):
            t = m.group(1).strip()
            pm = POCETAK.match(t)
            if not pm:
                continue
            args = _sredi(t[pm.end():])
            if args is None or (t in vidjeno):
                continue
            try:
                posix = shlex.split(args)
            except ValueError:
                continue
            vidjeno.add(t)
            out.append({"datoteka": p.name if p.name == "SKILL.md" else f"upute/{p.name}", "naredba": t,
                        "skripta": pm.group(1) or pm.group(2), "argumenti": args, "posix": posix})
    return out


def _ps(exe, py, odjek, args, izlaz):
    cmd = f"& '{py}' '{odjek}' {args}"
    enc = base64.b64encode(cmd.encode("utf-16-le")).decode()
    izlaz.unlink(missing_ok=True)
    r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, env=dict(os.environ, SHOFE_ODJEK_IZLAZ=str(izlaz)), timeout=60)
    if izlaz.exists():
        return json.loads(izlaz.read_text(encoding="utf-8"))
    return {"greska": r.stderr.decode("utf-8", "replace")[-300:] or r.stdout.decode("utf-8", "replace")[-300:]}


def razlog(posix, dobiveno):
    """Kratko zašto se razlikuje (za sažetak)."""
    if isinstance(dobiveno, dict):
        return "PowerShell odbio naredbu"
    if any('"' in a for a in posix) and len(dobiveno) == len(posix):
        return "nestali navodnici unutar argumenta (JSON, HTML)"
    if any(re.fullmatch(r"[^\s\"']*,[^\s\"']*", a) for a in posix) and len(dobiveno) > len(posix):
        return "zarez bez navodnika = popis, razdvojen na više argumenata"
    return "drugo"


def mjeri():
    py = sys.executable
    ljuske = [("ps51", shutil.which("powershell.exe") or shutil.which("powershell")), ("ps7", shutil.which("pwsh"))]
    out = {"python": py, "ljuske": {}, "naredbe": []}
    with tempfile.TemporaryDirectory() as d:
        odjek = Path(d) / "odjek.py"
        odjek.write_text(ODJEK, encoding="utf-8")
        izlaz = Path(d) / "argv.json"
        for ime, exe in ljuske:
            if exe:
                v = subprocess.run([exe, "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"],
                                   capture_output=True, text=True).stdout.strip()
                out["ljuske"][ime] = {"exe": exe, "verzija": v}
        for n in naredbe():
            red = dict(n)
            for ime, exe in ljuske:
                if exe:
                    red[ime] = _ps(exe, py, odjek, n["argumenti"], izlaz)
            out["naredbe"].append(red)
    return out


def sazetak(d):
    redovi = [f"Naredbi iz uputa: {len(d['naredbe'])}"]
    for ime, lj in d["ljuske"].items():
        krive = [n for n in d["naredbe"] if n.get(ime) != n["posix"]]
        po = {}
        for n in krive:
            po.setdefault(razlog(n["posix"], n.get(ime)), []).append(n)
        redovi.append(f"\n{ime} (PowerShell {lj['verzija']}): drukčije nego bash {len(krive)} / {len(d['naredbe'])}")
        for r, ns in sorted(po.items(), key=lambda x: -len(x[1])):
            redovi.append(f"  {len(ns):3d}  {r}")
            for n in ns[:40]:
                redovi.append(f"       {n['datoteka']}: {n['naredba'][:110]}")
                redovi.append(f"         bash → {n['posix']}")
                redovi.append(f"         {ime} → {n.get(ime)}")
    return "\n".join(redovi)


def main(argv):
    if not argv or argv[0] == "popis":
        for n in naredbe():
            print(f"{n['datoteka']}: {n['naredba']}\n    → {n['posix']}")
        print(len(naredbe()))
    elif argv[0] == "mjeri":
        d = mjeri()
        if "--out" in argv:
            Path(argv[argv.index("--out") + 1]).write_text(json.dumps(d, ensure_ascii=False, indent=1),
                                                           encoding="utf-8")
        print(sazetak(d))
    elif argv[0] == "sazetak":
        print(sazetak(json.loads(Path(argv[1]).read_text(encoding="utf-8"))))


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])
