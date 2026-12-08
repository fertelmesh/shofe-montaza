"""M11.1e: pristranost od rječnika u whisperovu upitu — riječi iz rječnika koje nisu izgovorene.

transcribe.py whisperu daje početni upit iz rječnika (rjecnik.txt: Marko Fertelmeš, Kutina, SF klima, Sunčani
put, …). Na nejasnom zvuku whisper riječ iz upita zna napisati umjesto izgovorene („kućne mačke" → „Kutine
mačke") ili cijeli upit prepisati u tekst („Saturno Fertelmeš, Kutina, SF klima uređercu je jedinstvena
kultura"). Reelovi iz `pokusaji.yml` su FLEURS hr: nijedan pojam iz rjecnik.txt ondje nije izgovoren, pa je
svaka riječ transkripta koja sliči pojmu (ista riječ ili isti korijen + nastavak), a nema je u referenci reela,
pristranost od upita. Uz svaku: sigurnost riječi, uzimanje (zadržano / pokušaj) i ostaje li u videu.

  python tests/mjerenje_upita.py rad RAD [RAD ...] [--naslov T] [--json DAT]    nakon mjerenje_pokusaja.py mjeri
  python tests/mjerenje_upita.py paketi PAKET.json.gz [...]                       stari paketi iz logova CI-ja
"""
import argparse
import gzip
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

NASTAVAK_NAJVISE = 4   # „Kutine", „Kutinom", „Fertelmeša": korijen pojma + do 4 slova


def _n(w):
    """Mala slova, bez kvačica i interpunkcije („Fertelmeš," → „fertelmes")."""
    w = unicodedata.normalize("NFD", str(w).lower())
    w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w]", "", w)


def pojmovi(termini=None):
    """Riječi pojmova iz rječnika (rjecnik.txt) → {riječ: pojam}; riječi kraće od 2 slova i česte kratke riječi
    („put" iz „Sunčani put") ne vrijede — „put" je obična hrvatska riječ."""
    if termini is None:
        import rjecnik
        termini = rjecnik.base_terms()
    out = {}
    for t in termini:
        for x in t.split():
            k = _n(x)
            if len(k) >= 2 and k not in ("put", "i", "u", "na"):
                out.setdefault(k, t)
    return out


def _korijen(k):
    """„kutina" → „kutin" (Kutine, Kutinom; ne „kutija"), „marko" → „mark", „fertelmes" → „fertelme"."""
    return k if len(k) <= 4 else k[:-1]


def pojam_rijeci(w, rjecnik_rijeci):
    """Pojam iz rječnika kojem riječ pripada (ista kratka riječ, ili korijen + nastavak) ili None."""
    x = _n(w)
    if not x:
        return None
    for k, t in rjecnik_rijeci.items():
        if len(k) <= 4:
            if x == k:
                return t
        else:
            kor = _korijen(k)
            if x.startswith(kor) and len(x) - len(kor) <= NASTAVAK_NAJVISE:
                return t
    return None


def _uzimanje(t, uzimanja):
    for u in uzimanja:
        if u["s"] - 0.05 <= t <= u["e"] + 0.05:
            return u.get("uloga")
    return None


def nadji(words, ref, rjecnik_rijeci=None, rasponi=None):
    """Riječi transkripta koje pripadaju pojmu iz rječnika, a nema ih u referenci reela.
    `rasponi` [(od, do)] = što ostaje u videu (render.build_cuts); None = ne zna se. → [dict]"""
    rr = rjecnik_rijeci if rjecnik_rijeci is not None else pojmovi()
    uz = ref.get("uzimanja") or []
    u_ref = {pojam_rijeci(x, rr) for u in uz for x in str(u.get("recenica", "")).split()} - {None}
    out = []
    for i, w in enumerate(words):
        t = pojam_rijeci(w["w"], rr)
        if not t or t in u_ref:
            continue
        sred = (w["s"] + w["e"]) / 2
        d = {"w": w["w"], "pojam": t, "s": round(w["s"], 2), "p": round(w.get("p", 1.0), 2),
             "uzimanje": _uzimanje(sred, uz) or "izvan",
             "kontekst": " ".join(x["w"] for x in words[max(0, i - 4):i + 5])}
        if rasponi is not None:
            d["u_videu"] = any(a <= sred <= b for a, b in rasponi)
        out.append(d)
    return out


