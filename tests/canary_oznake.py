"""M21.2c2a: oznaka `[Canary: „whisper” → „Canary”]` u koraku 7 na putu „govor u buci” — pomaže li Claudeu?

Canary-1B-v2 (izdanje canary-int8pc-v2, `canary.py`) na zvuku `mijes` skupa m21_1b3 čuje TOČNO trećinu riječi koje
ni whisper ni Parakeet ne čuju (M21.2a/b), uz WER 13 % (whisper 19,7, Parakeet 21,7). Kao Parakeet (M17.3b) ne
mijenja titl sam: transcript.txt dobije oznaku gdje Canary na istom zvuku čuje drukčije od whispera, a Claude u
koraku 7 odluči. Canary vraća samo tekst komada (zadržani odsječci spojeni do 30 s, `treci_auto.komadi_odsjecaka`),
pa se poravnava po tokenima s whisperovim riječima odsječaka tog komada (`neslaganja_teksta` = `slusatelj.neslaganja`
kao za Parakeet, samo bez vremena).

  python tests/canary_oznake.py oznake SKUP TRECI --izlaz skup_canary.json
      TRECI = `treci_auto.py mjeri --model canary-v2 --zvuk mijes` (s `komadi`); stari zapis bez komada = cijeli
      reel kao jedan komad. Redci zadržanih odsječaka u transcript.txt dobiju `   [Canary: …]` na kraju.
  python tests/canary_oznake.py korisnost SKUP_CANARY [--md DAT]
      svaka oznaka (Canary / Parakeet) zasebno primijenjena na titl prije Claudea: pogrešnih riječi manje
      (motor točan), više (šum) ili isto — i isto za mjesta gdje Canary i Parakeet čuju isto.
  python tests/canary_oznake.py zadatak SKUP_CANARY --izlaz zadatak.md
      korak 7 iz SKILL.md doslovno; dok proizvod oznaku ne piše (M21.2c2b), odlomak o oznaci Canaryja iz
      `KORAK7_CANARY` ide iza odlomka o Parakeetu (isti tekst ide u SKILL.md s proizvodom).
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_transkripcije as mt  # noqa: E402
import slusatelj  # noqa: E402

IME = "Canary"
_OZNAKA = re.compile(r"\[Canary: (.*?)\](?=\s*(?:\[|$))")
_PAR = re.compile(r"„(.*?)” → „(.*?)”")

# Odlomak koraka 7 (SKILL.md, iza odlomka o oznaci Parakeeta). Brojke: `korisnost` na skupu m21_1b3, izdanje v2.
KORAK7_CANARY = (
    "A segment marked `[Canary: „a” → „b”]` (M21.2c, only on the noisy-recording path — car noise — and only when "
    "the Canary model is downloaded: `doctor.py --preuzmi canary`) shows where a third recognizer, NVIDIA Canary, "
    "heard the kept audio differently from whisper: whisper wrote „a”, Canary heard „b”. In car noise Canary is the "
    "strongest of the three (about 1 word in 8 wrong; whisper and Parakeet about 1 in 5) and it often hears words "
    "that neither whisper nor Parakeet got right, so it is the best hint you have there: {CANARY_UDIO} of these "
    "spots make the subtitle better when you take Canary's words, and where Canary and Parakeet hear the same "
    "thing it is {OBA_UDIO}. Still decide each spot by the whole sentence — Canary also mishears (endings, short "
    "words, names, it may drop a repeated word); keep whisper's when it already fits and Canary's does not."
)


def rijeci_teksta(tekst):
    """Tekst bez vremena (Canary vrati samo tekst komada) → riječi za `slusatelj.neslaganja` ([{"w": …}])."""
    return [{"w": t} for t in str(tekst or "").split()]


def neslaganja_teksta(words, tekst, najvise=slusatelj.NAJVISE_RIJECI):
    """Kao `slusatelj.neslaganja` (Parakeet u plan.py), ali drugi motor dao je samo tekst istog zvuka —
    poravnanje je ionako po tokenima, vremena drugog motora `neslaganja` ne koristi."""
    return slusatelj.neslaganja(words, rijeci_teksta(tekst), najvise)


def _redovi_odsjecaka(r):
    """transcript.txt → {id odsječka: indeks retka} (samo zadržani — redci bez „X”)."""
    out = {}
    for i, line in enumerate(r.get("transcript_txt", "").splitlines()):
        m = mi._RED_TXT.match(line)
        if m and not m.group(1):
            out[int(m.group(2))] = i
    return out


def komadi_reela(r, treci_reel):
    """→ [(odsječci komada, tekst komada)]: odsječak pripada komadu u koji pada njegova sredina. Zapis bez
    `komadi` (M21.2b) = cijeli reel kao jedan komad."""
    ods = sorted(r["odsjecci"], key=lambda s: s["od"])
    komadi = treci_reel.get("komadi")
    if not komadi:
        return [(ods, treci_reel.get("tekst", ""))]
    out, uzeti = [], set()
    for k in komadi:
        sad = [s for s in ods if k["od"] <= (s["od"] + s["do"]) / 2 <= k["do"] and s["id"] not in uzeti]
        uzeti.update(s["id"] for s in sad)
        out.append((sad, k.get("tekst", "")))
    return out


def oznake_reela(r, treci_reel, najvise=slusatelj.NAJVISE_RIJECI):
    """→ {id odsječka: [{"i", "w", "d"}]} — neslaganja whisper ↔ Canary po komadu, blok ide odsječku svoje prve
    whisperove riječi (kao Parakeet u plan.py)."""
    out = {}
    for ods, tekst in komadi_reela(r, treci_reel):
        words, gdje = [], []
        for s in ods:
            for t in str(s["tekst"]).split():
                words.append({"w": t})
                gdje.append(s["id"])
        for x in neslaganja_teksta(words, tekst, najvise):
            out.setdefault(gdje[x["i"][0]], []).append(x)
    return out


def dodaj_oznake(skup, treci):
    """Skup (mjerenje_ispravka) + rezultat canary-v2 → novi skup: redci zadržanih odsječaka u transcript.txt
    dobiju `   [Canary: …]` na kraju; `canary` = {id: [[w, d], …]} za ocjenu."""
    novi = copy.deepcopy(skup)
    for ime, r in novi.items():
        tr = (treci.get("reelovi") or {}).get(ime)
        if tr is None:
            raise SystemExit(f"{ime}: nema u rezultatu Canaryja")
        oz = oznake_reela(r, tr)
        redci = r["transcript_txt"].splitlines()
        gdje = _redovi_odsjecaka(r)
        for sid, lista in oz.items():
            if sid in gdje:
                redci[gdje[sid]] = redci[gdje[sid]].rstrip() + slusatelj.oznaka(lista, IME)
        r["transcript_txt"] = "\n".join(redci) + "\n"
        r["canary"] = {str(k): [[x["w"], x["d"]] for x in v] for k, v in oz.items()}
        r["canary_izvor"] = {k: treci.get(k) for k in ("model", "opis", "zvuk") if treci.get(k)}
    return novi


def oznake_iz_txt(r, uzorak):
    out = {}
    for line in r.get("transcript_txt", "").splitlines():
        m, o = mi._RED_TXT.match(line), uzorak.search(line)
        if m and o and not m.group(1):          # samo zadržani odsječci (redci bez „X”)
            out[int(m.group(2))] = _PAR.findall(o.group(1))
    return out


def _zamijeni(tekst, w, d):
    """Prva pojava whisperovih riječi `w` u tekstu odsječka (po tokenima, interpunkcija se ignorira) → `d`."""
    toks = tekst.split()
    wt = slusatelj.tokeni(w)
    for a in range(len(toks)):
        acc, b = [], a
        while b < len(toks) and len(acc) < len(wt):
            acc += slusatelj.tokeni(toks[b])
            b += 1
        if acc == wt and wt:
            return " ".join(toks[:a] + [d] + toks[b:]), True
    return tekst, False


def _gresaka(r, isp):
    return mt.udaljenost(mi.jednakovrijedno(r["referenca"]), mi.jednakovrijedno(mi._tekst(r, isp)))


def korisnost(skup):
    """Svaka oznaka zasebno primijenjena na titl prije Claudea → {motor: {bolje, gore, isto, nije_nadjeno,
    rijeci_manje, rijeci_vise}}; motor „Canary = Parakeet” = Canaryjeve oznake čiji je par isti kao Parakeetov."""
    st = {k: {"oznaka": 0, "bolje": 0, "gore": 0, "isto": 0, "nije_nadjeno": 0, "rijeci_manje": 0,
              "rijeci_vise": 0, "primjeri_bolje": [], "primjeri_gore": []}
          for k in ("Canary", "Parakeet", "Canary = Parakeet", "Canary ≠ Parakeet")}
    minuta = sum(r["minuta"] for r in skup.values())
    for ime, r in skup.items():
        osnova = _gresaka(r, {})
        po = {s["id"]: s["tekst"] for s in r["odsjecci"]}
        pk = oznake_iz_txt(r, mi._OZNAKA_PK)
        cn = oznake_iz_txt(r, _OZNAKA)
        pk_parovi = {(sid, tuple(slusatelj.tokeni(w)), tuple(slusatelj.tokeni(d)))
                     for sid, l in pk.items() for w, d in l}
        for motor, oz in (("Canary", cn), ("Parakeet", pk)):
            for sid, lista in oz.items():
                for w, d in lista:
                    novi, ok = _zamijeni(po[sid], w, d)
                    kljuc = (sid, tuple(slusatelj.tokeni(w)), tuple(slusatelj.tokeni(d)))
                    skupine = [motor] + ([("Canary = Parakeet" if kljuc in pk_parovi else "Canary ≠ Parakeet")]
                                         if motor == "Canary" else [])
                    for k in skupine:
                        st[k]["oznaka"] += 1
                    if not ok:
                        for k in skupine:
                            st[k]["nije_nadjeno"] += 1
                        continue
                    n = _gresaka(r, {str(sid): novi}) - osnova
                    for k in skupine:
                        x = st[k]
                        if n < 0:
                            x["bolje"] += 1
                            x["rijeci_manje"] -= n
                            x["primjeri_bolje"].append(f"{ime} #{sid}: „{w}” → „{d}”")
                        elif n > 0:
                            x["gore"] += 1
                            x["rijeci_vise"] += n
                            x["primjeri_gore"].append(f"{ime} #{sid}: „{w}” → „{d}”")
                        else:
                            x["isto"] += 1
    for x in st.values():
        x["udio_bolje"] = round(x["bolje"] / max(1, x["oznaka"] - x["nije_nadjeno"]), 3)
        x["u_minuti"] = round(x["oznaka"] / max(minuta, 1e-6), 2)
        x["rijeci_manje_u_minuti"] = round(x["rijeci_manje"] / max(minuta, 1e-6), 2)
    return {"minuta": round(minuta, 2), "motori": st}


def tablica_korisnosti(k, primjera=8):
    red = [f"## Korisnost oznaka (M21.2c2a; titl prije Claudea, {k['minuta']} min, svaka oznaka zasebno)", "",
           "| oznake | broj (/ min) | bolje | gore | isto | udio bolje | riječi manje / više |",
           "|---|---|---|---|---|---|---|"]
    for ime, x in k["motori"].items():
        red.append(f"| {ime} | {x['oznaka']} ({x['u_minuti']}) | {x['bolje']} | {x['gore']} | {x['isto']} | "
                   f"**{100 * x['udio_bolje']:.0f} %** | {x['rijeci_manje']} / {x['rijeci_vise']} |")
    red.append("")
    for ime in ("Canary", "Canary = Parakeet"):
        x = k["motori"][ime]
        red.append(f"- {ime} bolje: " + "; ".join(x["primjeri_bolje"][:primjera]))
        red.append(f"- {ime} gore: " + "; ".join(x["primjeri_gore"][:primjera]))
    return "\n".join(red)


def upute(k=None):
    """Korak 7 iz SKILL.md + odlomak o Canaryju iza rečenice o Parakeetu (dok ga SKILL.md nema)."""
    tekst = mi.korak7()
    if "[Canary:" in tekst:
        return tekst
    k = k or {}
    c = (k.get("motori") or {}).get("Canary", {})
    o = (k.get("motori") or {}).get("Canary = Parakeet", {})
    odlomak = KORAK7_CANARY.format(CANARY_UDIO=_rijecima(c.get("udio_bolje")),
                                   OBA_UDIO=_rijecima(o.get("udio_bolje")))
    sidro = "keep whisper's when it already fits."
    if sidro not in tekst:
        raise SystemExit("SKILL.md: nema kraja odlomka o oznaci Parakeeta")
    return tekst.replace(sidro, sidro + " " + odlomak, 1)


def _rijecima(udio):
    """0,62 → „about 3 in 5”; bez broja → „most”."""
    if not udio:
        return "most"
    best = min(((n, d) for d in (2, 3, 4, 5, 10) for n in range(1, d)),
               key=lambda p: (round(abs(p[0] / p[1] - udio), 3), p[1]))
    return f"about {best[0]} in {best[1]}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("oznake")
    o.add_argument("skup")
    o.add_argument("treci")
    o.add_argument("--izlaz", required=True)
    k = sub.add_parser("korisnost")
    k.add_argument("skup")
    k.add_argument("--md")
    k.add_argument("--json")
    z = sub.add_parser("zadatak")
    z.add_argument("skup")
    z.add_argument("--izlaz", required=True)
    a = ap.parse_args(argv)
    skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
    if a.cmd == "oznake":
        treci = json.loads(Path(a.treci).read_text(encoding="utf-8"))
        novi = dodaj_oznake(skup, treci)
        Path(a.izlaz).write_text(json.dumps(novi, ensure_ascii=False, indent=1), encoding="utf-8")
        n = sum(len(v) for r in novi.values() for v in r["canary"].values())
        print(f"oznaka Canaryja: {n}")
    elif a.cmd == "korisnost":
        rez = korisnost(skup)
        md = tablica_korisnosti(rez)
        print(md)
        if a.md:
            Path(a.md).write_text(md + "\n", encoding="utf-8")
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        Path(a.izlaz).write_text(mi.zadatak(skup, upute(korisnost(skup))), encoding="utf-8")


if __name__ == "__main__":
    main()
