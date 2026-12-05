"""M9.1a: razgovor pravih glasova (VoxPopuli) i mjerenje točnosti govornika — bez interneta, na lažnom izvoru
istog oblika (tsv + tar.gz) složenom iz sintetskog probnog razgovora."""
import io
import json
import os
import subprocess
import sys
import tarfile
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import make_voxpopuli_razgovor as V  # noqa: E402
import mjerenje_govornika as M  # noqa: E402
from make_fleurs_govor import razina_db  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
GOVORNICI = {"A": ("spkA", "male"), "B": ("spkB", "female"), "C": ("spkC", "male")}


def _wav_bajtovi(x, sr=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


def _razgovor():
    ref = json.loads((FIX / "razgovor.json").read_text(encoding="utf-8"))
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(FIX / "razgovor.m4a"), "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "pipe:1"], capture_output=True, check=True)
    return ref, np.frombuffer(r.stdout, np.float32)


@pytest.fixture(scope="module")
def izvor(tmp_path_factory):
    """Lažni VoxPopuli „test": svaka rečenica probnog razgovora 3× (različito glasno), izvorni raspored."""
    mapa = tmp_path_factory.mktemp("voxpopuli") / "test"
    mapa.mkdir()
    ref, x = _razgovor()
    redci = ["id\traw_text\tnormalized_text\tspeaker_id\tsplit\tgender\tis_gold_transcript\taccent"]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for k in range(3):
            for i, r in enumerate(ref["recenice"]):
                seg = x[int(r["od"] * 16000):int(r["do"] * 16000)] * (1.0 if not k else 0.5 + 0.3 * k)
                uid = f"2018010{k}-0900-PLENARY-{i}-hr_{r['g']}_{k}"
                d = _wav_bajtovi(seg)
                ti = tarfile.TarInfo(f"test_part_0/{uid}.wav")
                ti.size = len(d)
                tf.addfile(ti, io.BytesIO(d))
                sid, spol = GOVORNICI[r["g"]]
                redci.append(f"{uid}\t{r['tekst']}\t{r['tekst'].lower()}\t{sid}\ttest\t{spol}\tTrue\tNone")
    (mapa / "asr_test.tsv").write_text("\n".join(redci) + "\n", encoding="utf-8")
    (mapa / "test_part_0.tar.gz").write_bytes(buf.getvalue())
    opis = {"oblik": "tar", "tsv": str(mapa / "asr_test.tsv"), "tarovi": [str(mapa / "test_part_0.tar.gz")]}
    (mapa / "izvor.json").write_text(json.dumps(opis), encoding="utf-8")
    return mapa.parent


# ---------------------------------------------------------------- izvor

def test_tsv_zaglavlje_i_spol():
    t = ("id\traw_text\tnormalized_text\tspeaker_id\tsplit\tgender\tis_gold_transcript\taccent\n"
         "a1\tDobar dan.\tdobar dan\t124\ttest\tmale\tTrue\tNone\n"
         "a2\tHvala \"lijepa\".\thvala lijepa\t200\ttest\tfemale\tTrue\tNone\n"
         "\t\t\t\t\t\t\t\n")
    r = V.citaj_tsv(t)
    assert [(x["id"], x["govornik"], x["spol"]) for x in r] == [("a1", "124", "m"), ("a2", "200", "z")]
    assert r[1]["tekst"] == 'Hvala "lijepa".'  # navodnici nisu CSV navodnici


def test_odabir_datoteka_iz_stabla():
    putevi = ["data/hr/asr_test.tsv", "data/hr/asr_dev.tsv", "data/hr/test/test_part_1.tar.gz",
              "data/hr/test/test_part_0.tar.gz", "data/hr/dev/dev_part_0.tar.gz", "data/sl/asr_test.tsv"]
    assert V.odaberi_datoteke(putevi, "test") == ("data/hr/asr_test.tsv", ["data/hr/test/test_part_0.tar.gz",
                                                                          "data/hr/test/test_part_1.tar.gz"])
    assert V.odaberi_datoteke(putevi, "train") is None
    assert V.odaberi_datoteke(["data/hr/test/test_part_0.tar.gz"], "test") is None


def test_predmemorija_bez_interneta(izvor, monkeypatch):
    monkeypatch.setattr(V, "_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("internet")))
    opis = V.preuzmi(izvor, "test")
    assert opis["oblik"] == "tar"
    redci, snimke = V.ucitaj(opis)
    assert len(redci) == 39 and snimke == {}
    assert V.glasovi(redci) == {"spkA": {"spol": "m", "snimki": 15}, "spkB": {"spol": "z", "snimki": 15},
                                "spkC": {"spol": "m", "snimki": 9}}


def test_dekodiraj_wav_i_flac(tmp_path):
    x = (0.3 * np.sin(np.arange(16000) * 2 * np.pi * 440 / 16000)).astype(np.float32)
    y = V.dekodiraj(_wav_bajtovi(x))
    assert len(y) == 16000 and np.abs(y - x).max() < 1e-3
    (tmp_path / "a.wav").write_bytes(_wav_bajtovi(x, 8000))  # druga frekvencija → kroz ffmpeg
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "a.wav"), str(tmp_path / "a.flac")], check=True)
    z = V.dekodiraj((tmp_path / "a.flac").read_bytes())
    assert abs(len(z) - 32000) < 200


