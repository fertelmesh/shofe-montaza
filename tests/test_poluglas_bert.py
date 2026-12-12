"""M17.2d2d: poluglas_bert.py (veliki model poluglasa u proizvodu) — bez pravog modela: sićušan ONNX graf istog
ulaza / izlaza, lažno skidanje, kontrolna suma, doctor.py --preuzmi."""
import hashlib
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import poluglas_bert as pb  # noqa: E402

SR = pb.SR
onnx = pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")


def _mali_onnx(put, w, b=0.0):
    """input_features (1, T, 160) → p (1, T) = sigmoid(x · w + b)."""
    from onnx import TensorProto, helper, numpy_helper
    W = numpy_helper.from_array(np.asarray(w, np.float32).reshape(160, 1), "W")
    B = numpy_helper.from_array(np.asarray([b], np.float32), "B")
    os_ = numpy_helper.from_array(np.asarray([2], np.int64), "os")
    g = helper.make_graph(
        [helper.make_node("MatMul", ["input_features", "W"], ["m"]),
         helper.make_node("Add", ["m", "B"], ["a"]),
         helper.make_node("Squeeze", ["a", "os"], ["s"]),
         helper.make_node("Sigmoid", ["s"], ["p"])],
        "mali", [helper.make_tensor_value_info("input_features", TensorProto.FLOAT, [1, "T", 160])],
        [helper.make_tensor_value_info("p", TensorProto.FLOAT, [1, "T"])], initializer=[W, B, os_])
    m = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)])
    m.ir_version = 8
    onnx.save(m, str(put))
    return put


def _pojas(hz):
    """Mel pojas s vrhom najbliže `hz`."""
    f = pb.mel_filtri()
    return int(np.argmax(f[int(round(hz / (SR / pb.N_FFT)))]))


def _ton_model(tmp_path, hz=300.0, nagib=2.5, b=-6.0):
    """„Detektor” jednog tona: oba okvira od 10 ms u pojasu tona."""
    k = _pojas(hz)
    w = np.zeros(160, np.float32)
    w[k] = w[80 + k] = nagib
    return _mali_onnx(tmp_path / "m.onnx", w, b)


def _sum_s_tonom(trajanje, tonovi, hz=300.0, sjeme=3):
    rng = np.random.default_rng(sjeme)
    x = 0.05 * rng.normal(size=int(trajanje * SR)).astype(np.float32)
    t = np.arange(len(x)) / SR
    for od, do in tonovi:
        m = (t >= od) & (t < do)
        x[m] += 0.5 * np.sin(2 * np.pi * hz * t[m]).astype(np.float32)
    return x


def test_ucitaj_isto_kao_numpy(tmp_path):
    rng = np.random.default_rng(0)
    w = rng.normal(0, 0.1, 160).astype(np.float32)
    f = pb.ucitaj(_mali_onnx(tmp_path / "m.onnx", w, 0.3), niti=1)
    for n in (SR * 2, SR * 3 + 123, 399):
        x = rng.normal(0, 0.1, n).astype(np.float32)
        p = f(x)
        assert len(p) == pb.broj_okvira(n)
        z = pb.znacajke(x)
        if len(z):
            ocek = pb.dopuni(1 / (1 + np.exp(-(z @ w + 0.3))), pb.broj_okvira(n))
            assert np.allclose(p, ocek, atol=1e-5)


def test_poluglas_preko_granice_prozora_jedan(tmp_path):
    """Snimka od 35 s → 4 prozora 10 + 2×2 s (granice jezgri 8,76 / 17,5 / 26,24 s); „eee” baš preko granice
    nađe se kao jedan, kao i onaj usred prozora; u šumu ništa."""
    x = _sum_s_tonom(35.0, [(17.0, 18.0), (22.0, 22.6)])
    prozori = pb.komadi_s_preklopom(len(x))
    assert len(prozori) == 4
    granice = [ja / SR for _, _, ja, _ in prozori[1:]]
    assert any(17.0 < g < 18.0 for g in granice)
    pol, p = pb.poluglasovi(x, put=_ton_model(tmp_path), niti=1)
    assert len(p) == int(np.ceil(len(x) / pb.UZ_OKVIR))
    assert len(pol) == 2, pol
    (a, b), (c, d) = pol
    assert abs(a - 17.0) < 0.1 and abs(b - 18.0) < 0.1
    assert abs(c - 22.0) < 0.1 and abs(d - 22.6) < 0.1


