"""M11.1e: pristranost od rječnika u whisperovu upitu.

Upit rječnika (Marko Fertelmeš, Kutina, SF klima …) whisper na nejasnom zvuku prepiše u tekst. U 31 paketu
`pokusaji.yml` (160 prijepisa, ~524 min FLEURS-a) 4 različita mjesta: „ključujući Kutine mačke" (kućne; u
svakom pokretanju, u zadržanoj rečenici), „Pamela Mark Ferguson", „Sunčani tis..." i „Saturno Fertelmeš, Kutina,
SF klima uređercu je jedinstvena kultura" (cijeli upit na ponovnom početku). Primjeri ovdje su doslovno odande.
"""
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_upita as mu  # noqa: E402
import transcribe as T  # noqa: E402


def _w(lista):
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in lista]


# --- upit samo u glavnoj transkripciji (zadano) i pokusi ------------------------------------------------------------------------------------

@pytest.mark.parametrize("v,ocekivano", [("", "glavni"), ("glavni", "glavni"), ("svi", "svi"), ("BEZ", "bez"),
                                         (" bez ", "bez"), ("nesto", "glavni")])
def test_upit_nacin(monkeypatch, v, ocekivano):
    monkeypatch.setenv("SHOFE_UPIT", v)
    assert T.upit_nacin() == ocekivano


def test_upit_nacin_bez_okoline(monkeypatch):
    """Zadano (M11.1e): upit rječnika samo u glavnoj transkripciji."""
    monkeypatch.delenv("SHOFE_UPIT", raising=False)
    assert T.upit_nacin() == "glavni"


class _A:
    def __init__(self, prompt=None):
        self.prompt = prompt


@pytest.mark.parametrize("nacin", ["", "glavni", "svi"])
def test_upit_glavni_rjecnik(monkeypatch, nacin):
    """Zadano i uz „svi": glavna transkripcija dobije upit rječnika."""
    monkeypatch.setenv("SHOFE_UPIT", nacin)
    monkeypatch.setattr(T, "vocabulary_prompt", lambda model=None: "Kutina, SF klima.")
    assert T.upit_glavni(_A(), None) == "Kutina, SF klima."


def test_upit_glavni_bez(monkeypatch):
    monkeypatch.setenv("SHOFE_UPIT", "bez")
    monkeypatch.setattr(T, "vocabulary_prompt", lambda model=None: "Kutina, SF klima.")
    assert T.upit_glavni(_A(), None) is None


@pytest.mark.parametrize("nacin", ["", "svi", "bez"])
def test_izricit_prompt_uvijek_u_glavnoj(monkeypatch, nacin):
    """`--prompt` je Markov izbor za projekt — glavna transkripcija ga dobije i u pokusu."""
    monkeypatch.setenv("SHOFE_UPIT", nacin)
    assert T.upit_glavni(_A("Sunčani4M, Baraka"), None) == "Sunčani4M, Baraka"


def test_opcije_popravka(monkeypatch):
    op = {"language": "hr", "initial_prompt": "Kutina.", "beam_size": 5}
    monkeypatch.setenv("SHOFE_UPIT", "svi")
    assert T.opcije_popravka(op) is op
    for v in ("", "glavni", "bez"):
        monkeypatch.setenv("SHOFE_UPIT", v)
        novo = T.opcije_popravka(op)
        assert novo["initial_prompt"] is None and novo["language"] == "hr" and novo["beam_size"] == 5
        assert op["initial_prompt"] == "Kutina."          # izvorne opcije se ne mijenjaju


