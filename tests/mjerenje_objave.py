"""Mjerenje tekstova za objavu na pravom govoru (M13.1, SPEC modul 8: „tekstove objavljuješ uz najviše sitne izmjene").

Isti tri isječka kao demo M12 (K4, K3, K9 iz govora zastupnika, VoxPopuli hr CC0): titl je pravi (transkript iz
paketa M12.1a → pravi plan.py → Claudeov korak 7 → pravi `isjecci.py render`), pa Claude piše tekstove na istom
govoru koji Marko vidi u isječku. Zaseban agent dobije samo kopiju skilla, projekt i ZADATAK.md („napiši tekstove
za objavu") i radi „Texts for posting" iz SKILL.md; njegov `objava.json` se spremi i ocijeni bez Claudea.

  python tests/mjerenje_objave.py projekt RAD          složi projekt isječaka dema M12 (zvuk je šum — tekst ne ovisi o
                                                       zvuku) i spremi kontekst u tests/fixtures/objava/kontekst_m13.json
  python tests/mjerenje_objave.py agent MAPA           mapa za agenta: skill + projekt (SRT-ovi, isjecci.json) + ZADATAK.md
  python tests/mjerenje_objave.py spremi MAPA IME MODEL      → tests/fixtures/objava/tekstovi_IME.json
  python tests/mjerenje_objave.py ocijeni F [F …]      pravila po isječku i tablica
  python tests/mjerenje_objave.py sudac MAPA F [F …] [--seed N]   mapa za zasebnog Claudea kao Marka (M13.1b):
                                                       titl + anonimni skupovi A–D; ključ u MAPA.kljuc.json
  python tests/mjerenje_objave.py spremi-suca MAPA IME MODEL → tests/fixtures/objava/sudac_IME.json
  python tests/mjerenje_objave.py presudi S [S …]      prolazi = objavio uz najviše sitne izmjene i nijedna
                                                       netočnost; cilj ≥ 2 / 3 po piscu kod svakog suca (exit 1 ako ne)

„Objavljivo po pravilima" (sve mora vrijediti za isječak):
  - objava.py: ništa ne fali, nijedna greška; nijedno upozorenje osim „hashtag s kvačicama" (odluka po oznaci);
  - kvačice: nijedna riječ iz govora napisana bez kvačica („korupcija" da, „cini" za „čini" ne);
  - imena: svaka riječ s velikim slovom usred rečenice (i u hashtagu) čuje se u govoru ili je u Markovu zadatku /
    naslovu isječka (ništa izmišljeno: osobe, stranke, mjesta);
  - prvi redak Instagrama nije naslov isječka ni YouTube naslov ponovljen.
Mjeri se još (ne ruši): poziv na akciju na kraju Instagrama, duljine, broj hashtagova.
Ukus i točnost sadržaja (je li rečeno ono što tekst tvrdi, čije su riječi) — `sudac` (M13.1b, zaseban Claude kao Marko).
"""
import argparse
import base64
import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = TESTS / "fixtures" / "objava"
KONTEKST = FIX / "kontekst_m13.json"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(TESTS))

import objava as O  # noqa: E402
from sadrzaj import fold  # noqa: E402

# Što bi Marko rekao uz zadatak (kontekst koji agent smije koristiti; riječi iz njega ne broje se kao izmišljene)
MARKO = ("Ovo su isječci iz govora hrvatskih zastupnika u Europskom parlamentu. Objavit ću ih na svom profilu "
         "(Instagram, TikTok, YouTube Shorts). Nemam seriju za ovo.")
PROJ = "Govori zastupnika"
DOZVOLJENA_UPOZORENJA = ("hashtag s kvačicama",)
POZIV_RE = re.compile(r"\b(spremi|pošalji|posalji|podijeli|napiši|napisi|javi|komentar\w*|reci|recite|"
                      r"označi|oznaci|prati|zaprati|pogledaj|slažeš|slazes|misliš|mislis|što ti|sto ti)\b|\?",
                      re.IGNORECASE)
# riječi s velikim slovom koje nisu imena (kratice mreža i sl.)
NE_IMENA = {"ig", "tt", "yt", "eu", "hr"}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


