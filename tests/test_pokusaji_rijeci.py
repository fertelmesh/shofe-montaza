"""M10.1c: ponovljeni pokušaj po riječima — i unutar odsječka i preko granice odsječka (plan.find_retakes).

Primjeri su iz pravog mjerenja (`pokusaji.yml`, #130): whisper lažni početak i ponovni početak stavi u isti
odsječak (bez stanke ≥ 0,3 s) ili ponovni početak krene usred odsječka („boli. Ostale nominacije…").
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import plan  # noqa: E402


def rijeci(tekst, t0=0.0, korak=0.35, stanke=None, g=None):
    """Tekst → riječi po 0,3 s, razmak 0,05 s; stanke = {indeks riječi: stanka prije nje}."""
    out, t = [], t0
    for k, w in enumerate(tekst.split()):
        t += (stanke or {}).get(k, 0.0)
        d = {"w": w, "s": round(t, 3), "e": round(t + korak - 0.05, 3), "p": 0.9}
        if g:
            d["g"] = g
        out.append(d)
        t += korak
    return out


def tekstovi(words, grupe):
    return [" ".join(words[i]["w"] for i in g) for g in grupe]


def test_ista_rijec_s_malom_razlikom():
    assert plan._same_word("uključuju", "vključuju")
    assert plan._same_word("namjernog", "namirnog")
    assert plan._same_word("22", "22h")
    assert not plan._same_word("22", "23")
    assert not plan._same_word("riječ1", "riječ8")   # samo broj drugačiji: nije ista riječ
    assert plan._same_word("riječ1", "riječi1")
    assert not plan._same_word("je", "se")          # kratke riječi samo točno
    assert not plan._same_word("kuća", "ruka")
    assert not plan._same_word("", "a")


def test_lazni_pocetak_u_istom_odsjecku():
    """„Na posljedku, mnoge male mačke, ključujući kućne Na posljedku, …" — bez stanke, jedan odsječak."""
    w = rijeci("Na posljedku, mnoge male mačke, ključujući kućne Na posljedku, mnoge male mačke, "
               "uključujući kućne mačke, love sitni plijen.")
    assert plan.find_retakes(w) == [(0, 7)]
    assert tekstovi(w, plan.split_segments(w))[:2] == [
        "Na posljedku, mnoge male mačke, ključujući kućne",
        "Na posljedku, mnoge male mačke, uključujući kućne mačke, love sitni plijen."]


def test_cijela_recenica_dvaput_u_istom_odsjecku():
    w = rijeci("Površina mjeseca sastoji se od stijena i prašine. Površina mjeseca sastoji se od stijena "
               "i prašine. Vanjski sloj mjeseca nazivamo kora.")
    assert plan.find_retakes(w) == [(0, 8)]


def test_ponovni_pocetak_usred_odsjecka():
    """„boli. Ostale nominacije …" — pokušaj počinje iza kraja prethodne rečenice, prelazi u idući odsječak."""
    w = rijeci("Glava ga boli. Ostale nominacije uključuju onu za najbolji film, najboljeg redatelja, "
               "Ostale nominacije vključuju onu za najbolji film, najboljeg redatelja, montažu.",
               stanke={10: 0.5})
    assert plan.find_retakes(w) == [(3, 12)]
    t = tekstovi(w, plan.split_segments(w))
    assert t[0] == "Glava ga boli."
    assert "Ostale nominacije uključuju onu za najbolji film," in t[1]
    assert t[-1].startswith("Ostale nominacije vključuju")


def test_tri_pokusaja_svaki_izbaci_prethodni():
    w = rijeci("Između 22 i Između 22h i 23h, između 22h i 23h sata zatvorenici su zapalili vatru.")
    assert plan.find_retakes(w) == [(0, 3), (3, 7)]


def test_pomaknute_kopije_ne_rezu_ponovni_pocetak_na_komadice():
    """Riječi iza ponovnog početka ponavljaju riječi iza početka pokušaja — samo jedan pokušaj, ne 10."""
    w = rijeci("Profesorica sa sveučilišta u Dundeeju napominje kako se doima da novinari plešu. "
               "sveučilišta u Dundeeju napominje kako se doima da novinari plešu po tankom ledu.")
    r = plan.find_retakes(w)
    assert r == [(2, 12)]
    t = tekstovi(w, plan.split_segments(w))
    assert len(t) == 3 and all(len(x.split()) > 1 for x in t)


def test_bez_ponavljanja_nista():
    w = rijeci("Danas čistimo klimu u Kutini. Prvo skinemo filter, onda ga operemo i vratimo na mjesto.")
    assert plan.find_retakes(w) == []
    w = rijeci("Sve je u redu i u redu je bilo i prije, a i danas je dobro.")   # kratke riječi: ne
    assert plan.find_retakes(w) == []


def test_ista_fraza_daleko_ili_drugi_nastavak_ostaje():
    # ista tri riječi na početku dviju različitih rečenica: cijeli „pokušaj" ne sliči nastavku
    w = rijeci("U središtu grada nalazi se stara crkva s visokim tornjem i satom koji kasni. "
               "U središtu grada su i kafići.")
    assert plan.find_retakes(w) == []
    # više od 40 riječi između: nije pokušaj
    sredina = ("jutros smo krenuli rano prema moru autom punim stvari djece pasa hrane pića knjiga igračaka "
               "ručnika kremi šešira naočala lopti mreža suncobrana stolica stolova lampi baterija kabela punjača "
               "papira olovaka bilježnica karata ključeva novčanika jakni cipela čarapa majica hlača haljina")
    assert len(sredina.split()) == 40
    w = rijeci("Kutina je lijep grad " + sredina + " Kutina je lijep grad.")
    assert plan.find_retakes(w) == []


def test_ne_preko_govornika():
    a = rijeci("Ja mislim da je to dobro", g="G1")
    b = rijeci("Ja mislim da je to dobro rekao je", t0=3.0, g="G2")
    assert plan.find_retakes(a + b) == []
    c = rijeci("Ja mislim da je to dobro", t0=3.0, g="G1")
    assert plan.find_retakes(a + c) == [(0, 6)]


def test_split_bez_pokusaja_kao_prije():
    w = rijeci("Na posljedku, mnoge male mačke, Na posljedku, mnoge male mačke, love.")
    assert plan.split_segments(w, retakes=False) == [list(range(len(w)))]
    assert len(plan.split_segments(w)) == 2


def test_plan_py_izbaci_pokusaj_unutar_odsjecka(tmp_path):
    proj = tmp_path / "projekt"
    proj.mkdir()
    w = rijeci("Glava ga boli. Ostale nominacije uključuju onu za najbolji film, Ostale nominacije "
               "vključuju onu za najbolji film, najboljeg redatelja.", stanke={3: 0.6})
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "words": w}, ensure_ascii=False),
                                          encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr
    segs = json.loads((proj / "edit.json").read_text(encoding="utf-8"))["odsjecci"]
    assert [(s["tekst"], s["zadrzi"]) for s in segs] == [
        ("Glava ga boli.", True),
        ("Ostale nominacije uključuju onu za najbolji film,", False),
        ("Ostale nominacije vključuju onu za najbolji film, najboljeg redatelja.", True)]
    assert segs[1]["napomena"] == "ponovljeno u #3? (auto)"
    assert "X #2" in (proj / "transcript.txt").read_text(encoding="utf-8")
