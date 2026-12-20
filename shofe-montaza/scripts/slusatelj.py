"""Drugi slušatelj (M17.3b): Parakeet prepozna isti zvuk reela kao whisper; gdje ne čuju isto, transcript.txt
dobije oznaku `[Parakeet: „whisper” → „Parakeet”]` za Claudeov ispravak titla (SKILL.md korak 7).

Zašto: whisperova sigurnost riječi (`p`, oznaka `[nesigurno: …]` za p < 0,5) na spontanom govoru (Sabor, M17.3a)
pokaže samo 15 % pogrešaka — whisper je siguran i kad griješi. Mjesta gdje drugi motor (Parakeet TDT 0.6B v3,
već u Shofeu za epizode) čuje drukčije pokažu ~70 % pogrešaka, a ~70 % oznaka je stvarno pogreška (ODLUKE.md).

transcribe.py (whisper, snimka < 5 min, hrvatski) pokrene Parakeet kad je njegov model već na disku (skinut za
epizodu) — `SHOFE_DRUGI_SLUSATELJ=0` isključi, `=1` uključi i kad model treba skinuti (~2,6 GB). Riječi idu u
`transcript.json → "drugi"`; plan.py poravna oba teksta (`neslaganja`) i upiše oznake. Bez Parakeeta sve je kao
prije. Riječi titla i vremena uvijek su whisperove — Parakeet samo pokaže gdje gledati.
"""
import difflib
import os
import re
import unicodedata

NAJVISE_RIJECI = 6        # blok dulji od toga (jedan motor nije čuo cijeli dio) nije korisna oznaka
_POLUGLAS = re.compile(r"^(e+|ee+h+|e+m+|m+|mhm|hm+|a+|a+h|a+m+|eh+|ah+|uh+|um+)$")
_KRAJ = ".,!?;:…\"'„“”»«()[]"


def tokeni(tekst):
    """Riječi za usporedbu: mala slova, bez interpunkcije; „EU-a” → „eu a” (isto kao mjerenja)."""
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", str(tekst).lower()))


def _bez_poluglasa(toks):
    return [t for t in toks if not _POLUGLAS.match(t)]


def _ima_znamenku(toks):
    return any(any(c.isdigit() for c in t) for t in toks)


def _prikaz(ws):
    return " ".join(str(w.get("w", "")).strip().strip(_KRAJ) for w in ws).strip()


# M17.3c: Parakeet kratice piše kako se izgovaraju („HDZ” → „hadeze”, „Republike Hrvatske” → „erha”). Na 31 min
# Sabora takve oznake nikad nisu bile whisperova pogreška (Claude ih je s pravom ostavio) — samo šum u koraku 7.
_SLOVA = {"a": "a", "b": "be", "c": "ce", "č": "če", "ć": "će", "d": "de", "đ": "đe", "e": "e", "f": "ef", "g": "ge",
          "h": "ha", "i": "i", "j": "je", "k": "ka", "l": "el", "m": "em", "n": "en", "o": "o", "p": "pe", "r": "er",
          "s": "es", "š": "eš", "t": "te", "u": "u", "v": "ve", "z": "ze", "ž": "že", "q": "ku", "w": "ve",
          "x": "iks", "y": "ipsilon"}
_PUNI_NAZIVI = (
    (re.compile(r"\brepubli(?:k[aeiu]|kom|ci) hrvatsk\w*", re.I), "RH"),
    (re.compile(r"\beuropsk\w* unij\w*", re.I), "EU"),
    (re.compile(r"\bporez\w* na dodan\w* vrijednost\w*", re.I), "PDV"),
    (re.compile(r"\bhrvatsk\w* narodn\w* bank\w*", re.I), "HNB"),
)
_KRATICA = re.compile(r"([A-ZČĆŠŽĐ]{2,6})(?:-([^\W\d_]+))?")


def kratica_zvukom(w, d):
    """True kad drugi motor (`d`) piše kraticu iz whisperovog teksta (`w`) slovo po slovo kako se izgovara:
    „HDZ” → „hadeze”, „SDP-a” → „esdepea”, „Republike Hrvatske” → „erha”, „PDV” → „pedeve”. Takvo mjesto nije
    neslaganje u onome što je rečeno."""
    t = str(w)
    for rx, kr in _PUNI_NAZIVI:
        t = rx.sub(kr, t)
    zvuk, ima = [], False
    for raw in re.findall(r"[^\W_]+(?:-[^\W_]+)?", t):
        m = _KRATICA.fullmatch(raw)
        if m:
            ima = True
            zvuk.append("".join(_SLOVA.get(c, c) for c in m.group(1).lower()) + (m.group(2) or "").lower())
        else:
            zvuk.extend(tokeni(raw))
    return ima and "".join(zvuk) == "".join(tokeni(d))


