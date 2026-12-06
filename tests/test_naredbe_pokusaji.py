"""M10.2b: naredbe po sadržaju i ponovljeni pokušaji koje je plan.py izbacio.

Izmišljeni reel iz tests/fixtures/naredbe_sadrzaj.json ima tri pokušaja uvoda („Danas vam pokazujem tri …"):
plan.py izbaci prva dva, treći ostaje. Na pravom govoru (mjerenje_naredbi.py, M10.2a) to je bio glavni promašaj:
  * „zadrži samo dio" vraćao je u video pokušaje unutar dijela;
  * citat koji je i u izbačenom pokušaju tražio je --pojava, a --do je uzimao kraj iz pokušaja.
Sad: makni / zadrži / skrati / efekti — prednost ima pojava u videu; dodaj — pojava koja NIJE u videu.
"""
import json
import shutil

import pytest

from test_sadrzaj import load, run, video_words, write_project  # postavi i sys.path na scripts/

import sadrzaj  # noqa: E402

UVOD3 = "Danas vam pokazujem tri stvari koje morate znati o klima uređajima."


@pytest.fixture(scope="module")
def baza(tmp_path_factory):
    proj = tmp_path_factory.mktemp("pokušaji čćž") / "shofe_projekt"
    write_project(proj)
    return proj


@pytest.fixture
def projekt(baza, tmp_path):
    p = tmp_path / "projekt s razmakom"
    shutil.copytree(baza, p)
    return p


def txt(proj):
    return " ".join(w["t"] for w in video_words(proj)[0])


def test_pocetni_plan_izbacio_pokusaje(baza):
    t = txt(baza)
    assert t.startswith("Bok ekipa, ovdje Marko iz SF klime. " + UVOD3)
    assert t.count("Danas vam pokazujem") == 1


def test_zadrzi_ne_vraca_izbacene_pokusaje(projekt):
    """„zadrži samo uvod": --do „klima uređajima." je i kraj izbačenog drugog pokušaja; pokušaji ostaju van."""
    r = run("uredi.py", projekt, "zadrzi", "--od", "Bok ekipa", "--do", "klima uređajima.")
    assert txt(projekt) == "Bok ekipa, ovdje Marko iz SF klime. " + UVOD3
    assert "nije bilo u videu" in r.stdout and "dodaj --rijeci" in r.stdout
    assert "vraća:" not in r.stdout


def test_zadrzi_napomena_vraca_rijeci(projekt):
    """Napomena „vratiti ih: dodaj --rijeci …" stvarno vrati izbačene pokušaje."""
    r = run("uredi.py", projekt, "zadrzi", "--od", "Bok ekipa", "--do", "klima uređajima.")
    cmd = r.stdout.split("vratiti ih: ")[1].splitlines()[0].split()
    run("uredi.py", projekt, *cmd)
    assert txt(projekt).count("Danas vam pokazujem") == 3


def test_zadrzi_samo_izbaceno_vraca_ga(projekt):
    """Ništa od odabira nije u videu (odsječak 2 = prvi pokušaj) → korisnik očito želi baš to: vraća se."""
    r = run("uredi.py", projekt, "zadrzi", "--odsjecak", "2")
    assert txt(projekt) == "Danas vam pokazujem tri"
    assert "vraćen je cijeli" in r.stdout


def test_zadrzi_po_vremenu_ne_vraca_pokusaje(projekt):
    tl, _ = video_words(projekt)
    k = max(i for i, w in enumerate(tl) if w["t"] == "uređajima.")
    run("uredi.py", projekt, "zadrzi", "--trenutno", f"0-{tl[k]['e'] + 0.05:.2f}")
    assert txt(projekt) == "Bok ekipa, ovdje Marko iz SF klime. " + UVOD3


def test_makni_citat_iz_pokusaja_bez_pojava(projekt):
    """Citat je 3 puta u transkriptu, ali samo jednom u videu → bez --pojava, makne se ono u videu."""
    run("uredi.py", projekt, "makni", "--od", "Danas vam pokazujem tri")
    t = txt(projekt)
    assert "Danas" not in t and "stvari koje morate znati" in t


