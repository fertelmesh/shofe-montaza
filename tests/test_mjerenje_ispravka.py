"""M11.1a/b: mjerenje pogrešaka u titlu prije i nakon Claudeova ispravka (tests/mjerenje_ispravka.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_ispravka as mi  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ispravak"


def _reel():
    return {"minuta": 0.5, "referenca": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu sv. Petra.",
            "odsjecci": [{"id": 5, "od": 0, "do": 4, "tekst": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti s provodu na trgu"},
                         {"id": 6, "od": 4, "do": 5, "tekst": "Svetog Petra."}],
            "transcript_txt": "   #5 …\n   #6 …\n"}


def test_ocjena_prije_i_poslije():
    r = _reel()
    prije = mi.ocijeni_reel(r)
    assert prije["pogresaka"] == 3  # „s provodu" (2 → 1) + „svetog" ≠ „sv"
    assert prije["vrste"]["spojeno_rastavljeno"] == 2
    poslije = mi.ocijeni_reel(r, {"5": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu"})
    assert poslije["pogresaka"] == 1
    pr = mi.promjene(r, {5: "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu"})
    assert [p["pogresaka"] for p in pr] == [-2]


def test_pokvareno_se_vidi():
    r = _reel()
    pr = mi.promjene(r, {"5": "Broj prisutnih bio je tolik da su svi mogli pristupiti s provodu na trgu"})
    assert pr[0]["pogresaka"] > 0
    assert "pokvareno" in mi.tablica(mi.ocijeni({"r": r}, {"x": {"r": {"5": pr[0]["u"]}}}), ["x"])


def test_oblik_koji_wer_ne_vidi():
    o = mi.oblik("otprilike 10 .000 godina. pismo SAD -a i dalje")
    assert o["razmak u broju"] == 1 and o["razmak pred nastavkom"] == 1 and o["malo slovo iza točke"] == 1
    assert mi.oblik("10.000 godina. Pismo SAD-a, 24,5 inča")["razmak u broju"] == 0


def test_zadatak_ima_korak7_bez_reference():
    skup = {"r": _reel()}
    z = mi.zadatak(skup)
    assert "Fix misheard words" in z and "#5" in z
    assert "pristupiti sprovodu" not in z  # referenca ne smije u zadatak


def test_pripremi_iz_rada(tmp_path):
    rad = tmp_path / "reel_x"
    (rad / "projekt").mkdir(parents=True)
    (rad / "referenca.json").write_text(json.dumps({"recenice": [{"s": 0, "e": 30, "t": "Dobar dan."}]}), encoding="utf-8")
    (rad / "projekt" / "edit.json").write_text(json.dumps({"odsjecci": [
        {"id": 2, "od": 3, "do": 4, "tekst": "dan."}, {"id": 1, "od": 0, "do": 1, "tekst": "Dobar", "zadrzi": True},
        {"id": 0, "od": 0, "do": 0.5, "tekst": "Do", "zadrzi": False}]}), encoding="utf-8")
    (rad / "projekt" / "transcript.txt").write_text(" X #0 Do\n   #1 Dobar\n   #2 dan.\n", encoding="utf-8")
    s = mi.pripremi([rad])
    assert [o["id"] for o in s["reel_x"]["odsjecci"]] == [1, 2]
    assert s["reel_x"]["minuta"] == 0.5
    assert mi.ocijeni_reel(s["reel_x"])["pogresaka"] == 0


@pytest.mark.parametrize("naziv", ["opus", "opus2", "sonnet", "m11b_opus", "m11b_opus2", "m11b_sonnet", "m11b_sonnet2",
                                   "m11h_opus", "m11h_opus2", "m11h_sonnet", "m11h_sonnet2"])
def test_spremljeni_ispravci_smanje_pogreske(naziv):
    """Rezultat M11.1a/b ostaje ponovljiv: Claudeov ispravak bitno smanji pogreške i rijetko pokvari."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    isp = json.loads((FIX / f"ispravci_{naziv}.json").read_text(encoding="utf-8"))
    rez = mi.ocijeni(skup, {naziv: isp})
    prije = sum(o["prije"]["pogresaka"] for o in rez.values())
    poslije = sum(o[naziv]["pogresaka"] for o in rez.values())
    assert prije == 174
    assert poslije < prije * 0.6
    pokvareno = sum(p["pogresaka"] for o in rez.values() for p in o[naziv]["promjene"] if p["pogresaka"] > 0)
    assert pokvareno <= 5


