"""M21.1a: treći slušatelj u buci auta (tests/treci_auto.py) — bez modela."""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_poluglasova as mp  # noqa: E402
import treci_auto as ta  # noqa: E402

KORIJEN = Path(__file__).resolve().parent.parent
SKUP = KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m20_3c"


def _skup(uvjet="buka"):
    return json.loads((SKUP / f"skup_{uvjet}.json").read_text(encoding="utf-8"))


def test_komadi_spajaju_susjedne_odsjecke():
    ods = [{"od": 1.0, "do": 5.0}, {"od": 5.5, "do": 9.0}, {"od": 15.0, "do": 20.0}]
    k = ta.komadi_odsjecaka(ods)
    assert len(k) == 2
    assert k[0] == (0.85, 9.15)
    assert k[1] == (14.85, 20.15)


def test_komadi_najdulje_30_s_i_bez_preklapanja():
    ods = [{"od": i * 6.0, "do": i * 6.0 + 5.6} for i in range(12)]      # 70 s govora, stanke 0,4 s
    k = ta.komadi_odsjecaka(ods, trajanje=71.0)
    assert all(b - a <= 30.0 + 2 * ta.RUB + 1e-6 for a, b in k)
    assert all(k[i][1] <= k[i + 1][0] for i in range(len(k) - 1))
    assert k[0][0] == 0.0 and k[-1][1] <= 71.0
    dug = ta.komadi_odsjecaka([{"od": 0.0, "do": 75.0}])                  # jedan predug odsječak → jednaki dijelovi
    assert len(dug) == 3 and all(b - a <= 25.0 + 2 * ta.RUB + 1e-6 for a, b in dug)


def test_komadi_skupa_pokrivaju_sve_zadrzano():
    for uvjet in ("buka", "tisina"):
        for r in _skup(uvjet).values():
            k = ta.komadi_odsjecaka(r["odsjecci"])
            for s in r["odsjecci"]:
                assert any(a <= s["od"] and s["do"] <= b for a, b in k), s
            assert all(b - a <= 30.0 + 2 * ta.RUB + 1e-6 for a, b in k)


def test_mapa_reela():
    assert ta.mapa_reela("buka", "reel_reel3") == Path("buka/reel/reel3")
    assert ta.mapa_reela(".", "isto_reel1") == Path("isto/reel1")


def test_provjeri_referencu():
    r = {"referenca": "Prva rečenica. Druga."}
    ta.provjeri_referencu(r, {"recenice": [{"t": "Prva rečenica."}, {"t": "Druga."}]})
    with pytest.raises(SystemExit):
        ta.provjeri_referencu(r, {"recenice": [{"t": "Nešto drugo."}]})


def test_mjeri_slusa_samo_zadrzano(tmp_path):
    skup = {"reel_reel1": {"referenca": "Jedan dva.", "izvor": "test",
                           "odsjecci": [{"id": 1, "od": 1.0, "do": 2.0}, {"id": 2, "od": 6.0, "do": 7.0}]}}
    d = tmp_path / "reel" / "reel1"
    d.mkdir(parents=True)
    (d / "referenca.json").write_text(json.dumps({"recenice": [{"t": "Jedan dva."}]}), encoding="utf-8")
    mp.pisi_wav(d / "govor.wav", np.zeros(ta.SR * 9, np.float32))
    duljine = []

    def prepoznaj(x):
        duljine.append(len(x) / ta.SR)
        return ["jedan", "dva"][len(duljine) - 1]
    r = ta.mjeri(skup, tmp_path, "canary", prepoznaj=prepoznaj, ispis=lambda *a, **k: None)
    assert r["reelovi"]["reel_reel1"]["tekst"] == "jedan dva"
    assert r["reelovi"]["reel_reel1"]["komada"] == 2
    assert r["reelovi"]["reel_reel1"]["priprema"]["filtar_hz"] is None
    assert duljine == pytest.approx([1.3, 1.3], abs=0.01)
    assert r["model"] == "canary" and r["minuta_zvuka"] == pytest.approx(2.6 / 60, abs=0.01)


