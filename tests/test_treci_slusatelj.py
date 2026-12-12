"""M17.3d1: mjerenje trećeg slušatelja (tests/treci_slusatelj.py) — bez modela i bez interneta."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import treci_slusatelj as ts  # noqa: E402


def test_komadi_reela_rez_u_stanci_i_najvise_30_s():
    sn = [{"s": 1, "e": 20}, {"s": 21, "e": 40}, {"s": 41, "e": 55}, {"s": 56, "e": 120}]
    k = ts.komadi_reela(sn, 0.7, 120.3)
    assert k[0][0] == 0.7 and k[-1][1] == 120.3
    assert all(abs(a[1] - b[0]) < 1e-9 for a, b in zip(k, k[1:]))       # bez rupa
    assert all(b - a <= 30.0 + 1e-9 for a, b in k)
    assert 20.5 in [b for _, b in k] and 40.5 in [b for _, b in k]       # rezovi u sredini stanke
    # kratke snimke se spajaju u komad ≤ 30 s
    sn = [{"s": i * 5.0, "e": i * 5.0 + 4.5} for i in range(6)]
    assert ts.komadi_reela(sn, 0.0, 30.0) == [(0.0, 30.0)]
    assert ts.komadi_reela(sn, 0.0, 31.0) == [(0.0, 24.75), (24.75, 31.0)]
    assert ts.komadi_reela([], 0.0, 10.0) == [(0.0, 10.0)]


def test_bez_kvacica():
    assert ts.bez_kvacica(["čašća", "đak", "žuta"]) == ["casca", "djak", "zuta"]


def _reel(ref, whisper, parakeet):
    return {"referenca": ref, "minuta": 1.0,
            "odsjecci": [{"id": 1, "od": 0, "do": 5, "tekst": whisper}],
            "druga_citanja": [{"recenica": 0, "tekst": parakeet}]}


def test_ocijeni_reel_razredi_i_treci():
    r = _reel("Ministar Bačić je rekao da evo idemo dalje sa zakonom",
              "Ministar Bačič je rekao da idemo dalje sa zakonon",     # Bačič krivo, evo ispušteno, zakonon krivo
              "Ministar Batić je rekao da idemo dalje sa zakonom")     # Parakeet: Batić krivo, evo isto, zakonom točno
    z, pr = ts.ocijeni_reel(r, "ministar bacic je rekao da evo idemo dalje sa zakonom")
    assert z["pogrešaka whisper"] == 3
    assert z["oba krivo"] == 1 and z["oba krivo|treći točno"] == 0 and z["oba krivo|treći bez kvačica"] == 1
    assert z["oba motora isto"] == 1 and z["oba motora isto|treći točno"] == 1     # „evo” kao zapisnik
    assert z["Parakeet točno"] == 1 and z["Parakeet točno|treći točno"] == 1          # zakonom: treći uz Parakeeta
    assert z["glasanje popravi"] == 1 and z["glasanje pokvari"] == 0
    assert z["treći krivo gdje whisper točno"] == 0
    assert z["oznaka treći: pogreške"] == 3 and z["oznaka Parakeet: pogreške"] == 2    # „evo”: Parakeet = whisper
    assert len(pr) == 1 and "bačić" in pr[0].lower()


def test_ocijeni_reel_sum_i_glasanje_pokvari():
    r = _reel("idemo dalje danas", "idemo dalje danas", "idemo dalje dana")
    z, _ = ts.ocijeni_reel(r, "idemo dalje dana")
    assert z["pogrešaka whisper"] == 0
    assert z["treći krivo gdje whisper točno"] == 1 and z["glasanje pokvari"] == 1
    assert z["Parakeet krivo gdje whisper točno"] == 1


def test_ocijeni_i_tablica(tmp_path):
    skup = {"reel00": _reel("a b c d", "a b x d", "a b y d"), "reel01": _reel("e f", "e f", "e f")}
    treci = {"model": "lažni", "opis": "lažni", "s_po_minuti": 3.0, "ucitavanje_s": 1.0,
             "reelovi": {"reel00": {"tekst": "a b c d"}}}
    r = ts.ocijeni(skup, treci)
    assert r["nema"] == ["reel01"] and r["minuta"] == 1.0
    assert r["u_minuti"]["oba krivo|treći bez kvačica"] == 1.0
    md = ts.tablica([r])
    assert "lažni" in md and "oba krivo → treći čuo" in md and "oznaka whisper ≠ treći" in md


def test_izvoz_uvoz(tmp_path, capsys):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"model": "omni-300m", "reelovi": {"reel00": {"tekst": "čuj ovo"}}},
                            ensure_ascii=False), encoding="utf-8")
    ts.izvoz(p)
    log = "\n".join(f"2026-12-12T18:00:00.0000000Z {r}" for r in capsys.readouterr().out.splitlines())
    (tmp_path / "log.txt").write_text("prije\n" + log + "\nposlije\n", encoding="utf-8")
    ts.uvoz(tmp_path / "log.txt", tmp_path / "natrag.json")
    assert json.loads((tmp_path / "natrag.json").read_text(encoding="utf-8"))["reelovi"]["reel00"]["tekst"] == "čuj ovo"


def test_mjeri_s_laznim_modelom(tmp_path, monkeypatch):
    import mjerenje_poluglasova as mp
    g = tmp_path / "govor"
    sr = ts.SR
    mp.pisi_wav(g / "govor.wav", np.zeros(int(70 * sr), np.float32))
    ref = {"trajanje": 70.0, "izvor": "test",
           "govori": [{"id": "g0", "s": 1.0, "e": 50.0, "tekst": "x"}, {"id": "g1", "s": 52.0, "e": 69.0,
                                                                            "tekst": "y"}],
           "snimke": [{"govor": 0, "s": 1.0, "e": 20.0}, {"govor": 0, "s": 21.0, "e": 50.0},
                      {"govor": 1, "s": 52.0, "e": 69.0}]}
    (g / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    duljine = []

    def lazni(model, mapa, niti=4):
        def f(x):
            duljine.append(len(x) / sr)
            return f"komad{len(duljine)}"
        return f
    monkeypatch.setattr(ts, "ucitaj", lazni)
    r = ts.mjeri(g, "omni-300m", tmp_path / "m", ispis=lambda *a, **k: None)
    assert list(r["reelovi"]) == ["reel00", "reel01"]
    assert r["reelovi"]["reel00"]["komada"] == 2 and r["reelovi"]["reel00"]["tekst"] == "komad1 komad2"
    assert max(duljine) <= 30.0 + 1e-6
    assert r["model"] == "omni-300m" and r["minuta_zvuka"] > 0


def test_korak7_za_oznake():
    """M17.3d2: korak 7 iz SKILL.md s rečenicom o oznaci zamijenjenom za mjerenu inačicu; ostatak doslovno."""
    import mjerenje_ispravka as mi
    upute = mi.korak7()
    assert ts.korak7_za("parakeet") == upute
    for oz in ("canary", "oba"):
        u = ts.korak7_za(oz)
        assert "[Canary:" in u and u != upute
        assert ("[Parakeet:" in u) == (oz == "oba")
        # ostatak koraka isti: početak i podtočke
        assert u.startswith(upute[:upute.find(ts._PARAKEET_OD)])
        assert u.endswith(upute[upute.find(ts._PARAKEET_DO) + len(ts._PARAKEET_DO):])
        assert "Read it again as the viewer will" in u


def test_zadatak_cli(tmp_path, capsys):
    skup = {"reel00": {"transcript_txt": "   #1   00:00.00-00:02.00  tekst   [Canary: „a” → „b”]\n"}}
    p = tmp_path / "skup.json"
    p.write_text(json.dumps(skup), encoding="utf-8")
    izl = tmp_path / "z.md"
    ts.main(["zadatak", str(p), "--oznake", "canary", "--izlaz", str(izl)])
    z = izl.read_text(encoding="utf-8")
    assert "## reel00" in z and "NVIDIA Canary" in z and "[Canary: „a” → „b”]" in z
    assert "Parakeet heard" not in z