@pytest.mark.parametrize("nacin,ocekivano", [("svi", "Kutina."), ("", None), ("glavni", None)])
def test_obradi_dio_popravci_bez_upita(monkeypatch, nacin, ocekivano):
    """Rupe, skriveni govor i izmišljotine dobiju opcije popravka; glavna transkripcija izvorne."""
    monkeypatch.setenv("SHOFE_UPIT", nacin)
    vidjeli = {}

    def transkribiraj(model, audio, nacin_, skupina, opcije, tijek, pomak):
        vidjeli["glavna"] = opcije["initial_prompt"]
        return _w([("a", 0.0, 0.5, 0.9)]), type("I", (), {"language": "hr"})()

    def rupe(model, audio, words, opcije, govor=None, **k):
        vidjeli["rupe"] = opcije["initial_prompt"]
        return words, {}

    def skriveno(model, audio, words, opcije, govor, **k):
        vidjeli["skriveno"] = opcije["initial_prompt"]
        return words, {}

    def izm(model, audio, words, opcije, **k):
        vidjeli["izmisljotine"] = opcije["initial_prompt"]
        return words, []

    monkeypatch.setattr(T, "transkribiraj", transkribiraj)
    monkeypatch.setattr(T, "popravi_rupe", rupe)
    monkeypatch.setattr(T, "skriveno_i_rupe", skriveno)
    monkeypatch.setattr(T, "popravi_izmisljotine", izm)
    monkeypatch.delenv("SHOFE_IZMISLJOTINE", raising=False)
    T.obradi_dio(None, None, "serijski", 1, {"initial_prompt": "Kutina."}, None, 0.0, [(0.0, 1.0)], True, True)
    assert vidjeli == {"glavna": "Kutina.", "rupe": ocekivano, "skriveno": ocekivano, "izmisljotine": ocekivano}


LAZNI_FW = '''
import json, os
from types import SimpleNamespace as NS
__version__ = "0-lazni"
RIJECI = [(" Ovo", 0.5, 0.8), (" je", 0.8, 0.9), (" Marko", 0.9, 1.3), (" Fertelmes", 1.3, 1.9), (" iz", 1.9, 2.0),
          (" Kutine.", 2.0, 2.6)]

class WhisperModel:
    def __init__(self, name, device="cpu", compute_type="int8", cpu_threads=0):
        self.hf_tokenizer = None
    def transcribe(self, audio, **kw):
        with open(os.environ["LAZNI_UPITI"], "a", encoding="utf-8") as f:
            f.write(json.dumps(kw.get("initial_prompt")) + "\\n")
        w = [NS(word=x, start=s, end=e, probability=0.9) for x, s, e in RIJECI]
        return iter([NS(words=w, start=0.0, end=3.0, text="".join(x for x, _, _ in RIJECI))]), NS(language="hr")
'''


def _transcribe(tmp_path, nacin):
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True, exist_ok=True)
    (lazni / "faster_whisper" / "__init__.py").write_text(LAZNI_FW, encoding="utf-8")
    proj = tmp_path / f"p_{nacin or 'proizvod'}"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=220:sample_rate=16000:duration=3", "-c:a", "aac", "-b:a", "16k",
                    str(proj / "source.mp4")], check=True, timeout=120)
    upiti = tmp_path / f"upiti_{nacin or 'proizvod'}.txt"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               PYTHONUTF8="1", LOCALAPPDATA=str(tmp_path / "appdata"), XDG_CONFIG_HOME=str(tmp_path / "cfg"),
               SHOFE_UPIT=nacin, LAZNI_UPITI=str(upiti))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "whisper",
                        "--niti", "2", "--device", "cpu", "--bez-popravka", "--bez-pripreme"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    if r.returncode != 0 and "faster-whisper nije instaliran" in r.stdout + r.stderr:
        pytest.skip("transcribe.py ne vidi lažni faster-whisper")
    assert r.returncode == 0, r.stdout + r.stderr
    tr = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
    return tr, [json.loads(x) for x in upiti.read_text(encoding="utf-8").splitlines()]


def test_transcribe_zadano_upit_i_imena_poslije(tmp_path):
    """Zadano (M11.1e): glavna transkripcija s upitom rječnika, imena se poprave i nakon nje."""
    tr, upiti = _transcribe(tmp_path, "")
    assert upiti and all(u and "Kutina" in u for u in upiti)
    assert tr["obrada"]["upit"] == "glavni" and tr["obrada"]["rjecnik"]["zamjena"] >= 1
    assert [w["w"] for w in tr["words"]][3] == "Fertelmeš"


