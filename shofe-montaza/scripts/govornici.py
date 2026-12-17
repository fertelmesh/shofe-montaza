"""Tko govori (diarizacija): lokalno, na procesoru, bez interneta nakon prvog pokretanja.

  python govornici.py shofe_projekt                 → govornici.json (+ govornik uz svaku riječ)
  python govornici.py shofe_projekt --broj 3        ako znaš koliko ljudi govori (točnije)
  python govornici.py shofe_projekt --imena "G1=Marko,G2=Ivan"   samo preimenuj, bez ponovne analize

Prvo pokretanje skida dva mala modela (~36 MB) s GitHuba u mapu modela (Windows:
%LOCALAPPDATA%\\Shofe\\modeli, drugdje ~/.cache/shofe/modeli; ili SHOFE_MODELI).
Motor: sherpa-onnx (Apache-2.0) + pyannote segmentation-3.0 (MIT) + 3D-Speaker CAM++ (Apache-2.0).

Govornici se zovu G1, G2… redom kojim se prvi put jave; imena se mogu upisati (--imena).
transcript.json se ne mijenja: plan.py i analyze.py čitaju govornici.json i svakoj riječi
dodaju "g", a odsječak nikad ne prelazi s jednog govornika na drugog.
"""
import argparse
import datetime as _dt
import hashlib
import os
import shutil
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

from common import die, fmt_time, je_kraj_recenice, load_json, od_pocetka, save_json, version

SR = 16000
REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEG_TAR = "sherpa-onnx-pyannote-segmentation-3-0"
MODELS = {
    # ime datoteke u mapi modela: (url, sha256 preuzete datoteke, licenca)
    "segmentacija.onnx": (f"{REL}/speaker-segmentation-models/{SEG_TAR}.tar.bz2",
                          "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488", "MIT (pyannote)"),
    "glas_campplus.onnx": (f"{REL}/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
                           "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5", "Apache-2.0 (3D-Speaker)"),
}
# M19.1c (ODLUKE.md): model glasa je mjerni prekidač SHOFE_GOVORNICI_GLAS — `vox` (zadano, CAM++ VoxCeleb) ili
# `zhen` (CAM++ zh+en advanced, 3D-Speaker, Apache-2.0, ista arhitektura i brzina; na rečenicama AMI-ja u buci
# auta 10 dB 93,0 → 97,1 %, M19.1a). Isti pragovi (sličnosti parova isti / različiti 0,67 / 0,16 naspram 0,67 /
# 0,11). Drugi model se skida tek kad je prekidač zadan; Markov Shofe je isti.
GLAS_ENV = "SHOFE_GOVORNICI_GLAS"
GLASOVI = {
    # ključ: (ime datoteke u mapi modela, url, sha256, licenca); "vox" je iz MODELS
    "vox": ("glas_campplus.onnx",) + MODELS["glas_campplus.onnx"],
    "zhen": ("glas_campplus_zhen.onnx",
             f"{REL}/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
             "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b", "Apache-2.0 (3D-Speaker)"),
}
GLAS_ZADANI = "vox"
_GLAS_IMENA = {"vox": "vox", "campplus": "vox", "campplus_vox": "vox", "voxceleb": "vox",
               "zhen": "zhen", "zh_en": "zhen", "zh+en": "zhen", "campplus_zhen": "zhen"}


def model_glasa():
    """Ključ modela glasa iz SHOFE_GOVORNICI_GLAS (prazno = zadano); nepoznato ime → napomena i zadani."""
    v = os.environ.get(GLAS_ENV, "").strip().lower()
    if not v:
        return GLAS_ZADANI
    if v not in _GLAS_IMENA:
        print(f"Napomena: {GLAS_ENV}={v} nije poznat model glasa ({', '.join(GLASOVI)}); koristim {GLAS_ZADANI}.")
        return GLAS_ZADANI
    return _GLAS_IMENA[v]
PRAG = 0.5          # prag prvog (sitnog) grupiranja sherpa-onnxa (veći → manje grozdova)
# Grupiranje glasova (M9.1b, ODLUKE.md): sherpa-onnx s pragom 0,5 daje čiste, ali sitne grozdove (jedan čovjek
# u 2–5 grozdova). Shofe ih zatim spaja po prosječnom glasu (težina = trajanje): do --broj N ili dok su
# prosječni glasovi sličniji od SPOJI. Grozd s premalo govora (komadić) nije govornik: njegovi odsječci idu
# najbližem pravom grozdu.
SPOJI = 0.6         # kosinusna sličnost prosječnih glasova iznad koje su dva grozda isti čovjek (bez --broj)
KOMADIC_S = 3.0     # grozd s manje govora od max(KOMADIC_S, KOMADIC_UDIO × sav govor) …
KOMADIC_UDIO = 0.02
KOMADIC_MAX = 20.0  # … (ali najviše KOMADIC_MAX s) je komadić, ne govornik
# M9.2b (ODLUKE.md): na dugoj snimci granica komadića je 20 s, a 2 % govora je 60+ s. Grozd između toga („mali")
# je često odlomljen komad istog čovjeka (sličnost sa svojim glasom ~0,5, ispod SPOJI). Mali grozd zato ostaje
# govornik samo ako je glas jasno drugačiji: spaja se s drugim grozdom već od sličnosti SPOJI_MALI.
SPOJI_MALI = 0.45
# M18.4b2 (ODLUKE.md): tihi sudionik razgovora (AMI TS3003a, −55 dBFS) u sherpa-onnxu ne dobije svoj grozd nego
# 5–6 komadića od 2–9 s (zajedno ~30 s), a glavni govornik bude u 4–5 pravih grozdova. S --broj 4 spajanje stane
# na 4 i ostavi glavnog razbijenog (3 dijela sličnosti 0,93–0,95), a tihi nestanu u komadićima. Zato se komadići
# istog glasa zbroje u skupinu; skupina dovoljno drugačijeg glasa postane govornik:
#   s --broj: kad bi među N govornika ostala dva sličnija od SPOJI_SIGURNO (isti čovjek), a skupina ima barem
#             SKUPINA_MIN_S govora i glas različit od svih (sličnost < SPOJI);
#   bez --broj: skupina s barem toliko govora koliko treba pravom grozdu (najviše SKUPINA_BEZ_BROJA_MAX_S) i
#             glasom jasno drugačijim (< SPOJI_MALI).
# SHOFE_GOVORNICI_TIHI=0 isključi (staro ponašanje).
SPOJI_SIGURNO = 0.75
SKUPINA_MIN_S = 10.0
# M18.4b2c (ODLUKE.md, 0.99.45): bez --broj skupini ne treba više od SKUPINA_BEZ_BROJA_MAX_S govora, i kad je
# granica pravog grozda veća (na dugoj snimci 20 s). AMI TS3003a: treći sudionik u 2 komadića od 19,1 s (glas
# 0,43 od ostalih) tik ispod granice 19,3 s; s 15 s 2 → 3 / 4 govornika. Glas skupine i dalje mora biti
# jasno drugačiji (< SPOJI_MALI), pa odlomljen komad istog čovjeka (~0,5, M9.2b) ne postane govornik.
SKUPINA_BEZ_BROJA_MAX_S = 15.0
MIN_GOVOR = 0.3    # kraći komadi govora se zanemaruju (s)
MIN_PAUZA = 0.5     # kraće pauze istog govornika se spajaju (s)
# Pomak prozora segmentacije (prozor je 10 s; ODLUKE.md, M7.4a). Na kratkoj snimci 1 s kao pyannote,
# na dugoj (epizoda) 2,5 s: 2,5× manje prozora i glasova za usporediti, ista točnost na satu govora.
KORAK_KRATKO = 1.0
KORAK_DUGO = 2.5
DUGA_SNIMKA = 300.0  # od 5 min (kao skupna transkripcija)
PROZOR = 10.0


# M18.4b1 (ODLUKE.md): u autu u vožnji tutnjava motora i ceste (ispod 250 Hz) bude 20–30 dB jača od govora. Ideja:
# kao za transkripciju (M7.5d2) filtar niskih prije segmentacije + izjednačena glasnoća. Na sintetskim glasovima
# pomaže (2 → 3 govornika), ali na pravom razgovoru (AMI u buci auta) ne: rečenica bez govornika trećinu manje,
# a točnost dugih rečenica ista ili lošija (64 → 60 %), na VoxPopuliju u buci 1–2 kratke rečenice lošije.
# Zato je do 0.99.51 bilo isključeno po zadanom. M19.1b4b (ODLUKE.md): s popravljenim grupiranjem (0.99.49–0.99.51)
# filtar + čišćenje buke za segmentaciju (dolje) na AMI-ju u buci auta pomaže (EN2002a + 10 dB duge 64 → 80 %) →
# **zadano 0.99.52, ali samo kad tutnjava nadjača govor** (u tišini se ništa ne mijenja). SHOFE_GOVORNICI_PRIPREMA=0
# = bez filtra (kao do 0.99.51), =<Hz> druga granica. 200 Hz (kao transkripcija) odreže i osnovni ton muškog glasa.
FILTAR_HZ = 80
CILJ_DBFS = -23.0   # razina glasnog dijela (95. percentil okvira od 30 ms) nakon filtra
PRIPREMA_ZADANO = True   # M19.1b4b: bez SHOFE_GOVORNICI_PRIPREMA → filtar FILTAR_HZ (samo uz jaku tutnjavu)


def _priprema_hz():
    """Granica filtra niskih iz SHOFE_GOVORNICI_PRIPREMA (prazno = zadano FILTAR_HZ od 0.99.52, 0 = bez pripreme,
    „da” = FILTAR_HZ)."""
    v = os.environ.get("SHOFE_GOVORNICI_PRIPREMA", "").strip().lower()
    if not v:
        return FILTAR_HZ if PRIPREMA_ZADANO else None
    if v in ("0", "ne", "false", "off"):
        return None
    if v in ("1", "da", "true", "on"):
        return FILTAR_HZ
    try:
        hz = int(float(v.replace(",", ".")))
    except ValueError:
        return FILTAR_HZ
    return hz if hz > 1 else None


def pripremi_zvuk(src, samples, ucitaj=None):
    """Zvuk za govornike (samo uz SHOFE_GOVORNICI_PRIPREMA): kad tutnjava nadjača govor (transcribe.tutnjava_db ≥
    TUTNJAVA_PRAG_DB), filtar niskih i glasnoća na CILJ_DBFS; inače isti objekt. → (zvuk, podaci za govornici.json ili None)."""
    import math
    import numpy as np
    import transcribe as T
    hz = _priprema_hz()
    if hz is None:
        return samples, None
    tut = T.tutnjava_db(samples, SR)
    if tut is None or tut < T.TUTNJAVA_PRAG_DB:
        return samples, None
    zvuk = (ucitaj or T.load_audio)(src, SR, T.filtar_niskih(hz))
    podaci = {"tutnjava_db": tut, "filtar_hz": hz, "razina_dbfs": T.razina_dbfs(zvuk, SR), "pojacano_db": 0.0}
    raz = podaci["razina_dbfs"]
    if raz is not None and raz < CILJ_DBFS - 1.0:
        vrh = float(np.percentile(np.abs(zvuk), 99.99)) if len(zvuk) else 0.0
        poj = CILJ_DBFS - raz
        if vrh > 0:
            poj = min(poj, 20 * math.log10(0.99 / vrh))   # vrhovi ne smiju preko 0 dBFS
        if poj >= 1.0:
            zvuk = np.clip(zvuk * np.float32(10 ** (poj / 20)), -1.0, 1.0).astype(np.float32)
            podaci["pojacano_db"] = round(poj, 1)
    return zvuk, podaci


# M18.4b1b (ODLUKE.md): u buci auta Shofe gubi **najtišeg** govornika (AMI EN2002a + 10 dB: A −48 dBFS 100 → 17 %,
# glasniji 75 %) — segmentacija ga ne čuje kroz buku u govornom pojasu. Pokus: stacionarnu buku (procjena iz
# najtiših okvira) oduzeti **samo za segmentaciju**; glas (CAM++) za grupiranje i provjeru dolazi iz izvornog
# zvuka, jer čišćenje mijenja boju glasa. SHOFE_GOVORNICI_CISCENJE=spektar | afftdn (ffmpeg); „+glas” = i glas iz
# očišćenog zvuka (za usporedbu). Na sintetskim glasovima pomaže (tihi −12 dB u SNR 0: 28 → 40 / 52), ali na AMI-ju
# u buci auta ne: „bez govornika” 326 → 230, a duge rečenice 64 → 54 % (glasniji B se izgubi); tišina ista.
# Zato je do 0.99.51 bilo isključeno. M19.1b4b: uz filtar niskih i današnje grupiranje pomaže (AMI EN2002a + 10 dB
# filtar 76 → filtar + spektar 80 %, najtiši A 47 → 70 %) → **zadano 0.99.52 samo kad se uključio filtar** (jaka
# tutnjava); bez tutnjave ništa. SHOFE_GOVORNICI_CISCENJE=0 = bez čišćenja; =spektar | afftdn uvijek (mjerenje).
CISCENJE_METODE = ("spektar", "afftdn")
CISCENJE_U_BUCI = "spektar"   # M19.1b4b: zadano čišćenje kad je priprema (filtar) uključena
CISCENJE_N = 512          # okvir STFT-a (32 ms na 16 kHz), pomak pola okvira, korijen-Hann (savršena rekonstrukcija)
CISCENJE_BLOK_S = 30.0    # buka se procjenjuje po bloku od 30 s (auto ubrzava, cesta se mijenja)
CISCENJE_TIHI_UDIO = 0.15  # najtiših 15 % okvira bloka (po govornom pojasu) = procjena buke
CISCENJE_ALFA = 2.0       # preoduzimanje (spektralno oduzimanje s viškom: manje „glazbenog šuma”)
CISCENJE_POD = 0.1        # najmanje pojačanje snage (−10 dB): buka se priguši, ne izbriše
AFFTDN = "afftdn=nr=24:nf=-50:tn=1"


