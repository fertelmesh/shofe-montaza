"""M16.3: smijeh i pljesak iz zvuka u karti videa (smijeh.py, analyze.py "zvukovi", pregled.html) i mjerenje na
AMI sastancima (tests/mjerenje_smijeha.py; samo logika — pravo mjerenje je u smijeh.yml).

Logika se testira bez modela (izmišljene vjerojatnosti, lažni tagger). Pravi model (CED-small, M16.3b) samo ako
je već skinut (CI: predmemorija modela): govor bez smijeha ne smije dati smijeh.
"""
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import smijeh as S  # noqa: E402
import mjerenje_smijeha as MS  # noqa: E402


def run(script, *args, env=None, ok=True):
    e = {**os.environ, **(env or {})}
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], env=e,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if ok:
        assert r.returncode == 0, f"{script} pao:\n{r.stdout}\n{r.stderr}"
    return r


K2 = {"prozor": 2.0, "korak": 0.5, "prag": {"smijeh": 0.3}}   # kratki prozor za testove logike


def _P(n, dijelovi):
    """dijelovi: [(od_prozor, do_prozor, smijeh, pljesak)] → (n, 2)."""
    P = np.zeros((n, 2), np.float32)
    P[:, 0] = 0.02
    for a, b, s, p in dijelovi:
        P[a:b] = (s, p)
    return P


# ---------------------------------------------------------------- od vjerojatnosti do dijelova

def test_smijeh_i_pljesak_odvojeno():
    # prozor 2 s, korak 0,5 s: prozor i = [0,5 i, 0,5 i + 2]
    P = _P(60, [(10, 14, 0.8, 0.0), (40, 46, 0.0, 0.9)])
    z = S.nadji(P, 31.5, prozor=2.0, korak=0.5)
    assert [x["vrsta"] for x in z] == ["smijeh", "pljesak"]
    s, p = z
    assert s["od"] == pytest.approx(5.5) and s["do"] == pytest.approx(8.0)   # srednja polovica prozora 10 … 13
    assert s["sigurnost"] == pytest.approx(0.8)
    assert p["od"] == pytest.approx(20.5) and p["do"] == pytest.approx(24.0)


def test_prag_i_nastavak():
    # 0,25 nije dovoljno za početak (prag 0,30), ali produži dio koji je počeo jakim prozorom (≥ 0,18)
    P = _P(40, [(5, 8, 0.25, 0), (8, 10, 0.6, 0), (10, 14, 0.2, 0), (20, 26, 0.25, 0)])
    z = S.nadji(P, 21.0, **K2)
    assert len(z) == 1
    assert z[0]["od"] == pytest.approx(5 * 0.5 + 0.5) and z[0]["do"] == pytest.approx(13 * 0.5 + 1.5)
    assert S.nadji(P, 21.0, prozor=2.0, korak=0.5, prag={"smijeh": 0.2})[-1]["od"] == pytest.approx(10.5)   # i drugi
    # zadano (4 s / 1 s, prag 0,10): slabi smijeh pod govorom (0,12) je smijeh, šum modela (0,03) nije
    z = S.nadji(_P(30, [(10, 12, 0.12, 0)]), 33.0)
    assert len(z) == 1 and z[0]["od"] == pytest.approx(11.0) and z[0]["do"] == pytest.approx(14.0)
    assert S.nadji(_P(30, [(10, 12, 0.03, 0)]), 33.0) == []


def test_kratka_rupa_spaja_duga_dijeli():
    P = _P(60, [(10, 12, 0.7, 0), (14, 16, 0.7, 0)])     # rupa 2 prozora = 1 s između krajeva → … spojeno
    assert len(S.nadji(P, 31.0, **K2)) == 1
    P = _P(60, [(10, 12, 0.7, 0), (24, 26, 0.7, 0)])
    assert len(S.nadji(P, 31.0, **K2)) == 2


def test_rub_snimke_i_prazno():
    assert S.nadji(np.zeros((0, 2), np.float32), 10.0) == []
    P = _P(8, [(5, 8, 0.9, 0)])
    z = S.nadji(P, 4.6, **K2)
    assert z[0]["do"] <= 4.6


