"""Demo za pregled prekretnice M24 (titl isječka iz epizode iz auta: drugi slušatelj samo na isječcima) → demo/.

  python tests/make_demo_m24.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m24.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m24.py podaci           brojke i obojeni titlovi primjera (bez videa)
  python tests/make_demo_m24.py zvuk GOVOR --izlaz MAPA   (CI, demo_m24.yml) → zvuk primjera base64 u log
  python tests/make_demo_m24.py uvoz LOG                  log posla → tests/fixtures/demo_m24/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- snimka: epizoda iz lanca M24.1 — FLEURS hr test (Google, CC BY 4.0) složen u razgovor dvaju glasova
  (`make_fleurs_razgovor.py`, 25 min, sjeme 7) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB; referenca je
  doslovna. Zvuk dvaju primjera izreže CI (`demo_m24.yml`) jer FLEURS i DEMAND iz agentova okruženja nisu dostupni;
  uz zvuk idu rečenice reference s vremenima pa `uvoz` provjeri da je ista snimka kao u skupu M24.3.
- riječi i oznake: `tests/fixtures/titl_m24_3/skup_fleurs_buka.json` (Parakeet u buci → isjecci.py predlozi →
  oznake `[whisper: …]` točno kako ih piše plan.py 0.99.79 iz whisperovih riječi M24.1).
- „samo Parakeet” = titl isječka bez Claudea; „Claude s oznakama” = ispravci agenta opus1 (M24.3), „bez oznaka” =
  opus3 / opus4 — sve kroz `titl_isjecaka.titl` (točno kako render složi titl isječka).
- krive riječi = `titl_oznake.ocijeni` (jednakovrijedni zapis prema doslovnoj referenci FLEURS-a).
"""
import argparse
import difflib
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_demo_m20 as M20  # noqa: E402
import make_demo_m21 as M21  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m24"
INFO = FIX / "zvuk.json"
F243 = ROOT / "tests" / "fixtures" / "titl_m24_3"
SKUP = F243 / "skup_fleurs_buka.json"
ISPRAVCI = {"oznake1": F243 / "ispravci_fleurs_oznake_opus1.json", "oznake2": F243 / "ispravci_fleurs_oznake_opus2.json",
            "bez3": F243 / "ispravci_fleurs_bez_opus3.json", "bez4": F243 / "ispravci_fleurs_bez_opus4.json"}
SR = M20.SR
RUB = 0.5
# primjeri: A2 (oznake whispera: „Bangladeša”, „zaleđa”, „videoigara” uzete; „podpisao”, „izmjegljanje” ne) i
# A6 (Claude sam: „Visoravan Giza ili nekropola u Gizi …”); prozori zvuka = isječak ±0,5 s
PRIMJERI = ("A2", "A6")
PROZORI = {"A2": (237.014, 279.502), "A6": (906.934, 933.454)}
MARKERI = {"info": ("=== DEMO M24 INFO POCETAK ===", "=== DEMO M24 INFO KRAJ ===")}
for _k in PROZORI:
    MARKERI[_k] = (f"=== DEMO M24 {_k} POCETAK ===", f"=== DEMO M24 {_k} KRAJ ===")
IZVOR = ("FLEURS hr_hr test (Google, CC BY 4.0, https://huggingface.co/datasets/google/fleurs); buka auta DEMAND "
         "TCAR (Thiemann, Ito, Vincent 2013; https://zenodo.org/records/1227121), CC BY 4.0, 10 dB u govornom pojasu")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def zvuk_put(k):
    return FIX / f"{k}.opus"


# ============================================================================ CI: zvuk primjera u log
def recenice_u_prozorima(ref, prozori=PROZORI):
    """Rečenice reference (FLEURS razgovor) koje dodiruju prozore: [[s, e, tekst]]."""
    out = []
    for r in ref.get("recenice") or []:
        if any(r["e"] > od and r["s"] < do for od, do in prozori.values()):
            out.append([round(float(r["s"]), 3), round(float(r["e"]), 3), str(r["t"])])
    return out


