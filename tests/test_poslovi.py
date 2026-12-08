"""Radnje sa stranice bez Claudea (M6.1c2, poslovi.py + napredak.py): render, brzi pregled i render odobrenih
isječaka kao zaseban proces, tijek iz ffmpegove -progress datoteke, zaustavljanje cijelog stabla procesa i
brisanje nedovršenog, API i stranica u pregledniku."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import napredak  # noqa: E402
import poslovi  # noqa: E402
import stranica as S  # noqa: E402
from test_stranica import get, napravi_projekt  # noqa: E402


@pytest.fixture()
def podaci(tmp_path, monkeypatch):
    d = tmp_path / "podaci"
    monkeypatch.setenv("SHOFE_PODACI", str(d))
    return d


def cekaj(uvjet, sekundi=60, korak=0.1):
    kraj = time.monotonic() + sekundi
    while time.monotonic() < kraj:
        v = uvjet()
        if v:
            return v
        time.sleep(korak)
    raise AssertionError("isteklo vrijeme")


# ---------------------------------------------------------------- napredak.py

def test_napredak(tmp_path, monkeypatch):
    monkeypatch.delenv(napredak.VARIJABLA, raising=False)
    napredak.faza("x", 10)                 # bez varijable: ništa
    assert napredak.ffmpeg_args() == []
    m = tmp_path / "posao"
    monkeypatch.setenv(napredak.VARIJABLA, str(m))
    monkeypatch.setattr(napredak, "_stanje", {"faza": "", "trajanje": None, "korak": 1, "koraka": 1, "izlazi": [],
                                              "od": 0.0, "raspon": None})
    napredak.faza("Pripremam", raspon=(0, 0))
    assert napredak.ffmpeg_args() == []    # faza bez trajanja: ffmpeg ne piše tijek
    assert napredak.procitaj(m)["udio"] == 0
    out = tmp_path / "reel_v1.mp4"
    napredak.faza("Renderiram reel_v1.mp4", 20.0, izlaz=out, raspon=(0, 0.9))
    assert napredak.ffmpeg_args() == ["-progress", str(m / "ffmpeg.txt")]
    assert napredak.procitaj(m)["udio"] == 0
    (m / "ffmpeg.txt").write_text("frame=10\nout_time_us=5000000\nprogress=continue\nout_time_us=10000000\n"
                                  "progress=continue\n", encoding="utf-8")
    d = napredak.procitaj(m)
    assert d["faza"] == "Renderiram reel_v1.mp4" and d["udio"] == pytest.approx(0.45)
    assert d["izlazi"] == [str(out.resolve())]
    napredak.gotov_izlaz(out)
    assert napredak.procitaj(m)["izlazi"] == []
    napredak.faza("Dovršavam", raspon=(0.9, 0.9))
    assert not (m / "ffmpeg.txt").exists()   # stari tijek ne vrijedi za novu fazu
    assert napredak.procitaj(m)["udio"] == pytest.approx(0.9)
    # serija: 2. od 4 isječka, pola glavnog prolaza → (1 + 0.5) / 4
    napredak.korak(2, 4, "K2: pripremam")
    napredak.faza("Renderiram K2.mp4", 10.0, raspon=(0, 1))
    (m / "ffmpeg.txt").write_text("out_time_ms=5000000\n", encoding="utf-8")   # stari ključ, isto mikrosekunde
    d = napredak.procitaj(m)
    assert (d["korak"], d["koraka"]) == (2, 4) and d["udio"] == pytest.approx(0.375)
    assert napredak.procitaj(tmp_path / "nema")["udio"] is None


def test_napredak_faza_kad_stranica_cita(tmp_path, monkeypatch):
    """Windows: os.replace padne (PermissionError) dok stranica čita faza.json — nova faza se ipak upiše."""
    m = tmp_path / "posao"
    monkeypatch.setenv(napredak.VARIJABLA, str(m))
    monkeypatch.setattr(napredak, "_stanje", {"faza": "", "trajanje": None, "korak": 1, "koraka": 1, "izlazi": [],
                                              "od": 0.0, "raspon": None})
    napredak.faza("Pripremam", raspon=(0, 0))
    pravi, pokusaji = os.replace, []

    def zauzeto(a, b):
        pokusaji.append(1)
        if len(pokusaji) <= 3:
            raise PermissionError(13, "Pristup odbijen")
        return pravi(a, b)

    monkeypatch.setattr(napredak.os, "replace", zauzeto)
    napredak.faza("Renderiram reel_v1.mp4", 10.0, raspon=(0, 0.9))
    assert len(pokusaji) == 4
    assert napredak.procitaj(m)["faza"] == "Renderiram reel_v1.mp4"
    (m / "ffmpeg.txt").write_text("out_time_us=5000000\n", encoding="utf-8")
    assert napredak.procitaj(m)["udio"] == pytest.approx(0.45)
    # trajno zauzeto: render ne pada, ostaje stara faza
    monkeypatch.setattr(napredak.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "x")))
    monkeypatch.setattr(napredak.time, "sleep", lambda s: None)
    napredak.faza("Druga faza")
    assert napredak.procitaj(m)["faza"] == "Renderiram reel_v1.mp4"


def test_ffmpeg_pise_tijek(tmp_path, monkeypatch):
    """common.run doda -progress samo ffmpegu i samo dok faza ima trajanje; ffmpeg zaista piše out_time_us."""
    import common
    m = tmp_path / "posao"
    monkeypatch.setenv(napredak.VARIJABLA, str(m))
    monkeypatch.setattr(napredak, "_stanje", {"faza": "", "trajanje": None, "korak": 1, "koraka": 1, "izlazi": [],
                                              "od": 0.0, "raspon": None})
    napredak.faza("Renderiram", 2.0)
    common.run([common.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:r=25:d=2", "-f", "null", "-"])
    txt = (m / "ffmpeg.txt").read_text(encoding="utf-8")
    assert "progress=end" in txt
    assert napredak.procitaj(m)["udio"] == pytest.approx(1.0, abs=0.05)
    napredak.faza("Dovršavam")
    common.run([common.ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:r=25:d=1", "-f", "null", "-"])
    assert not (m / "ffmpeg.txt").exists()


# ---------------------------------------------------------------- što se može

def test_mogucnosti(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    m = poslovi.mogucnosti(proj)
    assert not m["render"]["moze"] and "transcript.json" in m["render"]["zasto"]
    assert not m["isjecci"]["moze"]
    for f in ("project.json", "transcript.json", "source.mp4"):
        (proj / f).write_text("{}", encoding="utf-8")
    m = poslovi.mogucnosti(proj)
    assert not m["pregled"]["moze"] and "edit.json" in m["pregled"]["zasto"]
    (proj / "edit.json").write_text("{}", encoding="utf-8")
    m = poslovi.mogucnosti(proj)
    assert m["render"]["moze"] and m["pregled"]["moze"]
    assert "predloži isječke" in m["isjecci"]["zasto"]
    cs = [{"id": "K1", "od": 0, "do": 20, "status": "prijedlog", "hook": "Jak početak"},
          {"id": "K2", "od": 20, "do": 40, "status": "odbacen"}]
    (proj / "isjecci.json").write_text(json.dumps({"isjecci": cs}), encoding="utf-8")
    assert "nijedan isječak nije odobren" in poslovi.mogucnosti(proj)["isjecci"]["zasto"]
    cs[0]["status"] = "odobren"
    cs.append({"id": "K3", "od": 40, "do": 60, "status": "odobren"})
    (proj / "isjecci.json").write_text(json.dumps({"isjecci": cs}), encoding="utf-8")
    m = poslovi.mogucnosti(proj)["isjecci"]
    assert not m["moze"] and "K3" in m["zasto"] and "hook" in m["zasto"]
    cs[2]["hook"] = "Drugi hook"
    (proj / "isjecci.json").write_text(json.dumps({"isjecci": cs}), encoding="utf-8")
    m = poslovi.mogucnosti(proj)["isjecci"]
    assert m["moze"] and m["odobreno"] == ["K1", "K3"]
    (proj / "isjecci.json").write_text("{pokvaren", encoding="utf-8")
    assert not poslovi.mogucnosti(proj)["isjecci"]["moze"]


def test_greska_iz_ispisa():
    g = poslovi._greska_iz_ispisa(["Renderiram…", "Ne mogu renderirati (2):", "  - K1: traje 5 s",
                                   "  - K2: nema hook"], 1)
    assert g.splitlines() == ["Ne mogu renderirati (2):", "  - K1: traje 5 s", "  - K2: nema hook"]
    assert poslovi._greska_iz_ispisa(["a", "Traceback (most recent call last):", "  File x", "KeyError: 'w'"], 1) == \
        "KeyError: 'w'"
    assert poslovi._greska_iz_ispisa(["GREŠKA: nedostaje edit.json"], 1) == "GREŠKA: nedostaje edit.json"
    assert "izlazni kod 3" in poslovi._greska_iz_ispisa([], 3)


# ---------------------------------------------------------------- poslovi s lažnim alatom (brzo, predvidljivo)

LAZNI = r'''
import os, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[3])
import napredak
proj, nacin = Path(sys.argv[1]), sys.argv[2]
print("Pripremam čćž", flush=True)
if nacin == "greska":
    print("Ne mogu renderirati (1):")
    print("  - K1: traje 5 s — isječak mora imati 10–90 s")
    sys.exit(1)
napredak.faza("Pripremam", raspon=(0, 0))
out = proj / "reel_v9.mp4"
napredak.faza("Renderiram reel_v9.mp4", 10.0, izlaz=out, raspon=(0, 0.97))
out.write_bytes(b"x" * 100)
napredak.faza("Renderiram reel_v9.mp4", 10.0, izlaz=out, raspon=(0, 0.97))
prog = Path(os.environ["SHOFE_NAPREDAK"]) / "ffmpeg.txt"
n = 600 if nacin == "sporo" else 4
for i in range(1, n):
    prog.write_text(f"out_time_us={i * 250000}\nprogress=continue\n", encoding="utf-8")
    time.sleep(0.1)
napredak.gotov_izlaz(out)
print(f"Gotovo: {out}")
'''


@pytest.fixture()
def lazni(tmp_path, monkeypatch):
    skripta = tmp_path / "lazni_alat.py"
    skripta.write_text(LAZNI, encoding="utf-8")
    nacin = {"v": "brzo"}
    monkeypatch.setattr(poslovi, "naredba", lambda proj, vrsta: [sys.executable, str(skripta), str(proj), nacin["v"],
                                                                str(SCRIPTS)])
    return nacin


def projekt_za_render(proj):
    napravi_projekt(proj)
    (proj / "transcript.json").write_text('{"words": []}', encoding="utf-8")
    return proj


def test_posao_gotovo_greska_zaustavi(podaci, tmp_path, lazni):
    proj = projekt_za_render(tmp_path / "Videi" / "Klima čćž")
    staro = proj / "reel_v2.mp4"
    staro_mtime = staro.stat().st_mtime
    p = poslovi.Poslovi()
    assert p.stanje() is None
    st = p.pokreni(proj, "render", "abc")
    assert st["stanje"] == "radi" and st["naziv"] == "Render" and st["pid"] == "abc"
    with pytest.raises(poslovi.Greska) as e:   # jedan posao u isto vrijeme
        p.pokreni(proj, "pregled")
    assert e.value.kod == 409 and "već radi" in str(e.value)
    st = cekaj(lambda: p.stanje()["stanje"] != "radi" and p.stanje())
    assert st["stanje"] == "gotovo" and st["udio"] == 1.0
    assert st["rezultat"] == ["reel_v9.mp4"]
    assert any("Pripremam čćž" in x for x in st["ispis"])          # UTF-8 iz alata
    assert "projekt" not in st and "mapa" not in st                # puni putevi ne idu stranici
    assert json.loads(poslovi.stanje_path().read_text(encoding="utf-8"))["stanje"] == "gotovo"
    assert "gotovo" in poslovi.opis_za_claudea()

    lazni["v"] = "greska"
    p.pokreni(proj, "pregled")
    st = cekaj(lambda: p.stanje()["stanje"] != "radi" and p.stanje())
    assert st["stanje"] == "greska" and "Ne mogu renderirati" in st["greska"] and "10–90 s" in st["greska"]

    lazni["v"] = "sporo"
    (proj / "reel_v9.mp4").unlink()
    p.pokreni(proj, "render")
    st = cekaj(lambda: (p.stanje()["udio"] or 0) > 0.05 and p.stanje())
    assert st["faza"] == "Renderiram reel_v9.mp4" and st["preostalo"] is not None
    assert (proj / "reel_v9.mp4").exists()
    assert "ne pokreći drugi render" in poslovi.opis_za_claudea()
    proc = p.proc
    st = p.zaustavi(st["id"])
    assert st["stanje"] == "zaustavljeno" and "reel_v9.mp4" in st["poruka"]
    assert proc.poll() is not None
    assert not (proj / "reel_v9.mp4").exists()                     # nedovršeno maknuto
    assert staro.exists() and staro.stat().st_mtime == staro_mtime  # ništa staro se ne dira
    with pytest.raises(poslovi.Greska):
        p.zaustavi()
    # stranica ponovo pokrenuta: zadnji posao se vidi; „radi" iz pokvarenog prekida postane „zaustavljeno"
    p2 = poslovi.Poslovi()
    assert p2.stanje()["stanje"] == "zaustavljeno"
    d = json.loads(poslovi.stanje_path().read_text(encoding="utf-8"))
    d["stanje"] = "radi"
    poslovi.stanje_path().write_text(json.dumps(d), encoding="utf-8")
    assert poslovi.Poslovi().stanje()["stanje"] == "zaustavljeno"
    p2.makni(d["id"])
    assert p2.stanje() is None and not poslovi.stanje_path().exists()


def test_ne_brise_izvan_projekta_ni_staro(podaci, tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    izvan = tmp_path / "izvan.mp4"
    izvan.write_bytes(b"1")
    staro = proj / "staro.mp4"
    staro.write_bytes(b"1")
    novo = proj / "novo.mp4"
    novo.write_bytes(b"1")
    m = tmp_path / "posao"
    m.mkdir()
    (m / "faza.json").write_text(json.dumps({"faza": "x", "izlazi": [str(izvan), str(staro), str(novo)]}),
                                 encoding="utf-8")
    p = poslovi.Poslovi()
    snimka = poslovi._snimka(proj)
    assert set(snimka) == {"staro.mp4", "novo.mp4"}
    snimka.pop("novo.mp4")   # novo.mp4 je nastao za vrijeme posla
    maknuto = p._makni_nedovrseno({"projekt": str(proj), "mapa": str(m), "_snimka": snimka})
    assert maknuto == ["novo.mp4"]
    assert izvan.exists() and staro.exists() and not novo.exists()


def test_nedovrseno_zakljucano_brise_se_ponovo(tmp_path, monkeypatch):
    """Windows: taskkill /F vrati prije nego što sustav pusti datoteku ubijenog ffmpega (pad u CI-ju za #95:
    reel_v1.mp4 ostao nakon „Zaustavi"). Brisanje se ponavlja dok je datoteka zaključana."""
    f = tmp_path / "reel_v1.mp4"
    f.write_bytes(b"1")
    pravi = Path.unlink
    pokusaji = []

    def zakljucano(self, missing_ok=False):
        if self == f and len(pokusaji) < 3:
            pokusaji.append(1)
            raise PermissionError(32, "The process cannot access the file because it is being used")
        return pravi(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", zakljucano)
    assert poslovi._obrisi(f, pauza=0.01) and not f.exists() and len(pokusaji) == 3
    assert poslovi._obrisi(tmp_path / "nema.mp4") is True
    g = tmp_path / "trajno.mp4"
    g.write_bytes(b"1")
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError(32, "x")))
    assert poslovi._obrisi(g, pokusaja=3, pauza=0.01) is False and g.exists()


