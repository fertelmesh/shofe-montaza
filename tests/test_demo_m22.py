"""M22.4a: demo za pregled M22 (tests/make_demo_m22.py) — isti reel iz auta prije M22 i sada: YouTube izmišljotina
u titlu i propušten ponovljeni pokušaj (isto_reel1, misao 8, paket M21.4b)."""
import json
import os
import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m22 as D  # noqa: E402


@pytest.fixture(scope="module")
def d():
    return D.podaci()


def test_prije_pokusaj_i_izmisljotina(d):
    """Prije M22 (obrada 0.99.70): misao 8 dvaput u videu (pokušaj „U dorači srednjeg reda Sačin Tendulkar i
    Rahul”) i 4 riječi YouTube fraze u titlu; Shofe na cijelom reelu izbaci 9 od 10 pokušaja."""
    p = d["prije"]
    assert p["ocjena"]["pokusaja"] >= 1 and p["ocjena"]["rijeci_pokusaja"] >= 8
    assert p["izmisljenih"] == 4
    assert any("Hvala što pratite" in o["tekst"] for o in p["odsjecci"])
    assert p["reel"]["izbaceno"] == 9 and p["reel"]["krivo"] == 0
    assert [u["izbacen"] for u in p["misao"] if u["uloga"] == "pokusaj"] == [False]


def test_sada_jednom_bez_izmisljotine(d):
    """Sada: misao 8 jednom, 0 riječi fraze, riječi drugog slušatelja na tom mjestu; reel 10 / 10, krivo 0, WER
    zadržanog manji, video kraći."""
    p, s = d["prije"], d["sada"]
    assert s["ocjena"]["pokusaja"] == 0 and s["izmisljenih"] == 0
    assert not any("pratite" in o["tekst"].lower() for o in s["odsjecci"])
    assert any("rachul" in o["tekst"] for o in s["odsjecci"])
    assert s["reel"]["izbaceno"] == 10 and s["reel"]["krivo"] == 0 and s["reel"]["okrnjeno"] == 0
    assert s["reel"]["wer_zadrzano"] < p["reel"]["wer_zadrzano"]
    assert s["ocjena"]["trajanje"] < p["ocjena"]["trajanje"] - 4
    assert all(u["izbacen"] for u in s["misao"] if u["uloga"] == "pokusaj")


def test_ispis_za_claudea(d):
    """Kartica 1 = Shofeov popis za Claudea: prije fraza u zadržanom odsječku, sada „čuo samo Parakeet” na istom
    mjestu i pokušaj označen X."""
    pr, sa = "\n".join(d["prije"]["ispis"]), "\n".join(d["sada"]["ispis"])
    assert "kanal i Hvala što pratite igrali" in pr and "pratite" not in sa
    assert "[čuo samo Parakeet: „kendu car i rachul da”]" in sa
    assert any(r.lstrip().startswith("X #29") and "Tendulkar" in r for r in d["sada"]["ispis"])
    h = D._isp_html(d["prije"]["ispis"])
    assert "<span class='los'>kanal i Hvala što pratite</span>" in h or "<span class='los'>Hvala što pratite" in h
    assert "[Parakeet:" not in D._isp_html(d["sada"]["ispis"])


def test_boje_i_okolina(d):
    for v in D.VERZIJE:
        for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
            assert [w for w, _ in ws] == o["tekst"].split()
    assert d["referenca"].startswith("Civilizacija je") and "Rahul Dravid igrali su dobro" in d["referenca"]
    # okolina „prije” se vrati
    assert "SHOFE_DRUGI_POKUSAJI" not in os.environ and "SHOFE_DRUGI_IZMISLJOTINE" not in os.environ


