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
    "parakeet": ["--motor", "parakeet"],          # M7.5b4: fp32 (onnx-asr); prije int8 (sherpa-onnx)
    "parakeet-int8": ["--motor", "parakeet", "--pk-kvant", "int8"],
    # M7.5b: hibrid (Parakeet + whisper za dijelove koji ne izgledaju hrvatski) i Parakeet drukčije pripremljen
    "hibrid": ["--motor", "hibrid"],
    "parakeet-10s": ["--motor", "parakeet", "--pk-dio", "10"],
    "parakeet-bez-glasnoce": ["--motor", "parakeet", "--pk-bez-glasnoce"],
    # M7.5b4b: fp32 na dugoj snimci gubi ~1 bod više nego po rečenici — priprema dijelova (duljina, rub, rez).
    # Prvo mjerenje (#108): 30 s + rez u najdulju stanku je najbolje → zadano; ovo su usporedbe s njim.
    "parakeet-15s": ["--motor", "parakeet", "--pk-dio", "15"],
    "parakeet-20s": ["--motor", "parakeet", "--pk-dio", "20", "--pk-rez", "pohlepno"],   # do M7.5b4b zadano
    "parakeet-45s": ["--motor", "parakeet", "--pk-dio", "45"],
    "parakeet-60s": ["--motor", "parakeet", "--pk-dio", "60"],
    "parakeet-pohlepno": ["--motor", "parakeet", "--pk-rez", "pohlepno"],
    "parakeet-rub05": ["--motor", "parakeet", "--pk-rub", "0.5"],
    # M7.5b4c2: imena iz reference (velika slova usred rečenice) kao rječnik. Whisper ih dobije kao upit;
    # Parakeetu se ista zamjena po sličnosti izračuna iz transkripta „parakeet" (izvedena varijanta
    # „parakeet+imena", bez ponovne transkripcije — model je isti, mijenja se samo tekst nakon njega).
    "skupno-rjecnik": ["--nacin", "skupno", "--prompt", "{imena}"],
    "parakeet-bez-rjecnika": ["--motor", "parakeet", "--bez-rjecnika"],
    # M7.5b4c3b: Parakeet bez sigurnosne mreže (dijelovi s govorom, a bez riječi, ostaju prazni) — usporedba
    "parakeet-bez-mreze": ["--motor", "parakeet", "--bez-mreze"],
    # M7.5b4c3b2: mreža samo za ispuštene riječi (kao u #114), bez dijelova na drugom jeziku — usporedba
    "parakeet-mreza-bez-jezika": ["--motor", "parakeet", "--mreza-bez-jezika"],
    # M20.1c1: samo brzina Parakeeta fp32 (tekst mora biti isti): mali dekoder s 1 niti; uz to koder
    # sljedećeg dijela dok se ovaj dekodira; 2 niti (fizičke jezgre 4-vCPU runnera)
    "parakeet-dek1": ["--motor", "parakeet", "--pk-dek-niti", "1"],
    "parakeet-cjevovod": ["--motor", "parakeet", "--pk-dek-niti", "1", "--pk-cjevovod", "da"],
    "parakeet-niti2": ["--motor", "parakeet", "--niti", "2"],
}
BRZINA_PK = ("parakeet-dek1", "parakeet-cjevovod", "parakeet-niti2")
# nije u zadanom popisu i ne ruši mjerenje (samo upozorenja)
POKUSI = ("parakeet", "parakeet-int8", "hibrid", "parakeet-10s", "parakeet-bez-glasnoce", "parakeet-15s",
          "parakeet-20s", "parakeet-45s", "parakeet-60s", "parakeet-pohlepno", "parakeet-rub05", "skupno-rjecnik",
          "parakeet-bez-rjecnika", "parakeet-bez-mreze", "parakeet-mreza-bez-jezika") + BRZINA_PK
IZVEDENE = {"parakeet": "parakeet+imena", "skupno": "skupno+imena"}   # M7.5b4c2: rječnik nakon transkripcije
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
import parakeet  # noqa: E402
import procesor  # noqa: E402
import rjecnik  # noqa: E402
import transcribe  # noqa: E402  (M7.5b4c3b2: strani_jezik)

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


# --- M7.5b4b: gdje model griješi? -------------------------------------------------------------------------
RUB_DIJELA = 1.0      # s: riječ je „na rubu" kad je ovoliko blizu početka ili kraja dijela za model
VRSTE = ("imena", "brojke", "kratke", "ostale")


def _ref_s_vrstom(recenice):
    """[(riječ, vrsta)] reference: „imena" (veliko slovo, a nije prva riječ rečenice), „brojke" (znamenka),
    „kratke" (≤ 2 slova: je, i, u, se…), „ostale"."""
    out = []
    for r in recenice:
        izvorne = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", r["t"]))
        for k, w in enumerate(izvorne):
            for n in normaliziraj(w):
                if any(c.isdigit() for c in w):
                    v = "brojke"
                elif k > 0 and w[:1].isupper():
                    v = "imena"
                elif len(n) <= 2:
                    v = "kratke"
                else:
                    v = "ostale"
                out.append((n, v))
    return out