def test_cli(tmp_path, capsys):
    skup = FIX / "skup_pokusaji143.json"
    mi.main(["zadatak", str(skup), "--izlaz", str(tmp_path / "z.md")])
    assert "## reel_reel2" in (tmp_path / "z.md").read_text(encoding="utf-8")
    mi.main(["ocijeni", str(skup), "--ispravci", f"opus={FIX / 'ispravci_opus.json'}", "--json", str(tmp_path / "o.json")])
    out = capsys.readouterr().out
    assert "pogrešaka opus" in out and "Vrste pogrešaka" in out
    assert json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))["reel_reel4"]["opus"]["pogresaka"] == 5


def test_korak7_s_podtockama(tmp_path):
    """M11.1b: zadatak nosi redak „Fix misheard words" i sve njegove podtočke, ništa iza njih."""
    sk = tmp_path / "SKILL.md"
    sk.write_text("7. **Edit**\n   - Read it.\n   - Fix misheard words in `tekst`.\n     - **Sentences.** a\n"
                  "     - **Form.** b\n   - Add filler words\n", encoding="utf-8")
    k = mi.korak7(sk)
    assert k.splitlines() == ["- Fix misheard words in `tekst`.", "  - **Sentences.** a", "  - **Form.** b"]
    z = mi.zadatak({"r": _reel()})
    assert "Use the other take" in z and "Keep the speaker's words" in z and "Add filler words" not in z


def test_promjena_preko_granice_odsjecaka_nije_pokvarena():
    """„magnitude 6" | „,5." → „magnitude" | „6,5.": pojedinačno +1 i +1, zajedno 0 — jedna promjena."""
    r = {"minuta": 0.2, "referenca": "uvjet o jakosti magnitude 6,5.",
         "odsjecci": [{"id": 40, "od": 0, "do": 3, "tekst": "uvjet o jakosti magnitude 6"},
                      {"id": 41, "od": 3, "do": 4, "tekst": ",5."}]}
    pr = mi.promjene(r, {"40": "uvjet o jakosti magnitude", "41": "6,5."})
    assert len(pr) == 1 and pr[0]["id"] == "40+41" and pr[0]["pogresaka"] <= 0
    # neovisne susjedne promjene ostaju zasebne
    pr = mi.promjene(_reel(), {"5": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu",
                               "6": "Svetog Petra!"})
    assert [p["id"] for p in pr] == [5, 6]


def test_m11b_bolje_od_m11a_u_oba_modela():
    """M11.1b: nove upute (prosjek dva pokretanja po modelu) — manje pogrešaka i kod Opusa i kod Sonneta,
    a pokvarenih riječi ne više."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    isp = {n: json.loads((FIX / f"ispravci_{n}.json").read_text(encoding="utf-8"))
           for n in ["opus", "opus2", "sonnet", "m11b_opus", "m11b_opus2", "m11b_sonnet", "m11b_sonnet2"]}
    rez = mi.ocijeni(skup, isp)

    def pog(n):
        return sum(o[n]["pogresaka"] for o in rez.values())

    def pokv(n):
        return sum(p["pogresaka"] for o in rez.values() for p in o[n]["promjene"] if p["pogresaka"] > 0)

    assert (pog("m11b_opus") + pog("m11b_opus2")) / 2 < (pog("opus") + pog("opus2")) / 2
    assert (pog("m11b_sonnet") + pog("m11b_sonnet2")) / 2 < pog("sonnet")
    assert max(pokv("m11b_opus"), pokv("m11b_opus2")) <= max(pokv("opus"), pokv("opus2"))
    assert max(pokv("m11b_sonnet"), pokv("m11b_sonnet2")) <= pokv("sonnet")


# --- M11.1d: jednakovrijedni zapisi i drugi čitač ---------------------------------------------------------

@pytest.mark.parametrize("a,b", [
    ("Rata za neovisnost trinaest je država", "rata za neovisnost 13 je država"),
    ("izgradili u trećem stoljeću", "izgradili u 3. stoljeću"),
    ("dimenzija 29¾ sa 24½ inča", "dimenzija 29 i 3 četvrtine sa 24,5 inča"),
    ("24 i pol", "24 ,5"),
    ("između 22:00 i 23:00 h MDT", "između 22 i 23 sata MDT"),
    ("brzinu od 70 km/h", "brzinu od 70 kilometara na sat"),
    ("poslije (10 – 60 minuta)", "poslije 10 do 60 minuta"),
    ("upozorenje za cunami", "upozorenje za tsunami"),
    ("posjedujete schengensku vizu", "posjedujete šengensku vizu"),
    ("Bishkeka su opisali", "Biškeka su opisali"),
    ("panoramu Hong Konga", "panoramu Hongkonga"),
    ("na Trgu sv. Petra", "na trgu Svetog Petra"),
    ("fotografija itd. osumnjičenih", "fotografija i tako dalje osumnjičenih"),
    ("otprilike 10.000 godina", "otprilike 10 .000 godina"),
    ("otprilike 10.000 godina", "otprilike deset tisuća godina"),
    ("u tisuću devetsto četrdesetoj", "u 1940."),
    ("dvadeset i tri posto", "23 %"),
    ("hodaju na dvjema stražnjim nogama", "hodaju na 2 stražnjim nogama"),
    ("budite spemni na sve", "budite spremni na sve"),  # tipfeler u FLEURS tekstu
])
def test_jednakovrijedni_zapisi(a, b):
    assert mi.jednakovrijedno(a) == mi.jednakovrijedno(b)


@pytest.mark.parametrize("a,b", [
    ("bježali gazeći jedni druge", "bježali gazeći jedne druge"),   # padež / rod — prava pogreška
    ("iako je kasno", "i ako je kasno"),
    ("osumnjičenih", "osumničenih"),                                   # kvačice
    ("u luci Victoria", "u luci Viktorija"),                           # strano ime izvorno (SKILL.md)
    ("pet i šest", "11"),
    ("svi mogli pristupiti", "svi mogli prisustvovati"),
])
def test_razlicito_ostaje_pogreska(a, b):
    assert mi.jednakovrijedno(a) != mi.jednakovrijedno(b)


def test_ocjena_bez_jednakovrijednih():
    r = _reel()
    o = mi.ocijeni_reel(r, {"5": "Broj prisutnih bio je toliki da nisu svi mogli pristupiti sprovodu na Trgu"})
    assert o["pogresaka"] == 1 and o["jednakovrijedno"] == 0  # „Svetog" = „sv."


def _rad_s_citanjima(tmp_path):
    rad = tmp_path / "reel_c"
    (rad / "projekt").mkdir(parents=True)
    rec = "Ljudi su panično vrištali i bježali gazeći jedni druge."
    uz = [{"s": 0.0, "e": 3.0, "misao": 1, "uloga": "pokusaj", "isto_citanje": False, "recenica": rec, "udio": 1.0},
          {"s": 3.5, "e": 6.0, "misao": 1, "uloga": "zadrzi", "isto_citanje": True, "recenica": rec, "t": rec},
          {"s": 6.5, "e": 7.5, "misao": 2, "uloga": "pokusaj", "isto_citanje": True, "recenica": "Zatim tuča.",
           "udio": 0.5},
          {"s": 8.0, "e": 9.0, "misao": 2, "uloga": "zadrzi", "isto_citanje": True, "recenica": "Zatim tuča.",
           "t": "Zatim tuča."}]
    ref = {"uzimanja": uz, "recenice": [{"t": rec, "s": 3.5, "e": 6.0}, {"t": "Zatim tuča.", "s": 8.0, "e": 9.0}]}
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    drugi = "Ljudi su panično vrištali i bježali gazići jedne druge."
    nas = "Ljudi su panično vrištali i bježali gazeći jedne druge. Zatim tuča."
    words = [{"w": w, "s": 0.3 * i, "e": 0.3 * i + 0.2} for i, w in enumerate(drugi.split())]
    words += [{"w": w, "s": 3.6 + 0.3 * i, "e": 3.8 + 0.3 * i} for i, w in enumerate(nas.split()[:9])]
    words += [{"w": "Zatim", "s": 6.6, "e": 7.0}, {"w": "Zatim", "s": 8.1, "e": 8.4}, {"w": "tuča.", "s": 8.5, "e": 8.9}]
    (rad / "projekt" / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False),
                                                     encoding="utf-8")
    (rad / "projekt" / "edit.json").write_text(json.dumps({"odsjecci": [
        {"id": 1, "od": 3.5, "do": 6.0, "tekst": " ".join(nas.split()[:9])},
        {"id": 2, "od": 8.0, "do": 9.0, "tekst": "Zatim tuča."}]}, ensure_ascii=False), encoding="utf-8")
    (rad / "projekt" / "transcript.txt").write_text("   #1 …\n   #2 …\n", encoding="utf-8")
    return rad


def test_druga_citanja_i_citac(tmp_path):
    """Pokušaj iz DRUGE snimke iste rečenice ulazi u `druga_citanja` (iz iste snimke ne). Pogreška koju drugi
    čitač ima jednako („jedne druge") je „drugi isto", a ona koju nema („gazići") je „drugi kao tekst"."""
    s = mi.pripremi([_rad_s_citanjima(tmp_path)])["reel_c"]
    assert s["druga_citanja"] == [{"recenica": 0, "tekst": "Ljudi su panično vrištali i bježali gazići jedne druge.",
                                   "udio": 1.0}]
    assert s["recenice"][1] == "Zatim tuča."
    z, p = mi.citac(s)
    assert z["drugi isto"] == 1 and p["drugi isto"] == ["jedni → jedne"]
    assert z["drugi kao tekst"] == 0 and z["nema"] == 0
    z, p = mi.citac(s, {"1": "Ljudi su panično vrištali i bježali gazili jedni druge."})
    assert p["drugi treće"] == ["gazeći → gazili"]
    o = mi.ocijeni_reel(s)
    assert o["citac"]["drugi isto"] == 1


def test_citac_lazni_pocetak_ne_pokriva_kraj():
    """Lažni početak (udio < 1) ne govori ništa o kraju rečenice — „nema"."""
    r = {"minuta": 0.1, "referenca": "Koze su prvi put pripitomljene prije otprilike deset tisuća godina.",
         "recenice": ["Koze su prvi put pripitomljene prije otprilike deset tisuća godina."],
         "druga_citanja": [{"recenica": 0, "tekst": "Koze su prvi puta pripitomljene", "udio": 0.4}],
         "odsjecci": [{"id": 1, "od": 0, "do": 3, "tekst": "Koze su prvi puta pripitomljene prije otprilike 10.000 godine."}]}
    z, p = mi.citac(r)
    assert p["drugi isto"] == ["put → puta"]
    assert p["nema"] == ["godina → godine"]


def test_dno_mjerenja_na_skupu_143():
    """M11.1d: na skupu #143 dio „pogrešaka" su jednakovrijedni zapisi (13/trinaest, tsunami/cunami, 24,5/24½,
    Šengen/Schengen …). Opus s koracima iz M11.1b: 50 / 45 → 25 / 22 stvarnih; drugi čitač pokriva malo."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    isp = {n: json.loads((FIX / f"ispravci_{n}.json").read_text(encoding="utf-8"))
           for n in ["m11b_opus", "m11b_opus2", "m11b_sonnet"]}
    rez = mi.ocijeni(skup, isp)

    def zb(n, polje):
        return sum(o[n][polje] for o in rez.values())

    assert zb("prije", "pogresaka") == 174 and zb("prije", "jednakovrijedno") == 149  # M11.1g: „Gotove sve su plaže" ×2
    assert (zb("m11b_opus", "jednakovrijedno"), zb("m11b_opus2", "jednakovrijedno")) == (23, 20)
    assert zb("m11b_sonnet", "jednakovrijedno") < zb("m11b_sonnet", "pogresaka")
    for n in ["prije", "m11b_opus"]:
        c = {k: sum(o[n]["citac"][k] for o in rez.values()) for k in ("drugi isto", "drugi kao tekst", "drugi treće", "nema")}
        assert sum(c.values()) >= zb(n, "jednakovrijedno")  # svaka pogreška razvrstana (višak/manjak broji max)
    t = mi.tablica(rez, list(isp))
    assert "Dno mjerenja" in t and "bez jednakovrijednih zapisa" in t and "drugi isto" in t


# --- M11.1h: pravopis (whisper piše po zvuku) i strana imena -------------------------------------------------
@pytest.mark.parametrize("a, b", [
    ("kandže", "kanđe"), ("stražnjim", "stražnim"), ("dvjema", "dvijema"), ("dolasku", "dolazku"),
    ("pretkršćanskom", "predkršćanskom"), ("nijemcima", "njemcima"), ("namijenjeno", "namjenjeno"),
    ("plijen", "pljen"), ("osumnjičenih", "osumničenih"), ("victoria", "viktorija"), ("apia", "apija"),
    ("joga", "yoga"), ("pohutukawa", "pohutukava"), ("sachin", "sačin"), ("središnju", "središnu"),
])
def test_isti_izgovor_je_pravopis(a, b):
    assert mi.je_pravopis(a, b) and mi.je_pravopis(b, a)


@pytest.mark.parametrize("a, b", [
    ("obradu", "obratu"),  # zvučni/bezvučni bez suglasnika iza: krivo čuto, ne pravopis
    ("mnogobrojniji", "mnogobrojni"), ("svrhu", "svrhe"), ("kuća", "kuča"),  # kuča = kvačice, ne pravopis
    ("dundeeju", "dandiju"), ("cesta", "kesta"), ("kuća", "kuća"),
])
def test_drukcija_rijec_nije_pravopis(a, b):
    assert not mi.je_pravopis(a, b)


def test_vrste_broje_pravopis():
    v, _ = mi.vrste("hodaju na dvjema stražnjim nogama", "hodaju na dvijema stražnim nogama")
    assert v["pravopis"] == 2 and v["zamjena"] == 0
    v, _ = mi.vrste("u čast dolasku proljeća", "u čas dolazku proljeća")
    assert v["pravopis"] == 1 and v["zamjena"] == 1


def test_korak7_ima_pravopis_bez_primjera_iz_skupa():
    """M11.1h: podtočka „Spelling" ide u zadatak; njeni primjeri nisu iz mjernog skupa (inače mjerenje laže)."""
    k = mi.korak7()
    assert "**Spelling.**" in k and "never the safe choice" in k
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    tekst = json.dumps(skup, ensure_ascii=False).lower()
    pravopis = next(l for l in k.splitlines() if "**Spelling.**" in l)
    import re
    for primjer in re.findall(r"`([^`]+)`", pravopis):
        for rijec in re.findall(r"\w{4,}", primjer.lower()):
            assert rijec not in tekst, rijec
    assert "osumničenih" not in k  # stari primjer u „Form" bio je whisperov pravopis iz skupa


def test_m11h_pravopis_manje_u_oba_modela():
    """M11.1h: s podtočkom „Spelling" i stranim imenima (po dva nova agenta po modelu) — manje pravopisnih
    pogrešaka i manje stvarnih pogrešaka (bez jednakovrijednih) u oba modela; pokvarenih ne više od M11.1b
    osim dvojbenog „Vichyjevske"."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    nazivi = ["m11b_opus", "m11b_opus2", "m11b_sonnet", "m11b_sonnet2",
              "m11h_opus", "m11h_opus2", "m11h_sonnet", "m11h_sonnet2"]
    isp = {n: json.loads((FIX / f"ispravci_{n}.json").read_text(encoding="utf-8")) for n in nazivi}
    rez = mi.ocijeni(skup, isp)

    def zb(n, polje):
        return sum(o[n][polje] for o in rez.values())

    def pravopis(n):
        return sum(o[n]["vrste"]["pravopis"] for o in rez.values())

    def pokv(n):
        return sum(p["pogresaka"] for o in rez.values() for p in o[n]["promjene"] if p["pogresaka"] > 0)

    assert pravopis("prije") == 17
    assert (pravopis("m11h_opus"), pravopis("m11h_opus2")) == (5, 5)
    for m in ("opus", "sonnet"):
        b, h = (f"m11b_{m}", f"m11b_{m}2"), (f"m11h_{m}", f"m11h_{m}2")
        assert sum(map(lambda n: zb(n, "jednakovrijedno"), h)) < sum(map(lambda n: zb(n, "jednakovrijedno"), b))
        assert sum(map(pravopis, h)) <= sum(map(pravopis, b))
        # Opus +1: „Višijevske" → „Vichyjevske" (FLEURS tekst ima fonetski oblik; pravopis piše izvorno ime +
        # nastavak, kao „Kennedyjev") — posljedica pravila o stranim imenima, dvojbeno, ne pogreška modela
        assert max(map(pokv, h)) <= max(map(pokv, b)) + (1 if m == "opus" else 0)
    vichy = [p for n in ("m11h_opus", "m11h_opus2") for o in rez.values() for p in o[n]["promjene"]
             if p["pogresaka"] > 0 and "Vichy" in p["u"]]
    assert len(vichy) == 2
    assert (zb("m11h_opus", "jednakovrijedno"), zb("m11h_opus2", "jednakovrijedno")) == (21, 19)
    assert "| pravopis |" in mi.tablica(rez, nazivi)


def test_skup_iz_auta_m20():
    """M20.2a: isti reelovi u tišini i u buci auta 10 dB (run 49700150424, 0.99.56, Parakeet kao drugi slušatelj):
    prije Claudea buka udvostruči pogrešne riječi; Claude u oba vidi oznake `[Parakeet: …]`."""
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka"
    prije = {}
    for k in ("tisina", "buka"):
        skup = json.loads((fix / f"skup_{k}.json").read_text(encoding="utf-8"))
        assert len(skup) == 5
        assert all("[Parakeet:" in r["transcript_txt"] for r in skup.values())
        prije[k] = sum(o["prije"]["pogresaka"] for o in mi.ocijeni(skup, {}).values())
    assert prije == {"tisina": 167, "buka": 361}


# --- M20.2b: razredi pogrešaka nakon Claudea, Parakeet iz oznaka ------------------------------------------------

def _reel_pk():
    return {"minuta": 0.5,
            "referenca": "Nakon nesreće Gibson je prevezen u bolnicu, no ubrzo je umro.",
            "odsjecci": [{"id": 7, "od": 0, "do": 3, "tekst": "Nakon nesreće Gibson je privezan u"},
                         {"id": 8, "od": 3, "do": 5, "tekst": "no uprso je umrao."}],
            "transcript_txt": "   #7   00:00.00-00:03.00  Nakon nesreće Gibson je privezan u   [Parakeet: „privezan” → „prevezen”]\n"
                              " X #6   00:00.00-00:01.00  Nakon   [Parakeet: „Nakon” → „Nako”]\n"
                              "   #8   00:03.00-00:05.00  no uprso je umrao.   [nesigurno: no]   "
                              "[Parakeet: „u no uprso” → „u bolnicu no ubrzo”]\n"}


def test_oznake_parakeeta_i_njegov_tekst():
    r = _reel_pk()
    oz = mi.oznake_parakeeta(r)
    assert oz[7] == [("privezan", "prevezen")] and 6 in oz   # i izbačeni redak ima oznaku (ne ide u tekst)
    tok, nadeno, sve = mi.parakeet_tokeni(r)
    # oznaka #8 počinje zadnjom riječi #7 („u”) — traži se od početka svog odsječka pa dalje; ne nađe se
    assert sve == 2 and nadeno == 1
    assert "prevezen" in tok and "uprso" in tok
    r["transcript_txt"] = r["transcript_txt"].replace("„u no uprso”", "„no uprso”").replace("„u bolnicu no ubrzo”",
                                                                                             "„bolnicu no ubrzo”")
    tok, nadeno, sve = mi.parakeet_tokeni(r)
    assert (nadeno, sve) == (2, 2)
    assert tok == mi.jednakovrijedno("Nakon nesreće Gibson je prevezen u bolnicu no ubrzo je umrao")


def test_razredi_reel_parakeet_stupci():
    r = _reel_pk()
    r["transcript_txt"] = r["transcript_txt"].replace("„u no uprso”", "„no uprso”").replace("„u bolnicu no ubrzo”",
                                                                                             "„bolnicu no ubrzo”")
    prije = mi.razredi_reel(r)["zbroj"]
    assert prije["zamjena"]["Parakeet točno"] == 2          # privezan, uprso
    assert prije["ispušteno"]["Parakeet točno"] == 1        # bolnicu: whisper ispustio, Parakeet čuo
    assert prije["zamjena"]["oba motora krivo isto"] == 1   # umrao: Parakeet bez oznake = isto
    # Claude uzme Parakeetove riječi, a „umrao” ostavi
    x = mi.razredi_reel(r, {"7": "Nakon nesreće Gibson je prevezen u", "8": "bolnicu, no ubrzo je umrao."})
    assert sum(sum(d.values()) for d in x["zbroj"].values()) == 1
    assert x["zbroj"]["zamjena"]["oba motora krivo isto"] == 1
    # Claude pokvari točnu riječ
    y = mi.razredi_reel(r, {"7": "Nakon nesreća Gibson je prevezen u"})
    assert y["zbroj"]["pokvareno"]["oba motora krivo isto"] + y["zbroj"]["pokvareno"]["Parakeet točno"] == 1


def test_pokusaj_u_titlu_naspram_izmisljenog():
    ref = mi.jednakovrijedno("koze su prvi puta pripitomljene prije otprilike deset tisuća godina")
    assert mi._ponavlja_govor(mi.jednakovrijedno("koze su prvi puta"), ref)
    assert not mi._ponavlja_govor(mi.jednakovrijedno("hvala što pratite kanal"), ref)
    assert not mi._ponavlja_govor(["koze"], ref)   # jedna riječ: ne zna se
    r = {"minuta": 0.2, "referenca": "Koze su prvi puta pripitomljene prije otprilike deset tisuća godina.",
         "odsjecci": [{"id": 1, "od": 0, "do": 2, "tekst": "Koze su prvi puta"},
                      {"id": 2, "od": 2, "do": 6, "tekst": "Koze su prvi puta pripitomljene prije otprilike 10.000 godina. Hvala što pratite kanal."}],
         "transcript_txt": ""}
    z = mi.razredi_reel(r)["zbroj"]
    assert sum(z["pokušaj u titlu"].values()) == 4
    assert sum(z["izmišljeno"].values()) == 4


def test_m20_2b_opus_u_tisini_i_u_buci():
    """M20.2b: dva zasebna Opus agenta po skupu, korak 7 doslovno (0.99.56 paket, run 49700150424). Tišina
    16,6 → 4,4 / 4,5 pogrešnih / min, buka 35,9 → 11,5 / 12,0; u buci nakon Claudea najveći razred je ponovljeni
    pokušaj ostao u titlu (posao montaže, M20.3), a Parakeetovo točno nije ostalo nijednom u zamjenama."""
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka"
    out = {}
    for k in ("tisina", "buka"):
        skup = json.loads((fix / f"skup_{k}.json").read_text(encoding="utf-8"))
        isp = {f"opus{i}": json.loads((fix / f"ispravci_{k}_opus{i}.json").read_text(encoding="utf-8"))
               for i in (1, 2)}
        rez = mi.ocijeni(skup, isp)
        out[k] = [sum(o[s]["pogresaka"] for o in rez.values()) for s in ("prije", "opus1", "opus2")]
        rz = mi.razredi(skup, isp)
        for s in ("opus1", "opus2"):
            st = rz["stanja"][s]
            assert st["zbroj"]["zamjena"]["Parakeet točno"] == 0
            assert st["zbroj"]["pokvareno"]["Parakeet točno"] + st["zbroj"]["pokvareno"]["Parakeet drukčije krivo"] \
                + st["zbroj"]["pokvareno"]["oba motora krivo isto"] <= 2
            if k == "buka":
                najveci = max(st["zbroj"], key=lambda v: sum(st["zbroj"][v].values()))
                assert najveci in ("pokušaj u titlu", "zamjena")
                assert sum(st["zbroj"]["pokušaj u titlu"].values()) == 30
        assert "## Razredi pogrešaka" in mi.tablica_razreda(rz)
    assert out == {"tisina": [167, 44, 45], "buka": [361, 116, 121]}


def test_m20_3c_opus_nakon_pokusaja_u_buci():
    """M20.3c: M20.2b ponovljen nakon M20.3 (paket runa 49920462302 = `fixtures/pokusaji_buka`, plan 0.99.61; dva
    nova zasebna Opus agenta po skupu). Buka nakon Claudea 116 / 121 → 95 / 97 pogrešnih riječi (9,4 / 9,6 / min),
    ponovljeni pokušaj u titlu 30 → 5 riječi; tišina ista (45 / 44). Najveći razred u buci sada je zamjena gdje su
    oba motora krivo isto — Claude bez zvuka tu nema odgovor, a Parakeetovo točno opet nije ostalo nijednom."""
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka" / "m20_3c"
    out = {}
    for k in ("tisina", "buka"):
        skup = json.loads((fix / f"skup_{k}.json").read_text(encoding="utf-8"))
        assert len(skup) == 5
        isp = {f"opus{i}": json.loads((fix / f"ispravci_{k}_opus{i}.json").read_text(encoding="utf-8"))
               for i in (1, 2)}
        rez = mi.ocijeni(skup, isp)
        out[k] = [sum(o[s]["pogresaka"] for o in rez.values()) for s in ("prije", "opus1", "opus2")]
        rz = mi.razredi(skup, isp)
        for s in ("opus1", "opus2"):
            z = rz["stanja"][s]["zbroj"]
            assert z["zamjena"]["Parakeet točno"] == 0
            assert sum(z["pokvareno"].values()) <= 3
            if k == "buka":
                assert sum(z["pokušaj u titlu"].values()) == 5  # M20.2b: 30
                najveci = max(z, key=lambda v: sum(z[v].values()))
                assert najveci == "zamjena"
                assert z["zamjena"]["oba motora krivo isto"] > z["zamjena"]["Parakeet drukčije krivo"]
    assert out == {"tisina": [163, 45, 44], "buka": [341, 95, 97]}


def test_ocijeni_cli_razredi(tmp_path):
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka"
    j = tmp_path / "o.json"
    mi.main(["ocijeni", str(fix / "skup_buka.json"), "--ispravci", f"opus1={fix / 'ispravci_buka_opus1.json'}",
             "--razredi", "--json", str(j)])
    d = json.loads(j.read_text(encoding="utf-8"))
    assert set(d) == {"reelovi", "razredi"}
    assert d["razredi"]["stanja"]["opus1"]["oznake"] == [173, 174]


def test_m21_1b4_opus_nakon_ciscenja_u_buci():
    """M21.1b4: titl iz auta nakon Claudea s 0.99.63 (DPDFNet2 + 50 % izvornog; paket runa 50074174734, dva nova
    zasebna Opus agenta). Buka prije Claudea 341 → 273, nakon Claudea 95 / 97 → 79 / 63 pogrešnih riječi
    (jednakovrijedno 6,6 / 6,8 → 4,9 / 3,5 / min); pokušaja u titlu 0. Razred „oba motora krivo isto” u zamjenama
    pao je s 3,4–4,3 / min (M20.3c) na ~1,4 / min — to je ono što bi treći slušatelj (M21.2) još mogao popraviti."""
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka" / "m21_1b3"
    skup = json.loads((fix / "skup_buka.json").read_text(encoding="utf-8"))
    assert len(skup) == 5
    isp = {f"opus{i}": json.loads((fix / f"ispravci_buka_opus{i}.json").read_text(encoding="utf-8")) for i in (1, 2)}
    rez = mi.ocijeni(skup, isp)
    assert [sum(o[s]["pogresaka"] for o in rez.values()) for s in ("prije", "opus1", "opus2")] == [273, 79, 63]
    rz = mi.razredi(skup, isp)
    minuta = rz["minuta"]
    assert 10.0 < minuta < 10.2
    for s in ("opus1", "opus2"):
        z = rz["stanja"][s]["zbroj"]
        assert sum(z["pokušaj u titlu"].values()) == 0                  # M20.3c: 5
        assert sum(z["pokvareno"].values()) <= 3
        assert z["zamjena"]["oba motora krivo isto"] / minuta < 2.0       # M20.3c: 3,4–4,3 / min
        assert rz["stanja"][s]["u_minuti"] < 5.0                          # jednakovrijedno; M20.3c 6,6 / 6,8


def test_m21_1b4_paket_je_skup(tmp_path, monkeypatch):
    """Paket iz loga runa 50074174734 → uvoz → plan → pripremi daje točno skup u repozitoriju (plan.py kao kad je
    skup napravljen: bez pokušaja iz riječi drugog slušatelja, M22.2b — s njima reel_reel4 izgubi „glavlji”)."""
    import mjerenje_pokusaja as mp
    monkeypatch.setenv("SHOFE_DRUGI_POKUSAJI", "0")
    fix = Path(__file__).parent / "fixtures" / "ispravak_buka" / "m21_1b3"
    mp.uvoz(str(fix / "paket_buka.json.gz"), str(tmp_path))
    radovi = sorted(str(d) for d in tmp_path.iterdir() if d.is_dir())
    assert len(radovi) == 5
    for r in radovi:
        mp.ponovi_plan(r, ispis=lambda *a, **k: None)
    skup = json.loads((fix / "skup_buka.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(mi.pripremi(radovi), ensure_ascii=False)) == skup
