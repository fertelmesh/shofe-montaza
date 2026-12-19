"""M22.3a: reel iz auta s dugim stankama bez govora (make_pokusaji.py --duge-stanke) i ocjena izmišljenih riječi
u njima (mjerenje_pokusaja.ocijeni_stanke, tablica „Duge stanke bez govora”, pokusaji.yml ulaz `duge_stanke`)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_buka_auta as mb  # noqa: E402
import make_pokusaji as mp  # noqa: E402
import mjerenje_pokusaja as mj  # noqa: E402
from test_pokusaji import lazni_fleurs, lazni_transcribe  # noqa: E402,F401

SR = 16000
TIHO = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def oba(lazni_fleurs, tmp_path_factory):  # noqa: F811
    """Isti reelovi bez dugih stanki i s njima (vjerojatnost 0,5)."""
    bez = tmp_path_factory.mktemp("bez")
    sa = tmp_path_factory.mktemp("sa")
    rb = mp.napravi(bez, reelova=2, minuta=1.2, izvor=lazni_fleurs, sjeme=5)
    rs = mp.napravi(sa, reelova=2, minuta=1.2, izvor=lazni_fleurs, sjeme=5, duge=0.5)
    return bez, rb, sa, rs


def _wav(put):
    return mb.citaj_wav(put)


def test_bez_dugih_stanki_reel_isti_kao_prije(oba, lazni_fleurs, tmp_path):  # noqa: F811
    bez, rb, _, _ = oba
    mp.napravi(tmp_path, reelova=2, minuta=1.2, izvor=lazni_fleurs, sjeme=5, duge=0.0)
    for n in (1, 2):
        assert (tmp_path / f"reel{n}" / "govor.wav").read_bytes() == (bez / f"reel{n}" / "govor.wav").read_bytes()
        ref = json.loads((tmp_path / f"reel{n}" / "referenca.json").read_text(encoding="utf-8"))
        assert "duge_stanke" not in ref and ref == rb[n - 1]


def test_iste_misli_i_pokusaji_samo_dulje_stanke(oba):
    _, rb, _, rs = oba
    ukupno = 0
    for a, b in zip(rb, rs):
        ka = [(u["misao"], u["uloga"], u["oblik"], u["datoteka"], u["udio"], round(u["e"] - u["s"], 3))
              for u in a["uzimanja"]]
        kb = [(u["misao"], u["uloga"], u["oblik"], u["datoteka"], u["udio"], round(u["e"] - u["s"], 3))
              for u in b["uzimanja"]]
        assert ka == kb
        duge = {st["misao"]: st for st in b["duge_stanke"]}
        ukupno += len(duge)
        assert b["duge_udio"] == 0.5
        for ua, ub in zip(a["uzimanja"], b["uzimanja"]):
            prvo = ub is next(u for u in b["uzimanja"] if u["misao"] == ub["misao"])
            if prvo and ub["misao"] in duge:
                st = duge[ub["misao"]]
                assert mp.DUGA_STANKA[0] - 1e-3 <= ub["stanka_prije"] <= mp.DUGA_STANKA[1] + 1e-3
                assert abs(st["e"] - ub["s"]) < 1e-3 and abs(st["e"] - st["s"] - ub["stanka_prije"]) < 2e-3
            else:
                assert ua["stanka_prije"] == ub["stanka_prije"]
        # duga stanka zamijeni običnu (0,4–1,2 s)
        dulje = sum(st["e"] - st["s"] for st in duge.values())
        assert dulje - mp.STANKA_MISLI[1] * len(duge) - 0.01 <= b["trajanje"] - a["trajanje"] <= dulje
    assert ukupno >= 2


def test_u_dugoj_stanci_nema_govora_a_govor_je_isti(oba):
    bez, rb, sa, rs = oba
    for n in (1, 2):
        xa, xb = _wav(bez / f"reel{n}" / "govor.wav"), _wav(sa / f"reel{n}" / "govor.wav")
        for st in rs[n - 1]["duge_stanke"]:
            y = xb[int((st["s"] + 0.05) * SR):int((st["e"] - 0.05) * SR)]
            assert float(np.sqrt(np.mean(y ** 2))) < 1e-3
        # svako uzimanje: isti zvuk (vremena u referenci su zaokružena na ms → poravnaj na ±1 ms)
        for ua, ub in zip(rb[n - 1]["uzimanja"][:8], rs[n - 1]["uzimanja"][:8]):
            a = xa[int(ua["s"] * SR) + 20:int(ua["e"] * SR) - 20]
            b0 = int(ub["s"] * SR) + 20
            assert min(float(np.abs(a - xb[b0 + d:b0 + d + len(a)]).max()) for d in range(-17, 18)) < 0.01


def test_buka_auta_puni_stanku_a_snr_mjeri_samo_govor(oba, tmp_path):
    bez, _, sa, rs = oba
    pa = mb.napravi(bez / "reel1", tmp_path / "bez", 10, buka="sinteticka")
    pb = mb.napravi(sa / "reel1", tmp_path / "sa", 10, buka="sinteticka")
    assert abs(pa["snr_govorni_pojas_db"] - 10) < 0.5 and abs(pb["snr_govorni_pojas_db"] - 10) < 0.5
    x = _wav(tmp_path / "sa" / "govor.wav")
    ref = json.loads((tmp_path / "sa" / "referenca.json").read_text(encoding="utf-8"))
    assert ref["duge_stanke"] == rs[0]["duge_stanke"]
    st = ref["duge_stanke"][0]
    y = x[int(st["s"] * SR):int(st["e"] * SR)]
    assert 20 * np.log10(float(np.sqrt(np.mean(y ** 2)))) > -60


@pytest.fixture(scope="module")
def izmjereno(oba, tmp_path_factory):
    _, _, sa, _ = oba
    rad = tmp_path_factory.mktemp("rad")
    rez = [mj.mjeri(sa / f"reel{n}", rad / f"reel{n}", transkribiraj=lazni_transcribe, ispis=TIHO) for n in (1, 2)]
    return rad, rez


def test_tocan_prijepis_stanke_izrezane_bez_rijeci(izmjereno):
    _, rez = izmjereno
    for r in rez:
        st = r["stanke"]
        assert st["stanki"] == len(st["popis"]) and st["rijeci"] == 0 and st["u_titlu"] == 0
        assert st["najvise_ostalo_s"] <= mj.CILJ_STANKA_OSTAJE and st["prolazi"]
        # ništa drugo se ne mijenja: pokušaji i misli kao na reelu bez stanki
        assert r["krivo"] == 0
    u = mj.stanke_ukupno(rez)
    assert u["stanki"] == sum(r["stanke"]["stanki"] for r in rez) and u["prolazi"]


def test_izmisljene_rijeci_u_stanci_i_u_titlu():
    st = [{"s": 10.0, "e": 20.0, "misao": 3}, {"s": 40.0, "e": 44.0, "misao": 6}]
    words = [{"w": "kraj", "s": 9.5, "e": 9.95}, {"w": "rub", "s": 10.0, "e": 10.4},
             {"w": "Hvala", "s": 14.0, "e": 14.4}, {"w": "što", "s": 14.5, "e": 14.7, "izvor": "parakeet"},
             {"w": "pratite", "s": 17.0, "e": 17.5}, {"w": "početak", "s": 20.0, "e": 20.5}]
    rasponi = [(0.0, 10.3), (13.8, 14.8), (19.9, 30.0), (40.0, 40.5), (43.8, 50.0)]
    o = mj.ocijeni_stanke(st, words, rasponi)
    p1, p2 = o["popis"]
    assert p1["rijeci"] == 3 and p1["u_titlu"] == 2 and p1["tekst"] == "Hvala što* pratite"
    assert abs(p1["ostalo_s"] - (0.3 + 1.0 + 0.1)) < 1e-6
    assert p2["rijeci"] == 0 and abs(p2["ostalo_s"] - 0.7) < 1e-6
    assert o["rijeci"] == 3 and o["u_titlu"] == 2 and not o["prolazi"]
    assert abs(o["najvise_ostalo_s"] - 1.4) < 1e-6
    # bez riječi u titlu, ali predugo ostalo → ne prolazi; samo u prijepisu (izrezano) → prolazi
    assert not mj.ocijeni_stanke(st[1:], words, [(40.0, 41.5)])["prolazi"]
    assert mj.ocijeni_stanke(st[:1], words, [(0.0, 10.2)])["prolazi"]


def test_tablica_json_i_ponovi_plan(izmjereno, tmp_path):
    rad, rez = izmjereno
    t = mj.tablica(rez)
    assert "Duge stanke bez govora (M22.3a)" in t and "| **ukupno** |" in t
    assert "Duge stanke" not in mj.tablica([dict(r, stanke=None) for r in rez])
    json_put = tmp_path / "t.json"
    mj.main(["tablica", *[str(rad / r["ime"]) for r in rez], "--json", str(json_put)])
    d = json.loads(json_put.read_text(encoding="utf-8"))
    assert d["stanke"]["stanki"] == mj.stanke_ukupno(rez)["stanki"]
    r2 = mj.ponovi_plan(rad / "reel1", ispis=TIHO)
    assert r2["stanke"]["stanki"] == rez[0]["stanke"]["stanki"]


def test_tablica_ispise_izmisljene_rijeci():
    z = {"ime": "buka_reel1", "stanke": mj.ocijeni_stanke(
        [{"s": 10.0, "e": 20.0, "misao": 3}], [{"w": "Hvala", "s": 14.0, "e": 14.4}], [(13.0, 15.0)])}
    t = "\n".join(mj.tablica_stanki([z]))
    assert "buka_reel1 prije misli 3 (10.0–20.0 s, u titlu 1): Hvala" in t and "❌" in t


def test_paket_nosi_duge_stanke(izmjereno, tmp_path):
    rad, rez = izmjereno
    mj.izvoz([rad / r["ime"] for r in rez], tmp_path / "p.json.gz")
    for r in mj.uvoz(tmp_path / "p.json.gz", tmp_path / "u"):
        ref = json.loads((r / "referenca.json").read_text(encoding="utf-8"))
        assert ref["duge_stanke"]


def test_cli_i_workflow(lazni_fleurs, tmp_path):  # noqa: F811
    assert mp.main([str(tmp_path / "r"), "--reelova", "1", "--minuta", "0.8", "--izvor", str(lazni_fleurs),
                    "--sjeme", "7", "--duge-stanke", "1"]) == 0
    ref = json.loads((tmp_path / "r" / "reel1" / "referenca.json").read_text(encoding="utf-8"))
    misli = {u["misao"] for u in ref["uzimanja"]}
    assert len(ref["duge_stanke"]) == len(misli) - 1          # vjerojatnost 1: prije svake misli osim prve
    wf = (ROOT / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "duge_stanke:" in wf and "DUGE_STANKE: ${{ inputs.duge_stanke || '0' }}" in wf
    assert wf.count('--duge-stanke "$DUGE_STANKE"') == 2
    assert "inputs.duge_stanke || ''" in wf.split("concurrency:")[1].split("jobs:")[0]


# --- pravi whisper + Parakeet, run 50442142213 (0.99.73, buka 10 dB, duge stanke 0,4) ---------------------------

PAKETI = ROOT / "tests" / "fixtures" / "pokusaji_buka" / "m22_3a"


@pytest.fixture(scope="module", params=["tisina", "buka10"])
def pravi(request, tmp_path_factory):
    rad = tmp_path_factory.mktemp(request.param)
    radovi = mj.uvoz(PAKETI / f"paket_{request.param}.json.gz", rad)
    return request.param, [mj.ponovi_plan(r, ispis=TIHO) for r in sorted(radovi)]


def test_pravi_whisper_stanke_bez_izmisljotina_i_izrezane(pravi):
    ime, rez = pravi
    u = mj.stanke_ukupno(rez)
    assert u["stanki"] == 19 and 150 <= u["sekundi"] <= 152
    assert u["rijeci"] == 0 and u["u_titlu"] == 0
    assert u["najvise_ostalo_s"] <= 0.25 and u["prolazi"]


def test_pravi_whisper_pokusaji_uz_duge_stanke(pravi):
    ime, rez = pravi
    u = mj.ukupno(rez)
    assert (u["izbaceno"], u["pokusaja"], u["krivo"], u["zadrzanih"], u["okrnjeno"]) == (50, 50, 0, 62, 0)


def test_pravi_paketi_isti_reelovi_kao_bez_dugih_stanki():
    """Iste misli i pokušaji kao paket M22.2a (sjeme 11 / 29) — duge stanke ne mijenjaju scenarij."""
    import gzip
    novi = json.loads(gzip.decompress((PAKETI / "paket_buka10.json.gz").read_bytes()))
    stari = json.loads(gzip.decompress((ROOT / "tests" / "fixtures" / "pokusaji_buka" / "m22_2" /
                                        "paket_buka10_epyc.json.gz").read_bytes()))
    assert sorted(novi) == sorted(stari)
    for ime in novi:
        a = [(u["misao"], u["uloga"], u["datoteka"], u["udio"]) for u in stari[ime]["referenca"]["uzimanja"]]
        b = [(u["misao"], u["uloga"], u["datoteka"], u["udio"]) for u in novi[ime]["referenca"]["uzimanja"]]
        assert a == b
        assert novi[ime]["referenca"]["duge_udio"] == 0.4 and "duge_stanke" not in stari[ime]["referenca"]
        # ni Parakeet ne čuje ništa u stankama
        dw = (novi[ime].get("drugi") or {}).get("words") or []
        for st in novi[ime]["referenca"]["duge_stanke"]:
            assert not [w for w in dw if st["s"] + 0.3 <= (w["s"] + w["e"]) / 2 <= st["e"] - 0.3]
