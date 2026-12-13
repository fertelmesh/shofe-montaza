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


def test_gost_malo_govora_kroz_cijelu_snimku(izvor, tmp_path):
    """M9.2b: zadnji glas je gost — samo ~gost_s sekundi, u odvojenim javljanjima raspoređenim kroz snimku."""
    ref = V.napravi(tmp_path / "gost", "3", minuta=1.2, izvor=izvor, kratki=0.3, gost_s=20)
    rec = ref["recenice"]
    gost = [r for r in rec if r["govornik"] == 3]
    assert ref["gost_s"] == 20 and 2 <= len(gost) <= 3 and not any(r["kratko"] for r in gost)
    assert 2 <= sum(r["e"] - r["s"] for r in gost) <= 21
    assert ref["glasovi"]["3"]["govori_s"] == pytest.approx(sum(r["e"] - r["s"] for r in gost), abs=0.1)
    assert gost[0]["s"] > 20 and all(r["e"] - r["s"] <= V.GOST_NAJDULJE_S + 0.1 for r in gost)
    assert {r["govornik"] for r in rec} == {1, 2, 3}
    assert all(r["govornik"] != 3 for r in rec if r["kratko"])
    assert all(a["e"] < b["s"] for a, b in zip(rec, rec[1:]))
    # bez gosta isti razgovor kao prije (gost ne mijenja varijante bez njega)
    r1 = V.napravi(tmp_path / "a", "3", minuta=2, izvor=izvor)
    r2 = V.napravi(tmp_path / "b", "3", minuta=2, izvor=izvor, gost_s=None)
    assert r1["recenice"] == r2["recenice"] and r1["gost_s"] is None
    # 2m_gost traži tri muška glasa (lažni izvor ima dva)
    assert V.VARIJANTE["2m_gost"][0] == ("m", "m", "m") and V.GOST_S["2m_gost"] == 45.0
    with pytest.raises(ValueError):
        V.napravi(tmp_path / "c", "2m_gost", minuta=2, izvor=izvor)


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


# ---------------------------------------------------------------- M9.2: više dijelova, train do veličine

def test_parquet_dijela_i_djelomicna_konverzija():
    putevi = ["hr/test/0000.parquet", "hr/partial-train/0001.parquet", "hr/partial-train/0000.parquet",
              "hr/validation/0000.parquet", "hr/train/x.txt"]
    assert V.parquet_dijela(putevi, "test") == ["hr/test/0000.parquet"]
    assert V.parquet_dijela(putevi, "train") == ["hr/partial-train/0000.parquet", "hr/partial-train/0001.parquet"]
    assert V.parquet_dijela(putevi + ["hr/train/0000.parquet"], "train") == ["hr/train/0000.parquet"]
    assert V.parquet_dijela(putevi, "dev") == ["hr/validation/0000.parquet"]  # dev se u konverziji zove validation
    assert V.parquet_dijela(putevi, "nema") == []


def test_do_velicine():
    p = ["a", "b", "c"]
    v = {"a": 400e6, "b": 500e6, "c": 600e6}
    assert V.do_velicine(p, v, None) == p
    assert V.do_velicine(p, v, 1000) == ["a", "b"]
    assert V.do_velicine(p, v, 100) == ["a"]  # barem jedna
    assert V.do_velicine(p, {}, 100) == p     # veličine nepoznate: sve


def test_dijelovi():
    assert V.dijelovi("test") == ["test"]
    assert V.dijelovi("test, dev+train") == ["test", "dev", "train"]
    assert V.dijelovi(["test", "dev"]) == ["test", "dev"]


