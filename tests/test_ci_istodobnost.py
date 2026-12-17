"""Ručno / mjesečno pokrenuto mjerenje ne smije otkazati drugo koje već radi.

2026-12-17: ručno pokretanje `lanac.yml` (60 min, ~2 h) na `main` otkazalo je isto mjerenje pokrenuto sat ranije,
jer je skupina istodobnosti bila samo `lanac-<grana>` s `cancel-in-progress: true`. Sad: novi push u PR i dalje
otkaže stariji pokret istog PR-a (manje minuta, #36), a svako ručno ili zakazano pokretanje ima svoju skupinu
(`github.run_id`) i ne otkazuje se.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
MJERENJA = sorted(p for p in WF.glob("*.yml") if p.name != "test.yml")


def _konk(p: Path) -> dict:
    """Blok `concurrency:` na vrhu workflowa (bez pyyaml, koji nije u requirements-dev)."""
    m = re.search(r"^concurrency:\n  group: (.*)\n  cancel-in-progress: (.*)$",
                  p.read_text(encoding="utf-8"), re.M)
    assert m, p.name
    return {"group": m.group(1).strip(), "cancel-in-progress": m.group(2).strip()}


def test_ima_mjerenja():
    assert len(MJERENJA) >= 20 and any(p.name == "lanac.yml" for p in MJERENJA)


@pytest.mark.parametrize("p", MJERENJA, ids=lambda p: p.name)
def test_rucno_pokretanje_ne_otkazuje_drugo(p):
    k = _konk(p)
    # skupina: u PR-u ista za sve pokrete grane, inače jedinstvena po pokretanju
    assert "github.run_id" in k["group"], p.name
    assert "github.event_name == 'pull_request' && 'pr' || github.run_id" in k["group"], p.name
    # otkazivanje samo u PR-u
    assert k["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}", p.name


def test_lanac_zadrzava_granu_u_skupini():
    k = _konk(WF / "lanac.yml")
    assert k["group"].startswith("lanac-${{ github.ref }}-")


def test_testovi_isti():
    """test.yml: push na main ide u red (ne otkazuje se), PR otkaže stariji pokret — kao prije."""
    k = _konk(WF / "test.yml")
    assert k["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    assert "run_id" not in k["group"]
