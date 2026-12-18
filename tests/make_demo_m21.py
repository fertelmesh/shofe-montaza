"""Demo za pregled prekretnice M21 (titl iz auta: čišćenje buke prije prepoznavanja, treći slušatelj isproban,
zadnji pokušaji u buci) → demo/.

  python tests/make_demo_m21.py                  sve (~1 min; bez interneta, bez modela, bez Claudea)
  python tests/make_demo_m21.py --radna MAPA     radna mapa ostaje (za provjeru)
  python tests/make_demo_m21.py podaci           brojke i obojene riječi isječka (bez videa)
  python tests/make_demo_m21.py zvuk REEL --izlaz MAPA [--od 14 --do 88]    (CI, demo_m21.yml) → log
  python tests/make_demo_m21.py uvoz LOG                                     log posla → tests/fixtures/demo_m21/

Sve u demu je PRAVI govor i PRAVI rezultat alata, već spremljen u repozitoriju — demo ništa ne izmišlja:
- zvuk: reel 1 iz `pokusaji.yml` (FLEURS hr test, CC BY 4.0, `make_pokusaji.py reel --reelova 4 --minuta 3
  --sjeme 11`) s bukom auta DEMAND TCAR (CC BY 4.0) na 10 dB u govornom pojasu (`make_buka_auta.py napravi`) — isti
  zvuk kao runovi 49920462302 (M20.3) i 50074174734 (M21.1b4); oba skripta su deterministička (sjeme). Izrezan u
  CI-ju (`demo_m21.yml`) jer FLEURS i DEMAND iz agentova okruženja nisu dostupni. CI ispiše i ZVUK KOJI SHOFE
  SLUŠA (`reel_cuje.opus`): cijeli reel kroz proizvodni put „govor u buci” (`transcribe.pripremi_zvuk` →
  `nacin_u_buci` → DPDFNet2 → 50 % izvornog, `govornici.pomijesaj_s_izvornim`) — to prepoznaju whisper i Parakeet
  od 0.99.63. Uz zvuk idu vremena uzimanja pa `uvoz` provjeri da je isti reel kao u paketu.
- „prije M21” = Shofe 0.99.61 (run 49920462302 + plan.py 0.99.61) + Claudeov korak 7 (M20.3c, Opus 1):
  `tests/fixtures/ispravak_buka/m20_3c/`;
- „sada” = Shofe 0.99.63 (run 50074174734: DPDFNet2 + 50 % izvornog za oba motora) + Claudeov korak 7
  (M21.1b4, Opus 1): `tests/fixtures/ispravak_buka/m21_1b3/`. Za reel 1 su 0.99.64–0.99.70 isti (brzina čišćenja,
  duge snimke, Canary samo na zahtjev, whisperova petlja — reel 1 je nema).
Boje riječi kao u demu M20 (`make_demo_m20.oboji`): bijela = kao izgovoreno, crvena = drukčije od izgovorenog
(jednakovrijedni zapis), narančasta = ponovljeni pokušaj ostao u videu. Isječak (reel 1, 16,1–86,3 s, misli 2–5)
počinje i završava u stanci gdje nijedan odsječak ne prelazi rub; reel 1 u cjelini: Opus 1 prije 26 → sada 17
pogrešnih (prosjek 4 Claudea 17).
"""
import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "shofe-montaza" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import make_demo_m20 as M20  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "demo_m21"
ZVUK = FIX / "reel_buka.opus"
CUJE = FIX / "reel_cuje.opus"
INFO = FIX / "reel_buka.json"
ISP = ROOT / "tests" / "fixtures" / "ispravak_buka"
PAKET = ISP / "m21_1b3" / "paket_buka.json.gz"
REEL = M20.REEL
SR = M20.SR
SR_CUJE = 16000
ZVUK_OD, ZVUK_DO = 14.0, 88.0           # što CI izreže (s izvornog reela)
OD, DO = 16.1, 86.3                     # isječak demoa (misli 2–5)
AB_OD, AB_DO = 75.9, 85.3               # „kostimografiju, montažu, … miksanje zvuka i najbolji originalni scenarij”
MARKERI = {"zvuk": ("=== DEMO M21 ZVUK POCETAK ===", "=== DEMO M21 ZVUK KRAJ ==="),
           "cuje": ("=== DEMO M21 CUJE POCETAK ===", "=== DEMO M21 CUJE KRAJ ==="),
           "info": ("=== DEMO M21 INFO POCETAK ===", "=== DEMO M21 INFO KRAJ ===")}
