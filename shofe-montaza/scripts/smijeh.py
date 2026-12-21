"""Smijeh i pljesak iz zvuka (M16.3) — za kartu videa.

  python smijeh.py shofe_projekt          → ispiše smijeh i pljesak u source.mp4 (analyze.py ih upiše u analiza.json)
  python smijeh.py preuzmi                → samo skine model (CI, priprema bez interneta kasnije)

Iz teksta se smijeh ne vidi (whisper ga ne piše), a baš je on znak poante. Zato analyze.py pusti mali model
oznaka zvuka (CED-small, AudioSet, Apache-2.0, 23 MB; nastupi.py koristi manji CED-tiny) preko cijele snimke u
prozorima od PROZOR s (korak KORAK s). „Smijeh" = vjerojatnost da se čuje BILO KOJA oznaka smijeha (Laughter,
Giggle, Snicker, Belly laugh, Chuckle…: 1 − Π(1 − p), „noisy-or") — model isti smijeh razdijeli na više oznaka,
pa najveća pojedina podcijeni tihi smijeh uz govor. „Pljesak" = najveća od Clapping, Cheering, Applause.
Dio počne kad vjerojatnost prijeđe PRAG, traje dok je iznad PRAG × NASTAVAK; rupe kraće od SPOJI se spajaju.
Model, način i pragovi izmjereni su na 8 pravih sastanaka sa smijehom (AMI, CC BY 4.0) i na hrvatskom govoru bez
smijeha, čistom i u buci auta (tests/mjerenje_smijeha.py, smijeh.yml, ODLUKE.md 2026-12-10, M16.3b).

analiza.json "zvukovi": [{"vrsta": "smijeh"|"pljesak", "od", "do", "sigurnost", "iza": id odsječka prije,
"kraj_zvuka": gdje je smijeh utihnuo prema glasnoći (M16.3d; samo smijeh, kad se zna)}].
Model se skida pri prvom pokretanju (~100 MB arhiva, ostaje 23 MB). SHOFE_ZVUKOVI=0 isključi, `ako_postoji` =
samo ako je model već skinut (testovi), bez toga se skine.
"""
import os
import sys
import time
from pathlib import Path

import python_izbor  # noqa: F401  (prvo: zapisani Python, M25.2)
import numpy as np

SR = 16000
# Izmjereno na AMI (smijeh.yml): prozor 4 s / korak 1 s je bitno precizniji od 2 s / 0,5 s i 1 s / 0,5 s
# (91 % naspram 73 % i 55 % uz isti odziv) — model je učen na 10 s isječcima, kratki prozor ga zbunjuje.
# Prozor 8 s nađe malo više, ali dio je onda dug ~12 s i počne ~5 s prije smijeha → kriva „rečenica prije".
# M16.3b (8 sastanaka, 184 min, 150 važnih smijeha): CED-tiny + najveća oznaka, prag 0,10 → 92 % točnih, 46 %
# važnih nađeno; CED-small + noisy-or, prag 0,06 → 88 % točnih, 69 % važnih (62 % na prva 4 sastanka, na kojima
# je biran stari prag), 0 krivih na 30 min hrvatskog govora (čisto i u buci auta). CED-small je brz kao tiny (54–78 s na sat zvuka u CI-ju).
PROZOR = 4.0       # s zvuka koje model gleda odjednom (isto kao nastupi.py)
KORAK = 1.0        # s između prozora
NASTAVAK = 0.5     # dio traje dok je vjerojatnost ≥ PRAG × NASTAVAK
SPOJI = 1.0        # s: kraće rupe između dva komada iste vrste se spajaju
PRAG = {"smijeh": 0.06, "pljesak": 0.40}

