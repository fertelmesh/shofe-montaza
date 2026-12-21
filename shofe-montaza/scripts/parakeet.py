"""Drugi motor transkripcije (M7.5a, pokus): NVIDIA Parakeet TDT 0.6B v3 kroz sherpa-onnx, na procesoru.

Zašto: whisper large-v3-turbo na procesoru treba ~12–30 min za sat govora (ODLUKE.md, M7.4c), a cilj karte
(SPEC, modul 2) je 20 min za sve. Parakeet (transducer, bez dekodera s pažnjom) je na procesoru ~4–6× brži.
Zna 25 europskih jezika, među njima hrvatski (FLEURS hr: WER 12,5 % prema NVIDIJI), ali **ne prima jezik** —
sam ga prepozna, pa na lošem zvuku zna skliznuti u poljski ili engleski. Zato je zasad samo izbor
(`transcribe.py --motor parakeet`), a zadano ostaje whisper dok mjerenje na pravom hrvatskom govoru
(`mjerenje.yml`, FLEURS) ne pokaže točnost (ODLUKE.md).

Kako: govor se nađe istim VAD-om kao u whisperu (Silero iz faster-whispera), susjedni komadi govora spoje se
u dijelove ≤ 30 s rezane u najdulju stanku (M7.5b4b: dulji dio = više konteksta = manje pogrešaka; 10 s je
najgore; cijela snimka u jednom komadu troši previše RAM-a),
svaki dio se izjednači po glasnoći i prepozna. Riječi se slože iz tokena (token s razmakom na početku
počinje novu riječ), s vremenom početka i trajanjem iz TDT-a i vjerojatnošću iz log-vjerojatnosti tokena.

Model (~490 MB, skida se jednom s GitHuba sherpa-onnxa u istu mapu kao modeli govornika): težine NVIDIA,
licenca CC BY 4.0 (dopušta i prodaju, uz navođenje autora), izvoz sherpa-onnx (Apache-2.0).

fp32 (M7.5b4, zadano za `--motor parakeet`): int8 kvantizacija sherpa-onnxa košta ~6 bodova WER-a na hrvatskom
(FLEURS: int8 22–24 %, fp32 16,2 %, whisper 14,9 % — ODLUKE.md M7.5b3). sherpa-onnx za v3 objavljuje samo int8,
pa fp32 ide kroz onnx-asr (MIT) i izvoz istupakov/parakeet-tdt-0.6b-v3-onnx (~2,6 GB, s HuggingFacea, zakucana
verzija). `OnnxAsrRec` ima isto sučelje kao sherpa-onnxov prepoznavač, pa je ostatak (dijelovi, glasnoća,
riječi iz tokena) isti; trajanje tokena (TDT „korak") čita se iz dekodera onnx-asra jer ga on ne vraća.
int8 (sherpa-onnx) ostaje kao „brzo" (`--pk-kvant int8`): ~25 % brži, ~2,5 GB manje RAM-a, netočniji.

Hibrid (M7.5b): `ocijeni_dio` na tekstu svakog dijela odluči izgleda li hrvatski; ako ne (slova ili riječi
drugih jezika, slabi znakovi, niska vjerojatnost, premalo riječi), transcribe.py `--motor hibrid` taj dio da
whisperu s jezikom hr.
"""
import functools
import math
import shutil
import tarfile
import time
from pathlib import Path

import govornici  # models_dir, _download, sha256 (isti način skidanja kao modeli govornika)
import skidanje
from common import die

SR = 16000
IME = "parakeet-tdt-0.6b-v3"
TAR = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
URL = f"{govornici.REL}/asr-models/{TAR}.tar.bz2"
SHA256 = "1495e91b59d7fc53ddca91f3431758ec99f8fa253fdb0e1e851be0f72b14b0f9"
DATOTEKE = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
LICENCA = "CC BY 4.0 (težine: NVIDIA, parakeet-tdt-0.6b-v3), izvoz sherpa-onnx Apache-2.0"

# fp32 (M7.5b4): onnx-asr + izvoz istupakov (iste NVIDIJINE težine, ONNX u punoj preciznosti)
KVANTIZACIJE = ("fp32", "int8")
HF_REPO = "istupakov/parakeet-tdt-0.6b-v3-onnx"
HF_REV = "8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce"     # zakucano: isti model kao u mjerenju (ODLUKE M7.5b3)
HF_REV_ZAMJENA = "main"  # kad zakucanog commita više nema (prepisana povijest na HuggingFaceu, 2026-12-17)
MAPA_FP32 = "parakeet-tdt-0.6b-v3-fp32"
DATOTEKE_FP32 = ("encoder-model.onnx", "encoder-model.onnx.data", "decoder_joint-model.onnx", "vocab.txt",
                 "config.json")
