"""M9.1a: razgovor PRAVIH hrvatskih glasova s poznatim govornikom — za SPEC modul 2 („govornik je točan u 9 od
10 rečenica"). Dosad se govornici.py mjerio samo na sintetskim espeak glasovima (12–13 / 13 rečenica) i na FLEURS
razgovoru u kojem je „glas" spol, a ne osoba (FLEURS nema oznaku govornika). Za Sunčani4M (Marko i Ivan, oba
muška glasa, plus gost) treba znati kako govornici.py radi s pravim ljudima.

Izvor: VoxPopuli (Meta, Wang i sur. 2021), hrvatski transkribirani dio — govori zastupnika u Europskom
parlamentu, svaka snimka s oznakom govornika (`speaker_id`) i spola. Licenca CC0. Skida se samo u CI-ju s
HuggingFacea (`facebook/voxpopuli`) u `--izvor`; ništa se ne sprema u repozitorij. Izvorni raspored (tsv + tar.gz)
na HF-u više ne postoji (404, prosinac 2026.) → skida se automatska parquet pretvorba (`refs/convert/parquet`).

Varijante (glasovi se biraju po količini snimki u izvoru, uvijek isti uz isto `--sjeme`):
  - `2m`  — dva muška glasa (Marko i Ivan: najteži slučaj za Sunčani4M)
  - `mz`  — muški i ženski glas
  - `3`   — dva muška i jedan ženski (domaćini + gost)
`--jedan-dan`: svaki glas samo iz dana s najviše njegovih snimki. Bez toga glas skuplja snimke s više sjednica
(drugi mikrofon, drugo mjesto u dvorani) — teže nego u autu, gdje su oba čovjeka cijelu epizodu na istom mjestu.
Razgovor: izmjena po 1–3 snimke (snimka obrezana na najviše 25 s u tišini), stanka 0,25–0,8 s unutar istog
glasa i 0,3–1,0 s kad se glas promijeni; `--kratki` udio izmjena dobije kratki upad drugog glasa (0,6–1,6 s,
„Da." / „Točno tako.", izrezan iz zasebnih snimki tog glasa u najtišem okviru) — ono što je espeak test
jedino promašivao. Svaka snimka izjednačena na −26 dBFS (kao FLEURS razgovor), pa razina ne otkriva govornika.
Ograničenje: svaki zastupnik govori svojim mikrofonom u dvorani (u autu su svi na istim mikrofonima) — buka auta
(make_buka_auta.py napravi na izlazu) to djelomično prekrije.

M9.2 (sat razgovora, kao epizoda): u test dijelu najjači glas ima ~22 min, muški 12–14 min — premalo za 60 min
dva glasa. `--dio` zato prima više dijelova (`test,dev,train`); glasovi se biraju iz svih zajedno. Iz `train`
(desetci sati, samo kao parquet) skida se samo prvih `--najvise-mb` MB datoteka (cijele datoteke redom).
Parquet konverzija velikih dijelova na HF-u može biti djelomična (`partial-train/`) — i to se prepoznaje.

Izlaz isti kao make_fleurs_razgovor: govor.wav (16 kHz mono) + referenca.json
{trajanje, izvor, varijanta, glasovi, recenice: [{t, s, e, govornik, kratko, id}], negovor: []}.

  python tests/make_voxpopuli_razgovor.py IZLAZ --varijanta 2m [--minuta 10] [--izvor MAPA] [--dio test[,dev,...]]
                                          [--najvise-mb MB]
  python tests/make_voxpopuli_razgovor.py popis --izvor MAPA [--dio test] [--najvise-mb MB]  # glasovi u izvoru
  python tests/make_voxpopuli_razgovor.py datoteke [--dio train]   # datoteke skupa na HF-u s veličinama
"""
import argparse
import csv
import io
import json
import random
import shutil
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_fleurs_govor import CILJ_DB, SUM, izjednaci  # noqa: E402
from make_fleurs_razgovor import obrezi  # noqa: E402

