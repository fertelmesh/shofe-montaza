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
    monkeypatch.setattr(ML, "provjera_sinkro", lambda proj, ref=None: [{"provjera": "sinkro x", "ok": True, "opis": "ok"}])
    modeli = []
    monkeypatch.setattr(ML, "pripremi_modele", lambda model, ispis, motori=("whisper",), **k: modeli.append(model) or [])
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
    modul("smijeh", ensure_model=lambda: pozvani.append("smijeh"))
    modul("faster_whisper", download_model=lambda m: pozvani.append(f"whisper {m}"))
    tiho = lambda *a, **k: None  # noqa: E731
    g = ML.pripremi_modele("large-v3-turbo", tiho)
    assert pozvani == ["govornici", "glazba", "smijeh", "whisper large-v3-turbo"]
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


def test_koraci_parakeet_s_usporedbom():
    """M7.5b4c3: whisper na istom stroju prije Parakeeta (dodatno), Parakeet je transkripcija lanca."""
    k = {i: (a, o) for i, a, o in ML.koraci("S", "P", "large-v3-turbo", "parakeet", "whisper")}
    imena = [i for i, _, _ in ML.koraci("S", "P", "large-v3-turbo", "parakeet", "whisper")]
    assert imena.index("rezija_1") < imena.index("transkripcija_whisper") < imena.index("transkripcija") \
        < imena.index("govornici")
    assert k["transkripcija"][0][2:4] == ["--motor", "parakeet"] and "Parakeet" in k["transkripcija"][1]
    assert k["transkripcija_whisper"][0][2:4] == ["--model", "large-v3-turbo"]
    assert ML.je_dodatno("transkripcija_whisper") and not ML.je_dodatno("transkripcija")
    # bez usporedbe ili usporedba istim motorom: kao prije
    assert [i for i, _, _ in ML.koraci("S", "P", "small")] == [i for i, _, _ in ML.koraci("S", "P", "small", "whisper", "whisper")]
    assert "transkripcija_whisper" not in [i for i, _, _ in ML.koraci("S", "P", "small", "parakeet")]