def test_uz_odsjecke_iza_recenice():
    odsj = [{"id": 1, "od": 0.0, "do": 3.0, "tekst": "Znaš onaj vic?"},
            {"id": 2, "od": 3.5, "do": 7.0, "tekst": "Pa klima je radila, samo nije bila uključena."},
            {"id": 3, "od": 10.0, "do": 12.0, "tekst": "Dobro, idemo dalje."}]
    z = [{"vrsta": "smijeh", "od": 7.4, "do": 9.0, "sigurnost": 0.8},
         {"vrsta": "pljesak", "od": 30.0, "do": 33.0, "sigurnost": 0.9}]
    S.uz_odsjecke(z, odsj)
    assert z[0]["iza"] == 2 and odsj[1]["smijeh"] is True and "smijeh" not in odsj[0]
    assert "iza" not in z[1]                                   # daleko od svakog govora
    # smijeh preko govora (smije se dok priča): odsječak u kojem je počeo
    z = [{"vrsta": "smijeh", "od": 4.0, "do": 5.0, "sigurnost": 0.5}]
    S.uz_odsjecke(z, odsj)
    assert z[0]["iza"] == 2


# ---------------------------------------------------------------- model (lažni)

class _E:
    def __init__(self, i, p):
        self.index, self.prob = i, p


class _St:
    def accept_waveform(self, sr, x):
        self.x = x


class LazniTagger:
    """„Smijeh" kad je prozor glasan (amplituda > 0,3), pljesak nikad."""
    def __init__(self):
        self.pozvano = 0

    def create_stream(self):
        return _St()

    def compute(self, st, top_k=527):
        self.pozvano += 1
        glasno = float(np.abs(st.x).max()) > 0.3
        return [_E(0, 0.9), _E(20, 0.85 if glasno else 0.05), _E(67, 0.01)]


def test_vjerojatnosti_stupci_i_tisina():
    x = np.zeros(10 * S.SR, np.int16)
    x[4 * S.SR:5 * S.SR] = 20000                       # 4–5 s glasno
    x[7 * S.SR:] = 100                                 # tiho, ali ne digitalna tišina
    at = LazniTagger()
    P = S.vjerojatnosti(x, at, prozor=2.0, korak=0.5)
    assert P.shape == (17, 2)
    assert P[:, 1].max() < 0.02                        # pljesak
    assert P[6, 0] == pytest.approx(0.85) and P[0, 0] == 0  # prozor 3–5 s glasan; 0–2 s digitalna tišina: preskočen
    assert at.pozvano < 17
    z = S.nadji(P, 10.0, **K2)
    assert len(z) == 1 and z[0]["od"] < 5.0 and z[0]["do"] > 4.0


def test_nacin_iz_okoline(monkeypatch, tmp_path):
    monkeypatch.setenv("SHOFE_ZVUKOVI", "0")
    assert S.analiziraj(np.ones(16000, np.int16), 1.0)[0] is None
    monkeypatch.setenv("SHOFE_ZVUKOVI", "ako_postoji")
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path))           # prazna mapa modela: ne skida
    z, nap, _ = S.analiziraj(np.ones(16000, np.int16), 1.0)
    assert z is None and "nije skinut" in nap
    assert not list(tmp_path.iterdir())
    monkeypatch.delenv("SHOFE_ZVUKOVI")
    assert S.nacin() == "da"


# ---------------------------------------------------------------- karta videa

def test_sazetak_i_pregled_pokazuju_smijeh(tmp_path):
    import analyze
    import pregled
    an = {"shofe": "x", "trajanje": 20.0, "trajanje_analize_s": 1.0,
          "zvuk": {"glasnoca_lufs": -16, "vrh_dbtp": -2, "napomena": "ok"}, "govor": None, "govornici": None,
          "tisine": [], "postavke": {"tisina_min": 0.5}, "slika": None, "kadrovi": [], "promjene_scene": [],
          "spojevi_klipova": [], "losi_kadrovi": [], "teme": [], "trenuci": [],
          "odsjecci": [{"id": 1, "od": 0.0, "do": 4.0, "tekst": "Klima je radila, samo nije bila uključena.",
                        "glasnoca_db": -20.0, "smijeh": True}],
          "zvukovi": [{"vrsta": "smijeh", "od": 4.2, "do": 6.0, "sigurnost": 0.77, "iza": 1}]}
    txt = analyze.summary_text(an)
    assert "Smijeh iz zvuka: 1, pljesak: 0" in txt
    assert f"smijeh  {analyze.fmt_time(4.2)}-{analyze.fmt_time(6.0)} (0.77)  iza #1: Klima je radila" in txt
    assert "! smijeh iza" in txt
    an3 = {**an, "zvukovi": [{**an["zvukovi"][0], "kraj_zvuka": 5.1}]}   # M16.3d: gdje je smijeh utihnuo
    assert f"(0.77, utihne {analyze.fmt_time(5.1)})  iza #1" in analyze.summary_text(an3)
    an2 = {**an, "zvukovi": None, "zvukovi_napomena": "model nije skinut"}
    assert "Smijeh / pljesak: nije mjereno — model nije skinut" in analyze.summary_text(an2)
    d = pregled.page_data(tmp_path, an, None)
    assert d["zvukovi"][0]["iza"] == 1
    assert 'LANES.push(["zvukovi", "Smijeh"' in pregled.TEMPLATE


