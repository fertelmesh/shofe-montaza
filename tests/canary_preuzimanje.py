"""M21.2c1b: sažetak CI posla `canary_preuzimanje.yml` — pravo skidanje objavljenog izdanja (`canary.IZDANJE`, od 0.99.69 `canary-int8pc-v2`)
(`doctor.py --preuzmi canary`, kontrolna suma popisa upisana u canary.py) i `canary.py --mjeri` na reelu iz auta
(FLEURS hr + DEMAND TCAR 10 dB, 3 min), na Linuxu i Windowsu — ono što Marko radi na laptopu, na čistom stroju.

Ulaz: po jedna mapa po poslu s `mjerenje.json` (iz `canary.py --mjeri`) i `skidanje.json` ({"sekundi", "mb",
"drugi_s"}); referenca reela (`referenca.json` iz make_pokusaji / make_buka_auta). Izlaz: tablica po poslu i po
procesoru + provjere:
  - tekst pokrije barem `pokrivenost` riječi zadržanih rečenica reela (pokvaren model / krivo izdanje napiše
    prazno ili smeće — int8 po tenzoru u buci daje WER 101 %, M21.1a); lažni početci u zvuku samo dodaju riječi,
    zato pokrivenost (difflib po riječima), ne WER,
  - svi poslovi se slažu po riječima ≥ `slaganje` (isti model; razlika je samo procesor),
  - skinuto ~1,37 GB i drugi poziv bez skidanja (to provjerava već `skini`).
Slaganje po razredu procesora (M21.2c1c2, kao `canary_izdanje.sazetak`): isti (VNNI, AVX-512) ≥ `slaganje` (97 %),
drugi razred ≥ `SLAGANJE_DRUGI_RAZRED` (93 %) — AVX2 i AVX-512 / VNNI imaju druge int8 i fp32 jezgre pa pohlepno
dekodiranje promijeni pokoju riječ (izdanje v2, run 50276718757: EPYC 7763 ↔ VNNI 96,2 %); pokvaren izlaz je ~0 %.
Izdanje v1 (do 0.99.68) na procesoru bez VNNI-ja pisalo je „tone, tone, …” (PR #285) → v2 (težine u 7 bita) i
pokrivenost se sad provjerava na SVAKOM poslu; ako nijedan posao nije dobio procesor bez VNNI-ja, sažetak to napiše
(nije greška — GitHub bira runnere; ponovi pokretanje za dokaz).

  python tests/canary_preuzimanje.py skini MAPA        doctor.py --preuzmi canary (→ MAPA/skidanje.json),
                                                     pa još jednom: drugi put ne smije skidati
  python tests/canary_preuzimanje.py sazetak MAPA [MAPA …] --referenca referenca.json [--pokrivenost 0.75]
                                                     [--slaganje 0.97] [--md sazetak.md]
"""
from __future__ import annotations

import argparse
import difflib
import itertools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

KORIJEN = Path(__file__).resolve().parents[1]
SCRIPTS = KORIJEN / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

from canary_izdanje import SLAGANJE_DRUGI_RAZRED, _rijeci, slaganje  # noqa: E402

POKRIVENOST = 0.75   # M21.2b na zadržanim odsječcima `mijes`: WER 12,6 % → ~0,9; prazno / smeće ≈ 0
SLAGANJE = 0.97      # isti razred procesora, kao provjera izdanja (canary_izdanje.SLAGANJE)
MB_MIN, MB_MAX = 1300, 1450   # izdanje 1373 MB


def referenca_tekst(put):
    """Zadržane rečenice reela (`recenice[].t`) jednim tekstom."""
    ref = json.loads(Path(put).read_text(encoding="utf-8"))
    return " ".join(r["t"] for r in ref.get("recenice", []))


def pokrivenost(ref, hyp):
    """Udio riječi reference koje se nađu u tekstu istim redom (difflib po riječima) — umetnute riječi (lažni
    početci, ponovljeni pokušaji) ne smetaju."""
    r, h = _rijeci(ref), _rijeci(hyp)
    if not r:
        return 1.0
    sm = difflib.SequenceMatcher(None, r, h, autojunk=False)
    return sum(b.size for b in sm.get_matching_blocks()) / len(r)


