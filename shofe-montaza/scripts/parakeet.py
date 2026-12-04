"""Drugi motor transkripcije (M7.5a, pokus): NVIDIA Parakeet TDT 0.6B v3 kroz sherpa-onnx, na procesoru.

Zašto: whisper large-v3-turbo na procesoru treba ~12–30 min za sat govora (ODLUKE.md, M7.4c), a cilj karte
(SPEC, modul 2) je 20 min za sve. Parakeet (transducer, bez dekodera s pažnjom) je na procesoru ~4–6× brži.
Zna 25 europskih jezika, među njima hrvatski (FLEURS hr: WER 12,5 % prema NVIDIJI), ali **ne prima jezik** —
sam ga prepozna, pa na lošem zvuku zna skliznuti u poljski ili engleski. Zato je zasad samo izbor
(`transcribe.py --motor parakeet`), a zadano ostaje whisper dok mjerenje na pravom hrvatskom govoru
(`mjerenje.yml`, FLEURS) ne pokaže točnost (ODLUKE.md).

Kako: govor se nađe istim VAD-om kao u whisperu (Silero iz faster-whispera), susjedni komadi govora spoje se
u dijelove ≤ 20 s rezane u tišini (autori izvoza: duga snimka u jednom komadu jako griješi i troši RAM),
svaki dio se izjednači po glasnoći i prepozna. Riječi se slože iz tokena (token s razmakom na početku
počinje novu riječ), s vremenom početka i trajanjem iz TDT-a i vjerojatnošću iz log-vjerojatnosti tokena.

Model (~490 MB, skida se jednom s GitHuba sherpa-onnxa u istu mapu kao modeli govornika): težine NVIDIA,
licenca CC BY 4.0 (dopušta i prodaju, uz navođenje autora), izvoz sherpa-onnx (Apache-2.0).
"""
import math
import shutil
import tarfile
import time
from pathlib import Path

import govornici  # models_dir, _download, sha256 (isti način skidanja kao modeli govornika)
from common import die

SR = 16000
IME = "parakeet-tdt-0.6b-v3"
TAR = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
URL = f"{govornici.REL}/asr-models/{TAR}.tar.bz2"
SHA256 = "1495e91b59d7fc53ddca91f3431758ec99f8fa253fdb0e1e851be0f72b14b0f9"
DATOTEKE = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
LICENCA = "CC BY 4.0 (težine: NVIDIA, parakeet-tdt-0.6b-v3), izvoz sherpa-onnx Apache-2.0"

DIO_NAJVISE = 20.0     # s: dijelovi za model (autori izvoza: 15–20 s, rezano u tišini)
SPOJI_RAZMAK = 2.0     # s: komadi govora bliži od toga idu u isti dio (ako stane)
RUB = 0.15             # s zvuka prije i poslije govora u dijelu
SKUPINA = 1            # dijelova u jednom pozivu: na procesoru 1 je najbrže i troši najmanje RAM-a
                       # (2 vCPU, 3,4 min: 1 → 20 s / 1,1 GB, 2 → 21 s / 1,3 GB, 4 → 23 s, 8 → 27 s / 2,5 GB)
OKVIR = 0.08           # s: korak kodera (8 × 10 ms); trajanje tokena kad ga sherpa ne javi
VRH = 0.9              # izjednačenje glasnoće dijela (tihi ulaz kvari prepoznavanje, sherpa-onnx #4024)


def mapa_modela(d=None):
    return Path(d or govornici.models_dir()) / TAR


def ensure_model(d=None, ispis=print):
    """Mapa s modelom; skine i raspakira (samo potrebne datoteke + README s licencom) kad nedostaje."""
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


