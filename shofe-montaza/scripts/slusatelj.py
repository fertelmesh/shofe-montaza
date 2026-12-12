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


def iz_transkripta(tr):
    """transcript.json (dict) → riječi drugog motora ili None."""
    d = (tr or {}).get("drugi") or {}
    return d.get("words") or None


# --- odluka u transcribe.py -----------------------------------------------------------------------------------

def postavka(okolina=None):
    """SHOFE_DRUGI_SLUSATELJ: "0" = nikad, "1" = uvijek (i skine model), inače "auto" = kad je model na disku."""
    v = (os.environ.get("SHOFE_DRUGI_SLUSATELJ", "") if okolina is None else okolina).strip().lower()
    return {"0": "ne", "ne": "ne", "1": "da", "da": "da"}.get(v, "auto")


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
