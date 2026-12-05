"""M7.5b4c2: imena iz rječnika nakon Parakeetove transkripcije (Parakeet nema upit kao whisper).

rjecnik.popravi_imena: riječ (ili 2–3 riječi) dovoljno slična imenu iz rječnika postaje to ime, a hrvatski
padežni nastavak iz transkripta ostaje („Fertelmesu" → „Fertelmešu"). Oprez: obične riječi se ne diraju
(„kutija", „marka", „Mirko"), ni samo veliko slovo. Mjerenje (`motori`): imena iz reference kao rječnik.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402
import rjecnik  # noqa: E402

POJMOVI = ["Marko Fertelmeš", "Kutina", "SF klima", "Sunčani put", "Sunčano AJMO!", "Sunčana Baraka",
           "Sunčani4M", "klima uređaj", "inverter", "dizalica topline"]


def _w(tekst, p=0.9):
    return [{"w": x, "s": float(i), "e": i + 0.6, "p": p} for i, x in enumerate(tekst.split())]


def _popravi(tekst, pojmovi=POJMOVI):
    words, zamjene = rjecnik.popravi_imena(_w(tekst), pojmovi)
    return " ".join(w["w"] for w in words), [(z["iz"], z["u"]) for z in zamjene]


@pytest.mark.parametrize("ulaz, izlaz", [
    ("Bok, ja sam Marko Fertelmes.", "Bok, ja sam Marko Fertelmeš."),          # kvačica
    ("pozdrav gospodinu Fertelmesu, hvala", "pozdrav gospodinu Fertelmešu, hvala"),   # padež, samo prezime
    ("s Fertelmežom", "s Fertelmešom"),                                         # krivo čuto slovo + nastavak
    ("to je Fertel meš", "to je Fertelmeš"),                                    # rastavljeno
    ("podcast sunčani4m i Sunčani 4M", "podcast Sunčani4M i Sunčani4M"),        # posebno pisanje, spojeno
    ("sunčano ajmo", "Sunčano AJMO"),
    ("servis sf klima uređaja", "servis SF klima uređaja"),                   # kratko, ali posebno pisanje
    ("iz Kotine", "iz Kutine"),                                                # 6 slova: 1 krivo dopušteno
    ("Kotina. Iz Kotine", "Kotina. Iz Kutine"),        # krivo slovo na početku rečenice: veliko slovo ništa ne znači
])
def test_ispravlja_imena_s_nastavkom(ulaz, izlaz):
    assert _popravi(ulaz)[0] == izlaz


@pytest.mark.parametrize("tekst", [
    "u Kutini i kutiji",                 # „Kutini" je već točno, „kutija" nije ime (malo slovo)
    "Kutija je tu. Kutiju nosi",         # veliko slovo na početku rečenice nije znak imena
    "marka je dobra",                    # samo veliko slovo: ne nagađaj ime
    "Mirko i Marku",                     # drugo ime (kratko: bez krivih slova) / točan padež
    "Sunčanoj Baraki i Barakama",        # padeži višerječnog imena su točni
    "sunčani dan i Sunčanog puta",       # „Sunčani put" nije ime koje se mijenja po samom velikom slovu
    "klima uređaja i invertera",         # pojmovi bez velikog slova se ne diraju (padeži)
    "Marto i Merko",                     # 5 slova osnove: nijedno krivo slovo nije dopušteno
])
def test_ne_dira_obicne_rijeci(tekst):
    assert _popravi(tekst) == (tekst, [])


# M7.5b4c2b: strana imena koja Parakeet piše po izgovoru (iz mjerenja na FLEURS-u, „Imena i dalje krivo")
STRANA = ["Chandra Shekhar Solanki", "Badya", "Bumthang", "Casablanca", "Mitchell Gourley", "Lee Hsien Loong",
          "Sundarbans", "Wong Kan Seng", "Sepulveda Boulevard", "Christchurch", "Philadelphia", "Washington",
          "Thomas", "Sheffield", "Taipei", "Marko Fertelmeš", "Kutina"]


@pytest.mark.parametrize("ulaz, izlaz", [
    ("inspektor Chandra Šekar Solanki je", "inspektor Chandra Shekhar Solanki je"),   # š = sh, kh = k
    ("inspektor Chandra Sheker Solanki je", "inspektor Chandra Shekhar Solanki je"),  # + jedan krivi glas
    ("sela Badja i Buntang", "sela Badya i Bumthang"),                                 # y = j; th = t, m ~ n
    ("grad Kazablanka i u Kazablanki", "grad Casablanca i u Casablanci"),             # c ispred a = k; padež
    ("Kazablanka je grad.", "Casablanca je grad."),               # dugo ime: i na početku rečenice
    ("u Kaza blanka gradu", "u Casablanca gradu"),                                     # rastavljeno
    ("skijaš Michael Gourley je", "skijaš Mitchell Gourley je"),                       # tch ~ ch, ll = l
    ("premijer Li Xian Long kaže", "premijer Lee Xian Loong kaže"),                    # oo = o; ee = i (M7.5b4c2c)
    ("Sundarban je šuma.", "Sundarbans je šuma."),                # dugo ime, 1 glas: i na početku rečenice
    ("šuma sundarban je", "šuma sundarban je"),                   # … ali nikad malim slovom („bulevar")
    ("Fertelmešovu kuću i Sundarbanski tigar", "Fertelmešovu kuću i Sundarbanski tigar"),   # izvedenice
    ("grad Vašington i Filadelfija", "grad Washington i Philadelphia"),               # w = v, ph = f
    ("iz Krajstčerča", "iz Krajstčerča"),                         # predaleko: ne nagađa
    # malo slovo se ne mijenja ni kroz „spojeno": ime ne smije progutati susjednu riječ („i")
    ("Chandra šekar Solanki i Mitchell", "Chandra šekar Solanki i Mitchell"),
])
def test_ispravlja_strana_imena_po_izgovoru(ulaz, izlaz):
    assert _popravi(ulaz, STRANA)[0] == izlaz


# običan hrvatski tekst (riječi blizu stranih imena po izgovoru: li, kan, von, toma, šef, kutija, badem…)
HRVATSKI = """Je li to tako? Ne znam je li došao. Kan je vladar u staroj Aziji, a von je njemački predlog.
Toma je otišao u šumu po drva. Šef je rekao da sutra radimo. Kutija je stajala na stolu kraj prozora.
Badem i lješnjak su zdravi. Bum, pala je knjiga. Long je engleska riječ. Lijepo je, li-li-li pjeva ptica.
Michaela nema, otišao je kući. Sunčani dani dolaze u svibnju kad se klima uređaji servisiraju.
Marko i Mirko su otišli u Kutinu po inverter. Kazalište je bilo puno, a kazališna sezona tek počinje.
Sundarbanski tigrovi žive u mangrovama. Vašingtonski dogovor potpisan je davno. Fertelmešovu kuću znam.
Badija je otok kraj Korčule. Šekari su stari kovani novci. Tomas je pisao pjesme. Taj pei je bio vruć.
Sepulveda je prezime, a bulevar je široka ulica. Krist je rođen u Betlehemu. Šefica je stigla rano.
Kandidat je završio šesnaesti. Lijevo pa desno, onda ravno do kraja ulice. Sela su daleko od grada.
Na planinskim prijevojima treba razmotriti mogućnost snijega i leda. Policija je došla na vrijeme.
Inspektor je rekao da su optuženi došli na sud. Premijer je dočekao goste u palači.
Gurali su auto do servisa. Vonjalo je na dim. Mičel je, kažu, nadimak. Lee je izgovorio kao li."""


def test_strana_imena_ne_diraju_hrvatski_tekst():
    """Usporedba po izgovoru ne smije pretvoriti nijednu običnu riječ u ime iz rječnika — ni malim slovima."""
    for tekst in (HRVATSKI, HRVATSKI.lower()):
        tekst = " ".join(tekst.split())
        novo, zamjene = _popravi(tekst, STRANA)
        assert zamjene == [], zamjene


def test_zasto_ne():
    assert rjecnik.zasto_ne("Shekhar", "Šekar") is None
    assert rjecnik.zasto_ne("Shekhar", "šekar") == "malo slovo"
    assert rjecnik.zasto_ne("Shekhar", "Šekar", pocetak=True) == "početak rečenice"
    assert rjecnik.zasto_ne("Sundarbans", "Sundarban", pocetak=True) is None       # dugo ime
    assert rjecnik.zasto_ne("Sundarbans", "sundarban") == "malo slovo"
    assert rjecnik.zasto_ne("Sundarbans", "Sundarbanski") == "izvedenica"
    assert rjecnik.zasto_ne("Hsien", "Xian") == "prvi glas"
    assert rjecnik.zasto_ne("Gourley", "Gurri").startswith("predaleko (")
    assert rjecnik.izgovor("shekhar") == {"sekar"} and rjecnik.izgovor("loong") == {"lung", "long"}
    assert rjecnik.izgovor("mitchell") == {"micel"} and rjecnik.izgovor("casablanca") == {"kasablanka"}
    assert rjecnik.razlika("badya", "badja") == 0 and rjecnik.razlika("kutina", "kutija") == 1


def test_vremena_i_interpunkcija():
    words = [{"w": "„Fertel", "s": 1.0, "e": 1.4, "p": 0.7}, {"w": "meš“,", "s": 1.4, "e": 2.0, "p": 0.5},
             {"w": "Fertelmesa", "s": 3.0, "e": 3.5, "p": 0.6, "gov": 1}]
    novo, zamjene = rjecnik.popravi_imena(words, ["Marko Fertelmeš"])
    assert [w["w"] for w in novo] == ["„Fertelmeš“,", "Fertelmeša"]
    assert novo[0]["s"] == 1.0 and novo[0]["e"] == 2.0 and novo[0]["p"] == 0.5     # spojeno: cijelo vrijeme
    assert novo[1] == {"w": "Fertelmeša", "s": 3.0, "e": 3.5, "p": 0.6, "gov": 1}   # ostala polja ostaju
    assert words[0]["w"] == "„Fertel"                                               # ulaz nepromijenjen
    assert zamjene[0] == {"s": 1.0, "iz": "Fertel meš", "u": "Fertelmeš", "pojam": "Fertelmeš"}


def test_rijec_razdvojena_na_dvije():
    novo, z = rjecnik.popravi_imena(_w("Suncanabaraka je"), ["Sunčana Baraka"])
    assert [w["w"] for w in novo] == ["Sunčana", "Baraka", "je"] and len(z) == 1
    assert novo[0]["s"] == 0.0 and novo[1]["e"] == 0.6 and novo[0]["e"] == novo[1]["s"]


def test_dopusteno_po_duljini():
    assert [rjecnik.dopusteno(n) for n in (4, 5, 6, 8, 9, 12, 13)] == [0, 0, 1, 1, 2, 2, 3]
    assert rjecnik.je_ime("Kutina") and rjecnik.je_ime("4M") and not rjecnik.je_ime("klima uređaj")
    assert rjecnik.posebno_pisanje("Sunčano AJMO!") and rjecnik.posebno_pisanje("Sunčani4M")
    assert not rjecnik.posebno_pisanje("Marko Fertelmeš")
    assert rjecnik.pojmovi_iz_upita("Kutina, Sunčani4M, SF klima.") == ["Kutina", "Sunčani4M", "SF klima"]


def test_zadani_rjecnik_ne_dira_obican_tekst():
    """Osnovni rjecnik.txt na običnom hrvatskom tekstu (FLEURS-u slično) ne smije ništa mijenjati."""
    tekst = ("Kutija je stajala na stolu, a marka automobila bila je nepoznata. Sunčani dani dolaze u svibnju, "
             "kad se klima uređaji servisiraju. Marko i Mirko su otišli u Kutinu po inverter. Ferrari je brz.")
    assert _popravi(tekst, rjecnik.base_terms()) == (tekst, [])


# --------------------------------------------------------------------------- cijeli transcribe.py

def _pokreni(tmp_path, *dodatno):
    pytest.importorskip("onnx_asr")
    import test_parakeet as tp
    modeli = tmp_path / "modeli"
    tp._lazni_fp32(modeli / parakeet.MAPA_FP32)
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(tp.LAZNI_VAD, encoding="utf-8")
    proj = tp._projekt(tmp_path)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_VAD_LOG=str(tmp_path / "vad.json"), PYTHONUTF8="1",
               SHOFE_PODACI=str(tmp_path / "podaci"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--niti", "2", *dodatno],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return r, json.loads((proj / "transcript.json").read_text(encoding="utf-8"))


def test_transcribe_parakeet_imena_iz_upita(tmp_path):
    """int8 put s lažnim sherpa-onnx („Dobar dan." u svakom dijelu): ime iz --prompt se ispravi u transkriptu,
    --bez-rjecnika ostavi tekst modela."""
    import test_parakeet as tp
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(tp.LAZNI_VAD, encoding="utf-8")
    (lazni / "sherpa_onnx.py").write_text(tp.LAZNI_SHERPA, encoding="utf-8")
    modeli = tmp_path / "modeli"
    (modeli / parakeet.TAR).mkdir(parents=True)
    for ime in parakeet.DATOTEKE:
        (modeli / parakeet.TAR / ime).write_text("x")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_LOG=str(tmp_path / "sherpa.json"),
               LAZNI_VAD_LOG=str(tmp_path / "vad.json"), PYTHONUTF8="1", SHOFE_PODACI=str(tmp_path / "podaci"))

    def pokreni(mapa, *dodatno):
        proj = tp._projekt(mapa)
        r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                            "--pk-kvant", "int8", "--niti", "2", *dodatno],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        return r, json.loads((proj / "transcript.json").read_text(encoding="utf-8"))

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    r, t = pokreni(tmp_path / "a", "--prompt", "Dóbar, klima uređaj, Sunčani4M.")
    assert [w["w"] for w in t["words"]] == ["Dóbar", "dan.", "Dóbar", "dan."]
    rj = t["obrada"]["rjecnik"]
    assert rj["izvor"] == "prompt" and rj["imena"] == 2 and rj["zamjena"] == 2   # „klima uređaj" nije ime
    assert rj["zamjene"][0]["iz"] == "Dobar" and rj["zamjene"][0]["u"] == "Dóbar"
    assert "Rječnik: 2 imena ispravljeno po sličnosti (Dobar → Dóbar" in r.stdout
    _, bez = pokreni(tmp_path / "b", "--prompt", "Dóbar", "--bez-rjecnika")
    assert [w["w"] for w in bez["words"]] == ["Dobar", "dan.", "Dobar", "dan."] and bez["obrada"]["rjecnik"] is None


def test_transcribe_parakeet_zadani_rjecnik(tmp_path):
    _, t = _pokreni(tmp_path)
    rj = t["obrada"]["rjecnik"]
    assert rj["izvor"] == "rjecnik" and rj["imena"] == len([p for p in rjecnik.base_terms() if rjecnik.je_ime(p)])


# --------------------------------------------------------------------------- mjerenje

REC = [{"t": "Jučer je Marko Fertelmeš došao u Kutinu s kolegom.", "s": 0.0, "e": 5.0},
       {"t": "Sjedinjene Američke Države imaju pedeset saveznih država.", "s": 6.0, "e": 11.0}]


def _words(tekst, od, do):
    toks = tekst.split()
    d = (do - od) / len(toks)
    return [{"w": w, "s": round(od + k * d, 3), "e": round(od + (k + 0.9) * d, 3)} for k, w in enumerate(toks)]


def test_imena_iz_reference_i_ocjena_zamjena():
    assert mj.imena_iz_reference(REC) == ["Marko Fertelmeš", "Kutinu", "Američke Države"]
    assert mj.argumenti("skupno-rjecnik", cpu={"proizvodjac": "AMD"}, imena=["A B", "C"]) == \
        ["--nacin", "skupno", "--prompt", "A B, C."]
    assert "skupno-rjecnik" in mj.POKUSI and "skupno-rjecnik" not in mj.NACINI
    assert mj.argumenti("parakeet-bez-rjecnika") == ["--motor", "parakeet", "--bez-rjecnika"]
    z = mj.ocijeni_zamjene(REC, [{"s": 1.0, "iz": "Fertelmes", "u": "Fertelmeš"},
                                 {"s": 7.0, "iz": "Države", "u": "Dražen"},
                                 {"s": 7.0, "iz": "x", "u": "y"}])
    assert (z["popravljeno"], z["pokvareno"], z["neodluceno"]) == (1, 1, 1) and z["pokvareni"] == ["Države → Dražen"]


def test_izmjeri_rjecnik(tmp_path, monkeypatch):
    govor = tmp_path / "govor"
    govor.mkdir()
    (govor / "referenca.json").write_text(json.dumps({"trajanje": 12.0, "recenice": REC}), encoding="utf-8")
    (govor / mj.TEKSTOVI_DATOTEKA).write_text(json.dumps([r["t"] for r in REC] + [
        "Kutija je u Kutini.", "Marka i Marko Fertelmeš su tu."], ensure_ascii=False), encoding="utf-8")
    pozvano = {}

    def lazna(proj, model, nacin):
        pozvano[nacin] = json.loads((Path(proj) / mj.IMENA_DATOTEKA).read_text(encoding="utf-8"))
        t1 = REC[0]["t"].replace("Fertelmeš", "Fertelmes").replace("Kutinu", "Kotinu")
        if nacin == "skupno-rjecnik":
            t1 = REC[0]["t"]
        words = _words(t1, 0.0, 5.0) + _words(REC[1]["t"], 6.0, 11.0)
        ob = {"brzina": 2.0 if nacin.startswith("skupno") else 8.0, "sekundi": 10}
        if nacin == "parakeet":
            ob["dijelovi_modela_popis"] = [[0.0, 5.0, None, 0.9], [6.0, 11.0, None, 0.9]]
            ob["rjecnik"] = {"izvor": "rjecnik", "imena": 7, "zamjena": 0, "zamjene": []}
        return {"words": words, "obrada": ob}, 11.0, 2.0

    monkeypatch.setattr(mj, "napravi_projekt", lambda g, p: p)
    (tmp_path / "rad").mkdir()
    rez = mj.izmjeri(govor, tmp_path / "rad", nacini=["skupno", "parakeet", "skupno-rjecnik"], transkribiraj=lazna,
                     ispis=lambda *a, **k: None)
    assert pozvano["parakeet"] == mj.imena_iz_reference(REC)
    n = rez["nacini"]
    assert n["parakeet+imena"]["izvedeno"] == "parakeet" and n["skupno+imena"]["izvedeno"] == "skupno"
    # „Fertelmes" → „Fertelmeš" (kvačica), „Kotinu" → „Kutinu" (krivo slovo, ime usred rečenice)
    assert n["parakeet+imena"]["zamjene"]["broj"] == 2 and n["parakeet+imena"]["zamjene"]["popravljeno"] == 2
    assert n["parakeet+imena"]["wer"] < n["parakeet"]["wer"]
    im = lambda k: n[k]["vrste"]["po_vrsti"]["imena"]["pogresaka"]   # noqa: E731
    assert (im("parakeet"), im("parakeet+imena"), im("skupno-rjecnik")) == (2, 0, 0)
    rj = rez["rjecnik"]
    assert [p["poslije"] for p in rj["parovi"]] == ["parakeet+imena", "skupno-rjecnik", "skupno+imena"]
    assert rj["zadani_rjecnik"]["zamjena"] == 0 and rj["parakeet_prema_whisperu_s_imenima"] == 0
    assert rez["presuda"]["ok"]
    t = mj.tablica(rez)
    assert "#### Rječnik imena (M7.5b4c2): 3 imena" in t
    assert "| parakeet → parakeet+imena | nakon transkripcije |" in t and "2 (2 / 0 / 0)" in t
    assert "Zadani rječnik (rjecnik.txt, 7 imena) na ovoj snimci promijenio je 0 riječi" in t
    assert n["parakeet"]["vrste"]["imena_krivo"] == ["fertelmeš → fertelmes", "kutinu → kotinu"]
    assert n["parakeet+imena"]["vrste"]["imena_krivo"] == []
    # M7.5b4c2b: razlozi (ništa krivo ne ostaje) i lažne zamjene na točnom tekstu (0, i malim slovima)
    assert rj["razlozi"] == {"parakeet+imena": [], "skupno+imena": []}
    assert rj["lazne"]["recenica"] == 4 and rj["lazne"]["napisano"]["zamjena"] == 0
    assert rj["lazne"]["mala_slova"]["zamjena"] == 0
    assert "**Lažne zamjene na točnom tekstu** (svih 4 rečenica FLEURS hr testa, 3 imena u rječniku; mora " \
           "biti 0): kako je napisano 0, sve malim slovima 0" in t


def test_razlozi_imena_i_lazne_zamjene():
    """M7.5b4c2b: mjerenje kaže zašto ime nije ispravljeno i broji lažne zamjene na točnom tekstu."""
    rec = [{"t": "Inspektor Chandra Shekhar Solanki i Mitchell Gourley su došli.", "s": 0.0, "e": 6.0},
           {"t": "Šuma Sundarbans je velika, a Hsien Loong premijer.", "s": 7.0, "e": 12.0}]
    imena = mj.imena_iz_reference(rec)
    t = "Inspektor Chandra šekar Solanki i Michael Gurri su došli. Šuma Sundarbanski je velika, a Xian premijer."
    words, _ = rjecnik.popravi_imena(_words(t, 0.0, 12.0), imena)
    r = {x["ref"]: (x["hyp"], x["razlog"]) for x in mj.razlozi_imena(rec, words, imena)}
    assert r["Shekhar"] == ("šekar", "malo slovo")
    assert r["Gourley"][1].startswith("predaleko (") and r["Loong"] == ("Xian", "prvi glas")
    assert r["Hsien"] == (None, "ispušteno") and r["Sundarbans"][1] == "izvedenica"
    assert "Mitchell" not in r                                    # Michael → Mitchell (izgovor) je ispravljeno
    lz = mj.lazne_zamjene([HRVATSKI.replace("\n", " ")], STRANA)
    assert lz["napisano"]["zamjena"] == 0 and lz["mala_slova"]["zamjena"] == 0 and lz["imena"] == len(STRANA)
    lz = mj.lazne_zamjene(["Grad Kutija je lijep."], ["Kutina"])          # veliko slovo usred rečenice
    assert lz["napisano"] == {"zamjena": 1, "samo_velika": 0, "primjeri": ["Kutija → Kutina"]}
    assert lz["mala_slova"]["zamjena"] == 0
    lz = mj.lazne_zamjene(["Vijest TMZ portala."], ["TMZ"])                 # kratica malim slovom: samo veliko slovo
    assert lz["mala_slova"] == {"zamjena": 0, "samo_velika": 1, "primjeri": []}


# lažne zamjene koje je mjerenje (#111, cijeli FLEURS hr test, točan tekst) našlo prvim prolazom
LAZNE_FLEURS = ["Francuskom", "Južnoj Africi", "Mjesecu IT", "Jakar Bumthang", "II", "Zemljina", "Znanstvenici"]


@pytest.mark.parametrize("tekst", [
    "Otišao je u Francusku, a Francuske gradove zna.",   # pojam je u drugom padežu: riječ je već točna
    "Ima je i izvan Afrike.",                              # + sibilarizacija (Africi ↔ Afrike)
    "Znanstvenike to zanima.",
    "Na Mjesecu je tiho.",                                 # ime bez zadnje riječi nije krivo ime
    "Sela Jakar/Bumthang su daleko.",                      # već točno, samo s kosom crtom
    "Papa Ivan Pavao I je bio tu.",                        # kratko: bez izgovora („I" ~ „II")
    "Po zemlji na kraju.",                                 # spajanje malih slova („zemlji na" ≠ „Zemljina")
])
def test_ne_dira_tocan_tekst_fleurs(tekst):
    assert _popravi(tekst, LAZNE_FLEURS) == (tekst, [])


def test_visrejecni_pojam_uskladi_padez():
    assert _popravi("u Južno Africi", LAZNE_FLEURS)[0] == "u Južnoj Africi"


# M7.5b4c2c: kratka imena (< 4 slova) po izgovoru — samo posve isti glavni izgovor i obje riječi ≥ 2 slova
KRATKA = ["Lee", "Kan", "Wong", "II", "Seng", "Li Peng"]


@pytest.mark.parametrize("ulaz, izlaz", [
    ("premijer Li je rekao", "premijer Lee je rekao"),                         # ee = i
    ("zamjenik von Cann seng", "zamjenik von Kan seng"),                       # c ispred a = k, nn = n
    ("dočekao ga je Li.", "dočekao ga je Lee."),
])
def test_kratka_imena_po_izgovoru(ulaz, izlaz):
    assert _popravi(ulaz, KRATKA)[0] == izlaz


@pytest.mark.parametrize("tekst", [
    "Li je rekao da dolazi.",              # početak rečenice: veliko slovo ništa ne znači
    "je li to tako i kan je vladar",       # malim slovom nikad
    "Na Le Mansu je utrka.",               # „Le" ≁ „Lee" (samo ee = i, ne ee = e)
    "Papa Ivan Pavao I je bio tu.",        # jedno slovo: „I" ≁ „II"
    "raketa koju je Von Braun gradio",     # „Von" ≁ „Wong" (ng): predaleko
    "sa Cannom i Lijem",                   # kratka osnova s nastavkom: ne nagađa
])
def test_kratka_imena_ne_diraju_ostalo(tekst):
    assert _popravi(tekst, KRATKA) == (tekst, [])


def test_kratka_imena_hrvatski_tekst():
    for tekst in (HRVATSKI, HRVATSKI.lower()):
        assert _popravi(" ".join(tekst.split()), KRATKA + STRANA)[1] == []


def test_razlika_kratke_rijeci():
    assert rjecnik.razlika("li", "lee") == 0 and rjecnik.razlika("cann", "kan") == 0
    assert rjecnik.razlika("i", "ii") == 1 and rjecnik.razlika("le", "lee") == 1
    assert rjecnik.glavni_izgovor("lee") == "li" and rjecnik.glavni_izgovor("cann") == "kan"
    assert rjecnik.zasto_ne("Kan", "Cann") is None and rjecnik.zasto_ne("Lee", "Li") is None
    assert rjecnik.zasto_ne("Wong", "Von").startswith("predaleko (")


VISERJECNA = ["Lee Hsien Loong", "Wong Kan Seng", "Sunčano AJMO!", "SF klima", "Marko Fertelmeš"]


@pytest.mark.parametrize("ulaz, izlaz", [
    # #120 (motori): „Lee" / „Kan" su u rječniku samo kao dio višerječnog imena čiji je ostatak model čuo drukčije
    ("premijer Li Xian Long kaže", "premijer Lee Xian Loong kaže"),
    ("zamjenik premijera von Cann seng nak", "zamjenik premijera von Kan seng nak"),
    ("ajmo, idemo. Ajmo! A Li je", "ajmo, idemo. Ajmo! A Lee je"),       # „AJMO" nije kratko ime: „ajmo" ostaje
    ("Wong je stigao, a Kan isto", "Wong je stigao, a Kan isto"),
])
def test_kratka_rijec_visejecnog_imena(ulaz, izlaz):
    assert _popravi(ulaz, VISERJECNA)[0] == izlaz


def test_kratke_rijeci_visejecnih_imena_ne_diraju_hrvatski_tekst():
    for tekst in (HRVATSKI, HRVATSKI.lower()):
        assert _popravi(" ".join(tekst.split()), VISERJECNA + STRANA + POJMOVI)[1] == []
