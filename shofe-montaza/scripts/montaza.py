"""Stilovi montaže (M5.8b2): ritam kamere neovisno o stilu titlova.

  python montaza.py popis                   svi stilovi montaže: ime, naziv, što radi
  edit.json: "montaza": "naglasak"           stil montaže za ovaj video (titlovi ostaju od "stil")

Stil titlova (styles/*.json) bira font, boju i položaj titlova; stil montaže bira što radi „kamera":
  * rez       — na rezovima se izmjenjuju široki i krupni kadar (skriva skok na rezu; stari `zoom`);
  * izmjena   — na početku rečenice široki/krupni kadar, kao da snimaju dvije kamere (i bez reza);
  * naglasak  — nagli zum na naglašenoj riječi (`naglasi`), drži do kraja rečenice, pa natrag;
  * recenica  — polagani zum prema licu kroz dugu rečenicu, nova rečenica opet široko;
  * hook      — prva riječ videa krene zumirano i padne na kadar;
  * rezanje / boja_slike — koliko daha ostaje oko riječi na rezu i boja slike (samo kad je montaža izričito
    izabrana u edit.json; inače vrijede od stila titlova).

Pravila (vidi ODLUKE.md): zum počinje na početku riječi ili rečenice, nikad usred riječi; krupni kadar 10–22 %;
između dva pokreta barem `razmak` s širokog kadra; pokret ne ide preko efekta kamere iz edit.json (efekt
pobjeđuje), ni preko prijelaza; zum ide prema licu (karta lica iz titlovi_lice), lice ostaje na mjestu.
Bez `montaza` u edit.json: stil titlova kaže (`montaza` u styles/*.json ili stari `zoom`: nema → mirno,
blago → blago, jako → jako), pa stari projekti izgledaju isto kao prije.
"""
import sys

from common import die

STILOVI = {
    "mirno": {"naziv": "Mirno", "opis": "Bez zumova: kadar stoji, rez je samo rez. Za ozbiljne teme i snimke koje "
                                         "već imaju pokret."},
    "blago": {"naziv": "Blago", "rez": {"zum": 1.08, "razmak": 1.6},
              "opis": "Na svakom drugom rezu blagi krupni kadar (×1,08); skriva skok na rezu, jedva se primijeti."},
    "jako": {"naziv": "Jako", "rez": {"zum": 1.16, "razmak": 0.7},
             "opis": "Na rezovima se brzo izmjenjuju široki i krupni kadar (×1,16). Za brze reelove."},
    "naglasak": {"naziv": "Naglasak", "naglasak": {"tip": "trzaj", "zum": 1.15, "razmak": 6.0},
                 "opis": "Nagli zum (×1,15) na naglašenoj riječi, drži do kraja rečenice, pa natrag na široki. "
                         "Rijetko (najviše svakih 6 s), pa svaki zum nešto znači."},
    "prica": {"naziv": "Priča", "recenica": {"tip": "guranje", "zum": 1.08, "min": 2.2, "razmak": 3.0},
              "rezanje": [0.08, 0.22], "boja_slike": "toplo",
              "opis": "Polagani zum prema licu kroz dugu rečenicu, nova rečenica opet široko; rezovi s dahom, "
                      "topla slika. Za priče, iskustva i podcast."},
    "dvije_kamere": {"naziv": "Dvije kamere", "izmjena": {"zum": 1.12, "min": 2.5},
                     "opis": "Na početku rečenice kadar se izmjenjuje široki/krupni (×1,12), kao da snimaju dvije "
                             "kamere. Za razgovor u kameru bez puno rezova."},
    "energija": {"naziv": "Energija", "rez": {"zum": 1.10, "razmak": 0.7},
                 "naglasak": {"tip": "trzaj", "zum": 1.22, "razmak": 4.0}, "hook": {"tip": "pad", "zum": 1.35},
                 "rezanje": [0.02, 0.06], "boja_slike": "zivo",
                 "opis": "Tijesni rezovi, izmjena kadra na rezovima, jaki zum na naglašenim riječima, prva riječ "
                         "padne iz krupnog. Za hookove i viralne reelove."},
}
REDOSLIJED = ["mirno", "blago", "jako", "naglasak", "prica", "dvije_kamere", "energija"]
ALIASI = {"nema": "mirno", "bez": "mirno", "staticno": "mirno", "statično": "mirno", "lagano": "blago",
          "brzo": "jako", "punch": "naglasak", "naglasci": "naglasak", "priča": "prica", "dokumentarno": "prica",
          "podcast": "prica", "dvije": "dvije_kamere", "dvije kamere": "dvije_kamere", "2kamere": "dvije_kamere",
          "dinamicno": "energija", "dinamično": "energija", "viralno": "energija"}
