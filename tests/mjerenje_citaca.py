"""M11.1g: whisper na SVIM FLEURS čitanjima rečenica iz mjernog skupa titla — pouzdanija procjena čitača.

M11.1d je svaku preostalu pogrešku titla usporedio s DRUGIM čitačem iste rečenice, ali samo kad je reel slučajno
imao pokušaj iz drugog čitanja (~22 % pogrešaka). FLEURS (hr_hr test) većinu rečenica ima u 2–4 čitanja
različitih ljudi: ovdje whisper (kao proizvod: transcribe.py, whisper turbo, reel) prepiše SVA čitanja svake
zadržane rečenice iz skupa, pa se svaka pogreška može usporediti sa svim čitačima.

Ništa od FLEURS-a se ne sprema u repozitorij; samo što je whisper zapisao (tekst) ide u skup.

  python tests/mjerenje_citaca.py slozi REEL [REEL ...] --izvor fleurs_izvor --izlaz citaci [--skup SKUP]
      REEL = mapa iz make_pokusaji.py (referenca.json; ime u skupu = <roditelj>_<mapa>, npr. reel_reel1).
      Za svaku zadržanu rečenicu sva čitanja iz FLEURS-a (najviše NAJVISE_CITANJA), izjednačena na −26 dBFS,
      sa stankom STANKA s → citaci/<ime>/govor.wav + segmenti.json. Redoslijed „u krug" (prvo čitanje svake
      rečenice, pa drugo …): ista rečenica nikad dvaput zaredom, da whisper ne prepiše prethodni zapis.
      Uz --skup provjeri da su rečenice iste kao u skupu (isti scenarij kao na PR-u #143).
  python tests/mjerenje_citaca.py prepisi DIR [DIR ...]
      transcribe.py (whisper, serijski, kao reel) na svakom citaci/<ime>.
  python tests/mjerenje_citaca.py razvrstaj DIR [DIR ...] --izlaz citanja.json
      riječi po segmentu (sredina riječi) → {ime: [{recenica, datoteka, glavna, tekst}]}
  python tests/mjerenje_citaca.py dopuni SKUP citanja.json --izlaz SKUP2
      skup + polje `sva_citanja` po reelu (ostalo nepromijenjeno; spremljeni ispravci vrijede).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_fleurs_govor as fg  # noqa: E402
import make_pokusaji as mp  # noqa: E402

SR = fg.SR
STANKA = 1.2            # s između čitanja (dulje od kraja rečenice — svaka je zaseban komad)
NAJVISE_CITANJA = 5     # po rečenici (FLEURS hr test ih ima 1–4, rijetko više)
RUB = 0.4               # riječ pripada segmentu ako joj je sredina unutar [s − RUB, e + RUB]


def ime_reela(reel):
    reel = Path(reel)
    return f"{reel.parent.name}_{reel.name}"


def segmenti_reela(ref, po_id, najvise=NAJVISE_CITANJA):
    """referenca.json reela + {id: [redak FLEURS-a]} → [{recenica, id, datoteka, glavna, t}] u redoslijedu
    „u krug" (krug n = n-to čitanje svake rečenice; glavno čitanje — ono u titlu — uvijek u prvom krugu)."""
    zadrzane = [u for u in ref["uzimanja"] if u["uloga"] == "zadrzi"]
    po_rec = []
    for k, u in enumerate(zadrzane):
        sva = [Path(r["datoteka"]).name for r in po_id.get(u["id"], [])]
        if u["datoteka"] not in sva:
            sva.insert(0, u["datoteka"])
        sva = [u["datoteka"]] + [d for d in sva if d != u["datoteka"]]
        po_rec.append([{"recenica": k, "id": u["id"], "datoteka": d, "glavna": d == u["datoteka"], "t": u["t"]}
                       for d in sva[:najvise]])
    out = []
    for n in range(max((len(x) for x in po_rec), default=0)):
        out.extend(x[n] for x in po_rec if len(x) > n)
    return out


def provjeri_skup(ref, skup_reel):
    """Rečenice regeneriranog reela moraju biti iste kao u skupu (inače indeksi rečenica ne vrijede)."""
    nove = [u["t"] for u in ref["uzimanja"] if u["uloga"] == "zadrzi"]
    if nove != skup_reel["recenice"]:
        raise SystemExit(f"rečenice se ne poklapaju sa skupom ({len(nove)} / {len(skup_reel['recenice'])})")