def _ciscenje(u_buci=False):
    """(metoda, i_glas) iz SHOFE_GOVORNICI_CISCENJE ili (None, False). Bez prekidača: CISCENJE_U_BUCI kad je
    u_buci (filtar niskih se uključio zbog jake tutnjave), inače ništa."""
    v = os.environ.get("SHOFE_GOVORNICI_CISCENJE", "").strip().lower()
    if not v:
        return (CISCENJE_U_BUCI, False) if u_buci and CISCENJE_U_BUCI else (None, False)
    glas = v.endswith("+glas")
    v = v.removesuffix("+glas")
    if v in ("1", "da", "true", "on"):
        v = "spektar"
    return (v, glas) if v in CISCENJE_METODE else (None, False)


def _okviri(x, n):
    """Okviri s pola preklopa i korijen-Hann prozorom (rfft) i broj uzoraka za rekonstrukciju."""
    import numpy as np
    h = n // 2
    m = max(1, -(-len(x) // h) + 1)
    xp = np.zeros((m + 1) * h, np.float32)
    xp[h:h + len(x)] = x
    idx = np.arange(m)[:, None] * h + np.arange(n)[None, :]
    w = np.sqrt(np.hanning(n + 1)[:n]).astype(np.float32)   # periodični Hann: zbroj w² s pola preklopa = 1
    return np.fft.rfft(xp[idx] * w, axis=1), w, len(xp)


def ocisti_spektar(x, sr=SR, n=CISCENJE_N, blok_s=CISCENJE_BLOK_S, tihi=CISCENJE_TIHI_UDIO, alfa=CISCENJE_ALFA,
                   pod=CISCENJE_POD):
    """Spektralno oduzimanje stacionarne buke (samo numpy): po bloku od `blok_s` buka = prosječni spektar snage
    najtiših `tihi` okvira (energija u govornom pojasu 300–3400 Hz), pojačanje po binu
    max(1 − alfa·buka / snaga, pod) uz snagu izglađenu po 3 okvira (manje glazbenog šuma). Ista duljina."""
    import numpy as np
    x = np.asarray(x, np.float32)
    if len(x) < n:
        return x.copy()
    h = n // 2
    blok = max(n * 4, int(blok_s * sr) // h * h)
    out = np.zeros(len(x) + n, np.float32)
    f = np.fft.rfftfreq(n, 1 / sr)
    pojas = (f >= 300) & (f <= 3400)
    for p in range(0, len(x), blok):
        # blok s pola okvira konteksta s obje strane; spaja se preklapanjem-zbrajanjem kao jedan signal
        a = max(0, p - h)
        dio = x[a:min(len(x), p + blok + h)]
        X, w, dl = _okviri(dio, n)
        P = (X.real ** 2 + X.imag ** 2).astype(np.float32)
        e = P[:, pojas].sum(axis=1)
        k = max(1, int(len(e) * tihi))
        tihi_okviri = np.argsort(e)[:k]
        N = P[tihi_okviri].mean(axis=0)
        Ps = P.copy()
        if len(P) >= 3:
            Ps[1:-1] = (P[:-2] + P[1:-1] + P[2:]) / 3
        G = np.sqrt(np.maximum(1.0 - alfa * N[None, :] / np.maximum(Ps, 1e-12), pod)).astype(np.float32)
        y = np.fft.irfft(X * G, n, axis=1).astype(np.float32) * w
        rek = np.zeros(dl, np.float32)
        for i in range(len(y)):
            rek[i * h:i * h + n] += y[i]
        rek = rek[h:h + len(dio)]
        # u izlaz ide samo dio [p, p + blok) (kontekst je samo za rubne okvire)
        s0 = p - a
        kom = rek[s0:s0 + min(blok, len(x) - p)]
        out[p:p + len(kom)] = kom
    return out[:len(x)]


def pomijesaj_s_izvornim(izvorni, ocisceni, udio):
    """M21.1b (observation adding): udio·izvorni + (1 − udio)·očišćeni, float32, ista duljina. Za ocisti_spektar
    to je isto što i pojačanje po binu udio + (1 − udio)·G (STFT sa savršenom rekonstrukcijom je linearan)."""
    import numpy as np
    u = np.float32(min(1.0, max(0.0, float(udio))))
    x = np.asarray(izvorni, np.float32)
    c = np.asarray(ocisceni, np.float32)
    return (u * x + (np.float32(1.0) - u) * c).astype(np.float32)


def ocisti_za_segmentaciju(src, samples, ucitaj=None, u_buci=False):
    """Zvuk za segmentaciju (SHOFE_GOVORNICI_CISCENJE, ili zadano u_buci — M19.1b4b) → (zvuk_segmentacije,
    zvuk_glasa, podaci ili None). Bez čišćenja oba su isti objekt `samples`."""
    metoda, i_glas = _ciscenje(u_buci)
    if metoda is None:
        return samples, samples, None
    if metoda == "afftdn":
        import transcribe as T
        cist = (ucitaj or T.load_audio)(src, SR, AFFTDN)
        if len(cist) != len(samples):   # ffmpeg ponekad doda / makne koji uzorak na kraju
            import numpy as np
            cist = np.resize(cist, len(samples)) if len(cist) > len(samples) else \
                np.concatenate([cist, np.zeros(len(samples) - len(cist), np.float32)])
    else:
        cist = ocisti_spektar(samples)
    return cist, (cist if i_glas else samples), {"metoda": metoda, "glas_iz_ociscenog": i_glas}


def korak_za(trajanje, korak=None):
    """Pomak prozora segmentacije u sekundama: zadani ili po duljini snimke, unutar (0, 10]."""
    if korak is None:
        korak = KORAK_DUGO if trajanje >= DUGA_SNIMKA else KORAK_KRATKO
    return min(PROZOR, max(0.1, float(korak)))


# ---------------------------------------------------------------- modeli

def models_dir():
    env = os.environ.get("SHOFE_MODELI")
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Shofe" / "modeli"
    return Path.home() / ".cache" / "shofe" / "modeli"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _download(url, dest):
    tmp = dest.with_name(dest.name + ".dio")
    print(f"  skidam {url.rsplit('/', 1)[-1]} ...")
    req = urllib.request.Request(url, headers={"User-Agent": f"shofe/{version()}"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(dest)


def ensure_models(d=None, glas=None):
    """Vrati (segmentacija, glas) putanje; skine što nedostaje. Kriva kontrolna suma → upozorenje
    (autori su modele već jednom zamijenili novom verzijom), ne prekid. glas: ključ iz GLASOVI
    (None = SHOFE_GOVORNICI_GLAS ili zadani); zadani model glasa se skida uvijek (doctor, brzina)."""
    d = Path(d or models_dir())
    d.mkdir(parents=True, exist_ok=True)
    glas = glas or model_glasa()
    potrebni = dict(MODELS)
    ime_glasa, *podaci = GLASOVI[glas]
    potrebni[ime_glasa] = tuple(podaci)
    out = {}
    for name, (url, digest, _lic) in potrebni.items():
        dest = d / name
        if not dest.exists():
            print(f"Prvo pokretanje: skidam model za prepoznavanje govornika u {d}")
            raw = d / url.rsplit("/", 1)[-1]
            try:
                _download(url, raw)
            except Exception as e:
                die(f"ne mogu skinuti {url}: {e}\nProvjeri internet (treba samo prvi put).")
            if sha256(raw) != digest:
                print(f"  Upozorenje: {raw.name} ima drugu kontrolnu sumu nego što je Shofe provjerio "
                      f"(autor je možda objavio novu verziju). Nastavljam.")
            if raw.name.endswith(".tar.bz2"):
                with tarfile.open(raw, "r:bz2") as t:
                    m = t.getmember(f"{SEG_TAR}/model.onnx")  # int8 je brži, ali lošiji (vidi ODLUKE.md)
                    with t.extractfile(m) as src, open(dest, "wb") as f:
                        shutil.copyfileobj(src, f)
                    lic = t.getmember(f"{SEG_TAR}/LICENSE")
                    with t.extractfile(lic) as src:
                        (d / "segmentacija-LICENSE.txt").write_bytes(src.read())
                raw.unlink()
            else:
                raw.replace(dest)
        out[name] = dest
    return out["segmentacija.onnx"], out[ime_glasa]


# ---------------------------------------------------------------- diarizacija

def _seg_config(so, seg, korak):
    """Postavke segmentacije s pomakom prozora; stariji sherpa-onnx (< 1.13.6) nema `window_shift_ratio`
    pa radi sa svojih 1 s (sporije, isti rezultat)."""
    try:
        return so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg), window_shift_ratio=korak / PROZOR)
    except TypeError:
        if korak != KORAK_KRATKO:
            print("Napomena: stari sherpa-onnx — govornici rade sporije. Ubrzaj: python doctor.py --popravi")
        return so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg))


def _sherpa(samples, seg, emb, threads, korak, num_clusters=-1, threshold=PRAG):
    try:
        import sherpa_onnx as so
    except ImportError:
        die("sherpa-onnx nije instaliran. Pokreni: python doctor.py --popravi")
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=_seg_config(so, seg, korak_za(len(samples) / SR, korak)), num_threads=threads),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(emb), num_threads=threads),
        clustering=so.FastClusteringConfig(num_clusters=num_clusters, threshold=threshold),
        min_duration_on=MIN_GOVOR, min_duration_off=MIN_PAUZA)
    if not cfg.validate():
        die("postavke za prepoznavanje govornika nisu ispravne (modeli oštećeni? obriši mapu modela)")
    res = so.OfflineSpeakerDiarization(cfg).process(samples).sort_by_start_time()
    return [(float(s.start), float(s.end), int(s.speaker)) for s in res]


# M20.1c3a: niti za modele govornika (sherpa-onnx segmentacija i glas, onnxruntime dopuna / podjela) = fizičke
# jezgre, najviše 8 (0.99.59; do 0.99.58 `min(8, logičkih)`). Lanac 15 min (4 vCPU = 2 fizičke jezgre, isti zvuk):
# 2 niti 1,12× (EPYC 9V45) / 1,15× (EPYC 7763) brže od 4, odsječci posve isti — kao Parakeet (M20.1c2) i zadano
# samog onnxruntimea. SHOFE_GOVORNICI_NITI=N je mjerni prekidač (PR lanca usporedi staro pravilo na istom stroju).
NITI_ENV = "SHOFE_GOVORNICI_NITI"
NITI_NAJVISE = 8


def niti_govornika(logickih=None, fizickih="?"):
    """Broj niti za govornike: SHOFE_GOVORNICI_NITI (mjerenje) ili fizičke jezgre (procesor.niti_parakeeta),
    najviše 8."""
    v = os.environ.get(NITI_ENV, "").strip()
    if v:
        try:
            return max(1, int(v))
        except ValueError:
            pass
    import procesor
    return max(1, min(NITI_NAJVISE, procesor.niti_parakeeta(logickih, fizickih)))


class _Stoperica:
    """Zbroji vrijeme po fazi u info["faze"] (s) — samo zapis, rezultat isti."""

    def __init__(self, info):
        self.faze = {} if info is None else info.setdefault("faze", {})
        self.t = time.perf_counter()

    def __call__(self, faza):
        t = time.perf_counter()
        self.faze[faza] = round(self.faze.get(faza, 0.0) + t - self.t, 2)
        self.t = t


