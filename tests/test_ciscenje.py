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
    monkeypatch.setitem(transcribe._U_BUCI, "nacin", None)
    monkeypatch.setattr(transcribe, "_MODEL_DOSTUPAN", {})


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
    """Bez prekidača i bez trajanja (ili dulja snimka): spektralno oduzimanje, način i otisak kao 0.99.62."""
    import govornici as G
    x = _ulaz()
    assert np.array_equal(transcribe.ocisti_u_buci(x), G.ocisti_spektar(x).astype(np.float32))
    assert transcribe.model_ciscenja() == (None, None, True)
    assert transcribe.model_ciscenja(trajanje=transcribe.BUKA_MODEL_DO_S + 1) == (None, None, True)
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


def _dostupan(monkeypatch, da=True):
    pozivi = []

    def ensure(ime, ispis=print, **k):
        pozivi.append(ime)
        if not da:
            raise SystemExit("nema mreže")
        return Path("x.onnx")

    monkeypatch.setattr(ciscenje, "ensure_model", ensure)
    monkeypatch.setattr(ciscenje, "provjeri", lambda ime, prigusenje=None: None)
    return pozivi


def test_zadano_stari_sherpa_onnx_kao_prije(cist, monkeypatch):
    """sherpa-onnx bez OfflineSpeechDenoiser (ili model koji ne učita) → poruka i put u buci kao 0.99.62."""
    monkeypatch.setattr(ciscenje, "ensure_model", lambda ime, ispis=print, **k: Path("x.onnx"))
    monkeypatch.setitem(sys.modules, "sherpa_onnx", type(sys)("sherpa_onnx"))       # prazan modul
    monkeypatch.setattr(ciscenje, "_DENOISER", {})
    poruke = []
    assert transcribe.model_dostupan("dpdfnet2", ispis=lambda *a, **k: poruke.append(a[0])) is False
    assert "nije dostupan" in poruke[0]
    assert "model" not in transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=60)


def test_zadano_kratka_snimka_dpdfnet2_pola_izvornog(cist, monkeypatch):
    """M21.1b3: snimka do 15 min uz tutnjavu → DPDFNet2, oba motora 50 % izvornog; dulja / nepoznata kao prije."""
    pozivi = _dostupan(monkeypatch)
    assert transcribe.BUKA_MODEL == "dpdfnet2" and transcribe.BUKA_MODEL_MIJES == 0.5
    assert transcribe.model_ciscenja(trajanje=120) == ("dpdfnet2", None, True)
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet", trajanje=120) == {
        "vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje", "mijes": 0.5, "model": "dpdfnet2"}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=120) == {
        "vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": "ciscenje", "mijes": 0.5, "model": "dpdfnet2"}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="hibrid", trajanje=900)["model"] == "dpdfnet2"
    stari = {"vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=901) == stari     # epizoda: karta ≤ 20 min
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper") == stari
    assert transcribe.nacin_u_buci({"filtar_hz": None, "pojacano_db": 0.0}, motor="whisper", trajanje=60) is None
    assert pozivi == ["dpdfnet2"]                                 # dostupnost se provjeri jednom po procesu
    # otisak nastavka: kratka snimka u buci ima novi način → stari spremljeni dijelovi ne vrijede
    a = transcribe.promjena_pripreme({**BUKA, "u_buci": transcribe.nacin_u_buci(dict(BUKA), trajanje=60)})
    assert a != transcribe.promjena_pripreme({**BUKA, "u_buci": stari})


def test_zadano_prekidaci_imaju_prednost(cist, monkeypatch):
    _dostupan(monkeypatch)
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "spektar")       # staro ponašanje i za kratku snimku
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=60) == {
        "vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet", trajanje=60) == {
        "vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje"}
    monkeypatch.delenv("SHOFE_CISCENJE_MODEL")
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0")
    assert "mijes" not in transcribe.nacin_u_buci(dict(BUKA), motor="parakeet", trajanje=60)
    monkeypatch.delenv("SHOFE_CISCENJE_MIJES")
    monkeypatch.setenv("SHOFE_BUKA_WHISPER_ULAZ", "izvorni")
    n = transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=60)
    assert n["ulaz"] is None and "mijes" not in n and n["model"] == "dpdfnet2"   # VAD i dalje na modelu
    monkeypatch.delenv("SHOFE_BUKA_WHISPER_ULAZ")
    # izričit model prekidačem (mjerenje M21.1b2): udio i ulaz whispera ostaju kako ih prekidači kažu
    monkeypatch.setenv("SHOFE_CISCENJE_MODEL", "dpdfnet2")
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=60) == {
        "vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None, "model": "dpdfnet2"}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=3600)["model"] == "dpdfnet2"


def test_zadano_bez_modela_kao_prije(cist, monkeypatch):
    """Model se ne može skinuti (bez mreže): jedna poruka, put u buci kao 0.99.62."""
    pozivi = _dostupan(monkeypatch, da=False)
    poruke = []
    assert transcribe.model_dostupan("dpdfnet2", ispis=lambda *a, **k: poruke.append(a[0])) is False
    assert "nije dostupan" in poruke[0] and "oduzimanje stalne buke" in poruke[0]
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=60) == {
        "vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet", trajanje=60) == {
        "vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje"}
    assert pozivi == ["dpdfnet2"]


