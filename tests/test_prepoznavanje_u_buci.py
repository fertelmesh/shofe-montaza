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
    for k in transcribe.MJERNI_PREKIDACI + ("SHOFE_PREPOZNAVANJE_BUKA",):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(transcribe._U_BUCI, "vad_prag", None)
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
    assert n == {"vad_zvuk": "ciscenje", "vad_prag": transcribe.BUKA_VAD_PRAG}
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
    monkeypatch.setattr(transcribe, "ukljuci_u_buci", lambda p: pozvano.append(p))

    class A:
        bez_pripreme = False

    _, podaci = transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert pozvano and pozvano[0]["filtar_hz"] == transcribe.FILTAR_HZ
    # uz mjerni VAD ne (prekidač ima prednost)
    pozvano.clear()
    monkeypatch.setattr(transcribe, "ukljuci_mjerni_vad", lambda: "ciscenje")
    transcribe.ucitaj_za_prepoznavanje(A(), "x.wav")
    assert not pozvano


def test_skill_i_readme():
    s = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    r = (ROOT / "shofe-montaza" / "README.md").read_text(encoding="utf-8")
    assert "SHOFE_PREPOZNAVANJE_BUKA" in s and "SHOFE_PREPOZNAVANJE_BUKA" in r


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
