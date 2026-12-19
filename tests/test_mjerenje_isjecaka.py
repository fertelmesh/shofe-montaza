"""M12.1a: mjerenje isječaka na pravom govoru — slaganje cijelih govora (make_govori.py) i ocjena prijedloga
isjecci.py prema referenci (mjerenje_isjecaka.py). Pravi VoxPopuli i whisper su samo u CI-ju (isjecci.yml); ovdje
lažni izvor i transkript napravljen iz teksta reference."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_govori as mg  # noqa: E402
import mjerenje_isjecaka as mi  # noqa: E402

GOVORI = [
    ["Gospodine predsjedniče, danas govorimo o energiji.",
     "Cijene struje su prošle zime porasle za trećinu. Mnoge obitelji nisu mogle platiti račune.",
     "Zato tražimo da Komisija hitno predloži mjere. Svaka kuća mora imati toplinu.",
     "Ako ne djelujemo sada, iduća zima bit će još teža. Hvala."],
    ["Poštovane kolegice i kolege, ribarstvo na Jadranu je u krizi.",
     "Naši ribari love sve manje, a troškovi goriva rastu. Mladi ljudi ne žele nastaviti obiteljski posao.",
     "Europska pravila pisana su za sjeverna mora, ne za naše male brodice.",
     "Tražim da se pravila prilagode malim ribarima. To je pitanje opstanka otoka."],
    ["Gospođo predsjednice, promet u Hrvatskoj ljeti staje.",
     "Na granici s Slovenijom čeka se po tri sata. Turisti odustaju i biraju druge zemlje.",
     "Ulazak u Schengen trebao je to riješiti, ali gužve su ostale na cestama.",
     "Potrebna su ulaganja u željeznicu i trajekte. Samo tako ćemo rasteretiti autoceste."],
]


def _redci(govori=GOVORI, govornici=("A", "A", "B")):
    out = []
    for gi, snimke in enumerate(govori):
        for n, t in enumerate(snimke):
            out.append({"id": f"20190415-0900-PLENARY-{gi + 1}-hr_20190415-10:0{gi}:00_{n}", "tekst": t,
                        "govornik": govornici[gi % len(govornici)], "spol": "m"})
    return out


def _ref(govori=GOVORI):
    redci = _redci(govori)
    cijeli = mg.cijeli_govori(redci)
    odabrani = sorted(cijeli)
    snimke = {r["id"]: np.full(int(0.5 * mg.SR), 0.1, np.float32) for r in redci}
    _, ref = mg.slozi(cijeli, odabrani, snimke)
    return ref


def _rijeci(ref, rijec=0.32, stanka=0.25, izmedu=1.0):
    """Transkript iz teksta reference: svaka riječ 0,32 s, stanka na kraju rečenice, dulja između govora."""
    words, t, prosli = [], 0.5, None
    for r in ref["recenice"]:
        if prosli is not None:
            t += izmedu if r["govor"] != prosli else stanka
        prosli = r["govor"]
        for w in r["t"].split():
            words.append({"w": w, "s": round(t, 3), "e": round(t + rijec, 3), "p": 0.9})
            t += rijec + 0.03
    return words


# --- make_govori ----------------------------------------------------------------------------------------------

def test_kljuc_govora():
    assert mg.kljuc_govora("20180313-0900-PLENARY-15-hr_20180313-16:14:53_3") == \
        ("20180313-0900-PLENARY-15-hr_20180313-16:14:53", 3)
    assert mg.kljuc_govora("bez") == (None, None)
    assert mg.kljuc_govora("x_y") == (None, None)


def test_cijeli_govori_bez_rupe_i_jedan_govornik():
    redci = _redci()
    assert len(mg.cijeli_govori(redci)) == 3
    rupa = [r for r in redci if not r["id"].endswith("10:01:00_1")]          # drugi govor bez snimke 1
    assert len(mg.cijeli_govori(rupa)) == 2
    bez_nule = [r for r in redci if not r["id"].endswith("10:02:00_0")]      # treći govor ne počinje od 0
    assert len(mg.cijeli_govori(bez_nule)) == 2
    dva = [dict(r, govornik="C") if r["id"].endswith("10:00:00_2") else r for r in redci]
    assert len(mg.cijeli_govori(dva)) == 2
    assert len(mg.cijeli_govori(redci, najmanje=5)) == 0
    g = mg.cijeli_govori(redci)["20190415-0900-PLENARY-1-hr_20190415-10:00:00"]
    assert [mg.kljuc_govora(r["id"])[1] for r in g] == [0, 1, 2, 3]


def test_odaberi_govore_najvise_govora_prvi_i_do_minuta():
    cijeli = mg.cijeli_govori(_redci())
    sve = mg.odaberi_govore(cijeli, 10)
    assert len(sve) == 3
    assert {cijeli[g][0]["govornik"] for g in sve[:2]} == {"A"}               # A ima dva govora → prvi, zaredom
    assert len(mg.odaberi_govore(cijeli, 0.5)) == 1                          # 4 snimke × 12 s ≥ 30 s


def test_recenice_govora_preko_snimki():
    rec = mg.recenice_govora(["Prva rečenica ide", "preko snimke. Druga je kratka.", "Treća 2. dio i kraj"])
    assert [(t, a, b) for t, a, b in rec] == [("Prva rečenica ide preko snimke.", 0, 1),
                                              ("Druga je kratka.", 1, 1), ("Treća 2. dio i kraj", 2, 2)]


def test_slozi_referenca():
    ref = _ref()
    assert len(ref["govori"]) == 3 and len(ref["snimke"]) == 12
    assert [g["govornik"] for g in ref["govori"]] == [1, 1, 2]
    s = ref["snimke"]
    assert all(a["e"] <= b["s"] for a, b in zip(s, s[1:]))
    # između govora dulja stanka nego unutar
    assert s[4]["s"] - s[3]["e"] >= mg.STANKA_IZMEDU[0] - 1e-6
    assert s[1]["s"] - s[0]["e"] <= mg.STANKA_UNUTAR[1] + 1e-6
    assert ref["recenice"][0]["t"] == "Gospodine predsjedniče, danas govorimo o energiji."
    assert {r["govor"] for r in ref["recenice"]} == {0, 1, 2}
    assert sum(1 for r in ref["recenice"] if r["govor"] == 0) == 7


def test_napravi_s_laznim_izvorom(tmp_path, monkeypatch):
    redci = _redci()
    snimke = {r["id"]: np.random.default_rng(1).normal(0, 0.1, mg.SR).astype(np.float32) for r in redci}
    monkeypatch.setattr(mg.vp, "ucitaj_vise", lambda opis, ids=None: (redci, {k: v for k, v in snimke.items()
                                                                            if ids and k in ids}))
    ref = mg.napravi(tmp_path / "g", minuta=5, opis=[{}])
    assert (tmp_path / "g" / "govor.wav").stat().st_size > 12 * mg.SR * 2
    zapis = json.loads((tmp_path / "g" / "referenca.json").read_text(encoding="utf-8"))
    assert zapis["trajanje"] == ref["trajanje"] and len(zapis["govori"]) == 3
    assert zapis["cijelih_govora_u_izvoru"] == 3


# --- ocjena -------------------------------------------------------------------------------------------------

def test_ref_rijeci():
    rr = mi.ref_rijeci(_ref())
    assert rr[0] == {"w": "gospodine", "t": "Gospodine", "govor": 0, "rec": 0, "poc": True, "kraj": False, "poc_govora": True,
                     "obracanje": True}
    assert rr[5]["kraj"] and rr[5]["w"] == "energiji"
    assert rr[6]["poc"] and not rr[6]["poc_govora"]
    prvi_drugog = next(x for x in rr if x["govor"] == 1)
    assert prvi_drugog["poc_govora"] and prvi_drugog["w"] == "postovane"


def test_poravnaj_zamjena_i_visak():
    ref = _ref()
    rr = mi.ref_rijeci(ref)
    words = _rijeci(ref)
    words[1]["w"] = "predsjednice"                       # krivo čuto
    words.insert(3, {"w": "eee", "s": 0, "e": 0})        # višak
    mapa = mi.poravnaj(words, rr)
    assert mapa[:6] == [0, 1, 2, None, 3, 4]


def _isjecak(words, a, b, **kw):
    return {"id": kw.pop("id", "K1"), "od": words[a]["s"], "do": words[b]["e"], "trajanje": kw.pop("trajanje", 30.0),
            "heuristika": {"ocjena": 6.0}, **kw}


def _po_rijecima(words, rr, prva, zadnja):
    """Indeksi riječi transkripta od prve do zadnje riječi rečenica (indeksi rečenica)."""
    a = next(i for i, x in enumerate(rr) if x["rec"] == prva)
    b = max(i for i, x in enumerate(rr) if x["rec"] == zadnja)
    return a, b


def test_ocjena_cijeli_govor_objavljiv():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    a, b = _po_rijecima(words, rr, 0, 6)
    r = mi.ocijeni_isjecak(_isjecak(words, a + 2, b), words, mi.poravnaj(words, rr), rr)   # iza „Gospodine predsjedniče,"
    assert r["pogreske"] == [] and r["objavljivo"] and not r["poc_govora"] and r["kraj_govora"]
    assert r["poravnato"] == 1.0


def test_ocjena_usred_recenice_kraj_teme_veznik():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    a, b = _po_rijecima(words, rr, 1, 5)
    r = mi.ocijeni_isjecak(_isjecak(words, a + 2, b), words, mapa, rr)
    assert r["pogreske"] == ["pocetak"] and r["pocetak_pomak"] == 2
    r = mi.ocijeni_isjecak(_isjecak(words, a, b - 1), words, mapa, rr)
    assert r["pogreske"] == ["kraj"] and r["kraj_pomak"] == 1
    # rečenica 3 počinje „Zato" → veznik (nije početak govora)
    a4, b6 = _po_rijecima(words, rr, 3, 6)
    assert mi.ocijeni_isjecak(_isjecak(words, a4, b6), words, mapa, rr)["pogreske"] == ["veznik"]
    # preko dva govora: rečenice 5–8 (govor 0 → 1)
    a5, b8 = _po_rijecima(words, rr, 5, 8)
    r = mi.ocijeni_isjecak(_isjecak(words, a5, b8), words, mapa, rr)
    assert r["pogreske"] == ["teme"] and (r["govor_od"], r["govor_do"]) == (0, 1)


def test_ocjena_krivo_cuta_prva_rijec_je_i_dalje_pocetak():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    a, b = _po_rijecima(words, rr, 1, 3)
    words[a]["w"] = "Cjene"
    r = mi.ocijeni_isjecak(_isjecak(words, a, b), words, mi.poravnaj(words, rr), rr)
    assert "pocetak" not in r["pogreske"]


def test_ocjena_trajanje_stanka_preklop():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    a, b = _po_rijecima(words, rr, 0, 6)
    a += 2
    assert mi.ocijeni_isjecak(_isjecak(words, a, b, trajanje=12.0), words, mapa, rr)["pogreske"] == ["trajanje"]
    assert mi.ocijeni_isjecak(_isjecak(words, a, b, trajanje=61.0), words, mapa, rr)["pogreske"] == ["trajanje"]
    w2 = [dict(w) for w in words]
    for w in w2[a + 5:]:
        w["s"] += 2.0
        w["e"] += 2.0
    r = mi.ocijeni_isjecak(_isjecak(w2, a, b), w2, mapa, rr)
    assert r["pogreske"] == ["stanka"] and r["najdulja_stanka"] >= 2.0
    c1, c2 = _isjecak(words, a, b, id="K1"), _isjecak(words, a + 3, b, id="K2")
    assert "preklop" in mi.ocijeni_isjecak(c1, words, mapa, rr, [c1, c2])["pogreske"]
    c3 = _isjecak(words, b - 1, b, id="K3")    # malo preklapanje (< 15 % kraćeg? ne: kraći je cijeli unutra)
    assert "preklop" in mi.ocijeni_isjecak(c1, words, mapa, rr, [c1, c3])["pogreske"]


def test_ocijeni_zbroj_i_pjesma_se_ne_broji():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    a, b = _po_rijecima(words, rr, 0, 6)
    a2, b2 = _po_rijecima(words, rr, 8, 9)
    isj = [_isjecak(words, a + 2, b, id="K1"), _isjecak(words, a2 + 1, b2, id="K2"),
           {"id": "K3", "vrsta": "pjesma", "od": 0, "do": 40}]
    z = mi.ocijeni(isj, words, ref)
    assert (z["isjecaka"], z["objavljivo"], z["na_10"]) == (2, 1, 5.0) and z["prolazi"]
    assert z["po_pravilu"]["pocetak"] == 1 and z["govora"] == 3 and z["poravnato_rijeci"] == 1.0
    t = mi.tablica([dict(z, ime="g", minuta=1.2)])
    assert "objavljivo" in t and "počinje usred rečenice | 1" in t and "„Gospodine predsjedniče," in t


# --- cijeli put bez whispera: pravi isjecci.py na transkriptu iz reference -------------------------------------

def _dugi_govori():
    """Šest govora po ~40–50 s kad se riječi izgovore (lažni transkript) — dovoljno za isječke od 20–60 s."""
    out = []
    for k in range(6):
        g = GOVORI[k % 3]
        out.append(g[:2] + [g[2] + " " + g[1]] + g[3:] + [f"Ovo je moj {k + 1}. govor ovdje."])
    return out


def test_cijeli_put_pravi_isjecci(tmp_path):
    ref = _ref(_dugi_govori())
    rad = tmp_path / "rad" / "govor1"
    (rad / "projekt").mkdir(parents=True)
    words = _rijeci(ref)
    ref["trajanje"] = words[-1]["e"] + 1.0
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    (rad / "projekt" / "transcript.json").write_text(json.dumps({"language": "hr", "words": words},
                                                                ensure_ascii=False), encoding="utf-8")
    mi.predlozi(rad, 10, ispis=lambda *x, **k: None)
    z = mi.ocijeni_rad(rad, ispis=lambda *x, **k: None)
    assert z["isjecaka"] >= 3 and z["govora"] == 6
    for r in z["isjecci"]:
        assert set(r["pogreske"]) <= {k for k, _ in mi.PRAVILA}
        assert "preklop" not in r["pogreske"]          # isjecci.py ne predlaže preklapanja
        assert "trajanje" not in r["pogreske"]
    # paket tamo i natrag
    pk = tmp_path / "paket.json.gz"
    mi.izvoz([rad], pk)
    novi = mi.uvoz(pk, tmp_path / "natrag")
    assert [p.name for p in novi] == ["govor1"]
    w2 = json.loads((novi[0] / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert [w["w"] for w in w2] == [w["w"] for w in words]
    # CLI: predlozi + tablica na uvezenom
    assert mi.main(["predlozi", str(novi[0])]) == 0
    assert mi.main(["tablica", str(novi[0]), "--json", str(tmp_path / "t.json")]) == 0
    assert json.loads((tmp_path / "t.json").read_text(encoding="utf-8"))[0]["isjecaka"] == z["isjecaka"]


# --- nađeno na prvom pokretanju (#153): pokvareni raw_text, isti govor dvaput, obraćanje, predsjedavajući ------

def test_citljiv_tekst_pokvaren_voxpopuli():
    assert mg.citljiv_tekst("Gospođo predsjednice, dugo je Bosna i Hercegovina bila tretirana kao protektorat.")
    assert mg.citljiv_tekst("Smatram kako su upravo ta prava morala biti i preduvjet za potpisivanje ugovora.")
    assert mg.citljiv_tekst("Poštovani g. predsjedniče, stekla sam dojam. Držim kako")
    assert mg.citljiv_tekst("zaštite naših gospodarskih interesa.")
    assert mg.citljiv_tekst("Na 2. sjednici smo odlučili.")
    assert not mg.citljiv_tekst("Europa treba ove zemlje i ove zemlje trebaju Europu. ove zemlje jo uvijek pokazuju")
    assert not mg.citljiv_tekst("gospoo predsjednice granini spor hrvatske i slovenije predugo optereuje odnose dviju")
    assert mg.govor_citljiv(["Korupcija se ne obazire na djelatnosti i nacionalne granice.", "Hvala."])
    assert not mg.govor_citljiv(["gospodine predsjednie korporacije bi trebale vraati drutvu dio onoga to uprihoduju "
                                 "prodajui svoje proizvode i usluge njegovim pripadnicima i jos malo teksta ovdje"])


def test_isti_govor_pod_dva_ida_jednom_i_pokvareni_van():
    redci = _redci()
    kopija = [dict(r, id=r["id"].replace("PLENARY-3-hr", "PLENARY-hr")) for r in redci if "PLENARY-3-" in r["id"]]
    assert len(mg.cijeli_govori(redci + kopija)) == 3
    pokvaren = [dict(r, tekst=r["tekst"].lower().replace("č", "").replace("ž", "")) if "PLENARY-2-" in r["id"] else r
                for r in redci]
    assert len(mg.cijeli_govori(pokvaren)) == 2


def test_duljina_obracanja():
    d = lambda t: mi.duljina_obracanja(t.split())  # noqa: E731
    assert d("Gospođo predsjednice, dugo je Bosna") == 2
    assert d("Hvala lijepa, gospodine predsjedavajući. Donošenje uredbe") == 4
    assert d("Poštovani g. predsjedniče, stekla sam") == 3
    assert d("Gospodine predsjedavajući, gospođo povjerenice, Iran je") == 4
    assert d("Osobno smatram da bi") == 0
    assert d("Gospodine predsjedniče, danas govorimo o energiji.") == 2


def test_obracanje_i_pocetak_iza_njega():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    assert rr[0]["obracanje"] and rr[1]["obracanje"] and not rr[2]["obracanje"]
    assert rr[2]["poc"] and rr[2]["w"] == "danas"
    mapa = mi.poravnaj(words, rr)
    a, b = _po_rijecima(words, rr, 0, 6)
    assert mi.ocijeni_isjecak(_isjecak(words, a, b), words, mapa, rr)["pogreske"] == ["obracanje"]
    assert mi.ocijeni_isjecak(_isjecak(words, a + 2, b), words, mapa, rr)["pogreske"] == []
    assert mi.ocijeni_isjecak(_isjecak(words, a + 3, b), words, mapa, rr)["pogreske"] == ["pocetak"]


def test_tudje_rijeci_na_rubu_i_ne_preko_govora():
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    a, b = _po_rijecima(words, rr, 0, 6)
    t = words[b]["e"]
    kraj = [{"w": w, "s": t + 0.4 + 0.3 * k, "e": t + 0.6 + 0.3 * k} for k, w in enumerate("And now Mrs. Tomacik.".split())]
    w2 = words[:b + 1] + kraj + [dict(w, s=w["s"] + 2, e=w["e"] + 2) for w in words[b + 1:]]
    mapa = mi.poravnaj(w2, rr)
    r = mi.ocijeni_isjecak(_isjecak(w2, a + 2, b + 4), w2, mapa, rr)
    assert r["pogreske"] == ["tudje"] and r["tudje"] == [0, 4] and r["govor_do"] == 0 and r["kraj_govora"]
    # krivo čute riječi (zamjena, ne višak) nisu tuđe
    w3 = [dict(w) for w in words]
    for i in range(a + 2, a + 5):
        w3[i]["w"] = "xx" + w3[i]["w"]
    r = mi.ocijeni_isjecak(_isjecak(w3, a + 2, b), w3, mi.poravnaj(w3, rr), rr)
    assert r["pogreske"] == []


def test_kraj_receno_drukcije_je_i_dalje_kraj():
    """„… što građani asociraju s EU." za „… s Europskom unijom." (paket #153): kraj rečenice, ne „kraj (1 r.)"."""
    ref = _ref()
    rr, words = mi.ref_rijeci(ref), _rijeci(ref)
    a, b = _po_rijecima(words, rr, 1, 2)          # „… nisu mogle platiti račune."
    w2 = [dict(w) for w in words]
    w2[b - 1]["w"], w2[b]["w"] = "platit", "račun."  # oba zadnja drukčije
    del w2[b]                                       # … i jedna riječ manje
    w2[b - 1]["w"] = "platiti-račune."
    r = mi.ocijeni_isjecak(_isjecak(w2, a, b - 1), w2, mi.poravnaj(w2, rr), rr)
    assert r["pogreske"] == []
    # ali stvarno odrezan kraj (riječi postoje dalje u transkriptu) ostaje pogreška
    r = mi.ocijeni_isjecak(_isjecak(words, a, b - 2), words, mi.poravnaj(words, rr), rr)
    assert r["pogreske"] == ["kraj"] and r["kraj_pomak"] == 2


# --- M18.2a: Sabor ---------------------------------------------------------------------------------------------

def test_duljina_obracanja_sabor():
    """Sabor otvara zahvalom predsjedavajućem: „Zahvaljujem gospodine potpredsjedniče, kolegice i kolege …”."""
    r = "Zahvaljujem gospodine potpredsjedniče, kolegice i kolege zastupnici. Proračun za iduću godinu".split()
    assert mi.duljina_obracanja(r) == 7
    r = "Hvala lijepa. Zahvaljujem se na pitanju jer je važno".split()
    assert mi.duljina_obracanja(r) == 2


def test_pregled_reference_i_cli(tmp_path, capsys):
    ref = _ref()
    ref["trajanje"] = 60.0
    redci, b = mi.pregled_reference(ref)
    assert b["govora"] == 3 and b["recenica"] == len(ref["recenice"]) and b["s_obracanjem"] == 3
    assert b["interpunkcija"] > 0.1 and not any("UPOZORENJE" in r for r in redci)
    assert "obraćanje 2" in redci[1]                             # „Gospodine predsjedniče,"
    # zapisnik bez interpunkcije: upozorenje
    gola = dict(ref, recenice=[dict(r, t=r["t"].replace(".", "").replace(",", "")) for r in ref["recenice"]])
    assert any("UPOZORENJE" in r for r in mi.pregled_reference(gola)[0])
    (tmp_path / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    assert mi.main(["referenca", str(tmp_path)]) == 0
    assert "3 govora" in capsys.readouterr().out


def test_isjecci_yml_sabor():
    yml = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "isjecci.yml").read_text(
        encoding="utf-8")
    assert "make_sabor.py" in yml and "parlaspeech-hr-${{ env.DATOTEKA }}-v1" in yml
    assert '"voxpopuli","sabor"' in yml and "mjerenje_isjecaka.py referenca" in yml


def test_isjecak_koji_pocinje_pozdravom_usred_govora():
    """„Pozdravljam kolegu …” usred govora (ne na početku) — isječak njime ne smije početi."""
    govori = [["Hvala gospodine potpredsjedniče.",
               "Pozdravljam kolegu Turkalja, državnog tajnika. Zakon o potvrđivanju ugovora je dobar.",
               "Naši ljudi trebaju sigurnost i suradnju sa susjedima. To je naša politika."]]
    ref = _ref(govori)
    words = _rijeci(ref)
    poc = next(i for i, w in enumerate(words) if w["w"] == "Pozdravljam")
    c = {"id": "K1", "od": words[poc]["s"], "do": words[-1]["e"], "trajanje": 30.0}
    r = mi.ocijeni([c], words, ref)["isjecci"][0]
    assert "obracanje" in r["pogreske"]
    poc = next(i for i, w in enumerate(words) if w["w"] == "Zakon")
    r = mi.ocijeni([dict(c, od=words[poc]["s"])], words, ref)["isjecci"][0]
    assert "obracanje" not in r["pogreske"]
