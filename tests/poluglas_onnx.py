"""M17.2d2b: referentni model poluglasa (classla/wav2vecbert2-filledPause, w2v-BERT 2.0, ~600 M parametara) u
ONNX-u — koliko bi koštao u proizvodu samo za reel.

Pitanja (ROADMAP M17.2d2b): veličina (fp32 / int8), brzina na procesoru po minuti govora, RAM, i slaže li se s
torchom na Saboru. Ništa od ovoga nije u proizvodu: torch + transformers + onnxscript samo za izvoz u CI-ju
(HuggingFace je u agentovu okruženju zatvoren). Ulaz modela računa **numpy** (`znacajke_w2vbert`, isto kao
transformersov SeamlessM4TFeatureExtractor: Kaldi log-mel 80 pojasa, Poveyev prozor, normiranje po pojasu,
dva okvira u jedan od 160) — proizvod transformers ne bi trebao, samo onnxruntime (već dolazi s faster-whisperom).

Graf ima jedan ulaz `input_features` (1, T, 160) i jedan izlaz `p` (1, T) = vjerojatnost poluglasa po 20 ms.
Bez attention_mask: transformers za neparan broj okvira doda okvir nula i maskira ga; ovdje se taj okvir izostavi
(isto za ostale okvire — normiranje je prije dopune, a konvolucija ionako vidi nule), a zadnja vjerojatnost se
ponovi.

Naredbe:
  izvoz   [--model ime|mapa] [--mali mapa] --izlaz mapa   → fp32.onnx (+ vanjski podaci), int8.onnx, int8pc.onnx
  pokreni govor --onnx X.onnx | --torch [--numpy] --izlaz p.npz [--niti 4] [--komad 30] [--rub s]
  usporedi ref.npz a.npz b.npz … [--json t.json]           → tablica (Markdown)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_poluglasova as mp  # noqa: E402

# ulaz modela, prozori s preklopom i naknadna obrada su od M17.2d2d u proizvodu (poluglas_bert.py) — ovdje se
# mjeri točno ono što radi proizvod
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shofe-montaza" / "scripts"))
import poluglas_bert as pb  # noqa: E402
from poluglas_bert import (DULJINA, KORAK, N_FFT, N_MEL, OKVIR, POD_MEL, PREEMFAZA, SR, UZ_OKVIR,  # noqa: E402,F401
                           broj_okvira, dopuni, komadi_s_preklopom, log_mel, mel_filtri)

znacajke_w2vbert = pb.znacajke


# --- model --------------------------------------------------------------------------------------------------------

def _oznaka_poluglasa(m):
    import re
    oznake = {int(k): str(v) for k, v in (m.config.id2label or {}).items()}
    return next((i for i, v in oznake.items()
                 if re.fullmatch(r"filled[ _-]?pause|fp|1|label_1", v.strip(), re.I)), 1)


def mali_model(mapa, sjeme=0):
    """Nasumičan w2v-BERT istog oblika ulaza / izlaza (za testove izvoza bez HuggingFacea)."""
    import torch
    from transformers import Wav2Vec2BertConfig, Wav2Vec2BertForAudioFrameClassification
    torch.manual_seed(sjeme)
    c = Wav2Vec2BertConfig(hidden_size=32, num_hidden_layers=2, num_attention_heads=2, intermediate_size=64,
                           output_hidden_size=32, conv_depthwise_kernel_size=7, num_labels=2,
                           left_max_position_embeddings=16, right_max_position_embeddings=4)
    m = Wav2Vec2BertForAudioFrameClassification(c).eval()
    m.save_pretrained(str(mapa))
    from transformers import SeamlessM4TFeatureExtractor
    SeamlessM4TFeatureExtractor().save_pretrained(str(mapa))
    return str(mapa)


def _omot(ime, revizija=None):
    import torch
    from transformers import Wav2Vec2BertForAudioFrameClassification
    m = Wav2Vec2BertForAudioFrameClassification.from_pretrained(ime, revision=revizija).eval()
    k = _oznaka_poluglasa(m)

    class Omot(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.m = m

        def forward(self, input_features):
            return torch.softmax(self.m(input_features=input_features).logits, dim=-1)[..., k]
    return Omot().eval(), m


def _velicina(put):
    put = Path(put)
    n = put.stat().st_size
    for f in put.parent.iterdir():
        if f != put and f.name.startswith(put.name) and f.is_file():   # vanjski podaci: <ime>.onnx.data
            n += f.stat().st_size
    return n


def izvezi(ime, izlaz, opset=17, int8=True, ispis=print, revizija=None):
    """torch → ONNX fp32 (vanjski podaci ako > 2 GB), pa dinamička kvantizacija MatMul težina u int8
    (po tenzoru i po kanalu)."""
    import torch
    izlaz = Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    omot, m = _omot(ime, revizija)
    n_par = sum(p.numel() for p in m.parameters())
    ispis(f"model {ime}: {n_par / 1e6:.1f} M parametara", flush=True)
    x = torch.from_numpy(znacajke_w2vbert(np.random.default_rng(0).normal(0, 0.1, SR * 3).astype(np.float32)))[None]
    fp32 = izlaz / "fp32.onnx"
    info = {"model": str(ime), "revizija": revizija, "parametara": n_par, "opset": opset}
    t0 = time.perf_counter()
    # TorchScript izvoznik (dynamo=False): stabilan za dinamičnu duljinu; > 2 GB sam piše svaki tenzor u svoju
    # datoteku → privremena mapa, pa onnx ponovno spremi u jednu datoteku vanjskih podataka (fp32.onnx.data).
    privremeno = izlaz / "_izvoz"
    privremeno.mkdir(exist_ok=True)
    with torch.no_grad():
        torch.onnx.export(omot, (x,), str(privremeno / "fp32.onnx"), input_names=["input_features"],
                          output_names=["p"], dynamic_axes={"input_features": {1: "T"}, "p": {1: "T"}},
                          opset_version=opset, dynamo=False)
    del omot, m
    import shutil

    import onnx
    g = onnx.load(str(privremeno / "fp32.onnx"))
    velik = n_par * 4 > 1.8e9 or len(list(privremeno.iterdir())) > 1
    for f in (fp32, izlaz / "fp32.onnx.data"):
        f.unlink(missing_ok=True)
    onnx.save_model(g, str(fp32), save_as_external_data=velik, all_tensors_to_one_file=True,
                    location="fp32.onnx.data", size_threshold=1024)
    del g
    shutil.rmtree(privremeno, ignore_errors=True)
    info["fp32"] = {"bajtova": _velicina(fp32), "izvoz_s": round(time.perf_counter() - t0, 1)}
    ispis(f"fp32: {info['fp32']['bajtova'] / 1e6:.0f} MB, {info['fp32']['izvoz_s']} s", flush=True)
    if int8:
        from onnxruntime.quantization import QuantType, quantize_dynamic
        for ime_k, po_kanalu in (("int8", False), ("int8pc", True)):
            t0 = time.perf_counter()
            put = izlaz / f"{ime_k}.onnx"
            quantize_dynamic(str(fp32), str(put), op_types_to_quantize=["MatMul"], per_channel=po_kanalu,
                             weight_type=QuantType.QInt8)
            info[ime_k] = {"bajtova": _velicina(put), "izvoz_s": round(time.perf_counter() - t0, 1)}
            ispis(f"{ime_k}: {info[ime_k]['bajtova'] / 1e6:.0f} MB, {info[ime_k]['izvoz_s']} s", flush=True)
    (izlaz / "izvoz.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def onnx_vjerojatnosti(put, niti=4, arena=True):
    """→ f(zvuk) = vjerojatnost poluglasa po 20 ms (broj okvira kao transformers). `arena=False`: onnxruntime ne
    drži memoriju za ponovnu upotrebu (manji vrh RAM-a, možda sporije)."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = niti
    so.inter_op_num_threads = 1
    so.enable_cpu_mem_arena = bool(arena)
    so.enable_mem_pattern = bool(arena)
    s = ort.InferenceSession(str(put), so, providers=["CPUExecutionProvider"])

    def f(x):
        z = znacajke_w2vbert(x)
        n = broj_okvira(len(x))
        if len(z) == 0:
            return np.zeros(n, np.float32)
        return dopuni(s.run(["p"], {"input_features": z[None]})[0][0], n)
    return f