def neslaganja(words, drugi, najvise=NAJVISE_RIJECI):
    """Poravnanje whisperovih riječi (`words`) i riječi drugog motora (`drugi`, isti zvuk, isto vrijeme) po
    tokenima → [{"i": [indeksi riječi u words], "w": whisperov tekst, "d": tekst drugog motora}] za svaki blok
    koji se razlikuje. Ne bilježi se: razlika samo u poluglasima („eee”), broj znamenkama naspram broja riječima
    (13 / trinaest — isto izgovoreno), kratica koju drugi motor piše kako zvuči („HDZ” / „hadeze”, M17.3c), blok
    dulji od `najvise` riječi na bilo kojoj strani. Kad jedan motor
    riječ ima, a drugi nema, blok uzme i susjednu zajedničku riječ („da” → „da je”), da se vidi gdje je."""
    wt = [(t, i) for i, w in enumerate(words) for t in tokeni(w.get("w", ""))]
    dt = [(t, j) for j, w in enumerate(drugi or []) for t in tokeni(w.get("w", ""))]
    if not wt or not dt:
        return []
    a, b = [t for t, _ in wt], [t for t, _ in dt]
    out = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        wa, db = a[a1:a2], b[b1:b2]
        if _bez_poluglasa(wa) == _bez_poluglasa(db):
            continue
        if _ima_znamenku(wa) != _ima_znamenku(db):
            continue
        if len({wt[k][1] for k in range(a1, a2)}) > najvise or len({dt[k][1] for k in range(b1, b2)}) > najvise:
            continue
        if a1 == a2 or b1 == b2:        # umetnuto / ispušteno: uz susjednu zajedničku riječ
            if a1 > 0 and b1 > 0:
                a1, b1 = a1 - 1, b1 - 1
            elif a2 < len(a) and b2 < len(b):
                a2, b2 = a2 + 1, b2 + 1
            else:
                continue
        wi = sorted({wt[k][1] for k in range(a1, a2)})
        di = sorted({dt[k][1] for k in range(b1, b2)})
        x = {"i": wi, "w": _prikaz([words[i] for i in wi]), "d": _prikaz([drugi[j] for j in di])}
        if kratica_zvukom(x["w"], x["d"]):
            continue
        out.append(x)
    return out


def po_odsjeccima(nes, groups):
    """Neslaganja → {redni broj odsječka: [neslaganja]} (blok ide odsječku svoje prve whisperove riječi)."""
    gdje = {i: n for n, g in enumerate(groups) for i in g}
    out = {}
    for x in nes:
        n = gdje.get(x["i"][0])
        if n is not None:
            out.setdefault(n, []).append(x)
    return out


def oznaka(lista, ime="Parakeet"):
    """`   [Parakeet: „odluka” → „odluke”, „da” → „da je”]` ili "" (za redak transcript.txt)."""
    if not lista:
        return ""
    return f"   [{ime}: " + ", ".join(f"„{x['w']}” → „{x['d']}”" for x in lista) + "]"


def oznaka_samo_drugi(ws, ime="Parakeet"):
    """M20.3a: `   [čuo samo Parakeet: „Nakon nesreća je”]` za riječi odsječka koje su ušle iz stanke whispera
    ("izvor": "parakeet", popuni_rupe) ili "". Uzastopne riječi idu u jedan navod."""
    dijelovi, cur = [], []
    for w in ws:
        if w.get("izvor") == "parakeet":
            cur.append(w)
        elif cur:
            dijelovi.append(cur)
            cur = []
    if cur:
        dijelovi.append(cur)
    if not dijelovi:
        return ""
    return f"   [čuo samo {ime}: " + ", ".join(f"„{_prikaz(d)}”" for d in dijelovi) + "]"


def iz_transkripta(tr):
    """transcript.json (dict) → riječi drugog motora ili None."""
    d = (tr or {}).get("drugi") or {}
    return d.get("words") or None


# --- odluka u transcribe.py -----------------------------------------------------------------------------------

