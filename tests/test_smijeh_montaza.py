"""M16.3c: smijeh iza poante ostaje u montaži, isječcima i „skrati".

Rezanje pauza zadržava samo riječi (+ 0,12 s), a smijeh iza poante je u pauzi → bio je izrezan. Sad
edit.json "smijeh" (plan.py ga prepiše iz analiza.json "zvukovi") produlji raspon iza zadnje zadržane riječi
kroz smijeh koji tu počne (render.build_cuts, smijeh.rep_iza), a isječci i „skrati" to znaju.
Bez interneta i bez modela (smijeh je zadan u analiza.json / edit.json)."""
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import isjecci as IS  # noqa: E402
import render  # noqa: E402
import serija  # noqa: E402
import skrati as sk  # noqa: E402
import smijeh  # noqa: E402

# SHOFE_POLUGLASOVI=0: „riječi” su ovdje čisti tonovi od 160 Hz — za model poluglasa to je razvučen samoglasnik
# (od 0.99.30 nađe 3 lažna „eee” od 0,1–0,2 s i skrati video); ovdje se mjeri samo smijeh.
ENV = dict(os.environ, PYTHONUTF8="1", SHOFE_ZVUKOVI="0", SHOFE_POLUGLASOVI="0")
ST = {"rezanje": [0.05, 0.12]}


def mk(texts, gap=0.3, start=0.2):
    """Rečenice → riječi (0,4 s riječ, 0,05 s razmak), `gap` s između rečenica (broj ili popis)."""
    words, t = [], start
    gaps = gap if isinstance(gap, list) else [gap] * len(texts)
    for txt, g in zip(texts, gaps):
        for tok in txt.split():
            words.append({"w": tok, "s": round(t, 3), "e": round(t + 0.4, 3)})
            t += 0.45
        t += g
    return words


def edit_iz(words, smijesi=None):
    segs, cur = [], [0]
    for i in range(1, len(words)):
        if words[i]["s"] - words[i - 1]["e"] > 0.3:
            segs.append(cur)
            cur = []
        cur.append(i)
    segs.append(cur)
    e = {"stil": "cisto", "odsjecci": [{"id": k + 1, "od": words[g[0]]["s"], "do": words[g[-1]]["e"],
                                         "tekst": " ".join(words[i]["w"] for i in g), "zadrzi": True}
                                        for k, g in enumerate(segs)]}
    if smijesi is not None:
        e["smijeh"] = [{"od": a, "do": b} for a, b in smijesi]
    return e


# ---------------------------------------------------------------- smijeh.rep_iza
def test_rep_iza():
    # rep_iza dobije (od, kraj_repa) iz iz_edita; bez ruba iz glasnoće kraj_repa = nađeni kraj − 0,75 s
    sm = lambda od, do: smijeh.iz_edita({"smijeh": [{"od": od, "do": do}]})  # noqa: E731
    assert smijeh.rep_iza(10.0, sm(8.5, 13.0)) == pytest.approx(12.25)
    assert smijeh.rep_iza(10.0, sm(9.0, 20.0)) == pytest.approx(10.0 + smijeh.REP_MAX)
    assert smijeh.rep_iza(10.0, sm(9.0, 20.0), sljedeca=11.2) == pytest.approx(11.2)   # nikad preko sljedeće riječi
    # sljedeća riječ prije nego što je smijeh mogao početi (nađeni počinje ~2 s rano): pauza prije poante
    assert smijeh.rep_iza(10.0, sm(9.5, 16.0), sljedeca=10.4) == 10.0
    assert smijeh.rep_iza(10.0, sm(11.6, 14.0)) == 10.0          # počne predaleko iza riječi: nije njen smijeh
    assert smijeh.rep_iza(10.0, sm(5.0, 10.5)) == 10.0           # završi (− odmak) prije kraja riječi
    assert smijeh.rep_iza(10.0, []) == 10.0
    assert smijeh.iz_edita({"smijeh": [{"od": 3, "do": 5}, {"od": 1, "do": 2, "zadrzi": False}, {"x": 1}]}) == \
        [(3.0, 5.0 - smijeh.REP_ODMAK)]
    assert smijeh.za_edit([{"vrsta": "smijeh", "od": 1, "do": 2, "sigurnost": 0.1, "iza": 3},
                           {"vrsta": "pljesak", "od": 5, "do": 7}]) == [{"od": 1, "do": 2}]


