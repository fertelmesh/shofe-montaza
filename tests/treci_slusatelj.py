"""M17.3d1: treći slušatelj za titl spontanog govora — čuje li neki slobodan model na hrvatskom TOČNO ondje gdje
whisper i Parakeet oba griješe (M17.3c: „oba krivo” ~1,8 riječi u minuti nakon Claudea: imena, rijetke riječi)?

Kandidati (ODLUKE 2026-12-12, M17.3d1), svi s ovisnostima koje Shofe već ima:
  omni-300m, omni-1b  Meta Omnilingual ASR CTC (Apache-2.0), int8 ONNX iz izdanja sherpa-onnxa (GitHub);
                      sherpa_onnx.OfflineRecognizer.from_omnilingual_asr_ctc. UČEN I NA ParlaSpeech-HR (Sabor)!
  canary              NVIDIA Canary-1B-v2 (CC-BY-4.0), onnx-asr `nemo-canary-1b-v2` (HF istupakov), jezik hr.
                      Isti skup podataka kao Parakeet (Granary) — drugi dekoder (AED), možda iste pogreške.

Zvuk je isti kao paket `poluglasovi.yml` (make_sabor.py, ista datoteka / minuta / sjeme → isti govor.wav), reel
= govor ± 0,3 s (`mjerenje_poluglasova.dijelovi`). Model sluša reel u komadima ≤ ~30 s, rezanima u sredini stanke
između snimki ParlaSpeecha (CTC modeli Omnilingual uče na ≤ 30–50 s). U proizvodu bi slušao samo sporna mjesta;
ovdje cijeli reel, da se vidi i koliko griješi tamo gdje whisper ne griješi (šum).

  python tests/treci_slusatelj.py mjeri GOVOR --model omni-300m [--mapa DIR] [--niti 4] --izlaz treci.json
  python tests/treci_slusatelj.py izvoz treci.json          # base64 u log (između oznaka)
  python tests/treci_slusatelj.py uvoz LOG treci.json
  python tests/treci_slusatelj.py ocijeni skup.json treci.json [treci2.json …] [--md DAT] [--json DAT]
      skup.json = `mjerenje_titla_govora.py pripremi RAD --drugi DUGO --slusatelj` (whisper + Parakeet istog
      govora). Za svaku pogrešku whisperova titla (prije Claudea) razred kao M17.3c (inačica / oba motora isto /
      Parakeet točno / oba krivo) i je li treći čuo točno; „oba krivo → treći točno” u minuti je gornja granica
      dobitka (Claude bi uzeo dio). Curenje: koliko često treći piše kao ZAPISNIK ondje gdje whisper i Parakeet
      čuju isto (zapisnik nije doslovan) — model koji je učio na zapisniku Sabora to radi češće od nezavisnog.
      Glasanje bez Claudea: whisperova riječ zamijenjena kad se Parakeet i treći slažu.
  python tests/treci_slusatelj.py zadatak skup.json --oznake canary|oba|parakeet --izlaz zadatak.md
      M17.3d2: zadatak za Claudea (`mjerenje_ispravka.zadatak`) s korakom 7 iz SKILL.md, u kojem je rečenica o
      oznaci `[Parakeet: …]` zamijenjena rečenicom za mjerenu oznaku (`OZNAKE_KORAKA`). skup.json =
      `mjerenje_titla_govora.py pripremi … --slusatelj --treci treci.json [--bez-oznake-drugog]`.
"""
import argparse
import base64
import gzip
import json
import sys
import tarfile
import time
import unicodedata
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_titla_govora as mtg  # noqa: E402

