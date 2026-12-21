"""M25.3: prvo pokretanje — skidanje modela koje se nastavlja (skidanje.py, modeli.py) i mjerenje prvog videa
(tests/prvo_pokretanje.py, prvo_pokretanje.yml). HuggingFace glumi mali lokalni poslužitelj (Range, prekid)."""
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path[:0] = [str(SCRIPTS), str(ROOT / "tests")]
import modeli  # noqa: E402
import skidanje  # noqa: E402

REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
MODEL = os.urandom(3 << 20)
DATOTEKE = {"config.json": b"{}", "tokenizer.json": b"[1]", "vocabulary.json": b"[2]", "model.bin": MODEL,
            "README.md": b"ne treba"}


class HF(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        s = self.server
        rng = self.headers.get("Range")
        s.pozivi.append((self.path, rng))
        if s.odbij and s.odbij[0][0] in self.path:      # HTTP 429 s ovim zaglavljem
            self.send_response(429)
            for k, v in s.odbij.pop(0)[1].items():
                self.send_header(k, v)
            self.end_headers()
            return
        if self.path.startswith("/api/models/"):
            if "/revision/nema" in self.path:
                self.send_response(404)
                self.send_header("X-Error-Code", "RevisionNotFound")
                self.end_headers()
                return
            t = json.dumps(s.api or {"sha": "abc123", "siblings": [
                {"rfilename": k, "size": len(v), **({"lfs": {"size": len(v), "sha256": s.suma or
                                                              hashlib.sha256(v).hexdigest()}} if k == "model.bin" else {})}
                for k, v in DATOTEKE.items()]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(t)
            return
        if "/resolve/" in self.path:         # kao HuggingFace: preusmjeri na CDN
            self.send_response(302)
            self.send_header("Location", "/cdn/" + self.path.rsplit("/", 1)[1])
            self.end_headers()
            return
        d = DATOTEKE[self.path.rsplit("/", 1)[1]]
        od = int(rng[6:].split("-")[0]) if rng and s.range else 0
        self.send_response(206 if od else 200)
        self.send_header("Content-Length", str(len(d) - od))
        self.end_headers()
        d = d[od:]
        if s.prekini and len(d) > s.prekini[0]:
            self.wfile.write(d[:s.prekini.pop(0)])
            self.wfile.flush()
            self.close_connection = True
            return
        self.wfile.write(d)


@pytest.fixture
def hf(monkeypatch):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HF)
    s.pozivi, s.prekini, s.range, s.api, s.suma = [], [], True, None, None
    s.odbij = []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    s.url = f"http://127.0.0.1:{s.server_address[1]}"
    monkeypatch.setenv("HF_ENDPOINT", s.url)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield s
    s.shutdown()


@pytest.fixture
def poruke():
    p = []
    return p, lambda *a, **k: p.append(" ".join(map(str, a)))


BEZ_CEKANJA = {"spavaj": lambda s: None}


def test_skini_cijeli_model(hf, tmp_path, poruke):
    p, ispis = poruke
    assert skidanje.skini(REPO, None, tmp_path / "m", modeli.WHISPER_UZORCI, ispis=ispis) == "abc123"
    assert (tmp_path / "m" / "model.bin").read_bytes() == MODEL
    assert sorted(x.name for x in (tmp_path / "m").iterdir()) == ["config.json", "model.bin", "tokenizer.json",
                                                                  "vocabulary.json"]
    assert any("100 %" in x for x in p)
    # sve iz iste verzije: resolve po commitu, ne po „main”
    assert all("/resolve/abc123/" in x for x, _ in hf.pozivi if "/resolve/" in x)


def test_prekid_veze_nastavlja_u_istom_pokretanju(hf, tmp_path, poruke):
    p, ispis = poruke
    hf.prekini = [1 << 20, 1 << 20]
    skidanje.skini(REPO, None, tmp_path, ["model.bin"], ispis=ispis, **BEZ_CEKANJA)
    assert (tmp_path / "model.bin").read_bytes() == MODEL
    assert [r for x, r in hf.pozivi if x.startswith("/cdn/")] == [None, "bytes=1048576-", "bytes=2097152-"]
    assert sum("Veza je pukla" in x for x in p) == 2


def test_429_ceka_koliko_huggingface_trazi(hf, tmp_path, poruke):
    """Previše zahtjeva s iste adrese (CI 21. 12. 2026.): čeka se koliko piše u zaglavlju, a ne odustaje za 9 s."""
    p, ispis = poruke
    cekao = []
    hf.odbij = [("/api/", {"RateLimit": '"api";r=0;t=55'}), ("/api/", {"Retry-After": "7"}),
                ("/resolve/", {"RateLimit": '"resolvers";r=0;t=9000'}), ("/resolve/", {})]
    skidanje.skini(REPO, None, tmp_path, ["model.bin"], ispis=ispis, spavaj=cekao.append)
    assert (tmp_path / "model.bin").read_bytes() == MODEL
    assert cekao == [56, 8, 301, 61]
    assert sum("HTTP 429" in x for x in p) == 4 and not any("Veza je pukla" in x for x in p)


def test_ubijen_proces_nastavlja_u_sljedecem(hf, tmp_path, poruke):
    """Rok naredbe istekne usred skidanja: sljedeće pokretanje skida samo ostatak (huggingface_hub kreće od nule)."""
    p, ispis = poruke
    suma = hashlib.sha256(MODEL).hexdigest()
    (tmp_path / f"model.bin.{suma[:12]}.dio").write_bytes(MODEL[:2_000_000])
    skidanje.skini(REPO, None, tmp_path, ["model.bin"], ispis=ispis)
    assert (tmp_path / "model.bin").read_bytes() == MODEL and "Nastavljam" in p[0]
    assert [r for x, r in hf.pozivi if x.startswith("/cdn/")] == ["bytes=2000000-"]
    hf.pozivi.clear()
    skidanje.skini(REPO, None, tmp_path, ["model.bin"], ispis=ispis)      # gotovo: ništa se ne skida
    assert len(hf.pozivi) == 1


def test_posluzitelj_bez_rangea_i_kriva_suma(hf, tmp_path, poruke):
    p, ispis = poruke
    hf.range = False
    suma = hashlib.sha256(MODEL).hexdigest()
    (tmp_path / f"model.bin.{suma[:12]}.dio").write_bytes(b"x" * 1000)
    skidanje.skini(REPO, None, tmp_path, ["model.bin"], ispis=ispis)
    assert (tmp_path / "model.bin").read_bytes() == MODEL
    hf.suma = "0" * 64
    with pytest.raises(skidanje.Greska, match="kontrolna suma"):
        skidanje.skini(REPO, None, tmp_path / "b", ["model.bin"], ispis=ispis)
    assert not [x for x in (tmp_path / "b").iterdir()]


def test_bez_mreze_i_nestala_verzija(hf, tmp_path, monkeypatch, poruke):
    p, ispis = poruke
    with pytest.raises(skidanje.RevisionNotFoundError) as e:
        skidanje.skini(REPO, "nema", tmp_path, ispis=ispis)
    import parakeet
    assert parakeet.nema_revizije(e.value)
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:9")
    with pytest.raises(skidanje.Greska, match="nema veze"):
        skidanje.skini(REPO, None, tmp_path, ispis=ispis, **BEZ_CEKANJA)
    monkeypatch.setattr(modeli, "_repo", lambda ime: REPO)      # pipeline u CI-ju nema faster-whisper
    monkeypatch.setattr(skidanje, "CEKAJ_S", 0)
    with pytest.raises(modeli.Greska) as e:
        modeli.whisper("large-v3-turbo", tmp_path, ispis=ispis)
    assert "Provjeri internet" in str(e.value) and "nastavlja gdje je stalo" in str(e.value)


def test_nepoznat_odgovor_ide_na_huggingface_hub(hf, tmp_path, monkeypatch, poruke):
    p, ispis = poruke
    hf.api = {"nesto": "novo"}
    pozvano = []
    import types
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(
        snapshot_download=lambda repo, **k: pozvano.append((repo, k["allow_patterns"]))))
    skidanje.skini_ili_hub(REPO, None, tmp_path, ["model.bin"], ispis=ispis)
    assert pozvano == [(REPO, ["model.bin"])] and "huggingface_hub" in p[0]


def test_tijek_javlja_rijetko_i_koliko_jos(poruke):
    p, ispis = poruke
    t = [0.0]
    tj = skidanje.Tijek(1_600_000_000, 0, ispis, sat=lambda: t[0])
    for _ in range(1600):
        t[0] += 0.2
        tj.dodaj(1_000_000)
    assert 9 <= len(p) <= 22 and "1,6 GB" in p[0] and "još ~" in p[0] and p[-1].strip().startswith("100 %")


def test_brava_drugi_ceka(tmp_path, poruke):
    p, ispis = poruke
    red = []

    def drugi():
        with skidanje.brava(tmp_path / "b", ispis, spavaj=lambda s: time.sleep(0.02)):
            red.append("drugi")
    with skidanje.brava(tmp_path / "b", ispis):
        th = threading.Thread(target=drugi)
        th.start()
        time.sleep(0.2)
        red.append("prvi")
    th.join(5)
    assert red == ["prvi", "drugi"] and sum("drugi proces" in x for x in p) == 1


def test_whisper_skine_jednom_i_provjeri_disk(hf, tmp_path, monkeypatch, poruke):
    p, ispis = poruke
    monkeypatch.setattr(modeli, "_repo", lambda ime: REPO)
    monkeypatch.setattr(modeli, "whisper_na_disku", lambda ime, d=None: (
        modeli.mapa_whispera(ime, d) if modeli.whisper_potpun(modeli.mapa_whispera(ime, d)) else None))
    with pytest.raises(modeli.Greska, match="Oslobodi mjesta"):
        modeli.whisper("large-v3-turbo", tmp_path, ispis=ispis, slobodno=lambda m: 900.0)
    m = modeli.whisper("large-v3-turbo", tmp_path, ispis=ispis)
    assert Path(m) == tmp_path / "whisper-large-v3-turbo" and modeli.whisper_potpun(m)
    assert "1,6 GB, samo jednom" in p[0] and "MIT" in (Path(m) / "LICENCA.txt").read_text(encoding="utf-8")
    assert not (tmp_path / "whisper-large-v3-turbo.dio").exists()
    n = len(hf.pozivi)
    assert modeli.whisper("large-v3-turbo", tmp_path, ispis=ispis) == m and len(hf.pozivi) == n
    assert modeli.whisper(str(tmp_path), ispis=ispis) == str(tmp_path)        # mapa ostaje mapa


def test_whisper_iz_stare_predmemorije(tmp_path, monkeypatch):
    """Tko je model skinuo prije 0.99.81 (predmemorija HuggingFacea), ne skida ga ponovno."""
    import types
    star = tmp_path / "snap"
    star.mkdir()
    for f in ("config.json", "model.bin", "tokenizer.json"):
        (star / f).write_text("x")
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(
        download_model=lambda ime, local_files_only: str(star)))
    assert modeli.whisper("tiny", tmp_path / "modeli") == str(star)
    (star / "model.bin").unlink()               # prekinuto skidanje: snimka postoji, modela nema
    assert modeli.whisper_na_disku("tiny", tmp_path / "modeli") is None


