"""Demo za pregled prekretnice M16 (naredbe tvojim riječima s pravim Claudeom; smijeh iz zvuka) → demo/.

  python tests/make_demo_m16.py                  sve (~3 min na 2 jezgre; model smijeha se skine jednom, ~100 MB)
  python tests/make_demo_m16.py --radna MAPA     radna mapa ostaje (za provjeru)

Dva dijela, oba bez interneta i bez Claudea (osim jednokratnog modela smijeha s GitHuba):

1. Naredbe. Ono što je u M16 izmjereno s PRAVIM Claudeom: zasebni agenti (Claude Opus 5.5 i Sonnet 5.5, samo skill
   i projekt, bez reference) izvršili su naredbe napisane tvojim riječima na reelovima pravog hrvatskog govora
   (FLEURS, whisper turbo; tests/fixtures/naredbe). Njihovi edit.json i odgovori su spremljeni, pa demo pokazuje
   STVARNE odgovore i STVARNE rezove, a presudu daje ista ocjena kao testovi (`mjerenje_naredbi.ocijeni_agenta`, po
   zvuku). Zvuka tih reelova u repozitoriju nema (samo transkripti), pa su primjeri kartice s transkriptom.
2. Smijeh. Kratki reel (espeak glas — tvoj glas tu ne glumim — vic, smijeh „ekipe iza kamere", pa nastavak) kroz
   PRAVI lanac: prepare.py → analyze.py (CED-small čuje smijeh) → plan.py → render.py. Usporedba s ponašanjem
   prije M16.3c (render bez `smijeh` u edit.json = 0.99.25: smijeh u pauzi iza poante izrezan kao pauza).
   Smijeh je sintetski (više espeak glasova „ha-ha"); brojke na pravim sastancima (AMI) su na kartici.

Što nastaje:
  demo/M16_naredbe.mp4   kartice: pet naredbi tvojim riječima → što je Claude napravio i odgovorio · sve izmjereno
                         (564 naredbe, 18 agenata) · smijeh: karta videa, video prije / sada · što probati
  demo/M16_naredbe.png   tablica rezultata i jedan primjer (za brzi pogled bez videa)
"""
import argparse
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m2 as M2  # noqa: E402
import make_demo_m4 as M4  # noqa: E402  (kartice, slaganje)
import mjerenje_pokusaja as mp  # noqa: E402
import mjerenje_naredbi as MN  # noqa: E402

ROOT, FONTS, DEMO = M2.ROOT, M2.FONTS, M2.DEMO
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
FIX = ROOT / "tests" / "fixtures" / "naredbe"
ff, load, e = M2.ff, M2.load, M2.e
EW, EH = M4.EW, M4.EH
TOP = "PREGLED M16 · NAREDBE TVOJIM RIJEČIMA"
ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

P170, P175 = FIX / "paket_pokusaji170.json.gz", FIX / "paket_pokusaji175.json.gz"
VOX = ROOT / "tests" / "fixtures" / "isjecci" / "paket_g1.json.gz"
MODELI = {"opus": "Claude Opus 5.5", "sonnet": "Claude Sonnet 5.5"}

# Skupovi naredbi i spremljeni agenti s najnovijim skillom za taj skup (isto kao testovi test_naredbe_*.py)
SKUPOVI = [
    {"ime": "marko", "naslov": "Po sadržaju: tema, parafraza, dio, po mjestu", "gdje": "4 reela, ~2 min",
     "paket": [P170], "naredbe": FIX / "naredbe_marko.json", "skill": "0.99.15",
     "agenti": ["m16b_opus3", "m16b_opus4", "m16b_sonnet3", "m16b_sonnet4"]},
    {"ime": "vox", "naslov": "Dulja snimka: 25 govora", "gdje": "26 min",
     "paket": [VOX], "naredbe": FIX / "naredbe_vox.json", "skill": "0.99.15",
     "agenti": ["m16v_opus1", "m16v_opus2", "m16v_sonnet1", "m16v_sonnet2"]},
    {"ime": "novi", "naslov": "Novi reelovi, nove naredbe (napisane prije agenata)", "gdje": "4 reela, ~2 min",
     "paket": [P175], "naredbe": FIX / "naredbe_novi.json", "skill": "0.99.16",
     "agenti": ["m16c_opus1", "m16c_opus2", "m16c_sonnet1", "m16c_sonnet2"]},
    {"ime": "uzmi", "naslov": "„Zadrži drugi pokušaj”", "gdje": "8 reelova",
     "paket": [P170, P175], "naredbe": FIX / "naredbe_pokusaji.json", "skill": "0.99.18",
     "agenti": ["m16d_opus1", "m16d_opus2", "m16d_sonnet1", "m16d_sonnet2"]},
    {"ime": "skrati", "naslov": "„Skrati na N sekundi”", "gdje": "8 reelova",
     "paket": [P170, P175], "naredbe": FIX / "naredbe_skrati.json", "skill": "0.99.23",
     "agenti": ["m16g_opus4", "m16g_sonnet4"]},
]

