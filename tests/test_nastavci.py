"""M11.1c: nastavci riječi iz whispera („10" + „.000", „SAD" + „-a") bez razmaka u titlu, bez Claudea.

faster-whisper (tokenizer.split_tokens_on_spaces) počne novu riječ na svakom tokenu interpunkcije, pa se
„10.000" vrati kao dvije riječi „10" i „.000". Shofe ih je spajao razmakom → u titlu „10 .000", „SAD -a",
„29 ,3", „t -rex" (pokusaji.yml #143: 5 + 2 takva mjesta u 10 min). Primjeri ovdje su doslovno iz tog skupa.
"""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_ispravka as mi  # noqa: E402
import plan  # noqa: E402
import sadrzaj  # noqa: E402
import transcribe as T  # noqa: E402
from common import je_nastavak, spoji_nastavke, spoji_tekst  # noqa: E402


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in lista]


@pytest.mark.parametrize("prev,cur,da", [
    ("10", ".000", True), ("40", ".000", True), ("29", ",3", True), ("24", ",5", True), ("6", ",5.", True),
    ("22", ":00", True), ("SAD", "-a", True), ("t", "-rex", True), ("HDZ", "-om", True), ("COVID", "-19", True),
    ("riječ", ".000", False),     # točka iza riječi nije decimalni dio
    ("riječ", ",", False), ("riječ", ".", False), ("riječ", "-", False),  # samostalna crtica ostaje
    ("10", "000", False), ("SAD", "a", False), ("10", "%", False),         # „25 %" se u hrvatskom piše s razmakom
    ("ovo", "-", False), ("", "-a", False), ("SAD", "", False),
])
def test_je_nastavak(prev, cur, da):
    assert je_nastavak(prev, cur) is da


def test_spoji_nastavke_vrijeme_i_sigurnost():
    words = _w([("otprilike", 1.0, 1.5, 0.9), ("10", 1.6, 1.9, 0.8), (".000", 1.9, 2.3, 0.6),
                ("godina.", 2.4, 2.9, 0.95), ("SAD", 3.0, 3.3, 0.9), ("-a", 3.3, 3.4, 0.7), ("i", 3.5, 3.6, 0.9)])
    words[1]["g"] = "A"
    out = spoji_nastavke(words)
    assert [w["w"] for w in out] == ["otprilike", "10.000", "godina.", "SAD-a", "i"]
    assert out[1] == {"w": "10.000", "s": 1.6, "e": 2.3, "p": 0.6, "g": "A"}
    assert out[3]["s"] == 3.0 and out[3]["e"] == 3.4 and out[3]["p"] == 0.7
    assert words[1]["w"] == "10"   # ulaz se ne mijenja


def test_daleki_nastavak_ostaje_zaseban():
    """Dio koji dođe nakon stanke > 0,5 s nije dio iste riječi (whisperova vremena dijelova su jedno uz drugo)."""
    words = _w([("magnitude", 1.0, 1.5, 0.9), ("6", 1.5, 1.8, 0.9), (",5.", 2.5, 2.8, 0.9)])
    assert len(spoji_nastavke(words)) == 3
    words[2]["s"] = 1.8
    assert [w["w"] for w in spoji_nastavke(words)] == ["magnitude", "6,5."]


def test_spoji_tekst():
    assert spoji_tekst("dimenzija 29 ,3 četvrtine sa 24 ,5 inča".split()) == "dimenzija 29,3 četvrtine sa 24,5 inča"
    assert spoji_tekst("Olimpijskog odbora SAD -a i".split()) == "Olimpijskog odbora SAD-a i"
    assert spoji_tekst("kao t -rex.".split()) == "kao t-rex."
    assert spoji_tekst("rekao je - i otišao".split()) == "rekao je - i otišao"
    assert spoji_tekst([]) == ""


