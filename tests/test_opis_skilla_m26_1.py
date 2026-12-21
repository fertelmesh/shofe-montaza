"""M26.1 (0.99.85): Claude Shofe prvo vidi kao jedan redak u popisu skillova, a nakon sažimanja razgovora samo početak
SKILL.md. Opis mora stati u granice i biti cijel, a početak datoteke mora reći kako dalje."""
import json
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))

import okidaci  # noqa: E402

SKILL = R.parent / "shofe-montaza" / "SKILL.md"
yaml = pytest.importorskip("yaml")


def _dijelovi():
    _, zaglavlje, tijelo = SKILL.read_text(encoding="utf-8").split("---\n", 2)
    return zaglavlje, tijelo


def test_opis_cijel_i_u_granici():
    zaglavlje, _ = _dijelovi()
    y = yaml.safe_load(zaglavlje)
    assert y["name"] == "shofe-montaza"
    assert y["description"] == okidaci.opis()                       # YAML ništa ne pojede
    assert y["description"].endswith("without footage.")
    assert len(y["description"]) <= okidaci.NAJVISE_OPIS
    assert "<" not in y["description"] and ">" not in y["description"]


def test_stari_opis_je_bio_odrezan():
    """0.99.84: „#sfklima” je YAML-u komentar, pa podcast, efekte, stranicu … Claude nije vidio nigdje u opisu."""
    red = (R / "fixtures" / "okidaci_m26" / "opis_0_99_84.txt").read_text(encoding="utf-8")
    pravi = yaml.safe_load("description: " + red)["description"]
    assert pravi == okidaci.yaml_opis(red)
    assert len(red.strip()) == 5428 and len(pravi) == 1591
    assert "podcast" in red and "podcast" not in okidaci.opisi()["stari"]


def test_novi_opis_se_prepozna_bolje():
    odg = json.loads((R / "fixtures" / "okidaci_m26" / "odgovori.json").read_text(encoding="utf-8"))
    r = {k: okidaci.ocijeni(v) for k, v in odg.items()}
    uzeto = {k: v["za_shofe"] - len(v["propusteno"]) for k, v in r.items()}
    assert uzeto == {"stari_haiku": 41, "stari_opus": 42, "novi1_haiku": 44, "novi1_opus": 48,
                     "novi_haiku": 47, "novi_opus": 48}
    assert all(not v["krivo"] for v in r.values())                  # Word, Excel, plakat … ne idu Shofeu


def test_zadatak_ne_odaje_rjesenje():
    z = okidaci.zadatak(okidaci.opis())
    assert '"shofe": ' not in z and "montiraj ovo" in z and "- video-making:" in z


def test_nakon_sazimanja_ostaju_koraci():
    """Claude Code nakon sažimanja vrati prvih 5000 tokena (~2,4 znaka po tokenu): svih 10 koraka s naredbama."""
    _, tijelo = _dijelovi()
    pocetak = tijelo[:int(5000 * 2.4)]
    assert "Never continue an edit from memory" in pocetak
    koraci = pocetak[pocetak.index("## First edit of a video"):]
    mjesta = [koraci.index(s) for s in ("doctor.py", "prepare.py", "transcribe.py", "govornici.py", "kadar.py",
                                        "analyze.py", "plan.py", "upute/ispravci.md", "efekti.py",
                                        'render.py" shofe_projekt --kadar', "9. **Render**", "10. **Report**")]
    assert mjesta == sorted(mjesta)
    for s in ("doctor", "prepare", "transcribe", "govornici", "analyze", "plan", "render"):
        assert (R.parent / "shofe-montaza" / "scripts" / f"{s}.py").exists()
