"""M14.2: cijeli lanac epizode u uvjetima auta — kamere s bukom, odjekom i driftom, oznake (bljesak + ton),
teme za poglavlja i provjere gotovog videa (slika = zvuk, poglavlja na početku teme, kamera prati govornika)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import make_epizoda_dugo as ED  # noqa: E402
import mjerenje_lanca as L  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
SR = ED.SR


def _ref(trajanje=900.0, pjesma=(400.0, 460.0)):
    """Lažna referenca: rečenice od 4 s (stanka 1 s), glas se mijenja svake 3 rečenice, pjesma u sredini."""
    rec, t, i = [], 1.0, 0
    while t + 4 < trajanje:
        if pjesma[0] - 1 <= t <= pjesma[1] + 1:
            t = pjesma[1] + 2
            continue
        rec.append({"s": round(t, 3), "e": round(t + 4, 3), "govornik": 1 + (i // 3) % 2, "t": "riječ " * 6})
        t += 5
        i += 1
    return {"trajanje": trajanje, "recenice": rec,
            "pjesma": {"od": pjesma[0], "sviranje_do": pjesma[1] - 3, "do": pjesma[1], "naziv": "Bend"}}


# ------------------------------------------------------------------ teme i oznake
def test_teme_na_promjeni_glasa_svake_3_min():
    ref = _ref()
    teme, oznake = ED.teme_i_oznake(ref)
    assert [t["naslov"] for t in teme] == [f"Tema {i + 1}" for i in range(len(teme))]
    assert 4 <= len(teme) <= 6                       # 15 min, tema ~3 min
    starts = {r["s"]: r for r in ref["recenice"]}
    rec = ref["recenice"]
    for a, b in zip(teme, teme[1:]):
        assert a["do"] == b["od"]
        assert b["od"] - a["od"] >= 90
        i = rec.index(starts[b["od"]])
        assert rec[i]["govornik"] != rec[i - 1]["govornik"]          # granica = promjena glasa
        assert not (ref["pjesma"]["od"] - 10 <= b["od"] <= ref["pjesma"]["do"] + 10)
    assert teme[0]["od"] == rec[0]["s"] and teme[-1]["do"] == ref["trajanje"]


def test_oznake_tema_sredina_i_kraj():
    ref = _ref()
    teme, oznake = ED.teme_i_oznake(ref)
    assert [o["t"] for o in oznake] == sorted(o["t"] for o in oznake)
    tem = [o for o in oznake if o["tema"]]
    assert [o["tema"] for o in tem] == list(range(1, len(teme) + 1))
    for o, t in zip(tem, teme):                       # oznaka teme: sredina prve rečenice teme, ne uz početak
        assert o["od"] == t["od"]
        assert o["t"] == pytest.approx(t["od"] + 2.0)
    ostale = [o for o in oznake if not o["tema"]]
    assert len(ostale) >= len(teme)                   # sredina svake teme (+ zadnja minuta)
    assert max(o["t"] for o in oznake) > ref["trajanje"] - 90
    for o in oznake:                                  # svaka oznaka unutar rečenice (riječ, ne stanka)
        assert any(r["s"] <= o["t"] <= r["e"] for r in ref["recenice"])
        assert not (ref["pjesma"]["od"] - 10 <= o["t"] <= ref["pjesma"]["do"] + 10)


def test_tema_od_prvog_glasa():
    """FLEURS: tišina prije prve riječi rečenice — tema i oznaka idu od prvog glasa, ne od početka rečenice."""
    ref = _ref()
    y = np.zeros(int(ref["trajanje"] * SR), np.float32)
    for r in ref["recenice"]:
        a, b = int((r["s"] + 0.7) * SR), int(r["e"] * SR)        # 0,7 s tišine pa govor
        y[a:b] = 0.2
    y[int((ref["recenice"][0]["s"] + 0.2) * SR)] = 0.001          # sitan šum u tišini ne broji se
    teme, oznake = ED.teme_i_oznake(ref, y)
    starts = {r["s"] for r in ref["recenice"]}
    for t in teme:
        assert round(t["od"] - 0.7, 3) in starts
    for o, t in zip([o for o in oznake if o["tema"]], teme):
        assert o["od"] == t["od"]
        assert o["t"] == pytest.approx(t["od"] + (4.0 - 0.7) / 2)   # sredina od prvog glasa do kraja rečenice
    assert ED.prvi_glas(None, 5.0, 9.0) == 5.0


def test_oznaka_u_govoru_ne_u_stanci():
    """M14.2b2: oznaka na sredini rečenice pala je u stanku na zarezu (> 0,3 s, render je reže) → 1 / 25 oznaka
    izrezana. Oznaka ide u najbliži zvučni dio, barem 0,15 s od ruba; kratke rupe (< 0,25 s) ne smetaju."""
    y = np.zeros(int(20 * SR), np.float32)
    rng = np.random.default_rng(1)

    def govor(a, b, r=0.2):
        y[int(a * SR):int(b * SR)] = (rng.standard_normal(int(b * SR) - int(a * SR)) * r).astype(np.float32)

    govor(1.0, 2.9)
    govor(3.6, 6.0)                 # stanka 2,9–3,6 s točno na sredini rečenice 1,0–6,0
    t = ED.u_glasu(y, 1.0, 6.0)
    assert 3.6 + 0.15 - 0.011 <= t <= 6.0 - 0.15 or 1.0 + 0.15 <= t <= 2.9 - 0.15 + 0.011
    assert ED.u_glasu(y, 1.0, 6.0) == pytest.approx(3.75, abs=0.011)      # bliži rub stanke je 3,6 s
    govor(10.0, 13.4)
    y[int(11.6 * SR):int(11.75 * SR)] = 0                                 # rupa 0,15 s (zatvornik) — ne seli
    assert ED.u_glasu(y, 10.0, 13.4) == pytest.approx(11.7)
    assert ED.u_glasu(None, 10.0, 13.4) == pytest.approx(11.7)
    assert ED.u_glasu(np.zeros(SR * 3, np.float32), 0.5, 2.5) == pytest.approx(1.5)   # tišina: sredina


def test_oznaka_teme_preskoci_kratku_recenicu():
    """Prva rečenica teme kraća od 2 s → oznaka u sljedećoj (ne uz rub, gdje render reže stanku)."""
    ref = _ref()
    teme, _ = ED.teme_i_oznake(ref)
    rec = ref["recenice"]
    i = next(j for j, r in enumerate(rec) if r["s"] == teme[1]["od"])
    rec[i]["e"] = rec[i]["s"] + 1.5
    _, oznake = ED.teme_i_oznake(ref)
    o = next(o for o in oznake if o["tema"] == 2)
    assert o["od"] == rec[i]["s"]
    assert o["t"] == pytest.approx((rec[i + 1]["s"] + rec[i + 1]["e"]) / 2)


def test_dodaj_tonove():
    y = np.zeros(10 * SR, np.float32)
    y = ED.dodaj_tonove(y, [{"t": 2.0}, {"t": 7.5}])
    i = int(2.0 * SR)
    seg = y[i:i + int(ED.TON_S * SR)]
    assert np.abs(seg).max() == pytest.approx(ED.TON_RAZINA, rel=0.05)
    f = np.fft.rfftfreq(len(seg), 1 / SR)[np.argmax(np.abs(np.fft.rfft(seg)))]
    assert abs(f - ED.TON_HZ) < 30
    assert np.abs(y[: i - 5]).max() == 0


def test_sendcmd_sat_kamere():
    usta = [("A", 10, 20, 30, 4, 20)]
    govori = {"A": [(1000.0, 1001.0)]}
    bez = ED.sendcmd(usta, govori, 10.0, 2000, 1)
    s_driftom = ED.sendcmd(usta, govori, 10.0, 2000, 1, brzina=1.0001)
    t0 = float(bez.split()[0])
    t1 = float(s_driftom.split()[0])
    assert t0 == pytest.approx(990.0, abs=1e-3)
    assert t1 - t0 == pytest.approx(990.0 * 1e-4, abs=2e-3)     # ~99 ms kasnije u datoteci kamere


def test_bljesak_filter():
    oz = [{"t": 30.0}, {"t": 100.0}, {"t": 5000.0}]
    f = ED.bljesak_filter(oz, pomak=-20.0, brzina=1.0001, trajanje=200.0)
    assert f.startswith("drawbox=") and "t=fill" in f
    # (30 + 20) × 1.0001 = 50,005 → početak pola sličice ranije; 5000 s nije u datoteci
    assert "between(t,49.985,50.065)" in f and f.count("between") == 2
    assert ED.bljesak_filter([], 0, 1, 100) == ""


def test_zvuk_kamera_auto(tmp_path):
    ref = _ref(trajanje=240.0, pjesma=(1000.0, 1001.0))
    rng = np.random.default_rng(1)
    y = np.zeros(int(240 * SR), np.float32)
    for r in ref["recenice"]:                       # „govor": šum oblikovan ovojnicom slogova
        a, b = int(r["s"] * SR), int(r["e"] * SR)
        env = 0.5 + 0.5 * np.sin(2 * np.pi * 4 * np.arange(b - a) / SR)
        y[a:b] = (rng.standard_normal(b - a) * 0.1 * env).astype(np.float32)
    ist = ED.zvuk_kamera_auto(tmp_path, y, ref, 0.0, buka="sinteticka", ispis=lambda *a, **k: None)
    assert set(ist) == set(ED.KAMERE_AUTO)
    for ime, k in ED.KAMERE_AUTO.items():
        e = ist[ime]
        assert e["brzina"] == pytest.approx(1 + k["ppm"] * 1e-6)
        assert e["pomak"] == k["pomak"]
        w = tmp_path / "_auto" / (Path(ime).stem + ".wav")
        n = len(ED._citaj(w))
        assert n / SR == pytest.approx(e["trajanje_datoteke"], abs=0.01)
        assert e["trajanje_datoteke"] == pytest.approx((e["do"] - e["od"]) * e["brzina"], abs=0.01)
    # široka kamera se ugasi prije kraja diktafona (−180 s razmjerno kratkoj epizodi)
    assert ist["GOPR0001.MP4"]["do"] < 240.0 < ist["MVI_0001.MP4"]["do"]


def _govor(ref, trajanje, sjeme=1):
    """„Govor": šum oblikovan ovojnicom slogova u rečenicama reference."""
    rng = np.random.default_rng(sjeme)
    y = np.zeros(int(trajanje * SR), np.float32)
    for r in ref["recenice"]:
        a, b = int(r["s"] * SR), int(r["e"] * SR)
        env = 0.5 + 0.5 * np.sin(2 * np.pi * 4 * np.arange(b - a) / SR)
        y[a:b] = (rng.standard_normal(b - a) * 0.1 * env).astype(np.float32)
    return y