VERZIJE = M20.VERZIJE
SKUP = {"prije": (ISP / "m20_3c" / "skup_buka.json", ISP / "m20_3c" / "ispravci_buka_opus1.json"),
        "sada": (ISP / "m21_1b3" / "skup_buka.json", ISP / "m21_1b3" / "ispravci_buka_opus1.json")}
TOP = "PREGLED M21 · TITL IZ AUTA"
BIJELA, CRVENA, NARANCASTA = M20.BIJELA, M20.CRVENA, M20.NARANCASTA
LX, LY = M20.LX, M20.LY
broj, mnozina = M20.broj, M20.mnozina

# brojke M21 (ROADMAP M21.1b4, M21.1b5b2, M21.2c2a, M21.3; M20.3c; ODLUKE.md)
TITL = {"prije_claudea_prije": 33.9, "prije_claudea_sada": 27.1,
        "claude_prije": (9.4, 9.6), "claude_sada": (7.9, 6.3, 5.6, 6.4),
        "jed_prije": (6.6, 6.8), "jed_sada": 3.7, "jed_tisina": 1.85, "tisina": 4.4, "canary": (6.5, 5.8)}
POKUSAJI = {"prije": 48, "sada": 50, "od": 50}
EPIZODA = {"wer_prije": 19.8, "wer_sada": (18.4, 18.7), "karta": (16.2, 17.8), "reel_s": 25}


def prosjek(xs):
    return sum(xs) / len(xs)


# ============================================================================ CI: zvuk i „što Shofe sluša” u log
def zvuk_koji_shofe_slusa(govor, ispis=print):
    """Cijeli reel kroz proizvodni put „govor u buci” → (float32 16 kHz, način). Ono što whisper i Parakeet
    prepoznaju od 0.99.63 (VAD sluša potpuno očišćen zvuk)."""
    import govornici
    import transcribe
    src = str(Path(govor).resolve())
    audio = transcribe.load_audio(src)
    audio, podaci = transcribe.pripremi_zvuk(src, audio, ispis=ispis)
    nacin = transcribe.nacin_u_buci(podaci, trajanje=len(audio) / transcribe.SAMPLE_RATE, ispis=ispis)
    if not nacin or nacin.get("model") != transcribe.BUKA_MODEL or not nacin.get("mijes"):
        raise SystemExit(f"reel nije na putu „govor u buci” s modelom {transcribe.BUKA_MODEL}: {nacin}")
    cist = transcribe.ocisti_u_buci(audio, nacin)
    return govornici.pomijesaj_s_izvornim(audio, cist, nacin["mijes"]), nacin


def _opus(ulaz, izlaz, od, do, sr, kbps):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{od:.3f}", "-t", f"{do - od:.3f}",
                    "-i", str(Path(ulaz).resolve()), "-ac", "1", "-ar", str(sr), "-c:a", "libopus",
                    "-b:a", f"{kbps}k", str(Path(izlaz).resolve())], check=True)


def _wav(put, x, sr):
    import numpy as np
    with wave.open(str(put), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(np.asarray(x, np.float32), -1, 1) * 32767).astype("<i2").tobytes())
    return put


