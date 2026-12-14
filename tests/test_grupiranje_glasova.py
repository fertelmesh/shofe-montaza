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
GOST = glas(0.2, 0.2, 0.1, 0.95)     # treći čovjek: jasno drugačiji glas (sličnost s A i B ~0,2)
A_ODLOMLJEN = glas(0.52, 0.2, 0.83, 0)  # Marko, odlomljen komad (sličnost s A ~0,52, kao na satu 3_sat)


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
    # sat govora: granica 20 s, ne 72 s — gost s 30 s jasno drugačijeg glasa ostaje govornik
    raw = [(0, 1800, 0), (1800, 3570, 1), (3570, 3600, 2)]
    info = {}
    out = G.grupiraj(raw, [A, B, GOST], spoji=0.99, info=info)
    assert info["granica_komadica_s"] == G.KOMADIC_MAX and len(set(oznake(out))) == 3
    assert info["granica_malih_s"] == 72.0
    assert info["mali"] == [{"grozd": 2, "govori_s": 30.0, "najblizi": 0, "slicnost": pytest.approx(0.2, abs=0.02)}]


def sat(treci, treci_s=25.0):
    """Sat govora: A i B po ~30 min, treći grozd od `treci_s` s (iznad granice komadića, ispod 2 %)."""
    raw = [(0, 1800, 0), (1800, 3600 - treci_s, 1), (3600 - treci_s, 3600, 2)]
    return raw, [A, B, treci]


def test_mali_grozd_istog_glasa_nije_govornik():
    """M9.2b: na satu 3_sat ostao je grozd od ~20 s istog čovjeka (sličnost sa svojim glasom 0,52 < SPOJI 0,6)."""
    raw, embs = sat(A_ODLOMLJEN)
    assert 0.5 < float(A @ A_ODLOMLJEN) < G.SPOJI
    info = {}
    k = oznake(G.grupiraj(raw, embs, info=info))
    assert len(set(k)) == 2 and k[2] == k[0] != k[1]
    assert info["spajanja"] == [{"grozdovi": [0, 2], "slicnost": pytest.approx(0.52, abs=0.02), "mali": True}]
    assert info["mali"] == [] and info["prag_malih"] == G.SPOJI_MALI


def test_mali_grozd_jasno_drugacijeg_glasa_ostaje_govornik():
    raw, embs = sat(GOST)
    info = {}
    k = oznake(G.grupiraj(raw, embs, info=info))
    assert len(set(k)) == 3 and info["spajanja"] == []
    assert len(info["mali"]) == 1 and info["mali"][0]["slicnost"] < G.SPOJI_MALI


def test_veliki_grozdovi_i_dalje_po_spoji():
    """Pravilo malih ne dira velike grozdove: dva velika sa sličnošću 0,52 ostaju dva govornika."""
    raw = [(0, 1800, 0), (1800, 3600, 1)]
    k = oznake(G.grupiraj(raw, [A, A_ODLOMLJEN]))
    assert len(set(k)) == 2


def test_mali_na_kratkoj_snimci_nema():
    """10 min: 2 % govora je ispod 20 s → granica malih = granica komadića; ništa se ne mijenja."""
    raw = [(0, 280, 0), (280, 580, 1), (580, 600, 2)]  # treći 20 s = 3,3 %
    info = {}
    k = oznake(G.grupiraj(raw, [A, B, A_ODLOMLJEN], info=info))
    assert len(set(k)) == 3 and info["granica_malih_s"] == info["granica_komadica_s"] == 12.0


def test_mali_naraste_spajanjem_pa_vrijedi_spoji():
    """Dva mala grozda istog glasa (sličnost 0,95) spoje se po SPOJI; zbroj (80 s) više nije mali (> 2 % = 72 s),
    pa s A (0,52) ostaje odvojen."""
    raw = [(0, 1800, 0), (1800, 3520, 1), (3520, 3560, 2), (3560, 3600, 3)]
    A_ODL2 = glas(0.45, 0.25, 0.85, 0.1)
    assert float(A_ODLOMLJEN @ A_ODL2) > 0.95
    info = {}
    k = oznake(G.grupiraj(raw, [A, B, A_ODLOMLJEN, A_ODL2], info=info))
    assert k[2] == k[3] and len(set(k)) == 3
    assert [s.get("mali", False) for s in info["spajanja"]] == [False]


