"""M22.2b: ponovljeni pokušaji i po riječima drugog slušatelja (Parakeet) — plan.pokusaji_drugog (0.99.73).

U jakoj buci auta (5 dB) whisper pokušaj i ponovni početak zapiše toliko različito da find_retakes ne vidi
ponavljanje; Parakeet na istom zvuku griješi drukčije. Paketi `tests/fixtures/pokusaji_buka/` (pravi whisper i
Parakeet iz `pokusaji.yml`); plan.py je pravi, bez interneta i modela.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_naredbi as mn  # noqa: E402
import mjerenje_nestalnosti as mnest  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402
import plan  # noqa: E402
import slusatelj  # noqa: E402

FIX = TESTS / "fixtures" / "pokusaji_buka"
M22_2 = FIX / "m22_2"
BUKA5 = M22_2 / "paket_buka5_epyc.json.gz"
TISINA = M22_2 / "paket_tisina_epyc.json.gz"
OSTALI = [M22_2 / "paket_buka10_epyc.json.gz", M22_2 / "paket_buka10_epyc_c.json.gz",
          M22_2 / "paket_tisina_epyc_c.json.gz", FIX / "m21_4b" / "paket_buka.json.gz",
          FIX / "m21_4b" / "paket_tisina.json.gz", FIX / "paket_buka.json.gz", FIX / "paket_tisina.json.gz",
          TESTS / "fixtures" / "ispravak_buka" / "m21_1b3" / "paket_buka.json.gz",
          TESTS / "fixtures" / "naredbe" / "paket_pokusaji170.json.gz",
          TESTS / "fixtures" / "naredbe" / "paket_pokusaji175.json.gz"]


def _w(tekst, od=0.0, korak=0.4, g=None):
    out = []
    for k, t in enumerate(tekst.split()):
        w = {"w": t, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3), "p": 0.9}
        if g:
            w["g"] = g
        out.append(w)
    return out


# --- pokusaji_drugog -------------------------------------------------------------------------------------------

def _garbled():
    """Pokušaj 0–2 s, stanka, ponovni početak od 3 s. Whisper ga čuje iskrivljeno (nema pokušaja), Parakeet dobro."""
    whisper = _w("pa nas jel ijep", 0.0) + _w("danas je lijep dan u gradu i svi su vani", 3.0)
    parakeet = _w("danas je lijep dan", 0.0) + _w("danas je lijep dan u gradu i svi su vani", 3.0)
    return whisper, parakeet


def test_samo_drugi_vidi_pokusaj():
    whisper, parakeet = _garbled()
    assert plan.find_retakes(whisper) == []
    assert plan.find_retakes(parakeet) == [(0, 4)]
    assert plan.pokusaji_drugog(whisper, parakeet, []) == [(0, 4)]


def test_bez_drugog_ili_kratko():
    whisper, parakeet = _garbled()
    assert plan.pokusaji_drugog(whisper, None, []) == []
    assert plan.pokusaji_drugog(whisper, parakeet[:2], []) == []
    assert plan.pokusaji_drugog([], parakeet, []) == []


def test_drugi_govornik_ne():
    """Pokušaj i ponovni početak u whisperovim riječima različitih govornika → ništa (kao find_retakes)."""
    whisper, parakeet = _garbled()
    for w in whisper[:4]:
        w["g"] = "A"
    for w in whisper[4:]:
        w["g"] = "B"
    assert plan.pokusaji_drugog(whisper, parakeet, []) == []


def test_isti_kao_whisper_ne_dodaje():
    """Whisper je isti pokušaj već našao → Parakeetov istih rubova ne dodaje ništa."""
    whisper = _w("danas je lijep dan", 0.0) + _w("danas je lijep dan u gradu i svi su vani", 3.0)
    ret = plan.find_retakes(whisper)
    assert ret == [(0, 4)]
    assert plan.pokusaji_drugog(whisper, whisper, ret) == []


def test_naprijed_drugi_lazni_pocetak():
    """Dva lažna početka (reel_reel1 misao 8 na 5 dB): whisperov ponovni početak padne usred drugog pokušaja,
    Parakeet vidi oba → dodaje se ostatak drugog pokušaja (od whisperova do Parakeetova ponovnog početka), jer ima
    ≥ 2 riječi i stanku prije pravog ponovnog početka."""
    words = (_w("danas je lijep dan", 0.0) + _w("danas je lijep dan u gradu", 2.5)
             + _w("danas je lijep dan u gradu i svi su vani", 6.0))
    assert plan.find_retakes(words) == [(0, 4), (4, 10)]
    ret = [(0, 5)]          # whisper: pokušaj 0–5 (granica riječ prekasno), ostatak drugog pokušaja ostao bi
    assert plan.pokusaji_drugog(words, words, ret) == [(5, 10)]


def test_naprijed_bez_stanke_ne():
    """Parakeetov ponovni početak samo riječ dalje od whisperova, bez stanke (pomak granice) → ništa."""
    whisper = _w("danas je lijep dan", 0.0) + _w("x danas je lijep dan u gradu i svi su vani", 1.6)
    parakeet = _w("danas je lijep dan", 0.0) + _w("y danas je lijep dan u gradu i svi su vani", 1.6)
    ret = [(0, 4)]          # whisper: ponovni početak na „x” (npr. iskrivljena prva riječ)
    nova = plan.pokusaji_drugog(whisper, parakeet, ret)
    assert all(i >= 4 for i, _ in nova) and not any(i == 4 and j == 5 for i, j in nova)


def test_natrag_whisper_poceo_kasnije():
    """Whisper u buci nije čuo prve riječi pokušaja (pokušaj mu počinje kasnije) → dodaje se početak."""
    whisper = (_w("tu smo", 0.0) + _w("Ivan danas je lijep dan", 1.0) + _w("Ivan danas je lijep dan u gradu i", 4.0))
    parakeet = (_w("tu smo", 0.0) + _w("rekao Ivan danas je lijep dan", 0.6)
                + _w("rekao Ivan danas je lijep dan u gradu i", 3.6))
    ret = [(3, 7)]          # whisper: pokušaj od „danas” (kasnije nego stvarno)
    nova = plan.pokusaji_drugog(whisper, parakeet, ret)
    assert (2, 3) in nova


@pytest.mark.parametrize("v, da", [("", True), ("1", True), ("0", False), ("ne", False), ("NE ", False)])
def test_postavka(v, da):
    assert slusatelj.drugi_pokusaji(v) is da


@pytest.mark.parametrize("n, rijec", [(1, "odsječak"), (2, "odsječka"), (4, "odsječka"), (5, "odsječaka"),
                                      (11, "odsječaka"), (12, "odsječaka"), (21, "odsječak"), (23, "odsječka")])
def test_odsjecak_rijec(n, rijec):
    assert plan._odsjecak_rijec(n) == rijec


# --- pravi paketi ----------------------------------------------------------------------------------------------

def _mjeri(paket, rad, monkeypatch, iskljuceno):
    if iskljuceno:
        monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")
    else:
        monkeypatch.delenv("SHOFE_DRUGI_POKUSAJI", raising=False)
    return mnest.mjeri_paket(paket, rad)


def test_buka5_cilj(tmp_path, monkeypatch):
    """Cilj M22.2b: 5 dB 44 → 49 / 50 (≥ 48), krivo 0, okrnjenih isto (1); ostao samo reel_reel1 misao 3 (ni
    whisper ni Parakeet ne vide ponavljanje). Titl prije Claudea 46,4 → 43,2 / min (manje ostataka pokušaja)."""
    z0 = _mjeri(BUKA5, tmp_path / "bez", monkeypatch, True)
    z1 = _mjeri(BUKA5, tmp_path / "sa", monkeypatch, False)
    assert (z0["izbaceno"], z0["pokusaja"], z0["krivo"], z0["okrnjeno"]) == (44, 50, 0, 1)
    assert (z1["izbaceno"], z1["pokusaja"], z1["krivo"], z1["okrnjeno"]) == (49, 50, 0, 1)
    assert z1["promaseni"] == [("reel_reel1", 3)]
    assert z1["u_minuti"] == pytest.approx(43.2, abs=0.05) and z0["u_minuti"] == pytest.approx(46.4, abs=0.05)
    assert z1["fraze_u_titlu"] == []


def test_tisina_zbogom(tmp_path, monkeypatch):
    """Tišina: poznati promašaj od M10.6 („Ovo nije zbogom.”, reel_reel2 misao 7) Parakeet vidi → 49 → 50 / 50."""
    z0 = _mjeri(TISINA, tmp_path / "bez", monkeypatch, True)
    z1 = _mjeri(TISINA, tmp_path / "sa", monkeypatch, False)
    assert z0["promaseni"] == [("reel_reel2", 7)] and z0["izbaceno"] == 49
    assert (z1["izbaceno"], z1["pokusaja"], z1["krivo"], z1["okrnjeno"]) == (50, 50, 0, 0)


@pytest.mark.parametrize("paket", OSTALI, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_ostali_paketi_bez_novih_krivih(paket, tmp_path, monkeypatch):
    """Ostali paketi (10 dB ×3 runnera, tišina, 0.99.60, M21.1b3, #170, #175): pokušaji, krivo i okrnjeno isti."""
    z0 = _mjeri(paket, tmp_path / "bez", monkeypatch, True)
    z1 = _mjeri(paket, tmp_path / "sa", monkeypatch, False)
    for k in ("pokusaja", "izbaceno", "krivo", "okrnjeno"):
        assert z1[k] == z0[k], k
    assert z1["krivo"] == 0


def test_transcript_oznaka_i_ispis(tmp_path, monkeypatch):
    """transcript.txt: „(auto, čuo Parakeet)” uz odsječak koji je izbacio samo pokušaj iz Parakeetovih riječi;
    ispis plan.py ga prebroji. SHOFE_DRUGI_POKUSAJI=0 → nema ni oznake ni ispisa."""
    monkeypatch.delenv("SHOFE_DRUGI_POKUSAJI", raising=False)
    proj = mn._radovi(str(TISINA), tmp_path / "r")["reel_reel2"] / "projekt"
    txt = (proj / "transcript.txt").read_text(encoding="utf-8")
    red = next(x for x in txt.splitlines() if "Ovo nije zbogom." in x)
    assert red.startswith(" X ") and "(auto, čuo Parakeet)" in red
    out = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--prepisi"], capture_output=True,
                         text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONUTF8": "1"})
    assert "vidio samo drugi slušatelj: 1 odsječak" in out.stdout
    monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")
    out = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--prepisi"], capture_output=True,
                         text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONUTF8": "1"})
    assert "vidio samo drugi" not in out.stdout
    assert "čuo Parakeet)" not in (proj / "transcript.txt").read_text(encoding="utf-8")
    ed = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert any("Ovo nije zbogom" in s["tekst"] and s["zadrzi"] for s in ed["odsjecci"])


def test_bez_drugog_isti_edit(tmp_path, monkeypatch):
    """Transkript bez drugog slušatelja (#170: stariji paket) → edit.json posve isti s M22.2b i bez."""
    monkeypatch.delenv("SHOFE_DRUGI_POKUSAJI", raising=False)
    radovi = mn._radovi(str(OSTALI[-2]), tmp_path / "r")
    for ime, r in radovi.items():
        tr = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))
        assert not slusatelj.iz_transkripta(tr)
        e1 = (r / "projekt" / "edit.json").read_text(encoding="utf-8")
        monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")
        mp.planiraj(r / "projekt", lambda *a, **k: None)
        monkeypatch.delenv("SHOFE_DRUGI_POKUSAJI")
        assert (r / "projekt" / "edit.json").read_text(encoding="utf-8") == e1, ime
