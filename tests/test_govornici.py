"""Testovi prepoznavanja govornika (govornici.py) i njihovog ulaska u plan.py i analyze.py.

Probni razgovor tests/fixtures/razgovor.m4a (55 s, 13 rečenica, 3 sintetska glasa, vidi make_dvoglasje.py).
Testovi bez modela koriste točne govornike iz razgovor.json; test s pravim modelom
(sherpa-onnx, ~31 MB s GitHuba) pokreće se kad je SHOFE_GOVORNICI_TEST=1 ili su modeli već skinuti.
"""
import json
import os
import shutil
import subprocess
import sys
from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import govornici as G  # noqa: E402
from plan import split_segments  # noqa: E402

RAZ = json.loads((FIX / "razgovor.json").read_text(encoding="utf-8"))


def run(script, *args, ok=True, env=None):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1", **(env or {})})
    if ok:
        assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


def truth_segments():
    return [{"od": r["od"], "do": r["do"], "govornik": "G" + str("ABC".index(r["g"]) + 1)}
            for r in RAZ["recenice"]]


def make_project(base, with_video_audio=FIX / "razgovor.m4a"):
    proj = base / "razgovor čćž"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=160x90:r=10",
                    "-i", str(with_video_audio), "-map", "0:v", "-map", "1:a", "-shortest",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(proj / "source.mp4")], check=True)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": RAZ["words"]},
                                                     ensure_ascii=False), encoding="utf-8")
    return proj


def sentence_accuracy(words):
    """Udio rečenica s točnim govornikom (većina riječi), uz najbolje uparivanje oznaka."""
    labs = []
    for r in RAZ["recenice"]:
        ws = [w["g"] for w in words if r["od"] <= w["s"] <= r["do"]]
        labs.append(max(set(ws), key=ws.count))
    found = sorted(set(labs))
    best = 0
    for p in permutations("ABCDEFG"[:max(3, len(found))], len(found)):
        m = dict(zip(found, p))
        best = max(best, sum(m[x] == r["g"] for x, r in zip(labs, RAZ["recenice"])))
    return best / len(labs), labs


# ---------------------------------------------------------------- bez modela

def test_relabel_po_redu_javljanja():
    segs = G.relabel([(5.0, 6.0, 0), (0.5, 2.0, 3), (2.5, 4.0, 0), (7.0, 8.0, 1)])
    assert [s["govornik"] for s in segs] == ["G1", "G2", "G2", "G3"]
    assert segs[0] == {"od": 0.5, "do": 2.0, "govornik": "G1"}


def test_rijeci_dobiju_govornika_i_otoci_se_izglade():
    segs = [{"od": 0.0, "do": 2.0, "govornik": "G1"}, {"od": 2.0, "do": 2.3, "govornik": "G2"},
            {"od": 2.3, "do": 5.0, "govornik": "G1"}, {"od": 5.2, "do": 8.0, "govornik": "G2"}]
    words = [{"w": f"r{i}", "s": s, "e": s + 0.25} for i, s in enumerate([0.2, 0.8, 2.05, 2.6, 3.5, 5.3, 6.0, 7.0])]
    out = G.assign_words(words, segs)
    # riječ na 2.05 (kratki otok G2 usred G1) ide G1; prava promjena na 5.2 ostaje
    assert [w["g"] for w in out] == ["G1", "G1", "G1", "G1", "G1", "G2", "G2", "G2"]
    assert "g" not in words[0], "ulazne riječi se ne smiju mijenjati"


def test_rijec_u_rupi_ide_najblizem():
    segs = [{"od": 0.0, "do": 1.0, "govornik": "G1"}, {"od": 3.0, "do": 4.0, "govornik": "G2"}]
    out = G.assign_words([{"w": "a", "s": 2.6, "e": 2.8}], segs)
    assert out[0]["g"] == "G2"


