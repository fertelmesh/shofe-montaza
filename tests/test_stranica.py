"""Lokalna stranica (M6.1a, stranica.py): registar projekata, traženje, podaci projekta, valni oblik s tišinama,
poslužitelj (Range za video, Host, POST samo s X-Shofe), pokretanje u pozadini i stranica u pregledniku."""
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import stranica as S  # noqa: E402

BEZ_PROXYJA = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@pytest.fixture()
def podaci(tmp_path, monkeypatch):
    d = tmp_path / "podaci"
    monkeypatch.setenv("SHOFE_PODACI", str(d))
    return d


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def tonovi(path, dijelovi, w=360, h=640):
    """Video s tonom u zadanim dijelovima [(od, do)] i tišinom između (sintetski, poznate tišine)."""
    dur = max(b for _, b in dijelovi) + 1.0
    expr = "+".join(f"between(t\\,{a}\\,{b})" for a, b in dijelovi)   # zarez u filteru mora biti \\,
    ffmpeg("-f", "lavfi", "-i", f"color=c=0x336699:s={w}x{h}:r=25:d={dur}",
           "-f", "lavfi", "-i", f"aevalsrc=0.5*sin(2*PI*220*t)*({expr}):s=48000:d={dur}",
           "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path)
    return dur


def napravi_projekt(proj, s_isjeccima=True):
    """Mali projekt: source.mp4 (ton 0–3 s i 4–7 s), reel_v1.mp4 + v2 s nazivom, isječak K1 renderiran,
    naslovna, analiza s tišinom i trenutkom, isjecci.json s tri statusa."""
    proj.mkdir(parents=True)
    dur = tonovi(proj / "source.mp4", [(0, 3), (4, 7)])
    shutil.copy(proj / "source.mp4", proj / "reel_v1.mp4")
    tonovi(proj / "reel_v2.mp4", [(0, 2), (3.2, 5)])
    (proj / "verzije").mkdir()
    for v in (1, 2):
        (proj / "verzije" / f"edit_v{v}.json").write_text("{}", encoding="utf-8")
    (proj / "verzije" / "verzije.json").write_text(json.dumps({"verzije": {
        "1": {"datoteka": "reel_v1.mp4", "datum": "2026-11-28T10:00:00", "trajanje": 8.0},
        "2": {"datoteka": "reel_v2.mp4", "datum": "2026-11-29T10:00:00", "trajanje": 6.0, "naziv": "kraći uvod"}},
        "gledano": 2}), encoding="utf-8")
    (proj / "project.json").write_text(json.dumps({"format": "9:16", "duration": dur, "clips": [
        {"file": str(proj.parent / "klipovi" / "a.mp4"), "start": 0, "dur": dur, "w": 360, "h": 640}]}),
        encoding="utf-8")
    (proj / "edit.json").write_text(json.dumps({"hook": "Klima smrdi? Očisti je", "stil": "suncani"},
                                               ensure_ascii=False), encoding="utf-8")
    (proj / "analiza.json").write_text(json.dumps({
        "trajanje": dur, "tisine": [{"od": 3.0, "do": 4.0, "trajanje": 1.0}],
        "trenuci": [{"od": 1, "do": 3, "vrsta": "hook", "ocjena": 5, "opis": "Jak početak"}],
        "teme": [{"od": 0, "do": 7, "naslov": "Čišćenje", "sazetak": ""}]}, ensure_ascii=False), encoding="utf-8")
    (proj / "transcript.txt").write_text("Bok čćž", encoding="utf-8")
    ffmpeg("-f", "lavfi", "-i", "color=c=red:s=108x192", "-frames:v", "1", proj / "reel_v2.naslovna_9x16.jpg")
    if s_isjeccima:
        (proj / "isjecci").mkdir()
        shutil.copy(proj / "reel_v2.mp4", proj / "isjecci" / "K1_klima.mp4")
        (proj / "isjecci.json").write_text(json.dumps({"isjecci": [
            {"id": "K1", "od": 0.5, "do": 6.5, "trajanje": 6.0, "ocjena": 9, "razlog": "Jak početak", "naslov": "Klima",
             "status": "odobren", "tekst": "Znate li " * 100, "render": {"datoteka": "isjecci/K1_klima.mp4"}},
            {"id": "K2", "od": 1.0, "do": 4.0, "ocjena": 6, "razlog": "<b>zlo</b>", "status": "odbacen",
             "napomena_marka": "predugo"},
            {"id": "K3", "od": 2.0, "do": 5.0, "status": "prijedlog"},
            {"id": "K4"}]}, ensure_ascii=False), encoding="utf-8")
    return proj


# ---------------------------------------------------------------- registar i traženje

def test_registar_zapamti_zaboravi(podaci, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    assert S.zapamti([a, b, a], "mape") == 2
    assert S.zapamti([a], "mape") == 0
    S.zapamti_projekt(tmp_path / "p")
    reg = S.ucitaj_registar()
    assert len(reg["mape"]) == 2 and len(reg["projekti"]) == 1
    assert S.zaboravi([a, tmp_path / "p"]) == 2
    reg = S.ucitaj_registar()
    assert reg["mape"] == [str(b.resolve())] and reg["projekti"] == []
    # pokvaren registar ne ruši ništa
    S.registar_path().write_text("{pokvareno", encoding="utf-8")
    assert S.ucitaj_registar() == {"projekti": [], "mape": []}


def test_nadi_projekte(podaci, tmp_path):
    root = tmp_path / "Videi čćž"
    for rel, f in [("reel1", "project.json"), ("2026/epizoda 3", "sinkro.json"), ("a/b/c/predubok", "project.json"),
                   ("_tmp/skriven", "project.json"), ("reel1/isjecci/x", "project.json")]:
        (root / rel).mkdir(parents=True)
        (root / rel / f).write_text("{}", encoding="utf-8")
    (root / "prazno").mkdir()
    vani = tmp_path / "vani"
    vani.mkdir()
    (vani / "project.json").write_text("{}", encoding="utf-8")
    S.zapamti([root], "mape")
    S.zapamti([vani, root / "reel1", tmp_path / "obrisan"], "projekti")
    found = S.nadi_projekte()
    names = sorted(p.name for _, p in found)
    assert names == ["epizoda 3", "reel1", "vani"]          # bez duplikata, bez predubokog, bez _tmp, bez obrisanog
    ids = [i for i, _ in found]
    assert len(set(ids)) == 3 and all(len(i) == 10 for i in ids)
    assert S.proj_id(root / "reel1") == S.proj_id(str(root / "reel1") + os.sep)


def test_prepare_zapamti_projekt(podaci, tmp_path):
    clips = tmp_path / "klipovi"
    clips.mkdir()
    shutil.copy(FIX / "klip2.mp4", clips / "k.mp4")
    proj = tmp_path / "moj reel"
    r = subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    assert [p for _, p in S.nadi_projekte()] == [proj.resolve()]


def test_siguran_put(tmp_path):
    proj = tmp_path / "p"
    (proj / "isjecci").mkdir(parents=True)
    (proj / "a.mp4").write_bytes(b"x")
    (proj / "isjecci" / "K1.mp4").write_bytes(b"x")
    (proj / ".skriveno").write_bytes(b"x")
    (tmp_path / "tajna.txt").write_text("x")
    assert S.siguran_put(proj, "a.mp4") == (proj / "a.mp4").resolve()
    assert S.siguran_put(proj, "isjecci/K1.mp4") is not None
    for bad in ["../tajna.txt", "isjecci/../../tajna.txt", "/etc/passwd", "C:/Windows/win.ini", "..\\tajna.txt",
                ".skriveno", "", "isjecci", "nema.mp4", "isjecci//K1.mp4", "./a.mp4"]:
        assert S.siguran_put(proj, bad) is None, bad


# ---------------------------------------------------------------- podaci projekta

def test_sazetak_i_detalji(podaci, tmp_path):
    proj = napravi_projekt(tmp_path / "SF klima čćž")
    s = S.sazetak("abc", proj)
    assert s["format"] == "9:16" and s["hook"] == "Klima smrdi? Očisti je" and s["verzija"] == 2
    assert s["isjecci"] == {"ukupno": 3, "odobreno": 1, "odbaceno": 1}      # K4 bez vremena se preskače
    assert s["koraci"]["priprema"] and s["koraci"]["render"] and s["koraci"]["analiza"] and not s["koraci"]["sinkro"]
    assert s["slicica"]
    d = S.detalji("abc", proj)
    vs = [(v["datoteka"], v["vrsta"]) for v in d["videi"]]
    assert vs == [("reel_v2.mp4", "verzija"), ("reel_v1.mp4", "verzija"), ("isjecci/K1_klima.mp4", "isjecak"),
                  ("source.mp4", "izvor")]
    assert d["videi"][0]["naslov"] == "v2 · kraći uvod" and d["videi"][0]["gledano"]
    assert d["snimke"][0]["ime"] == "a.mp4" and not d["snimke"][0]["postoji"]
    assert "reel_v2.naslovna_9x16.jpg" in [x["datoteka"] for x in d["slike"]]
    assert "transcript.txt" in [x["datoteka"] for x in d["datoteke"]]
    k1 = d["isjecci_popis"][0]
    assert k1["video"] == "isjecci/K1_klima.mp4" and k1["tekst"].endswith("…") and len(k1["tekst"]) <= 401
    assert d["isjecci_popis"][1]["napomena"] == "predugo"
    assert d["trenuci"][0]["vrsta"] == "hook" and not d["karta"]


def test_epizoda_iz_sinkro(podaci, tmp_path):
    proj = tmp_path / "ep"
    proj.mkdir()
    cam = tmp_path / "kam1.mp4"
    cam.write_bytes(b"x")
    (proj / "sinkro.json").write_text(json.dumps({"trajanje": 3600, "izvori": [
        {"ime": "kam1.mp4", "datoteka": str(cam), "trajanje": 3600, "glavni": True},
        {"ime": "zvuk.wav", "datoteka": str(tmp_path / "zvuk.wav"), "trajanje": 3601}]}), encoding="utf-8")
    s = S.sazetak("x", proj)
    assert s["vrsta"] == "epizoda" and s["trajanje"] == 3600 and s["koraci"]["sinkro"] and not s["slicica"]
    d = S.detalji("x", proj)
    assert [(x["ime"], x["postoji"], x.get("glavni")) for x in d["snimke"]] == [("kam1.mp4", True, True),
                                                                               ("zvuk.wav", False, False)]
    assert d["videi"] == []


def test_valni_oblik_tisine_i_predmemorija(podaci, tmp_path, monkeypatch):
    proj = napravi_projekt(tmp_path / "p", s_isjeccima=False)
    src = S.valni_oblik(proj, "source.mp4")
    assert src["izvor_tisina"] == "analiza.json" and src["tisine"] == [{"od": 3.0, "do": 4.0, "trajanje": 1.0}]
    assert src["korak"] == pytest.approx(0.1, abs=0.01) and len(src["v"]) == pytest.approx(80, abs=2)
    v = np.array(src["v"])
    assert v[5:25].min() > 60 and v[32:38].max() < 15          # ton glasan, tišina tiha
    r2 = S.valni_oblik(proj, "reel_v2.mp4")                    # nije izvor: tišine izmjerene ovdje
    assert r2["izvor_tisina"] == "izmjereno"
    t = [x for x in r2["tisine"] if x["od"] < 3]
    assert len(t) == 1 and t[0]["od"] == pytest.approx(2.0, abs=0.15) and t[0]["do"] == pytest.approx(3.2, abs=0.15)
    assert S.valni_oblik(proj, "../x.mp4") is None and S.valni_oblik(proj, "transcript.txt") is None

    import analyze as A
    monkeypatch.setattr(A, "decode_audio", lambda *a, **k: (_ for _ in ()).throw(AssertionError("nema predmemorije")))
    assert S.valni_oblik(proj, "reel_v2.mp4") == r2            # iz _tmp/stranica
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    an["tisine"] = []
    (proj / "analiza.json").write_text(json.dumps(an), encoding="utf-8")
    os.utime(proj / "analiza.json", (1e9, 2e9))
    with pytest.raises(AssertionError):                        # nova analiza → ponovno mjerenje
        S.valni_oblik(proj, "source.mp4")


def test_dugi_valni_oblik_ima_10_stupaca_u_sekundi():
    import pregled as P
    db = np.full(int(3600 / 0.05), -20.0, np.float32)
    assert len(P.envelope(db, 0.05, 3600)["v"]) == P.MAX_TOCAKA              # karta videa: kao prije
    assert len(P.envelope(db, 0.05, 3600, najvise=S.TOCAKA_NAJVISE)["v"]) == 36000


def test_slicica(podaci, tmp_path):
    proj = napravi_projekt(tmp_path / "p", s_isjeccima=False)
    assert S.slicica(proj)[:2] == b"\xff\xd8"                  # naslovna
    (proj / "reel_v2.naslovna_9x16.jpg").unlink()
    b = S.slicica(proj)                                        # kadar iz source.mp4, predmemorija
    assert b[:2] == b"\xff\xd8" and (proj / "_tmp" / "stranica" / "slicica.jpg").is_file()
    assert S.slicica(proj) == b


# ---------------------------------------------------------------- poslužitelj

@pytest.fixture()
def server(podaci, tmp_path):
    proj = napravi_projekt(tmp_path / "Videi" / "SF klima čćž")
    S.zapamti([tmp_path / "Videi"], "mape")
    srv = S.Shofe((S.HOST, 0))
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield srv, proj
    srv.shutdown()
    srv.server_close()


def get(srv, path, headers=None, method="GET", data=None):
    port = srv.server_address[1]
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {}, method=method, data=data)
    try:
        with BEZ_PROXYJA.open(req, timeout=20) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_api(server):
    srv, proj = server
    st, h, body = get(srv, "/")
    assert st == 200 and "text/html" in h["Content-Type"] and b"SHO" in body and "Content-Security-Policy" in h
    d = json.loads(get(srv, "/api/projekti")[2])
    assert [p["naziv"] for p in d["projekti"]] == ["SF klima čćž"]
    pid = d["projekti"][0]["id"]
    det = json.loads(get(srv, f"/api/projekt/{pid}")[2])
    assert det["put"] == str(proj.resolve()) and len(det["videi"]) == 4
    val = json.loads(get(srv, f"/api/valni/{pid}?f=reel_v2.mp4")[2])
    assert val["tisine"] and val["v"]
    assert get(srv, f"/api/valni/{pid}?f=..%2Fx.mp4")[0] == 404
    assert get(srv, "/api/projekt/0000000000")[0] == 404
    st, h, b = get(srv, f"/slicica/{pid}")
    assert st == 200 and h["Content-Type"] == "image/jpeg" and b[:2] == b"\xff\xd8"
    assert json.loads(get(srv, "/api/ping")[2])["shofe"]


def test_datoteke_i_raspon(server):
    srv, proj = server
    pid = S.proj_id(proj)
    full = (proj / "reel_v1.mp4").read_bytes()
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4")
    assert st == 200 and b == full and h["Accept-Ranges"] == "bytes" and h["Content-Type"] == "video/mp4"
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4", {"Range": "bytes=100-199"})
    assert st == 206 and b == full[100:200] and h["Content-Range"] == f"bytes 100-199/{len(full)}"
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4", {"Range": "bytes=1000-"})
    assert st == 206 and b == full[1000:]
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4", {"Range": "bytes=-50"})
    assert st == 206 and b == full[-50:]
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4", {"Range": f"bytes={len(full)}-"})
    assert st == 416 and h["Content-Range"] == f"bytes */{len(full)}"
    st, h, b = get(srv, f"/f/{pid}/reel_v1.mp4", method="HEAD")
    assert st == 200 and b == b"" and int(h["Content-Length"]) == len(full)
    assert get(srv, f"/f/{pid}/isjecci/K1_klima.mp4")[0] == 200
    assert get(srv, f"/f/{pid}/transcript.txt")[2].decode("utf-8") == "Bok čćž"
    (proj.parent / "tajna.txt").write_text("tajna")
    for bad in ["../tajna.txt", "..%2Ftajna.txt", "%2E%2E/tajna.txt", "verzije/../../tajna.txt", "nema.mp4"]:
        assert get(srv, f"/f/{pid}/{bad}")[0] in (403, 404), bad
    (proj / "x.py").write_text("print(1)")
    assert get(srv, f"/f/{pid}/x.py")[0] == 404                # samo poznate vrste datoteka


def test_sigurnost(server):
    srv, _ = server
    port = srv.server_address[1]
    assert get(srv, "/api/projekti", {"Host": "zlo.example.com"})[0] == 403        # DNS rebinding
    assert get(srv, "/api/projekti", {"Host": f"localhost:{port}"})[0] == 200
    assert get(srv, "/api/osvjezi", method="POST", data=b"")[0] == 403              # bez X-Shofe
    assert get(srv, "/api/osvjezi", {"X-Shofe": "1"}, method="POST", data=b"")[0] == 200
    assert get(srv, "/api/zaustavi", {"X-Shofe": "1", "Host": "zlo.example.com"}, method="POST", data=b"")[0] == 403


# ---------------------------------------------------------------- pokretanje u pozadini

def test_pokreni_stanje_zaustavi(podaci, tmp_path):
    proj = napravi_projekt(tmp_path / "Videi" / "reel")

    def st(*args):
        r = subprocess.run([sys.executable, str(SCRIPTS / "stranica.py"), *map(str, args)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    port = 18765 + os.getpid() % 500
    try:
        out = st(tmp_path / "Videi", "--bez-otvaranja", "--port", port)
        assert "pokrenuta u pozadini" in out and "Projekata: 1" in out
        stanje = json.loads((podaci / "stranica.json").read_text(encoding="utf-8"))
        assert port <= stanje["port"] <= port + 10
        out = st("--bez-otvaranja")                             # drugi put: već radi, isti port
        assert "već radi" in out and f":{stanje['port']}" in out
        out = st("--stanje")
        assert "Stranica radi" in out and str(proj.resolve()) in out
        assert "zaustavljena" in st("--zaustavi")
        assert "ne radi" in st("--stanje")
    finally:
        stanje = podaci / "stranica.json"
        if stanje.exists():   # da proces ne ostane visjeti ako je test pao
            try:
                pid = json.loads(stanje.read_text(encoding="utf-8"))["pid"]
                os.kill(pid, 9 if os.name != "nt" else 1)
            except (OSError, ValueError, KeyError):
                pass
    assert "Maknuto s popisa: 1" in st("--zaboravi", tmp_path / "Videi")


# ---------------------------------------------------------------- u pregledniku

def test_stranica_u_pregledniku(server):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("nema Playwrighta")
    srv, proj = server
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch(args=["--no-proxy-server"])
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"Chromium se ne pokreće: {e}")
        pg = b.new_page(viewport={"width": 1400, "height": 900}, bypass_csp=True)   # wait_for_function = eval
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(base + "/")
        pg.wait_for_selector(".pk")
        assert pg.locator(".pk").count() == 1
        assert "Klima smrdi" in pg.text_content(".pk .hook")
        assert "isječci 1/2 odobreno" in pg.text_content(".pk")
        pg.fill("#trazi", "nema-toga")
        assert pg.locator(".pk").count() == 0
        pg.fill("#trazi", "klima")
        pg.locator(".pk").click()
        pg.wait_for_selector("#isjecci .kartica")
        pg.wait_for_function("document.querySelector('#tisineInfo').textContent.includes('tišin')")
        assert pg.locator("#videi li").count() == 4
        assert pg.locator("#videi li.akt").get_attribute("data-f") == "reel_v2.mp4"   # verzija koju gledaš
        assert pg.locator("#isjecci .kartica").count() == 3
        assert "<b>zlo</b>" in pg.text_content(".kartica[data-id=K2]")             # tekst, ne HTML
        pg.wait_for_function("document.querySelector('#video').readyState >= 1")
        # pusti isječak: prebaci na izvornu snimku, skoči na početak isječka, svira
        pg.locator(".kartica[data-id=K3] .pusti").click()
        pg.wait_for_function("document.querySelector('#video').src.endsWith('/source.mp4')")
        pg.wait_for_function("Math.abs(document.querySelector('#video').currentTime - 2.0) < 0.6")
        pg.wait_for_function("document.querySelector('#tisineInfo').textContent.startsWith('1 tišina')")  # analiza.json
        pg.evaluate("document.querySelector('#video').pause(); document.querySelector('#video').currentTime = 0.5")
        pg.wait_for_timeout(200)
        pg.click("#sljedeca")
        pg.wait_for_timeout(200)
        assert pg.evaluate("document.querySelector('#video').currentTime") == pytest.approx(2.6, abs=0.05)
        pg.click("#sljedeca")                                   # nema dalje: ostaje
        assert pg.evaluate("document.querySelector('#video').currentTime") == pytest.approx(2.6, abs=0.05)
        # klik na valni oblik skače
        box = pg.locator("#valCijeli").bounding_box()
        pg.mouse.click(box["x"] + box["width"] * 0.75, box["y"] + box["height"] / 2)
        pg.wait_for_timeout(200)
        assert pg.evaluate("document.querySelector('#video').currentTime") == pytest.approx(6.0, abs=0.4)
        nacrtano = pg.evaluate("""(() => { const c = document.querySelector('#valDio');
            const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n / (d.length / 4); })()""")
        assert nacrtano > 0.2                                   # valni oblik je nacrtan
        pg.locator("#videi li[data-f='reel_v1.mp4']").click()
        pg.wait_for_function("document.querySelector('#video').src.endsWith('/reel_v1.mp4')")
        pg.wait_for_timeout(300)
        assert errs == []
        pg.goto(base + "/#/p/0000000000")
        pg.wait_for_selector(".greska")
        assert [e for e in errs if "404" not in e] == []
        b.close()
