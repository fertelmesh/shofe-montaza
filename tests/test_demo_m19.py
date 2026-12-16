"""M19.3a: demo za pregled M19 (tests/make_demo_m19.py) — govornik i tekst u buci auta prije i sada."""
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_demo_m19 as D  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


def _sastanak(n=500, sjeme=5):
    random.seed(sjeme)
    rijeci, t = [], 1.0
    rijec = "so I think we should start with the remote control design and then the budget".split()
    while len(rijeci) < n:
        g = random.choice("ABCD")
        k = random.randint(3, 12)
        for i in range(k):
            d = random.uniform(0.2, 0.4)
            rijeci.append(_r(random.choice(rijec) + ("." if i == k - 1 else ""), round(t, 3), round(t + d, 3), g))
            t += d + 0.05
        t += random.choice([0.1, 0.3, 0.8, 1.2])
    import mjerenje_govornika as mg
    ods = [dict(o, govornik="G" + o["govornik"]) for o in mg.odsjecci_reference(rijeci)]
    return rijeci, ods, t + 1


def _verzije(rijeci, ods):
    """„sada” napiše sve riječi i zna govornike; „prije” napiše svaku drugu riječ govornika A ne napiše, a A i B
    su jedan govornik (kao gubitak tihog u buci)."""
    sada_asr = [{"w": " " + r["t"], "s": r["s"], "e": r["e"]} for r in rijeci]
    prije_asr = [{"w": " " + r["t"], "s": r["s"], "e": r["e"]} for i, r in enumerate(rijeci)
                 if not (r["govornik"] == "A" and i % 2)]
    prije_ods = [dict(o, govornik="GB" if o["govornik"] == "GA" else o["govornik"]) for o in ods]
    return {"prije": (prije_asr, prije_ods), "sada": (sada_asr, ods)}


def test_prije_bez_zadanih_prekidaca():
    assert set(D.VERZIJE) == {"prije", "sada"} and D.ENV["sada"] == {}
    p = D.ENV["prije"]
    assert p["SHOFE_GOVORNICI_PRIPREMA"] == "0" and p["SHOFE_GOVORNICI_DOPUNA"] == "0"
    assert p["SHOFE_PREPOZNAVANJE_BUKA"] == "0" and p["SHOFE_GOVORNICI_GRUPIRANJE"] == "staro"
    assert p["SHOFE_GOVORNICI_RAZLICITI"] == "0"
    # prekidači postoje u proizvodu
    src = "".join((ROOT / "shofe-montaza" / "scripts" / f).read_text(encoding="utf-8")
                  for f in ("govornici.py", "transcribe.py"))
    for k in p:
        assert k in src, k


def test_ocjena_napisano_govornik_mijesani():
    rijeci, ods, _ = _sastanak(300)
    v = _verzije(rijeci, ods)
    o = {k: D.ocjena(rijeci, a, s) for k, (a, s) in v.items()}
    assert o["sada"]["napisano"] == o["sada"]["rijeci"] and o["sada"]["mijesanih"] == 0
    assert o["sada"]["tocan_govornik"] == o["sada"]["rijeci_svih"]
    assert o["prije"]["napisano"] < o["sada"]["napisano"]
    assert o["prije"]["tocan_govornik"] < o["sada"]["tocan_govornik"]
    assert o["prije"]["mijesanih"] > 0
    assert D.bodovi(o) > 0


def test_izaberi_i_izrezi():
    rijeci, ods, _ = _sastanak(600)
    v = _verzije(rijeci, ods)
    ver = {k: {"asr": a, "odsjecci": s, "mapa": D.mapa_govornika(rijeci, s)} for k, (a, s) in v.items()}
    iz = D.izaberi(rijeci, ver, duljina=35)
    assert 28 <= iz["do"] - iz["od"] <= 42 and iz["bodova"] > 0
    rw, aw, so = D.izrezi(rijeci, v["sada"][0], ods, iz["od"], iz["do"])
    assert len({r["govornik"] for r in rw}) >= 3 and min(w["s"] for w in aw) >= 0
    assert all(not w["t"].startswith(" ") for w in aw)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path):
    rijeci, ods, T = _sastanak(400)
    ami = tmp_path / "ami"
    ami.mkdir()
    (ami / "referenca.json").write_text(json.dumps({"trajanje": T, "rijeci": rijeci}), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={T:.2f}", "-ar", "16000",
                    "-ac", "1", str(ami / "govor.wav")], check=True)
    rad = tmp_path / "rad"
    for k, (a, s) in _verzije(rijeci, ods).items():
        (rad / k).mkdir(parents=True)
        (rad / k / "transcript.json").write_text(json.dumps({"words": a}), encoding="utf-8")
        (rad / k / "govornici.json").write_text(json.dumps({"odsjecci": s}), encoding="utf-8")
    redci = []
    d = D.zvuk(ami, rad, tmp_path / "izlaz", minuta=T / 60,
               ispis=lambda *a, **k: redci.append("2026-12-16T04:00:00.0000000Z " + " ".join(map(str, a))))
    (tmp_path / "log.txt").write_text("\n".join(redci), encoding="utf-8")
    z, p = D.uvoz(tmp_path / "log.txt", tmp_path / "f" / "r.opus", tmp_path / "f" / "r.json.gz")
    assert z.read_bytes() == (tmp_path / "izlaz" / "razgovor.opus").read_bytes()
    u = D.ucitaj(p)
    assert u["rijeci"] == d["rijeci"] and u["sastanak"] == "EN2002a" and "DEMAND" in u["izvor"]
    assert u["ukupno"]["sada"]["napisano"] > u["ukupno"]["prije"]["napisano"]
    assert set(u["prije"]) >= {"asr", "odsjecci", "mapa"} and u["env_prije"] == D.PRIJE
    assert len(u["cijeli"]["rijeci"]) == len(rijeci)


def test_workflow():
    t = (ROOT / ".github" / "workflows" / "demo_m19.yml").read_text(encoding="utf-8")
    assert "make_demo_m19.py pokreni" in t and "make_demo_m19.py zvuk" in t and "--broj 4" in t
    assert "--snr 10 --buka demand" in t and "EN2002a" in t


@pytest.mark.skipif(not D.PODACI.exists(), reason="podaci demoa još nisu uvezeni")
def test_podaci_demoa():
    d = D.ucitaj()
    assert d["sastanak"] == "EN2002a" and "CC BY 4.0" in d["izvor"] and "DEMAND" in d["izvor"]
    assert 25 < d["trajanje"] < 50 and D.ZVUK.stat().st_size < 400_000
    assert len({r["govornik"] for r in d["rijeci"]}) >= 3
    for v in D.VERZIJE:
        assert d[v]["asr"] and d[v]["odsjecci"] and d["ukupno"][v]["rijeci"] > 500
    # titl i trake iz podataka (kao video)
    assert D.cues_verzije(d, "sada") and "--BROJ 4" in D.trake(d, "sada")[0]


def test_readme_demoa():
    import make_demo_m2 as M2
    t = (M2.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M19_buka_auta.mp4" in t and "CC BY 4.0" in t and "make_demo_m19.py" in t and "DEMAND" in t
    assert "demo M18" in t
    for ime in ("M19_buka_auta.mp4", "M19_buka_auta.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime
