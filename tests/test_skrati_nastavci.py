"""M16.2e: „skrati na N sekundi" — rečenica koja bez prethodne nema smisla („Nalazi se na otoku Upolu…" bez „Apia je
glavni grad Samoe.") i priča od više misli. Alat sam prepozna više nastavaka (Zatim, Nakon toga, zamjenica 3. lica,
„Ima i…", „… također …"), Claude ostalo označi (`--nastavak 8`, `--zajedno 11-13`, `--samostalno 10` kad je
automatski `^` kriv). Ocjena „skrati" broji viseće nastavke (druga rečenica FLEURS retka bez prve).
Bez interneta i bez whispera (plan.py, uredi.py i render.build_cuts su pravi)."""
import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_naredbi as mn  # noqa: E402
import sadrzaj  # noqa: E402
import skrati as sk  # noqa: E402

FIX = TESTS / "fixtures" / "naredbe"
PAKETI = [FIX / "paket_pokusaji170.json.gz", FIX / "paket_pokusaji175.json.gz"]
NAREDBE = FIX / "naredbe_skrati.json"
ENV = dict(os.environ, PYTHONUTF8="1")


def mk(texts, gap=0.3):
    words, t = [], 0.0
    for txt in texts:
        for tok in txt.split():
            words.append({"w": tok, "s": t, "e": t + 0.4})
            t += 0.45
        t += gap
    return words


def misli_iz(texts, gap=1.0):
    words = mk(texts, gap)
    misli, lanci = sk.build_thoughts(words, list(range(len(words))), 0.0)
    assert len(misli) == len(texts)
    return words, misli, lanci


# --- 1. alat sam: koje rečenice počinju kao nastavak ------------------------------------------------------------

@pytest.mark.parametrize("prva,druga,nastavak", [
    ("Oluja je počela u pet.", "Zatim je pala tuča.", True),
    ("Oluja je počela u pet.", "Nakon toga su svi otišli kući.", True),
    ("Sve su plaže pješčane.", "Na njima je sigurno kupati se.", True),
    ("Pogledali smo Dunlapa.", "Njegovi radovi su poznati.", True),
    ("Finska je sjajna destinacija.", "Ima i tisuću otoka na jezerima.", True),
    ("Apia je glavni grad Samoe.", "Grad također ima luku.", True),
    ("Apia je glavni grad Samoe.", "Velika piramida u Gizi još postoji.", False),
    ("Apia je glavni grad Samoe.", "Mačke i psi žive dugo.", False),       # „i" iza imenice nije „također"
    ("Uvod je gotov.", "Drugo, filter. Čistite ga svaki mjesec.", False),   # „ga" u drugoj rečenici misli
])
def test_nastavlja(prva, druga, nastavak):
    words, misli, lanci = misli_iz([prva, druga])
    assert (lanci == [[0, 1]]) is nastavak, (prva, druga, sk.nastavlja(words, misli[1].idx))


# --- 2. Claudeove veze -------------------------------------------------------------------------------------------

PRICA = ["Apia je glavni grad Samoe.", "Nalazi se na otoku Upolu.", "Velika piramida u Gizi još postoji.",
         "Oluja je počela u pet sati.", "Kiša je padala satima.", "Ljudi su bježali kućama.", "Kraj priče je ovdje."]


def test_povezi_nastavak_zajedno_samostalno():
    words, misli, lanci = misli_iz(PRICA)
    assert lanci == [[k] for k in range(7)]  # bez Claudea alat ne zna da #2 visi o #1
    l2 = sk.povezi(misli, lanci, nastavci={2}, zajedno=[(4, 6)])
    assert l2 == [[0, 1], [2], [3, 4, 5], [6]]
    assert sk._rezovi(misli, l2[0]) == [0, 1, 2]          # Apia smije sama, „Nalazi se…" ne
    assert sk._rezovi(misli, l2[2]) == [0, 3]             # priča: sve ili ništa
    words, misli, lanci = misli_iz(["Gimnastika ima izjavu.", "Ovo nije zbogom.", "Kraj je ovdje."])
    assert lanci == [[0, 1], [2]]                         # „Ovo" → automatski ^
    assert sk.povezi(misli, lanci, samostalno={2}) == [[0], [1], [2]]