def ucitaj(mapa):
    mapa = Path(mapa)
    m = json.loads((mapa / "mjerenje.json").read_text(encoding="utf-8"))
    sk = mapa / "skidanje.json"
    m["skidanje"] = json.loads(sk.read_text(encoding="utf-8")) if sk.is_file() else {}
    m["ime"] = mapa.name.removeprefix("mjerenje-")
    return m


def _br(x, f="{:.1f}"):
    return "?" if x is None else f.format(x).replace(".", ",")


def _vnni(v):
    return "da" if v is True else ("ne" if v is False else "?")


def po_procesoru(mjerenja):
    """[(procesor, vnni, sustavi, poslova, prosjek s / min, najveći vrh RAM-a MB)]"""
    grupe = {}
    for m in mjerenja:
        grupe.setdefault((m.get("procesor") or "?", m.get("vnni")), []).append(m)
    out = []
    for (cpu, vnni), L in grupe.items():
        s = [m["s_po_minuti"] for m in L if m.get("s_po_minuti") is not None]
        ram = [m["vrh_ram_mb"] for m in L if m.get("vrh_ram_mb") is not None]
        out.append((cpu, vnni, sorted({str(m.get("sustav")) for m in L}), len(L), sum(s) / len(s) if s else None,
                    max(ram) if ram else None))
    return sorted(out, key=lambda r: (r[4] is None, r[4] or 0))


def razred(m):
    """Razred procesora za slaganje teksta: (VNNI, AVX-512) — isti razred = iste int8 jezgre onnxruntimea."""
    return (m.get("vnni"), m.get("avx512"))


def _razred_txt(r):
    return f"VNNI {_vnni(r[0])}, AVX-512 {_vnni(r[1])}"


