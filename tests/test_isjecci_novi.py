"""M12.1c: manje od 5 isječaka s ocjenom ≥ 7 → Claude jednom sam traži nove (isjecci.py provjeri, exit 1),
upozorenja na početak koji treba kontekst („Naime, …", „Hvala lijepa gospodine …, osnovna ideja") i trajanje s
izrezima.

Šest zasebnih agenata (2 × Opus 5.5, 4 × Sonnet 5.5) radilo je „Clips for social media" na paketu #153 s ovom
verzijom; njihov rad je u tests/fixtures/isjecci/ocjene_m12c_*.json (CLI ponašanje `provjeri`/`novi` testira
tests/test_isjecci.py)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures" / "isjecci"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import isjecci as I  # noqa: E402
import mjerenje_isjecaka as mi  # noqa: E402

AGENTI = ("m12c_opus1", "m12c_opus2", "m12c_sonnet1", "m12c_sonnet2", "m12c_sonnet3", "m12c_sonnet4")


def rijeci(tekst, t=0.0, pauza=0.08, g="G1"):
    out = []
    for tok in tekst.split():
        d = 0.1 + 0.05 * len(tok)
        out.append({"w": tok, "s": round(t, 3), "e": round(t + d, 3), "p": 0.9, "g": g})
        t += d + pauza
    return out


def snimka(tekst):
    return I.Snimka(rijeci(tekst))


def isjecak(sn, od_rijeci, do_rijeci=None):
    b = len(sn.words) - 1 if do_rijeci is None else do_rijeci
    return {"id": "K1", "rijeci": [od_rijeci, b], "od": sn.words[od_rijeci]["s"], "do": sn.words[b]["e"]}


# --- početak koji treba kontekst -----------------------------------------------------------------------------

def test_naime_na_pocetku():
    sn = snimka("Porez je važan. Naime, temeljni posao poreznih vlasti je naplata poreza na imovinu.")
    k = 3   # „Naime,"
    assert sn.words[k]["w"] == "Naime,"
    up = I.upozorenja_pocetka(sn, isjecak(sn, k))
    assert len(up) == 1 and "počinje s „Naime,“" in up[0] and "--umjesto K1" in up[0]
    # od početka prve rečenice: ništa
    assert I.upozorenja_pocetka(sn, isjecak(sn, 0)) == []


@pytest.mark.parametrize("tekst, pozdrav, prva", [
    ("Hvala lijepa gospodine predsedavajući, osnovna ideja Europske unije je solidarnost.", 4, "osnovna"),
    ("Bok ljudi, danas čistimo filter klime u dva koraka.", 2, "danas"),
    ("Poštovana gospođo predsjedavajuća, porezi se moraju plaćati svugdje.", 3, "porezi"),
])
def test_pozdrav_na_pocetku_recenice(tekst, pozdrav, prva):
    sn = snimka(tekst)
    k = I.pozdrav_na_pocetku(sn.words, 0, len(sn.words) - 1)
    assert k == pozdrav - 1 and sn.words[k + 1]["w"] == prva
    up = I.upozorenja_pocetka(sn, isjecak(sn, 0))
    assert len(up) == 1 and "počinje pozdravom" in up[0] and f"počinje s „{prva}“" in up[0]
    izrez = json.loads("{" + up[0].split("{", 1)[1].split("}")[0] + "}")
    assert izrez["od"] < sn.words[0]["s"] and sn.words[k]["e"] < izrez["do"] < sn.words[k + 1]["s"]
    # s tim izrezom upozorenje nestane
    c = isjecak(sn, 0)
    c["izrezi"] = [izrez]
    assert I.upozorenja_pocetka(sn, c) == []


@pytest.mark.parametrize("tekst", [
    "Hvala vam što ste došli na naš podcast, danas je tema klima.",   # pozdrav s riječima sadržaja do zareza
    "Filter klime, to je prva stvar koju treba očistiti.",            # nije pozdrav
    "Gospodine predsjedniče, hvala.",                                  # cijela rečenica je pozdrav (je_pozdrav)
    "Hvala lijepa.",
    "Kad sam prvi put došao u Kutinu, sve je bilo drukčije nego danas i to mi se sviđa.",
])
def test_nije_pozdrav_na_pocetku(tekst):
    sn = snimka(tekst)
    assert I.pozdrav_na_pocetku(sn.words, 0, len(sn.words) - 1) is None


def test_trajanje_s_izrezima():
    c = {"od": 100.0, "do": 163.0, "trajanje": 63.1}
    assert I.trajanje_s_izrezima(c) == 63.1
    c["izrezi"] = [{"od": 120.0, "do": 125.2}]
    assert I.trajanje_s_izrezima(c) == 57.9
    # preklopljeni izrezi jednom, izrez izvan isječka ne broji, pokvaren se preskače
    c["izrezi"] = [{"od": 120.0, "do": 125.0}, {"od": 124.0, "do": 126.0}, {"od": 10.0, "do": 20.0}, {"od": "x"}]
    assert I.trajanje_s_izrezima(c) == 57.1
    c["izrezi"] = [{"od": 95.0, "do": 101.0}]   # dio prije početka
    assert I.trajanje_s_izrezima(c) == 62.1


# --- šest agenata na pravom govoru ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rad(tmp_path_factory):
    out = tmp_path_factory.mktemp("isjecci_novi")
    (r,) = mi.uvoz(FIX / "paket_g1.json.gz", out)
    return r


def test_spremljeni_agenti_m12c():
    for ime in AGENTI:
        o = json.loads((FIX / f"ocjene_{ime}.json").read_text(encoding="utf-8"))
        assert o["shofe"] == "0.99.4" or o["shofe"].startswith("0.99.")
        zivi = [c for c in o["isjecci"] if c.get("status") != "odbacen"]
        assert len(zivi) >= 10 and all(isinstance(c["ocjena"], (int, float)) for c in zivi)
        dobrih = sum(c["ocjena"] >= 7 for c in zivi)
        # pravilo M12.1c: tko je imao < 5 dobrih, jednom je sam pokrenuo novi (i samo jednom)
        if dobrih < 5:
            assert o["novi_pokrenut"] == 1, ime
            assert len(zivi) >= 15
        assert o["novi_pokrenut"] <= 1


def test_ukus_m12c(rad):
    """Brojke iz ODLUKE.md (M12.1c): ≥ 7 i po pravilima; novi je dodao kandidate, ali nijedan ≥ 7."""
    zapisi = {z["ime"]: z for z in mi.ukus(rad, [FIX / f"ocjene_{x}.json" for x in AGENTI], ispis=lambda *a, **k: None)}
    assert {k: z["za_objavu"] for k, z in zapisi.items()} == {
        "m12c_opus1": 5, "m12c_opus2": 3, "m12c_sonnet1": 5, "m12c_sonnet2": 6, "m12c_sonnet3": 4, "m12c_sonnet4": 3}
    assert {k: z["novi"] for k, z in zapisi.items()} == {
        "m12c_opus1": 0, "m12c_opus2": 1, "m12c_sonnet1": 0, "m12c_sonnet2": 0, "m12c_sonnet3": 1, "m12c_sonnet4": 1}
    # agenti s novim krugom (posljednja verzija s upozorenjima na početak): po pravilima ≥ 9 / 10
    for k in ("m12c_opus2", "m12c_sonnet3", "m12c_sonnet4"):
        assert zapisi[k]["objavljivo"] >= 9 and zapisi[k]["ukupno_kandidata"] >= 15
    t = mi.tablica_ukusa(list(zapisi.values()))
    assert "| kandidata | novi |" in t and "| 1× |" in t


def test_upozorenja_na_radu_agenata(rad):
    """Upozorenja na početak hvataju upravo dva promašaja po pravilima iz prvog kruga (Sonnet „Naime," i
    „Hvala lijepa gospodine predsedavajući,"), a nijedan od ostalih isječaka svih šest agenata."""
    words = json.loads((Path(rad) / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    sn = I.Snimka(words)
    nadjeno = []
    for ime in AGENTI:
        o = json.loads((FIX / f"ocjene_{ime}.json").read_text(encoding="utf-8"))
        for c in o["isjecci"]:
            a = next(i for i, w in enumerate(words) if w["s"] >= c["od"] - 0.06)
            b = max(i for i, w in enumerate(words) if w["e"] <= c["do"] + 0.06)
            d = dict(c, rijeci=[a, b])
            for u in I.upozorenja_pocetka(sn, d):
                nadjeno.append((ime, c["id"], "pozdrav" if "pozdravom" in u else "nastavlja"))
    assert sorted(nadjeno) == [("m12c_sonnet1", "K1", "nastavlja"), ("m12c_sonnet2", "K5", "pozdrav")]