def test_intervali_kao_kartica_modela():
    p = np.zeros(100, np.float32)
    p[10:13] = 0.9      # 0,06 s < 0,08 → van
    p[20:30] = 0.9      # 0,2 s
    p[0:5] = 0.9        # na početku snimke → van
    p[95:] = 0.9        # na kraju → van
    assert pb.intervali(p) == [(0.4, 0.6)]
    assert pb.intervali(p, bez_ruba=False) == [(0.0, 0.1), (0.4, 0.6), (1.9, 2.0)]


def test_stanje_bez_i_s_modelom(tmp_path):
    ok, poruka = pb.stanje(tmp_path)
    assert not ok and "--preuzmi poluglas" in poruka
    pb.put_modela(tmp_path).parent.mkdir(parents=True)
    pb.put_modela(tmp_path).write_bytes(b"x" * 10)
    ok, poruka = pb.stanje(tmp_path)
    assert ok and "w2v-BERT" in poruka
    with pytest.raises(pb.Greska):
        pb.ucitaj(tmp_path / "nema.onnx")


class _Odgovor:
    def __init__(self, b):
        self.b = b

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _lazni(sadrzaj, sha=None):
    sha = sha or hashlib.sha256(sadrzaj).hexdigest()
    trazeno = []

    def otvori(url):
        trazeno.append(url)
        if url.endswith(".sha256"):
            return _Odgovor(f"{sha}  {pb.DATOTEKA}\n".encode())
        if url.endswith("/LICENSE"):
            return _Odgovor(b"Apache License 2.0")
        if url.endswith("/README.md"):
            return _Odgovor("izvor: classla".encode())
        raise OSError("404")

    def skini(url, dest, ispis=print):
        trazeno.append(url)
        dest.write_bytes(sadrzaj)
    return otvori, skini, trazeno


@pytest.fixture
def bez_upisane_sume(monkeypatch):
    """Put prije upisa sume u kod (i ako se ikad ponovo objavi): suma iz `<DATOTEKA>.sha256` u izdanju."""
    monkeypatch.setattr(pb, "SHA256", None)


def test_upisana_suma_objavljenog_izdanja():
    """M17.2d2d2: suma objavljene datoteke je u kodu (64 hex znaka) i ima prednost pred .sha256 iz izdanja."""
    assert isinstance(pb.SHA256, str) and len(pb.SHA256) == 64
    assert pb.SHA256 == pb.SHA256.lower() and all(c in "0123456789abcdef" for c in pb.SHA256)

    def otvori(url):
        raise AssertionError("ne treba mreža za sumu")
    assert pb.ocekivani_sha(otvori=otvori) == pb.SHA256


def test_upisana_suma_kriva_datoteka(tmp_path):
    """Datoteka koja ne odgovara upisanoj sumi (npr. zamijenjena u izdanju) se ne zadrži."""
    otvori, skini, _ = _lazni(b"druga datoteka")
    with pytest.raises(pb.Greska, match="kontrolna suma"):
        pb.ensure_model(tmp_path, ispis=lambda *a, **k: None, skini=skini, otvori=otvori)
    assert not pb.ima_model(tmp_path)