# Primjeri za kartice: (skup, agent, naredba, naslov kartice)
PRIMJERI = [
    ("novi", "m16c_opus1", "r02", "PARAFRAZA — RIJEČI NISU U SNIMCI"),
    ("novi", "m16c_sonnet1", "r25", "„ZADRŽI SAMO …”"),
    ("novi", "m16c_opus2", "r23", "PO MJESTU U VIDEU"),
    ("uzmi", "m16d_opus1", "p06", "„UZMI DRUGI POKUŠAJ”"),
    ("skrati", "m16g_sonnet4", "s03", "„SKRATI NA …”"),
]


# ============================================================================ 1) naredbe s pravim Claudeom
def model_agenta(a):
    return next(v for k, v in MODELI.items() if k in a)


def ocjene(rad):
    """→ {skup: {"radovi", "naredbe", "agenti": {agent: [rezultat po naredbi]}}} (ista ocjena kao testovi)."""
    out = {}
    for s in SKUPOVI:
        pk = [str(p) for p in s["paket"]]
        radovi = MN._radovi(pk if len(pk) > 1 else pk[0], Path(rad) / f"r_{s['ime']}")
        nar = MN._naredbe_dat(s["naredbe"])
        ag = {a: MN.ocijeni_agenta(radovi, nar, MN.ucitaj_spremljeno(FIX / f"agent_{a}.json.gz"))
              for a in s["agenti"]}
        out[s["ime"]] = {"radovi": radovi, "naredbe": nar, "agenti": ag}
    return out


def _navod(t, i):
    """Navod koji počinje na t[i] („…“ s ugniježđenim „…“, ili "…") → (tekst, kraj) ili None."""
    if t[i] == '"':
        j = t.find('"', i + 1)
        return (t[i + 1:j], j) if j > 0 else None
    dubina = 0
    for j in range(i, len(t)):
        if t[j] == "„":
            dubina += 1
        elif t[j] == "“":
            dubina -= 1
            if dubina == 0:
                return t[i + 1:j], j
    return None


def redak_odgovora(odgovori, nid):
    for ln in odgovori.splitlines():
        if re.match(rf"^[-*]\s+(\*\*|`)?{re.escape(nid)}\b", ln.strip()):
            return ln.strip()
    return None


def odgovor(odgovori, nid):
    """Claudeov odgovor Marku za naredbu `nid` iz ODGOVORI.md. Agenti ga pišu različito („- `r02/`: … — „…“",
    „- s03: … Odgovor: "…" (…)", „- r25: zadrži #29-34 (…). „…“") → tekst bez navodnika ili None."""
    ln = redak_odgovora(odgovori, nid)
    if not ln:
        return None
    k = ln.find("Odgovor:")
    if k >= 0:
        i = k + len("Odgovor:")
        while i < len(ln) and ln[i] == " ":
            i += 1
        n = _navod(ln, i) if i < len(ln) and ln[i] in "„\"" else None
        return n[0].strip() if n else None
    for m in reversed(list(re.finditer(r"(?:—|→|\.|:)\s+(„)", ln))):
        n = _navod(ln, m.start(1))
        if n and len(n[0]) > 12:
            return n[0].strip()
    return None


NAREDBE_ALATA = ("makni", "zadrzi", "dodaj", "skrati", "uzmi", "vrati", "ispravi")


def naredbe_alata(edit_prije, edit_poslije, redak=None):
    """Naredbe uredi.py koje je agent pokrenuo: kako ih je sam napisao u ODGOVORI.md (`makni --od …`), a ako ih tamo
    nema, kako ih je alat zapisao u edit.json izrezi."""
    if redak:
        pisane = [c.strip() for c in re.findall(r"`([^`]+)`", redak)]
        pisane = [re.sub(r"^(uredi\.py\s+)?(\S+/\s+)?", "", c) for c in pisane]
        pisane = [c for c in pisane if c.split(" ", 1)[0] in NAREDBE_ALATA]
        if pisane:
            return list(dict.fromkeys(pisane))
    stari = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in edit_prije.get("izrezi") or []}
    out = []
    for x in edit_poslije.get("izrezi") or []:
        if json.dumps(x, sort_keys=True, ensure_ascii=False) in stari:
            continue
        n = x.get("naredba") or ""
        if n and n not in out:
            out.append(n)
    return out


def sat(t):
    return f"{int(t // 60)}:{int(round(t % 60)):02d}" if round(t % 60) < 60 else f"{int(t // 60) + 1}:00"