def test_odsjecak_ne_prelazi_na_drugog_govornika():
    w = [{"w": "jedan", "s": 0.0, "e": 0.3, "g": "G1"}, {"w": "dva", "s": 0.35, "e": 0.6, "g": "G1"},
         {"w": "tri", "s": 0.65, "e": 0.9, "g": "G2"}, {"w": "četiri", "s": 0.95, "e": 1.2, "g": "G2"}]
    assert split_segments(w, gap=0.3) == [[0, 1], [2, 3]]
    bez = [{k: v for k, v in x.items() if k != "g"} for x in w]
    assert split_segments(bez, gap=0.3) == [[0, 1, 2, 3]]


def test_druga_provjera_prebaci_krivo_grupirani_odsjecak(monkeypatch):
    import numpy as np
    glas = {0: np.array([1.0, 0, 0]), 1: np.array([0, 1.0, 0]), 2: np.array([0, 0, 1.0])}
    # stvarni govornici po vremenu: 0–10 s A, 10–20 B, 20–23 A (kratko pitanje), 23–30 C, 30–40 A
    def stvarni(t):
        return 0 if t < 10 or 20 <= t < 23 or t >= 30 else (1 if t < 20 else 2)
    monkeypatch.setattr(G, "_embedder", lambda m, t: None)
    monkeypatch.setattr(G, "_embed", lambda ex, a, s, e: glas[stvarni((s + e) / 2)] * 0.9 + 0.05)
    raw = [(0, 10, 0), (10, 20, 1), (20, 23, 2), (23, 30, 2), (30, 40, 0), (40, 40.5, 2)]
    out = G.refine(None, raw, "model")
    assert [k for *_, k in out] == [0, 1, 0, 2, 0, 2]  # pitanje vraćeno A-u; prekratki komad ostaje
    assert G.refine(None, [(0, 5, 0), (5, 9, 0)], "model") == [(0, 5, 0), (5, 9, 0)]


def test_imena():
    assert G.parse_names("G1=Marko, 2=Ivan ,g3=Ana") == {"G1": "Marko", "G2": "Ivan", "G3": "Ana"}


def test_plan_i_analiza_s_govornicima(tmp_path):
    proj = make_project(tmp_path)
    segs = truth_segments()
    (proj / "govornici.json").write_text(json.dumps({
        "govornici": G.speaker_stats(segs), "odsjecci": segs}), encoding="utf-8")
    run("govornici.py", proj, "--imena", "G1=Marko,G2=Ana")
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert {g["id"]: g["ime"] for g in gov["govornici"]} == {"G1": "Marko", "G2": "Ana", "G3": ""}

    run("plan.py", proj)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    for s in edit["odsjecci"]:
        # svaki odsječak ima jednog govornika i on je točan za sve njegove riječi
        rec = [r for r in RAZ["recenice"] if r["od"] - 0.01 <= s["od"] and s["do"] <= r["do"] + 0.01]
        assert len(rec) == 1, s
        assert s["govornik"] == "G" + str("ABC".index(rec[0]["g"]) + 1)
    txt = (proj / "transcript.txt").read_text(encoding="utf-8")
    assert "Marko: Bok svima" in txt and "Ana: Hvala na pozivu" in txt and "G3: Ja sam tada" in txt

    run("analyze.py", proj, "--bez-slike")
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    assert [g["id"] for g in an["govornici"]] == ["G1", "G2", "G3"]
    assert an["govornici"][0]["ime"] == "Marko"
    assert abs(sum(g["udio"] for g in an["govornici"]) - 1) < 0.02
    assert all(s.get("govornik") for s in an["odsjecci"])
    # isti brojevi odsječaka kao u edit.json
    assert [(s["id"], s["govornik"]) for s in an["odsjecci"]] == [(s["id"], s["govornik"]) for s in edit["odsjecci"]]
    assert "Govornici: G1 (Marko)" in (proj / "analiza.txt").read_text(encoding="utf-8")


def test_bez_govornika_sve_kao_prije(tmp_path):
    proj = make_project(tmp_path)
    run("analyze.py", proj, "--bez-slike")
    an = json.loads((proj / "analiza.json").read_text(encoding="utf-8"))
    assert an["govornici"] is None
    assert not any("govornik" in s for s in an["odsjecci"])


# ---------------------------------------------------------------- pravi model