def test_transcribe_bez_mreze_bez_tracebacka(tmp_path):
    pytest.importorskip("faster_whisper")
    env = dict(os.environ, HF_ENDPOINT="http://127.0.0.1:9", SHOFE_MODELI=str(tmp_path / "modeli"),
               HF_HOME=str(tmp_path / "hf"), SHOFE_PODACI=str(tmp_path / "podaci"), NO_PROXY="127.0.0.1",
               no_proxy="127.0.0.1")
    klipovi = tmp_path / "klipovi"
    klipovi.mkdir()
    (klipovi / "a.mp4").write_bytes((ROOT / "tests" / "fixtures" / "klip2.mp4").read_bytes())
    proj = tmp_path / "projekt"
    subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(klipovi), "--out", str(proj)], check=True,
                   capture_output=True, env=env)
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "whisper"],
                       capture_output=True, env=env)
    t = (r.stdout + r.stderr).decode("utf-8")
    assert r.returncode == 1 and "Traceback" not in t and "GREŠKA: model whisper" in t and "1,6 GB" in t


def test_popis_i_preuzmi(tmp_path, monkeypatch, poruke):
    p, ispis = poruke
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path))
    skinuto = []
    lazni = [(i, mb, k, c, (lambda i=i: i in skinuto), (lambda i=i: skinuto.append(i)))
             for i, mb, k, c, _a, _b in modeli.POPIS]
    monkeypatch.setattr(modeli, "POPIS", lazni)
    ok, t = modeli.stanje()
    assert not ok and "prvi reel skida još ~1,7 GB" in t and "--preuzmi sve" in t
    assert modeli.preuzmi(samo_reel=True, ispis=ispis) == 0 and skinuto == ["whisper", "smijeh", "buka"]
    assert "za reel je sve na disku" in modeli.stanje()[1]
    assert modeli.preuzmi(ispis=ispis) == 0 and modeli.stanje()[0]

    def padne():
        raise modeli.Greska("nema veze")
    monkeypatch.setattr(modeli, "POPIS", [(*lazni[0][:4], lambda: False, padne), (*lazni[1][:4], lambda: False, lazni[1][5])])
    assert modeli.preuzmi(ispis=ispis) == 1 and "nije skinuto whisper" in p[-1] and skinuto[-1] == "smijeh"


