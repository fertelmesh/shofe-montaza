"""M7.3: generator duge epizode i mjerenje cijelog lanca (bez pravih modela; cijeli lanac radi lanac.yml)."""
import json
import shutil
import subprocess
import wave

import numpy as np
import pytest

import make_epizoda_dugo as ED
import mjerenje_lanca as ML


def _ref(trajanje=8.0):
    return {"trajanje": trajanje, "recenice": [
        {"t": "Dobrodošli u novu epizodu.", "s": 0.5, "e": 2.0, "govornik": 1},
        {"t": "Hvala, drago mi je.", "s": 2.6, "e": 3.8, "govornik": 2},
        {"t": "Idemo dalje cestom.", "s": 4.2, "e": 5.4, "govornik": 1}],
        "pjesma": {"od": 6.0, "sviranje_do": 7.5, "do": 7.9}, "negovor": []}


def test_sendcmd_usta_samo_dok_govori():
    usta = [("A", 100, 200, 50, 4, 40), ("B", 300, 200, 50, 4, 40)]
    cmd = ED.sendcmd(usta, ED._govori(_ref()), pomak=0.5, trajanje=7.0, sjeme=1)
    redci = [r.split(" ", 1) for r in cmd.strip().splitlines()]
    t = [float(a) for a, _ in redci]
    assert t == sorted(t)
    a_t = [float(a) for a, c in redci if "drawbox@A" in c]
    b_t = [float(a) for a, c in redci if "drawbox@B" in c]
    # A govori 0,5–2,0 i 4,2–5,4 na diktafonu = 0,0–1,5 i 3,7–4,9 u datoteci kamere (pomak 0,5)
    assert a_t and all(0 <= x <= 1.65 or 3.7 <= x <= 5.05 for x in a_t)
    assert b_t and all(2.1 <= x <= 3.45 for x in b_t)
    # svaki otvoreni zalogaj završi zatvaranjem (h = 4)
    assert redci[-1][1].endswith("h 4;") or any("h 4;" in c for _, c in redci[-2:])


def test_kamera_iz_diktafona(tmp_path):
    """Kratka kamera: trajanje = diktafon − pomak, zvuk postoji, usta se miču (sličice se razlikuju)."""
    if not shutil.which("ffmpeg"):
        pytest.skip("nema ffmpega")
    pytest.importorskip("cv2")
    snim = tmp_path / "snimke"
    snim.mkdir()
    sr = 48000
    t = np.arange(int(8 * sr)) / sr
    x = (0.3 * np.sin(2 * np.pi * 220 * t) * (np.sin(2 * np.pi * 3 * t) > 0)).astype(np.float32)
    ED._wav(snim / ED.GLAVNI, x, sr)
    import make_kadar_klip as MK
    h_prije = MK.H
    k = dict(ED.KAMERE["MVI_0001.MP4"], w=320, h=180, osobe=[("A", 0.5, 0.47, 50)])
    out = ED.kamera(tmp_path, "MVI_0001.MP4", k, _ref(), preset="ultrafast")
    d = ML.trajanje(out)
    assert abs(d - (8.0 + 1.0 - 2.5)) < 0.15
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                       capture_output=True, text=True)
    assert "audio" in r.stdout and "video" in r.stdout

    def kadar(sek):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(sek), "-i", str(out), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True)
        return np.frombuffer(r.stdout, np.uint8).reshape(180, 320).astype(int)

    # usta (oko y = 0,47·180 + 0,48·50) u tišini (5,5 s kamere = 8 s diktafona) su zatvorena; dok A govori
    # (1,9–2,9 s kamere) barem jednom otvorena
    tiho = kadar(5.3)
    razlike = [np.abs(kadar(s)[95:125, 140:180] - tiho[95:125, 140:180]).mean() for s in (1.9, 2.1, 2.3, 2.5, 2.7)]
    assert max(razlike) > 3, razlike
    assert not (tmp_path / "_kam_MVI_0001").exists()
    assert MK.H == h_prije      # globalna visina u make_kadar_klip vraćena (inače kvari test_naslovna)