def _models_ready():
    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        return False
    if os.environ.get("SHOFE_GOVORNICI_TEST") == "1":
        return True
    d = G.models_dir()
    return all((d / n).exists() for n in G.MODELS)


needs_model = pytest.mark.skipif(not _models_ready(),
                                 reason="sherpa-onnx modeli nisu skinuti (postavi SHOFE_GOVORNICI_TEST=1)")


@needs_model
def test_pravi_model_razgovor_tri_glasa(tmp_path):
    proj = make_project(tmp_path)
    r = run("govornici.py", proj)
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert len(gov["govornici"]) == 3, r.stdout
    words = G.load_words(proj)
    acc, labs = sentence_accuracy(words)
    # spec: govornik točan u 9 od 10 rečenica
    assert acc >= 0.9, f"točno {acc:.0%}: {labs}\n{r.stdout}"
    # imena preživljavaju ponovnu analizu
    run("govornici.py", proj, "--imena", "G1=Marko")
    run("govornici.py", proj, "--broj", "3")
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert gov["govornici"][0]["ime"] == "Marko" and len(gov["govornici"]) == 3
    assert sentence_accuracy(G.load_words(proj))[0] >= 0.9


@needs_model
def test_pravi_model_jedan_govornik(tmp_path):
    proj = tmp_path / "jedan"
    proj.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(FIX / "klip1.mp4"), "-c", "copy",
                    str(proj / "source.mp4")], check=True)
    # modeli u mapi s č/ć/ž i razmakom (korisničko ime na Windowsu može imati dijakritike)
    G.ensure_models()
    md = tmp_path / "modeli čćž đš"
    md.mkdir()
    for n in G.MODELS:
        shutil.copy(G.models_dir() / n, md / n)
    run("govornici.py", proj, env={"SHOFE_MODELI": str(md)})
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert [g["id"] for g in gov["govornici"]] == ["G1"]


# ---------------------------------------------------------------- pomak prozora (M7.4a)

def test_korak_po_duljini_snimke():
    assert G.korak_za(55) == G.KORAK_KRATKO == 1.0
    assert G.korak_za(299.9) == 1.0
    assert G.korak_za(300) == G.KORAK_DUGO == 2.5
    assert G.korak_za(3600) == 2.5
    assert G.korak_za(3600, 1) == 1.0 and G.korak_za(30, 2.5) == 2.5  # zadani korak vrijedi uvijek
    assert G.korak_za(60, 0) == 0.1 and G.korak_za(60, 25) == G.PROZOR  # unutar (0, prozor]


def test_stari_sherpa_bez_pomaka_radi_dalje(capsys):
    """sherpa-onnx < 1.13.6 nema window_shift_ratio: govornici rade s pomakom 1 s umjesto pada."""
    class Novi:
        def __init__(self, model, window_shift_ratio=0.1):
            self.model, self.ratio = model, window_shift_ratio

    class Stari:
        def __init__(self, model):
            self.model, self.ratio = model, None

    class SO:
        OfflineSpeakerSegmentationPyannoteModelConfig = Novi

    c = G._seg_config(SO, "seg.onnx", 2.5)
    assert c.ratio == pytest.approx(0.25) and c.model == "seg.onnx"
    SO.OfflineSpeakerSegmentationPyannoteModelConfig = Stari
    c = G._seg_config(SO, "seg.onnx", 2.5)
    assert c.ratio is None and c.model == "seg.onnx"
    assert "doctor.py --popravi" in capsys.readouterr().out
    G._seg_config(SO, "seg.onnx", 1.0)  # kratka snimka: ništa se ne gubi, bez napomene
    assert capsys.readouterr().out == ""


def _dugi_razgovor(tmp_path, puta=6):
    """razgovor.m4a 6× zaredom (~5,5 min, preko praga duge snimke) + rečenice s pomaknutim vremenima."""
    lst = tmp_path / "popis.txt"
    lst.write_text("".join(f"file '{(FIX / 'razgovor.m4a').as_posix()}'\n" for _ in range(puta)), encoding="utf-8")
    wav = tmp_path / "dugo.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-ac", "1", "-ar", "16000", str(wav)], check=True)
    from transcribe import load_audio
    x = load_audio(wav, G.SR)
    d = len(x) / G.SR / puta
    rec = [{**r, "od": r["od"] + i * d, "do": r["do"] + i * d} for i in range(puta) for r in RAZ["recenice"]]
    return x, rec