SR = 16000
JEZIK = "hr"
REPO = "facebook/voxpopuli"
HF = "https://huggingface.co"
IZVOR_OPIS = "VoxPopuli hr (Meta; Europski parlament, CC0)"
VARIJANTE = {
    # ime: (spolovi glasova redom, opis)
    "2m": (("m", "m"), "dva muška glasa"),
    "mz": (("m", "z"), "muški i ženski glas"),
    "3": (("m", "m", "z"), "dva muška i jedan ženski glas"),
    # M9.2b: gost s malo govora (na satu ispod 2 % govora, iznad granice komadića od 20 s) — mora ostati govornik
    "2m_gost": (("m", "m", "m"), "dva muška glasa i gost (treći muški glas, malo govora)"),
}
GOST_S = {"2m_gost": 45.0}  # koliko sekundi govori gost (zadnji glas varijante), raspoređeno kroz cijelu snimku
GOST_NAJDULJE_S = 12.0
NAJDULJE_S = 25.0
KRATKO_S = (0.6, 1.6)
ZA_KRATKE = 0.2           # udio snimki svakog glasa koji ide samo u kratke upade


# ---------------------------------------------------------------- skidanje

def _get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "shofe-ci"})
    return urllib.request.urlopen(req, timeout=timeout)


def _skini(url, cilj):
    cilj = Path(cilj)
    if cilj.exists() and cilj.stat().st_size:
        return cilj
    cilj.parent.mkdir(parents=True, exist_ok=True)
    print(f"skidam {url}", flush=True)
    tmp = cilj.with_name(cilj.name + ".dio")
    with _get(url, 600) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(cilj)
    return cilj


def stablo(revizija="main", put=f"data/{JEZIK}"):
    """Datoteke skupa na HuggingFaceu (API stabla) kao {put: veličina u bajtovima}. Prazno ako API nije dostupan."""
    rev = urllib.parse.quote(revizija, safe="")
    url = f"{HF}/api/datasets/{REPO}/tree/{rev}/{put}?recursive=true"
    try:
        with _get(url, 60) as r:
            return {x["path"]: int(x.get("size") or 0) for x in json.load(r) if x.get("type") == "file"}
    except Exception as e:  # noqa: BLE001
        print(f"napomena: popis {url} nije dostupan ({e})", flush=True)
        return {}


def popis_datoteka(revizija="main", put=f"data/{JEZIK}"):
    return list(stablo(revizija, put))


def do_velicine(putevi, velicine, najvise_mb=None):
    """Prve datoteke redom dok zbroj ne prijeđe `najvise_mb` (barem jedna; None = sve)."""
    if not najvise_mb:
        return list(putevi)
    out, zbroj = [], 0
    for p in putevi:
        if out and zbroj + velicine.get(p, 0) > najvise_mb * 1e6:
            break
        out.append(p)
        zbroj += velicine.get(p, 0)
    return out


def parquet_dijela(putevi, dio):
    """Parquet datoteke dijela iz konverzije: `hr/<dio>/0000.parquet` ili djelomična `hr/partial-<dio>/…`.
    Cijela konverzija ima prednost pred djelomičnom. `dev` se u konverziji zove `validation`."""
    for d in ([dio, "validation"] if dio == "dev" else [dio]):
        cijele = sorted(p for p in putevi if f"/{d}/" in p and p.endswith(".parquet"))
        out = cijele or sorted(p for p in putevi if f"/partial-{d}/" in p and p.endswith(".parquet"))
        if out:
            return out
    return []


def odaberi_datoteke(putevi, dio="test", jezik=JEZIK):
    """Iz popisa stabla: (tsv, [tar.gz ...]) izvornog oblika skupa (data/hr/asr_test.tsv +
    data/hr/test/test_part_N.tar.gz). None ako ga nema."""
    tsv = f"data/{jezik}/asr_{dio}.tsv"
    tarovi = sorted(p for p in putevi if p.startswith(f"data/{jezik}/{dio}/") and p.endswith(".tar.gz"))
    if tsv in putevi and tarovi:
        return tsv, tarovi
    return None


