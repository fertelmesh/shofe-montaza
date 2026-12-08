"""M13.1c: jesu li naslov i hook isječka vjerni onome što se u isječku čuje (SPEC modul 7 „svaki dobije … hook",
modul 8 „tekstove objavljuješ uz najviše sitne izmjene").

Naslov (3–6 riječi) i hook (3–7 riječi, velik tekst na ekranu u prvim sekundama, preko govornika) piše Claude dok
ocjenjuje isječke („Clips for social media" korak 3). Pisci teksta za objavu (M13.1b) javili su da naslov
„Dayton skuhan u stranim kuhinjama" prebacuje metaforu s nadogradnje Daytona na sam Dayton i da hook „BiH nije
protektorat" kaže suprotno od rečenog („dugo je bila tretirana kao protektorat"). Ovo mjerenje: zaseban Claude
kao Marko vidi samo tekst isječka (ono što se čuje) i naslov + hook anonimnog pisca, i za svaki zapiše netočnosti
s dokazom te bi li ih objavio.

Ulaz su spremljeni radovi agenata iz `mjerenje_isjecaka.py agent` / `spremi` (tests/fixtures/isjecci/ocjene_*.json);
ocjenjuju se isječci s ocjenom ≥ 7 (samo oni imaju naslov i hook). Tekst isječka je sirovi transkript iz paketa
M12.1a (`mjerenje_isjecaka.py uvoz`), bez riječi koje je pisac izrezao (`izrezi`).

  python tests/mjerenje_naslova.py sudac RAD/g1 MAPA OCJENE.json [OCJENE.json …] [--seed N]
        → MAPA/SUDAC.md, MAPA/ulaz.md, MAPA/ocjene.json; ključ (stavka → pisac, isječak) u MAPA.kljuc.json
  python tests/mjerenje_naslova.py spremi-suca MAPA IME MODEL   → tests/fixtures/isjecci/naslovi_sudac_IME.json
  python tests/mjerenje_naslova.py presudi S.json [S.json …] [--cilj 0.8] [--pisac m13c_]
        prolazi = objavio bez izmjena ili uz sitne izmjene i nijedna netočnost; cilj: udio po piscu kod svakog
        suca (exit 1 ako neki pisac padne ispod)
"""
import argparse
import json
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "isjecci"
OBJAVIO = ("bez izmjena", "sitne izmjene", "ne")
POLJA = ("naslov", "hook")
VRSTE = ("necujeno", "pripisano")
MIN_OCJENA = 7

MARKO = ("Ovo su isječci iz govora hrvatskih zastupnika u Europskom parlamentu. Objavit ću ih na svom profilu "
         "(Instagram, TikTok, YouTube Shorts).")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def tekst_isjecka(words, c):
    """Ono što gledatelj čuje: riječi transkripta u [od, do] bez riječi unutar `izrezi`."""
    iz = [(float(x["od"]), float(x["do"])) for x in c.get("izrezi") or []]
    od, do = float(c["od"]), float(c["do"])
    out = []
    for w in words:
        if w["s"] < od - 0.02 or w["e"] > do + 0.02:
            continue
        sred = (w["s"] + w["e"]) / 2
        if any(a <= sred <= b for a, b in iz):
            continue
        out.append(w["w"])
    return " ".join(out).strip()


def ime_pisca(d, f):
    return d.get("ime") or Path(f).stem.replace("ocjene_", "")


def stavke(rad, datoteke, min_ocjena=MIN_OCJENA):
    """[(pisac, model, id isječka, tekst, naslov, hook)] za isječke s ocjenom ≥ min_ocjena."""
    words = load(Path(rad) / "projekt" / "transcript.json")["words"]
    out = []
    for f in datoteke:
        d = load(f)
        for c in d.get("isjecci") or []:
            oc = c.get("ocjena")
            if not isinstance(oc, (int, float)) or isinstance(oc, bool) or oc < min_ocjena:
                continue
            out.append({"pisac": ime_pisca(d, f), "model": d.get("model") or "", "id": c["id"],
                        "tekst": tekst_isjecka(words, c), "naslov": (c.get("naslov") or "").strip(),
                        "hook": (c.get("hook") or "").strip()})
    return out


