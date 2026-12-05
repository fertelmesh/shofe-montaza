"""M7.5b4c3c2: `transcribe.py --motor auto` (zadano) — Parakeet za hrvatsku snimku ≥ 5 min na procesoru, whisper za
reel, zadani whisper model, drugi jezik, NVIDIA, bez onnx-asr ili kad se model Parakeeta ne može pripremiti; SHOFE_MOTOR
nadjača. I `doctor.py --brzina`: Parakeet u tablici i karta za 60 min s njim (kad je model skinut).

Bez pravih modela: lažni sherpa-onnx (int8 Parakeet) i lažni faster-whisper iz test_pk_mreza.py.
Pravi lanac 60 min s Parakeetom: `lanac.yml` (ODLUKE.md, M7.5b4c3c2).
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import brzina as B  # noqa: E402
import transcribe  # noqa: E402
from test_pk_mreza import _projekt, _tr, lazni  # noqa: E402,F401  (lazni = fixture)


def test_odaberi_motor_pravila():
    o = transcribe.odaberi_motor
    assert o(3600) == ("parakeet", "duga")
    assert o(300) == ("parakeet", "duga")                       # od točno 5 min
    assert o(299) == ("whisper", "kratka")                      # reel
    assert o(3600, jezik="sr") == ("whisper", "jezik")          # sr/bs: Parakeet ih ne zna (mreža je za hr)
    assert o(3600, jezik="auto") == ("whisper", "jezik")
    assert o(3600, jezik="HR") == ("parakeet", "duga")
    assert o(3600, model_zadan=True) == ("whisper", "model")    # --model small → korisnik želi whisper
    assert o(3600, cuda=True) == ("whisper", "nvidia")
    assert o(3600, onnx_asr=False) == ("whisper", "onnx-asr")
    # SHOFE_MOTOR ima prednost (i za kratku snimku); nepoznata vrijednost se zanemari
    assert o(60, okolina="parakeet") == ("parakeet", "okolina")
    assert o(3600, okolina=" Whisper ") == ("whisper", "okolina")
    assert o(3600, okolina="auto") == ("parakeet", "duga")
    assert o(3600, okolina="nesto") == ("parakeet", "duga")


def test_trajanje_snimke(tmp_path):
    proj = _projekt(tmp_path, 12)
    assert transcribe.trajanje_snimke(proj / "source.mp4") == pytest.approx(12.0, abs=0.1)
    assert transcribe.trajanje_snimke(tmp_path / "nema.mp4") is None


def _pokreni_auto(lazni_d, proj, *args, **env_dodatno):
    """transcribe.py BEZ --motor (zadano auto) s lažnim modelima; SHOFE_MOTOR iz conftesta uklonjen."""
    log = proj / "fw.json"
    log.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni_d), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(lazni_d.parent / "modeli"), LAZNI_FW_LOG=str(log), PYTHONUTF8="1",
               LOCALAPPDATA=str(proj.parent / "appdata"), XDG_CONFIG_HOME=str(proj.parent / "cfg"))
    env.pop("SHOFE_MOTOR", None)
    env.update(env_dodatno)
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--pk-kvant", "int8",
                        "--niti", "2", "--device", "cpu", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    pozivi = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    return r, pozivi


def test_auto_duga_snimka_parakeet(lazni, tmp_path):
    proj = _projekt(tmp_path, 300, "duga")
    r, pozivi = _pokreni_auto(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor: Parakeet TDT 0.6B v3 (int8) — snimka od 5 min naviše" in r.stdout
    assert "(whisper: --motor whisper)" in r.stdout
    t = _tr(proj)
    assert t["obrada"]["motor"] == "parakeet"
    # ton od 220 Hz: nema govora koji se ističe iz pozadine → buka se ne može procijeniti, ostaje Parakeet
    assert t["obrada"]["izbor"] == {"zadano": "auto", "motor": "parakeet", "razlog": "duga", "snr_db": None}
    # sigurnosna mreža radi kao kod --motor parakeet (lažni Parakeet: svaki 2. dio prazan) → whisper turbo
    assert t["model"] == "parakeet-tdt-0.6b-v3-int8+large-v3-turbo"
    assert pozivi[0] == {"model": "large-v3-turbo", "device": "cpu"}


def test_auto_reel_whisper(lazni, tmp_path):
    proj = _projekt(tmp_path, 40, "reel")
    r, pozivi = _pokreni_auto(lazni, proj)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Motor:" not in r.stdout                              # reel: kao prije, bez dodatnog retka
    t = _tr(proj)
    assert t["obrada"]["motor"] == "whisper" and t["model"] == "large-v3-turbo"
    assert t["obrada"]["izbor"] == {"zadano": "auto", "motor": "whisper", "razlog": "kratka"}


@pytest.mark.parametrize("args,env,razlog", [
    (["--model", "small"], {}, "model"),
    (["--jezik", "sr"], {}, "jezik"),
    ([], {"SHOFE_MOTOR": "whisper"}, "okolina"),
])
def test_auto_duga_ali_whisper(lazni, tmp_path, args, env, razlog):
    proj = _projekt(tmp_path, 300, "duga")
    r, pozivi = _pokreni_auto(lazni, proj, *args, "--nacin", "serijski", **env)   # lažni whisper: samo serijski
    assert r.returncode == 0, r.stdout + r.stderr
    t = _tr(proj)
    assert t["obrada"]["motor"] == "whisper" and t["obrada"]["izbor"]["razlog"] == razlog
    assert pozivi[0]["model"] == (args[1] if razlog == "model" else "large-v3-turbo")


def test_auto_bez_modela_parakeeta_ide_whisper(lazni, tmp_path):
    """Model Parakeeta se ne može pripremiti (nema interneta) → epizoda ide whisperom, ne staje."""
    proj = _projekt(tmp_path, 300, "duga")
    import parakeet
    for ime in parakeet.DATOTEKE:                                  # lažni int8 model obrisan
        (lazni.parent / "modeli" / parakeet.TAR / ime).unlink()
    # skidanje ne uspije odmah (nepostojeći proxy), bez čekanja interneta
    r, _ = _pokreni_auto(lazni, proj, "--nacin", "serijski", HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9",
                         https_proxy="http://127.0.0.1:9", http_proxy="http://127.0.0.1:9")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Parakeet se ne može pripremiti" in r.stdout
    t = _tr(proj)
    assert t["obrada"]["motor"] == "whisper" and t["obrada"]["izbor"]["razlog"] == "model-parakeeta"


def test_auto_nastavak_isti_motor(lazni, tmp_path):
    """Ista naredba dvaput (npr. nakon prekida): auto izabere isti motor, pa spremljeni dijelovi vrijede."""
    proj = _projekt(tmp_path, 300, "duga")
    assert transcribe.odaberi_motor(transcribe.trajanje_snimke(proj / "source.mp4")) == ("parakeet", "duga")


# ---------------------------------------------------------------- doctor.py --brzina

def _video(p, sekundi):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=300:sample_rate=48000:duration={sekundi}", "-f", "lavfi", "-i",
                    f"color=c=gray:s=160x90:r=10:d={sekundi}", "-shortest", "-c:v", "libx264", "-c:a", "aac",
                    str(p)], check=True)


def _ispis(lst):
    def ispis(*a, end="\n", flush=False):
        lst.append(" ".join(str(x) for x in a) + ("" if end == "" else "\n"))
    return ispis


def _lazni_koraci(pozivi, parakeet_s=10.0):
    def lazni(skripta, args):
        pozivi.append((skripta, [str(a) for a in args]))
        if args == ["--help"]:
            return 0, 0.5, ""
        uz = Path(args[0])
        if skripta == "transcribe.py":
            pk = "parakeet" in args
            nacin = args[args.index("--nacin") + 1]
            t = parakeet_s if pk else (45.0 if nacin == "serijski" else 30.0)
            o = {"nacin": nacin, "sekundi": t, "uredaj": "cpu", "niti": 6, "skupina": 4,
                 "motor": "parakeet" if pk else "whisper"}
            if pk:
                o["mreza"] = {"dijelova": 0}
            (uz / "transcript.json").write_text(json.dumps({"words": [{"w": "x", "s": 0, "e": 50}], "obrada": o}),
                                                encoding="utf-8")
            return 0, t + (12.0 if pk else 6.0), ""
        return 0, {"govornici.py": 3.0, "analyze.py": 2.0, "nastupi.py": 1.0}[skripta], ""
    return lazni


def test_brzina_s_parakeetom(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path / "podaci"))
    monkeypatch.setattr(B, "pripremi_modele", lambda ispis=print: None)
    monkeypatch.setattr(B, "parakeet_spreman", lambda: (True, None))
    proj = tmp_path / "ep"
    proj.mkdir()
    _video(proj / "source.mp4", 75)
    pozivi, out = [], []
    rez = B.main(str(proj), duljina=60, ispis=_ispis(out), pokreni=_lazni_koraci(pozivi), biblioteke=None)
    tekst = "".join(out)
    trans = [a for s, a in pozivi if s == "transcribe.py" and a != ["--help"]]
    assert len(trans) == 3 and trans[2][1:] == ["--model", "large-v3-turbo", "--motor", "parakeet",
                                                "--nacin", "skupno"]
    pr = rez["procjena"]
    # Parakeet 10 s na 60 s uzorka → 60 min: 600 s + učitavanje 12 s; whisper skupno 30 s → 1800 + 6
    assert pr["transkripcija"]["nacin"] == "parakeet" and pr["transkripcija"]["sat"] == pytest.approx(612.0)
    assert pr["whisper"]["nacin"] == "skupno" and pr["whisper"]["sat"] == pytest.approx(1806.0)
    assert pr["parakeet"]["ubrzanje"] == pytest.approx(2.95, abs=0.01)
    assert pr["karta"] == pytest.approx(612.0 + pr["ostalo"]) and pr["karta_whisper"] > pr["karta"]
    assert rez["preporuka"] == "parakeet" and rez["parakeet"] is True
    assert "transkripcija Parakeet" in tekst and "← epizoda (zadano ≥ 5 min)" in tekst
    assert "epizoda ide Parakeetom" in tekst and "samo whisperom ~" in tekst
    assert "← brži" in tekst                                      # i dalje: brži whisper način (za reel)


def test_brzina_parakeet_nije_skinut(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_PODACI", str(tmp_path / "podaci"))
    monkeypatch.setattr(B, "pripremi_modele", lambda ispis=print: None)
    monkeypatch.setattr(B, "parakeet_spreman", lambda: (False, "model"))
    proj = tmp_path / "ep"
    proj.mkdir()
    _video(proj / "source.mp4", 75)
    pozivi, out = [], []
    rez = B.main(str(proj), duljina=60, ispis=_ispis(out), pokreni=_lazni_koraci(pozivi), biblioteke=None)
    tekst = "".join(out)
    assert not any("parakeet" in a for s, a in pozivi if s == "transcribe.py")
    assert rez["procjena"]["transkripcija"]["nacin"] == "skupno" and "parakeet" not in rez["procjena"]
    assert "Parakeet (zadano za epizodu ≥ 5 min" in tekst and "skine ga prva epizoda" in tekst
    assert rez["parakeet"] == "model"


def test_brzina_parakeet_preporuka_pozadina():
    pr = {"karta": 2400.0, "ostalo": 300.0, "karta_whisper": 5000.0,
          "transkripcija": {"nacin": "parakeet", "sat": 2100.0, "ucitavanje": 10.0}}
    oznaka, redci = B.preporuka(pr)
    assert oznaka == "pozadina" and "I s Parakeetom" in redci[0]


def test_parakeet_spreman(tmp_path, monkeypatch):
    import parakeet
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path / "modeli"))
    ok, razlog = B.parakeet_spreman()
    assert (ok, razlog) in ((False, "model"), (False, "onnx-asr"))
    if razlog == "model":
        m = parakeet.mapa_modela(None, "fp32")
        m.mkdir(parents=True)
        for f in parakeet.DATOTEKE_FP32:
            (m / f).write_text("x")
        assert B.parakeet_spreman() == (True, None)
