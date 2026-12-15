"""M9.1a: točnost govornika (SPEC modul 2: „govornik je točan u 9 od 10 rečenica") na razgovoru pravih glasova
(make_voxpopuli_razgovor.py) — pravi govornici.py kao kod Marka, bez i sa `--broj`.

Mjere (svaka rečenica reference dobije govornika s najvećim preklapanjem s odsječcima govornici.json):
  - pronađeno govornika naspram stvarnog broja
  - točno: udio rečenica s pravim govornikom uz **jedan-na-jedan** pridruživanje G-id → glas (najbolje moguće;
    ako Shofe nađe glas viška, njegove rečenice su krive — kao kad Marko vidi G3 koji ne postoji)
  - kratke (< 2 s, upadi „Da.") i duge zasebno; po većini (G-id → glas po većini, više G-ova smije na isti glas)
  - vrijeme: udio govora (po vremenu) s pravim govornikom; brzina (× stvarno vrijeme)
Cilj: točno ≥ 90 %, i broj govornika točan.
M9.2 (sat razgovora): i točnost po trećinama snimke (kvari li se kroz sat?), komadići naspram pravih grozdova
(granica komadića je na dugoj snimci 20 s) i najviše RAM-a govornici.py (samo Linux/macOS).

  python tests/mjerenje_govornika.py mjeri GOVOR_DIR RAD [--broj auto|zadan|oba]   → RAD/govornici_mjerenje.json
  python tests/mjerenje_govornika.py tablica RAD [RAD ...] [--json IZLAZ]          → markdown tablica
M19.1b: razine lanca (segmentacija → sitno → grupirano → konačno) iz istog govornici.json, i `mjeri --savrseni`
(govornici.py sa savršenim odsječcima iz oznaka riječi, mjerni prekidač SHOFE_GOVORNICI_ODSJECCI).
M19.1b4: `mjeri --varijanta "oznaka:KLJUC=V,KLJUC=V"` — isto mjerenje s mjernim prekidačima (npr. čišćenje buke za
segmentaciju i refine prema pouzdanosti glasa zajedno); tablica „Usporedba načina” stavi svaki način uz zadano.
M19.2a: `asr GOVOR RAD --minuta 10` — titl po govorniku iz PRAVOG prepoznavanja govora (transcribe.py kao kod
Marka) umjesto savršenog transkripta AMI-ja: koliko riječi u preklopu prepoznavanje uopće napiše i koliko titlova je
tada miješano; `asr-tablica RAD [RAD ...]`.
M19.2c1: i zašto je titl prepoznavanja miješan — uzrok svake tuđe riječi (bez para u referenci / kriv govornik u
preklopu / zbog vremena riječi / zbog odsječaka / pravilo upadice), tablica i primjeri u `asr-tablica`.
M19.2c2: poravnanje sa skraćenicama (AMI „that” + „'s” = whisper „that's”, i obrnuto); svaki zapis nosi i staro
poravnanje (`bez_skracenica`), tablica „Poravnanje sa skraćenicama” i najčešće riječi bez para u `asr-tablica`.
"""
import argparse
import itertools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
CILJ = 0.9
KRATKO_S = 2.0
PREKLOP = 0.2  # M18.4a: rečenica „u preklopu” kad netko drugi govori ≥ 20 % njezina trajanja


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def napravi_projekt(govor_dir, proj):
    """Projekt sa source.mp4 (samo zvuk) iz govor.wav, kao nakon prepare.py."""
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    src = proj / "source.mp4"
    if not src.exists():
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(Path(govor_dir) / "govor.wav"),
                        "-c:a", "aac", "-b:a", "128k", str(src)], check=True)
    return proj


RAM_OZNAKA = "SHOFE_RAM_MB="
# govornici.py kroz runpy, pa na kraju vrh RAM-a tog procesa (ru_maxrss: Linux u KB, macOS u B)
_OMOT = ("import os, resource, runpy, sys\n"
         "sys.argv = sys.argv[1:]\n"
         "sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))\n"
         "try:\n"
         "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
         "finally:\n"
         "    m = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss\n"
         "    print('" + RAM_OZNAKA + "%.0f' % (m / (1048576 if sys.platform == 'darwin' else 1024)), file=sys.stderr)\n")


def ram_iz_ispisa(stderr):
    """Vrh RAM-a (MB) iz ispisa omota; None ako ga nema."""
    for red in reversed((stderr or "").splitlines()):
        if red.startswith(RAM_OZNAKA):
            try:
                return float(red[len(RAM_OZNAKA):])
            except ValueError:
                return None
    return None


