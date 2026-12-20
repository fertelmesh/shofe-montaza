"""Korak 3: iz transkripta napravi edit.json (odsječci, poštapalice, ponovljeni pokušaji).

  python plan.py shofe_projekt --stil suncani
Piše:
  edit.json       - plan montaže (Claude ga uređuje)
  transcript.txt  - čitljiv transkript s brojevima odsječaka
"""
import argparse
import difflib
import functools
import re
from pathlib import Path

import nastupi as NA
import poluglas
import rjecnik
import slusatelj
import smijeh
from common import (HESITATION, NASTAVAK_STANKA, die, fmt_time, je_nastavak, je_poluglas, list_styles, load_json,
                    norm_word, od_pocetka, save_json, spoji_tekst)
from govornici import load_words, speaker_names

FILLER = re.compile(r"^(e+|ee+m+|m+|mhm|hm+|a+|aa+m+|ovaj+|ono+)$")


# M10.1c: ponovni početak po riječima (ne samo po odsječcima) — na pravom govoru whisper lažni početak i ponovni
# početak često stavi u isti odsječak (bez stanke ≥ 0,3 s) ili ponovni početak krene usred odsječka
RETAKE_MAX_WORDS = 120   # pokušaj (od prvog do ponovnog početka) najviše toliko riječi…
RETAKE_MAX_S = 45.0      # …i sekundi (M16.1c: bilo 40 / 30 — cijela duga rečenica izgovorena dvaput, 50 riječi /
                         # 19 s, nije se ni tražila; dulji prozor na 26 min čistog govora i 10 reelova ne izbaci ništa
                         # novo ni sa 300 riječi / 120 s)
RETAKE_PREFIX = 3        # prvih toliko riječi pokušaja mora se ponoviti (kraći pokušaj: sve njegove riječi)
RETAKE_RATIO = 0.6       # cijeli pokušaj prema početku ponovnog (kao is_retake)
RETAKE_MIN_LETTERS = 6   # ponovljeni početak nije samo „i u", „da je"
RETAKE_CLITIC = 3        # M10.5: spojena riječ — kratka riječ (≤ 3 slova: „je", „se", „li") koju whisper u
                         # jednom čitanju zapiše zasebno, a u drugom spoji s prethodnom („Tanji je" / „Tanije")
# M20.3b: u buci auta whisper isti početak zapiše iskrivljeno i s drugim granicama riječi („da bi sustav" /
# „dapis ustav", „FAA" / „F .A .A.", „Divlja djeca mogu" / „Divja dieća u") pa usporedba po riječima ne vidi
# ponavljanje. Kad po riječima nema pokušaja, usporede se SLOVA (bez razmaka): početak pokušaja i ponovnog
# početka i cijeli pokušaj prema jednako dugom početku ponovnog.
SLOVA_POCETAK = 3        # prva tri slova moraju biti ista (jeftin filtar)
SLOVA_GLAVA = 12         # prvih 12 slova sliči ≥ SLOVA_GLAVA_PRAG („divljadjecam" / „divjadiećaud" 0,67)
SLOVA_GLAVA_PRAG = 0.65
SLOVA_PRAG = 0.70        # cijeli pokušaj prema jednako dugom početku ponovnog (po slovima; po riječima je 0,6)
SLOVA_KRAJ = 0.60        # …i druga polovica pokušaja: barem 60 % njenih slova nađe par u ponovnom (inače je
                         # sličnost samo zajednički početak: „koje dolaze kroz terorizam, koje dolaze kroz …")