IZ_ZOOMA = {"nema": "mirno", "blago": "blago", "jako": "jako"}

KRAJ = (".", "!", "?", "…", ":")
PAUZA_RECENICE = 0.7     # s tišine između riječi = nova rečenica (i bez interpunkcije)
UNAPRIJED = 0.04         # zum krene malo prije riječi (vrh trzaja pada na prvi slog)
DRZI_MIN, DRZI_MAX = 1.0, 6.0
IZA = 0.15               # zum drži još malo iza zadnje riječi rečenice
HOOK_T = 0.6             # s pada na prvoj riječi


# vlastita montaža (stil iz uzorka): "montaza_vlastita" u styles/*.json — isti dijelovi kao gore, izmjereni brojevi;
# granice štite od krivo izmjerenog ili ručno upisanog broja
GRANICE = {"rez": {"zum": (1.03, 1.35), "razmak": (0.4, 8.0)},
           "izmjena": {"zum": (1.03, 1.35), "min": (0.8, 10.0)},
           "naglasak": {"zum": (1.04, 1.45), "razmak": (1.5, 20.0)},
           "recenica": {"zum": (1.02, 1.30), "min": (0.8, 8.0), "razmak": (1.0, 15.0)},
           "hook": {"zum": (1.05, 1.7)}}
TIPOVI = {"naglasak": ("trzaj",), "recenica": ("guranje",), "hook": ("pad",)}
VLASTITA = ("vlastita", "uzorak", "iz uzorka", "moja")


def ocisti_vlastitu(v):
    """Rječnik vlastite montaže → samo poznati dijelovi s brojevima unutar granica (ostalo se tiho izbaci)."""
    out = {}
    if not isinstance(v, dict):
        return out
    for dio, gr in GRANICE.items():
        x = v.get(dio)
        if not isinstance(x, dict):
            continue
        y = {}
        for k, (lo, hi) in gr.items():
            try:
                y[k] = round(max(lo, min(hi, float(x[k]))), 3)
            except (KeyError, TypeError, ValueError):
                y = None
                break
        if y is None:
            continue
        if dio in TIPOVI:
            y["tip"] = x.get("tip") if x.get("tip") in TIPOVI[dio] else TIPOVI[dio][0]
        if dio == "izmjena":
            y["na"] = "fraze" if x.get("na") == "fraze" else "recenice"
        out[dio] = y
    return out


def ime_od(x):
    k = str(x or "").strip().lower().replace("-", "_")
    k = ALIASI.get(k, k)
    return k if k in STILOVI else None


def odaberi(edit, st):
    """Ime stila montaže → (ime, izričito u edit.json?). edit.montaza > edit.zoom > stil.montaza > stil.zoom."""
    if edit.get("montaza"):
        if str(edit["montaza"]).strip().lower() in VLASTITA:
            if not st.get("montaza_vlastita"):
                die(f"stil '{st.get('naziv', edit.get('stil'))}' nema vlastitu montažu (napravi ga iz uzorka: "
                    "python uzorak.py reel.mp4 --ime moj_stil)")
            return (ime_od(st.get("montaza")) or "mirno"), "vlastita"
        ime = ime_od(edit["montaza"])
        if not ime:
            die(f"nepoznat stil montaže '{edit['montaza']}'. Dostupni: {', '.join(REDOSLIJED)}")
        return ime, True
    if edit.get("zoom") is not None:
        return IZ_ZOOMA.get(str(edit["zoom"]), "mirno"), False
    if st.get("montaza") and ime_od(st["montaza"]):
        return ime_od(st["montaza"]), False
    return IZ_ZOOMA.get(str(st.get("zoom", "nema")), "mirno"), False


def primijeni(st, edit):
    """U rječnik stila upiše `montaza` (ime); izričito izabrana montaža donosi i svoje rezanje i boju slike."""
    ime, izricito = odaberi(edit, st)
    if izricito == "vlastita" or (not izricito and edit.get("zoom") is None and st.get("montaza_vlastita")):
        v = ocisti_vlastitu(st.get("montaza_vlastita"))     # vlastita montaža stila (iz uzorka)
        st["montaza"] = ime
        if v:
            st["montaza_vlastita"] = v
        else:
            st.pop("montaza_vlastita", None)
        return st
    st.pop("montaza_vlastita", None)          # druga montaža izabrana: brojevi uzorka ne vrijede
    st["montaza"] = ime
    m = STILOVI[ime]
    if izricito:
        if m.get("rezanje"):
            st["rezanje"] = list(m["rezanje"])
        if m.get("boja_slike") and edit.get("boja_slike") is None:
            st["boja_slike"] = m["boja_slike"]
    return st