def pokreni(proj, broj=None, env=None):
    """govornici.py kao kod Marka; vrati (govornici.json, sekunde rada, vrh RAM-a u MB ili None)."""
    gp = Path(proj) / "govornici.json"
    if gp.exists():
        gp.unlink()
    skripta = [str(SCRIPTS / "govornici.py"), str(proj)] + (["--broj", str(broj)] if broj else [])
    try:
        import resource  # noqa: F401 — nema ga na Windowsu
        cmd = [sys.executable, "-c", _OMOT] + skripta
    except ImportError:
        cmd = [sys.executable] + skripta
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1", "SHOFE_GOVORNICI_DIJAG": "1", **(env or {})})
    sek = time.time() - t0
    if r.returncode != 0:
        raise RuntimeError(f"govornici.py pao ({r.returncode}):\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return _load(gp), sek, ram_iz_ispisa(r.stderr)


def oznake(recenice, odsjecci):
    """Za svaku rečenicu G-id s najvećim preklapanjem (None ako nijedan odsječak ne dira rečenicu)."""
    segs = sorted((float(s["od"]), float(s["do"]), s["govornik"]) for s in odsjecci)
    out = []
    for r in recenice:
        a, b = float(r["s"]), float(r["e"])
        ov = {}
        for s0, s1, gid in segs:
            if s0 >= b:
                break
            x = min(b, s1) - max(a, s0)
            if x > 0:
                ov[gid] = ov.get(gid, 0.0) + x
        out.append(max(sorted(ov), key=ov.get) if ov else None)
    return out


# M19.1b4b: zašto je kratka rečenica kriva — segmentacija ili glas. „bez odsječka” = nijedan odsječak je ne dira;
# „u tuđem odsječku” = najveći dio rečenice pokriva odsječak koji se proteže barem RAZLIVENO_S izvan nje (segmentacija
# ju je spojila s okolnim govorom — glas tu ne može pomoći); „svoj odsječak” = odsječak je uglavnom sama rečenica,
# a dobio je krivog govornika (glas / grupiranje / refine).
RAZLIVENO_S = 1.0
UZROCI_KRIVIH = ("bez odsječka", "u tuđem odsječku", "svoj odsječak")


def uzrok_krive(r, odsjecci, razliveno=RAZLIVENO_S):
    """(uzrok, odsječak s najvećim preklapanjem ili None) za krivo označenu rečenicu r ({s, e})."""
    a, b = float(r["s"]), float(r["e"])
    najbolji, nx = None, 0.0
    for s in odsjecci:
        x = min(b, float(s["do"])) - max(a, float(s["od"]))
        if x > nx:
            najbolji, nx = s, x
    if najbolji is None:
        return UZROCI_KRIVIH[0], None
    van = max(0.0, a - float(najbolji["od"])) + max(0.0, float(najbolji["do"]) - b)
    return (UZROCI_KRIVIH[1] if van >= razliveno else UZROCI_KRIVIH[2]), najbolji


def uzroci_kratkih(ocjena, odsjecci):
    """M19.1b4b: krive kratke rečenice po uzroku → {uzrok: broj} i popis za ispis."""
    broj = {u: 0 for u in UZROCI_KRIVIH}
    popis = []
    for k in ocjena.get("krive", []):
        if not k.get("kratko"):
            continue
        u, seg = uzrok_krive(k, odsjecci)
        broj[u] += 1
        popis.append({"s": k["s"], "e": k["e"], "govornik": k["govornik"], "dobio": k.get("dobio"),
                      "kao": k.get("kao"), "uzrok": u, "preklop": k.get("preklop"),
                      "odsjecak": None if seg is None else {"od": float(seg["od"]), "do": float(seg["do"]),
                                                             "govornik": seg["govornik"]}})
    return broj, popis


def podjela_kratkih(popis, kandidati, prag_preklopa=PREKLOP):
    """M19.1b4c2: od krivih kratkih „u tuđem odsječku” koliko ih je podjela uopće našla (kandidat pokriva ≥ pola
    rečenice) i koliko je kandidata glas prihvatio → {u_tudjem, nadeno, prihvaceno}. Kandidati iz
    grupiranje.podjela.kandidati ([od, do, njegov, najbliži, razlika, prihvaćen]).
    M19.1b4c3: isto posebno za rečenice bez preklopa (`*_bez_preklopa`) — samo tamo podjela može pomoći bez
    govornika riječi u preklopu (M19.2)."""
    out = {"u_tudjem": 0, "nadeno": 0, "prihvaceno": 0,
           "u_tudjem_bez_preklopa": 0, "nadeno_bez_preklopa": 0, "prihvaceno_bez_preklopa": 0}
    for k in popis:
        if k["uzrok"] != UZROCI_KRIVIH[1]:
            continue
        cist = k.get("preklop") is not None and float(k["preklop"]) < prag_preklopa
        out["u_tudjem"] += 1
        out["u_tudjem_bez_preklopa"] += cist
        d = max(float(k["e"]) - float(k["s"]), 1e-3)
        pok = [c for c in kandidati or [] if min(float(k["e"]), c[1]) - max(float(k["s"]), c[0]) >= 0.5 * d]
        if pok:
            prihvacen = any(len(c) > 5 and c[5] for c in pok)
            out["nadeno"] += 1
            out["prihvaceno"] += prihvacen
            out["nadeno_bez_preklopa"] += cist
            out["prihvaceno_bez_preklopa"] += cist and prihvacen
    return out


def preklop_kratkih(popis, prag_preklopa=PREKLOP):
    """M19.1b4c3: krive kratke rečenice po uzroku → {uzrok: [ukupno, u preklopu]} (AMI: `preklop` = udio rečenice
    preko koje govori netko drugi). Kriva kratka „u tuđem odsječku” u preklopu nije pogreška segmentacije nego
    govornika riječi u preklopu (M19.2): odsječak drugoga je tu ispravan, a kratka rečenica leži unutar njega."""
    out = {u: [0, 0] for u in UZROCI_KRIVIH}
    for k in popis:
        out[k["uzrok"]][0] += 1
        out[k["uzrok"]][1] += k.get("preklop") is not None and float(k["preklop"]) >= prag_preklopa
    return out


def ispis_kratkih(popis):
    """Jedan redak: krive kratke rečenice s uzrokom i odsječkom koji ih je pokrio."""
    dijelovi = []
    for k in popis:
        seg = k["odsjecak"]
        dijelovi.append(f"{k['s']:.1f}–{k['e']:.1f} s glas {k['govornik']} → {k['kao'] or k['dobio'] or '—'} ({k['uzrok']}"
                        + (f": {seg['od']:.1f}–{seg['do']:.1f} s {seg['govornik']}" if seg else "") + ")")
    return "   krive kratke: " + ("; ".join(dijelovi) if dijelovi else "nema")


def pridruzi(stvarni, nadjeni):
    """Najbolje jedan-na-jedan pridruživanje {G-id: glas} po broju točnih rečenica."""
    glasovi = sorted(set(stvarni), key=str)
    gids = sorted({g for g in nadjeni if g}, key=str)
    if not gids:
        return {}
    par = {}
    for v, g in zip(stvarni, nadjeni):
        if g:
            par[(g, v)] = par.get((g, v), 0) + 1
    if len(gids) > 9:  # previše za sve kombinacije: pohlepno po broju zajedničkih rečenica
        mapa, zauzeti = {}, set()
        for (g, v), _ in sorted(par.items(), key=lambda kv: -kv[1]):
            if g not in mapa and v not in zauzeti:
                mapa[g] = v
                zauzeti.add(v)
        return mapa
    najbolje, mapa = -1, {}
    izbor = gids + [None] * len(glasovi)
    for perm in set(itertools.permutations(izbor, len(glasovi))):
        bod = sum(par.get((g, v), 0) for g, v in zip(perm, glasovi) if g)
        if bod > najbolje:
            najbolje, mapa = bod, {g: v for g, v in zip(perm, glasovi) if g}
    return mapa


def po_vecini(stvarni, nadjeni):
    mapa = {}
    for g in {x for x in nadjeni if x}:
        vs = [v for v, n in zip(stvarni, nadjeni) if n == g]
        mapa[g] = max(sorted(set(vs), key=str), key=vs.count)
    return mapa


def _udio(dobro, ukupno):
    return round(dobro / ukupno, 4) if ukupno else None


def ocijeni(ref, gov):
    rec = ref["recenice"]
    stvarni = [r["govornik"] for r in rec]
    nadjeni = oznake(rec, gov.get("odsjecci", []))
    mapa = pridruzi(stvarni, nadjeni)
    vecina = po_vecini(stvarni, nadjeni)
    tocne = [n is not None and mapa.get(n) == v for v, n in zip(stvarni, nadjeni)]
    kratke = [(r["e"] - r["s"]) < KRATKO_S for r in rec]
    # po vremenu: za svaku rečenicu trajanje preklapanja s odsječcima pravog (pridruženog) govornika
    dobro_s = 0.0
    for r in rec:
        for s in gov.get("odsjecci", []):
            if mapa.get(s["govornik"]) == r["govornik"]:
                dobro_s += max(0.0, min(r["e"], float(s["do"])) - max(r["s"], float(s["od"])))
    ukupno_s = sum(r["e"] - r["s"] for r in rec)
    n_stv = len(set(stvarni))
    n_nad = len(gov.get("govornici", []))
    krive = [{"s": r["s"], "e": r["e"], "govornik": r["govornik"], "dobio": n, "kao": mapa.get(n),
              "kratko": bool(k), "preklop": r.get("preklop")} for r, n, ok, k in zip(rec, nadjeni, tocne, kratke)
             if not ok]
    matrica = {}
    for v, n_ in zip(stvarni, nadjeni):
        red = matrica.setdefault(n_ or "—", {})
        red[str(v)] = red.get(str(v), 0) + 1
    out = {
        "recenica": len(rec), "kratkih": sum(kratke), "govornika": n_stv, "pronadeno": n_nad,
        "tocno": _udio(sum(tocne), len(rec)),
        "tocno_duge": _udio(sum(t for t, k in zip(tocne, kratke) if not k), len(rec) - sum(kratke)),
        "tocno_kratke": _udio(sum(t for t, k in zip(tocne, kratke) if k), sum(kratke)),
        "tocno_vecinom": _udio(sum(n is not None and vecina.get(n) == v for v, n in zip(stvarni, nadjeni)), len(rec)),
        "vrijeme": _udio(dobro_s, ukupno_s),
        "bez_govornika": sum(n is None for n in nadjeni),
        "pridruzivanje": {g: v for g, v in sorted(mapa.items())},
        "matrica": {g: dict(sorted(r.items())) for g, r in sorted(matrica.items(), key=lambda kv: (len(kv[0]), kv[0]))},
        "krive": krive[:40],
    }
    out["kratke_uzroci"], kk = uzroci_kratkih({"krive": krive}, gov.get("odsjecci", []))   # M19.1b4b
    out["krive_kratke"] = kk[:20]
    pj = (gov.get("grupiranje") or {}).get("podjela") or {}
    prag_pk = float(ref.get("preklop_prag", PREKLOP))
    if "kandidati" in pj:   # M19.1b4c2: je li podjela našla kratke spojene u tuđi odsječak
        out["podjela_kratkih"] = podjela_kratkih(kk, pj["kandidati"], prag_pk)
    if any("preklop" in r for r in rec):   # M19.1b4c3: koliko je krivih kratkih u preklopu (posao M19.2)
        out["kratke_preklop"] = preklop_kratkih(kk, prag_pk)
    out["trecine"] = po_trecinama(rec, tocne, ref.get("trajanje"))
    if any("preklop" in r for r in rec):  # M18.4a: pravi razgovor (AMI) — rečenice preko kojih govori netko drugi
        prag = float(ref.get("preklop_prag", PREKLOP))
        u = [r.get("preklop", 0.0) >= prag for r in rec]
        out["u_preklopu"] = sum(u)
        out["tocno_preklop"] = _udio(sum(t for t, x in zip(tocne, u) if x), sum(u))
        out["tocno_bez_preklopa"] = _udio(sum(t for t, x in zip(tocne, u) if not x), len(rec) - sum(u))
        cis = [not x and not k for x, k in zip(u, kratke)]
        out["tocno_duge_bez_preklopa"] = _udio(sum(t for t, c in zip(tocne, cis) if c), sum(cis))
    else:
        cis = [not k for k in kratke]
    # M18.4b1: po stvarnom govorniku — koga Shofe ne čuje (bez govornika) i koga brka
    out["po_glasu"] = {str(g): {"recenica": sum(v == g for v in stvarni),
                                "bez_govornika": sum(v == g and n is None for v, n in zip(stvarni, nadjeni)),
                                "duge_bez_preklopa": sum(v == g and c for v, c in zip(stvarni, cis)),
                                "tocno_duge_bez_preklopa": _udio(sum(v == g and c and t for v, c, t in
                                                                     zip(stvarni, cis, tocne)),
                                                                 sum(v == g and c for v, c in zip(stvarni, cis)))}
                       for g in sorted(set(stvarni), key=str)}
    gr = gov.get("grupiranje") or {}
    if gr.get("grozdovi"):
        kom = [g["govori_s"] for g in gr["grozdovi"] if g.get("komadic")]
        pravi = [g["govori_s"] for g in gr["grozdovi"] if not g.get("komadic")]
        out["grozdovi"] = {"sitnih": len(gr["grozdovi"]), "komadica": len(kom), "pravih": len(pravi),
                           "granica_s": gr.get("granica_komadica_s"), "najveci_komadic_s": max(kom, default=None),
                           "najmanji_pravi_s": min(pravi, default=None)}
    pp = promjena_preklopa(gov.get("odsjecci"))
    if pp:
        out["promjena_preklopa"] = pp
    if ref.get("rijeci"):
        out["titl"] = titl_po_govorniku(ref["rijeci"], gov.get("odsjecci", []))
    out["prolazi"] = bool(out["tocno"] is not None and out["tocno"] >= CILJ and n_nad == n_stv)
    return out


def titl_po_govorniku(rijeci, odsjecci):
    """M18.4b3: titl (SRT, titlovi.py) iz „savršenog transkripta” (riječi reference) s govornicima iz govornici.json
    kao kod Marka (govornici.assign_words) — bez govornika (do 0.99.45) i po govorniku. Jedinica titla = titl, ili
    redak s crticom u titlu izmjene dvojice. Mjeri: koliko jedinica miješa stvarne govornike, koliko riječi stoji u
    titlu tuđeg govornika (≠ većina jedinice), koliko je titlova i kratkih (< 1 s riječi) titlova.
    M18.4b3b (gornja granica): isti titl sa savršenim odsječcima (iz oznaka riječi, spojene pauze < MIN_PAUZA kao
    govornici.py) i sa savršenim riječima (svaka riječ svoj pravi govornik) — koliko miješanja ostaje zbog pravila
    upadice, koliko zbog pripisivanja riječi odsječcima, a koliko zbog segmentacije; uzroci tuđih riječi; titl bez
    pravila upadice; i riječ u preklopu odsječaka → govornik kraćeg odsječka (`preklop="kraci"`)."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    import titlovi
    ws = [{"t": r["t"], "s": float(r["s"]), "e": float(r["e"]), "_ref": str(r["govornik"]), "_i": i}
          for i, r in enumerate(rijeci)]
    if not ws:
        return None
    # „sa” = kako radi proizvod (zadano, ili SHOFE_GOVORNICI_PREKLOP); „najvece” = riječ u preklopu kao do 0.99.46
    sa = govornici.assign_words(ws, odsjecci) if odsjecci else [dict(w) for w in ws]
    staro = govornici.assign_words(ws, odsjecci, odgovor=False, preklop="") if odsjecci else [dict(w) for w in ws]
    out = {}
    for ime, niz in (("bez", [{k: v for k, v in w.items() if k != "g"} for w in sa]), ("staro", staro), ("sa", sa)):
        out[ime] = statistika_titla(niz)
    out["rijeci"] = len(ws)
    # M18.4b3b: gornja granica i uzroci
    preklop = rijeci_u_preklopu(ws)
    ref_seg = odsjecci_reference(rijeci)
    savrseni = govornici.assign_words(ws, ref_seg)
    savrsene = [dict(w, g=w["_ref"]) for w in ws]
    out["savrseni_odsjecci"] = statistika_titla(savrseni, preklop)
    out["savrsene_rijeci"] = statistika_titla(savrsene, preklop)
    if odsjecci:
        out["sa"] = statistika_titla(sa, preklop)
        out["najvece"] = statistika_titla(govornici.assign_words(ws, odsjecci, preklop=""), preklop)
        out["kraci"] = statistika_titla(govornici.assign_words(ws, odsjecci, preklop="kraci"), preklop)
    out["savrseni_najvece"] = statistika_titla(govornici.assign_words(ws, ref_seg, preklop=""), preklop)
    out["savrseni_kraci"] = statistika_titla(govornici.assign_words(ws, ref_seg, preklop="kraci"), preklop)
    # M18.4b3c: riječ u preklopu → najkraći odsječak u koji stane cijela (viri van → duži), uz nekoliko tolerancija
    for tol in TOLERANCIJE_STANE:
        k = _kljuc_stane(tol)
        if odsjecci:
            out[k] = statistika_titla(govornici.assign_words(ws, odsjecci, preklop="stane", tol=tol), preklop)
        out["savrseni_" + k] = statistika_titla(govornici.assign_words(ws, ref_seg, preklop="stane", tol=tol),
                                                preklop)
    # M18.4b3d: potvrda slušatelja preko tuđe nedovršene rečenice zadržana u titlu (kao do 0.99.47) — zadano je
    # izostavlja; „sa” / „savrsene_rijeci” su proizvod (zadano ili SHOFE_TITL_POTVRDE)
    if odsjecci:
        out["sa_zadrzi"] = statistika_titla(sa, preklop, potvrde="zadrzi")
        out["sa_izostavi"] = statistika_titla(sa, preklop, potvrde="izostavi")
    out["savrsene_zadrzi"] = statistika_titla(savrsene, preklop, potvrde="zadrzi")
    out["savrsene_izostavi"] = statistika_titla(savrsene, preklop, potvrde="izostavi")
    staro_up = titlovi.UPADICA_RIJECI
    try:
        titlovi.UPADICA_RIJECI = 0   # svaka riječ drugoga lomi titl (ili ide u titl s crticom)
        if odsjecci:
            out["sa_bez_upadice"] = statistika_titla(sa, preklop)
        out["savrsene_bez_upadice"] = statistika_titla(savrsene, preklop)
    finally:
        titlovi.UPADICA_RIJECI = staro_up
    out["u_preklopu_rijeci"] = sum(preklop)
    out["odsjecaka_reference"] = len(ref_seg)
    return out


# ---------------------------------------------------------------- M19.2a: titl s pravim prepoznavanjem govora

ASR_RUB = 0.3   # s: riječ prepoznavanja i riječ reference „iste” ako se dodiruju uz ovoliko razmaka
ASR_DALEKO = 2.0   # s: dalje od svake riječi reference → riječ prepoznavanja nema pravog govornika („?”)


def _norm_rijec(t):
    """Usporedba riječi prepoznavanja i reference: mala slova, bez interpunkcije i crtica („Mm-hmm,” = „mmhmm”).
    M19.2c2b: HTML entitet iz AMI oznaka („don&#39;t”, referenca.json prije ispravka) = isti znak („don't”)."""
    import html
    return re.sub(r"[\W_]", "", html.unescape(t or "").lower())


ASR_SKRACENICE = True   # M19.2c2: riječ prepoznavanja = dvije susjedne riječi reference („that” + „'s”) i obrnuto


def poravnaj_asr(asr, ref, rub=ASR_RUB, daleko=ASR_DALEKO, skracenice=None):
    """M19.2a: riječi prepoznavanja govora [{w|t, s, e}] → pravi govornik iz riječi reference [{t, s, e, govornik}].
    Svaka riječ prepoznavanja traži neiskorištenu riječ reference istog teksta koja se s njom dodiruje (± `rub` s;
    najbliža sredinom) — to je „pogođena” riječ i nosi govornika. Bez nje (prepoznavanje je riječ krivo napisalo)
    govornik je onaj čije riječi reference najviše prekrivaju riječ (± rub), inače najbliža riječ reference do
    `daleko` s, inače „?” (izmišljeno u tišini). Vrati (riječi s `_ref`, `_i`, `_par` = indeks riječi reference ili
    None, `_isti` = isti tekst; skup pogođenih indeksa reference).
    M19.2c2 (`skracenice`, zadano ASR_SKRACENICE): AMI piše skraćenice kao dvije riječi („We” + „'ve”, „do” +
    „n't”), whisper kao jednu („We've”) — riječ bez para (nakon svih parova istog teksta) uzme **dvije susjedne
    riječi reference istog govornika** (razmak ≤ `rub`) koje zajedno daju isti tekst (`_parovi` = oba indeksa,
    `_spoj` = „skracenica”); i obrnuto, **dvije susjedne riječi prepoznavanja** bez para = jedna riječ reference
    („every” + „one” = „everyone”, `_spoj` = „rastavljeno”; obje nose isti `_par`)."""
    import bisect
    skracenice = ASR_SKRACENICE if skracenice is None else skracenice
    rs = sorted(({"t": r["t"], "s": float(r["s"]), "e": float(r["e"]), "g": str(r["govornik"]),
                  "n": _norm_rijec(r["t"])} for r in ref), key=lambda r: (r["s"], r["e"]))
    starts = [r["s"] for r in rs]
    ws = []
    for i, w in enumerate(sorted(asr, key=lambda w: (float(w["s"]), float(w["e"])))):
        tekst = w.get("t") if w.get("t") is not None else w.get("w", "")
        ws.append({"tekst": tekst, "s": float(w["s"]), "e": float(w["e"]), "n": _norm_rijec(tekst)})

    def kandidati(x):
        lo = bisect.bisect_left(starts, x["s"] - rub - 30.0)   # riječ reference traje najviše ~30 s
        hi = bisect.bisect_right(starts, x["e"] + rub)
        return [k for k in range(lo, hi) if rs[k]["e"] >= x["s"] - rub]

    def sred(x):
        return (x["s"] + x["e"]) / 2

    # 1. prolaz: isti tekst (kao M19.2a — nepogođene riječi ništa ne troše, pa je redoslijed prolaza svejedno)
    koristene, parovi, spoj = set(), {}, {}
    for i, x in enumerate(ws):
        isti = [k for k in kandidati(x) if k not in koristene and x["n"] and rs[k]["n"] == x["n"]]
        if isti:
            par = min(isti, key=lambda k: abs(sred(rs[k]) - sred(x)))
            koristene.add(par)
            parovi[i] = [par]
    if skracenice:
        sljedeca = {}   # indeks riječi reference → sljedeća riječ istog govornika
        zadnja = {}
        for k, r in enumerate(rs):
            if r["g"] in zadnja:
                sljedeca[zadnja[r["g"]]] = k
            zadnja[r["g"]] = k
        # 2a. riječ prepoznavanja = dvije susjedne riječi reference („that's” = „that” + „'s”)
        for i, x in enumerate(ws):
            if i in parovi or not x["n"]:
                continue
            moguce = []
            for k in kandidati(x):
                k2 = sljedeca.get(k)
                if (k2 is not None and k not in koristene and k2 not in koristene and rs[k]["n"] and rs[k2]["n"]
                        and rs[k2]["s"] - rs[k]["e"] <= rub and rs[k]["n"] + rs[k2]["n"] == x["n"]):
                    moguce.append((k, k2))
            if moguce:
                k, k2 = min(moguce, key=lambda p: abs((rs[p[0]]["s"] + rs[p[1]]["e"]) / 2 - sred(x)))
                koristene.update((k, k2))
                parovi[i] = [k, k2]
                spoj[i] = "skracenica"
        # 2b. dvije susjedne riječi prepoznavanja = jedna riječ reference („every one” = „everyone”)
        for i in range(len(ws) - 1):
            x, y = ws[i], ws[i + 1]
            if i in parovi or i + 1 in parovi or not x["n"] or not y["n"] or y["s"] - x["e"] > rub:
                continue
            oba = {"s": x["s"], "e": y["e"]}
            isti = [k for k in kandidati(oba) if k not in koristene and rs[k]["n"] == x["n"] + y["n"]]
            if isti:
                par = min(isti, key=lambda k: abs(sred(rs[k]) - sred(oba)))
                koristene.add(par)
                parovi[i] = parovi[i + 1] = [par]
                spoj[i] = spoj[i + 1] = "rastavljeno"
    out = []
    for i, x in enumerate(ws):
        s, e = x["s"], x["e"]
        par = parovi.get(i, [None])[0]
        if par is not None:
            g = rs[par]["g"]
        elif (kand := kandidati(x)):
            po = {}
            for k in kand:
                po[rs[k]["g"]] = po.get(rs[k]["g"], 0.0) + max(0.0, min(e + rub, rs[k]["e"]) - max(s - rub, rs[k]["s"]))
            g = max(sorted(po), key=po.get)
        else:
            k = bisect.bisect_left(starts, sred(x))
            blizu = [j for j in (k - 1, k) if 0 <= j < len(rs)]
            j = min(blizu, key=lambda j: min(abs(rs[j]["s"] - sred(x)), abs(rs[j]["e"] - sred(x))), default=None)
            g = rs[j]["g"] if j is not None and min(abs(rs[j]["s"] - sred(x)), abs(rs[j]["e"] - sred(x))) <= daleko \
                else "?"
        w = {"t": x["tekst"].strip(), "w": x["tekst"].strip(), "s": s, "e": e, "_ref": g, "_i": i, "_par": par,
             "_isti": par is not None}
        if i in spoj:
            w["_spoj"] = spoj[i]
            w["_parovi"] = list(parovi[i])
        out.append(w)
    return out, koristene, rs


def spojeva_asr(ws):
    """M19.2c2: koliko riječi prepoznavanja je poravnano kao skraćenica / rastavljena riječ, i najčešće riječi bez
    para (za sljedeću vrstu razlike u pisanju)."""
    from collections import Counter
    bez = Counter(_norm_rijec(w["t"]) for w in ws if w.get("_par") is None and _norm_rijec(w["t"]))
    return {"skracenica": sum(w.get("_spoj") == "skracenica" for w in ws),
            "rastavljeno": sum(w.get("_spoj") == "rastavljeno" for w in ws) // 2,
            "bez_para": sum(w.get("_par") is None for w in ws),
            "najcesce_bez_para": [[t, n] for t, n in bez.most_common(12)]}


def titl_asr(ref_rijeci, asr, odsjecci, do_s=None, skracenice=None):
    """M19.2a: titl po govorniku iz PRAVOG prepoznavanja govora (transcript.json, kakav ima Marko) umjesto
    „savršenog transkripta” AMI-ja. Riječi prepoznavanja dobiju pravog govornika poravnanjem s referencom
    (`poravnaj_asr`). Mjeri: koliko riječi reference prepoznavanje napiše — u preklopu (netko drugi govori u isto
    vrijeme) i bez njega (ograda M18.4b3b: kratka potvrda preko tuđe rečenice obično nestane iz transkripta);
    miješane titlove s govornicima iz govornici.json (proizvod), sa savršenim odsječcima i sa savršenim riječima —
    i za usporedbu iste mjere na riječima reference u istom vremenu (kao tablice M18.4b3).
    M19.2c2: `skracenice` (zadano ASR_SKRACENICE) — poravnanje skraćenica i rastavljenih riječi (`poravnaj_asr`);
    riječ s dvije riječi reference je u preklopu ako je ijedna od njih."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    do_s = float(do_s) if do_s else None
    ref = [r for r in ref_rijeci if do_s is None or float(r["e"]) <= do_s]
    asr = [w for w in asr if do_s is None or float(w["s"]) < do_s]
    if not ref or not asr:
        return None
    ws_ref = [{"t": r["t"], "s": float(r["s"]), "e": float(r["e"]), "_ref": str(r["govornik"]), "_i": i}
              for i, r in enumerate(sorted(ref, key=lambda r: (float(r["s"]), float(r["e"]))))]
    preklop_ref = rijeci_u_preklopu(ws_ref)
    ws, pogodjene, _ = poravnaj_asr(asr, [dict(w, govornik=w["_ref"]) for w in ws_ref], skracenice=skracenice)
    # rs je isti poredak kao ws_ref (oboje po (s, e)), pa indeks para = indeks u preklop_ref
    preklop = [bool(w["_par"] is not None and any(preklop_ref[k] for k in w.get("_parovi") or [w["_par"]]))
               for w in ws]
    segs = [x for x in odsjecci or [] if do_s is None or float(x["od"]) < do_s]
    ref_seg = odsjecci_reference(ref)
    u_pr = sum(preklop_ref)
    pog_pr = sum(1 for k in pogodjene if preklop_ref[k])
    out = {"do_s": do_s, "rijeci_reference": len(ws_ref), "rijeci_asr": len(ws),
           "pogodjenih": len(pogodjene), "udio_pogodjenih": _udio(len(pogodjene), len(ws_ref)),
           "reference_u_preklopu": u_pr, "pogodjenih_u_preklopu": pog_pr,
           "udio_pogodjenih_u_preklopu": _udio(pog_pr, u_pr),
           "udio_pogodjenih_bez_preklopa": _udio(len(pogodjene) - pog_pr, len(ws_ref) - u_pr),
           "asr_istih": sum(w["_isti"] for w in ws), "asr_bez_govornika": sum(w["_ref"] == "?" for w in ws),
           "asr_u_preklopu": sum(preklop), "skracenice": ASR_SKRACENICE if skracenice is None else skracenice,
           "spojevi": spojeva_asr(ws)}
    sa = govornici.assign_words(ws, segs) if segs else [dict(w) for w in ws]
    out["asr"] = {"bez": statistika_titla([{k: v for k, v in w.items() if k != "g"} for w in sa]),
                  "sa": statistika_titla(sa, preklop),
                  "savrseni_odsjecci": statistika_titla(govornici.assign_words(ws, ref_seg), preklop),
                  "savrsene_rijeci": statistika_titla([dict(w, g=w["_ref"]) for w in ws], preklop)}
    sa_ref = govornici.assign_words(ws_ref, segs) if segs else [dict(w) for w in ws_ref]
    out["referenca"] = {"sa": statistika_titla(sa_ref, preklop_ref),
                        "savrseni_odsjecci": statistika_titla(govornici.assign_words(ws_ref, ref_seg), preklop_ref),
                        "savrsene_rijeci": statistika_titla([dict(w, g=w["_ref"]) for w in ws_ref], preklop_ref)}
    # M19.2c1: zašto je titl prepoznavanja miješan — uzrok svake tuđe riječi i svakog miješanog titla
    out["uzroci_mijesanih"] = uzroci_mijesanih_asr(ws, ws_ref, preklop, segs, ref_seg)
    return out


# --- M19.2c1: uzroci miješanih titlova s pravim prepoznavanjem ----------------------------------------------------
UZROCI_TITLA = ("bez_para", "kriv_u_preklopu", "kriv_vrijeme", "kriv_odsjecak", "upadica", "vecina_kriva")
UZROCI_OPIS = {
    "bez_para": "riječ prepoznavanja bez iste riječi u referenci (krivo napisana / izmišljena — govornik nagađan)",
    "kriv_u_preklopu": "kriv govornik riječi, a riječ je u preklopu (netko drugi govori u isto vrijeme)",
    "kriv_vrijeme": "kriv govornik riječi bez preklopa — s vremenom riječi iz reference bila bi točna "
                    "(vrijeme riječi u prepoznavanju)",
    "kriv_odsjecak": "kriv govornik riječi bez preklopa i s vremenom iz reference (odsječci)",
    "upadica": "riječ ima pravog govornika, ali ju je pravilo upadice stavilo u tuđi titl",
    "vecina_kriva": "riječ ima pravog govornika, a većina titla je kriva",
}
PRIMJERA_PO_UZROKU = 3


def _jedinice_titla(niz, potvrde=None):
    """Kao statistika_titla: titlovi.group_words → jedinice (titl, ili redak s crticom u titlu izmjene dvojice)."""
    sys.path.insert(0, str(SCRIPTS))
    import titlovi
    jedinice = []
    for g in titlovi.group_words(niz, potvrde):
        gov = list(dict.fromkeys(w.get("_gt") for w in g))
        if len(gov) == 2 and all(gov):
            jedinice += [[w for w in g if w.get("_gt") == x] for x in gov]
        else:
            jedinice.append(g)
    return jedinice


def _mapa_govornika(niz):
    po = {}
    for w in niz:
        if w.get("g"):
            red = po.setdefault(w["g"], {})
            red[w["_ref"]] = red.get(w["_ref"], 0) + 1
    return {g: max(sorted(r), key=r.get) for g, r in po.items()}


def razvrstaj_mijesane(niz, preklop=None, g_ref_vremena=None, primjera=PRIMJERA_PO_UZROKU):
    """M19.2c1: riječi titla [{t, s, e, _ref, _i, _par, (g)}] → uzrok svake riječi u tuđem titlu (≠ većina
    jedinice) i svake miješane jedinice (uzrok većine njenih tuđih riječi; jednako → redom UZROCI_TITLA):
    `bez_para` (prepoznavanje nema tu riječ u referenci — pravi govornik je nagađan), `kriv_u_preklopu`,
    `kriv_vrijeme` (s vremenom riječi iz reference, `g_ref_vremena` {_i: g}, govornik bi bio pravi),
    `kriv_odsjecak`, `upadica` (pravi govornik, ali titlovi.govornici_titla ju je pripisao okolnom govorniku),
    `vecina_kriva`. Uz to udio miješanih kad se jedinice s `bez_para` ne broje (čisto od nesigurnosti poravnanja)
    i nekoliko primjera po uzroku („A: so we | B*: yeah” — * = tuđa riječ)."""
    jedinice = _jedinice_titla(niz)
    mapa = _mapa_govornika(niz)
    rijeci = dict.fromkeys(UZROCI_TITLA, 0)
    jed = dict.fromkeys(UZROCI_TITLA, 0)
    primjeri = {}
    mijesanih = sigurnih = sigurnih_mijesanih = 0

    def uzrok(w):
        if w.get("_par", 0) is None:
            return "bez_para"
        g = w.get("g")
        if g is not None and mapa.get(g) != w["_ref"]:
            i = w.get("_i")
            if preklop and i is not None and preklop[i]:
                return "kriv_u_preklopu"
            if g_ref_vremena is not None and mapa.get(g_ref_vremena.get(i)) == w["_ref"]:
                return "kriv_vrijeme"
            return "kriv_odsjecak"
        if g is not None and w.get("_gt") is not None and w["_gt"] != g:
            return "upadica"
        return "vecina_kriva"

    for j in jedinice:
        refs = [w["_ref"] for w in j]
        vecina = max(sorted(set(refs)), key=refs.count)
        tudje = [uzrok(w) for w in j if w["_ref"] != vecina]
        ima_bez = any(w.get("_par", 0) is None for w in j)
        if not ima_bez:
            sigurnih += 1
        if not tudje:
            continue
        mijesanih += 1
        sigurnih_mijesanih += not ima_bez
        for u in tudje:
            rijeci[u] += 1
        glavni = max(UZROCI_TITLA, key=lambda u: (tudje.count(u), -UZROCI_TITLA.index(u)))
        jed[glavni] += 1
        p = primjeri.setdefault(glavni, [])
        if len(p) < primjera:
            dijelovi, prije = [], None
            for w in j:
                oznaka = w["_ref"] + ("*" if w["_ref"] != vecina else "")
                t = (w.get("t") or "").strip()
                if oznaka != prije:
                    dijelovi.append(f"{oznaka}: {t}")
                else:
                    dijelovi[-1] += " " + t
                prije = oznaka
            p.append(f"{j[0]['s']:.1f} s — " + " | ".join(dijelovi))
    return {"jedinica": len(jedinice), "mijesanih": mijesanih, "udio_mijesanih": _udio(mijesanih, len(jedinice)),
            "po_uzroku": jed, "rijeci_po_uzroku": rijeci,
            "jedinica_bez_nesigurnih": sigurnih, "mijesanih_bez_nesigurnih": sigurnih_mijesanih,
            "udio_mijesanih_bez_nesigurnih": _udio(sigurnih_mijesanih, sigurnih), "primjeri": primjeri}


def uzroci_mijesanih_asr(ws, ws_ref, preklop, segs, ref_seg):
    """M19.2c1: razvrstaj_mijesane za titl prepoznavanja sa stvarnim odsječcima (proizvod), savršenim odsječcima i
    savršenim riječima. Za `kriv_vrijeme` riječi s parom u referenci dobiju vrijeme te riječi reference i govornika
    iz istih odsječaka (assign_words na cijelom nizu, kao proizvod)."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    po_ref_vremenu = [dict(w, s=ws_ref[w["_par"]]["s"], e=ws_ref[(w.get("_parovi") or [w["_par"]])[-1]]["e"])
                      if w.get("_par") is not None else dict(w) for w in ws]
    out = {}
    for ime, odsj in (("sa", segs), ("savrseni_odsjecci", ref_seg)):
        if not odsj:
            continue
        niz = govornici.assign_words(ws, odsj)
        g_rv = {w["_i"]: w.get("g") for w in govornici.assign_words(po_ref_vremenu, odsj)}
        out[ime] = razvrstaj_mijesane(niz, preklop, g_rv)
    out["savrsene_rijeci"] = razvrstaj_mijesane([dict(w, g=w["_ref"]) for w in ws], preklop)
    return out


# --- M19.2c3a: govornik riječi u preklopu i pravilo upadice s pravim prepoznavanjem ---------------------------------
# Pravilo `stane` (M18.4b3c, zadano od 0.99.47) i pravilo upadice (M18.4b3) ugođeni su na „savršenom transkriptu”
# AMI-ja, u kojem svaka potvrda preko tuđe rečenice postoji kao riječ s točnim vremenom. Whisper u preklopu piše
# uglavnom jedan tok (M19.2a: 38–51 % riječi u preklopu) i vremena riječi su mu manje točna. Načini se računaju iz
# istih riječi i odsječaka (bez novog prepoznavanja): (oznaka, argumenti govornici.assign_words, konstante titlovi.py).
NACINI_PREKLOPA_ASR = (
    ("stane", {"preklop": "stane"}, {}),                               # zadano od 0.99.47
    ("najvece", {"preklop": ""}, {}),                                  # do 0.99.46
    ("kraci", {"preklop": "kraci"}, {}),
    ("stane_tol02", {"preklop": "stane", "tol": 0.2}, {}),
    ("stane_tol03", {"preklop": "stane", "tol": 0.3}, {}),
    ("dubina", {"preklop": "dubina"}, {}),                             # odsječak u kojem je riječ najdublje
    ("prijelaz", {"preklop": "prijelaz"}, {}),                         # stane u gnijezdu, dubina na prijelazu
    ("bez_upadice", {"preklop": "stane"}, {"UPADICA_RIJECI": 0}),      # svaka riječ drugoga lomi titl
    ("upadica3", {"preklop": "stane"}, {"UPADICA_RIJECI": 3, "UPADICA_S": 1.5}),
)


def nacini_preklopa_asr(ref_rijeci, asr, odsjecci, do_s=None, nacini=NACINI_PREKLOPA_ASR, skracenice=None):
    """M19.2c3a: titl po govorniku iz pravog prepoznavanja (i, za usporedbu, iz riječi reference) uz svaki način
    pripisivanja riječi u preklopu odsječaka i pravila upadice (`NACINI_PREKLOPA_ASR`): miješanih titlova, uzroci (`razvrstaj_mijesane`),
    titlova, kratkih, izostavljenih potvrda i od njih „izgubljenih” riječi govornika. Samo stvarni odsječci
    (govornici.json — kako radi proizvod)."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    do_s = float(do_s) if do_s else None
    ref = [r for r in ref_rijeci if do_s is None or float(r["e"]) <= do_s]
    asr = [w for w in asr if do_s is None or float(w["s"]) < do_s]
    segs = [x for x in odsjecci or [] if do_s is None or float(x["od"]) < do_s]
    if not ref or not asr or not segs:
        return None
    ws_ref = [{"t": r["t"], "s": float(r["s"]), "e": float(r["e"]), "_ref": str(r["govornik"]), "_i": i}
              for i, r in enumerate(sorted(ref, key=lambda r: (float(r["s"]), float(r["e"]))))]
    preklop_ref = rijeci_u_preklopu(ws_ref)
    ws, _, _ = poravnaj_asr(asr, [dict(w, govornik=w["_ref"]) for w in ws_ref], skracenice=skracenice)
    preklop = [bool(w["_par"] is not None and any(preklop_ref[k] for k in w.get("_parovi") or [w["_par"]]))
               for w in ws]
    import titlovi
    sp = spojeva_asr(ws)
    out = {"do_s": do_s, "nacini": {}, "bez_para": sp["bez_para"], "skracenica": sp["skracenica"],
           "najcesce_bez_para": sp["najcesce_bez_para"][:6]}
    for oznaka, kw, konst in nacini:
        staro = {k: getattr(titlovi, k) for k in konst}
        try:
            for k, v in konst.items():
                setattr(titlovi, k, v)
            niz = govornici.assign_words(ws, segs, **kw)
            st = statistika_titla(niz, preklop)
            uz = razvrstaj_mijesane(niz, preklop)
            st_ref = statistika_titla(govornici.assign_words(ws_ref, segs, **kw), preklop_ref)
        finally:
            for k, v in staro.items():
                setattr(titlovi, k, v)
        out["nacini"][oznaka] = {
            "asr": {k: st.get(k) for k in ("jedinica", "mijesanih", "udio_mijesanih", "titlova", "kratkih_titlova",
                                          "izostavljenih", "izgubljenih", "rijeci_tudih")},
            "uzroci": {k: uz[k] for k in ("po_uzroku", "udio_mijesanih_bez_nesigurnih", "mijesanih_bez_nesigurnih",
                                          "jedinica_bez_nesigurnih", "primjeri")},
            "referenca": {k: st_ref.get(k) for k in ("jedinica", "mijesanih", "udio_mijesanih", "izgubljenih")}}
        if oznaka == nacini[0][0]:
            out["dijagnoza"] = dijagnoza_preklopa(niz, segs, preklop)
    return out


def dijagnoza_preklopa(niz, segs, preklop, primjera=6):
    """M19.2c3a: riječi prepoznavanja s krivim govornikom u preklopu (zadani način) — može li ih ijedno pravilo
    pripisivanja popraviti? `s_pravim_odsjeckom`: odsječak govornika koji odgovara pravom govorniku (po većini riječi)
    pokriva barem pola riječi — pravilo je izabralo krivi od dvaju; od toga `stane_u_pravi` (cijela unutar ± 0,1 s)
    i `pravi_dulji` (pravi odsječak je dulji od izabranog — `stane` / `kraci` biraju kraći); `bez_pravog_odsjecka`:
    segmentacija pravog govornika tu nije čula — nijedno pravilo ne pomaže."""
    mapa = _mapa_govornika(niz)
    gs_po_ref = {}
    for g, r in mapa.items():
        gs_po_ref.setdefault(r, set()).add(g)
    out = {"krivih_u_preklopu": 0, "s_pravim_odsjeckom": 0, "stane_u_pravi": 0, "pravi_dulji": 0,
           "bez_pravog_odsjecka": 0, "primjeri": []}
    for k, w in enumerate(niz):
        i = w.get("_i")
        if w.get("_par") is None or not (preklop and i is not None and preklop[i]):
            continue
        if mapa.get(w.get("g")) == w["_ref"]:
            continue
        out["krivih_u_preklopu"] += 1
        dur = max(w["e"] - w["s"], 1e-3)
        pokriva = [x for x in segs if x["govornik"] in gs_po_ref.get(w["_ref"], ())
                   and min(x["do"], w["e"]) - max(x["od"], w["s"]) >= 0.5 * dur]
        izabrani = [x for x in segs if x["govornik"] == w.get("g") and x["od"] < w["e"] and x["do"] > w["s"]]
        if pokriva:
            out["s_pravim_odsjeckom"] += 1
            out["stane_u_pravi"] += any(x["od"] - 0.1 <= w["s"] and w["e"] <= x["do"] + 0.1 for x in pokriva)
            out["pravi_dulji"] += bool(izabrani) and max(x["do"] - x["od"] for x in pokriva) > \
                max(x["do"] - x["od"] for x in izabrani)
        else:
            out["bez_pravog_odsjecka"] += 1
        if len(out["primjeri"]) < primjera:
            okolo = " ".join(f"{x.get('t', '').strip()}" + ("*" if x is w else "") for x in niz[max(0, k - 3):k + 4])
            odsj = "; ".join(f"{x['govornik']}={mapa.get(x['govornik'], '?')} {x['od']:.2f}–{x['do']:.2f}"
                             for x in segs if x["od"] < w["e"] + 0.5 and x["do"] > w["s"] - 0.5)
            out["primjeri"].append(f"{w['s']:.2f}–{w['e']:.2f} „{w.get('t', '').strip()}” pravi {w['_ref']}, dobio "
                                   f"{w.get('g')}={mapa.get(w.get('g'), '?')} — {okolo} — odsječci: {odsj}")
    return out


def tablica_nacina_preklopa(zapisi):
    """M19.2c3a: markdown tablica — miješanih titlova po načinu riječi u preklopu (prepoznavanje · referenca)."""
    zap = [z for z in zapisi if z.get("nacini_preklopa")]
    if not zap:
        return ""
    nacini = list(dict.fromkeys(n for z in zap for n in z["nacini_preklopa"]["nacini"]))
    red = ["| snimka | " + " | ".join(nacini) + " |", "|---|" + "---|" * len(nacini)]
    for z in zap:
        nn = z["nacini_preklopa"]["nacini"]
        cel = []
        for n in nacini:
            x = nn.get(n)
            if not x:
                cel.append("—")
                continue
            a, r, u = x["asr"], x["referenca"], x["uzroci"]
            cel.append(f"{_pc(a['udio_mijesanih'])} ({a['mijesanih']} / {a['jedinica']}; bez nes. "
                       f"{_pc(u['udio_mijesanih_bez_nesigurnih'])}; izgub. {a['izgubljenih']}) · ref. "
                       f"{_pc(r['udio_mijesanih'])}")
        red.append(f"| {z.get('ime', '?')} | " + " | ".join(cel) + " |")
    zbroj = []
    for n in nacini:
        m = sum(z["nacini_preklopa"]["nacini"].get(n, {}).get("asr", {}).get("mijesanih") or 0 for z in zap)
        j = sum(z["nacini_preklopa"]["nacini"].get(n, {}).get("asr", {}).get("jedinica") or 0 for z in zap)
        zbroj.append(f"**{_pc(_udio(m, j))}** ({m} / {j})")
    red.append("| **ukupno** | " + " | ".join(zbroj) + " |")
    return "\n".join(red)


def uzroci_nacina_preklopa(zapisi):
    """Retci: uzroci miješanih titlova po načinu (prepoznavanje) i primjeri za načine različite od zadanog."""
    out = []
    for z in zapisi:
        npz = z.get("nacini_preklopa") or {}
        if "bez_para" in npz:
            out.append(f"- {z.get('ime', '?')}: riječi prepoznavanja bez para {npz['bez_para']} (skraćenica "
                       f"{npz['skracenica']}); najčešće " + ", ".join(f"„{t}” {n}" for t, n in npz["najcesce_bez_para"]))
        d = npz.get("dijagnoza")
        if d:
            out.append(f"- {z.get('ime', '?')}: krivih riječi u preklopu (zadano) {d['krivih_u_preklopu']}: s odsječkom "
                       f"pravog govornika {d['s_pravim_odsjeckom']} (cijela u njemu {d['stane_u_pravi']}, pravi dulji "
                       f"{d['pravi_dulji']}), bez njega {d['bez_pravog_odsjecka']}")
            out += [f"  - {p}" for p in d["primjeri"]]
        nn = (z.get("nacini_preklopa") or {}).get("nacini") or {}
        for n, x in nn.items():
            po = x["uzroci"]["po_uzroku"]
            out.append(f"- {z.get('ime', '?')} [{n}]: " + (" · ".join(f"{UZROCI_KRATKO[k]} {v}"
                                                                     for k, v in po.items() if v) or "ništa"))
            if n != NACINI_PREKLOPA_ASR[0][0]:
                for k, pr in (x["uzroci"].get("primjeri") or {}).items():
                    if k in ("kriv_u_preklopu", "vecina_kriva", "upadica"):
                        out += [f"  - {UZROCI_KRATKO[k]}: {p}" for p in pr[:2]]
    return out


BEZ_PARA_DIJAG = ("dont", "its", "thats", "im")


def primjeri_bez_para(ref_rijeci, asr, do_s=None, rijeci=BEZ_PARA_DIJAG, po_rijeci=2, okolo=1.0):
    """M19.2c2b: kako referenca piše riječi koje prepoznavanje napiše, a poravnanje im ne nađe para („dont”, „its”):
    za nekoliko takvih riječi prepoznavanja ispiše riječi reference ± `okolo` s (tekst, vrijeme, govornik)."""
    do_s = float(do_s) if do_s else None
    ref = sorted((r for r in ref_rijeci if do_s is None or float(r["e"]) <= do_s), key=lambda r: float(r["s"]))
    asr = [w for w in asr if do_s is None or float(w["s"]) < do_s]
    ws, _, _ = poravnaj_asr(asr, ref)
    out, broj = [], {}
    for w in ws:
        n = _norm_rijec(w["t"])
        if w.get("_par") is not None or n not in rijeci or broj.get(n, 0) >= po_rijeci:
            continue
        broj[n] = broj.get(n, 0) + 1
        blizu = [r for r in ref if float(r["e"]) >= w["s"] - okolo and float(r["s"]) <= w["e"] + okolo]
        out.append(f"„{w['t']}” {w['s']:.2f}–{w['e']:.2f} → referenca: " + " ".join(
            f"{r['t']}[{float(r['s']):.2f}–{float(r['e']):.2f} {r['govornik']}]" for r in blizu))
    return out


def preklop_iz_datoteka(rad, ami=None):
    """M19.2c3a: `nacini_preklopa_asr` iz spremljenih datoteka posla `asr` (RAD/titl_asr.json, RAD/asr/transcript.json,
    RAD/govornici_auto.json; referenca.json iz AMI/<ime>/ ili RAD/) → RAD/preklop_asr.json. Bez novog prepoznavanja:
    isti zapis iz artefakta `govornici-asr` bilo kojeg pokretanja."""
    rad = Path(rad)
    ime = rad.name
    ref_p = next((p for p in ([Path(ami) / ime / "referenca.json"] if ami else []) + [rad / "referenca.json"]
                  if p.exists()), None)
    tr_p, gp = rad / "asr" / "transcript.json", rad / "govornici_auto.json"
    if ref_p is None or not tr_p.exists() or not gp.exists():
        print(f"{ime}: nema referenca.json / asr/transcript.json / govornici_auto.json — preskačem")
        return None
    zap = _load(rad / "titl_asr.json") if (rad / "titl_asr.json").exists() else {}
    minuta = zap.get("minuta") or 10
    np_ = nacini_preklopa_asr(_load(ref_p).get("rijeci") or [], _load(tr_p).get("words") or [],
                              _load(gp).get("odsjecci") or [], float(minuta) * 60 if minuta else None)
    z = {"ime": ime, "minuta": minuta, "nacini_preklopa": np_,
         "primjeri_bez_para": primjeri_bez_para(_load(ref_p).get("rijeci") or [], _load(tr_p).get("words") or [],
                                                float(minuta) * 60 if minuta else None)}
    (rad / "preklop_asr.json").write_text(json.dumps(z, ensure_ascii=False, indent=1), encoding="utf-8")
    if np_:
        print(f"{ime}: " + " · ".join(f"{n} {_pc(x['asr']['udio_mijesanih'])}" for n, x in np_["nacini"].items()))
    return z


UZROCI_KRATKO = {"bez_para": "bez para", "kriv_u_preklopu": "kriv u preklopu", "kriv_vrijeme": "kriv: vrijeme",
                 "kriv_odsjecak": "kriv: odsječak", "upadica": "upadica", "vecina_kriva": "većina kriva"}


def redak_uzroka(u):
    """„13 % (40 / 300): bez para 20 · kriv u preklopu 8 · …; bez nesigurnih 7 %”."""
    if not u:
        return "—"
    dijelovi = [f"{UZROCI_KRATKO[k]} {v}" for k, v in u["po_uzroku"].items() if v]
    return (f"{_pc(u['udio_mijesanih'])} ({u['mijesanih']} / {u['jedinica']}): "
            f"{' · '.join(dijelovi) or 'ništa'}; bez nesigurnih {_pc(u['udio_mijesanih_bez_nesigurnih'])}")


def tablica_uzroka(zapisi):
    """M19.2c1: markdown tablica — miješani titlovi prepoznavanja po uzroku (jedinice; riječi u zagradi)."""
    zap = [z for z in zapisi if ((z.get("titl") or {}).get("uzroci_mijesanih"))]
    if not zap:
        return ""
    red = ["| snimka | govornici | miješanih | " + " | ".join(UZROCI_KRATKO[k] for k in UZROCI_TITLA)
           + " | miješanih bez nesigurnih |", "|---|---|---|" + "---|" * len(UZROCI_TITLA) + "---|"]
    for z in zap:
        um = z["titl"]["uzroci_mijesanih"]
        for ime, opis in (("sa", "stvarni"), ("savrseni_odsjecci", "savršeni odsječci"),
                          ("savrsene_rijeci", "savršene riječi")):
            u = um.get(ime)
            if not u:
                continue
            red.append(f"| {z.get('ime', '?')} | {opis} | {_pc(u['udio_mijesanih'])} ({u['mijesanih']}) | "
                       + " | ".join(f"{u['po_uzroku'][k]} ({u['rijeci_po_uzroku'][k]})" for k in UZROCI_TITLA)
                       + f" | {_pc(u['udio_mijesanih_bez_nesigurnih'])} ({u['mijesanih_bez_nesigurnih']}) |")
    return "\n".join(red)


def primjeri_uzroka(zapisi, samo=("sa",)):
    """Retci s primjerima miješanih titlova po uzroku (za log)."""
    out = []
    for z in zapisi:
        um = (z.get("titl") or {}).get("uzroci_mijesanih") or {}
        for ime in samo:
            for k, pr in ((um.get(ime) or {}).get("primjeri") or {}).items():
                for p in pr:
                    out.append(f"- {z.get('ime', '?')} [{ime}] {UZROCI_KRATKO.get(k, k)}: {p}")
    return out


def _mij(t, k):
    x = (t or {}).get(k) or {}
    return x.get("udio_mijesanih")


def redak_asr(t):
    """Jedan redak za log / tablicu: miješanih titlova referenca → prepoznavanje (stvarni / savršeni govornici)."""
    if not t:
        return "—"
    a, r = t["asr"], t["referenca"]
    return (f"riječi napisano {_pc(t['udio_pogodjenih'])} (u preklopu {_pc(t['udio_pogodjenih_u_preklopu'])}, "
            f"bez {_pc(t['udio_pogodjenih_bez_preklopa'])}); miješanih titlova referenca → prepoznavanje: "
            f"stvarni {_pc(_mij(r, 'sa'))} → {_pc(_mij(a, 'sa'))}, savršeni odsječci "
            f"{_pc(_mij(r, 'savrseni_odsjecci'))} → {_pc(_mij(a, 'savrseni_odsjecci'))}, savršene riječi "
            f"{_pc(_mij(r, 'savrsene_rijeci'))} → {_pc(_mij(a, 'savrsene_rijeci'))}; bez govornika "
            f"{_pc(_mij(a, 'bez'))}")


def tablica_asr(zapisi):
    """M19.2a: markdown tablica iz titl_asr.json više snimki."""
    zap = [z for z in zapisi if z.get("titl")]
    if not zap:
        return ""
    red = ["| snimka | min | riječi reference napisane: sve · u preklopu · bez | riječi prepoznavanja u preklopu "
           "| miješanih titlova stvarni: referenca → prepoznavanje | savršeni odsječci | savršene riječi "
           "| bez govornika (prepoznavanje) | tuđe riječi krivog govornika u preklopu (prepoznavanje) |",
           "|---|---|---|---|---|---|---|---|---|"]
    for z in zap:
        t = z["titl"]
        a, r = t["asr"], t["referenca"]
        uz = (a.get("sa") or {}).get("uzroci") or {}
        red.append(
            f"| {z.get('ime', '?')} | {round((t.get('do_s') or 0) / 60)} | {_pc(t['udio_pogodjenih'])} · "
            f"{_pc(t['udio_pogodjenih_u_preklopu'])} ({t['reference_u_preklopu']}) · "
            f"{_pc(t['udio_pogodjenih_bez_preklopa'])} | {t['asr_u_preklopu']} / {t['rijeci_asr']} | "
            f"{_pc(_mij(r, 'sa'))} → **{_pc(_mij(a, 'sa'))}** | {_pc(_mij(r, 'savrseni_odsjecci'))} → "
            f"{_pc(_mij(a, 'savrseni_odsjecci'))} | {_pc(_mij(r, 'savrsene_rijeci'))} → "
            f"{_pc(_mij(a, 'savrsene_rijeci'))} | {_pc(_mij(a, 'bez'))} | {uz.get('kriv_u_preklopu', '—')} / "
            f"{uz.get('kriv_govornik', '—')} |")
    return "\n".join(red)


def asr_projekt(govor_dir, proj, minuta=None):
    """Projekt za transcribe.py: source.mp4 iz prvih `minuta` govor.wav (ili cijelog)."""
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    src = proj / "source.mp4"
    if not src.exists():
        rez = ["-t", str(float(minuta) * 60)] if minuta else []
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(Path(govor_dir) / "govor.wav")] + rez +
                       ["-c:a", "aac", "-b:a", "128k", str(src)], check=True)
    return proj


def mjeri_asr(govor_dir, rad, minuta=10, jezik="en", argumenti=(), nacin=None):
    """M19.2a: govornici.py (zadano, bez --broj) na cijeloj snimci (ili govornici_auto.json iz `mjeri`), pa
    transcribe.py kao kod Marka na prvih `minuta` minuta (`--jezik en`; `--bez-rjecnika` isključi samo ispravak
    imena, whisper i dalje dobije upit iz rječnika kao u proizvodu) i titl_asr.
    M19.2b1: i gdje se gube riječi (`gubitak_asr`: VAD nije čuo / čuo, a ništa napisano / krivo napisano, po
    govorniku; transcribe.py sa SHOFE_ZAPISI_VAD=1); `nacin` = „oznaka:KLJUC=V,--arg=V” (`varijanta_asr`) →
    isti posao s mjernim prekidačima u RAD/asr_<oznaka>/ i RAD/titl_asr_<oznaka>.json (zadano ostaje)."""
    oznaka, env_nacina, arg_nacina = varijanta_asr(nacin)
    govor_dir, rad = Path(govor_dir), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref = _load(govor_dir / "referenca.json")
    gp = rad / "govornici_auto.json"
    if gp.exists():
        gov = _load(gp)
    else:
        gov, _, _ = pokreni(napravi_projekt(govor_dir, rad / "projekt"))
        gp.write_text(json.dumps(gov, ensure_ascii=False, indent=1), encoding="utf-8")
    nastavak = f"_{_slug(oznaka)}" if oznaka else ""
    if (env_nacina.get("SHOFE_VAD_ODSJECCI") or "").lower() == "referenca":   # M19.2b2: „savršeni VAD”
        env_nacina = {**env_nacina, "SHOFE_VAD_ODSJECCI": str(vad_iz_reference(
            ref.get("rijeci") or [], rad / "vad_referenca.json", float(minuta) * 60 if minuta else None).resolve())}
    proj = asr_projekt(govor_dir, rad / f"asr{nastavak}", minuta)
    sek = None
    if not (proj / "transcript.json").exists():
        t0 = time.time()
        subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--jezik", jezik,
                        "--bez-rjecnika"] + list(argumenti) + arg_nacina, check=True,
                       env={**os.environ, "PYTHONUTF8": "1", "SHOFE_ZAPISI_VAD": "1", **env_nacina})
        sek = round(time.time() - t0, 1)
    tr = _load(proj / "transcript.json")
    do_s = float(minuta) * 60 if minuta else None
    t = titl_asr(ref.get("rijeci") or [], tr.get("words") or [], gov.get("odsjecci", []), do_s)
    gub = gubitak_asr(ref.get("rijeci") or [], tr.get("words") or [], (tr.get("obrada") or {}).get("vad_govor"),
                      do_s)
    # M19.2c2: isto poravnanje bez skraćenica (kao M19.2a–c1) — staro → novo u istom zapisu
    staro = sazetak_poravnanja(
        titl_asr(ref.get("rijeci") or [], tr.get("words") or [], gov.get("odsjecci", []), do_s, skracenice=False),
        gubitak_asr(ref.get("rijeci") or [], tr.get("words") or [], (tr.get("obrada") or {}).get("vad_govor"),
                    do_s, skracenice=False))
    ob = tr.get("obrada") or {}
    zapis = {"ime": govor_dir.name, "varijanta": oznaka, "env": env_nacina, "argumenti": arg_nacina,
             "minuta": minuta, "model": tr.get("model"), "sekunde_prepoznavanja": sek,
             "priprema": {k: (ob.get("priprema_zvuka") or {}).get(k) for k in ("tutnjava_db", "snr_db", "filtar_hz",
                                                                                "pojacano_db")},
             "titl": t, "gubitak": gub, "bez_skracenica": staro}
    if not oznaka:   # M19.2c3a: načini riječi u preklopu iz istih riječi i odsječaka
        zapis["nacini_preklopa"] = nacini_preklopa_asr(ref.get("rijeci") or [], tr.get("words") or [],
                                                       gov.get("odsjecci", []), do_s)
    (rad / f"titl_asr{nastavak}.json").write_text(json.dumps(zapis, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{govor_dir.name}{' [' + oznaka + ']' if oznaka else ''}: {redak_asr(t)}")
    print(f"  gubitak: {redak_gubitka(gub)}")
    print(f"  poravnanje sa skraćenicama (M19.2c2): {redak_poravnanja(zapis)}")
    um = (t or {}).get("uzroci_mijesanih") or {}
    for ime, opis in (("sa", "stvarni"), ("savrseni_odsjecci", "savršeni odsječci"),
                      ("savrsene_rijeci", "savršene riječi")):
        if um.get(ime):
            print(f"  miješani titlovi ({opis}): {redak_uzroka(um[ime])}")
    return zapis


def sazetak_poravnanja(t, gub=None):
    """M19.2c2: glavne brojke jednog poravnanja (za staro → novo): napisano (sve riječi reference i bez
    poštapalica), miješanih titlova (stvarni / savršeni odsječci / savršene riječi), uzroci uz stvarne govornike."""
    if not t:
        return None
    um = (t.get("uzroci_mijesanih") or {}).get("sa") or {}
    return {"napisano": t.get("udio_pogodjenih"),
            "napisano_bez_postapalica": (gub or {}).get("udio_napisana"),
            "mijesanih": {k: _mij(t.get("asr"), k) for k in ("sa", "savrseni_odsjecci", "savrsene_rijeci")},
            "mijesanih_bez_nesigurnih": um.get("udio_mijesanih_bez_nesigurnih"),
            "uzroci_sa": um.get("po_uzroku"), "mijesanih_sa": um.get("mijesanih"), "jedinica_sa": um.get("jedinica"),
            "spojevi": t.get("spojevi")}


def redak_poravnanja(z):
    """„napisano 51 → 55 %; miješanih stvarni 13 → 9 % …; skraćenica 40, rastavljenih 2”."""
    st, no = z.get("bez_skracenica"), sazetak_poravnanja(z.get("titl"), z.get("gubitak"))
    if not st or not no:
        return "—"
    sp = no.get("spojevi") or {}
    m = " · ".join(f"{op} {_pc(st['mijesanih'][k])} → {_pc(no['mijesanih'][k])}"
                   for k, op in (("sa", "stvarni"), ("savrseni_odsjecci", "sav. odsječci"),
                                 ("savrsene_rijeci", "sav. riječi")))
    return (f"napisano {_pc(st['napisano'])} → {_pc(no['napisano'])} (bez poštapalica "
            f"{_pc(st['napisano_bez_postapalica'])} → {_pc(no['napisano_bez_postapalica'])}); miješanih {m}; "
            f"skraćenica {sp.get('skracenica', 0)}, rastavljenih {sp.get('rastavljeno', 0)}, bez para "
            f"{(st.get('spojevi') or {}).get('bez_para', '—')} → {sp.get('bez_para', '—')}")


def tablica_poravnanja(zapisi):
    """M19.2c2: markdown tablica — poravnanje bez skraćenica (M19.2a–c1) → sa skraćenicama, po snimci."""
    zap = [z for z in zapisi if z.get("titl") and z.get("bez_skracenica")]
    if not zap:
        return ""
    red = ["| snimka | skraćenica · rastavljenih | riječi bez para | napisano (bez poštapalica) "
           "| miješanih stvarni | savršeni odsječci | savršene riječi | stvarni bez nesigurnih "
           "| uzroci stvarni (novo) |",
           "|---|---|---|---|---|---|---|---|---|"]
    for z in zap:
        st, no = z["bez_skracenica"], sazetak_poravnanja(z["titl"], z.get("gubitak"))
        sp = no.get("spojevi") or {}
        uz = " · ".join(f"{UZROCI_KRATKO[k]} {v}" for k, v in (no.get("uzroci_sa") or {}).items() if v) or "—"
        red.append(
            f"| {z.get('ime', '?')} | {sp.get('skracenica', 0)} · {sp.get('rastavljeno', 0)} | "
            f"{(st.get('spojevi') or {}).get('bez_para', '—')} → {sp.get('bez_para', '—')} | "
            f"{_pc(st['napisano'])} → {_pc(no['napisano'])} ({_pc(st['napisano_bez_postapalica'])} → "
            f"{_pc(no['napisano_bez_postapalica'])}) | "
            + " | ".join(f"{_pc(st['mijesanih'][k])} → **{_pc(no['mijesanih'][k])}**"
                         for k in ("sa", "savrseni_odsjecci", "savrsene_rijeci"))
            + f" | {_pc(st['mijesanih_bez_nesigurnih'])} → {_pc(no['mijesanih_bez_nesigurnih'])} | {uz} |")
    return "\n".join(red)


def najcesce_bez_para(zapisi):
    """Retci: najčešće riječi prepoznavanja bez para u referenci (nakon skraćenica) po snimci."""
    out = []
    for z in zapisi:
        sp = ((z.get("titl") or {}).get("spojevi") or {}).get("najcesce_bez_para")
        if sp:
            out.append(f"- {z.get('ime', '?')}: " + ", ".join(f"„{t}” {n}" for t, n in sp))
    return out


def vad_iz_reference(ref_rijeci, put, do_s=None):
    """M19.2b2: „savršeni VAD” — govor iz riječi reference (sve, i poštapalice; preklopljene spojene) do `do_s`
    → JSON [[od, do], …] za transcribe.py SHOFE_VAD_ODSJECCI (rub i kratke stanke doda transcribe.py kao Silero)."""
    iv = []
    for r in sorted(ref_rijeci, key=lambda r: float(r["s"])):
        a, b = float(r["s"]), float(r["e"])
        if do_s is not None and a >= do_s:
            continue
        if iv and a <= iv[-1][1]:
            iv[-1][1] = max(iv[-1][1], b)
        else:
            iv.append([a, b])
    put = Path(put)
    put.parent.mkdir(parents=True, exist_ok=True)
    put.write_text(json.dumps([[round(a, 3), round(b, 3)] for a, b in iv]), encoding="utf-8")
    return put


# --- M19.2b1: gdje se u buci gube riječi -------------------------------------------------------------------------
POSTAPALICE = {"um", "uh", "hmm", "hm", "mm", "mmhmm", "mhm", "uhhuh", "uhuh", "mmm", "er", "erm", "ah"}


def varijanta_asr(tekst):
    """M19.2b1: „oznaka:KLJUC=V,--arg=V” → (oznaka, env, argumenti transcribe.py). Ključ bez „SHOFE_” dobije
    „SHOFE_” (`vad_prag=0.3` = SHOFE_VAD_PRAG=0.3); ključ s „--” je argument (`--motor=parakeet`). Prazno →
    (None, {}, [])."""
    tekst = (tekst or "").strip()
    if not tekst:
        return None, {}, []
    oznaka, _, dio = tekst.partition(":")
    if not dio and "=" in oznaka:
        oznaka, dio = "", oznaka
    env, arg = {}, []
    for par in dio.split(","):
        if not par.strip():
            continue
        k, jednako, v = par.partition("=")
        k, v = k.strip(), v.strip()
        if k.startswith("--"):
            arg += [k] + ([v] if jednako and v else [])
            continue
        if not jednako or not k:
            raise ValueError(f"varijanta: „{par}” nije KLJUC=VRIJEDNOST ni --argument")
        k = k.upper()
        env[k if k.startswith("SHOFE_") else "SHOFE_" + k] = v
    oznaka = oznaka.strip() or ",".join([f"{k.removeprefix('SHOFE_').lower()}={v}" for k, v in env.items()] + arg)
    return oznaka, env, arg


def _slug(t):
    return re.sub(r"[^0-9A-Za-z_.-]+", "_", t or "").strip("_") or "x"


def _u_intervalima(t, intervali, starts):
    import bisect
    k = bisect.bisect_right(starts, t) - 1
    return k >= 0 and intervali[k][0] <= t <= intervali[k][1]


def gubitak_asr(ref_rijeci, asr, vad_govor=None, do_s=None, rub=ASR_RUB, skracenice=None):
    """M19.2b1: gdje se gube riječi reference u prepoznavanju. Svaka riječ reference (do `do_s`): **napisana**
    (`poravnaj_asr` našao istu riječ), **krivo** (nije, ali neka riječ prepoznavanja se s njom dodiruje ± `rub`),
    **VAD čuo, ništa napisano** (sredina riječi u govoru po VAD-u, a u blizini nema riječi), **VAD nije čuo**
    (izvan govora po VAD-u; bez zapisa VAD-a ova dva su „ništa napisano”). Poštapalice (um, uh, mm-hmm) whisper
    namjerno ne piše → brojke su bez njih, a poštapalice posebno. Po govorniku: napisano i koliko je VAD čuo
    (napisano + krivo + VAD čuo). Uz zapis VAD-a i koliko vremena govora reference VAD pokriva. → dict ili None."""
    ref = sorted(({"t": r["t"], "s": float(r["s"]), "e": float(r["e"]), "govornik": str(r["govornik"])}
                  for r in ref_rijeci if do_s is None or float(r["e"]) <= do_s), key=lambda r: (r["s"], r["e"]))
    asr = [w for w in asr or [] if do_s is None or float(w["s"]) < do_s]
    if not ref:
        return None
    _, pogodjene, _ = poravnaj_asr(asr, ref, rub=rub, skracenice=skracenice)
    aw = sorted((float(w["s"]), float(w["e"])) for w in asr)
    a_starts = [x[0] for x in aw]
    vad = sorted((float(a), float(b)) for a, b in vad_govor) if vad_govor is not None else None
    v_starts = [x[0] for x in vad] if vad is not None else None
    import bisect

    def dodiruje(r):
        lo = bisect.bisect_left(a_starts, r["s"] - rub - 30.0)
        hi = bisect.bisect_right(a_starts, r["e"] + rub)
        return any(aw[k][1] >= r["s"] - rub for k in range(lo, hi))

    KAT = ("napisana", "krivo", "vad_cuo", "vad_nije_cuo")
    zbroj = {k: 0 for k in KAT}
    post = {k: 0 for k in KAT}
    po = {}
    for i, r in enumerate(ref):
        if i in pogodjene:
            kat = "napisana"
        elif dodiruje(r):
            kat = "krivo"
        elif vad is None or _u_intervalima((r["s"] + r["e"]) / 2, vad, v_starts):
            kat = "vad_cuo"
        else:
            kat = "vad_nije_cuo"
        if _norm_rijec(r["t"]) in POSTAPALICE:
            post[kat] += 1
            continue
        zbroj[kat] += 1
        g = po.setdefault(r["govornik"], {k: 0 for k in KAT})
        g[kat] += 1
    n = sum(zbroj.values())
    out = {"rijeci": n, **zbroj, **{f"udio_{k}": _udio(zbroj[k], n) for k in KAT},
           "postapalice": post, "vad_zapisan": vad is not None}
    if vad is not None:
        # vrijeme govora reference (spojene riječi) koje VAD pokriva
        ivi, ref_s, pokriveno = [], 0.0, 0.0
        for r in ref:
            if ivi and r["s"] <= ivi[-1][1]:
                ivi[-1][1] = max(ivi[-1][1], r["e"])
            else:
                ivi.append([r["s"], r["e"]])
        for a, b in ivi:
            ref_s += b - a
            lo = bisect.bisect_left(v_starts, a - 600.0)
            for k in range(max(0, lo), bisect.bisect_right(v_starts, b)):
                pokriveno += max(0.0, min(b, vad[k][1]) - max(a, vad[k][0]))
        out["govor_reference_s"] = round(ref_s, 1)
        out["vad_s"] = round(sum(b - a for a, b in vad if do_s is None or a < do_s), 1)
        out["vad_pokriva"] = _udio(pokriveno, ref_s)
    out["po_govorniku"] = {g: {**v, "rijeci": sum(v.values()), "udio_napisanih": _udio(v["napisana"], sum(v.values())),
                               "udio_vad": _udio(v["napisana"] + v["krivo"] + v["vad_cuo"], sum(v.values()))
                               if vad is not None else None}
                           for g, v in sorted(po.items())}
    return out


def redak_gubitka(g):
    """Jedan redak: riječi bez poštapalica napisane · krivo · VAD čuo, ništa napisano · VAD nije čuo; po govorniku."""
    if not g:
        return "—"
    vad = (f", VAD pokriva {_pc(g.get('vad_pokriva'))} govora reference ({g.get('vad_s')} s VAD-a naspram "
           f"{g.get('govor_reference_s')} s)") if g.get("vad_zapisan") else " (bez zapisa VAD-a)"
    pog = " · ".join(f"{k} {_pc(v['udio_napisanih'])}" for k, v in (g.get("po_govorniku") or {}).items())
    return (f"{g['rijeci']} riječi bez poštapalica: napisano {_pc(g['udio_napisana'])} · krivo "
            f"{_pc(g['udio_krivo'])} · VAD čuo, ništa {_pc(g['udio_vad_cuo'])} · VAD nije čuo "
            f"{_pc(g['udio_vad_nije_cuo'])}{vad}; po govorniku napisano {pog}")


def _osnovno_ime(ime):
    """„EN2002a_buka10” → „EN2002a” (ista snimka u tišini)."""
    return re.sub(r"_buka\d+$", "", ime or "")


def tablica_gubitka(zapisi):
    """M19.2b1: markdown tablica „Gdje se gube riječi” iz titl_asr*.json (zadano i varijante): po snimci i načinu
    udjeli kategorija (bez poštapalica), najslabiji govornik, i — za snimku u buci — napisano prema istoj snimci u
    tišini istim načinom (cilj M19.2b: ≥ 80 %), te prema zadanom u buci."""
    zap = [z for z in zapisi if z.get("gubitak")]
    if not zap:
        return ""
    po_kljucu = {(z.get("ime"), z.get("varijanta") or ""): z for z in zap}
    red = ["| snimka | način | riječi | napisano | krivo | VAD čuo, ništa napisano | VAD nije čuo | VAD pokriva govor "
           "| najslabiji govornik | u buci / u tišini | prema zadanom | prepoznavanje s |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in sorted(zap, key=lambda z: (_osnovno_ime(z.get("ime")), z.get("ime"), z.get("varijanta") or "")):
        g = z["gubitak"]
        pog = g.get("po_govorniku") or {}
        naj = min(pog.items(), key=lambda kv: kv[1].get("udio_napisanih") or 0) if pog else None
        ime, var = z.get("ime"), z.get("varijanta") or ""
        tisina = po_kljucu.get((_osnovno_ime(ime), var)) or po_kljucu.get((_osnovno_ime(ime), ""))
        omjer = "—"
        if ime != _osnovno_ime(ime) and tisina and tisina["gubitak"].get("udio_napisana"):
            omjer = _pc(_udio(g["udio_napisana"] or 0, tisina["gubitak"]["udio_napisana"]))
        zad = po_kljucu.get((ime, ""))
        prema = "—"
        if var and zad:
            prema = f"{round(100 * ((g['udio_napisana'] or 0) - (zad['gubitak']['udio_napisana'] or 0))):+d}"
        red.append(
            f"| {ime} | {var or 'zadano'} | {g['rijeci']} | **{_pc(g['udio_napisana'])}** | {_pc(g['udio_krivo'])} | "
            f"{_pc(g['udio_vad_cuo'])} | {_pc(g['udio_vad_nije_cuo'])} | {_pc(g.get('vad_pokriva'))} | "
            f"{(naj[0] + ' ' + _pc(naj[1].get('udio_napisanih'))) if naj else '—'} | {omjer} | {prema} | "
            f"{z.get('sekunde_prepoznavanja') or '—'} |")
    return "\n".join(red)


TOLERANCIJE_STANE = (0.05, 0.1, 0.2)   # M18.4b3c: koliko s riječ smije viriti iz kraćeg odsječka


def _kljuc_stane(tol):
    return "stane" if abs(tol - 0.1) < 1e-9 else f"stane_{int(round(tol * 100)):02d}"


def promjena_preklopa(odsjecci, korak=0.1, duljina=0.3):
    """M18.4b3c: koliko govora bi promijenilo govornika riječi s `preklop="stane"` (bez riječi reference — i na
    VoxPopuliju): zamišljene riječi od `duljina` s svakih `korak` s preko svih odsječaka, govornik riječi zadano
    (najveće preklapanje) i `stane`, bez izglađivanja. Udio vremena odsječaka u preklopu dvaju govornika."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    segs = sorted(({"od": float(x["od"]), "do": float(x["do"]), "govornik": x["govornik"]} for x in odsjecci or []),
                  key=lambda x: x["od"])
    if not segs:
        return None
    rijeci = promijenjenih = 0
    for s in segs:
        t = s["od"]
        while t + duljina <= s["do"] + 1e-9:
            w = {"s": t, "e": t + duljina}
            rijeci += 1
            promijenjenih += govornici._overlap_speaker(w, segs) != govornici._overlap_speaker(w, segs, nacin="stane")
            t += korak
    # vrijeme u kojem govore barem dva različita govornika
    tocke = sorted([(s["od"], 1, s["govornik"]) for s in segs] + [(s["do"], -1, s["govornik"]) for s in segs])
    aktivni, preklop_s, prije = {}, 0.0, None
    for t, d, g in tocke:
        if prije is not None and len([x for x in aktivni.values() if x > 0]) > 1:
            preklop_s += t - prije
        aktivni[g] = aktivni.get(g, 0) + d
        prije = t
    govor_s = sum(s["do"] - s["od"] for s in segs)
    return {"rijeci": rijeci, "promijenjenih": promijenjenih, "udio_promijenjenih": _udio(promijenjenih, rijeci),
            "preklop_odsjecaka_s": round(preklop_s, 1), "udio_preklopa_odsjecaka": _udio(preklop_s, govor_s)}