def diarize(samples, n_speakers=None, threshold=PRAG, threads=None, models=None, do_refine=True, korak=None,
            spoji=SPOJI, info=None, samples_seg=None, dopuna=None, podjela=None):
    """samples: mono float32 16 kHz. Vrati [(od, do, indeks_govornika)] po vremenu.
    korak: pomak prozora segmentacije u s (None = po duljini snimke, vidi korak_za).
    Sherpa-onnx uvijek grupira sitno (prag `threshold`), pa grupiraj() spaja grozdove do `n_speakers` ili po
    pragu `spoji`, i refine() prebaci krivo pripisane odsječke. do_refine=False: samo sherpa-onnx kao prije
    M9.1b (s `n_speakers` u njegovom grupiranju). info (dict): ovdje se upiše kako su grozdovi spojeni.
    samples_seg (M18.4b1b): drugi zvuk iste duljine (očišćen od buke) za sherpa-onnx (segmentacija i sitno
    grupiranje); glasovi za grupiraj() i refine() i dalje iz `samples`.
    dopuna (M19.1b4c): postavke dopune propuštenog govora (_dopuna_postavke); None = iz SHOFE_GOVORNICI_DOPUNA.
    podjela (M19.1b4c2): postavke podjele dugih odsječaka po drugom govorniku (_podjela_postavke); None = iz
    SHOFE_GOVORNICI_PODJELA."""
    seg, emb = models or ensure_models()
    threads = threads or niti_govornika()
    if info is not None:
        info["niti"] = threads
    if len(samples) < SR:  # kraće od 1 s: nema se što dijeliti
        return []
    faza = _Stoperica(info)
    zseg = samples if samples_seg is None else samples_seg
    zadani = zadani_odsjecci()   # M19.1b: samo mjerenje (savršeni odsječci iz oznaka), inače None
    if zadani is not None:
        raw = sitno_iz_odsjecaka(samples, zadani, emb, threads, n_speakers, threshold, info)
    elif not do_refine:
        return _sherpa(zseg, seg, emb, threads, korak, n_speakers or -1, threshold)
    else:
        raw = _sherpa(zseg, seg, emb, threads, korak, -1, threshold)
    if zadani is None and n_speakers and len(set(k for *_, k in raw)) < n_speakers:
        # sitno grupiranje dalo manje grozdova nego ljudi (vrlo slični glasovi): sherpa-onnx s brojem
        raw = _sherpa(zseg, seg, emb, threads, korak, n_speakers, threshold)
        if info is not None:
            info["sherpa_s_brojem"] = True
    faza("sherpa")
    if len(set(k for *_, k in raw)) < 2 and not n_speakers:
        return raw
    ex = _embedder(emb, threads)
    embs = _segment_embeddings(ex, samples, raw)
    faza("glasovi")
    if info is not None and os.environ.get("SHOFE_GOVORNICI_DIJAG"):  # za mjerenje (tests/mjerenje_govornika.py)
        info["sitni_odsjecci"] = [[round(s, 2), round(e, 2), k] for s, e, k in raw]
        info["slicnosti"] = slicnosti_grozdova(raw, embs)
    spremi_glasove(raw, embs, n_speakers)   # M19.1b2: samo mjerenje (SHOFE_GOVORNICI_GLASOVI), inače ništa
    embs = centriraj(raw, embs, n=n_speakers, spoji=spoji, info=info)  # M19.1c2: samo mjerenje, inače isti
    raw = grupiraj(raw, embs, n=n_speakers, spoji=spoji, info=info)
    if info is not None and os.environ.get("SHOFE_GOVORNICI_DIJAG"):  # M19.1b: razina „grupirano” (prije refine)
        info["grupirani_odsjecci"] = [[round(s, 2), round(e, 2), k] for s, e, k in raw]
    faza("grupiranje")
    raw = refine(samples, raw, emb, threads, embs=embs, info=info)
    faza("refine")
    post = dopuna if dopuna is not None else _dopuna_postavke()   # M19.1b4c (main: zadano u buci)
    post_p = podjela if podjela is not None else _podjela_postavke()   # M19.1b4c2 (mjerni prekidač)
    if zadani is None and (post or post_p):
        cent = centri_glasova(raw, embs)   # prosječni glasovi nakon refinea (dopuna i podjela isti)
        sesija = _sesija_segmentacije(seg, threads) if (post and post_p) else None   # jedna za oboje
        prije = raw
        if post:
            raw = dopuni(samples, zseg, raw, embs, seg, emb, threads, post=post, info=info, ex=ex, sesija=sesija,
                         cent=cent)
            faza("dopuna")
        if post_p:
            raw = podijeli(samples, zseg, raw, cent, threads, post=post_p, info=info, sesija=sesija, ex=ex,
                           samo=prije, seg=seg, emb_model=emb)
            faza("podjela")
    return raw


ODSJECCI_ENV = "SHOFE_GOVORNICI_ODSJECCI"
GLASOVI_ENV = "SHOFE_GOVORNICI_GLASOVI"
GRUPIRANJE_ENV = "SHOFE_GOVORNICI_GRUPIRANJE"


def nacin_grupiranja():
    """M19.1b2: SHOFE_GOVORNICI_GRUPIRANJE (mjerenje / povratak): `staro` = grupiraj do 0.99.48."""
    return os.environ.get(GRUPIRANJE_ENV, "").strip().lower()


# M19.1c2 (ODLUKE.md, samo mjerenje): u buci model glasa svim glasovima doda zajednički smjer (buka), pa kosinusne
# sličnosti različitih ljudi narastu (CAM++ zh+en, EN2002a + 5 dB: grupirano 29 %). Centriranje (oduzmi prosječni
# glas snimke, kao VBx prije LDA / PLDA) to makne. Koji prosjek: `svi` = sav govor (težina trajanje; u tišini
# prevlada glavni govornik pa se oduzme dio njegova glasa), `sitni` = sitni grozdovi jednako, `grupe` = govornici
# prvog grupiranja jednako (dva prolaza). Bez prekidača glasovi su isti (Markov Shofe).
CENTAR_ENV = "SHOFE_GOVORNICI_CENTAR"
CENTRI = ("svi", "sitni", "grupe")
# Uvjetno (SHOFE_GOVORNICI_CENTAR_PRAG): centrira se samo kad su prosječni glasovi govornika prvog grupiranja
# međusobno slični u prosjeku barem toliko (paketi M19.1c1: buka auta 0,52–0,59, tišina 0,17–0,38).
CENTAR_PRAG_ENV = "SHOFE_GOVORNICI_CENTAR_PRAG"


def nacin_centra():
    """SHOFE_GOVORNICI_CENTAR: '' (zadano, bez centriranja) ili jedan od CENTRI; nepoznato → '' uz napomenu."""
    v = os.environ.get(CENTAR_ENV, "").strip().lower()
    if v in ("", "0", "ne", "no", "off"):
        return ""
    if v not in CENTRI:
        print(f"Napomena: {CENTAR_ENV}={v} nije poznat ({', '.join(CENTRI)}); glasovi se ne centriraju.")
        return ""
    return v


def prosjecni_glas(raw, embs, nacin, n=None, spoji=SPOJI):
    """Prosječni glas snimke za centriranje (jedinični vektori odsječaka; vidi CENTRI). None kad nema glasova."""
    import numpy as np
    if not any(v is not None for v in embs):
        return None
    if nacin == "svi":
        z, t = 0, 0.0
        for (s, e, _), v in zip(raw, embs):
            if v is not None:
                z, t = z + _unit(v) * (e - s), t + (e - s)
        return z / t if t > 0 else None
    oznake = [k for *_, k in raw] if nacin == "sitni" else [k for *_, k in grupiraj(raw, embs, n=n, spoji=spoji)]
    z = {}
    for (s, e, *_), v, k in zip(raw, embs, oznake):
        if v is not None:
            z[k] = z.get(k, 0) + _unit(v) * (e - s)
    return np.mean([_unit(x) for x in z.values()], axis=0) if z else None


def prag_centra():
    """SHOFE_GOVORNICI_CENTAR_PRAG kao broj ili None (centrira se uvijek)."""
    v = os.environ.get(CENTAR_PRAG_ENV, "").strip().replace(",", ".")
    try:
        return float(v) if v else None
    except ValueError:
        return None


def slicnost_govornika(raw, embs, n=None, spoji=SPOJI):
    """Prosječna kosinusna sličnost prosječnih glasova govornika prvog grupiranja (None: manje od dva)."""
    import numpy as np
    z = {}
    for (s, e, k), v in zip(grupiraj(raw, embs, n=n, spoji=spoji), embs):
        if v is not None:
            z[k] = z.get(k, 0) + v * (e - s)
    if len(z) < 2:
        return None
    C = np.stack([_unit(x) for x in z.values()])
    S = C @ C.T
    return float(S[np.triu_indices(len(C), 1)].mean())


def centriraj(raw, embs, nacin=None, n=None, spoji=SPOJI, info=None, prag=None):
    """M19.1c2 (samo mjerenje): glasovi minus prosječni glas snimke, ponovno jedinični. nacin=None:
    SHOFE_GOVORNICI_CENTAR; '' → isti popis glasova. prag=None: SHOFE_GOVORNICI_CENTAR_PRAG — ako je zadan,
    centrira se samo kad je slicnost_govornika ≥ prag. info: `centar` {nacin, duljina prosjeka, slicnost}."""
    import numpy as np
    nacin = nacin_centra() if nacin is None else nacin
    if not nacin:
        return embs
    prag = prag_centra() if prag is None else prag
    zapis = {"nacin": nacin}
    if prag is not None:
        sl = slicnost_govornika(raw, embs, n=n, spoji=spoji)
        zapis.update({"prag": prag, "slicnost": None if sl is None else round(sl, 3)})
        if sl is None or sl < prag:
            zapis["centrirano"] = False
            if info is not None:
                info["centar"] = zapis
            return embs
    m = prosjecni_glas(raw, embs, nacin, n=n, spoji=spoji)
    if m is None:
        return embs
    zapis.update({"duljina": round(float(np.linalg.norm(m)), 3), "centrirano": True})
    if info is not None:
        info["centar"] = zapis
    return [None if v is None else _unit(_unit(v) - m) for v in embs]


def spremi_glasove(raw, embs, n_speakers=None, put=None):
    """M19.1b2 (samo mjerenje, tests/mjerenje_grupiranja.py): ulaz u grupiraj() — sitni odsječci i glas svakog
    (float16) — u .npz na putu SHOFE_GOVORNICI_GLASOVI, da se grupiranje i refine mogu mjeriti bez zvuka i modela.
    Bez prekidača ne radi ništa (Markov Shofe)."""
    put = put or os.environ.get(GLASOVI_ENV, "").strip()
    if not put:
        return None
    import numpy as np
    dim = next((len(v) for v in embs if v is not None), 1)
    E = np.zeros((len(raw), dim), dtype=np.float16)
    ima = np.zeros(len(raw), dtype=bool)
    for i, v in enumerate(embs):
        if v is not None:
            E[i], ima[i] = v, True
    R = np.array([[s, e, k] for s, e, k in raw], dtype=np.float64).reshape(-1, 3)
    np.savez_compressed(put, raw=R, emb=E, ima=ima, broj=np.int64(n_speakers or 0))
    return put


def ucitaj_glasove(put):
    """Obrat od spremi_glasove: (raw [(od, do, k)], embs [vektor float32 ili None], broj ili None)."""
    import numpy as np
    d = np.load(put)
    raw = [(float(s), float(e), int(k)) for s, e, k in d["raw"]]
    embs = [(_unit(v.astype(np.float32)) if m else None) for v, m in zip(d["emb"], d["ima"])]
    return raw, embs, (int(d["broj"]) or None)


def zadani_odsjecci():
    """M19.1b (samo mjerenje, tests/mjerenje_govornika.py): SHOFE_GOVORNICI_ODSJECCI = put do JSON-a
    {"odsjecci": [[od, do, oznaka], …], "grozdovi": "sherpa" | "savrseni"} — odsječci umjesto segmentacije
    sherpa-onnxa (npr. savršeni iz oznaka riječi). None kad prekidač nije zadan (Markov Shofe)."""
    p = os.environ.get(ODSJECCI_ENV, "").strip()
    if not p:
        return None
    d = load_json(Path(p))
    ods = [(float(x[0]), float(x[1]), (x[2] if len(x) > 2 else None)) for x in d["odsjecci"]]
    return {"odsjecci": sorted(ods, key=lambda x: (x[0], x[1])), "grozdovi": d.get("grozdovi", "sherpa")}


def sitno_iz_odsjecaka(samples, zadani, emb_model, threads, n_speakers=None, threshold=PRAG, info=None):
    """M19.1b: sitni grozdovi za zadane odsječke, umjesto segmentacije i sitnog grupiranja sherpa-onnxa.
    grozdovi="savrseni": oznaka odsječka je grozd (savršeno sitno grupiranje → mjeri se samo grupiraj/refine);
    "sherpa": isto brzo grupiranje (FastClustering, isti prag) nad glasom svakog odsječka ≥ 1 s, kraći
    odsječci idu najbližem prosječnom glasu grozda. Prekratki (< MIN_GOVOR) se zanemaruju kao u sherpa-onnxu."""
    import numpy as np
    ods = [(s, e, g) for s, e, g in zadani["odsjecci"] if e - s >= MIN_GOVOR and e * SR <= len(samples) + SR]
    if not ods:
        return []
    if zadani.get("grozdovi") == "savrseni":
        ime = {g: i for i, g in enumerate(sorted({str(g) for *_, g in ods}))}
        raw = [(s, e, ime[str(g)]) for s, e, g in ods]
    else:
        import sherpa_onnx as so
        ex = _embedder(emb_model, threads)
        E = np.stack([_embed(ex, samples, s, e) for s, e, _ in ods])
        dugi = [i for i, (s, e, _) in enumerate(ods) if e - s >= 1.0] or list(range(len(ods)))

        def grupiraj_brzo(n):
            fc = so.FastClustering(so.FastClusteringConfig(num_clusters=n, threshold=threshold))
            return [int(x) for x in fc(np.ascontiguousarray(E[dugi], dtype=np.float32))]

        lab = grupiraj_brzo(-1) if len(dugi) > 1 else [0] * len(dugi)
        if n_speakers and len(set(lab)) < n_speakers <= len(dugi):
            lab = grupiraj_brzo(n_speakers)
        oznaka = dict(zip(dugi, lab))
        cent = {}
        for i, k in oznaka.items():
            cent[k] = cent.get(k, 0) + E[i] * (ods[i][1] - ods[i][0])
        cent = {k: _unit(v) for k, v in cent.items()}
        for i in range(len(ods)):
            if i not in oznaka:
                oznaka[i] = max(sorted(cent), key=lambda k: float(cent[k] @ E[i]))
        raw = [(s, e, oznaka[i]) for i, (s, e, _) in enumerate(ods)]
    if info is not None:
        info["zadani_odsjecci"] = {"broj": len(raw), "grozdovi": zadani.get("grozdovi", "sherpa"),
                                   "sitnih": len({k for *_, k in raw})}
    return sorted(raw)


def _segment_embeddings(ex, samples, raw, min_len=1.0):
    return [(_embed(ex, samples, s, e) if e - s >= min_len else None) for s, e, _ in raw]


def _unit(x):
    import numpy as np
    n = float(np.linalg.norm(x))
    return x / n if n > 0 else x


def slicnosti_grozdova(raw, embs):
    """{"a-b": sličnost prosječnih glasova} za sve parove grozdova s glasom (dijagnostika)."""
    vec = {}
    for (s, e, k), v in zip(raw, embs):
        if v is not None:
            vec[k] = vec.get(k, 0) + v * (e - s)
    ks = sorted(vec)
    c = {k: _unit(vec[k]) for k in ks}
    return {f"{a}-{b}": round(float(c[a] @ c[b]), 3) for i, a in enumerate(ks) for b in ks[i + 1:]}