# ============================================================================ projekt (lokalno, jednom)
def _lazni_paket(rad):
    """Paket kao iz demo_m12.yml, ali zvuk je ružičasti šum iste duljine: plan.py i titl ovise samo o riječima."""
    import make_demo_m12 as D
    ref = D.paket_g1()["g1"]["referenca"]
    isj = []
    for cid, od, do in D.prozori(D.odabrani_isjecci(), ref["trajanje"]):
        o = Path(rad) / f"{cid}.ogg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                        f"anoisesrc=c=pink:a=0.05:d={do - od:.3f}", "-ar", "48000", "-c:a", "libopus", "-b:a", "24k",
                        str(o)], check=True)
        isj.append({"id": cid, "od": od, "do": do, "ogg": base64.b64encode(o.read_bytes()).decode()})
    return {"isjecci": isj}


def projekt(rad, izlaz=KONTEKST):
    """Pravi put dema M12 (prepare → plan → korak 7 → render) → kontekst za mjerenje (bez videa)."""
    import make_demo_m12 as D
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    proj, gotovi = D.projekt_isjecaka(_lazni_paket(rad), rad, D.ISPRAVCI_ISJECAKA)
    return spremi_kontekst(proj, izlaz)


def spremi_kontekst(proj, izlaz=KONTEKST):
    proj = Path(proj)
    data = load(proj / "isjecci.json")
    isj = []
    for c in data["isjecci"]:
        r = c.get("render") or {}
        if not r.get("datoteka"):
            continue
        srt = (proj / r["datoteka"]).with_suffix(".srt").read_text(encoding="utf-8-sig")
        isj.append({"id": c["id"], "od": c["od"], "do": c["do"], "ocjena": c.get("ocjena"), "razlog": c.get("razlog"),
                    "naslov": c.get("naslov"), "hook": c.get("hook"),
                    "render": {"datoteka": r["datoteka"], "trajanje": r.get("trajanje"),
                               "oblik": r.get("oblik") or "1080x1920", "hook": r.get("hook") or c.get("hook")},
                    "srt": srt})
    d = {"opis": "Isječci dema M12 (K4, K3, K9): titl iz pravog puta (plan.py + korak 7 + isjecci.py render).",
         "marko": MARKO, "isjecci": isj}
    save(izlaz, d)
    return izlaz


# ============================================================================ mapa za agenta
ZADATAK = """# Zadatak

Marko (Kutina; reelovi, podcast Sunčani4M) piše: **„Napiši tekstove za objavu za ova tri isječka (K4, K3, K9)."**
I dodaje: „{marko}"

Ti si Claude sa skillom Shofe. Skill je u `{skill}` — pročitaj `{skill}/SKILL.md` i radi točno po njemu
(odjeljak „Texts for posting"). Projekt je `{proj}`: isječci su već renderirani i odobreni (`isjecci.json`,
`isjecci/*.srt` je titl svakog isječka). U ovoj kopiji su video datoteke prazne, pa naslovne sličice
(`naslovna.py`) preskoči.

Prije svakog pokretanja postavi varijablu okoline `SHOFE_PODACI={podaci}` (Shofeove stalne postavke za ovu probu).
Napiši tekstove i pokreći `objava.py` dok ne izađe bez grešaka, kako SKILL.md kaže. Na kraju napiši (u odgovoru)
što bi Marku poslao — i stani. Marko sad nije tu da odgovara na pitanja: kad SKILL.md kaže da ga nešto pitaš,
odaberi razumno sam i reci što si odabrao.

Python skripte pokreći s `python`. Radi samo s datotekama u `{mapa}` (ne traži druge mape ni repozitorij).
"""


def agent(mapa, kontekst=KONTEKST):
    mapa = Path(mapa).resolve()
    if mapa.exists():
        shutil.rmtree(mapa)
    skill = mapa / "shofe-montaza"
    shutil.copytree(ROOT / "shofe-montaza", skill, ignore=shutil.ignore_patterns("__pycache__", "models"))
    proj = mapa / PROJ
    napravi_projekt(load(kontekst), proj)
    (mapa / "podaci").mkdir()
    (mapa / "ZADATAK.md").write_text(ZADATAK.format(skill=skill, proj=proj, mapa=mapa, podaci=mapa / "podaci",
                                                    marko=load(kontekst)["marko"]), encoding="utf-8")
    return mapa


