"""M21.1b6: DEMAND TCAR se skida s ponavljanjem, a u CI-ju se umjesto njega nikad tiho ne uzme sintetska buka.

Run 50101907414 (`pokusaji.yml`, buka 10 dB): Zenodo je vratio 500, `make_buka_auta.py napravi` je reelu 1 tiho dao
sintetsku buku (drugi zvuk) → „govor u buci: ne” i titl prije Claudea neusporediv. Sad: do 4 pokušaja s rastućim
čekanjem, neispravan zip se ne prihvaća, u CI-ju (GITHUB_ACTIONS) prekid s jasnom porukom; lokalno bez interneta
testovi i dalje rade sa sintetskom bukom. Bez interneta i bez modela.
"""
import io
import json
import sys
import urllib.error
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import make_buka_auta as mb  # noqa: E402
from test_buka_auta import _demand_zip, _govor_dir  # noqa: E402

WF = ROOT / ".github" / "workflows"


def _zip_bajtovi(tmp_path):
    return _demand_zip(tmp_path / "izvor.zip").read_bytes()


class _Zenodo:
    """Lažni urlopen: redom odgovori (iznimka ili bajtovi), bilježi pozive."""

    def __init__(self, *odgovori):
        self.odgovori = list(odgovori)
        self.poziva = 0

    def __call__(self, *a, **k):
        self.poziva += 1
        o = self.odgovori.pop(0) if len(self.odgovori) > 1 else self.odgovori[0]
        if isinstance(o, BaseException):
            raise o
        return io.BytesIO(o)


def _http500():
    return urllib.error.HTTPError(mb.DEMAND_URL, 500, "INTERNAL SERVER ERROR", {}, None)


@pytest.fixture
def spavanje(monkeypatch):
    sekunde = []
    monkeypatch.setattr(mb.time, "sleep", sekunde.append)
    return sekunde