def _tocnost(raw, rec):
    segs = G.relabel(raw)
    labs = []
    for r in rec:
        ov = {}
        for s in segs:
            o = min(s["do"], r["do"]) - max(s["od"], r["od"])
            if o > 0:
                ov[s["govornik"]] = ov.get(s["govornik"], 0) + o
        labs.append(max(ov, key=ov.get) if ov else None)
    found = sorted({x for x in labs if x})
    best = 0
    for p in permutations("ABCDEFG"[:max(3, len(found))], len(found)):
        m = dict(zip(found, p))
        best = max(best, sum(m.get(x) == r["g"] for x, r in zip(labs, rec)))
    return best / len(rec), len(found)


@needs_model
def test_pravi_model_duga_snimka_veci_korak_isti_govornici(tmp_path, monkeypatch):
    """Duga snimka (≥ 5 min) ide s pomakom 2,5 s: isti govornici i ista točnost kao s 1 s, a brže.
    M7.3b4b: razgovor 3× (~2,8 min) uz prag duge snimke spušten na 2,5 min — isti put kroz kod (zadani korak
    po duljini), upola manje rada u CI-ju nego 6× (5,5 min)."""
    import time
    monkeypatch.setattr(G, "DUGA_SNIMKA", 150.0)
    x, rec = _dugi_razgovor(tmp_path, puta=3)
    assert len(x) / G.SR >= G.DUGA_SNIMKA
    assert G.korak_za(len(x) / G.SR) == G.KORAK_DUGO
    models = G.ensure_models()
    t = time.process_time()
    sporo = G.diarize(x, threads=2, models=models, korak=1.0)
    t_sporo = time.process_time() - t
    t = time.process_time()
    brzo = G.diarize(x, threads=2, models=models)  # zadano za dugu snimku = 2,5 s
    t_brzo = time.process_time() - t
    acc_s, n_s = _tocnost(sporo, rec)
    acc_b, n_b = _tocnost(brzo, rec)
    assert n_b == n_s == 3
    assert acc_b >= 0.9 and acc_b >= acc_s - 0.03, (acc_b, acc_s)
    # sherpa-onnx stvarno uzme pomak (bez njega bi vremena bila ista); očekivano ~2,5× brže.
    # Procesorsko vrijeme ovog procesa, ne zidni sat: u CI-ju (pytest -n) drugi radnici otimaju jezgre pa
    # zidni sat zna dati 30,5 / 29,6 s (Windows, #119) iako je posla upola manje.
    assert t_brzo < 0.8 * t_sporo, (t_brzo, t_sporo)


@needs_model
def test_pravi_model_korak_u_postavkama(tmp_path):
    proj = make_project(tmp_path)
    r = run("govornici.py", proj, "--korak", "2.5")
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert gov["postavke"]["korak"] == 2.5
    assert len(gov["govornici"]) == 3, r.stdout
    assert sentence_accuracy(G.load_words(proj))[0] >= 0.9
    run("govornici.py", proj)
    assert json.loads((proj / "govornici.json").read_text(encoding="utf-8"))["postavke"]["korak"] == 1.0


# ---------------------------------------------------------------- buka auta (M18.4b1)

def _razgovor_u_autu(tmp_path, snr=10):
    """razgovor.m4a + unutrašnjost auta u vožnji (spektar kao DEMAND TCAR) na `snr` dB u govornom pojasu → wav."""
    sys.path.insert(0, str(ROOT / "tests"))
    import make_buka_auta as B
    from transcribe import load_audio
    x = load_audio(FIX / "razgovor.m4a", G.SR)
    rec = [{"s": r["od"], "e": r["do"]} for r in RAZ["recenice"]]
    z, _ = B.pomijesaj(x, rec, B.buka_unutrasnjost(len(x) / G.SR), snr)
    p = tmp_path / "razgovor_auto.wav"
    B.pisi_wav(p, z)
    return p, z