def test_api_posao(podaci, tmp_path, lazni):
    proj = projekt_za_render(tmp_path / "Videi" / "SF klima čćž")
    S.zapamti([tmp_path / "Videi"], "mape")
    srv = S.Shofe((S.HOST, 0))
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    pid = S.proj_id(proj)
    h = {"X-Shofe": "1", "Content-Type": "application/json"}

    def post(path, d, headers=h):
        return get(srv, path, headers=headers, method="POST", data=json.dumps(d).encode("utf-8"))
    try:
        c, _, b = get(srv, "/api/posao")
        assert c == 200 and json.loads(b) == {"posao": None}
        d = json.loads(get(srv, f"/api/projekt/{pid}")[2])
        assert d["radnje"]["render"]["moze"] and not d["radnje"]["isjecci"]["moze"]   # K1 nema hook
        assert post("/api/posao", {"p": pid, "vrsta": "render"}, {})[0] == 403
        assert post("/api/posao", {"p": pid, "vrsta": "obrisi"})[0] == 400
        assert post("/api/posao", {"p": "nema", "vrsta": "render"})[0] == 404
        c, _, b = post("/api/posao", {"p": pid, "vrsta": "isjecci"})
        assert c == 409 and "hook" in json.loads(b)["greska"]
        assert post("/api/posao/P1/zaustavi", {})[0] == 409
        assert post("/api/posao/../zaustavi", {})[0] in (400, 404)
        assert post("/api/posao/P1/makni", {})[0] == 404
        lazni["v"] = "sporo"
        c, _, b = post("/api/posao", {"p": pid, "vrsta": "render"})
        st = json.loads(b)["posao"]
        assert c == 200 and st["stanje"] == "radi"
        assert post("/api/posao", {"p": pid, "vrsta": "pregled"})[0] == 409
        assert post(f"/api/posao/{st['id']}/makni", {})[0] == 409     # radi: prvo zaustavi
        cekaj(lambda: json.loads(get(srv, "/api/posao")[2])["posao"]["udio"])
        c, _, b = post(f"/api/posao/{st['id']}/zaustavi", {})
        assert c == 200 and json.loads(b)["posao"]["stanje"] == "zaustavljeno"
        c, _, b = post(f"/api/posao/{st['id']}/makni", {})
        assert c == 200 and json.loads(get(srv, "/api/posao")[2])["posao"] is None
        # odobri isječak na stranici → odgovor nosi i nove mogućnosti gumba
        d = json.loads(post(f"/api/isjecak/{pid}", {"ids": ["K3"], "radnja": "odobri"})[2])
        assert d["radnje"]["isjecci"]["odobreno"] == ["K1", "K3"]
    finally:
        srv.poslovi.zaustavi_sve()
        srv.shutdown()
        srv.server_close()


