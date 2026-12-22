"""HTML grafika (M5.4): HyperFrames renderira odsječak grafike (proziran ili s pozadinskim videom), ffmpeg ga
umeće natrag u gotov video na točno te sličice; zvuk ostaje isti.

Testovi s pravim HyperFramesom traže Node.js 22+ i `python grafika.py instaliraj` (SHOFE_HYPERFRAMES = mapa
instalacije); bez toga se preskoče, osim kad je SHOFE_GRAFIKA_TEST=1 (CI) — tada moraju proći."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import grafika  # noqa: E402

FPS = 30


def run(script, *args, ok=True, env=None):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    if ok:
        assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


def hf_spreman():
    ok, msg = grafika.stanje()
    if not ok and os.environ.get("SHOFE_GRAFIKA_TEST"):
        pytest.fail(f"SHOFE_GRAFIKA_TEST=1, a HyperFrames nije spreman: {msg}")
    if not ok:
        pytest.skip(f"HyperFrames nije spreman: {msg}")


# ---------------------------------------------------------------- bez rendera
def test_fps_i_omotac():
    assert grafika.fps_arg(30) == "30" and grafika.fps_arg(25.0) == "25"
    assert grafika.fps_arg(29.97002997) == "30000/1001"
    page = grafika.omotaj('<div class="x">Čćšžđ</div>', 1080, 1920, 30, 75, False,
                          {"naslov": "a </script><b>", "broj": "200"})
    assert 'data-composition-id="shofe"' in page and 'data-width="1080"' in page and 'data-height="1920"' in page
    assert 'data-duration="2.5"' in page and 'data-fps="30"' in page
    assert "<video" not in page and "Čćšžđ" in page
    assert "Montserrat-Black.ttf" in page and "Anton-Regular.ttf" in page
    js = page.split("window.SHOFE = ", 1)[1].split(";</script>", 1)[0]
    assert "</script>" not in js
    data = json.loads(js.replace("<\\/", "</"))
    assert data["varijable"]["naslov"] == "a </script><b>" and data["trajanje"] == 2.5 and data["sirina"] == 1080
    page2 = grafika.omotaj("<div></div>", 540, 960, 25, 50, True, {})
    assert 'id="pozadina"' in page2 and 'src="pozadina.mp4"' in page2 and 'data-duration="2"' in page2


def test_render_ceka_red_umjesto_pada(tmp_path):
    """HyperFrames dopušta jedan render po korisniku: bez --no-wait drugi render čeka (M7.3b3)."""
    a = grafika.render_args(tmp_path / "_g.mov", 30, False)
    assert "--no-wait" not in a and a[:3] == ["render", ".", "-o"]
    assert a[a.index("--format") + 1] == "mov" and a[a.index("-f") + 1] == "30"
    b = grafika.render_args(tmp_path / "_g.mp4", 30000 / 1001, True)
    assert "--no-wait" not in b and b[b.index("--format") + 1] == "mp4" and "30000/1001" in b


@pytest.mark.parametrize("vrijednost,ocekivano", [(None, "1"), ("", "1"), ("1", "1"), ("auto", "auto"),
                                                    ("AUTO", "auto"), ("0", "1"), ("x", "1"), ("99", "16")])
def test_radnici_iz_okruzenja(monkeypatch, tmp_path, vrijednost, ocekivano):
    """SHOFE_HF_RADNICI → `-w` (M7.3b4); zadano jedan Chrome po renderu (M7.3b4c), „auto" = HyperFrames bira."""
    if vrijednost is None:
        monkeypatch.delenv("SHOFE_HF_RADNICI", raising=False)
    else:
        monkeypatch.setenv("SHOFE_HF_RADNICI", vrijednost)
    a = grafika.render_args(tmp_path / "_g.mov", 30, False)
    assert a.count("-w") == 1 and a[a.index("-w") + 1] == ocekivano


