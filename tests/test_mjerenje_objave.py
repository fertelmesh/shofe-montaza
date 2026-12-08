"""M13.1a: tekstovi za objavu na pravom govoru (isječci dema M12) — mjerenje po pravilima i provjera citata u objava.py.

Četiri zasebna agenta (2 × Opus 5.5, 2 × Sonnet 5.5) dobila su samo `mjerenje_objave.py agent` (kopija skilla +
projekt s pravim titlom triju isječaka + ZADATAK.md „Napiši tekstove za objavu") i radila „Texts for posting";
njihov objava.json je u tests/fixtures/objava/tekstovi_m13a_*.json."""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures" / "objava"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_objave as M  # noqa: E402
import objava as O  # noqa: E402
from sadrzaj import tokens  # noqa: E402

AGENTI = ("m13a_opus1", "m13a_opus2", "m13a_sonnet1", "m13a_sonnet2")


@pytest.fixture(scope="module")
def kontekst():
    return M.load(M.KONTEKST)


def tekstovi(ime):
    return M.load(FIX / f"tekstovi_{ime}.json")


DOBRO_K4 = {
    "instagram": {"opis": "Kad nogomet, dio našeg identiteta, postane sinonim za korupciju ⚽\n\nGovor o istrazi u "
                          "FIFA-i i spornim radnjama u Hrvatskom nogometnom savezu: „Vratimo nogomet onima koji ga "
                          "igraju.”\n\nSlažeš li se? Napiši u komentar.",
                  "hashtagovi": ["#nogomet", "#korupcija", "#hns"]},
    "tiktok": {"opis": "Je li nogomet postao sinonim za korupciju? FIFA, UEFA i HNS u jednom govoru.",
               "hashtagovi": ["#nogomet", "#fifa", "#korupcija"]},
    "youtube": {"naslov": "Korupcija u nogometu: FIFA, UEFA i HNS", "opis": "Isječak govora o istrazi u FIFA-i.",
                "hashtagovi": ["#nogomet", "#shorts"]},
}


def k4(kontekst):
    return next(c for c in kontekst["isjecci"] if c["id"] == "K4")


def ocijeni_k4(kontekst, mreze):
    return M.ocijeni_isjecak({"mreze": mreze}, k4(kontekst))


# ---------------------------------------------------------------- kontekst (pravi titl dema M12)
def test_kontekst_tri_isjecka_s_pravim_titlom(kontekst):
    assert [c["id"] for c in kontekst["isjecci"]] == ["K4", "K3", "K9"]
    tekst = {c["id"]: M._srt_tekst(c["srt"]) for c in kontekst["isjecci"]}
    # Claudeov korak 7 (ispravci_demo_m12) je u titlu
    assert "FIFA-i" in tekst["K4"] and "neodvojivi" in tekst["K4"] and "Hrvatskom nogometnom savezu" in tekst["K4"]
    assert "skuhana u stranim kuhinjama" in tekst["K3"]
    assert "kriminalca može uhvatiti kad troši" in tekst["K9"]
    for c in kontekst["isjecci"]:
        assert 20 <= c["render"]["trajanje"] <= 60
        assert c["render"]["oblik"] == "1080x1920"
        assert c["naslov"] and c["hook"] and c["razlog"]
    assert "Europskom parlamentu" in kontekst["marko"]


def test_projekt_bez_videa_objava_daje_tri_mreze(tmp_path, kontekst, monkeypatch):
    proj = M.napravi_projekt(kontekst, tmp_path / M.PROJ)
    env = dict(os.environ, SHOFE_PODACI=str(tmp_path / "podaci"))
    r = subprocess.run([sys.executable, str(SCRIPTS / "objava.py"), str(proj), "isjecci"], capture_output=True,
                       text=True, encoding="utf-8", env=env)
    assert r.returncode == 1, r.stdout + r.stderr   # tekstovi još fale
    d = M.load(proj / "objava.json")
    assert set(d["videi"]) == {"K4", "K3", "K9"}
    for k, e in d["videi"].items():
        assert e["format"] == "9:16"          # iz render.oblik (prazan .mp4)
        assert e["mreze_popis"] == ["instagram", "tiktok", "youtube"]
        assert e["govor"] == M._srt_tekst(next(c for c in kontekst["isjecci"] if c["id"] == k)["srt"])


