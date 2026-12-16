"""M10.1a: reel s ponovljenim pokušajima od FLEURS-a (make_pokusaji.py) i mjerenje (mjerenje_pokusaja.py).

Bez interneta: lažni FLEURS (sintetske „riječi" kao praskovi šuma sa stankama) i lažni transcribe (riječi iz
reference, raspoređene po uzimanju); plan.py i render.build_cuts su pravi."""
import io
import json
import random
import sys
import tarfile
import wave
from pathlib import Path

import numpy as np
import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import make_pokusaji as mp  # noqa: E402
import mjerenje_pokusaja as mj  # noqa: E402

SR = 16000
SLOGOVI = ["ka", "ro", "mi", "le", "tu", "sa", "no", "vi", "de", "pa", "zo", "be", "ki", "lu", "ma", "re"]


def _rijec(rnd):
    return "".join(rnd.choice(SLOGOVI) for _ in range(rnd.randint(2, 3)))


def _snimka(n_rijeci, rnd, tiho=0.5):
    """Lažni govor: riječ = 0,25–0,4 s šuma s ovojnicom, 80 ms tišine između, `tiho` s tišine na rubovima."""
    dijelovi = [np.zeros(int(tiho * SR), np.float32)]
    for _ in range(n_rijeci):
        n = int(rnd.uniform(0.25, 0.4) * SR)
        env = np.sin(np.linspace(0, np.pi, n)) ** 0.5
        dijelovi += [(np.random.default_rng(rnd.randint(0, 10 ** 6)).normal(0, 0.1, n) * env).astype(np.float32),
                     np.zeros(int(0.08 * SR), np.float32)]
    dijelovi.append(np.zeros(int(tiho * SR), np.float32))
    return np.concatenate(dijelovi)


