"""M11.1i: drugo čitanje titla — `titlovi.py --recenice` (gotove rečenice, #N = odsječak) i mjerenje
(`mjerenje_ispravka.py drugo`, spremljeni ispravci četiri nova agenta)."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))

import mjerenje_ispravka as mi  # noqa: E402
import titlovi  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ispravak"
NAZIVI = ("opus", "opus2", "sonnet", "sonnet2")


def _seg(i, t, od=None, zadrzi=True):
    return {"id": i, "od": float(i if od is None else od), "do": float(i) + 1, "tekst": t, "zadrzi": zadrzi}


# --- titlovi.recenice ---------------------------------------------------------------------------------------

def test_recenice_preko_granice_odsjecaka():
    segs = [_seg(1, "Prva rečenica."), _seg(2, "Druga ide preko"), _seg(3, "dva odsječka."), _seg(4, "Kraj bez točke")]
    assert titlovi.recenice(segs) == ["#1 Prva rečenica.", "#2 Druga ide preko #3 dva odsječka.", "#4 Kraj bez točke"]


def test_recenice_redni_broj_i_kratica_ne_zavrsavaju_redak():
    segs = [_seg(11, "Piramidu su izgradili u 3."), _seg(12, "stoljeću prije Krista."),
            _seg(13, "Bili su to Francuzi koji su 1940."), _seg(14, "sklopili mir, itd."), _seg(15, "Je li?"),
            _seg(16, "Da!")]
    assert titlovi.recenice(segs) == [
        "#11 Piramidu su izgradili u 3. #12 stoljeću prije Krista.",
        "#13 Bili su to Francuzi koji su 1940. #14 sklopili mir, itd. #15 Je li?",
        "#16 Da!",
    ]


def test_recenice_vise_recenica_u_odsjecku_i_prazni():
    segs = [_seg(1, "Gotovo sve su plaže pješčane. Na njima je sigurno"), _seg(2, "  "), _seg(3, "kupati se.")]
    assert titlovi.recenice(segs) == ["#1 Gotovo sve su plaže pješčane. Na njima je sigurno #3 kupati se."]
    assert titlovi.recenice([]) == []


def test_kept_segments_redom_bez_izbacenih():
    edit = {"odsjecci": [_seg(3, "c", od=5), _seg(1, "a", od=0), _seg(2, "x", od=2, zadrzi=False)]}
    assert [s["id"] for s in titlovi.kept_segments(edit)] == [1, 3]


def test_cli_recenice(tmp_path):
    proj = tmp_path / "shofe_projekt"
    proj.mkdir()
    edit = {"odsjecci": [_seg(1, "Imaju ljuske na"), _seg(2, "nogama."), _seg(3, "Ponovljeno", zadrzi=False),
                         _seg(4, "Šećer.")]}
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "titlovi.py"), str(proj), "--recenice"],
                       capture_output=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["#1 Imaju ljuske na #2 nogama.", "#4 Šećer."]
    assert not list(proj.glob("*.srt"))  # samo ispis


def test_cli_recenice_bez_edit_json(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPTS / "titlovi.py"), str(tmp_path), "--recenice"],
                       capture_output=True, encoding="utf-8")
    assert r.returncode != 0


# --- SKILL.md -----------------------------------------------------------------------------------------------

def test_korak7_ima_drugo_citanje_bez_primjera_iz_skupa():
    k = mi.korak7()
    redak = next(l for l in k.splitlines() if mi.DRUGO_CITANJE in l)
    assert "titlovi.py\" shofe_projekt --recenice" in redak
    assert k.splitlines()[-1] == redak.rstrip()  # zadnja podtočka: nakon svih ispravaka
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    tekst = " ".join(r["referenca"] + " " + r["transcript_txt"] for r in skup.values()).lower()
    for primjer in re.findall(r"`([^`]+)`", redak):
        if "titlovi.py" in primjer or primjer == "tekst":
            continue
        for rijec in re.findall(r"\w{5,}", primjer.lower()):
            assert rijec not in tekst, rijec


# --- mjerenje -----------------------------------------------------------------------------------------------

def test_zadatak_drugog_citanja_bez_reference():
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    prvi = json.loads((FIX / "ispravci_m11h_opus.json").read_text(encoding="utf-8"))
    z = mi.drugo_citanje(skup, prvi)
    assert mi.DRUGO_CITANJE in z and "## reel_reel3" in z
    # prvi prolaz je primijenjen, izbačeni pokušaji i transcript.txt nisu u zadatku
    assert "#8 Giancarlo Fisichella izgubio je kontrolu nad vozilom" in z
    assert "Pizicela" not in z and "<- ponovljeno" not in z and "00:0" not in z
    assert "uključujući psihologiji" not in z  # referenca (FLEURS tekst) se ne vidi, samo titl


def test_spoji_ispravke():
    assert mi.spoji_ispravke({"a": {1: "x", "2": "y"}}, {"a": {"2": "z"}, "b": {"5": "w"}}) == \
        {"a": {"1": "x", "2": "z"}, "b": {"5": "w"}}


def test_cli_drugo_i_ocijeni_s_plusom(tmp_path, capsys):
    skup = FIX / "skup_pokusaji143.json"
    mi.main(["drugo", str(skup), "--ispravci", str(FIX / "ispravci_m11h_opus.json"), "--izlaz", str(tmp_path / "z.md")])
    assert mi.DRUGO_CITANJE in (tmp_path / "z.md").read_text(encoding="utf-8")
    mi.main(["ocijeni", str(skup), "--ispravci",
             f"o={FIX / 'ispravci_m11h_opus.json'}+{FIX / 'drugo_m11i_opus.json'}", "--json", str(tmp_path / "r.json")])
    rez = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert sum(o["o"]["pogresaka"] for o in rez.values()) == 44
    assert "pogrešaka o" in capsys.readouterr().out


def test_m11i_drugo_citanje_bolje_u_sva_cetiri_pokretanja():
    """M11.1i: drugo čitanje (novi agent vidi samo gotove rečenice) na prvom prolazu M11.1h smanji pogreške u
    svakom od četiri pokretanja; kod Opusa za ≥ 2 riječi (uvjet iz ROADMAP-a); pokvareno najviše +1 (dvojbeno
    „nazivamo kora" → „korom")."""
    skup = json.loads((FIX / "skup_pokusaji143.json").read_text(encoding="utf-8"))
    isp = {}
    for n in NAZIVI:
        prvi = json.loads((FIX / f"ispravci_m11h_{n}.json").read_text(encoding="utf-8"))
        drugo = json.loads((FIX / f"drugo_m11i_{n}.json").read_text(encoding="utf-8"))
        isp[n], isp[n + "+2"] = prvi, mi.spoji_ispravke(prvi, drugo)
    rez = mi.ocijeni(skup, isp)

    def zb(n, polje):
        return sum(o[n][polje] for o in rez.values())

    def pokv(n):
        return sum(p["pogresaka"] for o in rez.values() for p in o[n]["promjene"] if p["pogresaka"] > 0)

    for n in NAZIVI:
        assert zb(n + "+2", "pogresaka") < zb(n, "pogresaka")
        assert zb(n + "+2", "jednakovrijedno") < zb(n, "jednakovrijedno")
        assert pokv(n + "+2") <= pokv(n) + 1
    for n in ("opus", "opus2"):
        assert zb(n, "jednakovrijedno") - zb(n + "+2", "jednakovrijedno") >= 2
    assert [zb(n + "+2", "pogresaka") for n in NAZIVI] == [44, 42, 71, 74]
    assert [zb(n + "+2", "jednakovrijedno") for n in NAZIVI] == [19, 16, 48, 52]
