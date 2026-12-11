"""M17.2a2: govori iz ParlaSpeech-HR (Sabor) — id-ovi ParlaMinta, neprekinuti nizovi snimki, izbor govornika,
pravo slaganje iz lažne parquet datoteke istog oblika kao na HuggingFaceu."""
import io
import json
import wave

import numpy as np
import pytest

import make_sabor as ms


def r(rid, govornik="Horvat, Ana", t=10.0, tekst="Poštovani kolege. Ovo je govor.", spol="F", datum="2019-05-08"):
    return {"id": rid, "tekst": tekst, "govornik": govornik, "spol": ms.vp._spol(spol), "trajanje": t, "datum": datum}


def test_kljuc_iz_parlamint_ida():
    assert ms.kljuc("ParlaMint-HR_2015-12-03-0.u1_9555-9678") == ("ParlaMint-HR_2015-12-03-0.u1", 9555, 9678)
    assert ms.kljuc("ParlaMint-HR_2019-05-08-1.u127_10-200") == ("ParlaMint-HR_2019-05-08-1.u127", 10, 200)
    assert ms.kljuc("20180313-0900-PLENARY-15-hr_20180313-16:14:53_3") == (None, None, None)
    assert ms.kljuc("nesto") == (None, None, None)


def test_neprekinuti_nizovi_istog_istupa():
    u = "ParlaMint-HR_2019-05-08-0.u5"
    redci = [r(f"{u}_100-150"), r(f"{u}_152-200"), r(f"{u}_201-260"),   # niz 1 (razmak 2 i 1)
             r(f"{u}_300-350"), r(f"{u}_352-400"),                       # rupa 40 riječi → novi niz od 2 → van
             r(f"{u}_9-60"),                                             # izvan reda u datoteci → sortira se
             r("ParlaMint-HR_2019-05-08-0.u6_0-50", govornik="Kovač, Ivo"),
             r("ParlaMint-HR_2019-05-08-0.u6_52-90", govornik="Kovač, Ivo"),
             r("ParlaMint-HR_2019-05-08-0.u6_91-120", govornik="Kovač, Ivo", tekst=""),   # bez teksta → van
             r("ParlaMint-HR_2019-05-08-0.u6_122-150", govornik="Kovač, Ivo"),
             r("VoxPopuli_1", govornik="X")]
    g = ms.cijeli_govori(redci)
    assert list(g) == [f"{u}_100"]
    assert [x["id"] for x in g[f"{u}_100"]] == [f"{u}_100-150", f"{u}_152-200", f"{u}_201-260"]
    # _9-60 nije nastavak (do 100 je rupa od 40 riječi) i niz od 1 je prekratak
    g2 = ms.cijeli_govori(redci, najmanje=2)
    assert f"{u}_300" in g2 and f"{u}_9" not in g2
    assert "ParlaMint-HR_2019-05-08-0.u6_0" in g2      # 0-50, 52-90 (91-120 bez teksta preskočen)
    assert len(g2["ParlaMint-HR_2019-05-08-0.u6_0"]) == 2


def test_dug_istup_presijecen_na_vise_govora():
    u = "ParlaMint-HR_2019-05-08-0.u9"
    redci = [r(f"{u}_{k * 10}-{k * 10 + 9}", t=20.0) for k in range(20)]   # 400 s bez rupe
    g = ms.cijeli_govori(redci, najdulje_s=150)
    assert len(g) == 3                                                     # 7 + 7 + 6 snimki
    assert all(ms.trajanje_govora(rs) <= 150 for rs in g.values())
    assert sum(len(rs) for rs in g.values()) == 20


def test_odabir_mijesa_govornike():
    govori = {}
    for gi, ime in enumerate(["A", "B", "C"]):
        for k in range(4):
            govori[f"ParlaMint-HR_2019-05-08-0.u{gi}{k}_0"] = [r(f"x{gi}{k}{j}", govornik=ime, t=20.0)
                                                              for j in range(3)]
    sve = ms.odaberi_govore(govori, minuta=100, sjeme=1)
    ljudi = [govori[g][0]["govornik"] for g in sve]
    assert len(sve) == 6 and all(ljudi.count(x) == 2 for x in "ABC")   # najviše 2 po zastupniku
    assert set(ljudi[:3]) == set("ABC")                                    # prvi krug: svaki po jedan
    assert ms.odaberi_govore(govori, minuta=100, sjeme=1) == sve           # isto sjeme = isti izbor
    malo = ms.odaberi_govore(govori, minuta=1.5, sjeme=1)                  # 60 s po govoru
    assert len(malo) == 2


