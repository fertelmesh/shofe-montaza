"""M23.4b1: isječak preko dva govora — koliko prijedloga i Claudeovih isječaka ide s govora jednog zastupnika na govor
drugoga, i što s time napravi isjecci.py kad zna tko govori (govornici.py).

Mjeri se na paketima Sabora (tišina M18.2 i buka auta 10 dB M23.1) bez zvuka, pa su govornici „iz reference”:
svaka rečenica zapisnika (`snimke` u referenci) dobije govornika svog zastupnika (G1, G2 … redom prvog javljanja) —
kao savršen govornici.py. Uz to „rupe”: dio rečenica bez govornika (M18.4: u buci auta ~25 % rečenica ostane bez
govornika), nasumično sa sjemenom.

  python tests/govori_isjecaka.py mjeri PAKET [PAKET …] [--ocjene OCJENE.json …] [--bez 0.25] [--json DAT]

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


def mjeri_paket(paket, ocjene=(), bez=RUPE, broj=10, ispis=print):
    with tempfile.TemporaryDirectory() as tmp:
        out = {}
        for rad in M.uvoz(paket, tmp):
            ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
            var = {"bez_govornika": None, "iz_reference": govornici_iz_reference(ref),
                   f"rupe_{int(bez * 100)}": govornici_iz_reference(ref, bez)}
            z = {"prijedlozi": {}, "agenti": {}}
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
                for ime in ("iz_reference", f"rupe_{int(bez * 100)}"):
                    k = claudeovi(rad, o, var[ime])
                    z["agenti"].setdefault(o.get("ime") or Path(f).stem, {})[ime] = k
                    ispis(f"   {o.get('ime')} {ime}: Claudeovih preko dva govora {k['preko']} / {k['isjecaka']} "
                          f"(≥ 7: {k['preko_visoko']}), provjeri upozori {k['upozoreno']} (≥ 7: {k['upozoreno_visoko']}),"
                          f" lažno {k['lazno']}", flush=True)
            out[rad.name] = z
    return out


def tablica(rez):
    L = ["## M23.4b1: isječak preko dva govora", "",
         "| snimka | govornici | prijedlozi preko dva govora | po pravilima |", "|---|---|---|---|"]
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
    a = ap.parse_args(argv)
    rez = {}
    for pk in a.paket:
        rez.update(mjeri_paket(pk, a.ocjene, a.bez))
    print()
    print(tablica(rez))
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
