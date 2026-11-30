"""Korak 2: lokalna transkripcija (faster-whisper) s vremenom svake riječi.

Prvo pokretanje skida model (~1,6 GB za large-v3-turbo), poslije radi bez interneta.

  python transcribe.py shofe_projekt
  python transcribe.py shofe_projekt --model medium      (brže, malo lošije)
  python transcribe.py shofe_projekt --nacin serijski    (bez skupne obrade, najmanje RAM-a)

Duga snimka (≥ 5 min, epizoda) na procesoru ide **skupno** (BatchedInferencePipeline): govorni dijelovi
(VAD) obrađuju se po nekoliko odjednom (M7.1a). Koliko odjednom ovisi o slobodnom RAM-u; ako memorije ipak
ponestane, transkripcija sama krene ispočetka serijski.
Za dugu snimku ispisuje se tijek (postotak, preostalo vrijeme) umjesto svake rečenice.

Popravak rupa (M7.1d): whisper zna u prozoru od 30 s stati ranije i preskočiti 3–5 rečenica zaredom
(mjerenje M7.1c/d: 4–12 % rečenica, u oba načina). Nakon transkripcije Shofe usporedi govor koji je našao VAD
s riječima i svaki dio govora bez teksta (≥ 1,2 s) transkribira ponovno, zasebno. `--bez-popravka` = staro.
Dijagnoza (preskočeni „tihi" prozori, ponovna dekodiranja): okolina SHOFE_DIJAGNOZA=1.
"""
import argparse
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from common import die, ffmpeg, fmt_time, save_json

SAMPLE_RATE = 16000
NACINI = ("auto", "serijski", "skupno")
SKUPNO_OD = 300.0      # auto: skupna obrada za snimke od 5 min naviše (reel ostaje kao prije)
DUGA_OD = 300.0        # od te duljine ispisuje se tijek umjesto teksta svake rečenice
TIJEK_SVAKIH = 120.0   # ispis tijeka: svakih 10 % ili 2 min (sat od 60 min = ~10–30 redaka)
SKUPINA_CPU_NAJVISE = 4  # M7.1c/d: na procesoru skupina nije brža od serijskog, samo troši RAM (+0,2 GB/dio)


