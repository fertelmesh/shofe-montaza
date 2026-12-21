"""M25.3: prvi video na svježem računalu — što se skida, koliko (MB, s), koliko diska i kakve poruke Marko vidi.

  python tests/prvo_pokretanje.py snimke EP REEL              60 s reela 1080×1920 iz epizode u autu (make_epizoda_dugo)
  python tests/prvo_pokretanje.py pokreni reel|epizoda|prekid --snimke MAPA --izlaz REZ.json [--bat INSTALIRAJ.bat]
  python tests/prvo_pokretanje.py sazetak MAPA [--trazi-sve]  tablice + redak PRVO_POKRETANJE_PAKET za uvoz
  python tests/prvo_pokretanje.py uvoz LOG --izlaz REZ.json   log posla `sazetak` → jedan JSON

prvo_pokretanje.yml: windows-latest, PRAZNA predmemorija modela, INSTALIRAJ.bat kao dvoklik, pa naredbe iz SKILL.md
redom kojim ih Claude pokreće, iz INSTALIRANE kopije, zadani motori i modeli, bez SHOFE_ / HF_ varijabli.

  reel      doctor → prepare → transcribe → analyze → plan → efekti → render --kadar → render, pa isti reel još
            jednom (drugi put se ništa ne smije skidati)
  epizoda   sinkro → rezija → transcribe → govornici → nastupi → rezija → analyze → plan → render → mp3
  prekid    transkripcija bez mreže (poruka, ne traceback) → prekinuta usred skidanja modela → ponovno (nastavlja)

Za svaki korak: sekunde, izlazni kod, primljeno s mreže (cijeli stroj, psutil), rast mapa modela, slobodan disk,
traceback, znakovi koji se nisu dali pročitati kao UTF-8, retci o skidanju. Izlazni kod `sazetak --trazi-sve` = 1
kad scenarij ne prođe `greske`.
"""
import argparse
import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

OZNAKA = "PRVO_POKRETANJE_PAKET"
SCENARIJI = ("reel", "epizoda", "prekid")
REEL_S = 60.0
KOD_DOPUSTEN = {"analiza": (0, 1)}      # analyze.py: „Claude, napiši teme”
RETCI = re.compile(r"skidam|Prvo pokretanje|Nastavljam|Veza je pukla|GREŠKA|Upozorenje|UPOZORENJE|warning|Warning|%.*GB", re.I)
NEMA_SKIDANJA_MB = 1       # „drugi put ništa”: mape modela ne rastu (promet stroja sam zna biti 33 MB: Windows, runner)
NASTAVAK_NAJVISE = 1.3     # prekid + ponovno smije primiti najviše ovoliko × veličina modela


# ---------------------------------------------------------------- snimke
def snimke(ep, reel):
    """Prvih 60 s govora diktafona u autu (FLEURS + DEMAND TCAR, 10 dB) kao uspravni klip s mobitela."""
    ep, reel = Path(ep), Path(reel)
    reel.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ep / "referenca.json").read_text(encoding="utf-8"))
    od = max(0.0, ref["recenice"][0]["s"] - 0.5)
    dst = reel / "VID_20261221_reel iz auta.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30",
                    "-ss", f"{od:.2f}", "-i", str(ep / "snimke" / "ZOOM0001.WAV"), "-t", f"{REEL_S:g}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", str(dst)], check=True)
    print(f"{dst} ({dst.stat().st_size / 1e6:.0f} MB)")
    return dst


# ---------------------------------------------------------------- mjerenje jednog koraka
def mapa_mb(m):
    m = Path(m)
    s = 0
    for d, _pod, imena in os.walk(m):
        for i in imena:
            p = os.path.join(d, i)
            try:
                if not os.path.islink(p):
                    s += os.path.getsize(p)
            except OSError:
                pass
    return s / 1e6


def mjesta():
    dom = Path.home()
    lok = Path(os.environ["LOCALAPPDATA"]) / "Shofe" if os.environ.get("LOCALAPPDATA") else dom / ".cache" / "shofe"
    return {"modeli": lok / "modeli", "hyperframes": lok / "hyperframes",
            "huggingface": dom / ".cache" / "huggingface", "chrome": dom / ".cache" / "hyperframes"}


def primljeno():
    try:
        import psutil
        return psutil.net_io_counters().bytes_recv / 1e6
    except Exception:  # noqa: BLE001
        return 0.0