def test_ucitaj_kratka_snimka_zadano(cist, monkeypatch):
    """Whisper na kratkoj snimci u buci: prepoznaje pola izvornog + pola DPDFNet2; VAD (i popravak rupa na
    drugom zvuku) sluša potpuno očišćen istim modelom, ne spektralnim oduzimanjem."""
    _dostupan(monkeypatch)
    ulaz = _ulaz()
    pozivi = []

    def lazni(x, ime, prig=None, sr=SR):
        pozivi.append(ime)
        return (x * 0.25).astype(np.float32)

    monkeypatch.setattr(ciscenje, "ocisti", lazni)
    monkeypatch.setattr(transcribe, "load_audio", lambda src, *a, **k: ulaz.copy())
    monkeypatch.setattr(transcribe, "pripremi_zvuk", lambda src, audio: (audio, dict(BUKA)))
    monkeypatch.setattr(transcribe, "_zamijeni_vad", lambda *a, **k: True)

    class A:
        bez_pripreme = False
        motor = "whisper"

    audio, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert np.allclose(audio, 0.5 * ulaz + 0.5 * ulaz * 0.25, atol=1e-6)
    assert podaci["u_buci"] == {"vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": "ciscenje", "mijes": 0.5,
                                "model": "dpdfnet2"}
    assert transcribe._ocisceno(audio) is transcribe._MJ_VAD["ocisceno"][1] and pozivi == ["dpdfnet2"]
    drugi = _ulaz(sjeme=9)
    assert np.allclose(transcribe._ocisceno(drugi), drugi * 0.25) and pozivi == ["dpdfnet2", "dpdfnet2"]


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


def test_buka_varijante_m21_1b3(cist, monkeypatch):
    """Ponovljeno mjerenje: varijanta `spektar` je točno stari put 0.99.62 (i za kratku snimku)."""
    import make_buka_auta as mb
    v = dict(mb.varijante(mb.VARIJANTE_M21_1B3))
    assert v == {"spektar": {"SHOFE_CISCENJE_MODEL": "spektar"}}
    _dostupan(monkeypatch)
    for k, val in v["spektar"].items():
        monkeypatch.setenv(k, val)
    assert transcribe.nacin_u_buci(dict(BUKA), motor="whisper", trajanje=600) == {
        "vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet", trajanje=600) == {
        "vad_zvuk": None, "vad_prag": None, "ulaz": "ciscenje"}
    # M21.1b1 varijante ostaju na spektralnom oduzimanju
    assert all(e["SHOFE_CISCENJE_MODEL"] == "spektar" for _, e in mb.varijante(mb.VARIJANTE_M21_1B))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def _stari_po_blokovima(x, fn, sr, blok_s, preklop_s):
    """Petlja iz 0.99.63 (prije M21.1b4) — usporedni blokovi moraju dati točno isto."""
    x = np.asarray(x, np.float32)
    n, p = int(blok_s * sr), int(preklop_s * sr)
    if len(x) <= n + p:
        return ciscenje._ista_duljina(fn(x), len(x))
    out = np.zeros(len(x), np.float32)
    pocetak, prije = 0, None
    while pocetak < len(x):
        a, b = pocetak, min(len(x), pocetak + n + p)
        y = ciscenje._ista_duljina(fn(x[a:b]), b - a)
        if prije is not None:
            k = min(p, len(y))
            w = np.linspace(0.0, 1.0, k, dtype=np.float32)
            y[:k] = prije[:k] * (1 - w) + y[:k] * w
        kraj = b if b == len(x) else b - p
        out[a:kraj] = y[:kraj - a]
        prije = y[kraj - a:] if b < len(x) else None
        pocetak = kraj
    return out


@pytest.mark.parametrize("duljina", [7_400, 7_500, 7_501, 20_000, 21_000, 70_123])
@pytest.mark.parametrize("niti", [1, 2, 4])
def test_po_blokovima_usporedno_isto_kao_prije(duljina, niti):
    """M21.1b4: blokovi se čiste usporedno — isti rezultat kao petlja 0.99.63, za svaku duljinu i broj niti."""
    rng = np.random.default_rng(duljina)
    x = rng.standard_normal(duljina).astype(np.float32)

    def fn(d):                     # ovisi o sadržaju i duljini bloka (kao model), ne o redoslijedu poziva
        return np.tanh(d * 0.5 + len(d) * 1e-5)[: max(1, len(d) - 3)]

    staro = _stari_po_blokovima(x, fn, 1000, 7.0, 0.5)
    novo = ciscenje.po_blokovima(x, fn, sr=1000, blok_s=7.0, preklop_s=0.5, niti=niti)
    assert novo.dtype == np.float32 and np.array_equal(novo, staro)


def test_niti_ciscenja(monkeypatch):
    monkeypatch.delenv("SHOFE_CISCENJE_NITI", raising=False)
    monkeypatch.setattr(ciscenje.os, "cpu_count", lambda: 8)
    assert ciscenje.niti_ciscenja() == 4
    monkeypatch.setattr(ciscenje.os, "cpu_count", lambda: 2)
    assert ciscenje.niti_ciscenja() == 2
    monkeypatch.setattr(ciscenje.os, "cpu_count", lambda: None)
    assert ciscenje.niti_ciscenja() == 1
    monkeypatch.setenv("SHOFE_CISCENJE_NITI", "1")
    assert ciscenje.niti_ciscenja() == 1
    monkeypatch.setenv("SHOFE_CISCENJE_NITI", "x")
    assert ciscenje.niti_ciscenja() == 1


def test_ocisti_usporedno_jedan_model_po_niti(monkeypatch):
    """ocisti s više niti: svaki blok očisti točno jedan model, nikad dvije niti isti model u isto vrijeme."""
    import threading
    import time

    class Lazni:
        def __init__(self):
            self.zauzet = threading.Lock()

        def run(self, dio, sr):
            assert self.zauzet.acquire(blocking=False), "isti model u dvije niti"
            try:
                time.sleep(0.01)
                return type("R", (), {"samples": dio * 0.5})()
            finally:
                self.zauzet.release()

    napravljeno = []
    monkeypatch.setattr(ciscenje, "_DENOISERI", {})
    monkeypatch.setattr(ciscenje, "_novi_denoiser",
                        lambda ime, prig=None, niti=None: napravljeno.append(niti) or Lazni())
    monkeypatch.setenv("SHOFE_CISCENJE_NITI", "3")
    x = np.ones(SR * 200, np.float32)
    y = ciscenje.ocisti(x, "dpdfnet2")
    assert napravljeno == [1, 1, 1] and len(y) == len(x) and np.allclose(y, 0.5)
    ciscenje.ocisti(x, "dpdfnet2")            # drugi put isti modeli
    assert napravljeno == [1, 1, 1]


def test_pravi_gtcrn_usporedno_isto(tmp_path, monkeypatch):
    """Pravi model: 2 niti daju točno isti zvuk kao jedna (blokovi su neovisni). Bez interneta se preskače."""
    so = pytest.importorskip("sherpa_onnx")
    if not hasattr(so, "OfflineSpeechDenoiser"):
        pytest.skip("sherpa-onnx bez OfflineSpeechDenoiser")
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path))
    try:
        ciscenje.ensure_model("gtcrn", ispis=lambda *a, **k: None)
    except BaseException as e:
        pytest.skip(f"model se ne može skinuti: {e}")
    monkeypatch.setattr(ciscenje, "_DENOISER", {})
    monkeypatch.setattr(ciscenje, "_DENOISERI", {})
    x = np.concatenate([_ulaz(sekundi=4, sjeme=s) for s in range(18)])     # 72 s = 3 bloka
    monkeypatch.setenv("SHOFE_CISCENJE_NITI", "1")
    jedan = ciscenje.ocisti(x, "gtcrn")
    monkeypatch.setenv("SHOFE_CISCENJE_NITI", "2")
    dva = ciscenje.ocisti(x, "gtcrn")
    assert len(dva) == len(x) and np.allclose(dva, jedan, atol=1e-5)