def statistika_titla(niz, preklop=None, potvrde=None):
    """Riječi s `_ref` (pravi govornik) i možda `g` (govornik iz odsječaka) → titlovi.group_words → mjere titla.
    S `preklop` (po riječi: govori li tad netko drugi) i `g`: uzroci riječi u tuđem titlu — `kriv_govornik` (riječ
    je dobila krivog govornika; G → pravi govornik po većini riječi), od toga `kriv_u_preklopu`, i `pravilo` (riječ
    ima pravog govornika, ali je u tuđem titlu po pravilu upadice ili spajanju)."""
    import titlovi
    skupine = titlovi.group_words(niz, potvrde)
    mapa = {}
    if any(w.get("g") for w in niz):
        po = {}
        for w in niz:
            if w.get("g"):
                red = po.setdefault(w["g"], {})
                red[w["_ref"]] = red.get(w["_ref"], 0) + 1
        mapa = {g: max(sorted(r), key=r.get) for g, r in po.items()}
    jedinice, crtica = [], 0
    for g in skupine:
        gov = list(dict.fromkeys(w.get("_gt") for w in g))
        if len(gov) == 2 and all(gov):
            crtica += 1
            jedinice += [[w for w in g if w.get("_gt") == x] for x in gov]
        else:
            jedinice.append(g)
    mijesane = krive = kriv_g = kriv_p = pravilo = 0
    for j in jedinice:
        refs = [w["_ref"] for w in j]
        vecina = max(sorted(set(refs)), key=refs.count)
        mijesane += len(set(refs)) > 1
        for w in j:
            if w["_ref"] == vecina:
                continue
            krive += 1
            if mapa.get(w.get("g")) != w["_ref"]:
                kriv_g += 1
                i = w.get("_i")
                kriv_p += bool(preklop and i is not None and preklop[i])
            else:
                pravilo += 1
    out = {"titlova": len(skupine), "s_crticom": crtica, "jedinica": len(jedinice),
           "mijesanih": mijesane, "udio_mijesanih": _udio(mijesane, len(jedinice)),
           "rijeci_tudih": krive, "udio_tudih_rijeci": _udio(krive, len(niz)),
           "kratkih_titlova": sum(g[-1]["e"] - g[0]["s"] < 1.0 for g in skupine)}
    # M18.4b3d: izostavljene riječi (potvrde slušatelja) i od njih „izgubljene” — pravi govornik je isti kao
    # govornik riječi prije nje, tj. izostavljena je riječ rečenice onoga tko govori, a ne tuđa potvrda
    zadrzane = {w.get("_i", id(w)) for g in skupine for w in g}
    izost = izgub = 0
    prije = None
    for w in niz:
        if w.get("_i", id(w)) in zadrzane:
            prije = w
            continue
        izost += 1
        izgub += bool(prije is not None and prije.get("_ref") == w.get("_ref"))
    out["izostavljenih"] = izost
    out["izgubljenih"] = izgub
    if mapa:
        out["uzroci"] = {"kriv_govornik": kriv_g, "kriv_u_preklopu": kriv_p, "pravilo": pravilo,
                         "krivih_rijeci": sum(mapa.get(w.get("g")) != w["_ref"] for w in niz)}
    return out


