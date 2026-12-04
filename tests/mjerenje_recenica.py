"""M7.5b2: točnost po rečenici na FLEURS hr — gdje se gubi točnost, u modelu ili u našoj pripremi?

NVIDIA za Parakeet TDT 0.6B v3 navodi WER 12,5 % na FLEURS hr, a whisper large-v3-turbo na istom skupu ima
~12,7 % (model GoranS/whisper-large-v3-turbo-hr-parla, osnovni turbo). Naše mjerenje na 10 min istih rečenica
složenih jedna za drugom (`mjerenje.yml`, posao `motori`) daje Parakeet 44–47 %, whisper 28–29 %. Ovdje se
iste rečenice prepoznaju na više načina, od „kao NVIDIA" do „kao Shofe", pa se vidi koji korak kvari:

  pk-sirovo           Parakeet, svaka rečenica zasebno iz izvorne FLEURS snimke, bez izjednačenja (kao NVIDIA)
  pk-sirovo-glasnoca  isto, s izjednačenjem glasnoće dijela (kao Shofe)
  pk-granice          složeni govor (govor.wav), rezan točno na granicama rečenica iz reference
  pk-vad              kao Shofe: VAD → susjedni komadi spojeni u dijelove ≤ 20 s (više rečenica i glasova u dijelu)
  pk-vad-bez-spajanja VAD komadi ≤ 20 s bez spajanja (svaki komad svoj dio, svaki izjednačen)
  wh-sirovo           whisper, svaka rečenica zasebno iz izvorne snimke (jezik hr, beam 5, bez upita i VAD-a)
  wh-granice          (na zahtjev) whisper na složenom govoru rezanom na granicama rečenica
  oa8-sirovo          (M7.5b3) Parakeet int8 kroz onnx-asr (izvoz istupakov), svaka rečenica zasebno, sirovo
  oa32-sirovo         (M7.5b3) isto, fp32 (neskvantizirane težine)
  oa32-granice        (M7.5b3) fp32 na složenom govoru rezanom na granicama rečenica

M7.5b3 razdvaja još dva uzroka razlike prema NVIDIJI: pk-sirovo → oa8-sirovo = druga implementacija (značajke,
dekodiranje, izvoz) uz isto kvantiziranje; oa8-sirovo → oa32-sirovo = samo kvantiziranje int8.
onnx-asr (MIT) je samo za mjerenje u CI-ju (`pip install onnx-asr`), model se skida s HuggingFacea u
predmemoriju (fp32 ~2,5 GB, int8 ~0,7 GB).

WER se računa za cijeli skup (zbroj pogrešaka / zbroj riječi reference, kao NVIDIA i HF): prema izvornom tekstu
(mala slova, bez interpunkcije — kao NVIDIA), prema FLEURS-ovu normaliziranom tekstu, bez kvačica i bez
rečenica s brojkama (brojke model piše riječima ili znamenkama). Uz to: rečenice koje su teške svima
(loša snimka ili tekst koji ne odgovara snimci), WER po glasnoći snimke i najgori primjeri.

Samo mjerenje (CI, posao `recenice` u mjerenje.yml); izvorne FLEURS snimke ne idu u repozitorij.

  python tests/mjerenje_recenica.py RAD --govor govor-fleurs --izvor fleurs_izvor [--model large-v3-turbo]
      [--varijante pk-sirovo,…,wh-sirovo]
"""
import argparse
import json
import os
import platform
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_fleurs_govor as mfg  # noqa: E402
import mjerenje_transkripcije as mj  # noqa: E402
import parakeet  # noqa: E402