def test_uloge_po_izgovorenom():
    """Pokušaj se prepozna po IZGOVORENOM tekstu zadržanog uzimanja (ne whisperovu) — i samo kad se od tog
    uzimanja dovoljno čuje; početak riječi iz pokušaja koji se ne ponavlja („U dorači” + „srednjeg reda …”) nije
    pokušaj."""
    uz = [{"s": 0.0, "e": 4.0, "uloga": "pokusaj", "misao": 1, "t": ""},
          {"s": 5.0, "e": 12.0, "uloga": "zadrzi", "misao": 1, "t": "Udarači srednjeg reda Sachin Tendulkar igrali"}]
    ods = [{"od": 0.5, "do": 3.8, "tekst": "U dorači srednjeg reda Sačin Tendulkar"},
           {"od": 6.0, "do": 11.0, "tekst": "kanal i Hvala što pratite igrali"}]
    assert [o["uloga"] for o in D.uloge([dict(x) for x in ods], uz)] == ["pokusaj", "zadrzi"]
    kratko = [dict(ods[0]), dict(ods[1], od=10.0)]
    assert [o["uloga"] for o in D.uloge(kratko, uz)] == ["zadrzi", "zadrzi"]
    pocetak = [dict(ods[0], do=1.0, tekst="U dorači"), dict(ods[1], tekst="srednjeg reda Sachin igrali")]
    assert [o["uloga"] for o in D.uloge(pocetak, uz)] == ["zadrzi", "zadrzi"]


def test_isjecak_ne_reze_odsjecak(d):
    """Rubovi isječka su u stanci: nijedan zadržani odsječak ne prelazi OD / DO."""
    import mjerenje_naredbi as mn
    for v in D.VERZIJE:
        assert all(D.OD <= o["od"] and o["do"] <= D.DO for o in d[v]["odsjecci"])
    uz = D.uzimanja()
    assert not any(u["s"] < t < u["e"] for u in uz for t in (D.OD, D.DO))
    assert D.ZVUK_OD <= D.OD < D.DO <= D.ZVUK_DO
    assert mn  # paket i plan.py su pravi (mjerenje_naredbi._radovi)


def _reel(tmp_path, uz, sekundi=8):
    reel = tmp_path / "reel1"
    reel.mkdir()
    sr = 16000
    with wave.open(str(reel / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(sekundi * sr) * 0.05) * 8000).astype("<i2").tobytes())
    (reel / "referenca.json").write_text(json.dumps({"trajanje": float(sekundi), "sjeme": 30, "uzimanja": uz}),
                                         encoding="utf-8")
    return reel


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path):
    """CI ispiše isječak i vremena uzimanja; uvoz ih vrati i odbije drukčiji reel."""
    uz = D.uzimanja()
    reel = _reel(tmp_path, uz)
    linije = []
    info = D.zvuk(reel, tmp_path / "izlaz", od=2.0, do=6.0, ispis=lambda *a, **k: linije.append(" ".join(map(str, a))))
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-19T08:20:00.0000000Z {x}" for x in linije), encoding="utf-8")
    f = tmp_path / "f"
    z, i = D.uvoz(log, f / "r.opus", f / "r.json")
    assert Path(z).read_bytes() == (tmp_path / "izlaz" / "reel_buka.opus").read_bytes()
    assert json.loads(Path(i).read_text(encoding="utf-8"))["uzimanja"] == info["uzimanja"]
    assert not D.provjeri_isti_reel(dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO, uzimanja=[[1.0, 2.0, "zadrzi", 1]]))[0]
    assert D.provjeri_isti_reel(dict(info, od=D.ZVUK_OD, do=D.ZVUK_DO,
                                     uzimanja=D.M20.uzimanja_u_prozoru({"uzimanja": uz}, D.ZVUK_OD, D.ZVUK_DO)))[0]


def test_workflow():
    t = (ROOT / ".github" / "workflows" / "demo_m22.yml").read_text(encoding="utf-8")
    assert "make_pokusaji.py isto --reelova 1 --minuta 3 --izvor fleurs_izvor --isto-citanje --sjeme 29" in t
    assert "--snr 10" in t and "make_demo_m22.py zvuk buka/isto/reel1" in t


def test_zvuk_u_fixtures():
    """Zvuk isječka iz CI-ja: isti reel kao paket M21.4b (vremena uzimanja), pokriva isječak."""
    if not D.ZVUK.exists():
        pytest.skip("zvuk još nije uvezen")
    info = json.loads(D.INFO.read_text(encoding="utf-8"))
    assert D.provjeri_isti_reel(info)[0]
    assert info["od"] <= D.OD and info["do"] >= D.DO and D.ZVUK.stat().st_size < 400_000


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    if "M22_auto.mp4" not in t:
        pytest.skip("demo M22 još nije napravljen")
    assert "CC BY 4.0" in t and "make_demo_m22.py" in t and "FLEURS" in t and "DEMAND" in t
    assert "demo M21" in t and "#292" in t
    for ime in ("M22_auto.mp4", "M22_auto.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime
