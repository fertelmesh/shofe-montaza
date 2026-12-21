"""M25.3c: „Hvala što pratite kanal.” iz popravka preduge riječi ne smije u titlu ostaviti „što pratite”, ni odnijeti
riječ koju je whisper prvi put točno čuo („koju”, „je”, „Dravid”). Vremena i riječi su iz pokusaji.yml (runovi u
ODLUKE.md 2026-12-21, M25.3c; FLEURS hr, CC BY 4.0)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import transcribe  # noqa: E402

AUDIO = np.zeros(16000, np.float32)


def _z(od, do, staro, novo, odluka="zamijenjeno", **kw):
    return {"od": od, "do": do, "staro": staro, "novo": novo, "govora": 4.0, "sigurnost": -0.5, "odluka": odluka, **kw}


def _w(*xs):
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in xs]


def _tekst(words):
    return " ".join(w["w"] for w in words)


# run 50734615821, isto_reel1 u TIŠINI: titl je imao „… značajno velika što pratite Civilizacija je …”
FRAZA = [["Hvala", 138.26, 139.87, 0.68], ["što", 139.87, 140.21, 0.63], ["pratite", 140.21, 140.33, 0.93],
         ["kanal.", 140.33, 142.95, 0.71]]
PRVI = [_z(138.26, 143.29, [["koju", 138.51, 143.29, 0.99]], FRAZA)]
A = [["koju", 138.31, 138.63, 0.94], ["dijeli", 138.63, 138.89, 0.98], ["značajno", 138.89, 139.43, 1.0],
     ["velika", 139.43, 139.87, 1.0]]
B = [["Civilizacija", 140.96, 141.74, 0.95], ["je", 141.74, 141.86, 1.0], ["jedinstvena", 141.86, 142.52, 0.96]]
DRUGI = [_z(138.26, 139.87, [FRAZA[0]], A), _z(140.33, 143.29, [FRAZA[3]], B)]
POSLIJE = _w(["kultura", 137.82, 138.26, 1.0], *A, FRAZA[1], FRAZA[2], *B)


def test_ostatak_fraze_nestaje():
    out, n = transcribe.makni_ostatke_fraze(POSLIJE, PRVI, DRUGI)
    assert n == 2 and _tekst(out) == "kultura koju dijeli značajno velika Civilizacija je jedinstvena"


def test_ostatak_ostaje_kad_fraza_nije_dirana_ili_je_sigurna():
    # drugi krug nije zamijenio ništa iz fraze → cijela fraza ostaje za M10.8
    cijela = _w(*FRAZA)
    for drugi in (None, [], [dict(DRUGI[0], odluka="ostaje")], [_z(200, 202, [["je", 200, 202, 1.0]], A)]):
        assert transcribe.makni_ostatke_fraze(cijela, PRVI, drugi) == (cijela, 0)
    # Marko je to stvarno rekao: ostale riječi su sigurne
    sigurna = [FRAZA[0], ["što", 139.87, 140.21, 0.97], ["pratite", 140.21, 140.33, 0.99]]
    w = _w(*A, *sigurna[1:])
    assert transcribe.makni_ostatke_fraze(w, [_z(138.26, 143.29, [["koju", 138.51, 143.29, 0.99]], sigurna)],
                                          DRUGI[:1]) == (w, 0)
    # iste riječi drugdje u prijepisu se ne diraju
    drugdje = _w(["što", 10.0, 10.2, 0.6], ["pratite", 10.2, 10.6, 0.6]) + POSLIJE
    out, n = transcribe.makni_ostatke_fraze(drugdje, PRVI, DRUGI)
    assert n == 2 and _tekst(out).startswith("što pratite kultura")


def test_cijela_fraza_ostaje_za_m10_8():
    """Run 50764443532, reel_reel6 (buka 5 dB): zamijenjen je samo „kanal.”, a „Hvala što pratite” je i dalje cijela
    fraza → M10.8 taj zvuk („… međutim, Schengenska zona …”) prepiše ponovno; tiho brisanje bi ga ostavilo praznog."""
    fraza = [["Hvala", 1.35, 3.26, 0.63], ["što", 3.26, 3.4, 0.58], ["pratite", 3.4, 4.36, 0.83],
             ["kanal.", 4.36, 7.32, 0.74]]
    prvi = [_z(1.35, 8.29, [["međutim", 1.35, 4.41, 0.88], ["u", 5.59, 8.29, 0.98]], fraza)]
    nove = [["Čengenska", 6.29, 7.05, 0.62], ["zona", 7.05, 7.35, 0.48]]
    w = _w(*fraza[:3], *nove)
    assert transcribe.makni_ostatke_fraze(w, prvi, [_z(4.36, 8.29, [fraza[3]], nove, krug=2)]) == (w, 0)
    assert [(i, j) for i, j in transcribe.nadji_izmisljotine(w)] == [(0, 2)]


def test_krugovi(monkeypatch):
    """skriveno_i_rupe: ostatak se makne nakon drugog kruga, odluke drugog kruga nose "krug": 2."""
    def lazni(model, audio, words, opcije, ispis=print, upit=None, podrucja=None, samo=None):
        popis = [dict(z) for z in (PRVI if samo is None else DRUGI)]
        podrucja += [(z["od"], z["do"]) for z in popis]
        return (_w(*FRAZA) if samo is None else POSLIJE), {"dugih": len(popis), "zamijenjeno": len(popis),
                                                            "rijeci": 4, "popis": popis}
    monkeypatch.setattr(transcribe, "popravi_skriveno", lazni)
    out, skr = transcribe.skriveno_i_rupe(None, AUDIO, _w(["koju", 138.51, 143.29, 0.99]), {}, None)
    assert "pratite" not in _tekst(out) and skr["ostaci_fraze"] == 2
    assert [z.get("krug") for z in skr["popis"]] == [None, 2, 2]


# run 50757700651, buka 5 dB: „javljaju da [je] među …” — zamjena „je” → izmišljotina → izbačeno → „je” je nestalo
JE = _z(155.97, 161.22, [["je", 156.9, 161.22, 1.0]], [["Hvala", 158.8, 159.76, 0.63], ["što", 159.76, 159.86, 0.54],
                                                       ["pratite", 159.86, 160.34, 0.69], ["kanal.", 160.34, 160.48, 0.73]])
OKO = _w(["da", 155.85, 155.97, 1.0], ["među", 161.22, 161.58, 1.0])
GOVOR = [(153.3, 157.6), (158.2, 165.4)]


def _izb(od, do, odluka="izbačeno"):
    return {"od": od, "do": do, "tekst": "Hvala što pratite kanal.", "odluka": odluka, "rijeci": []}


def test_stara_rijec_se_vrati(capsys):
    zap = [_izb(156.02, 157.88), _izb(158.8, 160.48)]
    out = transcribe.vrati_staru_rijec(OKO, [JE], zap, GOVOR)
    assert _tekst(out) == "da je među" and zap[0]["vraceno"] == "je" and "vraceno" not in zap[1]
    je = out[1]
    # samo koliko riječ treba: ostatak govora ostaje bez riječi za drugog slušatelja
    assert je["s"] == 155.97 and abs(je["e"] - je["s"] - 0.26) < 0.002 and je["p"] == 1.0
    assert "vraćeno „je“" in capsys.readouterr().out


def test_stara_rijec_se_ne_vrati():
    f = transcribe.vrati_staru_rijec
    assert f(OKO, [JE], [_izb(158.8, 160.48, "zadržano")], GOVOR) == OKO          # nije izbačeno
    assert f(OKO, [JE], [_izb(20.0, 21.0)], GOVOR) == OKO                        # druga izmišljotina
    assert f(OKO, [JE], [_izb(156.02, 157.88)], []) == OKO                       # bez govora (ili bez VAD-a)
    assert f(OKO, [dict(JE, krug=2)], [_izb(156.02, 157.88)], GOVOR) == OKO      # preduga je riječ same fraze
    # prije izmišljotine su prave riječi: početak dijela je već prepisan
    ima = sorted(OKO + _w(["je", 156.0, 156.2, 0.9]), key=lambda w: w["s"])
    assert f(ima, [JE], [_izb(158.8, 160.48)], GOVOR) == ima
    # stara riječ je već u dijelu, iza izmišljotine („[Hvala …] Jak vjetar … opasnih”)
    kasnije = sorted(OKO + _w(["je", 160.6, 160.8, 0.9]), key=lambda w: w["s"])
    assert f(kasnije, [JE], [_izb(156.02, 157.88)], GOVOR) == kasnije


def test_obradi_dio_vrati_rijec(monkeypatch):
    """Cijeli put jednog dijela: skriveni govor → izmišljotina izbačena → stara riječ natrag."""
    monkeypatch.setattr(transcribe, "IZMISLJOTINE_ZAPIS", [_izb(1.0, 2.0)])      # iz ranijeg dijela snimke
    monkeypatch.setattr(transcribe, "transkribiraj", lambda *a: (OKO, None))
    monkeypatch.setattr(transcribe, "popravi_odjek_upita", lambda m, a, w, o: (w, None))
    monkeypatch.setattr(transcribe, "popravi_rupe", lambda m, a, w, o, govor=None: (w, None))
    monkeypatch.setattr(transcribe, "skriveno_i_rupe", lambda m, a, w, o, g: (w, {"popis": [JE]}))
    monkeypatch.setattr(transcribe, "govor_bez_ruba", lambda audio: GOVOR)

    def izm(m, a, w, o):
        transcribe.IZMISLJOTINE_ZAPIS.append(_izb(156.02, 157.88))
        return w, {}
    monkeypatch.setattr(transcribe, "popravi_izmisljotine", izm)
    words, *_ = transcribe.obradi_dio(None, AUDIO, "serijski", 1, {}, None, 0.0, GOVOR, True, True)
    assert _tekst(words) == "da je među" and "vraceno" not in transcribe.IZMISLJOTINE_ZAPIS[0]
