"""M21.2c2a: oznaka `[Canary: …]` u koraku 7 (tests/canary_oznake.py)."""
import json
import sys
from pathlib import Path

KORIJEN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KORIJEN / "tests"))
sys.path.insert(0, str(KORIJEN / "shofe-montaza" / "scripts"))

import canary_oznake as co  # noqa: E402
import mjerenje_ispravka as mi  # noqa: E402

M21_1B3 = KORIJEN / "tests" / "fixtures" / "ispravak_buka" / "m21_1b3"


def _reel():
    txt = ("   #1   00:00.50-00:02.00  Nitko ne zna tko je napisao   [Parakeet: „Nitko” → „Netko”]\n"
           "X  #2   00:02.00-00:03.00  Nitko ne\n"
           "   #3   00:03.20-00:05.00  ovaj veliki dokumet.\n"
           "   #4   00:09.00-00:10.00  Kraj prića.\n")
    return {"referenca": "Nitko ne zna tko je napisao ovaj veliki dokument. Kraj priče.", "minuta": 0.2,
            "odsjecci": [{"id": 1, "od": 0.5, "do": 2.0, "tekst": "Nitko ne zna tko je napisao"},
                         {"id": 3, "od": 3.2, "do": 5.0, "tekst": "ovaj veliki dokumet."},
                         {"id": 4, "od": 9.0, "do": 10.0, "tekst": "Kraj prića."}],
            "transcript_txt": txt}


def test_neslaganja_teksta_kao_rijeci_bez_vremena():
    words = [{"w": w} for w in "Nitko ne zna tko je".split()]
    nes = co.neslaganja_teksta(words, "Netko ne zna, tko je.")
    assert nes == [{"i": [0], "w": "Nitko", "d": "Netko"}]
    assert co.neslaganja_teksta(words, "") == []
    assert co.rijeci_teksta("a  b") == [{"w": "a"}, {"w": "b"}]


def test_oznake_po_komadu_i_odsjecku():
    r = _reel()
    treci = {"tekst": "x", "komadi": [{"od": 0.35, "do": 5.15, "tekst": "Nitko ne zna tko je napisao ovaj veliki "
                                                                         "dokument."},
                                      {"od": 8.85, "do": 10.15, "tekst": "Kraj priče."}]}
    oz = co.oznake_reela(r, treci)
    assert {k: [(x["w"], x["d"]) for x in v] for k, v in oz.items()} == {
        3: [("dokumet", "dokument")], 4: [("prića", "priče")]}
    # stari zapis bez komada: cijeli reel kao jedan komad
    oz2 = co.oznake_reela(r, {"tekst": "Nitko ne zna tko je napisao ovaj veliki dokument. Kraj priče."})
    assert set(oz2) == {3, 4}


def test_dodaj_oznake_u_transcript_i_parakeet_ostaje_citljiv():
    skup = {"reel_reel1": _reel()}
    treci = {"model": "canary-v2", "zvuk": "mijes", "reelovi": {"reel_reel1": {
        "tekst": "Netko ne zna tko je napisao ovaj veliki dokument. Kraj priče."}}}
    novi = co.dodaj_oznake(skup, treci)
    txt = novi["reel_reel1"]["transcript_txt"].splitlines()
    assert txt[0].endswith("[Parakeet: „Nitko” → „Netko”]   [Canary: „Nitko” → „Netko”]")
    assert txt[1] == "X  #2   00:02.00-00:03.00  Nitko ne"                 # izbačeni redak bez oznake
    assert txt[2].endswith("[Canary: „dokumet” → „dokument”]")
    assert mi.oznake_parakeeta(novi["reel_reel1"]) == {1: [("Nitko", "Netko")]}
    assert novi["reel_reel1"]["canary"]["4"] == [["prića", "priče"]]
    assert skup["reel_reel1"]["transcript_txt"].count("Canary") == 0            # izvorni skup netaknut


def test_korisnost_broji_bolje_gore_i_slaganje_s_parakeetom():
    skup = {"reel_reel1": _reel()}
    treci = {"reelovi": {"reel_reel1": {"tekst": "Netko ne zna tko je napisao ovaj veliki dokument. Kraj priče."}}}
    k = co.korisnost(co.dodaj_oznake(skup, treci))["motori"]
    assert k["Canary"]["oznaka"] == 3 and k["Canary"]["bolje"] == 2 and k["Canary"]["gore"] == 1
    assert k["Parakeet"]["gore"] == 1 and k["Canary = Parakeet"]["oznaka"] == 1
    assert k["Canary = Parakeet"]["gore"] == 1 and k["Canary ≠ Parakeet"]["bolje"] == 2


def test_zamijeni_po_tokenima():
    assert co._zamijeni("ovaj veliki dokumet.", "dokumet", "dokument") == ("ovaj veliki dokument", True)
    assert co._zamijeni("EU -a je", "EU a", "EU-a") == ("EU-a je", True)
    assert co._zamijeni("a b", "c", "d") == ("a b", False)


