"""M23.3: titl isječaka iz epizode iz auta nakon Claudeova koraka 7 — koliko krivih riječi ostane u titlu
isječka koji bi Marko objavio (SPEC modul 4: „na testnom reelu ispravljaš najviše 2 riječi”; modul 7: svaki
isječak dobije titlove).

Isječci su oni koje su agenti M23.2 (paket M23.1: Sabor + buka auta DEMAND TCAR 10 dB) ocijenili ≥ 7 — to bi
Marku ponudili kao dobre. Isti trenutak kod dva agenta je jedan isječak (prvi ima prednost: njegove granice i
`izrezi`). Usporedba: ISTI trenuci na istoj snimci bez buke (paket M18.2) — granice se samo poravnaju na riječi
tog transkripta (vrijeme snimke je isto), izrezi su u sekundama snimke pa vrijede i tamo.

Put je proizvodni: transkript epizode (Parakeet, `--motor auto` za snimku ≥ 5 min; uz epizodu nema drugog
slušatelja — on je samo za reel < 5 min s whisperom) → plan.py (edit.json + transcript.txt s oznakama
`[nesigurno: …]`) → Claude ispravi `tekst` odsječaka po koraku 7 SKILL.md (doslovno) → titl isječka točno kako
ga render složi (`serija.edit_za_isjecak` + `render.build_cuts` / `out_words`: riječi izvan isječka i u
`izrezi` ne idu u titl, ispravljeni tekst se raspodijeli po riječima odsječka).

Referenca = tekst zapisnika u rasponu isječka (`sudac_isjecaka.raspon_reference`, ono što se stvarno čuje, bez
izrezanog). Pogrešne riječi = Levenshtein na riječima (mala slova, bez interpunkcije) i „jednakovrijedno”
(`mjerenje_ispravka.jednakovrijedno`: „dvije tisuće dva” = „2002”, „Republici Hrvatskoj” = „RH” …) — to Marko
ne bi ispravljao. Granica: zapisnik Sabora nije doslovan (M17.3c: ~3 / min „oba motora isto”), pa je ovo
gornja granica; zato se buka uspoređuje s tišinom na istim trenucima, ne samo s ciljem 2.

  python tests/titl_isjecaka.py pripremi PAKET OCJENE.json [OCJENE.json ...] --izlaz skup.json [--ukus 7]
      PAKET = paket_*.json.gz (`mjerenje_isjecaka.py izvoz`); OCJENE = `mjerenje_isjecaka.py spremi` agenata.
      skup.json nosi za svaki isječak riječi oko njega, njegove odsječke, retke transcript.txt i referencu —
      ocjena radi bez paketa.
  python tests/titl_isjecaka.py zadatak skup.json --izlaz ZADATAK.md
      tekst za Claudea koji ispravlja: korak 7 iz SKILL.md doslovno + retci transcript.txt svakog isječka, bez
      reference i bez riječi o buci (isti tekst za buku i tišinu)
  python tests/titl_isjecaka.py ocijeni skup.json [--ispravci NAZIV=ispravci.json ...] [--md DAT] [--json DAT]
      ispravci.json = {isječak: {id odsječka: ispravljeni tekst}} (samo promijenjeni). Po isječku krive riječi
      prije / nakon Claudea, ≤ 2 po isječku, u minuti, vrste i što je Claude popravio / pokvario.
  python tests/titl_isjecaka.py usporedi BUKA.json TIŠINA.json --par opus1=opus1 [--par …]
      (JSON iz `ocijeni --json`) krive riječi u buci nakon Claudea koje su ISTE i u tišini nakon Claudea (isti
      blok zapisnik → titl: zapisnik nije doslovan, ili ista pogreška i bez buke) i one samo u buci.
"""
import argparse
import gzip
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_isjecaka as mis  # noqa: E402
import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_transkripcije as mt  # noqa: E402
import sudac_isjecaka as sj  # noqa: E402

