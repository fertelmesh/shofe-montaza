"""M24.3: titl isječka iz epizode nakon Claudea — s oznakama drugog slušatelja `[whisper: …]` (M24.2) i bez njih.

Isti isječci, isti put kao M23.3 (`tests/titl_isjecaka.py`: Parakeet → plan.py → Claude ispravi `tekst` po
koraku 7 → titl točno kako ga render složi), jedina razlika je oznaka whispera u retcima transcript.txt — točno
kako je plan.py 0.99.79 piše (`slusatelj.neslaganja_isjecka` s pragom sigurnosti, `po_vremenu`, `oznaka`).
Whisperove riječi su iz M24.1 (`tests/fixtures/slusatelj_m24_1/`: whisper large-v3-turbo putem reela na
rasponu isječka ±1 s).

Dvije reference: FLEURS epizoda iz auta (doslovna → apsolutni broj krivih riječi po isječku) i Sabor u buci auta
(zapisnik nije doslovan → osim ukupnog broja gleda se svaka oznaka posebno: razred W = whisperov tekst je u
zapisniku, a Parakeetov nije — dva neovisna izvora u slaganju; P = obrnuto; O = ostalo).

  python tests/titl_oznake.py pripremi SKUP.json WHISPER.json --izlaz skup_oznake.json
      skup iz `titl_isjecaka.py pripremi` (ili M24.1 `slusatelj_isjecaka.py skup`) + whisper M24.1 → svaki isječak
      dobije `transcript_txt_oznake` i `oznake` [{id, w, d, razred}]
  python tests/titl_oznake.py zadatak skup_oznake.json (--oznake | --bez) --izlaz ZADATAK.md
      korak 7 iz SKILL.md doslovno + uputa za oznake iz koraka 6 isječaka (doslovno; isti tekst u oba slučaja) +
      retci isječaka s oznakama ili bez njih; bez reference, bez riječi o buci
  python tests/titl_oznake.py ocijeni skup_oznake.json --ispravci NAZIV=ispravci.json [...] [--md] [--json]
      krive riječi po isječku (kao M23.3) + što je Claude napravio na svakoj oznaci (uzeo whisper / ostavio
      Parakeet / treće) po razredu W / P / O
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
SKILL = ROOT / "shofe-montaza" / "SKILL.md"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_ispravka as mi  # noqa: E402
import slusatelj as sl  # noqa: E402
import titl_isjecaka as ti  # noqa: E402

_RED = re.compile(r"^\s*(?:X\s+)?#(\d+)\s")
_RJECNIK = "   [rječnik:"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


# --- oznake kako ih piše plan.py ------------------------------------------------------------------------------

def _niz(tekst):
    return " " + " ".join(mi.jednakovrijedno(tekst)) + " "


def razred(x, referenca):
    """W = whisperov tekst bloka je u referenci, a Parakeetov nije; P = obrnuto; O = ostalo (oba ili nijedan)."""
    ref = _niz(referenca)
    d, p = _niz(x["d"]), _niz(x["w"])
    if d.strip() and d in ref and (not p.strip() or p not in ref):
        return "W"
    if p.strip() and p in ref and (not d.strip() or d not in ref):
        return "P"
    return "O"


def oznake_isjecka(c, zapis):
    """Isječak skupa + whisperov zapis njegova raspona → [{id odsječka, w, d, razred}] i retci transcript.txt s
    oznakama (plan.py 0.99.79: `[whisper: …]` iza `[nesigurno: …]`, prije `[rječnik: …]`)."""
    nes = sl.neslaganja_isjecka(c["words"], zapis, c["od"], c["do"]) if zapis and zapis.get("words") else []
    segs = c["odsjecci"]
    po = sl.po_vremenu(nes, c["words"], [(s["od"], s["do"]) for s in segs])
    po_id = {segs[n]["id"]: v for n, v in po.items()}
    retci = []
    for l in c["transcript_txt"].splitlines():
        m = _RED.match(l)
        dodatak = sl.oznaka(po_id.get(int(m.group(1))), sl.ISJECCI_IME) if m else ""
        if dodatak and _RJECNIK in l:
            k = l.index(_RJECNIK)
            l = l[:k] + dodatak + l[k:]
        else:
            l += dodatak
        retci.append(l)
    ozn = [{"id": sid, "w": x["w"], "d": x["d"], "razred": razred(x, c["referenca"])}
           for sid, v in sorted(po_id.items()) for x in v]
    return ozn, "\n".join(retci)


def pripremi(skup, whisper):
    out = dict(skup, isjecci={})
    for k, c in skup["isjecci"].items():
        ozn, txt = oznake_isjecka(c, whisper.get(k))
        out["isjecci"][k] = dict(c, oznake=ozn, transcript_txt_oznake=txt)
    return out


# --- zadatak za Claudea ---------------------------------------------------------------------------------------

def uputa_oznake(skill=None):
    """Iz SKILL.md (isječci, korak 6, M24.2) doslovno: od „How to use them in step 7” do kraja rečenice o
    nesigurnim mjestima (bez naredbi i vremena whispera — oznake su već tu)."""
    t = (skill or SKILL).read_text(encoding="utf-8")
    a = t.index("How to use them in step 7")
    b = t.index("are not marked (there Parakeet was almost always right).", a)
    return t[a:b + len("are not marked (there Parakeet was almost always right).")]


def zadatak(skup, oznake):
    dijelovi = [
        "Ti si Claude sa skillom Shofe (montaža na hrvatskom). Marko je iz epizode izabrao isječke za Instagram,",
        "TikTok i Shorts. Epizodu je transkribirao Parakeet. Prije rendera (SKILL.md „Clips for social media”,",
        "korak 6: tvoji ispravci teksta u edit.json vrijede za svaki isječak) ispravljaš tekst odsječaka po",
        "koraku 7 iz SKILL.md:",
        "",
        *("> " + l for l in mi.korak7().splitlines()),
        "",
        "Korak 6 isječaka o oznakama `[whisper: „Parakeet” → „whisper”]` (drugi slušatelj na izabranim isječcima;",
        "pojavljuju se samo gdje je whisper čuo drukčije, a Parakeet nije bio siguran):",
        "",
        "> " + uputa_oznake(),
        "",
        "Ispod su retci `transcript.txt` za odsječke svakog izabranog isječka (isječak počinje i završava cijelom",
        "rečenicom; prvi i zadnji redak mogu imati i riječi izvan isječka). Redci s „X” na početku su izbačeni",
        "(ponovljeni pokušaji) i NE idu u titl — njih ne ispravljaj. `titlovi.py --recenice` ovdje ne možeš",
        "pokrenuti: rečenice pročitaj iz redaka.",
        "Vrati samo JSON: {\"<isječak>\": {\"<id odsječka>\": \"<ispravljeni tekst>\"}} — samo odsječke koje mijenjaš",
        "(cijeli novi tekst odsječka, bez oznaka u uglatim zagradama).",
        "",
    ]
    kljuc = "transcript_txt_oznake" if oznake else "transcript_txt"
    for ime, c in skup["isjecci"].items():
        dijelovi += [f"## {ime} ({c['trajanje']:.0f} s)", "", "```", c[kljuc].rstrip(), "```", ""]
    return "\n".join(dijelovi)


# --- ocjena oznaka ------------------------------------------------------------------------------------------

def _broj(niz, tekst):
    """Koliko puta se niz tokena (jednakovrijedno) pojavi u tekstu."""
    n, h = mi.jednakovrijedno(niz), mi.jednakovrijedno(tekst)
    if not n:
        return 0
    return sum(h[i:i + len(n)] == n for i in range(len(h) - len(n) + 1))


def ishod(x, prije, poslije):
    """Što je Claude napravio na oznaci x u odsječku (tekst prije → poslije): `whisper` (uzeo whisperov tekst
    bloka), `parakeet` (Parakeetov ostao), `trece` (ni jedno ni drugo)."""
    w, d = x["w"], x["d"]
    pw0, pw1 = _broj(w, prije), _broj(w, poslije)
    dw0, dw1 = _broj(d, prije), _broj(d, poslije)
    if mi.jednakovrijedno(d) and dw1 > dw0 and (pw1 < pw0 or not mi.jednakovrijedno(w)):
        return "whisper"
    if pw1 < pw0 and (not mi.jednakovrijedno(d) or _niz(d) in _niz(w)):
        return "whisper"   # whisper je čuo manje riječi („trenutno sad” → „trenutno”), Claude je višak maknuo
    if pw1 >= pw0 and (not mi.jednakovrijedno(w) or pw0 > 0) and dw1 <= dw0:
        return "parakeet"
    return "trece"


def oznake_ocjena(skup, ispravci):
    """{W: {whisper, parakeet, trece}, P: …, O: …} + popis W i P oznaka s ishodom."""
    z = {r: {"whisper": 0, "parakeet": 0, "trece": 0} for r in "WPO"}
    popis = []
    for k, c in skup["isjecci"].items():
        isp = {str(a): b for a, b in (ispravci.get(k) or {}).items()}
        tekst = {s["id"]: s["tekst"] for s in c["odsjecci"]}
        for x in c.get("oznake") or []:
            p = tekst.get(x["id"], "")
            q = isp.get(str(x["id"]), p)
            i = ishod(x, p, q)
            z[x["razred"]][i] += 1
            if x["razred"] != "O":
                popis.append({"isjecak": k, "id": x["id"], "razred": x["razred"], "w": x["w"], "d": x["d"],
                              "ishod": i, "tekst": q})
    return z, popis


def ocijeni(skup, ispravci_po_nazivu):
    rez = ti.ocijeni(skup, ispravci_po_nazivu)
    zbroj = {n: ti.zbroj(rez, n) for n in ["prije", *ispravci_po_nazivu]}
    ozn = {n: oznake_ocjena(skup, isp) for n, isp in ispravci_po_nazivu.items()}
    return rez, zbroj, ozn


def broj_oznaka(skup):
    z = {r: 0 for r in "WPO"}
    for c in skup["isjecci"].values():
        for x in c.get("oznake") or []:
            z[x["razred"]] += 1
    return z


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("skup")
    p.add_argument("whisper")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("zadatak")
    p.add_argument("skup")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--oznake", action="store_true")
    g.add_argument("--bez", action="store_true")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("ocijeni")
    p.add_argument("skup")
    p.add_argument("--ispravci", action="append", required=True)
    p.add_argument("--md")
    p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        s = pripremi(load(a.skup), load(a.whisper))
        ti.save(a.izlaz, s)
        print(f"{len(s['isjecci'])} isječaka, oznaka {broj_oznaka(s)} → {a.izlaz}")
        return 0
    if a.cmd == "zadatak":
        Path(a.izlaz).write_text(zadatak(load(a.skup), a.oznake), encoding="utf-8")
        print(f"→ {a.izlaz}")
        return 0
    skup = load(a.skup)
    isp = ti._ispravci_arg(a.ispravci)
    rez, zbroj, ozn = ocijeni(skup, isp)
    md, _ = ti.tablica(rez, list(isp), skup.get("snimka", ""))
    md += "\n\nOznake (razred W = whisper u referenci, Parakeet ne; P = obrnuto): " + json.dumps(broj_oznaka(skup))
    for n, (z, _p) in ozn.items():
        md += (f"\n- {n}: W uzeo whisper {z['W']['whisper']} / ostavio {z['W']['parakeet']} / treće {z['W']['trece']};"
               f" P uzeo whisper {z['P']['whisper']} / ostavio {z['P']['parakeet']} / treće {z['P']['trece']}")
    print(md)
    if a.md:
        Path(a.md).write_text(md + "\n", encoding="utf-8")
    if a.json:
        ti.save(a.json, {"snimka": skup.get("snimka"), "zbroj": zbroj, "oznake": {n: o[0] for n, o in ozn.items()},
                         "popis": {n: o[1] for n, o in ozn.items()}, "isjecci": rez})
    return 0


if __name__ == "__main__":
    sys.exit(main())
