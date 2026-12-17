"""M19.2b2b: uz jaku tutnjavu (auto u vožnji) VAD sluša očišćen zvuk uz niži prag; bez tutnjave ništa."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import transcribe  # noqa: E402

SR = transcribe.SAMPLE_RATE
BUKA = {"filtar_hz": transcribe.FILTAR_HZ, "pojacano_db": 0.0, "tutnjava_db": 28.0}


@pytest.fixture
def cist(monkeypatch):
    """Bez mjernih prekidača i bez SHOFE_PREPOZNAVANJE_BUKA; VAD i prag se nakon testa vrate."""
    for k in transcribe.MJERNI_PREKIDACI + ("SHOFE_PREPOZNAVANJE_BUKA", "SHOFE_CISCENJE_MIJES",
                                            "SHOFE_BUKA_WHISPER_ULAZ", "SHOFE_CISCENJE_MODEL",
                                            "SHOFE_CISCENJE_PRIGUSENJE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(transcribe._U_BUCI, "vad_prag", None)
    monkeypatch.setitem(transcribe._U_BUCI, "nacin", None)
    # put u buci sa spektralnim oduzimanjem (M19.2b2b–M21.1b1); zadani DPDFNet2 za kratke snimke: test_ciscenje.py
    monkeypatch.setattr(transcribe, "BUKA_MODEL", None)
    monkeypatch.setitem(transcribe._MJ_VAD, "izvorni", None)
    monkeypatch.setitem(transcribe._MJ_VAD, "ocisceno", None)
    try:
        import faster_whisper.transcribe as fwt
        import faster_whisper.vad as fwv
        monkeypatch.setattr(fwv, "get_speech_timestamps", fwv.get_speech_timestamps)
        monkeypatch.setattr(fwt, "get_speech_timestamps", fwt.get_speech_timestamps)
    except ImportError:
        pass


def test_nacin_samo_uz_tutnjavu(cist, monkeypatch):
    assert transcribe.nacin_u_buci(None) is None
    assert transcribe.nacin_u_buci({"filtar_hz": None, "pojacano_db": 12.0}) is None     # tiho, ali bez buke
    n = transcribe.nacin_u_buci(dict(BUKA))
    assert n == {"vad_zvuk": "ciscenje", "vad_prag": transcribe.BUKA_VAD_PRAG, "ulaz": None}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="hibrid")["ulaz"] is None     # hibrid kao whisper
    assert transcribe.BUKA_VAD_PRAG is None                        # FLEURS: zadani prag Silera bolji od 0,3
    monkeypatch.setenv("SHOFE_PREPOZNAVANJE_BUKA", "0")
    assert transcribe.nacin_u_buci(dict(BUKA)) is None
    monkeypatch.delenv("SHOFE_PREPOZNAVANJE_BUKA")
    monkeypatch.setenv("SHOFE_PRIPREMA_CISCENJE", "spektar")      # mjerenje: samo ono što prekidači kažu
    assert transcribe.nacin_u_buci(dict(BUKA)) is None


def test_prag_vad_uz_tutnjavu_i_prednost_prekidaca(cist, monkeypatch):
    assert transcribe.vad_prag_opcije() == {}
    monkeypatch.setitem(transcribe._U_BUCI, "vad_prag", 0.3)
    assert transcribe.vad_prag_opcije() == {"threshold": 0.3}
    monkeypatch.setenv("SHOFE_VAD_PRAG", "0.4")
    assert transcribe.vad_prag_opcije() == {"threshold": 0.4}


def test_promjena_pripreme_u_otisku():
    assert transcribe.promjena_pripreme(None) == {}
    assert transcribe.promjena_pripreme({"filtar_hz": 200, "pojacano_db": 0.0}) == {"priprema": [200, 0.0]}
    p = transcribe.promjena_pripreme({"filtar_hz": 200, "pojacano_db": 0.0, "u_buci": {"vad_zvuk": "ciscenje",
                                                                                     "vad_prag": 0.3}})
    assert p["u_buci"]["vad_prag"] == 0.3


def test_ukljuci_u_buci_s_pragom(cist, monkeypatch):
    """Prag je u konstanti (mjereno 0,3 → nije zadano); s pragom se prepiše i u opcije VAD-a i u ispis."""
    pytest.importorskip("faster_whisper.vad")
    monkeypatch.setattr(transcribe, "BUKA_VAD_PRAG", 0.3)
    ispis = []
    podaci = dict(BUKA)
    assert transcribe.ukljuci_u_buci(podaci, ispis=lambda *a, **k: ispis.append(a[0]))["vad_prag"] == 0.3
    assert transcribe.vad_prag_opcije() == {"threshold": 0.3} and "prag govora 0,3" in ispis[0]
    transcribe.ukljuci_u_buci(None, ispis=lambda *a, **k: None)
    assert transcribe.vad_prag_opcije() == {}


def test_ukljuci_u_buci_zamijeni_i_vrati_vad(cist, monkeypatch):
    fwv = pytest.importorskip("faster_whisper.vad")
    import faster_whisper.transcribe as fwt
    vidio = []

    def lazni_silero(audio, vad_options=None, sampling_rate=SR, **kw):
        vidio.append((audio, vad_options))
        return [{"start": 0, "end": SR}]

    monkeypatch.setattr(fwv, "get_speech_timestamps", lazni_silero)
    monkeypatch.setattr(fwt, "get_speech_timestamps", lazni_silero)
    ispis = []
    podaci = dict(BUKA)
    assert transcribe.ukljuci_u_buci(podaci, ispis=lambda *a, **k: ispis.append(a[0])) is not None
    assert podaci["u_buci"]["vad_zvuk"] == "ciscenje" and "oduzetom stalnom bukom" in ispis[0]
    rng = np.random.default_rng(3)
    audio = (rng.standard_normal(4 * SR) * 0.05).astype(np.float32)
    # govor_vad (popravak rupa, Parakeet) i whisperov VAD vide očišćen zvuk i niži prag
    assert transcribe.govor_vad(audio, rub_ms=0) == [(0.0, 1.0)]
    a1, o1 = vidio[-1]
    assert a1 is not audio and len(a1) == len(audio) and float(np.abs(a1).mean()) < float(np.abs(audio).mean())
    assert o1.threshold == 0.5                                    # zadani prag Silera
    fwt.get_speech_timestamps(audio, {"min_silence_duration_ms": 300, **transcribe.vad_prag_opcije()})
    assert vidio[-1][0] is a1                                     # isti zvuk se čisti jednom
    # sljedeća snimka u istom procesu bez tutnjave: izvorni VAD i zadani prag
    podaci2 = {"filtar_hz": None, "pojacano_db": 0.0}
    assert transcribe.ukljuci_u_buci(podaci2, ispis=lambda *a, **k: None) is None
    assert fwv.get_speech_timestamps is lazni_silero and fwt.get_speech_timestamps is lazni_silero
    assert transcribe.vad_prag_opcije() == {} and "u_buci" not in podaci2
    transcribe.govor_vad(audio, rub_ms=0)
    assert vidio[-1][0] is audio


def test_ucitaj_za_prepoznavanje_poziva_u_buci(cist, monkeypatch):
    pozvano = []
    monkeypatch.setattr(transcribe, "load_audio", lambda src, *a, **k: np.zeros(SR, np.float32))
    monkeypatch.setattr(transcribe, "pripremi_zvuk", lambda src, audio: (audio, dict(BUKA)))
    monkeypatch.setattr(transcribe, "ukljuci_u_buci", lambda p, motor=None, trajanje=None: pozvano.append(p))

    class A:
        bez_pripreme = False

    _, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert pozvano and pozvano[0]["filtar_hz"] == transcribe.FILTAR_HZ
    # uz mjerni VAD ne (prekidač ima prednost)
    pozvano.clear()
    monkeypatch.setattr(transcribe, "ukljuci_mjerni_vad", lambda: "ciscenje")
    transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert not pozvano


def test_parakeet_nacin(cist, monkeypatch):
    """M19.2b2b2: Parakeet uz tutnjavu prepoznaje očišćen zvuk (VAD ne čisti još jednom); bez tutnjave ništa."""
    n = transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")
    assert n == {"vad_zvuk": None, "vad_prag": transcribe.BUKA_VAD_PRAG, "ulaz": "ciscenje"}
    assert transcribe.nacin_u_buci({"filtar_hz": None, "pojacano_db": 0.0}, motor="parakeet") is None
    monkeypatch.setenv("SHOFE_PREPOZNAVANJE_BUKA", "0")
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet") is None
    monkeypatch.delenv("SHOFE_PREPOZNAVANJE_BUKA")
    monkeypatch.setattr(transcribe, "BUKA_PARAKEET_ULAZ", None)         # isključeno → kao whisper
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")["vad_zvuk"] == "ciscenje"
    # otisak nastavka: drugi ulaz → drugi spremljeni dijelovi
    a = transcribe.promjena_pripreme({**BUKA, "u_buci": transcribe.nacin_u_buci(dict(BUKA), motor="whisper")})
    monkeypatch.setattr(transcribe, "BUKA_PARAKEET_ULAZ", "ciscenje")
    b = transcribe.promjena_pripreme({**BUKA, "u_buci": transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")})
    assert a != b


def test_parakeet_ukljuci_vrati_izvorni_vad(cist, monkeypatch):
    fwv = pytest.importorskip("faster_whisper.vad")
    import faster_whisper.transcribe as fwt
    vidio = []

    def lazni_silero(audio, vad_options=None, sampling_rate=SR, **kw):
        vidio.append(audio)
        return [{"start": 0, "end": SR}]

    monkeypatch.setattr(fwv, "get_speech_timestamps", lazni_silero)
    monkeypatch.setattr(fwt, "get_speech_timestamps", lazni_silero)
    # prethodna snimka u istom procesu (whisper) zamijenila je VAD
    assert transcribe.ukljuci_u_buci(dict(BUKA), ispis=lambda *a, **k: None) is not None
    assert fwv.get_speech_timestamps is not lazni_silero
    ispis = []
    podaci = dict(BUKA)
    n = transcribe.ukljuci_u_buci(podaci, ispis=lambda *a, **k: ispis.append(a[0]), motor="parakeet")
    assert n["ulaz"] == "ciscenje" and podaci["u_buci"] is n and "Parakeet prepoznaje" in ispis[0]
    assert fwv.get_speech_timestamps is lazni_silero and fwt.get_speech_timestamps is lazni_silero
    audio = (np.random.default_rng(1).standard_normal(2 * SR) * 0.05).astype(np.float32)
    transcribe.govor_vad(audio, rub_ms=0)
    assert vidio[-1] is audio                                     # VAD vidi točno zvuk koji prepoznaje Parakeet


def test_ucitaj_za_prepoznavanje_parakeet_cisti_zvuk(cist, monkeypatch):
    rng = np.random.default_rng(5)
    t = np.arange(3 * SR) / SR
    buka = (rng.standard_normal(3 * SR) * 0.05).astype(np.float32)
    ton = (0.3 * np.sin(2 * np.pi * 440 * t) * (t > 1.5)).astype(np.float32)
    ulaz = buka + ton
    monkeypatch.setattr(transcribe, "load_audio", lambda src, *a, **k: ulaz.copy())
    monkeypatch.setattr(transcribe, "pripremi_zvuk", lambda src, audio: (audio, dict(BUKA)))
    monkeypatch.setattr(transcribe, "_zamijeni_vad", lambda *a, **k: True)

    class A:
        bez_pripreme = False
        motor = "parakeet"

    audio, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert podaci["u_buci"]["ulaz"] == "ciscenje" and len(audio) == len(ulaz)
    assert float(np.abs(audio[: SR]).mean()) < 0.5 * float(np.abs(ulaz[: SR]).mean())   # buka prije tona manja
    A.motor = "whisper"
    audio2, podaci2 = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert podaci2["u_buci"]["ulaz"] is None and np.array_equal(audio2, ulaz)      # whisper: neočišćen zvuk
    # M20.1a: vrijeme dekodiranja i čišćenja zapisano za faze transkripcije u lancu (otisak nastavka isti)
    assert podaci["ucitavanje_s"] >= 0 and podaci["ciscenje_s"] >= 0 and "ciscenje_s" not in podaci2
    assert "ucitavanje_s" not in str(transcribe.promjena_pripreme(podaci))


# --- M21.1b: miješanje izvornog i očišćenog zvuka (observation adding), mjerni prekidači ------------------------
def _ulaz_s_tonom():
    rng = np.random.default_rng(5)
    t = np.arange(3 * SR) / SR
    buka = (rng.standard_normal(3 * SR) * 0.05).astype(np.float32)
    ton = (0.3 * np.sin(2 * np.pi * 440 * t) * (t > 1.5)).astype(np.float32)
    return buka + ton


def test_mijesanje_zadano_isto_i_prekidaci(cist, monkeypatch):
    """Bez prekidača način je točno kao prije (otisak nastavka isti); SHOFE_CISCENJE_MIJES doda udio samo gdje
    motor prepoznaje očišćen zvuk, SHOFE_BUKA_WHISPER_ULAZ=ciscenje i whisperu (VAD i dalje na očišćenom)."""
    assert transcribe.BUKA_MIJES == 0.0 and transcribe.udio_mijesanja() == 0.0
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet") == {"vad_zvuk": None, "vad_prag": None,
                                                                     "ulaz": "ciscenje"}
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0,5")
    assert transcribe.udio_mijesanja() == 0.5
    assert transcribe.nacin_u_buci(dict(BUKA), motor="parakeet")["mijes"] == 0.5
    assert "mijes" not in transcribe.nacin_u_buci(dict(BUKA), motor="whisper")      # whisper neočišćen: nema čega
    monkeypatch.setenv("SHOFE_BUKA_WHISPER_ULAZ", "ciscenje")
    n = transcribe.nacin_u_buci(dict(BUKA), motor="whisper")
    assert n == {"vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": "ciscenje", "mijes": 0.5}
    assert transcribe.nacin_u_buci(dict(BUKA), motor="hibrid")["ulaz"] == "ciscenje"
    # put u buci ostaje uključen (to se mjeri), ali ne bez tutnjave
    assert transcribe.mjerni_prekidaci() == {}
    assert transcribe.nacin_u_buci({"filtar_hz": None, "pojacano_db": 0.0}, motor="whisper") is None
    # otisak nastavka: drugi udio → drugi spremljeni dijelovi
    a = transcribe.promjena_pripreme({**BUKA, "u_buci": n})
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0.3")
    assert a != transcribe.promjena_pripreme({**BUKA, "u_buci": transcribe.nacin_u_buci(dict(BUKA))})
    for los, u in (("abc", 0.0), ("1.7", 1.0), ("-2", 0.0)):
        monkeypatch.setenv("SHOFE_CISCENJE_MIJES", los)
        assert transcribe.udio_mijesanja() == u


def test_pomijesaj_s_izvornim_je_pojacanje_po_binu():
    """udio·x + (1 − udio)·čisto = pojačanje po binu udio + (1 − udio)·G (linearan STFT): krajevi i sredina."""
    import govornici as G
    x = _ulaz_s_tonom()
    c = G.ocisti_spektar(x)
    assert np.array_equal(G.pomijesaj_s_izvornim(x, c, 0.0), c)
    assert np.allclose(G.pomijesaj_s_izvornim(x, c, 1.0), x)
    m = G.pomijesaj_s_izvornim(x, c, 0.5)
    assert m.dtype == np.float32 and len(m) == len(x)
    b = lambda z: float(np.abs(z[: SR]).mean())       # noqa: E731  (samo buka prije tona)
    assert b(c) < b(m) < b(x)
    assert np.allclose(G.pomijesaj_s_izvornim(x, c, 7), x)       # izvan 0–1 se ograniči


def test_ucitaj_za_prepoznavanje_mijesa(cist, monkeypatch):
    import govornici as G
    ulaz = _ulaz_s_tonom()
    cisto = G.ocisti_spektar(ulaz)
    monkeypatch.setattr(transcribe, "load_audio", lambda src, *a, **k: ulaz.copy())
    monkeypatch.setattr(transcribe, "pripremi_zvuk", lambda src, audio: (audio, dict(BUKA)))
    monkeypatch.setattr(transcribe, "_zamijeni_vad", lambda *a, **k: True)
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0.5")

    class A:
        bez_pripreme = False
        motor = "parakeet"

    audio, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert podaci["u_buci"]["mijes"] == 0.5 and np.allclose(audio, 0.5 * ulaz + 0.5 * cisto, atol=1e-6)
    assert transcribe._MJ_VAD["ocisceno"] is None             # Parakeet: VAD sluša isti zvuk koji prepoznaje
    A.motor = "whisper"
    audio2, podaci2 = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert np.array_equal(audio2, ulaz)                       # bez SHOFE_BUKA_WHISPER_ULAZ whisper kao prije
    monkeypatch.setenv("SHOFE_BUKA_WHISPER_ULAZ", "ciscenje")
    audio3, podaci3 = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert podaci3["u_buci"]["ulaz"] == "ciscenje" and np.allclose(audio3, audio, atol=1e-6)
    z = transcribe._MJ_VAD["ocisceno"]                        # VAD whispera: potpuno očišćen, bez ponovnog čišćenja
    assert z[0] is audio3 and np.allclose(z[1], cisto, atol=1e-6)
    assert transcribe._ocisceno(audio3) is z[1]


def test_ukljuci_u_buci_whisper_mijesano_ispis(cist, monkeypatch):
    pytest.importorskip("faster_whisper.vad")
    monkeypatch.setenv("SHOFE_CISCENJE_MIJES", "0.3")
    monkeypatch.setenv("SHOFE_BUKA_WHISPER_ULAZ", "ciscenje")
    ispis = []
    n = transcribe.ukljuci_u_buci(dict(BUKA), ispis=lambda *a, **k: ispis.append(a[0]), motor="whisper")
    assert n["vad_zvuk"] == "ciscenje" and "pomiješan s 30 % izvornog" in ispis[0]
    assert "govor se traži u zvuku s oduzetom" in ispis[0]
    n = transcribe.ukljuci_u_buci(dict(BUKA), ispis=lambda *a, **k: ispis.append(a[0]), motor="parakeet")
    assert "Parakeet prepoznaje zvuk s oduzetom stalnom bukom (pomiješan s 30 % izvornog)" in ispis[-1]


def test_buka_varijante_m21_1b():
    sys.path.insert(0, str(ROOT / "tests"))
    import make_buka_auta as mb
    v = dict(mb.varijante(mb.VARIJANTE_M21_1B))
    assert list(v) == ["oa03", "oa05", "oa07"]
    assert v["oa05"] == {"SHOFE_CISCENJE_MODEL": "spektar", "SHOFE_CISCENJE_MIJES": "0.5",
                         "SHOFE_BUKA_WHISPER_ULAZ": "ciscenje"}
    assert {"SHOFE_CISCENJE_MIJES", "SHOFE_BUKA_WHISPER_ULAZ"} <= set(mb.MJERNI_KLJUCEVI)


def test_skill_i_readme():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    r = (ROOT / "shofe-montaza" / "README.md").read_text(encoding="utf-8")
    assert "SHOFE_PREPOZNAVANJE_BUKA" in s and "SHOFE_PREPOZNAVANJE_BUKA" in r
    assert "Parakeet prepoznaje zvuk s oduzetom stalnom bukom" in s and "Parakeet sluša očišćen zvuk" in r


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
