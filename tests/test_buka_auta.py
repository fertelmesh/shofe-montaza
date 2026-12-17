"""M7.5d: govor s bukom auta za mjerenje motora (tests/make_buka_auta.py) — bez interneta i bez modela."""
import io
import json
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_buka_auta as mb  # noqa: E402

SR = mb.SR


def _govor_dir(tmp_path, trajanje=20.0):
    """Lažni „govor": rečenice od 2 s (tonovi 300–2500 Hz s ovojnicom) i stanke od 1 s, −26 dBFS."""
    rng = np.random.default_rng(1)
    x = np.zeros(int(trajanje * SR), np.float32)
    rec, t = [], 0.5
    while t + 2.0 < trajanje:
        n = int(2.0 * SR)
        tt = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * f * tt) for f in rng.uniform(300, 2500, 5)) * np.hanning(n)
        y = y / np.sqrt(np.mean(y ** 2)) * 10 ** (-26 / 20)
        x[int(t * SR):int(t * SR) + n] = y
        rec.append({"t": "riječ riječ", "s": round(t, 3), "e": round(t + 2.0, 3), "govornik": 1})
        t += 3.0
    d = tmp_path / "govor"
    d.mkdir()
    mb.pisi_wav(d / "govor.wav", x)
    (d / "referenca.json").write_text(json.dumps({"trajanje": trajanje, "recenice": rec, "negovor": [],
                                                  "izvor": "FLEURS hr_hr test (CC BY 4.0)"}), encoding="utf-8")
    (d / "tekstovi.json").write_text("[]", encoding="utf-8")
    return d, x, rec


