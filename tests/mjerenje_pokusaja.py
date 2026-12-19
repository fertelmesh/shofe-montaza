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

  python tests/mjerenje_pokusaja.py mjeri REEL RAD [--motor auto] [--bez-kratkih RAD2]
                                                                      transcribe.py + plan.py + ocjena
      M10.7 (od M10.7b zadano; SHOFE_KRATKE_RUPE=0 isključi): svaka kratka rupa koju je transcribe.py pregledao ocijeni se prema referenci
      (stvaran govor / izmišljeno), a `--bez-kratkih` u RAD2 spremi isti transkript BEZ riječi iz kratkih rupa
      (+ plan.py i ocjena) — usporedba s pokusom i bez njega na istom whisperu (CI nije isti iz pokretanja u
      pokretanje).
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
# M22.3a: duga stanka bez govora (make_pokusaji.py --duge-stanke): riječ čija je sredina u stanci dalje od 0,3 s
# od govora je izmišljena; u gotovom reelu od stanke smije ostati koliko i od obične (dah na rubovima)
RUB_STANKE = 0.3
CILJ_STANKA_OSTAJE = 1.0   # s zvuka iz duge stanke u gotovom reelu, najviše (po stanci)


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
    dijag = [x for x in redci[:-6] if "[rupa]" in x or "[kratka rupa]" in x
             or x.startswith(("Zvuk za prepoznavanje", "Govor u buci"))]   # M20.2b: put „govor u buci”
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
    if ref.get("duge_stanke"):
        rez["stanke"] = ocijeni_stanke(ref["duge_stanke"], words, rasponi)
        # M22.3b: što je u stankama osim buke auta (glazba s radija / motor u leru; make_buka_auta --u-stankama)
        u = ((ref.get("buka") or {}).get("u_stankama") or {}).get("vrsta")
        if u:
            rez["stanke"]["u_stankama"] = u
    return rez


def ocijeni_stanke(stanke, words, rasponi):
    """M22.3a: duge stanke bez govora (samo buka auta) → izmišljene riječi u njima (u prijepisu i u gotovom reelu,
    tj. u titlu) i koliko zvuka stanke ostaje u gotovom reelu."""
    popis = []
    for st in stanke:
        a, b = st["s"] + RUB_STANKE, st["e"] - RUB_STANKE
        u = [w for w in words if a <= (w["s"] + w["e"]) / 2 <= b]
        u_titlu = [w for w in u if _preklop((w["s"] + w["e"]) / 2 - 1e-3, (w["s"] + w["e"]) / 2 + 1e-3, rasponi) > 0]
        popis.append({"misao": st.get("misao"), "s": st["s"], "e": st["e"], "trajanje": round(st["e"] - st["s"], 3),
                      "rijeci": len(u), "u_titlu": len(u_titlu),
                      "tekst": " ".join(w["w"] + ("*" if w.get("izvor") else "") for w in u),
                      "ostalo_s": round(_preklop(st["s"], st["e"], rasponi), 3)})
    return {"stanki": len(popis), "sekundi": round(sum(x["trajanje"] for x in popis), 1),
            "rijeci": sum(x["rijeci"] for x in popis), "u_titlu": sum(x["u_titlu"] for x in popis),
            "ostalo_s": round(sum(x["ostalo_s"] for x in popis), 2),
            "najvise_ostalo_s": round(max((x["ostalo_s"] for x in popis), default=0.0), 2),
            "prolazi": all(x["u_titlu"] == 0 and x["ostalo_s"] <= CILJ_STANKA_OSTAJE for x in popis),
            "popis": popis}


def stanke_ukupno(zapisi):
    """M22.3a: zbroj ocjena dugih stanki → None kad reelovi nemaju dugih stanki."""
    st = [z["stanke"] for z in zapisi if z.get("stanke")]
    if not st:
        return None
    return {"stanki": sum(x["stanki"] for x in st), "sekundi": round(sum(x["sekundi"] for x in st), 1),
            "rijeci": sum(x["rijeci"] for x in st), "u_titlu": sum(x["u_titlu"] for x in st),
            "ostalo_s": round(sum(x["ostalo_s"] for x in st), 2),
            "najvise_ostalo_s": max(x["najvise_ostalo_s"] for x in st),
            "prolazi": all(x["prolazi"] for x in st)}


