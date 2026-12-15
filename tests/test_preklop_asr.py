"""M19.2c3a: govornik riječi u preklopu i pravilo upadice s pravim prepoznavanjem — usporedba načina iz spremljenih
datoteka posla `asr` (mjerenje_govornika.py) — bez modela."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import mjerenje_govornika as mg  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


# C govori „I think that is fine” u jednom toku, D kaže „yeah” preko njega (whisper ga napiše), pa D odgovara.
REF = [_r("I", 0.0, 0.2, "C"), _r("think", 0.25, 0.55, "C"), _r("that", 0.6, 0.9, "C"), _r("yeah", 0.85, 1.1, "D"),
       _r("is", 1.25, 1.45, "C"), _r("fine", 1.5, 1.8, "C"),
       _r("No", 4.0, 4.3, "D"), _r("I", 4.35, 4.5, "D"), _r("think", 4.55, 4.9, "D"), _r("so.", 4.95, 5.3, "D")]
ASR = [{"w": " " + r["t"], "s": r["s"], "e": r["e"]} for r in REF]
SEGS = [{"od": 0.0, "do": 1.9, "govornik": "G1"}, {"od": 0.8, "do": 1.2, "govornik": "G2"},
        {"od": 3.9, "do": 5.4, "govornik": "G2"}]


def test_nacini_preklopa_asr_i_tablica():
    np_ = mg.nacini_preklopa_asr(REF, ASR, SEGS)
    nn = np_["nacini"]
    assert list(nn) == [n for n, _, _ in mg.NACINI_PREKLOPA_ASR]
    assert nn["stane"]["asr"]["jedinica"] >= 2
    # stane: „yeah” stane u D-ov kratki odsječak → D, ali pravilo upadice ga vrati u C-ov titl
    assert nn["stane"]["asr"]["mijesanih"] == 1 and nn["stane"]["uzroci"]["po_uzroku"]["upadica"] == 1
    # najveće preklapanje: „yeah” dobije C-ova govornika → kriv govornik u preklopu
    assert nn["najvece"]["asr"]["mijesanih"] == 1
    assert nn["najvece"]["uzroci"]["po_uzroku"]["kriv_u_preklopu"] == 1
    # bez pravila upadice „yeah” je svoj titl (ili redak s crticom) → ništa miješano
    assert nn["bez_upadice"]["asr"]["mijesanih"] == 0
    assert nn["stane"]["referenca"]["jedinica"] >= 2
    import titlovi
    assert titlovi.UPADICA_RIJECI == 2 and titlovi.UPADICA_S == 1.0   # konstante vraćene
    tab = mg.tablica_nacina_preklopa([{"ime": "X", "nacini_preklopa": np_}])
    assert tab.splitlines()[0].startswith("| snimka | stane | najvece | kraci |")
    assert "| X |" in tab and "**ukupno**" in tab
    retci = mg.uzroci_nacina_preklopa([{"ime": "X", "nacini_preklopa": np_}])
    assert any(r.startswith("- X [najvece]: ") and "kriv u preklopu 1" in r for r in retci)
    assert any("kriv u preklopu:" in r and "D*: yeah" in r for r in retci)   # primjer za način ≠ zadanog


def test_bez_odsjecaka_ili_rijeci():
    assert mg.nacini_preklopa_asr(REF, ASR, []) is None
    assert mg.nacini_preklopa_asr(REF, [], SEGS) is None
    assert mg.tablica_nacina_preklopa([{"ime": "X"}]) == ""


def test_asr_preklop_iz_datoteka(tmp_path, capsys):
    rad = tmp_path / "rad" / "EN2002a"
    (rad / "asr").mkdir(parents=True)
    ami = tmp_path / "ami" / "EN2002a"
    ami.mkdir(parents=True)
    (ami / "referenca.json").write_text(json.dumps({"rijeci": REF}), encoding="utf-8")
    (rad / "asr" / "transcript.json").write_text(json.dumps({"words": ASR}), encoding="utf-8")
    (rad / "govornici_auto.json").write_text(json.dumps({"odsjecci": SEGS}), encoding="utf-8")
    (rad / "titl_asr.json").write_text(json.dumps({"minuta": 10}), encoding="utf-8")
    assert mg.main(["asr-preklop", str(rad), "--ami", str(tmp_path / "ami")]) == 0
    out = capsys.readouterr().out
    assert "M19.2c3a" in out and "| EN2002a |" in out
    z = json.loads((rad / "preklop_asr.json").read_text(encoding="utf-8"))
    assert z["nacini_preklopa"]["nacini"]["bez_upadice"]["asr"]["mijesanih"] == 0
    # bez datoteka: preskoči, ne padne
    prazno = tmp_path / "rad" / "ES2002a"
    prazno.mkdir()
    assert mg.main(["asr-preklop", str(prazno)]) == 0
    assert "preskačem" in capsys.readouterr().out


def test_mjeri_asr_zapise_nacine(tmp_path, monkeypatch):
    # posao `asr` (bez varijante) zapiše i načine preklopa; asr-tablica ih ispiše
    gdir = tmp_path / "EN2002a"
    gdir.mkdir()
    (gdir / "referenca.json").write_text(json.dumps({"rijeci": REF}), encoding="utf-8")
    rad = tmp_path / "rad"
    rad.mkdir()
    (rad / "govornici_auto.json").write_text(json.dumps({"odsjecci": SEGS}), encoding="utf-8")
    proj = rad / "asr"
    proj.mkdir()
    (proj / "transcript.json").write_text(json.dumps({"words": ASR}), encoding="utf-8")
    monkeypatch.setattr(mg, "asr_projekt", lambda g, r, m: proj)
    z = mg.mjeri_asr(gdir, rad, minuta=10)
    assert z["nacini_preklopa"]["nacini"]["najvece"]["asr"]["mijesanih"] == 1
    zap = json.loads((rad / "titl_asr.json").read_text(encoding="utf-8"))
    assert "nacini_preklopa" in zap


def test_workflow_posao_preklop():
    wf = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "name=govornici-asr" in wf and "asr-preklop" in wf and "run-id:" in wf
    assert "actions: read" in wf


def test_dijagnoza_preklopa():
    # najveće preklapanje: „yeah” (pravi D) dobije G1 = C, a D-ov odsječak ga cijelog pokriva → pravilo je krivo
    np_ = mg.nacini_preklopa_asr(REF, ASR, SEGS, nacini=[n for n in mg.NACINI_PREKLOPA_ASR if n[0] == "najvece"])
    d = np_["dijagnoza"]
    assert d["krivih_u_preklopu"] == 1 and d["s_pravim_odsjeckom"] == 1 and d["stane_u_pravi"] == 1
    assert d["pravi_dulji"] == 0 and d["bez_pravog_odsjecka"] == 0
    assert "„yeah” pravi D, dobio G1=C" in d["primjeri"][0] and "yeah*" in d["primjeri"][0]
    # bez D-ova kratkog odsječka segmentacija ga nije čula → nijedno pravilo ne pomaže
    segs = [SEGS[0], SEGS[2]]
    d = mg.nacini_preklopa_asr(REF, ASR, segs)["dijagnoza"]
    assert d["krivih_u_preklopu"] == 1 and d["bez_pravog_odsjecka"] == 1
    retci = mg.uzroci_nacina_preklopa([{"ime": "X", "nacini_preklopa": mg.nacini_preklopa_asr(REF, ASR, segs)}])
    assert retci[0].startswith("- X: riječi prepoznavanja bez para 0 (skraćenica 0)")
    assert retci[1].startswith("- X: krivih riječi u preklopu (zadano) 1:") and "bez njega 1" in retci[1]


def test_dubina_i_prijelaz():
    import govornici
    # prijelaz: A govori do 6,1 s, D od 3,6 s (segmentacija razmazala granicu) — „Look” u 5,1 s je dublje u D-ovu
    a, d = {"od": 0.0, "do": 6.1, "govornik": "G1"}, {"od": 3.6, "do": 11.0, "govornik": "G2"}
    look = {"t": "Look", "s": 5.1, "e": 5.5}
    yeah = {"t": "Yeah,", "s": 3.7, "e": 4.2}
    assert govornici._govornik_preklopa(look, [a, d], "stane")[0] == "G1"    # kraći odsječak
    assert govornici._govornik_preklopa(look, [a, d], "dubina")[0] == "G2"
    assert govornici._govornik_preklopa(look, [a, d], "prijelaz")[0] == "G2"
    assert govornici._govornik_preklopa(yeah, [a, d], "prijelaz")[0] == "G1"
    # gnijezdo: B-ov kratki odsječak cijeli u A-ovu → prijelaz = stane (kratka upadica ostaje B-u), dubina = A
    b = {"od": 2.0, "do": 2.5, "govornik": "G2"}
    aha = {"t": "aha", "s": 2.1, "e": 2.4}
    assert govornici._govornik_preklopa(aha, [a, b], "prijelaz") == ("G2", True)
    assert govornici._govornik_preklopa(aha, [a, b], "dubina")[0] == "G1"
    assert govornici._nacin_preklopa("prijelaz") == "prijelaz" and govornici._nacin_preklopa("dubina") == "dubina"


def test_primjeri_bez_para():
    # referenca bez klitike („n't” bez vremena je otpala) → „don't” prepoznavanja nema para
    ref = [_r("I", 0.0, 0.2, "A"), _r("do", 0.25, 0.4, "A"), _r("know", 0.45, 0.8, "A")]
    asr = [{"w": " I", "s": 0.0, "e": 0.2}, {"w": " don't", "s": 0.25, "e": 0.45}, {"w": " know", "s": 0.45, "e": 0.8}]
    pr = mg.primjeri_bez_para(ref, asr)
    assert len(pr) == 1 and pr[0].startswith("„don't” 0.25–0.45 → referenca: ")
    assert "do[0.25–0.40 A]" in pr[0] and "know[0.45–0.80 A]" in pr[0]
    # s klitikom uz „do” para ima → nema primjera
    ref.insert(2, _r("n't", 0.4, 0.42, "A"))
    assert mg.primjeri_bez_para(ref, asr) == []
