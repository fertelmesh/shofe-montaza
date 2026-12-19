"""M23.2: slijepi sudac ukusa isječaka na referentnom tekstu — jesu li isječci iz epizode iz auta dobri i kad se
čuje ono što je stvarno rečeno, ili samo u bučnom transkriptu („dobri samo u transkriptu”)?

Agenti (`mjerenje_isjecaka.py agent` / `spremi`) ocjenjuju isječke čitajući Shofeov transkript — u buci auta
s ~13 % WER-a. Gledatelj ne čita transkript nego čuje govor. Sudac je zaseban Claude koji za svaki isječak vidi
samo ono što se u njemu stvarno čuje (tekst zapisnika u istom rasponu: riječi transkripta poravnate s referencom,
bez onoga što je agent izrezao, s oznakom kad govori drugi glas) i trajanje. Ne zna ni izvor (tišina / buka), ni
agenta, ni njegovu ocjenu, naslov ni hook. Stavke svih agenata izmiješane su (sjeme); isti raspon reference kod
više agenata je jedna stavka. Ključ je izvan mape.

Uz agente iz buke u isti skup idu i agenti iz tišine (M18.2b, ista snimka) — kontrola: koliko se sudac i agent
razilaze kad transkript nije bučan.

  python tests/sudac_isjecaka.py sudac MAPA --par RAD OCJENE.json [--par RAD OCJENE.json …] [--seed N]
        → MAPA/SUDAC.md, MAPA/ulaz.md, MAPA/ocjene.json; ključ u MAPA.kljuc.json
  python tests/sudac_isjecaka.py spremi MAPA --ime IME --model MODEL --izlaz DAT
  python tests/sudac_isjecaka.py presudi SUDAC.json --par RAD OCJENE.json [--par …] [--json DAT]
        po agentu (prvih 10 po njegovu redoslijedu): ≥ 7 i po pravilima kod agenta / kod suca / kod obojice,
        „dobri samo u transkriptu” (agent ≥ 7, sudac < 5), „sudac bolje” (agent < 7, sudac ≥ 7) i isti jaki
        trenuci kao drugi agenti (preklop raspona reference)
"""
import argparse
import json
import random
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_isjecaka as mi  # noqa: E402

SAMO_U_TRANSKRIPTU = 5      # agent ≥ 7, a sudac ispod ovoga → isječak je dobar samo u transkriptu
DRUGI_GLAS = "[drugi glas]"
IZREZANO = "[…]"
ISTI_TRENUTAK = 0.5         # udio kraćeg raspona reference koji se preklapa = isti trenutak


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _rad(rad):
    rad = Path(rad)
    ref = load(rad / "referenca.json")
    words = load(rad / "projekt" / "transcript.json").get("words") or []
    rr = mi.ref_rijeci(ref)
    return words, rr, mi.poravnaj(words, rr)


def raspon_reference(c, words, mapa, rr):
    """(ra, rb, izbačeni indeksi reference) — ono što se u isječku stvarno čuje; None kad se ne da poravnati.
    `c` je isječak prije `s_izrezima`: izrez na rubu pomakne granicu, izrez unutra izbaci svoje riječi."""
    d = mi.s_izrezima(c)
    a, b = mi.rijeci_isjecka(words, d)
    if a is None:
        return None
    ra, _ = mi._granica(mapa, a, b, +1, rr)
    rb, _ = mi._granica(mapa, a, b, -1, rr)
    if ra is None or rb is None or ra > rb:
        return None
    # do granice rečenice ≤ DRUKCIJE riječi reference koje nijedna riječ transkripta ne pokriva: u zvuku su tu,
    # transkript ih je samo čuo drukčije („bezpostavno.” za „bez posla.”) — isto kao pravila M12.1a
    pokrivene = {m for m in mapa if m is not None}
    if not rr[ra]["poc"]:
        p = next(k for k in range(ra, -1, -1) if rr[k]["poc"])
        if ra - p <= mi.DRUKCIJE and not any(k in pokrivene for k in range(p, ra)):
            ra = p
    if not rr[rb]["kraj"]:
        e = next(k for k in range(rb, len(rr)) if rr[k]["kraj"])
        if e - rb <= mi.DRUKCIJE and not any(k in pokrivene for k in range(rb + 1, e + 1)):
            rb = e
    izbaceni = set()
    for x in c.get("izrezi") or []:
        od, do = float(x["od"]), float(x["do"])
        if do <= d["od"] + 0.3 or od >= d["do"] - 0.3:
            continue  # rubni izrez je već pomaknuo granicu
        ia, ib = mi.rijeci_isjecka(words, {"od": od, "do": do})
        if ia is None:
            continue
        ja, _ = mi._granica(mapa, ia, ib, +1, rr)
        jb, _ = mi._granica(mapa, ia, ib, -1, rr)
        if ja is not None and jb is not None and ja <= jb:
            izbaceni.update(k for k in range(max(ja, ra), min(jb, rb) + 1))
    return ra, rb, izbaceni


