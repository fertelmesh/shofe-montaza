"""M21.1a: treći slušatelj u buci auta — čuje li Canary-1B-v2 ili puni whisper large-v3 TOČNO riječi koje ni
whisper turbo ni Parakeet ne čuju (M20.3c: nakon Claudea u buci 10 dB ~6 krivih riječi u minuti, od toga oba
motora krivo 3,4–4,3 / min, Parakeetovo točno 0)?

Isti zvuk kao paket M20.3c (`tests/fixtures/ispravak_buka/m20_3c/skup_{tisina,buka}.json`, run 49920462302):
pokusaji.yml reelovi (FLEURS hr test, sjeme 11 / isto 29) i ista buka (make_buka_auta.py, DEMAND TCAR 10 dB) —
deterministički; `mjeri` provjeri da je referenca reela ista kao u skupu. Kandidat sluša ono što u reelu OSTANE
(zadržani odsječci plan.py iz skupa, kao u proizvodu), spojeno u komade ≤ 30 s gdje su odsječci susjedni, iz
zvuka pripremljenog kao za whisper i Parakeet (`transcribe.pripremi_zvuk`: u buci auta filtar niskih 200 Hz — bez
njega Canary na DEMAND TCAR, širokopojasno −21 dB, ne napiše ništa). Buka mora biti DEMAND (`provjeri_buku`).

Kandidati (ODLUKE 2026-12-17, M20.4b / M21.1a):
  canary    NVIDIA Canary-1B-v2 (CC-BY-4.0), onnx-asr int8 — `treci_slusatelj.MODELI`
  canary-fp32  isti model bez kvantizacije (int8 u buci auta ne napiše ništa — provjera je li to model ili int8)
  large-v3  OpenAI whisper large-v3 (MIT), faster-whisper int8, beam 5, bez upita i bez prethodnog teksta
  canary-int8pc        M21.2b: Canary int8 PO KANALU iz fp32 (MatMul, `quantize_dynamic(per_channel=True)` kao
                       poluglas), koder i dekoder — kvantizira se jednom u `--mapa`/<model> (`kvantiziraj_canary`)
  canary-int8pc-koder  isto, samo koder (dekoder fp32) — je li za tekst kriv kvantizirani dekoder
  canary-v2            M21.2c2a: model iz PROIZVODA — izdanje `canary-int8pc-v2` (`canary.ensure_model` u `--mapa`,
                       `canary.ucitaj`); rezultat ima i tekst po komadu (`komadi`: od, do, tekst) za oznake `[Canary: …]`

  python tests/treci_auto.py mjeri SKUP KORIJEN --model canary|canary-fp32|canary-int8pc|canary-int8pc-koder|large-v3
                                  [--zvuk filtar|mijes]
                                  [--niti 4] --izlaz treci.json
      KORIJEN = mapa s reel/reelN i isto/reelN (ključ skupa `reel_reel1` → KORIJEN/reel/reel1/govor.wav)
      --zvuk filtar (zadano, M21.1a): zvuk nakon `pripremi_zvuk` (filtar niskih) — whisper i Parakeet do 0.99.62.
      --zvuk mijes (M21.2a): ono što whisper u proizvodu 0.99.63+ prepoznaje na putu „govor u buci” —
             `transcribe.nacin_u_buci` + `ocisti_u_buci` (DPDFNet2) + 50 % izvornog; bez tutnjave isto kao filtar.
  python tests/treci_auto.py izvoz treci.json            # base64 u log (oznake kao treci_slusatelj.py)
  python tests/treci_auto.py uvoz LOG treci.json
  python tests/treci_auto.py ocijeni SKUP treci.json [treci2.json …] [--md DAT] [--json DAT]
      Pogreške whisperova titla prije Claudea po razredu (M17.3c / M20.3c: inačica, oba motora isto, Parakeet
      točno, Parakeet drukčije krivo) i je li kandidat čuo točno; Parakeet = njegove oznake u transcript.txt
      (`mjerenje_ispravka.parakeet_tokeni`, kao M20.3c). Prag za M21.2: od riječi koje oba motora čuju krivo
      (isto + drukčije) kandidat točno ≥ 30 %, a šum (kandidat drukčije gdje je whisper točan) ≤ Parakeetovog.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import treci_slusatelj as ts  # noqa: E402

SR = ts.SR
MODELI = {
    "canary": ts.MODELI["canary"],
    "canary-fp32": {"vrsta": "canary-fp32", "ime": "nemo-canary-1b-v2",
                    "opis": "Canary-1B-v2 fp32 (NVIDIA, CC-BY-4.0), onnx-asr"},
    "large-v3": {"vrsta": "whisper", "ime": "large-v3",
                 "opis": "Whisper large-v3 (OpenAI, MIT), faster-whisper int8, beam 5"},
    # M21.2b: int8 PO KANALU iz fp32 (kao poluglas M17.2d2b) — onnx-asr int8 je po tenzoru i u buci ne piše ništa
    "canary-int8pc": {"vrsta": "canary-int8pc", "ime": "nemo-canary-1b-v2", "dijelovi": ("encoder", "decoder"),
                      "opis": "Canary-1B-v2 int8 po kanalu (koder + dekoder, MatMul), onnx-asr"},
    "canary-int8pc-koder": {"vrsta": "canary-int8pc", "ime": "nemo-canary-1b-v2", "dijelovi": ("encoder",),
                            "opis": "Canary-1B-v2 int8 po kanalu samo koder (dekoder fp32), onnx-asr"},
    # M21.2c2a: isti model i isti kod kao proizvod 0.99.69+ (izdanje v2, težine u 7 bita — radi i bez VNNI-ja)
    "canary-v2": {"vrsta": "izdanje", "ime": "nemo-canary-1b-v2",
                  "opis": "Canary-1B-v2 izdanje canary-int8pc-v2 (proizvod: canary.py), onnx-asr"},
}
CANARY_REPO = "istupakov/canary-1b-v2-onnx"
CANARY_DIJELOVI = ("encoder", "decoder")
KVANT = "int8pc"         # onnx-asr traži `<dio>-model?<kvantizacija>.onnx` → `encoder-model.int8pc.onnx`


def skini_canary_fp32(mapa=None):
    """fp32 izvoz istupakov (~4 GB; koder s vanjskim podacima) u `mapa/canary-fp32` kao PRAVE datoteke
    (`local_dir`): predmemorija HuggingFacea drži simboličke poveznice, a onnx vanjske podatke kroz poveznicu odbija
    (PR #283, prvi pokret). Ponovni poziv ne skida ono što već postoji. Isto čita i `canary-fp32` (M21.2b: fp32 i
    int8 po kanalu na istom stroju iz istih datoteka). → (mapa, revizija ili None)."""
    from huggingface_hub import HfApi, snapshot_download
    obrasci = ["config.json", "config.yaml", "vocab.txt"] + [f"{d}-model.onnx*" for d in CANARY_DIJELOVI]
    cilj = Path(mapa or "slusatelji_modeli") / "canary-fp32"
    snapshot_download(CANARY_REPO, allow_patterns=obrasci, local_dir=cilj)
    try:
        revizija = HfApi().model_info(CANARY_REPO).sha
    except Exception:  # noqa: BLE001 — revizija je samo zapis
        revizija = None
    return cilj, revizija


def _kopiraj(izvor, cilj):
    """Prava kopija (predmemorija HuggingFacea ima simboličke poveznice; onnx odbija vanjske podatke s više tvrdih
    poveznica kao mogući napad, pa ni `os.link`)."""
    import shutil
    Path(cilj).unlink(missing_ok=True)       # ponovo preko iste mape (prekinut posao): stara kopija
    shutil.copyfile(izvor, cilj)


# M21.2c1c: težine MatMul-a. s8 = puni int8 (izdanje v1, M21.2b) — na x86 BEZ VNNI-ja onnxruntime U8S8 množi
# parove s VPMADDUBSW u int16 sa zasićenjem: 255 · 127 · 2 = 64770 > 32767 → „tone, tone, …” (PR #285).
# s7 = int8 u 7 bita (`reduce_range`, raspon −64…64): 255 · 64 · 2 = 32640 ≤ 32767 → bez zasićenja, isti
# rezultat sa i bez VNNI-ja. u8 = težine uint8 (U8U8, druga jezgra bez VPMADDUBSW) — rezerva ako s7 izgubi prag.
TEZINE = {"s8": ("QInt8", False, "int8 po kanalu"),
          "s7": ("QInt8", True, "int8 po kanalu, 7 bita (reduce_range)"),
          "u8": ("QUInt8", False, "uint8 po kanalu (U8U8)")}
INT16_MAX = 32767


def najveci_par(qmin, qmax, aktivacija=255):
    """Najveći |zbroj para| u8 aktivacija × int8 težine prije zbrajanja u int32 (VPMADDUBSW bez VNNI-ja)."""
    return 2 * aktivacija * max(abs(int(qmin)), abs(int(qmax)))


def kvantiziraj_canary(fp32, cilj, dijelovi=CANARY_DIJELOVI, ispis=print, tezine="s8"):
    """fp32 mapa onnx-asr (config.json, vocab.txt, `<dio>-model.onnx` [+ `.onnx.data`]) → `cilj` s
    `<dio>-model.int8pc.onnx` za svaki dio Canaryja: dijelovi iz `dijelovi` MatMul int8 PO KANALU
    (`quantize_dynamic(per_channel=True)`, kao poluglas), ostali fp32 pod istim imenom (onnx-asr traži oba s istom
    kvantizacijom; vanjski podaci ostaju pod izvornim imenom na koje model pokazuje). Vanjski podaci i za izlaz
    (koder fp32 > 2 GB). → podaci {dio: {nacin, bajtova, s}}."""
    from onnxruntime.quantization import QuantType, quantize_dynamic
    if tezine not in TEZINE:
        raise ValueError(f"težine {tezine!r}: poznate su {', '.join(TEZINE)}")
    vrsta, smanji, opis = TEZINE[tezine]
    fp32, cilj = Path(fp32), Path(cilj)
    nepoznati = set(dijelovi) - set(CANARY_DIJELOVI)
    if nepoznati:
        raise ValueError(f"nepoznati dijelovi Canaryja: {sorted(nepoznati)}")
    for d in dijelovi:
        for p in (fp32 / f"{d}-model.onnx", fp32 / f"{d}-model.onnx.data"):
            if p.is_symlink():
                raise ValueError(f"{p}: simbolička poveznica (predmemorija HuggingFacea?) — onnx takve vanjske "
                                 "podatke odbija; skini s `local_dir` (skini_canary_fp32)")
    cilj.mkdir(parents=True, exist_ok=True)
    for ime in ("config.json", "vocab.txt"):
        if (fp32 / ime).exists():
            _kopiraj(fp32 / ime, cilj / ime)
    info = {}
    for d in CANARY_DIJELOVI:
        izvor, izlaz = fp32 / f"{d}-model.onnx", cilj / f"{d}-model.{KVANT}.onnx"
        for stari in (izlaz, izlaz.with_name(izlaz.name + ".data")):
            stari.unlink(missing_ok=True)
        t = time.perf_counter()
        if d in dijelovi:
            quantize_dynamic(str(izvor), str(izlaz), op_types_to_quantize=["MatMul"], per_channel=True,
                             reduce_range=smanji, weight_type=getattr(QuantType, vrsta),
                             use_external_data_format=True)
            nacin = opis
            datoteke = [izlaz, izlaz.with_name(izlaz.name + ".data")]
        else:
            _kopiraj(izvor, izlaz)
            podaci = izvor.with_name(izvor.name + ".data")
            if podaci.exists():
                _kopiraj(podaci, cilj / podaci.name)
            nacin = "fp32"
            datoteke = [izlaz, cilj / podaci.name]
        info[d] = {"nacin": nacin, **({"tezine": tezine} if d in dijelovi else {}), "bajtova": sum(p.stat().st_size for p in datoteke if p.exists()),
                   "s": round(time.perf_counter() - t, 1)}
        ispis(f"Canary {d}: {nacin}, {info[d]['bajtova'] / 1e6:.0f} MB, {info[d]['s']} s", flush=True)
    (cilj / "kvantizacija.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info
NAJDULJE_KOMAD = 30.0
SPOJI_STANKU = 1.0      # susjedni zadržani odsječci s manjom stankom su jedan komad (isti kontekst kao u videu)
RUB = 0.15              # zvuk oko komada (odsječci plan.py su na rubu riječi)
PRAG_TOCNO = 0.30       # M21.1a: od riječi „oba motora krivo” kandidat točno barem toliko
OBA_KRIVO = ("oba motora isto", "oba krivo")


def ucitaj(model, mapa=None, niti=4):
    """→ funkcija(zvuk float32 16 kHz) → tekst."""
    m = MODELI[model]
    if m["vrsta"] == "izdanje":           # M21.2c2a: proizvod (doctor.py --preuzmi canary → canary.ucitaj)
        import canary
        t = time.perf_counter()
        cilj = canary.ensure_model(Path(mapa or "slusatelji_modeli"), ispis=lambda *a, **k: print(*a, **k))
        info = {"izdanje": canary.IZDANJE, "skidanje_s": round(time.perf_counter() - t, 1)}
        try:
            import poluglas_bert
            info["procesor"] = poluglas_bert.opis_procesora()
        except Exception:  # noqa: BLE001 — samo zapis
            pass
        prepoznaj = canary.ucitaj(cilj, niti)
        prepoznaj.info = info
        return prepoznaj
    if m["vrsta"] == "canary-int8pc":     # M21.2b: kvantizira se jednom iz fp32 u `mapa/<model>`
        import onnx_asr
        import onnxruntime as rt
        cilj = Path(mapa or "slusatelji_modeli") / model
        gotovo = cilj / "kvantizacija.json"
        info = {}
        if not gotovo.exists():
            t = time.perf_counter()
            fp32, revizija = skini_canary_fp32(mapa)
            info = {"revizija": revizija, "skidanje_s": round(time.perf_counter() - t, 1)}
            info["dijelovi"] = kvantiziraj_canary(fp32, cilj, m["dijelovi"])
        else:
            info["dijelovi"] = json.loads(gotovo.read_text(encoding="utf-8"))
        so = rt.SessionOptions()
        so.intra_op_num_threads = niti
        asr = onnx_asr.load_model(m["ime"], path=cilj, quantization=KVANT, sess_options=so)

        def prepoznaj(x):
            return str(asr.recognize(x, sample_rate=SR, language="hr")).strip()
        prepoznaj.info = info
        return prepoznaj
    if m["vrsta"] == "canary-fp32":       # int8 (per-tensor) u buci auta napiše prazno / „O, o, o …” (M21.1a)
        import onnx_asr
        import onnxruntime as rt
        so = rt.SessionOptions()
        so.intra_op_num_threads = niti
        fp32, _ = skini_canary_fp32(mapa)          # M21.2b: iste prave datoteke iz kojih se kvantizira
        asr = onnx_asr.load_model(m["ime"], path=fp32, sess_options=so)

        def prepoznaj(x):
            return str(asr.recognize(x, sample_rate=SR, language="hr")).strip()
        return prepoznaj
    if m["vrsta"] != "whisper":
        return ts.ucitaj(model, mapa, niti)
    from faster_whisper import WhisperModel
    w = WhisperModel(m["ime"], device="cpu", compute_type="int8", cpu_threads=niti)

    def prepoznaj(x):
        segs, _ = w.transcribe(x, language="hr", beam_size=5, condition_on_previous_text=False,
                               vad_filter=False)
        return " ".join(s.text.strip() for s in segs).strip()
    return prepoznaj


def komadi_odsjecaka(odsjecci, trajanje=None, najdulje=NAJDULJE_KOMAD, stanka=SPOJI_STANKU, rub=RUB):
    """Zadržani odsječci [{od, do}] → komadi (od, do) za kandidata: susjedni (stanka ≤ `stanka`) spojeni dok komad
    ne prijeđe `najdulje`; odsječak dulji od toga podijeli se na jednake dijelove; ± `rub` bez preklapanja."""
    sn = sorted((float(s["od"]), float(s["do"])) for s in odsjecci if s["do"] > s["od"])
    grupe = []
    for a, b in sn:
        if grupe and a - grupe[-1][1] <= stanka and b - grupe[-1][0] <= najdulje:
            grupe[-1][1] = max(grupe[-1][1], b)
        else:
            grupe.append([a, b])
    out = []
    for a, b in grupe:
        n = max(1, int(-(-(b - a) // najdulje)))
        out += [(a + (b - a) * j / n, a + (b - a) * (j + 1) / n) for j in range(n)]
    fin = []
    for i, (a, b) in enumerate(out):
        lijevo = max(0.0, a - rub)
        if i and lijevo < fin[-1][1]:
            lijevo = max(fin[-1][1], a - (a - out[i - 1][1]) / 2)
        desno = b + rub
        if i + 1 < len(out):
            desno = min(desno, b + (out[i + 1][0] - b) / 2)
        if trajanje is not None:
            desno = min(desno, trajanje)
        fin.append((round(lijevo, 3), round(desno, 3)))
    return fin


def mapa_reela(korijen, ime):
    """`reel_reel1` → KORIJEN/reel/reel1, `isto_reel1` → KORIJEN/isto/reel1."""
    a, _, b = ime.partition("_")
    return Path(korijen) / a / b


def provjeri_referencu(r, ref):
    """Isti zvuk kao skup: referenca reela (zadržane rečenice) mora biti ista kao u skupu."""
    tekst = " ".join(x["t"] for x in ref.get("recenice") or [])
    if tekst != r["referenca"]:
        raise SystemExit(f"referenca reela nije ista kao u skupu ({tekst[:60]!r} ≠ {r['referenca'][:60]!r}) — "
                         "drukčiji reelovi (sjeme, FLEURS)?")


def provjeri_buku(d):
    """Buka mora biti DEMAND TCAR kao u paketu M20.3c (make_buka_auta.py bez Zenoda tiho uzme sintetsku)."""
    b = Path(d) / "buka.json"
    if b.exists():
        izvor = json.loads(b.read_text(encoding="utf-8")).get("izvor_buke") or ""
        if "DEMAND" not in izvor:
            raise SystemExit(f"{d}: buka nije DEMAND TCAR ({izvor!r}) — nije isti zvuk kao paket M20.3c")


ZVUKOVI = ("filtar", "mijes")


def zvuk_kao_proizvod(wav, ispis=print, zvuk="filtar"):
    """Zvuk koji u proizvodu dobiju motori (transcribe.pripremi_zvuk: filtar niskih 200 Hz kod tutnjave auta,
    pojačanje tihe snimke) — i treći slušatelj bi slušao njega. → (zvuk float32 16 kHz, podaci pripreme).
    `zvuk="mijes"` (M21.2a): na putu „govor u buci” još i čišćenje i miješanje kao za whisper u proizvodu
    (0.99.63+: DPDFNet2 + 50 % izvornog; podaci dobiju `u_buci` = način i `ciscenje_s`)."""
    import transcribe as tr
    if zvuk not in ZVUKOVI:
        raise ValueError(f"zvuk {zvuk!r}: poznati su {', '.join(ZVUKOVI)}")
    x = tr.load_audio(wav)
    x, podaci = tr.pripremi_zvuk(wav, x, ispis=lambda *a, **k: ispis(*a, **k))
    if zvuk == "filtar":
        return x, podaci
    nacin = tr.nacin_u_buci(podaci, motor="whisper", trajanje=len(x) / SR, ispis=ispis)
    if not nacin or nacin.get("ulaz") != "ciscenje":
        return x, podaci                 # bez tutnjave (ili prekidač) whisper sluša filtriran zvuk
    import govornici
    t = time.perf_counter()
    cist = tr.ocisti_u_buci(x, nacin)
    if nacin.get("mijes"):
        x = govornici.pomijesaj_s_izvornim(x, cist, nacin["mijes"])
    else:
        x = cist
    podaci["u_buci"] = nacin
    podaci["ciscenje_s"] = round(time.perf_counter() - t, 2)
    return x, podaci


def mjeri(skup, korijen, model, mapa=None, niti=4, ispis=print, prepoznaj=None, zvuk="filtar"):
    t0 = time.time()
    prepoznaj = prepoznaj or ucitaj(model, mapa, niti)
    ucit = time.time() - t0
    reelovi, sek, ukupno = {}, 0.0, 0.0
    for ime, r in skup.items():
        d = mapa_reela(korijen, ime)
        provjeri_referencu(r, json.loads((d / "referenca.json").read_text(encoding="utf-8")))
        provjeri_buku(d)
        x, priprema = zvuk_kao_proizvod(d / "govor.wav", ispis, zvuk=zvuk)
        komadi = komadi_odsjecaka(r["odsjecci"], len(x) / SR)
        t = time.time()
        tekstovi = [prepoznaj(x[int(a * SR):int(b * SR)]) for a, b in komadi]
        dt = time.time() - t
        trajanje = sum(b - a for a, b in komadi)
        sek, ukupno = sek + dt, ukupno + trajanje
        reelovi[ime] = {"tekst": " ".join(t for t in tekstovi if t), "komada": len(komadi), "s": round(dt, 2),
                        "komadi": [{"od": a, "do": b, "tekst": t} for (a, b), t in zip(komadi, tekstovi)],
                        "zvuka_s": round(trajanje, 1),
                        "priprema": {k: priprema.get(k) for k in ("filtar_hz", "pojacano_db", "tutnjava_db",
                                                                  "u_buci", "ciscenje_s") if k in priprema}}
        ispis(f"{ime}: {trajanje:.0f} s zvuka, {len(komadi)} komada, {dt:.1f} s — {reelovi[ime]['tekst'][:90]}",
              flush=True)
    return {"model": model, "opis": MODELI[model]["opis"], "zvuk": zvuk,
            "izvor": next(iter(skup.values())).get("izvor"),
            **({"kvantizacija": prepoznaj.info} if getattr(prepoznaj, "info", None) else {}),
            "ucitavanje_s": round(ucit, 1), "sekundi": round(sek, 1), "minuta_zvuka": round(ukupno / 60, 2),
            "s_po_minuti": round(sek / max(ukupno / 60, 1e-6), 2), "niti": niti, "reelovi": reelovi}


def s_parakeetom(r):
    """Reel skupa M20.3c s Parakeetom kao „drugim” za `treci_slusatelj.ocijeni_reel`: njegove riječi iz oznaka u
    transcript.txt (whisperove gdje oznake nema — „isto kao whisper”, kao M20.3c)."""
    pk, _, _ = mi.parakeet_tokeni(r)
    return {**r, "druga_citanja": [{"recenica": 0, "tekst": " ".join(pk)}]}


def ocijeni(skup, treci):
    rez = ts.ocijeni({ime: s_parakeetom(r) for ime, r in skup.items()}, treci)
    if treci.get("zvuk") and treci["zvuk"] != "filtar":      # M21.2a: isti model na drugom zvuku = drugi stupac
        rez["model"] = f"{rez['model']} ({treci['zvuk']})"
    rez["zvuk"] = treci.get("zvuk") or "filtar"
    z = rez["zbroj"] or {}
    oba = sum(z.get(k, 0) for k in OBA_KRIVO)
    tocno = sum(z.get(k + "|treći točno", 0) for k in OBA_KRIVO)
    bez = sum(z.get(k + "|treći bez kvačica", 0) for k in OBA_KRIVO)
    sum_t, sum_p = z.get("treći krivo gdje whisper točno", 0), z.get("Parakeet krivo gdje whisper točno", 0)
    rez["oba_krivo"] = {"rijeci": oba, "treci_tocno": tocno, "treci_bez_kvacica": bez,
                        "udio": round(tocno / oba, 3) if oba else 0.0,
                        "u_minuti": round(tocno / max(rez["minuta"], 1e-6), 2)}
    rez["wer"] = {k: round(z.get(f"pogrešaka {k}", 0) / max(z.get("riječi", 0), 1), 3)
                  for k in ("whisper", "Parakeet", "treći")}
    rez["prolazi"] = bool(oba) and tocno / oba >= PRAG_TOCNO and sum_t <= sum_p
    return rez


def tablica(rezultati, primjera=12):
    out = [ts.tablica(rezultati, primjera), "", "| M21.1a | " + " | ".join(r["model"] for r in rezultati) + " |",
           "|---|" + "---|" * len(rezultati)]

    def red(naziv, f):
        out.append(f"| {naziv} | " + " | ".join(f(r) for r in rezultati) + " |")
    red("WER (titl prije Claudea): whisper / Parakeet / treći",
        lambda r: " / ".join(f"{100 * r['wer'][k]:.1f} %" for k in ("whisper", "Parakeet", "treći")))
    red("oba motora krivo (isto + drukčije) → treći točno",
        lambda r: f"{r['oba_krivo']['treci_tocno']} / {r['oba_krivo']['rijeci']} "
                  f"(**{100 * r['oba_krivo']['udio']:.0f} %**, {r['oba_krivo']['u_minuti']} / min; bez kvačica "
                  f"{r['oba_krivo']['treci_bez_kvacica']})")
    red("šum u minuti: treći / Parakeet (krivo gdje je whisper točan)",
        lambda r: f"{r['u_minuti']['treći krivo gdje whisper točno']} / "
                  f"{r['u_minuti']['Parakeet krivo gdje whisper točno']}")
    red(f"prag M21.2 (≥ {100 * PRAG_TOCNO:.0f} %, šum ≤ Parakeetovog)",
        lambda r: "**prolazi**" if r["prolazi"] else "ne prolazi")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("skup")
    m.add_argument("korijen")
    m.add_argument("--model", choices=sorted(MODELI), required=True)
    m.add_argument("--mapa", default="slusatelji_modeli")
    m.add_argument("--niti", type=int, default=4)
    m.add_argument("--zvuk", choices=ZVUKOVI, default="filtar")
    m.add_argument("--izlaz", required=True)
    e = sub.add_parser("izvoz")
    e.add_argument("treci")
    u = sub.add_parser("uvoz")
    u.add_argument("log")
    u.add_argument("izlaz")
    o = sub.add_parser("ocijeni")
    o.add_argument("skup")
    o.add_argument("treci", nargs="+")
    o.add_argument("--md")
    o.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "mjeri":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        r = mjeri(skup, a.korijen, a.model, a.mapa, a.niti, zvuk=a.zvuk)
        Path(a.izlaz).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{a.model} ({a.zvuk}): {r['minuta_zvuka']} min zvuka, {r['sekundi']} s "
              f"({r['s_po_minuti']} s po minuti), "
              f"učitavanje {r['ucitavanje_s']} s")
    elif a.cmd == "izvoz":
        ts.izvoz(a.treci)
    elif a.cmd == "uvoz":
        ts.uvoz(a.log, a.izlaz)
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
