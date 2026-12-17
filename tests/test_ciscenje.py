"""M21.1b2: neuronsko uklanjanje buke (ciscenje.py) kao mjerni prekidač puta „govor u buci”."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import ciscenje  # noqa: E402
import transcribe  # noqa: E402

SR = 16000
BUKA = {"filtar_hz": transcribe.FILTAR_HZ, "pojacano_db": 0.0, "tutnjava_db": 28.0}
KLJUCEVI = ("SHOFE_CISCENJE_MODEL", "SHOFE_CISCENJE_PRIGUSENJE", "SHOFE_CISCENJE_MIJES", "SHOFE_BUKA_WHISPER_ULAZ",
            "SHOFE_PREPOZNAVANJE_BUKA") + transcribe.MJERNI_PREKIDACI


@pytest.fixture
def cist(monkeypatch):
    for k in KLJUCEVI:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(transcribe._MJ_VAD, "ocisceno", None)
    monkeypatch.setitem(transcribe._MJ_VAD, "izvorni", None)


def _ulaz(sekundi=3, sjeme=5):
    rng = np.random.default_rng(sjeme)
    t = np.arange(sekundi * SR) / SR
    buka = (rng.standard_normal(len(t)) * 0.05).astype(np.float32)
    ton = (0.3 * np.sin(2 * np.pi * 440 * t) * (t > sekundi / 2)).astype(np.float32)
    return buka + ton


def test_model_iz_okoline(cist, monkeypatch):
    assert ciscenje.model_iz_okoline() is None
    for v, ime in (("gtcrn", "gtcrn"), ("GTCRN_simple", "gtcrn"), ("dpdfnet2", "dpdfnet2"),
                   ("dpdfnet-baseline", "dpdfnet_baseline"), ("spektar", None), ("0", None)):
        monkeypatch.setenv("SHOFE_CISCENJE_MODEL", v)
        assert ciscenje.model_iz_okoline() == ime
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "rnnoise")
    with pytest.raises(ValueError):
        ciscenje.model_iz_okoline()
    assert ciscenje.prigusenje_iz_okoline() is None
    for v, p in (("12", 12.0), ("7,5", 7.5), ("-3", 0.0), ("x", None)):
        monkeypatch.setenv("SHOFE_CISCENJE_PRIGUSENJE", v)
        assert ciscenje.prigusenje_iz_okoline() == p


def test_modeli_permisivne_licence():
    for ime, (dat, digest, lic, vrsta) in ciscenje.MODELI.items():
        assert dat.endswith(".onnx") and len(digest) == 64 and vrsta in ("gtcrn", "dpdfnet")
        assert lic.split()[0] in ("MIT", "Apache-2.0")


def test_po_blokovima_ista_duljina_i_pretapanje():
    x = np.arange(100_000, dtype=np.float32)
    # identitet ostaje identitet kroz sve blokove i preklope
    y = ciscenje.po_blokovima(x, lambda d: d.copy(), sr=1000, blok_s=7.0, preklop_s=0.5)
    assert y.dtype == np.float32 and len(y) == len(x) and np.allclose(y, x, rtol=1e-6)
    # fn koji svakom bloku doda drugu konstantu: unutar bloka konstanta, na preklopu glatki prijelaz
    poziv = []

    def fn(d):
        poziv.append(len(d))
        return np.full(len(d), float(len(poziv)), np.float32)

    y = ciscenje.po_blokovima(np.zeros(20_000, np.float32), fn, sr=1000, blok_s=7.0, preklop_s=0.5)
    assert len(y) == 20_000 and poziv[0] == 7500 and len(poziv) == 3
    assert y[0] == 1 and y[6999] == 1 and y[7000] == 1 and 1.4 < y[7250] < 1.6 and y[7600] == 2
    assert np.all(np.abs(np.diff(y)) < 0.01)                    # bez skoka na granici
    # kratko: jedan poziv; fn koji vrati kraće / dulje → popuni / odreže
    assert len(ciscenje.po_blokovima(np.ones(10, np.float32), lambda d: d[:5])) == 10
    assert len(ciscenje.po_blokovima(np.ones(10, np.float32), lambda d: np.ones(20))) == 10


def test_ensure_model_skine_jednom_i_zapise_licencu(tmp_path):
    skinuto = []

    def skini(url, dest):
        skinuto.append(url)
        dest.write_bytes(b"model")

    poruke = []
    p = ciscenje.ensure_model("gtcrn", d=tmp_path, skini=skini, ispis=lambda *a, **k: poruke.append(a[0]))
    assert p == tmp_path / "ciscenje" / "gtcrn_simple.onnx" and p.read_bytes() == b"model"
    assert skinuto == [ciscenje.IZDANJE + "gtcrn_simple.onnx"]
    assert "MIT" in (tmp_path / "ciscenje" / "gtcrn_simple-LICENCA.txt").read_text(encoding="utf-8")
    assert any("kontrolnu sumu" in m for m in poruke)            # lažni model: upozorenje, ne prekid
    ciscenje.ensure_model("gtcrn", d=tmp_path, skini=skini, ispis=lambda *a, **k: None)
    assert len(skinuto) == 1


def test_zadano_spektar_isto(cist, monkeypatch):
    """Bez prekidača: put u buci čisti spektralnim oduzimanjem, način i otisak nastavka kao prije."""
    import govornici as G
    x = _ulaz()
    assert np.array_equal(transcribe.ocisti_u_buci(x), G.ocisti_spektar(x).astype(np.float32))
    assert transcribe.model_ciscenja() == (None, None)
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet") == {"vad_zvuk": None, "vad_prag": None,
                                                                     "ulaz": "ciscenje"}
    assert transcribe.nacin_u_buci(dict(BUKA)) == {"vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}


def test_model_u_nacinu_i_otisku(cist, monkeypatch):
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "dpdfnet2")
    monkeypatch.setenv("SHOFE_CISCENJE_PRIGUSENJE", "12")
    n = transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")
    assert n["model"] == "dpdfnet2" and n["prigusenje_db"] == 12.0
    assert transcribe.mjerni_prekidaci() == {}                   # put u buci ostaje uključen (to se mjeri)
    a = transcribe.promjena_pripreme({**BUKA, "u_buci": n})
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "gtcrn")
    b = transcribe.promjena_pripreme({**BUKA, "u_buci": transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")})
    assert a != b and "prigusenje_db" not in b["u_buci"]         # GTCRN nema granicu prigušenja
    assert transcribe.nacin_u_buci({"filtar_hz": None, "pojacano_db": 0.0}, motor="parakeet") is None


def test_ucitaj_za_prepoznavanje_s_modelom(cist, monkeypatch):
    """Parakeet i (uz SHOFE_BUKA_WHISPER_ULAZ) whisper prepoznaju zvuk očišćen modelom; VAD whispera isti, bez
    ponovnog čišćenja; uz udio izvornog miješa se s izlazom modela."""
    ulaz = _ulaz()
    pozivi = []

    def lazni(x, ime, prig=None, sr=SR):
        pozivi.append((ime, prig))
        return (x * 0.25).astype(np.float32)

    monkeypatch.setattr(ciscenje, "ocisti", lazni)
    monkeypatch.setattr(transcribe, "load_audio", lambda src, *a, **k: ulaz.copy())
    monkeypatch.setattr(transcribe, "pripremi_zvuk", lambda src, audio: (audio, dict(BUKA)))
    monkeypatch.setattr(transcribe, "_zamijeni_vad", lambda *a, **k: True)
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "dpdfnet2")

    class A:
        bez_pripreme = False
        motor = "parakeet"

    audio, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert np.allclose(audio, ulaz * 0.25) and podaci["u_buci"]["model"] == "dpdfnet2"
    assert pozivi == [("dpdfnet2", None)] and "ciscenje_s" in podaci
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0.5")
    monkeypatch.setenv("SHOFE_BUKA_WHISPER_ULAZ", "ciscenje")
    A.motor = "whisper"
    audio2, podaci2 = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert np.allclose(audio2, 0.5 * ulaz + 0.5 * ulaz * 0.25, atol=1e-6)
    z = transcribe._MJ_VAD["ocisceno"]
    assert z[0] is audio2 and np.allclose(z[1], ulaz * 0.25)     # VAD: potpuno očišćen modelom
    assert transcribe._ocisceno(audio2) is z[1] and len(pozivi) == 2


def test_ispis_imenuje_model(cist, monkeypatch):
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "dpdfnet2")
    monkeypatch.setenv("SHOFE_CISCENJE_PRIGUSENJE", "12")
    ispis = []
    transcribe.ukljuci_u_buci(dict(BUKA), ispis=lambda *a, **k: ispis.append(a[0]), motor="parakeet")
    assert "[model dpdfnet2, najviše 12 dB]" in ispis[-1]


def test_buka_varijante_m21_1b2():
    import make_buka_auta as mb
    v = dict(mb.varijante(mb.VARIJANTE_M21_1B2))
    assert list(v) == ["gtcrn", "dpdf2", "dpdf2oa05", "dpdf2p12"]
    assert all(e["SHOFE_BUKA_WHISPER_ULAZ"] == "ciscenje" for e in v.values())
    assert v["dpdf2oa05"]["SHOFE_CISCENJE_MIJES"] == "0.5" and v["dpdf2p12"]["SHOFE_CISCENJE_PRIGUSENJE"] == "12"
    assert all(ciscenje.MODELI.get(e["SHOFE_CISCENJE_MODEL"]) for e in v.values())
    assert {"SHOFE_CISCENJE_MODEL", "SHOFE_CISCENJE_PRIGUSENJE"} <= set(mb.MJERNI_KLJUCEVI)


def test_pravi_gtcrn_smanji_buku(tmp_path, monkeypatch):
    """Pravi model (0,5 MB) kroz sherpa-onnx: buka prije tona prigušena, ton ostaje, duljina ista.
    Bez interneta / starijeg sherpa-onnx preskače se."""
    so = pytest.importorskip("sherpa_onnx")
    if not hasattr(so, "OfflineSpeechDenoiser"):
        pytest.skip("sherpa-onnx bez OfflineSpeechDenoiser")
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path))
    try:
        ciscenje.ensure_model("gtcrn", ispis=lambda *a, **k: None)
    except BaseException as e:      # govornici._download / die → bez mreže
        pytest.skip(f"model se ne može skinuti: {e}")
    monkeypatch.setattr(ciscenje, "_DENOISER", {})
    x = _ulaz(sekundi=4)
    y = ciscenje.ocisti(x, "gtcrn")
    assert y.dtype == np.float32 and len(y) == len(x)
    pola = len(x) // 2
    assert np.abs(y[:pola - SR // 4]).mean() < 0.5 * np.abs(x[:pola - SR // 4]).mean()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