def test_agentova_mapa(tmp_path):
    mapa = M.agent(tmp_path / "ag")
    z = (mapa / "ZADATAK.md").read_text(encoding="utf-8")
    assert "Napiši tekstove za objavu" in z and "SHOFE_PODACI=" in z and "Europskom parlamentu" in z
    assert (mapa / "shofe-montaza" / "SKILL.md").exists() and (mapa / "podaci").is_dir()
    assert not (mapa / "shofe-montaza" / "models").exists()
    assert len(list((mapa / M.PROJ / "isjecci").glob("*.srt"))) == 3


def test_spremi(tmp_path, kontekst):
    mapa = tmp_path / "ag"
    proj = M.napravi_projekt(kontekst, mapa / M.PROJ)
    M.save(proj / "objava.json", {"serija": None, "videi": {"K4": {"govor": "x", "mreze": DOBRO_K4}}})
    out = M.spremi(mapa, "proba", "Opus", izlaz=tmp_path / "t.json")
    d = M.load(out)
    assert d["model"] == "Opus" and d["videi"]["K4"]["mreze"] == DOBRO_K4 and "govor" not in d["videi"]["K4"]


# ---------------------------------------------------------------- pravila
def test_dobar_tekst_prolazi(kontekst):
    z = ocijeni_k4(kontekst, DOBRO_K4)
    assert z["objavljivo"], z["razlozi"]
    assert z["poziv"]


@pytest.mark.parametrize("promjena, ocekivano", [
    (("instagram", "opis", "Tuzno je sto je nogomet postao sinonim za korupciju.\n\nSlažeš li se?"), "bez kvačica"),
    (("tiktok", "opis", "Što o korupciji u nogometu kaže Plenković? FIFA i HNS."), "Plenković"),
    (("instagram", "opis", "Nogomet i korupcija\n\nIstraga u FIFA-i. Napiši u komentar."), "prvi redak"),
    (("youtube", "naslov", "Korupcija u nogometu od 2015."), "broj 2015"),
    (("instagram", "opis", "Nogomet ⚽\n\n„Vratimo nogomet igračima i navijačima.”\n\nNapiši u komentar."), "citat"),
    (("tiktok", "hashtagovi", ["#a", "#b", "#c", "#d", "#e", "#f"]), "najviše 5"),
    (("youtube", "naslov", ""), "fali youtube.naslov"),
])
def test_los_tekst_pada(kontekst, promjena, ocekivano):
    mreze = copy.deepcopy(DOBRO_K4)
    m, polje, vrijednost = promjena
    mreze[m][polje] = vrijednost
    z = ocijeni_k4(kontekst, mreze)
    assert not z["objavljivo"]
    assert any(ocekivano in r for r in z["razlozi"]), z["razlozi"]


def test_kratice_i_imena():
    poznato = "u našem Hrvatskom nogometnom savezu. Dugo je Bosna i Hercegovina bila protektorat. FIFA-i"
    assert M.je_kratica("HNS", poznato) and M.je_kratica("BiH", poznato)
    assert not M.je_kratica("EPP", poznato) and not M.je_kratica("Hrvatski", poznato)
    # rečenica iza navodnika počinje velikim slovom — nije ime
    assert M.imena("„Vratimo nogomet.” Poruka s govornice. FIFA, HNS i BiH.", poznato) == []
    assert M.imena("Govor o HDZ-u i Plenkoviću", poznato) == ["HDZ", "Plenkoviću"]
    assert M.imena("#nogomet #FifaGate", poznato) == ["Gate"]


def test_kvacice():
    gov = "Tužno je što takav sport postaje sinonim za korupciju."
    assert M.kvacice("Tuzno je sto je sport sinonim za korupciju", gov) == ["Tuzno → tužno", "sto → što"]
    assert M.kvacice("Tužno je što je sport korupcija", gov) == []


# ---------------------------------------------------------------- agenti (shofe 0.99.5)
def test_agenti_po_pravilima_3_od_3(kontekst):
    for ime in AGENTI:
        r = M.ocijeni(tekstovi(ime), kontekst)
        assert r["isjecaka"] == 3
        assert r["objavljivo"] == 3, (ime, [z["razlozi"] for z in r["isjecci"]])
        assert r["poziv"] == 3, ime
        for z in r["isjecci"]:
            assert z["prvi_redak"] <= O.PRVI_REDAK and 0 < z["yt_naslov"] <= O.YT_NASLOV_VIDLJIVO
            assert all(3 <= n <= 5 for m, n in z["hashtagova"].items() if m != "youtube"), (ime, z)


