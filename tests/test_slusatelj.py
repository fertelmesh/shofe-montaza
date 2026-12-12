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