def recenice_reela(rad_reel, edit_prije, edit_poslije):
    """→ (rečenice, trajanje prije, trajanje poslije). Rečenica = uzimanje iz reference (misao koju je rekao jednom
    ili pokušaj), tekst kako ga je čuo whisper (ono što Claude vidi), udio zvuka u videu prije i poslije."""
    ref = load(rad_reel / "referenca.json")
    words = load(rad_reel / "projekt" / "transcript.json").get("words") or []
    prije = mp.zadrzani_rasponi(words, edit_prije, ref["trajanje"])
    poslije = mp.zadrzani_rasponi(words, edit_poslije, ref["trajanje"])
    out = []
    for u in sorted(ref["uzimanja"], key=lambda u: u["s"]):
        idx = sorted(MN._rijeci_u_uzimanju(words, u))
        if not idx:
            continue
        out.append({"misao": u["misao"], "uloga": u["uloga"], "s": u["s"], "e": u["e"],
                    "tekst": " ".join(words[i]["w"] for i in idx),
                    "prije": MN._udio(u, prije), "poslije": MN._udio(u, poslije)})
    traje = (sum(b - a for a, b in prije), sum(b - a for a, b in poslije))
    return out, traje, ref["trajanje"]


def primjer(oc, skup, agent, nid):
    """Sve za karticu jednog primjera."""
    s = oc[skup]
    n = next(x for x in s["naredbe"] if x["id"] == nid)
    rez = next(x for x in s["agenti"][agent] if x["id"] == nid)
    sp = MN.ucitaj_spremljeno(FIX / f"agent_{agent}.json.gz")
    rad_reel = s["radovi"][n["reel"]]
    prije_edit = sp["prije"][n["reel"]]
    poslije_edit = sp["mape"][nid]
    rec, (t0, t1), puno = recenice_reela(rad_reel, prije_edit, poslije_edit)
    return {"naredba": n, "pogodjeno": rez["pogodjeno"], "razlozi": rez.get("razlozi", []), "agent": agent,
            "model": model_agenta(agent), "odgovor": odgovor(sp.get("odgovori") or "", nid),
            "alat": naredbe_alata(prije_edit, poslije_edit, redak_odgovora(sp.get("odgovori") or "", nid)), "recenice": rec, "prije_s": t0, "poslije_s": t1,
            "izvor_s": puno}


def stanje(r):
    """Rečenica: "ostaje" | "van" (ova naredba) | "vraceno" | "bilo_van" (plan.py prije: pokušaj)."""
    a, b = r["prije"] > 0.5, r["poslije"] > 0.5
    if a and b:
        return "ostaje"
    if a and not b:
        return "van"
    if not a and b:
        return "vraceno"
    return "bilo_van"


def kratko(t, n=118):
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + " …"


def html_traka(p):
    """Cijela izvorna snimka: svaka rečenica kao komadić, boja po stanju."""
    puno = p["izvor_s"]
    boje = {"ostaje": "#3d5a80", "van": "#e07a5f", "vraceno": "#4caf7a", "bilo_van": "#2a323c"}
    dijelovi = "".join(
        f"<i style='left:{r['s'] / puno * 100:.2f}%;width:{max(0.3, (r['e'] - r['s']) / puno * 100):.2f}%;"
        f"background:{boje[stanje(r)]}'></i>" for r in p["recenice"])
    return f"<div class='traka'>{dijelovi}</div>"


RIJEC_STANJA = {"ostaje": "ostaje", "van": "van", "vraceno": "vraćeno", "bilo_van": "pokušaj (plan)"}


def redci_izvatka(rec, oko=2, najvise=7, skupi=3):
    """Rečenice oko promjene → [(stanje, tekst) | ("skok", opis)]. Pokušaji koje je plan.py izbacio prikažu se samo
    kad naredba vraća neko uzimanje; dugi nizovi istog stanja skupe se u jedan redak („⋯ još 4 van")."""
    st = [stanje(r) for r in rec]
    if "vraceno" not in st:
        izbor = [i for i in range(len(rec)) if st[i] != "bilo_van"]
    else:
        izbor = list(range(len(rec)))
    prom = [k for k, i in enumerate(izbor) if st[i] in ("van", "vraceno")] or [0]
    izbor = izbor[max(0, prom[0] - oko): prom[-1] + oko + 1]
    out, k = [], 0
    while k < len(izbor):
        j = k
        while j + 1 < len(izbor) and st[izbor[j + 1]] == st[izbor[k]]:
            j += 1
        n = j - k + 1
        out.append((st[izbor[k]], rec[izbor[k]]["tekst"]))
        if n >= skupi:
            out.append(("skok", f"⋯ još {n - 1} {RIJEC_STANJA[st[izbor[k]]]}"))
        else:
            out += [(st[i], rec[i]["tekst"]) for i in izbor[k + 1: j + 1]]
        k = j + 1
    if len(out) > najvise:
        out = out[:najvise - 1] + [("skok", "⋯")]
    return out


def html_izvadak(p):
    """Rečenice oko promjene: kako ih Claude vidi u transkriptu, prekrižene one koje su otišle."""
    redci = []
    for st, t in redci_izvatka(p["recenice"]):
        if st == "skok":
            redci.append(f"<div class='r skok'>{e(t)}</div>")
            continue
        oznaka = {"ostaje": "", "van": "<b>van</b>", "vraceno": "<b>vraćeno</b>", "bilo_van": "<b>pokušaj</b>"}[st]
        redci.append(f"<div class='r {st}'>{oznaka}<span>{e(kratko(t, 135))}</span></div>")
    return "<div class='izv'>" + "".join(redci) + "</div>"


