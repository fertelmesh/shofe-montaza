"""Poluglasovi („eee", „mmm") iz ZVUKA (M17.2b) — za montažu.

  python poluglas.py shofe_projekt        → ispiše nađene poluglasove (plan.py ih upiše u edit.json "poluglasovi")

Whisper poluglas gotovo nikad ne zapiše: riječ uz njega razvuče preko „eee" (u Saboru 9 od 10 poluglasova ostane
u videu tako, M17.2a2), pa ga rez po riječima ne može maknuti. Ovdje ga traži mali klasifikator po okvirima od
20 ms: log-mel (32 pojasa) u okolini ±0,24 s normiran na cijelu snimku, mirnoća spektra, glasnoća i — najjači
znak — koliko je riječ u kojoj okvir stoji dulja nego što bi po broju slova trebala biti (razvučena riječ).
Učen na referenci `classla/wav2vecbert2-filledPause` (Apache-2.0) na govorima iz Hrvatskog sabora (ParlaSpeech-HR 2.0,
CLARIN.SI, CC BY-SA 4.0 — samo značajke za učenje, snimke se ne isporučuju)
(tests/uci_poluglas.py; ODLUKE.md 2026-12-11 M17.2b, M17.2c). Težine: models/poluglas.npz (47 kB, numpy); od 0.99.30
model nosi i svoj prag histereze (`prag` / `nastavak`, izabran unakrsnom provjerom po datotekama Sabora).
Od 0.99.31 (M17.2d) model ima i **drugi stupanj** (ključevi `D_…`): mali MLP koji gleda vjerojatnosti prvog
stupnja ±1 s oko okvira (dulji kontekst: gdje „eee” počinje i završava, je li sam ili usred riječi), mirnoću
spektra, glasnoću i riječi / stanke oko okvira. Prag modela vrijedi za konačnu vjerojatnost.
M17.2d2: prvi stupanj može biti i **1-D konvolucija** po vremenu (ključevi `C_…`, numpy `konv1d`; uči se torchom
u tests/uci_poluglas.py `--konv`) nad istim značajkama po okviru (`kanali`). Model bez `C_…` radi kao prije.
Od 0.99.32 (M17.2e, buka auta za Sunčani4M) model je učen i na istim govorima s bukom auta. Model s ključem
`cisti` računao bi na ulazu bez buke (`bez_buke`: razina okvira samo iz govornog pojasa ~470–4500 Hz, podloga
buke po mel pojasu oduzeta u snazi) — isprobano, s dovoljno bučnih podataka isto kao bez, pa ga isporučeni
model ne traži (ODLUKE.md M17.2e1).

M17.2d2e: kad je **veliki model** preuzet (`doctor.py --preuzmi poluglas`, `poluglas_bert.py`: w2v-BERT, onaj
kojim se mjeri), snimka kraća od 5 min (reel) ide kroz njega umjesto kroz mali model; dulja (epizoda: ~15 s po
minuti bi bilo 15 min za sat) ostaje na malom. `SHOFE_POLUGLAS_VELIKI=0` = nikad, `=1` = i za dugu snimku.
Ako veliki ne radi (nema onnxruntimea, pokvarena datoteka), ide mali i ispiše zašto. Nađeni poluglas koji bi
izrezao pola „normalne” (nerazvučene) riječi velikim modelom se ne baca nego upiše sa `"zadrzi": true` i
`"zastita": "rijec"` (vidi se u edit.json, može se uključiti).
M17.2d2g: **kaskada** za dugu snimku (`SHOFE_POLUGLAS_VELIKI=kaskada`): mali model nađe svako mjesto s ikakvim
tragom poluglasa (p ≥ 0,02, ±1 s), veliki pogleda samo prozore oko njih (`poluglas_bert.prozori_oko`) i odluči.
Simulacija na Saboru 60 (Parakeet, 32 min): ~88 % poluglasova koje bi veliki našao na cijeloj snimci, uz ⅓–½
njegova posla (ODLUKE.md M17.2d2g). Zasad samo na zahtjev, dok CI ne izmjeri stvarno trajanje i „čuje se”.

edit.json "poluglasovi": [{"od", "do", "p"}] — render.py izreže te dijelove i usred riječi (riječ ostaje u titlu);
"zadrzi": true = ipak ostavi (ne reži). edit.json "poluglasovi_model": "mali" | "veliki" | "kaskada",
"poluglasovi_s" (koliko je trajao veliki model, M17.2d2f), "poluglasovi_udio" (kaskada: dio posla cijele snimke). SHOFE_POLUGLASOVI=0
isključi.

M18.1b: zadana kaskada ide **po važnosti** (mjesta s najvećim p malog modela prva) i stane kad potroši
**preostalo vrijeme do cilja** „prvi prijedlog montaže za 60 min ≤ 20 min”: granica = 20 s po minuti zvuka − koliko
je karta već trajala (transcript.json obrada.sekundi + govornici.json trajanje_s + nastupi.json / analiza.json
obrada_s), barem 3 s po minuti. Mjesta do kojih veliki model nije stigao odlučuje mali model (u edit.json
`"model": "mali"`), pa se na sporom računalu gubi samo dio najmanje vjerojatnih mjesta, a ne cijeli veliki model
(do 0.99.40: procjena preko granice → mali model na cijeloj snimci). `SHOFE_POLUGLAS_PRORACUN` = stalna granica
u s po minuti zvuka (0 / „bez” = bez granice). edit.json "poluglasovi_proracun" (samo kad je nešto preskočeno):
granica, karta, obrađeni dio posla, preskočena mjesta.

M18.1c (0.99.42): granica oduzima i ono što je plan.py već radio (`plan_s`: dekodiranje, mali model) i rezervu
za ostatak plan.py (REZERVA_PLAN), a karta se čita iz `ukupno_s` (cijeli korak od pokretanja Pythona, s
učitavanjem modela). Na zahtjev (SHOFE_POLUGLAS_UDIO=brzo / 60 / 0,5) kaskada radi samo dio posla po važnosti
i kad ima vremena, ostatak mjesta odlučuje mali model; edit.json "poluglasovi_vaznost" {udio, mjesta,
preskoceno_mjesta}. Zadano nije: u videu se tad čuje 9 / 64 poluglasa umjesto 7 / 64 (#216).
"""
import math
import os
import re
import sys
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

