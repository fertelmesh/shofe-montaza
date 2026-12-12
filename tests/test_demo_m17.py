"""M17.4: demo za pregled M17 (tests/make_demo_m17.py) — poluglasovi i titl na pravom spontanom govoru."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m17 as D  # noqa: E402


@pytest.fixture(scope="module")
def podaci():
    return D.ucitaj()


def test_podaci_govora(podaci):
    assert podaci["govor"] == D.GOVOR_ID and 45 < podaci["trajanje"] < 50
    assert len(podaci["poluglasovi"]) == 6
    assert all(0 <= p["s"] < p["e"] <= podaci["trajanje"] for p in podaci["poluglasovi"])
    assert "CC BY-SA 4.0" in podaci["izvor"]
    assert D.ZVUK.exists() and D.ZVUK.stat().st_size < 500_000


def test_montaza_prije_mali_veliki(podaci):
    # isti plan bez `poluglasovi` = Shofe 0.99.28: svih 6 „eee” se čuje; mali ostavi 1, veliki 0
    pr, ma, ve = (D.montaza(podaci, v) for v in ("prije", "mali", "veliki"))
    assert (len(pr["cuje"]), len(ma["cuje"]), len(ve["cuje"])) == (6, 1, 0)
    assert pr["rezano"] == 0 and ve["rezano"] == 6
    assert ve["trajanje"] < ma["trajanje"] < pr["trajanje"] < podaci["trajanje"]
    # oznaka u vremenu videa leži unutar zadržanog komada
    for c in pr["cuje"]:
        assert any(k["o"] - 1e-3 <= c["s"] and c["e"] <= k["o"] + k["b"] - k["a"] + 1e-3 for k in pr["cuts"])


def test_zbirne_brojke_kao_mjerenje(podaci):
    zb = podaci["zbirno"]
    assert zb["reel-prije"]["cuje_se"] > zb["reel-mali"]["cuje_se"] > zb["reel-veliki"]["cuje_se"]
    assert zb["dugo-prije"]["cuje_se"] > zb["dugo-mali"]["cuje_se"] > zb["dugo-kaskada"]["cuje_se"]
    assert all(v["poluglasova"] == 64 and v["pokvarenih"] == 0 for v in zb.values())


def test_izrezi_kao_render():
    x = np.ones(48000, np.float32)
    y = D.izrezi(x, [{"a": 0.0, "b": 0.25, "o": 0.0}, {"a": 0.5, "b": 1.0, "o": 0.25}], sr=48000)
    assert len(y) == 12000 + 24000
    assert y[0] == 0 and y[11999] == 0 and y[12000] == 0 and abs(y[6000] - 1) < 1e-6


def test_odsjecci_u_videu_i_ispravci():
    cuts = [{"a": 0.0, "b": 2.0, "o": 0.0}, {"a": 3.0, "b": 5.0, "o": 2.0}]
    ods = [{"id": 1, "od": 0.0, "do": 1.5, "tekst": "a b"}, {"id": 2, "od": 1.8, "do": 4.0, "tekst": "c d"},
           {"id": 3, "od": 5.5, "do": 6.0, "tekst": "van"}, {"id": 4, "od": 0, "do": 1, "tekst": "x", "zadrzi": False}]
    r = D.odsjecci_u_videu(ods, cuts, {"2": "c e"})
    assert r == [(0.0, 1.5, "a b"), (1.8, 3.0, "c e")]
    assert D.oznake_ispravaka(ods, {"2": "c e"}) == {"2": {"e"}}


def test_promjene_claudea(podaci):
    pr = D.promjene_claudea(podaci["titl"])
    par = {(p["prije"], p["poslije"]): p["ocjena"] for p in pr}
    assert par[("Zahvaljam", "Zahvaljujem")] == "ispravljeno"
    assert par[("zasijeda", "zasjeda")] == "ispravljeno"
    assert par[("dostupno", "dostupan")] == "drukcije"       # govornik je rekao „dostupno”
    oc = D.ocjene_titla(podaci["titl"])
    assert oc["poslije"] < oc["prije"]


def test_uvoz_iz_loga(tmp_path):
    b = bytes(range(256)) * 3
    import base64
    t = base64.b64encode(b).decode()
    log = "\n".join(["2026-12-12T22:16:12.9Z neki redak", "2026-12-12T22:16:13.0Z " + D.ZVUK_OD]
                    + [f"2026-12-12T22:16:13.1Z {t[i:i + 76]}" for i in range(0, len(t), 76)]
                    + ["2026-12-12T22:16:13.2Z " + D.ZVUK_DO])
    (tmp_path / "log.txt").write_text(log, encoding="utf-8")
    out = D.uvoz(tmp_path / "log.txt", tmp_path / "z.opus")
    assert out.read_bytes() == b


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg")
def test_zvuk_govora(tmp_path):
    import json
    import subprocess
    g = tmp_path / "govor"
    g.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=6", "-ar", "16000",
                    str(g / "govor.wav")], check=True)
    (g / "referenca.json").write_text(json.dumps({"trajanje": 6.0, "govori": [
        {"id": "drugi", "s": 0.5, "e": 1.0}, {"id": D.GOVOR_ID, "s": 2.0, "e": 4.0, "tekst": "x"}]}),
        encoding="utf-8")
    redci = []
    r = D.zvuk(g, tmp_path / "izlaz", ispis=lambda *a, **k: redci.append(" ".join(map(str, a))))
    assert (r["od"], r["do"]) == (1.7, 4.3)
    assert D.ZVUK_OD in redci and D.ZVUK_DO in redci
    (tmp_path / "log.txt").write_text("\n".join(redci), encoding="utf-8")
    assert D.uvoz(tmp_path / "log.txt", tmp_path / "z.opus").read_bytes() == r["datoteka"].read_bytes()


def test_demo_datoteke():
    import make_demo_m2 as M2
    for ime in ("M17_poluglasovi.mp4", "M17_poluglasovi.png"):
        p = M2.DEMO / ime
        assert p.exists() and p.stat().st_size / 1e6 <= M2.MAX_MB, ime
    readme = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M17_poluglasovi.mp4" in readme and "make_demo_m17.py" in readme and "CC BY-SA 4.0" in readme
