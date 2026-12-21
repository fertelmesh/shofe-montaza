"""M25.3b: popravak „preduge riječi” ne smije točnu riječ zamijeniti krivom („Policijski” → „Politys 15”)."""
import gzip
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_skrivenog as ms  # noqa: E402
import transcribe  # noqa: E402

REF = {"uzimanja": [
    {"s": 0.0, "e": 3.0, "oblik": "cijelo", "recenica": "Bio je na trgu Svetog Petra.", "udio": 1.0},
    {"s": 4.0, "e": 9.0, "oblik": "cijelo", "recenica": "Policijski inspektor rekao je", "udio": 1.0},
    {"s": 10.0, "e": 11.0, "oblik": "pocetak", "recenica": "Jedan dva tri četiri", "udio": 0.5}]}
STARO, NOVO = [["Policijski", 3.0, 5.0, 0.93]], [["Politys", 4.1, 4.8, 0.2], ["15", 4.8, 5.0, 0.1]]
Z = {"od": 3.0, "do": 5.0, "staro": STARO, "novo": NOVO, "govora": 0.8, "sigurnost": -0.9, "odluka": "zamijenjeno"}


def _rijeci(*xs):
    return [{"w": w, "s": s, "e": e, "p": 0.9} for w, s, e in xs]


WORDS = _rijeci(("Politys", 4.1, 4.8), ("15", 4.8, 5.0), ("inspektor", 5.1, 5.7), ("rekao", 5.8, 6.2), ("je", 6.2, 6.4))


def test_mjerenje_kvari_i_pomaze():
    z, = ms.ocijeni(WORDS, [Z], REF)
    assert (z["krivih_staro"], z["krivih_novo"], z["ocjena"]) == (0, 2, "kvari")
    # obrnuto: kriva preduga riječ → točne riječi
    w = _rijeci(("Policijski", 4.1, 4.9), ("inspektor", 5.1, 5.7), ("rekao", 5.8, 6.2), ("je", 6.2, 6.4))
    assert ms.ocijeni(w, [dict(Z, staro=[["Hvala", 3.0, 5.0, 0.4]])], REF)[0]["ocjena"] == "pomaže"
    assert ms.ocijeni(w, [dict(Z, odluka="ostaje")], REF) == []
    assert ms.tekst_uzimanja(REF["uzimanja"][2]) == ["jedan", "dva"]


def test_primijeni_pravilo_i_drugi_krug():
    unutra = dict(Z, od=4.1, do=4.8, staro=[["Pol", 4.1, 4.8, 0.5]])
    w = ms.primijeni(WORDS, [Z, unutra], lambda z: False)      # drugi krug nestaje s prvim
    assert [x["w"] for x in w] == ["Policijski", "inspektor", "rekao", "je"]
    assert ms.primijeni(WORDS, [Z], lambda z: True) == WORDS


def test_paket_iz_loga(tmp_path):
    paket = {"reel1": {"referenca": REF, "words": [[w["w"], w["s"], w["e"], 0.9] for w in WORDS],
                       "obrada": {"skriveno": {"popis": [Z]}}}}
    b = base64.b64encode(gzip.compress(json.dumps(paket).encode())).decode()
    log = tmp_path / "log.txt"
    log.write_text("\n".join(f"2026-12-21T04:00:00.0000000Z {x}" for x in
                             ("=== PAKET BUKA POCETAK ===", b, "=== PAKET BUKA KRAJ ===")), encoding="utf-8")
    p, = ms.paketi_iz_loga(log, tmp_path / "van")
    txt, sve = ms.tablica(ms.ucitaj_paket(p))
    assert "kvari 1" in txt and "**kvari**" in txt and sve[0]["reel"] == "buka/reel1"


def test_vrijeme_dijela_duge_snimke():
    z = transcribe.pomakni_skriveno({"dugih": 1, "popis": [Z]}, 600.0)["popis"][0]
    assert (z["od"], z["staro"][0][1], z["novo"][1][2], z["govora"]) == (603.0, 603.0, 605.0, 0.8)
    assert transcribe.pomakni_skriveno(None, 5.0) is None


# --- pravilo u proizvodu --------------------------------------------------------------------------------------

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from test_skriveni_govor import OPCIJE, TIHO, _Model, _w  # noqa: E402

AUDIO = np.zeros(12 * 16000, np.float32)
RECENICA = [_w("Petra.", 0.0, 2.0 - 0.5), _w("Policijski", 1.6, 4.4), _w("inspektor", 4.5, 5.1)]


@pytest.fixture
def vad(monkeypatch):
    def postavi(govor):
        monkeypatch.setattr(transcribe, "govor_bez_ruba", lambda audio: govor)
    return postavi


def test_samo_ta_rijec_ne_prepisuje_se_i_suzi_se(vad):
    vad([(0.0, 1.45), (3.5, 4.3), (4.5, 5.1)])         # 0,8 s govora u dijelu 1,5–4,5
    m = _Model([])                                       # whisper se ne smije ni pozvati
    out, st = transcribe.popravi_skriveno(m, AUDIO, RECENICA, OPCIJE, **TIHO)
    assert not m.pozivi and st["zamijenjeno"] == 0 and st["samo_rijec"] == 1
    assert [(w["w"], w["s"], w["e"]) for w in out][1] == ("Policijski", 3.3, 4.5)   # stanka više nije „riječ”
    assert st["popis"][0]["odluka"] == "samo ta riječ" and RECENICA[1]["s"] == 1.6