def test_agenti_citati_doslovni(kontekst):
    """Svi citati koje su agenti napisali u navodnicima doslovno su iz titla."""
    nadeno = 0
    for ime in AGENTI:
        for c in kontekst["isjecci"]:
            gov = tokens(M._srt_tekst(c["srt"]))
            for n in tekstovi(ime)["videi"][c["id"]]["mreze"].values():
                for cit in O.citati((n.get("naslov") or "") + "\n" + n.get("opis", "")):
                    nadeno += 1
                    assert O.citat_u_govoru(cit, gov), (ime, cit)
    assert nadeno >= 3


def test_nedostaje_isjecak(kontekst):
    t = tekstovi("m13a_opus1")
    t = {"videi": {k: v for k, v in t["videi"].items() if k != "K9"}}
    r = M.ocijeni(t, kontekst)
    assert r["objavljivo"] == 2 and r["isjecci"][2]["razlozi"] == ["nema tekstova"]


def test_tablica(kontekst):
    rez = [M.ocijeni(tekstovi(i), kontekst) | {"ime": i} for i in AGENTI]
    t = M.tablica(rez)
    assert t.count("| 3 / 3 |") >= 4 and "m13a_sonnet2" in t


def test_cli_ocijeni(capsys):
    assert M.main(["ocijeni", str(FIX / "tekstovi_m13a_opus1.json")]) == 0
    assert "po pravilima 3 / 3 ✅" in capsys.readouterr().out


# ---------------------------------------------------------------- objava.py: citati (0.99.6)
GOVOR = "Vratimo nogomet onima koji ga igraju i onima koji u igri uživaju. Dobro je što istraga kreće."


@pytest.mark.parametrize("tekst, citata, doslovno", [
    ("„Vratimo nogomet onima koji ga igraju.”", 1, True),
    ("„Vratimo nogomet … onima koji u igri uživaju“", 1, True),
    ("\"dobro je sto istraga\" (bez kvačica i velikih slova)", 1, True),
    ("“Vratimo nogomet navijačima”", 1, False),
    ("»Nogomet vratimo onima«", 1, False),
    ("„skuhana” i „Dayton” nisu citati", 0, None),
])
def test_citati(tekst, citata, doslovno):
    c = O.citati(tekst)
    assert len(c) == citata
    if citata:
        assert O.citat_u_govoru(c[0], tokens(GOVOR)) is doslovno


def _e(opis, govor=GOVOR):
    return {"govor": govor, "mreze_popis": ["instagram"],
            "mreze": {"instagram": {"opis": opis, "hashtagovi": ["#a", "#b", "#c"]}}}


def test_provjeri_upozori_na_citat():
    _, gr, up = O.provjeri(_e("Nogomet ⚽\n\n„Vratimo nogomet igračima.”\n\nSlažeš li se?"), None)
    assert not gr and any("citat „Vratimo nogomet igračima.” nije doslovno" in u for u in up)
    _, _, up = O.provjeri(_e("Nogomet ⚽\n\n„Vratimo nogomet onima koji ga igraju.”\n\nSlažeš li se?"), None)
    assert not any("citat" in u for u in up)


def test_epizoda_s_pocetkom_govora_ne_provjerava_citate():
    gov = GOVOR + " … (početak; cijeli govor: reel_v1.srt ili transcript.txt)"
    _, _, up = O.provjeri(_e("„Ovo je rečeno kasnije u epizodi.”", gov), None)
    assert not any("citat" in u for u in up)


def test_cli_objava_upozori_na_citat(tmp_path, kontekst):
    proj = M.napravi_projekt(kontekst, tmp_path / M.PROJ)
    env = dict(os.environ, SHOFE_PODACI=str(tmp_path / "podaci"))
    cmd = [sys.executable, str(SCRIPTS / "objava.py"), str(proj), "K4"]
    subprocess.run(cmd, capture_output=True, env=env)
    d = M.load(proj / "objava.json")
    mreze = copy.deepcopy(DOBRO_K4)
    mreze["instagram"]["opis"] = mreze["instagram"]["opis"].replace("onima koji ga igraju", "navijačima")
    d["videi"]["K4"]["mreze"] = mreze
    M.save(proj / "objava.json", d)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    assert "nije doslovno iz videa" in r.stdout + r.stderr
    d["videi"]["K4"]["mreze"] = DOBRO_K4
    M.save(proj / "objava.json", d)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nije doslovno" not in r.stdout
