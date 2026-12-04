"""M7.5b2: mjerenje po rečenici (tests/mjerenje_recenica.py) s lažnim motorima — pravi modeli i FLEURS su u CI-ju."""
import io
import json
import sys
import tarfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import make_fleurs_govor as mfg  # noqa: E402
import mjerenje_recenica as mr  # noqa: E402

SR = 16000
# (id, datoteka, izvorni tekst, FLEURS normalizirano, sekundi, spol, glasnoća)
REDCI = [("1", "a.wav", "Prva rečenica, ovdje.", "prva rečenica ovdje", 2.0, "MALE", 0.3),
         ("2", "b.wav", "Druga je u 1920. godini.", "druga je u 1920. godini", 3.0, "FEMALE", 0.1),
         ("3", "c.wav", "Treća je teška svima.", "treća je teška svima", 4.0, "MALE", 0.02)]


def _wav(sekundi, amp):
    b = io.BytesIO()
    x = (amp * np.sin(2 * np.pi * 220 * np.arange(int(sekundi * SR)) / SR) * 32767).astype(np.int16)
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())
    return b.getvalue()


def _izvor(tmp_path):
    izvor = tmp_path / "izvor"
    izvor.mkdir()
    tsv = "\n".join("\t".join([i, f, raw, norm, "x", str(int(s * SR)), g]) for i, f, raw, norm, s, g, _a in REDCI)
    (izvor / "test.tsv").write_text(tsv + "\n", encoding="utf-8")
    with tarfile.open(izvor / "test.tar.gz", "w:gz") as t:
        for _i, f, *_r, s, _g, amp in REDCI:
            b = _wav(s, amp)
            ti = tarfile.TarInfo(f"test/{f}")
            ti.size = len(b)
            t.addfile(ti, io.BytesIO(b))
    return izvor


class Lazni:
    """Parakeet: bez izjednačenja ispusti zadnju riječ druge rečenice i ne čuje treću; u složenom govoru
    (dulji od svake rečenice) čuje sve. Whisper: treću ne čuje. Rečenicu prepozna po duljini zvuka."""
    model = "lazni"

    def __init__(self, recenice):
        self.rec = recenice
        self.po_duljini = {int(round((r["e"] - r["s"]) * SR)): r for r in recenice}
        self.pozivi = []

    def _tekst(self, r, izj):
        w = r["t"].split()
        if r["id"] == "2" and not izj:
            w = w[:-1]
        if r["id"] == "3" and not izj:
            w = []
        return w

    def parakeet(self, audio, dijelovi, izjednaci):
        self.pozivi.append(("pk", len(audio), len(dijelovi), izjednaci))
        r = self.po_duljini.get(len(audio))
        if r is not None:      # izvorna snimka jedne rečenice
            return [[{"w": w, "s": 0.1, "e": 0.2, "p": 0.9} for w in self._tekst(r, izjednaci)]]
        out = []
        for a, b in dijelovi:
            ws = []
            for r in self.rec:
                sred = (r["s"] + r["e"]) / 2
                if a <= sred < b:
                    ws += [{"w": w, "s": sred, "e": sred + 0.01, "p": 0.9} for w in r["t"].split()]
            out.append(ws)
        return out

    def whisper(self, audio):
        r = self.po_duljini.get(len(audio))
        if r is None:
            return ""
        return "" if r["id"] == "3" else r["t"]

    def vad(self, audio, najdulje_s):
        assert najdulje_s == mr.parakeet.DIO_NAJVISE == 30.0   # M7.5b4b: kao Shofe
        return [(r["s"], r["e"]) for r in self.rec]

    def pripremi(self, varijanta):
        self.pozivi.append(("pripremi", varijanta))

    def onnx_asr(self, audio, kvant):
        """M7.5b3: int8 ispusti zadnju riječ druge rečenice, fp32 čuje sve (i na složenom govoru)."""
        assert kvant in ("int8", None)
        self.pozivi.append(("oa", len(audio), kvant))
        r = self.po_duljini.get(len(audio))
        if r is None:          # dio složenog govora (rečenica + rubovi): najbliža po duljini, sve točno
            return min(self.rec, key=lambda r: abs((r["e"] - r["s"]) * SR - len(audio)))["t"]
        w = r["t"].split()
        return " ".join(w[:-1] if (r["id"] == "2" and kvant == "int8") else w)


def test_fleurs_govor_pamti_datoteku_i_normalizirani_tekst(tmp_path):
    ref = mfg.napravi(tmp_path / "govor", minuta=10, izvor=_izvor(tmp_path), sjeme=1)
    po_id = {r["id"]: r for r in ref["recenice"]}
    assert po_id["2"]["datoteka"] == "b.wav" and po_id["2"]["fleurs"] == "druga je u 1920. godini"
    sn = mfg.ucitaj_snimke(tmp_path / "izvor", {"a.wav", "c.wav"})
    assert sorted(sn) == ["a.wav", "c.wav"] and len(sn["c.wav"]) == 4 * SR


