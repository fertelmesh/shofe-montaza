"""M11.1g: whisper na svim FLEURS čitanjima rečenica iz skupa titla (tests/mjerenje_citaca.py) i ocjena prema
svim čitačima (mjerenje_ispravka.citaci)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_citaca as mc  # noqa: E402
import mjerenje_ispravka as mi  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ispravak"
SR = mc.SR


def _ref():
    return {"uzimanja": [
        {"uloga": "pokusaj", "id": "1", "datoteka": "b1.wav", "t": ""},
        {"uloga": "zadrzi", "id": "1", "datoteka": "a1.wav", "t": "Prva rečenica."},
        {"uloga": "zadrzi", "id": "2", "datoteka": "a2.wav", "t": "Druga rečenica."},
        {"uloga": "zadrzi", "id": "3", "datoteka": "c3.wav", "t": "Treća rečenica."}]}


def _po_id():
    r = lambda i, d: {"id": i, "datoteka": d, "tekst": "x", "uzoraka": 3 * SR}  # noqa: E731
    return {"1": [r("1", "a1.wav"), r("1", "b1.wav"), r("1", "c1.wav")],
            "2": [r("2", "a2.wav")],
            "3": [r("3", "a3.wav"), r("3", "c3.wav")]}


def test_segmenti_u_krug_glavno_prvo():
    """Glavno čitanje (ono u titlu) u prvom krugu; ista rečenica nikad dvaput zaredom."""
    seg = mc.segmenti_reela(_ref(), _po_id())
    assert [(s["recenica"], s["datoteka"], s["glavna"]) for s in seg] == [
        (0, "a1.wav", True), (1, "a2.wav", True), (2, "c3.wav", True),
        (0, "b1.wav", False), (2, "a3.wav", False),
        (0, "c1.wav", False)]
    assert all(a["recenica"] != b["recenica"] for a, b in zip(seg, seg[1:]))
    assert len(mc.segmenti_reela(_ref(), _po_id(), najvise=2)) == 5


def test_provjera_skupa():
    mc.provjeri_skup(_ref(), {"recenice": ["Prva rečenica.", "Druga rečenica.", "Treća rečenica."]})
    with pytest.raises(SystemExit):
        mc.provjeri_skup(_ref(), {"recenice": ["Prva rečenica.", "Druga."]})


def test_slozi_zvuk_i_razvrstaj():
    seg = mc.segmenti_reela(_ref(), _po_id())
    ton = (0.1 * np.sin(np.arange(2 * SR) * 2 * np.pi * 220 / SR)).astype(np.float32)
    snimke = {s["datoteka"]: ton for s in seg if s["datoteka"] != "c1.wav"}  # jedne nema → preskoči
    zvuk, seg2 = mc.slozi_zvuk(seg, snimke)
    assert len(seg2) == 5 and all(b["s"] >= a["e"] + mc.STANKA - 0.01 for a, b in zip(seg2, seg2[1:]))
    assert abs(len(zvuk) / SR - (seg2[-1]["e"] + mc.STANKA)) < 0.01
    words = []
    for k, s in enumerate(seg2):
        words += [{"w": f" r{k}a", "s": s["s"] + 0.1, "e": s["s"] + 0.5}, {"w": f" r{k}b.", "s": s["e"] - 0.3, "e": s["e"]}]
    out = mc.razvrstaj_reel(seg2, words)
    assert [(c["recenica"], c["glavna"]) for c in out] == [(0, True), (0, False), (1, True), (2, True), (2, False)]
    assert out[0]["tekst"] == "r0a r0b."


def test_razvrstaj_i_dopuni_cli(tmp_path):
    d = tmp_path / "citaci" / "reel_reel1"
    (d / "projekt").mkdir(parents=True)
    seg = [{"recenica": 0, "id": "1", "datoteka": "a.wav", "glavna": True, "t": "Bok.", "s": 0.5, "e": 1.5},
           {"recenica": 0, "id": "1", "datoteka": "b.wav", "glavna": False, "t": "Bok.", "s": 2.7, "e": 3.5}]
    (d / "segmenti.json").write_text(json.dumps(seg), encoding="utf-8")
    (d / "projekt" / "transcript.json").write_text(json.dumps({"words": [
        {"w": " Bok.", "s": 0.6, "e": 1.2}, {"w": " Bog.", "s": 2.8, "e": 3.3}]}), encoding="utf-8")
    mc.main(["razvrstaj", str(d), "--izlaz", str(tmp_path / "c.json")])
    skup = {"reel_reel1": {"recenice": ["Bok."]}, "isto_reel1": {"recenice": []}}
    (tmp_path / "s.json").write_text(json.dumps(skup), encoding="utf-8")
    mc.main(["dopuni", str(tmp_path / "s.json"), str(tmp_path / "c.json"), "--izlaz", str(tmp_path / "s2.json")])
    s2 = json.loads((tmp_path / "s2.json").read_text(encoding="utf-8"))
    assert s2["reel_reel1"]["sva_citanja"] == [
        {"recenica": 0, "datoteka": "a.wav", "glavna": True, "tekst": "Bok."},
        {"recenica": 0, "datoteka": "b.wav", "glavna": False, "tekst": "Bog."}]
    assert "sva_citanja" not in s2["isto_reel1"]


def _reel_svi():
    t = "Ljudi su panično vrištali i bježali gazeći jedni druge."
    return {"minuta": 0.2, "referenca": t, "recenice": [t],
            "odsjecci": [{"id": 1, "od": 0, "do": 4, "tekst": "Ljudi su panićno vrištali i bježali gazeći jedne druge."}],
            "sva_citanja": [
                {"recenica": 0, "datoteka": "a.wav", "glavna": True, "tekst": "Ljudi su panično vrištali i bježali gazeći jedne druge."},
                {"recenica": 0, "datoteka": "b.wav", "glavna": False, "tekst": "Ljudi su panično vrištali i bježali gazeći jedne druge."},
                {"recenica": 0, "datoteka": "c.wav", "glavna": False, "tekst": "Ljudi su paničan vrištali i bježali gazili jedne druge."}]}


def test_citaci_svi_i_ista_snimka():
    """„jedne" (svi drugi isto) je do čitača; „panićno" nitko drugi nema, a i zasebno prepisana ista snimka
    zapisana je kao tekst → pogreška ovisi o okolini."""
    z, p, ista = mi.citaci(_reel_svi())
    assert p["svi drugi isto"] == ["jedni → jedne (2 drugih)"]
    assert p["drugi kao tekst"] == ["panično → panićno (2 drugih)"]
    assert ista == {"isto": 1, "drukčije": 1}
    z, p, _ = mi.citaci(_reel_svi(), {"1": "Ljudi su paničan vrištali i bježali gazeći jedne druge."})
    assert p["neki drugi isto"] == ["panično → paničan (2 drugih)"]


def test_citaci_nema_drugih():
    r = _reel_svi()
    r["sva_citanja"] = r["sva_citanja"][:1]
    z, p, _ = mi.citaci(r)
    assert z["nema"] == 2 and z["svi drugi isto"] == 0


def test_odstupanja_teksta():
    r = _reel_svi()
    assert mi.odstupanja_teksta(r) == [
        "jedni → jedne (3 čitača; „Ljudi su panično vrištali i bježali gazeći jedni druge.“)"]
    r["sva_citanja"] = r["sva_citanja"][:1]
    assert mi.odstupanja_teksta(r) == []


def test_tablica_sa_svim_citacima():
    rez = mi.ocijeni({"r": _reel_svi()}, {})
    t = mi.tablica(rez, [])
    assert "Svi čitači iste rečenice (M11.1g)" in t
    assert "| — svi drugi isto | 1 |" in t
    assert "jednako drukčije od teksta" in t and "jedni → jedne" in t
    assert "ista snimka prepisana zasebno" in t


def test_skup_bez_svih_citanja_kao_prije():
    """Skup bez `sva_citanja` (M11.1d) ocjenjuje se kao prije — bez nove tablice."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    rez = mi.ocijeni(skup, {})
    assert "citaci" not in next(iter(rez.values()))["prije"]
    assert "M11.1g" not in mi.tablica(rez, [])