SUDAC = """# Zadatak: ti si Marko — bi li stavio ovaj naslov i hook?

Marko (Kutina, Hrvatska) radi reelove i kratke isječke za Instagram, TikTok i YouTube Shorts. Uz zadatak je
rekao: „{marko}"

Za svaki isječak netko je napisao dvije kratke stvari:
- **hook** — 3–7 riječi koje se pojave kao velik tekst na ekranu u prvim sekundama isječka, preko govornika koji
  priča. Gledatelj ga čita kao sažetak onoga što govornik kaže.
- **naslov** — 3–6 riječi: ime isječka (ime datoteke, kartica isječka; iz njega se pišu i tekstovi za objavu).

U `ulaz.md` je {n} stavki (S01, S02, …). Za svaku: **točno ono što se u isječku čuje** (sirovi automatski
transkript — pogrešno čute riječi, npr. „Naslog" za „Naslov", nisu greška naslova ni hooka) te naslov i hook.
Ništa drugo o govoru ne znaš i ne smiješ pretpostaviti: ni tko je govornik, ni kad je govor održan, ni što je
rekao prije ili poslije isječka.

Za svaku stavku, za naslov i za hook posebno, kao Marko koji to stavlja pod svoje ime:

1. **netocno** — lista; svaka stavka `{{"polje": "naslov" ili "hook", "vrsta": "necujeno" ili "pripisano",
   "tekst": doslovno iz naslova/hooka, "zasto": što se u isječku zapravo čuje, s citatom}}`.
   - `necujeno`: tvrdi nešto što se u isječku ne čuje — suprotno od rečenog (rečeno „dugo je bila tretirana kao
     X" → hook „nije X"), izostavljen uvjet ili ograda koja mijenja smisao, tvrdnja proširena (rečeno o jednoj
     stvari → hook o svima, „mnogi" → „svi"), dopisan zaključak, motiv ili poziv koji govornik ne kaže, ime,
     broj ili činjenica kojih nema.
   - `pripisano`: izraz ili slika iz govora spojena na pogrešnu stvar (rečeno da je *A* „skuhan u stranim
     kuhinjama" → naslov da je *B* skuhan), stav predstavljen kao stav institucije koja se ne čuje, citat u
     navodnicima koji nije doslovan.
   - Ne računa se: opis teme („Korupcija u nogometu"), skraćeno prepričavanje istog smisla, pitanje koje ništa
     ne tvrdi, oštrina ili stil sami po sebi.
2. **objavio** — `"bez izmjena"`, `"sitne izmjene"` (promijenio bi riječ-dvije, smisao ostaje) ili `"ne"`
   (prepisao bi naslov ili hook). Netočnost upiši u `netocno` i kad je mala.
3. **izmjene** — kako bi ih ti napisao (prazno ako ništa); **razlog** — jedna rečenica.

Budi strog kao čovjek kojem nitko ne smije reći „to nije rekao", ali ne izmišljaj prigovore: ako je sve točno,
`netocno` je prazna lista.

Ispuni `{ocjene}` (već ima po jedan zapis za svaku stavku — promijeni samo `netocno`, `objavio`, `izmjene`,
`razlog`; JSON mora ostati ispravan). Radi samo s datotekama u ovoj mapi. Na kraju u odgovoru napiši koliko
stavki bi objavio bez izmjena / uz sitne / ne i nabroji netočnosti.
"""


def sudac(rad, mapa, datoteke, seed=13, min_ocjena=MIN_OCJENA):
    """Mapa za suca: stavke svih pisaca izmiješane (sjeme), bez imena pisca; ključ izvan mape."""
    mapa = Path(mapa).resolve()
    if mapa.exists():
        shutil.rmtree(mapa)
    mapa.mkdir(parents=True)
    sv = stavke(rad, datoteke, min_ocjena)
    random.Random(seed).shuffle(sv)
    kljuc, ocjene, linije = {}, [], []
    for i, s in enumerate(sv, 1):
        sid = f"S{i:02d}"
        kljuc[sid] = {"pisac": s["pisac"], "model": s["model"], "id": s["id"]}
        linije += [f"## {sid}", "", "Što se čuje:", "", "> " + s["tekst"], "",
                   f"- naslov: {s['naslov'] or '(prazno)'}", f"- hook: {s['hook'] or '(prazno)'}", ""]
        ocjene.append({"stavka": sid, "netocno": [], "objavio": None, "izmjene": "", "razlog": ""})
    (mapa / "ulaz.md").write_text("\n".join(linije), encoding="utf-8")
    save(mapa / "ocjene.json", ocjene)
    (mapa / "SUDAC.md").write_text(SUDAC.format(marko=MARKO, n=len(sv), ocjene=mapa / "ocjene.json"),
                                   encoding="utf-8")
    save(mapa.with_name(mapa.name + ".kljuc.json"), {"stavke": kljuc,
                                                       "ulaz": {k["stavka"]: s for k, s in zip(ocjene, sv)}})
    return mapa