def test_analyze_bez_zvukova(tmp_path):
    p = tmp_path / "proj"
    p.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=3:sample_rate=48000",
                    "-f", "lavfi", "-i", "color=c=gray:s=160x90:r=10:d=3", "-shortest", "-c:v", "libx264",
                    "-c:a", "aac", str(p / "source.mp4")], check=True)
    out = run("analyze.py", p, "--bez-zvukova", "--bez-slike").stdout
    an = json.loads((p / "analiza.json").read_text(encoding="utf-8"))
    assert an["zvukovi"] is None and "--bez-zvukova" in an["zvukovi_napomena"]
    assert "Smijeh / pljesak: isključeno" in out


def test_smijeh_je_bilo_koja_oznaka_smijeha():
    """M16.3b: smijeh = 1 − Π(1 − p) preko oznaka smijeha (model ga razdijeli na Laughter / Giggle / Chuckle…);
    pljesak ostaje najveća oznaka."""
    idx = [16, 18, 21, 63, 66, 67, 0]
    P = np.array([[0.04, 0.03, 0.02, 0.1, 0.3, 0.2, 0.9],
                  [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.9]], np.float32)
    G = S.spoji_grupe(P, idx)
    assert G[0, 0] == pytest.approx(1 - 0.96 * 0.97 * 0.98, abs=1e-6) and G[0, 0] > S.PRAG["smijeh"] > P[0, :3].max()
    assert G[0, 1] == pytest.approx(0.3) and G[1].tolist() == [0.0, 0.0]
    assert S.spoji_grupe(P, idx, spajanje={"smijeh": "max"})[0, 0] == pytest.approx(0.04)
    assert S.SPAJANJE == {"smijeh": "ili", "pljesak": "max"}


def test_model_smijeha_iz_arhive(tmp_path, monkeypatch):
    """CED-small se skine jednom kao arhiva izdanja; ostane samo int8 model + licenca; drugi put ništa."""
    import tarfile
    import govornici as G
    src = tmp_path / "src" / S.TAR
    src.mkdir(parents=True)
    (src / "model.int8.onnx").write_bytes(b"int8")
    (src / "model.onnx").write_bytes(b"fp32" * 100)
    arh = tmp_path / "arh.tar.bz2"
    with tarfile.open(arh, "w:bz2") as t:
        t.add(src, arcname=S.TAR)
    skinuto = []
    monkeypatch.setattr(G, "_download", lambda url, dest: (skinuto.append(url), dest.write_bytes(arh.read_bytes())))
    d = tmp_path / "modeli"
    m = S.ensure_model(d)
    assert m == d / S.MODEL and m.read_bytes() == b"int8" and skinuto == [S.MODEL_URL]
    assert sorted(x.name for x in d.iterdir()) == sorted([S.MODEL, "smijeh-LICENSE.txt"])
    assert "Apache-2.0" in (d / "smijeh-LICENSE.txt").read_text(encoding="utf-8")
    assert S.ensure_model(d) == m and len(skinuto) == 1
    monkeypatch.setenv("SHOFE_MODELI", str(tmp_path / "prazno"))
    assert S.model_put(skini=False) is None


def _model():
    import govornici
    m = Path(govornici.models_dir()) / S.MODEL
    return m if m.exists() else None


@pytest.mark.skipif(_model() is None and not os.environ.get("SHOFE_GOVORNICI_TEST"),
                    reason="CED-small nije skinut (CI ga ima u predmemoriji)")
