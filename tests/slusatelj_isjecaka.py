"""M24.1: vrijedi li drugi slušatelj (whisper) na rasponima isječaka iz epizode — mjerenje BEZ Claudea.

Epizoda (≥ 5 min) ide samo Parakeetom (`transcribe.odaberi_motor`, `slusatelj.treba` → „duga”), pa Claude u koraku 7
kod isječka nema oznaku drugog motora koju reel ima (M20.2b). Prije nego što proizvod dobije whisper na rasponima
odabranih isječaka (M24.2), ovdje se mjeri koliko bi to vrijedilo: za svaku riječ reference u isječku je li je
točno čuo Parakeet (transkript epizode), whisper (isti raspon ±1 s, kao reel: pravi transcribe.py --motor whisper,
bez drugog slušatelja) ili oba / nijedan.

  * samo_whisper  — Parakeet krivo, whisper točno: što bi oznaka `[whisper: …]` dala Claudeu (gornja granica dobiti)
  * samo_parakeet — Parakeet točno, whisper krivo: gdje bi oznaka mogla zavesti (rizik)
  * oba_isto      — oba krivo isto (ili nema riječi): drugi slušatelj ne pomaže; na Saboru je to većinom zapisnik
                    koji nije doslovan („kada” / „kad”, ispušten „ovaj”)
  * oba_razlicito — oba krivo, različito
Na Saboru (zapisnik nije doslovan) su samo_whisper i samo_parakeet ipak pouzdani: tamo se motor slaže sa zapisnikom
— dva neovisna izvora. FLEURS (čitano, doslovno) daje apsolutne brojeve.

Riječi se uspoređuju jednakovrijedno (`mjerenje_ispravka.jednakovrijedno`: „dvjesto” = „200”, „kada” = „kad” …).
Riječ transkripta pripada isječku po sredini (u [od, do], ne u `izrezi`); s rubova se odbace riječi prije prvog i
iza zadnjeg poklapanja s referencom (vremena whispera i Parakeeta se na rubu razlikuju za desetinku), a riječ
reference koju nitko ne čuje i dalje se broji kao kriva.

  python tests/slusatelj_isjecaka.py referenca-fleurs GOVOR
      FLEURS razgovor (make_fleurs_razgovor.py) → referenca s `govor` / `govori` kao make_sabor (nizovi istog glasa)
  python tests/slusatelj_isjecaka.py skup RAD --izlaz skup.json
      isječci isjecci.py predlozi (svi, redom) iz RAD (mjerenje_isjecaka.py mjeri) → skup kao titl_isjecaka.pripremi
  python tests/slusatelj_isjecaka.py provjeri-zvuk GOVOR PAKET
      snimka koju je CI upravo složio = snimka paketa (ista vremena govora i rečenica)
  python tests/slusatelj_isjecaka.py whisper SKUP GOVOR --izlaz whisper.json [--rub 1.0]
      pravi transcribe.py --motor whisper (SHOFE_DRUGI_SLUSATELJ=0) na svakom rasponu ±rub; riječi u vremenu epizode
  python tests/slusatelj_isjecaka.py whisper SKUP GOVOR --izlaz w.json --proizvod
      M24.2: isti rasponi kroz transcribe.whisper_rasponi (model jednom, put `isjecci.py slusaj`)
  python tests/slusatelj_isjecaka.py usporedi SKUP WHISPER_A WHISPER_B     isti tekst? oznake po razredu
  python tests/slusatelj_isjecaka.py mjeri SKUP WHISPER [--md DAT] [--json DAT]
  python tests/slusatelj_isjecaka.py izvoz SKUP WHISPER --izlaz paket.json.gz      (u log CI-ja kao base64)
  python tests/slusatelj_isjecaka.py uvoz LOG_ILI_PAKET --mapa MAPA                → MAPA/<ime>_skup.json, _whisper.json
"""
import argparse
import base64
import difflib
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_ispravka as mi  # noqa: E402

RUB_S = 1.0          # whisper sluša raspon isječka ± toliko (riječ na rubu treba kontekst)
PRAG = 1.0           # M24.1: točnih samo kod whispera manje od ~1 po isječku → M24 se zatvara
POCETAK, KRAJ = "=== SLUSATELJ POCETAK ===", "=== SLUSATELJ KRAJ ==="


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# --- FLEURS epizoda kao snimka s govorima ---------------------------------------------------------------------

