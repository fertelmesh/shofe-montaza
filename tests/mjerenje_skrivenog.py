"""M25.3b: popravak „preduge riječi” (transcribe.popravi_skriveno) — koliko zamjena pomaže, a koliko kvari.

Svaka odluka je u transcript.json → obrada.skriveno.popis: {od, do, staro, novo ([[w, s, e, p]]), govora (s govora po
VAD-u bez ruba), sigurnost (najmanji avg_logprob), odluka}. Za svaku zamjenu računa se broj krivih riječi (Levenshtein)
u uzimanjima koja dio dira — jednom s novim riječima, jednom sa starom (predugom) riječi na istom mjestu. Referenca
je tekst uzimanja iz make_pokusaji.py; kod lažnog početka samo izgovoreni udio rečenice.

  python tests/mjerenje_skrivenog.py tablica RAD [RAD ...] [--json DAT]    odluke proizvoda, pomaže / kvari / isto
  python tests/mjerenje_skrivenog.py paketi PAKET.json.gz [...]            isto iz paketa (mjerenje_pokusaja.izvoz)
  python tests/mjerenje_skrivenog.py izlog LOG IZLAZ_MAPA                  paketi iz loga pokusaji.yml (tišina, buka)
"""
import argparse
import base64
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_transkripcije as mt  # noqa: E402

DIRA_S = 0.1     # uzimanje se računa ako ga dio dira barem ovoliko


def _w(x):
    return {"w": x[0], "s": x[1], "e": x[2], "p": x[3] if len(x) > 3 else 1.0}


def _sred(w):
    return (w["s"] + w["e"]) / 2


def vrati_staro(words, z):
    """Transkript kao da zamjene `z` nije bilo: riječi iz dijela van, stara riječ natrag."""
    out = [w for w in words if not z["od"] <= _sred(w) <= z["do"]] + [_w(x) for x in z["staro"]]
    return sorted(out, key=lambda w: (w["s"], w["e"]))


def tekst_uzimanja(u):
    """Izgovorene riječi uzimanja (lažni početak: prvi `udio` rečenice)."""
    r = mt.normaliziraj(u.get("recenica") or u.get("t") or "")
    return r[:max(1, round(len(r) * u.get("udio", 1.0)))] if u.get("oblik") == "pocetak" else r


def krivih(words, ref, od, do):
    """(krivih riječi, riječi reference) u uzimanjima koja dio [od, do] dira."""
    uz = [u for u in ref["uzimanja"] if min(do, u["e"]) - max(od, u["s"]) >= DIRA_S]
    a, b = min([od] + [u["s"] for u in uz]), max([do] + [u["e"] for u in uz])
    r = [x for u in uz for x in tekst_uzimanja(u)]
    h = [x for w in words if a <= _sred(w) <= b for x in mt.normaliziraj(w["w"])]
    return mt.udaljenost(r, h), len(r)


def ocijeni(words, popis, ref):
    """Popis zamjena s poljima krivih_staro, krivih_novo, ocjena (pomaže / kvari / isto)."""
    out = []
    for z in popis or []:
        if z.get("odluka") != "zamijenjeno":
            continue
        novo, _ = krivih(words, ref, z["od"], z["do"])
        staro, _ = krivih(vrati_staro(words, z), ref, z["od"], z["do"])
        out.append(dict(z, krivih_staro=staro, krivih_novo=novo,
                        ocjena="pomaže" if novo < staro else "kvari" if novo > staro else "isto"))
    return out


def primijeni(words, popis, pravilo):
    """Transkript kakav bi bio s pravilom(z) → bool; odbijena zamjena nosi i drugi krug unutar sebe."""
    odb = []
    for z in popis or []:
        if z.get("odluka") != "zamijenjeno" or any(a <= z["od"] and z["do"] <= b for a, b in odb):
            continue
        if not pravilo(z):
            words = vrati_staro(words, z)
            odb.append((z["od"], z["do"]))
    return words


def ukupno_krivih(words, ref):
    r = [x for u in ref["uzimanja"] for x in tekst_uzimanja(u)]
    return mt.udaljenost(r, [x for w in words for x in mt.normaliziraj(w["w"])]), len(r)