def test_istodobno_po_jezgrama_i_memoriji(monkeypatch):
    """Koliko grafika jednog videa ide odjednom (M7.3b4c): najviše 4, dvije po jezgri, koliko stane u memoriju."""
    monkeypatch.delenv("SHOFE_HF_ISTODOBNO", raising=False)
    assert grafika.istodobno(0) == 0 and grafika.istodobno(1, jezgre=8, ram_gb=16) == 1
    assert grafika.istodobno(3, jezgre=8, ram_gb=16) == 3
    assert grafika.istodobno(10, jezgre=8, ram_gb=16) == grafika.ISTODOBNO_MAX == 4
    assert grafika.istodobno(10, jezgre=1, ram_gb=16) == 2           # Chrome većinom čeka: 2 po jezgri
    assert grafika.istodobno(10, jezgre=8, ram_gb=1.6) == 2          # 0,75 GB po renderu
    assert grafika.istodobno(10, jezgre=8, ram_gb=0.3) == 1          # malo memorije: jedan po jedan
    assert grafika.istodobno(10, jezgre=8, ram_gb=None) == 4         # memorija se ne da izmjeriti
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "1")
    assert grafika.istodobno(10, jezgre=8, ram_gb=16) == 1
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "6")
    assert grafika.istodobno(10, jezgre=1, ram_gb=0.1) == 6 and grafika.istodobno(3) == 3
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "x")
    assert 1 <= grafika.istodobno(10) <= 4


def test_mjesto_u_redu(monkeypatch, tmp_path):
    """Mjesto 0 = HyperFramesov zadani red (kao prije); ostala mjesta svoja mapa brave, pa dva Shofe posla na
    istom mjestu i dalje čekaju jedan drugoga. Kad je red isključen (CI), nema ni mjesta."""
    monkeypatch.setenv("SHOFE_HYPERFRAMES", str(tmp_path / "hf"))
    monkeypatch.delenv("HYPERFRAMES_RENDER_LOCK", raising=False)
    monkeypatch.delenv("HYPERFRAMES_RENDER_LOCK_DIR", raising=False)
    assert "HYPERFRAMES_RENDER_LOCK_DIR" not in grafika.okruzenje()
    assert "HYPERFRAMES_RENDER_LOCK_DIR" not in grafika.okruzenje(0)
    m2, m3 = grafika.okruzenje(2)["HYPERFRAMES_RENDER_LOCK_DIR"], grafika.okruzenje(3)["HYPERFRAMES_RENDER_LOCK_DIR"]
    assert Path(m2) == tmp_path / "hf" / "red" / "2" and m2 != m3
    for v in ("off", "OFF", "0", "false"):
        monkeypatch.setenv("HYPERFRAMES_RENDER_LOCK", v)
        assert grafika.red_iskljucen() and "HYPERFRAMES_RENDER_LOCK_DIR" not in grafika.okruzenje(2)
    monkeypatch.setenv("HYPERFRAMES_RENDER_LOCK", "on")
    assert not grafika.red_iskljucen()


