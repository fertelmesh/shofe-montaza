"""M10.3: demo za pregled M10 — dio koji ide u CI (reel s pokušajima + paket u log) i oznake na sirovoj snimci.

Bez interneta: lažni FLEURS i lažni transcribe iz test_pokusaji.py. Sam video (render, Playwright) se ovdje ne slaže.
"""
import base64
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m10 as dm  # noqa: E402
import make_fleurs_govor as fg  # noqa: E402
from test_pokusaji import lazni_fleurs, lazni_transcribe  # noqa: E402,F401


@pytest.fixture(scope="module")
def govor(lazni_fleurs, tmp_path_factory):  # noqa: F811
    rad = tmp_path_factory.mktemp("demo_m10")
    paket = dm.govor(rad, lazni_fleurs, transkribiraj=lambda proj: lazni_transcribe(proj))
    return rad, paket


def test_scenarij(lazni_fleurs):  # noqa: F811
    redci = fg.citaj_tsv((lazni_fleurs / "test.tsv").read_text(encoding="utf-8"))
    misli = dm.odaberi(redci)
    assert [m["vrsta"] for m in misli] == [v for v, _ in dm.SCENARIJ]
    assert len({m["id"] for m in misli}) == len(misli)  # svaka rečenica jednom
    for m in misli:
        assert len(m["pokusaji"]) == len(m["stanke"])
        if m["pokusaji"] and len([r for r in redci if r["id"] == m["id"]]) > 1:
            assert all(p["datoteka"] != m["glavna"]["datoteka"] for p in m["pokusaji"])  # drugo čitanje


def test_referenca_i_paket(govor):
    rad, paket = govor
    ref = paket["referenca"]
    pok = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj"]
    assert len(pok) == sum(len(s) for _, s in dm.SCENARIJ)
    assert len(ref["recenice"]) == len(dm.SCENARIJ)
    # stanke prije ponovnog početka su iz scenarija (većina ≤ 0,3 s)
    for u in ref["uzimanja"]:
        if u["uloga"] == "zadrzi" and any(p["misao"] == u["misao"] for p in pok):
            assert u["stanka_prije"] <= 0.7 + 1e-3
    assert sum(u["stanka_prije"] <= 0.3 for u in ref["uzimanja"]
               if u["uloga"] == "zadrzi" and u["vrsta"] != "cisto") >= 3
    # uzimanja jedno iza drugoga, unutar snimke
    for a, b in zip(ref["uzimanja"], ref["uzimanja"][1:]):
        assert a["e"] <= b["s"]
    assert ref["uzimanja"][-1]["e"] < ref["trajanje"]
    assert paket["transcript"]["words"]
    ogg = base64.b64decode(paket["zvuk_ogg"])
    assert ogg[:4] == b"OggS"
    assert abs(dm.dur_ogg(ogg, rad) - ref["trajanje"]) < 0.1


def test_paket_iz_loga(govor, tmp_path):
    rad, paket = govor
    b64 = base64.b64encode((rad / "paket.json.gz").read_bytes()).decode()
    # log GitHub Actions: svaki redak s vremenom ispred
    log = ("2026-12-06T10:00:00.0000000Z echo x\n"
           f"2026-12-06T10:00:01.1234567Z {dm.PAKET_OD}\n"
           f"2026-12-06T10:00:01.2234567Z {b64}\n"
           "2026-12-06T10:00:01.3234567Z \n"
           f"2026-12-06T10:00:01.4234567Z {dm.PAKET_DO}\n")
    (tmp_path / "log.txt").write_text(log, encoding="utf-8")
    dm.paket_iz_loga(tmp_path / "log.txt", tmp_path / "p.json.gz")
    d = json.loads(gzip.decompress((tmp_path / "p.json.gz").read_bytes()))
    assert d["referenca"] == paket["referenca"]


def test_oznake_ass(govor, tmp_path):
    _, paket = govor
    ref, words = paket["referenca"], paket["transcript"]["words"]
    od, do = dm.raspon_misli(ref, 1, 4)
    dm.oznake_ass(ref, words, od, do, tmp_path / "o.ass")
    t = (tmp_path / "o.ass").read_text(encoding="utf-8")
    pok_1_4 = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj" and u["misao"] <= 4]
    assert t.count(",Van,") == len(pok_1_4)
    assert t.count(",Ost,") == len({u["misao"] for u in pok_1_4})
    assert "whisper: „" in t and "PRIJE" in t


def test_workflow():
    wf = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "demo_m10.yml").read_text(encoding="utf-8")
    assert "make_demo_m10.py govor" in wf
    assert dm.PAKET_OD in wf and dm.PAKET_DO in wf