def kartica_primjera(p, naslov, broj, ukupno):
    n = p["naredba"]
    alat = "\n".join("uredi.py " + kratko(x, 92) for x in p["alat"][:4]) or "(bez promjene)"
    ok = ("<span class='da'>✓ pogođeno</span>" if p["pogodjeno"] else
          f"<span class='ne'>✗ {e(', '.join(p['razlozi']))}</span>")
    odg = e(p["odgovor"] or "")
    return M4.kartica(
        f"PRIMJER {broj} / {ukupno} · {naslov}",
        extra=(f"<div class='pr'><div class='lijevo'>"
               f"<div class='tko'>TI KAŽEŠ</div><div class='bubble'>{e(n['tekst'])}</div>"
               f"<div class='tko'>{e(p['model'])} · ALAT</div><div class='mono'>{e(alat)}</div>"
               f"<div class='tko'>{e(p['model'])} · ODGOVOR TEBI</div><div class='odgovor'>„{odg}“</div>"
               f"</div><div class='desno'>"
               f"<div class='tko'>TRANSKRIPT (ŠTO CLAUDE VIDI) · {sat(p['prije_s'])} → {sat(p['poslije_s'])}</div>"
               f"{html_izvadak(p)}{html_traka(p)}"
               f"<div class='leg'><i style='background:#3d5a80'></i>ostaje <i style='background:#e07a5f'></i>van "
               f"<i style='background:#4caf7a'></i>vraćeno <i style='background:#2a323c'></i>pokušaj (plan) "
               f"· ocjena po zvuku: {ok}</div>"
               f"</div></div>"), top=TOP)


def zbroj(oc):
    """→ [(skup, [(agent, pogođeno, ukupno)])], ukupno pogođeno, ukupno naredbi."""
    redci, sve_p, sve_n = [], 0, 0
    for s in SKUPOVI:
        ag = oc[s["ime"]]["agenti"]
        r = [(a, sum(1 for x in v if x["pogodjeno"]), len(v)) for a, v in ag.items()]
        sve_p += sum(x[1] for x in r)
        sve_n += sum(x[2] for x in r)
        redci.append((s, r))
    return redci, sve_p, sve_n


def html_tablica(oc):
    redci, p, n = zbroj(oc)
    h = ["<div class='tab'><div class='th'><div>NAREDBE</div><div>OPUS 5.5</div><div>SONNET 5.5</div>"
         "<div>SKILL</div></div>"]
    for s, r in redci:
        def celije(model):
            return " ".join(f"<b class='{'pun' if a == b else ''}'>{a}/{b}</b>" for ag, a, b in r if model in ag)
        h.append(f"<div class='tr'><div>{e(s['naslov'])}<small>{e(s['gdje'])} · "
                 f"{len(oc[s['ime']]['naredbe'])} naredbi</small></div><div>{celije('opus')}</div>"
                 f"<div>{celije('sonnet')}</div><div class='sk'>{s['skill']}</div></div>")
    h.append("</div>")
    return "".join(h), p, n


def promasaji(oc):
    """Naredbe koje je neki agent promašio → [(id, tekst, koliko agenata)]."""
    out = {}
    for s in SKUPOVI:
        for a, v in oc[s["ime"]]["agenti"].items():
            for x in v:
                if not x["pogodjeno"]:
                    out.setdefault(x["id"], [x["tekst"], 0])[1] += 1
    return sorted(((k, t, c) for k, (t, c) in out.items()), key=lambda x: (-x[2], x[0]))


# ============================================================================ 2) smijeh kroz pravi lanac
SR = 22050
# (rečenica, stanka iza u s); "SMIJEH" = smijeh ekipe iza kamere iza prethodne rečenice
REEL = [
    ("Tri savjeta za klimu prije ljeta.", 0.45),
    ("Prvi: očisti filter svaka dva tjedna.", 0.5),
    ("Znaš zašto klima nikad ne laže?", 0.35),
    ("Jer uvijek kaže hladnu istinu.", 0.1),
    ("SMIJEH", 0.9),
    ("Drugi: ne spuštaj ispod dvadeset i četiri stupnja.", 0.45),
    ("Treći: servis jednom godišnje. Vidimo se!", 0.6),
]
SMIJEH_S = 2.6


