"""M7.1c: mjerenje prave transkripcije na dugoj snimci (CI tjedno, .github/workflows/mjerenje.yml).

Na 10 min sintetskog govora (tests/make_dugi_govor.py) pokrene pravi transcribe.py s large-v3-turbo
serijski i skupno, pa izmjeri:
  - brzinu (× stvarno vrijeme, samo transkripcija, bez učitavanja modela) i procjenu za epizodu od 60 min,
  - točnost prema poznatom tekstu (WER; i bez kvačica, da se vidi koliko je samo pravopis č/ć/š/ž/đ),
  - koliko se skupno razlikuje od serijskog (WER skupno prema serijskom),
  - vremena riječi (udio pogođenih riječi koje padaju u svoju rečenicu ±0,5 s),
  - vrh RAM-a procesa.
M7.1d: uz zadane načine (serijski, skupno, oba s popravkom rupa) mjere se i stari bez popravka
(`serijski-bez-popravka`, `skupno-bez-popravka`). Iz dijagnoze faster-whispera (SHOFE_DIJAGNOZA=1) broje se
preskočeni „tihi" prozori i ponovna dekodiranja, a u dijelovima bez riječi (glazba, šum vožnje) **izmišljene
riječi**; „mrmljanje" (govor unatrag) se samo prikazuje — whisper ga piše kao nerazumljiv govor.
M7.4c: `skupno-druga-biblioteka` je skupno s drugom bibliotekom za množenje matrica (MKL ↔ oneDNN; zadano
CTranslate2 uzme MKL samo na Intelu). Uz to se iz ispisa CTranslate2 (CT2_VERBOSE=1) zapiše što je stvarno
korišteno, a u naslovu tablice je model procesora — CI strojevi se razlikuju (Intel/AMD) i brzina s njima.
Rezultat: mjerenje.json + tablica (i u $GITHUB_STEP_SUMMARY). Izlazni kod 1 kad zadani način ispušta
rečenice, izmišlja riječi, skupno je bitno lošije od serijskog ili vremena ne valjaju.

  python tests/mjerenje_transkripcije.py RADNA_MAPA [--govor MAPA_S_GOVOROM] [--minuta 10] [--model large-v3-turbo]
      [--nacini serijski,skupno,serijski-bez-popravka,skupno-bez-popravka]
"""
import argparse
import datetime as _dt
import difflib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
# Varijanta → argumenti za transcribe.py. „serijski" i „skupno" su zadano ponašanje proizvoda (reel / duga
# snimka); ostale su usporedbe (staro ponašanje bez popravka rupa) i ne ruše mjerenje.
VARIJANTE = {
    "serijski": ["--nacin", "serijski"],
    "skupno": ["--nacin", "skupno"],
    "serijski-bez-popravka": ["--nacin", "serijski", "--bez-popravka"],
    "skupno-bez-popravka": ["--nacin", "skupno", "--bez-popravka"],
    "skupno-druga-biblioteka": ["--nacin", "skupno", "--biblioteka", "{druga}"],
    # M7.5a: drugi motor (Parakeet TDT 0.6B v3, sherpa-onnx); samo kad se izričito traži (--nacini …,parakeet)
    "parakeet": ["--motor", "parakeet"],
}
POKUSI = ("parakeet",)        # nije u zadanom popisu i ne ruši mjerenje (samo upozorenja)
NACINI = tuple(k for k in VARIJANTE if k not in POKUSI)
ZADANI = ("serijski", "skupno")
SAT = 3600.0
# Pragovi (izlazni kod 1 kad nisu ispunjeni)
# espeak-ng nije pravi glas: turbo na njemu ima WER ~55 %, a isti način između dva pokretanja varira ±4 boda
# (CI 2026-11-30). Zato apsolutni WER služi samo da uhvati pokvaren model/jezik, a usporedba skupno/serijski
# tek kad je razlika veća od šuma. Najvažnija mjera su ISPUŠTENE rečenice (whisper preskoči cijeli komad).
SKUPNO_GORE_NAJVISE = 0.08   # WER skupno smije biti najviše 8 postotnih bodova lošiji od serijskog
ISPUSTENE_UPOZORI = 0.05     # iznad 5 % rečenica bez teksta: upozorenje (CI 2026-11-30: serijski 9–12 %)
ISPUSTENE_NAJVISE = 0.10     # zadani način iznad 10 %: crveno (CI 2026-11-30, bez popravka: skupno 3–4 %, serijski 6–12 %)
IZMISLJENE_NAJVISE = 3       # riječi u glazbi i šumu vožnje — više je crveno
SAMO_PRIKAZ = ("mrmljanje",)  # govor unatrag: whisper ga piše kao nerazumljiv govor; ne broji se u presudi
RUB_NEGOVORA = 0.3           # riječ se broji kao izmišljena tek ako joj je sredina 0,3 s unutar takvog dijela
ISPUSTENA_ISPOD = 0.3        # rečenica je „ispuštena" kad transkript ima < 30 % njezinih riječi
VREMENA_BAREM = 0.90         # barem 90 % pogođenih riječi u svojoj rečenici (±0,5 s)
WER_NAJVISE = 0.75           # grubi strop: iznad toga je model ili jezik pokvaren, ne glas
TOLERANCIJA_S = 0.5

