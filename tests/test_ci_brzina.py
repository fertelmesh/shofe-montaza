"""M7.3b3: testovi u CI-ju idu usporedno (pytest-xdist), spore datoteke prve, trajanje po datoteci u sažetku."""
from pathlib import Path

import conftest
import trajanje_testova as TT

ROOT = Path(__file__).resolve().parent.parent

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="5">
  <testcase classname="tests.test_rezija" name="test_a" time="40.5"/>
  <testcase classname="tests.test_rezija" name="test_b" time="2.0"/>
  <testcase classname="tests.test_audio" name="test_c" time="1.25"/>
  <testcase classname="tests.test_klon.TestKlon" name="test_d" time="10"/>
  <testcase classname="tests.test_audio" name="test_e"><skipped message="x"/></testcase>
</testsuite></testsuites>
"""


def test_po_datoteci_zbraja_i_sortira(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT, encoding="utf-8")
    d = TT.po_datoteci(p)
    assert list(d) == ["test_rezija.py", "test_klon.py", "test_audio.py"]
    assert d["test_rezija.py"] == (42.5, 2)
    assert d["test_audio.py"] == (1.25, 2)        # preskočen test bez vremena se broji, 0 s


def test_tablica_i_main(tmp_path, capsys):
    p = tmp_path / "junit.xml"
    p.write_text(JUNIT, encoding="utf-8")
    t = TT.tablica(TT.po_datoteci(p), top=2, radnika=4)
    assert "ukupno 0.9 min rada (4 radnika usporedno)" in t
    assert "| test_rezija.py | 2 | 42 s | 79 % |" in t
    assert "test_audio" not in t                  # samo top 2
    assert TT.main([str(tmp_path / "nema.xml")]) == 0
    assert "nema" in capsys.readouterr().out


def test_spore_datoteke_prve_stabilno():
    imena = ["test_a.py", "test_a.py", "test_uzorak.py", "test_b.py", "test_rezija.py", "test_uzorak.py"]
    k = conftest.spore_prve(imena, spore=["test_uzorak.py", "test_rezija.py"])
    poredano = [i for _, i in sorted(zip(k, imena), key=lambda p: p[0])]
    assert poredano == ["test_uzorak.py", "test_uzorak.py", "test_rezija.py", "test_a.py", "test_a.py", "test_b.py"]
    assert conftest.spore_prve(["test_x.py", "test_rezija.py"])[1] < conftest.spore_prve(["test_x.py"])[0]


def test_popis_spore_postoji():
    for ime in conftest.SPORE_DATOTEKE:            # preimenovana datoteka ne smije tiho ispasti s popisa
        assert (ROOT / "tests" / ime).exists(), ime
    assert len(set(conftest.SPORE_DATOTEKE)) == len(conftest.SPORE_DATOTEKE)


def test_ci_usporedno():
    yml = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "-n auto --dist loadfile --no-loadscope-reorder" in yml
    assert "trajanje_testova.py" in yml
    req = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest-xdist" in req


def test_jednom_za_sve_radi_samo_prvi(tmp_path):
    import threading
    import time
    pozivi = []

    def napravi(d):
        pozivi.append(1)
        time.sleep(0.3)
        (d / "ep").mkdir()
        return d / "ep"

    rez = []
    t = [threading.Thread(target=lambda: rez.append(conftest.jednom_za_sve(tmp_path / "z", napravi, korak=0.02)))
         for _ in range(4)]
    for x in t:
        x.start()
    for x in t:
        x.join()
    assert len(pozivi) == 1 and rez == [tmp_path / "z" / "ep"] * 4


def test_jednom_za_sve_pad_prvoga(tmp_path):
    import pytest

    def pada(d):
        raise RuntimeError("ffmpeg")

    with pytest.raises(RuntimeError):
        conftest.jednom_za_sve(tmp_path / "z", pada)
    assert conftest.jednom_za_sve(tmp_path / "z", pada) is None        # ostali rade sami


def test_podcast_usporedno_kopija(tmp_path, monkeypatch):
    """S xdistom svaki radnik dobije svoju kopiju (snimke + epizoda), zajednička ostaje netaknuta."""
    pozivi = []

    def lazni(base, skica=None):
        assert skica == "skica"
        pozivi.append(base)
        (base / "Sunčani4M snimke").mkdir()
        (base / "Sunčani4M snimke" / "k.mp4").write_bytes(b"x")
        (base / "epizoda").mkdir()
        (base / "epizoda" / "edit.json").write_text("{}", encoding="utf-8")
        return base / "epizoda"

    class TPF:
        n = 0

        def getbasetemp(self):
            return tmp_path / "popen-gw0"

        def mktemp(self, ime):
            TPF.n += 1
            d = tmp_path / "popen-gw0" / f"{ime}{TPF.n}"
            d.mkdir(parents=True)
            return d

    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    monkeypatch.setattr(conftest, "napravi_podcast", lazni)
    monkeypatch.setattr(conftest, "zajednicka_skica", lambda tpf: "skica")
    a = conftest.podcast.__wrapped__(TPF())
    b = conftest.podcast.__wrapped__(TPF())
    assert len(pozivi) == 1 and a != b and a.name == "epizoda"
    assert (a.parent / "Sunčani4M snimke" / "k.mp4").exists() and (b / "edit.json").exists()
    (a / "edit.json").write_text("promijenjeno", encoding="utf-8")
    assert (pozivi[0] / "epizoda" / "edit.json").read_text(encoding="utf-8") == "{}"


def test_ci_grafika_bez_reda():
    """M7.3b4: u CI-ju HyperFrames renderi iz 4 radnika idu istodobno, svaki s jednim Chromeom."""
    yml = (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert 'HYPERFRAMES_RENDER_LOCK: "off"' in yml and 'SHOFE_HF_RADNICI: "1"' in yml
    assert 'SHOFE_HF_ISTODOBNO: "2"' in yml          # M7.3b4c: grafike jednog videa, ne 4 × 4 Chromea
    assert "cancel-in-progress" in yml
    mj = (ROOT / ".github" / "workflows" / "grafika_brzina.yml").read_text(encoding="utf-8")
    assert "mjerenje_grafike.py" in mj and "windows-latest" in mj


def test_mjerenje_grafike_tablica():
    import mjerenje_grafike as MG
    t = MG.tablica([{"pitanje": "4 odjednom", "postavka": "bez reda, -w 1", "sekunde": 13.14, "renderi": 4}],
                   "Windows")
    assert t.startswith("### HyperFrames render grafike Windows")
    assert "| 4 odjednom | bez reda, -w 1 | 13.1 |" in t
    t2 = MG.tablica([{"pitanje": "4 grafike reela", "postavka": "zadano (4 odjednom)", "sekunde": 40.0,
                      "renderi": 4, "ram_gb": 1.234}])
    assert "| 4 grafike reela | zadano (4 odjednom) | 40.0 | 1.23 GB |" in t2 and "| memorija |" in t2


def test_generatori_vracaju_zajednicke_postavke(tmp_path):
    """Pod xdistom jedan radnik vrti više datoteka u istom procesu: generator probnih snimki ne smije trajno
    promijeniti postavke zajedničkog modula (make_predlozi je ostavljao MK.POMAK = 0 → test_efekti pao)."""
    import make_efekti_klip as EK
    import make_kadar_klip as KK
    import make_predlozi
    import make_rezija
    prije = (EK.POMAK, EK.H, KK.H)
    try:
        make_predlozi.make_projekt(tmp_path / "p", ROOT / "shofe-montaza" / "scripts")
    except Exception:
        pass        # ovdje je važno samo stanje modula, ne cijeli projekt
    assert (EK.POMAK, EK.H) == prije[:2]
    kopija = make_rezija._make
    make_rezija._make = lambda out: (setattr(KK, "H", 123), out)[1]
    try:
        make_rezija.make(tmp_path / "r")
    finally:
        make_rezija._make = kopija
    assert KK.H == prije[2]


def test_skica_zajednicka_i_preseljena(tmp_path, monkeypatch):
    """M7.3b4b: radna skica probne epizode jednom za sve radnike; kopija (preseli) ima svoje snimke, a sinkro.json
    pokazuje na njih, pa promjena kopije ne dira zajedničke snimke drugih radnika."""
    import json
    pozivi = []

    def lazna_skica(base):
        pozivi.append(base)
        sn = base / "Sunčani4M snimke"
        sn.mkdir()
        (sn / "kamA.mp4").write_bytes(b"a")
        proj = base / "epizoda"
        proj.mkdir()
        (proj / "sinkro.json").write_text(json.dumps({"izvori": [{"ime": "kamA.mp4",
                                                                  "datoteka": str(sn / "kamA.mp4")}]}),
                                          encoding="utf-8")
        (base / "rezija.txt").write_text("RADNA SKICA", encoding="utf-8")
        return proj

    class TPF:
        def getbasetemp(self):
            return tmp_path / "popen-gw1"

    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    assert conftest.zajednicka_skica(TPF()) is None                   # bez xdista svatko radi sam
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    monkeypatch.setattr(conftest, "napravi_skicu", lazna_skica)
    a = conftest.zajednicka_skica(TPF())
    assert conftest.zajednicka_skica(TPF()) == a and len(pozivi) == 1
    kop = conftest.preseli(a, a.parent / "Sunčani4M snimke", tmp_path / "moj", "podcast", "snimke")
    assert kop == tmp_path / "moj" / "podcast"
    e = json.loads((kop / "sinkro.json").read_text(encoding="utf-8"))["izvori"][0]
    assert Path(e["datoteka"]) == (tmp_path / "moj" / "snimke" / "kamA.mp4").resolve()
    Path(e["datoteka"]).write_bytes(b"promijenjeno")
    assert (a.parent / "Sunčani4M snimke" / "kamA.mp4").read_bytes() == b"a"
    assert json.loads((a / "sinkro.json").read_text(encoding="utf-8"))["izvori"][0]["datoteka"].startswith(
        str(a.parent))


def test_jednom_za_sve_oznaka_privremeno_zakljucana(tmp_path, monkeypatch):
    """Windows: čitanje `_gotovo` odmah nakon os.replace zna vratiti PermissionError (PR #280) → čeka i ponovi."""
    from pathlib import Path as P
    z = tmp_path / "z"
    z.mkdir()
    (z / "_brava").write_text("", encoding="utf-8")
    (z / "_gotovo").write_text(str(z / "ep"), encoding="utf-8")
    pravi = P.read_text
    pokusaji = []

    def zakljucano(self, *a, **k):
        if self.name == "_gotovo" and len(pokusaji) < 2:
            pokusaji.append(1)
            raise PermissionError(13, "Permission denied", str(self))
        return pravi(self, *a, **k)

    monkeypatch.setattr(P, "read_text", zakljucano)
    assert conftest.jednom_za_sve(z, lambda d: None, cekaj=5, korak=0.01) == z / "ep"
    assert len(pokusaji) == 2
