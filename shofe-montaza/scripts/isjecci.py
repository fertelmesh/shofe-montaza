"""Isječci za mreže: kandidati od 20–60 s iz dulje snimke → isjecci.json (ocjena + razlog za svaki).

  python isjecci.py shofe_projekt                     prvi put: predloži kandidate; poslije: provjeri
  python isjecci.py shofe_projekt predlozi [--broj 10] [--min 20] [--max 60] [--ponovo]
  python isjecci.py shofe_projekt provjeri            provjeri Claudeove ocjene, poredaj, isjecci.txt
  python isjecci.py shofe_projekt popis               ispiši popis (bez provjere)
  python isjecci.py shofe_projekt novi [--broj 5]     još kandidata, bez preklapanja s postojećima
  python isjecci.py shofe_projekt dodaj --od "citat" [--do "citat"] [--umjesto K3]
  python isjecci.py shofe_projekt pjesma P1 [--od 12:40 --do 13:25] [--umjesto K3]
                                                      isječak iz pjesme: najbolji refren 30–60 s (refren.py)
  python isjecci.py shofe_projekt odobri K1,K3        Marko je odabrao
  python isjecci.py shofe_projekt odbaci K2 [--razlog "…"]
  python isjecci.py shofe_projekt render [K1,K3] [--brzo] [--stil podcast] [--kadar 1,10] [--format 16:9] [--ponovo]
                                                      odobreni (ili navedeni) → isjecci/K1_naslov.mp4; isječak
                                                      koji je već gotov i nepromijenjen se preskače (--ponovo: svi)
  python isjecci.py shofe_projekt slusaj [K1,K3] [--ponovo] [--model large-v3-turbo]
                                                      M24.2: whisper sluša samo odobrene (ili navedene) isječke
                                                      epizode → slusatelj_isjecaka.json; oznake [whisper: …] za
                                                      korak 7 (Parakeet ostaje u tekstu; SHOFE_SLUSATELJ_ISJECAKA=0)

Postupak (isti duh kao Spotifyjevi pregledi epizoda i PodReels, vidi ODLUKE.md):
  1. rečenice → misli (skrati.build_thoughts): pitanje ostaje s odgovorom, rečenica s „A/Ali/To…"
     ne smije biti prva u isječku (treba joj ono prije);
  2. svaki niz cijelih misli koji traje 20–60 s (procjena trajanja kad se izrežu pauze) je kandidat;
  3. heuristička ocjena 0–10: jak početak (pitanje, broj, obraćanje gledatelju, jake riječi, pauza
     prije), zaokruženost (kraj rečenice, misao se ne nastavlja, pauza poslije, jedna tema),
     sadržaj (Claudeovi najjači trenuci iz analiza.json, gustoća sadržajnih riječi), energija
     (glasnoća, tempo, malo tišine); trajanje 25–45 s je idealno;
  4. odabir bez preklapanja (najbolji prvi), zadano 10 kandidata;
  5. Claude pročita svaki kandidat i upiše "ocjena" (1–10), "razlog" (jedna rečenica), po želji
     "naslov" i "hook"; može dodati svoje kandidate (dodaj) ili pomaknuti granice (od/do).
  6. provjeri: konačni poredak po Claudeovoj ocjeni (heuristika samo kod jednakih ocjena).
  7. manje od 5 s ocjenom ≥ 7 dok Claude bira: provjeri traži da jednom sam pokrene `novi` i ocijeni
     nove prije nego javi popis (M12.1c; exit 1), osim kad snimka nema više mjesta.
Pjesme (nastupi.json): isječak govora ne ide preko pjesme, a iz svake pjesme Shofe predloži jedan isječak
(vrsta „pjesma"): najbolji refren 30–60 s, na udarcu, do kraja refrena ili pjesme; bez titlova.
"""
import argparse
import datetime as _dt
import math
import re
import sys
import textwrap
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

import sadrzaj
import serija
import skrati as sk
import smijeh
from common import die, load_json, save_json, version
from govornici import load_words, speaker_names
from sadrzaj import SENT_END, fold, kraj_recenice

MIN_S, MAX_S = 20.0, 60.0
PJESMA_S = (30.0, 60.0)  # isječak iz pjesme (refren.py)
DOBRIH = 5   # SPEC modul 7: od 10 prijedloga barem 5 za objavu → manje od toga = Claude jednom traži nove
IDEAL = (25.0, 45.0)
PAUZA_REZ = 0.35        # pauza dulja od ovoga se u isječku skrati na ovoliko (procjena trajanja)
PAUZA_GRANICA = 1.0     # pauza prije/poslije koja znači prirodan početak/kraj
PREKLAPANJE = 0.15      # najviše toliki dio kraćeg isječka smije se preklapati s drugim
DATOTEKA = "isjecci.json"
STATUSI = ("prijedlog", "odobren", "odbacen")

# jake riječi za početak (bez kvačica, kao fold())
HOOK = {
    "nikad", "nikada", "uvijek", "najveca", "najveci", "najvece", "najvaznije", "najvazniji", "najbolji",
    "najbolje", "najgori", "najgore", "greska", "greske", "gresku", "tajna", "tajnu", "istina", "problem",
    "problema", "savjet", "savjeta", "trik", "trikova", "zasto", "nemojte", "morate", "trebate", "zapamtite",
    "pazite", "zamislite", "nitko", "besplatno", "eura", "kuna", "posto", "prvi", "jedini", "jedina",
    "nevjerojatno", "sok", "nikome", "ludo", "opasno", "stedi", "ustedjeti", "ustedite", "stvari", "razloga",
    "nacina", "koraka", "lekcija", "shvatio", "shvatila", "zaboraviti",
}
OBRACANJE = {"vi", "vam", "vas", "vama", "znate", "jeste", "jesi", "znas", "morate", "trebate", "nemojte",
             "zamislite", "pazite", "zapamtite", "pogledajte", "probajte", "pitajte", "recite", "vidite"}
BROJEVI = {"jedan", "jedna", "dva", "dvije", "tri", "cetiri", "pet", "sest", "sedam", "osam", "devet", "deset",
           "dvadeset", "trideset", "cetrdeset", "pedeset", "sto", "tristo", "petsto", "tisucu", "tisuce",
           "milijun", "pola", "osamdeset", "sezdeset", "sedamdeset", "devedeset", "dvjesto"}
UPITNE = {"zasto", "kako", "koliko", "sto", "tko", "gdje", "kada", "koji", "koja", "koje", "je", "jeste", "znate"}
CAVRLJANJE = {"bok", "pozdrav", "snima", "snimamo", "dobrodosli", "cujes", "cujete", "mikrofon", "kamera"}
ZAMJENICE = {"on", "ona", "oni", "one", "ono", "to", "taj", "ta", "tu", "tamo", "njega", "njoj", "njih", "tog",
             "toga", "tome", "ovo", "ovaj", "ova", "onaj", "onda"}
POSTAPALICE = re.compile(r"^(e+|e+m+|m+|mhm|hm+|a+m+|ovaj+|ono+|znaci|eto|mislim|znas|kao)$")
# M12.1b: rečenica koja je samo pozdrav ili obraćanje („Hvala lijepa.", „Bok ljudi.", „Poštovana gospođo
# predsjedavajuća.", „Grazie, onorevole presidente.") — isječak počinje tek iza nje
POZDRAV = {"hvala", "lijepa", "lijepo", "puno", "velika", "bok", "pozdrav", "pozdravljam", "pozdravljamo", "dobar",
           "dobro", "dan", "vecer", "jutro", "ekipa", "ljudi", "dragi", "drage", "draga", "postovani", "postovana",
           "postovane", "uvazeni", "uvazena", "cijenjeni", "gospodo", "gospodine", "gospodjo", "gospodo",
           "predsjedavajuca", "predsjedavajuci", "predsjednice", "predsjednice", "predsjednicke", "povjerenice",
           "povjereniche", "povjereniche", "kolege", "kolegice", "dobrodosli", "evo", "eto", "svima", "vam", "i", "svi",
           "grazie", "onorevole", "presidente", "thank", "you", "thanks", "mr", "mrs", "madam", "president", "merci",
           "danke", "dame", "gospodo", "zastupnici", "zastupnice", "ministre", "ministrice",
           # M18.2a: Sabor („Zahvaljujem gospodine potpredsjedniče.", „Poštovani kolega Hrg.")
           "zahvaljujem", "zahvaljujemo", "zahvaljam", "potpredsjednice", "kolega", "kolegu",
           "kolegama", "kolegicu", "tajnice"}
# M18.2a: rečenica koja POČINJE zahvalom ili pozdravom i kratka je („Pozdravljam kolegu Turkalja, državnog
# tajnika.", „Zahvaljujem se kolegi na pitanju.") je pozdrav i kad su ostale riječi imena i službe
ZAHVALA_POCETAK = {"pozdravljam", "pozdravljamo", "zahvaljujem", "zahvaljujemo", "zahvaljam", "hvala"}
ZAHVALA_NAJVISE = 8
# … osim kad govori o nečemu: „Hvala vam na pitanju o cijeni klime." (≥ 2 riječi iza „na/za" = sadržaj)
ZAHVALA_SADRZAJ = {"o", "oko", "jer", "sto", "da", "kako", "zato", "ali", "a"}
ODJAVA = {"hvala", "vidimo", "bok", "pozdrav", "pozdravljamo", "slusamo", "cujemo", "doslusanja", "zahvaljujem",
          "zahvaljujemo"}
GRANICA_UNUTRA = 1.5    # pauza unutar isječka dulja od ovoga = vjerojatno dvije odvojene cjeline
NASTAVAK_PAUZA = 1.2    # rečenica s veznikom iza dulje pauze (ili drugog govornika) ne nastavlja misao
# M23.4b1: isječak preko dva govora — kraj govora jednog čovjeka i početak govora drugoga (replike u Saboru, dva
# duga monologa u podcastu) nije jedna misao ni kad je tema ista; slijepi sudac M23.2 takve daje < 5, a Claude 7
# jer u tekstu ne vidi da govori drugi. Pitanje → odgovor jest jedna cjelina. Radi samo uz govornici.py.
GOVOR_S = 12.0          # neprekinut govor jednog govornika barem ovoliko = govor (kraće = replika u razgovoru)
GOVOR_DIO_S = 4.0       # isječak ima barem ovoliko od svakog od dva govora
UPADICA_RIJECI = 3      # upad drugoga od ≤ 3 riječi i < 1,5 s („Da.", „Aha.") ne prekida govor
UPADICA_S = 1.5
GOVOR_KAZNA = 0.4       # od zaokruženosti (0–1) → −1 bod ukupno
# M23.4b3c: Claudeova tema (analiza.json, korak 1) je tvrda granica isječka — prijedlozi ne idu preko nje dok ima
# mjesta unutar tema (prije samo −0,25 od zaokruženosti, pa je u buci prošao isječak sa 6 s tuđeg govora).
TEMA_DIO_S = 3.0        # od svake od dvije teme u isječku barem ovoliko govora = isječak prelazi u drugu temu
TEMA_PRIVUCI_S = 3.0    # granica teme se privuče na najbliži početak rečenice unutar ovoliko sekundi
TEMA_RUPA_S = 6.0       # razmak između dviju tema dulji od ovoga = dvije granice (kraj jedne, početak druge)
TEMA_KAZNA = 0.4        # od zaokruženosti → −1 bod (isto kao preko dva govora)