def test_priprema_zvuka_zadano_samo_u_buci_auta(tmp_path, monkeypatch):
    """M19.1b4b (0.99.52): filtar niskih je zadan, ali se uključi samo uz jaku tutnjavu; „0” = do 0.99.51."""
    from transcribe import load_audio, razina_dbfs
    p, buka = _razgovor_u_autu(tmp_path)
    monkeypatch.delenv("SHOFE_GOVORNICI_PRIPREMA", raising=False)
    cist = load_audio(FIX / "razgovor.m4a", G.SR)
    z, pod = G.pripremi_zvuk(FIX / "razgovor.m4a", cist)
    assert z is cist and pod is None           # zadano: čista snimka ostaje ista
    z, pod = G.pripremi_zvuk(p, buka)
    assert pod["filtar_hz"] == 80 and z is not buka   # zadano: u buci auta filtar
    monkeypatch.setenv("SHOFE_GOVORNICI_PRIPREMA", "0")
    z, pod = G.pripremi_zvuk(p, buka)
    assert z is buka and pod is None           # kao do 0.99.51
    monkeypatch.setenv("SHOFE_GOVORNICI_PRIPREMA", "da")
    z, pod = G.pripremi_zvuk(FIX / "razgovor.m4a", cist)
    assert z is cist and pod is None           # čista snimka: ništa se ne mijenja ni kad je uključeno
    z, pod = G.pripremi_zvuk(p, buka)
    assert pod["filtar_hz"] == G.FILTAR_HZ == 80 and pod["tutnjava_db"] >= 15
    assert pod["pojacano_db"] > 0 and abs(razina_dbfs(z) - G.CILJ_DBFS) < 1.5 and float(abs(z).max()) <= 1.0
    assert len(z) == len(buka)
    monkeypatch.setenv("SHOFE_GOVORNICI_PRIPREMA", "0")
    assert G.pripremi_zvuk(p, buka)[1] is None
    monkeypatch.setenv("SHOFE_GOVORNICI_PRIPREMA", "120")
    assert G.pripremi_zvuk(p, buka)[1]["filtar_hz"] == 120


@needs_model
def test_pravi_model_razgovor_u_autu(tmp_path):
    """Zadano u buci auta (0.99.52, M19.1b4b) s pravim modelom: filtar niskih i čišćenje za segmentaciju, ispis,
    `postavke.priprema` i `postavke.ciscenje`, govornici pronađeni; s PRIPREMA=0 oboje null (kao do 0.99.51).
    Točnost se ovdje ne traži: na 55 s sintetskih glasova u buci ovisi o stroju (Linux 13 / 13, Windows 11 / 13);
    mjeri se na AMI-ju i VoxPopuliju u CI-ju (ODLUKE.md M19.1b4b)."""
    p, _ = _razgovor_u_autu(tmp_path)
    proj = make_project(tmp_path, with_video_audio=p)
    r = run("govornici.py", proj, env={"SHOFE_GOVORNICI_PRIPREMA": "", "SHOFE_GOVORNICI_CISCENJE": "",
                                       "SHOFE_GOVORNICI_DOPUNA": ""})
    assert "filtar niskih 80 Hz" in r.stdout and "buka oduzeta za traženje govora (spektar" in r.stdout
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert gov["postavke"]["priprema"]["filtar_hz"] == 80 and gov["postavke"]["priprema"]["pojacano_db"] > 0
    assert gov["postavke"]["ciscenje"] == {"metoda": "spektar", "glas_iz_ociscenog": False}
    # M19.1b4c (0.99.53): u buci i dopuna propuštenog govora (rupe pregledane, zapis u grupiranju)
    assert gov["postavke"]["dopuna"] == {"prag": G.DOPUNA_PRAG, "min_slicnost": G.DOPUNA_MIN_SLICNOST}
    assert "rupa_s" in gov["grupiranje"]["dopuna"]
    assert ("Tihi govor u buci: dopunjeno" in r.stdout) == (gov["grupiranje"]["dopuna"]["komada"] > 0)
    assert 2 <= len(gov["govornici"]) <= 4, r.stdout
    r = run("govornici.py", proj, env={"SHOFE_GOVORNICI_PRIPREMA": "0", "SHOFE_GOVORNICI_CISCENJE": "",
                                       "SHOFE_GOVORNICI_DOPUNA": ""})
    assert "filtar niskih" not in r.stdout and "buka oduzeta" not in r.stdout
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert gov["postavke"]["priprema"] is None and gov["postavke"]["ciscenje"] is None
    assert gov["postavke"]["dopuna"] is None and "dopuna" not in gov["grupiranje"]