def test_zapisi_render_cuva_markove_odluke(tmp_path):
    """Render isječaka upisuje svaki gotov isječak čim je gotov, ali ne prepisuje odobri/odbij koje je Marko
    za to vrijeme kliknuo na stranici."""
    import isjecci as I
    proj = tmp_path / "p"
    proj.mkdir()
    cs = [{"id": "K1", "od": 0, "do": 20, "status": "odobren"}, {"id": "K2", "od": 20, "do": 40, "status": "prijedlog"}]
    (proj / "isjecci.json").write_text(json.dumps({"isjecci": cs}), encoding="utf-8")
    stari = I.load(proj)                                  # render je pročitao datoteku na početku
    d = I.load(proj)
    d["isjecci"][1]["status"] = "odbacen"                 # Marko u međuvremenu odbije K2
    (proj / "isjecci.json").write_text(json.dumps(d), encoding="utf-8")
    c = stari["isjecci"][0]
    c["render"] = {"datoteka": "isjecci/K1.mp4", "trajanje": 20}
    I.zapisi_render(proj, c)
    d = I.load(proj)
    assert d["isjecci"][0]["render"]["datoteka"] == "isjecci/K1.mp4"
    assert d["isjecci"][1]["status"] == "odbacen"


# ---------------------------------------------------------------- pravi render i pravo zaustavljanje ffmpega

