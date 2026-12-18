"""Izdanje Canaryja int8 po kanalu za proizvod (M21.2c1): pomoćne naredbe za `.github/workflows/canary_izdanje.yml`.

  python tests/canary_izdanje.py kvantiziraj IZLAZ [--mapa slusatelji_modeli]
      fp32 izvoz istupakov iz ZAKUCANE revizije (`REVIZIJA`) → IZLAZ s datotekama koje proizvod skida
      (`treci_auto.kvantiziraj_canary`, koder + dekoder, isto kao M21.2b)
  python tests/canary_izdanje.py provjeri IZLAZ SKUP KORIJEN --usporedi M21_2B.json [--json p.json] [--md p.md]
      proizvodni kod (`canary.ucitaj(IZLAZ)`) na zadržanim odsječcima skupa m21_1b3, zvuk `mijes`; mora proći
      prag M21.2 (oba krivo → točno ≥ 30 %, šum ≤ Parakeetovog) i slagati se s tekstom M21.2b (run 50224618271)
      po riječima ≥ `SLAGANJE` — inače izlaz 1 i ništa se ne objavi
  python tests/canary_izdanje.py datoteke IZLAZ --provjera p.json [--licenca LICENSE]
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
SLAGANJE = 0.97          # isti model i kvantizacija: razlika je samo drugi procesor (int8 jezgre s / bez VNNI-ja)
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


def kvantiziraj(izlaz, mapa="slusatelji_modeli", ispis=print, skini=skini_fp32):
    import treci_auto as ta
    fp32, rev = skini(mapa)
    info = {"revizija": rev, "dijelovi": ta.kvantiziraj_canary(fp32, izlaz, ta.CANARY_DIJELOVI, ispis=ispis)}
    (Path(izlaz) / "kvantizacija.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def provjeri(izlaz, skup, korijen, usporedi, niti=4, ispis=print, prepoznaj=None):
    """→ (prolazi, rezultat). `prepoznaj` samo za test (inače `canary.ucitaj(izlaz)` — proizvodni kod)."""
    import treci_auto as ta
    prepoznaj = prepoznaj or canary.ucitaj(izlaz, niti)
    r = ta.mjeri(skup, korijen, "canary-int8pc", prepoznaj=prepoznaj, ispis=ispis, zvuk="mijes")
    r["opis"] = f"Canary-1B-v2 int8 po kanalu — izdanje {canary.IZDANJE} (canary.py)"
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
    if ukupno < SLAGANJE:
        razlozi.append(f"tekst se s M21.2b slaže {100 * ukupno:.1f} % < {100 * SLAGANJE:.0f} %")
    rez = {"prolazi": not razlozi, "razlozi": razlozi, "slaganje": round(ukupno, 4), "po_reelu": po_reelu,
           "oba_krivo": ocj["oba_krivo"], "wer": ocj["wer"], "s_po_minuti": r["s_po_minuti"],
           "ucitavanje_s": r["ucitavanje_s"], "minuta_zvuka": r["minuta_zvuka"],
           "m21_2b": {"oba_krivo": ta.ocijeni(skup, usporedi)["oba_krivo"],
                      "s_po_minuti": usporedi.get("s_po_minuti")},
           "mjerenje": r}
    return rez["prolazi"], rez


def tablica(rez):
    o, s = rez["oba_krivo"], rez["m21_2b"]["oba_krivo"]
    red = [f"## Canary {canary.IZDANJE}: provjera kroz canary.py (skup m21_1b3, zvuk `mijes`)", "",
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


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def datoteke(izlaz, provjera, repo="fertelmesh/shofe-montaza"):
    """SHA256SUMS (datoteke modela, abecedno) i README.md u `izlaz` → {ime: sha}."""
    izlaz = Path(izlaz)
    imena = sorted(p.name for p in izlaz.iterdir() if p.is_file() and p.name not in NIJE_MODEL)
    sume = {ime: _sha256(izlaz / ime) for ime in imena}
    tekst = "".join(f"{sha}  {ime}\n" for ime, sha in sume.items())
    canary.citaj_popis(tekst)                       # iste provjere kao proizvod (sve nužne datoteke, imena)
    (izlaz / canary.POPIS).write_text(tekst, encoding="utf-8")
    info = json.loads((izlaz / "kvantizacija.json").read_text(encoding="utf-8"))
    vel = sum((izlaz / i).stat().st_size for i in imena)
    o = provjera["oba_krivo"]
    readme = f"""# Canary-1B-v2 int8 po kanalu za Shofe ({canary.IZDANJE})

Treći slušatelj za titl iz auta (Shofe M21.2). [{canary.MODEL_HF}](https://huggingface.co/{canary.MODEL_HF})
(NVIDIA), ONNX izvoz [{canary.IZVOZ_HF}](https://huggingface.co/{canary.IZVOZ_HF}) (revizija
`{info.get('revizija')}`), koder i dekoder dinamički kvantizirani u int8 po kanalu (MatMul težine, onnxruntime
`quantize_dynamic(per_channel=True)`). {vel / 1e6:.0f} MB. Učitava ga onnx-asr kao `{canary.ONNX_ASR_IME}`,
kvantizacija `{canary.KVANT}`.

Provjera kroz proizvodni kod (`canary.py`) prije objave, buka auta 10 dB (FLEURS hr + DEMAND TCAR), zadržani
odsječci skupa m21_1b3, zvuk kao whisper u Shofeu 0.99.63+ (DPDFNet2 + 50 % izvornog): od riječi koje ni whisper
ni Parakeet ne čuju točno Canary točno {o['treci_tocno']} / {o['rijeci']} ({100 * o['udio']:.0f} %), WER
{100 * provjera['wer']['treći']:.1f} %, tekst {100 * provjera['slaganje']:.1f} % isti kao mjerenje M21.2b.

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
    p = sub.add_parser("provjeri")
    p.add_argument("izlaz")
    p.add_argument("skup")
    p.add_argument("korijen")
    p.add_argument("--usporedi", required=True)
    p.add_argument("--niti", type=int, default=4)
    p.add_argument("--json")
    p.add_argument("--md")
    d = sub.add_parser("datoteke")
    d.add_argument("izlaz")
    d.add_argument("--provjera", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "kvantiziraj":
        print(json.dumps(kvantiziraj(a.izlaz, a.mapa), indent=1))
        return 0
    if a.cmd == "provjeri":
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        stari = json.loads(Path(a.usporedi).read_text(encoding="utf-8"))
        ok, rez = provjeri(a.izlaz, skup, a.korijen, stari, a.niti)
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
    sume = datoteke(a.izlaz, json.loads(Path(a.provjera).read_text(encoding="utf-8")))
    for ime, sha in sume.items():
        print(f"{sha}  {ime}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