SR = 16000
VARIJANTE = {
    "pk-sirovo": "Parakeet, rečenica zasebno, izvorna snimka, bez izjednačenja (kao NVIDIA)",
    "pk-sirovo-glasnoca": "Parakeet, rečenica zasebno, izvorna snimka, izjednačena glasnoća",
    "pk-granice": "Parakeet, složeni govor rezan na granicama rečenica",
    "pk-vad": "Parakeet kao Shofe: VAD, spojeni dijelovi ≤ 20 s",
    "pk-vad-bez-spajanja": "Parakeet, VAD komadi bez spajanja",
    "wh-sirovo": "whisper, rečenica zasebno, izvorna snimka (hr, beam 5)",
    "wh-granice": "whisper, složeni govor rezan na granicama rečenica",
    "oa8-sirovo": "Parakeet int8 kroz onnx-asr, rečenica zasebno, izvorna snimka",
    "oa32-sirovo": "Parakeet fp32 kroz onnx-asr, rečenica zasebno, izvorna snimka",
    "oa32-granice": "Parakeet fp32 kroz onnx-asr, složeni govor rezan na granicama rečenica",
}
OA_KVANT = {"oa8": "int8", "oa32": None}          # onnx-asr `quantization` (None = fp32)
OA_MODEL = "nemo-parakeet-tdt-0.6b-v3"            # → HuggingFace istupakov/parakeet-tdt-0.6b-v3-onnx
ZADANE = ("pk-sirovo", "pk-sirovo-glasnoca", "pk-granice", "pk-vad", "pk-vad-bez-spajanja", "wh-sirovo",
          "oa8-sirovo", "oa32-sirovo", "oa32-granice")
OBJAVLJENO = {"parakeet": 0.125, "whisper": 0.127}   # NVIDIA (model card) / GoranS (osnovni turbo), FLEURS hr test
TESKA_OD = 0.5          # rečenica je „teška svima" kad je WER ≥ 50 % u svakoj sirovoj varijanti
DOBRO_DO = 0.20         # po rečenici „blizu objavljenog" (12,5 %) uz šum malog uzorka
PRIPREMA_KVARI = 0.08   # za toliko bodova lošije od sirovog → kriv je taj korak pripreme
RAZLIKA = 0.03          # M7.5b3: ≥ 3 boda zbirnog WER-a na ~1000 riječi = stvarna razlika (ispod je šum uzorka)
RUB = 0.15              # s zvuka oko rečenice kod rezanja na granicama (najviše do pola stanke)


# --- motori (zamjenjivi u testovima) ---------------------------------------------------------------------

class Motori:
    """Lijeno učitani Parakeet (sherpa-onnx, int8) i whisper (faster-whisper, int8, CPU)."""

    def __init__(self, model="large-v3-turbo", niti=None):
        self.model, self.niti = model, niti or max(1, min(os.cpu_count() or 4, 8))
        self._pk = self._wh = None
        self._oa = {}

    def pk(self):
        if self._pk is None:
            self._pk = parakeet.ucitaj(parakeet.ensure_model(), self.niti)
        return self._pk

    def parakeet(self, audio, dijelovi, izjednaci):
        """→ [riječi svakog dijela] (vremena u `audio`)."""
        return parakeet.prepoznaj_dijelove(self.pk(), audio, dijelovi, izjednaci=izjednaci)

    def whisper(self, audio):
        """→ tekst cijelog `audio` (jedna rečenica ili dio)."""
        if self._wh is None:
            from faster_whisper import WhisperModel
            self._wh = WhisperModel(self.model, device="cpu", compute_type="int8", cpu_threads=self.niti)
        segs, _ = self._wh.transcribe(audio.astype(np.float32), language="hr", beam_size=5, vad_filter=False,
                                      condition_on_previous_text=False, without_timestamps=True)
        return " ".join(s.text.strip() for s in segs).strip()

    def vad(self, audio, najdulje_s):
        import transcribe
        return transcribe.govor_vad(audio, najdulje_s=najdulje_s)

    def oa_model(self, kvant):
        """Parakeet kroz onnx-asr (fp32 kad je `kvant` None); model u HuggingFace predmemoriji."""
        if kvant not in self._oa:
            import onnx_asr
            import onnxruntime as rt
            so = rt.SessionOptions()
            so.intra_op_num_threads = self.niti
            self._oa[kvant] = onnx_asr.load_model(OA_MODEL, quantization=kvant, sess_options=so)
        return self._oa[kvant]

    def onnx_asr(self, audio, kvant):
        """→ tekst cijelog `audio` (jedna rečenica ili dio ≤ 20 s)."""
        return str(self.oa_model(kvant).recognize(np.ascontiguousarray(audio, dtype=np.float32),
                                                  sample_rate=SR)).strip()

    def pripremi(self, varijanta):
        """Učita model prije mjerenja vremena (vrijeme učitavanja nije brzina prepoznavanja)."""
        pref = varijanta.split("-")[0]
        if pref in OA_KVANT:
            self.oa_model(OA_KVANT[pref])