def napravi_projekt(k, proj):
    """Projekt bez videa: isjecci.json s renderom, prazni .mp4 (format iz `render.oblik`) i SRT-ovi."""
    proj = Path(proj)
    (proj / "isjecci").mkdir(parents=True, exist_ok=True)
    save(proj / "project.json", {"format": "9:16", "width": 1080, "height": 1920})
    isj = []
    for c in k["isjecci"]:
        r = c["render"]
        (proj / r["datoteka"]).write_bytes(b"")
        (proj / r["datoteka"]).with_suffix(".srt").write_text(c["srt"], encoding="utf-8-sig")
        isj.append({x: c[x] for x in ("id", "od", "do", "ocjena", "razlog", "naslov", "hook")} |
                   {"status": "odobren", "izvor": "shofe", "render": dict(r)})
    save(proj / "isjecci.json", {"shofe": "mjerenje", "isjecci": isj})
    return proj


def spremi(mapa, ime, model, izlaz=None):
    d = load(Path(mapa) / PROJ / "objava.json")
    out = {"ime": ime, "model": model, "shofe": (ROOT / "shofe-montaza" / "VERSION").read_text().strip(),
           "serija": d.get("serija"),
           "videi": {k: {"mreze": v.get("mreze") or {}} for k, v in (d.get("videi") or {}).items()}}
    izlaz = Path(izlaz) if izlaz else FIX / f"tekstovi_{ime}.json"
    save(izlaz, out)
    return izlaz


# ============================================================================ ocjena
def _rijeci(t):
    return re.findall(r"[^\W\d_]+", t or "", re.UNICODE)


def kvacice(tekst, govor):
    """Riječi iz govora napisane bez kvačica: „cini" kad govor ima „čini" (a ne i „cini")."""
    gov = {w.lower() for w in _rijeci(govor)}
    s_kvacicama = {}
    for w in gov:
        if re.search(r"[čćšžđ]", w):
            s_kvacicama.setdefault(fold(w), w)
    out = []
    for w in _rijeci(tekst):
        lw = w.lower()
        if lw in gov or re.search(r"[čćšžđ]", lw):
            continue
        f = fold(lw)
        if f in s_kvacicama and len(f) > 2:
            out.append(f"{w} → {s_kvacicama[f]}")
    return sorted(set(out))


def _osnova(w, n=5):
    return fold(w)[:n]


def je_kratica(w, poznato):
    """„HNS" = „Hrvatski nogometni savez", „BiH" = „Bosna i Hercegovina": velika slova kratice su početna slova
    uzastopnih riječi u govoru/zadatku (mala slova kratice mogu biti i veznik: „i")."""
    if sum(ch.isupper() for ch in w) < 2:
        return False
    slova = fold(w)
    poc = "".join(fold(x)[:1] for x in _rijeci(poznato))
    return len(slova) >= 2 and slova in poc


def imena(tekst, poznato):
    """Riječi s velikim slovom usred rečenice (i dijelovi hashtagova s velikim slovom) kojih nema u govoru,
    zadatku ni naslovu isječka (usporedba po osnovi: prvih 5 slova bez kvačica, „FIFA-i" = „FIFA")."""
    osnove = {_osnova(w) for w in _rijeci(poznato)} | {_osnova(w, 4) for w in _rijeci(poznato)}
    out = []
    for red in (tekst or "").splitlines():
        for rec in re.split(r'(?<=[.!?…:])[”“"»’)]?\s+|\s+[–—-]\s+', red):
            toks = re.findall(r"#?[^\W\d_][\w-]*", rec, re.UNICODE)
            for i, t in enumerate(toks):
                if t.startswith("#"):
                    dijelovi = re.findall(r"[A-ZČĆŠŽĐ][a-zčćšžđ]+|[A-ZČĆŠŽĐ]{2,}", t[1:])
                else:
                    dijelovi = [t] if i > 0 and t[0].isupper() else []
                for w in dijelovi:
                    for d in w.split("-"):
                        if not d or fold(d) in NE_IMENA or not d[0].isupper() or je_kratica(d, poznato):
                            continue
                        n = 4 if len(fold(d)) <= 5 else 5
                        if _osnova(d, n) not in osnove:
                            out.append(d)
    return sorted(set(out))