def zvuk(govor, izlaz, ispis=print):
    """GOVOR (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/A2.opus, A6.opus + zvuk.json, base64."""
    govor, izlaz = Path(govor), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = load(govor / "referenca.json")
    info = {"prozori": PROZORI, "izvor": IZVOR, "trajanje": ref.get("trajanje"),
            "recenice": recenice_u_prozorima(ref)}
    for k, (od, do) in PROZORI.items():
        out = izlaz / f"{k}.opus"
        M21._opus(govor / "govor.wav", out, od, do, SR, 32)
        b = out.read_bytes()
        ispis(f"{k} {od:.3f}–{do:.3f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}", flush=True)
        M20._ispisi_b64(b, *MARKERI[k], ispis)
    (izlaz / "zvuk.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def _tokeni(t):
    import mjerenje_ispravka as I
    return I.jednakovrijedno(t.replace('""', '"'))


def provjeri_istu_snimku(info, skup=None, prag=0.95):
    """Rečenice CI-ja unutar svakog isječka primjera = referenca tog isječka u skupu M24.3 (≥ 95 % tokena)."""
    skup = skup or load(SKUP)
    rec = info.get("recenice") or []
    for k in PRIMJERI:
        c = skup["isjecci"][k]
        t = " ".join(x[2] for x in rec if x[0] >= c["od"] - 1.0 and x[1] <= c["do"] + 1.0)
        a, b = _tokeni(t), _tokeni(c["referenca"])
        if not a or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < prag:
            return False
    return True


def uvoz(log):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m24/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka ili podataka demoa")
    info = json.loads(b.pop("info").decode("utf-8"))
    if not provjeri_istu_snimku(info):
        sys.exit("snimka iz CI-ja nije ista kao u skupu M24.3")
    FIX.mkdir(parents=True, exist_ok=True)
    for k, v in b.items():
        zvuk_put(k).write_bytes(v)
    INFO.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(str(zvuk_put(k)) for k in b)


# ============================================================================ podaci
NAZIVI = {"prije": "samo Parakeet", "oznake1": "Claude s oznakama (1)", "oznake2": "Claude s oznakama (2)",
          "bez3": "Claude bez oznaka (3)", "bez4": "Claude bez oznaka (4)"}
SADA = "oznake1"          # agent čiji titl demo pušta (ostala tri su u tablici)
# brojke M24 koje se ne računaju iz fixtures demoa (ROADMAP M24.1–M24.3, ODLUKE.md 2026-12-20)
M24 = {"sabor_prije": 10.1, "sabor_poslije": (6.1, 6.4), "isjecak_s": (10, 40), "m23_sabor": (6.6, 6.9),
       "reel_m21": (5.8, 6.5)}


def skup():
    return load(SKUP)


def ispravci():
    return {n: load(p) for n, p in ISPRAVCI.items()}


def rijeci_titla(c, isp=None, postavke=None):
    """Riječi titla isječka s vremenom u gotovom videu + rezovi u izvornom vremenu — točno kao render
    (`titl_isjecaka.titl`, ali s vremenima). → (riječi [{t, s, e}], rezovi [{od, do}])."""
    import render
    import serija
    isp = {str(k): v for k, v in (isp or {}).items()}
    words = c["words"]
    base = dict(postavke or {"stil": "suncani", "titlovi": True})
    base["odsjecci"] = [dict(s, tekst=isp.get(str(s["id"]), s["tekst"])) for s in c["odsjecci"]]
    kraj = words[-1]["e"] + 1.0
    e, _ = serija.edit_za_isjecak(base, words, {"id": c.get("id", "A"), "od": c["od"], "do": c["do"],
                                                "rijeci": c["rijeci"], "izrezi": c.get("izrezi") or []}, kraj)
    cuts, kept, _ = render.build_cuts(words, e, {}, 30, kraj)
    ow = render.out_words(words, kept, cuts, set())
    return [{"t": w["t"], "s": w["s"], "e": w["e"]} for w in ow], [{"od": x["a"], "do": x["b"]} for x in cuts]


def oznaci_krive(ws, referenca):
    """Svaka riječ titla dobije `krivo` (drukčije od izgovorenog, jednakovrijedni zapis) → broj krivih riječi."""
    import mjerenje_ispravka as I
    flat = [(k, t) for k, w in enumerate(ws) for t in I.jednakovrijedno(w["t"])]
    sm = difflib.SequenceMatcher(None, [t for _, t in flat], I.jednakovrijedno(referenca), autojunk=False)
    krive = {flat[i][0] for op, a1, a2, _, _ in sm.get_opcodes() if op != "equal" for i in range(a1, a2)}
    for k, w in enumerate(ws):
        w["krivo"] = k in krive
    return len(krive)


def primjer(c, isp, postavke, rez_isjecka):
    out = {"od": c["od"], "do": c["do"], "referenca": c["referenca"]}
    for v, x in (("prije", None), ("sada", isp)):
        ws, rezovi = rijeci_titla(c, x, postavke)
        crvenih = oznaci_krive(ws, c["referenca"])
        naziv = "prije" if v == "prije" else SADA
        out[v] = {"rijeci": ws, "rezovi": rezovi, "crvenih": crvenih,
                  "krivih": rez_isjecka[naziv]["jednakovrijedno"],
                  "trajanje": round(sum(r["do"] - r["od"] for r in rezovi), 2)}
    return out


def podaci():
    import titl_oznake as TO
    s, isp = skup(), ispravci()
    rez, zbroj, ozn = TO.ocijeni(s, isp)
    d = {"isjecci": {k: {"trajanje": o["trajanje"], **{n: o[n]["jednakovrijedno"] for n in ["prije", *isp]}}
                     for k, o in rez.items()},
         "zbroj": zbroj, "oznake": {n: o[0] for n, o in ozn.items()}, "broj_oznaka": TO.broj_oznaka(s),
         "primjeri": {}}
    for k in PRIMJERI:
        c = s["isjecci"][k]
        d["primjeri"][k] = primjer(c, isp[SADA].get(k), s.get("postavke"), rez[k])
        d["primjeri"][k]["bez"] = [rez[k][n]["jednakovrijedno"] for n in ("bez3", "bez4")]
        d["primjeri"][k]["oznake"] = [dict(x, ishod=TO.ishod(x, _tekst(c, x["id"]),
                                                             isp[SADA].get(k, {}).get(str(x["id"]),
                                                                                      _tekst(c, x["id"]))))
                                      for x in c.get("oznake") or []]
        d["primjeri"][k]["retci"] = c["transcript_txt_oznake"].splitlines()
    return d


def _tekst(c, sid):
    return next(s["tekst"] for s in c["odsjecci"] if s["id"] == sid)


# ============================================================================ video
TOP = "PREGLED M24 · TITL ISJEČKA IZ EPIZODE IZ AUTA"
BIJELA, CRVENA, ZELENA = M20.BIJELA, M20.CRVENA, M20.ZELENA
CSS24 = """
.tb24{display:flex;flex-direction:column;gap:3px;margin-top:-8px}
.tb24 .r{display:grid;grid-template-columns:110px 70px repeat(5,minmax(0,1fr));gap:8px;align-items:center;
background:#0b0f14;border-radius:7px;padding:1px 12px;font-size:17.5px;color:#e9eef3}
.tb24 .h{background:none;font-size:13px;letter-spacing:.05em;color:#9fb0bf;font-weight:800;line-height:1.2}
.tb24 .r span{text-align:center}.tb24 .z{font-weight:900}
.tb24 .ok{color:#4caf7a;font-weight:800}.tb24 .lo{color:#ff6b5b;font-weight:800}.tb24 .sr{color:#f4a259;font-weight:800}
.ozn{background:#0b0f14;border-radius:12px;padding:12px 16px;font-family:'DejaVu Sans Mono',Consolas,monospace;
font-size:16.5px;line-height:1.55;color:#cfd8e0;white-space:pre-wrap}
.ozn .w{color:#4caf7a;font-weight:700}.ozn .p{color:#ff6b5b;font-weight:700}.ozn .o{color:#9fb0bf}
.ozn .wh{color:#f4a259}
.bar{display:flex;gap:16px;font-size:19px;color:#9fb0bf}.bar b{color:#e9eef3}
.leg24 i{display:inline-block;width:14px;height:14px;border-radius:3px;margin:0 6px 0 14px;vertical-align:-1px}
"""
SUB_Y = 520               # titl reprodukcije je ispod ove crte (kartica tamo ostaje prazna)


def broj(x, dec=0):
    return M20.broj(x, dec)


def mnozina(n, jedan, dva, pet):
    return M20.mnozina(n, jedan, dva, pet)


def krivih_txt(n):
    return f"{n} {mnozina(n, 'kriva riječ', 'krive riječi', 'krivih riječi')}"


def _klasa(n):
    return "ok" if n <= 2 else "sr" if n <= 5 else "lo"


def tablica_html(d):
    nazivi = ["prije", "oznake1", "oznake2", "bez3", "bez4"]
    h = ("<div class='tb24'><div class='r h'><span>ISJEČAK</span><span>S</span><span>SAMO PARAKEET</span>"
         "<span>CLAUDE S OZNAKAMA 1</span><span>CLAUDE S OZNAKAMA 2</span><span>CLAUDE BEZ OZNAKA 3</span>"
         "<span>CLAUDE BEZ OZNAKA 4</span></div>")
    for k, r in d["isjecci"].items():
        h += (f"<div class='r'><span style='text-align:left'>{k}{' ▶' if k in PRIMJERI else ''}</span>"
              f"<span>{broj(r['trajanje'])}</span>"
              + "".join(f"<span class='{_klasa(r[n])}'>{r[n]}</span>" for n in nazivi) + "</div>")
    z = d["zbroj"]
    h += ("<div class='r'><span class='z' style='text-align:left'>po isječku</span><span></span>"
          + "".join(f"<span class='z {_klasa(z[n]['po_isjecku'])}'>{broj(z[n]['po_isjecku'], 1)}</span>"
                    for n in nazivi) + "</div>")
    h += ("<div class='r'><span class='z' style='text-align:left'>≤ 2 krive</span><span></span>"
          + "".join(f"<span class='z'>{z[n]['do_cilja']} / {z[n]['isjecaka']}</span>" for n in nazivi) + "</div>")
    return h + "</div>"


def oznake_html(p):
    """Retci transcript.txt isječka kako ih Claude vidi; oznake obojene po tome je li whisper čuo točno (W, zeleno),
    krivo (P, crveno) ili oba krivo (O, sivo)."""
    import html
    import re
    raz = {(x["id"], x["w"], x["d"]): x["razred"] for x in p["oznake"]}
    out = []
    for l in p["retci"]:
        m = re.match(r"^\s*#(\d+)\s+\S+\s+(.*?)(\s+\[whisper: (.*)\])?$", l)
        if not m:
            continue
        sid, tekst, ozn = int(m.group(1)), m.group(2), m.group(4)
        red = f"#{sid}  {html.escape(tekst)}"
        if ozn:
            dij = []
            for a, b in re.findall(r"„([^”]*)” → „([^”]*)”", ozn):
                kl = {"W": "w", "P": "p"}.get(raz.get((sid, a, b)), "o")
                dij.append(f"<span class='{kl}'>„{html.escape(a)}” → „{html.escape(b)}”</span>")
            red += "\n     <span class='wh'>[whisper:</span> " + ", ".join(dij) + "<span class='wh'>]</span>"
        out.append(red)
    return "<div class='ozn'>" + "\n".join(out) + "</div>"


def ishodi_txt(p):
    uzeo = [x["d"] for x in p["oznake"] if x["razred"] == "W" and x["ishod"] == "whisper"]
    ostavio = [x["w"] for x in p["oznake"] if x["razred"] == "P" and x["ishod"] == "parakeet"]
    return uzeo, ostavio


def kartica_reprodukcije(korak, naslov, opis, referenca="", top=TOP):
    """Kartica reprodukcije: što je izgovoreno (doslovna referenca, sitno) iznad; titl ide ispod SUB_Y."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    ref = (f"<div class='kut' style='font-size:16.5px;line-height:1.4;color:#9fb0bf;max-height:{SUB_Y - 330}px;"
           f"overflow:hidden'><b style='color:#9fb0bf'>IZGOVORENO:</b> "
           f"{M2.e(' '.join(referenca.replace(chr(34), '').split()))}</div>"
           if referenca else "")
    leg = ("<div class='leg24' style='font-size:18px;color:#9fb0bf'>titl isječka kako ga Shofe složi:"
           f"<i style='background:{BIJELA}'></i>kao izgovoreno<i style='background:{CRVENA}'></i>drukčije od "
           "izgovorenog</div>")
    return M4.kartica(korak, naslov, [f"<span style='font-size:22px;line-height:1.35'>{opis}</span>"],
                      extra=leg + ref, top=top)


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    z, P, m = d["zbroj"], d["primjeri"], M24
    o1 = d["oznake"][SADA]
    bo = d["broj_oznaka"]
    k = []
    # 0 uvod
    k.append(M4.kartica("M24 · TITL ISJEČKA IZ EPIZODE", "Drugi slušatelj samo na isječcima", [
        "Reel sluša dva motora (Parakeet i whisper), a epizoda samo Parakeet — whisper na sat razgovora traje "
        "predugo. Zato je titl isječka iz epizode imao više krivih riječi nego titl reela.",
        f"1. Sada <b>whisper sluša samo isječke koje odobriš</b> ({m['isjecak_s'][0]}–{m['isjecak_s'][1]} s po "
        "isječku) i Claude u tekstu vidi oznake <b>[whisper: …]</b> gdje je čuo drukčije.",
        f"2. Epizoda iz auta s doslovnim tekstom: <b>{broj(z['prije']['po_isjecku'], 1)} → "
        f"{broj(min(z[n]['po_isjecku'] for n in ('oznake1', 'oznake2')), 1)}–"
        f"{broj(max(z[n]['po_isjecku'] for n in ('oznake1', 'oznake2')), 1)} krivih riječi po isječku</b> nakon "
        "Claudea (cilj ≤ 2).",
        "Na kraju: dva isječka iz auta sa zvukom — samo Parakeet i nakon Claudea."], top=TOP))
    # 1 tablica
    k.append(M4.kartica("1 · DESET ISJEČAKA, EPIZODA IZ AUTA", "Krivih riječi u titlu isječka", extra=(
        "<p style='font-size:18px;margin:-10px 0 0'>Buka auta 10 dB, 25 min razgovora, doslovan tekst (FLEURS). "
        "Četiri zasebna Claudea: dva s oznakama whispera, dva bez. ▶ = primjer sa zvukom.</p>"
        + tablica_html(d)), top=TOP))
    # 2 oznake
    a2 = P["A2"]
    uzeo, ostavio = ishodi_txt(a2)
    k.append(M4.kartica("2 · ŠTO CLAUDE VIDI (ISJEČAK A2)", "Oznake whispera u tekstu", extra=(
        oznake_html(a2)
        + "<div class='bar' style='margin-top:4px'><span><b style='color:#4caf7a'>zeleno</b> = whisper čuo "
          "točno</span><span><b style='color:#ff6b5b'>crveno</b> = whisper čuo krivo</span><span><b style='color:#9fb0bf'>sivo</b> = "
          "oba krivo</span></div>"
        + f"<div class='kut' style='margin-top:6px'>Claude je uzeo <b>{e(', '.join(uzeo))}</b>, a krive "
          f"whisperove riječi nije ({e(', '.join(ostavio))} su ostali). Ostalo je ispravio sam iz smisla "
          "(„Kemijski Peha” → „kemijski pH”, „popusa” → „kupusa”).</div>"), top=TOP))
    # 3–6 reprodukcije
    for k_, nasl in (("A2", "„Sundarbans je najveći priobalni pojas mangrova …”"),
                     ("A6", "„Visoravan Giza ili nekropola u Gizi …”")):
        p = P[k_]
        k.append(kartica_reprodukcije(
            f"PRIMJER {k_} · 1 / 2 · SAMO PARAKEET", f"{krivih_txt(p['prije']['krivih'])} u titlu",
            f"{e(nasl)} — kako ga Shofe zapiše u buci auta, prije Claudea.", p["referenca"]))
        k.append(kartica_reprodukcije(
            f"PRIMJER {k_} · 2 / 2 · NAKON CLAUDEA S OZNAKAMA", f"{krivih_txt(p['sada']['krivih'])} u titlu",
            f"Isti isječak nakon Claudeova ispravka (korak 7). Bez oznaka su druga dva Claudea ostavila "
            f"{p['bez'][0]} i {p['bez'][1]}.", p["referenca"]))
    # 7 iskreno: Sabor i koliko oznake donose
    k.append(M4.kartica("3 · KOLIKO POMAŽU OZNAKE", "Sigurne, ali Claude većinu nađe i sam", extra=(
        "<div class='niz'>"
        f"<div class='zad'><b>{o1['W']['whisper']} / {bo['W']}</b>točnih whisperovih riječi Claude uzme s "
        "oznakom</div>"
        f"<div class='zad'><b>{o1['P']['whisper']} / {bo['P']}</b>krivih whisperovih riječi uzme (nijedan od "
        "četiri Claudea)</div>"
        f"<div><b>{d['oznake']['bez3']['W']['whisper']}–{d['oznake']['bez4']['W']['whisper']} / {bo['W']}</b>istih "
        "riječi Claude nađe i bez oznaka</div>"
        f"<div class='los'><b>{broj(m['sabor_poslije'][0], 1)}–{broj(m['sabor_poslije'][1], 1)}</b>krivih po "
        f"isječku na Saboru u buci (prije {broj(m['sabor_prije'], 1)})</div></div>"
        "<div class='kut' style='margin-top:10px'>• Oznake ostaju: krivu whisperovu riječ nije uzeo nijedan "
        "Claude (0 od 14 na obje snimke), a točnih donesu 1–2 na deset isječaka — manje od razlike između dva "
        "Claudea.<br>• Sabor (spontani govor) ostaje na ~6 jer zapisnik nije doslovan govor: Claude ispravlja i "
        "govornikovu gramatiku, a zapisnik ju je već uredio. Pravu mjeru spontanog govora daje samo tvoja "
        "snimka.</div>"), top=TOP))
    # 8 probaj
    k.append(M4.kartica("PROBAJ", "Titl isječka iz prave epizode", [
        "1. Epizoda Sunčani4M (ili 20+ min razgovora u autu) → <b>„napravi isječke”</b> → odobri 3–5.",
        f"2. Prije rendera Claude pokrene <b>isjecci.py slusaj</b> — koliko traje na tvom laptopu po isječku "
        f"(ovdje {m['isjecak_s'][0]}–{m['isjecak_s'][1]} s)?",
        "3. U gotovom isječku: <b>koliko riječi titla moraš još ispraviti</b>? Koje — imena, brojeve, obične?",
        "4. Pitanja iz ranijih pregleda (#313, #300, #292, #81) i dalje vrijede."], top=TOP))
    dk = rad / "kartice"
    dk.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + M20.CSS20 % {"x": M20.LX, "w": M20.LW, "r": M20.RED} + CSS24
    return M2.snimi_kartice(land, dk, size=(M4.EW, M4.EH), extra_css=css)


def ass_titl(put, ws, trajanje):
    """Titl reprodukcije (1280×720, dolje): skupine i retci točno kao titlovi.py, riječ crvena ako je kriva."""
    import make_demo_m18 as M18
    import titlovi
    zag = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n"
           "Style: T,Montserrat ExtraBold,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,10,0,"
           "2,90,90,46,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    ws = [dict(w) for w in ws if w["t"].strip()]
    for c, g in zip(titlovi.make_cues(ws, trajanje), titlovi.group_words(ws)):
        retci, i = [], 0
        for red in c["retci"]:          # retci kao titlovi.py; riječi skupine redom po broju riječi retka
            rw = g[i:i + len(red.split())]
            i += len(rw)
            retci.append(" ".join("{\\c" + M18.ass_boja(CRVENA if w.get("krivo") else BIJELA) + "}" + w["t"]
                                  for w in rw))
        assert i == len(g), (c["retci"], [w["t"] for w in g])
        ev.append(f"Dialogue: 0,{M18.ass_vrijeme(c['od'])},{M18.ass_vrijeme(c['do'])},T,,0,0,0,,"
                  + "\\N".join(retci))
    Path(put).write_text(zag + "\n".join(ev) + "\n", encoding="utf-8")
    return put


def reprodukcija(rad, x, k, v, p, kartica_png):
    """Kartica + zvuk isječka kako ga render složi (rezovi pauza) + titl s crvenim krivim riječima + traka."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    ime = f"rep_{k}_{v}"
    q = p[v]
    y = M20.zvuk_verzije(x, q["rezovi"], pocetak=PROZORI[k][0])
    wav = M21._wav48(rad / f"{ime}.wav", y)
    D = len(y) / SR
    ass_titl(rad / f"{ime}.ass", q["rijeci"], D)
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=0x4caf7a:s={M4.EW}x8:r=30[t];"
              f"[bg][t]overlay=x='-W+W*t/{D:.3f}':y={M4.EH - 8}:shortest=1,"
              f"subtitles=f={ime}.ass:fontsdir=fonts,fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f, D


def trenutak(q, rijec):
    """Vrijeme u videu usred prve riječi titla koja počinje s `rijec` (za sliku)."""
    w = next((w for w in q["rijeci"] if w["t"].lower().startswith(rijec.lower())), q["rijeci"][0])
    return (w["s"] + w["e"]) / 2


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or podaci()
    P = d["primjeri"]
    png = kartice(rad, d)
    zv = {k: M20.dekodiraj(zvuk_put(k)) for k in PRIMJERI}
    rep = {}
    for i, k in enumerate(PRIMJERI):
        for j, v in enumerate(("prije", "sada")):
            rep[k, v] = reprodukcija(rad, zv[k], k, v, P[k], png[3 + 2 * i + j])[0]
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    # slika: tablica + isti trenutak A2 („… Bangladeša i indijskog zaleđa”) samo Parakeet / nakon Claudea
    kadrovi = []
    for v in ("prije", "sada"):
        tmp, kadar = rad / f"kadar_{v}.mp4", rad / f"kadar_{v}.png"
        rep["A2", v](tmp)
        M2.ff("-ss", f"{trenutak(P['A2'][v], 'Banglad'):.2f}", "-i", tmp.resolve(), "-frames:v", "1",
              kadar.resolve())
        kadrovi.append(kadar)
    M2.ff("-i", Path(png[1]).resolve(), "-i", kadrovi[0].resolve(), "-i", kadrovi[1].resolve(),
          "-filter_complex", "vstack=inputs=3", (DEMO / "M24_titl_isjecka.png").resolve())
    plan = [("k", png[0], 12.0), ("k", png[1], 15.0), ("k", png[2], 16.0)]
    for i, k in enumerate(PRIMJERI):
        for j, v in enumerate(("prije", "sada")):
            plan += [("k", png[3 + 2 * i + j], 4.0), ("f", rep[k, v])]
    plan += [("k", png[7], 15.0), ("k", png[8], 12.0)]
    M4.slozi(plan, DEMO / "M24_titl_isjecka.mp4", rad, (M4.EW, M4.EH))
    return {k: {v: P[k][v]["krivih"] for v in ("prije", "sada")} for k in PRIMJERI}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("govor", help="mapa make_buka_auta.py napravi (govor.wav, referenca.json)")
        ap.add_argument("--izlaz", required=True)
        a = ap.parse_args()
        zvuk(a.govor, a.izlaz)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "podaci":
        d = podaci()
        print(json.dumps({"zbroj": {n: {k: z[k] for k in ("po_isjecku", "do_cilja")} for n, z in d["zbroj"].items()},
                          "oznake": d["oznake"], "broj_oznaka": d["broj_oznaka"]}, ensure_ascii=False))
        for k, p in d["primjeri"].items():
            for v in ("prije", "sada"):
                q = p[v]
                print(f"== {k} {v}: krivih {q['krivih']} (crvenih riječi {q['crvenih']}), {q['trajanje']} s")
                print("  " + " ".join(("*" + w["t"]) if w["krivo"] else w["t"] for w in q["rijeci"]))
            print("  oznake:", [(x["w"], x["d"], x["razred"], x["ishod"]) for x in p["oznake"]])
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    ap.add_argument("--samo-kartice", action="store_true", help="samo PNG kartica (bez zvuka)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m24_"))
    rad.mkdir(parents=True, exist_ok=True)
    if a.samo_kartice:
        print(kartice(rad, podaci()))
        return
    print(json.dumps(napravi_demo(rad), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
