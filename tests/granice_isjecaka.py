"""M23.4b3b: popravi li Claude (korak 3 SKILL.md, uputa 0.99.77) granicu isječka koja je pala na lažnu točku u buci?

Za svakog agenta (ocjene_*.json iz `mjerenje_isjecaka.py spremi`) isjecci.py predlozi se pusti iznova na istom
transkriptu s agentovim `teme` / `trenuci` — to su prijedlozi koje je agent dobio prije svojih promjena (isti kod,
isti ulaz → isti K1…K10). Svaki prijedlog se ocijeni po pravilima M12.1a; za one koji počinju ili završavaju usred
rečenice reference uzrok je:
  * lazna_tocka — riječ prije početka (ili zadnja riječ isječka) Shofe vidi kao kraj rečenice, a u zapisniku nije
  * drugo       — granica usred rečenice bez lažne točke (krivo čuta riječ na rubu, interpunkcija koja fali …)
Ishod kod agenta (isti id u njegovu isjecci.json): `popravio` (konačni isječak nema te greške), `ocjena < 7`
(nije za objavu), `ostavio ≥ 7` (greška ostala, a agent ga preporučuje). Uz to Claudeovi isječci (izvor claude) i
svi konačni isječci ≥ 7 s početkom / krajem usred rečenice.

    python tests/granice_isjecaka.py RAD OCJENE.json [OCJENE.json ...] [--json IZLAZ]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_isjecaka as M  # noqa: E402
import sadrzaj  # noqa: E402

GRANICE = ("pocetak", "kraj")


def lazna_tocka(X, i):
    """Riječ `i` transkripta Shofe vidi kao kraj rečenice, a riječ reference s kojom je poravnata nije kraj."""
    W, mapa, rr = X["words"], X["mapa"], X["rr"]
    if i is None or not (0 <= i < len(W)) or not sadrzaj.kraj_recenice(W, i):
        return False
    j = mapa[i]
    return j is not None and not rr[j]["kraj"]


def uzrok(X, c, greska):
    a, b = M.rijeci_isjecka(X["words"], c)
    if a is None:
        return "drugo"
    i = a - 1 if greska == "pocetak" else b
    return "lazna_tocka" if lazna_tocka(X, i) else "drugo"


def rub_teksta(X, c, greska, n=6):
    """„… riječi prije | prve riječi” ili „zadnje riječi | riječi iza …” (transkript)."""
    W = X["words"]
    a, b = M.rijeci_isjecka(W, c)
    if a is None:
        return ""
    k = a if greska == "pocetak" else b + 1
    return (" ".join(w["w"] for w in W[max(0, k - n):k]) + " | " + " ".join(w["w"] for w in W[k:k + n])).strip()


def _ocjena(c):
    o = c.get("ocjena")
    return float(o) if isinstance(o, (int, float)) and not isinstance(o, bool) else None


def analiziraj(rad, ocjene):
    X = M._ucitaj_rad(rad)
    konacni = {c["id"]: c for c in ocjene.get("isjecci") or []}
    predlozeno = M.predlozi_na_kopiji(rad, ocjene.get("teme") or [], ocjene.get("trenuci") or [])
    redovi = []
    for p in predlozeno["isjecci"]:
        gr = [g for g in GRANICE if g in p["pogreske"]]
        if not gr:
            continue
        k = konacni.get(p["id"])
        if k is None or k.get("izvor") == "claude":
            continue
        kc = M.s_izrezima(k)
        ko = M.ocijeni_isjecak(kc, X["words"], X["mapa"], X["rr"])
        oc = _ocjena(k)
        for g in gr:
            if g not in ko["pogreske"]:
                ishod = "popravio"
            elif oc is None or oc < M.UKUS:
                ishod = "ocjena < 7"
            else:
                ishod = "ostavio ≥ 7"
            redovi.append({"id": p["id"], "greska": g, "uzrok": uzrok(X, p, g), "rub": rub_teksta(X, p, g),
                           "ocjena": oc, "ishod": ishod, "pomaknut": (round(p["od"], 2), round(p["do"], 2))
                           != (round(kc["od"], 2), round(kc["do"], 2))})
    # svi konačni isječci (i Claudeovi) s greškom na rubu
    visoko = []
    for c in ocjene.get("isjecci") or []:
        if c.get("status") == "odbacen":
            continue
        kc = M.s_izrezima(c)
        r = M.ocijeni_isjecak(kc, X["words"], X["mapa"], X["rr"])
        for g in GRANICE:
            if g in r["pogreske"]:
                visoko.append({"id": c["id"], "izvor": c.get("izvor") or "shofe", "greska": g, "ocjena": _ocjena(c),
                               "uzrok": uzrok(X, kc, g), "rub": rub_teksta(X, kc, g)})
    pomaknutih = 0
    for p in predlozeno["isjecci"]:
        k = konacni.get(p["id"])
        if k is not None and k.get("izvor") != "claude" and (round(p["od"], 1), round(p["do"], 1)) != (
                round(k["od"], 1), round(k["do"], 1)):
            pomaknutih += 1
    return {"ime": ocjene.get("ime"), "shofe": ocjene.get("shofe"), "prijedloga": predlozeno["isjecaka"],
            "pomaknutih": pomaknutih, "prijedlozi_na_rubu": redovi, "konacni_na_rubu": visoko,
            "lazna_popravljeno": sum(r["uzrok"] == "lazna_tocka" and r["ishod"] == "popravio" for r in redovi),
            "lazna_ukupno": sum(r["uzrok"] == "lazna_tocka" for r in redovi),
            "lazna_ostavio_visoko": sum(r["uzrok"] == "lazna_tocka" and r["ishod"] == "ostavio ≥ 7" for r in redovi),
            "konacni_visoko_na_rubu": sum(v["ocjena"] is not None and v["ocjena"] >= M.UKUS for v in visoko)}


def ispis(rez, out=print):
    for z in rez:
        out(f"\n#### {z['ime']} (Shofe {z['shofe']}): prijedloga {z['prijedloga']}, agent pomaknuo granice "
            f"{z['pomaknutih']}; na lažnoj točki popravio {z['lazna_popravljeno']} / {z['lazna_ukupno']}, "
            f"ostavio ≥ 7: {z['lazna_ostavio_visoko']}; konačnih ≥ 7 usred rečenice: {z['konacni_visoko_na_rubu']}")
        out("| prijedlog | rub | uzrok | ocjena | ishod | tekst na rubu |\n|---|---|---|---|---|---|")
        for r in z["prijedlozi_na_rubu"]:
            out(f"| {r['id']} | {r['greska']} | {r['uzrok']} | {r['ocjena']} | {r['ishod']} | {r['rub']} |")
        if z["konacni_na_rubu"]:
            out("konačni usred rečenice: " + "; ".join(
                f"{v['id']}{' (C)' if v['izvor'] == 'claude' else ''} {v['greska']} {v['ocjena']} {v['uzrok']} „{v['rub']}”"
                for v in z["konacni_na_rubu"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rad")
    ap.add_argument("ocjene", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    rez = [analiziraj(Path(a.rad), json.loads(Path(f).read_text(encoding="utf-8"))) for f in a.ocjene]
    ispis(rez)
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