def test_pripremi_sve_istodobno(monkeypatch, tmp_path):
    """Bez HyperFramesa: pripremi_sve pokrene do istodobno() grafika odjednom, svaku na svom mjestu u redu
    (nikad dvije na istom), greška jedne ne zaustavi ostale, a osoba-efekti se ne renderiraju ovdje."""
    import threading
    import time
    brava, sad, najvise, mjesta = threading.Lock(), [0], [0], []

    def lazni(proj, g, W, H, fps, video=None, ispis=False, mjesto=0):
        with brava:
            assert mjesto not in [m for m, aktivno in mjesta if aktivno]
            mjesta.append([mjesto, True])
            zapis = mjesta[-1]
            sad[0] += 1
            najvise[0] = max(najvise[0], sad[0])
        time.sleep(0.3)        # 0,15 s: na zauzetom Windows stroju režija dretvi bila je 0,41 s (PR #165)
        with brava:
            sad[0] -= 1
            zapis[1] = False
        if g["id"] == "E3":
            raise grafika.Greska("HyperFrames nije renderirao grafiku E3")
        return tmp_path / f"{g['id']}.mov", g["id"] != "E5"

    monkeypatch.setattr(grafika, "pripremi", lazni)
    gs = [{"id": f"E{i}", "s": float(i), "n": 30, "p": {}} for i in range(1, 7)]
    gs.append({"id": "E9", "tip": "iza", "s": 9.0, "n": 30, "p": {}})
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "3")
    t = time.perf_counter()
    rez = grafika.pripremi_sve(tmp_path, gs, 270, 480, 30, ispis=True)
    s = time.perf_counter() - t
    assert set(rez) == {f"E{i}" for i in range(1, 7)}                   # E9 (tekst iza osobe) ide kroz osoba.py
    # 6 × 0,3 s jedna po jedna = 1,8 s; tri istodobno ~0,6 s. Granica 0,9 × 1,8 = 1,62 s: zauzeti Windows runner
    # imao je 1,40 s (PR #296, granica 0,75 × 1,8 = 1,35 s bila je preuska), a serijski bi i dalje pao
    assert najvise[0] == 3 and s < 0.3 * 6 * 0.9
    assert {m for m, _ in mjesta} == {0, 1, 2}
    assert isinstance(rez["E3"], grafika.Greska) and rez["E1"] == (tmp_path / "E1.mov", True)
    assert rez["E5"][1] is False
    with pytest.raises(grafika.Greska):
        grafika._gotova(rez, gs[2])
    assert grafika._gotova(rez, gs[-1]) is None and grafika._gotova(None, gs[0]) is None
    # jedna po jedna: uvijek mjesto 0 (HyperFramesov zadani red), kao prije
    mjesta.clear()
    najvise[0] = 0
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "1")
    grafika.pripremi_sve(tmp_path, gs, 270, 480, 30)
    assert najvise[0] == 1 and {m for m, _ in mjesta} == {0}
    assert grafika.pripremi_sve(tmp_path, gs[-1:], 270, 480, 30) == {}


def test_obrisi_mapu_ponovo_pokusa(tmp_path, monkeypatch):
    """Chrome na Windowsu zna još trenutak držati datoteke radne mape: brisanje se ponavlja (M7.3b3)."""
    m = tmp_path / "_rad_kartica"
    (m / "fonts").mkdir(parents=True)
    (m / "index.html").write_text("x", encoding="utf-8")
    pravi, pokusaji = grafika.shutil.rmtree, []

    def zakljucano(p, ignore_errors=False):
        pokusaji.append(1)
        if len(pokusaji) >= 3:          # treći put Chrome je pustio datoteke
            pravi(p, ignore_errors=ignore_errors)

    monkeypatch.setattr(grafika.shutil, "rmtree", zakljucano)
    assert grafika.obrisi_mapu(m, pauza=0.01) and not m.exists() and len(pokusaji) == 3
    m.mkdir()
    pokusaji.clear()
    monkeypatch.setattr(grafika.shutil, "rmtree", lambda p, ignore_errors=False: pokusaji.append(1))
    assert grafika.obrisi_mapu(m, pokusaja=4, pauza=0.01) is False and len(pokusaji) == 4
    assert grafika.obrisi_mapu(tmp_path / "nema", pauza=0.01)


def test_html_iz_datoteke_ili_teksta(tmp_path):
    (tmp_path / "g").mkdir()
    (tmp_path / "g" / "k.html").write_text("<div>k</div>", encoding="utf-8")
    (tmp_path / "g" / "logo.png").write_bytes(b"\x89PNG")
    t, mapa = grafika.ucitaj_html("g/k.html", tmp_path)
    assert t == "<div>k</div>" and mapa == tmp_path / "g"
    assert [n for n, _ in grafika._datoteke_uz(mapa)] == ["logo.png"]     # slike idu uz HTML, sam HTML ne
    assert grafika.ucitaj_html("<p>x</p>", tmp_path) == ("<p>x</p>", None)
    with pytest.raises(grafika.Greska):
        grafika.ucitaj_html("nema.html", tmp_path)
    with pytest.raises(grafika.Greska):
        grafika.ucitaj_html("", tmp_path)


