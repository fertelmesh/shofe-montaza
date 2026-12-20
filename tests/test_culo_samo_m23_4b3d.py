"""M23.4b3d: kazna u ocjeni isječka za odsječke s puno riječi `[čuo samo Parakeet: …]` — ne uvodi se.

(1) Na epizodi iz koje se rade isječci (≥ 5 min) drugi slušatelj ne radi, pa takvih riječi nema;
(2) na reelovima, gdje ih ima, točne su kao whisperove (92 % / 93 % u izgovorenoj rečenici) i gotovo sve leže
na ponovljenom pokušaju koji plan.py ionako reže. Vidi ODLUKE.md 2026-12-20 (M23.4b3d)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import culo_samo as C  # noqa: E402
import slusatelj  # noqa: E402
import transcribe  # noqa: E402


def test_epizoda_nema_drugog_slusatelja():
    """Isječci se rade iz epizode (≥ 5 min): motor auto → Parakeet, a drugi slušatelj radi samo uz whisper na
    kratkoj snimci — ni s motorom whisper (NVIDIA, SHOFE_MOTOR) duga snimka nema `[čuo samo …]`."""
    for min_ in (5, 25, 60):
        t = min_ * 60.0
        assert transcribe.odaberi_motor(t, "hr") == ("parakeet", "duga")
        for motor in ("whisper", "parakeet"):
            da, razlog = slusatelj.treba(motor, t, "hr", True, okolina="1", kratko_do=transcribe.PARAKEET_OD)
            assert not da and razlog in ("duga", "motor")
    # reel (< 5 min): whisper + drugi slušatelj kad je model na disku — jedini put do oznake
    assert transcribe.odaberi_motor(200.0, "hr")[0] == "whisper"
    assert slusatelj.treba("whisper", 200.0, "hr", True, okolina="", kratko_do=transcribe.PARAKEET_OD)[0]


def test_oznaka_samo_iz_izvora():
    ws = [{"w": "Broj", "s": 0, "e": 1}, {"w": "prisutnih", "s": 1, "e": 2, "izvor": "parakeet"}]
    assert slusatelj.oznaka_samo_drugi(ws) == "   [čuo samo Parakeet: „prisutnih”]"
    assert slusatelj.oznaka_samo_drugi([dict(w, izvor=None) for w in ws]) == ""


def test_rupe_na_malom_reelu():
    reel = {"referenca": {"uzimanja": [
        {"s": 0.0, "e": 3.0, "uloga": "pokusaj", "t": "", "recenica": "Broj prisutnih je velik."},
        {"s": 3.2, "e": 7.0, "uloga": "zadrzi", "t": "Broj prisutnih je velik.", "recenica": "Broj prisutnih je velik."}]},
        "obrada": {"drugi_rupe": {"popis": [{"od": 0.2, "do": 2.8, "tekst": "Broj prisutnih"}]}},
        "drugi": {"words": [["Broj", 0.4, 0.9, 0.95], ["prisutnih", 0.9, 1.6, 0.9]]},
        "words": [["Broj", 3.3, 3.8, 0.9], ["prisutnih", 3.8, 4.5, 0.9], ["je", 4.5, 4.7, 0.9],
                  ["velk.", 4.7, 5.2, 0.6]]}
    (z,) = C.rupe(reel)
    assert (z["rijeci"], z["u_recenici"], z["uloga"], z["danas"]) == (2, 2, "pokusaj", True)
    assert C.whisper(reel) == (4, 4)                 # „velk” ≈ „velik” (meka usporedba)
    reel["drugi"]["words"] = [["Señor", 0.4, 0.9, 0.54], ["Besha", 0.9, 1.6, 0.2]]
    assert C.rupe(reel)[0]["danas"] is False         # M22.3b: glazba s radija — 0.99.74 je ne uzme


def test_pravi_paketi_tocni_kao_whisper():
    rez = C.mjeri(C.paketi())
    u = rez["ukupno"]
    assert len(rez["paketi"]) == 15
    assert (u["rupa"], u["rijeci"], u["u_recenici"]) == (39, 242, 222)
    assert u["odbacene_danas"] == 2                  # „Señor Besha”, „Señor de”
    udio_drugi = u["u_recenici"] / u["rijeci"]
    udio_whisper = u["whisper_ok"] / u["whisper"]
    assert 0.91 <= udio_drugi <= 0.93 and 0.92 <= udio_whisper <= 0.94
    assert abs(udio_drugi - udio_whisper) < 0.02     # nisu lošije → kazna bi kaznila točan govor
    assert u["u_pokusaju"] >= 0.85 * u["rupa"]       # gotovo sve na ponovljenom pokušaju (plan.py ga reže)


def test_cli(capsys):
    assert C.main([str(C.PAKETI / "m22_2" / "paket_buka5_epyc.json.gz")]) == 0
    out = capsys.readouterr().out
    assert "| m22_2/paket_buka5_epyc.json.gz | 3 | 15 | 15 (100 %) | 3 | 85 % |" in out


def test_isjecci_bez_kazne_za_izvor():
    """Odluka: isjecci.py ne gleda `izvor` riječi (nema kazne)."""
    tekst = (ROOT / "shofe-montaza" / "scripts" / "isjecci.py").read_text(encoding="utf-8")
    assert "čuo samo" not in tekst and '"parakeet"' not in tekst