def test_izmjeri_parakeet_usporedba_whisper(tmp_path, monkeypatch):
    """Transkript whispera se sačuva, oba se ocijene naspram reference, ubrzanje i karta s oba motora u tablici;
    usporedba se ne broji u lanac."""
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    proj = rad / "projekt"
    vrijeme = {"transkripcija_whisper": 120.0, "transkripcija": 40.0}

    def lazni(ime, args, log, ispis=print):
        if ime == "rezija_1":
            proj.mkdir(exist_ok=True)
            (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.5}), encoding="utf-8")
        if ime.startswith("transkripcija"):
            ML.transkript_iz_reference(ref, proj)
            if ime == "transkripcija":       # Parakeet „ispusti" zadnju rečenicu
                t = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))
                t["words"] = t["words"][:-3]
                (proj / "transcript.json").write_text(json.dumps(t), encoding="utf-8")
        return {"korak": ime, "sekundi": vrijeme.get(ime, 60.0), "ram_gb": 2.9 if ime == "transkripcija" else 0.5,
                "kod": 0, "ok": True, "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    modeli = []
    monkeypatch.setattr(ML, "pripremi_modele", lambda model, ispis, motori=("whisper",), **k: modeli.append(motori) or [])
    rez = ML.izmjeri(rad, ispis=lambda *a, **k: None, motor="parakeet", usporedi="whisper", do="nastupi")
    assert modeli == [("whisper", "parakeet")]
    assert (proj / "transcript_whisper.json").exists() and (proj / "transcript.json").exists()
    pr = {p["provjera"]: p for p in rez["provjere"]}
    assert pr["transkript whisper"]["ok"] and "WER 0.0%" in pr["transkript whisper"]["opis"]
    assert not pr["transkript parakeet"]["ok"] and "ispuštenih" in pr["transkript parakeet"]["opis"]
    s = rez["sazetak"]
    assert s["ubrzanje"] == 3.0
    tr = s["transkripcija"]
    assert tr["whisper"]["wer"] == 0 and tr["parakeet"]["wer"] > 0
    assert tr["parakeet"]["karta_60"] == pytest.approx((40 + 60 + 60) * 6)      # transkripcija + govornici + nastupi
    assert tr["whisper"]["karta_60"] == pytest.approx((120 + 60 + 60) * 6)
    assert s["karta_60"] == tr["parakeet"]["karta_60"]
    assert s["ukupno_60"] == pytest.approx((60 + 60 + 40 + 60 + 60) * 6)        # bez usporedbe whisperom
    t = ML.tablica(rez)
    assert "Parakeet TDT" in t.splitlines()[0] and "Usporedba motora" in t and "3.0× brži od whispera" in t
    assert "| parakeet |" in t and "ispunjeno" in t and "(dodatno)" in t


def test_izmjeri_usporedba_pala_lanac_ide_dalje(tmp_path, monkeypatch):
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    pozvani = []

    def lazni(ime, args, log, ispis=print):
        pozvani.append(ime)
        if ime == "rezija_1":
            (rad / "projekt").mkdir(exist_ok=True)
            (rad / "projekt" / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
        ok = ime != "transkripcija_whisper"
        return {"korak": ime, "sekundi": 10.0, "ram_gb": 0.1, "kod": 0 if ok else 1, "ok": ok, "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "pripremi_modele", lambda *a, **k: [])
    rez = ML.izmjeri(rad, ispis=lambda *a, **k: None, motor="parakeet", usporedi="whisper", do="govornici")
    assert pozvani[-2:] == ["transkripcija", "govornici"] and not rez["ok"]
    assert "ubrzanje" not in rez["sazetak"] and "Usporedba motora" not in ML.tablica(rez)


def test_pripremi_modele_parakeet(monkeypatch):
    import sys
    import types
    pozvani = []
    for ime, fn in (("govornici", "ensure_models"), ("nastupi", "ensure_model"), ("smijeh", "ensure_model")):
        m = types.ModuleType(ime)
        setattr(m, fn, lambda: None)
        monkeypatch.setitem(sys.modules, ime, m)
    fw = types.ModuleType("faster_whisper")
    fw.download_model = lambda m: pozvani.append(("whisper", m))
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    pk = types.ModuleType("parakeet")
    pk.ensure_model = lambda kvant="int8", ispis=print: pozvani.append(("parakeet", kvant))
    monkeypatch.setitem(sys.modules, "parakeet", pk)
    tiho = lambda *a, **k: None  # noqa: E731
    assert ML.pripremi_modele("small", tiho, ("parakeet",)) == [] and pozvani == [("parakeet", "fp32")]
    pozvani.clear()
    assert ML.main(["--samo-modeli", "--motor", "parakeet", "--usporedi", "whisper", "--model", "small"]) == 0
    assert pozvani == [("whisper", "small"), ("parakeet", "fp32")]
    pozvani.clear()
    assert ML.main(["--samo-modeli", "--motor", "parakeet", "--usporedi", "nista"]) == 0
    assert pozvani == [("parakeet", "fp32")]


def test_lanac_yml_parakeet():
    """M7.5b4c3: lanac s whisperom, Parakeet na istom stroju za usporedbu; Parakeet fp32 ima svoju predmemoriju."""
    from pathlib import Path
    yml = (Path(ML.__file__).resolve().parent.parent / ".github" / "workflows" / "lanac.yml").read_text(encoding="utf-8")
    assert yml.count("--motor ${{ env.MOTOR }}") == 2 and yml.count("--usporedi ${{ env.USPOREDI }}") == 2
    # mjesečno: whisper + Parakeet kao usporedba na espeaku; PR (M7.5b4c3c): Parakeet u lancu, FLEURS; od M14.2 PR
    # vrti epizodu u autu bez usporedbe whispera (odluka o Parakeetu je donesena, manje minuta CI-ja)
    assert "MOTOR: ${{ inputs.motor || (github.event_name == 'pull_request' && 'parakeet' || 'whisper') }}" in yml
    assert "USPOREDI: ${{ inputs.usporedi || (github.event_name == 'pull_request' && 'nista' || 'parakeet') }}" in yml
    assert "GOVOR: ${{ inputs.govor || (github.event_name == 'pull_request' && 'fleurs' || 'espeak') }}" in yml
    assert "--govor ${{ env.GOVOR }} --izvor fleurs_izvor" in yml and "key: fleurs-hr_hr-test-v1" in yml
    assert "shofe-modeli/parakeet-tdt-0.6b-v3-fp32" in yml and "transcript_parakeet.json" in yml


def test_usporedba_ne_rusi_posao(tmp_path, monkeypatch):
    """#112: Parakeet na sintetskom glasu ispusti pola rečenica — kao usporedba to se zapiše (⚠️), ali posao
    pada samo zbog transkripta koji ide u lanac."""
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    proj = rad / "projekt"

    def lazni(ime, args, log, ispis=print):
        if ime == "rezija_1":
            proj.mkdir(exist_ok=True)
            (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
        if ime.startswith("transkripcija"):
            ML.transkript_iz_reference(ref, proj)
            if ime == "transkripcija_parakeet":
                (proj / "transcript.json").write_text(json.dumps({"words": []}), encoding="utf-8")
        return {"korak": ime, "sekundi": 30.0 if ime == "transkripcija_parakeet" else 60.0, "ram_gb": 0.5,
                "kod": 0, "ok": True, "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "pripremi_modele", lambda *a, **k: [])
    monkeypatch.setattr(ML, "provjera_sinkro", lambda proj, ref=None: [])
    rez = ML.izmjeri(rad, ispis=lambda *a, **k: None, motor="whisper", usporedi="parakeet", do="transkripcija")
    pr = {p["provjera"]: p for p in rez["provjere"]}
    assert pr["transkript whisper"]["ok"] and not pr["transkript parakeet"]["ok"]
    assert pr["transkript parakeet"]["informativno"] and "informativno" not in pr["transkript whisper"]
    assert rez["ok"] and rez["sazetak"]["ubrzanje"] == 2.0
    t = ML.tablica(rez)
    assert "| transkript parakeet | ⚠️ |" in t and "ne ruši posao" in t


# ------------------------------------------------------------------ M7.5b4c3c: pravi govor (FLEURS) u lancu
def _fleurs_redci(n=40):
    """Lažni FLEURS tsv: n rečenica, svaka s 1–3 snimke različitog spola (MALE/FEMALE, ponekad OTHER)."""
    import make_fleurs_razgovor as FG
    redci = []
    for i in range(n):
        for j in range(1 + i % 3):
            spol = ("MALE", "FEMALE", "OTHER")[(i + j) % 3 if i % 7 == 0 else (i + j) % 2]
            redci.append(f"{1000 + i}\t{1000 + i}_{j}.wav\tRečenica broj {i}.\trečenica broj {i}\tx\t"
                         f"{FG.SR * (6 + i % 5)}\t{spol}")
    return FG.citaj_tsv("\n".join(redci))


def test_fleurs_dvoglasno_izmjena_glasova():
    """Glas 1 / 2 se izmjenjuju u nizovima od 1–5 rečenica; svaka rečenica jednom dok ih ima; bez OTHER."""
    import make_fleurs_razgovor as FG
    redci = _fleurs_redci()
    a = FG.odaberi_dvoglasno(redci, minuta=2, sjeme=3)
    assert a == FG.odaberi_dvoglasno(redci, minuta=2, sjeme=3)          # isto sjeme = ista snimka
    assert all(r["govornik"] in (1, 2) for r in a)
    ids = [r["id"] for r in a]
    assert len(ids) == len(set(ids))                                    # 2 min ne potroši 40 rečenica
    nizovi, g, n = [], None, 0
    for r in a:
        if r["govornik"] != g:
            if g is not None:
                nizovi.append(n)
            g, n = r["govornik"], 0
        n += 1
    assert len(nizovi) >= 3 and max(nizovi) <= 10
    # traži više nego što ima jedinstvenih rečenica → druge snimke istih rečenica (drugi govornik)
    sve = FG.odaberi_dvoglasno(redci, minuta=60, sjeme=3)
    assert len({r["datoteka"] for r in sve}) == len(sve)
    assert len(sve) > len({r["id"] for r in sve})
    assert len(sve) == sum(1 for r in redci if r["govornik"] in (1, 2))


def test_fleurs_obrezi_tisinu():
    """Tišina oko rečenice → najviše 0,15 s; snimka bez tišine ostaje ista."""
    import make_fleurs_razgovor as FG
    sr = FG.SR
    t = np.arange(sr) / sr
    ton = (0.3 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    x = np.concatenate([np.zeros(sr), ton, np.zeros(2 * sr)]).astype(np.float32)
    y = FG.obrezi(x)
    assert 1.0 <= len(y) / sr <= 1.0 + 2 * 0.15 + 0.04
    assert len(FG.obrezi(ton)) == len(ton)
    sum_ = np.random.default_rng(1).normal(0, 0.3, 2 * sr).astype(np.float32)   # glasni šum: ništa se ne reže
    assert len(FG.obrezi(sum_)) == len(sum_)


def test_fleurs_epizoda_iz_lazne_arhive(tmp_path):
    """napravi_epizodu: govor.wav + referenca.json (govor fleurs, rečenice u vremenu, glasovi 1/2) iz lažnog
    test.tsv + test.tar.gz; make_epizoda_dugo.zvuk(--govor fleurs) doda pjesmu i diktafon 48 kHz."""
    import io
    import tarfile
    import make_fleurs_razgovor as FG
    izvor = tmp_path / "fleurs_izvor"
    izvor.mkdir()
    redci = []
    with tarfile.open(izvor / "test.tar.gz", "w:gz") as tar:
        for i in range(30):
            for j, spol in enumerate(("MALE", "FEMALE")[: 1 + i % 2]):
                ime = f"{2000 + i}_{j}.wav"
                sek = 3 + i % 4
                t = np.arange(int(sek * FG.SR)) / FG.SR
                x = np.concatenate([np.zeros(FG.SR // 2), 0.05 * np.sin(2 * np.pi * (150 + 60 * j) * t)
                                    * (np.sin(2 * np.pi * 3 * t) > -0.3), np.zeros(FG.SR // 2)]).astype(np.float32)
                b = io.BytesIO()
                with wave.open(b, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(FG.SR)
                    w.writeframes((x * 32767).astype("<i2").tobytes())
                info = tarfile.TarInfo(f"test/{ime}")
                info.size = len(b.getvalue())
                tar.addfile(info, io.BytesIO(b.getvalue()))
                redci.append(f"{2000 + i}\t{ime}\tRečenica {i} ide.\trečenica {i} ide\tx\t{len(x)}\t{spol}")
    (izvor / "test.tsv").write_text("\n".join(redci) + "\n", encoding="utf-8")
    ref = FG.napravi_epizodu(tmp_path / "g", minuta=1.0, izvor=izvor, sjeme=5)
    assert ref["govor"] == "fleurs" and ref["recenice"]
    assert 55 <= ref["trajanje"] <= 75
    rec = ref["recenice"]
    assert all(b["s"] >= a["e"] + 0.2 for a, b in zip(rec, rec[1:]))       # stanke među rečenicama
    assert all(r["e"] - r["s"] < 3 + 3 + 0.35 for r in rec)                 # tišina oko snimke obrezana
    assert {r["govornik"] for r in rec} == {1, 2}
    if not shutil.which("ffmpeg"):
        pytest.skip("nema ffmpega")
    ep = ED.zvuk(tmp_path / "ep", minuta=1.0, sjeme=5, govor="fleurs", izvor=izvor)
    assert ep["govor"] == "fleurs" and ep["pjesma"]["od"] > ep["recenice"][0]["e"]
    with wave.open(str(tmp_path / "ep" / "snimke" / ED.GLAVNI)) as w:
        assert w.getframerate() == 48000


def test_fleurs_provjere_po_glasu_ne_ruse(tmp_path):
    """Na FLEURS-u je glas = spol (više ljudi): govornici i krupni kadrovi po glasu su ⚠️, široka kamera i dalje
    ruši; tablica motora kaže „pravi govor" i pokaže sigurnosnu mrežu."""
    proj = tmp_path
    ref = dict(_ref(), govor="fleurs")
    (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.0, "kamere": [
        {"ime": "GOPR0001.MP4", "uloga": "krupni"}, {"ime": "MVI_0001.MP4", "uloga": "krupni", "govornik": "G2"},
        {"ime": "VID_ivan.mp4", "uloga": "krupni", "govornik": "G1"}]}), encoding="utf-8")
    (proj / "govornici.json").write_text(json.dumps({"govornici": [{"id": "G1"}, {"id": "G2"}], "odsjecci": [
        {"od": 0.5, "do": 2.0, "govornik": "G1"}, {"od": 2.6, "do": 3.8, "govornik": "G1"},
        {"od": 4.2, "do": 5.4, "govornik": "G2"}]}), encoding="utf-8")
    [g], mapa = ML.provjera_govornici(ref, proj)
    assert not g["ok"] and g["informativno"] and "FLEURS" in g["napomena"]
    r = {p["provjera"]: p for p in ML.provjera_rezija(proj, mapa, fleurs=True)}
    assert not r["rezija GOPR0001.MP4"]["ok"] and not r["rezija GOPR0001.MP4"].get("informativno")
    assert r["rezija MVI_0001.MP4"]["informativno"] and r["rezija VID_ivan.mp4"]["informativno"]
    [g2], _ = ML.provjera_govornici(_ref(), proj)                           # espeak: i dalje ruši
    assert not g2.get("informativno")
    tr = {"whisper": {"sekundi": 300, "x": 3.0, "za_60": 1200, "ram_gb": 2.0, "karta_60": 1500, "wer": 0.145},
          "parakeet": {"sekundi": 100, "x": 9.0, "za_60": 400, "ram_gb": 3.0, "karta_60": 700, "wer": 0.16,
                       "ispustene": 0.0, "mreza": {"dijelova": 1, "od": 33, "razlozi": {"rijeci": 1},
                                                   "zamijenjeno": 1, "popravak": {"rupa": 0, "rijeci": 0}}}}
    rez = {"govor": "fleurs", "sazetak": {"transkripcija": tr, "ubrzanje": 3.0}}
    t = "\n".join(ML.tablica_motora(rez))
    assert "pravi govor, FLEURS" in t and "whisperu 1 od 33 dijelova (rijeci 1)" in t and "ispunjeno" in t
    assert "odluku o zadanom" in t


def test_mreza_iz_transkripta(tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"words": [], "obrada": {"mreza": {"dijelova": 2, "od": 9, "popis": [[1, 2]]}}}),
                 encoding="utf-8")
    assert ML.mreza_iz(f) == {"dijelova": 2, "od": 9}
    f.write_text(json.dumps({"words": [], "obrada": {}}), encoding="utf-8")
    assert ML.mreza_iz(f) is None and ML.mreza_iz(tmp_path / "nema.json") is None


def test_pripremi_modele_poluglas(monkeypatch):
    """M18.1a: `--poluglas veliki` skine i veliki model poluglasa (kao `doctor.py --preuzmi poluglas`)."""
    import sys
    import types
    pozvani = []
    for ime, fn in (("govornici", "ensure_models"), ("nastupi", "ensure_model"), ("smijeh", "ensure_model")):
        m = types.ModuleType(ime)
        setattr(m, fn, lambda: None)
        monkeypatch.setitem(sys.modules, ime, m)
    fw = types.ModuleType("faster_whisper")
    fw.download_model = lambda m: None
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    pb = types.ModuleType("poluglas_bert")
    pb.ensure_model = lambda ispis=print: pozvani.append("poluglas")
    monkeypatch.setitem(sys.modules, "poluglas_bert", pb)
    tiho = lambda *a, **k: None  # noqa: E731
    assert ML.pripremi_modele("small", tiho) == [] and pozvani == []
    assert ML.pripremi_modele("small", tiho, poluglas="veliki") == [] and pozvani == ["poluglas"]
    pozvani.clear()
    assert ML.main(["--samo-modeli", "--model", "small", "--poluglas", "veliki"]) == 0 and pozvani == ["poluglas"]


@pytest.mark.parametrize("poluglas", ["mali", "veliki"])
def test_izmjeri_do_prvog_prijedloga_i_poluglasovi(tmp_path, monkeypatch, poluglas):
    """M18.1a: sažetak „do prvog prijedloga montaže" = karta + plan; poluglasovi iz edit.json (model, vrijeme
    kaskade, dio snimke, rezovi u minuti) u tablici; okolina koraka bira mali / auto (kaskada)."""
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    okoline = []

    def lazni(ime, args, log, ispis=print):
        okoline.append(dict(ML.ENV_KORAKA))
        proj = rad / "projekt"
        proj.mkdir(exist_ok=True)
        if ime == "rezija_1":
            (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
        if ime == "plan":
            e = {"poluglasovi": [{"od": 1.0, "do": 1.3}, {"od": 5.0, "do": 5.2, "zadrzi": True},
                                 {"od": 9.0, "do": 9.4}]}
            if poluglas == "veliki":
                e.update(poluglasovi_model="kaskada", poluglasovi_s=75.0, poluglasovi_udio=0.32)
            else:
                e["poluglasovi_model"] = "mali"
            (proj / "edit.json").write_text(json.dumps(e), encoding="utf-8")
        return {"korak": ime, "sekundi": 30.0 if ime == "plan" else 60.0, "ram_gb": 0.4, "kod": 0, "ok": True,
                "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "provjera_sinkro", lambda proj, ref=None: [])
    modeli = []
    monkeypatch.setattr(ML, "pripremi_modele", lambda *a, **k: modeli.append(k.get("poluglas")) or [])
    rez = ML.izmjeri(rad, model="referenca", ispis=lambda *a, **k: None, do="plan", poluglas=poluglas)
    assert modeli == [poluglas] and rez["poluglas"] == poluglas
    assert all(o["SHOFE_POLUGLAS_VELIKI"] == ("0" if poluglas == "mali" else "auto") for o in okoline)
    s = rez["sazetak"]
    # govornici + nastupi + analiza = 3 × 60 s, + plan 30 s; epizoda 10 min → × 6
    assert s["karta_60"] == pytest.approx(3 * 60 * 6) and s["prijedlog_60"] == pytest.approx((3 * 60 + 30) * 6)
    assert not s["prijedlog_potpun"]                      # transkripcija preskočena (referenca)
    pg = rez["poluglasovi"]
    assert pg["rezova"] == 2 and pg["rezova_min"] == pytest.approx(0.2)
    t = ML.tablica(rez)
    assert "**Do prvog prijedloga montaže** (karta + plan) za 60 min: **21.0 min** (nepotpuno)" in t
    assert f"poluglas: {poluglas}" in t and "izrezano 2 (0,2 u minuti)" in t
    if poluglas == "veliki":
        assert pg["model"] == "kaskada" and pg["s_po_min"] == pytest.approx(7.5)
        assert "veliki model 75 s (7,5 s po minuti zvuka, 32 % snimke; za 60 min 7.5 min)" in t
    else:
        assert pg["model"] == "mali" and "s_po_min" not in pg and "model mali;" in t


def test_poluglasovi_proracun_i_bez_edita(tmp_path):
    assert ML.poluglasovi_iz(tmp_path / "nema.json", 600) is None and ML.opis_poluglasova(None, 600) is None
    (tmp_path / "edit.json").write_text(json.dumps({"poluglasovi_model": "mali", "poluglasovi": [],
                                                    "poluglasovi_proracun": {"procjena_s": 1500, "granica_s": 1200}}),
                                        encoding="utf-8")
    p = ML.poluglasovi_iz(tmp_path / "edit.json", 3600)
    t = ML.opis_poluglasova(p, 3600)
    assert p["rezova"] == 0 and "kaskada preskočena — procjena 25.0 min > granica 20.0 min" in t
    (tmp_path / "edit.json").write_text(json.dumps({
        "poluglasovi_model": "kaskada", "poluglasovi": [{"od": 1.0, "do": 1.5, "p": 0.6, "model": "mali"}],
        "poluglasovi_proracun": {"granica_s": 600, "karta_s": 720.0, "obradeno": 0.8, "mjesta": 500,
                                 "preskoceno_mjesta": 210}}), encoding="utf-8")
    t = ML.opis_poluglasova(ML.poluglasovi_iz(tmp_path / "edit.json", 3600), 3600)
    assert "kaskada skraćena granicom 10.0 min (karta 12.0 min) — veliki model na 80 % posla, 210 od 500 mjesta malim" in t
    # M18.1c: zadani udio po važnosti
    (tmp_path / "edit.json").write_text(json.dumps({
        "poluglasovi_model": "kaskada", "poluglasovi": [],
        "poluglasovi_vaznost": {"udio": 0.6, "mjesta": 90, "preskoceno_mjesta": 40}}), encoding="utf-8")
    t = ML.opis_poluglasova(ML.poluglasovi_iz(tmp_path / "edit.json", 3600), 3600)
    assert "veliki model do 60 % posla po važnosti (40 od 90 mjesta malim)" in t and "skraćena" not in t


def test_karta_zapisana(tmp_path):
    """M18.1c: karta po zapisima u projektu (što plan.py oduzima) prema štoperici lanca."""
    (tmp_path / "transcript.json").write_text(json.dumps({"obrada": {"sekundi": 100.0, "ukupno_s": 110.0}}),
                                              encoding="utf-8")
    (tmp_path / "govornici.json").write_text(json.dumps({"trajanje_s": 50.0}), encoding="utf-8")
    assert ML.karta_zapisana(tmp_path) == 160.0
    rez = {"karta_zapisano_s": 160.0, "koraci": [
        {"korak": "transkripcija", "sekundi": 112.0}, {"korak": "govornici", "sekundi": 52.0},
        {"korak": "plan", "sekundi": 30.0}, {"korak": "nastupi", "preskoceno": True, "sekundi": None}]}
    assert ML.opis_karte_zapisane(rez) == ("**Karta po zapisima u projektu** (granica kaskade): 2.7 min — "
                                           "izmjereno 2.7 min (razlika -4.0 s).")
    assert ML.opis_karte_zapisane({"koraci": []}) is None


def test_lanac_yml_poluglas():
    """M18.1a: PR vrti lanac s velikim modelom poluglasa (svoja predmemorija), mjesečno bez; edit.json u artefaktu."""
    from pathlib import Path
    yml = (Path(ML.__file__).resolve().parent.parent / ".github" / "workflows" / "lanac.yml").read_text(encoding="utf-8")
    assert "POLUGLAS: ${{ inputs.poluglas || (github.event_name == 'pull_request' && 'veliki' || 'mali') }}" in yml
    assert yml.count("--poluglas ${{ env.POLUGLAS }}") == 2
    assert "shofe-modeli/poluglas-w2vbert-v1" in yml and "ep/projekt/edit.json" in yml


def test_faze_transkripcije_parakeet_i_napomene(tmp_path, monkeypatch):
    """M20.1a: gdje ide vrijeme transkripcije (obrada u transcript.json) → faze u tablici i u logu; retci o buci
    i mreži iz ispisa koraka ponove se u logu; redak mreže i bez usporedbe motora."""
    proj = tmp_path / "p"
    proj.mkdir()
    obrada = {"motor": "parakeet", "vad_s": 30.0, "ucitavanje_s": 5.0, "parakeet_s": 200.0,
              "priprema_zvuka": {"ucitavanje_s": 8.0, "sekundi": 6.0, "ciscenje_s": 2.0, "filtar_hz": 100},
              "mreza": {"dijelova": 3, "od": 120, "razlozi": {"malo": 3}, "zamijenjeno": 2, "ucitavanje_s": 12.0,
                        "whisper_s": 40.0, "popravak_s": 60.0, "popravak": {"rupa": 4, "rijeci": 9}}}
    (proj / "transcript.json").write_text(json.dumps({"words": [], "obrada": obrada}), encoding="utf-8")
    f = ML.faze_transkripcije(proj / "transcript.json", 400.0)
    assert f == {"zvuk (ffmpeg)": 8.0, "priprema (tutnjava, filtar)": 6.0, "čišćenje buke": 2.0, "VAD": 30.0,
                 "Parakeet učitavanje": 5.0, "Parakeet": 200.0, "mreža: whisper učitavanje": 12.0,
                 "mreža: whisper": 40.0, "mreža: popravak rupa": 60.0, "ostalo": 37.0}
    assert ML.faze_transkripcije(tmp_path / "nema.json", 10) is None
    # whisper: prepoznavanje = sekundi bez VAD-a, drugi slušatelj
    (proj / "w.json").write_text(json.dumps({"obrada": {"motor": "whisper", "sekundi": 100.0, "vad_s": 10.0,
                                                         "drugi_slusatelj": {"sekundi": 20.0}}}), encoding="utf-8")
    assert ML.faze_transkripcije(proj / "w.json", None) == {"VAD": 10.0, "whisper": 90.0, "drugi slušatelj": 20.0}
    # pravi proces: napomene iz ispisa
    skripta = tmp_path / "lazni_transcribe.py"
    skripta.write_text("print('Učitavam ...')\nprint('Govor u buci: Parakeet prepoznaje zvuk s oduzetom stalnom bukom.')\n"
                       "print('Sigurnosna mreža: 3 od 120 dijelova ...')\nprint('Gotovo')\n", encoding="utf-8")
    old = ML.SCRIPTS
    ispisano = []
    try:
        ML.SCRIPTS = tmp_path
        k = ML.pokreni("transkripcija", ["lazni_transcribe.py"], tmp_path / "log.txt",
                       ispis=lambda *a, **kw: ispisano.append(a[0]))
    finally:
        ML.SCRIPTS = old
    assert k["napomene"] == ["Govor u buci: Parakeet prepoznaje zvuk s oduzetom stalnom bukom.",
                             "Sigurnosna mreža: 3 od 120 dijelova ..."]
    assert any(x.startswith("   | Govor u buci") for x in ispisano)
    # izmjeri: faze transkripcije u rezultatu koraka i u tablici; mreža bez usporedbe
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    p2 = rad / "projekt"

    def lazni(ime, args, log, ispis=print):
        if ime == "rezija_1":
            p2.mkdir(exist_ok=True)
            (p2 / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
        if ime == "transkripcija":
            ML.transkript_iz_reference(ref, p2)
            t = json.loads((p2 / "transcript.json").read_text(encoding="utf-8"))
            t["obrada"] = obrada
            (p2 / "transcript.json").write_text(json.dumps(t), encoding="utf-8")
        return {"korak": ime, "sekundi": 400.0 if ime == "transkripcija" else 60.0, "ram_gb": 0.5, "kod": 0,
                "ok": True, "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "pripremi_modele", lambda *a, **k: [])
    log = []
    rez = ML.izmjeri(rad, ispis=lambda *a, **k: log.append(a[0]), motor="parakeet", do="govornici")
    k = next(x for x in rez["koraci"] if x["korak"] == "transkripcija")
    assert k["faze"]["Parakeet"] == 200.0 and k["faze"]["ostalo"] == 37.0
    assert any(x.startswith("   faze: zvuk (ffmpeg) 8 s") for x in log)
    t = ML.tablica(rez)
    assert "**transkripcija** po fazama (za 60 min): Parakeet 20.0 min (50 %)" in t
    assert "Sigurnosna mreža Parakeeta: whisperu 3 od 120 dijelova (malo 3), dopunjeno 2; popravak rupa 4" in t
    assert "Usporedba motora" not in t


def test_mreza_po_dijelovima_i_ucitavanja(tmp_path, monkeypatch):
    """M20.1b4a: dijelovi sigurnosne mreže prema referenci (Parakeet / whisper / ono što je uzeto), u logu i u
    tablici; procjena do prvog prijedloga s učitavanjem modela transkripcije jednom."""
    ref = {"trajanje": 600.0, "recenice": [
        {"s": 10.0, "e": 14.0, "t": "danas vozimo po Moslavini", "govornik": "A"},
        {"s": 20.0, "e": 24.0, "t": "i pričamo o svemu", "govornik": "B"},
        {"s": 40.0, "e": 44.0, "t": "a onda idemo dalje", "govornik": "A"}]}
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "rezija.json").write_text(json.dumps({"pocetak": 2.0}), encoding="utf-8")
    mr = {"dijelova": 2, "od": 5, "popis": [[7.5, 12.5, "rijeci", 4, 4, True], [37.5, 42.5, "malo", 2, 1, False]],
          "tekstovi": [["dziś wozimo po Moslavini", "danas vozimo po Moslavini"], ["a onda", "a"]]}
    (proj / "transcript.json").write_text(json.dumps({"words": [], "obrada": {"mreza": mr}}), encoding="utf-8")
    m = ML.mreza_po_dijelovima(ref, proj)
    assert [d["ref"] for d in m["dijelovi"]] == [4, 4]
    assert [(d["pogresne_parakeet"], d["pogresne_whisper"]) for d in m["dijelovi"]] == [(2, 0), (2, 3)]
    assert (m["ref"], m["pogresne_parakeet"], m["pogresne_whisper"], m["pogresne_uzeto"]) == (8, 4, 3, 2)
    assert m["dijelovi"][0]["ref_tekst"] == "danas vozimo po moslavini"
    o = ML.opis_mreze_po_dijelovima(m)
    assert "2 dijelova, 8 riječi reference" in o and "Parakeet 4 (50 %) → whisper 3 (38 %); u transkriptu 2" in o
    log = []
    ML.ispis_mreze_po_dijelovima(m, lambda *a, **k: log.append(a[0]))
    assert log[0] == "   mreža 1: 0:07–0:12 rijeci, ref 4 riječi — Parakeet 2 pogrešnih, whisper 0 (uzet)"
    assert log[2].split() == ["parakeet", "dziś", "wozimo", "po", "Moslavini"] and "(nije uzet)" in log[4]
    # stari transkript bez tekstova / bez mreže → None
    mr.pop("tekstovi")
    (proj / "transcript.json").write_text(json.dumps({"words": [], "obrada": {"mreza": mr}}), encoding="utf-8")
    assert ML.mreza_po_dijelovima(ref, proj) is None and ML.opis_mreze_po_dijelovima(None) is None
    assert ML.mreza_iz(proj / "transcript.json") == {"dijelova": 2, "od": 5}
    # učitavanja: samo faze učitavanja modela transkripcije
    kor = [{"korak": "transkripcija", "faze": {"Parakeet učitavanje": 3.0, "Parakeet": 100.0,
                                                "mreža: whisper učitavanje": 10.0}},
           {"korak": "govornici", "faze": {"Parakeet učitavanje": 99.0}}]
    assert ML.ucitavanja_s(kor) == 13.0 and ML.ucitavanja_s([]) == 0
    rez = {"sustav": "X", "jezgre": 4, "trajanje_epizode": 900.0, "koraci": [], "provjere": [], "model": "m",
           "sazetak": {"karta_60": 1000.0, "karta_potpuna": True, "ukupno_60": 2000.0, "ram_vrh": 1, "ram_korak": "t",
                       "prijedlog_60": 1300.0, "prijedlog_potpun": True, "ucitavanja_s": 13.0,
                       "prijedlog_60_ucitavanja": 1261.0},
           "mreza_po_dijelovima": {"parakeet": m}}
    t = ML.tablica(rez)
    assert "S učitavanjem modela transkripcije jednom (13 s, ne raste s duljinom): 21.0 min." in t
    assert "**Mreža po dijelovima** (2 dijelova" in t


def test_provjera_puta_u_buci(tmp_path):
    """M20.1b5: s bučnim diktafonom transkripcija, govornici i nastupi moraju ići putem „govor u buci” (filtar +
    čišćenje); jedan korak bez njega ruši provjeru. S čistim diktafonom samo zapis (informativno)."""
    def pisi(ime, d):
        (tmp_path / ime).write_text(json.dumps(d), encoding="utf-8")
    pisi("transcript.json", {"words": [], "obrada": {"priprema_zvuka": {
        "tutnjava_db": 24.3, "filtar_hz": 80, "u_buci": {"ulaz": "ciscenje"}}}})
    pisi("govornici.json", {"postavke": {"priprema": {"tutnjava_db": 24.0, "filtar_hz": 80}}})
    pisi("nastupi.json", {"priprema": {"tutnjava_db": 24.1, "filtar_hz": 200}, "nastupi": []})
    sve = {"transkripcija", "govornici", "nastupi"}
    bucno = {"diktafon_buka": {"snr_db": 10.0}}
    [p] = ML.provjera_puta_u_buci(bucno, tmp_path, sve)
    assert p["ok"] and not p.get("informativno") and "govornici da (tutnjava +24 dB)" in p["opis"]
    # nastupi bez pripreme (npr. prag tutnjave podignut) → crveno
    pisi("nastupi.json", {"priprema": None, "nastupi": []})
    [p] = ML.provjera_puta_u_buci(bucno, tmp_path, sve)
    assert not p["ok"] and "nastupi ne" in p["opis"]
    # transkripcija s filtrom, ali bez „u_buci” (SHOFE_PREPOZNAVANJE_BUKA=0) → crveno
    pisi("nastupi.json", {"priprema": {"tutnjava_db": 24.1, "filtar_hz": 200}, "nastupi": []})
    pisi("transcript.json", {"words": [], "obrada": {"priprema_zvuka": {"tutnjava_db": 24.3, "filtar_hz": 80}}})
    [p] = ML.provjera_puta_u_buci(bucno, tmp_path, sve)
    assert not p["ok"] and "transkripcija ne" in p["opis"]
    # čist diktafon: put u buci uključen je samo zapis, ne ruši posao
    [p] = ML.provjera_puta_u_buci({}, tmp_path, sve)
    assert p["informativno"] and not p["ok"]
    # korak nije prošao / transkript iz reference (bez obrade) → ne provjerava se
    pisi("transcript.json", {"words": []})
    [p] = ML.provjera_puta_u_buci(bucno, tmp_path, {"transkripcija", "nastupi"})
    assert p["ok"] and p["opis"].startswith("nastupi da")
    assert ML.provjera_puta_u_buci(bucno, tmp_path, set()) == []


def test_parakeet_faze_txt(tmp_path):
    """M20.1c1: redak loga s vremenom kodera i dekodera Parakeeta."""
    p = tmp_path / "transcript.json"
    p.write_text(json.dumps({"obrada": {"parakeet_faze": {"znacajke_s": 3.2, "koder_s": 410.0, "dekoder_s": 60.0,
                                                          "dekoder_poziva": 40000, "niti": 4, "dek_niti": 1,
                                                          "cjevovod": True}}}), encoding="utf-8")
    t = ML.parakeet_faze_txt(p)
    assert "koder 410 s" in t and "dekoder 60 s (40000 poziva, 1.50 ms)" in t and "cjevovod" in t
    p.write_text(json.dumps({"obrada": {"motor": "whisper"}}), encoding="utf-8")
    assert ML.parakeet_faze_txt(p) is None and ML.parakeet_faze_txt(tmp_path / "nema.json") is None


def test_koraci_govornici_niti():
    """M20.1c3a: usporedba niti ide neposredno prije pravog koraka govornici i ne broji se u lanac."""
    k = [i for i, *_ in ML.koraci("s", "p", "large-v3-turbo", "parakeet", None, govornici_niti=2)]
    assert k[k.index("govornici") - 1] == "govornici_niti2"
    assert ML.je_dodatno("govornici_niti2") and not ML.je_dodatno("govornici")
    assert "govornici_niti2" not in [i for i, *_ in ML.koraci("s", "p", "large-v3-turbo", "parakeet", None)]


def test_izmjeri_govornici_niti(tmp_path, monkeypatch):
    """Varijanta s N niti: svoj SHOFE_GOVORNICI_NITI, govornici.json preimenovan, usporedba u logu i tablici,
    karta samo s pravim korakom."""
    rad = tmp_path / "ep"
    (rad / "snimke").mkdir(parents=True)
    ref = _ref(600.0)
    (rad / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    proj = rad / "projekt"
    env_koraka = {}
    ods = [{"od": 0.0, "do": 1.6, "govornik": "G1"}, {"od": 2.0, "do": 3.4, "govornik": "G2"},
           {"od": 3.6, "do": 5.0, "govornik": "G1"}]

    def lazni(ime, args, log, ispis=print, env_dodatno=None):
        env_koraka[ime] = env_dodatno
        if ime == "rezija_1":
            proj.mkdir(exist_ok=True)
            (proj / "rezija.json").write_text(json.dumps({"pocetak": 0.5}), encoding="utf-8")
        if ime.startswith("govornici"):
            niti = int((env_dodatno or {}).get("SHOFE_GOVORNICI_NITI", 4))
            o = ods if niti == 4 else ods[:2] + [{**ods[2], "govornik": "G2"}]
            (proj / "govornici.json").write_text(json.dumps({
                "govornici": [{"id": "G1"}, {"id": "G2"}], "odsjecci": o, "niti": niti,
                "trajanje_s": 30.0 if niti == 4 else 20.0,
                "faze_s": {"sherpa": 25.0 if niti == 4 else 16.0, "refine": 3.0}}), encoding="utf-8")
        return {"korak": ime, "sekundi": 40.0 if ime == "govornici" else 30.0, "ram_gb": 0.5, "kod": 0, "ok": True,
                "kraj_ispisa": []}

    monkeypatch.setattr(ML, "pokreni", lazni)
    monkeypatch.setattr(ML, "pripremi_modele", lambda *a, **k: [])
    log = []
    rez = ML.izmjeri(rad, model="referenca", ispis=lambda *a, **k: log.append(a[0]), do="nastupi",
                     govornici_niti=2)
    assert env_koraka["govornici_niti2"] == {"SHOFE_GOVORNICI_NITI": "2"} and env_koraka["govornici"] is None
    assert (proj / "govornici_niti2.json").exists()
    assert json.loads((proj / "govornici.json").read_text(encoding="utf-8"))["niti"] == 4
    u = rez["niti_govornika"]
    assert u["ubrzanje"] == 1.5 and not u["isti_odsjecci"]
    assert u["zadano"]["govornik"] == 1.0 and u["varijanta"]["govornik"] == 0.667
    assert rez["sazetak"]["karta_60"] == pytest.approx((40 + 30) * 6)    # govornici + nastupi, bez varijante
    t = ML.tablica(rez)
    red = "zadano 4 niti 30 s (sherpa 25, refine 3), 2 niti 20 s (sherpa 16, refine 3) → 2 niti **1.50×** brže"
    assert red in t and "100 % / 67 %" in t and "NISU isti" in t
    assert any("Govornici, niti" in x for x in log)
    assert "govornici_niti2" in t and "(dodatno)" in t


def test_lanac_yml_govornici_niti():
    from pathlib import Path
    yml = (Path(ML.__file__).resolve().parent.parent / ".github" / "workflows" / "lanac.yml").read_text(encoding="utf-8")
    assert "GOVORNICI_NITI: ${{ inputs.govornici_niti || (github.event_name == 'pull_request' && '4' || '') }}" in yml
    assert "format('--govornici-niti {0}', env.GOVORNICI_NITI)" in yml


def test_ciscenje_txt(tmp_path):
    """M21.1b5: redak loga — čime je transkripcija u buci čistila zvuk i proba brzine za dugu snimku."""
    p = tmp_path / "transcript.json"
    pr = {"filtar_hz": 200, "ciscenje_s": 231.4,
          "u_buci": {"vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje", "mijes": 0.5, "model": "dpdfnet2"},
          "ciscenje_procjena": {"model": "dpdfnet2", "s_po_min": 3.8, "procjena_s": 228.0, "granica_s": 288.0,
                                "niti": 4, "proba_s": 1.6, "ok": True}}
    p.write_text(json.dumps({"obrada": {"priprema_zvuka": pr}}), encoding="utf-8")
    t = ML.ciscenje_txt(p)
    assert t.startswith("čišćenje buke: model dpdfnet2 + 50 % izvornog")
    assert "proba 3.8 s / min zvuka (4 niti, 1.6 s): procjena 3.8 min, granica 4.8 min → da" in t
    assert t.endswith("čišćenje 231 s")
    pr["u_buci"] = {"vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje"}
    pr["ciscenje_procjena"]["ok"] = False
    p.write_text(json.dumps({"obrada": {"priprema_zvuka": pr}}), encoding="utf-8")
    assert ML.ciscenje_txt(p).startswith("čišćenje buke: spektralno oduzimanje · proba") and "→ ne" in ML.ciscenje_txt(p)
    p.write_text(json.dumps({"obrada": {"priprema_zvuka": {"filtar_hz": None}}}), encoding="utf-8")
    assert ML.ciscenje_txt(p) is None and ML.ciscenje_txt(tmp_path / "nema.json") is None