@pytest.fixture(scope="module")
def pravi_projekt(tmp_path_factory):
    base = tmp_path_factory.mktemp("poslovi čćž")
    clips = base / "klipovi"
    clips.mkdir()
    for f in ("klip1.mp4", "klip2.mp4"):
        shutil.copy(FIX / f, clips / f)
    proj = base / "Klima reel"

    def run(*a):
        r = subprocess.run([sys.executable, *map(str, a)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        assert r.returncode == 0, r.stdout + r.stderr
    run(SCRIPTS / "prepare.py", clips, "--out", proj)
    pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    mock = json.loads((FIX / "mock_words.json").read_text(encoding="utf-8"))
    off = pj["clips"][1]["start"]
    words = mock["w1"] + [dict(w, s=round(w["s"] + off, 3), e=round(w["e"] + off, 3)) for w in mock["w2"]]
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")
    run(SCRIPTS / "plan.py", proj, "--stil", "suncani")
    return proj


def test_pravi_render_zaustavi_pa_brzi_pregled(podaci, pravi_projekt):
    import verzije
    proj = pravi_projekt
    p = poslovi.Poslovi()
    st = p.pokreni(proj, "render")
    st = cekaj(lambda: (p.stanje()["udio"] or 0) > 0.02 and p.stanje(), 180)
    assert st["faza"] == "Renderiram reel_v1.mp4"
    assert (proj / "reel_v1.mp4").exists()
    proc = p.proc
    st = p.zaustavi()
    assert st["stanje"] == "zaustavljeno" and proc.poll() is not None
    time.sleep(0.5)
    assert not (proj / "reel_v1.mp4").exists()            # nedovršen video maknut (ffmpeg ga više ne drži)
    assert not list(proj.glob("reel_v*.mp4")) and not list(verzije.found_versions(proj))

    st = p.pokreni(proj, "pregled")
    st = cekaj(lambda: p.stanje()["stanje"] != "radi" and p.stanje(), 300, 0.3)
    assert st["stanje"] == "gotovo", st["ispis"]
    assert st["rezultat"] == ["reel_v1_pregled.mp4"]
    assert any("Gotovo:" in x for x in st["ispis"])
    assert 1 in set(verzije.found_versions(proj))         # brzi pregled je verzija v1, kao iz Claudea


# ---------------------------------------------------------------- stranica u pregledniku

def test_radnje_u_pregledniku(podaci, tmp_path, lazni):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("nema Playwrighta")
    proj = projekt_za_render(tmp_path / "Videi" / "SF klima čćž")
    S.zapamti([tmp_path / "Videi"], "mape")
    srv = S.Shofe((S.HOST, 0))
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    pid = S.proj_id(proj)
    try:
        with sync_playwright() as pw:
            try:
                b = pw.chromium.launch(args=["--no-proxy-server"])
            except Exception as e:  # noqa: BLE001
                pytest.skip(f"Chromium se ne pokreće: {e}")
            pg = b.new_page(viewport={"width": 1400, "height": 900}, bypass_csp=True)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.goto(base + f"/#/p/{pid}")
            pg.wait_for_selector("#radnje .radnja")
            assert pg.locator("#radnje .radnja").count() == 3
            assert pg.is_disabled("#radnje .radnja[data-v=isjecci]")   # K1 nema hook
            assert "nema \"hook\"" in pg.text_content("#radnje .zasto")
            lazni["v"] = "sporo"
            pg.click("#radnje .radnja[data-v=render]")
            pg.wait_for_selector(".posao.radi")
            pg.wait_for_function("document.querySelector('#posao .faza').textContent.includes('%')", timeout=20000)
            assert "Renderiram reel_v9.mp4" in pg.text_content("#posao .faza")
            assert pg.is_disabled("#radnje .radnja[data-v=pregled]")      # jedan posao u isto vrijeme
            assert not pg.is_hidden("#posaoChip") and "Render" in pg.text_content("#posaoChip")
            pg.click("#posao .zaustavi")
            pg.wait_for_selector(".posao.zaustavljeno")
            assert "maknuto nedovršeno: reel_v9.mp4" in pg.text_content("#posao")
            assert pg.is_hidden("#posaoChip")
            pg.click("#posao button:has-text('U redu')")
            pg.wait_for_function("!document.querySelector('#posao .posao')")
            # gotovo → nova verzija u materijalima, gumb ▶ je pusti
            lazni["v"] = "brzo"
            (proj / "reel_v9.mp4").unlink(missing_ok=True)
            pg.click("#radnje .radnja[data-v=pregled]")
            pg.wait_for_selector(".posao.gotovo", timeout=20000)
            pg.wait_for_function("document.querySelector('#poruka').textContent.includes('gotov')")
            pg.wait_for_selector("#videi li[data-f='reel_v9.mp4']")
            pg.click("#posao .rez button")
            pg.wait_for_function("document.querySelector('#videi li.akt').dataset.f === 'reel_v9.mp4'")
            # greška → „Pošalji Claudeu" upiše naredbu s porukom alata
            lazni["v"] = "greska"
            pg.click("#posao button:has-text('U redu')")
            pg.click("#radnje .radnja[data-v=render]")
            pg.wait_for_selector(".posao.greska", timeout=20000)
            assert "10–90 s" in pg.text_content("#posao .gr")
            pg.click("#posao button:has-text('Pošalji Claudeu')")
            pg.wait_for_selector("#naredbeLista li")
            assert "Render sa stranice nije uspio" in pg.text_content("#naredbeLista li")
            assert "10–90 s" in pg.text_content("#naredbeLista li")
            pg.wait_for_function("!document.querySelector('#posao .posao')")
            # početna: dok posao radi, traka u zaglavlju vodi na projekt
            lazni["v"] = "sporo"
            pg.click("#radnje .radnja[data-v=render]")
            pg.wait_for_selector(".posao.radi")
            pg.goto(base + "/")
            pg.wait_for_selector(".pk")
            pg.wait_for_function("!document.querySelector('#posaoChip').hidden")
            assert pg.get_attribute("#posaoChip", "href") == f"#/p/{pid}"
            assert errs == []
            b.close()
    finally:
        srv.poslovi.zaustavi_sve()
        srv.shutdown()
        srv.server_close()


def test_gotovo_tek_s_rezultatom(podaci, tmp_path, lazni, monkeypatch):
    """Stranica čita stanje bez brave: „gotovo" se ne smije vidjeti prije popisa novih videa (na zaposlenom
    Windowsu pregled projekta traje, pa je CI vidio gotovo s praznim rezultatom)."""
    proj = projekt_za_render(tmp_path / "Videi" / "Spor pregled")
    stvarni = poslovi.Poslovi._novi_videi

    def spor(self, proj, prije):
        time.sleep(1.0)
        return stvarni(self, proj, prije)

    monkeypatch.setattr(poslovi.Poslovi, "_novi_videi", spor)
    p = poslovi.Poslovi()
    p.pokreni(proj, "render", "abc")
    kraj = time.time() + 30
    while time.time() < kraj:
        st = p.stanje()
        if st["stanje"] != "radi":
            assert st["rezultat"] == ["reel_v9.mp4"], st
            break
        time.sleep(0.02)
    else:
        pytest.fail("posao nije završio")
