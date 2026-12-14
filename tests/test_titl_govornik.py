"""M18.4b3: titl po govorniku — novi govornik = novi titl, izmjena dvojice = titl s crticom po retku, kratka
potvrda preko tuđe rečenice („aha”) ne lomi titl. Bez govornika (reel jednog čovjeka) sve isto kao prije."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_ami_razgovor  # noqa: E402
import mjerenje_govornika  # noqa: E402
import prijevod  # noqa: E402
import render  # noqa: E402
import titlovi  # noqa: E402


def W(t, s, e, g):
    return {"t": t, "s": s, "e": e, "g": g}


def razgovor():
    return [W("Mislim", 0, 0.4, "G1"), W("da", 0.4, 0.6, "G1"), W("je", 0.6, 0.8, "G1"), W("aha", 0.85, 1.1, "G2"),
            W("to", 1.1, 1.3, "G1"), W("bitno.", 1.3, 1.8, "G1"),
            W("Je", 2.0, 2.2, "G1"), W("li", 2.2, 2.3, "G1"), W("to", 2.3, 2.5, "G1"), W("istina?", 2.5, 3.0, "G1"),
            W("Je.", 3.2, 3.5, "G2"),
            W("Onda", 3.7, 3.9, "G1"), W("idemo", 3.9, 4.2, "G1"), W("dalje", 4.2, 4.5, "G1"), W("i", 4.5, 4.6, "G1"),
            W("pričamo", 4.6, 5.0, "G1"), W("o", 5.0, 5.1, "G1"), W("klimi", 5.1, 5.5, "G1"),
            W("A", 5.6, 5.7, "G2"), W("ja", 5.7, 5.9, "G2"), W("mislim", 5.9, 6.2, "G2"), W("da", 6.2, 6.3, "G2"),
            W("nije", 6.3, 6.6, "G2"), W("tako", 6.6, 7.0, "G2"), W("jednostavno", 7.0, 7.6, "G2"),
            W("kako", 7.6, 7.8, "G2"), W("kažeš,", 7.8, 8.2, "G2"), W("ali", 8.2, 8.4, "G2"), W("dobro.", 8.4, 8.8, "G2")]


def test_govornici_titla_upadica_i_odgovor():
    ws = razgovor()
    gt = titlovi.govornici_titla(ws)
    assert gt[3] == "G1"            # „aha” usred G1-ove rečenice ostaje u njegovu titlu
    assert gt[10] == "G2"           # „Je.” iza upitnika je odgovor drugoga
    assert gt[18] == "G2"
    assert titlovi.govornici_titla([dict(w, g="G1") for w in ws]) == [None] * len(ws)   # jedan govornik
    assert titlovi.govornici_titla([{k: v for k, v in w.items() if k != "g"} for w in ws]) == [None] * len(ws)
    # predug otok (3 riječi) nije upadica
    ws2 = ws[:3] + [W("da", 0.85, 0.9, "G2"), W("da", 0.9, 0.95, "G2"), W("da", 0.95, 1.05, "G2")] + ws[4:6]
    assert titlovi.govornici_titla(ws2)[3:6] == ["G2"] * 3


def test_titl_lomi_na_govorniku_i_crtica_za_izmjenu():
    ws = razgovor()
    cues = titlovi.make_cues(ws, 10.0)
    retci = [c["retci"] for c in cues]
    assert ["Mislim da je to bitno."] in retci                         # M18.4b3d: „aha” izostavljen
    assert ["- Je li to istina?", "- Je."] in retci                       # izmjena dvojice = jedan titl
    assert ["Onda idemo dalje i pričamo o klimi"] in retci              # G2 ne ulazi u G1-ov titl
    assert all(not any("klimi A" in r for r in x) for x in retci)
    for a, b in zip(cues, cues[1:]):
        assert a["od"] < a["do"] <= b["od"]
    # bez govornika: isto kao prije M18.4b3 (G2 „A ja mislim…” u istom titlu s G1)
    bez = titlovi.make_cues([{k: v for k, v in w.items() if k != "g"} for w in ws], 10.0)
    assert any("klimi A ja" in " ".join(c["retci"]) for c in bez)
    assert not any(r.startswith(titlovi.CRTICA) for c in bez for r in c["retci"])


def test_crtica_samo_za_kratke_izmjene():
    # dugi odgovor (> 42 znaka) ne stane u redak → zasebni titlovi, bez crtica
    ws = [W("Kako", 0, 0.3, "G1"), W("si?", 0.3, 0.6, "G1"),
          W("Dobro", 0.8, 1.1, "G2"), W("sam,", 1.1, 1.4, "G2"), W("hvala", 1.4, 1.7, "G2"), W("na", 1.7, 1.8, "G2"),
          W("pitanju,", 1.8, 2.2, "G2"), W("a", 2.2, 2.3, "G2"), W("ti", 2.3, 2.5, "G2"), W("kako", 2.5, 2.8, "G2"),
          W("si", 2.8, 3.0, "G2"), W("danas", 3.0, 3.4, "G2"), W("nakon", 3.4, 3.7, "G2"), W("puta?", 3.7, 4.0, "G2")]
    cues = titlovi.make_cues(ws, 5.0)
    assert cues[0]["retci"] == ["Kako si?"]
    assert all(not r.startswith(titlovi.CRTICA) for c in cues for r in c["retci"])
    # stanka > 0,7 s između izmjena → nisu jedan titl
    ws = [W("Kako", 0, 0.3, "G1"), W("si?", 0.3, 0.6, "G1"), W("Dobro.", 1.6, 2.0, "G2")]
    assert [c["retci"] for c in titlovi.make_cues(ws, 3.0)] == [["Kako si?"], ["Dobro."]]


def test_upisani_titl_lomi_na_govorniku():
    st = {"max_rijeci": 6, "max_znakova": 60}
    ws = [W("idemo", 0, 0.3, "G1"), W("dalje", 0.3, 0.6, "G1"), W("A", 0.7, 0.8, "G2"), W("ja", 0.8, 1.0, "G2"),
          W("mislim", 1.0, 1.3, "G2")]
    assert [[w["t"] for w in c] for c in render.chunk_words(ws, st)] == [["idemo", "dalje"], ["A", "ja", "mislim"]]
    bez = [{k: v for k, v in w.items() if k != "g"} for w in ws]
    assert len(render.chunk_words(bez, st)) == 1


def test_out_words_nosi_govornika():
    words = [{"w": "Dobar", "s": 0.0, "e": 0.3, "g": "G1"}, {"w": "dan.", "s": 0.3, "e": 0.6, "g": "G1"},
             {"w": "Bok.", "s": 0.8, "e": 1.1, "g": "G2"}]
    cuts = [{"a": 0.0, "b": 2.0, "o": 0.0}]
    kept = [(0, "Dobar"), (1, "dan."), ([2], ["Bok,", "bok."])]
    ws = render.out_words(words, kept, cuts, set())
    assert [w.get("g") for w in ws] == ["G1", "G1", "G2", "G2"]


def test_prijevod_izmjene_redak_po_govorniku():
    cue = {"od": 0.0, "do": 2.0, "retci": ["- Je li to istina?", "- Je."]}
    out, err, _ = prijevod.build([{"en": "- Is that true? - It is."}], [cue])
    assert out[0]["retci"] == ["- Is that true?", "- It is."] and not err
    out, _, _ = prijevod.build([{"en": "- Is that true? | - It is."}], [cue])
    assert out[0]["retci"] == ["- Is that true?", "- It is."]


def test_rijeci_reference_ami():
    po = {"A": [(0.0, 0.4, "So", False), (0.4, 0.9, "yeah", False), (None, None, ".", True)],
          "B": [(0.5, 0.7, "Mm-hmm", False), (None, None, ".", True), (5.0, 5.2, "late", False)]}
    r = make_ami_razgovor.rijeci_reference(po, do_s=3.0)
    assert [(x["t"], x["govornik"]) for x in r] == [("So", "A"), ("yeah.", "A"), ("Mm-hmm.", "B")]
    assert r[1]["s"] < r[2]["s"] or r[2]["s"] == 0.5


def test_mjerenje_titla_po_govorniku():
    ws = razgovor()
    rijeci = [{"t": w["t"], "s": w["s"], "e": w["e"], "govornik": w["g"]} for w in ws]
    odsjecci = [{"od": 0.0, "do": 3.05, "govornik": "G1"}, {"od": 3.15, "do": 3.55, "govornik": "G2"},
                {"od": 3.65, "do": 5.55, "govornik": "G1"}, {"od": 5.58, "do": 8.9, "govornik": "G2"}]
    t = mjerenje_govornika.titl_po_govorniku(rijeci, odsjecci)
    assert t["rijeci"] == len(ws)
    assert t["bez"]["mijesanih"] >= 2 and t["sa"]["mijesanih"] == 1   # ostaje samo „aha” u G1-ovu titlu
    assert t["sa"]["rijeci_tudih"] == 1 and t["sa"]["s_crticom"] == 1
    assert t["bez"]["s_crticom"] == 0
    assert t["staro"]["s_crticom"] == 0            # staro izglađivanje: „Je.” pripisan onome tko pita
    assert t["staro"]["titlova"] == t["sa"]["titlova"] + 1   # „Je.” sam u titlu umjesto s pitanjem
    zapis = {"ime": "AMI_X", "rezultati": [{"broj": "auto", "titl": t}]}
    tab = mjerenje_govornika.tablica_titla([zapis])
    assert "AMI_X" in tab and "→" in tab
    ref = {"recenice": [{"s": 0.0, "e": 1.8, "govornik": "G1"}, {"s": 5.6, "e": 8.8, "govornik": "G2"}],
           "rijeci": rijeci, "trajanje": 9.0}
    o = mjerenje_govornika.ocijeni(ref, {"odsjecci": odsjecci, "govornici": [{"id": "G1"}, {"id": "G2"}]})
    assert o["titl"]["sa"]["mijesanih"] == 1



def _potvrda_preko_recenice():
    """A govori dugu rečenicu, B kaže „yeah” preko njegove riječi „friday”, pa odgovara (kao u AMI-ju)."""
    a = [("I", 0.0, 0.3), ("think", 0.35, 0.7), ("we", 0.75, 0.9), ("should", 0.95, 1.3), ("move", 1.35, 1.7),
         ("the", 1.75, 1.85), ("meeting", 1.9, 2.4), ("to", 2.45, 2.6), ("friday", 2.65, 3.2), ("because", 3.3, 3.8),
         ("of", 3.85, 4.0), ("the", 4.05, 4.15), ("deadline.", 4.2, 4.9)]
    b = [("yeah", 2.7, 3.0), ("Okay,", 5.3, 5.6), ("friday", 5.7, 6.1), ("works", 6.15, 6.5), ("for", 6.55, 6.7),
         ("me.", 6.75, 7.1)]
    r = [{"t": t, "s": s, "e": e, "govornik": "A"} for t, s, e in a]
    r += [{"t": t, "s": s, "e": e, "govornik": "B"} for t, s, e in b]
    return sorted(r, key=lambda x: (x["s"], x["e"]))


def test_odsjecci_reference_spajaju_pauze_i_preklapaju_se():
    r = _potvrda_preko_recenice()
    seg = mjerenje_govornika.odsjecci_reference(r)
    assert [(x["govornik"], x["od"], x["do"]) for x in seg] == [("A", 0.0, 4.9), ("B", 2.7, 3.0), ("B", 5.3, 7.1)]
    ws = [dict(x, _ref=x["govornik"]) for x in r]
    pr = mjerenje_govornika.rijeci_u_preklopu(ws)
    assert [w["t"] for w, x in zip(ws, pr) if x] == ["friday", "yeah"]


def test_kraci_odsjecak_u_preklopu(monkeypatch):
    import govornici
    seg = [{"od": 0.0, "do": 4.9, "govornik": "G1"}, {"od": 2.7, "do": 3.0, "govornik": "G2"}]
    yeah = {"t": "yeah", "s": 2.72, "e": 2.98}
    assert govornici._overlap_speaker(yeah, seg) == "G1"             # zadano: prvi s najvećim preklapanjem
    assert govornici._overlap_speaker(yeah, seg, kraci=True) == "G2"  # mjerni prekidač: kraći odsječak
    ws = [{"t": "a", "s": 2.0, "e": 2.6}, yeah, {"t": "b", "s": 3.4, "e": 3.8}]
    assert [w["g"] for w in govornici.assign_words(ws, seg, preklop="")] == ["G1", "G1", "G1"]   # do 0.99.46
    monkeypatch.setenv("SHOFE_GOVORNICI_PREKLOP", "kraci")
    # otok od jedne riječi kraći od 0,5 s ipak izglađen → kraći odsječak ne mijenja titl ni bez pravila upadice
    assert [w["g"] for w in govornici.assign_words(ws, seg)] == ["G1", "G1", "G1"]
    assert [w["g"] for w in govornici.assign_words(ws, seg, min_dur=0.1)] == ["G1", "G2", "G1"]
    assert [w["g"] for w in govornici.assign_words(ws, seg, preklop="")] == ["G1", "G1", "G1"]


def test_gornja_granica_titla_i_uzroci():
    r = _potvrda_preko_recenice()
    seg = [{"od": 0.0, "do": 4.9, "govornik": "G1"}, {"od": 2.7, "do": 3.0, "govornik": "G2"},
           {"od": 5.3, "do": 7.1, "govornik": "G2"}]
    t = mjerenje_govornika.titl_po_govorniku(r, seg)
    assert t["u_preklopu_rijeci"] == 2 and t["odsjecaka_reference"] == 3
    # do 0.99.46: „yeah” dobije A (izglađen otok) → tuđa riječ zbog krivog govornika, u preklopu
    assert t["najvece"]["uzroci"] == {"kriv_govornik": 1, "kriv_u_preklopu": 1, "pravilo": 0, "krivih_rijeci": 1}
    # od 0.99.47 (stane): „yeah” je B, ali ga pravilo upadice drži u A-ovu titlu
    assert t["sa"]["uzroci"] == {"kriv_govornik": 0, "kriv_u_preklopu": 0, "pravilo": 1, "krivih_rijeci": 0}
    # savršene riječi: „yeah” je B, ali pravilo upadice ga drži u A-ovu titlu
    assert t["savrsene_rijeci"]["mijesanih"] == 1 and t["savrsene_rijeci"]["uzroci"]["pravilo"] == 1
    # bez pravila upadice sa savršenim riječima nema miješanja, ali titl se lomi na tri
    assert t["savrsene_bez_upadice"]["mijesanih"] == 0
    assert t["savrsene_bez_upadice"]["titlova"] == t["savrsene_rijeci"]["titlova"] + 1
    assert titlovi.UPADICA_RIJECI == 2                                   # vraćeno nakon mjerenja
    red = mjerenje_govornika.granica_titla(t)
    assert "savršene riječi" in red and "po pravilu" in red
    tab = mjerenje_govornika.tablica_granice([{"ime": "AMI_X", "rezultati": [{"broj": "auto", "titl": t}]}])
    assert "AMI_X" in tab and tab.count("\n") == 2
    assert mjerenje_govornika.tablica_granice([{"ime": "VP", "rezultati": [{"broj": "auto"}]}]) == ""

def _run(script, *args):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


def test_srt_projekta_po_govorniku(tmp_path):
    """Projekt s govornici.json (dvojica): titlovi.cues_for lomi titl na izmjeni govornika."""
    clips = tmp_path / "klipovi"
    clips.mkdir()
    shutil.copy(FIX / "klip1.mp4", clips / "klip1.mp4")
    proj = tmp_path / "projekt"
    _run("prepare.py", clips, "--out", proj)
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    dur = pj["duration"]
    toks = "Je li to istina? Je. Onda idemo dalje i pričamo o klimi A ja mislim da nije tako.".split()
    step = min(0.35, (dur - 0.5) / len(toks))
    words = [{"w": t, "s": round(0.2 + i * step, 3), "e": round(0.2 + i * step + step * 0.8, 3)}
             for i, t in enumerate(toks)]
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")
    g2 = {4, 12, 13, 14, 15, 16, 17, 18}   # „Je.” i „A ja mislim da nije tako.”
    segs, cur = [], None
    for i, w in enumerate(words):
        g = "G2" if i in g2 else "G1"
        if cur and cur["govornik"] == g:
            cur["do"] = w["e"]
        else:
            cur = {"od": w["s"], "do": w["e"], "govornik": g}
            segs.append(cur)
    (proj / "govornici.json").write_text(json.dumps({"govornici": [{"id": "G1", "ime": ""}, {"id": "G2", "ime": ""}],
                                                    "odsjecci": segs}), encoding="utf-8")
    _run("plan.py", proj, "--stil", "suncani")
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    for s in edit["odsjecci"]:
        s["zadrzi"] = True
    cues, _ = titlovi.cues_for(proj, edit)
    tekst = [" | ".join(c["retci"]) for c in cues]
    assert any(t.startswith("- Je li to istina?") and "- Je." in t for t in tekst), tekst
    assert not any("klimi A" in t for t in tekst), tekst
    assert any("- A ja mislim da nije tako." in t for t in tekst), tekst


def test_stane_u_kraci_odsjecak(monkeypatch):
    """M18.4b3c: riječ u preklopu → najkraći odsječak u koji stane cijela; viri van → duži; takav otok se ne izglađuje."""
    import govornici
    seg = [{"od": 0.0, "do": 4.9, "govornik": "G1"}, {"od": 2.7, "do": 3.0, "govornik": "G2"}]
    yeah = {"t": "yeah", "s": 2.72, "e": 2.98}
    assert govornici._govornik_preklopa(yeah, seg, "stane") == ("G2", True)
    viri = {"t": "friday", "s": 2.65, "e": 3.2}          # pokriva G2 znatno, ali viri van 0,2 s
    assert govornici._overlap_speaker(viri, seg, nacin="kraci") == "G2"
    assert govornici._govornik_preklopa(viri, seg, "stane") == ("G1", False)
    assert govornici._govornik_preklopa(viri, seg, "stane", tol=0.25) == ("G2", True)
    assert govornici._govornik_preklopa(yeah, seg, "") == ("G1", False)
    ws = [{"t": "a", "s": 2.0, "e": 2.6}, yeah, {"t": "b", "s": 3.4, "e": 3.8}]
    monkeypatch.delenv("SHOFE_GOVORNICI_PREKLOP", raising=False)
    assert [w["g"] for w in govornici.assign_words(ws, seg)] == ["G1", "G2", "G1"]               # zadano 0.99.47
    assert [w["g"] for w in govornici.assign_words(ws, seg, preklop="stane")] == ["G1", "G2", "G1"]
    assert [w["g"] for w in govornici.assign_words(ws, seg, preklop="")] == ["G1", "G1", "G1"]   # do 0.99.46
    for staro in ("najvece", "0", "staro"):
        monkeypatch.setenv("SHOFE_GOVORNICI_PREKLOP", staro)
        assert [w["g"] for w in govornici.assign_words(ws, seg)] == ["G1", "G1", "G1"]
    monkeypatch.setenv("SHOFE_GOVORNICI_PREKLOP", "nesto")       # nepoznato = zadano
    assert [w["g"] for w in govornici.assign_words(ws, seg)] == ["G1", "G2", "G1"]
    monkeypatch.setenv("SHOFE_GOVORNICI_PREKLOP", "stane")
    monkeypatch.setenv("SHOFE_GOVORNICI_PREKLOP_TOL", "0.25")
    assert [w["g"] for w in govornici.assign_words([viri], seg)] == ["G2"]
    # tri govornika: najkraći u koji riječ stane, a ne najkraći uopće
    seg3 = seg + [{"od": 2.9, "do": 3.05, "govornik": "G3"}]
    assert govornici._govornik_preklopa({"s": 2.75, "e": 2.95}, seg3, "stane") == ("G2", True)
    # bez preklopa ništa novo
    jedan = [{"od": 0.0, "do": 2.0, "govornik": "G1"}, {"od": 2.5, "do": 4.0, "govornik": "G2"}]
    for w in ({"s": 0.5, "e": 0.8}, {"s": 1.9, "e": 2.6}, {"s": 3.0, "e": 3.3}):
        assert govornici._govornik_preklopa(w, jedan, "stane") == govornici._govornik_preklopa(w, jedan, "")


def test_promjena_preklopa():
    assert mjerenje_govornika.promjena_preklopa([]) is None
    bez = mjerenje_govornika.promjena_preklopa([{"od": 0.0, "do": 5.0, "govornik": "G1"},
                                                {"od": 5.0, "do": 9.0, "govornik": "G2"}])
    assert bez["promijenjenih"] == 0 and bez["preklop_odsjecaka_s"] == 0.0 and bez["rijeci"] > 50
    sa = mjerenje_govornika.promjena_preklopa([{"od": 0.0, "do": 10.0, "govornik": "G1"},
                                               {"od": 4.0, "do": 5.0, "govornik": "G2"}])
    assert sa["preklop_odsjecaka_s"] == 1.0 and sa["udio_preklopa_odsjecaka"] == round(1 / 11, 4)
    assert 0 < sa["promijenjenih"] < sa["rijeci"]


def test_stane_u_mjerenju_i_tablici(tmp_path):
    r = _potvrda_preko_recenice()
    seg = [{"od": 0.0, "do": 4.9, "govornik": "G1"}, {"od": 2.7, "do": 3.0, "govornik": "G2"},
           {"od": 5.3, "do": 7.1, "govornik": "G2"}]
    t = mjerenje_govornika.titl_po_govorniku(r, seg)
    for k in ("stane", "stane_05", "stane_20", "savrseni_stane", "savrseni_stane_05", "savrseni_stane_20"):
        assert k in t, k
    # „yeah” sad dobije B (stane cijela u B-ov odsječak): nije više kriv govornik, nego pravilo upadice
    assert t["stane"]["uzroci"]["kriv_govornik"] == 0 and t["stane"]["uzroci"]["pravilo"] == 1
    assert mjerenje_govornika._bod(t, "najvece", "stane") == 0.0     # titl isti: upadicu drži pravilo
    pp = mjerenje_govornika.promjena_preklopa(seg)
    red = mjerenje_govornika.redak_stane(t, pp)
    assert "stane" in red and "preklop odsječaka" in red and "boda manje" in red
    zap = [{"ime": "AMI_X", "rezultati": [{"broj": "auto", "titl": t, "promjena_preklopa": pp}]},
           {"ime": "VP", "rezultati": [{"broj": "auto", "promjena_preklopa": pp}]},
           {"ime": "PRAZNO", "rezultati": [{"broj": "auto"}]}]
    tab = mjerenje_govornika.tablica_stane(zap)
    assert "AMI_X" in tab and "VP" in tab and "PRAZNO" not in tab and tab.count("\n") == 3
    assert mjerenje_govornika.tablica_stane([{"ime": "P", "rezultati": [{"broj": "auto"}]}]) == ""
    # podnaredba titl: iz spremljenih datoteka (artefakt posla ami), bez modela
    (tmp_path / "referenca.json").write_text(json.dumps({"rijeci": r}), encoding="utf-8")
    (tmp_path / "govornici_auto.json").write_text(json.dumps({"odsjecci": seg}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(Path(mjerenje_govornika.__file__)), "titl",
                        str(tmp_path / "referenca.json"), str(tmp_path / "govornici_auto.json")],
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    assert "gornja granica titla" in p.stdout and "riječ u preklopu → stane" in p.stdout


# ---------------------------------------------------------------- M18.4b3d potvrda slušatelja
def test_je_potvrda():
    for t in ("aha", "Aha.", "mhm", "Mm-hmm.", "Uh-huh", "hmm,", "Da.", "da,", "Je.", "Točno!", "Yeah.", "Okay,",
              "Right."):
        assert titlovi.je_potvrda(t), t
    # riječ koja može biti dio rečenice bez svoje interpunkcije, pitanje, niječno, prava riječ
    for t in ("da", "je", "tako", "yeah", "okej", "Da?", "Stvarno?", "Mhm?", "Ne.", "No.", "Nije.", "klima.", ""):
        assert not titlovi.je_potvrda(t), t


def test_potvrda_izostavljena_iz_titla(monkeypatch):
    monkeypatch.delenv("SHOFE_TITL_POTVRDE", raising=False)
    ws = razgovor()
    assert titlovi.potvrde_preko(ws) == {3}
    assert [w["t"] for w in titlovi.bez_potvrda(ws)][:5] == ["Mislim", "da", "je", "to", "bitno."]
    # „Je.” iza pitanja je odgovor, ostaje (s crticom)
    assert ["- Je li to istina?", "- Je."] in [c["retci"] for c in titlovi.make_cues(ws, 10.0)]
    # staro na zahtjev
    for v in ("zadrzi", "zadrži", "0", "staro"):
        monkeypatch.setenv("SHOFE_TITL_POTVRDE", v)
        assert ["Mislim da je aha to bitno."] in [c["retci"] for c in titlovi.make_cues(ws, 10.0)], v
    monkeypatch.delenv("SHOFE_TITL_POTVRDE")
    assert titlovi.group_words(ws, "zadrzi")[0][3]["t"] == "aha"
    # reel jednog čovjeka: „aha” je njegova riječ i ostaje
    solo = [dict(w, g="G1") for w in ws]
    assert ["Mislim da je aha to bitno."] in [c["retci"] for c in titlovi.make_cues(solo, 10.0)]
    bez_g = [{k: v for k, v in w.items() if k != "g"} for w in ws]
    assert titlovi.bez_potvrda(bez_g) == bez_g


def test_potvrda_samo_preko_nedovrsene_recenice():
    # krivo pripisan veznik „da” (bez interpunkcije) usred G1-ove rečenice ostaje u njegovu titlu
    ws = [W("Mislim", 0, 0.4, "G1"), W("da", 0.4, 0.6, "G2"), W("je", 0.6, 0.8, "G1"), W("to", 0.8, 1.0, "G1"),
          W("bitno.", 1.0, 1.5, "G1")]
    assert titlovi.potvrde_preko(ws) == set()
    assert [c["retci"] for c in titlovi.make_cues(ws, 3.0)] == [["Mislim da je to bitno."]]
    # „Da.” s točkom preko nedovršene rečenice = potvrda; „Da?” = pitanje, ostaje; „Ne.” ostaje
    for t, izost in (("Da.", True), ("Da?", False), ("Ne.", False), ("Mhm", True)):
        ws2 = [dict(w) for w in ws]
        ws2[1]["t"] = t
        assert (titlovi.potvrde_preko(ws2) == {1}) is izost, t
    # dvije potvrde zaredom („Da, da.”) izostave se obje; potvrda + prava riječ ne
    ws3 = ws[:1] + [W("Da,", 0.4, 0.5, "G2"), W("da.", 0.5, 0.6, "G2")] + ws[2:]
    assert titlovi.potvrde_preko(ws3) == {1, 2}
    ws4 = ws[:1] + [W("Da,", 0.4, 0.5, "G2"), W("klima.", 0.5, 0.6, "G2")] + ws[2:]
    assert titlovi.potvrde_preko(ws4) == set()
    # iza završene rečenice („bitno.” „Aha.” „Onda…”) to je odgovor, ne izostavlja se
    ws5 = ws + [W("Aha.", 1.6, 1.8, "G2"), W("Onda", 2.0, 2.2, "G1"), W("dalje.", 2.2, 2.5, "G1")]
    assert titlovi.potvrde_preko(ws5) == set()


def test_upisani_titl_bez_potvrde(monkeypatch):
    monkeypatch.delenv("SHOFE_TITL_POTVRDE", raising=False)
    st = {"max_rijeci": 6, "max_znakova": 60}
    ws = razgovor()[:6]
    kom = render.komadi_titla(ws, st, 3.0)
    assert [w["t"] for _, _, ch in kom for w in ch] == ["Mislim", "da", "je", "to", "bitno."]
    monkeypatch.setenv("SHOFE_TITL_POTVRDE", "zadrzi")
    assert "aha" in [w["t"] for _, _, ch in render.komadi_titla(ws, st, 3.0) for w in ch]


def test_mjerenje_potvrda(tmp_path):
    """Savršene riječi: B-ov „Yeah.” preko A-ove rečenice izostavljen → titl više ne miješa; izgubljenih 0. Krivo
    pripisana A-ova riječ „Right,” koju odsječci daju B-u: izostavljena i izgubljena."""
    a = [("I", 0.0, 0.3), ("think", 0.35, 0.7), ("we", 0.75, 0.9), ("should", 0.95, 1.2), ("move", 1.35, 1.7),
         ("it.", 1.75, 2.1), ("So", 3.0, 3.2), ("right,", 3.25, 3.5), ("friday", 3.55, 4.0), ("then.", 4.05, 4.5)]
    b = [("Yeah.", 1.22, 1.33)]
    r = sorted([{"t": t, "s": s, "e": e, "govornik": "A"} for t, s, e in a]
               + [{"t": t, "s": s, "e": e, "govornik": "B"} for t, s, e in b], key=lambda x: x["s"])
    seg = [{"od": 0.0, "do": 2.1, "govornik": "G1"}, {"od": 1.21, "do": 1.34, "govornik": "G2"},
           {"od": 3.0, "do": 4.5, "govornik": "G1"}, {"od": 3.24, "do": 3.51, "govornik": "G2"},
           {"od": 6.0, "do": 9.0, "govornik": "G2"}]
    t = mjerenje_govornika.titl_po_govorniku(r, seg)
    assert t["savrsene_zadrzi"]["mijesanih"] == 1 and t["savrsene_izostavi"]["mijesanih"] == 0
    assert t["savrsene_izostavi"]["izostavljenih"] == 1 and t["savrsene_izostavi"]["izgubljenih"] == 0
    assert t["savrsene_zadrzi"]["izostavljenih"] == 0
    assert t["sa_izostavi"]["izostavljenih"] == 2 and t["sa_izostavi"]["izgubljenih"] == 1   # „right,” izgubljen
    assert t["sa"] == t["sa_izostavi"]                                                     # zadano = izostavi
    red = mjerenje_govornika.redak_potvrda(t)
    assert "izostavljenih riječi 2" in red and "boda manje" in red
    tab = mjerenje_govornika.tablica_potvrda([{"ime": "AMI_X", "rezultati": [{"broj": "auto", "titl": t}]},
                                              {"ime": "VP", "rezultati": [{"broj": "auto"}]}])
    assert "AMI_X" in tab and "VP" not in tab and tab.count("\n") == 2
    assert mjerenje_govornika.tablica_potvrda([{"ime": "VP", "rezultati": [{"broj": "auto"}]}]) == ""
    (tmp_path / "referenca.json").write_text(json.dumps({"rijeci": r}), encoding="utf-8")
    (tmp_path / "govornici_auto.json").write_text(json.dumps({"odsjecci": seg}), encoding="utf-8")
    p = subprocess.run([sys.executable, str(Path(mjerenje_govornika.__file__)), "titl",
                        str(tmp_path / "referenca.json"), str(tmp_path / "govornici_auto.json")],
                       capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    assert "potvrda slušatelja: miješanih" in p.stdout


def test_izgladeni_otok_potvrde(monkeypatch):
    """Odsječak drugoga samo s „aha” usred tuđe rečenice (bez preklopa): assign_words ga izgladi onome tko govori
    (promašena granica), ali zapamti izvorni glas ('g0') — titl ga izostavi; veznik „da” bez točke ostaje."""
    import govornici
    monkeypatch.delenv("SHOFE_TITL_POTVRDE", raising=False)
    words = [{"w": "Mislim", "s": 0.0, "e": 0.4}, {"w": "da", "s": 0.4, "e": 0.6}, {"w": "je", "s": 0.6, "e": 0.8},
             {"w": "aha", "s": 0.9, "e": 1.1}, {"w": "to", "s": 1.2, "e": 1.4}, {"w": "bitno.", "s": 1.4, "e": 1.9}]
    seg = [{"od": 0.0, "do": 0.85, "govornik": "G1"}, {"od": 0.88, "do": 1.12, "govornik": "G2"},
           {"od": 1.15, "do": 1.95, "govornik": "G1"}, {"od": 3.0, "do": 6.0, "govornik": "G2"}]
    ws = govornici.assign_words(words, seg)
    assert [w["g"] for w in ws] == ["G1"] * 6 and ws[3]["g0"] == "G2"
    assert all("g0" not in w for k, w in enumerate(ws) if k != 3)
    # render.out_words nosi g0 do titla
    cuts = [{"a": 0.0, "b": 2.0, "o": 0.0}]
    out = render.out_words(ws, [(k, w["w"]) for k, w in enumerate(ws)], cuts, set())
    assert out[3].get("g0") == "G2"
    out += [{"t": "Da.", "s": 3.0, "e": 3.3, "g": "G2"}]
    assert [c["retci"] for c in titlovi.make_cues(out, 4.0)][0] == ["Mislim da je to bitno."]
    monkeypatch.setenv("SHOFE_TITL_POTVRDE", "zadrzi")
    assert [c["retci"] for c in titlovi.make_cues(out, 4.0)][0] == ["Mislim da je aha to bitno."]
    monkeypatch.delenv("SHOFE_TITL_POTVRDE")
    # izglađen veznik „da” (bez svoje interpunkcije) ostaje
    words[3]["w"] = "da"
    ws = govornici.assign_words(words, seg)
    out = render.out_words(ws, [(k, w["w"]) for k, w in enumerate(ws)], cuts, set()) + [
        {"t": "Da.", "s": 3.0, "e": 3.3, "g": "G2"}]
    assert [c["retci"] for c in titlovi.make_cues(out, 4.0)][0] == ["Mislim da je da to bitno."]
