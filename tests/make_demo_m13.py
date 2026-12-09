"""Demo za pregled M13 (tekstovi za objavu na PRAVOM govoru) → demo/ (video ≤ 8 MB, tri slike).

Sve iz spremljenih mjerenja M13.1 (ništa se ne piše ni ocjenjuje ponovno, Claude nije potreban):
  - tekstovi: `tests/fixtures/objava/tekstovi_*.json` (zasebni agenti, „Texts for posting" iz SKILL.md);
  - presude: `tests/fixtures/objava/sudac_*.json` (zaseban Claude kao Marko: necujeno / pripisano / objavio);
  - naslov i hook isječka: `tests/fixtures/isjecci/ocjene_*.json` + `naslovi_sudac_m13c_mix_*.json` (M13.1c);
  - titl isječka: `tests/fixtures/objava/kontekst_m13.json`.

  python tests/make_demo_m13.py video M12_VIDEO [--radna MAPA]
      M12_VIDEO = demo M12 s tri gotova isječka (K4, K3, K9; `git show 085db21:demo/M12_isjecci.mp4 > m12.mp4`).
      Isječci se izrežu iz njega (kartice M12 su 6 s / 5 s, isječci u redu ISJECCI), pa nije potreban ni paket ni
      render. Treba ffmpeg i Playwright s Chromiumom.

Što nastaje:
  demo/M13_tekstovi.mp4    za svaki isječak: gotov 9:16 isječak lijevo, desno Instagram tekst dvaju pisaca s
                           novim uputama (Sonnet, Opus) — kako bi objava izgledala
  demo/M13_K4.png …        cijela usporedba za isječak: što se čuje (titl) | stare upute | nove upute (Sonnet) |
                           nove upute (Opus), crveno = što je sudac našao netočno; ispod naslov i hook isječka
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
FIX_OBJ = TESTS / "fixtures" / "objava"
FIX_ISJ = TESTS / "fixtures" / "isjecci"
FONTS = ROOT / "shofe-montaza" / "fonts"
DEMO = ROOT / "demo"
sys.path.insert(0, str(TESTS))

KONTEKST = FIX_OBJ / "kontekst_m13.json"
ISJECCI = ("K4", "K3", "K9")          # isti red kao u demo/M12_isjecci.mp4
# Usporedba istog modela: stari Sonnet (0.99.5, prije pravila „Say only what is said" / „Whose words") i novi
# Sonnet (0.99.7); uz njih novi Opus, da Marko vidi dva stila s istim pravilima. Ne biramo najbolje — m13a_sonnet1
# je prvi Sonnet starih uputa, m13b_sonnet2 / m13b_opus1 su pisci s 3 / 3 kod oba suca (m13b_sonnet1 ima
# `#korupcija` na K9, što je poslije M13.1c pravilo za hashtagove).
PISCI = (
    ("m13a_sonnet1", "Stare upute · Sonnet", "stare"),
    ("m13b_sonnet2", "Nove upute · Sonnet", "nove"),
    ("m13b_opus1", "Nove upute · Opus", "nove"),
)
SUCI = {"stare": ("sudac_m13b_sudac_opus", "sudac_m13b_sudac_sonnet"),
        "nove": ("sudac_m13b2_sudac_opus", "sudac_m13b2_sudac_sonnet")}
OCJENE_STARE = FIX_ISJ / "ocjene_m12c_opus1.json"       # naslov / hook u demu M12
SUCI_NASLOVA = (FIX_ISJ / "naslovi_sudac_m13c_mix_opus.json", FIX_ISJ / "naslovi_sudac_m13c_mix_sonnet.json")
MREZE = (("instagram", "Instagram"), ("tiktok", "TikTok"), ("youtube", "YouTube Shorts"))
KARTICA_M12_RUB, KARTICA_M12 = 6.0, 5.0              # make_demo_m12.demo_isjecci: uvod/kraj 6 s, prije isječka 5 s

W, H = 1280, 720                     # video
LW = 405                             # širina isječka 9:16 lijevo
MAX_MB = 8.0
ENC = ["-c:v", "libx264", "-crf", "28", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2"]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def kontekst():
    k = load(KONTEKST)
    return {c["id"]: c for c in k["isjecci"]}


def tekstovi(ime):
    return load(FIX_OBJ / f"tekstovi_{ime}.json")


def _srt_tekst(raw):
    redci = [r.strip() for r in raw.splitlines()]
    t = " ".join(r for r in redci if r and not r.isdigit() and "-->" not in r)
    return re.sub(r"\s+", " ", t).strip()


def pocetak(cid, n=48):
    """Prva rečenica isječka (do n znakova, cijele riječi) — naslov stranice; stari naslov iz M12 sudac je odbio
    za K3, pa ga ne stavljamo kao naslov."""
    t = _srt_tekst(kontekst()[cid]["srt"])
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    t = m.group(1) if m else t
    if len(t) <= n:
        return f"„{t}“"
    cut = t[:n].rsplit(" ", 1)[0].rstrip(",;:")
    return f"„{cut}…“"


# ---------------------------------------------------------------- presude
def presude(ime, cid):
    """Presude oba suca za pisca na isječku: [(sudac, ocjena)] — ocjena ima necujeno, pripisano, objavio."""
    vrsta = next(v for p, _, v in PISCI if p == ime) if any(p == ime for p, _, _ in PISCI) else \
        ("stare" if ime.startswith("m13a_") else "nove")
    out = []
    for s in SUCI[vrsta]:
        d = load(FIX_OBJ / f"{s}.json")
        for o in d["ocjene"]:
            if o["agent"] == ime and o["id"] == cid:
                out.append((d["model"].replace("Claude ", ""), o))
    return out


def prolazi(o):
    return o["objavio"] in ("bez izmjena", "sitne izmjene") and not o.get("necujeno") and not o.get("pripisano")


def _cist(t):
    """Tekst presude → ono što se traži u objavi (bez „Naslov:", oznaka mreže u zagradi i vanjskih navodnika)."""
    t = re.sub(r"^(Naslov|Opis|Hook)\s*:\s*", "", t.strip(), flags=re.I)
    t = re.sub(r"\s*\([^)]*(Instagram|TikTok|YouTube|hashtag)[^)]*\)\s*$", "", t, flags=re.I)
    return t.strip().strip("„“”\"").strip()


def mreza_presude(t):
    """Mreža na koju se presuda odnosi kad sudac imenuje točno jednu (Na TikToku…), inače None = sve."""
    nadjene = [k for k, rx in (("instagram", r"instagram"), ("tiktok", r"tiktok"), ("youtube", r"youtube"))
               if re.search(rx, t, flags=re.I)]
    return nadjene[0] if len(nadjene) == 1 else None


def netocnosti(ime, cid):
    """Sve netočnosti koje su suci našli (oba, bez ponavljanja): [{tekst, zasto, vrsta, suci}]."""
    out = []
    for sudac, o in presude(ime, cid):
        for vrsta in ("necujeno", "pripisano"):
            for n in o.get(vrsta) or []:
                t = _cist(n["tekst"])
                isti = next((x for x in out if x["tekst"].lower() in t.lower() or t.lower() in x["tekst"].lower()),
                            None)
                if isti:
                    if sudac not in isti["suci"]:
                        isti["suci"].append(sudac)
                    if len(t) < len(isti["tekst"]):
                        isti["tekst"] = t
                    continue
                out.append({"tekst": t, "zasto": n["zasto"], "vrsta": vrsta, "suci": [sudac],
                            "mreza": mreza_presude(n["tekst"] + " " + n["zasto"])})
    return out


def _e(s):
    return html.escape(str(s), quote=False)


def oznaci(tekst, oznake):
    """HTML teksta s <mark>…<sup>n</sup></mark> za svaku netočnost koja se u njemu nađe; vrati (html, nađeni brojevi).
    `oznake` = [(n, tekst)]. Traži se bez obzira na velika slova; preklapanje s već označenim se ne označi ponovno,
    ali se broji kao nađeno (isto mjesto u tekstu)."""
    nizovi, preklop = [], []
    low = tekst.lower()
    for n, t in oznake:
        if not t:
            continue
        i = low.find(t.lower())
        if i < 0:
            continue
        j = i + len(t)
        if any(not (j <= a or i >= b) for a, b, _ in nizovi):
            preklop.append(n)
            continue
        nizovi.append((i, j, n))
    nizovi.sort()
    dijelovi, k = [], 0
    for i, j, n in nizovi:
        dijelovi.append(_e(tekst[k:i]))
        dijelovi.append(f"<mark>{_e(tekst[i:j])}<sup>{n}</sup></mark>")
        k = j
    dijelovi.append(_e(tekst[k:]))
    return "".join(dijelovi), [n for _, _, n in nizovi] + preklop


def presuda_kratko(o):
    """„bez izmjena" / „sitne izmjene" / „ne bi objavio" + broj netočnosti."""
    n = len(o.get("necujeno") or []) + len(o.get("pripisano") or [])
    rijec = {"bez izmjena": "objavio bez izmjena", "sitne izmjene": "objavio uz sitne izmjene"}.get(o["objavio"],
                                                                                                     "ne bi objavio")
    if n:
        rijec += f" · {n} netočn{'ost' if n == 1 else 'osti'}"
    return rijec


# ---------------------------------------------------------------- naslov i hook
def naslovi(cid):
    """Stari naslov/hook (demo M12) i svi novi (M13.1c, četiri pisca) za isti trenutak, s presudama oba suca."""
    stari = {c["id"]: c for c in load(OCJENE_STARE)["isjecci"]}[cid]
    suci = [load(p) for p in SUCI_NASLOVA]

    def presude_naslova(pisac, kid):
        out = []
        for s in suci:
            for o in s["ocjene"]:
                if o["pisac"] == pisac and o["id"] == kid:
                    out.append((s["model"].replace("Claude ", ""), o))
        return out

    redci = [{"pisac": "m12c_opus1", "stare": True, "naslov": stari["naslov"], "hook": stari["hook"],
              "od": stari["od"], "do": stari["do"], "presude": presude_naslova("m12c_opus1", cid)}]
    for f in sorted(FIX_ISJ.glob("ocjene_m13c_*.json")):
        d = load(f)
        pisac = f.stem.replace("ocjene_", "")
        for c in d["isjecci"]:
            if c.get("ocjena", 0) < 7 or not c.get("naslov"):
                continue
            pre = min(c["do"], stari["do"]) - max(c["od"], stari["od"])
            if pre > 0.5 * (stari["do"] - stari["od"]):
                redci.append({"pisac": pisac, "stare": False, "naslov": c["naslov"], "hook": c["hook"],
                              "od": c["od"], "do": c["do"], "presude": presude_naslova(pisac, c["id"])})
    return redci


def _model(pisac):
    return "Opus" if "opus" in pisac else "Sonnet"


# ---------------------------------------------------------------- slike (Playwright)
CSS = """
@font-face{font-family:M;src:url('%(f)s/Montserrat-SemiBold.ttf');font-weight:600}
@font-face{font-family:M;src:url('%(f)s/Montserrat-ExtraBold.ttf');font-weight:800}
@font-face{font-family:M;src:url('%(f)s/Montserrat-Black.ttf');font-weight:900}
*{box-sizing:border-box;margin:0;padding:0}
body{width:%(w)dpx;min-height:%(h)dpx;background:#11161d;color:#e9eef3;font-family:M,sans-serif;font-weight:600}
.top{font-size:20px;letter-spacing:.14em;color:#7f8c99;font-weight:800}
h1{font-weight:900;line-height:1.12}
mark{background:#5a2320;color:#ffd7cf;border-radius:4px;padding:0 3px}
mark sup{color:#ff8a70;font-weight:900;font-size:.7em;margin-left:2px}
.tag{color:#7fb3e0}
.ok{color:#4caf7a}.ne{color:#e07a5f}.mid{color:#f4a259}
"""

CSS_STR = """
body{padding:56px 56px 64px}
.top{margin-bottom:14px}
h1{font-size:46px;margin-bottom:10px}
.pod{font-size:22px;color:#9aa7b4;margin-bottom:34px;line-height:1.4}
.cols{display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:22px;align-items:start}
.col{background:#1a2230;border-radius:18px;padding:22px 22px 26px}
.col.titl{background:#151b24}
.col h2{font-size:22px;font-weight:900;letter-spacing:.04em;margin-bottom:6px}
.col.stare h2{color:#e07a5f}.col.nove h2{color:#4caf7a}.col.titl h2{color:#9aa7b4}
.sud{font-size:16px;line-height:1.45;color:#9aa7b4;margin-bottom:18px;min-height:46px}
.mr{font-size:15px;letter-spacing:.12em;color:#7f8c99;font-weight:800;margin:18px 0 6px}
.yt{font-size:21px;font-weight:900;color:#fff;margin-bottom:6px;line-height:1.3}
.op{font-size:19px;line-height:1.45;white-space:pre-wrap;color:#dfe6ec}
.ht{font-size:17px;margin-top:6px;line-height:1.4}
.ti{font-size:19px;line-height:1.5;color:#c4ced8}
.biljeske{margin-top:30px;background:#1d1514;border-radius:18px;padding:22px 26px}
.biljeske h3,.nh h3{font-size:22px;font-weight:900;margin-bottom:12px}
.biljeske h3{color:#e07a5f}
.b{font-size:18px;line-height:1.45;color:#d9c7c3;margin:8px 0;padding-left:34px;position:relative}
.b b{position:absolute;left:0;top:0;color:#ff8a70;font-weight:900}
.b i{font-style:normal;color:#ffd7cf}
.nh{margin-top:30px;background:#1a2230;border-radius:18px;padding:22px 26px}
.nh h3{color:#e9eef3}
table{border-collapse:collapse;width:100%;font-size:19px;line-height:1.4}
td,th{padding:9px 10px;border-bottom:1px solid #26303b;vertical-align:top;text-align:left}
th{font-size:15px;letter-spacing:.1em;color:#7f8c99;font-weight:800}
td.p{color:#9aa7b4;white-space:nowrap}
td.n{font-weight:900;color:#fff}
.mala{font-size:16px;color:#9aa7b4}
"""


def _stupac_teksta(ime, naziv, vrsta, cid, brojac):
    t = tekstovi(ime)["videi"][cid]["mreze"]
    net = netocnosti(ime, cid)
    for n in net:
        brojac[0] += 1
        n["n"] = brojac[0]
    pres = presude(ime, cid)
    sud = " · ".join(
        f"<span class='{'ok' if prolazi(o) else ('ne' if o['objavio'] == 'ne' else 'mid')}'>"
        f"Sudac {_e(s)}: {_e(presuda_kratko(o))}</span>" for s, o in pres)
    dij = [f"<div class='col {vrsta}'><h2>{_e(naziv.upper())}</h2><div class='sud'>{sud}</div>"]
    nadjeni = []
    for kljuc, ime_mreze in MREZE:
        m = t.get(kljuc)
        if not m:
            continue
        dij.append(f"<div class='mr'>{_e(ime_mreze.upper())}</div>")
        ozn_m = [(n["n"], n["tekst"]) for n in net if n["mreza"] in (None, kljuc)]
        if m.get("naslov"):
            h, nn = oznaci(m["naslov"], ozn_m)
            nadjeni += nn
            dij.append(f"<div class='yt'>{h}</div>")
        h, nn = oznaci(m["opis"], ozn_m)
        nadjeni += nn
        dij.append(f"<div class='op'>{h}</div>")
        h, nn = oznaci(" ".join(m.get("hashtagovi") or []), ozn_m)
        nadjeni += nn
        dij.append(f"<div class='ht tag'>{h}</div>")
    dij.append("</div>")
    return "".join(dij), net, set(nadjeni)


def stranica_isjecka(cid, n_isj, ukupno):
    k = kontekst()[cid]
    brojac = [0]
    stupci, sve_net = [], []
    for ime, naziv, vrsta in PISCI:
        h, net, nadjeni = _stupac_teksta(ime, naziv, vrsta, cid, brojac)
        stupci.append(h)
        for x in net:
            x["oznacen"] = x["n"] in nadjeni
            x["pisac"] = naziv
        sve_net += net
    titl = (f"<div class='col titl'><h2>ŠTO SE ČUJE (TITL)</h2><div class='sud'>{_e(k['render']['trajanje'])} s · "
            f"ocjena isječka {k['ocjena']}/10</div><div class='ti'>{_e(_srt_tekst(k['srt']))}</div></div>")
    dij = [f"<div class='top'>PREGLED M13 · TEKSTOVI ZA OBJAVU · ISJEČAK {n_isj} / {ukupno}</div>",
           f"<h1>{_e(cid)} · {_e(pocetak(cid))}</h1>",
           "<div class='pod'>Isti pravi govor, isti titl. Svaki stupac je drugi zasebni Claude koji je dobio samo "
           "Shofe i zadatak „napiši tekstove za objavu“. <mark>Crveno</mark> = što je zaseban Claude kao ti (sudac) "
           "našao da se u isječku ne čuje ili je krivo pripisano.</div>",
           "<div class='cols'>", titl, *stupci, "</div>"]
    if sve_net:
        dij.append("<div class='biljeske'><h3>Što su suci našli</h3>")
        for x in sve_net:
            gdje = "" if x["oznacen"] else " <span class='mala'>(nije doslovno u tekstu — sudac je prepričao)</span>"
            vr = "ne čuje se" if x["vrsta"] == "necujeno" else "krivo pripisano"
            dij.append(f"<div class='b'><b>{x['n']}</b>{_e(x['pisac'])}, {vr} ({_e(' i '.join(x['suci']))}): "
                       f"<i>„{_e(x['tekst'])}“</i>{gdje} — {_e(x['zasto'])}</div>")
        dij.append("</div>")
    dij.append("<div class='nh'><h3>Naslov i hook isječka (M13.1c)</h3><table><tr><th>UPUTE</th><th>PISAC</th>"
               "<th>NASLOV</th><th>HOOK</th><th>SUCI (OPUS · SONNET)</th></tr>")
    for r in naslovi(cid):
        pres = " · ".join(f"<span class='{'ok' if p['objavio'] != 'ne' and not p['netocno'] else ('ne' if p['objavio'] == 'ne' else 'mid')}'>"
                          f"{_e(p['objavio'])}{' · ' + _e(', '.join(x['polje'] for x in p['netocno'])) + ' netočan' if p['netocno'] else ''}</span>"
                          for _, p in r["presude"]) or "<span class='mala'>—</span>"
        dio = "" if (r["od"], r["do"]) == (kontekst_g1(cid)) else " <span class='mala'>(malo drukčije granice)</span>"
        dij.append(f"<tr><td class='p'>{'stare (demo M12)' if r['stare'] else 'nove'}</td><td class='p'>"
                   f"{_model(r['pisac'])}{dio}</td><td class='n'>{_e(r['naslov'])}</td><td>{_e(r['hook'])}</td>"
                   f"<td>{pres}</td></tr>")
    dij.append("</table><div class='mala' style='margin-top:10px'>Na isječku u videu je stari hook (render iz dema "
               "M12).</div></div>")
    return "".join(dij)


def kontekst_g1(cid):
    c = {c["id"]: c for c in load(OCJENE_STARE)["isjecci"]}[cid]
    return c["od"], c["do"]


CSS_VID = """
body{width:%(w)dpx;height:%(h)dpx;overflow:hidden;padding:30px 34px 26px %(l)dpx;display:flex;flex-direction:column;
 gap:14px}
.lijevo{position:absolute;left:0;top:0;width:%(lw)dpx;height:%(h)dpx;background:#000}
h1{font-size:30px}
.pod{font-size:16px;color:#9aa7b4;line-height:1.4}
.ig{flex:1;display:flex;flex-direction:column;gap:12px;min-height:0}
.post{background:#1a2230;border-radius:14px;padding:14px 18px;font-size:17px;line-height:1.42;white-space:pre-wrap;
 color:#e3e9ee}
.post .ko{display:block;font-size:13px;letter-spacing:.12em;color:#4caf7a;font-weight:800;margin-bottom:4px;
 white-space:normal}
.post .tag{display:block;margin-top:4px;white-space:normal}
"""


def kadar_isjecka(cid, n_isj, ukupno):
    """Desna strana kadra videa: Instagram tekst oba pisca s novim uputama (lijevo ide isječak)."""
    posts = []
    for ime, naziv, vrsta in PISCI:
        if vrsta != "nove":
            continue
        m = tekstovi(ime)["videi"][cid]["mreze"]["instagram"]
        posts.append(f"<div class='post'><span class='ko'>{_e(naziv.upper())} · INSTAGRAM</span>{_e(m['opis'])}"
                     f"<span class='tag'>{_e(' '.join(m['hashtagovi']))}</span></div>")
    return (f"<div class='lijevo'></div><div class='top'>PREGLED M13 · ISJEČAK {n_isj} / {ukupno} · TEKST ZA "
            f"OBJAVU</div><h1>{_e(cid)} · {_e(pocetak(cid, 40))}</h1><div class='pod'>Dva zasebna Claudea s novim "
            "uputama, isti titl. Stare upute i sve tri mreže: slike M13_{cid}.png.</div>"
            f"<div class='ig'>{''.join(posts)}</div>").replace("{cid}", _e(cid))


def rezultati():
    """Brojke za završnu karticu iz spremljenih presuda (ništa upisano rukom)."""
    import mjerenje_objave as MO
    import mjerenje_naslova as MN

    def po_piscu(datoteke):
        rez = MO.presudi([load(FIX_OBJ / f"{d}.json") for d in datoteke])[0]
        return {a: [r["prolazi"] for r in v.values()] for a, v in rez.items()}

    stare = po_piscu(SUCI["stare"])
    nove = po_piscu(SUCI["nove"])
    suci_n = [load(p) for p in SUCI_NASLOVA]
    nas = {}
    for s in suci_n:
        for o in s["ocjene"]:
            k = "nove" if o["pisac"].startswith("m13c_") else "stare"
            x = nas.setdefault(k, {}).setdefault(s["model"], [0, 0])
            x[0] += MN.prolazi(o)
            x[1] += 1
    return {"stare": stare, "nove": nove, "naslovi": nas}


CSS_KART = """
body{width:%(w)dpx;height:%(h)dpx;overflow:hidden;padding:50px 64px;display:flex;flex-direction:column;gap:20px}
h1{font-size:44px}
p{font-size:22px;line-height:1.45;color:#cfd8e0}
.big{display:flex;gap:16px}.big div{flex:1;background:#1a2230;border-radius:16px;padding:16px 18px}
.big b{display:block;font-size:40px;font-weight:900}.big span{font-size:17px;color:#9aa7b4;line-height:1.35;display:block}
ol{font-size:21px;line-height:1.45;color:#e9eef3;padding-left:30px}ol li{margin:6px 0}
"""


def kartica_uvod():
    return ("<div class='top'>PREGLED M13 · TEKSTOVI ZA OBJAVU NA PRAVOM GOVORU</div>"
            "<h1>Bi li ove tekstove objavio uz najviše sitne izmjene?</h1>"
            "<p>Tri isječka iz dema M12 (govori hrvatskih zastupnika u Europskom parlamentu). Za svaki je zaseban "
            "Claude dobio samo Shofe i zadatak „napiši tekstove za objavu — Instagram, TikTok, YouTube Shorts“, kao "
            "kod tebe. Lijevo isječak, desno Instagram tekst dvaju pisaca s novim uputama.</p>"
            "<p>Usporedba sa starim uputama i sve tri mreže su na slikama <b>M13_K4.png</b>, <b>M13_K3.png</b>, "
            "<b>M13_K9.png</b>.</p>")


def kartica_kraj(rez):
    def raspon(d):
        sve = sorted(x for v in d.values() for x in v)
        return f"{sve[0]}–{sve[-1]}" if sve[0] != sve[-1] else f"{sve[0]}"

    sonnet_stare = [x for a, v in rez["stare"].items() if "sonnet" in a for x in v]
    ns = rez["naslovi"]
    nas_st = " i ".join(f"{a}/{b}" for a, b in ns.get("stare", {}).values())
    nas_nv = " i ".join(f"{a}/{b}" for a, b in ns.get("nove", {}).values())
    return ("<div class='top'>PREGLED M13 · REZULTAT MJERENJA</div><h1>Što kaže zaseban Claude kao ti</h1>"
            "<div class='big'>"
            f"<div><b class='ne'>{raspon(rez['stare'])} / 3</b><span>stare upute: isječaka koje bi objavio bez "
            f"ijedne netočnosti, po piscu i sucu (Sonnet {max(sonnet_stare)} / 3)</span></div>"
            f"<div><b class='ok'>{raspon(rez['nove'])} / 3</b><span>nove upute (0.99.7): četiri nova pisca, dva "
            "nova suca</span></div>"
            f"<div><b class='ok'>{nas_nv}</b><span>naslov i hook isječka s novim uputama (stari: {nas_st})"
            "</span></div></div>"
            "<p>Pitanja za tebe (issue „Pregled M13“):</p><ol>"
            "<li>Koji tekst bi objavio — stari, novi Sonnet ili novi Opus? Što bi promijenio?</li>"
            "<li>Je li „Hrvatski zastupnik u EP-u…“ na svakoj mreži presuho? Dok ne kažeš, ostaje.</li>"
            "<li>Hook na isječku: doslovne riječi govornika u navodnicima ili kratka rečenica o temi?</li></ol>")


def snimi(kartice, out_dir, size, css_extra, full=False):
    from playwright.sync_api import sync_playwright
    css = (CSS % {"f": FONTS.resolve().as_uri(), "w": size[0], "h": size[1]}) + css_extra
    paths = []
    out_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": size[0], "height": size[1]})
        for i, (ime, body) in enumerate(kartice):
            f = out_dir / f"{ime}.html"
            f.write_text(f"<!doctype html><meta charset='utf-8'><style>{css}</style><body>{body}</body>",
                         encoding="utf-8")
            pg.goto(f.resolve().as_uri())
            pg.wait_for_timeout(200)
            png = out_dir / f"{ime}.png"
            pg.screenshot(path=str(png), full_page=full)
            paths.append(png)
        b.close()
    return paths


# ---------------------------------------------------------------- video
def ff(*args, cwd=None):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True, cwd=cwd)


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def isjecci_u_m12(trajanje_m12=None):
    """[(id, od, do)] isječaka u demo/M12_isjecci.mp4: uvod 6 s, pa za svaki kartica 5 s + isječak, kraj 6 s."""
    k = kontekst()
    t = KARTICA_M12_RUB
    out = []
    for cid in ISJECCI:
        t += KARTICA_M12
        d = k[cid]["render"]["trajanje"]
        out.append((cid, round(t, 3), round(t + d, 3)))
        t += d
    t += KARTICA_M12_RUB
    if trajanje_m12 is not None and abs(trajanje_m12 - t) > 0.6:
        raise SystemExit(f"demo M12 traje {trajanje_m12:.1f} s, očekivano {t:.1f} s — drugi video?")
    return out