def preuzmi(mapa, dio="test", jezik=JEZIK, najvise_mb=None):
    """Skine VoxPopuli `dio` u `mapa` (što postoji, ne skida ponovo). Vrati opis izvora:
    {"oblik": "tar", "tsv": put, "tarovi": [...]} ili {"oblik": "parquet", "parquet": [...]}.
    najvise_mb: skini samo prve datoteke dijela do toliko MB (za `train`, koji ima desetke sati)."""
    mapa = Path(mapa) / (dio if not najvise_mb else f"{dio}_{int(najvise_mb)}mb")
    gotovo = mapa / "izvor.json"
    if gotovo.exists():
        return json.loads(gotovo.read_text(encoding="utf-8"))
    velicine = stablo()
    izbor = odaberi_datoteke(list(velicine), dio, jezik)
    if izbor is None:  # API ne radi: izvorni raspored po imenu (tsv + prvi dio)
        izbor = (f"data/{jezik}/asr_{dio}.tsv", [f"data/{jezik}/{dio}/{dio}_part_0.tar.gz"])
    tsv, tarovi = izbor
    tarovi = do_velicine(tarovi, velicine, najvise_mb)
    try:
        opis = {"oblik": "tar", "tsv": str(_skini(f"{HF}/datasets/{REPO}/resolve/main/{tsv}", mapa / Path(tsv).name)),
                "tarovi": [str(_skini(f"{HF}/datasets/{REPO}/resolve/main/{t}", mapa / Path(t).name))
                           for t in tarovi]}
    except Exception as e:  # noqa: BLE001 — skup pretvoren samo u parquet
        print(f"napomena: izvorni oblik nije dostupan ({e}) → parquet", flush=True)
        pv = stablo("refs/convert/parquet", jezik)
        putevi = do_velicine(parquet_dijela(list(pv), dio), pv, najvise_mb)
        if not putevi:
            raise RuntimeError(f"VoxPopuli {jezik} {dio}: nema ni tar ni parquet datoteka") from e
        print(f"parquet {dio}: {len(putevi)} datoteka, {sum(pv.get(p, 0) for p in putevi) / 1e6:.0f} MB", flush=True)
        rev = urllib.parse.quote("refs/convert/parquet", safe="")
        opis = {"oblik": "parquet", "parquet": [
            str(_skini(f"{HF}/datasets/{REPO}/resolve/{rev}/{p}", mapa / p.replace("/", "_"))) for p in sorted(putevi)]}
    gotovo.write_text(json.dumps(opis, ensure_ascii=False, indent=1), encoding="utf-8")
    return opis


# ---------------------------------------------------------------- čitanje

def _spol(g):
    g = (g or "").strip().lower()
    return "m" if g in ("male", "m", "muški") else "z" if g in ("female", "f", "ženski", "z") else "?"


def citaj_tsv(tekst):
    """asr_<dio>.tsv (zaglavlje: id, raw_text, normalized_text, speaker_id, split, gender, …)."""
    redci = []
    for r in csv.DictReader(io.StringIO(tekst), delimiter="\t", quoting=csv.QUOTE_NONE):
        if not r.get("id") or not r.get("speaker_id"):
            continue
        redci.append({"id": r["id"].strip(), "tekst": (r.get("raw_text") or r.get("normalized_text") or "").strip(),
                      "govornik": r["speaker_id"].strip(), "spol": _spol(r.get("gender"))})
    return redci