@pytest.mark.parametrize("snr", [10.0, 0.0])
def test_buka_diktafona_snr_u_govornom_pojasu(snr):
    """M20.1b: diktafon u kabini — buka uz zadani SNR u govornom pojasu (na govoru rečenica), bez rezanja vrhova."""
    import mjerenje_sinkro as MS
    ref = _ref(trajanje=240.0, pjesma=(1000.0, 1001.0))
    y = _govor(ref, 240.0)
    redci = []
    z, opis = ED.buka_diktafona(y, ref, snr, buka="unutrasnjost", ispis=lambda *a, **k: redci.append(a[0]))
    assert len(z) == len(y) and z.dtype == np.float32
    assert float(np.abs(z).max()) <= ED.DIKTAFON_VRH + 1e-6          # tutnjava ne reže vrhove
    g = float(np.dot(z, y) / np.dot(y, y))                             # koliko je diktafon smanjen (govor × g)
    b = z - g * y
    akt = MS.aktivni_uzorak(y, ref["recenice"])
    izm = 10 * np.log10(MS.snaga_pojas(g * akt) / MS.snaga_pojas(b[: len(akt)]))
    assert izm == pytest.approx(snr, abs=1.5)
    assert "unutrašnjost" in opis and f"{snr:g} dB" in redci[0]


