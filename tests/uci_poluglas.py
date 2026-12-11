"""M17.2b: učenje klasifikatora poluglasa (shofe-montaza/models/poluglas.npz) iz paketa mjerenja poluglasova.

Paket (tests/mjerenje_poluglasova.py `uvoz`) ima po okviru od 20 ms razinu, 32 mel pojasa i vjerojatnost
referentnog modela `classla/wav2vecbert2-filledPause`, uz transkripte i edit svakog projekta. Ovdje se iz toga
složi isti ulaz kao u proizvodu (`poluglas.matrica`, po projektu — normiranje na snimku projekta, riječi projekta)
i nauči mali MLP (sklearn samo ovdje, ne u proizvodu: težine se spreme u npz i proizvod računa numpyjem).

  python tests/uci_poluglas.py uci RAD [RAD ...] --model models/poluglas.npz
  python tests/uci_poluglas.py provjeri --uci RAD ... --test RAD ...      okviri: preciznost / odziv na drugoj datoteci
  python tests/uci_poluglas.py primijeni RAD [--model M]                  edit["poluglasovi"] iz paketa → ocjena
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


def skup(radovi):
    X, Y = [], []
    for r in radovi:
        for _, db, mel, p, words, _, _ in projekti(r):
            X.append(poluglas.matrica(db, mel, words))
            Y.append((p >= PRAG_REF).astype(np.int8))
    return np.vstack(X), np.concatenate(Y)


def uci(radovi, skriveni=SKRIVENI, sjeme=0):
    from sklearn.neural_network import MLPClassifier
    X, y = skup(radovi)
    mu, sd = X.mean(0), X.std(0) + 1e-6
    clf = MLPClassifier(hidden_layer_sizes=skriveni, alpha=1e-2, max_iter=300, random_state=sjeme,
                        early_stopping=True)
    clf.fit((X - mu) / sd, y)
    m = {"mu": mu.astype(np.float32), "sd": sd.astype(np.float32)}
    for k, (W, b) in enumerate(zip(clf.coefs_, clf.intercepts_)):
        m[f"W{k}"], m[f"b{k}"] = W.astype(np.float32), b.astype(np.float32)
    return m


def spremi(m, put):
    Path(put).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(put, **m)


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


def primijeni(rad, model=None, ispis=print):
    """Kao plan.py u proizvodu: edit["poluglasovi"] iz zvuka (paket) u svakom projektu, pa ocjena mjerenja."""
    import mjerenje_poluglasova as mpg
    rad = Path(rad)
    n = 0
    for ime, db, mel, _, words, edit, _ in projekti(rad):
        edit["poluglasovi"] = poluglas.za_edit(poluglas.nadji_iz_znacajki(db, mel, words, model=model))
        n += len(edit["poluglasovi"])
        (rad / ime / "projekt" / "edit.json").write_text(json.dumps(edit, ensure_ascii=False), encoding="utf-8")
    ispis(f"{rad.name}: {n} poluglasova iz zvuka")
    return mpg.ocijeni_rad(rad, ispis=ispis)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("uci")
    s.add_argument("rad", nargs="+")
    s.add_argument("--model", default=str(poluglas.MODEL))
    s = sub.add_parser("provjeri")
    s.add_argument("--uci", nargs="+", required=True)
    s.add_argument("--test", nargs="+", required=True)
    s = sub.add_parser("primijeni")
    s.add_argument("rad")
    s.add_argument("--model")
    a = ap.parse_args(argv)
    if a.cmd == "uci":
        spremi(uci(a.rad), a.model)
        print(f"spremljeno: {a.model}")
    elif a.cmd == "provjeri":
        provjeri(uci(a.uci), a.test)
    elif a.cmd == "primijeni":
        primijeni(a.rad, poluglas.ucitaj(Path(a.model)) if a.model else None)


if __name__ == "__main__":
    main()