def dekodiraj(podaci):
    """Bajtovi zvučne datoteke (wav / flac / …) → mono float32 16 kHz. WAV 16 kHz 16-bit bez ffmpega."""
    try:
        with wave.open(io.BytesIO(podaci)) as w:
            if w.getframerate() == SR and w.getsampwidth() == 2:
                x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
                return x.reshape(-1, w.getnchannels()).mean(axis=1) if w.getnchannels() > 1 else x
    except (wave.Error, EOFError):
        pass
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"],
                       input=podaci, capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def ucitaj(opis, ids=None):
    """(redci, {id: zvuk}) — zvuk samo za `ids` (None = bez zvuka, samo popis)."""
    ids = set(ids) if ids is not None else set()
    snimke = {}
    if opis["oblik"] == "tar":
        redci = citaj_tsv(Path(opis["tsv"]).read_text(encoding="utf-8"))
        if ids:
            for t in opis["tarovi"]:
                with tarfile.open(t, "r:gz") as tf:
                    for m in tf:
                        if not m.isfile():
                            continue
                        stem = Path(m.name).name.rsplit(".", 1)[0]
                        if stem in ids and stem not in snimke:
                            snimke[stem] = dekodiraj(tf.extractfile(m).read())
        return redci, snimke
    import pyarrow as pa  # samo u CI-ju, kad je skup samo u parquetu
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    redci = []
    for p in opis["parquet"]:
        imena = pq.read_schema(p).names
        stupci = [c for c in imena if c != "audio"]
        t = pq.read_table(p, columns=stupci)
        idc = "audio_id" if "audio_id" in imena else "id"
        if ids:  # zvuk samo traženih redaka (train datoteka ima ~GB zvuka)
            t = pq.read_table(p, columns=stupci + ["audio"])
            t = t.filter(pc.is_in(pc.cast(t[idc], pa.string()), value_set=pa.array(sorted(ids), pa.string())))
        for r in t.to_pylist():
            rid = str(r.get("audio_id") or r.get("id"))
            redci.append({"id": rid, "tekst": (r.get("raw_text") or r.get("normalized_text") or "").strip(),
                          "govornik": str(r.get("speaker_id")), "spol": _spol(r.get("gender"))})
            if rid in ids and isinstance(r.get("audio"), dict) and r["audio"].get("bytes"):
                snimke[rid] = dekodiraj(r["audio"]["bytes"])
    return redci, snimke


def dijelovi(dio):
    """„test,dev" / „test+dev" / ["test", "dev"] → ["test", "dev"]."""
    if isinstance(dio, (list, tuple)):
        return [str(d) for d in dio]
    return [d.strip() for d in str(dio).replace("+", ",").split(",") if d.strip()]


def preuzmi_vise(mapa, dio="test", najvise_mb=None):
    """Opisi izvora za svaki dio; `najvise_mb` vrijedi samo za `train` (test i dev su mali)."""
    return [preuzmi(mapa, d, najvise_mb=najvise_mb if d == "train" else None) for d in dijelovi(dio)]


def ucitaj_vise(opisi, ids=None):
    """Kao ucitaj(), za više dijelova zajedno (isti zastupnik u više dijelova = isti glas)."""
    if isinstance(opisi, dict):
        return ucitaj(opisi, ids)
    redci, snimke, vidjeni = [], {}, set()
    for o in opisi:
        r, s = ucitaj(o, ids)
        redci += [x for x in r if x["id"] not in vidjeni]
        vidjeni |= {x["id"] for x in r}
        snimke.update({k: v for k, v in s.items() if k not in snimke})
    return redci, snimke


# ---------------------------------------------------------------- slaganje

def glasovi(redci):
    """{speaker_id: {"spol", "snimki"}} po broju snimki (silazno, pa po id-u)."""
    out = {}
    for r in redci:
        g = out.setdefault(r["govornik"], {"spol": r["spol"], "snimki": 0})
        g["snimki"] += 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1]["snimki"], kv[0])))


def odaberi_glasove(redci, varijanta):
    """Glasovi za varijantu: za svaki traženi spol sljedeći glas tog spola s najviše snimki."""
    spolovi, _ = VARIJANTE[varijanta]
    po_spolu = {}
    for gid, g in glasovi(redci).items():
        po_spolu.setdefault(g["spol"], []).append(gid)
    out = []
    for s in spolovi:
        if not po_spolu.get(s):
            raise ValueError(f"varijanta {varijanta}: nema dovoljno glasova spola {s} u izvoru")
        out.append(po_spolu[s].pop(0))
    return out