SLOVA_MIN = 40           # pokušaj od barem 40 slova i 3 riječi: kratke usporedne fraze u govoru („Poštovani
SLOVA_MIN_RIJECI = 3     # predsjedniče Hrvatskog sabora, poštovani predsjedniče hrvatske Vlade") nisu pokušaji
# M22.2b: Parakeetov pokušaj koji se preklapa s whisperovim produži ga NAPRIJED samo kad je između whisperova i
# Parakeetova ponovnog početka cijeli pokušaj: ≥ 2 riječi i stanka ≥ 0,3 s prije ponovnog početka (na 7 paketa
# pravi drugi pokušaj ima 4–17 riječi i stanku 0,84–1,40 s; pomak granice za jednu riječ nema stanke, ≤ 0,10 s)
DRUGI_NAPRIJED_RIJECI = 2
DRUGI_NAPRIJED_STANKA = 0.30
# M23.4a: stilsko ponavljanje (anadiploza) nije pokušaj — govornik DOVRŠI rečenicu i iduću počne njenim zadnjim
# riječima u drugom obliku („… nego o najmu stana. Najam stana je …”, „… na vaš stav najma stanova. Najam stanova
# je OK …”, Sabor; zapisnik ima oba). find_retakes je „najmu stana.” izbacio kao pokušaj → u titlu i videu
# „nego Najam stana je …”. Potpis: pokušaj od ≤ 3 riječi završi krajem rečenice, počne USRED rečenice (riječ prije
# nije kraj rečenice, isti govornik, stanka ≤ 0,5 s), a prva riječ ponovnog početka nije posve ista (drugi
# padež). Na 1636 pokušaja svih paketa u tests/fixtures potpis imaju samo ta tri mjesta (dvije snimke Sabora);
# pravi pokušaji s istim potpisom bez uvjeta duljine su cijele rečenice (7–14 riječi).
ANADIPLOZA_RIJECI = 3
ANADIPLOZA_STANKA = 0.5
KRAJ_RECENICE = ".!?…"
ZATVARANJE = "\"'”“»«)]"
SLOVA_MAX = 250        # najviše ~35 riječi: dulje ponovljene rečenice nađe usporedba po riječima, a difflib po
                         # slovima je kvadratan (~10 000 riječi: +0,6 s umjesto +1,6 s)


def _slicno(a, b, prag):
    """difflib omjer a i b ≥ prag — prvo jeftine gornje granice (duljina, skup slova), isti rezultat kao ratio()."""
    if 2 * min(len(a), len(b)) < prag * (len(a) + len(b)):
        return False
    m = difflib.SequenceMatcher(None, a, b)
    return m.quick_ratio() >= prag and m.ratio() >= prag


@functools.lru_cache(maxsize=200_000)
def _same_word(a, b):
    """Ista riječ i kad je whisper drugi put zapiše malo drugačije („uključuju"/„vključuju", „22"/„22h")."""
    if not a or not b:
        return False
    if a == b:
        return True
    da, db = re.findall(r"\d+", a), re.findall(r"\d+", b)
    if da or db:                       # broj mora biti isti („22h" = „22", „riječ1" ≠ „riječ8")
        return da == db and (a[0].isdigit() or _slicno(a, b, 0.75))
    if min(len(a), len(b)) < 4:
        return False
    return _slicno(a, b, 0.75)


@functools.lru_cache(maxsize=200_000)
def _spojena(a, b, jedna):
    """M10.5: „a b" i „jedna" su ista riječ, samo ih je whisper jednom zapisao kao dvije („tanji je" / „tanije").
    b je kratka (≤ RETAKE_CLITIC slova, bez broja), a je prava riječ (≥ 4 slova: „sve u" nije „svemu"), a sama a
    nije već ista riječ kao „jedna"."""
    if not (a and b and jedna) or len(b) > RETAKE_CLITIC or len(a) < 4 or any(c.isdigit() for c in a + b + jedna):
        return False
    if _same_word(a, jedna) or len(jedna) < 4:
        return False
    return _slicno(a + b, jedna, 0.8)


def _isti_pocetak(n, i, j, kraj, spojene=False):
    """Počinje li pokušaj na i isto kao ponovni početak na j? → (riječi pokušaja, riječi ponovnog) koje čine prvu
    riječ: (1, 1) ista riječ; uz spojene=True samo (2, 1) pokušaj ima dvije gdje ponovni jednu ili (1, 2) obrnuto;
    None = ne počinje isto. kraj = granica popisa riječi."""
    if not spojene:
        return (1, 1) if _same_word(n[i], n[j]) else None
    if i + 1 < j and _spojena(n[i], n[i + 1], n[j]):
        return 2, 1
    if j + 1 < kraj and _spojena(n[j], n[j + 1], n[i]):
        return 1, 2
    return None


def _lcs(x, y):
    """Duljina najduljeg zajedničkog podniza riječi (s _same_word)."""
    prev = [0] * (len(y) + 1)
    for a in x:
        cur = [0]
        for k, b in enumerate(y):
            cur.append(prev[k] + 1 if _same_word(a, b) else max(prev[k + 1], cur[k]))
        prev = cur
    return prev[-1]


