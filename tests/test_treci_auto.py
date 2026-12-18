"""M21.1a: treći slušatelj u buci auta (tests/treci_auto.py) — bez modela."""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shofe-montaza" / "scripts"))

import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_poluglasova as mp  # noqa: E402
import treci_auto as ta  # noqa: E402

KORIJEN = Path(__file__).resolve().parent.parent
SKUP = KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m20_3c"


def _skup(uvjet="buka"):
    return json.loads((SKUP / f"skup_{uvjet}.json").read_text(encoding="utf-8"))


def test_komadi_spajaju_susjedne_odsjecke():
    ods = [{"od": 1.0, "do": 5.0}, {"od": 5.5, "do": 9.0}, {"od": 15.0, "do": 20.0}]
    k = ta.komadi_odsjecaka(ods)
    assert len(k) == 2
    assert k[0] == (0.85, 9.15)
    assert k[1] == (14.85, 20.15)


def test_komadi_najdulje_30_s_i_bez_preklapanja():
    ods = [{"od": i * 6.0, "do": i * 6.0 + 5.6} for i in range(12)]      # 70 s govora, stanke 0,4 s
    k = ta.komadi_odsjecaka(ods, trajanje=71.0)
    assert all(b - a <= 30.0 + 2 * ta.RUB + 1e-6 for a, b in k)
    assert all(k[i][1] <= k[i + 1][0] for i in range(len(k) - 1))
    assert k[0][0] == 0.0 and k[-1][1] <= 71.0
    dug = ta.komadi_odsjecaka([{"od": 0.0, "do": 75.0}])                  # jedan predug odsječak → jednaki dijelovi
    assert len(dug) == 3 and all(b - a <= 25.0 + 2 * ta.RUB + 1e-6 for a, b in dug)


def test_komadi_skupa_pokrivaju_sve_zadrzano():
    for uvjet in ("buka", "tisina"):
        for r in _skup(uvjet).values():
            k = ta.komadi_odsjecaka(r["odsjecci"])
            for s in r["odsjecci"]:
                assert any(a <= s["od"] and s["do"] <= b for a, b in k), s
            assert all(b - a <= 30.0 + 2 * ta.RUB + 1e-6 for a, b in k)


def test_mapa_reela():
    assert ta.mapa_reela("buka", "reel_reel3") == Path("buka/reel/reel3")
    assert ta.mapa_reela(".", "isto_reel1") == Path("isto/reel1")


def test_provjeri_referencu():
    r = {"referenca": "Prva rečenica. Druga."}
    ta.provjeri_referencu(r, {"recenice": [{"t": "Prva rečenica."}, {"t": "Druga."}]})
    with pytest.raises(SystemExit):
        ta.provjeri_referencu(r, {"recenice": [{"t": "Nešto drugo."}]})


def test_mjeri_slusa_samo_zadrzano(tmp_path):
    skup = {"reel_reel1": {"referenca": "Jedan dva.", "izvor": "test",
                           "odsjecci": [{"id": 1, "od": 1.0, "do": 2.0}, {"id": 2, "od": 6.0, "do": 7.0}]}}
    d = tmp_path / "reel" / "reel1"
    d.mkdir(parents=True)
    (d / "referenca.json").write_text(json.dumps({"recenice": [{"t": "Jedan dva."}]}), encoding="utf-8")
    mp.pisi_wav(d / "govor.wav", np.zeros(ta.SR * 9, np.float32))
    duljine = []

    def prepoznaj(x):
        duljine.append(len(x) / ta.SR)
        return ["jedan", "dva"][len(duljine) - 1]
    r = ta.mjeri(skup, tmp_path, "canary", prepoznaj=prepoznaj, ispis=lambda *a, **k: None)
    assert r["reelovi"]["reel_reel1"]["tekst"] == "jedan dva"
    assert r["reelovi"]["reel_reel1"]["komada"] == 2
    assert r["reelovi"]["reel_reel1"]["priprema"]["filtar_hz"] is None
    assert duljine == pytest.approx([1.3, 1.3], abs=0.01)
    assert r["model"] == "canary" and r["minuta_zvuka"] == pytest.approx(2.6 / 60, abs=0.01)