def tablica_stanki(zapisi, primjera=10):
    """M22.3a: tablica dugih stanki bez govora (prazna lista kad ih nema)."""
    u = stanke_ukupno(zapisi)
    if not u:
        return []
    u_st = sorted({z["stanke"]["u_stankama"] for z in zapisi if (z.get("stanke") or {}).get("u_stankama")})
    redci = ["", "### Duge stanke bez govora (M22.3a)" + (f" — u stankama još: {', '.join(u_st)} (M22.3b)"
                                                          if u_st else ""), "",
             "| reel | stanki | sekundi | izmišljenih riječi | u titlu | ostalo u reelu (s) | najviše po stanci (s) | "
             "cilj |", "|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        x = z.get("stanke")
        if x:
            redci.append(f"| {z.get('ime', '?')} | {x['stanki']} | {x['sekundi']:.0f} | {x['rijeci']} | "
                         f"{x['u_titlu']} | {x['ostalo_s']:.1f} | {x['najvise_ostalo_s']:.1f} | "
                         f"{'✅' if x['prolazi'] else '❌'} |")
    redci.append(f"| **ukupno** | {u['stanki']} | {u['sekundi']:.0f} | {u['rijeci']} | {u['u_titlu']} | "
                 f"{u['ostalo_s']:.1f} | {u['najvise_ostalo_s']:.1f} | {'✅' if u['prolazi'] else '❌'} |")
    redci += ["", f"Cilj: 0 izmišljenih riječi u titlu (sredina riječi u stanci, više od {RUB_STANKE:g} s od "
                  f"govora) i najviše {CILJ_STANKA_OSTAJE:g} s stanke u gotovom reelu po stanci. "
                  "* = riječ drugog slušatelja."]
    izm = [(z.get("ime"), x) for z in zapisi for x in (z.get("stanke") or {}).get("popis", []) if x["rijeci"]]
    if izm:
        redci += ["", f"Riječi u dugim stankama (prvih {min(primjera, len(izm))} od {len(izm)}):", ""]
        for ime, x in izm[:primjera]:
            redci.append(f"- {ime} prije misli {x['misao']} ({x['s']:.1f}–{x['e']:.1f} s, u titlu {x['u_titlu']}): "
                         f"{x['tekst']}")
    return redci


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


# --- M10.7: kratke rupe -------------------------------------------------------------------------------------

def _isti(a, b):
    import difflib
    return a == b or (min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75)


def ocijeni_kratke(popis, ref):
    """Odluke transcribe.py o kratkim rupama (obrada.kratke_rupe.popis) prema referenci: tekst koji je whisper
    čuo je STVARAN ako rupa pada u neko uzimanje i barem pola njegovih riječi ima u rečenici tog uzimanja
    (meka usporedba: „kosimografiju" ≈ „kozmografiju"); inače IZMIŠLJEN (stanka, „Hvala što pratite.").
    → popis s poljima `stvarno` (None kad whisper ništa nije čuo), `misao`, `uloga`."""
    out = []
    for z in popis or []:
        z = dict(z)
        a, b = z["od"], z["do"]
        uz = [u for u in ref["uzimanja"] if u["s"] < b and a < u["e"]]
        z["misao"] = uz[0]["misao"] if uz else None
        z["uloga"] = "/".join(dict.fromkeys(u["uloga"] for u in uz)) or "stanka"
        rijeci = mt.normaliziraj(z.get("culo") or "")
        if not rijeci:
            z["stvarno"] = None
        else:
            refr = [r for u in uz for r in mt.normaliziraj(u.get("recenica") or u.get("t") or "")]
            nadjeno = sum(any(_isti(r, x) for x in refr) for r in rijeci)
            z["stvarno"] = bool(uz) and nadjeno >= 0.5 * len(rijeci)
        out.append(z)
    return out


def ocijeni_izmisljotine(popis, ref):
    """M10.8: odluke transcribe.py o izmišljotinama u prijepisu (obrada.izmisljotine.popis) prema referenci:
    `izreceno` = je li fraza stvarno izgovorena (kao ocijeni_kratke, na tekstu fraze), a kod zamjene
    `zamjena_stvarna` = jesu li nove riječi iz rečenice tog uzimanja."""
    out = []
    for z in popis or []:
        o = ocijeni_kratke([dict(z, culo=z.get("tekst") or "")], ref)[0]
        z = dict(z, misao=o["misao"], uloga=o["uloga"], izreceno=o["stvarno"])
        if z.get("rijeci"):
            z["zamjena_stvarna"] = ocijeni_kratke([dict(z, culo=" ".join(w[0] for w in z["rijeci"]))],
                                                  ref)[0]["stvarno"]
        out.append(z)
    return out


def bez_kratkih(rad, rad2, ispis=print):
    """Kopija rada bez riječi koje je pokus s kratkim rupama dodao (iste riječi, ista vremena) → plan.py, ocjena.
    Tako se pokus uspoređuje s proizvodom na ISTOM whisperovu prijepisu."""
    rad, rad2 = Path(rad), Path(rad2)
    (rad2 / "projekt").mkdir(parents=True, exist_ok=True)
    shutil.copy(rad / "referenca.json", rad2 / "referenca.json")
    for f in (rad / "projekt").iterdir():
        if f.is_file() and f.name not in ("transcript.json", "edit.json", "transcript.txt"):
            shutil.copy(f, rad2 / "projekt" / f.name)
    t = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    kr = (t.get("obrada") or {}).get("kratke_rupe") or {}
    van = {(w, round(s, 3), round(e, 3)) for z in kr.get("popis") or [] for w, s, e in z.get("rijeci") or []}
    t["words"] = [w for w in t.get("words") or [] if (w["w"], round(w["s"], 3), round(w["e"], 3)) not in van]
    (rad2 / "projekt" / "transcript.json").write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    planiraj(rad2 / "projekt", ispis)
    rez = ocijeni_rad(rad2)
    rez.update({"ime": rad.name, "minuta": round(rez.get("minuta") or 0, 2), "maknuto_rijeci": len(van)})
    _spremi(rad2, rez)
    return rez


def bez_drugih(rad, rad2, ispis=print):
    """M20.3a: kopija rada bez riječi koje je drugi slušatelj dodao u stanke whispera ("izvor": "parakeet") →
    plan.py, ocjena. Usporedba s proizvodom na ISTOM prijepisu (kao bez_kratkih)."""
    rad, rad2 = Path(rad), Path(rad2)
    (rad2 / "projekt").mkdir(parents=True, exist_ok=True)
    shutil.copy(rad / "referenca.json", rad2 / "referenca.json")
    for f in (rad / "projekt").iterdir():
        if f.is_file() and f.name not in ("transcript.json", "edit.json", "transcript.txt"):
            shutil.copy(f, rad2 / "projekt" / f.name)
    t = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    n = len(t.get("words") or [])
    t["words"] = [w for w in t.get("words") or [] if w.get("izvor") != "parakeet"]
    (rad2 / "projekt" / "transcript.json").write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    planiraj(rad2 / "projekt", ispis)
    rez = ocijeni_rad(rad2)
    rez.update({"ime": rad.name, "maknuto_rijeci": n - len(t["words"])})
    _spremi(rad2, rez)
    return rez


def drugi_slusatelj_rupe(rad, rez, t, ref, ispis=print):
    """M20.3a: obrada.drugi_rupe → rez["drugi_rupe"] (svaka stanka: je li tekst iz izgovorene rečenice, kao
    ocijeni_kratke) i rez["bez_drugih"] (isti prijepis bez tih riječi, u <rad>_bez_drugih/ pokraj rada)."""
    dr = (t.get("obrada") or {}).get("drugi_rupe")
    if not dr:
        return
    rez["drugi_rupe"] = ocijeni_kratke([dict(z, culo=z.get("tekst") or "") for z in dr.get("popis") or []], ref)
    rad = Path(rad)
    b = bez_drugih(rad, rad.parent.with_name(rad.parent.name + "_bez_drugih") / rad.name, ispis)
    rez["bez_drugih"] = {k: b[k] for k in ("izbaceno", "pokusaja", "krivo", "zadrzanih", "okrnjeno", "ponovljeno",
                                           "wer_zadrzano", "maknuto_rijeci")}


def ocijeni_rad(rad):
    rad = Path(rad)
    proj = rad / "projekt"
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    return ocijeni(ref, words, edit)


def _spremi(rad, rez):
    (Path(rad) / "pokusaji_mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


def mjeri(reel, rad, motor="auto", transkribiraj=transkribiraj, ispis=print, bez=None):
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
    put = put_u_buci(t)
    if put:
        rez["put_u_buci"] = put
    kr = (t.get("obrada") or {}).get("kratke_rupe")
    if kr is not None:
        rez["kratke_rupe"] = ocijeni_kratke(kr.get("popis"), ref)
    izm = (t.get("obrada") or {}).get("izmisljotine")
    if izm:
        rez["izmisljotine"] = ocijeni_izmisljotine(izm.get("popis"), ref)
    drugi_slusatelj_rupe(rad, rez, t, ref, ispis)
    if bez:
        b = bez_kratkih(rad, bez, ispis)
        b.update({k: rez[k] for k in ("minuta", "sekundi", "motor") if k in rez})
        _spremi(bez, b)
        rez["bez_kratkih"] = {k: b[k] for k in ("izbaceno", "pokusaja", "krivo", "zadrzanih", "okrnjeno",
                                                "ponovljeno", "wer_zadrzano", "maknuto_rijeci")}
    _spremi(rad, rez)
    ispis(_sazetak(rez), flush=True)
    return rez


def ponovi_plan(rad, ispis=print):
    rad = Path(rad)
    stari = json.loads((rad / "pokusaji_mjerenje.json").read_text(encoding="utf-8")) \
        if (rad / "pokusaji_mjerenje.json").exists() else {}
    planiraj(rad / "projekt", ispis)
    rez = ocijeni_rad(rad)
    for k in ("ime", "minuta", "sekundi", "motor", "skriveno", "bez_trajanja", "kratke_rupe"):
        if k in stari:
            rez[k] = stari[k]
    rez.setdefault("ime", rad.name)
    if rez.get("skriveno") is None:
        t = json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8"))
        rez["skriveno"] = (t.get("obrada") or {}).get("skriveno")
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    rez.setdefault("minuta", round(ref["trajanje"] / 60, 2))
    drugi_slusatelj_rupe(rad, rez, json.loads((rad / "projekt" / "transcript.json").read_text(encoding="utf-8")),
                         ref, ispis)
    _spremi(rad, rez)
    ispis(_sazetak(rez), flush=True)
    return rez


def _pc(x):
    return "–" if x is None else f"{100 * x:.0f} %"


def put_u_buci(tr):
    """M20.2b: je li transcribe.py išao putem „govor u buci” (filtar niskih uz jaku tutnjavu + VAD na očišćenom,
    M19.2b2b) — iz `obrada.priprema_zvuka` u transcript.json. → {"tutnjava_db", "filtar_hz", "u_buci"} ili None."""
    pr = ((tr or {}).get("obrada") or {}).get("priprema_zvuka")
    if not pr:
        return None
    return {"tutnjava_db": pr.get("tutnjava_db"), "filtar_hz": pr.get("filtar_hz"), "u_buci": pr.get("u_buci")}


def _opis_puta(put):
    if not put:
        return ""
    tut = put.get("tutnjava_db")
    tut = f"tutnjava {tut:+.0f} dB" if isinstance(tut, (int, float)) else "tutnjava ?"
    if put.get("filtar_hz") and put.get("u_buci"):
        return f" · govor u buci: da ({tut})"
    return f" · govor u buci: ne ({tut}{', samo filtar' if put.get('filtar_hz') else ''})"


def _sazetak(r):
    return (f"{r.get('ime', '?')}: pokušaja izbačeno {r['izbaceno']} / {r['pokusaja']} ({_pc(r['uhvaceno'])}), "
            f"krivo izbačenih misli {r['krivo']} / {r['zadrzanih']}, WER zadržano {_pc(r['wer_zadrzano'])} "
            f"(bez izbacivanja {_pc(r['wer_sve'])}) {'✅' if r['prolazi'] else '❌'}{_opis_puta(r.get('put_u_buci'))}")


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
    redci += tablica_kratkih(zapisi)
    redci += tablica_izmisljotina(zapisi)
    redci += tablica_drugih(zapisi)
    redci += tablica_stanki(zapisi)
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


def kratke_ukupno(zapisi):
    """M10.7: zbroj odluka o kratkim rupama → None kad pokus nije bio uključen."""
    pop = [dict(z, reel=r.get("ime")) for r in zapisi for z in r.get("kratke_rupe") or []]
    if not any("kratke_rupe" in r for r in zapisi):
        return None
    prih = [z for z in pop if z["odluka"] == "prihvaćeno"]
    odb = [z for z in pop if z["odluka"] != "prihvaćeno"]
    return {"pregledano": len(pop), "prihvaceno": len(prih),
            "prihvaceno_stvarno": sum(z["stvarno"] is True for z in prih),
            "prihvaceno_izmisljeno": sum(z["stvarno"] is False for z in prih),
            "odbijeno": len(odb), "odbijeno_stvarno": sum(z["stvarno"] is True for z in odb),
            "odbijeno_izmisljeno": sum(z["stvarno"] is False for z in odb),
            "razlozi": _brojac(z["odluka"] for z in odb), "popis": pop}


def tablica_kratkih(zapisi):
    k = kratke_ukupno(zapisi)
    if k is None:
        return []
    redci = ["", "### Kratke rupe (M10.7b, zadano u proizvodu; SHOFE_KRATKE_RUPE=0 isključi)", "",
             f"Pregledano {k['pregledano']} kratkih rupa (0,5–1,2 s). **Prihvaćeno {k['prihvaceno']}: stvaran govor "
             f"{k['prihvaceno_stvarno']}, izmišljeno {k['prihvaceno_izmisljeno']}.** Odbijeno {k['odbijeno']} "
             f"(stvaran govor {k['odbijeno_stvarno']}, izmišljeno {k['odbijeno_izmisljeno']}; "
             + ", ".join(f"{r} {n}" for r, n in sorted(k["razlozi"].items())) + ").",
             "Uvjet za proizvod: 0 izmišljenih prihvaćeno, a pokušaji / krivo / WER zadržanog nisu lošiji od "
             "istog prijepisa bez kratkih rupa (tablica ispod)."]
    usp = [z for z in zapisi if z.get("bez_kratkih")]
    if usp:
        redci += ["", "| reel | riječi iz kratkih rupa | pokušaja izbačeno (bez → s) | u videu dvaput | "
                      "krivo izbačenih | okrnjenih | WER zadržano (bez → s) |", "|---|---|---|---|---|---|---|"]
        zb = {"bi": 0, "si": 0, "p": 0, "bd": 0, "sd": 0, "bk": 0, "sk": 0, "bo": 0, "so": 0, "m": 0}
        for z in usp:
            b = z["bez_kratkih"]
            redci.append(f"| {z.get('ime')} | {b.get('maknuto_rijeci', 0)} | {b['izbaceno']} → {z['izbaceno']} / "
                         f"{z['pokusaja']} | {b.get('ponovljeno', 0)} → {z.get('ponovljeno', 0)} | {b['krivo']} → "
                         f"{z['krivo']} | {b.get('okrnjeno', 0)} → {z.get('okrnjeno', 0)} | "
                         f"{_pc(b['wer_zadrzano'])} → {_pc(z['wer_zadrzano'])} |")
            zb["bi"] += b["izbaceno"]; zb["si"] += z["izbaceno"]; zb["p"] += z["pokusaja"]  # noqa: E702
            zb["bd"] += b.get("ponovljeno", 0); zb["sd"] += z.get("ponovljeno", 0)  # noqa: E702
            zb["bk"] += b["krivo"]; zb["sk"] += z["krivo"]  # noqa: E702
            zb["bo"] += b.get("okrnjeno", 0); zb["so"] += z.get("okrnjeno", 0)  # noqa: E702
            zb["m"] += b.get("maknuto_rijeci", 0)
        redci.append(f"| **ukupno** | {zb['m']} | {zb['bi']} → {zb['si']} / {zb['p']} | {zb['bd']} → {zb['sd']} | "
                     f"{zb['bk']} → {zb['sk']} | {zb['bo']} → {zb['so']} | |")
    if k["popis"]:
        redci += ["", "Sve kratke rupe:", ""]
        for z in k["popis"]:
            sg = "–" if z.get("sigurnost") is None else f"{z['sigurnost']:.2f}"
            ocj = {True: "stvarno", False: "**izmišljeno**", None: "ništa"}[z.get("stvarno")]
            redci.append(f"- {z['reel']} {z['od']:.2f}–{z['do']:.2f} s ({z['do'] - z['od']:.2f} s, govora "
                         f"{z['govora']:.2f} s, sigurnost {sg}, {z.get('uloga', '?')}"
                         f"{'' if z.get('misao') is None else ' misao ' + str(z['misao'])}): „{z.get('culo', '')}“ → "
                         f"{z['odluka']} · {ocj}")
    return redci


def tablica_izmisljotina(zapisi):
    """M10.8: izmišljotine u glavnom prijepisu (zamijenjeno / izbačeno / zadržano) i jesu li stvarno izgovorene."""
    pop = [dict(z, reel=r.get("ime")) for r in zapisi for z in r.get("izmisljotine") or []]
    redci = ["", "### Izmišljotine u prijepisu (M10.8; SHOFE_IZMISLJOTINE=0 isključi)", ""]
    if not pop:
        return redci + ["Nijedna poznata izmišljotina („Hvala što pratite“ …) u prijepisima."]
    odl = _brojac(z["odluka"] for z in pop)
    redci.append(f"Nađeno {len(pop)}: " + ", ".join(f"{o} {n}" for o, n in sorted(odl.items())) +
                 f"; stvarno izgovoreno (prema referenci) {sum(z.get('izreceno') is True for z in pop)}.")
    redci.append("")
    for z in pop:
        sg = "–" if z.get("sigurnost") is None else f"{z['sigurnost']:.2f}"
        izr = {True: "**izgovoreno**", False: "izmišljeno", None: "?"}[z.get("izreceno")]
        zam = ""
        if z.get("rijeci"):
            zam = (f" → „{' '.join(w[0] for w in z['rijeci'])}“ ("
                   f"{'stvarno' if z.get('zamjena_stvarna') else '**nije iz rečenice**'})")
        redci.append(f"- {z['reel']} {z['od']:.2f}–{z['do']:.2f} s ({z.get('uloga', '?')}"
                     f"{'' if z.get('misao') is None else ' misao ' + str(z['misao'])}): „{z.get('tekst', '')}“ "
                     f"(sigurnost riječi {z.get('p', 0):.2f}, govora {z.get('govora', 0):.2f} s, ponovno "
                     f"„{z.get('culo', '')}“ {sg}) · {izr} → {z['odluka']}{zam}")
    return redci


def tablica_drugih(zapisi):
    """M20.3a: riječi drugog slušatelja u stankama whispera — koliko ih je iz izgovorenog teksta i što bi bilo bez
    njih na istom prijepisu."""
    pop = [dict(z, reel=r.get("ime")) for r in zapisi for z in r.get("drugi_rupe") or []]
    if not pop:
        return []
    rijeci = sum(len(mt.normaliziraj(z.get("tekst") or "")) for z in pop)
    redci = ["", "### Riječi drugog slušatelja u stankama whispera (M20.3a; SHOFE_DRUGI_RUPE=0 isključi)", "",
             f"{len(pop)} stanki whispera, {rijeci} riječi koje je čuo samo Parakeet: iz izgovorene rečenice "
             f"{sum(z.get('stvarno') is True for z in pop)}, **nisu iz rečenice "
             f"{sum(z.get('stvarno') is False for z in pop)}** (stanka po referenci ili krivo čuto)."]
    usp = [z for z in zapisi if z.get("bez_drugih")]
    if usp:
        redci += ["", "| reel | riječi | pokušaja izbačeno (bez → s) | u videu dvaput | krivo izbačenih | okrnjenih | "
                      "WER zadržano (bez → s) |", "|---|---|---|---|---|---|---|"]
        zb = dict.fromkeys(("m", "bi", "si", "p", "bd", "sd", "bk", "sk", "bo", "so"), 0)
        for z in usp:
            b = z["bez_drugih"]
            redci.append(f"| {z.get('ime')} | {b.get('maknuto_rijeci', 0)} | {b['izbaceno']} → {z['izbaceno']} / "
                         f"{z['pokusaja']} | {b.get('ponovljeno', 0)} → {z.get('ponovljeno', 0)} | {b['krivo']} → "
                         f"{z['krivo']} | {b.get('okrnjeno', 0)} → {z.get('okrnjeno', 0)} | "
                         f"{_pc(b['wer_zadrzano'])} → {_pc(z['wer_zadrzano'])} |")
            for k, v in (("m", b.get("maknuto_rijeci", 0)), ("bi", b["izbaceno"]), ("si", z["izbaceno"]),
                         ("p", z["pokusaja"]), ("bd", b.get("ponovljeno", 0)), ("sd", z.get("ponovljeno", 0)),
                         ("bk", b["krivo"]), ("sk", z["krivo"]), ("bo", b.get("okrnjeno", 0)),
                         ("so", z.get("okrnjeno", 0))):
                zb[k] += v
        redci.append(f"| **ukupno** | {zb['m']} | {zb['bi']} → {zb['si']} / {zb['p']} | {zb['bd']} → {zb['sd']} | "
                     f"{zb['bk']} → {zb['sk']} | {zb['bo']} → {zb['so']} | |")
    redci += ["", "Sve stanke:", ""]
    for z in pop:
        ocj = {True: "iz rečenice", False: "**nije iz rečenice**", None: "ništa"}[z.get("stvarno")]
        redci.append(f"- {z['reel']} {z['od']:.2f}–{z['do']:.2f} s ({z.get('uloga', '?')}"
                     f"{'' if z.get('misao') is None else ' misao ' + str(z['misao'])}): „{z.get('tekst', '')}“ · {ocj}")
    return redci


def stroj():
    """M22.2: procesor i broj jezgri stroja koji je prepisivao (whisper u buci nije isti iz pokretanja u
    pokretanje; usporedba po procesoru). Linux: /proc/cpuinfo „model name”, inače platform.processor()."""
    import platform
    model = ""
    try:
        for red in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if red.lower().startswith("model name"):
                model = red.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {"procesor": " ".join((model or platform.processor() or "?").split()), "jezgri": os.cpu_count(),
            "sustav": platform.system()}


def izvoz(radovi, izlaz):
    """Sažeti paket (gzip JSON) za plan.py bez whispera: {ime: {referenca, words: [[w, s, e, p]], drugi?}}.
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
                                    "bez_trajanja": ob.get("bez_trajanja", 0),
                                    **({"kratke_rupe": ob["kratke_rupe"]} if ob.get("kratke_rupe") else {}),
                                    **({"izmisljotine": ob["izmisljotine"]} if ob.get("izmisljotine") else {}),
                                    # M20.2b: put „govor u buci” (filtar + VAD na očišćenom) vidljiv i u paketu
                                    **({"put_u_buci": put_u_buci(tr)} if put_u_buci(tr) else {}),
                                    **({"drugi_rupe": ob["drugi_rupe"]} if ob.get("drugi_rupe") else {}),
                                    # M22.2: što je drugi slušatelj zamijenio (petlje, YouTube izmišljotine)
                                    **({k: ob[k] for k in ("drugi_petlje", "drugi_izmisljotine") if ob.get(k)})},
                         # M22.2: whisper nije isti na svakom procesoru → stroj na kojem je prepisano ide u paket
                         "stroj": stroj(),
                         # M20.3a: riječ iz stanke whispera koju je čuo samo Parakeet nosi i izvor (5. polje)
                         "words": [[w["w"], w["s"], w["e"], w.get("p", 1.0), *([w["izvor"]] if w.get("izvor") else [])]
                                   for w in tr.get("words") or []]}
        # M20.2a: drugi slušatelj (Parakeet, transcript.json "drugi") — iz njega plan.py piše oznake
        # `[Parakeet: …]` u transcript.txt, koje Claude u koraku 7 vidi kao kod Marka
        if tr.get("drugi"):
            paket[r.name]["drugi"] = tr["drugi"]
    Path(izlaz).write_bytes(gzip.compress(json.dumps(paket, ensure_ascii=False).encode("utf-8"), 9))
    return paket


def rupe_kao_proizvod(tr):
    """M22.3b: paket iz pokretanja prije 0.99.74 (`obrada.drugi_rupe` bez `p_barem`) → riječi drugog slušatelja
    iz stanki whispera ponovno odabrane istom funkcijom kao transcribe.py (uvjet sigurnosti). SHOFE_DRUGI_RUPE=0 =
    riječi iz paketa."""
    import slusatelj
    ob = tr.setdefault("obrada", {})
    st = ob.get("drugi_rupe")
    if not st or "p_barem" in st or os.environ.get("SHOFE_DRUGI_RUPE", "").strip().lower() in ("0", "ne"):
        return tr["words"]
    rasponi = [(x["od"] - 0.01, x["do"] + 0.01) for x in st.get("popis") or []]
    whisper = [w for w in tr["words"] if not (w.get("izvor") == "parakeet"
                                              and any(a <= w["s"] and w["e"] <= b for a, b in rasponi))]
    nove, zapis = slusatelj.popuni_rupe(whisper, (tr.get("drugi") or {}).get("words") or [])
    ob["drugi_rupe"] = zapis
    return nove


def petlje_kao_proizvod(tr):
    """M21.3: paket iz pokretanja prije 0.99.70 (bez `obrada.drugi_petlje`) → whisperove petlje zamijenjene riječima
    drugog slušatelja istom funkcijom kao transcribe.py (isti whisper i Parakeet, kao da je prepisano danas).
    SHOFE_DRUGI_PETLJE=0 = riječi iz paketa (usporedba bez)."""
    import slusatelj
    ob = tr.setdefault("obrada", {})
    if "drugi_petlje" in ob or os.environ.get("SHOFE_DRUGI_PETLJE", "").strip().lower() in ("0", "ne"):
        return tr["words"]
    nove, zapis = slusatelj.zamijeni_petlje(tr["words"], (tr.get("drugi") or {}).get("words") or [])
    if zapis["petlji"]:
        ob["drugi_petlje"] = zapis
    return nove


def izmisljotine_kao_proizvod(tr):
    """M22.1: paket iz pokretanja prije 0.99.71 (bez `obrada.drugi_izmisljotine`) → whisperove YouTube izmišljotine
    zamijenjene riječima drugog slušatelja istom funkcijom kao transcribe.py. SHOFE_DRUGI_IZMISLJOTINE=0 = riječi
    iz paketa (usporedba bez)."""
    import slusatelj
    ob = tr.setdefault("obrada", {})
    if "drugi_izmisljotine" in ob or \
            os.environ.get("SHOFE_DRUGI_IZMISLJOTINE", "").strip().lower() in ("0", "ne"):
        return tr["words"]
    nove, zapis = slusatelj.zamijeni_izmisljotine(tr["words"], (tr.get("drugi") or {}).get("words") or [])
    if zapis["izmisljotina"]:
        ob["drugi_izmisljotine"] = zapis
    return nove


def uvoz(paket, rad):
    """Paket iz `izvoz` → rad/<ime>/{referenca.json, projekt/transcript.json}; zatim `plan rad/*`."""
    import gzip
    data = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    out = []
    for ime, d in data.items():
        r = Path(rad) / ime
        (r / "projekt").mkdir(parents=True, exist_ok=True)
        (r / "referenca.json").write_text(json.dumps(d["referenca"], ensure_ascii=False), encoding="utf-8")
        words = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3], **({"izvor": x[4]} if len(x) > 4 else {})}
                 for x in d["words"]]
        tr = {"language": d.get("language"), "words": words, "obrada": d.get("obrada") or {}}
        if d.get("stroj"):
            tr["stroj"] = d["stroj"]
        if d.get("drugi"):
            tr["drugi"] = d["drugi"]
            tr["words"] = rupe_kao_proizvod(tr)
            tr["words"] = petlje_kao_proizvod(tr)
            tr["words"] = izmisljotine_kao_proizvod(tr)
        (r / "projekt" / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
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
    m.add_argument("--bez-kratkih", help="M10.7: isti prijepis bez riječi iz kratkih rupa u ovaj rad")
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
        mjeri(a.reel, a.rad, a.motor, bez=a.bez_kratkih)
    elif a.cmd == "plan":
        for r in a.rad:
            ponovi_plan(r)
    else:
        zapisi = _ucitaj(a.rad)
        print(tablica(zapisi))
        if a.json:
            Path(a.json).write_text(json.dumps({"reelovi": [{k: v for k, v in z.items() if k != "uzimanja"}
                                                              for z in zapisi], "ukupno": ukupno(zapisi) if zapisi
                                                             else None, "kratke_rupe": kratke_ukupno(zapisi),
                                              "stanke": stanke_ukupno(zapisi)},
                                               ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
