"""M17.2d2b: tests/poluglas_onnx.py — numpy ulaz w2v-BERT-a, izvoz u ONNX, pokretanje i usporedba."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_poluglasova as mp  # noqa: E402
import poluglas_onnx as po  # noqa: E402

SR = 16000


def _zvuk(n, sjeme=1):
    rng = np.random.default_rng(sjeme)
    t = np.arange(n) / SR
    return (0.1 * np.sin(2 * np.pi * 220 * t) + 0.02 * rng.normal(size=n)).astype(np.float32)


def test_mel_filtri_trokuti():
    f = po.mel_filtri()
    assert f.shape == (257, 80)
    assert (f >= 0).all() and f.max() <= 1.0 + 1e-9
    assert (f.max(axis=0) > 0).all()                 # svaki pojas nešto vidi
    vrh = f.argmax(axis=0)
    assert (np.diff(vrh) >= 0).all()                 # pojasi poredani po frekvenciji
    assert f[0].sum() == 0                           # 0 Hz (ispod 20 Hz) ništa


@pytest.mark.parametrize("n,okvira", [(SR * 2, 99), (SR * 3 + 123, 150), (4000, 12), (399, 0)])
def test_znacajke_oblik_i_neparni_okvir(n, okvira):
    z = po.znacajke_w2vbert(_zvuk(n))
    assert po.broj_okvira(n) == okvira
    assert z.dtype == np.float32 and z.shape[1] == 160
    okviri_10ms = 1 + (n - 400) // 160 if n >= 400 else 0
    assert len(z) == okviri_10ms // 2                # neparni zadnji (maskirani) okvir izostavljen
    assert okvira - len(z) == okviri_10ms % 2
    if len(z):
        # normirano po pojasu (prije slaganja): srednja vrijednost ~0
        assert abs(float(z[:, :80].mean())) < 0.2


def test_dopuni_ponovi_zadnji():
    assert po.dopuni([0.1, 0.9], 3).tolist() == pytest.approx([0.1, 0.9, 0.9])
    assert po.dopuni([0.1, 0.9, 0.3], 2).tolist() == pytest.approx([0.1, 0.9])
    assert po.dopuni([], 2).tolist() == [0.0, 0.0]


def test_znacajke_isto_kao_transformers():
    tr = pytest.importorskip("transformers")
    fe = tr.SeamlessM4TFeatureExtractor()
    for n in (SR * 3 + 123, SR * 2, SR * 7 + 500):
        x = _zvuk(n, sjeme=n)
        h = fe(x, sampling_rate=SR, return_tensors="np")
        a = po.znacajke_w2vbert(x)
        H, M = h["input_features"][0], h["attention_mask"][0]
        assert len(H) == po.broj_okvira(n)
        assert int(M.sum()) == len(a)                # izostavljen je baš maskirani okvir
        assert np.abs(H[:len(a)] - a).max() < 1e-3


def test_slaganje_intervala():
    ref = [(1.0, 1.4), (3.0, 3.2), (5.0, 5.5)]
    drugi = [(1.2, 1.5), (5.4, 5.6), (7.0, 7.1)]
    assert po.slaganje_intervala(ref, drugi) == (2, 3, 2, 3)
    assert po.slaganje_intervala([], drugi) == (0, 0, 0, 3)


def _govor(mapa, trajanje=70):
    n = SR * trajanje
    mp.pisi_wav(mapa / "govor.wav", _zvuk(n, sjeme=3))
    (mapa / "referenca.json").write_text(json.dumps({"trajanje": trajanje, "snimke": [
        {"s": 0.5, "e": 45.3, "id": "a", "govor": 0}, {"s": 46.0, "e": trajanje - 0.1, "id": "b", "govor": 1}]}),
        encoding="utf-8")
    return mapa


def _laz(pomak=0.0):
    """Lažni model: „poluglas" svakih 2 s po 0,3 s (od početka komada)."""
    def f(x):
        n = po.broj_okvira(len(x))
        t = np.arange(n) * 0.02 + pomak
        return ((t % 2.0) < 0.3).astype(np.float32) * 0.9 * (t > 0.1)
    return f