def test_ime_datoteke():
    putevi = [f"data/train-{k:05d}-of-00005.parquet" for k in (3, 0, 4, 1, 2)]
    assert ms.ime_datoteke(putevi, 1) == "data/train-00001-of-00005.parquet"
    assert ms.ime_datoteke(putevi, 7) == "data/train-00002-of-00005.parquet"
    assert ms.ime_datoteke([], 160) == "data/train-00160-of-00326.parquet"


def _wav(x, sr=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


def test_napravi_iz_parqueta(tmp_path, capsys):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    sr = ms.SR
    rows = []
    for gi, (ime, spol) in enumerate([("Horvat, Ana", "F"), ("Kovač, Ivo", "M"), ("Babić, Eva", "F")]):
        for k in range(3):
            d = 2.0 + 0.5 * k
            t = np.arange(int(d * sr)) / sr
            x = 0.1 * np.sin(2 * np.pi * (150 + 40 * gi) * t)
            x[:int(0.4 * sr)] = 0           # tišina na početku snimke → obreže se
            rows.append({"id": f"ParlaMint-HR_2019-05-08-0.u{gi + 1}_{k * 50}-{k * 50 + 48}",
                         "audio": {"bytes": _wav(x), "path": None},
                         "text": f"(Upadica) Rečenica {k + 1} govornika {gi + 1}.",
                         "text_normalised": f"Rečenica {k + 1} govornika {gi + 1}.",
                         "words": [{"char_s": 0, "char_e": 7, "time_s": 0.0, "time_e": 0.3}],
                         "audio_length": d, "date": "2019-05-08", "speaker_name": ime, "speaker_gender": spol,
                         "speaker_birth": "1970", "speaker_party": "X", "party_orientation": "", "party_status": ""})
    put = tmp_path / "train-00000-of-00001.parquet"
    pq.write_table(pa.Table.from_pylist(rows), put, row_group_size=4)
    opis = {"parquet": str(put), "datoteka": put.name}

    ms.popis(None, opis=opis)
    assert "3 neprekinutih govora" in capsys.readouterr().out

    ref = ms.napravi(tmp_path / "govor", minuta=10, opis=opis, sjeme=2)
    assert len(ref["govori"]) == 3 and len(ref["snimke"]) == 9
    assert {g["speaker_id"] for g in ref["govori"]} == {"Horvat, Ana", "Kovač, Ivo", "Babić, Eva"}
    assert all(g["datum"] == "2019-05-08" and g["snimki"] == 3 for g in ref["govori"])
    assert ref["govor"] == "sabor_govori" and "ParlaSpeech-HR" in ref["izvor"]
    assert all("Upadica" not in s["t"] for s in ref["snimke"])             # text_normalised
    for g in ref["govori"]:                                                 # snimke govora redom, unutar govora
        sn = [s for s in ref["snimke"] if s["govor"] == ref["govori"].index(g)]
        assert [s["id"].rsplit("_", 1)[1] for s in sn] == ["0-48", "50-98", "100-148"]
        assert g["s"] <= sn[0]["s"] and sn[-1]["e"] <= g["e"]
        assert 1.6 + 2.1 + 2.6 < g["e"] - g["s"] < 2 + 2.5 + 3 + 1.0      # obrezano, plus stanke
    sp = json.loads((tmp_path / "govor" / "referenca.json").read_text(encoding="utf-8"))
    assert sp["trajanje"] == ref["trajanje"]
    with wave.open(str(tmp_path / "govor" / "govor.wav")) as w:
        assert w.getframerate() == sr and abs(w.getnframes() / sr - ref["trajanje"]) < 0.01
    # jedan govor po govorniku (svaki ima samo jedan) → manje minuta = manje govora
    assert len(ms.napravi(tmp_path / "kratko", minuta=0.05, opis=opis)["govori"]) == 1
