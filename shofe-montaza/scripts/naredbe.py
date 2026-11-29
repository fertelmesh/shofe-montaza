"""Naredbe sa Shofe stranice (M6.1c1): red čekanja koji Claude pročita.

Marko na stranici (projekt ili početna) napiše naredbu običnim riječima („makni ovaj dio", „skrati na 45 s",
„napravi isječke") — uz nju se zapamti i trenutak videa koji je gledao. Claude ih pročita kad Marko kaže
„napravi što sam napisao na stranici":

  python naredbe.py                     naredbe koje čekaju (i one koje Claude radi), najstarija prva
  python naredbe.py --sve               i gotove (zadnjih 30)
  python naredbe.py radim N3            Claude je počeo (stranica pokaže „Claude radi")
  python naredbe.py gotovo N3 "Maknuo sam 0:40–0:48, nova verzija v4."   gotovo + odgovor na stranici
  python naredbe.py dodaj "tekst" [--projekt MAPA]   (za testove; inače piše stranica)

Red je jedna datoteka u Shofeovim podacima (%LOCALAPPDATA%\\Shofe\\naredbe.json): piše je stranica, a
Claude kroz ovaj alat, pa zapis ide preko brave (naredbe.lock) i privremene datoteke.
"""
import argparse
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

from common import data_dir, fmt_time, load_json

DATOTEKA = "naredbe.json"
BRAVA = "naredbe.lock"
NAJVISE_ZNAKOVA = 1000
CUVAJ_GOTOVIH = 200          # starije gotove naredbe se brišu
STATUSI = ("ceka", "radi", "gotovo")
IME_STATUSA = {"ceka": "čeka Claudea", "radi": "Claude radi", "gotovo": "gotovo"}
ID_RE = re.compile(r"N\d{1,6}")


class Greska(Exception):
    pass


def put():
    return data_dir() / DATOTEKA


@contextlib.contextmanager
def _brava(cekaj=5.0, zastarjela=15.0):
    """Jedan pisac u isto vrijeme, i između procesa (stranica ↔ Claude). Brava starija od 15 s je ostala od
    prekinutog procesa i briše se."""
    p = data_dir() / BRAVA
    p.parent.mkdir(parents=True, exist_ok=True)
    kraj = time.monotonic() + cekaj
    while True:
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - p.stat().st_mtime > zastarjela:
                    p.unlink()
                    continue
            except OSError:
                pass
            if time.monotonic() > kraj:
                raise Greska("red naredbi je zaključan (drugi zapis traje predugo); probaj ponovno")
            time.sleep(0.05)
        except PermissionError:   # Windows: datoteka se upravo briše
            if time.monotonic() > kraj:
                raise Greska("red naredbi je zaključan; probaj ponovno")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            p.unlink()
        except OSError:
            pass