SR = 16000
GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
MODELI = {
    "omni-300m": {"vrsta": "omni", "ime": "sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-int8-2025-11-12",
                  "opis": "Omnilingual ASR CTC 300M int8 (Meta, Apache-2.0)"},
    "omni-1b": {"vrsta": "omni", "ime": "sherpa-onnx-omnilingual-asr-1600-languages-1B-ctc-int8-2025-11-12",
                "opis": "Omnilingual ASR CTC 1B int8 (Meta, Apache-2.0)"},
    "canary": {"vrsta": "canary", "ime": "nemo-canary-1b-v2",
               "opis": "Canary-1B-v2 (NVIDIA, CC-BY-4.0), onnx-asr"},
}
NAJDULJE_KOMAD = 30.0
PAKET_OD, PAKET_DO = "=== PAKET SLUSATELJ POCETAK ===", "=== PAKET SLUSATELJ KRAJ ==="


# --- M17.3d2: korak 7 s oznakom trećeg slušatelja ------------------------------------------------------------

# Rečenica o Parakeetovoj oznaci u SKILL.md koraku 7 (0.99.40) — zamjenjuje se tekstom za mjerenu inačicu.
_PARAKEET_OD = "A segment marked `[Parakeet:"
_PARAKEET_DO = "keep whisper's when it already fits."
OZNAKE_KORAKA = {
    "parakeet": None,       # SKILL.md doslovno (M17.3b / c)
    "canary": (
        "A segment marked `[Canary: „a” → „b”, …]` shows where a second recognizer (NVIDIA Canary) heard the same "
        "audio differently: whisper wrote „a”, Canary heard „b”. About 3 in 4 of these spots are whisper errors, "
        "and they hold about 3 in 4 of all errors — Canary hears spontaneous Croatian better than whisper, but it "
        "mishears too (it drops or adds short words, writes what was said in tidier written form — „kada” for "
        "„kad”, „itede” for „itd.” —, gets endings wrong), so it is a hint where to look, not the answer: decide "
        "each spot by the whole sentence and the sounds — Canary's words, a mix of both, or another "
        "closest-sounding word when that makes the sentence right; keep whisper's when it already fits."),
    "oba": (
        "A segment marked `[Parakeet: „a” → „b”, …]` and / or `[Canary: „a” → „c”, …]` shows where another "
        "recognizer heard the same audio differently: whisper wrote „a”, Parakeet heard „b”, NVIDIA Canary heard "
        "„c”. About 2 in 3 of Parakeet's spots and 3 in 4 of Canary's are whisper errors; together they hold about "
        "3 in 4 of all errors. Canary hears spontaneous Croatian best of the three; where Parakeet and Canary heard "
        "the same other word, it is right about 4 times in 5. Both mishear too (they write abbreviations as they "
        "sound, drop or add short words, write tidier forms — „kada” for „kad” —, get endings wrong), so they are "
        "hints where to look, not the answer: decide each spot by the whole sentence and the sounds — their words, "
        "a mix, or another closest-sounding word when that makes the sentence right; keep whisper's when it "
        "already fits."),
}


def korak7_za(oznake, upute=None):
    """Korak 7 iz SKILL.md s rečenicom o oznaci zamijenjenom za mjerenu inačicu (`OZNAKE_KORAKA`)."""
    upute = upute if upute is not None else mi.korak7()
    novo = OZNAKE_KORAKA[oznake]
    if novo is None:
        return upute
    a = upute.find(_PARAKEET_OD)
    b = upute.find(_PARAKEET_DO, a)
    if a < 0 or b < 0:
        raise SystemExit("SKILL.md korak 7: nema rečenice o oznaci [Parakeet: …]")
    return upute[:a] + novo + upute[b + len(_PARAKEET_DO):]


# --- modeli -------------------------------------------------------------------------------------------------

def skini(model, mapa):
    """Omnilingual: arhiva izdanja sherpa-onnxa → mapa/ime (model.int8.onnx, tokens.txt). Canary: onnx-asr sam."""
    m = MODELI[model]
    if m["vrsta"] != "omni":
        return None
    d = Path(mapa) / m["ime"]
    if (d / "model.int8.onnx").exists() and (d / "tokens.txt").exists():
        return d
    Path(mapa).mkdir(parents=True, exist_ok=True)
    arh = Path(mapa) / (m["ime"] + ".tar.bz2")
    urllib.request.urlretrieve(GH + arh.name, arh)
    with tarfile.open(arh) as t:
        t.extractall(mapa)
    arh.unlink()
    return d