# --- priprema --------------------------------------------------------------------------------------------

def granice(recenice, trajanje, rub=RUB):
    """Granice rečenica u složenom govoru ± rub, najviše do pola stanke prema susjedu."""
    out = []
    for i, r in enumerate(recenice):
        lijevo = (recenice[i - 1]["e"] + r["s"]) / 2 if i else 0.0
        desno = (r["e"] + recenice[i + 1]["s"]) / 2 if i + 1 < len(recenice) else trajanje
        out.append((round(max(lijevo, r["s"] - rub, 0.0), 3), round(min(desno, r["e"] + rub, trajanje), 3)))
    return out


razina_db = mfg.razina_db


def ucitaj_govor(govor_dir):
    with wave.open(str(Path(govor_dir) / "govor.wav")) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


# --- varijante -------------------------------------------------------------------------------------------

def _tekst(ws):
    return " ".join(w["w"] for w in ws)


def pokreni(varijanta, recenice, snimke, govor, motori):
    """→ (hipoteza po rečenici [str], sekundi rada)."""
    if hasattr(motori, "pripremi"):
        motori.pripremi(varijanta)
    t0 = time.perf_counter()
    trajanje = len(govor) / SR
    pref = varijanta.split("-")[0]
    if pref in OA_KVANT and varijanta.endswith("-sirovo"):
        hyp = ["" if (x := snimke.get(r["datoteka"])) is None else motori.onnx_asr(x, OA_KVANT[pref])
               for r in recenice]
    elif pref in OA_KVANT and varijanta.endswith("-granice"):
        hyp = [motori.onnx_asr(govor[int(a * SR):int(b * SR)], OA_KVANT[pref]) for a, b in granice(recenice, trajanje)]
    elif varijanta in ("pk-sirovo", "pk-sirovo-glasnoca"):
        izj = varijanta.endswith("glasnoca")
        hyp = []
        for r in recenice:
            x = snimke.get(r["datoteka"])
            hyp.append("" if x is None else _tekst(motori.parakeet(x, [(0.0, len(x) / SR)], izj)[0]))
    elif varijanta == "wh-sirovo":
        hyp = ["" if (x := snimke.get(r["datoteka"])) is None else motori.whisper(x) for r in recenice]
    elif varijanta == "pk-granice":
        hyp = [_tekst(ws) for ws in motori.parakeet(govor, granice(recenice, trajanje), True)]
    elif varijanta == "wh-granice":
        hyp = [motori.whisper(govor[int(a * SR):int(b * SR)]) for a, b in granice(recenice, trajanje)]
    elif varijanta in ("pk-vad", "pk-vad-bez-spajanja"):
        komadi = motori.vad(govor, parakeet.DIO_NAJVISE) or [(0.0, trajanje)]
        dijelovi = parakeet.dijelovi_govora(komadi, trajanje, razmak=0.0 if varijanta.endswith("spajanja")
                                            else parakeet.SPOJI_RAZMAK)
        words = [w for ws in motori.parakeet(govor, dijelovi, True) for w in ws]
        hyp = [r["hyp"] for r in mj.po_recenicama(recenice, words)]
    else:
        raise ValueError(f"nepoznata varijanta {varijanta}")
    return hyp, time.perf_counter() - t0


# --- ocjena ----------------------------------------------------------------------------------------------

def _ima_brojku(t):
    return any(c.isdigit() for c in t)


def ocijeni(recenice, hyp):
    """Zbirni WER (zbroj pogrešaka / zbroj riječi) na četiri načina + WER po rečenici."""
    def zbirno(parovi):
        e = n = 0
        for ref, h in parovi:
            e += mj.udaljenost(ref, h)
            n += len(ref)
        return round(e / max(1, n), 4)

    norm = [(mj.normaliziraj(r["t"]), mj.normaliziraj(h)) for r, h in zip(recenice, hyp)]
    po = [round(mj.wer(a, b), 3) for a, b in norm]
    return {
        "wer": zbirno(norm),
        "wer_fleurs": zbirno((mj.normaliziraj(r.get("fleurs") or r["t"]), mj.normaliziraj(h))
                             for r, h in zip(recenice, hyp)),
        "wer_bez_kvacica": zbirno((mj.normaliziraj(r["t"], True), mj.normaliziraj(h, True))
                                  for r, h in zip(recenice, hyp)),
        "wer_bez_brojki": zbirno(p for r, p in zip(recenice, norm) if not _ima_brojku(r["t"])),
        "ispustene": round(sum(len(b) < mj.ISPUSTENA_ISPOD * len(a) for a, b in norm) / max(1, len(norm)), 4),
        "po_recenici": po,
    }