def test_pokreni_i_usporedi(tmp_path):
    g = _govor(tmp_path / "govor")
    a = po.pokreni(g, _laz(), tmp_path / "p" / "ref.npz", oznaka="ref", ispis=lambda *x, **k: None)
    b = po.pokreni(g, _laz(0.1), tmp_path / "p" / "b.npz", oznaka="pomak", ispis=lambda *x, **k: None)
    assert a["poluglasova"] > 20 and a["minuta"] == pytest.approx((44.8 + 23.9) / 60, abs=0.01)
    # 45 s snimka → dva komada ≤ 30 s, svaki svoj početak
    R = np.load(tmp_path / "p" / "ref.npz")
    assert len(R["p"]) == int(np.ceil(70 / 0.02)) and R["pol"].shape[1] == 2
    redovi = po.usporedi(tmp_path / "p" / "ref.npz", [tmp_path / "p" / "b.npz"])
    assert redovi[0]["f1"] == 1.0 and redovi[0]["oznaka"] == "ref"
    r = redovi[1]
    assert r["oznaka"] == "pomak" and r["max_dp"] == pytest.approx(0.9)
    assert r["odziv"] > 0.9 and r["preciznost"] > 0.9        # pomak 0,1 s se još preklapa
    # kraći komadi: više početaka komada → „poluglas" na početku svakog (lažni model broji od početka komada)
    c = po.pokreni(g, _laz(), tmp_path / "p" / "k10.npz", najdulje=10.0, ispis=lambda *x, **k: None)
    assert c["komad_s"] == 10.0 and c["minuta"] == a["minuta"]
    assert not np.array_equal(np.load(tmp_path / "p" / "k10.npz")["p"], R["p"])
    t = po.tablica(redovi, {"model": "x", "parametara": 6e8, "fp32": {"bajtova": 2.4e9},
                            "int8": {"bajtova": 6.1e8}})
    assert "| pomak |" in t and "fp32 2400 MB" in t and "600 M" in t


@pytest.mark.parametrize("n_s,sredina,rub", [(45.3, 10, 1), (100.0, 10, 2), (31.0, 8, 2), (11.9, 10, 1),
                                             (12.5, 10, 1), (60.01, 12, 0)])
def test_komadi_s_preklopom(n_s, sredina, rub):
    n = int(round(n_s * SR))
    k = po.komadi_s_preklopom(n, sredina, rub)
    assert k[0][0] == 0 and k[0][2] == 0 and k[-1][1] == n and k[-1][3] == n
    if n <= (sredina + 2 * rub) * SR:
        assert k == [(0, n, 0, n)]
        return
    for (a, b, ja, jb), sljedeci in zip(k, k[1:] + [None]):
        assert a % 320 == 0 and ja % 320 == 0                     # na mreži okvira od 20 ms
        assert a <= ja < jb <= b
        assert jb - ja <= sredina * SR + 320                       # jezgra ≤ sredina (± okvir zaokruživanja)
        assert ja - a == min(ja, rub * SR) and b - jb == min(n - jb, rub * SR)   # rub sa svake strane
        if sljedeci:
            assert sljedeci[2] == jb                               # jezgre bez rupa i preklopa
    assert po.komadi_s_preklopom(0) == []


def _sadrzajni(rub_bez=0.0):
    """Lažni model koji gleda sadržaj: okvir je „poluglas" kad je glasan. S `rub_bez` ne vidi ništa u prvih / zadnjih
    `rub_bez` s prozora (kao pravi model bez konteksta na rubu)."""
    def f(x):
        n = po.broj_okvira(len(x))
        y = np.abs(np.asarray(x[:n * 320], np.float32))
        y = np.pad(y, (0, n * 320 - len(y)))
        p = (y.reshape(n, 320).mean(axis=1) > 0.3).astype(np.float32) * 0.9
        if rub_bez:
            r = int(round(rub_bez / 0.02))
            p[:r] = 0
            p[max(0, n - r):] = 0
        return p
    return f


def _glasni(n_s, sjeme=1):
    """Tiho s glasnim komadima od 0,3–0,6 s na nasumičnim mjestima (poluglasovi lažnog modela)."""
    rng = np.random.default_rng(sjeme)
    x = np.full(int(n_s * SR), 0.01, np.float32)
    for t in rng.uniform(0.2, n_s - 1, size=int(n_s / 3)):
        x[int(t * SR):int((t + rng.uniform(0.3, 0.6)) * SR)] = 0.8
    return x


