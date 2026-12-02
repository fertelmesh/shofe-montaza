"""Radnje sa Shofe stranice bez Claudea (M6.1c2): render, brzi pregled, render odobrenih isječaka.

Stranica pokrene isti alat koji bi pokrenuo Claude (render.py / isjecci.py render) kao zaseban proces,
pokazuje tijek (faza + postotak iz ffmpegove -progress datoteke, vidi napredak.py) i može ga zaustaviti.
U isto vrijeme radi najviše jedan posao (render opterećuje cijelo računalo).

Zaustavljanje ubije cijelo stablo procesa (Python + ffmpeg/node): na Windowsu `taskkill /T /F`, drugdje
grupa procesa. Nedovršene datoteke koje je posao počeo pisati (napredak.faza(izlaz=…)) se brišu — ali samo
unutar mape projekta i samo ako su nastale ili promijenjene nakon početka posla; ništa starije se ne dira.

Zadnji posao (i onaj koji radi) zapisan je u Shofeovim podacima (posao.json), pa ga vidi i
`stranica.py --stanje` (Claude ne pokreće drugi render dok ovaj radi).
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import napredak
from common import data_dir, load_json, save_json

SKRIPTE = Path(__file__).resolve().parent
VRSTE = {
    "render": {"naziv": "Render", "opis": "nova verzija videa u punoj kvaliteti"},
    "pregled": {"naziv": "Brzi pregled", "opis": "nova verzija u pola rezolucije, brzo (za gledanje)"},
    "isjecci": {"naziv": "Render odobrenih isječaka", "opis": "svaki odobreni isječak u isjecci/"},
}
STANJA = ("radi", "gotovo", "greska", "zaustavljeno")
IME_STANJA = {"radi": "radi", "gotovo": "gotovo", "greska": "nije uspjelo", "zaustavljeno": "zaustavljeno"}
ZADRZI_MAPA = 5          # koliko starih mapa poslova (zapis ispisa) ostaje
REDAKA_ISPISA = 14
VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
PRESKOCI_U_REZULTATU = {"_tmp", "izvor_9x16"}


class Greska(Exception):
    def __init__(self, poruka, kod=409):
        super().__init__(poruka)
        self.kod = kod


def stanje_path():
    return data_dir() / "posao.json"


def mape_poslova():
    return data_dir() / "poslovi"


# ---------------------------------------------------------------- što se na projektu može

def mogucnosti(proj):
    """Za gumbe na stranici: {vrsta: {"moze", "zasto", "naziv", "opis", ...}}."""
    proj = Path(proj)
    nedostaje = [f for f in ("project.json", "transcript.json", "source.mp4") if not (proj / f).is_file()]
    ima_edit = (proj / "edit.json").is_file()
    if nedostaje:
        zasto = f"nema {', '.join(nedostaje)} — reci Claudeu: pripremi i transkribiraj snimku"
    elif not ima_edit:
        zasto = "još nema montaže (edit.json) — reci Claudeu: napravi plan montaže"
    else:
        zasto = ""
    out = {}
    for v in ("render", "pregled"):
        out[v] = dict(VRSTE[v], moze=not zasto, zasto=zasto)
    odob, prepreke = [], []
    d = None
    try:
        d = load_json(proj / "isjecci.json") if (proj / "isjecci.json").is_file() else None
    except (OSError, ValueError):
        prepreke.append("isjecci.json se ne može pročitati")
    if d is not None:
        import serija
        odob = [c for c in d.get("isjecci") or [] if isinstance(c, dict) and c.get("status") == "odobren"]
        prepreke += [g.replace(" — Claude ga upiše u isjecci.json", "") for g in serija.provjeri_spremnost(odob)]
    novi, gotovi = [], []
    if odob and not nedostaje and ima_edit and not prepreke:
        st = serija.stanje(proj, odob)
        novi = [k for k, v in st.items() if v == "novi"]
        gotovi = [k for k, v in st.items() if v == "gotov"]
    if nedostaje:
        z = zasto
    elif d is None:
        z = "nema isječaka — reci Claudeu: predloži isječke"
    elif not odob:
        z = "nijedan isječak nije odobren — odobri ih na karticama"
    elif prepreke:
        z = "; ".join(prepreke[:3]) + (f" (+{len(prepreke) - 3})" if len(prepreke) > 3 else "") + \
            " — reci Claudeu da to doda"
    elif gotovi and not novi:
        z = ("svi odobreni isječci su već renderirani i nepromijenjeni — za novi render svejedno reci Claudeu: "
             "renderiraj isječke ponovo")
    else:
        z = ""
    out["isjecci"] = dict(VRSTE["isjecci"], moze=not z, zasto=z, odobreno=[c.get("id") for c in odob],
                          novi=novi, gotovi=gotovi, oznaka=oznaka_isjecaka(len(novi), len(gotovi)))
    return out


def _oblik(n, jedan, dva, pet):
    if n % 10 == 1 and n % 100 != 11:
        return jedan
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return dva
    return pet


def oznaka_isjecaka(novih, gotovih):
    """„1 novi, 2 gotova" za gumb Render odobrenih isječaka."""
    dio = []
    if novih:
        dio.append(f"{novih} {_oblik(novih, 'novi', 'nova', 'novih')}")
    if gotovih:
        dio.append(f"{gotovih} {_oblik(gotovih, 'gotov', 'gotova', 'gotovih')}")
    return ", ".join(dio)