def test_dopuni_edit(tmp_path):
    e = {"odsjecci": []}
    assert not smijeh.dopuni_edit(tmp_path, e)          # nema analiza.json
    (tmp_path / "analiza.json").write_text(json.dumps({"zvukovi": None}), encoding="utf-8")
    assert not smijeh.dopuni_edit(tmp_path, e) and "smijeh" not in e   # nije mjereno: možda kasnije
    (tmp_path / "analiza.json").write_text(json.dumps({"zvukovi": [{"vrsta": "smijeh", "od": 4, "do": 7}]}),
                                           encoding="utf-8")
    assert smijeh.dopuni_edit(tmp_path, e) and e["smijeh"] == [{"od": 4, "do": 7}]
    e2 = {"smijeh": []}                                 # Claude / Marko je isključio: ostaje
    assert not smijeh.dopuni_edit(tmp_path, e2) and e2["smijeh"] == []


# ---------------------------------------------------------------- render.build_cuts
POANTA = ["Znate zašto klima ne hladi?", "Zato što je filter pun prašine.", "Očistite ga svaki mjesec."]


def test_build_cuts_smijeh_ostaje():
    words = mk(POANTA, gap=[0.4, 3.0, 0.5])
    kraj2 = words[10]["e"]          # „prašine."
    sljedeca = words[11]["s"]
    bez, _, t_bez = render.build_cuts(words, edit_iz(words), ST, 30, 30.0)
    sa, _, t_sa = render.build_cuts(words, edit_iz(words, [(kraj2 - 1.5, kraj2 + 3.2)]), ST, 30, 30.0)
    # bez smijeha pauza od 3 s iza poante je izrezana; sa smijehom ostaje do kraja smijeha − 0,75 s
    assert t_sa - t_bez == pytest.approx(3.2 - 0.75 - 0.12, abs=0.08)
    assert any(c["a"] <= kraj2 + 2.3 <= c["b"] for c in sa)
    assert not any(c["a"] <= kraj2 + 1.0 <= c["b"] for c in bez)
    # smijeh koji traje i preko sljedeće rečenice: najviše do nje
    words2 = mk(POANTA, gap=[0.4, 1.5, 0.5])
    k2, s2 = words2[10]["e"], words2[11]["s"]
    t2 = render.build_cuts(words2, edit_iz(words2), ST, 30, 30.0)[2]
    t2s = render.build_cuts(words2, edit_iz(words2, [(k2 - 1.0, s2 + 1.5)]), ST, 30, 30.0)[2]
    assert t2s - t2 == pytest.approx((s2 - k2) - 0.12 - 0.05, abs=0.05)   # cijela pauza, ništa više
    # "zadrzi": false i izričit izrez (uredi.py makni) ga i dalje režu
    e = edit_iz(words, [(kraj2 - 1.5, kraj2 + 3.2)])
    e["smijeh"][0]["zadrzi"] = False
    assert render.build_cuts(words, e, ST, 30, 30.0)[2] == pytest.approx(t_bez, abs=0.04)
    e = edit_iz(words, [(kraj2 - 1.5, kraj2 + 3.2)])
    e["izrezi"] = [{"od": kraj2 + 0.1, "do": sljedeca - 0.1}]
    assert render.build_cuts(words, e, ST, 30, 30.0)[2] == pytest.approx(t_bez, abs=0.1)


