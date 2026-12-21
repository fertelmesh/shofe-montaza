"""Windows (Smart App Control, App Control for Business) ne pušta program ili DLL koji Shofe treba (M25.4a).

Smart App Control na novom Windowsu 11 zna biti uključen: nepotpisan program ili DLL smije se pokrenuti samo ako ga
Microsoftov oblak već poznaje. ffmpeg i većina Python paketa nisu potpisani (tests/sac_windows.ps1), pa ih zna
blokirati. Bez ove provjere doctor.py tvrdi „nije instaliran” i ponovna instalacija se vrti u krug.

Windows poruku ispiše na jeziku sustava, zato se ne traži engleski tekst nego kod greške 4551
(ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION) ili poruka koju sam Windows daje za taj kod.
"""
import os

KOD = 4551
ENGLESKI = "An Application Control policy has blocked this file"
KLJUC = r"SYSTEM\CurrentControlSet\Control\CI\Policy"
VRIJEDNOST = "VerifiedAndReputablePolicyState"
STANJA = {0: "isključen", 1: "uključen", 2: "proba"}
IZLAZ = 3           # izlazni kod doctor.py: blokada, ponovna instalacija ne pomaže (install.ps1 ga čita)

UPUTA = """\
Windows je blokirao dijelove Shofea (Smart App Control). Ništa nije pokvareno i ponovna instalacija neće pomoći.
Smart App Control ne pušta programe koje Microsoft ne poznaje, a pojedini program se u njemu ne može dopustiti.
Shofe će raditi tek kad ga isključiš — to je tvoja odluka, jer time isključuješ jednu zaštitu za cijelo računalo:
  1. Start → upiši „Windows Security” (Sigurnost sustava Windows) → App & browser control → Smart App Control settings → Off
  2. opet pokreni instalaciju Shofea
Obični antivirus (Microsoft Defender) i dalje radi. Ponovno uključivanje moguće je samo na novijem, ažuriranom
Windowsu 11; na starijem tek nakon ponovne instalacije Windowsa. Ako je računalo službeno, pitaj onoga tko ga održava."""


def poruka_sustava():
    """Tekst koji Windows na ovom računalu ispiše za blokadu, bez točke na kraju."""
    if os.name == "nt":
        import ctypes
        t = ctypes.FormatError(KOD).strip().rstrip(".")
        if t:
            return t
    return ENGLESKI


def je_blokada(ex):
    """Je li iznimka (ili ona iz koje je nastala) blokada Windowsa, a ne paket koji nedostaje."""
    tekst, vidjeno = (poruka_sustava(), ENGLESKI), set()
    while ex is not None and id(ex) not in vidjeno:
        vidjeno.add(id(ex))
        if getattr(ex, "winerror", None) == KOD or any(t in str(ex) for t in tekst):
            return True
        ex = ex.__cause__ or ex.__context__
    return False


def stanje():
    """„uključen” / „proba” (samo bilježi, može se sam uključiti) / „isključen”; None = Windows ga nema ili se ne zna."""
    if os.name != "nt":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KLJUC) as k:
            return STANJA.get(winreg.QueryValueEx(k, VRIJEDNOST)[0])
    except OSError:
        return None
