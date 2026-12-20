"""M23.4b2: pravi govornici.py na zvuku Sabora (tišina i buka auta 10 dB) — koliko promjena govornika pogodi, zašto
promaši, i što od M23.4b1 (isječak preko dva govora) ostane s pravim govornicima umjesto savršenih iz reference."""
import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import govori_isjecaka as G  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
TISINA = FIX / "isjecci_sabor" / "paket_sabor.json.gz"
BUKA = FIX / "isjecci_sabor_buka" / "paket_sabor_buka10.json.gz"


def _ref(govori):
    """[(zastupnik, s, e)] → referenca s jednom rečenicom po govoru."""
    gv = [{"speaker_id": z, "govornik": z, "s": s, "e": e} for z, s, e in govori]
    return {"trajanje": govori[-1][2] + 1, "govori": gv,
            "snimke": [{"govor": i, "s": s, "e": e} for i, (_, s, e) in enumerate(govori)]}


def _seg(g, od, do):
    return {"govornik": g, "od": od, "do": do}


def _paket_ref(p):
    d = json.loads(gzip.decompress(p.read_bytes()).decode("utf-8"))
    (v,) = d.values()
    return v["referenca"], v["words"]


def test_granice_reference_samo_izmedju_razlicitih_ljudi():
    ref = _ref([("A", 0, 30), ("B", 31, 60), ("B", 61, 90), ("A", 91, 120)])
    gr = G.granice_reference(ref)
    assert [g["i"] for g in gr] == [0, 2]
    assert gr[0]["t"] == pytest.approx(30.5)


def test_granice_odsjecaka_i_pogodi():
    segs = [_seg("G1", 0, 29.8), _seg("G1", 30.0, 30.4), _seg("G2", 31.2, 60), _seg("G1", 70, 80)]
    t = G.granice_odsjecaka(segs)
    assert t == [pytest.approx(30.8), pytest.approx(65.0)]
    pog, laz = G._pogodi([30.5, 90.5], t)
    assert pog == {0} and laz == [pytest.approx(65.0)]
    # jedna nađena ne pogađa dvije prave
    pog, laz = G._pogodi([30.0, 31.5], [30.8])
    assert len(pog) == 1 and laz == []


def test_uzrok_promasaja():
    ref = _ref([("A", 0, 30), ("B", 31, 60)])
    gr = G.granice_reference(ref)[0]
    assert G.uzrok_promasaja(ref, gr, [_seg("G1", 0, 60)], []) == "isti glas"
    assert G.uzrok_promasaja(ref, gr, [_seg("G1", 0, 22), _seg("G2", 38, 60)], []) == "rupa"
    assert G.uzrok_promasaja(ref, gr, [_seg("G1", 0, 34), _seg("G2", 34, 60)], []) == "pomaknuta"


def test_tocnost_recenica():
    ref = _ref([("A", 0, 10), ("B", 11, 20), ("A", 21, 30), ("C", 31, 40)])
    segs = [_seg("G1", 0, 10), _seg("G2", 11, 20), _seg("G2", 21, 30)]
    z = G.tocnost_recenica(ref, segs)
    assert z["recenica"] == 4 and z["bez_govornika"] == 1 and z["zastupnika"] == 3 and z["govornika"] == 2
    # A → G1 (10 s) ili G2 (10 s): jedna od njegove dvije rečenice kriva; B točna
    assert z["tocne"] == 2


def test_granice_iz_reference_sve_pogodjene():
    ref, words = _paket_ref(BUKA)
    ws = [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in words]
    z = G.granice(ref, ws, G.govornici_iz_reference(ref)["odsjecci"])
    assert z["promjena"] == 25 and z["pogodjeno_govori"] == 25 and z["lazne_govori"] == 0
    assert z["tocne"] == z["recenica"] and z["bez_govornika"] == 0


def test_provjeri_istu_snimku(tmp_path):
    ref, _ = _paket_ref(BUKA)
    assert G.provjeri_istu_snimku(ref, BUKA)
    ref2 = json.loads(json.dumps(ref))
    ref2["govori"][3]["s"] += 0.5
    with pytest.raises(SystemExit):
        G.provjeri_istu_snimku(ref2, BUKA)
    # tišina i buka su ista snimka (isto sjeme)
    assert G.provjeri_istu_snimku(_paket_ref(TISINA)[0], BUKA)


def test_cli_govornici_po_paketu(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "tests" / "govori_isjecaka.py"), "mjeri", str(TISINA), str(BUKA),
                        "--govornici", str(tmp_path / "x.json")], capture_output=True, text=True)
    assert p.returncode != 0 and "--govornici" in p.stderr