UPUTE = ("Za svaki isječak upiši \"ocjena\" (1–10: 9–10 objavio bih odmah, 7–8 dobar, 5–6 osrednji, ≤4 ne) i "
         "\"razlog\" (jedna rečenica: zašto radi ili ne radi samostalno na mrežama), po želji \"naslov\" "
         "(3–6 riječi) i \"hook\" (3–7 riječi za prve sekunde). Ocjenjuj: drži li prva rečenica pažnju, je li "
         "razumljivo bez ostatka epizode, ima li poantu/emociju/korisnu informaciju, završava li zaokruženo. "
         "Granice mijenjaj s 'dodaj --od … --do … --umjesto K'. Zatim: isjecci.py provjeri.")


# ---------------------------------------------------------------- pomoćno
def fmt(t):
    t = max(float(t), 0.0)
    h, r = divmod(int(round(t)), 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def isjecaka(n):
    """Hrvatska množina: 1 isječak, 2–4 isječka, 5+ isječaka (11–14 isječaka)."""
    if n % 10 == 1 and n % 100 != 11:
        return "isječak"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "isječka"
    return "isječaka"


def _clamp(x, lo=0.0, hi=1.0):
    return min(max(x, lo), hi)


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def _toks(words, a, b):
    return [t for t in (fold(words[i]["w"]) for i in range(a, b + 1)) if t]


def _first_sentence(words, a, b):
    j = a
    while j < b and not kraj_recenice(words, j):
        j += 1
    return a, j


def _last_sentence(words, a, b):
    j = b
    while j > a and not kraj_recenice(words, j - 1):
        j -= 1
    return j, b


def _text(words, a, b):
    return " ".join(words[i]["w"] for i in range(a, b + 1)).strip()


def granice_tema(words, teme):
    """Claudeove teme (analiza.json „teme": [{od, do, naslov}]) → [(k, naslov prije, naslov poslije)]: riječ k
    počinje novu temu. Granica je sredina između kraja jedne i početka sljedeće teme (rupa > TEMA_RUPA_S → kraj i
    početak zasebno), privučena na najbliži početak rečenice unutar TEMA_PRIVUCI_S (Claude teme piše iz
    transkripta, pa granica smije biti malo pomaknuta; u buci su granice rečenica nesigurne, M23.4b3a)."""
    tt = []
    for t in teme or []:
        try:
            tt.append((float(t["od"]), float(t["do"]), str(t.get("naslov") or "")))
        except (KeyError, TypeError, ValueError):
            continue
    tt = sorted(x for x in tt if x[1] > x[0])
    if len(tt) < 2 or len(words) < 2:
        return []
    vremena = []
    for (o0, d0, n0), (o1, d1, n1) in zip(tt, tt[1:]):
        if o1 - d0 > TEMA_RUPA_S:
            vremena += [(d0, n0, ""), (o1, "", n1)]
        else:
            vremena.append(((d0 + o1) / 2, n0, n1))
    sredine = np.array([(w["s"] + w["e"]) / 2 for w in words])
    pocetci = [i for i in range(1, len(words)) if kraj_recenice(words, i - 1)]
    out = {}
    for T, n0, n1 in vremena:
        k = int(np.searchsorted(sredine, T))
        if k <= 0 or k >= len(words):
            continue
        blizu = [i for i in pocetci if abs((words[i - 1]["e"] + words[i]["s"]) / 2 - T) <= TEMA_PRIVUCI_S]
        if blizu:
            k = min(blizu, key=lambda i: abs((words[i - 1]["e"] + words[i]["s"]) / 2 - T))
        out.setdefault(k, (k, n0, n1))
    return [out[k] for k in sorted(out)]


class Snimka:
    """Riječi snimke s pomoćnim nizovima za brzu procjenu trajanja isječka."""

    def __init__(self, words, analiza=None, imena=None):
        self.words = words
        self.an = analiza or {}
        self.imena = imena or {}
        s = np.array([w["s"] for w in words], float)
        e = np.array([w["e"] for w in words], float)
        dur = np.maximum(e - s, 0.0)
        # M16.3c: smijeh iz zvuka (analiza.json) ostaje iza riječi koju prati — u montaži nije pauza
        self.smijesi = smijeh.iz_edita({"smijeh": smijeh.za_edit(self.an.get("zvukovi"))})
        self.rep = np.zeros(len(words))   # s smijeha iza riječi i (do sljedeće riječi)
        for i in range(len(words)) if self.smijesi else ():
            nxt = s[i + 1] if i + 1 < len(words) else None
            self.rep[i] = max(0.0, smijeh.rep_iza(e[i], self.smijesi, nxt) - e[i])
        gap = np.zeros(len(words))
        if len(words) > 1:
            gap[:-1] = np.maximum(np.clip(s[1:] - e[:-1], 0.0, PAUZA_REZ),
                                  np.minimum(self.rep[:-1], np.maximum(s[1:] - e[:-1], 0.0)))
        self.cd = np.concatenate([[0.0], np.cumsum(dur)])
        self.cg = np.concatenate([[0.0], np.cumsum(gap)])
        self.misli, self.lanci = sk.build_thoughts(words, list(range(len(words))), 0.0) if words else ([], [])
        segs = self.an.get("odsjecci") or []
        dbs = [x["glasnoca_db"] for x in segs if isinstance(x.get("glasnoca_db"), (int, float))]
        self.med_db = float(np.median(dbs)) if dbs else None
        self.trajanje = float(self.an.get("trajanje") or (words[-1]["e"] if words else 0.0))
        self.idf = self._idf()
        self.pjesme = []  # [(od, do)] nastupi bendova: isječak govora ne ide preko pjesme (nastupi.py)
        self.govori = govori_snimke(words)   # M23.4b1: [{g, a, b, s, e}] po govornicima (prazno bez govornici.py)
        self.gi = np.zeros(len(words), int)  # riječ → redni broj govora
        for k, t in enumerate(self.govori):
            self.gi[t["a"]:t["b"] + 1] = k
        self.granice_tema = granice_tema(words, self.an.get("teme"))  # M23.4b3c: [(k, tema prije, tema poslije)]

    def preko_teme(self, a, b):
        """Isječak [a, b] prelazi iz jedne Claudeove teme u drugu (od svake ≥ TEMA_DIO_S govora) → (k, tema
        prije, tema poslije) prve takve granice ili None."""
        for g in self.granice_tema:
            k = g[0]
            if a < k <= b and min(self.cd[k] - self.cd[a], self.cd[b + 1] - self.cd[k]) >= TEMA_DIO_S:
                return g
        return None

    def preko_govora(self, a, b):
        """Isječak [a, b] ide s govora jednog govornika na govor drugoga (oba ≥ GOVOR_S, u isječku od svakog ≥
        GOVOR_DIO_S, prvi ne završava pitanjem) → (govor, govor) ili None."""
        if not self.govori:
            return None
        w = self.words
        od, do = w[a]["s"], w[b]["e"]
        for k in range(int(self.gi[a]), int(self.gi[b])):
            t1, t2 = self.govori[k], self.govori[k + 1]
            if t1["e"] - t1["s"] < GOVOR_S or t2["e"] - t2["s"] < GOVOR_S:
                continue
            if _overlap(od, do, t1["s"], t1["e"]) < GOVOR_DIO_S or _overlap(od, do, t2["s"], t2["e"]) < GOVOR_DIO_S:
                continue
            if w[t1["b"]]["w"].rstrip("\"'”“»)").endswith("?"):
                continue   # pitanje → odgovor
            return t1, t2
        return None

    def ime(self, g):
        return self.imena.get(g, g)

    def tekst_po_glasovima(self, a, b):
        """Tekst isječka s oznakom govornika na svakoj promjeni govora („[G1] … [G2] …") ili "" ako govori jedan."""
        if not self.govori or self.gi[a] == self.gi[b]:
            return ""
        dijelovi = []
        for k in range(int(self.gi[a]), int(self.gi[b]) + 1):
            t = self.govori[k]
            dijelovi.append(f"[{self.ime(t['g'])}] {_text(self.words, max(a, t['a']), min(b, t['b']))}")
        return " ".join(dijelovi)

    def _idf(self):
        docs = [set(sk._terms(m.tekst)) for m in self.misli]
        n = max(len(docs), 1)
        df = {}
        for d in docs:
            for t in d:
                df[t] = df.get(t, 0) + 1
        return {t: math.log((n + 1) / (c + 0.5)) for t, c in df.items()}

    def est(self, a, b):
        """Procjena trajanja isječka od riječi a do b kad se pauze skrate (kao u montaži)."""
        return float(self.cd[b + 1] - self.cd[a] + self.cg[b] - self.cg[a]) + 0.3 + max(0.0, self.rep[b] - 0.12)

    def smijeh_iza(self, b):
        """Sekunde smijeha koje u isječku ostaju iza zadnje riječi b (0 = ne završava smijehom)."""
        return float(self.rep[b]) if 0 <= b < len(self.rep) else 0.0

    def smijeh_poslije(self, b, najvise=8.0):
        """Smijeh koji počne nakon što isječak već završi (iza sljedeće rečenice, ≤ najvise s iza kraja) —
        poanta koju gledatelj ne dobije. → (od, do) ili None."""
        if b + 1 >= len(self.words):
            return None
        kraj, dalje = self.words[b]["e"], self.words[b + 1]["s"]
        for od, do in self.smijesi:
            if kraj + smijeh.REP_POCETAK < od <= kraj + najvise and od > dalje:
                return od, do
        return None

    def smijeh_unutra(self, a, b):
        """Broj smijeha iza riječi unutar isječka (bez onog na kraju)."""
        return int(np.sum(self.rep[a:b] >= 0.5))

    def nastavlja(self, i):
        """True ako rečenica koja počinje riječju i nastavlja prethodnu (veznik/zamjenica, isti govornik,
        kratka pauza) — isječak ne smije početi njome niti završiti tik prije nje."""
        if i <= 0 or i >= len(self.words):
            return False
        w = self.words
        if self.pause_before(i) >= NASTAVAK_PAUZA or w[i].get("g") != w[i - 1].get("g"):
            return False
        if not kraj_recenice(w, i - 1):
            return True  # rečenica još nije završila
        return fold(w[i]["w"]) in sk.VEZNICI

    def pause_before(self, a):
        return self.words[a]["s"] - self.words[a - 1]["e"] if a > 0 else 99.0

    def pause_after(self, b):
        return self.words[b + 1]["s"] - self.words[b]["e"] if b + 1 < len(self.words) else 99.0


def govori_snimke(words):
    """Govori po govornicima (riječ "g" iz govornici.py) → [{g, a, b, s, e}]. Riječ bez govornika ostaje u govoru
    prije nje; upad drugoga od ≤ UPADICA_RIJECI riječi i < UPADICA_S s između dva dijela istog govora ne prekida
    govor. Bez ijednog govornika → []."""
    if not any(w.get("g") for w in words):
        return []
    labs = [w.get("g") or None for w in words]
    _popuni_rupe(words, labs)
    runs = []   # [g, a, b]
    for i, g in enumerate(labs):
        if runs and g == runs[-1][0]:
            runs[-1][2] = i
        else:
            runs.append([g, i, i])
    spojeno = []
    k = 0
    while k < len(runs):
        g, a, b = runs[k]
        if (spojeno and k + 1 < len(runs) and runs[k + 1][0] == spojeno[-1][0] and b - a + 1 <= UPADICA_RIJECI
                and words[b]["e"] - words[a]["s"] < UPADICA_S):
            spojeno[-1][2] = runs[k + 1][2]   # upadica i nastavak idu u govor prije
            k += 2
            continue
        if spojeno and spojeno[-1][0] == g:
            spojeno[-1][2] = b
        else:
            spojeno.append([g, a, b])
        k += 1
    return [{"g": g, "a": a, "b": b, "s": float(words[a]["s"]), "e": float(words[b]["e"])} for g, a, b in spojeno]


def _popuni_rupe(words, labs):
    """Riječi bez govornika (u buci auta ~25 % rečenica, M18.4) dobiju govornika susjeda: rupa između dva dijela
    istog govornika ide njemu; rupa između dva različita podijeli se na najvećoj stanci iza kraja rečenice (tamo
    se govornik najvjerojatnije promijenio); na rubu snimke ide jedinom susjedu. Mijenja `labs`."""
    n = len(labs)
    i = 0
    while i < n:
        if labs[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and not labs[j + 1]:
            j += 1
        prije = labs[i - 1] if i > 0 else None
        poslije = labs[j + 1] if j + 1 < n else None
        if not prije or not poslije or prije == poslije:
            g = prije or poslije
            for k in range(i, j + 1):
                labs[k] = g
        else:
            # rez ispred riječi r (r = i … j+1): i … r−1 → prije, r … j → poslije
            def tezina(r):
                pauza = words[r]["s"] - words[r - 1]["e"]
                return pauza + (10.0 if kraj_recenice(words, r - 1) else 0.0)
            r = max(range(i, j + 2), key=tezina)
            for k in range(i, j + 1):
                labs[k] = prije if k < r else poslije
        i = j + 1


def je_pozdrav(words, a, b):
    """Rečenica [a, b] je samo pozdrav/obraćanje (≤ 6 riječi, barem pola iz POZDRAV, nije pitanje) ili jedna
    riječ bez upitnika/uskličnika („Tomašić.", „Dobro.") — ne nosi ništa, a isječak njome ne smije početi."""
    toks = _toks(words, a, b)
    zadnja = words[b]["w"].rstrip("\"'”“»)")
    if not toks or zadnja.endswith(("?", "!")):
        return False
    if len(toks) == 1:
        return bool(SENT_END.search(zadnja))
    if toks[0] in ZAHVALA_POCETAK and len(toks) <= ZAHVALA_NAJVISE and not (set(toks[1:]) & ZAHVALA_SADRZAJ):
        return True
    return len(toks) <= 6 and 2 * sum(t in POZDRAV for t in toks) >= len(toks)


def preskoci_pozdrav(words, a, b):
    """Prvi indeks iza rečenica-pozdrava na početku raspona [a, b] (najviše 3); a ako takvih nema."""
    for _ in range(3):
        fa, fb = _first_sentence(words, a, b)
        if fb >= b or not kraj_recenice(words, fb) or not je_pozdrav(words, fa, fb):
            break
        a = fb + 1
    return a


def samo_pozdrav(words, a, b):
    """Cijeli raspon [a, b] su rečenice-pozdravi („Hvala lijepa. Poštovana gospođo predsjedavajuća.")."""
    while a <= b:
        fa, fb = _first_sentence(words, a, b)
        if not je_pozdrav(words, fa, fb):
            return False
        a = fb + 1
    return True


def odrezi_pozdrav(words, a, b):
    """Zadnji indeks prije rečenica-pozdrava na kraju raspona [a, b] („… kad troši. Gospođo predsjedavajuća.",
    „… Hvala.") — najviše 3; b ako takvih nema."""
    for _ in range(3):
        la, lb = _last_sentence(words, a, b)
        if la <= a or not je_pozdrav(words, la, lb):
            break
        b = la - 1
    return b


# ---------------------------------------------------------------- ocjena
def ocijeni(sn, a, b):
    """Heuristička ocjena isječka [a, b] (indeksi riječi) → (0–10, dijelovi, razlozi)."""
    w = sn.words
    od, do = w[a]["s"], w[b]["e"]
    dur = sn.est(a, b)
    r_plus, r_minus = [], []

    # --- početak
    fa, fb = _first_sentence(sn.words, a, b)
    first = _toks(w, fa, fb)
    p = 0.4
    if w[fb]["w"].rstrip("\"'”“»)").endswith("?") or (first and first[0] in UPITNE and len(first) <= 14
                                                        and w[fb]["w"].endswith("?")):
        p += 0.25
        r_plus.append("počinje pitanjem")
    if any(t in HOOK for t in first):
        p += 0.2
        r_plus.append("jake riječi na početku")
    if any(t.isdigit() or t in BROJEVI for t in first):
        p += 0.1
    if any(t in OBRACANJE for t in first):
        p += 0.1
        r_plus.append("obraća se gledatelju")
    if sn.pause_before(a) >= PAUZA_GRANICA:
        p += 0.15
    if first:
        if first[0] in sk.VEZNICI or first[0] in ZAMJENICE:
            p -= 0.35
            r_minus.append(f"počinje s „{w[a]['w']}“ (treba kontekst)")
        if POSTAPALICE.match(first[0]):
            p -= 0.2
            r_minus.append("počinje poštapalicom")
        if any(t in CAVRLJANJE for t in first):
            p -= 0.3
            r_minus.append("čavrljanje na početku")
        if fb < b and je_pozdrav(w, fa, fb):
            p -= 0.3
            r_minus.append("počinje pozdravom/obraćanjem")
    trenuci = sn.an.get("trenuci") or []
    for t in trenuci:
        try:
            t0, t1, oc = float(t["od"]), float(t["do"]), int(t.get("ocjena") or 3)
        except (KeyError, TypeError, ValueError):
            continue
        if t.get("vrsta") in ("hook", "citat", "emocija", "smijeh") and oc >= 4 and od - 1.0 <= t0 <= od + 5.0:
            p += 0.3
            r_plus.append(f"otvara ga trenutak ({t.get('vrsta')} {oc})")
            break
    p = _clamp(p)

    # --- zaokruženost
    z = 0.5
    last_w = w[b]["w"].rstrip("\"'”“»)")
    if last_w.endswith("?"):
        z -= 0.2
        r_minus.append("završava pitanjem")
    elif SENT_END.search(last_w):
        z += 0.2
    else:
        z -= 0.3
        r_minus.append("završava bez kraja rečenice")
    if b + 1 < len(w) and sn.nastavlja(b + 1):
        z -= 0.4
        r_minus.append("misao se nastavlja iza kraja")
    la, lb = _last_sentence(w, a, b)
    if any(t in ODJAVA for t in _toks(w, la, lb)):
        z -= 0.3
        r_minus.append("završava odjavom/pozdravom")
    unutra = sum(1 for i in range(a, b) if w[i + 1]["s"] - w[i]["e"] >= GRANICA_UNUTRA)
    if unutra:
        z -= 0.2 * min(unutra, 2)
        r_minus.append("duga stanka u sredini (dvije cjeline?)")
    dva = sn.preko_govora(a, b)
    if dva:
        z -= GOVOR_KAZNA
        r_minus.append(f"prelazi s govora {sn.ime(dva[0]['g'])} na govor {sn.ime(dva[1]['g'])} (dvije misli)")
    if sn.pause_after(b) >= PAUZA_GRANICA:
        z += 0.2
    # M16.3c: smijeh iza zadnje rečenice je najbolji kraj (poanta je sjela); smijeh tek iza sljedeće rečenice =
    # isječak staje tik prije poante
    if sn.smijeh_iza(b) >= 0.5:
        z += 0.25
        r_plus.append("završava smijehom (ostaje u isječku)")
    elif sn.smijeh_poslije(b):
        z -= 0.25
        r_minus.append("smijeh odmah iza kraja — poanta je možda dalje")
    teme = sn.an.get("teme") or []
    if teme:
        shares = []
        for t in teme:
            try:
                shares.append(_overlap(od, do, float(t["od"]), float(t["do"])) / max(do - od, 0.1))
            except (KeyError, TypeError, ValueError):
                pass
        preko = sn.preko_teme(a, b)
        if preko:
            z -= TEMA_KAZNA
            r_minus.append("prelazi u drugu temu" + (f" („{preko[1]}“ → „{preko[2]}“)" if preko[1] and preko[2]
                                                       else ""))
        elif shares and max(shares) >= 0.95:
            z += 0.1
    for t in trenuci:
        try:
            t0, t1 = float(t["od"]), float(t["do"])
        except (KeyError, TypeError, ValueError):
            continue
        if t.get("vrsta") in ("poanta", "savjet", "smijeh", "citat", "akcija") and od + 0.6 * (do - od) <= t1 <= do + 1.0:
            z += 0.15
            r_plus.append(f"završava poantom ({t.get('vrsta')})")
            break
    z = _clamp(z)

    # --- sadržaj
    toks = _toks(w, a, b)
    terms = [t[:5] for t in toks if len(t) >= 4 and t not in sk.STOP and not t.isdigit()]
    dens = len(set(terms)) / max(len(toks), 1)
    spec = sum(sn.idf.get(t, 0.0) for t in set(terms)) / max(len(toks), 1)
    gust = _clamp((dens - 0.25) / 0.4) * 0.6 + _clamp((spec - 0.6) / 1.4) * 0.4
    if any(t.isdigit() or t in BROJEVI for t in toks):
        gust = _clamp(gust + 0.1)
    best, extra = 0, 0
    for t in trenuci:
        try:
            t0, t1, oc = float(t["od"]), float(t["do"]), int(t.get("ocjena") or 3)
        except (KeyError, TypeError, ValueError):
            continue
        if _overlap(od, do, t0, t1) >= 0.5 * max(t1 - t0, 0.1):
            if oc > best:
                extra += 1 if best >= 3 else 0
                best = oc
            elif oc >= 3:
                extra += 1
    if trenuci:
        s = 0.65 * (best / 5.0) + 0.35 * gust + 0.08 * min(extra, 2)
        if best >= 4:
            r_plus.append(f"najjači trenutak {best}/5")
        elif best == 0:
            r_minus.append("nema označenih trenutaka")
    else:
        s = gust
    nsm = sn.smijeh_unutra(a, b)
    if nsm:
        s += 0.08 * min(nsm, 2)
        r_plus.append("smijeh u isječku" if nsm == 1 else f"smijeh u isječku ({nsm}×)")
    fill = sum(bool(POSTAPALICE.match(t)) for t in toks) / max(len(toks), 1)
    if fill > 0.08:
        s -= min(0.5, (fill - 0.08) * 4)
        r_minus.append("puno poštapalica")
    s = _clamp(s)

    # --- energija
    raw = max(do - od, 0.1)
    govor = (sn.cd[b + 1] - sn.cd[a]) / raw
    e = 0.5 + 0.6 * (govor - 0.75)
    if govor < 0.6:
        r_minus.append("puno tišine")
    if sn.med_db is not None:
        segs = [x for x in sn.an.get("odsjecci") or [] if _overlap(od, do, x.get("od", 0), x.get("do", 0)) > 0
                and isinstance(x.get("glasnoca_db"), (int, float))]
        if segs:
            rel = float(np.mean([x["glasnoca_db"] for x in segs])) - sn.med_db
            e += _clamp(rel / 6.0, -0.25, 0.25)
            brzo = sum(x.get("tempo") == "brzo" for x in segs) / len(segs)
            sporo = sum(x.get("tempo") == "sporo" for x in segs) / len(segs)
            e += 0.1 * brzo - 0.15 * sporo
    e = _clamp(e)

    # --- ukupno
    ukupno = 10.0 * (0.30 * p + 0.25 * z + 0.30 * s + 0.15 * e)
    lo, hi = IDEAL
    if dur < lo:
        ukupno *= 1.0 - 0.15 * _clamp((lo - dur) / max(lo - MIN_S, 1.0))
    elif dur > hi:
        ukupno *= 1.0 - 0.15 * _clamp((dur - hi) / max(MAX_S - hi, 1.0))
    losi = sn.an.get("losi_kadrovi") or []
    bad = sum(_overlap(od, do, float(x["od"]), float(x["do"])) for x in losi if "od" in x and "do" in x)
    if bad > 0.3 * raw:
        ukupno -= 1.0
        r_minus.append("loš kadar")
    dijelovi = {"pocetak": round(p * 10, 1), "zaokruzenost": round(z * 10, 1), "sadrzaj": round(s * 10, 1),
                "energija": round(float(e) * 10, 1)}
    razlozi = list(dict.fromkeys(r_plus)) + ["−" + x for x in dict.fromkeys(r_minus)]
    return round(_clamp(ukupno, 0.0, 10.0), 2), dijelovi, razlozi


# ---------------------------------------------------------------- kandidati
def kandidat(sn, a, b, izvor="shofe"):
    w = sn.words
    h, dijelovi, razlozi = ocijeni(sn, a, b)
    fa, fb = _first_sentence(w, a, b)
    la, lb = _last_sentence(w, a, b)
    gov = list(dict.fromkeys(w[i].get("g") for i in range(a, b + 1) if w[i].get("g")))
    od, do = w[a]["s"], w[b]["e"]
    tema = ""
    best = 0.0
    for t in sn.an.get("teme") or []:
        try:
            ov = _overlap(od, do, float(t["od"]), float(t["do"]))
        except (KeyError, TypeError, ValueError):
            continue
        if ov > best:
            best, tema = ov, t.get("naslov", "")
    return {
        "id": "",
        "od": round(od, 2), "do": round(do, 2),
        "trajanje": round(sn.est(a, b), 1),
        "rijeci": [a, b],
        "pocetak": _text(w, fa, fb), "kraj": _text(w, la, lb) if la > fb else "",
        "tekst": _text(w, a, b),
        "govornici": [sn.imena.get(g, g) for g in gov],
        **({"tekst_glasovi": tg} if (tg := sn.tekst_po_glasovima(a, b)) else {}),
        "tema": tema,
        "heuristika": {"ocjena": h, **dijelovi, "razlozi": razlozi},
        "ocjena": None, "razlog": "", "naslov": "", "hook": "",
        "status": "prijedlog", "izvor": izvor,
    }


def svi_prozori(sn, min_s=MIN_S, max_s=MAX_S, preko_tema=None):
    """Svi nizovi cijelih misli od min_s do max_s sekundi → [(ocjena, a, b)] (indeksi riječi). `preko_tema`
    (M23.4b3c): None = svi, False = samo unutar jedne Claudeove teme, True = samo oni koji prelaze u drugu temu."""
    out = []
    M = sn.misli
    for k0, m0 in enumerate(M):
        a = m0.idx[0]
        if sn.nastavlja(a):
            continue  # počinje rečenicom koja ovisi o prethodnoj
        if samo_pozdrav(sn.words, a, m0.idx[-1]):
            continue  # misao je samo pozdrav — isječak počinje sljedećom
        a = preskoci_pozdrav(sn.words, a, m0.idx[-1])  # „Hvala lijepa. Dugo je …" → od „Dugo je …"
        for k1 in range(k0, len(M)):
            b = odrezi_pozdrav(sn.words, a, M[k1].idx[-1])
            d = sn.est(a, b)
            if d > max_s:
                break
            if sn.pjesme and any(_overlap(sn.words[a]["s"], sn.words[b]["e"], p0, p1) > 0 for p0, p1 in sn.pjesme):
                break  # dalje bi isječak uključio pjesmu
            if d >= min_s:
                if preko_tema is not None and bool(sn.preko_teme(a, b)) != preko_tema:
                    continue
                h, _, _ = ocijeni(sn, a, b)
                out.append((h, a, b))
    return out


def odaberi_po_temama(sn, broj, min_s=MIN_S, max_s=MAX_S, zauzeto=()):
    """M23.4b3c: najbolji isječci unutar jedne Claudeove teme; tek kad njih ponestane, oni preko granice teme
    (s kaznom u ocjeni). Bez tema isto kao odaberi(svi_prozori)."""
    if not sn.granice_tema:
        return odaberi(sn, svi_prozori(sn, min_s, max_s), broj, zauzeto)
    chosen = odaberi(sn, svi_prozori(sn, min_s, max_s, preko_tema=False), broj, zauzeto)
    if len(chosen) < broj:
        uz = list(zauzeto) + [(sn.words[a]["s"], sn.words[b]["e"]) for a, b in chosen]
        chosen += odaberi(sn, svi_prozori(sn, min_s, max_s, preko_tema=True), broj - len(chosen), uz)
    return chosen


def odaberi(sn, prozori, broj, zauzeto=()):
    """Najbolji prvi, bez (velikog) preklapanja međusobno i sa zauzetim [(od, do)]."""
    taken = [tuple(x) for x in zauzeto]
    chosen = []
    for h, a, b in sorted(prozori, key=lambda x: (-x[0], x[1])):
        od, do = sn.words[a]["s"], sn.words[b]["e"]
        if any(_overlap(od, do, t0, t1) > PREKLAPANJE * min(do - od, t1 - t0) for t0, t1 in taken):
            continue
        chosen.append((a, b))
        taken.append((od, do))
        if len(chosen) >= broj:
            break
    return chosen


def next_id(data):
    nums = [int(m.group(1)) for c in data.get("isjecci", []) if (m := re.fullmatch(r"K(\d+)", str(c.get("id"))))]
    return max(nums, default=0) + 1


def find(data, spec):
    """'K3' / '3' / 'K1,K4' → popis isječaka."""
    out = []
    by = {str(c["id"]).upper(): c for c in data.get("isjecci", [])}
    for part in re.split(r"[,;\s]+", spec.strip()):
        if not part:
            continue
        key = part.upper() if part.upper().startswith("K") else f"K{part}"
        if key not in by:
            raise sadrzaj.Greska(f"nema isječka {part} (postoje: {', '.join(by) or 'nijedan'})")
        out.append(by[key])
    if not out:
        raise sadrzaj.Greska("koji isječak? primjer: K1,K3")
    return out


# ---------------------------------------------------------------- učitavanje
def ucitaj(proj):
    proj = Path(proj)
    if not (proj / "transcript.json").exists():
        die(f"nema {proj / 'transcript.json'}. Prvo pokreni transcribe.py")
    words = load_words(proj)
    if not words:
        die("transkript je prazan — nema govora za isječke")
    an = {}
    if (proj / "analiza.json").exists():
        try:
            an = load_json(proj / "analiza.json")
        except Exception:  # noqa: BLE001
            an = {}
    sn = Snimka(words, an, speaker_names(proj))
    import nastupi
    sn.nastupi = nastupi.active(nastupi.load(proj))
    sn.pjesme = [(n["od"], n["do"]) for n in sn.nastupi]
    sn.proj = proj
    return sn


# ---------------------------------------------------------------- isječak iz pjesme (M4.3b3)
def je_pjesma(c):
    return c.get("vrsta") == "pjesma"


def _nastup(sn, pid):
    for n in getattr(sn, "nastupi", []):
        if str(n["id"]).upper() == str(pid).upper():
            return n
    raise sadrzaj.Greska(f"nema pjesme {pid} (pjesme: {', '.join(n['id'] for n in getattr(sn, 'nastupi', [])) or 'nijedna'})")


def kandidat_pjesme(sn, n, od=None, do=None):
    """Isječak iz pjesme n (nastupi.json): najbolji refren 30–60 s (refren.py) ili zadane granice."""
    import refren
    src = Path(sn.proj) / "source.mp4"
    if od is None:
        r = refren.analyse_song(src, float(n["od"]), float(n["do"]))
    else:
        od, do = max(float(n["od"]), od), min(float(n["do"]), do)
        if do - od < 5:
            raise sadrzaj.Greska(f"isječak iz pjesme {n['id']} mora biti unutar pjesme "
                                 f"({fmt(n['od'])}–{fmt(n['do'])}) i trajati barem 5 s")
        r = {"od": round(od, 3), "do": round(do, 3), "refren": [], "razlog": "granice zadane ručno",
             "do_kraja": abs(do - float(n["do"])) < 0.05, "refren_sigurnost": 0.0, "na_taktu": False, "bpm": None}
    dur = r["do"] - r["od"]
    h = refren.heuristic_score(r, dur)
    naziv = n.get("naziv") or ""
    ime = f"„{naziv}“" if naziv else n["id"]
    return {
        "id": "", "vrsta": "pjesma", "nastup": n["id"],
        "od": r["od"], "do": r["do"], "trajanje": round(dur, 1),
        "pocetak": f"♪ pjesma {ime}", "kraj": "", "tekst": "",
        "govornici": [], "tema": naziv or "nastup benda",
        "refren": [list(x) for x in r["refren"]], "bpm": r.get("bpm"),
        "heuristika": {"ocjena": h, "pocetak": round(10 * r.get("refren_sigurnost", 0), 1),
                       "zaokruzenost": 10.0 if r.get("do_kraja") else 7.0, "sadrzaj": 7.0, "energija": 8.0,
                       "razlozi": [r["razlog"]] + (["rez na udarac"] if r.get("na_taktu") else [])},
        # Claude ne čuje pjesmu: Shofeova ocjena vrijedi dok je Claude ili Marko ne promijene
        "ocjena": round(h), "razlog": f"Nastup benda: {r['razlog']}.",
        "naslov": naziv, "hook": f"{naziv} uživo" if naziv else "", "status": "prijedlog", "izvor": "shofe",
    }


def kandidati_pjesama(sn, data=None, ispis=True):
    """Po jedan kandidat iz svake pjesme koja ga još nema."""
    have = {str(c.get("nastup")) for c in (data or {}).get("isjecci", []) if je_pjesma(c)}
    out = []
    for n in getattr(sn, "nastupi", []):
        if n["id"] in have:
            continue
        if ispis:
            print(f"Tražim refren u pjesmi {n['id']} ({fmt(n['od'])}–{fmt(n['do'])}) ...")
        out.append(kandidat_pjesme(sn, n))
    return out


def path_of(proj):
    return Path(proj) / DATOTEKA


def load(proj):
    p = path_of(proj)
    if not p.exists():
        return None
    return load_json(p)


def resnap(sn, c):
    """Ako je Claude ručno promijenio od/do, poravnaj na cijele rečenice i preračunaj. → poruka ili None."""
    w = sn.words
    a, b = (c.get("rijeci") or [None, None])[:2]
    try:
        od, do = float(c["od"]), float(c["do"])
    except (KeyError, TypeError, ValueError):
        raise sadrzaj.Greska(f"{c.get('id')}: 'od'/'do' moraju biti sekunde")
    if je_pjesma(c):   # isječak iz pjesme: po vremenu, unutar pjesme (bez riječi)
        n = _nastup(sn, c.get("nastup"))
        od2, do2 = max(od, float(n["od"])), min(do, float(n["do"]))
        if do2 - od2 < 5:
            raise sadrzaj.Greska(f"{c.get('id')}: isječak iz pjesme {n['id']} mora biti unutar pjesme "
                                 f"({fmt(n['od'])}–{fmt(n['do'])})")
        c["od"], c["do"], c["trajanje"] = round(od2, 3), round(do2, 3), round(do2 - od2, 1)
        if (od2, do2) != (od, do):
            return f"{c['id']}: granice pomaknute unutar pjesme {n['id']} ({fmt(od2)}–{fmt(do2)})"
        return None
    if a is not None and b is not None and 0 <= a <= b < len(w) and abs(w[a]["s"] - od) < 0.06 and abs(w[b]["e"] - do) < 0.06:
        return None
    idx = sadrzaj.words_in(w, od, do)
    if not idx:
        raise sadrzaj.Greska(f"{c.get('id')}: između {fmt(od)} i {fmt(do)} nema riječi")
    a, b = sadrzaj.sentence_bounds(w, idx[0], idx[-1])
    new = kandidat(sn, a, b, c.get("izvor", "shofe"))
    for key in ("id", "ocjena", "razlog", "naslov", "hook", "status", "napomena_marka", *serija.PREUZMI, "izrezi"):
        if key in c:
            new[key] = c[key]
    c.clear()
    c.update(new)
    return f"{c['id']}: granice poravnate na cijele rečenice ({fmt(c['od'])}–{fmt(c['do'])}, {c['trajanje']:.0f} s)"


# ---------------------------------------------------------------- provjera i ispis
def konacna(c):
    oc = c.get("ocjena")
    return (oc if isinstance(oc, (int, float)) else -1, c["heuristika"]["ocjena"])


def provjeri(sn, data, min_s=MIN_S, max_s=MAX_S):
    """→ (greške, upozorenja). Poravna ručno promijenjene granice i poreda isječke."""
    gr, up = [], []
    ids = set()
    for c in data.get("isjecci", []):
        cid = c.get("id")
        if not cid or cid in ids:
            gr.append(f"isječak bez jedinstvenog 'id' ({cid!r})")
        ids.add(cid)
        try:
            msg = resnap(sn, c)
            if msg:
                up.append(msg)
        except sadrzaj.Greska as e:
            gr.append(str(e))
            continue
        if c.get("status") not in STATUSI:
            gr.append(f"{cid}: status mora biti {', '.join(STATUSI)}")
        d = trajanje_s_izrezima(c)   # izrezi skrate isječak (M12.1c: „provjeri javlja 63 s, a izrezao sam 5 s")
        lo, hi = (PJESMA_S if je_pjesma(c) else (min_s, max_s))
        uz = f" (s izrezima; bez njih {c['trajanje']:.0f} s)" if d < c["trajanje"] - 0.5 else ""
        if d < 10 or d > 90:
            gr.append(f"{cid}: traje {d:.0f} s{uz} — isječak mora imati 10–90 s (cilj {lo:.0f}–{hi:.0f})")
        elif d < lo or d > hi:
            up.append(f"{cid}: traje {d:.0f} s{uz} (cilj {lo:.0f}–{hi:.0f} s)")
        if c.get("status") == "odbacen":
            continue
        if not je_pjesma(c):
            up += upozorenja_pocetka(sn, c)
            ug = upozorenja_govora(sn, c)
            up += ug or upozorenja_teme(sn, c)   # isto mjesto se ne javlja dvaput
        oc = c.get("ocjena")
        if oc is None or oc == "":
            gr.append(f"{cid}: nema Claudeove ocjene (1–10)")
        elif not isinstance(oc, (int, float)) or isinstance(oc, bool) or not 1 <= oc <= 10:
            gr.append(f"{cid}: ocjena mora biti broj 1–10 (sada {oc!r})")
        raz = (c.get("razlog") or "").strip()
        if not raz:
            gr.append(f"{cid}: nema razloga (jedna rečenica zašto)")
        elif len(raz) > 220:
            up.append(f"{cid}: razlog je predug ({len(raz)} znakova) — jedna kratka rečenica")
        elif len(re.findall(r"[.!?](?:\s|$)", raz)) > 1:
            up.append(f"{cid}: razlog neka bude jedna rečenica")
        hook = (c.get("hook") or "").strip()
        if hook and len(hook.split()) > 8:
            up.append(f"{cid}: hook ima {len(hook.split())} riječi (3–7 je najbolje)")
        up += upozorenja_navodnika(sn, c)
    # preklapanja među onima koji nisu odbačeni
    live = [c for c in data.get("isjecci", []) if c.get("status") != "odbacen" and "trajanje" in c]
    for i, x in enumerate(live):
        for y in live[i + 1:]:
            ov = _overlap(x["od"], x["do"], y["od"], y["do"])
            if ov > 0.5 * min(x["do"] - x["od"], y["do"] - y["od"]):
                up.append(f"{x['id']} i {y['id']} se uvelike preklapaju — odbaci jedan ako govore isto")
    data["isjecci"].sort(key=lambda c: (c.get("status") == "odbacen", tuple(-v for v in konacna(c))))
    return gr, up


def trajanje_s_izrezima(c):
    """Trajanje isječka kad se izbace njegovi `izrezi` (dijelovi unutar od–do, preklapanja jednom)."""
    od, do = float(c["od"]), float(c["do"])
    iz = []
    for x in c.get("izrezi") or []:
        try:
            a, b = max(float(x["od"]), od), min(float(x["do"]), do)
        except (KeyError, TypeError, ValueError):
            continue
        if b > a:
            iz.append((a, b))
    izbaceno, kraj = 0.0, od
    for a, b in sorted(iz):
        a = max(a, kraj)
        if b > a:
            izbaceno += b - a
            kraj = b
    return round(float(c["trajanje"]) - izbaceno, 1)


def prva_u_videu(words, a, b, c):
    """Prva riječ isječka koju gledatelj čuje: početne riječi čija je sredina u `izrezi` ne broje se."""
    iz = [(float(x["od"]), float(x["do"])) for x in c.get("izrezi") or [] if "od" in x and "do" in x]
    k = a
    while k < b and any(p <= (words[k]["s"] + words[k]["e"]) / 2 <= q for p, q in iz):
        k += 1
    return k


def pozdrav_na_pocetku(words, a, b):
    """Rečenica počinje pozdravom/obraćanjem do zareza, a sadržaj ide iza („Hvala lijepa gospodine
    predsjedavajući, osnovna ideja…") → indeks zadnje riječi pozdrava ili None. Granice idu po cijelim
    rečenicama, pa se takav početak makne izrezom (M12.1c)."""
    fa, fb = _first_sentence(words, a, b)
    for k in range(fa, min(fa + 6, fb)):
        if words[k]["w"].rstrip("\"'”“»)").endswith((",", ":", "!")):
            toks = _toks(words, fa, k)
            if toks and 2 * sum(t in POZDRAV for t in toks) >= len(toks) and len(_toks(words, k + 1, fb)) >= 3:
                return k
            return None
    return None


def upozorenja_pocetka(sn, c):
    """Početak koji gledatelj ne razumije bez onoga prije (M12.1c: Claudeove nove granice znale su početi s
    „Naime, …" ili „Hvala lijepa gospodine …, osnovna ideja") → upozorenja s točnim popravkom."""
    w = sn.words
    a, b = (c.get("rijeci") or [None, None])[:2]
    if a is None or b is None or not 0 <= a <= b < len(w):
        return []
    up = []
    p = prva_u_videu(w, a, b, c)   # M26.3: „No, kad se dogodi …“ s izrezanim „No,“ više ne počinje veznikom
    if sn.nastavlja(a) and (p == a or fold(w[p]["w"]) in sk.VEZNICI):
        izrez = ""
        if p == a < b and fold(w[a]["w"]) in sk.VEZNICI and w[a]["w"].endswith(",") and kraj_recenice(w, a - 1):
            od, do = round(w[a]["s"] - 0.05, 2), round((w[a]["e"] + w[a + 1]["s"]) / 2, 2)
            izrez = (f"; ako rečenica stoji i bez te riječi, makni je izrezom: \"izrezi\": "
                     f"[{{\"od\": {od}, \"do\": {do}}}]")
        up.append(f"{c['id']}: počinje s „{w[p]['w']}“ — rečenica nastavlja prethodnu, gledatelj ne zna na što se "
                  f"odnosi; pomakni početak (dodaj --od … --umjesto {c['id']}) ili spusti ocjenu{izrez}")
    k = pozdrav_na_pocetku(w, a, b)
    if k is not None:
        od, do = round(w[a]["s"] - 0.05, 2), round((w[k]["e"] + w[k + 1]["s"]) / 2, 2)
        if not any(float(x.get("od", 1e9)) <= od + 0.1 and float(x.get("do", -1)) >= do - 0.1
                   for x in c.get("izrezi") or []):
            pozdrav = " ".join(x["w"] for x in w[a:k + 1])
            up.append(f"{c['id']}: počinje pozdravom „{pozdrav}“ — makni ga izrezom: "
                      f"\"izrezi\": [{{\"od\": {od}, \"do\": {do}}}] (isječak tada počinje s „{w[k + 1]['w']}“)")
    return up


def upozorenja_govora(sn, c):
    """M23.4b1: isječak koji s govora jednog čovjeka prelazi na govor drugoga (svaki svoja misao; nije pitanje →
    odgovor) → upozorenje s mjestom promjene. Usput osvježi `tekst_glasovi` (govornici.py pokrenut poslije)."""
    w = sn.words
    a, b = (c.get("rijeci") or [None, None])[:2]
    if a is None or b is None or not 0 <= a <= b < len(w):
        return []
    tg = sn.tekst_po_glasovima(a, b)
    if tg:
        c["tekst_glasovi"] = tg
    else:
        c.pop("tekst_glasovi", None)
    dva = sn.preko_govora(a, b)
    if not dva:
        return []
    t1, t2 = dva
    kraj = " ".join(x["w"] for x in w[max(a, t1["b"] - 3):t1["b"] + 1])
    pocetak = " ".join(x["w"] for x in w[t2["a"]:min(b, t2["a"] + 4) + 1])
    g1, g2 = sn.ime(t1["g"]), sn.ime(t2["g"])
    return [f"{c['id']}: na {fmt(t2['s'])} prelazi s govora {g1} („… {kraj}“) na govor {g2} („{pocetak} …“) — "
            f"gledatelj čuje drugog čovjeka s njegovom mišlju; zadrži jedan govor (dodaj --od/--do … --umjesto "
            f"{c['id']}) ili spusti ocjenu, osim ako {g2} izravno odgovara {g1}"]


def upozorenja_teme(sn, c):
    """M23.4b3c: isječak koji prelazi iz jedne Claudeove teme (analiza.json) u drugu (od svake ≥ TEMA_DIO_S
    govora) → upozorenje s mjestom granice. Na konačnim isječcima četiriju agenata Sabora 4 od 5 takvih ide i preko
    dva govora (referenca)."""
    w = sn.words
    a, b = (c.get("rijeci") or [None, None])[:2]
    if a is None or b is None or not 0 <= a <= b < len(w):
        return []
    g = sn.preko_teme(a, b)
    if not g:
        return []
    k, n0, n1 = g
    kraj = " ".join(x["w"] for x in w[max(a, k - 4):k])
    pocetak = " ".join(x["w"] for x in w[k:min(b, k + 4) + 1])
    teme = f"iz teme „{n0}“ u temu „{n1}“" if n0 and n1 else "u drugu temu"
    return [f"{c['id']}: na {fmt(w[k]['s'])} prelazi {teme} („… {kraj}“ | „{pocetak} …“) — dvije misli; zadrži "
            f"jednu temu (dodaj --od/--do … --umjesto {c['id']}) ili spusti ocjenu; ako je to ista misao, granica "
            f"teme u analiza.json je kriva — popravi je"]


def upozorenja_navodnika(sn, c):
    """Naslov ili hook u navodnicima čita se kao doslovne riječi govornika (M13.1c): citat od 3+ riječi mora biti
    niz uzastopnih riječi koje se u isječku čuju (bez izrezanih), inače upozorenje."""
    from objava import citat_u_govoru, citati
    w = sn.words
    a, b = (c.get("rijeci") or [None, None])[:2]
    if a is None or b is None or not 0 <= a <= b < len(w):
        return []
    iz = [(float(x["od"]), float(x["do"])) for x in c.get("izrezi") or [] if "od" in x and "do" in x]
    cuje = " ".join(x["w"] for x in w[a:b + 1] if not any(p <= (x["s"] + x["e"]) / 2 <= q for p, q in iz))
    tok = sadrzaj.tokens(cuje)
    up = []
    for polje in ("naslov", "hook"):
        for cit in citati(c.get(polje) or ""):
            if not citat_u_govoru(cit, tok):
                up.append(f"{c['id']}: {polje} „{cit}” je u navodnicima, a nije doslovno iz isječka — prepiši točno "
                          "kako je rečeno (izostavljeno s …) ili makni navodnike")
    return up


def tekst_popisa(data, cijeli=True):
    L = []
    cs = data.get("isjecci", [])
    rated = [c for c in cs if c.get("status") != "odbacen" and isinstance(c.get("ocjena"), (int, float))]
    L.append(f"Isječci: {len(cs)} kandidata ({sum(c['status'] == 'odobren' for c in cs)} odobreno, "
             f"{sum(c['status'] == 'odbacen' for c in cs)} odbačeno, {len(rated)} s Claudeovom ocjenom)")
    L.append("")
    for n, c in enumerate(cs, 1):
        oc = c.get("ocjena")
        ocs = f"{oc:g}/10" if isinstance(oc, (int, float)) else "—/10"
        stat = {"odobren": "  ✓ ODOBREN", "odbacen": "  ✗ odbačen"}.get(c.get("status"), "")
        gov = f"  [{', '.join(c['govornici'])}]" if c.get("govornici") else ""
        d = trajanje_s_izrezima(c)
        bez = f" (bez izreza {c['trajanje']:.0f} s)" if d < c["trajanje"] - 0.5 else ""
        L.append(f"{c['id']:>4}  {fmt(c['od'])}–{fmt(c['do'])}  {d:4.0f} s{bez}  Claude {ocs}  "
                 f"Shofe {c['heuristika']['ocjena']:.1f}{gov}{stat}")
        if c.get("naslov"):
            L.append(f"      naslov: {c['naslov']}")
        if c.get("hook"):
            L.append(f"      hook:   {c['hook']}")
        if c.get("razlog"):
            L.append(f"      zašto:  {c['razlog']}")
        if c.get("tema"):
            L.append(f"      tema:   {c['tema']}")
        h = c["heuristika"]
        L.append(f"      Shofe:  početak {h['pocetak']:.0f}, zaokruženost {h['zaokruzenost']:.0f}, sadržaj "
                 f"{h['sadrzaj']:.0f}, energija {h['energija']:.0f}" + (f" — {'; '.join(h['razlozi'])}" if h['razlozi'] else ""))
        if c.get("napomena_marka"):
            vr = "  ← VRATIO, popravi prema napomeni" if c.get("vraceno") and c.get("status") == "prijedlog" else ""
            L.append(f"      Marko:  {c['napomena_marka']}{vr}")
        if c.get("render"):
            L.append(f"      video: {serija.jedan_redak(c).strip()[2:]}")
        if je_pjesma(c):
            ref = ", ".join(f"{fmt(x)}–{fmt(y)}" for x, y in c.get("refren") or [])
            L.append(f"      pjesma: {c.get('nastup')}" + (f", {c['bpm']:.0f} BPM" if c.get("bpm") else "")
                     + (f", refren {ref}" if ref else "") + " — bez titlova, zvuk za glazbu")
        if cijeli and c.get("status") != "odbacen":
            for line in textwrap.wrap(c.get("tekst_glasovi") or c["tekst"], 100):
                L.append(f"      │ {line}")
        L.append("")
    return "\n".join(L)


def spremi(proj, data, pregled=False):
    save_json(path_of(proj), data)
    (Path(proj) / "isjecci.txt").write_text(tekst_popisa(data), encoding="utf-8")
    if pregled:   # isječak iz pjesme i refren na vremenskoj crti pregled.html
        import pregled as P
        P.refresh(proj)


def zapisi_render(proj, c):
    """Upiši c["render"] jednog isječka u isjecci.json pročitan ispočetka: Marko za vrijeme rendera može na
    stranici odobravati i odbijati, pa se ne smije prepisati cijela (stara) datoteka."""
    data = load(proj)
    if data is None:
        return
    for x in data.get("isjecci") or []:
        if x.get("id") == c["id"]:
            x["render"] = c["render"]
    save_json(path_of(proj), data)
    try:
        (Path(proj) / "isjecci.txt").write_text(tekst_popisa(data), encoding="utf-8")
    except (KeyError, TypeError, ValueError):
        pass   # nepotpun isječak (ručno upisan) — isjecci.txt osvježi sljedeći `provjeri`


# ---------------------------------------------------------------- naredbe
def cmd_predlozi(proj, sn, a):
    old = load(proj)
    if old and not a.ponovo:
        die(f"{DATOTEKA} već postoji. Za još kandidata: isjecci.py {proj} novi; "
            f"za sve ispočetka (gubi ocjene i odabir): predlozi --ponovo")
    pro = svi_prozori(sn, a.min, a.max)
    chosen = odaberi_po_temama(sn, a.broj, a.min, a.max)
    data = {"shofe": version(), "napravljeno": _dt.datetime.now().isoformat(timespec="seconds"),
            "postavke": {"min_s": a.min, "max_s": a.max}, "upute": UPUTE, "isjecci": []}
    for n, (x, y) in enumerate(chosen, 1):
        c = kandidat(sn, x, y)
        c["id"] = f"K{n}"
        data["isjecci"].append(c)
    pj = kandidati_pjesama(sn, data)
    for c in pj:
        c["id"] = f"K{next_id(data)}"
        data["isjecci"].append(c)
        print(f"{c['id']}: iz pjesme {c['nastup']} {fmt(c['od'])}–{fmt(c['do'])} ({c['trajanje']:.0f} s) — "
              f"{c['heuristika']['razlozi'][0]}")
    spremi(proj, data, pregled=bool(pj))
    dur = sn.words[-1]["e"] - sn.words[0]["s"]
    print(f"Snimka {fmt(dur)}, {len(sn.misli)} misli, {len(pro)} mogućih isječaka od {a.min:.0f}–{a.max:.0f} s.")
    if not chosen and not data["isjecci"]:
        print(f"Nema nijednog niza cijelih misli od {a.min:.0f}–{a.max:.0f} s (snimka prekratka?). "
              f"Probaj --min 10 ili napravi običan reel (plan.py).")
        return 1
    if len(chosen) < 5:
        print(f"Napomena: samo {len(chosen)} {isjecaka(len(chosen))} bez preklapanja — snimka je kratka za 5–10 isječaka.")
    print(f"Predloženo {len(chosen)} kandidata → {path_of(proj)} (čitljivo: isjecci.txt)\n")
    print(tekst_popisa(data))
    print("Claude: " + UPUTE)
    return 1  # Claude još treba ocijeniti


def cmd_provjeri(proj, sn, a, quiet=False):
    data = load(proj)
    if data is None:
        die(f"nema {DATOTEKA}. Prvo: python isjecci.py {proj} predlozi")
    st = data.get("postavke") or {}
    gr, up = provjeri(sn, data, st.get("min_s", MIN_S), st.get("max_s", MAX_S))
    spremi(proj, data)
    if not quiet:
        print(tekst_popisa(data, cijeli=a.naredba != "provjeri"))
    for u in up:
        print(f"Upozorenje: {u}")
    if gr:
        print(f"\n{len(gr)} grešaka u {DATOTEKA}:")
        for g in gr:
            print(f"  - {g}")
        return 1
    live = [c for c in data["isjecci"] if c["status"] != "odbacen"]
    top = [c["id"] for c in live if c["ocjena"] >= 7]
    print(f"\nU redu: {len(live)} isječaka ocijenjeno. Za objavu (ocjena ≥ 7): {', '.join(top) or 'nijedan'}.")
    if len(top) < DOBRIH:
        return treba_novih(proj, sn, data, len(top))
    return 0


def treba_novih(proj, sn, data, dobrih):
    """Manje od DOBRIH isječaka s ocjenom ≥ 7 (M12.1c): dok Claude bira (nitko još nije odobrio ni odbacio) i
    `novi` još nije pokrenut, a snimka ima još mjesta → exit 1: Claude jednom sam traži nove prije nego javi popis.
    Inače samo napomena (exit 0) — ocjene se nikad ne dižu da bi ih bilo 5."""
    cs = data.get("isjecci") or []
    bira_claude = not any(c.get("status") in ("odobren", "odbacen") for c in cs)
    if bira_claude and not data.get("novi_pokrenut"):
        st = data.get("postavke") or {}
        zauzeto = [(c["od"], c["do"]) for c in cs]
        if odaberi_po_temama(sn, 1, st.get("min_s", MIN_S), st.get("max_s", MAX_S), zauzeto):
            print(f"\nSamo {dobrih} od {DOBRIH} ima ocjenu ≥ 7. Claude: prije nego javiš popis, jednom pokreni "
                  f"`isjecci.py {proj} novi`, ocijeni nove (kao prve: ne diži ocjene da bi ih bilo {DOBRIH}) "
                  f"i opet provjeri.")
            return 1
    print(f"Manje od {DOBRIH} dobrih ({dobrih}) — javi popis takav kakav jest i reci koliko jakih dijelova snimka "
          f"ima; korisnik može tražiti još (isjecci.py novi) ili dodati svoj (dodaj --od … --do …).")
    return 0


def cmd_novi(proj, sn, a):
    data = load(proj)
    if data is None:
        return cmd_predlozi(proj, sn, a)
    st = data.get("postavke") or {}
    lo, hi = st.get("min_s", a.min), st.get("max_s", a.max)
    zauzeto = [(c["od"], c["do"]) for c in data.get("isjecci", [])]
    chosen = odaberi_po_temama(sn, a.broj, lo, hi, zauzeto)
    data["novi_pokrenut"] = int(data.get("novi_pokrenut") or 0) + 1   # provjeri više ne traži nove (M12.1c)
    pj = kandidati_pjesama(sn, data)
    for c in pj:
        c["id"] = f"K{next_id(data)}"
        data["isjecci"].append(c)
    if pj and not chosen:
        spremi(proj, data, pregled=True)
        print(f"Dodano {len(pj)} isječaka iz pjesama: {', '.join(c['id'] for c in pj)}")
        return 0
    if not chosen:
        spremi(proj, data)
        print("Nema novih isječaka koji se ne preklapaju s postojećima (i odbačenima). "
              "Dodaj svoj: isjecci.py dodaj --od … --do …")
        return 0
    n = next_id(data)
    new = []
    for x, y in chosen:
        c = kandidat(sn, x, y)
        c["id"] = f"K{n}"
        n += 1
        data["isjecci"].append(c)
        new.append(c)
    spremi(proj, data, pregled=bool(pj))
    new = pj + new
    print(f"Dodano {len(new)} novih kandidata: {', '.join(c['id'] for c in new)}\n")
    print(tekst_popisa({"isjecci": new}))
    print("Claude: ocijeni nove (ocjena, razlog), zatim isjecci.py provjeri.")
    return 1


def cmd_dodaj(proj, sn, a):
    data = load(proj) or {"shofe": version(), "napravljeno": _dt.datetime.now().isoformat(timespec="seconds"),
                          "postavke": {"min_s": a.min, "max_s": a.max}, "upute": UPUTE, "isjecci": []}
    if not a.od:
        raise sadrzaj.Greska("dodaj treba --od \"početak citata\" (i po želji --do \"kraj citata\")")
    old = find(data, a.umjesto)[0] if a.umjesto else None
    alt = None
    if (Path(proj) / "edit.json").exists():
        try:
            from uredi import corrected_forms
            alt = corrected_forms(sn.words, load_json(Path(proj) / "edit.json"))
        except Exception:  # noqa: BLE001
            alt = None
    tr = sadrzaj.Transkript(sn.words, alt)
    i, j = sadrzaj.by_quote(tr, a.od, a.do, a.pojava)
    i, j = sadrzaj.sentence_bounds(sn.words, i, j)
    c = kandidat(sn, i, j, izvor="claude")
    if old:
        for key in ("naslov", "hook", "status", "napomena_marka", *serija.PREUZMI, "izrezi"):
            if old.get(key):
                c[key] = old[key]
        c["id"] = old["id"]
        c["izvor"] = old.get("izvor", "shofe")
        data["isjecci"][data["isjecci"].index(old)] = c
        print(f"{c['id']} sada: {fmt(c['od'])}–{fmt(c['do'])}, {c['trajanje']:.0f} s (ocjenu upiši ponovno)")
    else:
        c["id"] = f"K{next_id(data)}"
        data["isjecci"].append(c)
        print(f"Dodan {c['id']}: {fmt(c['od'])}–{fmt(c['do'])}, {c['trajanje']:.0f} s")
    st = data.get("postavke") or {}
    if not st.get("min_s", MIN_S) <= c["trajanje"] <= st.get("max_s", MAX_S):
        print(f"Napomena: traje {c['trajanje']:.0f} s, izvan cilja {st.get('min_s', MIN_S):.0f}–{st.get('max_s', MAX_S):.0f} s")
    for note in sadrzaj.edge_notes(sn.words, list(range(i, j + 1))):
        print(f"Napomena: {note}")
    print(f"  početak: {c['pocetak']}\n  kraj:    {c['kraj'] or c['pocetak']}")
    spremi(proj, data)
    print("Claude: upiši ocjenu i razlog, zatim isjecci.py provjeri.")
    return 0


def cmd_pjesma(proj, sn, a):
    """isjecci.py projekt pjesma P1 [--od 1:20 --do 2:05] [--umjesto K3]: isječak iz pjesme (refren ili granice)."""
    if not getattr(sn, "nastupi", None):
        raise sadrzaj.Greska(f"u snimci nema pjesama (prvo: python nastupi.py {proj})")
    n = _nastup(sn, a.ids or sn.nastupi[0]["id"])
    data = load(proj) or {"shofe": version(), "napravljeno": _dt.datetime.now().isoformat(timespec="seconds"),
                          "postavke": {"min_s": a.min, "max_s": a.max}, "upute": UPUTE, "isjecci": []}
    od = do = None
    if a.od or a.do:
        import uredi
        try:
            od = uredi.parse_time(a.od) if a.od else float(n["od"])
            do = uredi.parse_time(a.do) if a.do else float(n["do"])
        except Exception:  # noqa: BLE001
            raise sadrzaj.Greska("pjesma: --od/--do su vremena snimke, npr. --od 12:40 --do 13:25")
    c = kandidat_pjesme(sn, n, od, do)
    old = find(data, a.umjesto)[0] if a.umjesto else next(
        (x for x in data["isjecci"] if je_pjesma(x) and x.get("nastup") == n["id"] and x.get("status") != "odbacen"),
        None)
    if old:
        for key in ("naslov", "hook", "status", "napomena_marka", *serija.PREUZMI, "izrezi"):
            if old.get(key):
                c[key] = old[key]
        c["id"] = old["id"]
        data["isjecci"][data["isjecci"].index(old)] = c
    else:
        c["id"] = f"K{next_id(data)}"
        data["isjecci"].append(c)
    spremi(proj, data, pregled=True)
    print(f"{c['id']}: iz pjesme {n['id']} {fmt(c['od'])}–{fmt(c['do'])} ({c['trajanje']:.0f} s) — "
          f"{c['heuristika']['razlozi'][0]}")
    if c.get("refren"):
        print("   refren: " + ", ".join(f"{fmt(x)}–{fmt(y)}" for x, y in c["refren"]))
    if not (c.get("hook") or "").strip():
        print(f"Claude: upiši \"naslov\" i \"hook\" za {c['id']} (npr. naziv pjesme i benda) — "
              f"naziv pjesme: python nastupi.py {proj} naziv {n['id']} \"Bend – Pjesma\"")
    return 0


def cmd_status(proj, sn, a, status):
    data = load(proj)
    if data is None:
        die(f"nema {DATOTEKA}. Prvo: python isjecci.py {proj} predlozi")
    cs = find(data, a.ids or "")
    for c in cs:
        c["status"] = status
        if a.razlog:
            c["napomena_marka"] = a.razlog
        if status != "prijedlog":
            c.pop("vraceno", None)
    provjeri(sn, data)
    spremi(proj, data)
    rijec = "Odobreno" if status == "odobren" else "Odbačeno" if status == "odbacen" else "Vraćeno"
    print(f"{rijec}: {', '.join(c['id'] for c in cs)}")
    odob = [c["id"] for c in data["isjecci"] if c["status"] == "odobren"]
    print(f"Odobreni isječci: {', '.join(odob) or 'nijedan'}")
    return 0


RADNJE = {"odobri": "odobren", "odbaci": "odbacen", "vrati": "prijedlog"}


def _sigurno_spremi(p, data):
    """Zapiši JSON preko privremene datoteke (pola zapisane datoteke ne može ostati); Windows: ponovi ako je
    datoteka na trenutak zaključana (antivirus, OneDrive)."""
    import json
    import os
    import time
    tmp = p.with_name(p.name + ".novo")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for i in range(10):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            time.sleep(0.1 * (i + 1))
    save_json(p, data)
    tmp.unlink(missing_ok=True)


def oznaci(proj, spec, radnja, napomena=None, kad=None):
    """Odobri / odbaci / vrati isječke bez transkripta (lokalna stranica, M6.1b). Granice i ocjene ne dira.
    napomena: None = ostavi postojeću, "" = makni, tekst = Markova napomena. „vrati" s (novom) napomenom upiše
    "vraceno" (kad) — Claude tada popravi isječak prema napomeni; svaka druga oznaka to makne. → (data, promijenjeni isječci)."""
    if radnja not in RADNJE:
        raise sadrzaj.Greska(f"nepoznata radnja {radnja!r} (odobri, odbaci, vrati)")
    proj = Path(proj)
    data = load(proj)
    if data is None:
        raise sadrzaj.Greska(f"nema {DATOTEKA}")
    cs = find(data, spec)
    status = RADNJE[radnja]
    kad = kad or _dt.datetime.now().isoformat(timespec="seconds")
    for c in cs:
        c["status"] = status
        if napomena is not None:
            n = " ".join(str(napomena).split())[:500]
            if n:
                c["napomena_marka"] = n
            else:
                c.pop("napomena_marka", None)
        if radnja == "vrati" and napomena and c.get("napomena_marka"):
            c["vraceno"] = kad
        else:
            c.pop("vraceno", None)
    # isti poredak kao provjeri(): odbačeni na kraj, inače po ocjeni
    def kljuc(c):
        oc = c.get("ocjena")
        h = (c.get("heuristika") or {}).get("ocjena", 0)
        return (c.get("status") == "odbacen", -(oc if isinstance(oc, (int, float)) else -1), -h)
    data["isjecci"].sort(key=kljuc)
    _sigurno_spremi(path_of(proj), data)
    try:
        (proj / "isjecci.txt").write_text(tekst_popisa(data), encoding="utf-8")
    except (KeyError, TypeError, ValueError):
        pass   # nepotpun isječak (ručno upisan) — isjecci.txt osvježi sljedeći `provjeri`
    return data, cs


def cmd_render(proj, sn, a):
    data = load(proj)
    if data is None:
        die(f"nema {DATOTEKA}. Prvo: python isjecci.py {proj} predlozi")
    st = data.get("postavke") or {}
    gr, _ = provjeri(sn, data, st.get("min_s", MIN_S), st.get("max_s", MAX_S))
    gr = [g for g in gr if "ocjen" not in g and "razlog" not in g]  # ocjene nisu nužne za render
    try:
        cs = serija.odaberi_isjecke(data, a.ids or None, find)
        gr += [g.replace("<projekt>", str(proj)) for g in serija.provjeri_spremnost(cs, a.bez_hooka)]
        if a.stil:
            gr += [g for g in serija.provjeri_spremnost([{"id": "--stil", "stil": a.stil}], True)]
    except serija.Greska as e:
        raise sadrzaj.Greska(str(e))
    if gr:
        print(f"Ne mogu renderirati ({len(gr)}):")
        for g in gr:
            print(f"  - {g}")
        return 1
    nije = [c["id"] for c in cs if c.get("status") != "odobren"]
    if nije and not a.kadar:
        print(f"Napomena: {', '.join(nije)} {'nije odobren' if len(nije) == 1 else 'nisu odobreni'} "
              f"(renderiram jer je izričito navedeno)")
    preskoceni = []
    try:
        gotovi = serija.renderiraj(proj, data, cs, brzo=a.brzo, kvaliteta=a.kvaliteta, stil=a.stil, kadar=a.kadar,
                                   oblik=a.format, gotov=None if a.kadar else lambda c: zapisi_render(proj, c),
                                   ponovo=a.ponovo, preskoceni=preskoceni)
    except serija.Greska as e:
        raise sadrzaj.Greska(str(e))
    if a.kadar:
        return 0
    if not gotovi and preskoceni:
        print(f"\nNema ništa novo: {'svi odabrani isječci su' if len(preskoceni) > 1 else 'isječak je'} već "
              f"renderiran{'i' if len(preskoceni) > 1 else ''} i nepromijenjen{'i' if len(preskoceni) > 1 else ''} "
              f"({', '.join(c['id'] for c, _ in preskoceni)}). Za novi render svejedno: render --ponovo")
        for c, res in preskoceni:
            print(f"  {c['id']}  {res['trajanje']:4.0f} s  {Path(res['video']).name}")
        return 0
    pr = serija.pregled(proj, sorted(gotovi + preskoceni, key=lambda x: cs.index(x[0])))
    print(f"\nGotovo {len(gotovi)} {isjecaka(len(gotovi))} u {Path(proj) / serija.MAPA}:")
    for c, res in gotovi:
        print(f"  {c['id']}  {res['trajanje']:4.0f} s  {Path(res['video']).name}")
    if preskoceni:
        print(f"Već gotov{'i' if len(preskoceni) > 1 else ''} i nepromijenjen{'i' if len(preskoceni) > 1 else ''} "
              f"(preskočeno, za novi render: --ponovo):")
        for c, res in preskoceni:
            print(f"  {c['id']}  {res['trajanje']:4.0f} s  {Path(res['video']).name}")
    for u in serija.provjera_trajanja(gotovi, st.get("min_s", MIN_S), st.get("max_s", MAX_S)):
        print(f"Upozorenje: {u}")
    if pr:
        print(f"Pregled (prva sekunda s hookom + sredina svakog isječka): {pr}")
    print("Uz svaki video: .srt (titlovi za YouTube), .fcpxml (DaVinci), .edit.json (što je montirano).")
    print(f"Tekstovi za objavu (Instagram, TikTok, YouTube): python objava.py \"{proj}\" isjecci")
    print(f"Naslovne sličice (najbolji kadar + tekst, 9:16 i 16:9): python naslovna.py \"{proj}\" isjecci")
    return 0


# ---------------------------------------------------------------- M24.2: drugi slušatelj na isječcima
def _zapis_vrijedi(z, c, model):
    return (bool(z) and not z.get("greska") and z.get("model") == model
            and [round(float(x), 2) for x in z.get("isjecak") or []] == [round(float(c["od"]), 2),
                                                                           round(float(c["do"]), 2)])


def oznake_isjecaka_edit(proj, words, spremljeno, cs):
    """Za postojeći edit.json: [(id isječka, odsječak, [blokovi])] za odsječke unutar isječaka s oznakama."""
    import slusatelj
    p = Path(proj) / "edit.json"
    if not p.exists():
        return None
    segs = (load_json(p) or {}).get("odsjecci") or []
    po = slusatelj.po_vremenu(slusatelj.neslaganja_svih_isjecaka(words, spremljeno), words,
                              [(float(s["od"]), float(s["do"])) for s in segs])
    ids = {c["id"] for c in cs}
    out = []
    for n, bl in sorted(po.items()):
        bl = [x for x in bl if x["k"] in ids]
        if bl:
            out.append((bl[0]["k"], segs[n], bl))
    return out


def cmd_slusaj(proj, sn, a):
    """Whisper sluša samo raspone odobrenih (ili navedenih) isječaka; riječi → slusatelj_isjecaka.json, oznake
    `[whisper: „Parakeet” → „whisper”]` u transcript.txt (plan.py) ili ovdje za postojeći edit.json."""
    import slusatelj
    import transcribe
    from common import fmt_time, probe
    if not slusatelj.isjecci_ukljuceni():
        print("Drugi slušatelj na isječcima je isključen (SHOFE_SLUSATELJ_ISJECAKA=0) — titl ide samo po Parakeetu.")
        return 0
    data = load(proj)
    if data is None:
        die(f"nema {DATOTEKA}. Prvo: python isjecci.py {proj} predlozi")
    try:
        cs = serija.odaberi_isjecke(data, a.ids or None, find)
    except serija.Greska as e:
        raise sadrzaj.Greska(str(e))
    cs = [c for c in cs if not je_pjesma(c) and c.get("status") != "odbacen"]
    if not cs:
        print("Nema isječaka govora za slušanje (pjesme nemaju titlova).")
        return 0
    tr = load_json(Path(proj) / "transcript.json")
    motor = ((tr.get("obrada") or {}).get("motor") or "").lower()
    if tr.get("drugi") or motor == "whisper":
        print("Transkript je već whisperov (kratka snimka, reel) — drugi slušatelj je tu Parakeet u transcribe.py; "
              "slusaj nije potreban.")
        return 0
    src = Path(proj) / "source.mp4"
    if not src.exists():
        die(f"nema {src}")
    try:
        trajanje = float((probe(src).get("format") or {}).get("duration") or 0) or None
    except Exception:  # noqa: BLE001
        trajanje = None
    model = a.model or transcribe.ZADANI_MODEL
    spremljeno = slusatelj.ucitaj_isjecke(proj) or {}
    spremljeno.setdefault("isjecci", {})
    novi = [c for c in cs if a.ponovo or not _zapis_vrijedi(spremljeno["isjecci"].get(c["id"]), c, model)]
    if novi:
        rasponi = [slusatelj.raspon_isjecka(c, trajanje=trajanje) for c in novi]
        zvuka = sum(b - x for x, b in rasponi)
        print(f"Drugi slušatelj na isječcima: whisper sluša {len(novi)} {isjecaka(len(novi))} "
              f"({', '.join(c['id'] for c in novi)}; {zvuka:.0f} s zvuka) — Parakeet ostaje u tekstu, whisper daje "
              f"oznake.", flush=True)
        try:
            rez = transcribe.whisper_rasponi(src, rasponi, model_ime=model)
        except RuntimeError as e:
            print(f"Upozorenje: {e}. Titl isječaka ide samo po Parakeetu (bez oznaka [whisper: …]).")
            return 0
        for c, z in zip(novi, rez):
            z.update({"isjecak": [round(float(c["od"]), 3), round(float(c["do"]), 3)], "model": model})
            spremljeno["isjecci"][c["id"]] = z
            if z.get("greska"):
                print(f"  {c['id']}: whisper nije uspio ({z['greska'][:100]})")
            else:
                print(f"  {c['id']}: {z['do'] - z['od']:.0f} s zvuka za {z['sekundi']:.0f} s, "
                      f"{len(z['words'])} riječi", flush=True)
        spremljeno.update({"motor": "whisper", "model": model, "rub": slusatelj.ISJECCI_RUB, "verzija": version()})
        save_json(Path(proj) / slusatelj.ISJECCI_DATOTEKA, spremljeno)
        ukupno = sum(z.get("sekundi") or 0 for z in rez)
        print(f"Whisper na isječcima: {ukupno:.0f} s ukupno ({ukupno / max(1, len(rez)):.0f} s po isječku).")
    else:
        print(f"Whisper je već slušao {', '.join(c['id'] for c in cs)} (iste granice) — --ponovo za novo slušanje.")
    words = sn.words
    nes = [x for x in slusatelj.neslaganja_svih_isjecaka(words, spremljeno) if x["k"] in {c["id"] for c in cs}]
    po_k = {}
    for x in nes:
        po_k[x["k"]] = po_k.get(x["k"], 0) + 1
    print("Mjesta gdje je whisper čuo drukčije od Parakeeta: "
          + ", ".join(f"{c['id']} {po_k.get(c['id'], 0)}" for c in cs))
    ed = oznake_isjecaka_edit(proj, words, spremljeno, cs)
    if ed is None:
        print(f"Sljedeće: python plan.py {proj} --stil podcast — oznake [whisper: …] dođu u transcript.txt uz odsječke "
              f"isječaka (SKILL.md korak 7).")
    elif ed:
        print(f"\nedit.json već postoji — oznake za odsječke isječaka (ispravi \"tekst\" u edit.json, SKILL.md korak 7):")
        for cid, s, bl in ed:
            print(f"  {cid}  #{s.get('id')}  {fmt_time(float(s['od']))[:-3]}  {s.get('tekst', '')}"
                  f"{slusatelj.oznaka(bl, slusatelj.ISJECCI_IME)}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Kandidati za isječke za mreže (isjecci.json)")
    ap.add_argument("projekt")
    ap.add_argument("naredba", nargs="?", default="",
                    help="predlozi | provjeri | popis | novi | dodaj | pjesma | odobri | odbaci | vrati | render | slusaj")
    ap.add_argument("ids", nargs="?", default="", help="za odobri/odbaci/vrati: npr. K1,K3; za pjesma: P1")
    ap.add_argument("--broj", type=int, default=None, help="koliko kandidata (predlozi: 10, novi: 5)")
    ap.add_argument("--min", type=float, default=MIN_S, help="najkraći isječak u sekundama (20)")
    ap.add_argument("--max", type=float, default=MAX_S, help="najdulji isječak u sekundama (60)")
    ap.add_argument("--ponovo", action="store_true",
                    help="predlozi: sve ispočetka (briše ocjene i odabir); render: i isječke koji su već gotovi; "
                         "slusaj: whisper sluša ponovno")
    ap.add_argument("--od", help="dodaj: doslovni citat početka; pjesma: vrijeme snimke (12:40)")
    ap.add_argument("--do", help="dodaj: doslovni citat kraja; pjesma: vrijeme snimke (13:25)")
    ap.add_argument("--pojava", type=int, help="dodaj: koja pojava citata (ako ih ima više)")
    ap.add_argument("--umjesto", help="dodaj: zamijeni granice postojećeg isječka (npr. K3)")
    ap.add_argument("--razlog", help="odbaci/odobri: Markova napomena")
    ap.add_argument("--brzo", action="store_true", help="render: brzi pregled u pola rezolucije")
    ap.add_argument("--kvaliteta", default="dobra", choices=["dobra", "visoka"], help="render: kvaliteta")
    ap.add_argument("--stil", help="render: isti stil za sve isječke u ovom renderu")
    ap.add_argument("--kadar", help="render: samo slike kadrova (sekunde isječka, npr. 1,10)")
    ap.add_argument("--bez-hooka", action="store_true", help="render: dopusti isječke bez hooka")
    ap.add_argument("--model", default=None, help="slusaj: whisper model (zadano large-v3-turbo, kao reel)")
    ap.add_argument("--format", choices=["9:16", "16:9"], default=None,
                    help="render podcasta: 9:16 iz originalnih kamera (zadano) ili 16:9 iz programa")
    a = ap.parse_args()
    proj = Path(a.projekt)
    if not proj.is_dir():
        die(f"nema mape projekta {proj}")
    nar = fold(a.naredba) or ("provjeri" if path_of(proj).exists() else "predlozi")
    alias = {"predlozi": "predlozi", "predlozii": "predlozi", "provjeri": "provjeri", "popis": "popis",
             "novi": "novi", "jos": "novi", "dodaj": "dodaj", "odobri": "odobri", "odbaci": "odbaci",
             "vrati": "vrati", "render": "render", "renderiraj": "render", "napravi": "render",
             "pjesma": "pjesma", "refren": "pjesma", "slusaj": "slusaj", "poslusaj": "slusaj"}
    if nar not in alias:
        die(f"nepoznata naredba '{a.naredba}' (predlozi, provjeri, popis, novi, dodaj, pjesma, odobri, odbaci, vrati, "
            "render, slusaj)")
    a.naredba = alias[nar]
    if a.min < 5 or a.max <= a.min:
        die("--min mora biti barem 5 s, a --max veći od --min")
    if a.broj is None:
        a.broj = 5 if a.naredba == "novi" else 10
    sn = ucitaj(proj)
    try:
        if a.naredba == "predlozi":
            code = cmd_predlozi(proj, sn, a)
        elif a.naredba in ("provjeri", "popis"):
            code = cmd_provjeri(proj, sn, a)
            if a.naredba == "popis":
                code = 0
        elif a.naredba == "novi":
            code = cmd_novi(proj, sn, a)
        elif a.naredba == "dodaj":
            code = cmd_dodaj(proj, sn, a)
        elif a.naredba == "render":
            code = cmd_render(proj, sn, a)
        elif a.naredba == "pjesma":
            code = cmd_pjesma(proj, sn, a)
        elif a.naredba == "slusaj":
            code = cmd_slusaj(proj, sn, a)
        else:
            code = cmd_status(proj, sn, a, {"odobri": "odobren", "odbaci": "odbacen", "vrati": "prijedlog"}[a.naredba])
    except sadrzaj.Greska as e:
        die(str(e))
    sys.exit(code)


if __name__ == "__main__":
    main()
