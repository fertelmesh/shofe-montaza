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


def ciljne_rijeci(ref, words, rasponi, misli):
    """Riječi u videu kojima je sredina u zadržanom uzimanju ciljnih misli (ono što Claude vidi kao tu misao)."""
    u = _uzimanja(ref, misli)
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


def ocijeni(ref, cmd, prije, poslije):
    """prije/poslije: rasponi zadržanog izvornog videa. → dict s pogođeno i razlogom."""
    cilj = set(cmd["misli"])
    zad = [u for u in ref["uzimanja"] if u["uloga"] == "zadrzi"]
    pok = [u for u in ref["uzimanja"] if u["uloga"] == "pokusaj"]
    o = {"cilj_ostalo": [], "drugi_gubitak": 0.0, "drugi_ostalo": 0.0, "vraceno_pokusaja": 0, "razlozi": []}
    for u in zad:
        a, b = _udio(u, prije), _udio(u, poslije)
        if u["misao"] in cilj:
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mjeri")
    m.add_argument("rad", nargs="+")
    m.add_argument("--po-vrsti", type=int, default=2)
    m.add_argument("--json")
    t = sub.add_parser("tablica")
    t.add_argument("rad", nargs="+")
    a = ap.parse_args(argv)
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
