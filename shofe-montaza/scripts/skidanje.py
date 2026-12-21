"""M25.3: skidanje modela s HuggingFacea koje se stvarno NASTAVLJA nakon prekida (samo standardna biblioteka).

Zašto ne huggingface_hub: od 2026. svako skidanje piše u svoju privremenu datoteku i prekinuto obriše (ubijen
proces je ostavi kao smeće), pa sljedeće pokretanje kreće od nule. Prvi reel skida 1,6 GB: na 50 Mbit/s to je
4–5 min, a naredba koju Claude pokrene ima rok — skidanje bi se vrtjelo ispočetka. Ovdje:

  - datoteka se piše u `<ime>.<početak sume>.dio`; novo pokretanje nastavi od zadnjeg bajta (HTTP Range);
  - prekid veze usred skidanja: do POKUSAJA novih pokušaja bez napretka (svaki nastavi gdje je stalo);
  - veličina i sha256 provjere se prije nego što datoteka dobije pravo ime (model napola nikad nije „gotov”);
  - dva procesa ne skidaju isto istodobno: drugi čeka prvi (brava na mapi);
  - ispis svakih 10 % ili 30 s, s procjenom koliko još.

`skini(repo, revision, local_dir, allow_patterns)` ima iste argumente kao huggingface_hub.snapshot_download.
"""
import contextlib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

POKUSAJA = 6          # uzastopnih pokušaja bez ijednog novog bajta
CEKAJ_S = 3.0         # pauza prije novog pokušaja: 3, 6, 12 … najviše CEKAJ_NAJVISE_S
CEKAJ_NAJVISE_S = 30.0
ROK_S = 60            # s bez ijednog bajta = prekid veze
KOMAD = 1 << 20
PAUZA_429_S = 60       # HuggingFace broji zahtjeve po adresi u prozoru od 5 min; koliko čekati piše u zaglavlju
JAVI_SVAKIH_S = 30.0


class Greska(RuntimeError):
    """Poruka je za čovjeka (hrvatski)."""


class RevisionNotFoundError(Greska):
    """Tražena verzija više ne postoji (parakeet.nema_revizije je prepozna po imenu)."""


class Neocekivano(RuntimeError):
    """HuggingFace je odgovorio drukčije nego što Shofe zna čitati → pozivatelj proba huggingface_hub."""


