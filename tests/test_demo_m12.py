"""M12.2: demo za pregled M12 / M11 (tests/make_demo_m12.py) — bez interneta i bez rendera."""
import base64
import gzip
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import make_demo_m12 as D  # noqa: E402


def _wav(p, sekundi, sr=16000):
    x = (np.random.default_rng(1).normal(0, 900, int(sekundi * sr))).astype(np.int16)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def _trajanje(podaci, tmp):
    p = tmp / "x.ogg"
    p.write_bytes(base64.b64decode(podaci))
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout)


def test_odabrani_isjecci_su_claudeovi_najbolji():
    cs = D.odabrani_isjecci()
    assert [c["id"] for c in cs] == ["K4", "K3", "K9"]
    assert all(c["ocjena"] >= 7 and c["hook"] and c["naslov"] and c["razlog"] for c in cs)
    sve = D.load(D.OCJENE)["isjecci"]
    # nijedan neodabrani nema višu ocjenu od najslabijeg odabranog, osim K1 (počinje „ovog izvješća")
    vise = [c["id"] for c in sve if c["ocjena"] > min(x["ocjena"] for x in cs) and c["id"] not in D.ISJECCI]
    assert vise == ["K1"]


def test_prozori_unutar_snimke():
    ref, words, _ = D.g1_iz_paketa()
    pr = D.prozori(D.odabrani_isjecci(), ref["trajanje"])
    for (cid, od, do), c in zip(pr, D.odabrani_isjecci()):
        assert cid == c["id"] and od == pytest.approx(c["od"] - D.RUB) and do == pytest.approx(c["do"] + D.RUB)
        assert 0 <= od < do <= ref["trajanje"]
    assert D.prozori([{"id": "K", "od": 1.0, "do": 9.0}], 10.0) == [("K", 0.0, 10.0)]


def test_ista_snimka():
    ref = D.g1_iz_paketa()[0]
    D.ista_snimka(json.loads(json.dumps(ref)), ref)
    with pytest.raises(SystemExit):
        D.ista_snimka({**ref, "trajanje": ref["trajanje"] + 1}, ref)
    drugi = json.loads(json.dumps(ref))
    drugi["govori"][3]["id"] = "drugi"
    with pytest.raises(SystemExit):
        D.ista_snimka(drugi, ref)


def _lazni_reel(d):
    """Reel kakav make_pokusaji.py složi, s istim rečenicama kao reel1 u skupu."""
    d.mkdir(parents=True)
    rec = D.load(D.SKUP)[D.REEL]["recenice"]
    uz = [{"uloga": "zadrzi", "t": t} for t in rec] + [{"uloga": "pokusaj", "t": "x"}]
    (d / "referenca.json").write_text(json.dumps({"uzimanja": uz}, ensure_ascii=False), encoding="utf-8")
    _wav(d / "govor.wav", 6.0)


def test_govor_paket_s_zvukom_oko_isjecaka(tmp_path):
    ref = D.g1_iz_paketa()[0]

    def napravi(izlaz, minuta, izvor, sjeme):
        assert (minuta, sjeme) == (D.MINUTA, D.SJEME)
        izlaz.mkdir(parents=True)
        _wav(izlaz / "govor.wav", ref["trajanje"] if ref["trajanje"] < 30 else 1410.0)
        return ref

    _lazni_reel(tmp_path / "reel1")
    pk = D.govor(tmp_path / "rad", reel=tmp_path / "reel1", napravi=napravi)
    assert [x["id"] for x in pk["isjecci"]] == list(D.ISJECCI)
    for x in pk["isjecci"]:
        assert _trajanje(x["ogg"], tmp_path) == pytest.approx(x["do"] - x["od"], abs=0.1)
    assert pk["reel"]["ime"] == D.REEL and pk["reel"]["trajanje"] == pytest.approx(6.0, abs=0.01)
    assert json.loads(gzip.decompress((tmp_path / "rad" / "paket.json.gz").read_bytes())) == pk


