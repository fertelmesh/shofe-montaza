"""M10.2c: kraj rečenice — točka je kraj samo ako iza nje dolazi veliko slovo (ili broj), stanka ≥ 0,5 s ili kraj.

Na pravom govoru (mjerenje_naredbi.py, paket transkripata iz #134) whisper ponekad stavi točku usred rečenice:
„prije otprilike 10 .000 godina. planinama Zagros u Iranu." — pa je `--cijele-recenice` uzimao pola rečenice.
U istim transkriptima: 9 točaka iza kojih slijedi malo slovo bez stanke, sve usred rečenice („3. stoljeću",
„itd. osumničenih", „traumu. prije nego što"); 113 pravih granica (veliko slovo, i sa stankom 0,0–0,3 s) ostaje.
"""
import json

from test_sadrzaj import load, run, save, video_words  # postavi i sys.path na scripts/

import isjecci  # noqa: E402
import sadrzaj  # noqa: E402
import skrati  # noqa: E402


def W(text, start=0.5, dur=0.3, gaps=None):
    """Riječi iz teksta; gaps = {indeks riječi: stanka prije nje}."""
    out, t = [], start
    for i, w in enumerate(text.split()):
        t += (gaps or {}).get(i, 0.0)
        out.append({"w": w, "s": round(t, 3), "e": round(t + dur, 3), "p": 0.9})
        t += dur + 0.02
    return out


def idx(words, w, n=1):
    return [i for i, x in enumerate(words) if x["w"] == w][n - 1]


def test_kraj_recenice_pravila():
    w = W("godina. planinama Zagros. Broj je 3. stoljeće. „Ovo je npr. ovo. 1990. bila je. Kraj.")
    assert not sadrzaj.kraj_recenice(w, idx(w, "godina."))          # malo slovo, bez stanke
    assert sadrzaj.kraj_recenice(w, idx(w, "Zagros."))              # veliko slovo
    assert not sadrzaj.kraj_recenice(w, idx(w, "3."))               # redni broj
    assert sadrzaj.kraj_recenice(w, idx(w, "stoljeće."))            # „Ovo — navodnik ispred velikog slova
    assert not sadrzaj.kraj_recenice(w, idx(w, "npr."))             # kratica
    assert sadrzaj.kraj_recenice(w, idx(w, "ovo."))                 # broj na početku rečenice
    assert not sadrzaj.kraj_recenice(w, idx(w, "planinama"))        # bez točke nije kraj (stanka je drugo pravilo)
    assert sadrzaj.kraj_recenice(w, len(w) - 1)                     # zadnja riječ


def test_stanka_cini_kraj_i_uz_malo_slovo():
    w = W("rekao sam. onda smo otišli", gaps={2: sadrzaj.KRAJ_STANKA})
    assert sadrzaj.kraj_recenice(w, 1)
    w = W("rekao sam. onda smo otišli", gaps={2: sadrzaj.KRAJ_STANKA - 0.05})
    assert not sadrzaj.kraj_recenice(w, 1)


def test_ostali_znakovi():
    w = W("Zašto? zato što može! Dobro… vidimo se")
    assert not sadrzaj.kraj_recenice(w, 0)
    assert sadrzaj.kraj_recenice(w, idx(w, "može!"))
    assert not sadrzaj.kraj_recenice(w, idx(w, "Dobro…"))


GOVOR = ("Broj ovaca je porastao. Koze su prvi put pripitomljene prije otprilike 10 .000 godina. "
         "planinama Zagros u Iranu. Danas ih ima posvuda.")


def _govor():
    return W(GOVOR, gaps={4: 0.2, 17: 0.25})   # „Koze" i „Danas" iza kratke stanke, „planinama" bez


def test_sentence_bounds_preko_krive_tocke():
    w = _govor()
    a, b = sadrzaj.sentence_bounds(w, idx(w, "Zagros"), idx(w, "Zagros"))
    assert (w[a]["w"], w[b]["w"]) == ("Koze", "Iranu.")
    a, b = sadrzaj.sentence_bounds(w, idx(w, "otprilike"), idx(w, "otprilike"))
    assert (w[a]["w"], w[b]["w"]) == ("Koze", "Iranu.")
    a, b = sadrzaj.sentence_bounds(w, 0, 0)
    assert (w[a]["w"], w[b]["w"]) == ("Broj", "porastao.")


def test_edge_notes_ne_javlja_pravi_kraj():
    w = _govor()
    k, z = idx(w, "Koze"), idx(w, "Iranu.")
    assert sadrzaj.edge_notes(w, list(range(k, z + 1))) == []
    g = idx(w, "godina.")
    notes = sadrzaj.edge_notes(w, list(range(k, g + 1)))
    assert len(notes) == 1 and "završava usred rečenice" in notes[0] and "planinama" in notes[0]


def test_skrati_rečenice():
    w = _govor()
    sents = skrati.split_sentences(w, list(range(len(w))))
    assert [" ".join(w[i]["w"] for i in s) for s in sents] == [
        "Broj ovaca je porastao.",
        "Koze su prvi put pripitomljene prije otprilike 10 .000 godina. planinama Zagros u Iranu.",
        "Danas ih ima posvuda."]


def test_isjecci_prva_i_zadnja_recenica():
    w = _govor()
    k = idx(w, "Koze")
    fa, fb = isjecci._first_sentence(w, k, len(w) - 1)
    assert w[fb]["w"] == "Iranu."
    la, lb = isjecci._last_sentence(w, 0, idx(w, "Iranu."))
    assert w[la]["w"] == "Koze"


def test_uredi_makni_cijele_recenice(tmp_path):
    """Cijeli put kao kod Marka: plan.py, pa `makni --od „Zagros u Iranu" --cijele-recenice` makne cijelu
    rečenicu o kozama — i dio prije whisperove točke."""
    proj = tmp_path / "projekt čćž"
    proj.mkdir()
    w = _govor()
    save(proj / "project.json", {"fps": 30, "duration": round(w[-1]["e"] + 0.5, 3), "width": 1080,
                                 "height": 1920, "format": "9:16", "clips": []})
    save(proj / "transcript.json", {"language": "hr", "model": "mock", "words": w})
    run("plan.py", proj, "--stil", "cisto")
    r = run("uredi.py", proj, "makni", "--od", "Zagros u Iranu", "--cijele-recenice")
    tl, _ = video_words(proj)
    assert " ".join(x["t"] for x in tl) == "Broj ovaca je porastao. Danas ih ima posvuda."
    assert "usred rečenice" not in r.stdout
    assert json.dumps(load(proj / "transcript.json"), ensure_ascii=False).count("planinama") == 1