def espeak(tekst, args):
    r = subprocess.run(["espeak-ng", *args, "--stdout", tekst], capture_output=True, check=True)
    with wave.open(io.BytesIO(r.stdout)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768
    if sr != SR:
        n = int(len(x) * SR / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x


def obrezi(x, prag=0.015):
    i = np.flatnonzero(np.abs(x) > prag)
    return x[max(0, i[0] - 40): i[-1] + 40] if len(i) else x[:0]


def smijeh_zvuk(trajanje=SMIJEH_S, sjeme=3, glasova=4):
    """Nekoliko glasova „ha-ha-ha" s pomakom + dah u naletima — CED-small ga čuje kao smijeh (sigurnost ~0,3)."""
    rng = np.random.default_rng(sjeme)
    out = np.zeros(int(trajanje * SR))
    for k in range(glasova):
        v = ["en+f3", "en+m3", "en+f2", "en+m1"][k % 4]
        x = obrezi(espeak(" ".join(["ha"] * int(rng.integers(10, 14))),
                          ["-v", v, "-s", str(int(rng.integers(240, 300))), "-p", str(int(rng.integers(60, 95))),
                           "-g", "0"]))
        o = int(rng.uniform(0, 0.35) * SR)
        x = x[:len(out) - o]
        out[o:o + len(x)] += x * np.linspace(1, 0.45, len(x)) * rng.uniform(0.55, 0.9)
    t = np.arange(len(out)) / SR
    out += rng.standard_normal(len(out)) * 0.03 * (np.sin(2 * np.pi * 4.5 * t) > 0.3)
    return out * 0.55


def reel_zvuk():
    """→ (zvuk, riječi s točnim vremenima, (od, do) smijeha). Svaka riječ sintetizirana zasebno, pa se zna gdje je."""
    dijelovi, words, t = [np.zeros(int(0.4 * SR))], [], 0.4
    smijeh = None
    for txt, stanka in REEL:
        if txt == "SMIJEH":
            x = smijeh_zvuk()
            smijeh = (round(t, 3), round(t + len(x) / SR, 3))
            dijelovi.append(x)
            t += len(x) / SR
        else:
            for tok in txt.split():
                x = obrezi(espeak(tok, ["-v", "hr", "-s", "165", "-p", "42"]))
                words.append({"w": tok, "s": round(t, 3), "e": round(t + len(x) / SR, 3), "p": 0.97})
                dijelovi.append(x * 0.8)
                t += len(x) / SR
                g = np.zeros(int(0.07 * SR))
                dijelovi.append(g)
                t += len(g) / SR
        g = np.zeros(int(stanka * SR))
        dijelovi.append(g)
        t += len(g) / SR
    dijelovi.append(np.zeros(int(0.5 * SR)))
    x = np.concatenate(dijelovi)
    return x / max(1e-9, np.abs(x).max()) * 0.75, words, smijeh


def zapisi_wav(path, x, sr=SR):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def py(skripta, *args, cwd=None):
    r = subprocess.run([sys.executable, str(SCRIPTS / skripta), *map(str, args)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(f"{skripta} {args}:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def snimka_smijeha(rad):
    """Sirova snimka 9:16: valni oblik vlastitog zvuka i vrijeme IZVORNE snimke (da se u reelu vidi što je ostalo)."""
    rad = Path(rad)
    x, words, smijeh = reel_zvuk()
    zapisi_wav(rad / "zvuk.wav", x)
    trajanje = len(x) / SR
    klipovi = rad / "klipovi"
    klipovi.mkdir(exist_ok=True)
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    (rad / "tc.txt").write_text("izvorna snimka  %{pts:hms}", encoding="utf-8")
    (rad / "nat.txt").write_text("SF KLIMA · SAVJETI", encoding="utf-8")
    fc = (f"color=c=0x1d2b3a:s=720x1280:r=30:d={trajanje:.3f}[bg];"
          f"[1:a]aformat=channel_layouts=mono,showwaves=s=720x360:mode=cline:rate=30:colors=orange:scale=sqrt[w];"
          f"[bg][w]overlay=0:520,drawtext=fontfile=f.ttf:textfile=nat.txt:x=(w-tw)/2:y=150:fontsize=46:"
          f"fontcolor=white,drawtext=fontfile=f.ttf:textfile=tc.txt:x=(w-tw)/2:y=250:fontsize=34:"
          f"fontcolor=0xf4a259[v]")
    ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-i", "zvuk.wav", "-filter_complex", fc,
       "-map", "[v]", "-map", "1:a", "-t", f"{trajanje:.3f}", "-c:v", "libx264", "-preset", "veryfast",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", klipovi / "reel_smijeh.mp4", cwd=rad)
    return words, smijeh, trajanje


def lanac_smijeha(rad):
    """Pravi lanac → {"proj", "smijeh" (stvarni), "zvukovi" (analiza.json), "staro", "novo" (gotovi videi)…}."""
    rad = Path(rad)
    words, smijeh, trajanje = snimka_smijeha(rad)
    proj = rad / "projekt"
    py("prepare.py", rad / "klipovi", "--out", proj)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "espeak (demo, vremena poznata)",
                                                      "words": words}, ensure_ascii=False), encoding="utf-8")
    py("analyze.py", proj, "--bez-slike")
    an = load(proj / "analiza.json")
    zv = [z for z in an.get("zvukovi") or [] if z["vrsta"] == "smijeh"]
    py("plan.py", proj, "--stil", "suncani")
    edit = load(proj / "edit.json")
    # „prije M16.3c" (0.99.25): render bez smijeha u edit.json — pauza iza poante reže se kao svaka druga
    M2.save(proj / "edit.json", dict(edit, smijeh=[]))
    py("render.py", proj, "--izlaz", "staro.mp4")
    M2.save(proj / "edit.json", edit)
    py("render.py", proj, "--izlaz", "novo.mp4")
    txt = (proj / "analiza.txt").read_text(encoding="utf-8")
    linije = [ln for ln in txt.splitlines() if "mijeh" in ln]
    return {"proj": proj, "words": words, "smijeh": smijeh, "trajanje": trajanje, "zvukovi": zv,
            "edit_smijeh": edit.get("smijeh"), "staro": proj / "staro.mp4", "novo": proj / "novo.mp4",
            "staro_s": M2.dur(proj / "staro.mp4"), "novo_s": M2.dur(proj / "novo.mp4"), "analiza_txt": linije}


def valni_oblik(video, out):
    ff("-i", Path(video).resolve(), "-filter_complex", "aformat=channel_layouts=mono,showwavespic=s=1100x120:colors=0xf4a259",
       "-frames:v", "1", Path(out).resolve())
    return out


# ============================================================================ kartice i video
CSS16 = """
.pr{display:grid;grid-template-columns:1fr 1.08fr;gap:30px;margin-top:-4px}
.lijevo,.desno{display:flex;flex-direction:column;gap:9px}
.pr .bubble{font-size:28px;padding:14px 20px;align-self:flex-start}
.pr .mono{font-size:16.5px;white-space:pre-wrap;padding:10px 14px}
.odgovor{font-size:20px;line-height:1.38;color:#e9eef3;background:#0b0f14;border-left:5px solid #4caf7a;
 border-radius:10px;padding:11px 16px}
.tko{font-size:15px;letter-spacing:.08em;color:#9fb0bf;font-weight:800}
.izv{display:flex;flex-direction:column;gap:5px}
.izv .r{font-size:16px;line-height:1.3;color:#e9eef3;background:#0b0f14;border-radius:8px;padding:6px 11px;
 display:flex;gap:9px;align-items:baseline}
.izv .r b{font-size:13px;letter-spacing:.06em;text-transform:uppercase;border-radius:5px;padding:1px 6px;
 white-space:nowrap}
.izv .van span{text-decoration:line-through;color:#e9a08d}.izv .van b{background:#e07a5f;color:#fff}
.izv .vraceno{border-left:4px solid #4caf7a}.izv .vraceno b{background:#4caf7a;color:#fff}
.izv .bilo_van{opacity:.5}.izv .bilo_van span{text-decoration:line-through}.izv .bilo_van b{background:#2a323c}
.izv .skok{background:none;color:#7f8c99;justify-content:center;padding:0}
.traka{position:relative;height:20px;background:#0b0f14;border-radius:5px;margin-top:6px}
.traka i{position:absolute;top:2px;bottom:2px;border-radius:2px}
.leg{font-size:15px;color:#9fb0bf;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.leg i{display:inline-block;width:14px;height:14px;border-radius:3px;margin-left:8px}
.da{color:#4caf7a;font-weight:900}.ne{color:#e07a5f;font-weight:900}
.tab{display:flex;flex-direction:column;gap:6px}
.th,.tr{display:grid;grid-template-columns:1.5fr 1fr 1fr .45fr;gap:14px;align-items:center}
.th{font-size:15px;letter-spacing:.08em;color:#9fb0bf;font-weight:800}
.tr{background:#0b0f14;border-radius:10px;padding:9px 14px;font-size:21px;color:#e9eef3}
.tr small{display:block;font-size:15px;color:#9fb0bf}
.tr b{font-size:24px;margin-right:12px;color:#f4a259}.tr b.pun{color:#4caf7a}
.tr .sk{font-size:16px;color:#9fb0bf}
.vel{font-size:64px;font-weight:900;color:#4caf7a;line-height:1}
.dva2{display:grid;grid-template-columns:1fr 1fr;gap:26px}
.kut{background:#0b0f14;border-radius:12px;padding:12px 16px;font-size:19px;line-height:1.4;color:#e9eef3}
.kut b{color:#f4a259}
.val{display:flex;align-items:center;gap:12px;font-size:17px;color:#9fb0bf}
.val span{width:90px}
.val img{height:70px;width:1000px;background:#0b0f14;border-radius:8px}
"""


def broj(x, dec=0):
    s = f"{x:.{dec}f}".replace(".", ",").replace("-", "−")
    return "0" if s in ("−0", "−0,0") else s


def kartice(oc, prim, sm, rad):
    tab, p, n = html_tablica(oc)
    agenata = sum(len(s["agenti"]) for s in SKUPOVI)
    prom = promasaji(oc)
    k = [M4.kartica("NAREDBE TVOJIM RIJEČIMA, IZMJERENO S PRAVIM CLAUDEOM",
                    "Kažeš što želiš, Claude nađe pravi dio",
                    [f"Do sada je alat bio mjeren sam, s „savršenim čitateljem” koji zna cilj. U M16 su naredbe "
                     f"<b>tvojim riječima</b> („izreži dio o prapovijesnom grabežljivcu iz mora”, „skrati na 1:20, "
                     f"Finsku ostavi”) izvršavali <b>zasebni Claude agenti</b> (Opus 5.5 i Sonnet 5.5) — vidjeli su samo "
                     f"skill i projekt, kao kod tebe — na reelovima pravog hrvatskog govora.",
                     f"<b>{p} od {n}</b> naredbi pogodilo je pravi dio ({broj(100 * p / n)} %, cilj 90 %). "
                     f"Sve što slijedi su njihovi <b>stvarni</b> odgovori i rezovi; ocjena je po zvuku."],
                    top=TOP)]
    for i, (pp, (_, _, _, naslov)) in enumerate(zip(prim, PRIMJERI), 1):
        k.append(kartica_primjera(pp, naslov, i, len(prim)))
    dvos = {x["id"]: x.get("dvosmisleno") for v in oc.values() for x in v["naredbe"]}
    prvi = prom[0] if prom else None
    prom_txt = (f" Najčešći: <i>{e(prvi[1])}</i> ({prvi[2]} agenta)"
                + (" — dvosmislena naredba: misao su dvije rečenice, a agent je maknuo samo citiranu."
                   if dvos.get(prvi[0]) else ".") if prvi else "")
    k.append(M4.kartica("SVE IZMJERENO", extra=(
        f"<div class='dva2' style='grid-template-columns:1fr 250px;align-items:center'>{tab}"
        f"<div><div class='vel'>{broj(100 * p / n)} %</div><p style='font-size:20px'>{p} / {n} naredbi, "
        f"{agenata} pokretanja agenata</p></div></div>"
        f"<p style='font-size:18px;margin-top:4px'>{n - p} promašaja na {len(prom)} naredbi.{prom_txt} "
        f"Agenti su usput našli i greške u alatu (riječ na rubu "
        f"reza, drugo čitanje titla, prerezane rečenice u „skrati”) — popravljene u 0.99.15–0.99.23.</p>"), top=TOP))
    # smijeh
    z = sm["zvukovi"][0] if sm["zvukovi"] else None
    nadjen = (f"od {broj(z['od'], 1)} do {broj(z['do'], 1)} s, sigurnost {broj(z['sigurnost'], 2)}"
              if z else "nije nađen")
    an = "\n".join(x.strip() for x in sm["analiza_txt"][:4]) or "(nema)"
    k.append(M4.kartica("SMIJEH IZ ZVUKA", "Smijeh iza poante ostaje u videu", [
        "Whisper smijeh ne zapisuje, a baš je on znak da je nešto bilo smiješno. Shofe ga sada čuje "
        "(model oznaka zvuka CED-small) i upiše u kartu videa: Claude zna da je rečenica prije smijeha poanta.",
        "Prije je montaža smijeh iza poante rezala kao pauzu. Sljedeća dva videa su isti reel kroz pravi lanac "
        f"(espeak glas, smijeh „ekipe” sintetski): smijeh je stvarno {broj(sm['smijeh'][0], 1)}–"
        f"{broj(sm['smijeh'][1], 1)} s, Shofe ga je našao {nadjen}."],
        extra=(f"<div class='tko'>KARTA VIDEA (analiza.txt) — ŠTO CLAUDE VIDI</div>"
               f"<div class='mono' style='font-size:17px;white-space:pre-wrap'>{e(an)}</div>"),
        top=TOP))
    k.append(M4.kartica("SMIJEH NA PRAVIM SNIMKAMA", extra=(
        "<div class='dva2'><div class='kut'><b>8 pravih sastanaka</b> (AMI, 3 h, 150 važnih smijeha, ručno označeni):"
        "<br>• nađeno <b>69 %</b> važnih smijeha (≥ 2 ljudi ili ≥ 1,5 s)<br>• <b>88 %</b> nađenog je stvarno smijeh"
        "<br>• iza poante u montaži ostaje <b>59 %</b> (prije 0 %), tišine viška 0,2 s</div>"
        "<div class='kut'><b>30 min hrvatskog govora bez smijeha</b>, čisto i u buci auta (5 dB):<br>• "
        "<b>0</b> lažnih smijeha<br><br>Tihi smijeh preko govora model često ne čuje — ako u karti nema smijeha, "
        "to ne znači da nije smiješno.</div></div>"
        f"<div class='tko' style='margin-top:4px'>OVAJ DEMO — ZVUK GOTOVOG REELA</div>"
        f"<div class='val'><span>prije {sat(sm['staro_s'])}</span><img src='{sm['val_staro'].resolve().as_uri()}'></div>"
        f"<div class='val'><span>sada {sat(sm['novo_s'])}</span><img src='{sm['val_novo'].resolve().as_uri()}'></div>"
        f"<p style='font-size:18px'>Sada je {broj(sm['novo_s'] - sm['staro_s'], 1)} s dulji: gusti blok na sredini je "
        f"smijeh iza „…hladnu istinu.”; tišina iza smijeha i dalje se reže.</p>"),
        top=TOP))
    k.append(M4.kartica("PROBAJ NA SVOM REELU", "Reci Claudeu svojim riječima", [
        "Na laptopu, na reelu ili epizodi koju si već napravio sa Shofeom: 3–5 naredbi kako bi ih inače rekao — "
        "<b>„izbaci dio o cijeni”, „ostavi samo ono o servisu”, „skrati na 45 sekundi”, „uzmi prvi pokušaj "
        "uvoda”</b>. Svaka je nova verzija; „vrati kako je bilo” uvijek radi.",
        "U issueu „Pregled M16” napiši koje su promašile (naredba + što je Claude napravio). I ako imaš snimku "
        "sa smijehom (podcast u autu): je li smijeh iza vica ostao u montaži i u isječcima?"], top=TOP))
    d = rad / "kartice"
    d.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    return M2.snimi_kartice(land, d, size=(EW, EH), extra_css=M4.CSS4 + CSS16)


def natpis(rad, ime, tekst):
    tf = M4.tekst_datoteka(rad, ime, tekst)
    return (f"drawtext=fontfile=f.ttf:textfile={tf}:x=24:y=h-60:fontsize=26:fontcolor=white:"
            f"box=1:boxcolor=black@0.65:boxborderw=12")


def dio_reela(src, tekst, rad, ime):
    """Cijeli uspravni reel na sredini vodoravnog kadra, s natpisom."""
    def f(out):
        d = M2.dur(src)
        vf = (f"scale=-2:{EH},pad={EW}:{EH}:(ow-iw)/2:0:color=0x11161d,{natpis(rad, ime + '.txt', tekst)},"
              f"fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25")
        ff("-i", Path(src).resolve(), "-vf", vf, "-af", f"afade=in:d=0.05,afade=out:st={d - 0.2:.3f}:d=0.2",
           *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def napravi_demo(oc, sm, rad):
    shutil.copy(FONTS / "Montserrat-ExtraBold.ttf", rad / "f.ttf")
    prim = [primjer(oc, s, a, n) for s, a, n, _ in PRIMJERI]
    png = kartice(oc, prim, sm, rad)
    # slika: tablica rezultata ispod prvog primjera
    ff("-i", png[len(prim) + 1].resolve(), "-i", png[1].resolve(), "-filter_complex", "vstack=inputs=2",
       (DEMO / "M16_naredbe.png").resolve())
    plan = [("k", png[0], 10.0)] + [("k", png[i], 13.0) for i in range(1, len(prim) + 1)]
    j = len(prim) + 1
    plan += [("k", png[j], 12.0), ("k", png[j + 1], 13.0),
             ("f", dio_reela(sm["staro"], "PRIJE (0.99.25): smijeh iza poante izrezan kao pauza", rad, "staro")),
             ("f", dio_reela(sm["novo"], "SADA (0.99.27): smijeh ostaje, tišina iza njega ne", rad, "novo")),
             ("k", png[j + 2], 12.0), ("k", png[j + 3], 11.0)]
    M4.slozi(plan, DEMO / "M16_naredbe.mp4", rad, (EW, EH))
    return prim


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m16_"))
    rad.mkdir(parents=True, exist_ok=True)
    oc = ocjene(rad / "naredbe")
    sm_rad = rad / "smijeh"
    sm_rad.mkdir(exist_ok=True)
    spremljeno = sm_rad / "lanac.json"
    if a.radna and spremljeno.exists():          # ponovno slaganje kartica u istoj radnoj mapi
        sm = load(spremljeno)
        for k in ("proj", "staro", "novo"):
            sm[k] = Path(sm[k])
    else:
        sm = lanac_smijeha(sm_rad)
        spremljeno.write_text(json.dumps(sm, ensure_ascii=False, default=str), encoding="utf-8")
    sm["val_staro"] = valni_oblik(sm["staro"], sm_rad / "val_staro.png")
    sm["val_novo"] = valni_oblik(sm["novo"], sm_rad / "val_novo.png")
    DEMO.mkdir(exist_ok=True)
    napravi_demo(oc, sm, rad)
    redci, p, n = zbroj(oc)
    sazetak = {"pogodjeno": p, "naredbi": n,
               "skupovi": {s["ime"]: {a: [x, y] for a, x, y in r} for s, r in redci},
               "smijeh": {k: v for k, v in sm.items() if k not in ("proj", "staro", "novo", "words", "val_staro", "val_novo")}}
    (rad / "demo_m16.json").write_text(json.dumps(sazetak, ensure_ascii=False, indent=1, default=str),
                                       encoding="utf-8")
    print(json.dumps(sazetak, ensure_ascii=False, indent=1, default=str))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