def sazetak(mjerenja, ref, pokr_min=POKRIVENOST, slaganje_min=SLAGANJE):
    """→ (markdown, [greške]). Pokrivenost reference na svakom poslu; slaganje svaka dva posla ≥ `slaganje_min` u
    istom razredu procesora, ≥ `SLAGANJE_DRUGI_RAZRED` u drugom."""
    red = ["| posao | procesor | VNNI | jezgri / niti | skidanje | drugi poziv | učitavanje | s po minuti zvuka | "
           "vrh RAM-a | pokrivenost reference |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    greske = []
    if not mjerenja:
        greske.append("nema nijednog mjerenja")
    for m in mjerenja:
        sk = m.get("skidanje") or {}
        mb_s = (sk["mb"] / sk["sekundi"]) if sk.get("sekundi") and sk.get("mb") else None
        skid = (f"{_br(sk.get('sekundi'), '{:.0f}')} s, {_br(sk.get('mb'), '{:.0f}')} MB "
                f"({_br(mb_s, '{:.0f}')} MB/s)" if sk.get("sekundi") is not None else "?")
        ram = None if m.get("vrh_ram_mb") is None else m["vrh_ram_mb"] / 1024
        m["_pokr"] = pokrivenost(ref, m.get("tekst", ""))
        red.append(f"| {m['ime']} ({m.get('sustav')}) | {m.get('procesor') or '?'} | {_vnni(m.get('vnni'))} | "
                   f"{m.get('jezgri')} / {m.get('niti')} | {skid} | {_br(sk.get('drugi_s'))} s | "
                   f"{_br(m.get('ucitavanje_s'))} s | {_br(m.get('s_po_minuti'))} s | {_br(ram)} GB | "
                   f"{_br(100 * m['_pokr'], '{:.0f}')} % ({_br(m.get('minuta_zvuka'), '{:.2f}')} min) |")
        if m["_pokr"] < pokr_min:
            greske.append(f"{m['ime']}: pokrivenost reference {m['_pokr']:.2f} < {pokr_min}")
        if sk.get("mb") is not None and not MB_MIN <= sk["mb"] <= MB_MAX:
            greske.append(f"{m['ime']}: skinuto {sk['mb']} MB (očekivano {MB_MIN}–{MB_MAX})")
        if not sk:
            greske.append(f"{m['ime']}: nema skidanje.json")
    red += ["", "| procesor | VNNI | sustav | poslova | s po minuti (prosjek) | vrh RAM-a (najveći) |",
            "|---|---|---|---|---|---|"]
    for cpu, vnni, sustavi, n, s, ram in po_procesoru(mjerenja):
        red.append(f"| {cpu} | {_vnni(vnni)} | {', '.join(sustavi)} | {n} | {_br(s)} s | "
                   f"{_br(None if ram is None else ram / 1024)} GB |")
    bez = [m for m in mjerenja if m.get("vnni") is False]
    if mjerenja:
        red += ["", f"Poslova bez VNNI-ja: {len(bez)}" + (
            f" ({', '.join(sorted({str(m.get('procesor') or '?') for m in bez}))}) — izdanje v1 tu je pisalo "
            "„tone, tone, …”" if bez else " — GitHub nije dao procesor bez VNNI-ja (npr. AMD EPYC 7763); za dokaz "
            "da izdanje radi i bez njega ponovi pokretanje")]
    parovi = []
    for a, b in itertools.combinations(mjerenja, 2):
        sl = slaganje(a.get("tekst", ""), b.get("tekst", ""))
        isti = razred(a) == razred(b)
        granica = slaganje_min if isti else min(slaganje_min, SLAGANJE_DRUGI_RAZRED)
        parovi.append((sl, a["ime"], b["ime"]))
        if sl < granica:
            kako = ("isti razred procesora" if isti else
                    f"drugi razred procesora: {_razred_txt(razred(a))} / {_razred_txt(razred(b))}")
            greske.append(f"{a['ime']} ↔ {b['ime']}: slaganje teksta {sl:.3f} < {granica} ({kako})")
    if parovi:
        sl, a, b = min(parovi)
        red += ["", f"Slaganje teksta među poslovima ({len(parovi)} parova): najmanje {_br(100 * sl)} % ({a} ↔ {b})"]
    if greske:
        red += ["", "**Greške:**"] + [f"- {g}" for g in greske]
    return "\n".join(red) + "\n", greske


def _doctor(*arg):
    env = dict(os.environ, PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py"), *arg], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    print(r.stdout + r.stderr, flush=True)
    return r


def velicina_mape_mb(mapa):
    import canary
    popis = canary.citaj_popis((Path(mapa) / canary.POPIS).read_text(encoding="utf-8"))
    return sum((Path(mapa) / ime).stat().st_size for ime in popis) / 1e6


def skini(mapa, doctor=_doctor):
    """Pravo skidanje kroz proizvod (kao Marko): `doctor.py --preuzmi canary`, vrijeme i veličina; drugi poziv
    mora odmah reći [OK] bez skidanja. → 0 / 1."""
    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    r = doctor("--preuzmi", "canary")
    sek = time.perf_counter() - t0
    if r.returncode or "[OK] canary" not in r.stdout:
        print("skidanje nije uspjelo")
        return 1
    model = Path(r.stdout.strip().splitlines()[-1].strip())
    try:
        mb = velicina_mape_mb(model)
    except Exception as e:  # noqa: BLE001
        print(f"preuzeta mapa {model} nije potpuna: {e}")
        return 1
    t0 = time.perf_counter()
    r2 = doctor("--preuzmi", "canary")
    drugi = time.perf_counter() - t0
    (mapa / "skidanje.json").write_text(json.dumps({"sekundi": round(sek, 1), "mb": round(mb),
                                                    "drugi_s": round(drugi, 1)}), encoding="utf-8")
    if r2.returncode or "Skidam" in r2.stdout or "[OK] canary" not in r2.stdout or drugi > 60:
        print("drugi poziv je ponovo skidao ili pukao")
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="naredba", required=True)
    s1 = sp.add_parser("skini")
    s1.add_argument("mapa")
    s2 = sp.add_parser("sazetak")
    s2.add_argument("mape", nargs="*")
    s2.add_argument("--referenca", required=True)
    s2.add_argument("--pokrivenost", type=float, default=POKRIVENOST)
    s2.add_argument("--slaganje", type=float, default=SLAGANJE)
    s2.add_argument("--md")
    a = ap.parse_args(argv)
    if a.naredba == "skini":
        return skini(a.mapa)
    mjerenja = [ucitaj(m) for m in a.mape if (Path(m) / "mjerenje.json").is_file()]
    md, greske = sazetak(mjerenja, referenca_tekst(a.referenca), a.pokrivenost, a.slaganje)
    nema = [Path(m).name for m in a.mape if not (Path(m) / "mjerenje.json").is_file()]
    if nema:
        greske += [f"{ime}: nema mjerenje.json" for ime in nema]
        md += "\n" + "\n".join(f"- {ime}: nema mjerenje.json" for ime in nema) + "\n"
    print(md)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    return 1 if greske else 0


if __name__ == "__main__":
    sys.exit(main())