def _wav_bajtovi(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


@pytest.fixture(scope="module")
def lazni_fleurs(tmp_path_factory):
    """40 rečenica; 25 ima dva ili tri čitanja (različit spol kod nekih)."""
    d = tmp_path_factory.mktemp("fleurs")
    rnd = random.Random(3)
    redci = []
    with tarfile.open(d / "test.tar.gz", "w:gz") as tar:
        for i in range(40):
            tekst = " ".join(_rijec(rnd) for _ in range(rnd.randint(6, 11))).capitalize() + "."
            citanja = 1 if i >= 25 else rnd.choice([2, 3])
            for c in range(citanja):
                ime = f"{1000 + i}_{c}.wav"
                x = _snimka(len(tekst.split()), rnd)
                podaci = _wav_bajtovi(x)
                info = tarfile.TarInfo(f"test/{ime}")
                info.size = len(podaci)
                tar.addfile(info, io.BytesIO(podaci))
                spol = "MALE" if (i + c) % 3 else "FEMALE"
                redci.append(f"{i}\t{ime}\t{tekst}\t{tekst.lower()}\t_\t{len(x)}\t{spol}")
    (d / "test.tsv").write_text("\n".join(redci) + "\n", encoding="utf-8")
    return d


@pytest.fixture(scope="module")
def reelovi(lazni_fleurs, tmp_path_factory):
    out = tmp_path_factory.mktemp("reelovi")
    refs = mp.napravi(out, reelova=2, minuta=1.2, izvor=lazni_fleurs, sjeme=5)
    return out, refs


# --- izrada reela ---------------------------------------------------------------------------------------------

def test_scenarij_rijetko_ponavlja_i_ima_sve_vrste(lazni_fleurs):
    import make_fleurs_govor as fg
    redci = fg.citaj_tsv((lazni_fleurs / "test.tsv").read_text(encoding="utf-8"))
    reelovi = mp.scenarij(redci, reelova=3, minuta=2.0, sjeme=1)
    ids = [m["id"] for ms in reelovi for m in ms]
    assert len(ids) == len(set(ids)), "rečenica se ne smije ponoviti među mislima"
    vrste = {m["vrsta"] for ms in reelovi for m in ms}
    assert {"cisto", "pocetak", "dvaput"} <= vrste
    for ms in reelovi:
        for m in ms:
            n = {"cisto": 0, "pocetak": 1, "dva_pocetka": 2, "dvaput": 1}[m["vrsta"]]
            assert len(m["pokusaji"]) == n
            for p in m["pokusaji"]:
                assert p["id"] == m["id"]
            # s više čitanja: pokušaj je drugo čitanje (isti spol kad postoji)
            if m["pokusaji"]:
                drugi = [r for r in redci if r["id"] == m["id"] and r["datoteka"] != m["glavna"]["datoteka"]]
                if drugi:
                    assert all(p["datoteka"] != m["glavna"]["datoteka"] for p in m["pokusaji"])
                    if any(r["govornik"] == m["glavna"]["govornik"] for r in drugi):
                        assert all(p["govornik"] == m["glavna"]["govornik"] for p in m["pokusaji"])


def test_isto_citanje(lazni_fleurs):
    import make_fleurs_govor as fg
    redci = fg.citaj_tsv((lazni_fleurs / "test.tsv").read_text(encoding="utf-8"))
    for ms in mp.scenarij(redci, reelova=2, minuta=1.0, sjeme=2, isto=True):
        for m in ms:
            assert all(p["datoteka"] == m["glavna"]["datoteka"] for p in m["pokusaji"])


def test_rez_pocetka_na_tihom_mjestu_u_prozoru():
    rnd = random.Random(0)
    x = mp.obrezi(_snimka(10, random.Random(1)))
    a, b = mp.govorni_raspon(x)
    for _ in range(10):
        y, rez = rez_t = mp.rez_pocetka(x, rnd)
        assert len(y) == int(round(rez * SR)) or abs(len(y) - rez * SR) <= mp.OKVIR
        udio = (rez * SR - a) / (b - a)
        assert 0.28 <= udio <= 0.72, rez_t
        # rez je u tišini između riječi (lažni govor ima 80 ms stanke) — okvir oko reza je tih
        i = int(rez * SR)
        okolina = x[max(0, i - 160):i + 160]
        assert np.sqrt(np.mean(okolina ** 2)) < 0.02
        assert abs(y[-1]) < 1e-3, "kraj pokušaja je utišan, bez klika"


def test_obrezi_ostavlja_rub():
    x = _snimka(5, random.Random(2), tiho=0.8)
    y = mp.obrezi(x)
    a, b = mp.govorni_raspon(x)
    assert abs(len(y) - ((b - a) + 2 * int(0.1 * SR))) <= 2 * mp.OKVIR


def test_reel_referenca(reelovi):
    out, refs = reelovi
    assert len(refs) == 2
    for n, ref in enumerate(refs, 1):
        d = out / f"reel{n}"
        with wave.open(str(d / "govor.wav")) as w:
            assert w.getframerate() == SR and w.getnchannels() == 1
            trajanje = w.getnframes() / SR
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        assert abs(trajanje - ref["trajanje"]) < 0.01
        uz = ref["uzimanja"]
        assert all(uz[i]["e"] <= uz[i + 1]["s"] + 1e-3 for i in range(len(uz) - 1)), "uzimanja se ne preklapaju"
        # svaka misao: pokušaji pa jedno zadržano uzimanje, zadnje
        misli = {}
        for u in uz:
            misli.setdefault(u["misao"], []).append(u)
        for us in misli.values():
            assert [u["uloga"] for u in us] == ["pokusaj"] * (len(us) - 1) + ["zadrzi"]
            for u in us[:-1]:
                assert u["t"] == "" and u["recenica"] == us[-1]["t"]
                if u["oblik"] == "pocetak":
                    assert 0.25 <= u["udio"] <= 0.75
                    assert u["e"] - u["s"] < us[-1]["e"] - us[-1]["s"]
                assert mp.STANKA_POKUSAJA[0] - 1e-3 <= us[us.index(u) + 1]["stanka_prije"] <= mp.STANKA_POKUSAJA[1] + 1e-3
        assert [r["t"] for r in ref["recenice"]] == [us[-1]["t"] for us in misli.values()]
        # razina svakog uzimanja ~ −26 dBFS
        import make_fleurs_govor as fg
        for u in uz[:6]:
            d_b = fg.razina_db(x[int(u["s"] * SR):int(u["e"] * SR)])
            assert abs(d_b - fg.CILJ_DB) < 2.0, (u, d_b)


# --- mjerenje ---------------------------------------------------------------------------------------------------

def lazni_transcribe(proj, motor="auto", ispis=print, savrsen=True):
    """Riječi iz reference: svaka riječ rečenice jednako raspoređena po govoru uzimanja; lažni početak dobije
    riječi do `udio`."""
    ref = json.loads((Path(proj).parent / "referenca.json").read_text(encoding="utf-8"))
    words = []
    for u in ref["uzimanja"]:
        tok = u["recenica"].split()
        if u["oblik"] == "pocetak":
            tok = tok[:max(1, int(len(tok) * u["udio"]))]
        a, b = u["s"] + 0.1, u["e"] - 0.1
        step = (b - a) / len(tok)
        for j, t in enumerate(tok):
            words.append({"w": t, "s": round(a + j * step, 3), "e": round(a + (j + 0.8) * step, 3), "p": 0.9})
    (Path(proj) / "transcript.json").write_text(json.dumps({"language": "hr", "words": words,
                                                            "obrada": {"motor": "lazni"}}), encoding="utf-8")
    return 1.0


@pytest.fixture(scope="module")
def izmjereno(reelovi, tmp_path_factory):
    out, refs = reelovi
    rad = tmp_path_factory.mktemp("rad")
    rez = [mj.mjeri(out / f"reel{n}", rad / f"reel{n}", transkribiraj=lazni_transcribe, ispis=lambda *a, **k: None)
           for n in (1, 2)]
    return rad, rez


def test_mjerenje_s_tocnim_transkriptom(izmjereno):
    rad, rez = izmjereno
    for r in rez:
        assert (rad / r["ime"] / "pokusaji_mjerenje.json").exists()
        assert r["pokusaja"] > 0 and r["zadrzanih"] > 0
        assert r["krivo"] == 0, [o for o in r["uzimanja"] if o.get("krivo")]
        assert r["ostalo_zadrzanih"] > 0.8
        # s točnim tekstom WER zadržanog ne može biti veći od WER-a bez izbacivanja
        assert r["wer_zadrzano"] <= r["wer_sve"]
        for o in r["uzimanja"]:
            if o["uloga"] == "pokusaj":
                assert o["razlog"] in mj.RAZLOZI
                if o["izbacen"]:
                    assert o["ostalo"] <= mj.IZBACEN_DO
                else:
                    assert o["odsjecci"]
    u = mj.ukupno(rez)
    assert u["pokusaja"] == sum(r["pokusaja"] for r in rez)
    assert sum(d["pokusaja"] for d in u["po_stanci"].values()) == u["pokusaja"]
    assert sum(d["pokusaja"] for d in u["po_vrsti"].values()) == u["pokusaja"]
    # lažni početci s ≥ 2 riječi i stankom ≥ 0,3 s (+ rub) plan.py prepozna po tekstu
    lako = [o for r in rez for o in r["uzimanja"] if o["uloga"] == "pokusaj" and o["oblik"] == "pocetak"
            and o.get("stanka_iza", 0) >= 0.3 and len(o["tekst"].split()) >= 2]
    assert lako and all(o["izbacen"] and o["razlog"] == "plan" for o in lako), \
        [(o["tekst"], o.get("odsjecci")) for o in lako if not o["izbacen"]]


def test_tablica_i_ponovi_plan(izmjereno, tmp_path):
    rad, rez = izmjereno
    t = mj.tablica(rez)
    assert "| reel1 |" in t and "**ukupno**" in t and "Po stanci" in t
    # ponovi plan na spremljenom transkriptu daje isto
    r2 = mj.ponovi_plan(rad / "reel1", ispis=lambda *a, **k: None)
    assert r2["izbaceno"] == rez[0]["izbaceno"] and r2["ime"] == "reel1"
    out = tmp_path / "t.json"
    assert mj.main(["tablica", str(rad / "reel1"), str(rad / "reel2"), "--json", str(out)]) == 0
    j = json.loads(out.read_text(encoding="utf-8"))
    assert len(j["reelovi"]) == 2 and "uzimanja" not in j["reelovi"][0] and j["ukupno"]["pokusaja"] > 0
    assert "Po razmaku koji whisper" in t
    assert any(o.get("razmak_whisper") is not None for o in rez[0]["uzimanja"] if o["uloga"] == "pokusaj")


def test_izvoz_uvoz_pa_plan(izmjereno, tmp_path):
    """Paket transkripata iz CI-ja → lokalno plan.py bez whispera daje isti rezultat."""
    rad, rez = izmjereno
    paket = tmp_path / "paket.json.gz"
    assert mj.main(["izvoz", str(rad / "reel1"), str(rad / "reel2"), "--izlaz", str(paket)]) == 0
    assert paket.stat().st_size < 200_000
    novi = mj.uvoz(paket, tmp_path / "rad")
    assert sorted(r.name for r in novi) == ["reel1", "reel2"]
    for r, staro in zip(sorted(novi), rez):
        r2 = mj.ponovi_plan(r, ispis=lambda *a, **k: None)
        assert (r2["izbaceno"], r2["krivo"], r2["pokusaja"]) == (staro["izbaceno"], staro["krivo"], staro["pokusaja"])


def test_ocjena_bez_rijeci_i_krivo_izbaceno():
    """Pokušaj bez riječi (whisper ga nije zapisao) izreže se sa stankom; misao izbačena u edit.json je krivo."""
    ref = {"trajanje": 10.0, "recenice": [{"t": "jedan dva tri", "s": 3.0, "e": 5.0}],
           "uzimanja": [
               {"s": 0.5, "e": 1.5, "misao": 1, "vrsta": "pocetak", "uloga": "pokusaj", "oblik": "pocetak",
                "isto_citanje": False, "stanka_prije": 0.3},
               {"s": 3.0, "e": 5.0, "misao": 1, "vrsta": "pocetak", "uloga": "zadrzi", "oblik": "cijelo",
                "isto_citanje": True, "stanka_prije": 1.5},
               {"s": 6.0, "e": 8.0, "misao": 2, "vrsta": "cisto", "uloga": "zadrzi", "oblik": "cijelo",
                "isto_citanje": True, "stanka_prije": 1.0}]}
    words = [{"w": "jedan", "s": 3.1, "e": 3.6}, {"w": "dva", "s": 3.7, "e": 4.2}, {"w": "tri", "s": 4.3, "e": 4.9},
             {"w": "četiri", "s": 6.1, "e": 7.0}, {"w": "pet", "s": 7.1, "e": 7.9}]
    edit = {"stil": "suncani", "odsjecci": [
        {"id": 1, "od": 3.1, "do": 4.9, "tekst": "jedan dva tri", "zadrzi": True},
        {"id": 2, "od": 6.1, "do": 7.9, "tekst": "četiri pet", "zadrzi": False, "napomena": "ponovljeno u #3? (auto)"}]}
    r = mj.ocijeni(ref, words, edit)
    assert r["izbaceno"] == 1 and r["razlozi"] == {"bez_rijeci": 1}
    assert r["krivo"] == 1 and r["uzimanja"][2]["krivo"] and r["uzimanja"][2]["odsjecci"]
    assert r["ponovljeno"] == 0 and r["uzimanja"][0]["glava_ostalo"] > 0.5 and r["dugih_rijeci"] == 0
    assert r["po_stanci"] == {"≥ 0,7 s": {"pokusaja": 1, "izbaceno": 1}}
    assert not r["prolazi"]


def test_duga_rijec_skriva_ponavljanje():
    """Whisper zapiše rečenicu jednom: riječi na lažnom početku, a ponovljeni dio „sakrije" u jednu predugu
    riječ (#129: „no" 22,1–26,4 s) → pokušaj ostaje i u videu se čuje dvaput."""
    ref = {"trajanje": 12.0, "recenice": [{"t": "jedan dva tri četiri", "s": 4.0, "e": 9.0}],
           "uzimanja": [
               {"s": 0.5, "e": 3.0, "misao": 1, "vrsta": "pocetak", "uloga": "pokusaj", "oblik": "pocetak",
                "isto_citanje": False, "stanka_prije": 0.3, "udio": 0.5},
               {"s": 4.0, "e": 9.0, "misao": 1, "vrsta": "pocetak", "uloga": "zadrzi", "oblik": "cijelo",
                "isto_citanje": True, "stanka_prije": 1.0, "udio": 1.0}]}
    words = [{"w": "jedan", "s": 0.6, "e": 1.5}, {"w": "dva", "s": 1.6, "e": 2.9},
             {"w": "tri", "s": 3.5, "e": 7.0}, {"w": "četiri", "s": 7.1, "e": 8.9}]
    edit = {"stil": "suncani", "odsjecci": [{"id": 1, "od": 0.6, "do": 8.9, "tekst": "jedan dva tri četiri",
                                            "zadrzi": True}]}
    r = mj.ocijeni(ref, words, edit)
    o = r["uzimanja"][0]
    assert not o["izbacen"] and o["ponovljeno"] and r["ponovljeno"] == 1
    assert r["dugih_rijeci"] == 2 and r["dugih_u_pokusajima"] == 1   # „tri" je u ponovnom početku, „četiri" nije
    assert r["najdulje_rijeci"][0].startswith("tri ")
    assert "u videu dvaput" in mj.tablica([dict(r, ime="x", minuta=0.2)])


def test_workflow():
    y = (TESTS.parent / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    for s in ("make_pokusaji.py", "mjerenje_pokusaja.py mjeri", "mjerenje_pokusaja.py tablica",
              "shofe-montaza/scripts/plan.py", "fleurs-hr_hr-test-v1", "GITHUB_STEP_SUMMARY", "workflow_dispatch",
              "mjerenje_pokusaja.py izvoz", "PAKET POCETAK", "PAKET KRAJ"):
        assert s in y, s


def test_paket_nosi_drugog_slusatelja(tmp_path):
    """M20.2a: riječi drugog slušatelja (Parakeet, transcript.json "drugi") idu kroz paket, da plan.py lokalno
    napiše iste oznake `[Parakeet: …]` u transcript.txt kao u CI-ju; bez njih paket je kao prije."""
    drugi = {"motor": "parakeet", "kvant": "fp32", "words": [{"w": "Dobar", "s": 0.1, "e": 0.4},
                                                             {"w": "dan.", "s": 0.45, "e": 0.8}]}
    for ime, tr in (("s", {"language": "hr", "words": [{"w": "Dobar", "s": 0.1, "e": 0.4, "p": 0.9},
                                                      {"w": "dam.", "s": 0.45, "e": 0.8, "p": 0.5}],
                           "obrada": {"motor": "whisper"}, "drugi": drugi}),
                     ("bez", {"language": "hr", "words": [{"w": "Da.", "s": 0.1, "e": 0.3}], "obrada": {}})):
        r = tmp_path / "rad" / ime
        (r / "projekt").mkdir(parents=True)
        (r / "referenca.json").write_text(json.dumps({"trajanje": 1.0, "recenice": []}), encoding="utf-8")
        (r / "projekt" / "transcript.json").write_text(json.dumps(tr), encoding="utf-8")
    paket = tmp_path / "p.json.gz"
    data = mj.izvoz([tmp_path / "rad" / "s", tmp_path / "rad" / "bez"], paket)
    assert data["s"]["drugi"] == drugi and "drugi" not in data["bez"]
    novi = {r.name: json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))
            for r in mj.uvoz(paket, tmp_path / "novi")}
    assert novi["s"]["drugi"] == drugi and "drugi" not in novi["bez"]
    assert [w["w"] for w in novi["s"]["words"]] == ["Dobar", "dam."]


