"""M10.2a: pogađaju li NAREDBE PO SADRŽAJU pravi dio na PRAVOM govoru? (SPEC modul 3: „9 od 10 naredbi po sadržaju
pogodi pravi dio na testnim snimkama".)

Reelovi su isti kao u M10.1 (tests/make_pokusaji.py: FLEURS hr, svaka misao = jedna rečenica, ponegdje s
ponovljenim pokušajem): pravi transcribe.py (whisper turbo), pravi plan.py, pa naredbe po sadržaju kroz pravi
uredi.py. Što ostaje u videu računa render.build_cuts — mjeri se po ZVUKU, kao u mjerenje_pokusaja.py.

Claudeov dio (razumjeti „makni rečenicu o Gibsonu" i naći je u transcript.txt) ovdje glumi „savršeni čitatelj":
zna koje su rečenice cilj (iz reference) i citira ih DOSLOVNO iz transkripta — prve 4 riječi kao `--od`, zadnje
3 kao `--do`, onako kako ih je whisper zapisao, samo riječi koje su u videu. Ako alat javi da se citat pojavljuje
više puta, doda `--pojava N` (kao Claude nakon te poruke). Mjeri se, dakle, sve što NIJE razumijevanje: točnost
vremena riječi, rezovi na rubovima, citat koji se ponavlja (pokušaji!), `--cijele-recenice` prema whisperovoj
interpunkciji i to što „zadrži" radi s dijelovima koje je plan.py već izbacio.

Vrste naredbi (po `--po-vrsti` svake na reelu; ciljevi su različite misli):
  * makni_recenicu — „makni rečenicu o …": jedna rečenica, `makni --od … --do …`
  * makni_dio      — „izreži dio gdje pričam o …": dvije uzastopne rečenice, `makni --od … --do …`
  * zadrzi_dio     — „zadrži samo dio o …": tri uzastopne rečenice, `zadrzi --od … --do …`
  * makni_cijele   — „makni rečenicu o …" citatom iz sredine: 3 riječi + `--cijele-recenice`

Naredba je POGOĐENA kad:
  * makni: od svake ciljne rečenice ostane ≤ 25 % zvuka, a nijedna druga misao ne izgubi > 15 % svog zvuka;
  * zadrzi: ciljne rečenice ne izgube > 15 %, od svake druge misli ostane ≤ 25 %, i nijedan pokušaj koji je
    plan.py izbacio ne vrati se u video (> 25 % zvuka);
  * uredi.py nije javio grešku. Cilj: ≥ 90 % pogođenih naredbi.

  python tests/mjerenje_naredbi.py mjeri RAD [RAD ...] [--po-vrsti 2] [--json DAT]
      RAD = mapa iz `mjerenje_pokusaja.py mjeri` (ili `uvoz` + `plan`): referenca.json + projekt/
  python tests/mjerenje_naredbi.py tablica RAD [RAD ...]      iz spremljenih RAD/naredbe_mjerenje.json
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mjerenje_pokusaja as mp  # noqa: E402

VRSTE = {  # vrsta: (naredba, rečenica u cilju, opis kao Markova naredba)
    "makni_recenicu": ("makni", 1, "makni rečenicu o …"),
    "makni_dio": ("makni", 2, "izreži dio gdje pričam o …"),
    "zadrzi_dio": ("zadrzi", 3, "zadrži samo dio o …"),
    "makni_cijele": ("makni", 1, "makni rečenicu o … (citat iz sredine + --cijele-recenice)"),
}
IZBACENO_DO = 0.25      # ciljna (ili za „zadrži" druga) misao je van: ostane najviše 25 % zvuka
GUBITAK_DO = 0.15       # misao koja treba ostati smije izgubiti najviše 15 % zvuka (rub riječi)
UZMI_RIJECI = 0.90      # M16.2a: od uzimanja koje Marko traži u videu je ≥ 90 % riječi
SKRATI_KRACE, SKRATI_KRACE_S = 0.20, 8.0  # M16.2b: „skrati na N" smije biti kraći najviše max(20 % N, 8 s)
CILJ = 0.90
OD_RIJECI, DO_RIJECI, SREDINA = 4, 3, 3


# --- naredbe i „Claudeov" citat ------------------------------------------------------------------------------

def naredbe(ref, po_vrsti=2, sjeme=None):
    """→ [{vrsta, naredba, misli: [k, ...]}]; ciljevi su uzastopne zadržane misli, svaka misao najviše u jednoj
    naredbi (da se vidi koja je što pogodila)."""
    rnd = random.Random(ref.get("sjeme", 0) if sjeme is None else sjeme)
    misli = [r["misao"] for r in ref["recenice"]]
    jedna = {r["misao"] for r in ref["recenice"] if jedna_recenica(r["t"])}
    zauzeto = set()
    out = []
    for krug in range(po_vrsti):
        for vrsta, (naredba, n, _) in VRSTE.items():
            moguce = [i for i in range(len(misli) - n + 1) if not zauzeto & set(misli[i:i + n])
                      and (vrsta != "makni_cijele" or misli[i] in jedna)]
            if not moguce:
                continue
            i = rnd.choice(moguce)
            zauzeto |= set(misli[i:i + n])
            out.append({"vrsta": vrsta, "naredba": naredba, "misli": misli[i:i + n]})
    return out


KRAJ_RECENICE = re.compile(r"[.!?…]+[\"'”“»)]*(?=\s|$)")


def jedna_recenica(t):
    """FLEURS redak je ponekad dvije rečenice („Apia je glavni grad Samoe. Nalazi se …"): „makni rečenicu" s
    `--cijele-recenice` tada s pravom makne samo jednu → za tu vrstu samo misli od jedne rečenice."""
    return len(KRAJ_RECENICE.findall(t.strip())) <= 1


def _uzimanja(ref, misli, uloga="zadrzi"):
    return [u for u in ref["uzimanja"] if u["misao"] in misli and u["uloga"] == uloga]


def _u_videu(words, rasponi):
    mid = [(w["s"] + w["e"]) / 2 for w in words]
    return [i for i, m in enumerate(mid) if mp._preklop(m - 1e-3, m + 1e-3, rasponi) > 0]


def ciljne_rijeci(ref, words, rasponi, misli, uloga="zadrzi"):
    """Riječi u videu kojima je sredina u zadržanom uzimanju ciljnih misli (ono što Claude vidi kao tu misao)."""
    u = _uzimanja(ref, misli, uloga)
    vid = set(_u_videu(words, rasponi))
    return [i for i, w in enumerate(words) if i in vid
            and any(x["s"] - 0.05 <= (w["s"] + w["e"]) / 2 <= x["e"] + 0.05 for x in u)]


def _citat(words, idx):
    return " ".join(words[i]["w"] for i in idx).strip()


def citati(cmd, words, idx):
    """→ (od, do, cijele): doslovno iz transkripta, kako bi Claude citirao."""
    if cmd["vrsta"] == "makni_cijele":
        k = max(0, len(idx) // 2 - SREDINA // 2)
        return _citat(words, idx[k:k + SREDINA]), None, True
    if len(idx) <= OD_RIJECI:
        return _citat(words, idx), None, False
    od = _citat(words, idx[:OD_RIJECI])
    do = _citat(words, idx[max(OD_RIJECI, len(idx) - DO_RIJECI):])
    return od, do, False


def pojava(words, edit, od, do, prvi, pj=None, naredba="makni"):
    """Kao Claude kad alat javi „pojavljuje se N puta": koja pojava počinje na ciljnoj riječi? → (N|None, pojava)
    S `pj` citat se traži kao u uredi.py (prednost: pojava u videu); bez `pj` kao prije M10.2b."""
    import sadrzaj
    import uredi
    tr = uredi.transkript(words, edit, pj, naredba) if pj else \
        sadrzaj.Transkript(words, uredi.corrected_forms(words, edit))
    try:
        sadrzaj.by_quote(tr, od, do)
        return None, 1
    except sadrzaj.Greska as e:
        if "puta" not in str(e):
            return None, 0
    for n in range(1, 20):
        try:
            a, _ = sadrzaj.by_quote(tr, od, do, n)
        except sadrzaj.Greska:
            break
        if a == prvi:
            return n, n
    return None, 0


def _uredi(proj, argv):
    env = dict(os.environ, PYTHONUTF8="1")
    p = subprocess.run([sys.executable, str(SCRIPTS / "uredi.py"), str(proj), *argv], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# --- ocjena -------------------------------------------------------------------------------------------------

def _udio(u, rasponi):
    return mp._preklop(u["s"], u["e"], rasponi) / max(1e-6, u["e"] - u["s"])


def uzimanja_misli(ref, misao):
    """Sva uzimanja jedne misli redom kojim su izgovorena (1. pokušaj, 2. pokušaj, …)."""
    return sorted((u for u in ref["uzimanja"] if u["misao"] == misao), key=lambda u: u["s"])


def _rijeci_u_uzimanju(words, u):
    return [i for i, w in enumerate(words) if u["s"] - 0.05 <= (w["s"] + w["e"]) / 2 <= u["e"] + 0.05]


def _uzmi_lista(cmd):
    """`uzmi` je broj (isti za sve misli) ili lista uz `misli`."""
    k = cmd["uzmi"]
    return list(k) if isinstance(k, (list, tuple)) else [k] * len(cmd["misli"])


def ocijeni_uzmi(ref, cmd, prije, poslije, words):
    """M16.2a „zadrži drugi pokušaj" / „rečenicu o X uzmi kako sam je rekao prvi put": `uzmi` = redni broj
    uzimanja misli (po vremenu) koje mora biti u videu — ≥ 90 % njegovih riječi (sredina riječi u videu); sva
    ostala uzimanja te misli ≤ 25 % zvuka (rečenica jednom); druge misli ne gube > 15 %; nijedan drugi izbačeni
    pokušaj se ne vraća."""
    o = {"cilj_ostalo": [], "drugi_gubitak": 0.0, "drugi_ostalo": 0.0, "vraceno_pokusaja": 0, "razlozi": []}
    vid = set(_u_videu(words, poslije))
    for m, k in zip(cmd["misli"], _uzmi_lista(cmd)):
        takes = uzimanja_misli(ref, m)
        cilj = takes[k - 1]
        idx = _rijeci_u_uzimanju(words, cilj)
        udio_rijeci = sum(i in vid for i in idx) / max(1, len(idx))
        o["cilj_ostalo"].append(round(udio_rijeci, 3))
        if udio_rijeci < UZMI_RIJECI:
            o["razlozi"].append("uzimanje_nije_u_videu")
        for u in takes:
            if u is cilj:
                continue
            b = _udio(u, poslije)
            o["drugi_ostalo"] = max(o["drugi_ostalo"], round(b, 3))
            if b > IZBACENO_DO:
                o["razlozi"].append("drugo_uzimanje_ostalo")
    slobodno = set(cmd.get("slobodno") or ())
    for u in ref["uzimanja"]:
        if u["misao"] in cmd["misli"] or u["misao"] in slobodno:
            continue
        a, b = _udio(u, prije), _udio(u, poslije)
        if u["uloga"] == "zadrzi" or a > 0.5:
            o["drugi_gubitak"] = max(o["drugi_gubitak"], round(a - b, 3))
            if a - b > GUBITAK_DO:
                o["razlozi"].append("susjed_okrnjen")
        elif a <= IZBACENO_DO < b:
            o["vraceno_pokusaja"] += 1
    if o["vraceno_pokusaja"]:
        o["razlozi"].append("vracen_pokusaj")
    o["razlozi"] = sorted(set(o["razlozi"]))
    o["pogodjeno"] = not o["razlozi"]
    return o


def cilj_skrati(cmd, words, prije_edit, pj):
    """M16.2b: ciljno trajanje gotovog videa — `n`, ili `za` = kraće za toliko od videa kakav je agent dobio."""
    import uredi
    if cmd.get("za"):
        return uredi.timeline(words, prije_edit, pj)[1] - float(cmd["za"])
    return float(cmd["n"])


def _uzimanje_rijeci(ref, words):
    """indeks riječi → indeks uzimanja u ref["uzimanja"] kojem pripada (sredina riječi ±0,05 s) ili None."""
    out = {}
    for k, u in enumerate(ref["uzimanja"]):
        for i in _rijeci_u_uzimanju(words, u):
            out.setdefault(i, k)
    return out


def _kraj_strogo(words, p, q):
    """Granica p | q je kraj rečenice za ocjenu „skrati": `kraj_recenice` I riječ iza ne počinje malim slovom
    (agenti M16.2b: „koji su 1940.“ ⏸ „sklopili mir…“ — whisper točka iza rednog broja + stanka nije kraj)."""
    import sadrzaj
    if not sadrzaj.kraj_recenice(words, p):
        return False
    prva = words[q]["w"].lstrip("\"'„“«(")
    return not (prva[:1].isalpha() and prva[:1].islower())


def prekinute_recenice(ref, words, prije, poslije):
    """Mjesta gdje naredba reže UNUTAR rečenice: dvije susjedne riječi videa prije naredbe, jedna ostaje, druga
    ide van, obje u istom uzimanju reference, a prva nije kraj rečenice (`_kraj_strogo` — FLEURS redak od
    dvije rečenice smije se razdvojiti na točki, ali ne ispred malog slova). → [(misao, riječ prije reza, riječ iza)]"""
    import sadrzaj
    vp, vn = _u_videu(words, prije), set(_u_videu(words, poslije))
    uz = _uzimanje_rijeci(ref, words)
    out = []
    for p, q in zip(vp, vp[1:]):
        if (p in vn) == (q in vn):
            continue
        k = uz.get(p)
        if k is not None and k == uz.get(q) and not _kraj_strogo(words, p, q):
            out.append((ref["uzimanja"][k]["misao"], words[p]["w"], words[q]["w"]))
    return out


def ocijeni_skrati(ref, cmd, words, prije_edit, novi_edit, pj):
    """M16.2b „skrati na N sekundi" / „skrati za 15" / „… ali ostavi X" / „… a Y izbaci". Pogodak kad: gotovi video
    ≤ N (+0,05 s) i ne kraći od N − max(20 % N, 8 s); nijedna rečenica prekinuta (`prekinute_recenice`), nijedan
    nastavak bez početka retka (`viseci_nastavci`, M16.2e); svaka
    misao iz `vazno` ne izgubi > 15 % zvuka; svaka iz `nebitno` koja je bila u videu ≤ 25 %; nijedan izbačeni
    pokušaj ne vraća se. `bez_promjene` (video već ≤ N): pogodak samo ako je video isti. Uz to (bez utjecaja na
    pogodak) `hook` = prva misao videa je ostala."""
    import uredi
    T = ref["trajanje"]
    prije = mp.zadrzani_rasponi(words, prije_edit, T)
    poslije = mp.zadrzani_rasponi(words, novi_edit, T)
    N = cilj_skrati(cmd, words, prije_edit, pj)
    dur0 = uredi.timeline(words, prije_edit, pj)[1]
    dur = uredi.timeline(words, novi_edit, pj)[1]
    o = {"cilj": round(N, 1), "trajanje_prije": round(dur0, 1), "trajanje": round(dur, 1), "razlozi": [],
         "cilj_ostalo": [], "drugi_gubitak": 0.0, "drugi_ostalo": 0.0, "vraceno_pokusaja": 0}
    uz = ref["uzimanja"]
    if cmd.get("bez_promjene") or dur0 <= N + 1e-3:
        if any(abs(_udio(u, prije) - _udio(u, poslije)) > 0.02 for u in uz):
            o["razlozi"].append("promijenjeno")
        o["pogodjeno"] = not o["razlozi"]
        return o
    if dur > N + 0.05:
        o["razlozi"].append("predugo")
    if dur < N - max(SKRATI_KRACE * N, SKRATI_KRACE_S):
        o["razlozi"].append("prekratko")
    prek = prekinute_recenice(ref, words, prije, poslije)
    if prek:
        o["prekinuto"] = [f"m{m}: {a} | {b}" for m, a, b in prek]
        o["razlozi"].append("prekinuta_recenica")
    vis = viseci_nastavci(ref, words, prije, poslije)
    if vis:
        # M16.2e: druga rečenica FLEURS retka bez prve („Nalazi se na otoku…" bez „Apia je glavni grad…")
        o["viseci"] = [f"m{m}: {t}" for m, t in vis]
        o["razlozi"].append("viseci_nastavak")
    vazno, nebitno = set(cmd.get("vazno") or ()), set(cmd.get("nebitno") or ())
    for u in uz:
        a, b = _udio(u, prije), _udio(u, poslije)
        if u["misao"] in vazno and (u["uloga"] == "zadrzi" or a > 0.5):
            o["cilj_ostalo"].append(round(b, 3))
            if a - b > GUBITAK_DO:
                o["razlozi"].append("vazno_van")
        if u["misao"] in nebitno and a > 0.5:
            o["drugi_ostalo"] = max(o["drugi_ostalo"], round(b, 3))
            if b > IZBACENO_DO:
                o["razlozi"].append("nebitno_ostalo")
        if a <= IZBACENO_DO < b:
            o["vraceno_pokusaja"] += 1
    if o["vraceno_pokusaja"]:
        o["razlozi"].append("vracen_pokusaj")
    prvi = min((u for u in uz if _udio(u, prije) > 0.5), key=lambda u: u["s"], default=None)
    o["hook"] = bool(prvi) and _udio(prvi, prije) - _udio(prvi, poslije) <= GUBITAK_DO
    o["ostalo_misli"] = sorted({u["misao"] for u in uz if _udio(u, poslije) > 0.5})
    o["razlozi"] = sorted(set(o["razlozi"]))
    o["pogodjeno"] = not o["razlozi"]
    return o


def ocijeni(ref, cmd, prije, poslije):
    """prije/poslije: rasponi zadržanog izvornog videa. → dict s pogođeno i razlogom."""
    cilj = set(cmd["misli"])
    slobodno = set(cmd.get("slobodno") or ())  # M16.1b1: oba čitanja razumna — ne broji se ni kao cilj ni kao susjed
    uloga = cmd.get("uloga")  # M16.1b2: „makni PRVI put" — cilj je samo to uzimanje ciljne misli
    zad = [u for u in ref["uzimanja"] if u["uloga"] == "zadrzi" and u["misao"] not in slobodno]
    # M16.1b2: pokušaj koji plan.py nije prepoznao ostaje u videu — Marko ga vidi kao misao (i drugi put): za
    # „makni" mora otići s ciljem, kao susjed ne smije biti okrnjen, za „zadrži samo …" mora otići
    u_videu = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj" and u["misao"] not in slobodno
               and _udio(u, prije) > 0.5]
    pok = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj" and u not in u_videu]
    o = {"cilj_ostalo": [], "drugi_gubitak": 0.0, "drugi_ostalo": 0.0, "vraceno_pokusaja": 0, "razlozi": []}
    for u in zad + u_videu:
        a, b = _udio(u, prije), _udio(u, poslije)
        if cmd["naredba"] == "zadrzi":
            je_cilj = u["misao"] in cilj and u["uloga"] == (uloga or "zadrzi")
        else:
            je_cilj = u["misao"] in cilj and (uloga is None or u["uloga"] == uloga)
        if je_cilj:
            o["cilj_ostalo"].append(round(b, 3))
            if cmd["naredba"] == "makni" and b > IZBACENO_DO:
                o["razlozi"].append("cilj_ostao")
            if cmd["naredba"] == "zadrzi" and a - b > GUBITAK_DO:
                o["razlozi"].append("cilj_okrnjen")
        elif cmd["naredba"] == "makni":
            o["drugi_gubitak"] = max(o["drugi_gubitak"], round(a - b, 3))
            if a - b > GUBITAK_DO:
                o["razlozi"].append("susjed_okrnjen")
        else:
            o["drugi_ostalo"] = max(o["drugi_ostalo"], round(b, 3))
            if b > IZBACENO_DO:
                o["razlozi"].append("drugo_ostalo")
    for u in pok:
        if _udio(u, prije) <= IZBACENO_DO < _udio(u, poslije):
            o["vraceno_pokusaja"] += 1
    if o["vraceno_pokusaja"]:
        o["razlozi"].append("vracen_pokusaj")
    o["razlozi"] = sorted(set(o["razlozi"]))
    o["pogodjeno"] = not o["razlozi"]
    return o


def mjeri_rad(rad, po_vrsti=2, ispis=print):
    rad = Path(rad)
    proj = rad / "projekt"
    ref = json.loads((rad / "referenca.json").read_text(encoding="utf-8"))
    words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
    if not (proj / "project.json").exists():  # projekt iz mjerenja nije prošao prepare.py (samo zvuk)
        (proj / "project.json").write_text(json.dumps({"format": "9:16", "width": 1080, "height": 1920, "fps": mp.FPS,
                                                       "duration": ref["trajanje"], "clips": []}), encoding="utf-8")
    izvorni = (proj / "edit.json").read_bytes()
    edit = json.loads(izvorni)
    prije = mp.zadrzani_rasponi(words, edit, ref["trajanje"])
    rezultati = []
    try:
        for cmd in naredbe(ref, po_vrsti):
            r = dict(cmd, opis=VRSTE[cmd["vrsta"]][2])
            idx = ciljne_rijeci(ref, words, prije, cmd["misli"])
            r["referenca"] = " ".join(u["t"] for u in _uzimanja(ref, cmd["misli"]))
            if not idx:
                r.update(pogodjeno=False, razlozi=["bez_rijeci"])
                rezultati.append(r)
                continue
            od, do, cijele = citati(cmd, words, idx)
            pj = json.loads((proj / "project.json").read_text(encoding="utf-8"))
            prvi = idx[0] if not cijele else idx[max(0, len(idx) // 2 - SREDINA // 2)]
            n, _ = pojava(words, edit, od, do, prvi, pj, cmd["naredba"])
            argv = [cmd["naredba"], "--od", od] + (["--do", do] if do else []) + \
                   (["--pojava", str(n)] if n else []) + (["--cijele-recenice"] if cijele else [])
            r.update(od=od, do=do, pojava=n, cijele=cijele)
            (proj / "edit.json").write_bytes(izvorni)
            kod, izlaz = _uredi(proj, argv)
            r["napomene"] = [x.strip() for x in izlaz.splitlines() if "napomena" in x]
            if kod:
                r.update(pogodjeno=False, razlozi=["greska"], greska=izlaz.strip().splitlines()[-3:])
            else:
                novi = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
                poslije = mp.zadrzani_rasponi(words, novi, ref["trajanje"])
                r.update(ocijeni(ref, cmd, prije, poslije))
            rezultati.append(r)
    finally:
        (proj / "edit.json").write_bytes(izvorni)
        for p in proj.glob("povijest*"):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
    rez = {"ime": rad.name, "naredbi": len(rezultati), "pogodjeno": sum(r["pogodjeno"] for r in rezultati),
           "naredbe": rezultati}
    (rad / "naredbe_mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    ispis(f"{rad.name}: pogođeno {rez['pogodjeno']} / {rez['naredbi']}", flush=True)
    return rez


# --- tablica ------------------------------------------------------------------------------------------------

def _pc(a, b):
    return f"{100 * a / b:.0f} %" if b else "—"


def tablica(zapisi, primjera=12):
    sve = [r for z in zapisi for r in z["naredbe"]]
    n, ok = len(sve), sum(r["pogodjeno"] for r in sve)
    red = [f"### Naredbe po sadržaju na pravom govoru (M10.2a): pogođeno **{ok} / {n} ({_pc(ok, n)})** "
           f"{'✅' if n and ok / n >= CILJ else '❌'} (cilj ≥ {CILJ:.0%})", "",
           "| vrsta | naredbi | pogođeno | trebao --pojava | razlozi promašaja |", "|---|---|---|---|---|"]
    for v, (_, _, opis) in VRSTE.items():
        rs = [r for r in sve if r["vrsta"] == v]
        if not rs:
            continue
        raz = {}
        for r in rs:
            for x in r.get("razlozi") or []:
                raz[x] = raz.get(x, 0) + 1
        red.append(f"| {opis} | {len(rs)} | {sum(r['pogodjeno'] for r in rs)} ({_pc(sum(r['pogodjeno'] for r in rs), len(rs))}) "
                   f"| {sum(bool(r.get('pojava')) for r in rs)} | {', '.join(f'{k} {v}' for k, v in sorted(raz.items())) or '—'} |")
    red += ["", "| reel | naredbi | pogođeno |", "|---|---|---|"]
    red += [f"| {z['ime']} | {z['naredbi']} | {z['pogodjeno']} |" for z in zapisi]
    mis = [(z["ime"], r) for z in zapisi for r in z["naredbe"] if not r["pogodjeno"]]
    if mis:
        red += ["", "Promašaji:", ""]
        for ime, r in mis[:primjera]:
            red.append(f"- {ime} {r['vrsta']} misli {r['misli']}: {', '.join(r.get('razlozi') or [])} — "
                       f"--od „{r.get('od')}“" + (f" --do „{r['do']}“" if r.get("do") else "")
                       + (f" --pojava {r['pojava']}" if r.get("pojava") else "")
                       + (" --cijele-recenice" if r.get("cijele") else "")
                       + f"; cilj ostalo {r.get('cilj_ostalo')}, drugima izgubljeno do {r.get('drugi_gubitak')}, "
                         f"drugima ostalo do {r.get('drugi_ostalo')}, vraćeno pokušaja {r.get('vraceno_pokusaja')}"
                       + (f"; greška: {' / '.join(r['greska'])}" if r.get("greska") else "")
                       + (f"; {' / '.join(r['napomene'])}" if r.get("napomene") else ""))
            red.append(f"  - referenca: {r.get('referenca', '')[:160]}")
    return "\n".join(red)


# --- M16.1a: pravi Claude na naredbama Markovim riječima -----------------------------------------------------
#
# „Savršeni čitatelj" gore zna ciljne misli i citira ih. Ovdje zaseban Claude (agent) dobije samo kopiju skilla,
# projekte (transcript.txt, edit.json …) i Markove naredbe običnim riječima (tests/fixtures/naredbe/
# naredbe_marko.json: tema, parafraza, dvije susjedne misli, „zadrži samo …", „zadnja rečenica", dvije odvojene
# misli) — bez reference. Sve što radi, radi pravim uredi.py. Ocjena je ista kao gore (po zvuku, render.build_cuts).
#
#   python tests/mjerenje_naredbi.py agent  PAKET NAREDBE MAPA     → MAPA/skill, MAPA/nNN/ (projekti), MAPA/ZADATAK.md
#   python tests/mjerenje_naredbi.py spremi MAPA --izlaz DAT.json.gz   edit.json svake mape (+ ODGOVORI.md)
#   python tests/mjerenje_naredbi.py ocijeni PAKET NAREDBE ime=DAT.json.gz [...] [--json IZLAZ]

ZADATAK = """# Zadatak

You are Claude, helping Marko edit his videos (reels, podcast episodes, longer videos) with the Shofe skill. The skill is in `skill/` — read
`skill/SKILL.md` first (at least "Commands by content", "Commands by time in the finished video", "Shorten to N seconds"
and "Revisions").

Every folder listed below is a separate, independent Shofe project (`shofe_projekt`) of a video that was already
edited once (plan.py ran, `transcript.txt` and `edit.json` exist). There is no video file in these copies, so do
not run render.py, plan.py, transcribe.py or analyze.py; use `skill/scripts/uredi.py` (and its `trazi`/`popis`/
`--proba` if you want). Marko watched the video as it is now and said the sentence below about that folder. Carry
it out exactly as you would for him, with the skill's tools. Do not ask questions: if something is ambiguous,
take the most reasonable reading and say so in your answer. Each folder is on its own — a command in one folder
says nothing about another. Run the tools from this folder (the one with this file), e.g.
`python skill/scripts/uredi.py n01 makni …`.

When you are done with all folders, write `ODGOVORI.md`: one line per folder — what you did and the
one-line answer you would give Marko.

## Naredbe

{naredbe}
"""


def _naredbe_dat(naredbe):
    return json.loads(Path(naredbe).read_text(encoding="utf-8"))["naredbe"]


def je_paket_govora(paket):
    """Paket iz isjecci.yml (VoxPopuli, `referenca.govori`) umjesto pokusaji.yml (FLEURS reelovi)?"""
    import gzip
    data = json.loads(gzip.decompress(Path(paket).read_bytes()).decode("utf-8"))
    return any("govori" in (d.get("referenca") or {}) for d in data.values())


def referenca_govora(ref, words):
    """M16.1b1: referenca VoxPopuli snimke (govori → rečenice, vremena samo po snimkama) → oblik reference
    reelova: `recenice` [{misao, t, govor}] i `uzimanja` [{misao, uloga: zadrzi, s, e}]. Vrijeme rečenice = od
    prve do zadnje riječi transkripta poravnate na nju (mjerenje_isjecaka.poravnaj); neporavnate riječi između
    dvije poravnate iste rečenice pripadaju njoj. Rečenica bez ijedne poravnate riječi nema uzimanja."""
    import mjerenje_isjecaka as mi
    rr = mi.ref_rijeci(ref)
    mapa = mi.poravnaj(words, rr)
    raspon = {}
    for i, j in enumerate(mapa):
        if j is None:
            continue
        rec = rr[j]["rec"]
        a, b = raspon.get(rec, (i, i))
        raspon[rec] = (min(a, i), max(b, i))
    recenice, uzimanja = [], []
    for k, r in enumerate(ref["recenice"]):
        recenice.append({"misao": k, "t": r["t"], "govor": r["govor"]})
        if k in raspon:
            a, b = raspon[k]
            uzimanja.append({"misao": k, "uloga": "zadrzi", "s": round(words[a]["s"], 3),
                             "e": round(words[b]["e"], 3), "rijeci": [a, b]})
    out = dict(ref)
    out.update(recenice=recenice, uzimanja=uzimanja, izvorne_recenice=ref["recenice"])
    return out


def _radovi_govora(paket, rad):
    """Paket VoxPopuli (isjecci.yml) → rad/<ime>/{referenca.json (oblik reelova), projekt/} s planom."""
    import mjerenje_isjecaka as mi
    tisina = (lambda *a, **k: None)
    out = {}
    for r in mi.uvoz(paket, rad):
        proj = r / "projekt"
        ref = json.loads((r / "referenca.json").read_text(encoding="utf-8"))
        words = json.loads((proj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        (r / "referenca.json").write_text(json.dumps(referenca_govora(ref, words), ensure_ascii=False),
                                          encoding="utf-8")
        mp.planiraj(proj, tisina)
        if not (proj / "project.json").exists():
            (proj / "project.json").write_text(json.dumps({"format": "16:9", "width": 1920, "height": 1080,
                                                           "fps": mp.FPS, "duration": ref["trajanje"],
                                                           "clips": []}), encoding="utf-8")
        out[r.name] = r
    return out


def kratko_ime(paket):
    """tests/fixtures/naredbe/paket_pokusaji175.json.gz → pokusaji175"""
    ime = Path(paket).name.split(".")[0]
    return ime[len("paket_"):] if ime.startswith("paket_") else ime


def _radovi(paket, rad):
    """Paket → rad/<reel>/{referenca.json, projekt/} s planom (isto kao pokusaji.yml nakon transkripcije).
    M16.2a: više paketa odvojenih zarezom (ili lista) → rad/<kratko ime>/<reel>, ključ „<kratko ime>:<reel>"."""
    if isinstance(paket, (list, tuple)) or "," in str(paket):
        paketi = list(paket) if isinstance(paket, (list, tuple)) else str(paket).split(",")
        if len(paketi) > 1:
            out = {}
            for pk in paketi:
                k = kratko_ime(pk)
                for ime, r in _radovi(pk, Path(rad) / k).items():
                    out[f"{k}:{ime}"] = r
            return out
        paket = paketi[0]
    rad = Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    if je_paket_govora(paket):
        return _radovi_govora(paket, rad)
    tisina = (lambda *a, **k: None)
    out = {}
    for r in mp.uvoz(paket, rad):
        mp.planiraj(r / "projekt", tisina)
        proj = r / "projekt"
        if not (proj / "project.json").exists():
            ref = json.loads((r / "referenca.json").read_text(encoding="utf-8"))
            (proj / "project.json").write_text(json.dumps({"format": "9:16", "width": 1080, "height": 1920,
                                                           "fps": mp.FPS, "duration": ref["trajanje"], "clips": []}),
                                               encoding="utf-8")
        out[r.name] = r
    return out


def pripremi_agenta(paket, naredbe, mapa, rad=None):
    """Mapa za zasebnog Claudea: kopija skilla, jedna mapa projekta po naredbi, ZADATAK.md. Referenca ostaje u
    `rad` (zadano: MAPA + „_rad"), izvan mape koju agent vidi."""
    mapa = Path(mapa)
    if mapa.exists():
        shutil.rmtree(mapa)
    mapa.mkdir(parents=True)
    rad = Path(rad or str(mapa) + "_rad")
    radovi = _radovi(paket, rad)
    zapisi_prije(radovi, rad)
    shutil.copytree(ROOT / "shofe-montaza", mapa / "skill",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    popis = []
    for n in _naredbe_dat(naredbe):
        proj = radovi[n["reel"]] / "projekt"
        cilj = mapa / n["id"]
        cilj.mkdir()
        for ime in ("transcript.json", "transcript.txt", "edit.json", "project.json"):
            shutil.copy2(proj / ime, cilj / ime)
        popis.append(f"- `{n['id']}/`: „{n['tekst']}“")
    (mapa / "ZADATAK.md").write_text(ZADATAK.format(naredbe="\n".join(popis)), encoding="utf-8")
    return mapa


PRIJE = "plan_prije.json"


def zapisi_prije(radovi, rad):
    """M16.1c: edit.json svakog reela kakav je agent dobio (plan.py te verzije) → rad/plan_prije.json; `spremi` ga
    stavi uz agenta, pa ocjena ostaje ista i kad se plan.py kasnije promijeni."""
    prije = {k: json.loads((r / "projekt" / "edit.json").read_text(encoding="utf-8")) for k, r in radovi.items()}
    (Path(rad) / PRIJE).write_text(json.dumps(prije, ensure_ascii=False), encoding="utf-8")
    return prije


def spremi_agenta(mapa, izlaz, rad=None):
    """edit.json svake mape nakon agenta (+ ODGOVORI.md, + `prije` = početni plan iz `rad`, zadano MAPA_rad) → gzip
    JSON za ponovljivu ocjenu bez Claudea."""
    import gzip
    mapa = Path(mapa)
    out = {"mape": {}, "odgovori": ""}
    prije = Path(rad or str(mapa) + "_rad") / PRIJE
    if prije.exists():
        out["prije"] = json.loads(prije.read_text(encoding="utf-8"))
    for d in sorted(p for p in mapa.iterdir() if p.is_dir() and re.fullmatch(r"[nvrps]\d+", p.name)):
        e = d / "edit.json"
        if e.exists():
            out["mape"][d.name] = json.loads(e.read_text(encoding="utf-8"))
    if (mapa / "ODGOVORI.md").exists():
        out["odgovori"] = (mapa / "ODGOVORI.md").read_text(encoding="utf-8")
    Path(izlaz).parent.mkdir(parents=True, exist_ok=True)
    Path(izlaz).write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode("utf-8"), 9))
    return out


