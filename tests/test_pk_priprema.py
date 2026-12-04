"""M7.5b4b: Parakeet fp32 na dugoj snimci — priprema dijelova (rez u najdulju stanku, rub, duljina) i
„gdje su pogreške" u mjerenju (vrste riječi, spojene/rastavljene, rub dijela prema sredini).

Pravi model radi samo u CI-ju (mjerenje.yml → `motori`); ovdje čista logika i cijeli transcribe.py s
lažnim sićušnim TDT modelom kroz pravi onnx-asr (kao test_parakeet.py).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402


def _recenice_s_unutarnjim_stankama(n=6):
    """Rečenice od ~12 s iz tri komada (stanke 0,35 s unutar rečenice), 1 s između rečenica."""
    kom, t, granice = [], 0.0, []
    for _ in range(n):
        for d in (4.0, 3.2, 4.1):
            kom.append((t, t + d))
            t += d + 0.35
        granice.append(t - 0.35)
        t += 0.65
    return kom, granice, t


def test_rez_u_tisini_reze_izmedju_recenica():
    kom, granice, kraj = _recenice_s_unutarnjim_stankama()
    poh = parakeet.dijelovi_govora(kom, kraj, najvise=20.0, rez="pohlepno")
    tis = parakeet.dijelovi_govora(kom, kraj, najvise=20.0, rez="tisina")
    # pohlepno: dio je pun pa se reže u prvu stanku koja se zatekne — 0,35 s usred rečenice
    assert any(abs(b - g) > 0.5 for (_a, b) in poh[:-1] for g in [min(granice, key=lambda x: abs(x - b))])
    # u tišini: svaki rez je u stanci od 1 s između rečenica (+ rub 0,15 s)
    for (_a, b) in tis[:-1]:
        assert min(abs(b - 0.15 - g) for g in granice) < 1e-6
    for (a, b), (c, _e) in zip(tis, tis[1:]):
        assert b <= c and b - a <= 20.0 + 2 * parakeet.RUB
    # sav govor je u nekom dijelu
    assert all(any(a <= s and e <= b for a, b in tis) for s, e in kom)


def test_rez_u_tisini_ne_mijenja_ono_sto_stane():
    govor = [(1.0, 4.0), (4.5, 9.0), (9.3, 15.0)]
    assert parakeet.dijelovi_govora(govor, 20.0, najvise=20.0) == parakeet.dijelovi_govora(govor, 20.0, najvise=20.0,
                                                                                         rez="pohlepno")
    # daleki komadi (> 2 s) i dalje idu u zasebne dijelove; jedan predugi komad ostaje sam
    govor = [(0.0, 5.0), (8.0, 12.0), (12.5, 40.0)]
    assert [round(a, 2) for a, _ in parakeet.dijelovi_govora(govor, 41.0, najvise=20.0)] == [0.0, 7.85, 12.35]
    assert parakeet.dijelovi_govora([], 5.0, rez="tisina") == []


def test_rez_u_tisini_drugi_dio_prozora():
    # najdulja stanka je odmah na početku (1,5 s iza 2 s govora) — prekratak dio, ne reže se tamo
    govor = [(0.0, 2.0), (3.5, 9.0), (9.4, 14.0), (14.9, 19.0), (19.3, 24.0)]
    d = parakeet.dijelovi_govora(govor, 25.0, najvise=20.0, rub=0.0)
    assert [(a, b) for a, b in d] == [(0.0, 14.0), (14.9, 24.0)]   # rez u 0,9 s stanku iza 14 s


def test_rub_dijela():
    govor = [(2.0, 5.0), (10.0, 12.0)]
    assert parakeet.dijelovi_govora(govor, 20.0, rub=0.5) == [(1.5, 5.5), (9.5, 12.5)]
    # rub nikad ne prelazi pola stanke prema susjedu
    assert parakeet.dijelovi_govora([(2.0, 5.0), (5.4, 7.0)], 8.0, najvise=4.0, rub=0.5) == [(1.5, 5.2), (5.2, 7.5)]


# --------------------------------------------------------------------------- gdje su pogreške

REC = [{"t": "Svatko tko vozi preko planinskih prijevoja treba razmotriti mogućnost snijega.", "s": 0.0, "e": 6.0},
       {"t": "Inspektor Chandra Solanki rekao je da je bilo 11 optuženih.", "s": 7.0, "e": 12.0}]


def _words(tekst, od, do):
    toks = tekst.split()
    d = (do - od) / len(toks)
    return [{"w": w, "s": round(od + k * d, 3), "e": round(od + (k + 0.9) * d, 3)} for k, w in enumerate(toks)]


def test_poravnaj_isti_broj_pogresaka_kao_udaljenost():
    ref = "a b c d e f".split()
    for hyp in ("a b c d e f", "a x c d f", "b c d e f g h", "", "a bc d e f"):
        h = hyp.split()
        ops = mj.poravnaj(ref, h)
        assert sum(op != "ok" for op, _, _ in ops) == mj.udaljenost(ref, h)
        assert [i for _, i, _ in ops if i is not None] == list(range(len(ref)))
        assert [j for _, _, j in ops if j is not None] == list(range(len(h)))


def test_vrste_pogresaka():
    words = (_words("Svatko tko vozi prekoplaninskih prijevoja treba razmotriti moguć nost snijega.", 0.0, 6.0)
             + _words("Inspektor Šandra Solanki rekao je da je bilo jedanaest optuženih.", 7.0, 12.0))
    v = mj.vrste_pogresaka(REC, words, dijelovi=[[0.0, 6.0], [7.0, 12.0]])
    assert v["spojene"] == 1 and v["rastavljene"] == 1
    pv = v["po_vrsti"]
    assert pv["imena"] == {"rijeci": 2, "pogresaka": 1, "udio": 0.5}         # Chandra → Šandra
    assert pv["brojke"] == {"rijeci": 1, "pogresaka": 1, "udio": 1.0}        # 11 → jedanaest
    assert pv["kratke"]["rijeci"] == 3 and pv["kratke"]["pogresaka"] == 0    # je, da, je
    # spojena riječ je jedna pogreška; rastavljena je zamjena + umetanje
    assert pv["ostale"]["pogresaka"] == 2 and v["umetnute"] == 1
    assert sum(z["rijeci"] for z in pv.values()) == len(mj.normaliziraj(REC[0]["t"] + " " + REC[1]["t"]))
    pp = v["po_polozaju"]
    assert pp["rub"]["rijeci"] + pp["sredina"]["rijeci"] == 20
    assert pp["rub"]["rijeci"] > 0 and pp["sredina"]["rijeci"] > 0


def test_vrste_pogresaka_rub_i_bez_dijelova():
    # pogreške samo u prvoj i zadnjoj riječi dijela → sve na rubu
    words = _words("Netko tko vozi preko planinskih prijevoja treba razmotriti mogućnost snijeg.", 0.0, 6.0) \
        + _words("Inspektor Chandra Solanki rekao je da je bilo 11 optuženih.", 7.0, 12.0)
    v = mj.vrste_pogresaka(REC, words, dijelovi=[[0.0, 6.0], [7.0, 12.0]])
    assert v["po_polozaju"]["rub"]["pogresaka"] == 2 and v["po_polozaju"]["sredina"]["pogresaka"] == 0
    # nedostaje cijela druga rečenica: brisanja dobiju vrijeme prethodne riječi
    v = mj.vrste_pogresaka(REC, words[:10], dijelovi=[[0.0, 6.0], [7.0, 12.0]])
    assert sum(z["pogresaka"] for z in v["po_vrsti"].values()) == 2 + 10
    v = mj.vrste_pogresaka(REC, words)
    assert v["po_polozaju"] == {} and v["spojene"] == 0


def test_mjerenje_pripreme_su_pokusi_i_tablica():
    # zadano (M7.5b4b): dijelovi ≤ 30 s, rez u najdulju stanku
    assert parakeet.DIO_NAJVISE == 30.0 and parakeet.REZ == "tisina"
    for k, arg in {"parakeet-15s": ["--pk-dio", "15"], "parakeet-20s": ["--pk-dio", "20", "--pk-rez", "pohlepno"],
                   "parakeet-45s": ["--pk-dio", "45"], "parakeet-60s": ["--pk-dio", "60"],
                   "parakeet-pohlepno": ["--pk-rez", "pohlepno"], "parakeet-rub05": ["--pk-rub", "0.5"]}.items():
        assert k in mj.POKUSI and k not in mj.NACINI
        assert mj.argumenti(k) == ["--motor", "parakeet", *arg]
    wh = {"wer": 0.145, "wer_bez_kvacica": 0.14, "brzina": 2.3, "ram_gb": 2.5, "vremena": 0.99, "sekundi": 260,
          "sat_min": 26, "skupina": 4, "niti": 4}
    pk = dict(wh, wer=0.173, brzina=8.6, ram_gb=2.7, skupina=1)
    tis = dict(pk, wer=0.16)
    words = _words(REC[0]["t"], 0.0, 6.0) + _words(REC[1]["t"], 7.0, 12.0)
    for o in (wh, pk, tis):
        o["vrste"] = mj.vrste_pogresaka(REC, words, [[0.0, 6.0], [7.0, 12.0]])
    tis["dijelova_modela"] = 2
    rez = {"model": "large-v3-turbo", "snimka_s": 600, "sustav": "Linux", "jezgri": 4,
           "nacini": {"skupno": wh, "parakeet": pk, "parakeet-20s": tis}}
    rez["pravilo_varijante"] = {"parakeet-20s": mj.pravilo_zadano(rez["nacini"], "parakeet-20s")}
    rez["presuda"] = mj.presuda(rez)
    t = mj.tablica(rez)
    assert "parakeet-20s **ispunjeno** (WER +1,5, 3,7×)" in t
    assert "#### Gdje su pogreške?" in t
    assert "| parakeet-20s | 2 | 0,0 % (0/2) | 0,0 % (0/1) |" in t


def test_izmjeri_vrste_i_pravilo_varijanti(tmp_path, monkeypatch):
    """izmjeri() s lažnom transkripcijom: vrste pogrešaka za svaki način (whisper s dijelovima Parakeeta)."""
    govor = tmp_path / "govor"
    govor.mkdir()
    (govor / "referenca.json").write_text(json.dumps({"trajanje": 13.0, "recenice": REC}), encoding="utf-8")
    (govor / "govor.wav").write_bytes(b"")
    dij = [[0.0, 6.0, None, 0.9], [7.0, 12.0, None, 0.9]]

    def lazna(proj, model, nacin):
        words = _words(REC[0]["t"], 0.0, 6.0) + _words(REC[1]["t"].replace("Chandra", "Šandra"), 7.0, 12.0)
        ob = {"brzina": 2.0 if nacin == "skupno" else 8.0, "sekundi": 10}
        if nacin.startswith("parakeet"):
            ob["dijelovi_modela_popis"] = dij[:1] if nacin == "parakeet-60s" else dij
        return {"words": words, "obrada": ob}, 11.0, 2.0

    monkeypatch.setattr(mj, "napravi_projekt", lambda g, p: p)   # bez ffmpega
    (tmp_path / "rad").mkdir()
    rez = mj.izmjeri(govor, tmp_path / "rad", nacini=["skupno", "parakeet", "parakeet-60s"], transkribiraj=lazna,
                     ispis=lambda *a, **k: None)
    n = rez["nacini"]
    assert n["skupno"]["vrste"]["dijelovi"] == "parakeet" and n["parakeet"]["vrste"]["dijelovi"] == "vlastiti"
    assert n["parakeet-60s"]["dijelova_modela"] == 1 and "izvan" in n["parakeet-60s"]["vrste"]["po_polozaju"]
    assert n["parakeet"]["vrste"]["po_vrsti"]["imena"]["pogresaka"] == 1
    assert set(rez["pravilo_varijante"]) == {"parakeet-60s"} and rez["pravilo_varijante"]["parakeet-60s"]["ok"]


# --------------------------------------------------------------------------- cijeli transcribe.py

def test_transcribe_pk_rub_i_rez(tmp_path):
    pytest.importorskip("onnx_asr")
    import test_parakeet as tp
    modeli = tmp_path / "modeli"
    tp._lazni_fp32(modeli / parakeet.MAPA_FP32)
    lazni = tmp_path / "lazni"
    (lazni / "faster_whisper").mkdir(parents=True)
    (lazni / "faster_whisper" / "__init__.py").write_text("", encoding="utf-8")
    (lazni / "faster_whisper" / "vad.py").write_text(tp.LAZNI_VAD, encoding="utf-8")
    proj = tp._projekt(tmp_path)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(lazni), os.environ.get("PYTHONPATH", "")]),
               SHOFE_MODELI=str(modeli), LAZNI_VAD_LOG=str(tmp_path / "vad.json"), PYTHONUTF8="1")
    r = subprocess.run([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--motor", "parakeet",
                        "--niti", "2", "--pk-rub", "0.5"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    ob = json.loads((proj / "transcript.json").read_text(encoding="utf-8"))["obrada"]
    assert ob["rub_s"] == 0.5 and ob["rez"] == "tisina" and ob["dio_najvise"] == 30.0 and ob["dijelova_modela"] == 2
    assert ob["dijelovi_modela_popis"][0][0] == pytest.approx(0.5)   # lažni VAD: govor od 1,0 s