UKUS = 7                 # agentova ocjena od koje isječak ide Marku kao dobar
ISTI = 0.5               # preklop (udio kraćeg) od kojeg su dva isječka isti trenutak
RUB_S = 1.0              # riječi oko odsječaka isječka koje skup nosi (render treba riječ prije / poslije)
SNAP_S = 0.3             # granica isječka iz drugog transkripta: riječ čija je sredina do ovoliko izvan
CILJ = mi.CILJ           # SPEC modul 4: najviše 2 krive riječi
_RED = re.compile(r"^\s*(?:X\s+)?#(\d+)\s")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# --- izbor isječaka -----------------------------------------------------------------------------------------

def preklop(c, d):
    ov = max(0.0, min(c["do"], d["do"]) - max(c["od"], d["od"]))
    return ov / max(1e-6, min(c["do"] - c["od"], d["do"] - d["od"]))


def _broj(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def izaberi(ocjene, ukus=UKUS):
    """[ocjene.json (dict)] → isječci s ocjenom ≥ ukus, isti trenutak jednom (prvi agent ima prednost, unutar
    agenta njegov redoslijed), po vremenu, id A1, A2 …"""
    out = []
    for o in ocjene:
        zivi = [c for c in o.get("isjecci") or [] if c.get("status") != "odbacen" and c.get("vrsta") != "pjesma"]
        for c in sorted(zivi, key=mis._redoslijed):
            if not _broj(c.get("ocjena")) or c["ocjena"] < ukus:
                continue
            d = {"od": float(c["od"]), "do": float(c["do"])}
            if any(preklop(d, x) >= ISTI for x in out):
                continue
            out.append({**d, "izrezi": [{"od": float(r["od"]), "do": float(r["do"])} for r in c.get("izrezi") or []],
                        "izvor": f"{o.get('ime', '?')}:{c.get('id')}", "ocjena": c["ocjena"],
                        "naslov": c.get("naslov") or ""})
    out.sort(key=lambda c: c["od"])
    for k, c in enumerate(out, 1):
        c["id"] = f"A{k}"
    return out


def poravnaj_granice(c, words):
    """Granice isječka na riječi OVOG transkripta: prva riječ kojoj je sredina ≥ od − SNAP_S, zadnja ≤ do + SNAP_S
    (isti trenutak u tišini ima malo druga vremena riječi). → (a, b) ili (None, None)."""
    idx = [i for i, w in enumerate(words)
           if (w["s"] + w["e"]) / 2 >= c["od"] - SNAP_S and (w["s"] + w["e"]) / 2 <= c["do"] + SNAP_S]
    return (idx[0], idx[-1]) if idx else (None, None)


# --- skup ---------------------------------------------------------------------------------------------------

def _paket_u_projekt(paket, tmp):
    """Paket (jedna snimka) → projekt kakav Claude vidi (plan.py: edit.json + transcript.txt) i referenca."""
    radovi = mis.uvoz(paket, Path(tmp) / "rad")
    if len(radovi) != 1:
        raise SystemExit(f"{paket}: očekivana jedna snimka, ima {len(radovi)}")
    rad = radovi[0]
    proj = mis._projekt_agenta(rad, Path(tmp) / "projekt")
    return rad.name, proj, load(rad / "referenca.json")


def trajanje_s(c):
    """Sekunde isječka u videu (izrezi unutra skrate)."""
    izb = sum(max(0.0, min(float(r["do"]), c["do"]) - max(float(r["od"]), c["od"])) for r in c.get("izrezi") or [])
    return c["do"] - c["od"] - izb


def pripremi_isjecak(c, words, edit, txt, mapa, rr, postavke=None):
    a, b = poravnaj_granice(c, words)
    if a is None:
        raise SystemExit(f"{c['id']}: nema riječi između {c['od']} i {c['do']}")
    cc = dict(c, od=words[a]["s"], do=words[b]["e"])
    r = sj.raspon_reference(cc, words, mapa, rr)
    if r is None:
        raise SystemExit(f"{c['id']}: isječak se ne da poravnati s referencom")
    ra, rb, izb = r
    referenca = " ".join(rr[k].get("t") or rr[k]["w"] for k in range(ra, rb + 1) if k not in izb)
    govori = sorted({rr[k]["govor"] for k in range(ra, rb + 1) if k not in izb})
    segs = [s for s in sorted(edit["odsjecci"], key=lambda s: s["od"]) if s["do"] > cc["od"] and s["od"] < cc["do"]]
    lo_t = min(s["od"] for s in segs) - RUB_S
    hi_t = max(s["do"] for s in segs) + RUB_S
    idx = [i for i, w in enumerate(words) if w["e"] > lo_t and w["s"] < hi_t]
    lo, hi = idx[0], idx[-1]
    ids = {s["id"] for s in segs}
    retci = [l for l in txt.splitlines() if (m := _RED.match(l)) and int(m.group(1)) in ids]
    out = {**cc, "rijeci": [a - lo, b - lo], "trajanje": round(trajanje_s(cc), 2),
           "minuta": round(trajanje_s(cc) / 60, 3), "referenca": referenca, "govori": govori,
           "odsjecci": segs, "words": words[lo:hi + 1], "transcript_txt": "\n".join(retci)}
    out["titl"] = titl(out, None, postavke)
    return out


def pripremi(paket, ocjene, ukus=UKUS):
    """→ skup {snimka, shofe, isjecci: {A1: …}} za `zadatak` i `ocijeni`."""
    isj = izaberi([load(f) if not isinstance(f, dict) else f for f in ocjene], ukus)
    with tempfile.TemporaryDirectory() as tmp:
        ime, proj, ref = _paket_u_projekt(paket, tmp)
        words = load(proj / "transcript.json")["words"]
        edit = load(proj / "edit.json")
        txt = (proj / "transcript.txt").read_text(encoding="utf-8")
    rr = mis.ref_rijeci(ref)
    mapa = mis.poravnaj(words, rr)
    postavke = {k: v for k, v in edit.items() if k != "odsjecci"}
    skup = {"snimka": ime, "postavke": postavke, "buka": (ref.get("buka") or {}).get("snr_db"), "isjecci": {}}
    for c in isj:
        skup["isjecci"][c["id"]] = pripremi_isjecak(c, words, edit, txt, mapa, rr, postavke)
    return skup


# --- titl kako ga render složi ------------------------------------------------------------------------------

def titl(c, ispravci=None, postavke=None):
    """Tekst titla isječka nakon ispravaka (`{id: tekst}`), točno kao render: serija.edit_za_isjecak (sve izvan
    isječka i `izrezi` u rezove) → render.build_cuts / out_words."""
    import render
    import serija
    isp = {str(k): v for k, v in (ispravci or {}).items()}
    words = c["words"]
    base = dict(postavke or {"stil": "suncani", "titlovi": True})
    base["odsjecci"] = [dict(s, tekst=isp.get(str(s["id"]), s["tekst"])) for s in c["odsjecci"]]
    kraj = words[-1]["e"] + 1.0
    e, _ = serija.edit_za_isjecak(base, words, {"id": c.get("id", "A"), "od": c["od"], "do": c["do"],
                                                "rijeci": c["rijeci"], "izrezi": c.get("izrezi") or []}, kraj)
    cuts, kept, _ = render.build_cuts(words, e, {}, 30, kraj)
    return " ".join(w["t"] for w in render.out_words(words, kept, cuts, set()))


# --- zadatak za Claudea -------------------------------------------------------------------------------------

def zadatak(skup):
    dijelovi = [
        "Ti si Claude sa skillom Shofe (montaža na hrvatskom). Marko je iz epizode izabrao isječke za Instagram,",
        "TikTok i Shorts. Prije rendera (SKILL.md „Clips for social media”, korak 6: tvoji ispravci teksta u",
        "edit.json vrijede za svaki isječak) ispravljaš tekst odsječaka po koraku 7 iz SKILL.md:",
        "",
        *("> " + l for l in mi.korak7().splitlines()),
        "",
        "Ispod su retci `transcript.txt` za odsječke svakog izabranog isječka (isječak počinje i završava cijelom",
        "rečenicom; prvi i zadnji redak mogu imati i riječi izvan isječka). Redci s „X” na početku su izbačeni",
        "(ponovljeni pokušaji) i NE idu u titl — njih ne ispravljaj. `titlovi.py --recenice` ovdje ne možeš",
        "pokrenuti: rečenice pročitaj iz redaka.",
        "Vrati samo JSON: {\"<isječak>\": {\"<id odsječka>\": \"<ispravljeni tekst>\"}} — samo odsječke koje mijenjaš",
        "(cijeli novi tekst odsječka, bez oznaka u uglatim zagradama).",
        "",
    ]
    for ime, c in skup["isjecci"].items():
        dijelovi += [f"## {ime} ({c['trajanje']:.0f} s)", "", "```", c["transcript_txt"].rstrip(), "```", ""]
    return "\n".join(dijelovi)


# --- ocjena -------------------------------------------------------------------------------------------------

def ocjena_titla(ref, tekst):
    n = mt.udaljenost(mt.normaliziraj(ref), mt.normaliziraj(tekst))
    jed = mt.udaljenost(mi.jednakovrijedno(ref), mi.jednakovrijedno(tekst))
    v, primjeri = mi.vrste(ref, tekst)
    return {"pogresaka": n, "jednakovrijedno": jed, "vrste": v, "primjeri": primjeri, "oblik": mi.oblik(tekst),
            "titl": tekst}


def promjene(c, ispravci, postavke=None):
    """Svaka promijenjena riječ odsječka sama: koliko krivih (jednakovrijedno) promijeni u titlu isječka."""
    prije = mt.udaljenost(mi.jednakovrijedno(c["referenca"]), mi.jednakovrijedno(titl(c, None, postavke)))
    out = []
    for s in c["odsjecci"]:
        novo = {str(k): v for k, v in (ispravci or {}).items()}.get(str(s["id"]))
        if novo is None or novo == s["tekst"]:
            continue
        t = titl(c, {s["id"]: novo}, postavke)
        d = mt.udaljenost(mi.jednakovrijedno(c["referenca"]), mi.jednakovrijedno(t)) - prije
        out.append({"id": s["id"], "iz": s["tekst"], "u": novo, "pogresaka": d})
    return out


def ocijeni(skup, ispravci_po_nazivu=None):
    post = skup.get("postavke")
    rez = {}
    for ime, c in skup["isjecci"].items():
        o = {"od": c["od"], "do": c["do"], "trajanje": c["trajanje"], "minuta": c["minuta"],
             "rijeci_reference": len(mt.normaliziraj(c["referenca"])), "govori": len(c.get("govori") or []),
             "referenca": c["referenca"],
             "prije": ocjena_titla(c["referenca"], titl(c, None, post))}
        for naziv, isp in (ispravci_po_nazivu or {}).items():
            x = isp.get(ime) or {}
            o[naziv] = ocjena_titla(c["referenca"], titl(c, x, post))
            o[naziv]["promjene"] = promjene(c, x, post)
        rez[ime] = o
    return rez


def zbroj(rez, naziv):
    minuta = sum(o["minuta"] for o in rez.values())
    n = sum(o[naziv]["pogresaka"] for o in rez.values())
    j = sum(o[naziv]["jednakovrijedno"] for o in rez.values())
    ok = sum(o[naziv]["jednakovrijedno"] <= CILJ for o in rez.values())
    out = {"isjecaka": len(rez), "minuta": round(minuta, 2), "pogresaka": n, "jednakovrijedno": j,
           "u_minuti": round(n / max(minuta, 1e-6), 1), "jed_u_minuti": round(j / max(minuta, 1e-6), 1),
           "po_isjecku": round(j / max(len(rez), 1), 1), "do_cilja": ok}
    if naziv != "prije":
        pr = [p for o in rez.values() for p in o[naziv].get("promjene") or []]
        out.update(popravila=sum(-p["pogresaka"] for p in pr if p["pogresaka"] < 0),
                   pokvarila=sum(p["pogresaka"] for p in pr if p["pogresaka"] > 0),
                   bez_ucinka=sum(p["pogresaka"] == 0 for p in pr), promjena=len(pr))
    return out


def bloki(ref, tekst):
    """Pogreške kao blokovi poravnanja na jednakovrijednim tokenima: [(a1, a2, ref, hyp)] — a1..a2 = položaj u
    referenci (umetanje: a1 == a2)."""
    import difflib
    r, h = mi.jednakovrijedno(ref), mi.jednakovrijedno(tekst)
    return [(a1, a2, " ".join(r[a1:a2]), " ".join(h[b1:b2]))
            for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes() if op != "equal"]


def _velicina(b):
    return max(len(b[2].split()), len(b[3].split()))


def _dodiruje(b, c):
    return b[0] <= c[1] and c[0] <= b[1]


def usporedi(rez_buka, rez_tisina, naziv_buka, naziv_tisina):
    """Krive riječi u buci nakon Claudea: koliko ih je na ISTOM mjestu zapisnika krivo i u tišini nakon Claudea
    (zapisnik nije doslovan — „kada” / „kad”, „ovaj” — ili ista pogreška i bez buke) i koliko samo u buci.
    `rez_*` = `ocijeni` (isti isječci: `pripremi` s istim ocjenama); isječak s drukčijom referencom se preskače."""
    out = {}
    for ime, ob in rez_buka.items():
        ot = rez_tisina.get(ime)
        if ot is None or ot["referenca"] != ob["referenca"]:
            continue
        bb = bloki(ob["referenca"], ob[naziv_buka]["titl"])
        bt = bloki(ot["referenca"], ot[naziv_tisina]["titl"])
        isto = [b for b in bb if any(_dodiruje(b, c) for c in bt)]
        samo = [b for b in bb if not any(_dodiruje(b, c) for c in bt)]
        out[ime] = {"isto_u_tisini": sum(map(_velicina, isto)), "samo_u_buci": sum(map(_velicina, samo)),
                    "primjeri_buka": [f"{b[2] or '∅'} → {b[3] or '∅'}" for b in samo]}
    return out


def _fmt_t(s):
    return f"{int(s // 60)}:{s % 60:04.1f}"


def tablica(rez, nazivi, naslov=""):
    redovi = [f"### {naslov}" if naslov else "", "",
              "| isječak | vrijeme | s | riječi | govora | prije | " + " | ".join(nazivi) + " |",
              "|---|---|---|---|---|---|" + "---|" * len(nazivi)]
    for ime, o in rez.items():
        st = [f"{o[n]['jednakovrijedno']} ({o[n]['pogresaka']})" for n in ["prije", *nazivi]]
        redovi.append(f"| {ime} | {_fmt_t(o['od'])}–{_fmt_t(o['do'])} | {o['trajanje']:.0f} | "
                      f"{o['rijeci_reference']} | {o['govori']} | " + " | ".join(st) + " |")
    z = {n: zbroj(rez, n) for n in ["prije", *nazivi]}
    redovi.append("| **ukupno** | | {:.0f} | | | ".format(sum(o["trajanje"] for o in rez.values())) +
                  " | ".join(f"**{z[n]['jednakovrijedno']}** ({z[n]['pogresaka']})" for n in ["prije", *nazivi]) + " |")
    redovi.append("| u minuti | | | | | " + " | ".join(f"{z[n]['jed_u_minuti']} ({z[n]['u_minuti']})"
                                                     for n in ["prije", *nazivi]) + " |")
    redovi.append("| po isječku | | | | | " + " | ".join(str(z[n]["po_isjecku"]) for n in ["prije", *nazivi]) + " |")
    redovi.append(f"| ≤ {CILJ} po isječku | | | | | " + " | ".join(f"{z[n]['do_cilja']} / {z[n]['isjecaka']}"
                                                              for n in ["prije", *nazivi]) + " |")
    redovi += ["", "Krive riječi: jednakovrijedno (u zagradi doslovno, Levenshtein na riječima).", ""]
    for n in nazivi:
        redovi.append(f"- {n}: {z[n]['promjena']} promjena odsječaka — popravila {z[n]['popravila']}, pokvarila "
                      f"{z[n]['pokvarila']}, bez učinka {z[n]['bez_ucinka']}")
    redovi.append("")
    for ime, o in rez.items():
        zad = nazivi[-1] if nazivi else "prije"
        if o[zad]["primjeri"]:
            redovi.append(f"- {ime} ({zad}): " + "; ".join(o[zad]["primjeri"][:12]))
    return "\n".join(redovi), z


def _ispravci_arg(vals):
    out = {}
    for v in vals or []:
        naziv, _, put = v.partition("=")
        out[naziv] = load(put)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("paket")
    p.add_argument("ocjene", nargs="+")
    p.add_argument("--izlaz", required=True)
    p.add_argument("--ukus", type=float, default=UKUS)
    p = sub.add_parser("zadatak")
    p.add_argument("skup")
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("usporedi", help="krive riječi u buci nakon Claudea: iste kao u tišini / samo u buci")
    p.add_argument("buka", help="JSON iz `ocijeni --json` (buka)")
    p.add_argument("tisina", help="JSON iz `ocijeni --json` (tišina, isti isječci)")
    p.add_argument("--par", action="append", required=True, help="NAZIV_BUKA=NAZIV_TIŠINE (npr. opus1=opus1)")
    p = sub.add_parser("ocijeni")
    p.add_argument("skup")
    p.add_argument("--ispravci", action="append")
    p.add_argument("--md")
    p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        skup = pripremi(a.paket, a.ocjene, a.ukus)
        save(a.izlaz, skup)
        for ime, c in skup["isjecci"].items():
            print(f"{ime}  {_fmt_t(c['od'])}–{_fmt_t(c['do'])}  {c['trajanje']:4.0f} s  {len(c['odsjecci'])} odsječaka  "
                  f"{c['izvor']}  {c['naslov']}")
        return 0
    if a.cmd == "zadatak":
        Path(a.izlaz).write_text(zadatak(load(a.skup)), encoding="utf-8")
        print(f"→ {a.izlaz}")
        return 0
    if a.cmd == "usporedi":
        rb, rt = load(a.buka)["isjecci"], load(a.tisina)["isjecci"]
        for par in a.par:
            nb, _, nt = par.partition("=")
            u = usporedi(rb, rt, nb, nt or nb)
            isto = sum(x["isto_u_tisini"] for x in u.values())
            samo = sum(x["samo_u_buci"] for x in u.values())
            print(f"buka {nb} / tišina {nt or nb}: krivih riječi isto kao u tišini {isto}, samo u buci {samo}")
            for ime, x in u.items():
                print(f"  {ime}: isto {x['isto_u_tisini']}, samo u buci {x['samo_u_buci']}: "
                      + "; ".join(x["primjeri_buka"][:8]))
        return 0
    skup = load(a.skup)
    isp = _ispravci_arg(a.ispravci)
    rez = ocijeni(skup, isp)
    md, z = tablica(rez, list(isp), skup.get("snimka", ""))
    print(md)
    if a.md:
        Path(a.md).write_text(md + "\n", encoding="utf-8")
    if a.json:
        save(a.json, {"snimka": skup.get("snimka"), "zbroj": z, "isjecci": rez})
    return 0


if __name__ == "__main__":
    sys.exit(main())