def slozi_zvuk(segmenti, snimke, sjeme=3):
    """→ (zvuk, segmenti sa s/e). Obrezano na govor ±0,1 s i izjednačeno kao make_pokusaji.py."""
    dijelovi, t, out = [np.zeros(int(0.5 * SR), np.float32)], 0.5, []
    for sg in segmenti:
        x = snimke.get(sg["datoteka"])
        if x is None:
            continue
        x = fg.izjednaci(mp.obrezi(x))
        out.append({**sg, "s": round(t, 3), "e": round(t + len(x) / SR, 3)})
        dijelovi += [x, np.zeros(int(STANKA * SR), np.float32)]
        t += len(x) / SR + STANKA
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, fg.SUM, len(zvuk)).astype(np.float32)
    return zvuk, out


def slozi(reelovi, izvor, izlaz, skup=None):
    izvor, izlaz = Path(izvor), Path(izlaz)
    redci = fg.citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    po_id = mp.citanja(redci)
    plan = {}
    for reel in reelovi:
        ref = json.loads((Path(reel) / "referenca.json").read_text(encoding="utf-8"))
        ime = ime_reela(reel)
        if skup is not None:
            if ime not in skup:
                continue
            provjeri_skup(ref, skup[ime])
        plan[ime] = segmenti_reela(ref, po_id)
    snimke = fg.ucitaj_snimke(izvor, {sg["datoteka"] for sg in sum(plan.values(), [])})
    for ime, seg in plan.items():
        zvuk, seg = slozi_zvuk(seg, snimke)
        d = izlaz / ime
        d.mkdir(parents=True, exist_ok=True)
        mp.spremi_wav(d / "govor.wav", zvuk)
        (d / "segmenti.json").write_text(json.dumps(seg, ensure_ascii=False, indent=1), encoding="utf-8")
        n_rec = len({s["recenica"] for s in seg})
        print(f"{ime}: {n_rec} rečenica, {len(seg)} čitanja, {len(zvuk) / SR / 60:.1f} min", flush=True)
    return plan


def prepisi(mape):
    import mjerenje_pokusaja as mpk
    import mjerenje_transkripcije as mt
    for d in mape:
        d = Path(d)
        proj = mt.napravi_projekt(d, d / "projekt")
        print(f"== {d.name}: transcribe.py ==", flush=True)
        # kao reel u pokusaji.yml (whisper turbo); serijski = kao snimka kraća od 5 min, iako je ova dulja
        t0 = time.perf_counter()
        out = mpk._pokreni([str(mpk.SCRIPTS / "transcribe.py"), str(proj), "--device", "cpu", "--motor", "whisper",
                            "--nacin", "serijski"])
        print("\n".join("   " + x for x in out.splitlines()[-4:]), f"\n   {time.perf_counter() - t0:.0f} s", flush=True)


def razvrstaj_reel(segmenti, words, rub=RUB):
    out = []
    for sg in segmenti:
        tekst = " ".join(w["w"].strip() for w in words
                         if sg["s"] - rub <= (w["s"] + w["e"]) / 2 < sg["e"] + rub and w["w"].strip())
        out.append({"recenica": sg["recenica"], "datoteka": sg["datoteka"], "glavna": sg["glavna"], "tekst": tekst})
    return sorted(out, key=lambda x: (x["recenica"], not x["glavna"], x["datoteka"]))


def razvrstaj(mape):
    out = {}
    for d in mape:
        d = Path(d)
        seg = json.loads((d / "segmenti.json").read_text(encoding="utf-8"))
        words = json.loads((d / "projekt" / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        out[d.name] = razvrstaj_reel(seg, words)
    return out


def dopuni(skup, citanja):
    out = {}
    for ime, r in skup.items():
        out[ime] = {**r, "sva_citanja": citanja[ime]} if ime in citanja else r
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("slozi")
    s.add_argument("reel", nargs="+")
    s.add_argument("--izvor", required=True)
    s.add_argument("--izlaz", required=True)
    s.add_argument("--skup")
    p = sub.add_parser("prepisi")
    p.add_argument("dir", nargs="+")
    r = sub.add_parser("razvrstaj")
    r.add_argument("dir", nargs="+")
    r.add_argument("--izlaz", required=True)
    d = sub.add_parser("dopuni")
    d.add_argument("skup")
    d.add_argument("citanja")
    d.add_argument("--izlaz", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "slozi":
        fg.preuzmi(a.izvor)
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8")) if a.skup else None
        slozi(a.reel, a.izvor, a.izlaz, skup)
    elif a.cmd == "prepisi":
        prepisi(a.dir)
    elif a.cmd == "razvrstaj":
        Path(a.izlaz).write_text(json.dumps(razvrstaj(a.dir), ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        skup = json.loads(Path(a.skup).read_text(encoding="utf-8"))
        cit = json.loads(Path(a.citanja).read_text(encoding="utf-8"))
        Path(a.izlaz).write_text(json.dumps(dopuni(skup, cit), ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
