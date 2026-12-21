"""M26.1: prepozna li Claude iz popisa skillova da je zahtjev za Shofe — sa starim i novim opisom (SKILL.md `description`).

Claude Code u svaki razgovor stavi popis skillova: ime + opis, odrezan na 1536 znakova; Skills API i claude.ai primaju
najviše 1024. Shofe se učita samo ako Claude iz tog retka zaključi da je zahtjev za njega.

  zadatak <mapa>   napiše zadatak_stari.md i zadatak_novi.md: popis skillova kakav Claude vidi + zahtjevi, bez rješenja
  ocijeni <json…>  odgovori agenata {"1": "ime skilla" | "nijedan", …} → pogođeno / promašeno

Ograničenje: agent zna da bira skill i odgovara na sve zahtjeve odjednom; u pravom razgovoru svaki dolazi sam.
"""
import json
import sys
from pathlib import Path

R = Path(__file__).resolve().parent
F = R / "fixtures" / "okidaci_m26"
SKILL = R.parent / "shofe-montaza" / "SKILL.md"
REZ_POPISA = 1536       # Claude Code: opis u popisu skillova (code.claude.com/docs/en/skills)
NAJVISE_OPIS = 1024     # Agent Skills: najdulji opis (platform.claude.com, best practices)


def yaml_opis(redak):
    """Opis kako ga pročita YAML: u navodnicima cijel; bez navodnika razmak + # počinje komentar i ostatak nestane."""
    v = redak.strip()
    if v[:1] == "'":
        return v[1:-1].replace("''", "'")
    return v.split(" #", 1)[0].rstrip()


def opis(skill=SKILL):
    for red in Path(skill).read_text(encoding="utf-8").split("---\n", 2)[1].splitlines():
        if red.startswith("description: "):
            return yaml_opis(red[len("description: "):])
    raise SystemExit("SKILL.md: nema opisa")


def u_popisu(tekst):
    """Što od opisa Claude Code pokaže Claudeu."""
    return tekst if len(tekst) <= REZ_POPISA else tekst[:REZ_POPISA - 1] + "…"


def opisi():
    stari = yaml_opis((F / "opis_0_99_84.txt").read_text(encoding="utf-8"))
    return {"stari": u_popisu(stari), "novi": u_popisu(opis())}


def zadatak(opis_shofea, zahtjevi=None, ostali=None):
    p = json.loads((F / "zahtjevi.json").read_text(encoding="utf-8"))
    popis = sorted([*p["skillovi"], {"ime": "shofe-montaza", "opis": opis_shofea}], key=lambda s: s["ime"])
    return "\n".join([
        "Ti si Claude na početku novog razgovora. Korisnikova radna mapa ima samo `VID_20261219_101500.mp4`.",
        "Dostupni skillovi (ovo je sve što o njima znaš; ne otvaraj datoteke i ne oslanjaj se na drugo znanje o njima):", "",
        *[f"- {s['ime']}: {s['opis']}" for s in popis], "",
        "Svaki zahtjev ispod je zaseban, prva poruka u novom razgovoru. Za svaki odluči koji bi JEDAN skill učitao prije",
        "odgovora, ili `nijedan` ako nijedan opis ne pokriva zahtjev. Ne pogađaj da pokriva ako to iz opisa ne slijedi.", "",
        *[f"{i}. {z['tekst']}" for i, z in enumerate(p["zahtjevi"], 1)], "",
        'Vrati samo JSON: {"1": "ime ili nijedan", "2": …}.']) + "\n"


def ocijeni(odgovori):
    """{pogodeno, propusteno (Shofe je trebao, a nije uzet), krivo (Shofe uzet bez potrebe), n}"""
    z = json.loads((F / "zahtjevi.json").read_text(encoding="utf-8"))["zahtjevi"]
    r = {"n": len(z), "za_shofe": sum(1 for x in z if x["shofe"]), "propusteno": [], "krivo": []}
    for i, x in enumerate(z, 1):
        uzet = odgovori[str(i)] == "shofe-montaza"
        if x["shofe"] and not uzet:
            r["propusteno"].append(x["tekst"])
        elif uzet and not x["shofe"]:
            r["krivo"].append(x["tekst"])
    return r


def main(a):
    sys.stdout.reconfigure(encoding="utf-8")
    if a[:1] == ["zadatak"]:
        for ime, o in opisi().items():
            Path(a[1], f"zadatak_{ime}.md").write_text(zadatak(o), encoding="utf-8")
    elif a[:1] == ["ocijeni"]:
        for f in a[1:]:
            r = ocijeni(json.loads(Path(f).read_text(encoding="utf-8")))
            print(f"{Path(f).stem}: uzeo Shofe {r['za_shofe'] - len(r['propusteno'])} / {r['za_shofe']}, "
                  f"krivo {len(r['krivo'])} / {r['n'] - r['za_shofe']}")
            for t in r["propusteno"]:
                print("   propušteno:", t)
            for t in r["krivo"]:
                print("   krivo:", t)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