FP32_GB = 2.6          # veličina skidanja
LICENCA_FP32 = "CC BY 4.0 (težine: NVIDIA, parakeet-tdt-0.6b-v3), ONNX izvoz istupakov (onnx-asr, MIT)"

DIO_NAJVISE = 30.0     # s: dijelovi za model (M7.5b4b: FLEURS fp32 10 s 18,9 %, 15 s 16,8 %, 20 s 17,3 %, 30 s 16,2 %)
SPOJI_RAZMAK = 2.0     # s: komadi govora bliži od toga idu u isti dio (ako stane)
RUB = 0.15             # s zvuka prije i poslije govora u dijelu
SKUPINA = 1            # dijelova u jednom pozivu: na procesoru 1 je najbrže i troši najmanje RAM-a
                       # (2 vCPU, 3,4 min: 1 → 20 s / 1,1 GB, 2 → 21 s / 1,3 GB, 4 → 23 s, 8 → 27 s / 2,5 GB)
ZATVARANJE_PK = "\"'”“»)"   # navodnik / zagrada iza točke („kraj.“) ne mijenja kraj rečenice
OKVIR = 0.08           # s: korak kodera (8 × 10 ms); trajanje tokena kad ga sherpa ne javi
DEK_NITI = None        # niti dekodera fp32 (None = kao koder); M20.1c1 mjeri 1
CJEVOVOD = False       # koder sljedećeg dijela uz dekodiranje ovog (M20.1c1 mjeri)
VRH = 0.9              # izjednačenje glasnoće dijela (tihi ulaz kvari prepoznavanje, sherpa-onnx #4024)


def mapa_modela(d=None, kvant="int8"):
    return Path(d or govornici.models_dir()) / (MAPA_FP32 if kvant == "fp32" else TAR)


def ime_modela(kvant):
    return IME if kvant == "fp32" else f"{IME}-int8"


def model_na_disku(d=None, kvant="int8"):
    """Je li model već skinut (bez skidanja) — M17.3b: drugi slušatelj u reelu radi samo tada."""
    m = mapa_modela(d, kvant)
    return all((m / f).exists() for f in (DATOTEKE_FP32 if kvant == "fp32" else DATOTEKE))