def rijeci_u_preklopu(ws):
    """Po riječi (poredane po početku): preklapa li se u vremenu s riječju drugog stvarnog govornika."""
    out = [False] * len(ws)
    kraj = []   # (e, i) riječi koje još traju
    for i, w in enumerate(ws):
        kraj = [(e, k) for e, k in kraj if e > w["s"]]
        for _, k in kraj:
            if ws[k]["_ref"] != w["_ref"]:
                out[i] = out[k] = True
        kraj.append((w["e"], i))
    return out


def odsjecci_reference(rijeci, pauza=None):
    """Savršeni odsječci iz oznaka riječi: riječi istog govornika spojene preko pauza < MIN_PAUZA (kao
    govornici.py); odsječci različitih govornika se smiju preklapati."""
    sys.path.insert(0, str(SCRIPTS))
    import govornici
    pauza = govornici.MIN_PAUZA if pauza is None else pauza
    po = {}
    for r in sorted(rijeci, key=lambda r: float(r["s"])):
        po.setdefault(str(r["govornik"]), []).append((float(r["s"]), float(r["e"])))
    out = []
    for g, iv in po.items():
        cur = None
        for a, b in iv:
            if cur and a - cur[1] < pauza:
                cur[1] = max(cur[1], b)
            else:
                if cur:
                    out.append({"od": round(cur[0], 3), "do": round(cur[1], 3), "govornik": g})
                cur = [a, b]
        if cur:
            out.append({"od": round(cur[0], 3), "do": round(cur[1], 3), "govornik": g})
    return sorted(out, key=lambda x: (x["od"], x["govornik"]))