def test_transcribe_svi_kao_prije(tmp_path):
    """SHOFE_UPIT=svi = kao do M11.1e: upit u svakom prolazu, imena se nakon transkripcije ne diraju."""
    tr, upiti = _transcribe(tmp_path, "svi")
    assert upiti and all(u and "Kutina" in u for u in upiti)
    assert tr["obrada"]["upit"] == "svi" and "rjecnik" not in tr["obrada"]
    assert [w["w"] for w in tr["words"]][3] == "Fertelmes"


def test_transcribe_bez_upita_imena_poslije(tmp_path):
    """SHOFE_UPIT=bez: whisper bez upita, a „Fertelmes" iz rječnika postane „Fertelmeš" nakon transkripcije."""
    tr, upiti = _transcribe(tmp_path, "bez")
    assert upiti and all(u is None for u in upiti)
    assert tr["obrada"]["upit"] == "bez"
    assert tr["obrada"]["rjecnik"]["zamjena"] >= 1
    assert [w["w"] for w in tr["words"]][3] == "Fertelmeš"
    assert [w["w"] for w in tr["words"]][5] == "Kutine."      # pravi padež ostaje


# --- mjerenje -------------------------------------------------------------------------------------------------

RJ = mu.pojmovi(["Marko Fertelmeš", "Kutina", "SF klima", "Sunčani put", "Sunčano AJMO!", "Sunčani4M",
                 "klima uređaj", "inverter", "dizalica topline"])


@pytest.mark.parametrize("w,pojam", [("Kutine", "Kutina"), ("Kutina,", "Kutina"), ("Kutinom", "Kutina"),
                                     ("Fertelmeš,", "Marko Fertelmeš"), ("Mark", "Marko Fertelmeš"),
                                     ("Sunčani", "Sunčani put"), ("SF", "SF klima"), ("uređaju", "klima uređaj"), ("uređercu", None),
                                     ("kućne", None), ("kutija", None), ("put", None), ("Saturno", None),
                                     ("mačke", None), ("", None)])
def test_pojam_rijeci(w, pojam):
    assert mu.pojam_rijeci(w, RJ) == pojam


def test_put_nije_pojam():
    """„put" iz „Sunčani put" je obična riječ („dva put naložio") — ne broji se."""
    assert "put" not in RJ


REF = {"trajanje": 130.0, "uzimanja": [
    {"s": 70.1, "e": 74.1, "uloga": "pokusaj", "recenica": "Naposljetku, mnoge male mačke (uključujući kućne mačke) jedu"},
    {"s": 74.3, "e": 83.4, "uloga": "zadrzi", "recenica": "Naposljetku, mnoge male mačke (uključujući kućne mačke) jedu"},
    {"s": 117.5, "e": 122.0, "uloga": "pokusaj", "recenica": "Civilizacija je jedinstvena kultura"}]}

RIJECI = _w([("mnoge", 76.2, 76.5, 0.9), ("male", 76.5, 76.7, 0.9), ("mačke", 76.7, 77.0, 0.9),
             ("ključujući", 77.0, 77.3, 0.5), ("Kutine", 77.33, 77.6, 0.03), ("mačke", 77.6, 77.9, 0.9),
             ("trgovine.", 117.0, 117.6, 0.9), ("Saturno", 117.67, 118.4, 0.21), ("Fertelmeš,", 118.43, 118.43, 0.0),
             ("Kutina,", 118.43, 118.43, 0.0), ("SF", 118.43, 118.43, 0.01), ("klima", 118.43, 118.5, 0.06),
             ("uređercu", 118.5, 119.0, 0.24), ("je", 119.0, 119.1, 0.9)])


