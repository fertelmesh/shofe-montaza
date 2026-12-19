"""M22.1: whisperova YouTube izmišljotina u buci auta preko govora koji je drugi slušatelj čuo → njegove riječi.

Polazište (M21.4b, run 50357932608, `tests/fixtures/pokusaji_buka/m21_4b/`): pravi whisper 0.99.70 u buci 10 dB
pokušaji 49 / 50, u titlu „kanal i kanal i Hvala što pratite igrali” (isto_reel1, ponovni početak „… srednjeg reda
Sachin Tendulkar i Rahul Dravid”) i „izmanjuju što pratite kanal.” (reel_reel2, „… smanjuje emisiju ugljika”);
Parakeet na istim mjestima čuje govor i nikad ne napiše frazu. `slusatelj.zamijeni_izmisljotine` /
`transcribe.izmisljotine_drugog_slusatelja` (iza petlji), `mjerenje_pokusaja.izmisljotine_kao_proizvod`.

Cilj (ROADMAP M22.1): obje fraze iz titla, pokušaji 49 → 50 / 50, krivo 0, WER zadržanog ne lošiji; ostali paketi
posve isti ili samo izmišljotine manje. Bez interneta i whispera (plan.py je pravi).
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
import slusatelj  # noqa: E402
import transcribe  # noqa: E402

FIX = TESTS / "fixtures"
M21_4B = FIX / "pokusaji_buka" / "m21_4b" / "paket_buka.json.gz"
M21_4B_T = FIX / "pokusaji_buka" / "m21_4b" / "paket_tisina.json.gz"
BUKA_60 = FIX / "pokusaji_buka" / "paket_buka.json.gz"
TISINA_60 = FIX / "pokusaji_buka" / "paket_tisina.json.gz"
BUKA_63 = FIX / "ispravak_buka" / "m21_1b3" / "paket_buka.json.gz"
P170 = FIX / "naredbe" / "paket_pokusaji170.json.gz"
P175 = FIX / "naredbe" / "paket_pokusaji175.json.gz"
GOVOR = [FIX / "isjecci" / "paket_g1.json.gz", FIX / "isjecci_sabor" / "paket_sabor.json.gz",
         FIX / "demo_m17" / "govor.json.gz"]


@pytest.fixture(autouse=True)
def _bez_pokusaja_drugog(monkeypatch):
    """Polazište prije M22.2b (0.99.73): plan.py traži pokušaje samo po whisperovim riječima."""
    monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": t, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3), "p": 0.9}
            for k, t in enumerate(tekst.split())]


def _paket(p):
    d = json.loads(gzip.decompress(Path(p).read_bytes()).decode("utf-8"))
    out = {}
    for ime, v in d.items():
        if not isinstance(v, dict) or "words" not in v:
            continue
        ws = v["words"]
        if ws and isinstance(ws[0], list):
            ws = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3]} for x in ws]
        out[ime] = (ws, (v.get("drugi") or {}).get("words"))
    if "words" in d:
        out["_"] = (d["words"], None)
    return out


def _tekst(ws):
    return " ".join(w["w"] for w in ws)


# --- pravilo ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tekst, ima", [
    ("Hvala što pratite", True), ("izmanjuju što pratite kanal.", True), ("pratite kanal", True),
    ("Hvala što ste pratili.", True), ("Pretplatite se!", True), ("Titlovi: netko", True),
    ("hvala vam svima", False), ("pratite me na Instagramu", False), ("što pratimo", False),
    ("kanal za navodnjavanje", False), ("Hvala, hvala!", False),
])
def test_ima_frazu(tekst, ima):
    assert slusatelj.ima_frazu(slusatelj.tokeni(tekst)) is ima


def test_izmisljotina_zamijenjena_rijecima_drugog():
    """„kanal i kanal i Hvala što pratite” (dio = fraza + susjedne riječi iz rječnika izmišljotina) → riječi
    drugog između susjednih whisperovih riječi; susjedne whisperove riječi ostaju."""
    w = _w("srednjeg kanal i kanal i Hvala što pratite igrali su dobro")
    d = _w("srednjeg reda, sa kendu car i rachul da vidrali su dobro", korak=0.4 * 10 / 12)
    nove, zapis = slusatelj.zamijeni_izmisljotine(w, d)
    assert zapis["izmisljotina"] == 1
    assert zapis["popis"][0]["whisper"] == "kanal i kanal i Hvala što pratite"
    txt = _tekst(nove)
    assert txt.startswith("srednjeg reda,") and txt.endswith("igrali su dobro") and "pratite" not in txt
    assert all(x.get("izvor") == "parakeet" for x in nove[1:-3]) and "izvor" not in nove[0]
    assert all(a["e"] <= b["s"] + 1e-6 for a, b in zip(nove, nove[1:]))


def test_bez_rijeci_drugog_u_stanci_fraza_nestane():
    """Drugi oko fraze čuje govor (≥ 2 riječi sa susjednima), ali u samoj stanci ništa → fraza samo nestane."""
    w = _w("smanjuje što pratite kanal. ugljika.")
    d = [{"w": "smanjuje", "s": 0.0, "e": 0.3}, {"w": "ugljika.", "s": 1.6, "e": 1.9}]
    nove, zapis = slusatelj.zamijeni_izmisljotine(w, d)
    assert _tekst(nove) == "smanjuje ugljika." and zapis["izmisljotina"] == 1 and zapis["rijeci"] == 0


@pytest.mark.parametrize("whisper, drugi", [
    ("Hvala što pratite kanal i doviđenja", "Hvala što pratite kanal i doviđenja"),   # stvarno rečeno: čuju oba
    ("Hvala što pratite", ""),                                                          # drugi ništa ne čuje
    ("dobro jutro Hvala što pratite", "jutro"),                                         # drugi čuje samo 1 riječ
    ("Hvala vam svima što ste tu", "hvala vam svima što ste tu"),                       # nije fraza
])
def test_nije_za_zamjenu(whisper, drugi):
    w, d = _w(whisper), _w(drugi)
    assert slusatelj.izmisljotine(w, d) == []
    assert slusatelj.zamijeni_izmisljotine(w, d)[0] == w


def test_bez_drugog_isto():
    w = _w("Hvala što pratite kanal")
    assert slusatelj.izmisljotine(w, []) == [] and slusatelj.zamijeni_izmisljotine(w, None)[0] == w


def test_izmisljotine_u_transcribe():
    w = _w("srednjeg kanal i Hvala što pratite igrali")
    drugi = {"motor": "parakeet", "words": _w("srednjeg reda, sa kendu car i rachul igrali", korak=0.35)}
    obrada, ispis = {}, []
    nove = transcribe.izmisljotine_drugog_slusatelja(w, drugi, obrada, ispis=lambda *x, **k: ispis.append(x[0]),
                                                     okolina="")
    assert obrada["drugi_izmisljotine"]["izmisljotina"] == 1 and any(x.get("izvor") == "parakeet" for x in nove)
    assert "izmišljotina s YouTube titlova zamijenjena" in ispis[0] and "Hvala što pratite" in ispis[0]
    obrada = {}
    assert transcribe.izmisljotine_drugog_slusatelja(w, drugi, obrada, okolina="0") == w and obrada == {}
    assert transcribe.izmisljotine_drugog_slusatelja(w, {"words": []}, obrada, okolina="") == w and obrada == {}


def test_transcribe_redoslijed():
    """Iza rupa i petlji (petlja „Hvala i Hvala …” ima prednost: drugo pravilo, isti izvor riječi)."""
    src = (SCRIPTS / "transcribe.py").read_text(encoding="utf-8")
    a = src.index("words = petlje_drugog_slusatelja(words, drugi, obrada)")
    b = src.index("words = izmisljotine_drugog_slusatelja(words, drugi, obrada)")
    assert 0 < b - a < 120


# --- paketi -----------------------------------------------------------------------------------------------------

def test_izmisljotine_na_paketima():
    """Na svim paketima s drugim slušateljem samo tri mjesta, sva u buci (Parakeet frazu nikad ne napiše)."""
    nadjeno = []
    for p in [M21_4B, M21_4B_T, BUKA_60, TISINA_60, BUKA_63, P170, P175]:
        for ime, (ws, d) in _paket(p).items():
            assert not slusatelj.ima_frazu(slusatelj.tokeni(_tekst(d or [])))
            for x in slusatelj.zamijeni_izmisljotine(ws, d)[1]["popis"]:
                nadjeno.append((p.parent.name, ime, x["whisper"], x["drugi"]))
    assert nadjeno == [
        ("m21_4b", "isto_reel1", "kanal i kanal i Hvala što pratite", "reda sa kendu car i rachul da"),
        ("m21_4b", "reel_reel2", "što pratite kanal", "emisiju"),
        ("pokusaji_buka", "reel_reel2", "što pratite kanal što pratite kanal", "emisiju"),
    ]


@pytest.mark.parametrize("paket", GOVOR, ids=lambda p: p.parent.name)
def test_govor_bez_drugog(paket):
    """Govor bez drugog slušatelja (VoxPopuli s pravim „Hvala što pratite kanal”, Sabor, M17): ništa."""
    for _ime, (ws, _d) in _paket(paket).items():
        assert slusatelj.zamijeni_izmisljotine(ws, _d)[1]["izmisljotina"] == 0


def _ukupno(paket, rad):
    z = {"pokusaja": 0, "izbaceno": 0, "krivo": 0, "okrnjeno": 0}
    wer, txt = {}, {}
    for ime, r in mn._radovi(str(paket), rad).items():
        rez = mp.ocijeni_rad(r)
        for k in z:
            z[k] += rez[k]
        wer[ime] = rez["wer_zadrzano"]
        txt[ime] = (r / "projekt" / "transcript.txt").read_text(encoding="utf-8")
    return z, wer, txt


def test_m21_4b_buka(tmp_path, monkeypatch):
    """Cilj M22.1: pokušaji 49 → 50 / 50, krivo 0, okrnjenih 0; obje fraze iz titla; WER zadržanog bolji na oba
    promijenjena reela, ostali posve isti."""
    monkeypatch.setenv("SHOFE_DRUGI_IZMISLJOTINE", "0")
    z0, wer0, txt0 = _ukupno(M21_4B, tmp_path / "bez")
    monkeypatch.delenv("SHOFE_DRUGI_IZMISLJOTINE")
    z1, wer1, txt1 = _ukupno(M21_4B, tmp_path / "sa")
    assert z0 == {"pokusaja": 50, "izbaceno": 49, "krivo": 0, "okrnjeno": 0}
    assert z1 == {"pokusaja": 50, "izbaceno": 50, "krivo": 0, "okrnjeno": 0}
    assert sorted(i for i in txt0 if "pratite" in txt0[i].lower()) == ["isto_reel1", "reel_reel2"]
    assert not any("pratite" in t.lower() for t in txt1.values())
    assert sorted(i for i in txt0 if txt0[i] != txt1[i]) == ["isto_reel1", "reel_reel2"]
    for i in ("isto_reel1", "reel_reel2"):
        assert wer1[i] < wer0[i], i
    assert "[čuo samo Parakeet: „kendu car i rachul da”]" in txt1["isto_reel1"]


def test_isto_reel1_misao_8(tmp_path):
    """Pokušaj misli 8 („Udarači srednjeg reda Sachin Tendulkar i Rahul”) sad izbačen: plan.py vidi ponovni
    početak u riječima drugog slušatelja."""
    r = mn._radovi(str(M21_4B), tmp_path / "r")["isto_reel1"]
    u = [x for x in mp.ocijeni_rad(r)["uzimanja"] if x["misao"] == 8]
    assert u[0]["uloga"] == "pokusaj" and u[0]["izbacen"]
    tr = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert tr["obrada"]["drugi_izmisljotine"]["izmisljotina"] == 1


@pytest.mark.parametrize("paket", [M21_4B_T, BUKA_60, TISINA_60, BUKA_63, P170, P175],
                         ids=lambda p: f"{p.parent.name}/{p.name}")
def test_ostali_paketi(paket, tmp_path, monkeypatch):
    """Ostali paketi: pokušaji i WER posve isti; tekst drukčiji samo na reel_reel2 u buci 0.99.60 (izmišljotina)."""
    monkeypatch.setenv("SHOFE_DRUGI_IZMISLJOTINE", "0")
    z0, wer0, txt0 = _ukupno(paket, tmp_path / "bez")
    monkeypatch.delenv("SHOFE_DRUGI_IZMISLJOTINE")
    z1, wer1, txt1 = _ukupno(paket, tmp_path / "sa")
    assert z0 == z1
    drukciji = sorted(i for i in txt0 if txt0[i] != txt1[i])
    if paket == BUKA_60:
        assert drukciji == ["reel_reel2"] and wer1["reel_reel2"] < wer0["reel_reel2"]
        assert "pratite" not in txt1["reel_reel2"].lower()
    else:
        assert drukciji == [] and wer0 == wer1
