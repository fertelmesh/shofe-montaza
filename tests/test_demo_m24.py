"""M24.4a: demo za pregled M24 (tests/make_demo_m24.py) — titl isječka iz epizode iz auta (FLEURS epizoda iz lanca
+ buka auta 10 dB, skup M24.3): samo Parakeet i nakon Claudea s oznakama `[whisper: …]`."""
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
import make_demo_m24 as D  # noqa: E402


@pytest.fixture(scope="module")
def d():
    return D.podaci()


def test_brojke_kao_m24_3(d):
    """ROADMAP M24.3: 11,4 → 1,9 / 3,1 s oznakama, 3,0 / 2,4 bez; ≤ 2 po isječku 9, 6 / 5, 7 od 10."""
    z = d["zbroj"]
    assert [z[n]["po_isjecku"] for n in ("prije", "oznake1", "oznake2", "bez3", "bez4")] == [11.4, 1.9, 3.1, 3.0, 2.4]
    assert [z[n]["do_cilja"] for n in ("prije", "oznake1", "oznake2", "bez3", "bez4")] == [0, 9, 6, 5, 7]
    o = d["oznake"]
    assert d["broj_oznaka"]["W"] == 18 and d["broj_oznaka"]["P"] == 5
    assert o["oznake1"]["W"]["whisper"] == 18 and all(o[n]["P"]["whisper"] == 0 for n in o)
    assert (o["bez3"]["W"]["whisper"], o["bez4"]["W"]["whisper"]) == (16, 17)


def test_primjer_a2(d):
    """A2: 11 → 1; oznake W (Bangladeša, zaleđa, videoigara) uzete, P (podpisao, izmjegljanje) ne."""
    p = d["primjeri"]["A2"]
    assert p["prije"]["krivih"] == 11 and p["sada"]["krivih"] == 1 and p["bez"] == [3, 2]
    uzeo, ostavio = D.ishodi_txt(p)
    assert uzeo == ["Bangladeša", "zaleđa", "videoigara"] and ostavio == ["potpisao", "iznajmljivanje"]
    sada = " ".join(w["t"] for w in p["sada"]["rijeci"])
    assert "Bangladeša i indijskog zaleđa." in sada and "videoigara." in sada
    krive = [w["t"] for w in p["sada"]["rijeci"] if w["krivo"]]
    assert krive == ["je"]                      # „već je više” — u referenci „već više”


def test_primjer_a6(d):
    p = d["primjeri"]["A6"]
    assert p["prije"]["krivih"] == 12 and p["sada"]["krivih"] == 2
    assert " ".join(w["t"] for w in p["sada"]["rijeci"]).startswith("Visoravan Giza ili nekropola u Gizi")


def test_titl_kao_render(d):
    """Riječi titla primjera = titl_isjecaka.titl (kako render složi isječak); vremena rastu, unutar trajanja."""
    import titl_isjecaka as ti
    s, isp = D.skup(), D.ispravci()
    for k, p in d["primjeri"].items():
        c = s["isjecci"][k]
        assert " ".join(w["t"] for w in p["prije"]["rijeci"]) == ti.titl(c, None, s["postavke"])
        assert " ".join(w["t"] for w in p["sada"]["rijeci"]) == ti.titl(c, isp[D.SADA][k], s["postavke"])
        for v in ("prije", "sada"):
            ws, T = p[v]["rijeci"], p[v]["trajanje"]
            assert all(a["s"] <= b["s"] for a, b in zip(ws, ws[1:])) and ws[-1]["e"] <= T + 0.05
            assert p[v]["crvenih"] <= p[v]["krivih"]


def test_rezovi_u_prozorima_zvuka(d):
    for k, p in d["primjeri"].items():
        od, do = D.PROZORI[k]
        for v in ("prije", "sada"):
            assert od <= p[v]["rezovi"][0]["od"] and p[v]["rezovi"][-1]["do"] <= do, (k, v)
        assert p["prije"]["rezovi"] == p["sada"]["rezovi"]       # Claude mijenja tekst, ne rezove


def test_oznake_html(d):
    h = D.oznake_html(d["primjeri"]["A2"])
    assert h.count("class='w'") == 3 and h.count("class='p'") == 2 and "#47" in h and "#52" in h