def test_makni_kraj_u_videu_ne_u_pokusaju(projekt):
    """--do „o klima uređajima." najbliži iza početka je u izbačenom pokušaju; uzme se kraj u videu."""
    run("uredi.py", projekt, "makni", "--od", "Bok ekipa", "--do", "o klima uređajima.")
    assert txt(projekt).startswith("Prvo, koliko košta")


def test_dodaj_prednost_izbacenom(projekt):
    """dodaj: od dvije pojave vraća se ona koja NIJE u videu (drugi pokušaj)."""
    run("uredi.py", projekt, "dodaj", "--od", "Danas vam pokazujem tri stvari", "--cijele-recenice")
    t = txt(projekt)
    assert "Danas vam pokazujem tri stvari o klima uređajima. " + UVOD3 in t


def test_pojava_i_dalje_radi(projekt):
    """--pojava N broji sve pojave (kao popis u grešci i `trazi`): 3. pojava = ona u videu."""
    run("uredi.py", projekt, "makni", "--od", "Danas vam pokazujem tri", "--pojava", "3")
    assert "Danas" not in txt(projekt)
    r = run("uredi.py", projekt, "dodaj", "--od", "Danas vam pokazujem tri", "--pojava", "1")
    assert "Danas vam pokazujem tri" in txt(projekt)
    assert r.returncode == 0


def test_skrati_obavezno_citat_iz_pokusaja(projekt):
    r = run("uredi.py", projekt, "skrati", "15", "--obavezno", "Danas vam pokazujem tri", "--proba")
    assert "puta" not in r.stdout + r.stderr


def test_vise_pojava_u_videu_popis_oznacen():
    words = [{"w": w, "s": k * 0.5, "e": k * 0.5 + 0.4} for k, w in enumerate("a b ista fraza c ista fraza d ista fraza".split())]
    tr = sadrzaj.Transkript(words, prednost={0, 1, 2, 3, 4, 5, 6, 7})
    with pytest.raises(sadrzaj.Greska) as e:
        sadrzaj.by_quote(tr, "ista fraza")
    msg = str(e.value)
    assert "3 puta" in msg and msg.count("(nije u videu)") == 1
    assert sadrzaj.by_quote(tr, "ista fraza", pojava=3) == (8, 9)
    # bez skupa prednosti kao prije: greška bez oznaka
    with pytest.raises(sadrzaj.Greska) as e:
        sadrzaj.by_quote(sadrzaj.Transkript(words), "ista fraza")
    assert "nije u videu" not in str(e.value)


def test_jedna_pojava_u_videu_uzme_nju():
    words = [{"w": w, "s": k * 0.5, "e": k * 0.5 + 0.4} for k, w in enumerate("ista fraza x ista fraza y kraj. z kraj.".split())]
    tr = sadrzaj.Transkript(words, prednost={3, 4, 5, 8, 9})
    assert sadrzaj.by_quote(tr, "ista fraza") == (3, 4)
    # --do: najbliži „kraj." iza početka je izvan videa (6), uzme se onaj u videu (8)
    assert sadrzaj.by_quote(tr, "ista fraza", "kraj.") == (3, 8)
    # bez prednosti: najbliži kraj
    tr0 = sadrzaj.Transkript(words, prednost=set(range(len(words))))
    with pytest.raises(sadrzaj.Greska):
        sadrzaj.by_quote(tr0, "ista fraza")
    assert sadrzaj.by_quote(tr0, "ista fraza", "kraj.", pojava=2) == (3, 6)


def test_mjerenje_pojava_kao_uredi(projekt):
    """mjerenje_naredbi.pojava s project.json traži citat kao uredi.py (bez --pojava kad je samo jedna u videu)."""
    import mjerenje_naredbi as mn
    words = load(projekt / "transcript.json")["words"]
    edit = load(projekt / "edit.json")
    pj = json.loads((projekt / "project.json").read_text(encoding="utf-8"))
    prvi = [i for i, w in enumerate(words) if w["w"] == "Danas"][2]
    assert mn.pojava(words, edit, "Danas vam pokazujem tri", None, prvi, pj, "makni") == (None, 1)
    assert mn.pojava(words, edit, "Danas vam pokazujem tri", None, prvi) == (3, 3)  # stari način