@pytest.fixture(scope="module")
def parquet_izvor(tmp_path_factory):
    """Lažni VoxPopuli u parquetu: `test` (spkA, spkB) i `train` (spkA i spkC; spkA je isti zastupnik)."""
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    mapa = tmp_path_factory.mktemp("voxpq")
    ref, x = _razgovor()
    opisi = []
    for dio, glasovi in (("test", {"A": "spkA", "B": "spkB"}), ("train", {"A": "spkA", "C": "spkC"})):
        redci = []
        for k in range(2):
            for i, r in enumerate(ref["recenice"]):
                if r["g"] not in glasovi:
                    continue
                seg = x[int(r["od"] * 16000):int(r["do"] * 16000)]
                redci.append({"audio_id": f"2019{dio[:2]}0{k}-0900-PLENARY-{i}-hr_{r['g']}_{k}",
                              "language": 9, "audio": {"bytes": _wav_bajtovi(seg), "path": None},
                              "raw_text": r["tekst"], "normalized_text": r["tekst"].lower(),
                              "gender": GOVORNICI[r["g"]][1], "speaker_id": glasovi[r["g"]],
                              "is_gold_transcript": True, "accent": "None"})
        put = mapa / f"hr_{dio}_0000.parquet"
        pq.write_table(pa.Table.from_pylist(redci), put)
        opisi.append({"oblik": "parquet", "parquet": [str(put)]})
    return opisi


def test_parquet_vise_dijelova(parquet_izvor):
    redci, snimke = V.ucitaj_vise(parquet_izvor)
    assert snimke == {}
    g = V.glasovi(redci)
    assert g["spkA"]["snimki"] == 20 and g["spkB"]["snimki"] == 10 and g["spkC"]["snimki"] == 6
    ids = {r["id"] for r in redci if r["govornik"] == "spkC"}
    _, snimke = V.ucitaj_vise(parquet_izvor, ids)
    assert set(snimke) == ids and all(len(v) > 8000 for v in snimke.values())
    # samo test: spkA ima upola manje snimki
    assert V.glasovi(V.ucitaj_vise(parquet_izvor[:1])[0])["spkA"]["snimki"] == 10


def test_razgovor_iz_vise_dijelova(parquet_izvor, tmp_path):
    ref = V.napravi(tmp_path / "2m", "2m", minuta=2, opis=parquet_izvor, dio="test,train")
    assert ref["izvor"].endswith("test+train")
    assert ref["glasovi"]["1"]["speaker_id"] == "spkA" and ref["glasovi"]["2"]["speaker_id"] == "spkC"
    ids1 = {r["id"] for r in ref["recenice"] if r["govornik"] == 1}
    assert any("2019te" in i for i in ids1) and any("2019tr" in i for i in ids1)  # glas iz oba dijela


def test_preuzmi_train_do_velicine(tmp_path, monkeypatch):
    """train: samo parquet (izvorni tar 404) i samo prve datoteke do --najvise-mb; test bez ograničenja."""
    skinuto = []
    stabla = {"main": {"data/hr/asr_test.tsv": 10, "data/hr/test/test_part_0.tar.gz": 10},
              "refs/convert/parquet": {f"hr/partial-train/000{i}.parquet": 400_000_000 for i in range(4)}}
    monkeypatch.setattr(V, "stablo", lambda revizija="main", put=None: stabla[revizija])

    def skini(url, cilj):
        if url.endswith(".tar.gz") and "/train/" in url:
            raise OSError("404")
        skinuto.append(url)
        Path(cilj).parent.mkdir(parents=True, exist_ok=True)
        Path(cilj).write_bytes(b"x")
        return Path(cilj)

    monkeypatch.setattr(V, "_skini", skini)
    opisi = V.preuzmi_vise(tmp_path, "test,train", najvise_mb=1000)
    assert opisi[0]["oblik"] == "tar" and opisi[1]["oblik"] == "parquet"
    assert [Path(p).name for p in opisi[1]["parquet"]] == ["hr_partial-train_0000.parquet",
                                                           "hr_partial-train_0001.parquet"]
    assert (tmp_path / "train_1000mb" / "izvor.json").exists() and (tmp_path / "test" / "izvor.json").exists()
    n = len(skinuto)
    assert V.preuzmi_vise(tmp_path, "test,train", najvise_mb=1000) == opisi and len(skinuto) == n  # predmemorija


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


def test_po_trecinama():
    rec = [{"s": s, "e": s + 1} for s in (0, 5, 10, 15, 20, 25)]
    assert M.po_trecinama(rec, [True, True, True, False, False, False], 30) == [1.0, 0.5, 0.0]
    assert M.po_trecinama([], [], None) == [None, None, None]
    o = M.ocijeni(REF, _gov([(0, 4, "G1"), (5, 9, "G2"), (10, 11, "G2"), (12, 16, "G2"), (17, 21, "G1")]))
    assert o["trecine"] == [1.0, pytest.approx(2 / 3, abs=1e-3), None]  # zadnja trećina (20–30 s) bez rečenica


