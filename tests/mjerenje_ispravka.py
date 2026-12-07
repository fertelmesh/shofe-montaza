"""M11.1a: koliko pogrešnih riječi ostane u TITLU reela nakon Claudeova ispravka (SKILL.md korak 7).

SPEC modul 4: „na testnom reelu Marko ispravlja najviše 2 riječi". U titlu reela je `tekst` zadržanih odsječaka
iz edit.json (whisper turbo → plan.py), a prije rendera ga Claude ispravlja prema koraku 7 u SKILL.md („Fix
misheard words in `tekst` …"). Ovo mjeri oba stanja prema referenci (rečenice koje su stvarno izgovorene i
zadržane — FLEURS hr iz `pokusaji.yml`), bez whispera i bez Claudea u CI-ju:

  python tests/mjerenje_ispravka.py pripremi RAD [RAD ...] --izlaz skup.json
      RAD = mapa iz `mjerenje_pokusaja.py uvoz` + `plan` (projekt/edit.json, projekt/transcript.txt,
      referenca.json). U skup.json idu zadržani odsječci (što ide u titl), transcript.txt (što Claude vidi)
      i referenca. Reference Claude koji ispravlja NE smije vidjeti.
  python tests/mjerenje_ispravka.py zadatak skup.json --izlaz zadatak.md
      tekst za Claudea koji ispravlja: korak 7 iz SKILL.md doslovno + transcript.txt svakog reela, bez reference
  python tests/mjerenje_ispravka.py ocijeni skup.json [--ispravci NAZIV=ispravci.json ...] [--json DAT]
      ispravci.json = {reel: {id odsječka: ispravljeni tekst}} (samo promijenjeni). Tablica: pogrešnih riječi
      po reelu i po minuti prije / poslije, vrste pogrešaka, koje je promjene Claude napravio (popravio /
      pokvario / bez učinka) i greške oblika koje WER ne vidi („10 .000", „SAD -a", razmak prije točke).

Pogrešne riječi = Levenshtein na razini riječi (mala slova, bez interpunkcije — kao WER u ostalim mjerenjima):
toliko bi riječi Marko morao ispraviti, dodati ili maknuti. Granica: FLEURS čitači ponekad pročitaju drukčije
od teksta (to se broji kao pogreška, iako je titl vjeran govoru), pa je ovo gornja granica.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_transkripcije as mt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "shofe-montaza" / "SKILL.md"
CILJ = 2  # SPEC modul 4: najviše 2 ispravka po reelu

# greške oblika koje normalizirani WER ne vidi, a u titlu se vide
OBLIK = (
    ("razmak u broju", re.compile(r"\d \.\d|\d \,\d")),
    ("razmak pred nastavkom", re.compile(r"\w -\w")),
    ("razmak pred interpunkcijom", re.compile(r"\w [.,!?;:](?!\d)")),
    ("malo slovo iza točke", lambda t: _malo_iza_tocke(t)),
)


def _malo_iza_tocke(tekst):
    """„jedu. jedu", „kora. nakon" — kraj rečenice pa malo slovo. M11.1f: redni broj („1940. sklopili"),
    kratica („itd. osumničenih") i tri točke nisu pogreška."""
    from common import je_kraj_recenice
    tok = tekst.split()
    return sum(1 for a, b in zip(tok, tok[1:]) if je_kraj_recenice(a) and b[:1].isalpha() and b[:1].islower())


# --- priprema ---------------------------------------------------------------------------------------------

def _kept(edit):
    return [s for s in sorted(edit["odsjecci"], key=lambda s: s["od"]) if s.get("zadrzi", True)]


def pripremi_reel(rad):
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    edit = json.loads((rad / "projekt" / "edit.json").read_text(encoding="utf-8"))
    txt = (rad / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    rec = ref["recenice"]
    titl = _titl(rad / "projekt", edit)
    return {
        **({"titl": titl} if titl is not None else {}),
        "minuta": round(sum(r["e"] - r["s"] for r in rec) / 60, 2),
        "referenca": " ".join(r["t"] for r in rec),
        "odsjecci": [{"id": s["id"], "od": s["od"], "do": s["do"], "tekst": s["tekst"]} for s in _kept(edit)],
        "transcript_txt": txt,
        "izvor": ref.get("izvor"),
    }


def _titl(proj, edit):
    """M11.1f: tekst titla točno kako ga render složi (render.build_cuts + out_words: izrezani dijelovi, veliko
    slovo iza reza) — ne samo spojeni `tekst` odsječaka. None ako nema transcript.json."""
    t = proj / "transcript.json"
    if not t.exists():
        return None
    import render
    words = json.loads(t.read_text(encoding="utf-8")).get("words") or []
    if not words:
        return None
    cuts, kept, _ = render.build_cuts(words, edit, {}, 30, words[-1]["e"] + 1.0)
    return " ".join(w["t"] for w in render.out_words(words, kept, cuts, set()))


def pripremi(radovi):
    return {Path(r).name: pripremi_reel(r) for r in radovi}


def korak7(skill=None):
    """Upute za ispravak titla iz SKILL.md (redak „Fix misheard words …" i njegove podtočke, M11.1b) —
    doslovno, kao kod Marka. Vraća retke bez zajedničkog uvlačenja (podtočke ostaju uvučene)."""
    lines = (skill or SKILL).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if "Fix misheard words" in line:
            uvuceno = len(line) - len(line.lstrip())
            out = [line.strip()]
            for nxt in lines[i + 1:]:
                if not nxt.strip() or len(nxt) - len(nxt.lstrip()) <= uvuceno:
                    break
                out.append(nxt[uvuceno:].rstrip())
            return "\n".join(out)
    raise SystemExit("SKILL.md: nema koraka „Fix misheard words“")


def zadatak(skup):
    dijelovi = [
        "Ti si Claude u Shofeu (montaža reelova na hrvatskom). Whisper je transkribirao reel, plan.py je složio",
        "edit.json. Prije rendera radiš korak iz SKILL.md:",
        "",
        *("> " + l for l in korak7().splitlines()),
        "",
        "Redci s „X“ na početku su izbačeni (ponovljeni pokušaji) i NE idu u titl — njih ne ispravljaj.",
        "Vrati samo JSON: {\"<reel>\": {\"<id odsječka>\": \"<ispravljeni tekst>\"}} — samo odsječke koje mijenjaš.",
        "",
    ]
    for ime, r in skup.items():
        dijelovi += [f"## {ime}", "", "```", r["transcript_txt"].rstrip(), "```", ""]
    return "\n".join(dijelovi)


# --- ocjena -----------------------------------------------------------------------------------------------

def _tekst(r, ispravci=None):
    isp = {str(k): v for k, v in (ispravci or {}).items()}
    return " ".join(isp.get(str(s["id"]), s["tekst"]) for s in r["odsjecci"])


def vrste(ref, hyp):
    """Pogreške po vrsti iz poravnanja riječi (difflib): kvačice, spojeno/rastavljeno, broj, zamjena,
    ispušteno, višak. Zbroj ≈ Levenshtein (difflib nije uvijek najkraći put)."""
    r, h = mt.normaliziraj(ref), mt.normaliziraj(hyp)
    out = {"kvacice": 0, "spojeno_rastavljeno": 0, "broj": 0, "zamjena": 0, "ispusteno": 0, "visak": 0}
    primjeri = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ra, hb = r[a1:a2], h[b1:b2]
        if op == "delete":
            out["ispusteno"] += len(ra)
        elif op == "insert":
            out["visak"] += len(hb)
        elif "".join(ra) == "".join(hb):
            out["spojeno_rastavljeno"] += max(len(ra), len(hb))
        else:
            for x, y in zip(ra, hb):
                if any(c.isdigit() for c in x + y):
                    out["broj"] += 1
                elif x.translate(mt._KVACICE) == y.translate(mt._KVACICE):
                    out["kvacice"] += 1
                else:
                    out["zamjena"] += 1
            out["ispusteno"] += max(0, len(ra) - len(hb))
            out["visak"] += max(0, len(hb) - len(ra))
        primjeri.append(f"{' '.join(ra) or '∅'} → {' '.join(hb) or '∅'}")
    return out, primjeri


def oblik(tekst):
    return {ime: rx(tekst) if callable(rx) else len(rx.findall(tekst)) for ime, rx in OBLIK}


def promjene(r, ispravci):
    """Svaka Claudeova promjena odsječka: koliko pogrešaka reela promijeni sama (−2 = popravila dvije)."""
    ref = mt.normaliziraj(r["referenca"])
    prije = mt.udaljenost(ref, mt.normaliziraj(_tekst(r)))
    out = []
    for s in r["odsjecci"]:
        novo = {str(k): v for k, v in (ispravci or {}).items()}.get(str(s["id"]))
        if novo is None or novo == s["tekst"]:
            continue
        d = mt.udaljenost(ref, mt.normaliziraj(_tekst(r, {s["id"]: novo}))) - prije
        out.append({"id": s["id"], "iz": s["tekst"], "u": novo, "pogresaka": d})
    return _spoji_susjedne(r, out, ref, prije)


def _spoji_susjedne(r, out, ref, prije):
    """M11.1b: promjena preko granice odsječaka („magnitude 6" + „,5." → „magnitude" + „6,5.") pojedinačno
    izgleda kao dvije pokvarene, a zajedno ne mijenja ništa. Uzastopne promijenjene odsječke ocijeni zajedno
    kad je njihov zajednički učinak bolji od zbroja pojedinačnih (tada su jedna promjena)."""
    redoslijed = {str(s["id"]): i for i, s in enumerate(r["odsjecci"])}
    skupine = []
    for p in out:
        if skupine and redoslijed[str(p["id"])] == redoslijed[str(skupine[-1][-1]["id"])] + 1:
            skupine[-1].append(p)
        else:
            skupine.append([p])
    rez = []
    for sk in skupine:
        if len(sk) > 1:
            d = mt.udaljenost(ref, mt.normaliziraj(_tekst(r, {p["id"]: p["u"] for p in sk}))) - prije
            if d < sum(p["pogresaka"] for p in sk):
                rez.append({"id": "+".join(str(p["id"]) for p in sk), "iz": " | ".join(p["iz"] for p in sk),
                            "u": " | ".join(p["u"] for p in sk), "pogresaka": d})
                continue
        rez.extend(sk)
    return rez


def ocijeni_reel(r, ispravci=None):
    ref = mt.normaliziraj(r["referenca"])
    tekst = _tekst(r, ispravci)
    n = mt.udaljenost(ref, mt.normaliziraj(tekst))
    v, primjeri = vrste(r["referenca"], tekst)
    # oblik prije Claudea: titl kako ga render složi (M11.1f), ako je spremljen u skupu
    izgled = r["titl"] if ispravci is None and r.get("titl") else tekst
    return {"pogresaka": n, "rijeci": len(ref), "wer": round(n / max(1, len(ref)), 4),
            "u_minuti": round(n / max(1e-6, r["minuta"]), 1), "vrste": v, "oblik": oblik(izgled),
            "primjeri": primjeri}


def ocijeni(skup, ispravci_po_nazivu):
    rez = {}
    for ime, r in skup.items():
        o = {"minuta": r["minuta"], "prije": ocijeni_reel(r)}
        for naziv, isp in ispravci_po_nazivu.items():
            o[naziv] = ocijeni_reel(r, isp.get(ime))
            o[naziv]["promjene"] = promjene(r, isp.get(ime))
        rez[ime] = o
    return rez


def _zbroj(rez, stanje, polje):
    return sum(o[stanje][polje] for o in rez.values() if stanje in o)


def tablica(rez, nazivi):
    stanja = ["prije", *nazivi]
    red = ["## Titl reela prije i nakon Claudeova ispravka (M11; SPEC modul 4: ≤ 2 ispravka po reelu)", ""]
    zag = "| reel | min | riječi | " + " | ".join(f"pogrešaka {s}" for s in stanja) + " |"
    red += [zag, "|" + "---|" * (3 + len(stanja))]
    for ime, o in rez.items():
        red.append(f"| {ime} | {o['minuta']:.1f} | {o['prije']['rijeci']} | "
                   + " | ".join(f"{o[s]['pogresaka']} ({o[s]['wer']:.0%}, {o[s]['u_minuti']}/min)" for s in stanja)
                   + " |")
    minuta = sum(o["minuta"] for o in rez.values())
    rijeci = _zbroj(rez, "prije", "rijeci")
    red.append(f"| **ukupno** | {minuta:.1f} | {rijeci} | "
               + " | ".join(f"{_zbroj(rez, s, 'pogresaka')} ({_zbroj(rez, s, 'pogresaka') / max(1, rijeci):.0%}, "
                            f"{_zbroj(rez, s, 'pogresaka') / max(1e-6, minuta):.1f}/min)" for s in stanja) + " |")
    red += ["", f"Cilj: ≤ {CILJ} pogrešne riječi po reelu.", "", "### Vrste pogrešaka", ""]
    kljucevi = list(next(iter(rez.values()))["prije"]["vrste"])
    red += ["| vrsta | " + " | ".join(stanja) + " |", "|" + "---|" * (1 + len(stanja))]
    for k in kljucevi:
        red.append(f"| {k} | " + " | ".join(str(sum(o[s]["vrste"][k] for o in rez.values())) for s in stanja) + " |")
    for ime, _ in OBLIK:
        red.append(f"| oblik: {ime} (WER ne broji) | "
                   + " | ".join(str(sum(o[s]["oblik"][ime] for o in rez.values())) for s in stanja) + " |")
    for naziv in nazivi:
        pr = [p for o in rez.values() for p in o[naziv]["promjene"]]
        bolje = [p for p in pr if p["pogresaka"] < 0]
        gore = [p for p in pr if p["pogresaka"] > 0]
        red += ["", f"### Promjene: {naziv}", "",
                f"Promijenjeno odsječaka {len(pr)}: popravljeno {len(bolje)} ({-sum(p['pogresaka'] for p in bolje)} "
                f"riječi), pokvareno {len(gore)} (+{sum(p['pogresaka'] for p in gore)}), bez učinka na WER "
                f"{len(pr) - len(bolje) - len(gore)}.", ""]
        for p in gore:
            red.append(f"- pokvareno #{p['id']} (+{p['pogresaka']}): „{p['iz']}“ → „{p['u']}“")
    red += ["", "### Preostale pogreške (zadnje stanje)", ""]
    zadnje = stanja[-1]
    for ime, o in rez.items():
        red.append(f"- {ime}: " + "; ".join(o[zadnje]["primjeri"]))
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("rad", nargs="+")
    p.add_argument("--izlaz", required=True)
    z = sub.add_parser("zadatak")
    z.add_argument("skup")
    z.add_argument("--izlaz", required=True)
    o = sub.add_parser("ocijeni")
    o.add_argument("skup")
    o.add_argument("--ispravci", action="append", default=[], help="NAZIV=ispravci.json")
    o.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        Path(a.izlaz).write_text(json.dumps(pripremi(a.rad), ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "zadatak":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        Path(a.izlaz).write_text(zadatak(skup), encoding="utf-8")
    else:
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        isp = {}
        for x in a.ispravci:
            naziv, _, put = x.partition("=")
            isp[naziv] = json.loads(Path(put).read_text(encoding="utf-8"))
        rez = ocijeni(skup, isp)
        print(tablica(rez, list(isp)))
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