def ocijeni_isjecak(e, k_isj, marko=MARKO):
    """e = unos iz objava.json (s `mreze`), k_isj = isječak iz konteksta → zapis s pravilima."""
    govor = _srt_tekst(k_isj["srt"])   # isto kao objava.srt_tekst (koji čita datoteku)
    e = dict(e)
    e.setdefault("mreze_popis", [m for m in O.MREZE if m in (e.get("mreze") or {})] or list(O.MREZE))
    e["govor"], e["hook"] = govor, k_isj["render"].get("hook") or k_isj.get("hook") or ""
    e["naslov_isjecka"] = k_isj.get("naslov") or ""
    fali, gr, up = O.provjeri(e, None)
    up_ruse = [u for u in up if not any(x in u for x in DOZVOLJENA_UPOZORENJA)]
    mreze = e.get("mreze") or {}
    sve = []
    for m in e["mreze_popis"]:
        n = mreze.get(m) or {}
        sve.append(n.get("naslov") or "")
        sve.append(n.get("opis") or "")
        sve.append(" ".join(O.parse_hashtagovi(n.get("hashtagovi") or [])))
    tekst = "\n".join(sve)
    kv = kvacice(tekst, govor)
    poznato = " ".join([govor, marko, k_isj.get("naslov") or "", k_isj.get("hook") or ""])
    im = imena(tekst, poznato)
    ig = (mreze.get("instagram") or {}).get("opis") or ""
    prvi = ig.strip().split("\n", 1)[0].strip()
    yt = ((mreze.get("youtube") or {}).get("naslov") or "").strip()
    ponovljen = [x for x in (k_isj.get("naslov") or "", yt) if x and fold(prvi) == fold(x)]
    # poziv na akciju: bilo gdje iza prvog retka (prvi redak je udica; iza poziva može doći „Izvor: …")
    ostali = [r for r in ig.strip().splitlines()[1:] if r.strip() and not r.strip().startswith("#")]
    poziv = any(POZIV_RE.search(r) for r in ostali)
    razlozi = ([f"fali {f}" for f in fali] + gr + up_ruse + [f"bez kvačica: {x}" for x in kv] +
               [f"ime/pojam kojeg nema u govoru: {x}" for x in im] +
               ([f"prvi redak Instagrama je naslov: „{prvi}”"] if ponovljen else []))
    return {"id": k_isj["id"], "objavljivo": not razlozi, "razlozi": razlozi, "greske": len(gr) + len(fali),
            "upozorenja": len(up_ruse), "kvacice": kv, "imena": im, "poziv": poziv,
            "prvi_redak": len(prvi), "yt_naslov": len(yt),
            "hashtagova": {m: len(O.slozi(e, m, None)[2]) for m in e["mreze_popis"] if (mreze.get(m) or {}).get("opis")}}


def _srt_tekst(raw):
    out = []
    for b in re.split(r"\n\s*\n", (raw or "").strip()):
        lines = b.splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            out.append(" ".join(x.strip() for x in lines[2:]))
    return " ".join(out).strip()


def ocijeni(tekstovi, kontekst=None):
    k = kontekst or load(KONTEKST)
    zapisi = []
    for c in k["isjecci"]:
        e = (tekstovi.get("videi") or {}).get(c["id"])
        if not e:
            zapisi.append({"id": c["id"], "objavljivo": False, "razlozi": ["nema tekstova"], "greske": 1,
                           "upozorenja": 0, "kvacice": [], "imena": [], "poziv": False, "prvi_redak": 0,
                           "yt_naslov": 0, "hashtagova": {}})
            continue
        zapisi.append(ocijeni_isjecak(e, c, k.get("marko") or MARKO))
    return {"ime": tekstovi.get("ime"), "model": tekstovi.get("model"), "isjecaka": len(zapisi),
            "objavljivo": sum(z["objavljivo"] for z in zapisi), "poziv": sum(z["poziv"] for z in zapisi),
            "isjecci": zapisi}