def ucitaj(model, mapa, niti=4):
    """→ funkcija(zvuk float32 16 kHz) → tekst."""
    m = MODELI[model]
    if m["vrsta"] == "omni":
        import sherpa_onnx
        d = skini(model, mapa)
        rec = sherpa_onnx.OfflineRecognizer.from_omnilingual_asr_ctc(
            model=str(d / "model.int8.onnx"), tokens=str(d / "tokens.txt"), num_threads=niti)

        def prepoznaj(x):
            s = rec.create_stream()
            s.accept_waveform(SR, x)
            rec.decode_stream(s)
            return s.result.text.strip()
        return prepoznaj
    import onnx_asr
    import onnxruntime as rt
    so = rt.SessionOptions()
    so.intra_op_num_threads = niti
    try:
        asr = onnx_asr.load_model(m["ime"], quantization="int8", sess_options=so)
    except Exception as e:          # repozitorij bez int8 → fp32
        print(f"int8 nije dostupan ({e}); fp32", flush=True)
        asr = onnx_asr.load_model(m["ime"], sess_options=so)

    def prepoznaj(x):
        return str(asr.recognize(x, sample_rate=SR, language="hr")).strip()
    return prepoznaj


# --- zvuk reela u komadima ----------------------------------------------------------------------------------