def test_ensure_model_skine_provjeri_licenca(tmp_path, bez_upisane_sume):
    otvori, skini, trazeno = _lazni(b"model" * 100)
    poruke = []
    p = pb.ensure_model(tmp_path, ispis=lambda *a, **k: poruke.append(a[0]), skini=skini, otvori=otvori)
    assert p == pb.put_modela(tmp_path) and p.read_bytes() == b"model" * 100
    m = p.parent
    assert (m / "LICENSE").read_text() == "Apache License 2.0"
    assert "classla" in (m / "README.md").read_text(encoding="utf-8")
    assert "Apache-2.0" in (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert pb.URL + ".sha256" in trazeno and pb.URL in trazeno
    assert not list(m.glob("*.skinuto"))
    # drugi put ništa ne skida
    trazeno.clear()
    assert pb.ensure_model(tmp_path, skini=skini, otvori=otvori) == p and trazeno == []


def test_ensure_model_kriva_suma(tmp_path, bez_upisane_sume):
    otvori, skini, _ = _lazni(b"pokvareno", sha="0" * 64)
    with pytest.raises(pb.Greska, match="kontrolna suma"):
        pb.ensure_model(tmp_path, ispis=lambda *a, **k: None, skini=skini, otvori=otvori)
    assert not pb.ima_model(tmp_path)
    assert not list(pb.mapa_modela(tmp_path).glob(pb.DATOTEKA + "*"))


def test_ensure_model_upisana_suma_ima_prednost(tmp_path, monkeypatch):
    sadrzaj = b"abc" * 10
    otvori, skini, trazeno = _lazni(sadrzaj, sha="1" * 64)      # .sha256 u izdanju bi bio kriv
    monkeypatch.setattr(pb, "SHA256", hashlib.sha256(sadrzaj).hexdigest())
    pb.ensure_model(tmp_path, ispis=lambda *a, **k: None, skini=skini, otvori=otvori)
    assert pb.ima_model(tmp_path)
    assert not any(u.endswith(".sha256") for u in trazeno)


def test_ensure_model_bez_interneta(tmp_path, bez_upisane_sume):
    def otvori(url):
        raise OSError("nema mreže")
    with pytest.raises(pb.Greska, match="Provjeri internet"):
        pb.ensure_model(tmp_path, ispis=lambda *a, **k: None, otvori=otvori, skini=lambda *a, **k: None)


def test_ensure_model_bez_interneta_upisana_suma(tmp_path):
    """S upisanom sumom do mreže dođe tek skidanje — i ono mora javiti „Provjeri internet”."""
    def skini(url, dest, ispis=print):
        raise OSError("nema mreže")
    with pytest.raises(pb.Greska, match="Provjeri internet"):
        pb.ensure_model(tmp_path, ispis=lambda *a, **k: None, skini=skini, otvori=lambda u: None)
    assert not pb.ima_model(tmp_path)


def test_skini_preko_http(tmp_path):
    """Pravo skidanje (lokalni HTTP poslužitelj bez Range): nedovršeni `.dio` se prepiše cijelim."""
    izvor = tmp_path / "izvor"
    izvor.mkdir()
    sadrzaj = np.random.default_rng(0).bytes(3 << 20)
    (izvor / "m.onnx").write_bytes(sadrzaj)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(izvor), **k)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        dest = tmp_path / "m.onnx"
        (tmp_path / "m.onnx.dio").write_bytes(b"star")
        poruke = []
        pb._skini(f"http://127.0.0.1:{srv.server_address[1]}/m.onnx", dest,
                  ispis=lambda *a, **k: poruke.append(a[0]))
        assert dest.read_bytes() == sadrzaj
        assert any("100 %" in m for m in poruke)
    finally:
        srv.shutdown()


def test_doctor_preuzmi(monkeypatch, tmp_path):
    import doctor
    poruke = []
    monkeypatch.setattr(pb, "ensure_model", lambda ispis=print: tmp_path / "x.onnx")
    monkeypatch.setattr(pb, "stanje", lambda: (True, "w2v-BERT 815 MB"))
    assert doctor.preuzmi("poluglas", ispis=poruke.append) == 0
    assert any("w2v-BERT" in m for m in poruke)

    def pukne(ispis=print):
        raise pb.Greska("nema mreže")
    monkeypatch.setattr(pb, "ensure_model", pukne)
    assert doctor.preuzmi("poluglas", ispis=poruke.append) == 1
    assert doctor.preuzmi("nesto", ispis=poruke.append) == 1


def test_cli_stanje(tmp_path):
    import os
    env = dict(os.environ, SHOFE_MODELI=str(tmp_path), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "poluglas_bert.py")], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    assert r.returncode == 0 and "--preuzmi poluglas" in r.stdout


def test_vrh_ram():
    """Linux / Mac: ru_maxrss; Windows: PeakWorkingSetSize (ctypes) — u CI-ju se provjeri na oba."""
    ram = pb.vrh_ram_mb()
    assert ram is not None and 10 < ram < 1e6
    _ = np.ones(40 << 20, np.uint8)      # 40 MB
    assert pb.vrh_ram_mb() >= ram


def test_izmjeri(tmp_path):
    x = _sum_s_tonom(12.0, [(5.0, 5.5)])
    pol, mj = pb.izmjeri(x, put=_ton_model(tmp_path), niti=1)
    assert len(pol) == 1 and mj["poluglasova"] == 1 and mj["poluglasovi"] == [[round(pol[0][0], 3),
                                                                              round(pol[0][1], 3)]]
    assert mj["minuta"] == 0.2 and mj["sekundi"] >= 0 and mj["s_po_minuti"] >= 0 and mj["niti"] == 1
    assert mj["vrh_ram_mb"] is None or mj["vrh_ram_mb"] > 0
    # M17.2d2f: procesor i VNNI uz mjerenje (brzina ovisi o njima)
    assert "procesor" in mj and mj["vnni"] in (True, False, None) and mj["avx512"] in (True, False, None)