def tekst_reference(rr, ra, rb, izbaceni=()):
    """Tekst zapisnika u rasponu: izvorni oblik riječi, „[…]” gdje je izrezano, „[drugi glas]” kad se govor
    promijeni (gledatelj čuje drugi glas)."""
    out, prosli, rupa = [], None, False
    for k in range(ra, rb + 1):
        if k in izbaceni:
            rupa = True
            continue
        if rupa and out:
            out.append(IZREZANO)
        rupa = False
        x = rr[k]
        if prosli is not None and x["govor"] != prosli:
            out.append(DRUGI_GLAS)
        prosli = x["govor"]
        out.append(x.get("t") or x["w"])
    return " ".join(out)


def prvih_deset(o, broj=10):
    """Isječci agenta po njegovu redoslijedu (kao `mjerenje_isjecaka.ocijeni_ukus`), izvorni oblik (s izrezima)."""
    zivi = [c for c in o.get("isjecci") or [] if c.get("status") != "odbacen" and c.get("vrsta") != "pjesma"]
    zivi.sort(key=mi._redoslijed)
    return zivi[:broj]


def stavke(parovi, broj=10):
    """[(rad, ocjene.json)] → [{kljuc, tekst, trajanje, agenti: [(ime, id)]}] — isti raspon = jedna stavka."""
    po_kljucu = {}
    for rad, f in parovi:
        o = load(f)
        ime = o.get("ime") or Path(f).stem
        words, rr, mapa = _rad(rad)
        for c in prvih_deset(o, broj):
            r = raspon_reference(c, words, mapa, rr)
            if r is None:
                k, tekst = f"bez:{ime}:{c['id']}", "(ne razumije se ništa)"
            else:
                ra, rb, izb = r
                k = f"{ra}-{rb}" + (f"-{min(izb)}-{max(izb)}" if izb else "")
                tekst = tekst_reference(rr, ra, rb, izb)
            s = po_kljucu.setdefault(k, {"kljuc": k, "tekst": tekst, "trajanje": mi.s_izrezima(c).get("trajanje"),
                                         "agenti": []})
            s["agenti"].append([ime, c["id"]])
    return list(po_kljucu.values())


SUDAC = """# Zadatak: ti si Marko — bi li objavio ovaj isječak?

Marko (Kutina, Hrvatska) radi kratke isječke (20–60 s) za Instagram, TikTok i YouTube Shorts. Ovo su isječci iz
rasprava u Hrvatskom saboru; objavio bi ih na svom profilu kao zanimljive trenutke (ime zastupnika ide u opis).

U `ulaz.md` je {n} stavki (S01, S02, …). Za svaku: trajanje i **točno ono što se u isječku čuje** (tekst iz
zapisnika). `{izrezano}` = tu je dio izrezan iz isječka; `{drugi}` = od tu govori druga osoba. Ništa drugo ne
znaš: ni tko govori, ni što je rečeno prije ili poslije isječka.

Svaku stavku ocijeni samu za sebe, kao gledatelj koji je naleti dok lista:
- **ocjena** 1–10: 9–10 objavio bih kako je, 7–8 dobro, 5–6 tako-tako, ≤ 4 ne.
- Gledaj: zadrži li prva rečenica gledatelja; razumije li se bez ostatka rasprave (nema „kao što sam rekao”,
  nepoznatog „on / ona / ovaj zakon” bez da se zna što je); ima li poantu, emociju ili korisnu informaciju;
  završava li čisto (ne usred misli, ne s početkom nove teme). Isječak koji počne ili završi usred rečenice ili
  u kojem se usred čuje drugi glas gledatelj tako i čuje.
- **razlog** — jedna rečenica.

Ne uspoređuj stavke međusobno i ne dijeli ocjene po kvoti: više stavki smije imati istu ocjenu, a mogu biti i sve
dobre ili sve loše.

Ispuni `{ocjene}` (već ima po jedan zapis za svaku stavku — promijeni samo `ocjena` (cijeli broj 1–10) i `razlog`;
JSON mora ostati ispravan). Radi samo s datotekama u ovoj mapi. Na kraju u odgovoru napiši koliko stavki ima
ocjenu ≥ 7.
"""