def test_granice_i_razina():
    rec = [{"s": 0.5, "e": 2.5}, {"s": 2.7, "e": 5.0}, {"s": 6.0, "e": 7.0}]
    g = mr.granice(rec, 7.05)
    assert g == [(0.35, 2.6), (2.6, 5.15), (5.85, 7.05)]
    x = 0.1 * np.sin(np.linspace(0, 400 * np.pi, SR)).astype(np.float32)
    assert abs(mr.razina_db(x) - (20 * np.log10(0.1 / np.sqrt(2)))) < 0.5
    assert mr.razina_db(np.zeros(10)) is None and mr.razina_db([]) is None
    # tišina oko govora ne spušta razinu
    assert abs(mr.razina_db(np.concatenate([np.zeros(SR), x, np.zeros(SR)])) - mr.razina_db(x)) < 0.1


def test_izmjeri_razdvaja_model_od_pripreme(tmp_path):
    izvor = _izvor(tmp_path)
    ref = mfg.napravi(tmp_path / "govor", minuta=10, izvor=izvor, sjeme=1)
    m = Lazni(ref["recenice"])
    var = list(mr.ZADANE) + ["wh-granice"]
    rez = mr.izmjeri(tmp_path / "govor", izvor, m, var, ispis=lambda *a, **k: None)
    v = rez["varijante"]
    assert rez["recenica"] == 3 and rez["nadjeno_snimki"] == 3 and rez["rijeci_ref"] == 3 + 5 + 4
    # sirovo bez izjednačenja: druga bez zadnje riječi (1), treća ništa (4) → 5/12
    assert v["pk-sirovo"]["wer"] == round(5 / 12, 4)
    assert v["pk-sirovo-glasnoca"]["wer"] == 0
    assert v["pk-granice"]["wer"] == 0 and v["pk-vad"]["wer"] == 0 and v["pk-vad-bez-spajanja"]["wer"] == 0
    assert v["wh-sirovo"]["wer"] == round(4 / 12, 4) and v["wh-sirovo"]["ispustene"] == round(1 / 3, 4)
    # bez rečenica s brojkama: samo prva i treća (3 + 4 riječi), Parakeet promaši 4
    assert v["pk-sirovo"]["wer_bez_brojki"] == round(4 / 7, 4)
    assert v["pk-sirovo"]["wer_fleurs"] == v["pk-sirovo"]["wer"]       # „1920." i „1920" isto nakon normalizacije
    # VAD: bez spajanja svaka rečenica svoj dio, sa spajanjem (stanke < 2 s, ukupno < 20 s) jedan dio
    pk_govor = [p for p in m.pozivi if p[0] == "pk" and p[1] > 5 * SR]
    assert sorted(p[2] for p in pk_govor) == [1, 3, 3]
    # teške svima: treća (oba sirova ≥ 50 %)
    assert [t["id"] for t in rez["teske"]] == ["3"]
    # razina: najtiša trećina je treća rečenica (amp 0,02)
    assert rez["po_razini"][0]["recenica"] == 1 and rez["po_razini"][0]["pk-sirovo"] == 1.0
    assert rez["po_razini"][2]["pk-sirovo"] == 0.0
    z = " ".join(rez["zakljucak"])
    assert "kriv nije samo naš način pripreme" in z and "izjednačenje glasnoće" in z and "pomaže" in z
    assert "Teške svima" in z
    # M7.5b3: onnx-asr int8 ispusti 1 riječ (1/12), fp32 sve točno — i na granicama
    assert v["oa8-sirovo"]["wer"] == round(1 / 12, 4) and v["oa32-sirovo"]["wer"] == 0
    assert v["oa32-granice"]["wer"] == 0
    assert ("pripremi", "oa32-sirovo") in m.pozivi
    oa = [p for p in m.pozivi if p[0] == "oa"]
    assert {p[2] for p in oa} == {"int8", None} and len(oa) == 3 + 3 + 3
    assert "implementacija u sherpa-onnxu košta 33,3 bodova" in z
    assert "kvantizacija int8 košta 8,3 bodova" in z
    assert "Parakeet fp32 (0,0 %) jednako je točan kao whisper (33,3 %)" in z
    assert all(o["vrh_ram_gb"] is None or o["vrh_ram_gb"] > 0 for o in v.values())
    tab = mr.tablica(rez)
    assert "pk-vad — Parakeet kao Shofe" in tab and "41,7 %" in tab and "Najgore rečenice" in tab
    json.dumps(rez, ensure_ascii=False)