def test_plan_brzina_spica_i_kraj():
    fx = [{"id": "E1", "tip": "grafika", "s": 1.0, "e": 3.0, "p": {}},
          {"id": "E2", "tip": "trzaj", "s": 1.0, "e": 2.0, "p": {}},
          {"id": "E3", "tip": "grafika", "s": 4.0, "e": 6.0, "p": {}}]
    gx, notes = grafika.plan(fx, 1.25, FPS)
    assert [g["id"] for g in gx] == ["E1", "E3"] and not notes
    assert gx[0]["k0"] == 24 and gx[0]["n"] == 48 and abs(gx[0]["s"] - 0.8) < 1e-9
    # uvodna špica od 2 s na 2,0 s gotovog videa: E3 je iza nje (pomak), E1 prelazi preko → skraćena
    sp = {"at": 2.0, "uvod": 2.0, "odjava": 0.0, "glavni": 5.0, "ukupno": 7.0}
    gx, notes = grafika.plan(fx, 1.0, FPS, sp)
    assert gx[0]["s"] == 1.0 and gx[0]["n"] == 30 and any("E1" in n and "špica" in n for n in notes)
    assert gx[1]["s"] == 6.0 and gx[1]["n"] == 60
    # kraj videa
    gx, _ = grafika.plan(fx, 1.0, FPS, None, ukupno=5.0)
    assert gx[1]["n"] == 30


def test_graf_slaze_komade_po_vremenu():
    gp = [({"id": "E1", "s": 1.0, "n": 60}, Path("a.mov")), ({"id": "E2", "s": 4.5, "n": 30}, Path("b.mp4"))]
    g = grafika.graf(gp, FPS, 540, 960, 540, 960)
    txt = ";".join(g)
    assert txt.count("overlay=") == 2 and "scale=" not in txt and txt.endswith("format=yuv420p[v]")
    assert "[1:v]setpts=PTS-STARTPTS+0.9917/TB" in txt and "[2:v]setpts=PTS-STARTPTS+4.4917/TB" in txt
    assert "between(t,0.9917,2.9916)" in txt
    g2 = grafika.graf(gp, FPS, 270, 480, 540, 960)       # brzi pregled (pola veličine)
    assert ";".join(g2).count("scale=270:480") == 2


def test_stanje_bez_instalacije(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOFE_HYPERFRAMES", str(tmp_path / "nema"))
    ok, msg = grafika.stanje()
    assert not ok and ("HyperFrames" in msg or "Node.js" in msg)


# ---------------------------------------------------------------- projekt (bez HyperFramesa)
@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    pytest.importorskip("cv2")
    import make_efekti_klip as MK
    proj = MK.make_projekt(tmp_path_factory.mktemp("grafika čž"), SCRIPTS)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    edit["titlovi"] = True
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    (proj / "grafika").mkdir()
    (proj / "grafika" / "kartica.html").write_text(grafika.PROBA, encoding="utf-8")
    (proj / "grafika" / "mobitel.html").write_text(
        "<style>#shofe{background:#FF7A00}#pozadina{transform-origin:50% 45%;animation:m .4s ease-out both}"
        "@keyframes m{to{transform:scale(.6)}}</style>", encoding="utf-8")
    run("render.py", proj, "--izlaz", "ref.mp4")
    return proj


def frames(path, w=135, h=240):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3).astype(np.int16)


def audio_md5(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-c", "copy", "-f", "md5", "-"],
                       capture_output=True, text=True)
    return r.stdout.strip()


def razlike(a, b):
    return [float(np.abs(a[i] - b[i]).mean()) for i in range(min(len(a), len(b)))]


def test_efekti_dodaj_grafiku(projekt):
    r = run("efekti.py", projekt, "dodaj", "grafika", "1-3", ok=False)
    assert r.returncode != 0 and "--html" in r.stderr
    r = run("efekti.py", projekt, "dodaj", "grafika", "1-3", "--html", "grafika/nema.html", ok=False)
    assert r.returncode != 0 and "ne postoji" in r.stderr
    r = run("efekti.py", projekt, "dodaj", "grafika", "1-3", "--html", "grafika/kartica.html", "--varijable",
            '{"broj": 2', ok=False)   # {broj: 2} je oblik iz PowerShella 5.1 i od M27.1 se prima
    assert r.returncode != 0 and "JSON" in r.stderr
    r = run("efekti.py", projekt, "dodaj", "trzaj", "1-2", "--html", "x.html", ok=False)
    assert r.returncode != 0 and "grafika" in r.stderr
    run("efekti.py", projekt, "dodaj", "grafika", "1-3", "--html", str(projekt / "grafika" / "kartica.html"),
        "--varijable", '{"broj": "350"}')
    run("efekti.py", projekt, "dodaj", "kartica", "2-2.5", "--html", "<div>ruka</div>")   # preko prve: smije
    run("efekti.py", projekt, "dodaj", "grafika", "4.5-6.5", "--html", "grafika/mobitel.html", "--pozadina")
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    g = [e for e in edit["efekti"] if e["tip"] == "grafika"]
    assert len(g) == 3
    assert g[0]["parametri"] == {"html": "grafika/kartica.html", "varijable": {"broj": "350"}}   # relativno
    assert g[2]["parametri"] == {"html": "grafika/mobitel.html", "pozadina": True}
    popis = run("efekti.py", projekt, "popis").stdout
    assert "grafika/kartica.html" in popis and "HTML u edit.json" in popis and "s pozadinom" in popis
    run("efekti.py", projekt, "makni", g[1]["id"])