def zvuk(reel, izlaz, od=ZVUK_OD, do=ZVUK_DO, ispis=print, cuje=None):
    """REEL (make_buka_auta.py napravi: govor.wav + referenca.json) → izlaz/reel_buka.opus (što se čuje u videu),
    reel_cuje.opus (što Shofe sluša) i reel_buka.json; sve base64 u ispis. `cuje` (test) zamijeni model."""
    reel, izlaz = Path(reel), Path(izlaz)
    izlaz.mkdir(parents=True, exist_ok=True)
    ref = json.loads((reel / "referenca.json").read_text(encoding="utf-8"))
    out = izlaz / "reel_buka.opus"
    _opus(reel / "govor.wav", out, od, do, SR, 40)
    x, nacin = (cuje or zvuk_koji_shofe_slusa)(reel / "govor.wav", ispis=ispis)
    tmp = _wav(izlaz / "cuje.wav", x, SR_CUJE)
    out_c = izlaz / "reel_cuje.opus"
    _opus(tmp, out_c, od, do, SR_CUJE, 32)
    tmp.unlink()
    info = {"od": od, "do": do, "izvor": M20.IZVOR, "trajanje_reela": ref.get("trajanje"), "sjeme": ref.get("sjeme"),
            "uzimanja": M20.uzimanja_u_prozoru(ref, od, do), "nacin": nacin}
    (izlaz / "reel_buka.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    for ime, put in (("zvuk", out), ("cuje", out_c)):
        b = put.read_bytes()
        ispis(f"{ime}: reel {reel} {od:.1f}–{do:.1f} s, {len(b)} B, sha256 {hashlib.sha256(b).hexdigest()[:16]}",
              flush=True)
        M20._ispisi_b64(b, *MARKERI[ime], ispis)
    ispis(f"način: {nacin}; uzimanja {info['uzimanja']}", flush=True)
    M20._ispisi_b64(json.dumps(info, ensure_ascii=False).encode("utf-8"), *MARKERI["info"], ispis)
    return info


def provjeri_isti_reel(info, paket=PAKET):
    return M20.provjeri_isti_reel(info, paket)


def uvoz(log, zvuk_=ZVUK, cuje_=CUJE, info_=INFO):
    """Log posla (gh api …/actions/jobs/N/logs) → tests/fixtures/demo_m21/."""
    tekst = Path(log).read_text(encoding="utf-8", errors="replace")
    b = {k: M20._iz_loga(tekst, *m) for k, m in MARKERI.items()}
    if any(v is None for v in b.values()):
        sys.exit("u logu nema zvuka, zvuka koji Shofe sluša ili podataka demoa")
    info = json.loads(b["info"].decode("utf-8"))
    isti, nasa = provjeri_isti_reel(info)
    if not isti:
        sys.exit(f"reel iz CI-ja nije isti kao u paketu: {info['uzimanja']} ≠ {nasa}")
    Path(zvuk_).parent.mkdir(parents=True, exist_ok=True)
    Path(zvuk_).write_bytes(b["zvuk"])
    Path(cuje_).write_bytes(b["cuje"])
    Path(info_).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return zvuk_, cuje_, info_


# ============================================================================ podaci (lokalno, bez modela)
def uzimanja():
    return M20.uzimanja(PAKET)


def odsjecci_verzije(v, od=OD, do=DO, uz=None, skup=None):
    """Kao make_demo_m20.odsjecci_verzije, sa skupovima M21."""
    uz = uz if uz is not None else uzimanja()
    stari = M20.SKUP
    M20.SKUP = skup or SKUP
    try:
        return M20.odsjecci_verzije(v, od, do, uz)
    finally:
        M20.SKUP = stari


def izvorni_tekst(v, od=AB_OD, do=AB_DO):
    """Što je motor zapisao (prije Claudea) u zadržanim odsječcima koji počinju u [od, do]."""
    s = json.loads(Path(SKUP[v][0]).read_text(encoding="utf-8"))[REEL]
    return " ".join(o["tekst"].strip() for o in s["odsjecci"] if od - 0.5 <= o["od"] < do)


def podaci():
    uz = uzimanja()
    ref = M20.referenca_teksta(OD, DO, uz)
    d = {"od": OD, "do": DO, "referenca": ref, "uzimanja": M20.u_prozoru(uz, OD, DO)}
    for v in VERZIJE:
        ods = odsjecci_verzije(v, uz=uz)
        boje, oc = M20.oboji(ods, ref)
        d[v] = {"odsjecci": ods, "boje": boje, "ocjena": oc, "ab_izvorni": izvorni_tekst(v)}
    return d


# ============================================================================ video
CSS21 = """
.ab{display:flex;flex-direction:column;gap:8px;margin-top:6px}
.ab div{background:#0b0f14;border-radius:10px;padding:10px 16px;font-size:21px;color:#e9eef3;line-height:1.35}
.ab small{display:block;font-size:14px;letter-spacing:.06em;color:#9fb0bf;font-weight:800}
.ab .los{color:#ff6b5b}.ab .ok{color:#4caf7a}
.svira{display:inline-block;align-self:flex-start;margin-top:6px;padding:6px 14px;border-radius:20px;background:#f4a259;color:#0b0f14;
font-size:20px;font-weight:900;letter-spacing:.04em}
"""


def _oboji_izvorni(tekst, ref):
    """Riječi koje motor nije čuo kao izgovoreno → crveno (HTML)."""
    import difflib
    import make_demo_m2 as M2
    import mjerenje_ispravka as I
    w = tekst.split()
    tok = [I.jednakovrijedno(x) for x in w]
    flat = [(k, t) for k, ts in enumerate(tok) for t in ts]
    sm = difflib.SequenceMatcher(None, [t for _, t in flat], I.jednakovrijedno(ref), autojunk=False)
    krive = {flat[i][0] for op, a1, a2, _, _ in sm.get_opcodes() if op != "equal" for i in range(a1, a2)}
    return " ".join(f"<span class='los'>{M2.e(x)}</span>" if k in krive else M2.e(x) for k, x in enumerate(w))


def kartice(rad, d):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    e = M2.e
    t = TITL
    k = []
    cp, cs = prosjek(t["claude_prije"]), prosjek(t["claude_sada"])
    # 0 uvod
    k.append(M4.kartica("M21 · TITL IZ AUTA", "Riječi koje motor pojede", [
        "1. <b>Shofe sad čisti buku auta</b> prije nego što sluša — whisper i Parakeet čuju jasniji glas.",
        f"2. <b>Titl iz auta nakon Claudea:</b> {broj(cp, 1)} → {broj(cs, 1)} krivih riječi u minuti.",
        "3. <b>Treći slušatelj</b> (Canary) isproban — pomaže premalo, ne ide u montažu.",
        f"4. <b>Ponovljeni pokušaji u buci:</b> {POKUSAJI['prije']} → {POKUSAJI['sada']} od {POKUSAJI['od']}.",
        "Na kraju: isti reel u buci auta, Shofe + Claude prije M21 i sada."], top=TOP))
    # 1 kako (čišćenje) + što je whisper zapisao
    ref_ab = " ".join(u["t"] for u in d["uzimanja"] if u["uloga"] == "zadrzi" and u["s"] < AB_DO and u["e"] > AB_OD)
    ab = ("<div class='ab'>"
          f"<div><small>PRIJE M21 MOTOR JE ZAPISAO</small>{_oboji_izvorni(d['prije']['ab_izvorni'], ref_ab)}</div>"
          f"<div><small>SADA MOTOR ZAPIŠE</small>{_oboji_izvorni(d['sada']['ab_izvorni'], ref_ab)}</div></div>")
    k.append(M4.kartica("1 · ŠTO SHOFE SLUŠA", "Pola očišćenog glasa + pola izvornog", extra=(
        "<p style='font-size:20px'>Kad Shofe čuje tutnjavu motora, model za uklanjanje buke (DPDFNet2, lokalno, "
        "Apache-2.0) očisti glas, pa se <b>pomiješa pola očišćenog i pola izvornog</b> zvuka — sam očišćen zvuk "
        "prepoznavanju šteti (izobliči riječi), pola-pola pomaže i whisperu i Parakeetu.</p>" + ab +
        "<div class='kut' style='margin-top:8px'>Sljedeće: ista rečenica dvaput — kako zvuči u autu, pa ono što "
        f"Shofe sada sluša. Reel iz auta zato traje ~{EPIZODA['reel_s']} s dulje.</div>"), top=TOP))
    # 2, 3 slušanje A / B
    for i, (naslov, opis) in enumerate((("1 / 2 · OVAKO ZVUČI U AUTU", "Snimka s bukom auta 10 dB — to ostaje "
                                         "zvuk videa."),
                                        ("2 / 2 · OVAKO TO SHOFE SADA SLUŠA", "Pola očišćenog + pola izvornog, "
                                         "filtar niskih — samo za prepoznavanje, video zvuči kao prije."))):
        k.append(M4.kartica("ŠTO SHOFE SLUŠA · " + naslov, "„… kostimografiju, montažu, originalnu glazbu, "
                            "produkciju, obradu zvuka, miksanje zvuka …”", [f"<span style='font-size:22px'>{e(opis)}</span>"],
                            extra="<div class='svira'>♪ SLUŠAJ</div>", top=TOP))
    # 4 brojke titla
    k.append(M4.kartica("2 · TITL IZ AUTA NAKON CLAUDEA", f"Krivih riječi u minuti: {broj(cp, 1)} → {broj(cs, 1)}",
                        extra=(
        "<p style='font-size:20px'>5 reelova pravog hrvatskog govora, buka auta 10 dB, korak 7 (Claude ispravlja titl "
        "uz drugog slušatelja), zasebni Claudei bez ključa:</p>"
        f"<div class='niz'><div class='los'><b>{broj(t['prije_claudea_prije'], 1)} → "
        f"{broj(t['prije_claudea_sada'], 1)}</b>prije Claudea</div>"
        f"<div><b>{broj(cp, 1)}</b>Claude, prije M21 (2 Claudea)</div>"
        f"<div class='zad'><b>{broj(cs, 1)}</b>Claude, sada (4 Claudea: {', '.join(broj(x, 1) for x in t['claude_sada'])})</div>"
        f"<div><b>{broj(t['tisina'], 1)}</b>tišina, Claude</div></div>"
        "<div class='kut' style='margin-top:8px'>• Bez razlika u zapisu („10 do 60” = „10 – 60”): "
        f"<b>{broj(prosjek(t['jed_prije']), 1)} → {broj(t['jed_sada'], 1)}</b> u minuti — na reelu od 2 min "
        f"~{broj(2 * prosjek(t['jed_prije']))} → ~{broj(2 * t['jed_sada'])} (u tišini ~{broj(2 * t['jed_tisina'])}, "
        "cilj 2).<br>• <b>Treći slušatelj Canary</b> (NVIDIA, 1,4 GB): s njegovim oznakama Claude "
        f"{broj(t['canary'][0], 1)} → {broj(t['canary'][1], 1)} — premalo za sporiji reel, ne ide u montažu "
        "(skidanje nije potrebno).<br>• Cilj „najviše 2 riječi na reelu” u buci auta još nije dosegnut.</div>"),
        top=TOP))
    # 5 pokušaji + duga epizoda
    p, ep = POKUSAJI, EPIZODA
    k.append(M4.kartica("3 · POKUŠAJI I DUGA EPIZODA IZ AUTA", f"Pokušaji u buci {p['prije']} → {p['sada']} od "
                        f"{p['od']}", extra=(
        f"<div class='niz'><div class='zad'><b>{p['sada']} / {p['od']}</b>ponovljenih pokušaja izbačeno u buci "
        f"(prije {p['prije']})</div><div><b>{broj(ep['wer_prije'], 1)} → {broj(ep['wer_sada'][0], 1)} %</b>krivih "
        f"riječi, epizoda 60 min iz auta (Parakeet)</div><div><b>{broj(ep['karta'][0], 0)}–"
        f"{broj(ep['karta'][1], 0)} min</b>karta epizode od 60 min (cilj ≤ 20)</div></div>"
        "<div class='kut' style='margin-top:8px'>• Kad whisper u buci ponovni početak zapiše kao petlju („Hvala i "
        "Hvala i Hvala i …”), a drugi slušatelj čuje prave riječi — uzmu se njegove, pa se pokušaj prepozna.<br>"
        "• Srednji pokušaj kraći od prvog („ako znate neki, naravno ako znate neki …”) sad ispadne.<br>• Duga "
        "epizoda: čišćenje se uključi samo ako ga laptop stigne (proba od ~2 s); inače kao prije.</div>"),
        top=TOP))
    # 6, 7 reprodukcije
    for i, v in enumerate(VERZIJE):
        oc = d[v]["ocjena"]
        korak = (f"ISTI REEL U BUCI AUTA · {i + 1} / 2 · "
                 + ("PRIJE M21 (0.99.61 + CLAUDE)" if v == "prije" else "SADA (M21 + CLAUDE)"))
        nk = oc["krivih"] + oc["ispustenih"]
        nasl = f"{nk} {mnozina(nk, 'kriva riječ', 'krive riječi', 'krivih riječi')} u titlu"
        txt = (f"{broj(d['do'] - d['od'])} s snimke → {broj(oc['trajanje'])} s videa. Titl = Claudeov ispravak "
               f"teksta koji Shofe zadrži. Bijelo = kao izgovoreno, crveno = drukčije"
               + (f"; {oc['ispustenih']} izgovorena riječ ispuštena." if oc["ispustenih"] else "."))
        k.append(M4.kartica(korak, nasl, [f"<span style='font-size:20px;line-height:1.3'>{e(txt)}</span>"],
                            extra=M20.trake(d, v)[0], top=TOP))
    # 8 probaj
    k.append(M4.kartica("PROBAJ", "Reel iz auta, motor upaljen", [
        "1. Snimi reel u autu (i namjerno zapni 2–3 puta) → pusti korak 7: <b>koliko riječi</b> titla moraš još "
        "ispraviti? Koje — imena, brojeve, obične riječi?",
        "2. Traje li reel iz auta osjetno dulje nego prije (~25 s na reelu od 2 min)?",
        "3. Ako ti je titl iz auta gori nego prije: SHOFE_CISCENJE_MODEL=spektar vraća staro čišćenje — javi.",
        "4. Canary ne treba skidati; ako jesi, mapu canary-int8pc-v2 (~1,4 GB) možeš obrisati."], top=TOP))
    d_ = rad / "kartice"
    d_.mkdir(exist_ok=True)
    land = ['<i class="land"></i>' + x for x in k]
    css = M4.CSS4 + M20.CSS20 % {"x": LX, "w": M20.LW, "r": M20.RED} + CSS21
    return M2.snimi_kartice(land, d_, size=(M4.EW, M4.EH), extra_css=css), M20.trake(d, "sada")[1]


def dekodiraj(put):
    return M20.dekodiraj(put)


def _wav48(put, y, pojacanje=1.3):
    import numpy as np
    return _wav(put, np.clip(np.asarray(y, np.float32) * pojacanje, -1, 1), SR)


def rms(y):
    import numpy as np
    y = np.asarray(y, np.float64)
    return float(np.sqrt(np.mean(y * y))) if len(y) else 0.0


def ab_isjecci(x, c, od=AB_OD, do=AB_DO, pocetak=ZVUK_OD):
    """Isti dio zvuka: (u autu, što Shofe sluša) — drugi izjednačen po glasnoći (RMS) s prvim, da se uho ne vara."""
    import numpy as np
    a, b = int(round((od - pocetak) * SR)), int(round((do - pocetak) * SR))
    y1 = np.array(x[a:b], np.float32)
    y2 = np.array(c[a:b], np.float32)
    r1, r2 = rms(y1), rms(y2)
    if r2 > 0:
        y2 = y2 * np.float32(r1 / r2)
    n = int(0.02 * SR)
    for y in (y1, y2):
        if len(y) > 2 * n:
            r = np.linspace(0, 1, n, dtype=np.float32)
            y[:n] *= r
            y[-n:] *= r[::-1]
    return y1, y2


def slusanje(rad, ime, y, kartica_png, tisina=0.6):
    """Kartica s zvukom (A / B): tišina, isječak, tišina."""
    import numpy as np
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    t = np.zeros(int(tisina * SR), np.float32)
    wav = _wav48(rad / f"{ime}.wav", np.concatenate([t, y, t]))
    D = (len(y) + 2 * len(t)) / SR

    def f(out):
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-vf", f"scale={M4.EW}:{M4.EH},fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def reprodukcija(rad, d, x, v, kartica_png, kraj_trake):
    """Kao make_demo_m20.reprodukcija, s isječkom M21."""
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    ods = d[v]["odsjecci"]
    ime = f"rep_{v}"
    M20.ass_titl(rad / f"{ime}.ass", ods, d[v]["boje"])
    y = M20.zvuk_verzije(x, ods, pocetak=ZVUK_OD)
    wav = _wav48(rad / f"{ime}.wav", y)
    fonts = rad / "fonts"
    if not fonts.exists():
        fonts.mkdir()
        shutil.copy(M2.FONTS / "Montserrat-ExtraBold.ttf", fonts)
    D = len(y) / SR
    vis = kraj_trake - LY + 4
    glava = M20.izraz_glave(ods, od=d["od"], do=d["do"])

    def f(out):
        vf = (f"[0:v]scale={M4.EW}:{M4.EH}[bg];color=c=white@0.9:s=3x{vis}:r=30[k];"
              f"[bg][k]overlay=x='{glava}-1':y={LY - 2}:shortest=1,"
              f"subtitles=f={ime}.ass:fontsdir=fonts,fade=in:d=0.25,fade=out:st={D - 0.3:.3f}:d=0.3[v]")
        M2.ff("-loop", "1", "-framerate", "30", "-t", f"{D:.3f}", "-i", Path(kartica_png).resolve(),
              "-i", wav.name, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
              "-af", f"afade=in:d=0.05,afade=out:st={D - 0.2:.3f}:d=0.2", "-t", f"{D:.3f}",
              *M4.ENC4, Path(out).resolve(), cwd=rad)
    return f


def napravi_demo(rad, d=None):
    import make_demo_m2 as M2
    import make_demo_m4 as M4
    d = d or podaci()
    x, c = dekodiraj(ZVUK), dekodiraj(CUJE)
    png, kraj = kartice(rad, d)
    y1, y2 = ab_isjecci(x, c)
    ab = [slusanje(rad, "ab_auto", y1, png[2]), slusanje(rad, "ab_cuje", y2, png[3])]
    dijelovi = {v: reprodukcija(rad, d, x, v, png[6 + i], kraj) for i, v in enumerate(VERZIJE)}
    DEMO = M2.DEMO
    DEMO.mkdir(exist_ok=True)
    # slika: kadar „prije” i „sada” usred „… miksanje zvuka i …” (prije: „najbolju obradu.”, sada: „najbolji originalni scenarij.”)
    kadrovi = []
    for v in VERZIJE:
        iv = M20.izlazna_vremena(d[v]["odsjecci"])
        t0, o = next((p for p in iv if "miksanje" in p[1]["tekst"]), iv[-1])
        kadar, tmp = rad / f"kadar_{v}.png", rad / f"kadar_{v}.mp4"
        dijelovi[v](tmp)
        M2.ff("-ss", f"{t0 + (o['do'] - o['od']) / 2:.2f}", "-i", tmp.resolve(), "-frames:v", "1", kadar.resolve())
        kadrovi.append(kadar)
    M2.ff("-i", kadrovi[0].resolve(), "-i", kadrovi[1].resolve(), "-filter_complex", "vstack=inputs=2",
          (DEMO / "M21_auto.png").resolve())
    plan = [("k", png[0], 9.0), ("k", png[1], 14.0), ("k", png[2], 2.5), ("f", ab[0]), ("k", png[3], 2.5),
            ("f", ab[1]), ("k", png[4], 15.0), ("k", png[5], 13.0)]
    for i, v in enumerate(VERZIJE):
        plan += [("k", png[6 + i], 6.0), ("f", dijelovi[v])]
    plan += [("k", png[8], 12.0)]
    M4.slozi(plan, DEMO / "M21_auto.mp4", rad, (M4.EW, M4.EH))
    return {"isjecak": {"reel": REEL, "od": d["od"], "do": d["do"]}, **{v: d[v]["ocjena"] for v in VERZIJE},
            "ab": {v: d[v]["ab_izvorni"] for v in VERZIJE}}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "zvuk":
        ap = argparse.ArgumentParser()
        ap.add_argument("cmd")
        ap.add_argument("reel", help="mapa make_buka_auta.py napravi (govor.wav, referenca.json)")
        ap.add_argument("--izlaz", required=True)
        ap.add_argument("--od", type=float, default=ZVUK_OD)
        ap.add_argument("--do", type=float, default=ZVUK_DO)
        a = ap.parse_args()
        zvuk(a.reel, a.izlaz, a.od, a.do)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "uvoz":
        print(uvoz(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "podaci":
        d = podaci()
        for v in VERZIJE:
            print(v, json.dumps(d[v]["ocjena"], ensure_ascii=False), "| A/B:", d[v]["ab_izvorni"])
            for o, ws in zip(d[v]["odsjecci"], d[v]["boje"]):
                print(f"  {o['od']:7.2f}–{o['do']:7.2f} {o['uloga']:8s} "
                      + " ".join(w if b == BIJELA else f"[{w}]" for w, b in ws))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("--radna", help="radna mapa (ostaje)")
    a = ap.parse_args()
    rad = Path(a.radna) if a.radna else Path(tempfile.mkdtemp(prefix="shofe_m21_"))
    rad.mkdir(parents=True, exist_ok=True)
    print(json.dumps(napravi_demo(rad), ensure_ascii=False, indent=1))
    if not a.radna:
        shutil.rmtree(rad, ignore_errors=True)


if __name__ == "__main__":
    main()