def test_cli_mjeri(tmp_path):
    """`poluglas_bert.py snimka.wav --mjeri m.json` s modelom u SHOFE_MODELI (sićušan graf)."""
    import json
    import os
    import wave
    put = pb.put_modela(tmp_path / "modeli")
    put.parent.mkdir(parents=True)
    _ton_model(tmp_path).replace(put)
    x = _sum_s_tonom(12.0, [(5.0, 5.5)])
    wav = tmp_path / "snimka s razmakom.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    env = dict(os.environ, SHOFE_MODELI=str(tmp_path / "modeli"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "poluglas_bert.py"), str(wav), "--mjeri",
                        str(tmp_path / "m.json"), "--niti", "1", "--json"], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(json.loads(r.stdout)) == 1 and "po minuti" in r.stderr and "1 niti" in r.stderr
    mj = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    assert mj["poluglasova"] == 1 and abs(mj["poluglasovi"][0][0] - 5.0) < 0.1 and mj["minuta"] == 0.2


# --- M17.2d2e: plan.py u reelu koristi veliki model kad je preuzet ----------------------------------------------

def _projekt_wav(proj, x):
    import wave
    proj.mkdir(parents=True, exist_ok=True)
    with wave.open(str(proj / "source.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return proj


def _model_u_mapi(tmp_path, monkeypatch):
    """Sićušan „detektor tona” na mjestu pravog modela (SHOFE_MODELI)."""
    mapa = tmp_path / "modeli"
    monkeypatch.setenv("SHOFE_MODELI", str(mapa))
    put = pb.put_modela()
    put.parent.mkdir(parents=True, exist_ok=True)
    _ton_model(put.parent)
    (put.parent / "m.onnx").replace(put)
    return put


def test_koristi_veliki_po_trajanju_i_postavci(monkeypatch):
    import poluglas
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    assert poluglas.nacin_velikog() == "auto"
    assert poluglas.koristi_veliki(60.0, ima_model=True)
    assert not poluglas.koristi_veliki(60.0, ima_model=False)          # nije preuzet → mali
    assert poluglas.koristi_veliki(poluglas.VELIKI_DO, ima_model=True)       # duga snimka → kaskada (M17.2d2g2)
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "reel")
    assert poluglas.nacin_velikog() == "reel"
    assert poluglas.koristi_veliki(60.0, ima_model=True)
    assert not poluglas.koristi_veliki(poluglas.VELIKI_DO, ima_model=True)   # „reel”: duga snimka → mali
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "1")
    assert poluglas.koristi_veliki(3600.0, ima_model=True)
    assert not poluglas.koristi_veliki(3600.0, ima_model=False)
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "0")
    assert not poluglas.koristi_veliki(30.0, ima_model=True)


def test_iz_velikog_p_i_zastita_kratke_rijeci():
    import poluglas
    p = np.zeros(200, np.float32)
    p[50:70] = 0.8
    p[55] = 0.95
    p[120:130] = 0.7
    words = [{"w": "dakle", "s": 0.6, "e": 1.5},          # razvučena preko „eee” (1,0–1,4 s) → reže se
             {"w": "je", "s": 2.38, "e": 2.6}]            # kratka normalna riječ, 2,4–2,6 s pokriva cijelu → ostaje
    out = poluglas.iz_velikog([(1.0, 1.4), (2.4, 2.6)], p, words)
    assert out[0] == {"od": 1.0, "do": 1.4, "p": 0.95}
    assert out[1]["zadrzi"] is True and out[1]["zastita"] == "rijec" and out[1]["p"] == 0.7
    assert poluglas.iz_edita({"poluglasovi": out}) == [(1.0, 1.4)]


def test_dopuni_edit_reel_veliki_model(tmp_path, monkeypatch):
    """Reel (20 s) s preuzetim modelom → poluglasovi iz velikog modela, edit "poluglasovi_model": "veliki"."""
    import poluglas
    monkeypatch.delenv("SHOFE_POLUGLASOVI", raising=False)
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    _model_u_mapi(tmp_path, monkeypatch)
    proj = _projekt_wav(tmp_path / "p", _sum_s_tonom(20.0, [(5.0, 5.6), (12.0, 12.4)]))
    words = [{"w": "Dobar", "s": 0.5, "e": 4.9}, {"w": "dan", "s": 5.7, "e": 11.9}]
    e, poruke = {}, []
    n = poluglas.dopuni_edit(proj, e, words, ispis=poruke.append)
    assert e["poluglasovi_model"] == "veliki" and n == 2, (e, poruke)
    (a, b), (c, d) = [(z["od"], z["do"]) for z in e["poluglasovi"]]
    assert abs(a - 5.0) < 0.1 and abs(b - 5.6) < 0.1 and abs(c - 12.0) < 0.1 and abs(d - 12.4) < 0.1
    assert any("velikim modelom" in m for m in poruke)
    # M17.2d2f: koliko je trajao veliki model — u edit.json i u ispisu
    assert e["poluglasovi_s"] >= 0 and any(m.startswith("   veliki model:") and "po minuti zvuka" in m
                                            for m in poruke), poruke
    # isključen → mali model (isti projekt); trajanje velikog iz starog edita ne ostaje
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "0")
    e2 = dict(e)
    poluglas.dopuni_edit(proj, e2, words, ispis=poruke.append)
    assert e2["poluglasovi_model"] == "mali" and "poluglasovi_s" not in e2