def test_parakeet_zapise_stvarni_commit(tmp_path):
    import parakeet
    c = "a" * 40

    def skini(repo, revision, local_dir, allow_patterns):
        for f in parakeet.DATOTEKE_FP32:
            (Path(local_dir) / f).write_text("x")
        return c
    m = parakeet.ensure_model_fp32(tmp_path, ispis=lambda *a, **k: None, skini=skini)
    assert f"/tree/{c}" in (m / "LICENCA.txt").read_text(encoding="utf-8")
    assert parakeet._verzija(str(tmp_path), "main") == "main"      # huggingface_hub vrati mapu


# ---------------------------------------------------------------- mjerenje prvog videa (tests/prvo_pokretanje.py)
import prvo_pokretanje as pp  # noqa: E402


def _k(ime, **d):
    return {"korak": ime, "s": 1.0, "kod": 0, "mreza_mb": 0.0, "rast_mb": {}, "disk_mb": 0.0, "disk_vrh_mb": 0.0,
            "traceback": False, "krivi_znakovi": 0, "poruke": [], "zadnji": [], **d}


def test_greske_mjerenja():
    reel = {"scenarij": "reel", "video": ["reel_v1.mp4"], "koraci": [
        _k("transkripcija", mreza_mb=1646.0, rast_mb={"modeli": 1632.0}), _k("analiza", kod=1),
        _k("2. put: render", mreza_mb=33.0)]}       # promet stroja nije skidanje
    assert pp.greske(reel) == []
    reel["koraci"][2]["rast_mb"] = {"modeli": 23.0}
    reel["koraci"][0]["traceback"] = True
    assert len(pp.greske(reel)) == 2 and "NE RADI" in pp.tablica([reel])
    assert "nema gotovog videa" in pp.greske({"scenarij": "epizoda", "video": [], "koraci": []})
    prekid = {"scenarij": "prekid", "koraci": [
        _k("bez mreže: transkripcija", kod=1, poruke=["GREŠKA: model whisper"]),
        _k("prekinuta transkripcija", kod="prekinut", mreza_mb=600.0),
        _k("ponovno", mreza_mb=1050.0, poruke=["Nastavljam prekinuto skidanje: 583 MB"])]}
    assert pp.greske(prekid) == []
    prekid["koraci"][2].update(mreza_mb=1650.0, poruke=[])      # huggingface_hub: sve ispočetka
    assert len(pp.greske(prekid)) == 2