# ---------------------------------------------------------------- tihi govornik u buci (M18.4b1b)

def test_ocisti_spektar_rekonstrukcija_i_buka():
    """Bez oduzimanja (pod = 1) zvuk se vrati isti; u buci auta tišina između rečenica (govorni pojas) bude
    barem 4 dB tiša, a govor ostane (najviše 2 dB tiši). Blokovi se spajaju bez rupa; kratak zvuk prođe."""
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.1, G.SR * 7).astype(np.float32)
    assert np.abs(G.ocisti_spektar(x, pod=1.0) - x).max() < 1e-5
    assert np.abs(G.ocisti_spektar(x, pod=1.0, blok_s=2.0) - x).max() < 1e-5   # više blokova
    assert len(G.ocisti_spektar(x[:100])) == 100
    sys.path.insert(0, str(ROOT / "tests"))
    import make_buka_auta as B
    from transcribe import load_audio
    g = load_audio(FIX / "razgovor.m4a", G.SR)
    rec = [{"s": r["od"], "e": r["do"]} for r in RAZ["recenice"]]
    z, _ = B.pomijesaj(g, rec, B.buka_unutrasnjost(len(g) / G.SR), 5)
    c = G.ocisti_spektar(z)
    assert len(c) == len(z) and c.dtype == np.float32

    def pojas(a):
        A = np.fft.rfft(a)
        f = np.fft.rfftfreq(len(a), 1 / G.SR)
        A[(f < 300) | (f > 3400)] = 0
        return np.fft.irfft(A, len(a))
    tisina = np.ones(len(z), bool)
    for r in rec:
        tisina[int(r["s"] * G.SR):int(r["e"] * G.SR)] = False
    db = lambda a, m: 10 * np.log10(float((pojas(a)[m] ** 2).mean()))
    assert db(z, tisina) - db(c, tisina) >= 4
    assert db(z, ~tisina) - db(c, ~tisina) <= 2


def test_ciscenje_zadano_samo_u_buci(tmp_path, monkeypatch):
    x = np.random.default_rng(1).normal(0, 0.05, G.SR * 3).astype(np.float32)
    monkeypatch.delenv("SHOFE_GOVORNICI_CISCENJE", raising=False)
    zs, zg, pod = G.ocisti_za_segmentaciju(None, x)
    assert zs is x and zg is x and pod is None
    # M19.1b4b (0.99.52): bez prekidača spektar kad se filtar uključio (jaka tutnjava); glas ostaje iz zvuka
    zs, zg, pod = G.ocisti_za_segmentaciju(None, x, u_buci=True)
    assert pod == {"metoda": "spektar", "glas_iz_ociscenog": False} and zg is x and zs is not x
    monkeypatch.setenv("SHOFE_GOVORNICI_CISCENJE", "0")
    assert G.ocisti_za_segmentaciju(None, x, u_buci=True)[2] is None
    monkeypatch.setenv("SHOFE_GOVORNICI_CISCENJE", "nesto")
    assert G.ocisti_za_segmentaciju(None, x)[2] is None
    monkeypatch.setenv("SHOFE_GOVORNICI_CISCENJE", "da")
    zs, zg, pod = G.ocisti_za_segmentaciju(None, x)
    assert pod == {"metoda": "spektar", "glas_iz_ociscenog": False} and zg is x and zs is not x and len(zs) == len(x)
    monkeypatch.setenv("SHOFE_GOVORNICI_CISCENJE", "spektar+glas")
    zs, zg, pod = G.ocisti_za_segmentaciju(None, x)
    assert pod["glas_iz_ociscenog"] and zg is zs
    # afftdn: ffmpeg čita izvor; duljina uvijek kao izvorni zvuk
    sys.path.insert(0, str(ROOT / "tests"))
    import make_buka_auta as B
    B.pisi_wav(tmp_path / "x.wav", x)
    monkeypatch.setenv("SHOFE_GOVORNICI_CISCENJE", "afftdn")
    zs, zg, pod = G.ocisti_za_segmentaciju(tmp_path / "x.wav", x)
    assert pod["metoda"] == "afftdn" and zg is x and len(zs) == len(x) and float(np.abs(zs - x).max()) > 0
    zs, _, _ = G.ocisti_za_segmentaciju(tmp_path / "x.wav", x[:-37], ucitaj=lambda *a: x)
    assert len(zs) == len(x) - 37


