"""M24.4b (plan M25): mjerenja na kojima stoji izbor M25 — iz paketa M24, bez Claudea i bez mreže.

1. Što ostaje u titlu isječka iz epizode nakon Claudea (M24.3, četiri Opus agenta). Svaka riječ reference koja
   nakon Claudea nije u titlu razvrstana je prema tome je li je čuo whisper (M24.1, isti raspon ±1 s) i / ili
   Parakeet (transkript epizode): `W` = whisper točno, Parakeet ne (poluga oznake — ostalo neuzeto), `oba` = oba
   motora točno (Claude je pokvario ili titl nije uzeo), `nijedan` = nijedan motor nije čuo. Na doslovnoj FLEURS
   referenci od ~19–30 krivih na 10 isječaka whisperovih je samo 4–8 (< 1 po isječku): ostatak nije čuo nijedan
   motor → u titlu isječka nema više poluge bez pravog zvuka (isti zaključak kao reel M21.2c2a).
2. Python na Markovu laptopu: install.ps1 / doctor.py prihvate bilo koji Python ≥ 3.9, CI testira samo 3.12, a
   python.org od listopada 2026. nudi 3.15, za koji onnxruntime (faster-whisper, onnx-asr) nema kotača (pip
   provjera 2026-12-20, zapisano u ODLUKE.md) → M25.
"""
import collections
import difflib
import json
import sys
from pathlib import Path

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))
sys.path.insert(0, str(R.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import titl_isjecaka as ti  # noqa: E402

FT = R / "fixtures" / "titl_m24_3"
FW = R / "fixtures" / "slusatelj_m24_1"


def _tocni(referenca, words):
    """Položaji tokena reference (jednakovrijedno) koje motor ima u istom poretku."""
    r = mi.jednakovrijedno(referenca)
    h = mi.jednakovrijedno(" ".join(w["w"] for w in words))
    ok = set()
    for op, a1, a2, _b1, _b2 in difflib.SequenceMatcher(None, r, h, autojunk=False).get_opcodes():
        if op == "equal":
            ok.update(range(a1, a2))
    return ok


def ostatak(ime):
    """{naziv: Counter(W, P, oba, nijedan, umetnuto)} za `prije` i svakog agenta M24.3 + primjeri W."""
    skup = json.loads((FT / f"skup_{ime}_buka.json").read_text(encoding="utf-8"))
    wh = json.loads((FW / f"{ime}_buka10_whisper.json").read_text(encoding="utf-8"))
    agenti = {f.stem[len("ispravci_"):]: json.loads(f.read_text(encoding="utf-8"))
              for f in sorted(FT.glob(f"ispravci_{ime}_*.json"))}
    out = {n: collections.Counter() for n in ["prije", *agenti]}
    primjeri = collections.defaultdict(list)
    for k, c in skup["isjecci"].items():
        ref = c["referenca"]
        W = _tocni(ref, (wh.get(k) or {}).get("words") or [])
        P = _tocni(ref, c["words"])
        for n in out:
            isp = None if n == "prije" else agenti[n].get(k)
            for a1, a2, r, h in ti.bloki(ref, ti.titl(c, isp, skup.get("postavke"))):
                if a1 == a2:
                    out[n]["umetnuto"] += len(h.split())
                    continue
                for i in range(a1, a2):
                    cl = ("W" if i in W and i not in P else "P" if i in P and i not in W
                          else "oba" if i in P else "nijedan")
                    out[n][cl] += 1
                    if cl == "W" and n != "prije":
                        primjeri[n].append((k, r, h))
    return out, primjeri


def test_fleurs_ostatak_nije_cuo_nijedan_motor():
    out, primjeri = ostatak("fleurs")
    agenti = [n for n in out if n != "prije"]
    assert len(agenti) == 4
    # prije Claudea trećina krivih je bila samo kod whispera točna
    assert out["prije"]["W"] == 36 and out["prije"]["nijedan"] == 69 and out["prije"]["oba"] == 0
    for n in agenti:
        c = out[n]
        # whisperovih točnih ostalo < 1 po isječku (10 isječaka)
        assert c["W"] <= 8
        # najveći dio ostatka nije čuo nijedan motor
        assert c["nijedan"] >= 12 and c["nijedan"] > c["W"] + c["oba"] - 1
        assert c["P"] == 0
    assert [out[n]["W"] for n in agenti] == [6, 5, 4, 8]
    assert [out[n]["nijedan"] for n in agenti] == [15, 12, 12, 14]
    # whisperovi primjeri: padež / naziv, gdje obje forme imaju smisla
    sve = {r for v in primjeri.values() for _k, r, _h in v}
    assert "kontrole" in sve


def test_sabor_ostatak():
    out, _ = ostatak("sabor")
    agenti = [n for n in out if n != "prije"]
    assert out["prije"]["W"] == 33
    for n in agenti:
        # zapisnik nije doslovan: „nijedan” je većinom zapisnik, a W ~1,3–2 po isječku (8 isječaka)
        assert 10 <= out[n]["W"] <= 16
        assert out[n]["nijedan"] >= 27


def test_python_bez_gornje_granice():
    """Stanje na kojem stoji M25: nitko ne provjerava gornju granicu Pythona, CI zna samo 3.12."""
    doctor = (R.parent / "shofe-montaza" / "scripts" / "doctor.py").read_text(encoding="utf-8")
    test_yml = (R.parent / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "sys.version_info >= (3, 9)" in doctor or "M25" in doctor
    assert 'python-version: "3.12"' in test_yml
    req = (R.parent / "shofe-montaza" / "requirements.txt").read_text(encoding="utf-8")
    assert "faster-whisper" in req and "onnx-asr" in req   # oba trebaju onnxruntime


def test_plan_m25_zapisan():
    roadmap = (R.parent / "ROADMAP.md").read_text(encoding="utf-8")
    odluke = (R.parent / "ODLUKE.md").read_text(encoding="utf-8")
    assert "- [x] M24.4b" in roadmap and "## M25" in roadmap
    assert "M25.1" in roadmap and "M25.2" in roadmap
    assert "M24.4b" in odluke and "3.15" in odluke and "onnxruntime" in odluke