def _tihi_ukljuceno():
    return os.environ.get("SHOFE_GOVORNICI_TIHI", "1").strip().lower() not in ("0", "ne", "no", "false", "off")


def _pohlepno_spoji(cent, tez, prag):
    """Grupe ključeva: uvijek najsličniji par (prosjek glasova × težina) dok je sličnost ≥ prag.
    cent {k: vektor (zbroj, ne mora biti jedinični)}. Vrati [(skup ključeva, zbroj vektora, težina)]."""
    grupe = [({k}, cent[k], tez[k]) for k in sorted(cent)]
    while len(grupe) > 1:
        c = [_unit(g[1]) for g in grupe]
        i, j, sim = max(((i, j, float(c[i] @ c[j])) for i in range(len(grupe)) for j in range(i + 1, len(grupe))),
                        key=lambda t: t[2])
        if sim < prag:
            break
        a, b = grupe[i], grupe[j]
        grupe[i] = (a[0] | b[0], a[1] + b[1], a[2] + b[2])
        del grupe[j]
    return grupe


def _tihi_postavke():
    """M18.4b2b (mjerni prekidači): SHOFE_GOVORNICI_TIHI_PRAG — od koje sličnosti se komadići zbrajaju u skupinu
    (zadano SPOJI); SHOFE_GOVORNICI_TIHI_MIN_S — koliko govora treba skupini bez --broj: broj sekundi, ili
    `grozd` = granica pravog grozda kao do 0.99.44 (M18.4b2c; zadano granica, ali najviše SKUPINA_BEZ_BROJA_MAX_S).
    Vrati (prag ili None, min_s: broj, "grozd" ili None)."""
    def broj(ime):
        v = os.environ.get(ime, "").strip().replace(",", ".")
        try:
            return float(v) if v else None
        except ValueError:
            return None
    min_s = os.environ.get("SHOFE_GOVORNICI_TIHI_MIN_S", "").strip().lower()
    return broj("SHOFE_GOVORNICI_TIHI_PRAG"), ("grozd" if min_s == "grozd" else broj("SHOFE_GOVORNICI_TIHI_MIN_S"))


RAZLICITI_ENV = "SHOFE_GOVORNICI_RAZLICITI"
RAZLICITI_PAR = 0.7      # par prirodnih govornika barem ovoliko sličan = vjerojatno isti čovjek
RAZLICITI_RAZL = 0.4     # skupina komadića mora biti od svih govornika manje slična od ovoga …
RAZLICITI_RAZMAK = 0.25  # … i barem toliko manje slična nego što je par sličan međusobno
RAZLICITI_MIN_S = 5.0    # … i imati barem toliko govora
RAZLICITI_ZADANO = True
RAZLICITI_ODLOMLJEN_RAZMAK = 0.05  # nakon takve zamjene nova skupina zamjene ne smije biti sličnija od para − ovo


def _razliciti_postavke():
    """M19.1d: SHOFE_GOVORNICI_RAZLICITI = 0 / 1 ili „par,razl,razmak,min_s”. Vrati rječnik ili None (isključeno)."""
    v = os.environ.get(RAZLICITI_ENV, "").strip().lower()
    if not v:
        on = RAZLICITI_ZADANO
    elif v in ("0", "ne", "no", "false", "off", "staro"):
        on = False
    else:
        on = True
    if not on:
        return None
    out = {"par": RAZLICITI_PAR, "razl": RAZLICITI_RAZL, "razmak": RAZLICITI_RAZMAK, "min_s": RAZLICITI_MIN_S}
    dijelovi = [x for x in v.replace(";", ",").split(",")] if "," in v or ";" in v else []
    for kljuc, x in zip(("par", "razl", "razmak", "min_s"), dijelovi):
        try:
            out[kljuc] = float(x)
        except ValueError:
            pass
    return out


def skupina_bez_broja_s(granica_komadica_s, zadano=None):
    """M18.4b2c: koliko govora treba skupini tihih komadića bez --broj. granica_komadica_s: granica pravog grozda
    prvog prolaza; zadano: iz _tihi_postavke (broj, "grozd" ili None)."""
    g = granica_komadica_s or 0.0
    if zadano == "grozd":
        return max(g, SKUPINA_MIN_S)           # do 0.99.44
    if zadano is not None:
        return max(float(zadano), 0.0)
    return max(min(g, SKUPINA_BEZ_BROJA_MAX_S), SKUPINA_MIN_S)


def _tihe_skupine(raw, embs, out, info, n, spoji, spoji_mali, dijag=None):
    """M18.4b2: skupine komadića jednog glasa koje treba proglasiti govornicima (vidi SPOJI_SIGURNO).
    out: rezultat prvog grupiranja, info: njegov opis. Vrati [{"kljuc", "clanovi", "govori_s", "slicnost"}].
    dijag (dict, M18.4b2b): ovdje se upišu sve skupine i zašto (ni)su izabrane, i sličnost svakog komadića
    s najbližim govornikom prvog prolaza."""
    kom = {g["grozd"] for g in info.get("grozdovi", []) if g.get("komadic")}
    if not kom:
        return []
    # govornici iz prvog prolaza: prosječan glas (bez odsječaka komadića — oni su upravo pitanje)
    zg, tg = {}, {}
    for (s, e, k), v, (*_, k0) in zip(out, embs, raw):
        if v is not None and k0 not in kom:
            zg[k] = zg.get(k, 0) + v * (e - s)
            tg[k] = tg.get(k, 0.0) + (e - s)
    if not zg:
        return []
    prag_skupine, min_s_zadan = _tihi_postavke()
    razl = _razliciti_postavke() if n else None
    parovi = []
    if n:
        prirodni = _pohlepno_spoji(zg, tg, SPOJI_SIGURNO)
        mjesta = n - len(prirodni)
        if razl:
            # M19.1d: parovi prirodnih govornika sličniji od RAZLICITI_PAR — vjerojatno isti čovjek (u buci glas
            # jednog čovjeka ima dva „lica”); jasno drugačija skupina smije uzeti mjesto jednog od njih
            cpr = [_unit(g[1]) for g in prirodni]
            parovi = sorted(((float(cpr[i] @ cpr[j]), i, j) for i in range(len(cpr)) for j in range(i + 1, len(cpr))
                             if float(cpr[i] @ cpr[j]) >= razl["par"]), reverse=True)
        if mjesta <= 0 and not parovi and dijag is None:
            return []
        prag, min_s = spoji, SKUPINA_MIN_S
    else:
        prirodni = [({k}, zg[k], tg[k]) for k in zg]
        mjesta = 1 << 30
        prag, min_s = min(spoji, spoji_mali), skupina_bez_broja_s(info.get("granica_komadica_s"), min_s_zadan)
    zk, tk = {}, {}
    for (s, e, k), v in zip(raw, embs):
        if k in kom and v is not None:
            zk[k] = zk.get(k, 0) + v * (e - s)
            tk[k] = tk.get(k, 0.0) + (e - s)
    if not zk:
        return []
    govor = {}
    for s, e, k in raw:  # sav govor komadića (i odsječci bez glasa)
        govor[k] = govor.get(k, 0.0) + (e - s)
    cp = [_unit(g[1]) for g in prirodni]
    kandidati, sve = [], []
    for clanovi, z, _ in _pohlepno_spoji(zk, tk, spoji if prag_skupine is None else prag_skupine):
        g = sum(govor[k] for k in clanovi)
        c = _unit(z)
        sim = max(float(c @ x) for x in cp)
        sk = {"kljuc": int(min(clanovi)), "clanovi": sorted(int(k) for k in clanovi),
              "govori_s": round(g, 1), "slicnost": round(sim, 3), "_c": c}
        sve.append(sk)
        if (g >= min_s and sim < prag) or (razl and n and g >= razl["min_s"] and sim < razl["razl"]):
            kandidati.append(sk)
    izabrani, iskoristeni = [], set()
    for k in sorted(kandidati, key=lambda x: (-(x["govori_s"] >= min_s and x["slicnost"] < prag), -x["govori_s"])):
        if not all(float(k["_c"] @ x["_c"]) < prag for x in izabrani):
            continue
        if len(izabrani) < mjesta:   # slobodno mjesto (s M19.1d i manja, ali jasno drugačija skupina)
            izabrani.append(k)
            continue
        # M19.1d: nema slobodnog mjesta → jasno drugačija skupina zamijeni jedan par sličnih prirodnih govornika
        par = next((p for p in parovi if p[1] not in iskoristeni and p[2] not in iskoristeni
                    and k["slicnost"] <= p[0] - razl["razmak"] and k["slicnost"] < razl["razl"]), None)
        if par is not None:
            iskoristeni.update(par[1:])
            k["umjesto_para"] = round(par[0], 3)
            izabrani.append(k)
    if dijag is not None:
        ib = {id(k) for k in izabrani}
        for sk in sve:
            sk["razlog"] = ("izabrana" if id(sk) in ib else "malo govora" if sk["govori_s"] < min_s
                            else "sličan govorniku" if sk["slicnost"] >= prag else "nema mjesta")
        dijag.update({
            "mjesta": int(max(mjesta, 0)) if n else None, "prag": round(prag, 3), "min_s": round(min_s, 1),
            "prag_skupine": round(spoji if prag_skupine is None else prag_skupine, 3),
            "govornika_prvi": len(prirodni),
            "skupine": [{a: b for a, b in k.items() if a != "_c"} for k in sorted(sve, key=lambda x: -x["govori_s"])],
            # svaki komadić s glasom: sličnost s najbližim govornikom prvog prolaza
            "komadici": {str(int(k)): round(max(float(_unit(zk[k]) @ x) for x in cp), 3) for k in sorted(zk)},
        })
        if n and mjesta <= 0:
            return []
    return [{a: b for a, b in k.items() if a != "_c"} for k in izabrani]


def grupiraj(raw, embs, n=None, spoji=SPOJI, info=None, spoji_mali=SPOJI_MALI, tihi=None):
    """Spoji sitne grozdove sherpa-onnxa u govornike (M9.1b), uz tihe sudionike (M18.4b2): ako bi prvo
    grupiranje ostavilo istog čovjeka u dva govornika (s --broj) ili tihi glas samo u komadićima, komadići tog
    glasa postanu jedan pravi grozd i grupira se ponovno (`_tihe_skupine`). tihi=None: SHOFE_GOVORNICI_TIHI."""
    i1 = {}
    out = _grupiraj(raw, embs, n, spoji, i1, spoji_mali)
    if tihi is None:
        tihi = _tihi_ukljuceno()
    dijag = {} if os.environ.get("SHOFE_GOVORNICI_DIJAG") else None  # M18.4b2b: za mjerenje
    skupine = _tihe_skupine(raw, embs, out, i1, n, spoji, spoji_mali, dijag) if tihi else []
    if skupine:
        kljuc = {c: s["kljuc"] for s in skupine for c in s["clanovi"]}
        raw2 = [(s, e, kljuc.get(k, k)) for s, e, k in raw]
        i2 = {}
        out = _grupiraj(raw2, embs, n, spoji, i2, spoji_mali, prisilni={s["kljuc"] for s in skupine})
        i2["tihi"] = skupine
        i1 = i2
    if dijag:
        i1["tihi_dijag"] = dijag
    if n and nacin_grupiranja() != "staro":
        # M19.1d: par koji je pravilo različitih proglasilo istim čovjekom zamjena ne smije opet razdvojiti
        parovi = [s["umjesto_para"] for s in skupine if "umjesto_para" in s]
        odlomljen = min(min(parovi) - RAZLICITI_ODLOMLJEN_RAZMAK, SPOJI_SIGURNO) if parovi else None
        out, zamjene = zamijeni_skupine(raw, embs, out, n, odlomljen=odlomljen)
        if zamjene:
            i1["zamjene"] = zamjene
    if info is not None:
        info.update(i1)
    return out


ZAMJENA_FAKTOR = 2.0   # M19.1b2: dobitak razdvajanja mora biti barem toliko puta veći od gubitka rasformirane skupine
ZAMJENA_KORACI = 8


def _dvije_polovice(kljucevi, S, koraka=10):
    """Sferni 2-means nad jedinicama (zbroj glasova × trajanje): početak = dvije najmanje slične jedinice.
    Vrati (lijevo, desno) skupove ključeva ili None ako se ne da podijeliti."""
    import numpy as np
    ks = [k for k in kljucevi if float(np.linalg.norm(S[k])) > 0]
    if len(ks) < 2:
        return None
    c = {k: _unit(S[k]) for k in ks}
    a, b = min(((a, b) for i, a in enumerate(ks) for b in ks[i + 1:]), key=lambda p: float(c[p[0]] @ c[p[1]]))
    ca, cb = c[a], c[b]
    lijevo, desno = set(), set()
    for _ in range(koraka):
        l2 = {k for k in kljucevi if k in c and float(ca @ c[k]) >= float(cb @ c[k])}
        d2 = set(kljucevi) - l2
        if not l2 or not d2:
            return None
        if l2 == lijevo:
            break
        lijevo, desno = l2, d2
        ca = _unit(sum(S[k] for k in lijevo))
        cb = _unit(sum((S[k] for k in desno if k in c), 0 * ca))
    return lijevo, desno