# ---------------------------------------------------------------- M19.1b: gdje se gubi točnost (razine lanca)

RAZINE = ("segmentacija", "sitno", "grupirano", "konacno")
RAZINE_OPIS = {"segmentacija": "nađeni odsječci, svaki sa svojim pravim govornikom",
               "sitno": "sitni grozdovi, svaki s govornikom po većini",
               "grupirano": "nakon grupiraj() (prije refine)",
               "konacno": "govornici.json"}


def _referentni_odsjecci(ref):
    """Savršeni odsječci s govornikom: iz riječi (AMI) ili iz rečenica (VoxPopuli)."""
    if ref.get("rijeci"):
        return [(x["od"], x["do"], x["govornik"]) for x in odsjecci_reference(ref["rijeci"])]
    return sorted((float(r["s"]), float(r["e"]), r["govornik"]) for r in ref["recenice"])


def glas_odsjecka(odsjecci, refs):
    """Za svaki (od, do, …) pravi govornik s najviše zajedničkog vremena u `refs` [(od, do, glas)] (None: nitko)."""
    import bisect
    refs = sorted(refs, key=lambda x: x[0])
    starts = [r[0] for r in refs]
    najdulji = max((r[1] - r[0] for r in refs), default=0.0)
    out = []
    for s0, s1, *_ in odsjecci:
        ov = {}
        i = bisect.bisect_left(starts, s0 - najdulji)
        while i < len(refs) and refs[i][0] < s1:
            x = min(s1, refs[i][1]) - max(s0, refs[i][0])
            if x > 0:
                ov[refs[i][2]] = ov.get(refs[i][2], 0.0) + x
            i += 1
        out.append(max(sorted(ov, key=str), key=ov.get) if ov else None)
    return out


def _sazetak_razine(ref_bez_rijeci, odsjecci):
    o = ocijeni(ref_bez_rijeci, {"odsjecci": odsjecci})
    return {"tocno": o["tocno"], "tocno_duge": o["tocno_duge"],
            "tocno_duge_bez_preklopa": o.get("tocno_duge_bez_preklopa", o["tocno_duge"]),
            "bez_govornika": o["bez_govornika"],
            "po_glasu": {g: v["tocno_duge_bez_preklopa"] for g, v in o["po_glasu"].items()}}


def razine_lanca(ref, gov):
    """M19.1b: točnost na svakoj razini lanca govornici.py, iz istog govornici.json (SHOFE_GOVORNICI_DIJAG):
    segmentacija (svaki sitni odsječak dobije svog pravog govornika — gornja granica segmentacije),
    sitno (svaki sitni grozd sherpa-onnxa dobije govornika po većini — čistoća sitnog grupiranja),
    grupirano (oznake nakon grupiraj(), prije refine), konacno. Pad između dviju razina = gubitak tog koraka."""
    g = gov.get("grupiranje") or {}
    sitni = g.get("sitni_odsjecci")
    if not sitni:
        return None
    refs = _referentni_odsjecci(ref)
    rb = {k: v for k, v in ref.items() if k != "rijeci"}   # bez titla: samo rečenice
    glas = glas_odsjecka(sitni, refs)
    ods = lambda xs, lab: [{"od": s, "do": e, "govornik": str(l)} for (s, e, *_), l in zip(xs, lab) if l is not None]
    po = {}
    for (s, e, k), v in zip(sitni, glas):
        if v is not None:
            d = po.setdefault(k, {})
            d[v] = d.get(v, 0.0) + (e - s)
    vecina = {k: max(sorted(d, key=str), key=d.get) for k, d in po.items()}
    out = {"segmentacija": _sazetak_razine(rb, ods(sitni, glas)),
           "sitno": _sazetak_razine(rb, ods(sitni, [vecina.get(k) for *_, k in sitni]))}
    if g.get("grupirani_odsjecci"):
        gr = g["grupirani_odsjecci"]
        out["grupirano"] = _sazetak_razine(rb, ods(gr, [k for *_, k in gr]))
    out["konacno"] = _sazetak_razine(rb, gov.get("odsjecci", []))
    # koliko govora (s) nađeni odsječci uopće pokrivaju — „bez govornika” u segmentaciji
    ukupno = sum(e - s for s, e, _ in refs)
    out["sitnih_grozdova"] = len({k for *_, k in sitni})
    out["sitnih_odsjecaka"] = len(sitni)
    out["govora_s"] = round(ukupno, 1)
    return out


GROZDOVI_SAVRSENI = ("sherpa", "savrseni")


def mjeri_savrsene(ref, proj, rad, nacini, env=None):
    """M19.1b: govornici.py sa savršenim odsječcima (granice iz oznaka riječi, mjerni prekidač
    SHOFE_GOVORNICI_ODSJECCI): grozdovi „sherpa” = pravo sitno grupiranje → grupiraj → refine (gubi li
    grupiranje i kad je segmentacija savršena), „savrseni” = oznaka je sitni grozd (gubi li samo grupiraj/refine)."""
    rad = Path(rad)
    refs = _referentni_odsjecci(ref)
    out = []
    for grozdovi in GROZDOVI_SAVRSENI:
        put = rad / f"savrseni_odsjecci_{grozdovi}.json"
        put.write_text(json.dumps({"grozdovi": grozdovi, "odsjecci": [[s, e, g] for s, e, g in refs]},
                                  ensure_ascii=False), encoding="utf-8")
        for b in nacini:
            gov, sek, _ = pokreni(proj, b, {**(env or {}), "SHOFE_GOVORNICI_ODSJECCI": str(put.resolve())})
            (rad / f"govornici_savrseni_{grozdovi}_{'zadan' if b else 'auto'}.json").write_text(
                json.dumps(gov, ensure_ascii=False, indent=1), encoding="utf-8")
            o = {"grozdovi": grozdovi, "broj": "zadan" if b else "auto", "sekundi": round(sek, 1),
                 "pronadeno": len(gov.get("govornici", [])), "razine": razine_lanca(ref, gov)}
            out.append(o)
            r = o["razine"] or {}
            print(f"   savršeni odsječci, grozdovi {grozdovi} [{o['broj']}]: {o['pronadeno']} govornika, duge bez "
                  "preklopa " + " → ".join(f"{k} {_pc(r[k]['tocno_duge_bez_preklopa'])}" for k in RAZINE if k in r)
                  + f" ({sek:.0f} s)", flush=True)
    return out


def _po_glasu_kratko(r):
    pg = (r or {}).get("po_glasu") or {}
    return " ".join(f"{g}{_pc(v).replace(' %', '')}" for g, v in sorted(pg.items()))


