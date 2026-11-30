"""M6.1d: epizoda Sunčani4M na Shofe stranici — kamere i zasebni zvuk iz sinkro.json u materijalima,
govornici, kamera u programu, pjesme i poglavlja kao trake ispod valnog oblika, „isti trenutak" u drugoj kameri."""
import json
import threading

import pytest

from test_stranica import ROOT, get, podaci, tonovi  # noqa: F401  (fixture podaci)

import stranica as S  # noqa: E402

POCETAK = 1.0          # rezija.json: source.mp4 počinje 1 s nakon početka glavnog zvuka
POMAK_B = 2.5          # kamera B krenula 2,5 s nakon glavnog
BRZINA_B = 1.0001      # sat kamere B malo brži


def napravi_epizodu(base):
    """Mala epizoda: source.mp4 (program), dvije kamere (mp4), zasebni zvuk (wav, glavni), kamera koju sinkro
    nije našao i jedna koje nema na disku; rezija, govornici, pjesma, teme, transkript, verzija v1."""
    snim = base / "snimke"
    snim.mkdir(parents=True)
    proj = base / "Sunčani4M ep3"
    proj.mkdir()
    dur = tonovi(proj / "source.mp4", [(0, 3), (4, 9)], w=320, h=180)
    tonovi(snim / "siroka.mp4", [(1, 4), (5, 10)], w=320, h=180)
    tonovi(snim / "marko.mp4", [(0, 2), (3, 8)], w=180, h=320)
    tonovi(snim / "zvuk.m4a", [(1, 4), (5, 10)])
    (snim / "stara.mov").write_bytes(b"x")
    izv = [
        {"ime": "zvuk.m4a", "datoteka": str(snim / "zvuk.m4a"), "vrsta": "zvuk", "trajanje": 11.0, "glavni": True,
         "pronaden": True, "sigurnost": "glavni", "pomak": 0.0, "brzina": 1.0, "od": 0.0, "do": 11.0},
        {"ime": "siroka.mp4", "datoteka": str(snim / "siroka.mp4"), "vrsta": "video", "trajanje": 11.0,
         "pronaden": True, "sigurnost": "visoka", "pomak": -0.5, "brzina": 1.0, "od": -0.5, "do": 10.5},
        {"ime": "marko.mp4", "datoteka": str(snim / "marko.mp4"), "vrsta": "video", "trajanje": 9.0,
         "pronaden": True, "sigurnost": "niska", "pomak": POMAK_B, "brzina": BRZINA_B, "od": POMAK_B,
         "do": POMAK_B + 9.0 / BRZINA_B},
        {"ime": "stara.mov", "datoteka": str(snim / "stara.mov"), "vrsta": "video", "trajanje": 5.0,
         "pronaden": False, "sigurnost": "nije pronađen"},
        {"ime": "nema.mp4", "datoteka": str(snim / "nema.mp4"), "vrsta": "video", "trajanje": 5.0,
         "pronaden": True, "sigurnost": "visoka", "pomak": 0.0, "brzina": 1.0, "od": 0.0, "do": 5.0},
    ]
    (proj / "sinkro.json").write_text(json.dumps({"glavni": "zvuk.m4a", "izvori": izv}), encoding="utf-8")
    (proj / "rezija.json").write_text(json.dumps({
        "pocetak": POCETAK, "trajanje": dur,
        "kamere": [{"ime": "siroka.mp4", "uloga": "siroki", "govornik": None},
                   {"ime": "marko.mp4", "uloga": "krupni", "govornik": "G1"}],
        "kadrovi": [{"od": 0.0, "do": 3.0, "kamera": "siroka.mp4", "uloga": "siroki", "zasto": "početak"},
                    {"od": 3.0, "do": 6.0, "kamera": "marko.mp4", "uloga": "krupni", "zasto": "govori Marko (G1)"},
                    {"od": 6.0, "do": dur, "kamera": "siroka.mp4", "uloga": "siroki", "zasto": "pjesma P1",
                     "pjesma": "P1"}]}), encoding="utf-8")
    (proj / "govornici.json").write_text(json.dumps({
        "govornici": [{"id": "G1", "ime": "Marko"}, {"id": "G2", "ime": ""}],
        "odsjecci": [{"od": 0.2, "do": 2.8, "govornik": "G2"}, {"od": 4.1, "do": 5.9, "govornik": "G1"},
                     {"od": 9.5, "do": 9.4, "govornik": "G1"}, {"od": "x", "do": 1, "govornik": "G1"}]}),
        encoding="utf-8")
    (proj / "nastupi.json").write_text(json.dumps({"nastupi": [
        {"id": "P1", "od": 6.0, "do": 9.0, "naziv": "Kutina – Ljeto"},
        {"id": "P2", "od": 1.0, "do": 2.0, "odbijeno": True}]}, ensure_ascii=False), encoding="utf-8")
    (proj / "analiza.json").write_text(json.dumps({"trajanje": dur, "tisine": [{"od": 3.0, "do": 4.0}], "teme": [
        {"od": 0.0, "do": 6.0, "naslov": "Klima u Renaultu"}, {"od": 6.0, "do": 9.0, "naslov": "Pjesma"}]},
        ensure_ascii=False), encoding="utf-8")
    words = []
    t = 0.0
    while t < dur - 0.6:
        if not 3.0 <= t < 4.0:
            words.append({"w": "riječ", "s": round(t, 2), "e": round(t + 0.4, 2)})
        t += 0.5
    (proj / "transcript.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    (proj / "project.json").write_text(json.dumps({"format": "16:9", "fps": 25, "duration": dur, "clips": []}),
                                       encoding="utf-8")
    edit = {"stil": "podcast", "format": "16:9",
            "odsjecci": [{"od": 0.0, "do": 2.9, "zadrzi": True}, {"od": 4.0, "do": 9.0, "zadrzi": True}],
            "nastupi": [{"id": "P1", "od": 6.0, "do": 9.0, "zadrzi": True}]}
    (proj / "edit.json").write_text(json.dumps(edit), encoding="utf-8")
    (proj / "verzije").mkdir()
    (proj / "verzije" / "edit_v1.json").write_text(json.dumps(edit), encoding="utf-8")
    (proj / "verzije" / "verzije.json").write_text(json.dumps({"verzije": {
        "1": {"datoteka": "reel_v1.mp4", "datum": "2026-11-30T10:00:00", "trajanje": 8.0}}, "gledano": 1}),
        encoding="utf-8")
    tonovi(proj / "reel_v1.mp4", [(0, 2.5), (3, 7.5)], w=320, h=180)
    return proj, snim, dur