def dan(rid):
    """Dan snimanja iz VoxPopuli id-a („20180313-0900-PLENARY-15-hr_20180313-16:14:53_3" → „20180313")."""
    p = str(rid).split("-", 1)[0]
    return p if len(p) == 8 and p.isdigit() else str(rid).split("_", 1)[0]


def samo_jedan_dan(redci, odabrani):
    """Svakom odabranom glasu ostavi samo snimke dana s najviše njegovih snimki (isti mikrofon i dvorana, kao
    dva čovjeka u istom autu); ostali glasovi ostaju kakvi jesu."""
    najbolji = {}
    for gid in odabrani:
        dani = {}
        for r in redci:
            if r["govornik"] == gid:
                dani[dan(r["id"])] = dani.get(dan(r["id"]), 0) + 1
        najbolji[gid] = max(sorted(dani), key=dani.get)
    return [r for r in redci if r["govornik"] not in najbolji or dan(r["id"]) == najbolji[r["govornik"]]]


def _tihi_rez(x, od_s, do_s, okvir=0.02):
    """Indeks najtišeg okvira od 20 ms između od_s i do_s (rez bez sredine riječi koliko god se može)."""
    n = int(okvir * SR)
    a, b = int(od_s * SR) // n, min(len(x), int(do_s * SR)) // n
    if b <= a + 1:
        return min(len(x), int(do_s * SR))
    e = [float(np.mean(x[i * n:(i + 1) * n] ** 2)) for i in range(a, b)]
    return (a + int(np.argmin(e))) * n + n // 2