def test_zakljucak_model_dobar_priprema_kvari():
    z = mr.zakljucak({"pk-sirovo": {"wer": 0.13}, "pk-granice": {"wer": 0.14}, "pk-vad": {"wer": 0.45},
                      "wh-sirovo": {"wer": 0.12}})
    t = " ".join(z)
    assert "blizu NVIDIJINIH" in t and "Whisper po rečenici 12,0 %" in t
    assert any(s.startswith("složeni govor") and "ne mijenja bitno" in s for s in z)
    assert any(s.startswith("VAD i spajanje") and "kvari" in s and "+32,0" in s for s in z)


def test_main_zapise_json_i_sazetak(tmp_path, monkeypatch):
    izvor = _izvor(tmp_path)
    ref = mfg.napravi(tmp_path / "govor", minuta=10, izvor=izvor, sjeme=1)
    monkeypatch.setattr(mr, "Motori", lambda model: Lazni(ref["recenice"]))
    sazetak = tmp_path / "sazetak.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(sazetak))
    assert mr.main([str(tmp_path / "rad"), "--govor", str(tmp_path / "govor"), "--izvor", str(izvor),
                    "--varijante", "pk-sirovo,wh-sirovo"]) == 0
    rez = json.loads((tmp_path / "rad" / "recenice.json").read_text(encoding="utf-8"))
    assert list(rez["varijante"]) == ["pk-sirovo", "wh-sirovo"]
    assert "Po rečenici: 3 rečenica" in sazetak.read_text(encoding="utf-8")


def test_slozeni_govor_izjednacen_iznad_suma(tmp_path):
    """M7.5b2: FLEURS snimke na −60 dBFS bile su ~10 dB iznad šuma složenog govora → svaka rečenica na −26 dBFS."""
    izvor = _izvor(tmp_path)
    ref = mfg.napravi(tmp_path / "govor", minuta=10, izvor=izvor, sjeme=1)
    assert ref["razina_db"] == mfg.CILJ_DB
    g = mr.ucitaj_govor(tmp_path / "govor")
    izvorne = {r["id"]: r["razina_izvorna_db"] for r in ref["recenice"]}
    assert izvorne["3"] < izvorne["2"] < izvorne["1"]          # amp 0,02 < 0,1 < 0,3
    for r in ref["recenice"]:
        d = mr.razina_db(g[int(r["s"] * SR):int(r["e"] * SR)])
        assert abs(d - mfg.CILJ_DB) < 0.5, (r["id"], d)
    sum_db = mr.razina_db(g[int(ref["recenice"][0]["e"] * SR) + 800:int(ref["recenice"][1]["s"] * SR) - 800])
    assert sum_db < mfg.CILJ_DB - 35
    # staro ponašanje: izvorna glasnoća
    stari = mfg.napravi(tmp_path / "stari", minuta=10, izvor=izvor, sjeme=1, cilj_db=None)
    gs = mr.ucitaj_govor(tmp_path / "stari")
    r3 = next(r for r in stari["recenice"] if r["id"] == "3")
    assert abs(mr.razina_db(gs[int(r3["s"] * SR):int(r3["e"] * SR)]) - izvorne["3"]) < 0.5
    # vrh ne prelazi 0,95 ni kad bi pojačanje bilo veliko
    x = np.zeros(SR, np.float32)
    x[100] = 0.01
    x[200:300] = 1e-4
    assert float(np.abs(mfg.izjednaci(x)).max()) <= 0.95 + 1e-6
    assert mfg.izjednaci(np.zeros(5, np.float32)).tolist() == [0.0] * 5


def test_zakljucak_fp32():
    """M7.5b3: tko je kriv za razliku prema NVIDIJI — implementacija, kvantizacija ili sam model."""
    z = " ".join(mr.zakljucak_fp32({"pk-sirovo": {"wer": 0.234}, "oa8-sirovo": {"wer": 0.225},
                                     "oa32-sirovo": {"wer": 0.15, "brzina": 9.0},
                                     "wh-sirovo": {"wer": 0.146, "brzina": 2.5}}))
    assert "implementacija ne mijenja bitno" in z
    assert "kvantizacija int8 košta 7,5 bodova" in z
    assert "jednako je točan kao whisper" in z and "M7.5b4" in z
    assert "fp32 9,0×" in z and "whisper 2,5×" in z
    z = " ".join(mr.zakljucak_fp32({"pk-sirovo": {"wer": 0.234}, "oa8-sirovo": {"wer": 0.236},
                                     "oa32-sirovo": {"wer": 0.231}, "wh-sirovo": {"wer": 0.146}}))
    assert "kvantizacija int8 ne mijenja bitno" in z and "implementacija ne mijenja bitno" in z
    assert "Ni Parakeet fp32 (23,1 %) ne dostiže whisper (14,6 %, +8,5 bodova)" in z
    z = " ".join(mr.zakljucak_fp32({"pk-sirovo": {"wer": 0.20}, "oa8-sirovo": {"wer": 0.26}}))
    assert "onnx-asr je lošiji za 6,0 bodova" in z
    assert mr.zakljucak_fp32({"pk-sirovo": {"wer": 0.2}}) == []