def mjesta(nalazi):
    """Susjedne riječi (≤ 3 s) iste pojave → jedno mjesto (prepisan upit = više riječi zaredom)."""
    out = []
    for n in sorted(nalazi, key=lambda x: x["s"]):
        if out and n["s"] - out[-1][-1]["s"] <= 3.0:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def ocijeni_rad(rad):
    import mjerenje_pokusaja as mp
    rad = Path(rad)
    proj = rad / "projekt"
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    words = tr.get("words") or []
    rasponi = None
    e = proj / "edit.json"
    if e.exists() and words:
        rasponi = mp.zadrzani_rasponi(words, json.loads(e.read_text(encoding="utf-8")), ref["trajanje"])
    return {"ime": rad.name, "minuta": round(ref["trajanje"] / 60, 2), "rijeci": len(words),
            "upit": (tr.get("obrada") or {}).get("upit") or "", "nalazi": nadji(words, ref, rasponi=rasponi)}


def ocijeni_paket(paket):
    data = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    out = []
    for ime, d in data.items():
        words = [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in d["words"]]
        ref = d["referenca"]
        out.append({"ime": f"{Path(paket).name.split('.')[0]}/{ime}", "minuta": round(ref["trajanje"] / 60, 2),
                    "rijeci": len(words), "upit": (d.get("obrada") or {}).get("upit") or "",
                    "nalazi": nadji(words, ref)})
    return out


def tablica(rez, naslov="Riječi iz rječnika koje nisu izgovorene (M11.1e)"):
    minuta = sum(r["minuta"] for r in rez)
    sva = [(r["ime"], m) for r in rez for m in mjesta(r["nalazi"])]
    rijeci = sum(len(r["nalazi"]) for r in rez)
    u_videu = [x for x in sva if any(n.get("u_videu") for n in x[1])]
    redci = [f"### {naslov}", "",
             f"{len(rez)} reelova, {minuta:.1f} min · **{len(sva)} mjesta, {rijeci} riječi** iz rječnika koje nisu "
             f"izgovorene" + (f" · u videu (titlu): **{len(u_videu)}**" if any("u_videu" in n for r in rez
                                                                             for n in r["nalazi"]) else ""), ""]
    if sva:
        redci += ["| reel | vrijeme | riječi | pojam | sigurnost | uzimanje | u videu | kontekst |",
                  "|---|---|---|---|---|---|---|---|"]
        for ime, m in sva:
            uv = {True: "da", False: "ne"}.get(any(n.get("u_videu") for n in m) if "u_videu" in m[0] else None, "?")
            redci.append(f"| {ime} | {m[0]['s']:.1f} s | {' '.join(n['w'] for n in m)} | "
                         f"{', '.join(sorted({n['pojam'] for n in m}))} | {min(n['p'] for n in m):.2f} | "
                         f"{m[0]['uzimanje']} | {uv} | {m[0]['kontekst']} |")
    return "\n".join(redci) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rad")
    r.add_argument("rad", nargs="+")
    r.add_argument("--naslov", default="Riječi iz rječnika koje nisu izgovorene (M11.1e)")
    r.add_argument("--json")
    p = sub.add_parser("paketi")
    p.add_argument("paket", nargs="+")
    p.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "rad":
        rez = [ocijeni_rad(x) for x in a.rad if (Path(x) / "projekt" / "transcript.json").exists()]
        print(tablica(rez, a.naslov))
    else:
        rez = [x for p in a.paket for x in ocijeni_paket(p)]
        print(tablica(rez, "Riječi iz rječnika u starim paketima"))
    if a.json:
        Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    return rez


if __name__ == "__main__":
    main()