def test_ass_titl(tmp_path, d):
    p = d["primjeri"]["A2"]["prije"]
    t = D.ass_titl(tmp_path / "t.ass", p["rijeci"], p["trajanje"]).read_text(encoding="utf-8")
    assert t.count("Dialogue:") >= 5 and t.count("&H005B6BFF&") == p["crvenih"]   # crvena #ff6b5b u ASS-u


def _govor(tmp_path, ref, sekundi=960, sr=16000):
    g = tmp_path / "govor"
    g.mkdir()
    with wave.open(str(g / "govor.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(sekundi * sr) * 0.05) * 8000).astype("<i2").tobytes())
    (g / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return g


def _ref_iz_skupa():
    """Referenca u obliku FLEURS razgovora: rečenice isječaka primjera (tekst skupa) s vremenima unutar isječka."""
    s = D.skup()
    rec = []
    for k in D.PRIMJERI:
        c = s["isjecci"][k]
        rec.append({"t": c["referenca"], "s": c["od"] + 0.1, "e": c["do"] - 0.1, "govornik": "A"})
    rec.append({"t": "Rečenica daleko od primjera.", "s": 10.0, "e": 14.0, "govornik": "B"})
    return {"trajanje": 1500.0, "recenice": rec}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path, monkeypatch):
    """CI ispiše dva prozora i rečenice u njima; uvoz ih vrati i odbije drukčiju snimku."""
    g = _govor(tmp_path, _ref_iz_skupa())
    linije = []
    info = D.zvuk(g, tmp_path / "izlaz", ispis=lambda *a, **k: linije.append(" ".join(map(str, a))))
    assert len(info["recenice"]) == 2                       # rečenica daleko od primjera ne ide u log
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-20T18:20:00.0000000Z {x}" for x in linije), encoding="utf-8")
    monkeypatch.setattr(D, "FIX", tmp_path / "f")
    monkeypatch.setattr(D, "INFO", tmp_path / "f" / "zvuk.json")
    D.uvoz(log)
    for k in D.PROZORI:
        assert (tmp_path / "f" / f"{k}.opus").read_bytes() == (tmp_path / "izlaz" / f"{k}.opus").read_bytes()
    assert D.provjeri_istu_snimku(info)
    krivo = dict(info, recenice=[[a, b, "Posve drukčija rečenica druge snimke."] for a, b, _ in info["recenice"]])
    assert not D.provjeri_istu_snimku(krivo)


def test_workflow():
    t = (ROOT / ".github" / "workflows" / "demo_m24.yml").read_text(encoding="utf-8")
    s = (ROOT / ".github" / "workflows" / "slusatelj_isjecaka.yml").read_text(encoding="utf-8")
    # ista epizoda kao M24.1 (slusatelj_isjecaka.yml, ulaz minuta 25)
    assert "make_fleurs_razgovor.py govor/fleurs --minuta 25 --izvor fleurs_izvor --sjeme 7" in t
    assert "--izvor fleurs_izvor --sjeme 7" in s and "inputs.minuta || '25'" in s
    assert "--snr 10" in t and "make_demo_m24.py zvuk govor/fleurs_buka10" in t and "referenca-fleurs" in t


def test_zvuk_u_fixtures():
    """Zvuk iz CI-ja: ista epizoda kao skup M24.3 (rečenice reference), mali."""
    if not D.INFO.exists():
        pytest.skip("zvuk još nije uvezen")
    info = json.loads(D.INFO.read_text(encoding="utf-8"))
    assert D.provjeri_istu_snimku(info) and "CC BY 4.0" in info["izvor"]
    for k in D.PROZORI:
        assert D.zvuk_put(k).stat().st_size < 250_000


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    if "M24_titl_isjecka.mp4" not in t:
        pytest.skip("demo M24 još nije napravljen")
    assert "CC BY 4.0" in t and "make_demo_m24.py" in t and "FLEURS" in t and "DEMAND" in t
    assert "demo M23" in t and "#313" in t
    for ime in ("M24_titl_isjecka.mp4", "M24_titl_isjecka.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime
