"""M23.1: isječci iz epizode iz auta — ista snimka (Sabor, ParlaSpeech-HR) u buci auta prema tišini.

isjecci.yml ulaz `buka` → tests/make_buka_auta.py napravi na snimci make_sabor.py (oblik reference make_govori:
vremena po snimkama, rečenice bez vremena), pa isti proizvodni put; mjerenje_isjecaka.py `usporedi`: pravila bez
tema i s temama iz reference, WER cijele snimke i unutar prijedloga, koji prijedlozi su se pomaknuli i zašto."""
import copy
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(TESTS))

import make_buka_auta as mb  # noqa: E402
import mjerenje_isjecaka as mi  # noqa: E402
import test_mjerenje_isjecaka as tmi  # noqa: E402

TISINA = TESTS / "fixtures" / "isjecci_sabor" / "paket_sabor.json.gz"
TIHO = dict(ispis=lambda *a, **k: None)


def _stanja():
    ref = tmi._ref()
    words = tmi._rijeci(ref)
    return ref, words


def _pocetak_recenice(ref, rr, od=1):
    """Indeks riječi reference: prvi početak rečenice unutar govora (ne prvi u govoru) od riječi `od`."""
    return next(j for j in range(od, len(rr)) if rr[j]["rec"] != rr[j - 1]["rec"]
                and rr[j]["govor"] == rr[j - 1]["govor"])


# --- poravnanje i WER ----------------------------------------------------------------------------------------

def test_wer_cijele_snimke_i_prijedloga():
    ref, words = _stanja()
    rr = mi.ref_rijeci(ref)
    mapa, wer = mi.poravnaj_i_wer(words, rr)
    assert wer == 0.0 and all(m is not None for m in mapa)
    bez = words[:5] + words[6:]                                # jedna ispuštena riječ
    assert mi.poravnaj_i_wer(bez, rr)[1] == round(1 / len(rr), 3)
    assert mi.udaljenost(["a", "b", "c"], ["a", "x", "c", "d"]) == 2
    krivo = copy.deepcopy(words)
    krivo[2]["w"] = "krivo"
    c = {"id": "K1", "od": krivo[0]["s"], "do": krivo[9]["e"], "trajanje": 30.0}
    r = mi.ocijeni([c], krivo, ref)["isjecci"][0]
    assert r["ref"] == [0, 9] and r["wer"] == 0.1
    z = mi.ocijeni([c], words, ref)
    assert z["isjecci"][0]["wer"] == 0.0 and z["wer_rijeci"] == 0.0 and z["pokriveno_reference"] == 1.0


def test_ref_rijeci_cuva_izvorni_oblik():
    rr = mi.ref_rijeci(tmi._ref())
    assert rr[1]["t"] == "predsjedniče," and rr[1]["w"] == "predsjednice"
    assert mi._ref_tekst(rr, 0, 20, 3) == "Gospodine predsjedniče, danas"


# --- zašto se granica pomaknula ------------------------------------------------------------------------------

def test_granica_ista_bez_razloga():
    ref, words = _stanja()
    T = mi.stanje(ref, words)
    B = mi.stanje(ref, copy.deepcopy(words))
    assert all(mi._na_granici(j, T, B) is None for j in range(len(T["rr"])))


def test_granica_ispustena_rijec():
    ref, words = _stanja()
    T = mi.stanje(ref, words)
    j = _pocetak_recenice(ref, T["rr"])
    i = T["natrag"][j]
    B = mi.stanje(ref, words[:i] + words[i + 1:])
    assert mi._na_granici(j, T, B) == "ispustena"
    assert mi._na_granici(j + 3, T, B) is None


def test_granica_interpunkcija():
    ref, words = _stanja()
    T = mi.stanje(ref, words)
    j = _pocetak_recenice(ref, T["rr"])
    b = copy.deepcopy(words)
    i = T["natrag"][j]
    assert b[i - 1]["w"].endswith(".")
    b[i - 1]["w"] = b[i - 1]["w"].rstrip(".")                 # u buci bez točke: jedna duga rečenica
    assert mi._na_granici(j, T, mi.stanje(ref, b)) == "interpunkcija"


def test_granica_stanka():
    ref, words = _stanja()
    T = mi.stanje(ref, words)
    j = _pocetak_recenice(ref, T["rr"])
    i = T["natrag"][j]
    b = copy.deepcopy(words)
    for w in b[i:]:                                           # u buci dulja stanka ispred rečenice
        w["s"] += 1.2
        w["e"] += 1.2
    assert mi._na_granici(j, T, mi.stanje(ref, b)) == "stanka"
    # rubovi reference: nema granice za usporedbu
    assert mi._na_granici(0, T, T) is None and mi._na_granici(len(T["rr"]), T, T) is None