def referenca_fleurs(ref):
    """FLEURS razgovor ({recenice: [{t, s, e, govornik}]}) → isti oblik kao make_sabor / make_govori: svaka rečenica
    dobije `govor` (redni broj niza istog glasa), a `govori` = [{id, govornik, s, e, tekst}]. Isječci i referenca
    isječka (mjerenje_isjecaka, sudac_isjecaka) tada rade bez promjene."""
    ref = dict(ref)
    rec = [dict(r) for r in ref.get("recenice") or []]
    govori, prosli = [], object()
    for r in rec:
        g = r.get("govornik")
        if g != prosli:
            govori.append({"id": len(govori), "govornik": g, "s": r["s"], "e": r["e"], "tekst": []})
            prosli = g
        govori[-1]["e"] = r["e"]
        govori[-1]["tekst"].append(str(r["t"]))
        r["govor"] = govori[-1]["id"]
    for g in govori:
        g["tekst"] = " ".join(g["tekst"])
    ref["recenice"], ref["govori"] = rec, govori
    return ref


def ocjene_iz_prijedloga(isjecci_json, ime="isjecci_py"):
    """Prijedlozi isjecci.py (bez Claudea) kao „ocjene” za titl_isjecaka.izaberi: svi, s ocjenom 10, redom."""
    zivi = [c for c in isjecci_json.get("isjecci") or [] if c.get("vrsta") != "pjesma"]
    return {"ime": ime, "isjecci": [dict(c, ocjena=10, status="prijedlog") for c in zivi]}


def skup_iz_rada(rad):
    """RAD (mjerenje_isjecaka.py mjeri: referenca.json + projekt/transcript.json, analiza.json, isjecci.json) →
    skup kao titl_isjecaka.pripremi, isječci = svi prijedlozi isjecci.py."""
    import mjerenje_isjecaka as mis
    import titl_isjecaka as ti
    rad = Path(rad)
    oc = ocjene_iz_prijedloga(load(rad / "projekt" / "isjecci.json"))
    with tempfile.TemporaryDirectory() as tmp:
        paket = Path(tmp) / "paket.json.gz"
        mis.izvoz([rad], paket)
        return ti.pripremi(paket, [oc], ukus=0)


def provjeri_zvuk(govor, paket):
    """Ista snimka kao u paketu: vremena govora i rečenica u referenci do 1 ms. → (ok, poruka)."""
    ref = load(Path(govor) / "referenca.json")
    p = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    (ime, d), = p.items()
    pr = d["referenca"]
    kljuc = "govori" if ref.get("govori") else "recenice"   # Sabor: vremena su po govorima, FLEURS po rečenicama

    def vremena(r):
        return [(float(x["s"]), float(x["e"])) for x in r.get(kljuc) or [] if "s" in x and "e" in x]
    a, b = vremena(ref), vremena(pr)
    ok = bool(a) and len(a) == len(b) and all(abs(x[0] - y[0]) <= 1e-3 and abs(x[1] - y[1]) <= 1e-3
                                              for x, y in zip(a, b))
    ok = ok and len(ref.get("recenice") or []) == len(pr.get("recenice") or [])
    ok = ok and abs(float(ref["trajanje"]) - float(pr["trajanje"])) <= 1e-2
    return ok, f"{ime}: {len(a)} / {len(b)} {kljuc}, trajanje {ref['trajanje']} / {pr['trajanje']} s"


# --- whisper na rasponima isječaka --------------------------------------------------------------------------

def raspon(c, rub=RUB_S, trajanje=None):
    a = max(0.0, float(c["od"]) - rub)
    b = float(c["do"]) + rub
    if trajanje is not None:
        b = min(b, float(trajanje))
    return round(a, 3), round(b, 3)


def _izrezi_wav(src, a, b, dst):
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src),
                    "-ac", "1", "-ar", "16000", str(dst)], check=True)


