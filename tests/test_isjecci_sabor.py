"""M18.2: isječci na SPONTANOM govoru (Hrvatski sabor, ParlaSpeech-HR, CC BY-SA 4.0 — tests/fixtures/isjecci_sabor/
IZVOR.md). Paket transkripta iz loga isjecci.yml (PR #218) i ocjene dvaju zasebnih Opus agenata, pa je mjerenje
ponovljivo bez Claudea i bez whispera."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "isjecci_sabor"
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_isjecaka as mi  # noqa: E402

AGENTI = ("sabor_opus1", "sabor_opus2")
TIHO = dict(ispis=lambda *a, **k: None)


@pytest.fixture(scope="module")
def rad(tmp_path_factory):
    (r,) = mi.uvoz(FIX / "paket_sabor.json.gz", tmp_path_factory.mktemp("isjecci_sabor"))
    return r


def test_paket_i_licenca(rad):
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    assert "ParlaSpeech-HR" in ref["izvor"] and len(ref["govori"]) == 26
    _, b = mi.pregled_reference(ref)
    assert b["interpunkcija"] > 0.05 and b["recenica"] == 149
    assert "CC BY-SA 4.0" in (FIX / "IZVOR.md").read_text(encoding="utf-8")


def test_ukus_opusa_na_spontanom_govoru(rad):
    """ODLUKE.md M18.2: ≥ 7 i po pravilima — Opus 5 / 10 i 5 / 10 (VoxPopuli M12.1b: 5 / 5)."""
    zapisi = {z["ime"]: z for z in mi.ukus(rad, [FIX / f"ocjene_{x}.json" for x in AGENTI], **TIHO)}
    assert {k: z["za_objavu"] for k, z in zapisi.items()} == {"sabor_opus1": 5, "sabor_opus2": 5}
    assert {k: z["visoko"] for k, z in zapisi.items()} == {"sabor_opus1": 5, "sabor_opus2": 6}
    for z in zapisi.values():
        assert z["isjecaka"] == 10 and z["heuristika_s_trenucima"] >= 7


def test_heuristika_bez_tema_prelazi_govore_a_s_temama_ne(rad, tmp_path):
    """Bez Claudeovih tema heuristika na kratkim saborskim replikama ide preko dva govora (4 / 10 po pravilima);
    s temama na granicama govora (kao što ih Claude napiše u koraku 1) 9 / 10 i nijedan ne počinje pozdravom."""
    mi.predlozi(rad, **TIHO)
    z = mi.ocijeni_rad(rad, **TIHO)
    assert z["isjecaka"] == 10 and z["objavljivo"] <= 6
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    an_put = rad / "projekt" / "analiza.json"
    an = json.loads(an_put.read_text(encoding="utf-8"))
    an["teme"] = [{"od": g["s"], "do": g["e"], "naslov": f"Govor {i}"} for i, g in enumerate(ref["govori"])]
    an_put.write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    mi.predlozi(rad, **TIHO)
    z = mi.ocijeni_rad(rad, **TIHO)
    assert z["objavljivo"] >= 9
    assert not any("obracanje" in r["pogreske"] or "teme" in r["pogreske"] for r in z["isjecci"])
