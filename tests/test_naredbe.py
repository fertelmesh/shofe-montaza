"""Naredbe sa stranice (M6.1c1): red čekanja naredbe.json, naredbe.py za Claudea, API stranice i polje u pregledniku."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import naredbe as N  # noqa: E402
import stranica as S  # noqa: E402
from test_stranica import get, napravi_projekt, podaci, server  # noqa: E402,F401 — fiksture


def test_dodaj_popis_radim_gotovo(podaci, tmp_path):
    proj = tmp_path / "Reel čćž"
    proj.mkdir()
    a = N.dodaj("  makni ovaj dio  ", proj, {"video": "reel_v3.mp4", "vrijeme": 42.346, "isjecak": "K2",
                                            "zlo": "<script>"})
    b = N.dodaj("napravi novi reel iz C:/Snimke")
    assert (a["id"], b["id"]) == ("N1", "N2")
    assert a["tekst"] == "makni ovaj dio" and a["status"] == "ceka" and a["naziv"] == "Reel čćž"
    assert a["kontekst"] == {"video": "reel_v3.mp4", "verzija": 3, "vrijeme": 42.35, "isjecak": "K2"}
    assert b["projekt"] is None and b["kontekst"] == {}
    assert "vrijeme gotovog videa v3" in N.opis_konteksta(a) and "isječak K2" in N.opis_konteksta(a)
    assert [n["id"] for n in N.popis()] == ["N1", "N2"]
    assert [n["id"] for n in N.popis(proj)] == ["N1"]
    assert [n["id"] for n in N.popis(samo_projekt=True)] == ["N2"]
    N.oznaci("n1", "radi")
    assert N.popis(proj)[0]["status"] == "radi"
    N.oznaci("N1", "gotovo", "Maknuo sam 0:40–0:48, nova verzija v4.")
    assert [n["id"] for n in N.popis()] == ["N2"]
    g = N.popis(proj, sve=True)[0]
    assert g["status"] == "gotovo" and g["odgovor"].startswith("Maknuo") and g["odgovoreno"]
    # datoteka je čitljiv UTF-8 JSON, bez ostataka privremene datoteke i brave
    d = json.loads(N.put().read_text(encoding="utf-8"))
    assert d["sljedeci"] == 3 and len(d["naredbe"]) == 2
    assert not (podaci / "naredbe.json.novo").exists() and not (podaci / "naredbe.lock").exists()


def test_provjere_i_povuci(podaci, tmp_path):
    with pytest.raises(N.Greska, match="prazna"):
        N.dodaj("   ")
    with pytest.raises(N.Greska, match="preduga"):
        N.dodaj("x" * (N.NAJVISE_ZNAKOVA + 1))
    assert N.ocisti_kontekst({"video": "../../tajno.mp4", "vrijeme": 3}) == {}
    assert N.ocisti_kontekst({"video": "C:/x.mp4"}) == {}
    assert N.ocisti_kontekst({"video": "source.mp4", "vrijeme": True}) == {"video": "source.mp4"}
    assert N.ocisti_kontekst({"video": "isjecci/K1_a.mp4", "vrijeme": 2}) == {"video": "isjecci/K1_a.mp4", "vrijeme": 2.0}
    assert N.ocisti_kontekst({"isjecak": "K1; rm"}) == {}
    p1, p2 = tmp_path / "a", tmp_path / "b"
    n = N.dodaj("skrati na 45 s", p1)
    with pytest.raises(N.Greska, match="nije za ovaj projekt"):
        N.povuci(n["id"], p2)
    N.oznaci(n["id"], "radi")
    with pytest.raises(N.Greska, match="već počeo"):
        N.povuci(n["id"], p1)
    m = N.dodaj("drugi naslov", p1)
    N.povuci(m["id"], p1)
    assert [x["id"] for x in N.popis(p1)] == [n["id"]]
    with pytest.raises(N.Greska, match="nema naredbe"):
        N.oznaci("N99", "gotovo")
    # povučeni broj se ne koristi ponovno
    assert N.dodaj("treća")["id"] == "N3"
    # pokvarena datoteka ne ruši ništa
    N.put().write_text("{ne valja", encoding="utf-8")
    assert N.popis() == [] and N.dodaj("nova")["id"] == "N1"


def test_brava_i_stari_gotovi(podaci, monkeypatch):
    # zastarjela brava (prekinut proces) se makne
    podaci.mkdir(parents=True, exist_ok=True)
    lock = podaci / N.BRAVA
    lock.write_text("123", encoding="utf-8")
    old = time.time() - 60
    os.utime(lock, (old, old))
    assert N.dodaj("ide")["id"] == "N1"
    # svježa brava → čeka pa javi grešku
    lock.write_text("123", encoding="utf-8")
    with pytest.raises(N.Greska, match="zaključan"):
        with N._brava(cekaj=0.2):
            pass
    lock.unlink()
    # istovremeni pisci (dretve) ne gube naredbe
    errs = []

    def pisi(i):
        try:
            for j in range(5):
                N.dodaj(f"naredba {i}-{j}")
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=pisi, args=(i,)) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs
    ids = [n["id"] for n in N.popis()]
    assert len(ids) == 21 and len(set(ids)) == 21
    # gotove se čuvaju do granice
    monkeypatch.setattr(N, "CUVAJ_GOTOVIH", 5)
    for nid in ids:
        N.oznaci(nid, "gotovo")
    assert len(N.popis(sve=True)) == 5


def test_cli(podaci, tmp_path):
    env = dict(os.environ, SHOFE_PODACI=str(podaci), PYTHONIOENCODING="utf-8")
    proj = tmp_path / "Reel"
    proj.mkdir()

    def run(*a):
        r = subprocess.run([sys.executable, str(SCRIPTS / "naredbe.py"), *a], capture_output=True, text=True,
                           encoding="utf-8", env=env, cwd=str(SCRIPTS))
        return r.returncode, r.stdout + r.stderr
    assert run() == (0, "Nema naredbi sa stranice koje čekaju.\n")
    N_ = N.dodaj("makni „ovo” čćž", proj, {"video": "source.mp4", "vrijeme": 75.5})
    code, out = run()
    assert code == 0 and N_["id"] in out and "„makni „ovo” čćž”" in out
    assert "source.mp4 na 01:15.50 (vrijeme izvorne snimke)" in out and str(proj.resolve()) in out
    assert "Otvoreno: 1" in out
    assert run("radim", "N1")[0] == 0 and "Claude radi" in run()[1]
    code, out = run("gotovo", "N1", "Maknuo", "sam", "dio.")
    assert code == 0 and "Maknuo sam dio." in out
    assert "Nema naredbi" in run()[1]
    assert "odgovor: Maknuo sam dio." in run("--sve")[1]
    code, out = run("gotovo", "N7")
    assert code == 1 and "nema naredbe N7" in out


def test_api_naredbe(server):
    srv, proj = server
    pid = S.proj_id(proj)
    H = {"X-Shofe": "1", "Content-Type": "application/json"}

    def post(path, d, headers=H):
        c, _, b = get(srv, path, headers=headers, method="POST", data=json.dumps(d).encode("utf-8"))
        return c, json.loads(b) if b[:1] == b"{" else b

    c, d = post("/api/naredba", {"tekst": "makni ovaj dio", "p": pid,
                                  "kontekst": {"video": "reel_v2.mp4", "vrijeme": 3.21}})
    assert c == 200 and d["ok"] and d["id"] == "N1"
    assert d["naredbe"][0]["gledao"].startswith("reel_v2.mp4 na 00:03.21") and "projekt" not in d["naredbe"][0]
    assert d["naredbe"][0]["pid"] == pid
    assert N.popis(proj)[0]["kontekst"]["verzija"] == 2
    c, d = post("/api/naredba", {"tekst": "novi reel iz C:/Snimke", "p": "", "kontekst": {"video": "x.mp4"}})
    assert c == 200 and d["id"] == "N2" and N.popis(samo_projekt=True)[0]["kontekst"] == {}
    # početna: sve otvorene; projekt: samo njegove
    c, _, b = get(srv, "/api/naredbe")
    assert [n["id"] for n in json.loads(b)["naredbe"]] == ["N1", "N2"]
    c, _, b = get(srv, f"/api/naredbe?p={pid}")
    d = json.loads(b)
    assert [n["id"] for n in d["naredbe"]] == ["N1"] and d["otvorene_sve"] == 2
    assert get(srv, "/api/naredbe?p=ffffffffff")[0] == 404
    # loši zahtjevi
    assert post("/api/naredba", {"tekst": "  ", "p": pid})[0] == 400
    assert post("/api/naredba", {"tekst": 5})[0] == 400
    assert post("/api/naredba", {"tekst": "x", "p": "ffffffffff"})[0] == 404
    assert post("/api/naredba", {"tekst": "x"}, headers={"Content-Type": "application/json"})[0] == 403
    c, _, _ = get(srv, "/api/naredba", headers={"X-Shofe": "1", "Host": "zlo.com"}, method="POST", data=b"{}")
    assert c == 403
    # povuci
    assert post("/api/naredba/N9/povuci", {"p": pid})[0] == 404
    assert post("/api/naredba/zlo/povuci", {"p": pid})[0] == 400
    N.oznaci("N1", "radi")
    c, d = post("/api/naredba/N1/povuci", {"p": pid})
    assert c == 409 and "već počeo" in d["greska"]
    c, d = post("/api/naredba/N2/povuci", {"p": ""})
    assert c == 200 and [n["id"] for n in d["naredbe"]] == ["N1"]
    # gotova naredba ostane na stranici projekta s odgovorom
    N.oznaci("N1", "gotovo", "Gotovo, v3.")
    c, _, b = get(srv, f"/api/naredbe?p={pid}")
    d = json.loads(b)
    assert d["naredbe"][0]["status"] == "gotovo" and d["naredbe"][0]["odgovor"] == "Gotovo, v3."
    assert d["otvorene_sve"] == 0


def test_naredbe_u_pregledniku(server):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("nema Playwrighta")
    srv, proj = server
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    pid = S.proj_id(proj)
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
        pg.wait_for_selector("#naredbaTekst")
        pg.wait_for_function("document.querySelector('#video').readyState >= 1")
        pg.evaluate("document.querySelector('#video').currentTime = 2.5")
        pg.wait_for_function("document.querySelector('#naredbaUzTekst').textContent.includes('0:02.5')")
        assert "u v2" in pg.text_content("#naredbaUzTekst")
        # prazna se ne šalje
        pg.click("#naredbaPosalji")
        assert "Napiši naredbu" in pg.text_content("#poruka") and N.popis() == []
        pg.fill("#naredbaTekst", "Makni ovaj dio „ovdje”")
        pg.press("#naredbaTekst", "Control+Enter")
        pg.wait_for_selector("#naredbeLista li[data-id=N1]")
        n = N.popis(proj)[0]
        assert n["tekst"] == "Makni ovaj dio „ovdje”" and n["kontekst"]["video"] == "reel_v2.mp4"
        assert abs(n["kontekst"]["vrijeme"] - 2.5) < 0.05 and n["kontekst"]["verzija"] == 2
        assert pg.input_value("#naredbaTekst") == ""
        assert "čeka Claudea" in pg.text_content("#naredbeLista li[data-id=N1] .st")
        assert "napravi što sam napisao na stranici" in pg.text_content("#naredbeSavjet")
        # bez trenutka
        pg.uncheck("#naredbaUz")
        pg.fill("#naredbaTekst", "skrati na 45 s")
        pg.click("#naredbaPosalji")
        pg.wait_for_selector("#naredbeLista li[data-id=N2]")
        assert N.popis(proj)[1]["kontekst"] == {}
        assert pg.locator("#naredbeLista li").first.get_attribute("data-id") == "N2"   # najnovija gore
        # povuci N2
        pg.click("#naredbeLista li[data-id=N2] .povuci")
        pg.wait_for_selector("#naredbeLista li[data-id=N2]", state="detached")
        assert [x["id"] for x in N.popis()] == ["N1"]
        # Claude radi → gotovo: stranica sama osvježi stanje i materijale (nova verzija v3)
        N.oznaci("N1", "radi")
        pg.wait_for_function("document.querySelector('#naredbeLista li[data-id=N1] .st').textContent === 'Claude radi'",
                             timeout=10000)
        assert pg.locator("#naredbeLista li[data-id=N1] .povuci").count() == 0
        (proj / "reel_v3.mp4").write_bytes((proj / "reel_v2.mp4").read_bytes())
        N.oznaci("N1", "gotovo", "Maknuo sam 0:02–0:04, nova verzija v3.")
        pg.wait_for_selector("#naredbeLista li[data-id=N1].gotovo", timeout=10000)
        assert "Claude: Maknuo sam" in pg.text_content("#naredbeLista li[data-id=N1] .odg")
        pg.wait_for_selector("#videi li[data-f='reel_v3.mp4']", timeout=10000)
        assert pg.locator("#naredbeSavjet .savjet-nar").count() == 0
        assert pg.locator("#videi li.akt").get_attribute("data-f") == "reel_v2.mp4"   # video koji gleda ostaje
        # početna: polje bez projekta, otvorene naredbe svih projekata s vezom na projekt
        N.dodaj("još nešto", proj)
        pg.goto(base + "/#/")
        pg.wait_for_selector(".pocetna-nar #naredbeLista li[data-id=N3]")
        assert pg.locator(".pocetna-nar #naredbeLista li[data-id=N3] a").get_attribute("href") == f"#/p/{pid}"
        assert pg.locator("#naredbaUz").count() == 0
        pg.fill("#naredbaTekst", "napravi reel iz C:/Snimke")
        pg.click("#naredbaPosalji")
        pg.wait_for_selector("#naredbeLista li[data-id=N4]")
        assert N.popis(samo_projekt=True)[0]["tekst"] == "napravi reel iz C:/Snimke"
        assert errs == []
        b.close()
