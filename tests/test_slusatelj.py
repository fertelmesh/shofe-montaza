"""M17.3b: drugi slušatelj — Parakeet na zvuku reela uz whisper; gdje ne čuju isto, oznaka u transcript.txt."""
import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import slusatelj  # noqa: E402


def _w(tekst, od=0.0, korak=0.4):
    return [{"w": t, "s": round(od + k * korak, 2), "e": round(od + k * korak + 0.3, 2), "p": 0.95}
            for k, t in enumerate(tekst.split())]


def test_zamjena_i_spojeno():
    w = _w("bolje rešenje da se vidi koliko je za interesiranih.")
    d = _w("Bolje rješenje da se vidi koliko je zainteresiranih")
    n = slusatelj.neslaganja(w, d)
    assert [(x["w"], x["d"]) for x in n] == [("rešenje", "rješenje"), ("za interesiranih", "zainteresiranih")]
    assert n[0]["i"] == [1] and n[1]["i"] == [7, 8]


def test_umetnuto_i_ispusteno_uz_susjednu_rijec():
    n = slusatelj.neslaganja(_w("mislim da dobro"), _w("mislim da je dobro"))
    assert [(x["w"], x["d"], x["i"]) for x in n] == [("da", "da je", [1])]
    n = slusatelj.neslaganja(_w("i to je dobro"), _w("to je dobro"))     # na početku: uz sljedeću riječ
    assert [(x["w"], x["d"]) for x in n] == [("i to", "to")]


def test_bez_poluglasa_brojeva_i_dugih_blokova():
    assert slusatelj.neslaganja(_w("to je eee dobro"), _w("to je dobro")) == []
    assert slusatelj.neslaganja(_w("ima 13 ljudi"), _w("ima trinaest ljudi")) == []      # isto izgovoreno
    assert slusatelj.neslaganja(_w("ima 13 ljudi"), _w("ima 30 ljudi"))[0]["d"] == "30"  # oba znamenke
    dugo = _w("a b c d e f g h ovo ostaje")
    assert slusatelj.neslaganja(dugo, _w("ovo ostaje")) == []                          # 8 riječi Parakeet nije čuo
    assert slusatelj.neslaganja(_w("to"), []) == [] and slusatelj.neslaganja([], _w("to")) == []


def test_kratica_kako_zvuci_nije_oznaka():
    """M17.3c: Parakeet kraticu piše slovo po slovo kako se izgovara — to nije neslaganje (na Saboru nijedna takva
    oznaka nije bila whisperova pogreška)."""
    for w, d in (("HDZ", "hadeze"), ("SDP-a", "esdepea"), ("SDP-a HNS-a", "esdepea haenesa"), ("PDV", "pedeve"),
                 ("Republike Hrvatske", "erha"), ("Republici Hrvatskoj", "erha"), ("HNB", "haenbe")):
        assert slusatelj.kratica_zvukom(w, d), (w, d)
    for w, d in (("HDZ", "hadeza"), ("rešenje", "rješenje"), ("Hrvatska naroda", "haenbe"), ("vlada", "erha")):
        assert not slusatelj.kratica_zvukom(w, d), (w, d)
    assert slusatelj.neslaganja(_w("glasovi HDZ-a i SDP-a"), _w("glasovi hadezea i esdepea")) == []
    assert slusatelj.neslaganja(_w("u Republici Hrvatskoj danas"), _w("u erha danas")) == []
    # prava razlika uz kraticu ostaje
    n = slusatelj.neslaganja(_w("glasovi HDZ-a i SDP-a"), _w("glasovi hadeza i esdepea"))
    assert [(x["w"], x["d"]) for x in n] == [("HDZ-a", "hadeza")]


def test_po_odsjeccima_i_oznaka():
    w = _w("bolje rešenje. Ja smo vidjeli")
    # dvije susjedne razlike („rešenje. Ja”) su jedan blok — ide odsječku svoje prve riječi
    assert len(slusatelj.po_odsjeccima(slusatelj.neslaganja(w, _w("bolje rješenje. Ali smo vidjeli")),
                                       [[0, 1], [2, 3, 4]])[0]) == 1
    w = _w("bolje rešenje. Kad ja smo vidjeli")
    n = slusatelj.neslaganja(w, _w("bolje rješenje. Kad ali smo vidjeli"))
    po = slusatelj.po_odsjeccima(n, [[0, 1], [2, 3, 4, 5]])
    assert sorted(po) == [0, 1]
    assert slusatelj.oznaka(po[0]) == "   [Parakeet: „rešenje” → „rješenje”]"
    assert slusatelj.oznaka(po[1]) == "   [Parakeet: „ja” → „ali”]"
    assert slusatelj.oznaka(None) == "" and slusatelj.oznaka([]) == ""
    assert slusatelj.iz_transkripta({"words": w}) is None
    assert slusatelj.iz_transkripta({"drugi": {"words": w}}) == w


def test_treba():
    t = slusatelj.treba
    assert t("whisper", 60, "hr", True, okolina="") == (True, "model")
    assert t("whisper", 60, "hr", False, okolina="") == (False, "nema-modela")
    assert t("whisper", 60, "hr", False, okolina="1") == (True, "ukljuceno")
    assert t("whisper", 60, "hr", True, okolina="0") == (False, "iskljuceno")
    assert t("parakeet", 60, "hr", True, okolina="")[0] is False
    assert t("whisper", 600, "hr", True, okolina="") == (False, "duga")
    assert t("whisper", 60, "en", True, okolina="") == (False, "jezik")
    assert t("whisper", 60, "auto", True, okolina="")[0] is True
    assert t("whisper", 60, "hr", True, onnx_asr=False, okolina="") == (False, "onnx-asr")


def _a(**k):
    return types.SimpleNamespace(**{"motor": "whisper", "jezik": "hr", "pk_kvant": "fp32", "pk_dio": 30.0,
                                    "pk_rub": 0.15, "pk_rez": "tisina", **k})


def test_drugi_slusatelj_u_transcribe(monkeypatch):
    import parakeet
    import transcribe
    monkeypatch.setattr(parakeet, "model_na_disku", lambda d=None, kvant="int8": True)
    monkeypatch.setattr(parakeet, "ensure_model", lambda kvant="int8", ispis=print: Path("model"))
    monkeypatch.setattr(transcribe, "ima_onnx_asr", lambda kvant: True)
    monkeypatch.setattr(transcribe, "govor_vad", lambda audio, najdulje_s=None: [(0.0, 1.0)])
    pozvano = {}

    def prepoznaj(audio, govor, niti, rec=None, najvise=None, kvant=None, rub=None, rez=None):
        pozvano.update(govor=govor, rec=rec, najvise=najvise)
        return [{"w": "Bolje", "s": 0.0, "e": 0.3, "p": 0.9, "t": 7}], {}

    ispis = []
    d = transcribe.drugi_slusatelj(_a(), np.zeros(16000, np.float32), 1.0, 2, ispis=lambda *x, **k: ispis.append(x),
                                   okolina="", ucitaj=lambda m, n, k: "rec", prepoznaj=prepoznaj)
    assert d["motor"] == "parakeet" and d["kvant"] == "fp32" and d["words"] == [{"w": "Bolje", "s": 0.0, "e": 0.3,
                                                                                  "p": 0.9}]
    assert pozvano == {"govor": [(0.0, 1.0)], "rec": "rec", "najvise": 30.0}
    assert "Drugi slušatelj" in ispis[0][0]
    # isključeno, duga snimka, Parakeet kao glavni motor → ništa
    assert transcribe.drugi_slusatelj(_a(), np.zeros(10), 1.0, 2, okolina="0", prepoznaj=prepoznaj) is None
    assert transcribe.drugi_slusatelj(_a(), np.zeros(10), 400.0, 2, okolina="", prepoznaj=prepoznaj) is None
    assert transcribe.drugi_slusatelj(_a(motor="parakeet"), np.zeros(10), 1.0, 2, okolina="",
                                      prepoznaj=prepoznaj) is None

    def kvar(*x, **k):
        raise RuntimeError("onnx pukao")
    ispis.clear()
    assert transcribe.drugi_slusatelj(_a(), np.zeros(10), 1.0, 2, ispis=lambda *x, **k: ispis.append(x), okolina="",
                                      ucitaj=lambda m, n, k: "rec", prepoznaj=kvar) is None
    assert "nije uspio" in ispis[0][0]