def dio_kartica(png, sekundi, out):
    ff("-loop", "1", "-framerate", "30", "-t", sekundi, "-i", png, "-f", "lavfi", "-t", sekundi,
       "-i", "anullsrc=r=48000:cl=stereo", "-vf", f"scale={W}:{H},fade=in:d=0.25", "-shortest", *ENC, out)


def dio_isjecka(m12, od, do, png, out):
    d = do - od
    fc = (f"[0:v]scale={W}:{H}[bg];[1:v]scale={LW}:{H},setsar=1[c];[bg][c]overlay=0:0:shortest=1,"
          f"fade=in:d=0.2,fade=out:st={d - 0.25:.3f}:d=0.25[v]")
    ff("-loop", "1", "-framerate", "30", "-i", png, "-ss", f"{od + 0.05:.3f}", "-t", f"{d - 0.1:.3f}", "-i", m12,
       "-filter_complex", fc, "-map", "[v]", "-map", "1:a",
       "-af", f"afade=in:d=0.15,afade=out:st={d - 0.35:.3f}:d=0.25", *ENC, out)


def spoji(dijelovi, out, rad):
    lst = rad / "dijelovi.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in dijelovi), encoding="utf-8")
    ff("-f", "concat", "-safe", "0", "-i", lst.name, "-c", "copy", "-movflags", "+faststart", Path(out).resolve(),
       cwd=rad)