def komadi_reela(snimke, od, do, najdulje=NAJDULJE_KOMAD):
    """Granice komada (vrijeme govor.wav) za reel [od, do]: rez u sredini stanke između uzastopnih snimki
    ParlaSpeecha; snimke se spajaju dok komad ne prijeđe `najdulje`; komad dulji od toga podijeli se na jednake."""
    sn = sorted(snimke, key=lambda s: s["s"])
    if not sn:
        rezovi = []
    else:
        rezovi = [(a["e"] + b["s"]) / 2 for a, b in zip(sn, sn[1:])]
    granice = [od] + [r for r in rezovi if od < r < do] + [do]
    out, poc = [], granice[0]
    for i in range(1, len(granice)):
        kraj = granice[i]
        sljedeci = granice[i + 1] if i + 1 < len(granice) else None
        if sljedeci is None or sljedeci - poc > najdulje:
            out.append((poc, kraj))
            poc = kraj
    fin = []
    for a, b in out:
        n = max(1, int(-(-(b - a) // najdulje)))
        fin += [(a + (b - a) * j / n, a + (b - a) * (j + 1) / n) for j in range(n)]
    return fin


def mjeri(govor, model, mapa, niti=4, ispis=print):
    import mjerenje_poluglasova as mp
    govor = Path(govor)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    x = mp.citaj_wav(govor / "govor.wav")
    t0 = time.time()
    prepoznaj = ucitaj(model, mapa, niti)
    ucit = time.time() - t0
    reelovi, sek, zvuk = {}, 0.0, 0.0
    for ime, od, do in mp.dijelovi(ref, "reel", len(x) / SR):
        k = int(ime[4:])
        sn = [s for s in ref.get("snimke") or [] if s.get("govor") == k]
        tekstovi = []
        t = time.time()
        for a, b in komadi_reela(sn, od, do):
            tekstovi.append(prepoznaj(x[int(a * SR):int(b * SR)]))
        dt = time.time() - t
        sek, zvuk = sek + dt, zvuk + (do - od)
        reelovi[ime] = {"tekst": " ".join(t for t in tekstovi if t), "komada": len(tekstovi), "s": round(dt, 2)}
        ispis(f"{ime}: {do - od:.0f} s zvuka, {len(tekstovi)} komada, {dt:.1f} s — {reelovi[ime]['tekst'][:90]}",
              flush=True)
    return {"model": model, "opis": MODELI[model]["opis"], "izvor": ref.get("izvor"),
            "govori": [g.get("id") for g in ref.get("govori") or []],
            "ucitavanje_s": round(ucit, 1), "sekundi": round(sek, 1), "minuta_zvuka": round(zvuk / 60, 2),
            "s_po_minuti": round(sek / max(zvuk / 60, 1e-6), 2), "niti": niti, "reelovi": reelovi}


def izvoz(put):
    b = base64.b64encode(gzip.compress(Path(put).read_bytes())).decode()
    print(PAKET_OD)
    for i in range(0, len(b), 76):
        print(b[i:i + 76])
    print(PAKET_DO)


def uvoz(log, izlaz):
    import re
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    i = tekst.rfind(PAKET_OD)
    j = tekst.find(PAKET_DO, i)
    if i < 0 or j < 0:
        sys.exit("u logu nema paketa slušatelja")
    redci = [re.sub(r"^\S+Z\s", "", r).strip() for r in tekst[i + len(PAKET_OD):j].splitlines()]
    b64 = "".join(re.findall(r"[A-Za-z0-9+/=]+", "".join(redci)))
    Path(izlaz).write_bytes(gzip.decompress(base64.b64decode(b64)))
    return izlaz


# --- ocjena -------------------------------------------------------------------------------------------------

def bez_kvacica(tok):
    """č ć → c, š → s, ž → z, đ → dj (riječ „čuta” bez kvačica: drugi model ju je ČUO, Claude zna napisati)."""
    out = []
    for t in tok:
        t = t.replace("đ", "dj")
        out.append("".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn"))
    return out


def _kaze(ops, a1, a2, hyp):
    """`mjerenje_ispravka._sto_kaze_drugi` s već izračunatim poravnanjem (ref ↔ hyp)."""
    out = []
    for op, i1, i2, j1, j2 in ops:
        if a1 == a2:
            if op in ("insert", "replace") and i1 <= a1 <= i2 and (op == "insert" or i1 == a1 == i2):
                out.extend(hyp[j1:j2])
            continue
        if i2 <= a1 or i1 >= a2:
            continue
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            out.extend(hyp[j1 + max(a1, i1) - i1:j1 + min(a2, i2) - i1])
        elif op == "replace":
            out.extend(hyp[j1:j2])
    return out


RAZREDI_T = ("inačica", "oba motora isto", "Parakeet točno", "oba krivo")


def ocijeni_reel(r, treci):
    """Pogreške whisperova titla (prije Claudea, jednakovrijedni zapis) po razredu M17.3c + je li treći točan.
    → dict brojeva riječi."""
    ref = mi.jednakovrijedno(r["referenca"])
    prije = mi.jednakovrijedno(mi._tekst(r))
    drugi = mi.jednakovrijedno(" ".join(x["tekst"] for x in sorted(r.get("druga_citanja") or [],
                                                                     key=lambda x: x["recenica"])))
    tr = mi.jednakovrijedno(treci)
    ops_p = mtg._poravnaj_tok(ref, prije)
    ops_d = mtg._poravnaj_tok(ref, drugi)
    ops_t = mtg._poravnaj_tok(ref, tr)
    ref_bk = bez_kvacica(ref)
    z = {f"{k}{s}": 0 for k in RAZREDI_T for s in ("", "|treći točno", "|treći bez kvačica")}
    z.update({"glasanje popravi": 0, "glasanje pokvari": 0, "treći krivo gdje whisper točno": 0,
              "pogrešaka whisper": 0, "pogrešaka Parakeet": 0, "pogrešaka treći": 0, "riječi": len(ref),
              "oznaka treći: pogreške": 0, "oznaka Parakeet: pogreške": 0, "Parakeet krivo gdje whisper točno": 0})
    primjeri = []
    for op, a1, a2, b1, b2 in ops_p:
        if op == "equal":
            # šum trećeg i glasanje koje bi pokvarilo točnu whisperovu riječ
            for i in range(a1, a2):
                kt = _kaze(ops_t, i, i + 1, tr)
                kd = _kaze(ops_d, i, i + 1, drugi)
                if kd != ref[i:i + 1]:
                    z["Parakeet krivo gdje whisper točno"] += 1
                if kt != ref[i:i + 1]:
                    z["treći krivo gdje whisper točno"] += 1
                    if kt and kt == kd:
                        z["glasanje pokvari"] += 1
            continue
        n = max(a2 - a1, b2 - b1)
        z["pogrešaka whisper"] += n
        nasi = prije[b1:b2]
        kd = _kaze(ops_d, a1, a2, drugi)
        kt = _kaze(ops_t, a1, a2, tr)
        tocno = ref[a1:a2]
        # oznaka „motor čuje drukčije od whispera” (kao slusatelj.neslaganja, bez filtara): pogreška pod oznakom
        z["oznaka treći: pogreške"] += n if kt != nasi else 0
        z["oznaka Parakeet: pogreške"] += n if kd != nasi else 0
        if mtg.je_inacica(tocno, nasi):
            raz = "inačica"
        elif kd == nasi:
            raz = "oba motora isto"
        elif kd == tocno:
            raz = "Parakeet točno"
        else:
            raz = "oba krivo"
        z[raz] += n
        if kt == tocno:
            z[raz + "|treći točno"] += n
        if bez_kvacica(kt) == ref_bk[a1:a2]:
            z[raz + "|treći bez kvačica"] += n
        if kt == tocno and kd == tocno:
            z["glasanje popravi"] += n
        if raz == "oba krivo" and bez_kvacica(kt) == ref_bk[a1:a2] and len(primjeri) < 400:
            primjeri.append(f"{' '.join(tocno) or '∅'} — whisper {' '.join(nasi) or '∅'}, Parakeet "
                            f"{' '.join(kd) or '∅'}, treći {' '.join(kt) or '∅'}")
    for ops, k in ((ops_d, "pogrešaka Parakeet"), (ops_t, "pogrešaka treći")):
        z[k] = sum(max(a2 - a1, b2 - b1) for op, a1, a2, b1, b2 in ops if op != "equal")
    return z, primjeri


def ocijeni(skup, treci):
    """skup (mjerenje_titla_govora pripremi) + rezultat `mjeri` jednog modela → zbroj i u minuti."""
    minuta = sum(r["minuta"] for r in skup.values())
    z, primjeri, nema = None, [], []
    for ime, r in skup.items():
        t = (treci.get("reelovi") or {}).get(ime)
        if t is None:
            nema.append(ime)
            continue
        a, p = ocijeni_reel(r, t["tekst"])
        z = a if z is None else {k: z[k] + a[k] for k in z}
        primjeri += [f"{ime}: {x}" for x in p]
    if nema:
        minuta -= sum(skup[i]["minuta"] for i in nema)
    um = {k: round(v / max(minuta, 1e-6), 2) for k, v in (z or {}).items()}
    return {"model": treci.get("model"), "opis": treci.get("opis"), "minuta": round(minuta, 2), "zbroj": z,
            "u_minuti": um, "nema": nema, "primjeri": primjeri, "s_po_minuti": treci.get("s_po_minuti"),
            "ucitavanje_s": treci.get("ucitavanje_s")}


def _pct(a, b):
    return f"{100 * a / b:.0f} %" if b else "–"


def tablica(rezultati, primjera=12):
    out = ["| | " + " | ".join(r["model"] for r in rezultati) + " |",
           "|---|" + "---|" * len(rezultati)]

    def red(naziv, f):
        out.append(f"| {naziv} | " + " | ".join(f(r) for r in rezultati) + " |")
    red("pogrešnih riječi u minuti: whisper / Parakeet / treći",
        lambda r: f"{r['u_minuti']['pogrešaka whisper']} / {r['u_minuti']['pogrešaka Parakeet']} / "
                  f"**{r['u_minuti']['pogrešaka treći']}**")
    for k in RAZREDI_T:
        red(f"{k}: u minuti → treći točno (bez kvačica)",
            lambda r, k=k: f"{r['u_minuti'][k]} → {r['u_minuti'][k + '|treći točno']} "
                           f"({r['u_minuti'][k + '|treći bez kvačica']}; "
                           f"{_pct(r['zbroj'][k + '|treći bez kvačica'], r['zbroj'][k])})")
    red("**oba krivo → treći čuo (bez kvačica), u minuti**",
        lambda r: f"**{r['u_minuti']['oba krivo|treći bez kvačica']}**")
    red("curenje: „oba isto” → treći kao zapisnik",
        lambda r: _pct(r["zbroj"]["oba motora isto|treći točno"], r["zbroj"]["oba motora isto"]))
    red("šum: treći krivo gdje je whisper točan, u minuti", lambda r: str(r["u_minuti"]["treći krivo gdje whisper točno"]))
    red("glasanje bez Claudea: popravi / pokvari u minuti",
        lambda r: f"{r['u_minuti']['glasanje popravi']} / {r['u_minuti']['glasanje pokvari']}")
    for tko, kr in (("Parakeet", "Parakeet krivo gdje whisper točno"), ("treći", "treći krivo gdje whisper točno")):
        red(f"oznaka whisper ≠ {tko}: u minuti, odziv / preciznost",
            lambda r, tko=tko, kr=kr: (
                f"{round((r['zbroj'][f'oznaka {tko}: pogreške'] + r['zbroj'][kr]) / max(r['minuta'], 1e-6), 1)}, "
                f"{_pct(r['zbroj'][f'oznaka {tko}: pogreške'], r['zbroj']['pogrešaka whisper'])} / "
                f"{_pct(r['zbroj'][f'oznaka {tko}: pogreške'], r['zbroj'][f'oznaka {tko}: pogreške'] + r['zbroj'][kr])}"))
    red("s po minuti zvuka (učitavanje)", lambda r: f"{r.get('s_po_minuti')} ({r.get('ucitavanje_s')} s)")
    for r in rezultati:
        if r["primjeri"]:
            out.append(f"\n**{r['model']}** — „oba krivo”, treći čuo ({len(r['primjeri'])}):")
            out += [f"- {x}" for x in r["primjeri"][:primjera]]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("govor")
    m.add_argument("--model", choices=sorted(MODELI), required=True)
    m.add_argument("--mapa", default="slusatelji_modeli")
    m.add_argument("--niti", type=int, default=4)
    m.add_argument("--izlaz", required=True)
    e = sub.add_parser("izvoz")
    e.add_argument("treci")
    u = sub.add_parser("uvoz")
    u.add_argument("log")
    u.add_argument("izlaz")
    z = sub.add_parser("zadatak", help="M17.3d2: zadatak za Claudea s korakom 7 za oznaku parakeet / canary / oba")
    z.add_argument("skup")
    z.add_argument("--oznake", choices=sorted(OZNAKE_KORAKA), required=True)
    z.add_argument("--izlaz", required=True)
    o = sub.add_parser("ocijeni")
    o.add_argument("skup")
    o.add_argument("treci", nargs="+")
    o.add_argument("--md")
    o.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "mjeri":
        r = mjeri(a.govor, a.model, a.mapa, a.niti)
        Path(a.izlaz).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{a.model}: {r['minuta_zvuka']} min zvuka, {r['sekundi']} s ({r['s_po_minuti']} s po minuti), "
              f"učitavanje {r['ucitavanje_s']} s")
    elif a.cmd == "izvoz":
        izvoz(a.treci)
    elif a.cmd == "uvoz":
        uvoz(a.log, a.izlaz)
    elif a.cmd == "zadatak":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        Path(a.izlaz).write_text(mi.zadatak(skup, korak7_za(a.oznake)), encoding="utf-8")
        print(f"{len(skup)} reelova, oznake {a.oznake} → {a.izlaz}")
    else:
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        rez = [ocijeni(skup, json.loads(Path(t).read_text(encoding="utf-8"))) for t in a.treci]
        md = tablica(rez)
        print(md)
        if a.md:
            Path(a.md).write_text(md + "\n", encoding="utf-8")
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