def sudac(mapa, parovi, seed=23, broj=10):
    mapa = Path(mapa).resolve()
    if mapa.exists():
        shutil.rmtree(mapa)
    mapa.mkdir(parents=True)
    sv = stavke(parovi, broj)
    random.Random(seed).shuffle(sv)
    kljuc, ocjene, linije = {}, [], []
    for i, s in enumerate(sv, 1):
        sid = f"S{i:02d}"
        kljuc[sid] = s
        t = s.get("trajanje")
        linije += [f"## {sid}" + (f" · {float(t):.0f} s" if t is not None else ""), "", "> " + s["tekst"], ""]
        ocjene.append({"stavka": sid, "ocjena": None, "razlog": ""})
    (mapa / "ulaz.md").write_text("\n".join(linije), encoding="utf-8")
    save(mapa / "ocjene.json", ocjene)
    (mapa / "SUDAC.md").write_text(SUDAC.format(n=len(sv), ocjene=mapa / "ocjene.json", izrezano=IZREZANO,
                                                drugi=DRUGI_GLAS), encoding="utf-8")
    save(mapa.with_name(mapa.name + ".kljuc.json"), kljuc)
    return mapa


def provjeri_ocjene(ocjene):
    gr = []
    for o in ocjene:
        oc = o.get("ocjena")
        if not isinstance(oc, int) or isinstance(oc, bool) or not 1 <= oc <= 10:
            gr.append(f"{o.get('stavka')}: ocjena mora biti cijeli broj 1–10")
        if not (o.get("razlog") or "").strip():
            gr.append(f"{o.get('stavka')}: nema razloga")
    return gr


def spremi(mapa, ime, model, izlaz):
    mapa = Path(mapa).resolve()
    ocjene = load(mapa / "ocjene.json")
    gr = provjeri_ocjene(ocjene)
    if gr:
        raise SystemExit("ocjene.json nije ispravan:\n" + "\n".join(gr))
    k = load(mapa.with_name(mapa.name + ".kljuc.json"))
    out = {"ime": ime, "model": model,
           "ocjene": [o | {"kljuc": k[o["stavka"]]["kljuc"], "tekst": k[o["stavka"]]["tekst"],
                           "trajanje": k[o["stavka"]]["trajanje"], "agenti": k[o["stavka"]]["agenti"]}
                      for o in ocjene]}
    save(izlaz, out)
    return Path(izlaz)


def _raspon_kljuca(k):
    if k.startswith("bez:"):
        return None
    d = [int(x) for x in k.split("-")]
    return d[0], d[1]


def isti_trenutak(r1, r2, udio=ISTI_TRENUTAK):
    if r1 is None or r2 is None:
        return False
    ov = min(r1[1], r2[1]) - max(r1[0], r2[0]) + 1
    return ov > 0 and ov >= udio * min(r1[1] - r1[0] + 1, r2[1] - r2[0] + 1)


