"""M18.4a: govornici na **pravom razgovoru** — AMI Meeting Corpus (CC BY 4.0), sastanci četiri osobe, zvuk svih
mikrofona zajedno (Mix-Headset), ručno označene riječi s vremenom po govorniku.

SPEC modul 2: „govornik je točan u 9 od 10 rečenica". Dosad (M9) mjereno samo na VoxPopuli razgovoru složenom
od govora u Europskom parlamentu: izmjene bez preklapanja, svatko svojim mikrofonom, kratki upadi umetnuti. U
autu Sunčani4M ljudi upadaju jedan drugome u riječ, smiju se, potvrđuju („aha”, „da”) preko tuđe rečenice — to
je AMI (spontani sastanci, ~10–20 % govora u preklopu). Jezik je engleski, ali govornici.py ne gleda riječi
(segmentacija pyannote + glas CAM++), pa mjeri isto što i na hrvatskom.

Rečenica reference = uzastopne riječi jednog govornika do točke / upitnika / uskličnika ili stanke > 1 s.
`preklop` = udio rečenice u kojem istodobno govori netko drugi (po vremenima njegovih riječi).

Izlaz isti kao make_voxpopuli_razgovor: govor.wav (16 kHz mono) + referenca.json — pa ga mjeri
mjerenje_govornika.py, a make_buka_auta.py mu doda buku auta.

  python tests/make_ami_razgovor.py IZLAZ --sastanak EN2002a --izvor ami_izvor [--minuta 30]
(zvuk i oznake skida `mjerenje_smijeha.py skini --izvor ami_izvor --sastanci …`; samo u CI-ju)
"""
import argparse
import html
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))

ANOT_ZIP = "ami_public_manual_1.6.2.zip"
SR = 16000
STANKA_S = 1.0          # dulja stanka između riječi istog govornika = nova rečenica
KRAJ = {".", "?", "!"}
KRATKO_S = 2.0
PREKLOP = 0.2           # rečenica „u preklopu” kad netko drugi govori ≥ 20 % njezina trajanja
IZVOR_OPIS = "AMI Meeting Corpus (CC BY 4.0), Mix-Headset, ručne oznake riječi 1.6.2"


def _klitika(t):
    """„'s”, „n't”, „'ve” … — drugi dio skraćenice koju AMI piše kao zasebnu riječ."""
    t = (t or "").strip().replace("’", "'")
    return t.lower() in {"n't"} or (t.startswith("'") and len(t) > 1)


def rijeci_govornika(txt):
    """[(od, do, tekst, interpunkcija)] iz jednog *.words.xml, redom kako stoje (interpunkcija bez vremena smije).
    M19.2c2: klitika bez vremena („'s”, „n't”) ostaje kao interpunkcija (bez vremena) — `rijeci_reference` je
    prilijepi riječi ispred („that” + „'s” = „that's”, kako piše prepoznavanje govora); ostali je ne broje."""
    out = []
    for m in re.finditer(r"<w\b([^>]*)>([^<]*)</w>", txt):
        at = dict(re.findall(r'([\w:]+)="([^"]*)"', m.group(1)))
        punc = at.get("punc") == "true"
        try:
            a, b = float(at["starttime"]), float(at["endtime"])
        except (KeyError, ValueError):
            if not punc and not _klitika(html.unescape(m.group(2))):
                continue
            punc = True
            a = b = None
        out.append((a, b, html.unescape(m.group(2)).strip(), punc))   # M19.2c2b: „don&#39;t” → „don't”
    return out


def recenice_govornika(rijeci, govornik):
    """Riječi jednog govornika → rečenice {s, e, govornik, rijeci, tekst}."""
    out, cur = [], []

    def zatvori():
        if cur:
            s, e = cur[0][0], max(x[1] for x in cur)
            if e > s:
                out.append({"s": round(s, 3), "e": round(e, 3), "govornik": govornik, "rijeci": len(cur),
                            "tekst": " ".join(x[2] for x in cur)[:160]})
        cur.clear()

    for a, b, t, punc in rijeci:
        if punc:
            if t in KRAJ:
                zatvori()
            continue
        if cur and a - max(x[1] for x in cur) > STANKA_S:
            zatvori()
        cur.append((a, b, t))
    zatvori()
    return out