def test_parovi_statusi_i_razlozi():
    ref, words = _stanja()
    T = mi.stanje(ref, words)
    j = _pocetak_recenice(ref, T["rr"], 40)
    b = copy.deepcopy(words)
    b[T["natrag"][j] - 1]["w"] = b[T["natrag"][j] - 1]["w"].rstrip(".")
    B = mi.stanje(ref, b)

    def z(*isj):
        return {"isjecci": [{"id": f"K{k}", "ref": list(r), "objavljivo": ok, "pogreske": [] if ok else ["kraj"],
                             "wer": 0.1} for k, (r, ok) in enumerate(isj, 1)]}
    tis = z(((0, 20), True), ((j, j + 15), True), ((j + 25, j + 40), False))
    buk = z(((1, 21), True), ((j - 6, j + 15), False), ((j + 50, j + 60), True))
    pp = mi.parovi(tis, buk, T, B)
    assert [p["status"] for p in pp] == ["isti", "pomaknut", "nestao", "novi"]
    assert pp[1]["razlozi"] == ["interpunkcija"] and pp[1]["pomak"] == [-6, 0]
    assert pp[2]["buka"] is None and pp[3]["tisina"] is None
    # granica ista u oba transkripta, a heuristika izabrala drugo
    pp = mi.parovi(z(((0, 20), True)), z(((0, 30), True)), T, T)
    assert pp[0]["status"] == "pomaknut" and pp[0]["razlozi"] == ["odabir"]


# --- usporedba na paketu tišine -------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tisina(tmp_path_factory):
    (r,) = mi.uvoz(TISINA, tmp_path_factory.mktemp("tisina"))
    return r


def _kopija_buke(tisina, tmp_path, promjena=None, ime="sabor_buka10"):
    import shutil
    r = tmp_path / ime
    shutil.copytree(tisina, r)
    if promjena:
        tp = r / "projekt" / "transcript.json"
        tr = json.loads(tp.read_text(encoding="utf-8"))
        tr["words"] = promjena(tr["words"])
        tp.write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
    return r


def test_usporedi_ista_snimka_bez_promjene(tisina, tmp_path):
    """Isti transkript u „buci” kao u tišini → isti prijedlozi, 4 / 10 bez tema i 9 / 10 s temama (M18.2a)."""
    u = mi.usporedi(_kopija_buke(tisina, tmp_path), TISINA, **TIHO)
    assert u["ime_tisina"] == "sabor"
    for var, n in (("bez_tema", 4), ("s_temama", 9)):
        v = u["varijante"][var]
        assert v["tisina"]["objavljivo"] == v["buka"]["objavljivo"]
        assert v["tisina"]["objavljivo"] <= 6 if var == "bez_tema" else v["tisina"]["objavljivo"] >= n
        assert v["statusi"] == {"isti": 10, "pomaknut": 0, "nestao": 0, "novi": 0}
    assert u["buka_rijeci"] == u["tisina_rijeci"]
    t = mi.tablica_usporedbe(u)
    assert "| **objavljivo po pravilima, s temama iz reference** |" in t and "isti 10, pomaknut 0" in t
    # izvorni rad se ne mijenja (predlozi idu na kopiji)
    assert not (tisina / "projekt" / "isjecci.json").exists()


def test_usporedi_bez_interpunkcije_u_buci(tisina, tmp_path):
    """Buka „pojede” točke: misli se spoje → prijedlozi se pomaknu, a razlog je interpunkcija."""
    def bez_tocaka(words):
        for k, w in enumerate(words):
            if k % 2 == 0:
                w["w"] = w["w"].rstrip(".?!")
        return words
    u = mi.usporedi(_kopija_buke(tisina, tmp_path, bez_tocaka), TISINA, **TIHO)
    v = u["varijante"]["s_temama"]
    assert v["statusi"]["isti"] < 10
    assert v["razlozi"]["interpunkcija"] >= 1
    assert u["buka_rijeci"]["wer"] == u["tisina_rijeci"]["wer"]       # riječi iste, samo interpunkcija


def test_usporedi_druga_snimka_odbije(tisina, tmp_path):
    r = _kopija_buke(tisina, tmp_path)
    rp = r / "referenca.json"
    ref = json.loads(rp.read_text(encoding="utf-8"))
    ref["govori"] = ref["govori"][1:]
    rp.write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit):
        mi.usporedi(r, TISINA, **TIHO)


