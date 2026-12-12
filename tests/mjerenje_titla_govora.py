"""M17.3a: titl SPONTANOG govora — koliko pogrešaka whisper ostavi u titlu reela i pokazuje li ih whisperova
sigurnost riječi (`p` u transcript.json).

M11.1 je titl mjerio na čitanom govoru (FLEURS, `mjerenje_ispravka.py`): nakon Opusa 1,6–1,9 pogrešaka u minuti.
Marko govori spontano (reelovi, podcast u autu), a to je teže. Ovdje isti titl i ista ocjena, ali na govorima
zastupnika u Hrvatskom saboru (ParlaSpeech-HR 2.0, `make_sabor.py`), iz paketa koji `poluglasovi.yml` ionako
napravi (pravi transcribe.py + plan.py, način `reel`: svaki govor svoj projekt). Od M17.3a paket nosi i tekst
govora (`referenca`) i transcript.txt — zvuk ne treba, sve radi lokalno.

  python tests/mjerenje_titla_govora.py pripremi RAD --izlaz skup.json
      RAD = `mjerenje_poluglasova.py uvoz LOG RAD` (paket posla „montaza (reel, …)”). skup.json je isti oblik
      kao `mjerenje_ispravka.py pripremi` (titl, referenca, odsječci, transcript.txt) + `rijeci` (riječi
      zadržanih odsječaka sa sigurnošću p) → `mjerenje_ispravka.py zadatak / drugo / ocijeni` rade bez promjene.
      --drugi DUGO = RAD paketa „montaza (dugo, mali)” iste snimke: Parakeet kao „drugi čitač” (M11.1d) — pogreška
      koju Parakeet čuje jednako kao whisper vjerojatno je do zapisnika (nije doslovan), ne do titla.
      --slusatelj (uz --drugi, M17.3b): transcript.txt kakav bi bio s drugim slušateljem u proizvodu —
      Parakeetove riječi u vremenu reela (`pomak` iz projekti.json) → `slusatelj.neslaganja` → oznaka
      `[Parakeet: „…” → „…”]` na retku odsječka; `rijeci` dobiju `"drugi": true` (kalibracija te oznake).
  python tests/mjerenje_titla_govora.py sigurnost skup.json [--md DAT] [--json DAT]
      kalibracija: za svaki prag p koliko riječi bi bilo označeno (u minuti), koliko označenih je stvarno
      pogrešno (preciznost) i koliko pogrešaka ima označenu riječ (odziv). Pogreška = blok poravnanja titl ↔
      referenca koji se razlikuje i nakon `jednakovrijedno` (13 = trinaest …); ispuštena riječ je „uhvaćena”
      ako je označena riječ odmah uz nju.

Granica: tekst ParlaSpeecha je službeni zapisnik Sabora, poravnat sa zvukom i filtriran po slaganju s ASR-om
(ParlaSpeech zadrži samo snimke gdje se zapisnik i govor dobro slažu), ali zapisnik ponekad „ispegla” govor
(izostavi ponovljenu riječ, „ovaj”, ispravi padež). Takva razlika se broji kao pogreška, iako je titl vjeran
govoru — gornja granica, kao FLEURS čitač u M11.1.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_transkripcije as mt  # noqa: E402

PRAGOVI = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


# --- priprema ---------------------------------------------------------------------------------------------

def _u_odsjecku(w, s):
    m = (w["s"] + w["e"]) / 2
    return s["od"] <= m < s["do"] or (m == s["do"])


def rijeci_odsjecaka(words, kept):
    """[{w, p, seg}] riječi zadržanih odsječaka, redom (riječ ide odsječku u kojem joj je sredina)."""
    out = []
    for s in kept:
        for i, w in enumerate(words):
            if _u_odsjecku(w, s):
                out.append({"w": w["w"], "p": w.get("p", 1.0), "seg": s["id"], "i": i})
    return out


def drugi_motor(ref, k, drugi_words):
    """„Drugi čitač” iste rečenice = DRUGI MOTOR na istom zvuku (Parakeet iz paketa načina `dugo`, vremena
    cijele snimke): za svaku referentnu rečenicu govora k riječi Parakeeta u njenom vremenu → oblik
    `druga_citanja` iz M11.1d, pa `mjerenje_ispravka.citac` razvrsta svaku pogrešku: „drugi isto” = Parakeet je
    čuo isto što whisper (vjerojatno zapisnik nije doslovan — „kad” / „kada”, „ovaj”), „drugi kao tekst” =
    samo whisper je krivo čuo."""
    sn = ref.get("snimke") or []
    out = []
    rec = [r for r in ref.get("recenice") or [] if r.get("govor") == k]
    for i, r in enumerate(rec):
        if "prva_snimka" not in r:
            continue
        a, b = sn[r["prva_snimka"]]["s"] - 0.15, sn[r["zadnja_snimka"]]["e"] + 0.15
        t = " ".join(w["w"] for w in drugi_words if a <= (w["s"] + w["e"]) / 2 < b)
        out.append({"recenica": i, "tekst": t, "udio": 1.0})
    return out


def drugi_u_reelu(drugi_words, pomak, trajanje):
    """Parakeetove riječi cijele snimke (paket `dugo`) → riječi reela (sredina u reelu, vrijeme od početka reela)
    — kao da je drugi slušatelj u transcribe.py prepoznao samo zvuk reela."""
    out = []
    for w in drugi_words:
        m = (w["s"] + w["e"]) / 2
        if pomak <= m < pomak + trajanje:
            out.append(dict(w, s=round(w["s"] - pomak, 3), e=round(w["e"] - pomak, 3)))
    return out


def s_oznakama(txt, edit, words, drugi):
    """transcript.txt + oznake drugog slušatelja (slusatelj.oznaka na kraju retka svakog odsječka, kao plan.py)
    → (novi tekst, skup indeksa označenih whisperovih riječi)."""
    import slusatelj
    segs = sorted(edit["odsjecci"], key=lambda s: s["od"])
    groups = [[i for i, w in enumerate(words) if _u_odsjecku(w, s)] for s in segs]
    nes = slusatelj.neslaganja(words, drugi)
    po = slusatelj.po_odsjeccima(nes, groups)
    po_id = {segs[n]["id"]: v for n, v in po.items()}
    out = []
    for line in txt.splitlines():
        m = re.match(r"^.{3}#(\d+)\s", line)
        if m and int(m.group(1)) in po_id:
            line += slusatelj.oznaka(po_id[int(m.group(1))])
        out.append(line)
    return "\n".join(out) + ("\n" if txt.endswith("\n") else ""), {i for x in nes for i in x["i"]}


def pripremi_reel(proj, ref, k, drugi_words=None, slusatelj=None):
    """Jedan reel = govor k iz referenca.json (`mjerenje_poluglasova.dijelovi`, način `reel`)."""
    proj = Path(proj)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    g = ref["govori"][k]
    snimke = [s for s in ref.get("snimke") or [] if s.get("govor") == k]
    rec = [r["t"] for r in ref.get("recenice") or [] if r.get("govor") == k] or [g["tekst"]]
    sek = sum(s["e"] - s["s"] for s in snimke) or (g["e"] - g["s"])
    kept = mi._kept(edit)
    txt = proj / "transcript.txt"
    titl = mi._titl(proj, edit)
    tekst = txt.read_text(encoding="utf-8") if txt.exists() else ""
    rijeci = rijeci_odsjecaka(words, kept)
    if slusatelj is not None:       # (pomak, trajanje) reela
        tekst, oznaceno = s_oznakama(tekst, edit, words, drugi_u_reelu(drugi_words, *slusatelj))
        for r in rijeci:
            r["drugi"] = r["i"] in oznaceno
    return {
        **({"titl": titl} if titl is not None else {}),
        "minuta": round(sek / 60, 2),
        "referenca": g["tekst"],
        "recenice": rec,
        "govornik": g.get("govornik"),
        "odsjecci": [{"id": s["id"], "od": s["od"], "do": s["do"], "tekst": s["tekst"]} for s in kept],
        "rijeci": rijeci,
        "transcript_txt": tekst,
        "izvor": ref.get("izvor"),
        **({"druga_citanja": drugi_motor(ref, k, drugi_words)} if drugi_words else {}),
    }


def pripremi(rad, drugi=None, slusatelj=False):
    """RAD paketa načina `reel`; `drugi` = RAD paketa načina `dugo` (Parakeet na cijeloj snimci) ili None."""
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    meta = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    dw = None
    if drugi:
        dw = json.loads((Path(drugi) / "dugo" / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    out = {}
    for p in meta["projekti"]:
        ime = p["ime"]
        if not ime.startswith("reel"):
            raise SystemExit(f"{ime}: titl se mjeri na paketu načina `reel` (svaki govor svoj projekt)")
        sl = (p["pomak"], p["trajanje"]) if slusatelj and dw else None
        out[ime] = pripremi_reel(rad / ime / "projekt", ref, int(ime[4:]), dw, sl)
    return out


# --- kalibracija sigurnosti ---------------------------------------------------------------------------------

def _tokeni(rijeci):
    """Riječi s p → normalizirani tokeni [(token, p, indeks riječi)] („četiri-M” = dva tokena iste riječi)."""
    return [(t, w["p"], i) for i, w in enumerate(rijeci) for t in mt.normaliziraj(w["w"])]


def pogreske(referenca, rijeci):
    """Blokovi poravnanja koji se razlikuju i nakon jednakovrijednog zapisa → [{ref, hyp, rijeci: indeksi
    riječi titla u bloku (za ispušteno: susjedne), vrsta}]."""
    ht = _tokeni(rijeci)
    r, h = mt.normaliziraj(referenca), [t for t, _, _ in ht]
    out = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ra, hb = r[a1:a2], h[b1:b2]
        if mi.jednakovrijedno(" ".join(ra)) == mi.jednakovrijedno(" ".join(hb)):
            continue
        if b2 > b1:
            idx = sorted({ht[j][2] for j in range(b1, b2)})
        else:   # ispušteno: riječi titla s obje strane
            idx = sorted({ht[j][2] for j in (b1 - 1, b1) if 0 <= j < len(ht)})
        n = mt.udaljenost(mi.jednakovrijedno(" ".join(ra)), mi.jednakovrijedno(" ".join(hb)))
        out.append({"ref": " ".join(ra), "hyp": " ".join(hb), "rijeci": idx, "pogresaka": n,
                    "vrsta": "ispusteno" if not hb else "visak" if not ra else "zamjena"})
    return out


def neslaganje_motora(r):
    """Indeksi riječi titla koje DRUGI MOTOR (Parakeet, `druga_citanja` reela spojena redom) nije čuo jednako —
    riječ whispera koja u poravnanju whisper ↔ Parakeet nije u „equal” bloku. Prazan skup bez drugog motora."""
    d = " ".join(x["tekst"] for x in sorted(r.get("druga_citanja") or [], key=lambda x: x["recenica"]))
    if not d:
        return None
    ht = _tokeni(r["rijeci"])
    dt = mt.normaliziraj(d)
    jednako = set()
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [t for t, _, _ in ht], dt, autojunk=False).get_opcodes():
        if op == "equal":
            jednako.update(range(a1, a2))
    return {ht[j][2] for j in range(len(ht))} - {ht[j][2] for j in jednako}


def kalibracija(skup, pragovi=PRAGOVI):
    """Po pragu: označeno riječi (i u minuti), preciznost (označene riječi u pogrešci), odziv (pogreške —
    ponderirane brojem pogrešnih riječi — s barem jednom označenom riječi)."""
    minuta = sum(r["minuta"] for r in skup.values())
    rijeci, blokovi = 0, []
    pogresne = set()
    sve_p = []
    for ime, r in skup.items():
        rw = r["rijeci"]
        rijeci += len(rw)
        bl = pogreske(r["referenca"], rw)
        for b in bl:
            blokovi.append((ime, b))
            if b["vrsta"] != "ispusteno":
                pogresne.update((ime, i) for i in b["rijeci"])
        sve_p += [(ime, i, w["p"]) for i, w in enumerate(rw)]
    ukupno = sum(b["pogresaka"] for _, b in blokovi)
    red = []
    for prag in pragovi:
        oz = {(ime, i) for ime, i, p in sve_p if p < prag}
        tocno = len(oz & pogresne)
        uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
        red.append({"prag": prag, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                    "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                    "preciznost": round(tocno / max(len(oz), 1), 3),
                    "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    # M17.3a: drugi motor kao oznaka (whisper ≠ Parakeet), sam i uz p < 0,5
    nes = {ime: neslaganje_motora(r) for ime, r in skup.items()}
    if all(v is not None for v in nes.values()):
        for naziv, prag in (("whisper ≠ Parakeet", None), ("whisper ≠ Parakeet ili p < 0,5", 0.5)):
            oz = {(ime, i) for ime, v in nes.items() for i in v}
            if prag is not None:
                oz |= {(ime, i) for ime, i, p in sve_p if p < prag}
            tocno = len(oz & pogresne)
            uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
            red.append({"prag": naziv, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                        "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                        "preciznost": round(tocno / max(len(oz), 1), 3),
                        "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    # M17.3b: oznaka drugog slušatelja kakvu proizvod upiše (slusatelj.neslaganja), sama i uz p < 0,5
    if all(any("drugi" in w for w in r["rijeci"]) or not r["rijeci"] for r in skup.values()) and \
            any("drugi" in w for r in skup.values() for w in r["rijeci"]):
        for naziv, prag in (("[Parakeet: …] (proizvod)", None), ("[Parakeet: …] ili p < 0,5", 0.5)):
            oz = {(ime, i) for ime, r in skup.items() for i, w in enumerate(r["rijeci"]) if w.get("drugi")}
            if prag is not None:
                oz |= {(ime, i) for ime, i, p in sve_p if p < prag}
            tocno = len(oz & pogresne)
            uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
            red.append({"prag": naziv, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                        "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                        "preciznost": round(tocno / max(len(oz), 1), 3),
                        "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    vrste = {}
    for _, b in blokovi:
        vrste[b["vrsta"]] = vrste.get(b["vrsta"], 0) + b["pogresaka"]
    # p pogrešnih i točnih riječi (razdioba)
    p_pog = sorted(p for ime, i, p in sve_p if (ime, i) in pogresne)
    p_toc = sorted(p for ime, i, p in sve_p if (ime, i) not in pogresne)
    return {"minuta": round(minuta, 2), "rijeci": rijeci, "pogresaka": ukupno,
            "u_minuti": round(ukupno / max(minuta, 1e-6), 2), "vrste": vrste, "pragovi": red,
            "medijan_p_pogresnih": p_pog[len(p_pog) // 2] if p_pog else None,
            "medijan_p_tocnih": p_toc[len(p_toc) // 2] if p_toc else None,
            "primjeri": [f"{ime}: „{b['ref'] or '∅'}” → „{b['hyp'] or '∅'}” (p "
                         f"{', '.join(f'{skup[ime]['rijeci'][i]['p']:.2f}' for i in b['rijeci']) or '–'})"
                         for ime, b in blokovi]}


def _broj(x):
    return x if isinstance(x, str) else f"{x:g}".replace(".", ",")


def tablica(k):
    red = [f"## Titl spontanog govora prije Claudea (M17.3a): {_broj(round(k['minuta'], 1))} min, {k['rijeci']} riječi", "",
           f"Pogrešnih riječi (bez jednakovrijednih zapisa): **{k['pogresaka']} = {_broj(k['u_minuti'])} u minuti**; "
           f"vrste: {', '.join(f'{v} {n}' for v, n in k['vrste'].items())}. Medijan p: pogrešne "
           f"{k['medijan_p_pogresnih']}, točne {k['medijan_p_tocnih']}.", "",
           "| prag p < | označeno riječi | u minuti | udio riječi | preciznost | odziv pogrešaka |",
           "|---|---|---|---|---|---|"]
    for r in k["pragovi"]:
        red.append(f"| {_broj(r['prag'])} | {r['oznaceno']} | {_broj(r['u_minuti'])} | {_broj(round(100 * r['udio_rijeci'], 1))} % | "
                   f"{r['preciznost']:.0%} | {r['odziv']:.0%} |".replace("%", " %"))
    return "\n".join(red) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("rad")
    p.add_argument("--izlaz", required=True)
    p.add_argument("--drugi", help="RAD paketa načina dugo (Parakeet) — drugi motor kao „drugi čitač”")
    p.add_argument("--slusatelj", action="store_true",
                   help="uz --drugi: transcript.txt s oznakama drugog slušatelja (M17.3b, slusatelj.py)")
    s = sub.add_parser("sigurnost")
    s.add_argument("skup")
    s.add_argument("--md")
    s.add_argument("--json")
    s.add_argument("--primjeri", type=int, default=0)
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        skup = pripremi(a.rad, a.drugi, a.slusatelj)
        Path(a.izlaz).write_text(json.dumps(skup, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(skup)} reelova, {sum(r['minuta'] for r in skup.values()):.1f} min → {a.izlaz}")
        return
    skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
    k = kalibracija(skup)
    md = tablica(k)
    print(md)
    for x in k["primjeri"][:a.primjeri]:
        print(" ", x)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