def test_diarize_segmentacija_iz_ociscenog(monkeypatch):
    """samples_seg ide sherpa-onnxu (segmentacija); bez njega isti zvuk kao prije."""
    vidio = []
    monkeypatch.setattr(G, "_sherpa", lambda s, *a, **k: vidio.append(s) or [(0.0, 1.0, 0)])
    x = np.zeros(G.SR * 2, np.float32)
    y = np.ones(G.SR * 2, np.float32)
    assert G.diarize(x, models=("seg", "emb"), samples_seg=y) == [(0.0, 1.0, 0)]
    assert vidio[-1] is y
    G.diarize(x, models=("seg", "emb"))
    assert vidio[-1] is x


@needs_model
def test_pravi_model_ciscenje(tmp_path):
    """SHOFE_GOVORNICI_CISCENJE=spektar s pravim modelom: ispis, `postavke.ciscenje`, govornici pronađeni."""
    p, _ = _razgovor_u_autu(tmp_path)
    proj = make_project(tmp_path, with_video_audio=p)
    r = run("govornici.py", proj, env={"SHOFE_GOVORNICI_CISCENJE": "spektar"})
    assert "buka oduzeta za traženje govora (spektar; glas iz izvornog zvuka)" in r.stdout
    gov = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert gov["postavke"]["ciscenje"] == {"metoda": "spektar", "glas_iz_ociscenog": False}
    assert 2 <= len(gov["govornici"]) <= 4, r.stdout
    r = run("govornici.py", proj, env={"SHOFE_GOVORNICI_CISCENJE": "0"})   # 0.99.52: u buci zadano spektar
    assert json.loads((proj / "govornici.json").read_text(encoding="utf-8"))["postavke"]["ciscenje"] is None


# ---------------------------------------------------------------- M19.1c: model glasa (mjerni prekidač)

def test_model_glasa_iz_prekidaca(monkeypatch, capsys):
    monkeypatch.delenv(G.GLAS_ENV, raising=False)
    assert G.model_glasa() == G.GLAS_ZADANI == "vox"
    for v, k in (("zhen", "zhen"), ("CAMPPLUS_ZHEN", "zhen"), ("zh+en", "zhen"), ("vox", "vox"), (" ", "vox")):
        monkeypatch.setenv(G.GLAS_ENV, v)
        assert G.model_glasa() == k, v
    monkeypatch.setenv(G.GLAS_ENV, "titanet")
    assert G.model_glasa() == "vox" and "nije poznat model glasa" in capsys.readouterr().out
    # zadani model glasa je onaj iz MODELS (doctor / brzina skidaju isti), drugi je Apache-2.0
    assert G.GLASOVI["vox"][0] in G.MODELS and G.GLASOVI["vox"][1:] == G.MODELS[G.GLASOVI["vox"][0]]
    assert G.GLASOVI["zhen"][3].startswith("Apache-2.0") and len(G.GLASOVI["zhen"][2]) == 64


