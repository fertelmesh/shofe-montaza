"""M13.2: demo za pregled M13 (tests/make_demo_m13.py) — iz spremljenih mjerenja, bez Claudea i bez interneta."""
import html
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import make_demo_m13 as D  # noqa: E402


def test_pisci_stare_i_nove_upute():
    vrste = [v for _, _, v in D.PISCI]
    assert vrste == ["stare", "nove", "nove"]
    # usporedba istog modela: stari i novi Sonnet
    assert "sonnet" in D.PISCI[0][0] and "sonnet" in D.PISCI[1][0] and "opus" in D.PISCI[2][0]
    for ime, _, vrsta in D.PISCI:
        t = D.tekstovi(ime)
        assert t["ime"] == ime
        for cid in D.ISJECCI:
            mreze = t["videi"][cid]["mreze"]
            assert set(mreze) == {"instagram", "tiktok", "youtube"}
            pres = D.presude(ime, cid)
            assert len(pres) == 2                       # oba suca
            if vrsta == "nove":                         # novi pisci prolaze kod oba suca na sva tri isječka
                assert all(D.prolazi(o) for _, o in pres), (ime, cid)
    # stari Sonnet ne prolazi ni na jednom isječku ni kod jednog suca
    assert not any(D.prolazi(o) for cid in D.ISJECCI for _, o in D.presude(D.PISCI[0][0], cid))


def test_mreza_presude():
    assert D.mreza_presude("Na TikToku je odgovor izrečen Markovim glasom") == "tiktok"
    assert D.mreza_presude("govornik se na Instagramu ne spominje") == "instagram"
    assert D.mreza_presude("#korupcija (Instagram, TikTok i YouTube Shorts)") is None
    assert D.mreza_presude("istraga se spominje samo za FIFA-u") is None


def test_cist_tekst_presude():
    assert D._cist("Naslov: Nogomet i korupcija: istraga u FIFA-i i HNS-u") == "Nogomet i korupcija: istraga u FIFA-i i HNS-u"
    assert D._cist("„Kad troši.”") == "Kad troši."
    assert D._cist("#korupcija (hashtag u Instagram, TikTok i YouTube Shorts tekstu)") == "#korupcija"


def test_oznaci():
    h, n = D.oznaci("Nogomet <je> SINONIM za korupciju.", [(1, "sinonim za"), (2, "nema"), (3, "za korupciju")])
    assert "<mark>SINONIM za<sup>1</sup></mark>" in h
    assert "&lt;je&gt;" in h                           # tekst je escapan
    assert n == [1, 3]                                  # 3 se preklapa s 1: nađen, ali ne označen ponovno
    assert h.count("<mark>") == 1
    h, n = D.oznaci("bez ičega", [])
    assert h == "bez ičega" and n == []


def test_netocnosti_starog_pisca_oznacene_na_pravoj_mrezi():
    ime = D.PISCI[0][0]
    net = D.netocnosti(ime, "K4")
    assert len(net) >= 3
    sin = next(x for x in net if x["tekst"].startswith("Nogomet je postao sinonim"))
    assert sin["vrsta"] == "pripisano" and len(sin["suci"]) == 2 and sin["mreza"] == "instagram"
    # „Kad troši." sudac je našao na TikToku — Instagram ga ima u ispravnoj rečenici i ne smije biti označen
    k9 = D.netocnosti(ime, "K9")
    kad = next(x for x in k9 if x["tekst"] == "Kad troši.")
    assert kad["mreza"] == "tiktok"
    h, _, _ = D._stupac_teksta(ime, "Stare", "stare", "K9", [0])
    ig = h.split("TIKTOK")[0]
    tt = h.split("TIKTOK")[1].split("YOUTUBE")[0]
    assert "kad troši." in ig and "<mark>kad troši" not in ig
    assert "<mark>Kad troši.<sup>" in tt


def test_skoro_sve_netocnosti_oznacene_u_tekstu():
    nadjeno = ukupno = 0
    for cid in D.ISJECCI:
        brojac = [0]
        for ime, naziv, vrsta in D.PISCI:
            _, net, nadjeni = D._stupac_teksta(ime, naziv, vrsta, cid, brojac)
            ukupno += len(net)
            nadjeno += sum(x["n"] in nadjeni for x in net)
    # svaka presuda osim jedne pokazuje na mjesto u tekstu; ta jedna (K4, Sonnet-sudac) je prepričana
    # („istraga … je konačno krenula" za „o istrazi …"), pa stoji samo u bilješkama s napomenom
    assert ukupno >= 8 and nadjeno >= ukupno - 1


def test_naslovi_stari_i_novi_za_isti_trenutak():
    r = D.naslovi("K3")
    assert r[0]["stare"] and r[0]["naslov"] == "Dayton skuhan u stranim kuhinjama"
    assert all(p["objavio"] == "ne" for _, p in r[0]["presude"]) and len(r[0]["presude"]) == 2
    nove = [x for x in r if not x["stare"]]
    assert len(nove) >= 3 and all(x["pisac"].startswith("m13c_") for x in nove)
    assert all(len(x["presude"]) == 2 for x in nove)
    assert not any(x["hook"] == "BiH nije protektorat" for x in nove)
    for cid in D.ISJECCI:
        assert len(D.naslovi(cid)) >= 3


