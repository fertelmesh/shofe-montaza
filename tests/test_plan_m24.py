"""M23.5b (plan M24): mjerenja na kojima stoji izbor M24 — iz paketa M23, bez Claudea i bez mreže.

1. Naslov i hook isječaka iz auta (modul 8 / hook modula 7): Claude ih piše iz bučnog transkripta. Je li buka
   ušla u njih? Riječ naslova / hooka koja je u Shofeovu transkriptu isječka, a ne u onome što je stvarno rečeno
   (zapisnik u istom rasponu), bila bi krivo čuta riječ u tekstu za objavu. Na svih 8 agenata iz buke (2 iz M23.2,
   6 iz M23.4b3b) i 2 iz tišine (M18.2b): **0** takvih; riječi kojih nema u zapisniku su prepričavanje („kupnja”,
   „nedostupan”, „zašto”) — jednako često u buci i u tišini (~13 %). → tekstovi iz auta nisu sljedeća rupa.
2. Titl isječka iz epizode: epizoda (≥ 5 min) ide samo Parakeetom — drugi slušatelj radi samo uz whisper na
   snimci < 5 min, pa isječak nema oznaka drugog motora koje reel ima (M20.3a, M23.3) → M24.
"""
import difflib
import json
import re
import sys
from pathlib import Path

import pytest

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R))
sys.path.insert(0, str(R.parent / "shofe-montaza" / "scripts"))

import mjerenje_isjecaka as mi  # noqa: E402
import sudac_isjecaka as si  # noqa: E402

FB = R / "fixtures" / "isjecci_sabor_buka"
FT = R / "fixtures" / "isjecci_sabor"
DULJINA = 5          # kraće riječi (veznici, „li”, „SDP”) ne nose smisao naslova
SLICNO = 0.8         # isti korijen: prvih 6 slova (padež, glagolski oblik)


def _norm(w):
    return re.sub(r"[^\wčćžšđ]", "", w.lower())


def _ima(w, rijeci):
    return any(difflib.SequenceMatcher(None, w[:6], x[:6]).ratio() >= SLICNO for x in rijeci)


def naslovi_prema_govoru(rad, datoteke):
    """Za svaki isječak ≥ 7 (prvih 10 po agentu): riječi naslova i hooka (≥ DULJINA slova) kojih nema u zapisniku
    raspona → (ukupno riječi, [(agent, id, polje, riječ, ima_je_u_transkriptu)])."""
    words, rr, mapa = si._rad(rad)
    ukupno, nema = 0, []
    for f in datoteke:
        o = json.loads(Path(f).read_text(encoding="utf-8"))
        for c in si.prvih_deset(o):
            if (c.get("ocjena") or 0) < 7:
                continue
            r = si.raspon_reference(c, words, mapa, rr)
            if not r:
                continue
            ref = [_norm(x) for x in si.tekst_reference(rr, *r).split()]
            trans = [_norm(w["w"]) for w in words if c["od"] - 0.5 <= w["s"] <= c["do"] + 0.5]
            assert len(trans) > 20
            for polje in ("naslov", "hook"):
                for w in (c.get(polje) or "").split():
                    w = _norm(w)
                    if len(w) < DULJINA:
                        continue
                    ukupno += 1
                    if not _ima(w, ref):
                        nema.append((Path(f).stem, c["id"], polje, w, _ima(w, trans)))
    return ukupno, nema


@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m24")
    return mi.uvoz(FB / "paket_sabor_buka10.json.gz", tmp)[0], mi.uvoz(FT / "paket_sabor.json.gz", tmp)[0]


def test_buka_nije_usla_u_naslove_ni_hookove(radovi):
    b, t = radovi
    agenti_b = sorted(FB.glob("ocjene_sabor_buka*.json"))
    agenti_t = sorted(FT.glob("ocjene_sabor_opus*.json"))
    assert len(agenti_b) == 8 and len(agenti_t) == 2
    ub, nb = naslovi_prema_govoru(b, agenti_b)
    ut, nt = naslovi_prema_govoru(t, agenti_t)
    assert ub > 250 and ut > 50
    # nijedna riječ naslova / hooka nije krivo čuta riječ iz bučnog transkripta
    assert [x for x in nb if x[4]] == [] and [x for x in nt if x[4]] == []
    # prepričavanje jednako često u buci i u tišini
    assert abs(len(nb) / ub - len(nt) / ut) < 0.03
    assert {"kupnja", "nedostupan"} <= {x[3] for x in nb}


def test_epizoda_nema_drugog_slusatelja():
    import slusatelj
    assert slusatelj.treba("whisper", 299.0, "hr", True, okolina="")[0]
    assert slusatelj.treba("whisper", 25 * 60.0, "hr", True, okolina="") == (False, "duga")
    assert slusatelj.treba("parakeet", 25 * 60.0, "hr", True, okolina="") == (False, "motor")


def test_plan_m24_zapisan():
    roadmap = (R.parent / "ROADMAP.md").read_text(encoding="utf-8")
    odluke = (R.parent / "ODLUKE.md").read_text(encoding="utf-8")
    assert "- [x] M23.5b" in roadmap and "## M24" in roadmap
    assert "M24.1" in roadmap and "M24.2" in roadmap
    assert "M23.5b" in odluke and "Mak na konac" in odluke
