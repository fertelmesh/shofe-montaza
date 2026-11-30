"""Demo za pregled prekretnice M6 (Shofe stranica) → demo/ (videi ≤ 8 MB, slike).

  python tests/make_demo_m6.py                 sve
  python tests/make_demo_m6.py --radna MAPA    radna mapa ostaje (za provjeru); --samo-demo: samo snimi stranicu

Projekti kao na Markovu laptopu (sve izmišljeno, sintetski glasovi, nacrtane osobe):
  * „SF klima čišćenje" — reel (iz demo M5): 8 rečenica, render v1
  * „SF klima ljeto" — tek pripremljen reel (transkript i plan, bez rendera)
  * „Sunčani4M ep12" — epizoda iz demo M4: tri kamere i diktafon, pjesma benda, špice, poglavlja, isječci
    (tri odobrena i renderirana, ostali čekaju Marka)

Stranica (`stranica.py`) radi kao na laptopu (127.0.0.1, vlastiti proces); Chromium (Playwright) klikće po njoj i
snima ekran. Claudea glumi skripta: kad Marko na stranici napiše naredbu, skripta napravi isto što bi Claude
(`naredbe.py radim` → `uredi.py` → `render.py` → `naredbe.py gotovo`). Dugo čekanje (render) se u videu ubrza
(piše „×8" u kutu).

Što nastaje:
  demo/M6_reel.mp4       početna s projektima → reel: video, valni oblik i tišine, naredba „makni ovu rečenicu" uz
                         trenutak koji gledaš → Claude napravi v2 → gumb Brzi pregled s trakom napretka
  demo/M6_epizoda.mp4    epizoda: trake (tko govori, kamera, pjesma, teme/poglavlja), klik na kameru = ista sekunda,
                         kartice isječaka (pusti, odobri, odbij, vrati s napomenom, tekstovi za mreže),
                         render odobrenih isječaka s gumba
  demo/M6_pocetna.png, M6_reel.png, M6_epizoda.png, M6_mobitel.png   slike stranice

Treba ffmpeg, espeak-ng, opencv-python-headless, Pillow i Playwright s Chromiumom (~20 min na 2 jezgre).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_m2 as M2  # noqa: E402  (run, ff, load, save)
import make_demo_m4 as M4  # noqa: E402  (epizoda s kamerama, isječci)
import make_demo_m5 as M5  # noqa: E402  (reel s nacrtanom osobom)

ROOT, DEMO, SCRIPTS = M2.ROOT, M2.DEMO, M2.SCRIPTS
run, load, save, ff = M2.run, M2.load, M2.save, M2.ff
MAX_MB = M2.MAX_MB

REEL = "SF klima čišćenje"
REEL2 = "SF klima ljeto"
EPIZODA = "Sunčani4M ep12"
LJETO = [("Ljeti klimu ne stavljajte na šesnaest stupnjeva.", 0.7),
         ("Razlika od vani smije biti najviše osam stupnjeva.", 0.7),
         ("Tako manje trošite i ne prehladite se.", 0.6)]
MAKNI = "Nekad sam to radio cijelo jutro."          # rečenica koju Marko na stranici kaže maknuti
# Tekstovi za objavu odobrenih isječaka epizode (Claude ih piše po pravilima mreža; ovdje unaprijed napisani).
OBJAVA = {
    "greska": {
        "instagram": {"opis": "Jeftina klima može vas skupo koštati. ❄️\n\nLoše ugrađena troši dvostruko više struje. "
                              "Prije kupnje pitajte tko ugrađuje i daje li garanciju na ugradnju.\n\nSpremi za ljeto "
                              "i pošalji nekome tko kupuje klimu.", "hashtagovi": ["#klima", "#ugradnjaklime"]},
        "tiktok": {"opis": "Ovu grešku radi skoro svatko tko kupuje klimu 😬 Jesi li ti pitao tko ugrađuje?",
                   "hashtagovi": ["#klima", "#savjeti", "#ljeto"]},
        "youtube": {"naslov": "Najveća greška kod kupnje klime (nije cijena)",
                    "opis": "Loše ugrađena klima troši dvostruko više struje. Što pitati prije kupnje — iz "
                            "Sunčani4M podcasta.", "hashtagovi": ["#klima", "#shorts"]},
    },
    "klima": {
        "instagram": {"opis": "Dva tjedna čekanja na klimu, a vani 35 °C. 🥵\n\nU Kutini smo ovo ljeto ugradili "
                              "dvjesto klima — naručite na vrijeme, ne u srpnju.\n\nOznači nekoga tko još čeka.",
                      "hashtagovi": ["#klima", "#ljeto"]},
        "tiktok": {"opis": "Koliko si ti čekao na klimu? 🥵", "hashtagovi": ["#klima", "#ljeto", "#kutina"]},
        "youtube": {"naslov": "Dva tjedna čekanja na klimu po vrućini",
                    "opis": "Zašto ljeti na klimu čekate tjednima i kad je naručiti.", "hashtagovi": ["#shorts"]},
    },
    "pjesma": {
        "instagram": {"opis": "Bend Kutina uživo na stražnjem sjedalu Renaulta 4. 🎸\n\nCijela epizoda na YouTubeu "
                              "i Spotifyju.\n\nPošalji nekome s kim bi pjevao na semaforu.",
                      "hashtagovi": ["#zivaglazba", "#renault4"]},
        "tiktok": {"opis": "Koncert u Renaultu 4 🎶 Bi li otvorio prozor i pjevao s nama?",
                   "hashtagovi": ["#renault4", "#glazba", "#podcast"]},
        "youtube": {"naslov": "Ljeto u Renaultu — bend Kutina uživo | Sunčani4M",
                    "opis": "Refren uživo na stražnjem sjedalu Renaulta 4.", "hashtagovi": ["#renault4", "#shorts"]},
    },
}
NASLOVNA = {"greska": "NAJVEĆA *GREŠKA* S KLIMOM", "klima": "DVA TJEDNA *BEZ KLIME*", "pjesma": "BEND U *RENAULTU*"}


# ------------------------------------------------------------------ projekti
def reel(base, proj, recenice, klip, stil):
    """Markov reel kao na laptopu: snimka u svojoj mapi, prepare → transkript → analiza → plan (bez rendera)."""
    clips = base / f"Snimke {proj.name}"
    clips.mkdir(parents=True, exist_ok=True)
    rad = base / "tts"
    rad.mkdir(exist_ok=True)
    words = M5.napravi_snimku("marko", recenice, rad, clips / klip)
    run("prepare.py", clips, "--out", proj)
    save(proj / "transcript.json", {"language": "hr", "model": "mock", "words": words})
    run("analyze.py", proj, check=False)
    run("plan.py", proj, "--stil", stil, "--prepisi")
    return proj


def objava_isjecaka(ep, ids):
    """Kao Claude nakon rendera isječaka: serija, tekstovi za mreže i naslovne za odobrene isječke."""
    run("objava.py", "serija", "Sunčani4M", "--hashtagovi", "#suncani4m,#kutina",
        "--potpis", "Sunčani4M · podcast iz Renaulta 4, Kutina")
    odobreni = ",".join(ids[o] for o in OBJAVA)
    run("objava.py", ep, odobreni, "--serija", "Sunčani4M", check=False)
    ob = load(ep / "objava.json")
    for o, mreze in OBJAVA.items():
        vid = next(k for k in ob["videi"] if k.startswith(ids[o]))
        ob["videi"][vid]["mreze"] = json.loads(json.dumps(mreze))
    save(ep / "objava.json", ob)
    r = run("objava.py", ep, odobreni, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    for o in OBJAVA:
        run("naslovna.py", ep, ids[o], "--tekst", NASLOVNA[o])


def napravi_projekte(base):
    """Tri projekta u mapi Videi (kao na laptopu: jedna mapa s projektima)."""
    videi = base / "Videi"
    videi.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    proj = reel(base, videi / REEL, M5.MARKO, "IMG_4471.MOV.mp4", "suncani")
    run("render.py", proj)
    print(f"  reel: {time.time() - t0:.0f} s", flush=True)
    reel(base, videi / REEL2, LJETO, "IMG_4502.MOV.mp4", "udarno")         # još bez rendera
    ep, snim, blokovi, pjesma, log = M4.napravi_projekt(videi)
    ids, _ = M4.isjecci(ep, blokovi)
    objava_isjecaka(ep, ids)
    print(f"  sve: {time.time() - t0:.0f} s", flush=True)
    return {"videi": str(videi), "reel": str(proj), "reel2": str(videi / REEL2), "ep": str(ep), "ids": ids}



# ------------------------------------------------------------------ snimanje stranice
VW, VH = 1440, 900                 # prozor preglednika (tri stupca)
FPS = 25
# Natpis (što se upravo radi), kursor i oznaka ubrzanja — dodani u stranicu samo za snimku.
DEMO_JS = r"""
(() => {
  const css = `
  #demoKursor{position:fixed;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;z-index:100000;
    pointer-events:none;background:rgba(239,68,68,.35);border:2px solid rgba(239,68,68,.95);left:-50px;top:-50px}
  .demoKlik{position:fixed;width:16px;height:16px;margin:-8px 0 0 -8px;border-radius:50%;z-index:99999;
    pointer-events:none;border:3px solid #ef4444;animation:demoKlik .5s ease-out forwards}
  @keyframes demoKlik{to{transform:scale(3.2);opacity:0}}
  #demoBrzo{position:fixed;right:18px;top:70px;z-index:99999;pointer-events:none;background:#f59e0b;color:#111;
    font:700 22px system-ui,sans-serif;border-radius:10px;padding:6px 12px;display:none}`;
  function init() {
    if (document.getElementById('demoKursor')) return;
    const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
    for (const id of ['demoKursor', 'demoBrzo']) {
      const d = document.createElement('div'); d.id = id; document.body.appendChild(d);
    }
    addEventListener('mousemove', e => { const k = document.getElementById('demoKursor');
      k.style.left = e.clientX + 'px'; k.style.top = e.clientY + 'px'; }, true);
    addEventListener('mousedown', e => { const r = document.createElement('div'); r.className = 'demoKlik';
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px'; document.body.appendChild(r);
      setTimeout(() => r.remove(), 600); }, true);
  }
  // put projekta u zaglavlju: radna mapa demoa je duga i nebitna → „…/Videi/<projekt>"
  new MutationObserver(() => { const p = document.getElementById('put');
    if (p && p.textContent.includes('/Videi/') && !p.textContent.startsWith('…'))
      p.textContent = '…' + p.textContent.slice(p.textContent.indexOf('/Videi/')); })
    .observe(document, {subtree: true, childList: true, characterData: true});
  window.__brzo = t => { init(); const b = document.getElementById('demoBrzo');
    b.textContent = t || ''; b.style.display = t ? 'block' : 'none'; };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
"""
BAR = 120                          # traka s natpisom ispod stranice (ne prekriva stranicu)
FONT = "Montserrat"


def ass_tekst(html):
    """<b>…</b> → žuto isticanje u ASS-u; ostalo običan tekst."""
    t = html.replace("{", "(").replace("}", ")").replace("\\n", " ")
    return t.replace("<b>", r"{\c&H24BFFB&}").replace("</b>", r"{\c&HFFFFFF&}")


def natpisi_ass(natpisi, kraj, w=VW, h=VH):
    """[(t, naslov, tekst)] → ASS: svaki natpis traje do sljedećeg (prazan naslov = bez natpisa)."""
    def ts(t):
        t = max(0.0, t)
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"
    out = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h + BAR}", "",
           "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
           "Alignment, MarginL, MarginR, MarginV, Encoding",
           f"Style: N,{FONT} ExtraBold,30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,0,"
           "7,28,28,0,1",
           f"Style: T,{FONT} SemiBold,22,&H00D1D5DB,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,"
           "7,28,28,0,1", "",
           "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for i, (t, naslov, tekst) in enumerate(natpisi):
        do = natpisi[i + 1][0] if i + 1 < len(natpisi) else kraj
        if not naslov or do - t < 0.05:
            continue
        y = h + (22 if tekst else 40)
        out.append(f"Dialogue: 0,{ts(t)},{ts(do)},N,,0,0,0,,{{\\pos(28,{y})}}{ass_tekst(naslov)}")
        if tekst:
            out.append(f"Dialogue: 0,{ts(t)},{ts(do)},T,,0,0,0,,{{\\pos(28,{y + 44})}}{ass_tekst(tekst)}")
    return "\n".join(out) + "\n"



class Snimka:
    """Playwright stranica + vremenske oznake za ubrzane dijelove snimke."""

    def __init__(self, pg):
        self.pg = pg
        self.t0 = time.monotonic()
        self.brzi = []          # (od, do, faktor) u sekundama snimke
        self.natpisi = []       # (t, naslov, tekst): traka ispod stranice
        self._brzo = None

    def t(self):
        return time.monotonic() - self.t0

    def cap(self, naslov, tekst=""):
        self.natpisi.append((self.t(), naslov, tekst))

    def bez_natpisa(self):
        self.natpisi.append((self.t(), "", ""))

    def cekaj(self, s):
        self.pg.wait_for_timeout(int(s * 1000))

    def brzo(self, faktor):
        self.pg.evaluate("t => window.__brzo(t)", f"×{faktor}")
        self._brzo = (self.t() + 0.15, faktor)

    def normalno(self):
        if self._brzo:
            od, f = self._brzo
            self.brzi.append((od, self.t() - 0.1, f))
            self._brzo = None
        self.pg.evaluate("window.__brzo('')")

    def pomakni(self, x, y, koraka=18):
        self.pg.mouse.move(x, y, steps=koraka)
        self.cekaj(0.15)

    def klik(self, sel, dx=0.5, dy=0.5, pauza=0.5):
        loc = self.pg.locator(sel).first
        loc.scroll_into_view_if_needed()
        b = loc.bounding_box()
        self.pomakni(b["x"] + b["width"] * dx, b["y"] + b["height"] * dy)
        self.pg.mouse.down()
        self.pg.mouse.up()
        self.cekaj(pauza)

    def pisi(self, sel, tekst):
        self.klik(sel, pauza=0.2)
        self.pg.keyboard.type(tekst, delay=70)

    def video(self, js):
        return self.pg.evaluate(f"(() => {{ const v = document.querySelector('#video'); {js} }})()")

    def skoci(self, t, pusti=False):
        self.video(f"v.currentTime = {t:.3f}; " + ("v.play();" if pusti else "v.pause();"))
        self.cekaj(0.3)


def vrijeme_recenice(proj, recenica, verzija=None):
    """Početak i kraj rečenice iz transkripta u vremenu gotovog videa (za klik na pravo mjesto)."""
    sys.path.insert(0, str(SCRIPTS))
    import render
    words = load(proj / "transcript.json")["words"]
    edit = load(proj / ("verzije/edit_v%d.json" % verzija if verzija else "edit.json"))
    pj = load(proj / "project.json")
    cuts, _, _ = render.build_cuts(words, edit, render.resolve_style(edit), pj["fps"], pj["duration"])
    prva, zadnja = recenica.split()[0], recenica.split()[-1]
    i = next(k for k, w in enumerate(words) if w["w"] == prva and words[k + len(recenica.split()) - 1]["w"] == zadnja)
    a, b = words[i]["s"], words[i + len(recenica.split()) - 1]["e"]
    return render.to_out(a, cuts), render.to_out(b, cuts), a, b


def pricekaj_posao(sn, faktor, timeout=900):
    """Gumb sa stranice: pričekaj kraj posla (ubrzano u snimci)."""
    pg = sn.pg
    pg.wait_for_selector(".posao.radi", timeout=20000)
    sn.cekaj(2.5)
    sn.brzo(faktor)
    pg.wait_for_selector(".posao.gotovo, .posao.greska, .posao.zaustavljeno", timeout=timeout * 1000)
    sn.normalno()
    if pg.locator(".posao.greska").count():
        raise RuntimeError("posao sa stranice nije uspio: " + pg.text_content("#posao"))


def claude_naredba(sn, proj, nid):
    """Ono što bi Claude napravio na „napravi što sam napisao na stranici": radim → uredi.py → render → gotovo."""
    pg = sn.pg
    run("naredbe.py", "radim", nid)
    pg.wait_for_function(f"document.querySelector('#naredbeLista li[data-id={nid}] .st').textContent === 'Claude radi'",
                         timeout=15000)
    sn.cekaj(1.5)
    sn.brzo(8)
    r = run("uredi.py", proj, "makni", "--od", MAKNI).stdout
    run("render.py", proj)
    v = max(int(f.stem.split("_v")[1]) for f in proj.glob("reel_v*.mp4") if f.stem.split("_v")[1].isdigit())
    a, b = vrijeme_recenice(proj, MAKNI, verzija=v - 1)[:2]
    odg = (f"Maknuo sam „{MAKNI}” ({a // 60:.0f}:{a % 60:04.1f}–{b // 60:.0f}:{b % 60:04.1f} u v{v - 1}). "
           f"Nova verzija v{v}.")
    run("naredbe.py", "gotovo", nid, odg)
    pg.wait_for_selector(f"#naredbeLista li[data-id={nid}].gotovo", timeout=15000)
    pg.wait_for_selector(f"#videi li[data-f='reel_v{v}.mp4']", timeout=15000)
    sn.normalno()
    return v, r


def demo_reel(sn, s, slike):
    pg = sn.pg
    proj = Path(s["reel"])
    pg.wait_for_selector(".pk")
    sn.cekaj(0.8)
    sn.cap("Shofe stranica: <b>svi projekti</b> na jednom mjestu",
           "Otvori je Claudeu riječima „otvori Shofe” — radi samo na tvom laptopu (127.0.0.1).")
    sn.cekaj(3.5)
    pg.screenshot(path=str(slike / "M6_pocetna.png"))
    sn.pisi("#trazi", "klima")
    sn.cekaj(1.2)
    pg.fill("#trazi", "")
    sn.cekaj(0.6)
    sn.klik(f".pk:has-text('{REEL}')", pauza=0.2)
    pg.wait_for_selector("#naredbaTekst")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    pg.wait_for_function("document.querySelector('#tisineInfo').textContent.includes('tišin')")
    sn.cap("Projekt u tri stupca",
           "lijevo materijali (snimke, verzije, datoteke) · sredina video s <b>valnim oblikom i tišinama</b> · "
           "desno isječci")
    sn.cekaj(4)
    sn.video("v.play();")
    sn.cap("Valni oblik: cijela snimka gore, uvećani dio ispod", "Klik na valni oblik skoči na to mjesto.")
    sn.cekaj(2.5)
    box = pg.locator("#valCijeli").bounding_box()
    sn.pomakni(box["x"] + box["width"] * 0.62, box["y"] + box["height"] / 2)
    pg.mouse.down(); pg.mouse.up()
    sn.cekaj(2.5)
    sn.video("v.pause();")
    sn.cap("Izvorna snimka: <b>tišine</b> su osjenčane", "Gumbi „tišina ›” skaču s jedne na drugu.")
    sn.klik("#videi li:has-text('Izvorna snimka')", pauza=0.3)
    pg.wait_for_function("document.querySelector('#video').src.endsWith('/source.mp4')")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    sn.skoci(0.0)
    sn.cekaj(1.2)
    for _ in range(3):
        sn.klik("#sljedeca", pauza=1.2)
    sn.klik("#videi li[data-f='reel_v1.mp4']", pauza=0.3)
    pg.wait_for_function("document.querySelector('#video').src.endsWith('/reel_v1.mp4')")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    # naredba uz trenutak koji gledaš
    a, b, _, _ = vrijeme_recenice(proj, MAKNI, verzija=1)
    sn.skoci(a - 0.2, pusti=True)
    sn.cap("Gledaš rečenicu koju ne želiš…", f"„{MAKNI}”")
    sn.cekaj(max(1.5, b - a + 0.2))
    sn.video("v.pause();")
    sn.skoci(a + (b - a) / 2)
    sn.cap("…i napišeš naredbu <b>običnim riječima</b>",
           "Uz naredbu ide video i trenutak koji gledaš, pa „ova rečenica” ima značenje.")
    sn.pisi("#naredbaTekst", "makni ovu rečenicu")
    sn.cekaj(0.8)
    sn.klik("#naredbaPosalji", pauza=0.3)
    pg.wait_for_selector("#naredbeLista li[data-id=N1]")
    sn.cekaj(2.5)
    pg.screenshot(path=str(slike / "M6_reel.png"))
    sn.cap("Claudeu kažeš: <b>„napravi što sam napisao na stranici”</b>",
           "Claude napravi naredbu (uredi.py + render) i odgovori na stranici; nova verzija se sama pojavi.")
    sn.cekaj(2.5)
    v, _ = claude_naredba(sn, proj, "N1")
    sn.cekaj(3)
    sn.cap(f"Nova verzija v{v} je u materijalima", "Klik je pusti — rečenica je maknuta.")
    sn.klik(f"#videi li[data-f='reel_v{v}.mp4']", pauza=0.5)
    pg.wait_for_function(f"document.querySelector('#video').src.endsWith('/reel_v{v}.mp4')")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    a2 = vrijeme_recenice(proj, M5.MARKO[3][0], verzija=v)[0]
    sn.skoci(a2, pusti=True)
    sn.cekaj(5)
    sn.video("v.pause();")
    # gumb bez Claudea
    sn.cap("Neke stvari ne trebaju Claudea: <b>Render</b>, <b>Brzi pregled</b>, <b>render odobrenih isječaka</b>",
           "Traka pokazuje fazu, postotak i koliko još; ■ Zaustavi prekida.")
    sn.cekaj(2)
    sn.klik("#radnje .radnja[data-v=pregled]", pauza=0.2)
    pricekaj_posao(sn, 6)
    sn.cekaj(2.5)
    sn.cap("Gotovo: gumb ▶ pusti novi video")
    sn.klik("#posao .rez button", pauza=0.5)
    sn.video("v.play();")
    sn.cekaj(3.5)
    sn.video("v.pause();")
    sn.bez_natpisa()
    sn.cekaj(0.5)


def demo_epizoda(sn, s, slike):
    pg = sn.pg
    ep = Path(s["ep"])
    pg.wait_for_selector(".pk")
    sn.cekaj(0.5)
    sn.klik(f".pk:has-text('{EPIZODA}')", pauza=0.2)
    pg.wait_for_selector("#izvori li")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    pg.wait_for_function("!document.querySelector('#trDio').hidden")
    sn.cap("Epizoda Sunčani4M", "Lijevo <b>kamere i zvuk</b> iz sinkronizacije: uloga, kad je koja krenula.")
    sn.cekaj(4)
    # trenutak u razgovoru, trake
    t = vrijeme_razgovora(ep)
    sn.skoci(t, pusti=True)
    sn.cap("Ispod valnog oblika: <b>tko govori</b>, koja je <b>kamera</b> u programu, <b>pjesma</b>, "
           "<b>poglavlja</b>", "Prijeđi mišem preko traka za opis.")
    sn.cekaj(2)
    box = pg.locator("#trDio").bounding_box()
    for fx in (0.3, 0.45, 0.6):
        sn.pomakni(box["x"] + box["width"] * fx, box["y"] + 6, koraka=12)
        sn.cekaj(1.1)
    sn.video("v.pause();")
    pg.screenshot(path=str(slike / "M6_epizoda.png"))
    sn.cap("Klik na kameru: <b>ista sekunda</b> u originalnoj snimci",
           "Na kameri piše njezino vrijeme — krenula je u drugom trenutku, Shofe to preračuna.")
    sn.klik("#izvori li:has-text('MVI_2203')", pauza=0.3)
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    sn.cekaj(2.5)
    sn.klik("#izvori li:has-text('GOPR0412')", pauza=0.3)
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    sn.cekaj(2.5)
    sn.cap("…i natrag u gotovu epizodu, na isto mjesto")
    sn.klik("#videi li[data-f='reel_v1.mp4']", pauza=0.3)
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    sn.video("v.play();")
    sn.cekaj(2.5)
    sn.video("v.pause();")
    # kartice isječaka
    kartice(sn, ep)
    sn.bez_natpisa()
    sn.cekaj(0.5)


def vrijeme_razgovora(ep):
    """Sredina drugog poglavlja gotove epizode (razgovor iza uvodne špice, kamere se izmjenjuju)."""
    f = ep / "reel_v1.chapters.json"
    p = load(f).get("chapters") if f.exists() else None
    if p and len(p) > 2:
        return (p[1]["startTime"] + p[1]["endTime"]) / 2
    return 45.0


def kartice(sn, ep):
    pg = sn.pg
    data = load(ep / "isjecci.json")["isjecci"]
    odobreni = [c["id"] for c in data if c.get("status") == "odobren"]
    ostali = [c["id"] for c in data if c.get("status") != "odobren"]
    pg.locator("#isjecci").scroll_into_view_if_needed()
    sn.cap("Kartice isječaka", "Ocjena i razlog od Claudea, naslovna, tekstovi za mreže; ▶ pusti isječak.")
    k = odobreni[0]
    sn.klik(f".kartica[data-id={k}] .pusti", pauza=0.3)
    sn.cekaj(3)
    sn.video("v.pause();")
    if pg.locator(f".kartica[data-id={k}] details.tekstovi summary").count():
        sn.cap("Tekstovi za mreže i naslovna na kartici", "Naslov i opis po mreži, gumb Kopiraj.")
        sn.klik(f".kartica[data-id={k}] details.tekstovi summary", pauza=1.5)
        sn.klik(f".kartica[data-id={k}] .tabovi button[data-m=youtube]", pauza=1.5)
        sn.klik(f".kartica[data-id={k}] .polje .kopiraj", pauza=1.5)
        sn.klik(f".kartica[data-id={k}] details.tekstovi summary", pauza=0.6)
    s_hookom = [c["id"] for c in data if c.get("status") != "odobren" and c.get("hook")]
    bez = [c for c in ostali if c not in s_hookom]
    if s_hookom and bez and len(odobreni) > 1:
        a, b, c = s_hookom[0], bez[0], odobreni[-1]
        sn.cap("<b>Odobri</b>, <b>odbij</b> ili <b>vrati Claudeu s napomenom</b>",
               "Isto kao da si to rekao Claudeu; odluka ide u isjecci.json.")
        sn.klik(f".kartica[data-id={a}] .odobri", pauza=1.2)
        sn.klik(f".kartica[data-id={b}] .odbaci", pauza=1.2)
        sn.klik(f".kartica[data-id={c}] .napisi", pauza=0.4)
        sn.pisi(f".kartica[data-id={c}] textarea", "počni od pitanja, bez uvoda")
        pg.keyboard.press("Control+Enter")
        pg.wait_for_selector(f".kartica[data-id={c}].vraceno")
        sn.cekaj(2.5)
    sn.cap("Render odobrenih isječaka — s gumba", "Svaki odobreni isječak u isjecci/, s titlovima, hookom i "
           "naslovnom.")
    sn.klik("#radnje .radnja[data-v=isjecci]", pauza=0.2)
    pricekaj_posao(sn, 16, timeout=1800)
    sn.cekaj(2.5)
    if pg.locator("#posao .rez button").count():
        sn.cap("Gotovo: ▶ pusti isječak 9:16")
        sn.klik("#posao .rez button", pauza=0.5)
        pg.evaluate("scrollTo({top: 0, behavior: 'smooth'})")
        sn.cekaj(0.8)
        sn.video("v.play();")
        sn.cekaj(4.5)
        sn.video("v.pause();")


def demo_mobitel(b, base_url, s, slike):
    ctx = b.new_context(viewport={"width": 420, "height": 900}, device_scale_factor=2, bypass_csp=True)
    pg = ctx.new_page()
    pg.goto(base_url + "/")
    pg.wait_for_selector(".pk")
    pg.locator(f".pk:has-text('{REEL}')").click()
    pg.wait_for_selector("#video")
    pg.wait_for_function("document.querySelector('#video').readyState >= 1")
    pg.wait_for_timeout(1000)
    pg.screenshot(path=str(slike / "M6_mobitel.png"))
    ctx.close()


def u_mp4(webm, out, brzi, natpisi=()):
    """Snimka preglednika → mp4 (H.264) s trakom natpisa ispod stranice, ubrzani dijelovi (setpts), ≤ 8 MB."""
    d = M2.dur(webm)
    rad = webm.parent
    w, h = demo_velicina(webm)
    (rad / "fonts").mkdir(exist_ok=True)
    for f in (ROOT / "shofe-montaza" / "fonts").glob(f"{FONT}-*.ttf"):
        shutil.copy(f, rad / "fonts" / f.name)
    (rad / "natpisi.ass").write_text(natpisi_ass(list(natpisi), d, w, h), encoding="utf-8")
    dijelovi, t = [], 0.0
    for od, do, f in sorted(brzi):
        if od > t:
            dijelovi.append((t, od, 1))
        dijelovi.append((od, do, f))
        t = do
    dijelovi.append((t, d, 1))
    dijelovi = [x for x in dijelovi if x[1] - x[0] >= 0.05]
    n = len(dijelovi)
    fl = [f"[0:v]pad={w}:{h + BAR}:0:0:color=0x111827,subtitles=natpisi.ass:fontsdir=fonts,"
          f"split={n}" + "".join(f"[s{i}]" for i in range(n))]
    for i, (od, do, f) in enumerate(dijelovi):
        fl.append(f"[s{i}]trim={od:.3f}:{do:.3f},setpts=(PTS-STARTPTS)/{f},fps={FPS}[v{i}]")
    fl.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[out]")
    for crf in (26, 30, 34):
        ff("-i", webm.name, "-filter_complex", ";".join(fl), "-map", "[out]", "-c:v", "libx264", "-crf", str(crf),
           "-preset", "slow", "-tune", "stillimage", "-r", str(FPS), "-movflags", "+faststart", str(out.resolve()),
           cwd=rad)
        if out.stat().st_size <= MAX_MB * 1e6:
            break
    mb = out.stat().st_size / 1e6
    assert mb <= MAX_MB, f"{out.name} ima {mb:.1f} MB > {MAX_MB} MB"


def demo_velicina(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True)
    w, h = r.stdout.strip().split(",")[:2]
    return int(w), int(h)


def snimi_demo(base, s):
    from playwright.sync_api import sync_playwright
    # svaki put isto početno stanje (demo mijenja projekte: v2, odobreni isječci, naredbe)
    shutil.rmtree(base / "Videi", ignore_errors=True)
    shutil.copytree(base / "Videi_pocetno", base / "Videi")
    podaci = Path(os.environ["SHOFE_PODACI"])
    for f in ("naredbe.json", "posao.json", "stranica.json", "stranica_registar.json"):
        (podaci / f).unlink(missing_ok=True)
    rad = base / "snimka"
    shutil.rmtree(rad, ignore_errors=True)
    rad.mkdir()
    for f in DEMO.glob("M5_*"):        # stari demo ostaje u povijesti (link u demo/README.md)
        f.unlink()
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    srv = subprocess.Popen([sys.executable, str(SCRIPTS / "stranica.py"), s["videi"], "--posluzi", "--port",
                            str(port)], env=env, stdout=open(rad / "stranica.log", "w"), stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                import urllib.request
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "/", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--no-proxy-server", "--autoplay-policy=no-user-gesture-required"])
            for ime, fn in (("M6_reel", demo_reel), ("M6_epizoda", demo_epizoda)):
                vid = rad / ime
                ctx = b.new_context(viewport={"width": VW, "height": VH}, bypass_csp=True,
                                    record_video_dir=str(vid), record_video_size={"width": VW, "height": VH})
                try:
                    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=url)
                except Exception:  # noqa: BLE001
                    pass
                ctx.add_init_script(DEMO_JS)
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                sn = Snimka(pg)
                pg.goto(url + "/")
                fn(sn, s, DEMO)
                ctx.close()
                webm = next(vid.glob("*.webm"))
                u_mp4(webm, DEMO / f"{ime}.mp4", sn.brzi, sn.natpisi)
                print(f"  {ime}.mp4: {(DEMO / f'{ime}.mp4').stat().st_size / 1e6:.1f} MB, ubrzano {sn.brzi}",
                      flush=True)
                if errs:
                    print("  greške na stranici:", errs)
            demo_mobitel(b, url, s, DEMO)
            b.close()
    finally:
        srv.terminate()
        srv.wait(10)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--radna", type=Path, default=None, help="radna mapa (ostaje nakon kraja)")
    ap.add_argument("--samo-demo", action="store_true", help="radna mapa već ima projekte: samo snimi stranicu")
    ap.add_argument("--samo-projekti", action="store_true", help="samo napravi projekte (za provjeru)")
    a = ap.parse_args()
    if not shutil.which("espeak-ng"):
        sys.exit("Treba espeak-ng (sintetski govor): apt install espeak-ng")
    DEMO.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shofe demo m6 ") as tmp:
        base = a.radna or Path(tmp)
        os.environ["SHOFE_PODACI"] = str(base / "podaci")
        stanje = base / "stanje.json"
        if a.samo_demo and stanje.exists():
            s = load(stanje)
        else:
            if a.radna:
                shutil.rmtree(base, ignore_errors=True)
            base.mkdir(parents=True, exist_ok=True)
            s = napravi_projekte(base)
            save(stanje, s)
            shutil.copytree(base / "Videi", base / "Videi_pocetno", dirs_exist_ok=True)
        if a.samo_projekti:
            return
        snimi_demo(base, s)
    print("Gotovo →", DEMO)


if __name__ == "__main__":
    main()
