"""M9.1b: grupiranje glasova u govornici.py — komadići nisu govornici, sitni grozdovi sherpa-onnxa spajaju se
po prosječnom glasu (do --broj N ili po pragu SPOJI). Bez modela: glasovi su ručno složeni vektori."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

import govornici as G  # noqa: E402


def glas(*x):
    v = np.asarray(x, dtype=np.float32)
    return v / np.linalg.norm(v)


A = glas(1, 0, 0, 0)          # Marko
A2 = glas(0.9, 0.3, 0, 0)     # Marko, drugi mikrofon / drugi dan (sličnost s A ~0,95)
B = glas(0, 1, 0, 0)          # Ivan
B2 = glas(0.25, 0.95, 0, 0)   # Ivan, malo drukčije
CUDNO = glas(0.5, -0.4, 0.75, 0.15)  # smijeh / preklapanje / buka: daleko od svih


def oznake(out):
    return [k for *_, k in out]


def test_broj_2_cudan_komadic_ne_postaje_drugi_covjek():
    """Prije M9.1b: sherpa-onnx s --broj 2 stavi sve u G1, a čudan komadić postane G2 (mz, 2m_dan: 52 / 69 %)."""
    raw = [(0, 10, 0), (10, 20, 1), (20, 30, 2), (30, 40, 3), (40, 41.5, 4), (41.5, 50, 0)]
    embs = [A, B, A2, B2, CUDNO, A]
    info = {}
    out = G.grupiraj(raw, embs, n=2, info=info)
    k = oznake(out)
    assert len(set(k)) == 2
    assert k[0] == k[2] == k[5] and k[1] == k[3] and k[0] != k[1]
    assert k[4] in (k[0], k[1])  # komadić ide nekom od dvojice
    assert [g["komadic"] for g in info["grozdovi"]] == [False, False, False, False, True]
    assert len(info["spajanja"]) == 2 and all(s["slicnost"] > 0.9 for s in info["spajanja"])
    assert info["prag_spajanja"] is None


def test_bez_broja_spaja_iste_a_ne_razlicite():
    raw = [(0, 10, 0), (10, 20, 1), (20, 30, 2), (30, 40, 3)]
    out = G.grupiraj(raw, [A, B, A2, B2], spoji=0.6)
    k = oznake(out)
    assert k[0] == k[2] and k[1] == k[3] and k[0] != k[1]
    # visok prag: ništa se ne spaja
    assert len(set(oznake(G.grupiraj(raw, [A, B, A2, B2], spoji=0.99)))) == 4
    # nizak prag: svi u jednog
    assert len(set(oznake(G.grupiraj(raw, [A, B, A2, B2], spoji=-1.0)))) == 1


def test_komadic_ide_najblizem_glasu_po_svakom_odsjecku():
    # grozd 2 je komadić (2 s od 42 s) s jednim odsječkom bližim A i jednim bližim B
    raw = [(0, 20, 0), (20, 40, 1), (40, 41, 2), (41, 42, 2)]
    out = G.grupiraj(raw, [A, B, A2, B2], spoji=0.99)
    assert oznake(out) == [0, 1, 0, 1]


def test_komadic_bez_glasa_ide_susjedu_po_vremenu():
    raw = [(0, 20, 0), (20, 40, 1), (40.2, 40.7, 2)]  # < 1 s: nema glasa
    out = G.grupiraj(raw, [A, B, None], spoji=0.99)
    assert oznake(out) == [0, 1, 1]


def test_granica_komadica_raste_s_duljinom_ali_najvise_20_s():
    # 10 min govora: 2 % = 12 s → grozd od 10 s je komadić
    raw = [(0, 295, 0), (295, 590, 1), (590, 600, 2)]
    info = {}
    G.grupiraj(raw, [A, B, CUDNO], spoji=0.99, info=info)
    assert info["granica_komadica_s"] == 12.0 and info["grozdovi"][2]["komadic"]
    # sat govora: granica 20 s, ne 72 s — gost s 30 s ostaje govornik
    raw = [(0, 1800, 0), (1800, 3570, 1), (3570, 3600, 2)]
    info = {}
    out = G.grupiraj(raw, [A, B, CUDNO], spoji=0.99, info=info)
    assert info["granica_komadica_s"] == G.KOMADIC_MAX and len(set(oznake(out))) == 3


def test_broj_veci_od_pravih_grozdova_uzme_najveci_komadic():
    raw = [(0, 30, 0), (30, 31, 1), (31, 33, 2)]  # 1 s i 2 s: oba komadići
    out = G.grupiraj(raw, [A, CUDNO, B], n=2)
    assert oznake(out) == [0, 0, 2]  # 2 s postaje drugi čovjek; čudnih 1 s ide najbližem (A)


def test_sve_sami_komadici_ostaje_kako_je():
    raw = [(0, 1.2, 0), (1.5, 2.8, 1)]
    assert G.grupiraj(raw, [A, B]) == [(0, 1.2, 0), (1.5, 2.8, 1)]


def test_tezina_je_trajanje():
    # grozd 0 i 1 su isti čovjek; 2 je drugi. Kratki odsječak 1 je bliže 2, ali grozd 1 je u zbroju bliže 0.
    raw = [(0, 30, 0), (30, 40, 1), (40, 41, 1), (41, 70, 2)]
    out = G.grupiraj(raw, [A, A2, B, B], n=2)
    k = oznake(out)
    assert k[0] == k[1] != k[3]


def test_diarize_sitno_pa_spaja(monkeypatch):
    """diarize: sherpa-onnx uvijek sitno (num_clusters=-1), zatim grupiraj + refine; manje sitnih grozdova od
    --broj → sherpa-onnx ponovno s brojem."""
    pozivi = []

    def lazni_sherpa(samples, seg, emb, threads, korak, num_clusters=-1, threshold=G.PRAG):
        pozivi.append(num_clusters)
        if num_clusters == -1:
            return [(0.0, 10.0, 0), (10.0, 20.0, 1), (20.0, 30.0, 2), (30.0, 31.0, 3)]
        return [(0.0, 10.0, 0), (10.0, 20.0, 1), (20.0, 30.0, 2), (30.0, 31.0, 2)]

    glasovi = {5.0: A, 15.0: B, 25.0: A2, 30.5: CUDNO}
    monkeypatch.setattr(G, "_sherpa", lazni_sherpa)
    monkeypatch.setattr(G, "_embedder", lambda m, t: None)
    monkeypatch.setattr(G, "_embed", lambda ex, x, s, e: glasovi[(s + e) / 2])
    x = np.zeros(G.SR * 31, dtype=np.float32)
    info = {}
    out = G.diarize(x, n_speakers=2, models=("seg", "emb"), info=info)
    assert pozivi == [-1]
    k = oznake(out)
    assert k[0] == k[2] != k[1] and len(set(k)) == 2
    # traži 5 ljudi, sitno ima samo 4 grozda → sherpa-onnx s brojem
    pozivi.clear()
    info = {}
    G.diarize(x, n_speakers=5, models=("seg", "emb"), info=info)
    assert pozivi == [-1, 5] and info["sherpa_s_brojem"]
    # stari put bez druge provjere: samo sherpa-onnx s brojem
    pozivi.clear()
    G.diarize(x, n_speakers=2, models=("seg", "emb"), do_refine=False)
    assert pozivi == [2]


def test_dijagnostika_samo_na_zahtjev(monkeypatch):
    monkeypatch.setattr(G, "_sherpa", lambda *a, **k: [(0.0, 10.0, 0), (10.0, 20.0, 1)])
    monkeypatch.setattr(G, "_embedder", lambda m, t: None)
    monkeypatch.setattr(G, "_embed", lambda ex, x, s, e: A if s < 10 else B)
    x = np.zeros(G.SR * 20, dtype=np.float32)
    monkeypatch.delenv("SHOFE_GOVORNICI_DIJAG", raising=False)
    info = {}
    G.diarize(x, models=("seg", "emb"), info=info)
    assert "sitni_odsjecci" not in info and "spajanja" in info
    monkeypatch.setenv("SHOFE_GOVORNICI_DIJAG", "1")
    info = {}
    G.diarize(x, models=("seg", "emb"), info=info)
    assert info["sitni_odsjecci"] == [[0.0, 10.0, 0], [10.0, 20.0, 1]]
    assert info["slicnosti"] == {"0-1": pytest.approx(0.0, abs=1e-6)}