def test_sinteticka_buka_je_niska_i_bez_tisine():
    b = mb.buka_sinteticka(10.0)
    assert len(b) == 10 * SR
    assert abs(mb._rms(b) - 1) < 1e-3
    X = np.abs(np.fft.rfft(b)) ** 2
    f = np.fft.rfftfreq(len(b), 1 / SR)
    assert X[f < 500].sum() / X.sum() > 0.8          # auto: većina energije ispod 500 Hz
    assert X[(f > 800) & (f < 4000)].sum() > 0       # ali ima i vjetra
    # nigdje tišina (buka ide i kroz stanke)
    okviri = b[:len(b) // 1600 * 1600].reshape(-1, 1600)
    assert np.sqrt((okviri ** 2).mean(axis=1)).min() > 0.2


@pytest.mark.parametrize("snr", [10.0, 5.0, 0.0])
def test_snr_u_govornom_pojasu_tocan(tmp_path, snr):
    d, x, rec = _govor_dir(tmp_path)
    p = mb.napravi(d, tmp_path / f"snr{snr:g}", snr, buka="sinteticka")
    assert p["mjera"] == "pojas"
    assert p["snr_db"] == pytest.approx(snr, abs=0.15) and p["snr_govorni_pojas_db"] == p["snr_db"]
    assert p["snr_siroko_db"] < snr - 5               # buka auta je većinom ispod govornog pojasa
    y = mb.citaj_wav(tmp_path / f"snr{snr:g}" / "govor.wav")
    assert len(y) == len(x) and np.abs(y).max() <= 0.96
    # stanka između rečenica sad ima buku (širokopojasno: govor − SNR, uz stišavanje cijele snimke)
    st = y[int((rec[0]["e"] + 0.3) * SR):int((rec[1]["s"] - 0.3) * SR)]
    assert 20 * np.log10(mb._rms(st)) > p["govor_dbfs"] - p["snr_siroko_db"] - 3
    ref = json.loads((tmp_path / f"snr{snr:g}" / "referenca.json").read_text(encoding="utf-8"))
    assert ref["recenice"] == rec and ref["buka"]["trazeni_snr_db"] == snr
    assert "buka auta" in ref["izvor"]
    assert (tmp_path / f"snr{snr:g}" / "tekstovi.json").exists()
    assert json.loads((tmp_path / f"snr{snr:g}" / "buka.json").read_text(encoding="utf-8"))["buka"] == "sinteticka"


@pytest.mark.parametrize("snr", [10.0, 0.0])
def test_snr_sirokopojasno(tmp_path, snr):
    d, _, _ = _govor_dir(tmp_path)
    p = mb.napravi(d, tmp_path / f"s{snr:g}", snr, buka="sinteticka", mjera="siroko")
    assert p["mjera"] == "siroko" and p["snr_db"] == pytest.approx(snr, abs=0.15)
    assert p["snr_govorni_pojas_db"] > snr + 5


def test_bez_buke_je_ista_snimka(tmp_path):
    d, x, _ = _govor_dir(tmp_path)
    p = mb.napravi(d, tmp_path / "bez", None)
    assert p["snr_db"] is None
    y = mb.citaj_wav(tmp_path / "bez" / "govor.wav")
    assert np.abs(y - x).max() < 1e-3


def test_glasna_buka_smanji_sve_bez_rezanja(tmp_path):
    d, _, _ = _govor_dir(tmp_path)
    p = mb.napravi(d, tmp_path / "m10", -22.0, buka="sinteticka")
    assert p["snr_db"] == pytest.approx(-22, abs=0.15)
    assert p["smanjeno_db"] > 0
    assert np.abs(mb.citaj_wav(tmp_path / "m10" / "govor.wav")).max() <= 0.96


def test_razvuci_bez_klika():
    b = np.sin(2 * np.pi * 100 * np.arange(3 * SR) / SR).astype(np.float32)
    y = mb.razvuci(b, 10 * SR)
    assert len(y) == 10 * SR
    assert np.abs(np.diff(y)).max() < 0.1            # nema skoka na spoju
    with pytest.raises(ValueError):
        mb.razvuci(b[:SR], 5 * SR)


def _demand_zip(put):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        rng = np.random.default_rng(3)
        w.writeframes((rng.normal(0, 0.05, 5 * SR) * 32767).astype(np.int16).tobytes())
    with zipfile.ZipFile(put, "w") as z:
        z.writestr("TCAR/ch02.wav", buf.getvalue())
        z.writestr("TCAR/ch01.wav", buf.getvalue())
    return put


def test_demand_iz_predmemorije(tmp_path, monkeypatch):
    d, _, _ = _govor_dir(tmp_path)
    izvor = tmp_path / "demand"
    izvor.mkdir()
    _demand_zip(izvor / mb.DEMAND_ZIP)
    monkeypatch.setattr(mb.urllib.request, "urlopen", lambda *a, **k: pytest.fail("ne smije skidati"))
    p = mb.napravi(d, tmp_path / "d5", 5.0, buka="demand", izvor=izvor)
    assert p["buka"] == "demand" and p["datoteka"] == "TCAR/ch01.wav"
    assert p["snr_db"] == pytest.approx(5, abs=0.15)
    assert "TCAR" in p["izvor_buke"]


def test_demand_nedostupan_pa_sinteticka(tmp_path, monkeypatch):
    """Lokalno (izvan CI-ja) bez interneta: sintetska, zapisano. U CI-ju prekid — test_demand_obavezan.py."""
    d, _, _ = _govor_dir(tmp_path)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv(mb.ZAMJENA_ENV, raising=False)
    monkeypatch.setattr(mb.time, "sleep", lambda s: None)

    def nema(*a, **k):
        raise OSError("nema interneta")
    monkeypatch.setattr(mb.urllib.request, "urlopen", nema)
    p = mb.napravi(d, tmp_path / "d10", 10.0, buka="demand", izvor=tmp_path / "prazno")
    assert p["buka"] == "sinteticka" and "sintetska" in p["izvor_buke"]
    assert not list((tmp_path / "prazno").glob("*.dio"))


def _rez(snr, wh, pk, brz_w=1.5, brz_p=6.0):
    return {"procesor": "AMD EPYC 7763 64-Core Processor",
            "_buka": {"snr_db": snr, "mjera": "pojas", "snr_siroko_db": None if snr is None else snr - 12,
                                              "izvor_buke": "DEMAND TCAR"},
            "nacini": {"skupno": {"wer": wh, "ispustene": 0.0, "brzina": brz_w},
                       "parakeet": {"wer": pk, "ispustene": 0.01, "brzina": brz_p, "ram_gb": 3.0,
                                    "mreza": {"dijelova": 2, "od": 30}}}}


def test_tablica_i_zakljucak(tmp_path):
    tab, redci, z = mb.tablica([_rez(None, 0.145, 0.160), _rez(10, 0.15, 0.165), _rez(5, 0.17, 0.20),
                                _rez(0, 0.25, 0.33)])
    assert [r["snr_db"] for r in redci] == [None, 10, 5, 0]
    assert z == {"bez_buke": 0.015, "drzi_do_db": 10, "pada_na_db": 5, "razlika_pada": 0.03, "oba_ne_od_db": None}
    assert "gubi pravilo na 5 dB" in tab and "bez buke" in tab and "❌" in tab and "✅" in tab
    assert "u govornom pojasu 300–3400 Hz (u zagradi širokopojasno)" in tab
    assert "| 10 dB (-2 dB) |" in tab and "AMD EPYC 7763 64-Core |" in tab
    assert "2 / 30" in tab
    tab, _, z = mb.tablica([_rez(10, 0.15, 0.16), _rez(0, 0.25, 0.26)])
    assert z["pada_na_db"] is None and z["drzi_do_db"] == 0
    assert "drži pravilo točnosti na svim razinama" in tab
    # pravilo ovdje je samo točnost: sporiji stroj (ubrzanje < 2×) nije pad zbog buke
    _, redci, _ = mb.tablica([_rez(5, 0.15, 0.16, brz_w=4.0, brz_p=7.0)])
    assert redci[0]["ok"] is True and redci[0]["ubrzanje"] == 1.75


def test_oba_ne_cuju_nije_uspjeh():
    # #121 (27d2cbf): na 5 i 0 dB u govornom pojasu VAD nije našao govor → oba 100 % — to nije „drži pravilo"
    tab, redci, z = mb.tablica([_rez(None, 0.144, 0.162), _rez(10, 0.335, 0.327), _rez(5, 1.0, 1.0),
                                _rez(0, 1.0, 1.0)])
    assert [r["ok"] for r in redci] == [True, True, None, None]
    assert z["oba_ne_od_db"] == 5 and z["drzi_do_db"] == 10 and z["pada_na_db"] is None
    assert tab.count("⚠️ oba ne čuju") == 2 and "Na 5 dB i manje ni whisper ni Parakeet" in tab
    assert "na kojima motori rade** (do 10 dB)" in tab
    tab, _, z = mb.tablica([_rez(5, 1.0, 1.0)])
    assert "Nema razine buke na kojoj oba motora rade" in tab


def test_staro_sirokopojasno_mjerenje_i_bez_minus_nule():
    r = _rez(-0.0, 0.148, 0.161)
    r["_buka"] = {"snr_db": -0.0, "snr_govorni_pojas_db": 31.0, "izvor_buke": "DEMAND TCAR"}   # #121, 41d8bca
    tab, redci, _ = mb.tablica([r])
    assert redci[0]["mjera"] == "siroko" and "| 0 dB (31 dB) |" in tab and "-0" not in tab
    assert "širokopojasno (u zagradi u govornom pojasu" in tab


def test_glavni_tablica_iz_mapa(tmp_path, monkeypatch):
    for snr in ("bez", "5"):
        m = tmp_path / f"buka-{snr}" / "rad"
        m.mkdir(parents=True)
        r = _rez(None if snr == "bez" else 5.0, 0.15, 0.16)
        bk = r.pop("_buka")
        (m / "mjerenje.json").write_text(json.dumps(r), encoding="utf-8")
        (m.parent / "buka.json").write_text(json.dumps(bk), encoding="utf-8")
    sazetak = tmp_path / "sazetak.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(sazetak))
    assert mb.main(["tablica", str(tmp_path / "buka-bez"), str(tmp_path / "buka-5"), str(tmp_path / "nema"),
                    "--json", str(tmp_path / "buka.json")]) == 0
    assert "Buka auta" in sazetak.read_text(encoding="utf-8")
    j = json.loads((tmp_path / "buka.json").read_text(encoding="utf-8"))
    assert len(j["redci"]) == 2


def test_workflow_razine_i_nacini():
    yml = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "buka.yml").read_text(encoding="utf-8")
    assert "for snr in bez 10 7.5 5 0" in yml and 'snr: ["bez", "10", "7.5", "5", "0"]' in yml
    assert "rezultati/buka-bez rezultati/buka-10 rezultati/buka-7.5 rezultati/buka-5 rezultati/buka-0" in yml
    assert "make_buka_auta.py procjena govor-fleurs" in yml            # M7.5d3: umjeravanje procjene
    assert "--nacini skupno,parakeet" in yml          # whisper skupno ↔ Parakeet kao `--motor auto`
    assert "tests/make_buka_auta.py" in yml.split("pull_request:")[1]
    try:
        import yaml
    except ImportError:
        return
    d = yaml.safe_load(yml)
    assert set(d["jobs"]) == {"govor", "mjeri", "tablica"}


# ---------------------------------------------------------------- M7.5d3: procjena buke iz snimke

def test_napravi_zapisuje_procjenu(tmp_path):
    d, _, _ = _govor_dir(tmp_path, 40.0)
    bez = mb.napravi(d, tmp_path / "bez", None)
    nula = mb.napravi(d, tmp_path / "0", 0.0, buka="unutrasnjost")
    pet = mb.napravi(d, tmp_path / "15", 15.0, buka="unutrasnjost")
    assert bez["upozorenje"] is False and (bez["snr_procjena_db"] is None or bez["snr_procjena_db"] > 30)
    assert nula["upozorenje"] is True and nula["snr_procjena_db"] < 6
    assert pet["upozorenje"] is False and pet["snr_procjena_db"] > nula["snr_procjena_db"] + 10
    bk = json.loads((tmp_path / "0" / "buka.json").read_text(encoding="utf-8"))
    assert bk["upozorenje"] is True and bk["snr_procjena_db"] == nula["snr_procjena_db"]


def test_umjeri_procjenu(tmp_path, monkeypatch):
    d, _, _ = _govor_dir(tmp_path, 40.0)
    sazetak = tmp_path / "sazetak.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(sazetak))
    assert mb.main(["procjena", str(d), "--buka", "unutrasnjost", "--razine", "bez,15,10,5,0",
                    "--json", str(tmp_path / "out" / "procjena.json")]) == 0
    redci = json.loads((tmp_path / "out" / "procjena.json").read_text(encoding="utf-8"))["redci"]
    assert [r["snr_db"] for r in redci] == [None, 15.0, 10.0, 5.0, 0.0]
    p = [r["procjena_db"] for r in redci[1:]]
    assert p == sorted(p, reverse=True)
    assert [r["upozorenje"] for r in redci] == [False, False, False, True, True]
    tab = sazetak.read_text(encoding="utf-8")
    assert "Procjena buke iz snimke" in tab and "| 5,0 dB | 3" in tab and "⚠️ |" in tab