def _izblijedi(x, ms=20):
    n = min(len(x) // 2, int(ms / 1000 * SR))
    if n > 0:
        x = x.copy()
        x[:n] *= np.linspace(0, 1, n, dtype=np.float32)
        x[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
    return x


def pripremi(x, najdulje=NAJDULJE_S, cilj_db=CILJ_DB):
    x = obrezi(np.asarray(x, np.float32))
    if len(x) > najdulje * SR:
        x = _izblijedi(x[:_tihi_rez(x, najdulje - 5, najdulje)])
    return izjednaci(x, cilj_db)


def kratki_upad(x, rnd, cilj_db=CILJ_DB):
    """0,6–1,6 s s početka snimke, rezano u najtišem okviru, s pretapanjem (kratki odgovor „Da.")."""
    x = obrezi(np.asarray(x, np.float32))
    if len(x) < KRATKO_S[0] * SR:
        return None
    kraj = _tihi_rez(x, KRATKO_S[0], min(KRATKO_S[1], len(x) / SR))
    return izjednaci(_izblijedi(x[:kraj]), cilj_db)


def slozi(redci, snimke, odabrani, minuta, sjeme=7, kratki=0.15, cilj_db=CILJ_DB, gost_s=None):
    """Razgovor odabranih glasova (govornik 1..n redom `odabrani`). Vrati (zvuk, recenice).
    gost_s: zadnji glas je gost — govori samo ~gost_s sekundi u odvojenim javljanjima (do 12 s) jednoliko kroz
    snimku, bez kratkih upada; ostali glasovi razgovaraju kao inače."""
    rnd = random.Random(sjeme)
    po_glasu, za_kratke = {}, {}
    for gi, gid in enumerate(odabrani, 1):
        rs = sorted((r for r in redci if r["govornik"] == gid and r["id"] in snimke), key=lambda r: r["id"])
        rnd.shuffle(rs)
        k = int(len(rs) * ZA_KRATKE) if kratki > 0 and len(rs) >= 5 else 0
        za_kratke[gi], po_glasu[gi] = rs[:k], rs[k:]
    dijelovi, recenice = [np.zeros(int(0.5 * SR), np.float32)], []
    t, g = 0.5, 1

    def dodaj(x, r, gi, kratko):
        nonlocal t
        recenice.append({"t": "" if kratko else r["tekst"], "s": round(t, 3), "e": round(t + len(x) / SR, 3),
                         "govornik": gi, "kratko": kratko, "id": r["id"]})
        dijelovi.append(x)
        t += len(x) / SR

    def stanka(a, b):
        nonlocal t
        n = int(rnd.uniform(a, b) * SR)
        dijelovi.append(np.zeros(n, np.float32))
        t += n / SR

    n_gl = len(odabrani)
    gost = n_gl if gost_s else None
    glavni = [i for i in range(1, n_gl + 1) if i != gost]
    if gost:
        javljanja = max(1, round(gost_s / (GOST_NAJDULJE_S * 0.75)))
        razmak = minuta * 60 / (javljanja + 1)
        gost_ostalo, sljedeci_gost = float(gost_s), razmak
    while t < minuta * 60 and any(po_glasu[i] for i in glavni):
        if not po_glasu[g] or g == gost:
            g = next(i for i in glavni if po_glasu[i])
        for j in range(rnd.randint(1, 3)):
            if not po_glasu[g] or t >= minuta * 60:
                break
            if j:
                stanka(0.25, 0.8)
            dodaj(pripremi(snimke[po_glasu[g][0]["id"]], cilj_db=cilj_db), po_glasu[g].pop(0), g, False)
        drugi = [i for i in glavni if i != g]
        if gost and t >= sljedeci_gost and gost_ostalo >= 1.5 and po_glasu[gost]:
            r = po_glasu[gost].pop(0)
            x = pripremi(snimke[r["id"]], najdulje=max(6.0, min(GOST_NAJDULJE_S, gost_ostalo)), cilj_db=cilj_db)
            if len(x) > (gost_ostalo + 1.0) * SR:
                x = _izblijedi(x[:int((gost_ostalo + 1.0) * SR)])
            stanka(0.3, 0.8)
            dodaj(x, r, gost, False)
            gost_ostalo -= len(x) / SR
            sljedeci_gost += razmak
        if kratki > 0 and rnd.random() < kratki:
            k = rnd.choice(drugi)
            if za_kratke[k]:
                r = za_kratke[k][0]
                za_kratke[k] = za_kratke[k][1:] + [r]  # isti upad smije opet, ali tek kad se drugi potroše
                x = kratki_upad(snimke[r["id"]], rnd, cilj_db)
                if x is not None:
                    stanka(0.3, 0.7)
                    dodaj(x, r, k, True)
                    drugi = [i for i in drugi if i != k] or drugi
        stanka(0.3, 1.0)
        g = rnd.choice(drugi)
    dijelovi.append(np.zeros(int(0.8 * SR), np.float32))
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, SUM, len(zvuk)).astype(np.float32)
    return zvuk, recenice


def pisi_wav(put, x):
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def napravi(izlaz, varijanta="2m", minuta=10.0, izvor=None, dio="test", sjeme=7, kratki=0.15, opis=None,
            jedan_dan=False, najvise_mb=None, gost_s=None):
    izlaz = Path(izlaz)
    opis = opis or preuzmi_vise(Path(izvor) if izvor else izlaz.parent / "voxpopuli_izvor", dio, najvise_mb)
    redci, _ = ucitaj_vise(opis)
    sv = glasovi(redci)
    odabrani = odaberi_glasove(redci, varijanta)
    if jedan_dan:
        redci = samo_jedan_dan(redci, odabrani)
    ids = {r["id"] for r in redci if r["govornik"] in odabrani}
    _, snimke = ucitaj_vise(opis, ids)
    gost_s = gost_s if gost_s is not None else GOST_S.get(varijanta)
    zvuk, recenice = slozi(redci, snimke, odabrani, minuta, sjeme, kratki, gost_s=gost_s)
    izlaz.mkdir(parents=True, exist_ok=True)
    pisi_wav(izlaz / "govor.wav", zvuk)
    gl = {}
    for gi, gid in enumerate(odabrani, 1):
        ukupno = sum(len(snimke[r["id"]]) for r in redci if r["govornik"] == gid and r["id"] in snimke) / SR
        gl[str(gi)] = {"speaker_id": gid, "spol": sv[gid]["spol"], "snimki_u_izvoru": sv[gid]["snimki"],
                       "minuta_u_izvoru": round(ukupno / 60, 1),
                       "dana": len({dan(r["id"]) for r in recenice if r["govornik"] == gi}),
                       "recenica": sum(1 for r in recenice if r["govornik"] == gi and not r["kratko"]),
                       "kratkih": sum(1 for r in recenice if r["govornik"] == gi and r["kratko"]),
                       "govori_s": round(sum(r["e"] - r["s"] for r in recenice if r["govornik"] == gi), 1)}
    ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme, "izvor": f"{IZVOR_OPIS}, {'+'.join(dijelovi(dio))}",
           "govor": "voxpopuli", "varijanta": varijanta, "opis": VARIJANTE[varijanta][1] + (", svaki glas iz jednog dana" if jedan_dan else ""),
           "jedan_dan": bool(jedan_dan), "gost_s": gost_s, "razina_db": CILJ_DB, "glasovi": gl, "recenice": recenice, "negovor": []}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{varijanta}: {ref['trajanje'] / 60:.1f} min, {len(recenice)} rečenica "
          f"({sum(r['kratko'] for r in recenice)} kratkih), glasovi "
          + ", ".join(f"{k}={v['speaker_id']} ({v['spol']}, {v['minuta_u_izvoru']} min, {v['dana']} dana, "
                      f"govori {v['govori_s']:g} s)"
                    for k, v in gl.items())
          + f" → {izlaz}", flush=True)
    if ref["trajanje"] < minuta * 60 * 0.8:
        print(f"napomena: odabrani glasovi imaju premalo snimki za {minuta:g} min", flush=True)
    return ref


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "datoteke":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--dio", default="test,dev,train")
        a = ap.parse_args(argv)
        izvorno, pq_ = stablo(), stablo("refs/convert/parquet", JEZIK)
        for d in dijelovi(a.dio):
            izbor = odaberi_datoteke(list(izvorno), d) or (None, [])
            pqd = parquet_dijela(list(pq_), d)
            print(f"{d}: izvorno {len(izbor[1])} tar ({sum(izvorno.get(p, 0) for p in izbor[1]) / 1e6:.0f} MB), "
                  f"parquet {len(pqd)} ({sum(pq_.get(p, 0) for p in pqd) / 1e6:.0f} MB)"
                  + "".join(f"\n  {p}\t{pq_.get(p, 0) / 1e6:.0f} MB" for p in pqd), flush=True)
        return 0
    if argv and argv[0] == "popis":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("--izvor", required=True)
        ap.add_argument("--dio", default="test")
        ap.add_argument("--najvise-mb", type=float)
        a = ap.parse_args(argv)
        redci, _ = ucitaj_vise(preuzmi_vise(a.izvor, a.dio, a.najvise_mb))
        for gid, g in glasovi(redci).items():
            print(f"{gid}\t{g['spol']}\t{g['snimki']}")
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--varijanta", choices=sorted(VARIJANTE), default="2m")
    ap.add_argument("--minuta", type=float, default=10.0)
    ap.add_argument("--izvor")
    ap.add_argument("--dio", default="test", help="dio ili više dijelova zarezom: test,dev,train")
    ap.add_argument("--najvise-mb", type=float, help="iz train dijela skini samo prve datoteke do toliko MB")
    ap.add_argument("--sjeme", type=int, default=7)
    ap.add_argument("--kratki", type=float, default=0.15, help="udio izmjena s kratkim upadom drugog glasa")
    ap.add_argument("--jedan-dan", action="store_true",
                    help="svaki glas samo iz jednog dana snimanja (isti mikrofon, kao u autu)")
    ap.add_argument("--gost-s", type=float, help="koliko sekundi govori gost (zadnji glas; 2m_gost: 45)")
    a = ap.parse_args(argv)
    napravi(a.izlaz, a.varijanta, a.minuta, a.izvor, a.dio, a.sjeme, a.kratki, jedan_dan=a.jedan_dan,
            najvise_mb=a.najvise_mb, gost_s=a.gost_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