def ucitaj():
    p = put()
    try:
        d = load_json(p) if p.is_file() else {}
    except (ValueError, OSError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    ns = [n for n in d.get("naredbe") or [] if isinstance(n, dict) and isinstance(n.get("id"), str)
          and isinstance(n.get("tekst"), str) and n.get("status") in STATUSI]
    najveci = max([int(n["id"][1:]) for n in ns if ID_RE.fullmatch(n["id"])] + [0])
    sljedeci = d.get("sljedeci") if isinstance(d.get("sljedeci"), int) else 1
    return {"sljedeci": max(sljedeci, najveci + 1), "naredbe": ns}


def _spremi(d):
    p = put()
    p.parent.mkdir(parents=True, exist_ok=True)
    gotove = [n for n in d["naredbe"] if n["status"] == "gotovo"]
    if len(gotove) > CUVAJ_GOTOVIH:
        makni = {id(n) for n in sorted(gotove, key=lambda n: n.get("odgovoreno") or n.get("vrijeme") or "")
                 [:len(gotove) - CUVAJ_GOTOVIH]}
        d["naredbe"] = [n for n in d["naredbe"] if id(n) not in makni]
    tmp = p.with_name(p.name + ".novo")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    for i in range(10):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:   # antivirus / OneDrive na trenutak drži datoteku
            time.sleep(0.1 * (i + 1))
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.unlink(missing_ok=True)


def _sad():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _norm_proj(projekt):
    if not projekt:
        return None
    try:
        return str(Path(projekt).resolve())
    except OSError:
        return str(Path(projekt).absolute())


def _isti(a, b):
    return os.path.normcase(a or "") == os.path.normcase(b or "")


def ocisti_kontekst(k):
    """Što je Marko gledao kad je pisao: {video, vrijeme, verzija, isjecak} — samo poznata polja, provjerena."""
    if not isinstance(k, dict):
        return {}
    out = {}
    v = k.get("video")
    if isinstance(v, str) and 0 < len(v) <= 200 and ".." not in v and not v.startswith(("/", "\\")) and ":" not in v:
        out["video"] = v
        m = re.fullmatch(r"reel_v(\d+)(?:_pregled)?\.mp4", Path(v).name)
        if m and "/" not in v:
            out["verzija"] = int(m.group(1))
    t = k.get("vrijeme")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 1e6 and "video" in out:
        out["vrijeme"] = round(float(t), 2)
    c = k.get("isjecak")
    if isinstance(c, str) and re.fullmatch(r"[\w-]{1,20}", c):
        out["isjecak"] = c
    return out


def dodaj(tekst, projekt=None, kontekst=None):
    tekst = (tekst or "").strip()
    if not tekst:
        raise Greska("naredba je prazna")
    if len(tekst) > NAJVISE_ZNAKOVA:
        raise Greska(f"naredba je preduga (najviše {NAJVISE_ZNAKOVA} znakova)")
    proj = _norm_proj(projekt)
    with _brava():
        d = ucitaj()
        n = {"id": f"N{d['sljedeci']}", "tekst": tekst, "projekt": proj,
             "naziv": Path(proj).name if proj else "", "vrijeme": _sad(), "status": "ceka",
             "kontekst": ocisti_kontekst(kontekst)}
        d["sljedeci"] += 1
        d["naredbe"].append(n)
        _spremi(d)
    return n


def _nadi(d, nid):
    nid = (nid or "").strip().upper()
    for n in d["naredbe"]:
        if n["id"] == nid:
            return n
    raise Greska(f"nema naredbe {nid}")


def povuci(nid, projekt=None):
    """Marko povuče naredbu koju Claude još nije počeo (status „ceka")."""
    with _brava():
        d = ucitaj()
        n = _nadi(d, nid)
        if projekt is not None and not _isti(n.get("projekt"), _norm_proj(projekt)):
            raise Greska(f"naredba {n['id']} nije za ovaj projekt")
        if n["status"] != "ceka":
            raise Greska(f"naredbu {n['id']} Claude je već {'počeo' if n['status'] == 'radi' else 'napravio'}")
        d["naredbe"].remove(n)
        _spremi(d)
    return n


def oznaci(nid, status, odgovor=None):
    """Claude: „radi" (počeo) ili „gotovo" (+ kratak odgovor za stranicu)."""
    if status not in STATUSI:
        raise Greska(f"nepoznat status {status}")
    with _brava():
        d = ucitaj()
        n = _nadi(d, nid)
        n["status"] = status
        if status == "radi":
            n["pocetak"] = _sad()
        if odgovor is not None:
            n["odgovor"] = odgovor.strip()[:NAJVISE_ZNAKOVA]
        if status == "gotovo":
            n["odgovoreno"] = _sad()
        _spremi(d)
    return n


def popis(projekt=None, sve=False, samo_projekt=False):
    """Naredbe: otvorene (najstarija prva), sa sve=True i gotove. projekt = samo za tu mapu;
    samo_projekt=True s projekt=None = samo naredbe bez projekta."""
    ns = ucitaj()["naredbe"]
    if projekt is not None:
        pr = _norm_proj(projekt)
        ns = [n for n in ns if _isti(n.get("projekt"), pr)]
    elif samo_projekt:
        ns = [n for n in ns if not n.get("projekt")]
    if not sve:
        ns = [n for n in ns if n["status"] != "gotovo"]
    return sorted(ns, key=lambda n: (n.get("vrijeme") or "", int(n["id"][1:]) if ID_RE.fullmatch(n["id"]) else 0))


def opis_konteksta(n):
    k = n.get("kontekst") or {}
    if not k.get("video"):
        return ""
    s = k["video"]
    if "vrijeme" in k:
        t = k["vrijeme"]
        s += f" na {fmt_time(t)}"
        if k.get("verzija"):
            s += f" (vrijeme gotovog videa v{k['verzija']})"
        elif k["video"] == "source.mp4":
            s += " (vrijeme izvorne snimke)"
    if k.get("isjecak"):
        s += f", svirao je isječak {k['isjecak']}"
    return s


def ispis(ns, prazno="Nema naredbi sa stranice koje čekaju."):
    if not ns:
        print(prazno)
        return
    for n in ns:
        gdje = n.get("projekt") or "(bez projekta)"
        print(f"{n['id']}  [{IME_STATUSA[n['status']]}]  {n.get('vrijeme', '').replace('T', ' ')}  projekt: {gdje}")
        print(f"    „{n['tekst']}”")
        k = opis_konteksta(n)
        if k:
            print(f"    gledao: {k}")
        if n.get("odgovor"):
            print(f"    odgovor: {n['odgovor']}")


def main():
    ap = argparse.ArgumentParser(description="Naredbe sa Shofe stranice")
    ap.add_argument("radnja", nargs="?", choices=["popis", "radim", "gotovo", "dodaj", "povuci"], default="popis")
    ap.add_argument("argumenti", nargs="*")
    ap.add_argument("--sve", action="store_true", help="i gotove naredbe")
    ap.add_argument("--projekt", default=None, help="samo naredbe za ovaj projekt (ili projekt nove naredbe)")
    a = ap.parse_args()
    try:
        if a.radnja == "popis":
            ns = popis(a.projekt, sve=a.sve)
            if a.sve:
                ns = [n for n in ns if n["status"] != "gotovo"] + [n for n in ns if n["status"] == "gotovo"][-30:]
            ispis(ns)
            otv = [n for n in ns if n["status"] != "gotovo"]
            if otv:
                print(f"\nOtvoreno: {len(otv)}. Za svaku: `naredbe.py radim N…`, napravi, pa "
                      f"`naredbe.py gotovo N… \"kratak odgovor\"`.")
            return 0
        if a.radnja == "dodaj":
            if not a.argumenti:
                raise Greska("napiši tekst naredbe")
            n = dodaj(" ".join(a.argumenti), a.projekt)
            print(f"Dodano: {n['id']}")
            return 0
        if not a.argumenti:
            raise Greska("napiši broj naredbe, npr. N3")
        nid = a.argumenti[0]
        if a.radnja == "radim":
            n = oznaci(nid, "radi")
            print(f"{n['id']}: Claude radi — „{n['tekst']}”")
        elif a.radnja == "gotovo":
            odg = " ".join(a.argumenti[1:]) or None
            n = oznaci(nid, "gotovo", odg)
            print(f"{n['id']}: gotovo" + (f" — {n['odgovor']}" if n.get("odgovor") else ""))
        elif a.radnja == "povuci":
            n = povuci(nid)
            print(f"{n['id']}: povučeno")
        return 0
    except Greska as e:
        print(f"GREŠKA: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