def test_umetanje_na_tocne_slicice(projekt, monkeypatch, tmp_path):
    """Bez HyperFramesa: umjesto njega ffmpeg napravi prozirni komad (crveni kvadrat, ProRes 4444) — provjera
    da ga zadnji prolaz stavi točno na sličice grafike, a sve ostalo (i zvuk) ostane isto."""
    import shutil
    vid = tmp_path / "v.mp4"
    shutil.copy2(projekt / "ref.mp4", vid)

    def lazni(proj, g, W, H, fps, video=None, ispis=False, mjesto=0):
        f = tmp_path / f"{g['id']}.mov"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                        f"color=c=black@0.0:s={W}x{H}:r={fps},format=rgba",
                        "-vf", "drawbox=x=iw/4:y=ih/4:w=iw/2:h=ih/4:color=red@1:t=fill:replace=1",
                        "-frames:v", str(g["n"]), "-c:v", "prores_ks", "-profile:v", "4444",
                        "-pix_fmt", "yuva444p10le", str(f)], check=True)
        return f, True

    monkeypatch.setattr(grafika, "pripremi", lazni)
    gx = [{"id": "E1", "s": 1.0, "k0": 30, "n": 45, "p": {}}, {"id": "E2", "s": 5.0, "k0": 150, "n": 10, "p": {}}]
    lines = grafika.umetni(tmp_path, gx, vid, 540, 960, FPS, ispis=False)
    assert "Grafika: 2" in lines[0]
    a, b = frames(projekt / "ref.mp4"), frames(vid)
    assert len(a) == len(b)
    d = razlike(a, b)
    inside = set(range(30, 75)) | set(range(150, 160))
    assert all(d[i] > 10 for i in inside), [round(d[i], 1) for i in sorted(inside)]
    assert max(d[i] for i in range(len(d)) if i not in inside) < 1.0
    assert b[50][100, 67, 0] > 200 and b[50][100, 67, 1] < 60                # crveni kvadrat u sredini
    assert audio_md5(vid) == audio_md5(projekt / "ref.mp4")                  # zvuk se samo kopira
    m = json.loads((tmp_path / "_tmp" / "grafika" / "zadnje.json").read_text(encoding="utf-8"))
    assert [x["id"] for x in m["grafike"]] == ["E1", "E2"]


def test_render_bez_hyperframesa_ne_pada(projekt, tmp_path):
    env = dict(os.environ, SHOFE_HYPERFRAMES=str(tmp_path / "nema"))
    out = run("render.py", projekt, "--izlaz", "bez.mp4", env=env).stdout
    assert "grafika nije u videu" in out and (projekt / "bez.mp4").exists()