def _lazni_fleurs(mapa):
    """test.tsv + test.tar.gz s kratkim WAV-ovima (16-bitni PCM) — bez HuggingFacea."""
    import io
    import tarfile
    import wave
    mapa.mkdir(parents=True, exist_ok=True)
    redci, tar = [], tarfile.open(mapa / "test.tar.gz", "w:gz")
    for i, d in [("1", "a1.wav"), ("1", "b1.wav"), ("2", "a2.wav"), ("3", "a3.wav"), ("3", "c3.wav")]:
        x = (0.2 * np.sin(np.arange(2 * SR) * 2 * np.pi * 200 / SR) * 32767).astype("<i2")
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(x.tobytes())
        info = tarfile.TarInfo(f"test/{d}")
        info.size = len(b.getvalue())
        tar.addfile(info, io.BytesIO(b.getvalue()))
        redci.append(f"{i}\t{d}\tRečenica {i}.\trečenica {i}\tx\t{2 * SR}\tMALE")
    tar.close()
    (mapa / "test.tsv").write_text("\n".join(redci) + "\n", encoding="utf-8")


def test_slozi_cli_na_laznom_fleursu(tmp_path):
    _lazni_fleurs(tmp_path / "izvor")
    reel = tmp_path / "reel" / "reel1"
    reel.mkdir(parents=True)
    (reel / "referenca.json").write_text(json.dumps(_ref(), ensure_ascii=False), encoding="utf-8")
    skup = tmp_path / "skup.json"
    skup.write_text(json.dumps({"reel_reel1": {"recenice": ["Prva rečenica.", "Druga rečenica.", "Treća rečenica."]}},
                               ensure_ascii=False), encoding="utf-8")
    mc.main(["slozi", str(reel), "--izvor", str(tmp_path / "izvor"), "--izlaz", str(tmp_path / "c"), "--skup", str(skup)])
    seg = json.loads((tmp_path / "c" / "reel_reel1" / "segmenti.json").read_text(encoding="utf-8"))
    # c1.wav ne postoji u izvoru (nema ga u tsv-u) → 5 čitanja; b1 i a3 su drugi čitači
    assert [(s["recenica"], s["datoteka"]) for s in seg] == [(0, "a1.wav"), (1, "a2.wav"), (2, "c3.wav"),
                                                            (0, "b1.wav"), (2, "a3.wav")]
    assert (tmp_path / "c" / "reel_reel1" / "govor.wav").stat().st_size > 5 * 2 * SR * 2