def stil(st):
    """Pravila montaže stila: jedan od 7 ili vlastita (izmjerena iz uzorka, `montaza_vlastita`)."""
    osnova = STILOVI.get(st.get("montaza") or IZ_ZOOMA.get(str(st.get("zoom", "nema")), "mirno"), STILOVI["mirno"])
    v = st.get("montaza_vlastita")
    if not v:
        return osnova
    m = {"naziv": f"Vlastita (iz uzorka, najbliže {osnova['naziv']})", "opis": "Izmjereno iz uzorka.", "vlastita": True}
    m.update(ocisti_vlastitu(v))
    return m


def ima_pokrete(st):
    m = stil(st)
    return any(m.get(k) for k in ("naglasak", "recenica", "hook"))


def popis():
    return [f"{k:13s} {STILOVI[k]['naziv']:13s} {STILOVI[k]['opis']}" for k in REDOSLIJED]


# ---------------------------------------------------------------- rečenice
def recenice(ws, pauza=PAUZA_RECENICE):
    """Riječi gotovog videa → [(i0, i1, s, e)] rečenica (kraj: . ! ? … : ili tišina dulja od `pauza`)."""
    out, i0 = [], 0
    for i, w in enumerate(ws):
        kraj = i + 1 >= len(ws) or str(w["t"]).rstrip("\"'»“”)").endswith(KRAJ) or ws[i + 1]["s"] - w["e"] > pauza
        if kraj:
            out.append((i0, i, ws[i0]["s"], w["e"]))
            i0 = i + 1
    return out


def fraze(ws, pauza=0.3):
    """Početci fraza (iza zareza/crtice ili kratke stanke), bez prve riječi videa."""
    out = []
    for i in range(1, len(ws)):
        pr = str(ws[i - 1]["t"]).rstrip("\"'»“”)")
        if pr.endswith((",", ";", "–", "-") + KRAJ) or ws[i]["s"] - ws[i - 1]["e"] > pauza:
            out.append(ws[i]["s"])
    return out


# ---------------------------------------------------------------- statični krupni kadar (zoom_chain)
def rasponi(cuts, ws, st, fps):
    """Krupni kadar stila → (faktor, [[s, e]] u vremenu gotovog videa) ili (None, [])."""
    m = stil(st)
    if m.get("rez"):
        factor, min_gap = m["rez"]["zum"], m["rez"]["razmak"]
        on, last, res = False, 0.0, []
        for n, c in enumerate(cuts):
            if n > 0 and c["o"] - last >= min_gap:
                on, last = not on, c["o"]
            if on:
                s, e = c["o"], c["o"] + (c["b"] - c["a"])
                if res and abs(res[-1][1] - s) < 1e-6:
                    res[-1][1] = e
                else:
                    res.append([s, e])
        return factor, res
    if m.get("izmjena") and ws:
        factor, min_hold = m["izmjena"]["zum"], m["izmjena"]["min"]
        total = cuts[-1]["o"] + cuts[-1]["b"] - cuts[-1]["a"]
        tocke, last = [], 0.0
        pocetci = [s for _, _, s, _ in recenice(ws)[1:]]
        if m["izmjena"].get("na") == "fraze":      # brži ritam (iz uzorka): i na početku fraze
            pocetci = sorted(set(pocetci) | set(fraze(ws)))
        for s in pocetci:
            t = round(max(0.0, s - UNAPRIJED) * fps) / fps
            if t - last >= min_hold and total - t >= min_hold * 0.6:
                tocke.append(t)
                last = t
        res = [[a, b] for a, b in zip(tocke[0::2], tocke[1::2] + [total])]
        return factor, [r for r in res if r[1] - r[0] >= 2.0 / fps]
    return None, []


# ---------------------------------------------------------------- pokreti kamere (perspective zoom, efekti.py)
def _preklop(a, b, spans):
    return any(a < e and s < b for s, e in spans)


def _pocetak_fraze(ws, i0, hit):
    """Prva riječ fraze u kojoj je riječ `hit` (iza zadnjeg zareza/crtice prije nje, inače početak rečenice)."""
    for i in range(hit - 1, i0 - 1, -1):
        if str(ws[i]["t"]).rstrip("\"'»“”)").endswith((",", ";", "–", "-")):
            return i + 1
    return i0


