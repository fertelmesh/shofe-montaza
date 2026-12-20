"""M24.3: titl isječka iz epizode nakon Claudea s oznakama drugog slušatelja `[whisper: …]` (M24.2) i bez njih.

Četiri nova zasebna Opus agenta (korak 7 doslovno + uputa za oznake iz koraka 6 isječaka, bez reference): opus1 /
opus2 s oznakama, opus3 / opus4 bez, na istim isječcima FLEURS epizode iz auta (doslovno) i Sabora u buci."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import titl_isjecaka as ti  # noqa: E402
import titl_oznake as to  # noqa: E402

D = ROOT / "tests" / "fixtures" / "titl_m24_3"
AGENTI = {"oznake1": "oznake_opus1", "oznake2": "oznake_opus2", "bez3": "bez_opus3", "bez4": "bez_opus4"}


def _skup(ref):
    return to.load(D / f"skup_{ref}_buka.json")


def _isp(ref):
    return {n: to.load(D / f"ispravci_{ref}_{f}.json") for n, f in AGENTI.items()}


_REZ = {}


def _rez(ref):
    if ref not in _REZ:
        _REZ[ref] = to.ocijeni(_skup(ref), _isp(ref))
    return _REZ[ref]


# --- jednakovrijedno (M24.3) ---------------------------------------------------------------------------------

def test_jednakovrijedno_razlomak_i_vodeca_nula():
    assert mi.jednakovrijedno("29 i 3/4") == mi.jednakovrijedno("29,75") == mi.jednakovrijedno("29¾")
    assert mi.jednakovrijedno("29 1/4") == ["29,25"]
    assert mi.jednakovrijedno("između 06:30 i 07:30") == mi.jednakovrijedno("između 6:30 i 7:30")
    assert mi.jednakovrijedno("2006:30")[0] == "2006" and mi.jednakovrijedno("0,5") == ["0,5"]


# --- oznake kao plan.py ----------------------------------------------------------------------------------------

def test_razred():
    ref = "posjedujete schengensku vizu i vlastiti stil"
    assert to.razred({"w": "Sengensku", "d": "šengensku"}, ref) == "W"      # „Schengen” = „Šengen”
    assert to.razred({"w": "vlastiti", "d": "lastiti"}, ref) == "P"
    assert to.razred({"w": "lastiti stil", "d": "vlastiti stijel"}, ref) == "O"
    assert to.razred({"w": "i", "d": ""}, ref) == "P"


def _w(t, s, p=0.5):
    return {"w": t, "s": s, "e": s + 0.4, "p": p}


def test_oznake_isjecka_kao_plan():
    words = [_w("Danas", 10.0), _w("je", 10.5), _w("Sengenska", 11.0), _w("viza", 11.5), _w("bitna.", 12.0),
             _w("Kraj", 13.0), _w("priče.", 13.5)]
    c = {"od": 10.0, "do": 14.0, "words": words, "referenca": "Danas je šengenska viza bitna. Kraj priče.",
         "odsjecci": [{"id": 7, "od": 10.0, "do": 12.4, "tekst": "Danas je Sengenska viza bitna."},
                      {"id": 8, "od": 13.0, "do": 13.9, "tekst": "Kraj priče."}],
         "transcript_txt": "   #7   00:10.00-00:12.40  Danas je Sengenska viza bitna.   [rječnik: Kraj]\n"
                           "   #8   00:13.00-00:13.90  Kraj priče."}
    wh = {"od": 9.0, "do": 15.0, "words": [dict(w) for w in words]}
    wh["words"][2]["w"] = "Šengenska"
    ozn, txt = to.oznake_isjecka(c, wh)
    assert ozn == [{"id": 7, "w": "Sengenska", "d": "Šengenska", "razred": "W"}]
    l7, l8 = txt.splitlines()
    assert l7.endswith("bitna.   [whisper: „Sengenska” → „Šengenska”]   [rječnik: Kraj]")   # ispred rječnika
    assert l8 == "   #8   00:13.00-00:13.90  Kraj priče."
    words[2]["p"] = 0.99                       # Parakeet siguran → nema oznake (prag M24.2)
    assert to.oznake_isjecka(c, wh)[0] == []
    assert to.oznake_isjecka(c, None) == ([], c["transcript_txt"])


@pytest.mark.parametrize("ref,ocekivano", [("fleurs", (18, 5, 34)), ("sabor", (11, 9, 17))])
def test_oznake_pravih_paketa(ref, ocekivano):
    """Isti broj oznaka kao test M24.2 (`slusatelj.neslaganja_isjecka` s pragom sigurnosti)."""
    s = _skup(ref)
    z = to.broj_oznaka(s)
    assert (z["W"], z["P"], z["O"]) == ocekivano
    for c in s["isjecci"].values():
        assert c["transcript_txt_oznake"].count("[whisper:") == len({x["id"] for x in c["oznake"]})
        assert "[whisper:" not in c["transcript_txt"]
        assert c["transcript_txt_oznake"].replace(" ", "")[:20] == c["transcript_txt"].replace(" ", "")[:20]


# --- zadatak -----------------------------------------------------------------------------------------------

def test_zadatak_isti_osim_oznaka():
    s = _skup("sabor")
    sa, bez = to.zadatak(s, True), to.zadatak(s, False)
    assert mi.korak7() in sa.replace("\n> ", "\n").replace("> ", "", 1) or mi.korak7().splitlines()[0] in sa
    assert to.uputa_oznake() in sa and to.uputa_oznake() in bez
    assert "Do **not** take whisper's spelling blindly" in to.uputa_oznake()
    retci = sum(c["transcript_txt_oznake"].count("[whisper: „") for c in s["isjecci"].values())
    assert retci == 26 and sa.count("[whisper: „") - bez.count("[whisper: „") == retci
    import re
    skini = re.compile(r"   \[whisper: [^\]]*\]")
    assert skini.sub("", sa) == bez                       # jedina razlika su oznake
    for c in s["isjecci"].values():                       # bez reference, bez riječi o buci
        assert c["referenca"] not in sa
    assert "buk" not in sa.lower() and "zapisnik" not in sa.lower()


# --- ishod oznake --------------------------------------------------------------------------------------------

def test_ishod():
    x = {"w": "lastiti", "d": "vlastiti"}
    assert to.ishod(x, "razvijati lastiti stil", "razvijati vlastiti stil") == "whisper"
    assert to.ishod(x, "razvijati lastiti stil", "razvijati lastiti stil") == "parakeet"
    assert to.ishod(x, "razvijati lastiti stil", "razvijati svoj stil") == "trece"
    y = {"w": "trenutno sad", "d": "trenutno"}             # whisper nije čuo riječ
    assert to.ishod(y, "sad trenutno sad očekuje", "sad trenutno očekuje") == "whisper"
    assert to.ishod(y, "sad trenutno sad očekuje", "sad trenutno sad očekuje") == "parakeet"


# --- pravo mjerenje: četiri Opus agenta ------------------------------------------------------------------------

@pytest.mark.parametrize("ref,prije,ocekivano", [
    # krive riječi (jednakovrijedno) u titlu svih isječaka: oznake1, oznake2, bez3, bez4
    ("fleurs", 114, (19, 31, 30, 24)),
    ("sabor", 81, (51, 49, 49, 51)),
])
def test_krive_rijeci_po_agentu(ref, prije, ocekivano):
    _, z, _ = _rez(ref)
    assert z["prije"]["jednakovrijedno"] == prije
    assert tuple(z[n]["jednakovrijedno"] for n in AGENTI) == ocekivano


def test_fleurs_doslovno_blizu_cilja():
    """Doslovna referenca: nakon Claudea 1,9–3,1 krivih po isječku (prije 11,4) — puno bliže cilju ≤ 2 nego
    Sabor (6,1–6,4, zapisnik nije doslovan); u minuti 3,3–5,4, reelovi M21 (isti FLEURS) 5,8–6,5."""
    _, z, _ = _rez("fleurs")
    assert z["prije"]["po_isjecku"] == 11.4
    assert all(z[n]["po_isjecku"] <= 3.1 for n in AGENTI)
    assert all(z[n]["jed_u_minuti"] < 5.8 for n in AGENTI)
    assert [z[n]["do_cilja"] for n in AGENTI] == [9, 6, 5, 7]
    assert all(z[n]["pokvarila"] <= 1 for n in AGENTI)


def test_oznake_dobit_mala():
    """S oznakama: točna whisperova riječ (W) uzeta svaki put na FLEURS-u (18 / 18) i 8 / 11 na Saboru; bez oznaka
    Claude istu riječ nađe sam 16–17 / 18 i 6 / 11. Krivu whisperovu (P) nije uzeo nijedan agent (0 / 14). Ukupno
    po isječku razlika je unutar raspona među agentima (FLEURS 2,5 prema 2,7; Sabor 6,25 prema 6,25)."""
    for ref, w_sa, w_bez in [("fleurs", 18, (16, 17)), ("sabor", 8, (6, 6))]:
        _, z, ozn = _rez(ref)
        assert [ozn[n][0]["W"]["whisper"] for n in AGENTI] == [w_sa, w_sa, *w_bez]
        assert all(ozn[n][0]["P"]["whisper"] == 0 for n in AGENTI)
        sa = (z["oznake1"]["jednakovrijedno"] + z["oznake2"]["jednakovrijedno"]) / 2
        bez = (z["bez3"]["jednakovrijedno"] + z["bez4"]["jednakovrijedno"]) / 2
        raspon = max(abs(z["oznake1"]["jednakovrijedno"] - z["oznake2"]["jednakovrijedno"]),
                     abs(z["bez3"]["jednakovrijedno"] - z["bez4"]["jednakovrijedno"]))
        assert sa <= bez and bez - sa <= raspon


def test_sabor_kvari_samo_govornikova_gramatika():
    """Na Saboru Claude „kvari” govornikovu gramatiku koju zapisnik čuva („povjerenstva” → „povjerenstava”,
    „jedno određena” → „jedna”), kao M23.3; s oznakom „trenutno sad” → „trenutno” dva agenta maknu stvarno
    izgovoreno ponovljeno „sad”."""
    rez, _, _ = _rez("sabor")
    for n in AGENTI:
        kvari = [p for o in rez.values() for p in o[n]["promjene"] if p["pogresaka"] > 0]
        assert any("povjerenstava" in p["u"] for p in kvari)
    for n in ("oznake1", "oznake2"):
        assert any("trenutno očekuje" in p["u"] for p in rez["A5"][n]["promjene"])


def test_cli(tmp_path, capsys):
    s = D / "skup_fleurs_buka.json"
    assert to.main(["zadatak", str(s), "--oznake", "--izlaz", str(tmp_path / "Z.md")]) == 0
    assert "[whisper: „" in (tmp_path / "Z.md").read_text(encoding="utf-8")
    args = ["ocijeni", str(s), "--json", str(tmp_path / "r.json")]
    for n, f in AGENTI.items():
        args += ["--ispravci", f"{n}={D / f'ispravci_fleurs_{f}.json'}"]
    assert to.main(args) == 0
    out = capsys.readouterr().out
    assert "W uzeo whisper 18" in out and "| po isječku |" in out
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert r["oznake"]["oznake1"]["P"]["whisper"] == 0 and r["zbroj"]["oznake1"]["jednakovrijedno"] == 19


def test_licenca():
    t = (D / "IZVOR.md").read_text(encoding="utf-8")
    assert "CC BY-SA 4.0" in t and "CC BY 4.0" in t and "bez reference" in t
    assert ti.CILJ == 2