def ensure_model(d=None, ispis=print, kvant="int8"):
    """Mapa s modelom; skine i raspakira (samo potrebne datoteke + README s licencom) kad nedostaje."""
    if kvant == "fp32":
        return ensure_model_fp32(d, ispis)
    m = mapa_modela(d)
    if all((m / f).exists() for f in DATOTEKE):
        return m
    m.parent.mkdir(parents=True, exist_ok=True)
    ispis(f"Prvo pokretanje: skidam model {IME} (~490 MB) u {m.parent}", flush=True)
    raw = m.parent / f"{TAR}.tar.bz2"
    try:
        govornici._download(URL, raw)
    except Exception as e:  # noqa: BLE001
        die(f"ne mogu skinuti {URL}: {e}\nProvjeri internet (treba samo prvi put).")
    if govornici.sha256(raw) != SHA256:
        ispis(f"  Upozorenje: {raw.name} ima drugu kontrolnu sumu nego što je Shofe provjerio "
              f"(autor je možda objavio novu verziju). Nastavljam.", flush=True)
    tmp = m.with_name(m.name + ".dio")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(raw, "r:bz2") as t:
        for ime in (*DATOTEKE, "README.md"):
            try:
                clan = t.getmember(f"{TAR}/{ime}")
            except KeyError:
                if ime == "README.md":
                    continue
                die(f"{raw.name} nema {ime} — model je promijenjen; javi agentu (issue).")
            with t.extractfile(clan) as src, open(tmp / ime, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
    (tmp / "LICENCA.txt").write_text(LICENCA + "\nhttps://creativecommons.org/licenses/by/4.0/\n", encoding="utf-8")
    shutil.rmtree(m, ignore_errors=True)
    tmp.replace(m)
    raw.unlink(missing_ok=True)
    return m


def _gb(x):
    return f"{x:.1f}".replace(".", ",")


def nema_revizije(e):
    """Je li greška skidanja „nema tog commita” (huggingface_hub RevisionNotFoundError ili 404 „Revision Not
    Found”), a ne prekid veze — samo tada ima smisla skinuti trenutnu verziju."""
    ime = type(e).__name__
    return ime == "RevisionNotFoundError" or "Revision Not Found" in str(e) or "RevisionNotFound" in str(e)


def ensure_model_fp32(d=None, ispis=print, skini=None):
    """fp32 model (onnx-asr) s HuggingFacea u `<modeli>/parakeet-tdt-0.6b-v3-fp32`. Skida se u mapu „.dio"
    (prekinuto skidanje se nastavlja), pa se preimenuje — napola skinut model nikad nije „gotov"."""
    m = mapa_modela(d, "fp32")
    if all((m / f).exists() for f in DATOTEKE_FP32):
        return m
    m.parent.mkdir(parents=True, exist_ok=True)
    with skidanje.brava(m.with_name(m.name + ".brava"), ispis):
        if all((m / f).exists() for f in DATOTEKE_FP32):      # drugi proces ga je upravo skinuo
            return m
        return _skini_fp32(m, ispis, skini)


def _verzija(commit, rev):
    """Stvarno skinuti commit (skidanje.skini ga vrati) — „main” sutra može biti drugi model."""
    c = commit if isinstance(commit, str) else ""
    return c if len(c) == 40 and all(z in "0123456789abcdef" for z in c) else rev


def _skini_fp32(m, ispis, skini):
    tmp = m.with_name(m.name + ".dio")
    tmp.mkdir(exist_ok=True)
    vec = sum(f.stat().st_size for f in tmp.rglob("*") if f.is_file()) / 1e9
    slobodno = shutil.disk_usage(m.parent).free / 1e9
    if slobodno + vec < FP32_GB + 0.5:
        die(f"za model {IME} (fp32) treba ~{_gb(FP32_GB)} GB na disku, slobodno je {_gb(slobodno)} GB "
            f"({m.parent}). Oslobodi mjesta ili koristi --pk-kvant int8 (~0,5 GB).")
    ispis(f"Prvo pokretanje: skidam model {IME} fp32 (~{_gb(FP32_GB)} GB) u {m.parent}"
          + (" — nastavljam prekinuto skidanje" if vec > 0 else ""), flush=True)
    if skini is None:       # M25.3: huggingface_hub prekinuto skidanje baci i kreće od nule
        skini = functools.partial(skidanje.skini_ili_hub, ispis=ispis)
    rev = HF_REV
    uzorci = [*DATOTEKE_FP32, "README.md"]
    try:
        commit = skini(HF_REPO, revision=rev, local_dir=str(tmp), allow_patterns=uzorci)
    except Exception as e:  # noqa: BLE001
        if not nema_revizije(e):
            die(f"ne mogu skinuti {HF_REPO}: {e}\nProvjeri internet (treba samo prvi put); "
                f"ponovno pokretanje nastavlja gdje je stalo.")
        # 2026-12-17: zakucani commit nestao s HuggingFacea (autor je prepisao povijest repozitorija) → trenutna
        # verzija istog izvoza; provjera datoteka ispod ostaje (ODLUKE 2026-12-17)
        rev = HF_REV_ZAMJENA
        ispis(f"  Zakucana verzija modela ({HF_REV[:8]}) više ne postoji na HuggingFaceu — skidam trenutnu "
              f"({rev}) istog izvoza.", flush=True)
        try:
            commit = skini(HF_REPO, revision=rev, local_dir=str(tmp), allow_patterns=uzorci)
        except Exception as e2:  # noqa: BLE001
            die(f"ne mogu skinuti {HF_REPO}: {e2}\nProvjeri internet (treba samo prvi put); "
                f"ponovno pokretanje nastavlja gdje je stalo.")
    nema = [f for f in DATOTEKE_FP32 if not (tmp / f).exists()]
    if nema:
        die(f"{HF_REPO} nema {', '.join(nema)} — model je promijenjen; javi agentu (issue).")
    shutil.rmtree(tmp / ".cache", ignore_errors=True)
    (tmp / "LICENCA.txt").write_text(LICENCA_FP32 + "\nhttps://creativecommons.org/licenses/by/4.0/\n"
                                     f"https://huggingface.co/{HF_REPO}/tree/{_verzija(commit, rev)}\n", encoding="utf-8")
    shutil.rmtree(m, ignore_errors=True)
    tmp.replace(m)
    return m


REZOVI = ("pohlepno", "tisina")
REZ = "tisina"          # M7.5b4b: na 20 s −0,4 boda, na 30 s isto kao pohlepno (manje rezova usred rečenice)
REZ_NAJMANJE = 0.5     # „tisina": rez tek kad dio ima barem pola najveće duljine


def _spoji_pohlepno(komadi, najvise, razmak):
    out = []
    for a, b in komadi:
        if out and b - out[-1][0] <= najvise and a - out[-1][1] < razmak:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _spoji_u_tisini(komadi, najvise, razmak, najmanje=REZ_NAJMANJE):
    """Kao pohlepno, ali kad dio mora stati, rez ide u NAJDULJU stanku među onima iza `najmanje`·najvise s od
    početka dijela — ne u prvu stanku koja se zatekne na granici (često 0,3 s usred rečenice, M7.5b4b)."""
    out, i, n = [], 0, len(komadi)
    while i < n:
        a0, kraj, j = komadi[i][0], komadi[i][1], i + 1
        while j < n and komadi[j][1] - a0 <= najvise and komadi[j][0] - kraj < razmak:
            kraj = max(kraj, komadi[j][1])
            j += 1
        if j < n and komadi[j][0] - kraj < razmak:
            # dio je pun, a sljedeći komad je blizu: rez u najdulju stanku u drugom dijelu prozora
            # (k = j je pohlepni rez; kod jednake stanke ostaje kasniji, tj. dulji dio)
            kand = [(komadi[k][0] - komadi[k - 1][1], k) for k in range(i + 1, j + 1)
                    if komadi[k - 1][1] - a0 >= najmanje * najvise]
            if kand:
                _, k = max(kand)
                if k < j:
                    j = k
                    kraj = max(b for _, b in komadi[i:j])
        out.append([a0, kraj])
        i = j
    return out


def dijelovi_govora(govor, trajanje, najvise=DIO_NAJVISE, razmak=SPOJI_RAZMAK, rub=RUB, rez=REZ):
    """[(od, do)] govora (VAD) → dijelovi za model: susjedni komadi spojeni dok dio ne prijeđe `najvise` s,
    rez uvijek u tišini; komad dulji od `najvise` (VAD ga ionako reže na max_speech_duration_s) ostaje sam.
    `rez`: "pohlepno" (reži kad sljedeći komad ne stane) ili "tisina" (reži u najdulju stanku u drugoj
    polovici dijela). Svaki dio dobije `rub` s zvuka s obje strane, najviše do pola tišine prema susjedu
    (dijelovi se ne preklapaju)."""
    komadi = sorted(govor)
    out = _spoji_u_tisini(komadi, najvise, razmak) if rez == "tisina" else _spoji_pohlepno(komadi, najvise, razmak)
    res = []
    for i, (a, b) in enumerate(out):
        lijevo = (out[i - 1][1] + a) / 2 if i else 0.0
        desno = (b + out[i + 1][0]) / 2 if i + 1 < len(out) else trajanje
        res.append((round(max(lijevo, a - rub, 0.0), 3), round(min(desno, b + rub, trajanje), 3)))
    return res


def rijeci_iz_tokena(tokens, pocetci, trajanja=None, log_vjer=None, pomak=0.0):
    """Tokeni modela → riječi [{w, s, e, p}] kao u whisperu. Token koji počinje razmakom (ili '▁') počinje
    novu riječ; interpunkcija bez razmaka ide uz prethodnu riječ (kao „riječ," u whisperu). Brojka odmah iza
    slova ipak počinje novu riječ: Parakeet zna napisati „završio je11" umjesto „je 11" (M7.5b3)."""
    words, cur, lp = [], None, []
    zadnji = [None]           # vjerojatnost zadnjeg tokena riječi (za „pk")

    def zatvori():
        if cur and cur["w"]:
            cur["p"] = round(math.exp(sum(lp) / len(lp)), 2) if lp else None
            # M23.4b3a: vjerojatnost tokena kojim riječ završava rečenicu („." / „?" / „!") — u buci auta Parakeet
            # češće stavi točku usred rečenice (M23.1: 11 → 37); `pk` je mjera koliko je model bio siguran u nju.
            z = cur["w"].rstrip(ZATVARANJE_PK)[-1:]
            if zadnji[0] is not None and z and z in ".?!":
                cur["pk"] = round(zadnji[0], 3)
            words.append(cur)

    for i, tok in enumerate(tokens):
        t = float(pocetci[i])
        d = float(trajanja[i]) if trajanja is not None and i < len(trajanja) and trajanja[i] > 0 else OKVIR
        kraj = t + d
        novi = tok[:1] in (" ", "▁")
        txt = tok.lstrip(" ▁")
        if not novi and cur is not None and txt[:1].isdigit() and cur["w"][-1:].isalpha():
            novi = True
        if cur is None or (novi and txt):
            zatvori()
            cur, lp = {"w": txt, "s": round(pomak + t, 3), "e": round(pomak + kraj, 3)}, []
            zadnji[0] = None
        else:
            cur["w"] += txt
            cur["e"] = round(pomak + kraj, 3)
        if log_vjer is not None and i < len(log_vjer):
            lp.append(float(log_vjer[i]))
            z = txt.strip(ZATVARANJE_PK)[-1:]
            if z and z in ".?!":
                zadnji[0] = math.exp(float(log_vjer[i]))
    zatvori()
    return words


class OnnxAsrRec:
    """Parakeet fp32 kroz onnx-asr sa sučeljem sherpa-onnxova OfflineRecognizera (create_stream,
    decode_streams, result.tokens/timestamps/durations/ys_log_probs), pa prepoznaj_dijelove radi isto.
    onnx-asr vraća početak i log-vjerojatnost tokena, ali ne i trajanje: TDT dekoder za svaki token predvidi
    „korak" (koliko okvira kodera preskočiti) — omot oko `asr._decode` ga zapiše. Ako se onnx-asr promijeni pa
    se koraci ne poklope s tokenima, riječ traje jedan okvir (kao stariji sherpa-onnx), ništa ne pada.

    M20.1c1: `mjere` — koliko je vremena otišlo na značajke, koder i dekoder (broj poziva dekodera), samo
    zapis. `cjevovod`: dok se dio N dekodira (Python petlja, jedan mali ONNX poziv po okviru), koder u drugoj
    niti već računa dio N + 1; tekst je isti, samo se preklapaju."""

    def __init__(self, model, cjevovod=False):
        self.model = model.with_timestamps()
        self.koraci = []
        self.mjere = {"znacajke_s": 0.0, "koder_s": 0.0, "dekoder_s": 0.0, "dekoder_poziva": 0}
        self.cjevovod = bool(cjevovod)
        self._asr = None
        try:
            asr = model.asr
            izvorni, prazan = asr._decode, asr._blank_idx
            izvorni_koder, izvorne_znacajke = asr._encode, asr._preprocessor
            sat, m = time.perf_counter, self.mjere

            def _decode(prev_tokens, prev_state, encoder_out):
                t = sat()
                logits, korak, stanje = izvorni(prev_tokens, prev_state, encoder_out)
                m["dekoder_s"] += sat() - t
                m["dekoder_poziva"] += 1
                if int(logits.argmax()) != prazan:
                    self.koraci.append(int(korak))
                return logits, korak, stanje

            def _encode(znacajke, duljine):
                t = sat()
                r = izvorni_koder(znacajke, duljine)
                m["koder_s"] += sat() - t
                return r

            def _preprocessor(x, duljine):
                t = sat()
                r = izvorne_znacajke(x, duljine)
                m["znacajke_s"] += sat() - t
                return r
            asr._decode, asr._encode, asr._preprocessor = _decode, _encode, _preprocessor
            self._asr = asr
        except AttributeError:
            pass
        if self._asr is None:
            self.cjevovod = False

    def create_stream(self):
        from types import SimpleNamespace
        st = SimpleNamespace(x=None, result=None)
        st.accept_waveform = lambda sr, x: setattr(st, "x", x)
        return st

    def _rezultat(self, r):
        from types import SimpleNamespace
        tokens = list(r.tokens or [])
        traj = [k * OKVIR for k in self.koraci] if len(self.koraci) == len(tokens) else []
        return SimpleNamespace(tokens=tokens, timestamps=list(r.timestamps or []), durations=traj,
                               ys_log_probs=list(r.logprobs or []))

    def decode_streams(self, streams, gotov=None):
        """Prepozna dijelove redom; `gotov(i)` nakon svakog (napredak)."""
        if self.cjevovod and len(streams) > 1:
            return self._cjevovod(streams, gotov)
        for i, st in enumerate(streams):   # jedan po jedan: koraci dekodera pripadaju točno tom dijelu
            self.koraci = []
            st.result = self._rezultat(self.model.recognize(st.x, sample_rate=SR))
            if gotov:
                gotov(i)

    def _cjevovod(self, streams, gotov=None):
        """Isto što model.recognize (resampler → značajke → koder → TDT dekodiranje), ali koder sljedećeg
        dijela radi u drugoj niti dok se ovaj dekodira. onnxruntime pusti GIL za vrijeme run()."""
        from concurrent.futures import ThreadPoolExecutor
        from onnx_asr.utils import read_wav_files
        asr, model = self._asr, self.model

        def koder(x):
            wf, duljine = model.resampler(*read_wav_files(x, SR))
            return asr._encode(*asr._preprocessor(wf, duljine))

        with ThreadPoolExecutor(1, thread_name_prefix="parakeet-koder") as ex:
            sljedeci = ex.submit(koder, streams[0].x)
            for i, st in enumerate(streams):
                izlaz, duljine = sljedeci.result()
                if i + 1 < len(streams):
                    sljedeci = ex.submit(koder, streams[i + 1].x)
                self.koraci = []
                r = next(map(asr._decode_tokens, *zip(*asr._decoding(izlaz, duljine, need_logprobs="yes"),
                                                       strict=False)))
                st.result = self._rezultat(r)
                if gotov:
                    gotov(i)


def ucitaj(mapa, niti, kvant="int8", dek_niti=None, cjevovod=None):
    """`dek_niti`: niti za mali ONNX dekoder+joiner (None = kao koder; DEK_NITI). `cjevovod`: koder sljedećeg
    dijela uz dekodiranje ovog (None = CJEVOVOD). Oboje samo za fp32 (onnx-asr); tekst je isti (M20.1c1)."""
    if kvant == "fp32":
        import onnx_asr
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(niti)
        so.inter_op_num_threads = 1
        model = onnx_asr.load_model("nemo-conformer-tdt", str(mapa), sess_options=so,
                                    providers=["CPUExecutionProvider"])
        dek_niti = DEK_NITI if dek_niti is None else dek_niti
        if dek_niti and int(dek_niti) != int(niti):
            dso = ort.SessionOptions()
            dso.intra_op_num_threads = int(dek_niti)
            dso.inter_op_num_threads = 1
            try:
                model.asr._decoder_joint = ort.InferenceSession(
                    str(Path(mapa) / "decoder_joint-model.onnx"), sess_options=dso,
                    providers=["CPUExecutionProvider"])
            except AttributeError:
                dek_niti = None
        rec = OnnxAsrRec(model, cjevovod=CJEVOVOD if cjevovod is None else cjevovod)
        rec.niti, rec.dek_niti = int(niti), int(dek_niti or niti)
        return rec
    import sherpa_onnx
    m = Path(mapa)
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(m / "encoder.int8.onnx"), decoder=str(m / "decoder.int8.onnx"),
        joiner=str(m / "joiner.int8.onnx"), tokens=str(m / "tokens.txt"),
        model_type="nemo_transducer", num_threads=int(niti))