def po_razini(recenice, razine, rez, varijante):
    """WER po trećinama razine snimke (tiše → glasnije)."""
    idx = [i for i, d in enumerate(razine) if d is not None]
    if len(idx) < 3:
        return []
    idx.sort(key=lambda i: razine[i])
    n = len(idx)
    out = []
    for k, ime in enumerate(("najtiša trećina", "srednja", "najglasnija")):
        dio = idx[k * n // 3:(k + 1) * n // 3]
        red = {"razred": ime, "od_db": razine[dio[0]], "do_db": razine[dio[-1]], "recenica": len(dio)}
        for v in varijante:
            e = sum(rez[v]["po_recenici"][i] * len(mj.normaliziraj(recenice[i]["t"])) for i in dio)
            nn = sum(len(mj.normaliziraj(recenice[i]["t"])) for i in dio)
            red[v] = round(e / max(1, nn), 4)
        out.append(red)
    return out


def _pc(x):
    return "–" if x is None else f"{x * 100:.1f} %".replace(".", ",")


def _br(x):
    return f"{x:.1f}".replace(".", ",")


def _ram(gb):
    return "–" if gb is None else f"{_br(gb)} GB"


def zakljucak(rez):
    """Rečenice za ODLUKE/DNEVNIK iz brojki (bez prosudbe napamet)."""
    out = []
    pk, wh = rez.get("pk-sirovo"), rez.get("wh-sirovo")
    if pk:
        if pk["wer"] <= DOBRO_DO:
            out.append(f"Parakeet po rečenici {_pc(pk['wer'])} — blizu NVIDIJINIH 12,5 %: model (int8) je dobar.")
        else:
            out.append(f"Parakeet i po rečenici {_pc(pk['wer'])} (NVIDIA 12,5 %): kriv nije samo naš način pripreme.")
        for v, opis in (("pk-sirovo-glasnoca", "izjednačenje glasnoće"), ("pk-granice", "složeni govor"),
                        ("pk-vad", "VAD i spajanje u dijelove ≤ 20 s"),
                        ("pk-vad-bez-spajanja", "VAD bez spajanja")):
            if v in rez:
                d = rez[v]["wer"] - pk["wer"]
                znak = "kvari" if d >= PRIPREMA_KVARI else ("pomaže" if d <= -PRIPREMA_KVARI else "ne mijenja bitno")
                out.append(f"{opis}: {_pc(rez[v]['wer'])} ({'+' if d >= 0 else '−'}{_br(abs(d) * 100)} bodova) — {znak}.")
    if wh:
        out.append(f"Whisper po rečenici {_pc(wh['wer'])} (objavljeno ~12,7 %).")
    out += zakljucak_fp32(rez)
    if rez.get("_teske"):
        out.append(f"Teške svima (WER ≥ 50 % u svim sirovim varijantama): {len(rez['_teske'])} rečenica.")
    return out


def _razlika(d, vise, manje="ne mijenja bitno"):
    """d = lošije − bolje (WER); ≥ RAZLIKA → `vise`, inače `manje` (šum uzorka)."""
    return vise if d >= RAZLIKA else manje


def zakljucak_fp32(rez):
    """M7.5b3: sherpa-onnx int8 → onnx-asr int8 (implementacija) → onnx-asr fp32 (kvantizacija) → whisper."""
    out = []
    pk, wh = rez.get("pk-sirovo"), rez.get("wh-sirovo")
    oa8, oa32 = rez.get("oa8-sirovo"), rez.get("oa32-sirovo")
    if pk and oa8:
        d = pk["wer"] - oa8["wer"]
        out.append(f"onnx-asr int8 {_pc(oa8['wer'])} naspram sherpa-onnx int8 {_pc(pk['wer'])}: "
                   + _razlika(d, f"implementacija u sherpa-onnxu košta {_br(d * 100)} bodova",
                              _razlika(-d, f"onnx-asr je lošiji za {_br(-d * 100)} bodova",
                                       "implementacija ne mijenja bitno")) + ".")
    if oa8 and oa32:
        d = oa8["wer"] - oa32["wer"]
        out.append(f"fp32 {_pc(oa32['wer'])} naspram int8 {_pc(oa8['wer'])}: "
                   + _razlika(d, f"kvantizacija int8 košta {_br(d * 100)} bodova",
                              "kvantizacija int8 ne mijenja bitno") + ".")
    if oa32 and wh:
        d = oa32["wer"] - wh["wer"]
        if d < RAZLIKA:
            out.append(f"Parakeet fp32 ({_pc(oa32['wer'])}) jednako je točan kao whisper ({_pc(wh['wer'])}) → "
                       "vrijedi kao motor: fp32/fp16 u Shofeu, brzina i RAM na 4 vCPU (M7.5b4).")
        else:
            out.append(f"Ni Parakeet fp32 ({_pc(oa32['wer'])}) ne dostiže whisper ({_pc(wh['wer'])}, "
                       f"+{_br(d * 100)} bodova) → Parakeet ostaje pokus, M7.5 traži drugi put.")
    if oa32 and oa32.get("brzina") and wh and wh.get("brzina"):
        out.append(f"Brzina po rečenici: fp32 {_br(oa32['brzina'])}×, int8 "
                   f"{_br((oa8 or {}).get('brzina') or 0)}×, whisper {_br(wh['brzina'])}× stvarnog vremena.")
    return out


def _vrh_ram_gb():
    """Najveći RAM procesa dosad (Linux/Mac; na Windowsu None)."""
    try:
        import resource
    except ImportError:
        return None
    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(kb / (1 << 30 if sys.platform == "darwin" else 1 << 20), 2)


def izmjeri(govor_dir, izvor, motori, varijante=ZADANE, ispis=print):
    govor_dir = Path(govor_dir)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    recenice = ref["recenice"]
    if not all(r.get("datoteka") for r in recenice):
        raise SystemExit("referenca.json nema imena FLEURS datoteka — napravi govor ponovo (make_fleurs_govor.py)")
    snimke = mfg.ucitaj_snimke(izvor, {r["datoteka"] for r in recenice})
    govor = ucitaj_govor(govor_dir)
    razine = [razina_db(snimke[r["datoteka"]]) if r["datoteka"] in snimke else None for r in recenice]
    sekundi_govora = sum(len(x) for x in snimke.values()) / SR
    rez = {"izvor": ref.get("izvor"), "recenica": len(recenice), "nadjeno_snimki": len(snimke),
           "rijeci_ref": sum(len(mj.normaliziraj(r["t"])) for r in recenice), "govor_s": round(sekundi_govora, 1),
           "sustav": f"{platform.system()} {platform.release()}", "jezgri": os.cpu_count(),
           "model_whisper": getattr(motori, "model", None), "varijante": {}}
    hyps = {}
    for v in varijante:
        ispis(f"== {v}: {VARIJANTE.get(v, '?')}", flush=True)
        hyp, sek = pokreni(v, recenice, snimke, govor, motori)
        o = ocijeni(recenice, hyp)
        o.update({"sekundi": round(sek, 1), "brzina": round(sekundi_govora / sek, 2) if sek > 0 else None,
                  "opis": VARIJANTE.get(v), "vrh_ram_gb": _vrh_ram_gb()})
        rez["varijante"][v] = o
        hyps[v] = hyp
        ispis(f"   WER {o['wer']:.1%} (FLEURS norm. {o['wer_fleurs']:.1%}, bez brojki {o['wer_bez_brojki']:.1%}), "
              f"{sek:.0f} s", flush=True)
    sirove = [v for v in ("pk-sirovo", "wh-sirovo") if v in hyps]
    teske = [i for i in range(len(recenice))
             if sirove and all(rez["varijante"][v]["po_recenici"][i] >= TESKA_OD for v in sirove)]
    rez["teske"] = [{"i": i, "id": recenice[i].get("id"), "razina_db": razine[i], "ref": recenice[i]["t"],
                     **{v: hyps[v][i] for v in sirove}} for i in teske]
    rez["po_razini"] = po_razini(recenice, razine, rez["varijante"], list(hyps))
    rez["recenice"] = [{"i": i, "id": r.get("id"), "govornik": r.get("govornik"), "razina_db": razine[i],
                        "trajanje": round(r["e"] - r["s"], 2), "ref": r["t"],
                        **{v: {"hyp": hyps[v][i], "wer": rez["varijante"][v]["po_recenici"][i]} for v in hyps}}
                       for i, r in enumerate(recenice)]
    rez["zakljucak"] = zakljucak({**rez["varijante"], "_teske": teske})
    return rez




def tablica(rez, primjera=8):
    red = [f"### Po rečenici: {rez['recenica']} rečenica FLEURS hr ({rez['rijeci_ref']} riječi, "
           f"{rez['govor_s'] / 60:.1f} min govora), {rez['sustav']}, {rez['jezgri']} jezgri", "",
           "| varijanta | WER | WER (FLEURS norm.) | bez kvačica | bez rečenica s brojkama | ispuštene | rad | × stvarno "
           "| RAM dosad |",
           "|---|---|---|---|---|---|---|---|---|"]
    for v, o in rez["varijante"].items():
        red.append(f"| {v} — {o['opis']} | {_pc(o['wer'])} | {_pc(o['wer_fleurs'])} | {_pc(o['wer_bez_kvacica'])} | "
                   f"{_pc(o['wer_bez_brojki'])} | {_pc(o['ispustene'])} | {o['sekundi']:.0f} s | "
                   f"{_br(o['brzina'] or 0)}× | {_ram(o.get('vrh_ram_gb'))} |")
    red += ["", "Objavljeno (FLEURS hr test, cijeli skup): Parakeet 12,5 % (NVIDIA), whisper turbo ~12,7 %.", ""]
    if rez["po_razini"]:
        vs = [k for k in rez["varijante"]]
        red += ["| razina snimke | rečenica | " + " | ".join(vs) + " |", "|---|---|" + "---|" * len(vs)]
        for r in rez["po_razini"]:
            red.append(f"| {r['razred']} ({r['od_db']}…{r['do_db']} dBFS) | {r['recenica']} | "
                       + " | ".join(_pc(r[v]) for v in vs) + " |")
        red.append("")
    red += ["**Zaključak:** " + " ".join(rez["zakljucak"]), ""]
    if rez["teske"]:
        red.append(f"Teške svima ({len(rez['teske'])}):")
        for t in rez["teske"][:primjera]:
            red.append(f"- [{t['i']}, {t['razina_db']} dBFS] {t['ref']} → " +
                       " / ".join(f"{v}: _{t[v] or '(ništa)'}_" for v in ("pk-sirovo", "wh-sirovo") if v in t))
        red.append("")
    if "pk-sirovo" in rez["varijante"]:
        najg = sorted(rez["recenice"], key=lambda r: -r["pk-sirovo"]["wer"])[:primjera]
        red.append("Najgore rečenice za Parakeet (sirovo):")
        for r in najg:
            dalje = "".join(f" · {v} {_pc(r[v]['wer'])}" for v in rez["varijante"] if v != "pk-sirovo")
            red.append(f"- [{r['i']}, glas {r['govornik']}, {r['razina_db']} dBFS, {_pc(r['pk-sirovo']['wer'])}{dalje}] "
                       f"{r['ref']} → _{r['pk-sirovo']['hyp'] or '(ništa)'}_")
    return "\n".join(red)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rad")
    ap.add_argument("--govor", required=True, help="mapa iz make_fleurs_govor.py (govor.wav + referenca.json)")
    ap.add_argument("--izvor", required=True, help="mapa s FLEURS test.tsv + test.tar.gz (što nedostaje, skine)")
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--varijante", default=",".join(ZADANE))
    a = ap.parse_args(argv)
    rad = Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    mfg.preuzmi(a.izvor)
    rez = izmjeri(a.govor, a.izvor, Motori(a.model), [v for v in a.varijante.split(",") if v])
    (rad / "recenice.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    tab = tablica(rez)
    print("\n" + tab)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(tab + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
