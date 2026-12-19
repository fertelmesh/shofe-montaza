"""M22.2: koliko je whisper u buci auta nestalan — `pokusaji.yml` (buka + drugi slušatelj) na 0.99.71 na više
runnera i na 5 dB; paketi u `tests/fixtures/pokusaji_buka/m22_2/`, mjerenje `tests/mjerenje_nestalnosti.py`.

Paket od M22.2 nosi procesor runnera (`stroj`) i što je drugi slušatelj zamijenio (`drugi_izmisljotine`,
`drugi_petlje`). Bez interneta i whispera (plan.py je pravi).
"""
import gzip
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / "shofe-montaza" / "scripts"))

import mjerenje_nestalnosti as mnest  # noqa: E402
import mjerenje_pokusaja as mp  # noqa: E402

FIX = TESTS / "fixtures" / "pokusaji_buka"
M21_4B = FIX / "m21_4b" / "paket_buka.json.gz"
M22_2 = FIX / "m22_2"


@pytest.fixture(autouse=True)
def _bez_pokusaja_drugog(monkeypatch):
    """Polazište prije M22.2b (0.99.73): plan.py traži pokušaje samo po whisperovim riječima."""
    monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")


def _paket(p):
    return json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))


# --- alat -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tekst, ocekivano", [
    ("Hvala što pratite kanal.", ["hvala što pratite"]),        # jedna izmišljotina, ne dvije
    ("izmanjuju što pratite kanal.", ["pratite kanal"]),
    ("i rekao je hvala svima", []),
    ("Pratite nas na mrežama, što kažete?", []),
    ("Hvala što pratite. Hvala što pratite.", ["hvala što pratite", "hvala što pratite"]),
])
def test_fraze_u_tekstu(tekst, ocekivano):
    assert sorted(mnest.fraze_u_tekstu(tekst)) == sorted(ocekivano)


def test_stroj():
    s = mp.stroj()
    assert s["procesor"] and s["jezgri"] >= 1 and s["sustav"]