def presudi(sud, parovi, broj=10):
    """Po agentu: prvih `broj` po njegovu redoslijedu s ocjenom agenta, suca i pravilima M12.1a."""
    po_agentu = {}
    for o in sud["ocjene"]:
        for ime, cid in o["agenti"]:
            po_agentu[(ime, cid)] = o
    zapisi = []
    for rad, f in parovi:
        o = load(f)
        ime = o.get("ime") or Path(f).stem
        rad = Path(rad)
        words = load(rad / "projekt" / "transcript.json").get("words") or []
        ukus = mi.ocijeni_ukus(o["isjecci"], words, load(rad / "referenca.json"), broj)
        rez = []
        for r in ukus["isjecci"]:
            s = po_agentu.get((ime, r["id"]))
            if s is None:
                raise SystemExit(f"{ime} {r['id']}: sudac ga nije ocijenio (druga mapa suca?)")
            oc = r["ocjena"] if isinstance(r["ocjena"], (int, float)) else 0
            rez.append({"id": r["id"], "agent": r["ocjena"], "sudac": s["ocjena"], "pravila": r["pogreske"],
                        "objavljivo": r["objavljivo"], "kljuc": s["kljuc"], "razlog_suca": s["razlog"],
                        "razlog": r["razlog"], "pocetak": " ".join(s["tekst"].split()[:8]),
                        "agent_za": bool(oc >= mi.UKUS and r["objavljivo"]),
                        "sudac_za": bool(s["ocjena"] >= mi.UKUS and r["objavljivo"]),
                        "oba_za": bool(oc >= mi.UKUS and s["ocjena"] >= mi.UKUS and r["objavljivo"]),
                        "samo_u_transkriptu": bool(oc >= mi.UKUS and s["ocjena"] < SAMO_U_TRANSKRIPTU),
                        "sudac_bolje": bool(oc < mi.UKUS and s["ocjena"] >= mi.UKUS)})
        n = len(rez)
        razlika = [abs(x["agent"] - x["sudac"]) for x in rez if isinstance(x["agent"], (int, float))]
        zapisi.append({"ime": ime, "rad": rad.name, "isjecaka": n,
                       "agent_za": sum(x["agent_za"] for x in rez), "sudac_za": sum(x["sudac_za"] for x in rez),
                       "oba_za": sum(x["oba_za"] for x in rez),
                       "samo_u_transkriptu": [x["id"] for x in rez if x["samo_u_transkriptu"]],
                       "sudac_bolje": [x["id"] for x in rez if x["sudac_bolje"]],
                       "razlika": round(sum(razlika) / max(len(razlika), 1), 2), "isjecci": rez})
    # isti jaki trenuci: agentov ≥ 7 kod suca ≥ 7 preklapa li se s takvim kod agenta iz drugog rada
    for z in zapisi:
        drugi = [x for y in zapisi if y["rad"] != z["rad"] for x in y["isjecci"] if x["oba_za"]]
        for x in z["isjecci"]:
            x["isti_drugdje"] = bool(x["oba_za"] and any(
                isti_trenutak(_raspon_kljuca(x["kljuc"]), _raspon_kljuca(d["kljuc"])) for d in drugi))
        z["isti_drugdje"] = sum(x["isti_drugdje"] for x in z["isjecci"])
    return zapisi


def tablica(zapisi, sudac_ime=""):
    L = [f"## Isječci: agent prema slijepom sucu na referentnom tekstu (M23.2){' — ' + sudac_ime if sudac_ime else ''}",
         "", "| agent | rad | **agent ≥ 7 i po pravilima** | **sudac ≥ 7 i po pravilima** | oboje | "
         "dobri samo u transkriptu (sudac < 5) | sudac bolje | |agent − sudac| | isti trenutak u drugom radu |",
         "|---|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        L.append(f"| {z['ime']} | {z['rad']} | **{z['agent_za']} / {z['isjecaka']}** "
                 f"{'✅' if z['agent_za'] >= mi.CILJ else '❌'} | **{z['sudac_za']} / {z['isjecaka']}** "
                 f"{'✅' if z['sudac_za'] >= mi.CILJ else '❌'} | {z['oba_za']} | "
                 f"{', '.join(z['samo_u_transkriptu']) or '—'} | {', '.join(z['sudac_bolje']) or '—'} | "
                 f"{z['razlika']} | {z['isti_drugdje']} / {z['oba_za']} |")
    for z in zapisi:
        L += ["", f"### {z['ime']}", "", "| # | isječak | agent | sudac | pravila | čuje se | sudac kaže |",
              "|---|---|---|---|---|---|---|"]
        for k, x in enumerate(z["isjecci"], 1):
            L.append(f"| {k} | {x['id']} | {x['agent']} | {x['sudac']} | {', '.join(x['pravila']) or '✅'} | "
                     f"„{x['pocetak']} …” | {x['razlog_suca']} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sudac")
    p.add_argument("mapa")
    p.add_argument("--par", nargs=2, action="append", required=True, metavar=("RAD", "OCJENE"))
    p.add_argument("--seed", type=int, default=23)
    p = sub.add_parser("spremi")
    p.add_argument("mapa")
    p.add_argument("--ime", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--izlaz", required=True)
    p = sub.add_parser("presudi")
    p.add_argument("sudac")
    p.add_argument("--par", nargs=2, action="append", required=True, metavar=("RAD", "OCJENE"))
    p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "sudac":
        m = sudac(a.mapa, a.par, a.seed)
        print(f"Mapa za suca: {m} ({len(load(m / 'ocjene.json'))} stavki); ključ: {m.with_name(m.name + '.kljuc.json')}")
    elif a.cmd == "spremi":
        print(spremi(a.mapa, a.ime, a.model, a.izlaz))
    elif a.cmd == "presudi":
        sud = load(a.sudac)
        z = presudi(sud, a.par)
        print(tablica(z, f"{sud.get('ime')} ({sud.get('model')})"))
        if a.json:
            save(a.json, z)
    return 0


if __name__ == "__main__":
    sys.exit(main())
