"""M25.1 / M25.2: tablica prve instalacije na Windowsu (instalacija.yml → tests/instalacija_windows.ps1).

  python tests/instalacija.py sazetak MAPA                 JSON-i poslova → tablica (+ redak INSTALACIJA_PAKET za uvoz)
  python tests/instalacija.py uvoz LOG --izlaz REZ.json    log posla `sazetak` (ili paket) → jedan JSON svih scenarija
  python tests/instalacija.py tablica REZ.json             tablica iz spremljenog rezultata
  `sazetak --trazi-sve` izlazi s 1 kad neki scenarij ne radi (M25.2: CI crven kad Marko ne bi mogao instalirati)

Svaki scenarij (Python s python.org kakav Marko može imati) ima korake: python (instalacija Pythona),
instaliraj (INSTALIRAJ.bat), doctor (doctor.py iz instalirane kopije), whisper i parakeet (dimni test na klip2.mp4).
Korak: {kod, s, zadnji (zadnji retci ispisa)} + dodatno (pip_greske, crveno_nedostaje, nedostaje, rijeci …).
"""
import argparse
import base64
import gzip
import json
import re
import sys
from pathlib import Path

OZNAKA = "INSTALACIJA_PAKET"
# redoslijed scenarija u tablici
REDOSLIJED = ["3.11", "3.12", "3.13", "3.14", "3.15", "3.15+3.12", "upravitelj", "nema"]
# klip2.mp4: „Drugi korak, skinite filter i operite ga mlakom vodom. To je to, vidimo se u Sunčanom putu!” (16 riječi)
MIN_RIJECI = 5

ISHODI = {
    "radi": "radi",
    "python": "Python se nije instalirao",
    "paketi": "Python paketi se ne instaliraju",
    "kopija": "skill nije kopiran",
    "doctor": "doctor.py javlja da nešto nedostaje",
    "whisper": "transkripcija (whisper) ne radi",
    "parakeet": "Parakeet ne radi",
}


def ucitaj_json(p):
    raw = Path(p).read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    raise ValueError(f"{p}: nije JSON")


def _kljuc(r):
    s = r.get("scenarij", "")
    return (REDOSLIJED.index(s) if s in REDOSLIJED else len(REDOSLIJED), s)


def ucitaj_mapu(mapa):
    return sorted((ucitaj_json(p) for p in sorted(Path(mapa).glob("*.json"))), key=_kljuc)


def korak(r, ime):
    return (r.get("koraci") or {}).get(ime) or {}


def uspio(k):
    return k.get("kod") in (0, "0")


def ishod(r):
    """→ ključ iz ISHODI: prvi korak koji nije prošao (redom kojim ih Marko prolazi)."""
    if not uspio(korak(r, "python")) and not r.get("python"):
        return "python"
    ins = korak(r, "instaliraj")
    doc = korak(r, "doctor")
    if not r.get("python"):
        return "python"
    if not ins.get("kopija", True):
        return "kopija"
    nedostaje = " ".join(doc.get("nedostaje") or [])
    if pip_greske(r) or "whisper" in nedostaje or "govornici" in nedostaje:
        return "paketi"
    if not uspio(doc):
        return "doctor"
    w = korak(r, "whisper")
    if not uspio(w) or (w.get("rijeci") or 0) < MIN_RIJECI:
        return "whisper"
    p = korak(r, "parakeet")
    if not uspio(p) or (p.get("rijeci") or 0) < MIN_RIJECI:
        return "parakeet"
    return "radi"


def sto_marko_vidi(r):
    """Zadnji smisleni redak prozora INSTALIRAJ.bat (bez „Press any key…” od `pause`)."""
    ins = korak(r, "instaliraj")
    retci = [x.strip() for x in (ins.get("zadnji") or "").splitlines() if x.strip()]
    retci = [x for x in retci if not re.match(r"(Press any key|Pritisnite bilo koju|Za nastavak)", x, re.I)]
    if ins.get("crveno_nedostaje"):
        return "crveno: „Nesto nedostaje … pokreni INSTALIRAJ.bat jos jednom”"
    if ins.get("zeleno_gotovo"):
        return "zeleno: „Gotovo. Zatvori i ponovno otvori Claude desktop …”"
    return retci[-1] if retci else ""


def _s(k):
    v = k.get("s")
    return f"{v:.0f} s" if isinstance(v, (int, float)) and v else "—"


def _kod(k):
    if not k:
        return "—"
    return "OK" if uspio(k) else f"kod {k.get('kod')}"


def pip_greske(r):
    """Retci pipa „ERROR: …” (ps1 hvata i „…Error:” iz tracebacka doctora — to nije pip)."""
    return [x for x in korak(r, "instaliraj").get("pip_greske") or [] if x.startswith("ERROR:")]


def ne_ide(r):
    """Paketi koje pip ne može instalirati na ovaj Python (pip install --dry-run po paketu)."""
    return [k for k, v in (r.get("paketi") or {}).items() if v != "da"]