def test_workflow_buka_i_slusatelj():
    """M20.2a: isti reelovi s bukom auta (ulaz `buka`) i drugi slušatelj (ulaz `slusatelj`) u pokusaji.yml."""
    y = (TESTS.parent / ".github" / "workflows" / "pokusaji.yml").read_text(encoding="utf-8")
    for s in ("buka:", "slusatelj:", "make_buka_auta.py napravi", "--snr \"$BUKA\"", "demand-tcar-16k-v1",
              "shofe-parakeet-fp32-v1", "modeli-shofe/parakeet-tdt-0.6b-v3-fp32",
              "SHOFE_DRUGI_SLUSATELJ: ${{ inputs.slusatelj || '' }}", "rad_buka/$ime",
              "mjerenje_ispravka.py pripremi rad_buka/*/", "PAKET BUKA POCETAK", "PAKET BUKA KRAJ",
              "rad_buka/paket.json.gz"):
        assert s in y, s
    # bez ulaza (PR, mjesečno) ništa od toga se ne pokreće
    assert y.count("env.BUKA != ''") >= 4


def test_put_u_buci_u_sazetku_i_paketu(tmp_path):
    """M20.2b: je li reel iz auta išao putem „govor u buci” (filtar + VAD na očišćenom) — iz transcript.json
    u log (sažetak reela) i u paket, jer se artefakt iz agentova okruženja ne može skinuti."""
    u_buci = {"vad_zvuk": "ciscenje", "vad_prag": None, "ulaz": None}
    tr = {"obrada": {"priprema_zvuka": {"tutnjava_db": 23.4, "filtar_hz": 200, "u_buci": u_buci}}}
    put = mj.put_u_buci(tr)
    assert put == {"tutnjava_db": 23.4, "filtar_hz": 200, "u_buci": u_buci}
    assert mj._opis_puta(put) == " · govor u buci: da (tutnjava +23 dB)"
    assert "govor u buci: ne (tutnjava +3 dB)" in mj._opis_puta(mj.put_u_buci(
        {"obrada": {"priprema_zvuka": {"tutnjava_db": 3.0, "filtar_hz": None}}}))
    assert mj.put_u_buci({"obrada": {}}) is None and mj._opis_puta(None) == ""
    r = tmp_path / "reel_x"
    (r / "projekt").mkdir(parents=True)
    (r / "referenca.json").write_text('{"trajanje": 1.0}', encoding="utf-8")
    (r / "projekt" / "transcript.json").write_text(json.dumps({**tr, "language": "hr", "words": []}),
                                                   encoding="utf-8")
    paket = mj.izvoz([r], tmp_path / "p.json.gz")
    assert paket["reel_x"]["obrada"]["put_u_buci"]["filtar_hz"] == 200