def naredba(proj, vrsta):
    py = [sys.executable, "-X", "utf8"]
    if vrsta == "render":
        return py + [str(SKRIPTE / "render.py"), str(proj)]
    if vrsta == "pregled":
        return py + [str(SKRIPTE / "render.py"), str(proj), "--brzo"]
    if vrsta == "isjecci":
        return py + [str(SKRIPTE / "isjecci.py"), str(proj), "render"]
    raise Greska(f"nepoznata radnja '{vrsta}'", 400)


# ---------------------------------------------------------------- poslovi

def _obrisi(f, pokusaja=40, pauza=0.1):
    """Obriši datoteku. Na Windowsu `taskkill /F` vrati prije nego što sustav zatvori datoteke ubijenog
    ffmpega, pa je nedovršen video još trenutak zaključan (PermissionError) — pokušava se ponovo ~4 s.
    Vrati True ako je datoteka nestala."""
    for i in range(pokusaja):
        try:
            f.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if i == pokusaja - 1:
                return False
            time.sleep(pauza)
    return False


def _ubij_stablo(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            proc.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _rep(path, n=REDAKA_ISPISA):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 8192))
            txt = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = [x.rstrip() for x in txt.replace("\r", "\n").split("\n") if x.strip()]
    return lines[-n:]


def _greska_iz_ispisa(rep, kod):
    """Zadnja poruka o grešci iz ispisa alata (s redcima koji je objašnjavaju), ili zadnji redak."""
    if not rep:
        return f"alat je stao (izlazni kod {kod})"
    i = next((i for i in range(len(rep) - 1, -1, -1)
              if any(x in rep[i] for x in ("GREŠKA", "Greška", "Ne mogu", "Traceback", "Error"))), None)
    if i is None:
        return rep[-1]
    if rep[i].startswith("Traceback"):
        return rep[-1]
    return "\n".join(rep[i:i + 6])


def _snimka(proj):
    """{relativni put: [mtime_ns, veličina]} svih videa u projektu."""
    proj = Path(proj).resolve()
    out = {}
    try:
        for f in proj.rglob("*"):
            if f.suffix.lower() in VIDEO and f.is_file():
                st = f.stat()
                out[f.relative_to(proj).as_posix()] = [st.st_mtime_ns, st.st_size]
    except OSError:
        pass
    return out


def _unutar(proj, f):
    try:
        Path(f).resolve().relative_to(Path(proj).resolve())
        return True
    except ValueError:
        return False


