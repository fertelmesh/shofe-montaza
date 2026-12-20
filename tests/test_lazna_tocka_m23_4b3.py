"""M23.4b3a: lažna točka u buci auta — Parakeet uz riječ koja završava rečenicu zapiše i koliko je bio siguran u
točku (`pk`), a paket isječaka je nosi kao 5. stupac."""
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import common  # noqa: E402
import parakeet  # noqa: E402
import mjerenje_isjecaka as M  # noqa: E402


def test_pk_je_vjerojatnost_tocke():
    tokens = [" Dob", "ro", "došli", " u", " Kut", "inu", ",", " Mar", "ko", ".", " Kako", " si", "?"]
    t = [i * 0.1 for i in range(len(tokens))]
    lp = [-0.1] * len(tokens)
    lp[9], lp[12] = float(np.log(0.42)), float(np.log(0.9))
    w = parakeet.rijeci_iz_tokena(tokens, t, None, lp)
    assert [x["w"] for x in w] == ["Dobrodošli", "u", "Kutinu,", "Marko.", "Kako", "si?"]
    assert w[3]["pk"] == 0.42 and w[5]["pk"] == 0.9
    assert all("pk" not in x for x in w[:3] + [w[4]])        # zarez i riječ bez interpunkcije: nema pk
    # bez vjerojatnosti (stariji sherpa-onnx): nema ni pk
    assert all("pk" not in x for x in parakeet.rijeci_iz_tokena(tokens, t))


def test_pk_tocka_unutar_broja_nije_kraj():
    """„11" „." „000" „," → „11.000," — točka je dio broja, riječ ne završava točkom → nema pk; „2016" „." ima."""
    tokens = [" i", " 11", ".", "000", ",", " 2016", "."]
    lp = [float(np.log(0.5))] * len(tokens)
    w = parakeet.rijeci_iz_tokena(tokens, [i * 0.1 for i in range(len(tokens))], None, lp)
    assert [x["w"] for x in w] == ["i", "11.000,", "2016."]
    assert "pk" not in w[1] and w[2]["pk"] == 0.5


def test_pk_s_navodnikom():
    tokens = [" kraj", ".", "”"]
    w = parakeet.rijeci_iz_tokena(tokens, [0, 0.1, 0.2], None, [-0.1, float(np.log(0.3)), -0.1])
    assert w[0]["w"] == "kraj.”" and w[0]["pk"] == 0.3


def test_lazna_tocka_maknuta_bez_pk():
    words = [{"w": "traumu.", "s": 0.0, "e": 0.5, "p": 0.9, "pk": 0.3},
             {"w": "prije", "s": 0.55, "e": 0.9, "p": 0.9}]
    out, n = common.makni_lazne_tocke(words)
    assert n == 1 and out[0]["w"] == "traumu" and "pk" not in out[0]
    assert words[0]["pk"] == 0.3                         # ulaz se ne mijenja


def test_nastavak_nosi_pk_zadnjeg_dijela():
    words = [{"w": "SAD", "s": 0.0, "e": 0.3, "p": 0.9, "pk": 0.2}, {"w": "-a.", "s": 0.3, "e": 0.5, "p": 0.8, "pk": 0.7}]
    out = common.spoji_nastavke(words)
    assert len(out) == 1 and out[0]["w"] == "SAD-a." and out[0]["pk"] == 0.7
    out = common.spoji_nastavke([{"w": "10", "s": 0.0, "e": 0.3, "pk": 0.2}, {"w": ".000", "s": 0.3, "e": 0.5}])
    assert out[0]["w"] == "10.000" and "pk" not in out[0]


def test_paket_nosi_pk(tmp_path):
    rad = tmp_path / "rad" / "r1"
    (rad / "projekt").mkdir(parents=True)
    (rad / "referenca.json").write_text(json.dumps({"recenice": []}), encoding="utf-8")
    words = [{"w": "Dobar", "s": 0.0, "e": 0.3, "p": 0.9}, {"w": "dan.", "s": 0.3, "e": 0.6, "p": 0.8, "pk": 0.55}]
    (rad / "projekt" / "transcript.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    M.izvoz([rad], tmp_path / "p.json.gz")
    sirovo = json.loads(gzip.decompress((tmp_path / "p.json.gz").read_bytes()))
    assert sirovo["r1"]["words"] == [["Dobar", 0.0, 0.3, 0.9], ["dan.", 0.3, 0.6, 0.8, 0.55]]
    r = M.uvoz(tmp_path / "p.json.gz", tmp_path / "uvoz")[0]
    back = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert back == words


def test_stari_paket_bez_pk():
    """Paketi prije M23.4b3a (4 stupca) uvezu se kao i prije."""
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        r = M.uvoz(ROOT / "tests/fixtures/isjecci_sabor_buka/paket_sabor_buka10.json.gz", Path(t))[0]
        w = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8"))["words"]
    assert len(w) == 3243 and all("pk" not in x for x in w)