def test_mali_s_brojem_ne_vrijedi():
    raw, embs = sat(A_ODLOMLJEN)
    info = {}
    k = oznake(G.grupiraj(raw, embs, n=3, info=info))
    assert len(set(k)) == 3 and info["prag_malih"] is None and info["spajanja"] == []
    k = oznake(G.grupiraj(raw, embs, n=2, info=info))
    assert len(set(k)) == 2 and not any(s.get("mali") for s in info["spajanja"])


def test_mali_prag_ne_iznad_spoji():
    """--spoji 0.4 (manje govornika): mali se spajaju barem jednako lako kao veliki."""
    raw, embs = sat(GOST)
    info = {}
    G.grupiraj(raw, embs, spoji=0.1, info=info)
    assert info["prag_malih"] == 0.1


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


# --- M18.4b2: tihi sudionik u komadićima, --broj ne razbija glavnog govornika ------------------------------------
A3 = glas(0.92, 0.0, 0.0, 0.39)   # glavni, treći dio (sličnost s A ~0,92)
D = glas(0, 0, 1, 0)              # drugi glasni sudionik
TIHI = glas(0.15, 0.1, 0.1, 0.98)  # tihi sudionik (sličnost s A ~0,15)
TIHI2 = glas(0.2, 0.0, 0.2, 0.96)  # tihi, malo drukčije
TRECI = glas(0.1, 0.98, 0.1, 0.1)  # treći sudionik, samo 2 komadića (~19 s)


def sastanak():
    """Kao AMI TS3003a (25 min): glavni u 3 prava grozda, D u jednom, tihi u 6 komadića (~29 s), treći u 2 (19 s)."""
    raw, embs, t = [], [], 0.0
    for k, d, v in [(0, 300, A), (1, 240, A2), (2, 90, A3), (3, 55, D), (0, 300, A), (3, 60, D)]:
        raw.append((t, t + d, k)); embs.append(v); t += d
    for i, (d, v) in enumerate([(2.3, TIHI), (3.4, TIHI2), (4.6, TIHI), (4.7, TIHI2), (5.2, TIHI), (8.6, TIHI)]):
        raw.append((t, t + d, 10 + i)); embs.append(v); t += d + 1
    for i, d in enumerate([14.6, 4.4]):
        raw.append((t, t + d, 20 + i)); embs.append(TRECI); t += d + 1
    return raw, embs


def ljudi(out, embs):
    """glas → skup G-ova (iz kojeg vidimo je li netko razbijen ili spojen)."""
    imena = {id(A): "A", id(A2): "A", id(A3): "A", id(D): "D", id(TIHI): "T", id(TIHI2): "T", id(TRECI): "C"}
    po = {}
    for (*_, k), v in zip(out, embs):
        po.setdefault(imena[id(v)], set()).add(k)
    return po


def test_broj_ne_razbija_glavnog_nego_odvoji_tihe(monkeypatch):
    raw, embs = sastanak()
    assert float(A @ A3) > G.SPOJI_SIGURNO and float(A2 @ A3) > G.SPOJI_SIGURNO
    monkeypatch.setenv(G.GRUPIRANJE_ENV, "staro")   # grupiranje do 0.99.48 (bez zamjene skupina, M19.1b2)
    staro = ljudi(G.grupiraj(raw, embs, n=4, tihi=False), embs)
    assert len(staro["A"]) >= 2 and staro["T"] <= staro["A"] | staro["D"]  # prije: glavni u dva, tihi nestao
    monkeypatch.delenv(G.GRUPIRANJE_ENV)
    # M19.1b2: i bez skupina tihih komadića zamjena skupina vrati tihoga (glavni u jednoj skupini)
    bez_tihih = ljudi(G.grupiraj(raw, embs, n=4, tihi=False), embs)
    assert len(bez_tihih["A"]) == 1 and bez_tihih["T"].isdisjoint(bez_tihih["A"] | bez_tihih["D"])
    info = {}
    po = ljudi(G.grupiraj(raw, embs, n=4, info=info), embs)
    assert all(len(v) == 1 for v in po.values()) and len(set.union(*po.values())) == 4
    assert [s["clanovi"] for s in info["tihi"]] == [[10, 11, 12, 13, 14, 15], [20, 21]]
    assert info["tihi"][0]["govori_s"] == pytest.approx(28.8) and info["tihi"][0]["slicnost"] < G.SPOJI


