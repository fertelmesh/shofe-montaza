"""M17.2a: koliko poluglasova („eee", „mmm") Shofe ostavi u videu na PRAVOM govoru — i zašto.

SPEC modul 3 („Radi”): „automatski makne pauze, poluglasove i ponovljene pokušaje”. plan.py reže samo poluglas
koji je transkripcija ZAPISALA (`common.je_poluglas` → `izbaci`). Whisper poluglasove većinom ne zapisuje; tada
ili (a) vrijeme riječi ne pokrije „eee" pa ga rezanje pauza odnese — dobro, ili (b) susjedna riječ „upije" „eee"
(whisper je produži preko njega) pa ostaje u videu i nitko ga ne vidi u transkriptu, ili (c) „eee" stoji u
kratkoj stanci unutar odsječka (< 0,3 s, ne reže se), ili (d) ostane u rubu reza (0,05 s prije / 0,12 s iza riječi).
Koliko čega — ovdje.

Referenca bez ručnog označavanja: `classla/wav2vecbert2-filledPause` (Apache-2.0; w2v-BERT 2.0, okviri 20 ms;
na hrvatskom ParlaSpeechu F1 0,91) — samo u CI-ju (HuggingFace; torch + transformers samo ovdje, ne u proizvodu).
Model se pusti na svaku snimku izvora posebno (5–30 s, kao u treningu ≤ 30 s), naknadna obrada kao u modelu:
poluglas kraći od 0,08 s van, poluglas na samom početku ili kraju snimke van (rub segmentacije).
Govor (isti referenca.json): tests/make_sabor.py (M17.2a2, zadano — govori u Hrvatskom saboru iz ParlaSpeech-HR,
rasprave i replike) ili tests/make_govori.py (M17.2a — VoxPopuli hr, Europski parlament; čitano, 3 poluglasa u
21 min).

Dva načina, oba kao kod Marka (zadane postavke proizvoda):
  * `reel` — svaki govor (~1–2 min) svoj projekt → transcribe.py `--motor auto` (= whisper, kao reel);
  * `dugo` — cijela snimka jedan projekt → `--motor auto` (≥ 5 min = Parakeet, kao epizoda podcasta).
Pa pravi plan.py i `render.build_cuts` (isti rezovi kao gotov video).

Poluglas se ČUJE ako u videu ostane njegov neprekinut komad od barem 0,15 s (rub reza od 0,05 + 0,12 s s dvije
strane stanke nije jedan komad). Razlog kad se čuje:
  zapisan   — transkripcija ga je zapisala kao poluglas („ehm", „eh"…), a plan ga nije maknuo
  upijen    — u vremenu susjedne riječi (riječ produžena preko njega); položaj: kraj / početak / sredina riječi
  kao_rijec — riječ stoji točno na poluglasu (whisper je „eee" napisao kao „i", „je"…)
  rupa      — u stanci između dvije riječi istog odsječka (< 0,3 s, ne reže se)
  rub       — u rubu reza oko riječi
Kad se ne čuje: maknut (plan.py `izbaci`), odsjecak (cijeli odsječak izbačen), stanka (otišao s pauzom).
Uz to: koliko riječi koje plan makne kao poluglas NIJE na referentnom poluglasu (moguće izrezana prava riječ).
Cilj za M17.2b: čuje se ≤ 1 od 10 poluglasova.

  python tests/mjerenje_poluglasova.py referenca GOVOR --rad REF [--threads 4]    model → REF/poluglasovi.json
  python tests/mjerenje_poluglasova.py mjeri GOVOR REF RAD --nacin reel|dugo [--motor auto]
  python tests/mjerenje_poluglasova.py ocjena RAD                 ponovno ocijeni (npr. nakon uvoza)
  python tests/mjerenje_poluglasova.py plan RAD                   plan.py ponovo na spremljenim transkriptima + ocjena
  python tests/mjerenje_poluglasova.py bez-zastite RAD NOVI       veliki model: reži i zaštićene (M17.2d2e) + ocjena
  python tests/mjerenje_poluglasova.py tablica RAD [RAD ...] [--json DAT]
  python tests/mjerenje_poluglasova.py izvoz RAD --paket paket.npz   transkripti, edit, referenca, vjerojatnosti
                                                                     modela, razina i mel po 20 ms (za M17.2b lokalno)
  python tests/mjerenje_poluglasova.py uvoz LOG RAD               paket iz loga posla (base64) → RAD
"""
import argparse
import json
import math
import re
import shutil
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import poluglas  # noqa: E402
from common import je_poluglas, norm_word  # noqa: E402

SR = 16000
OKVIR = 0.02                # okvir modela (w2v-BERT: 20 ms)
MODEL = "classla/wav2vecbert2-filledPause"
NAJKRACI = 0.08             # naknadna obrada modela: kraći poluglas van
NAJDULJE_S = 30.0           # model treniran na komadima ≤ 30 s
CUJE_OD = 0.15              # neprekinut komad poluglasa u videu od barem 0,15 s = čuje se
CILJ = 0.10                 # M17.2b: čuje se ≤ 1 od 10
PAUZA = 0.30                # plan.py: stanka od 0,3 s počinje novi odsječak
RUB_REELA = 0.3             # `reel`: govor izrezan s 0,3 s prije i poslije
RUB_REF = 0.1               # M17.2b: rez iz zvuka unutar ± toliko od referentnog poluglasa nije lažan
# zapisano „kao poluglas" (šire od common.HESITATION; „a", „o", „u" sami su prave riječi, „ovaj"/„ono" isto)
SLICNO = re.compile(r"^(e+[hm]*|a{2,}[hm]*|a+h+m*|a+m+|h?m+|mhm|hm+|u{2,}[hm]*|u+[hm]+|o{2,}|eh+m*)$")
RAZLOZI_CUJE = ("zapisan", "upijen", "kao_rijec", "rupa", "rub")
RAZLOZI_NE = ("maknut", "odsjecak", "stanka")
OPIS = {
    "zapisan": "transkripcija ga je zapisala, plan ga nije maknuo",
    "upijen": "u vremenu susjedne riječi (riječ produžena preko njega)",
    "kao_rijec": "napisan kao prava riječ („i”, „je”…)",
    "rupa": "u stanci < 0,3 s unutar odsječka",
    "rub": "u rubu reza oko riječi",
    "maknut": "plan.py ga je maknuo (zapisan poluglas)",
    "odsjecak": "cijeli odsječak izbačen",
    "stanka": "otišao s pauzom",
}
PAKET_OD, PAKET_DO = "=== PAKET POLUGLASOVI POCETAK ===", "=== PAKET POLUGLASOVI KRAJ ==="


# --- zvuk ---------------------------------------------------------------------------------------------------

def citaj_wav(put):
    with wave.open(str(put), "rb") as w:
        assert w.getsampwidth() == 2, "očekujem 16-bitni PCM"
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        raise ValueError(f"{put}: {sr} Hz, treba {SR}")
    return x


def pisi_wav(put, x):
    put = Path(put)
    put.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def znacajke(x, n_mel=32):
    """Po okviru od 20 ms (prozor 25 ms): razina (dBFS, int8) i log-mel u 32 pojasa (uint8 = (dB + 120) · 2) —
    isto kao proizvod (poluglas.znacajke, M17.2b), da se poluglas iz zvuka može mjeriti lokalno iz paketa."""
    assert n_mel == poluglas.N_MEL
    return poluglas.znacajke(x)


# --- referenca (model) ----------------------------------------------------------------------------------------

def intervali(p, prag=0.5, okvir=OKVIR, najkraci=NAJKRACI, bez_ruba=True):
    """Vjerojatnosti poluglasa po okviru → [(od, do)] u sekundama (kao frames_to_intervals iz kartice modela:
    kraći od `najkraci` van; s `bez_ruba` i onaj koji počinje u prvom ili završava u zadnjem okviru)."""
    on = np.asarray(p) >= prag
    out, i, n = [], 0, len(on)
    while i < n:
        if not on[i]:
            i += 1
            continue
        j = i
        while j < n and on[j]:
            j += 1
        s, e = i * okvir, j * okvir
        if not (e - s < najkraci - 1e-9 or (bez_ruba and (i == 0 or j == n))):
            out.append((round(s, 3), round(e, 3)))
        i = j
    return out


def ucitaj_model(ime=MODEL, niti=4, ispis=print):
    """→ f(zvuk 16 kHz) = vjerojatnost poluglasa po okviru 20 ms. torch + transformers samo u CI-ju."""
    import torch
    from transformers import AutoFeatureExtractor, Wav2Vec2BertForAudioFrameClassification
    torch.set_num_threads(niti)
    fe = AutoFeatureExtractor.from_pretrained(ime)
    m = Wav2Vec2BertForAudioFrameClassification.from_pretrained(ime).eval()
    oznake = {int(k): str(v) for k, v in (m.config.id2label or {}).items()}
    # kartica modela: 0 = nema poluglasa, 1 = poluglas („no filled pause" ne smije ispasti poluglas)
    k = next((i for i, v in oznake.items() if re.fullmatch(r"filled[ _-]?pause|fp|1|label_1", v.strip(), re.I)), 1)
    ispis(f"model {ime}: oznake {oznake} → poluglas = {k}", flush=True)

    def vjerojatnosti(x):
        with torch.no_grad():
            f = fe(np.asarray(x, np.float32), sampling_rate=SR, return_tensors="pt")
            lg = m(**f).logits[0]
            return torch.softmax(lg, dim=-1)[:, k].numpy()
    return vjerojatnosti


def komadi(n_uzoraka, najdulje=NAJDULJE_S):
    """Snimka dulja od 30 s → jednaki komadi ≤ 30 s: [(od, do)] u uzorcima."""
    k = max(1, int(math.ceil(n_uzoraka / (najdulje * SR))))
    gr = np.linspace(0, n_uzoraka, k + 1).astype(int)
    return list(zip(gr[:-1], gr[1:]))


def referenca(govor, rad, vjerojatnosti=None, niti=4, ispis=print):
    """Model na svaku snimku iz referenca.json → rad/poluglasovi.json + rad/p.npy (uint8 po 20 ms, cijela snimka)."""
    govor, rad = Path(govor), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor / "govor.wav")
    vjerojatnosti = vjerojatnosti or ucitaj_model(niti=niti, ispis=ispis)
    n_okv = int(math.ceil(len(x) / (OKVIR * SR)))
    P = np.zeros(n_okv, np.uint8)
    pol, t0 = [], time.perf_counter()
    for k, sn in enumerate(ref["snimke"]):
        a0, b0 = int(round(sn["s"] * SR)), min(len(x), int(round(sn["e"] * SR)))
        for a, b in komadi(b0 - a0):
            a, b = a0 + a, a0 + b
            p = np.asarray(vjerojatnosti(x[a:b]), np.float32)
            o = int(round(a / SR / OKVIR))
            m = min(len(p), n_okv - o)
            P[o:o + m] = np.clip(np.round(p[:m] * 255), 0, 255).astype(np.uint8)
            for s, e in intervali(p):
                pp = p[int(round(s / OKVIR)):int(round(e / OKVIR))]
                pol.append({"s": round(a / SR + s, 3), "e": round(a / SR + e, 3), "govor": sn.get("govor"),
                            "snimka": sn.get("id"), "p": round(float(pp.mean()) if len(pp) else 0.0, 3)})
        if (k + 1) % 20 == 0:
            ispis(f"  {k + 1}/{len(ref['snimke'])} snimki, {len(pol)} poluglasova, "
                  f"{time.perf_counter() - t0:.0f} s", flush=True)
    sek = time.perf_counter() - t0
    out = {"model": MODEL, "okvir": OKVIR, "najkraci": NAJKRACI, "trajanje": ref.get("trajanje", len(x) / SR),
           "snimki": len(ref["snimke"]), "sekundi": round(sek, 1), "poluglasovi": pol}
    (rad / "poluglasovi.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    np.save(rad / "p.npy", P)
    trajanje_govora = sum(s["e"] - s["s"] for s in ref["snimke"])
    ispis(f"{len(pol)} poluglasova u {trajanje_govora / 60:.1f} min govora "
          f"({len(pol) / max(trajanje_govora / 60, 1e-6):.1f} na minutu, ukupno "
          f"{sum(p['e'] - p['s'] for p in pol):.1f} s); model {sek:.0f} s", flush=True)
    return out


# --- montaža (pravi transcribe.py + plan.py) ------------------------------------------------------------------

def dijelovi(ref, nacin, trajanje):
    """[(ime, od, do)] izvorne snimke koji su svaki svoj projekt."""
    if nacin == "dugo":
        return [("dugo", 0.0, trajanje)]
    return [(f"reel{k:02d}", max(0.0, g["s"] - RUB_REELA), min(trajanje, g["e"] + RUB_REELA))
            for k, g in enumerate(ref["govori"])]


def mjeri(govor, ref_dir, rad, nacin="reel", motor="auto", transkribiraj=None, planiraj=None, napravi=None,
          ispis=print):
    import mjerenje_pokusaja as mp
    import mjerenje_transkripcije as mt
    transkribiraj = transkribiraj or mp.transkribiraj
    planiraj = planiraj or mp.planiraj
    napravi = napravi or mt.napravi_projekt
    govor, ref_dir, rad = Path(govor), Path(ref_dir), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    shutil.copy(ref_dir / "poluglasovi.json", rad / "poluglasovi.json")
    if (ref_dir / "p.npy").exists():
        shutil.copy(ref_dir / "p.npy", rad / "p.npy")
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    # M17.3a: tekst govora (referenca) ide u paket — titl spontanog govora mjeri se lokalno iz istog paketa
    shutil.copy(govor / "referenca.json", rad / "referenca.json")
    x = citaj_wav(govor / "govor.wav")
    db, mel = znacajke(x)
    np.savez_compressed(rad / "znacajke.npz", db=db, mel=mel)
    trajanje = len(x) / SR
    projekti, sek = [], 0.0
    for ime, od, do in dijelovi(ref, nacin, trajanje):
        izvor = rad / ime / "izvor"
        if nacin == "dugo":
            izvor.mkdir(parents=True, exist_ok=True)
            shutil.copy(govor / "govor.wav", izvor / "govor.wav")
        else:
            pisi_wav(izvor / "govor.wav", x[int(od * SR):int(do * SR)])
        proj = napravi(izvor, rad / ime / "projekt")
        ispis(f"== {ime} ({od:.1f}–{do:.1f} s): transcribe.py --motor {motor} ==", flush=True)
        sek += transkribiraj(proj, motor, ispis=ispis)
        planiraj(proj, ispis=ispis)
        projekti.append({"ime": ime, "pomak": round(od, 3), "trajanje": round(do - od, 3)})
    (rad / "projekti.json").write_text(json.dumps({"nacin": nacin, "motor": motor, "sekundi": round(sek, 1),
                                                   "projekti": projekti}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    return ocijeni_rad(rad, ispis=ispis)


# --- ocjena ---------------------------------------------------------------------------------------------------

def _presjek(A, B):
    """Presjek dviju lista intervala (svaka sortirana, bez preklapanja)."""
    out, i, j = [], 0, 0
    while i < len(A) and j < len(B):
        a, b = max(A[i][0], B[j][0]), min(A[i][1], B[j][1])
        if b > a:
            out.append((a, b))
        if A[i][1] < B[j][1]:
            i += 1
        else:
            j += 1
    return out


def _unija(L, spoji=0.01):
    out = []
    for a, b in sorted(L):
        if out and a <= out[-1][1] + spoji:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _presjek_razlika(A, B):
    """Sekunde od A izvan B."""
    return sum(b - a for a, b in A) - sum(y - x for x, y in _presjek(A, B))


def _brojac(it):
    out = {}
    for x in it:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _rijeci_projekta(words, edit, trajanje, pomak):
    """Riječi u vremenu cijele snimke s oznakama: zadrzana (sredina u videu), odsjecak zadržan, poluglas (plan)."""
    import mjerenje_pokusaja as mp
    rasponi = [(a + pomak, b + pomak) for a, b in mp.zadrzani_rasponi(words, edit, trajanje)]
    segs = sorted(edit["odsjecci"], key=lambda s: s["od"])
    out = []
    for i, w in enumerate(words):
        prev = words[i - 1]["w"] if i > 0 else ""
        mid = (w["s"] + w["e"]) / 2
        seg = next((s for s in segs if s["od"] - 1e-3 <= mid <= s["do"] + 1e-3), None)
        out.append({"w": w["w"], "s": round(w["s"] + pomak, 3), "e": round(w["e"] + pomak, 3),
                    "odsjecak": seg["id"] if seg else None,
                    "odsjecak_zadrzan": bool(seg and seg.get("zadrzi", True)),
                    "plan_poluglas": je_poluglas(w["w"], prev),
                    "slicno": bool(SLICNO.match(norm_word(w["w"])))})
    rs = _unija(rasponi)
    for w in out:
        m = (w["s"] + w["e"]) / 2
        w["zadrzana"] = any(a <= m <= b for a, b in rs)
    return out, rs


def ocijeni(poluglasovi, projekti, pauza=PAUZA, cuje_od=CUJE_OD):
    """poluglasovi: [{s, e}]; projekti: [{ime, pomak, trajanje, words, edit}] → sažetak + svaki poluglas."""
    W, R, podrucja, iz_zvuka = [], [], [], []
    for p in projekti:
        w, r = _rijeci_projekta(p["words"], p["edit"], p["trajanje"], p["pomak"])
        W += w
        R += r
        podrucja.append((p["pomak"], p["pomak"] + p["trajanje"]))
        iz_zvuka += [(float(z["od"]) + p["pomak"], float(z["do"]) + p["pomak"])
                     for z in p["edit"].get("poluglasovi") or [] if z.get("zadrzi") is not True]
    W.sort(key=lambda w: w["s"])
    R = _unija(R)
    spans = _unija([(w["s"], w["e"]) for w in W if w["e"] > w["s"]], spoji=0.0)
    pol = [p for p in poluglasovi if any(a <= p["s"] and p["e"] <= b for a, b in podrucja)]
    rez = []
    for f in pol:
        a, b = f["s"], f["e"]
        komadi_ = _unija(_presjek([(a, b)], R))
        ostalo = sum(y - x for x, y in komadi_)
        najdulji = max((y - x for x, y in komadi_), default=0.0)
        cuje = najdulji >= cuje_od - 1e-9
        ws = [w for w in W if min(b, w["e"]) - max(a, w["s"]) > 0]
        ov = lambda w: min(b, w["e"]) - max(a, w["s"])     # noqa: E731
        zap = [w for w in ws if (w["slicno"] or w["plan_poluglas"])
               and ov(w) >= 0.3 * max(1e-3, min(w["e"] - w["s"], b - a))]
        o = {"s": a, "e": b, "trajanje": round(b - a, 3), "ostalo": round(ostalo, 3),
             "najdulji": round(najdulji, 3), "cuje": cuje, "zapisan": bool(zap),
             "rijeci": [f"{w['w']} {w['s']:.2f}–{w['e']:.2f}{'' if w['zadrzana'] else ' X'}" for w in ws]}
        if cuje:
            u_rijecima = sum(y - x for x, y in _presjek(komadi_, spans))
            if any(w["zadrzana"] for w in zap):
                o["razlog"] = "zapisan"
                o["token"] = norm_word(zap[0]["w"])
            elif ws and u_rijecima >= ostalo / 2:
                g = max(ws, key=ov)
                prije, iza = a - g["s"], g["e"] - b
                o["rijec"] = g["w"]
                if prije <= 0.05 and iza <= 0.05:
                    o["razlog"] = "kao_rijec"
                else:
                    o["razlog"] = "upijen"
                    o["polozaj"] = ("sredina" if prije > 0.05 and iza > 0.05 else "kraj" if prije > 0.05
                                    else "pocetak")
                    o["rijec_trajanje"] = round(g["e"] - g["s"], 3)
            else:
                # riječ prije poluglasa i riječ odmah iza nje (ona može i početi usred poluglasa)
                ip = [k for k, w in enumerate(W) if w["e"] <= a + 0.05]
                prev = W[ip[-1]] if ip else None
                nxt = W[ip[-1] + 1] if ip and ip[-1] + 1 < len(W) else None
                razmak = (nxt["s"] - prev["e"]) if prev and nxt else None
                isti = bool(prev and nxt and prev["odsjecak"] == nxt["odsjecak"])
                o["razlog"] = "rupa" if (razmak is not None and razmak < pauza and isti) else "rub"
                if razmak is not None:
                    o["razmak"] = round(razmak, 3)
        else:
            if zap and not any(w["zadrzana"] for w in zap):
                o["razlog"] = "maknut"
            elif ws and not any(w["odsjecak_zadrzan"] for w in ws):
                o["razlog"] = "odsjecak"
            else:
                o["razlog"] = "stanka"
        rez.append(o)

    # riječi koje plan makne kao poluglas, a referenca tu nema poluglasa (moguće prava riječ izrezana)
    pol_sp = _unija([(p["s"] - 0.05, p["e"] + 0.05) for p in pol])
    maknute = [w for w in W if w["plan_poluglas"] and not w["zadrzana"]]
    krivo = [w for w in maknute if not _presjek([(w["s"], w["e"])], pol_sp)]
    zapisane = [w for w in W if w["slicno"] or w["plan_poluglas"]]
    # M17.2b: poluglas iz zvuka (edit "poluglasovi") — koliko je izrezano izvan reference (± RUB_REF s)
    ref_sp = _unija([(p["s"] - RUB_REF, p["e"] + RUB_REF) for p in poluglasovi])
    iz_zvuka = _unija(iz_zvuka)
    lazni = [(a, b) for a, b in iz_zvuka if not _presjek([(a, b)], ref_sp)]
    van = _presjek_razlika(iz_zvuka, ref_sp)
    pokvarene = []
    for w in W:
        d = w["e"] - w["s"]
        if d <= 0 or not w["odsjecak_zadrzan"] or _presjek([(w["s"], w["e"])], ref_sp):
            continue
        if sum(y - x for x, y in _presjek([(w["s"], w["e"])], iz_zvuka)) >= 0.5 * d:
            pokvarene.append(f"{w['w']} {w['s']:.2f}–{w['e']:.2f}")
    minuta = sum(b - a for a, b in podrucja) / 60
    cuju = [o for o in rez if o["cuje"]]
    return {
        "minuta": round(minuta, 2),
        "poluglasova": len(rez),
        "na_minutu": round(len(rez) / max(minuta, 1e-6), 2),
        "sekundi_poluglasa": round(sum(o["trajanje"] for o in rez), 2),
        "cuje_se": len(cuju),
        "udio_cuje": round(len(cuju) / len(rez), 3) if rez else None,
        "sekundi_u_videu": round(sum(o["ostalo"] for o in rez), 2),
        "prolazi": (len(cuju) / len(rez) <= CILJ) if rez else None,
        "razlozi": _brojac(o["razlog"] for o in cuju),
        "izrezani": _brojac(o["razlog"] for o in rez if not o["cuje"]),
        "polozaj": _brojac(o["polozaj"] for o in cuju if o.get("polozaj")),
        "kao_rijec": _brojac(norm_word(o["rijec"]) for o in cuju if o["razlog"] == "kao_rijec"),
        "upija": _brojac(norm_word(o["rijec"]) for o in cuju if o["razlog"] == "upijen"),
        "zapisanih": sum(o["zapisan"] for o in rez),
        "rijeci_kao_poluglas": len(zapisane),
        "tokeni_zapisani": _brojac(norm_word(w["w"]) for w in zapisane),
        "maknuto_planom": len(maknute),
        "maknuto_bez_reference": [f"{w['w']} {w['s']:.2f}–{w['e']:.2f}" for w in krivo],
        "po_trajanju": _po_trajanju(rez),
        "iz_zvuka": len(iz_zvuka),
        "iz_zvuka_s": round(sum(b - a for a, b in iz_zvuka), 2),
        "iz_zvuka_lazno": len(lazni),
        "iz_zvuka_van_s": round(van, 2),
        "pokvarene_rijeci": pokvarene,
        "poluglasovi": rez,
    }


def _po_trajanju(rez):
    out = {}
    for lo, hi, ime in ((0, 0.2, "< 0,2 s"), (0.2, 0.4, "0,2–0,4 s"), (0.4, 99, "≥ 0,4 s")):
        g = [o for o in rez if lo <= o["trajanje"] < hi]
        out[ime] = {"poluglasova": len(g), "cuje_se": sum(o["cuje"] for o in g)}
    return out


def ucitaj_projekte(rad):
    rad = Path(rad)
    meta = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    out = []
    for p in meta["projekti"]:
        d = rad / p["ime"] / "projekt"
        tr = json.loads((d / "transcript.json").read_text(encoding="utf-8"))
        edit = json.loads((d / "edit.json").read_text(encoding="utf-8"))
        out.append(dict(p, words=tr.get("words") or [], edit=edit,
                        motor=(tr.get("obrada") or {}).get("motor") or tr.get("model")))
    return meta, out


def brzina_modela(projekti):
    """M17.2d2f: edit.json "poluglasovi_s" (koliko je trajao veliki model u plan.py) → s po minuti zvuka."""
    s = [(float(p["edit"]["poluglasovi_s"]), float(p.get("trajanje") or 0)) for p in projekti
         if isinstance(p.get("edit"), dict) and p["edit"].get("poluglasovi_s") is not None]
    # M17.2d2g2 / M18.1b: projekti na kojima je zadanu kaskadu skratila granica (ostatak mjesta mali model)
    pr = [p["edit"]["poluglasovi_proracun"] for p in projekti
          if isinstance(p.get("edit"), dict) and isinstance(p["edit"].get("poluglasovi_proracun"), dict)]
    out = {"proracun_skraceno": len(pr)} if pr else {}
    if not s:
        return out
    sek, minuta = sum(a for a, _ in s), sum(b for _, b in s) / 60
    out.update({"model_s": round(sek, 1), "model_s_po_minuti": round(sek / minuta, 1) if minuta else None})
    u = [(float(p["edit"]["poluglasovi_udio"]), float(p.get("trajanje") or 0)) for p in projekti
         if p["edit"].get("poluglasovi_udio") is not None]
    if u and sum(b for _, b in u):     # M17.2d2g: kaskada — koliki dio posla cijele snimke je veliki model obavio
        out["model_udio"] = round(sum(a * b for a, b in u) / sum(b for _, b in u), 3)
    return out


def ocijeni_rad(rad, ispis=print):
    rad = Path(rad)
    pg = json.loads((rad / "poluglasovi.json").read_text(encoding="utf-8"))
    meta, projekti = ucitaj_projekte(rad)
    rez = ocijeni(pg["poluglasovi"], projekti)
    modeli = sorted({str(p["edit"].get("poluglasovi_model")) for p in projekti if p["edit"].get("poluglasovi_model")})
    nacin = meta.get("nacin")
    if {"veliki", "kaskada"} & set(modeli) or meta.get("oznaka"):   # M17.2d2e / g: veliki model poluglasa
        nacin = f"{nacin} ({', '.join([m for m in modeli if m != 'mali'] + ([meta['oznaka']] if meta.get('oznaka') else []))})"
    rez.update({"ime": rad.name, "nacin": nacin, "motor": meta.get("motor"), "poluglas_modeli": modeli,
                "motori": sorted({str(p.get("motor")) for p in projekti}), "sekundi": meta.get("sekundi"),
                "model": pg.get("model")})
    rez.update(brzina_modela(projekti))
    (rad / "ocjena.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    ispis(f"{rad.name}: {rez['cuje_se']} / {rez['poluglasova']} poluglasova se čuje u videu "
          f"({100 * (rez['udio_cuje'] or 0):.0f} %); razlozi {rez['razlozi']}; izrezani {rez['izrezani']}",
          flush=True)
    if rez["iz_zvuka"]:
        ispis(f"  iz zvuka: {rez['iz_zvuka']} rezova ({rez['iz_zvuka_s']:g} s), lažnih {rez['iz_zvuka_lazno']} "
              f"({rez['iz_zvuka_van_s']:g} s izvan reference), pokvarenih riječi {len(rez['pokvarene_rijeci'])}: "
              f"{', '.join(rez['pokvarene_rijeci'][:6])}", flush=True)
    return rez


def bez_zastite(rad, novi, ispis=print):
    """M17.2d2e: kopija RAD-a u kojoj se režu i poluglasovi velikog modela koje je `zastiti` ostavio
    ("zastita": "rijec" → "zadrzi": false) → ocjena. Usporedba bez ponovnog računanja modela."""
    rad, novi = Path(rad), Path(novi)
    if novi.exists():
        shutil.rmtree(novi)
    shutil.copytree(rad, novi)
    meta = json.loads((novi / "projekti.json").read_text(encoding="utf-8"))
    meta["oznaka"] = "bez zaštite"
    (novi / "projekti.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    n = 0
    for p in meta["projekti"]:
        put = novi / p["ime"] / "projekt" / "edit.json"
        edit = json.loads(put.read_text(encoding="utf-8"))
        for z in edit.get("poluglasovi") or []:
            if z.get("zastita"):
                z["zadrzi"] = False
                n += 1
        put.write_text(json.dumps(edit, ensure_ascii=False, indent=1), encoding="utf-8")
    ispis(f"{novi.name}: {n} zaštićenih poluglasova se sad reže", flush=True)
    return ocijeni_rad(novi, ispis=ispis)


def plan(rad, ispis=print):
    import mjerenje_pokusaja as mp
    meta, projekti = ucitaj_projekte(rad)
    for p in projekti:
        mp.planiraj(Path(rad) / p["ime"] / "projekt", ispis=lambda *a, **k: None)
    return ocijeni_rad(rad, ispis=ispis)


# --- tablica --------------------------------------------------------------------------------------------------

def _pct(a, b):
    return f"{100 * a / b:.0f} %" if b else "—"


def tablica(zapisi, primjera=15):
    L = ["## Poluglasovi na pravom govoru (M17.2a)", "",
         f"Referenca: `{MODEL}` (okviri 20 ms, < {NAJKRACI:g} s van). Čuje se = u videu ostane neprekinut komad "
         f"≥ {CUJE_OD:g} s. Cilj M17.2b: čuje se ≤ {CILJ * 10:g} od 10.", "",
         "| način | motor | min | poluglasova (na min) | s poluglasa | zapisano | **čuje se** | s u videu | "
         "riječi maknute kao poluglas (bez reference) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for z in zapisi:
        n = z["poluglasova"]
        L.append(f"| {z.get('nacin')} | {', '.join(z.get('motori') or [])} | {z['minuta']:g} | {n} "
                 f"({z['na_minutu']:g}) | {z['sekundi_poluglasa']:g} | {z['zapisanih']} ({_pct(z['zapisanih'], n)}) | "
                 f"**{z['cuje_se']} ({_pct(z['cuje_se'], n)})** {'✅' if z.get('prolazi') else '❌'} | "
                 f"{z['sekundi_u_videu']:g} | {z['maknuto_planom']} ({len(z['maknuto_bez_reference'])}) |")
    for z in zapisi:
        if z.get("proracun_skraceno"):
            L += ["", f"{z.get('nacin')}: **kaskadu skratila granica na {z['proracun_skraceno']} projekt(a)** "
                  f"(najmanje vjerojatna mjesta odlučio mali model, M18.1b)"]
        if z.get("model_s_po_minuti") is not None:
            udio = (f"; kaskada: {100 * z['model_udio']:.0f} % posla cijele snimke (M17.2d2g)"
                    if z.get("model_udio") is not None else "")
            L += ["", f"{z.get('nacin')}: veliki model u plan.py {z['model_s']:g} s = **{z['model_s_po_minuti']:g} s po "
                  f"minuti zvuka** (M17.2d2f){udio}"]
    L += ["", "| zašto se čuje | " + " | ".join(z.get("nacin") or "?" for z in zapisi) + " |",
          "|---|" + "---|" * len(zapisi)]
    for k in RAZLOZI_CUJE:
        L.append(f"| {k} — {OPIS[k]} | " + " | ".join(str(z["razlozi"].get(k, 0)) for z in zapisi) + " |")
    L += ["", "| zašto se ne čuje | " + " | ".join(z.get("nacin") or "?" for z in zapisi) + " |",
          "|---|" + "---|" * len(zapisi)]
    for k in RAZLOZI_NE:
        L.append(f"| {k} — {OPIS[k]} | " + " | ".join(str(z["izrezani"].get(k, 0)) for z in zapisi) + " |")
    L += ["", "| trajanje poluglasa | " + " | ".join(f"{z.get('nacin')}: čuje se / ukupno" for z in zapisi) + " |",
          "|---|" + "---|" * len(zapisi)]
    for ime in ("< 0,2 s", "0,2–0,4 s", "≥ 0,4 s"):
        L.append(f"| {ime} | " + " | ".join(f"{z['po_trajanju'][ime]['cuje_se']} / {z['po_trajanju'][ime]['poluglasova']}"
                                            for z in zapisi) + " |")
    for z in zapisi:
        L += ["", f"**{z.get('nacin')}**: upijen — položaj {z['polozaj']}, riječi {dict(list(z['upija'].items())[:8])}; "
              f"kao riječ {dict(list(z['kao_rijec'].items())[:8])}; zapisani tokeni "
              f"{dict(list(z['tokeni_zapisani'].items())[:8])}; maknuto bez reference: "
              f"{', '.join(z['maknuto_bez_reference'][:8]) or '—'}", "",
              "| poluglas | trajanje | u videu (najdulji komad) | razlog | riječi oko njega |", "|---|---|---|---|---|"]
        for o in [o for o in z["poluglasovi"] if o["cuje"]][:primjera]:
            dod = (f" ({o['polozaj']}, „{o['rijec']}” {o.get('rijec_trajanje', 0):g} s)" if o.get("polozaj")
                   else f" („{o['rijec']}”)" if o.get("rijec") else f" („{o['token']}”)" if o.get("token")
                   else f" (razmak {o['razmak']:g} s)" if o.get("razmak") is not None else "")
            L.append(f"| {o['s']:.2f}–{o['e']:.2f} | {o['trajanje']:g} s | {o['ostalo']:g} s ({o['najdulji']:g}) | "
                     f"{o['razlog']}{dod} | {' · '.join(o['rijeci'][:4]) or '—'} |")
    return "\n".join(L)


# --- paket ----------------------------------------------------------------------------------------------------

def izvoz(rad, paket):
    rad = Path(rad)
    meta, projekti = ucitaj_projekte(rad)
    d = {}
    if (rad / "p.npy").exists():
        d["p"] = np.load(rad / "p.npy")
    if (rad / "znacajke.npz").exists():
        z = np.load(rad / "znacajke.npz")
        d["db"], d["mel"] = z["db"], z["mel"]
    js = {"meta": meta, "poluglasovi": json.loads((rad / "poluglasovi.json").read_text(encoding="utf-8")),
          "projekti": [{k: p[k] for k in ("ime", "pomak", "trajanje", "words", "edit")} for p in projekti]}
    # M17.3a: tekst govora (bez zvuka) i transcript.txt (što Claude vidi u koraku 7) — za mjerenje titla
    if (rad / "referenca.json").exists():
        r = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
        js["referenca"] = {k: r[k] for k in ("trajanje", "izvor", "govori", "snimke", "recenice") if k in r}
    for p, pp in zip(js["projekti"], projekti):
        t = rad / p["ime"] / "projekt" / "transcript.txt"
        if t.exists():
            p["txt"] = t.read_text(encoding="utf-8")
    d["_json"] = np.frombuffer(json.dumps(js, ensure_ascii=False).encode("utf-8"), np.uint8)
    np.savez_compressed(paket, **d)
    return paket


def raspakiraj(paket, rad):
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    z = np.load(paket)
    js = json.loads(bytes(z["_json"]).decode("utf-8"))
    if "p" in z:
        np.save(rad / "p.npy", z["p"])
    if "db" in z:
        np.savez_compressed(rad / "znacajke.npz", db=z["db"], mel=z["mel"])
    (rad / "poluglasovi.json").write_text(json.dumps(js["poluglasovi"], ensure_ascii=False), encoding="utf-8")
    (rad / "projekti.json").write_text(json.dumps(js["meta"], ensure_ascii=False), encoding="utf-8")
    for p in js["projekti"]:
        d = rad / p["ime"] / "projekt"
        d.mkdir(parents=True, exist_ok=True)
        (d / "transcript.json").write_text(json.dumps({"language": "hr", "words": p["words"]}, ensure_ascii=False),
                                           encoding="utf-8")
        (d / "edit.json").write_text(json.dumps(p["edit"], ensure_ascii=False), encoding="utf-8")
        if p.get("txt"):
            (d / "transcript.txt").write_text(p["txt"], encoding="utf-8")
    if js.get("referenca"):
        (rad / "referenca.json").write_text(json.dumps(js["referenca"], ensure_ascii=False), encoding="utf-8")
    return rad


def uvoz(log, rad):
    """Log posla (gh api …/actions/jobs/N/logs) → RAD."""
    import base64
    import tempfile
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(PAKET_OD)
    j = tekst.find(PAKET_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema paketa")
    b64 = "".join(re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(PAKET_OD):j].splitlines() if r.strip())
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", b64))
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "paket.npz"
        p.write_bytes(base64.b64decode(b64))
        return raspakiraj(p, rad)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("referenca")
    s.add_argument("govor")
    s.add_argument("--rad", required=True)
    s.add_argument("--threads", type=int, default=4)
    s = sub.add_parser("mjeri")
    s.add_argument("govor")
    s.add_argument("ref")
    s.add_argument("rad")
    s.add_argument("--nacin", choices=("reel", "dugo"), default="reel")
    s.add_argument("--motor", default="auto")
    s = sub.add_parser("ocjena")
    s.add_argument("rad")
    s = sub.add_parser("plan")
    s.add_argument("rad")
    s = sub.add_parser("bez-zastite")
    s.add_argument("rad")
    s.add_argument("novi")
    s = sub.add_parser("tablica")
    s.add_argument("rad", nargs="+")
    s.add_argument("--json")
    s = sub.add_parser("izvoz")
    s.add_argument("rad")
    s.add_argument("--paket", required=True)
    s = sub.add_parser("uvoz")
    s.add_argument("log")
    s.add_argument("rad")
    a = ap.parse_args(argv)
    if a.cmd == "referenca":
        referenca(a.govor, a.rad, niti=a.threads)
    elif a.cmd == "mjeri":
        mjeri(a.govor, a.ref, a.rad, a.nacin, a.motor)
    elif a.cmd == "ocjena":
        ocijeni_rad(a.rad)
    elif a.cmd == "plan":
        plan(a.rad)
    elif a.cmd == "bez-zastite":
        bez_zastite(a.rad, a.novi)
    elif a.cmd == "tablica":
        zapisi = []
        for r in a.rad:
            p = Path(r) / "ocjena.json"
            if p.exists():
                zapisi.append(json.loads(p.read_text(encoding="utf-8")))
        if not zapisi:
            sys.exit("nema ocjena")
        print(tablica(zapisi))
        if a.json:
            Path(a.json).write_text(json.dumps([{k: v for k, v in z.items() if k != "poluglasovi"} for z in zapisi],
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "izvoz":
        izvoz(a.rad, a.paket)
    elif a.cmd == "uvoz":
        uvoz(a.log, a.rad)


if __name__ == "__main__":
    main()
