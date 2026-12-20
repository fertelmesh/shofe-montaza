"""M24.1: alat za mjerenje drugog slušatelja (whisper) na rasponima isječaka iz epizode (tests/slusatelj_isjecaka.py)."""
import gzip
import json
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import slusatelj_isjecaka as si  # noqa: E402

ROOT = TESTS.parent
F = TESTS / "fixtures" / "isjecci_sabor_buka"
SKUP_BUKA = F / "titl_m23_3" / "skup_buka.json"
SKUP_TISINA = F / "titl_m23_3" / "skup_tisina.json"


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": x, "s": round(od + k * korak, 3), "e": round(od + k * korak + 0.3, 3)}
            for k, x in enumerate(tekst.split())]


def _c(referenca, words, od=0.0, do=100.0, izrezi=()):
    return {"od": od, "do": do, "izrezi": list(izrezi), "referenca": referenca, "words": words,
            "minuta": (do - od) / 60, "trajanje": do - od}


def test_po_rijecima_kategorije():
    ref = "danas je lijep dan u kutini".split()
    pt, pk, pu = si.po_rijecima(ref, "danas je lijepo dan u kutini".split())
    assert pt == [True, True, False, True, True, True] and pk[2] == ("lijepo",) and pu == 0
    # ispuštena riječ i umetnuta unutar isječka
    pt, pk, pu = si.po_rijecima(ref, "danas lijep eee dan u kutini".split())
    assert pt[1] is False and pk[1] == () and pu == 1


def test_rub_ne_kazni_tudju_rijec():
    """Riječ prije prvog i iza zadnjeg poklapanja je rub isječka (whisper i Parakeet se razlikuju u vremenu)."""
    ref = "kako je moguće".split()
    pt, _, pu = si.po_rijecima(ref, "paralelni kako je moguće da".split())
    assert all(pt) and pu == 0
    # a kriva prva riječ reference ostaje kriva
    pt, pk, _ = si.po_rijecima(ref, "tako je moguće".split())
    assert pt == [False, True, True]


def test_usporedi_isjecak_samo_whisper_samo_parakeet_isto():
    ref = "u seoskim sredinama mladi kupuju kuće za dvjesto kuna"
    c = _c(ref, _w("u seoskim sredinama mladi kupuju kuća za dvjesto kuna"))
    w = _w("u seoskim sredina mladi kupuju kuće za 200 kuna")
    r = si.usporedi_isjecak(c, w)
    assert r["rijeci"] == 9
    assert r["samo_whisper"] == 1 and r["samo_parakeet"] == 1      # kuće / sredinama
    assert r["oba_isto"] == 0 and r["parakeet_krivo"] == 1 and r["whisper_krivo"] == 1
    assert any("kuće" in x and "kuća" in x for x in r["primjeri_whisper"])
    # „dvjesto” = „200” (jednakovrijedno) nije razlika
    c2 = _c("pseću kućicu", _w("sjeću kućnice"))
    r2 = si.usporedi_isjecak(c2, _w("sjeću kućnice"))
    assert r2["oba_isto"] == 2 and r2["samo_whisper"] == 0 and r2["razlika_motora"] == 0


def test_rijeci_u_isjecku_sredina_i_izrezi():
    w = _w("a b c d e f", od=10.0, korak=1.0)   # sredine 10.15, 11.15, …
    c = {"od": 10.5, "do": 14.5, "izrezi": [{"od": 12.0, "do": 13.0}]}
    assert [x["w"] for x in si.rijeci_u_isjecku(w, c)] == ["b", "d", "e"]


