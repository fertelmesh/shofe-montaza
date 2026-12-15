"""M19.1b4: mjerni načini u mjerenju govornika — `mjeri --varijanta "oznaka:KLJUC=V,…"` i tablica „Usporedba načina”
(isti razgovor zadano i s mjernim prekidačima, npr. čišćenje buke za segmentaciju i refine prema pouzdanosti)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_govornika as M  # noqa: E402


def test_varijanta_kljucevi_i_oznaka():
    assert M.varijanta(None) == (None, {})
    assert M.varijanta("  ") == (None, {})
    o, env = M.varijanta("cist+refine:ciscenje=spektar,refine=pouzdanost")
    assert o == "cist+refine"
    assert env == {"SHOFE_GOVORNICI_CISCENJE": "spektar", "SHOFE_GOVORNICI_REFINE": "pouzdanost"}
    # pun ključ ostaje, bez oznake oznaka = kratki zapis prekidača
    o, env = M.varijanta("SHOFE_GOVORNICI_PRIPREMA=80")
    assert env == {"SHOFE_GOVORNICI_PRIPREMA": "80"} and o == "priprema=80"
    o, env = M.varijanta("filtar:priprema=80,")
    assert o == "filtar" and env == {"SHOFE_GOVORNICI_PRIPREMA": "80"}
    with pytest.raises(ValueError):
        M.varijanta("x:ciscenje")


def _o(duge, bez=3, broj="zadan", po_glasu=None, kratke=0.5):
    return {"broj": broj, "pronadeno": 4, "govornika": 4, "tocno_duge_bez_preklopa": duge, "tocno_kratke": kratke,
            "tocno": 0.6, "bez_govornika": bez, "po_glasu": po_glasu or {}}


def test_tablica_nacina_uz_zadano():
    zapisi = [
        {"ime": "EN2002a_buka10", "rezultati": [_o(0.64, 326, "auto"), _o(0.64, 326)]},
        {"ime": "EN2002a_buka10", "nacin": "cist+refine", "rezultati": [_o(0.71, 230, po_glasu={
            "A": {"tocno_duge_bez_preklopa": 0.4}, "B": {"tocno_duge_bez_preklopa": 0.8},
            "C": {"tocno_duge_bez_preklopa": None}})]},
        {"ime": "EN2002a_buka10", "nacin": "cist", "rezultati": [_o(0.54, 230)]},
        {"ime": "IS1009a", "rezultati": [_o(0.97, 1)]},   # bez načina → nije u tablici
    ]
    t = M.tablica_nacina(zapisi)
    redci = t.splitlines()
    assert redci[0].startswith("| snimka · način |") and len(redci) == 2 + 4
    # zadano prvo, pa načini po abecedi; razlika prema zadanom istog broja
    assert redci[2].startswith("| EN2002a_buka10 | auto |") and redci[3].startswith("| EN2002a_buka10 | zadan |")
    assert "| EN2002a_buka10 · cist | zadan | 4 / 4 | 54 % | -10 |" in t
    assert "| EN2002a_buka10 · cist+refine | zadan | 4 / 4 | 71 % | +7 | 50 % | — | — | 60 % | 230 | A 40 % |" in t
    assert "IS1009a" not in t
    assert M.tablica_nacina([zapisi[-1]]) is None


def test_tablica_nacina_voxpopuli_duge():
    """Bez preklopa (VoxPopuli): mjera su duge rečenice."""
    a = {"broj": "zadan", "pronadeno": 2, "govornika": 2, "tocno_duge": 1.0, "tocno_kratke": 0.8, "tocno": 0.95,
         "bez_govornika": 0}
    b = dict(a, tocno_duge=0.9)
    t = M.tablica_nacina([{"ime": "2m_buka10", "rezultati": [a]},
                          {"ime": "2m_buka10", "nacin": "refine", "rezultati": [b]}])
    assert "| 2m_buka10 · refine | zadan | 2 / 2 | 90 % | -10 | 80 % | — |" in t


def test_ime_s_nacinom():
    assert M._ime({"ime": "ES2002a_buka10", "nacin": "afftdn"}) == "ES2002a_buka10 · afftdn"


def test_mjeri_predaje_prekidace(tmp_path, monkeypatch):
    """--varijanta: prekidači idu u env govornici.py, oznaka i prekidači u govornici_mjerenje.json."""
    import json
    gd = tmp_path / "g"
    gd.mkdir()
    (gd / "referenca.json").write_text(json.dumps({
        "trajanje": 10.0, "recenice": [{"s": 0.0, "e": 4.0, "govornik": "A", "tekst": "x"},
                                       {"s": 5.0, "e": 9.0, "govornik": "B", "tekst": "y"}]}), encoding="utf-8")
    viden = []

    def pokreni(proj, b, env):
        viden.append((b, dict(env or {})))
        return {"govornici": [{"id": "G1"}, {"id": "G2"}],
                "odsjecci": [{"od": 0.0, "do": 4.0, "govornik": "G1"}, {"od": 5.0, "do": 9.0, "govornik": "G2"}]}, 1.0, None

    monkeypatch.setattr(M, "pokreni", pokreni)
    monkeypatch.setattr(M, "napravi_projekt", lambda g, p: (p.mkdir(parents=True, exist_ok=True), p)[1])
    monkeypatch.setattr(M, "razine_po_glasu", lambda g, r: {})
    z = M.mjeri(gd, tmp_path / "rad", "zadan", nacin="cist:ciscenje=spektar")
    assert viden == [(2, {"SHOFE_GOVORNICI_CISCENJE": "spektar"})]
    assert z["nacin"] == "cist" and z["env_nacina"] == {"SHOFE_GOVORNICI_CISCENJE": "spektar"}
    zapis = json.loads((tmp_path / "rad" / "govornici_mjerenje.json").read_text(encoding="utf-8"))
    assert zapis["nacin"] == "cist"
    # bez načina: ništa ne dodaje
    viden.clear()
    z = M.mjeri(gd, tmp_path / "rad0", "zadan")
    assert viden == [(2, {})] and z["nacin"] is None


def test_workflow_nacini():
    w = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "varijante:" in w and "VARIJANTE: ${{ inputs.varijante || '' }}" in w
    assert w.count("--broj zadan --varijanta \"$n\"") == 3   # mjeri (VoxPopuli), sat (M19.1b4b) i ami
    assert w.count("for d in rad/*__n*") == 3
    assert "for v in $AMI_BUCNI $PRVI; do" in w and "for v in 2m 2m_buka10 2m_buka5; do" in w
    assert "for v in 2m_sat_buka10 2m_sat; do" in w


def test_uzrok_krive_kratke():
    """M19.1b4b: kriva kratka rečenica — bez odsječka, u tuđem (razlivenom) odsječku ili svoj odsječak krivom."""
    ods = [{"od": 0.0, "do": 10.0, "govornik": "G1"}, {"od": 12.0, "do": 13.2, "govornik": "G1"},
           {"od": 20.0, "do": 25.0, "govornik": "G2"}]
    assert M.uzrok_krive({"s": 15.0, "e": 16.0}, ods) == ("bez odsječka", None)
    u, seg = M.uzrok_krive({"s": 4.0, "e": 5.2}, ods)
    assert u == "u tuđem odsječku" and seg["od"] == 0.0
    u, seg = M.uzrok_krive({"s": 12.1, "e": 13.0}, ods)
    assert u == "svoj odsječak" and seg["od"] == 12.0


def test_ocijeni_broji_uzroke_kratkih():
    ref = {"recenice": [{"s": 0.0, "e": 8.0, "govornik": "A"}, {"s": 8.2, "e": 9.0, "govornik": "B"},
                        {"s": 10.0, "e": 18.0, "govornik": "B"}, {"s": 18.5, "e": 19.5, "govornik": "B"},
                        {"s": 20.0, "e": 28.0, "govornik": "A"}, {"s": 30.0, "e": 31.0, "govornik": "A"}]}
    gov = {"govornici": [{"id": "G1"}, {"id": "G2"}],
           "odsjecci": [{"od": 0.0, "do": 9.0, "govornik": "G1"},     # B-ova kratka razlivena u A-ov odsječak
                        {"od": 10.0, "do": 18.0, "govornik": "G2"},
                        {"od": 18.4, "do": 19.6, "govornik": "G1"},   # B-ova kratka u svom odsječku, krivi glas
                        {"od": 20.0, "do": 28.0, "govornik": "G1"}]}  # A-ova kratka 30–31 bez odsječka
    o = M.ocijeni(ref, gov)
    assert o["tocno_kratke"] == 0.0
    assert o["kratke_uzroci"] == {"bez odsječka": 1, "u tuđem odsječku": 1, "svoj odsječak": 1}
    red = M.ispis_kratkih(o["krive_kratke"])
    assert "8.2–9.0 s glas B → A (u tuđem odsječku: 0.0–9.0 s G1)" in red and "(bez odsječka)" in red
    t = M.tablica_nacina([{"ime": "x", "nacin": None, "rezultati": [{**o, "broj": "zadan"}]},
                          {"ime": "x", "nacin": "f", "rezultati": [{**o, "broj": "zadan"}]}])
    assert "| 0 % | 1 / 1 / 1 |" in t
