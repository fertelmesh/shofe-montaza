"""Demo za pregled prekretnice M25 (prvi reel na svježem Windowsu) → demo/.

  python tests/make_demo_m25.py                 sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m25.py --radna MAPA    radna mapa ostaje (za provjeru)
  python tests/make_demo_m25.py podaci          brojke (vremena koraka, krive riječi prije / nakon Claudea)
  python tests/make_demo_m25.py uvoz LOG_REEL LOG_SAZETAK    logovi prvo_pokretanje.yml → tests/fixtures/demo_m25/

Reel u demu je izlaz proizvoda, ne montaža demoa: `prvo_pokretanje.yml` na windows-latest s praznom predmemorijom
pokrene INSTALIRAJ.bat, pa naredbe iz SKILL.md iz instalirane kopije; `reel_v2.mp4` (umanjen na 540×960) ispiše u log.
- snimka: 60 s govora iz FLEURS hr test (Google, CC BY 4.0) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB; vozač je
  nacrtan (`prvo_pokretanje.nacrtaj_auto`), jer prave Markove snimke nemamo.
- Claudeov korak 7 (hook, naglasi, ispravci) napisan je iz transkripta ranijeg pokretanja, bez reference
  (`tests/fixtures/demo_m25/claude.json`); u CI-ju nema Claudea pa ga `claude_uredi` samo upiše.
- krive riječi: jednakovrijedni zapis prema doslovnoj referenci (`mjerenje_ispravka.jednakovrijedno`).
- vremena su s GitHubova računala (4 jezgre, vrlo brz internet), ne s Markova laptopa — to na karticama i piše.
"""
import argparse
import difflib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shofe-montaza" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import make_demo_m20 as M20  # noqa: E402
import prvo_pokretanje as PP  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m25"
TOP = "PREGLED M25 · SHOFE NA TVOM LAPTOPU"
REDAK = "irm https://raw.githubusercontent.com/fertelmesh/shofe-montaza/main/instaliraj.ps1 | iex"
RX, RW = 792, 405                 # reel desno: 405×720
KORACI = [("tekst iz govora", ("transkripcija",)), ("karta videa", ("analiza",)),
          ("montaža (video)", ("render",)), ("ostalo", ("doctor", "priprema", "plan", "efekti", "efekti primijeni", "kadrovi"))]