class Poslovi:
    def __init__(self, ime_projekta=None):
        self.lock = threading.Lock()
        self.posao = None          # dict (javno stanje)
        self.proc = None
        self.ime_projekta = ime_projekta or (lambda proj: Path(proj).name)
        self._n = 0
        d = None
        try:
            d = load_json(stanje_path()) if stanje_path().is_file() else None
        except (OSError, ValueError):
            d = None
        if isinstance(d, dict) and d.get("stanje") in STANJA:
            if d["stanje"] == "radi":   # stranica je stala usred posla (proces je nestao s njom)
                d["stanje"], d["poruka"] = "zaustavljeno", "stranica je bila zaustavljena dok je posao radio"
            self.posao = d

    def _spremi(self):
        try:
            if self.posao is None:
                stanje_path().unlink(missing_ok=True)
            else:
                stanje_path().parent.mkdir(parents=True, exist_ok=True)
                save_json(stanje_path(), {k: v for k, v in self.posao.items() if not k.startswith("_")})
        except OSError:
            pass

    def pokreni(self, proj, vrsta, pid=""):
        proj = Path(proj).resolve()
        if vrsta not in VRSTE:
            raise Greska(f"nepoznata radnja '{vrsta}'", 400)
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                p = self.posao or {}
                raise Greska(f"već radi: {p.get('naziv', 'posao')} ({p.get('projekt_ime', '')}) — pričekaj ili ga "
                             "zaustavi")
            m = mogucnosti(proj)[vrsta]
            if not m["moze"]:
                raise Greska(m["zasto"])
            snimka = _snimka(proj)   # videi prije posla: rezultat = novi ili promijenjeni, starog se ne dira
            self._n += 1
            pid_posla = f"P{int(time.time())}{self._n}"
            mapa = mape_poslova() / pid_posla
            mapa.mkdir(parents=True, exist_ok=True)
            self._pocisti_stare()
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
            env[napredak.VARIJABLA] = str(mapa)
            kw = {}
            if os.name == "nt":
                kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            else:
                kw["start_new_session"] = True
            log = open(mapa / "ispis.txt", "w", encoding="utf-8")
            try:
                self.proc = subprocess.Popen(naredba(proj, vrsta), cwd=str(SKRIPTE), stdin=subprocess.DEVNULL,
                                             stdout=log, stderr=subprocess.STDOUT, env=env, **kw)
            except OSError as e:
                log.close()
                raise Greska(f"ne mogu pokrenuti ({e})", 500)
            log.close()
            self.posao = {"id": pid_posla, "vrsta": vrsta, "naziv": VRSTE[vrsta]["naziv"], "pid": pid,
                          "projekt": str(proj), "projekt_ime": self.ime_projekta(proj), "stanje": "radi",
                          "pocetak": time.time(), "kraj": None, "poruka": "", "rezultat": [],
                          "mapa": str(mapa), "_zaustavi": False, "_snimka": snimka}
            self._spremi()
            threading.Thread(target=self._cekaj, args=(self.proc, self.posao), daemon=True).start()
            return self.stanje()

    def _cekaj(self, proc, posao):
        kod = proc.wait()
        with self.lock:
            if self.posao is not posao:
                return
            kraj = time.time()
            proj = Path(posao["projekt"])
            if posao.get("_zaustavi"):
                stanje = "zaustavljeno"
            else:
                stanje = "gotovo" if kod == 0 else "greska"
            if stanje != "gotovo":
                maknuto = self._makni_nedovrseno(posao)
                if maknuto:
                    posao["poruka"] = "maknuto nedovršeno: " + ", ".join(maknuto)
                if stanje == "greska":
                    posao["greska"] = _greska_iz_ispisa(_rep(Path(posao["mapa"]) / "ispis.txt", 12), kod)
            # rezultat prije stanja: stanje() čita bez brave, pa stranica ne smije vidjeti „gotovo" s praznim
            # popisom videa dok se projekt još pregledava (na zaposlenom Windowsu to traje)
            posao["rezultat"] = self._novi_videi(proj, posao.get("_snimka") or {})
            posao["kraj"] = kraj
            posao["stanje"] = stanje
            self._spremi()

    def _makni_nedovrseno(self, posao):
        proj = Path(posao["projekt"])
        prije = posao.get("_snimka") or {}
        out = []
        for f in napredak.procitaj(posao["mapa"]).get("izlazi") or []:
            f = Path(f)
            try:
                if not (f.is_file() and _unutar(proj, f) and f.suffix.lower() in VIDEO):
                    continue
                rel = f.resolve().relative_to(proj.resolve()).as_posix()
                st = f.stat()
                if prije.get(rel) == [st.st_mtime_ns, st.st_size]:
                    continue   # datoteka od prije posla, posao je nije dirao
                if _obrisi(f):
                    out.append(f.name)
            except OSError:
                pass
        return out

    def _novi_videi(self, proj, prije):
        out = [rel for rel, v in _snimka(proj).items()
               if prije.get(rel) != v and not any(p in PRESKOCI_U_REZULTATU for p in rel.split("/")[:-1])
               and not rel.split("/")[-1].startswith("_") and "_grafika" not in rel]
        out.sort(key=lambda r: ("/" in r, r))
        return out[:30]

    def zaustavi(self, pid_posla=None):
        with self.lock:
            proc, posao = self.proc, self.posao
            if posao is None or proc is None or proc.poll() is not None:
                raise Greska("ništa ne radi", 409)
            if pid_posla and posao["id"] != pid_posla:
                raise Greska("taj posao više ne radi", 409)
            posao["_zaustavi"] = True
        _ubij_stablo(proc)
        for _ in range(200):   # _cekaj zapiše stanje (i makne nedovršeno, na Windowsu do ~4 s)
            with self.lock:
                if posao["stanje"] != "radi":
                    break
            time.sleep(0.05)
        return self.stanje()

    def makni(self, pid_posla):
        with self.lock:
            if self.posao is None or self.posao["id"] != pid_posla:
                raise Greska("nema tog posla", 404)
            if self.posao["stanje"] == "radi":
                raise Greska("posao još radi — prvo ga zaustavi", 409)
            self.posao = None
            self._spremi()

    def zaustavi_sve(self):
        try:
            self.zaustavi()
        except Greska:
            pass

    def stanje(self):
        """Javno stanje za stranicu (ili None)."""
        p = self.posao
        if p is None:
            return None
        d = {k: v for k, v in p.items() if not k.startswith("_") and k not in ("mapa", "projekt")}
        sad = p.get("kraj") or time.time()
        d["proteklo"] = round(sad - p["pocetak"], 1)
        d["ime_stanja"] = IME_STANJA.get(p["stanje"], p["stanje"])
        mapa = Path(p["mapa"]) if p.get("mapa") else None
        if mapa is not None:
            n = napredak.procitaj(mapa)
            d.update({"faza": n["faza"], "korak": n["korak"], "koraka": n["koraka"]})
            udio = 1.0 if p["stanje"] == "gotovo" else n["udio"]
            d["udio"] = None if udio is None else round(udio, 4)
            d["preostalo"] = None
            if p["stanje"] == "radi" and udio and udio >= 0.03:
                d["preostalo"] = round(d["proteklo"] * (1 - udio) / udio)
            d["ispis"] = _rep(mapa / "ispis.txt")
        return d

    def _pocisti_stare(self):
        try:
            mape = sorted((m for m in mape_poslova().iterdir() if m.is_dir() and re.fullmatch(r"P\d+", m.name)),
                          key=lambda m: m.stat().st_mtime)
        except OSError:
            return
        for m in mape[:-ZADRZI_MAPA]:
            shutil.rmtree(m, ignore_errors=True)


def opis_za_claudea():
    """Za `stranica.py --stanje`: redak o poslu koji radi / zadnjem poslu, ili None."""
    try:
        d = json.loads(stanje_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("stanje") not in STANJA:
        return None
    t = time.strftime("%H:%M", time.localtime(d.get("pocetak") or 0))
    s = f"{d.get('naziv')} ({d.get('projekt_ime')}), pokrenut sa stranice u {t}: {IME_STANJA[d['stanje']]}"
    if d["stanje"] == "radi":
        s += " — ne pokreći drugi render dok ovaj ne završi"
    return s