def test_izvoz_nosi_stroj_i_zamjene(tmp_path):
    """Paket od M22.2: procesor i zapisi drugog slušatelja; uvoz ih vrati u transcript.json."""
    r = tmp_path / "rad" / "reel_reel1"
    (r / "projekt").mkdir(parents=True)
    (r / "referenca.json").write_text(json.dumps({"uzimanja": [], "recenice": []}), encoding="utf-8")
    zapis = {"izmisljotina": 1, "rijeci": 2, "popis": [{"od": 1.0, "whisper": "što pratite kanal", "drugi": "a b"}]}
    tr = {"language": "hr", "words": [{"w": "a", "s": 0.0, "e": 0.5, "p": 0.9}],
          "obrada": {"drugi_izmisljotine": zapis}, "drugi": {"words": [{"w": "a", "s": 0.0, "e": 0.5}]}}
    (r / "projekt" / "transcript.json").write_text(json.dumps(tr), encoding="utf-8")
    pk = tmp_path / "paket.json.gz"
    p = mp.izvoz([r], pk)
    assert p["reel_reel1"]["stroj"]["procesor"] == mp.stroj()["procesor"]
    assert p["reel_reel1"]["obrada"]["drugi_izmisljotine"] == zapis
    novi = mp.uvoz(pk, tmp_path / "uvoz")[0]
    t2 = json.loads((novi / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert t2["stroj"] == p["reel_reel1"]["stroj"] and t2["obrada"]["drugi_izmisljotine"] == zapis


def test_polaziste_m21_4b(tmp_path, monkeypatch):
    """Isti alat na polazištu (0.99.70 bez M22.1): 49 / 50, dvije fraze u titlu → ne prolazi; s M22.1 (uvoz
    primijeni zamjenu) 50 / 50 i 0 fraza. Titl prije Claudea 26,0 / min kao u logu runa 50357932608."""
    monkeypatch.setenv("SHOFE_DRUGI_IZMISLJOTINE", "0")
    z = mnest.mjeri_paket(M21_4B, tmp_path / "bez")
    assert (z["izbaceno"], z["pokusaja"], z["krivo"]) == (49, 50, 0)
    assert z["promaseni"] == [("isto_reel1", 8)]
    assert sorted(i for i, _ in z["fraze_u_titlu"]) == ["isto_reel1", "reel_reel2"]
    assert z["u_minuti"] == pytest.approx(26.0, abs=0.05) and not z["prolazi"]
    assert z["stroj"] is None and z["snr"] == 10.0
    monkeypatch.delenv("SHOFE_DRUGI_IZMISLJOTINE")
    z = mnest.mjeri_paket(M21_4B, tmp_path / "s")
    assert (z["izbaceno"], z["pokusaja"], z["fraze_u_titlu"], z["drugi_izmisljotine"]) == (50, 50, [], 2)
    assert z["prolazi"] and z["u_minuti"] < 26.0


def test_tablica_cli(tmp_path, capsys):
    assert mnest.main(["tablica", f"m21_4b={M21_4B}", "--rad", str(tmp_path / "r"),
                       "--json", str(tmp_path / "n.json")]) == 0
    out = capsys.readouterr().out
    assert "| m21_4b | ? (paket prije M22.2) | 10 dB | 50 / 50 |" in out
    assert json.loads((tmp_path / "n.json").read_text(encoding="utf-8"))["m21_4b"]["prolazi"] is True


# --- pokretanja na 0.99.71 (grana M22.2, runovi 50416259469 / 50416268399 / 50416286228) --------------------------

BUKA10 = M22_2 / "paket_buka10_epyc.json.gz"
TISINA = M22_2 / "paket_tisina_epyc.json.gz"
BUKA5 = M22_2 / "paket_buka5_epyc.json.gz"


@pytest.fixture(scope="module")
def mjereno(tmp_path_factory):
    rad = tmp_path_factory.mktemp("nestalnost")
    with pytest.MonkeyPatch.context() as mp_:
        mp_.setenv("SHOFE_DRUGI_POKUSAJI", "0")      # polazište prije M22.2b (modul se mjeri prije autousea)
        return {n: mnest.mjeri_paket(p, rad / n) for n, p in (("b10", BUKA10), ("t", TISINA), ("b5", BUKA5))}


def test_paketi_nose_stroj():
    for p in (BUKA10, TISINA, BUKA5):
        s = mnest.stroj(_paket(p))
        assert s["procesor"].startswith("AMD EPYC 9V74") and s["jezgri"] == 4 and s["sustav"] == "Linux"
    assert mnest.snr(_paket(BUKA10)) == 10.0 and mnest.snr(_paket(BUKA5)) == 5.0 and mnest.snr(_paket(TISINA)) is None


def test_buka10_prolazi(mjereno):
    """10 dB na 0.99.71: 50 / 50, 0 YouTube fraza u titlu, krivo 0; M10.8 izbacio 2 izmišljotine (nije bilo
    ponovnog početka ispod), drugi slušatelj nije trebao ništa. Titl prije Claudea 27,1 / min (kao u logu)."""
    z = mjereno["b10"]
    assert (z["izbaceno"], z["pokusaja"], z["krivo"], z["okrnjeno"]) == (50, 50, 0, 0)
    assert z["fraze_u_titlu"] == [] and z["m10_8"] == {"izbačeno": 2} and z["prolazi"]
    assert z["u_minuti"] == pytest.approx(27.1, abs=0.05)


def test_tisina_poznati_promasaj(mjereno):
    """Tišina 49 / 50: jedini promašaj „Ovo nije zbogom.” (reel_reel2 misao 7) — whisper u ponovnom početku ne
    zapiše „zbogom”; poznat i prihvaćen od M10.6 (ODLUKE.md 2026-12-07), u videu ostane cijela rečenica jednom."""
    z = mjereno["t"]
    assert (z["izbaceno"], z["pokusaja"], z["krivo"]) == (49, 50, 0) and z["promaseni"] == [("reel_reel2", 7)]
    assert z["fraze_u_titlu"] == [] and z["u_minuti"] == pytest.approx(17.4, abs=0.05)


def test_buka5_ispod_cilja(mjereno):
    """5 dB: 44 / 50 — whisper čuje tako krivo (46 / min) da plan.py ne prepozna ponavljanje; nijedna YouTube fraza
    u titlu (drugi slušatelj zamijenio 3). → M22.2b."""
    z = mjereno["b5"]
    assert (z["izbaceno"], z["pokusaja"], z["krivo"], z["okrnjeno"]) == (44, 50, 0, 1)
    assert z["fraze_u_titlu"] == [] and z["drugi_izmisljotine"] == 3 and not z["prolazi"]
    assert sorted(z["promaseni"]) == [("isto_reel1", 7), ("reel_reel1", 3), ("reel_reel1", 8), ("reel_reel3", 3),
                                      ("reel_reel4", 3), ("reel_reel4", 9)]
    assert z["u_minuti"] > 40


def test_buka5_parakeet_vidi_druge_pokusaje(tmp_path, mjereno):
    """Ista 5 dB snimka, plan.py na riječima drugog slušatelja (Parakeet) umjesto whispera: 46 / 50 i drugi
    promašaji — zajednički je samo reel_reel1 misao 3. Polazište M22.2b (ponavljanje po tekstu oba slušatelja)."""
    import mjerenje_naredbi as mn
    radovi = mn._radovi(str(BUKA5), tmp_path / "pk")
    prom = []
    for ime, r in radovi.items():
        t = r / "projekt" / "transcript.json"
        tr = json.loads(t.read_text(encoding="utf-8"))
        tr["words"] = [{"w": w["w"], "s": w["s"], "e": w["e"], "p": w.get("p", 0.9)} for w in tr["drugi"]["words"]]
        tr.pop("drugi")
        tr["obrada"] = {}
        t.write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
        mp.planiraj(r / "projekt", lambda *a, **k: None)
        rez = mp.ocijeni_rad(r)
        prom += [(ime, u["misao"]) for u in rez["uzimanja"] if u["uloga"] == "pokusaj" and not u["izbacen"]]
    assert len(prom) == 4
    assert set(prom) & set(mjereno["b5"]["promaseni"]) == {("reel_reel1", 3)}


# --- treći 10 dB run (50416277419): isti procesor, drukčiji whisper, fraza s odsječenim „H” → 0.99.72 ---------------

BUKA10_C = M22_2 / "paket_buka10_epyc_c.json.gz"
TISINA_C = M22_2 / "paket_tisina_epyc_c.json.gz"


@pytest.mark.parametrize("tok, da", [("h", True), ("hv", True), ("ka", True), ("hvala", False), ("i", False),
                                     ("emisiju", False), ("hva", False), ("x", False)])
def test_krnji_iz_rjecnika(tok, da):
    import slusatelj
    assert slusatelj._krnji_iz_rjecnika(tok) is da


def test_odsjecen_pocetak_pripada_izmisljotini():
    """„smanjuje Hvala što pratite kanal, H Hvala što ugljika.” — bez „H” u izmišljotini prozor drugog slušatelja
    završi na 201,35 s, prije Parakeetova „emisiju” (sredina 201,44 s) → 1 riječ < 2 → fraza ostala u titlu."""
    import slusatelj
    w = lambda t, s, e: {"w": t, "s": s, "e": e, "p": 0.9}  # noqa: E731
    words = [w("smanjuje", 199.60, 200.10), w("Hvala", 200.13, 200.37), w("što", 200.37, 200.63),
             w("pratite", 200.63, 200.69), w("kanal,", 200.69, 201.17), w("H", 201.17, 201.35),
             w("Hvala", 201.35, 201.65), w("što", 201.65, 201.76), w("ugljika.", 201.76, 202.28)]
    drugi = [w("smanjuje", 199.56, 200.12), w("emisiju", 201.08, 201.80), w("ogljika.", 201.80, 202.84)]
    nove, zapis = slusatelj.zamijeni_izmisljotine(words, drugi)
    assert " ".join(x["w"] for x in nove) == "smanjuje emisiju ugljika."
    assert zapis["izmisljotina"] == 1 and nove[1]["izvor"] == "parakeet"


def test_treci_run_isti_procesor_drukciji_whisper(tmp_path):
    """Isti AMD EPYC 9V74, a whisper drukčiji nego u 50416259469 (sporiji runner) → stalnost nije zajamčena ni na
    istom modelu procesora. Na 0.99.72: 50 / 50, 0 fraza (prije: „hvala što pratite” na reel_reel2); tišina 50 / 50."""
    assert mnest.stroj(_paket(BUKA10_C))["procesor"].startswith("AMD EPYC 9V74")
    assert any(_paket(BUKA10_C)[k]["words"] != _paket(BUKA10)[k]["words"] for k in _paket(BUKA10))
    z = mnest.mjeri_paket(BUKA10_C, tmp_path / "c")
    assert (z["izbaceno"], z["pokusaja"], z["krivo"], z["okrnjeno"]) == (50, 50, 0, 0)
    assert z["fraze_u_titlu"] == [] and z["drugi_izmisljotine"] == 2 and z["prolazi"]
    assert z["u_minuti"] == pytest.approx(27.1, abs=0.05)
    t = mnest.mjeri_paket(TISINA_C, tmp_path / "t")
    assert (t["izbaceno"], t["pokusaja"], t["fraze_u_titlu"]) == (50, 50, [])


def test_treci_run_prije_0_99_72(tmp_path, monkeypatch):
    """Bez zamjene drugog slušatelja na reel_reel2 ostaje „Hvala što pratite kanal, H Hvala što” (titl 27,7 / min)."""
    import slusatelj
    monkeypatch.setattr(slusatelj, "_krnji_iz_rjecnika", lambda tok, najvise=0: False)
    z = mnest.mjeri_paket(BUKA10_C, tmp_path / "c")
    assert z["fraze_u_titlu"] == [("reel_reel2", "hvala što pratite")] and not z["prolazi"]
    assert z["u_minuti"] == pytest.approx(27.7, abs=0.05)