def test_pocetak():
    assert D.pocetak("K4").startswith("„Tužno je što takav sport")
    assert D.pocetak("K4").endswith("…“") and len(D.pocetak("K4")) <= 52
    assert D.pocetak("K9", 200) == "„U mnogim vas zemljama, ako niste uhvaćeni u počinjenju kaznenog djela neće pitati " \
                                   "kako ste došli do novca i kupili imovinu nekretninu na primjer.“"


def test_isjecci_u_m12():
    pr = D.isjecci_u_m12()
    assert [c for c, _, _ in pr] == list(D.ISJECCI)
    assert pr[0] == ("K4", 11.0, pytest.approx(59.7))
    assert pr[1][1] == pytest.approx(pr[0][2] + 5.0)
    kraj = pr[-1][2] + 6.0
    D.isjecci_u_m12(kraj + 0.3)
    with pytest.raises(SystemExit):
        D.isjecci_u_m12(kraj + 5)


def test_rezultati_iz_presuda():
    r = D.rezultati()
    assert all(x == 0 for a, v in r["stare"].items() if "sonnet" in a for x in v)
    assert min(x for v in r["nove"].values() for x in v) >= 2
    assert sorted(r["naslovi"]["nove"].values()) == [[21, 25], [23, 25]]
    assert sorted(r["naslovi"]["stare"].values()) == [[24, 49], [33, 49]]
    kraj = D.kartica_kraj(r)
    assert "0–3 / 3" in kraj and "2–3 / 3" in kraj and "Hrvatski zastupnik u EP-u" in kraj


def test_stranica_isjecka_ima_sve_tekstove():
    for i, cid in enumerate(D.ISJECCI, 1):
        h = D.stranica_isjecka(cid, i, 3)
        assert f"ISJEČAK {i} / 3" in h
        assert html.escape(D._srt_tekst(D.kontekst()[cid]["srt"]), quote=False)[:80] in h
        bez = h.replace("<mark>", "").replace("</mark>", "")
        import re
        bez = re.sub(r"<sup>\d+</sup>", "", bez)
        for ime, _, _ in D.PISCI:
            for m in D.tekstovi(ime)["videi"][cid]["mreze"].values():
                assert html.escape(m["opis"], quote=False) in bez, (ime, cid)
                assert " ".join(m["hashtagovi"]) in bez


def test_kadar_isjecka_samo_nove_upute():
    h = D.kadar_isjecka("K3", 2, 3)
    assert "STARE" not in h and h.count("class='post'") == 2
    assert "M13_K3.png" in h


def _ima_playwright():
    try:
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="treba ffmpeg")
def test_dio_isjecka_kadar(tmp_path):
    from PIL import Image
    m12 = tmp_path / "m12.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=720x1280:r=30:d=4",
                    "-f", "lavfi", "-i", "sine=f=440:d=4", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(m12)], check=True)
    png = tmp_path / "k.png"
    Image.new("RGB", (D.W, D.H), (17, 22, 29)).save(png)
    out = tmp_path / "v.mp4"
    D.dio_isjecka(m12, 1.0, 3.0, png, out)
    assert D.dur(out) == pytest.approx(1.9, abs=0.15)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                        "-of", "json", str(out)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    assert (s["width"], s["height"]) == (D.W, D.H)
    f = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", str(f)], check=True)
    im = Image.open(f).convert("RGB")
    assert im.getpixel((D.LW // 2, D.H // 2))[0] > 180          # isječak lijevo
    assert im.getpixel((D.LW + 300, D.H // 2))[0] < 60           # kadar s tekstom desno


@pytest.mark.skipif(not _ima_playwright(), reason="treba Playwright")
def test_slika_isjecka_se_iscrta(tmp_path):
    from PIL import Image
    try:
        png = D.snimi([("K9", D.stranica_isjecka("K9", 3, 3))], tmp_path, (2200, 900), D.CSS_STR, full=True)[0]
    except Exception as e:  # noqa: BLE001 — Chromium nije instaliran
        pytest.skip(f"Chromium: {e}")
    w, h = Image.open(png).size
    assert w == 2200 and h > 1200


def test_demo_datoteke():
    for ime in ("M13_tekstovi.mp4", "M13_K4.png", "M13_K3.png", "M13_K9.png"):
        p = D.DEMO / ime
        assert p.exists() and p.stat().st_size / 1e6 <= D.MAX_MB, ime
    readme = (D.DEMO / "README.md").read_text(encoding="utf-8")
    assert "M13_tekstovi.mp4" in readme and "make_demo_m13.py" in readme and "#157" in readme
    assert not list(D.DEMO.glob("M12_*")) and not list(D.DEMO.glob("M11_*"))
