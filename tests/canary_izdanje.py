"""Izdanje Canaryja int8 po kanalu za proizvod (M21.2c1): pomoćne naredbe za `.github/workflows/canary_izdanje.yml`.

  python tests/canary_izdanje.py kvantiziraj IZLAZ [--mapa slusatelji_modeli] [--tezine s8|s7|u8]
      fp32 izvoz istupakov iz ZAKUCANE revizije (`REVIZIJA`) → IZLAZ s datotekama koje proizvod skida
      (`treci_auto.kvantiziraj_canary`, koder + dekoder; v1 = s8 kao M21.2b, v2 = s7 bez zasićenja bez VNNI-ja)
  python tests/canary_izdanje.py provjeri IZLAZ SKUP KORIJEN --usporedi M21_2B.json [--izdanje TAG]
                                          [--slaganje-m21-2b 0.97|0] [--json p.json] [--md p.md]
      proizvodni kod (`canary.ucitaj(IZLAZ)`) na zadržanim odsječcima skupa m21_1b3, zvuk `mijes`; mora proći
      prag M21.2 (oba krivo → točno ≥ 30 %), WER najviše `WER_VISE` lošiji od M21.2b i (v1) slagati se s tekstom
      M21.2b (run 50224618271) po riječima ≥ `--slaganje-m21-2b` — inače izlaz 1 i ništa se ne objavi.
      Zapisuje i procesor posla (VNNI da / ne).
  python tests/canary_izdanje.py sazetak p1.json p2.json … [--md s.md] [--json s.json]
      M21.2c1c: provjere s više runnera — svaka prolazi, barem jedan posao s VNNI-jem i jedan bez njega, tekst
      svakog posla ≥ `SLAGANJE` isti kao prvi posao s VNNI-jem; inače izlaz 1
  python tests/canary_izdanje.py datoteke IZLAZ --provjera p.json [--izdanje TAG] [--sazetak s.json]
      SHA256SUMS (samo datoteke modela) i README.md s izvorom, revizijom, provjerom i licencom
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path

KORIJEN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(KORIJEN / "shofe-montaza" / "scripts"))

import canary  # noqa: E402

# M21.2b mjeren na ovoj reviziji (fixtures/treci_auto/m21_2b/*.json „revizija”); nova revizija = novo izdanje
REVIZIJA = "dde2d9c2f15edb274b8751790c1437e361594838"
SLAGANJE = 0.97          # isti model i kvantizacija, isti razred procesora (VNNI, AVX-512) → tekst skoro isti
# M21.2c1c1 (PR #286, run 50274669646): v2 na EPYC 7763 (AVX2, bez VNNI-ja i AVX-512) prema Xeonu 6973P / EPYC
# 9V74 (VNNI + AVX-512): 96,2 % isti tekst uz jednaku kvalitetu (34 % / 31 %, WER 13,1 / 13,4 %; „Koze” / „Goze”) —
# druge fp32 i int8 jezgre mijenjaju pokoju riječ pohlepnog dekodiranja. Pokvaren izlaz („tone, tone”) je ~0 %.
SLAGANJE_DRUGI_RAZRED = 0.93
WER_VISE = 0.02          # v2 (7 bita) smije biti najviše 2 postotna boda lošiji od M21.2b (int8, 12,6 %)
TEZINE = "s7"            # zadano za nova izdanja (v2+): bez zasićenja na procesoru bez VNNI-ja (PR #285)
NIJE_MODEL = {"kvantizacija.json", "README.md", "LICENSE", canary.POPIS}


def _rijeci(t):
    return re.findall(r"\w+", str(t).lower())


def slaganje(a, b):
    """Udio riječi koje se slažu (difflib po riječima, 0–1) — isti tekst = 1."""
    ra, rb = _rijeci(a), _rijeci(b)
    if not ra and not rb:
        return 1.0
    return difflib.SequenceMatcher(None, ra, rb, autojunk=False).ratio()


def skini_fp32(mapa="slusatelji_modeli", revizija=REVIZIJA):
    """fp32 izvoz iz zakucane revizije kao PRAVE datoteke (`local_dir`, kao `treci_auto.skini_canary_fp32`: onnx
    vanjske podatke kroz simboličku poveznicu predmemorije odbija)."""
    import treci_auto as ta
    from huggingface_hub import snapshot_download
    obrasci = ["config.json", "config.yaml", "vocab.txt"] + [f"{d}-model.onnx*" for d in ta.CANARY_DIJELOVI]
    cilj = Path(mapa) / "canary-fp32"
    snapshot_download(ta.CANARY_REPO, allow_patterns=obrasci, local_dir=cilj, revision=revizija)
    return cilj, revizija


def kvantiziraj(izlaz, mapa="slusatelji_modeli", ispis=print, skini=skini_fp32, tezine=TEZINE):
    import treci_auto as ta
    fp32, rev = skini(mapa)
    info = {"revizija": rev, "tezine": tezine,
            "dijelovi": ta.kvantiziraj_canary(fp32, izlaz, ta.CANARY_DIJELOVI, ispis=ispis, tezine=tezine)}
    (Path(izlaz) / "kvantizacija.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def procesor_posla():
    import poluglas_bert
    return poluglas_bert.opis_procesora()


def provjeri(izlaz, skup, korijen, usporedi, niti=4, ispis=print, prepoznaj=None, izdanje=canary.IZDANJE,
             slaganje_min=SLAGANJE, procesor=None):
    """→ (prolazi, rezultat). `prepoznaj` / `procesor` samo za test (inače `canary.ucitaj(izlaz)` — proizvodni
    kod — i procesor ovog stroja). `slaganje_min` 0: slaganje s M21.2b se samo ispiše (v2 je druga kvantizacija)."""
    import time

    import treci_auto as ta
    t = time.perf_counter()
    prepoznaj = prepoznaj or canary.ucitaj(izlaz, niti)
    ucit = time.perf_counter() - t
    r = ta.mjeri(skup, korijen, "canary-int8pc", prepoznaj=prepoznaj, ispis=ispis, zvuk="mijes")
    r["ucitavanje_s"] = round(ucit + r.get("ucitavanje_s", 0), 1)       # mjeri dobije već učitan model
    r["opis"] = f"Canary-1B-v2 int8 po kanalu — izdanje {izdanje} (canary.py)"
    ocj = ta.ocijeni(skup, r)
    stari = usporedi["reelovi"]
    po_reelu = {ime: round(slaganje(rr["tekst"], stari.get(ime, {}).get("tekst", "")), 4)
                for ime, rr in r["reelovi"].items()}
    ukupno = slaganje(" ".join(rr["tekst"] for _, rr in sorted(r["reelovi"].items())),
                      " ".join(rr["tekst"] for _, rr in sorted(stari.items())))
    razlozi = []
    if set(r["reelovi"]) != set(stari):
        razlozi.append(f"drugi reelovi: {sorted(r['reelovi'])} ≠ {sorted(stari)}")
    if not ocj["prolazi"]:
        razlozi.append(f"prag M21.2 nije prošao (oba krivo → točno {100 * ocj['oba_krivo']['udio']:.1f} %)")
    if ukupno < slaganje_min:
        razlozi.append(f"tekst se s M21.2b slaže {100 * ukupno:.1f} % < {100 * slaganje_min:.0f} %")
    wer_stari = ta.ocijeni(skup, usporedi)["wer"]["treći"]
    if ocj["wer"]["treći"] > wer_stari + WER_VISE:
        razlozi.append(f"WER {100 * ocj['wer']['treći']:.1f} % > M21.2b {100 * wer_stari:.1f} % + "
                       f"{100 * WER_VISE:.0f}")
    proc = procesor if procesor is not None else procesor_posla()
    rez = {"prolazi": not razlozi, "razlozi": razlozi, "izdanje": izdanje, "slaganje": round(ukupno, 4),
           "slaganje_min": slaganje_min, "po_reelu": po_reelu, **proc,
           "tekstovi": {ime: rr["tekst"] for ime, rr in r["reelovi"].items()},
           "oba_krivo": ocj["oba_krivo"], "wer": ocj["wer"], "s_po_minuti": r["s_po_minuti"],
           "ucitavanje_s": r["ucitavanje_s"], "minuta_zvuka": r["minuta_zvuka"],
           "m21_2b": {"oba_krivo": ta.ocijeni(skup, usporedi)["oba_krivo"], "wer": wer_stari,
                      "s_po_minuti": usporedi.get("s_po_minuti")},
           "mjerenje": r}
    return rez["prolazi"], rez


def _vnni(v):
    return {True: "da", False: "**ne**"}.get(v, "?")


def tablica(rez):
    o, s = rez["oba_krivo"], rez["m21_2b"]["oba_krivo"]
    red = [f"## Canary {rez.get('izdanje') or canary.IZDANJE}: provjera kroz canary.py (skup m21_1b3, zvuk `mijes`)",
           "", f"Procesor: {rez.get('procesor') or '?'} (VNNI {_vnni(rez.get('vnni'))})", "",
           "| | izdanje (ovaj posao) | M21.2b (run 50224618271) |", "|---|---|---|",
           f"| oba motora krivo → Canary točno | {o['treci_tocno']} / {o['rijeci']} ({100 * o['udio']:.0f} %) | "
           f"{s['treci_tocno']} / {s['rijeci']} ({100 * s['udio']:.0f} %) |",
           f"| WER Canary / whisper / Parakeet | {100 * rez['wer']['treći']:.1f} / {100 * rez['wer']['whisper']:.1f}"
           f" / {100 * rez['wer']['Parakeet']:.1f} % | |",
           f"| s po minuti zvuka | {rez['s_po_minuti']} (učitavanje {rez['ucitavanje_s']} s) | "
           f"{rez['m21_2b']['s_po_minuti']} |",
           f"| tekst isti kao M21.2b (po riječima) | **{100 * rez['slaganje']:.1f} %** "
           f"(reelovi {', '.join(f'{100 * v:.1f}' for v in rez['po_reelu'].values())}) | 100 % |", "",
           "**prolazi**" if rez["prolazi"] else "**ne prolazi**: " + "; ".join(rez["razlozi"])]
    return "\n".join(red)


def sazetak(provjere, slaganje_min=SLAGANJE, oba_razreda=True):
    """M21.2c1c: [(ime posla, rezultat provjeri)] s različitih runnera → (markdown, [greške], podaci).
    Svaki posao prolazi (prag M21.2, WER); barem jedan s VNNI-jem i jedan bez (zbog toga postoji v2); tekst svakog
    posla po riječima isti kao prvi posao s VNNI-jem: ≥ `slaganje_min` u istom razredu procesora (VNNI, AVX-512),
    ≥ `SLAGANJE_DRUGI_RAZRED` u drugom (druge jezgre, pokoja druga riječ — kvalitetu ionako mjeri svaki posao).
    `oba_razreda=False` (PR, M21.2c1c2): razred procesora koji GitHub nije dao samo se napiše — objava s main ga i
    dalje traži, a PR koji dira canary.py ne smije pasti zbog izbora runnera (PR #288, run 50305447035: 5 / 5 VNNI)."""
    greske, napomene = [], []
    if not provjere:
        return "nema provjera", ["nema nijedne provjere"], {}
    s_vnni = [p for p in provjere if p[1].get("vnni") is True]
    bez = [p for p in provjere if p[1].get("vnni") is False]
    ref = s_vnni[0] if s_vnni else provjere[0]

    def spoji(r):
        return " ".join(t for _, t in sorted(r.get("tekstovi", {}).items()))
    red = ["## Canary: provjera izdanja na više procesora (skup m21_1b3, zvuk `mijes`)", "",
           "| posao | procesor | VNNI | oba krivo → točno | WER | s po minuti zvuka | tekst isti kao "
           f"{ref[0]} | prolazi |", "|---|---|---|---|---|---|---|---|"]
    podaci = {"poslovi": [], "ref": ref[0]}
    def razred(r):
        return (r.get("vnni"), r.get("avx512"))
    for ime, r in provjere:
        sl = slaganje(spoji(r), spoji(ref[1]))
        granica = slaganje_min if razred(r) == razred(ref[1]) else min(slaganje_min, SLAGANJE_DRUGI_RAZRED)
        o = r["oba_krivo"]
        ok = bool(r.get("prolazi"))
        if not ok:
            greske.append(f"{ime}: ne prolazi ({'; '.join(r.get('razlozi') or [])})")
        if sl < granica:
            greske.append(f"{ime} ({r.get('procesor')}, VNNI {_vnni(r.get('vnni'))}): tekst {100 * sl:.1f} % "
                          f"isti kao {ref[0]} < {100 * granica:.0f} %")
        red.append(f"| {ime} | {r.get('procesor') or '?'} | {_vnni(r.get('vnni'))} | {o['treci_tocno']} / "
                   f"{o['rijeci']} ({100 * o['udio']:.0f} %) | {100 * r['wer']['treći']:.1f} % | "
                   f"{r['s_po_minuti']} | {100 * sl:.1f} % (≥ {100 * granica:.0f}) | {'✅' if ok else '❌'} |")
        podaci["poslovi"].append({"ime": ime, "procesor": r.get("procesor"), "vnni": r.get("vnni"),
                                  "oba_krivo": o, "wer": r["wer"]["treći"], "s_po_minuti": r["s_po_minuti"],
                                  "slaganje": round(sl, 4), "granica": granica, "prolazi": ok})
    if not s_vnni:
        (greske if oba_razreda else napomene).append(
            "nijedan posao nije dobio procesor s VNNI-jem — ponovi pokretanje")
    if not bez:
        (greske if oba_razreda else napomene).append(
            "nijedan posao nije dobio procesor BEZ VNNI-ja (npr. AMD EPYC 7763) — ponovi pokretanje; "
            "baš zbog njega postoji ovo izdanje")
    m = provjere[0][1].get("m21_2b") or {}
    red += ["", f"M21.2b (v1, int8, run 50224618271): oba krivo → točno {m.get('oba_krivo', {}).get('treci_tocno')}"
            f" / {m.get('oba_krivo', {}).get('rijeci')}, WER {100 * (m.get('wer') or 0):.1f} %, "
            f"{m.get('s_po_minuti')} s po minuti zvuka.", "",
            "**prolazi**" if not greske else "**ne prolazi**: " + "; ".join(greske)]
    if napomene:
        red += ["", "**Napomena (PR, ne objavljuje se):** " + "; ".join(napomene)]
    podaci.update(prolazi=not greske, greske=greske, napomene=napomene, s_vnni=len(s_vnni), bez_vnni=len(bez))
    return "\n".join(red), greske, podaci


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def datoteke(izlaz, provjera, repo="fertelmesh/shofe-montaza", izdanje=canary.IZDANJE, sazetak_=None):
    """SHA256SUMS (datoteke modela, abecedno) i README.md u `izlaz` → {ime: sha}. `sazetak_`: podaci
    `sazetak` (provjera na više procesora) za README."""
    izlaz = Path(izlaz)
    imena = sorted(p.name for p in izlaz.iterdir() if p.is_file() and p.name not in NIJE_MODEL)
    sume = {ime: _sha256(izlaz / ime) for ime in imena}
    tekst = "".join(f"{sha}  {ime}\n" for ime, sha in sume.items())
    canary.citaj_popis(tekst)                       # iste provjere kao proizvod (sve nužne datoteke, imena)
    (izlaz / canary.POPIS).write_text(tekst, encoding="utf-8")
    info = json.loads((izlaz / "kvantizacija.json").read_text(encoding="utf-8"))
    vel = sum((izlaz / i).stat().st_size for i in imena)
    o = provjera["oba_krivo"]
    tezine = info.get("tezine") or "s8"
    kvant = {"s8": "int8 po kanalu", "s7": "int8 po kanalu u 7 bita (`reduce_range=True`, težine −64…64: bez "
             "zasićenja int16 na procesorima bez VNNI-ja)", "u8": "uint8 po kanalu (U8U8)"}.get(tezine, tezine)
    procesori = ""
    if sazetak_:
        cpu = sorted({f"{p['procesor']} (VNNI {'da' if p['vnni'] else 'ne'})" for p in sazetak_["poslovi"]})
        procesori = (f" Ista provjera na {len(sazetak_['poslovi'])} runnera ({', '.join(cpu)}): tekst svakog barem "
                     f"{100 * min(p['slaganje'] for p in sazetak_['poslovi']):.1f} % isti.")
    readme = f"""# Canary-1B-v2 int8 po kanalu za Shofe ({izdanje})

Treći slušatelj za titl iz auta (Shofe M21.2). [{canary.MODEL_HF}](https://huggingface.co/{canary.MODEL_HF})
(NVIDIA), ONNX izvoz [{canary.IZVOZ_HF}](https://huggingface.co/{canary.IZVOZ_HF}) (revizija
`{info.get('revizija')}`), koder i dekoder dinamički kvantizirani: {kvant} (MatMul težine, onnxruntime
`quantize_dynamic(per_channel=True)`). {vel / 1e6:.0f} MB. Učitava ga onnx-asr kao `{canary.ONNX_ASR_IME}`,
kvantizacija `{canary.KVANT}`.

Provjera kroz proizvodni kod (`canary.py`) prije objave, buka auta 10 dB (FLEURS hr + DEMAND TCAR), zadržani
odsječci skupa m21_1b3, zvuk kao whisper u Shofeu 0.99.63+ (DPDFNet2 + 50 % izvornog): od riječi koje ni whisper
ni Parakeet ne čuju točno Canary točno {o['treci_tocno']} / {o['rijeci']} ({100 * o['udio']:.0f} %), WER
{100 * provjera['wer']['treći']:.1f} %, tekst {100 * provjera['slaganje']:.1f} % isti kao mjerenje M21.2b.{procesori}

Datoteke i kontrolne sume: `SHA256SUMS`.

Licenca: **CC BY 4.0** (LICENSE), kao izvorni model — © NVIDIA, {canary.MODEL_HF}. Izmjena: ONNX izvoz
({canary.IZVOZ_HF}) i kvantizacija u int8 (Shofe, https://github.com/{repo},
`.github/workflows/canary_izdanje.yml`). Bez jamstva.
"""
    (izlaz / "README.md").write_text(readme, encoding="utf-8")
    return sume


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("kvantiziraj")
    k.add_argument("izlaz")
    k.add_argument("--mapa", default="slusatelji_modeli")
    k.add_argument("--tezine", default=TEZINE, choices=("s8", "s7", "u8"))
    p = sub.add_parser("provjeri")
    p.add_argument("izlaz")
    p.add_argument("skup")
    p.add_argument("korijen")
    p.add_argument("--usporedi", required=True)
    p.add_argument("--niti", type=int, default=4)
    p.add_argument("--izdanje", default=canary.IZDANJE)
    p.add_argument("--slaganje-m21-2b", type=float, default=SLAGANJE)
    p.add_argument("--json")
    p.add_argument("--md")
    d = sub.add_parser("datoteke")
    d.add_argument("izlaz")
    d.add_argument("--provjera", required=True)
    d.add_argument("--izdanje", default=canary.IZDANJE)
    d.add_argument("--sazetak")
    s = sub.add_parser("sazetak")
    s.add_argument("provjere", nargs="+")
    s.add_argument("--md")
    s.add_argument("--json")
    s.add_argument("--pr", action="store_true",
                   help="PR (bez objave): razred procesora koji nije dobiven samo se napiše, nije greška")
    a = ap.parse_args(argv)
    if a.cmd == "kvantiziraj":
        print(json.dumps(kvantiziraj(a.izlaz, a.mapa, tezine=a.tezine), indent=1))
        return 0
    if a.cmd == "sazetak":
        provjere = [(Path(p).parent.name if Path(p).parent.name not in ("", ".") else Path(p).stem,
                     json.loads(Path(p).read_text(encoding="utf-8"))) for p in sorted(a.provjere)]
        md, greske, podaci = sazetak(provjere, oba_razreda=not a.pr)
        print(md, flush=True)
        for izl, sadrzaj in ((a.md, md + "\n"), (a.json, json.dumps(podaci, ensure_ascii=False, indent=1))):
            if izl:
                Path(izl).parent.mkdir(parents=True, exist_ok=True)
                Path(izl).write_text(sadrzaj, encoding="utf-8")
        return 1 if greske else 0
    if a.cmd == "provjeri":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        stari = json.loads(Path(a.usporedi).read_text(encoding="utf-8"))
        ok, rez = provjeri(a.izlaz, skup, a.korijen, stari, a.niti, izdanje=a.izdanje,
                           slaganje_min=a.slaganje_m21_2b)
        md = tablica(rez)
        print(md, flush=True)
        for izl in (a.json, a.md):
            if izl:
                Path(izl).parent.mkdir(parents=True, exist_ok=True)
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
        if a.md:
            Path(a.md).write_text(md + "\n", encoding="utf-8")
        return 0 if ok else 1
    saz = json.loads(Path(a.sazetak).read_text(encoding="utf-8")) if a.sazetak else None
    sume = datoteke(a.izlaz, json.loads(Path(a.provjera).read_text(encoding="utf-8")), izdanje=a.izdanje,
                    sazetak_=saz)
    for ime, sha in sume.items():
        print(f"{sha}  {ime}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