# Model: CED-small (Apache-2.0, RicherMans/CED; ONNX k2-fsa/sherpa-onnx), int8 iz arhive izdanja.
CED = "small"
TAR = f"sherpa-onnx-ced-{CED}-audio-tagging-2024-04-19"
MODEL = f"smijeh_ced_{CED}.onnx"
MODEL_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/{TAR}.tar.bz2"
MODEL_SHA = "a3c9ef3e7f8dcf2720b148bb3c32a882a896a4abb00450a6c091772c54d11ef5"
MODEL_LIC = "Apache-2.0 (CED, RicherMans/CED; ONNX k2-fsa/sherpa-onnx)"

# AudioSet indeksi (class_labels_indices.csv uz model; isti poredak kao u nastupi.py)
GRUPE = {
    "smijeh": (16, 17, 18, 19, 20, 21),   # Laughter, Baby laughter, Giggle, Snicker, Belly laugh, Chuckle/chortle
    "pljesak": (63, 66, 67),              # Clapping, Cheering, Applause
}
VRSTE = tuple(GRUPE)
# kako se oznake jedne grupe spoje u jednu vjerojatnost: "ili" = 1 − Π(1 − p) (smijeh), "max" = najveća (pljesak)
SPAJANJE = {"smijeh": "ili", "pljesak": "max"}


def spoji_grupe(P, idx, grupe=GRUPE, spajanje=None):
    """(n, len(idx)) vjerojatnosti oznaka AudioSeta → (n, len(grupe)) po pravilu SPAJANJE."""
    spajanje = {**SPAJANJE, **(spajanje or {})}
    idx = list(idx)
    out = []
    for ime, g in grupe.items():
        Q = np.clip(P[:, [idx.index(i) for i in g if i in idx]], 0.0, 1.0)
        out.append(1.0 - np.prod(1.0 - Q, axis=1) if spajanje.get(ime, "max") == "ili" else Q.max(axis=1))
    return np.stack(out, axis=1).astype(np.float32)


