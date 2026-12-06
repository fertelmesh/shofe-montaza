"""M10.5: spojena riječ u ponovnom početku (plan._spojena, find_retakes).

Demo M10 (#138, demo_m10.yml, pravi whisper turbo): pokušaj „Tanji je u području mjesečevih mora," pa ponovni
početak koji je whisper zapisao kao „Tanije u području mjesečevih mora, a deblji …" — „tanji" ≠ „tanije" (0,73), pa
je find_retakes pokušaj počeo tek od „u području"; u videu je ostalo „Tanji je" iz pokušaja + ostatak ponovnog
(okrnjena misao, 62 % zvuka). Riječi ovdje su doslovno iz tog transkripta."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import plan  # noqa: E402
from test_pokusaji_rijeci import rijeci  # noqa: E402

# demo M10, 9. misao: pokušaj 84,49–88,34 s, pravo uzimanje 88,64–94,88 s
DEMO = [
    ("zauzeli", 81.87, 82.35), ("mjesto.", 82.35, 82.79),
    ("Tanji", 85.32, 85.8), ("je", 85.8, 86.08), ("u", 86.08, 86.22), ("području", 86.22, 86.8),
    ("mjesečevih", 86.8, 87.76), ("mora,", 87.76, 88.22),
    ("Tanije", 89.09, 89.97), ("u", 89.97, 90.19), ("području", 90.19, 90.71), ("mjesečevih", 90.71, 91.39),
    ("mora,", 91.39, 91.85), ("a", 92.27, 92.46), ("deblji", 92.46, 92.84), ("u", 92.84, 92.98),
    ("području", 92.98, 93.44), ("visoravni.", 93.44, 94.08),
    ("Velika", 95.36, 96.52), ("piramida", 96.52, 97.0), ("u", 97.0, 97.16), ("Gizi", 97.16, 97.54),
]


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": 0.9} for w, s, e in lista]


def _par(words, r):
    return [(words[i]["s"], words[j]["s"]) for i, j in r]


def test_spojena():
    assert not plan._same_word("tanji", "tanije")          # zato i kvar
    assert plan._spojena("tanji", "je", "tanije")
    assert plan._spojena("tanije", "je", "tanijeje") is False  # već ista riječ (0,86) — obična usporedba
    assert plan._same_word("rekao", "rekaosi") and not plan._spojena("rekao", "si", "rekaosi")
    assert not plan._spojena("sve", "u", "svemu")           # „sve u svemu": prva riječ prekratka
    assert not plan._spojena("tanji", "je", "tanji")         # a je već ista riječ — obična usporedba
    assert not plan._spojena("tanji", "jest", "tanjijest")   # druga riječ nije kratka
    assert not plan._spojena("broj", "22", "broj22")         # brojevi samo kroz _same_word
    assert not plan._spojena("kuća", "je", "kuća")


def test_demo_m10_pokusaj_od_tanji_je():
    """Prije: (u području … Tanije) → u videu „Tanji je" + „u području …". Sad: cijeli pokušaj od „Tanji"."""
    w = _w(DEMO)
    assert _par(w, plan.find_retakes(w)) == [(85.32, 89.09)]
    segs = plan.split_segments(w)
    assert [w[i]["w"] for i in segs[1]] == ["Tanji", "je", "u", "području", "mjesečevih", "mora,"]
    assert w[segs[2][0]]["w"] == "Tanije"


def test_obrnuto_pokusaj_spojen_ponovni_rastavljen():
    w = rijeci("Tanije u području mjesečevih mora, Tanji je u području mjesečevih mora, a deblji u području "
               "visoravni.")
    assert [(i, j) for i, j in plan.find_retakes(w)] == [(0, 5)]


def test_isti_pocetak_prednost_pred_spojenim():
    """pokusaji.yml (#138, reel2): „Sve u svemu sačinjeno je …" dvaput. Bliža riječ „svemu" ≈ „sve u" ne smije
    prestići pravi početak „Sve" (prije popravka: dva kriva pokušaja od „u svemu" i „svemu")."""
    w = rijeci("Sve u svemu sačinjeno je od materije. Materiju čine sitne čestice. Sve u svemu sačinjeno je od "
               "materije. Materiju čine sitne čestice koje se zovu atomi.")
    assert plan.find_retakes(w) == [(0, 11)]
    # a „sve" (3 slova) ni bez pravog početka nije spojena riječ
    assert not plan._spojena("sve", "u", "svemu")


def test_bez_ponavljanja_nista():
    w = rijeci("Tanji je sloj leda na jezeru. Tanije nego lani, rekao je ribar u području Kutine.")
    assert plan.find_retakes(w) == []


def test_plan_py_izbaci_cijeli_pokusaj(tmp_path):
    proj = tmp_path / "projekt"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": _w(DEMO)}, ensure_ascii=False),
                                          encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    segs = json.loads((proj / "edit.json").read_text(encoding="utf-8"))["odsjecci"]
    izbaceno = [s["tekst"] for s in segs if not s["zadrzi"]]
    zadrzano = " ".join(s["tekst"] for s in segs if s["zadrzi"])
    assert izbaceno == ["Tanji je u području mjesečevih mora,"]
    assert "Tanije u području mjesečevih mora, a deblji u području visoravni." in zadrzano
    assert "Tanji" not in zadrzano