sys.path.insert(0, str(SCRIPTS))
import procesor  # noqa: E402

_KVACICE = str.maketrans({"č": "c", "ć": "c", "š": "s", "ž": "z", "đ": "d"})


def normaliziraj(tekst, bez_kvacica=False):
    """Riječi za usporedbu: mala slova, bez interpunkcije; „četiri-M" → „četiri m"."""
    t = unicodedata.normalize("NFC", tekst.lower())
    if bez_kvacica:
        t = t.translate(_KVACICE)
    return re.findall(r"[^\W_]+", t)


def udaljenost(ref, hyp):
    """Levenshtein na razini riječi (zamjene + umetanja + brisanja)."""
    if not ref:
        return len(hyp)
    pret = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(pret[j] + 1, cur[j - 1] + 1, pret[j - 1] + (r != h))
        pret = cur
    return pret[-1]


def wer(ref, hyp):
    return udaljenost(ref, hyp) / max(1, len(ref))


def ref_rijeci(recenice, bez_kvacica=False):
    """[(riječ, indeks rečenice)] iz referenca.json."""
    return [(w, i) for i, r in enumerate(recenice) for w in normaliziraj(r["t"], bez_kvacica)]


def hyp_rijeci(words, bez_kvacica=False):
    """[(riječ, početak)] iz transcript.json; „Kutina," i „četiri-M" kao i u referenci."""
    return [(w, x["s"]) for x in words for w in normaliziraj(x["w"], bez_kvacica)]


def udio_vremena(recenice, words, tol=TOLERANCIJA_S):
    """Od riječi koje se poklapaju s referencom (difflib), udio kojima početak pada u njihovu rečenicu ±tol."""
    ref = ref_rijeci(recenice)
    hyp = hyp_rijeci(words)
    sm = difflib.SequenceMatcher(None, [w for w, _ in ref], [w for w, _ in hyp], autojunk=False)
    dobro = ukupno = 0
    for m in sm.get_matching_blocks():
        for k in range(m.size):
            r = recenice[ref[m.a + k][1]]
            s = hyp[m.b + k][1]
            ukupno += 1
            dobro += r["s"] - tol <= s <= r["e"] + tol
    return (dobro / ukupno if ukupno else 0.0), ukupno