def postavka(okolina=None):
    """SHOFE_DRUGI_SLUSATELJ: "0" = nikad, "1" = uvijek (i skine model), inače "auto" = kad je model na disku."""
    v = (os.environ.get("SHOFE_DRUGI_SLUSATELJ", "") if okolina is None else okolina).strip().lower()
    return {"0": "ne", "ne": "ne", "1": "da", "da": "da"}.get(v, "auto")


def drugi_pokusaji(okolina=None):
    """M22.2b: plan.py traži ponovljene pokušaje i po riječima drugog slušatelja (SHOFE_DRUGI_POKUSAJI=0 isključi)."""
    v = (os.environ.get("SHOFE_DRUGI_POKUSAJI", "") if okolina is None else okolina).strip().lower()
    return v not in ("0", "ne")


def treba(motor, trajanje, jezik, model_na_disku, onnx_asr=True, okolina=None, kratko_do=300.0):
    """(da/ne, razlog). Samo uz whisper na kratkoj hrvatskoj snimci (reel); duga snimka ionako ide Parakeetom."""
    p = postavka(okolina)
    if p == "ne":
        return False, "iskljuceno"
    if motor != "whisper":
        return False, "motor"
    if trajanje >= kratko_do:
        return False, "duga"
    if (jezik or "").lower() not in ("hr", "auto"):
        return False, "jezik"
    if not onnx_asr:
        return False, "onnx-asr"
    if p == "da":
        return True, "ukljuceno"
    return (True, "model") if model_na_disku else (False, "nema-modela")


# --- M20.3a: rupe u whisperu koje je čuo drugi slušatelj ----------------------------------------------------------
# U buci auta (M20.3, run 49895371213) whisper ispusti cijele komade govora — najčešće baš ponovni početak (isti
# tekst drugi put: whisper ga „preskoči”), a VAD na očišćenom zvuku tamo vidi premalo govora, pa ni popravak rupa
# (≥ 1,2 s govora bez riječi) ne krene. Bez riječi taj se zvuk izreže kao stanka: ponovni početak nestane, pokušaj
# ostane u videu (ili misao bez početka). Parakeet na istom zvuku te dijelove čuje. Zato: u stanci whispera od
# barem RUPA_OD s riječi koje je čuo samo Parakeet uđu u transkript (oznaka "izvor": "parakeet") — titl ih ima,
# plan.py prepozna ponovni početak, a transcript.txt ih pokaže Claudeu kao `[čuo samo Parakeet: …]`.
RUPA_OD = 1.0          # stanka whispera (s) u kojoj se gledaju Parakeetove riječi
RUPA_RUB = 0.15        # Parakeetova riječ smije toliko prijeći u whisperovu susjednu riječ (vremena se razlikuju)
RUPA_RIJECI = 2        # barem toliko Parakeetovih riječi (bez poluglasa) u stanci — jedna riječ je često rub
# M22.3b (0.99.74): u dugoj stanci s glazbom s radija (pjevač) Parakeet zna „čuti” riječi („Señor Besha.”, run
# 50453474701) — whisperu ih VAD ni ne da, pa M20.3a stavi Parakeetove riječi u titl i stanka ostane u reelu.
# Parakeet je tu nesiguran (sigurnost riječi 0,54 / 0,20), a u svim stankama na snimkama iz auta gdje je čuo pravi
# govor najsigurnija riječ ima ≥ 0,89 (prosjek ≥ 0,72). Zato: barem jedna riječ u stanci sa sigurnošću ≥ RUPA_P.
# Riječi bez sigurnosti (stariji transkripti) prolaze kao prije.
RUPA_P = 0.75


def _u_rupi(d, a, b, rub=RUPA_RUB):
    return d["s"] >= a - rub and d["e"] <= b + rub and d["e"] > d["s"]