def test_pravi_model_govor_bez_smijeha():
    """Sintetski hrvatski govor (klip1, klip2) i čisti ton: nijedan smijeh ni pljesak."""
    import analyze
    import nastupi
    at = nastupi.tagger(S.ensure_model())
    for f in ("klip1.mp4", "klip2.mp4"):
        x = analyze.decode_audio(FIX / f)
        P = S.vjerojatnosti(x, at)
        assert S.nadji(P, len(x) / S.SR) == [], (f, P.max(axis=0))
    t = np.arange(5 * S.SR) / S.SR
    ton = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16)
    assert S.nadji(S.vjerojatnosti(ton, at), 5.0) == []


# ---------------------------------------------------------------- mjerenje (AMI)

XML_A = """<?xml version="1.0"?><nite:root xmlns:nite="http://nite.sourceforge.net/">
<w nite:id="EN2002a.A.words0" starttime="1.00" endtime="1.40">so</w>
<vocalsound nite:id="EN2002a.A.words1" starttime="10.00" endtime="11.00" type="laugh"/>
<vocalsound nite:id="EN2002a.A.words2" starttime="20.00" endtime="20.40" type="laugh"/>
<vocalsound nite:id="EN2002a.A.words3" starttime="30.00" endtime="30.50" type="cough"/>
<vocalsound nite:id="EN2002a.A.words4" type="laugh"/>
</nite:root>"""
XML_B = """<nite:root><vocalsound nite:id="x" starttime="10.80" endtime="12.20" type="laugh"/></nite:root>"""


def _zip(tmp_path):
    z = tmp_path / "ami.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("words/EN2002a.A.words.xml", XML_A)
        f.writestr("words/EN2002a.B.words.xml", XML_B)
        f.writestr("words/ES2002a.A.words.xml", XML_B)
    return z


def test_ami_referenca(tmp_path):
    assert MS.smijeh_iz_xml(XML_A) == [(10.0, 11.0), (20.0, 20.4)]
    ref, po_g = MS.referenca(_zip(tmp_path), "EN2002a")
    assert po_g == {"A": 2, "B": 1}
    assert ref == [{"od": 10.0, "do": 12.2, "ljudi": 2, "trajanje": 2.2},
                   {"od": 20.0, "do": 20.4, "ljudi": 1, "trajanje": 0.4}]
    assert [MS.vazan(d) for d in ref] == [True, False]


def test_ami_ocjena():
    ref = [{"od": 10.0, "do": 12.2, "ljudi": 2, "trajanje": 2.2}, {"od": 20.0, "do": 20.4, "ljudi": 1, "trajanje": 0.4},
           {"od": 50.0, "do": 52.0, "ljudi": 1, "trajanje": 2.0}]
    nad = [{"vrsta": "smijeh", "od": 12.5, "do": 13.0}, {"vrsta": "smijeh", "od": 40.0, "do": 41.0},
           {"vrsta": "pljesak", "od": 20.0, "do": 21.0}]
    r = MS.ocijeni(nad, ref, 0.5)
    assert r["nadeno"] == 2 and r["tocno"] == 1 and r["preciznost"] == 0.5 and r["krivih_na_sat"] == 2.0
    assert r["odziv_vazni"] == 0.5 and r["odziv_zajednicki"] == 1.0 and r["odziv_svi"] == pytest.approx(0.333)
    r["sati"] = 0.5
    u = MS.zbroj([r, r])
    assert u["nadeno"] == 4 and u["preciznost"] == 0.5 and u["odziv_vazni"] == 0.5 and u["krivih_na_sat"] == 2.0


def _oznake(P2):
    """(n, 2) smijeh / pljesak → (n, len(MS.IDX)) kvantizirano, smijeh na „Laughter", pljesak na „Applause"."""
    Q = np.zeros((len(P2), len(MS.IDX)), np.float32)
    Q[:, MS.IDX.index(16)] = P2[:, 0]
    Q[:, MS.IDX.index(67)] = P2[:, 1]
    return MS.kvant(Q)


