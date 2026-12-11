"""M16.4: demo za pregled M16 (tests/make_demo_m16.py) — naredbe s pravim Claudeom, smijeh iza poante."""
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m16 as D  # noqa: E402


def test_odgovor_iz_razlicitih_zapisa():
    o = "\n".join([
        "- `r02/`: makni #10–#11 (`--od \"Napadao je sve\" --do \"mu bili ravni.\"`). — „Izrezao sam dio "
        "(‚Napadao je sve…‘), 1:59 → 1:53.“",
        "- r25: zadrži #29-34 (gorile + Sintra; ostaje 22 s). „Ostalo je samo gorile i Sintra.“",
        "- `p06`: `dodaj --odsjecak 3`, `makni --odsjecak 4-5`. Odgovor: „Stavio sam verziju u kojoj kažeš „no "
        "savjeti …“ (prvi pokušaj). Novo trajanje je 1:47.“",
        "- s03: 1:20 — `--nebitno \"Ostale nominacije\"`; sada 1:19,5. Odgovor: \"Nominacije su izbačene prve.\" "
        "(U snimci piše \"UNU\".)",
        "- r23: makni #36 („Ovo otkriće …“ — prije pergamenta) — „Maknuo sam rečenicu o perju; video je 1:48.0.“",
    ])
    assert D.odgovor(o, "r02") == "Izrezao sam dio (‚Napadao je sve…‘), 1:59 → 1:53."
    assert D.odgovor(o, "r25") == "Ostalo je samo gorile i Sintra."
    assert D.odgovor(o, "p06") == "Stavio sam verziju u kojoj kažeš „no savjeti …“ (prvi pokušaj). Novo trajanje je 1:47."
    assert D.odgovor(o, "s03") == "Nominacije su izbačene prve."
    assert D.odgovor(o, "r23") == "Maknuo sam rečenicu o perju; video je 1:48.0."
    assert D.odgovor(o, "r99") is None
    # naredbe kako ih je agent napisao; bez njih iz edit.json
    assert D.naredbe_alata({}, {}, D.redak_odgovora(o, "p06")) == ["dodaj --odsjecak 3", "makni --odsjecak 4-5"]
    novi = {"izrezi": [{"od": 1, "do": 2, "naredba": "skrati na 01:20.00"}, {"od": 3, "do": 4,
                                                                          "naredba": "skrati na 01:20.00"}]}
    assert D.naredbe_alata({}, novi, D.redak_odgovora(o, "s03")) == ["skrati na 01:20.00"]


def test_redci_izvatka_skupi_dugi_niz():
    def r(st):
        return {"tekst": st, "prije": 1.0 if st in ("ostaje", "van") else 0.0,
                "poslije": 1.0 if st in ("ostaje", "vraceno") else 0.0}
    rec = [r("van")] * 6 + [r("ostaje")] * 2 + [r("bilo_van")] + [r("van")] * 2
    out = D.redci_izvatka(rec)
    assert out[0] == ("van", "van") and out[1] == ("skok", "⋯ još 5 van")
    assert [x[0] for x in out[2:]] == ["ostaje", "ostaje", "van", "van"]       # pokušaj (plan) skriven
    rec2 = [r("ostaje"), r("vraceno"), r("van"), r("bilo_van")]
    assert [x[0] for x in D.redci_izvatka(rec2)] == ["ostaje", "vraceno", "van", "bilo_van"]


@pytest.fixture(scope="module")
def ocjene(tmp_path_factory):
    return D.ocjene(tmp_path_factory.mktemp("demo_m16"))


def test_brojke_kao_testovi(ocjene):
    redci, p, n = D.zbroj(ocjene)
    assert n == 564 and p >= 0.95 * n
    po_skupu = {s["ime"]: sum(x[1] for x in r) for s, r in redci}
    assert po_skupu["novi"] == 140 and po_skupu["uzmi"] == 96 and po_skupu["skrati"] == 48


@pytest.mark.parametrize("skup,agent,nid,_", D.PRIMJERI)
def test_primjeri_stvarni_i_pogodeni(ocjene, skup, agent, nid, _):
    p = D.primjer(ocjene, skup, agent, nid)
    assert p["pogodjeno"], p["razlozi"]
    assert p["odgovor"] and len(p["odgovor"]) > 12
    assert p["alat"]
    st = [D.stanje(r) for r in p["recenice"]]
    assert "van" in st
    assert p["poslije_s"] < p["prije_s"] or "vraceno" in st


def test_smijeh_zvuk_sinteza():
    if not shutil.which("espeak-ng"):
        pytest.skip("treba espeak-ng")
    x, words, smijeh = D.reel_zvuk()
    assert words[0]["w"] == "Tri" and all(w["e"] > w["s"] for w in words)
    assert smijeh[1] - smijeh[0] == pytest.approx(D.SMIJEH_S, abs=0.01)
    poanta = next(w for w in words if w["w"] == "istinu.")
    assert 0 < smijeh[0] - poanta["e"] < 0.2
    # sljedeća riječ tek iza smijeha i stanke
    nakon = [w for w in words if w["s"] > smijeh[0]]
    assert nakon[0]["s"] >= smijeh[1] + 0.8


def test_demo_datoteke():
    for ime in ("M16_naredbe.mp4", "M16_naredbe.png"):
        p = D.DEMO / ime
        assert p.exists() and p.stat().st_size / 1e6 <= D.M2.MAX_MB, ime
    readme = (D.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M16_naredbe.mp4" in readme and "make_demo_m16.py" in readme
    assert not list(D.DEMO.glob("M15_*"))