def okolina(dodatno=None):
    """Kao kod Marka: bez varijabli koje CI ili testovi inače postave."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("SHOFE_", "HF_", "HUGGINGFACE", "PYTHON"))}
    env.update(dodatno or {})
    return env


def ubij(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        p.kill()


def pokreni(ime, naredba, env=None, cwd=None, rok=3600, prekini=None, ispis=print):
    """Pokreni i izmjeri. prekini() → True usred rada = ubij (kao istekli rok Claudeove naredbe)."""
    mm = mjesta()
    prije = {k: mapa_mb(v) for k, v in mm.items()}
    disk = shutil.disk_usage(Path.home())
    n0, t0 = primljeno(), time.perf_counter()
    p = subprocess.Popen([str(x) for x in naredba], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, env=okolina(env), cwd=cwd)
    sirovo, najmanje, prekinut = [], disk.free, False
    th = threading.Thread(target=lambda: sirovo.append(p.stdout.read()), daemon=True)
    th.start()
    while p.poll() is None:
        time.sleep(0.5)
        najmanje = min(najmanje, shutil.disk_usage(Path.home()).free)
        if (prekini and prekini()) or time.perf_counter() - t0 > rok:
            prekinut = True
            ubij(p)
            p.wait()
    th.join(30)
    sek = time.perf_counter() - t0
    tekst = (sirovo[0] if sirovo else b"").decode("utf-8", "replace")
    poslije = {k: mapa_mb(v) for k, v in mm.items()}
    retci = [x.rstrip() for x in re.split(r"[\r\n]+", tekst) if x.strip()]
    k = {"korak": ime, "s": round(sek, 1), "kod": "prekinut" if prekinut else p.returncode,
         "mreza_mb": round(primljeno() - n0, 1),
         "rast_mb": {x: round(poslije[x] - prije[x], 1) for x in mm if abs(poslije[x] - prije[x]) >= 0.5},
         "disk_mb": round((disk.free - shutil.disk_usage(Path.home()).free) / 1e6, 1),
         "disk_vrh_mb": round((disk.free - najmanje) / 1e6, 1),
         "traceback": "Traceback (most recent call last)" in tekst, "krivi_znakovi": tekst.count("\ufffd"),
         "poruke": [x[:220] for x in retci if RETCI.search(x)][:30], "zadnji": [x[:220] for x in retci[-6:]]}
    ispis(f"=== {ime}: kod {k['kod']}, {k['s']} s, mreža {k['mreza_mb']} MB, rast {k['rast_mb']}, disk {k['disk_mb']} MB")
    ispis("\n".join(retci[-60:]), flush=True)
    return k


# ---------------------------------------------------------------- scenariji
def koraci_reela(snim, proj):
    p = str(proj)
    return [("doctor", ["doctor.py"]), ("priprema", ["prepare.py", str(snim), "--out", p]),
            ("transkripcija", ["transcribe.py", p]), ("analiza", ["analyze.py", p]),
            ("plan", ["plan.py", p, "--stil", "suncani"]), ("efekti", ["efekti.py", p, "predlozi"]),
            ("efekti primijeni", ["efekti.py", p, "predlozi", "primijeni"]),
            ("kadrovi", ["render.py", p, "--kadar", "1,3,8"]), ("render", ["render.py", p])]


def koraci_epizode(snim, proj):
    p = str(proj)
    return [("doctor", ["doctor.py"]), ("sinkro", ["sinkro.py", str(snim), "--out", p]), ("režija 1", ["rezija.py", p]),
            ("transkripcija", ["transcribe.py", p]), ("govornici", ["govornici.py", p, "--broj", "2"]),
            ("nastupi", ["nastupi.py", p]), ("režija 2", ["rezija.py", p]), ("analiza", ["analyze.py", p]),
            ("plan", ["plan.py", p, "--stil", "podcast"]), ("render", ["render.py", p]),
            ("mp3", ["epizoda.py", p, "mp3"])]


BEZ_MREZE = {"HF_ENDPOINT": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9",
             "HTTP_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"}


def pregledaj(proj):
    """Claudeov korak između `predlozi` i `predlozi primijeni` (SKILL.md, 7b): bez njega naredba s razlogom odbija."""
    p = Path(proj) / "efekti_prijedlog.json"
    if p.is_file():
        d = json.loads(p.read_text(encoding="utf-8"))
        d["pregledao_claude"] = True
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def scenarij(ime, snim, skill, py, whisper_mb=1620, prekid_mb=500):
    rad = Path(snim).resolve()
    proj = rad / "shofe_projekt"
    out = []

    def korak(k, args, env=None, prekini=None):
        if args[-1] == "primijeni":
            pregledaj(args[1])
        out.append(pokreni(k, [py, Path(skill) / "scripts" / args[0], *args[1:]], env, cwd=rad, prekini=prekini))
        return out[-1]

    if ime == "prekid":
        korak("priprema", ["prepare.py", str(rad), "--out", str(proj)])
        korak("bez mreže: transkripcija", ["transcribe.py", str(proj)], BEZ_MREZE)
        korak("bez mreže: govornici", ["govornici.py", str(proj)], BEZ_MREZE)
        korak("bez mreže: analiza", ["analyze.py", str(proj)], BEZ_MREZE)
        m = mjesta()["modeli"]
        t0 = mapa_mb(m)
        korak("prekinuta transkripcija", ["transcribe.py", str(proj)], prekini=lambda: mapa_mb(m) - t0 > prekid_mb)
        korak("ponovno", ["transcribe.py", str(proj)])
        return out
    kor = (koraci_reela if ime == "reel" else koraci_epizode)(rad, proj)
    for k, args in kor:
        if korak(k, args)["kod"] not in KOD_DOPUSTEN.get(k, (0,)) and k in ("priprema", "sinkro", "transkripcija", "plan"):
            break
    else:
        if ime == "reel":
            proj2 = rad / "shofe_projekt_2"
            klip = next(x for x in sorted(rad.iterdir()) if x.suffix.lower() == ".mp4")
            for k, args in koraci_reela(klip, proj2):
                korak("2. put: " + k, args)
    return out


def ima_video(snim):
    return sorted(p.name for p in Path(snim).glob("shofe_projekt*/reel_v*.mp4"))


# ---------------------------------------------------------------- ocjena
def greske(r):
    """Popis razloga zašto scenarij nije prošao (prazan = radi)."""
    out = []
    kor = {k["korak"]: k for k in r["koraci"]}
    for ime, k in kor.items():
        if k["traceback"]:
            out.append(f"{ime}: traceback")
        if k["krivi_znakovi"]:
            out.append(f"{ime}: {k['krivi_znakovi']} nečitljivih znakova")
        bez = ime.startswith("bez mreže")
        if k["kod"] not in KOD_DOPUSTEN.get(ime.split(": ")[-1], (0,)) and not bez and ime != "prekinuta transkripcija":
            out.append(f"{ime}: kod {k['kod']}")
        if ime.startswith("2. put") and (sum(k["rast_mb"].values()) > NEMA_SKIDANJA_MB
                                             or any("skidam" in x.lower() for x in k["poruke"])):
            out.append(f"{ime}: opet skida {sum(k['rast_mb'].values()):.0f} MB")
    if r["scenarij"] in ("reel", "epizoda") and not r.get("video"):
        out.append("nema gotovog videa")
    if r["scenarij"] == "prekid":
        a, b = kor.get("prekinuta transkripcija"), kor.get("ponovno")
        t = kor.get("bez mreže: transkripcija")
        if not t or t["kod"] == 0 or not any("GREŠKA" in x for x in t["poruke"]):
            out.append("bez mreže: nema jasne poruke")
        if not a or not b or a["kod"] != "prekinut":
            out.append("prekid nije izveden")
        else:
            if not any("Nastavljam" in x for x in b["poruke"]):
                out.append("ponovno: ne nastavlja skidanje")
            if a["mreza_mb"] + b["mreza_mb"] > NASTAVAK_NAJVISE * 1620:
                out.append(f"prekid + ponovno: {a['mreza_mb'] + b['mreza_mb']:.0f} MB")
    return out


def _mb(x):
    return f"{x / 1000:.2f} GB".replace(".", ",") if x >= 1000 else f"{x:.0f} MB"


def zbroj(r, od="", bez=()):
    """(sekundi, MB s mreže, MB diska) koraka čije ime počinje s `od` (bez onih u `bez`)."""
    k = [x for x in r["koraci"] if x["korak"].startswith(od) and x["korak"] not in bez and (od or not x["korak"].startswith("2. put"))]
    return sum(x["s"] for x in k), sum(x["mreza_mb"] for x in k), sum(x["disk_mb"] for x in k)


def tablica(rez):
    out = []
    for r in rez:
        g = greske(r)
        out += [f"### {r['scenarij']}: " + ("**radi**" if not g else "**NE RADI** — " + "; ".join(g)), "",
                f"{r.get('stroj', '')} · Shofe {r.get('shofe', '?')} · video: {', '.join(r.get('video') or []) or '—'}", "",
                "| Korak | s | kod | s mreže | rast mapa | disk nakon / vrh |", "|---|---|---|---|---|---|"]
        for k in r["koraci"]:
            rast = ", ".join(f"{a} {_mb(b)}" for a, b in k["rast_mb"].items()) or "—"
            out.append(f"| {k['korak']} | {k['s']:.0f} | {k['kod']} | {_mb(k['mreza_mb'])} | {rast} | "
                       f"{_mb(k['disk_mb'])} / {_mb(k['disk_vrh_mb'])} |")
        s, m, d = zbroj(r, bez=("instalacija",))
        out += [f"| **ukupno bez instalacije** | {s:.0f} | | {_mb(m)} | | {_mb(d)} |", ""]
        if r["scenarij"] == "reel" and any(k["korak"].startswith("2. put") for k in r["koraci"]):
            s2, m2, _ = zbroj(r, "2. put")
            out += [f"Drugi reel: {s2:.0f} s, {_mb(m2)} s mreže.", ""]
        for k in r["koraci"]:
            if k["poruke"]:
                out += [f"<details><summary>{k['korak']}: poruke</summary>", "", "```", *k["poruke"], "```", "</details>", ""]
    return "\n".join(out)


def paket(rez):
    return base64.b64encode(gzip.compress(json.dumps(rez, ensure_ascii=False).encode("utf-8"), mtime=0)).decode("ascii")


def uvoz(put):
    t = Path(put).read_text(encoding="utf-8", errors="replace")
    m = re.search(OZNAKA + r"\s+([A-Za-z0-9+/=]{20,})", t)
    if not m:
        raise ValueError(f"{put}: nema retka {OZNAKA}")
    return json.loads(gzip.decompress(base64.b64decode(m.group(1))).decode("utf-8"))


def ucitaj_mapu(mapa):
    rez = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(mapa).glob("*.json"))]
    return sorted(rez, key=lambda r: SCENARIJI.index(r["scenarij"]))


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("snimke")
    p.add_argument("ep")
    p.add_argument("reel")
    p = sub.add_parser("pokreni")
    p.add_argument("scenarij", choices=SCENARIJI)
    p.add_argument("--snimke", required=True)
    p.add_argument("--izlaz", required=True)
    p.add_argument("--bat", help="prvo pokreni INSTALIRAJ.bat (Windows)")
    p.add_argument("--skill", default=str(Path.home() / ".claude" / "skills" / "shofe-montaza"))
    p = sub.add_parser("sazetak")
    p.add_argument("mapa")
    p.add_argument("--trazi-sve", action="store_true")
    p = sub.add_parser("uvoz")
    p.add_argument("log")
    p.add_argument("--izlaz", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "snimke":
        snimke(a.ep, a.reel)
    elif a.cmd == "pokreni":
        import platform
        r = {"scenarij": a.scenarij, "stroj": f"{platform.platform()}, {os.cpu_count()} vCPU", "koraci": []}
        if a.bat:
            r["koraci"].append(pokreni("instalacija", ["cmd.exe", "/c", str(Path(a.bat).resolve())]))
        a.skill = str(Path(a.skill).resolve())
        zapis = Path(a.skill) / "python.txt"
        py = zapis.read_text(encoding="utf-8-sig").strip() if zapis.exists() else sys.executable
        r["shofe"] = (Path(a.skill) / "VERSION").read_text(encoding="utf-8").strip()
        r["koraci"] += scenarij(a.scenarij, a.snimke, a.skill, py)
        r["video"] = ima_video(a.snimke)
        r["mape_mb"] = {k: round(mapa_mb(v), 1) for k, v in mjesta().items()}
        m = mjesta()["modeli"]
        r["modeli_mb"] = {x.name: round(mapa_mb(x) if x.is_dir() else x.stat().st_size / 1e6, 1)
                          for x in sorted(m.iterdir())} if m.is_dir() else {}
        r["licence"] = {x.parent.name: x.read_text(encoding="utf-8").splitlines()[-1] for x in m.glob("*/LICENCA.txt")}
        Path(a.izlaz).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(tablica([r]))
    elif a.cmd == "sazetak":
        rez = ucitaj_mapu(a.mapa)
        print(f"## Prvi video na svježem računalu\n\n{tablica(rez)}")
        print(f"\n{OZNAKA} {paket(rez)}", file=sys.stderr)
        lose = [r["scenarij"] for r in rez if greske(r)] + [s for s in SCENARIJI if s not in {r["scenarij"] for r in rez}]
        if a.trazi_sve and lose:
            print(f"::error::prvo pokretanje ne radi: {', '.join(lose)}")
            return 1
    else:
        rez = uvoz(a.log)
        Path(a.izlaz).parent.mkdir(parents=True, exist_ok=True)
        Path(a.izlaz).write_text(json.dumps(rez, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(tablica(rez))
    return 0


if __name__ == "__main__":
    sys.exit(main())