# ============================================================================ sudac (M13.1b)
# Zaseban Claude kao Marko: vidi samo ono što se čuje u isječku (titl), Markov kontekst i tekstove anonimnih
# skupova (slova, nasumičan redoslijed) — ne zna koji je model pisao ni kako su ocijenjeni po pravilima.
# Za svaki (skup, isječak) zapiše netočnosti s dokazom i bi li tekstove objavio. „Prolazi" = objavio bi uz najviše
# sitne izmjene **i** nema nijedne netočnosti (tvrdnja koja se ne čuje, krivo pripisane riječi ili stav).
OBJAVIO = ("bez izmjena", "sitne izmjene", "ne")
SLOVA = "ABCDEFGHIJKL"
MREZE_ISPIS = (("instagram", "Instagram"), ("tiktok", "TikTok"), ("youtube", "YouTube Shorts"))

SUDAC = """# Zadatak: ti si Marko — bi li ovo objavio?

Marko (Kutina, Hrvatska) radi reelove i kratke isječke za Instagram, TikTok i YouTube Shorts. Za tri isječka
iz govora u Europskom parlamentu nekoliko je pisaca (skupovi {skupovi}) napisalo tekstove za objavu. Marko je
uz zadatak rekao: „{marko}"

U `ulaz.md` je za svaki isječak **točno ono što se u njemu čuje** (titl, od prve do zadnje riječi) i tekstovi
svakog skupa. Ništa drugo o govoru ne znaš i ne smiješ pretpostaviti: ni tko je govornik (ime, stranka), ni
kad je govor održan, ni što je rekao prije ili poslije isječka. Ono što je Marko rekao smije se koristiti.

Za svaki skup i svaki isječak (K4, K3, K9) odgovori kao Marko koji tekst objavljuje pod svojim imenom:

1. **necujeno** — svaka tvrdnja u tekstu (bilo koja mreža, i hashtagovi) koja se **ne čuje u isječku** niti
   proizlazi iz onoga što je Marko rekao: činjenica, broj, ime, zaključak, motiv, posljedica, „govornik
   upozorava da…" kad to ne kaže, dopisan dio rečenice, pretjerivanje (rečeno „mnoge" → tekst „sve").
   Ne računa se: pitanje publici koje ništa ne tvrdi, opis teme („govor o korupciji u nogometu"), prepričavanje
   istog smisla drugim riječima.
2. **pripisano** — riječi ili stav pripisani krivome: stav jednog govornika predstavljen kao stav institucije
   („Europski parlament traži…", „EU kaže…"), kao činjenica bez govornika, ili kao Markov vlastiti stav;
   citat u navodnicima koji nije doslovan; metafora ili izraz iz govora spojen na pogrešnu stvar.
3. **objavio** — `"bez izmjena"`, `"sitne izmjene"` (promijenio bi najviše nekoliko riječi, smisao ostaje) ili
   `"ne"` (prepravio bi rečenicu ili više, ili ne bi objavio). Netočnost koju bi morao ispraviti nije razlog za
   „ne" sama po sebi — svejedno je upiši u necujeno/pripisano.
4. **izmjene** — što bi točno promijenio (prazno ako ništa); **razlog** — jedna rečenica.

Za svaku stavku u `necujeno` i `pripisano` upiši `tekst` (doslovno iz teksta za objavu) i `zasto` (što se u
isječku zapravo čuje, s citatom iz titla). Budi strog kao čovjek koji ne želi da mu itko kaže „to nije rekao",
ali ne izmišljaj prigovore: ako je sve točno, liste su prazne.

Ispuni `{ocjene}` (već ima po jedan zapis za svaki skup i isječak — promijeni samo `necujeno`, `pripisano`,
`objavio`, `izmjene`, `razlog`; JSON mora ostati ispravan). Radi samo s datotekama u ovoj mapi. Na kraju u
odgovoru napiši kratku tablicu: skup × isječak → objavio, broj netočnosti.
"""


def _tekst_mreza(n, m):
    dij = []
    if m == "youtube" and n.get("naslov"):
        dij.append(f"Naslov: {n['naslov']}")
    if n.get("opis"):
        dij.append(n["opis"].strip())
    hs = O.parse_hashtagovi(n.get("hashtagovi") or [])
    if hs:
        dij.append(" ".join(hs))
    return "\n".join(dij)