def po_recenicama(recenice, words):
    """Riječi transkripta razdijeljene po rečenicama reference prema vremenu (granica = sredina stanke).
    → [{i, govornik, ref, hyp, wer}] — da se vidi gdje i kod kojeg glasa model griješi."""
    granice = [(a["e"] + b["s"]) / 2 for a, b in zip(recenice, recenice[1:])] + [float("inf")]
    po = [[] for _ in recenice]
    i = 0
    for w in words:
        sred = (w["s"] + w["e"]) / 2
        while i < len(granice) - 1 and sred > granice[i]:
            i += 1
        po[i].append(w["w"])
    out = []
    for k, (r, h) in enumerate(zip(recenice, po)):
        hyp = " ".join(h)
        out.append({"i": k, "govornik": r.get("govornik"), "ref": r["t"], "hyp": hyp,
                    "wer": round(wer(normaliziraj(r["t"]), normaliziraj(hyp)), 3)})
    return out


def ocijeni(recenice, words):
    ref = [w for w, _ in ref_rijeci(recenice)]
    ref_bk = [w for w, _ in ref_rijeci(recenice, True)]
    hyp = [w for w, _ in hyp_rijeci(words)]
    hyp_bk = [w for w, _ in hyp_rijeci(words, True)]
    vr, pogodjeno = udio_vremena(recenice, words)
    rec = po_recenicama(recenice, words)
    po_glasu = {}
    for g in sorted({r["govornik"] for r in rec if r["govornik"]}):
        rr = [r for r in rec if r["govornik"] == g]
        n = sum(len(normaliziraj(r["ref"])) for r in rr)
        po_glasu[str(g)] = round(sum(r["wer"] * len(normaliziraj(r["ref"])) for r in rr) / max(1, n), 4)
    return {"rijeci_ref": len(ref), "rijeci": len(hyp), "wer": round(wer(ref, hyp), 4),
            "wer_bez_kvacica": round(wer(ref_bk, hyp_bk), 4), "vremena": round(vr, 4), "pogodjeno": pogodjeno,
            "wer_po_glasu": po_glasu, "ispustene": round(sum(_ispustena(r) for r in rec) / max(1, len(rec)), 4),
            "recenice": rec}


def izmisljene(negovor, words, rub=RUB_NEGOVORA):
    """Riječi transkripta čija sredina pada u dio bez riječi (±rub od ruba). → {vrsta: [riječi]}"""
    out = {n["vrsta"]: [] for n in negovor}
    for w in words:
        sred = (w["s"] + w["e"]) / 2
        for n in negovor:
            if n["s"] + rub <= sred <= n["e"] - rub:
                out[n["vrsta"]].append(w["w"])
    return out


def _ispustena(r):
    return len(normaliziraj(r["hyp"])) < ISPUSTENA_ISPOD * len(normaliziraj(r["ref"]))


def napravi_projekt(govor_dir, proj):
    """source.mp4 (sitna mirna slika + govor) iz govor.wav — transcribe.py čita samo zvuk."""
    proj.mkdir(parents=True, exist_ok=True)
    src = proj / "source.mp4"
    if not src.exists():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=160x90:r=1",
                        "-i", str(Path(govor_dir) / "govor.wav"), "-shortest", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(src)], check=True)
    return proj


class VrhRAM:
    """Najveća radna memorija procesa (i njegove djece) dok radi; psutil ako postoji, inače /proc."""

    def __init__(self, pid):
        self.pid, self.vrh, self._stop = pid, 0, threading.Event()
        self._t = threading.Thread(target=self._petlja, daemon=True)
        self._t.start()

    def _rss(self):
        try:
            import psutil
            p = psutil.Process(self.pid)
            return p.memory_info().rss + sum(c.memory_info().rss for c in p.children(recursive=True))
        except ImportError:
            st = Path(f"/proc/{self.pid}/status")
            if st.exists():
                for line in st.read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) * 1024
        except Exception:  # noqa: BLE001  (proces je upravo završio)
            pass
        return 0

    def _petlja(self):
        while not self._stop.is_set():
            self.vrh = max(self.vrh, self._rss())
            self._stop.wait(0.25)

    def zaustavi(self):
        self._stop.set()
        self._t.join()
        return round(self.vrh / 1024 ** 3, 2) if self.vrh else None


