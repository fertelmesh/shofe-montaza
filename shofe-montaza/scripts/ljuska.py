"""Naredbe iste u bashu, Windows PowerShellu 5.1 i PowerShellu 7 (M27.1).

Claude Code na Windowsu bez Gita naredbe pokreće u PowerShellu; na Windowsu 10 / 11 to je Windows PowerShell 5.1.
On drukčije preda argumente u kojima su navodnici unutar navodnika (M26.4, tests/powershell_proba.py):
  --varijable '{"broj": "350", "opis": "uštede godišnje"}'
    bash, PowerShell 7 → '{"broj": "350", "opis": "uštede godišnje"}'
    PowerShell 5.1     → '{broj: 350, opis: uštede'  'godišnje}'   (navodnici nestanu, razmak raspolovi)
Zato podaci grafike idu kao `--var kljuc=vrijednost` (ponovljivo, bez navodnika unutar argumenta), a stari JSON
oblik se i dalje prima: ispravan JSON, i ono što od njega preda PowerShell 5.1.
"""
import json
import re

POZNATE_JSON_OPCIJE = ("--varijable",)
_KLJUC = r"[^\s,:{}\[\]\"']+"
_RAZDJEL = re.compile(r",\s*(?=" + _KLJUC + r"\s*:)")
_SIGURNO = re.compile(r"[\w.:\-]+")
PRIMJER_VAR = '--var broj=350 --var "opis=uštede godišnje"'


def spoji_raspolovljeno(argv, opcije=POZNATE_JSON_OPCIJE):
    """argv → argv u kojem je JSON iza opcije opet jedan argument (PowerShell 5.1 ga raspolovi na razmaku).

    Spaja samo kad vrijednost počinje s '{', a ne završava s '}': tada slijedeće argumente do onog koji završava
    s '}' vrati u isti, s jednim razmakom (PowerShell razdvaja upravo na razmaku iz vrijednosti)."""
    argv = list(argv)
    out, i = [], 0
    while i < len(argv):
        t = argv[i]
        out.append(t)
        i += 1
        vrijednost_u_istom = any(t.startswith(o + "=") for o in opcije)
        if t in opcije or vrijednost_u_istom:
            if not vrijednost_u_istom:
                if i >= len(argv):
                    break
                out.append(argv[i])
                i += 1
            v = out[-1]
            vv = v.split("=", 1)[1] if vrijednost_u_istom else v
            if vv.lstrip().startswith("{") and not vv.rstrip().endswith("}"):
                j = i
                while j < len(argv) and not argv[j].rstrip().endswith("}"):
                    j += 1
                if j < len(argv):   # našao kraj: spoji; inače ostavi kako je (greška će reći što fali)
                    out[-1] = " ".join([v, *argv[i:j + 1]])
                    i = j + 1
    return out


def _vrijednost(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1]
    return s


def json_bez_navodnika(tekst):
    """'{broj: 350, opis: uštede godišnje}' (JSON kakav preda PowerShell 5.1) → dict ili None.

    Vrijednosti su tekst (predlošci primaju i '350'); ugniježđeno ([…], {…}) se ne pogađa → None."""
    s = tekst.strip()
    if not (s.startswith("{") and s.endswith("}")):
        return None
    unutra = s[1:-1].strip()
    if not unutra:
        return {}
    if any(z in unutra for z in "{}[]"):
        return None
    out = {}
    for dio in _RAZDJEL.split(unutra):
        if ":" not in dio:
            return None
        k, v = dio.split(":", 1)
        k = _vrijednost(k)
        if not k or not re.fullmatch(_KLJUC, k):
            return None
        out[k] = _vrijednost(v)
    return out


def parse_var(stavke):
    """['broj=350', 'opis=uštede godišnje'] → {'broj': '350', 'opis': 'uštede godišnje'}; ValueError."""
    out = {}
    for s in stavke or []:
        if "=" not in s:
            raise ValueError(f"--var {s}: treba kljuc=vrijednost, npr. {PRIMJER_VAR}")
        k, v = s.split("=", 1)
        k = k.strip()
        if not k:
            raise ValueError(f"--var {s}: nema imena prije '=' (npr. --var broj=350)")
        out[k] = v.strip()
    return out


def varijable(json_tekst=None, var=None):
    """--varijable (JSON ili oblik iz PowerShella 5.1) + --var kljuc=vrijednost → (dict, napomena ili None).

    --var ima prednost pred istim ključem iz --varijable. ValueError s porukom koja nudi oblik za sve ljuske."""
    out, napomena = {}, None
    if json_tekst is not None:
        try:
            v = json.loads(json_tekst)
        except ValueError as ex:
            v = json_bez_navodnika(json_tekst)
            if v is None:
                raise ValueError(f"--varijable nije JSON ({ex}). Oblik koji radi u svakoj ljusci (i u PowerShellu "
                                 f"na Windowsu): {PRIMJER_VAR}; popis: --var \"stavke=a|b|c\"")
            napomena = ("--varijable je stigao bez navodnika (Windows PowerShell 5.1 ih makne); pročitano kao "
                        f"{json.dumps(v, ensure_ascii=False)}. Sigurnije: {var_argumenti(v)}")
        if not isinstance(v, dict):
            raise ValueError(f"--varijable mora biti objekt s imenima, npr. {PRIMJER_VAR}")
        out.update(v)
    out.update(parse_var(var))
    return out, napomena


def _tekst(v):
    if isinstance(v, list):
        return "|".join(
            ":".join(str(x.get(k, "")) for k in ("oznaka", "vrijednost")) if isinstance(x, dict) else str(x)
            for x in v)
    return str(v)


def var_argumenti(varijable_):
    """{'broj': '350', 'opis': 'uštede godišnje'} → '--var broj=350 --var "opis=uštede godišnje"'.

    Bez navodnika unutar argumenta, pa isto stigne iz basha, PowerShella 5.1 i 7. Popis → 'a|b|c', stupci grafa
    → 'Stara:1200|Nova:350' (predlošci to sami podijele)."""
    dijelovi = []
    for k, v in (varijable_ or {}).items():
        t = f"{k}={_tekst(v)}"
        dijelovi.append("--var " + (t if _SIGURNO.fullmatch(t.replace("=", "", 1)) else f'"{t}"'))
    return " ".join(dijelovi)