def test_uvoz_i_sazetak(tmp_path, capsys):
    rez = [{"scenarij": "epizoda", "video": ["reel_v1.mp4"], "koraci": [_k("render")]}]
    (tmp_path / "log").write_text(f"x\n2026 {pp.OZNAKA} {pp.paket(rez)}\n", encoding="utf-8")
    assert pp.uvoz(tmp_path / "log") == rez
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "a.json").write_text(json.dumps(rez[0]), encoding="utf-8")
    assert pp.main(["sazetak", str(tmp_path / "m")]) == 0
    assert pp.main(["sazetak", str(tmp_path / "m"), "--trazi-sve"]) == 1      # reel i prekid nedostaju
    assert "reel, prekid" in capsys.readouterr().out


def test_korak_kao_kod_marka(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_MODELI", "x")
    monkeypatch.setenv("HF_HOME", "y")
    r = pp.pokreni("a", [sys.executable, "-c", "import os,sys; sys.stdout.reconfigure(encoding='utf-8'); "
                         "print('skidam č', [k for k in os.environ if k.startswith(('SHOFE_', 'HF_'))]); sys.exit(3)"],
                   ispis=lambda *a, **k: None)
    assert r["kod"] == 3 and r["poruke"] == ["skidam č []"] and not r["krivi_znakovi"]
    t = time.monotonic()
    r = pp.pokreni("b", [sys.executable, "-c", "import time; time.sleep(60)"], prekini=lambda: True,
                   ispis=lambda *a, **k: None)
    assert r["kod"] == "prekinut" and time.monotonic() - t < 30


def test_workflow_prazna_predmemorija_i_upute():
    w = (ROOT / ".github" / "workflows" / "prvo_pokretanje.yml").read_text(encoding="utf-8")
    assert "actions/cache" not in w.split("  windows:")[1].split("  sazetak:")[0].replace("nema actions/cache", "")
    assert "INSTALIRAJ.bat" in w and "--trazi-sve" in w and all(s in w for s in pp.SCENARIJI)
    skill = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "--preuzmi sve" in skill and "in the background" in skill and "continue from the last byte" in skill
    readme = (ROOT / "shofe-montaza" / "README.md").read_text(encoding="utf-8")
    assert "Prvi put: što se skida" in readme and "--preuzmi sve" in readme


def test_pravo_mjerenje():
    """prvo_pokretanje.yml, run 50716847631 (windows-latest, prazna predmemorija)."""
    rez = {r["scenarij"]: r for r in json.loads((ROOT / "tests" / "fixtures" / "prvo_pokretanje_m25_3" / "rezultat.json")
                                                .read_text(encoding="utf-8"))}
    assert set(rez) == set(pp.SCENARIJI) and all(pp.greske(r) == [] for r in rez.values())
    assert 1700 < pp.zbroj(rez["reel"], bez=("instalacija",))[1] < 1800
    assert 4300 < pp.zbroj(rez["epizoda"], bez=("instalacija",))[1] < 4450
    assert not any(k["traceback"] or k["krivi_znakovi"] for r in rez.values() for k in r["koraci"])
    k = {x["korak"]: x for x in rez["prekid"]["koraci"]}
    assert k["prekinuta transkripcija"]["mreza_mb"] + k["ponovno"]["mreza_mb"] < 1.05 * modeli.WHISPER_MB["large-v3-turbo"]
    # popis u modeli.py (doctor.py, README) odgovara stvarno skinutom
    reel = sum(mb for _i, mb, kada, *_ in modeli.POPIS if kada == "reel")
    assert abs(reel - pp.zbroj(rez["reel"], bez=("instalacija",))[1]) < 60
