"""M18.4a: govornici na pravom razgovoru (AMI) — referenca iz oznaka riječi, preklop, mjera po vrsti rečenice."""
import json
import subprocess
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import make_ami_razgovor as A  # noqa: E402
import mjerenje_govornika as M  # noqa: E402


def _w(a, b, t):
    return f'<w nite:id="x" starttime="{a}" endtime="{b}">{t}</w>'


def _p(t, a=None):
    vr = f' starttime="{a}" endtime="{a}"' if a is not None else ""
    return f'<w nite:id="x"{vr} punc="true">{t}</w>'


# A govori 0–3 s (rečenica s točkom), pa 5–9 s; B upadne „Yeah.” 6–6,5 s preko A; B 10–14 s; A stanka > 1 s
XML_A = ('<nite:root xmlns:nite="http://nite.sourceforge.net/">' + _w(0.0, 1.0, "So") + _w(1.0, 3.0, "okay")
         + _p(".", 3.0) + _w(5.0, 6.0, "we") + _w(6.0, 7.0, "should") + _w(7.0, 9.0, "start") + _p("?")
         + '<vocalsound nite:id="v" starttime="9.2" endtime="9.8" type="laugh"/>'
         + _w(16.0, 17.0, "right") + _w(18.5, 19.0, "then") + "</nite:root>")
XML_B = ('<nite:root xmlns:nite="http://nite.sourceforge.net/">' + _w(6.0, 6.5, "Yeah") + _p(".", 6.5)
         + _w(10.0, 12.0, "I") + _w(12.0, 14.0, "agree") + _p("!") + "</nite:root>")


def test_rijeci_i_recenice():
    r = A.rijeci_govornika(XML_A)
    assert [x[2] for x in r][:4] == ["So", "okay", ".", "we"] and r[2][3] and r[2][0] == 3.0
    assert r[6][3] and r[6][0] is None  # interpunkcija bez vremena ostaje (granica rečenice)
    rec = A.recenice_govornika(r, "A")
    # točka, upitnik i stanka > 1 s (17 → 18,5) dijele rečenice; smijeh nije riječ
    assert [(x["s"], x["e"], x["rijeci"]) for x in rec] == [(0.0, 3.0, 2), (5.0, 9.0, 3), (16.0, 17.0, 1),
                                                           (18.5, 19.0, 1)]
    assert rec[1]["tekst"] == "we should start" and all(x["govornik"] == "A" for x in rec)


def test_preklop_i_kratko():
    po = {"A": A.rijeci_govornika(XML_A), "B": A.rijeci_govornika(XML_B)}
    rec, govor = A.referenca_iz_rijeci(po)
    assert [x["govornik"] for x in rec] == ["A", "A", "B", "B", "A", "A"]
    a2 = rec[1]
    assert a2["s"] == 5.0 and a2["preklop"] == pytest.approx(0.125) and not a2["kratko"]  # 0,5 s od 4 s
    yeah = rec[2]
    assert yeah["s"] == 6.0 and yeah["preklop"] == 1.0 and yeah["kratko"]  # upad u cijelosti preko A
    assert rec[3]["preklop"] == 0.0
    assert A.udio_preklopa(govor) == pytest.approx(0.5 / (3 + 4 + 4 + 1 + 0.5), abs=1e-3)
    # do_s: samo rečenice koje završe do granice
    rec2, _ = A.referenca_iz_rijeci(po, do_s=9.5)
    assert [x["s"] for x in rec2] == [0.0, 5.0, 6.0]


def _zip(put, sastanak="ES2002a"):
    with zipfile.ZipFile(put, "w") as z:
        z.writestr(f"words/{sastanak}.A.words.xml", XML_A)
        z.writestr(f"words/{sastanak}.B.words.xml", XML_B)
        z.writestr(f"words/{sastanak}x.C.words.xml", XML_B)  # drugi sastanak sa sličnim imenom — ne smije ući