def provjeri_velicinu(p):
    mb = Path(p).stat().st_size / 1e6
    if mb > MAX_MB:
        raise SystemExit(f"{Path(p).name}: {mb:.1f} MB > {MAX_MB} MB")
    return mb


def slike(rad):
    """demo/M13_<id>.png — cijela usporedba po isječku."""
    stranice = [(f"M13_{cid}", stranica_isjecka(cid, i, len(ISJECCI))) for i, cid in enumerate(ISJECCI, 1)]
    png = snimi(stranice, rad / "slike", (2200, 900), CSS_STR, full=True)
    out = []
    for p in png:
        dst = DEMO / p.name
        shutil.copy(p, dst)
        out.append(dst)
    return out


def video(m12, radna=None):
    m12 = Path(m12).resolve()
    rad = Path(radna) if radna else Path(tempfile.mkdtemp(prefix="demo_m13_"))
    rad.mkdir(parents=True, exist_ok=True)
    DEMO.mkdir(exist_ok=True)
    pngs = slike(rad)
    css_vid = CSS_VID % {"w": W, "h": H, "l": LW + 34, "lw": LW}
    kadrovi = snimi([(f"kadar_{cid}", kadar_isjecka(cid, i, len(ISJECCI))) for i, cid in enumerate(ISJECCI, 1)],
                    rad / "kadrovi", (W, H), css_vid)
    kart = snimi([("uvod", kartica_uvod()), ("kraj", kartica_kraj(rezultati()))], rad / "kartice", (W, H),
                 CSS_KART)
    dijelovi = [rad / "k_uvod.mp4"]
    dio_kartica(kart[0], 8, dijelovi[0])
    for (cid, od, do), png in zip(isjecci_u_m12(dur(m12)), kadrovi):
        d = rad / f"v_{cid}.mp4"
        dio_isjecka(m12, od, do, png, d)
        dijelovi.append(d)
    kraj = rad / "k_kraj.mp4"
    dio_kartica(kart[1], 12, kraj)
    dijelovi.append(kraj)
    out = DEMO / "M13_tekstovi.mp4"
    spoji(dijelovi, out, rad)
    print(f"{out.name}: {provjeri_velicinu(out):.1f} MB, {dur(out):.0f} s")
    for p in pngs:
        print(p.name)
    return out, pngs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("video")
    v.add_argument("m12")
    v.add_argument("--radna")
    sub.add_parser("slike")
    a = ap.parse_args(argv)
    if a.cmd == "video":
        video(a.m12, a.radna)
    else:
        rad = Path(tempfile.mkdtemp(prefix="demo_m13_"))
        DEMO.mkdir(exist_ok=True)
        for p in slike(rad):
            print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