# ---------------------------------------------------------------- pravi HyperFrames
def test_pravi_render_grafike(projekt):
    hf_spreman()
    out = run("render.py", projekt, "--izlaz", "g.mp4").stdout
    assert "Grafika: 2" in out and "renderirao 2" in out
    ref, g = frames(projekt / "ref.mp4"), frames(projekt / "g.mp4")
    assert len(ref) == len(g)
    d = razlike(ref, g)
    kart, mob = range(30, 90), range(135, 195)          # 1–3 s i 4,5–6,5 s
    assert max(d[i] for i in range(len(d)) if i not in kart and i not in mob) < 1.0
    assert all(d[i] > 3 for i in range(33, 90)), [round(d[i], 1) for i in kart]      # kartica uđe i stoji
    assert all(d[i] > 15 for i in range(140, 195))                                    # video se smanji
    # kartica: bijela ploha u gornjoj trećini; mobitel: narančasti rub oko smanjenog videa
    band = g[60][int(240 * 0.30):int(240 * 0.40), 15:120]
    assert (band.min(axis=2) > 200).mean() > 0.4                              # bijela kartica
    assert (ref[60][int(240 * 0.30):int(240 * 0.40), 15:120].min(axis=2) > 200).mean() < 0.05
    assert g[180][5, 5, 0] > 220 and 90 < g[180][5, 5, 1] < 150 and g[180][5, 5, 2] < 40
    assert audio_md5(projekt / "g.mp4") == audio_md5(projekt / "ref.mp4")
    # drugi render: grafike iz predmemorije, isti video
    out2 = run("render.py", projekt, "--izlaz", "g2.mp4").stdout
    assert "renderirao 0, 2 iz predmemorije" in out2
    assert max(razlike(g, frames(projekt / "g2.mp4"))) < 0.5
    # slika usred kartice = video
    edit = json.loads((projekt / "edit.json").read_text(encoding="utf-8"))
    e1 = next(e["id"] for e in edit["efekti"] if not e["parametri"].get("pozadina"))
    r = run("efekti.py", projekt, "pokazi", e1)
    assert (projekt / f"efekt_{e1}.png").exists()
    run("render.py", projekt, "--kadar", "2.0")
    from PIL import Image
    png = np.asarray(Image.open(projekt / "kadar_1_2s.png").convert("RGB").resize((135, 240))).astype(np.int16)
    assert np.abs(png - g[60]).mean() < 6, r.stdout


def test_pravi_render_istodobno_isti_komadi(tmp_path, monkeypatch):
    """M7.3b4c: tri grafike jednog videa odjednom (svaka na svom mjestu u redu, jedan Chrome) daju iste komade
    kao jedna po jedna. Red je ovdje uključen (u CI-ju je inače isključen), da se provjere i prave mape brave."""
    hf_spreman()
    monkeypatch.delenv("HYPERFRAMES_RENDER_LOCK", raising=False)
    monkeypatch.delenv("SHOFE_HF_RADNICI", raising=False)
    gs = []
    for i, ime in enumerate(("kartica", "brojac", "citat"), start=1):
        gs.append({"id": f"E{i}", "s": float(i), "n": 24,
                   "p": {"predlozak": ime, "varijable": grafika.predlosci()[ime]["primjer"]},
                   "stil": grafika.boje_stila(None)})

    def rgba(f):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                           capture_output=True, check=True)
        return np.frombuffer(r.stdout, np.uint8).reshape(-1, 480, 270, 4).astype(np.int16)

    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "1")
    a = grafika.pripremi_sve(tmp_path / "jedna", gs, 270, 480, FPS)
    monkeypatch.setenv("SHOFE_HF_ISTODOBNO", "3")
    b = grafika.pripremi_sve(tmp_path / "odjednom", gs, 270, 480, FPS, ispis=True)
    for g in gs:
        assert isinstance(a[g["id"]], tuple) and isinstance(b[g["id"]], tuple), (a[g["id"]], b[g["id"]])
        assert a[g["id"]][1] and b[g["id"]][1] and a[g["id"]][0].name == b[g["id"]][0].name     # isti ključ
        fa, fb = rgba(a[g["id"]][0]), rgba(b[g["id"]][0])
        assert len(fa) == len(fb) == 24
        assert fa[..., 3].max() > 200                                    # nešto se vidi (alfa)
        assert np.abs(fa - fb).mean() < 1.0, g["id"]
    # privremeni komadi nose id grafike i ne ostaju (radna mapa _rad_E3 smije ostati na Windowsu dok je Chrome
    # drži — obrisi_mapu, M7.3b3 — pa se ne provjerava)
    assert not list((tmp_path / "odjednom" / "_tmp" / "grafika").glob("_E*_grafika_*"))