def ucitaj_rad(rad):
    rad = Path(rad)
    t = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    return {"ime": rad.name, "referenca": json.loads((rad / "referenca.json").read_text(encoding="utf-8")),
            "words": t.get("words") or [], "popis": ((t.get("obrada") or {}).get("skriveno") or {}).get("popis") or []}


def ucitaj_paket(put):
    d = json.loads(gzip.decompress(Path(put).read_bytes()).decode("utf-8"))
    return [{"ime": f"{Path(put).name.split('.')[0]}/{k}", "referenca": x["referenca"],
             "words": [_w(w) for w in x["words"]],
             "popis": ((x.get("obrada") or {}).get("skriveno") or {}).get("popis") or []} for k, x in d.items()]


def paketi_iz_loga(log, mapa):
    """Base64 paketi između oznaka u logu pokusaji.yml → mapa/tisina.json.gz, mapa/buka.json.gz."""
    mapa, out = Path(mapa), []
    mapa.mkdir(parents=True, exist_ok=True)
    redci = [r.split(" ", 1)[-1].strip() for r in Path(log).read_text(encoding="utf-8", errors="replace").splitlines()]
    for ime, oznaka in (("tisina", "PAKET"), ("buka", "PAKET BUKA")):
        if f"=== {oznaka} POCETAK ===" in redci:
            i = redci.index(f"=== {oznaka} POCETAK ===")
            j = redci.index(f"=== {oznaka} KRAJ ===", i)
            p = mapa / f"{ime}.json.gz"
            p.write_bytes(base64.b64decode("".join(redci[i + 1:j])))
            out.append(p)
    return out


def _rijeci(xs):
    return " ".join(f"{x[0]}" + (f" ({x[3]:.2f})" if len(x) > 3 else "") for x in xs)


def tablica(skup):
    sve = [dict(z, reel=r["ime"]) for r in skup for z in ocijeni(r["words"], r["popis"], r["referenca"])]
    odl = {}
    for r in skup:
        for z in r["popis"]:
            odl[z["odluka"]] = odl.get(z["odluka"], 0) + 1
    n = {o: sum(z["ocjena"] == o for z in sve) for o in ("pomaže", "kvari", "isto")}
    redci = ["", "### Preduge riječi (M25.3b): pomaže li zamjena", "",
             "Odluke: " + (", ".join(f"{k} {v}" for k, v in sorted(odl.items())) or "nijedna preduga riječ") + ".",
             f"**Zamijenjeno {len(sve)}: pomaže {n['pomaže']}, kvari {n['kvari']}, isto {n['isto']}**; krivih riječi "
             f"u tim uzimanjima {sum(z['krivih_staro'] for z in sve)} → {sum(z['krivih_novo'] for z in sve)}.", ""]
    for z in sorted(sve, key=lambda z: (z["krivih_staro"] - z["krivih_novo"], z["reel"], z["od"])):
        sg = "–" if z.get("sigurnost") is None else f"{z['sigurnost']:.2f}"
        redci.append(f"- {z['reel']} {z['od']:.2f}–{z['do']:.2f} s (govora {z.get('govora', 0):.2f} s, sigurnost {sg}): "
                     f"„{_rijeci(z['staro'])}” → „{_rijeci(z['novo'])}” · krivih {z['krivih_staro']} → "
                     f"{z['krivih_novo']} · {'**kvari**' if z['ocjena'] == 'kvari' else z['ocjena']}")
    return "\n".join(redci), sve


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("naredba", choices=("tablica", "paketi", "izlog"))
    ap.add_argument("ulazi", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if a.naredba == "izlog":
        for p in paketi_iz_loga(a.ulazi[0], a.ulazi[1]):
            print(p)
        return 0
    if a.naredba == "tablica":
        skup = [ucitaj_rad(r) for r in a.ulazi if (Path(r) / "projekt" / "transcript.json").exists()]
    else:
        skup = [x for p in a.ulazi for x in ucitaj_paket(p)]
    txt, sve = tablica(skup)
    print(txt)
    if a.json:
        Path(a.json).write_text(json.dumps(sve, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
