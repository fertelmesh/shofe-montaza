"""M22.3b: glazba s radija i motor u leru u dugim stankama reela iz auta (make_buka_auta.py --u-stankama,
pokusaji.yml ulaz `u_stankama`) i ocjena izmišljenih riječi u njima (mjerenje_pokusaja)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
import make_buka_auta as mb  # noqa: E402
import make_pokusaji as mp  # noqa: E402
import mjerenje_pokusaja as mj  # noqa: E402
from test_pokusaji import lazni_fleurs, lazni_transcribe  # noqa: E402,F401

SR = 16000
TIHO = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def reel(lazni_fleurs, tmp_path_factory):  # noqa: F811
    """Reel s dugim stankama (vjerojatnost 0,9 → više stanki u kratkom reelu)."""
    d = tmp_path_factory.mktemp("reel")
    ref = mp.napravi(d, reelova=1, minuta=1.2, izvor=lazni_fleurs, sjeme=5, duge=0.9)[0]
    assert len(ref["duge_stanke"]) >= 2
    return d / "reel1", ref


def _spektar(y):
    X = np.abs(np.fft.rfft(np.asarray(y, np.float64))) ** 2
    return np.fft.rfftfreq(len(y), 1 / SR), X


# --- zvukovi --------------------------------------------------------------------------------------------
def test_glazba_ista_za_isto_sjeme_druga_za_drugo():
    a, b, c = mb.glazba_radio(6, 3), mb.glazba_radio(6, 3), mb.glazba_radio(6, 4)
    assert len(a) == 6 * SR and np.array_equal(a, b) and not np.array_equal(a, c)
    assert mb._rms(a) == pytest.approx(1, abs=1e-3)
    assert np.isfinite(a).all()


def test_glazba_ima_pjevaca_u_govornom_pojasu():
    """Pjevač nosi energiju 300–3400 Hz (formanti), pratnja bez glasa većinom ispod 300 Hz (bas, bubanj)."""
    def udio(y):
        f, X = _spektar(y)
        return X[(f >= 300) & (f <= 3400)].sum() / X.sum()
    s, bez = mb.glazba_radio(10, 7), mb.glazba_radio(10, 7, glas=False)
    assert udio(s) > udio(bez) + 0.1


def test_pjevani_slog_samoglasnik_ima_formante():
    rng = np.random.default_rng(1)
    for v, (F1, F2, _) in mb.SAMOGLASNICI.items():
        y = mb.pjevanje(220.0, v, SR // 2, rng)
        f, X = _spektar(y)
        # harmonik najbliži F1 jači je od harmonika između formanata (na pola puta F1–F2, ako je daleko)
        k1 = np.argmin(np.abs(f - round(F1 / 220) * 220))
        sred = (F1 + F2) / 2
        if F2 - F1 > 800:
            ks = np.argmin(np.abs(f - round(sred / 220) * 220))
            assert X[k1] > 3 * X[ks], v
        assert mb._rms(y) == pytest.approx(1, abs=1e-3)


@pytest.mark.parametrize("sug", sorted(mb.SUGLASNICI))
def test_suglasnici(sug):
    y = mb.pjevanje(196.0, "a", int(0.3 * SR), np.random.default_rng(2), sug, prije_f0=220.0)
    assert len(y) == int(0.3 * SR) and np.isfinite(y).all()
    if mb.SUGLASNICI[sug][0] == "zatvor":          # zatvor: tišina na početku
        assert np.abs(y[:int(0.03 * SR)]).max() < 0.01


def test_motor_u_leru_26_do_32_hz():
    for sjeme in (1, 2, 3):
        y = mb.motor_u_leru(8, sjeme)
        f, X = _spektar(y)
        X[f < 15] = 0
        vrh = f[np.argmax(X)]
        assert 26 <= vrh <= 32, vrh
        assert X[f < 1100].sum() / X.sum() > 0.97
        assert mb._rms(y) == pytest.approx(1, abs=1e-3)


def test_silero_vad_pjevac_jest_pratnja_i_motor_nisu():
    """Zašto glazba s pjevačem: Silero VAD (glavna transkripcija ide kroz njega) dio pjesme pusti kao govor,
    pratnju bez glasa i motor ne — u tim dijelovima whisper može „čuti” riječi."""
    vad = pytest.importorskip("faster_whisper.vad")
    def govor_s(y):
        ts = vad.get_speech_timestamps((0.1 * y).astype(np.float32), vad.VadOptions())
        return sum(x["end"] - x["start"] for x in ts) / SR
    s = sum(govor_s(mb.glazba_radio(12, k)) for k in range(1, 5))
    assert s > 2.0
    assert sum(govor_s(mb.glazba_radio(12, k, glas=False)) for k in range(1, 3)) < 0.5
    assert govor_s(mb.motor_u_leru(12, 1)) < 0.5


# --- u stanke --------------------------------------------------------------------------------------------
def test_citaj_u_stankama():
    assert mb.citaj_u_stankama("") == (None, mb.STANKE_GLAZBA_DB)
    assert mb.citaj_u_stankama(" Glazba ") == ("glazba", mb.STANKE_GLAZBA_DB)
    assert mb.citaj_u_stankama("oboje:-6") == ("oboje", -6.0)
    assert mb.citaj_u_stankama("glazba:0") == ("glazba", 0.0)
    assert mb.citaj_u_stankama("motor:-1,5") == ("motor", -1.5)
    with pytest.raises(SystemExit):
        mb.citaj_u_stankama("radio")


def test_zvuk_samo_u_stankama_s_pretapanjem():
    n = 40 * SR
    stanke = [{"s": 5.0, "e": 12.0, "misao": 2}, {"s": 20.0, "e": 20.8, "misao": 3}, {"s": 30.0, "e": 39.0, "misao": 4}]
    akt = np.random.default_rng(0).normal(0, 0.1, 5 * SR).astype(np.float32)
    y, popis = mb.zvuk_u_stankama(n, stanke, "oboje", akt, 10.0, -3.0, sjeme=11)
    assert [p["misao"] for p in popis] == [2, 4]                  # prekratka stanka (< 1 s zvuka) preskočena
    izvan = np.ones(n, bool)
    for st in popis:
        izvan[int(st["s"] * SR):int(st["e"] * SR)] = False
    assert not np.any(y[izvan])
    assert popis[0]["s"] == pytest.approx(5.0 + mb.STANKE_RUB_S, abs=1e-3)
    a = int(popis[0]["s"] * SR)
    assert abs(y[a]) < 1e-3 and np.abs(y[a + int(0.5 * SR):a + SR]).max() > 0.01   # pretapanje, pa puna razina
    with pytest.raises(ValueError):
        mb.zvuk_u_stankama(n, stanke, "radio", akt)


def test_razine_glazbe_i_motora():
    n = 30 * SR
    stanke = [{"s": 2.0, "e": 14.0, "misao": 2}]
    akt = (0.2 * np.sin(2 * np.pi * 1000 * np.arange(4 * SR) / SR)).astype(np.float32)
    g = mb._rms(akt)
    y, _ = mb.zvuk_u_stankama(n, stanke, "glazba", akt, 10.0, -6.0)
    sred = y[int(3 * SR):int(13 * SR)]
    assert 20 * np.log10(mb._rms(sred) / g) == pytest.approx(-6, abs=1.0)
    y, _ = mb.zvuk_u_stankama(n, stanke, "motor", akt, 10.0)
    assert mb.snr_pojas(akt, y[int(3 * SR):int(13 * SR)]) == pytest.approx(10, abs=0.7)
    y, _ = mb.zvuk_u_stankama(n, stanke, "motor", akt, None)        # bez buke auta: motor na 10 dB
    assert mb.snr_pojas(akt, y[int(3 * SR):int(13 * SR)]) == pytest.approx(10, abs=0.7)


def test_napravi_glazba_samo_u_stankama_snr_isti(reel, tmp_path):
    d, ref = reel
    pa = mb.napravi(d, tmp_path / "bez", 10, buka="sinteticka")
    pb = mb.napravi(d, tmp_path / "sa", 10, buka="sinteticka", u_stankama="oboje")
    assert pb["snr_govorni_pojas_db"] == pa["snr_govorni_pojas_db"]
    u = pb["u_stankama"]
    assert u["vrsta"] == "oboje" and u["stanki"] == len(ref["duge_stanke"]) and u["glazba_db"] == mb.STANKE_GLAZBA_DB
    assert u["motor_snr_db"] == 10 and "sintetski" in u["izvor"]
    a, b = mb.citaj_wav(tmp_path / "bez" / "govor.wav"), mb.citaj_wav(tmp_path / "sa" / "govor.wav")
    # isti signal do pojačanja (vrh 0,95) — razlika samo u stankama
    k = (1 - 10 ** (-pb["smanjeno_db"] / 20)) if pb["smanjeno_db"] else 0
    razlika = b / (10 ** (-pb["smanjeno_db"] / 20)) - a / (10 ** (-pa["smanjeno_db"] / 20))
    u_stanci = np.zeros(len(a), bool)
    for st in ref["duge_stanke"]:
        u_stanci[int(st["s"] * SR):int(st["e"] * SR) + 1] = True
    assert np.abs(razlika[~u_stanci]).max() < 2e-3 + k
    assert mb._rms(razlika[u_stanci]) > 0.01
    r = json.loads((tmp_path / "sa" / "referenca.json").read_text(encoding="utf-8"))
    assert r["duge_stanke"] == ref["duge_stanke"] and r["buka"]["u_stankama"]["vrsta"] == "oboje"
    assert json.loads((tmp_path / "sa" / "buka.json").read_text(encoding="utf-8"))["u_stankama"] == u


def test_napravi_bez_buke_auta_samo_glazba(reel, tmp_path):
    d, ref = reel
    p = mb.napravi(d, tmp_path / "g", None, u_stankama="glazba", glazba_db=0.0)
    assert p["u_stankama"]["vrsta"] == "glazba" and p["u_stankama"]["motor_snr_db"] is None
    x, y = mb.citaj_wav(d / "govor.wav"), mb.citaj_wav(tmp_path / "g" / "govor.wav")
    st = ref["duge_stanke"][0]
    sred = slice(int((st["s"] + 0.5) * SR), int((st["e"] - 0.5) * SR))
    assert mb._rms(x[sred]) < 1e-3 < mb._rms(y[sred])


def test_napravi_bez_dugih_stanki_greska(lazni_fleurs, tmp_path):  # noqa: F811
    mp.napravi(tmp_path / "r", reelova=1, minuta=1.0, izvor=lazni_fleurs, sjeme=5)
    with pytest.raises(SystemExit, match="dugih stanki"):
        mb.napravi(tmp_path / "r" / "reel1", tmp_path / "o", 10, buka="sinteticka", u_stankama="glazba")
    # bez opcije: kao dosad
    assert "u_stankama" not in mb.napravi(tmp_path / "r" / "reel1", tmp_path / "o2", 10, buka="sinteticka")


def test_cli(reel, tmp_path):
    d, _ = reel
    assert mb.main(["napravi", str(d), str(tmp_path / "c"), "--snr", "10", "--buka", "sinteticka",
                    "--u-stankama", "glazba:-6"]) == 0
    u = json.loads((tmp_path / "c" / "buka.json").read_text(encoding="utf-8"))["u_stankama"]
    assert u["vrsta"] == "glazba" and u["glazba_db"] == -6.0
    assert mb.main(["napravi", str(d), str(tmp_path / "c2"), "--snr", "10", "--buka", "sinteticka",
                    "--u-stankama", ""]) == 0
    assert "u_stankama" not in json.loads((tmp_path / "c2" / "buka.json").read_text(encoding="utf-8"))


def test_mjerenje_zna_sto_je_u_stankama(reel, tmp_path):
    d, _ = reel
    mb.napravi(d, tmp_path / "s", 10, buka="sinteticka", u_stankama="glazba")
    rez = mj.mjeri(tmp_path / "s", tmp_path / "rad" / "buka_reel1", transkribiraj=lazni_transcribe, ispis=TIHO)
    assert rez["stanke"]["u_stankama"] == "glazba"
    t = mj.tablica([rez])
    assert "u stankama još: glazba (M22.3b)" in t
    rez2 = mj.mjeri(d, tmp_path / "rad" / "reel1", transkribiraj=lazni_transcribe, ispis=TIHO)
    assert "u_stankama" not in rez2["stanke"] and "M22.3b" not in mj.tablica([rez2])


def test_workflow():
    wf = (ROOT / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    assert "u_stankama:" in wf and "U_STANKAMA: ${{ inputs.u_stankama || '' }}" in wf
    assert '--u-stankama "$U_STANKAMA"' in wf
    assert "${{ inputs.u_stankama || '' }}" in wf.split("concurrency:")[1].split("jobs:")[0]
