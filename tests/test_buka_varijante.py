"""M19.2b2b: mjerni načini prepoznavanja u buci auta na FLEURS-u (make_buka_auta.py varijante) — bez modela."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_buka_auta as mb  # noqa: E402

KORIJEN = Path(__file__).resolve().parent.parent


def test_varijanta_kljucevi_i_oznaka():
    assert mb.varijanta("cist03:priprema_ciscenje=spektar,vad_prag=0.3") == \
        ("cist03", {"SHOFE_PRIPREMA_CISCENJE": "spektar", "SHOFE_VAD_PRAG": "0.3"})
    assert mb.varijanta("SHOFE_VAD_ZVUK=ciscenje") == ("vad_zvuk-ciscenje", {"SHOFE_VAD_ZVUK": "ciscenje"})
    assert mb.varijanta("  ") == (None, {})
    with pytest.raises(ValueError):
        mb.varijanta("x:vad_prag")
    with pytest.raises(ValueError):
        mb.varijanta("samo_oznaka:")


def test_varijante_popis_i_jedinstvene():
    v = mb.varijante(mb.ZADANE_VARIJANTE)
    assert [o for o, _ in v] == ["cist03", "vadcist", "vadcist03", "cist"]
    assert mb.varijante(";a:vad_prag=0.3;;") == [("a", {"SHOFE_VAD_PRAG": "0.3"})]
    with pytest.raises(ValueError):
        mb.varijante("a:vad_prag=0.3;a:vad_zvuk=ciscenje")
    with pytest.raises(ValueError):
        mb.varijante("zadano:vad_prag=0.3")


def test_mjeri_varijante_okolina_i_mape(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_VAD_PRAG", "0.9")          # iz okoline posla se ne nasljeđuje
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "sazetak.md"))
    pozivi = []

    def lazno(rad, govor, nacini, env):
        pozivi.append((Path(rad), env))
        if "SHOFE_VAD_ZVUK" in env:                      # samo jedan način uspije
            (Path(rad) / "mjerenje.json").write_text("{}", encoding="utf-8")
        return 0

    g = mb.mjeri_varijante(tmp_path / "govor", tmp_path / "rad", "a:vad_prag=0.3;b:vad_zvuk=ciscenje",
                           pokreni=lazno, ispis=lambda *a, **k: None)
    assert g == {"a": False, "b": True}
    (ra, ea), (rb, eb) = pozivi
    assert ra == tmp_path / "rad" / "varijante" / "a" and rb.name == "b"
    assert ea["SHOFE_VAD_PRAG"] == "0.3" and "SHOFE_VAD_ZVUK" not in ea
    assert "SHOFE_VAD_PRAG" not in eb and eb["SHOFE_VAD_ZVUK"] == "ciscenje"
    assert "GITHUB_STEP_SUMMARY" not in ea and ea["PYTHONUTF8"] == "1"


def _rez(wer_w, wer_p, sek=(100, 50), izm=(0, 0), isp=(0.0, 0.0)):
    return {"nacini": {"skupno": {"wer": wer_w, "ukupno_s": sek[0], "izmisljene": {"pocetak": izm[0]},
                                  "ispustene": isp[0]},
                       "parakeet": {"wer": wer_p, "ukupno_s": sek[1], "izmisljene": {"pocetak": izm[1]},
                                    "ispustene": isp[1]}}}


def _razina(mapa, snr, zad, var):
    """Raspored kao artefakt `buka-<snr>`: mjerenje.json, buka.json, varijante/<oznaka>/mjerenje.json."""
    mapa.mkdir(parents=True)
    (mapa / "mjerenje.json").write_text(json.dumps(zad), encoding="utf-8")
    (mapa / "buka.json").write_text(json.dumps({"snr_db": snr, "mjera": "pojas"}), encoding="utf-8")
    for oz, r in var.items():
        (mapa / "varijante" / oz).mkdir(parents=True)
        (mapa / "varijante" / oz / "mjerenje.json").write_text(json.dumps(r), encoding="utf-8")
    return mapa


def test_ucitaj_zadano_ne_mijesa_varijante(tmp_path):
    # oznaka koja se abecedno slaže prije „mjerenje.json” ne smije postati zadano
    m = _razina(tmp_path / "buka-10", 10.0, _rez(0.24, 0.24), {"a": _rez(0.10, 0.10)})
    assert mb._ucitaj(m)["nacini"]["skupno"]["wer"] == 0.24
    zad, var = mb.ucitaj_varijante(m)
    assert zad["_buka"]["snr_db"] == 10.0 and set(var) == {"a"}
    assert mb.tablica([mb._ucitaj(m)])[1][0]["wer_whisper"] == 0.24


def test_tablica_varijanti_i_pravilo(tmp_path):
    mape = [
        _razina(tmp_path / "buka-bez", None, _rez(0.14, 0.16),
                {"dobar": _rez(0.15, 0.16), "los": _rez(0.14, 0.16)}),
        _razina(tmp_path / "buka-10", 10.0, _rez(0.24, 0.24),
                {"dobar": _rez(0.22, 0.235, sek=(140, 70), izm=(2, 0)), "los": _rez(0.20, 0.26)}),
        _razina(tmp_path / "buka-5", 5.0, _rez(0.40, 0.40),
                {"dobar": _rez(0.405, 0.38), "los": _rez(0.38, 0.38)}),
        _razina(tmp_path / "buka-0", 0.0, _rez(0.72, 0.70),       # oba ne čuju: ne broji se
                {"dobar": _rez(0.90, 0.90), "los": _rez(0.72, 0.70)}),
    ]
    tab, redci, z = mb.tablica_varijanti(mape)
    assert z["dobar"]["ok"] and not z["los"]["ok"]                 # los: Parakeet +2 boda na 10 dB
    assert z["dobar"]["skupno"]["razina"] == 2 and z["dobar"]["razine"] == [10.0, 5.0, 0.0]
    assert z["dobar"]["skupno"]["najgore"] == pytest.approx(0.005)
    assert z["dobar"]["parakeet"]["prosjek"] == pytest.approx(-0.0125)
    assert z["dobar"]["bez_buke"]["skupno"] == pytest.approx(0.01)   # bez buke se ne broji u pravilo
    r10 = next(r for r in redci if r["oznaka"] == "dobar" and r["snr_db"] == 10.0)
    assert r10["skupno"]["trajanje"] == 1.4 and r10["skupno"]["izmisljene"] == 2
    assert "| dobar | 10 dB | 22,0 % (−2,0)".replace("−", "-") in tab
    assert "✅" in tab and "❌" in tab
    assert mb.tablica_varijanti([tmp_path / "nema"])[0] == ""


def test_main_varijante_bez_nacina(tmp_path, capsys):
    m = _razina(tmp_path / "buka-10", 10.0, _rez(0.24, 0.24), {})
    assert mb.main(["varijante", str(m), "--json", str(tmp_path / "v.json")]) == 0
    assert "Nema mjernih načina" in capsys.readouterr().out
    assert json.loads((tmp_path / "v.json").read_text(encoding="utf-8"))["redci"] == []


def test_tablica_bez_rezultata_ne_pada(tmp_path):
    """Prekinuto pokretanje (novi push): nema artefakata ni mape `rezultati` — tablice ne smiju pasti."""
    out = tmp_path / "rezultati"
    assert mb.main(["tablica", str(out / "buka-bez"), str(out / "buka-10"), "--json", str(out / "s.json")]) == 0
    assert mb.main(["varijante", str(out / "buka-bez"), "--json", str(out / "v.json")]) == 0
    assert (out / "s.json").exists() and (out / "v.json").exists()


def test_workflow_varijante():
    y = (KORIJEN / ".github" / "workflows" / "buka.yml").read_text(encoding="utf-8")
    assert "varijante:" in y and "varijante-mjeri buka/${{ matrix.snr }} rad" in y
    assert "rad/varijante/*/mjerenje.json" in y and "make_buka_auta.py varijante rezultati/" in y
    assert "if: env.VARIJANTE != ''" in y
