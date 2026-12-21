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