def test_bez_broja_tihi_s_dovoljno_govora_postane_govornik():
    raw, embs = sastanak()
    staro = ljudi(G.grupiraj(raw, embs, tihi=False), embs)
    assert len(set.union(*staro.values())) == 2
    info = {}
    po = ljudi(G.grupiraj(raw, embs, info=info), embs)
    # tihi (28,8 s) i treći (19 s, ispod granice pravog grozda od 20 s, ali iznad 15 s — M18.4b2c) postanu govornici
    assert len(set.union(*po.values())) == 4 and len(po["T"]) == 1 and po["T"].isdisjoint(po["A"] | po["D"])
    assert len(po["C"]) == 1 and po["C"].isdisjoint(po["A"] | po["D"] | po["T"])
    assert [s["clanovi"] for s in info["tihi"]] == [[10, 11, 12, 13, 14, 15], [20, 21]]


def test_tihi_isključen_prekidacem(monkeypatch):
    raw, embs = sastanak()
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI", "0")
    info = {}
    assert len(set(oznake(G.grupiraj(raw, embs, info=info)))) == 2 and "tihi" not in info


def test_tihi_ne_dira_kad_nema_istog_dvaput():
    """--broj 2 s dva jasna glasa: nijedan par nije isti čovjek → komadići se ne diraju (ni čudni, ni dugi)."""
    raw = [(0, 300, 0), (300, 600, 1)] + [(600 + i * 6, 605 + i * 6, 5 + i) for i in range(4)]
    embs = [A, B, CUDNO, CUDNO, CUDNO, CUDNO]
    info = {}
    out = G.grupiraj(raw, embs, n=2, info=info)
    assert len(set(oznake(out))) == 2 and "tihi" not in info


def test_tihi_slican_postojecem_nije_govornik():
    """Komadići odlomljenog glasa istog čovjeka (sličnost 0,52) bez --broj nisu novi govornik (prag SPOJI_MALI)."""
    raw = [(0, 600, 0), (600, 1200, 1)] + [(1200 + i * 9, 1208 + i * 9, 5 + i) for i in range(4)]
    embs = [A, B] + [A_ODLOMLJEN] * 4
    info = {}
    assert len(set(oznake(G.grupiraj(raw, embs, info=info)))) == 2 and "tihi" not in info


# --- M18.4b2b: dijagnostika skupina tihih komadića i mjerni prekidači -------------------------------------------
def test_tihi_dijagnostika_samo_na_zahtjev(monkeypatch):
    raw, embs = sastanak()
    monkeypatch.delenv("SHOFE_GOVORNICI_DIJAG", raising=False)
    info = {}
    G.grupiraj(raw, embs, n=4, info=info)
    assert "tihi_dijag" not in info
    monkeypatch.setenv("SHOFE_GOVORNICI_DIJAG", "1")
    info = {}
    out = G.grupiraj(raw, embs, n=4, info=info)
    d = info["tihi_dijag"]
    assert d["mjesta"] == 2 and d["govornika_prvi"] == 2 and d["prag"] == G.SPOJI and d["min_s"] == G.SKUPINA_MIN_S
    assert [(s["clanovi"], s["razlog"]) for s in d["skupine"]] == [([10, 11, 12, 13, 14, 15], "izabrana"),
                                                                   ([20, 21], "izabrana")]
    assert set(d["komadici"]) == {str(k) for k in (10, 11, 12, 13, 14, 15, 20, 21)}
    assert all(v < G.SPOJI for v in d["komadici"].values())
    # dijagnostika ne mijenja ishod
    monkeypatch.delenv("SHOFE_GOVORNICI_DIJAG")
    assert oznake(G.grupiraj(raw, embs, n=4)) == oznake(out)