def rupe_drugog(words, drugi, od=RUPA_OD, rub=RUPA_RUB, barem=RUPA_RIJECI, p_barem="zadano", odbacene=None):
    """Stanke whispera (≥ `od` s, i prije prve i iza zadnje riječi) u kojima je drugi motor čuo barem `barem`
    riječi (bez poluglasa), od kojih je barem jedna sigurna ≥ `p_barem` (M22.3b; None = bez uvjeta)
    → [(a, b, [indeksi riječi u drugi])]. Stanke odbačene samo zbog sigurnosti idu u `odbacene` (lista)."""
    if not drugi:
        return []
    ws = sorted(words or [], key=lambda w: w["s"])
    granice = [-1e9] + [x for w in ws for x in (w["s"], w["e"])] + [1e9]
    out = []
    for k in range(len(ws) + 1):
        a, b = granice[2 * k], granice[2 * k + 1]
        if b - a < od:
            continue
        idx = [j for j, d in enumerate(drugi) if _u_rupi(d, a, b, rub)]
        # rubna riječ koju je whisper već zapisao (Parakeet je stavi malo pomaknutu u stanku: „sobi.” | „sobi”)
        if idx and k > 0 and tokeni(drugi[idx[0]].get("w", "")) == tokeni(ws[k - 1].get("w", "")):
            idx = idx[1:]
        if idx and k < len(ws) and tokeni(drugi[idx[-1]].get("w", "")) == tokeni(ws[k].get("w", "")):
            idx = idx[:-1]
        prave = [j for j in idx if _bez_poluglasa(tokeni(drugi[j].get("w", "")))]
        if len(prave) < barem:
            continue
        if p_barem == "zadano":
            p_barem = RUPA_P
        ps = [drugi[j]["p"] for j in prave if drugi[j].get("p") is not None]
        if p_barem is not None and ps and max(ps) < p_barem:
            if odbacene is not None:
                odbacene.append((max(a, 0.0), b, idx))
            continue
        out.append((max(a, 0.0), b, idx))
    return out


def popuni_rupe(words, drugi, **kw):
    """Whisperove riječi + Parakeetove riječi iz rupa_drugog (s "izvor": "parakeet", vremena skraćena da ne
    prelaze susjedne whisperove riječi) → (nove riječi po vremenu, zapis {"rupa", "rijeci", "popis"})."""
    odbacene = []
    rupe = rupe_drugog(words, drugi, odbacene=odbacene, **kw)
    nove = []
    for a, b, idx in rupe:
        for j in idx:
            d = drugi[j]
            s, e = max(d["s"], a), min(d["e"], b)
            if e - s < 0.02:
                continue
            nove.append({"w": d["w"], "s": round(s, 3), "e": round(e, 3), "p": d.get("p", 0.5), "izvor": "parakeet"})
    p_barem = kw.get("p_barem", "zadano")
    zapis = {"rupa": len(rupe), "rijeci": len(nove), "p_barem": RUPA_P if p_barem == "zadano" else p_barem,
             "popis": [{"od": round(a, 2), "do": round(b, 2), "tekst": _prikaz([drugi[j] for j in idx])}
                       for a, b, idx in rupe]}
    if odbacene:   # M22.3b: Parakeet nesiguran u stanci (glazba s radija) → ne ide u titl
        zapis["nesigurno"] = [{"od": round(a, 2), "do": round(b, 2), "tekst": _prikaz([drugi[j] for j in idx]),
                               "p": round(max(drugi[j].get("p") or 0 for j in idx), 2)} for a, b, idx in odbacene]
    return sorted(list(words) + nove, key=lambda w: (w["s"], w["e"])), zapis


# --- M21.3: whisperova petlja preko govora koji je drugi slušatelj čuo --------------------------------------------
# U buci auta (M20.3b, run 49920462302, isto_reel1) whisper je ponovni početak „Udarači srednjeg reda Sachin
# Tendulkar i Rahul Dravid” zapisao kao „Hvala i Hvala i Hvala i Saču te dukar i i Hvala i Hvala” — poznata
# izmišljotina („hvala” s YouTube titlova) u petlji. plan.py tu ne vidi ponovni početak pa pokušaj ostane u videu,
# a petlja ide u titl. Parakeet je na istom zvuku čuo „Toracje srednjeg reda, sacrum Kendulkar, i Rahulder Dravid.”
# Zato: riječ (≥ PETLJA_SLOVA slova, bez znamenke) koju whisper zapiše barem PETLJA_PUTA puta zaredom s razmakom
# od najviše PETLJA_RAZMAK riječi („Hvala i Hvala i Hvala”) — jezgra petlje, proširena na ista ponavljanja do
# PETLJA_PRODUZI riječi dalje — a drugi slušatelj na tom zvuku čuje tu riječ najviše jednom, čuje barem PETLJA_DRUGI
# drugih riječi i njegov tekst je posve drukčiji (sličnost < PETLJA_SLICNO) → whisperove riječi od prvog do zadnjeg
# ponavljanja zamijene se riječima drugog slušatelja ("izvor": "parakeet"). Pravo ponavljanje („Hvala, hvala,
# hvala”) čuju oba motora — ostaje; ponovljeni pokušaji („Naravno, ako znate … naravno ako znate”) imaju razmak
# dulji od 2 riječi i drugi ih čuje slično — ostaju.
PETLJA_SLOVA = 3
PETLJA_PUTA = 3
PETLJA_RAZMAK = 2
PETLJA_PRODUZI = 8
PETLJA_DRUGI = 3
PETLJA_SLICNO = 0.5
PETLJA_RUB = 0.15


