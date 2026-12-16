"""M19.2c2: poravnanje prepoznavanja s AMI referencom uz skraćenice (mjerenje_govornika.py) — bez modela."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import mjerenje_govornika as mg  # noqa: E402


def _r(t, s, e, g):
    return {"t": t, "s": s, "e": e, "govornik": g}


def _a(t, s, e):
    return {"w": " " + t, "s": s, "e": e}


def test_skracenica_dvije_rijeci_reference():
    # AMI: „that” + „'s” (B), whisper: „that's” → par s obje, obje „napisane”
    ref = [_r("I", 0.0, 0.2, "A"), _r("think", 0.2, 0.5, "A"), _r("that", 0.6, 0.8, "B"), _r("'s", 0.8, 0.9, "B"),
           _r("fine.", 0.9, 1.3, "B")]
    asr = [_a("I", 0.0, 0.2), _a("think", 0.2, 0.5), _a("That's", 0.6, 0.9), _a("fine.", 0.9, 1.3)]
    ws, pog, rs = mg.poravnaj_asr(asr, ref)
    w = ws[2]
    assert w["_par"] == 2 and w["_parovi"] == [2, 3] and w["_spoj"] == "skracenica" and w["_ref"] == "B"
    assert pog == {0, 1, 2, 3, 4}
    # staro (M19.2a–c1): bez para, govornik nagađan po preklapanju
    ws0, pog0, _ = mg.poravnaj_asr(asr, ref, skracenice=False)
    assert ws0[2]["_par"] is None and "_spoj" not in ws0[2] and pog0 == {0, 1, 4}


def test_skracenica_samo_isti_govornik_i_susjedne():
    # „do” je A-ov, „n't” B-ov → nije skraćenica istog govornika; „we” … „'ve” s razmakom 1 s → nisu susjedne
    ref = [_r("do", 0.0, 0.3, "A"), _r("n't", 0.3, 0.4, "B"), _r("we", 2.0, 2.2, "A"), _r("'ve", 3.2, 3.4, "A")]
    asr = [_a("don't", 0.0, 0.4), _a("we've", 2.0, 3.4)]
    ws, pog, _ = mg.poravnaj_asr(asr, ref)
    assert all(w["_par"] is None for w in ws) and not pog


def test_skracenica_preskoci_tudju_rijec_izmedu():
    # sljedeća riječ ISTOG govornika: B-ov „yeah” između A-ova „I” i „'m” ne smeta
    ref = [_r("I", 0.0, 0.15, "A"), _r("yeah", 0.1, 0.3, "B"), _r("'m", 0.2, 0.35, "A"), _r("here", 0.4, 0.7, "A")]
    asr = [_a("I'm", 0.0, 0.35), _a("here", 0.4, 0.7)]
    ws, pog, _ = mg.poravnaj_asr(asr, ref)
    assert ws[0]["_parovi"] == [0, 2] and ws[0]["_ref"] == "A" and pog == {0, 2, 3}


def test_isti_tekst_ima_prednost_pred_skracenicom():
    # „that” i „'s” su par riječi prepoznavanja „that” (isti tekst) — skraćenica ne smije uzeti već uzetu riječ
    ref = [_r("that", 0.0, 0.2, "A"), _r("'s", 0.2, 0.3, "A")]
    asr = [_a("that's", 0.0, 0.3), _a("that", 0.05, 0.2)]
    ws, pog, _ = mg.poravnaj_asr(asr, ref)
    assert ws[1]["_par"] == 0 and ws[0]["_par"] is None and pog == {0}


def test_rastavljena_rijec_prepoznavanja():
    # AMI „everyone”, whisper „every” + „one” → obje riječi nose isti par
    ref = [_r("Hi", 0.0, 0.3, "A"), _r("everyone", 0.3, 0.9, "A"), _r("hey", 1.5, 1.8, "B")]
    asr = [_a("Hi", 0.0, 0.3), _a("every", 0.3, 0.6), _a("one", 0.6, 0.9), _a("hey", 1.5, 1.8)]
    ws, pog, _ = mg.poravnaj_asr(asr, ref)
    assert ws[1]["_par"] == ws[2]["_par"] == 1 and ws[1]["_spoj"] == ws[2]["_spoj"] == "rastavljeno"
    assert pog == {0, 1, 2}
    sp = mg.spojeva_asr(ws)
    assert sp["rastavljeno"] == 1 and sp["skracenica"] == 0 and sp["bez_para"] == 0


def test_titl_asr_skracenica_nije_vise_bez_para():
    # B-ovo „that's” između A-ovih rečenica: staro → riječ bez para u preklopu nagađana; novo → pravi par i preklop
    ref = [_r("So", 0.0, 0.3, "A"), _r("we", 0.3, 0.5, "A"), _r("go", 0.5, 0.9, "A"),
           _r("that", 0.7, 0.85, "B"), _r("'s", 0.85, 0.95, "B"), _r("right.", 0.95, 1.4, "B"),
           _r("Okay", 3.0, 3.3, "A"), _r("then.", 3.3, 3.7, "A")]
    asr = [_a("So", 0.0, 0.3), _a("we", 0.3, 0.5), _a("go", 0.5, 0.9), _a("that's", 0.7, 0.95),
           _a("right.", 0.95, 1.4), _a("Okay", 3.0, 3.3), _a("then.", 3.3, 3.7)]
    segs = [{"od": 0.0, "do": 0.9, "govornik": "G1"}, {"od": 0.7, "do": 1.4, "govornik": "G2"},
            {"od": 3.0, "do": 3.7, "govornik": "G1"}]
    novo = mg.titl_asr(ref, asr, segs)
    staro = mg.titl_asr(ref, asr, segs, skracenice=False)
    assert novo["pogodjenih"] == 8 and staro["pogodjenih"] == 6
    assert novo["spojevi"]["skracenica"] == 1 and novo["spojevi"]["bez_para"] == 0
    assert staro["spojevi"]["bez_para"] == 1 and staro["spojevi"]["najcesce_bez_para"] == [["thats", 1]]
    assert novo["asr_u_preklopu"] >= 1   # „that's” je u preklopu s A-ovim „go”
    assert novo["skracenice"] is True and staro["skracenice"] is False
    g_novo = mg.gubitak_asr(ref, asr)
    g_staro = mg.gubitak_asr(ref, asr, skracenice=False)
    assert g_novo["napisana"] == g_staro["napisana"] + 2


def test_sazetak_tablica_i_redak(tmp_path):
    ref = [_r("I", 0.0, 0.2, "A"), _r("'m", 0.2, 0.3, "A"), _r("here.", 0.3, 0.7, "A"),
           _r("We", 2.0, 2.2, "B"), _r("'ve", 2.2, 2.3, "B"), _r("seen", 2.3, 2.6, "B"), _r("it.", 2.6, 3.0, "B")]
    asr = [_a("I'm", 0.0, 0.3), _a("here.", 0.3, 0.7), _a("We've", 2.0, 2.3), _a("seen", 2.3, 2.6),
           _a("it.", 2.6, 3.0)]
    segs = [{"od": 0.0, "do": 0.7, "govornik": "G1"}, {"od": 2.0, "do": 3.0, "govornik": "G2"}]
    t = mg.titl_asr(ref, asr, segs)
    gub = mg.gubitak_asr(ref, asr)
    staro = mg.sazetak_poravnanja(mg.titl_asr(ref, asr, segs, skracenice=False),
                                  mg.gubitak_asr(ref, asr, skracenice=False))
    z = {"ime": "EN2002a", "titl": t, "gubitak": gub, "bez_skracenica": staro}
    r = mg.redak_poravnanja(z)
    assert "napisano 43 % → 100 %" in r and "skraćenica 2" in r and "bez para 2 → 0" in r
    tab = mg.tablica_poravnanja([z])
    assert "| EN2002a | 2 · 0 | 2 → 0 |" in tab
    assert mg.tablica_poravnanja([{"ime": "x", "titl": t}]) == ""   # stari zapis bez `bez_skracenica`
    assert mg.najcesce_bez_para([{"ime": "x", "titl": staro and mg.titl_asr(ref, asr, segs, skracenice=False)}]) \
        == ["- x: „im” 1, „weve” 1"]
    # asr-tablica ispiše novu tablicu iz RAD/titl_asr.json
    rad = tmp_path / "EN2002a"
    rad.mkdir()
    (rad / "titl_asr.json").write_text(json.dumps(z, ensure_ascii=False), encoding="utf-8")
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert mg.main(["asr-tablica", str(rad)]) == 0
    izlaz = buf.getvalue()
    assert "Poravnanje sa skraćenicama (M19.2c2)" in izlaz and "| EN2002a | 2 · 0 |" in izlaz


def test_mjeri_asr_zapise_staro_poravnanje(tmp_path, monkeypatch):
    # postojeći transcript.json → mjeri_asr ne pokreće modele, zapis nosi i `bez_skracenica`
    govor = tmp_path / "ami" / "EN2002a"
    govor.mkdir(parents=True)
    ref = [_r("I", 0.0, 0.2, "A"), _r("'m", 0.2, 0.3, "A"), _r("here.", 0.3, 0.7, "A")]
    (govor / "referenca.json").write_text(json.dumps({"rijeci": ref}), encoding="utf-8")
    rad = tmp_path / "rad"
    (rad / "asr").mkdir(parents=True)
    (rad / "govornici_auto.json").write_text(json.dumps({"odsjecci": [{"od": 0, "do": 0.7, "govornik": "G1"}]}),
                                             encoding="utf-8")
    (rad / "asr" / "source.mp4").write_bytes(b"")
    (rad / "asr" / "transcript.json").write_text(json.dumps({"words": [_a("I'm", 0.0, 0.3), _a("here.", 0.3, 0.7)]}),
                                                 encoding="utf-8")
    z = mg.mjeri_asr(govor, rad, minuta=10)
    assert z["bez_skracenica"]["napisano"] < z["titl"]["udio_pogodjenih"] == 1.0
    zap = json.loads((rad / "titl_asr.json").read_text(encoding="utf-8"))
    assert zap["bez_skracenica"]["spojevi"]["bez_para"] == 1 and zap["titl"]["spojevi"]["skracenica"] == 1


def test_ami_klitika_bez_vremena_prilijepljena():
    # AMI: „that” + „'s” bez vremena, „do” + „n't” bez trajanja, „we” + „'ve” s pravim vremenom (ostaje zasebno)
    import make_ami_razgovor as A

    def w(t, a=None, b=None):
        vr = f' starttime="{a}" endtime="{b}"' if a is not None else ""
        return f'<w nite:id="x"{vr}>{t}</w>'
    xml = ("<r>" + w("that", 0.0, 0.3) + w("'s") + w("fine", 0.3, 0.6) + w("I", 1.0, 1.1) + w("do", 1.1, 1.3)
           + w("n't", 1.3, 1.3) + w("know", 1.3, 1.6) + w("we", 2.0, 2.2) + w("'ve", 2.2, 2.3) + w("gone", 2.3, 2.6)
           + w("um") + "</r>")
    r = A.rijeci_govornika(xml)
    assert ("that", "'s") == (r[0][2], r[1][2]) and r[1][3] and r[1][0] is None
    assert "um" not in [x[2] for x in r]   # riječ bez vremena koja nije klitika i dalje otpada
    ref = A.rijeci_reference({"A": r})
    assert [x["t"] for x in ref] == ["that's", "fine", "I", "don't", "know", "we", "'ve", "gone"]
    assert A.recenice_govornika(r, "A")[0]["rijeci"] == 9   # bez „'s” bez vremena (kao prije)
    asr = [_a("That's", 0.0, 0.3), _a("fine.", 0.3, 0.6), _a("I", 1.0, 1.1), _a("don't", 1.1, 1.3),
           _a("know.", 1.3, 1.6), _a("We've", 2.0, 2.3), _a("gone.", 2.3, 2.6)]
    ws, pog, _ = mg.poravnaj_asr(asr, ref)
    assert all(w["_par"] is not None for w in ws) and len(pog) == 8
    assert [w.get("_spoj") for w in ws].count("skracenica") == 1


def test_ami_html_entitet_apostrofa():
    # M19.2c2b: AMI piše apostrof kao HTML entitet („don&#39;t”) — bez dekodiranja „dont” prepoznavanja nema para
    import make_ami_razgovor as A
    xml = ('<r><w nite:id="a" starttime="0.0" endtime="0.2">I</w>'
           '<w nite:id="b" starttime="0.2" endtime="0.4">don&#39;t</w>'
           '<w nite:id="c" starttime="0.4" endtime="0.7">know</w><w nite:id="d" starttime="1.0" endtime="1.2">do</w>'
           '<w nite:id="e">n&#39;t</w></r>')
    r = A.rijeci_govornika(xml)
    assert [x[2] for x in r] == ["I", "don't", "know", "do", "n't"] and r[4][3]   # i klitika kao entitet
    ref = A.rijeci_reference({"A": r})
    assert [x["t"] for x in ref] == ["I", "don't", "know", "don't"]
    # stara referenca.json s entitetom: poravnanje ga dekodira
    stara = [{"t": "I", "s": 0.0, "e": 0.2, "govornik": "A"}, {"t": "don&#39;t", "s": 0.2, "e": 0.4, "govornik": "A"}]
    ws, pog, _ = mg.poravnaj_asr([_a("I", 0.0, 0.2), _a("don't", 0.2, 0.4)], stara)
    assert all(w["_isti"] for w in ws) and len(pog) == 2