def _nove_skupine(grupe, Z, S, dg, cilj, norma, zbroj, min_norma=1.0):
    """Kandidati za novu skupinu nakon što se dg spoji s `cilj`: (skup jedinica, dobitak cilja F).
    (a) podjela svake skupine na dvije (sferni 2-means); (b) „novo središte” u svakoj jedinici u: skupina svih
    jedinica kojima je glas jedinice u bliži od prosjeka vlastite skupine (bez njih samih), dvaput dorađeno.
    (b) nalazi i govornika čiji su sitni grozdovi raspršeni po više skupina (tihi sudionik, M18.4b2)."""
    import numpy as np
    g2 = {g: set(ks) for g, ks in grupe.items() if g != dg}
    g2[cilj] = g2[cilj] | grupe[dg]
    Z2 = {g: zbroj(ks) for g, ks in g2.items()}
    for c, ks in g2.items():
        if len(ks) < 2:
            continue
        pol = _dvije_polovice(sorted(ks, key=str), S)
        if pol:
            l, d = pol
            yield (d if norma(zbroj(d)) <= norma(zbroj(l)) else l), norma(zbroj(l)) + norma(zbroj(d)) - norma(Z2[c])
    jed = sorted((j for ks in g2.values() for j in ks), key=str)
    if len(jed) < 3:
        return
    gr_od = {j: g for g, ks in g2.items() for j in ks}
    V = np.stack([S[j] for j in jed]).astype(np.float64)
    nv = np.linalg.norm(V, axis=1)
    ima = nv > 0
    U = np.where(ima[:, None], V / np.where(ima, nv, 1.0)[:, None], 0.0)
    ostatak = np.stack([Z2[gr_od[j]] for j in jed]).astype(np.float64) - V   # skupina bez same jedinice
    no = np.linalg.norm(ostatak, axis=1)
    vlastita = np.where(no > 0, np.einsum("ij,ij->i", U, ostatak) / np.where(no > 0, no, 1.0), -1.0)
    zg = {g: Z2[g].astype(np.float64) for g in g2}
    F0 = sum(np.linalg.norm(z) for z in zg.values())
    gi = np.array([list(g2).index(gr_od[j]) for j in jed])
    imena = list(g2)
    vidjeno = set()
    for u in np.flatnonzero(nv >= min_norma):
        c = U[u]
        m = None
        for _ in range(2):
            m2 = (U @ c > vlastita) & ima
            m2[u] = m2[u] or m is None
            if not m2.any():
                break
            m = m2
            c = V[m].sum(axis=0)
            c = c / (np.linalg.norm(c) or 1.0)
        if m is None or not m.any():
            continue
        kljuc = m.tobytes()
        if kljuc in vidjeno:
            continue
        vidjeno.add(kljuc)
        F = np.linalg.norm(V[m].sum(axis=0))
        for k, g in enumerate(imena):
            F += np.linalg.norm(zg[g] - V[m & (gi == k)].sum(axis=0))
        # skupina koja bi ostala prazna nije dopuštena (broj govornika ostaje N)
        if any(not (~m & (gi == k)).any() for k in range(len(imena))):
            continue
        yield {jed[i] for i in np.flatnonzero(m)}, float(F - F0)


def zamijeni_skupine(raw, embs, out, n, faktor=ZAMJENA_FAKTOR, koraka=ZAMJENA_KORACI, odlomljen=None):
    """M19.1b2: s --broj N pohlepno spajanje (uvijek najsličniji par) zna ostaviti mali odlomljeni grozd kao
    „govornika”, a spojiti dva stvarna čovjeka (AMI EN2002a u buci auta: grozd od 24 s ostane sam, govornici B
    i C spojeni pri sličnosti 0,64 — u buci su glasovi svih bliži). Popravak po cilju sfernog k-meansa
    F = Σ |zbroj glasova skupine × trajanje|: rasformiraj skupinu d (spoji je s najbližom) i podijeli skupinu c
    na dvije (2-means po sitnim grozdovima unutar c), ako dobitak podjele ≥ faktor × gubitak spajanja.
    Jedinica = sitni grozd sherpa-onnxa unutar svoje skupine. odlomljen: od koje sličnosti s ostatkom je nova
    skupina „odlomljen dio istog čovjeka” (zadano SPOJI_SIGURNO; M19.1d: niže kad je par te sličnosti već proglašen
    istim čovjekom, da zamjena ne razdvoji opet dva lica istog čovjeka). Vrati (novi out, popis zamjena)."""
    import numpy as np
    jed_od = {}          # indeks odsječka → jedinica (sitni grozd, skupina)
    S, grupe = {}, {}
    for i, ((s, e, k0), (_, _, g), v) in enumerate(zip(raw, out, embs)):
        j = (k0, g)
        jed_od[i] = j
        S.setdefault(j, 0)
        if v is not None:
            S[j] = S[j] + v * (e - s)
        grupe.setdefault(g, set()).add(j)
    dim = next((len(v) for v in embs if v is not None), None)
    if dim is None or len(grupe) < 2:
        return out, []
    S = {j: (np.zeros(dim, dtype=np.float32) if isinstance(v, int) else v) for j, v in S.items()}
    norma = lambda x: float(np.linalg.norm(x))
    zbroj = lambda ks: sum((S[k] for k in ks), np.zeros(dim, dtype=np.float32))
    zamjene = []
    odlomljen = SPOJI_SIGURNO if odlomljen is None else min(odlomljen, SPOJI_SIGURNO)
    for _ in range(koraka):
        Z = {g: zbroj(ks) for g, ks in grupe.items()}
        najbolje = None
        for dg in grupe:
            # rasformirana skupina dg ide najbližoj (najmanji gubitak cilja F)
            gubitak, cilj = min(((norma(Z[dg]) + norma(Z[e]) - norma(Z[dg] + Z[e]), e) for e in grupe if e != dg),
                                key=lambda t: t[0])
            # dvije skupine istog čovjeka (sličnost ≥ SPOJI_SIGURNO, kao u _tihe_skupine) spajaju se bez dodatnog uvjeta
            isti = float(_unit(Z[dg]) @ _unit(Z[cilj])) >= SPOJI_SIGURNO
            f = 1.0 if isti else faktor
            for nova, dobitak in _nove_skupine(grupe, Z, S, dg, cilj, norma, zbroj):
                if dobitak < f * max(gubitak, 1e-9) or (najbolje is not None and dobitak - gubitak <= najbolje[0]):
                    continue
                # nova skupina ne smije biti samo odlomljen dio istog čovjeka (sličnost s ostatkom ≥ SPOJI_SIGURNO)
                zn = _unit(zbroj(nova))
                ostaci = [zbroj(ks - nova) for g, ks in grupe.items() if g != dg]
                ostaci.append(zbroj((grupe[cilj] | grupe[dg]) - nova))
                if max(float(zn @ _unit(o)) for o in ostaci if norma(o) > 0) >= odlomljen:
                    continue
                najbolje = (dobitak - gubitak, dg, cilj, nova, dobitak, gubitak)
        if najbolje is None:
            break
        _, dg, cilj, nova, dobitak, gubitak = najbolje
        rasformirana = grupe.pop(dg)
        grupe[cilj] |= rasformirana
        for g in grupe:
            grupe[g] -= nova
        grupe[dg] = set(nova)       # nova skupina dobije oznaku rasformirane
        grupe = {g: ks for g, ks in grupe.items() if ks}
        zamjene.append({"rasformirana": int(dg), "u": int(cilj), "nova_s": round(sum(
            (raw[i][1] - raw[i][0]) for i, j in jed_od.items() if j in nova), 1),
            "dobitak": round(dobitak, 1), "gubitak": round(gubitak, 1)})
    if not zamjene:
        return out, []
    skupina = {j: g for g, ks in grupe.items() for j in ks}
    return [(s, e, skupina[jed_od[i]]) for i, (s, e, _) in enumerate(out)], zamjene


def _grupiraj(raw, embs, n=None, spoji=SPOJI, info=None, spoji_mali=SPOJI_MALI, prisilni=()):
    """Spoji sitne grozdove sherpa-onnxa u govornike (M9.1b).
    1) komadić (grozd s < max(3 s, 2 % govora), najviše 20 s, ili bez ijednog odsječka ≥ 1 s) nije govornik:
       svaki njegov odsječak ide pravom grozdu najbližeg glasa (bez glasa: najbližem odsječku po vremenu);
       s --broj N i manje od N pravih grozdova najveći komadići s glasom postaju pravi;
    2) pravi grozdovi spajaju se po prosječnom glasu (zbroj glasova odsječaka × trajanje), uvijek najsličniji
       par: s n dok ih ne ostane n, bez n dok je najveća sličnost ≥ spoji; par u kojem jedan grozd ima manje od
       2 % govora (mali grozd, M9.2b) spaja se već od sličnosti spoji_mali.
    raw [(od, do, k)], embs [vektor ili None] za svaki odsječak. Vrati [(od, do, k)]."""
    import numpy as np
    segs = [list(x) for x in raw]
    dur, vec = {}, {}
    for (s, e, k), v in zip(segs, embs):
        dur[k] = dur.get(k, 0.0) + (e - s)
        if v is not None:
            vec[k] = vec.get(k, 0) + v * (e - s)
    ukupno = sum(dur.values())
    granica = min(KOMADIC_MAX, max(KOMADIC_S, KOMADIC_UDIO * ukupno))
    pravi = [k for k in dur if k in vec and (dur[k] >= granica or k in prisilni)]
    if n:
        for k in sorted((k for k in vec if k not in pravi), key=lambda k: -dur[k]):
            if len(pravi) >= n:
                break
            pravi.append(k)
    if not pravi:  # sve sami komadići (vrlo kratka snimka): ostavi kako je
        return [tuple(x) for x in segs]
    komadici = sorted(k for k in dur if k not in pravi)
    cent = {k: _unit(vec[k]) for k in pravi}

    def najblizi(v):
        return max(pravi, key=lambda k: float(cent[k] @ v))

    for i, ((s, e, k), v) in enumerate(zip(segs, embs)):
        if k in pravi:
            continue
        if v is None and k in vec:
            v = _unit(vec[k])
        if v is not None:
            segs[i][2] = najblizi(v)
    for i, (s, e, k) in enumerate(segs):  # bez glasa: najbliži odsječak pravog grozda po vremenu
        if k not in pravi:
            mid = (s + e) / 2
            j = min((j for j, x in enumerate(segs) if x[2] in pravi),
                    key=lambda j: max(0.0, segs[j][0] - mid, mid - segs[j][1]))
            segs[i][2] = segs[j][2]
    # spajanje pravih grozdova
    zbroj = {k: vec[k] for k in pravi}
    govor = {k: 0.0 for k in pravi}  # govor po grozdu zajedno s odsječcima komadića
    for (s, e, k), v, (*_, k0) in zip(segs, embs, raw):  # odsječci komadića sad pripadaju pravima
        govor[k] += e - s
        if v is not None and k0 not in pravi:
            zbroj[k] = zbroj[k] + v * (e - s)
    granica_mali = KOMADIC_UDIO * ukupno  # bez gornje granice od 20 s (M9.2b)
    spoji_mali = min(spoji, spoji_mali)

    def prag(a, b):
        return spoji_mali if min(govor[a], govor[b]) < granica_mali else spoji

    spojeno = {k: k for k in pravi}
    koraci = []
    while len(zbroj) > 1:
        ks = sorted(zbroj)
        c = {k: _unit(zbroj[k]) for k in ks}
        parovi = [(a, b, float(c[a] @ c[b])) for i, a in enumerate(ks) for b in ks[i + 1:]]
        if n:
            if len(zbroj) <= n:
                break
        else:
            parovi = [p for p in parovi if p[2] >= prag(p[0], p[1])]
            if not parovi:
                break
        a, b, sim = max(parovi, key=lambda t: t[2])
        mali = not n and sim < spoji
        zbroj[a] = zbroj[a] + zbroj.pop(b)
        govor[a] += govor.pop(b)
        for k, v in spojeno.items():
            if v == b:
                spojeno[k] = a
        koraci.append({"grozdovi": [int(a), int(b)], "slicnost": round(sim, 3), **({"mali": True} if mali else {})})
    out = [(s, e, spojeno[k]) for s, e, k in segs]
    if info is not None:
        ks = sorted(zbroj)
        c = {k: _unit(zbroj[k]) for k in ks}
        info.update({
            "prag_spajanja": None if n else spoji, "granica_komadica_s": round(granica, 1),
            "prag_malih": None if n else spoji_mali, "granica_malih_s": round(granica_mali, 1),
            "grozdovi": [{"grozd": int(k), "govori_s": round(dur[k], 1),
                          "komadic": k in komadici, "u": int(spojeno[k]) if k in spojeno else None} for k in sorted(dur)],
            "spajanja": koraci,
            "slicnost_preostalih": round(max((float(c[a] @ c[b]) for i, a in enumerate(ks) for b in ks[i + 1:]),
                                             default=0.0), 3),
            # mali grozdovi koji su ostali govornici: koliko govore i koliko su slični najbližem drugom glasu
            "mali": [{"grozd": int(k), "govori_s": round(govor[k], 1), "najblizi": int(j),
                      "slicnost": round(float(c[k] @ c[j]), 3)}
                     for k in ks if govor[k] < granica_mali and len(ks) > 1
                     for j in [max((j for j in ks if j != k), key=lambda j: float(c[k] @ c[j]))]],
        })
    return out


def _embedder(model, threads):
    import sherpa_onnx as so
    return so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=threads))


def _embed(ex, samples, od, do, max_len=12.0):
    import numpy as np
    if do - od > max_len:  # dugi odsječak: sredina je dovoljna i brža
        mid = (od + do) / 2
        od, do = mid - max_len / 2, mid + max_len / 2
    chunk = samples[int(od * SR):int(do * SR)]
    st = ex.create_stream()
    st.accept_waveform(SR, chunk)
    st.input_finished()
    e = np.asarray(ex.compute(st), dtype=np.float32)
    n = np.linalg.norm(e)
    return e / n if n > 0 else e