def test_provjeri_buku(tmp_path):
    ta.provjeri_buku(tmp_path)                                            # tišina: nema buka.json
    (tmp_path / "buka.json").write_text(json.dumps({"izvor_buke": "DEMAND TCAR (auto u vožnji)"}), encoding="utf-8")
    ta.provjeri_buku(tmp_path)
    (tmp_path / "buka.json").write_text(json.dumps({"izvor_buke": "sintetska (motor)"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        ta.provjeri_buku(tmp_path)


def test_zvuk_kao_proizvod_filtrira_tutnjavu(tmp_path):
    t = np.arange(ta.SR * 6) / ta.SR
    govor = 0.05 * np.sin(2 * np.pi * 1000 * t) * (np.sin(2 * np.pi * 3 * t) > 0)
    tut = 0.5 * np.sin(2 * np.pi * 40 * t)
    mp.pisi_wav(tmp_path / "cist.wav", govor.astype(np.float32))
    mp.pisi_wav(tmp_path / "auto.wav", (govor + tut).astype(np.float32))
    _, p = ta.zvuk_kao_proizvod(tmp_path / "cist.wav", ispis=lambda *a, **k: None)
    assert not p["filtar_hz"]
    x, p = ta.zvuk_kao_proizvod(tmp_path / "auto.wav", ispis=lambda *a, **k: None)
    assert p["filtar_hz"] == 200
    assert np.sqrt(np.mean(x ** 2)) < 0.2                               # tutnjava 40 Hz (RMS 0,35) skoro nestala


def test_ocjena_na_skupu_m20_3c():
    skup = _skup("buka")
    ref = ta.ocijeni(skup, {"model": "ref", "reelovi": {i: {"tekst": r["referenca"]} for i, r in skup.items()}})
    wh = ta.ocijeni(skup, {"model": "whisper", "reelovi": {i: {"tekst": mi._tekst(r)} for i, r in skup.items()}})
    pk = ta.ocijeni(skup, {"model": "pk", "reelovi": {i: {"tekst": " ".join(mi.parakeet_tokeni(r)[0])}
                                                     for i, r in skup.items()}})
    # isti titl prije Claudea i iste Parakeetove oznake kao M20.3c
    assert ref["zbroj"]["pogrešaka whisper"] == wh["zbroj"]["pogrešaka whisper"] > 250
    oba = ref["oba_krivo"]["rijeci"]
    assert oba == ref["zbroj"]["oba motora isto"] + ref["zbroj"]["oba krivo"] > 150
    # referenca kao kandidat: sve točno, bez šuma → prolazi; whisper sam i Parakeet sam ne čuju ništa od toga
    assert ref["oba_krivo"]["udio"] == 1.0 and ref["prolazi"] and ref["wer"]["treći"] == 0.0
    assert wh["oba_krivo"]["treci_tocno"] == 0 and not wh["prolazi"]
    assert pk["oba_krivo"]["treci_tocno"] == 0 and not pk["prolazi"]
    assert pk["zbroj"]["treći krivo gdje whisper točno"] == pk["zbroj"]["Parakeet krivo gdje whisper točno"]
    md = ta.tablica([ref, wh])
    assert "oba motora krivo (isto + drukčije)" in md and "**prolazi**" in md


def test_ocjena_bez_kandidata_za_reel():
    skup = _skup("tisina")
    ime = next(iter(skup))
    r = ta.ocijeni(skup, {"model": "x", "reelovi": {ime: {"tekst": skup[ime]["referenca"]}}})
    assert len(r["nema"]) == len(skup) - 1
    assert r["minuta"] == pytest.approx(skup[ime]["minuta"], abs=0.01)


def test_izvoz_uvoz(tmp_path):
    t = tmp_path / "treci.json"
    t.write_text(json.dumps({"model": "large-v3", "reelovi": {"reel_reel1": {"tekst": "čuo šum"}}},
                            ensure_ascii=False), encoding="utf-8")
    buf = io.StringIO()
    with redirect_stdout(buf):
        ta.main(["izvoz", str(t)])
    log = tmp_path / "log.txt"
    log.write_text("\n".join("2026-12-17T08:00:00.000Z " + r for r in buf.getvalue().splitlines()), encoding="utf-8")
    ta.main(["uvoz", str(log), str(tmp_path / "natrag.json")])
    assert json.loads((tmp_path / "natrag.json").read_text(encoding="utf-8"))["reelovi"]["reel_reel1"]["tekst"] == "čuo šum"


def test_workflow_isti_zvuk_kao_pokusaji():
    wf = (KORIJEN / ".github" / "workflows" / "slusatelji_auto.yml").read_text(encoding="utf-8")
    pok = (KORIJEN / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "make_pokusaji.py reel --reelova 4 --minuta 3 --izvor fleurs_izvor --sjeme 11" in wf
    assert "--isto-citanje --sjeme 29" in wf and "--isto-citanje --sjeme 29" in pok
    assert "--snr 10 --izvor demand_izvor" in wf
    assert "fleurs-hr_hr-test-v1" in wf and "demand-tcar-16k-v1" in wf
    for m in ta.MODELI:
        assert m in wf


MJERENO = KORIJEN / "tests" / "fixtures" / "treci_auto"


def _mjereno(ime):
    return json.loads((MJERENO / ime).read_text(encoding="utf-8"))


def test_m21_1a_rezultat_buka():
    """M21.1a (PR #272): u buci samo Canary fp32 prolazi prag; int8 ne napiše ništa, large-v3 25 % i prespor."""
    skup = _skup("buka")
    fp32 = ta.ocijeni(skup, _mjereno("canary_fp32_buka.json"))
    int8 = ta.ocijeni(skup, _mjereno("canary_int8_buka.json"))
    lv3 = ta.ocijeni(skup, _mjereno("large-v3_buka.json"))
    assert fp32["prolazi"] and fp32["oba_krivo"]["udio"] >= 0.30
    assert fp32["wer"]["treći"] < 0.17 < 0.25 < fp32["wer"]["whisper"]
    assert not int8["prolazi"] and int8["wer"]["treći"] > 0.9
    assert sum(len(r["tekst"].split()) for r in _mjereno("canary_int8_buka.json")["reelovi"].values()) < 200
    assert not lv3["prolazi"] and 0.2 <= lv3["oba_krivo"]["udio"] < 0.30
    assert _mjereno("large-v3_buka.json")["s_po_minuti"] > 60 > 15 < _mjereno("canary_fp32_buka.json")["s_po_minuti"]
    for ime in ("canary_fp32_buka.json", "large-v3_buka.json"):
        assert all(r["priprema"]["filtar_hz"] == 200 for r in _mjereno(ime)["reelovi"].values())


def test_m21_1a_rezultat_tisina():
    skup = _skup("tisina")
    int8 = ta.ocijeni(skup, _mjereno("canary_int8_tisina.json"))
    lv3 = ta.ocijeni(skup, _mjereno("large-v3_tisina.json"))
    assert int8["wer"]["treći"] < int8["wer"]["whisper"] and not int8["prolazi"]
    assert lv3["oba_krivo"]["udio"] < 0.10


# --- M21.2a: treći slušatelj na zvuku 0.99.63+ (DPDFNet2 + 50 % izvornog) ------------------------------------------

@pytest.fixture
def bez_prekidaca(monkeypatch):
    import transcribe as tr
    for k in list(tr.MJERNI_PREKIDACI) + ["SHOFE_CISCENJE_MODEL", "SHOFE_CISCENJE_MIJES", "SHOFE_BUKA_WHISPER_ULAZ",
                                          "SHOFE_PREPOZNAVANJE_BUKA", "SHOFE_CISCENJE_PRIGUSENJE"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(tr, "_MODEL_DOSTUPAN", {})
    return tr


def _auto_wav(tmp_path):
    t = np.arange(ta.SR * 6) / ta.SR
    govor = 0.05 * np.sin(2 * np.pi * 1000 * t) * (np.sin(2 * np.pi * 3 * t) > 0)
    tut = 0.5 * np.sin(2 * np.pi * 40 * t)
    mp.pisi_wav(tmp_path / "cist.wav", govor.astype(np.float32))
    mp.pisi_wav(tmp_path / "auto.wav", (govor + tut).astype(np.float32))
    return tmp_path / "cist.wav", tmp_path / "auto.wav"


def test_zvuk_mijes_kao_whisper_u_proizvodu(tmp_path, monkeypatch, bez_prekidaca):
    """U buci: zadani model (DPDFNet2) + 50 % izvornog — isti način koji proizvod daje whisperu."""
    tr = bez_prekidaca
    cist, auto = _auto_wav(tmp_path)
    monkeypatch.setattr(tr, "model_dostupan", lambda ime, ispis=print: True)
    pozvano = []

    def ocisti(x, nacin):
        pozvano.append(dict(nacin))
        return np.zeros_like(x)
    monkeypatch.setattr(tr, "ocisti_u_buci", ocisti)
    tiho = lambda *a, **k: None  # noqa: E731
    xf, pf = ta.zvuk_kao_proizvod(auto, ispis=tiho)
    xm, pm = ta.zvuk_kao_proizvod(auto, ispis=tiho, zvuk="mijes")
    assert pf["filtar_hz"] == pm["filtar_hz"] == 200 and "u_buci" not in pf
    assert len(pozvano) == 1 and pozvano[0]["model"] == tr.BUKA_MODEL == "dpdfnet2"
    assert pm["u_buci"]["mijes"] == tr.BUKA_MODEL_MIJES == 0.5 and pm["u_buci"]["ulaz"] == "ciscenje"
    assert np.allclose(xm, 0.5 * xf, atol=1e-6)                         # očišćeno (ovdje 0) + 50 % izvornog
    # bez tutnjave nema puta „govor u buci” → isto kao filtar, bez čišćenja
    xc, pc = ta.zvuk_kao_proizvod(cist, ispis=tiho, zvuk="mijes")
    assert len(pozvano) == 1 and "u_buci" not in pc
    assert np.array_equal(xc, ta.zvuk_kao_proizvod(cist, ispis=tiho)[0])
    with pytest.raises(ValueError):
        ta.zvuk_kao_proizvod(cist, ispis=tiho, zvuk="nesto")


def test_zvuk_mijes_bez_modela_spektralno(tmp_path, monkeypatch, bez_prekidaca):
    """Bez DPDFNet2 (nema mreže) proizvod čisti spektralno i whisper sluša neočišćen zvuk — i treći isto."""
    tr = bez_prekidaca
    _, auto = _auto_wav(tmp_path)
    monkeypatch.setattr(tr, "model_dostupan", lambda ime, ispis=print: False)
    tiho = lambda *a, **k: None  # noqa: E731
    xm, pm = ta.zvuk_kao_proizvod(auto, ispis=tiho, zvuk="mijes")
    assert "u_buci" not in pm
    assert np.array_equal(xm, ta.zvuk_kao_proizvod(auto, ispis=tiho)[0])


def test_mjeri_zapise_zvuk_i_nacin(tmp_path, monkeypatch, bez_prekidaca):
    tr = bez_prekidaca
    monkeypatch.setattr(tr, "model_dostupan", lambda ime, ispis=print: True)
    monkeypatch.setattr(tr, "ocisti_u_buci", lambda x, nacin: x.copy())
    skup = {"reel_reel1": {"referenca": "Jedan.", "izvor": "test", "odsjecci": [{"id": 1, "od": 1.0, "do": 2.0}]}}
    d = tmp_path / "reel" / "reel1"
    d.mkdir(parents=True)
    (d / "referenca.json").write_text(json.dumps({"recenice": [{"t": "Jedan."}]}), encoding="utf-8")
    t = np.arange(ta.SR * 4) / ta.SR
    mp.pisi_wav(d / "govor.wav", (0.05 * np.sin(2 * np.pi * 900 * t) + 0.5 * np.sin(2 * np.pi * 40 * t))
                .astype(np.float32))
    r = ta.mjeri(skup, tmp_path, "canary-fp32", prepoznaj=lambda x: "jedan", ispis=lambda *a, **k: None,
                 zvuk="mijes")
    assert r["zvuk"] == "mijes"
    p = r["reelovi"]["reel_reel1"]["priprema"]
    assert p["filtar_hz"] == 200 and p["u_buci"]["model"] == "dpdfnet2" and "ciscenje_s" in p
    json.dumps(r)                                                        # zapisivo


def test_ocjena_razlikuje_zvuk():
    skup = _skup("buka")
    tekst = {i: {"tekst": r["referenca"]} for i, r in skup.items()}
    f = ta.ocijeni(skup, {"model": "canary-fp32", "reelovi": tekst})                   # stari zapis bez `zvuk`
    m = ta.ocijeni(skup, {"model": "canary-fp32", "zvuk": "mijes", "reelovi": tekst})
    assert f["model"] == "canary-fp32" and f["zvuk"] == "filtar"
    assert m["model"] == "canary-fp32 (mijes)" and m["zvuk"] == "mijes"
    assert "canary-fp32 (mijes)" in ta.tablica([f, m])


def test_workflow_m21_2a_zadano():
    wf = (KORIJEN / ".github" / "workflows" / "slusatelji_auto.yml").read_text(encoding="utf-8")
    assert "inputs.skup || 'm21_1b3'" in wf
    assert """fromJSON(inputs.zvukovi || '["filtar","mijes"]')""" in wf
    assert """fromJSON(inputs.modeli || '["canary-fp32"]')""" in wf
    assert "--zvuk ${{ matrix.zvuk }}" in wf and '"$SKUP/skup_${{ matrix.uvjet }}.json"' in wf
    assert (KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m21_1b3" / "skup_buka.json").exists()
    assert set(ta.ZVUKOVI) == {"filtar", "mijes"}


def test_m21_1a_canary_na_skupu_m21_1b3():
    """Canary fp32 iz M21.1a (filtriran zvuk) prema titlu 0.99.63: whisper bolji (25,2 → 19,7 %), od riječi koje
    oba motora čuju krivo Canary točno 28 % — tik ispod praga 30 % (zato M21.2a mjeri ponovo, i na zvuku `mijes`)."""
    skup = json.loads((KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m21_1b3" / "skup_buka.json")
                      .read_text(encoding="utf-8"))
    r = ta.ocijeni(skup, _mjereno("canary_fp32_buka.json"))
    assert r["wer"]["whisper"] < 0.21 and r["wer"]["treći"] < 0.17
    assert 0.25 <= r["oba_krivo"]["udio"] < 0.30 and not r["prolazi"]


def test_m21_2a_rezultat():
    """M21.2a (PR #282, run 50207658108): Canary fp32 na skupu m21_1b3 — na zvuku `mijes` (DPDFNet2 + 50 %, isto što
    whisper sluša u 0.99.63+) od riječi koje oba motora čuju krivo točno 63 / 193 = 33 % → prolazi; na filtriranom
    57 / 193 = 29,5 % → tik ispod. WER Canaryja 13,5 % (whisper 19,7, Parakeet 21,7), ~17–19 s po minuti zvuka."""
    skup = json.loads((KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m21_1b3" / "skup_buka.json")
                      .read_text(encoding="utf-8"))
    f = ta.ocijeni(skup, _mjereno("m21_2a/canary_fp32_filtar_buka.json"))
    m = ta.ocijeni(skup, _mjereno("m21_2a/canary_fp32_mijes_buka.json"))
    assert m["prolazi"] and m["oba_krivo"]["treci_tocno"] == 63 and m["oba_krivo"]["rijeci"] == 193
    assert not f["prolazi"] and 0.29 < f["oba_krivo"]["udio"] < 0.30
    for r in (f, m):
        assert r["wer"]["treći"] < 0.14 < 0.19 < r["wer"]["whisper"]
        assert r["zbroj"]["treći krivo gdje whisper točno"] < r["zbroj"]["Parakeet krivo gdje whisper točno"]
    assert m["model"] == "canary-fp32 (mijes)"
    sirovo = _mjereno("m21_2a/canary_fp32_mijes_buka.json")
    assert sirovo["zvuk"] == "mijes" and 15 < sirovo["s_po_minuti"] < 25
    assert all(r["priprema"]["u_buci"]["model"] == "dpdfnet2" and r["priprema"]["u_buci"]["mijes"] == 0.5
               for r in sirovo["reelovi"].values())
    filtar = _mjereno("m21_2a/canary_fp32_filtar_buka.json")
    assert all("u_buci" not in r["priprema"] for r in filtar["reelovi"].values())
