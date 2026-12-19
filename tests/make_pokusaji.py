"""M10.1a: reelovi s PONOVLJENIM POKUŠAJIMA od pravog hrvatskog govora (FLEURS hr test, CC BY 4.0).

SPEC modul 3: Shofe „automatski makne pauze, poluglasove i ponovljene pokušaje". `plan.py` to radi po tekstu
transkripta (`is_retake`), a dosad je provjeren samo na izmišljenom transkriptu i espeak glasu. Ovdje se od
pravih snimki složi reel kakav Marko snima: misao po misao, a ponekad krene, zapne i počne ispočetka.

Vrste misli (udjeli zadani u VRSTE):
  * cisto        — rečenica jednom (ništa se ne smije izbaciti)
  * pocetak      — lažni početak: prvih 30–70 % rečenice, odrezano naglo na najtišem mjestu (kao kad zapne),
                   stanka 0,15–1,5 s, pa cijela rečenica
  * dva_pocetka  — dva lažna početka, pa cijela rečenica
  * dvaput       — cijela rečenica, stanka, pa opet cijela (prvi pokušaj mu se nije svidio)
Pokušaji se, kad FLEURS ima više čitanja iste rečenice, uzmu iz DRUGOG čitanja (isti spol ako postoji): whisper
tada svaki pokušaj čuje zasebno, kao kad Marko istu rečenicu kaže dvaput malo drukčije. Inače (ili uz
`--isto-citanje`) pokušaj je odrezani dio iste snimke.

Svako uzimanje se obreže na govor ±0,1 s i izjednači na −26 dBFS (kao make_fleurs_govor.py), između misli stanka
0,4–1,2 s, vrlo tihi šum ispod svega. Izlaz po reelu: IZLAZ/reelN/govor.wav (16 kHz mono) + referenca.json:
  uzimanja: [{s, e, misao, vrsta, uloga: "zadrzi" | "pokusaj", oblik: "cijelo" | "pocetak", stanka_prije,
              isto_citanje, id, datoteka, t (što treba ostati), recenica, udio (dokle je pokušaj stigao)}]
  recenice: [{t, s, e}] — samo zadržana uzimanja (scenarij koji Marko želi na kraju)
Mjerenje: tests/mjerenje_pokusaja.py. Ništa od FLEURS-a se ne sprema u repozitorij.

M22.3a: `--duge-stanke UDIO` — između misli (ne između pokušaja) s vjerojatnošću UDIO stanka od 3–15 s, kao u
Renaultu 4 kad Marko razmišlja, vozi ili čeka (FLEURS reelovi imaju stanke < 1,5 s). Stanka je tišina; buku auta
kroz nju (motor, cesta) doda `make_buka_auta.py napravi`, koji SNR mjeri samo na govoru — stanke ga ne mijenjaju.
Referenca: duge_stanke: [{s, e, misao}] (samo zvuk bez govora). Za odluku o stanci vlastiti generator slučajnih
brojeva → s UDIO 0 (zadano) reelovi su bit po bit isti kao prije, a s UDIO > 0 iste misli i isti pokušaji.

  python tests/make_pokusaji.py IZLAZ --reelova 4 --minuta 3 [--izvor fleurs_izvor] [--sjeme 11] [--isto-citanje]
                                       [--duge-stanke 0.4]
"""
import argparse
import json
import random
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_fleurs_govor as fg  # noqa: E402

SR = fg.SR
VRSTE = {"cisto": 0.45, "pocetak": 0.30, "dva_pocetka": 0.10, "dvaput": 0.15}
STANKA_MISLI = (0.4, 1.2)        # između dviju misli
STANKA_POKUSAJA = (0.15, 1.5)    # između pokušaja i ponovnog početka (log-jednoliko: kratke su česte)
UDIO_POCETKA = (0.3, 0.7)        # dokle u govor ide lažni početak
RUB = 0.1                        # govor ±0,1 s
DUGA_STANKA = (3.0, 15.0)        # M22.3a: duga stanka između misli (s), jednoliko
OKVIR = int(0.02 * SR)