def _podrzani():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))
    import python_izbor
    return python_izbor.PODRZANI


def novi_podrzani(rez):
    """Verzije `pythona` s PATH-a koje Shofe još ne podržava, a pip za njih nađe sve pakete."""
    out = set()
    for r in rez:
        v = ".".join((r.get("python_pathu") or "").split(".")[:2])
        if v and r.get("paketi") and not ne_ide(r) and tuple(map(int, v.split("."))) not in _podrzani():
            out.add(v)
    return sorted(out)


def ne_rade(rez):
    """Scenariji koji ne rade ili kojima nedostaje rezultat (posao pao prije JSON-a)."""
    po = {r.get("scenarij"): r for r in rez}
    return [s for s in REDOSLIJED if s not in po or ishod(po[s]) != "radi"]


def redak(r):
    ins, doc, w, p = (korak(r, x) for x in ("instaliraj", "doctor", "whisper", "parakeet"))
    pip = (pip_greske(r) or [""])[0]
    return {
        "scenarij": r.get("scenarij"),
        "python": r.get("python") or "—",
        "instaliraj": f"{_kod(ins)}, {_s(ins)}",
        "doctor": _kod(doc) + (f" ({', '.join(x.split(':')[0].replace('[!!] ', '') for x in doc.get('nedostaje') or [])})"
                               if doc.get("nedostaje") else ""),
        "whisper": f"{_kod(w)}, {_s(w)}, {w.get('rijeci', 0)} riječi" if w else "—",
        "parakeet": f"{_kod(p)}, {_s(p)}, {p.get('rijeci', 0)} riječi" if p else "—",
        "ishod": ISHODI[ishod(r)],
        "vidi": sto_marko_vidi(r),
        "pip": pip[:140],
        "ne_ide": ", ".join(ne_ide(r)) or ("—" if not r.get("paketi") else "svi idu"),
    }


def tablica(rez):
    out = ["| Python s python.org | install.ps1 uzeo | INSTALIRAJ.bat | doctor.py | whisper tiny | Parakeet | Ishod | "
           "Što Marko vidi na kraju | Paketi koji ne idu |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rez:
        d = redak(r)
        out.append(f"| {d['scenarij']} | {d['python']} | {d['instaliraj']} | {d['doctor']} | {d['whisper']} | "
                   f"{d['parakeet']} | **{d['ishod']}** | {d['vidi']} | {d['ne_ide']} |")
    greske = [(r.get("scenarij"), redak(r)["pip"]) for r in rez if redak(r)["pip"]]
    if greske:
        out += ["", "Prva greška pipa:"] + [f"- {s}: `{g}`" for s, g in greske]
    return "\n".join(out)


def paket(rez):
    return base64.b64encode(gzip.compress(json.dumps(rez, ensure_ascii=False).encode("utf-8"))).decode("ascii")


def iz_paketa(tekst):
    return json.loads(gzip.decompress(base64.b64decode(tekst)).decode("utf-8"))


def uvoz(izvor):
    """Log posla `sazetak` (redak „INSTALACIJA_PAKET …”), sam paket ili JSON → popis rezultata."""
    tekst = Path(izvor).read_text(encoding="utf-8", errors="replace")
    m = re.search(OZNAKA + r"\s+([A-Za-z0-9+/=]{20,})", tekst)
    if m:
        return iz_paketa(m.group(1))
    tekst = tekst.strip()
    if tekst.startswith("["):
        return json.loads(tekst)
    return iz_paketa(tekst)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sazetak")
    p.add_argument("mapa")
    p.add_argument("--trazi-sve", action="store_true", help="izlazni kod 1 kad neki scenarij ne radi ili nedostaje")
    p = sub.add_parser("uvoz")
    p.add_argument("izvor")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("tablica")
    p.add_argument("rezultat")
    a = ap.parse_args(argv)
    if a.cmd == "sazetak":
        rez = ucitaj_mapu(a.mapa)
        print(f"## Prva instalacija na Windowsu ({len(rez)} scenarija)\n")
        print(tablica(rez))
        print(f"\n{OZNAKA} {paket(rez)}", file=sys.stderr)
        for v in novi_podrzani(rez):
            print(f"::notice::Python {v} sada ima kotače za sve pakete: dodaj ga u PODRZANI (python_izbor.py, install.ps1)")
        lose = ne_rade(rez)
        if a.trazi_sve and lose:
            print(f"::error::prva instalacija ne radi: {', '.join(lose)}")
            sys.exit(1)
    elif a.cmd == "uvoz":
        rez = sorted(uvoz(a.izvor), key=_kljuc)
        Path(a.izlaz).parent.mkdir(parents=True, exist_ok=True)
        Path(a.izlaz).write_text(json.dumps(rez, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(tablica(rez))
    else:
        print(tablica(sorted(json.loads(Path(a.rezultat).read_text(encoding="utf-8")), key=_kljuc)))


if __name__ == "__main__":
    main()