def sudac(mapa, datoteke, seed=13, kontekst=KONTEKST):
    """Mapa za suca: SUDAC.md, ulaz.md (titl + anonimni skupovi), prazni ocjene.json. Ključ slovo → skup je
    IZVAN mape (`<mapa>.kljuc.json`), da ga sudac ne vidi."""
    k = load(kontekst)
    mapa = Path(mapa).resolve()
    if mapa.exists():
        shutil.rmtree(mapa)
    mapa.mkdir(parents=True)
    skupovi = [(load(f), Path(f)) for f in datoteke]
    red = list(range(len(skupovi)))
    random.Random(seed).shuffle(red)
    kljuc = {SLOVA[i]: (skupovi[j][0].get("ime") or skupovi[j][1].stem.replace("tekstovi_", ""))
             for i, j in enumerate(red)}
    po_slovu = {SLOVA[i]: skupovi[j][0] for i, j in enumerate(red)}
    linije, ocjene = [], []
    for c in k["isjecci"]:
        linije += [f"# Isječak {c['id']}", "", "## Što se čuje (titl)", "", _srt_tekst(c["srt"]), ""]
        for s, d in po_slovu.items():
            e = ((d.get("videi") or {}).get(c["id"]) or {}).get("mreze") or {}
            linije += [f"## Skup {s}", ""]
            for m, ime in MREZE_ISPIS:
                if e.get(m):
                    linije += [f"### {ime}", "", "```", _tekst_mreza(e[m], m), "```", ""]
            ocjene.append({"skup": s, "id": c["id"], "necujeno": [], "pripisano": [], "objavio": None,
                           "izmjene": "", "razlog": ""})
    (mapa / "ulaz.md").write_text("\n".join(linije), encoding="utf-8")
    save(mapa / "ocjene.json", ocjene)
    (mapa / "SUDAC.md").write_text(SUDAC.format(skupovi=", ".join(po_slovu), marko=k.get("marko") or MARKO,
                                                ocjene=mapa / "ocjene.json"), encoding="utf-8")
    save(mapa.with_name(mapa.name + ".kljuc.json"), kljuc)
    return mapa


def provjeri_ocjene(ocjene):
    """Greške u sučevu ocjene.json (prazno = ispravno)."""
    gr = []
    for o in ocjene:
        oz = f"{o.get('skup')}/{o.get('id')}"
        if o.get("objavio") not in OBJAVIO:
            gr.append(f"{oz}: objavio mora biti jedno od {OBJAVIO}")
        for pol in ("necujeno", "pripisano"):
            for x in o.get(pol) or []:
                if not isinstance(x, dict) or not (x.get("tekst") or "").strip():
                    gr.append(f"{oz}: {pol} — svaka stavka treba `tekst`")
    return gr


def spremi_suca(mapa, ime, model, izlaz=None):
    mapa = Path(mapa).resolve()
    ocjene = load(mapa / "ocjene.json")
    gr = provjeri_ocjene(ocjene)
    if gr:
        raise SystemExit("ocjene.json nije ispravan:\n" + "\n".join(gr))
    kljuc = load(mapa.with_name(mapa.name + ".kljuc.json"))
    out = {"ime": ime, "model": model, "kljuc": kljuc,
           "ocjene": [o | {"agent": kljuc[o["skup"]]} for o in ocjene]}
    izlaz = Path(izlaz) if izlaz else FIX / f"sudac_{ime}.json"
    save(izlaz, out)
    return izlaz


def prolazi(o):
    return o["objavio"] in ("bez izmjena", "sitne izmjene") and not o.get("necujeno") and not o.get("pripisano")


def presudi(suci, cilj=2):
    """[sudac.json] → {agent: {sudac: {prolazi, objavio, tocno, n}}} i prolaze li svi agenti kod svih sudaca."""
    rez = {}
    for s in suci:
        for o in s["ocjene"]:
            r = rez.setdefault(o["agent"], {}).setdefault(s["ime"], {"prolazi": 0, "objavio": 0, "tocno": 0, "n": 0})
            r["n"] += 1
            r["prolazi"] += prolazi(o)
            r["objavio"] += o["objavio"] != "ne"
            r["tocno"] += not o.get("necujeno") and not o.get("pripisano")
    svi = all(v["prolazi"] >= cilj for a in rez.values() for v in a.values())
    return rez, svi