def find_retakes(words):
    """[(i, j)]: riječi i..j-1 su odbačeni pokušaj, na j govornik kreće ispočetka (isti početak, sličan nastavak).

    Za svaku riječ j traži se najbliža ranija i (istog govornika, ≤ 40 riječi i 30 s unatrag) od koje počinje isto:
    prvih RETAKE_PREFIX riječi pokušaja ponovi se na j (dopuštena jedna kriva), a cijeli pokušaj sliči početku
    ponovnog (> 0,6, kao is_retake). Najbliža i: kod tri pokušaja svaki ponovni početak izbaci samo prethodni.
    Riječi iza ponovnog početka ponavljaju riječi iza početka pokušaja — te pomaknute kopije se preskaču.
    M20.3b: kad po riječima nema pokušaja, traži se po slovima (iskrivljen tekst u buci, _najblizi_po_slovima), a
    ponovni početak se pomakne na riječ istu kao prva riječ pokušaja ako je 1–2 riječi dalje (_tocan_pocetak)."""
    n = [norm_word(w["w"]) for w in words]
    slova = _Slova(n)
    out = []
    for j in range(1, len(words)):
        if not n[j]:
            continue
        # prvo ista prva riječ; tek ako takvog pokušaja nema, spojena (M10.5) — inače bi bliži krivi spoj
        # („svemu" / „sve u") prestigao pravi raniji početak
        i = _najblizi_pokusaj(words, n, j)
        if i is None:
            i = _najblizi_pokusaj(words, n, j, spojene=True)
        if i is None:
            i = _najblizi_po_slovima(words, n, j, slova)
        # pomaknuta kopija već nađenog (riječ iza ponovnog početka ponavlja riječ iza početka pokušaja)
        if i is not None and not any(i0 <= i < j0 for i0, j0 in out):
            jj = _tocan_pocetak(words, n, i, j)
            if not anadiploza(words, n, i, jj):      # M23.4a: kraj rečenice ponovljen u idućoj nije pokušaj
                out.append((i, jj))
            continue
        # M21.3: raniji pokušaj iza kojeg je već nađen kraći srednji pokušaj
        if i is None and out:
            ij = _prije_srednjeg(words, n, j, out)
            if ij:
                out.append(ij)
    return out


def _kraj_recenice(w):
    return str(w).rstrip(ZATVARANJE)[-1:] in KRAJ_RECENICE


def anadiploza(words, n=None, i=0, j=0):
    """M23.4a: je li „pokušaj” i..j-1 zapravo kraj dovršene rečenice koju iduća (na j) namjerno ponovi u drugom
    obliku (anadiploza: „… nego o najmu stana. Najam stana je …”)? Tada to nije ponovljeni pokušaj."""
    if n is None:
        n = [norm_word(w["w"]) for w in words]
    if i <= 0 or j <= i or j >= len(words):
        return False
    rijeci = [k for k in range(i, j) if n[k]]
    if not 1 <= len(rijeci) <= ANADIPLOZA_RIJECI or not _kraj_recenice(words[j - 1]["w"]):
        return False
    prije = words[i - 1]
    if (prije.get("g") != words[i].get("g") or not n[i - 1] or _kraj_recenice(prije["w"])
            or str(prije["w"]).rstrip(ZATVARANJE)[-1:] in ":;"
            or words[i]["s"] - prije["e"] > ANADIPLOZA_STANKA):
        return False
    return n[i] != n[j]


def _indeks_u_vremenu(words, t):
    """Prva whisperova riječ čija je sredina na ili iza t (len(words) ako je nema)."""
    for k, w in enumerate(words):
        if (w["s"] + w["e"]) / 2 >= t:
            return k
    return len(words)


def pokusaji_drugog(words, drugi, retakes):
    """M22.2b: ponovljeni pokušaji koje vidi samo drugi slušatelj. U jakoj buci (5 dB) whisper pokušaj i ponovni
    početak zapiše toliko različito da ga find_retakes ne vidi ni po slovima, a Parakeet na istom zvuku (drukčije
    greške) ga vidi — i obrnuto. find_retakes na Parakeetovim riječima; svaki njegov pokušaj (pi, pj) prenese se
    u whisperove indekse po vremenu (prva riječ čija je sredina iza početka Parakeetove riječi). Uzme se samo
    pokušaj koji ne dira nijedan već nađen po whisperu, ima barem jednu whisperovu riječ i isti govornik na oba
    kraja. → [(i, j)] u whisperovim indeksima, poredani."""
    if not drugi or len(drugi) < 3 or not words:
        return []
    dw = [w for w in drugi if norm_word(w.get("w", ""))]
    nova = []
    for pi, pj in find_retakes(dw):
        i = _indeks_u_vremenu(words, dw[pi]["s"])
        j = _indeks_u_vremenu(words, dw[pj]["s"])
        if not (0 <= i < j < len(words)) or words[i].get("g") != words[j].get("g"):
            continue
        preklop = [(i0, j0) for i0, j0 in list(retakes) + nova if i < j0 and i0 < j]
        if not preklop:
            nova.append((i, j))
            continue
        # whisper je našao isti pokušaj, ali s drukčijim rubovima: dodaj samo ono što Parakeet vidi više
        k = max(j0 for _i0, j0 in preklop)
        if (j - k >= DRUGI_NAPRIJED_RIJECI and words[j]["s"] - words[j - 1]["e"] >= DRUGI_NAPRIJED_STANKA
                and words[k].get("g") == words[j].get("g")):
            nova.append((k, j))      # još jedan pokušaj iza whisperova ponovnog početka (dva lažna početka)
        k0 = min(i0 for i0, _j0 in preklop)
        if i < k0:
            nova.append((i, k0))     # whisper je pokušaj počeo kasnije (u buci nije čuo prve riječi)
    return sorted(nova)


