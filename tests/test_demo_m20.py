"""M20.4a: demo za pregled M20 (tests/make_demo_m20.py) — reel iz auta prije i sada (pokušaji, titl nakon Claudea)."""
import json
import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m20 as D  # noqa: E402


def test_podaci_iz_fixtures():
    """Isječak reela 1: prije M20 je „Profesorica …” s dva pokušaja u videu, sada nijedan; manje krivih riječi."""
    d = D.podaci()
    p, s = d["prije"]["ocjena"], d["sada"]["ocjena"]
    assert p["pokusaja"] == 2 and p["rijeci_pokusaja"] == 16
    assert s["pokusaja"] == 0 and s["rijeci_pokusaja"] == 0
    assert s["trajanje"] < p["trajanje"]
    assert s["krivih"] < p["krivih"]
    pok = [o["tekst"] for o in d["prije"]["odsjecci"] if o["uloga"] == "pokusaj"]
    assert pok[0].startswith("Profesorica Pamela Ferguson")
    # referenca isječka: misli 7, 8, 9 (bez misli 6 koja završava na rubu)
    assert d["referenca"].startswith("Prekid spavanja") and "arhipelagima" in d["referenca"][-15:]
    # svaka riječ titla ima boju, broj riječi = broj riječi Claudeova teksta
    for v in D.VERZIJE:
        for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
            assert [w for w, _ in ws] == o["tekst"].split()
            assert {b for _, b in ws} <= {D.BIJELA, D.CRVENA, D.NARANCASTA}


def test_pokusaj_bez_ponavljanja_nije_pokusaj():
    """Riječ iz vremena pokušaja koja se u zadržanom uzimanju ne ponovi (dio iste rečenice) nije „dvaput u videu”."""
    uz = [{"s": 0, "e": 3, "uloga": "pokusaj", "misao": 1}, {"s": 4, "e": 10, "uloga": "zadrzi", "misao": 1}]
    ods = [{"od": 0.5, "do": 2, "tekst": "Prekid spavanja"}, {"od": 6, "do": 10, "tekst": "je postupak buđenja"}]
    assert [o["uloga"] for o in D.uloge(ods, uz)] == ["zadrzi", "zadrzi"]
    ods = [{"od": 0.5, "do": 2, "tekst": "Prekid spavanja"}, {"od": 4, "do": 10, "tekst": "Prekid spavanja je"}]
    assert [o["uloga"] for o in D.uloge(ods, uz)] == ["pokusaj", "zadrzi"]


def test_oboji_jednakovrijedno():
    """„10 do 60” = „(10 – 60”, „i tako dalje” = „itd.” — nije crveno; druga riječ jest."""
    ods = [{"od": 0, "do": 3, "tekst": "nešto poslije 10 do 60 minuta. i tako dalje brodom", "uloga": "zadrzi"}]
    boje, oc = D.oboji(ods, "nešto poslije (10 – 60 minuta) itd. broda")
    assert [w for w, b in boje[0] if b == D.CRVENA] == ["brodom"]
    assert oc["krivih"] == 1 and oc["ispustenih"] == 0


def test_izraz_glave_preskace_izrezano():
    ods = [{"od": 100.0, "do": 102.0}, {"od": 110.0, "do": 115.0}]
    izraz = D.izraz_glave(ods, x0=0, w=580, od=96.0, do=154.0)
    k = 580 / 58.0
    assert _ev(izraz, 0.0) == pytest.approx(k * 4)
    assert _ev(izraz, 1.0) == pytest.approx(k * 5)
    assert _ev(izraz, 2.5) == pytest.approx(k * 14.5)        # drugi odsječak počinje na 110 s izvora


def _ev(izraz, t):
    """Mali tumač ffmpegova if(lt(t,a),x,y) za test."""
    if not izraz.startswith("if(lt(t,"):
        return eval(izraz.replace("t", repr(t)), {})
    uvjet, ostalo = izraz[len("if(lt(t,"):].split("),", 1)
    dub = 0
    for i, c in enumerate(ostalo):
        dub += (c == "(") - (c == ")")
        if c == "," and dub == 0:
            break
    lijevo, desno = ostalo[:i], ostalo[i + 1:-1]
    return _ev(lijevo if t < float(uvjet) else desno, t)


def test_mnozina():
    assert [D.mnozina(n, "kriva riječ", "krive riječi", "krivih riječi") for n in (1, 2, 4, 5, 11, 12, 21, 22)] \
        == ["kriva riječ", "krive riječi", "krive riječi", "krivih riječi", "krivih riječi", "krivih riječi",
            "kriva riječ", "krive riječi"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path, capsys):
    """CI ispiše isječak i vremena uzimanja; uvoz ih vrati i odbije reel koji nije isti kao u paketu."""
    reel = tmp_path / "reel1"
    reel.mkdir()
    sr = 16000
    with wave.open(str(reel / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(8 * sr) * 0.05) * 8000).astype("<i2").tobytes())
    uz = D.uzimanja()
    (reel / "referenca.json").write_text(json.dumps({"trajanje": 8.0, "sjeme": 12, "uzimanja": uz}), encoding="utf-8")
    linije = []
    info = D.zvuk(reel, tmp_path / "izlaz", od=2.0, do=6.0, ispis=lambda *a, **k: linije.append(" ".join(map(str, a))))
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-17T04:20:00.0000000Z {x}" for x in linije), encoding="utf-8")
    # prozor 2–6 s nema uzimanja ni u CI-ju ni u paketu → isto; zvuk se vrati bajt po bajt
    z, i = D.uvoz(log, tmp_path / "f" / "r.opus", tmp_path / "f" / "r.json")
    assert Path(z).read_bytes() == (tmp_path / "izlaz" / "reel_buka.opus").read_bytes()
    assert json.loads(Path(i).read_text(encoding="utf-8"))["uzimanja"] == info["uzimanja"]
    # drukčiji reel → odbijen
    lose = dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO, uzimanja=[[1.0, 2.0, "zadrzi", 1]])
    assert not D.provjeri_isti_reel(lose)[0]
    assert D.provjeri_isti_reel(dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO,
                                     uzimanja=D.uzimanja_u_prozoru({"uzimanja": uz})))[0]


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M20_auto.mp4" in t and "CC BY 4.0" in t and "make_demo_m20.py" in t and "FLEURS" in t and "DEMAND" in t
    assert "demo M19" in t
    for ime in ("M20_auto.mp4", "M20_auto.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime


def test_zvuk_u_fixtures():
    """Zvuk isječka iz CI-ja: isti reel kao paket (vremena uzimanja), pokriva isječak demoa."""
    if not D.ZVUK.exists():
        pytest.skip("zvuk još nije uvezen")
    info = json.loads(D.INFO.read_text(encoding="utf-8"))
    assert D.provjeri_isti_reel(info)[0]
    assert info["od"] <= D.OD and info["do"] >= D.DO and D.ZVUK.stat().st_size < 400_000
