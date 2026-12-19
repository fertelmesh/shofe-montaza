"""M23.4a: stilsko ponavljanje kraja rečenice na početku iduće (anadiploza) nije ponovljeni pokušaj (plan.py).

M23.3: na snimci Sabora plan.py je „… nego o najmu stana. Najam stana je …” pretvorio u „nego Najam stana je …”
(„najmu stana.” izbačeno kao pokušaj) — u buci i u tišini. Zapisnik ima oba.
"""
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "tests"
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import plan  # noqa: E402

FIX = HERE / "fixtures"
SABOR = FIX / "isjecci_sabor" / "paket_sabor.json.gz"
SABOR_BUKA = FIX / "isjecci_sabor_buka" / "paket_sabor_buka10.json.gz"


def rijeci(tekst, korak=0.35, stanke=None, g=None):
    out, t = [], 0.0
    for k, w in enumerate(tekst.split()):
        t += (stanke or {}).get(k, 0.0)
        d = {"w": w, "s": round(t, 3), "e": round(t + korak - 0.05, 3), "p": 0.9}
        if g:
            d["g"] = g
        out.append(d)
        t += korak
    return out


def _izbaceno(words):
    return [" ".join(words[k]["w"] for k in range(i, j)) for i, j in plan.find_retakes(words)]


# --- pravilo na kratkim primjerima ---------------------------------------------------------------------------

def test_anadiploza_nije_pokusaj():
    w = rijeci("normalnije bi bilo da se misli o kupovini stana nego o najmu stana. "
               "Najam stana je nešto što cijeli život plaćate.")
    assert _izbaceno(w) == []
    w = rijeci("replicirao bih na vaš stav najma stanova. Najam stanova je OK i ovo stoji.")
    assert _izbaceno(w) == []


def test_pravi_pokusaj_i_dalje():
    # isti oblik („Najam stana." / „Najam stana je") — govornik je zapeo i krenuo ispočetka
    w = rijeci("Mislim da je to dobro. Najam stana. Najam stana je nešto što cijeli život plaćate.")
    assert _izbaceno(w) == ["Najam stana."]
    # pokušaj počne kao nova rečenica (riječ prije je kraj rečenice): nije anadiploza ni u drugom obliku
    w = rijeci("To je istina. Najmu stana. Najam stana je nešto što plaćate.")
    assert _izbaceno(w) == ["Najmu stana."]
    # pokušaj usred rečenice, ali ne završi rečenicu („nije platio, nije platio …”)
    w = rijeci("Naprimjer, čovjek nije platio, nije platio ovaj dvjesto kuna poreza.")
    assert _izbaceno(w) == ["nije platio,"]


def test_isti_oblik_usred_recenice_ostaje_pokusaj():
    """„… čovjek nije platio. Nije platio ovaj …” — ista riječ, točka samo od whispera → i dalje pokušaj."""
    w = rijeci("Naprimjer, čovjek nije platio. Nije platio ovaj dvjesto kuna poreza.")
    assert _izbaceno(w) == ["nije platio."]


def test_dulji_od_tri_rijeci_ostaje_pokusaj():
    """Cijela rečenica izgovorena dvaput (FLEURS reelovi): whisper je spoji s prethodnom zarezom, pokušaj završi
    točkom — to je pravi pokušaj, ne anadiploza."""
    w = rijeci("sa svjetlucavim grafikonom, izložbe zgrada koje čine panoramu grada. "
               "Izložba zgrada koje čine panoramu grada usporediva je sa grafikonom.")
    assert _izbaceno(w) == ["izložbe zgrada koje čine panoramu grada."]


def test_duga_stanka_ili_drugi_govornik():
    tekst = "misli o kupovini stana nego o najmu stana. Najam stana je nešto što plaćate."
    # stanka > 0,5 s prije „najmu”: govornik je stao i krenuo iznova
    w = rijeci(tekst, stanke={6: 0.8})
    assert _izbaceno(w) == ["najmu stana."]
    assert not plan.anadiploza(w, None, 6, 8)
    # bez stanke: anadiploza
    w = rijeci(tekst)
    assert plan.anadiploza(w, None, 6, 8)
    # rubovi: prva riječ snimke, prazan raspon
    assert not plan.anadiploza(w, None, 0, 2)
    assert not plan.anadiploza(w, None, 6, 6)
    assert not plan.anadiploza(w, None, 6, len(w))