REFINE_ENV = "SHOFE_GOVORNICI_REFINE"
REFINE_ZADANO = False   # M19.1b3: mjerni prekidač — na stvarnom lancu u buci −1 do −2 boda (vidi ODLUKE.md)
REFINE_TIHO = 0.8       # M19.1b3: medijan sličnosti dugih odsječaka svom govorniku u tišini (AMI 0,80–0,87)
REFINE_BUKA_K = 2.0     # toliko puta manjak ispod REFINE_TIHO dodaje se pragu prebacivanja (buka auta: +0,2–0,3)
REFINE_TRAJANJE = 0.2   # + 0,2 / trajanje (s): glas kratkog odsječka je nesiguraniji (1 s: +0,2, 4 s: +0,05)
REFINE_DUGI_S = 3.0     # „dugi” odsječak za procjenu buke
REFINE_MIN_DUGIH = 5    # manje dugih odsječaka → bez procjene buke


def _refine_postavke():
    """M19.1b3: SHOFE_GOVORNICI_REFINE = pouzdanost / 1 (prag prema pouzdanosti glasa) ili „tiho,k,trajanje”;
    staro / 0 / prazno = prag 0,05 (zadano, REFINE_ZADANO). Vrati rječnik ili None (stari prag)."""
    v = os.environ.get(REFINE_ENV, "").strip().lower()
    if not v:
        if not REFINE_ZADANO:
            return None
    elif v in ("0", "ne", "no", "false", "off", "staro"):
        return None
    out = {"tiho": REFINE_TIHO, "k": REFINE_BUKA_K, "trajanje": REFINE_TRAJANJE}
    for kljuc, x in zip(("tiho", "k", "trajanje"), v.replace(";", ",").split(",") if "," in v or ";" in v else []):
        try:
            out[kljuc] = float(x)
        except ValueError:
            pass
    return out


def slicnost_dugih(raw, embs, min_s=REFINE_DUGI_S, min_broj=REFINE_MIN_DUGIH):
    """Medijan sličnosti glasa dugih odsječaka (≥ min_s) prosjeku svog govornika (bez sebe). Mjera koliko je glas
    pouzdan na ovoj snimci: u tišini 0,80–0,87, u buci auta 10 / 5 dB 0,64–0,80 (AMI, M19.1b3). None: premalo."""
    import numpy as np
    sums = {}
    for (s, e, k), v in zip(raw, embs):
        if v is not None:
            sums[k] = sums.get(k, 0) + v * (e - s)
    o = []
    for (s, e, k), v in zip(raw, embs):
        if v is None or e - s < min_s:
            continue
        rest = sums[k] - v * (e - s)
        n = float(np.linalg.norm(rest))
        if n < 1e-6:
            continue
        o.append(float(rest @ v) / n / (float(np.linalg.norm(v)) or 1.0))
    return float(np.median(o)) if len(o) >= min_broj else None


def refine(samples, raw, emb_model, threads=2, min_len=1.0, margin=0.05, rounds=2, embs=None, info=None):
    """Druga provjera nakon brzog grupiranja sherpa-onnxa (vidi ODLUKE.md): svaki odsječak (≥ 1 s)
    uspoređuje se s prosječnim glasom svakog govornika (bez sebe samog) i prebacuje kad mu je drugi
    govornik jasno bliži. Tako kratko pitanje ne ostane pripisano prethodnom govorniku.
    M19.1b3 (mjerni prekidač SHOFE_GOVORNICI_REFINE=pouzdanost): „jasno bliži” ovisi o pouzdanosti glasa —
    prag = margin + 0,2 / trajanje odsječka + 2 × (0,8 − medijan sličnosti dugih odsječaka svom govorniku).
    U buci auta glas pojedinog odsječka pogodi pravi prosjek tek ~85 % puta, pa prag 0,05 savršeno grupirane
    govornike kvari (100 → 85 %); na današnjem stvarnom grupiranju prekidač je 1–2 boda lošiji, pa nije zadan."""
    import numpy as np
    if len(set(k for *_, k in raw)) < 2:
        return raw
    segs = [list(x) for x in raw]
    if embs is None:
        embs = _segment_embeddings(_embedder(emb_model, threads), samples, raw, min_len)
    post = _refine_postavke()
    dodatak, sl = 0.0, None
    if post:
        sl = slicnost_dugih(raw, embs)
        if sl is not None:
            dodatak = post["k"] * max(0.0, post["tiho"] - sl)
    sums = {}  # zbroj glasova po govorniku, težina = trajanje
    for (s, e, k), v in zip(segs, embs):
        if v is not None:
            sums[k] = sums.get(k, 0) + v * (e - s)
    unit = lambda x: x / (np.linalg.norm(x) or 1.0)
    ukupno = 0
    for _ in range(rounds):
        moved = 0
        for seg, v in zip(segs, embs):
            if v is None:
                continue
            own = seg[2]
            d = seg[1] - seg[0]
            w = v * d
            rest = sums[own] - w
            if np.linalg.norm(rest) < 1e-6:  # jedini odsječak tog govornika s glasom
                continue
            sims = {k: float(unit(rest if k == own else c) @ v) for k, c in sums.items()}
            best = max(sims, key=sims.get)
            prag = margin + dodatak + (post["trajanje"] / max(d, 0.1) if post else 0.0)
            if best != own and sims[best] - sims[own] > prag:
                sums[own] = rest
                sums[best] = sums[best] + w
                seg[2] = best
                moved += 1
        ukupno += moved
        if not moved:
            break
    if info is not None:
        info["refine"] = {"nacin": "pouzdanost" if post else "staro",
                          "slicnost_dugih": None if sl is None else round(sl, 3),
                          "buka_dodatak": round(dodatak, 3), "prebaceno": ukupno}
    return [tuple(x) for x in segs]


# M19.1b4c (ODLUKE.md): dopuna propuštenog govora — mjerni prekidač SHOFE_GOVORNICI_DOPUNA. U buci auta
# segmentacija sherpa-onnxa (argmax powerseta pyannote segmentation-3.0: govor tek kad je „nitko” manje vjerojatan
# od nekog govornika) propusti tihi govor (AMI EN2002a + 10 dB: 144 rečenice bez ijednog odsječka). Ovdje isti model
# vlastitim pokretanjem (onnxruntime, dolazi s faster-whisperom) samo u rupama između odsječaka: govor = 1 − p(nitko)
# ≥ prag (niži od argmaxa), komad ≥ DOPUNA_MIN_S dobije govornika čijem je prosječnom glasu najbliži.
# Mjereno (ručno pokretanje 49445510163): EN2002a + 5 dB duge 49 → 55 % (najtiši 10 → 47 %), + 10 dB 80 → 81 %
# (bez govornika 144 → 61), ES2002a + 10 dB, tišina i VoxPopuli isti → **zadano 0.99.53, samo u buci** (kad se
# zbog tutnjave uključi filtar niskih, M19.1b4b); prag 0,2 lošiji (−1, kratke ES2002a −3).
DOPUNA_ZADANO_U_BUCI = True
DOPUNA_ENV = "SHOFE_GOVORNICI_DOPUNA"
DOPUNA_PRAG = 0.3       # vjerojatnost govora u rupi (argmax ≈ 0,5–0,6 kad su govornici razdvojeni)
DOPUNA_RUPA_S = 0.4     # kraće rupe između odsječaka se ne gledaju
DOPUNA_MIN_S = 0.4      # najkraći dopunjeni komad govora
DOPUNA_SPOJI_S = 0.3    # kraći prekid unutar dopunjenog komada se zatvori
DOPUNA_GLAS_S = 1.0     # glas komada iz barem toliko zvuka (kraći komad: proširi se unutar rupe)
DOPUNA_MIN_SLICNOST = 0.1   # glas komada toliko sličan barem jednom govorniku, inače se ne pripiše (šum)
SEG_POMAK = 270         # uzoraka između okvira segmentation-3.0 (metapodaci modela: receptive_field_shift)
SEG_POLJE = 991         # receptive_field_size
SEG_PROZOR = 160000     # 10 s


def _dopuna_postavke(u_buci=False):
    """SHOFE_GOVORNICI_DOPUNA: prazno = zadano (0.99.53: uključeno samo `u_buci`), 0 = isključeno, 1 / da = prag
    DOPUNA_PRAG uvijek, broj = prag govora, „prag,min_slicnost” = oboje. → rječnik ili None."""
    v = os.environ.get(DOPUNA_ENV, "").strip().lower()
    out = {"prag": DOPUNA_PRAG, "min_slicnost": DOPUNA_MIN_SLICNOST}
    if not v:
        return dict(out) if (u_buci and DOPUNA_ZADANO_U_BUCI) else None
    if v in ("0", "ne", "no", "false", "off", "staro"):
        return None
    if v not in ("1", "da", "true", "on"):
        for kljuc, x in zip(("prag", "min_slicnost"), v.replace(";", ",").split(",")):
            try:
                out[kljuc] = float(x.replace(":", "."))
            except ValueError:
                pass
    if not 0 < out["prag"] < 1:
        out["prag"] = DOPUNA_PRAG
    return out


def rupe(raw, trajanje, min_s=DOPUNA_RUPA_S):
    """Dijelovi snimke koje ne pokriva nijedan odsječak, dulji od min_s → [(od, do)]."""
    out, kraj = [], 0.0
    for s, e, _ in sorted(raw):
        if s - kraj >= min_s:
            out.append((kraj, s))
        kraj = max(kraj, e)
    if trajanje - kraj >= min_s:
        out.append((kraj, trajanje))
    return out


def _prozori_rupe(od, do, trajanje, prozor=SEG_PROZOR / SR):
    """Početci prozora od 10 s koji pokrivaju rupu s barem ~1 s okoline (kratka rupa: jedan prozor u sredini)."""
    if do - od <= prozor - 2:
        poc = [(od + do) / 2 - prozor / 2]
    else:
        poc, t = [], od - 1
        while True:
            poc.append(t)
            if t + prozor >= do + 1:
                break
            t += prozor / 2
    return sorted({round(min(max(0.0, p), max(0.0, trajanje - prozor)), 3) for p in poc})


def vjerojatnost_govora(sesija, x, od, do):
    """1 − p(nitko) iz segmentation-3.0 za okvire unutar [od, do) → (vremena središta okvira, vjerojatnosti).
    Prozori se preklapaju → prosjek po okviru."""
    import numpy as np
    trajanje = len(x) / SR
    ime = sesija.get_inputs()[0].name
    zbroj, broj = {}, {}
    for p in _prozori_rupe(od, do, trajanje):
        a = int(round(p * SR))
        w = np.zeros(SEG_PROZOR, np.float32)
        dio = x[a:a + SEG_PROZOR]
        w[:len(dio)] = dio
        y = sesija.run(None, {ime: w[None, None, :]})[0][0]
        govor = 1.0 - np.exp(y[:, 0])
        for i, g in enumerate(govor):
            t = (a + i * SEG_POMAK + SEG_POLJE / 2) / SR
            if od <= t < do and a + i * SEG_POMAK < a + len(dio):
                k = round(t, 4)
                zbroj[k] = zbroj.get(k, 0.0) + float(g)
                broj[k] = broj.get(k, 0) + 1
    t = sorted(zbroj)
    return np.array(t, np.float64), np.array([zbroj[k] / broj[k] for k in t], np.float32)


def komadi_govora(t, p, prag, min_s=DOPUNA_MIN_S, spoji_s=DOPUNA_SPOJI_S, korak=SEG_POMAK / SR):
    """Uzastopni okviri s p ≥ prag → [(od, do)]; prekidi < spoji_s se zatvore, komadi < min_s odbace."""
    out = []
    for ti, pi in zip(t, p):
        if pi < prag:
            continue
        a, b = ti - korak / 2, ti + korak / 2
        if out and a - out[-1][1] < spoji_s:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in out if b - a >= min_s]


def _sesija_segmentacije(seg, threads):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = max(1, threads)
    o.inter_op_num_threads = 1
    o.log_severity_level = 3
    return ort.InferenceSession(str(seg), sess_options=o, providers=["CPUExecutionProvider"])


def centri_glasova(raw, embs):
    """Prosječni glas (jedinični) po govorniku, težina = trajanje odsječka; embs poravnati s raw (None = kratak)."""
    import numpy as np
    sums = {}
    for (s, e, k), v in zip(raw, embs):
        if v is not None:
            sums[k] = sums.get(k, 0) + v * (e - s)
    return {k: _unit(c) for k, c in sums.items() if np.linalg.norm(c) > 1e-6}


def dopuni(samples, zseg, raw, embs, seg, emb_model, threads=2, post=None, info=None, sesija=None, ex=None, cent=None):
    """M19.1b4c (mjerni prekidač): govor u rupama između odsječaka (vlastita segmentacija s nižim pragom na `zseg`)
    → novi odsječci govornika s najbližim prosječnim glasom (glas iz `samples`). embs poravnati s raw (None = kratak)."""
    post = post or _dopuna_postavke()
    if not post or not raw:
        return raw
    cent = cent if cent is not None else centri_glasova(raw, embs)
    if not cent:
        return raw
    trajanje = len(samples) / SR
    sesija = sesija or _sesija_segmentacije(seg, threads)
    ex = ex or _embedder(emb_model, threads)
    novi, odbijeno, pregledano = [], 0, 0.0
    for a, b in rupe(raw, trajanje):
        pregledano += b - a
        t, p = vjerojatnost_govora(sesija, zseg, a, b)
        for s, e in komadi_govora(t, p, post["prag"]):
            s, e = max(a, s), min(b, e)
            if e - s < DOPUNA_MIN_S:
                continue
            gs, ge = s, e
            if ge - gs < DOPUNA_GLAS_S:   # glas iz barem 1 s, ali samo unutar rupe (ne tuđi odsječak)
                fali = (DOPUNA_GLAS_S - (ge - gs)) / 2
                gs, ge = max(a, gs - fali), min(b, ge + fali)
            v = _embed(ex, samples, gs, ge)
            sims = {k: float(c @ v) for k, c in cent.items()}
            best = max(sims, key=sims.get)
            if sims[best] < post["min_slicnost"]:
                odbijeno += 1
                continue
            novi.append((float(s), float(e), best))
    if info is not None:
        info["dopuna"] = {"prag": post["prag"], "min_slicnost": post["min_slicnost"], "rupa_s": round(pregledano, 1),
                          "komada": len(novi), "s": round(float(sum(e - s for s, e, _ in novi)), 1), "odbijeno": odbijeno}
    return sorted(list(raw) + novi)


