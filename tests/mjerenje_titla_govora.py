"""M17.3a: titl SPONTANOG govora — koliko pogrešaka whisper ostavi u titlu reela i pokazuje li ih whisperova
sigurnost riječi (`p` u transcript.json).

M11.1 je titl mjerio na čitanom govoru (FLEURS, `mjerenje_ispravka.py`): nakon Opusa 1,6–1,9 pogrešaka u minuti.
Marko govori spontano (reelovi, podcast u autu), a to je teže. Ovdje isti titl i ista ocjena, ali na govorima
zastupnika u Hrvatskom saboru (ParlaSpeech-HR 2.0, `make_sabor.py`), iz paketa koji `poluglasovi.yml` ionako
napravi (pravi transcribe.py + plan.py, način `reel`: svaki govor svoj projekt). Od M17.3a paket nosi i tekst
govora (`referenca`) i transcript.txt — zvuk ne treba, sve radi lokalno.

  python tests/mjerenje_titla_govora.py pripremi RAD --izlaz skup.json
      RAD = `mjerenje_poluglasova.py uvoz LOG RAD` (paket posla „montaza (reel, …)”). skup.json je isti oblik
      kao `mjerenje_ispravka.py pripremi` (titl, referenca, odsječci, transcript.txt) + `rijeci` (riječi
      zadržanih odsječaka sa sigurnošću p) → `mjerenje_ispravka.py zadatak / drugo / ocijeni` rade bez promjene.
      --drugi DUGO = RAD paketa „montaza (dugo, mali)” iste snimke: Parakeet kao „drugi čitač” (M11.1d) — pogreška
      koju Parakeet čuje jednako kao whisper vjerojatno je do zapisnika (nije doslovan), ne do titla.
      --slusatelj (uz --drugi, M17.3b): transcript.txt kakav bi bio s drugim slušateljem u proizvodu —
      Parakeetove riječi u vremenu reela (`pomak` iz projekti.json) → `slusatelj.neslaganja` → oznaka
      `[Parakeet: „…” → „…”]` na retku odsječka; `rijeci` dobiju `"drugi": true` (kalibracija te oznake).
  python tests/mjerenje_titla_govora.py sigurnost skup.json [--md DAT] [--json DAT]
      kalibracija: za svaki prag p koliko riječi bi bilo označeno (u minuti), koliko označenih je stvarno
      pogrešno (preciznost) i koliko pogrešaka ima označenu riječ (odziv). Pogreška = blok poravnanja titl ↔
      referenca koji se razlikuje i nakon `jednakovrijedno` (13 = trinaest …); ispuštena riječ je „uhvaćena”
      ako je označena riječ odmah uz nju.
  python tests/mjerenje_titla_govora.py razvrstaj skup.json [--ispravci NAZIV=ispravci.json ...] [--md] [--json]
      M17.3c: svaka pogreška koja ostane NAKON Claudea u jedan razred (RAZREDI): pokvareno, inačica (sa / s),
      oba motora isto (dno mjerenja: zapisnik nije doslovan), Parakeet točno označeno / bez oznake, oba krivo
      označeno / bez oznake. Uz `drugi_rijeci` (pripremi --slusatelj) i simulacija „uzmi Parakeetovo” po vrsti
      oznake (whisper ispustio / višak, nastavak, kratica, zamjena) — bez Claudea i nakon njega.
  pripremi … --treci treci.json [--bez-oznake-drugog]
      M17.3d2: uz Parakeetovu i oznaka trećeg slušatelja `[Canary: „…” → „…”]` (tekst `treci_slusatelj.py mjeri`,
      bez vremena riječi — `slusatelj.neslaganja` poravna po tokenima), `rijeci[].treci`; `--bez-oznake-drugog`
      = samo Canaryjeva oznaka u transcript.txt (Parakeet ostaje u podacima za razvrstaj).

Granica: tekst ParlaSpeecha je službeni zapisnik Sabora, poravnat sa zvukom i filtriran po slaganju s ASR-om
(ParlaSpeech zadrži samo snimke gdje se zapisnik i govor dobro slažu), ali zapisnik ponekad „ispegla” govor
(izostavi ponovljenu riječ, „ovaj”, ispravi padež). Takva razlika se broji kao pogreška, iako je titl vjeran
govoru — gornja granica, kao FLEURS čitač u M11.1.
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_transkripcije as mt  # noqa: E402

PRAGOVI = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


# --- priprema ---------------------------------------------------------------------------------------------

def _u_odsjecku(w, s):
    m = (w["s"] + w["e"]) / 2
    return s["od"] <= m < s["do"] or (m == s["do"])


def rijeci_odsjecaka(words, kept):
    """[{w, p, seg}] riječi zadržanih odsječaka, redom (riječ ide odsječku u kojem joj je sredina)."""
    out = []
    for s in kept:
        for i, w in enumerate(words):
            if _u_odsjecku(w, s):
                out.append({"w": w["w"], "p": w.get("p", 1.0), "seg": s["id"], "i": i})
    return out


def drugi_motor(ref, k, drugi_words):
    """„Drugi čitač” iste rečenice = DRUGI MOTOR na istom zvuku (Parakeet iz paketa načina `dugo`, vremena
    cijele snimke): za svaku referentnu rečenicu govora k riječi Parakeeta u njenom vremenu → oblik
    `druga_citanja` iz M11.1d, pa `mjerenje_ispravka.citac` razvrsta svaku pogrešku: „drugi isto” = Parakeet je
    čuo isto što whisper (vjerojatno zapisnik nije doslovan — „kad” / „kada”, „ovaj”), „drugi kao tekst” =
    samo whisper je krivo čuo."""
    sn = ref.get("snimke") or []
    out = []
    rec = [r for r in ref.get("recenice") or [] if r.get("govor") == k]
    for i, r in enumerate(rec):
        if "prva_snimka" not in r:
            continue
        a, b = sn[r["prva_snimka"]]["s"] - 0.15, sn[r["zadnja_snimka"]]["e"] + 0.15
        t = " ".join(w["w"] for w in drugi_words if a <= (w["s"] + w["e"]) / 2 < b)
        out.append({"recenica": i, "tekst": t, "udio": 1.0})
    return out


def drugi_u_reelu(drugi_words, pomak, trajanje):
    """Parakeetove riječi cijele snimke (paket `dugo`) → riječi reela (sredina u reelu, vrijeme od početka reela)
    — kao da je drugi slušatelj u transcribe.py prepoznao samo zvuk reela."""
    out = []
    for w in drugi_words:
        m = (w["s"] + w["e"]) / 2
        if pomak <= m < pomak + trajanje:
            out.append(dict(w, s=round(w["s"] - pomak, 3), e=round(w["e"] - pomak, 3)))
    return out


def rijeci_teksta(tekst):
    """M17.3d2: tekst motora bez vremena riječi (Canary u onnx-asr) → riječi za `slusatelj.neslaganja`, koji
    poravnava samo po tokenima (vremena ne gleda)."""
    return [{"w": t} for t in str(tekst or "").split()]


def s_oznakama(txt, edit, words, drugi, ime="Parakeet", u_tekst=True):
    """transcript.txt + oznake drugog slušatelja (slusatelj.oznaka na kraju retka svakog odsječka, kao plan.py)
    → (novi tekst, skup indeksa označenih whisperovih riječi). `u_tekst=False`: samo indeksi (M17.3d2: Parakeetovi
    podaci za ocjenu bez njegove oznake u tekstu)."""
    import slusatelj
    segs = sorted(edit["odsjecci"], key=lambda s: s["od"])
    groups = [[i for i, w in enumerate(words) if _u_odsjecku(w, s)] for s in segs]
    nes = slusatelj.neslaganja(words, drugi)
    po = slusatelj.po_odsjeccima(nes, groups)
    po_id = {segs[n]["id"]: v for n, v in po.items()}
    out = []
    for line in txt.splitlines():
        m = re.match(r"^.{3}#(\d+)\s", line)
        if u_tekst and m and int(m.group(1)) in po_id:
            line += slusatelj.oznaka(po_id[int(m.group(1))], ime)
        out.append(line)
    return "\n".join(out) + ("\n" if txt.endswith("\n") else ""), {i for x in nes for i in x["i"]}


def pripremi_reel(proj, ref, k, drugi_words=None, slusatelj=None, treci=None, oznaka_drugog=True,
                  treci_ime="Canary"):
    """Jedan reel = govor k iz referenca.json (`mjerenje_poluglasova.dijelovi`, način `reel`).
    M17.3d2: `treci` = tekst trećeg motora za ovaj reel (`treci_slusatelj.py mjeri`) → oznaka `[Canary: …]` na
    retku odsječka (iza Parakeetove), `rijeci[].treci`; `oznaka_drugog=False` = Parakeet samo u podacima."""
    proj = Path(proj)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    g = ref["govori"][k]
    snimke = [s for s in ref.get("snimke") or [] if s.get("govor") == k]
    rec = [r["t"] for r in ref.get("recenice") or [] if r.get("govor") == k] or [g["tekst"]]
    sek = sum(s["e"] - s["s"] for s in snimke) or (g["e"] - g["s"])
    kept = mi._kept(edit)
    txt = proj / "transcript.txt"
    titl = mi._titl(proj, edit)
    tekst = txt.read_text(encoding="utf-8") if txt.exists() else ""
    rijeci = rijeci_odsjecaka(words, kept)
    drugi_reel = None
    if slusatelj is not None:       # (pomak, trajanje) reela
        drugi_reel = drugi_u_reelu(drugi_words, *slusatelj)
        tekst, oznaceno = s_oznakama(tekst, edit, words, drugi_reel, u_tekst=oznaka_drugog)
        for r in rijeci:
            r["drugi"] = r["i"] in oznaceno
    if treci is not None:
        tekst, oznaceno = s_oznakama(tekst, edit, words, rijeci_teksta(treci), ime=treci_ime)
        for r in rijeci:
            r["treci"] = r["i"] in oznaceno
    return {
        **({"titl": titl} if titl is not None else {}),
        "minuta": round(sek / 60, 2),
        "referenca": g["tekst"],
        "recenice": rec,
        "govornik": g.get("govornik"),
        "odsjecci": [{"id": s["id"], "od": s["od"], "do": s["do"], "tekst": s["tekst"]} for s in kept],
        "rijeci": rijeci,
        "transcript_txt": tekst,
        "izvor": ref.get("izvor"),
        **({"druga_citanja": drugi_motor(ref, k, drugi_words)} if drugi_words else {}),
        # M17.3c: Parakeetove riječi reela (vremena reela) — za simulaciju „uzmi Parakeetovo” (`parakeet`)
        **({"drugi_rijeci": [{"w": w["w"], "s": w["s"], "e": w["e"]} for w in drugi_reel]}
           if drugi_reel is not None else {}),
        **({"treci_tekst": treci, "treci_ime": treci_ime} if treci is not None else {}),
    }


def pripremi(rad, drugi=None, slusatelj=False, treci=None, oznaka_drugog=True):
    """RAD paketa načina `reel`; `drugi` = RAD paketa načina `dugo` (Parakeet na cijeloj snimci) ili None;
    `treci` = rezultat `treci_slusatelj.py mjeri` (dict, M17.3d2) ili None."""
    treci_ime = {"canary": "Canary"}.get((treci or {}).get("model"), (treci or {}).get("model") or "Canary")
    rad = Path(rad)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    meta = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    dw = None
    if drugi:
        dw = json.loads((Path(drugi) / "dugo" / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    out = {}
    for p in meta["projekti"]:
        ime = p["ime"]
        if not ime.startswith("reel"):
            raise SystemExit(f"{ime}: titl se mjeri na paketu načina `reel` (svaki govor svoj projekt)")
        sl = (p["pomak"], p["trajanje"]) if slusatelj and dw else None
        t = ((treci or {}).get("reelovi") or {}).get(ime)
        out[ime] = pripremi_reel(rad / ime / "projekt", ref, int(ime[4:]), dw, sl,
                                 t["tekst"] if t else None, oznaka_drugog, treci_ime)
    return out


# --- kalibracija sigurnosti ---------------------------------------------------------------------------------

def _tokeni(rijeci):
    """Riječi s p → normalizirani tokeni [(token, p, indeks riječi)] („četiri-M” = dva tokena iste riječi)."""
    return [(t, w["p"], i) for i, w in enumerate(rijeci) for t in mt.normaliziraj(w["w"])]


def pogreske(referenca, rijeci):
    """Blokovi poravnanja koji se razlikuju i nakon jednakovrijednog zapisa → [{ref, hyp, rijeci: indeksi
    riječi titla u bloku (za ispušteno: susjedne), vrsta}]."""
    ht = _tokeni(rijeci)
    r, h = mt.normaliziraj(referenca), [t for t, _, _ in ht]
    out = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        ra, hb = r[a1:a2], h[b1:b2]
        if mi.jednakovrijedno(" ".join(ra)) == mi.jednakovrijedno(" ".join(hb)):
            continue
        if b2 > b1:
            idx = sorted({ht[j][2] for j in range(b1, b2)})
        else:   # ispušteno: riječi titla s obje strane
            idx = sorted({ht[j][2] for j in (b1 - 1, b1) if 0 <= j < len(ht)})
        n = mt.udaljenost(mi.jednakovrijedno(" ".join(ra)), mi.jednakovrijedno(" ".join(hb)))
        out.append({"ref": " ".join(ra), "hyp": " ".join(hb), "rijeci": idx, "pogresaka": n,
                    "vrsta": "ispusteno" if not hb else "visak" if not ra else "zamjena"})
    return out


def neslaganje_motora(r):
    """Indeksi riječi titla koje DRUGI MOTOR (Parakeet, `druga_citanja` reela spojena redom) nije čuo jednako —
    riječ whispera koja u poravnanju whisper ↔ Parakeet nije u „equal” bloku. Prazan skup bez drugog motora."""
    d = " ".join(x["tekst"] for x in sorted(r.get("druga_citanja") or [], key=lambda x: x["recenica"]))
    if not d:
        return None
    ht = _tokeni(r["rijeci"])
    dt = mt.normaliziraj(d)
    jednako = set()
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [t for t, _, _ in ht], dt, autojunk=False).get_opcodes():
        if op == "equal":
            jednako.update(range(a1, a2))
    return {ht[j][2] for j in range(len(ht))} - {ht[j][2] for j in jednako}


def kalibracija(skup, pragovi=PRAGOVI):
    """Po pragu: označeno riječi (i u minuti), preciznost (označene riječi u pogrešci), odziv (pogreške —
    ponderirane brojem pogrešnih riječi — s barem jednom označenom riječi)."""
    minuta = sum(r["minuta"] for r in skup.values())
    rijeci, blokovi = 0, []
    pogresne = set()
    sve_p = []
    for ime, r in skup.items():
        rw = r["rijeci"]
        rijeci += len(rw)
        bl = pogreske(r["referenca"], rw)
        for b in bl:
            blokovi.append((ime, b))
            if b["vrsta"] != "ispusteno":
                pogresne.update((ime, i) for i in b["rijeci"])
        sve_p += [(ime, i, w["p"]) for i, w in enumerate(rw)]
    ukupno = sum(b["pogresaka"] for _, b in blokovi)
    red = []
    for prag in pragovi:
        oz = {(ime, i) for ime, i, p in sve_p if p < prag}
        tocno = len(oz & pogresne)
        uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
        red.append({"prag": prag, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                    "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                    "preciznost": round(tocno / max(len(oz), 1), 3),
                    "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    # M17.3a: drugi motor kao oznaka (whisper ≠ Parakeet), sam i uz p < 0,5
    nes = {ime: neslaganje_motora(r) for ime, r in skup.items()}
    if all(v is not None for v in nes.values()):
        for naziv, prag in (("whisper ≠ Parakeet", None), ("whisper ≠ Parakeet ili p < 0,5", 0.5)):
            oz = {(ime, i) for ime, v in nes.items() for i in v}
            if prag is not None:
                oz |= {(ime, i) for ime, i, p in sve_p if p < prag}
            tocno = len(oz & pogresne)
            uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
            red.append({"prag": naziv, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                        "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                        "preciznost": round(tocno / max(len(oz), 1), 3),
                        "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    # M17.3b: oznaka drugog slušatelja kakvu proizvod upiše (slusatelj.neslaganja), sama i uz p < 0,5
    if all(any("drugi" in w for w in r["rijeci"]) or not r["rijeci"] for r in skup.values()) and \
            any("drugi" in w for r in skup.values() for w in r["rijeci"]):
        for naziv, prag in (("[Parakeet: …] (proizvod)", None), ("[Parakeet: …] ili p < 0,5", 0.5)):
            oz = {(ime, i) for ime, r in skup.items() for i, w in enumerate(r["rijeci"]) if w.get("drugi")}
            if prag is not None:
                oz |= {(ime, i) for ime, i, p in sve_p if p < prag}
            tocno = len(oz & pogresne)
            uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
            red.append({"prag": naziv, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                        "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                        "preciznost": round(tocno / max(len(oz), 1), 3),
                        "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    # M17.3d2: oznaka trećeg slušatelja (Canary) kakvu bi proizvod upisao, sama i uz Parakeetovu
    if any("treci" in w for r in skup.values() for w in r["rijeci"]):
        tn = next((r.get("treci_ime") for r in skup.values() if r.get("treci_ime")), "treći")
        for naziv, s_drugim in ((f"[{tn}: …] (proizvod)", False), (f"[Parakeet: …] ili [{tn}: …]", True)):
            oz = {(ime, i) for ime, r in skup.items() for i, w in enumerate(r["rijeci"])
                  if w.get("treci") or (s_drugim and w.get("drugi"))}
            tocno = len(oz & pogresne)
            uhvaceno = sum(b["pogresaka"] for ime, b in blokovi if any((ime, i) in oz for i in b["rijeci"]))
            red.append({"prag": naziv, "oznaceno": len(oz), "u_minuti": round(len(oz) / max(minuta, 1e-6), 1),
                        "udio_rijeci": round(len(oz) / max(rijeci, 1), 3),
                        "preciznost": round(tocno / max(len(oz), 1), 3),
                        "odziv": round(uhvaceno / max(ukupno, 1), 3)})
    vrste = {}
    for _, b in blokovi:
        vrste[b["vrsta"]] = vrste.get(b["vrsta"], 0) + b["pogresaka"]
    # p pogrešnih i točnih riječi (razdioba)
    p_pog = sorted(p for ime, i, p in sve_p if (ime, i) in pogresne)
    p_toc = sorted(p for ime, i, p in sve_p if (ime, i) not in pogresne)
    return {"minuta": round(minuta, 2), "rijeci": rijeci, "pogresaka": ukupno,
            "u_minuti": round(ukupno / max(minuta, 1e-6), 2), "vrste": vrste, "pragovi": red,
            "medijan_p_pogresnih": p_pog[len(p_pog) // 2] if p_pog else None,
            "medijan_p_tocnih": p_toc[len(p_toc) // 2] if p_toc else None,
            "primjeri": [f"{ime}: „{b['ref'] or '∅'}” → „{b['hyp'] or '∅'}” (p "
                         f"{', '.join(f'{skup[ime]['rijeci'][i]['p']:.2f}' for i in b['rijeci']) or '–'})"
                         for ime, b in blokovi]}


# --- M17.3c: što ostaje nakon Claudea ---------------------------------------------------------------------------

RAZREDI = (
    ("pokvareno", "Claude je promijenio točnu riječ"),
    ("inačica", "obje inačice su hrvatske riječi (sa / s, šta / što, ovome / ovom, jest / je) — zapisnik ili titl "
                "drži govornikovu, drugi standardnu"),
    ("oba motora isto", "Parakeet je čuo isto što je whisper ili što piše u titlu, a zapisnik piše drukčije "
                        "(zapisnik nije doslovan ili oba motora krivo čuju isto)"),
    ("Parakeet točno, označeno", "oznaka je pokazala točnu riječ, Claude je nije uzeo"),
    ("Parakeet točno, bez oznake", "Parakeet je čuo točno, ali oznake nema (filter: broj, poluglas, blok > 6)"),
    ("oba krivo, označeno", "motori se ne slažu, a nijedan nije točan"),
    ("oba krivo, bez oznake", "motori se ne slažu, nijedan nije točan, oznake nema"),
)
# riječi koje zapisnik Sabora rado „ispegla” (poštapalice, veznici na početku, kratki oblici) — samo za opis
KRATKE = {"a", "i", "u", "je", "se", "sa", "s", "evo", "ma", "pa", "to", "da", "ovaj", "znači", "dakle", "eto",
          "jel", "li", "ne", "na", "od", "o", "su", "bi", "bih", "ću", "će", "šta", "što", "jest", "jer", "ali",
          "kao", "kako", "sad", "sada", "hajmo", "ajmo", "nam", "mi", "vi", "ja", "ok"}


INACICE = {frozenset(x) for x in (("sa", "s"), ("šta", "što"), ("ovome", "ovom"), ("tome", "tom"),
                                   ("jest", "je"), ("hajmo", "ajmo"), ("ukoliko", "ako"), ("nekom", "nekome"),
                                   ("kojem", "kojemu"), ("svom", "svojem"), ("svom", "svome"), ("mog", "mojeg"),
                                   ("ovog", "ovoga"), ("tog", "toga"), ("kojeg", "kojega"), ("jel", "je li"),
                                   ("dal", "da li"), ("išta", "išto"), ("nešta", "nešto"), ("ništa", "ništa"))}


def je_inacica(a, b):
    """Svaki par riječi ref ↔ titl je poznata inačica iste riječi (isti broj riječi)."""
    return bool(a) and len(a) == len(b) and all(x == y or frozenset((x, y)) in INACICE for x, y in zip(a, b))


def _oznake_tokena(r, tok):
    """Za tokene `tok` (jednakovrijedno teksta prije Claudea) → [bool] je li riječ pod oznakom drugog slušatelja.
    `rijeci` su tokenizirane drukčije (normaliziraj), pa se poravnaju; zamjena bloka nasljeđuje oznaku bloka."""
    rt = []
    for w in r["rijeci"]:
        for t in mi.jednakovrijedno(w["w"]):
            rt.append((t, bool(w.get("drugi"))))
    out = [False] * len(tok)
    for op, a1, a2, b1, b2 in _poravnaj_tok(tok, [t for t, _ in rt]):
        if op == "equal":
            for k in range(a2 - a1):
                out[a1 + k] = rt[b1 + k][1]
        elif op == "replace":
            f = any(rt[j][1] for j in range(b1, b2))
            for k in range(a1, a2):
                out[k] = f
    return out


def _poravnaj_tok(a, b):
    return difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def _krivo(ref, hyp):
    """Skup položaja u referenci koji su u pogrešci (zamjena / ispušteno) i skup „utora” umetanja (višak ispred
    položaja a1) — za usporedbu prije / poslije."""
    poz, utori = set(), set()
    for op, a1, a2, b1, b2 in _poravnaj_tok(ref, hyp):
        if op == "equal":
            continue
        if a1 == a2:
            utori.add(a1)
        poz.update(range(a1, a2))
    return poz, utori


def razvrstaj_reel(r, ispravci=None):
    """Svaka pogreška titla NAKON Claudea (jednakovrijedni zapis, poravnanje s referencom cijelog reela) u jedan
    od RAZREDI, ponderirano brojem pogrešnih riječi. Parakeet = `druga_citanja` reela (riječi paketa `dugo` po
    rečenicama), oznaka = `rijeci[].drugi` (M17.3b, kakvu proizvod upiše). → (zbroj, primjeri, kratke)."""
    ref = mi.jednakovrijedno(r["referenca"])
    prije = mi.jednakovrijedno(mi._tekst(r))
    poslije = mi.jednakovrijedno(mi._tekst(r, ispravci))
    drugi = mi.jednakovrijedno(" ".join(x["tekst"] for x in sorted(r.get("druga_citanja") or [],
                                                                     key=lambda x: x["recenica"])))
    oznaka = _oznake_tokena(r, prije)
    krivo_prije, utori_prije = _krivo(ref, prije)
    # ref položaj → indeksi tokena „prije” (za oznaku)
    prije_na, prije_utor = {}, {}
    for op, a1, a2, b1, b2 in _poravnaj_tok(ref, prije):
        if op == "equal" or (op == "replace" and a2 - a1 == b2 - b1):
            for k in range(a1, a2):
                prije_na[k] = [b1 + k - a1]
        elif op == "replace":
            for k in range(a1, a2):
                prije_na[k] = list(range(b1, b2))
        elif op == "delete":    # ispušteno: susjedne riječi
            for k in range(a1, a2):
                prije_na[k] = [j for j in (b1 - 1, b1) if 0 <= j < len(prije)]
        else:                   # višak prije Claudea: umetnute riječi stoje u utoru a1
            prije_utor[a1] = list(range(b1, b2))
    zbroj = {k: 0 for k, _ in RAZREDI}
    primjeri = {k: [] for k, _ in RAZREDI}
    kratke = 0
    for op, a1, a2, b1, b2 in _poravnaj_tok(ref, poslije):
        if op == "equal":
            continue
        n = max(a2 - a1, b2 - b1)
        nasi = poslije[b1:b2]
        bilo_krivo = (any(k in krivo_prije for k in range(a1, a2)) if a2 > a1
                      else a1 in utori_prije or (a1 - 1) in krivo_prije or a1 in krivo_prije)
        kaze_p = mi._sto_kaze_drugi(ref, a1, a2, prije)
        kaze_d = mi._sto_kaze_drugi(ref, a1, a2, drugi) if drugi else None
        idx = set(prije_utor.get(a1, []))
        if a2 > a1:
            idx |= {j for k in range(a1, a2) for j in prije_na.get(k, [])}
        else:   # višak: riječi „prije” oko tog mjesta u referenci
            idx |= {j for k in (a1 - 1, a1) for j in prije_na.get(k, [])}
        oz = any(0 <= j < len(oznaka) and oznaka[j] for j in idx)
        if not bilo_krivo:
            raz = "pokvareno"
        elif je_inacica(ref[a1:a2], nasi):
            raz = "inačica"
        elif kaze_d is not None and (kaze_d == kaze_p or kaze_d == nasi):
            raz = "oba motora isto"
        elif kaze_d == ref[a1:a2]:
            raz = "Parakeet točno, označeno" if oz else "Parakeet točno, bez oznake"
        else:
            raz = "oba krivo, označeno" if oz else "oba krivo, bez oznake"
        zbroj[raz] += n
        if all(t in KRATKE for t in ref[a1:a2] + nasi):
            kratke += n
        primjeri[raz].append(f"{' '.join(ref[a1:a2]) or '∅'} → {' '.join(nasi) or '∅'}"
                             + (f" (Parakeet: {' '.join(kaze_d) or '∅'})" if kaze_d is not None
                                and raz != "oba motora isto" else ""))
    return zbroj, primjeri, kratke


def razvrstaj(skup, ispravci_po_nazivu):
    """{naziv: {"razredi": {razred: riječi}, "u_minuti": {…}, "primjeri": {…}, "kratke": n, "ukupno": n}}.
    Naziv "prije" = bez Claudea (tada „pokvareno” je 0)."""
    minuta = sum(r["minuta"] for r in skup.values())
    out = {}
    for naziv, isp in {"prije": {}, **ispravci_po_nazivu}.items():
        z = {k: 0 for k, _ in RAZREDI}
        pr = {k: [] for k, _ in RAZREDI}
        kratke = 0
        for ime, r in skup.items():
            a, b, c = razvrstaj_reel(r, (isp or {}).get(ime))
            kratke += c
            for k in z:
                z[k] += a[k]
                pr[k] += [f"{ime}: {x}" for x in b[k]]
        uk = sum(z.values())
        out[naziv] = {"razredi": z, "u_minuti": {k: round(v / max(minuta, 1e-6), 2) for k, v in z.items()},
                      "ukupno": uk, "ukupno_u_minuti": round(uk / max(minuta, 1e-6), 2), "kratke": kratke,
                      "primjeri": pr}
    return {"minuta": round(minuta, 2), "stanja": out}


# --- M17.3c: što bi dalo „uzmi Parakeetovo” na označenom mjestu (bez Claudea) --------------------------------

VRSTE_NESLAGANJA = (
    ("whisper ispustio", "Parakeet ima riječ više (whisperove riječi + nova)"),
    ("whisper višak", "whisper ima riječ više"),
    ("nastavak", "isti broj riječi, razlika samo u nastavku (ista osnova, zadnja ≤ 3 slova)"),
    ("kratica", "Parakeet kraticu piše kako zvuči („erha”, „pedeve”)"),
    ("zamjena", "ostalo: druga riječ"),
)
_KRATICA_ZVUK = re.compile(r"^(erha|pedeve|haenbe|ehaes|esdepe|hadeze|hazeze|dehaes|esha|hepe|ehaesa)$")


def _samo_nastavak(x, y):
    """Ista osnova (≥ 3 slova), razlika samo u zadnja ≤ 3 slova obiju riječi: „dobri” / „dobra”."""
    import os.path
    k = len(os.path.commonprefix([x, y]))
    return k >= 3 and len(x) - k <= 3 and len(y) - k <= 3


def vrsta_neslaganja(w, d):
    """Vrsta oznake [Parakeet: „w” → „d”] (tokeni kao slusatelj.tokeni)."""
    import slusatelj
    a, b = slusatelj.tokeni(w), slusatelj.tokeni(d)
    if any(_KRATICA_ZVUK.match(t) for t in b) and not any(_KRATICA_ZVUK.match(t) for t in a):
        return "kratica"
    if re.search(r"\b[A-ZČĆŠŽĐ]{2,5}\b", w) and not re.search(r"\b[A-ZČĆŠŽĐ]{2,5}\b", d):
        return "kratica"
    if len(b) > len(a) and all(t in b for t in a):
        return "whisper ispustio"
    if len(a) > len(b) and all(t in a for t in b):
        return "whisper višak"
    if len(a) == len(b) and a != b and all(_samo_nastavak(x, y) for x, y in zip(a, b) if x != y):
        return "nastavak"
    return "zamjena"


def parakeet(skup, ispravci=None):
    """Za svaku oznaku drugog slušatelja: koliko bi se pogrešnih riječi reela promijenilo da se na tom mjestu uzme
    Parakeetov tekst (samo to mjesto). Bez `ispravci`: na whisperovom tekstu (bez Claudea). S `ispravci`
    ({reel: {id: tekst}}): NAKON Claudea, samo oznake u odsječcima koje Claude nije dirao (što bi pravilo dodalo
    uz Claudea). Po vrsti oznake: oznaka, bolje (popravi riječi), gore (pokvari), isto. Granica: referenca je
    zapisnik (vidi `razvrstaj`, „oba motora isto”)."""
    import slusatelj
    out = {v: {"oznaka": 0, "bolje": 0, "gore": 0, "isto": 0, "popravljeno": 0, "pokvareno": 0, "primjeri": []}
           for v, _ in VRSTE_NESLAGANJA}
    minuta = 0.0
    for ime, r in skup.items():
        if r.get("drugi_rijeci") is None:
            continue
        minuta += r["minuta"]
        isp = {str(k): v for k, v in ((ispravci or {}).get(ime) or {}).items()}
        words = [{"w": w["w"]} for w in r["rijeci"]]
        # tekst reela kao niz komada: nedirnuti odsječak = whisperove riječi, ispravljeni = jedan komad
        komadi, gdje = [], {}
        for sg in r["odsjecci"]:
            if str(sg["id"]) in isp:
                komadi.append(isp[str(sg["id"])])
                continue
            for i, w in enumerate(r["rijeci"]):
                if w["seg"] == sg["id"]:
                    gdje[i] = len(komadi)
                    komadi.append(w["w"])
        ref = mi.jednakovrijedno(r["referenca"])
        osnova = mt.udaljenost(ref, mi.jednakovrijedno(" ".join(komadi)))
        for x in slusatelj.neslaganja(words, r["drugi_rijeci"]):
            if not all(i in gdje for i in x["i"]):
                continue        # Claude je taj odsječak već ispravio
            novo = list(komadi)
            for k, i in enumerate(x["i"]):
                novo[gdje[i]] = x["d"] if k == 0 else ""
            d = mt.udaljenost(ref, mi.jednakovrijedno(" ".join(t for t in novo if t))) - osnova
            v = out[vrsta_neslaganja(x["w"], x["d"])]
            v["oznaka"] += 1
            v["bolje" if d < 0 else "gore" if d > 0 else "isto"] += 1
            v["popravljeno"] += max(0, -d)
            v["pokvareno"] += max(0, d)
            v["primjeri"].append(f"{ime}: „{x['w']}” → „{x['d']}” ({d:+d})")
    return {"minuta": round(minuta, 2), "vrste": out, "nakon": bool(ispravci)}


def tablica_parakeeta(pk, primjera=6, naziv=None):
    kad = f"nakon Claudea ({naziv}), samo u odsječcima koje nije dirao" if pk.get("nakon") else "bez Claudea"
    red = [f"## „Uzmi Parakeetovo” na svakoj oznaci, {kad} (M17.3c): {_broj(round(pk['minuta'], 1))} min", "",
           "| vrsta oznake | oznaka | bolje | gore | isto | riječi popravljeno | pokvareno | neto u minuti |",
           "|---|---|---|---|---|---|---|---|"]
    for v, opis in VRSTE_NESLAGANJA:
        x = pk["vrste"][v]
        neto = (x["popravljeno"] - x["pokvareno"]) / max(pk["minuta"], 1e-6)
        red.append(f"| {v} — {opis} | {x['oznaka']} | {x['bolje']} | {x['gore']} | {x['isto']} | "
                   f"{x['popravljeno']} | {x['pokvareno']} | {_broj(round(neto, 2))} |")
    red.append("")
    for v, _ in VRSTE_NESLAGANJA:
        if pk["vrste"][v]["primjeri"][:primjera]:
            red.append(f"- {v}: " + "; ".join(pk["vrste"][v]["primjeri"][:primjera]))
    return "\n".join(red) + "\n"


def tablica_razreda(rz, primjera=8):
    st = rz["stanja"]
    nazivi = list(st)
    red = [f"## Što ostaje u titlu (M17.3c): {_broj(round(rz['minuta'], 1))} min, pogrešnih riječi u minuti "
           "(jednakovrijedni zapis)", "",
           "| razred | " + " | ".join(nazivi) + " |", "|---|" + "---|" * len(nazivi)]
    for k, opis in RAZREDI:
        red.append(f"| {k} — {opis} | " + " | ".join(
            f"{st[n]['razredi'][k]} ({_broj(st[n]['u_minuti'][k])})" for n in nazivi) + " |")
    red.append("| **ukupno** | " + " | ".join(f"**{st[n]['ukupno']} ({_broj(st[n]['ukupno_u_minuti'])})**"
                                              for n in nazivi) + " |")
    red.append("| od toga samo kratke riječi / poštapalice | " + " | ".join(str(st[n]["kratke"]) for n in nazivi)
               + " |")
    zadnji = nazivi[-1]
    red.append("")
    for k, _ in RAZREDI:
        p = st[zadnji]["primjeri"][k][:primjera]
        if p:
            red.append(f"- {k} ({zadnji}): " + "; ".join(p))
    return "\n".join(red) + "\n"


def _broj(x):
    return x if isinstance(x, str) else f"{x:g}".replace(".", ",")


def tablica(k):
    red = [f"## Titl spontanog govora prije Claudea (M17.3a): {_broj(round(k['minuta'], 1))} min, {k['rijeci']} riječi", "",
           f"Pogrešnih riječi (bez jednakovrijednih zapisa): **{k['pogresaka']} = {_broj(k['u_minuti'])} u minuti**; "
           f"vrste: {', '.join(f'{v} {n}' for v, n in k['vrste'].items())}. Medijan p: pogrešne "
           f"{k['medijan_p_pogresnih']}, točne {k['medijan_p_tocnih']}.", "",
           "| prag p < | označeno riječi | u minuti | udio riječi | preciznost | odziv pogrešaka |",
           "|---|---|---|---|---|---|"]
    for r in k["pragovi"]:
        red.append(f"| {_broj(r['prag'])} | {r['oznaceno']} | {_broj(r['u_minuti'])} | {_broj(round(100 * r['udio_rijeci'], 1))} % | "
                   f"{r['preciznost']:.0%} | {r['odziv']:.0%} |".replace("%", " %"))
    return "\n".join(red) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("rad")
    p.add_argument("--izlaz", required=True)
    p.add_argument("--drugi", help="RAD paketa načina dugo (Parakeet) — drugi motor kao „drugi čitač”")
    p.add_argument("--slusatelj", action="store_true",
                   help="uz --drugi: transcript.txt s oznakama drugog slušatelja (M17.3b, slusatelj.py)")
    p.add_argument("--treci", help="M17.3d2: treci.json (`treci_slusatelj.py mjeri` / `uvoz`) → oznaka [Canary: …]")
    p.add_argument("--bez-oznake-drugog", action="store_true",
                   help="M17.3d2: Parakeet ostaje u podacima (razvrstaj), ali bez oznake u transcript.txt")
    s = sub.add_parser("sigurnost")
    s.add_argument("skup")
    s.add_argument("--md")
    s.add_argument("--json")
    s.add_argument("--primjeri", type=int, default=0)
    r = sub.add_parser("razvrstaj", help="M17.3c: preostale pogreške nakon Claudea po razredu")
    r.add_argument("skup")
    r.add_argument("--ispravci", action="append", default=[], help="NAZIV=ispravci.json (kao mjerenje_ispravka)")
    r.add_argument("--md")
    r.add_argument("--json")
    r.add_argument("--primjeri", type=int, default=8)
    a = ap.parse_args(argv)
    if a.cmd == "pripremi":
        treci = json.loads(Path(a.treci).read_text(encoding="utf-8")) if a.treci else None
        skup = pripremi(a.rad, a.drugi, a.slusatelj, treci, not a.bez_oznake_drugog)
        Path(a.izlaz).write_text(json.dumps(skup, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(skup)} reelova, {sum(r['minuta'] for r in skup.values()):.1f} min → {a.izlaz}")
        return
    skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
    if a.cmd == "razvrstaj":
        isp = {}
        for x in a.ispravci:
            naziv, dat = x.split("=", 1)
            isp[naziv] = json.loads(Path(dat).read_text(encoding="utf-8"))
        rz = razvrstaj(skup, isp)
        md = tablica_razreda(rz, a.primjeri)
        if any(r.get("drugi_rijeci") is not None for r in skup.values()):
            rz["parakeet"] = {"prije": parakeet(skup)}
            md += "\n" + tablica_parakeeta(rz["parakeet"]["prije"], a.primjeri)
            for naziv, x in isp.items():
                rz["parakeet"][naziv] = parakeet(skup, x)
                md += "\n" + tablica_parakeeta(rz["parakeet"][naziv], a.primjeri, naziv)
        print(md)
        if a.md:
            Path(a.md).write_text(md, encoding="utf-8")
        if a.json:
            Path(a.json).write_text(json.dumps(rz, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    k = kalibracija(skup)
    md = tablica(k)
    print(md)
    for x in k["primjeri"][:a.primjeri]:
        print(" ", x)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