def tablica_razina(zapisi):
    """M19.1b: duge rečenice bez preklopa na svakoj razini lanca (stvarna segmentacija) i sa savršenim
    odsječcima; u zagradi rečenice bez govornika. Pad između stupaca = gubitak tog koraka."""
    redci = []
    for z in zapisi:
        sav = {(x["grozdovi"], x["broj"]): x for x in z.get("savrseni", [])}
        for o in z["rezultati"]:
            r = o.get("razine")
            if not r:
                continue
            c = [f"{_pc(r[k]['tocno_duge_bez_preklopa'])} ({r[k]['bez_govornika']})" if k in r else "—"
                 for k in RAZINE]
            s = []
            for gz in GROZDOVI_SAVRSENI:
                x = sav.get((gz, o["broj"]))
                rr = (x or {}).get("razine") or {}
                s.append(_pc(rr["konacno"]["tocno_duge_bez_preklopa"]) if "konacno" in rr else "—")
            ps = (sav.get(("sherpa", o["broj"])) or {}).get("razine") or {}
            redci.append(f"| {_ime(z)} | {o['broj']} | {' | '.join(c)} | {' | '.join(s)} | "
                         f"{_po_glasu_kratko(r.get('konacno'))} | {_po_glasu_kratko(ps.get('konacno')) or '—'} | "
                         f"{r['sitnih_grozdova']} |")
    if not redci:
        return ""
    return "\n".join(["| snimka | broj | segmentacija | sitno | grupirano | konačno | savršeni odsječci → "
                      "grupiranje | savršeni odsječci i sitni grozdovi | po glasu (konačno) | po glasu (savršeni "
                      "odsječci) | sitnih grozdova |",
                      "|---|---|---|---|---|---|---|---|---|---|---|"] + redci)


def ispis_razina(r):
    return ("   razine lanca (duge bez preklopa · bez govornika): " + " → ".join(
        f"{k} {_pc(r[k]['tocno_duge_bez_preklopa'])} · {r[k]['bez_govornika']}" for k in RAZINE if k in r)
        + f"; {r['sitnih_grozdova']} sitnih grozdova, {r['sitnih_odsjecaka']} odsječaka")


def po_trecinama(rec, tocne, trajanje=None):
    """Točnost u prvoj, drugoj i trećoj trećini snimke (po početku rečenice) — kvari li se kroz sat."""
    kraj = float(trajanje or max((r["e"] for r in rec), default=0.0))
    if kraj <= 0:
        return [None, None, None]
    out = []
    for i in range(3):
        a, b = kraj * i / 3, kraj * (i + 1) / 3
        dio = [t for r, t in zip(rec, tocne) if a <= r["s"] < b or (i == 2 and r["s"] >= b)]
        out.append(_udio(sum(dio), len(dio)))
    return out


def kalibracija(ref, gov):
    """M9.1b: sitni grozdovi sherpa-onnxa (prije spajanja) → glas po većini (vrijeme), i sličnosti prosječnih
    glasova parova: isti čovjek / različiti ljudi. Iz toga se umjerava govornici.SPOJI."""
    g = gov.get("grupiranje") or {}
    sitni, sl = g.get("sitni_odsjecci"), g.get("slicnosti")
    if not sitni or sl is None:
        return None
    po = {}
    for s0, s1, k in sitni:
        for r in ref["recenice"]:
            x = min(s1, r["e"]) - max(s0, r["s"])
            if x > 0:
                d = po.setdefault(str(k), {})
                d[r["govornik"]] = d.get(r["govornik"], 0.0) + x
    glas = {k: max(sorted(d, key=str), key=d.get) for k, d in po.items()}
    trajanje = {str(x["grozd"]): x["govori_s"] for x in g.get("grozdovi", [])}
    komadic = {str(x["grozd"]) for x in g.get("grozdovi", []) if x.get("komadic")}
    isti, razliciti = [], []
    for par, v in sl.items():
        a, b = par.split("-")
        if a in glas and b in glas and a not in komadic and b not in komadic:
            (isti if glas[a] == glas[b] else razliciti).append(v)
    # M9.2b: mali grozdovi (ispod 2 % govora) — spojeni pravilom malih i oni koji su ostali govornici;
    # isti = glas po većini jednak glasu grozda s kojim je spojen / kojem je najbliži
    mali_spojeni, mali_ostali = [], []
    for sp in g.get("spajanja", []):
        if sp.get("mali"):
            a, b = (str(x) for x in sp["grozdovi"])
            if a in glas and b in glas:
                mali_spojeni.append({"slicnost": sp["slicnost"], "isti": glas[a] == glas[b]})
    for m in g.get("mali", []):
        a, b = str(m["grozd"]), str(m.get("najblizi"))
        if a in glas and b in glas:
            mali_ostali.append({"slicnost": m["slicnost"], "govori_s": m["govori_s"], "isti": glas[a] == glas[b]})
    return {"grozdovi": {k: {"glas": glas.get(k), "govori_s": trajanje.get(k), "komadic": k in komadic}
                         for k in sorted(trajanje, key=int)},
            "mali_spojeni": mali_spojeni, "mali_ostali": mali_ostali,
            "isti": sorted(isti), "razliciti": sorted(razliciti),
            "min_isti": min(isti) if isti else None, "max_razliciti": max(razliciti) if razliciti else None}


