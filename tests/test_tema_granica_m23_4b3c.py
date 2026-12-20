"""M23.4b3c: Claudeova tema (analiza.json `teme`, korak 1) je tvrda granica isječka.

Do 0.99.77 isječak preko granice teme dobio je samo −0,25 od zaokruženosti (≈ −0,6 boda), pa je u buci auta prošao
prijedlog sa 6 s govora sljedećeg zastupnika (M23.1). Od 0.99.78: granica teme se privuče na najbliži početak
rečenice, prijedlozi se biraju unutar jedne teme dok ima mjesta (tek onda preko granice, s kaznom −1 bod), a
`provjeri` upozori na Claudeov isječak koji prelazi iz jedne njegove teme u drugu."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(TESTS))

import isjecci  # noqa: E402
import mjerenje_isjecaka as mi  # noqa: E402

FIX = TESTS / "fixtures"
TISINA = FIX / "isjecci_sabor" / "paket_sabor.json.gz"
BUKA = FIX / "isjecci_sabor_buka" / "paket_sabor_buka10.json.gz"
VOX = FIX / "isjecci" / "paket_g1.json.gz"
SKRIPTA = ROOT / "shofe-montaza" / "scripts" / "isjecci.py"


def rijeci(recenice, pauza=0.4, rijec=0.35, t=0.5):
    """["Rečenica.", …] → riječi s vremenima (svaka riječ 0,35 s, pauza iza rečenice)."""
    out = []
    for txt in recenice:
        for w in txt.split():
            out.append({"w": w, "s": round(t, 3), "e": round(t + rijec - 0.05, 3), "p": 1.0})
            t += rijec
        t += pauza
    return out


A = ["Mladi odlaze iz Slavonije jer nema posla i nema stanova za mlade obitelji."] * 6     # 13 riječi, ~4,95 s
B = ["Porezna reforma donosi manje poreza na plaće i više novca u novčaniku građana."] * 6


def _tema(w, a, b, naslov):
    return {"od": w[a]["s"], "do": w[b]["e"], "naslov": naslov}


def _dvije_teme(w, n_a, pomak=0.0):
    return [{"od": w[0]["s"], "do": w[n_a - 1]["e"] + pomak, "naslov": "Mladi odlaze"},
            {"od": w[n_a]["s"] + pomak, "do": w[-1]["e"], "naslov": "Porezna reforma"}]


# --- granice tema ----------------------------------------------------------------------------------------------

def test_granica_na_pocetku_teme():
    w = rijeci(A + B)
    n_a = 6 * 13
    assert isjecci.granice_tema(w, _dvije_teme(w, n_a)) == [(n_a, "Mladi odlaze", "Porezna reforma")]
    # manje od dvije teme ili neispravne teme → nema granica
    assert isjecci.granice_tema(w, _dvije_teme(w, n_a)[:1]) == []
    assert isjecci.granice_tema(w, [{"od": "x"}, {"do": 3}]) == []
    assert isjecci.granice_tema(w, None) == []


def test_granica_usred_recenice_privuce_se_na_pocetak_recenice():
    """Claude piše teme iz transkripta: granica 2 s prije ili poslije prave ide na najbliži početak rečenice."""
    w = rijeci(A + B)
    n_a = 6 * 13
    for pomak in (-2.0, -1.0, 1.0, 2.0):
        assert isjecci.granice_tema(w, _dvije_teme(w, n_a, pomak))[0][0] == n_a
    # usred duge rečenice bez početka rečenice u blizini → riječ na granici
    dugo = rijeci([" ".join(["riječ"] * 60) + "."] * 2)
    teme = [{"od": 0.0, "do": 10.0, "naslov": "x"}, {"od": 10.0, "do": dugo[-1]["e"], "naslov": "y"}]
    (k, _, _), = isjecci.granice_tema(dugo, teme)
    assert dugo[k - 1]["e"] <= 10.0 + 0.4 and abs(dugo[k]["s"] - 10.0) <= 0.4


def test_rupa_izmedju_tema_dvije_granice():
    w = rijeci(A + A + B)
    n = 6 * 13
    teme = [_tema(w, 0, n - 1, "Prva"), _tema(w, 2 * n, len(w) - 1, "Druga")]   # srednjih 6 rečenica bez teme
    g = isjecci.granice_tema(w, teme)
    assert [x[0] for x in g] == [n, 2 * n]
    assert g[0][1:] == ("Prva", "") and g[1][1:] == ("", "Druga")


def test_preko_teme_samo_kad_ima_dosta_od_obje():
    w = rijeci(A + B)
    n_a = 6 * 13
    sn = isjecci.Snimka(w, {"teme": _dvije_teme(w, n_a)})
    assert sn.preko_teme(0, n_a - 1) is None                         # samo prva tema
    assert sn.preko_teme(0, n_a + 7) is None                         # od druge 8 riječi = 2,4 s govora (< 3 s)
    assert sn.preko_teme(n_a - 8, len(w) - 1) is None
    assert sn.preko_teme(n_a - 26, n_a + 25)[0] == n_a               # po dvije rečenice svake teme
    assert isjecci.Snimka(w).preko_teme(0, len(w) - 1) is None       # bez tema ništa


# --- ocjena i odabir ---------------------------------------------------------------------------------------------

def test_kazna_jedan_bod_i_razlog_s_imenima_tema():
    w = rijeci(A + B)
    n_a = 6 * 13
    a, b = n_a - 39, n_a + 38                                        # tri rečenice svake teme (~30 s)
    sn = isjecci.Snimka(w, {"teme": _dvije_teme(w, n_a)})
    h, d, razlozi = isjecci.ocijeni(sn, a, b)
    assert "−prelazi u drugu temu („Mladi odlaze“ → „Porezna reforma“)" in razlozi
    z0 = isjecci.ocijeni(isjecci.Snimka(w), a, b)[1]["zaokruzenost"]
    assert z0 - d["zaokruzenost"] == pytest.approx(10 * isjecci.TEMA_KAZNA, abs=0.06)
    # unutar jedne teme: bonus kao prije (+0,1)
    d1 = isjecci.ocijeni(sn, 0, 77)[1]["zaokruzenost"]
    assert d1 - isjecci.ocijeni(isjecci.Snimka(w), 0, 77)[1]["zaokruzenost"] == pytest.approx(1.0, abs=0.06)


def test_prijedlozi_unutar_tema_dok_ima_mjesta():
    w = rijeci(A + B)
    n_a = 6 * 13
    sn = isjecci.Snimka(w, {"teme": _dvije_teme(w, n_a)})
    sve = isjecci.svi_prozori(sn)
    unutra = isjecci.svi_prozori(sn, preko_tema=False)
    preko = isjecci.svi_prozori(sn, preko_tema=True)
    assert len(unutra) + len(preko) == len(sve) and unutra and preko
    izbor = isjecci.odaberi_po_temama(sn, 2)
    assert len(izbor) == 2 and all(sn.preko_teme(a, b) is None for a, b in izbor)
    # treći više nema mjesta unutar tema → tek tada isječak preko granice (s kaznom)
    izbor3 = isjecci.odaberi_po_temama(sn, 3)
    assert izbor3[:2] == izbor and all(sn.preko_teme(a, b) for a, b in izbor3[2:])
    # bez tema: isto kao do sada
    s0 = isjecci.Snimka(w)
    assert isjecci.odaberi_po_temama(s0, 3) == isjecci.odaberi(s0, isjecci.svi_prozori(s0), 3)


def test_kratke_teme_ne_ostave_snimku_bez_prijedloga():
    """Teme kraće od 20 s: unutar njih nema isječka → prijedlozi i dalje postoje (preko granica, s kaznom)."""
    w = rijeci(A + B)
    teme = [_tema(w, k, min(k + 25, len(w) - 1), f"T{k}") for k in range(0, len(w), 26)]   # po 2 rečenice
    sn = isjecci.Snimka(w, {"teme": teme})
    assert not isjecci.svi_prozori(sn, preko_tema=False)
    izbor = isjecci.odaberi_po_temama(sn, 2)
    assert izbor and all(sn.preko_teme(a, b) for a, b in izbor)


# --- provjeri ----------------------------------------------------------------------------------------------------

def _projekt(tmp_path, w, teme, govornici=None):
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"words": w}), encoding="utf-8")
    (proj / "analiza.json").write_text(json.dumps({"teme": teme}, ensure_ascii=False), encoding="utf-8")
    if govornici:
        (proj / "govornici.json").write_text(json.dumps(govornici), encoding="utf-8")
    return proj


def test_upozorenje_u_provjeri(tmp_path):
    w = rijeci(A + B)
    n_a = 6 * 13
    sn = isjecci.ucitaj(_projekt(tmp_path, w, _dvije_teme(w, n_a)))
    c = isjecci.kandidat(sn, n_a - 39, n_a + 38)
    c.update(id="K1", ocjena=7, razlog="Dobar.", naslov="Mladi", hook="Mladi odlaze")
    up = isjecci.upozorenja_teme(sn, c)
    assert len(up) == 1 and up[0].startswith("K1: na ")
    assert "iz teme „Mladi odlaze“ u temu „Porezna reforma“" in up[0]
    assert "„Porezna reforma donosi manje" in up[0] and "--umjesto K1" in up[0] and "analiza.json" in up[0]
    gr, ups = isjecci.provjeri(sn, {"isjecci": [c]})
    assert not gr and any("iz teme „Mladi odlaze“" in u for u in ups)
    c2 = isjecci.kandidat(sn, 0, 77)
    c2.update(id="K2", ocjena=7, razlog="Dobar.", naslov="Mladi", hook="Mladi odlaze")
    assert isjecci.upozorenja_teme(sn, c2) == []


def test_isto_mjesto_ne_javlja_dvaput_uz_govornike(tmp_path):
    """Tema i govor se mijenjaju na istom mjestu → jedno upozorenje (o govoru), ne dva."""
    w = rijeci(A + B)
    n_a = 6 * 13
    seg = [{"od": x["s"], "do": x["e"], "govornik": "G1" if i < n_a else "G2"} for i, x in enumerate(w)]
    sn = isjecci.ucitaj(_projekt(tmp_path, w, _dvije_teme(w, n_a), {"odsjecci": seg}))
    c = isjecci.kandidat(sn, n_a - 39, n_a + 38)
    c.update(id="K1", ocjena=7, razlog="Dobar.", naslov="Mladi", hook="Mladi odlaze")
    gr, ups = isjecci.provjeri(sn, {"isjecci": [c]})
    assert sum("prelazi s govora" in u for u in ups) == 1 and not any("iz teme" in u for u in ups)


def test_cli_predlozi_unutar_tema(tmp_path):
    w = rijeci((A + B) * 2)
    n = 6 * 13
    teme = [_tema(w, k * n, (k + 1) * n - 1, f"Tema {k + 1}") for k in range(4)]
    proj = _projekt(tmp_path, w, teme)
    r = subprocess.run([sys.executable, str(SKRIPTA), str(proj), "predlozi", "--broj", "4"], capture_output=True,
                       text=True, encoding="utf-8")
    assert r.returncode == 1, r.stderr
    d = json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))
    assert len(d["isjecci"]) == 4
    assert all("prelazi u drugu temu" not in " ".join(c["heuristika"]["razlozi"]) for c in d["isjecci"])
    assert sorted(c["tema"] for c in d["isjecci"]) == ["Tema 1", "Tema 2", "Tema 3", "Tema 4"]


# --- pravi paketi (Sabor u tišini i u buci auta 10 dB, VoxPopuli) --------------------------------------------------

@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    t = tmp_path_factory.mktemp("rad")
    return {"tisina": mi.uvoz(TISINA, t / "t")[0], "buka": mi.uvoz(BUKA, t / "b")[0], "vox": mi.uvoz(VOX, t / "v")[0]}


def test_teme_iz_reference_u_buci_7_od_10(radovi):
    """Teme na granicama govora (kao M23.1): u buci 6 → 7 / 10, prijedloga preko teme 1 → 0; tišina ostaje 9 / 10."""
    for ime, n in (("tisina", 9), ("buka", 7)):
        ref = json.loads((radovi[ime] / "referenca.json").read_text(encoding="utf-8"))
        z = mi.predlozi_na_kopiji(radovi[ime], mi.teme_iz_reference(ref), None, 10)
        assert z["isjecaka"] == 10 and z["objavljivo"] == n and z["po_pravilu"]["teme"] == 0, ime


def _agent(ime):
    return json.loads(next(FIX.glob(f"isjecci*/{ime}.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("rad,ime,n,preko", [
    ("tisina", "ocjene_sabor_opus1", 9, 1),         # 0.99.77: 8 / 10, preko teme 2
    ("tisina", "ocjene_sabor_opus2", 9, 1),         # 0.99.77: 7 / 10, preko teme 3
    ("buka", "ocjene_sabor_buka_opus1", 6, 2),      # isto: obje preostale su unutar agentove teme od dva govora
    ("buka", "ocjene_sabor_buka_opus2", 7, 2),
    ("buka", "ocjene_sabor_buka_b3b_opus1", 10, 0),
    ("vox", "ocjene_sonnet2", 9, 0),                # 0.99.77: 8 / 10, preko teme 1
    ("vox", "ocjene_opus1", 10, 0),
])
def test_agentove_teme(radovi, rad, ime, n, preko):
    """Prijedlozi s temama i trenucima pravih agenata (M18.2, M23.2, M23.4b3b, M12): nigdje gore, Sabor u tišini
    7–8 → 9 / 10. Što preostane preko dva govora leži unutar agentove teme koja sama obuhvaća dva govora —
    zato SKILL.md (korak 5): novi govor drugog čovjeka = nova tema."""
    o = _agent(ime)
    z = mi.predlozi_na_kopiji(radovi[rad], o["teme"], o["trenuci"], 10)
    assert z["isjecaka"] == 10 and z["objavljivo"] == n and z["po_pravilu"]["teme"] == preko


def test_preostali_preko_govora_su_unutar_agentove_teme(radovi):
    ref = json.loads((radovi["buka"] / "referenca.json").read_text(encoding="utf-8"))
    G = ref["govori"]
    for ime in ("ocjene_sabor_buka_opus1", "ocjene_sabor_buka_b3b_opus2"):
        o = _agent(ime)
        z = mi.predlozi_na_kopiji(radovi["buka"], o["teme"], o["trenuci"], 10)
        for c in z["isjecci"]:
            if "teme" in c["pogreske"]:
                promjena = G[c["govor_do"]]["s"]
                assert any(t["od"] < promjena - 3 and t["do"] > promjena + 3 for t in o["teme"]), (ime, c["id"])


def test_upozorenje_na_claudeove_isjecke(radovi):
    """Claudeovi konačni isječci četiriju agenata Sabora (52): preko vlastite teme 5, od toga 4 i preko dva govora
    (reference) — dva s ocjenom 7; peti (ocjena 8) ima 7 s nove teme iza retoričkog pitanja."""
    ukupno, i_govor = 0, 0
    for rad, imena in (("tisina", ("ocjene_sabor_opus1", "ocjene_sabor_opus2")),
                       ("buka", ("ocjene_sabor_buka_opus1", "ocjene_sabor_buka_opus2"))):
        ref = json.loads((radovi[rad] / "referenca.json").read_text(encoding="utf-8"))
        words = json.loads((radovi[rad] / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
        for ime in imena:
            o = _agent(ime)
            sn = isjecci.Snimka(words, {"teme": o["teme"]})
            oc = {x["id"]: x for x in mi.ocijeni(o["isjecci"], words, ref)["isjecci"]}
            for c in o["isjecci"]:
                a, b = mi.rijeci_isjecka(words, c)
                if a is not None and isjecci.upozorenja_teme(sn, {**c, "rijeci": [a, b]}):
                    ukupno += 1
                    i_govor += "teme" in oc[c["id"]]["pogreske"]
    assert (ukupno, i_govor) == (5, 4)


# --- upute --------------------------------------------------------------------------------------------------------

def test_skill_md():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "hard bounds for clips" in s and "M23.4b3c" in s
    assert "prelazi u drugu temu" in s and "iz teme" in s
    r = (ROOT / "shofe-montaza" / "README.md").read_text(encoding="utf-8")
    assert "0.99.78" in r