def vjerojatnosti_oznaka(samples, at, prozor=PROZOR, korak=KORAK, idx=None):
    """Po prozoru vjerojatnost svake oznake AudioSeta iz `idx` (None = svih 527) → (n, len(idx));
    prozor i = [i*korak, i*korak+prozor]."""
    x = samples.astype(np.float32)
    if samples.dtype == np.int16:
        x /= 32768.0
    idx = np.arange(527) if idx is None else np.asarray(idx)
    win, hop = int(prozor * SR), int(korak * SR)
    n = max(1, int(np.ceil(max(len(x) - win, 0) / hop)) + 1)
    out = np.zeros((n, len(idx)), np.float32)
    p = np.zeros(527, np.float32)
    for i in range(n):
        seg = x[i * hop: i * hop + win]
        if len(seg) < SR // 2:
            seg = np.pad(seg, (0, SR // 2 - len(seg)))
        if not np.any(seg):           # digitalna tišina: model bi svejedno nešto rekao, a tu sigurno nema smijeha
            continue
        st = at.create_stream()
        st.accept_waveform(SR, seg)
        p[:] = 0
        for e in at.compute(st, top_k=527):
            p[e.index] = e.prob
        out[i] = p[idx]
    return out


def vjerojatnosti(samples, at, prozor=PROZOR, korak=KORAK, grupe=GRUPE, spajanje=None):
    """Po prozoru vjerojatnost svake grupe oznaka (spoji_grupe) → (n, len(grupe)); prozor i = [i*korak, i*korak+prozor]."""
    sve = sorted({i for g in grupe.values() for i in g})
    return spoji_grupe(vjerojatnosti_oznaka(samples, at, prozor, korak, sve), sve, grupe, spajanje)


def nadji(P, trajanje, prozor=PROZOR, korak=KORAK, prag=None, nastavak=NASTAVAK, spoji=SPOJI, vrste=VRSTE):
    """P iz vjerojatnosti() → [{"vrsta", "od", "do", "sigurnost"}] poredano po vremenu.

    Prozor u kojem model čuje smijeh pokriva prozor s; dio je srednja polovica prvog do srednje polovice zadnjeg
    prozora u nizu (smijeh je negdje unutra, ne nužno na rubu)."""
    prag = {**PRAG, **(prag or {})}
    out = []
    n = len(P)
    if not n:
        return out
    for k, vrsta in enumerate(vrste):
        v = P[:, k]
        jak = v >= prag[vrsta]
        dalje = v >= prag[vrsta] * nastavak
        on = np.zeros(n, bool)
        i = 0
        while i < n:
            if jak[i]:
                a = i
                while a > 0 and dalje[a - 1] and not on[a - 1]:
                    a -= 1
                b = i
                while b + 1 < n and dalje[b + 1]:
                    b += 1
                on[a:b + 1] = True
                i = b + 1
            else:
                i += 1
        dijelovi = []
        i = 0
        while i < n:
            if on[i]:
                j = i
                while j + 1 < n and on[j + 1]:
                    j += 1
                od = i * korak + prozor / 4
                do = j * korak + prozor * 3 / 4
                sig = float(v[i:j + 1].max())
                if dijelovi and od - dijelovi[-1][1] < spoji:
                    dijelovi[-1][1] = do
                    dijelovi[-1][2] = max(dijelovi[-1][2], sig)
                else:
                    dijelovi.append([od, do, sig])
                i = j + 1
            else:
                i += 1
        for od, do, sig in dijelovi:
            od, do = max(0.0, od), min(trajanje, do)
            if do > od:
                out.append({"vrsta": vrsta, "od": round(od, 2), "do": round(do, 2), "sigurnost": round(sig, 2)})
    out.sort(key=lambda z: (z["od"], z["vrsta"]))
    return out


def uz_odsjecke(zvukovi, odsjecci, iza_najvise=2.0):
    """Svakom zvuku `iza` = id odsječka (rečenice) nakon kojeg se čuje (kraj ≤ 2 s prije početka zvuka ili zvuk
    unutar odsječka); odsječak dobije `smijeh: true` / `pljesak: true` — poanta je obično rečenica prije smijeha."""
    for z in zvukovi:
        prije = [s for s in odsjecci if s["od"] <= z["od"] + 0.5 and s["do"] >= z["od"] - iza_najvise]
        if not prije:
            continue
        s = max(prije, key=lambda s: s["od"])   # zadnja rečenica koja je počela prije smijeha
        if s.get("id") is not None:
            z["iza"] = s["id"]
        s[z["vrsta"]] = True
    return zvukovi


# ---------------------------------------------------------------- smijeh ostaje u montaži (M16.3c)
# Rezanje pauza zadrži samo riječi (+ 0,12 s), a smijeh iza poante je u pauzi → bio je izrezan (isto se žale
# korisnici Descripta: „uklanjanje tišine makne i smijeh"). Sad se raspon iza zadnje zadržane riječi produlji kroz
# smijeh koji tu počinje. Rubovi su iz prozora od 4 s, pa su široki: na 8 AMI sastanaka nađeni smijeh završava
# ~1,6 s (medijan) iza pravog kraja i počne ~2 s prije → kraj se uzme REP_ODMAK ranije, najviše REP_MAX iza
# riječi (dulji smijeh se u reelu utiša na rezu). ODLUKE.md 2026-12-10 (M16.3c).
REP_POCETAK = 1.5   # s: smijeh mora početi najkasnije toliko iza kraja riječi (nađeni počinje ~2 s ranije od pravog)
REP_ODMAK = 0.75    # s: kraj produljenja = kraj nađenog smijeha − ovo
REP_MAX = 3.0       # s: najviše toliko smijeha iza riječi
REP_GOVOR = 1.0     # s: ako sljedeća riječ počne prije od + ovo, govor se nastavio prije smijeha (nađeni od je rano)


def kraj_repa(z):
    """Do kad smijeh iz analiza.json / edit.json smije ostati iza poante: rub iz glasnoće (`kraj_zvuka`, M16.3d)
    ako ga analiza zna, inače kraj nađenog − REP_ODMAK (stari projekti, analiza prije 0.99.27)."""
    do = float(z["do"])
    k = z.get("kraj_zvuka")
    return do - REP_ODMAK if k is None else min(float(k), do)


def iz_edita(edit):
    """edit.json "smijeh" → [(od, kraj)] (kraj_repa; stavka s "zadrzi": false se preskače)."""
    out = []
    for z in (edit or {}).get("smijeh") or []:
        try:
            if z.get("zadrzi", True):
                out.append((float(z["od"]), kraj_repa(z)))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(out)


def rep_iza(kraj, smijesi, sljedeca=None):
    """Do kad ostaje zvuk iza riječi koja završava u `kraj` zbog smijeha koji tu počinje (kraj ako nema smijeha);
    nikad preko početka sljedeće riječi `sljedeca`. `smijesi` = [(od, kraj_repa)] iz iz_edita."""
    hi = kraj
    for od, k in smijesi:
        if od > kraj + REP_POCETAK:
            break
        if sljedeca is not None and sljedeca < od + REP_GOVOR:
            continue   # pauza prije poante, ne iza nje: smijeh je počeo tek nakon sljedeće rečenice
        if k > hi:
            hi = max(hi, min(k, kraj + REP_MAX))
    if sljedeca is not None:
        hi = min(hi, max(sljedeca, kraj))
    return hi


def za_edit(zvukovi):
    """analiza.json "zvukovi" → edit.json "smijeh" (samo smijeh; pljesak je kraj nastupa / zdravica)."""
    return [{"od": z["od"], "do": z["do"], **({"kraj_zvuka": z["kraj_zvuka"]} if z.get("kraj_zvuka") is not None else {})}
            for z in zvukovi or [] if z.get("vrsta") == "smijeh"]


# ---------------------------------------------------------------- rub smijeha iz glasnoće (M16.3d)
# Nađeni smijeh je iz prozora od 4 s, pa završi ~1,6 s (medijan) iza pravog. Iza smijeha je ili govor (sljedeća
# riječ ga ionako zaustavi u rep_iza) ili tišina, koju je montaža zadržavala. Glasnoća u prozorima od 50 ms
# (analyze.window_db) pokaže gdje je zvuk stao: kraj = kraj zadnjeg niza od barem RUB_TRAJE s glasnijeg od praga
# tišine analize + RUB_PRAG dB unutar nađenog smijeha (rupe ≤ RUB_MOST između „ha" i „ha" premoštene), + RUB_REP s
# (rep smijeha je tih). Jedan glasni prozor (šušanj, udah, klik mikrofona) nije dovoljan. Na 8 AMI sastanaka s pravim riječima iza smijeha
# (mjerenje_smijeha.py rub): tišine viška 0,26 → 0,22 s po smijehu, iza 20 → 17 % smijeha ostane > 0,5 s tišine,
# zadržano smijeha 58 → 59 %, isto na obje polovice skupa (ODLUKE.md 2026-12-11).
RUB_PRAG = 0.0       # dB iznad praga tišine (analyze.silence_threshold)
RUB_TRAJE = 0.4      # s: najkraći glasni niz koji se računa kao smijeh
RUB_REP = 0.3        # s iza zadnjeg glasnog niza
RUB_MOST = 0.1       # s: kraće rupe unutar niza (između „ha" i „ha") se premoste


def kraj_iz_glasnoce(od, do, db, win, prag, rep=RUB_REP, traje=RUB_TRAJE, most=None):
    """Kraj zadnjeg niza od ≥ `traje` s prozora razine `db` (dBFS po `win` s) unutar [od, do] glasnijih od `prag`,
    + rep (najviše do); rupe ≤ `most` s unutar niza se premoste. None ako takvog niza nema (onda vrijedi kraj
    nađenog − REP_ODMAK)."""
    most = RUB_MOST if most is None else most
    a, b = max(0, int(od / win)), min(len(db), int(np.ceil(do / win)))
    if b <= a:
        return None
    m = np.concatenate([[False], np.asarray(db[a:b]) >= prag, [False]]).astype(np.int8)
    d = np.diff(m)
    pocetci, krajevi = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    if most > 0 and len(pocetci) > 1:   # „ha-ha-ha": kratke rupe između naleta smijeha su dio istog niza
        spoj = (pocetci[1:] - krajevi[:-1]) <= int(round(most / win))
        pocetci = np.concatenate([pocetci[:1], pocetci[1:][~spoj]])
        krajevi = np.concatenate([krajevi[:-1][~spoj], krajevi[-1:]])
    dugi = krajevi[(krajevi - pocetci) >= max(1, int(round(traje / win)))]
    if not len(dugi):
        return None
    return round(min(do, (a + int(dugi[-1])) * win + rep), 2)


def granica_govora(z, odsjecci, rijeci):
    """Početak prve riječi sljedeće rečenice iza poante (odsječak `iza`) ako je unutar nađenog smijeha, inače None.
    Smijeh ne traje preko nje: glasni niz iza toga je govor, ne smijeh (M17.1 — demo M16: smijeh stvarno završi
    14,7 s, nađen do 16 s, a rečenica iza 0,9 s tišine dala je „utihne 00:16.00"). Bez `iza` granice nema: nađeni
    smijeh počinje ~2 s rano, pa riječi iza `od` mogu biti sama poanta."""
    if z.get("iza") is None or not rijeci:
        return None
    s = next((s for s in odsjecci or [] if s.get("id") == z["iza"]), None)
    if s is None:
        return None
    kraj_poante = float(s["do"])
    for w in rijeci:
        ws = float(w["s"])
        if ws >= kraj_poante - 1e-3 and float(w.get("e", ws)) > ws:   # prva prava riječ iza poante
            return round(ws, 2) if float(z["od"]) < ws < float(z["do"]) else None
    return None


def rub_iz_glasnoce(zvukovi, db, win, prag_tisine, odsjecci=None, rijeci=None):
    """analyze.py: svakom smijehu `kraj_zvuka` (vidi gore), najviše do prve riječi rečenice iza poante
    (granica_govora; `odsjecci` s id-jevima, `rijeci` s "s"/"e"). Pljesak ostaje kakav jest."""
    for z in zvukovi or []:
        if z.get("vrsta") != "smijeh":
            continue
        g = granica_govora(z, odsjecci, rijeci)
        do = z["do"] if g is None else g
        k = kraj_iz_glasnoce(z["od"], do, db, win, prag_tisine + RUB_PRAG)
        if k is None and g is not None:
            k = g   # nema glasnog niza prije sljedeće rečenice: smijeh (tih) je najkasnije tu stao
        if k is not None:
            z["kraj_zvuka"] = k
    return zvukovi


def dopuni_edit(proj, edit):
    """Ako edit nema "smijeh", upiše ga iz analiza.json (stari projekti, plan.py). → True ako je upisano."""
    if not isinstance(edit, dict) or "smijeh" in edit:
        return False
    p = Path(proj) / "analiza.json"
    if not p.exists():
        return False
    try:
        import json
        zv = json.loads(p.read_text(encoding="utf-8")).get("zvukovi")
    except (OSError, ValueError, AttributeError):
        return False
    if zv is None:   # nije mjereno — možda kasnije
        return False
    edit["smijeh"] = za_edit(zv)
    return True


# ---------------------------------------------------------------- iz analyze.py

def nacin():
    v = (os.environ.get("SHOFE_ZVUKOVI") or "").strip().lower()
    if v in ("0", "ne", "false", "off"):
        return "ne"
    if v == "ako_postoji":
        return "ako_postoji"
    return "da"


def ensure_model(d=None):
    """CED-small int8 iz arhive izdanja sherpa-onnx (jednom, ~100 MB; ostaje 23 MB)."""
    import shutil
    import tarfile
    import govornici as G
    from common import die
    d = Path(d or G.models_dir())
    d.mkdir(parents=True, exist_ok=True)
    dest = d / MODEL
    if dest.exists():
        return dest
    print(f"Prvo pokretanje: skidam model za prepoznavanje smijeha u {d} (~100 MB, samo jednom)")
    raw = d / MODEL_URL.rsplit("/", 1)[-1]
    try:
        G._download(MODEL_URL, raw)
    except Exception as e:  # noqa: BLE001
        die(f"ne mogu skinuti {MODEL_URL}: {e}\nProvjeri internet (treba samo prvi put).")
    if G.sha256(raw) != MODEL_SHA:
        print(f"  Upozorenje: {raw.name} ima drugu kontrolnu sumu nego što je Shofe provjerio. Nastavljam.")
    tmp = dest.with_name(dest.name + ".dio")
    with tarfile.open(raw, "r:bz2") as t:
        with t.extractfile(t.getmember(f"{TAR}/model.int8.onnx")) as src, open(tmp, "wb") as f:
            shutil.copyfileobj(src, f)
    tmp.replace(dest)
    (d / "smijeh-LICENSE.txt").write_text(f"{MODEL}: CED-{CED} audio tagging, {MODEL_LIC}\nIzvor: {MODEL_URL}\n",
                                         encoding="utf-8")
    raw.unlink()
    return dest


def model_put(skini=True):
    import govornici as G
    p = Path(G.models_dir()) / MODEL
    if p.exists():
        return p
    return ensure_model() if skini else None


def analiziraj(samples, trajanje, threads=2):
    """→ (zvukovi ili None, napomena, sekunde). None = nije mjereno (isključeno / nema modela)."""
    t = time.perf_counter()
    nc = nacin()
    if nc == "ne":
        return None, "isključeno (SHOFE_ZVUKOVI=0)", 0.0
    try:
        model = model_put(skini=nc == "da")
        if model is None:
            return None, "model nije skinut", 0.0
        import nastupi
        at = nastupi.tagger(model, threads=threads)
        P = vjerojatnosti(samples, at)
        z = nadji(P, trajanje)
    except SystemExit:  # die() iz ensure_model (nema interneta): karta vrijedi i bez smijeha
        return None, "model nije skinut (nema interneta?); karta vrijedi i bez toga, poslije ponovi analyze.py", time.perf_counter() - t
    except Exception as e:  # noqa: BLE001
        return None, f"greška ({type(e).__name__}: {e})", time.perf_counter() - t
    return z, "", time.perf_counter() - t


def main():
    import argparse
    from analyze import audio_pass, decode_audio
    from common import die, fmt_time
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt", help="mapa projekta, ili `preuzmi` = samo skini model")
    a = ap.parse_args()
    if a.projekt == "preuzmi":
        print(f"Model smijeha: {ensure_model()}")
        return 0
    src = Path(a.projekt) / "source.mp4"
    if not src.exists():
        die(f"nema {src}. Prvo pokreni prepare.py")
    samples, _ = audio_pass(src)
    if samples is None:
        samples = decode_audio(src)
    if samples is None:
        die("ne mogu pročitati zvuk")
    os.environ.setdefault("SHOFE_ZVUKOVI", "da")
    z, nap, s = analiziraj(samples, len(samples) / SR)
    if z is None:
        die(nap)
    for x in z:
        print(f"{x['vrsta']:8} {fmt_time(x['od'])}-{fmt_time(x['do'])}  {x['sigurnost']:.2f}")
    print(f"{len(z)} ({s:.0f} s)")


if __name__ == "__main__":
    sys.exit(main())