def _prije_srednjeg(words, n, j, out):
    """M21.3: „Ako znate neki romanski jezik, | naravno ako znate neki, | naravno ako znate neki romanski jezik,
    lakše …” — prvi pokušaj ponovi se tek u zadnjem uzimanju, a između je kraći srednji pokušaj (već nađen i
    izbačen). Usporedba po riječima do j ga uključi pa cijeli prvi pokušaj ne sliči ponovnom početku. Zato: za
    pokušaj (i2, j2) čiji je ponovni početak j2 na j ili 1–2 riječi prije, traži se raniji pokušaj koji završava
    na i2 i ponovi se od j2 (ili riječ-dvije dalje, do j: „Ako znate …” se ponovi od „ako” iza „naravno”) —
    usporedba kao po riječima, ali bez riječi srednjeg pokušaja. → (i, i2) ili None."""
    for i2, j2 in out:
        if not (0 <= j - j2 <= 2) or i2 < 1:
            continue
        for jj in range(j2, j + 1):
            i = _najblizi_pokusaj(words, n, jj, kraj_pokusaja=i2)
            if i is not None and i < i2 and not any(i0 <= i < j0 for i0, j0 in out):
                return i, i2
    return None


def _tocan_pocetak(words, n, i, j):
    """M20.3b: prva riječ ponovnog početka samo SLIČI prvoj riječi pokušaja („prašina." / „Površina"), a riječ ili
    dvije dalje je ista → ponovni početak je tamo (inače kraj pokušaja ostane u videu ispred ponovnog početka)."""
    if n[j] == n[i]:
        return j
    for d in (1, 2):
        k = j + d
        if k < len(n) and n[k] == n[i] and _najblizi_pokusaj(words, n, k) == i:
            return k
    return j


class _Slova:
    """M20.3b: sve riječi spojene u jedan niz slova + početak svake riječi u njemu (pokušaj = isječak niza)."""

    def __init__(self, n):
        self.niz = "".join(n)
        self.od = [0]
        for x in n:
            self.od.append(self.od[-1] + len(x))

    def izmedu(self, a, b):
        return self.niz[self.od[a]:self.od[b]]

    def od_rijeci(self, a, duljina):
        return self.niz[self.od[a]:self.od[a] + duljina]


def _najblizi_po_slovima(words, n, j, slova):
    """M20.3b: najbliža ranija riječ i od koje pokušaj po SLOVIMA (bez razmaka) sliči početku ponovnog na j —
    za iskrivljen tekst u buci gdje whisper iste glasove zapiše s drugim granicama riječi. Isti prozor i govornik
    kao po riječima; pokušaj ≥ SLOVA_MIN slova i SLOVA_MIN_RIJECI riječi; prva 3 slova ista, prvih 12 ≥ 0,65;
    cijeli pokušaj prema jednako dugom početku ponovnog ≥ 0,70 i druga polovica pokušaja ≥ 60 % uparena."""
    if not n[j]:
        return None
    glava = slova.od_rijeci(j, SLOVA_GLAVA)
    rijeci = 0
    for i in range(j - 1, max(-1, j - RETAKE_MAX_WORDS - 1), -1):
        if words[j]["s"] - words[i]["s"] > RETAKE_MAX_S or words[i].get("g") != words[j].get("g"):
            return None
        if not n[i]:
            continue
        rijeci += 1
        duljina = slova.od[j] - slova.od[i]
        if duljina > SLOVA_MAX:
            return None
        if rijeci < SLOVA_MIN_RIJECI or duljina < SLOVA_MIN or not glava.startswith(n[i][:SLOVA_POCETAK]):
            continue
        att = slova.izmedu(i, j)
        if att[:SLOVA_POCETAK] != glava[:SLOVA_POCETAK]:      # prva riječ kraća od 3 slova
            continue
        if not _slicno_slova(att[:SLOVA_GLAVA], glava, SLOVA_GLAVA_PRAG):
            continue
        rep = slova.od_rijeci(j, duljina)
        if len(rep) < duljina:           # ponovni početak kraći od pokušaja (kraj snimke): nije ponovljeno
            continue
        if re.findall(r"\d+", att) != re.findall(r"\d+", rep):   # brojevi moraju biti isti (kao _same_word)
            continue
        if _slicno_slova(att, rep, SLOVA_PRAG) and _kraj_slican(att, rep):
            return i
    return None


