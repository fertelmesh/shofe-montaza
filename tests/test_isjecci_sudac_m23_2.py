"""M23.2: ukus isječaka iz epizode iz auta — dva Opus agenta na paketu M23.1 (Sabor + buka auta 10 dB) i slijepi
sudac na referentnom tekstu istih raspona (tests/sudac_isjecaka.py).

Ocjene agenata (buka: M23.2, tišina: M18.2b) i dvaju sudaca spremljene su u tests/fixtures/isjecci_sabor_buka/
(CC BY-SA 4.0, IZVOR.md), pa je mjerenje ponovljivo bez Claudea."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(TESTS))

import mjerenje_isjecaka as mi  # noqa: E402
import sudac_isjecaka as si  # noqa: E402
import test_mjerenje_isjecaka as tmi  # noqa: E402

FB = TESTS / "fixtures" / "isjecci_sabor_buka"
FT = TESTS / "fixtures" / "isjecci_sabor"
BUKA = [FB / "ocjene_sabor_buka_opus1.json", FB / "ocjene_sabor_buka_opus2.json"]
TISINA = [FT / "ocjene_sabor_opus1.json", FT / "ocjene_sabor_opus2.json"]
SUCI = [FB / "sudac_sabor_sudac1.json", FB / "sudac_sabor_sudac2.json"]


def _rad(tmp, ime="r", words=None, ref=None):
    ref = ref or tmi._ref()
    words = words if words is not None else tmi._rijeci(ref)
    r = Path(tmp) / ime
    (r / "projekt").mkdir(parents=True)
    (r / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    (r / "projekt" / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False),
                                                   encoding="utf-8")
    return r, ref, words


def _rec(words, tekst):
    """(od, do) rečenice u sintetskom transkriptu po njenom početku."""
    prva = tekst.split()[0]
    i = next(k for k, w in enumerate(words) if w["w"] == prva and (k == 0 or words[k - 1]["w"][-1] in ".!?"))
    j = i + len(tekst.split()) - 1
    return words[i]["s"], words[j]["e"]


# --- raspon reference i tekst koji se čuje ------------------------------------------------------------------

def test_tekst_reference_izvorni_oblik():
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    rr = mi.ref_rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    od, _ = _rec(words, "Cijene struje su prošle zime porasle za trećinu.")
    _, do = _rec(words, "Mnoge obitelji nisu mogle platiti račune.")
    ra, rb, izb = si.raspon_reference({"od": od, "do": do}, words, mapa, rr)
    assert not izb
    assert si.tekst_reference(rr, ra, rb) == ("Cijene struje su prošle zime porasle za trećinu. "
                                              "Mnoge obitelji nisu mogle platiti račune.")


def test_izrez_unutra_i_na_rubu():
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    rr = mi.ref_rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    a = _rec(words, "Cijene struje su prošle zime porasle za trećinu.")
    b = _rec(words, "Mnoge obitelji nisu mogle platiti račune.")
    c = _rec(words, "Zato tražimo da Komisija hitno predloži mjere.")
    unutra = {"od": a[0], "do": c[1], "izrezi": [{"od": b[0] - 0.05, "do": b[1] + 0.05}]}
    ra, rb, izb = si.raspon_reference(unutra, words, mapa, rr)
    t = si.tekst_reference(rr, ra, rb, izb)
    assert t == "Cijene struje su prošle zime porasle za trećinu. […] Zato tražimo da Komisija hitno predloži mjere."
    # izrez na početku pomakne granicu (bez oznake […])
    rub = {"od": a[0], "do": c[1], "izrezi": [{"od": a[0] - 0.05, "do": a[1] + 0.05}]}
    ra, rb, izb = si.raspon_reference(rub, words, mapa, rr)
    assert not izb and si.tekst_reference(rr, ra, rb, izb).startswith("Mnoge obitelji")


def test_drugi_glas():
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    rr = mi.ref_rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    od, _ = _rec(words, "To je pitanje opstanka otoka.")
    _, do = _rec(words, "Na granici s Slovenijom čeka se po tri sata.")
    ra, rb, izb = si.raspon_reference({"od": od, "do": do}, words, mapa, rr)
    t = si.tekst_reference(rr, ra, rb, izb)
    assert t.startswith("To je pitanje opstanka otoka. [drugi glas] Gospođo predsjednice,")
    assert t.count(si.DRUGI_GLAS) == 1


def test_krivo_cut_kraj_recenice_je_u_zvuku():
    """„bezpostavno.” za „bez posla.”: zadnja riječ reference nije poravnata, ali je u zvuku isječka — gledatelj
    je čuje (kao pravila M12.1a: ≤ 2 riječi do granice rečenice rečene drukčije)."""
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    k = next(i for i, w in enumerate(words) if w["w"] == "platiti")
    krivo = copy.deepcopy(words)
    krivo[k + 1]["w"] = "plativracune."       # „platiti račune.” → „plati vracune.”: dvije riječi u jednu
    krivo[k]["w"] = "plati"
    rr = mi.ref_rijeci(ref)
    mapa = mi.poravnaj(krivo, rr)
    od, do = _rec(words, "Mnoge obitelji nisu mogle platiti račune.")
    ra, rb, izb = si.raspon_reference({"od": od, "do": do}, krivo, mapa, rr)
    assert si.tekst_reference(rr, ra, rb, izb).endswith("platiti račune.")
    # ali ne preko rečenice koju transkript čuje (tamo je isječak stvarno usred)
    od2, _ = _rec(words, "Cijene struje su prošle zime porasle za trećinu.")
    k2 = next(i for i, w in enumerate(words) if w["w"] == "porasle")
    ra, rb, izb = si.raspon_reference({"od": od2, "do": words[k2]["e"]}, words, mi.poravnaj(words, rr), rr)
    assert si.tekst_reference(rr, ra, rb, izb).endswith("porasle")


def test_nema_rijeci():
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    rr = mi.ref_rijeci(ref)
    assert si.raspon_reference({"od": 999.0, "do": 1000.0}, words, mi.poravnaj(words, rr), rr) is None


# --- mapa za suca: slijepa, izmiješana, isti raspon = jedna stavka --------------------------------------------

def _ocjene(tmp, ime, isjecci):
    f = Path(tmp) / f"ocjene_{ime}.json"
    f.write_text(json.dumps({"ime": ime, "model": "M", "isjecci": isjecci}, ensure_ascii=False), encoding="utf-8")
    return f


def _isjecci(words):
    a = _rec(words, "Cijene struje su prošle zime porasle za trećinu.")
    b = _rec(words, "Svaka kuća mora imati toplinu.")
    c = _rec(words, "Naši ribari love sve manje, a troškovi goriva rastu.")
    d = _rec(words, "Tražim da se pravila prilagode malim ribarima.")
    return [{"id": "K1", "od": a[0], "do": b[1], "trajanje": 25.0, "ocjena": 8, "razlog": "Dobar."},
            {"id": "K2", "od": c[0], "do": d[1], "trajanje": 30.0, "ocjena": 5, "razlog": "Tako-tako."}]


def test_mapa_suca_slijepa(tmp_path):
    r, ref, words = _rad(tmp_path)
    f1 = _ocjene(tmp_path, "tajni_agent_a", _isjecci(words))
    f2 = _ocjene(tmp_path, "tajni_agent_b", _isjecci(words)[:1])
    m = si.sudac(tmp_path / "sudac", [(r, f1), (r, f2)])
    ulaz = (m / "ulaz.md").read_text(encoding="utf-8")
    zadatak = (m / "SUDAC.md").read_text(encoding="utf-8")
    oc = json.loads((m / "ocjene.json").read_text(encoding="utf-8"))
    assert len(oc) == 2                                   # K1 kod oba agenta = jedna stavka
    for tekst in (ulaz, zadatak, json.dumps(oc)):
        assert "tajni_agent" not in tekst and "Dobar." not in tekst and "K1" not in tekst
    assert "Cijene struje su prošle zime" in ulaz and "· 25 s" in ulaz
    k = json.loads((tmp_path / "sudac.kljuc.json").read_text(encoding="utf-8"))
    assert sorted(len(v["agenti"]) for v in k.values()) == [1, 2]
    assert not any(p.name.endswith("kljuc.json") for p in m.iterdir())
    # isto sjeme → isti redoslijed, drugo sjeme smije drukčije
    m2 = si.sudac(tmp_path / "sudac2", [(r, f1), (r, f2)])
    assert (m2 / "ulaz.md").read_text(encoding="utf-8") == ulaz


def test_provjeri_i_presudi(tmp_path):
    r, ref, words = _rad(tmp_path)
    f1 = _ocjene(tmp_path, "a", _isjecci(words))
    m = si.sudac(tmp_path / "sudac", [(r, f1)])
    oc = json.loads((m / "ocjene.json").read_text(encoding="utf-8"))
    assert si.provjeri_ocjene(oc)                          # prazno → greške
    with pytest.raises(SystemExit):
        si.spremi(m, "s", "M", tmp_path / "s.json")
    k = json.loads((tmp_path / "sudac.kljuc.json").read_text(encoding="utf-8"))
    for o in oc:
        o["ocjena"] = 4 if k[o["stavka"]]["agenti"][0][1] == "K1" else 8
        o["razlog"] = "Zato."
    (m / "ocjene.json").write_text(json.dumps(oc), encoding="utf-8")
    assert not si.provjeri_ocjene(oc) and si.provjeri_ocjene([{"stavka": "S1", "ocjena": 7.5, "razlog": "x"}])
    sud = json.loads(si.spremi(m, "s", "M", tmp_path / "s.json").read_text(encoding="utf-8"))
    z = si.presudi(sud, [(r, f1)])[0]
    assert z["agent_za"] == 1 and z["sudac_za"] == 1 and z["oba_za"] == 0
    assert z["samo_u_transkriptu"] == ["K1"] and z["sudac_bolje"] == ["K2"]
    assert "agent prema slijepom sucu" in si.tablica([z])


def test_cli(tmp_path, capsys):
    r, ref, words = _rad(tmp_path)
    f1 = _ocjene(tmp_path, "a", _isjecci(words))
    assert si.main(["sudac", str(tmp_path / "m"), "--par", str(r), str(f1), "--seed", "3"]) == 0
    assert "2 stavki" in capsys.readouterr().out


def test_isti_trenutak():
    assert si.isti_trenutak((10, 40), (30, 60)) is False      # 11 od 31 < pola
    assert si.isti_trenutak((10, 40), (20, 60))
    assert not si.isti_trenutak(None, (1, 2))
    assert si._raspon_kljuca("12-40-20-25") == (12, 40) and si._raspon_kljuca("bez:a:K1") is None


# --- pravi rad: Sabor u buci (M23.1) i tišini (M18.2b), dva agenta po radu, dva suca ---------------------------

@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sabor")
    b = mi.uvoz(FB / "paket_sabor_buka10.json.gz", tmp)[0]
    t = mi.uvoz(FT / "paket_sabor.json.gz", tmp)[0]
    return [(b, f) for f in BUKA] + [(t, f) for f in TISINA]


def test_licenca_i_izvor():
    izvor = (FB / "IZVOR.md").read_text(encoding="utf-8")
    assert "CC BY-SA 4.0" in izvor and "M23.2" in izvor and "sudac" in izvor
    for f in BUKA + SUCI:
        assert f.exists()


def test_agenti_u_buci_5_od_10(radovi):
    for rad, f in radovi[:2]:
        o = json.loads(f.read_text(encoding="utf-8"))
        assert o["model"] == "Claude Opus 5.5" and o["shofe"] == "0.99.74" and o["novi_pokrenut"] == 0
        z = mi.ukus(rad, [f], ispis=lambda *a, **k: None)[0]
        assert z["za_objavu"] == 5 and z["prolazi"]          # kao u tišini (M18.2b: 5 i 5)
        assert z["visoko"] == 7


def test_suci_slijepi_i_isti_skup(radovi, tmp_path):
    """Spremljeni suci ocijenili su točno ono što `sudac` danas složi (ponovljivo), a nijedna stavka ne nosi
    ime agenta, ocjenu ni izvor."""
    m = si.sudac(tmp_path / "m", radovi)
    kljuc = json.loads((tmp_path / "m.kljuc.json").read_text(encoding="utf-8"))
    for f in SUCI:
        sud = json.loads(f.read_text(encoding="utf-8"))
        assert sud["model"] == "Claude Opus 5.5" and not si.provjeri_ocjene(sud["ocjene"])
        assert {o["kljuc"] for o in sud["ocjene"]} == {v["kljuc"] for v in kljuc.values()}
        assert len(sud["ocjene"]) == 20
    ulaz = (m / "ulaz.md").read_text(encoding="utf-8")
    assert "opus" not in ulaz.lower() and "sabor_buka" not in ulaz and "tišin" not in ulaz and "K1 " not in ulaz


@pytest.fixture(scope="module")
def presude(radovi):
    return [si.presudi(json.loads(f.read_text(encoding="utf-8")), radovi) for f in SUCI]


def test_suci_se_slazu(presude):
    a, b = presude
    razlike = [abs(x["sudac"] - y["sudac"]) for za, zb in zip(a, b) for x, y in zip(za["isjecci"], zb["isjecci"])]
    assert max(razlike) <= 1 and sum(razlike) / len(razlike) <= 0.2
    assert [z["sudac_za"] for z in a] == [z["sudac_za"] for z in b]


def test_sudac_strozi_a_buka_jedan_manje(presude):
    for p in presude:
        z = {x["ime"]: x for x in p}
        buka = [z["sabor_buka_opus1"], z["sabor_buka_opus2"]]
        tisina = [z["sabor_opus1"], z["sabor_opus2"]]
        assert [x["agent_za"] for x in buka + tisina] == [5, 5, 5, 5]
        assert [x["sudac_za"] for x in buka] == [2, 3] and [x["sudac_za"] for x in tisina] == [4, 3]
        # u buci se agent i sudac razilaze više nego u tišini
        assert min(x["razlika"] for x in buka) > max(x["razlika"] for x in tisina)


def test_dobri_samo_u_transkriptu_preko_dva_glasa(presude):
    """U buci oba agenta daju ≥ 7 dvama isječcima koje sudac (čuje drugi glas) ocijeni < 5 — oba idu preko dva
    govora („Da bi mladi ostali …” → drugi zastupnik; „vi ste ovdje spomenuli …” → drugi zastupnik). U tišini isti
    razred jednom (opus2 K4 = „Da bi mladi …”)."""
    for p in presude:
        z = {x["ime"]: x for x in p}
        for ime in ("sabor_buka_opus1", "sabor_buka_opus2"):
            sumnjivi = [x for x in z[ime]["isjecci"] if x["samo_u_transkriptu"]]
            assert len(sumnjivi) == 2 and all("teme" in x["pravila"] for x in sumnjivi)
        assert z["sabor_opus1"]["samo_u_transkriptu"] == [] and z["sabor_opus2"]["samo_u_transkriptu"] == ["K4"]


def test_isti_jaki_trenuci_kao_u_tisini(presude):
    """Što i agent i sudac daju ≥ 7 u buci, to je i u tišini: 1900 eura po kvadratu, paralelni sustav (200 kuna),
    Dalić i 3000 radnika Konzuma."""
    for p in presude:
        z = {x["ime"]: x for x in p}
        for ime in ("sabor_buka_opus1", "sabor_buka_opus2"):
            assert z[ime]["isti_drugdje"] == z[ime]["oba_za"] >= 1
        teksti = " ".join(x["pocetak"] for ime in ("sabor_buka_opus1", "sabor_buka_opus2")
                          for x in z[ime]["isjecci"] if x["oba_za"])
        for pocetak in ("Istina, nije krivo ministarstvo", "Kako je moguće da u ovoj državi",
                        "Ja sam pretpostavljao da to šta govori gospođa"):
            assert pocetak in teksti
