"""M23.4b3d: jesu li riječi `[čuo samo Parakeet: …]` (M20.3a, `slusatelj.popuni_rupe`) lošije od whisperovih — treba
li ocjena isječka kazniti odsječak s puno takvih riječi?

  python tests/culo_samo.py [PAKET ...]      (zadano: svi paketi u tests/fixtures/pokusaji_buka/)

Paketi pokušaja (`pokusaji.yml`, reelovi FLEURS hr + buka auta, whisper + Parakeet kao drugi slušatelj) nose
`obrada.drugi_rupe.popis` — svaku stanku whispera u koju su ušle samo Parakeetove riječi — i referencu s
vremenima uzimanja. Za svaku stanku: koliko njezinih riječi ima u rečenici koja se tada stvarno govori (meka
usporedba kao `mjerenje_pokusaja.ocijeni_kratke`), je li to pokušaj (plan.py ga ionako izreže) ili zadržani
govor, i bi li je današnji Shofe uopće uzeo (najsigurnija Parakeetova riječ ≥ `slusatelj.RUPA_P`, 0.99.74).
Usporedba: whisperove riječi istih reelova izvan tih stanki, istom mjerom.

Zašto samo reelovi: drugi slušatelj radi samo uz whisper na snimci < 5 min (`slusatelj.treba`); epizoda iz koje
se rade isječci (≥ 5 min) ide Parakeetom (`transcribe.odaberi_motor`) i oznake `izvor` nema.
"""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import mjerenje_pokusaja as mp  # noqa: E402
import slusatelj  # noqa: E402

mt = mp.mt
PAKETI = ROOT / "tests" / "fixtures" / "pokusaji_buka"


def ucitaj(put):
    put = Path(put)
    op = gzip.open if put.suffix == ".gz" else open
    with op(put, "rt", encoding="utf-8") as f:
        return json.load(f)


def _w(w):
    """Riječ paketa: lista [w, s, e, p] ili dict."""
    if isinstance(w, dict):
        return w.get("w", ""), float(w["s"]), float(w["e"]), w.get("p")
    return w[0], float(w[1]), float(w[2]), (w[3] if len(w) > 3 else None)


def _ref_tokeni(ref, a, b):
    uz = [u for u in ref["uzimanja"] if u["s"] < b and a < u["e"]]
    return uz, [x for u in uz for x in mt.normaliziraj(u.get("recenica") or u.get("t") or "")]


def _u_recenici(tokeni, refr):
    return sum(any(mp._isti(t, x) for x in refr) for t in tokeni)


def rupe(reel):
    """Stanke whispera s riječima samo drugog slušatelja u jednom reelu paketa → [dict]."""
    ref = reel["referenca"]
    dr = (reel.get("obrada") or {}).get("drugi_rupe") or {}
    drugi = [_w(w) for w in ((reel.get("drugi") or {}).get("words") or [])]
    out = []
    for z in dr.get("popis") or []:
        a, b = float(z["od"]), float(z["do"])
        tok = mt.normaliziraj(z.get("tekst") or "")
        uz, refr = _ref_tokeni(ref, a, b)
        ps = [p for (w, s, e, p) in drugi if s >= a - slusatelj.RUPA_RUB and e <= b + slusatelj.RUPA_RUB
              and p is not None]
        out.append({"od": a, "do": b, "tekst": z.get("tekst") or "", "rijeci": len(tok),
                    "u_recenici": _u_recenici(tok, refr),
                    "uloga": "/".join(dict.fromkeys(u["uloga"] for u in uz)) or "stanka",
                    "najsigurnija": max(ps) if ps else None,
                    "danas": (max(ps) >= slusatelj.RUPA_P) if ps else True})
    return out


def whisper(reel):
    """(riječi, u rečenici) whisperovih riječi izvan stanki drugog slušatelja."""
    ref = reel["referenca"]
    gaps = [(float(z["od"]), float(z["do"]))
            for z in (((reel.get("obrada") or {}).get("drugi_rupe") or {}).get("popis") or [])]
    n = ok = 0
    for w in reel.get("words") or []:
        t, s, e, _ = _w(w)
        if any(a <= s and e <= b for a, b in gaps):
            continue
        _, refr = _ref_tokeni(ref, s, e)
        for tk in mt.normaliziraj(t):
            n += 1
            ok += any(mp._isti(tk, x) for x in refr)
    return n, ok


def paketi(mapa=PAKETI):
    """Svi paketi pokušaja (bez dvostrukih)."""
    return sorted({p.resolve() for p in Path(mapa).rglob("paket_*.json.gz")})


def mjeri(putovi):
    """→ {"paketi": [{ime, rupa, rijeci, u_recenici, pokusaj_rijeci, whisper, whisper_ok, rupe}], "ukupno": {...}}"""
    redovi = []
    for put in putovi:
        d = ucitaj(put)
        r = {"ime": Path(put).relative_to(PAKETI).as_posix() if PAKETI in Path(put).parents else Path(put).name,
             "rupe": [], "whisper": 0, "whisper_ok": 0}
        for ime, reel in d.items():
            for z in rupe(reel):
                r["rupe"].append(dict(z, reel=ime))
            n, ok = whisper(reel)
            r["whisper"] += n
            r["whisper_ok"] += ok
        redovi.append(r)
    uk = {"rupa": 0, "rijeci": 0, "u_recenici": 0, "u_pokusaju": 0, "whisper": 0, "whisper_ok": 0,
          "odbacene_danas": 0}
    for r in redovi:
        uk["whisper"] += r["whisper"]
        uk["whisper_ok"] += r["whisper_ok"]
        for z in r["rupe"]:
            if not z["danas"]:
                uk["odbacene_danas"] += 1
                continue
            uk["rupa"] += 1
            uk["rijeci"] += z["rijeci"]
            uk["u_recenici"] += z["u_recenici"]
            uk["u_pokusaju"] += "pokusaj" in z["uloga"]
    return {"paketi": redovi, "ukupno": uk}


def _pc(a, b):
    return f"{100.0 * a / b:.0f} %" if b else "—"


def tablica(rez):
    red = ["| paket | stanki | riječi samo drugog | u izgovorenoj rečenici | od toga pokušaj | whisper u rečenici |",
           "|---|---|---|---|---|---|"]
    for r in rez["paketi"]:
        zz = [z for z in r["rupe"] if z["danas"]]
        n = sum(z["rijeci"] for z in zz)
        ok = sum(z["u_recenici"] for z in zz)
        red.append(f"| {r['ime']} | {len(zz)} | {n} | {ok} ({_pc(ok, n)}) | "
                   f"{sum('pokusaj' in z['uloga'] for z in zz)} | {_pc(r['whisper_ok'], r['whisper'])} |")
    u = rez["ukupno"]
    red.append(f"| **ukupno** | {u['rupa']} | {u['rijeci']} | {u['u_recenici']} ({_pc(u['u_recenici'], u['rijeci'])})"
               f" | {u['u_pokusaju']} | {_pc(u['whisper_ok'], u['whisper'])} |")
    if u["odbacene_danas"]:
        red.append(f"\nStanki koje današnji Shofe ne bi uzeo (najsigurnija riječ < {slusatelj.RUPA_P:g}, glazba s "
                   f"radija, M22.3b): {u['odbacene_danas']} — nisu u tablici.")
    return "\n".join(red)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    putovi = [Path(a) for a in argv] or paketi()
    rez = mjeri(putovi)
    print(tablica(rez))
    return 0


if __name__ == "__main__":
    sys.exit(main())
