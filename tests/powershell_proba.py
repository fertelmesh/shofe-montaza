"""M26.4 (plan M27): stignu li naredbe iz uputa do Shofeovih skripti kad ih Claude pokrene u PowerShellu?

Claude Code na Windowsu bez Gita (Git for Windows nije potreban od 2026.) sve naredbe pokreće alatom PowerShell,
a na Windowsu 10 / 11 bez dodatne instalacije to je Windows PowerShell 5.1 (`powershell.exe`); PowerShell 7
(`pwsh`) se uzme samo ako ga je korisnik sam instalirao. Upute (SKILL.md, upute/*.md) pisane su kao za bash.

Ovaj alat izvadi svaku naredbu iz uputa (`python "<skill>/scripts/x.py" …` ili `x.py …` u `…`), zamijeni
zamjenska imena (`<…>` → X, izborne `[…]` izostavi) i usporedi argumente koje skripta dobije:
  posix   — kako ih razdvoji bash (Git Bash, Linux; `shlex.split`) = ono što je pisac uputa mislio
  ps51    — Windows PowerShell 5.1 (`powershell.exe -EncodedCommand`, kao jedna naredba)
  ps7     — PowerShell 7 (`pwsh`), ako postoji
M27.1c: uspoređuje i ISHOD — što prava skripta razumije iz tih argumenata (`tests/powershell_ishod.py`: skripta
se pokrene do argparsea, uključujući `ljuska`, i stane prije ikakvog rada). Isti argv daje isti ishod, a drukčiji
argv može dati isti ishod (`--potpis ""` → u 5.1 samo `--potpis`, a to skripta čita kao prazan potpis).

  python tests/powershell_proba.py popis            naredbe iz uputa i kako ih razdvoji bash (bilo koji sustav)
  python tests/powershell_proba.py ishod            bilo koji sustav: ishod svake naredbe u bashu (provjera alata)
  python tests/powershell_proba.py mjeri [--out f] [--strogo]
                                                    Windows: usporedba posix / ps51 / ps7 → JSON + sažetak;
                                                    --strogo: izlaz 1 ako se ishod igdje tiho razlikuje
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
ISHOD = R / "powershell_ishod.py"
SKRIPTE = R.parent / "shofe-montaza" / "scripts"
ODJEK = "import json, os, sys\nopen(os.environ['SHOFE_ODJEK_IZLAZ'], 'w', encoding='utf-8').write(json.dumps(sys.argv[1:]))\n"


def _sredi(ostatak):
    """Argumenti naredbe kako bi ih Claude napisao: zamjenska imena → stvarne vrijednosti, izborno izostavljeno."""
    s = re.sub(r"\s*\[[^\[\]]*\|[^\[\]]*\]", "", ostatak)  # [--format 9:16|16:9] → izostavi (izbor)
    s = re.sub(r"\[([^\[\]]*)\]", r"\1", s)                # [--samo naglasak,prica] → uzmi
    s = re.sub(r"<[^<>]+>", "X", s)                      # <clips or folder> → X
    s = re.sub(r"(?<=\s)[NS](?=\s|$)", "2", s)             # --broj N, --od S → broj (M27.1c: ishod, ne greška)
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


# Argumenti kakve Claude sam napiše (citat iz transkripta, poruka korisniku, prazan argument iz uputa) — nisu
# doslovno u uputama, ali oblik jest (`--od "…"`, `naredbe.py gotovo N3 "…"`, `--potpis ""`, `--serija ""`).
DODATNO = [
    ("upute/naredbe.md", 'uredi.py shofe_projekt makni --od "Prvo, koliko košta" --do "tristo eura."'),
    ("upute/naredbe.md", 'uredi.py shofe_projekt makni --od "kaže „eee” pa" --do "kraj."'),
    ("upute/stranica.md", 'naredbe.py gotovo N3 "Izrezao sam „eee” i pauze; nova verzija je reel_v2.mp4."'),
    ("upute/ispravci.md", 'titlovi.py shofe_projekt --hook "“Klima u 2 koraka”"'),   # stari; --hook ne postoji
    ("upute/objava.md", 'objava.py serija "SF klima" --potpis ""'),
    ("upute/objava.md", 'objava.py shofe_projekt --serija ""'),
    ("upute/objava.md", 'objava.py serija "SF klima" --hashtagovi "#sfklima,#kutina"'),
    ("upute/naredbe.md", 'uredi.py shofe_projekt trazi "200 $ mjesečno"'),
    ("upute/naredbe.md", 'uredi.py shofe_projekt trazi "Marko\'s reel"'),
    ("upute/uvoz.md", 'prepare.py "C:/Users/Marko/Videos/Reel (1)/klip 1.mp4" --out "C:/Users/Marko/Videos/Reel (1)/shofe_projekt"'),
    ("upute/grafika.md", 'efekti.py projekt dodaj brojac 0:12-0:15 --na "350 eura"'),
    # M27.1a: oblici koji zamjenjuju JSON i prazan argument
    ("upute/grafika.md", 'efekti.py projekt dodaj popis 0:12-0:15 --var "stavke=Filtere|Vanjsku jedinicu" --var boja=#FF7A00'),
    ("upute/grafika.md", 'efekti.py projekt dodaj brojac 0:12-0:15 --var "predznak=−" --var "opis=Klima troši 15 % manje, zimi"'),
    ("upute/objava.md", 'objava.py serija "SF klima" --bez-potpisa'),
    ("upute/objava.md", 'objava.py shofe_projekt --bez-serije'),
    # M27.1b: tekst s hrvatskim navodnicima u jednostrukim navodnicima (pravilo u SKILL.md)
    ("SKILL.md", "uredi.py shofe_projekt makni --od 'kaže „eee” pa' --do 'kraj.'"),
    ("upute/stranica.md", "naredbe.py gotovo N3 'Izrezao sam „eee” i pauze; nova verzija je reel_v2.mp4.'"),
    ("upute/objava.md", "naslovna.py shofe_projekt --tekst '“Klima u 2 koraka”'"),
    ("upute/objava.md", "naslovna.py shofe_projekt --tekst '„Klima u 2 koraka“'"),
    ("upute/objava.md", "objava.py serija 'SF klima' --napomena 'ton: „ti”, poziv: „javi se”, bez $ i €'"),
    # M27.1c: stari oblik grafike (JSON) — upute ga više ne nude, ali ga Claude zna napisati iz navike
    ("upute/grafika.md", """efekti.py projekt dodaj brojac 0:12-0:15 --varijable '{"broj": "350", "opis": "uštede godišnje"}'"""),
]

# Oblici koje upute više ne nude (M27.1b): u PowerShellu smiju dati grešku sa savjetom, ali ne tiho drukčiji ishod.
STARI = {
    'uredi.py shofe_projekt makni --od "kaže „eee” pa" --do "kraj."',
    'naredbe.py gotovo N3 "Izrezao sam „eee” i pauze; nova verzija je reel_v2.mp4."',
    'titlovi.py shofe_projekt --hook "“Klima u 2 koraka”"',
}


def dodatno():
    out = []
    for dat, t in DODATNO:
        pm = POCETAK.match(t)
        args = t[pm.end():].strip()
        red = {"datoteka": dat, "naredba": t, "skripta": pm.group(2), "argumenti": args,
               "posix": shlex.split(args), "dodatno": True}
        if t in STARI:
            red["stari"] = True
        out.append(red)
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


def _ps_ishod(exe, py, skripta, args, izlaz):
    """{"argv": …, "ishod": …} kad PowerShell pokrene pravu skriptu (do argparsea) s ovim argumentima."""
    cmd = f"& '{py}' '{ISHOD}' '{SKRIPTE / skripta}' {args}"
    enc = base64.b64encode(cmd.encode("utf-16-le")).decode()
    izlaz.unlink(missing_ok=True)
    r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, env=dict(os.environ, SHOFE_ODJEK_IZLAZ=str(izlaz)), timeout=120)
    if izlaz.exists():
        return json.loads(izlaz.read_text(encoding="utf-8"))
    return {"argv": None, "ishod": {"pao": (r.stderr or r.stdout).decode("utf-8", "replace")[-300:]}}


def ishod_bash(skripta, posix, izlaz, py=None):
    """Ishod istih argumenata bez ljuske (popis kako ga razdvoji bash) — mjerilo za PowerShell."""
    izlaz.unlink(missing_ok=True)
    r = subprocess.run([py or sys.executable, str(ISHOD), str(SKRIPTE / skripta), *posix], capture_output=True,
                       env=dict(os.environ, SHOFE_ODJEK_IZLAZ=str(izlaz)), timeout=120)
    if izlaz.exists():
        return json.loads(izlaz.read_text(encoding="utf-8"))
    return {"argv": None, "ishod": {"pao": (r.stderr or r.stdout).decode("utf-8", "replace")[-300:]}}


def isti_ishod(a, b):
    """Razumije li skripta isto? Ishod bez argparsea (ručni sys.argv) uspoređuje se po argv."""
    if not a or not b:
        return False
    ia, ib = a.get("ishod") or {}, b.get("ishod") or {}
    if "pao" in ia or "pao" in ib:
        return False
    if "ns" in ia or "greska" in ia:
        return ia == ib
    return ia == ib and a.get("argv") == b.get("argv")


VRSTE = ("isto", "greška sa savjetom", "greška i u bashu", "tiho drukčije")


def vrsta_razlike(bash, ps):
    """'isto' / 'greška sa savjetom' (skripta odbije raspolovljen tekst) / 'greška i u bashu' (naredba ne radi ni u
    bashu, samo je poruka drukčija — npr. nepostojeća opcija) / 'tiho drukčije'."""
    if isti_ishod(bash, ps):
        return "isto"
    g = ((ps or {}).get("ishod") or {}).get("greska")
    if g and ("jednostrukim navodnicima" in g or "raspolovljen" in g):
        return "greška sa savjetom"
    if g is not None and ((bash or {}).get("ishod") or {}).get("greska") is not None:
        return "greška i u bashu"
    return "tiho drukčije"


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
        for n in naredbe() + dodatno():
            red = dict(n)
            red["posix_ishod"] = ishod_bash(n["skripta"], n["posix"], izlaz, py)
            for ime, exe in ljuske:
                if exe:
                    r = _ps_ishod(exe, py, n["skripta"], n["argumenti"], izlaz)
                    red[ime + "_ishod"] = r
                    # argv bilježi isti omotač; samo kad PowerShell nije ni pokrenuo Python, odjek kao prije
                    red[ime] = r["argv"] if r.get("argv") is not None else _ps(exe, py, odjek, n["argumenti"], izlaz)
            out["naredbe"].append(red)
    return out


def razlike_ishoda(d):
    """{ljuska: {vrsta: [naredba…]}} — samo naredbe s ishodom (mjerenja prije M27.1c ga nemaju)."""
    out = {}
    for ime in d["ljuske"]:
        po = out.setdefault(ime, {})
        for n in d["naredbe"]:
            if "posix_ishod" in n and ime + "_ishod" in n:
                po.setdefault(vrsta_razlike(n["posix_ishod"], n[ime + "_ishod"]), []).append(n)
    return out


def prekrsaji(d):
    """Što ne smije biti: naredba iz uputa ili preporučeni oblik s drukčijim ishodom nego u bashu (makar i greškom),
    ili stari oblik koji tiho učini nešto drugo (greška, i kad je bez savjeta, nije tiha). [(ljuska, naredba, vrsta)]"""
    out = []
    for ime, po in razlike_ishoda(d).items():
        for vrsta, ns in po.items():
            for n in ns:
                if vrsta == "isto" or (n.get("stari") and vrsta in ("greška sa savjetom", "greška i u bashu")):
                    continue
                out.append((ime, n["naredba"], vrsta))
    return out


def sazetak(d):
    upute = [n for n in d["naredbe"] if not n.get("dodatno")]
    redovi = [f"Naredbi iz uputa: {len(upute)}"]
    for ime, lj in d["ljuske"].items():
        krive = [n for n in upute if n.get(ime) != n["posix"]]
        po = {}
        for n in krive:
            po.setdefault(razlog(n["posix"], n.get(ime)), []).append(n)
        redovi.append(f"\n{ime} (PowerShell {lj['verzija']}): drukčije nego bash {len(krive)} / {len(upute)}")
        for r, ns in sorted(po.items(), key=lambda x: -len(x[1])):
            redovi.append(f"  {len(ns):3d}  {r}")
            for n in ns[:40]:
                redovi.append(f"       {n['datoteka']}: {n['naredba'][:110]}")
                redovi.append(f"         bash → {n['posix']}")
                redovi.append(f"         {ime} → {n.get(ime)}")
    if any("posix_ishod" in n for n in d["naredbe"]):
        redovi.append("\nIshod (što skripta razumije, nakon ljuske) prema bashu:")
        for ime, po in razlike_ishoda(d).items():
            for skup, uvjet in (("upute", lambda n: not n.get("dodatno")),
                                ("dodatno, preporučeni oblik", lambda n: n.get("dodatno") and not n.get("stari")),
                                ("dodatno, stari oblik", lambda n: n.get("stari"))):
                broj = {v: len([n for n in ns if uvjet(n)]) for v, ns in po.items()}
                ukupno = sum(broj.values())
                if ukupno:
                    redovi.append(f"  {ime} {skup}: " + ", ".join(f"{v} {broj.get(v, 0)}" for v in VRSTE)
                                  + f" / {ukupno}")
        for ime, naredba, vrsta in prekrsaji(d):
            redovi.append(f"  !! {ime}: {vrsta}: {naredba[:110]}")
        bez = [n for n in d["naredbe"] if (n.get("posix_ishod") or {}).get("ishod", {}).get("pao")]
        for n in bez:
            redovi.append(f"  (bash: skripta pala prije argparsea) {n['naredba'][:100]}")
    dod = [n for n in d["naredbe"] if n.get("dodatno")]
    if dod:
        redovi.append(f"\nArgumenti kakve Claude sam napiše: {len(dod)}")
        for n in dod:
            redovi.append(f"  {n['naredba']}\n         bash → {n['posix']}")
            for ime in d["ljuske"]:
                ok = "isto" if n.get(ime) == n["posix"] else n.get(ime)
                redovi.append(f"         {ime} → {ok}")
    return "\n".join(redovi)


def main(argv):
    if not argv or argv[0] == "popis":
        for n in naredbe():
            print(f"{n['datoteka']}: {n['naredba']}\n    → {n['posix']}")
        print(len(naredbe()))
        for n in dodatno():
            print(f"(dodatno) {n['naredba']}\n    → {n['posix']}")
    elif argv[0] == "ishod":
        with tempfile.TemporaryDirectory() as t:
            izlaz = Path(t) / "ishod.json"
            for n in naredbe() + dodatno():
                i = ishod_bash(n["skripta"], n["posix"], izlaz)
                print(f"{n['naredba'][:100]}\n    → {json.dumps(i['ishod'], ensure_ascii=False)[:200]}")
    elif argv[0] == "mjeri":
        d = mjeri()
        if "--out" in argv:
            Path(argv[argv.index("--out") + 1]).write_text(json.dumps(d, ensure_ascii=False, indent=1),
                                                           encoding="utf-8")
        print(sazetak(d))
        if "--strogo" in argv and prekrsaji(d):
            sys.exit(1)
    elif argv[0] == "sazetak":
        print(sazetak(json.loads(Path(argv[1]).read_text(encoding="utf-8"))))


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])
