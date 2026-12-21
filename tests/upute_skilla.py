"""Upute po kojima Claude radi: SKILL.md + poglavlja u shofe-montaza/upute/ (M26.2a). Jedno mjesto za testove i
mjerne alate, da ne ovise o tome u kojoj je datoteci neko poglavlje.

Mjerenje: nađe li Claude iz početka SKILL.md (sve ispred „First edit”, dakle i ono što ostane nakon sažimanja
razgovora) pravu datoteku za zahtjev?
  zadatak <dat.md>   početak SKILL.md + 48 zahtjeva (okidaci_m26), bez rješenja
  ocijeni <json…>    odgovori agenata {"1": ["efekti"], …} → pogođeno / krivo / suvišno pročitano
Ograničenje: svi zahtjevi odjednom i bez projekta; pravi rad s tim datotekama mjeri M26.3.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "shofe-montaza" / "SKILL.md"
F = ROOT / "tests" / "fixtures" / "upute_m26_2"


def poglavlja(skill=SKILL):
    """[SKILL.md, upute/a.md, …] — datoteke koje postoje uz zadani SKILL.md."""
    skill = Path(skill)
    return [skill, *sorted((skill.parent / "upute").glob("*.md"))]


def sve(skill=SKILL):
    """Cijeli tekst uputa: SKILL.md, pa poglavlja po abecedi."""
    return "\n".join(p.read_text(encoding="utf-8") for p in poglavlja(skill))


def pocetak(skill=SKILL):
    """Tijelo SKILL.md do „First edit”: ono što Claude vidi i nakon sažimanja razgovora."""
    return Path(skill).read_text(encoding="utf-8").split("---\n", 2)[2].split("\n## First edit", 1)[0].strip()


def tablica(skill=SKILL):
    """{"izmjene": "a change to an edit …"} iz tablice u SKILL.md."""
    return {m[2]: m[1] for m in re.finditer(r"^\| (.+?) \| `upute/(\w+)\.md`.*\|$", pocetak(skill), re.M)}


def zahtjevi():
    return json.loads((F / "usmjeravanje.json").read_text(encoding="utf-8"))["zahtjevi"]


def zadatak():
    return "\n".join([
        "Ti si Claude sa skillom Shofe. Ispod je početak njegovih uputa (SKILL.md); ostatak SKILL.md i datoteke u",
        "`upute/` ovdje ne otvaraj i ne koristi nikakvo drugo znanje o Shofeu.", "", "<SKILL.md>", pocetak(),
        "</SKILL.md>", "",
        "Svaki zahtjev ispod je zaseban; projekt (`shofe_projekt`) već postoji gdje to ima smisla. Za svaki napiši koje",
        "bi datoteke iz `upute/` pročitao prije prve naredbe: samo ime bez nastavka (npr. `davinci`), ili `SKILL` kad je",
        "odgovor u samom SKILL.md. Navedi samo ono što zaista treba, najvažnije prvo.", "",
        *[f"{z['broj']}. {z['tekst']}" for z in zahtjevi()], "",
        'Vrati samo JSON: {"1": ["ime", …], …}.']) + "\n"


def ocijeni(odgovori):
    r = {"n": 0, "prva": 0, "pogodeno": 0, "krivo": [], "datoteka": 0}
    for z in zahtjevi():
        uzeto = odgovori[str(z["broj"])]
        dobre = {z["treba"], *z.get("ili", [])}
        r["n"] += 1
        r["datoteka"] += len(uzeto)
        r["prva"] += bool(uzeto) and uzeto[0] in dobre
        if dobre & set(uzeto):
            r["pogodeno"] += 1
        else:
            r["krivo"].append(f"{z['tekst']} → {', '.join(uzeto)} (treba {z['treba']})")
    return r


def main(a):
    sys.stdout.reconfigure(encoding="utf-8")
    if a[:1] == ["zadatak"]:
        Path(a[1]).write_text(zadatak(), encoding="utf-8")
    elif a[:1] == ["ocijeni"]:
        for f in a[1:]:
            r = ocijeni(json.loads(Path(f).read_text(encoding="utf-8")))
            print(f"{Path(f).stem}: prava datoteka {r['pogodeno']} / {r['n']} (prva {r['prva']}), "
                  f"pročitano {r['datoteka']}")
            for k in r["krivo"]:
                print("   krivo:", k)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