def test_zvuk_s_pjesmom(tmp_path):
    if not (shutil.which("espeak-ng") or shutil.which("espeak")) or not shutil.which("ffmpeg"):
        pytest.skip("nema espeak-ng / ffmpega")
    ref = ED.zvuk(tmp_path, minuta=0.4, sjeme=3)
    with wave.open(str(tmp_path / "snimke" / ED.GLAVNI)) as w:
        assert w.getframerate() == 48000
        dur = w.getnframes() / 48000
    assert abs(dur - ref["trajanje"]) < 0.05
    p = ref["pjesma"]
    assert p["sviranje_do"] - p["od"] > 30 and p["do"] > p["sviranje_do"]
    # nijedna rečenica ne preklapa pjesmu, a ima ih prije i poslije
    assert all(r["e"] <= p["od"] or r["s"] >= p["do"] for r in ref["recenice"])
    assert any(r["e"] <= p["od"] for r in ref["recenice"]) and any(r["s"] >= p["do"] for r in ref["recenice"])
    assert not (tmp_path / "_govor").exists()


def _proj(tmp_path, ref, odsjecci, kamere=None, nastupi=None, pocetak=0.5):
    p = tmp_path / "projekt"
    p.mkdir()
    (p / "rezija.json").write_text(json.dumps({"pocetak": pocetak, "kamere": kamere or []}), encoding="utf-8")
    (p / "govornici.json").write_text(json.dumps({"govornici": [{"id": "G1"}, {"id": "G2"}], "odsjecci": odsjecci}),
                                      encoding="utf-8")
    (p / "nastupi.json").write_text(json.dumps({"nastupi": nastupi or []}), encoding="utf-8")
    return p


def test_govornik_po_recenici_i_uloge(tmp_path):
    ref = _ref()
    # vrijeme epizode = diktafon − 0,5; G2 je glas 1, G1 glas 2 (oznake ne moraju pratiti brojeve glasova)
    ods = [{"od": 0.0, "do": 1.6, "govornik": "G2"}, {"od": 2.0, "do": 3.4, "govornik": "G1"},
           {"od": 3.6, "do": 5.0, "govornik": "G1"}]
    kam = [{"ime": "GOPR0001.MP4", "uloga": "siroki"}, {"ime": "MVI_0001.MP4", "uloga": "krupni", "govornik": "G2"},
           {"ime": "VID_ivan.mp4", "uloga": "krupni", "govornik": "G1"}]
    p = _proj(tmp_path, ref, ods, kam, [{"od": 5.4, "do": 7.2}])
    udio, mapa, n = ML.govornik_po_recenici(ref, p)
    assert n == 2 and mapa["G2"] == 1
    assert udio == pytest.approx(2 / 3)       # treća rečenica (glas 1) dodijeljena G1 = glas 2
    (r,), _ = ML.provjera_govornici(ref, p)
    assert not r["ok"] and "67%" in r["opis"]
    mapa = {"G2": 1, "G1": 2}
    assert all(x["ok"] for x in ML.provjera_rezija(p, mapa))
    assert not all(x["ok"] for x in ML.provjera_rezija(p, {"G1": 1, "G2": 2}))
    (n,) = ML.provjera_nastupi(ref, p)
    assert n["ok"], n                         # 5,5–7,0 u vremenu epizode pokriveno