def _jedan_token(w):
    t = tokeni(w.get("w", ""))
    return t[0] if len(t) == 1 else ""


def petlje(words, drugi, puta=PETLJA_PUTA, razmak=PETLJA_RAZMAK, produzi=PETLJA_PRODUZI, barem=PETLJA_DRUGI,
           slicno=PETLJA_SLICNO, rub=PETLJA_RUB):
    """Whisperove petlje koje drugi slušatelj ne čuje → [(i0, i1, token, [indeksi u drugi])]: riječi words[i0..i1]
    (od prvog do zadnjeg ponavljanja tokena) zamijene se riječima drugi[...] (sredina riječi unutar raspona)."""
    if not drugi or not words:
        return []
    tok = [_jedan_token(w) for w in words]
    out, i = [], 0
    while i < len(words):
        t = tok[i]
        if len(t) < PETLJA_SLOVA or any(c.isdigit() for c in t) or _POLUGLAS.match(t):
            i += 1
            continue
        poj = [i]
        while True:                    # jezgra: ponavljanja s razmakom ≤ `razmak` riječi
            z = poj[-1]
            nxt = [k for k in range(z + 1, min(len(words), z + razmak + 1)) if tok[k] == t]
            if not nxt:
                break
            poj.append(nxt[0])
        if len(poj) < puta:
            i += 1
            continue
        while True:                    # proširenje: ista riječ još do `produzi` riječi dalje
            z = poj[-1]
            nxt = [k for k in range(z + 1, min(len(words), z + produzi + 1)) if tok[k] == t]
            if not nxt:
                break
            poj.append(nxt[0])
        i0, i1 = poj[0], poj[-1]
        a, b = words[i0]["s"], words[i1]["e"]
        idx = [j for j, d in enumerate(drugi) if a - rub <= (d["s"] + d["e"]) / 2 <= b + rub]
        dt = [x for j in idx for x in _bez_poluglasa(tokeni(drugi[j].get("w", "")))]
        wt = [x for w in words[i0:i1 + 1] for x in _bez_poluglasa(tokeni(w.get("w", "")))]
        if dt.count(t) <= 1 and len([x for x in dt if x != t]) >= barem and \
                difflib.SequenceMatcher(None, wt, dt, autojunk=False).ratio() < slicno:
            out.append((i0, i1, t, idx))
            i = i1 + 1
        else:
            i += 1
    return out


def zamijeni_petlje(words, drugi, **kw):
    """→ (nove riječi, zapis {"petlji", "rijeci", "popis"}). Riječi drugog slušatelja dobiju "izvor": "parakeet" i
    vremena skraćena na raspon između susjednih whisperovih riječi."""
    ws = sorted(words or [], key=lambda w: (w["s"], w["e"]))
    nadjene = petlje(ws, drugi, **kw)
    if not nadjene:
        return ws, {"petlji": 0, "rijeci": 0, "popis": []}
    out, zadnji, popis, broj = [], 0, [], 0
    for i0, i1, t, idx in nadjene:
        out += ws[zadnji:i0]
        lo = ws[i0 - 1]["e"] if i0 > 0 else 0.0
        hi = ws[i1 + 1]["s"] if i1 + 1 < len(ws) else 1e9
        for j in idx:
            d = drugi[j]
            s, e = max(d["s"], lo), min(d["e"], hi)
            if e - s < 0.02:
                continue
            out.append({"w": d["w"], "s": round(s, 3), "e": round(e, 3), "p": d.get("p", 0.5), "izvor": "parakeet"})
            broj += 1
        popis.append({"od": round(ws[i0]["s"], 2), "do": round(ws[i1]["e"], 2), "petlja": t,
                      "whisper": _prikaz(ws[i0:i1 + 1]), "drugi": _prikaz([drugi[j] for j in idx])})
        zadnji = i1 + 1
    out += ws[zadnji:]
    return out, {"petlji": len(nadjene), "rijeci": broj, "popis": popis}