def test_referenca_fleurs_govori_po_glasu():
    ref = {"trajanje": 20, "recenice": [{"t": "Prva.", "s": 0.5, "e": 3, "govornik": 1},
                                         {"t": "Druga.", "s": 3.4, "e": 6, "govornik": 1},
                                         {"t": "Treća.", "s": 7, "e": 9, "govornik": 2},
                                         {"t": "Četvrta.", "s": 9.5, "e": 12, "govornik": 1}]}
    r = si.referenca_fleurs(ref)
    assert [x["govor"] for x in r["recenice"]] == [0, 0, 1, 2]
    assert [(g["s"], g["e"], g["govornik"]) for g in r["govori"]] == [(0.5, 6, 1), (7, 9, 2), (9.5, 12, 1)]
    assert r["govori"][0]["tekst"] == "Prva. Druga."
    import mjerenje_isjecaka as mis
    rr = mis.ref_rijeci(r)                       # isti oblik kao Sabor: ref_rijeci radi
    assert [x["govor"] for x in rr] == [0, 0, 1, 2] and rr[0]["poc_govora"]
    assert "govor" not in ref["recenice"][0]     # ulaz se ne mijenja


def test_ocjene_iz_prijedloga_svi_redom():
    d = {"isjecci": [{"id": "K1", "od": 5, "do": 30}, {"id": "P", "od": 40, "do": 60, "vrsta": "pjesma"},
                     {"id": "K2", "od": 70, "do": 100}]}
    o = si.ocjene_iz_prijedloga(d)
    import titl_isjecaka as ti
    izb = ti.izaberi([o], ukus=0)
    assert [x["izvor"] for x in izb] == ["isjecci_py:K1", "isjecci_py:K2"] and all(x["ocjena"] == 10 for x in izb)


def test_skup_iz_rada_na_paketu(tmp_path):
    """Put FLEURS-a (prijedlozi isjecci.py → skup) na paketu Sabora: isti oblik kao skup M23.3."""
    import mjerenje_isjecaka as mis
    rad = mis.uvoz(F / "paket_sabor_buka10.json.gz", tmp_path / "rad")[0]
    mis.predlozi(rad, ispis=lambda *a, **k: None)
    s = si.skup_iz_rada(rad)
    assert s["snimka"] == "sabor_buka10" and len(s["isjecci"]) == 10
    m23 = si.load(SKUP_BUKA)
    assert set(next(iter(s["isjecci"].values()))) >= set(next(iter(m23["isjecci"].values()))) - {"naslov"}
    # isti trenutak kao A1 M23.3 (Paralelni sustav) je među prijedlozima, s istim titlom
    a = [c for c in s["isjecci"].values() if abs(c["od"] - m23["isjecci"]["A1"]["od"]) < 0.5]
    assert a and a[0]["referenca"] == m23["isjecci"]["A1"]["referenca"]


