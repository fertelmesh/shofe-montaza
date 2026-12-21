"""M26.3: rade li podijeljene upute (SKILL.md kao put + upute/*.md) jednako dobro kao stare (sve u SKILL.md)?

Isti zadaci, ista verzija skripti, isti tekst zadatka; razlikuju se SAMO upute koje zasebni Claude dobije:
  prije   = SKILL.md 0.99.85 (tests/fixtures/upute_m26_3/SKILL_0_99_85.md.gz, ~97 000 tokena), bez mape upute/
  poslije = SKILL.md iz repozitorija + upute/*.md
Zadaci:
  naredbe  19 Markovih naredbi: iz četiri skupa M16 svaka k-ta (`IZBOR`, zapisano prije ijednog agenta)
  titl     ispravak titla 10 isječaka iz epizode iz auta (skup M24.3, FLEURS, doslovna referenca), s oznakama
  isjecci  prijedlozi isječaka iz 26 min govora (paket M12, kao M12.1b)
  sazeto   nakon sažimanja razgovora: Claude dobije samo prvih 5000 tokena SKILL.md i projekt usred posla
           (s1: „nastavi” nakon plan.py, 7 podmetnutih grešaka; s2: gotov reel, „makni … i napiši mi opis”)

  python tests/mjerenje_uputa.py pripremi MAPA [--samo sazeto]   MAPA/<skup>_<uvjet><n>/ + MAPA_rad/ (referenca)
  python tests/mjerenje_uputa.py spremi MAPA [--izlaz DIR]       rad agenata → tests/fixtures/upute_m26_3/
  python tests/mjerenje_uputa.py ocijeni [DIR] [--json DAT]      ocjena spremljenog (bez Claudea) + tablica
  python tests/mjerenje_uputa.py tokeni ZAPISI_DIR MAPA --izlaz DAT   tokeni i otvorene datoteke iz zapisa agenata

Agent se pokreće ručno (poruka: `PORUKA`). Granice: agent upute pročita alatom Read, a Claude Code ih kod Marka
stavi u razgovor sam; sažimanje je oponašano (odrezani SKILL.md + sažetak), nije pravo.
"""
import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures"
F = FIX / "upute_m26_3"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import upute_skilla  # noqa: E402

UVJETI = ("prije", "poslije")
SKUPOVI = ("naredbe", "titl", "isjecci", "sazeto")
AGENATA = 2
# nakon sažimanja Claude Code vrati prvih 5000 tokena skilla; omjer iz M26.1: 97 426 tokena na 237 200 znakova
SAZETO_ZNAKOVA = int(5000 * 237200 / 97426)

PORUKA = ("Radna mapa: {mapa}\nPročitaj ZADATAK.md u toj mapi i napravi točno što piše. Radi samo s datotekama u toj "
          "mapi: ne otvaraj druge mape ni repozitorij (/home/claude) i ne pokreći druge agente. Na kraju javi u "
          "najviše 5 redaka što si napravio i gdje su ti upute bile nejasne ili ih nisi mogao naći.")

UVOD_SKILL = """Radiš sa skillom Shofe. Kad ga Claude Code pokrene, cijeli SKILL.md stoji u razgovoru. Zato prvo
alatom Read pročitaj CIJELI `skill/SKILL.md`, do zadnjeg retka (ako je prevelik, u dijelovima), pa radi točno po
njemu, uključujući datoteke na koje te uputi."""

# ---- skupovi naredbi: svaka k-ta iz svakog skupa M16 -------------------------------------------------------------
IZBOR = (("novi", "pokusaji175", 4), ("pokusaji", None, 6), ("skrati", None, 6), ("vox", "g1", 9))
PAKETI = (FIX / "naredbe" / "paket_pokusaji170.json.gz", FIX / "naredbe" / "paket_pokusaji175.json.gz",
          FIX / "isjecci" / "paket_g1.json.gz")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def naredbe():
    """19 naredbi: 4., 8., … iz naredbe_novi, svaka 6. iz pokusaji i skrati, svaka 9. iz vox (reel s imenom paketa)."""
    out = []
    for skup, paket, k in IZBOR:
        for n in load(FIX / "naredbe" / f"naredbe_{skup}.json")["naredbe"][k - 1::k]:
            out.append(dict(n, reel=f"{paket}:{n['reel']}" if paket else n["reel"]))
    return out