def test_ami_kvantizacija_i_grupe():
    P = np.array([[0.0, 0.01, 0.1, 0.5, 1.0]], np.float32).T * np.ones((1, len(MS.IDX)), np.float32)
    D = MS.dekvant(MS.kvant(P))
    assert np.abs(D - P).max() < 0.005 and abs(D[2, 0] - 0.1) < 0.003     # oko praga 0,1 korak ~0,0025
    G = MS.grupe_iz(D)
    assert G.shape == (5, 2) and np.allclose(G[:, 1], D[:, 0])                 # pljesak: najveća
    assert np.allclose(G[:, 0], 1 - (1 - D[:, 0]) ** len(S.GRUPE["smijeh"]))  # smijeh: bilo koja oznaka
    assert set(i for g in S.GRUPE.values() for i in g) <= set(MS.IDX)


def _rad(tmp_path):
    rad = tmp_path / "rad"
    rad.mkdir()
    ref = [{"od": 12.0, "do": 14.0, "ljudi": 2, "trajanje": 2.0}]
    (rad / "EN2002a.json").write_text(json.dumps({"sastanak": "EN2002a", "trajanje": 30.0, "referenca": ref,
                                                  "postavke": {"small 4:1": {"sekundi": 1, "s_na_sat": 120}}}),
                                      encoding="utf-8")
    np.save(rad / "EN2002a__small__4_1.npy", _oznake(_P(27, [(10, 12, 0.55, 0)])))   # zadani prozor 4 s / korak 1 s
    (rad / "auto5.json").write_text(json.dumps({"sastanak": "auto5", "negativ": True, "trajanje": 1800.0,
                                                "referenca": [], "postavke": {"small 4:1": {"sekundi": 9, "s_na_sat": 18}}}),
                                    encoding="utf-8")
    np.save(rad / "auto5__small__4_1.npy", _oznake(_P(1797, [(100, 102, 0.2, 0), (900, 903, 0.35, 0)])))
    return rad


def test_ami_tablica(tmp_path):
    rad = _rad(tmp_path)
    rez = MS.tablica(rad)
    u = rez["postavke"]["small 4:1"]["pragovi"]["0.3"]
    assert u["ukupno"]["nadeno"] == 1 and u["ukupno"]["preciznost"] == 1.0 and u["ukupno"]["odziv_vazni"] == 1.0
    assert u["negativi"] == {"auto5": 2.0}                                   # 1 krivi u pola sata
    assert rez["postavke"]["small 4:1"]["pragovi"]["0.15"]["negativi"] == {"auto5": 4.0}
    assert rez["postavke"]["small 4:1"]["pragovi"]["0.6"]["ukupno"]["nadeno"] == 0
    txt = MS.ispis(rez)
    assert "| small 4:1 | 120 | 0.3 | 1 | 100 % |" in txt and "Zadano po sastanku (small 4:1, prag 0.06)" in txt
    assert "krivih / sat auto5 |" in txt and "auto5 30 min" in txt


def test_ami_paket_kroz_log(tmp_path):
    """izvoz → base64 u logu (s vremenskim oznakama GitHuba) → uvoz daje iste brojke."""
    import base64
    rad = _rad(tmp_path)
    paket = MS.izvoz(rad, tmp_path / "paket.npz")
    b64 = base64.b64encode(paket.read_bytes()).decode("ascii")
    redci = [f"2026-12-10T20:00:{i % 60:02d}.1234567Z {b64[k:k + 76]}" for i, k in enumerate(range(0, len(b64), 76))]
    log = tmp_path / "log.txt"
    log.write_text("\n".join(["2026-12-10T20:00:00.0Z bla", "2026-12-10T20:00:00.0Z " + MS.PAKET_OD, *redci,
                               "2026-12-10T20:00:59.0Z " + MS.PAKET_DO]), encoding="utf-8")
    MS.uvoz(log, tmp_path / "nazad")
    assert MS.tablica(tmp_path / "nazad") == MS.tablica(rad)
    # drugi posao (drugi model) za isti sastanak: postavke se spoje
    s = json.loads((rad / "EN2002a.json").read_text(encoding="utf-8"))
    s["postavke"] = {"mini 4:1": {"sekundi": 2, "s_na_sat": 240}}
    (rad / "EN2002a.json").write_text(json.dumps(s), encoding="utf-8")
    (rad / "EN2002a__small__4_1.npy").rename(rad / "EN2002a__mini__4_1.npy")
    MS.raspakiraj(MS.izvoz(rad, tmp_path / "p2.npz"), tmp_path / "nazad")
    st = json.loads((tmp_path / "nazad" / "EN2002a.json").read_text(encoding="utf-8"))
    assert set(st["postavke"]) == {"small 4:1", "mini 4:1"}