def test_provjeri_zvuk(tmp_path):
    p = F / "paket_sabor_buka10.json.gz"
    ref = next(iter(json.loads(gzip.decompress(p.read_bytes())).values()))["referenca"]
    (tmp_path / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    assert si.provjeri_zvuk(tmp_path, p)[0]
    ref["govori"][5]["e"] += 0.2
    (tmp_path / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    assert not si.provjeri_zvuk(tmp_path, p)[0]


def test_whisper_isjecaka_bez_drugog_slusatelja_i_pomak(tmp_path, monkeypatch):
    """Svaki raspon ±1 s ide pravim putem reela (transkribiraj --motor whisper), SHOFE_DRUGI_SLUSATELJ=0, riječi
    se vrate u vrijeme epizode."""
    import mjerenje_pokusaja as mp
    import mjerenje_transkripcije as mt
    vidjeno = []

    def lazni_projekt(govor_dir, proj):
        Path(proj).mkdir(parents=True, exist_ok=True)
        assert (Path(govor_dir) / "govor.wav").exists()
        return Path(proj)

    def lazni(proj, motor="auto", ispis=print):
        import os
        vidjeno.append((motor, os.environ.get("SHOFE_DRUGI_SLUSATELJ")))
        (Path(proj) / "transcript.json").write_text(json.dumps(
            {"words": [{"w": "Kako", "s": 1.0, "e": 1.3, "p": 0.9}], "obrada": {"motor": "whisper"}}),
            encoding="utf-8")
        return 2.0

    monkeypatch.setattr(mt, "napravi_projekt", lazni_projekt)
    monkeypatch.setattr(mp, "transkribiraj", lazni)
    monkeypatch.setattr(si, "_izrezi_wav", lambda src, a, b, dst: (Path(dst).parent.mkdir(parents=True, exist_ok=True),
                                                                   Path(dst).write_bytes(b"x")))
    monkeypatch.delenv("SHOFE_DRUGI_SLUSATELJ", raising=False)
    gov = tmp_path / "govor"
    gov.mkdir()
    (gov / "referenca.json").write_text(json.dumps({"trajanje": 50.0}), encoding="utf-8")
    skup = {"isjecci": {"A1": {"od": 10.0, "do": 30.0}, "A2": {"od": 0.5, "do": 49.5}}}
    out = si.whisper_isjecaka(skup, gov, ispis=lambda *a, **k: None)
    assert vidjeno == [("whisper", "0"), ("whisper", "0")]
    import os
    assert "SHOFE_DRUGI_SLUSATELJ" not in os.environ
    assert (out["A1"]["od"], out["A1"]["do"]) == (9.0, 31.0) and out["A1"]["words"][0]["s"] == 10.0
    assert (out["A2"]["od"], out["A2"]["do"]) == (0.0, 50.0)       # rub snimke
    assert out["A1"]["obrada"] == {"motor": "whisper"}


def test_mjeri_tablica_prag_i_prijenos(tmp_path):
    """Mehanika na pravim isječcima M23.3: „whisper” = Parakeetov transkript istih trenutaka bez buke (zamjena za
    pravi whisper, koji lokalno ne radi) — tišina čuje točno ono što je buka pokvarila („četriak” → „40”)."""
    b = si.load(SKUP_BUKA)
    t = si.load(SKUP_TISINA)
    w = {k: {"od": c["od"] - 1, "do": c["do"] + 1, "sekundi": 30.0, "words": t["isjecci"][k]["words"]}
         for k, c in b["isjecci"].items()}
    rez = si.mjeri(b, w)
    z = si.zbroj(rez)
    assert z["isjecaka"] == 8 and z["parakeet_krivo"] == 83          # = M23.3 „prije Claudea” u buci (jednakovrijedno)
    assert z["samo_whisper"] > z["samo_parakeet"] and z["vrijedi"]
    assert any("40" in x and "četriak" in x for x in rez["A4"]["primjeri_whisper"])
    md = si.tablica(rez, "proba")
    assert "samo whisper" in md and "vrijedi" in md
    si.izvoz(b, w, tmp_path / "p.json.gz")
    log = tmp_path / "log.txt"
    import base64
    log.write_text("2026 x\n" + si.POCETAK + "\n" + base64.b64encode((tmp_path / "p.json.gz").read_bytes()).decode()
                   + "\n" + si.KRAJ + "\n", encoding="utf-8")
    assert si.uvoz(log, tmp_path / "mapa") == ["sabor_buka10"]
    assert si.load(tmp_path / "mapa" / "sabor_buka10_whisper.json")["A1"]["sekundi"] == 30.0


def test_ne_vrijedi_ispod_praga():
    c = _c("jedan dva tri", _w("jedan dva tri"))
    rez = si.mjeri({"isjecci": {"A1": c}}, {"A1": {"od": 0, "do": 100, "words": _w("jedan dva tri")}})
    assert not si.zbroj(rez)["vrijedi"] and "ne vrijedi" in si.tablica(rez)


def test_workflow_i_roadmap():
    wf = (ROOT / ".github" / "workflows" / "slusatelj_isjecaka.yml").read_text(encoding="utf-8")
    for x in ("provjeri-zvuk", "referenca-fleurs", "make_fleurs_razgovor.py", "--motor auto", "skup_buka.json",
              "SLUSATELJ POCETAK", "workflow_dispatch"):
        assert x in wf
    assert "M24.1" in (ROOT / "ROADMAP.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("ime", ["skup_buka.json", "skup_tisina.json"])
def test_skupovi_m23_3_imaju_sto_treba(ime):
    s = si.load(F / "titl_m23_3" / ime)
    for c in s["isjecci"].values():
        assert {"od", "do", "referenca", "words", "minuta"} <= set(c)


# --- pravo mjerenje (run 50624108453) ---------------------------------------------------------------------------

M = TESTS / "fixtures" / "slusatelj_m24_1"
PRAVA = {
    "sabor_buka": (SKUP_BUKA, M / "sabor_buka10_whisper.json"),
    "sabor_tisina": (SKUP_TISINA, M / "sabor_whisper.json"),
    "fleurs_buka": (M / "fleurs_buka10_skup.json", M / "fleurs_buka10_whisper.json"),
}


def _z(ime):
    s, w = PRAVA[ime]
    return si.zbroj(si.mjeri(si.load(s), si.load(w)))


@pytest.mark.parametrize("ime,ocekivano", [
    # (isječaka, Parakeet krivo, whisper krivo, samo whisper, samo Parakeet, oba krivo)
    ("sabor_buka", (8, 83, 93, 33, 37, 45)),
    ("sabor_tisina", (8, 63, 69, 29, 35, 25)),
    # M24.3: „06:30” = „6:30”, „29 i 3/4” = „29,75” (jednakovrijedno) → whisper krivo 123 → 121
    ("fleurs_buka", (10, 115, 121, 36, 43, 69)),
])
def test_pravo_mjerenje_brojevi(ime, ocekivano):
    z = _z(ime)
    assert (z["isjecaka"], z["parakeet_krivo"], z["whisper_krivo"], z["samo_whisper"], z["samo_parakeet"],
            z["oba_isto"] + z["oba_razlicito"]) == ocekivano


def test_pravo_mjerenje_odluka():
    """Odluka M24.1: točnih samo kod whispera 3,4–4,1 po isječku (prag ~1) → M24.2; whisper sam je ipak lošiji od
    Parakeeta (neto < 0) → Parakeet ostaje glavni, whisper samo kao oznaka."""
    for ime in PRAVA:
        z = _z(ime)
        assert z["vrijedi"] and z["samo_whisper_po_isjecku"] >= 3, ime
        assert z["neto_po_isjecku"] < 0 and z["whisper_krivo"] > z["parakeet_krivo"], ime
        assert z["isjecaka_s_dobiti"] >= z["isjecaka"] - 1, ime
    fl = _z("fleurs_buka")
    # FLEURS (doslovno): s najboljim izborom 11,5 → 8,1 po isječku (M24.3 jednakovrijedno: 7,9), a ~7 krivo je kod oba (cilj ≤ 2 ne doseže sam)
    assert round((fl["parakeet_krivo"] - fl["samo_whisper"]) / fl["isjecaka"], 1) == 7.9
    assert (fl["oba_isto"] + fl["oba_razlicito"]) / fl["isjecaka"] > 6.5   # M24.3 jednakovrijedno: 7,1 → 6,9


def test_pravo_mjerenje_vrijeme_i_primjeri():
    w = si.load(M / "fleurs_buka10_whisper.json")
    assert all(x["obrada"].get("motor") == "whisper" for x in w.values())
    assert _z("fleurs_buka")["whisper_s_po_min"] < 40 and _z("sabor_buka")["whisper_s_po_min"] < 60
    s, ww = PRAVA["sabor_buka"]
    rez = si.mjeri(si.load(s), si.load(ww))
    assert any("pseću" in x for x in rez["A2"]["primjeri_whisper"])          # „pseću kućicu”: Parakeet „sjeću kućnice”
    assert any("esdepea" in x for x in rez["A4"]["primjeri_whisper"])        # SDP
    assert any("najam" in x for x in rez["A3"]["primjeri_parakeet"])         # whisper ispustio