def okviri_db(x):
    """RMS po okviru od 20 ms u dB (prema vrhu snimke)."""
    n = len(x) // OKVIR
    if n == 0:
        return np.zeros(0)
    f = x[:n * OKVIR].reshape(n, OKVIR).astype(np.float64)
    rms = np.sqrt(np.mean(f ** 2, axis=1)) + 1e-9
    return 20 * np.log10(rms / rms.max())


def govorni_raspon(x, prag_db=-35.0):
    """(početak, kraj) govora u uzorcima: prvi i zadnji okvir glasniji od vrha − 35 dB."""
    d = okviri_db(x)
    idx = np.nonzero(d > prag_db)[0]
    if not len(idx):
        return 0, len(x)
    return int(idx[0] * OKVIR), int(min(len(x), (idx[-1] + 1) * OKVIR))


def obrezi(x, rub=RUB):
    a, b = govorni_raspon(x)
    r = int(rub * SR)
    return x[max(0, a - r):min(len(x), b + r)]


def rez_pocetka(x, rnd, udio=UDIO_POCETKA):
    """Lažni početak: govor do najtišeg mjesta (okvir od 60 ms) između 30 i 70 % govora, s kratkim
    utišavanjem (10 ms) — kao kad čovjek naglo stane. x je već obrezan na govor. → (komad, rez u s)."""
    a, b = govorni_raspon(x)
    lo = a + int((b - a) * udio[0])
    hi = a + int((b - a) * udio[1])
    d = okviri_db(x)
    if len(d) < 3 or hi <= lo:
        rez = (lo + hi) // 2
    else:
        glatko = np.convolve(d, np.ones(3) / 3, mode="same")
        i0, i1 = max(1, lo // OKVIR), max(lo // OKVIR + 1, min(len(d) - 1, hi // OKVIR))
        # malo slučajnosti: od tri najtiša okvira u prozoru uzmi jedan (rez nije uvijek na istom mjestu)
        kand = np.argsort(glatko[i0:i1])[:3] + i0
        rez = int(rnd.choice(list(kand)) * OKVIR + OKVIR // 2)
    y = x[:max(rez, OKVIR)].copy()
    n = min(len(y), int(0.01 * SR))
    y[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
    return y, rez / SR


def citanja(redci, najkrace=1.5, najdulje=30.0):
    """{id: [redak, ...]} — sva čitanja iste rečenice (po imenu datoteke), samo razumne duljine."""
    po_id = {}
    for r in sorted(redci, key=lambda r: (r["id"], r["datoteka"])):
        if r["tekst"] and najkrace * SR <= r["uzoraka"] <= najdulje * SR:
            po_id.setdefault(r["id"], []).append(r)
    return po_id


def _vrsta(rnd, vrste=VRSTE):
    x, z = rnd.random(), 0.0
    for v, p in vrste.items():
        z += p
        if x < z:
            return v
    return "cisto"


def _drugo(cit, glavna, rnd, isto=False):
    """Čitanje za pokušaj: drugo čitanje iste rečenice (isti spol ako postoji), inače ista snimka."""
    if isto:
        return glavna
    ostala = [r for r in cit if r["datoteka"] != glavna["datoteka"]]
    isti_spol = [r for r in ostala if r["govornik"] == glavna["govornik"]]
    izbor = isti_spol or ostala
    return rnd.choice(izbor) if izbor else glavna


def scenarij(redci, reelova=4, minuta=3.0, sjeme=11, isto=False, vrste=VRSTE):
    """→ [[misao, ...] po reelu]; misao = {id, vrsta, glavna, pokusaji: [redak, ...]}. Svaka rečenica najviše
    jednom u svim reelovima; za misli s pokušajem prednost imaju rečenice s više čitanja."""
    rnd = random.Random(sjeme)
    po_id = citanja(redci)
    ids = sorted(po_id)
    rnd.shuffle(ids)
    vise = [i for i in ids if len(po_id[i]) > 1]
    jedno = [i for i in ids if len(po_id[i]) == 1]
    uzeto = set()

    def uzmi(pref):
        for skup in (pref, vise + jedno):
            for i in skup:
                if i not in uzeto:
                    uzeto.add(i)
                    return i
        return None

    reelovi = []
    for _ in range(reelova):
        misli, t = [], 0.0
        while t < minuta * 60:
            v = _vrsta(rnd, vrste)
            i = uzmi(jedno if v == "cisto" else vise)
            if i is None:
                break
            glavna = po_id[i][0]
            n = {"cisto": 0, "pocetak": 1, "dva_pocetka": 2, "dvaput": 1}[v]
            pok = [_drugo(po_id[i], glavna, rnd, isto) for _ in range(n)]
            misli.append({"id": i, "vrsta": v, "glavna": glavna, "pokusaji": pok})
            t += glavna["uzoraka"] / SR * (1 + 0.5 * n) + 0.8
        if misli:
            reelovi.append(misli)
    return reelovi


def slozi(misli, snimke, sjeme=11, cilj_db=fg.CILJ_DB, duge=0.0, stanke_out=None):
    """Misli → (zvuk, uzimanja, recenice). snimke: {ime datoteke: float32}. M22.3a: `duge` = vjerojatnost duge
    stanke (DUGA_STANKA) prije misli k > 1; svaka se doda u `stanke_out` kao {s, e, misao}."""
    rnd = random.Random(sjeme + 1)
    rnd_duge = random.Random(sjeme + 7919)     # zaseban: duge = 0 ne mijenja ništa od dosadašnjeg
    dijelovi, uzimanja, recenice, t = [], [], [], 0.0

    def dodaj(x, stanka_prije, **info):
        nonlocal t
        if stanka_prije > 0:
            dijelovi.append(np.zeros(int(stanka_prije * SR), np.float32))
            t += int(stanka_prije * SR) / SR
        x = fg.izjednaci(x, cilj_db)
        dijelovi.append(x)
        u = {"s": round(t, 3), "e": round(t + len(x) / SR, 3), "stanka_prije": round(stanka_prije, 3), **info}
        uzimanja.append(u)
        t += len(x) / SR
        return u

    for k, m in enumerate(misli, 1):
        g = snimke.get(Path(m["glavna"]["datoteka"]).name)
        if g is None:
            continue
        g = obrezi(g)
        stanka = rnd.uniform(*STANKA_MISLI) if k > 1 else 0.3
        duga = k > 1 and duge > 0 and rnd_duge.random() < duge
        if duga:
            stanka = round(rnd_duge.uniform(*DUGA_STANKA), 3)
            if stanke_out is not None:
                stanke_out.append({"s": round(t, 3), "e": round(t + int(stanka * SR) / SR, 3), "misao": k})
        for p in m["pokusaji"]:
            x = snimke.get(Path(p["datoteka"]).name)
            x = g if x is None else obrezi(x)
            isto = p["datoteka"] == m["glavna"]["datoteka"]
            udio = 1.0
            if m["vrsta"] in ("pocetak", "dva_pocetka"):
                ga, gb = govorni_raspon(x)
                x, rez = rez_pocetka(x, rnd)
                udio = (rez * SR - ga) / max(1, gb - ga)
                oblik = "pocetak"
            else:
                oblik = "cijelo"
            # t = tekst koji bi trebao ostati (pokušaj: ništa); recenica = cijela rečenica, udio = dokle je stigao
            dodaj(x, stanka, misao=k, vrsta=m["vrsta"], uloga="pokusaj", oblik=oblik, isto_citanje=isto,
                  id=m["id"], datoteka=Path(p["datoteka"]).name, t="", recenica=m["glavna"]["tekst"],
                  udio=round(float(udio), 3))
            stanka = float(np.exp(rnd.uniform(np.log(STANKA_POKUSAJA[0]), np.log(STANKA_POKUSAJA[1]))))
        u = dodaj(g, stanka, misao=k, vrsta=m["vrsta"], uloga="zadrzi", oblik="cijelo", isto_citanje=True,
                  id=m["id"], datoteka=Path(m["glavna"]["datoteka"]).name, t=m["glavna"]["tekst"],
                  recenica=m["glavna"]["tekst"], udio=1.0)
        recenice.append({"t": u["t"], "s": u["s"], "e": u["e"], "misao": k})
    dijelovi.append(np.zeros(int(0.5 * SR), np.float32))
    zvuk = np.concatenate(dijelovi)
    zvuk = zvuk + np.random.default_rng(sjeme).normal(0, fg.SUM, len(zvuk)).astype(np.float32)
    return zvuk, uzimanja, recenice


def spremi_wav(put, zvuk):
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(zvuk, -1, 1) * 32767).astype(np.int16).tobytes())


def napravi(izlaz, reelova=4, minuta=3.0, izvor=None, sjeme=11, isto=False, duge=0.0):
    izlaz = Path(izlaz)
    izvor = fg.preuzmi(Path(izvor) if izvor else izlaz.parent / "fleurs_izvor")
    redci = fg.citaj_tsv((izvor / "test.tsv").read_text(encoding="utf-8"))
    reelovi = scenarij(redci, reelova, minuta, sjeme, isto)
    imena = {Path(r["datoteka"]).name for ms in reelovi for m in ms for r in [m["glavna"], *m["pokusaji"]]}
    snimke = fg.ucitaj_snimke(izvor, imena)
    out = []
    for n, misli in enumerate(reelovi, 1):
        stanke = []
        zvuk, uzimanja, recenice = slozi(misli, snimke, sjeme + n, duge=duge, stanke_out=stanke)
        d = izlaz / f"reel{n}"
        d.mkdir(parents=True, exist_ok=True)
        spremi_wav(d / "govor.wav", zvuk)
        ref = {"trajanje": round(len(zvuk) / SR, 3), "sjeme": sjeme + n, "izvor": f"FLEURS {fg.JEZIK} test (CC BY 4.0)",
               "isto_citanje": isto, "razina_db": fg.CILJ_DB, "uzimanja": uzimanja, "recenice": recenice}
        if duge > 0:
            ref.update({"duge_udio": duge, "duge_stanke": stanke})
        (d / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
        pok = [u for u in uzimanja if u["uloga"] == "pokusaj"]
        print(f"reel{n}: {ref['trajanje'] / 60:.1f} min, {len(recenice)} misli, {len(pok)} pokušaja "
              f"({sum(not u['isto_citanje'] for u in pok)} iz drugog čitanja)"
              + (f", {len(stanke)} dugih stanki ({sum(x['e'] - x['s'] for x in stanke):.0f} s)" if duge > 0 else "")
              + f" → {d}", flush=True)
        out.append(ref)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--reelova", type=int, default=4)
    ap.add_argument("--minuta", type=float, default=3.0, help="otprilike minuta po reelu")
    ap.add_argument("--izvor", help="mapa s FLEURS test.tsv i test.tar.gz (što nedostaje, skine se u nju)")
    ap.add_argument("--sjeme", type=int, default=11)
    ap.add_argument("--isto-citanje", action="store_true", help="pokušaj je uvijek dio iste snimke")
    ap.add_argument("--duge-stanke", type=float, default=0.0,
                    help="M22.3a: vjerojatnost stanke od 3–15 s između misli (0 = kao dosad)")
    a = ap.parse_args(argv)
    napravi(a.izlaz, a.reelova, a.minuta, a.izvor, a.sjeme, a.isto_citanje, a.duge_stanke)
    return 0


if __name__ == "__main__":
    sys.exit(main())