def test_epizoda_kamere_i_uloge(podaci, tmp_path):
    proj, snim, dur = napravi_epizodu(tmp_path)
    ep = S.epizoda(proj)
    assert ep["pocetak"] == POCETAK and ep["glavni"] == "zvuk.m4a"
    z, w, m, st, nema = ep["izvori"]
    assert z["opis"] == "zasebni zvuk · glavni zvuk" and z["glavni"] and z["pusti"]
    assert w["opis"] == "široki kadar" and w["od"] == pytest.approx(-1.5) and w["pusti"]
    assert m["opis"] == "krupni kadar · Marko" and m["govornik"] == "G1" and m["sigurnost"] == "niska"
    assert m["od"] == pytest.approx(POMAK_B - POCETAK)                    # vrijeme epizode (source.mp4)
    assert not st["pronaden"] and st["od"] is None and st["pusti"]       # pogledati se može, bez istog trenutka
    assert not nema["postoji"] and not nema["pusti"]
    d = S.detalji("x", proj)
    assert d["epizoda"]["izvori"][2]["ime"] == "marko.mp4"
    assert S.detalji("x", proj)["vrsta"] == "epizoda"
    # izvori samo iz sinkro.json, samo postojeći
    assert S.izvor_epizode(proj, "izvor:2")[2] == snim / "marko.mp4"
    for bad in ("izvor:4", "izvor:9", "izvor:-1", "izvor:1/../x", "izvor:", "source.mp4", "izvor:1 "):
        assert S.izvor_epizode(proj, bad) is None, bad
    # bez sinkro.json nema epizode
    (tmp_path / "reel").mkdir()
    assert S.epizoda(tmp_path / "reel") is None