def test_ami_rep_smijeh_ostaje_u_montazi(tmp_path):
    """M16.3c: mjerenje_smijeha.py rep — koliko važnog smijeha iza poante ostaje (smijeh.rep_iza)."""
    rad = _rad(tmp_path)
    r = MS.rep(rad)
    assert r["kljuc"] == "small 4:1"
    x = next(x for x in r["tablica"] if x["odmak"] == S.REP_ODMAK and x["max"] == S.REP_MAX)
    # nađeno 11–14 s (prozori 10 i 11), referenca 12–14 s: poanta završi u 12 s, ostaje do 14 − 0,75 = 13,25 s
    assert x["nadeno"] == 1 and x["zadrzano"] == pytest.approx(0.625) and x["visak"] == 0
    assert r["rubovi"]["kraj"][2] == pytest.approx(0.0, abs=0.01) and r["rubovi"]["pocetak"][2] == pytest.approx(-1.0)
    bez = next(x for x in r["tablica"] if x["odmak"] == 0 and x["max"] == 2.0)
    assert bez["zadrzano"] == 1.0
    assert (S.REP_ODMAK, S.REP_MAX) == (0.75, 3.0)   # rep() vrati postavke proizvoda


def test_ami_rijeci_i_glasnoca():
    """M16.3d: riječi iz oznaka AMI-ja (bez interpunkcije) i razina zvuka kroz uint8 (0,5 dB)."""
    xml = ('<w nite:id="a" starttime="1.5" endtime="1.9">Okay</w><w nite:id="b" starttime="1.9" endtime="1.9" '
           'punc="true">.</w><vocalsound type="laugh" starttime="2" endtime="3"/><w starttime="3.25" endtime="3.5">so</w>')
    assert MS.rijeci_iz_xml(xml) == [(1.5, 1.9), (3.25, 3.5)]
    db = np.array([-90.0, -61.3, -20.0, 0.0])
    assert np.allclose(MS.dekvant_db(MS.kvant_db(db)), db, atol=0.25)


def test_ami_rub_kraj_iz_glasnoce(tmp_path):
    """M16.3d: mjerenje_smijeha.py rub — poanta 5–12 s, smijeh 12–14 s, tišina, sljedeća riječ u 17 s."""
    rad = _rad(tmp_path)
    db = np.full(600, -70.0)
    db[100:240] = -25.0     # govor do poante
    db[240:280] = -20.0     # smijeh 12–14 s
    db[340:400] = -25.0     # sljedeća rečenica 17–20 s
    np.save(rad / "EN2002a__db.npy", MS.kvant_db(db))
    np.save(rad / "EN2002a__rijeci.npy", np.array([[500, 1200], [1700, 2000]], np.int32))
    r = MS.rub(rad)
    stari = r["tablica"][0]
    assert "0.99.26" in stari["nacin"] and stari["zadrzano"] == pytest.approx(0.625) and stari["visak"] == 0
    zad = lambda t: next(x for x in t if (x.get("pomak"), x.get("traje"), x.get("most"), x.get("rep")) == (  # noqa: E731
        S.RUB_PRAG, S.RUB_TRAJE, S.RUB_MOST, S.RUB_REP))
    x = zad(r["tablica"])
    assert set(x["stara"]) == {"zadrzano", "visak", "visak_preko_05"} and "nova" not in x   # EN2002a je u staroj polovici
    assert x["nadeno"] == 1 and x["zadrzano"] == 1.0 and x["visak"] == 0   # cijeli smijeh, bez tišine iza
    assert r["pauza_iza"][1] == pytest.approx(3.0)
    # pravi kraj ranije od nađenog: smijeh 12–13 s, tišina do 17 s → kraj iz glasnoće 13 + rep
    db[260:280] = -70.0
    db[270] = -20.0         # jedan glasni prozor (klik, udah) nije smijeh
    np.save(rad / "EN2002a__db.npy", MS.kvant_db(db))
    x = zad(MS.rub(rad)["tablica"])
    assert x["rub_kraj"][2] == pytest.approx(13.0 + S.RUB_REP - 14.0, abs=0.01)   # kraj_repa − kraj iz reference