def test_buka_diktafona_drugi_mikrofon_nego_kamere():
    assert ED.DIKTAFON_KANAL not in {k["kanal"] for k in ED.KAMERE_AUTO.values()}


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_tonovi_u_bucnom_diktafonu(tmp_path):
    """M20.1b: tutnjava auta u diktafonu (0 dB) ne smije sakriti ton oznake od 3 kHz (bez pojasa: 10 dB 2 / 4, 0 dB 0)."""
    ref = _ref(trajanje=240.0, pjesma=(1000.0, 1001.0))
    oz = [{"t": t} for t in (20.5, 60.5, 120.5, 200.5)]
    y = ED.dodaj_tonove(_govor(ref, 240.0), oz)
    z, _ = ED.buka_diktafona(y, ref, 0.0, buka="unutrasnjost", ispis=lambda *a, **k: None)
    ED._wav(tmp_path / "d.wav", z)
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(tmp_path / "d.wav"), "-c:a", "aac", str(tmp_path / "d.m4a")],
                   check=True)
    assert L.tonovi(tmp_path / "d.m4a") == pytest.approx([o["t"] for o in oz], abs=0.006)


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_tonovi_kratki_skok_nije_ton(tmp_path):
    """M20.1b1: u pojasu 1–7 kHz kratki skok oko 3 kHz u govoru (klip1: 12,48 s) prešao je prag; brojio se kao ton,
    pa je pravi ton 0,16 s iza njega bio „prekasno” (lanac: slika − zvuk 162 ms). Ton mora trajati ≥ 40 ms."""
    assert L.tonovi(HERE / "fixtures" / "klip1.mp4") == []
    sr = 16000
    x = (np.random.default_rng(2).standard_normal(int(6 * sr)) * 0.01).astype(np.float32)
    t = np.arange(int(0.02 * sr)) / sr
    x[int(2.84 * sr):int(2.84 * sr) + len(t)] += (0.25 * np.sin(2 * np.pi * ED.TON_HZ * t)).astype(np.float32)
    x = ED.dodaj_tonove(x, [{"t": 3.0}])
    ED._wav(tmp_path / "d.wav", x)
    assert L.tonovi(tmp_path / "d.wav") == pytest.approx([3.0], abs=0.006)


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_zvuk_diktafon_u_buci(tmp_path, monkeypatch):
    """zvuk(…, diktafon_snr=10): buka ide u ZOOM0001.WAV i u referencu; kamere se rade prije buke diktafona."""
    import make_dugi_govor as DG
    ref0 = _ref(trajanje=60.0, pjesma=(1000.0, 1001.0))
    ref0["negovor"] = []

    def napravi(tmp, minuta, sjeme):
        Path(tmp).mkdir(parents=True, exist_ok=True)
        ED._wav(Path(tmp) / "govor.wav", _govor(ref0, 60.0))
        return json.loads(json.dumps(ref0))
    monkeypatch.setattr(DG, "napravi", napravi)
    ref = ED.zvuk(tmp_path / "c", minuta=1, sjeme=3)
    refb = ED.zvuk(tmp_path / "b", minuta=1, sjeme=3, buka="unutrasnjost", diktafon_snr=10.0)
    assert "diktafon_buka" not in ref
    assert refb["diktafon_buka"]["snr_db"] == 10.0 and refb["diktafon_buka"]["kanal"] == ED.DIKTAFON_KANAL
    assert refb["recenice"] == ref["recenice"]
    c = _ff_citaj(tmp_path / "c" / "snimke" / ED.GLAVNI)
    b = _ff_citaj(tmp_path / "b" / "snimke" / ED.GLAVNI)
    assert len(c) == len(b)
    p = ref["pjesma"]
    stanka = slice(int((p["do"] + 0.5) * SR), int((p["do"] + 0.9) * SR))   # iza pljeska, prije iduće rečenice
    assert np.abs(b[stanka]).mean() > 10 * np.abs(c[stanka]).mean() + 1e-4


