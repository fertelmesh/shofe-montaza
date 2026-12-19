"""M21.4b: polazište za M22 — pravi whisper u buci auta na 0.99.70 (`pokusaji.yml` run 50357932608, buka 10 dB,
drugi slušatelj Parakeet fp32; PAKET i PAKET BUKA iz loga → tests/fixtures/pokusaji_buka/m21_4b/).

Što paket pokazuje (whisper nije isti iz pokretanja u pokretanje, pa ovaj run nije isti kao paketi M20.3 / M21.1b3):
- pokušaji u buci 49 / 50 (isto_reel1 misao 8 — treći različit promašaj istog mjesta), tišina 50 / 50, krivo 0;
- whisperove YouTube izmišljotine ostale u titlu na dva reela iz auta: „kanal i Hvala što pratite igrali”
  (isto_reel1) i „izmanjuju što pratite kanal.” (reel_reel2); Parakeet na istim mjestima čuje pravi tekst
  („rachul da vidrali”, „središnje i smanjuje emisiju ogljika”) → M22.1.

M22.1 (0.99.71): izmišljotine zamijeni drugi slušatelj → buka 50 / 50 (`test_izmisljotine_m22_1.py`); ovdje je
polazište sa SHOFE_DRUGI_IZMISLJOTINE=0 (riječi kao u paketu).

Bez interneta i whispera (plan.py je pravi).
"""
import gzip
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402
import transcribe  # noqa: E402

FIX = TESTS / "fixtures" / "pokusaji_buka" / "m21_4b"
BUKA = FIX / "paket_buka.json.gz"
TISINA = FIX / "paket_tisina.json.gz"


@pytest.fixture(autouse=True)
def _bez_pokusaja_drugog(monkeypatch):
    """Polazište prije M22.2b (0.99.73): plan.py traži pokušaje samo po whisperovim riječima."""
    monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")


def _paket(p):
    return json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))


def _tekst(ws):
    return " ".join((w[0] if isinstance(w, list) else w["w"]) for w in ws)


def _ukupno(paket, rad):
    z = {"pokusaja": 0, "izbaceno": 0, "krivo": 0, "okrnjeno": 0}
    for _ime, r in mn._radovi(str(paket), rad).items():
        rez = mp.ocijeni_rad(r)
        for k in z:
            z[k] += rez[k]
    return z


def test_paketi_isti_reelovi():
    b, t = _paket(BUKA), _paket(TISINA)
    imena = ["isto_reel1", "reel_reel1", "reel_reel2", "reel_reel3", "reel_reel4"]
    assert sorted(b) == imena and sorted(t) == imena
    for ime in imena:
        assert "buka auta 10.0 dB" in b[ime]["referenca"]["izvor"]
        assert "buka" not in t[ime]["referenca"]["izvor"]
        assert b[ime]["drugi"]["words"], ime          # Parakeet kao drugi slušatelj u buci
        assert ([u["s"] for u in b[ime]["referenca"]["uzimanja"]]
                == [u["s"] for u in t[ime]["referenca"]["uzimanja"]])   # isti zvuk, samo s bukom


def test_ukupno(tmp_path, monkeypatch):
    """Buka 49 / 50 (pravi whisper na 0.99.70), tišina 50 / 50; nijedna misao krivo izbačena ni okrnjena."""
    monkeypatch.setenv("SHOFE_DRUGI_IZMISLJOTINE", "0")
    assert _ukupno(BUKA, tmp_path / "b") == {"pokusaja": 50, "izbaceno": 49, "krivo": 0, "okrnjeno": 0}
    assert _ukupno(TISINA, tmp_path / "t") == {"pokusaja": 50, "izbaceno": 50, "krivo": 0, "okrnjeno": 0}


def test_promaseni_pokusaj_je_izmisljotina(tmp_path, monkeypatch):
    """isto_reel1 misao 8: ponovni početak whisper zapiše kao „kanal i Hvala što pratite igrali” → plan.py ne vidi
    ponavljanje (pokušaj ostao). Isto mjesto u M20.3 bila je petlja „Hvala i …”, u M21.1b3 prošlo."""
    monkeypatch.setenv("SHOFE_DRUGI_IZMISLJOTINE", "0")
    r = mn._radovi(str(BUKA), tmp_path / "b")["isto_reel1"]
    u = [x for x in mp.ocijeni_rad(r)["uzimanja"] if x["misao"] == 8]
    assert u[0]["uloga"] == "pokusaj" and u[0]["ostalo"] > mp.IZBACEN_DO
    txt = (r / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    assert "kanal i Hvala što pratite igrali" in txt


@pytest.mark.parametrize("ime, whisper, parakeet", [
    ("isto_reel1", "kanal i Hvala što pratite", "rachul da vidrali"),
    ("reel_reel2", "izmanjuju što pratite kanal", "smanjuje emisiju ogljika"),
])
def test_youtube_fraze_u_buci(ime, whisper, parakeet):
    """Whisper u buci napiše frazu s YouTube titlova, drugi slušatelj na istom mjestu čuje pravi govor."""
    d = _paket(BUKA)[ime]
    assert whisper in _tekst(d["words"])
    assert parakeet in _tekst(d["drugi"]["words"])


def test_fraze_samo_whisper_u_buci():
    """„pratite” nema nijedan Parakeet ni whisper u tišini — samo whisper u buci, na dva reela."""
    b, t = _paket(BUKA), _paket(TISINA)
    assert sorted(i for i, v in b.items() if "pratite" in _tekst(v["words"]).lower()) == ["isto_reel1", "reel_reel2"]
    assert not any("pratite" in _tekst(v["drugi"]["words"]).lower() for v in b.values())
    assert not any("pratite" in _tekst(v["words"]).lower() for v in t.values())


def test_polaziste_m22_1():
    """Polazište za M22.1: M10.8 (prije drugog slušatelja) traži „hvala što pratite”, pa „što pratite kanal” bez
    „hvala” ne prepozna; fraza s „Hvala” je nađena, ali u buci ispod nje je pravi govor (zadržana). M22.1 to
    ne mijenja (M10.8 ostaje za snimke bez drugog), nego iza njega: slusatelj.ima_frazu vidi i frazu bez „hvala”."""
    import slusatelj
    assert transcribe.je_izmisljotina("Hvala što pratite")
    assert not transcribe.je_izmisljotina("sljedišnje izmanjuju što pratite kanal.")
    assert slusatelj.ima_frazu(slusatelj.tokeni("sljedišnje izmanjuju što pratite kanal."))
    zap = _paket(BUKA)["isto_reel1"]["obrada"]["izmisljotine"]
    odluke = zap["popis"] if isinstance(zap, dict) and "popis" in zap else zap
    assert any(x.get("odluka") == "zadržano" for x in odluke)