def test_model_na_disku(tmp_path):
    import parakeet
    assert not parakeet.model_na_disku(tmp_path, "fp32")
    m = parakeet.mapa_modela(tmp_path, "fp32")
    m.mkdir(parents=True)
    for f in parakeet.DATOTEKE_FP32:
        (m / f).write_bytes(b"x")
    assert parakeet.model_na_disku(tmp_path, "fp32") and not parakeet.model_na_disku(tmp_path, "int8")


def test_plan_upise_oznake(tmp_path):
    proj = tmp_path / "projekt"
    proj.mkdir()
    w = _w("Bolje rešenje da se vidi.") + _w("Ja smo vidjeli kvote.", od=4.0)
    d = _w("Bolje rješenje da se vidi.") + _w("Ali smo vidjeli kvote.", od=4.0)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": w, "drugi": {
        "motor": "parakeet", "words": d}}, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-poluglasova"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    txt = (proj / "transcript.txt").read_text(encoding="utf-8").splitlines()
    assert txt[0].endswith("[Parakeet: „rešenje” → „rješenje”]"), txt
    assert txt[1].endswith("[Parakeet: „Ja” → „Ali”]"), txt
    assert "Drugi slušatelj (Parakeet): 2 mjesta" in r.stdout
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert edit["odsjecci"][0]["tekst"].startswith("Bolje rešenje")     # tekst titla ostaje whisperov
    # bez "drugi" kao prije
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": w}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-poluglasova", "--prepisi"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "Parakeet" not in (proj / "transcript.txt").read_text(encoding="utf-8")
    assert "Drugi slušatelj" not in r.stdout


# --- M20.3a: rupe u whisperu koje je čuo drugi slušatelj ----------------------------------------------------------

def test_rupe_drugog_samo_stanke_s_dvije_rijeci():
    w = _w("Nakon nesreće Gibson je privezan u") + _w("no ubrzo je umro.", od=7.0)          # stanka 2,3–7,0 s
    d = (_w("Nakon nesreće Gibson je privezan u bolnicu.") + _w("Nakon nesreće je", od=4.6)
         + _w("no ubrzo je umro.", od=7.0))
    rupe = slusatelj.rupe_drugog(w, d)
    assert len(rupe) == 1
    a, b, idx = rupe[0]
    assert (a, b) == (2.3, 7.0)
    # „bolnicu.” (2,8 s) i „Nakon nesreće je”; rubna „u” whisper je već zapisao
    assert [d[j]["w"] for j in idx] == ["bolnicu.", "Nakon", "nesreće", "je"]
    # jedna riječ u stanci (često rub ili šum) — ništa; kraća stanka — ništa; poluglas se ne broji
    assert slusatelj.rupe_drugog(w, _w("bolnicu.", od=3.0)) == []
    assert slusatelj.rupe_drugog(w, _w("eee bolnicu.", od=3.0)) == []
    assert slusatelj.rupe_drugog(_w("a b c") + _w("d e", od=1.8), _w("x y", od=1.05, korak=0.1)) == []
    assert slusatelj.rupe_drugog(w, None) == [] and slusatelj.rupe_drugog(w, []) == []


def test_rupe_drugog_rubna_rijec_koju_whisper_ima():
    """Parakeet istu rubnu riječ stavi malo pomaknutu u stanku („sobi.” | „sobi”) — nije nova riječ."""
    w = _w("ne nalaze se u sobi.") + _w("Gotovo sve", od=5.0)
    assert slusatelj.rupe_drugog(w, _w("sobi Gotovo", od=1.9, korak=2.6)) == []
    # na početku i kraju snimke isto (stanka bez riječi s jedne strane)
    assert slusatelj.rupe_drugog(_w("kraj priče", od=3.0), _w("Na početku", od=0.5)) != []