broj = M20.broj


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def uvoz(log_reel, log_sazetak):
    tekst = Path(log_reel).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in PP.DEMO_OZNAKE.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema reela ili podataka demoa")
    FIX.mkdir(parents=True, exist_ok=True)
    for k in ("reel", "sirovo"):
        (FIX / f"{k}.mp4").write_bytes(b[k])
    (FIX / "info.json").write_text(json.dumps(json.loads(b["info"].decode("utf-8")), ensure_ascii=False, indent=1) + "\n",
                                   encoding="utf-8")
    rez = PP.uvoz(log_sazetak)
    (FIX / "rezultat.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [r["scenarij"] for r in rez]


# ============================================================================ podaci
def krivih(odsjecci, recenice):
    """(krivih riječi, popis [izgovoreno, u titlu]) — zadržani odsječci prema doslovnoj referenci."""
    import mjerenje_ispravka as I
    ref = I.jednakovrijedno(" ".join(r[2] for r in recenice))
    hyp = I.jednakovrijedno(" ".join(o["tekst"] for o in odsjecci if o.get("zadrzi", True)))
    n, popis = 0, []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes():
        if op != "equal":
            n += max(a2 - a1, b2 - b1)
            popis.append([" ".join(ref[a1:a2]), " ".join(hyp[b1:b2])])
    return n, popis


def podaci():
    info, rez = load(FIX / "info.json"), {r["scenarij"]: r for r in load(FIX / "rezultat.json")}
    kor = {k["korak"]: k for k in rez["reel"]["koraci"]}
    d = {"shofe": rez["reel"]["shofe"], "radi": {s: not PP.greske(r) for s, r in rez.items()},
         "instalacija_s": kor["instalacija"]["s"], "reel": {}}
    for ime, od in (("prvi", ""), ("drugi", "2. put: ")):
        d["reel"][ime] = {n: round(sum(kor[od + k]["s"] for k in ks), 1) for n, ks in KORACI}
        d["reel"][ime]["ukupno"] = round(sum(d["reel"][ime].values()), 1)
    d["skinuto_gb"] = round(PP.zbroj(rez["reel"], bez=("instalacija",))[1] / 1000, 2)
    # govor koji je u snimci cijeli (zadnja rečenica reference zna biti odrezana na 60 s)
    rec = [r for r in info["recenice"] if r[1] <= PP.REEL_S + 0.3]
    kraj = max(r[1] for r in rec) + 0.3
    cijeli = lambda ods: [o for o in ods if (o["od"] + o["do"]) / 2 <= kraj]  # noqa: E731
    d["prije"], d["prije_popis"] = krivih(cijeli(info["prije"]), rec)
    d["poslije"], d["poslije_popis"] = krivih(cijeli(info["odsjecci"]), rec)
    d["claude"], d["hook"] = info["claude"], info["hook"]
    return d


# ============================================================================ kartice
CSS25 = """
.red25{font-family:'DejaVu Sans Mono',Consolas,monospace;font-size:20px;background:#0b0f14;border:2px solid #f4a259;
border-radius:12px;padding:16px 18px;color:#fff;white-space:nowrap}
.t25{display:flex;flex-direction:column;gap:6px;width:640px}
.t25 div{display:grid;grid-template-columns:1fr 130px 130px;background:#0b0f14;border-radius:8px;padding:8px 16px;
font-size:22px}.t25 span+span{text-align:right}.t25 .h{background:none;font-size:15px;color:#9fb0bf;font-weight:800;
padding:0 16px}.t25 .z{font-weight:900;color:#4caf7a}
body:has(.uz) p,body:has(.uz) h1,body:has(.uz) .kut{max-width:680px}
body:has(.uz) h1{font-size:44px}
.isp{display:flex;flex-direction:column;gap:5px;width:660px;font-size:19px}
.isp div{background:#0b0f14;border-radius:8px;padding:6px 14px}.isp s{color:#ff6b5b;text-decoration:none}
.isp b{color:#4caf7a}
.mb{display:inline-block;background:#f4a259;color:#1b1206;font-size:32px;font-weight:800;padding:12px 24px;
border-radius:24px 24px 24px 6px}
"""


def _min(s):
    s = int(round(s))                # prvo zaokruži: 179,5 s je 3 min, ne „2 min 60 s”
    return f"{s} s" if s < 60 else f"{s // 60} min" + (f" {s % 60} s" if s % 60 else "")


def _rijeci(n):
    return f"{n} {M20.mnozina(n, 'kriva riječ', 'krive riječi', 'krivih riječi')}"


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e, p, q = M2.e, d["reel"]["prvi"], d["reel"]["drugi"]
    ostalo = ", ".join(f"{h} → {r}" for r, h in d["poslije_popis"] if r and h)
    k = [
        M4.kartica("M25 · PRVA INSTALACIJA", "Od jednog retka do gotovog reela", [
            "Shofe je pokrenut na <b>Windowsu koji ga nikad nije vidio</b>: bez modela i bez Shofeovih paketa.",
            "1. Zalijepiš jedan redak u PowerShell.", "2. Napišeš Claudeu „montiraj ovo”.", "3. Pogledaš reel.",
            "Slijedi reel koji je pritom nastao, cijeli i sa zvukom."], top=TOP),
        M4.kartica("KORAK 1 · INSTALACIJA (I NADOGRADNJA)", "Jedan redak u Windows PowerShell", [
            "Start → upiši <b>PowerShell</b> → zalijepi → Enter:"], extra=(
            f"<div class='red25'>{e(REDAK)}</div>"
            f"<p>Kad piše zeleno <b style='color:#4caf7a'>„Gotovo”</b>, zatvori i ponovno otvori Claude desktop.</p>"
            f"<div class='kut'>Ovdje je instalacija trajala <b>{_min(d['instalacija_s'])}</b> (vrlo brz internet). Piše li "
            "„Windows ga ne pušta (Smart App Control)”, ne isključuj ništa napamet: javi mi u issueu.</div>"), top=TOP),
        M4.kartica("KORAK 2 · U CLAUDEU: CODE → MAPA S KLIPOM", extra=(
            "<div><span class='mb'>montiraj ovo</span></div><div class='t25'><div class='h'><span>SNIMKA 60 S, VRIJEME SHOFEA</span><span>PRVI REEL</span><span>DRUGI REEL"
            "</span></div>"
            + "".join(f"<div><span>{e(n)}</span><span>{_min(p[n])}</span><span>{_min(q[n])}</span></div>" for n, _ in KORACI)
            + f"<div class='z'><span>ukupno</span><span>{_min(p['ukupno'])}</span><span>{_min(q['ukupno'])}</span></div></div>"
            f"<div class='kut'>Prvi put skine <b>{broj(d['skinuto_gb'], 2)} GB</b> — na 50 Mbit/s oko 5 min, samo jednom. "
            "Vremena su s GitHubova računala (4 jezgre), a Claudeovo čitanje nije uračunato. Koliko treba tvom laptopu, "
            "ne znam — javi mi.</div>"), top=TOP),
        '<i class="uz"></i>' + M4.kartica("SIROVA SNIMKA", "60 s govora u autu", [
            "Pravi hrvatski govor i prava buka auta. Vozač je nacrtan, jer tvoju snimku još nemam."], top=TOP),
        '<i class="uz"></i>' + M4.kartica("GOTOV REEL · NASTAO NA WINDOWSU", "Ovo je Shofe vratio", extra=(
            f"<div class='kut'>Titl prije Claudea: <b>{_rijeci(d['prije'])}</b>. Nakon Claudeova ispravka: "
            f"<b>{d['poslije']}</b>. Ispravio je iz smisla, bez uvida u točan tekst:</div>"
            "<div class='isp'>" + "".join(f"<div><s>{e(a)}</s> → <b>{e(b)}</b></div>" for a, b in d["claude"]["ispravljeno"])
            + f"</div><div class='kut' style='font-size:17px'>Nije vidio: {e(ostalo)}.</div>"), top=TOP),
        M4.kartica("ŠTO MI JAVI", "Tri odgovora, jedan reel iz auta", [
            "1. Je li instalacija završila <b>zeleno</b>? Ako nije, slika prozora je dovoljna.",
            "2. <b>Koliko je trajao</b> reel i koji laptop imaš? (Claudeu: „koliko brzo Shofe radi na mom laptopu?”)",
            "3. <b>Koliko riječi titla</b> si morao ispraviti, i što bi u videu promijenio?",
            "Taj jedan reel odgovara i na većinu starih pregleda. Popis po važnosti je u issueu „Pregled M25”."], top=TOP)]
    dk = rad / "kartice"
    dk.mkdir(exist_ok=True)
    css = M4.CSS4 + M20.CSS20 % {"x": M20.LX, "w": M20.LW, "r": M20.RED} + CSS25
    return M2.snimi_kartice(['<i class="land"></i>' + x for x in k], dk, size=(M4.EW, M4.EH), extra_css=css)


def uz_karticu(png, video, out, do=None):
    """Kartica lijevo, uspravni video desno (cijela visina), zvuk videa."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    D = min(do or 1e9, M2.dur(video))
    M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(png).resolve(), "-i", Path(video).resolve(),
          "-filter_complex", f"[0:v]scale={M4.EW}:{M4.EH}[bg];[1:v]scale={RW}:{M4.EH},fps=30[r];"
          f"[bg][r]overlay=x={RX}:y=0:eof_action=repeat[v]", "-map", "[v]", "-map", "1:a",
          "-af", f"afade=in:d=0.1,afade=out:st={D - 0.25:.3f}:d=0.25", "-t", f"{D:.3f}", *M4.ENC4, Path(out).resolve())


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or podaci()
    png = kartice(rad, d)
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    reel, sirovo = FIX / "reel.mp4", FIX / "sirovo.mp4"
    plan = [("k", png[0], 11.0), ("k", png[1], 13.0), ("k", png[2], 14.0),
            ("f", lambda out: uz_karticu(png[3], sirovo, out, 7.0)), ("f", lambda out: uz_karticu(png[4], reel, out)),
            ("k", png[5], 15.0)]
    M4.slozi(plan, DEMO / "M25_prvi_reel.mp4", rad, (M4.EW, M4.EH))
    kadar = rad / "kadar.mp4"
    uz_karticu(png[4], reel, kadar, 12.0)
    M2.ff("-ss", "10.5", "-i", kadar.resolve(), "-frames:v", "1", (rad / "kadar.png").resolve())
    M2.ff("-i", Path(png[2]).resolve(), "-i", (rad / "kadar.png").resolve(), "-filter_complex", "vstack=inputs=2",
          "-frames:v", "1", (DEMO / "M25_prvi_reel.png").resolve())
    return d


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["uvoz"]:
        print(uvoz(*sys.argv[2:4]))
        return
    if sys.argv[1:2] == ["podaci"]:
        print(json.dumps(podaci(), ensure_ascii=False, indent=1))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m25_"))
    rad.mkdir(parents=True, exist_ok=True)
    try:
        napravi_demo(rad)
    finally:
        if not a.radna:
            shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