def dijelovi_govora(govor, trajanje, najvise=DIO_NAJVISE, razmak=SPOJI_RAZMAK, rub=RUB):
    """[(od, do)] govora (VAD) → dijelovi za model: susjedni komadi spojeni dok dio ne prijeđe `najvise` s,
    rez uvijek u tišini; komad dulji od `najvise` (VAD ga ionako reže na max_speech_duration_s) ostaje sam.
    Svaki dio dobije `rub` s zvuka s obje strane, najviše do pola tišine prema susjedu (dijelovi se ne preklapaju)."""
    out = []
    for a, b in sorted(govor):
        if out and b - out[-1][0] <= najvise and a - out[-1][1] < razmak:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    res = []
    for i, (a, b) in enumerate(out):
        lijevo = (out[i - 1][1] + a) / 2 if i else 0.0
        desno = (b + out[i + 1][0]) / 2 if i + 1 < len(out) else trajanje
        res.append((round(max(lijevo, a - rub, 0.0), 3), round(min(desno, b + rub, trajanje), 3)))
    return res


def rijeci_iz_tokena(tokens, pocetci, trajanja=None, log_vjer=None, pomak=0.0):
    """Tokeni modela → riječi [{w, s, e, p}] kao u whisperu. Token koji počinje razmakom (ili '▁') počinje
    novu riječ; interpunkcija bez razmaka ide uz prethodnu riječ (kao „riječ," u whisperu)."""
    words, cur, lp = [], None, []

    def zatvori():
        if cur and cur["w"]:
            cur["p"] = round(math.exp(sum(lp) / len(lp)), 2) if lp else None
            words.append(cur)

    for i, tok in enumerate(tokens):
        t = float(pocetci[i])
        d = float(trajanja[i]) if trajanja is not None and i < len(trajanja) and trajanja[i] > 0 else OKVIR
        kraj = t + d
        novi = tok[:1] in (" ", "▁")
        txt = tok.lstrip(" ▁")
        if cur is None or (novi and txt):
            zatvori()
            cur, lp = {"w": txt, "s": round(pomak + t, 3), "e": round(pomak + kraj, 3)}, []
        else:
            cur["w"] += txt
            cur["e"] = round(pomak + kraj, 3)
        if log_vjer is not None and i < len(log_vjer):
            lp.append(float(log_vjer[i]))
    zatvori()
    return words


def ucitaj(mapa, niti):
    import sherpa_onnx
    m = Path(mapa)
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(m / "encoder.int8.onnx"), decoder=str(m / "decoder.int8.onnx"),
        joiner=str(m / "joiner.int8.onnx"), tokens=str(m / "tokens.txt"),
        model_type="nemo_transducer", num_threads=int(niti))


def prepoznaj(rec, audio, dijelovi, skupina=SKUPINA, tijek=None, pomak=0.0):
    """Prepozna dijelove (u sekundama, unutar `audio`) po `skupina` odjednom → riječi u vremenu `audio` + pomak."""
    import numpy as np
    words = []
    for k in range(0, len(dijelovi), skupina):
        grupa = dijelovi[k:k + skupina]
        streams = []
        for od, do in grupa:
            x = audio[int(round(od * SR)):int(round(do * SR))]
            vrh = float(np.abs(x).max()) if len(x) else 0.0
            if vrh > 1e-4:
                x = x * (VRH / vrh)
            st = rec.create_stream()
            st.accept_waveform(SR, x.astype(np.float32))
            streams.append(st)
        rec.decode_streams(streams)
        for (od, _do), st in zip(grupa, streams):
            r = st.result
            words += rijeci_iz_tokena(list(r.tokens), list(r.timestamps), list(getattr(r, "durations", None) or []),
                                      list(getattr(r, "ys_log_probs", None) or []), pomak + od)
        if tijek:
            tijek.javi(pomak + grupa[-1][1])
    return words


def transkribiraj(audio, govor, niti, mapa=None, tijek=None, ispis=print):
    """Cijela snimka: govor [(od, do)] iz VAD-a → (words, podaci o obradi)."""
    trajanje = len(audio) / SR
    t0 = time.perf_counter()
    rec = ucitaj(mapa or ensure_model(ispis=ispis), niti)
    ucitano = time.perf_counter() - t0
    dijelovi = dijelovi_govora(govor, trajanje)
    t1 = time.perf_counter()
    words = prepoznaj(rec, audio, dijelovi, tijek=tijek)
    return words, {"dijelova_modela": len(dijelovi), "ucitavanje_s": round(ucitano, 1),
                   "prepoznavanje_s": round(time.perf_counter() - t1, 1),
                   "govor_s": round(sum(b - a for a, b in dijelovi), 1)}