SR = 16000
OKVIR = 0.02                 # s po okviru (kao referentni model)
WIN = 400                    # prozor 25 ms
N_FFT = 512
N_MEL = 32
KONTEKST = (-12, -8, -5, -3, -1, 0, 1, 3, 5, 8, 12)   # okviri oko trenutnog (±0,24 s)
GLASNOCA = (-10, -5, 0, 5, 10)
MIRNOCA = (3, 7, 15)         # okviri za usrednjenu promjenu spektra
PRAG = 0.5                   # poluglas počinje kad je vjerojatnost ≥ PRAG…
NASTAVAK = 0.3               # …i traje dok je ≥ NASTAVAK
NAJKRACI = 0.12              # s: kraći komad se ne reže (rub reza ionako ostavi ~0,1 s)
SPOJI = 0.06                 # s: kraće rupe između dva komada se spajaju
ZASTITA_VISAK = 0.15         # s: riječ razvučena manje od toga je „normalna"…
ZASTITA_UDIO = 0.5           # …i poluglas koji bi izrezao barem toliko od nje se ne reže (M17.2b: lažnih riječi 9 → 2)
KOMAD = 20000                # okvira odjednom (memorija)
# M17.2d — drugi stupanj: vjerojatnosti prvog na ovim pomacima (okviri) i pomični prosjeci, + mirnoća na
# dužim prozorima, nemir mela ±0,2 s, glasnoća, riječ okvira i susjedne riječi / stanke
D_POMACI = tuple(range(-50, 51, 5))      # ±1 s
D_PROSJECI = (11, 25, 51)
MIRNOCA2 = (31, 51)
NEMIR = 21
STANKA_MAX = 2.0             # s: udaljenost do susjedne riječi se reže na ovo
MODEL = Path(__file__).resolve().parent.parent / "models" / "poluglas.npz"
# M17.2e: buka (auto) — razina okvira samo iz govornog pojasa (bez brujanja motora) i podloga buke po mel pojasu
# (BUKA_PERCENTIL snage u pomičnom prozoru) oduzeta u snazi: max(P − oduzmi·N, BUKA_POD·N). Model s ključem
# `cisti` (= 1; `oduzmi` = faktor) to traži; stari model bez njega radi kao prije.
BUKA_PERCENTIL = 10
BUKA_PROZOR = 500            # okvira (10 s) — podloga prati promjenu buke (ubrzanje, prozor)
BUKA_ODUZMI = 1.0
BUKA_POD = 0.1
GOVOR_POJASI = slice(5, 26)  # mel pojasi ~300–4500 Hz: razina okvira bez brujanja motora


VELIKI_DO = 300.0            # s: veliki model (w2v-BERT) za snimke kraće od toga (= transcribe.PARAKEET_OD, reel)
KASKADA_PRAG = 0.02          # M17.2d2g: kandidat za veliki model = okvir s p malog modela ≥ ovo…
KASKADA_RUB = 1.0            # …± toliko s (jezgra prozora; prozor ima još poluglas_bert.RUB konteksta)
# M17.2d2g2 / M18.1b: zadano (auto) duga snimka ide kaskadom kad je veliki model preuzet — po važnosti, dok ne
# potroši granicu (preostalo vrijeme do cilja prvog prijedloga); ostatak mjesta odlučuje mali model.
PRORACUN = 20.0              # s po minuti zvuka: gornja granica kaskade (CI: 5–7 s / min na brzom, ~10 na sporom)
CILJ_PRIJEDLOGA = 20.0       # s po minuti zvuka: karta + plan.py za 60 min ≤ 20 min (M18.1)
PRORACUN_DONJI = 3.0         # s po minuti zvuka: i kad je karta pojela cilj, najvjerojatnija mjesta dobiju veliki
REZERVA_PLAN = 0.15          # s po minuti zvuka: plan.py nakon kaskade (odluke, rječnik, transcript.txt; CI ~1–2 s / 17 min)
# M18.1c: SHOFE_POLUGLAS_UDIO=brzo → kaskada radi samo ovaj dio posla po važnosti, ostatak mjesta odluči mali model.
# Simulacija (Sabor 60, 32 min): 100 % → 56 / 64 uhvaćenih, 60 % → 55; ali u videu (poluglasovi.yml, #216) čuje se
# 9 / 64 umjesto 7 / 64 → zadano ostaje sve (None); vrijeme na sporom računalu drži granica.
UDIO_KASKADE = None
UDIO_BRZO = 0.6
_NE = ("0", "ne", "false", "off", "no")
_KASKADA = ("kaskada", "dugo")
_REEL = ("reel", "samo-reel", "kratko")
_DA = ("1", "da", "true", "on", "yes", "uvijek")


def ukljuceno():
    return (os.environ.get("SHOFE_POLUGLASOVI") or "").strip().lower() not in _NE


def nacin_velikog():
    """SHOFE_POLUGLAS_VELIKI: "ne" (nikad), "da" (cijela snimka i za dugu), "kaskada" (reel cijeli, duga samo
    oko kandidata malog modela, M17.2d2g, bez granice vremena), "reel" (samo reel, duga malim — zadano do
    0.99.37) ili "auto" (zadano: reel cijeli, duga kaskadom dok je procjena ≤ PRORACUN s / min, M17.2d2g2)."""
    v = (os.environ.get("SHOFE_POLUGLAS_VELIKI") or "").strip().lower()
    return ("ne" if v in _NE else "da" if v in _DA else "kaskada" if v in _KASKADA else "reel" if v in _REEL
            else "auto")


def proracun():
    """Granica kaskade u auto načinu, s po minuti zvuka (SHOFE_POLUGLAS_PRORACUN; 0 / "bez" = bez granice)."""
    v = (os.environ.get("SHOFE_POLUGLAS_PRORACUN") or "").strip().lower().replace(",", ".")
    if v in ("0", "bez", "ne", "none", "inf"):
        return None
    try:
        return float(v) if v else PRORACUN
    except ValueError:
        return PRORACUN