def test_ocisti_spoji_i_zapise():
    obrada, ispis = {}, []
    words = T.ocisti_bez_trajanja(_w([("prije", 0.5, 0.9, 0.9), ("10", 1.0, 1.2, 0.9), (".000", 1.2, 1.5, 0.9)]),
                                  obrada, ispis=ispis.append)
    assert [w["w"] for w in words] == ["prije", "10.000"] and obrada == {"spojeni_nastavci": 1}
    obrada = {}
    T.ocisti_bez_trajanja(_w([("prije", 0.5, 0.9, 0.9)]), obrada, ispis=ispis.append)
    assert obrada == {}


def test_skup_pokusaji143_bez_razmaka_u_broju_i_nastavku():
    """Titl 5 reelova iz pokusaji.yml #143 (prije Claudea): razmak u broju 5 → 1, pred nastavkom 2 → 0,
    pogrešnih riječi isto (WER razmak ne vidi). Preostali „6 | ,5." je na granici odsječaka (14 riječi) —
    taj u novom transkriptu spoji već transcribe.py, a plan.py ga više ne reže (test ispod)."""
    skup = json.loads((FIX / "ispravak" / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    novo = copy.deepcopy(skup)
    for r in novo.values():
        for o in r["odsjecci"]:
            o["tekst"] = spoji_tekst(o["tekst"].split())
    prije, poslije = mi.ocijeni(skup, {}), mi.ocijeni(novo, {})
    zbroj = lambda rez, k: sum(o["prije"]["oblik"][k] for o in rez.values())  # noqa: E731
    assert zbroj(prije, "razmak u broju") == 5 and zbroj(poslije, "razmak u broju") == 1
    assert zbroj(prije, "razmak pred nastavkom") == 2 and zbroj(poslije, "razmak pred nastavkom") == 0
    for ime in skup:
        assert poslije[ime]["prije"]["pogresaka"] == prije[ime]["prije"]["pogresaka"]
    tekst = " ".join(o["tekst"] for r in novo.values() for o in r["odsjecci"])
    for t in ("10.000 godina", "40.000", "SAD-a i", "t-rex.", "29,3 četvrtine", "24,5 inča"):
        assert t in tekst


def test_plan_ne_reze_nastavak_u_novi_odsjecak():
    """reel3 #143: 14. riječ odsječka je „6", a „,5." je otišao u sljedeći odsječak (najviše 14 riječi)."""
    rijeci = "tsunami neće se ni izdati jer potres nije zadovoljio uvjet o jakosti magnitude 6".split()
    words = [{"w": w, "s": 199.0 + 0.3 * i, "e": 199.3 + 0.3 * i} for i, w in enumerate(rijeci)]
    words.append({"w": ",5.", "s": words[-1]["e"], "e": words[-1]["e"] + 0.5})
    words.append({"w": "Drugo", "s": words[-1]["e"] + 1.0, "e": words[-1]["e"] + 1.4})
    segs = plan.split_segments(words, retakes=False)
    assert [len(g) for g in segs] == [15, 1]
    assert spoji_tekst([words[i]["w"] for i in segs[0]]).endswith("magnitude 6,5.")


def test_plan_tekst_stari_transkript(tmp_path):
    """plan.py na transkriptu prije M11.1c (dijelovi kao zasebne riječi) → tekst u edit.json bez razmaka."""
    proj = tmp_path / "p"
    proj.mkdir()
    lista = [("Američka", 1.0, 1.5), ("gimnastika", 1.5, 2.0), ("podržava", 2.0, 2.5), ("odbor", 2.5, 2.9),
             ("SAD", 2.9, 3.2), ("-a", 3.2, 3.3), ("prije", 3.4, 3.7), ("10", 3.7, 3.9), (".000", 3.9, 4.3),
             ("godina.", 4.3, 4.8)]
    (proj / "transcript.json").write_text(json.dumps({"words": [{"w": w, "s": s, "e": e, "p": 0.9}
                                                                for w, s, e in lista]}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-rjecnika"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONUTF8="1"))
    assert r.returncode == 0, r.stdout + r.stderr
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    tekst = " ".join(s["tekst"] for s in edit["odsjecci"])
    assert tekst == "Američka gimnastika podržava odbor SAD-a prije 10.000 godina."
    assert "SAD-a prije 10.000" in (proj / "transcript.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("words", [
    ["odbora", "SAD-a", "i", "priznaje"],            # novi transkript (M11.1c)
    ["odbora", "SAD", "-a", "i", "priznaje"],        # stari transkript
])
def test_citat_s_nastavkom_u_oba_transkripta(words):
    """Naredba po sadržaju citira titl („SAD-a i priznaje") — mora se naći i u novom i u starom transkriptu."""
    tr = sadrzaj.Transkript([{"w": w, "s": float(i), "e": i + 0.9} for i, w in enumerate(words)])
    hits = tr.find("SAD-a i priznaje")
    assert len(hits) == 1 and hits[0][1] == len(words) - 1 and hits[0][2]


def test_citat_broja():
    tr = sadrzaj.Transkript([{"w": w, "s": float(i), "e": i + 0.9}
                             for i, w in enumerate(["prije", "otprilike", "10.000", "godina."])])
    assert tr.find("otprilike 10.000 godina")[0][:2] == (1, 3)


LAZNI_FW = '''
from types import SimpleNamespace as NS
__version__ = "0-lazni"
# kao pravi faster-whisper: nova riječ bez razmaka na početku kad je prvi token interpunkcija
RIJECI = [(" Koze", 0.5, 0.9), (" su", 0.9, 1.0), (" pripitomljene", 1.0, 1.8), (" prije", 1.8, 2.1),
          (" 10", 2.1, 2.4), (".000", 2.4, 2.9), (" godina.", 2.9, 3.4), (" Odbor", 4.0, 4.4), (" SAD", 4.4, 4.8),
          ("-a", 4.8, 4.9), (" je", 4.9, 5.0), (" rekao.", 5.0, 5.6)]

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0):
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        w = [NS(word=x, start=s, end=e, probability=0.9) for x, s, e in RIJECI]
        return iter([NS(words=w, start=0.0, end=6.0, text="".join(x for x, _, _ in RIJECI))]), NS(language="hr")
'''


def test_transcribe_spoji_nastavke(tmp_path):
    """Cijeli transcribe.py (lažni faster-whisper) → u transcript.json „10.000" i „SAD-a" su jedna riječ."""
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    proj = tmp_path / "p"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=6", "-c:a", "aac", "-b:a", "16k",
                    str(proj / "source.mp4")], check=True, timeout=120)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               PYTHONUTF8="1", LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "whisper",
                        "--niti", "2", "--device", "cpu", "--bez-popravka", "--bez-pripreme"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    if r.returncode != 0 and "faster-whisper nije instaliran" in r.stdout + r.stderr:
        pytest.skip("transcribe.py ne vidi lažni faster-whisper")
    assert r.returncode == 0, r.stdout + r.stderr
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    assert [w["w"] for w in tr["words"]] == ["Koze", "su", "pripitomljene", "prije", "10.000", "godina.", "Odbor",
                                             "SAD-a", "je", "rekao."]
    assert tr["obrada"]["spojeni_nastavci"] == 2
    assert tr["words"][4]["s"] == 2.1 and tr["words"][4]["e"] == 2.9


def test_rjecnik_ne_uci_spojeni_nastavak():
    """Stari transkript „SAD", „-a", „10", „.000" → plan.py napiše „SAD-a", „10.000". To nije krivo čuta riječ:
    rječnik to ne smije naučiti (a pravi ispravak u istom odsječku i dalje uči)."""
    import rjecnik
    words = _w([("odbor", 1.0, 1.4, 0.9), ("SAD", 1.4, 1.7, 0.9), ("-a", 1.7, 1.8, 0.9), ("prije", 1.9, 2.2, 0.9),
                ("10", 2.2, 2.4, 0.9), (".000", 2.4, 2.8, 0.9), ("Fertelmes", 2.9, 3.5, 0.9)])
    seg = {"id": 1, "od": 1.0, "do": 3.5, "zadrzi": True, "tekst": "odbor SAD-a prije 10.000 Fertelmeš"}
    assert rjecnik.find_corrections(words, [seg]) == [(["Fertelmes"], ["Fertelmeš"], 1)]