def load_audio(path, sr=SAMPLE_RATE):
    """Decode audio with our own ffmpeg to mono float32 at `sr` Hz.

    faster-whisper's own decoder uses PyAV, whose API changes between releases
    (av 17+ dropped `metadata_errors`, breaking faster-whisper 1.2.x). ffmpeg is
    already a hard requirement, so we decode here and pass a numpy array.
    """
    import numpy as np

    cmd = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-map", "0:a:0", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        die(f"ffmpeg ne može pročitati zvuk iz {path}: {r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


def vocabulary_prompt(model=None):
    """Pojmovi iz rječnika (rjecnik.txt + ručno dodani + naučeni) kao početni upit, ≤ 200 tokena."""
    import rjecnik
    count = None
    tok = getattr(model, "hf_tokenizer", None)
    if tok is not None:
        try:
            tok.encode(" test", add_special_tokens=False)
            count = lambda s: len(tok.encode(" " + s, add_special_tokens=False).ids)  # noqa: E731
        except Exception:  # noqa: BLE001  (druga inačica tokenizera: procjena po znakovima)
            count = None
    return rjecnik.build_prompt(rjecnik.prompt_terms(), count)


def slobodni_ram_gb():
    """Slobodna (raspoloživa) radna memorija u GB, ili None kad se ne da izmjeriti."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.ullAvailPhys / 1024 ** 3
            return None
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 ** 2
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return None


def broj_niti(logickih=None):
    """Niti za procesor. faster-whisper sam uzme 4; laptop sa 6–8 jezgri tako ostaje napola prazan.
    Logičkih jezgri je obično 2× više od fizičkih (hyper-threading), a whisper najbrže radi s fizičkima."""
    n = logickih if logickih is not None else (os.cpu_count() or 4)
    return max(1, min(n, max(4, n // 2)))


def odaberi_nacin(nacin, trajanje, uredaj, ram_gb):
    """(način, koliko odjednom). Skupno na procesoru: 4 uz ≥ 4,5 GB slobodnog RAM-a, 2 uz ≥ 3 GB; NVIDIA 8.
    Na procesoru (M7.1c, 4 vCPU) skupina 8 nije brža od serijskog (0,87–1,04×), a troši +1,2–1,7 GB RAM-a
    (turbo int8: ~2 GB serijski, ~3,8 GB po 8) → najviše 4."""
    if nacin == "serijski":
        return "serijski", 1
    if uredaj == "cuda":
        skupina = 8
    elif ram_gb is None:
        skupina = 4
    elif ram_gb >= 4.5:
        skupina = 4
    elif ram_gb >= 3:
        skupina = 2
    else:
        skupina = 1
    if uredaj != "cuda":
        skupina = min(skupina, SKUPINA_CPU_NAJVISE)
    if nacin == "skupno":
        return "skupno", max(2, skupina)
    if trajanje < SKUPNO_OD or skupina < 2:
        return "serijski", 1
    return "skupno", skupina


def load_model(name, device, niti):
    from faster_whisper import WhisperModel

    if device in ("auto", "cuda"):
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                return WhisperModel(name, device="cuda", compute_type="float16"), "cuda"
        except Exception as e:
            if device == "cuda":
                print(f"CUDA ne radi ({e}), prelazim na procesor.")
    return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=niti), "cpu"


def je_nestasica_memorije(e):
    if isinstance(e, MemoryError):
        return True
    t = str(e).lower()
    return any(k in t for k in ("bad_alloc", "out of memory", "cannot allocate", "failed to allocate", "not enough memory"))


def fmt_trajanje(s):
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s} s"
    m = (s + 30) // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


class Tijek:
    """Za dugu snimku: „[ 42 %] 25:10 od 60:00 · još ~8 min" svakih 10 % ili 2 min."""

    def __init__(self, trajanje, ispis=print, sat=time.time):
        self.trajanje, self.ispis, self.sat = trajanje, ispis, sat
        self.t0 = sat()
        self.zadnji_t, self.zadnji_p = self.t0, 0.0

    def javi(self, do_sekunde):
        if self.trajanje <= 0:
            return
        p = min(1.0, max(0.0, do_sekunde / self.trajanje))
        sad = self.sat()
        if p < 1.0 and sad - self.zadnji_t < TIJEK_SVAKIH and p - self.zadnji_p < 0.10:
            return
        if p <= self.zadnji_p:
            return
        self.zadnji_t, self.zadnji_p = sad, p
        proslo = sad - self.t0
        jos = f" · još ~{fmt_trajanje(proslo * (1 - p) / p)}" if 0.03 <= p < 1.0 and proslo > 0 else ""
        self.ispis(f"  [{p * 100:3.0f} %] {fmt_time(do_sekunde)[:-3]} od {fmt_time(self.trajanje)[:-3]}{jos}",
                   flush=True)


RUPA_BAREM = 1.2       # dio govora (VAD) bez ijedne riječi barem ovoliko sekundi → ponovna transkripcija
RUPA_RUB = 0.3         # riječ „pokriva" i 0,3 s oko sebe (stanke među riječima, netočna vremena)
RUPA_SPOJI = 0.6       # rupe bliže od ovoga idu u jedan komad
RUPA_OKVIR = 0.25      # zvuk oko rupe koji se doda (da prva i zadnja riječ ne budu odrezane)


def _spoji(intervali, razmak):
    out = []
    for a, b in sorted(intervali):
        if out and a - out[-1][1] <= razmak:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def nadji_rupe(govor, words, barem=RUPA_BAREM, rub=RUPA_RUB, spoji=RUPA_SPOJI):
    """Dijelovi govora (VAD, [(od, do)] u s) koje ne pokriva nijedna riječ (±rub). → [(od, do)] ≥ barem s.
    Tako se vidi kad je whisper preskočio rečenice: VAD čuje govor, a u transkriptu ga nema."""
    pokriveno = _spoji([(w["s"] - rub, w["e"] + rub) for w in words], 0.0)
    rupe = []
    for a, b in _spoji(govor, 0.3):
        t = a
        for pa, pb in pokriveno:
            if pb <= t:
                continue
            if pa >= b:
                break
            if pa > t:
                rupe.append((t, pa))
            t = max(t, pb)
            if t >= b:
                break
        if t < b:
            rupe.append((t, b))
    return [(round(a, 3), round(b, 3)) for a, b in _spoji(rupe, spoji) if b - a >= barem]


def govor_vad(audio, min_tisina_ms=300):
    """Govor po Sileru (isti VAD koji faster-whisper koristi) → [(od, do)] u sekundama; None bez VAD-a."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return None
    ts = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=min_tisina_ms))
    return [(t["start"] / SAMPLE_RATE, t["end"] / SAMPLE_RATE) for t in ts]


def popravi_rupe(model, audio, words, opcije, govor=None, ispis=print):
    """Svaki dio govora bez teksta transkribira se ponovno, zasebno (serijski, bez VAD-a — već je govor).
    Prihvaća se samo ono što whisper ne smatra tišinom (no_speech_prob ≤ 0,6 ili avg_logprob ≥ −1) i nove
    riječi koje padaju u rupu, a ne preklapaju postojeće. → (words, {rupa, sekundi, rijeci})"""
    if govor is None:
        govor = govor_vad(audio)
        if govor is None:
            return words, None
    rupe = nadji_rupe(govor, words)
    stat = {"rupa": len(rupe), "sekundi": round(sum(b - a for a, b in rupe), 1), "rijeci": 0}
    if not rupe:
        return words, stat
    ispis(f"Popravak: {len(rupe)} dio(va) govora bez teksta ({stat['sekundi']:.0f} s) — transkribiram ponovno...",
          flush=True)
    opc = {k: v for k, v in opcije.items() if k not in ("vad_filter", "vad_parameters")}
    nove = []
    for a, b in rupe:
        od = max(0.0, a - RUPA_OKVIR)
        isj = audio[int(od * SAMPLE_RATE):int((b + RUPA_OKVIR) * SAMPLE_RATE)]
        segs, _ = model.transcribe(isj, vad_filter=False, **opc)
        for sg in segs:
            if getattr(sg, "no_speech_prob", 0) > 0.6 and getattr(sg, "avg_logprob", 0) < -1.0:
                continue
            for w in sg.words or []:
                txt = w.word.strip()
                s, e = round(w.start + od, 3), round(w.end + od, 3)
                sred = (s + e) / 2
                if txt and a - RUPA_OKVIR <= sred <= b + RUPA_OKVIR and \
                        not any(x["s"] < e and s < x["e"] for x in words):
                    nove.append({"w": txt, "s": s, "e": e, "p": round(w.probability, 2)})
    stat["rijeci"] = len(nove)
    ispis(f"Popravak: +{len(nove)} riječi.", flush=True)
    return sorted(words + nove, key=lambda w: (w["s"], w["e"])), stat


class Dijagnoza(logging.Handler):
    """Broji poruke faster-whispera (SHOFE_DIJAGNOZA=1): preskočeni prozori, ponovna dekodiranja."""

    VRSTE = {"No speech threshold is met": "preskoceni_prozori",
             "Log probability threshold is not met": "ponovno_logprob",
             "Compression ratio threshold is not met": "ponovno_ponavljanje"}

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.broj = {v: 0 for v in self.VRSTE.values()}

    def emit(self, record):
        poruka = record.getMessage()
        for k, v in self.VRSTE.items():
            if poruka.startswith(k):
                self.broj[v] += 1


def ukljuci_dijagnozu():
    if os.environ.get("SHOFE_DIJAGNOZA") != "1":
        return None
    d = Dijagnoza()
    log = logging.getLogger("faster_whisper")
    log.addHandler(d)
    log.setLevel(logging.DEBUG)
    log.propagate = False
    return d


def transkribiraj(model, audio, nacin, skupina, opcije, trajanje, duga):
    """Riječi [{w, s, e, p}] + info. Segmenti stižu redom; kratka snimka ispisuje tekst, duga tijek."""
    if nacin == "skupno":
        from faster_whisper import BatchedInferencePipeline
        segs, info = BatchedInferencePipeline(model=model).transcribe(audio, batch_size=skupina, **opcije)
    else:
        segs, info = model.transcribe(audio, **opcije)
    tijek = Tijek(trajanje) if duga else None
    words = []
    for s in segs:
        for w in s.words or []:
            txt = w.word.strip()
            if txt:
                words.append({"w": txt, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 2)})
        if tijek:
            tijek.javi(s.end)
        else:
            print(f"  {fmt_time(s.start)}  {s.text.strip()}")
    if tijek:
        tijek.javi(trajanje)
    words.sort(key=lambda w: (w["s"], w["e"]))
    return words, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("--model", default="large-v3-turbo", help="large-v3-turbo | large-v3 | medium | small")
    ap.add_argument("--jezik", default="hr", help="hr | sr | bs | en ... ili auto")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--prompt", default=None, help="imena i pojmovi za bolji pravopis (inače rječnik: rjecnik.txt + naučeno)")
    ap.add_argument("--nacin", default="auto", choices=NACINI,
                    help="auto (skupno za snimke ≥ 5 min) | serijski (najmanje RAM-a) | skupno")
    ap.add_argument("--skupina", type=int, default=None, help="koliko dijelova odjednom u skupnom načinu (zadano po RAM-u)")
    ap.add_argument("--niti", type=int, default=None, help="niti procesora (zadano: fizičke jezgre, barem 4)")
    ap.add_argument("--bez-popravka", action="store_true",
                    help="ne transkribiraj ponovno dijelove govora koje je whisper preskočio")
    a = ap.parse_args()

    proj = Path(a.projekt)
    src = proj / "source.mp4"
    if not src.exists():
        die(f"nema {src}. Prvo pokreni prepare.py")
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        die("faster-whisper nije instaliran. Pokreni: python doctor.py --popravi")

    t0 = time.time()
    audio = load_audio(src)
    trajanje = len(audio) / SAMPLE_RATE
    niti = a.niti if a.niti and a.niti > 0 else broj_niti()
    model, dev = load_model(a.model, a.device, niti)
    ram = slobodni_ram_gb()
    nacin, skupina = odaberi_nacin(a.nacin, trajanje, dev, ram)
    if nacin == "skupno" and a.skupina:
        skupina = max(1, a.skupina)
    duga = trajanje >= DUGA_OD
    opis = (f"skupno po {skupina}" if nacin == "skupno" else "serijski")
    ram_txt = f", slobodno {ram:.1f} GB RAM-a" if ram is not None else ""
    uredaj = f"procesor, {niti} niti" if dev == "cpu" else "NVIDIA (cuda)"
    print(f"Model {a.model} učitan ({time.time() - t0:.0f}s). Snimka {fmt_time(trajanje)[:-3]} · {uredaj} · "
          f"{opis}{ram_txt}. Transkribiram...", flush=True)

    opcije = dict(
        language=None if a.jezik == "auto" else a.jezik,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
        condition_on_previous_text=False,
        initial_prompt=a.prompt or vocabulary_prompt(model),
        beam_size=5,
    )
    dijagnoza = ukljuci_dijagnozu()
    t1 = time.perf_counter()   # na Windowsu time.time() ima korak ~16 ms
    try:
        words, info = transkribiraj(model, audio, nacin, skupina, opcije, trajanje, duga)
    except Exception as e:  # noqa: BLE001
        if nacin != "skupno" or not je_nestasica_memorije(e):
            raise
        print(f"Skupnoj obradi ponestalo je memorije ({str(e)[:80]}). Krećem ispočetka serijski "
              f"(sporije, ali s manje RAM-a; sljedeći put: --nacin serijski).", flush=True)
        nacin, skupina = "serijski", 1
        t1 = time.perf_counter()   # na Windowsu time.time() ima korak ~16 ms
        words, info = transkribiraj(model, audio, nacin, skupina, opcije, trajanje, duga)
    popravak = None
    if not a.bez_popravka:
        words, popravak = popravi_rupe(model, audio, words, opcije)
    sekundi = time.perf_counter() - t1
    brzina = trajanje / sekundi if sekundi > 0 else None
    obrada = {"nacin": nacin, "skupina": skupina, "uredaj": dev, "niti": niti if dev == "cpu" else None,
              "trajanje_snimke": round(trajanje, 1), "sekundi": round(sekundi, 1),
              "brzina": round(brzina, 2) if brzina else None,
              "popravak": popravak}
    if dijagnoza:
        obrada["dijagnoza"] = dijagnoza.broj
    save_json(proj / "transcript.json", {"language": info.language, "model": a.model, "words": words,
                                         "obrada": obrada})
    brz = f", {brzina:.1f}× brže od stvarnog vremena" if brzina else ""
    print(f"\n{len(words)} riječi za {fmt_trajanje(time.time() - t0)} (transkripcija {fmt_trajanje(sekundi)}{brz})"
          f" → {proj / 'transcript.json'}")
    if dev == "cpu" and brzina and duga:
        sat = 3600 / brzina
        print(f"Procjena za epizodu od 60 min na ovom računalu: transkripcija ~{fmt_trajanje(sat)}.")
    print(f"Sljedeće: python plan.py {proj}")


if __name__ == "__main__":
    main()
