"""M8.1a: usporedba whisper modela (turbo ↔ hrvatski fine-tune) — mjere titla, pravilo, pretvorba (bez modela)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_modela as mm  # noqa: E402
import pretvori_hr_whisper as ph  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

REC = [{"t": "Marko vozi Renault kroz Kutinu.", "s": 0.0, "e": 3.0, "govornik": 1},
       {"t": "Je li to četiri-M, pitao je Ivan?", "s": 3.5, "e": 6.5, "govornik": 2},
       {"t": "Da, to je naš auto.", "s": 7.0, "e": 9.0, "govornik": 1}]


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": " " + x, "s": round(od + i * korak, 2), "e": round(od + i * korak + 0.3, 2), "p": 0.9}
            for i, x in enumerate(tekst.split())]


def _tocno():
    return (_w("Marko vozi Renault kroz Kutinu.", 0.1) + _w("Je li to četiri-M, pitao je Ivan?", 3.6)
            + _w("Da, to je naš auto.", 7.1))


def test_pisanje_tocno():
    p = mm.pisanje(REC, _tocno())
    assert p["wer_veliko"] == 0
    assert p["kraj_recenice"] == p["kraj_recenice_ref"] == 3 and p["kraj_udio"] == 1
    assert p["zareza"] == p["zareza_ref"] == 2
    assert p["veliko_na_pocetku"] == 1
    assert p["pogresaka_u_minuti"] == 0
    assert p["govor_min"] == pytest.approx(8 / 60, abs=0.01)


def test_pisanje_bez_interpunkcije_i_malim_slovima():
    w = _w("marko vozi renault kroz kutinu", 0.1) + _w("je li to četiri m pitao je ivan", 3.6) + _w("da to je naš auto", 7.1)
    p = mm.pisanje(REC, w)
    assert p["kraj_recenice"] == 0 and p["zareza"] == 0
    assert p["veliko_na_pocetku"] == 0
    assert p["wer_veliko"] > 0.2                    # Marko, Renault, Kutinu, Je, M, Ivan, Da
    assert p["pogresaka_u_minuti"] == 0             # WER (mala slova) je i dalje 0
    assert p["pogresaka_veliko_u_minuti"] > 30


def test_pogresaka_u_minuti():
    w = _w("Marko vozi Renaulta kroz Kutinu.", 0.1) + _w("Je li to četiri-M, pitao je Ivan?", 3.6) + _w("Da, to je auto.", 7.1)
    p = mm.pisanje(REC, w)
    assert p["pogresaka_u_minuti"] == pytest.approx(2 / (8 / 60), abs=0.1)   # 1 zamjena + 1 brisanje


def test_pocetci_recenica():
    tok = "Da. ovo je — Novo? i tako".split()
    assert mm.pocetci_recenica(tok) == [0, 1, 5]     # crtica nije riječ, „Novo?" nije početak


def test_razlike_poredane():
    a = _tocno()
    b = _w("Marko vozi Renault kroz Kutinu.", 0.1) + _w("je li to cetri pitao Ivan", 3.6) + _w("Da, to je naš auto.", 7.1)
    r = mm.razlike(REC, a, b)
    assert len(r) == 1 and r[0]["i"] == 1 and r[0]["wer_a"] == 0 and r[0]["wer_b"] > 0.3


def _o(wer, veliko=None, kraj=3, vremena=0.98, isp=0.0, brzina=10.0):
    return {"wer": wer, "wer_veliko": wer if veliko is None else veliko, "kraj_recenice": kraj,
            "vremena": vremena, "ispustene": isp, "brzina": brzina}


def test_pravilo_prolazi():
    r = {"turbo/serijski": _o(0.145), "hr/serijski": _o(0.11), "turbo/skupno": _o(0.146), "hr/skupno": _o(0.112, brzina=9)}
    p = mm.pravilo(r, "turbo", "hr")
    assert p["ok"], p["razlozi"]
    assert p["po_nacinu"]["serijski"]["wer"] == pytest.approx(-0.035)


@pytest.mark.parametrize("hr, razlog", [
    (_o(0.14), "WER"),                               # samo 0,5 boda bolje
    (_o(0.11, veliko=0.20), "velika slova"),         # tekst bolji, ali malim slovima
    (_o(0.11, kraj=1), "krajeva rečenica"),          # bez interpunkcije
    (_o(0.11, vremena=0.6), "vremena riječi"),       # bez glava za poravnanje
    (_o(0.11, isp=0.05), "ispuštene"),
    (_o(0.11, brzina=5), "sporiji"),
])
def test_pravilo_pada(hr, razlog):
    r = {"turbo/serijski": _o(0.145), "hr/serijski": hr}
    p = mm.pravilo(r, "turbo", "hr", ("serijski",))
    assert not p["ok"] and any(razlog in x for x in p["razlozi"]), p["razlozi"]


def test_pravilo_bez_modela():
    assert not mm.pravilo({"turbo/serijski": _o(0.1)}, "turbo", "hr")["ok"]


def _govor(tmp_path):
    g = tmp_path / "govor"
    g.mkdir()
    (g / "referenca.json").write_text(json.dumps({"recenice": REC, "trajanje": 9.5, "izvor": "FLEURS hr"}), encoding="utf-8")
    return g


def test_izmjeri_lazni_modeli(tmp_path, monkeypatch):
    monkeypatch.setattr(mm.mt, "napravi_projekt", lambda g, proj: proj)
    hr_mapa = tmp_path / "hr-model"
    hr_mapa.mkdir()
    (hr_mapa / "pretvorba.json").write_text(json.dumps({"repo": ph.REPO, "licenca": "apache-2.0", "dekoder": [4, 20]}),
                                            encoding="utf-8")
    pozivi = []

    def lazni(proj, model, nacin):
        pozivi.append((Path(proj).name, model, nacin))
        if "hr-model" in model:
            w = _tocno()
        else:
            w = _w("marko vozi reno kroz kutinu", 0.1) + _w("je li to četiri m pitao je ivan", 3.6) + _w("da to je naš auto", 7.1)
        return {"words": w, "obrada": {"brzina": 10.0 if "hr" in model else 11.0, "nacin": nacin}}, 5.0, 2.1

    rez = mm.izmjeri(_govor(tmp_path), tmp_path / "rad", {"turbo": "large-v3-turbo", "hr": str(hr_mapa)},
                     transkribiraj=lazni, ispis=lambda *a, **k: None)
    assert [p[2] for p in pozivi] == ["serijski", "serijski", "skupno", "skupno"]
    assert pozivi[0][1] == "large-v3-turbo" and Path(pozivi[1][1]).is_absolute()
    assert set(rez["rezultati"]) == {"turbo/serijski", "hr/serijski", "turbo/skupno", "hr/skupno"}
    assert rez["rezultati"]["hr/skupno"]["wer"] == 0 and rez["rezultati"]["turbo/skupno"]["wer"] > 0
    assert "recenice" not in rez["rezultati"]["hr/skupno"]
    assert rez["pravilo"]["ok"], rez["pravilo"]
    assert rez["pretvorba"]["hr"]["licenca"] == "apache-2.0"
    assert rez["primjeri"]["redci"] and rez["primjeri"]["a"] == "turbo"
    assert (tmp_path / "rad" / "transcript_hr_skupno.json").exists()
    tab = mm.tablica(rez)
    assert "| hr/serijski | 0,0 %" in tab and "✅ prolazi" in tab and ph.REPO in tab
    assert "Rečenice s najvećom razlikom (serijski)" in tab


def test_modeli_iz_argumenta():
    assert mm._modeli("turbo=large-v3-turbo, hr=hr-model") == {"turbo": "large-v3-turbo", "hr": "hr-model"}
    assert mm._modeli("small") == {"small": "small"}


def test_glave_iz_fine_tunea_ili_osnove():
    cfg = {"decoder_layers": 4, "decoder_attention_heads": 20}
    assert ph.glave_za_poravnanje({"alignment_heads": [[1, 2]]}, None, cfg) == ([[1, 2]], "fine-tune")
    g, izv = ph.glave_za_poravnanje({}, {"alignment_heads": [[3, 3]]}, cfg, cfg)
    assert g == [[3, 3]] and izv == ph.OSNOVA
    g, izv = ph.glave_za_poravnanje(None, None, cfg)
    assert g == ph.TURBO_GLAVE
    # drukčiji dekoder (npr. pun large-v3, 32 sloja) → glave turba ne vrijede
    g, izv = ph.glave_za_poravnanje(None, {"alignment_heads": [[3, 3]]}, {"decoder_layers": 32, "decoder_attention_heads": 20}, cfg)
    assert g is None and "zadano" in izv


def test_dopuni_config(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"alignment_heads": [[2, 0]], "lang_ids": [1]}), encoding="utf-8")
    cfg = ph.dopuni_config(tmp_path, ph.TURBO_GLAVE)
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["alignment_heads"] == ph.TURBO_GLAVE
    assert cfg["lang_ids"] == [1]
    ph.dopuni_config(tmp_path, None)                  # bez glava ostaje što je CTranslate2 upisao
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["alignment_heads"] == ph.TURBO_GLAVE


def test_workflow():
    yml = (ROOT / ".github" / "workflows" / "hr_model.yml").read_text(encoding="utf-8")
    assert "tests/pretvori_hr_whisper.py hr-model" in yml
    assert "--modeli turbo=large-v3-turbo,hr=hr-model --nacini serijski,skupno" in yml
    assert "windows-latest" in yml and "download.pytorch.org/whl/cpu" in yml
    assert "tests/mjerenje_modela.py" in yml.split("pull_request:")[1]
    yaml = pytest.importorskip("yaml")
    d = yaml.safe_load(yml)
    assert set(d["jobs"]) == {"fleurs", "pretvori", "usporedi"}
    assert d["jobs"]["usporedi"]["needs"] == ["fleurs", "pretvori"]