def test_drugi_slusatelj_u_stankama_paket_ocjena_i_usporedba(tmp_path):
    """M20.3a: riječi koje je drugi slušatelj dodao u stanku whispera ("izvor": "parakeet") idu kroz paket s
    izvorom, ocijene se prema referenci (iz rečenice ili ne) i usporede s istim prijepisom bez njih (plan.py)."""
    ref = {"trajanje": 10.0, "recenice": [{"t": "broj prisutnih bio je toliki", "s": 0.5, "e": 9.0}],
           "uzimanja": [
               {"s": 0.5, "e": 2.4, "misao": 1, "vrsta": "pocetak", "uloga": "pokusaj", "oblik": "pocetak",
                "isto_citanje": False, "stanka_prije": 0.3, "recenica": "Broj prisutnih bio je toliki."},
               {"s": 3.0, "e": 6.5, "misao": 1, "vrsta": "pocetak", "uloga": "zadrzi", "oblik": "cijelo",
                "isto_citanje": False, "stanka_prije": 0.6, "recenica": "Broj prisutnih bio je toliki."}]}
    words = [{"w": "Broj", "s": 0.6, "e": 1.0, "p": 0.9}, {"w": "prisutnih", "s": 1.0, "e": 1.6, "p": 0.9},
             {"w": "bio", "s": 1.6, "e": 1.9, "p": 0.9}, {"w": "je", "s": 1.9, "e": 2.3, "p": 0.9},
             {"w": "Broj", "s": 3.1, "e": 3.5, "p": 0.6, "izvor": "parakeet"},
             {"w": "prisutnih", "s": 3.5, "e": 4.2, "p": 0.6, "izvor": "parakeet"},
             {"w": "bio", "s": 4.6, "e": 4.9, "p": 0.9}, {"w": "je", "s": 4.9, "e": 5.2, "p": 0.9},
             {"w": "toliki.", "s": 5.2, "e": 6.3, "p": 0.9}]
    drugi_rupe = {"rupa": 1, "rijeci": 2, "popis": [{"od": 2.3, "do": 4.6, "tekst": "Broj prisutnih"}]}
    r = tmp_path / "rad" / "reel_x"
    (r / "projekt").mkdir(parents=True)
    (r / "referenca.json").write_text(json.dumps(ref), encoding="utf-8")
    (r / "projekt" / "transcript.json").write_text(json.dumps(
        {"language": "hr", "words": words, "obrada": {"motor": "whisper", "drugi_rupe": drugi_rupe}}),
        encoding="utf-8")
    paket = mj.izvoz([r], tmp_path / "p.json.gz")
    assert paket["reel_x"]["words"][4] == ["Broj", 3.1, 3.5, 0.6, "parakeet"] and len(paket["reel_x"]["words"][0]) == 4
    assert paket["reel_x"]["obrada"]["drugi_rupe"] == drugi_rupe
    novi = mj.uvoz(tmp_path / "p.json.gz", tmp_path / "novi")[0]
    tr = json.loads((novi / "projekt" / "transcript.json").read_text(encoding="utf-8"))
    assert tr["words"] == words
    rez = mj.ponovi_plan(novi, ispis=lambda *a, **k: None)
    assert rez["drugi_rupe"][0]["stvarno"] is True and rez["drugi_rupe"][0]["misao"] == 1
    b = rez["bez_drugih"]
    assert b["maknuto_rijeci"] == 2 and rez["izbaceno"] == 1 and b["izbaceno"] == 0     # bez njih pokušaj ostaje
    assert (tmp_path / "novi_bez_drugih" / "reel_x" / "pokusaji_mjerenje.json").exists()
    t = mj.tablica(mj._ucitaj([novi]))
    assert "### Riječi drugog slušatelja u stankama whispera" in t and "| reel_x | 2 | 0 → 1 / 1 |" in t
    assert "„Broj prisutnih“ · iz rečenice" in t
    # bez drugog slušatelja tablica je kao prije
    assert mj.tablica_drugih([{"ime": "a"}]) == []