def pokreti(ws, st, fps, total, zauzeto=(), krupno=(), lice=None, faktor=None):
    """Automatski pokreti kamere stila → [{id, tip, s, e, p, auto}] u vremenu gotovog videa (kao efekti.plan).

    zauzeto = dijelovi gdje pokreta ne smije biti (efekti kamere iz edit.json, prijelazi);
    krupno = statični krupni kadar stila (faktor): trzaj u njemu krene od tog zuma, ostali pokreti ne počinju u njemu;
    lice(t) = {"x", "y"} (0–1) lica u trenutku t gotovog videa ili None (zum prema gornjoj trećini)."""
    m = stil(st)
    if not ws or not any(m.get(k) for k in ("naglasak", "recenica", "hook")):
        return []
    rec = recenice(ws)
    kand = []     # (s, e, tip, zum, razmak)
    h = m.get("hook")
    if h and ws[0]["s"] < 1.0:
        kand.append((max(0.0, ws[0]["s"] - UNAPRIJED), ws[0]["s"] + HOOK_T, h["tip"], h["zum"], 0.0))
    n = m.get("naglasak")
    if n:
        ima_hl = any(w.get("hl") for w in ws)
        for k, (i0, i1, s, e) in enumerate(rec):
            kraj = min(e + IZA, rec[k + 1][2] - 0.05) if k + 1 < len(rec) else min(e + IZA, total)
            if ima_hl:
                hit = next((i for i in range(i0, i1 + 1) if ws[i].get("hl")), None)
                if hit is None:
                    continue
                # zum na riječi; kad je riječ pri kraju rečenice, zum krene na početku njene fraze
                if e + IZA - ws[hit]["s"] < DRZI_MIN:
                    hit = _pocetak_fraze(ws, i0, hit)
                    if e + IZA - ws[hit]["s"] < DRZI_MIN:
                        hit = i0
                a = ws[hit]["s"] - UNAPRIJED
            else:     # bez naglasaka: zum na početku rečenice od barem 1,5 s
                if e - s < 1.5:
                    continue
                a = s - UNAPRIJED
            kraj = max(kraj, min(a + DRZI_MIN, total))
            kand.append((max(0.0, a), min(kraj, a + DRZI_MAX), n["tip"], n["zum"], n["razmak"]))
    r = m.get("recenica")
    if r:
        for k, (i0, i1, s, e) in enumerate(rec):
            if e - s < r["min"]:
                continue
            kraj = min(e + IZA, rec[k + 1][2] - 0.05) if k + 1 < len(rec) else min(e + IZA, total)
            kand.append((max(0.0, s - UNAPRIJED), min(kraj, s + 12.0), r["tip"], r["zum"], r["razmak"]))
    kand.sort(key=lambda x: x[0])
    out, zadnji_s, zadnji_e = [], -1e9, -1e9
    for a, b, tip, zum, razmak in kand:
        a, b = round(a * fps) / fps, min(round(b * fps) / fps, total)
        if b - a < max(0.3, 2.0 / fps):
            continue
        if out and (a - zadnji_s < razmak or a < zadnji_e + (razmak if tip == "guranje" else 1.0)):
            continue
        u_krupnom = any(s <= a + 0.5 / fps < e for s, e in krupno)
        if _preklop(a, b, zauzeto) or (u_krupnom and (tip != "trzaj" or not faktor)):
            continue
        p = {"zum": zum, "zvuk": "ne"}
        if u_krupnom:          # iz krupnog kadra stila ravno u jači zum (ne prvo natrag na široki)
            p["od"] = faktor
        lf = lice(a + 0.05) if lice else None
        if lf:
            p["lice"] = lf
        out.append({"id": f"M{len(out) + 1}", "tip": tip, "s": a, "e": b, "p": p, "auto": True})
        zadnji_s, zadnji_e = a, b
    return out


def _broj(n, oblici):
    """Hrvatska množina: 1 nagli zum, 2 nagla zuma, 5 naglih zumova."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {oblici[0]}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {oblici[1]}"
    return f"{n} {oblici[2]}"


OBLICI = {"krupno": ("krupni kadar", "krupna kadra", "krupnih kadrova"),
          "trzaj": ("nagli zum", "nagla zuma", "naglih zumova"),
          "guranje": ("polagani zum", "polagana zuma", "polaganih zumova")}


def opis(st, zr, mx):
    """Jedan redak za ispis rendera."""
    ime = st.get("montaza") or "mirno"
    m = stil(st) if st.get("montaza_vlastita") else STILOVI.get(ime, STILOVI["mirno"])
    if m.get("vlastita"):
        ime = "vlastita"
    dij = [_broj(len(zr), OBLICI["krupno"])] if zr else []
    for tip in ("trzaj", "guranje"):
        k = sum(1 for x in mx if x["tip"] == tip)
        if k:
            dij.append(_broj(k, OBLICI[tip]))
    if any(x["tip"] == "pad" for x in mx):
        dij.append("prva riječ pada iz krupnog")
    return f"Montaža: {m['naziv']} ({ime})" + (f" — {', '.join(dij)}" if dij else "") + \
        "; drugi stil: \"montaza\" u edit.json (python montaza.py popis)"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["popis"], []):
        print("\n".join(popis()))
        return
    die("upotreba: python montaza.py popis")


if __name__ == "__main__":
    main()