def test_tihi_dijagnostika_zasto_nije_izabrana(monkeypatch):
    monkeypatch.setenv("SHOFE_GOVORNICI_DIJAG", "1")
    raw, embs = sastanak()
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI_MIN_S", "grozd")
    info = {}
    G.grupiraj(raw, embs, info=info)  # bez --broj, staro: treći (19 s) ispod granice pravog grozda (20 s)
    razlog = {tuple(s["clanovi"]): s["razlog"] for s in info["tihi_dijag"]["skupine"]}
    assert razlog == {(10, 11, 12, 13, 14, 15): "izabrana", (20, 21): "malo govora"}
    assert info["tihi_dijag"]["mjesta"] is None
    monkeypatch.delenv("SHOFE_GOVORNICI_TIHI_MIN_S")
    # --broj 2 s dva jasna glasa: nema mjesta, ali dijagnostika kaže kakve su skupine
    raw2 = [(0, 300, 0), (300, 600, 1)] + [(600 + i * 6, 605 + i * 6, 5 + i) for i in range(4)]
    info = {}
    assert len(set(oznake(G.grupiraj(raw2, [A, B, CUDNO, CUDNO, CUDNO, CUDNO], n=2, info=info)))) == 2
    d = info["tihi_dijag"]
    assert d["mjesta"] == 0 and "tihi" not in info and d["skupine"][0]["razlog"] == "nema mjesta"
    # skupina slična postojećem govorniku
    raw3 = [(0, 600, 0), (600, 1200, 1)] + [(1200 + i * 9, 1208 + i * 9, 5 + i) for i in range(4)]
    info = {}
    G.grupiraj(raw3, [A, B] + [A_ODLOMLJEN] * 4, info=info)
    assert info["tihi_dijag"]["skupine"][0]["razlog"] == "sličan govorniku"


def test_tihi_prag_skupine_prekidac(monkeypatch):
    """Komadići tihog glasa međusobno samo 0,5 (kratki odsječci u buci): uz zadani prag 0,6 nema skupine ≥ 10 s,
    uz SHOFE_GOVORNICI_TIHI_PRAG=0.45 se zbroje i tihi postane govornik."""
    def e(*idx):
        v = np.zeros(10, dtype=np.float32)
        v[list(idx)] = 1
        return v / np.linalg.norm(v)
    a, a2, d = e(0), glas(*([0.95, 0.31] + [0] * 8)), e(1)
    a2 = np.asarray(a2, dtype=np.float32)
    tihi = [e(9, 3 + i) for i in range(6)]
    assert float(tihi[0] @ tihi[1]) == pytest.approx(0.5) and float(a @ a2) > G.SPOJI_SIGURNO
    raw, embs, t = [], [], 0.0
    for k, dd, v in [(0, 300, a), (1, 240, a2), (2, 60, d)]:
        raw.append((t, t + dd, k)); embs.append(v); t += dd
    for i, dd in enumerate([2.3, 3.4, 4.6, 4.7, 5.2, 8.6]):
        raw.append((t, t + dd, 10 + i)); embs.append(tihi[i]); t += dd + 1
    monkeypatch.delenv("SHOFE_GOVORNICI_TIHI_PRAG", raising=False)
    monkeypatch.setenv(G.RAZLICITI_ENV, "0")   # do 0.99.50: skupina < 10 s ne dobije slobodno mjesto
    info = {}
    G.grupiraj(raw, embs, n=3, info=info)
    assert "tihi" not in info
    # M19.1d (zadano): najveći komadić (8,6 s) jasno drugačijeg glasa dobije slobodno mjesto
    monkeypatch.delenv(G.RAZLICITI_ENV)
    info = {}
    G.grupiraj(raw, embs, n=3, info=info)
    assert [s["clanovi"] for s in info["tihi"]] == [[15]]
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI_PRAG", "0,45")
    info = {}
    out = G.grupiraj(raw, embs, n=3, info=info)
    assert [s["clanovi"] for s in info["tihi"]] == [list(range(10, 16))]
    k = oznake(out)
    assert k[0] == k[1] and len({k[0], k[2], k[3]}) == 3 and len(set(k[3:])) == 1


