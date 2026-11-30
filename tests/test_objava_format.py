"""M6.4a: tekstovi za objavu po formatu samog videa, ne projekta.

Uspravni isječak (9:16) iz vodoravne epizode (project.json 16:9) mora dobiti Instagram, TikTok i YouTube Shorts;
vodoravni isječak samo YouTube; stari objava.json s krivim formatom se popravi (osim kad je Marko sam birao mreže).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import objava as O  # noqa: E402
from common import ffmpeg  # noqa: E402

SRT = """1
00:00:00,000 --> 00:00:02,000
Klima u Renaultu 4 nikad nije radila.
"""

TEKST = {
    "instagram": {"opis": "Renault 4 i klima — priča iz Sunčani4M. 🚗\n\nPošalji nekome tko vozi stari auto.",
                  "hashtagovi": ["#renault4", "#podcast", "#kutina"]},
    "tiktok": {"opis": "Je li tvoj stari auto imao klimu? 🚗", "hashtagovi": ["#renault4", "#podcast", "#auto"]},
    "youtube": {"naslov": "Klima u Renaultu 4 nikad nije radila", "opis": "Isječak iz podcasta Sunčani4M.",
                "hashtagovi": ["#renault4", "#shorts"]},
}


def run(*args, env=None, code=0):
    r = subprocess.run([sys.executable, str(SCRIPTS / "objava.py"), *map(str, args)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=env)
    if code is not None:
        assert r.returncode == code, f"objava.py {args} → {r.returncode}:\n{r.stdout}\n{r.stderr}"
    return r


def save(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def klip(path, w, h, dur=2.0):
    subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x336699:s={w}x{h}:d={dur}:r=10",
                    "-pix_fmt", "yuv420p", str(path)], check=True)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import os
    podaci = tmp_path / "podaci"
    monkeypatch.setenv("SHOFE_PODACI", str(podaci))
    e = dict(os.environ)
    e["SHOFE_PODACI"] = str(podaci)
    return e


@pytest.fixture()
def epizoda(tmp_path):
    """Vodoravna epizoda (16:9, više kamera) s uspravnim K1, vodoravnim K2 i K3 bez datoteke za ffprobe."""
    proj = tmp_path / "Sunčani4M ep12"
    (proj / "isjecci").mkdir(parents=True)
    save(proj / "project.json", {"format": "16:9", "width": 1920, "height": 1080, "podcast": True})
    save(proj / "sinkro.json", {"izvori": []})
    klip(proj / "isjecci" / "K1_klima.mp4", 108, 192)
    klip(proj / "isjecci" / "K2_siroko.mp4", 192, 108)
    (proj / "isjecci" / "K3_prazno.mp4").write_bytes(b"")   # ffprobe ne zna → zapis rendera
    for k in ("K1_klima", "K2_siroko", "K3_prazno"):
        (proj / "isjecci" / f"{k}.srt").write_text(SRT, encoding="utf-8-sig")
    save(proj / "isjecci.json", {"isjecci": [
        {"id": "K1", "naslov": "Klima u R4", "hook": "Klima nikad nije radila",
         "render": {"datoteka": "isjecci/K1_klima.mp4", "trajanje": 42.0, "hook": "Klima nikad nije radila",
                    "oblik": "9:16"}},
        {"id": "K2", "naslov": "Široko", "hook": "Široki kadar",
         "render": {"datoteka": "isjecci/K2_siroko.mp4", "trajanje": 40.0, "hook": "Široki kadar",
                    "oblik": "1920x1080"}},
        {"id": "K3", "naslov": "Uspravno bez probe", "hook": "Zapis rendera",
         "render": {"datoteka": "isjecci/K3_prazno.mp4", "trajanje": 35.0, "hook": "Zapis rendera",
                    "oblik": "1080x1920"}},
    ]})
    return proj


def test_oblik_u_format():
    assert O.oblik_u_format(1080, 1920) == "9:16"
    assert O.oblik_u_format(1920, 1080) == "16:9"
    assert O.oblik_u_format(1080, 1080) == "1:1"
    assert O.oblik_u_format(1080, 1060) == "1:1"
    assert O.oblik_u_format(0, 1080) is None


def test_format_iz_datoteke_pa_zapisa_pa_projekta(epizoda):
    assert O.format_videa(epizoda, "isjecci/K1_klima.mp4") == "9:16"
    # datoteka ima prednost pred krivim zapisom
    assert O.format_videa(epizoda, "isjecci/K2_siroko.mp4", "9:16") == "16:9"
    assert O.format_videa(epizoda, "isjecci/K3_prazno.mp4", "1080x1920") == "9:16"
    assert O.format_videa(epizoda, "isjecci/K3_prazno.mp4", "9:16") == "9:16"
    assert O.format_videa(epizoda, "isjecci/K3_prazno.mp4") == "16:9"           # projekt
    assert O.format_videa(epizoda, "isjecci/nema.mp4", "pokvareno") == "16:9"


def test_uspravni_isjecak_iz_vodoravne_epizode(epizoda, env):
    run(epizoda, "isjecci", env=env, code=1)   # tekstovi još fale
    d = load(epizoda / "objava.json")["videi"]
    assert d["K1"]["format"] == "9:16" and d["K1"]["trajanje"] == 42.0
    assert d["K1"]["mreze_popis"] == ["instagram", "tiktok", "youtube"]
    assert d["K3"]["format"] == "9:16" and d["K3"]["mreze_popis"] == ["instagram", "tiktok", "youtube"]
    assert d["K2"]["format"] == "16:9" and d["K2"]["mreze_popis"] == ["youtube"]
    for k in ("K1", "K2", "K3"):
        assert "podcast" not in d[k]["mreze_popis"] and d[k]["vrsta"] == "isjecak"
    ob = load(epizoda / "objava.json")
    for k in ("K1", "K3"):
        ob["videi"][k]["mreze"] = json.loads(json.dumps(TEKST))
    ob["videi"]["K2"]["mreze"] = {"youtube": dict(TEKST["youtube"], hashtagovi=["#renault4"])}
    save(epizoda / "objava.json", ob)
    run(epizoda, "isjecci", env=env, code=0)
    txt = (epizoda / "isjecci" / "K1_klima.objava.txt").read_text(encoding="utf-8-sig")
    assert "=== INSTAGRAM ===" in txt and "=== TIKTOK ===" in txt and "=== YOUTUBE (Shorts) ===" in txt
    txt2 = (epizoda / "isjecci" / "K2_siroko.objava.txt").read_text(encoding="utf-8-sig")
    assert "=== YOUTUBE (video) ===" in txt2 and "INSTAGRAM" not in txt2


def test_stari_objava_json_s_krivim_formatom_se_popravi(epizoda, env):
    """objava.json iz 0.58 (format projekta 16:9 za uspravni isječak): mreže se dopune, YouTube tekst ostane."""
    save(epizoda / "objava.json", {"serija": None, "videi": {
        "K1": {"video": "isjecci/K1_klima.mp4", "vrsta": "isjecak", "trajanje": 42.0, "format": "16:9",
               "mreze_popis": ["youtube"], "mreze": {"youtube": TEKST["youtube"]}},
        "K3": {"video": "isjecci/K3_prazno.mp4", "vrsta": "isjecak", "trajanje": 35.0, "format": "16:9",
               "mreze_popis": ["youtube"], "mreze_izabrane": True, "mreze": {"youtube": TEKST["youtube"]}},
    }})
    r = run(epizoda, "K1,K3", env=env, code=1)
    d = load(epizoda / "objava.json")["videi"]
    assert d["K1"]["format"] == "9:16"
    assert d["K1"]["mreze_popis"] == ["instagram", "tiktok", "youtube"]
    assert d["K1"]["mreze"]["youtube"]["naslov"] == TEKST["youtube"]["naslov"]   # Claudeov tekst ostao
    assert d["K1"]["mreze"]["instagram"]["opis"] == ""
    assert "instagram" in r.stdout.lower()
    # Marko je sam izabrao mreže (--mreze) → ostaje njegov izbor
    assert d["K3"]["format"] == "9:16" and d["K3"]["mreze_popis"] == ["youtube"]


def test_kartica_na_stranici_pokazuje_shorts(epizoda, env):
    import stranica
    run(epizoda, "isjecci", env=env, code=1)
    ob = load(epizoda / "objava.json")
    ob["videi"]["K1"]["mreze"] = json.loads(json.dumps(TEKST))
    ob["videi"]["K2"]["mreze"] = {"youtube": dict(TEKST["youtube"], hashtagovi=["#renault4"])}
    save(epizoda / "objava.json", ob)
    t = stranica.tekstovi_objave(epizoda)
    assert [m["ime"] for m in t["K1"]["mreze"]] == ["Instagram", "TikTok", "YouTube Shorts"]
    assert [m["ime"] for m in t["K2"]["mreze"]] == ["YouTube"]