# --- M22.1: whisperova YouTube izmišljotina preko govora koji je drugi slušatelj čuo -------------------------------
# U buci auta (M21.4b, run 50357932608) whisper napiše frazu s YouTube titlova preko pravog govora: isto_reel1
# „kanal i kanal i Hvala što pratite igrali” (ponovni početak „… srednjeg reda Sachin Tendulkar i Rahul Dravid”),
# reel_reel2 „izmanjuju što pratite kanal.” („… smanjuje emisiju ugljika”). M10.8 (transcribe.popravi_izmisljotine)
# radi PRIJE drugog slušatelja: ponovno prepisivanje u buci ne da sigurne riječi, pa izraz izbaci (s njim i riječi
# ponovnog početka → promašen pokušaj) ili zadrži; fraze bez „hvala” ni ne vidi. Parakeet na istom zvuku čuje
# pravi govor i nijednu takvu frazu (u svim paketima „pratite” nikad).
# Zato: fraza (IZM_FRAZE, po tokenima, unutar IZM_PROZOR riječi) + susjedne riječi iz istog „rječnika izmišljotina”
# (IZM_RJECNIK: „kanal i kanal i Hvala …”, razmak ≤ IZM_RAZMAK s) = dio; drugi slušatelj na dijelu s po jednom
# susjednom whisperovom riječi čuje barem IZM_DRUGI riječi (bez poluglasa) i nijednu frazu → whisperov dio zamijene
# njegove riječi između susjednih whisperovih riječi ("izvor": "parakeet"; može ih biti i 0 — tada fraza samo
# nestane). Marko koji stvarno kaže „hvala što pratite” — čuju ga oba motora → ostaje.
IZM_FRAZE = ("hvala što pratite", "hvala što ste pratili", "hvala na gledanju", "hvala na pažnji", "pretplatite se",
             "titlov", "amara org", "što pratite", "pratite kanal", "što ste pratili")
IZM_RJECNIK = frozenset("hvala što pratite kanal kanala kanalu i se na vam ste pratili pretplatite gledanju "
                        "pažnji".split())
IZM_PROZOR = 6
IZM_RAZMAK = 1.0
IZM_DRUGI = 2
IZM_KRNJI = 2           # M22.2a: najviše toliko slova odsječenog početka riječi iz rječnika („H” Hvala)


def ima_frazu(toks, fraze=IZM_FRAZE):
    """Tokeni (tokeni()) sadrže frazu izmišljotine (početak riječi; „titlov” = „titlovi” …)."""
    t = " " + " ".join(toks) + " "
    return any(f" {f}" in t for f in fraze)


def _krnji_iz_rjecnika(tok, najvise=IZM_KRNJI):
    """M22.2a: odsječen početak riječi iz rječnika izmišljotina („H Hvala što” — run 50416277419, reel_reel2) pripada
    izmišljotini; bez njega je prozor drugog slušatelja završio prije njegove riječi („emisiju”) pa fraza ostala."""
    return 0 < len(tok) <= najvise and tok not in IZM_RJECNIK and any(r.startswith(tok) and r != tok
                                                                      for r in IZM_RJECNIK)


def izmisljotine(words, drugi, prozor=IZM_PROZOR, razmak=IZM_RAZMAK, barem=IZM_DRUGI):
    """Whisperove YouTube izmišljotine koje drugi slušatelj ne čuje → [(i0, i1, [indeksi u drugi])]: riječi
    words[i0..i1] zamijene se riječima drugi[...] (sredina riječi između susjednih whisperovih riječi)."""
    if not drugi or not words:
        return []
    tok = [tokeni(w.get("w", "")) for w in words]
    n, out, i = len(words), [], 0
    while i < n:
        kraj = None
        for j in range(i, min(n, i + prozor)):
            if ima_frazu([x for t in tok[i:j + 1] for x in t]):
                kraj = j
                break
        if kraj is None:
            i += 1
            continue
        i0 = max(k for k in range(i, kraj + 1) if ima_frazu([x for t in tok[k:kraj + 1] for x in t]))
        i1 = kraj
        rj = lambda k: bool(tok[k]) and all(x in IZM_RJECNIK or _krnji_iz_rjecnika(x) for x in tok[k])  # noqa: E731
        while i0 > 0 and rj(i0 - 1) and words[i0]["s"] - words[i0 - 1]["e"] <= razmak:
            i0 -= 1
        while i1 + 1 < n and rj(i1 + 1) and words[i1 + 1]["s"] - words[i1]["e"] <= razmak:
            i1 += 1
        lo = words[i0 - 1]["e"] if i0 > 0 else 0.0
        hi = words[i1 + 1]["s"] if i1 + 1 < n else 1e9
        a = words[i0 - 1]["s"] if i0 > 0 else words[i0]["s"] - 1.0
        b = words[i1 + 1]["e"] if i1 + 1 < n else words[i1]["e"] + 1.0
        oko = [d for d in drugi if a <= (d["s"] + d["e"]) / 2 <= b]
        dt = [x for d in oko for x in tokeni(d.get("w", ""))]
        if len(_bez_poluglasa(dt)) >= barem and not ima_frazu(dt):
            idx = [k for k, d in enumerate(drugi) if lo <= (d["s"] + d["e"]) / 2 <= hi]
            out.append((i0, i1, idx))
        i = i1 + 1
    return out