def torch_vjerojatnosti(ime, niti=4, s_numpy=False):
    """Referenca: transformers + torch; s `s_numpy` torch model, ali naš numpy ulaz (provjera ulaza)."""
    import torch
    torch.set_num_threads(niti)
    if not s_numpy:
        return mp.ucitaj_model(ime, niti=niti, ispis=lambda *a, **k: None)
    omot, _ = _omot(ime)

    def f(x):
        z = znacajke_w2vbert(x)
        n = broj_okvira(len(x))
        if len(z) == 0:
            return np.zeros(n, np.float32)
        with torch.no_grad():
            return dopuni(omot(torch.from_numpy(z)[None])[0].numpy(), n)
    return f


# --- pokretanje na snimci -----------------------------------------------------------------------------------------

def _rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0   # Linux: kB
    except Exception:
        return None


def vjerojatnosti_snimke(x, vjerojatnosti, sredina=10.0, rub=1.0, mjeri=None):
    """M17.2d2c (sad u proizvodu: poluglas_bert.vjerojatnosti_snimke)."""
    return pb.vjerojatnosti_snimke(x, vjerojatnosti, sredina=sredina, rub=rub, mjeri=mjeri)


def pokreni(govor, vjerojatnosti, izlaz, oznaka="", najdulje=mp.NAJDULJE_S, rub=None, ispis=print):
    """Kao mjerenje_poluglasova.referenca (snimke iz referenca.json, komadi ≤ `najdulje` s; model učen na ≤ 30 s),
    ali sprema float p po 20 ms, intervale i vrijeme → izlaz.npz + izlaz.json. Pažnja w2v-BERT-a (relative_key)
    raste s kvadratom duljine komada → kraći komadi = manji vrh RAM-a. S `rub` (M17.2d2c): prozori s preklopom
    (`komadi_s_preklopom`, jezgra `najdulje` s + `rub` s sa svake strane), poluglasovi iz spojenog p cijele snimke
    (pa ni poluglas preko granice jezgri ne pukne na dva)."""
    govor = Path(govor)
    ref = json.loads((govor / "referenca.json").read_text(encoding="utf-8"))
    x = mp.citaj_wav(govor / "govor.wav")
    n_okv = int(math.ceil(len(x) / (OKVIR * SR)))
    P = np.zeros(n_okv, np.float32)
    pol, mj = [], {"sek": 0.0, "uz": 0, "prozora": 0}

    def mjeri(uz, s):
        mj["sek"] += s
        mj["uz"] += uz
        mj["prozora"] += 1
    for sn in ref["snimke"]:
        a0, b0 = int(round(sn["s"] * SR)), min(len(x), int(round(sn["e"] * SR)))
        if rub is not None:
            p = vjerojatnosti_snimke(x[a0:b0], vjerojatnosti, sredina=najdulje, rub=rub, mjeri=mjeri)
            o = int(round(a0 / SR / OKVIR))
            m = min(len(p), n_okv - o)
            P[o:o + m] = p[:m]
            pol += [(round(a0 / SR + s, 3), round(a0 / SR + e, 3)) for s, e in mp.intervali(p)]
            continue
        for a, b in mp.komadi(b0 - a0, najdulje):
            a, b = a0 + a, a0 + b
            t0 = time.perf_counter()
            p = np.asarray(vjerojatnosti(x[a:b]), np.float32)
            mjeri(b - a, time.perf_counter() - t0)
            o = int(round(a / SR / OKVIR))
            m = min(len(p), n_okv - o)
            P[o:o + m] = p[:m]
            pol += [(round(a / SR + s, 3), round(a / SR + e, 3)) for s, e in mp.intervali(p)]
    sek = mj["sek"]
    uk = sum(min(len(x), int(round(sn["e"] * SR))) - int(round(sn["s"] * SR)) for sn in ref["snimke"])
    minuta = uk / SR / 60   # minuta govora (s preklopom model obradi više: `obradjeno`)
    info = {"oznaka": oznaka, "komad_s": najdulje, "rub_s": rub, "minuta": round(minuta, 2),
            "obradjeno_min": round(mj["uz"] / SR / 60, 2), "prozora": mj["prozora"], "sekundi": round(sek, 1),
            "s_po_minuti": round(sek / max(minuta, 1e-9), 2), "rss_mb": _rss_mb(), "poluglasova": len(pol)}
    izlaz = Path(izlaz)
    izlaz.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(izlaz, p=P, pol=np.asarray(pol, np.float32).reshape(-1, 2))
    izlaz.with_suffix(".json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    ispis(f"{oznaka}: {minuta:.1f} min govora, {sek:.0f} s = {info['s_po_minuti']} s / min, "
          f"{len(pol)} poluglasova, RSS {info['rss_mb'] or 0:.0f} MB", flush=True)
    return info