def test_build_cuts_izbacena_poanta_nema_smijeha():
    words = mk(POANTA, gap=[0.4, 3.0, 0.5])
    kraj2 = words[10]["e"]
    e = edit_iz(words, [(kraj2 - 1.5, kraj2 + 3.2)])
    bez = edit_iz(words)
    for x in (e, bez):
        x["odsjecci"][1]["zadrzi"] = False      # poanta van → ni smijeh iza nje ne ostaje
    assert render.build_cuts(words, e, ST, 30, 30.0)[2] == pytest.approx(render.build_cuts(words, bez, ST, 30, 30.0)[2])


# ---------------------------------------------------------------- isječci
def snimka(texts, gaps, smijesi):
    words = mk(texts, gap=gaps)
    an = {"trajanje": words[-1]["e"] + 5, "zvukovi": [{"vrsta": "smijeh", "od": a, "do": b, "sigurnost": 0.2}
                                                     for a, b in smijesi]}
    return words, IS.Snimka(words, an)


PRICA = ["Prošli tjedan zove me gospođa iz Popovače.", "Kaže da joj klima ne radi već tri dana.",
         "Dođem tamo i pogledam vanjsku jedinicu.", "Unutra je bilo gnijezdo, a ptice su sjedile na kompresoru.",
         "Rekla je da ih ne smijem dirati dok ne odrastu.", "Tako da sad imamo klimu na čekanju do proljeća.",
         "Inače, servis se radi jednom godišnje."]


def test_isjecak_zavrsava_smijehom():
    gaps = [0.4] * 5 + [2.5, 0.4]
    words, bez_sn = snimka(PRICA, gaps, [])
    k = sum(len(t.split()) for t in PRICA[:6]) - 1       # „proljeća."
    e = words[k]["e"]
    _, sn = snimka(PRICA, gaps, [(e - 1.8, e + 3.0)])
    assert sn.smijeh_iza(k) == pytest.approx(3.0 - 0.75, abs=0.01)
    assert sn.est(0, k) - bez_sn.est(0, k) == pytest.approx(3.0 - 0.75 - 0.12, abs=0.05)
    h, d, raz = IS.ocijeni(sn, 0, k)
    h0, d0, _ = IS.ocijeni(bez_sn, 0, k)
    assert "završava smijehom (ostaje u isječku)" in raz and d["zaokruzenost"] > d0["zaokruzenost"] and h > h0
    # isječak koji staje rečenicu prije poante: minus
    k5 = k - len(PRICA[5].split())
    h5, _, raz5 = IS.ocijeni(sn, 0, k5)
    assert "−smijeh odmah iza kraja — poanta je možda dalje" in raz5
    assert h5 < IS.ocijeni(bez_sn, 0, k5)[0]
    # smijeh unutar isječka
    _, d_in, raz_in = IS.ocijeni(sn, 0, k + len(PRICA[6].split()))
    assert "smijeh u isječku" in raz_in


def test_edit_za_isjecak_smijeh_i_utisavanje():
    gaps = [0.4] * 5 + [2.5, 0.4]
    words = mk(PRICA, gap=gaps)
    k = sum(len(t.split()) for t in PRICA[:6]) - 1
    e_k = words[k]["e"]
    base = edit_iz(words, [(e_k - 1.8, e_k + 3.0), (0.0, 0.5), (500.0, 503.0)])
    c = {"id": "K1", "od": words[0]["s"], "do": e_k, "rijeci": [0, k]}
    e, notes = serija.edit_za_isjecak(base, words, c, words[-1]["e"] + 5)
    assert sorted(e["smijeh"], key=lambda z: z["od"]) == [{"od": 0.0, "do": 0.5},
                                                          {"od": e_k - 1.8, "do": e_k + 3.0}]   # bez dalekog
    assert e["pretapanje_zvuka"] == [0.0, serija.PRETAPANJE_SMIJEHA]
    assert any("završava smijehom" in n for n in notes)
    cuts, _, total = render.build_cuts(words, e, ST, 30, words[-1]["e"] + 5)
    assert max(x["b"] for x in cuts) == pytest.approx(e_k + 2.25, abs=0.04)   # smijeh ostaje na kraju isječka
    # isječak bez smijeha na kraju: bez utišavanja
    c2 = {"id": "K2", "od": words[0]["s"], "do": words[k - 1]["e"], "rijeci": [0, k - 1]}
    e2, _ = serija.edit_za_isjecak(base, words, c2, words[-1]["e"] + 5)
    assert "pretapanje_zvuka" not in e2