def test_provjeri_buku(tmp_path):
    ta.provjeri_buku(tmp_path)                                            # tišina: nema buka.json
    (tmp_path / "buka.json").write_text(json.dumps({"izvor_buke": "DEMAND TCAR (auto u vožnji)"}), encoding="utf-8")
    ta.provjeri_buku(tmp_path)
    (tmp_path / "buka.json").write_text(json.dumps({"izvor_buke": "sintetska (motor)"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        ta.provjeri_buku(tmp_path)


def test_zvuk_kao_proizvod_filtrira_tutnjavu(tmp_path):
    t = np.arange(ta.SR * 6) / ta.SR
    govor = 0.05 * np.sin(2 * np.pi * 1000 * t) * (np.sin(2 * np.pi * 3 * t) > 0)
    tut = 0.5 * np.sin(2 * np.pi * 40 * t)
    mp.pisi_wav(tmp_path / "cist.wav", govor.astype(np.float32))
    mp.pisi_wav(tmp_path / "auto.wav", (govor + tut).astype(np.float32))
    _, p = ta.zvuk_kao_proizvod(tmp_path / "cist.wav", ispis=lambda *a, **k: None)
    assert not p["filtar_hz"]
    x, p = ta.zvuk_kao_proizvod(tmp_path / "auto.wav", ispis=lambda *a, **k: None)
    assert p["filtar_hz"] == 200
    assert np.sqrt(np.mean(x ** 2)) < 0.2                               # tutnjava 40 Hz (RMS 0,35) skoro nestala


def test_ocjena_na_skupu_m20_3c():
    skup = _skup("buka")
    ref = ta.ocijeni(skup, {"model": "ref", "reelovi": {i: {"tekst": r["referenca"]} for i, r in skup.items()}})
    wh = ta.ocijeni(skup, {"model": "whisper", "reelovi": {i: {"tekst": mi._tekst(r)} for i, r in skup.items()}})
    pk = ta.ocijeni(skup, {"model": "pk", "reelovi": {i: {"tekst": " ".join(mi.parakeet_tokeni(r)[0])}
                                                     for i, r in skup.items()}})
    # isti titl prije Claudea i iste Parakeetove oznake kao M20.3c
    assert ref["zbroj"]["pogrešaka whisper"] == wh["zbroj"]["pogrešaka whisper"] > 250
    oba = ref["oba_krivo"]["rijeci"]
    assert oba == ref["zbroj"]["oba motora isto"] + ref["zbroj"]["oba krivo"] > 150
    # referenca kao kandidat: sve točno, bez šuma → prolazi; whisper sam i Parakeet sam ne čuju ništa od toga
    assert ref["oba_krivo"]["udio"] == 1.0 and ref["prolazi"] and ref["wer"]["treći"] == 0.0
    assert wh["oba_krivo"]["treci_tocno"] == 0 and not wh["prolazi"]
    assert pk["oba_krivo"]["treci_tocno"] == 0 and not pk["prolazi"]
    assert pk["zbroj"]["treći krivo gdje whisper točno"] == pk["zbroj"]["Parakeet krivo gdje whisper točno"]
    md = ta.tablica([ref, wh])
    assert "oba motora krivo (isto + drukčije)" in md and "**prolazi**" in md


def test_ocjena_bez_kandidata_za_reel():
    skup = _skup("tisina")
    ime = next(iter(skup))
    r = ta.ocijeni(skup, {"model": "x", "reelovi": {ime: {"tekst": skup[ime]["referenca"]}}})
    assert len(r["nema"]) == len(skup) - 1
    assert r["minuta"] == pytest.approx(skup[ime]["minuta"], abs=0.01)


def test_izvoz_uvoz(tmp_path):
    t = tmp_path / "treci.json"
    t.write_text(json.dumps({"model": "large-v3", "reelovi": {"reel_reel1": {"tekst": "čuo šum"}}},
                            ensure_ascii=False), encoding="utf-8")
    buf = io.StringIO()
    with redirect_stdout(buf):
        ta.main(["izvoz", str(t)])
    log = tmp_path / "log.txt"
    log.write_text("\n".join("2026-12-17T08:00:00.000Z " + r for r in buf.getvalue().splitlines()), encoding="utf-8")
    ta.main(["uvoz", str(log), str(tmp_path / "natrag.json")])
    assert json.loads((tmp_path / "natrag.json").read_text(encoding="utf-8"))["reelovi"]["reel_reel1"]["tekst"] == "čuo šum"


def test_workflow_isti_zvuk_kao_pokusaji():
    wf = (KORIJEN / ".github" / "workflows" / "slusatelji_auto.yml").read_text(encoding="utf-8")
    pok = (KORIJEN / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "make_pokusaji.py reel --reelova 4 --minuta 3 --izvor fleurs_izvor --sjeme 11" in wf
    assert "--isto-citanje --sjeme 29" in wf and "--isto-citanje --sjeme 29" in pok
    assert "--snr 10 --izvor demand_izvor" in wf
    assert "fleurs-hr_hr-test-v1" in wf and "demand-tcar-16k-v1" in wf
    for m in ta.MODELI:
        assert m in wf


MJERENO = KORIJEN / "tests" / "fixtures" / "treci_auto"


def _mjereno(ime):
    return json.loads((MJERENO / ime).read_text(encoding="utf-8"))


def test_m21_1a_rezultat_buka():
    """M21.1a (PR #272): u buci samo Canary fp32 prolazi prag; int8 ne napiše ništa, large-v3 25 % i prespor."""
    skup = _skup("buka")
    fp32 = ta.ocijeni(skup, _mjereno("canary_fp32_buka.json"))
    int8 = ta.ocijeni(skup, _mjereno("canary_int8_buka.json"))
    lv3 = ta.ocijeni(skup, _mjereno("large-v3_buka.json"))
    assert fp32["prolazi"] and fp32["oba_krivo"]["udio"] >= 0.30
    assert fp32["wer"]["treći"] < 0.17 < 0.25 < fp32["wer"]["whisper"]
    assert not int8["prolazi"] and int8["wer"]["treći"] > 0.9
    assert sum(len(r["tekst"].split()) for r in _mjereno("canary_int8_buka.json")["reelovi"].values()) < 200
    assert not lv3["prolazi"] and 0.2 <= lv3["oba_krivo"]["udio"] < 0.30
    assert _mjereno("large-v3_buka.json")["s_po_minuti"] > 60 > 15 < _mjereno("canary_fp32_buka.json")["s_po_minuti"]
    for ime in ("canary_fp32_buka.json", "large-v3_buka.json"):
        assert all(r["priprema"]["filtar_hz"] == 200 for r in _mjereno(ime)["reelovi"].values())


def test_m21_1a_rezultat_tisina():
    skup = _skup("tisina")
    int8 = ta.ocijeni(skup, _mjereno("canary_int8_tisina.json"))
    lv3 = ta.ocijeni(skup, _mjereno("large-v3_tisina.json"))
    assert int8["wer"]["treći"] < int8["wer"]["whisper"] and not int8["prolazi"]
    assert lv3["oba_krivo"]["udio"] < 0.10
