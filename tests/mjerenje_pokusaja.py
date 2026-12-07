"""M10.1a: mjeri koliko ponovljenih pokušaja Shofe sam izbaci na PRAVOM govoru (reel iz tests/make_pokusaji.py).

Put je isti kao kod Marka: pravi transcribe.py (zadano, `--motor auto` → za reel whisper turbo) i pravi plan.py
(`is_retake`), a što ostaje u videu računa render.build_cuts — isti rezovi kao u gotovom reelu. Mjeri se po
ZVUKU, ne po riječima: whisper lažni početak ponekad i ne zapiše, pa ga Shofe izreže kao stanku — i to je dobro.

Za svako uzimanje iz referenca.json: koliko njegova zvuka ostaje u videu.
  * pokušaj (uloga „pokusaj") je IZBAČEN ako ostane ≤ 25 % zvuka; cilj: ≥ 90 % pokušaja izbačeno;
  * zadržano uzimanje je KRIVO IZBAČENO ako ostane < 50 % zvuka; cilj: ≤ 5 % takvih (izgubljena misao je
    gora od ostavljenog pokušaja — Marko ga vidi i makne jednom rečenicom Claudeu).
Uz to: zašto je pokušaj izbačen (plan.py ga označio / whisper ga nije zapisao pa je otišao sa stankom), zašto je
ostao (isti odsječak kao ponovni početak — stanka kraća od 0,3 s; ili tekst nije prepoznat kao ponavljanje),
po duljini stanke prije ponovnog početka, po vrsti i po tome je li pokušaj drugo čitanje; WER zadržanog teksta
prema scenariju (što bi Marko htio na kraju) i WER kad se ništa ne izbaci.

  python tests/mjerenje_pokusaja.py mjeri REEL RAD [--motor auto]   transcribe.py + plan.py + ocjena
  python tests/mjerenje_pokusaja.py plan RAD [RAD ...]               samo plan.py ponovo na spremljenom transkriptu
                                                                      (brza provjera promjene u plan.py)
  python tests/mjerenje_pokusaja.py tablica RAD [RAD ...] [--json DAT]
  python tests/mjerenje_pokusaja.py izvoz RAD [RAD ...] --izlaz paket.json.gz   transkripti + reference, sažeto
  python tests/mjerenje_pokusaja.py uvoz paket.json.gz RAD                       natrag u RAD/<ime>/ (pa `plan`)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_transkripcije as mt  # noqa: E402

IZBACEN_DO = 0.25       # pokušaj izbačen: ostane najviše 25 % njegova zvuka
KRIVO_ISPOD = 0.50      # zadržano uzimanje krivo izbačeno: ostane manje od pola
OKRNJENO_ISPOD = 0.70   # M10.4: zadržano uzimanje okrnjeno (ostane 50–70 %; cijela misao uz izrezane stanke ≥ 75 %)
CILJ_UHVACENO = 0.90
CILJ_KRIVO = 0.05
STANKE = ((0.0, 0.3, "< 0,3 s"), (0.3, 0.7, "0,3–0,7 s"), (0.7, 99.0, "≥ 0,7 s"))
FPS = 30
DUGA_RIJEC = 1.5        # riječ dulja od 1,5 s: whisper je preko nje razvukao govor koji nije zapisao


# --- pokretanje proizvoda ---------------------------------------------------------------------------------

def _pokreni(argv, ispis=print):
    env = dict(os.environ, PYTHONUTF8="1")
    p = subprocess.run([sys.executable, *argv], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env)
    if p.returncode:
        ispis((p.stdout or "")[-3000:] + (p.stderr or "")[-3000:])
        raise RuntimeError(f"{Path(argv[0]).name} pao (kod {p.returncode})")
    return p.stdout


def transkribiraj(proj, motor="auto", ispis=print):
    """Pravi transcribe.py sa zadanim postavkama proizvoda (reel). → sekundi."""
    t0 = time.perf_counter()
    argv = [str(SCRIPTS / "transcribe.py"), str(proj), "--device", "cpu"]
    if motor and motor != "auto":
        argv += ["--motor", motor]
    out = _pokreni(argv, ispis)
    redci = out.splitlines()
    # SHOFE_DIJAGNOZA=1 (M10.6): što je popravak rupa vidio i čuo — u log, uz zadnje retke
    dijag = [x for x in redci[:-6] if "[rupa]" in x or "[kratka rupa]" in x]
    ispis("\n".join("   " + x for x in dijag + redci[-6:]), flush=True)
    return time.perf_counter() - t0


def planiraj(proj, ispis=print):
    _pokreni([str(SCRIPTS / "plan.py"), str(proj), "--prepisi"], ispis)


# --- ocjena -----------------------------------------------------------------------------------------------

def zadrzani_rasponi(words, edit, trajanje):
    """[(od, do)] izvornog videa koji ostaju u gotovom reelu (isto kao render.py)."""
    import render
    cuts, _, _ = render.build_cuts(words, edit, render.resolve_style(edit), FPS, trajanje)
    return [(c["a"], c["b"]) for c in cuts]


def _preklop(a, b, rasponi):
    return sum(max(0.0, min(b, y) - max(a, x)) for x, y in rasponi)


def _odsjecak(t, segs):
    for s in segs:
        if s["od"] - 1e-3 <= t <= s["do"] + 1e-3:
            return s
    return None


def _stanka(p):
    for lo, hi, ime in STANKE:
        if lo <= p < hi:
            return ime
    return STANKE[-1][2]


def ocijeni(ref, words, edit):
    """→ dict s uzimanjima (ostalo zvuka, razlog) i zbrojevima."""
    rasponi = zadrzani_rasponi(words, edit, ref["trajanje"])
    segs = sorted(edit["odsjecci"], key=lambda s: s["od"])
    mid = [(w["s"] + w["e"]) / 2 for w in words]
    uz = []
    uzimanja = ref["uzimanja"]
    for k, u in enumerate(uzimanja):
        a, b = u["s"], u["e"]
        ostalo = _preklop(a, b, rasponi) / max(1e-6, b - a)
        idx = [i for i, m in enumerate(mid) if a - 0.05 <= m <= b + 0.05]
        moji = [s for s in (_odsjecak(mid[i], segs) for i in idx) if s]
        oznaceni = [s for s in moji if not s.get("zadrzi", True) and "ponovljeno" in (s.get("napomena") or "")]
        o = {"misao": u["misao"], "vrsta": u["vrsta"], "uloga": u["uloga"], "oblik": u.get("oblik"),
             "isto_citanje": u.get("isto_citanje", True), "stanka_prije": u["stanka_prije"],
             "s": a, "e": b, "ostalo": round(ostalo, 3), "rijeci": len(idx),
             "tekst": " ".join(words[i]["w"] for i in idx)}
        if u["uloga"] == "pokusaj":
            o["izbacen"] = ostalo <= IZBACEN_DO
            sljedece = uzimanja[k + 1] if k + 1 < len(uzimanja) else None
            if sljedece and idx:
                # razmak koji whisper ostavi između zadnje riječi pokušaja i prve riječi ponovnog početka
                nj = [i for i, m in enumerate(mid) if sljedece["s"] - 0.05 <= m <= sljedece["e"] + 0.05]
                if nj and nj[0] > idx[-1]:
                    o["razmak_whisper"] = round(words[nj[0]]["s"] - words[idx[-1]]["e"], 3)
            if sljedece:
                # isti sadržaj u ponovnom početku: lažni početak = prvih `udio` govora, cijelo = sve
                ge = sljedece["s"] + (sljedece["e"] - sljedece["s"]) * float(u.get("udio") or 1.0)
                o["glava_ostalo"] = round(_preklop(sljedece["s"], ge, rasponi) / max(1e-6, ge - sljedece["s"]), 3)
                # gledatelj čuje isto dvaput: ostao je pokušaj I početak ponovnog uzimanja
                o["ponovljeno"] = not o["izbacen"] and o["glava_ostalo"] > 0.5
            if o["izbacen"]:
                o["razlog"] = ("plan" if oznaceni else "bez_rijeci" if not idx else "drugo")
            else:
                # ostao: je li u istom odsječku s ponovnim početkom (stanka prekratka ili whisper spojio vremena)?
                isti = False
                if sljedece and idx:
                    nj = [i for i, m in enumerate(mid) if sljedece["s"] - 0.05 <= m <= sljedece["e"] + 0.05]
                    if nj:
                        isti = _odsjecak(mid[idx[-1]], segs) is _odsjecak(mid[nj[0]], segs)
                o["razlog"] = "isti_odsjecak" if isti else "tekst"
                o["odsjecci"] = [f"#{s['id']} {'' if s.get('zadrzi', True) else 'X '}{s['tekst']}"
                                 for s in dict((id(s), s) for s in moji).values()]
                if sljedece:
                    pri = [s for s in segs if s["od"] >= (sljedece["s"] - 0.05)][:1]
                    o["sljedeci"] = [f"#{s['id']} {s['tekst']}" for s in pri]
        else:
            o["krivo"] = ostalo < KRIVO_ISPOD
            o["okrnjeno"] = not o["krivo"] and ostalo < OKRNJENO_ISPOD
            if o["krivo"] or o["okrnjeno"]:
                o["odsjecci"] = [f"#{s['id']} {'' if s.get('zadrzi', True) else 'X '}{s['tekst']}"
                                 f"{'  <- ' + s['napomena'] if s.get('napomena') else ''}"
                                 for s in dict((id(s), s) for s in moji).values()]
        uz.append(o)

    pok = [o for o in uz if o["uloga"] == "pokusaj"]
    zad = [o for o in uz if o["uloga"] == "zadrzi"]
    # M10.1a: whisper često zapiše rečenicu samo jednom, a ponovljeni dio „sakrije" u jednu predugu riječ
    # („no" 22,1–26,4 s) — u transkriptu se ponavljanje ne vidi, u videu se čuje
    duge = [w for w in words if w["e"] - w["s"] > DUGA_RIJEC]
    scenarij = " ".join(r["t"] for r in ref["recenice"])
    zadrzane = [w["w"] for w, m in zip(words, mid) if _preklop(m - 1e-3, m + 1e-3, rasponi) > 0]
    rez = {
        "pokusaja": len(pok), "izbaceno": sum(o["izbacen"] for o in pok),
        "uhvaceno": round(sum(o["izbacen"] for o in pok) / len(pok), 3) if pok else None,
        "zadrzanih": len(zad), "krivo": sum(o["krivo"] for o in zad),
        "krivo_udio": round(sum(o["krivo"] for o in zad) / len(zad), 3) if zad else None,
        "okrnjeno": sum(bool(o.get("okrnjeno")) for o in zad),
        "ostalo_zadrzanih": round(sum(o["ostalo"] for o in zad) / len(zad), 3) if zad else None,
        "razlozi": _brojac(o["razlog"] for o in pok),
        "ponovljeno": sum(bool(o.get("ponovljeno")) for o in pok),
        "dugih_rijeci": len(duge),
        # duga riječ u pokušaju ili u ponovljenom dijelu ponovnog uzimanja (njegovih prvih `udio`)
        "dugih_u_pokusajima": sum(any(_preklop(w["s"], w["e"], [(a, b)]) > 0.3 for a, b in _podrucja_pokusaja(uzimanja))
                                  for w in duge),
        "najdulje_rijeci": [f"{w['w']} {w['s']:.1f}–{w['e']:.1f} s" for w in
                            sorted(duge, key=lambda w: w["s"] - w["e"])[:5]],
        "wer_zadrzano": round(mt.wer(mt.normaliziraj(scenarij), mt.normaliziraj(" ".join(zadrzane))), 4),
        "wer_sve": round(mt.wer(mt.normaliziraj(scenarij), mt.normaliziraj(" ".join(w["w"] for w in words))), 4),
        "uzimanja": uz,
    }
    # stanka PRIJE ponovnog početka = stanka_prije uzimanja iza pokušaja
    for k, o in enumerate(uz):
        if o["uloga"] == "pokusaj" and k + 1 < len(uz):
            o["stanka_iza"] = uz[k + 1]["stanka_prije"]
    rez["po_stanci"] = _po(pok, lambda o: _stanka(o.get("stanka_iza", 1.0)))
    rez["po_vrsti"] = _po(pok, lambda o: o["vrsta"])
    rez["po_razmaku_whispera"] = _po(pok, lambda o: None if o.get("razmak_whisper") is None
                                     else _stanka(o["razmak_whisper"]))
    rez["po_citanju"] = _po(pok, lambda o: "isto čitanje" if o["isto_citanje"] else "drugo čitanje")
    rez["prolazi"] = bool(pok) and rez["uhvaceno"] >= CILJ_UHVACENO and (rez["krivo_udio"] or 0) <= CILJ_KRIVO
    return rez


def _podrucja_pokusaja(uzimanja):
    """[(od, do)]: pokušaj + ponovljeni dio sljedećeg uzimanja (prvih `udio` njegova trajanja)."""
    out = []
    for k, u in enumerate(uzimanja):
        if u["uloga"] == "pokusaj" and k + 1 < len(uzimanja):
            n = uzimanja[k + 1]
            out.append((u["s"], n["s"] + (n["e"] - n["s"]) * float(u.get("udio") or 1.0)))
    return out


def _brojac(it):
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return out


def _po(pok, kljuc):
    out = {}
    for o in pok:
        k = kljuc(o)
        if k is None:
            continue
        d = out.setdefault(k, {"pokusaja": 0, "izbaceno": 0})
        d["pokusaja"] += 1
        d["izbaceno"] += bool(o["izbacen"])
    return out


def ocijeni_rad(rad):
    rad = Path(rad)
    proj = rad / "projekt"
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    return ocijeni(ref, words, edit)


def _spremi(rad, rez):
    (Path(rad) / "pokusaji_mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


def mjeri(reel, rad, motor="auto", transkribiraj=transkribiraj, ispis=print):
    reel, rad = Path(reel), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    shutil.copy(reel / "referenca.json", rad / "referenca.json")
    proj = mt.napravi_projekt(reel, rad / "projekt")
    ispis(f"== {reel.name}: transcribe.py ==", flush=True)
    sekundi = transkribiraj(proj, motor, ispis=ispis)
    planiraj(proj, ispis)
    rez = ocijeni_rad(rad)
    t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    rez.update({"ime": rad.name, "minuta": round(ref["trajanje"] / 60, 2), "sekundi": round(sekundi, 1),
                "motor": (t.get("obrada") or {}).get("motor") or t.get("model"),
                "skriveno": (t.get("obrada") or {}).get("skriveno"),
                "bez_trajanja": (t.get("obrada") or {}).get("bez_trajanja", 0)})
    _spremi(rad, rez)
    ispis(_sazetak(rez), flush=True)
    return rez


def ponovi_plan(rad, ispis=print):
    rad = Path(rad)
    stari = json.loads((rad / "pokusaji_mjerenje.json").read_text(encoding="utf-8")) \
        if (rad / "pokusaji_mjerenje.json").exists() else {}
    planiraj(rad / "projekt", ispis)
    rez = ocijeni_rad(rad)
    for k in ("ime", "minuta", "sekundi", "motor", "skriveno", "bez_trajanja"):
        if k in stari:
            rez[k] = stari[k]
    rez.setdefault("ime", rad.name)
    if rez.get("skriveno") is None:
        t = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))
        rez["skriveno"] = (t.get("obrada") or {}).get("skriveno")
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    rez.setdefault("minuta", round(ref["trajanje"] / 60, 2))
    _spremi(rad, rez)
    ispis(_sazetak(rez), flush=True)
    return rez


def _pc(x):
    return "–" if x is None else f"{100 * x:.0f} %"


def _sazetak(r):
    return (f"{r.get('ime', '?')}: pokušaja izbačeno {r['izbaceno']} / {r['pokusaja']} ({_pc(r['uhvaceno'])}), "
            f"krivo izbačenih misli {r['krivo']} / {r['zadrzanih']}, WER zadržano {_pc(r['wer_zadrzano'])} "
            f"(bez izbacivanja {_pc(r['wer_sve'])}) {'✅' if r['prolazi'] else '❌'}")


def _zbroj(zapisi, polje):
    out = {}
    for z in zapisi:
        for k, d in (z.get(polje) or {}).items():
            o = out.setdefault(k, {"pokusaja": 0, "izbaceno": 0})
            o["pokusaja"] += d["pokusaja"]
            o["izbaceno"] += d["izbaceno"]
    return out


def ukupno(zapisi):
    pok = sum(z["pokusaja"] for z in zapisi)
    izb = sum(z["izbaceno"] for z in zapisi)
    zad = sum(z["zadrzanih"] for z in zapisi)
    kr = sum(z["krivo"] for z in zapisi)
    raz = {}
    for z in zapisi:
        for k, v in z["razlozi"].items():
            raz[k] = raz.get(k, 0) + v
    u = {"pokusaja": pok, "izbaceno": izb, "uhvaceno": round(izb / pok, 3) if pok else None,
         "ponovljeno": sum(z.get("ponovljeno", 0) for z in zapisi),
         "dugih_rijeci": sum(z.get("dugih_rijeci", 0) for z in zapisi),
         "dugih_u_pokusajima": sum(z.get("dugih_u_pokusajima", 0) for z in zapisi),
         "skriveno": _zbroj_skriveno(zapisi),
         "zadrzanih": zad, "krivo": kr, "krivo_udio": round(kr / zad, 3) if zad else None, "razlozi": raz,
         "okrnjeno": sum(z.get("okrnjeno", 0) for z in zapisi),
         "bez_trajanja": sum(z.get("bez_trajanja", 0) for z in zapisi),
         "po_stanci": _zbroj(zapisi, "po_stanci"), "po_vrsti": _zbroj(zapisi, "po_vrsti"),
         "po_razmaku_whispera": _zbroj(zapisi, "po_razmaku_whispera"),
         "po_citanju": _zbroj(zapisi, "po_citanju")}
    u["prolazi"] = bool(pok) and u["uhvaceno"] >= CILJ_UHVACENO and (u["krivo_udio"] or 0) <= CILJ_KRIVO
    return u


def _zbroj_skriveno(zapisi):
    """M10.1b: popravak skrivenog govora iz transcript.json → obrada.skriveno (None ako nijedan reel nema)."""
    st = [z["skriveno"] for z in zapisi if z.get("skriveno")]
    if not st:
        return None
    return {k: sum(x.get(k, 0) for x in st) for k in ("dugih", "zamijenjeno", "rijeci", "odbaceno", "rupa",
                                                       "rupa_rijeci")}


RAZLOZI = {"plan": "plan.py ga označio", "bez_rijeci": "whisper ga nije zapisao (otišao sa stankom)",
           "drugo": "izrezan drugačije", "isti_odsjecak": "ostao: u istom odsječku s ponovnim početkom",
           "tekst": "ostao: tekst nije prepoznat kao ponavljanje"}


def _udjeli(d, red=None):
    kljucevi = red or sorted(d)
    return ", ".join(f"{k} {d[k]['izbaceno']} / {d[k]['pokusaja']}" for k in kljucevi if k in d)


def _okrnjeno(n):
    return f" (+{n} okrnjen{'a' if n == 1 else 'e' if n < 5 else 'ih'})" if n else ""


def tablica(zapisi, primjera=10):
    redci = ["| reel | min | pokušaja | izbačeno | u videu dvaput | krivo izbačenih misli | zvuka misli ostaje | "
             "WER zadržano | WER bez izbacivanja | riječi > 1,5 s (u pokušajima) | whisper | cilj |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        redci.append(f"| {z.get('ime', '?')} | {z.get('minuta', 0):.1f} | {z['pokusaja']} | {z['izbaceno']} "
                     f"({_pc(z['uhvaceno'])}) | {z.get('ponovljeno', '–')} | {z['krivo']} / {z['zadrzanih']}"
                     f"{_okrnjeno(z.get('okrnjeno'))} | "
                     f"{_pc(z['ostalo_zadrzanih'])} | "
                     f"{_pc(z['wer_zadrzano'])} | {_pc(z['wer_sve'])} | {z.get('dugih_rijeci', '–')} "
                     f"({z.get('dugih_u_pokusajima', '–')}) | {z.get('sekundi', 0):.0f} s | "
                     f"{'✅' if z['prolazi'] else '❌'} |")
    u = ukupno(zapisi)
    redci.append(f"| **ukupno** | | {u['pokusaja']} | {u['izbaceno']} ({_pc(u['uhvaceno'])}) | {u['ponovljeno']} | "
                 f"{u['krivo']} / {u['zadrzanih']} ({_pc(u['krivo_udio'])}){_okrnjeno(u['okrnjeno'])} | | | | "
                 f"{u['dugih_rijeci']} "
                 f"({u['dugih_u_pokusajima']}) | | {'✅' if u['prolazi'] else '❌'} |")
    redci += ["", f"Cilj: ≥ {CILJ_UHVACENO:.0%} pokušaja izbačeno (≤ {IZBACEN_DO:.0%} zvuka ostaje), "
                  f"≤ {CILJ_KRIVO:.0%} misli krivo izbačeno (< {KRIVO_ISPOD:.0%} zvuka ostaje).".replace("%", " %"),
              f"Okrnjena misao: ostane {KRIVO_ISPOD:.0%}–{OKRNJENO_ISPOD:.0%} zvuka (npr. bez početka rečenice; "
              "ne ruši cilj, ali se vidi).".replace("%", " %"),
              *([f"Riječi bez trajanja koje ponavljaju susjedni tekst (M10.4, izbacio transcribe.py): "
                 f"{u['bez_trajanja']}."] if u.get("bez_trajanja") else []),
              "„U videu dvaput\": ostao je pokušaj i početak ponovnog uzimanja (gledatelj čuje isto dvaput). "
              "Riječi > 1,5 s: whisper je preko njih razvukao govor koji nije zapisao.",
              *([f"Skriveni govor (M10.1b): preduge riječi u transkripciji {u['skriveno']['dugih']}, ponovno "
                 f"prepisano i zamijenjeno {u['skriveno']['zamijenjeno']} → {u['skriveno']['rijeci']} riječi, "
                 f"odbačeno kao izmišljeno (petlja, ponovljen upit) {u['skriveno'].get('odbaceno', 0)} "
                 "(stupac „riječi > 1,5 s\" = što je ostalo nakon toga). Rupe u ponovno prepisanim dijelovima "
                 f"(M10.1d): {u['skriveno'].get('rupa', 0)} → +{u['skriveno'].get('rupa_rijeci', 0)} riječi."]
                if u.get("skriveno") else []),
              "", "- Razlozi: " + ", ".join(f"{RAZLOZI.get(k, k)} {v}" for k, v in sorted(u["razlozi"].items())),
              "- Po stanci prije ponovnog početka: " + _udjeli(u["po_stanci"], [s[2] for s in STANKE]),
              "- Po razmaku koji whisper ostavi prije ponovnog početka: "
              + _udjeli(u["po_razmaku_whispera"], [s[2] for s in STANKE]),
              "- Po vrsti: " + _udjeli(u["po_vrsti"]),
              "- Po čitanju: " + _udjeli(u["po_citanju"])]
    ostali = [(z.get("ime"), o) for z in zapisi for o in z["uzimanja"] if o["uloga"] == "pokusaj" and not o["izbacen"]]
    if ostali:
        redci += ["", f"Pokušaji koji su ostali (prvih {min(primjera, len(ostali))} od {len(ostali)}):", ""]
        for ime, o in ostali[:primjera]:
            rw = o.get("razmak_whisper")
            redci.append(f"- {ime} misao {o['misao']} ({o['vrsta']}, stanka {o.get('stanka_iza', 0):.2f} s"
                         f"{'' if rw is None else f', u whisperu {rw:.2f} s'}, "
                         f"{RAZLOZI.get(o['razlog'], o['razlog'])}, ostalo {_pc(o['ostalo'])}): "
                         f"{' / '.join(o.get('odsjecci') or ['(bez riječi)'])} → {' / '.join(o.get('sljedeci') or [])}")
    krivi = [(z.get("ime"), o) for z in zapisi for o in z["uzimanja"] if o["uloga"] == "zadrzi" and o.get("krivo")]
    krnji = [(z.get("ime"), o) for z in zapisi for o in z["uzimanja"]
             if o["uloga"] == "zadrzi" and o.get("okrnjeno")]
    if krivi:
        redci += ["", f"Krivo izbačene misli ({len(krivi)}):", ""]
        for ime, o in krivi[:primjera]:
            redci.append(f"- {ime} misao {o['misao']} ({o['vrsta']}, ostalo {_pc(o['ostalo'])}): "
                         f"{' / '.join(o.get('odsjecci') or [])}")
    if krnji:
        redci += ["", f"Okrnjene misli ({len(krnji)}):", ""]
        for ime, o in krnji[:primjera]:
            redci.append(f"- {ime} misao {o['misao']} ({o['vrsta']}, ostalo {_pc(o['ostalo'])}): "
                         f"{' / '.join(o.get('odsjecci') or [])}")
    return "\n".join(redci)


def izvoz(radovi, izlaz):
    """Sažeti paket (gzip JSON) za plan.py bez whispera: {ime: {referenca, words: [[w, s, e, p]]}}.
    CI ga ispiše u log kao base64 (artefakti se iz agentova okruženja ne mogu skinuti)."""
    import gzip
    paket = {}
    for r in radovi:
        r = Path(r)
        t = r / "projekt" / "transcript.json"
        if not t.exists():
            continue
        tr = json.loads(t.read_text(encoding="utf-8"))
        ob = tr.get("obrada") or {}
        paket[r.name] = {"referenca": json.loads((r / "referenca.json").read_text(encoding="utf-8")),
                         "language": tr.get("language"),
                         "obrada": {"motor": ob.get("motor"), "skriveno": ob.get("skriveno"),
                                    "bez_trajanja": ob.get("bez_trajanja", 0)},
                         "words": [[w["w"], w["s"], w["e"], w.get("p", 1.0)] for w in tr.get("words") or []]}
    Path(izlaz).write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    return paket


def uvoz(paket, rad):
    """Paket iz `izvoz` → rad/<ime>/{referenca.json, projekt/transcript.json}; zatim `plan rad/*`."""
    import gzip
    data = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    out = []
    for ime, d in data.items():
        r = Path(rad) / ime
        (r / "projekt").mkdir(parents=True, exist_ok=True)
        (r / "referenca.json").write_text(json.dumps(d["referenca"], ensure_ascii=False), encoding="utf-8")
        words = [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in d["words"]]
        (r / "projekt" / "transcript.json").write_text(
            json.dumps({"language": d.get("language"), "words": words, "obrada": d.get("obrada") or {}},
                       ensure_ascii=False), encoding="utf-8")
        out.append(r)
    return out


def _ucitaj(radovi):
    out = []
    for r in radovi:
        p = Path(r) / "pokusaji_mjerenje.json"
        if p.exists():
            out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("reel")
    m.add_argument("rad")
    m.add_argument("--motor", default="auto")
    p = sub.add_parser("plan")
    p.add_argument("rad", nargs="+")
    t = sub.add_parser("tablica")
    t.add_argument("rad", nargs="+")
    t.add_argument("--json")
    i = sub.add_parser("izvoz")
    i.add_argument("rad", nargs="+")
    i.add_argument("--izlaz", required=True)
    u = sub.add_parser("uvoz")
    u.add_argument("paket")
    u.add_argument("rad")
    a = ap.parse_args(argv)
    if a.cmd == "izvoz":
        print(f"{len(izvoz(a.rad, a.izlaz))} reelova → {a.izlaz}")
    elif a.cmd == "uvoz":
        print("\n".join(str(r) for r in uvoz(a.paket, a.rad)))
    elif a.cmd == "mjeri":
        mjeri(a.reel, a.rad, a.motor)
    elif a.cmd == "plan":
        for r in a.rad:
            ponovi_plan(r)
    else:
        zapisi = _ucitaj(a.rad)
        print(tablica(zapisi))
        if a.json:
            Path(a.json).write_text(json.dumps({"reelovi": [{k: v for k, v in z.items() if k != "uzimanja"}
                                                              for z in zapisi], "ukupno": ukupno(zapisi) if zapisi
                                                             else None}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