def _ff_citaj(put):
    p = subprocess.run([FFMPEG, "-v", "error", "-i", str(put), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32)


# ------------------------------------------------------------------ provjere u mjerenju
def test_pogreska_i_provjera_sinkro(tmp_path):
    ist = {"pomak": -23.4, "brzina": 1.000085, "od": -23.4, "do": 3400.0}
    dobro = dict(ist, ime="GOPR0001.MP4", pomak=-23.401, brzina=1.000085)
    assert L.pogreska_ms(dobro, ist) < 2
    bez_drifta = dict(dobro, brzina=1.0)
    assert L.pogreska_ms(bez_drifta, ist) > 250              # 85 ppm × ~57 min
    ref = {"kamere": {"GOPR0001.MP4": ist}}
    (tmp_path / "sinkro.json").write_text(json.dumps({"izvori": [dobro]}), encoding="utf-8")
    p = L.provjera_sinkro(tmp_path, ref)
    assert p[0]["ok"] and "drift +85 ppm" in p[0]["opis"]
    (tmp_path / "sinkro.json").write_text(json.dumps({"izvori": [bez_drifta]}), encoding="utf-8")
    assert not L.provjera_sinkro(tmp_path, ref)[0]["ok"]
    # bez kamera u referenci: stari stalni pomaci (M7.3), samo pomak
    (tmp_path / "sinkro.json").write_text(json.dumps({"izvori": [
        {"ime": n, "pomak": k["pomak"]} for n, k in ED.KAMERE.items()]}), encoding="utf-8")
    assert all(x["ok"] for x in L.provjera_sinkro(tmp_path))


def test_upisi_teme(tmp_path):
    (tmp_path / "rezija.json").write_text(json.dumps({"pocetak": 2.5}), encoding="utf-8")
    (tmp_path / "analiza.json").write_text(json.dumps({"tisine": [1]}), encoding="utf-8")
    ref = {"teme": [{"od": 0.5, "do": 180.0, "naslov": "Tema 1"}, {"od": 180.0, "do": 400.0, "naslov": "Tema 2"}]}
    assert L.upisi_teme(ref, tmp_path) == 2
    an = json.loads((tmp_path / "analiza.json").read_text(encoding="utf-8"))
    assert an["tisine"] == [1]
    assert an["teme"][0]["od"] == 0.0 and an["teme"][1]["od"] == 177.5


def test_kamera_prati_govornika(tmp_path):
    ref = _ref(trajanje=120.0, pjesma=(1000.0, 1001.0))
    # program: glas 1 → MVI, glas 2 → mobitel; svaka rečenica traje 5 s s razmakom
    shots = []
    for r in ref["recenice"]:
        kam = "MVI_0001.MP4" if r["govornik"] == 1 else "VID_ivan.mp4"
        shots.append({"od": r["s"], "do": r["s"] + 5, "kamera": kam, "uloga": "krupni"})
    (tmp_path / "rezija.json").write_text(json.dumps({"pocetak": 0.0, "kadrovi": shots}), encoding="utf-8")
    p = L.provjera_kamera_govornik(ref, tmp_path)[0]
    assert p["ok"] and p["udio"]["svoja"] == 1.0
    for s in shots:                                       # sve zamijenjeno: tuđi krupni
        s["kamera"] = "VID_ivan.mp4" if s["kamera"] == "MVI_0001.MP4" else "MVI_0001.MP4"
    (tmp_path / "rezija.json").write_text(json.dumps({"pocetak": 0.0, "kadrovi": shots}), encoding="utf-8")
    p = L.provjera_kamera_govornik(ref, tmp_path, fleurs=True)[0]
    assert not p["ok"] and p["udio"]["tudja"] == 1.0 and p["informativno"]


def test_poglavlja_txt(tmp_path):
    f = tmp_path / "p.txt"
    f.write_text("00:00 Tema 1\n03:05 Tema 2\n1:02:03 Pjesma: Bend\n", encoding="utf-8")
    assert L.poglavlja_txt(f) == [(0, "Tema 1"), (185, "Tema 2"), (3723, "Pjesma: Bend")]


def _video_s_oznakama(path, bljeskovi_s, tonovi_s, trajanje=12.0, fps=30):
    """Mali video: siva slika s bijelim sličicama (bljeskovi) i šum + ton 3 kHz (tonovi)."""
    en = "+".join(f"between(t,{b - 0.5 / fps:.3f},{b + 0.07:.3f})" for b in bljeskovi_s)
    sr = 48000
    rng = np.random.default_rng(3)
    x = (rng.standard_normal(int(trajanje * sr)) * 0.03).astype(np.float32)
    n = int(ED.TON_S * sr)
    t = np.arange(n) / sr
    ton = (0.25 * np.minimum(1, np.minimum(t, ED.TON_S - t) / 0.005) * np.sin(2 * np.pi * ED.TON_HZ * t)).astype(np.float32)
    for s in tonovi_s:
        i = int(s * sr)
        x[i:i + n] += ton
    wav = path.with_suffix(".raw")
    wav.write_bytes(x.tobytes())
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x606060:s=320x180:r={fps}:d={trajanje}",
                    "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", str(wav),
                    "-vf", f"drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='{en}'",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(path)], check=True)
    wav.unlink()


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_bljeskovi_i_tonovi_u_videu(tmp_path):
    v = tmp_path / "reel_v1.mp4"
    _video_s_oznakama(v, [2.0, 6.0, 9.5], [2.01, 6.0, 9.48])
    bl, fps = L.bljeskovi(v)
    to = L.tonovi(v)
    assert fps == 30
    assert bl == pytest.approx([2.0, 6.0, 9.5], abs=0.034)
    assert to == pytest.approx([2.01, 6.0, 9.48], abs=0.006)
    assert len(L.parovi(bl, to)) == 3


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
@pytest.mark.parametrize("kasni, ok", [(0.0, True), (0.12, False)])
def test_provjera_oznake(tmp_path, monkeypatch, kasni, ok):
    """Slika 120 ms iza zvuka (sat kamere zanemaren) → pada; poglavlja na početku teme prolaze."""
    oznake = [{"t": 100.0, "tema": 1, "od": 99.0}, {"t": 150.0, "tema": None}, {"t": 300.0, "tema": 2, "od": 297.5}]
    fin = [0.9, 4.0, 8.4]                     # gdje su oznake u gotovom videu (zvuk)
    (tmp_path / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
    # preslikavanje izvor → gotov video (rezovi rendera) samo povezuje bljesak s oznakom; ovdje približno
    monkeypatch.setattr(L, "u_gotovom_videu", lambda proj, ts: [f + 0.3 for f in fin])
    # od početka teme 2 (297,5 s) do oznake (300 s) render je zadržao 1,6 s (izrezana stanka prije prve riječi)
    monkeypatch.setattr(L, "zadrzano", lambda proj, parovi: [0.9, 1.6])
    _video_s_oznakama(tmp_path / "reel_v1.mp4", [f + kasni for f in fin], fin)
    (tmp_path / "reel_v1.poglavlja.txt").write_text("00:00 Tema 1\n00:05 Pjesma: Bend\n00:06 Tema 2\n",
                                                    encoding="utf-8")
    p = L.provjera_oznake({"oznake": oznake}, tmp_path)
    assert p[0]["ok"] is ok
    assert "3/3 oznaka" in p[0]["opis"]
    assert p[1]["ok"], p[1]["opis"]
    assert p[1]["razmak_s"][1] == pytest.approx(8.4 - 1.6 - 6 + kasni, abs=0.04)   # tema 2 počinje na 6,8 s
    # oznaka izrezana s govorom → pada (oznake su usred rečenice, render ih mora zadržati)
    monkeypatch.setattr(L, "u_gotovom_videu", lambda proj, ts: [fin[0], None, fin[2]])
    p = L.provjera_oznake({"oznake": oznake}, tmp_path)
    assert not p[0]["ok"] and "1 izrezano" in p[0]["opis"] and p[1]["ok"]
    monkeypatch.setattr(L, "u_gotovom_videu", lambda proj, ts: fin)
    # poglavlje teme 2 iza početka teme (00:08 > 6,8 s) ili sekundu prerano (00:05) → pada
    for krivo in ("00:08", "00:05"):
        (tmp_path / "reel_v1.poglavlja.txt").write_text(f"00:00 Tema 1\n00:04 Pjesma: Bend\n{krivo} Tema 2\n",
                                                        encoding="utf-8")
        assert not L.provjera_oznake({"oznake": oznake}, tmp_path)[1]["ok"], krivo


@pytest.mark.skipif(not FFMPEG, reason="treba ffmpeg")
def test_provjera_oznake_najava_pjesme(tmp_path, monkeypatch):
    """M14.2b2 (lanac 60 min, FLEURS: „Tema 7: nema poglavlja"): tema počne 1,5 s govora prije pjesme →
    poglavlje pjesme mora biti na početku teme, a „Tema 2" iza pjesme (ne „(nastavak)", ne nestati)."""
    oznake = [{"t": 100.0, "tema": 1, "od": 99.0}, {"t": 150.0, "tema": None}, {"t": 300.0, "tema": 2, "od": 297.5}]
    ref = {"oznake": oznake, "pjesma": {"od": 299.0, "do": 420.0},
           "teme": [{"od": 99.0, "do": 297.5}, {"od": 297.5, "do": 600.0}]}
    fin = [0.9, 4.0, 8.4]
    (tmp_path / "rezija.json").write_text(json.dumps({"pocetak": 0.0}), encoding="utf-8")
    monkeypatch.setattr(L, "u_gotovom_videu", lambda proj, ts: fin)
    monkeypatch.setattr(L, "zadrzano", lambda proj, parovi, *a: [0.9, 1.6] if parovi == [(99.0, 100.0), (297.5, 300.0)]
                        else [b - a_ for a_, b in parovi])
    assert L.najava_pjesme(ref, tmp_path, [o for o in oznake if o["tema"]]) == {2}
    _video_s_oznakama(tmp_path / "reel_v1.mp4", fin, fin)
    pog = tmp_path / "reel_v1.poglavlja.txt"
    pog.write_text("00:00 Tema 1\n00:06 Pjesma: Bend\n00:40 Tema 2\n", encoding="utf-8")
    p = L.provjera_oznake(ref, tmp_path)
    assert p[1]["ok"], p[1]["opis"]
    assert p[1]["razmak_s"][1] == pytest.approx(0.8, abs=0.04)        # tema 2 počinje na 6,8 s, pjesma na 00:06
    for krivo in ("00:00 Tema 1\n00:06 Pjesma: Bend\n00:40 Tema 2 (nastavak)\n",   # stari epizoda.slozi
                  "00:00 Tema 1\n00:08 Pjesma: Bend\n00:40 Tema 2\n",              # pjesma iza najave
                  "00:00 Tema 1\n00:06 Tema 2\n00:20 Pjesma: Bend\n"):             # Tema 2 nije iza pjesme
        pog.write_text(krivo, encoding="utf-8")
        assert not L.provjera_oznake(ref, tmp_path)[1]["ok"], krivo
    # izrezana oznaka se imenuje (koja tema, vrijeme izvora)
    monkeypatch.setattr(L, "u_gotovom_videu", lambda proj, ts: [fin[0], None, fin[2]])
    assert "izrezano s govorom: sredina 2:30" in L.provjera_oznake(ref, tmp_path)[0]["opis"]


def test_potvrdi_pokusaje(tmp_path):
    ed = {"odsjecci": [{"id": 1, "zadrzi": False, "napomena": "ponovljeno u #2? (auto)"},
                       {"id": 2, "zadrzi": True}, {"id": 3, "zadrzi": False, "napomena": "samo poštapalice (auto)"}]}
    (tmp_path / "edit.json").write_text(json.dumps(ed), encoding="utf-8")
    assert L.potvrdi_pokusaje(tmp_path) == 1
    o = json.loads((tmp_path / "edit.json").read_text(encoding="utf-8"))["odsjecci"]
    assert o[0]["zadrzi"] and "napomena" not in o[0] and not o[2]["zadrzi"]


def test_workflow_auto():
    y = (HERE.parent / ".github" / "workflows" / "lanac.yml").read_text(encoding="utf-8")
    assert "--auto" in y and "demand_izvor" in y and "_auto" in y
    # M20.1b: bučni diktafon — ručni ulaz, DEMAND u predmemoriji i bez kamera
    assert "diktafon_buka:" in y and "--diktafon-buka" in y and "env.DIKTAFON_BUKA != ''" in y
    # M20.1b5: PR vrti diktafon na 10 dB (b2–b4 prošli), mjesečno i ručno bez ulaza čist diktafon
    assert "DIKTAFON_BUKA: ${{ inputs.diktafon_buka || (github.event_name == 'pull_request' && '10' || '') }}" in y


def test_zasto_izrezano(tmp_path):
    """M14.2b3 (lanac 60 min, FLEURS: „1 izrezano s govorom: Tema 7 29:51", artefakt CI-ja nedostupan): uz izrezanu
    oznaku log kaže što je oko nje — riječi, odsječak (izbačen s napomenom), pjesma, najbliži rezovi."""
    words = [{"w": w, "s": 10.0 + i * 0.4, "e": 10.3 + i * 0.4} for i, w in enumerate("jedan dva tri četiri".split())]
    words += [{"w": w, "s": 20.0 + i * 0.4, "e": 20.3 + i * 0.4} for i, w in enumerate("pet šest sedam".split())]
    (tmp_path / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    (tmp_path / "project.json").write_text(json.dumps({"fps": 30, "duration": 60.0}), encoding="utf-8")
    edit = {"odsjecci": [{"id": 1, "od": 10.0, "do": 11.5, "tekst": "jedan dva tri četiri", "zadrzi": True},
                         {"id": 2, "od": 20.0, "do": 21.1, "tekst": "pet šest sedam", "zadrzi": False,
                          "napomena": "ponovljeno u #1? (auto)"}],
            "nastupi": [{"id": "P1", "od": 30.0, "do": 50.0, "zadrzi": True}]}
    (tmp_path / "edit.json").write_text(json.dumps(edit), encoding="utf-8")
    assert L.u_gotovom_videu(tmp_path, [20.5]) == [None]
    z = L.zasto_izrezano(tmp_path, 20.5, poc=100.0)
    assert "riječi ±1.5 s: 3 „pet šest sedam“" in z
    assert "odsječak #2 2:00.0–2:01.1 izbačen (ponovljeno u #1? (auto))" in z   # vrijeme diktafona (+ poc)
    assert "pjesma P1 2:10.0–2:30.0" in z
    assert "rez prije 1:50.0–1:51.6, sljedeći od 2:10.0" in z   # odsječak 1 (+ rub 0,12 s)
    z = L.zasto_izrezano(tmp_path, 15.0)
    assert "riječi ±1.5 s: 0" in z and "nijedan odsječak (prethodni do 0:11.5, sljedeći od 0:20.0)" in z
    # M14.2b4: izbačene riječi zadržanog odsječka (run 48325373569: „mm" u „35 mm" kao poluglas)
    edit["odsjecci"][0]["izbaci"] = ["tri"]
    (tmp_path / "edit.json").write_text(json.dumps(edit), encoding="utf-8")
    assert "odsječak #1 0:10.0–0:11.5 zadržan, izbaci tri" in L.zasto_izrezano(tmp_path, 10.9)
