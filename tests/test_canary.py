"""Canary-1B-v2 int8 po kanalu kao datoteke izdanja (M21.2c1): popis i kontrolne sume, preuzimanje (lažno i preko
lokalnog HTTP-a), učitavanje onnx-asr iz mape, doctor.py --preuzmi canary, pomoćne naredbe CI izdanja."""
import hashlib
import http.server
import io
import json
import os
import re
import subprocess
import sys
import threading
import types
from pathlib import Path

import numpy as np
import pytest

KORIJEN = Path(__file__).resolve().parents[1]
SCRIPTS = KORIJEN / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(KORIJEN / "tests"))
import canary  # noqa: E402

TIHO = dict(ispis=lambda *a, **k: None)
DATOTEKE = {"config.json": b'{"model_type": "nemo-conformer-aed"}', "vocab.txt": b"<unk> 0\n",
            "encoder-model.int8pc.onnx": b"koder" * 50, "encoder-model.int8pc.onnx.data": b"\x01" * 4000,
            "decoder-model.int8pc.onnx": b"dekoder" * 20, "decoder-model.int8pc.onnx.data": b"\x02" * 900}


def _popis(datoteke=DATOTEKE, krivo=()):
    return "".join(f"{('0' * 64) if ime in krivo else hashlib.sha256(b).hexdigest()}  {ime}\n"
                   for ime, b in sorted(datoteke.items()))


def _lazno(datoteke=DATOTEKE, popis=None, krivo=()):
    """→ (otvori, skini, traženo): izdanje u memoriji."""
    trazeno = []
    popis = (popis if popis is not None else _popis(datoteke, krivo)).encode()
    extra = {canary.POPIS: popis, "README.md": b"# Canary", "LICENSE": b"CC BY 4.0"}

    def otvori(url, timeout=60):
        trazeno.append(url)
        ime = url.rsplit("/", 1)[1]
        if ime in extra:
            return io.BytesIO(extra[ime])
        raise OSError(f"nema {ime}")

    def skini(url, dest, ispis=print):
        trazeno.append(url)
        Path(dest).write_bytes(datoteke[url.rsplit("/", 1)[1]])
    return otvori, skini, trazeno


# M21.2c1b: suma popisa objavljenog izdanja je upisana; lažna izdanja ovih testova imaju svoj popis
PRAVA_SUMA_POPISA = canary.POPIS_SHA256
PRAVI_POPIS = KORIJEN / "tests" / "fixtures" / "canary" / "SHA256SUMS"


@pytest.fixture(autouse=True)
def lazni_popis_bez_upisane_sume(monkeypatch):
    monkeypatch.setattr(canary, "POPIS_SHA256", None)


@pytest.fixture
def mnogo_mjesta():
    return lambda m: 1e9


# --- popis ------------------------------------------------------------------------------------------------------

def test_citaj_popis():
    p = canary.citaj_popis(_popis() + "\n")
    assert set(p) == set(DATOTEKE) and all(re.fullmatch(r"[0-9a-f]{64}", s) for s in p.values())
    # `sha256sum -b` zvjezdica
    assert canary.citaj_popis(_popis().replace("  ", " *")) == p


@pytest.mark.parametrize("pokvari", [
    lambda t: t.replace("  vocab.txt", "  ../vocab.txt"),
    lambda t: t.replace("  config.json", "  mapa/config.json"),
    lambda t: t.replace("  config.json", "  .config.json"),
    lambda t: "\n".join(r for r in t.splitlines() if "decoder-model.int8pc.onnx " not in r + " "),
    lambda t: t + "abc  x.txt\n",
    lambda t: t + "samo-jedno\n",
])
def test_citaj_popis_odbija(pokvari):
    with pytest.raises(canary.Greska):
        canary.citaj_popis(pokvari(_popis()))


# --- preuzimanje ------------------------------------------------------------------------------------------------