def test_trake_izvorne_snimke(podaci, tmp_path):
    proj, _, dur = napravi_epizodu(tmp_path)
    t = S.trake(proj, "source.mp4")
    assert t["vrijeme"] == "izvor"
    assert [(g["id"], g["ime"], g["boja"]) for g in t["govornici"]] == [("G1", "Marko", 0), ("G2", "", 1)]
    assert [(x["od"], x["do"], x["g"]) for x in t["govori"]] == [(0.2, 2.8, "G2"), (4.1, 5.9, "G1")]
    assert [(x["kamera"], x["n"], x["uloga"]) for x in t["kadrovi"]] == [
        ("siroka.mp4", 1, "siroki"), ("marko.mp4", 2, "krupni"), ("siroka.mp4", 1, "siroki")]
    assert [(p["id"], p["naziv"]) for p in t["pjesme"]] == [("P1", "Kutina – Ljeto")]     # odbijena P2 ne
    assert [x["naslov"] for x in t["teme"]] == ["Klima u Renaultu", "Pjesma"]
    assert t["segmenti"] == [[0.0, dur, 0.0, 1.0]]
    assert S.trake(proj, "../x.mp4") is None and S.trake(proj, "nema.mp4") is None


def test_trake_u_vremenu_kamere(podaci, tmp_path):
    proj, _, dur = napravi_epizodu(tmp_path)
    t = S.trake(proj, "izvor:2")                     # marko.mp4: t_dat = (t_ep + pocetak − pomak) × brzina
    assert t["vrijeme"] == "kamera"
    f = lambda te: (te + POCETAK - POMAK_B) * BRZINA_B  # noqa: E731
    g1 = [x for x in t["govori"] if x["g"] == "G1"]
    assert g1[0]["od"] == pytest.approx(f(4.1), abs=2e-3) and g1[0]["do"] == pytest.approx(f(5.9), abs=2e-3)
    g2 = t["govori"][0]                               # G2 je počeo prije nego što je kamera krenula: odrezan na 0
    assert g2["g"] == "G2" and g2["od"] == 0.0 and g2["do"] == pytest.approx(f(2.8), abs=2e-3)
    assert t["pjesme"][0]["od"] == pytest.approx(f(6.0), abs=2e-3)
    [[f0, f1, e0, k]] = t["segmenti"]
    assert (f0, f1) == (0.0, 9.0) and e0 == pytest.approx(POMAK_B - POCETAK) and k == pytest.approx(1 / BRZINA_B)
    # glavni zvuk: pomak 0 → t_dat = t_ep + pocetak
    z = S.trake(proj, "izvor:0")
    assert z["kadrovi"][1]["od"] == pytest.approx(3.0 + POCETAK)
    # nesinkronizirana kamera: bez traka, s napomenom
    st = S.trake(proj, "izvor:3")
    assert st["govori"] == [] and "nije sinkroniziran" in st["napomena"]
    assert S.trake(proj, "izvor:4") is None