def _rez_proc(snr, wh, pk, procjena):
    r = _rez(snr, wh, pk)
    r["_buka"].update({"snr_procjena_db": procjena, "upozorenje": procjena < 6})
    return r


def test_tablica_s_procjenom_i_7_5_db():
    # #123 (756444a): 7,5 dB Parakeet +3,0 → „gubi pravilo na 7,5 dB", ali uz napomenu da whisper koleba
    tab, redci, z = mb.tablica([_rez_proc(10, 0.242, 0.241, 9.9), _rez_proc(7.5, 0.277, 0.307, 7.5),
                                _rez_proc(5, 0.414, 0.403, 5.3), _rez_proc(0, 0.727, 0.70, 1.3)])
    assert z["pada_na_db"] == 7.5 and z["drzi_do_db"] == 10
    assert "| 7,5 dB (" in tab and "gubi pravilo na 7,5 dB" in tab and "drži do 10 dB" in tab
    assert "koleba ±2–4 boda" in tab
    assert "| 9,9 dB |" in tab and "| 5,3 dB ⚠️ |" in tab and "| 1,3 dB ⚠️ |" in tab
    _, redci, _ = mb.tablica([_rez(5, 0.15, 0.16)])               # stara mjerenja bez procjene
    assert redci[0]["snr_procjena_db"] is None


def test_referenca_govora_bez_vremena_recenica(tmp_path):
    """M17.2c: make_govori / make_sabor rečenice nemaju s / e (raspon snimki) → govor iz snimki, isti SNR."""
    d, x, rec = _govor_dir(tmp_path)
    ref = json.loads((d / "referenca.json").read_text(encoding="utf-8"))
    ref["snimke"] = [{"id": i, "govor": 0, "s": r["s"], "e": r["e"], "t": r["t"]} for i, r in enumerate(rec)]
    ref["recenice"] = [{"t": r["t"], "govor": 0, "prva_snimka": i, "zadnja_snimka": i} for i, r in enumerate(rec)]
    (d / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    assert mb.odsjecci_govora(ref) == ref["snimke"]
    p = mb.napravi(d, tmp_path / "s10", 10.0, buka="sinteticka")
    assert p["snr_govorni_pojas_db"] == pytest.approx(10.0, abs=0.5)
    novi = json.loads((tmp_path / "s10" / "referenca.json").read_text(encoding="utf-8"))
    assert novi["recenice"] == ref["recenice"] and novi["snimke"] == ref["snimke"]
    assert mb.odsjecci_govora({"recenice": [{"t": "x"}]}) == []