def test_ensure_model_skine_sve_i_popis_zadnji(tmp_path, mnogo_mjesta):
    otvori, skini, trazeno = _lazno()
    redom = []

    def skini_i_zapamti(url, dest, ispis=print):
        redom.append((url.rsplit("/", 1)[1], (canary.mapa_modela(tmp_path) / canary.POPIS).exists()))
        skini(url, dest, ispis)
    assert not canary.ima_model(tmp_path) and not canary.stanje(tmp_path)[0]
    m = canary.ensure_model(tmp_path, skini=skini_i_zapamti, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    assert m == tmp_path / canary.IZDANJE
    assert {i for i, _ in redom} == set(DATOTEKE) and not any(p for _, p in redom)   # popis tek na kraju
    for ime, b in DATOTEKE.items():
        assert (m / ime).read_bytes() == b
    assert canary.ima_model(tmp_path) and canary.popis_na_disku(tmp_path) == canary.citaj_popis(_popis())
    assert (m / "LICENSE").read_bytes() == b"CC BY 4.0" and (m / "README.md").exists()
    lic = (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert "CC BY 4.0" in lic and "nvidia/canary-1b-v2" in lic and canary.IZDANJE in lic
    assert not list(m.glob("*.skinuto"))
    ok, poruka = canary.stanje(tmp_path)
    assert ok and "MB" in poruka
    assert canary.velicina(tmp_path) == sum(len(b) for b in DATOTEKE.values())
    trazeno.clear()
    assert canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO) == m
    assert trazeno == []                                     # drugi put ništa


def test_ensure_model_kriva_suma(tmp_path, mnogo_mjesta):
    otvori, skini, _ = _lazno(krivo=("encoder-model.int8pc.onnx.data",))
    with pytest.raises(canary.Greska, match="kontrolna suma"):
        canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    m = canary.mapa_modela(tmp_path)
    assert not canary.ima_model(tmp_path) and not (m / canary.POPIS).exists()
    assert not (m / "encoder-model.int8pc.onnx.data").exists() and not list(m.glob("*.skinuto"))


def test_ensure_model_nastavi_samo_sto_fali(tmp_path, mnogo_mjesta):
    """Prekinut posao: ispravne datoteke ostaju, kriva / nepotpuna se skine ponovo."""
    m = canary.mapa_modela(tmp_path)
    m.mkdir(parents=True)
    (m / "encoder-model.int8pc.onnx.data").write_bytes(DATOTEKE["encoder-model.int8pc.onnx.data"])
    (m / "decoder-model.int8pc.onnx.data").write_bytes(b"krnje")
    otvori, skini, trazeno = _lazno()
    canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    skinuto = {u.rsplit("/", 1)[1] for u in trazeno if not u.endswith((canary.POPIS, "README.md", "LICENSE"))}
    assert skinuto == set(DATOTEKE) - {"encoder-model.int8pc.onnx.data"}
    assert (m / "decoder-model.int8pc.onnx.data").read_bytes() == DATOTEKE["decoder-model.int8pc.onnx.data"]


def test_ensure_model_upisana_suma_popisa(tmp_path, monkeypatch, mnogo_mjesta):
    otvori, skini, trazeno = _lazno()
    monkeypatch.setattr(canary, "POPIS_SHA256", "1" * 64)
    with pytest.raises(canary.Greska, match="nije onaj"):
        canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    assert len(trazeno) == 1                                 # ništa veliko nije skinuto
    monkeypatch.setattr(canary, "POPIS_SHA256", hashlib.sha256(_popis().encode()).hexdigest())
    canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    assert canary.ima_model(tmp_path)


def test_ensure_model_bez_interneta(tmp_path, mnogo_mjesta):
    def otvori(url, timeout=60):
        raise OSError("nema mreže")
    with pytest.raises(canary.Greska, match="Provjeri internet"):
        canary.ensure_model(tmp_path, otvori=otvori, skini=None, slobodno=mnogo_mjesta, **TIHO)

    otvori2, _, _ = _lazno()

    def skini(url, dest, ispis=print):
        raise OSError("prekid")
    with pytest.raises(canary.Greska, match="ista naredba nastavlja"):
        canary.ensure_model(tmp_path, otvori=otvori2, skini=skini, slobodno=mnogo_mjesta, **TIHO)
    assert not canary.ima_model(tmp_path)


def test_ensure_model_malo_mjesta(tmp_path):
    otvori, skini, trazeno = _lazno()
    with pytest.raises(canary.Greska, match="oslobodi mjesta"):
        canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=lambda m: 500.0, **TIHO)
    assert len(trazeno) == 1
    # nepoznato slobodno mjesto (None) ne smeta
    canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=lambda m: None, **TIHO)
    assert canary.ima_model(tmp_path)


def test_slobodno_mb_nepostojeca_mapa(tmp_path):
    assert canary.slobodno_mb(tmp_path / "a" / "b" / "c") > 0


def test_stanje_bez_popisa_nije_gotovo(tmp_path):
    """Sve datoteke tu, a popis ne (prekid prije kraja) → nije preuzet; pokvaren popis isto."""
    m = canary.mapa_modela(tmp_path)
    m.mkdir(parents=True)
    for ime, b in DATOTEKE.items():
        (m / ime).write_bytes(b)
    assert not canary.ima_model(tmp_path)
    (m / canary.POPIS).write_text("pokvareno", encoding="utf-8")
    assert not canary.ima_model(tmp_path) and "--preuzmi canary" in canary.stanje(tmp_path)[1]
    (m / canary.POPIS).write_text(_popis(), encoding="utf-8")
    assert canary.ima_model(tmp_path)
    (m / "vocab.txt").unlink()
    assert not canary.ima_model(tmp_path)


def test_preuzimanje_preko_http(tmp_path, mnogo_mjesta):
    """Pravo skidanje s lokalnog poslužitelja (isti `_skini` kao poluglas), cijelo izdanje."""
    izvor = tmp_path / "izdanje"
    izvor.mkdir()
    for ime, b in DATOTEKE.items():
        (izvor / ime).write_bytes(b)
    (izvor / canary.POPIS).write_text(_popis(), encoding="utf-8")
    (izvor / "LICENSE").write_text("CC BY 4.0", encoding="utf-8")

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(izvor), **k)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        m = canary.ensure_model(tmp_path / "modeli", url=url, slobodno=mnogo_mjesta, **TIHO)
    finally:
        srv.shutdown()
    assert canary.ima_model(tmp_path / "modeli")
    assert all((m / ime).read_bytes() == b for ime, b in DATOTEKE.items())
    assert (m / "LICENSE").read_text(encoding="utf-8") == "CC BY 4.0" and not (m / "README.md").exists()


# --- učitavanje -------------------------------------------------------------------------------------------------

def test_ucitaj_onnx_asr_iz_mape(tmp_path, monkeypatch):
    m = tmp_path / "mapa"
    m.mkdir()
    for ime, b in DATOTEKE.items():
        (m / ime).write_bytes(b)
    poziv = []

    class Asr:
        def recognize(self, x, sample_rate, language):
            assert sample_rate == canary.SR and language == "hr" and x.dtype == np.float32
            return "  Dobar dan.  "

    def load_model(ime, path=None, quantization=None, sess_options=None, providers=None):
        poziv.append((ime, Path(path), quantization, sess_options.intra_op_num_threads, providers))
        return Asr()
    monkeypatch.setitem(sys.modules, "onnx_asr", types.SimpleNamespace(load_model=load_model))
    f = canary.ucitaj(m, niti=3)
    assert f(np.zeros(canary.SR, np.float64)) == "Dobar dan."
    assert f(np.zeros(100, np.float32)) == ""                 # prekratko: bez poziva modela
    assert poziv == [("nemo-canary-1b-v2", m, "int8pc", 3, ["CPUExecutionProvider"])]


def test_ucitaj_bez_modela(tmp_path):
    with pytest.raises(canary.Greska, match="--preuzmi canary"):
        canary.ucitaj(tmp_path / "nema", niti=1)


def test_onnx_asr_nade_datoteke_izdanja(tmp_path):
    """Imena datoteka izdanja = ono što onnx-asr traži za Canary uz kvantizaciju `int8pc` (po jedna)."""
    pytest.importorskip("onnx_asr")
    from onnx_asr.models.nemo import NemoConformerAED
    for ime, b in DATOTEKE.items():
        (tmp_path / ime).write_bytes(b)
    for kljuc, obrazac in NemoConformerAED._get_model_files(canary.KVANT).items():
        assert len(list(tmp_path.glob(obrazac))) == 1, (kljuc, obrazac)


# --- doctor.py --------------------------------------------------------------------------------------------------

def test_doctor_preuzmi_canary(monkeypatch, tmp_path):
    import doctor
    assert "canary" in doctor.PREUZIMANJA
    poruke = []
    monkeypatch.setattr(canary, "ensure_model", lambda ispis=print: tmp_path)
    monkeypatch.setattr(canary, "stanje", lambda: (True, "Canary-1B-v2 int8 1372 MB"))
    assert doctor.preuzmi("canary", ispis=poruke.append) == 0
    assert any("Canary-1B-v2" in m for m in poruke) and any(str(tmp_path) in m for m in poruke)

    def pukne(ispis=print):
        raise canary.Greska("nema mreže")
    monkeypatch.setattr(canary, "ensure_model", pukne)
    assert doctor.preuzmi("canary", ispis=poruke.append) == 1 and "nema mreže" in poruke[-1]


def test_cli_stanje(tmp_path):
    env = dict(os.environ, SHOFE_MODELI=str(tmp_path), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "canary.py")], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    assert r.returncode == 0 and "[--] canary" in r.stdout and "--preuzmi canary" in r.stdout


def test_cli_bez_modela(tmp_path):
    env = dict(os.environ, SHOFE_MODELI=str(tmp_path), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "canary.py"), str(tmp_path / "x.wav")], capture_output=True,
                       text=True, encoding="utf-8", env=env)
    assert r.returncode == 1 and "[!!] canary" in r.stdout


# --- CI izdanje (tests/canary_izdanje.py, .github/workflows/canary_izdanje.yml) ---------------------------------

import canary_izdanje as ci  # noqa: E402

M21_2B = KORIJEN / "tests" / "fixtures" / "treci_auto" / "m21_2b" / "canary_int8pc_mijes_buka.json"
SKUP = KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m21_1b3" / "skup_buka.json"
WF = KORIJEN / ".github" / "workflows" / "canary_izdanje.yml"


def test_revizija_ista_kao_m21_2b():
    assert json.loads(M21_2B.read_text(encoding="utf-8"))["kvantizacija"]["revizija"] == ci.REVIZIJA


def test_slaganje():
    assert ci.slaganje("Dobar dan, Marko.", "dobar dan marko") == 1.0
    assert ci.slaganje("", "") == 1.0
    assert 0.7 < ci.slaganje("jedan dva tri četiri pet", "jedan dva tri četiri šest") < 0.9
    assert ci.slaganje("jedan", "") == 0.0


def _mjeri_kao(tekstovi):
    def mjeri(skup, korijen, model, prepoznaj=None, ispis=print, zvuk="filtar", **k):
        assert model == "canary-int8pc" and zvuk == "mijes" and prepoznaj is not None
        return {"model": model, "zvuk": zvuk, "s_po_minuti": 12.0, "ucitavanje_s": 3.0, "minuta_zvuka": 9.4,
                "reelovi": {i: {"tekst": t} for i, t in tekstovi.items()}}
    return mjeri


def test_provjeri_isti_tekst_prolazi(monkeypatch):
    import treci_auto as ta
    stari = json.loads(M21_2B.read_text(encoding="utf-8"))
    skup = json.loads(SKUP.read_text(encoding="utf-8"))
    monkeypatch.setattr(ta, "mjeri", _mjeri_kao({i: r["tekst"] for i, r in stari["reelovi"].items()}))
    ok, rez = ci.provjeri("izdanje", skup, "buka", stari, prepoznaj=lambda x: "")
    assert ok and rez["slaganje"] == 1.0 and rez["razlozi"] == []
    assert rez["oba_krivo"] == rez["m21_2b"]["oba_krivo"] and rez["oba_krivo"]["udio"] >= 0.30
    md = ci.tablica(rez)
    assert "**prolazi**" in md and "100.0 %" in md and "63 / 193" in md


def test_provjeri_drukciji_tekst_ne_prolazi(monkeypatch):
    """Drugi tekst (npr. pokvarena kvantizacija: prazno / „O, o, o” kao int8 po tenzoru u M21.1a) → izlaz 1."""
    import treci_auto as ta
    stari = json.loads(M21_2B.read_text(encoding="utf-8"))
    skup = json.loads(SKUP.read_text(encoding="utf-8"))
    monkeypatch.setattr(ta, "mjeri", _mjeri_kao({i: "O, o, o." for i in stari["reelovi"]}))
    ok, rez = ci.provjeri("izdanje", skup, "buka", stari, prepoznaj=lambda x: "")
    assert not ok and any("prag" in r for r in rez["razlozi"]) and any("slaže" in r for r in rez["razlozi"])
    assert "ne prolazi" in ci.tablica(rez)
    # malo drukčiji tekst (jedna riječ po reelu) prolazi: drugi procesor smije promijeniti pokoju riječ
    malo = {i: r["tekst"].replace(" je ", " su ", 1) for i, r in stari["reelovi"].items()}
    monkeypatch.setattr(ta, "mjeri", _mjeri_kao(malo))
    ok, rez = ci.provjeri("izdanje", skup, "buka", stari, prepoznaj=lambda x: "")
    assert ok and 0.99 < rez["slaganje"] < 1.0


def test_datoteke_popis_i_readme(tmp_path):
    for ime, b in DATOTEKE.items():
        (tmp_path / ime).write_bytes(b)
    (tmp_path / "kvantizacija.json").write_text(json.dumps({"revizija": ci.REVIZIJA, "dijelovi": {}}),
                                                encoding="utf-8")
    provjera = {"oba_krivo": {"treci_tocno": 63, "rijeci": 193, "udio": 0.326}, "wer": {"treći": 0.126},
                "slaganje": 0.998}
    sume = ci.datoteke(tmp_path, provjera)
    assert set(sume) == set(DATOTEKE)                       # kvantizacija.json / README nisu model
    tekst = (tmp_path / canary.POPIS).read_text(encoding="utf-8")
    assert tekst == _popis() and canary.citaj_popis(tekst) == sume
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    for s in ("CC BY 4.0", "nvidia/canary-1b-v2", "istupakov/canary-1b-v2-onnx", ci.REVIZIJA, "63 / 193",
              canary.IZDANJE, "SHA256SUMS"):
        assert s in readme, s
    # drugi put (README / SHA256SUMS već tu) isti popis
    assert ci.datoteke(tmp_path, provjera) == sume


def test_datoteke_odbija_nepotpuno(tmp_path):
    (tmp_path / "vocab.txt").write_text("x", encoding="utf-8")
    (tmp_path / "kvantizacija.json").write_text("{}", encoding="utf-8")
    with pytest.raises(canary.Greska):
        ci.datoteke(tmp_path, {})