def test_govor_drugi_reel_ne_prolazi(tmp_path):
    ref = D.g1_iz_paketa()[0]

    def napravi(izlaz, minuta, izvor, sjeme):
        izlaz.mkdir(parents=True)
        _wav(izlaz / "govor.wav", 1410.0)
        return ref

    _lazni_reel(tmp_path / "reel1")
    r = D.load(tmp_path / "reel1" / "referenca.json")
    r["uzimanja"][0]["t"] = "Druga rečenica."
    (tmp_path / "reel1" / "referenca.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit):
        D.govor(tmp_path / "rad", reel=tmp_path / "reel1", napravi=napravi)


def test_paket_iz_loga(tmp_path):
    podaci = gzip.compress(b'{"isjecci": []}')
    b64 = base64.b64encode(podaci).decode()
    log = tmp_path / "log.txt"
    log.write_text(f"2026-12-08T16:17:55.1Z {D.PAKET_OD}\n2026-12-08T16:17:55.2Z {b64[:20]}\n"
                   f"2026-12-08T16:17:55.3Z {b64[20:]}\n2026-12-08T16:17:55.4Z {D.PAKET_DO}\n", encoding="utf-8")
    D.paket_iz_loga(log, tmp_path / "p.gz")
    assert (tmp_path / "p.gz").read_bytes() == podaci


def test_rijeci_prozora_i_ispravci():
    words = [{"w": "a", "s": 9.0, "e": 9.5}, {"w": "b", "s": 10.0, "e": 10.4}, {"w": "c", "s": 11.9, "e": 12.2}]
    assert D.rijeci_prozora(words, 10.0, 12.0, -7.5) == [{"w": "b", "s": 2.5, "e": 2.9}]
    edit = {"odsjecci": [{"id": 1, "tekst": "Indici je"}, {"id": 2, "tekst": "isto"}, {"id": 3, "tekst": "x"}]}
    assert D.primijeni_ispravke(edit, {"1": "Indicije", "2": "isto"}) == 1
    assert [s["tekst"] for s in edit["odsjecci"]] == ["Indicije", "isto", "x"]


def test_ispravci_isjecaka_spremljeni():
    isp = D.load(D.ISPRAVCI_ISJECAKA)
    assert len(isp) == 12 and all(k.isdigit() for k in isp)
    assert "UEFA-i" in isp["7"] and "neodvojivi" in isp["1"] and "dok krade" in isp["27"]


def test_isjecci_json_odobreni_s_pomakom():
    cs = [{"id": "K4", "od": 100.0, "do": 140.0, "ocjena": 9, "razlog": "r", "naslov": "n", "hook": "h",
           "izrezi": [[110.0, 112.0]]}]
    d = D.isjecci_json(cs, {"K4": -98.0})
    c = d["isjecci"][0]
    assert (c["od"], c["do"], c["status"], c["ocjena"], c["hook"]) == (2.0, 42.0, "odobren", 9, "h")
    assert c["izrezi"] == [[12.0, 14.0]] and d["postavke"] == {"min_s": 20.0, "max_s": 60.0}


def test_razlike():
    pa, pb = D.razlike("u FIFI, u EFI ali", "u FIFA-i, u UEFA-i ali")
    assert [x for x, ch in pa if ch] == ["FIFI,", "EFI"] and [x for x, ch in pb if ch] == ["FIFA-i,", "UEFA-i"]
    pa, pb = D.razlike("dobro je. tako", "Dobro je, tako")   # samo interpunkcija / veliko slovo
    assert not any(ch for _, ch in pa + pb)


def test_titl_reela_spojeni_ispravci_i_ocjena():
    seg = D.odsjecci_titla()
    assert len(seg) == 28 and sum(s["do"] - s["od"] for s in seg) == pytest.approx(101.8, abs=0.1)
    prvi = D.load(D.ISPRAVCI_TITLA[0])[D.REEL]
    drugi = D.load(D.ISPRAVCI_TITLA[1]).get(D.REEL, {})   # Opus u drugom čitanju reel1 nije mijenjao
    po_id = {str(s["id"]): s["poslije"] for s in seg}
    for k, v in drugi.items():
        assert po_id[k] == v           # drugo čitanje ima prednost
    for k, v in prvi.items():
        if k not in drugi:
            assert po_id[k] == v
    oc = D.ocjena_titla()
    assert (oc["prije_jed"], oc["poslije_jed"]) == (28, 3) and oc["minuta"] == pytest.approx(1.94)


def test_titl_ass(tmp_path):
    segs = [{"t0": 0.0, "t1": 2.5, "prije": "u čast dolazku proljeća", "poslije": "u čast dolasku proljeća"}]
    D.titl_ass(segs, tmp_path / "t.ass")
    t = (tmp_path / "t.ass").read_text(encoding="utf-8")
    assert "Dialogue: 0,0:00:00.00,0:00:02.50,Glavni" in t
    assert r"{\c&H7AAF4C&}dolasku{\c&HFFFFFF&}" in t and r"{\c&H5D5DE0&\s1}dolazku" in t


def test_workflow():
    wf = (ROOT / ".github" / "workflows" / "demo_m12.yml").read_text(encoding="utf-8")
    assert "make_demo_m12.py govor rad --voxpopuli voxpopuli_izvor --reel reel/reel1" in wf
    assert "make_pokusaji.py reel --reelova 4 --minuta 3 --izvor fleurs_izvor" in wf
    for kljuc in ("voxpopuli-hr-test-v1", "fleurs-hr_hr-test-v1", D.PAKET_OD, D.PAKET_DO):
        assert kljuc in wf