def test_ensure_models_drugi_glas(tmp_path, monkeypatch):
    """S glasom zhen skine se i njegov model (pored zadanih), vrati se njegov put; bez prekidača kao prije."""
    skinuto = []

    def lazni(url, dest):
        skinuto.append(url.rsplit("/", 1)[-1])
        dest.write_bytes(b"x")

    monkeypatch.setattr(G, "_download", lazni)
    monkeypatch.delenv(G.GLAS_ENV, raising=False)
    for n in G.MODELS:      # zadani modeli već postoje
        (tmp_path / n).write_bytes(b"m")
    seg, glas = G.ensure_models(tmp_path)
    assert glas == tmp_path / "glas_campplus.onnx" and not skinuto
    monkeypatch.setenv(G.GLAS_ENV, "zhen")
    seg, glas = G.ensure_models(tmp_path)
    assert glas == tmp_path / "glas_campplus_zhen.onnx" and glas.exists()
    assert skinuto == ["3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"]
    assert G.ensure_models(tmp_path, glas="vox")[1] == tmp_path / "glas_campplus.onnx"


def test_workflowi_s_glasom():
    wf = (ROOT / ".github" / "workflows" / "grupiranje.yml").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_GLAS: ${{ matrix.glas }}" in wf and "grupiranje-paketi-${{ matrix.glas }}" in wf
    wf = (ROOT / ".github" / "workflows" / "govornici.yml").read_text(encoding="utf-8")
    assert "SHOFE_GOVORNICI_GLAS: ${{ inputs.glas || '' }}" in wf
    assert wf.count("inputs.poslovi || 'mjeri,sat,ami,asr,preklop'") == 5   # M19.2a: i posao asr; M19.2c3a: preklop


def test_niti_govornika(monkeypatch):
    """M20.1c3a (0.99.59): fizičke jezgre, najviše 8; nepoznato → logičke // 2; SHOFE_GOVORNICI_NITI je mjerni
    prekidač."""
    monkeypatch.delenv(G.NITI_ENV, raising=False)
    # (logičkih, fizičkih) → niti: CI runner 4 / 2 → 2; laptop 8 / 4 → 4; 4 bez hyper-threadinga → 4; 32 / 16 → 8
    assert [G.niti_govornika(n, f) for n, f in ((4, 2), (8, 4), (4, 4), (12, 6), (32, 16), (2, 2), (1, 1))] == \
        [2, 4, 4, 6, 8, 2, 1]
    assert G.niti_govornika(8, None) == 4 and G.niti_govornika(1, None) == 1
    assert 1 <= G.niti_govornika() <= 8
    monkeypatch.setenv(G.NITI_ENV, "4")
    assert G.niti_govornika(4, 2) == 4
    monkeypatch.setenv(G.NITI_ENV, "x")
    assert G.niti_govornika(4, 2) == 2


def test_stoperica_zbraja_po_fazi():
    info = {}
    f = G._Stoperica(info)
    f("a")
    f("b")
    f("a")
    assert set(info["faze"]) == {"a", "b"} and all(v >= 0 for v in info["faze"].values())
    G._Stoperica(None)("a")    # bez info: ništa se ne zapisuje, ne pada


@needs_model
def test_pravi_model_niti_i_faze(tmp_path):
    """govornici.json zapisuje broj niti i vrijeme po fazama; s 1 niti isti govornici kao sa zadanim brojem."""
    proj = make_project(tmp_path)
    r = run("govornici.py", proj, "--broj", "3", env={G.NITI_ENV: "1"})
    jedna = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert jedna["niti"] == 1 and "Vrijeme govornika (1 niti)" in r.stdout
    assert {"sherpa", "glasovi", "grupiranje", "refine"} <= set(jedna["faze_s"])
    assert sum(jedna["faze_s"].values()) <= jedna["trajanje_s"] + 0.5
    (proj / "govornici.json").unlink()
    run("govornici.py", proj, "--broj", "3", env={G.NITI_ENV: "2"})
    dvije = json.loads((proj / "govornici.json").read_text(encoding="utf-8"))
    assert dvije["niti"] == 2
    assert [g["govornik"] for g in dvije["odsjecci"]] == [g["govornik"] for g in jedna["odsjecci"]]
    assert all(abs(a["od"] - b["od"]) < 0.05 and abs(a["do"] - b["do"]) < 0.05
               for a, b in zip(dvije["odsjecci"], jedna["odsjecci"]))