def test_rad_tisine_po_imenu(tmp_path):
    """Paket s više radova: uzme se rad imena buke bez „_buka…”."""
    d = json.loads(gzip.decompress(TISINA.read_bytes()).decode("utf-8"))
    d["drugi"] = d["sabor"]
    p = tmp_path / "dva.json.gz"
    p.write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode("utf-8")))
    assert mi._rad_tisine(p, "sabor_buka10", tmp_path / "u").name == "sabor"
    assert mi._rad_tisine(p, "drugi_buka5", tmp_path / "v").name == "drugi"
    with pytest.raises(SystemExit):
        mi._rad_tisine(p, "treci_buka10", tmp_path / "w")


def test_cli_usporedi_json(tisina, tmp_path, capsys):
    r = _kopija_buke(tisina, tmp_path)
    assert mi.main(["usporedi", str(r), str(tisina), "--json", str(tmp_path / "u.json")]) == 0
    out = capsys.readouterr().out
    assert "Isječci u buci auta prema tišini (M23.1)" in out
    u = json.loads((tmp_path / "u.json").read_text(encoding="utf-8"))
    assert set(u["varijante"]) == {"bez_tema", "s_temama"}


# --- buka na snimci oblika Sabora -----------------------------------------------------------------------------

def test_buka_auta_na_snimci_oblika_sabora(tmp_path):
    """make_buka_auta.napravi radi s referencom make_govori / make_sabor (vremena samo po snimkama): SNR u govornom
    pojasu točan, govori i rečenice reference isti (mjerenje_isjecaka poravnava na isti tekst)."""
    ref = tmi._ref()
    assert not any("s" in r for r in ref["recenice"]) and all("s" in s for s in ref["snimke"])
    ref["trajanje"] = round(ref["snimke"][-1]["e"] + 0.5, 3)
    n = int(ref["trajanje"] * mb.SR)
    rng = np.random.default_rng(3)
    x = np.zeros(n, np.float32)
    for s in ref["snimke"]:
        a, b = int(s["s"] * mb.SR), int(s["e"] * mb.SR)
        t = np.arange(b - a) / mb.SR
        x[a:b] = (0.1 * np.sin(2 * np.pi * (180 + 40 * np.sin(2 * np.pi * 3 * t)) * t)
                  + 0.02 * rng.standard_normal(b - a)).astype(np.float32)
    g = tmp_path / "sabor"
    g.mkdir()
    mb.pisi_wav(g / "govor.wav", x)
    (g / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    podaci = mb.napravi(g, tmp_path / "sabor_buka10", 10.0, buka="sinteticka")
    assert abs(podaci["snr_govorni_pojas_db"] - 10.0) <= 0.3
    nova = json.loads((tmp_path / "sabor_buka10" / "referenca.json").read_text(encoding="utf-8"))
    assert nova["govori"] == ref["govori"] and nova["recenice"] == ref["recenice"]
    assert "buka auta 10" in nova["izvor"] and nova["buka"]["buka"] == "sinteticka"
    assert mi.ref_rijeci(nova) == mi.ref_rijeci(ref)
    y = mb.citaj_wav(tmp_path / "sabor_buka10" / "govor.wav")
    assert len(y) == len(x)
    # buka ide i kroz stanke između govora (kao u autu)
    s0 = ref["snimke"][0]["e"]
    assert np.abs(y[int((s0 + 0.05) * mb.SR):int((s0 + 0.15) * mb.SR)]).max() > 1e-3


# --- CI -----------------------------------------------------------------------------------------------------

def test_workflow_buka():
    import yaml
    w = yaml.safe_load((ROOT / ".github" / "workflows" / "isjecci.yml").read_text(encoding="utf-8"))
    ulazi = w[True]["workflow_dispatch"]["inputs"]
    assert ulazi["buka"]["default"] == ""
    koraci = w["jobs"]["mjeri"]["steps"]
    imena = [k.get("name", "") for k in koraci]
    i_prez, i_buka, i_mjeri = (imena.index(x) for x in ("DEMAND TCAR (Zenodo, do 4 pokušaja)",
                                                         "Ista snimka s bukom auta (M23.1)",
                                                         "transcribe.py + analyze.py + isjecci.py predlozi"))
    assert i_prez < i_buka < i_mjeri
    assert "make_buka_auta.py napravi" in koraci[i_buka]["run"] and "--izvor demand_izvor" in koraci[i_buka]["run"]
    assert "GITHUB_ENV" in koraci[i_buka]["run"]                 # rad se zove <rad>_buka<dB>
    usp = koraci[imena.index("Usporedba s tišinom (M23.1)")]
    assert "usporedi" in usp["run"] and "isjecci_sabor/paket_sabor.json.gz" in usp["run"]
    assert any("demand-tcar-16k-v1" == (k.get("with") or {}).get("key") for k in koraci)


# --- pravi paket: Sabor u buci auta 10 dB (isjecci.yml, run 50485913093) ---------------------------------------

BUKA = TESTS / "fixtures" / "isjecci_sabor_buka"


@pytest.fixture(scope="module")
def buka10(tmp_path_factory):
    (r,) = mi.uvoz(BUKA / "paket_sabor_buka10.json.gz", tmp_path_factory.mktemp("buka10"))
    return r


@pytest.fixture(scope="module")
def usporedba(buka10):
    return mi.usporedi(buka10, TISINA, **TIHO)


def test_paket_buke_i_licenca(buka10):
    ref = json.loads((buka10 / "referenca.json").read_text(encoding="utf-8"))
    assert buka10.name == "sabor_buka10" and "ParlaSpeech-HR" in ref["izvor"] and len(ref["govori"]) == 26
    assert ref["buka"]["buka"] == "demand" and ref["buka"]["snr_govorni_pojas_db"] == 10.0
    tr = json.loads((buka10 / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert tr["obrada"]["motor"] == "parakeet"
    izvor = (BUKA / "IZVOR.md").read_text(encoding="utf-8")
    assert "CC BY-SA 4.0" in izvor and "DEMAND TCAR" in izvor and "50485913093" in izvor


def test_rijeci_u_buci_tek_malo_gore(usporedba):
    """Cijela snimka: WER po govorima 10,8 → 13,4 %, poravnato 96 → 95 % — tekst u buci gotovo kao u tišini."""
    t, b = usporedba["tisina_rijeci"], usporedba["buka_rijeci"]
    assert t["wer_po_govorima"] == 0.108 and b["wer_po_govorima"] == 0.134
    assert t["poravnato"] >= 0.95 and b["poravnato"] >= 0.94


def test_lazne_tocke_u_buci(usporedba):
    """Glavni razred: u buci kraj rečenice usred rečenice reference 11 → 37 („I to je po meni. Jedan od …”)."""
    t, b = usporedba["tisina_rijeci"]["tocke"], usporedba["buka_rijeci"]["tocke"]
    assert t == {"tocnih": 90, "laznih": 11, "propustenih": 54}
    assert b == {"tocnih": 103, "laznih": 37, "propustenih": 35}
    assert b["laznih"] >= 3 * t["laznih"]


def test_pravila_u_buci_prema_tisini(usporedba):
    """Bez tema 4 → 3 / 10, s temama iz reference 9 → 6 / 10 (cilj ≥ 5 i dalje, ali s 3 manje). Od 0.99.77
    (M23.4b3a: točka iza prijedloga ili veznika nije kraj rečenice) bez tema u buci 4 / 10; od 0.99.78 (M23.4b3c:
    tema je tvrda granica) s temama u buci 7 / 10 — nijedan prijedlog više ne ide preko teme."""
    V = usporedba["varijante"]
    assert (V["bez_tema"]["tisina"]["objavljivo"], V["bez_tema"]["buka"]["objavljivo"]) == (4, 4)
    assert (V["s_temama"]["tisina"]["objavljivo"], V["s_temama"]["buka"]["objavljivo"]) == (9, 7)
    s = V["s_temama"]["buka"]["po_pravilu"]
    assert (s["pocetak"], s["kraj"], s["teme"]) == (2, 1, 0)
    st = V["s_temama"]["statusi"]
    assert st["isti"] >= 2 and sum(st.values()) >= 10


def test_zasto_su_se_pomaknuli(usporedba):
    """S temama: početak 48 riječi kasnije na lažnoj točki („po meni. Jedan”), kraj na krivo čutom kraju
    rečenice („istu ulicu vađenu.” za „istu agendu kao i mi.”) i „Ma...” sa stankom 1,6 s ispred „Imali smo
    prilike”. Isječak preko granice govora (do 0.99.77 tema je bila samo blaga kazna u ocjeni) od 0.99.78 (M23.4b3c,
    tema je tvrda granica) više nije predložen."""
    pp = usporedba["varijante"]["s_temama"]["parovi"]
    (p48,) = [p for p in pp if p.get("pomak") == [48, 7]]
    assert "interpunkcija" in p48["razlozi"] and p48["pogreske_buka"] == ["pocetak"] and p48["objavljivo_tisina"]
    (kraj,) = [p for p in pp if p.get("pogreske_buka") == ["kraj"]]
    assert kraj["razlozi"] == ["ispustena"]
    assert not any("teme" in (p.get("pogreske_buka") or []) for p in pp)
    assert any(p["status"] == "novi" and p["pogreske_buka"] == ["pocetak"] for p in pp)
    t = mi.tablica_usporedbe(usporedba)
    assert "| WER po govorima (Levenshtein) | 10,8 % | 13,4 % |" in t
    assert "| **objavljivo po pravilima, s temama iz reference** | 9 / 10 | **7 / 10** |" in t