# --- usporedba ----------------------------------------------------------------------------------------------------

def slaganje_intervala(ref, drugi):
    """Pogodak = preklapanje. → (pogođeno iz ref, ref, točnih iz drugog, drugi)."""
    ref, drugi = [tuple(r) for r in ref], [tuple(d) for d in drugi]

    def ima(a, L):
        return any(min(a[1], b[1]) - max(a[0], b[0]) > 0 for b in L)
    return sum(ima(r, drugi) for r in ref), len(ref), sum(ima(d, ref) for d in drugi), len(drugi)


def usporedi(ref_put, puti):
    R = np.load(ref_put)
    pr = R["p"]
    rj = json.loads(Path(ref_put).with_suffix(".json").read_text(encoding="utf-8"))
    redovi = [{"oznaka": rj.get("oznaka") or Path(ref_put).stem, "s_po_minuti": rj["s_po_minuti"],
               "rss_mb": rj.get("rss_mb"), "poluglasova": rj["poluglasova"], "max_dp": 0.0, "sred_dp": 0.0,
               "okviri_razlicito": 0.0, "odziv": 1.0, "preciznost": 1.0, "f1": 1.0}]
    for put in puti:
        D = np.load(put)
        j = json.loads(Path(put).with_suffix(".json").read_text(encoding="utf-8"))
        n = min(len(pr), len(D["p"]))
        dp = np.abs(pr[:n] - D["p"][:n])
        aktivno = (pr[:n] > 0.01) | (D["p"][:n] > 0.01)
        h, nr, t, nd = slaganje_intervala(R["pol"], D["pol"])
        odz, pre = h / max(nr, 1), t / max(nd, 1)
        redovi.append({"oznaka": j.get("oznaka") or Path(put).stem, "s_po_minuti": j["s_po_minuti"],
                       "rss_mb": j.get("rss_mb"), "poluglasova": j["poluglasova"],
                       "max_dp": round(float(dp.max()) if n else 0.0, 4),
                       "sred_dp": round(float(dp[aktivno].mean()) if aktivno.any() else 0.0, 5),
                       "okviri_razlicito": round(float(((pr[:n] >= 0.5) != (D["p"][:n] >= 0.5)).mean()), 5),
                       "odziv": round(odz, 3), "preciznost": round(pre, 3),
                       "f1": round(2 * odz * pre / max(odz + pre, 1e-9), 3)})
    return redovi


