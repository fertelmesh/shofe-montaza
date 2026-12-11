"""M17.2b: učenje klasifikatora poluglasa (shofe-montaza/models/poluglas.npz) iz paketa mjerenja poluglasova.

Paket (tests/mjerenje_poluglasova.py `uvoz`) ima po okviru od 20 ms razinu, 32 mel pojasa i vjerojatnost
referentnog modela `classla/wav2vecbert2-filledPause`, uz transkripte i edit svakog projekta. Ovdje se iz toga
složi isti ulaz kao u proizvodu (`poluglas.matrica`, po projektu — normiranje na snimku projekta, riječi projekta)
i nauči mali MLP (sklearn samo ovdje, ne u proizvodu: težine se spreme u npz i proizvod računa numpyjem).

  python tests/uci_poluglas.py uci RAD [RAD ...] --model models/poluglas.npz
  python tests/uci_poluglas.py provjeri --uci RAD ... --test RAD ...      okviri: preciznost / odziv na drugoj datoteci
  python tests/uci_poluglas.py primijeni RAD [--model M]                  edit["poluglasovi"] iz paketa → ocjena
  python tests/uci_poluglas.py unakrsno 160=RAD 160=RAD 250=RAD ...       M17.2c: svaka skupina (datoteka Sabora,
        čista i s bukom zajedno) mjeri se modelom učenim na SVIM OSTALIMA → poštena brojka za svaki RAD i ukupno

  python tests/uci_poluglas.py uci 160=RAD 250=RAD ... --drugi    M17.2d: + drugi stupanj (uči se na vjerojatnostima
        prvog stupnja izvan skupine — svaka skupina modelom učenim na ostalima — pa ih vidi kakve će biti na novoj snimci)
  python tests/uci_poluglas.py unakrsno ... --drugi

  python tests/uci_poluglas.py unakrsno ... --drugi --konv ['{"kanali": 64, "razmaci": [1, 2, 4, 8, 16]}']
        M17.2d2: prvi stupanj je 1-D konvolucija (torch samo za učenje — `pip install torch` s PyPI-ja; proizvod je
        računa numpyjem, poluglas.konv_logiti); postavke u KONV_ZADANO

M17.2c: lake negativne okvire (referenca < 0,02 i ≥ 0,3 s od svakog mogućeg poluglasa) uzima se svaki ~treći, s
težinom 1 / udio — isti cilj učenja, trećina memorije (8 h paketa stane u ~1 GB).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import poluglas  # noqa: E402

SKRIVENI = (32,)
PRAG_REF = 0.5
LAKI_UDIO = 0.35             # udio lakih negativnih okvira koji ulaze u učenje (s težinom 1 / LAKI_UDIO)
LAKI_P = 0.02
LAKI_RAZMAK = 15             # okvira (0,3 s) od svakog okvira s referencom ≥ 0,3
CISTI = None                 # M17.2e: faktor oduzimanja buke (poluglas.bez_buke); model nosi `cisti` / `oduzmi`


def projekti(rad):
    """[(ime, db, mel, p, words, edit, pomak)] — okviri izrezani na projekt, riječi u vremenu projekta."""
    rad = Path(rad)
    z = np.load(rad / "znacajke.npz")
    db, mel = z["db"], z["mel"]
    p = np.load(rad / "p.npy").astype(np.float32) / 255 if (rad / "p.npy").exists() else None
    meta = json.loads((rad / "projekti.json").read_text(encoding="utf-8"))
    out = []
    for pr in meta["projekti"]:
        d = rad / pr["ime"] / "projekt"
        words = json.loads((d / "transcript.json").read_text(encoding="utf-8")).get("words") or []
        edit = json.loads((d / "edit.json").read_text(encoding="utf-8"))
        a = int(round(pr["pomak"] / poluglas.OKVIR))
        b = min(len(db), a + int(round(pr["trajanje"] / poluglas.OKVIR)))
        out.append((pr["ime"], db[a:b], mel[a:b], None if p is None else p[a:b], words, edit, pr["pomak"]))
    return out


def laki(p, razmak=LAKI_RAZMAK, prag=LAKI_P):
    """Okviri koji su sigurno daleko od poluglasa (referenca < prag i ≥ razmak okvira od p ≥ 0,3)."""
    p = np.asarray(p)
    blizu = np.convolve((p >= 0.3).astype(np.float32), np.ones(2 * razmak + 1, np.float32), "same") > 0
    return (p < prag) & ~blizu


def skup(radovi, udio=1.0, sjeme=0, tezine=False):
    """X, y (i težine kad `tezine`): okviri svih projekata; lakih negativnih samo `udio` (težina 1 / udio)."""
    rng = np.random.default_rng(sjeme)
    X, Y, T = [], [], []
    for r in radovi:
        for _, db, mel, p, words, _, _ in projekti(r):
            M = poluglas.matrica(db, mel, words, cisti=CISTI)
            uzmi = np.ones(len(p), bool)
            t = np.ones(len(p), np.float32)
            if udio < 1:
                lak = laki(p)
                uzmi = ~lak | (rng.random(len(p)) < udio)
                t[lak] = 1 / udio
            X.append(M[uzmi])
            Y.append((p[uzmi] >= PRAG_REF).astype(np.int8))
            T.append(t[uzmi])
    X, Y, T = np.vstack(X), np.concatenate(Y), np.concatenate(T)
    return (X, Y, T) if tezine else (X, Y)


KONV = None                  # M17.2d2: dict postavki konvolucije (uci --konv) ili None = MLP
KONV_ZADANO = {"kanali": 48, "razmaci": (1, 2, 4, 8), "jezgra": 5, "epohe": 10, "duljina": 1000, "serija": 32,
               "lr": 2e-3, "wd": 1e-4}


def nizovi(radovi):
    """M17.2d2: [(X n × 41, y n)] po projektu — ulaz konvolucije kao u proizvodu (poluglas.kanali)."""
    out = []
    for r in radovi:
        for _, db, mel, p, words, _, _ in projekti(r):
            if len(db) < 2:
                continue
            X = poluglas.kanali(poluglas._osnova(db, mel, words, cisti=CISTI))
            out.append((X, (p >= PRAG_REF).astype(np.float32)))
    return out


def uci_konv(radovi, sjeme=0, ispis=None, prag=None, postavke=None, **_):
    """M17.2d2: konvolucijski prvi stupanj (torch samo ovdje, za učenje; proizvod računa numpyjem
    poluglas.konv_logiti). Uči na komadima od `duljina` okvira nasumično izrezanim iz projekata."""
    import torch
    from torch import nn
    k = dict(KONV_ZADANO, **(postavke or {}))
    torch.manual_seed(sjeme)
    rng = np.random.default_rng(sjeme)
    nz = nizovi(radovi)
    Xs = np.vstack([x for x, _ in nz])
    mu, sd = Xs.mean(0), Xs.std(0) + 1e-6
    del Xs
    nz = [(((x - mu) / sd).astype(np.float32), y) for x, y in nz]
    C, J, raz = k["kanali"], k["jezgra"], tuple(k["razmaci"])
    ulaz = nz[0][0].shape[1]

    class Mreza(nn.Module):
        def __init__(self):
            super().__init__()
            self.sl = nn.ModuleList([nn.Conv1d(ulaz if i == 0 else C, C, J, dilation=d, padding=(J // 2) * d,
                                               padding_mode="replicate") for i, d in enumerate(raz)])
            self.izlaz = nn.Conv1d(C, 1, 1)

        def forward(self, x):
            h = x
            for i, s in enumerate(self.sl):
                y = torch.relu(s(h))
                h = h + y if i > 0 else y
            return self.izlaz(h)[:, 0]

    net = Mreza()
    opt = torch.optim.AdamW(net.parameters(), lr=k["lr"], weight_decay=k["wd"])
    L = k["duljina"]
    ukupno = sum(len(y) for _, y in nz)
    koraka = max(1, ukupno // (L * k["serija"]))
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=k["lr"], total_steps=koraka * k["epohe"])
    tez = np.array([len(y) for _, y in nz], np.float64)
    tez /= tez.sum()
    if ispis:
        ispis(f"  konvolucija: {ukupno} okvira ({int(sum(y.sum() for _, y in nz))} poluglas), {len(radovi)} paketa, "
              f"{k['epohe']} epoha × {koraka} koraka")
    net.train()
    for ep in range(k["epohe"]):
        zbroj = 0.0
        for _ in range(koraka):
            xb, yb = [], []
            for i in rng.choice(len(nz), k["serija"], p=tez):
                x, y = nz[i]
                if len(y) <= L:
                    a = 0
                    x = np.pad(x, ((0, L - len(y)), (0, 0)), mode="edge")
                    y = np.pad(y, (0, L - len(y)))
                else:
                    a = int(rng.integers(0, len(y) - L + 1))
                xb.append(x[a:a + L])
                yb.append(y[a:a + L])
            xb = torch.from_numpy(np.stack(xb)).transpose(1, 2)
            yb = torch.from_numpy(np.stack(yb))
            loss = nn.functional.binary_cross_entropy_with_logits(net(xb), yb)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            zbroj += loss.item()
        if ispis:
            ispis(f"    epoha {ep + 1}: gubitak {zbroj / koraka:.4f}")
    net.eval()
    m = {"C_mu": mu.astype(np.float32), "C_sd": sd.astype(np.float32), "C_d": np.array(raz, np.int32)}
    for i, s in enumerate(net.sl):
        m[f"C_W{i}"] = s.weight.detach().numpy().transpose(2, 1, 0).astype(np.float32).copy()   # k × Cin × Cout
        m[f"C_b{i}"] = s.bias.detach().numpy().astype(np.float32).copy()
    m["C_Wo"] = net.izlaz.weight.detach().numpy()[:, :, 0].T.astype(np.float32).copy()
    m["C_bo"] = net.izlaz.bias.detach().numpy().astype(np.float32).copy()
    if prag:
        m["prag"], m["nastavak"] = np.float32(prag[0]), np.float32(prag[1])
    if CISTI is not None:
        m["cisti"], m["oduzmi"] = np.float32(1), np.float32(CISTI)
    return m


def uci(radovi, skriveni=SKRIVENI, sjeme=0, udio=LAKI_UDIO, alpha=1e-2, ispis=None, prag=None):
    if KONV is not None:
        return uci_konv(radovi, sjeme=sjeme, ispis=ispis, prag=prag, postavke=KONV)
    from sklearn.neural_network import MLPClassifier
    X, y, t = skup(radovi, udio=udio, sjeme=sjeme, tezine=True)
    mu = np.average(X, axis=0, weights=t)
    sd = np.sqrt(np.average((X - mu) ** 2, axis=0, weights=t)) + 1e-6
    X -= mu
    X /= sd
    if ispis:
        ispis(f"  učenje: {len(y)} okvira ({int(y.sum())} poluglas), {len(radovi)} paketa")
    clf = MLPClassifier(hidden_layer_sizes=tuple(skriveni), alpha=alpha, max_iter=300, random_state=sjeme,
                        early_stopping=True)
    clf.fit(X, y, sample_weight=t)
    m = {"mu": mu.astype(np.float32), "sd": sd.astype(np.float32)}
    for k, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
        m[f"W{k}"], m[f"b{k}"] = W.astype(np.float32), b.astype(np.float32)
    if prag:
        m["prag"], m["nastavak"] = np.float32(prag[0]), np.float32(prag[1])
    if CISTI is not None:
        m["cisti"], m["oduzmi"] = np.float32(1), np.float32(CISTI)
    return m


def oof(sk, ispis=None, **kw):
    """M17.2d: vjerojatnosti prvog stupnja „izvan skupine” — {rad: {ime: p}} (svaka skupina modelom učenim na
    ostalima) + {skupina: model}."""
    out, modeli = {}, {}
    for g, test in sk.items():
        modeli[g] = uci([r for h, rr in sk.items() if h != g for r in rr], ispis=ispis, **kw)
        for r in test:
            out[r] = {ime: poluglas.vjerojatnosti_okvira(db, mel, words, model=modeli[g], prvi=True)
                      for ime, db, mel, _, words, _, _ in projekti(r)}
    return out, modeli


def uci_drugi(radovi, p1, skriveni=(16,), sjeme=0, udio=LAKI_UDIO, alpha=1e-2, ispis=None):
    """Drugi stupanj na `p1` = {rad: {ime: p}} (vjerojatnosti prvog stupnja izvan skupine) → ključevi D_…"""
    from sklearn.neural_network import MLPClassifier
    rng = np.random.default_rng(sjeme)
    X, Y, T = [], [], []
    for r in radovi:
        for ime, db, mel, p, words, _, _ in projekti(r):
            F = poluglas.matrica_drugog(p1[r][ime], poluglas._osnova(db, mel, words, cisti=CISTI), words)
            lak = laki(p)
            uzmi = ~lak | (rng.random(len(p)) < udio)
            t = np.ones(len(p), np.float32)
            t[lak] = 1 / udio
            X.append(F[uzmi])
            Y.append((p[uzmi] >= PRAG_REF).astype(np.int8))
            T.append(t[uzmi])
    X, y, t = np.vstack(X), np.concatenate(Y), np.concatenate(T)
    mu = np.average(X, axis=0, weights=t)
    sd = np.sqrt(np.average((X - mu) ** 2, axis=0, weights=t)) + 1e-6
    if ispis:
        ispis(f"  drugi stupanj: {len(y)} okvira ({int(y.sum())} poluglas), {X.shape[1]} značajki")
    clf = MLPClassifier(hidden_layer_sizes=tuple(skriveni), alpha=alpha, max_iter=300, random_state=sjeme,
                        early_stopping=True)
    clf.fit((X - mu) / sd, y, sample_weight=t)
    m = {"D_mu": mu.astype(np.float32), "D_sd": sd.astype(np.float32)}
    for k, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
        m[f"D_W{k}"], m[f"D_b{k}"] = W.astype(np.float32), b.astype(np.float32)
    return m


def uci_oba(parovi, ispis=None, prag=None, drugi_skriveni=(16,), **kw):
    """Model za proizvod s drugim stupnjem: prvi stupanj na svim paketima, drugi na vjerojatnostima izvan skupine."""
    sk = skupine(parovi)
    radovi = [r for rr in sk.values() for r in rr]
    p1, _ = oof(sk, ispis=ispis, **kw)
    m = uci(radovi, ispis=ispis, prag=prag, **kw)
    m.update(uci_drugi(radovi, p1, skriveni=drugi_skriveni, ispis=ispis))
    return m


def spremi(m, put):
    Path(put).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(put, **{k: v for k, v in m.items() if not k.startswith("_")})


def provjeri(model, radovi, ispis=print):
    X, y = skup(radovi)
    p = poluglas.vjerojatnosti(X, model)
    out = {}
    for prag in (0.3, 0.5, 0.7):
        d = p >= prag
        tp = int((d & (y == 1)).sum())
        out[prag] = (tp / max(1, d.sum()), tp / max(1, y.sum()))
        ispis(f"prag {prag}: preciznost {out[prag][0]:.2f}, odziv {out[prag][1]:.2f} (okviri)")
    return out


def primijeni(rad, model=None, ispis=print, pragovi=None):
    """Kao plan.py u proizvodu: edit["poluglasovi"] iz zvuka (paket) u svakom projektu, pa ocjena mjerenja.
    `pragovi` = [(prag, nastavak), ...] → {par: ocjena} (vjerojatnosti se računaju jednom)."""
    import mjerenje_poluglasova as mpg
    rad = Path(rad)
    pr = [(ime, words, edit, poluglas.vjerojatnosti_okvira(db, mel, words, model=model))
          for ime, db, mel, _, words, edit, _ in projekti(rad)]
    out = {}
    for par in pragovi or [poluglas.pragovi(model)]:
        n = 0
        for ime, words, edit, p in pr:
            edit["poluglasovi"] = poluglas.za_edit(poluglas.iz_vjerojatnosti(p, words, 0.0, *par))
            n += len(edit["poluglasovi"])
            (rad / ime / "projekt" / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
        ispis(f"{rad.name} (prag {par[0]:g} / {par[1]:g}): {n} poluglasova iz zvuka")
        out[tuple(par)] = mpg.ocijeni_rad(rad, ispis=ispis)
    return out if pragovi else out[next(iter(out))]


def skupine(parovi):
    """["160=put", ...] → {skupina: [put, ...]} (bez „=” skupina je ime mape)."""
    out = {}
    for a in parovi:
        g, _, r = a.partition("=") if "=" in a else (Path(a).name, "", a)
        out.setdefault(g, []).append(r)
    return out


def zbroj(rez):
    """{rad: ocjena} → {nacin: zbroj} (reel / dugo)."""
    ukupno = {}
    for r, o in rez.items():
        nacin = o.get("nacin") or ("dugo" if "dugo" in Path(r).name else "reel")
        u = ukupno.setdefault(nacin, {"poluglasova": 0, "cuje_se": 0, "minuta": 0.0, "lazni": 0, "pokvarene": 0})
        u["poluglasova"] += o["poluglasova"]
        u["cuje_se"] += o["cuje_se"]
        u["minuta"] += o["minuta"]
        u["lazni"] += o["iz_zvuka_lazno"]
        u["pokvarene"] += len(o["pokvarene_rijeci"])
    for u in ukupno.values():
        u["udio_cuje"] = round(u["cuje_se"] / max(1, u["poluglasova"]), 3)
        u["lazni_min"] = round(u["lazni"] / max(u["minuta"], 1e-6), 2)
    return ukupno


def unakrsno(parovi, ispis=print, pragovi=((poluglas.PRAG, poluglas.NASTAVAK),), drugi=False,
             drugi_skriveni=(16,), **kw):
    """Svaka skupina modelom učenim na svim ostalima. → ({par: {rad: ocjena}}, {par: {nacin: zbroj}}).
    `drugi` (M17.2d): + drugi stupanj učen na vjerojatnostima prvog izvan skupine OSTALIH skupina (prvi stupanj
    koji ih je dao vidio je i mjerenu skupinu — malo curenje, ali mjerena skupina sama nikad nije u učenju)."""
    sk = skupine(parovi)
    pragovi = [tuple(x) for x in pragovi]
    rez = {par: {} for par in pragovi}
    if drugi:
        p1, modeli = oof(sk, **kw)
    for g, test in sk.items():
        ostali = [r for h, rr in sk.items() if h != g for r in rr]
        ispis(f"skupina {g}: uči na {len(ostali)} paketa, mjeri {len(test)}")
        if drugi:
            m = dict(modeli[g])
            m.update(uci_drugi(ostali, p1, skriveni=drugi_skriveni, ispis=ispis))
        else:
            m = uci(ostali, ispis=ispis, **kw)
        for r in test:
            for par, o in primijeni(r, m, ispis=lambda *a, **k: None, pragovi=pragovi).items():
                rez[par][r] = o
                ispis(f"  {Path(r).name} (prag {par[0]:g} / {par[1]:g}): čuje se {o['cuje_se']} / {o['poluglasova']}, "
                      f"lažnih {o['iz_zvuka_lazno']} ({o['iz_zvuka_lazno'] / max(o['minuta'], 1e-6):.2f} / min), "
                      f"pokvarenih {len(o['pokvarene_rijeci'])}")
    ukupno = {par: zbroj(rr) for par, rr in rez.items()}
    for par, uk in ukupno.items():
        for nacin, u in sorted(uk.items()):
            ispis(f"prag {par[0]:g} / {par[1]:g} · {nacin}: čuje se {u['cuje_se']} / {u['poluglasova']} "
                  f"({100 * u['udio_cuje']:.0f} %), lažnih {u['lazni']} ({u['lazni_min']:.2f} / min), "
                  f"pokvarenih riječi {u['pokvarene']} u {u['minuta']:.0f} min")
    return rez, ukupno


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("uci")
    s.add_argument("rad", nargs="+")
    s.add_argument("--model", default=str(poluglas.MODEL))
    s.add_argument("--skriveni", default="32")
    s.add_argument("--udio", type=float, default=LAKI_UDIO)
    s.add_argument("--alpha", type=float, default=1e-2)
    s.add_argument("--prag", help="prag/nastavak spremljen u model, npr. 0.7/0.4")
    s.add_argument("--drugi", action="store_true", help="M17.2d: + drugi stupanj (RAD kao SKUPINA=RAD)")
    s.add_argument("--cisti", type=float, nargs="?", const=poluglas.BUKA_ODUZMI,
                   help="M17.2e: ulaz bez buke (razina iz govornog pojasa; broj = faktor oduzimanja podloge, 0 = ne)")
    s.add_argument("--konv", nargs="?", const="{}", help='M17.2d2: konvolucijski prvi stupanj (torch), npr. --konv '
                   "'{\"kanali\": 48, \"epohe\": 10}'")
    s = sub.add_parser("provjeri")
    s.add_argument("--uci", nargs="+", required=True)
    s.add_argument("--test", nargs="+", required=True)
    s = sub.add_parser("unakrsno")
    s.add_argument("rad", nargs="+", help="SKUPINA=RAD (skupina = datoteka Sabora; ista skupina nikad u učenju i mjerenju)")
    s.add_argument("--skriveni", default="32", help="npr. 32 ili 64,32")
    s.add_argument("--udio", type=float, default=LAKI_UDIO)
    s.add_argument("--alpha", type=float, default=1e-2)
    s.add_argument("--pragovi", default=f"{poluglas.PRAG}/{poluglas.NASTAVAK}",
                   help="parovi prag/nastavak histereze odvojeni zarezom, npr. 0.5/0.3,0.7/0.4")
    s.add_argument("--drugi", action="store_true", help="M17.2d: + drugi stupanj")
    s.add_argument("--cisti", type=float, nargs="?", const=poluglas.BUKA_ODUZMI, help="M17.2e: kao kod `uci`")
    s.add_argument("--konv", nargs="?", const="{}", help='M17.2d2: konvolucijski prvi stupanj (torch), npr. --konv '
                   "'{\"kanali\": 48, \"epohe\": 10}'")
    s.add_argument("--json")
    s = sub.add_parser("primijeni")
    s.add_argument("rad")
    s.add_argument("--model")
    a = ap.parse_args(argv)
    global CISTI, KONV
    CISTI = getattr(a, "cisti", None)
    KONV = json.loads(a.konv) if getattr(a, "konv", None) else None
    if a.cmd == "uci":
        kw = dict(skriveni=[int(x) for x in a.skriveni.split(",")], udio=a.udio, alpha=a.alpha, ispis=print,
                  prag=tuple(float(v) for v in a.prag.split("/")) if a.prag else None)
        spremi(uci_oba(a.rad, **kw) if a.drugi else uci([x.partition("=")[2] or x for x in a.rad], **kw), a.model)
        print(f"spremljeno: {a.model}")
    elif a.cmd == "provjeri":
        provjeri(uci(a.uci), a.test)
    elif a.cmd == "unakrsno":
        pr = [tuple(float(v) for v in x.split("/")) for x in a.pragovi.split(",")]
        rez, ukupno = unakrsno(a.rad, skriveni=[int(x) for x in a.skriveni.split(",")], udio=a.udio, alpha=a.alpha,
                               pragovi=pr, drugi=a.drugi)
        if a.json:
            Path(a.json).write_text(json.dumps([{"prag": par[0], "nastavak": par[1], "ukupno": ukupno[par], "radovi": {
                r: {k: o[k] for k in ("poluglasova", "cuje_se", "minuta", "iz_zvuka_lazno", "pokvarene_rijeci")}
                for r, o in rez[par].items()}} for par in rez], ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.cmd == "primijeni":
        primijeni(a.rad, poluglas.ucitaj(Path(a.model)) if a.model else None)


if __name__ == "__main__":
    main()
