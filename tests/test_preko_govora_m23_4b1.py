"""M23.4b1: isječak preko dva govora — s govornicima (govornici.py) isjecci.py zna kad isječak ide s govora jednog
čovjeka na govor drugoga: kazna u heuristici, oznaka govornika u tekstu koji Claude ocjenjuje, upozorenje u
`provjeri`. Pitanje → odgovor i kratke replike u razgovoru nisu kažnjene."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import isjecci  # noqa: E402
import govori_isjecaka as G  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
TISINA = FIX / "isjecci_sabor" / "paket_sabor.json.gz"
BUKA = FIX / "isjecci_sabor_buka" / "paket_sabor_buka10.json.gz"


def rijeci(recenice, pauza=0.4, rijec=0.35):
    """[(govornik ili None, "Rečenica.")] → riječi s vremenima (svaka riječ 0,35 s, pauza iza rečenice)."""
    out, t = [], 0.5
    for g, txt in recenice:
        for w in txt.split():
            d = {"w": w, "s": round(t, 3), "e": round(t + rijec - 0.05, 3), "p": 1.0}
            if g:
                d["g"] = g
            out.append(d)
            t += rijec
        t += pauza
    return out


DUGA_A = [("G1", "Mladi odlaze iz Slavonije jer nema posla i nema stanova za mlade obitelji.")] * 4
DUGA_B = [("G2", "Porezna reforma donosi manje poreza na plaće i više novca u novčaniku građana.")] * 4


def test_bez_govornika_nista():
    w = rijeci(DUGA_A + DUGA_B)
    for x in w:
        x.pop("g")
    sn = isjecci.Snimka(w)
    assert sn.govori == [] and sn.preko_govora(0, len(w) - 1) is None
    assert sn.tekst_po_glasovima(0, len(w) - 1) == ""


def test_dva_duga_govora():
    w = rijeci(DUGA_A + DUGA_B)
    sn = isjecci.Snimka(w)
    assert [t["g"] for t in sn.govori] == ["G1", "G2"]
    a, b = 26, 77   # zadnje dvije rečenice G1 i prve dvije G2 (13 riječi po rečenici)
    dva = sn.preko_govora(a, b)
    assert dva and (dva[0]["g"], dva[1]["g"]) == ("G1", "G2")
    _, _, razlozi = isjecci.ocijeni(sn, a, b)
    assert "−prelazi s govora G1 na govor G2 (dvije misli)" in razlozi
    # isti raspon bez govornika: zaokruženost 1 bod viša (GOVOR_KAZNA 0,4 × 10)
    w0 = [{k: v for k, v in x.items() if k != "g"} for x in w]
    z0 = isjecci.ocijeni(isjecci.Snimka(w0), a, b)[1]["zaokruzenost"]
    z1 = isjecci.ocijeni(sn, a, b)[1]["zaokruzenost"]
    assert z0 - z1 == pytest.approx(4.0, abs=0.06)
    tg = sn.tekst_po_glasovima(a, b)
    assert tg.startswith("[G1] ") and " [G2] Porezna reforma" in tg


def test_unutar_jednog_govora_i_malo_drugoga():
    w = rijeci(DUGA_A + DUGA_B)
    sn = isjecci.Snimka(w)
    n_a = sum(x["g"] == "G1" for x in w)
    assert sn.preko_govora(0, n_a - 1) is None                    # samo G1
    assert sn.preko_govora(0, n_a + 3) is None                    # od G2 tek 4 riječi (< 4 s)
    assert sn.preko_govora(n_a - 4, len(w) - 1) is None           # od G1 tek 4 riječi


def test_pitanje_pa_odgovor():
    pitanje = DUGA_A[:3] + [("G1", "A što vi mislite koliko će to trajati i tko će to platiti na kraju?")]
    w = rijeci(pitanje + DUGA_B)
    sn = isjecci.Snimka(w)
    assert sn.preko_govora(10, len(w) - 1) is None


def test_kratka_replika_nije_govor():
    # gost priča, voditelj kratko (< 12 s) doda, gost nastavlja — razgovor, ne dva govora
    w = rijeci(DUGA_A[:2] + [("G2", "Da, to sam i ja čuo od susjeda prošli tjedan.")] + DUGA_A[:2])
    sn = isjecci.Snimka(w)
    assert [t["g"] for t in sn.govori] == ["G1", "G2", "G1"]
    assert sn.preko_govora(0, len(w) - 1) is None
    assert "[G2] Da, to sam" in sn.tekst_po_glasovima(0, len(w) - 1)


def test_upadica_ne_prekida_govor():
    w = rijeci(DUGA_A[:2] + [("G2", "Aha.")] + DUGA_A[:2], pauza=0.2)
    assert [t["g"] for t in isjecci.govori_snimke(w)] == ["G1"]


def test_rupe_bez_govornika():
    # rupa između dva dijela istog govornika → njemu
    w = rijeci(DUGA_A[:1] + [(None, "Ovo nitko nije čuo kako treba.")] + DUGA_A[:1])
    assert [t["g"] for t in isjecci.govori_snimke(w)] == ["G1"]
    # rupa između dvaju govornika → podijeli se na najvećoj stanci iza kraja rečenice
    w = rijeci(DUGA_A[:1] + [(None, "Prva rečenica bez govornika.")], pauza=0.3) + []
    t = w[-1]["e"] + 1.5   # dugačka stanka: ovdje se mijenja govornik
    for x in rijeci([(None, "Druga rečenica bez govornika."), ("G2", "Porezna reforma.")]):
        w.append(dict(x, s=round(x["s"] + t, 3), e=round(x["e"] + t, 3)))
    gov = isjecci.govori_snimke(w)
    assert [x["g"] for x in gov] == ["G1", "G2"]
    assert w[gov[1]["a"]]["w"] == "Druga"
    # na početku snimke rupa ide prvom govorniku
    w = rijeci([(None, "Uvod bez govornika.")] + DUGA_A[:1])
    assert isjecci.govori_snimke(w)[0] == {"g": "G1", "a": 0, "b": len(w) - 1, "s": w[0]["s"], "e": w[-1]["e"]}


def test_upozorenje_u_provjeri_i_oznake_u_popisu(tmp_path):
    w = rijeci(DUGA_A + DUGA_B)
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"words": [{k: v for k, v in x.items() if k != "g"} for x in w]}),
                                          encoding="utf-8")
    seg = [{"od": x["s"], "do": x["e"], "govornik": x["g"]} for x in w]
    (proj / "govornici.json").write_text(json.dumps({"odsjecci": seg, "govornici": [{"id": "G1", "ime": "Ana"},
                                                                                    {"id": "G2"}]}), encoding="utf-8")
    sn = isjecci.ucitaj(proj)
    a, b = 26, 77
    c = isjecci.kandidat(sn, a, b)
    c.update(id="K1", ocjena=7, razlog="Dobar.", naslov="Mladi", hook="Mladi odlaze")
    up = isjecci.upozorenja_govora(sn, c)
    assert len(up) == 1 and up[0].startswith("K1: na ") and "s govora Ana" in up[0] and "na govor G2" in up[0]
    assert "„Porezna reforma donosi manje poreza" in up[0] and "--umjesto K1" in up[0]
    assert c["tekst_glasovi"].startswith("[Ana] ")
    gr, ups = isjecci.provjeri(sn, {"isjecci": [c]})
    assert not gr and any("prelazi s govora Ana" in u for u in ups)
    txt = isjecci.tekst_popisa({"isjecci": [c]})
    assert "│ [Ana] Mladi" in txt and "[G2] Porezna" in txt
    # isječak unutar jednog govora: bez upozorenja i bez oznaka
    c2 = isjecci.kandidat(sn, 0, 51)
    c2.update(id="K2")
    assert isjecci.upozorenja_govora(sn, c2) == [] and "tekst_glasovi" not in c2


def test_cli_predlozi_s_govornicima(tmp_path):
    w = rijeci((DUGA_A + DUGA_A[:2] + DUGA_B + DUGA_B[:2]) * 2)   # govori po ~29 s
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"words": [{k: v for k, v in x.items() if k != "g"} for x in w]}),
                                          encoding="utf-8")
    seg = [{"od": x["s"], "do": x["e"], "govornik": x["g"]} for x in w]
    (proj / "govornici.json").write_text(json.dumps({"odsjecci": seg}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(ROOT / "shofe-montaza" / "scripts" / "isjecci.py"), str(proj), "predlozi"],
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode in (0, 1), p.stderr
    data = json.loads((proj / "isjecci.json").read_text(encoding="utf-8"))
    sn = isjecci.ucitaj(proj)
    # nijedan prijedlog ne ide s jednog dugog govora na drugi
    assert data["isjecci"] and all(sn.preko_govora(*c["rijeci"]) is None for c in data["isjecci"])


# --- pravi paketi Sabora (tišina M18.2 i buka auta M23.1), govornici iz reference -----------------------------

@pytest.fixture(scope="module")
def mjerenje():
    ocj_t = sorted((FIX / "isjecci_sabor").glob("ocjene_sabor_opus*.json"))
    ocj_b = sorted((FIX / "isjecci_sabor_buka").glob("ocjene_sabor_buka_opus*.json"))
    return {**G.mjeri_paket(TISINA, ocj_t, ispis=lambda *a, **k: None),
            **G.mjeri_paket(BUKA, ocj_b, ispis=lambda *a, **k: None)}


def test_sabor_prijedlozi(mjerenje):
    t, b = mjerenje["sabor"]["prijedlozi"], mjerenje["sabor_buka10"]["prijedlozi"]
    # bez govornika kao prije (M23.1): tišina 4 / 10, buka 3 / 10 po pravilima; od 0.99.77 (M23.4b3a, „Gubi pravo
    # na." više nije kraj rečenice) buka 3 preko dva govora / 4 po pravilima
    assert (t["bez_govornika"]["preko"], t["bez_govornika"]["objavljivo"]) == (5, 4)
    assert (b["bez_govornika"]["preko"], b["bez_govornika"]["objavljivo"]) == (3, 4)
    # s govornicima nijedan prijedlog preko dva govora; po pravilima 9 / 10 i 7 / 10
    assert (t["iz_reference"]["preko"], t["iz_reference"]["objavljivo"]) == (0, 9)
    assert (b["iz_reference"]["preko"], b["iz_reference"]["objavljivo"]) == (0, 7)
    # četvrtina rečenica bez govornika (buka auta, M18.4): korist se gotovo izgubi — granice govora pomaknute
    assert t["rupe_25"]["preko"] >= 3 and b["rupe_25"]["preko"] >= 3


def test_sabor_claudeovi_isjecci(mjerenje):
    for snimka in ("sabor", "sabor_buka10"):
        for ag, v in mjerenje[snimka]["agenti"].items():
            k = v["iz_reference"]
            assert k["preko"] >= 3 and k["upozoreno"] == k["preko"] and k["lazno"] == 0, (snimka, ag)
    # „dobri samo u transkriptu” iz M23.2 (buka, ≥ 7 preko dva govora: 2 po agentu) — svi upozoreni
    for v in mjerenje["sabor_buka10"]["agenti"].values():
        assert v["iz_reference"]["preko_visoko"] == 2 and v["iz_reference"]["upozoreno_visoko"] == 2


def test_skill_md():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "[G2]" in s and "prelazi s govora" in s
