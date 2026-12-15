"""M19.2a: titl po govorniku iz pravog prepoznavanja govora (mjerenje_govornika.py asr) — bez modela."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import mjerenje_govornika as mg  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


# A govori dugu rečenicu, B usred nje kaže „yeah” (preklop), pa B odgovara nakon A-ove točke.
REF = [_r("So", 0.0, 0.3, "A"), _r("we", 0.3, 0.5, "A"), _r("should", 0.5, 0.9, "A"), _r("buy", 0.9, 1.2, "A"),
       _r("Yeah.", 1.0, 1.3, "B"),
       _r("the", 1.2, 1.4, "A"), _r("red", 1.4, 1.7, "A"), _r("one.", 1.7, 2.1, "A"),
       _r("I", 2.6, 2.8, "B"), _r("agree", 2.8, 3.2, "B"), _r("with", 3.2, 3.4, "B"), _r("that.", 3.4, 3.8, "B")]


def _asr(t, s, e):
    return {"w": " " + t, "s": s, "e": e}


def test_poravnanje_isti_tekst_pomak_i_kriva_rijec():
    # prepoznavanje: pomak 0,15 s, „red” napisano kao „bed”, „Yeah” preko tuđe riječi ispušteno, izmišljeno u tišini
    asr = [_asr("So", 0.1, 0.4), _asr("we", 0.4, 0.6), _asr("should", 0.6, 1.0), _asr("buy", 1.0, 1.3),
           _asr("the", 1.3, 1.5), _asr("bed", 1.5, 1.8), _asr("one.", 1.8, 2.2),
           _asr("I", 2.7, 2.9), _asr("agree", 2.9, 3.3), _asr("with", 3.3, 3.5), _asr("that.", 3.5, 3.9),
           _asr("Thanks", 9.0, 9.4)]
    ws, pogodjene, rs = mg.poravnaj_asr(asr, REF)
    assert [w["_ref"] for w in ws] == ["A"] * 7 + ["B"] * 4 + ["?"]
    assert [w["_isti"] for w in ws] == [True] * 5 + [False] + [True] * 5 + [False]
    assert ws[5]["_par"] is None and ws[5]["t"] == "bed"
    assert len(pogodjene) == 10
    yeah = next(k for k, r in enumerate(rs) if r["t"] == "Yeah.")
    assert yeah not in pogodjene


def test_poravnanje_ista_rijec_dvaput_dobije_dvije_reference():
    ref = [_r("yeah", 0.0, 0.3, "A"), _r("yeah", 0.35, 0.6, "B")]
    ws, pog, _ = mg.poravnaj_asr([_asr("Yeah,", 0.05, 0.3), _asr("yeah.", 0.35, 0.65)], ref)
    assert [w["_ref"] for w in ws] == ["A", "B"]
    assert len(pog) == 2


def test_titl_asr_ispustena_potvrda_u_preklopu():
    asr = [_asr(r["t"], r["s"], r["e"]) for r in REF if r["t"] != "Yeah."]
    segs = [{"od": 0.0, "do": 2.1, "govornik": "G1"}, {"od": 2.6, "do": 3.8, "govornik": "G2"}]
    t = mg.titl_asr(REF, asr, segs)
    assert t["rijeci_reference"] == 12 and t["rijeci_asr"] == 11
    assert t["reference_u_preklopu"] >= 1
    assert t["udio_pogodjenih_u_preklopu"] < 1.0
    assert t["udio_pogodjenih_bez_preklopa"] == 1.0
    # bez potvrde u transkriptu titl prepoznavanja nema miješanja ni sa stvarnim govornicima
    assert t["asr"]["sa"]["mijesanih"] == 0
    assert t["asr"]["savrsene_rijeci"]["mijesanih"] == 0
    for k in ("sa", "savrseni_odsjecci", "savrsene_rijeci"):
        assert k in t["referenca"]
    assert "napisano" in mg.redak_asr(t)


def test_titl_asr_kriv_govornik_u_preklopu_broji_se():
    # prepoznavanje napiše „Yeah.”, a segmentacija ga ne odvoji (sve G1) → titl s tuđom riječi; savršeno ne
    asr = [_asr(r["t"], r["s"], r["e"]) for r in REF]
    segs = [{"od": 0.0, "do": 2.1, "govornik": "G1"}, {"od": 2.6, "do": 3.8, "govornik": "G2"}]
    t = mg.titl_asr(REF, asr, segs)
    assert t["asr_u_preklopu"] >= 1
    uz = t["asr"]["sa"]["uzroci"]
    assert uz["kriv_govornik"] >= 1 and uz["kriv_u_preklopu"] >= 1


def test_titl_asr_do_s_reze_oboje():
    asr = [_asr(r["t"], r["s"], r["e"]) for r in REF]
    t = mg.titl_asr(REF, asr, [], do_s=2.2)
    assert t["rijeci_reference"] == 8 and t["rijeci_asr"] == 8
    assert mg.titl_asr(REF, [], []) is None


def test_mjeri_asr_bez_modela_i_tablica(tmp_path, capsys):
    govor = tmp_path / "ami" / "EN2002a"
    govor.mkdir(parents=True)
    (govor / "referenca.json").write_text(json.dumps({"rijeci": REF}), encoding="utf-8")
    rad = tmp_path / "rad" / "EN2002a"
    (rad / "asr").mkdir(parents=True)
    (rad / "asr" / "source.mp4").write_bytes(b"")
    (rad / "asr" / "transcript.json").write_text(json.dumps(
        {"model": "large-v3-turbo", "words": [_asr(r["t"], r["s"], r["e"]) for r in REF if r["t"] != "Yeah."]}),
        encoding="utf-8")
    (rad / "govornici_auto.json").write_text(json.dumps(
        {"odsjecci": [{"od": 0.0, "do": 2.1, "govornik": "G1"}, {"od": 2.6, "do": 3.8, "govornik": "G2"}]}),
        encoding="utf-8")
    z = mg.mjeri_asr(govor, rad, minuta=10)
    assert z["ime"] == "EN2002a" and z["model"] == "large-v3-turbo"
    assert (rad / "titl_asr.json").exists()
    assert mg.main(["asr-tablica", str(rad), str(tmp_path / "nema")]) == 0
    izlaz = capsys.readouterr().out
    assert "| EN2002a | 10 |" in izlaz and "M19.2a" in izlaz


def test_workflow_ima_posao_asr():
    yml = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "\n  asr:\n" in yml
    assert "mjerenje_govornika.py asr " in yml and "asr-tablica" in yml
    assert "asr_minuta" in yml


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