def argumenti(nacin, cpu=None):
    """Argumenti varijante; {druga} = biblioteka koju CTranslate2 na ovom procesoru NE uzme sam."""
    cpu = cpu or procesor.podaci()
    druga = procesor.druga(procesor.zadana_biblioteka(cpu.get("proizvodjac")))
    return [a.replace("{druga}", druga) for a in VARIJANTE.get(nacin, ["--nacin", nacin])]


def gemm_iz_ispisa(redci):
    """„GEMM_S8 backend: MKL (packed: …)" iz ispisa CTranslate2 (CT2_VERBOSE=1) → "MKL" / "DNNL" / None."""
    for line in redci:
        m = re.search(r"GEMM_S8 backend:\s*(\w+)", line)
        if m:
            return m.group(1)
    return None


def transkribiraj(proj, model, nacin, ispis=print):
    """Pravi transcribe.py u zasebnom procesu (s dijagnozom). → (transcript dict, ukupno sekundi, vrh RAM-a GB).
    U transcript dict se doda `_gemm` (biblioteka koju je CTranslate2 stvarno uzeo, iz njegova ispisa)."""
    t0 = time.perf_counter()
    env = dict(os.environ, SHOFE_DIJAGNOZA="1", PYTHONUTF8="1", CT2_VERBOSE="1")
    p = subprocess.Popen([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", model,
                          *argumenti(nacin), "--device", "cpu"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", env=env)
    ram = VrhRAM(p.pid)
    zadnji, sustav = [], []
    for line in p.stdout:
        ispis("   " + line.rstrip(), flush=True)
        zadnji = (zadnji + [line])[-20:]
        if "backend:" in line or "CPU:" in line:
            sustav.append(line)
    p.wait()
    vrh = ram.zaustavi()
    if p.returncode:
        raise RuntimeError(f"transcribe.py {nacin} pao (kod {p.returncode}):\n" + "".join(zadnji))
    t = json.loads((Path(proj) / "transcript.json").read_text(encoding="utf-8"))
    t["_gemm"] = gemm_iz_ispisa(sustav)
    return t, time.perf_counter() - t0, vrh


def izmjeri(govor_dir, rad, model="large-v3-turbo", nacini=NACINI, transkribiraj=transkribiraj, ispis=print):
    ref = json.loads((Path(govor_dir) / "referenca.json").read_text(encoding="utf-8"))
    proj = napravi_projekt(govor_dir, Path(rad) / "projekt")
    cpu = procesor.podaci()
    rez = {"datum": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"), "model": model,
           "sustav": f"{platform.system()} {platform.release()}", "procesor": cpu.get("naziv"),
           "proizvodjac": cpu.get("proizvodjac"), "biblioteka_zadana": procesor.zadana_biblioteka(cpu.get("proizvodjac")),
           "jezgri": os.cpu_count(), "python": platform.python_version(), "snimka_s": ref["trajanje"],
           "rijeci_ref": sum(len(normaliziraj(r["t"])) for r in ref["recenice"]), "nacini": {},
           "izvor": ref.get("izvor") or "espeak-ng (sintetski)"}
    try:
        import faster_whisper
        import ctranslate2
        rez["faster_whisper"], rez["ctranslate2"] = faster_whisper.__version__, ctranslate2.__version__
    except Exception:  # noqa: BLE001
        pass
    rijeci = {}
    for nacin in nacini:
        ispis(f"\n== {model} {nacin} ==", flush=True)
        t, ukupno, ram = transkribiraj(proj, model, nacin)
        ob = t.get("obrada", {})
        o = ocijeni(ref["recenice"], t["words"])
        izm = izmisljene(ref.get("negovor", []), t["words"])
        o["izmisljene"] = {k: len(v) for k, v in izm.items()}
        o["izmisljene_rijeci"] = {k: " ".join(v)[:200] for k, v in izm.items() if v}
        o["dijagnoza"] = ob.get("dijagnoza")
        o["popravak"] = ob.get("popravak")
        brz = ob.get("brzina")
        o.update({"skupina": ob.get("skupina"), "niti": ob.get("niti"), "sekundi": ob.get("sekundi"),
                  "ukupno_s": round(ukupno, 1), "brzina": brz, "sat_min": round(SAT / brz / 60, 1) if brz else None,
                  "ram_gb": ram, "nacin_stvarno": ob.get("nacin"), "biblioteka": ob.get("biblioteka"),
                  "gemm": t.get("_gemm")})
        rez["nacini"][nacin] = o
        rijeci[nacin] = t["words"]
        (Path(rad) / f"transcript_{nacin}.json").write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    if {"serijski", "skupno"} <= set(rijeci):
        a = [w for w, _ in hyp_rijeci(rijeci["serijski"])]
        b = [w for w, _ in hyp_rijeci(rijeci["skupno"])]
        rez["skupno_prema_serijskom"] = round(wer(a, b), 4)
    usp = usporedba_motora(rez["nacini"])
    if usp:
        rez["parakeet_prema_whisperu"] = usp
    zad, dr = (rez["nacini"].get(k) or {} for k in ("skupno", "skupno-druga-biblioteka"))
    if zad.get("brzina") and dr.get("brzina"):
        rez["druga_biblioteka"] = {"zadana": zad.get("biblioteka"), "druga": dr.get("biblioteka"),
                                   "ubrzanje": round(dr["brzina"] / zad["brzina"], 2)}
    rez["presuda"] = presuda(rez)
    return rez


def usporedba_motora(nacini):
    """Parakeet prema whisperu (skupno, inače serijski): koliko je brži i koliko točniji/netočniji (WER bodovi)."""
    pk = nacini.get("parakeet")
    wh = nacini.get("skupno") or nacini.get("serijski")
    if not pk or not wh:
        return None
    return {"whisper": "skupno" if nacini.get("skupno") else "serijski",
            "ubrzanje": round(pk["brzina"] / wh["brzina"], 2) if pk.get("brzina") and wh.get("brzina") else None,
            "wer_razlika": round(pk["wer"] - wh["wer"], 4),
            "wer_bez_kvacica_razlika": round(pk["wer_bez_kvacica"] - wh["wer_bez_kvacica"], 4)}


def presuda(rez):
    """{ok, razlozi[], upozorenja[], preporuka}. Crveno samo za ono što je sigurno greška; ostalo upozorenje."""
    n = rez["nacini"]
    razlozi, upoz = [], []
    for k, o in n.items():
        zadani = k in ZADANI
        if k in POKUSI:   # pokus drugog motora: sve samo kao upozorenje
            if o["wer"] > WER_NAJVISE:
                upoz.append(f"{k}: WER {o['wer']:.1%} > {WER_NAJVISE:.0%}")
            if o["vremena"] < VREMENA_BAREM:
                upoz.append(f"{k}: vremena riječi {o['vremena']:.1%} < {VREMENA_BAREM:.0%}")
            if o.get("ispustene", 0) > ISPUSTENE_UPOZORI:
                upoz.append(f"{k}: ispušteno {o['ispustene']:.1%} rečenica")
            continue
        izm = sum(v for k2, v in (o.get("izmisljene") or {}).items() if k2 not in SAMO_PRIKAZ)
        if zadani and izm > IZMISLJENE_NAJVISE:
            razlozi.append(f"{k}: {izm} izmišljenih riječi u glazbi/šumu (> {IZMISLJENE_NAJVISE})")
        if o["wer"] > WER_NAJVISE:
            razlozi.append(f"{k}: WER {o['wer']:.1%} > {WER_NAJVISE:.0%} (model ili jezik ne valja)")
        if o["vremena"] < VREMENA_BAREM:
            razlozi.append(f"{k}: vremena riječi {o['vremena']:.1%} < {VREMENA_BAREM:.0%}")
        isp = o.get("ispustene", 0)
        if zadani and isp > ISPUSTENE_NAJVISE:
            razlozi.append(f"{k}: ispušteno {isp:.1%} rečenica (> {ISPUSTENE_NAJVISE:.0%})")
        elif isp > ISPUSTENE_UPOZORI:
            upoz.append(f"{k}: ispušteno {isp:.1%} rečenica (> {ISPUSTENE_UPOZORI:.0%})")
    preporuka = None
    if "serijski" in n and "skupno" in n:
        s, b = n["serijski"], n["skupno"]
        brze = bool(s.get("brzina") and b.get("brzina") and b["brzina"] >= s["brzina"] * 1.1)
        if b.get("ispustene", 0) > ISPUSTENE_UPOZORI and s.get("ispustene", 0) <= ISPUSTENE_UPOZORI:
            preporuka = "duga snimka: zadano serijski (skupno ispušta rečenice)"
        elif b["wer"] > s["wer"] + SKUPNO_GORE_NAJVISE:
            razlozi.append(f"skupno WER {b['wer']:.1%} naspram serijski {s['wer']:.1%} (> +{SKUPNO_GORE_NAJVISE:.0%})")
            preporuka = "duga snimka: zadano serijski (skupno je netočnije)"
        elif brze:
            preporuka = "duga snimka: skupno ostaje zadano (brže, jednako točno)"
        elif s.get("ispustene", 0) > b.get("ispustene", 0):
            preporuka = ("duga snimka: skupno ostaje zadano — nije brže na ovom računalu, ali serijski ispušta "
                         "rečenice; razmotri manju skupinu (manje RAM-a)")
        else:
            preporuka = "duga snimka: skupno ne donosi ni brzinu ni točnost na ovom računalu — razmotri serijski"
    return {"ok": not razlozi, "razlozi": razlozi, "upozorenja": upoz, "preporuka": preporuka}


def _pc(x):
    return "–" if x is None else f"{x * 100:.1f} %".replace(".", ",")


def _br(x, dec=1):
    return "–" if x is None else f"{x:.{dec}f}".replace(".", ",")


def tablica(rez):
    red = [f"### Transkripcija {rez['model']} · {rez['snimka_s'] / 60:.1f} min govora · {rez['sustav']}, "
           f"{rez['jezgri']} jezgri".replace(".", ",", 1) + (f" · {rez['procesor']}" if rez.get("procesor") else "")
           + (f" · govor: {rez['izvor']}" if rez.get("izvor") else ""),
           "",
           "| način | biblioteka | skupina | niti | transkripcija | × stvarno | 60 min ≈ | WER | WER bez kvačica | ispuštene rečenice "
           "| izmišljene (glazba + šum + mrmljanje) | popravak | preskočeni prozori | ponovna dekodiranja | vremena | RAM vrh |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, o in rez["nacini"].items():
        d = o.get("dijagnoza") or {}
        izm = o.get("izmisljene")
        ponovno = (d.get("ponovno_logprob", 0) + d.get("ponovno_ponavljanje", 0)) if d else None
        pop = o.get("popravak")
        pop_txt = f"{pop['rupa']} rupa, {_br(pop['sekundi'], 0)} s, +{pop['rijeci']}" if pop else "–"
        izm_txt = "–" if izm is None else " + ".join(str(v) for v in izm.values())
        bib = procesor.NAZIV.get(o.get("biblioteka"), o.get("biblioteka") or "–")
        if o.get("gemm"):
            bib += f" ({o['gemm']})"
        red.append(f"| {k} | {bib} | {o['skupina'] or '–'} | {o['niti'] or '–'} | {_br(o['sekundi'], 0)} s | "
                   f"{_br(o['brzina'], 2)}× | {_br(o['sat_min'], 0)} min | {_pc(o['wer'])} | "
                   f"{_pc(o['wer_bez_kvacica'])} | {_pc(o.get('ispustene'))} | {izm_txt} | {pop_txt} | "
                   f"{d.get('preskoceni_prozori', '–') if d else '–'} | {'–' if ponovno is None else ponovno} | "
                   f"{_pc(o['vremena'])} | {_br(o['ram_gb'])} GB |")
    for k, o in rez["nacini"].items():
        isp = [r["i"] for r in o.get("recenice", []) if _ispustena(r)]
        if isp:
            red += ["", f"Ispuštene rečenice ({k}): " + ", ".join(map(str, isp))]
        for vrsta, rijeci in (o.get("izmisljene_rijeci") or {}).items():
            red += ["", f"Izmišljeno ({k}, {vrsta}): _{rijeci}_"]
    if "skupno_prema_serijskom" in rez:
        red += ["", f"Skupno se od serijskog razlikuje u {_pc(rez['skupno_prema_serijskom'])} riječi."]
    if rez.get("druga_biblioteka"):
        d = rez["druga_biblioteka"]
        x = d["ubrzanje"]
        red += ["", f"Druga biblioteka: {procesor.NAZIV.get(d['druga'], d['druga'])} je "
                    f"{_br(x, 2)}× {'brža' if x >= 1 else 'sporija'} od zadane "
                    f"{procesor.NAZIV.get(d['zadana'], d['zadana'])} ({rez.get('proizvodjac') or '?'})."]
    if rez.get("parakeet_prema_whisperu"):
        u = rez["parakeet_prema_whisperu"]
        x, dw = u.get("ubrzanje"), u["wer_razlika"]
        red += ["", f"Parakeet prema whisperu ({u['whisper']}): " + (f"{_br(x, 1)}× {'brži' if x >= 1 else 'sporiji'}, "
                                                                  if x else "")
                + f"WER {'+' if dw >= 0 else '−'}{_br(abs(dw) * 100)} bodova "
                + f"(bez kvačica {'+' if u['wer_bez_kvacica_razlika'] >= 0 else '−'}"
                + f"{_br(abs(u['wer_bez_kvacica_razlika']) * 100)})."]
    for k, o in rez["nacini"].items():
        if o.get("wer_po_glasu"):
            red += ["", f"WER po glasu ({k}): " + ", ".join(f"glas {g} {_pc(x)}" for g, x in o["wer_po_glasu"].items())]
    prvi = next(iter(rez["nacini"].values()), {})
    if prvi.get("recenice"):
        rec = prvi["recenice"]
        primjeri = rec[:3] + sorted(rec[3:], key=lambda r: -r["wer"])[:5]
        red += ["", f"Primjeri ({next(iter(rez['nacini']))}: prve tri i pet najgorih rečenica):", ""]
        red += [f"- [{r['i']}, glas {r['govornik']}, {_pc(r['wer'])}] {r['ref']} → _{r['hyp'] or '(ništa)'}_"
                for r in primjeri]
    p = rez["presuda"]
    red += ["", ("**U redu.** " if p["ok"] else "**NE VALJA:** " + "; ".join(p["razlozi"]) + ". ")
            + ("Upozorenje: " + "; ".join(p["upozorenja"]) + ". " if p.get("upozorenja") else "")
            + (p["preporuka"] or "")]
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rad", help="radna mapa (projekt, transkripti, mjerenje.json)")
    ap.add_argument("--govor", help="mapa s govor.wav + referenca.json (inače se napravi, treba espeak-ng)")
    ap.add_argument("--minuta", type=float, default=10.0)
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--nacini", default=",".join(NACINI))
    a = ap.parse_args(argv)
    rad = Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    govor = Path(a.govor) if a.govor else rad / "govor"
    if not (govor / "referenca.json").exists():
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import make_dugi_govor
        make_dugi_govor.napravi(govor, a.minuta)
    rez = izmjeri(govor, rad, a.model, [n for n in a.nacini.split(",") if n])
    (rad / "mjerenje.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    tab = tablica(rez)
    print("\n" + tab)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(tab + "\n")
    return 0 if rez["presuda"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
