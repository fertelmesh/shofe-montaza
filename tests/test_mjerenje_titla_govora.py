"""M17.3a: titl spontanog govora iz paketa poluglasova (tekst govora + whisperova sigurnost riječi)."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_ispravka as mi  # noqa: E402
import mjerenje_poluglasova as mp  # noqa: E402
import mjerenje_titla_govora as mtg  # noqa: E402


def _w(t, s, p=0.95):
    return {"w": t, "s": s, "e": s + 0.4, "p": p}


def _rad(tmp_path):
    """Lažni RAD kakav napravi `mjeri` za način reel: dva govora, svaki svoj projekt."""
    rad = tmp_path / "rad"
    ref = {"trajanje": 30.0, "izvor": "test",
           "govori": [{"id": "g0", "govornik": "A", "s": 0.0, "e": 10.0,
                       "tekst": "poštovani predsjedniče imamo trinaest zakona"},
                      {"id": "g1", "govornik": "B", "s": 11.0, "e": 20.0, "tekst": "vlada nije ništa napravila"}],
           "snimke": [{"id": "s0", "govor": 0, "s": 0.0, "e": 9.0, "t": "x"},
                      {"id": "s1", "govor": 1, "s": 11.0, "e": 17.0, "t": "y"}],
           "recenice": [{"t": "poštovani predsjedniče imamo trinaest zakona", "govor": 0},
                        {"t": "vlada nije ništa napravila", "govor": 1}]}
    words = [
        [_w("Poštovani", 0.0), _w("predsjedniče,", 0.5), _w("imamo", 1.0), _w("13", 1.5, 0.4),
         _w("zakona.", 2.0)],
        [_w("Vlada", 0.0), _w("nije", 0.5), _w("niša", 1.0, 0.3), _w("napravila", 1.5, 0.45), _w("eto.", 2.0, 0.9)],
    ]
    projekti = []
    for k, ws in enumerate(words):
        d = rad / f"reel{k:02d}" / "projekt"
        d.mkdir(parents=True)
        (d / "transcript.json").write_text(json.dumps({"words": ws}), encoding="utf-8")
        edit = {"odsjecci": [{"id": 1, "od": 0.0, "do": 2.5, "tekst": " ".join(w["w"] for w in ws),
                              "zadrzi": True}]}
        (d / "edit.json").write_text(json.dumps(edit), encoding="utf-8")
        (d / "transcript.txt").write_text(f"[1] 00:00 {edit['odsjecci'][0]['tekst']}\n", encoding="utf-8")
        projekti.append({"ime": f"reel{k:02d}", "pomak": 0.0, "trajanje": 3.0})
    (rad / "projekti.json").write_text(json.dumps({"nacin": "reel", "projekti": projekti}), encoding="utf-8")
    (rad / "poluglasovi.json").write_text("[]", encoding="utf-8")
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return rad


def test_pripremi_isti_oblik_kao_ispravak(tmp_path):
    skup = mtg.pripremi(_rad(tmp_path))
    assert list(skup) == ["reel00", "reel01"]
    r = skup["reel01"]
    assert r["referenca"] == "vlada nije ništa napravila"
    assert r["minuta"] == 0.1                      # 6 s snimki govora
    assert [w["p"] for w in r["rijeci"]] == [0.95, 0.95, 0.3, 0.45, 0.9]
    assert r["transcript_txt"].startswith("[1]")
    # mjerenje_ispravka radi na istom skupu bez promjene
    o = mi.ocijeni(skup, {"claude": {"reel01": {"1": "Vlada nije ništa napravila."}}})
    assert o["reel01"]["prije"]["jednakovrijedno"] == 2      # niša → ništa, višak „eto”
    assert o["reel01"]["claude"]["jednakovrijedno"] == 0
    assert o["reel00"]["prije"]["jednakovrijedno"] == 0      # 13 = trinaest
    assert "Vlada" in mi.zadatak(skup)


def test_pogreske_i_jednakovrijedno():
    rw = [_w("imamo", 0), _w("13", 1, 0.2), _w("zakona", 2), _w("i", 3, 0.3)]
    bl = mtg.pogreske("imamo trinaest zakona", rw)
    assert len(bl) == 1 and bl[0]["vrsta"] == "visak" and bl[0]["rijeci"] == [3]
    # ispušteno: susjedne riječi titla nose pogrešku
    bl = mtg.pogreske("vlada nije ništa napravila", [_w("vlada", 0), _w("nije", 1), _w("napravila", 2)])
    assert bl[0]["vrsta"] == "ispusteno" and bl[0]["rijeci"] == [1, 2] and bl[0]["pogresaka"] == 1


def test_kalibracija_preciznost_odziv(tmp_path):
    k = mtg.kalibracija(mtg.pripremi(_rad(tmp_path)), pragovi=(0.35, 0.5))
    assert k["pogresaka"] == 2 and k["rijeci"] == 10
    p35, p50 = k["pragovi"]
    # < 0,35: samo „niša” (pogrešna) → preciznost 1, odziv ½ (višak „eto” p 0,9 nije označen)
    assert (p35["oznaceno"], p35["preciznost"], p35["odziv"]) == (1, 1.0, 0.5)
    # < 0,5: + „13” (jednakovrijedno, nije pogreška) i „napravila” (točna)
    assert (p50["oznaceno"], p50["preciznost"], p50["odziv"]) == (3, round(1 / 3, 3), 0.5)
    md = mtg.tablica(k)
    assert "u minuti" in md and "| 0,35 |" in md


def test_cli(tmp_path, capsys):
    rad = _rad(tmp_path)
    mtg.main(["pripremi", str(rad), "--izlaz", str(tmp_path / "skup.json")])
    mtg.main(["sigurnost", str(tmp_path / "skup.json"), "--md", str(tmp_path / "k.md"),
              "--json", str(tmp_path / "k.json"), "--primjeri", "5"])
    out = capsys.readouterr().out
    assert "niša" in out and (tmp_path / "k.md").exists()
    assert json.loads((tmp_path / "k.json").read_text(encoding="utf-8"))["pogresaka"] == 2


def test_paket_nosi_tekst_govora_i_transcript_txt(tmp_path):
    rad = _rad(tmp_path)
    np.save(rad / "p.npy", np.zeros(10, np.uint8))
    paket = mp.izvoz(rad, tmp_path / "paket.npz")
    novi = mp.raspakiraj(paket, tmp_path / "novi")
    ref = json.loads((novi / "referenca.json").read_text(encoding="utf-8"))
    assert ref["govori"][1]["tekst"] == "vlada nije ništa napravila"
    assert (novi / "reel00" / "projekt" / "transcript.txt").read_text(encoding="utf-8").startswith("[1]")
    assert mtg.pripremi(novi)["reel01"]["referenca"] == "vlada nije ništa napravila"


def _dugo(tmp_path):
    """Lažni RAD načina dugo: Parakeet na cijeloj snimci (vremena cijele snimke)."""
    d = tmp_path / "dugo" / "dugo" / "projekt"
    d.mkdir(parents=True)
    ws = [_w("Poštovani", 0.5), _w("predsjedniče", 1.0), _w("imamo", 2.0), _w("trinaest", 3.0), _w("zakona", 4.0),
          _w("Vlada", 11.5), _w("nije", 12.0), _w("ništa", 13.0), _w("napravila", 14.0)]
    (d / "transcript.json").write_text(json.dumps({"words": ws}), encoding="utf-8")
    return tmp_path / "dugo"


def _rad_s_recenicama(tmp_path):
    rad = _rad(tmp_path)
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    for k, r in enumerate(ref["recenice"]):
        r["prva_snimka"] = r["zadnja_snimka"] = k
    (rad / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return rad


def test_drugi_motor_kao_drugi_citac(tmp_path):
    skup = mtg.pripremi(_rad_s_recenicama(tmp_path), _dugo(tmp_path))
    assert skup["reel01"]["druga_citanja"] == [{"recenica": 0, "tekst": "Vlada nije ništa napravila", "udio": 1.0}]
    o = mi.ocijeni(skup, {})
    # „niša” Parakeet čuje kao tekst (samo whisper krivo), „eto” Parakeet nema (drugi kao tekst)
    assert o["reel01"]["prije"]["citac"]["drugi kao tekst"] == 2
    # whisper ≠ Parakeet: „niša” i „eto” (indeksi 2 i 4)
    assert mtg.neslaganje_motora(skup["reel01"]) == {2, 4}
    k = mtg.kalibracija(skup, pragovi=(0.35,))
    red = {r["prag"]: r for r in k["pragovi"]}
    # + „13” ≠ „trinaest” u reel00: različit zapis istog (nije pogreška) → preciznost 2 / 3
    assert red["whisper ≠ Parakeet"]["odziv"] == 1.0 and red["whisper ≠ Parakeet"]["preciznost"] == 0.667
    assert "whisper ≠ Parakeet" in mtg.tablica(k)


def test_jednakovrijedno_zapisnik_sabora():
    assert mi.jednakovrijedno("Vlada RH, EU i PDV, kada tzv.") == \
        mi.jednakovrijedno("vlada Republike Hrvatske, Europske unije i poreza na dodanu vrijednost, kad takozvani")
    # M17.3c: lokativ „Republici”, padež kratice („EU-a”), približni broj („desetak” = „10-ak”)
    assert mi.jednakovrijedno("u Republici Hrvatskoj i RH-u") == ["u", "rh", "i", "rh"]
    assert mi.jednakovrijedno("članice EU-a, PDV-om") == mi.jednakovrijedno("članice Europske unije, porezom na dodanu vrijednost")
    assert mi.jednakovrijedno("desetak godina, 80-ak ljudi, stotinjak") == \
        mi.jednakovrijedno("10-ak godina, osamdesetak ljudi, 100-injak")
    assert mi.jednakovrijedno("republikanci hrvatski") == ["republikanci", "hrvatski"]
    assert mi.jednakovrijedno("akcija deset") == ["akcija", "10"]
    assert mi.jednakovrijedno("sada")[0] == "sad"
    assert mi.jednakovrijedno("kadar") == ["kadar"]


def test_slusatelj_oznake_u_transcript_txt(tmp_path):
    """M17.3b: --slusatelj = transcript.txt kakav bi plan.py napisao s drugim slušateljem (Parakeetove riječi
    paketa `dugo` u vremenu reela) + oznaka `drugi` na riječima za kalibraciju."""
    rad = _rad_s_recenicama(tmp_path)
    pj = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    pj["projekti"][1].update(pomak=11.0, trajanje=9.0)
    (rad / "projekti.json").write_text(json.dumps(pj), encoding="utf-8")
    for k in range(2):
        p = rad / f"reel{k:02d}" / "projekt" / "transcript.txt"
        p.write_text("   #1   00:00.00-00:02.50  tekst\n", encoding="utf-8")
    dugo = _dugo(tmp_path)
    skup = mtg.pripremi(rad, dugo, slusatelj=True)
    r1 = skup["reel01"]
    assert r1["transcript_txt"] == "   #1   00:00.00-00:02.50  tekst   [Parakeet: „niša” → „ništa”, „napravila eto” → „napravila”]\n"
    assert [w["drugi"] for w in r1["rijeci"]] == [False, False, True, True, True]
    # reel00: pomak 0, trajanje 3 → u reelu je samo „Poštovani predsjedniče” iz Parakeeta; ostatak nije čuo
    assert all("drugi" in w for w in skup["reel00"]["rijeci"])
    k = mtg.kalibracija(skup, pragovi=(0.35,))
    assert "[Parakeet: …] (proizvod)" in {r["prag"] for r in k["pragovi"]}
    # bez --slusatelj kao prije
    assert "Parakeet" not in mtg.pripremi(rad, dugo)["reel01"]["transcript_txt"]


def _skup_razreda():
    """Jedan reel: referenca, whisperov titl, Parakeet (druga_citanja + drugi_rijeci), oznake drugog slušatelja."""
    ref = "mi smo danas donijeli dobar zakon o radu i to je to"
    whisper = "mi smo danas donjeli dobar zakon o radu i to je to"   # donjeli: krivo, Parakeet točno
    tekst = "Mi smo danas donjeli dobar zakon o radu i to je to."
    rijeci = [{"w": w, "p": 0.9, "seg": 1 if k < 7 else 2, "i": k, "drugi": w == "donjeli"}
              for k, w in enumerate(whisper.split())]
    park = "mi smo danas donijeli dobar zakon o radu i to je to"
    return {"reel00": {
        "minuta": 1.0, "referenca": ref, "recenice": [ref],
        "odsjecci": [{"id": 1, "od": 0, "do": 3, "tekst": " ".join(tekst.split()[:7])},
                     {"id": 2, "od": 3, "do": 6, "tekst": " ".join(tekst.split()[7:])}],
        "rijeci": rijeci, "druga_citanja": [{"recenica": 0, "tekst": park, "udio": 1.0}],
        "drugi_rijeci": [{"w": w, "s": k * 0.4, "e": k * 0.4 + 0.3} for k, w in enumerate(park.split())]}}


def test_razvrstaj_razredi():
    skup = _skup_razreda()
    rz = mtg.razvrstaj(skup, {
        "nije": {},                                                             # Claude ništa
        "uzeo": {"reel00": {"1": "Mi smo danas donijeli dobar zakon o"}},       # uzeo Parakeetovo
        "pokvario": {"reel00": {"1": "Mi smo danas donjeli dobar zakon u",      # „o” → „u”: pokvareno
                                "2": "radu sa to je to."}},                      # „i” → „sa”: pokvareno
    })
    st = rz["stanja"]
    assert st["prije"]["razredi"]["Parakeet točno, označeno"] == 1 and st["prije"]["ukupno"] == 1
    assert st["nije"]["razredi"]["Parakeet točno, označeno"] == 1
    assert st["uzeo"]["ukupno"] == 0
    assert st["pokvario"]["razredi"]["pokvareno"] == 2
    assert st["pokvario"]["razredi"]["Parakeet točno, označeno"] == 1
    md = mtg.tablica_razreda(rz)
    assert "Parakeet točno, označeno" in md and "| **ukupno** |" in md


def test_razvrstaj_oba_motora_isto_inacica_i_bez_oznake():
    skup = _skup_razreda()
    r = skup["reel00"]
    r["referenca"] = r["recenice"][0] = "mi smo danas donijeli dobar zakon o radu sa to je to"
    # „i” ↔ „sa”: zapisnik drukčije od oba motora; Parakeet čuje „i” kao whisper
    rz = mtg.razvrstaj(skup, {"A": {"reel00": {"1": "Mi smo danas donijeli dobar zakon o"}}})
    assert rz["stanja"]["A"]["razredi"]["oba motora isto"] == 1
    # inačica: zapisnik „sa”, titl „s”
    r["odsjecci"][1]["tekst"] = "radu s to je to."
    rz = mtg.razvrstaj(skup, {"A": {"reel00": {"1": "Mi smo danas donijeli dobar zakon o"}}})
    assert rz["stanja"]["A"]["razredi"]["inačica"] == 1
    assert mtg.je_inacica(["šta", "sa"], ["što", "s"]) and not mtg.je_inacica(["bi"], ["bih"])
    # Parakeet točno, ali bez oznake
    skup = _skup_razreda()
    for w in skup["reel00"]["rijeci"]:
        w["drugi"] = False
    assert mtg.razvrstaj(skup, {})["stanja"]["prije"]["razredi"]["Parakeet točno, bez oznake"] == 1


def test_vrsta_neslaganja_i_uzmi_parakeetovo():
    assert mtg.vrsta_neslaganja("donjeli", "donijeli") == "zamjena"
    assert mtg.vrsta_neslaganja("dobri", "dobra") == "nastavak"
    assert mtg.vrsta_neslaganja("da", "da je") == "whisper ispustio"
    assert mtg.vrsta_neslaganja("da je", "da") == "whisper višak"
    assert mtg.vrsta_neslaganja("Republike Hrvatske", "u erha") == "kratica"
    assert mtg.vrsta_neslaganja("SDP", "esdepa") == "kratica"
    skup = _skup_razreda()
    pk = mtg.parakeet(skup)
    z = pk["vrste"]["zamjena"]
    assert z["oznaka"] == 1 and z["bolje"] == 1 and z["popravljeno"] == 1
    # nakon Claudea koji je dirao taj odsječak: oznaka se ne broji
    pk2 = mtg.parakeet(skup, {"reel00": {"1": "Mi smo danas donijeli dobar zakon o"}})
    assert pk2["nakon"] and sum(v["oznaka"] for v in pk2["vrste"].values()) == 0
    # nakon Claudea koji je dirao drugi odsječak: oznaka ostaje i Parakeet popravi
    pk3 = mtg.parakeet(skup, {"reel00": {"2": "radu i to je to."}})
    assert pk3["vrste"]["zamjena"]["popravljeno"] == 1
    assert "nakon Claudea (B)" in mtg.tablica_parakeeta(pk3, naziv="B")


def test_razvrstaj_cli(tmp_path, capsys):
    skup = tmp_path / "skup.json"
    skup.write_text(json.dumps(_skup_razreda(), ensure_ascii=False), encoding="utf-8")
    isp = tmp_path / "a.json"
    isp.write_text(json.dumps({"reel00": {"1": "Mi smo danas donijeli dobar zakon o"}}), encoding="utf-8")
    mtg.main(["razvrstaj", str(skup), "--ispravci", f"A={isp}", "--json", str(tmp_path / "r.json"),
              "--md", str(tmp_path / "r.md")])
    out = capsys.readouterr().out
    assert "Što ostaje u titlu" in out and "Uzmi Parakeetovo" in out
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert r["stanja"]["A"]["ukupno"] == 0 and set(r["parakeet"]) == {"prije", "A"}


def test_pripremi_nosi_parakeetove_rijeci_reela(tmp_path):
    rad = _rad_s_recenicama(tmp_path)
    for k in range(2):
        (rad / f"reel{k:02d}" / "projekt" / "transcript.txt").write_text("   #1   00:00.00-00:02.50  t\n",
                                                                         encoding="utf-8")
    dugo = _dugo(tmp_path)
    skup = mtg.pripremi(rad, dugo, slusatelj=True)
    assert all("drugi_rijeci" in r for r in skup.values())
    assert "drugi_rijeci" not in mtg.pripremi(rad, dugo)["reel00"]


def test_treci_slusatelj_oznaka_canary(tmp_path):
    """M17.3d2: --treci = uz Parakeetovu i oznaka `[Canary: …]` (tekst bez vremena riječi, poravnanje po tokenima),
    `rijeci[].treci` za kalibraciju; --bez-oznake-drugog = samo Canary u tekstu, Parakeet ostaje u podacima."""
    rad = _rad_s_recenicama(tmp_path)
    pj = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    pj["projekti"][1].update(pomak=11.0, trajanje=9.0)
    (rad / "projekti.json").write_text(json.dumps(pj), encoding="utf-8")
    for k in range(2):
        (rad / f"reel{k:02d}" / "projekt" / "transcript.txt").write_text("   #1   00:00.00-00:02.50  tekst\n",
                                                                         encoding="utf-8")
    dugo = _dugo(tmp_path)
    treci = {"model": "canary", "reelovi": {"reel01": {"tekst": "Vlada nije ništa napravila, eto."}}}
    skup = mtg.pripremi(rad, dugo, slusatelj=True, treci=treci)
    r1 = skup["reel01"]
    assert r1["transcript_txt"] == ("   #1   00:00.00-00:02.50  tekst   [Parakeet: „niša” → „ništa”, „napravila eto” → "
                                    "„napravila”]   [Canary: „niša” → „ništa”]\n")
    assert [w["treci"] for w in r1["rijeci"]] == [False, False, True, False, False]
    assert r1["treci_tekst"].startswith("Vlada") and r1["treci_ime"] == "Canary"
    # reel bez Canaryjeva teksta: bez oznake i bez polja
    assert "Canary" not in skup["reel00"]["transcript_txt"] and "treci_tekst" not in skup["reel00"]
    k = mtg.kalibracija(skup, pragovi=(0.35,))
    red = {r["prag"]: r for r in k["pragovi"]}
    assert red["[Canary: …] (proizvod)"]["oznaceno"] == 1 and red["[Canary: …] (proizvod)"]["preciznost"] == 1.0
    assert red["[Parakeet: …] ili [Canary: …]"]["oznaceno"] == 3
    samo = mtg.pripremi(rad, dugo, slusatelj=True, treci=treci, oznaka_drugog=False)["reel01"]
    assert "Parakeet" not in samo["transcript_txt"] and "[Canary: „niša” → „ništa”]" in samo["transcript_txt"]
    assert samo["drugi_rijeci"] and [w["drugi"] for w in samo["rijeci"]] == [False, False, True, True, True]


def test_treci_cli(tmp_path, capsys):
    rad = _rad_s_recenicama(tmp_path)
    (rad / "reel01" / "projekt" / "transcript.txt").write_text("   #1   00:00.00-00:02.50  tekst\n", encoding="utf-8")
    t = tmp_path / "canary.json"
    t.write_text(json.dumps({"model": "canary", "reelovi": {"reel01": {"tekst": "Vlada nije ništa napravila"}}}),
                 encoding="utf-8")
    izl = tmp_path / "skup.json"
    mtg.main(["pripremi", str(rad), "--drugi", str(_dugo(tmp_path)), "--slusatelj", "--treci", str(t),
              "--bez-oznake-drugog", "--izlaz", str(izl)])
    skup = json.loads(izl.read_text(encoding="utf-8"))
    assert "[Canary:" in skup["reel01"]["transcript_txt"] and "[Parakeet:" not in skup["reel01"]["transcript_txt"]