def mjere(rec):
    """Kamo je otišlo vrijeme Parakeeta fp32 (M20.1c1) → dict ili None (int8 / stariji onnx-asr)."""
    m = getattr(rec, "mjere", None)
    if not m or not isinstance(rec, OnnxAsrRec):
        return None
    return {"znacajke_s": round(m["znacajke_s"], 1), "koder_s": round(m["koder_s"], 1),
            "dekoder_s": round(m["dekoder_s"], 1), "dekoder_poziva": int(m["dekoder_poziva"]),
            "niti": getattr(rec, "niti", None), "dek_niti": getattr(rec, "dek_niti", None),
            "cjevovod": bool(rec.cjevovod)}


def prepoznaj_dijelove(rec, audio, dijelovi, skupina=SKUPINA, tijek=None, pomak=0.0, izjednaci=True):
    """Prepozna dijelove (u sekundama, unutar `audio`) po `skupina` odjednom → [riječi svakog dijela] u vremenu
    `audio` + pomak. `izjednaci`: glasnoća dijela na vrh 0,9 (M7.5b mjeri i bez toga). Prepoznavač s
    cjevovodom (fp32, M20.1c1) dobije sve dijelove odjednom, a napredak se javlja po dijelu kao i prije."""
    import numpy as np

    def tok(od, do):
        x = audio[int(round(od * SR)):int(round(do * SR))]
        vrh = float(np.abs(x).max()) if len(x) else 0.0
        if izjednaci and vrh > 1e-4:
            x = x * (VRH / vrh)
        st = rec.create_stream()
        st.accept_waveform(SR, x.astype(np.float32))
        return st

    def rijeci_toka(od, st):
        r = st.result
        return rijeci_iz_tokena(list(r.tokens), list(r.timestamps), list(getattr(r, "durations", None) or []),
                                list(getattr(r, "ys_log_probs", None) or []), pomak + od)

    if getattr(rec, "cjevovod", False) and skupina == 1 and len(dijelovi) > 1:
        streams = [tok(od, do) for od, do in dijelovi]
        rec.decode_streams(streams, gotov=(lambda i: tijek.javi(pomak + dijelovi[i][1])) if tijek else None)
        return [rijeci_toka(od, st) for (od, _do), st in zip(dijelovi, streams)]
    po_dijelu = []
    for k in range(0, len(dijelovi), skupina):
        grupa = dijelovi[k:k + skupina]
        streams = [tok(od, do) for od, do in grupa]
        rec.decode_streams(streams)
        for (od, _do), st in zip(grupa, streams):
            po_dijelu.append(rijeci_toka(od, st))
        if tijek:
            tijek.javi(pomak + grupa[-1][1])
    return po_dijelu