def test_transkript_iz_reference(tmp_path):
    ref = _ref()
    p = _proj(tmp_path, ref, [])
    ML.transkript_iz_reference(ref, p)
    w = json.loads((p / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert [x["w"] for x in w[:4]] == ["Dobrodošli", "u", "novu", "epizodu."]
    assert w[0]["s"] == pytest.approx(0.05, abs=0.01)
    assert all(a["e"] <= b["s"] for a, b in zip(w, w[1:]))


def test_izmjeri_s_laznim_koracima(tmp_path, monkeypatch):
    """Redoslijed koraka, preskočena transkripcija, prekid nakon pale, sažetak i tablica."""
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    pozvani = []

    def lazni(ime, args, log, ispis=print):
        pozvani.append((ime, args[0]))
        proj = rad / "projekt"
        if ime == "rezija_1":
            proj.mkdir(exist_ok=True)
            (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
        ok = ime != "analiza"
        return {"korak": ime, "sekundi": 60.0, "ram_gb": 1.5 if ime == "govornici" else 0.4,
                "kod": 0 if ok else 2, "ok": ok, "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "provjera_sinkro", lambda proj: [{"provjera": "sinkro x", "ok": True, "opis": "ok"}])
    modeli = []
    monkeypatch.setattr(ML, "pripremi_modele", lambda model, ispis: modeli.append(model) or [])
    rez = ML.izmjeri(rad, model="referenca", ispis=lambda *a, **k: None)
    assert modeli == ["referenca"]                         # modeli prije prvog koraka, izvan mjerenja
    assert [p[0] for p in pozvani] == ["sinkro", "rezija_1", "govornici", "nastupi", "rezija_2", "rezija_izmjena",
                                       "analiza"]
    assert (rad / "projekt" / "transcript.json").exists()
    assert not rez["ok"]                                   # analiza pala → lanac stao
    pr = {p["provjera"]: p for p in rez["provjere"]}
    assert pr["sinkro x"]["ok"] and not pr["govornici"]["ok"] and "greška" in pr["govornici"]["opis"]
    s = rez["sazetak"]
    assert s["karta_60"] == pytest.approx(3 * 60 * 6)     # govornici + nastupi + analiza, 6× (10 min → 60)
    assert not s["karta_potpuna"] and s["ram_korak"] == "govornici"
    assert s["ukupno_60"] == pytest.approx(6 * 60 * 6)    # 7 koraka, izmjena režije se ne broji u lanac
    t = ML.tablica(rez)
    assert "(nije mjereno)" in t and "analiza ❌" in t and "bez transkripcije" in t and "1,5 GB" in t
    assert "promijenjeni kadrovi) (dodatno)" in t
    # M7.4c: procesor u naslovu (Intel/AMD stroj mijenja brzinu transkripcije)
    import procesor
    assert rez["procesor"] == procesor.podaci()["naziv"] and f"jezgri ({rez['procesor']})" in t.splitlines()[0]
    assert json.loads((rad / "lanac.json").read_text(encoding="utf-8"))["sazetak"] == s


def test_dopusten_kod_analize(tmp_path):
    import sys
    skr = tmp_path / "s.py"
    skr.write_text("import sys\nprint('napiši teme')\nsys.exit(1)\n", encoding="utf-8")
    monkey_scripts = ML.SCRIPTS
    try:
        ML.SCRIPTS = tmp_path
        k = ML.pokreni("analiza", ["s.py"], tmp_path / "log.txt", ispis=lambda *a, **kw: None)
        assert k["ok"] and k["kod"] == 1
        k = ML.pokreni("render", ["s.py"], tmp_path / "log2.txt", ispis=lambda *a, **kw: None)
        assert not k["ok"] and "napiši teme" in (tmp_path / "log2.txt").read_text(encoding="utf-8")
    finally:
        ML.SCRIPTS = monkey_scripts
    assert sys.executable


def test_pripremi_modele(monkeypatch):
    """M7.3d1: modeli govornika, glazbe i whispera skinu se na početku (lanac.yml: „jwt:expired" nakon 45 min);
    greška jednog ne zaustavlja ostale, `--samo-modeli` vrati 1 ako nešto nedostaje."""
    import sys
    import types
    pozvani = []

    def modul(ime, **fn):
        m = types.ModuleType(ime)
        for k, v in fn.items():
            setattr(m, k, v)
        monkeypatch.setitem(sys.modules, ime, m)

    def pada():
        pozvani.append("glazba")
        raise SystemExit("ne mogu skinuti")

    modul("govornici", ensure_models=lambda: pozvani.append("govornici"))
    modul("nastupi", ensure_model=pada)
    modul("faster_whisper", download_model=lambda m: pozvani.append(f"whisper {m}"))
    tiho = lambda *a, **k: None  # noqa: E731
    g = ML.pripremi_modele("large-v3-turbo", tiho)
    assert pozvani == ["govornici", "glazba", "whisper large-v3-turbo"]
    assert len(g) == 1 and g[0].startswith("glazba")
    pozvani.clear()
    assert ML.pripremi_modele("referenca", tiho) == [g[0]] and "whisper referenca" not in pozvani
    assert ML.main(["--samo-modeli", "--model", "referenca"]) == 1
    modul("nastupi", ensure_model=lambda: None)
    assert ML.main(["--samo-modeli", "--model", "small"]) == 0
    with pytest.raises(SystemExit):
        ML.main([])                                        # bez mape i bez --samo-modeli


def test_lanac_yml_modeli_na_pocetku():
    """lanac.yml: modeli se skinu prije kamera i mjerenja, s istom predmemorijom kao test.yml; PR vrti kraću epizodu."""
    from pathlib import Path
    yml = (Path(ML.__file__).resolve().parent.parent / ".github" / "workflows" / "lanac.yml").read_text(encoding="utf-8")
    i_mod, i_kam, i_mj = (yml.index(x) for x in ("--samo-modeli", "make_epizoda_dugo.py kamere", "mjerenje_lanca.py ep"))
    assert i_mod < i_kam < i_mj
    assert "key: shofe-modeli-v3-${{ runner.os }}" in yml and yml.count("SHOFE_MODELI:") >= 2
    assert "github.event_name == 'pull_request' && '15'" in yml


def test_faze_rendera_u_tablici(tmp_path):
    """M7.3d2: render.py ispiše „Vrijeme rendera: …" → faze u lanac.json i redak u tablici; ponovni render je dodatni."""
    f = ML.faze_iz_ispisa("Vrijeme rendera: lica 56.7 s, titlovi 0.1 s, glasnoća 4.1 s, kodiranje 4:47 min, "
                          "davinci 0.3 s\n")
    assert f == {"lica": 56.7, "titlovi": 0.1, "glasnoća": 4.1, "kodiranje": 287, "davinci": 0.3}
    assert ML.faze_iz_ispisa("Vrijeme rendera: ") == {}
    assert [k[0] for k in ML.koraci(tmp_path, tmp_path, "referenca")][-2:] == ["mp3", "render_ponovo"]
    assert "render_ponovo" in ML.DODATNO
    # pravi proces: ispis se čita redak po redak, faze idu u rezultat koraka
    skripta = tmp_path / "lazni_render.py"
    skripta.write_text("print('Renderiram ...')\nprint('Vrijeme rendera: lica 10.0 s, kodiranje 1:30 min')\n",
                       encoding="utf-8")
    old = ML.SCRIPTS
    try:
        ML.SCRIPTS = tmp_path
        k = ML.pokreni("render", ["lazni_render.py"], tmp_path / "log.txt", ispis=lambda *a, **kw: None)
    finally:
        ML.SCRIPTS = old
    assert k["ok"] and k["faze"] == {"lica": 10.0, "kodiranje": 90}
    rez = {"sustav": "Test", "jezgre": 2, "model": "referenca", "trajanje_epizode": 600.0,
           "koraci": [dict(k, opis="16:9")], "provjere": [],
           "sazetak": {"karta_60": 0, "karta_potpuna": False, "ukupno_60": 600, "ram_vrh": 0.1, "ram_korak": "render"}}
    t = ML.tablica(rez)
    assert "**render** po fazama (za 60 min): kodiranje 9.0 min (90 %), lica 60 s (10 %)" in t


def _reel(proj, slika, zvuk, plan):
    """reel_v1.mp4 zadanog trajanja slike i zvuka + verzije.json s planom rendera."""
    import sys
    sys.path.insert(0, str(ML.SCRIPTS))
    import verzije
    proj.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"color=s=64x36:r=30:d={slika}",
                    "-f", "lavfi", "-i", f"sine=d={zvuk}:sample_rate=48000", "-c:v", "libx264", "-preset",
                    "ultrafast", "-c:a", "aac", str(proj / "reel_v1.mp4")], check=True, stdin=subprocess.DEVNULL,
                   timeout=300)
    verzije.record_render(proj, 1, {"odsjecci": []}, "reel_v1.mp4", plan)


@pytest.mark.parametrize("slika,zvuk,plan,ok,poruka", [
    (6.3, 6.3, 6.3, True, ""),                       # govor 3,9 + pjesma 1,9 + 3 × 0,2 = 6,4 s
    (6.3, 8.0, 6.3, False, "naspram slike"),         # Linux 62,6 min: zvuk nije izrezan
    (8.0, 8.0, 8.0, False, "govora iz reference"),   # rezovi nisu izbacili stanke
    (6.3, 6.3, 7.5, False, "naspram plana"),
])
def test_provjera_videa_naspram_reference(tmp_path, slika, zvuk, plan, ok, poruka):
    """M7.3e: „postoji" nije dovoljno — slika = zvuk = plan rendera ≈ govor u referenci."""
    proj = tmp_path / "projekt"
    _reel(proj, slika, zvuk, plan)
    assert ML.ocekivano_iz_reference(_ref()) == pytest.approx(6.4)
    p = ML.provjera_videa(proj, _ref())
    assert p["ok"] is ok, p["opis"]
    assert poruka in p["opis"] and "očekivano ~0.1 min" in p["opis"]
    out = ML.provjera_izlaz(proj, 8.0, _ref())
    assert [x["provjera"] for x in out] == ["reel_v1.mp4", "reel_v1.mp3", "reel_v1.srt", "reel_v1.fcpxml"]
    assert out[0] == p and not out[1]["ok"]          # MP3 ne postoji


def test_provjera_videa_bez_videa(tmp_path):
    assert ML.provjera_videa(tmp_path, _ref()) == {"provjera": "reel_v1.mp4", "ok": False, "opis": "nema"}