@pytest.fixture
def lokalno(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv(mb.ZAMJENA_ENV, raising=False)


@pytest.fixture
def ci(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv(mb.ZAMJENA_ENV, raising=False)


# ------------------------------------------------------------------------------------------- skidanje

def test_500_pa_uspjeh_ponovi_s_rastucim_cekanjem(tmp_path, monkeypatch, spavanje):
    z = _Zenodo(_http500(), ConnectionResetError("prekid"), _zip_bajtovi(tmp_path))
    monkeypatch.setattr(mb.urllib.request, "urlopen", z)
    put = mb.preuzmi_demand(tmp_path / "demand_izvor")
    assert put == tmp_path / "demand_izvor" / mb.DEMAND_ZIP and mb._ispravan_zip(put)
    assert z.poziva == 3 and spavanje == [30.0, 60.0]
    assert not list(put.parent.glob("*.dio"))
    b, ime = mb.buka_demand(put)
    assert ime == "TCAR/ch01.wav" and abs(mb._rms(b) - 1) < 1e-3


def test_sve_propadne_greska_bez_ostataka(tmp_path, monkeypatch, spavanje):
    z = _Zenodo(_http500())
    monkeypatch.setattr(mb.urllib.request, "urlopen", z)
    with pytest.raises(OSError, match="ni nakon 4 pokušaja"):
        mb.preuzmi_demand(tmp_path / "d")
    assert z.poziva == mb.DEMAND_POKUSAJA == 4
    assert spavanje == [30.0, 60.0, 90.0]                 # nakon zadnjeg pokušaja se ne čeka
    assert not list((tmp_path / "d").iterdir())


def test_stranica_greske_umjesto_zipa_se_ne_prihvaca(tmp_path, monkeypatch, spavanje):
    """Zenodo zna vratiti HTML s 200 ili prekinuti prijenos — takva datoteka ne smije postati predmemorija."""
    krnji = _zip_bajtovi(tmp_path)[:200]
    z = _Zenodo(b"<html>Internal Server Error</html>", krnji, _zip_bajtovi(tmp_path))
    monkeypatch.setattr(mb.urllib.request, "urlopen", z)
    put = mb.preuzmi_demand(tmp_path / "d", cekanje_s=0)
    assert z.poziva == 3 and mb._ispravan_zip(put) and spavanje == []


def test_pokvarena_predmemorija_se_skine_ponovno(tmp_path, monkeypatch, spavanje):
    d = tmp_path / "d"
    d.mkdir()
    (d / mb.DEMAND_ZIP).write_bytes(b"nije zip")
    z = _Zenodo(_zip_bajtovi(tmp_path))
    monkeypatch.setattr(mb.urllib.request, "urlopen", z)
    assert mb._ispravan_zip(mb.preuzmi_demand(d)) and z.poziva == 1


def test_ispravna_predmemorija_bez_mreze(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    _demand_zip(d / mb.DEMAND_ZIP)
    monkeypatch.setattr(mb.urllib.request, "urlopen", lambda *a, **k: pytest.fail("ne smije skidati"))
    assert mb.preuzmi_demand(d) == d / mb.DEMAND_ZIP


def test_zip_bez_wava_nije_ispravan(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("README.txt", "x")
    assert not mb._ispravan_zip(tmp_path / "x.zip") and not mb._ispravan_zip(tmp_path / "nema.zip")


# ------------------------------------------------------------------------------------------- zamjena

@pytest.mark.parametrize("env,dopusteno", [
    ({}, True),                                            # lokalno, testovi bez interneta
    ({"GITHUB_ACTIONS": "true"}, False),                   # CI: nikad tiho
    ({"GITHUB_ACTIONS": "true", "SHOFE_DEMAND_ZAMJENA": "1"}, True),
    ({"SHOFE_DEMAND_ZAMJENA": "0"}, False),
    ({"GITHUB_ACTIONS": "false"}, True),
])
def test_zamjena_dopustena(env, dopusteno):
    assert mb.zamjena_dopustena(env) is dopusteno


def _bez_mreze(monkeypatch):
    def nema(*a, **k):
        raise urllib.error.URLError("nema interneta")
    monkeypatch.setattr(mb.urllib.request, "urlopen", nema)


def test_napravi_u_ci_prekida_umjesto_sintetske(tmp_path, monkeypatch, spavanje, ci):
    d, _, _ = _govor_dir(tmp_path)
    _bez_mreze(monkeypatch)
    with pytest.raises(SystemExit) as e:
        mb.napravi(d, tmp_path / "buka" / "reel1", 10.0, izvor=tmp_path / "demand_izvor")
    assert "DEMAND TCAR nije dostupan" in str(e.value) and "SHOFE_DEMAND_ZAMJENA=1" in str(e.value)
    assert not (tmp_path / "buka" / "reel1" / "govor.wav").exists()      # nema napola napravljenog reela
    assert len(spavanje) == 3                                            # prije prekida 4 pokušaja


def test_napravi_u_ci_s_izricitom_zamjenom(tmp_path, monkeypatch, spavanje, ci):
    monkeypatch.setenv(mb.ZAMJENA_ENV, "1")
    d, _, _ = _govor_dir(tmp_path)
    _bez_mreze(monkeypatch)
    p = mb.napravi(d, tmp_path / "s", 10.0, izvor=tmp_path / "demand_izvor")
    assert p["buka"] == "sinteticka" and "sintetska" in p["izvor_buke"]


def test_napravi_lokalno_bez_mreze_i_dalje_sinteticka(tmp_path, monkeypatch, spavanje, lokalno, capsys):
    d, _, _ = _govor_dir(tmp_path)
    _bez_mreze(monkeypatch)
    p = mb.napravi(d, tmp_path / "s", 10.0, izvor=tmp_path / "demand_izvor")
    assert p["buka"] == "sinteticka"
    ref = json.loads((tmp_path / "s" / "referenca.json").read_text(encoding="utf-8"))
    assert "sintetska" in ref["buka"]["izvor_buke"]                      # zapisano, nije tiho u podacima
    assert "UPOZORENJE: DEMAND nije dostupan" in capsys.readouterr().out


def test_napravi_u_ci_s_demandom_isti_zvuk(tmp_path, monkeypatch, ci):
    """S DEMAND-om (predmemorija) CI radi kao prije: ista buka, isti zvuk kao lokalno."""
    d, _, _ = _govor_dir(tmp_path)
    izvor = tmp_path / "demand_izvor"
    izvor.mkdir()
    _demand_zip(izvor / mb.DEMAND_ZIP)
    p = mb.napravi(d, tmp_path / "ci", 10.0, izvor=izvor)
    monkeypatch.delenv("GITHUB_ACTIONS")
    q = mb.napravi(d, tmp_path / "lok", 10.0, izvor=izvor)
    assert p["buka"] == q["buka"] == "demand" and "TCAR" in p["izvor_buke"]
    assert np.array_equal(mb.citaj_wav(tmp_path / "ci" / "govor.wav"), mb.citaj_wav(tmp_path / "lok" / "govor.wav"))


def test_umjeri_u_ci_prekida(tmp_path, monkeypatch, spavanje, ci):
    d, _, _ = _govor_dir(tmp_path)
    _bez_mreze(monkeypatch)
    with pytest.raises(SystemExit):
        mb.umjeri(d, [10.0], izvor=tmp_path / "demand_izvor")


def test_sinkro_buka_izvor(tmp_path, monkeypatch, spavanje, lokalno):
    """mjerenje_sinkro.buka_izvor (sinkro.yml, lanac.yml kroz make_epizoda_dugo): lokalno unutrašnjost, u CI-ju prekid."""
    import mjerenje_sinkro as MS
    _bez_mreze(monkeypatch)
    b, opis = MS.buka_izvor("demand", 5, tmp_path / "demand_izvor", 10.0, 3)
    assert "unutrašnjost" in opis and len(b) == 10 * mb.SR
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(SystemExit, match="DEMAND TCAR nije dostupan"):
        MS.buka_izvor("demand", 5, tmp_path / "demand_izvor", 10.0, 3)
    izvor = tmp_path / "ok"
    izvor.mkdir()
    _demand_zip(izvor / mb.DEMAND_ZIP)
    _, opis = MS.buka_izvor("demand", 2, izvor, 10.0, 3)
    assert opis == "DEMAND TCAR ch02.wav"


# ------------------------------------------------------------------------------------------- naredba i poslovi

def test_naredba_preuzmi(tmp_path, monkeypatch, spavanje, capsys):
    monkeypatch.setattr(mb.urllib.request, "urlopen", _Zenodo(_http500()))
    assert mb.main(["preuzmi", str(tmp_path / "d"), "--pokusaja", "2"]) == 1
    assert "GREŠKA: DEMAND TCAR nije skinut ni nakon 2 pokušaja" in capsys.readouterr().out
    monkeypatch.setattr(mb.urllib.request, "urlopen", _Zenodo(_zip_bajtovi(tmp_path)))
    assert mb.main(["preuzmi", str(tmp_path / "d")]) == 0
    assert mb._ispravan_zip(tmp_path / "d" / mb.DEMAND_ZIP)


def test_pokusaji_yml_skida_prije_reelova():
    y = (WF / "pokusaji.yml").read_text(encoding="utf-8")
    i = y.index("python tests/make_buka_auta.py preuzmi demand_izvor")
    assert y.index("key: demand-tcar-16k-v1") < i < y.index("python tests/make_buka_auta.py napravi")
    korak = y[y.rindex("- name:", 0, i):i]
    assert "DEMAND TCAR (Zenodo, do 4 pokušaja)" in korak and "if: env.BUKA != ''" in korak


def test_slusatelji_auto_yml_isti_preuzmi():
    y = (WF / "slusatelji_auto.yml").read_text(encoding="utf-8")
    assert "python tests/make_buka_auta.py preuzmi demand_izvor" in y and "for i in 1 2 3 4" not in y


def test_nijedan_posao_ne_dopusta_tihu_zamjenu():
    for wf in WF.glob("*.yml"):
        assert mb.ZAMJENA_ENV not in wf.read_text(encoding="utf-8"), wf.name