def zamijeni_izmisljotine(words, drugi, **kw):
    """→ (nove riječi, zapis {"izmisljotina", "rijeci", "popis"}). Riječi drugog slušatelja dobiju "izvor":
    "parakeet" i vremena skraćena na raspon između susjednih whisperovih riječi."""
    ws = sorted(words or [], key=lambda w: (w["s"], w["e"]))
    nadjene = izmisljotine(ws, drugi, **kw)
    if not nadjene:
        return ws, {"izmisljotina": 0, "rijeci": 0, "popis": []}
    out, zadnji, popis, broj = [], 0, [], 0
    for i0, i1, idx in nadjene:
        out += ws[zadnji:i0]
        lo = ws[i0 - 1]["e"] if i0 > 0 else 0.0
        hi = ws[i1 + 1]["s"] if i1 + 1 < len(ws) else 1e9
        nove = []
        for j in idx:
            d = drugi[j]
            s, e = max(d["s"], lo), min(d["e"], hi)
            if e - s >= 0.02:
                nove.append({"w": d["w"], "s": round(s, 3), "e": round(e, 3), "p": d.get("p", 0.5),
                             "izvor": "parakeet"})
        # ista riječ kao susjedna whisperova (vremena motora se razlikuju) → bez dvaput
        if nove and i0 > 0 and tokeni(nove[0]["w"]) == tokeni(ws[i0 - 1]["w"]):
            nove.pop(0)
        if nove and i1 + 1 < len(ws) and tokeni(nove[-1]["w"]) == tokeni(ws[i1 + 1]["w"]):
            nove.pop()
        out += nove
        broj += len(nove)
        popis.append({"od": round(ws[i0]["s"], 2), "do": round(ws[i1]["e"], 2), "whisper": _prikaz(ws[i0:i1 + 1]),
                      "drugi": _prikaz(nove)})
        zadnji = i1 + 1
    out += ws[zadnji:]
    return out, {"izmisljotina": len(nadjene), "rijeci": broj, "popis": popis}


# --- M24.2: drugi slušatelj na isječcima iz epizode (whisper samo na rasponima odabranih isječaka) ----------------
# Epizoda (≥ 5 min) ide Parakeetom bez drugog slušatelja (`treba` → „duga”): whisper na cijeloj epizodi je ~3×
# dulji. M24.1 (tests/slusatelj_isjecaka.py, bez Claudea): whisper na rasponu isječka ±1 s točno čuje 3,4–4,1
# riječi po isječku koje Parakeet ne čuje (Sabor u buci / tišini, FLEURS epizoda iz auta), ali sam nije bolji od
# Parakeeta (4,3–4,6 riječi samo Parakeet) → Parakeet ostaje u tekstu, whisper je samo oznaka
# `[whisper: „Parakeet” → „whisper”]` (isto poravnanje `neslaganja` kao reel, obrnute uloge).
# `isjecci.py <projekt> slusaj` sprema riječi u ISJECCI_DATOTEKA; plan.py i `slusaj` iz njih pišu oznake.
ISJECCI_DATOTEKA = "slusatelj_isjecaka.json"
ISJECCI_RUB = 1.0         # whisper sluša isječak ± toliko (riječ na rubu treba kontekst; M24.1)
ISJECCI_IME = "whisper"
# Sigurnost (M24.2, paketi M24.1): blok u kojem je Parakeet siguran u svaku svoju riječ (p ≥ 0,98) gotovo je uvijek
# Parakeetov točan tekst — od 66 blokova gdje je referenci bliži Parakeet 44 su takvi, od 47 gdje je bliži whisper
# samo 7 (FLEURS epizoda iz auta, Sabor u buci i u tišini). Takav blok nije oznaka: s njim bi Claude češće
# „ispravio” točnu riječ nego pogrešnu. Riječi bez sigurnosti (stariji transkripti) prolaze.
ISJECCI_PK_SIGURAN = 0.98