def test_kraj_recenice_s_navodnikom():
    assert plan._kraj_recenice("stana.”") and plan._kraj_recenice("stana?") and plan._kraj_recenice("stana…")
    assert not plan._kraj_recenice("stana,") and not plan._kraj_recenice("stana")


# --- pravi transkripti ----------------------------------------------------------------------------------------

def _words(paket):
    d = next(iter(json.loads(gzip.decompress(paket.read_bytes())).values()))
    return [{"w": w, "s": s, "e": e, "p": p} for w, s, e, p in d["words"]]


def test_sabor_tisina():
    """Sabor (ParlaSpeech, tišina): dva mjesta anadiploze više nisu pokušaji, pet pravih pokušaja ostaje."""
    w = _words(SABOR)
    iz = _izbaceno(w)
    assert len(iz) == 5
    assert "najmu stana." not in iz and "najma stanova." not in iz
    assert {"nije platio,", "petsto ljudi,", "ni ovaj", "utvrđuje se", "u sustavu,"} == set(iz)


def test_sabor_buka():
    w = _words(SABOR_BUKA)
    iz = _izbaceno(w)
    assert "najmu stana." not in iz
    assert {"petsto ljudi,", "utvrđuje se"} <= set(iz) and len(iz) == 3


def _sva_mjesta():
    """Svi popisi riječi u paketima tests/fixtures (whisper i drugi slušatelj)."""
    def nadji(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("words", "drugi") and isinstance(v, list) and v and isinstance(v[0], (list, dict)):
                    yield v
                else:
                    yield from nadji(v)
        elif isinstance(o, list) and len(o) < 200:
            for v in o:
                yield from nadji(v)
    for f in sorted(FIX.rglob("*.json.gz")):
        try:
            d = json.loads(gzip.decompress(f.read_bytes()))
        except (OSError, ValueError):
            continue
        for v in nadji(d):
            w = [{"w": x[0], "s": x[1], "e": x[2]} if isinstance(x, list) else x for x in v]
            w = [x for x in w if isinstance(x, dict) and "w" in x]
            if len(w) >= 20:
                yield f, w


def test_na_svim_paketima_samo_tri_mjesta():
    """Na svim paketima (reelovi iz auta M20–M22, naredbe, ispravak, Sabor) anadiploza je samo na tri mjesta
    Sabora — nijedan pravi pokušaj (s referencom u paketima pokušaja) nije time vraćen."""
    nadjeno = []
    for f, w in _sva_mjesta():
        n = [plan.norm_word(x["w"]) for x in w]
        stari = []
        # pokušaji kao prije M23.4a: isti find_retakes bez provjere anadiploze
        orig = plan.anadiploza
        try:
            plan.anadiploza = lambda *a, **k: False
            stari = plan.find_retakes(w)
        finally:
            plan.anadiploza = orig
        novi = plan.find_retakes(w)
        for i, j in set(stari) - set(novi):
            assert plan.anadiploza(w, n, i, j)
            nadjeno.append((f.parent.name, " ".join(x["w"] for x in w[i:j])))
        assert set(novi) <= set(stari)
    assert sorted(set(nadjeno)) == [("isjecci_sabor", "najma stanova."), ("isjecci_sabor", "najmu stana."),
                                    ("isjecci_sabor_buka", "najmu stana.")]


# --- plan.py: odsječak ostaje, titl je cijela rečenica ---------------------------------------------------------

def test_plan_py_sabor_odsjecak_ostaje(tmp_path):
    import mjerenje_isjecaka as MI
    r = MI.uvoz(SABOR_BUKA, tmp_path)[0]
    env = dict(os.environ, SHOFE_POLUGLASOVI="0")
    subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(r / "projekt"), "--bez-poluglasova"],
                   check=True, capture_output=True, env=env, cwd=str(tmp_path))
    edit = json.loads((r / "projekt" / "edit.json").read_text(encoding="utf-8"))
    seg = [s for s in edit["odsjecci"] if "najmu" in s["tekst"]]
    assert seg and all(s["zadrzi"] for s in seg)
    assert not any("najmu" in s["tekst"] for s in edit["odsjecci"] if not s["zadrzi"])
    # ostali pravi pokušaji iste snimke i dalje izbačeni
    x = [s["tekst"] for s in edit["odsjecci"] if "ponovljeno" in (s.get("napomena") or "")]
    assert any("petsto ljudi" in t for t in x) and any("utvrđuje se" in t for t in x)


def test_skill_md():
    t = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "M23.4a" in t and "najmu stana" in t