def prepoznaj(rec, audio, dijelovi, skupina=SKUPINA, tijek=None, pomak=0.0, izjednaci=True):
    """Kao prepoznaj_dijelove, ali sve riječi u jednom popisu."""
    return [w for ws in prepoznaj_dijelove(rec, audio, dijelovi, skupina, tijek, pomak, izjednaci) for w in ws]


# --- M7.5b: je li dio hrvatski? ---------------------------------------------------------------------------
# Parakeet ne prima jezik: hrvatsku rečenicu zna napisati kao češku, slovačku, slovensku ili poljsku
# (FLEURS hr: „singapulský zamenut premiéra … na konce", „vključujuće … pacienta"). Takav dio u hibridu ide
# whisperu s jezikom hr. Provjera je samo na tekstu (bez modela): slova kojih hrvatski nema, riječi koje
# hrvatski nema, slabi znakovi (q w x y, „ch", „th", -ou, „ie" bez j), niska vjerojatnost i premalo riječi.
HR_SLOVA = frozenset("abcdefghijklmnoprstuvzčćđšž")
SLABA_SLOVA = frozenset("qwxy")          # strane riječi i imena (Windows, New York) — samo slab znak
# Česte riječi drugih jezika kojih u hrvatskom nema — ni u kajkavskom (Moslavina: „kaj", „tak", „vse", „še",
# „če", „zdaj", „bil", „so", „jih", „naj", „sem", „kot" ne idu ovamo), ni u srpskom/bosanskom („pre", „sa"),
# ni kao hrvatska riječ drugog značenja („nebo", „som", „ste", „smo"). S kvačicama ionako hvata slovo.
# Kajkavski „v" i „z" (v Zagrebu, z njim) ipak ostaju: Parakeet ih piše kad sklizne u slovenski/češki, a
# kajkavski dio koji ode whisperu (s jezikom hr) samo traje dulje, ne postaje netočniji.
STRANE_RIJECI = frozenset("""
in ki tudi zelo lahko ker torej morda ampak
jsem jsi jsou jste jsme není také však jen už když který která které pro ale co ve ze mezi
sú alebo ktorý ktorá ktoré keď tiež veľmi
się nie jest że czy bardzo tylko oraz przez dla
the and of is you that with this are was have what
v z
""".split())
STRANI_POCETCI = ("vklju", "vključ")   # slovenski „vključno" (hrv. uključ-)
SLABI_PAROVI = ("ch", "th", "cz", "sz")  # češki/slovački/poljski/engleski; hrvatski ih nema (osim imena)
P_PRAG = 0.6           # prosječna vjerojatnost riječi u dijelu ispod toga → whisper (podesiti po mjerenju)
RIJECI_U_S = 0.6       # dio ≥ 4 s s manje od 0,6 riječi u sekundi: Parakeet je preskočio govor → whisper
SLABIH_BAREM = 2