# M19.1b4c2 (ODLUKE.md): podjela dugih odsječaka po drugom govorniku — mjerni prekidač SHOFE_GOVORNICI_PODJELA.
# Kriva kratka rečenica na AMI-ju u buci je većinom „u tuđem odsječku” (EN2002a + 10 dB: 484): sherpa-onnx odsječke
# istog grozda spaja, pa kratak odgovor („da”, „mhm”, 1 s) završi unutar tuđeg odsječka od 10–45 s, a refine
# gleda samo glas cijelog odsječka. Ovdje isti segmentation-3.0 (powerset: u prozoru od 10 s do 3 lokalna
# govornika, najviše 2 istodobno) vlastitim pokretanjem samo unutar dugih odsječaka: lokalni govornik koji
# prevladava u odsječku je „njegov”, a komad gdje govori neki drugi lokalni govornik (p ≥ prag, ≥ 0,4 s) dobije
# drugog govornika ako mu je glas komada jasno bliži (razlika ≥ PODJELA_RAZLIKA). Sam → izreže se iz odsječka;
# preko njega (oba lokalna govornika) → doda se odsječak u preklopu, a tuđi ostane cijel.
PODJELA_ZADANO_U_BUCI = False
PODJELA_ENV = "SHOFE_GOVORNICI_PODJELA"
PODJELA_PRAG = 0.5          # vjerojatnost da u okviru govori drugi lokalni govornik (sam ili preko)
PODJELA_RAZLIKA = 0.05      # glas komada bliži drugom govorniku nego svom barem za toliko (kao refine)
PODJELA_MIN_ODSJECAK_S = 2.0    # kraći odsječci se ne dijele
PODJELA_MIN_S = 0.4         # najkraći komad drugog govornika
PODJELA_SPOJI_S = 0.2       # kraći prekid unutar komada se zatvori
PODJELA_PREKLOP = 0.5       # udio okvira komada u kojima govori i „njegov” lokalni govornik → preklop, ne rez
POWERSET = ((), (0,), (1,), (2,), (0, 1), (0, 2), (1, 2))   # razredi segmentation-3.0 (pyannote Powerset 3, 2)


def _podjela_postavke(u_buci=False):
    """SHOFE_GOVORNICI_PODJELA: prazno = zadano (PODJELA_ZADANO_U_BUCI), 0 = isključeno, 1 / da = uključeno,
    broj = prag, „prag/razlika/preklop” (ili , ;) — preklop > 1 = uvijek izreži, nikad preklop. → rječnik ili None."""
    v = os.environ.get(PODJELA_ENV, "").strip().lower()
    out = {"prag": PODJELA_PRAG, "razlika": PODJELA_RAZLIKA, "preklop": PODJELA_PREKLOP}
    if not v:
        return dict(out) if (u_buci and PODJELA_ZADANO_U_BUCI) else None
    if v in ("0", "ne", "no", "false", "off", "staro"):
        return None
    if v not in ("1", "da", "true", "on"):
        for kljuc, x in zip(("prag", "razlika", "preklop"), v.replace(";", "/").replace(",", "/").split("/")):
            try:
                out[kljuc] = float(x.replace(":", "."))
            except ValueError:
                pass
    if not 0 < out["prag"] < 1:
        out["prag"] = PODJELA_PRAG
    return out


def vjerojatnost_drugog(sesija, x, od, do):
    """Unutar odsječka [od, do): po okviru vjerojatnost da govori lokalni govornik koji NIJE onaj što u odsječku
    prevladava (sam ili preko njega), i vjerojatnost da u tom okviru govori i „njegov”. Lokalni govornici su po
    prozoru (10 s) → „njegov” se traži u svakom prozoru posebno; prozori se preklapaju → prosjek po okviru.
    → (vremena središta okvira, p_drugi, p_njegov)."""
    import numpy as np
    trajanje = len(x) / SR
    ime = sesija.get_inputs()[0].name
    clan = np.array([[1.0 if j in c else 0.0 for j in range(3)] for c in POWERSET], np.float32)   # 7 × 3
    zbroj = {}
    for p in _prozori_rupe(od, do, trajanje):
        a = int(round(p * SR))
        w = np.zeros(SEG_PROZOR, np.float32)
        dio = x[a:a + SEG_PROZOR]
        w[:len(dio)] = dio
        y = np.exp(sesija.run(None, {ime: w[None, None, :]})[0][0])   # okviri × 7
        t = (a + np.arange(len(y)) * SEG_POMAK + SEG_POLJE / 2) / SR
        unutra = (t >= od) & (t < do) & (np.arange(len(y)) * SEG_POMAK < len(dio))
        if not unutra.any():
            continue
        aktivnost = y[unutra] @ clan                          # okviri × 3 lokalna govornika
        njegov = int(np.argmax(aktivnost.sum(axis=0)))
        drugi = np.array([any(j != njegov for j in c) for c in POWERSET], np.float32)
        p_drugi = y[unutra] @ drugi
        p_njegov = aktivnost[:, njegov]
        for ti, pd, pn in zip(t[unutra], p_drugi, p_njegov):
            k = round(float(ti), 4)
            z = zbroj.setdefault(k, [0.0, 0.0, 0])
            z[0] += float(pd)
            z[1] += float(pn)
            z[2] += 1
    t = sorted(zbroj)
    return (np.array(t, np.float64), np.array([zbroj[k][0] / zbroj[k][2] for k in t], np.float32),
            np.array([zbroj[k][1] / zbroj[k][2] for k in t], np.float32))


def _pokriveno(od, do, segs, osim):
    """Koliki dio [od, do) pokrivaju odsječci drugih govornika (ne `osim`)."""
    d = 0.0
    for s, e, k in segs:
        if k != osim:
            d += max(0.0, min(do, e) - max(od, s))
    return d / max(do - od, 1e-6)


def podijeli(samples, zseg, raw, cent, threads=2, post=None, info=None, sesija=None, ex=None, samo=None,
             seg=None, emb_model=None):
    """M19.1b4c2 (mjerni prekidač): unutar dugih odsječaka (`samo`: samo ti, npr. bez dopunjenih) komad drugog
    lokalnog govornika iz segmentation-3.0 (na `zseg`) → drugi govornik ako mu je glas komada (iz `samples`) jasno
    bliži. cent: prosječni glasovi (centri_glasova). Vrati nove odsječke po vremenu."""
    post = post or _podjela_postavke()
    if not post or not raw or not cent or len(cent) < 2:
        return raw
    if sesija is None or ex is None:
        seg_m, emb_m = (seg, emb_model) if seg and emb_model else ensure_models()
        sesija = sesija or _sesija_segmentacije(seg_m, threads)
        ex = ex or _embedder(emb_m, threads)
    samo = set(samo if samo is not None else raw)
    rezovi, dodano, dijag = {}, [], []
    pregledano, kandidata, odbijeno, preklop = 0.0, 0, 0, 0
    dijag_on = bool(os.environ.get("SHOFE_GOVORNICI_DIJAG"))   # mjerenje: svaki kandidat u govornici.json
    for i, (s, e, k) in enumerate(raw):
        if (s, e, k) not in samo or e - s < PODJELA_MIN_ODSJECAK_S or k not in cent:
            continue
        pregledano += e - s
        t, pd, pn = vjerojatnost_drugog(sesija, zseg, s, e)
        for a, b in komadi_govora(t, pd, post["prag"], min_s=PODJELA_MIN_S, spoji_s=PODJELA_SPOJI_S):
            a, b = max(s, a), min(e, b)
            if b - a < PODJELA_MIN_S or _pokriveno(a, b, raw, k) >= 0.5:
                continue   # već ima tuđi odsječak (preklop iz prve segmentacije)
            kandidata += 1
            gs, ge = a, b
            if ge - gs < DOPUNA_GLAS_S:   # glas iz barem 1 s (unutar odsječka: uključi i njegov glas → oprezno)
                fali = (DOPUNA_GLAS_S - (ge - gs)) / 2
                gs, ge = max(s, gs - fali), min(e, ge + fali)
            v = _embed(ex, samples, gs, ge)
            sims = {kk: float(c @ v) for kk, c in cent.items()}
            best = max(sims, key=sims.get)
            if dijag_on:
                dijag.append([round(a, 2), round(b, 2), k, best, round(sims[best] - sims[k], 3),
                              best != k and sims[best] - sims[k] >= post["razlika"]])
            if best == k or sims[best] - sims[k] < post["razlika"]:
                odbijeno += 1
                continue
            u = (t >= a) & (t < b)
            preko = bool(u.any() and float((pn[u] >= 0.5).mean()) >= post.get("preklop", PODJELA_PREKLOP))
            dodano.append((float(a), float(b), best))
            if preko:
                preklop += 1
            else:
                rezovi.setdefault(i, []).append((a, b))
    out = []
    for i, (s, e, k) in enumerate(raw):
        if i not in rezovi:
            out.append((s, e, k))
            continue
        kraj = s
        for a, b in sorted(rezovi[i]):
            if a - kraj > 0.05:
                out.append((float(kraj), float(a), k))
            kraj = max(kraj, b)
        if e - kraj > 0.05:
            out.append((float(kraj), float(e), k))
    if info is not None:
        info["podjela"] = {"prag": post["prag"], "razlika": post["razlika"], "preklop": post.get("preklop"),
                           "pregledano_s": round(pregledano, 1),
                           "kandidata": kandidata, "odbijeno": odbijeno, "komada": len(dodano),
                           "u_preklopu": preklop, "s": round(float(sum(b - a for a, b, _ in dodano)), 1)}
        if dijag_on:
            info["podjela"]["kandidati"] = dijag   # [od, do, njegov, najbliži glas, razlika sličnosti, prihvaćen]
    return sorted(out + dodano)


def relabel(raw):
    """Indekse modela → G1, G2… redom prvog javljanja. Vrati odsječke s 'govornik'."""
    names = {}
    out = []
    for s, e, k in sorted(raw):
        if k not in names:
            names[k] = f"G{len(names) + 1}"
        out.append({"od": round(s, 2), "do": round(e, 2), "govornik": names[k]})
    return out


def speaker_stats(segs, imena=None):
    tot = {}
    for s in segs:
        tot[s["govornik"]] = tot.get(s["govornik"], 0.0) + s["do"] - s["od"]
    allt = sum(tot.values()) or 1.0
    order = sorted(tot, key=lambda g: int(g[1:]))
    return [{"id": g, "ime": (imena or {}).get(g, ""), "govori_s": round(tot[g], 1),
             "udio": round(tot[g] / allt, 2)} for g in order]


# ---------------------------------------------------------------- riječi

PREKLOP_ZNATNO = 0.5   # M18.4b3b: riječ „u preklopu” odsječaka kad ih oba pokrivaju barem pola riječi
PREKLOP_TOL = 0.1      # M18.4b3c: riječ „stane” u odsječak i kad viri van najviše toliko s (granice odsječaka)
PREKLOP_NACINI = ("", "kraci", "stane", "dubina", "prijelaz")
# M19.2c3a (mjerni načini, SHOFE_GOVORNICI_PREKLOP): `dubina` — riječ u preklopu dobije govornika odsječka u kojem je
# najdublje (najveći razmak do bližeg ruba); `prijelaz` — `stane` kad jedan odsječak cijeli leži u drugome (kratka
# upadica preko tuđeg govora), `dubina` kad se odsječci samo djelomično preklapaju (prijelaz s jednog govornika na
# drugog: segmentacija razmaže granicu, a whisper piše jedan tok preko nje).
PREKLOP_ZADANO = "stane"   # M18.4b3c (0.99.47): AMI miješanih titlova 2,1–2,8 boda manje, rečenice iste
PREKLOP_STARO = ("0", "najvece", "staro", "ne")   # SHOFE_GOVORNICI_PREKLOP=najvece = do 0.99.46


def _nacin_preklopa(preklop):
    """Kako se govornik riječi bira u preklopu odsječaka dvaju govornika: '' (najveće preklapanje, do 0.99.46),
    'kraci' (M18.4b3b, mjerno) ili 'stane' (M18.4b3c, zadano od 0.99.47). `preklop=None` → SHOFE_GOVORNICI_PREKLOP
    ili zadano; '' / 'najvece' → staro."""
    if preklop is None:
        preklop = os.environ.get("SHOFE_GOVORNICI_PREKLOP", "") or PREKLOP_ZADANO
    if preklop is True:
        return "kraci"
    preklop = (preklop or "").strip().lower()
    if preklop in PREKLOP_STARO:
        return ""
    return preklop if preklop in PREKLOP_NACINI else PREKLOP_ZADANO


def _tol_preklopa(tol=None):
    if tol is not None:
        return float(tol)
    try:
        return float(os.environ.get("SHOFE_GOVORNICI_PREKLOP_TOL", "") or PREKLOP_TOL)
    except ValueError:
        return PREKLOP_TOL