def test_workflow_izdanja():
    t = WF.read_text(encoding="utf-8")
    assert "TAG: canary-int8pc-v1" in t and canary.IZDANJE == "canary-int8pc-v1"
    assert "canary_izdanje.py kvantiziraj" in t and "canary_izdanje.py provjeri" in t
    assert "--usporedi tests/fixtures/treci_auto/m21_2b/canary_int8pc_mijes_buka.json" in t
    assert "skup_buka.json\" buka" in t
    # objava samo s main, ne na PR-u; SHA256SUMS posljednji
    objava = t[t.index("- name: Objava"):]
    assert "github.event_name != 'pull_request' && github.ref == 'refs/heads/main'" in objava
    assert objava.index("--clobber SHA256SUMS") > objava.index("$(awk '{print $2}' SHA256SUMS) README.md LICENSE")
    # provjera prije datoteka i objave (pad provjere = ništa se ne objavi)
    assert t.index("canary_izdanje.py provjeri") < t.index("canary_izdanje.py datoteke") < t.index("- name: Objava")
    assert "licenses/by/4.0" in t


def test_kvantiziraj_zakucana_revizija(tmp_path, monkeypatch):
    """Izdanje: fp32 iz zakucane revizije (ne trenutne), kvantizira se koder i dekoder, revizija u zapisu."""
    import treci_auto as ta
    hf = types.ModuleType("huggingface_hub")
    poziv = {}

    def snapshot_download(repo, allow_patterns=None, local_dir=None, revision=None):
        poziv.update(repo=repo, local_dir=Path(local_dir), revision=revision, obrasci=allow_patterns)
    hf.snapshot_download = snapshot_download
    monkeypatch.setitem(sys.modules, "huggingface_hub", hf)
    fp32, rev = ci.skini_fp32(tmp_path / "m")
    assert poziv["repo"] == ta.CANARY_REPO and poziv["revision"] == ci.REVIZIJA == rev
    assert poziv["local_dir"] == fp32 == tmp_path / "m" / "canary-fp32"
    assert "encoder-model.onnx*" in poziv["obrasci"] and "vocab.txt" in poziv["obrasci"]

    dijelovi = []

    def kvant(f, cilj, d, ispis=print):
        dijelovi.append(tuple(d))
        Path(cilj).mkdir(parents=True, exist_ok=True)
        return {"encoder": {"nacin": "int8 po kanalu"}, "decoder": {"nacin": "int8 po kanalu"}}
    monkeypatch.setattr(ta, "kvantiziraj_canary", kvant)
    info = ci.kvantiziraj(tmp_path / "izdanje", skini=lambda mapa: (tmp_path / "fp32", ci.REVIZIJA), **TIHO)
    assert dijelovi == [("encoder", "decoder")] and info["revizija"] == ci.REVIZIJA
    assert json.loads((tmp_path / "izdanje" / "kvantizacija.json").read_text(encoding="utf-8")) == info


def test_provjeri_naredba_pise_u_novu_mapu(tmp_path, monkeypatch):
    """PR #284, prvi pokret: `--json p/provjera.json` u mapi koje još nema pukao je nakon cijele provjere."""
    stari = json.loads(M21_2B.read_text(encoding="utf-8"))
    monkeypatch.setattr(ci, "provjeri", lambda izlaz, skup, korijen, usporedi, niti=4: (False, {
        "prolazi": False, "razlozi": ["x"], "slaganje": 0.5, "po_reelu": {"a": 0.5}, "s_po_minuti": 1,
        "ucitavanje_s": 1, "wer": {"treći": 0.1, "whisper": 0.2, "Parakeet": 0.2},
        "oba_krivo": {"treci_tocno": 1, "rijeci": 2, "udio": 0.5},
        "m21_2b": {"oba_krivo": {"treci_tocno": 1, "rijeci": 2, "udio": 0.5}, "s_po_minuti": stari["s_po_minuti"]}}))
    j, md = tmp_path / "p" / "provjera.json", tmp_path / "q" / "provjera.md"
    rc = ci.main(["provjeri", "izdanje", str(SKUP), "buka", "--usporedi", str(M21_2B), "--json", str(j),
                  "--md", str(md)])
    assert rc == 1 and json.loads(j.read_text(encoding="utf-8"))["slaganje"] == 0.5
    assert "ne prolazi" in md.read_text(encoding="utf-8")