def test_trake_gotove_verzije(podaci, tmp_path, monkeypatch):
    import render
    proj, _, dur = napravi_epizodu(tmp_path)
    edit = json.loads((proj / "verzije" / "edit_v1.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["words"]
    cuts, _, total = render.build_cuts(words, edit, render.resolve_style(edit), 25, dur)
    t = S.trake(proj, "reel_v1.mp4")
    assert t["vrijeme"] == "verzija" and t["segmenti"]
    for x in t["govori"] + t["kadrovi"] + t["pjesme"]:     # svaki komad počinje gdje ga render stavi
        tep = next(e0 + (x["od"] - f0) * k for f0, f1, e0, k in t["segmenti"] if f0 - 1e-3 <= x["od"] <= f1 + 1e-3)
        assert render.to_out(tep, cuts) == pytest.approx(x["od"], abs=2e-3)
    p1 = t["pjesme"][0]
    assert p1["do"] - p1["od"] == pytest.approx(3.0, abs=0.01)            # pjesma cijela, jedan komad
    assert t["teme"] and t["teme"][0]["od"] == 0.0                         # poglavlja kao za YouTube
    assert t["teme"][-1]["do"] == pytest.approx(total, abs=0.05)
    # brzi pregled iste verzije ima ista vremena; isječci i ostalo nemaju traka
    (proj / "reel_v1_pregled.mp4").write_bytes((proj / "reel_v1.mp4").read_bytes())
    assert S.trake(proj, "reel_v1_pregled.mp4")["segmenti"] == t["segmenti"]
    (proj / "isjecci").mkdir()
    (proj / "isjecci" / "K1.mp4").write_bytes((proj / "reel_v1.mp4").read_bytes())
    assert S.trake(proj, "isjecci/K1.mp4")["vrijeme"] == "nema"
    # verzija bez edit_vN.json: napomena, ne greška
    (proj / "reel_v7.mp4").write_bytes(b"x")
    assert "nema" in S.trake(proj, "reel_v7.mp4")["napomena"]

    # uvodna špica: sve iza nje pomakne se za njezino trajanje; špica je u poglavljima
    import spica
    monkeypatch.setattr(spica, "aktivna", lambda e: True)
    monkeypatch.setattr(spica, "raspored", lambda edit, cuts, speed, fps, glavni, ws=None: {
        "at": 2.0, "uvod": 3.0, "odjava": 2.0, "glavni": glavni, "ukupno": glavni + 5.0})
    import epizoda as EP
    monkeypatch.setattr(EP, "poglavlja_za", lambda proj, edit: ([], None, []))
    s2 = S.trake(proj, "reel_v1.mp4")
    for x in s2["kadrovi"]:
        tep = next(e0 + (x["od"] - f0) * k for f0, f1, e0, k in s2["segmenti"] if f0 - 1e-3 <= x["od"] <= f1 + 1e-3)
        o = render.to_out(tep, cuts)
        assert x["od"] == pytest.approx(o + (3.0 if o >= 2.0 - 1e-3 else 0.0), abs=2e-3)
    assert not any(2.0 < a < 5.0 - 1e-3 for a, b, *_ in s2["segmenti"])   # u špici nema snimke
    assert [x["naslov"] for x in s2["teme"] if x["vrsta"] == "spica"] == ["uvodna špica", "odjavna špica"]


def test_mapiraj_i_pokvareni_podaci(tmp_path):
    seg = [(0.0, 2.0, 10.0, 1.0), (2.0, 5.0, 20.0, 2.0)]   # drugi dio na dvostrukoj brzini
    m = S._mapiraj([{"od": 11.0, "do": 22.0, "g": "G1"}], seg)
    assert [(x["od"], x["do"], x["g"]) for x in m] == [(1.0, 2.0, "G1"), (2.0, 3.0, "G1")]
    assert S._mapiraj([{"od": 13.0, "do": 19.0}], seg) == []              # izrezano
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "source.mp4").write_bytes(b"x")
    for f in ("govornici.json", "rezija.json", "nastupi.json", "analiza.json"):
        (proj / f).write_text("{pokvareno", encoding="utf-8")
    t = S.trake(proj, "source.mp4")
    assert t["govori"] == [] and t["kadrovi"] == [] and t["pjesme"] == []


@pytest.fixture()
def server_ep(podaci, tmp_path):  # noqa: F811
    proj, snim, dur = napravi_epizodu(tmp_path / "Videi")
    S.zapamti([proj], "projekti")
    srv = S.Shofe((S.HOST, 0))
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield srv, proj, snim
    srv.shutdown()
    srv.server_close()


def test_api_izvori(server_ep):
    srv, proj, snim = server_ep
    pid = S.proj_id(proj)
    st, _, b = get(srv, f"/api/projekt/{pid}")
    assert st == 200 and [x["ime"] for x in json.loads(b)["epizoda"]["izvori"]][:3] == [
        "zvuk.m4a", "siroka.mp4", "marko.mp4"]
    st, _, b = get(srv, f"/api/trake/{pid}?f=izvor:2")
    assert st == 200 and json.loads(b)["vrijeme"] == "kamera"
    assert get(srv, f"/api/trake/{pid}?f=izvor:9")[0] == 404
    st, _, b = get(srv, f"/api/valni/{pid}?f=izvor:2")
    assert st == 200 and json.loads(b)["v"]
    # kamera se pušta (s rasponom), samo upisane i samo video/zvuk
    st, h, b = get(srv, f"/izvor/{pid}/2", {"Range": "bytes=0-99"})
    assert st == 206 and len(b) == 100 and h["Content-Type"] == "video/mp4"
    assert b == (snim / "marko.mp4").read_bytes()[:100]
    assert get(srv, f"/izvor/{pid}/0")[1]["Content-Type"] == "audio/mp4"
    assert get(srv, f"/izvor/{pid}/3")[0] == 200                          # nesinkronizirana: samo za gledanje
    for bad in (f"/izvor/{pid}/4", f"/izvor/{pid}/9", f"/izvor/{pid}", f"/izvor/{pid}/..",
                "/izvor/0000000000/1", f"/f/{pid}/../snimke/marko.mp4"):
        assert get(srv, bad)[0] == 404, bad
    assert get(srv, f"/izvor/{pid}/2", {"Host": "zlo.example"})[0] == 403
    # .json u sinkro.json se ne poslužuje iako ga stranica inače zna
    sk = json.loads((proj / "sinkro.json").read_text(encoding="utf-8"))
    (snim / "tajno.json").write_text("{}", encoding="utf-8")
    sk["izvori"].append({"ime": "tajno.json", "datoteka": str(snim / "tajno.json"), "vrsta": "video"})
    (proj / "sinkro.json").write_text(json.dumps(sk), encoding="utf-8")
    assert get(srv, f"/izvor/{pid}/5")[0] == 404


def test_epizoda_u_pregledniku(server_ep):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("nema Playwrighta")
    srv, proj, _ = server_ep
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
        pg.goto(f"{base}/#/p/{pid}")
        pg.wait_for_selector("#izvori li")
        assert pg.locator("#izvori li").count() == 5
        txt = pg.text_content("#izvori")
        assert "krupni kadar · Marko" in txt and "kreće 2,5 s nakon glavnog" in txt and "provjeri" in txt
        assert "nije sinkroniziran" in txt and "nema datoteke" in txt
        assert "Izvorne snimke" not in pg.text_content(".mat")                  # nema dvaput istih snimki
        pg.locator("#videi li[data-f='source.mp4']").click()
        pg.wait_for_function("document.querySelector('#video').src.endsWith('/source.mp4')")
        pg.wait_for_function("!document.querySelector('#trDio').hidden")
        pg.wait_for_function("document.querySelector('#video').readyState >= 1")
        assert pg.evaluate("redoviTraka().map(r => r[1])") == ["Govori", "Kamera", "Pjesma", "Teme"]
        assert "Marko" in pg.text_content("#legTrake") and "pjesma" in pg.text_content("#legTrake")
        pg.evaluate("document.querySelector('#video').currentTime = 5.0")
        pg.wait_for_timeout(250)
        nacrtano = pg.evaluate("""(() => { const c = document.querySelector('#trDio');
            const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
            let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n / (d.length / 4); })()""")
        assert nacrtano > 0.3
        box = pg.locator("#trDio").bounding_box()
        pg.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + 5)
        assert "govori" in pg.text_content("#tipDio") and "kamera" in pg.text_content("#tipDio")
        # kamera u isti trenutak: 5,0 s epizode = (5 + 1 − 2,5) × 1,0001 u marko.mp4
        pg.locator("#izvori li[data-f='izvor:2']").click()
        pg.wait_for_function(f"document.querySelector('#video').src.endsWith('/izvor/{pid}/2')")
        pg.wait_for_function("Math.abs(document.querySelector('#video').currentTime - 3.5) < 0.05")
        assert pg.locator("#izvori li.akt").get_attribute("data-f") == "izvor:2"
        assert "krupni kadar · Marko" in pg.text_content("#opisVidea")
        # natrag u gotovu verziju, isti trenutak (verzija ima izrezan dio → vrijeme se razlikuje)
        pg.evaluate("document.querySelector('#video').currentTime = 6.0")    # = 7,5 s epizode
        pg.wait_for_timeout(150)
        pg.locator("#videi li[data-f='reel_v1.mp4']").click()
        pg.wait_for_function("document.querySelector('#video').src.endsWith('/reel_v1.mp4')")
        pg.wait_for_function("TR && TR.vrijeme === 'verzija'")
        pg.wait_for_function("Math.abs(uEpizodi(document.querySelector('#video').currentTime) - 7.5) < 0.05")
        assert pg.evaluate("document.querySelector('#video').currentTime") < 7.0
        assert pg.evaluate("redoviTraka().map(r => r[1])")[-1] == "Poglavlja"
        assert errs == []
        b.close()