def ucitaj_spremljeno(dat):
    import gzip
    return json.loads(gzip.decompress(Path(dat).read_bytes()).decode("utf-8"))


def ocijeni_agenta(radovi, naredbe, spremljeno, strogo=False):
    """→ [{id, reel, vrsta, tekst, misli, pogodjeno, razlozi, …}] za jednog agenta. „Prije" je plan koji je agent
    dobio (`prije` u spremljenom, M16.1c), a bez njega plan.py ove verzije."""
    out = []
    for n in naredbe:
        r = radovi[n["reel"]]
        ref = json.loads((r / "referenca.json").read_text(encoding="utf-8"))
        words = json.loads((r / "projekt" / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        prije_edit = (spremljeno.get("prije") or {}).get(n["reel"]) \
            or json.loads((r / "projekt" / "edit.json").read_text(encoding="utf-8"))
        prije = mp.zadrzani_rasponi(words, prije_edit, ref["trajanje"])
        z = dict(n)
        novi = (spremljeno.get("mape") or {}).get(n["id"])
        if novi is None:
            z.update(pogodjeno=False, razlozi=["nema_mape"])
        elif novi == prije_edit and not n.get("bez_promjene") and n["naredba"] != "skrati":
            z.update(pogodjeno=False, razlozi=["nepromijenjeno"])
        elif n["naredba"] == "skrati":
            pj = json.loads((r / "projekt" / "project.json").read_text(encoding="utf-8"))
            z.update(ocijeni_skrati(ref, n, words, prije_edit, novi, pj))
            z["naredbe_alata"] = [x.get("naredba") for x in novi.get("izrezi") or [] if x.get("naredba")]
        elif n["naredba"] == "uzmi":
            # M16.2a: `bez_promjene` = traženo uzimanje već je u videu (ispravno je ništa ne mijenjati i reći to)
            poslije = mp.zadrzani_rasponi(words, novi, ref["trajanje"])
            z.update(ocijeni_uzmi(ref, {"misli": n["misli"], "uzmi": n["uzmi"],
                                        "slobodno": [] if strogo else n.get("slobodno")}, prije, poslije, words))
            z["naredbe_alata"] = [x.get("naredba") for x in novi.get("izrezi") or [] if x.get("naredba")]
        else:
            poslije = mp.zadrzani_rasponi(words, novi, ref["trajanje"])
            z.update(ocijeni(ref, {"naredba": n["naredba"], "misli": n["misli"], "uloga": n.get("uloga"),
                                   "slobodno": [] if strogo else n.get("slobodno")}, prije, poslije))
            z["naredbe_alata"] = [x.get("naredba") for x in novi.get("izrezi") or [] if x.get("naredba")]
        out.append(z)
    return out


def _skupine(misli):
    """[3, 4, 5, 9, 10] → [[3, 4, 5], [9, 10]] (uzastopne misli zajedno)."""
    out = []
    for m in sorted(misli):
        if out and m == out[-1][-1] + 1:
            out[-1].append(m)
        else:
            out.append([m])
    return out


def savrseni_citatelj(radovi, naredbe, mapa, samo_alat=False):
    """Provjera skupa naredbi (prije agenata): „savršeni čitatelj" zna ciljne misli iz reference i svaku skupinu
    uzastopnih misli izvrši jednim `uredi.py makni|zadrzi --od … --do …` (citat iz transkripta kao u M10.2a).
    → isti oblik kao `spremi_agenta` ({mape: {id: edit.json}}), pa ga ocijeni `ocijeni_agenta`. Kad to ne
    pogodi, problem je u skupu naredbi ili alatu, ne u Claudeovu razumijevanju."""
    mapa = Path(mapa)
    out = {"mape": {}, "odgovori": "savršeni čitatelj"}
    for n in naredbe:
        r = radovi[n["reel"]]
        ref = json.loads((r / "referenca.json").read_text(encoding="utf-8"))
        cilj = mapa / n["id"]
        if cilj.exists():
            shutil.rmtree(cilj)
        shutil.copytree(r / "projekt", cilj, ignore=shutil.ignore_patterns("povijest*"))
        words = json.loads((cilj / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        pj = json.loads((cilj / "project.json").read_text(encoding="utf-8"))
        if n["naredba"] == "skrati":
            _savrseni_skrati(cilj, ref, words, n, samo_alat)
            out["mape"][n["id"]] = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
            continue
        if n["naredba"] == "uzmi":
            _savrseni_uzmi(cilj, ref, words, n)
            out["mape"][n["id"]] = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
            continue
        uloge = [n.get("uloga") or "zadrzi"]
        if n["naredba"] == "makni" and not n.get("uloga"):
            uloge.append("pokusaj")  # i kopija koju plan.py nije prepoznao (ako je u videu)
        for sk, ul in [(s, ul) for ul in uloge
                       for s in (_skupine(n["misli"]) if n["naredba"] == "makni" else [sorted(n["misli"])])]:
            edit = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
            prije = mp.zadrzani_rasponi(words, edit, ref["trajanje"])
            idx = ciljne_rijeci(ref, words, prije, sk, ul)
            if not idx:
                continue
            od, do, _ = citati({"vrsta": "makni_dio"}, words, idx)
            pojava_n, _ = pojava(words, edit, od, do, idx[0], pj, n["naredba"])
            kod, izlaz = _uredi(cilj, [n["naredba"], "--od", od] + (["--do", do] if do else [])
                                + (["--pojava", str(pojava_n)] if pojava_n else []))
            if kod:
                print(f"{n['id']}: greška uredi.py: {izlaz.strip().splitlines()[-1:]}", flush=True)
        out["mape"][n["id"]] = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
    return out


def _savrseni_skrati(cilj, ref, words, n, samo_alat=False):
    """M16.2b savršeni čitatelj za „skrati": `skrati N` (ili `za X`) + `--obavezno` citat svake misli iz `vazno` i
    `--nebitno` iz `nebitno` (prvih 6 riječi misli u videu), bez ocjena. `samo_alat`: samo `skrati N` — što alat
    napravi sam, bez ikakvog razumijevanja (osnovica)."""
    argv = ["skrati"] + (["za", f"{n['za']:g}"] if n.get("za") else [f"{n['n']:g}"])
    if not samo_alat:
        edit = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
        prije = mp.zadrzani_rasponi(words, edit, ref["trajanje"])
        for opt, ms in (("--obavezno", n.get("vazno")), ("--nebitno", n.get("nebitno"))):
            for m in ms or ():
                # citat početka svake whisperove rečenice misli (FLEURS redak zna biti dvije: „… u Čilevu. Poznato
                # je kao …") — kao Claude koji u popisu `--proba` vidi dvije misli
                import sadrzaj
                dijelovi, cur = [], []
                for i in ciljne_rijeci(ref, words, prije, [m]):
                    cur.append(i)
                    if sadrzaj.kraj_recenice(words, i):
                        dijelovi.append(cur)
                        cur = []
                dijelovi += [cur] if cur else []
                for d in dijelovi:
                    if len(d) >= 2 or len(dijelovi) == 1:
                        argv += [opt, _citat(words, d[:6])]
        # M16.2e: savršeni čitatelj zna i koje su rečenice jedan FLEURS redak (druga se odnosi na prvu: „Apia je
        # glavni grad Samoe. Nalazi se na otoku Upolu…") → `--nastavak` za svaku misao `--proba` popisa koja
        # počinje unutar retka, kao Claude koji pročita popis
        nast = nastavci_reference(ref, words, edit, json.loads((cilj / "project.json").read_text(encoding="utf-8")))
        if nast:
            argv += ["--nastavak", ",".join(map(str, nast))]
    kod, izlaz = _uredi(cilj, argv)
    if kod:
        print(f"{n['id']}: greška uredi.py skrati: {izlaz.strip().splitlines()[-1:]}", flush=True)


def misli_videa(words, edit, pj):
    """Misli `skrati --proba` za video kakav je (isti brojevi kao u popisu)."""
    import skrati as sk
    import uredi
    tl = uredi.timeline(words, edit, pj)[0]
    return sk.build_thoughts(words, sorted(w["i"] for w in tl), 0.0)[0]


def recenice_uzimanja(words, u):
    """Riječi uzimanja reference podijeljene na rečenice (`_kraj_strogo`) → [[indeksi]]."""
    idx = sorted(_rijeci_u_uzimanju(words, u))
    out, cur = [], []
    for a, b in zip(idx, idx[1:] + [None]):
        cur.append(a)
        if b is None or _kraj_strogo(words, a, b):
            out.append(cur)
            cur = []
    return out


def nastavci_reference(ref, words, edit, pj):
    """M16.2e: brojevi misli videa koje počinju unutar FLEURS retka iza njegove prve rečenice (retci od više
    rečenica su uzastopne rečenice istog članka) → za `skrati --nastavak`."""
    misli = misli_videa(words, edit, pj)
    gdje = {i: m.n for m in misli for i in m.idx}
    out = set()
    for u in ref["uzimanja"]:
        if u["uloga"] != "zadrzi":
            continue
        brojevi = [gdje.get(i) for i in sorted(_rijeci_u_uzimanju(words, u))]
        brojevi = [b for b in brojevi if b]
        if brojevi:
            out |= {b for b in brojevi if b > brojevi[0]}
    return sorted(out)


def viseci_nastavci(ref, words, prije, poslije):
    """M16.2e: FLEURS redak od više rečenica kojem je prva rečenica izbačena, a neka kasnija ostala („Nalazi se
    na otoku Upolu…" bez „Apia je glavni grad Samoe.") → [(misao, početak viseće rečenice)]. Rečenica je u videu
    kad je u njemu barem pola njezinih riječi; gleda se samo redak čija je prva rečenica bila u videu."""
    vp, vn = set(_u_videu(words, prije)), set(_u_videu(words, poslije))
    out = []
    for u in ref["uzimanja"]:
        if u["uloga"] != "zadrzi":
            continue
        rs = recenice_uzimanja(words, u)
        if len(rs) < 2:
            continue
        def ud(r, v):
            return sum(i in v for i in r) / len(r)
        if ud(rs[0], vp) < 0.5 or ud(rs[0], vn) >= 0.5:
            continue
        ostale = [r for r in rs[1:] if ud(r, vn) >= 0.5 and ud(r, vp) >= 0.5]
        if ostale:
            out.append((u["misao"], " ".join(words[i]["w"] for i in ostale[0][:5])))
    return out


def _savrseni_uzmi(cilj, ref, words, n):
    """Savršeni čitatelj za „uzmi": `dodaj --rijeci` traženog uzimanja (ako nije u videu), pa `makni --rijeci` svih
    drugih uzimanja te misli koja su u videu."""
    def u_videu():
        edit = json.loads((cilj / "edit.json").read_text(encoding="utf-8"))
        return set(_u_videu(words, mp.zadrzani_rasponi(words, edit, ref["trajanje"])))
    for m, k in zip(n["misli"], _uzmi_lista(n)):
        takes = uzimanja_misli(ref, m)
        t = takes[k - 1]
        idx = _rijeci_u_uzimanju(words, t)
        if idx and sum(i in u_videu() for i in idx) < UZMI_RIJECI * len(idx):
            kod, izlaz = _uredi(cilj, ["dodaj", "--rijeci", f"{idx[0]}-{idx[-1]}"])
            if kod:
                print(f"{n['id']}: greška uredi.py dodaj: {izlaz.strip().splitlines()[-1:]}", flush=True)
        for u in takes:
            if u is t:
                continue
            vid = u_videu()
            ii = [i for i in _rijeci_u_uzimanju(words, u) if i in vid]
            if ii:
                kod, izlaz = _uredi(cilj, ["makni", "--rijeci", f"{ii[0]}-{ii[-1]}"])
                if kod:
                    print(f"{n['id']}: greška uredi.py makni: {izlaz.strip().splitlines()[-1:]}", flush=True)


def tablica_agenata(rez, primjera=20):
    """rez: {ime agenta: [ocjene]} → markdown."""
    vrste = []
    for rs in rez.values():
        for r in rs:
            if r["vrsta"] not in vrste:
                vrste.append(r["vrsta"])
    imena = list(rez)
    red = ["### Naredbe po sadržaju Markovim riječima, pravi Claude (M16.1)", "",
           "| vrsta | naredbi | " + " | ".join(imena) + " |", "|---|---|" + "---|" * len(imena)]
    for v in vrste:
        n = sum(1 for r in next(iter(rez.values())) if r["vrsta"] == v)
        red.append(f"| {v} | {n} | " + " | ".join(
            str(sum(r["pogodjeno"] for r in rs if r["vrsta"] == v)) for rs in rez.values()) + " |")
    uk = []
    for rs in rez.values():
        ok = sum(r["pogodjeno"] for r in rs)
        uk.append(f"**{ok} / {len(rs)} ({_pc(ok, len(rs))})** {'✅' if rs and ok / len(rs) >= CILJ else '❌'}")
    red.append(f"| **ukupno** | {len(next(iter(rez.values())))} | " + " | ".join(uk) + " |")
    mis = [(ime, r) for ime, rs in rez.items() for r in rs if not r["pogodjeno"]]
    if mis:
        red += ["", "Promašaji:", ""]
        for ime, r in mis[:primjera]:
            red.append(f"- {ime} {r['id']} ({r['reel']}, {r['vrsta']}, misli {r.get('misli') or r.get('vazno') or r.get('nebitno')}) „{r['tekst']}“: "
                       f"{', '.join(r.get('razlozi') or [])}; cilj ostalo {r.get('cilj_ostalo')}, drugima "
                       f"izgubljeno do {r.get('drugi_gubitak')}, drugima ostalo do {r.get('drugi_ostalo')}"
                       + (f"; trajanje {r['trajanje']} s (cilj {r['cilj']})" if "cilj" in r else "")
                       + (f"; prekinuto {r['prekinuto']}" if r.get("prekinuto") else "")
                       + (f"; alat: {' / '.join(r['naredbe_alata'])}" if r.get("naredbe_alata") else ""))
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("rad", nargs="+")
    m.add_argument("--po-vrsti", type=int, default=2)
    m.add_argument("--json")
    t = sub.add_parser("tablica")
    t.add_argument("rad", nargs="+")
    g = sub.add_parser("agent")
    g.add_argument("paket")
    g.add_argument("naredbe")
    g.add_argument("mapa")
    g.add_argument("--rad")
    s = sub.add_parser("spremi")
    s.add_argument("mapa")
    s.add_argument("--izlaz", required=True)
    s.add_argument("--rad", help="mapa reference iz `agent --rad` (zadano MAPA_rad): početni plan za ocjenu")
    o = sub.add_parser("ocijeni")
    o.add_argument("paket")
    o.add_argument("naredbe")
    o.add_argument("agenti", nargs="+", help="ime=spremljeno.json.gz")
    o.add_argument("--rad")
    o.add_argument("--json")
    o.add_argument("--strogo", action="store_true", help="bez `slobodno` (i rečenice s dva razumna čitanja broje)")
    v = sub.add_parser("savrseni", help="provjera skupa naredbi: čitatelj koji zna cilj (prije agenata)")
    v.add_argument("paket")
    v.add_argument("naredbe")
    v.add_argument("--rad")
    v.add_argument("--izlaz", help="spremi kao agent_*.json.gz")
    v.add_argument("--alat", action="store_true", help="M16.2b skrati: samo alat, bez citata (osnovica)")
    a = ap.parse_args(argv)
    if a.cmd == "savrseni":
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rad = Path(a.rad or tmp)
            radovi = _radovi(a.paket, rad / "rad")
            nar = _naredbe_dat(a.naredbe)
            sp = savrseni_citatelj(radovi, nar, rad / "savrseni", a.alat)
            if a.izlaz:
                Path(a.izlaz).write_bytes(__import__("gzip").compress(
                    json.dumps(sp, ensure_ascii=False).encode("utf-8"), 9))
            print(tablica_agenata({"savrseni": ocijeni_agenta(radovi, nar, sp)}))
        return 0
    if a.cmd == "agent":
        print(pripremi_agenta(a.paket, a.naredbe, a.mapa, a.rad))
        return 0
    if a.cmd == "spremi":
        d = spremi_agenta(a.mapa, a.izlaz, a.rad)
        print(f"{len(d['mape'])} mapa → {a.izlaz}")
        return 0
    if a.cmd == "ocijeni":
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            radovi = _radovi(a.paket, a.rad or tmp)
            nar = _naredbe_dat(a.naredbe)
            rez = {}
            for x in a.agenti:
                ime, dat = x.split("=", 1)
                rez[ime] = ocijeni_agenta(radovi, nar, ucitaj_spremljeno(dat), a.strogo)
        print(tablica_agenata(rez))
        if a.json:
            Path(a.json).write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    if a.cmd == "mjeri":
        zapisi = [mjeri_rad(r, a.po_vrsti) for r in a.rad]
    else:
        zapisi = [json.loads((Path(r) / "naredbe_mjerenje.json").read_text(encoding="utf-8")) for r in a.rad]
    print(tablica(zapisi))
    if getattr(a, "json", None):
        Path(a.json).write_text(json.dumps(zapisi, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
