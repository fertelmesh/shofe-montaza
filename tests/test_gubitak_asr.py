"""M19.2b1: gdje se u buci gube riječi prepoznavanja (mjerenje_govornika.py asr) i mjerni prekidači
transcribe.py (SHOFE_VAD_PRAG, SHOFE_VAD, SHOFE_PRIPREMA_*, SHOFE_ZAPISI_VAD) — bez modela."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import mjerenje_govornika as mg  # noqa: E402
import transcribe  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


def _asr(t, s, e):
    return {"w": " " + t, "s": s, "e": e}


# A: „so we should buy the red one” (0–2,1 s); B tiho: „um I agree with that” (2,4–3,8 s); A opet 5–6 s
REF = [_r("So", 0.0, 0.3, "A"), _r("we", 0.3, 0.5, "A"), _r("should", 0.5, 0.9, "A"), _r("buy", 0.9, 1.2, "A"),
       _r("the", 1.2, 1.4, "A"), _r("red", 1.4, 1.7, "A"), _r("one.", 1.7, 2.1, "A"),
       _r("Um", 2.4, 2.6, "B"), _r("I", 2.6, 2.8, "B"), _r("agree", 2.8, 3.2, "B"), _r("with", 3.2, 3.4, "B"),
       _r("that.", 3.4, 3.8, "B"),
       _r("Okay", 5.0, 5.4, "A"), _r("good.", 5.4, 6.0, "A")]


def test_varijanta_asr_env_i_argumenti():
    assert mg.varijanta_asr("") == (None, {}, [])
    o, env, arg = mg.varijanta_asr("vad03:vad_prag=0.3,priprema_ciscenje=spektar")
    assert o == "vad03" and env == {"SHOFE_VAD_PRAG": "0.3", "SHOFE_PRIPREMA_CISCENJE": "spektar"} and arg == []
    o, env, arg = mg.varijanta_asr("parakeet:--motor=parakeet,--bez-mreze")
    assert o == "parakeet" and env == {} and arg == ["--motor", "parakeet", "--bez-mreze"]
    o, env, arg = mg.varijanta_asr("SHOFE_VAD=0")
    assert env == {"SHOFE_VAD": "0"} and o == "vad=0"
    with pytest.raises(ValueError):
        mg.varijanta_asr("x:samo")


def test_gubitak_kategorije_i_postapalice():
    # A napisan (osim „red” → „bed”), B: VAD čuo „I agree”, a ništa napisano; „with that” izvan VAD-a; A na kraju
    # ništa napisano izvan VAD-a; „Um” je poštapalica (ne broji se u kategorijama)
    asr = [_asr("So", 0.05, 0.3), _asr("we", 0.3, 0.5), _asr("should", 0.5, 0.9), _asr("buy", 0.9, 1.2),
           _asr("the", 1.2, 1.4), _asr("bed", 1.4, 1.7), _asr("one.", 1.7, 2.1)]
    vad = [[0.0, 2.2], [2.5, 3.15]]
    g = mg.gubitak_asr(REF, asr, vad)
    assert g["rijeci"] == 13
    assert (g["napisana"], g["krivo"], g["vad_cuo"], g["vad_nije_cuo"]) == (6, 1, 2, 4)
    assert g["postapalice"]["napisana"] == 0 and sum(g["postapalice"].values()) == 1
    assert g["po_govorniku"]["A"]["udio_napisanih"] == pytest.approx(6 / 9, abs=1e-3)
    assert g["po_govorniku"]["B"]["udio_napisanih"] == 0.0
    assert g["po_govorniku"]["B"]["udio_vad"] == 0.5
    assert g["vad_zapisan"] and 0 < g["vad_pokriva"] < 1
    # bez zapisa VAD-a: ništa napisano = „VAD čuo” (ne zna se)
    g2 = mg.gubitak_asr(REF, asr, None)
    assert g2["vad_cuo"] == 6 and g2["vad_nije_cuo"] == 0 and not g2["vad_zapisan"]
    assert "VAD nije čuo" in mg.redak_gubitka(g) and "bez zapisa VAD-a" in mg.redak_gubitka(g2)
    # do_s reže referencu i prepoznavanje
    assert mg.gubitak_asr(REF, asr, vad, do_s=2.2)["rijeci"] == 7


def _zapis(ime, var, napisano, n=100):
    k = round(napisano * n)
    return {"ime": ime, "varijanta": var, "sekunde_prepoznavanja": 60,
            "gubitak": {"rijeci": n, "napisana": k, "krivo": 0, "vad_cuo": 0, "vad_nije_cuo": n - k,
                        "udio_napisana": napisano, "udio_krivo": 0.0, "udio_vad_cuo": 0.0,
                        "udio_vad_nije_cuo": 1 - napisano, "vad_pokriva": 0.5, "vad_zapisan": True,
                        "po_govorniku": {"A": {"udio_napisanih": napisano}, "B": {"udio_napisanih": napisano / 2}}}}


def test_tablica_gubitka_buka_prema_tisini_i_zadanom():
    t = mg.tablica_gubitka([_zapis("EN2002a", None, 0.8), _zapis("EN2002a_buka10", None, 0.3),
                            _zapis("EN2002a_buka10", "vad03", 0.6), _zapis("EN2002a", "vad03", 0.8)])
    red = {tuple(c.strip() for c in r.split("|")[1:3]): r for r in t.splitlines()[2:]}
    assert "| 38 % |" in red[("EN2002a_buka10", "zadano")]      # 0,3 / 0,8
    assert "| 75 % | +30 |" in red[("EN2002a_buka10", "vad03")]  # 0,6 / 0,8 (vad03 u tišini), +30 bodova
    assert "| — | +0 |" in red[("EN2002a", "vad03")]
    assert "B 15 %" in red[("EN2002a_buka10", "zadano")]


def test_mjeri_asr_varijanta_predaje_env_i_argumente(tmp_path, monkeypatch, capsys):
    govor = tmp_path / "ami" / "EN2002a_buka10"
    govor.mkdir(parents=True)
    (govor / "referenca.json").write_text(json.dumps({"rijeci": REF}), encoding="utf-8")
    rad = tmp_path / "rad" / "EN2002a_buka10"
    rad.mkdir(parents=True)
    (rad / "govornici_auto.json").write_text(json.dumps(
        {"odsjecci": [{"od": 0.0, "do": 2.1, "govornik": "G1"}, {"od": 2.4, "do": 3.8, "govornik": "G2"}]}),
        encoding="utf-8")
    pozivi = []

    def lazni_run(cmd, check=False, env=None, **kw):
        pozivi.append((cmd, env))
        if "transcribe.py" in str(cmd[1]):
            proj = Path(cmd[2])
            (proj / "transcript.json").write_text(json.dumps(
                {"model": "x", "words": [_asr(r["t"], r["s"], r["e"]) for r in REF[:7]],
                 "obrada": {"vad_govor": [[0.0, 2.2]], "priprema_zvuka": {"filtar_hz": 200, "snr_db": 9.0}}}),
                encoding="utf-8")
        else:   # ffmpeg za source.mp4
            Path(cmd[-1]).write_bytes(b"")

        class R:
            returncode = 0
        return R()

    monkeypatch.setattr(mg.subprocess, "run", lazni_run)
    z = mg.mjeri_asr(govor, rad, minuta=10, nacin="vad03:vad_prag=0.3,--motor=parakeet")
    cmd, env = next((c, e) for c, e in pozivi if "transcribe.py" in str(c[1]))
    assert cmd[-2:] == ["--motor", "parakeet"] and str(rad / "asr_vad03") == cmd[2]
    assert env["SHOFE_VAD_PRAG"] == "0.3" and env["SHOFE_ZAPISI_VAD"] == "1"
    assert z["varijanta"] == "vad03" and z["priprema"]["filtar_hz"] == 200
    assert z["gubitak"]["napisana"] == 7 and z["gubitak"]["vad_nije_cuo"] == 6
    assert (rad / "titl_asr_vad03.json").exists() and not (rad / "titl_asr.json").exists()
    assert mg.main(["asr-tablica", str(rad)]) == 0
    izlaz = capsys.readouterr().out
    assert "Gdje se gube riječi" in izlaz and "| EN2002a_buka10 | vad03 |" in izlaz


def test_transcribe_mjerni_prekidaci_vad(monkeypatch):
    for k in transcribe.MJERNI_PREKIDACI + ("SHOFE_ZAPISI_VAD",):
        monkeypatch.delenv(k, raising=False)
    assert transcribe.vad_prag_opcije() == {} and transcribe.vad_ukljucen() and transcribe.mjerni_prekidaci() == {}
    ob = {}
    transcribe.zapisi_mjerno(ob, [(0.0, 1.0)])
    assert ob == {}
    monkeypatch.setenv("SHOFE_VAD_PRAG", "0,3")
    monkeypatch.setenv("SHOFE_VAD", "0")
    monkeypatch.setenv("SHOFE_ZAPISI_VAD", "1")
    assert transcribe.vad_prag_opcije() == {"threshold": 0.3} and not transcribe.vad_ukljucen()
    transcribe.zapisi_mjerno(ob, [(0.0, 1.234)])
    assert ob["vad_govor"] == [[0.0, 1.23]] and ob["mjerni"]["SHOFE_VAD_PRAG"] == "0,3"
    monkeypatch.setenv("SHOFE_VAD_PRAG", "7")
    assert transcribe.vad_prag_opcije() == {}


def test_transcribe_mjerna_priprema(monkeypatch, tmp_path):
    for k in transcribe.MJERNI_PREKIDACI:
        monkeypatch.delenv(k, raising=False)
    audio = (np.random.default_rng(0).standard_normal(16000) * 0.05).astype(np.float32)
    lanci = []

    def ucitaj(src, sr, filtar=None):
        lanci.append(filtar)
        return audio * 0.5

    # bez prekidača: isti objekt, isti podaci, ništa učitano
    a, p = transcribe.mjerna_priprema(tmp_path / "x.mp4", audio, {"filtar_hz": 200}, ucitaj=ucitaj)
    assert a is audio and p == {"filtar_hz": 200} and lanci == []
    # dodatni ffmpeg lanac zadrži filtar pripreme
    monkeypatch.setenv("SHOFE_PRIPREMA_AF", "dynaudnorm=f=150")
    a, p = transcribe.mjerna_priprema(tmp_path / "x.mp4", audio, {"filtar_hz": 200}, ucitaj=ucitaj)
    assert lanci[-1] == transcribe.filtar_niskih(200) + ",dynaudnorm=f=150" and p["mjerni"]
    # druga frekvencija filtra, uz pojačanje kao priprema
    monkeypatch.delenv("SHOFE_PRIPREMA_AF")
    monkeypatch.setenv("SHOFE_PRIPREMA_FILTAR_HZ", "300")
    a, p = transcribe.mjerna_priprema(tmp_path / "x.mp4", audio, {"filtar_hz": 200, "pojacano_db": 6.0},
                                      ucitaj=ucitaj)
    assert lanci[-1] == transcribe.filtar_niskih(300) and p["filtar_hz"] == 300
    assert np.allclose(a, np.clip(audio * 0.5 * 10 ** (6 / 20), -1, 1), atol=1e-6)
    # 0 = bez filtra
    monkeypatch.setenv("SHOFE_PRIPREMA_FILTAR_HZ", "0")
    a, p = transcribe.mjerna_priprema(tmp_path / "x.mp4", audio, None, ucitaj=ucitaj)
    assert lanci[-1] is None and p["filtar_hz"] is None
    # čišćenje (spektralno oduzimanje iz govornici.py), ista duljina
    monkeypatch.delenv("SHOFE_PRIPREMA_FILTAR_HZ")
    monkeypatch.setenv("SHOFE_PRIPREMA_CISCENJE", "spektar")
    n = len(lanci)
    a, p = transcribe.mjerna_priprema(tmp_path / "x.mp4", audio, None, ucitaj=ucitaj)
    assert len(lanci) == n and len(a) == len(audio) and a.dtype == np.float32
    assert float(np.abs(a).mean()) < float(np.abs(audio).mean())


def test_workflow_asr_varijante():
    yml = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "asr_varijante" in yml and "ASR_BUKA" in yml and "--varijanta" in yml


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