def test_upute_ubace_odlomak_iza_parakeeta():
    k = {"motori": {"Canary": {"udio_bolje": 0.6}, "Canary = Parakeet": {"udio_bolje": 0.91}}}
    u = co.upute(k)
    assert u.startswith("- Fix misheard words")
    i, j = u.index("[Parakeet: „a” → „b”"), u.index("[Canary: „a” → „b”]")
    assert i < j < u.index("[čuo samo Parakeet")
    assert "about 3 in 5" in u and "about 9 in 10" in u
    assert co._rijecima(None) == "most" and co._rijecima(0.5) == "about 1 in 2"


def test_v1_na_skupu_m21_1b3_canary_korisniji_od_parakeeta():
    """Rani pogled (izdanje v1 tekst M21.2b, bez komada): oznaka Canaryja češće popravi nego pokvari, Parakeetova
    obrnuto; gdje oba čuju isto, gotovo uvijek popravi."""
    skup = json.loads((M21_1B3 / "skup_buka.json").read_text(encoding="utf-8"))
    treci = json.loads((KORIJEN / "tests" / "fixtures" / "treci_auto" / "m21_2b" / "canary_int8pc_mijes_buka.json")
                       .read_text(encoding="utf-8"))
    k = co.korisnost(co.dodaj_oznake(skup, treci))["motori"]
    assert k["Canary"]["udio_bolje"] > 0.5 > k["Parakeet"]["udio_bolje"]
    assert k["Canary = Parakeet"]["udio_bolje"] > 0.85


def _ocjena_m21_2c2a():
    skup = json.loads((M21_1B3 / "skup_buka_canary.json").read_text(encoding="utf-8"))
    isp = {f"{v}{i}": json.loads((M21_1B3 / f"ispravci_buka_{'canary_' if v == 'c' else ''}opus{i}.json")
                                 .read_text(encoding="utf-8")) for v in ("o", "c") for i in (1, 2, 3, 4)}
    return skup, isp, mi.ocijeni(skup, isp)


def test_m21_2c2a_skup_s_oznakama_iz_izdanja_v2():
    """Skup m21_1b3 + tekst izdanja v2 po komadu (run 50312870486): 159 oznaka Canaryja, Parakeetove netaknute."""
    skup = json.loads((M21_1B3 / "skup_buka.json").read_text(encoding="utf-8"))
    treci = json.loads((KORIJEN / "tests" / "fixtures" / "treci_auto" / "m21_2c2a" / "canary_v2_mijes_buka.json")
                       .read_text(encoding="utf-8"))
    assert treci["kvantizacija"]["izdanje"] == "canary-int8pc-v2"
    assert all(r.get("komadi") for r in treci["reelovi"].values())
    novi = co.dodaj_oznake(skup, treci)
    spremljeno = json.loads((M21_1B3 / "skup_buka_canary.json").read_text(encoding="utf-8"))
    assert novi == spremljeno
    assert sum(len(v) for r in novi.values() for v in r["canary"].values()) == 159
    for ime in skup:
        assert mi.oznake_parakeeta(novi[ime]) == mi.oznake_parakeeta(skup[ime])
    k = co.korisnost(novi)["motori"]
    assert (k["Canary"]["bolje"], k["Canary"]["gore"]) == (87, 34) and k["Parakeet"]["udio_bolje"] < 0.35
    assert k["Canary = Parakeet"]["gore"] == 0


def test_m21_2c2a_oznaka_pomaze_premalo_za_proizvod():
    """4 nova Opus agenta s oznakom prema 4 bez nje (M21.1b4 opus1–2 + dva nova): nakon Claudea u prosjeku
    6,5 → 5,8 pogrešnih riječi u minuti (jednakovrijedno 3,7 → 3,3) — ispod praga M21.2 (≥ 1 / min manje);
    pokvarenih isto. Claude s oznakom već iskoristi gotovo sve što Canary čuje točno (preostalo ≤ 0,3 / min)."""
    skup, isp, rez = _ocjena_m21_2c2a()
    minuta = sum(r["minuta"] for r in skup.values())

    def prosjek(v, polje):
        return sum(sum(rez[ime][f"{v}{i}"][polje] for ime in skup) for i in (1, 2, 3, 4)) / 4 / minuta
    o, c = prosjek("o", "pogresaka"), prosjek("c", "pogresaka")
    oj, cj = prosjek("o", "jednakovrijedno"), prosjek("c", "jednakovrijedno")
    assert 6.4 < o < 6.6 and 5.7 < c < 5.9 and 0.5 < o - c < 1.0
    assert 0.3 < oj - cj < 0.5
    sve_c = [sum(rez[ime][f"c{i}"]["pogresaka"] for ime in skup) for i in (1, 2, 3, 4)]
    assert max(sve_c) <= 61                                       # svaki s oznakom ≤ najbolji M21.1b4 (63)
    for i in (1, 2, 3, 4):
        uk = 0
        for ime, r in skup.items():
            j = dict(isp[f"c{i}"].get(ime, {}))
            prije = co._gresaka(r, j)
            for sid, lista in co.oznake_iz_txt(r, co._OZNAKA).items():
                for w, d in lista:
                    cur = j.get(str(sid), next(s["tekst"] for s in r["odsjecci"] if s["id"] == sid))
                    novi, ok = co._zamijeni(cur, w, d)
                    if ok and co._gresaka(r, {**j, str(sid): novi}) < co._gresaka(r, j):
                        j[str(sid)] = novi
            uk += prije - co._gresaka(r, j)
        assert uk / minuta <= 0.3