def whisper_isjecaka(skup, govor, rub=RUB_S, ispis=print):
    """Za svaki isječak: govor.wav [od − rub, do + rub] → projekt → transcribe.py --motor whisper (kao reel, bez
    drugog slušatelja). → {ime: {od, do, sekundi, words (vrijeme epizode), obrada}}."""
    import mjerenje_pokusaja as mp
    import mjerenje_transkripcije as mt
    govor = Path(govor)
    trajanje = load(govor / "referenca.json").get("trajanje") if (govor / "referenca.json").exists() else None
    out = {}
    stari = os.environ.get("SHOFE_DRUGI_SLUSATELJ")
    os.environ["SHOFE_DRUGI_SLUSATELJ"] = "0"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for ime, c in skup["isjecci"].items():
                a, b = raspon(c, rub, trajanje)
                g = Path(tmp) / ime / "govor"
                _izrezi_wav(govor / "govor.wav", a, b, g / "govor.wav")
                proj = mt.napravi_projekt(g, Path(tmp) / ime / "projekt")
                ispis(f"== {ime}: whisper {a:.1f}–{b:.1f} s ({b - a:.0f} s) ==", flush=True)
                t0 = time.perf_counter()
                mp.transkribiraj(proj, "whisper", ispis=ispis)
                sek = time.perf_counter() - t0
                tr = load(proj / "transcript.json")
                words = [{"w": w["w"], "s": round(w["s"] + a, 3), "e": round(w["e"] + a, 3),
                          **({"p": w["p"]} if "p" in w else {})} for w in tr.get("words") or []]
                ob = tr.get("obrada") or {}
                out[ime] = {"od": a, "do": b, "sekundi": round(sek, 1), "words": words,
                            "obrada": {k: ob.get(k) for k in ("motor", "model", "nacin", "govor_u_buci", "ciscenje",
                                                              "slusatelj") if k in ob}}
    finally:
        if stari is None:
            os.environ.pop("SHOFE_DRUGI_SLUSATELJ", None)
        else:
            os.environ["SHOFE_DRUGI_SLUSATELJ"] = stari
    return out


def whisper_proizvoda(skup, govor, rub=RUB_S, ispis=print):
    """M24.2: isti rasponi kroz proizvod (`transcribe.whisper_rasponi`, put `isjecci.py slusaj`: model učitan jednom
    za sve isječke) → isti oblik kao whisper_isjecaka."""
    import transcribe
    govor = Path(govor)
    trajanje = load(govor / "referenca.json").get("trajanje") if (govor / "referenca.json").exists() else None
    imena = list(skup["isjecci"])
    rasponi = [raspon(skup["isjecci"][i], rub, trajanje) for i in imena]
    t0 = time.perf_counter()
    rez = transcribe.whisper_rasponi(govor / "govor.wav", rasponi, ispis=ispis)
    ukupno = round(time.perf_counter() - t0, 1)
    out = {}
    for ime, z in zip(imena, rez):
        ispis(f"== {ime}: {z['od']:.1f}–{z['do']:.1f} s, {len(z['words'])} riječi za {z['sekundi']} s"
              + (f" (GREŠKA {z['greska']})" if z.get("greska") else ""), flush=True)
        out[ime] = {"od": z["od"], "do": z["do"], "sekundi": z["sekundi"], "words": z["words"],
                    "obrada": z.get("obrada") or {}, **({"greska": z["greska"]} if z.get("greska") else {})}
    ispis(f"Ukupno (s učitavanjem modela): {ukupno} s za {len(imena)} isječaka", flush=True)
    return out


def usporedi_whisper(skup, a, b):
    """Dva whisperova prolaza na istim rasponima (npr. transcribe.py po isječku / proizvod s modelom jednom) →
    {isječak: sličnost tokena}, i zbroj: isti isječci, prosjek, sekunde. Plus oznake proizvoda (slusatelj) po
    razredu kao test_slusatelj_isjecaka_m24_2 (W: whisper u referenci, Parakeet ne; P: obrnuto; O ostalo)."""
    import slusatelj as sl
    red = {}
    for ime in skup["isjecci"]:
        ta = _tokeni(a.get(ime, {}).get("words") or [])
        tb = _tokeni(b.get(ime, {}).get("words") or [])
        red[ime] = round(difflib.SequenceMatcher(None, ta, tb, autojunk=False).ratio(), 3)
    razredi = {}
    for ime_w, wh in (("a", a), ("b", b)):
        r = {"W": 0, "P": 0, "O": 0}
        for k, c in skup["isjecci"].items():
            if k not in wh:
                continue
            ref = " " + " ".join(mi.jednakovrijedno(c.get("referenca") or "")) + " "
            for x in sl.neslaganja_isjecka(c["words"], wh[k], float(c["od"]), float(c["do"])):
                d = " " + " ".join(mi.jednakovrijedno(x["d"])) + " "
                p = " " + " ".join(mi.jednakovrijedno(x["w"])) + " "
                r["W" if d in ref and p not in ref else "P" if p in ref and d not in ref else "O"] += 1
        razredi[ime_w] = r
    return {"isjecci": red, "isto": sum(v == 1.0 for v in red.values()), "n": len(red),
            "prosjek": round(sum(red.values()) / max(1, len(red)), 3),
            "sekundi_a": round(sum(x.get("sekundi") or 0 for x in a.values()), 1),
            "sekundi_b": round(sum(x.get("sekundi") or 0 for x in b.values()), 1), "oznake": razredi}


