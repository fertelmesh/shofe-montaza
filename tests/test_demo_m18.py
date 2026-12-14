"""M18.5: demo za pregled M18 (tests/make_demo_m18.py) — titl po govorniku na pravom razgovoru (AMI)."""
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
import make_demo_m18 as D  # noqa: E402
import titlovi  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


# A pita, B odgovori; A priča dalje, C potvrdi „Yeah.” usred A-ove rečenice
RAZGOVOR = [
    _r("Is", 0.0, 0.2, "A"), _r("that", 0.25, 0.45, "A"), _r("true?", 0.5, 0.8, "A"),
    _r("It", 0.95, 1.1, "B"), _r("is.", 1.15, 1.4, "B"),
    _r("I", 1.6, 1.7, "A"), _r("think", 1.75, 2.0, "A"), _r("the", 2.05, 2.15, "A"),
    _r("Yeah.", 2.2, 2.45, "C"),
    _r("budget", 2.5, 2.9, "A"), _r("is", 2.95, 3.05, "A"), _r("fine.", 3.1, 3.5, "A"),
]
ODSJECCI = [{"od": 0.0, "do": 0.8, "govornik": "G1"}, {"od": 0.95, "do": 1.4, "govornik": "G2"},
            {"od": 1.6, "do": 3.5, "govornik": "G1"}, {"od": 2.2, "do": 2.45, "govornik": "G3"}]


def test_prije_bez_govornika_sada_po_govorniku():
    pr = D.ocjena(RAZGOVOR, ODSJECCI, "prije")
    sa = D.ocjena(RAZGOVOR, ODSJECCI, "sada")
    assert pr["mijesanih"] >= 1 and pr["izostavljeno"] == []
    assert sa["mijesanih"] == 0 and sa["tudih_rijeci"] == 0
    assert [x["t"] for x in sa["izostavljeno"]] == ["Yeah."]
    # pitanje i kratak odgovor = jedan titl s crticom
    assert sa["s_crticom"] == 1
    assert D.mapa_govornika(RAZGOVOR, ODSJECCI) == {"G1": "A", "G2": "B", "G3": "C"}


def test_retci_i_vrijeme_kao_proizvod():
    """Retci s riječima daju isti tekst i isto vrijeme kao titlovi.make_cues (SRT proizvoda)."""
    import govornici
    ws = govornici.assign_words(D._rijeci(RAZGOVOR), ODSJECCI)
    T = 4.0
    moje = D.cues(titlovi.group_words(ws, "izostavi"), T)
    proizvod = titlovi.make_cues(ws, T)
    assert len(moje) == len(proizvod)
    for a, b in zip(moje, proizvod):
        assert (a["od"], a["do"]) == (b["od"], b["do"])
        assert [p + " ".join(w["t"] for w in r) for p, r in a["retci"]] == b["retci"]


def test_ass_po_stvarnom_govorniku(tmp_path):
    cs = D.cues(D.skupine(RAZGOVOR, ODSJECCI, "sada"), 4.0)
    boje = {"A": "#f4a259", "B": "#5fb3f9", "C": "#7bd389"}
    txt = D.ass_titl(tmp_path / "t.ass", cs, boje).read_text(encoding="utf-8")
    assert D.ass_boja("#f4a259") == "&H0059A2F4&"
    assert "{\\c&H0059A2F4&}Is" in txt and "{\\c&H00F9B35F&}It" in txt
    assert "\\N{\\c&HFFFFFF&}- " in txt and "Yeah" not in txt


def _sastanak(n=500, sjeme=3):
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
            if random.random() < 0.1 and i < k - 2:
                h = random.choice([x for x in "ABCD" if x != g])
                rijeci.append(_r("Yeah.", round(t - 0.2, 3), round(t + 0.2, 3), h))
        t += random.choice([0.1, 0.3, 0.8, 1.2])
    rijeci.sort(key=lambda r: r["s"])
    import mjerenje_govornika as mg
    ods = [dict(o, govornik="G" + o["govornik"]) for o in mg.odsjecci_reference(rijeci)]
    return rijeci, ods, t + 1


def test_izaberi_tisina_i_tri_govornika():
    rijeci, ods, _ = _sastanak()
    iz = D.izaberi(rijeci, ods, duljina=40)
    assert 32 <= iz["do"] - iz["od"] <= 48
    # granice u tišini: nitko ne govori STANKA s prije početka ni poslije kraja
    for r in rijeci:
        assert not (iz["od"] - D.STANKA < r["e"] <= iz["od"] - 1e-6)
        assert not (iz["do"] + 1e-6 <= r["s"] < iz["do"] + D.STANKA)
    rw, _ = D.izrezi_podatke(rijeci, ods, iz["od"], iz["do"])
    assert len({r["govornik"] for r in rw}) >= 3 and min(r["s"] for r in rw) >= 0
    assert iz["prije"]["mijesanih"] > iz["sada"]["mijesanih"]
    assert iz["mapa"] == {"GA": "A", "GB": "B", "GC": "C", "GD": "D"}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_zvuk_i_uvoz(tmp_path):
    rijeci, ods, T = _sastanak(400)
    ami = tmp_path / "ami"
    ami.mkdir()
    (ami / "referenca.json").write_text(json.dumps({"trajanje": T, "rijeci": rijeci}), encoding="utf-8")
    (tmp_path / "gov.json").write_text(json.dumps({"odsjecci": ods}), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={T:.2f}", "-ar", "16000",
                    "-ac", "1", str(ami / "govor.wav")], check=True)
    redci = []
    d = D.zvuk(ami, tmp_path / "gov.json", tmp_path / "izlaz",
               ispis=lambda *a, **k: redci.append("2026-12-14T04:00:00.0000000Z " + " ".join(map(str, a))))
    (tmp_path / "log.txt").write_text("\n".join(redci), encoding="utf-8")
    z, p = D.uvoz(tmp_path / "log.txt", tmp_path / "f" / "r.opus", tmp_path / "f" / "r.json.gz")
    assert z.read_bytes() == (tmp_path / "izlaz" / "razgovor.opus").read_bytes()
    u = D.ucitaj(p)
    assert u["rijeci"] == d["rijeci"] and u["sastanak"] == "ES2002a" and "CC BY 4.0" in u["izvor"]
    assert abs(len(D.dekodiraj(z)) / D.SR - u["trajanje"]) < 0.1


@pytest.mark.skipif(not D.PODACI.exists(), reason="podaci demoa još nisu uvezeni")
def test_podaci_demoa():
    d = D.ucitaj()
    assert d["sastanak"] == "ES2002a" and "CC BY 4.0" in d["izvor"]
    assert 40 < d["trajanje"] < 62 and D.ZVUK.stat().st_size < 400_000
    assert len({r["govornik"] for r in d["rijeci"]}) >= 3
    pr, sa = D.ocjena(d["rijeci"], d["odsjecci"], "prije"), D.ocjena(d["rijeci"], d["odsjecci"], "sada")
    assert pr["mijesanih"] > sa["mijesanih"]


def test_readme_demoa():
    t = (ROOT / "demo" / "README.md").read_text(encoding="utf-8")
    assert "M18_govornici.mp4" in t and "CC BY 4.0" in t and "make_demo_m18.py" in t
    assert "demo M17" in t   # link na prethodni demo
    import make_demo_m2 as M2
    for ime in ("M18_govornici.mp4", "M18_govornici.png"):
        f = M2.DEMO / ime
        assert f.exists() and f.stat().st_size / 1e6 <= M2.MAX_MB, ime
