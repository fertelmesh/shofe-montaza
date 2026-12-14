"""M19.1a: koji **model glasa** (speaker embedding) najbolje razlikuje ljude na pravom razgovoru — u tišini i u
buci auta. Samo mjerenje, proizvod se ne mijenja.

Zašto (ODLUKE 2026-12-14 M19.0): u buci auta 10 dB (AMI EN2002a) govornici.py daje 64 % dugih rečenica bez
preklopa (cilj 90 %), a M18.4b1a–b pokazali su da popravak zvuka prije segmentacije vrati govor, ali ga glas
CAM++ pripiše krivo; M18.4b2b: komadići tihog glasa za CAM++ nisu jedan glas (0,14–0,80). Sherpa-onnx čita i
druge modele glasa (3D-Speaker, WeSpeaker, NeMo) bez nove ovisnosti — prije nego što se ijedan ugradi (svi
pragovi grupiranja kalibrirani su za CAM++, M9), mjeri se samo glas, bez praga:

  - odsječci = rečenice reference **bez preklopa** (netko drugi < 20 % rečenice), ≥ 0,5 s, s pravim govornikom;
  - glas odsječka kao u govornici.py (`_embed`: sredina najviše 12 s), na istom zvuku (tišina ili buka);
  - **točnost**: odsječak → najbliži prosječni glas govornika (prosjek dugih ≥ 2 s odsječaka, težina trajanje,
    bez samog odsječka — kao `refine()`), po duljini 0,5–1 / 1–2 / 2–4 / ≥ 4 s;
  - **EER** (jednaka stopa pogreške) sličnosti odsječak ↔ prosjek svoj / tuđi — odvojivost bez praga;
  - **najtiši govornik** (medijan razine dugih rečenica) zasebno — njega buka gubi (M18.4b1a);
  - sličnost parova dugih odsječaka isti / različiti čovjek (medijani) — za kasniju kalibraciju pragova;
  - brzina (s računanja po minuti govora) i veličina modela.

  python tests/mjerenje_glasa.py modeli                                   → popis modela i licenci
  python tests/mjerenje_glasa.py mjeri MODEL GOVOR_DIR [...] --json IZLAZ [--mapa-modela M]
  python tests/mjerenje_glasa.py tablica IZLAZ.json [...] [--json SVE]     → markdown tablice
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

SR = 16000
PREKLOP = 0.2
MIN_S = 0.5
DUGO_S = 2.0
KANTE = [("0,5–1 s", 0.5, 1.0), ("1–2 s", 1.0, 2.0), ("2–4 s", 2.0, 4.0), ("≥ 4 s", 4.0, 1e9)]
REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models"
# ime: (datoteka u izdanju sherpa-onnxa, licenca težina, opis). Svi rade kroz sherpa_onnx.SpeakerEmbeddingExtractor.
MODELI = {
    "campplus_vox": ("3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx", "Apache-2.0 (3D-Speaker)",
                     "CAM++ VoxCeleb — Shofe danas (0.99.48)"),
    "campplus_zhen": ("3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", "Apache-2.0 (3D-Speaker)",
                      "CAM++ kineski + engleski, ~200k govornika"),
    "eres2net_vox": ("3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx", "Apache-2.0 (3D-Speaker)",
                     "ERes2Net VoxCeleb"),
    "eres2netv2": ("3dspeaker_speech_eres2netv2_sv_zh-cn_16k-common.onnx", "Apache-2.0 (3D-Speaker)",
                   "ERes2NetV2, 3D-Speaker 200k govornika"),
    "resnet34_lm": ("wespeaker_en_voxceleb_resnet34_LM.onnx", "CC BY 4.0 (WeSpeaker / VoxCeleb)",
                    "ResNet34-LM — glas pyannote 3.1"),
    "resnet293_lm": ("wespeaker_en_voxceleb_resnet293_LM.onnx", "CC BY 4.0 (WeSpeaker / VoxCeleb)",
                     "ResNet293-LM, najveći WeSpeaker"),
    "titanet_small": ("nemo_en_titanet_small.onnx", "CC BY 4.0 (NVIDIA NeMo)", "TitaNet-S"),
    "titanet_large": ("nemo_en_titanet_large.onnx", "CC BY 4.0 (NVIDIA NeMo)", "TitaNet-L"),
}
ZADANI = "campplus_vox"


def skini_model(ime, mapa, pokusaja=4):
    """Datoteka modela u `mapa` (preskoči ako postoji)."""
    datoteka = MODELI[ime][0]
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    cilj = mapa / datoteka
    if cilj.exists() and cilj.stat().st_size > 1_000_000:
        return cilj
    tmp = cilj.with_name(datoteka + ".dio")
    for i in range(pokusaja):
        try:
            print(f"skidam {datoteka}", flush=True)
            with urllib.request.urlopen(f"{REL}/{datoteka}", timeout=300) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            tmp.replace(cilj)
            return cilj
        except Exception as e:  # noqa: BLE001 — mreža u CI-ju
            print(f"  pokušaj {i + 1}: {e}", flush=True)
            time.sleep(10 * (i + 1))
    raise SystemExit(f"ne mogu skinuti {datoteka}")


# ---------------------------------------------------------------- odsječci i ocjena

def odsjecci(ref, min_s=MIN_S, prag=PREKLOP):
    """Rečenice reference bez preklopa i ≥ min_s → [{s, e, govornik}] po vremenu."""
    prag = float(ref.get("preklop_prag", prag))
    out = [{"s": float(r["s"]), "e": float(r["e"]), "govornik": str(r["govornik"])}
           for r in ref.get("recenice") or []
           if r.get("preklop", 0.0) < prag and float(r["e"]) - float(r["s"]) >= min_s]
    return sorted(out, key=lambda x: (x["s"], x["govornik"]))


def razina_db(x, s, e):
    y = x[int(s * SR):int(e * SR)]
    return 20 * np.log10(max(float(np.sqrt((y.astype(np.float64) ** 2).mean())) if len(y) else 0.0, 1e-9))


def kanta(d):
    for ime, a, b in KANTE:
        if a <= d < b:
            return ime
    return None


def eer(cilj, ostali):
    """Jednaka stopa pogreške: prag pri kojem je udio odbijenih svojih = udio prihvaćenih tuđih."""
    cilj, ostali = np.sort(np.asarray(cilj, float)), np.sort(np.asarray(ostali, float))
    if not len(cilj) or not len(ostali):
        return None
    pragovi = np.unique(np.concatenate([cilj, ostali]))
    frr = np.searchsorted(cilj, pragovi, side="left") / len(cilj)          # svoji ispod praga
    far = 1 - np.searchsorted(ostali, pragovi, side="left") / len(ostali)  # tuđi na ili iznad praga
    i = int(np.argmin(np.abs(frr - far)))
    return float((frr[i] + far[i]) / 2)


def ocijeni(segs, E, razine=None, dugo_s=DUGO_S, parova=20000, sjeme=3):
    """segs [{s, e, govornik}], E (n × d) normirani glasovi (redak None/NaN = bez glasa).
    Vrati točnost po kantama, EER, po govorniku (dugi), sličnosti parova."""
    E = np.asarray(E, dtype=np.float64)
    n = len(segs)
    dur = np.array([x["e"] - x["s"] for x in segs])
    gov = [x["govornik"] for x in segs]
    imena = sorted(set(gov))
    ima = np.isfinite(E).all(axis=1) & (np.linalg.norm(E, axis=1) > 0) if n else np.zeros(0, bool)
    dugi = ima & (dur >= dugo_s)
    zbroj = {g: np.zeros(E.shape[1]) for g in imena}
    for i in np.where(dugi)[0]:
        zbroj[gov[i]] += E[i] * dur[i]
    po_k = {k: {"tocno": 0, "ukupno": 0} for k, *_ in KANTE}
    po_g = {g: {"tocno": 0, "ukupno": 0} for g in imena}
    svoji, tudji = {k: [] for k, *_ in KANTE}, {k: [] for k, *_ in KANTE}
    for i in range(n):
        if not ima[i]:
            continue
        sred = {}
        for g in imena:
            c = zbroj[g] - (E[i] * dur[i] if (dugi[i] and g == gov[i]) else 0)
            nc = np.linalg.norm(c)
            if nc > 1e-9:
                sred[g] = float(c @ E[i] / nc)
        if gov[i] not in sred or len(sred) < 2:
            continue
        k = kanta(dur[i])
        best = max(sred, key=sred.get)
        po_k[k]["ukupno"] += 1
        po_k[k]["tocno"] += best == gov[i]
        if dur[i] >= dugo_s:
            po_g[gov[i]]["ukupno"] += 1
            po_g[gov[i]]["tocno"] += best == gov[i]
        svoji[k].append(sred[gov[i]])
        tudji[k].extend(v for g, v in sred.items() if g != gov[i])
    kante = {}
    for k, *_ in KANTE:
        u = po_k[k]["ukupno"]
        kante[k] = {"tocno": po_k[k]["tocno"], "ukupno": u, "udio": round(po_k[k]["tocno"] / u, 4) if u else None,
                    "eer": None if eer(svoji[k], tudji[k]) is None else round(eer(svoji[k], tudji[k]), 4)}

    def zbirno(kljucevi):
        t = sum(po_k[k]["tocno"] for k in kljucevi)
        u = sum(po_k[k]["ukupno"] for k in kljucevi)
        s = sum((svoji[k] for k in kljucevi), [])
        o = sum((tudji[k] for k in kljucevi), [])
        e = eer(s, o)
        return {"tocno": t, "ukupno": u, "udio": round(t / u, 4) if u else None,
                "eer": None if e is None else round(e, 4)}

    # parovi dugih odsječaka: isti / različiti čovjek (za kalibraciju pragova kasnije)
    idx = np.where(dugi)[0]
    rng = np.random.default_rng(sjeme)
    isti, razl = [], []
    if len(idx) > 1:
        a = rng.choice(idx, size=min(parova, len(idx) ** 2), replace=True)
        b = rng.choice(idx, size=len(a), replace=True)
        for i, j in zip(a, b):
            if i == j:
                continue
            (isti if gov[i] == gov[j] else razl).append(float(E[i] @ E[j]))
    po_govorniku = {g: {"tocno": v["tocno"], "ukupno": v["ukupno"],
                        "udio": round(v["tocno"] / v["ukupno"], 4) if v["ukupno"] else None,
                        "razina_db": None if not razine or g not in razine else round(razine[g], 1)}
                    for g, v in po_g.items()}
    tihi = None
    if razine:
        kand = [g for g in imena if g in razine and po_g[g]["ukupno"]]
        if kand:
            tihi = min(kand, key=lambda g: razine[g])
    return {
        "odsjecaka": n, "s_glasom": int(ima.sum()), "govornika": len(imena),
        "kante": kante, "kratki": zbirno([KANTE[0][0], KANTE[1][0]]), "dugi": zbirno([KANTE[2][0], KANTE[3][0]]),
        "svi": zbirno([k for k, *_ in KANTE]),
        "po_govorniku": po_govorniku, "najtisi": tihi,
        "parovi": {"isti_medijan": round(float(np.median(isti)), 3) if isti else None,
                   "razliciti_medijan": round(float(np.median(razl)), 3) if razl else None,
                   "razliciti_p95": round(float(np.percentile(razl, 95)), 3) if razl else None,
                   "isti_p05": round(float(np.percentile(isti, 5)), 3) if isti else None,
                   "eer": None if eer(isti, razl) is None else round(eer(isti, razl), 4)},
    }


def razine_govornika(x, segs, dugo_s=DUGO_S):
    po = {}
    for r in segs:
        if r["e"] - r["s"] >= dugo_s:
            po.setdefault(r["govornik"], []).append(razina_db(x, r["s"], r["e"]))
    return {g: float(np.median(v)) for g, v in po.items()}


def glasovi(model, x, segs, niti=4):
    """Glas svakog odsječka kao govornici._embed (isti izrez). Vrati (E, sekunde računanja)."""
    import govornici
    ex = govornici._embedder(model, niti)
    out = []
    t0 = time.perf_counter()
    for r in segs:
        try:
            out.append(govornici._embed(ex, x, r["s"], r["e"]))
        except Exception:  # noqa: BLE001 — prekratko za model
            out.append(None)
    s = time.perf_counter() - t0
    d = next((len(v) for v in out if v is not None), 1)
    E = np.array([v if v is not None else np.full(d, np.nan) for v in out], dtype=np.float32)
    return E, s


def mjeri_mapu(model_put, govor_dir, niti=4):
    from make_buka_auta import citaj_wav
    govor_dir = Path(govor_dir)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    x = citaj_wav(govor_dir / "govor.wav")
    segs = odsjecci(ref)
    raz = razine_govornika(x, segs)
    E, sek = glasovi(model_put, x, segs, niti)
    o = ocijeni(segs, E, raz)
    minuta = sum(min(r["e"] - r["s"], 12.0) for r in segs) / 60
    buka = ref.get("buka") or {}
    o.update({"mapa": govor_dir.name, "snr_db": buka.get("snr_db"), "dimenzija": int(E.shape[1]) if len(E) else 0,
              "sekundi": round(sek, 1), "minuta_govora": round(minuta, 2),
              "s_po_minuti": round(sek / minuta, 2) if minuta else None})
    return o


def mjeri(ime, mape, mapa_modela, niti=4):
    put = skini_model(ime, mapa_modela) if ime in MODELI else Path(ime)
    zapis = {"model": ime, "datoteka": put.name, "licenca": MODELI.get(ime, ("", "?", ""))[1],
             "opis": MODELI.get(ime, ("", "", ""))[2], "mb": round(put.stat().st_size / 1e6, 1), "niti": niti,
             "mape": []}
    for m in mape:
        t0 = time.perf_counter()
        o = mjeri_mapu(put, m, niti)
        zapis["mape"].append(o)
        d, k = o["dugi"], o["kratki"]
        print(f"{ime} {o['mapa']}: dugi {_pc(d['udio'])} (EER {_pc(d['eer'])}), kratki {_pc(k['udio'])}, "
              f"najtiši {o['najtisi']} {_pc((o['po_govorniku'].get(o['najtisi']) or {}).get('udio'))}, "
              f"{o['s_po_minuti']} s / min govora ({time.perf_counter() - t0:.0f} s)", flush=True)
    return zapis


# ---------------------------------------------------------------- tablice

def _pc(v):
    return "—" if v is None else f"{100 * v:.1f} %"


def uvjet(o):
    """Skupina snimke: tišina / buka N dB (iz reference; mapa *_bukaN kao rezerva)."""
    if o.get("snr_db") is not None:
        return f"buka auta {o['snr_db']:g} dB"
    ime = o.get("mapa", "")
    if "_buka" in ime:
        return f"buka auta {ime.rsplit('_buka', 1)[1]} dB"
    return "tišina"


def zbroji(mape, kljuc):
    t = sum(o[kljuc]["tocno"] for o in mape)
    u = sum(o[kljuc]["ukupno"] for o in mape)
    return t / u if u else None


def zbroji_kantu(mape, k):
    t = sum(o["kante"][k]["tocno"] for o in mape)
    u = sum(o["kante"][k]["ukupno"] for o in mape)
    return t / u if u else None


def najtisi(mape):
    t = u = 0
    for o in mape:
        g = (o["po_govorniku"] or {}).get(o.get("najtisi")) or {}
        t += g.get("tocno", 0)
        u += g.get("ukupno", 0)
    return t / u if u else None


def srednji_eer(mape, kljuc):
    v = [o[kljuc]["eer"] for o in mape if o[kljuc]["eer"] is not None]
    return sum(v) / len(v) if v else None


def tablica(zapisi):
    """Po uvjetu (tišina, buka 10 dB, buka 5 dB) redak po modelu."""
    uvjeti = []
    for z in zapisi:
        for o in z["mape"]:
            if uvjet(o) not in uvjeti:
                uvjeti.append(uvjet(o))
    redovi = []
    for u in uvjeti:
        prvi = next(z for z in zapisi if any(uvjet(o) == u for o in z["mape"]))
        mape_imena = [o["mapa"] for o in prvi["mape"] if uvjet(o) == u]
        redovi += [f"\n**{u}** ({', '.join(mape_imena)}) — točnost: odsječak bez preklopa → najbliži prosječni "
                   f"glas govornika; EER = srednja jednaka stopa pogreške po snimci (manje = bolje)\n",
                   "| model | 0,5–1 s | 1–2 s | 2–4 s | ≥ 4 s | **dugi ≥ 2 s** | EER dugi | EER kratki | "
                   "najtiši (dugi) | s / min govora | MB | licenca |",
                   "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for z in sorted(zapisi, key=lambda z: -(zbroji([o for o in z["mape"] if uvjet(o) == u], "dugi") or 0)):
            m = [o for o in z["mape"] if uvjet(o) == u]
            if not m:
                continue
            spm = [o["s_po_minuti"] for o in m if o.get("s_po_minuti")]
            ime = z["model"] + (" ← danas" if z["model"] == ZADANI else "")
            redovi.append(
                f"| {ime} | " + " | ".join(_pc(zbroji_kantu(m, k)) for k, *_ in KANTE)
                + f" | **{_pc(zbroji(m, 'dugi'))}** | {_pc(srednji_eer(m, 'dugi'))} | {_pc(srednji_eer(m, 'kratki'))} | "
                f"{_pc(najtisi(m))} | {sum(spm) / len(spm):.1f} | {z['mb']:g} | {z['licenca']} |"
                if spm else f"| {ime} | — |")
    return "\n".join(redovi)


def tablica_snimki(zapisi):
    """Dugi ≥ 2 s po snimci (stupci) i modelu (redovi), uz sličnost parova isti / različiti."""
    mape = []
    for z in zapisi:
        for o in z["mape"]:
            if o["mapa"] not in mape:
                mape.append(o["mapa"])
    red = ["\n**Dugi odsječci po snimci** (u zagradi najtiši govornik)\n",
           "| model | " + " | ".join(mape) + " | isti / različiti (medijan sličnosti) |",
           "|---|" + "---|" * len(mape) + "---|"]
    for z in zapisi:
        po = {o["mapa"]: o for o in z["mape"]}
        celije = []
        for m in mape:
            o = po.get(m)
            if not o:
                celije.append("—")
                continue
            t = (o["po_govorniku"].get(o.get("najtisi")) or {}).get("udio")
            celije.append(f"{_pc(o['dugi']['udio'])} ({_pc(t)})")
        tisina = [o for o in z["mape"] if uvjet(o) == "tišina"]
        par = ", ".join(f"{o['parovi']['isti_medijan']} / {o['parovi']['razliciti_medijan']}" for o in tisina[:1])
        red.append(f"| {z['model']} | " + " | ".join(celije) + f" | {par} |")
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("modeli")
    m = sub.add_parser("mjeri")
    m.add_argument("model", help="ime iz popisa (`modeli`) ili put do .onnx")
    m.add_argument("mape", nargs="+")
    m.add_argument("--json", required=True)
    m.add_argument("--mapa-modela", default=os.environ.get("SHOFE_GLAS_MODELI", "modeli-glasa"))
    m.add_argument("--niti", type=int, default=4)
    t = sub.add_parser("tablica")
    t.add_argument("datoteke", nargs="+")
    t.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "modeli":
        for ime, (dat, lic, opis) in MODELI.items():
            print(f"{ime:15s} {lic:34s} {opis}  [{dat}]")
        return 0
    if a.cmd == "mjeri":
        z = mjeri(a.model, a.mape, a.mapa_modela, a.niti)
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(z, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    zapisi = []
    for d in a.datoteke:
        p = Path(d)
        if p.exists():
            zapisi.append(json.loads(p.read_text(encoding="utf-8")))
        else:
            print(f"(nema {d})", file=sys.stderr)
    zapisi.sort(key=lambda z: list(MODELI).index(z["model"]) if z["model"] in MODELI else 99)
    print("## Model glasa na pravom razgovoru (AMI, M19.1a)\n" + tablica(zapisi) + "\n" + tablica_snimki(zapisi))
    if a.json:
        Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