def isjecci_ukljuceni(okolina=None):
    """SHOFE_SLUSATELJ_ISJECAKA=0 isključi drugog slušatelja na isječcima (slusaj ne radi ništa, plan.py ne piše
    oznake iz već spremljenih riječi)."""
    v = (os.environ.get("SHOFE_SLUSATELJ_ISJECAKA", "") if okolina is None else okolina).strip().lower()
    return v not in ("0", "ne")


def raspon_isjecka(c, rub=ISJECCI_RUB, trajanje=None):
    """Isječak {od, do} → (a, b) koji whisper sluša (± rub, unutar snimke)."""
    a = max(0.0, float(c["od"]) - rub)
    b = float(c["do"]) + rub
    if trajanje:
        b = min(b, float(trajanje))
    return round(a, 3), round(b, 3)


def neslaganja_isjecka(words, zapis, od, do, pk_siguran=ISJECCI_PK_SIGURAN, sigurni=None):
    """Parakeetove riječi epizode (`words`) prema whisperovim (`zapis["words"]`, isti zvuk ± rub) u isječku
    [od, do] → [{"i": indeksi u words, "w": Parakeet, "d": whisper}]. Poravnava se cijeli raspon koji je whisper
    slušao (rub daje kontekst), a ostaje samo blok čija je prva Parakeetova riječ (po sredini) u [od, do].
    Ne bilježi se blok u kojem whisper piše YouTube izmišljotinu („Hvala što pratite”, M22.1) — bez svog drugog
    slušatelja whisper je tu ne zna sam ispraviti. Ni blok u kojem Parakeet ima sigurnost ≥ `pk_siguran` za svaku
    riječ (None = bez uvjeta); takvi idu u `sigurni` (lista), ako je zadana."""
    a, b = float(zapis.get("od", od)), float(zapis.get("do", do))
    wh = [w for w in zapis.get("words") or [] if a - 1e-6 <= (w["s"] + w["e"]) / 2 <= b + 1e-6]
    idx = [i for i, w in enumerate(words) if a - 1e-6 <= (w["s"] + w["e"]) / 2 <= b + 1e-6]
    if not wh or not idx:
        return []
    pk = [words[i] for i in idx]
    out = []
    for x in neslaganja(pk, wh):
        prvi = pk[x["i"][0]]
        if not (od - 1e-6 <= (prvi["s"] + prvi["e"]) / 2 <= do + 1e-6):
            continue
        if ima_frazu(tokeni(x["d"])) and not ima_frazu(tokeni(x["w"])):
            continue
        x = {**x, "i": [idx[k] for k in x["i"]]}
        ps = [words[i].get("p") for i in x["i"]]
        if pk_siguran is not None and ps and all(q is not None and q >= pk_siguran for q in ps):
            if sigurni is not None:
                sigurni.append(x)
            continue
        out.append(x)
    return out


def ucitaj_isjecke(proj):
    """ISJECCI_DATOTEKA projekta (dict) ili None."""
    import json
    from pathlib import Path
    p = Path(proj) / ISJECCI_DATOTEKA
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def neslaganja_svih_isjecaka(words, spremljeno, **kw):
    """Svi spremljeni isječci → popis blokova (bez dvostrukih kad se isječci preklapaju), svaki s "k" = id isječka."""
    out, vidjeno = [], set()
    for cid, z in sorted(((spremljeno or {}).get("isjecci") or {}).items(), key=lambda kv: kv[1].get("od", 0)):
        if z.get("greska") or not z.get("words"):
            continue
        for x in neslaganja_isjecka(words, z, z["isjecak"][0], z["isjecak"][1], **kw):
            kljuc = tuple(x["i"])
            if kljuc in vidjeno:
                continue
            vidjeno.add(kljuc)
            out.append({**x, "k": cid})
    return out


def po_vremenu(nes, words, odsjecci):
    """Blokovi → {redni broj odsječka: [blokovi]} po vremenu prve Parakeetove riječi (odsjecci = [(od, do)]; isto
    radi za skupine plan.py i za odsječke postojećeg edit.json, i kad je Claude već ispravio tekst)."""
    out = {}
    for x in nes:
        w = words[x["i"][0]]
        m = (w["s"] + w["e"]) / 2
        n = next((k for k, (a, b) in enumerate(odsjecci) if a - 0.05 <= m <= b + 0.05), None)
        if n is not None:
            out.setdefault(n, []).append(x)
    return out