def test_dopuni_edit_duga_snimka_mali_model(tmp_path, monkeypatch):
    import poluglas
    monkeypatch.setenv("SHOFE_POLUGLAS_VELIKI", "reel")     # do 0.99.37 zadano: duga snimka malim modelom
    _model_u_mapi(tmp_path, monkeypatch)
    monkeypatch.setattr(poluglas, "VELIKI_DO", 10.0)       # „duga” = od 10 s (umjesto 5 min)
    proj = _projekt_wav(tmp_path / "p", _sum_s_tonom(12.0, [(5.0, 5.6)]))
    e = {}
    poluglas.dopuni_edit(proj, e, [{"w": "dan", "s": 0.5, "e": 11.0}], ispis=lambda *a: None)
    assert e["poluglasovi_model"] == "mali"


def test_dopuni_edit_pokvaren_veliki_ide_mali(tmp_path, monkeypatch):
    import poluglas
    monkeypatch.delenv("SHOFE_POLUGLAS_VELIKI", raising=False)
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path / "modeli"))
    put = pb.put_modela()
    put.parent.mkdir(parents=True)
    put.write_bytes(b"nije onnx")
    proj = _projekt_wav(tmp_path / "p", _sum_s_tonom(8.0, [(3.0, 3.5)]))
    e, poruke = {}, []
    n = poluglas.dopuni_edit(proj, e, [{"w": "dan", "s": 0.5, "e": 7.0}], ispis=poruke.append)
    assert e["poluglasovi_model"] == "mali" and n == len(e["poluglasovi"])
    assert any(m.startswith("[!!] veliki model") for m in poruke)


def test_plan_py_ispise_veliki_model(tmp_path, monkeypatch):
    """Pravi plan.py na projektu s transkriptom: edit.json s velikim modelom, ispis kaže koliko ostaje."""
    import json
    import os
    _model_u_mapi(tmp_path, monkeypatch)
    proj = _projekt_wav(tmp_path / "p", _sum_s_tonom(20.0, [(5.0, 5.6), (9.0, 9.3)]))
    words = [{"w": "Dobar", "s": 0.5, "e": 5.8, "p": 0.9}, {"w": "je", "s": 8.98, "e": 9.3, "p": 0.9},
             {"w": "dan.", "s": 9.4, "e": 10.0, "p": 0.9}]
    tr = {"jezik": "hr", "segmenti": [{"od": 0.5, "do": 10.0, "tekst": "Dobar je dan.", "rijeci": words}],
          "words": words, "segments": [{"start": 0.5, "end": 10.0, "text": "Dobar je dan.", "words": words}]}
    (proj / "transcript.json").write_text(json.dumps(tr), encoding="utf-8")
    env = dict(os.environ, SHOFE_MODELI=os.environ["SHOFE_MODELI"], PYTHONUTF8="1")
    env.pop("SHOFE_POLUGLAS_VELIKI", None)
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj)], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr + r.stdout
    e = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert e["poluglasovi_model"] == "veliki"
    assert "veliki model" in r.stdout and "1 ostaje" in r.stdout, r.stdout


# --- M17.2d2f: brzina velikog modela ------------------------------------------------------------------------

def test_zadane_niti_kao_whisper(monkeypatch):
    import procesor
    import transcribe
    assert pb.zadane_niti() == procesor.broj_niti() == transcribe.broj_niti()
    monkeypatch.setattr(pb.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(procesor.os, "cpu_count", lambda: 16)
    assert pb.zadane_niti() == 8          # laptop s 8 jezgri / 16 niti: prije uvijek 4


def test_opis_trajanja():
    import poluglas
    t = poluglas.opis_trajanja(34.0, 68.0, cpu={"procesor": "AMD EPYC 7763", "vnni": False})
    assert t.startswith("   veliki model: 34 s (30 s po minuti zvuka; AMD EPYC 7763, ")
    assert t.endswith(" niti, bez VNNI-ja)")
    assert "VNNI ?" in poluglas.opis_trajanja(1.0, 60.0, cpu={})
    assert ", VNNI)" in poluglas.opis_trajanja(1.0, 60.0, cpu={"procesor": "x", "vnni": True})