def udio_kaskade():
    """M18.1c: najveći dio posla kaskade (po važnosti) u zadanom (auto) načinu, 0–1, ili None (sve, zadano).
    SHOFE_POLUGLAS_UDIO: „brzo” (= UDIO_BRZO), „0,5”, „50”, „50 %”; „1” / „100” / „sve” = sve. Izričito
    SHOFE_POLUGLAS_VELIKI=kaskada radi sve."""
    if nacin_velikog() != "auto":
        return None
    v = (os.environ.get("SHOFE_POLUGLAS_UDIO") or "").strip().lower().replace(",", ".").replace("%", "").strip()
    if not v:
        return UDIO_KASKADE
    if v in ("sve", "bez", "inf"):
        return None
    if v in ("brzo", "brže", "brze"):
        return UDIO_BRZO
    try:
        u = float(v)
    except ValueError:
        return UDIO_KASKADE
    if u > 1.0:
        u /= 100.0
    return None if u >= 1.0 else (UDIO_KASKADE if u <= 0.0 else u)


def _broj(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def karta_s(proj):
    """M18.1b: koliko je karta ovog projekta već trajala (s): transcript.json obrada.sekundi + govornici.json
    trajanje_s + nastupi.json / analiza.json obrada_s (što postoji). None kad transkript nema vremena.
    M18.1c: gdje postoji `ukupno_s` (cijeli korak od pokretanja Pythona: modeli, dekodiranje — od 0.99.42),
    uzima se on (ako je razuman: ne manji od starog polja i ne puno veći)."""
    from common import load_json
    proj = Path(proj)

    def polje(ime, *put):
        try:
            d = load_json(proj / ime)
        except Exception:  # noqa: BLE001 — nema datoteke / pokvarena → ne zna se
            return None
        for k in put:
            d = d.get(k) if isinstance(d, dict) else None
        return _broj(d)

    def korak(ime, *put):
        staro = polje(ime, *put)
        ukupno = polje(ime, *put[:-1], "ukupno_s")
        if ukupno is not None and ukupno > 0 and (staro is None or staro <= ukupno <= 1.5 * staro + 120):
            return ukupno
        return staro

    tr = korak("transcript.json", "obrada", "sekundi")
    if tr is None:
        return None
    ostalo = (korak("govornici.json", "trajanje_s"), korak("nastupi.json", "obrada_s"),
              korak("analiza.json", "obrada_s"))
    return round(tr + sum(v for v in ostalo if v and v > 0), 1)


def granica_kaskade(proj, trajanje, plan_s=0.0):
    """Koliko smije trajati veliki model u kaskadi (s), ili None (bez granice). → (granica_s, karta_s, izvor).
    Zadano (auto): CILJ_PRIJEDLOGA s po minuti zvuka − karta − `plan_s` (koliko plan.py već radi: dekodiranje,
    mali model) − REZERVA_PLAN (plan.py nakon kaskade), M18.1c (između PRORACUN_DONJI i PRORACUN s po minuti);
    bez vremena karte PRORACUN. SHOFE_POLUGLAS_PRORACUN: stalna granica (0 / „bez” = nema je). Eksplicitni
    SHOFE_POLUGLAS_VELIKI=kaskada nema granicu."""
    if nacin_velikog() != "auto":
        return None, None, None
    minuta = max(float(trajanje), 0.0) / 60.0
    if (os.environ.get("SHOFE_POLUGLAS_PRORACUN") or "").strip():
        v = proracun()
        return (None, None, None) if v is None else (v * minuta, None, "postavka")
    karta = karta_s(proj)
    if karta is None:
        return PRORACUN * minuta, None, "zadano"
    ostaje = CILJ_PRIJEDLOGA * minuta - karta - max(float(plan_s or 0.0), 0.0) - REZERVA_PLAN * minuta
    g = round(min(PRORACUN * minuta, max(PRORACUN_DONJI * minuta, ostaje)), 1)
    return g, karta, "karta"


def nacin_za(trajanje, ima_model=None):
    """Kako veliki model ide na snimku od `trajanje` s: None (mali model), "cijeli" ili "kaskada"."""
    n = nacin_velikog()
    if n == "ne":
        return None
    dugo = trajanje >= VELIKI_DO
    if dugo and n == "reel":
        return None
    if ima_model is None:
        try:
            import poluglas_bert
            ima_model = poluglas_bert.ima_model()
        except Exception:  # noqa: BLE001
            return None
    if not ima_model:
        return None
    return "kaskada" if dugo and n in ("kaskada", "auto") else "cijeli"


def koristi_veliki(trajanje, ima_model=None):
    """Treba li za snimku od `trajanje` s uzeti veliki model (cijelu ili kaskadom)? (False i kad nije preuzet.)"""
    return nacin_za(trajanje, ima_model) is not None


# ---------------------------------------------------------------- značajke

def _mel_filtri(n_fft=N_FFT, n=N_MEL, fmin=50.0, fmax=8000.0):
    mel = lambda f: 2595 * np.log10(1 + f / 700)          # noqa: E731
    hz = lambda m: 700 * (10 ** (m / 2595) - 1)            # noqa: E731
    tocke = hz(np.linspace(mel(fmin), mel(fmax), n + 2))
    binovi = np.fft.rfftfreq(n_fft, 1 / SR)
    F = np.zeros((n, len(binovi)), np.float32)
    for i in range(n):
        a, c, b = tocke[i], tocke[i + 1], tocke[i + 2]
        F[i] = np.clip(np.minimum((binovi - a) / (c - a), (b - binovi) / (b - c)), 0, None)
    return F


def znacajke(x):
    """Zvuk (float32, 16 kHz, mono) → po okviru od 20 ms: razina (dBFS, int8) i log-mel u 32 pojasa
    (uint8 = (dB + 120) · 2). Isto kao paket mjerenja (tests/mjerenje_poluglasova.py)."""
    x = np.asarray(x, np.float32)
    hop = int(OKVIR * SR)
    n = max(1, int(math.ceil(len(x) / hop)))
    xp = np.pad(x, (0, n * hop + WIN))
    filtri, prozor = _mel_filtri(), np.hanning(WIN).astype(np.float32)
    db = np.empty(n, np.int8)
    mel = np.empty((n, N_MEL), np.uint8)
    for k in range(0, n, KOMAD):                       # u komadima: 60 min = 180 000 okvira, bez 300 MB odjednom
        m = min(n, k + KOMAD)
        idx = np.arange(WIN)[None, :] + hop * np.arange(k, m)[:, None]
        fr = xp[idx]
        rms = np.sqrt(np.mean(fr ** 2, axis=1) + 1e-12)
        db[k:m] = np.clip(np.round(20 * np.log10(rms)), -127, 0).astype(np.int8)
        spek = np.abs(np.fft.rfft(fr * prozor[None, :], N_FFT)) ** 2 / (WIN / 2) ** 2
        mel_db = 10 * np.log10(spek @ filtri.T + 1e-12)
        mel[k:m] = np.clip(np.round((mel_db + 120) * 2), 0, 255).astype(np.uint8)
    return db, mel


def _pomak(a, k, od=0, do=None):
    """a[t + k] za t u [od, do) (rubovi ponovljeni)."""
    n = len(a)
    return a[np.clip(np.arange(od, n if do is None else do) + k, 0, n - 1)]


def slova(w):
    return len(re.sub(r"\W", "", str(w), flags=re.UNICODE))


def znacajke_rijeci(words, n, pomak=0.0):
    """Po okviru: u riječi, višak trajanja riječi (s) prema broju slova, položaj u riječi, udaljenost od ruba,
    trajanje riječi. `pomak` = vrijeme prvog okvira u vremenu riječi."""
    F = np.zeros((n, 5), np.float32)
    for w in words or []:
        try:
            s, e = float(w["s"]) - pomak, float(w["e"]) - pomak
        except (KeyError, TypeError, ValueError):
            continue
        a, b = max(0, int(round(s / OKVIR))), min(n, int(round(e / OKVIR)))
        if b <= a:
            continue
        d = e - s
        rel = (np.arange(a, b) - int(round(s / OKVIR)) + 0.5) / max(1.0, (e - s) / OKVIR)
        F[a:b, 0] = 1.0
        F[a:b, 1] = d - (0.16 + 0.05 * slova(w.get("w", "")))   # = visak(w)
        F[a:b, 2] = rel
        F[a:b, 3] = np.minimum(rel, 1 - rel)
        F[a:b, 4] = d
    return F


def znacajke_susjeda(words, n, pomak=0.0):
    """M17.2d, po okviru: višak trajanja prethodne i sljedeće riječi, stanka prije i iza riječi u kojoj okvir
    stoji (u stanci: udaljenost od kraja prethodne / do početka sljedeće riječi; nema je → STANKA_MAX), u stanci."""
    F = np.zeros((n, 5), np.float32)
    ww = []
    for w in words or []:
        try:
            s, e = float(w["s"]) - pomak, float(w["e"]) - pomak
        except (KeyError, TypeError, ValueError):
            continue
        if e > s:
            ww.append((s, e, visak(w)))
    ww.sort()
    if not ww:
        F[:, 2:4] = STANKA_MAX
        F[:, 4] = 1.0
        return F
    t = (np.arange(n) + 0.5) * OKVIR
    S = np.array([w[0] for w in ww])
    E = np.array([w[1] for w in ww])
    V = np.array([w[2] for w in ww], np.float32)
    i = np.searchsorted(S, t, side="right") - 1            # zadnja riječ koja je počela do okvira
    ic = np.clip(i, 0, len(ww) - 1)
    u = (i >= 0) & (t < E[ic])                             # okvir je u riječi i
    prev, nxt = np.where(u, i - 1, i), i + 1               # u stanci: prethodna = zadnja završena
    ima_p, ima_n = prev >= 0, nxt < len(ww)
    pc, nc = np.clip(prev, 0, len(ww) - 1), np.clip(nxt, 0, len(ww) - 1)
    F[:, 0] = np.where(ima_p, V[pc], 0)
    F[:, 1] = np.where(ima_n, V[nc], 0)
    F[:, 2] = np.where(ima_p, np.minimum(np.where(u, S[ic], t) - E[pc], STANKA_MAX), STANKA_MAX)
    F[:, 3] = np.where(ima_n, np.minimum(S[nc] - np.where(u, E[ic], t), STANKA_MAX), STANKA_MAX)
    F[:, 4] = (~u).astype(np.float32)
    return F


def _okvir_prosjek(a, w):
    """Pomični prosjek po vremenu (os 0) širine w okvira (rubovi ponovljeni)."""
    a = np.asarray(a, np.float32)
    h = w // 2
    pad = np.concatenate([np.repeat(a[:1], h, 0), a, np.repeat(a[-1:], h, 0)], 0)
    c = np.cumsum(np.concatenate([np.zeros_like(pad[:1]), pad], 0), 0, dtype=np.float64)
    return ((c[w:] - c[:-w]) / w).astype(np.float32)


def podloga_buke(P, prozor=BUKA_PROZOR, percentil=BUKA_PERCENTIL):
    """Podloga buke (n × pojasi, snaga): percentil snage po pojasu u prozorima od `prozor` okvira (pola preklopa),
    linearno između središta prozora. Kratka snimka (≤ prozor) → jedan percentil za cijelu."""
    P = np.asarray(P, np.float32)
    n = len(P)
    if n <= prozor:
        return np.repeat(np.percentile(P, percentil, axis=0)[None, :], n, 0).astype(np.float32)
    h = prozor // 2
    sred = list(range(h, n - h, h)) or [n // 2]
    N = np.stack([np.percentile(P[max(0, c - h):c + h], percentil, axis=0) for c in sred])
    t = np.arange(n)
    return np.stack([np.interp(t, sred, N[:, j]) for j in range(P.shape[1])], 1).astype(np.float32)


def bez_buke(mel_db, oduzmi=None):
    """M17.2e: log-mel (dB) → (log-mel, razina okvira u dB samo iz govornog pojasa GOVOR_POJASI). Širokopojasna
    razina (RMS) u autu je gotovo sva brujanje motora ispod 300 Hz (s razinom čistog govora korelira 0,02, razina
    govornog pojasa 0,87). `oduzmi` (zadano BUKA_ODUZMI; 0 = ne) = spektralno oduzimanje podloge buke."""
    P = 10 ** (np.asarray(mel_db, np.float32) / 10)
    oduzmi = BUKA_ODUZMI if oduzmi is None else oduzmi
    if oduzmi > 0:
        N = podloga_buke(P)
        P = np.maximum(P - oduzmi * N, BUKA_POD * N)
    razina = 10 * np.log10(P[:, GOVOR_POJASI].sum(1) + 1e-12)
    return (10 * np.log10(P + 1e-12)).astype(np.float32), razina.astype(np.float32)


def model_cisti(model=None):
    """M17.2e: None = ulaz kao prije; broj = model traži ulaz bez buke (bez_buke) s tim faktorom oduzimanja."""
    m = model or ucitaj()
    if "cisti" not in m or float(m["cisti"]) <= 0:
        return None
    return float(m["oduzmi"]) if "oduzmi" in m else BUKA_ODUZMI


def _osnova(db, mel, words, pomak=0.0, cisti=None):
    """`cisti` (M17.2e): None / False = kao prije; True ili broj (faktor oduzimanja) = bez_buke."""
    db = np.asarray(db, np.float32)
    mel = np.asarray(mel, np.float32) / 2 - 120
    if cisti is not None and cisti is not False:
        mel, db = bez_buke(mel, oduzmi=float(cisti))
    n = len(db)
    glas = db > np.percentile(db, 40) if n else db > 0
    if glas.sum() < 10:
        glas = np.ones(n, bool)
    m = (mel - mel[glas].mean(0)) / (mel[glas].std(0) + 1e-3)
    d = np.abs(np.diff(m, axis=0, prepend=m[:1])).mean(1)
    mir = np.stack([np.convolve(d, np.ones(w) / w, "same") for w in MIRNOCA], 1)
    e = (db - np.median(db[glas])) / 10
    return m, mir, e, znacajke_rijeci(words, n, pomak)


def _redci(osn, od=0, do=None):
    m, mir, e, wf = osn
    do = len(m) if do is None else do
    F = [_pomak(m, k, od, do) for k in KONTEKST] + [mir[od:do]]
    F += [_pomak(e, k, od, do)[:, None] for k in GLASNOCA] + [wf[od:do]]
    return np.hstack(F).astype(np.float32)


def matrica(db, mel, words, pomak=0.0, cisti=None):
    """Ulaz klasifikatora za svaki okvir (float32, n × D): mel u okolini (normiran na snimku), mirnoća spektra,
    glasnoća u okolini, riječ (znacajke_rijeci). `cisti` (M17.2e): mel i razina bez podloge buke."""
    return _redci(_osnova(db, mel, words, pomak, cisti))


def matrica_drugog(p1, osn, words, pomak=0.0):
    """M17.2d: ulaz drugog stupnja (n × 41) — vjerojatnosti prvog stupnja ±1 s i njihovi prosjeci, mirnoća
    (i na 0,6 / 1 s), nemir mela ±0,2 s, glasnoća, riječ okvira (znacajke_rijeci), susjedi (znacajke_susjeda)."""
    m, mir, e, wf = osn
    p1 = np.asarray(p1, np.float32)
    n = len(p1)
    d = np.abs(np.diff(m, axis=0, prepend=m[:1])).mean(1)
    nemir = np.sqrt(np.maximum(_okvir_prosjek(m ** 2, NEMIR) - _okvir_prosjek(m, NEMIR) ** 2, 0)).mean(1)
    F = [_pomak(p1, k)[:, None] for k in D_POMACI] + [_okvir_prosjek(p1, w)[:, None] for w in D_PROSJECI]
    F += [mir, np.stack([_okvir_prosjek(d, w) for w in MIRNOCA2] + [nemir], 1), e[:, None], wf,
          znacajke_susjeda(words, n, pomak)]
    return np.hstack(F).astype(np.float32)


# ---------------------------------------------------------------- model

_model = None


def ucitaj(put=MODEL):
    global _model
    if _model is None or put != MODEL:
        z = np.load(put)
        m = {k: z[k] for k in z.files}
        if put != MODEL:
            return m
        _model = m
    return _model


def vjerojatnosti(X, model=None, sloj=""):
    """MLP (ReLU, sigmoid) po retcima X → vjerojatnost poluglasa. `sloj` "D_" = drugi stupanj (M17.2d)."""
    m = model or ucitaj()
    h = (X - m[sloj + "mu"]) / m[sloj + "sd"]
    k = 0
    while f"{sloj}W{k}" in m:
        h = h @ m[f"{sloj}W{k}"] + m[f"{sloj}b{k}"]
        if f"{sloj}W{k + 1}" in m:
            h = np.maximum(h, 0)
        k += 1
    return (1 / (1 + np.exp(-np.clip(h[:, 0], -30, 30)))).astype(np.float32)


def intervali(p, prag=PRAG, nastavak=NASTAVAK, najkraci=NAJKRACI, spoji=SPOJI, okvir=OKVIR):
    """Vjerojatnosti po okviru → [(od, do, najveća p)] (histereza: počne na `prag`, traje dok je ≥ `nastavak`)."""
    p = np.asarray(p)
    on = p >= nastavak
    out, i, n = [], 0, len(p)
    while i < n:
        if not on[i]:
            i += 1
            continue
        j = i
        while j < n and on[j]:
            j += 1
        if p[i:j].max() >= prag:
            if out and i * okvir - out[-1][1] <= spoji + 1e-9:
                out[-1] = (out[-1][0], j * okvir, max(out[-1][2], float(p[i:j].max())))
            else:
                out.append((i * okvir, j * okvir, float(p[i:j].max())))
        i = j
    return [(round(a, 3), round(b, 3), round(q, 3)) for a, b, q in out if b - a >= najkraci - 1e-9]


def ima_drugi(model=None):
    return "D_W0" in (model or ucitaj())


def ima_konv(model=None):
    return "C_W0" in (model or ucitaj())


def kanali(osn):
    """M17.2d2: ulaz konvolucije po okviru (n × 41) — mel normiran na snimku (32), mirnoća (3), glasnoća (1),
    riječ okvira (znacajke_rijeci, 5). Kontekst konvolucija nauči sama (±0,6 s)."""
    m, mir, e, wf = osn
    return np.hstack([m, mir, e[:, None], wf]).astype(np.float32)


def konv1d(x, W, b, d=1):
    """1-D konvolucija po vremenu (os 0): x n × Cin, W k × Cin × Cout, razmak (dilacija) d, rubovi ponovljeni
    (kao torch `padding_mode="replicate"`) → n × Cout."""
    k = W.shape[0]
    out = np.empty((len(x), W.shape[2]), np.float32)
    out[:] = b
    for j in range(k):
        out += _pomak(x, (j - k // 2) * d) @ W[j]
    return out


def konv_logiti(X, model):
    """M17.2d2: konvolucijski prvi stupanj (ključevi C_…) → logit po okviru. Slojevi C_W{k} (k × Cin × Cout, ReLU;
    sloj s Cin = Cout je rezidualan: h = h + ReLU(konv(h))), C_d = razmaci slojeva, izlaz C_Wo (C × 1)."""
    h = (X - model["C_mu"]) / model["C_sd"]
    dil = [int(v) for v in np.atleast_1d(model["C_d"])]
    k = 0
    while f"C_W{k}" in model:
        W = model[f"C_W{k}"]
        y = np.maximum(konv1d(h, W, model[f"C_b{k}"], dil[k]), 0)
        h = h + y if W.shape[1] == W.shape[2] else y
        k += 1
    return (h @ model["C_Wo"] + model["C_bo"])[:, 0]


def konv_vjerojatnosti(X, model):
    return (1 / (1 + np.exp(-np.clip(konv_logiti(X, model), -30, 30)))).astype(np.float32)


def vjerojatnosti_okvira(db, mel, words, pomak=0.0, model=None, prvi=False):
    """Vjerojatnost poluglasa za svaki okvir od 20 ms (okvir 0 = `pomak` u vremenu riječi). Model s drugim
    stupnjem (M17.2d) → konačna vjerojatnost; `prvi` = samo prvi stupanj."""
    if len(db) < 2:
        return np.zeros(len(db), np.float32)
    osn = _osnova(db, mel, words, pomak, model_cisti(model))
    n = len(db)   # u komadima: 60 min = 180 000 okvira × 365 značajki bi bilo ~260 MB odjednom
    if ima_konv(model):   # M17.2d2: konvolucija (60 min ≈ 180 000 × 48 × 4 B ≈ 35 MB po sloju)
        p1 = konv_vjerojatnosti(kanali(osn), model or ucitaj())
    else:
        p1 = np.concatenate([vjerojatnosti(_redci(osn, k, min(n, k + KOMAD)), model) for k in range(0, n, KOMAD)])
    if prvi or not ima_drugi(model):
        return p1
    return vjerojatnosti(matrica_drugog(p1, osn, words, pomak), model, "D_")


def pragovi(model=None):
    """(prag, nastavak) histereze: iz modela ako ih nosi (M17.2c, izabrani unakrsnom provjerom), inače PRAG / NASTAVAK."""
    m = model or ucitaj()
    return (round(float(m["prag"]), 3) if "prag" in m else PRAG,
            round(float(m["nastavak"]), 3) if "nastavak" in m else NASTAVAK)


def iz_vjerojatnosti(p, words, pomak=0.0, prag=PRAG, nastavak=NASTAVAK):
    nadjeni = [(round(a + pomak, 3), round(b + pomak, 3), q) for a, b, q in intervali(p, prag, nastavak)]
    return zastiti(nadjeni, words)


def nadji_iz_znacajki(db, mel, words, pomak=0.0, model=None):
    """[(od, do, p)] u vremenu riječi (okvir 0 = `pomak`)."""
    if len(db) < 2:
        return []
    prag, nastavak = pragovi(model)
    return iz_vjerojatnosti(vjerojatnosti_okvira(db, mel, words, pomak, model), words, pomak, prag, nastavak)


def visak(w):
    """Koliko je riječ (s) dulja nego što bi po broju slova trebala biti."""
    return (float(w["e"]) - float(w["s"])) - (0.16 + 0.05 * slova(w.get("w", "")))


def zastiti(nadjeni, words):
    """Makni nađeni poluglas koji bi izrezao pola ili više „normalne" riječi (nije razvučena): tada je to
    vjerojatnije kratka prava riječ („da", „je", „u") nego „eee"."""
    out = []
    for a, b, q in nadjeni:
        los = False
        for w in words or []:
            try:
                s, e = float(w["s"]), float(w["e"])
            except (KeyError, TypeError, ValueError):
                continue
            if e <= a or s >= b or e <= s:
                continue
            if visak(w) < ZASTITA_VISAK and min(b, e) - max(a, s) >= ZASTITA_UDIO * (e - s):
                los = True
                break
        if not los:
            out.append((a, b, q))
    return out


def nadji(samples, words, sr=SR, model=None):
    """Zvuk (int16 ili float, mono) → [(od, do, p)]."""
    x = np.asarray(samples)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    if sr != SR:
        raise ValueError(f"treba {SR} Hz")
    db, mel = znacajke(x)
    return nadji_iz_znacajki(db, mel, words, model=model)


def za_edit(nadjeni):
    return [{"od": a, "do": b, "p": q} for a, b, q in nadjeni]


def iz_velikog(intervali_bert, p, words, okvir=OKVIR):
    """Intervali velikog modela [(od, do)] + p po 20 ms → edit "poluglasovi". Onaj koji bi izrezao pola
    nerazvučene riječi (`zastiti`) ostaje upisan, ali sa "zadrzi": true i "zastita": "rijec"."""
    p = np.asarray(p, np.float32).reshape(-1)
    nadjeni = []
    for a, b in intervali_bert:
        i, j = int(round(a / okvir)), max(int(round(b / okvir)), int(round(a / okvir)) + 1)
        q = float(p[i:j].max()) if len(p[i:j]) else 0.0
        nadjeni.append((round(float(a), 3), round(float(b), 3), round(q, 3)))
    ok = set(zastiti(nadjeni, words))
    out = []
    for a, b, q in nadjeni:
        z = {"od": a, "do": b, "p": q}
        if (a, b, q) not in ok:
            z.update({"zadrzi": True, "zastita": "rijec"})
        out.append(z)
    return out


def nadji_veliki(samples, words, sr=SR, vjerojatnosti=None, tijek=None, jezgre=None, mjeri=None):
    """Zvuk → edit "poluglasovi" velikim modelom (poluglas_bert, w2v-BERT). `jezgre` [(od, do)] s: samo ti
    dijelovi (kaskada). Greška → poluglas_bert.Greska / ImportError."""
    import poluglas_bert
    x = np.asarray(samples)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    if sr != SR:
        raise ValueError(f"treba {SR} Hz")
    pol, p = poluglas_bert.poluglasovi(x.astype(np.float32, copy=False), vjerojatnosti=vjerojatnosti, tijek=tijek,
                                       jezgre=jezgre, mjeri=mjeri)
    return iz_velikog(pol, p, words)


def kandidati(p, trajanje, prag=KASKADA_PRAG, rub=KASKADA_RUB, okvir=OKVIR):
    """M17.2d2g: vjerojatnosti malog modela po okviru → [(od, do)] s gdje je p ≥ `prag`, ± `rub` s, spojeno.
    Nizak prag: mali model ne smije odlučiti nego samo ne propustiti mjesto (odlučuje veliki)."""
    p = np.asarray(p, np.float32).reshape(-1)
    out = []
    for i in np.flatnonzero((p >= prag) & np.r_[True, p[:-1] < prag]):
        j = i
        while j < len(p) and p[j] >= prag:
            j += 1
        a, b = max(0.0, i * okvir - rub), min(float(trajanje), j * okvir + rub)
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        elif b > a:
            out.append((a, b))
    return [(round(float(a), 3), round(float(b), 3)) for a, b in out]


def vjerojatnosti_zvuka(samples, words, sr=SR, model=None):
    """Zvuk → p malog modela po okviru od 20 ms (konačna vjerojatnost, s drugim stupnjem)."""
    x = np.asarray(samples)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    if sr != SR:
        raise ValueError(f"treba {SR} Hz")
    db, mel = znacajke(x)
    if len(db) < 2:
        return np.zeros(len(db), np.float32)
    return vjerojatnosti_okvira(db, mel, words, model=model)


def kandidati_zvuka(samples, words, sr=SR, model=None, prag=KASKADA_PRAG, rub=KASKADA_RUB, p=None):
    """Zvuk → kandidati za veliki model iz malog modela (`p` = već izračunate vjerojatnosti malog modela)."""
    if p is None:
        p = vjerojatnosti_zvuka(samples, words, sr, model)
    if len(p) < 2:
        return []
    return kandidati(p, len(samples) / sr, prag, rub)


def vaznost(jezgre, p, okvir=OKVIR):
    """M18.1b: najveći p malog modela u svakoj jezgri (redoslijed kaskade: najvjerojatnija mjesta prva)."""
    p = np.asarray(p, np.float32).reshape(-1)
    out = []
    for a, b in jezgre:
        i, j = max(0, int(math.floor(a / okvir))), min(len(p), int(math.ceil(b / okvir)))
        out.append(float(p[i:j].max()) if j > i else 0.0)
    return out


def kaskada(samples, words, p_mali, jezgre, vjerojatnosti=None, granica_s=None, sat=None, udio=None):
    """M18.1b: veliki model na `jezgre` [(od, do)] po važnosti (najveći p malog modela prvi); s `granica_s` stane
    kad bi sljedeća jezgra (procjena iz dosadašnje brzine) prešla granicu, a preskočena mjesta odluči mali
    model iz `p_mali` (upisani s "model": "mali"). M18.1c: s `udio` (0–1) stane i kad je obradio toliki dio
    posla (najvažnija jezgra ide uvijek). → (edit "poluglasovi", info {"mjesta", "preskoceno_mjesta",
    "preskoceno_granica", "preskoceno_udio", "obradeno" — dio posla kaskade, "obradene" — obrađene jezgre}).
    Greška velikog → poluglas_bert.Greska."""
    import time
    import poluglas_bert as pb
    sat = sat or time.perf_counter
    x = np.asarray(samples)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    x = x.astype(np.float32, copy=False)
    f = vjerojatnosti or pb.ucitaj()
    n = len(x)
    n_okv = int(math.ceil(n / pb.UZ_OKVIR))
    P = np.zeros(n_okv, np.float32)
    vaz = vaznost(jezgre, p_mali)
    red = sorted(range(len(jezgre)), key=lambda i: (-vaz[i], jezgre[i][0]))
    posao = [sum(b - a for a, b, _, _ in pb.prozori_oko([jezgre[i]], n)) for i in range(len(jezgre))]
    ukupno = sum(posao)
    t0 = sat()
    gotovo_uz, gotovo_s = 0, 0.0
    obradene, preskocene, po_udjelu = [], [], 0
    for i in red:
        if udio is not None and ukupno and gotovo_uz >= udio * ukupno - 1e-9:
            preskocene.append(jezgre[i])
            po_udjelu += 1
            continue
        if granica_s is not None:
            procjena = gotovo_s / gotovo_uz * posao[i] if gotovo_uz else 0.0
            if sat() - t0 + procjena > granica_s:
                preskocene.append(jezgre[i])
                continue
        t1 = sat()
        Pj = pb.vjerojatnosti_snimke(x, f, jezgre=[jezgre[i]])
        np.maximum(P, Pj[:n_okv], out=P)
        gotovo_s += sat() - t1
        gotovo_uz += posao[i]
        obradene.append(jezgre[i])
    out = iz_velikog(pb.intervali(P), P, words)
    if preskocene:
        prag, nastavak = pragovi()
        for a, b, q in iz_vjerojatnosti(p_mali, words, 0.0, prag, nastavak):
            if any(a < d and b > o for o, d in preskocene):
                out.append({"od": a, "do": b, "p": q, "model": "mali"})
        out.sort(key=lambda z: z["od"])
    info = {"mjesta": len(jezgre), "preskoceno_mjesta": len(preskocene),
            "preskoceno_granica": len(preskocene) - po_udjelu, "preskoceno_udio": po_udjelu,
            "obradeno": round(gotovo_uz / ukupno, 3) if ukupno else 1.0, "obradene": sorted(obradene)}
    return out, info


def iz_edita(edit):
    """edit.json "poluglasovi" → [(od, do)] za rez ("zadrzi": false se preskače)."""
    out = []
    for z in (edit or {}).get("poluglasovi") or []:
        try:
            if z.get("zadrzi", False) is not True:
                a, b = float(z["od"]), float(z["do"])
                if b > a:
                    out.append((a, b))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(out)


def izvor(proj):
    proj = Path(proj)
    for ime in ("source.mp4", "source.mov", "source.mkv", "source.wav"):
        if (proj / ime).exists():
            return proj / ime
    return None


def _ispis(*a):
    print(*a, flush=True)


def opis_trajanja(sek, trajanje, cpu=None):
    """M17.2d2f: „   veliki model: 34 s (30 s po minuti zvuka; procesor, 4 niti, bez VNNI-ja)”."""
    import poluglas_bert
    cpu = cpu if cpu is not None else poluglas_bert.opis_procesora()
    po_min = sek / max(trajanje / 60, 1e-9)
    return (f"   veliki model: {sek:.0f} s ({po_min:.0f} s po minuti zvuka; {cpu.get('procesor') or 'procesor ?'}, "
            f"{poluglas_bert.zadane_niti()} niti, {poluglas_bert._vnni(cpu.get('vnni'))})")


def _min_s(sek):
    sek = float(sek or 0)
    return f"{sek / 60:.1f} min".replace(".", ",") if sek >= 120 else f"{sek:.0f} s"


def dopuni_edit(proj, edit, words, ispis=_ispis, vjerojatnosti=None, plan_s=None):
    """plan.py: upiše edit["poluglasovi"] (i "poluglasovi_model") iz zvuka projekta. → broj poluglasova za rez
    ili None (isključeno / nema zvuka). Reel s preuzetim velikim modelom → veliki (M17.2d2e), inače mali.
    `plan_s` (M18.1c): koliko je plan.py radio prije ovoga (common.od_pocetka()) — granica kaskade ga oduzima."""
    import time
    t_ulaz = time.perf_counter()
    if not ukljuceno() or not isinstance(edit, dict):
        return None
    src = izvor(proj)
    if src is None:
        return None
    from analyze import decode_audio
    x = decode_audio(src)
    if x is None or not len(x):
        return None
    trajanje = len(x) / SR
    nacin = nacin_za(trajanje, ima_model=True if vjerojatnosti is not None else None)
    edit.pop("poluglasovi_proracun", None)
    edit.pop("poluglasovi_vaznost", None)
    if nacin:
        try:
            t0 = time.perf_counter()
            edit.pop("poluglasovi_udio", None)
            if nacin == "kaskada":
                if not MODEL.exists():
                    raise FileNotFoundError(f"nema malog modela {MODEL}")
                import poluglas_bert
                p_mali = vjerojatnosti_zvuka(x, words)
                jezgre = kandidati_zvuka(x, words, p=p_mali)
                udio = poluglas_bert.udio_obrade(jezgre, len(x))
                vec = float(plan_s or 0.0) + time.perf_counter() - t_ulaz
                granica, karta, odakle = granica_kaskade(proj, trajanje, plan_s=vec)
                najvise = udio_kaskade()
                gr = ""
                if granica is not None:
                    gr = (f"; najviše {_min_s(granica)}" + (f" — karta je trajala {_min_s(karta)}, cilj prvog "
                          f"prijedloga {CILJ_PRIJEDLOGA * trajanje / 60 / 60:.0f} min" if karta is not None else ""))
                do = f" (najviše {100 * najvise:.0f} % posla)" if najvise is not None else ""
                ispis(f"Poluglasovi kaskadom (mali model → {len(jezgre)} mjesta, veliki w2v-BERT po važnosti{do} na "
                      f"{100 * udio:.0f} % od {trajanje / 60:.1f} min zvuka{gr})…")
                edit["poluglasovi"], info = kaskada(x, words, p_mali, jezgre, vjerojatnosti=vjerojatnosti,
                                                    granica_s=granica, udio=najvise)
                edit["poluglasovi_udio"] = round(udio * info["obradeno"], 3)
                if info["preskoceno_udio"]:
                    edit["poluglasovi_vaznost"] = {"udio": najvise, "mjesta": info["mjesta"],
                                                   "preskoceno_mjesta": info["preskoceno_udio"]}
                if info["preskoceno_granica"]:
                    edit["poluglasovi_proracun"] = {
                        "granica_s": round(granica), "karta_s": karta, "izvor": odakle,
                        "obradeno": info["obradeno"], "mjesta": info["mjesta"],
                        "preskoceno_mjesta": info["preskoceno_granica"], "plan_s": round(vec, 1)}
                    ispis(f"[--] veliki model stigao do {100 * info['obradeno']:.0f} % posla kaskade (granica "
                          f"{_min_s(granica)}); {info['preskoceno_mjesta']} od {info['mjesta']} najmanje vjerojatnih "
                          f"mjesta odlučio mali model (SHOFE_POLUGLAS_VELIKI=kaskada = bez granice)")
            else:
                ispis(f"Poluglasovi velikim modelom (w2v-BERT, {trajanje / 60:.1f} min zvuka; ~10–30 s po minuti)…")
                edit["poluglasovi"] = nadji_veliki(x, words, vjerojatnosti=vjerojatnosti)
            edit["poluglasovi_model"] = "veliki" if nacin == "cijeli" else "kaskada"
            edit["poluglasovi_s"] = round(time.perf_counter() - t0, 1)
            ispis(opis_trajanja(edit["poluglasovi_s"], trajanje))
            return sum(z.get("zadrzi") is not True for z in edit["poluglasovi"])
        except Exception as e:  # noqa: BLE001 — veliki je dodatak: bilo kakva greška → mali model kao prije
            edit.pop("poluglasovi_proracun", None)
            edit.pop("poluglasovi_vaznost", None)
            ispis(f"[!!] veliki model poluglasa nije uspio ({str(e)[:200]}) — ide mali model")
    if not MODEL.exists():
        return None
    edit["poluglasovi"] = za_edit(nadji(x, words))
    edit["poluglasovi_model"] = "mali"
    edit.pop("poluglasovi_s", None)
    edit.pop("poluglasovi_udio", None)
    return len(edit["poluglasovi"])


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    proj = Path(sys.argv[1])
    from govornici import load_words
    from common import fmt_time
    words = load_words(proj)
    from common import od_pocetka
    e = {}
    n = dopuni_edit(proj, e, words, plan_s=od_pocetka())
    if n is None:
        sys.exit("nema zvuka (source.mp4) ili je isključeno (SHOFE_POLUGLASOVI=0)")
    for z in e["poluglasovi"]:
        print(f"{fmt_time(z['od'])}–{fmt_time(z['do'])}  ({z['do'] - z['od']:.2f} s, p {z['p']:.2f})"
              + ("  ostaje (pola kratke riječi)" if z.get("zadrzi") is True else ""))
    print(f"{n} poluglasova ({e.get('poluglasovi_model')} model)")


if __name__ == "__main__":
    main()
