"""M23.4b1: isječak preko dva govora — koliko prijedloga i Claudeovih isječaka ide s govora jednog zastupnika na govor
drugoga, i što s time napravi isjecci.py kad zna tko govori (govornici.py).

Mjeri se na paketima Sabora (tišina M18.2 i buka auta 10 dB M23.1) bez zvuka, pa su govornici „iz reference”:
svaka rečenica zapisnika (`snimke` u referenci) dobije govornika svog zastupnika (G1, G2 … redom prvog javljanja) —
kao savršen govornici.py. Uz to „rupe”: dio rečenica bez govornika (M18.4: u buci auta ~25 % rečenica ostane bez
govornika), nasumično sa sjemenom.

  python tests/govori_isjecaka.py mjeri PAKET [PAKET …] [--ocjene OCJENE.json …] [--bez 0.25] [--json DAT]
                                       [--govornici GOVORNICI.json …]

M23.4b2: `--govornici` = pravi govornici.json (govornici.py na zvuku iste snimke, isjecci.yml ulaz `govornici`), po
jedan za svaki PAKET → još jedna varijanta „iz_zvuka” i tablica granica: koliko promjena govornika iz reference
pogodi (± 2 s) i zašto promaši (isti glas / rupa / pomaknuta), koliko lažnih promjena u minuti, rečenice bez
govornika i rečenice s krivim govornikom. govornici.py ne treba transkript (odsječci su u sekundama), pa se pravi
zvuk mjeri na transkriptu paketa — snimka i buka su iste (isto sjeme), `zvuk` to provjeri po referenci:

  python tests/govori_isjecaka.py zvuk GOVOR RAD [--paket PAKET]   → RAD/govornici.json (govornici.py kao kod Marka)

Ispis po paketu: prijedlozi isjecci.py (bez tema, kao M23.1) preko dva govora i po pravilima — bez govornika /
govornici iz reference / s rupama; Claudeovi isječci (ocjene agenata M18.2b / M23.2) koji idu preko dva govora i
koje od njih `provjeri` sad upozori (i lažna upozorenja na isječcima unutar jednog govora).
"""
import argparse
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_isjecaka as M  # noqa: E402

RUPE = 0.25   # M18.4: u buci auta ~25 % rečenica bez govornika
SJEME = 4
TOL_S = 2.0       # M23.4b2: promjena govornika „pogođena” kad je najviše 2 s od prave
RUB_S = 10.0      # glas govora na granici = govornik zadnjih / prvih 10 s govora
POKRIVENO = 0.3   # manje od 30 % tih 10 s ima govornika → „rupa”


def govornici_iz_reference(ref, bez=0.0, sjeme=SJEME):
    """Sadržaj govornici.json iz reference: odsječak po rečenici zapisnika (`snimke`) s govornikom njenog govora
    (isti zastupnik = isti G). `bez` = udio rečenica bez govornika (nasumično, `sjeme`)."""
    govori = ref.get("govori") or []
    imena = {}
    for g in govori:
        imena.setdefault(g.get("speaker_id") or g.get("govornik"), f"G{len(imena) + 1}")
    rng = random.Random(sjeme)
    segs = []
    for s in ref.get("snimke") or []:
        if bez and rng.random() < bez:
            continue
        g = govori[s["govor"]]
        segs.append({"od": float(s["s"]), "do": float(s["e"]),
                     "govornik": imena[g.get("speaker_id") or g.get("govornik")]})
    return {"odsjecci": segs, "govornici": [{"id": v} for v in imena.values()]}