# --- usporedba ------------------------------------------------------------------------------------------------

def rijeci_u_isjecku(words, c):
    """Riječi kojima je sredina u [od, do] i nije u `izrezi`."""
    iz = [(float(x["od"]), float(x["do"])) for x in c.get("izrezi") or []]
    out = []
    for w in words:
        m = (w["s"] + w["e"]) / 2
        if c["od"] - 1e-6 <= m <= c["do"] + 1e-6 and not any(a <= m < b for a, b in iz):
            out.append(w)
    return out


def _tokeni(words):
    return mi.jednakovrijedno(" ".join(str(w["w"]) for w in words))


def _obrezi(ops, h):
    """Hipoteza bez riječi prije prvog i iza zadnjeg poklapanja s referencom (rub isječka)."""
    jed = [(j1, j2) for op, _, _, j1, j2 in ops if op == "equal"]
    if not jed:
        return h
    return h[jed[0][0]:jed[-1][1]]


def po_rijecima(ref, hyp):
    """(točno[k], što hipoteza kaže na mjestu riječi k (tuple), umetnutih riječi unutar isječka)."""
    ops = difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes()
    hyp = _obrezi(ops, hyp)
    ops = difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes()
    tocno = [False] * len(ref)
    kaze = [()] * len(ref)
    umetnuto = 0
    for op, i1, i2, j1, j2 in ops:
        if op == "equal":
            for d in range(i2 - i1):
                tocno[i1 + d] = True
                kaze[i1 + d] = (hyp[j1 + d],)
        elif op == "replace" and i2 - i1 == j2 - j1:
            for d in range(i2 - i1):
                kaze[i1 + d] = (hyp[j1 + d],)
        elif op == "replace":
            for k in range(i1, i2):
                kaze[k] = tuple(hyp[j1:j2])
            umetnuto += max(0, (j2 - j1) - (i2 - i1))
        elif op == "insert":
            umetnuto += j2 - j1
    return tocno, kaze, umetnuto


def usporedi_isjecak(c, w_words):
    """Jedan isječak: Parakeet (c["words"]) i whisper prema referenci, riječ po riječ."""
    ref = mi.jednakovrijedno(c["referenca"])
    p = _tokeni(rijeci_u_isjecku(c["words"], c))
    w = _tokeni(rijeci_u_isjecku(w_words, c))
    pt, pk, pu = po_rijecima(ref, p)
    wt, wk, wu = po_rijecima(ref, w)
    samo_w = [k for k in range(len(ref)) if wt[k] and not pt[k]]
    samo_p = [k for k in range(len(ref)) if pt[k] and not wt[k]]
    oba = [k for k in range(len(ref)) if not pt[k] and not wt[k]]
    isto = [k for k in oba if pk[k] == wk[k]]
    razl = [k for k in range(len(ref)) if pk[k] != wk[k]]

    def prim(ks):
        return [f"{ref[k]}: P „{' '.join(pk[k]) or '∅'}” / W „{' '.join(wk[k]) or '∅'}”" for k in ks]

    return {"rijeci": len(ref), "minuta": c.get("minuta"), "trajanje": c.get("trajanje"),
            "parakeet_krivo": len(ref) - sum(pt) + pu, "whisper_krivo": len(ref) - sum(wt) + wu,
            "parakeet_umetnuto": pu, "whisper_umetnuto": wu,
            "samo_whisper": len(samo_w), "samo_parakeet": len(samo_p),
            "oba_isto": len(isto), "oba_razlicito": len(oba) - len(isto), "razlika_motora": len(razl),
            "primjeri_whisper": prim(samo_w), "primjeri_parakeet": prim(samo_p)}


def mjeri(skup, whisper):
    rez = {}
    for ime, c in skup["isjecci"].items():
        x = whisper.get(ime)
        if x is None:
            continue
        r = usporedi_isjecak(c, x["words"])
        r["sekundi_whispera"] = x.get("sekundi")
        r["sekundi_zvuka"] = round(float(x["do"]) - float(x["od"]), 1)
        rez[ime] = r
    return rez