def _kraj_slican(att, rep):
    """Koliko slova druge polovice pokušaja difflib upari s ponovnim početkom ≥ SLOVA_KRAJ."""
    pola = len(att) // 2
    m = difflib.SequenceMatcher(None, att, rep, autojunk=False)
    upareno = sum(max(0, min(a + k, len(att)) - max(a, pola)) for a, _b, k in m.get_matching_blocks())
    return upareno >= SLOVA_KRAJ * (len(att) - pola)


def _slicno_slova(a, b, prag):
    """difflib omjer nizova slova ≥ prag, bez autojunka (u dugom nizu bi česta slova postala „smeće")."""
    if 2 * min(len(a), len(b)) < prag * (len(a) + len(b)):
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.quick_ratio() >= prag and m.ratio() >= prag


def _najblizi_pokusaj(words, n, j, spojene=False, kraj_pokusaja=None):
    """Najbliža ranija riječ i od koje počinje pokušaj koji se ponovno počinje na j (uvjeti iz find_retakes).
    M21.3: kraj_pokusaja = pokušaj završava tu (ne na j: između je srednji pokušaj, _prije_srednjeg)."""
    kraj = j if kraj_pokusaja is None else kraj_pokusaja
    for i in range(kraj - 1, max(-1, j - RETAKE_MAX_WORDS - 1), -1):
        if words[j]["s"] - words[i]["s"] > RETAKE_MAX_S or words[i].get("g") != words[j].get("g"):
            return None
        poc = _isti_pocetak(n, i, j, len(n), spojene)
        if not poc:
            continue
        a1, r1 = poc   # spojena riječ (M10.5): obje strane počnu istom „jednom" riječi
        att = [n[j] if a1 == 2 else n[i]] + [x for x in n[i + a1:kraj] if x]
        rep = [n[i] if r1 == 2 else n[j]] + [x for x in n[j + r1:j + r1 + len(att) + 1] if x]
        if len(att) < 2 or len(rep) < 2:
            continue
        k = min(RETAKE_PREFIX, len(att))
        head = _lcs(att[:k + 1], rep[:k + 1])
        if head < k or (k == len(att) and _lcs(att, rep[:k]) < k):
            continue
        if sum(len(x) for x in att[:k]) < RETAKE_MIN_LETTERS:
            continue
        if 2 * _lcs(att, rep) / (len(att) + len(rep)) <= RETAKE_RATIO:
            continue
        return i
    return None


def split_segments(words, gap=0.30, max_words=14, retakes=True):
    """Riječi → odsječci (popisi indeksa); retakes: True = izračunaj, False = bez, popis = već izračunati. Novi odsječak: stanka > gap, kraj rečenice, drugi govornik, previše
    riječi; i (M10.1c) na početku i kraju svakog ponovljenog pokušaja (find_retakes), da ga plan.py može
    izbaciti bez ponovnog početka. analyze.py i stilovi.py zovu istu funkciju → isti brojevi odsječaka."""
    cuts = set()
    for i, j in (find_retakes(words) if retakes is True else retakes or []):
        cuts.update((i, j))
    segs, cur = [], []
    for i, w in enumerate(words):
        if cur:
            prev = words[i - 1]
            pause = w["s"] - prev["e"]
            sentence_end = prev["w"][-1:] in ".!?" and pause > 0.15
            new_speaker = w.get("g") != prev.get("g")  # odsječak nikad ne prelazi na drugog govornika
            # M11.1c: „6" | „,5." u dva odsječka (stari transkripti) — nastavak riječi ostaje uz nju
            nastavak = je_nastavak(prev["w"], w["w"]) and pause <= NASTAVAK_STANKA
            if new_speaker or (not nastavak and (pause > gap or sentence_end or len(cur) >= max_words or i in cuts)):
                segs.append(cur)
                cur = []
        cur.append(i)
    if cur:
        segs.append(cur)
    return segs