def _spoji(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _pokriveno(a, b, iv):
    return sum(max(0.0, min(b, y) - max(a, x)) for x, y in iv if x < b and y > a)


def referenca_iz_rijeci(po_govorniku, do_s=None):
    """{govornik: [(od, do, tekst, punc)]} → (rečenice poredane po početku, s `preklop` i `kratko`)."""
    rec = []
    govor = {}
    for g, rijeci in sorted(po_govorniku.items()):
        r = recenice_govornika(rijeci, g)
        if do_s is not None:
            r = [x for x in r if x["e"] <= do_s]
        rec += r
        govor[g] = _spoji((a, b) for a, b, _, p in rijeci if not p and b > a and (do_s is None or b <= do_s))
    drugi = {g: _spoji(iv for h, ivs in govor.items() if h != g for iv in ivs) for g in govor}
    for x in rec:
        x["preklop"] = round(_pokriveno(x["s"], x["e"], drugi[x["govornik"]]) / (x["e"] - x["s"]), 3)
        x["kratko"] = (x["e"] - x["s"]) < KRATKO_S
    rec.sort(key=lambda x: (x["s"], x["govornik"]))
    return rec, govor


def rijeci_reference(po_govorniku, do_s=None):
    """M18.4b3: sve riječi sastanka kao „savršen transkript” [{t, s, e, govornik}] po vremenu; interpunkcija
    (bez vremena) prilijepljena riječi ispred — za mjerenje titla po govorniku (gdje titl lomi rečenicu)."""
    out = []
    for g, rijeci in sorted(po_govorniku.items()):
        zadnja = None
        for a, b, t, punc in rijeci:
            if punc:
                if zadnja is not None and t:
                    zadnja["t"] += t
                continue
            if t and b <= a and zadnja is not None and _klitika(t):   # M19.2c2: klitika bez trajanja
                zadnja["t"] += t
                continue
            if not t or b <= a or (do_s is not None and b > do_s):
                zadnja = None
                continue
            zadnja = {"t": t, "s": round(a, 3), "e": round(b, 3), "govornik": g}
            out.append(zadnja)
    out.sort(key=lambda x: (x["s"], x["e"], x["govornik"]))
    return out


def citaj_oznake(zip_put, sastanak):
    po = {}
    with zipfile.ZipFile(zip_put) as z:
        for ime in z.namelist():
            m = re.search(rf"(?:^|/){re.escape(sastanak)}\.([A-Z])\.words\.xml$", ime)
            if m:
                po[m.group(1)] = rijeci_govornika(z.read(ime).decode("utf-8", "replace"))
    if not po:
        raise SystemExit(f"u {zip_put} nema oznaka sastanka {sastanak}")
    return po


def udio_preklopa(govor):
    """Udio vremena govora (unija svih) u kojem govore barem dvojica."""
    sve = _spoji(iv for ivs in govor.values() for iv in ivs)
    ukupno = sum(b - a for a, b in sve)
    granice = sorted([(a, 1) for ivs in govor.values() for a, _ in ivs] +
                     [(b, -1) for ivs in govor.values() for _, b in ivs], key=lambda t: (t[0], t[1]))
    vise, n, prije = 0.0, 0, None
    for t, d in granice:
        if prije is not None and n >= 2:
            vise += t - prije
        n += d
        prije = t
    return round(vise / ukupno, 3) if ukupno else 0.0


def napravi(izlaz, sastanak, izvor, minuta=None):
    from common import ffmpeg
    izlaz, izvor = Path(izlaz), Path(izvor)
    wav = izvor / f"{sastanak}.Mix-Headset.wav"
    if not wav.exists():
        raise SystemExit(f"nema {wav} (mjerenje_smijeha.py skini)")
    do_s = minuta * 60 if minuta else None
    po = citaj_oznake(izvor / ANOT_ZIP, sastanak)
    rec, govor = referenca_iz_rijeci(po, do_s)
    izlaz.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg(), "-nostdin", "-v", "error", "-y", "-i", str(wav), "-ac", "1", "-ar", str(SR)]
    if do_s:
        cmd += ["-t", f"{do_s:.3f}"]
    subprocess.run(cmd + ["-c:a", "pcm_s16le", str(izlaz / "govor.wav")], check=True)
    r = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-i", str(izlaz / "govor.wav"), "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr)
    trajanje = (int(m[-1][0]) * 3600 + int(m[-1][1]) * 60 + float(m[-1][2])) if m else max(x["e"] for x in rec)
    gl = {g: {"recenica": sum(1 for x in rec if x["govornik"] == g and not x["kratko"]),
              "kratkih": sum(1 for x in rec if x["govornik"] == g and x["kratko"]),
              "u_preklopu": sum(1 for x in rec if x["govornik"] == g and x["preklop"] >= PREKLOP),
              "govori_s": round(sum(b - a for a, b in govor[g]), 1)} for g in sorted(govor)}
    ref = {"trajanje": round(trajanje, 3), "izvor": IZVOR_OPIS, "govor": "ami", "varijanta": sastanak,
           "opis": f"AMI {sastanak}: {len(gl)} osobe, spontani sastanak, {udio_preklopa(govor):.0%} govora u preklopu",
           "preklop_prag": PREKLOP, "udio_preklopa": udio_preklopa(govor), "glasovi": gl, "recenice": rec,
           "negovor": [], "rijeci": rijeci_reference(po, do_s)}
    (izlaz / "referenca.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sastanak}: {trajanje / 60:.1f} min, {len(rec)} rečenica ({sum(x['kratko'] for x in rec)} kratkih, "
          f"{sum(x['preklop'] >= PREKLOP for x in rec)} u preklopu), {len(gl)} govornika, "
          f"{ref['udio_preklopa']:.0%} govora u preklopu", flush=True)
    return ref


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("izlaz")
    ap.add_argument("--sastanak", required=True)
    ap.add_argument("--izvor", default="ami_izvor")
    ap.add_argument("--minuta", type=float)
    a = ap.parse_args(argv)
    napravi(a.izlaz, a.sastanak, a.izvor, a.minuta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