def zbroj(rez):
    n = max(len(rez), 1)
    minuta = sum(float(r.get("minuta") or 0) for r in rez.values())
    zbr = {k: sum(r[k] for r in rez.values()) for k in ("rijeci", "parakeet_krivo", "whisper_krivo", "samo_whisper",
                                                          "samo_parakeet", "oba_isto", "oba_razlicito",
                                                          "razlika_motora")}
    sek = [r["sekundi_whispera"] for r in rez.values() if r.get("sekundi_whispera") is not None]
    zv = sum(r["sekundi_zvuka"] for r in rez.values() if r.get("sekundi_whispera") is not None)
    zbr.update(isjecaka=len(rez), minuta=round(minuta, 2),
               samo_whisper_po_isjecku=round(zbr["samo_whisper"] / n, 2),
               samo_parakeet_po_isjecku=round(zbr["samo_parakeet"] / n, 2),
               neto_po_isjecku=round((zbr["samo_whisper"] - zbr["samo_parakeet"]) / n, 2),
               parakeet_po_isjecku=round(zbr["parakeet_krivo"] / n, 1),
               whisper_po_isjecku=round(zbr["whisper_krivo"] / n, 1),
               isjecaka_s_dobiti=sum(r["samo_whisper"] >= 1 for r in rez.values()),
               sekundi_whispera=round(sum(sek), 1),
               whisper_s_po_min=round(sum(sek) / max(zv / 60, 1e-6), 1) if sek else None,
               vrijedi=zbr["samo_whisper"] / n >= PRAG)
    return zbr


def tablica(rez, naslov=""):
    z = zbroj(rez)
    red = ["| isječak | s | riječi ref. | Parakeet krivo | whisper krivo | samo whisper ✓ | samo Parakeet ✓ "
           "| oba krivo isto | oba krivo različito | whisper s |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for ime, r in rez.items():
        red.append(f"| {ime} | {r.get('trajanje') or 0:.0f} | {r['rijeci']} | {r['parakeet_krivo']} | "
                   f"{r['whisper_krivo']} | {r['samo_whisper']} | {r['samo_parakeet']} | {r['oba_isto']} | "
                   f"{r['oba_razlicito']} | {r.get('sekundi_whispera') or '—'} |")
    red.append(f"| **zbroj** | {z['minuta'] * 60:.0f} | {z['rijeci']} | {z['parakeet_krivo']} | {z['whisper_krivo']} | "
               f"**{z['samo_whisper']}** | {z['samo_parakeet']} | {z['oba_isto']} | {z['oba_razlicito']} | "
               f"{z['sekundi_whispera']} |")
    out = ([f"### {naslov}", ""] if naslov else []) + red + [""]
    out.append(f"Po isječku: Parakeet krivo {z['parakeet_po_isjecku']:g}, whisper krivo {z['whisper_po_isjecku']:g}; "
               f"**točno samo kod whispera {z['samo_whisper_po_isjecku']:g}** (samo kod Parakeeta "
               f"{z['samo_parakeet_po_isjecku']:g}, neto {z['neto_po_isjecku']:+g}); isječaka s barem jednom: "
               f"{z['isjecaka_s_dobiti']} / {z['isjecaka']}. Whisper {z['whisper_s_po_min'] or '—'} s po minuti zvuka "
               f"(s učitavanjem modela). Prag {PRAG:g} po isječku → "
               + ("**drugi slušatelj na isječcima vrijedi (M24.2)**" if z["vrijedi"] else "**ne vrijedi (M24 se zatvara)**"))
    prim = [(ime, x) for ime, r in rez.items() for x in r["primjeri_whisper"][:4]]
    if prim:
        out += ["", "Točno samo kod whispera (primjeri):", ""] + [f"- {ime}: {x}" for ime, x in prim[:16]]
    prim = [(ime, x) for ime, r in rez.items() for x in r["primjeri_parakeet"][:3]]
    if prim:
        out += ["", "Točno samo kod Parakeeta (primjeri):", ""] + [f"- {ime}: {x}" for ime, x in prim[:10]]
    return "\n".join(out)


# --- prijenos kroz log CI-ja ----------------------------------------------------------------------------------

def izvoz(skup, whisper, izlaz):
    d = {"skup": skup, "whisper": whisper}
    Path(izlaz).write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode("utf-8"), 9))