def _snimka(rad, gov):
    """isjecci.Snimka na riječima rada s ovim govornicima (bez pisanja u rad)."""
    import isjecci
    from govornici import assign_words
    words = json.loads((Path(rad) / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    if gov and gov.get("odsjecci"):
        words = assign_words(words, gov["odsjecci"])
    return isjecci.Snimka(words, {})


def claudeovi(rad, ocjene, gov):
    """Claudeovi isječci (ocjene agenta) koji idu preko dva govora reference, i upozori li ih provjeri sada
    → {preko, upozoreno, lazno, isjecci: [...]}"""
    import isjecci
    S = M._ucitaj_rad(rad)
    sn = _snimka(rad, gov)
    out = []
    for c in ocjene.get("isjecci") or []:
        if c.get("vrsta") == "pjesma":
            continue
        r = M.ocijeni_isjecak(c, S["words"], S["mapa"], S["rr"])
        a, b = M.rijeci_isjecka(S["words"], c)
        if a is None:
            continue
        cc = dict(c, rijeci=[a, b])
        up = isjecci.upozorenja_govora(sn, cc)
        out.append({"id": c.get("id"), "ocjena": c.get("ocjena"), "izvor": c.get("izvor"),
                    "preko": "teme" in r["pogreske"], "upozoreno": bool(up), "upozorenje": up[0] if up else "",
                    "tekst_glasovi": cc.get("tekst_glasovi", "")})
    return {"preko": sum(x["preko"] for x in out), "upozoreno": sum(x["preko"] and x["upozoreno"] for x in out),
            "preko_visoko": sum(x["preko"] and (x["ocjena"] or 0) >= M.UKUS for x in out),
            "upozoreno_visoko": sum(x["preko"] and x["upozoreno"] and (x["ocjena"] or 0) >= M.UKUS for x in out),
            "lazno": sum(x["upozoreno"] and not x["preko"] for x in out), "isjecaka": len(out), "isjecci": out}


# --- M23.4b2: pravi govornici.py na zvuku -------------------------------------------------------------------

def _g_ref(g):
    return g.get("speaker_id") or g.get("govornik")


def granice_reference(ref):
    """Promjene govornika u referenci: između dva susjedna govora različitih ljudi → [{t, s, e, i}] (t = sredina
    stanke između govora; i = indeks prvog govora)."""
    gov = ref.get("govori") or []
    return [{"t": (a["e"] + b["s"]) / 2, "s": float(a["e"]), "e": float(b["s"]), "i": i}
            for i, (a, b) in enumerate(zip(gov, gov[1:])) if _g_ref(a) != _g_ref(b)]


def granice_odsjecaka(odsjecci):
    """Promjene govornika u odsječcima govornici.py (vrijeme, bez riječi) → [t]: gdje sljedeći odsječak (po
    početku) ima drugog govornika."""
    segs = sorted((float(x["od"]), float(x["do"]), x["govornik"]) for x in odsjecci or [])
    out = []
    for (a0, a1, ga), (b0, b1, gb) in zip(segs, segs[1:]):
        if ga != gb:
            out.append((a1 + b0) / 2 if b0 > a1 else b0)
    return out


def granice_govora(words, odsjecci):
    """Promjene govornika kako ih vidi isjecci.py (govori_snimke na riječima transkripta s ovim odsječcima:
    upadice spojene, rupe popunjene) → [t]."""
    import isjecci
    from govornici import assign_words
    ws = assign_words(words, odsjecci) if odsjecci else [dict(w) for w in words]
    gv = isjecci.govori_snimke(ws)
    return [(a["e"] + b["s"]) / 2 for a, b in zip(gv, gv[1:])]


def _preklop_po_g(odsjecci, s, e):
    """{G: sekunde} odsječaka unutar [s, e]."""
    out = {}
    for x in odsjecci or []:
        d = min(e, float(x["do"])) - max(s, float(x["od"]))
        if d > 0:
            out[x["govornik"]] = out.get(x["govornik"], 0.0) + d
    return out


def glas_na_rubu(odsjecci, s, e):
    """(G s najviše vremena u [s, e], udio [s, e] pokriven ikojim govornikom)."""
    po = _preklop_po_g(odsjecci, s, e)
    if not po:
        return None, 0.0
    return max(po, key=po.get), min(1.0, sum(po.values()) / max(e - s, 1e-6))


def uzrok_promasaja(ref, gr, odsjecci, nadjene, tol=TOL_S):
    """Zašto promjena `gr` nije pogođena: `rupa` (kraj prvog ili početak drugog govora bez govornika), `isti glas`
    (oba govora na granici isti G — govornici.py ih je spojio), `pomaknuta` (G se promijeni, ali dalje od tol)."""
    gov = ref["govori"]
    a, b = gov[gr["i"]], gov[gr["i"] + 1]
    ga, pa = glas_na_rubu(odsjecci, max(a["s"], a["e"] - RUB_S), a["e"])
    gb, pb = glas_na_rubu(odsjecci, b["s"], min(b["e"], b["s"] + RUB_S))
    if pa < POKRIVENO or pb < POKRIVENO:
        return "rupa"
    if ga == gb:
        return "isti glas"
    return "pomaknuta"


def _pogodi(prave, nadjene, tol=TOL_S):
    """Svaka prava → najbliža nađena unutar tol (svaka nađena najviše jednom) → (pogođene indeksi, lažne nađene)."""
    slobodne = sorted(nadjene)
    pog = set()
    for k, t in sorted(enumerate(prave), key=lambda x: x[1]):
        bl = [x for x in slobodne if abs(x - t) <= tol]
        if bl:
            x = min(bl, key=lambda x: abs(x - t))
            slobodne.remove(x)
            pog.add(k)
    return pog, slobodne


def tocnost_recenica(ref, odsjecci):
    """Rečenice zapisnika (`snimke`): bez govornika (< 50 % pokriveno), s pravim govornikom (svaki zastupnik → G
    s kojim ima najviše vremena; više zastupnika smije dobiti isti G — to mjere granice) i broj G-ova."""
    gov = ref.get("govori") or []
    oz = []
    for sn in ref.get("snimke") or []:
        g, pok = glas_na_rubu(odsjecci, float(sn["s"]), float(sn["e"]))
        oz.append((_g_ref(gov[sn["govor"]]), g if pok >= 0.5 else None, float(sn["e"]) - float(sn["s"])))
    vrijeme = {}
    for z, g, d in oz:
        if g:
            vrijeme.setdefault(z, {}).setdefault(g, 0.0)
            vrijeme[z][g] += d
    mapa = {z: max(v, key=v.get) for z, v in vrijeme.items()}
    bez = sum(g is None for _, g, _ in oz)
    tocne = sum(g is not None and mapa.get(z) == g for z, g, _ in oz)
    return {"recenica": len(oz), "bez_govornika": bez, "tocne": tocne,
            "zastupnika": len({_g_ref(g) for g in gov}),
            "govornika": len({x["govornik"] for x in odsjecci or []})}


def granice(ref, words, odsjecci, tol=TOL_S):
    """Tablica granica za jedan govornici.json: promjene iz reference pogođene u odsječcima i u govorima kako ih
    vidi isjecci.py, uzroci promašaja, lažne promjene (u minuti), točnost rečenica."""
    prave = granice_reference(ref)
    T = [g["t"] for g in prave]
    nad_o = granice_odsjecaka(odsjecci)
    nad_g = granice_govora(words, odsjecci)
    pog_o, laz_o = _pogodi(T, nad_o, tol)
    pog_g, laz_g = _pogodi(T, nad_g, tol)
    uzroci = {}
    promaseno = []
    for k, gr in enumerate(prave):
        if k in pog_g:
            continue
        u = uzrok_promasaja(ref, gr, odsjecci, nad_g, tol)
        if k in pog_o and u == "pomaknuta":
            u = "spojeno u isjecci.py"   # odsječci je imaju, riječi / upadica ne
        uzroci[u] = uzroci.get(u, 0) + 1
        a, b = ref["govori"][gr["i"]], ref["govori"][gr["i"] + 1]
        promaseno.append({"t": round(gr["t"], 1), "uzrok": u, "od": a.get("govornik"), "do": b.get("govornik"),
                          "duljine_s": [round(a["e"] - a["s"]), round(b["e"] - b["s"])]})
    minuta = float(ref.get("trajanje") or 60) / 60
    z = {"promjena": len(T), "pogodjeno_odsjecci": len(pog_o), "pogodjeno_govori": len(pog_g),
         "lazne_odsjecci": len(laz_o), "lazne_govori": len(laz_g),
         "lazne_govori_min": round(len(laz_g) / minuta, 2), "uzroci": uzroci, "promaseno": promaseno,
         "lazne_t": [round(x, 1) for x in laz_g]}
    z.update(tocnost_recenica(ref, odsjecci))
    return z


def zvuk(govor, rad, paket=None, broj=None, ispis=print):
    """govornici.py kao kod Marka na govor.wav snimke → RAD/govornici.json (+ sekunde, RAM). S `paket` provjeri da
    je referenca ista kao u paketu (ista snimka; inače mjerenje na transkriptu paketa nema smisla)."""
    import mjerenje_govornika as MG
    govor, rad = Path(govor), Path(rad)
    if paket:
        provjeri_istu_snimku(json.loads((govor / "referenca.json").read_text(encoding="utf-8")), paket)
    proj = MG.napravi_projekt(govor, rad / "projekt")
    gov, sek, ram = MG.pokreni(proj)
    gov["mjerenje"] = {"sekundi": round(sek, 1), "ram_mb": ram, "snimka": govor.name}
    rad.mkdir(parents=True, exist_ok=True)
    (rad / "govornici.json").write_text(json.dumps(gov, ensure_ascii=False), encoding="utf-8")
    ispis(f"{govor.name}: govornici.py {sek:.0f} s, {len(gov['govornici'])} govornika, "
          f"{len(gov['odsjecci'])} odsječaka", flush=True)
    return gov


def provjeri_istu_snimku(ref, paket, tol=0.05):
    data = json.loads(__import__("gzip").decompress(Path(paket).read_bytes()).decode("utf-8"))
    for ime, d in data.items():
        a, b = ref.get("govori") or [], d["referenca"].get("govori") or []
        if len(a) != len(b) or any(abs(x["s"] - y["s"]) > tol or abs(x["e"] - y["e"]) > tol or _g_ref(x) != _g_ref(y)
                                   for x, y in zip(a, b)):
            raise SystemExit(f"snimka nije ista kao u paketu {Path(paket).name} ({ime}): govori se razlikuju")
    return True


def mjeri_paket(paket, ocjene=(), bez=RUPE, broj=10, ispis=print, zvuk_gov=None):
    """`zvuk_gov` (M23.4b2) = pravi govornici.json iste snimke → varijanta `iz_zvuka` + `granice`."""
    with tempfile.TemporaryDirectory() as tmp:
        out = {}
        for rad in M.uvoz(paket, tmp):
            ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
            var = {"bez_govornika": None, "iz_reference": govornici_iz_reference(ref),
                   f"rupe_{int(bez * 100)}": govornici_iz_reference(ref, bez)}
            z = {"prijedlozi": {}, "agenti": {}}
            if zvuk_gov:
                var["iz_zvuka"] = zvuk_gov
                words = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
                z["granice"] = {ime: granice(ref, words, g["odsjecci"]) for ime, g in
                                (("iz_reference", var["iz_reference"]), (f"rupe_{int(bez * 100)}", var[f"rupe_{int(bez * 100)}"]),
                                 ("iz_zvuka", zvuk_gov))}
                gz = z["granice"]["iz_zvuka"]
                ispis(f"{rad.name} iz_zvuka: promjene govornika pogođene {gz['pogodjeno_govori']} / {gz['promjena']} "
                      f"(odsječci {gz['pogodjeno_odsjecci']}), lažne {gz['lazne_govori']}, uzroci {gz['uzroci']}; "
                      f"rečenice bez govornika {gz['bez_govornika']} / {gz['recenica']}, točne {gz['tocne']}; "
                      f"govornika {gz['govornika']} (zastupnika {gz['zastupnika']})", flush=True)
            for ime, gov in var.items():
                r = M.predlozi_na_kopiji(rad, None, None, broj, gov)
                po = r["po_pravilu"]
                z["prijedlozi"][ime] = {"objavljivo": r["objavljivo"], "isjecaka": r["isjecaka"],
                                        "preko": po.get("teme", 0), "po_pravilu": po,
                                        "isjecci": [{k: x.get(k) for k in ("od", "do", "pogreske", "pocetak_teksta")}
                                                    for x in r["isjecci"]]}
                ispis(f"{rad.name} {ime}: prijedlozi preko dva govora {po.get('teme', 0)} / {r['isjecaka']}, "
                      f"po pravilima {r['objavljivo']} / {r['isjecaka']}", flush=True)
            for f in ocjene:
                o = json.loads(Path(f).read_text(encoding="utf-8"))
                for ime in ("iz_reference", f"rupe_{int(bez * 100)}") + (("iz_zvuka",) if zvuk_gov else ()):
                    k = claudeovi(rad, o, var[ime])
                    z["agenti"].setdefault(o.get("ime") or Path(f).stem, {})[ime] = k
                    ispis(f"   {o.get('ime')} {ime}: Claudeovih preko dva govora {k['preko']} / {k['isjecaka']} "
                          f"(≥ 7: {k['preko_visoko']}), provjeri upozori {k['upozoreno']} (≥ 7: {k['upozoreno_visoko']}),"
                          f" lažno {k['lazno']}", flush=True)
            out[rad.name] = z
    return out


def tablica(rez):
    L = ["## M23.4b1 / M23.4b2: isječak preko dva govora", ""]
    if any(z.get("granice") for z in rez.values()):
        L += [f"| snimka | govornici | promjene pogođene (± {TOL_S:g} s): odsječci / isjecci.py | lažne (u minuti) | "
              "promašene: zašto | rečenice bez govornika | rečenice točne | govornika / zastupnika |",
              "|---|---|---|---|---|---|---|---|"]
        for snimka, z in rez.items():
            for ime, g in (z.get("granice") or {}).items():
                uz = ", ".join(f"{k} {v}" for k, v in sorted(g["uzroci"].items(), key=lambda x: -x[1])) or "—"
                L.append(f"| {snimka} | {ime} | {g['pogodjeno_odsjecci']} / {g['pogodjeno_govori']} od {g['promjena']} | "
                         f"{g['lazne_govori']} ({g['lazne_govori_min']:g}) | {uz} | {g['bez_govornika']} / {g['recenica']} | "
                         f"{g['tocne']} / {g['recenica']} | {g['govornika']} / {g['zastupnika']} |")
        L.append("")
    L += ["| snimka | govornici | prijedlozi preko dva govora | po pravilima |", "|---|---|---|---|"]
    for snimka, z in rez.items():
        for ime, p in z["prijedlozi"].items():
            L.append(f"| {snimka} | {ime} | {p['preko']} / {p['isjecaka']} | {p['objavljivo']} / {p['isjecaka']} |")
    L += ["", "| snimka | agent | govornici | Claudeovih preko dva govora (≥ 7) | provjeri upozori (≥ 7) | lažno |",
          "|---|---|---|---|---|---|"]
    for snimka, z in rez.items():
        for ag, v in z["agenti"].items():
            for ime, k in v.items():
                L.append(f"| {snimka} | {ag} | {ime} | {k['preko']} ({k['preko_visoko']}) | {k['upozoreno']} "
                         f"({k['upozoreno_visoko']}) | {k['lazno']} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("mjeri")
    p.add_argument("paket", nargs="+")
    p.add_argument("--ocjene", nargs="*", default=[])
    p.add_argument("--bez", type=float, default=RUPE)
    p.add_argument("--json")
    p.add_argument("--govornici", nargs="*", default=[], help="M23.4b2: pravi govornici.json, po jedan za PAKET")
    p = sub.add_parser("zvuk", help="M23.4b2: govornici.py na govor.wav snimke → RAD/govornici.json")
    p.add_argument("govor")
    p.add_argument("rad")
    p.add_argument("--paket")
    a = ap.parse_args(argv)
    if a.cmd == "zvuk":
        zvuk(a.govor, a.rad, a.paket)
        return
    if a.govornici and len(a.govornici) != len(a.paket):
        ap.error("--govornici: po jedan govornici.json za svaki PAKET")
    rez = {}
    for i, pk in enumerate(a.paket):
        zg = json.loads(Path(a.govornici[i]).read_text(encoding="utf-8")) if a.govornici else None
        rez.update(mjeri_paket(pk, a.ocjene, a.bez, zvuk_gov=zg))
    print()
    print(tablica(rez))
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