def test_citaj_oznake(tmp_path):
    _zip(tmp_path / A.ANOT_ZIP)
    po = A.citaj_oznake(tmp_path / A.ANOT_ZIP, "ES2002a")
    assert sorted(po) == ["A", "B"]
    with pytest.raises(SystemExit):
        A.citaj_oznake(tmp_path / A.ANOT_ZIP, "TS3003a")


def test_napravi(tmp_path):
    izv = tmp_path / "ami_izvor"
    izv.mkdir()
    _zip(izv / A.ANOT_ZIP)
    with wave.open(str(izv / "ES2002a.Mix-Headset.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.sin(np.arange(20 * 16000) / 10) * 3000).astype(np.int16).tobytes())
    ref = A.napravi(tmp_path / "ami" / "ES2002a", "ES2002a", izv)
    d = json.loads((tmp_path / "ami" / "ES2002a" / "referenca.json").read_text(encoding="utf-8"))
    assert d["trajanje"] == pytest.approx(20.0, abs=0.05) and d["govor"] == "ami" and d["varijanta"] == "ES2002a"
    assert d["glasovi"]["B"] == {"recenica": 1, "kratkih": 1, "u_preklopu": 1, "govori_s": 4.5}
    assert d["preklop_prag"] == 0.2 and "CC BY 4.0" in d["izvor"] and len(d["recenice"]) == 6 == len(ref["recenice"])
    with wave.open(str(tmp_path / "ami" / "ES2002a" / "govor.wav")) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
    # skraćeno na 15 s
    A.napravi(tmp_path / "kratko", "ES2002a", izv, minuta=0.25)
    d = json.loads((tmp_path / "kratko" / "referenca.json").read_text(encoding="utf-8"))
    assert d["trajanje"] == pytest.approx(15.0, abs=0.05) and max(x["e"] for x in d["recenice"]) <= 15.0
    # buka auta čuva oznake preklopa (make_buka_auta, sintetska buka bez interneta)
    subprocess.run([sys.executable, str(ROOT / "tests" / "make_buka_auta.py"), "napravi", str(tmp_path / "kratko"),
                    str(tmp_path / "kratko_buka10"), "--snr", "10", "--buka", "sinteticka"], check=True,
                   capture_output=True)
    d2 = json.loads((tmp_path / "kratko_buka10" / "referenca.json").read_text(encoding="utf-8"))
    assert d2["udio_preklopa"] == d["udio_preklopa"] and d2["recenice"][2]["preklop"] == d["recenice"][2]["preklop"]


REF = {"trajanje": 20.0, "preklop_prag": 0.2, "udio_preklopa": 0.1, "recenice": [
    {"s": 0, "e": 3, "govornik": "A", "preklop": 0.0}, {"s": 5, "e": 9, "govornik": "A", "preklop": 0.125},
    {"s": 6, "e": 6.5, "govornik": "B", "preklop": 1.0}, {"s": 10, "e": 14, "govornik": "B", "preklop": 0.0},
    {"s": 16, "e": 19, "govornik": "A", "preklop": 0.3}]}


def _gov(ods):
    return {"govornici": [{"id": g} for g in sorted({s[2] for s in ods})],
            "odsjecci": [{"od": a, "do": b, "govornik": g} for a, b, g in ods]}


def test_ocjena_po_preklopu():
    # Shofe ne vidi upad „Yeah” (cijeli 5–9 s je G1), ostalo točno
    o = M.ocijeni(REF, _gov([(0, 3, "G1"), (5, 9, "G1"), (10, 14, "G2"), (16, 19, "G1")]))
    assert o["u_preklopu"] == 2 and o["tocno_preklop"] == 0.5 and o["tocno_bez_preklopa"] == 1.0
    assert o["tocno_duge_bez_preklopa"] == 1.0 and o["tocno"] == pytest.approx(0.8)
    z = [{"ime": "ES2002a", "minuta": 0.3, "buka": None, "udio_preklopa": 0.1,
          "rezultati": [dict(o, broj="auto", brzina=20.0)]}]
    t = M.tablica_preklopa(z)
    assert "| ES2002a | auto | 10 % | 2 / 5 | 80 % | 100 % | 100 % |" in t and t.rstrip().endswith("| 50 % | 0 |")
    # M18.4b1: po stvarnom govorniku — A ima 3 rečenice (dvije duge bez preklopa, obje točne), B ne čuje upad
    assert o["po_glasu"]["A"] == {"recenica": 3, "bez_govornika": 0, "duge_bez_preklopa": 2,
                                  "tocno_duge_bez_preklopa": 1.0}
    assert o["po_glasu"]["B"]["recenica"] == 2 and o["po_glasu"]["B"]["duge_bez_preklopa"] == 1
    o3 = M.ocijeni(REF, _gov([(0, 3, "G1"), (10, 14, "G2")]))
    assert o3["po_glasu"]["A"]["bez_govornika"] == 2 and o3["po_glasu"]["A"]["tocno_duge_bez_preklopa"] == 0.5
    # M18.4b1: mjerenje s drugom pripremom zvuka ima svoje ime u obje tablice
    zp = [dict(z[0], ime="EN2002a_buka10", priprema="0", rezultati=[dict(o, broj="auto", brzina=20.0, kratkih=1,
                                                                        pronadeno=2, govornika=2, prolazi=False)])]
    assert "| EN2002a_buka10 · bez filtra | auto |" in M.tablica_preklopa(zp)
    assert "| EN2002a_buka10 · filtar 120 Hz |" in M.tablica([dict(zp[0], priprema="120")])
    assert "| EN2002a_buka10 |" in M.tablica([dict(zp[0], priprema=None)])
    # M18.4b1b: čišćenje za segmentaciju u imenu i tablica po govorniku od najtišeg
    zc = [dict(zp[0], priprema=None, ciscenje="spektar", razine_po_glasu={"A": -30.0, "B": -45.5})]
    assert "| EN2002a_buka10 · čišćenje spektar | auto |" in M.tablica_preklopa(zc)
    tg = M.tablica_po_glasu(zc)
    assert "| EN2002a_buka10 · čišćenje spektar | auto | B (-45.5): 100 % · 0 / 2; A (-30): 100 % · 0 / 3 |" in tg
    assert M.tablica_po_glasu([dict(zc[0], razine_po_glasu={})]) is None
    # M18.4b2: usporedba sa starim grupiranjem (bez skupina tihih komadića; prekidač ostaje)
    assert "| TS3003a · bez tihih | auto |" in M.tablica_preklopa([dict(zp[0], ime="TS3003a", priprema=None,
                                                                        buka=None, tihi="0")])
    assert "bez tihih" not in M.tablica_preklopa([dict(zp[0], ime="TS3003a", priprema=None, buka=None, tihi=None)])
    # VoxPopuli (bez oznake preklopa): ništa novo u ocjeni ni tablici
    ref = {"trajanje": 20.0, "recenice": [dict({k: v for k, v in r.items() if k != "preklop"}) for r in REF["recenice"]]}
    o2 = M.ocijeni(ref, _gov([(0, 3, "G1")]))
    assert "u_preklopu" not in o2
    assert M.tablica_preklopa([{"ime": "2m", "rezultati": [dict(o2, broj="auto")]}]) is None


def test_workflow_ami():
    w = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    for v in ("ami:", "tests/make_ami_razgovor.py", "EN2002a,ES2002a,IS1009a,TS3003a", "mjerenje_smijeha.py skini",
              "_buka10", "--naslov \"Govornici na pravom razgovoru (AMI, M18.4)\"", "ami-govornici-",
              "_buka5", "actions/cache/save@v5", "if: always()", "restore-keys", "--najmanje 1",
              "shofe-montaza/scripts/titlovi.py", "ami/*/referenca.json"):
        assert v in w
    assert "--tihi-min-s grozd --broj auto" not in w   # M18.4b3: usporedba s 0.99.44 odlučena, više se ne vrti


def test_tihi_po_glasu_i_tablica():
    """M18.4b2b: komadići po stvarnom glasu iz grupiranje.tihi_dijag (sitni grozd → glas po većini)."""
    gov = {"grupiranje": {
        "sitni_odsjecci": [[0, 100, 1], [100, 103, 5], [103, 108, 6], [110, 115, 7], [120, 128, 8]],
        "slicnosti": {"1-5": 0.62, "1-6": 0.4, "5-6": 0.55, "5-7": 0.3, "6-7": 0.35, "1-7": 0.2, "1-8": 0.9,
                      "5-8": 0.1, "6-8": 0.2, "7-8": 0.1},
        "tihi_dijag": {"mjesta": 1, "prag": 0.6, "min_s": 10.0, "prag_skupine": 0.6, "govornika_prvi": 2,
                       "skupine": [{"kljuc": 5, "clanovi": [5], "govori_s": 3.0, "slicnost": 0.62,
                                    "razlog": "malo govora"},
                                   {"kljuc": 6, "clanovi": [6, 7], "govori_s": 10.0, "slicnost": 0.4,
                                    "razlog": "izabrana"}],
                       "komadici": {"5": 0.62, "6": 0.4, "7": 0.38, "8": 0.9}}}}
    kal = {"grozdovi": {"1": {"glas": "A"}, "5": {"glas": "B"}, "6": {"glas": "B"}, "7": {"glas": "C"},
                        "8": {"glas": "A"}}}
    t = M.tihi_po_glasu(gov, kal)
    b = t["po_glasu"]["B"]
    assert b["komadica"] == 2 and b["govori_s"] == 8.0 and b["medjusobno"] == [0.55, 0.55, 0.55]
    assert b["prema_govorniku"] == [0.4, 0.62, 0.62]
    assert [(x["clanova"], x["tudih"], x["razlog"]) for x in b["skupine"]] == [(2, 1, "izabrana"), (1, 0, "malo govora")]
    assert t["po_glasu"]["C"]["medjusobno"] is None and t["mjesta"] == 1
    red = M.ispis_tihih(t)
    assert "mjesta 1" in red[0] and any("B: 2 komadića 8.0 s; međusobno min/med/max 0.55/0.55/0.55" in r for r in red)
    # u tablici samo glasovi s ≥ 10 s govora u komadićima; ime s pragom skupine
    o = {"broj": "zadan", "tihi_po_glasu": t, "po_glasu": {"B": {"tocno_duge_bez_preklopa": 0.0}}}
    assert M.tablica_tihih([{"ime": "TS3003a", "rezultati": [o]}]) is None
    tt = M.tablica_tihih([{"ime": "TS3003a", "tihi_prag": "0.5", "rezultati": [o]}], barem_s=5)
    assert "| TS3003a · skupina od 0.5 | zadan | B | 0 % | 2 · 8.0 s | 0.55 / 0.55 / 0.55 | 0.40 / 0.62 / 0.62 |" in tt
    assert "2 (+1 tuđih) · 10.0 s · 0.4 · izabrana" in tt
    assert "· skupina ≥ 15 s" in M._ime({"ime": "x", "tihi_min_s": "15"})
    assert M._ime({"ime": "x", "tihi_min_s": "grozd"}) == "x · skupina kao 0.99.44"
    assert M.tihi_po_glasu({"grupiranje": {}}, kal) is None


def test_razine_po_glasu(tmp_path):
    """Medijan razine dugih rečenica bez preklopa po govorniku (tko je tih, M18.4b1)."""
    import make_buka_auta as B
    t = np.arange(int(20 * B.SR)) / B.SR
    x = np.zeros_like(t, dtype=np.float32)
    x[:int(9 * B.SR)] = 0.1 * np.sin(2 * np.pi * 200 * t[:int(9 * B.SR)])        # A glasan
    x[int(10 * B.SR):int(14 * B.SR)] = 0.01 * np.sin(2 * np.pi * 200 * t[:int(4 * B.SR)])  # B 20 dB tiši
    B.pisi_wav(tmp_path / "govor.wav", x.astype(np.float32))
    r = M.razine_po_glasu(tmp_path, REF)
    assert set(r) == {"A", "B"} and r["A"] == pytest.approx(-23.0, abs=0.3) and r["B"] == pytest.approx(-43.0, abs=0.3)
    assert M.razine_po_glasu(tmp_path / "nema", REF) == {}
