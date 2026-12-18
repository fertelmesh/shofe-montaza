"""M21.2c1b / M21.2c1c2: sažetak `canary_preuzimanje.yml` (pravo skidanje izdanja `canary.IZDANJE` na Linuxu i Windowsu)."""
import json
import sys
import types
from pathlib import Path

import pytest

KORIJEN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KORIJEN / "tests"))
import canary_preuzimanje as cp  # noqa: E402

REF = "Danas je lijep dan u Kutini. Sutra idemo autom na more."
WF = KORIJEN / ".github" / "workflows" / "canary_preuzimanje.yml"


def _mj(ime, tekst=REF, sustav="linux", procesor="AMD EPYC 9V74", s=8.0, ram=2600, mb=1373, drugi=1.2):
    return {"ime": ime, "tekst": tekst, "sustav": sustav, "procesor": procesor, "vnni": True, "jezgri": 4,
            "niti": 4, "ucitavanje_s": 3.1, "s_po_minuti": s, "minuta_zvuka": 3.0, "vrh_ram_mb": ram,
            "skidanje": {"sekundi": 40.0, "mb": mb, "drugi_s": drugi}}


def test_pokrivenost_umetnute_rijeci_ne_smetaju():
    lazni_pocetak = "Danas je, danas je lijep dan u Kutini. Sutra idemo, sutra idemo autom na more."
    assert cp.pokrivenost(REF, lazni_pocetak) == 1.0
    assert cp.pokrivenost(REF, "") == 0.0
    assert cp.pokrivenost(REF, "danas je lijep dan") == pytest.approx(4 / 11)
    assert cp.pokrivenost("", "bilo što") == 1.0


def test_referenca_tekst(tmp_path):
    p = tmp_path / "referenca.json"
    p.write_text(json.dumps({"recenice": [{"t": "Prva.", "s": 0, "e": 1}, {"t": "Druga.", "s": 2, "e": 3}],
                             "uzimanja": [{"t": ""}]}), encoding="utf-8")
    assert cp.referenca_tekst(p) == "Prva. Druga."


def test_sazetak_prolazi_i_tablica_po_procesoru():
    md, greske = cp.sazetak([_mj("Linux-1"), _mj("Windows-1", sustav="win32", procesor="Intel Xeon 8573C", s=11.0),
                             _mj("Windows-2", sustav="win32", procesor="Intel Xeon 8573C", s=13.0)], REF)
    assert greske == []
    assert "| Linux-1 (linux) | AMD EPYC 9V74 | da | 4 / 4 | 40 s, 1373 MB (34 MB/s) | 1,2 s | 3,1 s | 8,0 s | 2,5 GB | 100 %" in md
    assert "| Intel Xeon 8573C | da | win32 | 2 | 12,0 s |" in md
    assert "najmanje 100,0 %" in md


@pytest.mark.parametrize("pokvari, poruka", [
    (lambda L: L[1].update(tekst=""), "pokrivenost"),
    (lambda L: L[1].update(tekst="Danas je lijep dan u Kutini. Sutra idemo autobusom na more i dalje."),
     "slaganje teksta"),
    (lambda L: L[0]["skidanje"].update(mb=815), "skinuto 815 MB"),
    (lambda L: L[0].update(skidanje={}), "nema skidanje.json"),
])
def test_sazetak_greske(pokvari, poruka):
    L = [_mj("Linux-1"), _mj("Windows-1", sustav="win32")]
    pokvari(L)
    md, greske = cp.sazetak(L, REF)
    assert any(poruka in g for g in greske), greske
    assert "**Greške:**" in md


def test_sazetak_bez_mjerenja_je_greska():
    assert cp.sazetak([], REF)[1]


def test_main_sazetak_i_mapa_bez_mjerenja(tmp_path):
    ref = tmp_path / "referenca.json"
    ref.write_text(json.dumps({"recenice": [{"t": REF}]}), encoding="utf-8")
    mape = []
    for ime in ("mjerenje-Linux-1", "mjerenje-Windows-1"):
        d = tmp_path / ime
        d.mkdir()
        m = _mj(ime)
        (d / "skidanje.json").write_text(json.dumps(m.pop("skidanje")), encoding="utf-8")
        (d / "mjerenje.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        mape.append(str(d))
    md = tmp_path / "s.md"
    assert cp.main(["sazetak", *mape, "--referenca", str(ref), "--md", str(md)]) == 0
    assert "| Linux-1 (linux)" in md.read_text(encoding="utf-8")
    prazna = tmp_path / "mjerenje-Windows-2"
    prazna.mkdir()
    assert cp.main(["sazetak", *mape, str(prazna), "--referenca", str(ref), "--md", str(md)]) == 1
    assert "mjerenje-Windows-2: nema mjerenje.json" in md.read_text(encoding="utf-8")


def _lazni_doctor(model, drugi_skida=False, kod=0):
    pozivi = []

    def doctor(*arg):
        pozivi.append(arg)
        prvi = len(pozivi) == 1
        out = ("Skidam Canary-1B-v2 int8 …\n" if prvi or drugi_skida else "") + \
            f"[OK] canary: Canary-1B-v2 int8 1373 MB\n   {model}\n"
        return types.SimpleNamespace(returncode=kod, stdout=out, stderr="")
    return doctor, pozivi


def _model(tmp_path):
    import canary
    m = tmp_path / canary.IZDANJE
    m.mkdir()
    redci = []
    for ime in canary.NUZNE:
        (m / ime).write_bytes(b"x" * 1000)
        redci.append(f"{'a' * 64}  {ime}")
    (m / canary.POPIS).write_text("\n".join(redci) + "\n", encoding="utf-8")
    return m


def test_skini_dvaput_drugi_bez_skidanja(tmp_path):
    doctor, pozivi = _lazni_doctor(_model(tmp_path))
    assert cp.skini(tmp_path / "mj", doctor=doctor) == 0
    assert pozivi == [("--preuzmi", "canary")] * 2
    sk = json.loads((tmp_path / "mj" / "skidanje.json").read_text(encoding="utf-8"))
    assert set(sk) == {"sekundi", "mb", "drugi_s"} and sk["mb"] == 0      # 4 × 1000 B


def test_skini_drugi_poziv_ponovo_skida(tmp_path):
    doctor, _ = _lazni_doctor(_model(tmp_path), drugi_skida=True)
    assert cp.skini(tmp_path / "mj", doctor=doctor) == 1


def test_skini_greska_i_nepotpuna_mapa(tmp_path):
    doctor, _ = _lazni_doctor(_model(tmp_path), kod=1)
    assert cp.skini(tmp_path / "a", doctor=doctor) == 1
    doctor, _ = _lazni_doctor(tmp_path / "nema")
    assert cp.skini(tmp_path / "b", doctor=doctor) == 1


def test_workflow():
    t = WF.read_text(encoding="utf-8")
    for x in ("shofe-montaza/scripts/canary.py", "shofe-montaza/scripts/doctor.py", "tests/canary_preuzimanje.py",
              ".github/workflows/canary_preuzimanje.yml"):
        assert f"- {x}" in t                                   # PR koji ih dira pokrene pravo skidanje
    assert "os: [ubuntu-latest, windows-latest]" in t and "ponavljanje: [1, 2]" in t
    assert 'SHOFE_MODELI=$RUNNER_TEMP/canary-modeli' in t and "actions/cache" not in t.split("preuzmi:")[1]
    assert "python -m pip install -r shofe-montaza/requirements.txt" in t       # paketi kao kod Marka
    assert "tests/canary_preuzimanje.py skini" in t
    assert "canary.py auto/govor.wav --mjeri" in t
    assert "--snr 10" in t and "make_buka_auta.py preuzmi" in t                 # pravi DEMAND, u CI-ju obavezan
    assert "--referenca auto/referenca.json" in t
    assert "contents: read" in t


# --- M21.2c1c2: izdanje v2 — tekst na svakom poslu, slaganje po razredu procesora --------------------------------

DUGI = " ".join(f"rijec{i}" for i in range(50))   # 50 različitih riječi (ponavljanje zbuni difflib)
DVIJE_DRUGE = DUGI.replace("rijec7 ", "Koze ").replace("rijec31 ", "Goze ")   # 2 / 50 drukčije → 96 %


def _bez_vnni(m, avx512=False):
    m.update(vnni=False, avx512=avx512, procesor="AMD EPYC 7763 64-Core Processor")
    return m


def _s_vnni(m):
    m.update(vnni=True, avx512=True)
    return m


def test_bez_vnni_smece_uvijek_pada():
    """v1 na EPYC 7763 („tone, tone, …”, run 50255358684): pokrivenost se provjerava i na poslu bez VNNI-ja."""
    L = [_s_vnni(_mj("Linux-1", tekst=DUGI)), _bez_vnni(_mj("Windows-1", sustav="win32", tekst="tone, " * 200))]
    _, greske = cp.sazetak(L, DUGI)
    assert any("Windows-1: pokrivenost" in g for g in greske)
    assert any("Linux-1 ↔ Windows-1" in g and "drugi razred procesora" in g for g in greske)


def test_drugi_razred_procesora_blaza_granica():
    """v2 (run 50276718757): EPYC 7763 ↔ VNNI 96,2 % — pokoja riječ, prolazi granicu drugog razreda (93 %)."""
    assert 0.93 < cp.slaganje(DUGI, DVIJE_DRUGE) < 0.97
    L = [_s_vnni(_mj("Linux-1", tekst=DUGI)), _s_vnni(_mj("Linux-2", tekst=DUGI)),
         _bez_vnni(_mj("Windows-1", sustav="win32", tekst=DVIJE_DRUGE)),
         _bez_vnni(_mj("Windows-2", sustav="win32", tekst=DVIJE_DRUGE))]
    md, greske = cp.sazetak(L, DUGI)
    assert greske == [], greske
    assert "Poslova bez VNNI-ja: 2 (AMD EPYC 7763 64-Core Processor)" in md


def test_isti_razred_procesora_stroga_granica():
    L = [_s_vnni(_mj("Linux-1", tekst=DUGI)), _s_vnni(_mj("Linux-2", tekst=DVIJE_DRUGE))]
    _, greske = cp.sazetak(L, DUGI)
    assert any("Linux-1 ↔ Linux-2" in g and "isti razred procesora" in g for g in greske)


def test_razred_je_vnni_i_avx512():
    """Bez VNNI-ja s AVX-512 (npr. Skylake) i bez AVX-512 (Zen 3) su drugi razredi: druge int8 jezgre."""
    a = _bez_vnni(_mj("A"), avx512=True)
    b = _bez_vnni(_mj("B"), avx512=False)
    assert cp.razred(a) != cp.razred(b) and cp.razred(a) == (False, True)
    _, greske = cp.sazetak([a | {"tekst": DUGI}, b | {"tekst": DVIJE_DRUGE}], DUGI)
    assert greske == []


def test_bez_ijednog_posla_bez_vnni_napise_ali_ne_pada():
    md, greske = cp.sazetak([_s_vnni(_mj("Linux-1")), _s_vnni(_mj("Windows-1", sustav="win32"))], REF)
    assert greske == []
    assert "Poslova bez VNNI-ja: 0 — GitHub nije dao procesor bez VNNI-ja" in md


def test_nema_vise_zastavice_samo_vnni():
    """Zastavica `--samo-vnni` bila je samo za izdanje v1; v2 mora proći i bez VNNI-ja."""
    import canary
    assert canary.IZDANJE != "canary-int8pc-v1"
    assert "--samo-vnni" not in WF.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        cp.main(["sazetak", "--referenca", "x.json", "--samo-vnni"])
    with pytest.raises(TypeError):
        cp.sazetak([], REF, samo_vnni=True)
