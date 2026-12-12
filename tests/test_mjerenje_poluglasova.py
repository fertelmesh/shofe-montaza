"""M17.2a: mjerenje poluglasova — referenca iz modela (lažni model po glasnoći), pravi plan.py + render.build_cuts,
razlozi zašto se poluglas čuje u videu, paket kroz log."""
import base64
import json
from pathlib import Path

import numpy as np
import pytest

import mjerenje_poluglasova as mpg

TESTS = Path(__file__).resolve().parent

# (riječ, od, do) u vremenu cijele snimke
RIJECI = [("Danas", 0.60, 0.95), ("i", 1.00, 1.80), ("govorimo", 1.85, 2.40), ("o", 2.50, 2.98),
          ("proračunu", 3.26, 3.90), ("to", 4.00, 4.30),
          ("je", 5.30, 5.50), ("važno", 5.55, 5.95), ("eee", 6.00, 6.40), ("za", 6.45, 6.60), ("nas.", 6.65, 7.00),
          ("Hvala", 8.00, 8.45), ("ehm", 8.50, 8.90), ("lijepo", 8.95, 9.40), ("Mislim", 9.50, 9.95),
          ("je", 10.00, 10.40), ("dobro.", 10.45, 10.90),
          ("Kraj", 11.50, 11.95), ("mmm", 12.00, 12.30), ("hvala.", 12.35, 12.80)]
# glasni ton = poluglas za lažni model; 7,80 je na samom početku snimke 2 → rub segmentacije, van
POLUGLASOVI = [(1.30, 1.80), (3.00, 3.24), (4.50, 5.00), (6.00, 6.40), (7.80, 8.00), (8.50, 8.90), (10.00, 10.40)]
OCEKIVANO = {1.30: ("upijen", True), 3.00: ("rupa", True), 4.50: ("stanka", False), 6.00: ("maknut", False),
             8.50: ("zapisan", True), 10.00: ("kao_rijec", True)}


def lazni_model(x):
    n = len(x) // 320
    fr = np.asarray(x[:n * 320]).reshape(n, 320)
    return (np.sqrt((fr ** 2).mean(axis=1)) > 0.05).astype(np.float32)