def is_retake(a, b):
    """a = raniji odsječak, b = kasniji. True ako je a vjerojatno odbačeni pokušaj."""
    if len(a) < 2 or len(b) < 2:
        return False
    k = min(len(a), len(b), 4)
    if a[:2] != b[:2] and difflib.SequenceMatcher(None, a[:k], b[:k]).ratio() < 0.75:
        return False
    return difflib.SequenceMatcher(None, a, b[: len(a) + 2]).ratio() > 0.6


def _odsjecak_rijec(n):
    """1 odsječak, 2–4 odsječka, 5+ odsječaka (11–14 odsječaka)."""
    if n % 10 == 1 and n % 100 != 11:
        return "odsječak"
    return "odsječka" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "odsječaka"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("--stil", default="suncani", help="|".join(list_styles()))
    ap.add_argument("--pauza", type=float, default=0.30, help="pauza (s) nakon koje počinje novi odsječak")
    ap.add_argument("--prepisi", action="store_true", help="prepiši postojeći edit.json")
    ap.add_argument("--bez-rjecnika", action="store_true", help="ne primjenjuj naučene ispravke iz rječnika")
    ap.add_argument("--bez-poluglasova", action="store_true",
                    help="ne traži poluglasove („eee”) iz zvuka (M17.2b; isto SHOFE_POLUGLASOVI=0)")
    a = ap.parse_args()

    proj = Path(a.projekt)
    tr = proj / "transcript.json"
    if not tr.exists():
        die("nema transcript.json. Prvo pokreni transcribe.py")
    if (proj / "edit.json").exists() and not a.prepisi:
        die("edit.json već postoji (dodaj --prepisi da ga napraviš ispočetka)")
    words = load_words(proj)  # s govornicima ("g") ako postoji govornici.json
    names = speaker_names(proj)
    if not words:
        die("transkript je prazan: u videu nema prepoznatog govora")

    retakes = find_retakes(words)
    drugi = slusatelj.iz_transkripta(load_json(tr))
    po_drugom_pok = pokusaji_drugog(words, drugi, retakes) if slusatelj.drugi_pokusaji() else []
    retakes = sorted(retakes + po_drugom_pok)
    groups = split_segments(words, a.pauza, retakes=retakes)
    normed = [[norm_word(words[i]["w"]) for i in g] for g in groups]
    first = {g[0]: n for n, g in enumerate(groups)}
    retake_of = {}  # odsječak → odsječak s ponovnim početkom (po riječima)
    samo_drugi = set()   # M22.2b: odsječci koje je izbacio samo pokušaj iz Parakeetovih riječi
    for i, j in retakes:
        for n, g in enumerate(groups):
            if g[0] >= i and g[-1] < j and j in first:
                if n not in retake_of and (i, j) in po_drugom_pok:
                    samo_drugi.add(n)
                retake_of.setdefault(n, first[j])
    segs = []
    for n, g in enumerate(groups):
        toks = [words[i]["w"] for i in g]
        seg = {
            "id": n + 1,
            "od": words[g[0]]["s"],
            "do": words[g[-1]]["e"],
            "tekst": spoji_tekst(toks),  # M11.1c: „SAD -a" → „SAD-a" (stari transkripti)
            "zadrzi": True,
        }
        if words[g[0]].get("g"):
            seg["govornik"] = words[g[0]]["g"]
        prev = lambda i: words[i - 1]["w"] if i > 0 else ""   # noqa: E731
        hes = sorted({words[i]["w"] for i in g if je_poluglas(words[i]["w"], prev(i))})
        if hes:
            seg["izbaci"] = hes
        # „35 mm" / „100 m" (jedinica iza broja) ili „M." nije poluglas, pa ni odsječak nije „samo poštapalica"
        jedinica = any(HESITATION.match(normed[n][k]) and not je_poluglas(words[i]["w"], prev(i))
                       for k, i in enumerate(g))
        if not jedinica and all(FILLER.match(x) for x in normed[n] if x):
            seg["zadrzi"] = False
            seg["napomena"] = "samo poštapalica (auto)"
        elif n in retake_of:
            seg["zadrzi"] = False
            seg["napomena"] = (f"ponovljeno u #{retake_of[n] + 1}? (auto"
                               + (", čuo Parakeet)" if n in samo_drugi else ")"))
        else:
            for m in range(n + 1, min(n + 3, len(groups))):
                if is_retake(normed[n], normed[m]):
                    seg["zadrzi"] = False
                    seg["napomena"] = f"ponovljeno u #{m + 1}? (auto)"
                    break
        segs.append(seg)

    edit = {
        "stil": a.stil,
        "hook": "",
        "hook_trajanje": 3.0,
        "naglasi": [],
        "boja": None,
        "velicina_titlova": 1.0,
        "pozicija_titlova": None,
        "velika_slova": None,
        "zoom": None,
        "boja_slike": None,
        "glazba": None,
        "glazba_glasnoca": -20,
        "brzina": 1.0,
        "traka_napretka": None,
        "titlovi": True,
        "odsjecci": segs,
    }
    smijeh.dopuni_edit(proj, edit)   # M16.3c: smijeh iz analiza.json ostaje iza poante (render ga ne reže kao pauzu)
    # M17.2b: „eee" iz zvuka; M18.1c: granica kaskade zna koliko plan.py već radi
    n_pol = None if a.bez_poluglasova else poluglas.dopuni_edit(proj, edit, words, plan_s=od_pocetka())
    fixed = [] if a.bez_rjecnika else rjecnik.apply_edit(edit)
    songs = NA.active(NA.load(proj))
    if songs:
        NA.apply_to_edit(edit, NA.load(proj))
    save_json(proj / "edit.json", edit)

    # M17.3b: drugi slušatelj (Parakeet na istom zvuku, transcript.json "drugi") → gdje ne čuju isto
    po_drugom = slusatelj.po_odsjeccima(slusatelj.neslaganja(words, drugi), groups) if drugi else {}
    # M24.2: whisper na rasponima isječaka epizode (isjecci.py slusaj) → oznake [whisper: „Parakeet” → „whisper”]
    sl_isj = slusatelj.ucitaj_isjecke(proj) if not drugi and slusatelj.isjecci_ukljuceni() else None
    po_isj = (slusatelj.po_vremenu(slusatelj.neslaganja_svih_isjecaka(words, sl_isj), words,
                                   [(s["od"], s["do"]) for s in segs]) if sl_isj else {})

    lines = []
    pending = list(songs)
    for n_seg, (s, g) in enumerate(zip(segs, groups)):
        while pending and pending[0]["od"] <= s["od"] + 0.01:
            n = pending.pop(0)
            lines.append(f" ♪  {n['id']}  {fmt_time(n['od'])}-{fmt_time(n['do'])}  PJESMA"
                         + (f" „{n['naziv']}“" if n.get("naziv") else "") + " — ide cijela, ne reže se (nastupi.py)")
        unsure = [words[i]["w"] for i in g if words[i].get("p", 1) < 0.5]
        mark = "   " if s["zadrzi"] else " X "
        who = f"{names.get(s['govornik']) or s['govornik']}: " if s.get("govornik") else ""
        line = f"{mark}#{s['id']:<3} {fmt_time(s['od'])}-{fmt_time(s['do'])}  {who}{s['tekst']}"
        if s.get("napomena"):
            line += f"   <- {s['napomena']}"
        if unsure:
            line += f"   [nesigurno: {', '.join(unsure)}]"
        line += slusatelj.oznaka(po_drugom.get(n_seg))
        line += slusatelj.oznaka(po_isj.get(n_seg), slusatelj.ISJECCI_IME)
        line += slusatelj.oznaka_samo_drugi([words[i] for i in g])   # M20.3a: whisper ih nije zapisao
        if s.get("rjecnik"):
            line += f"   [rječnik: {', '.join(x['u'] for x in s['rjecnik'])}]"
        song = next((n for n in songs if n["od"] <= (s["od"] + s["do"]) / 2 < n["do"]), None)
        if song:
            line += f"   [u pjesmi {song['id']}]"
        lines.append(line)
    for n in pending:
        lines.append(f" ♪  {n['id']}  {fmt_time(n['od'])}-{fmt_time(n['do'])}  PJESMA — ide cijela, ne reže se")
    (proj / "transcript.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    dropped = sum(not s["zadrzi"] for s in segs)
    kept = sum(s["do"] - s["od"] for s in segs if s["zadrzi"])
    print("\n".join(lines))
    if fixed:
        n = sum(len(s.get("rjecnik", [])) for s in segs)
        uniq = sorted({x["u"] for s in segs for x in s.get("rjecnik", [])})
        print(f"\nRječnik ispravio {n} {'riječ' if n == 1 else 'riječi'}: {', '.join(uniq)}"
              f" (python rjecnik.py popis; pogrešan ispravak samo vrati u tekstu)")
    print(f"\n{len(segs)} odsječaka, {dropped} označeno za izbacivanje, ~{kept:.1f}s govora ostaje.")
    if edit.get("smijeh"):
        print(f"Smijeh iz zvuka ({len(edit['smijeh'])}): ostaje iza rečenice koju prati (do {smijeh.REP_MAX:g} s), "
              f"ne reže se kao pauza — edit.json \"smijeh\" (\"zadrzi\": false = ipak izreži)")
    if n_pol:
        rez = [z for z in edit["poluglasovi"] if z.get("zadrzi") is not True]
        oznaka = {"veliki": ", veliki model", "kaskada": ", kaskada malog i velikog modela"}.get(
            edit.get("poluglasovi_model"), "")
        print(f"Poluglasovi iz zvuka ({n_pol}, ~{sum(z['do'] - z['od'] for z in rez):.1f}s{oznaka}): "
              f"izrežu se i usred riječi koju je transkripcija razvukla preko „eee” — edit.json \"poluglasovi\" "
              f"(\"zadrzi\": true = ostavi)")
        pr = edit.get("poluglasovi_proracun")
        if isinstance(pr, dict) and pr.get("preskoceno_mjesta"):
            print(f"  veliki model stigao do {100 * float(pr.get('obradeno') or 0):.0f} % posla (granica do cilja "
                  f"prvog prijedloga); {pr['preskoceno_mjesta']} najmanje vjerojatnih mjesta odlučio mali model")
        va = edit.get("poluglasovi_vaznost")
        if (isinstance(va, dict) and va.get("preskoceno_mjesta")
                and not (isinstance(pr, dict) and pr.get("preskoceno_mjesta"))):
            print(f"  veliki model na najvjerojatnijim mjestima (do {100 * float(va.get('udio') or 0):.0f} % posla); "
                  f"{va['preskoceno_mjesta']} od {va.get('mjesta')} najmanje vjerojatnih odlučio mali model "
                  f"(SHOFE_POLUGLAS_UDIO=100 = sva mjesta velikim)")
        ost = len(edit["poluglasovi"]) - len(rez)
        if ost:
            print(f"  {ost} ostaje (izrezao bi pola kratke riječi: \"zastita\": \"rijec\"; \"zadrzi\": false = ipak reži)")
    n_pd = sum("čuo Parakeet)" in (s.get("napomena") or "") for s in segs)
    if n_pd:
        print(f"Ponovljeni pokušaji koje je u Parakeetovim riječima vidio samo drugi slušatelj: {n_pd} "
              f"{_odsjecak_rijec(n_pd)} — „(auto, čuo Parakeet)” "
              f"u transcript.txt (SHOFE_DRUGI_POKUSAJI=0 isključi)")
    samo = sum(w.get("izvor") == "parakeet" for w in words)
    if samo:
        print(f"Riječi koje je čuo samo Parakeet (whisper tu nije zapisao ništa): {samo} — [čuo samo Parakeet: …] "
              f"u transcript.txt (SKILL.md korak 7)")
    if drugi:
        n_dr = sum(len(v) for v in po_drugom.values())
        print(f"Drugi slušatelj (Parakeet): {n_dr} {'mjesto' if n_dr % 10 == 1 and n_dr % 100 != 11 else 'mjesta'} "
              f"gdje je čuo drukčije od whispera — [Parakeet: …] u transcript.txt (SKILL.md korak 7)")
    if sl_isj:
        n_is = sum(len(v) for v in po_isj.values())
        ids = ", ".join(sorted((sl_isj.get("isjecci") or {}), key=lambda k: (len(k), k)))
        print(f"Drugi slušatelj na isječcima ({ids}): {n_is} {'mjesto' if n_is % 10 == 1 and n_is % 100 != 11 else 'mjesta'}"
              f" gdje je whisper čuo drukčije od Parakeeta — [whisper: …] u transcript.txt (SKILL.md korak 7)")
    if songs:
        print(f"Pjesme ({len(songs)}) idu cijele, bez titlova: {', '.join(n['id'] for n in songs)} (nastupi.py popis)")
    elif (proj / "rezija.json").exists() and not (proj / "nastupi.json").exists():
        print(f"Podcast: ako u epizodi svira bend, prvo python nastupi.py {proj.name} (pjesme se onda ne režu)")
    print(f"Pregledaj {proj / 'edit.json'}, zatim: python render.py {proj}")


if __name__ == "__main__":
    main()