def test_tihi_min_s_prekidac(monkeypatch):
    raw, embs = sastanak()
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI_MIN_S", "20")
    info = {}
    po = ljudi(G.grupiraj(raw, embs, info=info), embs)
    # bez --broj sa 20 s skupina trećega (19 s) ostane u komadićima
    assert len(set.union(*po.values())) == 3 and [s["clanovi"] for s in info["tihi"]] == [[10, 11, 12, 13, 14, 15]]
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI_MIN_S", "nije broj")
    assert G._tihi_postavke() == (None, None)


# --- M18.4b2c: skupina bez --broj treba najviše 15 s govora ------------------------------------------------------
def test_skupina_bez_broja_najvise_15_s():
    assert G.SKUPINA_BEZ_BROJA_MAX_S == 15.0
    assert G.skupina_bez_broja_s(20.0) == 15.0        # duga snimka: granica pravog grozda 20 s → 15 s
    assert G.skupina_bez_broja_s(12.0) == 12.0        # kraća: granica ispod 15 s ostaje
    assert G.skupina_bez_broja_s(3.0) == G.SKUPINA_MIN_S == G.skupina_bez_broja_s(None)
    assert G.skupina_bez_broja_s(20.0, "grozd") == 20.0 and G.skupina_bez_broja_s(3.0, "grozd") == 10.0
    assert G.skupina_bez_broja_s(20.0, 17.5) == 17.5


def test_tihi_min_s_grozd_je_staro(monkeypatch):
    """SHOFE_GOVORNICI_TIHI_MIN_S=grozd: granica pravog grozda kao do 0.99.44 (za usporedbu u mjerenju)."""
    raw, embs = sastanak()
    monkeypatch.setenv("SHOFE_GOVORNICI_TIHI_MIN_S", "Grozd")
    assert G._tihi_postavke() == (None, "grozd")
    monkeypatch.setenv("SHOFE_GOVORNICI_DIJAG", "1")
    info = {}
    po = ljudi(G.grupiraj(raw, embs, info=info), embs)
    assert len(set.union(*po.values())) == 3 and info["tihi_dijag"]["min_s"] == 20.0
    monkeypatch.delenv("SHOFE_GOVORNICI_TIHI_MIN_S")
    info = {}
    G.grupiraj(raw, embs, info=info)
    assert info["tihi_dijag"]["min_s"] == 15.0
    razlozi = {tuple(s["clanovi"]): s["razlog"] for s in info["tihi_dijag"]["skupine"]}
    assert razlozi[(20, 21)] == "izabrana"


def test_odlomljen_komad_15_do_20_s_nije_govornik():
    """M9.2b na satu: odlomljen komad istog čovjeka (sličnost ~0,52) od 16 s u komadićima ni s 15 s nije govornik."""
    raw = [(0, 1500, 0), (1500, 3000, 1)] + [(3000 + i * 9, 3008 + i * 9, 5 + i) for i in range(2)]
    embs = [A, B] + [A_ODLOMLJEN] * 2
    info = {}
    out = G.grupiraj(raw, embs, info=info)
    assert info["granica_komadica_s"] == 20.0
    assert len(set(oznake(out))) == 2 and "tihi" not in info