def test_rub_iz_glasnoce():
    """M16.3d: kraj smijeha = zadnji glasni prozor unutar nađenog + rep; iz_edita ga koristi umjesto do − odmak."""
    db = np.full(400, -70.0)
    db[100:150] = -20.0                           # smijeh 5–7,5 s, nađeno 4–10 s
    zv = [{"vrsta": "smijeh", "od": 4.0, "do": 10.0}, {"vrsta": "pljesak", "od": 12.0, "do": 15.0},
          {"vrsta": "smijeh", "od": 16.0, "do": 18.0}]   # cijeli tih → ostaje bez kraj_zvuka
    db[170] = db[180:183] = -20.0                 # kratki glasni komadići iza smijeha (< RUB_TRAJE) se ne računaju
    S.rub_iz_glasnoce(zv, db, 0.05, -50.0)
    assert zv[0]["kraj_zvuka"] == pytest.approx(7.5 + S.RUB_REP)
    assert "kraj_zvuka" not in zv[1] and "kraj_zvuka" not in zv[2]
    e = {"smijeh": S.za_edit(zv)}
    assert e["smijeh"][0]["kraj_zvuka"] == zv[0]["kraj_zvuka"] and "kraj_zvuka" not in e["smijeh"][1]
    assert S.iz_edita(e) == [(4.0, pytest.approx(7.5 + S.RUB_REP)), (16.0, 18.0 - S.REP_ODMAK)]
    assert S.kraj_iz_glasnoce(4.0, 7.45, db, 0.05, -50.0) == 7.45    # nikad preko nađenog kraja


def test_analyze_kraj_smijeha_iz_glasnoce(tmp_path, monkeypatch):
    """M16.3d: analyze.py upiše `kraj_zvuka` — zvuk 0–1,5 s, tišina do 4 s, model „čuje" smijeh 0,5–3,5 s."""
    import analyze
    p = tmp_path / "proj"
    p.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=1.5:sample_rate=48000",
                    "-af", "apad=whole_dur=4", "-c:a", "aac", str(p / "source.mp4")], check=True)
    monkeypatch.setattr(S, "analiziraj", lambda x, t, threads=2: (
        [{"vrsta": "smijeh", "od": 0.5, "do": 3.5, "sigurnost": 0.2}], "", 0.1))
    z = analyze.analyze(p, with_video=False)["zvukovi"][0]
    assert z["do"] == 3.5 and z["kraj_zvuka"] == pytest.approx(1.5 + S.RUB_REP, abs=0.06)


def test_rub_ne_prelazi_sljedecu_recenicu():
    """M17.1: glasni niz iza tišine je sljedeća rečenica, ne smijeh (demo M16: smijeh stvarno do 14,7 s, nađen
    10–16 s, rečenica iza 0,9 s tišine → bilo je „utihne 00:16.00")."""
    db = np.full(400, -70.0)
    db[int(12.1 / 0.05):int(14.7 / 0.05)] = -20.0   # smijeh
    db[int(15.6 / 0.05):int(17.0 / 0.05)] = -25.0   # sljedeća rečenica
    segs = [{"id": 3, "od": 8.0, "do": 12.0}, {"id": 4, "od": 15.6, "do": 17.0}]
    rijeci = [{"w": "poanta.", "s": 11.4, "e": 12.0}, {"w": "nula", "s": 13.0, "e": 13.0},
              {"w": "Dalje", "s": 15.6, "e": 16.0}, {"w": "ide", "s": 16.0, "e": 17.0}]
    zv = [{"vrsta": "smijeh", "od": 10.0, "do": 16.0, "iza": 3}]
    assert S.granica_govora(zv[0], segs, rijeci) == 15.6       # riječ nultog trajanja ne računa se
    S.rub_iz_glasnoce(zv, db, 0.05, -50.0, segs, rijeci)
    assert zv[0]["kraj_zvuka"] == pytest.approx(14.7 + S.RUB_REP, abs=0.06)
    staro = [dict(zv[0])]
    del staro[0]["kraj_zvuka"]
    S.rub_iz_glasnoce(staro, db, 0.05, -50.0)                  # bez riječi: kao 0.99.27
    assert staro[0]["kraj_zvuka"] == 16.0
    bez_iza = [{"vrsta": "smijeh", "od": 10.0, "do": 16.0}]   # bez poante granice nema (riječi iza od su možda poanta)
    S.rub_iz_glasnoce(bez_iza, db, 0.05, -50.0, segs, rijeci)
    assert bez_iza[0]["kraj_zvuka"] == 16.0
    # tih smijeh (nema glasnog niza prije sljedeće rečenice) → najkasnije do nje, ne do − odmak iza nje
    tih = np.full(400, -70.0)
    tih[int(15.6 / 0.05):int(17.0 / 0.05)] = -25.0
    z = [{"vrsta": "smijeh", "od": 10.0, "do": 16.0, "iza": 3}]
    S.rub_iz_glasnoce(z, tih, 0.05, -50.0, segs, rijeci)
    assert z[0]["kraj_zvuka"] == 15.6 and S.kraj_repa(z[0]) == 15.6
    # sljedeća rečenica tek iza nađenog smijeha → bez granice, isto kao prije
    kasno = [{"w": "poanta.", "s": 11.4, "e": 12.0}, {"w": "Dalje", "s": 16.5, "e": 17.0}]
    z = [{"vrsta": "smijeh", "od": 10.0, "do": 16.0, "iza": 3}]
    assert S.granica_govora(z[0], segs, kasno) is None
    assert S.granica_govora(z[0], [{"id": 9, "od": 0, "do": 1}], rijeci) is None