# ---------------------------------------------------------------- skrati
def test_skrati_misao_sa_smijehom():
    words = mk(PRICA, gap=[0.4] * 5 + [2.5, 0.4])
    k = sum(len(t.split()) for t in PRICA[:6]) - 1
    e_k = words[k]["e"]
    misli, lanci = sk.build_thoughts(words, list(range(len(words))), 0.17)
    t0 = [m.trajanje for m in misli]
    sk.uz_smijeh(misli, words, [(e_k - 1.8, e_k + 3.0 - smijeh.REP_ODMAK)])   # (od, kraj_repa)
    m = next(m for m in misli if m.idx[-1] == k)
    assert m.smijeh == pytest.approx(2.25, abs=0.01)
    assert m.trajanje - t0[misli.index(m)] == pytest.approx(2.25 - 0.12, abs=0.01)
    assert all(x.smijeh == 0 for x in misli if x is not m)
    sk.score(misli, words, {})
    assert "smijeh iza" in m.razlog and m.vaznost >= sk.SMIJEH_VAZNOST


# ---------------------------------------------------------------- pravi render (plan.py → render.py)
SR = 16000


def _wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def _zvuk(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).astype(float)


def _trajanje(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout)


@pytest.fixture(scope="module")
def projekt(tmp_path_factory):
    """13 s: govor do „… prašine." (5,5 s), smijeh (šum u naletima 5 Hz) 5,6–7,6 s, tišina, govor od 9 s."""
    base = tmp_path_factory.mktemp("smijeh montaža čž")
    words = mk(POANTA[:2], gap=0.4) + mk([POANTA[2]], start=9.0)
    kraj = words[10]["e"]
    t = np.arange(int(13 * SR)) / SR
    rng = np.random.default_rng(7)
    x = np.zeros_like(t)
    for w in words:
        m = (t >= w["s"]) & (t < w["e"])
        x[m] = 0.25 * np.sin(2 * np.pi * 160 * t[m]) * np.sin(np.pi * (t[m] - w["s"]) / 0.4)
    lm = (t >= kraj + 0.1) & (t < kraj + 2.1)
    x[lm] = 0.3 * rng.standard_normal(lm.sum()) * (np.sin(2 * np.pi * 5 * t[lm]) > 0)
    clips = base / "klipovi"
    clips.mkdir()
    _wav(base / "zvuk.wav", x)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=13",
                    "-i", str(base / "zvuk.wav"), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(clips / "smijeh.mp4")], check=True)
    proj = base / "projekt"
    subprocess.run([sys.executable, str(SCRIPTS / "prepare.py"), str(clips), "--out", str(proj)], check=True,
                   capture_output=True, env=ENV)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")
    # nađeni smijeh (kao smijeh.py: počne ~2 s ranije, završi ~1,5 s kasnije od pravog)
    zv = {"vrsta": "smijeh", "od": round(kraj - 1.9, 2), "do": round(kraj + 3.6, 2), "sigurnost": 0.2, "iza": 2}
    (proj / "analiza.json").write_text(json.dumps({"trajanje": 13.0, "zvukovi": [zv]}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--stil", "cisto"], capture_output=True,
                       text=True, encoding="utf-8", env=ENV)
    assert r.returncode == 0, r.stderr
    assert "Smijeh iz zvuka (1)" in r.stdout
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert edit["smijeh"] == [{"od": zv["od"], "do": zv["do"]}]
    edit.update(zoom="nema", titlovi=False)
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    return proj, words


def test_render_smijeh_ostaje(projekt):
    proj, words = projekt
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    sa = render.render(proj, edit, izlaz="sa.mp4", ispis=False, prevedi=False, verzija=False)
    bez = render.render(proj, dict(edit, smijeh=[]), izlaz="bez.mp4", ispis=False, prevedi=False, verzija=False)
    kraj = words[10]["e"]               # „prašine."
    rep = min(kraj + 3.6 - 0.75, kraj + 3.0) - kraj - 0.12
    assert _trajanje(proj / "sa.mp4") - _trajanje(proj / "bez.mp4") == pytest.approx(rep, abs=0.15)
    assert sa["trajanje"] - bez["trajanje"] == pytest.approx(rep, abs=0.1)
    # u videu sa smijehom iza poante je ~2 s glasnog šuma (smijeh); bez njega odmah sljedeća rečenica
    a = _zvuk(proj / "sa.mp4")
    o = kraj - words[0]["s"] + 0.05 + 0.12          # početak smijeha u gotovom videu (rubovi rezanja)
    seg = a[int((o + 0.2) * SR): int((o + 1.9) * SR)]
    assert np.sqrt(np.mean(seg ** 2)) > 0.05
    # uredi.py (vremena po gotovom videu) i stari edit bez "smijeh": render ga dopuni iz analiza.json
    stari = {k: v for k, v in edit.items() if k != "smijeh"}
    res = render.render(proj, stari, izlaz="stari.mp4", ispis=False, prevedi=False, verzija=False)
    assert res["trajanje"] == pytest.approx(sa["trajanje"], abs=0.05)


def test_uredi_skrati_cuva_smijeh(projekt):
    proj, words = projekt
    r = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), "skrati", "9", "--proba"],
                       capture_output=True, text=True, encoding="utf-8", env=ENV)
    assert r.returncode == 0, r.stderr
    poanta = next(ln for ln in r.stdout.splitlines() if "prašine" in ln)
    assert "smijeh iza" in poanta and not poanta.startswith(" X ")
    # video: pitanje + poanta (5,3 s) + smijeh (2,7 s) → 8 s; „skrati" mjeri sa smijehom, ne reže ga
    assert "→ 00:08.0" in r.stdout, r.stdout