def test_choose_postuje_nastavak_i_zajedno():
    words, misli, lanci = misli_iz(PRICA)
    # „Nalazi se…" i sredina priče važni, početci nevažni: bez veza ostanu bez početka
    oc = {1: 2, 2: 5, 3: 3, 4: 2, 5: 5, 6: 2, 7: 3}
    sk.score(misli, words, ocjene=oc)
    budget = misli[1].trajanje + misli[4].trajanje + misli[2].trajanje + 0.2
    keep = sk.choose(misli, lanci, budget)
    assert {1, 4} <= keep and 0 not in keep and 3 not in keep
    l2 = sk.povezi(misli, lanci, nastavci={2}, zajedno=[(4, 6)])
    keep = sk.choose(misli, l2, budget)
    assert not (1 in keep and 0 not in keep)
    assert len({3, 4, 5} & keep) in (0, 3)
    # obavezna misao u priči povuče cijelu priču
    misli[4].obavezno = True
    keep = sk.choose(misli, l2, sum(m.trajanje for m in misli[3:6]) + 0.5)
    assert {3, 4, 5} <= keep


def test_choose_svojstva_nasumicno():
    """3000 nasumičnih ocjena, --nebitno, --obavezno, --nastavak, --zajedno i proračuna: zadržano je uvijek početak
    lanca, nikad rez unutar --zajedno, nebitno nikad ne ostaje (agent je prijavio „^ nije poštovan" — ne ponavlja
    se: bila je druga `skrati` naredba na već skraćenom videu, gdje prethodna misao više nije bila u videu)."""
    rnd = random.Random(7)
    tekstovi = [f"Rečenica broj {k} ima {'nekoliko ' * (k % 4)}riječi." for k in range(14)]
    tekstovi[3] = "A ovo nastavlja prethodnu."
    tekstovi[8] = "Zatim je bilo drugačije."
    words = mk(tekstovi, 1.0)
    for _ in range(3000):
        misli, lanci = sk.build_thoughts(words, list(range(len(words))), 0.1)
        n = len(misli)
        neb = set(rnd.sample(range(1, n + 1), rnd.choice([0, 0, 1, 2])))
        ob = set(rnd.sample(range(1, n + 1), rnd.choice([0, 0, 1]))) - neb
        zaj = []
        if rnd.random() < 0.5:
            a = rnd.randint(1, n - 1)
            zaj = [(a, min(n, a + rnd.randint(1, 3)))]
        sk.score(misli, words, ocjene={k: rnd.randint(1, 5) for k in range(1, n + 1)}, obavezno=ob, nebitno=neb)
        lanci = sk.povezi(misli, lanci, set(rnd.sample(range(2, n + 1), rnd.choice([0, 1, 3]))), zaj)
        keep = sk.choose(misli, lanci, rnd.uniform(5, 40))
        if keep is None:
            continue
        for lanac in lanci:
            js = [j for j, k in enumerate(lanac) if k in keep]
            assert js == list(range(len(js)))
            assert len(js) in sk._rezovi(misli, lanac)
        assert not any(misli[k].zadnje >= 2 and not misli[k].obavezno for k in keep)
        assert all(k in keep for k, m in enumerate(misli) if m.obavezno)


def test_parse_greske():
    assert sk.parse_nastavci(["8,12", "#15-16"], 20) == {8, 12, 15, 16}
    assert sk.parse_zajedno(["7-9", "12-13"], 20) == [(7, 9), (12, 13)]
    assert sk.parse_samostalno(["10"], 20) == {10}
    for f, arg in ((sk.parse_nastavci, ["1"]), (sk.parse_nastavci, ["21"]), (sk.parse_zajedno, ["7"]),
                   (sk.parse_zajedno, ["9-7"]), (sk.parse_nastavci, ["osam"])):
        with pytest.raises(sadrzaj.Greska):
            f(arg, 20)


# --- 3. na pravom govoru ----------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def radovi(tmp_path_factory):
    return mn._radovi(",".join(str(p) for p in PAKETI), tmp_path_factory.mktemp("rad_m16g"))


@pytest.fixture(scope="module")
def nar():
    return mn._naredbe_dat(NAREDBE)


def _uredi(proj, *argv, ok=True):
    p = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), *argv], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=ENV)
    if ok:
        assert p.returncode == 0, p.stdout + p.stderr
    return p