@pytest.fixture(scope="module")
def govor(tmp_path_factory):
    d = tmp_path_factory.mktemp("govor")
    sr = mpg.SR
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.003, int(15 * sr)).astype(np.float32)
    t = np.arange(len(x)) / sr
    for a, b in POLUGLASOVI:
        m = (t >= a - 1e-6) & (t < b - 1e-6)
        x[m] += 0.3 * np.sin(2 * np.pi * 180 * t[m])
    mpg.pisi_wav(d / "govor.wav", x)
    ref = {"trajanje": 15.0,
           "govori": [{"id": "g", "govornik": "z", "s": 0.5, "e": 14.5, "snimki": 2, "tekst": ""}],
           "snimke": [{"id": "s1", "govor": 0, "s": 0.5, "e": 7.5, "t": ""},
                      {"id": "s2", "govor": 0, "s": 7.8, "e": 14.5, "t": ""}]}
    (d / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def ref_dir(govor, tmp_path_factory):
    rad = tmp_path_factory.mktemp("ref")
    mpg.referenca(govor, rad, vjerojatnosti=lazni_model, ispis=lambda *a, **k: None)
    return rad


def _lazni(nacin, govor):
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    pomaci = {ime: od for ime, od, _ in mpg.dijelovi(ref, nacin, 15.0)}

    def transkribiraj(proj, motor="auto", ispis=print):
        pomak = pomaci[Path(proj).parent.name]
        words = [{"w": w, "s": round(s - pomak, 3), "e": round(e - pomak, 3), "p": 0.9} for w, s, e in RIJECI]
        (Path(proj) / "transcript.json").write_text(json.dumps({"language": "hr", "words": words,
                                                                "obrada": {"motor": "lazni"}}), encoding="utf-8")
        return 0.1
    return transkribiraj


def _napravi(izvor, proj):
    Path(proj).mkdir(parents=True, exist_ok=True)
    return Path(proj)


@pytest.fixture(scope="module")
def izmjereno(govor, ref_dir, tmp_path_factory):
    out = {}
    for nacin in ("reel", "dugo"):
        rad = tmp_path_factory.mktemp(nacin) / nacin
        out[nacin] = (rad, mpg.mjeri(govor, ref_dir, rad, nacin, transkribiraj=_lazni(nacin, govor),
                                     napravi=_napravi, ispis=lambda *a, **k: None))
    return out


def test_intervali_kao_u_modelu():
    p = np.zeros(100)
    p[0:5] = 1          # na početku snimke → van
    p[10:13] = 1        # 0,06 s < 0,08 → van
    p[20:30] = 0.9      # 0,40–0,60
    p[40:44] = 0.6      # 0,80–0,88
    p[95:] = 1          # do kraja → van
    assert mpg.intervali(p) == [(0.4, 0.6), (0.8, 0.88)]
    assert mpg.intervali(p, bez_ruba=False)[0] == (0.0, 0.1)
    assert mpg.intervali(p, prag=0.7) == [(0.4, 0.6)]


def test_komadi_do_30_s():
    assert mpg.komadi(10 * mpg.SR) == [(0, 10 * mpg.SR)]
    k = mpg.komadi(70 * mpg.SR)
    assert len(k) == 3 and k[0][0] == 0 and k[-1][1] == 70 * mpg.SR
    assert all(b - a <= 30 * mpg.SR for a, b in k)


def test_referenca(ref_dir):
    pg = json.loads((ref_dir / "poluglasovi.json").read_text(encoding="utf-8"))
    nadeni = [(p["s"], p["e"]) for p in pg["poluglasovi"]]
    ocek = [(a, b) for a, b in POLUGLASOVI if a != 7.80]
    assert len(nadeni) == len(ocek)
    for (a, b), (x, y) in zip(ocek, nadeni):
        assert abs(a - x) <= 0.021 and abs(b - y) <= 0.021
    P = np.load(ref_dir / "p.npy")
    assert P.dtype == np.uint8 and len(P) == 750
    assert P[int(1.5 / 0.02)] == 255 and P[int(2.5 / 0.02)] == 0


def test_znacajke():
    x = np.zeros(mpg.SR, np.float32)
    x[8000:] = 0.5 * np.sin(2 * np.pi * 440 * np.arange(8000) / mpg.SR)
    db, mel = mpg.znacajke(x)
    assert len(db) == 50 and mel.shape == (50, 32) and mel.dtype == np.uint8
    assert db[5] <= -100 and -12 <= db[40] <= -6
    assert mel[40].argmax() == int(np.argmax(mpg.poluglas._mel_filtri()[:, int(440 / (mpg.SR / 512))]))


@pytest.mark.parametrize("nacin", ["reel", "dugo"])
def test_razlozi(izmjereno, nacin):
    rad, rez = izmjereno[nacin]
    assert rez["poluglasova"] == 6
    po = {round(o["s"], 1): o for o in rez["poluglasovi"]}
    for s, (razlog, cuje) in OCEKIVANO.items():
        o = po[round(s, 1)]
        assert (o["razlog"], o["cuje"]) == (razlog, cuje), (s, o)
    assert po[1.3]["polozaj"] == "kraj" and po[1.3]["rijec"] == "i"
    assert po[10.0]["rijec"] == "je"
    assert po[8.5]["token"] == "ehm" and po[8.5]["zapisan"]
    assert po[3.0]["razmak"] == pytest.approx(0.28, abs=0.01)
    assert rez["cuje_se"] == 4 and rez["udio_cuje"] == pytest.approx(4 / 6, abs=1e-3) and rez["prolazi"] is False
    assert rez["razlozi"] == {"upijen": 1, "rupa": 1, "zapisan": 1, "kao_rijec": 1}
    assert rez["izrezani"] == {"stanka": 1, "maknut": 1}
    # „mmm" plan makne, a tu poluglasa nema → moguće prava riječ
    assert rez["maknuto_planom"] == 2
    assert [x.split()[0] for x in rez["maknuto_bez_reference"]] == ["mmm"]
    assert rez["zapisanih"] == 2 and rez["motori"] == ["lazni"]
    assert (rad / "ocjena.json").exists() and (rad / "znacajke.npz").exists()


def test_reel_projekt_po_govoru(izmjereno):
    meta = json.loads((izmjereno["reel"][0] / "projekti.json").read_text(encoding="utf-8"))
    assert [(p["ime"], p["pomak"]) for p in meta["projekti"]] == [("reel00", 0.2)]
    x = mpg.citaj_wav(izmjereno["reel"][0] / "reel00" / "izvor" / "govor.wav")
    assert abs(len(x) / mpg.SR - 14.6) < 0.01
    meta = json.loads((izmjereno["dugo"][0] / "projekti.json").read_text(encoding="utf-8"))
    assert [(p["ime"], p["pomak"]) for p in meta["projekti"]] == [("dugo", 0.0)]


def test_cuje_se_samo_neprekinut_komad():
    """Poluglas u dugoj stanci: rub reza (0,12 s iza riječi + 0,05 s prije sljedeće) nije jedan komad."""
    words = [{"w": "prvo", "s": 0.5, "e": 1.0}, {"w": "drugo", "s": 1.4, "e": 1.9}]
    edit = {"odsjecci": [{"id": 1, "od": 0.5, "do": 1.0, "tekst": "prvo", "zadrzi": True},
                         {"id": 2, "od": 1.4, "do": 1.9, "tekst": "drugo", "zadrzi": True}]}
    rez = mpg.ocijeni([{"s": 1.0, "e": 1.4}], [{"ime": "x", "pomak": 0.0, "trajanje": 3.0, "words": words,
                                                 "edit": edit}])
    o = rez["poluglasovi"][0]
    # render.build_cuts poravna rezove na sličice (30 fps): ~0,1 s iza riječi + ~0,03 s prije sljedeće
    assert 0.1 <= o["ostalo"] <= 0.2 and o["najdulji"] < mpg.CUJE_OD
    assert not o["cuje"] and o["razlog"] == "stanka"
    rez = mpg.ocijeni([{"s": 1.0, "e": 1.4}], [{"ime": "x", "pomak": 0.0, "trajanje": 3.0, "words": words,
                                                 "edit": edit}], cuje_od=0.09)
    assert rez["poluglasovi"][0]["razlog"] == "rub"


def test_rupa_kad_sljedeca_rijec_pocne_usred_poluglasa():
    """Parakeet u CI-ju: „igrama" do 987,26, poluglas 987,32–987,60, „želim" od 987,50 — stanka 0,24 s je u
    odsječku (ne reže se), a razmak se mjeri do „želim", ne do riječi iza nje."""
    words = [{"w": "igrama", "s": 0.70, "e": 1.264}, {"w": "želim", "s": 1.504, "e": 1.984},
             {"w": "uspjeh", "s": 1.984, "e": 2.464}]
    edit = {"odsjecci": [{"id": 1, "od": 0.70, "do": 2.464, "tekst": "igrama želim uspjeh", "zadrzi": True}]}
    o = mpg.ocijeni([{"s": 1.32, "e": 1.60}], [{"ime": "x", "pomak": 0.0, "trajanje": 3.0, "words": words,
                                                 "edit": edit}])["poluglasovi"][0]
    assert o["cuje"] and o["razlog"] == "rupa" and o["razmak"] == pytest.approx(0.24, abs=0.001)


def test_tablica(izmjereno):
    t = mpg.tablica([izmjereno["reel"][1], izmjereno["dugo"][1]])
    for s in ("Poluglasovi na pravom govoru", "4 (67 %)", "❌", "upijen", "kao_rijec", "rupa", "zapisan",
              "maknut", "stanka", "0,2–0,4 s", "mmm", "„i”"):
        assert s in t, s


def test_izvoz_uvoz_pa_plan(izmjereno, tmp_path):
    rad, rez = izmjereno["reel"]
    paket = mpg.izvoz(rad, tmp_path / "paket.npz")
    log = tmp_path / "log.txt"
    b64 = base64.encodebytes(Path(paket).read_bytes()).decode()
    log.write_text("2026-12-11T05:00:00.1Z nešto\n" + "\n".join(
        f"2026-12-11T05:00:01.{k:07d}Z {r}" for k, r in enumerate([mpg.PAKET_OD] + b64.splitlines() + [mpg.PAKET_DO])),
        encoding="utf-8")
    novi = tmp_path / "uvezeno"
    mpg.uvoz(log, novi)
    assert (novi / "p.npy").exists() and (novi / "znacajke.npz").exists()
    # M17.3a: mjeri sprema tekst govora u RAD, paket ga nosi (titl spontanog govora se mjeri iz paketa)
    assert json.loads((novi / "referenca.json").read_text(encoding="utf-8"))["govori"]
    r2 = mpg.ocijeni_rad(novi, ispis=lambda *a, **k: None)
    assert (r2["cuje_se"], r2["razlozi"], r2["izrezani"]) == (rez["cuje_se"], rez["razlozi"], rez["izrezani"])
    r3 = mpg.plan(novi, ispis=lambda *a, **k: None)      # pravi plan.py ponovo na spremljenom transkriptu
    assert r3["cuje_se"] == rez["cuje_se"]


def test_bez_zastite_rezne_zasticene(izmjereno, tmp_path):
    """M17.2d2e: zaštićen poluglas velikog modela („zadrzi": true, "zastita") se ne broji kao rez; `bez-zastite`
    ga reže → čuje se manje, oznaka u tablici."""
    import shutil
    rad, rez = izmjereno["reel"]
    cuje = [o for o in rez["poluglasovi"] if o["cuje"]]
    assert cuje
    kopija = tmp_path / "reel"
    shutil.copytree(rad, kopija)
    meta = json.loads((kopija / "projekti.json").read_text(encoding="utf-8"))
    o = cuje[0]
    p = next(p for p in meta["projekti"] if p["pomak"] <= o["s"] and o["e"] <= p["pomak"] + p["trajanje"])
    put = kopija / p["ime"] / "projekt" / "edit.json"
    edit = json.loads(put.read_text(encoding="utf-8"))
    edit["poluglasovi_model"] = "veliki"
    edit.setdefault("poluglasovi", []).append({"od": round(o["s"] - p["pomak"] - 0.02, 3),
                                               "do": round(o["e"] - p["pomak"] + 0.02, 3), "p": 0.9,
                                               "zadrzi": True, "zastita": "rijec"})
    put.write_text(json.dumps(edit), encoding="utf-8")
    r1 = mpg.ocijeni_rad(kopija, ispis=lambda *a, **k: None)
    assert r1["cuje_se"] == rez["cuje_se"] and r1["nacin"] == "reel (veliki)" and "veliki" in r1["poluglas_modeli"]
    r2 = mpg.bez_zastite(kopija, tmp_path / "bez", ispis=lambda *a, **k: None)
    assert r2["cuje_se"] == rez["cuje_se"] - 1 and r2["nacin"] == "reel (veliki, bez zaštite)"
    assert mpg.main(["tablica", str(kopija), str(tmp_path / "bez")]) is None


def test_workflow():
    y = (TESTS.parent / ".github" / "workflows" / "poluglasovi.yml").read_text(encoding="utf-8")
    for s in ("make_govori.py", "mjerenje_poluglasova.py referenca", "mjerenje_poluglasova.py mjeri",
              "mjerenje_poluglasova.py tablica", "mjerenje_poluglasova.py izvoz", "PAKET POLUGLASOVI POCETAK",
              "PAKET POLUGLASOVI KRAJ", "voxpopuli-hr-test-v1", "download.pytorch.org/whl/cpu", "transformers",
              "GITHUB_STEP_SUMMARY", "workflow_dispatch", "reel", "dugo",
              "doctor.py --preuzmi poluglas", "SHOFE_POLUGLAS_VELIKI", "mjerenje_poluglasova.py bez-zastite"):
        assert s in y, s
    assert mpg.PAKET_OD in y and mpg.PAKET_DO in y


def test_brzina_modela_iz_edita():
    """M17.2d2f: edit.json "poluglasovi_s" (veliki model u plan.py) → s po minuti zvuka za tablicu."""
    P = [{"trajanje": 60.0, "edit": {"poluglasovi_s": 30.0}}, {"trajanje": 120.0, "edit": {"poluglasovi_s": 30.0}},
         {"trajanje": 50.0, "edit": {"poluglasovi_model": "mali"}}]
    assert mpg.brzina_modela(P) == {"model_s": 60.0, "model_s_po_minuti": 20.0}
    assert mpg.brzina_modela(P[2:]) == {}
    # M17.2d2g2: kaskada odustala (procjena preko granice) → broji se, i kad nijedan projekt nema veliki model
    Q = [{"trajanje": 600.0, "edit": {"poluglasovi_model": "mali",
                                      "poluglasovi_proracun": {"procjena_s": 300, "granica_s": 200}}}]
    assert mpg.brzina_modela(Q) == {"proracun_odustao": 1}
    assert mpg.brzina_modela(P + Q)["proracun_odustao"] == 1