def adresa():
    return (os.environ.get("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")


def _zahtjev(url, zaglavlja=None):
    from common import version
    return urllib.request.Request(url, headers={"User-Agent": f"shofe/{version()}", **(zaglavlja or {})})


def pauza_429(e):
    """Koliko sekundi čekati nakon HTTP 429: zaglavlje RateLimit (…;t=55) ili Retry-After, najviše prozor od 5 min."""
    h = e.headers or {}
    m = re.search(r"\bt=(\d+)", h.get("RateLimit") or "") or re.fullmatch(r"\s*(\d+)\s*", h.get("Retry-After") or "")
    return min(300, int(m.group(1)) if m else PAUZA_429_S) + 1


def javi_429(s, ispis):
    ispis(f"  HuggingFace trenutno odbija nove zahtjeve (HTTP 429); nastavljam sam za {s} s.", flush=True)


def _razlog(e):
    r = getattr(e, "reason", None) or e
    return (str(r) or type(e).__name__)[:200]


def _mb(x):
    return f"{x / 1e9:.1f} GB".replace(".", ",") if x >= 1e9 else f"{x / 1e6:.0f} MB"


def popis_datoteka(repo, revision=None, spavaj=time.sleep, ispis=print):
    """→ (commit, {ime: (veličina ili None, sha256 ili None)}) iz HuggingFace API-ja."""
    url = f"{adresa()}/api/models/{repo}/revision/{urllib.parse.quote(revision or 'main', safe='')}?blobs=true"
    for n in range(3):
        try:
            with urllib.request.urlopen(_zahtjev(url), timeout=ROK_S) as r:
                sirovo = r.read()
            break
        except urllib.error.HTTPError as e:
            kod = (e.headers.get("X-Error-Code") or "") if e.headers else ""
            if e.code == 404 and kod == "RevisionNotFound":
                raise RevisionNotFoundError(f"Revision Not Found: {repo}@{revision}") from e
            if e.code in (401, 404):
                raise Neocekivano(f"{url}: HTTP {e.code} {kod}") from e
            if n == 2 or e.code < 500 and e.code != 429:
                raise Greska(f"{url}: HTTP {e.code}") from e
            if e.code == 429:
                javi_429(pauza_429(e), ispis)
                spavaj(pauza_429(e))
                continue
        except (OSError, urllib.error.URLError) as e:
            if n == 2:
                raise Greska(f"nema veze s {adresa()} ({_razlog(e)})") from e
        spavaj(CEKAJ_S * 2 ** n)
    try:
        d = json.loads(sirovo.decode("utf-8"))
        out = {}
        for s in d["siblings"]:
            lfs = s.get("lfs") or {}
            out[s["rfilename"]] = (lfs.get("size") or s.get("size"), lfs.get("sha256"))
        return d["sha"], out
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Neocekivano(f"{url}: nepoznat odgovor") from e


def sha256(put):
    h = hashlib.sha256()
    with open(put, "rb") as f:
        for b in iter(lambda: f.read(KOMAD), b""):
            h.update(b)
    return h.hexdigest()


class Tijek:
    """„  30 % (485 MB / 1,6 GB, još ~3 min)” — svakih 10 % ili 30 s."""

    def __init__(self, ukupno, vec=0, ispis=print, sat=time.monotonic):
        self.ukupno, self.imam, self.ispis, self.sat = ukupno or 0, vec, ispis, sat
        self.pocetak, self.t0 = vec, sat()
        self.zadnji_t, self.zadnji_p = self.t0, (int(100 * vec / ukupno) // 10 if ukupno else 0)

    def dodaj(self, n):
        self.imam += n
        t = self.sat()
        p = int(100 * self.imam / self.ukupno) // 10 if self.ukupno else 0
        if (p == self.zadnji_p and t - self.zadnji_t < JAVI_SVAKIH_S) or not self.ukupno:
            return
        self.zadnji_t, self.zadnji_p = t, p
        novo, s = self.imam - self.pocetak, t - self.t0
        jos = (self.ukupno - self.imam) * s / novo if novo > 0 else 0
        rok = "" if self.imam >= self.ukupno else (f", još ~{jos / 60:.0f} min" if jos >= 90 else f", još ~{jos:.0f} s")
        self.ispis(f"  {min(100, int(100 * self.imam / self.ukupno))} % ({_mb(self.imam)} / {_mb(self.ukupno)}{rok})",
                   flush=True)


def skini_datoteku(url, dest, velicina=None, suma=None, tijek=None, ispis=print, spavaj=time.sleep):
    """url → dest preko `<ime>.<suma>.dio`; nastavlja prekinuto, ponavlja kad veza pukne, provjeri veličinu i sumu."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dio = dest.with_name(f"{dest.name}.{(suma or str(velicina or 0))[:12]}.dio")
    bez_napretka, zadnja = 0, "?"
    while True:
        vec = dio.stat().st_size if dio.exists() else 0
        if velicina and vec > velicina:          # ne može biti ova datoteka
            dio.unlink()
            vec = 0
        if velicina and vec == velicina:
            break
        prije, pauza = vec, 0
        try:
            with urllib.request.urlopen(_zahtjev(url, {"Range": f"bytes={vec}-"} if vec else None),
                                        timeout=ROK_S) as r:
                nastavak = vec and getattr(r, "status", 200) == 206
                if vec and not nastavak and tijek:   # poslužitelj ne zna nastaviti: ispočetka
                    tijek.imam -= vec
                duljina = r.headers.get("Content-Length")
                cilj = velicina or (int(duljina) + (vec if nastavak else 0) if duljina else None)
                with open(dio, "ab" if nastavak else "wb") as f:
                    while True:
                        b = r.read(KOMAD)
                        if not b:
                            break
                        f.write(b)
                        if tijek:
                            tijek.dodaj(len(b))
            ima = dio.stat().st_size
            if cilj is None or ima >= cilj:
                break
            zadnja = "veza prekinuta prije kraja"
        except urllib.error.HTTPError as e:
            if e.code == 416 and not velicina and vec:   # već sve skinuto, veličina nepoznata
                break
            if e.code < 500 and e.code not in (403, 408, 416, 429):   # 403: istekla potpisana adresa CDN-a
                raise Greska(f"{url}: HTTP {e.code}") from e
            zadnja = f"HTTP {e.code}"
            pauza = pauza_429(e) if e.code == 429 else 0
        except OSError as e:      # URLError, prekid, rok; disk pun također (nema smisla ponavljati)
            if getattr(e, "errno", None) == 28 or getattr(e, "winerror", None) == 112:
                raise Greska("disk je pun — oslobodi mjesta; skidanje se poslije nastavlja") from e
            zadnja = _razlog(e)
        except Exception as e:  # noqa: BLE001  (http.client.IncompleteRead, HTTPException)
            zadnja = _razlog(e)
        sad = dio.stat().st_size if dio.exists() else 0
        bez_napretka = 0 if sad > prije else bez_napretka + 1
        if bez_napretka >= POKUSAJA:
            raise Greska(f"skidanje {dest.name} je stalo na {_mb(sad)} ({zadnja})")
        if pauza:
            javi_429(pauza, ispis)
            spavaj(pauza)
            continue
        cekaj = min(CEKAJ_NAJVISE_S, CEKAJ_S * 2 ** bez_napretka)
        ispis(f"  Veza je pukla ({zadnja}); nastavljam za {cekaj:.0f} s od {_mb(sad)}.", flush=True)
        spavaj(cekaj)
    if velicina and dio.stat().st_size != velicina or suma and sha256(dio) != suma:
        dio.unlink(missing_ok=True)
        raise Greska(f"{dest.name}: skinuta datoteka nije ispravna (kontrolna suma) — obrisana je, pokreni ponovno")
    os.replace(dio, dest)
    return dest


@contextlib.contextmanager
def brava(put, ispis=print, spavaj=time.sleep):
    """Jedan proces po mapi: drugi čeka. Brava je na otvorenoj datoteci, pa je ubijen proces ne ostavi zaključanu."""
    put = Path(put)
    put.parent.mkdir(parents=True, exist_ok=True)
    f = open(put, "a+b")
    javljeno = False
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if not javljeno:
                    ispis("Isti model već skida drugi proces — čekam da završi.", flush=True)
                    javljeno = True
                spavaj(2.0)
        yield
    finally:
        f.close()                   # otpušta bravu


def vec_skinuto(mapa):
    """Bajtova u mapi (gotovih i napola skinutih)."""
    m = Path(mapa)
    return sum(p.stat().st_size for p in m.rglob("*") if p.is_file()) if m.is_dir() else 0


def skini(repo, revision=None, local_dir=None, allow_patterns=None, ispis=print, spavaj=time.sleep):
    """Datoteke `allow_patterns` repozitorija → local_dir. Ispravno skinute se ne skidaju ponovno. → commit."""
    m = Path(local_dir)
    m.mkdir(parents=True, exist_ok=True)
    commit, sve = popis_datoteka(repo, revision, spavaj, ispis)
    uzorci = allow_patterns or ["*"]
    treba = {i: v for i, v in sve.items() if any(fnmatch.fnmatch(i, u) for u in uzorci)}
    if not treba:
        raise Neocekivano(f"{repo}: nema nijedne datoteke {', '.join(uzorci)}")
    shutil.rmtree(m / ".cache", ignore_errors=True)       # ostatak huggingface_huba (nenastavljiv)
    ukupno = sum(v or 0 for v, _s in treba.values())
    gotove = {i for i, (v, _s) in treba.items() if (m / i).is_file() and (not v or (m / i).stat().st_size == v)}
    vec = vec_skinuto(m)
    if vec:
        ispis(f"  Nastavljam prekinuto skidanje: {_mb(vec)} već je na disku.", flush=True)
    tijek = Tijek(ukupno, vec, ispis)
    for ime, (velicina, suma) in sorted(treba.items(), key=lambda kv: kv[1][0] or 0):
        if ime not in gotove:
            url = f"{adresa()}/{repo}/resolve/{commit}/{urllib.parse.quote(ime)}"
            skini_datoteku(url, m / ime, velicina, suma, tijek, ispis, spavaj)
    return commit


def skini_ili_hub(repo, revision=None, local_dir=None, allow_patterns=None, ispis=print):
    """`skini`, a kad HuggingFace odgovori nečim što Shofe ne zna čitati, njihov paket (bez nastavljanja)."""
    try:
        return skini(repo, revision, local_dir, allow_patterns, ispis=ispis)
    except Neocekivano as e:
        ispis(f"  Napomena: {e} — skidam paketom huggingface_hub.", flush=True)
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from huggingface_hub import snapshot_download
        return snapshot_download(repo, revision=revision, local_dir=str(local_dir), allow_patterns=allow_patterns)