def test_preklop_jednak_cijeloj_snimci():
    x = _glasni(47.3)
    cijela = po.dopuni(_sadrzajni()(x), int(np.ceil(len(x) / 320)))
    # model bez rubnih grešaka: prozori s preklopom = cijela snimka u jednom komadu
    assert np.array_equal(po.vjerojatnosti_snimke(x, _sadrzajni(), 10, 1), cijela)
    # model koji na rubu prozora (0,5 s) ne vidi ništa: bez preklopa gubi poluglase na granicama, s rubom 1 s ne
    slijep = _sadrzajni(rub_bez=0.5)
    bez = po.vjerojatnosti_snimke(x, slijep, 10, 0)
    s = po.vjerojatnosti_snimke(x, slijep, 10, 1)
    granice = [jb for _, _, _, jb in po.komadi_s_preklopom(len(x), 10, 1)][:-1]
    assert len(granice) == 4
    assert (bez != cijela).sum() > 0
    zadnjih = int(0.5 / 0.02)
    assert np.array_equal(s[:-zadnjih], cijela[:-zadnjih])       # kraj snimke nema konteksta ni ovako
    mjereno = []
    po.vjerojatnosti_snimke(x, slijep, 10, 1, mjeri=lambda uz, sek: mjereno.append(uz))
    assert len(mjereno) == 5 and sum(mjereno) == len(x) + 2 * 4 * SR   # svaki unutarnji rub 2 × 1 s


def test_pokreni_s_rubom(tmp_path):
    g = _govor(tmp_path / "govor")
    x = _glasni(70, sjeme=4)
    for s0, e0 in [(0.5, 45.3), (46.0, 69.9)]:    # „poluglas" baš na svakoj granici komada od 10 s
        a0 = int(round(s0 * SR))
        for _, b in mp.komadi(int(round(e0 * SR)) - a0, 10.0)[:-1]:
            x[a0 + b - int(0.2 * SR):a0 + b + int(0.2 * SR)] = 0.8
    mp.pisi_wav(g / "govor.wav", x)
    ispis = lambda *a, **k: None  # noqa: E731
    ref = po.pokreni(g, _sadrzajni(), tmp_path / "ref.npz", ispis=ispis)
    bez = po.pokreni(g, _sadrzajni(0.5), tmp_path / "bez.npz", najdulje=10, ispis=ispis)
    s = po.pokreni(g, _sadrzajni(0.5), tmp_path / "s.npz", najdulje=10, rub=1.0, ispis=ispis)
    assert s["rub_s"] == 1.0 and s["minuta"] == ref["minuta"] and s["obradjeno_min"] > s["minuta"]
    assert bez["rub_s"] is None and bez["obradjeno_min"] == pytest.approx(bez["minuta"], abs=0.02)
    r = {d["oznaka"]: d for d in po.usporedi(tmp_path / "ref.npz", [tmp_path / "bez.npz", tmp_path / "s.npz"])}
    assert r["bez"]["odziv"] < 0.9                 # bez preklopa promaši poluglase na granicama
    assert r["s"]["odziv"] == 1.0 and r["s"]["f1"] > r["bez"]["f1"]


def test_izvoz_malog_modela_isto_kao_torch(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    mapa = po.mali_model(tmp_path / "mali")
    info = po.izvezi(mapa, tmp_path / "onnx", ispis=lambda *x, **k: None)
    assert {"fp32", "int8", "int8pc"} <= set(info) and info["parametara"] > 0
    assert not (tmp_path / "onnx" / "_izvoz").exists()
    g = _govor(tmp_path / "govor")
    tiho = dict(ispis=lambda *x, **k: None)
    po.pokreni(g, po.torch_vjerojatnosti(mapa, niti=1), tmp_path / "p" / "torch.npz", **tiho)
    po.pokreni(g, po.onnx_vjerojatnosti(tmp_path / "onnx" / "fp32.onnx", niti=1), tmp_path / "p" / "fp32.npz", **tiho)
    po.pokreni(g, po.onnx_vjerojatnosti(tmp_path / "onnx" / "int8.onnx", niti=1), tmp_path / "p" / "int8.npz", **tiho)
    po.pokreni(g, po.onnx_vjerojatnosti(tmp_path / "onnx" / "fp32.onnx", niti=1, arena=False),
               tmp_path / "p" / "bez.npz", **tiho)
    redovi = po.usporedi(tmp_path / "p" / "torch.npz", [tmp_path / "p" / "fp32.npz", tmp_path / "p" / "int8.npz",
                                                       tmp_path / "p" / "bez.npz"])
    assert redovi[3]["max_dp"] < 1e-3                        # bez arene isti rezultat
    assert redovi[1]["max_dp"] < 1e-3                        # fp32 + numpy ulaz = transformers + torch
    assert redovi[2]["max_dp"] < 0.05                        # int8 blizu