def _cisto(rijec):
    return "".join(c for c in rijec.lower() if c.isalpha())


def znak_rijeci(rijec):
    """"jaka" (slovo ili riječ kojih hrvatski nema), "slaba" (q w x y, ch th cz sz, -ou, ie bez j) ili None."""
    r = _cisto(rijec)
    if not r:
        return None
    if any(c not in HR_SLOVA and c not in SLABA_SLOVA for c in r):
        return "jaka"
    if r in STRANE_RIJECI or r.startswith(STRANI_POCETCI):
        return "jaka"
    if any(c in SLABA_SLOVA for c in r) or any(x in r for x in SLABI_PAROVI) or r.endswith("ou") \
            or any(r[i:i + 2] == "ie" and (i == 0 or r[i - 1] != "j") for i in range(len(r) - 1)):
        return "slaba"
    return None


def ocijeni_dio(words, trajanje, p_prag=P_PRAG, rijeci_u_s=RIJECI_U_S, slabih=SLABIH_BAREM, znakovi=True,
                rijeci=True):
    """Riječi jednog dijela → razlog da ga prepozna whisper ili None (Parakeet je dobar).
    Razlozi redom: "prazno", "slova" (slovo kojeg hrvatski nema), "rijeci" (riječ drugog jezika),
    "slabo" (≥ 2 slaba znaka), "vjerojatnost" (prosjek < p_prag), "malo" (premalo riječi za trajanje).
    Pragovi 0/None isključuju taj znak (mjerenje uspoređuje pravila, tests/mjerenje_transkripcije.py)."""
    if not words:
        return "prazno" if trajanje >= 1.0 else None
    if znakovi:
        jaki_slova = jaki_rijeci = slabi = 0
        for w in words:
            z = znak_rijeci(w["w"])
            if z == "jaka":
                if any(c not in HR_SLOVA and c not in SLABA_SLOVA for c in _cisto(w["w"])):
                    jaki_slova += 1
                else:
                    jaki_rijeci += 1
            elif z == "slaba":
                slabi += 1
        if jaki_slova:
            return "slova"
        if jaki_rijeci and rijeci:
            return "rijeci"
        if slabih and slabi >= slabih:
            return "slabo"
    ps = [w["p"] for w in words if w.get("p") is not None]
    if p_prag and ps and sum(ps) / len(ps) < p_prag:
        return "vjerojatnost"
    if rijeci_u_s and trajanje >= 4.0 and len(words) / trajanje < rijeci_u_s:
        return "malo"
    return None