def uvoz(izvor, mapa):
    """Log CI-ja (jedan ili više blokova base64 između oznaka) ili paket.json.gz → MAPA/<snimka>_skup.json i
    _whisper.json. → [imena]."""
    raw = Path(izvor).read_bytes()
    paketi = []
    if raw[:2] == b"\x1f\x8b":
        paketi.append(raw)
    else:
        txt = raw.decode("utf-8", errors="replace")
        for m in re.finditer(re.escape(POCETAK) + r"(.*?)" + re.escape(KRAJ), txt, re.S):
            # log ima i ispis naredbe (`echo "=== … ==="`, `base64 -w 0 …`) — paket je jedan dugi redak
            b64 = max(re.findall(r"[A-Za-z0-9+/=]{200,}", m.group(1)), key=len, default="")
            if b64:
                paketi.append(base64.b64decode(b64))
    imena = []
    for p in paketi:
        d = json.loads(gzip.decompress(p).decode("utf-8"))
        ime = d["skup"]["snimka"]
        save(Path(mapa) / f"{ime}_skup.json", d["skup"])
        save(Path(mapa) / f"{ime}_whisper.json", d["whisper"])
        imena.append(ime)
    return imena


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("referenca-fleurs")
    p.add_argument("govor")
    p = sub.add_parser("skup")
    p.add_argument("rad")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("provjeri-zvuk")
    p.add_argument("govor")
    p.add_argument("paket")
    p = sub.add_parser("whisper")
    p.add_argument("skup")
    p.add_argument("govor")
    p.add_argument("--izlaz", required=True)
    p.add_argument("--rub", type=float, default=RUB_S)
    p.add_argument("--proizvod", action="store_true",
                   help="M24.2: kroz transcribe.whisper_rasponi (model jednom, put isjecci.py slusaj)")
    p = sub.add_parser("usporedi")
    p.add_argument("skup")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("mjeri")
    p.add_argument("skup")
    p.add_argument("whisper")
    p.add_argument("--naslov", default="")
    p.add_argument("--md")
    p.add_argument("--json")
    p = sub.add_parser("izvoz")
    p.add_argument("skup")
    p.add_argument("whisper")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("uvoz")
    p.add_argument("izvor")
    p.add_argument("--mapa", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "referenca-fleurs":
        f = Path(a.govor) / "referenca.json"
        ref = referenca_fleurs(load(f))
        save(f, ref)
        print(f"{len(ref['recenice'])} rečenica, {len(ref['govori'])} govora (nizova istog glasa)")
    elif a.cmd == "skup":
        s = skup_iz_rada(a.rad)
        save(a.izlaz, s)
        print(f"{s['snimka']}: {len(s['isjecci'])} isječaka, {sum(c['minuta'] for c in s['isjecci'].values()):.1f} min")
    elif a.cmd == "provjeri-zvuk":
        ok, poruka = provjeri_zvuk(a.govor, a.paket)
        print(("ista snimka ✅ " if ok else "DRUGA snimka ❌ ") + poruka)
        return 0 if ok else 1
    elif a.cmd == "whisper":
        fn = whisper_proizvoda if a.proizvod else whisper_isjecaka
        save(a.izlaz, fn(load(a.skup), a.govor, a.rub))
    elif a.cmd == "usporedi":
        r = usporedi_whisper(load(a.skup), load(a.a), load(a.b))
        print(f"Isti tekst: {r['isto']} / {r['n']} isječaka, prosječna sličnost {r['prosjek']}; whisper "
              f"{r['sekundi_a']} s (a) / {r['sekundi_b']} s (b)")
        print(f"Oznake proizvoda (W / P / O): a {r['oznake']['a']}, b {r['oznake']['b']}")
        print(json.dumps(r["isjecci"], ensure_ascii=False))
    elif a.cmd == "mjeri":
        rez = mjeri(load(a.skup), load(a.whisper))
        md = tablica(rez, a.naslov)
        print(md)
        if a.md:
            Path(a.md).write_text(md + "\n", encoding="utf-8")
        if a.json:
            save(a.json, {"isjecci": rez, "zbroj": zbroj(rez)})
    elif a.cmd == "izvoz":
        izvoz(load(a.skup), load(a.whisper), a.izlaz)
    elif a.cmd == "uvoz":
        for ime in uvoz(a.izvor, a.mapa):
            print(f"{ime} → {a.mapa}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