def test_dovoljno_govora_prepisuje_se(vad):
    vad([(1.6, 4.3)])
    m = _Model([([("Policijski", 0.4, 1.2), ("Policijski", 1.8, 2.8)], 0.05, -0.3)])
    out, st = transcribe.popravi_skriveno(m, AUDIO, RECENICA, OPCIJE, **TIHO)
    assert len(m.pozivi) == 1 and [w["w"] for w in out].count("Policijski") == 2 and "samo_rijec" not in st


def test_bez_vada_kao_prije(vad):
    vad([])                                              # VAD nije dostupan → pravilo se ne primjenjuje
    m = _Model([([("Politys", 2.0, 2.6), ("15", 2.6, 2.9)], 0.05, -0.9)])
    out, _ = transcribe.popravi_skriveno(m, AUDIO, RECENICA, OPCIJE, **TIHO)
    assert [w["w"] for w in out] == ["Petra.", "Politys", "15", "inspektor"]


def test_razlomljena_rijec_ostaje_cijela(vad):
    vad([(1.6, 4.4)])
    rijeci = [RECENICA[0], _w("superveslalomu.", 1.6, 4.4), RECENICA[2]]
    m = _Model([([("super", 0.5, 1.0), ("ve", 1.0, 1.2), ("slalomu", 1.2, 1.9)], 0.05, -0.5)])
    out, st = transcribe.popravi_skriveno(m, AUDIO, rijeci, OPCIJE, **TIHO)
    assert [(w["w"], w["s"], w["e"]) for w in out][1] == ("superveslalomu.", 1.75, 3.15)
    assert st["popis"][0]["odluka"] == "razlomljeno" and st["zamijenjeno"] == 0
    # ponovljena riječ nije razlomljena
    assert not transcribe.razlomljeno([_w("znate", 0, 2)], [_w("znate", 0, 1), _w("znate", 1, 2)])


def test_suzi_na_govor():
    g, w, tocka, bez = transcribe.suzi_na_govor, _w("FAA", 1.0, 9.0), _w("snage.", 0.0, 0.5), _w("i", 0.0, 0.5)
    # rep prethodne rečenice ide njoj, a riječ na svoj govor (prekid 0,2 s je ista riječ)
    p, n = g(tocka, w, 0.5, 9.5, [(0.0, 1.2), (8.0, 8.4), (8.6, 8.9)])
    assert (p["e"], n["s"], n["e"]) == (1.2, 7.8, 9.1)
    # usred rečenice nijedan komad govora ne ostane bez riječi („emisiju [stakleničkih]”)
    p, n = g(bez, _w("emisiju", 0.5, 2.3), 0.5, 2.3, [(0.5, 1.1), (1.6, 2.0)])
    assert p is bez and (n["s"], n["e"]) == (0.5, 2.2)
    # samo rep prethodne rečenice („atomi. | Sve” iz mjerenja), bez govora, samo šum ili govor izvan riječi → isto
    for govor in ([(0.5, 0.9)], [], [(5.0, 5.1)], [(9.3, 9.5)]):
        assert g(tocka, w, 0.5, 9.5, govor) == (tocka, w)
    assert g(None, w, 1.0, 9.0, [(1.0, 9.0)]) == (None, w)


def test_rep_prethodne_recenice_u_popravku(vad):
    vad([(0.0, 1.9), (3.5, 4.3), (4.5, 5.1)])
    out, _ = transcribe.popravi_skriveno(_Model([]), AUDIO, RECENICA, OPCIJE, **TIHO)
    assert [(w["s"], w["e"]) for w in out] == [(0.0, 1.9), (3.3, 4.5), (4.5, 5.1)]


def test_zbroj_nosi_popis():
    z = transcribe.zbroji_skriveno([{"dugih": 1, "zamijenjeno": 0, "rijeci": 0, "samo_rijec": 1, "popis": [Z]},
                                    {"dugih": 1, "zamijenjeno": 1, "rijeci": 2, "popis": [Z]}])
    assert z["samo_rijec"] == 1 and len(z["popis"]) == 2


def test_pravilo_na_izmjerenim_zamjenama():
    """226 zamjena iz četiri pokretanja pokusaji.yml (0.99.81; tišina i buka auta 5 / 10 dB): pravilo odbija samo
    zamjene koje kvare (jedina „bolja" je izmišljeno „Hvala što pratite kanal.“), a skriveni govor ostaje."""
    z = json.loads((ROOT / "tests" / "fixtures" / "skriveno_m25_3b" / "zamjene.json").read_text(encoding="utf-8"))
    r = lambda xs: [{"w": x[0]} for x in xs]  # noqa: E731
    ispod = [x for x in z if x["govora"] - transcribe.treba_govora(r(x["staro"])) < transcribe.SKRIVENO_VISAK_GOVORA]
    assert len(z) == 226 and sum(x["ocjena"] == "kvari" for x in z) == 23
    assert len(ispod) == 14 and sum(x["ocjena"] == "kvari" for x in ispod) == 13
    dobre, = [x for x in ispod if x["ocjena"] != "kvari"]
    assert transcribe.je_izmisljotina(" ".join(w[0] for w in dobre["novo"]))
    ostalo = [x for x in z if x not in ispod and not transcribe.razlomljeno(r(x["staro"]), r(x["novo"]))]
    assert sum(x["ocjena"] == "pomaže" for x in ostalo) == 195 and sum(x["ocjena"] == "kvari" for x in ostalo) == 9