# --- M21.2c1b: objavljeno izdanje -------------------------------------------------------------------------------

def test_upisana_suma_popisa_objavljenog_izdanja():
    """Suma u canary.py = popis izdanja canary-int8pc-v1 (run 50247545985, kopija u fixtures) i popis je potpun."""
    sirovo = PRAVI_POPIS.read_bytes()
    assert b"\r" not in sirovo, "git je pretvorio kraj retka (Windows) — .gitattributes: SHA256SUMS -text"
    assert "tests/fixtures/canary/SHA256SUMS -text" in (KORIJEN / ".gitattributes").read_text(encoding="utf-8")
    assert re.fullmatch(r"[0-9a-f]{64}", PRAVA_SUMA_POPISA)
    assert hashlib.sha256(sirovo).hexdigest() == PRAVA_SUMA_POPISA
    popis = canary.citaj_popis(sirovo.decode("utf-8"))
    assert set(canary.NUZNE) <= set(popis)
    assert set(popis) == set(DATOTEKE)          # iste datoteke kao lažno izdanje testova


def test_po_zadanom_samo_objavljeni_popis(tmp_path, monkeypatch, mnogo_mjesta):
    """S upisanom sumom: tuđi / promijenjen popis se odbije prije skidanja; pravi prođe do skidanja datoteka."""
    monkeypatch.setattr(canary, "POPIS_SHA256", PRAVA_SUMA_POPISA)
    otvori, skini, trazeno = _lazno()
    with pytest.raises(canary.Greska, match="nije onaj"):
        canary.ensure_model(tmp_path, skini=skini, otvori=otvori, slobodno=mnogo_mjesta, **TIHO)
    assert len(trazeno) == 1

    def otvori_pravi(url, timeout=60):
        assert url.endswith("/" + canary.POPIS)
        return io.BytesIO(PRAVI_POPIS.read_bytes())
    skinuto = []

    def skini_stani(url, dest, ispis=print):
        skinuto.append(url.rsplit("/", 1)[1])
        raise OSError("test: stani")
    with pytest.raises(canary.Greska, match="ne mogu skinuti"):
        canary.ensure_model(tmp_path, skini=skini_stani, otvori=otvori_pravi, slobodno=mnogo_mjesta, **TIHO)
    assert skinuto and skinuto[0] in DATOTEKE
    assert not (canary.mapa_modela(tmp_path) / canary.POPIS).exists()


def test_mjerenje_ima_ram_i_procesor():
    mj = canary.mjerenje(1.23, 30.0, 3.0, 4, "dobar dan")
    assert mj["s_po_minuti"] == 10.0 and mj["ucitavanje_s"] == 1.2 and mj["niti"] == 4
    assert mj["sustav"] == sys.platform and mj["tekst"] == "dobar dan"
    assert {"vrh_ram_mb", "procesor", "vnni", "jezgri"} <= set(mj)
    assert mj["vrh_ram_mb"] is None or mj["vrh_ram_mb"] > 10


def test_cli_mjeri_zapisuje_ram(tmp_path, monkeypatch, capsys):
    import wave
    put = tmp_path / "x.wav"
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(canary.SR)
        w.writeframes(np.zeros(canary.SR * 2, np.int16).tobytes())
    monkeypatch.setattr(canary, "ucitaj", lambda mapa=None, niti=None: (lambda x: "proba"))
    monkeypatch.setattr(canary, "_citaj_zvuk", lambda p: np.zeros(canary.SR * 2, np.float32))
    izlaz = tmp_path / "nova" / "m.json"
    assert canary.main([str(put), "--mjeri", str(izlaz), "--niti", "2"]) == 0
    mj = json.loads(izlaz.read_text(encoding="utf-8"))
    assert mj["tekst"] == "proba" and mj["niti"] == 2 and "vrh_ram_mb" in mj and "procesor" in mj
    assert "vrh RAM-a" in capsys.readouterr().err