def test_odabir_glasova_po_varijanti(izvor):
    redci, _ = V.ucitaj(V.preuzmi(izvor))
    assert V.odaberi_glasove(redci, "2m") == ["spkA", "spkC"]
    assert V.odaberi_glasove(redci, "mz") == ["spkA", "spkB"]
    assert V.odaberi_glasove(redci, "3") == ["spkA", "spkC", "spkB"]
    with pytest.raises(ValueError):
        V.odaberi_glasove([r for r in redci if r["spol"] == "m"], "mz")


@pytest.mark.parametrize("varijanta,n", [("2m", 2), ("mz", 2), ("3", 3)])
def test_razgovor(izvor, tmp_path, varijanta, n):
    ref = V.napravi(tmp_path / varijanta, varijanta, minuta=3, izvor=izvor, kratki=0.4)
    with wave.open(str(tmp_path / varijanta / "govor.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        trajanje = w.getnframes() / 16000
    assert abs(trajanje - ref["trajanje"]) < 0.01
    rec = ref["recenice"]
    assert {r["govornik"] for r in rec} == set(range(1, n + 1))
    assert all(a["e"] < b["s"] for a, b in zip(rec, rec[1:]))  # bez preklapanja, po redu
    assert all(rec[i]["govornik"] != rec[i + 1]["govornik"] for i in range(len(rec) - 1) if rec[i + 1]["kratko"])
    kratke = [r for r in rec if r["kratko"]]
    assert kratke and all(0.5 <= r["e"] - r["s"] <= 1.7 and r["t"] == "" for r in kratke)
    assert all(r["t"] for r in rec if not r["kratko"])
    assert len(ref["glasovi"]) == n and ref["varijanta"] == varijanta
    # svaka cijela snimka jednom
    duge = [r["id"] for r in rec if not r["kratko"]]
    assert len(duge) == len(set(duge))
    # razina: svaka rečenica oko −26 dBFS (razina ne otkriva govornika)
    x = V.dekodiraj((tmp_path / varijanta / "govor.wav").read_bytes())
    for r in rec:
        seg = x[int(r["s"] * 16000):int(r["e"] * 16000)]
        d = razina_db(seg)
        assert -28.5 < d < -23.5


def test_jedan_dan_po_glasu(izvor, tmp_path):
    assert V.dan("20180313-0900-PLENARY-15-hr_20180313-16:14:53_3") == "20180313"
    assert V.dan("abc_1") == "abc"
    redci, _ = V.ucitaj(V.preuzmi(izvor))
    jd = V.samo_jedan_dan(redci, ["spkA", "spkB"])
    assert {V.dan(r["id"]) for r in jd if r["govornik"] in ("spkA", "spkB")} == {"20180100"}
    assert sum(r["govornik"] == "spkC" for r in jd) == 9  # neodabrani glas netaknut
    ref = V.napravi(tmp_path / "mz_dan", "mz", minuta=3, izvor=izvor, jedan_dan=True)
    assert ref["jedan_dan"] and all(g["dana"] == 1 for g in ref["glasovi"].values())
    assert {V.dan(r["id"]) for r in ref["recenice"]} == {"20180100"}
    ref = V.napravi(tmp_path / "mz", "mz", minuta=3, izvor=izvor)
    assert not ref["jedan_dan"] and all(g["dana"] == 3 for g in ref["glasovi"].values())


def test_dugu_snimku_reze_u_tisini():
    sr = 16000
    t = np.arange(40 * sr) / sr
    x = (0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    x[int(22.0 * sr):int(22.3 * sr)] = 0  # stanka
    y = V.pripremi(x)
    assert 21.9 * sr < len(y) < 22.4 * sr


def test_buka_auta_cuva_oznake(izvor, tmp_path):
    import make_buka_auta as B
    V.napravi(tmp_path / "2m", "2m", minuta=1, izvor=izvor)
    B.napravi(tmp_path / "2m", tmp_path / "2m_buka10", 10.0, buka="unutrasnjost")
    ref = json.loads((tmp_path / "2m_buka10" / "referenca.json").read_text(encoding="utf-8"))
    assert ref["varijanta"] == "2m" and ref["glasovi"] and ref["buka"]["snr_govorni_pojas_db"] == pytest.approx(10, abs=0.2)


# ---------------------------------------------------------------- mjere

REF = {"trajanje": 30, "recenice": [
    {"s": 0, "e": 4, "govornik": 1}, {"s": 5, "e": 9, "govornik": 2}, {"s": 10, "e": 11, "govornik": 1},
    {"s": 12, "e": 16, "govornik": 2}, {"s": 17, "e": 21, "govornik": 1}]}


def _gov(odsjecci):
    return {"govornici": [{"id": g} for g in sorted({s[2] for s in odsjecci})],
            "odsjecci": [{"od": a, "do": b, "govornik": g} for a, b, g in odsjecci]}


def test_tocno_sve():
    o = M.ocijeni(REF, _gov([(0, 4.2, "G1"), (4.8, 9, "G2"), (10, 11, "G1"), (12, 16, "G2"), (17, 21, "G1")]))
    assert o["tocno"] == 1.0 and o["prolazi"] and o["pronadeno"] == 2 and o["pridruzivanje"] == {"G1": 1, "G2": 2}
    assert o["tocno_kratke"] == 1.0 and o["kratkih"] == 1 and o["vrijeme"] == 1.0


def test_glas_viska_je_kriv_jedan_na_jedan():
    # G3 = isti čovjek kao G1 (Shofe ga je razdvojio): po većini točno, jedan-na-jedan krivo, i ne prolazi
    o = M.ocijeni(REF, _gov([(0, 4, "G1"), (5, 9, "G2"), (10, 11, "G3"), (12, 16, "G2"), (17, 21, "G3")]))
    assert o["tocno_vecinom"] == 1.0
    # najbolje pridruživanje: G3 → glas 1 (dvije rečenice), G1 ostaje bez glasa → njegova rečenica kriva
    assert o["tocno"] == pytest.approx(0.8) and not o["prolazi"] and o["pronadeno"] == 3
    assert [k["s"] for k in o["krive"]] == [0] and o["pridruzivanje"] == {"G2": 2, "G3": 1}
    assert o["matrica"] == {"G1": {"1": 1}, "G2": {"2": 2}, "G3": {"1": 2}}


def test_kratki_upad_pripisan_drugome():
    o = M.ocijeni(REF, _gov([(0, 4, "G1"), (5, 9, "G2"), (10, 11, "G2"), (12, 16, "G2"), (17, 21, "G1")]))
    assert o["tocno"] == pytest.approx(0.8) and o["tocno_kratke"] == 0.0 and o["tocno_duge"] == 1.0
    assert not o["prolazi"]


def test_bez_odsjecaka():
    o = M.ocijeni(REF, _gov([]))
    assert o["tocno"] == 0.0 and o["bez_govornika"] == 5 and not o["prolazi"]


def test_pridruzivanje_najbolje_ne_pohlepno():
    stvarni = [1, 1, 1, 2, 2, 3]
    nadjeni = ["G1", "G1", "G2", "G2", "G2", "G3"]
    m = M.pridruzi(stvarni, nadjeni)
    assert m == {"G1": 1, "G2": 2, "G3": 3}


def test_tablica_i_zakljucak():
    z = [{"ime": "2m", "minuta": 10.0, "buka": None, "rezultati": [
        dict(M.ocijeni(REF, _gov([(0, 21, "G1")])), broj="auto", brzina=40.0),
        dict(M.ocijeni(REF, _gov([(0, 4, "G1"), (5, 9, "G2"), (10, 11, "G1"), (12, 16, "G2"), (17, 21, "G1")])),
             broj="zadan", brzina=38.0)]}]
    t = M.tablica(z)
    assert "| 2m | 10.0 | auto |" in t and "❌" in t and "✅" in t and "| 1 / 2 |" in t
    assert M.zakljucak(z) == "bez --broj: ne prolazi 2m; s --broj: sve snimke ✅"


def test_workflow():
    w = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    for v in ("2m mz 3", "2m_dan mz_dan", "--jedan-dan", "2m_buka10", "2m_buka5", "shofe-montaza/scripts/govornici.py", "GITHUB_STEP_SUMMARY",
              "voxpopuli-hr-"):
        assert v in w


# ---------------------------------------------------------------- pravi model

def _models_ready():
    try:
        import sherpa_onnx  # noqa: F401
        import govornici as G
    except ImportError:
        return False
    if os.environ.get("SHOFE_GOVORNICI_TEST") == "1":
        return True
    return all((G.models_dir() / n).exists() for n in G.MODELS)


@pytest.mark.skipif(not _models_ready(), reason="sherpa-onnx modeli nisu skinuti (postavi SHOFE_GOVORNICI_TEST=1)")
def test_pravi_govornici_na_razgovoru(izvor, tmp_path):
    V.napravi(tmp_path / "mz", "mz", minuta=2, izvor=izvor, kratki=0.3)
    z = M.mjeri(tmp_path / "mz", tmp_path / "rad", "oba")
    assert [o["broj"] for o in z["rezultati"]] == ["auto", "zadan"]
    for o in z["rezultati"]:
        assert o["pronadeno"] == 2 and o["tocno"] >= 0.9 and o["prolazi"]
    assert (tmp_path / "rad" / "govornici_mjerenje.json").exists()
    assert (tmp_path / "rad" / "govornici_zadan.json").exists()
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "mjerenje_govornika.py"), "tablica",
                        str(tmp_path / "rad")], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONUTF8": "1"})
    assert r.returncode == 0 and "| mz |" in r.stdout and "Zaključak" in r.stdout