def test_analyze_kraj_smijeha_do_sljedece_recenice(tmp_path, monkeypatch):
    """M17.1 kroz analyze.py: poanta 0–1,5 s, smijeh 1,6–3 s, tišina, sljedeća rečenica 3,8–5 s; model „čuje"
    smijeh 0,5–5 s → kraj_zvuka 3,3 s (prije 5,0), i analiza.txt kaže „utihne 00:03.3"."""
    import analyze
    p = tmp_path / "proj"
    p.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=5:sample_rate=48000",
                    "-af", "volume='if(between(t,1.5,1.6)+between(t,3.0,3.8),0,1)':eval=frame",
                    "-c:a", "aac", str(p / "source.mp4")], check=True)
    (p / "transcript.json").write_text(json.dumps({"language": "hr", "words": [
        {"w": "Eto", "s": 0.0, "e": 0.7}, {"w": "poanta.", "s": 0.7, "e": 1.5},
        {"w": "Idemo", "s": 3.8, "e": 4.4}, {"w": "dalje.", "s": 4.4, "e": 5.0}]}), encoding="utf-8")
    monkeypatch.setattr(S, "analiziraj", lambda x, t, threads=2: (
        [{"vrsta": "smijeh", "od": 0.5, "do": 5.0, "sigurnost": 0.2}], "", 0.1))
    a = analyze.analyze(p, with_video=False)
    z = a["zvukovi"][0]
    assert z["iza"] == a["odsjecci"][0]["id"]
    assert z["kraj_zvuka"] == pytest.approx(3.0 + S.RUB_REP, abs=0.06)


def test_skini_ponavlja_503_i_najmanje(tmp_path, monkeypatch):
    """M18.4b2b: AMI poslužitelj vraća 503 minutama — više pokušaja; `--najmanje 1` dopusti jedan sastanak."""
    import types
    pozivi = []

    class Odg(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        pozivi.append(req.full_url)
        if len(pozivi) < 3 or "B.Mix" in req.full_url:
            raise OSError("HTTP Error 503: Service Unavailable")
        return Odg(b"x" * 10)
    monkeypatch.setattr(MS.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(MS.time, "sleep", lambda s: None)
    assert MS._skini("http://a/A.Mix-Headset.wav", tmp_path / "A.wav") and len(pozivi) == 3
    assert MS._skini("http://a/A.Mix-Headset.wav", tmp_path / "A.wav") and len(pozivi) == 3  # već postoji
    n = len(pozivi)
    assert not MS._skini("http://a/B.Mix-Headset.wav", tmp_path / "B.wav", pokusaja=6) and len(pozivi) == n + 6
    (tmp_path / "izv").mkdir()
    (tmp_path / "izv" / "ami_public_manual_1.6.2.zip").write_bytes(b"z")
    monkeypatch.setattr(MS, "WAV_URL", "http://a/{m}.Mix-Headset.wav")
    a = types.SimpleNamespace(izvor=str(tmp_path / "izv"), sastanci="A,B", najmanje=1)
    MS.cmd_skini(a)
    with pytest.raises(SystemExit):
        MS.cmd_skini(types.SimpleNamespace(**{**vars(a), "najmanje": 2}))