def _raspon(xs):
    xs = sorted(xs)
    return [xs[0], xs[len(xs) // 2], xs[-1]] if xs else None


def tihi_po_glasu(gov, kal):
    """M18.4b2b: komadići prvog prolaza po stvarnom glasu — koliko ih je i koliko govore, koliko su slični
    međusobno (prosječni glasovi sitnih grozdova) i najbližem govorniku prvog prolaza, i u kojoj su skupini
    (i zašto ona nije postala govornik). Iz grupiranje.tihi_dijag (SHOFE_GOVORNICI_DIJAG)."""
    g = gov.get("grupiranje") or {}
    dj = g.get("tihi_dijag")
    if not dj or not kal:
        return None
    glas = {k: v["glas"] for k, v in kal["grozdovi"].items()}
    trajanje = {}
    for s0, s1, k in g.get("sitni_odsjecci") or []:
        trajanje[str(k)] = trajanje.get(str(k), 0.0) + (s1 - s0)
    sl = g.get("slicnosti") or {}
    skupina = {str(c): sk for sk in dj.get("skupine", []) for c in sk["clanovi"]}
    po = {}
    for k, prema in dj.get("komadici", {}).items():
        po.setdefault(glas.get(k) or "?", []).append(k)
    out = {}
    for gl, ks in sorted(po.items()):
        med = [sl[f"{a}-{b}"] for i, a in enumerate(sorted(ks, key=int)) for b in sorted(ks, key=int)[i + 1:]
               if f"{a}-{b}" in sl]
        sk = []
        for k in ks:
            x = skupina.get(k)
            if x and x not in sk:
                sk.append(x)
        out[gl] = {"komadica": len(ks), "govori_s": round(sum(trajanje.get(k, 0.0) for k in ks), 1),
                   "medjusobno": _raspon(med), "prema_govorniku": _raspon([dj["komadici"][k] for k in ks]),
                   "skupine": [{"clanova": len(x["clanovi"]), "tudih": sum(glas.get(str(c)) != gl for c in x["clanovi"]),
                                "govori_s": x["govori_s"], "slicnost": x["slicnost"], "razlog": x.get("razlog")}
                               for x in sorted(sk, key=lambda x: -x["govori_s"])]}
    return {"prag": dj.get("prag"), "min_s": dj.get("min_s"), "prag_skupine": dj.get("prag_skupine"),
            "mjesta": dj.get("mjesta"), "govornika_prvi": dj.get("govornika_prvi"), "po_glasu": out}


def ispis_tihih(t):
    if not t:
        return []
    redci = [f"   komadići po glasu (skupina od sličnosti {t['prag_skupine']}; govornik ako ≥ {t['min_s']} s i "
             f"sličnost < {t['prag']}" + (f"; mjesta {t['mjesta']}" if t.get("mjesta") is not None else "") + "):"]
    for gl, v in t["po_glasu"].items():
        r = lambda x: "—" if not x else "/".join(f"{y:.2f}" for y in x)
        redci.append(f"     {gl}: {v['komadica']} komadića {v['govori_s']} s; međusobno min/med/max {r(v['medjusobno'])}; "
                     f"prema govorniku {r(v['prema_govorniku'])}; skupine: " + (", ".join(
                         f"{x['clanova']}" + (f" (+{x['tudih']} tuđih)" if x["tudih"] else "")
                         + f" · {x['govori_s']} s · {x['slicnost']} · {x['razlog']}" for x in v["skupine"]) or "—"))
    return redci


def razine_po_glasu(govor_dir, ref):
    """Medijan razine (dBFS, RMS) rečenica svakog govornika bez preklopa u govor.wav — tko je tih (M18.4b1)."""
    import numpy as np
    from make_buka_auta import SR as BSR, citaj_wav
    wav = Path(govor_dir) / "govor.wav"
    if not wav.exists():
        return {}
    x = citaj_wav(wav)
    prag = float(ref.get("preklop_prag", PREKLOP))
    po = {}
    for r in ref["recenice"]:
        if r.get("preklop", 0.0) >= prag or r["e"] - r["s"] < KRATKO_S:
            continue
        y = x[int(r["s"] * BSR):int(r["e"] * BSR)]
        if len(y):
            po.setdefault(str(r["govornik"]), []).append(20 * np.log10(max(float(np.sqrt((y ** 2).mean())), 1e-9)))
    return {g: round(float(np.median(v)), 1) for g, v in sorted(po.items())}


def varijanta(tekst):
    """M19.1b4: „oznaka:KLJUC=V,KLJUC2=V2” → (oznaka, {KLJUC: V}). Ključ bez „SHOFE_” dobije „SHOFE_GOVORNICI_”
    (`refine=pouzdanost` = SHOFE_GOVORNICI_REFINE=pouzdanost). Prazno → (None, {})."""
    tekst = (tekst or "").strip()
    if not tekst:
        return None, {}
    oznaka, _, dio = tekst.partition(":")
    if not dio and "=" in oznaka:
        oznaka, dio = "", oznaka
    env = {}
    for par in dio.split(","):
        if not par.strip():
            continue
        k, jednako, v = par.partition("=")
        k = k.strip()
        if not jednako or not k:
            raise ValueError(f"varijanta: „{par}” nije KLJUC=VRIJEDNOST")
        k = k.upper()
        if not k.startswith("SHOFE_"):
            k = "SHOFE_GOVORNICI_" + k
        env[k] = v.strip()
    oznaka = oznaka.strip() or ",".join(f"{k.removeprefix('SHOFE_GOVORNICI_').lower()}={v}" for k, v in env.items())
    return oznaka, env


def mjeri(govor_dir, rad, broj="oba", env=None, priprema=None, ciscenje=None, tihi=None, tihi_prag=None,
          tihi_min_s=None, savrseni=False, nacin=None):
    """savrseni (M19.1b): još i govornici.py sa savršenim odsječcima iz oznaka riječi (mjeri_savrsene).
    nacin (M19.1b4): „oznaka:KLJUC=V,…” (vidi varijanta) — mjerni prekidači za govornici.py i oznaka u tablici.
priprema (M18.4b1): vrijednost SHOFE_GOVORNICI_PRIPREMA (0 = bez filtra niskih, broj = granica u Hz).
    ciscenje (M18.4b1b): vrijednost SHOFE_GOVORNICI_CISCENJE (spektar, afftdn, …+glas; prazno = bez).
    tihi (M18.4b2): vrijednost SHOFE_GOVORNICI_TIHI (0 = bez skupina tihih komadića, kao do 0.99.43).
    tihi_prag, tihi_min_s (M18.4b2b): SHOFE_GOVORNICI_TIHI_PRAG / _MIN_S (skupina komadića)."""
    govor_dir, rad = Path(govor_dir), Path(rad)
    oznaka, env_nacina = varijanta(nacin)
    if env_nacina:
        env = {**(env or {}), **env_nacina}
    if priprema is not None:
        env = {**(env or {}), "SHOFE_GOVORNICI_PRIPREMA": str(priprema)}
    if ciscenje is not None:
        env = {**(env or {}), "SHOFE_GOVORNICI_CISCENJE": str(ciscenje)}
    if tihi is not None:
        env = {**(env or {}), "SHOFE_GOVORNICI_TIHI": str(tihi)}
    if tihi_prag is not None:
        env = {**(env or {}), "SHOFE_GOVORNICI_TIHI_PRAG": str(tihi_prag)}
    if tihi_min_s is not None:
        env = {**(env or {}), "SHOFE_GOVORNICI_TIHI_MIN_S": str(tihi_min_s)}
    ref = _load(govor_dir / "referenca.json")
    n = len({r["govornik"] for r in ref["recenice"]})
    proj = napravi_projekt(govor_dir, rad / "projekt")
    nacini = {"auto": [None], "zadan": [n], "oba": [None, n]}[broj]
    try:
        razine = razine_po_glasu(govor_dir, ref)
    except Exception as e:  # mjerenje ne smije pasti zbog dijagnostike
        print(f"   razine po glasu: {e}", flush=True)
        razine = {}
    rezultati = []
    for b in nacini:
        gov, sek, ram = pokreni(proj, b, env)
        o = ocijeni(ref, gov)
        kal = kalibracija(ref, gov)
        if kal:
            o["kalibracija"] = kal
            print(f"   sitni grozdovi: " + ", ".join(f"{k}:{v['glas']}/{v['govori_s']}s{'*' if v['komadic'] else ''}"
                                                  for k, v in kal["grozdovi"].items()), flush=True)
            print(f"   sličnost glasova — isti čovjek: {kal['isti']}; različiti: {kal['razliciti']}", flush=True)
            if kal["mali_spojeni"] or kal["mali_ostali"]:
                print("   mali grozdovi: spojeni " + (", ".join(
                    f"{m['slicnost']} ({'isti' if m['isti'] else 'RAZLIČIT'})" for m in kal["mali_spojeni"]) or "—")
                      + "; ostali govornici " + (", ".join(
                          f"{m['govori_s']} s / {m['slicnost']} ({'ISTI' if m['isti'] else 'različit'})"
                          for m in kal["mali_ostali"]) or "—"), flush=True)
        gr = gov.get("grupiranje") or {}
        tpg = tihi_po_glasu(gov, kal)
        if tpg:
            o["tihi_po_glasu"] = tpg
            for red in ispis_tihih(tpg):
                print(red, flush=True)
        if gr.get("tihi"):
            glas = {k: v["glas"] for k, v in (kal or {}).get("grozdovi", {}).items()}
            print("   tihi (skupine komadića → govornik): " + "; ".join(
                f"{t['govori_s']} s, sličnost {t['slicnost']}, komadići "
                + " ".join(f"{c}:{glas.get(str(c), '?')}" for c in t["clanovi"]) for t in gr["tihi"]), flush=True)
        if "spajanja" in gr:
            print(f"   spajanja: {[s['slicnost'] for s in gr['spajanja']]}; najsličniji preostali: "
                  f"{gr.get('slicnost_preostalih')}", flush=True)
        rl = razine_lanca(ref, gov)   # M19.1b
        if rl:
            o["razine"] = rl
            print(ispis_razina(rl), flush=True)
        o.update({"broj": "zadan" if b else "auto", "sekundi": round(sek, 1), "ram_mb": ram,
                  "brzina": round(ref["trajanje"] / max(sek, 0.01), 1), "korak": gov.get("postavke", {}).get("korak"),
                  "priprema": gov.get("postavke", {}).get("priprema"),
                  "ciscenje": gov.get("postavke", {}).get("ciscenje"),
                  "tihi": [{k: t[k] for k in ("govori_s", "slicnost", "clanovi")} for t in gr.get("tihi", [])]})
        (rad / f"govornici_{o['broj']}.json").write_text(json.dumps(gov, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{govor_dir.name} [{o['broj']}]: {o['pronadeno']}/{o['govornika']} govornika, točno {o['tocno']:.1%} "
              f"(duge {o['tocno_duge'] if o['tocno_duge'] is None else format(o['tocno_duge'], '.1%')}, kratke "
              f"{o['tocno_kratke'] if o['tocno_kratke'] is None else format(o['tocno_kratke'], '.1%')}), "
              f"vrijeme {o['vrijeme']:.1%}, {sek:.0f} s" + (f", RAM {ram:.0f} MB" if ram else "")
              + f", bez govornika {o['bez_govornika']}" + (f", priprema {o['priprema']}" if o.get("priprema") else "")
              + (f", čišćenje {o['ciscenje']}" if o.get("ciscenje") else "")
              + (", dopuna {komada} komada / {s} s u {rupa_s} s rupa".format(**gr["dopuna"]) if gr.get("dopuna") else "")
              + (", podjela {komada} komada / {s} s ({u_preklopu} preko, {odbijeno} odbijeno od {kandidata})"
                 .format(**gr["podjela"]) if gr.get("podjela") else ""),
              flush=True)
        print("   po trećinama: " + " / ".join(_pc(x) for x in o["trecine"])
              + (" ; grozdovi: {sitnih} sitnih, {komadica} komadića (najveći {najveci_komadic_s} s), {pravih} pravih "
                 "(najmanji {najmanji_pravi_s} s), granica {granica_s} s".format(**o["grozdovi"])
                 if o.get("grozdovi") else ""), flush=True)
        if "u_preklopu" in o:
            print(f"   u preklopu {o['u_preklopu']} rečenica: točno {_pc(o['tocno_preklop'])}; bez preklopa "
                  f"{_pc(o['tocno_bez_preklopa'])}, duge bez preklopa {_pc(o['tocno_duge_bez_preklopa'])}", flush=True)
        if o.get("po_glasu"):
            print("   po glasu (duge bez preklopa točno · bez govornika / rečenica · razina dBFS): " + "; ".join(
                f"{g}: {_pc(v['tocno_duge_bez_preklopa'])} · {v['bez_govornika']} / {v['recenica']}"
                + (f" · {razine[g]:g}" if g in razine else "") for g, v in o["po_glasu"].items()), flush=True)
        if o.get("titl"):
            tb, ts = o["titl"]["bez"], o["titl"]["sa"]
            print(f"   titl (SRT) iz riječi reference: miješanih titlova {_pc(tb['udio_mijesanih'])} → po govorniku "
                  f"{_pc(ts['udio_mijesanih'])}, riječi u tuđem titlu {_pc(tb['udio_tudih_rijeci'])} → "
                  f"{_pc(ts['udio_tudih_rijeci'])}, titlova {tb['titlova']} → {ts['titlova']} ({ts['s_crticom']} s "
                  f"crticom, kratkih {tb['kratkih_titlova']} → {ts['kratkih_titlova']})", flush=True)
            gr = granica_titla(o["titl"])
            if gr:
                print("   gornja granica titla: " + gr, flush=True)
            st = redak_stane(o["titl"], o.get("promjena_preklopa"))
            if st:
                print("   riječ u preklopu → stane: " + st, flush=True)
        elif o.get("promjena_preklopa"):
            print("   riječ u preklopu → stane: " + redak_stane(None, o["promjena_preklopa"]), flush=True)
        if o.get("kratkih"):
            print(f"   krive kratke po uzroku: " + ", ".join(f"{u} {c}" for u, c in o["kratke_uzroci"].items()),
                  flush=True)
            if o.get("kratke_preklop"):
                print("   krive kratke u preklopu (M19.1b4c3): " + ", ".join(
                    f"{u} {p} / {n}" for u, (n, p) in o["kratke_preklop"].items()), flush=True)
            if o.get("podjela_kratkih"):
                print("   podjela (M19.1b4c2): od {u_tudjem} krivih kratkih u tuđem odsječku segmentacija našla "
                      "{nadeno}, glas prihvatio {prihvaceno}; bez preklopa {u_tudjem_bez_preklopa} → našla "
                      "{nadeno_bez_preklopa}, prihvatio {prihvaceno_bez_preklopa}".format(
                          **{"u_tudjem_bez_preklopa": 0, "nadeno_bez_preklopa": 0, "prihvaceno_bez_preklopa": 0,
                             **o["podjela_kratkih"]}), flush=True)
            if o["krive_kratke"] and len(o["krive_kratke"]) <= 12:
                print(ispis_kratkih(o["krive_kratke"]), flush=True)
        print("   rečenice po G-u (glas×broj): " + "; ".join(
            f"{g}: " + " ".join(f"{v}×{c}" for v, c in red.items()) for g, red in o["matrica"].items()), flush=True)
        rezultati.append(o)
    zapis = {"ime": govor_dir.name, "varijanta": ref.get("varijanta"), "opis": ref.get("opis"),
             "izvor": ref.get("izvor"), "minuta": round(ref["trajanje"] / 60, 2), "glasovi": ref.get("glasovi"),
             "buka": (ref.get("buka") or {}).get("snr_govorni_pojas_db") if ref.get("buka") else None,
             "udio_preklopa": ref.get("udio_preklopa"), "priprema": priprema, "ciscenje": ciscenje or None,
             "tihi": tihi, "tihi_prag": tihi_prag, "tihi_min_s": tihi_min_s,
             "nacin": oznaka, "env_nacina": env_nacina or None,
             "razine_po_glasu": razine,
             "rezultati": rezultati}
    if savrseni and ref.get("rijeci"):
        zapis["savrseni"] = mjeri_savrsene(ref, proj, rad, [n], env)   # samo s --broj (manje CI minuta)
    rad.mkdir(parents=True, exist_ok=True)
    (rad / "govornici_mjerenje.json").write_text(json.dumps(zapis, ensure_ascii=False, indent=1), encoding="utf-8")
    return zapis


def _pc(x):
    return "—" if x is None else f"{x * 100:.0f} %"


def _trecine(o):
    t = o.get("trecine")
    return " / ".join(_pc(x).replace(" %", "") for x in t) if t else "—"


def _ram(o):
    return f"{o['ram_mb'] / 1024:.1f} GB" if o.get("ram_mb") else "—"


def _ime(z):
    """Ime snimke u tablici; s oznakom pripreme zvuka kad je mjerenje zadalo SHOFE_GOVORNICI_PRIPREMA (M18.4b1)."""
    ime = z["ime"] + (f" + buka {z['buka']:g} dB" if z.get("buka") is not None and z["ime"].find("buka") < 0 else "")
    p = z.get("priprema")
    if p is not None:
        ime += " · bez filtra" if str(p).strip() in ("0", "ne") else f" · filtar {p} Hz"
    c = z.get("ciscenje")
    if c:
        ime += f" · čišćenje {c}"   # M18.4b1b: buka oduzeta za segmentaciju
    if z.get("tihi") is not None and str(z["tihi"]).strip() in ("0", "ne"):
        ime += " · bez tihih"      # M18.4b2: staro grupiranje (bez skupina tihih komadića)
    if z.get("tihi_prag") is not None:
        ime += f" · skupina od {z['tihi_prag']}"   # M18.4b2b
    if z.get("tihi_min_s") is not None:
        ime += (" · skupina kao 0.99.44" if str(z["tihi_min_s"]).strip().lower() == "grozd"   # M18.4b2c
                else f" · skupina ≥ {z['tihi_min_s']} s")
    if z.get("nacin"):
        ime += f" · {z['nacin']}"   # M19.1b4: mjerni prekidači (mjeri --varijanta)
    return ime


def _mjera_nacina(o):
    """Glavna mjera za usporedbu načina: duge rečenice bez preklopa (AMI), inače duge rečenice."""
    v = o.get("tocno_duge_bez_preklopa")
    return o.get("tocno_duge") if v is None else v


def tablica_nacina(zapisi):
    """M19.1b4: isti razgovor zadano i s mjernim prekidačima (mjeri --varijanta), redak po načinu: duge (bez
    preklopa), kratke, točno, rečenica bez govornika, najlošiji govornik, razlika prema zadanom. Samo razgovori
    koji imaju barem jedan način."""
    po_imenu = {}
    for z in zapisi:
        po_imenu.setdefault(z["ime"], []).append(z)
    redci = []
    for ime, zs in po_imenu.items():
        if not any(z.get("nacin") for z in zs):
            continue
        zs = sorted(zs, key=lambda z: (bool(z.get("nacin")), z.get("nacin") or ""))
        osnova = {o["broj"]: o for z in zs if not z.get("nacin") for o in z["rezultati"]}
        for z in zs:
            for o in z["rezultati"]:
                m = _mjera_nacina(o)
                b = osnova.get(o["broj"])
                razlika = "—"
                if z.get("nacin") and b is not None and m is not None and _mjera_nacina(b) is not None:
                    d = round((m - _mjera_nacina(b)) * 100)
                    razlika = f"{d:+d}" if d else "0"
                pg = o.get("po_glasu") or {}
                najlosiji = min(((v.get("tocno_duge_bez_preklopa"), g) for g, v in pg.items()
                                 if v.get("tocno_duge_bez_preklopa") is not None), default=None)
                ku = o.get("kratke_uzroci")
                ku = " / ".join(str(ku.get(u, 0)) for u in UZROCI_KRIVIH) if ku else "—"
                redci.append(f"| {_ime(z)} | {o['broj']} | {o['pronadeno']} / {o['govornika']} | {_pc(m)} | "
                             f"{razlika} | {_pc(o.get('tocno_kratke'))} | {ku} | {_tudji_odsjecak(o)} | "
                             f"{_pc(o.get('tocno'))} | "
                             f"{o.get('bez_govornika', '—')} | "
                             + (f"{najlosiji[1]} {_pc(najlosiji[0])}" if najlosiji else "—") + " |")
    if not redci:
        return None
    return "\n".join(["| snimka · način | broj | pronađeno | duge (bez preklopa) | prema zadanom (bodova) | kratke | "
                      "krive kratke: bez odsječka / u tuđem odsječku / svoj odsječak | u tuđem: u preklopu · "
                      "podjela našla (bez preklopa) | točno | bez govornika | "
                      "najlošiji govornik |", "|---|---|---|---|---|---|---|---|---|---|---|"] + redci)


def _tudji_odsjecak(o):
    """M19.1b4c3: krive kratke „u tuđem odsječku” — koliko ih je u preklopu i (uz SHOFE_GOVORNICI_DIJAG i podjelu)
    koliko ih je bez preklopa podjela uopće našla: „412 / 484 · 9 / 72”."""
    kp = (o.get("kratke_preklop") or {}).get(UZROCI_KRIVIH[1])
    dio = [f"{kp[1]} / {kp[0]}" if kp else "—"]
    pk = o.get("podjela_kratkih")
    if pk and "u_tudjem_bez_preklopa" in pk:
        dio.append(f"{pk['nadeno_bez_preklopa']} / {pk['u_tudjem_bez_preklopa']}")
    return " · ".join(dio)


def tablica(zapisi):
    redci = ["| snimka | min | broj | rečenica (kratkih) | pronađeno | točno | duge | kratke | po većini | vrijeme | "
             "po trećinama % | brzina | RAM | cilj 90 % |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        ime = _ime(z)
        for o in z["rezultati"]:
            redci.append(f"| {ime} | {z['minuta']:.1f} | {o['broj']} | {o['recenica']} ({o['kratkih']}) | "
                         f"{o['pronadeno']} / {o['govornika']} | {_pc(o['tocno'])} | {_pc(o['tocno_duge'])} | "
                         f"{_pc(o['tocno_kratke'])} | {_pc(o['tocno_vecinom'])} | {_pc(o['vrijeme'])} | "
                         f"{_trecine(o)} | {o['brzina']:.0f}× | {_ram(o)} | {'✅' if o['prolazi'] else '❌'} |")
    return "\n".join(redci)


def tablica_preklopa(zapisi):
    """M18.4a: točnost po vrsti rečenice na pravom razgovoru (samo snimke s oznakom preklopa)."""
    redci = []
    for z in zapisi:
        for o in z["rezultati"]:
            if "u_preklopu" not in o:
                continue
            redci.append(f"| {_ime(z)} | {o['broj']} | {_pc(z.get('udio_preklopa'))} | {o['u_preklopu']} / "
                         f"{o['recenica']} | {_pc(o['tocno'])} | {_pc(o['tocno_bez_preklopa'])} | "
                         f"{_pc(o['tocno_duge_bez_preklopa'])} | {_pc(o['tocno_kratke'])} | {_pc(o['tocno_preklop'])} | "
                         f"{o.get('bez_govornika', '—')} |")
    if not redci:
        return None
    return "\n".join(["| snimka | broj | govora u preklopu | rečenica u preklopu | točno sve | bez preklopa | "
                      "duge bez preklopa | kratke | u preklopu | bez govornika |",
                      "|---|---|---|---|---|---|---|---|---|---|"] + redci)


def _mj(t, k):
    return _pc((t.get(k) or {}).get("udio_mijesanih"))


def granica_titla(t):
    """M18.4b3b: jedan redak — miješani titlovi govornici.json → savršeni odsječci → savršene riječi i uzroci."""
    if not t or "savrsene_rijeci" not in t:
        return ""
    u = (t.get("sa") or {}).get("uzroci") or {}
    return (f"miješanih {_mj(t, 'sa')} → savršeni odsječci {_mj(t, 'savrseni_odsjecci')} → savršene riječi "
            f"{_mj(t, 'savrsene_rijeci')}; tuđe riječi {u.get('kriv_govornik', '—')} krivog govornika (u preklopu "
            f"{u.get('kriv_u_preklopu', '—')}) + {u.get('pravilo', '—')} po pravilu; bez pravila upadice "
            f"{_mj(t, 'sa_bez_upadice')} / {_mj(t, 'savrsene_bez_upadice')}; kraći odsječak {_mj(t, 'kraci')} / "
            f"{_mj(t, 'savrseni_kraci')}")


def tablica_granice(zapisi):
    """M18.4b3b: gornja granica titla po govorniku — isti titl sa savršenim odsječcima i savršenim riječima."""
    redci = []
    for z in zapisi:
        for o in z["rezultati"]:
            t = o.get("titl")
            if not t or "savrsene_rijeci" not in t:
                continue
            sa, so, sr = t.get("sa") or {}, t["savrseni_odsjecci"], t["savrsene_rijeci"]
            u = sa.get("uzroci") or {}
            bu, bs = t.get("sa_bez_upadice") or {}, t["savrsene_bez_upadice"]
            redci.append(
                f"| {_ime(z)} | {o['broj']} | {_mj(t, 'sa')} → {_mj(t, 'savrseni_odsjecci')} → "
                f"{_mj(t, 'savrsene_rijeci')} | {_pc(sa.get('udio_tudih_rijeci'))} → "
                f"{_pc(so.get('udio_tudih_rijeci'))} → {_pc(sr.get('udio_tudih_rijeci'))} | "
                f"{u.get('kriv_govornik', '—')} ({u.get('kriv_u_preklopu', '—')}) / {u.get('pravilo', '—')} | "
                f"{_mj(t, 'sa_bez_upadice')} / {_mj(t, 'savrsene_bez_upadice')} · titlova "
                f"{sa.get('titlova', '—')} → {bu.get('titlova', '—')}, kratkih {sa.get('kratkih_titlova', '—')} → "
                f"{bu.get('kratkih_titlova', '—')} (savršene {sr['titlova']} → {bs['titlova']}) | "
                f"{_mj(t, 'kraci')} / {_mj(t, 'savrseni_kraci')} |")
    if not redci:
        return ""
    return "\n".join(["| snimka | broj | miješanih titlova: govornici.json → savršeni odsječci → savršene riječi | "
                      "riječi u tuđem titlu (isto) | tuđe riječi (govornici.json): krivog govornika (u preklopu) / "
                      "pravog po pravilu upadice | bez pravila upadice: miješanih (govornici.json / savršene "
                      "riječi), titlova, kratkih (< 1 s) | riječ u preklopu → kraći odsječak: miješanih "
                      "(govornici.json / savršeni odsječci) |", "|---|---|---|---|---|---|---|"] + redci)


def _bod(t, a, b):
    """Razlika miješanih titlova a − b u postotnim bodovima (pozitivno = b miješa manje)."""
    x, y = (t.get(a) or {}).get("udio_mijesanih"), (t.get(b) or {}).get("udio_mijesanih")
    if x is None or y is None:
        return None
    return round((x - y) * 100, 1)


def redak_stane(t, pp=None):
    """M18.4b3c: jedan redak — miješani titlovi do 0.99.46 (najveće preklapanje) → kraći → stane (tolerancije), stvarni i savršeni odsječci;
    koliko govora mijenja govornika riječi."""
    dijelovi = []
    if pp:
        dijelovi.append(f"preklop odsječaka {_pc(pp['udio_preklopa_odsjecaka'])} govora, govornik riječi drugi u "
                        f"{_pc(pp['udio_promijenjenih'])}")
    if t and "stane" in t:
        tol = " / ".join(_mj(t, _kljuc_stane(x)) for x in TOLERANCIJE_STANE)
        u = (t.get("stane") or {}).get("uzroci") or {}
        dijelovi.append(f"miješanih {_mj(t, 'najvece')} → kraći {_mj(t, 'kraci')} → stane {tol} (tol "
                        f"{' / '.join(f'{x:g}' for x in TOLERANCIJE_STANE)} s), {_bod(t, 'najvece', 'stane')} boda manje; "
                        f"savršeni {_mj(t, 'savrseni_najvece')} → {_mj(t, 'savrseni_kraci')} → "
                        f"{_mj(t, 'savrseni_stane')}; tuđe riječi krivog govornika {u.get('kriv_govornik', '—')} / "
                        f"po pravilu {u.get('pravilo', '—')}")
    return "; ".join(dijelovi)


def tablica_stane(zapisi):
    """M18.4b3c: riječ u preklopu odsječaka → najkraći odsječak u koji stane cijela. Zadano od 0.99.47 (uvjet iz ROADMAP-a ispunjen u #227):
    stvarni odsječci miješaju ≥ 2 boda manje, a rečenice (VoxPopuli, AMI duge) ostaju iste — rečenice ne ovise o
    pripisivanju riječi; `promjena_preklopa` pokaže koliko govora bi uopće dobilo drugog govornika riječi."""
    redci = []
    for z in zapisi:
        for o in z["rezultati"]:
            t, pp = o.get("titl"), o.get("promjena_preklopa")
            if not pp and not (t and "stane" in t):
                continue
            pr = (f"{_pc(pp['udio_preklopa_odsjecaka'])} · {_pc(pp['udio_promijenjenih'])}" if pp else "—")
            if t and "stane" in t:
                tol = " / ".join(_mj(t, _kljuc_stane(x)) for x in TOLERANCIJE_STANE)
                u0 = (t.get("najvece") or {}).get("uzroci") or {}
                u1 = (t.get("stane") or {}).get("uzroci") or {}
                redci.append(f"| {_ime(z)} | {o['broj']} | {pr} | {_mj(t, 'najvece')} → {_mj(t, 'kraci')} → {tol} | "
                             f"{_bod(t, 'najvece', 'stane')} | {_mj(t, 'savrseni_najvece')} → {_mj(t, 'savrseni_kraci')} "
                             f"→ {_mj(t, 'savrseni_stane')} | {_pc((t.get('najvece') or {}).get('udio_tudih_rijeci'))} → "
                             f"{_pc((t.get('stane') or {}).get('udio_tudih_rijeci'))} | "
                             f"{u0.get('kriv_govornik', '—')} / {u0.get('pravilo', '—')} → "
                             f"{u1.get('kriv_govornik', '—')} / {u1.get('pravilo', '—')} | "
                             f"{(t.get('najvece') or {}).get('titlova', '—')} → {(t.get('stane') or {}).get('titlova', '—')} |")
            else:
                redci.append(f"| {_ime(z)} | {o['broj']} | {pr} | — | — | — | — | — | — |")
    if not redci:
        return ""
    tol = " / ".join(f"{x:g}" for x in TOLERANCIJE_STANE)
    return "\n".join([f"| snimka | broj | preklop odsječaka · govornik riječi drugi | miješanih titlova: do 0.99.46 → "
                      f"kraći → stane (tol {tol} s) | boda manje (stane 0,1 s) | savršeni odsječci: do 0.99.46 → kraći → "
                      f"stane | riječi u tuđem titlu | tuđe riječi krivog govornika / po pravilu upadice | titlova |",
                      "|---|---|---|---|---|---|---|---|---|"] + redci)


def redak_potvrda(t):
    """M18.4b3d: jedan redak — potvrda slušatelja preko tuđe nedovršene rečenice zadržana → izostavljena."""
    if not t or "savrsene_izostavi" not in t:
        return ""
    sz, si = t.get("sa_izostavi") or {}, t["savrsene_izostavi"]
    return (f"miješanih {_mj(t, 'sa_zadrzi')} → {_mj(t, 'sa_izostavi')} ({_bod(t, 'sa_zadrzi', 'sa_izostavi')} "
            f"boda manje); savršene riječi {_mj(t, 'savrsene_zadrzi')} → {_mj(t, 'savrsene_izostavi')}; "
            f"izostavljenih riječi {sz.get('izostavljenih', '—')} od {t.get('rijeci', '—')}, od toga riječi onoga "
            f"tko govori {sz.get('izgubljenih', '—')} (savršene riječi {si.get('izostavljenih')} / "
            f"{si.get('izgubljenih')})")


def tablica_potvrda(zapisi):
    """M18.4b3d: potvrda slušatelja („yeah”, „mm-hmm”, „aha”) preko tuđe nedovršene rečenice — u titlu onoga tko
    govori (do 0.99.47) ili izostavljena (zadano od 0.99.48, praksa titlova). Uvjet za zadano: titl nigdje ne miješa
    više (≤ 0,2 boda), a izgubljenih riječi onoga tko govori ≤ 10 % izostavljenih. AMI (#228): stvarni govornici
    0–1,1 boda manje, izgubljeno 3 / 48; savršene riječi 7–8 bodova manje, izgubljeno 4 / 360."""
    redci = []
    for z in zapisi:
        for o in z["rezultati"]:
            t = o.get("titl")
            if not t or "savrsene_izostavi" not in t:
                continue
            sz, si = t.get("sa_izostavi") or {}, t["savrsene_izostavi"]
            szd = t.get("sa_zadrzi") or {}
            redci.append(f"| {_ime(z)} | {o['broj']} | {_mj(t, 'sa_zadrzi')} → {_mj(t, 'sa_izostavi')} | "
                         f"{_bod(t, 'sa_zadrzi', 'sa_izostavi')} | {_mj(t, 'savrsene_zadrzi')} → "
                         f"{_mj(t, 'savrsene_izostavi')} | {sz.get('izostavljenih', '—')} / {t.get('rijeci', '—')} | "
                         f"{sz.get('izgubljenih', '—')} | {si.get('izostavljenih')} / {si.get('izgubljenih')} | "
                         f"{szd.get('titlova', '—')} → {sz.get('titlova', '—')} |")
    if not redci:
        return ""
    return "\n".join(["| snimka | broj | miješanih titlova: potvrda u titlu → izostavljena | boda manje | savršene "
                      "riječi: u titlu → izostavljena | izostavljenih riječi / riječi | od toga riječi onoga tko "
                      "govori (izgubljene) | savršene riječi: izostavljenih / izgubljenih | titlova |",
                      "|---|---|---|---|---|---|---|---|---|"] + redci)


def tablica_titla(zapisi):
    """M18.4b3: titl po govorniku na pravom razgovoru (snimke s riječima reference)."""
    redci = []
    for z in zapisi:
        for o in z["rezultati"]:
            t = o.get("titl")
            if not t:
                continue
            b, s, st = t["bez"], t["sa"], t.get("staro") or t["sa"]
            redci.append(f"| {_ime(z)} | {o['broj']} | {t['rijeci']} | {_pc(b['udio_mijesanih'])} → "
                         f"{_pc(st['udio_mijesanih'])} → {_pc(s['udio_mijesanih'])} | {_pc(b['udio_tudih_rijeci'])} → "
                         f"{_pc(st['udio_tudih_rijeci'])} → {_pc(s['udio_tudih_rijeci'])} | "
                         f"{b['titlova']} → {s['titlova']} | {s['s_crticom']} | {b['kratkih_titlova']} → "
                         f"{s['kratkih_titlova']} |")
    if not redci:
        return ""
    return "\n".join(["| snimka | broj | riječi | miješanih titlova: bez govornika → po govorniku s izglađivanjem do "
                      "0.99.45 → novo | riječi u tuđem titlu (isto) | "
                      "titlova | s crticom | kratkih (< 1 s) |", "|---|---|---|---|---|---|---|---|"] + redci)


def tablica_po_glasu(zapisi):
    """M18.4b1b: po stvarnom govorniku, od najtišeg — duge rečenice bez preklopa točno i rečenice bez govornika
    (gubi li Shofe tihog govornika u buci). Samo snimke s izmjerenim razinama glasova."""
    redci = []
    for z in zapisi:
        raz = z.get("razine_po_glasu") or {}
        if not raz:
            continue
        for o in z["rezultati"]:
            pg = o.get("po_glasu") or {}
            if not pg:
                continue
            glasovi = sorted(pg, key=lambda g: raz.get(g, 0.0))
            redci.append(f"| {_ime(z)} | {o['broj']} | " + "; ".join(
                f"{g} ({raz[g]:g}): {_pc(pg[g]['tocno_duge_bez_preklopa'])} · {pg[g]['bez_govornika']} / "
                f"{pg[g]['recenica']}" if g in raz else f"{g}: {_pc(pg[g]['tocno_duge_bez_preklopa'])}"
                for g in glasovi) + " |")
    if not redci:
        return None
    return "\n".join(["| snimka | broj | glas (dBFS): duge bez preklopa · bez govornika / rečenica, od najtišeg |",
                      "|---|---|---|"] + redci)


def tablica_tihih(zapisi, barem_s=10.0):
    """M18.4b2b: glasovi čiji komadići zajedno govore ≥ barem_s — koliko su komadići slični međusobno i najbližem
    govorniku prvog prolaza, i što je bilo s njihovom skupinom."""
    redci = []

    def r(x):
        return "—" if not x else " / ".join(f"{y:.2f}" for y in x)
    for z in zapisi:
        for o in z["rezultati"]:
            t = o.get("tihi_po_glasu") or {}
            for gl, v in (t.get("po_glasu") or {}).items():
                if v["govori_s"] < barem_s:
                    continue
                pg = (o.get("po_glasu") or {}).get(gl) or {}
                redci.append(f"| {_ime(z)} | {o['broj']} | {gl} | {_pc(pg.get('tocno_duge_bez_preklopa'))} | "
                             f"{v['komadica']} · {v['govori_s']} s | {r(v['medjusobno'])} | {r(v['prema_govorniku'])} | "
                             + (", ".join(f"{x['clanova']}" + (f" (+{x['tudih']} tuđih)" if x["tudih"] else "")
                                          + f" · {x['govori_s']} s · {x['slicnost']} · {x['razlog']}"
                                          for x in v["skupine"]) or "—")
                             + f" | ≥ {t.get('min_s')} s, < {t.get('prag')} |")
    if not redci:
        return None
    return "\n".join(["| snimka | broj | glas | duge bez preklopa | komadića · govor | međusobno min / med / max | "
                      "prema govorniku min / med / max | skupine (članova · govor · sličnost · ishod) | uvjet |",
                      "|---|---|---|---|---|---|---|---|---|"] + redci)


def prag_iz_kalibracije(zapisi):
    """Sažetak za SPOJI: najmanja sličnost istog čovjeka, najveća različitih, i prag s najmanje krivih parova."""
    isti = [v for z in zapisi for o in z["rezultati"] if o.get("kalibracija") and o["broj"] == "auto"
            for v in o["kalibracija"]["isti"]]
    raz = [v for z in zapisi for o in z["rezultati"] if o.get("kalibracija") and o["broj"] == "auto"
           for v in o["kalibracija"]["razliciti"]]
    if not isti and not raz:
        return None
    kandidati = sorted(set([round(x / 100, 2) for x in range(10, 91)]))
    def krivih(p):
        return sum(v < p for v in isti) + sum(v >= p for v in raz)
    najbolji = min(kandidati, key=lambda p: (krivih(p), abs(p - 0.45)))
    return {"parova_isti": len(isti), "parova_razliciti": len(raz), "min_isti": min(isti) if isti else None,
            "max_razliciti": max(raz) if raz else None, "prag": najbolji, "krivih_parova": krivih(najbolji)}


def mali_iz_kalibracije(zapisi):
    """M9.2b: mali grozdovi (ispod 2 % govora, iznad granice komadića) na svim snimkama bez --broj — koliko ih je
    pravilo malih spojilo s istim / drugim čovjekom, i koliko ih je ostalo govornicima (isti / drugi čovjek)."""
    sp = [m for z in zapisi for o in z["rezultati"] if o.get("kalibracija") and o["broj"] == "auto"
          for m in o["kalibracija"].get("mali_spojeni", [])]
    os_ = [m for z in zapisi for o in z["rezultati"] if o.get("kalibracija") and o["broj"] == "auto"
           for m in o["kalibracija"].get("mali_ostali", [])]
    if not sp and not os_:
        return None

    def sl(xs):
        return sorted(m["slicnost"] for m in xs)
    return {"spojeni_isti": sl(m for m in sp if m["isti"]), "spojeni_razliciti": sl(m for m in sp if not m["isti"]),
            "ostali_isti": sl(m for m in os_ if m["isti"]), "ostali_razliciti": sl(m for m in os_ if not m["isti"])}


def zakljucak(zapisi):
    auto = [(z["ime"], o) for z in zapisi for o in z["rezultati"] if o["broj"] == "auto"]
    zadan = [(z["ime"], o) for z in zapisi for o in z["rezultati"] if o["broj"] == "zadan"]
    pa = [i for i, o in auto if not o["prolazi"]]
    pz = [i for i, o in zadan if not o["prolazi"]]
    dijelovi = []
    if auto:
        dijelovi.append("bez --broj: " + ("sve snimke ✅" if not pa else "ne prolazi " + ", ".join(pa)))
    if zadan:
        dijelovi.append("s --broj: " + ("sve snimke ✅" if not pz else "ne prolazi " + ", ".join(pz)))
    return "; ".join(dijelovi) or "nema rezultata"


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("govor")
    m.add_argument("rad")
    m.add_argument("--broj", choices=("auto", "zadan", "oba"), default="oba")
    m.add_argument("--priprema", default=None,
                   help="SHOFE_GOVORNICI_PRIPREMA za govornici.py: 0 = bez filtra niskih, broj = granica u Hz")
    m.add_argument("--ciscenje", default=None,
                   help="SHOFE_GOVORNICI_CISCENJE za govornici.py: spektar | afftdn (+glas)")
    m.add_argument("--tihi", default=None,
                   help="SHOFE_GOVORNICI_TIHI za govornici.py: 0 = bez skupina tihih komadića (staro, M18.4b2)")
    m.add_argument("--tihi-prag", default=None,
                   help="SHOFE_GOVORNICI_TIHI_PRAG: od koje sličnosti se komadići zbrajaju u skupinu (M18.4b2b)")
    m.add_argument("--tihi-min-s", default=None,
                   help="SHOFE_GOVORNICI_TIHI_MIN_S: koliko govora treba skupini bez --broj (M18.4b2b); "
                        "grozd = granica pravog grozda kao do 0.99.44 (M18.4b2c)")
    m.add_argument("--varijanta", default=None,
                   help="M19.1b4: mjerni prekidači „oznaka:KLJUC=V,KLJUC=V” (ključ bez SHOFE_ = SHOFE_GOVORNICI_…), "
                        "npr. „čišćenje+refine:ciscenje=spektar,refine=pouzdanost”")
    m.add_argument("--savrseni", action="store_true",
                   help="M19.1b: i govornici.py sa savršenim odsječcima iz oznaka riječi (AMI; mjerni prekidač "
                        "SHOFE_GOVORNICI_ODSJECCI)")
    ti = sub.add_parser("titl", help="M18.4b3c: titl po govorniku iz spremljenih datoteka (referenca.json + "
                                     "govornici_*.json iz artefakta), bez modela i bez skidanja")
    ti.add_argument("referenca")
    ti.add_argument("govornici")
    asr = sub.add_parser("asr", help="M19.2a: titl po govorniku iz pravog prepoznavanja govora (transcribe.py) na "
                                     "prvih N minuta, riječi poravnate s referencom AMI-ja → RAD/titl_asr.json")
    asr.add_argument("govor")
    asr.add_argument("rad")
    asr.add_argument("--minuta", type=float, default=10.0, help="koliko minuta od početka prepoznati (0 = sve)")
    asr.add_argument("--jezik", default="en")
    asr.add_argument("--model", default=None, help="whisper model za transcribe.py (zadano kao kod Marka)")
    asr.add_argument("--varijanta", default=None,
                     help="M19.2b1: mjerni način „oznaka:KLJUC=V,--arg=V” (ključ bez SHOFE_ = SHOFE_…), npr. "
                          "„vad03:vad_prag=0.3” ili „parakeet:--motor=parakeet” → RAD/titl_asr_<oznaka>.json")
    at = sub.add_parser("asr-tablica", help="M19.2a: tablica iz RAD/titl_asr*.json više snimki")
    at.add_argument("mape", nargs="+")
    ap_ = sub.add_parser("asr-preklop", help="M19.2c3a: načini riječi u preklopu iz spremljenog posla asr (RAD/…)")
    ap_.add_argument("mape", nargs="+")
    ap_.add_argument("--ami", help="mapa s AMI/<ime>/referenca.json (inače RAD/referenca.json)")
    t = sub.add_parser("tablica")
    t.add_argument("mape", nargs="+")
    t.add_argument("--json")
    t.add_argument("--naslov", default="Govornici na pravim glasovima (VoxPopuli hr)")
    a = ap.parse_args(argv)
    if a.cmd == "mjeri":
        mjeri(a.govor, a.rad, a.broj, priprema=a.priprema, ciscenje=a.ciscenje, tihi=a.tihi, tihi_prag=a.tihi_prag,
              tihi_min_s=a.tihi_min_s, savrseni=a.savrseni, nacin=a.varijanta)
        return 0
    if a.cmd == "asr":
        mjeri_asr(a.govor, a.rad, a.minuta or None, a.jezik, ["--model", a.model] if a.model else [],
                  nacin=a.varijanta)
        return 0
    if a.cmd == "asr-preklop":
        zap = [z for z in (preklop_iz_datoteka(p, a.ami) for p in a.mape) if z]
        print("\n### Govornik riječi u preklopu s pravim prepoznavanjem (M19.2c3a): miješanih titlova po načinu\n")
        print("Ćelija: prepoznavanje (miješanih / jedinica; bez nesigurnih; izgubljenih riječi uz potvrde) · "
              "referenca (savršen transkript)\n")
        print(tablica_nacina_preklopa(zap) or "nema rezultata")
        pb = [f"- {z['ime']}: {x}" for z in zap for x in z.get("primjeri_bez_para") or []]
        if pb:
            print("\nRiječi prepoznavanja bez para i referenca oko njih (M19.2c2b):\n")
            print("\n".join(pb))
        u = uzroci_nacina_preklopa(zap)
        if u:
            print("\nUzroci (prepoznavanje) i primjeri (* = riječ tuđeg govornika):\n")
            print("\n".join(u))
        return 0
    if a.cmd == "asr-tablica":
        sve = [_load(f) for p in a.mape for f in sorted(Path(p).glob("titl_asr*.json"))]
        zap = [z for z in sve if not z.get("varijanta")]
        print("### Titl po govorniku s pravim prepoznavanjem govora (AMI, M19.2a)\n")
        print(tablica_asr(zap) or "nema rezultata")
        tu = tablica_uzroka(zap)
        if tu:
            print("\n### Zašto je titl prepoznavanja miješan (M19.2c1; miješane jedinice po uzroku, riječi u zagradi)\n")
            print(tu)
            print("\n" + "; ".join(f"**{UZROCI_KRATKO[k]}** — {UZROCI_OPIS[k]}" for k in UZROCI_TITLA))
            pr = primjeri_uzroka(zap)
            if pr:
                print("\nPrimjeri (stvarni govornici, * = riječ tuđeg govornika):\n")
                print("\n".join(pr))
        tp = tablica_poravnanja(zap)
        if tp:
            print("\n### Poravnanje sa skraćenicama (M19.2c2): bez → sa („that” + „'s” = „that's”, i obrnuto)\n")
            print(tp)
            nb = najcesce_bez_para(zap)
            if nb:
                print("\nNajčešće riječi prepoznavanja bez para u referenci (nakon skraćenica):\n")
                print("\n".join(nb))
        tn = tablica_nacina_preklopa(zap)
        if tn:
            print("\n### Govornik riječi u preklopu (M19.2c3a): miješanih titlova po načinu — prepoznavanje · "
                  "referenca\n")
            print(tn)
        tg = tablica_gubitka(sve)
        if tg:
            print("\n### Gdje se gube riječi (M19.2b1; riječi reference bez poštapalica)\n")
            print(tg)
        for z in sve:
            print(f"\n- {z['ime']}{' [' + z['varijanta'] + ']' if z.get('varijanta') else ''} ({z.get('model')}, "
                  f"prepoznavanje {z.get('sekunde_prepoznavanja')} s, priprema {z.get('priprema')}): "
                  f"{redak_asr(z.get('titl'))}\n  - gubitak: {redak_gubitka(z.get('gubitak'))}")
        return 0
    if a.cmd == "titl":
        ref, gov = _load(Path(a.referenca)), _load(Path(a.govornici))
        t = titl_po_govorniku(ref.get("rijeci") or [], gov.get("odsjecci", []))
        print("gornja granica titla: " + granica_titla(t))
        print("riječ u preklopu → stane: " + redak_stane(t, promjena_preklopa(gov.get("odsjecci"))))
        print("potvrda slušatelja: " + redak_potvrda(t))
        return 0
    zapisi = [_load(Path(p) / "govornici_mjerenje.json") for p in a.mape
              if (Path(p) / "govornici_mjerenje.json").exists()]
    print(f"### {a.naslov}\n")
    print(tablica(zapisi))
    print(f"\n**Zaključak:** {zakljucak(zapisi)}")
    tp = tablica_preklopa(zapisi)
    if tp:
        print("\n**Pravi razgovor — rečenice u preklopu (netko drugi govori ≥ 20 % rečenice) i bez njega:**\n")
        print(tp)
    tl = tablica_titla(zapisi)
    if tl:
        print("\n**Titl po govorniku (M18.4b3; SRT iz riječi reference, govornici iz govornici.json):**\n")
        print(tl)
    tgr = tablica_granice(zapisi)
    if tgr:
        print("\n**Gornja granica titla po govorniku (M18.4b3b; isti titl sa savršenim odsječcima iz oznaka AMI-ja "
              "i sa savršenim riječima):**\n")
        print(tgr)
    tst = tablica_stane(zapisi)
    if tst:
        print("\n**Riječ u preklopu odsječaka → najkraći odsječak u koji stane cijela (M18.4b3c; zadano od 0.99.47; "
              "do 0.99.46 = najveće preklapanje):**\n")
        print(tst)
    tpo = tablica_potvrda(zapisi)
    if tpo:
        print("\n**Potvrda slušatelja preko tuđe nedovršene rečenice (M18.4b3d; „yeah”, „mm-hmm”, „aha”): u titlu "
              "onoga tko govori (do 0.99.47) → izostavljena (zadano od 0.99.48):**\n")
        print(tpo)
    tn = tablica_nacina(zapisi)
    if tn:
        print("\n**Usporedba načina (M19.1b4; isti razgovor zadano i s mjernim prekidačima — čišćenje buke za "
              "segmentaciju, filtar niskih, refine prema pouzdanosti glasa):**\n")
        print(tn)
    tr = tablica_razina(zapisi)
    if tr:
        print("\n**Gdje se gubi točnost govornika (M19.1b; duge rečenice bez preklopa, u zagradi rečenice bez "
              "govornika): segmentacija = nađeni odsječci sa svojim pravim govornikom, sitno = sitni grozd sherpa-onnxa "
              "s govornikom po većini, grupirano = nakon grupiraj(), konačno = govornici.json; savršeni odsječci = "
              "granice iz oznaka AMI-ja, pa pravo grupiranje (ili savršeni grozdovi):**\n")
        print(tr)
    tg = tablica_po_glasu(zapisi)
    if tg:
        print("\n**Po govorniku (od najtišeg):**\n")
        print(tg)
    tt = tablica_tihih(zapisi)
    if tt:
        print("\n**Komadići po glasu (M18.4b2b; glasovi s ≥ 10 s govora u komadićima):**\n")
        print(tt)
    kal = prag_iz_kalibracije(zapisi)
    if kal:
        print(f"\n**Spajanje grozdova (bez --broj):** parova istog čovjeka {kal['parova_isti']} (najmanja sličnost "
              f"{kal['min_isti']}), različitih {kal['parova_razliciti']} (najveća {kal['max_razliciti']}); "
              f"prag s najmanje krivih parova: {kal['prag']} ({kal['krivih_parova']} krivih)")
    mali = mali_iz_kalibracije(zapisi)
    if mali:
        print(f"\n**Mali grozdovi (ispod 2 % govora, bez --broj):** spojeni s istim čovjekom {mali['spojeni_isti']}, "
              f"s drugim {mali['spojeni_razliciti']}; ostali govornici — isti čovjek {mali['ostali_isti']}, "
              f"drugi {mali['ostali_razliciti']}")
    if a.json:
        Path(a.json).write_text(json.dumps({"zapisi": zapisi, "zakljucak": zakljucak(zapisi)}, ensure_ascii=False,
                                           indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
