"""M24.2: drugi slušatelj na isječcima iz epizode u proizvodu.

`isjecci.py <projekt> slusaj` — whisper (put reela, model učitan jednom) sluša samo raspone odobrenih (ili
navedenih) isječaka ±1 s → `slusatelj_isjecaka.json`; plan.py (ili `slusaj` za postojeći edit.json) piše oznake
`[whisper: „Parakeet” → „whisper”]` uz odsječke isječaka. Parakeet ostaje u tekstu. Blok u kojem je Parakeet
siguran u svaku riječ (p ≥ 0,98) nije oznaka (paketi M24.1: takvi su gotovo uvijek Parakeetov točan tekst)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import mjerenje_ispravka as mi  # noqa: E402
import slusatelj as sl  # noqa: E402
import transcribe  # noqa: E402

M = ROOT / "tests" / "fixtures" / "slusatelj_m24_1"
S = ROOT / "tests" / "fixtures" / "isjecci_sabor_buka" / "titl_m23_3"


def _w(t, s, e, p=0.9):
    return {"w": t, "s": s, "e": e, "p": p}


def _rijeci(tekst, od, korak=0.5, p=0.9):
    return [_w(t, round(od + k * korak, 3), round(od + k * korak + 0.4, 3), p) for k, t in enumerate(tekst.split())]


# --- poravnanje u isječku ------------------------------------------------------------------------------------

def test_raspon_isjecka():
    assert sl.raspon_isjecka({"od": 0.4, "do": 30.0}) == (0.0, 31.0)
    assert sl.raspon_isjecka({"od": 100.0, "do": 130.0}, trajanje=130.5) == (99.0, 130.5)
    assert sl.ISJECCI_RUB == 1.0 and sl.ISJECCI_IME == "whisper"


def test_neslaganja_isjecka_rub_izmisljotina_sigurnost():
    pk = _rijeci("prije kraja Danas je Sengenska viza bitna a ovo hvala vam i tu kraj", 9.0)
    # whisper: rub (prije isječka) drukčiji, „Šengenska” drukčije, „hvala vam” → izmišljotina
    wh = _rijeci("prije kraja Danas je Šengenska viza bitna a ovo hvala što pratite i tu kraj", 9.0)
    wh[0]["w"] = "Prije"   # ista riječ (tokeni) — nije razlika
    wh[1]["w"] = "kraju"   # razlika, ali prva Parakeetova riječ bloka je prije isječka (9,5 s < 10 s)
    z = {"od": 8.0, "do": 20.0, "words": wh}
    nes = sl.neslaganja_isjecka(pk, z, 10.0, 16.0)
    assert [(x["w"], x["d"]) for x in nes] == [("Sengenska", "Šengenska")]
    assert nes[0]["i"] == [4]                      # indeks u riječima epizode
    # Parakeet siguran u svaku riječ bloka → nije oznaka (ide u `sigurni`)
    pk[4]["p"] = 0.99
    sig = []
    assert sl.neslaganja_isjecka(pk, z, 10.0, 16.0, sigurni=sig) == [] and len(sig) == 1
    assert len(sl.neslaganja_isjecka(pk, z, 10.0, 16.0, pk_siguran=None)) == 1
    pk[4].pop("p")                                 # bez sigurnosti (stari transkript) → oznaka ostaje
    assert len(sl.neslaganja_isjecka(pk, z, 10.0, 16.0)) == 1
    assert sl.oznaka(nes, sl.ISJECCI_IME) == "   [whisper: „Sengenska” → „Šengenska”]"


def test_neslaganja_svih_i_po_vremenu():
    pk = _rijeci("jedan dva tri četiri pet šest sedam osam devet deset", 0.0, korak=2.0)
    wh = [dict(w) for w in pk]
    wh[2]["w"], wh[6]["w"] = "tr", "sedan"
    sp = {"isjecci": {"K1": {"isjecak": [0.0, 9.0], "od": 0.0, "do": 10.0, "words": wh[:6]},
                      "K2": {"isjecak": [3.0, 15.0], "od": 2.0, "do": 16.0, "words": wh[1:9]},
                      "K3": {"isjecak": [16.0, 19.0], "od": 15.0, "do": 20.0, "words": [], "greska": "x"}}}
    nes = sl.neslaganja_svih_isjecaka(pk, sp)
    assert [(x["k"], x["w"], x["d"]) for x in nes] == [("K1", "tri", "tr"), ("K2", "sedam", "sedan")]  # bez dvaput
    po = sl.po_vremenu(nes, pk, [(0.0, 5.0), (5.5, 13.0)])
    assert {k: [x["w"] for x in v] for k, v in po.items()} == {0: ["tri"], 1: ["sedam"]}


def test_isjecci_ukljuceni():
    assert sl.isjecci_ukljuceni("") and sl.isjecci_ukljuceni("1")
    assert not sl.isjecci_ukljuceni("0") and not sl.isjecci_ukljuceni("ne")


# --- pravi paketi M24.1 (FLEURS epizoda iz auta, Sabor u buci i tišini) ---------------------------------------

PAKETI = {"fleurs_buka": (M / "fleurs_buka10_skup.json", M / "fleurs_buka10_whisper.json"),
          "sabor_buka": (S / "skup_buka.json", M / "sabor_buka10_whisper.json"),
          "sabor_tisina": (S / "skup_tisina.json", M / "sabor_whisper.json")}


def _razredi(ime, **kw):
    """Oznake paketa po razredu: W = whisperov tekst je u referenci, a Parakeetov nije; P = obrnuto; O = ostalo."""
    sk, wh = (json.loads(p.read_text(encoding="utf-8")) for p in PAKETI[ime])
    r = {"W": 0, "P": 0, "O": 0}
    for k, c in sk["isjecci"].items():
        ref = " " + " ".join(mi.jednakovrijedno(c["referenca"])) + " "
        for x in sl.neslaganja_isjecka(c["words"], wh[k], c["od"], c["do"], **kw):
            d = " " + " ".join(mi.jednakovrijedno(x["d"])) + " "
            p = " " + " ".join(mi.jednakovrijedno(x["w"])) + " "
            r["W" if d in ref and p not in ref else "P" if p in ref and d not in ref else "O"] += 1
    return r, len(sk["isjecci"])


@pytest.mark.parametrize("ime,bez,sa", [
    ("fleurs_buka", (22, 25, 39), (18, 5, 34)),   # M24.3 jednakovrijedno: 06:30 = 6:30
    ("sabor_buka", (14, 25, 25), (11, 9, 17)),
    ("sabor_tisina", (12, 16, 22), (11, 8, 18)),
])
def test_sigurnost_na_pravim_paketima(ime, bez, sa):
    r0, n = _razredi(ime, pk_siguran=None)
    r1, _ = _razredi(ime)
    assert (r0["W"], r0["P"], r0["O"]) == bez
    assert (r1["W"], r1["P"], r1["O"]) == sa
    assert r1["P"] <= r0["P"] / 2 and r1["W"] >= 0.75 * r0["W"]   # pola krivih oznaka manje, ¾ korisnih ostaje
    assert sum(r1.values()) / n < 7.5                               # oznaka po isječku (FLEURS 5,7, Sabor 4,6)


# --- whisper na rasponima (model jednom) ------------------------------------------------------------------------

def _zvuk(put, sekundi=12):
    subprocess.run([transcribe.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency=300:duration={sekundi}", "-c:a", "aac", str(put)], check=True)


def test_whisper_rasponi_model_jednom(tmp_path):
    src = tmp_path / "source.mp4"
    _zvuk(src)
    ucitano, pozivi = [], []

    def ucitaj(ime, dev, niti):
        ucitano.append(ime)
        return object(), "cpu"

    def obradi(model, audio, nacin, skupina, opcije, tijek, pomak, govor, popravak, skriveno):
        pozivi.append((len(audio), nacin, popravak, skriveno, opcije["language"]))
        if len(pozivi) == 2:
            raise RuntimeError("kvar")
        return [_w("Dobar", 0.5, 0.9), _w("dan.", 1.0, 1.4)], None, nacin, skupina, None, None

    rez = transcribe.whisper_rasponi(src, [(1.0, 4.0), (5.0, 7.0), (8.0, 11.0)], ucitaj_model=ucitaj,
                                     obradi=obradi, ispis=lambda *a, **k: None)
    assert ucitano == [transcribe.ZADANI_MODEL]                     # jednom za sva tri
    assert [p[1:] for p in pozivi] == [("serijski", True, True, "hr")] * 3
    assert abs(pozivi[0][0] / transcribe.SAMPLE_RATE - 3.0) < 0.05  # samo raspon, ne cijela snimka
    assert [w["s"] for w in rez[0]["words"]] == [1.5, 2.0]          # vrijeme snimke
    assert rez[1]["words"] == [] and "kvar" in rez[1]["greska"]     # jedan raspon ne ruši ostale
    assert [w["w"] for w in rez[2]["words"]] == ["Dobar", "dan."] and rez[2]["words"][0]["s"] == 8.5
    assert rez[0]["obrada"]["motor"] == "whisper" and rez[0]["sekundi"] >= 0


def test_whisper_rasponi_bez_modela(tmp_path):
    def ucitaj(*_a):
        raise OSError("nema interneta")
    with pytest.raises(RuntimeError, match="ne može učitati"):
        transcribe.whisper_rasponi(tmp_path / "x.mp4", [(0, 1)], ucitaj_model=ucitaj, ispis=lambda *a, **k: None)


# --- isjecci.py slusaj i plan.py ----------------------------------------------------------------------------

PK = ("Dobar dan svima . Danas pričamo o Sengenskoj vizi i putovanjima . Ako posjedujete vizu ne morate "
      "podnijeti zahtjev u svakoj zemlji . To štedi vrijeme i novac . Hvala na pažnji i doviđenja .")


def _projekt(tmp_path, motor="parakeet"):
    proj = tmp_path / "epizoda"
    proj.mkdir(parents=True)
    _zvuk(proj / "source.mp4", 40)
    toks = [t for t in PK.split() if t != "."]
    words = _rijeci(" ".join(toks), 2.0, korak=0.8, p=0.9)
    for i, t in enumerate(PK.replace(" .", ".").split()):   # točke na kraj rečenica
        words[i]["w"] = t
    tr = {"language": "hr", "words": words, "obrada": {"motor": motor}}
    (proj / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
    isj = {"isjecci": [{"id": "K1", "od": 6.0, "do": 20.0, "status": "odobren", "ocjena": 8},
                       {"id": "K2", "od": 21.0, "do": 30.0, "status": "prijedlog", "ocjena": 6}]}
    (proj / "isjecci.json").write_text(json.dumps(isj, ensure_ascii=False), encoding="utf-8")
    return proj, words


def _lazni_whisper(words, zamjene):
    def whisper_rasponi(src, rasponi, model_ime=None, **_k):
        out = []
        for a, b in rasponi:
            ws = [dict(w, w=zamjene.get(w["w"], w["w"]), p=0.95) for w in words
                  if a <= (w["s"] + w["e"]) / 2 <= b]
            out.append({"od": a, "do": b, "words": ws, "sekundi": 3.0, "obrada": {"motor": "whisper"}})
        whisper_rasponi.pozivi.append(list(rasponi))
        return out
    whisper_rasponi.pozivi = []
    return whisper_rasponi


def _isjecci(monkeypatch, proj, *args):
    import isjecci
    monkeypatch.setattr(sys, "argv", ["isjecci.py", str(proj), *args])
    with pytest.raises(SystemExit) as e:
        isjecci.main()
    assert e.value.code == 0


def test_slusaj_i_plan(tmp_path, monkeypatch, capsys):
    proj, words = _projekt(tmp_path)
    lw = _lazni_whisper(words, {"Sengenskoj": "šengenskoj", "doviđenja.": "doviđenja.", "zemlji.": "zemlje."})
    monkeypatch.setattr(transcribe, "whisper_rasponi", lw)
    monkeypatch.delenv("SHOFE_SLUSATELJ_ISJECAKA", raising=False)
    _isjecci(monkeypatch, proj, "slusaj")
    out = capsys.readouterr().out
    assert lw.pozivi == [[(5.0, 21.0)]]                           # samo odobreni K1, ± 1 s
    sp = json.loads((proj / sl.ISJECCI_DATOTEKA).read_text(encoding="utf-8"))
    assert list(sp["isjecci"]) == ["K1"] and sp["isjecci"]["K1"]["isjecak"] == [6.0, 20.0]
    assert sp["model"] == transcribe.ZADANI_MODEL
    assert "K1 2" in out and "python plan.py" in out              # 2 mjesta; edit.json još nema
    # drugi put iste granice → bez slušanja; navedeni K2 → samo K2
    _isjecci(monkeypatch, proj, "slusaj")
    assert len(lw.pozivi) == 1 and "već slušao K1" in capsys.readouterr().out
    _isjecci(monkeypatch, proj, "slusaj", "K2")
    assert lw.pozivi[-1] == [(20.0, 31.0)]
    capsys.readouterr()

    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-poluglasova", "--stil", "podcast"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr
    txt = (proj / "transcript.txt").read_text(encoding="utf-8")
    assert "[whisper: „Sengenskoj” → „šengenskoj”]" in txt
    assert "[whisper: „zemlji” → „zemlje”]" in txt
    assert "Drugi slušatelj na isječcima (K1, K2): 2 mjesta" in r.stdout
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    assert "Sengenskoj" in " ".join(s["tekst"] for s in edit["odsjecci"])  # Parakeet ostaje u tekstu

    # edit.json postoji → slusaj --ponovo ispiše oznake uz odsječke edit.json
    _isjecci(monkeypatch, proj, "slusaj", "--ponovo")
    out = capsys.readouterr().out
    assert "edit.json već postoji" in out and "[whisper: „Sengenskoj” → „šengenskoj”]" in out

    # isključeno: plan.py bez oznaka, slusaj ne sluša
    monkeypatch.setenv("SHOFE_SLUSATELJ_ISJECAKA", "0")
    r = subprocess.run([sys.executable, str(SCRIPTS / "plan.py"), str(proj), "--bez-poluglasova", "--prepisi"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "[whisper:" not in (proj / "transcript.txt").read_text(encoding="utf-8")
    n = len(lw.pozivi)
    _isjecci(monkeypatch, proj, "slusaj", "--ponovo")
    assert len(lw.pozivi) == n and "isključen" in capsys.readouterr().out


def test_slusaj_reel_i_bez_modela(tmp_path, monkeypatch, capsys):
    proj, words = _projekt(tmp_path, motor="whisper")
    lw = _lazni_whisper(words, {})
    monkeypatch.setattr(transcribe, "whisper_rasponi", lw)
    monkeypatch.delenv("SHOFE_SLUSATELJ_ISJECAKA", raising=False)
    _isjecci(monkeypatch, proj, "slusaj")
    assert lw.pozivi == [] and "već whisperov" in capsys.readouterr().out

    proj2, _ = _projekt(tmp_path / "b")

    def bez_modela(*_a, **_k):
        raise RuntimeError("whisper large-v3-turbo se ne može učitati: nema interneta")
    monkeypatch.setattr(transcribe, "whisper_rasponi", bez_modela)
    _isjecci(monkeypatch, proj2, "slusaj")
    assert "samo po Parakeetu" in capsys.readouterr().out
    assert not (proj2 / sl.ISJECCI_DATOTEKA).exists()


def test_skill_i_readme():
    sk = (ROOT / "shofe-montaza" / "SKILL.md").read_text(encoding="utf-8")
    assert "isjecci.py\" shofe_projekt slusaj" in sk and "[whisper: „" in sk
    assert "SHOFE_SLUSATELJ_ISJECAKA=0" in sk
    rd = (ROOT / "shofe-montaza" / "README.md").read_text(encoding="utf-8")
    assert "slusaj" in rd