# --- M19.1d: mali govornik u buci — jasno drugačija skupina umjesto para istog čovjeka -----------------------------
def _e(*x, n=8):
    v = np.zeros(n, dtype=np.float32)
    v[:len(x)] = x
    return v / np.linalg.norm(v)


def buka_sastanak(mali_s=(6.9, 4.0)):
    """Kao AMI TS3003a + buka auta 10 dB: glavni A u dva „lica” (0,73 — ispod SPOJI_SIGURNO), C i D svoji grozdovi,
    tihi B samo u komadićima (jedan 6,9 s jasno drugačijeg glasa)."""
    A_, A_LICE = _e(1, 0, 0, 0), _e(0.73, 0.683, 0, 0)
    C_, D_ = _e(0.3, 0, 1, 0), _e(0, 0.2, 0.2, 1)
    B_ = _e(0.05, 0, 0, 0, 1)
    raw, embs, t = [], [], 0.0
    for k, d, v in [(0, 600, A_), (1, 50, A_LICE), (2, 25, C_), (3, 70, D_), (0, 200, A_)]:
        raw.append((t, t + d, k)); embs.append(v); t += d
    for i, d in enumerate(mali_s):
        raw.append((t, t + d, 10 + i)); embs.append(B_); t += d + 1
    return raw, embs, {"A": A_, "A2": A_LICE, "B": B_}


def test_razliciti_mali_govornik_zamijeni_par_istog_covjeka(monkeypatch):
    raw, embs, gl = buka_sastanak((6.9,))
    assert G.RAZLICITI_PAR <= float(gl["A"] @ gl["A2"]) < G.SPOJI_SIGURNO
    monkeypatch.setenv(G.RAZLICITI_ENV, "0")
    k = oznake(G.grupiraj(raw, embs, n=4))
    assert k[0] != k[1] and k[5] in (k[0], k[1], k[2], k[3])   # staro: A u dvije skupine, B nestao
    monkeypatch.delenv(G.RAZLICITI_ENV)
    info = {}
    k = oznake(G.grupiraj(raw, embs, n=4, info=info))
    assert k[0] == k[1] == k[4] and len({k[0], k[2], k[3], k[5]}) == 4
    assert info["tihi"][0]["clanovi"] == [10] and info["tihi"][0]["umjesto_para"] == pytest.approx(0.73, abs=0.01)


def test_razliciti_ne_bez_para_ni_bez_broja_ni_slican():
    # A2 jasno drugi čovjek (0,3): nema para istog čovjeka → B ostaje bez mjesta
    raw, embs, gl = buka_sastanak((6.9,))
    embs = [_e(0.3, 0, 0, 0, 0, 0, 1) if v is gl["A2"] else v for v in embs]
    info = {}
    G.grupiraj(raw, embs, n=4, info=info)
    assert "tihi" not in info
    # bez --broj ništa novo (komadić od 6,9 s nije govornik)
    raw, embs, _ = buka_sastanak((6.9,))
    info = {}
    G.grupiraj(raw, embs, info=info)
    assert not any(10 in s["clanovi"] for s in info.get("tihi", []))
    # premalo govora (4 s < RAZLICITI_MIN_S)
    raw, embs, _ = buka_sastanak((4.0,))
    info = {}
    G.grupiraj(raw, embs, n=4, info=info)
    assert "tihi" not in info


def test_razliciti_postavke(monkeypatch):
    monkeypatch.delenv(G.RAZLICITI_ENV, raising=False)
    assert G._razliciti_postavke() == {"par": G.RAZLICITI_PAR, "razl": G.RAZLICITI_RAZL,
                                       "razmak": G.RAZLICITI_RAZMAK, "min_s": G.RAZLICITI_MIN_S}
    monkeypatch.setenv(G.RAZLICITI_ENV, "staro")
    assert G._razliciti_postavke() is None
    monkeypatch.setenv(G.RAZLICITI_ENV, "0.65,0.45,0.2,8")
    assert G._razliciti_postavke() == {"par": 0.65, "razl": 0.45, "razmak": 0.2, "min_s": 8.0}