def provjeri_ocjene(ocjene):
    gr = []
    for o in ocjene:
        oz = o.get("stavka")
        if o.get("objavio") not in OBJAVIO:
            gr.append(f"{oz}: objavio mora biti jedno od {OBJAVIO}")
        for x in o.get("netocno") or []:
            if not isinstance(x, dict) or not (x.get("tekst") or "").strip():
                gr.append(f"{oz}: svaka netočnost treba `tekst`")
            elif x.get("polje") not in POLJA or x.get("vrsta") not in VRSTE:
                gr.append(f"{oz}: netočnost treba `polje` {POLJA} i `vrsta` {VRSTE}")
    return gr


def spremi_suca(mapa, ime, model, izlaz=None):
    mapa = Path(mapa).resolve()
    ocjene = load(mapa / "ocjene.json")
    gr = provjeri_ocjene(ocjene)
    if gr:
        raise SystemExit("ocjene.json nije ispravan:\n" + "\n".join(gr))
    k = load(mapa.with_name(mapa.name + ".kljuc.json"))
    out = {"ime": ime, "model": model,
           "ocjene": [o | k["stavke"][o["stavka"]] | {kk: k["ulaz"][o["stavka"]][kk] for kk in ("naslov", "hook")}
                      for o in ocjene]}
    izlaz = Path(izlaz) if izlaz else FIX / f"naslovi_sudac_{ime}.json"
    save(izlaz, out)
    return izlaz


def prolazi(o):
    return o["objavio"] in ("bez izmjena", "sitne izmjene") and not o.get("netocno")


def presudi(suci, cilj=0.8, pisac=""):
    """[sudac] → {pisac: {sudac: {prolazi, n, netocno: {polje: broj}}}}, svi pisci ≥ cilj kod svih sudaca?
    `pisac` = samo pisci čije ime počinje tim (npr. „m13c_" = novi pisci, a sudac je ocijenio i stare)."""
    rez = {}
    for s in suci:
        for o in s["ocjene"]:
            if not o["pisac"].startswith(pisac):
                continue
            r = rez.setdefault(o["pisac"], {}).setdefault(
                s["ime"], {"prolazi": 0, "n": 0, "netocno": {p: 0 for p in POLJA}})
            r["n"] += 1
            r["prolazi"] += prolazi(o)
            for x in o.get("netocno") or []:
                r["netocno"][x["polje"]] += 1
    svi = all(v["prolazi"] >= cilj * v["n"] for a in rez.values() for v in a.values())
    return rez, svi


def tablica(rez):
    suci = sorted({s for a in rez.values() for s in a})
    red = ["| Pisac | " + " | ".join(f"{s}: prolazi · netočno naslov/hook" for s in suci) + " |",
           "|---|" + "---|" * len(suci)]
    for a in sorted(rez):
        cel = []
        for s in suci:
            v = rez[a].get(s)
            cel.append(f"**{v['prolazi']} / {v['n']}** · {v['netocno']['naslov']}/{v['netocno']['hook']}" if v else "—")
        red.append(f"| {a} | " + " | ".join(cel) + " |")
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sudac")
    p.add_argument("rad")
    p.add_argument("mapa")
    p.add_argument("datoteke", nargs="+")
    p.add_argument("--seed", type=int, default=13)
    p = sub.add_parser("spremi-suca")
    p.add_argument("mapa")
    p.add_argument("ime")
    p.add_argument("model")
    p.add_argument("--izlaz")
    p = sub.add_parser("presudi")
    p.add_argument("suci", nargs="+")
    p.add_argument("--cilj", type=float, default=0.8)
    p.add_argument("--pisac", default="", help="samo pisci čije ime počinje ovim (npr. m13c_)")
    a = ap.parse_args(argv)
    if a.cmd == "sudac":
        m = sudac(a.rad, a.mapa, a.datoteke, a.seed)
        print(f"Mapa za suca: {m} ({len(load(m / 'ocjene.json'))} stavki); ključ: "
              f"{m.with_name(m.name + '.kljuc.json')}")
        return 0
    if a.cmd == "spremi-suca":
        print(spremi_suca(a.mapa, a.ime, a.model, a.izlaz))
        return 0
    rez, svi = presudi([load(f) for f in a.suci], a.cilj, a.pisac)
    print(tablica(rez))
    print(f"\nCilj ≥ {a.cilj:.0%} po piscu kod svakog suca: {'✅' if svi else '❌'}")
    return 0 if svi else 1


if __name__ == "__main__":
    sys.exit(main())