def tablica(redovi, izvoz=None):
    out = []
    if izvoz:
        out.append(f"Model `{izvoz.get('model')}`, {izvoz.get('parametara', 0) / 1e6:.0f} M parametara. "
                   + ", ".join(f"{k} {izvoz[k]['bajtova'] / 1e6:.0f} MB" for k in ("fp32", "int8", "int8pc")
                               if k in izvoz) + ".\n")
    out.append("| inačica | s / min govora | RSS MB | poluglasova | max Δp | sred. Δp | okviri ≠ (0,5) "
               "| odziv | preciznost | F1 |")
    out.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in redovi:
        out.append(f"| {r['oznaka']} | {r['s_po_minuti']:.1f} | {r['rss_mb'] or 0:.0f} | {r['poluglasova']} | "
                   f"{r['max_dp']:.4f} | {r['sred_dp']:.5f} | {100 * r['okviri_razlicito']:.2f} % | "
                   f"{r['odziv']:.3f} | {r['preciznost']:.3f} | {r['f1']:.3f} |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("izvoz")
    a.add_argument("--model", default=mp.MODEL)
    a.add_argument("--mali", help="nasumičan mali model u ovu mapu (test)")
    a.add_argument("--revizija", help="revizija modela na HuggingFaceu (izdanje: zakucano)")
    a.add_argument("--izlaz", required=True)
    a.add_argument("--opset", type=int, default=17)
    a.add_argument("--bez-int8", action="store_true")
    a = sub.add_parser("pokreni")
    a.add_argument("govor")
    a.add_argument("--onnx")
    a.add_argument("--torch", action="store_true")
    a.add_argument("--numpy", action="store_true", help="s --torch: naš numpy ulaz umjesto transformersova")
    a.add_argument("--model", default=mp.MODEL)
    a.add_argument("--izlaz", required=True)
    a.add_argument("--niti", type=int, default=4)
    a.add_argument("--oznaka", default="")
    a.add_argument("--komad", type=float, default=mp.NAJDULJE_S, help="najdulji komad u sekundama (zadano 30)")
    a.add_argument("--bez-arene", action="store_true", help="onnxruntime bez memorijske arene")
    a.add_argument("--rub", type=float, help="M17.2d2c: prozori s preklopom — jezgra --komad s + ovoliko s "
                   "konteksta sa svake strane")
    a = sub.add_parser("usporedi")
    a.add_argument("ref")
    a.add_argument("drugi", nargs="+")
    a.add_argument("--izvoz", help="izvoz.json (veličine)")
    a.add_argument("--json")
    args = ap.parse_args(argv)

    if args.cmd == "izvoz":
        ime = mali_model(Path(args.mali)) if args.mali else args.model
        izvezi(ime, args.izlaz, opset=args.opset, int8=not args.bez_int8, revizija=args.revizija)
    elif args.cmd == "pokreni":
        if args.onnx:
            f = onnx_vjerojatnosti(args.onnx, niti=args.niti, arena=not args.bez_arene)
            oznaka = args.oznaka or f"onnx {Path(args.onnx).stem}"
        elif args.torch:
            f = torch_vjerojatnosti(args.model, niti=args.niti, s_numpy=args.numpy)
            oznaka = args.oznaka or ("torch + numpy ulaz" if args.numpy else "torch (transformers)")
        else:
            ap.error("--onnx ili --torch")
        pokreni(args.govor, f, args.izlaz, oznaka=oznaka, najdulje=args.komad, rub=args.rub)
    elif args.cmd == "usporedi":
        redovi = usporedi(args.ref, args.drugi)
        izv = json.loads(Path(args.izvoz).read_text(encoding="utf-8")) if args.izvoz else None
        print(tablica(redovi, izv))
        if args.json:
            Path(args.json).write_text(json.dumps({"izvoz": izv, "redovi": redovi}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main())