def _govornik_preklopa(w, segs, nacin="", tol=PREKLOP_TOL):
    """(govornik, siguran). Govornik riječi: odsječak s najvećim preklapanjem.
    M18.4b3b `kraci` (samo na zahtjev): kad riječ znatno pokrivaju odsječci dvaju govornika (upadica, potvrda preko
    tuđe rečenice), govornik kraćeg odsječka.
    M18.4b3c `stane`: u takvom preklopu riječ dobije govornika najkraćeg odsječka u koji stane cijela (uz `tol` s);
    viri li van svih osim najdužeg — govornika najdužeg. Riječ koja cijela stane u kraći tuđi odsječak je `siguran`:
    izglađivanje otoka u assign_words je ne vraća onome preko čijeg govora je izgovorena."""
    best, bo = None, 0.0
    znatni = []
    for s in segs:
        if s["od"] >= w["e"]:
            break
        o = min(s["do"], w["e"]) - max(s["od"], w["s"])
        if o > bo:
            best, bo = s["govornik"], o
        if nacin and o > 0 and o >= PREKLOP_ZNATNO * max(w["e"] - w["s"], 1e-3):
            znatni.append(s)
    if nacin and len({s["govornik"] for s in znatni}) > 1:
        po_duljini = sorted(znatni, key=lambda s: (s["do"] - s["od"], s["od"]))
        if nacin == "kraci":
            return po_duljini[0]["govornik"], False
        if nacin in ("dubina", "prijelaz"):
            gnijezdo = any(a is not b and b["od"] <= a["od"] and a["do"] <= b["do"] for a in znatni for b in znatni
                           if a["govornik"] != b["govornik"])
            if nacin == "dubina" or not gnijezdo:
                naj = max(znatni, key=lambda s: (min(w["s"] - s["od"], s["do"] - w["e"]), -(s["do"] - s["od"])))
                return naj["govornik"], False
        for s in po_duljini[:-1]:
            if s["od"] - tol <= w["s"] and w["e"] <= s["do"] + tol:
                return s["govornik"], True
        return po_duljini[-1]["govornik"], False
    if best:
        return best, False
    # riječ u rupi između odsječaka: najbliži odsječak
    mid = (w["s"] + w["e"]) / 2
    near = min(segs, key=lambda s: 0 if s["od"] <= mid <= s["do"] else min(abs(s["od"] - mid), abs(s["do"] - mid)))
    return near["govornik"], False


def _overlap_speaker(w, segs, kraci=False, nacin=None, tol=PREKLOP_TOL):
    """Govornik riječi (vidi _govornik_preklopa); `kraci=True` = M18.4b3b, `nacin` 'kraci' | 'stane'."""
    return _govornik_preklopa(w, segs, nacin if nacin is not None else ("kraci" if kraci else ""), tol)[0]


def assign_words(words, segs, min_run=2, min_dur=0.5, odgovor=True, preklop=None, tol=None):
    """Svakoj riječi dodaj 'g'. Kratki otoci (manje od min_run riječi i kraći od min_dur s)
    unutar govora istog govornika pripisuju se tom govorniku: model zna promašiti granicu za riječ.
    M18.4b3: osim kad govornik prije otoka završi rečenicu — „Je li to istina?” „Je.” je odgovor drugoga.
    M18.4b3b: `preklop="kraci"` (ili SHOFE_GOVORNICI_PREKLOP=kraci; mjerni prekidač) — riječ u preklopu
    odsječaka dvaju govornika dobije govornika kraćeg odsječka.
    M18.4b3c (zadano od 0.99.47, `preklop=None`): `stane` — govornika najkraćeg odsječka u koji stane cijela (viri
    van → duži); otok od takvih riječi se ne izglađuje. `preklop=""` ili SHOFE_GOVORNICI_PREKLOP=najvece = do 0.99.46."""
    if not segs:
        return [dict(w) for w in words]
    nacin = _nacin_preklopa(preklop)
    tol = _tol_preklopa(tol)
    segs = sorted(segs, key=lambda s: s["od"])
    par = [_govornik_preklopa(w, segs, nacin, tol) for w in words]
    labs = [g for g, _ in par]
    sigurni = [x for _, x in par]
    # izgladi otoke
    i = 0
    while i < len(labs):
        j = i
        while j + 1 < len(labs) and labs[j + 1] == labs[i]:
            j += 1
        if 0 < i and j < len(labs) - 1 and labs[i - 1] == labs[j + 1] != labs[i]:
            dur = words[j]["e"] - words[i]["s"]
            if j - i + 1 < min_run and dur < min_dur and not (odgovor and je_kraj_recenice(
                    words[i - 1].get("w") or words[i - 1].get("t") or "")) and not any(sigurni[i:j + 1]):
                for k in range(i, j + 1):
                    labs[k] = labs[i - 1]
        i = j + 1
    out = []
    for w, g, g0 in zip(words, labs, (g for g, _ in par)):
        w = dict(w)
        w["g"] = g
        if g0 and g0 != g:
            w["g0"] = g0   # M18.4b3d: izglađen otok — titl zna da je to bio drugi glas (potvrda „aha” se izostavi)
        out.append(w)
    return out


def load_words(proj):
    """Riječi iz transcript.json; s govornicima ('g') ako postoji govornici.json."""
    proj = Path(proj)
    words = load_json(proj / "transcript.json").get("words") or []
    gp = proj / "govornici.json"
    if words and gp.exists():
        try:
            segs = load_json(gp).get("odsjecci") or []
        except Exception:
            segs = []
        if segs:
            return assign_words(words, segs)
    return words


def speaker_names(proj):
    gp = Path(proj) / "govornici.json"
    if not gp.exists():
        return {}
    try:
        return {g["id"]: g["ime"] for g in load_json(gp).get("govornici", []) if g.get("ime")}
    except Exception:
        return {}


def parse_names(s):
    out = {}
    for part in (s or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip().upper()
            if k and not k.startswith("G"):
                k = "G" + k
            out[k] = v.strip()
    return out


# ---------------------------------------------------------------- glavno

def summary_lines(gov, words=None, names=None):
    names = names or {}
    L = [f"Govornika: {len(gov['govornici'])}"]
    for g in gov["govornici"]:
        ime = f" ({g['ime']})" if g.get("ime") else ""
        L.append(f"   {g['id']}{ime}: {g['govori_s']:.0f}s, {g['udio'] * 100:.0f}%")
    if words:
        L.append("")
        cur, start, txt = None, 0.0, []
        for w in words + [{"g": None, "s": 1e9, "w": ""}]:
            if w["g"] != cur:
                if cur:
                    lab = names.get(cur) or cur
                    L.append(f"{fmt_time(start)} {lab}: {' '.join(txt)}")
                cur, start, txt = w["g"], w["s"], []
            txt.append(w["w"])
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("--broj", type=int, default=None, help="koliko ljudi govori (ako znaš)")
    ap.add_argument("--spoji", type=float, default=SPOJI,
                    help=f"koliko slični glasovi su isti čovjek kad broj nije zadan (zadano {SPOJI}; "
                         f"manji → manje govornika, veći → više)")
    ap.add_argument("--prag", type=float, default=PRAG,
                    help=f"prag prvog, sitnog grupiranja (zadano {PRAG}; rijetko treba mijenjati)")
    ap.add_argument("--korak", type=float, default=None,
                    help=f"pomak prozora u sekundama (zadano {KORAK_KRATKO:g} s, od 5 min snimke "
                         f"{KORAK_DUGO:g} s; manji = sporije)")
    ap.add_argument("--imena", default=None, help='npr. "G1=Marko,G2=Ivan"')
    a = ap.parse_args()

    proj = Path(a.projekt)
    gp = proj / "govornici.json"
    names = parse_names(a.imena)
    if a.imena and gp.exists() and a.broj is None:
        gov = load_json(gp)
        for g in gov["govornici"]:
            if g["id"] in names:
                g["ime"] = names[g["id"]]
        save_json(gp, gov)
        print("Imena upisana: " + ", ".join(f"{g['id']}={g['ime']}" for g in gov["govornici"] if g.get("ime")))
        return

    src = proj / "source.mp4"
    if not src.exists():
        die(f"nema {src}. Prvo pokreni prepare.py")
    from transcribe import load_audio

    t0 = time.time()
    glas = model_glasa()
    models = ensure_models(glas=glas)
    if glas != GLAS_ZADANI:
        print(f"Model glasa: {GLASOVI[glas][0]} ({GLAS_ENV}={glas}; mjerenje).")
    centar = nacin_centra()
    if centar:
        print(f"Glasovi centrirani: prosjek '{centar}' ({CENTAR_ENV}; mjerenje).")
    samples = load_audio(src, SR)
    dur = len(samples) / SR
    samples, priprema = pripremi_zvuk(src, samples)
    zseg, samples, ciscenje = ocisti_za_segmentaciju(src, samples, u_buci=priprema is not None)
    if ciscenje:
        print(f"Zvuk za govornike: buka oduzeta za traženje govora ({ciscenje['metoda']}"
              + (", i za glas" if ciscenje["glas_iz_ociscenog"] else "; glas iz izvornog zvuka") + ").")
    if priprema:
        print(f"Zvuk za govornike: jaka tutnjava niskih tonova (motor, cesta: +{priprema['tutnjava_db']:.0f} dB "
              f"iznad govora) → filtar niskih {priprema['filtar_hz']} Hz"
              + (f", pojačano +{priprema['pojacano_db']:.0f} dB" if priprema["pojacano_db"] else "")
              + " (zvuk videa ostaje isti).")
    print(f"Tražim govornike u {fmt_time(dur)} zvuka...")
    korak = korak_za(dur, a.korak)
    dopuna = _dopuna_postavke(u_buci=priprema is not None)
    podjela = _podjela_postavke(u_buci=priprema is not None)
    info = {}
    raw = diarize(samples, n_speakers=a.broj, threshold=a.prag, models=models, korak=korak, spoji=a.spoji,
                  info=info, samples_seg=None if zseg is samples else zseg, dopuna=dopuna or False,
                  podjela=podjela or False)
    segs = relabel(raw)
    if info.get("tihi"):
        print("Tihi sudionik: " + "; ".join(f"{t['govori_s']:.0f} s govora u {len(t['clanovi'])} kratkih komada "
                                            f"jednog glasa → svoj govornik"
                                            + (f" (umjesto dva skoro ista glasa, {t['umjesto_para']:.2f})"
                                               if "umjesto_para" in t else "") for t in info["tihi"]))
    dp = info.get("dopuna") or {}
    if dp.get("komada"):
        print(f"Tihi govor u buci: dopunjeno {dp['komada']} komada ({dp['s']:.0f} s) koje prvo traženje nije čulo "
              f"→ govornik najsličnijeg glasa.")
    pj = info.get("podjela") or {}
    if pj.get("komada"):
        print(f"Kratki upadi: {pj['komada']} komada ({pj['s']:.0f} s) unutar tuđeg dugog odsječka → svom govorniku"
              + (f" ({pj['u_preklopu']} preko tuđeg govora)" if pj.get("u_preklopu") else "") + ".")
    rf = info.get("refine") or {}
    if rf.get("buka_dodatak"):
        print(f"Glas u buci manje pouzdan (sličnost dugih odsječaka svom govorniku {rf['slicnost_dugih']:.2f}) → "
              f"druga provjera prebacuje odsječak tek kad je drugi glas bliži za još +{rf['buka_dodatak']:.2f}"
              f" (prebačeno {rf['prebaceno']}).")
    old = {}
    if gp.exists():
        try:
            old = {g["id"]: g.get("ime", "") for g in load_json(gp).get("govornici", [])}
        except Exception:
            old = {}
    imena = {**{k: v for k, v in old.items() if v}, **names}
    took = time.time() - t0
    if info.get("faze"):
        print(f"Vrijeme govornika ({info.get('niti')} niti): "
              + ", ".join(f"{k} {v:.0f} s" for k, v in info["faze"].items()) + ".")
    gov = {
        "shofe": version(),
        "napravljeno": _dt.datetime.now().isoformat(timespec="seconds"),
        "izvor": "source.mp4",
        "postavke": {"broj": a.broj, "prag": a.prag, "spoji": a.spoji, "min_govor": MIN_GOVOR,
                     "min_pauza": MIN_PAUZA,
                     "korak": korak,
                     "priprema": priprema,
                     "ciscenje": ciscenje,
                     "modeli": {"segmentacija.onnx": MODELS["segmentacija.onnx"][2],
                                GLASOVI[glas][0]: GLASOVI[glas][3]},
                     "glas": glas,
                     "centar": centar or None,
                     "dopuna": dopuna,
                     "podjela": podjela},
        "trajanje_s": round(took, 1),
        "niti": info.get("niti"),
        "faze_s": info.get("faze"),   # M20.1c3a: kamo ide vrijeme (sherpa, glasovi, grupiranje, refine, dopuna)
        "ukupno_s": round(od_pocetka(), 1),   # M18.1c: cijeli korak s učitavanjem (plan.py: koliko je karta trajala)
        "govornici": speaker_stats(segs, imena),
        "odsjecci": segs,
        "grupiranje": info,
    }
    save_json(gp, gov)
    words = load_words(proj) if (proj / "transcript.json").exists() else None
    lines = summary_lines(gov, words, imena)
    print("\n".join(lines[:60]))
    if len(lines) > 60:
        print(f"... (još {len(lines) - 60} redaka)")
    print(f"\nGotovo za {took:.0f}s ({dur / max(took, 0.01):.0f}× brže od stvarnog vremena) → {gp}")
    if not words:
        print("Napomena: nema transcript.json; govornici će se pridružiti riječima kad pokreneš transcribe.py.")
    print(f"Sljedeće: python analyze.py {proj}  (odsječci dobivaju govornika)")


if __name__ == "__main__":
    main()