def test_nadji_iz_skupa():
    n = mu.nadji(RIJECI, REF, RJ, rasponi=[(74.3, 83.4)])
    assert [x["w"] for x in n] == ["Kutine", "Fertelmeš,", "Kutina,", "SF", "klima"]
    assert n[0]["uzimanje"] == "zadrzi" and n[0]["u_videu"] is True and n[0]["p"] == 0.03
    assert n[1]["uzimanje"] == "pokusaj" and n[1]["u_videu"] is False
    assert "ključujući Kutine mačke" in n[0]["kontekst"]
    m = mu.mjesta(n)
    assert len(m) == 2 and len(m[1]) == 4


def test_nadji_izgovoren_pojam_nije_pristranost():
    """Kad je pojam stvarno u referenci (Marko kaže „u Kutini"), nije pogreška upita."""
    ref = {"trajanje": 10, "uzimanja": [{"s": 0, "e": 5, "uloga": "zadrzi", "recenica": "Pozdrav iz Kutine."}]}
    assert mu.nadji(_w([("Pozdrav", 0.1, 0.5, 0.9), ("iz", 0.5, 0.7, 0.9), ("Kutine.", 0.7, 1.2, 0.9)]),
                    ref, RJ) == []


def test_nadji_bez_rasponi_nema_u_videu():
    n = mu.nadji(RIJECI, REF, RJ)
    assert n and all("u_videu" not in x for x in n)


def test_tablica():
    rez = [{"ime": "isto_reel1", "minuta": 2.9, "rijeci": 300, "upit": "",
            "nalazi": mu.nadji(RIJECI, REF, RJ, rasponi=[(74.3, 83.4)])},
           {"ime": "reel_reel2", "minuta": 3.0, "rijeci": 400, "upit": "", "nalazi": []}]
    t = mu.tablica(rez)
    assert "2 reelova, 5.9 min · **2 mjesta, 5 riječi**" in t
    assert "u videu (titlu): **1**" in t
    assert "| isto_reel1 | 77.3 s | Kutine | Kutina | 0.03 | zadrzi | da |" in t
    assert "| Fertelmeš, Kutina, SF klima |" in t


def test_tablica_prazno():
    t = mu.tablica([{"ime": "r", "minuta": 3.0, "rijeci": 10, "upit": "bez", "nalazi": []}])
    assert "**0 mjesta, 0 riječi**" in t and "| reel |" not in t


def test_paket(tmp_path):
    """Stari paket iz loga CI-ja (`mjerenje_pokusaja.py izvoz`) → isti nalazi."""
    p = tmp_path / "paket_1.json.gz"
    p.write_bytes(gzip.compress(json.dumps({"isto_reel1": {
        "referenca": REF, "obrada": {"motor": "whisper"},
        "words": [[w["w"], w["s"], w["e"], w["p"]] for w in RIJECI]}}, ensure_ascii=False).encode("utf-8")))
    rez = mu.ocijeni_paket(p)
    assert rez[0]["ime"] == "paket_1/isto_reel1" and len(rez[0]["nalazi"]) == 5


def test_osnovni_rjecnik_ima_pojmove():
    """Pravi rjecnik.txt: Kutina i Fertelmeš se traže, „put" ne."""
    rr = mu.pojmovi()
    assert mu.pojam_rijeci("Kutine", rr) == "Kutina"
    assert mu.pojam_rijeci("Fertelmeš", rr) == "Marko Fertelmeš"
    assert "put" not in rr


def test_otisak_nastavka_pazi_na_upit_i_nacin(tmp_path):
    """Nastavak prekinute transkripcije: drukčiji upit ILI drukčiji način upita → spremljeni dijelovi ne vrijede
    (ključ načina ne smije pregaziti sažetak samog upita)."""
    src = tmp_path / "source.mp4"
    src.write_bytes(b"x" * 100)
    o = lambda upit, nacin: T.otisak_posla(src, "large-v3-turbo", "hr", upit, True, 600.0,  # noqa: E731
                                          dodatno={"upit_nacin": nacin})
    assert o("Sunčani4M", "glavni") == o("Sunčani4M", "glavni")
    assert o("Sunčani4M", "glavni") != o("Sunčani4M, Kutina", "glavni")
    assert o("Sunčani4M", "glavni") != o("Sunčani4M", "bez")