def test_cli_mjeri_s_govornicima(tmp_path):
    ref, _ = _paket_ref(BUKA)
    gp = tmp_path / "gov.json"
    gp.write_text(json.dumps(G.govornici_iz_reference(ref)), encoding="utf-8")
    out = tmp_path / "rez.json"
    p = subprocess.run([sys.executable, str(ROOT / "tests" / "govori_isjecaka.py"), "mjeri", str(BUKA),
                        "--govornici", str(gp), "--json", str(out)], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    rez = json.loads(out.read_text(encoding="utf-8"))["sabor_buka10"]
    assert rez["granice"]["iz_zvuka"]["pogodjeno_govori"] == 25
    assert rez["prijedlozi"]["iz_zvuka"]["preko"] == rez["prijedlozi"]["iz_reference"]["preko"] == 0
    assert "promjene pogođene" in p.stdout


def test_workflow_govornici():
    wf = (ROOT / ".github" / "workflows" / "isjecci.yml").read_text(encoding="utf-8")
    assert "govornici:" in wf and "govori_isjecaka.py zvuk" in wf and "GOVORNICI POCETAK" in wf
    assert "env.GOVORNICI != 'samo'" in wf


# --- pravi govornici.py na zvuku (isjecci.yml, runovi 50546481444 tišina i 50546483197 buka 10 dB) ----------

OCJENE_T = [FIX / "isjecci_sabor" / f"ocjene_sabor_opus{i}.json" for i in (1, 2)]
OCJENE_B = [FIX / "isjecci_sabor_buka" / f"ocjene_sabor_buka_opus{i}.json" for i in (1, 2)]
GOV_T = FIX / "isjecci_sabor" / "govornici_sabor.json"
GOV_B = FIX / "isjecci_sabor_buka" / "govornici_sabor_buka10.json"


@pytest.fixture(scope="module")
def pravi():
    out = {}
    for paket, gov, oc in ((TISINA, GOV_T, OCJENE_T), (BUKA, GOV_B, OCJENE_B)):
        out.update(G.mjeri_paket(paket, oc, zvuk_gov=json.loads(gov.read_text(encoding="utf-8")),
                                 ispis=lambda *a, **k: None))
    return out


def test_pravi_govornici_licenca_i_izvor():
    for p in (GOV_T, GOV_B):
        d = json.loads(p.read_text(encoding="utf-8"))
        assert d["shofe"] == "0.99.76" and d["odsjecci"] and set(d["odsjecci"][0]) == {"od", "do", "govornik"}
        assert p.name in (p.parent / "IZVOR.md").read_text(encoding="utf-8")
    # u buci se sami upale filtar tutnjave i čišćenje za segmentaciju (put kao kod Marka u autu)
    assert json.loads(GOV_B.read_text(encoding="utf-8"))["postavke"]["priprema"]
    assert not json.loads(GOV_T.read_text(encoding="utf-8"))["postavke"]["priprema"]


def test_pravi_granice(pravi):
    t, b = pravi["sabor"]["granice"]["iz_zvuka"], pravi["sabor_buka10"]["granice"]["iz_zvuka"]
    assert t["promjena"] == b["promjena"] == 25
    assert t["pogodjeno_govori"] == 23 and b["pogodjeno_govori"] == 22
    assert t["lazne_govori"] <= 2 and b["lazne_govori"] <= 1
    # rupe nisu problem (M18.4 na AMI-ju 25 % rečenica bez govornika; ovdje 1 / 148)
    assert t["bez_govornika"] <= 1 and b["bez_govornika"] <= 1
    assert "rupa" not in t["uzroci"] and "rupa" not in b["uzroci"]
    # u buci svi promašaji: dva zastupnika jedan glas, a uvijek je jedan od njih kratka replika (≤ 17 s)
    assert b["uzroci"] == {"isti glas": 3}
    assert all(min(p["duljine_s"]) <= 17 for p in b["promaseno"])
    assert b["govornika"] < t["govornika"] < t["zastupnika"]


def test_pravi_prijedlozi(pravi):
    pt, pb = pravi["sabor"]["prijedlozi"], pravi["sabor_buka10"]["prijedlozi"]
    # tišina: bez 5 preko / 4 po pravilima → pravi govornici 1 / 8 (savršeni 0 / 9)
    assert (pt["bez_govornika"]["preko"], pt["iz_zvuka"]["preko"], pt["iz_reference"]["preko"]) == (5, 1, 0)
    assert (pt["bez_govornika"]["objavljivo"], pt["iz_zvuka"]["objavljivo"], pt["iz_reference"]["objavljivo"]) == (4, 8, 9)
    # buka: 4 / 3 → 2 / 5 (savršeni 0 / 7); od 0.99.77 (M23.4b3a: „Gubi pravo na." nije kraj rečenice) 3 / 4 → 1 / 6
    assert (pb["bez_govornika"]["preko"], pb["iz_zvuka"]["preko"], pb["iz_reference"]["preko"]) == (3, 1, 0)
    assert (pb["bez_govornika"]["objavljivo"], pb["iz_zvuka"]["objavljivo"], pb["iz_reference"]["objavljivo"]) == (4, 6, 7)


def test_pravi_preostali_preko_na_spojenom_glasu(pravi):
    """Prijedlozi koji i s pravim govornicima idu preko dva govora leže na promjenama koje govornici.py nije našao."""
    for ime in ("sabor", "sabor_buka10"):
        z = pravi[ime]
        prom = [p["t"] for p in z["granice"]["iz_zvuka"]["promaseno"]]
        for x in z["prijedlozi"]["iz_zvuka"]["isjecci"]:
            if "teme" in x["pogreske"]:
                assert any(x["od"] <= t <= x["do"] for t in prom), (ime, x)


def test_pravi_claudeovi(pravi):
    for ime in ("sabor", "sabor_buka10"):
        for ag, v in pravi[ime]["agenti"].items():
            k = v["iz_zvuka"]
            assert k["lazno"] == 0, ag
            assert k["upozoreno_visoko"] == k["preko_visoko"], ag   # svi ≥ 7 preko dva govora upozoreni
            assert k["upozoreno"] >= k["preko"] - 1, ag