def test_cli_nastavak_zajedno(radovi, tmp_path):
    """Reel 170:4 („Apia je glavni grad Samoe." / „Nalazi se na otoku Upolu…"): bez veze „skrati za 15" ostavi
    „Nalazi se…" bez Apije; s `--nastavak` ne. `--proba` pokaže „=" uz --zajedno; „za" u naslovu."""
    proj = tmp_path / "p"
    shutil.copytree(radovi["pokusaji170:reel_reel4"] / "projekt", proj, ignore=shutil.ignore_patterns("povijest*"))
    out = _uredi(proj, "skrati", "za", "15", "--proba").stdout
    assert out.startswith("Skrati za 00:15.00 (na ")
    red = {ln.split()[1] if ln.startswith(" X ") else ln.split()[0]: ln for ln in out.splitlines() if "#" in ln[:6]}
    apia = next(k for k, ln in red.items() if "je glavni grad Samoe" in ln)
    nalazi = next(k for k, ln in red.items() if "Nalazi se na otoku" in ln)
    assert int(nalazi[1:]) == int(apia[1:]) + 1
    assert red[apia].startswith(" X ") and not red[nalazi].startswith(" X ")  # viseći bez Claudea
    out = _uredi(proj, "skrati", "za", "15", "--proba", "--nastavak", nalazi[1:]).stdout
    ln = next(x for x in out.splitlines() if "Nalazi se na otoku" in x)
    assert "^" in ln[:10]
    lnA = next(x for x in out.splitlines() if "je glavni grad Samoe" in x)
    assert not (lnA.startswith(" X ") and not ln.startswith(" X "))
    out = _uredi(proj, "skrati", "za", "15", "--proba", "--zajedno", f"{apia[1:]}-{nalazi[1:]}").stdout
    assert "=" in next(x for x in out.splitlines() if "Nalazi se na otoku" in x)[:10]
    p = _uredi(proj, "skrati", "60", "--nastavak", "1", ok=False)
    assert p.returncode != 0 and "#1 nema prethodnu" in p.stdout + p.stderr
    p = _uredi(proj, "skrati", "60", "--nastavak", "3", "--samostalno", "3", ok=False)
    assert p.returncode != 0 and "--samostalno" in p.stdout + p.stderr


def test_savrseni_s_nastavcima_bez_visecih(radovi, nar, tmp_path):
    """Savršeni čitatelj (zna i koje rečenice su jedan FLEURS redak → `--nastavak`): 24 / 24 i 0 visećih."""
    rez = mn.ocijeni_agenta(radovi, nar, mn.savrseni_citatelj(radovi, nar, tmp_path))
    assert [r["id"] for r in rez if not r["pogodjeno"]] == []
    assert sum(len(r.get("viseci") or ()) for r in rez) == 0


def test_alat_manje_visecih(radovi, nar, tmp_path):
    """Sam alat (bez Claudea): 0.99.22 ostavio je 19 visećih nastavaka u 24 naredbe, s novim prepoznavanjem
    (Zatim, zamjenica, „Ima i…") 15. Ostalo traži razumijevanje („Zemlja tisuću jezera.", „Nalazi se…")."""
    rez = mn.ocijeni_agenta(radovi, nar, mn.savrseni_citatelj(radovi, nar, tmp_path, samo_alat=True))
    vis = [x for r in rez for x in r.get("viseci") or ()]
    assert len(vis) <= 15
    assert not any("Zatim je počela padati" in x or "Na njima je sigurno" in x or "Ima i tisuću" in x for x in vis)


def test_ocjena_hvata_viseci_nastavak(radovi, nar, tmp_path):
    """`makni` „Apia je glavni grad Samoe." (prva rečenica retka) → viseci_nastavak; makni cijeli redak → ne."""
    n = next(x for x in nar if x["reel"] == "pokusaji170:reel_reel4" and x.get("n"))
    proj = tmp_path / "p"
    shutil.copytree(radovi[n["reel"]] / "projekt", proj, ignore=shutil.ignore_patterns("povijest*"))
    ref = json.loads((radovi[n["reel"]] / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    prije = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    T = ref["trajanje"]
    _uredi(proj, "makni", "--od", "Apije je glavni", "--do", "grad Samoe.")
    e1 = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    vis = mn.viseci_nastavci(ref, words, mn.mp.zadrzani_rasponi(words, prije, T), mn.mp.zadrzani_rasponi(words, e1, T))
    assert vis and vis[0][1].startswith("Nalazi se")
    _uredi(proj, "makni", "--od", "Nalazi se na", "--cijele-recenice")
    e2 = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert mn.viseci_nastavci(ref, words, mn.mp.zadrzani_rasponi(words, prije, T), mn.mp.zadrzani_rasponi(words, e2, T)) == []


@pytest.mark.parametrize("agent", ["opus4", "sonnet4"])
def test_agenti_s_nastavcima(radovi, nar, agent):
    """Zasebni Claude sa skillom 0.99.23 (Opus 5.5, Sonnet 5.5): 24 / 24 i 0 visećih nastavaka, samo naredbom
    `skrati` (+ --nastavak / --zajedno). Na 0.99.22 strože: Opus 24, Sonnet 22 (2 viseća)."""
    sp = mn.ucitaj_spremljeno(FIX / f"agent_m16g_{agent}.json.gz")
    assert sp.get("prije") and len(sp["mape"]) == 24
    rez = mn.ocijeni_agenta(radovi, nar, sp)
    assert [r["id"] for r in rez if not r["pogodjeno"]] == []
    assert sum(len(r.get("viseci") or ()) for r in rez) == 0
    rucno = [x for e in sp["mape"].values() for x in e.get("izrezi") or []
             if not str(x.get("naredba")).startswith("skrati")]
    assert rucno == []
