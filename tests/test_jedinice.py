"""M14.2b4: „35 mm" / „100 m" / „M." nisu poluglasovi.

Ručni lanac 60 min (run 48325373569): oznaka Teme 7 bila je na riječi „mm" u „…je 35 mm, što je bila glavna…".
plan.py je „mm" (norm_word) uzeo za poluglas „mmm" i stavio ga u `izbaci`, render je izrezao 0,9 s govora
(„milimetara") — i bljesak oznake s njim.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import render  # noqa: E402
from common import izbacena, je_jedinica, je_poluglas  # noqa: E402
from test_pokusaji_rijeci import rijeci  # noqa: E402


def test_poluglas_i_jedinica():
    for t in ("mmm", "Mmm,", "eee", "hm", "mhm", "mm", "m", "aaam"):
        assert je_poluglas(t), t
    assert je_poluglas("mm,", "dobro")            # „mm" iza riječi: poluglas
    assert not je_poluglas("mm,", "35")           # iza broja: milimetri
    assert not je_poluglas("m", "100")            # metri
    assert not je_poluglas("m.", "2,5")
    assert not je_poluglas("m²", "40")
    assert not je_poluglas("M.", "")              # inicijal
    assert not je_poluglas("MM", "")              # kratica
    assert je_poluglas("Mm,", "") and je_poluglas("Mmm", "")   # poluglas na početku rečenice
    assert je_poluglas("mmm", "35")               # „mmm" nije jedinica ni iza broja
    assert not je_poluglas("milimetara", "35") and not je_poluglas("ovaj")
    assert je_jedinica("mm", "35") and not je_jedinica("eee", "35")
    assert izbacena("mm", "dobro", {"mm"}) and not izbacena("mm", "35", {"mm"})
    assert izbacena("ovaj", "35", {"ovaj"})       # ostale riječi iz `izbaci` idu van kao prije


def _plan(tmp_path, words):
    proj = tmp_path / "projekt"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": words}, ensure_ascii=False),
                                          encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads((proj / "edit.json").read_text(encoding="utf-8"))


def test_plan_ne_izbaci_jedinicu(tmp_path):
    # rečenica iz runa 48325373569 + pravi poluglas u istom odsječku
    w = rijeci("Mm, objektiv je 35 mm, što je bila glavna mjera. Trčao je 100 m. Snima M. Horvat, eee, dobro.")
    edit = _plan(tmp_path, w)
    segs = edit["odsjecci"]
    assert all(s["zadrzi"] for s in segs)
    assert [s.get("izbaci") for s in segs] == [["Mm,"], ["eee,"]]
    cuts, kept, _ = render.build_cuts(w, edit, render.resolve_style(edit), 30, w[-1]["e"] + 1.0)
    u_videu = {w[i]["w"] for i, _ in kept}
    assert {"mm,", "m.", "M."} <= u_videu and not {"Mm,", "eee,"} & u_videu
    jedinica = next(x for x in w if x["w"] == "mm,")
    sredina = (jedinica["s"] + jedinica["e"]) / 2
    assert render.to_out(sredina, cuts) is not None   # govor ispod „mm" ostaje u videu
    pol = w[0]
    assert render.to_out((pol["s"] + pol["e"]) / 2, cuts) is None


def test_plan_jedinica_iza_stanke_nije_samo_postapalica(tmp_path):
    # čitač zastane iza broja: „mm" sam u odsječku, ali iza „35" — nije „samo poštapalica"
    w = rijeci("Objektiv je 35 mm, što je bila glavna mjera. Mmm. Dalje.", stanke={3: 0.8, 9: 0.8, 10: 0.8})
    segs = _plan(tmp_path, w)["odsjecci"]
    assert [(s["tekst"], s["zadrzi"]) for s in segs] == [
        ("Objektiv je 35", True), ("mm, što je bila glavna mjera.", True), ("Mmm.", False), ("Dalje.", True)]
    assert "izbaci" not in segs[1]


def test_rucni_izbaci_mm_ne_odnese_jedinicu():
    # Claude u edit.json napiše "izbaci": ["mm"] za poluglas — „35 mm" u istom odsječku ostaje
    w = rijeci("mm imamo 35 mm objektiv")
    edit = {"odsjecci": [{"id": 1, "od": w[0]["s"], "do": w[-1]["e"], "tekst": "mm imamo 35 mm objektiv",
                          "zadrzi": True, "izbaci": ["mm"]}]}
    _, kept, _ = render.build_cuts(w, edit, {}, 30, w[-1]["e"] + 1.0)
    assert [t for _, t in kept] == ["imamo", "35", "mm", "objektiv"]