def prosjek_p(words):
    ps = [w["p"] for w in words if w.get("p") is not None]
    return round(sum(ps) / len(ps), 3) if ps else None


def transkribiraj(audio, govor, niti, mapa=None, tijek=None, ispis=print, najvise=DIO_NAJVISE, izjednaci=True,
                  po_dijelovima=False, kvant="int8", rub=RUB, rez=REZ, rec=None, pomak=0.0):
    """Snimka (ili jedan ~5-min dio duge snimke) : govor [(od, do)] iz VAD-a, u vremenu `audio` → (words,
    podaci o obradi). `po_dijelovima`: words je popis (dio (od, do), riječi dijela) — za hibrid (M7.5b).
    `rub`, `rez`: priprema dijelova (dijelovi_govora). `rec`: već učitan model (duga snimka u dijelovima
    učita ga jednom, M7.5b4c1). `pomak`: gdje `audio` počinje u snimci — riječi i dijelovi su u vremenu snimke."""
    trajanje = len(audio) / SR
    t0 = time.perf_counter()
    if rec is None:
        rec = ucitaj(mapa or ensure_model(ispis=ispis, kvant=kvant), niti, kvant)
    ucitano = time.perf_counter() - t0
    dijelovi = dijelovi_govora(govor, trajanje, najvise=najvise, rub=rub, rez=rez)
    t1 = time.perf_counter()
    po_dijelu = prepoznaj_dijelove(rec, audio, dijelovi, tijek=tijek, pomak=pomak, izjednaci=izjednaci)
    dijelovi = [(round(a + pomak, 3), round(b + pomak, 3)) for a, b in dijelovi]
    info = {"dijelova_modela": len(dijelovi), "ucitavanje_s": round(ucitano, 1),
            "prepoznavanje_s": round(time.perf_counter() - t1, 1),
            "govor_s": round(sum(b - a for a, b in dijelovi), 1),
            # za mjerenje (M7.5b): granice dijelova, razlog za whisper i prosječna vjerojatnost
            "dijelovi": [[a, b, ocijeni_dio(ws, b - a), prosjek_p(ws)] for (a, b), ws in zip(dijelovi, po_dijelu)]}
    if po_dijelovima:
        return list(zip(dijelovi, po_dijelu)), info
    return [w for ws in po_dijelu for w in ws], info
