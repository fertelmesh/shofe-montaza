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


# --- proizvod 0.99.74: drugi slušatelj u stanci whispera samo kad je siguran (slusatelj.RUPA_P) ---------------
import slusatelj as sl  # noqa: E402


def _w(w, s, e, p=None):
    return {"w": w, "s": s, "e": e, **({"p": p} if p is not None else {})}


def test_rupa_nesigurne_rijeci_ne_idu_u_titl():
    words = [_w("Dobar", 0.0, 0.4, 0.9), _w("dan.", 0.4, 0.8, 0.9), _w("Idemo", 9.0, 9.4, 0.9)]
    glazba = [_w("Señor", 2.0, 2.3, 0.54), _w("Besha.", 2.5, 3.2, 0.2)]
    nove, z = sl.popuni_rupe(words, glazba)
    assert nove == words and z["rupa"] == 0 and z["p_barem"] == sl.RUPA_P
    assert z["nesigurno"] == [{"od": 0.8, "do": 9.0, "tekst": "Señor Besha", "p": 0.54}]
    # pravi govor u stanci: najsigurnija riječ ≥ RUPA_P (prosjek smije biti niži)
    govor = [_w("Broj", 2.0, 2.3, 0.95), _w("prisutnih", 2.4, 3.0, 0.5)]
    nove, z = sl.popuni_rupe(words, govor)
    assert [w["w"] for w in nove if w.get("izvor")] == ["Broj", "prisutnih"] and "nesigurno" not in z
    # bez sigurnosti (stari transkript) i bez uvjeta: kao prije 0.99.74
    nove, _ = sl.popuni_rupe(words, [_w("Señor", 2.0, 2.3), _w("Besha.", 2.5, 3.2)])
    assert len(nove) == 5
    nove, _ = sl.popuni_rupe(words, glazba, p_barem=None)
    assert len(nove) == 5


def test_transcribe_ispis_nesigurne_stanke():
    import transcribe as T
    obrada, ispis = {}, []
    words = [_w("Dobar", 0.0, 0.4, 0.9), _w("Idemo", 9.0, 9.4, 0.9)]
    out = T.rupe_drugog_slusatelja(words, {"words": [_w("Señor", 2.0, 2.3, 0.54), _w("Besha.", 2.5, 3.2, 0.2)]},
                                   obrada, ispis=lambda *a, **k: ispis.append(a[0]))
    assert out == words and obrada["drugi_rupe"]["nesigurno"][0]["tekst"] == "Señor Besha"
    assert len(ispis) == 1 and "nesigurnim" in ispis[0] and "Señor Besha" in ispis[0]


# --- pravi whisper + Parakeet: runovi 50453474701 (glazba −3 dB) i 50453476530 (glazba 0 dB + motor u leru) ----
PAKETI = ROOT / "tests" / "fixtures" / "pokusaji_buka" / "m22_3b"


@pytest.fixture(scope="module", params=["glazba_buka10", "oboje0_buka10", "glazba_tisina", "oboje0_tisina"])
def pravi(request, tmp_path_factory):
    rad = tmp_path_factory.mktemp(request.param)
    radovi = mj.uvoz(PAKETI / f"paket_{request.param}.json.gz", rad)
    return request.param, [mj.ponovi_plan(r, ispis=TIHO) for r in sorted(radovi)]


def test_pravi_glazba_u_stankama_bez_rijeci_i_izrezana(pravi):
    ime, rez = pravi
    u = mj.stanke_ukupno(rez)
    assert u["stanki"] == 19 and 150 <= u["sekundi"] <= 152
    assert u["rijeci"] == 0 and u["u_titlu"] == 0
    assert u["najvise_ostalo_s"] <= 0.3 and u["prolazi"]
    if "buka" in ime:
        assert {r["stanke"].get("u_stankama") for r in rez} == {"glazba" if "glazba" in ime else "oboje"}


def test_pravi_pokusaji_uz_glazbu(pravi):
    ime, rez = pravi
    u = mj.ukupno(rez)
    izbaceno = 49 if ime == "oboje0_buka10" else 50     # isto_reel1 misao 4: glasan radio prije misli (ODLUKE)
    assert (u["izbaceno"], u["pokusaja"], u["krivo"], u["zadrzanih"], u["okrnjeno"]) == (izbaceno, 50, 0, 62, 0)


@pytest.mark.parametrize("paket", ["glazba_buka10", "oboje0_buka10"])
def test_pravi_prije_0_99_74_parakeet_u_glazbi(paket, tmp_path, monkeypatch):
    """Polazište: bez uvjeta sigurnosti Parakeetove riječi iz glazbe („Señor Besha.” / „Señor de”) idu u titl
    reel_reel3 i dio stanke ostaje u reelu."""
    monkeypatch.setattr(sl, "RUPA_P", None)
    rez = [mj.ponovi_plan(r, ispis=TIHO) for r in sorted(mj.uvoz(PAKETI / f"paket_{paket}.json.gz", tmp_path))]
    u = mj.stanke_ukupno(rez)
    assert u["u_titlu"] == 2 and not u["prolazi"]
    r3 = next(r for r in rez if r["ime"] == "reel_reel3")
    assert [x["misao"] for x in r3["stanke"]["popis"] if x["tekst"].startswith("Señor*")] == [7]


def test_pravi_uvjet_mijenja_samo_glazbu():
    """Na svim paketima s drugim slušateljem (M20–M22) uvjet sigurnosti ne mijenja nijednu riječ — samo
    stanke s glazbom (reel_reel3, oba runa M22.3b)."""
    import copy
    import gzip
    promjene = []
    for f in sorted((ROOT / "tests" / "fixtures").rglob("*.json.gz")):
        try:
            p = json.loads(gzip.decompress(f.read_bytes()))
        except (OSError, ValueError):
            continue
        if not isinstance(p, dict):
            continue
        for ime, d in p.items():
            if not isinstance(d, dict) or not d.get("drugi") or "words" not in d:
                continue
            words = [{"w": x[0], "s": x[1], "e": x[2], "p": x[3], **({"izvor": x[4]} if len(x) > 4 else {})}
                     for x in d["words"]]
            tr = {"words": copy.deepcopy(words), "obrada": copy.deepcopy(d.get("obrada") or {}), "drugi": d["drugi"]}
            if mj.rupe_kao_proizvod(tr) != words:
                promjene.append((f.parent.name, f.name, ime))
    assert sorted(promjene) == [("m22_3b", "paket_glazba_buka10.json.gz", "reel_reel3"),
                                ("m22_3b", "paket_oboje0_buka10.json.gz", "reel_reel3")]
