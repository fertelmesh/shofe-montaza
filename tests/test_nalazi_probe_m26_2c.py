"""M26.2c: četiri nalaza probe „montiraj ovo” (M26.2b) — upozorenje na zum uz prijelaz, prednost spoja dvaju
klipova, `doctor.py --popravi` samo ono što nedostaje, naglašena riječ u svojoj boji i dok se izgovara."""
import importlib.metadata
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import doctor  # noqa: E402
import efekti  # noqa: E402
import predlozi  # noqa: E402
import prijelazi  # noqa: E402
import render  # noqa: E402


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert (r.returncode == 0) == ok, f"{script}:\n{r.stdout}\n{r.stderr}"
    return r.stdout


def ucitaj(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    import make_predlozi as M
    return M.make_projekt(tmp_path_factory.mktemp("nalazi čž"), SCRIPTS)


@pytest.fixture()
def cist(projekt):
    """Isti projekt, uvijek s početnim edit.json."""
    pocetni = (projekt / "edit.json").read_text(encoding="utf-8")
    yield projekt
    (projekt / "edit.json").write_text(pocetni, encoding="utf-8")


# --- 1. zum i prijelaz jedan uz drugi ---------------------------------------------------------------------------

def fx(zs, ze, ps=10.0, pe=10.6, tip="trzaj"):
    return [{"id": "E1", "tip": tip, "s": zs, "e": ze, "p": {}}, {"id": "E2", "tip": "iris", "s": ps, "e": pe, "p": {}}]


@pytest.mark.parametrize("zs,ze,dio", [
    (8.0, 10.2, (8.0, 9.7)),            # završi usred prijelaza → do 0,3 s prije njega
    (8.0, 9.9, (8.0, 9.7)),             # dodiruje ga
    (10.4, 13.0, (10.9, 13.0)),         # počne usred prijelaza → iza njega
    (9.0, 12.0, (10.9, 12.0)),          # preko njega: dulji ostatak
    (9.9, 10.8, None),                  # nema što ostati
])
def test_dodir_prijelaza(zs, ze, dio):
    (z, p, d), = efekti.dodir_prijelaza(fx(zs, ze))
    assert (z["id"], p["id"]) == ("E1", "E2")
    assert d == (None if dio is None else pytest.approx(dio))


def test_razmaknuti_i_efekti_boje_ne_smetaju():
    assert not efekti.dodir_prijelaza(fx(8.0, 9.7)) and not efekti.dodir_prijelaza(fx(10.9, 12.0))
    assert not efekti.dodir_prijelaza(fx(8.0, 12.0, tip="film"))          # boja preko prijelaza je u redu
    assert efekti.dodir_prijelaza(fx(8.0, 10.2), samo="E2") and not efekti.dodir_prijelaza(fx(8.0, 10.2), samo="E9")


def test_poruka_kad_zum_ide_preko_cijelog_prijelaza(capsys, monkeypatch):
    monkeypatch.setattr(efekti, "to_final", lambda e, w, pj, x: (x["s"], x["e"]))
    efekti.ispisi_dodir(Path("p"), {}, [], {}, fx(8.0, 12.0))
    assert "cilja lice iz starog" in capsys.readouterr().out
    efekti.ispisi_dodir(Path("p"), {}, [], {}, fx(8.0, 10.7))
    assert "skoči" in capsys.readouterr().out


def test_dodaj_upozori_i_predlozena_naredba_radi(cist):
    t = run("efekti.py", cist, "rezovi", "--trenutno")
    r2 = re.search(r"R2\s+(\d\d):(\d\d\.\d+)", t)
    rez = int(r2[1]) * 60 + float(r2[2])
    assert "  ! E" not in run("efekti.py", cist, "dodaj", "trzaj", f"{rez - 1.5:.2f}-{rez - 0.05:.2f}", "--trenutno")
    out = run("efekti.py", cist, "dodaj", "rolete", "R2", "--trenutno")   # i kad prijelaz dođe drugi
    assert "! E1 (trzaj) i prijelaz E2 (rolete) se preklapaju" in out
    assert "! E1 (trzaj)" in run("efekti.py", cist, "popis")
    naredba = re.search(r"\(python efekti\.py .+? (dodaj trzaj \S+ --trenutno --zamijeni)\)", out)[1]
    out = run("efekti.py", cist, *naredba.split())
    assert "Zamijenjen: E1" in out and "preklapaju" not in out and "dodiruju" not in out
    assert " ! E" not in run("efekti.py", cist, "popis")


# --- 2. spoj dvaju klipova --------------------------------------------------------------------------------------

def test_na_spoju():
    kl = [{"start": 0.0}, {"start": 12.0}]
    assert prijelazi.na_spoju(11.2, 12.4, kl) and prijelazi.na_spoju(11.2, 11.95, kl)
    assert not prijelazi.na_spoju(5.0, 6.0, kl) and not prijelazi.na_spoju(12.5, 13.0, kl)
    assert not prijelazi.na_spoju(0.0, 0.5, kl[:1]) and not prijelazi.na_spoju(0.0, 0.5, [])   # podcast: bez klipova


def test_jedan_prijelaz_ide_na_spoj_klipova(cist):
    words, edit, pj = (ucitaj(cist / f) for f in ("transcript.json", "edit.json", "project.json"))
    words = words["words"]

    def uzet(pj):
        d = predlozi.napravi(cist, words, edit, pj, analiza={})
        assert d["najvise"]["prijelaz"] == 1
        p, = [p for p in d["prijedlozi"] if p["skupina"] == "prijelaz" and p["uzmi"]]
        return d, p
    d, p = uzet(pj)                                   # jedan klip: prvi znak („Prvo”), kao i dosad
    assert p["tip"] == "rolete" and not d["spojevi"] and "Spojevi klipova" not in predlozi.tekst(d)
    i = next(k for k, w in enumerate(words) if w["w"] == "Drugi")
    spoj = round((words[i - 1]["e"] + words[i]["s"]) / 2, 3)
    d, p = uzet(dict(pj, clips=[{"start": 0.0}, {"start": spoj}]))
    assert p["tip"] == "vrata" and "spoj dvaju klipova" in p["razlog"] and p["od"] < spoj < p["do"]
    assert len(d["spojevi"]) == 1 and f"Spojevi klipova: {d['spojevi'][0]['rez']} " in predlozi.tekst(d)


# --- 3. doctor.py --popravi --------------------------------------------------------------------------------------

def test_zadovoljava():
    assert doctor.zadovoljava("1.13.6", ">=1.13.6,<3") and doctor.zadovoljava("4.13.0.92", ">=4.8")
    assert doctor.zadovoljava("10", ">=10.0") and doctor.zadovoljava("2.4.0rc1", ">=1.24")
    assert not doctor.zadovoljava("1.9.9", ">=1.13.6,<3") and not doctor.zadovoljava("3.0", ">=1.13.6,<3")


def verzije(monkeypatch, **v):
    def verzija(ime):
        if v.get(ime.replace("-", "_")) is None:
            raise importlib.metadata.PackageNotFoundError(ime)
        return v[ime.replace("-", "_")]
    monkeypatch.setattr(importlib.metadata, "version", verzija)


SVE = dict(faster_whisper="1.2.1", numpy="2.1.0", sherpa_onnx="1.13.6", opencv_python_headless="4.12.0",
           pillow="11.0", onnx_asr="0.12.1")
RADI = {k: True for k in ("faster-whisper", "sherpa-onnx", "opencv-python-headless", "pillow", "onnx-asr")}


def test_paketi_samo_ono_sto_treba(monkeypatch):
    verzije(monkeypatch, **SVE)
    assert doctor.paketi_za_popravak(RADI) == ([], [])
    verzije(monkeypatch, **dict(SVE, pillow=None))
    assert doctor.paketi_za_popravak(dict(RADI, pillow=False)) == (["pillow>=10"], [])
    verzije(monkeypatch, **dict(SVE, sherpa_onnx="1.12.0"))          # „stari sherpa-onnx … --popravi” (govornici.py)
    assert doctor.paketi_za_popravak(RADI) == (["sherpa-onnx>=1.13.6,<3"], [])
    verzije(monkeypatch, **SVE)                                      # instaliran, ali pokvaren
    assert doctor.paketi_za_popravak(dict(RADI, **{"faster-whisper": False})) == ([], ["faster-whisper>=1.1,<2"])
    verzije(monkeypatch, **dict(SVE, opencv_python_headless=None))   # cv2 iz paketa opencv-python: ne dodaj drugi
    assert doctor.paketi_za_popravak(RADI) == ([], [])


def test_popravi_ne_dira_ispravno_ni_neobavezno(monkeypatch, capsys):
    import grafika
    import osoba
    da = (True, "u redu")
    for f in ("check_ffmpeg", "check_whisper", "check_sherpa", "check_opencv", "check_onnx_asr"):
        monkeypatch.setattr(doctor, f, lambda: da)
    monkeypatch.setattr(doctor, "check_pillow", lambda: (False, "Pillow nije instaliran"))
    monkeypatch.setattr(doctor, "check_python", lambda p: da)
    monkeypatch.setattr(grafika, "stanje", lambda: (False, "HyperFrames nije instaliran"))
    monkeypatch.setattr(osoba, "stanje", lambda: (False, "model osobe nije skinut"))
    monkeypatch.setattr(grafika, "node", lambda: ("node", 99))

    def ne(*a, **k):
        raise AssertionError("--popravi ne smije skidati neobavezne dijelove")
    monkeypatch.setattr(grafika, "instaliraj", ne)
    monkeypatch.setattr(osoba, "ensure_model", ne)
    verzije(monkeypatch, **dict(SVE, pillow=None))
    zvano = []
    monkeypatch.setattr(doctor, "subprocess", types.SimpleNamespace(
        run=lambda cmd, **k: zvano.append([str(x) for x in cmd]) or types.SimpleNamespace(returncode=0)))
    monkeypatch.setattr(sys, "argv", ["doctor.py", "--popravi"])
    with pytest.raises(SystemExit) as e:
        doctor.main()
    assert e.value.code == 0
    pip = [c for c in zvano if "pip" in c]
    assert pip == [[sys.executable, "-m", "pip", "install", "pillow>=10"]]
    assert "Instaliram Python pakete: pillow>=10" in capsys.readouterr().out


# --- 4. naglašena riječ ------------------------------------------------------------------------------------------

def dogadaji(tmp_path, stil, **edit):
    """Događaji titla za „do 200 eura” dok se izgovara „200” (naglašeno)."""
    ws = [{"t": t, "s": i * 0.5, "e": i * 0.5 + 0.45, "hl": t == "200"} for i, t in enumerate(["do", "200", "eura"])]
    ed = {"stil": stil, "hook": "", **edit}
    st = render.resolve_style(ed)
    f = tmp_path / f"{stil}.ass"
    render.write_ass(f, ws, st, ed, 1080, 1920, 2.0)
    ev = [x for x in f.read_text(encoding="utf-8-sig").splitlines()
          if x.startswith("Dialogue:") and x.split(",")[1] == "0:00:00.50"]
    return st, ev


@pytest.mark.parametrize("stil", ["suncani", "obris", "skok"])
def test_naglasena_ostaje_u_svojoj_boji_dok_se_izgovara(tmp_path, stil):
    st, ev = dogadaji(tmp_path, stil)
    assert st["boja_naglaska"] != st["boja_isticanja"]
    t = "".join(ev)
    assert f"\\c{render.ass_color(st['boja_naglaska'])}" in t
    assert render.ass_color(st["boja_isticanja"]) not in t


def test_kutija_u_boji_naglaska_s_citljivim_slovima(tmp_path):
    st, ev = dogadaji(tmp_path, "kutija")
    box, = [x for x in ev if ",CapBox," in x]
    assert f"\\1c{render.ass_color(st['boja_naglaska'])}" in box
    kutija, slova = render.boje_kutije(st, True)
    assert render._kontrast(kutija, slova) >= 4.5
    assert render.boje_kutije(st, False) == (st["boja_isticanja"], st["boja_teksta_kutije"])
    # korisnikova jedna boja za sve: kutija i slova ostaju kakvi jesu
    st, _ = dogadaji(tmp_path, "kutija", boja="#7B5CFF")
    assert render.boje_kutije(st, True) == render.boje_kutije(st, False)


def test_neon_naglasena_je_bijela_sa_sjajem(tmp_path):
    """Slova u boji sjaja stopila su se s obrubom iste boje: riječ se nije mogla pročitati."""
    ws = [{"t": "200", "s": 0.0, "e": 0.4, "hl": True}, {"t": "eura", "s": 0.5, "e": 0.9, "hl": False}]
    st = render.resolve_style({"stil": "neon"})
    render.write_ass(tmp_path / "n.ass", ws, st, {"stil": "neon"}, 1080, 1920, 1.5)
    acc, bijela = render.ass_color(st["boja_naglaska"]), render.ass_color(st["boja_teksta"])
    ev = [x for x in (tmp_path / "n.ass").read_text(encoding="utf-8-sig").splitlines() if x.startswith("Dialogue: 1,")]
    assert len(ev) == 2
    for x in ev:                                      # dok se izgovara i poslije
        assert re.search(rf"\{{\\c{re.escape(bijela)}\\3c{re.escape(acc)}[^}}]*\}}200", x), x