def test_grozdovi_u_ocjeni():
    gov = _gov([(0, 21, "G1")])
    gov["grupiranje"] = {"granica_komadica_s": 20.0, "grozdovi": [
        {"grozd": 0, "govori_s": 900.0, "komadic": False}, {"grozd": 1, "govori_s": 12.5, "komadic": True},
        {"grozd": 2, "govori_s": 35.0, "komadic": False}]}
    g = M.ocijeni(REF, gov)["grozdovi"]
    assert g == {"sitnih": 3, "komadica": 1, "pravih": 2, "granica_s": 20.0, "najveci_komadic_s": 12.5,
                 "najmanji_pravi_s": 35.0}


def test_mali_grozdovi_u_kalibraciji():
    ref = {"recenice": [{"s": 0, "e": 100, "govornik": 1}, {"s": 100, "e": 200, "govornik": 2},
                        {"s": 200, "e": 230, "govornik": 1}, {"s": 230, "e": 260, "govornik": 3}]}
    gov = {"grupiranje": {
        "sitni_odsjecci": [[0, 100, 0], [100, 200, 1], [200, 230, 2], [230, 260, 3]],
        "slicnosti": {"0-1": 0.3, "0-2": 0.52, "0-3": 0.2, "1-2": 0.2, "1-3": 0.25, "2-3": 0.1},
        "grozdovi": [{"grozd": k, "govori_s": d, "komadic": False} for k, d in ((0, 100), (1, 100), (2, 30), (3, 30))],
        "spajanja": [{"grozdovi": [0, 2], "slicnost": 0.52, "mali": True}],
        "mali": [{"grozd": 3, "govori_s": 30.0, "najblizi": 1, "slicnost": 0.25}]}}
    kal = M.kalibracija(ref, gov)
    assert kal["mali_spojeni"] == [{"slicnost": 0.52, "isti": True}]
    assert kal["mali_ostali"] == [{"slicnost": 0.25, "govori_s": 30.0, "isti": False}]
    z = [{"rezultati": [{"broj": "auto", "kalibracija": kal}, {"broj": "zadan", "kalibracija": kal}]}]
    assert M.mali_iz_kalibracije(z) == {"spojeni_isti": [0.52], "spojeni_razliciti": [], "ostali_isti": [],
                                        "ostali_razliciti": [0.25]}
    assert M.mali_iz_kalibracije([{"rezultati": [{"broj": "auto"}]}]) is None


def test_ram_iz_ispisa():
    assert M.ram_iz_ispisa("nešto\nSHOFE_RAM_MB=1234\n") == 1234.0
    assert M.ram_iz_ispisa("") is None and M.ram_iz_ispisa("SHOFE_RAM_MB=x") is None


def test_tablica_sat():
    o = dict(M.ocijeni(REF, _gov([(0, 4, "G1"), (5, 9, "G2"), (10, 11, "G1"), (12, 16, "G2"), (17, 21, "G1")])),
             broj="zadan", brzina=18.0, ram_mb=1536.0)
    t = M.tablica([{"ime": "2m_sat", "minuta": 60.2, "buka": None, "rezultati": [o]}])
    assert "| 100 / 100 / — |" in t and "1.5 GB" in t and "| 2m_sat | 60.2 |" in t


def test_workflow():
    w = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    for v in ("2m mz 3", "2m_dan mz_dan", "--jedan-dan", "2m_buka10", "2m_buka5", "shofe-montaza/scripts/govornici.py", "GITHUB_STEP_SUMMARY",
              "voxpopuli-hr-"):
        assert v in w
    # M9.2: sat razgovora iz test + dev + dijela train
    for v in ("sat:", "2m_sat", "3_sat", "2m_sat_buka10", "--najvise-mb", "test,dev,train", "pyarrow", "--naslov",
              "2m_gost_sat", "2m 3 2m_gost"):
        assert v in w
    # M18.4b2c: posao mjeri i sat uspoređuju skupinu tihih s 0.99.44 u istom pokretanju
    assert w.count("--tihi-min-s grozd --broj auto") == 3 and "rad/${v}_st" in w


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