def test_render_kraj_smijeha_iz_glasnoce(projekt):
    """M16.3d: analyze.py iz glasnoće zna da je smijeh („ha-ha" u naletima 5 Hz) stao 2 s iza poante, iako ga je
    model čuo do 3,6 s → u videu ostaje smijeh, ali ne i tišina iza njega."""
    import analyze
    proj, words = projekt
    kraj = words[10]["e"]
    x = analyze.decode_audio(proj / "source.mp4")
    db = analyze.window_db(x)
    zv = [{"vrsta": "smijeh", "od": round(kraj - 1.9, 2), "do": round(kraj + 3.6, 2)}]
    smijeh.rub_iz_glasnoce(zv, db, analyze.WIN, analyze.silence_threshold(db)[0])
    assert zv[0]["kraj_zvuka"] == pytest.approx(kraj + 2.1 + smijeh.RUB_REP, abs=0.1)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    staro = render.render(proj, edit, izlaz="staro.mp4", ispis=False, prevedi=False, verzija=False)
    novo = render.render(proj, dict(edit, smijeh=smijeh.za_edit(zv)), izlaz="novo.mp4", ispis=False, prevedi=False,
                         verzija=False)
    # 0.99.26: kraj nađenog − 0,75 s = 2,85 s iza poante; sad 2,4 s → 0,45 s tišine manje
    assert staro["trajanje"] - novo["trajanje"] == pytest.approx(0.45, abs=0.1)
    a = _zvuk(proj / "novo.mp4")
    o = kraj - words[0]["s"] + 0.05 + 0.12          # početak smijeha u gotovom videu
    assert np.sqrt(np.mean(a[int((o + 0.2) * SR): int((o + 1.9) * SR)] ** 2)) > 0.05   # smijeh je cijeli tu