def poravnaj(ref, hyp):
    """Levenshtein s povratkom → [(op, i, j)]: op "ok" / "zam" / "bri" (riječ reference nedostaje, j = None) /
    "umet" (višak u transkriptu, i = None)."""
    n, m = len(ref), len(hyp)
    d = [list(range(m + 1))] + [[i] + [0] * m for i in range(1, n + 1)]
    for i in range(1, n + 1):
        ri, pret, cur = ref[i - 1], d[i - 1], d[i]
        for j in range(1, m + 1):
            cur[j] = min(pret[j] + 1, cur[j - 1] + 1, pret[j - 1] + (ri != hyp[j - 1]))
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ops.append(("ok" if ref[i - 1] == hyp[j - 1] else "zam", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(("bri", i - 1, None))
            i -= 1
        else:
            ops.append(("umet", None, j - 1))
            j -= 1
    return ops[::-1]


def vrste_pogresaka(recenice, words, dijelovi=None, rub=RUB_DIJELA):
    """Gdje su pogreške: po vrsti riječi reference (imena, brojke, kratke, ostale), spojene („preko planinskih"
    → „prekoplaninskih") i rastavljene riječi, umetnute, te na rubu dijela za model (≤ `rub` s od početka ili
    kraja) prema sredini. Pogreška riječi reference = zamjena ili brisanje; spojena riječ broji se jednom
    (njezina druga polovica nije još i brisanje)."""
    ref = _ref_s_vrstom(recenice)
    hyp = [(w, (x["s"] + x["e"]) / 2) for x in words for w in normaliziraj(x["w"])]
    ops = poravnaj([w for w, _ in ref], [w for w, _ in hyp])
    po_vrsti = {v: {"rijeci": 0, "pogresaka": 0} for v in VRSTE}
    spojene = rastavljene = umetnute = 0
    preskoci = set()
    obrisane = {i for op, i, _ in ops if op == "bri"}
    for op, i, j in ops:
        if op == "zam":
            h = hyp[j][0]
            if i + 1 in obrisane and ref[i][0] + ref[i + 1][0] == h:
                spojene += 1
                preskoci.add(i + 1)
            elif i - 1 in obrisane and ref[i - 1][0] + ref[i][0] == h:
                spojene += 1
                preskoci.add(i - 1)
            elif j + 1 < len(hyp) and hyp[j][0] + hyp[j + 1][0] == ref[i][0]:
                rastavljene += 1
            elif j > 0 and hyp[j - 1][0] + hyp[j][0] == ref[i][0]:
                rastavljene += 1
    # vrijeme svake operacije: riječ transkripta, a za brisanje najbliža prethodna (ili sljedeća) riječ
    vremena, zadnje = [], None
    for op, i, j in ops:
        if j is not None:
            zadnje = hyp[j][1]
        vremena.append(zadnje)
    sljedece = None
    for k in range(len(ops) - 1, -1, -1):
        if vremena[k] is None:
            vremena[k] = sljedece
        elif ops[k][2] is not None:
            sljedece = vremena[k]
    granice = [(float(x[0]), float(x[1])) for x in (dijelovi or [])]

    def polozaj(t):
        if not granice or t is None:
            return None
        for a, b in granice:
            if a - rub <= t <= b + rub:
                return "rub" if t - a <= rub or b - t <= rub else "sredina"
        return "izvan"

    po_polozaju, imena_krivo = {}, []
    for (op, i, j), t in zip(ops, vremena):
        greska = op in ("zam", "bri") and i not in preskoci
        if i is not None:
            v = po_vrsti[ref[i][1]]
            v["rijeci"] += 1
            v["pogresaka"] += greska
            if greska and ref[i][1] == "imena" and len(imena_krivo) < 40:   # M7.5b4c2: što rječnik ne uhvati
                imena_krivo.append(f"{ref[i][0]} → {hyp[j][0] if j is not None else '∅'}")
        else:
            umetnute += 1
        pol = polozaj(t)
        if pol:
            z = po_polozaju.setdefault(pol, {"rijeci": 0, "pogresaka": 0})
            z["rijeci"] += i is not None
            z["pogresaka"] += greska or op == "umet"
    for z in (*po_vrsti.values(), *po_polozaju.values()):
        z["udio"] = round(z["pogresaka"] / z["rijeci"], 4) if z["rijeci"] else None
    return {"po_vrsti": po_vrsti, "spojene": spojene, "rastavljene": rastavljene, "umetnute": umetnute,
            "po_polozaju": po_polozaju, "rub_s": rub, "imena_krivo": imena_krivo}


def izmisljene(negovor, words, rub=RUB_NEGOVORA):
    """Riječi transkripta čija sredina pada u dio bez riječi (±rub od ruba). → {vrsta: [riječi]}"""
    out = {n["vrsta"]: [] for n in negovor}
    for w in words:
        sred = (w["s"] + w["e"]) / 2
        for n in negovor:
            if n["s"] + rub <= sred <= n["e"] - rub:
                out[n["vrsta"]].append(w["w"])
    return out


def odjek_na_snimci(odjek, negovor, rub=RUB_NEGOVORA):
    """M16.2d: odluke o odjeku upita (obrada.odjek_upita) + gdje su: vrsta negovora („mrmljanje") ili „govor"."""
    popis = []
    for z in odjek.get("popis") or []:
        sred = (z["od"] + z["do"]) / 2
        gdje = next((n["vrsta"] for n in negovor if n["s"] - rub <= sred <= n["e"] + rub), "govor")
        popis.append({**{k: z.get(k) for k in ("od", "do", "tekst", "culo", "slicno", "odluka")}, "gdje": gdje})
    return {k: odjek.get(k) for k in ("nadeno", "zamijenjeno", "zadrzano", "izbaceno")} | {"popis": popis}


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


def argumenti(nacin, cpu=None, imena=None):
    """Argumenti varijante; {druga} = biblioteka koju CTranslate2 na ovom procesoru NE uzme sam,
    {imena} = imena iz reference kao upit („A, B, C.")."""
    cpu = cpu or procesor.podaci()
    druga = procesor.druga(procesor.zadana_biblioteka(cpu.get("proizvodjac")))
    upit = ", ".join(imena or []) + "." if imena else ""
    return [a.replace("{druga}", druga).replace("{imena}", upit) for a in VARIJANTE.get(nacin, ["--nacin", nacin])]


IMENA_DATOTEKA = "imena_reference.json"
TEKSTOVI_DATOTEKA = "tekstovi.json"     # make_fleurs_govor.py: sve rečenice FLEURS hr testa (lažne zamjene)


def imena_iz_reference(recenice):
    """Imena iz reference (kao „imena" u vrstama pogrešaka: veliko slovo, a nije prva riječ rečenice); susjedne
    takve riječi su jedno ime („Sjedinjene Američke Države"). To je gornja granica: pravi rječnik ima samo imena
    koja se ponavljaju (Markova), a ne sva imena iz snimke."""
    out = []
    for r in recenice:
        izvorne = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", r["t"]))
        skupina = []
        for k, w in enumerate(izvorne + [""]):
            if k > 0 and w[:1].isupper() and not any(c.isdigit() for c in w):
                skupina.append(w)
                continue
            if skupina:
                out.append(" ".join(skupina))
            skupina = []
    return list(dict.fromkeys(out))


def razlozi_imena(recenice, words, imena, najvise=40):
    """M7.5b4c2b: za svako ime reference koje je u transkriptu i dalje krivo — riječ transkripta kako ju je
    model napisao (veliko slovo, početak rečenice) i zašto ju rječnik nije ispravio (`rjecnik.zasto_ne`).
    → [{"ref", "hyp", "razlog"}]."""
    ref = _ref_s_vrstom(recenice)
    hyp, izvor = [], []
    for k, x in enumerate(words):
        for w in normaliziraj(x["w"]):
            hyp.append(w)
            izvor.append(k)
    tokeni = {}
    for ime in imena:
        for t in ime.split():
            for n in normaliziraj(t):
                tokeni.setdefault(n, rjecnik.core(t))
    out = []
    for op, i, j in poravnaj([w for w, _ in ref], hyp):
        if op not in ("zam", "bri") or ref[i][1] != "imena" or len(out) >= najvise:
            continue
        pojam = tokeni.get(ref[i][0], ref[i][0])
        if j is None:
            out.append({"ref": pojam, "hyp": None, "razlog": "ispušteno"})
            continue
        k = izvor[j]
        orig = rjecnik.core(words[k]["w"])
        razlog = rjecnik.zasto_ne(pojam, orig, rjecnik._pocetak(words, k)) or "više riječi / drugo"
        out.append({"ref": pojam, "hyp": orig, "razlog": razlog})
    return out


def lazne_zamjene(tekstovi, imena, najvise=15):
    """M7.5b4c2b: rječnik imena na TOČNOM tekstu (sve rečenice FLEURS hr testa) ne smije ništa mijenjati —
    svaka zamjena je lažna. Dvaput: kako je napisano i sve malim slovima (model koji ime napiše malim slovom)."""
    out = {"recenica": len(tekstovi), "imena": len(imena)}
    for kljuc, f in (("napisano", lambda t: t), ("mala_slova", str.lower)):
        zam, velika = [], 0
        for t in tekstovi:
            words = [{"w": x, "s": float(k), "e": k + 0.5} for k, x in enumerate(f(t).split())]
            for z in rjecnik.popravi_imena(words, imena)[1]:
                # „tmz" → „TMZ", „eee pc" → „Eee PC": ista slova, samo veliko slovo kratice — riječ nije kriva
                if z["iz"].lower() == z["u"].lower():
                    velika += 1
                else:
                    zam.append(z)
        out[kljuc] = {"zamjena": len(zam), "samo_velika": velika,
                      "primjeri": [f"{z['iz']} → {z['u']}" for z in zam[:najvise]]}
    return out


def jezik_na_tocnom(tekstovi, najvise=15, po=4):
    """M7.5b4c3b2: mreža za „drugi jezik" (transcribe.strani_jezik) na TOČNOM hrvatskom tekstu (sve rečenice
    FLEURS hr testa) — svaki označeni dio bi išao whisperu bez potrebe (samo vrijeme, ne točnost). Po rečenici
    i po skupini od `po` rečenica (otprilike dio modela od 30 s)."""
    oznacene, primjeri = 0, []
    for t in tekstovi:
        words = [{"w": x} for x in t.split()]
        if transcribe.strani_jezik(words):
            oznacene += 1
            if len(primjeri) < najvise:
                primjeri.append(" ".join(w["w"] for w in words
                                         if transcribe.strani_jezik([w])))
    skupine = [" ".join(tekstovi[i:i + po]) for i in range(0, len(tekstovi), po)]
    sk = sum(1 for t in skupine if transcribe.strani_jezik([{"w": x} for x in t.split()]))
    return {"recenica": len(tekstovi), "oznaceno": oznacene, "skupina": len(skupine), "skupina_oznaceno": sk,
            "primjeri": primjeri}


def ocijeni_zamjene(recenice, zamjene):
    """Je li zamjena rječnika popravila riječ? Za svaku zamjenu: rečenica reference po vremenu; „popravljeno"
    kad je novo u referenci, a staro nije, „pokvareno" obratno, inače „neodlučeno"."""
    granice = [(a["e"] + b["s"]) / 2 for a, b in zip(recenice, recenice[1:])] + [float("inf")]
    rez = {"popravljeno": 0, "pokvareno": 0, "neodluceno": 0, "pokvareni": []}
    for z in zamjene:
        i = next(k for k, g in enumerate(granice) if z["s"] <= g)
        ref = set(normaliziraj(recenice[i]["t"]))
        staro = all(w in ref for w in normaliziraj(z["iz"]))
        novo = all(w in ref for w in normaliziraj(z["u"]))
        if novo and not staro:
            rez["popravljeno"] += 1
        elif staro and not novo:
            rez["pokvareno"] += 1
            rez["pokvareni"].append(f"{z['iz']} → {z['u']}")
        else:
            rez["neodluceno"] += 1
    return rez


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
    imena_p = Path(proj) / IMENA_DATOTEKA
    imena = json.loads(imena_p.read_text(encoding="utf-8")) if imena_p.exists() else None
    p = subprocess.Popen([sys.executable, str(SCRIPTS / "transcribe.py"), str(proj), "--model", model,
                          *argumenti(nacin, imena=imena), "--device", "cpu"],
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
    imena = imena_iz_reference(ref["recenice"])
    Path(proj).mkdir(parents=True, exist_ok=True)
    (Path(proj) / IMENA_DATOTEKA).write_text(json.dumps(imena, ensure_ascii=False), encoding="utf-8")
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
    rijeci, transkripti = {}, {}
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
        if ob.get("parakeet_faze"):   # M20.1c1
            o["parakeet_faze"] = dict(ob["parakeet_faze"], parakeet_s=ob.get("parakeet_s"))
        if ob.get("hibrid"):
            o["hibrid"] = ob["hibrid"]
        if ob.get("mreza"):
            o["mreza"] = {k: v for k, v in ob["mreza"].items() if k != "popis"}
        odj = ob.get("odjek_upita") or (ob.get("mreza") or {}).get("odjek_upita")
        if odj:   # M16.2d: gdje je whisper ponovio upit i što je odlučeno (na govoru ili na glazbi / šumu)
            o["odjek_upita"] = odjek_na_snimci(odj, ref.get("negovor", []))
        rez["nacini"][nacin] = o
        rijeci[nacin] = t["words"]
        transkripti[nacin] = t
        (Path(rad) / f"transcript_{nacin}.json").write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    # M7.5b4c2: imena iz reference kao rječnik nakon transkripcije (bez ponovne transkripcije)
    for k, izv in IZVEDENE.items():
        if k not in transkripti:
            continue
        t = transkripti[k]
        words, zamjene = rjecnik.popravi_imena(t["words"], imena)
        o = dict(rez["nacini"][k])
        o.update(ocijeni(ref["recenice"], words))
        o["izvedeno"] = k
        o["zamjene"] = {"broj": len(zamjene), **ocijeni_zamjene(ref["recenice"], zamjene),
                        "primjeri": [f"{z['iz']} → {z['u']}" for z in zamjene[:12]]}
        rez["nacini"][izv] = o
        transkripti[izv] = dict(t, words=words)
    # M7.5b4b: vrste pogrešaka; whisper nema dijelove za model → rubovi prema dijelovima Parakeeta (isti govor)
    pk_dij = next((t.get("obrada", {}).get("dijelovi_modela_popis") for k, t in transkripti.items()
                   if k == "parakeet"), None) or next((t.get("obrada", {}).get("dijelovi_modela_popis")
                                                       for t in transkripti.values()
                                                       if t.get("obrada", {}).get("dijelovi_modela_popis")), None)
    for k, t in transkripti.items():
        vlastiti = t.get("obrada", {}).get("dijelovi_modela_popis")
        rez["nacini"][k]["vrste"] = vrste_pogresaka(ref["recenice"], t["words"], vlastiti or pk_dij)
        rez["nacini"][k]["vrste"]["dijelovi"] = "vlastiti" if vlastiti else ("parakeet" if pk_dij else None)
        if vlastiti:
            rez["nacini"][k]["dijelova_modela"] = len(vlastiti)
    if {"serijski", "skupno"} <= set(rijeci):
        a = [w for w, _ in hyp_rijeci(rijeci["serijski"])]
        b = [w for w, _ in hyp_rijeci(rijeci["skupno"])]
        rez["skupno_prema_serijskom"] = round(wer(a, b), 4)
    usp = usporedba_motora(rez["nacini"])
    if usp:
        rez["parakeet_prema_whisperu"] = usp
    pokusi = {k: u for k in POKUSI if k != "parakeet" and (u := usporedba_motora(rez["nacini"], k))}
    if pokusi:
        rez["pokusi_prema_whisperu"] = pokusi
    wh = "skupno" if "skupno" in transkripti else "serijski"
    if "parakeet" in transkripti and wh in transkripti \
            and transkripti["parakeet"].get("obrada", {}).get("dijelovi_modela_popis"):
        rez["simulacija_hibrida"] = simulacija_hibrida(ref["recenice"], transkripti["parakeet"],
                                                       transkripti[wh], whisper=wh)
    zad, dr = (rez["nacini"].get(k) or {} for k in ("skupno", "skupno-druga-biblioteka"))
    if zad.get("brzina") and dr.get("brzina"):
        rez["druga_biblioteka"] = {"zadana": zad.get("biblioteka"), "druga": dr.get("biblioteka"),
                                   "ubrzanje": round(dr["brzina"] / zad["brzina"], 2)}
    bp = brzina_parakeeta(rez["nacini"], rijeci)
    if bp:
        rez["brzina_parakeeta"] = bp
    pz = pravilo_zadano(rez["nacini"])
    if pz:
        rez["pravilo_zadano"] = pz
    # M7.5b4b: isto pravilo za svaku pripremu fp32 Parakeeta (koja bi mogla postati zadana)
    pv = {k: p for k in rez["nacini"] if k.startswith("parakeet-") and k not in ("parakeet-int8",)
          and (p := pravilo_zadano(rez["nacini"], k))}
    if pv:
        rez["pravilo_varijante"] = pv
    rj = usporedba_rjecnika(rez["nacini"], transkripti, ref["recenice"], imena)
    if rj:
        for k in ("parakeet+imena", "skupno+imena"):
            if k in transkripti:
                rj.setdefault("razlozi", {})[k] = razlozi_imena(ref["recenice"], transkripti[k]["words"], imena)
        tekstovi_p = Path(govor_dir) / TEKSTOVI_DATOTEKA
        if tekstovi_p.exists():
            rj["lazne"] = lazne_zamjene(json.loads(tekstovi_p.read_text(encoding="utf-8")), imena)
        rez["rjecnik"] = rj
    tekstovi_p = Path(govor_dir) / TEKSTOVI_DATOTEKA
    if tekstovi_p.exists() and any(o.get("mreza") for o in rez["nacini"].values()):
        rez["mreza_tocno"] = jezik_na_tocnom(json.loads(tekstovi_p.read_text(encoding="utf-8")))
    rez["presuda"] = presuda(rez)
    return rez


def usporedba_rjecnika(nacini, transkripti, recenice, imena):
    """M7.5b4c2: što imena iz reference kao rječnik daju Parakeetu (zamjena nakon transkripcije) i whisperu
    (upit; i zamjena nakon), i koliko zadani rječnik (rjecnik.txt, Markova imena) krivo mijenja na snimci
    bez tih imena."""
    def imena_udio(k):
        v = (nacini.get(k) or {}).get("vrste", {}).get("po_vrsti", {}).get("imena")
        return v.get("udio") if v else None

    out = {"imena_u_rjecniku": len(imena), "parovi": []}
    for prije, poslije, kako in (("parakeet", "parakeet+imena", "nakon transkripcije"),
                                 ("skupno", "skupno-rjecnik", "upit"),
                                 ("skupno", "skupno+imena", "nakon transkripcije")):
        if prije in nacini and poslije in nacini:
            a, b = nacini[prije], nacini[poslije]
            out["parovi"].append({"prije": prije, "poslije": poslije, "kako": kako,
                                  "imena_prije": imena_udio(prije), "imena_poslije": imena_udio(poslije),
                                  "wer_prije": a["wer"], "wer_poslije": b["wer"], "zamjene": b.get("zamjene")})
    zad = (transkripti.get("parakeet") or {}).get("obrada", {}).get("rjecnik")
    if zad:
        out["zadani_rjecnik"] = {"imena": zad.get("imena"), "zamjena": zad.get("zamjena"),
                                 "primjeri": [f"{z['iz']} → {z['u']}" for z in zad.get("zamjene", [])[:10]]}
    wh = "skupno-rjecnik" if "skupno-rjecnik" in nacini else None
    if "parakeet+imena" in nacini and wh:
        out["parakeet_prema_whisperu_s_imenima"] = round(nacini["parakeet+imena"]["wer"] - nacini[wh]["wer"], 4)
    return out if out["parovi"] or zad else None


# M7.5b4: Parakeet (fp32) postaje zadan za dugu snimku tek kad je na OBA sustava ovo ispunjeno
PRAVILO_WER_BODOVA = 0.02
PRAVILO_UBRZANJE = 2.0
PRAVILO_RAM_GB = 4.0


def brzina_parakeeta(nacini, rijeci):
    """M20.1c1: kamo ide vrijeme Parakeeta fp32 (značajke / koder / dekoder) i koliko varijante samo za brzinu
    ubrzaju prepoznavanje prema zadanom „parakeet” na istom stroju; tekst mora biti isti (riječi = riječi)."""
    if "parakeet" not in nacini or not (nacini["parakeet"].get("parakeet_faze") or {}).get("parakeet_s"):
        return None
    osnova = nacini["parakeet"]["parakeet_faze"]["parakeet_s"]
    redovi = []
    for k in ("parakeet",) + BRZINA_PK:
        f = (nacini.get(k) or {}).get("parakeet_faze")
        if not f or not f.get("parakeet_s"):
            continue
        poz = f.get("dekoder_poziva") or 0
        isti = None
        if k != "parakeet" and k in rijeci and "parakeet" in rijeci:
            isti = [w for w, _ in hyp_rijeci(rijeci[k])] == [w for w, _ in hyp_rijeci(rijeci["parakeet"])]
        redovi.append({"nacin": k, **{x: f.get(x) for x in ("parakeet_s", "znacajke_s", "koder_s", "dekoder_s",
                                                            "dekoder_poziva", "niti", "dek_niti", "cjevovod")},
                       "ms_po_pozivu": round(f["dekoder_s"] * 1000 / poz, 2) if poz else None,
                       "ubrzanje": round(osnova / f["parakeet_s"], 3), "isti_tekst": isti})
    return redovi


def tablica_brzine_parakeeta(rez):
    bp = rez.get("brzina_parakeeta")
    if not bp:
        return []
    red = ["", "#### Brzina Parakeeta fp32 (M20.1c1): značajke / koder / dekoder", "",
           "| način | niti (dekoder) | cjevovod | prepoznavanje | značajke | koder | dekoder | poziva dekodera | "
           "ms / poziv | ubrzanje | isti tekst |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in bp:
        isti = "–" if r["isti_tekst"] is None else ("da" if r["isti_tekst"] else "**ne**")
        red.append(f"| {r['nacin']} | {r['niti']} ({r['dek_niti']}) | {'da' if r['cjevovod'] else 'ne'} | "
                   f"{_br(r['parakeet_s'], 0)} s | {_br(r['znacajke_s'], 0)} s | {_br(r['koder_s'], 0)} s | "
                   f"{_br(r['dekoder_s'], 0)} s | {r['dekoder_poziva']} | {_br(r['ms_po_pozivu'], 2)} | "
                   f"{_br(r['ubrzanje'], 2)}× | {isti} |")
    red += ["", "Prepoznavanje = sve dijelove modela (bez VAD-a, učitavanja i mreže); u cjevovodu se koder i dekoder "
                "preklapaju, pa zbroj može biti veći od prepoznavanja."]
    return red


def pravilo_zadano(nacini, motor="parakeet"):
    """{ok, wer_razlika, ubrzanje, ram_gb, razlozi[]} za pravilo „≤ 2 boda WER-a od whispera skupno, ≥ 2× brže,
    RAM ≤ 4 GB" ili None kad nema oba načina."""
    u = usporedba_motora(nacini, motor)
    if not u:
        return None
    ram = nacini[motor].get("ram_gb")
    raz = []
    if u["wer_razlika"] > PRAVILO_WER_BODOVA:
        raz.append(f"WER +{_br(u['wer_razlika'] * 100)} bodova > {_br(PRAVILO_WER_BODOVA * 100, 0)}")
    if not u["ubrzanje"] or u["ubrzanje"] < PRAVILO_UBRZANJE:
        raz.append(f"brzina {_br(u['ubrzanje'], 1)}× < {_br(PRAVILO_UBRZANJE, 0)}×")
    if ram is None or ram > PRAVILO_RAM_GB:
        raz.append(f"RAM {_br(ram)} GB > {_br(PRAVILO_RAM_GB, 0)} GB")
    return {"motor": motor, "ok": not raz, "wer_razlika": u["wer_razlika"], "ubrzanje": u["ubrzanje"],
            "ram_gb": ram, "razlozi": raz}


def usporedba_motora(nacini, motor="parakeet"):
    """Pokus (Parakeet, hibrid…) prema whisperu (skupno, inače serijski): koliko je brži i koliko
    točniji/netočniji (WER bodovi)."""
    pk = nacini.get(motor)
    wh = nacini.get("skupno") or nacini.get("serijski")
    if not pk or not wh:
        return None
    return {"whisper": "skupno" if nacini.get("skupno") else "serijski",
            "ubrzanje": round(pk["brzina"] / wh["brzina"], 2) if pk.get("brzina") and wh.get("brzina") else None,
            "wer_razlika": round(pk["wer"] - wh["wer"], 4),
            "wer_bez_kvacica_razlika": round(pk["wer_bez_kvacica"] - wh["wer_bez_kvacica"], 4)}


# --- M7.5b: koje dijelove Parakeeta dati whisperu? --------------------------------------------------------
# Odluka je samo na tekstu Parakeeta (parakeet.ocijeni_dio), pa se pravila mogu usporediti bez ponovne
# transkripcije: za svaki dio Parakeeta uzmu se riječi reference, Parakeeta i whispera (cijela snimka, isti
# govor) koje padaju u njega, pa se za svako pravilo zbroji pogreška (Parakeet za dobre dijelove, whisper za
# ostale). To je procjena (whisper na cijeloj snimci ≠ whisper na dijelu); pravi hibrid mjeri varijanta „hibrid".
PRAVILA_HIBRIDA = {
    # ime: argumenti za parakeet.ocijeni_dio (pragovi 0 = isključeno); dodaje se znak po znak
    "samo prazni": dict(znakovi=False, p_prag=0, rijeci_u_s=0),
    "slova": dict(rijeci=False, slabih=0, p_prag=0, rijeci_u_s=0),
    "slova + riječi": dict(slabih=0, p_prag=0, rijeci_u_s=0),
    "+ slabi znakovi": dict(p_prag=0, rijeci_u_s=0),
    "+ premalo riječi": dict(p_prag=0),
    "+ p < 0,5": dict(p_prag=0.5),
    "+ p < 0,6 (zadano)": dict(),
    "+ p < 0,7": dict(p_prag=0.7),
    "+ p < 0,8": dict(p_prag=0.8),
    "+ p < 0,9": dict(p_prag=0.9),
    "samo p < 0,7": dict(znakovi=False, p_prag=0.7, rijeci_u_s=0),
    "samo p < 0,8": dict(znakovi=False, p_prag=0.8, rijeci_u_s=0),
}
P_RAZREDI = (0.5, 0.6, 0.7, 0.8, 0.9)


def _u_dijelu(od, do, s, e):
    return od <= (s + e) / 2 < do


def dijelovi_s_rijecima(recenice, pk, wh_words):
    """Za svaki dio Parakeeta: {od, do, ref[], pk[], wh[], words (Parakeet), p, razlog} + riječi reference
    izvan svih dijelova (Parakeet ih nije ni pokušao — VAD)."""
    dijelovi = [d for d in pk["obrada"]["dijelovi_modela_popis"]]
    out = [{"od": d[0], "do": d[1], "ref": [], "pk": [], "wh": [], "words": [], "p": d[3], "razlog": d[2]}
           for d in dijelovi]
    izvan = 0

    def nadji(s, e):
        return next((x for x in out if _u_dijelu(x["od"], x["do"], s, e)), None)

    for r in recenice:
        x = nadji(r["s"], r["e"])
        n = normaliziraj(r["t"])
        if x is None:
            izvan += len(n)
        else:
            x["ref"] += n
    for w in pk["words"]:
        x = nadji(w["s"], w["e"])
        if x is not None:
            x["pk"] += normaliziraj(w["w"])
            x["words"].append(w)
    for w in wh_words:
        x = nadji(w["s"], w["e"])
        if x is not None:
            x["wh"] += normaliziraj(w["w"])
    for x in out:
        x["e_pk"] = udaljenost(x["ref"], x["pk"])
        x["e_wh"] = udaljenost(x["ref"], x["wh"])
    return out, izvan


def simulacija_hibrida(recenice, pk, wh, whisper="skupno", pravila=None):
    """Procjena hibrida za svako pravilo + razlozi zadanog pravila + razredi vjerojatnosti."""
    pravila = pravila or PRAVILA_HIBRIDA
    dij, izvan = dijelovi_s_rijecima(recenice, pk, wh["words"])
    nref = sum(len(x["ref"]) for x in dij) + izvan
    govor = sum(x["do"] - x["od"] for x in dij) or 1.0
    t_pk = (pk.get("obrada") or {}).get("sekundi")
    t_wh = (wh.get("obrada") or {}).get("sekundi")

    def red(ime, odabrani):
        e = izvan + sum(x["e_wh"] if odabrani[k] else x["e_pk"] for k, x in enumerate(dij))
        ud = sum(odabrani) / max(1, len(dij))
        ug = sum(x["do"] - x["od"] for k, x in enumerate(dij) if odabrani[k]) / govor
        procjena = round(t_pk + ug * t_wh, 1) if t_pk and t_wh else None
        return {"pravilo": ime, "wer": round(e / max(1, nref), 4), "udio_dijelova": round(ud, 3),
                "udio_govora": round(ug, 3), "sekundi_procjena": procjena}

    redovi = [red("nijedan (samo Parakeet)", [False] * len(dij))]
    for ime, kw in pravila.items():
        redovi.append(red(ime, [parakeet.ocijeni_dio(x["words"], x["do"] - x["od"], **kw) is not None for x in dij]))
    redovi.append(red(f"svi (samo {whisper})", [True] * len(dij)))
    redovi.append(red("najbolje moguće (gdje je whisper bolji)", [x["e_wh"] < x["e_pk"] for x in dij]))

    razlozi = {}
    for x in dij:
        r = parakeet.ocijeni_dio(x["words"], x["do"] - x["od"]) or "dobar"
        z = razlozi.setdefault(r, {"dijelova": 0, "rijeci_ref": 0, "e_pk": 0, "e_wh": 0})
        z["dijelova"] += 1
        z["rijeci_ref"] += len(x["ref"])
        z["e_pk"] += x["e_pk"]
        z["e_wh"] += x["e_wh"]
    for z in razlozi.values():
        n = max(1, z.pop("rijeci_ref"))
        z["wer_pk"], z["wer_wh"] = round(z.pop("e_pk") / n, 4), round(z.pop("e_wh") / n, 4)

    razredi = []
    granice = (0.0, *P_RAZREDI, 1.01)
    for a, b in zip(granice, granice[1:]):
        xs = [x for x in dij if x["p"] is not None and a <= x["p"] < b
              and parakeet.ocijeni_dio(x["words"], x["do"] - x["od"], p_prag=0, rijeci_u_s=0) is None]
        n = max(1, sum(len(x["ref"]) for x in xs))
        razredi.append({"p": f"{a:.1f}–{min(b, 1.0):.1f}".replace(".", ","), "dijelova": len(xs),
                        "wer_pk": round(sum(x["e_pk"] for x in xs) / n, 4) if xs else None,
                        "wer_wh": round(sum(x["e_wh"] for x in xs) / n, 4) if xs else None})
    losi = sorted((x for x in dij if x["e_pk"] > x["e_wh"] + 3),
                  key=lambda x: (x["razlog"] is not None, x["e_wh"] - x["e_pk"]))   # prvo propušteni
    primjeri = [{"od": x["od"], "razlog": x["razlog"], "p": x["p"], "pk": " ".join(x["pk"])[:160],
                 "ref": " ".join(x["ref"])[:160]} for x in losi[:8]]
    return {"whisper": whisper, "dijelova": len(dij), "rijeci_izvan": izvan, "pravila": redovi,
            "razlozi": razlozi, "razredi_p": razredi, "promaseni": primjeri}


def presuda(rez):
    """{ok, razlozi[], upozorenja[], preporuka}. Crveno samo za ono što je sigurno greška; ostalo upozorenje."""
    n = rez["nacini"]
    razlozi, upoz = [], []
    for k, o in n.items():
        zadani = k in ZADANI
        if k in POKUSI or o.get("izvedeno"):   # pokus drugog motora / izvedena varijanta: samo upozorenje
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


def tablica_mreze(rez):
    """M7.5b4c3b: sigurnosna mreža Parakeeta — koliko dijelova je išlo whisperu, zašto, koliko vremena, i
    usporedba s Parakeetom bez mreže (WER, ispuštene rečenice, brzina)."""
    red = []
    for k, o in rez["nacini"].items():
        m = o.get("mreza")
        if not m or o.get("izvedeno"):
            continue
        raz = ", ".join(f"{r} {n}" for r, n in sorted((m.get("razlozi") or {}).items(), key=lambda x: -x[1])) or "–"
        red += ["", f"#### Sigurnosna mreža ({k})", "",
                f"Whisperu {m['dijelova']} od {m['od']} dijelova ({raz}; {_br(m['govor_s'] / 60, 1)} min govora), "
                f"dopunjeno {m['zamijenjeno']} ({m['rijeci_prije']} → {m['rijeci_poslije']} riječi); whisper "
                f"{_br(m['whisper_s'], 0)} s + učitavanje {_br(m['ucitavanje_s'], 0)} s."
                + (f" Popravak rupa nakon mreže (M7.5b4c3b3): {m['popravak']['rupa']} rupa, "
                   f"{_br(m['popravak']['sekundi'], 0)} s govora, +{m['popravak']['rijeci']} riječi za "
                   f"{_br(m.get('popravak_s') or 0, 0)} s." if m.get("popravak") else "")
                + (f" **Whisper se nije mogao učitati:** {m['greska'][:120]}" if m.get("greska") else "")]
        usp = [(f"{k}-mreza-bez-jezika", "mreža bez drugog jezika"), (f"{k}-bez-mreze", "bez mreže")]
        usp = [(ime, opis, rez["nacini"][ime]) for ime, opis in usp if ime in rez["nacini"]]
        if usp:
            red += ["", "| | WER | ispuštene rečenice | × stvarno | RAM vrh |", "|---|---|---|---|---|",
                    f"| {k} (puna mreža) | {_pc(o.get('wer'))} | {_pc(o.get('ispustene'))} | "
                    f"{_br(o.get('brzina'), 2)}× | {_gb_txt(o)} |"]
            for ime, opis, x in usp:
                red.append(f"| {ime} ({opis}) | {_pc(x.get('wer'))} | {_pc(x.get('ispustene'))} | "
                           f"{_br(x.get('brzina'), 2)}× | {_gb_txt(x)} |")
    jt = rez.get("mreza_tocno")
    if jt and red:
        red += ["", f"**„Drugi jezik\" na točnom tekstu** (sve {jt['recenica']} rečenice FLEURS hr testa; svaka "
                    f"označena bi bez potrebe išla whisperu): {jt['oznaceno']} rečenica, {jt['skupina_oznaceno']} od "
                    f"{jt['skupina']} skupina po 4 rečenice (~ dio od 30 s)."
                + (" Riječi: " + "; ".join(jt["primjeri"]) if jt["primjeri"] else "")]
    return red


def _gb_txt(o):
    """Vrh RAM-a varijante (mjerenje ga sprema kao ram_gb ili ram_mb, ovisno o poslu)."""
    if o.get("ram_gb") is not None:
        return f"{_br(o['ram_gb'], 1)} GB"
    if o.get("ram_mb") is not None:
        return f"{_br(o['ram_mb'] / 1024, 1)} GB"
    return "–"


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
        for z in (o.get("odjek_upita") or {}).get("popis") or []:
            red += ["", f"Odjek upita ({k}, {z['gdje']}, {z['od']:.1f}–{z['do']:.1f} s): „{z['tekst']}“ → bez upita "
                        f"„{z['culo']}“ (sličnost {z['slicno']}) · {z['odluka']}"]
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
    if rez.get("pokusi_prema_whisperu"):
        for k, u in rez["pokusi_prema_whisperu"].items():
            x, dw = u.get("ubrzanje"), u["wer_razlika"]
            red += ["", f"{k} prema whisperu ({u['whisper']}): " + (f"{_br(x, 1)}× {'brži' if x >= 1 else 'sporiji'}, "
                                                                   if x else "")
                    + f"WER {'+' if dw >= 0 else '−'}{_br(abs(dw) * 100)} bodova."]
    if rez.get("pravilo_zadano"):
        pz = rez["pravilo_zadano"]
        red += ["", f"**Pravilo za zadano (M7.5b4, {pz['motor']}): "
                    + ("ispunjeno na ovom sustavu**" if pz["ok"] else "nije ispunjeno** — " + "; ".join(pz["razlozi"]))
                    + " (≤ 2 boda WER-a od whispera, ≥ 2× brže, RAM ≤ 4 GB; vrijedi tek kad je ispunjeno na oba sustava)."]
    red += tablica_brzine_parakeeta(rez)
    if rez.get("pravilo_varijante"):
        red += ["", "Pravilo za zadano po pripremi Parakeeta (M7.5b4b): " + "; ".join(
            f"{k} {'**ispunjeno**' if p['ok'] else 'ne'} (WER {'+' if p['wer_razlika'] >= 0 else '−'}"
            f"{_br(abs(p['wer_razlika']) * 100)}, {_br(p['ubrzanje'], 1)}×)"
            for k, p in rez["pravilo_varijante"].items()) + "."]
    rj = rez.get("rjecnik")
    if rj:
        red += ["", f"#### Rječnik imena (M7.5b4c2): {rj['imena_u_rjecniku']} imena iz reference kao rječnik "
                    "(gornja granica — pravi rječnik ima samo imena koja se ponavljaju)", "",
                "| prije → poslije | kako | imena pogrešno | WER | zamjena (popravljeno / pokvareno / neodlučeno) |",
                "|---|---|---|---|---|"]
        for p in rj["parovi"]:
            z = p.get("zamjene")
            z_txt = f"{z['broj']} ({z['popravljeno']} / {z['pokvareno']} / {z['neodluceno']})" if z else "–"
            red.append(f"| {p['prije']} → {p['poslije']} | {p['kako']} | {_pc(p['imena_prije'])} → "
                       f"{_pc(p['imena_poslije'])} | {_pc(p['wer_prije'])} → {_pc(p['wer_poslije'])} | {z_txt} |")
        for p in rj["parovi"]:
            z = p.get("zamjene") or {}
            if z.get("primjeri"):
                red += ["", f"Zamjene ({p['poslije']}): " + "; ".join(z["primjeri"])]
            if z.get("pokvareni"):
                red += ["", f"Pokvareno ({p['poslije']}): " + "; ".join(z["pokvareni"][:10])]
        razl = (rj.get("razlozi") or {}).get("parakeet+imena")
        if razl:
            po = {}
            for x in razl:
                po[x["razlog"].split(" (")[0]] = po.get(x["razlog"].split(" (")[0], 0) + 1
            red += ["", "Imena i dalje krivo (parakeet+imena, referenca → riječ transkripta [zašto nije ispravljeno]): "
                    + "; ".join(f"{x['ref']} → {x['hyp'] or '∅'} [{x['razlog']}]" for x in razl),
                    "", "Zašto (parakeet+imena): " + ", ".join(f"{k} {v}" for k, v in
                                                                 sorted(po.items(), key=lambda kv: -kv[1]))]
        for k in ("skupno-rjecnik",) if razl else ("parakeet+imena", "skupno-rjecnik"):
            ik = ((rez["nacini"].get(k) or {}).get("vrste") or {}).get("imena_krivo")
            if ik:
                red += ["", f"Imena i dalje krivo ({k}, referenca → transkript): " + "; ".join(ik)]
        lz = rj.get("lazne")
        if lz:
            red += ["", f"**Lažne zamjene na točnom tekstu** (svih {lz['recenica']} rečenica FLEURS hr testa, "
                        f"{lz['imena']} imena u rječniku; mora biti 0): kako je napisano "
                        f"{lz['napisano']['zamjena']}, sve malim slovima {lz['mala_slova']['zamjena']} "
                        f"(+ samo veliko slovo kratice: {lz['napisano'].get('samo_velika', 0)} / "
                        f"{lz['mala_slova'].get('samo_velika', 0)})"]
            for kljuc in ("napisano", "mala_slova"):
                if lz[kljuc]["primjeri"]:
                    red += ["", f"Lažne ({kljuc}): " + "; ".join(lz[kljuc]["primjeri"])]
        zr = rj.get("zadani_rjecnik")
        if zr:
            red += ["", f"Zadani rječnik (rjecnik.txt, {zr['imena']} imena) na ovoj snimci promijenio je "
                        f"{zr['zamjena']} riječi" + (": " + "; ".join(zr["primjeri"]) if zr["primjeri"] else
                                                     " (nijedna od tih imena nije u snimci, pa je 0 ispravno).")]
        if "parakeet_prema_whisperu_s_imenima" in rj:
            d = rj["parakeet_prema_whisperu_s_imenima"]
            red += ["", f"S imenima u rječniku: Parakeet prema whisperu (upit) WER {'+' if d >= 0 else '−'}"
                        f"{_br(abs(d) * 100)} bodova."]
    vr = {k: o["vrste"] for k, o in rez["nacini"].items() if o.get("vrste")}
    if vr:
        def _st(z):
            return "–" if not z or not z.get("rijeci") else f"{_pc(z['udio'])} ({z['pogresaka']}/{z['rijeci']})"
        red += ["", "#### Gdje su pogreške? (udio pogrešnih riječi reference; rub = ≤ 1 s od početka ili kraja "
                    "dijela za model, za whisper dijelovi Parakeeta)", "",
                "| način | dijelova | imena | brojke | kratke (≤ 2 slova) | ostale | spojene | rastavljene | umetnute "
                "| na rubu dijela | u sredini |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for k, v in vr.items():
            pv, pp = v["po_vrsti"], v["po_polozaju"]
            red.append(f"| {k} | {rez['nacini'][k].get('dijelova_modela') or '–'} | {_st(pv['imena'])} | "
                       f"{_st(pv['brojke'])} | {_st(pv['kratke'])} | {_st(pv['ostale'])} | {v['spojene']} | "
                       f"{v['rastavljene']} | {v['umetnute']} | {_st(pp.get('rub'))} | {_st(pp.get('sredina'))} |")
    for k, o in rez["nacini"].items():
        h = o.get("hibrid")
        if h:
            raz = ", ".join(f"{r} {n}" for r, n in sorted(h.get("razlozi", {}).items(), key=lambda x: -x[1]))
            red += ["", f"{k}: whisperu {h['whisperu']} od {h['dijelova']} dijelova "
                        f"({_br(h['whisperu_s'] / max(1, h['govor_s']) * 100, 0)} % govora; {raz or '–'}); "
                        f"Parakeet {_br(h['parakeet_s'], 0)} s + whisper {_br(h['whisper_s'], 0)} s "
                        f"(+ učitavanje {_br(h['whisper_ucitavanje_s'], 0)} s)."]
    red += tablica_mreze(rez)
    sim = rez.get("simulacija_hibrida")
    if sim:
        red += ["", f"#### Hibrid: koje dijelove dati whisperu? (procjena iz Parakeeta i whispera {sim['whisper']}, "
                    f"{sim['dijelova']} dijelova)", "",
                "| pravilo | WER | dijelova whisperu | govora whisperu | vrijeme (procjena) |", "|---|---|---|---|---|"]
        red += [f"| {r['pravilo']} | {_pc(r['wer'])} | {_pc(r['udio_dijelova'])} | {_pc(r['udio_govora'])} | "
                f"{_br(r['sekundi_procjena'], 0)} s |" for r in sim["pravila"]]
        red += ["", "| razlog (zadano pravilo) | dijelova | WER Parakeet | WER whisper |", "|---|---|---|---|"]
        red += [f"| {r} | {z['dijelova']} | {_pc(z['wer_pk'])} | {_pc(z['wer_wh'])} |"
                for r, z in sorted(sim["razlozi"].items(), key=lambda x: -x[1]["dijelova"])]
        red += ["", "| p (dijelovi bez drugih znakova) | dijelova | WER Parakeet | WER whisper |", "|---|---|---|---|"]
        red += [f"| {r['p']} | {r['dijelova']} | {_pc(r['wer_pk'])} | {_pc(r['wer_wh'])} |" for r in sim["razredi_p"]]
        if sim["promaseni"]:
            red += ["", "Dijelovi gdje je Parakeet bitno lošiji od whispera (prvo oni koje zadano pravilo propušta = „dobar”):", ""]
            red += [f"- [{_br(x['od'], 0)} s, {x['razlog'] or 'dobar'}, p {_br(x['p'], 2)}] {x['ref']} → _{x['pk']}_"
                    for x in sim["promaseni"]]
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
