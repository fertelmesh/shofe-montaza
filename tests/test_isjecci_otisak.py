"""M6.4b: „Render odobrenih isječaka" renderira samo nove i promijenjene isječke (otisak u isjecci.json).

Isti probni projekt kao test_serija (izmišljeni dio epizode Sunčani4M, 4 kandidata, mali testni video).
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import poslovi  # noqa: E402
import serija as S  # noqa: E402
from test_isjecci import load, save  # noqa: E402
from test_serija import projekt  # noqa: E402,F401  (fixture: isti probni projekt)
from test_serija import run  # noqa: E402


def mt(proj, c):
    return (proj / c["render"]["datoteka"]).stat().st_mtime_ns


def by_id(proj):
    return {c["id"]: c for c in load(proj / "isjecci.json")["isjecci"]}


@pytest.fixture(scope="module")
def ids(projekt):
    cs = load(projekt / "isjecci.json")["isjecci"]
    return [c["id"] for c in cs]


def test_oznaka_gumba():
    assert poslovi.oznaka_isjecaka(1, 2) == "1 novi, 2 gotova"
    assert poslovi.oznaka_isjecaka(0, 3) == "3 gotova"
    assert poslovi.oznaka_isjecaka(5, 1) == "5 novih, 1 gotov"
    assert poslovi.oznaka_isjecaka(2, 11) == "2 nova, 11 gotovih"
    assert poslovi.oznaka_isjecaka(21, 0) == "21 novi"
    assert poslovi.oznaka_isjecaka(0, 0) == ""


def test_stanje_pokvarenog_projekta(tmp_path):
    cs = [{"id": "K1", "od": 0, "do": 20, "render": {"datoteka": "isjecci/K1.mp4", "otisak": "x"}}]
    assert S.stanje(tmp_path, cs) == {"K1": "novi"}


def test_samo_novi_i_promijenjeni(projekt, ids):
    k1, k2, k3 = ids[:3]
    run("isjecci.py", projekt, "odobri", f"{k1},{k2}")
    r = run("isjecci.py", projekt, "render")
    assert "Gotovo 2 isječka" in r.stdout, r.stdout
    c = by_id(projekt)
    for k in (k1, k2):
        assert c[k]["render"]["otisak"] and c[k]["render"]["kvaliteta"] == "dobra"
    t1, t2 = mt(projekt, c[k1]), mt(projekt, c[k2])
    m = poslovi.mogucnosti(projekt)["isjecci"]
    assert not m["moze"] and "već renderirani" in m["zasto"] and m["gotovi"] == [k1, k2] and not m["novi"]

    # ništa novo: ništa se ne renderira
    r = run("isjecci.py", projekt, "render")
    assert "Nema ništa novo" in r.stdout and "--ponovo" in r.stdout, r.stdout
    c = by_id(projekt)
    assert (mt(projekt, c[k1]), mt(projekt, c[k2])) == (t1, t2)

    # novi odobreni isječak: samo on
    run("isjecci.py", projekt, "odobri", k3)
    m = poslovi.mogucnosti(projekt)["isjecci"]
    assert m["moze"] and m["novi"] == [k3] and m["oznaka"] == "1 novi, 2 gotova"
    r = run("isjecci.py", projekt, "render")
    assert "Gotovo 1 isječak" in r.stdout and "preskačem" in r.stdout, r.stdout
    assert "Već gotovi i nepromijenjeni" in r.stdout
    c = by_id(projekt)
    assert (mt(projekt, c[k1]), mt(projekt, c[k2])) == (t1, t2) and c[k3]["render"]["otisak"]
    assert (projekt / "isjecci" / "pregled.png").exists()

    # promijenjen hook K1 → samo K1
    data = load(projekt / "isjecci.json")
    next(x for x in data["isjecci"] if x["id"] == k1)["hook"] = "Promijenjen hook"
    save(projekt / "isjecci.json", data)
    assert S.stanje(projekt, [x for x in data["isjecci"] if x["id"] in (k1, k2)]) == {k1: "novi", k2: "gotov"}
    r = run("isjecci.py", projekt, "render")
    assert "Gotovo 1 isječak" in r.stdout, r.stdout
    c = by_id(projekt)
    assert mt(projekt, c[k1]) != t1 and mt(projekt, c[k2]) == t2
    t1 = mt(projekt, c[k1])

    # izričito navedeni nepromijenjeni isječak se također preskače; --ponovo renderira
    r = run("isjecci.py", projekt, "render", k2)
    assert "Nema ništa novo" in r.stdout and mt(projekt, by_id(projekt)[k2]) == t2
    r = run("isjecci.py", projekt, "render", k2, "--ponovo")
    assert "Gotovo 1 isječak" in r.stdout and mt(projekt, by_id(projekt)[k2]) != t2


def test_transkript_stil_kvaliteta(projekt, ids):
    k1, k2 = ids[:2]
    c = by_id(projekt)
    if not all(c[k].get("render") for k in (k1, k2)):
        pytest.skip("treba render iz prethodnog testa")
    data = load(projekt / "isjecci.json")
    odob = [x for x in data["isjecci"] if x["status"] == "odobren"]
    assert set(S.stanje(projekt, odob).values()) == {"gotov"}

    # riječ daleko od svih odobrenih isječaka: ništa se ne mijenja
    tr = load(projekt / "transcript.json")
    words = tr["words"]
    zauzeto = [(x["od"] - 2, x["do"] + 2) for x in odob]
    i = next(i for i, w in enumerate(words) if not any(a <= w["s"] <= b for a, b in zauzeto))
    words[i]["w"] = "promijenjeno"
    save(projekt / "transcript.json", tr)
    assert set(S.stanje(projekt, odob).values()) == {"gotov"}

    # ispravljena riječ unutar K2: samo K2
    a, _ = c[k2]["rijeci"]
    words[a + 1]["w"] = "ispravljeno"
    save(projekt / "transcript.json", tr)
    st = S.stanje(projekt, odob)
    assert st[k2] == "novi" and st[k1] == "gotov"

    # stil isječka promijenjen → novi; vrati → opet gotov
    x1 = next(x for x in odob if x["id"] == k1)
    x1["stil"] = "udarno"
    assert S.stanje(projekt, [x1])[k1] == "novi"
    x1.pop("stil")
    assert S.stanje(projekt, [x1])[k1] == "gotov"

    # kvaliteta: brzi pregled ne treba novi render ako postoji pravi; visoka treba
    e, _ = S.edit_za_isjecak(load(projekt / "edit.json"), words, x1, load(projekt / "project.json")["duration"])
    assert S.je_gotov(projekt, x1, e, words, brzo=True)
    assert not S.je_gotov(projekt, x1, e, words, kvaliteta="visoka")
    brzi = dict(x1, render=dict(x1["render"], brzo=True, kvaliteta="brzo"))
    assert not S.je_gotov(projekt, brzi, e, words)
    # video obrisan → novi
    nema = dict(x1, render=dict(x1["render"], datoteka="isjecci/nema.mp4"))
    assert not S.je_gotov(projekt, nema, e, words)


def test_stari_zapis_bez_otiska(projekt, ids):
    k1 = ids[0]
    run("isjecci.py", projekt, "render", k1, "--ponovo")   # video noviji od promijenjenog transkripta
    data = load(projekt / "isjecci.json")
    x = next(c for c in data["isjecci"] if c["id"] == k1)
    o = x["render"].pop("otisak")
    x["render"].pop("kvaliteta")
    save(projekt / "isjecci.json", data)
    t = mt(projekt, x)
    assert S.stanje(projekt, [x])[k1] == "gotov"   # isti .edit.json, video noviji od podataka
    r = run("isjecci.py", projekt, "render", k1)
    assert "Nema ništa novo" in r.stdout, r.stdout
    x = by_id(projekt)[k1]
    assert x["render"]["otisak"] == o and mt(projekt, x) == t   # stari zapis dobio otisak bez rendera

    # stari zapis kojem se .edit.json razlikuje (npr. drugi hook) → render
    x["render"].pop("otisak")
    video = projekt / x["render"]["datoteka"]
    ed = load(video.with_suffix(".edit.json"))
    ed["hook"] = "Stari hook"
    video.with_suffix(".edit.json").write_text(json.dumps(ed, ensure_ascii=False), encoding="utf-8")
    assert S.stanje(projekt, [x])[k1] == "novi"