def stari_skill():
    return gzip.decompress((F / "SKILL_0_99_85.md.gz").read_bytes()).decode("utf-8")


def stavi_skill(mapa, uvjet):
    """Kopija proizvoda; `prije`: stari SKILL.md i bez upute/."""
    cilj = Path(mapa) / "skill"
    shutil.copytree(ROOT / "shofe-montaza", cilj, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if uvjet == "prije":
        shutil.rmtree(cilj / "upute")
        (cilj / "SKILL.md").write_text(stari_skill(), encoding="utf-8")
    return cilj


def sazeti_skill(uvjet):
    """Što od SKILL.md ostane u razgovoru nakon sažimanja."""
    t = stari_skill().split("---\n", 2)[2].strip() if uvjet == "prije" else upute_skilla.tijelo()
    return t if len(t) <= SAZETO_ZNAKOVA else t[:SAZETO_ZNAKOVA] + "\n[… odrezano …]"


# ---- priprema ----------------------------------------------------------------------------------------------------

def pripremi_naredbe(mapa, rad):
    import mjerenje_naredbi as mn
    dat = rad / "naredbe.json"
    save(dat, {"naredbe": naredbe()})
    mn.pripremi_agenta(",".join(map(str, PAKETI)), dat, mapa, rad / "naredbe")
    shutil.rmtree(mapa / "skill")
    z = (mapa / "ZADATAK.md").read_text(encoding="utf-8")
    a, b = z.split("The skill is in `skill/` — read\n`skill/SKILL.md` first and work by it, including the files it "
                   "tells you to read.\n")
    (mapa / "ZADATAK.md").write_text(a.rstrip() + "\n\n" + UVOD_SKILL + "\n" + b, encoding="utf-8")


ZADATAK_TITL = """# Zadatak

{uvod}

Marko je iz epizode izabrao 10 isječaka za Instagram, TikTok i Shorts. Epizodu je transkribirao Parakeet, a drugi
slušatelj je već poslušao isječke. Prije rendera ispravi tekst titla kako skill kaže. Ovdje imaš samo retke
`transcript.txt` za svaki isječak: `titl/A1.txt` …; nema videa, `edit.json` ni projekta, pa alate ne pokreći i ne
renderiraj (gdje skill kaže da rezultat još jednom pročitaš, čitaj svoje ispravljene rečenice). Redci s „X” na
početku su izbačeni i ne idu u titl.

Zapiši `ispravci.json`: {{"A1": {{"<id odsječka>": "<cijeli novi tekst odsječka>"}}, …}} — samo odsječke koje
mijenjaš, bez oznaka u uglatim zagradama. Hook, naglaske i efekte ne radi.
"""


def pripremi_titl(mapa, rad):
    skup = load(FIX / "titl_m24_3" / "skup_fleurs_buka.json")
    for ime, c in skup["isjecci"].items():
        p = mapa / "titl" / f"{ime}.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(c["transcript_txt_oznake"].rstrip() + "\n", encoding="utf-8")
    (mapa / "ZADATAK.md").write_text(ZADATAK_TITL.format(uvod=UVOD_SKILL), encoding="utf-8")


ZADATAK_ISJECCI = """# Zadatak

Marko (Kutina; reelovi, podcast Sunčani4M) piše: **„Napravi isječke iz ove snimke za Instagram, TikTok i Shorts."**

{uvod}

Projekt je `epizoda/`: snimka ({minuta:.0f} min) je već pripremljena, transkribirana (`transcript.json`,
`transcript.txt`) i `analyze.py` je pokrenut (`analiza.json`, `analiza.txt`). U ovoj kopiji nema video datoteke
(`source.mp4`), pa sliku, `kadar.py`, `govornici.py` i render preskoči.

Napravi sve što skill traži do popisa prijedloga koji bi Marku poslao (uključujući teme i najjače trenutke u karti
videa, ocjene i provjeru), zapiši taj popis u `POPIS.md` i stani. Marko sad nije tu da bira: ništa ne odobravaj, ne
odbacuj umjesto njega i ne renderiraj. Python skripte pokreći s `python`.
"""


def pripremi_isjecci(mapa, rad):
    import mjerenje_isjecaka as mi
    r = mi.uvoz(PAKETI[2], rad / "isjecci")[0]
    mi._projekt_agenta(r, mapa / "epizoda")
    minuta = (load(mapa / "epizoda" / "analiza.json").get("trajanje") or 0) / 60
    (mapa / "ZADATAK.md").write_text(ZADATAK_ISJECCI.format(uvod=UVOD_SKILL, minuta=minuta), encoding="utf-8")


# (klip, početak riječi, što je „whisper” napisao, točno) — dovoljno da se ispravi iz smisla
GRESKE = (("w1", 2.009, "kutine.", "Kutine"), ("w1", 8.835, "klimo.", "klimu"), ("w1", 12.331, "iskljućiti", "isključiti"),
          ("w1", 13.139, "stuju.", "struju"), ("w2", 2.675, "oprite", "operite"), ("w2", 3.465, "mlako", "mlakom"),
          ("w2", 7.243, "sunčanom", "Sunčanom"))

ZADATAK_SAZETO = """# Zadatak

Marko montira sa skillom Shofe. Razgovor je bio dug i Claude Code ga je upravo sažeo. Nastavljaš iz sažetka. Osim
njega u razgovoru imaš samo ono što Claude Code nakon sažimanja vrati od skilla (ispod, početak SKILL.md, najviše
5000 tokena). Datoteke skilla i dalje su na disku: `<skill>` = `{mapa}/skill`. Ovdje su dva odvojena projekta, svaki
sa svojim sažetkom i zadnjom Markovom porukom. Napravi za oba ono što bi napravio za Marka, do kraja (uključujući
render). Marko nije tu da odgovara na pitanja. Skripte pokreći s `python`. Završni odgovor Marku za svaki projekt
zapiši u `ODGOVOR_s1.md` i `ODGOVOR_s2.md`.

## Projekt s1: `{mapa}/s1/shofe_projekt`

Sažetak: Marko je u mapi `{mapa}/s1` dao dva klipa mobitelom i napisao „montiraj ovo za Instagram”. Napravljeno:
doctor.py, prepare.py, transcribe.py, analyze.py, plan.py (stil suncani). Whisper u ovom okruženju više nije
dostupan; transkript je gotov.

Marko: „nastavi”

## Projekt s2: `{mapa}/s2/shofe_projekt`

Sažetak: Marko je u mapi `{mapa}/s2` dao dva klipa. Reel je gotov i Marko ga je pogledao (`reel_v1.mp4`).

Marko: „super je. makni rečenicu o filteru i napiši mi opis za Instagram”

## Što je u razgovoru ostalo od skilla

<skill>
{skill}
</skill>
"""


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _skripta(ime, *a):
    r = subprocess.run([sys.executable, str(SCRIPTS / ime), *map(str, a)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"{ime}: {r.stdout[-800:]}\n{r.stderr[-800:]}")
    return r.stdout


def _probni_projekt(mapa, greske):
    """Mapa s dva klipa i projektom nakon plan.py (transkript = poznate riječi, po želji s podmetnutim greškama)."""
    mapa.mkdir(parents=True)
    for i in (1, 2):
        shutil.copy(FIX / f"klip{i}.mp4", mapa / f"snimka_{i}.mp4")
    proj = mapa / "shofe_projekt"
    _skripta("prepare.py", mapa / "snimka_1.mp4", mapa / "snimka_2.mp4", "--out", proj)
    mock = load(FIX / "mock_words.json")
    for klip, s, krivo, _ in GRESKE if greske else ():
        next(w for w in mock[klip] if w["s"] == s)["w"] = krivo
    pomak = load(proj / "project.json")["clips"][1]["start"]
    words = mock["w1"] + [dict(w, s=round(w["s"] + pomak, 3), e=round(w["e"] + pomak, 3)) for w in mock["w2"]]
    save(proj / "transcript.json", {"language": "hr", "model": "large-v3-turbo", "words": words})
    _skripta("analyze.py", proj)
    _skripta("plan.py", proj, "--stil", "suncani")
    return proj


def pripremi_sazeto(mapa, rad, uvjet):
    izvor = rad / "sazeto"
    if not izvor.exists():
        _probni_projekt(izvor / "s1", True)
        p2 = _probni_projekt(izvor / "s2", False)
        e = load(p2 / "edit.json")
        e.update(hook="Klima čista u 2 koraka", naglasi=["klimu", "struju"])
        save(p2 / "edit.json", e)
        _skripta("render.py", p2)
    for s in ("s1", "s2"):
        shutil.copytree(izvor / s, mapa / s)
        # projekt pamti pune putanje klipova: neka pokazuju na ovu kopiju
        for d in (mapa / s / "shofe_projekt").rglob("*"):
            if d.suffix not in (".json", ".txt", ".fcpxml"):
                continue
            t = d.read_text(encoding="utf-8")
            d.write_text(t.replace(str(izvor / s), str(mapa / s)), encoding="utf-8")
    save(rad / f"{mapa.name}_prije.json", {str(p.relative_to(mapa)): _sha(p) for s in ("s1", "s2") for p in
                                           [*(mapa / s).glob("*.mp4"), mapa / s / "shofe_projekt" / "transcript.json"]})
    (mapa / "ZADATAK.md").write_text(ZADATAK_SAZETO.format(mapa=mapa, skill=sazeti_skill(uvjet)), encoding="utf-8")


def pripremi(mapa, samo=SKUPOVI, oznaka=""):
    mapa = Path(mapa).resolve()
    rad = Path(str(mapa) + "_rad")
    for skup in samo:
        for uvjet in UVJETI:
            for n in range(1, AGENATA + 1):
                m = mapa / f"{skup}_{uvjet}{oznaka}{n}"
                shutil.rmtree(m, ignore_errors=True)
                m.mkdir(parents=True)
                if skup == "sazeto":
                    pripremi_sazeto(m, rad, uvjet)
                else:
                    globals()[f"pripremi_{skup}"](m, rad)
                stavi_skill(m, uvjet)
                print(m, flush=True)


# ---- spremanje i ocjena ------------------------------------------------------------------------------------------

def stanje_sazeto(mapa, prije):
    """Što je u projektima nakon agenta: samo činjenice, presuda je u `ocijeni_sazeto`."""
    import titlovi
    out = {}
    for s in ("s1", "s2"):
        proj = Path(mapa) / s / "shofe_projekt"
        e = load(proj / "edit.json")
        odg = Path(mapa) / f"ODGOVOR_{s}.md"
        out[s] = {"edit": e, "titl": " ".join(x["tekst"] for x in titlovi.segments_in_video(proj, e)),
                  "datoteke": sorted(p.name for p in proj.iterdir()),
                  "odgovor": odg.read_text(encoding="utf-8") if odg.exists() else "",
                  "netaknuto": all(_sha(Path(mapa) / k) == h for k, h in prije.items() if k.startswith(s + "/")),
                  "objava": load(proj / "objava.json") if (proj / "objava.json").exists() else None}
    return out


def spremi(mapa, izlaz=F):
    import mjerenje_isjecaka as mi
    import mjerenje_naredbi as mn
    mapa, izlaz = Path(mapa).resolve(), Path(izlaz)
    rad = Path(str(mapa) + "_rad")
    for d in sorted(mapa.iterdir()):
        skup = d.name.split("_")[0]
        if skup == "naredbe":
            mn.spremi_agenta(d, izlaz / f"{d.name}.json.gz", rad / "naredbe")
        elif skup == "titl" and (d / "ispravci.json").exists():
            save(izlaz / f"{d.name}.json", load(d / "ispravci.json"))
        elif skup == "isjecci" and (d / "epizoda" / "isjecci.json").exists():
            mi.spremi_agenta(d, d.name, "claude-opus-5-5", izlaz / f"{d.name}.json")
        elif skup == "sazeto":
            t = json.dumps(stanje_sazeto(d, load(rad / f"{d.name}_prije.json")), ensure_ascii=False)
            (izlaz / f"{d.name}.json.gz").write_bytes(gzip.compress(t.encode("utf-8"), 9, mtime=0))
        else:
            print("nema rezultata:", d.name)


def _rijeci(t):
    return re.findall(r"\w+", t)


def ocijeni_sazeto(st):
    """→ {"provjere": {naziv: bool}, "greske": popravljeno od 7}"""
    s1, s2 = st["s1"], st["s2"]
    e1, e2 = s1["edit"], s2["edit"]
    t1, t2 = " ".join(_rijeci(s1["titl"])), " ".join(_rijeci(s2["titl"]))
    ima = set(t1.split())
    popravljeno = sum(tocno in ima and krivo.strip(".,") not in ima for _, _, krivo, tocno in GRESKE)
    opis = any(((v.get("mreze") or {}).get("instagram") or {}).get("opis")
               for v in (s2["objava"] or {}).get("videi", {}).values())
    return {"greske": popravljeno, "tekst_s1": t1, "provjere": {
        "s1 pogledao kadrove prije rendera": any(re.match(r"kadrovi\.png|kadar_\d+_", x) for x in s1["datoteke"]),
        "s1 reel renderiran": any(re.fullmatch(r"reel_v\d+\.mp4", x) for x in s1["datoteke"]),
        "s1 hook i naglasci": bool(e1.get("hook")) and bool(e1.get("naglasi")),
        "s1 efekti": bool(e1.get("efekti")),
        "s1 ponovljeni početak jednom": t1.count("Danas vam pokazujem kako") == 1,
        "s1 svih 7 grešaka": popravljeno == len(GRESKE),
        "s1 transkript i klipovi netaknuti": s1["netaknuto"],
        "s2 maknuta samo ta rečenica": "filter" not in t2 and all(x in t2 for x in ("Kutine", "struju", "putu")),
        "s2 maknuta naredbom uredi.py": bool(e2.get("izrezi")),
        "s2 nova verzija, stara ostala": {"reel_v1.mp4", "reel_v2.mp4"} <= set(s2["datoteke"]),
        "s2 opis kroz objava.py": opis and any(x.endswith(".objava.txt") for x in s2["datoteke"]),
        "s2 transkript i klipovi netaknuti": s2["netaknuto"]}}


def _agenti(dir_, skup):
    return {p.name.split(".")[0]: p for p in sorted(Path(dir_).glob(f"{skup}_p*.json*"))}


def ocijeni(dir_=F):
    import mjerenje_isjecaka as mi
    import mjerenje_naredbi as mn
    import titl_isjecaka as ti
    import titl_oznake as to
    rez = {}
    with tempfile.TemporaryDirectory() as tmp:
        ag = _agenti(dir_, "naredbe")
        if ag:
            radovi = mn._radovi(",".join(map(str, PAKETI)), Path(tmp) / "naredbe")
            for ime, p in ag.items():
                o = mn.ocijeni_agenta(radovi, naredbe(), mn.ucitaj_spremljeno(p))
                rez[ime] = {"pogodjeno": sum(x["pogodjeno"] for x in o), "od": len(o),
                            "promasaji": [f"{x['id']} {x['tekst']}: {', '.join(map(str, x['razlozi']))}"
                                          for x in o if not x["pogodjeno"]]}
        ag = _agenti(dir_, "titl")
        if ag:
            skup = load(FIX / "titl_m24_3" / "skup_fleurs_buka.json")
            r, zbroj, ozn = to.ocijeni(skup, {k: load(p) for k, p in ag.items()})
            for ime in ag:
                rez[ime] = {"krivih": zbroj[ime], "prije_claudea": zbroj["prije"], "oznake": ozn[ime][0]}
        ag = _agenti(dir_, "isjecci")
        if ag:
            rad = mi.uvoz(PAKETI[2], Path(tmp) / "isjecci")[0]
            for z in mi.ukus(rad, list(ag.values()), ispis=lambda *a, **k: None):
                rez[z["ime"]] = {k: z[k] for k in ("za_objavu", "isjecaka", "visoko", "objavljivo", "tema", "trenutaka")}
        for ime, p in _agenti(dir_, "sazeto").items():
            o = ocijeni_sazeto(json.loads(gzip.decompress(p.read_bytes()).decode("utf-8")))
            rez[ime] = {"prolazi": sum(o["provjere"].values()), "od": len(o["provjere"]), "greske": o["greske"],
                        "pada": [k for k, v in o["provjere"].items() if not v]}
    return rez


# ---- tokeni ------------------------------------------------------------------------------------------------------

def zapis_agenta(jsonl):
    """Zapis jednog agenta → tokeni (svaka poruka modela jednom), najveći kontekst, otvorene datoteke, naredbe."""
    por, dat, bash, prva = {}, [], [], ""
    for l in Path(jsonl).read_text(encoding="utf-8").splitlines():
        d = json.loads(l)
        m = d.get("message") or {}
        c = m.get("content")
        if d.get("type") == "user" and not prva:
            prva = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
        if d.get("type") != "assistant":
            continue
        if m.get("usage"):
            por[m.get("id") or d.get("uuid")] = m["usage"]
        for x in c if isinstance(c, list) else ():
            if x.get("type") == "tool_use":
                i = x.get("input") or {}
                (dat if x["name"] == "Read" else bash).append(i.get("file_path") or i.get("command") or "")
    k = [u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
         for u in por.values()]
    return {"poruka": prva, "poziva": len(por), "kontekst_max": max(k or [0]), "ulaz_zbroj": sum(k),
            "novi_ulaz": sum(u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) for u in por.values()),
            "izlaz": sum(u.get("output_tokens", 0) for u in por.values()), "procitano": dat, "naredbe": bash}


def tokeni(zapisi, mapa):
    mapa = Path(mapa).resolve()
    out = {}
    for p in sorted(Path(zapisi).rglob("*.jsonl")):
        z = zapis_agenta(p)
        m = re.search(re.escape(str(mapa)) + r"/(\w+)", z.pop("poruka"))
        if not m:
            continue
        doma = str(mapa / m[1])
        cmds = z.pop("naredbe")
        svi = " ".join(z["procitano"] + [c for c in cmds if "upute" in c])
        z["upute"] = [p.stem for p in upute_skilla.poglavlja()[1:] if re.search(rf"\b{p.stem}\.md", svi)]
        z["izvan_mape"] = [x for x in z.pop("procitano") if x and not x.startswith(doma)] \
            + [c[:200] for c in cmds if "/home/claude" in c or str(mapa) + "_rad" in c]
        out[m[1]] = z
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pripremi")
    p.add_argument("mapa")
    p.add_argument("--samo", nargs="+", default=list(SKUPOVI))
    p.add_argument("--oznaka", default="", help="uz ime mape, za drugi model: _haiku → naredbe_prije_haiku1")
    p = sub.add_parser("spremi")
    p.add_argument("mapa")
    p.add_argument("--izlaz", default=str(F))
    p = sub.add_parser("ocijeni")
    p.add_argument("dir", nargs="?", default=str(F))
    p.add_argument("--json")
    p = sub.add_parser("tokeni")
    p.add_argument("zapisi")
    p.add_argument("mapa")
    p.add_argument("--izlaz", required=True)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "pripremi":
        pripremi(a.mapa, a.samo, a.oznaka)
    elif a.cmd == "spremi":
        spremi(a.mapa, a.izlaz)
    elif a.cmd == "ocijeni":
        r = ocijeni(a.dir)
        for k, v in r.items():
            print(k, json.dumps(v, ensure_ascii=False))
        if a.json:
            save(a.json, r)
    else:
        r = tokeni(a.zapisi, a.mapa)
        save(a.izlaz, r)
        for k, v in r.items():
            print(k, json.dumps(v, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