def test_popuni_rupe_izvor_vremena_i_zapis():
    w = _w("Broj prisutnih bio je") + _w("bio je toliki.", od=5.0)
    d = _w("Broj prisutnih bio je") + [{"w": "Broj", "s": 3.4, "e": 3.8}, {"w": "prisutnih", "s": 3.8, "e": 5.1}]
    nove, z = slusatelj.popuni_rupe(w, d)
    assert [x["w"] for x in nove] == "Broj prisutnih bio je Broj prisutnih bio je toliki.".split()
    dodane = [x for x in nove if x.get("izvor") == "parakeet"]
    assert [x["w"] for x in dodane] == ["Broj", "prisutnih"]
    assert dodane[1]["e"] == 5.0                    # ne prelazi u whisperovu sljedeću riječ
    assert all(x["s"] <= y["s"] for x, y in zip(nove, nove[1:]))
    assert z == {"rupa": 1, "rijeci": 2, "p_barem": slusatelj.RUPA_P, "popis": [{"od": 1.5, "do": 5.0, "tekst": "Broj prisutnih"}]}
    assert slusatelj.popuni_rupe(w, [])[0] == w


def test_oznaka_samo_drugi():
    ws = [{"w": "bio"}, {"w": "Broj", "izvor": "parakeet"}, {"w": "prisutnih,", "izvor": "parakeet"}, {"w": "je"},
          {"w": "toliki", "izvor": "parakeet"}]
    assert slusatelj.oznaka_samo_drugi(ws) == "   [čuo samo Parakeet: „Broj prisutnih”, „toliki”]"
    assert slusatelj.oznaka_samo_drugi([{"w": "bio"}]) == ""


def test_rupe_drugog_slusatelja_u_transcribe():
    import transcribe
    w = _w("Koze su prvi puta") + _w("pripitomljene prije", od=6.0)
    drugi = {"motor": "parakeet", "words": _w("Koze su prvi put", od=3.0, korak=0.5)}
    obrada, ispis = {}, []
    nove = transcribe.rupe_drugog_slusatelja(w, drugi, obrada, ispis=lambda *x, **k: ispis.append(x[0]),
                                             okolina="")
    assert sum(x.get("izvor") == "parakeet" for x in nove) == 4
    assert obrada["drugi_rupe"]["rupa"] == 1 and obrada["drugi_rupe"]["rijeci"] == 4
    assert "+4 riječi iz stanki whispera" in ispis[0] and "Koze su prvi put" in ispis[0]
    obrada = {}
    assert transcribe.rupe_drugog_slusatelja(w, drugi, obrada, okolina="0") == w and obrada == {}
    assert transcribe.rupe_drugog_slusatelja(w, {"words": []}, obrada, okolina="") == w and obrada == {}


def test_plan_ponovni_pocetak_koji_je_cuo_samo_parakeet(tmp_path):
    """Reel iz auta (M20.3, run 49895371213, reel1): whisper je zapisao pokušaj, a ponovni početak preskočio;
    bez riječi se taj zvuk reže kao stanka i pokušaj ostaje. S riječima drugog slušatelja plan.py ga izbaci."""
    import transcribe
    proj = tmp_path / "projekt"
    proj.mkdir()
    w = _w("Nakon nesreće Gibson je privezan u") + _w("no ubrzo je umro.", od=7.3)
    d = _w("Nok nesreće gipca je prevezan u bolnice.") + _w("Nakon nesreća je gipsone je prevezano u bolnicu",
                                                             od=3.7, korak=0.42)
    d += _w("Opa je u.", od=7.3)
    obrada = {}
    nove = transcribe.rupe_drugog_slusatelja(w, {"words": d}, obrada, ispis=lambda *x, **k: None, okolina="")
    for words, izbacen in ((w, False), (nove, True)):
        (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": words, "drugi": {
            "motor": "parakeet", "words": d}}, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-poluglasova", "--prepisi"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stdout + r.stderr
        edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
        assert (not edit["odsjecci"][0]["zadrzi"]) is izbacen, edit["odsjecci"]
    txt = (proj / "transcript.txt").read_text(encoding="utf-8")
    assert "[čuo samo Parakeet: „Nakon nesreća je gipsone je prevezano u bolnicu”]" in txt, txt
    assert "Riječi koje je čuo samo Parakeet" in r.stdout
