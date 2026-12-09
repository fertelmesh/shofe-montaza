"""M14.2b: demo za pregled M14 (tests/make_demo_m14.py) — epizoda iz tri kamere u autu."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import make_demo_m14 as D  # noqa: E402


def test_fmt_i_broj():
    assert D.fmt(65.43) == "1:05,4"
    assert D.fmt(5.0, 2) == "0:05,00"
    assert D.broj(-23.4) == "−23,4"
    assert D.broj(1.0, 0) == "1"


def test_opis_kamere():
    assert "široka" in D.opis_kamere("GOPR0001.MP4")
    assert "Ivan" in D.opis_kamere("VID_ivan.mp4")
    assert D.opis_kamere("X.MP4") == "X.MP4"


def _proj(tmp_path, kadrovi, pomak=(-23.4, 27.9)):
    import json
    proj = tmp_path / "projekt"
    proj.mkdir()
    izv = [{"ime": "ZOOM.WAV", "vrsta": "zvuk", "pomak": 0.0, "brzina": 1.0}]
    for i, p in enumerate(pomak):
        izv.append({"ime": f"K{i}.MP4", "datoteka": str(tmp_path / f"K{i}.MP4"), "vrsta": "video", "pomak": p + 0.001,
                    "brzina": 1.0001, "drift_ppm": 100.0})
    (proj / "sinkro.json").write_text(json.dumps({"izvori": izv}), encoding="utf-8")
    (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.0, "kadrovi": kadrovi}), encoding="utf-8")
    return proj


def test_sinkro_linije_usporede_s_istinom(tmp_path):
    proj = _proj(tmp_path, [])
    ref = {"kamere": {"K0.MP4": {"pomak": -23.4, "ppm": 100.0}, "K1.MP4": {"pomak": 27.9, "ppm": 100.0}}}
    lin = D.sinkro_linije(ref, proj)
    assert len(lin) == 2 and "K0.MP4" in lin[0]
    assert "prije diktafona 23,40 s" in lin[0] and "nakon diktafona 27,90 s" in lin[1]
    assert "razlika 1 ms" in lin[0]          # izračunato − stvarno = 1 ms


def test_razgovor_prozor_bira_izmjene(tmp_path):
    kad = [{"od": 0.0, "do": 40.0, "kamera": "K0.MP4"}]
    # od 40 s: izmjene krupnih kadrova svake 3 s
    t = 40.0
    while t < 70.0:
        kad.append({"od": t, "do": t + 3.0, "kamera": "K1.MP4" if int(t) % 2 else "K2.MP4"})
        t += 3.0
    kad.append({"od": 70.0, "do": 200.0, "kamera": "K0.MP4"})
    proj = _proj(tmp_path, kad)
    od, do = D.razgovor_prozor(proj, {"trajanje": 200.0, "pjesma": {"od": 120.0}})
    assert 39.0 <= od <= 56.0 and do - od == 15.0


def test_razgovor_prozor_samo_dok_snimaju_sve_kamere(tmp_path):
    import json
    kad = [{"od": float(t), "do": t + 3.0, "kamera": f"K{t % 2}.MP4"} for t in range(0, 120, 3)]
    proj = _proj(tmp_path, kad)
    sk = json.loads((proj / "sinkro.json").read_text(encoding="utf-8"))
    sk["izvori"][2]["od"] = 27.9                      # druga kamera krenula 27,9 s nakon diktafona
    (proj / "sinkro.json").write_text(json.dumps(sk), encoding="utf-8")
    od, _ = D.razgovor_prozor(proj, {"trajanje": 200.0, "pjesma": {"od": 120.0}})
    assert od >= 28.9


def test_ci_brojke_s_pravog_govora():
    assert D.CI_MJERENJA and all(c["redci"] for c in D.CI_MJERENJA)
    tekst = " ".join(r for c in D.CI_MJERENJA for r in c["redci"])
    assert "slika − zvuk" in tekst and "sinkro" in tekst


def test_demo_datoteke():
    for ime in ("M14_auto.mp4", "M14_auto.png"):
        p = D.DEMO / ime
        assert p.exists() and p.stat().st_size / 1e6 <= D.M2.MAX_MB, ime
    readme = (D.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M14_auto.mp4" in readme and "make_demo_m14.py" in readme
    assert not list(D.DEMO.glob("M13_*"))