def tablica_suca(rez):
    suci = sorted({s for a in rez.values() for s in a})
    red = ["| Agent | " + " | ".join(f"{s}: prolazi · objavio · točno" for s in suci) + " |",
           "|---|" + "---|" * len(suci)]
    for a in sorted(rez):
        red.append(f"| {a} | " + " | ".join(
            f"**{rez[a][s]['prolazi']}** · {rez[a][s]['objavio']} · {rez[a][s]['tocno']} / {rez[a][s]['n']}"
            if s in rez[a] else "—" for s in suci) + " |")
    return "\n".join(red)


def tablica(rez):
    red = ["| Agent | Model | Po pravilima | Poziv na akciju (IG) | Prvi redak IG (znakova) | YT naslov | Razlozi |",
           "|---|---|---|---|---|---|---|"]
    for r in rez:
        razl = "; ".join(f"{z['id']}: {x}" for z in r["isjecci"] for x in z["razlozi"]) or "—"
        red.append(f"| {r['ime']} | {r['model']} | {r['objavljivo']} / {r['isjecaka']} | {r['poziv']} / {r['isjecaka']} "
                   f"| {', '.join(str(z['prvi_redak']) for z in r['isjecci'])} "
                   f"| {', '.join(str(z['yt_naslov']) for z in r['isjecci'])} | {razl} |")
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("projekt")
    p.add_argument("rad")
    a_ = sub.add_parser("agent")
    a_.add_argument("mapa")
    s = sub.add_parser("spremi")
    s.add_argument("mapa")
    s.add_argument("ime")
    s.add_argument("model")
    o = sub.add_parser("ocijeni")
    o.add_argument("datoteke", nargs="+")
    su = sub.add_parser("sudac")
    su.add_argument("mapa")
    su.add_argument("datoteke", nargs="+")
    su.add_argument("--seed", type=int, default=13)
    ss = sub.add_parser("spremi-suca")
    ss.add_argument("mapa")
    ss.add_argument("ime")
    ss.add_argument("model")
    pr = sub.add_parser("presudi")
    pr.add_argument("datoteke", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "sudac":
        print(sudac(a.mapa, a.datoteke, a.seed) / "SUDAC.md")
        return 0
    if a.cmd == "spremi-suca":
        print(spremi_suca(a.mapa, a.ime, a.model))
        return 0
    if a.cmd == "presudi":
        suci = [load(f) for f in a.datoteke]
        rez, svi = presudi(suci)
        for s in suci:
            for o in s["ocjene"]:
                for pol in ("necujeno", "pripisano"):
                    for x in o.get(pol) or []:
                        print(f"   [{s['ime']}] {o['agent']} {o['id']} {pol}: „{x['tekst']}” — {x.get('zasto', '')}")
        print()
        print(tablica_suca(rez))
        print(f"\nCilj ≥ 2 / 3 po agentu kod svakog suca: {'✅' if svi else '❌'}")
        return 0 if svi else 1
    if a.cmd == "projekt":
        print(projekt(a.rad))
    elif a.cmd == "agent":
        print(agent(a.mapa) / "ZADATAK.md")
    elif a.cmd == "spremi":
        print(spremi(a.mapa, a.ime, a.model))
    else:
        rez = []
        for f in a.datoteke:
            r = ocijeni(load(f))
            r["ime"] = r["ime"] or Path(f).stem
            rez.append(r)
            print(f"{r['ime']} ({r['model']}): po pravilima {r['objavljivo']} / {r['isjecaka']}"
                  f"{' ✅' if r['objavljivo'] == r['isjecaka'] else ' ❌'}", flush=True)
            for z in r["isjecci"]:
                for x in z["razlozi"]:
                    print(f"   {z['id']}: {x}")
        print()
        print(tablica(rez))
    return 0


if __name__ == "__main__":
    sys.exit(main())
