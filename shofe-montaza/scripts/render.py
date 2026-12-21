"""Korak 4: montaža prema edit.json → reel_vN.mp4

  python render.py shofe_projekt                 puni render (nova verzija)
  python render.py shofe_projekt --brzo          brzi pregled u pola rezolucije
  python render.py shofe_projekt --kadar 1,5,12  samo slike kadrova (sekunde gotovog reela) za provjeru izgleda
"""
import argparse
import bisect
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import efekti
import zvukovi
import grafika
import poluglas
import prijelazi
import smijeh
import spica
import titlovi
import verzije
from govornici import load_words
from common import (AAC_GOTOVO, FONTS_DIR, Stoperica, die, zbroj_izraza, ffmpeg, ffprobe, filter_script_args,
                    fmt_time, izbacena, je_kraj_recenice, load_json, load_style, norm_word, popravi_vrh, run,
                    veliko_prvo)

ZOOM = {"nema": None, "blago": (1.08, 1.6), "jako": (1.16, 0.7)}
MAX_PRIJELAZA = 100         # prijelazi se pripremaju zasebno i idu kao jedan ulaz: RAM ne raste s brojem
POS_FRAC = {"dolje": 0.24, "gore": 0.20}
POS_RE = re.compile(r"^\{\\an5\\pos\(\d+,-?\d+\)\}")   # mjesto komada titla (izbjegavanje lica)
POS_XY_RE = re.compile(r"^\{\\an5\\pos\((\d+),-?\d+\)")   # isto, x ostaje (kutija na spoju podcasta)


# ---------------------------------------------------------------- stil
def resolve_style(edit):
    import montaza
    st = load_style(edit.get("stil") or "suncani")
    montaza.primijeni(st, edit)       # stil montaže (ritam kamere): edit.montaza > zoom > stil
    acc = edit.get("boja")
    if acc:
        if st.get("hook_pozadina") == st["boja_isticanja"]:
            st["hook_pozadina"] = acc
        st["boja_isticanja"] = acc
        st["boja_naglaska"] = acc
        st["boja_trake"] = acc
    for k_edit, k_style in [("pozicija_titlova", "pozicija"), ("velika_slova", "velika_slova"),
                            ("zoom", "zoom"), ("boja_slike", "boja_slike"), ("traka_napretka", "traka_napretka")]:
        if edit.get(k_edit) is not None:
            st[k_style] = edit[k_edit]
    st["velicina"] = st["velicina"] * float(edit.get("velicina_titlova") or 1.0)
    st.setdefault("boja_naglaska", st["boja_isticanja"])
    st.setdefault("boja_trake", st["boja_isticanja"])
    return st


def ass_color(hexstr):
    h = hexstr.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    opacity = int(h[6:8], 16) if len(h) >= 8 else 255
    return f"&H{255 - opacity:02X}{b}{g}{r}".upper()


def ass_time(t):
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    cs = int(round((s - int(s)) * 100))
    s = int(s)
    if cs == 100:
        s, cs = s + 1, 0
    return f"{int(h)}:{int(m):02d}:{s:02d}.{cs:02d}"


def esc(t):
    return t.replace("\\", "/").replace("{", "(").replace("}", ")")


# ---------------------------------------------------------------- rezovi
def cut_spans(edit):
    """Izrezani dijelovi izvornog videa (`izrezi` u edit.json, upisuje ih uredi.py): [(od, do), ...]."""
    res = []
    for r in edit.get("izrezi") or []:
        a, b = float(r["od"]), float(r["do"])
        if b > a:
            res.append((a, b))
    return sorted(res)


def in_spans(t, spans):
    return any(a <= t < b for a, b in spans)


def subtract_spans(ranges, spans):
    out = []
    for a, b in ranges:
        parts = [[a, b]]
        for x, y in spans:
            nxt = []
            for p, q in parts:
                if y <= p or x >= q:
                    nxt.append([p, q])
                    continue
                if x > p:
                    nxt.append([p, x])
                if y < q:
                    nxt.append([y, q])
            parts = nxt
        out += parts
    return out


def align_tokens(tokens, wtexts):
    """Za svaki token (ispravljeni tekst iz edit.json) indeks riječi iz transkripta kojoj pripada."""
    if len(tokens) == len(wtexts):
        return list(range(len(tokens)))
    import difflib
    a = [norm_word(t) for t in tokens]
    b = [norm_word(w) for w in wtexts]
    owner = [None] * len(tokens)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                owner[i1 + k] = j1 + k
        elif op == "replace":
            for k in range(i2 - i1):
                owner[i1 + k] = j1 + min(int(k * (j2 - j1) / (i2 - i1)), j2 - j1 - 1)
    for k in range(len(owner)):  # umetnuti tokeni idu uz susjednu riječ
        if owner[k] is None:
            owner[k] = owner[k - 1] if k > 0 and owner[k - 1] is not None else None
    nxt = next((o for o in owner if o is not None), 0)
    return [o if o is not None else nxt for o in owner]


def words_in(words, od, do, starts=None):
    """Indeksi riječi unutar [od, do] (±10 ms). `starts` = početci riječi (ubrzanje za duge snimke)."""
    if starts is None or len(starts) != len(words):
        return [i for i, w in enumerate(words) if w["s"] >= od - 0.01 and w["e"] <= do + 0.01]
    res = []
    for i in range(bisect.bisect_left(starts, od - 0.01), len(words)):
        w = words[i]
        if w["s"] > do + 0.01:
            break
        if w["e"] <= do + 0.01:
            res.append(i)
    return res


def word_starts(words):
    """Početci riječi ako su poredane po vremenu (inače None → spori, ali sigurni put)."""
    st = [w["s"] for w in words]
    return st if all(a <= b for a, b in zip(st, st[1:])) else None


def song_spans(edit):
    """Pjesme (nastupi bendova) iz edit.json: (zadržane [(od, do, titlovi)], izbačene [(od, do)])."""
    keep, drop = [], []
    for n in edit.get("nastupi") or []:
        a, b = float(n["od"]), float(n["do"])
        if b <= a:
            continue
        if n.get("zadrzi", True):
            keep.append((a, b, bool(n.get("titlovi", False))))
        else:
            drop.append((a, b))
    return sorted(keep), sorted(drop)


# M14.2: afftdn (čišćenje šuma govora) vrati zvuk ZAKAŠNJEN za pola svog prozora (ffmpeg 6.1: 25 ms) i to ne
# nadoknađuje — govor je u svakom videu kasnio 25 ms za slikom (izmjereno bljeskom i tonom u lanac.yml). Kašnjenje
# se izmjeri jednom po procesu (ovisi o inačici ffmpega) i oduzme: apad na kraju, atrim na početku.
AFFTDN = "afftdn=nf=-25"
AFFTDN_ZADANO_S = 0.025
_afftdn_kasnjenje = {}


def afftdn_kasnjenje(sr=48000):
    """Kašnjenje (s) koje afftdn doda zvuku: 0,1 s šuma kroz filtar, unakrsna korelacija ulaza i izlaza.
    Kad mjerenje ne uspije: 25 ms (ffmpeg 6.1, prozor 50 ms)."""
    if sr in _afftdn_kasnjenje:
        return _afftdn_kasnjenje[sr]
    d = AFFTDN_ZADANO_S
    try:
        import numpy as np
        x = np.zeros(sr, np.float32)
        x[sr // 4: sr // 4 + sr // 10] = np.random.default_rng(5).standard_normal(sr // 10) * 0.3
        r = subprocess.run([ffmpeg(), "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-",
                            "-af", AFFTDN, "-f", "f32le", "-"], input=x.tobytes(), capture_output=True, timeout=60)
        y = np.frombuffer(r.stdout, np.float32)
        if r.returncode == 0 and len(y) >= len(x) // 2:
            n = 1 << int(np.ceil(np.log2(2 * len(x))))
            c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)
            lag = int(np.argmax(c[: sr // 4]))      # samo kašnjenje (0–250 ms), ne prednjačenje
            if c[lag] > 0.5 * float(np.dot(x, x)):
                d = lag / sr
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    _afftdn_kasnjenje[sr] = d
    return d


def cisti_govor():
    """afftdn bez kašnjenja: na kraj se doda tišina duljine kašnjenja, s početka se odreže isto toliko."""
    d = afftdn_kasnjenje()
    if d <= 0:
        return AFFTDN
    return f"apad=pad_dur={d:.6f},{AFFTDN},atrim=start={d:.6f},asetpts=PTS-STARTPTS"


# zvuk pjesme: samo makni tutnjavu (auto) i ukroti vrhove; bez afftdn (pojede činele i jeku) i govornog kompresora
MUSIC_CHAIN = "highpass=f=30,acompressor=threshold=-14dB:ratio=1.6:attack=25:release=300"
SONG_RAMP = 0.25


def song_out_parts(edit, cuts):
    """Zadržane pjesme u vremenu gotovog videa (prije brzine): [(od, do, k)], k = redni broj pjesme
    među zadržanima (isti k za dijelove iste pjesme koje rez razdvoji)."""
    keep, _ = song_spans(edit)
    out = []
    for k, (a, b, _) in enumerate(keep):
        for c in cuts:
            lo, hi = max(a, c["a"]), min(b, c["b"])
            if hi - lo > 1e-3:
                s, e = c["o"] + lo - c["a"], c["o"] + hi - c["a"]
                if out and out[-1][2] == k and s - out[-1][1] < 0.05:
                    out[-1][1] = e
                else:
                    out.append([s, e, k])
    return [(s, e, k) for s, e, k in out if e - s > 2 * SONG_RAMP]


def song_out_spans(edit, cuts):
    """Zadržane pjesme u vremenu gotovog videa (prije brzine): [(od, do)]."""
    return [(s, e) for s, e, _ in song_out_parts(edit, cuts)]


def song_gain_expr(spans, r=SONG_RAMP, gains=None):
    """ffmpeg izraz po t: 1 u pjesmi, 0 izvan, linearno pretapanje r s na rubovima.
    gains = faktor po dijelu (pojačanje pjesme naspram govora); None = 1."""
    if not spans:
        return ""
    terms = []
    for i, (s, e) in enumerate(spans):
        t = f"clip(min((t-{s:.3f})/{r},({e:.3f}-t)/{r}),0,1)"
        g = 1.0 if gains is None else float(gains[i])
        terms.append(t if abs(g - 1.0) < 1e-4 else f"{g:.5f}*{t}")
    return zbroj_izraza(terms)


# ---------------------------------------------------------------- glasnoća pjesme naspram govora (M4.3b1)
# Kad u videu ima pjesma: prvi prolaz izmjeri glasnoću (EBU R128, blokovi od 400 ms svakih 100 ms) govora i
# svake pjesme posebno, pjesma dobije stalno pojačanje da bude jednako glasna kao govor (± nastup_glasnoca),
# a cijeli video jedno stalno pojačanje do −14 LUFS + limiter vrhova. Bez dinamičkog loudnorma: pjesma zadrži
# svoje tihe i glasne dijelove, a ne „pumpa".
TARGET_I = -14.0          # LUFS gotovog videa (mreže)
LIMIT_DB = -2.0           # vrh uzorka iza limitera (true peak ostaje ispod ~−1 dBTP)
SONG_GAIN_MAX = (-20.0, 15.0)
SONG_LU_MAX = 6.0         # Markova razlika pjesma − govor (LU), najviše ±6
EDGE = 0.5                # s uz rub pjesme koji se ne mjeri (pretapanje, pljesak)


def final_gain(db):
    """Stalno pojačanje + limiter na 192 kHz (vrhovi između uzoraka; limiter na 16/48 kHz pa preuzorkovanje
    daje i +3 dB preko granice)."""
    return (f"aresample=192000,volume={db:.2f}dB,"
            f"alimiter=limit={10 ** (LIMIT_DB / 20):.4f}:attack=1:release=80:level=0")


def loudness_lines(plan, edit):
    """Ispis za Marka: koliko je pjesma bila glasna naspram govora i koliko je pojačana/stišana."""
    keep = [n for n in sorted(edit.get("nastupi") or [], key=lambda n: float(n["od"]))
            if n.get("zadrzi", True) and float(n["do"]) > float(n["od"])]
    out = []
    for x in plan["pjesme"]:
        n = keep[x["k"]] if x["k"] < len(keep) else {}
        name = n.get("id", f"P{x['k'] + 1}")
        if x["izmjereno"] is None or plan["govor"] is None:
            out.append(f"Glasnoća {name}: nema govora za usporedbu, pjesma ostaje kakva jest")
            continue
        diff = x["izmjereno"] - plan["govor"]
        what = "glasnija" if diff > 0 else "tiša"
        g = x["pojacanje"]
        act = "ostaje" if abs(g) < 0.5 else (f"pojačana {g:+.1f} dB" if g > 0 else f"stišana {g:+.1f} dB")
        out.append(f"Glasnoća {name}: u snimci {abs(diff):.1f} LU {what} od govora → {act}"
                   + (f" (cilj: {float(n.get('glasnoca', edit.get('nastup_glasnoca') or 0)):+.0f} LU)"
                      if (n.get("glasnoca") or edit.get("nastup_glasnoca")) else " (cilj: jednako glasno)"))
    return out


def gated_loudness(m):
    """Integrirana glasnoća (LUFS) iz momentarnih glasnoća 400 ms blokova (BS.1770: −70 LUFS i −10 LU)."""
    import numpy as np
    m = np.asarray(m, float)
    m = m[m > -70.0]
    if not len(m):
        return None
    p = 10 ** ((m + 0.691) / 10)
    rel = -0.691 + 10 * np.log10(p.mean()) - 10.0
    p = p[m > rel]
    return float(-0.691 + 10 * np.log10(p.mean()))


def parse_momentary(txt):
    """Izlaz ametadata=print (ebur128 metadata=1): [(kraj bloka u s, M u LUFS)]."""
    out, t = [], None
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("frame:") and "pts_time:" in line:
            try:
                t = float(line.split("pts_time:")[1].split()[0])
            except ValueError:
                t = None
        elif line.startswith("lavfi.r128.M=") and t is not None:
            try:
                m = float(line.split("=", 1)[1])
            except ValueError:
                continue
            if m == m and abs(m) != float("inf"):   # bez nan/inf
                out.append((round(t + 0.1, 3), m))
    return out


def song_levels(edit, n_songs):
    """Željena razlika pjesma − govor u LU za svaku zadržanu pjesmu (edit.json nastup_glasnoca / nastupi[].glasnoca)."""
    base = float(edit.get("nastup_glasnoca") or 0.0)
    kept = [n for n in sorted(edit.get("nastupi") or [], key=lambda n: float(n["od"]))
            if n.get("zadrzi", True) and float(n["do"]) > float(n["od"])]
    out = []
    for k in range(n_songs):
        v = kept[k].get("glasnoca") if k < len(kept) else None
        v = base if v is None else float(v)
        out.append(max(-SONG_LU_MAX, min(SONG_LU_MAX, v)))
    return out


def loudness_plan(mom, parts, levels, target=TARGET_I):
    """Iz momentarnih glasnoća prvog prolaza: pojačanje svake pjesme (dB) i cijelog videa (dB).

    mom = [(kraj bloka, M)], parts = [(od, do, k)] u istom vremenu, levels[k] = pjesma − govor (LU).
    Vraća {"govor", "pjesme": [{k, izmjereno, pojacanje}], "ukupno", "pojacanje"}."""
    import numpy as np
    if not mom:
        return None
    t = np.array([x[0] for x in mom]) - 0.2          # sredina bloka od 400 ms
    m = np.array([x[1] for x in mom])
    which = np.full(len(t), -1)
    near = np.zeros(len(t), bool)
    for s, e, k in parts:
        which[(t >= s + EDGE) & (t <= e - EDGE)] = k
        near |= (t >= s - EDGE) & (t <= e + EDGE)
    speech = gated_loudness(m[~near])
    songs, gain_db = [], {}
    for k in sorted({k for _, _, k in parts}):
        lk = gated_loudness(m[which == k])
        if lk is None or speech is None:
            g = 0.0
        else:
            g = max(SONG_GAIN_MAX[0], min(SONG_GAIN_MAX[1], speech + levels[k] - lk))
        gain_db[k] = g
        songs.append({"k": k, "izmjereno": None if lk is None else round(lk, 1), "pojacanje": round(g, 2)})
    adj = m.copy()
    for s, e, k in parts:   # blokovi u pjesmi (i na rubovima, približno) dobiju pojačanje pjesme
        adj[(t >= s) & (t <= e)] += gain_db.get(k, 0.0)
    total = gated_loudness(adj)
    G = 0.0 if total is None else max(-30.0, min(30.0, target - total))
    return {"govor": None if speech is None else round(speech, 1), "pjesme": songs,
            "ukupno": None if total is None else round(total, 1), "pojacanje": round(G, 2)}


def build_cuts(words, edit, st, fps, total):
    pre, post = st.get("rezanje", [0.05, 0.12])
    spans = cut_spans(edit)
    smijesi = smijeh.iz_edita(edit)   # M16.3c: smijeh iza zadnje zadržane riječi ostaje (nije pauza)
    # pjesma se nikad ne reže iznutra: zadržana ide cijela (i dijelovi bez riječi), izbačena cijela van;
    # izrezi (naredbe) je ne diraju, osim izričitih s "u_pjesmi" (uredi.py --u-pjesmi)
    songs, songs_out = song_spans(edit)
    song_cuts = sorted((float(r["od"]), float(r["do"])) for r in edit.get("izrezi") or [] if r.get("u_pjesmi"))
    all_songs = [(a, b) for a, b, _ in songs] + songs_out
    ranges, kept = [], []  # kept: (word_index, display_text)
    segs = sorted((s for s in edit["odsjecci"] if s.get("zadrzi", True)), key=lambda s: s["od"])
    starts = word_starts(words)
    for seg in segs:
        idx = words_in(words, seg["od"], seg["do"], starts)
        if not idx:
            continue
        cut = {norm_word(x) for x in seg.get("izbaci", [])}
        base_idx = [i for i in idx if not izbacena(words[i]["w"], words[i - 1]["w"] if i > 0 else "", cut)]
        if not base_idx:
            continue
        tt = seg.get("tekst", "").split()
        tokens = ([t for k, t in enumerate(tt) if not izbacena(t, tt[k - 1] if k > 0 else "", cut)]
                  or [words[i]["w"] for i in base_idx])
        gone = {i for i in base_idx if in_spans((words[i]["s"] + words[i]["e"]) / 2, spans)}
        if all_songs:  # riječi u pjesmi: rez je cijela pjesma; titlovi samo ako ih pjesma traži
            for i in base_idx:
                mid = (words[i]["s"] + words[i]["e"]) / 2
                if in_spans(mid, all_songs):
                    gone.add(i)
                    if any(a <= mid < b and sub for a, b, sub in songs) and not in_spans(mid, song_cuts):
                        kept.append((i, words[i]["w"]))
        if gone:  # dio odsječka izrezan naredbom po vremenu: makni i pripadni ispravljeni tekst
            owner = align_tokens(tokens, [words[i]["w"] for i in base_idx])
            tokens = [t for t, o in zip(tokens, owner) if base_idx[o] not in gone]
        keep_idx = [i for i in base_idx if i not in gone]
        if not keep_idx:
            continue
        tokens = tokens or [words[i]["w"] for i in keep_idx]
        # tekst je ispravljen u edit.json: 1:1 ili proporcionalno po slovima
        if len(tokens) == len(keep_idx):
            kept += list(zip(keep_idx, tokens))
        else:
            kept.append((keep_idx, tokens))
        run_start = keep_idx[0]
        for j, i in enumerate(keep_idx):
            last = j == len(keep_idx) - 1 or keep_idx[j + 1] != i + 1
            if last:
                a_w, b_w = words[run_start], words[i]
                lo = a_w["s"] - pre
                if run_start > 0:
                    lo = max(lo, words[run_start - 1]["e"])
                hi = b_w["e"] + post
                if smijesi:
                    hi = max(hi, smijeh.rep_iza(b_w["e"], smijesi, words[i + 1]["s"] if i + 1 < len(words) else None))
                if i + 1 < len(words):
                    hi = min(hi, words[i + 1]["s"])
                ranges.append([max(lo, 0.0), min(hi, total)])
                if j + 1 < len(keep_idx):
                    run_start = keep_idx[j + 1]
    if spans:
        ranges = subtract_spans(ranges, spans)
    pol = poluglas.iz_edita(edit)   # M17.2b: poluglas iz zvuka se reže i usred (razvučene) riječi
    if pol:
        ranges = subtract_spans(ranges, pol)
    if all_songs:
        ranges = subtract_spans(ranges, all_songs)
        song_r = [[max(a, 0.0), min(b, total)] for a, b, _ in songs]
        ranges += subtract_spans(song_r, song_cuts) if song_cuts else song_r
        kept.sort(key=lambda k: words[k[0][0] if isinstance(k[0], list) else k[0]]["s"])
    ranges.sort()
    merged = []
    for a, b in ranges:
        if merged and a - merged[-1][1] < 1.0 / fps:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, off = [], 0.0
    for a, b in merged:
        a, b = round(a * fps) / fps, round(b * fps) / fps
        if b - a < 2.0 / fps:
            continue
        c = {"a": a, "b": b, "o": off}
        if pol:   # rub reza na poluglasu: riječ koja tu počinje / završava ostaje u titlu (rijec_out)
            if any(abs(a - y) <= 1.0 / fps for _, y in pol):
                c["pp"] = True
            if any(abs(b - x) <= 1.0 / fps for x, _ in pol):
                c["pk"] = True
        out.append(c)
        off += b - a
    return out, kept, off


def to_out(t, cuts, starts=None):
    """Vrijeme izvornog videa → vrijeme gotovog videa (None ako je izrezano). Rezovi su poredani i
    razmaknuti barem jedan okvir, pa je kandidat samo zadnji rez koji počinje prije t.
    `starts` = [c["a"] for c in cuts], za mnogo poziva na istim rezovima."""
    k = bisect.bisect_right(starts if starts is not None else [c["a"] for c in cuts], t + 1e-6) - 1
    if k >= 0 and t <= cuts[k]["b"] + 1e-6:
        return cuts[k]["o"] + (t - cuts[k]["a"])
    return None


RUB_RIJECI = 0.021  # pola okvira pri 24 sl/s: rez je zaokružen na okvir, pa smije „pojesti“ toliko od ruba riječi


def rijec_out(s, e, cuts, starts=None, tol=RUB_RIJECI):
    """Riječ (izvorno s–e) → (s, e) u gotovom videu ili (None, None). Kao to_out, ali rez zaokružen na okvir može
    početi tik iza početka riječi (riječ 18,830 s, rez 18,833 s) ili završiti tik prije njezina kraja: takva riječ
    je u videu (čuje se) i mora biti i u titlu i u `uredi.py` (M16.1a: inače `makni` ostavi zalutalu riječ)."""
    if starts is None:
        starts = [c["a"] for c in cuts]
    so, eo = to_out(s, cuts, starts), to_out(e, cuts, starts)
    if so is None:
        k = bisect.bisect_right(starts, s + tol + 1e-6) - 1
        if k >= 0 and s < cuts[k]["a"] <= min(e, s + tol + 1e-6):
            so = cuts[k]["o"]
    if eo is None:
        k = bisect.bisect_right(starts, e + 1e-6) - 1
        if k >= 0 and max(s, e - tol - 1e-6) <= cuts[k]["b"] < e:
            eo = cuts[k]["o"] + (cuts[k]["b"] - cuts[k]["a"])
    if so is None:   # M17.2b: početak riječi izrezan kao poluglas („eee" + riječ) — riječ počinje na rezu
        k = bisect.bisect_right(starts, s + 1e-6)   # prvi rez koji počinje iza početka riječi
        if k < len(cuts) and cuts[k].get("pp") and cuts[k]["a"] < e:
            so = cuts[k]["o"]
    if eo is None:   # kraj riječi izrezan kao poluglas — riječ završava na rezu
        k = bisect.bisect_right(starts, e - 1e-6) - 1
        while k >= 0 and cuts[k]["b"] > s and not (cuts[k].get("pk") and s < cuts[k]["b"] < e):
            k -= 1
        if k >= 0 and cuts[k]["b"] > s and cuts[k].get("pk"):
            eo = cuts[k]["o"] + (cuts[k]["b"] - cuts[k]["a"])
    if so is None or eo is None:
        return None, None
    return so, eo


def out_words(words, kept, cuts, highlights):
    res, src = [], []   # src: indeks izvorne riječi (rub odsječka) ili None — za veliko slovo iza reza
    starts = [c["a"] for c in cuts]
    for item in kept:
        if isinstance(item[0], list):  # proporcionalna raspodjela ispravljenog teksta
            idxs, tokens = item
            spans = [rijec_out(words[i]["s"], words[i]["e"], cuts, starts) for i in idxs]
            spans = [(s, e) for s, e in spans if s is not None and e is not None]
            if not spans:
                continue
            t0, t1 = spans[0][0], spans[-1][1]
            total_chars = sum(len(t) for t in tokens) or 1
            acc = 0
            for k, t in enumerate(tokens):
                s = t0 + (t1 - t0) * acc / total_chars
                acc += len(t)
                e = t0 + (t1 - t0) * acc / total_chars
                res.append({"t": t, "s": s, "e": e, "hl": norm_word(t) in highlights})
                g = words[idxs[round(k * (len(idxs) - 1) / max(len(tokens) - 1, 1))]].get("g")
                if g:
                    res[-1]["g"] = g
                src.append(idxs[0] if k == 0 else idxs[-1] if k == len(tokens) - 1 else None)
        else:
            i, t = item
            s, e = rijec_out(words[i]["s"], words[i]["e"], cuts, starts)
            if s is None or e is None:
                continue
            res.append({"t": t, "s": s, "e": max(e, s + 0.05), "hl": norm_word(t) in highlights})
            if words[i].get("g"):
                res[-1]["g"] = words[i]["g"]
            if words[i].get("g0"):
                res[-1]["g0"] = words[i]["g0"]   # M18.4b3d: izvorni glas izglađene riječi
            src.append(i)
    order = sorted(range(len(res)), key=lambda k: res[k]["s"])
    res, src = [res[k] for k in order], [src[k] for k in order]
    velika_iza_reza(res, src)
    return res


def velika_iza_reza(res, src):
    """M11.1f: iza izrezanog govora (ponovljeni početak, naredba) zadržani dio počne malim slovom jer ga je
    whisper čuo kao nastavak lažnog početka („kora." | ~~„Nakon učinkovita"~~ | „nakon učinkovite …"). Ako
    prethodna riječ u titlu završava rečenicu, a između njih je izrezana barem jedna riječ → veliko slovo."""
    for k in range(1, len(res)):
        a, b = src[k - 1], src[k]
        if a is None or b is None or b - a <= 1:
            continue
        if je_kraj_recenice(res[k - 1]["t"]):
            t = veliko_prvo(res[k]["t"])
            if t != res[k]["t"]:
                res[k] = dict(res[k], t=t)


def chunk_words(ws, st):
    max_w, max_c = st["max_rijeci"], st.get("max_znakova", 30)
    gt = titlovi.govornici_titla(ws)  # M18.4b3: novi govornik = novi komad (kratka upadica ne lomi)
    chunks, cur = [], []
    for k, w in enumerate(ws):
        if cur:
            prev = cur[-1]
            chars = sum(len(x["t"]) + 1 for x in cur) + len(w["t"])
            if (len(cur) >= max_w or chars > max_c or w["s"] - prev["e"] > 0.5 or gt[k] != gt[k - 1]
                    or prev["t"][-1:] in ".!?" or (prev["t"][-1:] in ",;:" and len(cur) >= 2)):
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------- titlovi
def split_spans(izvor, cuts):
    """Uspravni izvor podcasta: gdje je u gotovom videu (prije `brzina`) podijeljen kadar (gore/dolje) →
    [(od, do)]. Vrijeme kadrova u izvor["kadrovi"] je vrijeme programa (source.mp4)."""
    shots = [(float(k["od"]), float(k["do"])) for k in (izvor or {}).get("kadrovi") or []
             if k.get("raspored") == "dvoje"]
    out = []
    for c in cuts:
        for a, b in shots:
            lo, hi = max(a, c["a"]), min(b, c["b"])
            if hi - lo > 1e-3:
                s, e = c["o"] + lo - c["a"], c["o"] + hi - c["a"]
                if out and s - out[-1][1] < 1e-3:
                    out[-1] = (out[-1][0], e)
                else:
                    out.append((s, e))
    return out


def split_at(s, e, spans):
    """Događaj titla [s, e] razdijeljen na granicama podijeljenog kadra → [(s, e, na_spoju)]."""
    cuts_t = sorted({x for a, b in spans for x in (a, b) if s + 1e-3 < x < e - 1e-3})
    pts = [s, *cuts_t, e]
    out = []
    for a, b in zip(pts, pts[1:]):
        m = (a + b) / 2
        out.append((a, b, any(x <= m < y for x, y in spans)))
    return out


CAP_STILOVI = ("Cap", "CapBox")              # događaji titlova (spoj podcasta ih seli zajedno)
NAGIBI = (-2.5, 1.5, -1.0, 2.5, -2.0, 1.0)   # stupnjevi nagiba po komadu (Rukopis), × st["nagib"]
TIPKA = (0.018, 0.06)                        # s po slovu (pisaći stroj): najbrže, najsporije


def pisaci_tekst(ch, start, T, acc_c, txt_c):
    """Pisaći stroj: slova se pojavljuju jedno po jedno dok se riječ izgovara (\\ko u centisekundama, slog se
    pokaže na svom početku; nenatipkano je prozirno, i obrub/kutija). Riječ se tipka od svog početka, najviše
    0,06 s po slovu, i gotova je do kraja izgovora."""
    sl = []                                       # (vrijeme pojave, tekst sloga, boja prije)
    t_prev = start
    for k, w in enumerate(ch):
        t0 = max(w["s"], t_prev)
        txt = T(w)
        dt = min(TIPKA[1], max(TIPKA[0], (w["e"] - t0) / max(1, len(txt))))
        if k:
            sl.append((t0, " ", None))
        for i, c in enumerate(txt):
            boja = None
            if i == 0:
                boja = acc_c if w["hl"] else txt_c
            sl.append((t0 + i * dt, c, boja))
        t_prev = t0 + len(txt) * dt
    out = []
    pocetak = int(round((sl[0][0] - start) * 100)) if sl else 0
    if pocetak > 0:
        out.append(f"{{\\ko{pocetak}}}")
    for n, (t, c, boja) in enumerate(sl):
        nxt = sl[n + 1][0] if n + 1 < len(sl) else t + 0.5
        d = max(0, int(round(nxt * 100)) - int(round(t * 100)))
        out.append(f"{{\\ko{d}" + (f"\\c{boja}" if boja else "") + f"}}{c}")
    return "".join(out)


def _svjetlina(boja):
    """Relativna svjetlina boje #RRGGBB (WCAG), 0 = crna, 1 = bijela."""
    k = [int(boja.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    k = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in k]
    return 0.2126 * k[0] + 0.7152 * k[1] + 0.0722 * k[2]


def _kontrast(a, b):
    x, y = sorted((_svjetlina(a), _svjetlina(b)))
    return (y + 0.05) / (x + 0.05)


def boje_kutije(st, naglasena):
    """(boja kutije, boja slova na njoj). Naglašena riječ i dok se izgovara ostaje u svojoj boji (M26.2c): kutija je
    u boji naglaska, a slova svijetla ili tamna, ono što se na toj boji bolje čita."""
    slova = st.get("boja_teksta_kutije", st["boja_teksta"])
    kutija = st["boja_isticanja"]
    if naglasena and st["boja_naglaska"] != kutija:
        kutija = st["boja_naglaska"]
        slova = max((slova, "#111111"), key=lambda b: _kontrast(b, kutija))
    return kutija, slova


def kutija_dogadaji(ch, start, end, y, st, W, H, fs, mv, align, spacing, T, naglasak):
    """Kutija: svaka riječ komada je zaseban događaj na izmjerenom mjestu (širina kao u libassu), a iza trenutne
    riječi je nacrtana zaobljena kutija iste širine. Ne oslanja se na to kako libass crta BorderStyle 3 (novije
    verzije, npr. ffmpeg 9 kod Marka, ne crtaju kutiju po riječi), pa kutija uvijek stoji točno iza riječi."""
    import titlovi_lice
    scale = min(W, H) / 1080 * (1.0 if H > W else 0.8)
    pad = round(st.get("kutija_rub", 12) * scale)
    ml = round(W * 0.08)
    sir = [titlovi_lice.sirina_teksta(T(x), st["font"], fs, spacing) for x in ch]
    razmak = titlovi_lice.sirina_teksta(" ", st["font"], fs) + pad
    ukupno = sum(sir) + razmak * (len(ch) - 1)
    k = min(1.0, (W - 2 * ml) / max(1.0, ukupno))          # predugo za redak → sve malo manje
    if y is None:
        y = {5: H // 2, 8: round(mv + fs * k / 2)}.get(align, round(H - mv - fs * k / 2))
    x = W / 2 - ukupno * k / 2
    xs = []
    for w_ in sir:
        xs.append(round(x + w_ * k / 2))
        x += (w_ + razmak) * k
    bw = [round(w_ * k + 2 * pad) for w_ in sir]
    bh = round(fs * k * 0.82 + pad)
    r = round(min(bh, min(bw)) * 0.22)
    sc = f"\\fscx{round(k * 100)}\\fscy{round(k * 100)}" if k < 0.999 else ""
    ev = []
    for j, w in enumerate(ch):
        boja_kutije, na_kutiji = map(ass_color, boje_kutije(st, w["hl"]))
        s = start if j == 0 else w["s"]
        e = max((ch[j + 1]["s"] if j + 1 < len(ch) else end), s + 0.05)
        a, b = bw[j], bh
        put = (f"m {r} 0 l {a - r} 0 b {a} 0 {a} 0 {a} {r} l {a} {b - r} b {a} {b} {a} {b} {a - r} {b} "
               f"l {r} {b} b 0 {b} 0 {b} 0 {b - r} l 0 {r} b 0 0 0 0 {r} 0")
        ev.append((0, s, e, "CapBox", f"{{\\an5\\pos({xs[j]},{y})\\1c{boja_kutije}\\p1}}{put}{{\\p0}}"))
        for i, x_ in enumerate(ch):
            pos = f"\\an5\\pos({xs[i]},{y}){sc}"
            if i == j:
                ev.append((1, s, e, "Cap", f"{{{pos}\\c{na_kutiji}\\bord0\\shad0}}{T(x_)}"))
            else:
                ev.append((1, s, e, "Cap", f"{{{pos}}}" + (naglasak(x_) if x_["hl"] else T(x_))))
    return ev


def sjaj_dogadaj(ev, st, scale):
    """Neon: kopija događaja titla ispod teksta — samo širok mutan obrub u boji sjaja. Boja istaknute riječi
    (\\c) postaje boja njenog sjaja; prozirnost (\\alpha) vrijedi za sjaj."""
    sj = st["sjaj"] if isinstance(st["sjaj"], dict) else {}
    g = (f"\\1a&HFF&\\bord{round(sj.get('sirina', 12) * scale)}\\blur{round(sj.get('mutno', 16) * scale)}"
         f"\\3c{ass_color(sj.get('boja', st.get('boja_obruba', '#4DE1FF')))}\\shad0")
    layer, s, e, sty, txt = ev
    txt = re.sub(r"\\c(&H[0-9A-Fa-f]+&)", r"\\3c\1", txt)
    txt = txt.replace("\\1a&H00&", "").replace("\\alpha", "\\3a").replace("{\\r}", "{\\r" + g + "}")
    return (0, s, e, sty, "{" + g + "}" + txt)


def mjere_titla(st, W, H):
    """Veličina i mjesto titla po stilu: {scale, fs, align, mv, ml, outline} (pikseli videa)."""
    portrait = H > W
    scale = min(W, H) / 1080 * (1.0 if portrait else 0.8)
    pos = st.get("pozicija", "dolje")
    return {"scale": scale, "fs": round(st["velicina"] * scale),
            "align": {"dolje": 2, "sredina": 5, "gore": 8}.get(pos, 2),
            "mv": round(H * (POS_FRAC.get(pos, 0.24) if portrait else 0.07)), "ml": round(W * 0.08),
            "outline": round((14 if st.get("pozadina", False) else st.get("obrub", 6)) * scale)}


def komadi_titla(ws, st, total):
    """Riječi → komadi titla [(od, do, [riječi])] (vrijeme gotovog videa prije `brzina`)."""
    chunks = chunk_words(titlovi.bez_potvrda(ws), st)  # M18.4b3d: „aha” preko tuđe rečenice nije u titlu
    out = []
    for n, ch in enumerate(chunks):
        start = ch[0]["s"]
        nxt = chunks[n + 1][0]["s"] if n + 1 < len(chunks) else total
        end = ch[-1]["e"] + 0.35
        if nxt - ch[-1]["e"] < 0.3:
            end = nxt
        out.append((start, max(min(end, nxt), start + 0.3), ch))
    return out


def _tekst_komada(ch, st):
    """Tekst komada kako ga mjeri titlovi_lice (način „rijec": na ekranu je uvijek jedna riječ → najdulja)."""
    ts = [w["t"].upper() if st.get("velika_slova", False) else w["t"] for w in ch]
    return max(ts, key=len) if st.get("nacin", "karaoke") == "rijec" else " ".join(ts)


def _skala_komada(st):
    return 1.15 if st.get("nacin", "karaoke") == "rijec" else max(1.0, st.get("pop", 1.0))


def mjesto_za_titl(ws, st, W, H, total, gx, fx):
    """HTML grafika ostavlja pojas za titl (M5.10a): za svaku grafiku dok su titlovi na ekranu
    g["titl"] = {"dno": 0.8, "h": visina najvišeg komada} (titl dolje) ili {"vrh": 0.1, "h"} (titl gore).
    Predložak (_osnova.html) tada ne ide u taj pojas, a titl (titlovi_lice.mjesto) zaobiđe karticu."""
    import titlovi_lice
    if H <= W or not ws:
        return
    m = mjere_titla(st, W, H)
    if m["align"] == 5:          # titl u sredini: kartica gore ili dolje, titl ga sam zaobiđe
        return
    vr = {x["id"]: (x["s"], x["e"]) for x in fx}
    km = komadi_titla(ws, st, total)
    for g in gx:
        if g["id"] not in vr or g["p"].get("pozadina") or not grafika.treba_hyperframes(g):
            continue
        a, b = vr[g["id"]]
        hs = [titlovi_lice.okvir(_tekst_komada(ch, st), st, W, H, m["fs"], m["outline"], m["ml"],
                                 _skala_komada(st))[1] for s, e, ch in km if min(e, b) - max(s, a) > 0]
        if not hs:
            continue
        h = math.ceil(max(hs) / H * 100) / 100           # na 1 %: mala promjena teksta ne renderira grafiku ponovno
        g["titl"] = ({"dno": round(1 - titlovi_lice.SIGURNO_DOLJE, 3), "h": h} if m["align"] == 2
                     else {"vrh": titlovi_lice.SIGURNO_GORE, "h": h})


def prepreke_grafike(proj, gx, fx, W, H, fps, ispis=False):
    """Okviri HTML grafike u vremenu titlova → ([(od, do, (x0, y0, x1, y1))], napomene, {novi komadi})."""
    vr = {x["id"]: (x["s"], x["e"]) for x in fx}
    ok, notes, nova = grafika.okviri(proj, gx, W, H, fps, ispis=ispis)
    return [(vr[i][0], vr[i][1], o) for i, o in ok.items() if i in vr], notes, nova


def write_ass(path, ws, st, edit, W, H, total, spoj=(), fx=(), lica=None, prepreke=()):
    """spoj = [(od, do)] u vremenu gotovog videa gdje je podijeljen kadar: titlovi idu na spoj (sredina
    visine, između gornjeg i donjeg lica), inače bi stajali preko usta donje osobe.
    lica = titlovi_lice.Zastita: komad titla koji bi stajao preko lica ide ispod brade (ili iznad glave).
    prepreke = [(od, do, okvir)] HTML grafika (kartica, brojač …): komad titla za to vrijeme ide izvan nje.
    Vraća (broj pomaknutih komada titla, od toga za vrijeme HTML grafike)."""
    portrait = H > W
    m_ = mjere_titla(st, W, H)
    scale, fs, align, mv, ml, outline = (m_[k] for k in ("scale", "fs", "align", "mv", "ml", "outline"))
    up = st.get("velika_slova", False)
    box = st.get("pozadina", False)
    border_style = 3 if box else 1
    out_col = ass_color(st.get("boja_pozadine", "#000000B0") if box else st.get("boja_obruba", "#000000"))
    shadow = 0 if box else round(st.get("sjena", 0) * scale)
    spacing = st.get("razmak", 0)

    hook_fs = round(st.get("hook_velicina", 68) * scale)
    hook_mv = round(H * (0.12 if portrait else 0.06))
    mode = st.get("nacin", "karaoke")
    sec = "&HFF000000" if mode == "pisaci" else "&H000000FF"   # pisaći stroj: nenatipkano se ne vidi (\ko)
    styles = [
        f"Style: Cap,{st['font']},{fs},{ass_color(st['boja_teksta'])},{sec},{out_col},&H80000000,0,0,0,0,100,100,{spacing},0,{border_style},{outline},{shadow},{align},{ml},{ml},{mv},1",
        f"Style: Hook,{st.get('hook_font', st['font'])},{hook_fs},{ass_color(st.get('hook_boja', '#111111'))},&H000000FF,{ass_color(st.get('hook_pozadina', '#FFFFFF'))},&H00000000,0,0,0,0,100,100,0,0,3,{round(18 * scale)},0,8,{ml},{ml},{hook_mv},1",
        f"Style: Bar,Arial,10,{ass_color(st['boja_trake'])},&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
    ]
    if mode == "kutija":  # kutija iza trenutne riječi: nacrtana (\\p1) na izmjerenom mjestu riječi
        styles.append(f"Style: CapBox,{st['font']},{fs},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,"
                      f"0,0,1,0,0,5,0,0,0,1")
    fx_ev = efekti.ass_events(fx, W, H) if fx else []
    if fx_ev:  # oznake zamrznutih kadrova (efekti.py)
        styles += efekti.ass_styles(st, W, H)
    natpisi = edit.get("galerija_natpisi")
    if natpisi:  # galerija efekata (galerija.py): ime efekta gore u kadru
        import galerija
        styles += galerija.ass_styles(st, W, H)
        fx_ev = fx_ev + galerija.ass_events(natpisi, st, W, H)
    hl_c = ass_color(st["boja_isticanja"])
    acc_c = ass_color(st["boja_naglaska"])
    txt_c = ass_color(st["boja_teksta"])
    pop = st.get("pop", 1.0)
    reveal = st.get("otkrivanje", False)
    puni = "\\1a&H00&" if st.get("prazno") else ""        # šuplja slova (Obris): istaknuta riječ je puna
    if st.get("sjaj"):                                       # neon: istaknuto svijetli i obrubom svoje boje
        puni += f"\\3c{hl_c}"
    kurziv = "\\i1" if st.get("isticanje_kurziv") else ""  # Elegantno: istaknuto ukošeno
    ulaz = "\\fad(180,120)" if st.get("ulaz") == "fade" else ""
    nagib = float(st.get("nagib", 0) or 0)                 # Rukopis: svaki komad malo nakrivljen

    def T(w):
        return esc(w["t"].upper() if up else w["t"])

    # neon: istaknuta riječ ostaje bijela, svijetle obrub i sjaj (slova u boji sjaja stopila bi se s njim u mrlju)
    acc_slova = txt_c if st.get("sjaj") else acc_c
    acc_puni = puni.replace(hl_c, acc_c)

    def naglasak(x):
        return f"{{\\c{acc_slova}{acc_puni}{kurziv}}}{T(x)}{{\\r}}"

    hook = (edit.get("hook") or "").strip()
    hd = min(float(edit.get("hook_trajanje") or 3.0), total) if hook else 0.0
    ev = []
    pomaknuto = uz_grafiku = 0
    if edit.get("titlovi", True):
        km = komadi_titla(ws, st, total)
        chunks = [ch for _, _, ch in km]
        spans = [(a, b) for a, b, _ in km]
        ys = [None] * len(chunks)
        if lica is not None or prepreke:  # titl ne stoji preko lica (M5.8a) ni preko HTML grafike (M5.10a)
            import titlovi_lice
            hook_dno = hook_mv + hook_fs * 1.2 + 2 * round(18 * scale) if hook else None
            komadi = [(a, b, _tekst_komada(ch, st)) for (a, b), ch in zip(spans, chunks)]
            ys = titlovi_lice.raspored(komadi, lica, st, W, H, fs, outline, ml, align, mv, hd, hook_dno,
                                       skala=_skala_komada(st), prepreke=prepreke)
            pomaknuto = sum(1 for y in ys if y is not None)
            uz_grafiku = sum(1 for y, (a, b) in zip(ys, spans)
                             if y is not None and any(min(b, e_) - max(a, s_) > 0 for s_, e_, _ in prepreke))
        for n, ch in enumerate(chunks):
            start, end = spans[n]
            pre = f"{{\\an5\\pos({W // 2},{ys[n]})}}" if ys[n] is not None else ""
            if nagib:
                pre += f"{{\\frz{NAGIBI[n % len(NAGIBI)] * nagib:.1f}}}"
            n_ev = len(ev)
            if mode == "linija":
                txt = " ".join((naglasak(w) if w["hl"] else T(w)) for w in ch)
                ev.append((1, start, end, "Cap", (f"{{{ulaz}}}" if ulaz else "") + txt))
            elif mode == "pisaci":
                ev.append((1, start, end, "Cap", pisaci_tekst(ch, start, T, acc_c, txt_c)))
            elif mode == "rijec":
                for j, w in enumerate(ch):
                    s = start if j == 0 else w["s"]
                    e = ch[j + 1]["s"] if j + 1 < len(ch) else end
                    big = 115 if w["hl"] else 100
                    col = f"\\c{acc_c}" if w["hl"] else ""
                    txt = f"{{{col}\\fscx{int(big * 0.7)}\\fscy{int(big * 0.7)}\\t(0,90,\\fscx{big}\\fscy{big})}}{T(w)}"
                    ev.append((1, s, max(e, s + 0.1), "Cap", txt))
            elif mode == "kutija":
                ev += kutija_dogadaji(ch, start, end, ys[n], st, W, H, fs, mv, align, spacing, T, naglasak)
            else:  # karaoke, skok
                for j, w in enumerate(ch):
                    s = start if j == 0 else w["s"]
                    e = ch[j + 1]["s"] if j + 1 < len(ch) else end
                    parts = []
                    for k, x in enumerate(ch):
                        if mode == "skok":
                            if k == j:
                                parts.append(f"{{\\c{acc_c if x['hl'] else hl_c}\\alpha&H80&\\fscy35\\t(0,60,\\alpha&H00&)"
                                             f"\\t(0,80,\\fscy{int(pop * 100) + 14})\\t(80,170,\\fscy100)}}{T(x)}{{\\r}}")
                            elif k > j:
                                parts.append(f"{{\\alpha&HFF&}}{T(x)}{{\\r}}")
                            else:
                                parts.append(naglasak(x) if x["hl"] else T(x))
                        elif k == j:
                            p = int(pop * 100)
                            # naglašena riječ i dok se izgovara ostaje u boji naglaska (M26.2c): inače je baš u tom
                            # trenutku ista kao svaka druga; da se izgovara, vidi se po veličini (pop)
                            boja = f"\\c{acc_slova}{acc_puni}" if x["hl"] else (
                                f"\\c{txt_c if st.get('sjaj') else hl_c}{puni}")
                            parts.append(f"{{{boja}\\fscx{p}\\fscy{p}}}{T(x)}{{\\r}}")
                        elif k > j and reveal:
                            parts.append(f"{{\\alpha&HFF&}}{T(x)}{{\\r}}")
                        elif x["hl"]:
                            parts.append(naglasak(x))
                        else:
                            parts.append(T(x))
                    ev.append((1, s, max(e, s + 0.05), "Cap", " ".join(parts)))
            if pre and mode != "kutija":   # kutija: svaka riječ već ima svoje mjesto (i visinu od titlovi_lice)
                ev[n_ev:] = [(a, b, c, d, pre + txt) for a, b, c, d, txt in ev[n_ev:]]
        if st.get("sjaj"):  # neon: ispod teksta isti tekst kao mutan obrub u boji (istaknuto svijetli svojom bojom)
            ev += [sjaj_dogadaj(e_, st, scale) for e_ in ev if e_[3] == "Cap"]

    if hook:
        ht = esc(hook.upper() if st.get("hook_velika_slova", True) else hook)
        ev.append((2, 0, hd, "Hook", f"{{\\fad(100,220)\\fscx85\\fscy85\\t(0,160,\\fscx100\\fscy100)}}{ht}"))
    ev += fx_ev
    if st.get("traka_napretka"):
        bh = max(6, round(H * 0.006))
        ev.append((5, 0, total, "Bar",
                   f"{{\\an7\\pos(0,0)\\p1\\clip(0,0,0,{bh})\\t(\\clip(0,0,{W},{bh}))}}m 0 0 l {W} 0 {W} {bh} 0 {bh}{{\\p0}}"))

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *styles, "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if spoj:
        seam = f"{{\\an5\\pos({W // 2},{H // 2})}}"
        moved = []
        for layer, s, e, sty, txt in ev:
            if sty not in CAP_STILOVI:
                moved.append((layer, s, e, sty, txt))
                continue
            for a, b, na_spoju in split_at(s, e, spoj):
                if na_spoju and mode == "kutija":   # riječi i kutije na svom x, samo visina na spoj
                    moved.append((layer, a, b, sty, POS_XY_RE.sub(lambda m: f"{{\\an5\\pos({m.group(1)},{H // 2})",
                                                                  txt, count=1)))
                    continue
                moved.append((layer, a, b, sty, seam + POS_RE.sub("", txt, count=1) if na_spoju else txt))
        ev = moved
    for layer, s, e, sty, txt in sorted(ev, key=lambda x: x[1]):
        lines.append(f"Dialogue: {layer},{ass_time(s)},{ass_time(e)},{sty},,0,0,0,,{txt}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return pomaknuto, uz_grafiku


# ---------------------------------------------------------------- zoom
def zoom_ranges(cuts, st, ws=None, fps=30):
    """Statični krupni kadar stila montaže (montaza.py) → (faktor, [[s, e]])."""
    if st.get("montaza"):
        import montaza
        return montaza.rasponi(cuts, ws, st, fps)
    z = ZOOM.get(st.get("zoom", "nema"))
    if not z:
        return None, []
    factor, min_gap = z
    on, last, res = False, 0.0, []
    for n, c in enumerate(cuts):
        if n > 0 and c["o"] - last >= min_gap:
            on, last = not on, c["o"]
        if on:
            s, e = c["o"], c["o"] + (c["b"] - c["a"])
            if res and abs(res[-1][1] - s) < 1e-6:
                res[-1][1] = e
            else:
                res.append([s, e])
    return factor, res


def zoom_chain(factor, W, H):
    return f"scale=w='trunc(iw*{factor}/2)*2':h=-2:flags=bicubic,crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.38"


def zum_velicina(factor, W, H):
    """Veličina slike nakon `scale` iz zoom_chain na ulazu W×H (isti račun kao ffmpeg: trunc za širinu,
    h=-2 → av_rescale zaokružen na najbliže, pa ×2) i pomak crop-a (x, y)."""
    sw = int(W * factor / 2) * 2
    sh = (sw * H + W) // (2 * W) * 2
    return sw, sh, (sw - W) / 2, (sh - H) * 0.38


def zum_rasponi(zr, fps):
    """Rasponi zuma stila (vrijeme gotovog videa) → [(od, do)) pomaknuti pola sličice unatrag, spojeni kad se
    dodiruju, početak ≥ 0 (sendcmd krivo čita negativan početak). Sličica u trenutku t je u zumu kad je
    od ≤ t < do — ista pravila kao `_side_zoom` i mirne slike (s ≤ t < e)."""
    eps = 0.5 / fps
    res = []
    for s, e in sorted(zr):
        a, b = max(0.0, s - eps), e - eps
        if b <= a:
            continue
        if res and a <= res[-1][1] + 1e-6:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return res


def zum_naredbe(zr, factor, W, H, fps):
    """Zum stila u jednom lancu (M7.3d2b): `scale@zum` i `crop@zum` prebacuje `sendcmd` točno na sličicu.
    Izvan zuma scale je W×H → W×H (ffmpeg ne radi ništa) i crop na 0,0 (samo pomak pokazivača), pa se sličice
    bez zuma ne obrađuju; prije split + scale + crop + overlay na svakoj sličici (~25 % slike).
    Vraća (lanac filtara, tekst sendcmd datoteke); lanac ide iza boje, datoteka u _tmp/ (ffmpeg radi u mapi
    projekta)."""
    sw, sh, x, y = zum_velicina(factor, W, H)
    lines = []
    for a, b in zum_rasponi(zr, fps):
        lines.append(f"{a:.4f}-{b:.4f} "
                     f"[enter] scale@zum w {sw}, [enter] scale@zum h {sh}, "
                     f"[enter] crop@zum x {x:g}, [enter] crop@zum y {y:g}, "
                     f"[leave] scale@zum w {W}, [leave] scale@zum h {H}, "
                     f"[leave] crop@zum x 0, [leave] crop@zum y 0;")
    lanac = f"sendcmd=f=_tmp/zum.txt,scale@zum=w={W}:h={H}:flags=bicubic,crop@zum=w={W}:h={H}:x=0:y=0"
    return lanac, "\n".join(lines) + "\n"


def zum_nacin():
    """`SHOFE_ZUM=overlay` = stari graf (split + overlay), za usporedbu ili ako neki ffmpeg ne prihvati naredbe."""
    import os
    return "overlay" if os.environ.get("SHOFE_ZUM", "").strip().lower() == "overlay" else "naredbe"


def _src_of(proj, izvor):
    """Snimka za kratke komade (prijelazi): (datoteka, pomak njene 0 s u vremenu source.mp4)."""
    if izvor:
        return Path(izvor["datoteka"]).resolve(), float(izvor["pomak"])
    return Path(proj) / "source.mp4", 0.0


def _side_zoom(zr, factor, W, H, fps):
    """Zum stila za kadar A (prije reza) i B (iza reza) prijelaza: isti kao na glavnoj traci."""
    def on(t):
        return any(a <= t < b for a, b in zr)

    za = lambda x: zoom_chain(factor, W, H) if zr and on(x["t"] - 0.5 / fps) else None  # noqa: E731
    zb = lambda x: zoom_chain(factor, W, H) if zr and on(x["t"] + 0.5 / fps) else None  # noqa: E731
    return za, zb


# ---------------------------------------------------------------- glavno
def learn_vocabulary(proj, edit, words):
    """Rječnik uči iz ispravaka teksta u ovoj verziji; greška u rječniku nikad ne ruši render."""
    try:
        import rjecnik
        new, lost, _ = rjecnik.learn(proj, edit, words)
        rjecnik.report_learned(new, lost)
    except Exception as e:  # noqa: BLE001
        print(f"(rječnik nije ažuriran: {e})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("--brzo", action="store_true", help="brzi pregled u pola rezolucije")
    ap.add_argument("--kvaliteta", default="dobra", choices=["dobra", "visoka"])
    ap.add_argument("--kadar", default=None, help="sekunde gotovog reela, npr. 1,4.5,12 → PNG slike")
    ap.add_argument("--izlaz", default=None, help="ime izlazne datoteke")
    a = ap.parse_args()

    proj = Path(a.projekt).resolve()
    if not (proj / "edit.json").exists():
        die(f"nedostaje {proj / 'edit.json'}")
    render(proj, load_json(proj / "edit.json"), izlaz=a.izlaz, brzo=a.brzo, kvaliteta=a.kvaliteta, kadar=a.kadar)


GLASNOCA_PREDMEMORIJA = "glasnoca.json"   # _tmp/: izmjerena glasnoća po otisku zvučnog grafa (M7.3d2)
GLASNOCA_VERZIJA = 1                       # promijeni kad se promijeni način mjerenja/ispravka glasnoće


def glazba_ulaz(proj, music):
    """Put do pozadinske glazbe iz edit.json (relativno na projekt ili trenutnu mapu)."""
    mp = Path(music)
    if not mp.is_absolute():
        mp = (proj / mp) if (proj / mp).exists() else Path.cwd() / mp
    if not mp.exists():
        die(f"glazba ne postoji: {music}")
    return mp


def _otisak_ulaza(inputs):
    """Ulazi ffmpega za otisak: datoteke kao (ime, veličina, vrijeme izmjene), ostalo kao tekst."""
    out = []
    for x in inputs:
        pth = Path(str(x))
        if str(x).startswith("-") or not pth.is_file():
            out.append(str(x))
            continue
        st_ = pth.stat()
        out.append([str(pth.resolve()), st_.st_size, st_.st_mtime_ns])
    return out


def plan_glasnoce(proj, inputs, cuts, st, edit, total, parts, music, ispis=True):
    """Pjesma u videu: izmjeri govor i pjesme (EBU R128), izračunaj pojačanja i provjeri ih kroz limiter
    (najviše dvaput) → glasnoca (rječnik za render) ili None bez pjesama.

    Mjerenje je 2–4 prolaza kroz cijeli zvuk (za sat ~4 min na 2 jezgre), a rezultat ovisi samo o zvučnom grafu i
    ulaznim datotekama → spremi se pod otiskom u _tmp/glasnoca.json; ponovni render (drugi titlovi, efekti,
    naslov) ga uzme bez mjerenja (M7.3d2). Smije se zvati iz pozadinske niti (samo ffmpeg i datoteka u _tmp/)."""
    import copy
    import hashlib
    import json
    if not parts:
        return None
    proj = Path(proj)
    levels = song_levels(edit, len(song_spans(edit)[0]))
    ga0, last0 = audio_graph(cuts, st, edit, total, parts, None, bool(music))
    kljuc = hashlib.sha1(json.dumps([GLASNOCA_VERZIJA, TARGET_I, ga0, last0, levels, _otisak_ulaza(inputs)],
                                    ensure_ascii=False).encode("utf-8")).hexdigest()
    pf = proj / "_tmp" / GLASNOCA_PREDMEMORIJA
    try:
        mem = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mem = {}
    if isinstance(mem.get(kljuc), dict):
        if ispis:
            print("Glasnoća govora i pjesama: ista kao u prošlom renderu (bez ponovnog mjerenja)")
        return copy.deepcopy(mem[kljuc])

    def measure(lines, label, name):
        """Zvučni graf bez slike → momentarne glasnoće (EBU R128) u vremenu gotovog videa (prije brzine)."""
        fm = proj / "_tmp" / f"graf_{name}.txt"
        fm.parent.mkdir(exist_ok=True)
        fm.write_text(";\n".join(lines + [f"{label}ebur128=metadata=1,"
                                          "ametadata=mode=print:key=lavfi.r128.M:file=-[am]"]), encoding="utf-8")
        r = run([ffmpeg(), "-v", "error", "-nostdin", *inputs, *filter_script_args(fm), "-map", "[am]",
                 "-f", "null", "-"], cwd=proj)
        return parse_momentary(r.stdout)

    if ispis:
        print("Mjerim glasnoću govora i pjesama ...")
    glasnoca = loudness_plan(measure(ga0, last0, "glasnoca"), parts, levels)
    if not glasnoca:
        return None
    for _ in range(2):
        # limiter vrhova stisne glasne dijelove (bubanj!) pa su pjesma i video tiši od cilja: izmjeri što je
        # izašlo iz limitera i ispravi pojačanja (najviše dvaput)
        gk = {x["k"]: 10 ** (x["pojacanje"] / 20) for x in glasnoca["pjesme"]}
        gains = [gk.get(k, 1.0) for _, _, k in parts]
        ga, last = audio_graph(cuts, st, edit, total, parts, gains, bool(music))
        chk = loudness_plan(measure(ga + [f"{last}{final_gain(glasnoca['pojacanje'])}[lim]"], "[lim]",
                                    "provjera"), parts, levels)
        if not chk:
            break
        glasnoca["provjera"] = {"govor": chk["govor"], "ukupno": chk["ukupno"],
                                "pjesme": [x["izmjereno"] for x in chk["pjesme"]]}
        fix = {x["k"]: x["pojacanje"] for x in chk["pjesme"] if x["izmjereno"] is not None}
        if max([abs(v) for v in fix.values()] + [abs(chk["pojacanje"])]) < 0.4:
            break
        for x in glasnoca["pjesme"]:
            x["pojacanje"] = round(max(SONG_GAIN_MAX[0], min(SONG_GAIN_MAX[1],
                                                             x["pojacanje"] + 1.2 * fix.get(x["k"], 0.0))), 2)
        glasnoca["pojacanje"] = round(glasnoca["pojacanje"] + max(-6.0, min(6.0, 1.15 * chk["pojacanje"])), 2)
    mem = {k: v for k, v in list(mem.items())[-7:] if isinstance(v, dict)}   # zadnjih 8 mjerenja
    mem[kljuc] = glasnoca
    try:
        pf.parent.mkdir(exist_ok=True)
        pf.write_text(json.dumps(mem, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass   # predmemorija je samo ubrzanje
    return copy.deepcopy(glasnoca)


def render(proj, edit_raw, izlaz=None, brzo=False, kvaliteta="dobra", kadar=None, verzija=None,
           prevedi=True, ispis=True, izvor=None):
    """Montaža po `edit_raw` (rječnik u formatu edit.json) → video + SRT (+ FCPXML).

    izlaz   = putanja izlaza relativno na projekt (npr. "isjecci/K1.mp4"); None = nova verzija reel_vN.
    verzija = upiši u verzije/ (zadano: samo kad nema `izlaz`); prevedi = i prijevodi titlova.
    izvor   = drugi video umjesto source.mp4 (uspravni isječak podcasta): {"datoteka", "pomak", "W", "H"};
              njegova 0 s je `pomak` s source.mp4, pa vremena transkripta i rezova vrijede bez promjene.
    Vraća {"video", "srt", "trajanje", "kadrova", "zumova"} (za `kadar`: {"slike": [...]}).
    """
    import copy
    import napredak  # tijek za Shofe stranicu (bez SHOFE_NAPREDAK ne radi ništa)
    proj = Path(proj).resolve()
    sw = Stoperica()   # vrijeme po fazama (M7.3d2) → res["vremena"] i redak u ispisu
    if not kadar:
        napredak.faza("Pripremam montažu (rezovi, titlovi, efekti)", raspon=(0, 0))
    for f in ("project.json", "transcript.json", "source.mp4"):
        if not (proj / f).exists():
            die(f"nedostaje {proj / f}")
    if verzija is None:
        verzija = not izlaz
    pj = load_json(proj / "project.json")
    if (pj.get("podcast") or {}).get("skica") and not izvor:
        die("source.mp4 je još radna skica iz prvog rezija.py (mala slika, samo za transkript i govornike). Prvo "
            "govornici.py (i nastupi.py), pa rezija.py ponovo — složi puni program. Bez govornika: rezija.py --puna")
    words = load_words(proj)  # s govornicima ('g') ako postoji govornici.json → titl po govorniku (M18.4b3)
    edit = copy.deepcopy(edit_raw)
    edit_raw = copy.deepcopy(edit_raw)  # neizmijenjena kopija za verzije/edit_vN.json
    if smijeh.dopuni_edit(proj, edit):   # stari edit.json bez "smijeh" (M16.3c): verzija pamti što je u videu
        edit_raw["smijeh"] = edit["smijeh"]
    W, H, fps = pj["width"], pj["height"], pj["fps"]
    if izvor:
        W, H = izvor["W"], izvor["H"]
        src_in = ["-itsoffset", f"{float(izvor['pomak']):.4f}", "-i", Path(izvor["datoteka"]).resolve()]
    else:
        src_in = ["-i", proj / "source.mp4"]
    st = resolve_style(edit)
    speed = float(edit.get("brzina") or 1.0)
    if not 0.5 <= speed <= 2.0:
        die("brzina mora biti između 0.5 i 2.0")

    cuts, kept, total = build_cuts(words, edit, st, fps, pj["duration"])
    if not cuts:
        die("nema ničega za zadržati (svi odsječci su isključeni?)")
    highlights = {norm_word(x) for p in edit.get("naglasi", []) for x in p.split()}
    ws = out_words(words, kept, cuts, highlights)
    parts = song_out_parts(edit, cuts)
    music = edit.get("glazba")
    music_in = ["-stream_loop", "-1", "-i", glazba_ulaz(proj, music)] if music and not kadar else []
    mjerenje = None
    if parts and not kadar:
        # glasnoća pjesama (2–4 prolaza kroz zvuk) mjeri se u pozadini dok se traže lica i slažu titlovi (M7.3d2)
        from concurrent.futures import ThreadPoolExecutor
        _pool = ThreadPoolExecutor(max_workers=1)
        mjerenje = _pool.submit(plan_glasnoce, proj, list(src_in) + music_in, cuts, st, edit, total, parts,
                                music, ispis)
        _pool.shutdown(wait=False)
    sw("rezovi")

    # fontovi i titlovi u mapi projekta (izbjegava Windows probleme s putanjama u ffmpeg filterima)
    fdir = proj / "fonts"
    fdir.mkdir(exist_ok=True)
    for f in FONTS_DIR.glob("*.ttf"):
        if not (fdir / f.name).exists():
            shutil.copy2(f, fdir / f.name)
    fx, fx_notes = efekti.plan(edit, cuts, fps, total)
    px = efekti.prijelaz_fx(fx)
    if len(px) > MAX_PRIJELAZA:
        fx_notes.append(f"prijelaza je {len(px)}; u videu je prvih {MAX_PRIJELAZA} (ostali preskočeni)")
        drop = {x["id"] for x in px[MAX_PRIJELAZA:]}
        fx = [x for x in fx if x["id"] not in drop]
        px = px[:MAX_PRIJELAZA]
    if izvor:  # drugi izvor (uspravni isječak podcasta): lice iz source.mp4 tu ne vrijedi → zum prema sredini
        for x in fx:
            x["p"].pop("lice", None)
    subs = "subtitles=filename=captions.ass:fontsdir=fonts"
    import boja
    grade, boja_napomena = boja.grade(st, proj, cuts, izvor)   # ime boje ili izmjereno prema uzorku (stil iz uzorka)
    factor, zr = zoom_ranges(cuts, st, ws, fps)
    sw("efekti")
    import montaza
    import titlovi_lice
    karta_lica, mx = None, []
    if montaza.ima_pokrete(st) and ws:   # stil montaže: zumovi na naglasku / kroz rečenicu, prema licu
        lk, korak, _ = titlovi_lice.karta_rendera(proj, cuts, total, izvor)
        karta_lica = (lk, korak) if lk is not None else None
        zauzeto = efekti.kamera_spans(fx) + [(x["s"] - 0.1, x["e"] + 0.1) for x in px]
        mx = montaza.pokreti(ws, st, fps, total, zauzeto, zr,
                             (lambda t: titlovi_lice.lice_u(lk, korak, cuts, t)) if karta_lica else None, factor)
    fxv = sorted(fx + mx, key=lambda x: x["s"])   # efekti + pokreti stila montaže (slika)
    if fxv:  # gdje je efekt kamere, stil ne zumira sam na rezu (zum na zum)
        zr = [[a, b] for a, b in subtract_spans(zr, efekti.kamera_spans(fxv)) if b - a >= 2.0 / fps]
    lica, lica_napomena = None, None
    if edit.get("titlovi", True) and edit.get("titlovi_lice", True) and ws:   # titlovi ne prekrivaju lice
        lica, lica_napomena = titlovi_lice.iz_rendera(proj, cuts, total, W, H, zr, factor, fxv, izvor,
                                                      karta_=karta_lica)
    sw("lica")
    sp_r, sp_files = None, {}
    if spica.aktivna(edit) and not izlaz and izvor is None:  # špica samo u glavnom videu, ne u isječcima
        sp_r = spica.raspored(edit, cuts, speed, fps, total / speed, ws)
        sp_files = spica.pripremi(proj, edit, W, H, fps, st.get("boja_isticanja", "#FF7A00"), ispis=ispis)
        for note in sp_files["napomene"]:
            print(f"  ! špica: {note}")
        sw("špica")
    final = sp_r["ukupno"] if sp_r else total / speed
    # HTML grafika (HyperFrames): plan u vremenu gotovog videa; prozirni komadi se renderiraju već sad (predmemorija),
    # da titlovi znaju gdje stoji kartica i zaobiđu je (M5.10a); u video idu nakon glavnog prolaza
    gx, g_notes = grafika.plan(fx, speed, fps, sp_r, final, stil=st)
    fx_notes += g_notes
    prepreke, g_nove = [], set()
    if gx and edit.get("titlovi", True) and edit.get("titlovi_grafika", True) and ws:
        mjesto_za_titl(ws, st, W, H, total, gx, fx)
        prepreke, p_notes, g_nove = prepreke_grafike(proj, gx, fx, W, H, fps, ispis=ispis)
        fx_notes += p_notes
        sw("grafika")
    pomaknuto, uz_grafiku = write_ass(proj / "captions.ass", ws, st, edit, W, H, total, spoj=split_spans(izvor, cuts), fx=fx,
                          lica=lica, prepreke=prepreke)
    if lica_napomena:
        fx_notes.append(f"titlovi ne zaobilaze lice: {lica_napomena}")
    sw("titlovi")


    if kadar:
        times = [float(x) for x in str(kadar).split(",") if x.strip()]
        pairs = []
        for t in times:
            m, dio = spica.iz_konacnog(t, sp_r)
            if dio:  # kadar iz špice
                off = t - sp_r["at"] if dio == "uvod" else t - sp_r["at"] - sp_r["uvod"] - (sp_r["glavni"] - sp_r["at"])
                pairs.append((t, ("file", sp_files[dio], max(0.0, off))))
            else:
                pairs.append((t, ("main", m)))
        g_notes = []

        def na_grafiku(png, t, cisto=None):  # HTML grafika preko slike (ista sličica kao u videu); pozadina prva
            for dio in grafika.faze(gx):
                hit, note = grafika.za_sliku(proj, dio, t, W, H, fps) if dio else (None, None)
                if hit:
                    grafika.na_sliku(png, hit[0], hit[1], proj, cisto=cisto)
                elif note:
                    g_notes.append(note)
        slike = stills_mode(pairs, proj, cuts, zr, factor, grade, subs, speed, W, H, total, izvor,
                            fx=fxv, fps=fps, graf=na_grafiku if gx else None)
        for note in g_notes:
            print(f"  ! {note}")
        return {"slike": slike}

    eps = 0.5 / fps
    sel = zbroj_izraza(f"between(t,{c['a'] - eps:.4f},{c['b'] - eps:.4f})" for c in cuts)
    zum_txt = proj / "_tmp" / "zum.txt"
    if zr and zum_nacin() == "overlay":
        g = [f"[0:v]select='{sel}',setpts=N/FRAME_RATE/TB,{grade},split=2[base][zs]"]
        en = zbroj_izraza(f"between(t,{a:.4f},{b - 1e-4:.4f})" for a, b in zum_rasponi(zr, fps))
        g.append(f"[zs]{zoom_chain(factor, W, H)}[zz]")
        g.append(f"[base][zz]overlay=0:0:enable='{en}'[v1]")
    elif zr:   # zum samo na sličicama u zumu (sendcmd prebacuje scale/crop), bez split + overlay
        lanac, naredbe = zum_naredbe(zr, factor, W, H, fps)
        zum_txt.parent.mkdir(exist_ok=True)
        zum_txt.write_text(naredbe, encoding="utf-8")
        g = [f"[0:v]select='{sel}',setpts=N/FRAME_RATE/TB,{grade},{lanac}[v1]"]
    else:
        g = [f"[0:v]select='{sel}',setpts=N/FRAME_RATE/TB,{grade}[v1]"]
    n = len(cuts)
    inputs = list(src_in) + music_in

    vmain = "[v1]"
    if px:  # prijelazi na rezovima: svaki pripremljen zasebno (dva komada snimke + xfade), jedan ulaz, preko glavne trake
        src, off = _src_of(proj, izvor)
        prvi = sum(1 for x in inputs if str(x) == "-i")
        za, zb = _side_zoom(zr, factor, W, H, fps)
        sw("graf")
        inputs += prijelazi.pripremi(px, src, off, W, H, fps, grade, za, zb, proj, ispis=ispis)
        g += prijelazi.graf(px, prvi, "[v1]", "[v1p]", fps)
        vmain = "[v1p]"
        sw("prijelazi")
    pre_subs = efekti.freeze_chain(fx, fps) + efekti.video_chain(fxv, W, H, fps, cmd_dir=proj)
    # efekti s maskom osobe (tekst iza osobe, nova pozadina, grafika --iza): ista slika bez titlova u zasebnu
    # datoteku — maska osobe se računa iz nje (titlovi i natpisi u slici zbune model)
    cisto = proj / "_tmp" / "grafika" / "cisto.mp4" if (grafika.treba_cisto(fx) and not kadar) else None
    if cisto:
        cisto.parent.mkdir(parents=True, exist_ok=True)
        g.append(vmain + ",".join(pre_subs or ["null"]) + ",split=2[vpre][vcl]")
        g.append("[vcl]" + (f"setpts=PTS/{speed}," if speed != 1.0 else "")
                 + (f"scale={W // 2}:-2," if brzo else "") + "format=yuv420p[vcisto]")
        vtail = "[vpre]" + subs
    else:
        vtail = vmain + ",".join(pre_subs + [subs])
    if speed != 1.0:
        vtail += f",setpts=PTS/{speed}"
    if brzo:
        vtail += f",scale={W // 2}:-2"
    vlab, alab = ("[vout0]", "[aout0]") if sp_r else ("[vout]", "[aout]")
    g.append(vtail + f",format=yuv420p{vlab}")

    def measure(lines, label, name):
        """Zvučni graf bez slike → momentarne glasnoće (EBU R128) u vremenu gotovog videa (prije brzine)."""
        fm = proj / "_tmp" / f"graf_{name}.txt"
        fm.parent.mkdir(exist_ok=True)
        fm.write_text(";\n".join(lines + [f"{label}ebur128=metadata=1,"
                                          "ametadata=mode=print:key=lavfi.r128.M:file=-[am]"]), encoding="utf-8")
        r = run([ffmpeg(), "-v", "error", "-nostdin", *inputs, *filter_script_args(fm), "-map", "[am]",
                 "-f", "null", "-"], cwd=proj)
        return parse_momentary(r.stdout)

    sw("graf")
    glasnoca, gains = (mjerenje.result() if mjerenje else None), None   # čeka pozadinsko mjerenje (ako još traje)
    if glasnoca:
        gk = {x["k"]: 10 ** (x["pojacanje"] / 20) for x in glasnoca["pjesme"]}
        gains = [gk.get(k, 1.0) for _, _, k in parts]
        ga, last = audio_graph(cuts, st, edit, total, parts, gains, bool(music))
        if ispis:
            for line in loudness_lines(glasnoca, edit):
                print(line)
    else:
        ga, last = audio_graph(cuts, st, edit, total, parts, None, bool(music))
    g += ga
    sw("glasnoća")
    # zvučni efekti (M5.2b): uz prijelaze, trzaj, zamrzni … ispod glasa; razina naspram izmjerenog govora
    songs = [(s, e) for s, e, _ in parts]
    zv, zv_notes = zvukovi.plan(fx, edit, st, songs, total) if fx else ([], [])
    if zv:
        try:
            zvukovi.pripremi(proj, zv)
        except FileNotFoundError as ex:
            die(str(ex))
        gv, lv = audio_graph(cuts, st, edit, total, parts, None, False)   # samo govor (bez glazbe)
        zvukovi.razine(zv, measure(gv, lv, "zvukovi"), edit, songs)
        g += zvukovi.graf(zv, sum(1 for x in inputs if str(x) == "-i"), last, "[zmix]")
        inputs += zvukovi.ulazi(zv)
        last = "[zmix]"
        sw("zvukovi")
    atail = f"{last}"
    atail += f"atempo={speed}," if speed != 1.0 else ""
    fades = audio_fades(edit, total / speed)
    if glasnoca:  # jedno stalno pojačanje do −14 LUFS + limiter vrhova (4× nadotipkavanje = true peak)
        g.append(f"{atail}{final_gain(glasnoca['pojacanje'])},aresample=48000{fades}{alab}")
    else:
        g.append(f"{atail}loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000{fades}{alab}")
    if sp_r:  # uvodna (iza najave ili na početku) i odjavna špica u istom prolazu kodiranja
        sg, sin = spica.graf(sp_r, sp_files, sum(1 for x in inputs if str(x) == "-i"), brzo, W, fps, speed)
        g += sg
        inputs += sin

    # slika iz zasebnog otvaranja iste snimke (-an): zvuk (loudnorm gleda ~3 s unaprijed) tada ne tjera
    # dekodiranje slike unaprijed, pa se ispred overlaya (zum, prijelazi) ne gomilaju sličice (~0,3 GB kod 1080×1920)
    vi = sum(1 for x in inputs if str(x) == "-i")
    inputs += ["-an", *src_in]
    g = [x.replace("[0:v]", f"[{vi}:v]") for x in g]
    fg = proj / "_tmp" / "graf.txt"
    fg.parent.mkdir(exist_ok=True)
    fg.write_text(";\n".join(g), encoding="utf-8")

    v = None
    if izlaz:
        out = proj / izlaz
        out.parent.mkdir(parents=True, exist_ok=True)
    else:
        v = verzije.next_number(proj)
        out = proj / (f"reel_v{v}_pregled.mp4" if brzo else f"reel_v{v}.mp4")
    rel = out.relative_to(proj).as_posix()  # ffmpeg radi u mapi projekta

    preset, crf = ("ultrafast", 26) if brzo else (("medium", 17) if kvaliteta == "visoka" else ("veryfast", 18))
    cmd = [ffmpeg(), "-y", "-v", "error", *inputs, *filter_script_args(fg),
           "-map", "[vout]", "-map", "[aout]", "-r", fps,
           "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-profile:v", "high",
           *AAC_GOTOVO, "-movflags", "+faststart", rel]
    if cisto:
        cmd += ["-map", "[vcisto]", "-r", fps, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
                "-pix_fmt", "yuv420p", cisto.relative_to(proj).as_posix()]
    if ispis:
        print(f"Renderiram {rel} ({st.get('naziv', edit.get('stil'))}, {n} rezova)...")
    kraj_glavnog = 0.85 if gx else 0.97   # HTML grafika je još jedan prolaz kroz cijeli video
    napredak.faza(f"Renderiram {out.name}", final, izlaz=out, raspon=(0, kraj_glavnog))
    sw("graf")
    run(cmd, cwd=proj)
    sw("kodiranje")
    # true peak ≤ −1 dBTP i nakon AAC-a (M14.2b4a): limiter drži vrh prije kodiranja, a koder ga zna preskočiti
    vrh = None if brzo else popravi_vrh(out, cwd=proj)
    if vrh:
        fx_notes.append(f"vrh zvuka nakon kodiranja bio {vrh['prije']:+.1f} dBTP → zvuk ponovo kodiran "
                        f"{vrh['stisano']:.1f} dB tiše ({vrh['poslije']:+.1f} dBTP, {vrh['lufs']:.1f} LUFS)")
    sw("vrh zvuka")
    napredak.faza("Dovršavam (titlovi, DaVinci timeline)", raspon=(kraj_glavnog, kraj_glavnog))

    # HTML grafika (HyperFrames): komadi preko gotovog videa u jednom dodatnom prolazu (zvuk se kopira)
    g_lines = []
    if gx:
        ok, msg = grafika.stanje()
        if not ok and any(grafika.treba_hyperframes(g) for g in gx):   # iza, pozadina: bez HyperFramesa
            bez = [g for g in gx if grafika.treba_hyperframes(g)]
            fx_notes.append(f"grafika nije u videu ({len(bez)}): {msg}")
            gx = [g for g in gx if not grafika.treba_hyperframes(g)]
        if gx:
            try:
                g_lines = grafika.umetni(proj, gx, out, W, H, fps, preset=preset, crf=crf, ispis=ispis,
                                         cisto=cisto if cisto and cisto.exists() else None, vec_nove=g_nove)
            except (grafika.Greska, subprocess.TimeoutExpired) as ex:
                fx_notes.append(f"grafika nije u videu: {ex}")
        sw("grafika")
    if cisto and cisto.exists():
        cisto.unlink()
    trajanja, napomena = provjera_trajanja(out, final)
    if napomena:
        fx_notes.append(napomena)
    napredak.faza("Dovršavam (titlovi, DaVinci timeline)", raspon=(0.97, 0.97))
    # titlovi kao datoteka uz video (isto ime → YouTube, VLC i DaVinci ih nađu)
    srt = out.with_suffix(".srt")
    cues = titlovi.make_cues([dict(w, s=w["s"] / speed, e=w["e"] / speed) for w in ws], total / speed, fps)
    cues = spica.pomakni_cues(cues, sp_r)
    titlovi.write_srt(srt, cues)
    translated = []
    if prevedi:
        import prijevod  # engleski (ili drugi) titlovi, ako ih projekt već prevodi
        translated = prijevod.for_render(proj, cues, out)
    sw("srt")
    import davinci  # timeline za DaVinci Resolve s istim rezovima (originalne snimke)
    resolve_lines = davinci.for_render(proj, edit_raw, out, izvor=izvor, glavni=not izlaz and izvor is None,
                                       spica={"r": sp_r, "files": sp_files} if sp_r else None)
    sw("davinci")
    if not izlaz and not brzo:  # epizoda / dulji YouTube video s temama: poglavlja uz video
        import epizoda
        resolve_lines += epizoda.for_render(proj, edit_raw, out, W, H, final)
        sw("poglavlja")
    if verzija and v is not None:  # nova verzija: točno ovaj edit.json, datum, trajanje; korisnik sada gleda nju
        verzije.record_render(proj, v, edit_raw, out.name, final, brzo, kvaliteta)
        learn_vocabulary(proj, edit_raw, words)
    sw("verzije")
    napredak.gotov_izlaz(out)
    fx_lines = g_lines + [f"  ! {x}" for x in fx_notes + zv_notes]
    if fx:
        fx_lines.append(f"Efekti: {len(fx)} ({', '.join(x['id'] + ' ' + x['tip'] for x in fx)}); "
                        "u DaVinci timelineu prijelazi kao Cross Dissolve, ostali kao oznake; popis: python efekti.py "
                        f"{proj.name} popis")
    if zv:
        fx_lines.append(zvukovi.opis_linija(zv))
    if zr or mx or st.get("montaza") not in (None, "mirno"):
        fx_lines.append(montaza.opis(st, zr, mx))
    if boja_napomena:
        fx_lines.append(boja_napomena[0].upper() + boja_napomena[1:])
    if pomaknuto - uz_grafiku:
        fx_lines.append(f"Titlovi maknuti s lica: {pomaknuto - uz_grafiku} komada (ispod brade ili iznad glave; "
                        "isključi: \"titlovi_lice\": false)")
    if prepreke:
        fx_lines.append(f"Titlovi zaobilaze HTML grafiku: {len(prepreke)} grafika, {uz_grafiku} komada titla "
                        "pomaknuto (isključi: \"titlovi_grafika\": false)")
    res = {"video": out, "srt": srt, "trajanje": final, "kadrova": n, "zumova": len(zr), "montaza": st.get("montaza"),
           "krupno": [[round(a, 3), round(b, 3)] for a, b in zr],
           "pokreti": [{"tip": x["tip"], "s": round(x["s"], 3), "e": round(x["e"], 3),
                       "zum": x["p"].get("zum")} for x in mx], "glasnoca": glasnoca, "vrh": vrh,
           "titlovi_s_lica": pomaknuto - uz_grafiku, "titlovi_uz_grafiku": uz_grafiku,
           "grafika_okviri": [[round(a_, 3), round(b_, 3), *o] for a_, b_, o in prepreke],
           "efekti": [x["id"] for x in fx],
           "zvukovi": [{k: (str(v) if k == "datoteka" else v) for k, v in z.items()} for z in zv],
           "vremena": sw.rjecnik(), "trajanja": trajanja, "ispis": translated + resolve_lines + fx_lines}
    if not ispis:
        return res
    removed = [s["id"] for s in edit["odsjecci"] if not s.get("zadrzi", True)]
    print(f"\nGotovo: {out}" + (f"  (verzija {v}; popis i usporedba: python verzije.py {proj.name})" if v else ""))
    print(f"Titlovi za YouTube: {srt.name}")
    if sp_r:
        print(spica.opis(sp_r, edit))
    for line in translated:
        print(line)
    for line in resolve_lines + fx_lines:
        print(line)
    sp_dod = (sp_r["uvod"] + sp_r["odjava"]) if sp_r else 0.0      # špica nije „neizrezano"
    sp_txt = f", špica +{sp_dod:.1f}s" if sp_dod else ""
    print(f"Trajanje: {fmt_time(pj['duration'])} → {fmt_time(final)}  (izrezano {pj['duration'] - (final - sp_dod):.1f}s"
          f"{sp_txt}, {n} kadrova, {len(zr)} zumova)")
    if removed:
        print(f"Izbačeni odsječci: {', '.join('#' + str(i) for i in removed)}")
    if edit.get("izrezi"):
        print(f"Izrezano naredbama (dijelova: {len(edit['izrezi'])}), popis: python uredi.py {proj.name} popis")
    print(sw.redak("Vrijeme rendera"))
    return res


def audio_fades(edit, dur):
    """edit.json "pretapanje_zvuka": [ulaz s, izlaz s] (isječak iz pjesme: krene na udarac, utiša se na kraju)."""
    p = edit.get("pretapanje_zvuka")
    if not p:
        return ""
    try:
        a, b = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return ""
    a, b = max(0.0, min(a, dur / 4)), max(0.0, min(b, dur / 3))
    out = f",afade=t=in:d={a:.3f}" if a > 0 else ""
    if b > 0:
        out += f",afade=t=out:st={max(0.0, dur - b):.3f}:d={b:.3f}"
    return out


SINKRO_TOL = 0.15     # s: zvuk i slika gotovog videa smiju se razlikovati najviše ovoliko (AAC okvir + sličica)
TRAJANJE_TOL = 0.5    # s: gotov video naspram plana (rezovi, brzina, špica)


def trajanja_toka(path):
    """Trajanje slike i zvuka u gotovom videu (s) iz ffprobea; None za tok koji ne postoji ili se ne da pročitati."""
    try:
        r = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "stream=codec_type,duration",
                            "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        streams = json.loads(r.stdout or "{}").get("streams", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    out = {}
    for s in streams:
        k = {"video": "slika", "audio": "zvuk"}.get(s.get("codec_type"))
        try:
            if k and k not in out:
                out[k] = round(float(s["duration"]), 3)
        except (KeyError, ValueError, TypeError):
            pass
    return out


def provjera_trajanja(path, plan):
    """Gotov video: traju li slika i zvuk isto i koliko plan kaže (M7.3e: na epizodi od sat vremena zvuk je
    kasnio ~0,5 s, a nijedna provjera to nije vidjela). → (trajanja, napomena za Marka ili None)."""
    t = trajanja_toka(path)
    t["plan"] = round(float(plan), 3)
    v, a = t.get("slika"), t.get("zvuk")
    problemi = []
    if v is not None and a is not None and abs(a - v) > SINKRO_TOL:
        problemi.append(f"zvuk traje {fmt_time(a)}, slika {fmt_time(v)} (razlika {a - v:+.2f} s)")
    if v is not None and abs(v - plan) > TRAJANJE_TOL:
        problemi.append(f"slika traje {fmt_time(v)}, a plan {fmt_time(plan)}")
    t["ok"] = not problemi
    if not problemi:
        return t, None
    return t, ("PROVJERA TRAJANJA: " + "; ".join(problemi)
               + " — moguće je da zvuk ne prati usne; javi agentu (GitHub issue) s ispisom rendera")


REZOVI_GRUPA = 32    # rezova u grupi: zvuk se reže grubo po grupi, pa točno unutar grupe


def _cut_piece(i, c, src):
    d = c["b"] - c["a"]
    return (f"{src}atrim={c['a']:.4f}:{c['b']:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:d=0.008,afade=t=out:st={max(d - 0.012, 0):.4f}:d=0.012[c{i}]")


def audio_cut_lines(cuts):
    """Zvuk izrezan na rezove, točno na uzorak, s mikro-pretapanjem (bez pucketanja) → [vraw].

    Svaki rez je `atrim` + `concat`. Iznad 250 rezova (epizoda) zvuk je prije išao kroz
    `aselect='between(t,…)+…'`, a aselect bira cijele zvučne okvire (AAC 1024 uzorka = 21 ms): na svakom rezu
    okvir viška ili manjka, pa je zvuk na kraju sata kasnio za slikom ~0,5 s (M7.3e). Jedan asplit sa svim
    rezovima je točan, ali svaki okvir prolazi kroz sve atrime (sat: 818 rezova 5 min, 17 min: 228 rezova 18 s).
    Zato dvije razine: grubi atrim po grupi od REZOVI_GRUPA rezova (vremena ostaju izvorna), pa točni atrim
    reza unutar grupe — po okviru ~n/32 + 32 filtera (sat 52 s, 17 min 6 s; aselect 16 s / 5 s)."""
    n = len(cuts)
    g = []
    if n <= REZOVI_GRUPA:   # isti graf kao prije M7.3e
        g.append(f"[0:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)))
        g += [_cut_piece(i, c, f"[s{i}]") for i, c in enumerate(cuts)]
    else:
        grupe = [list(range(k, min(n, k + REZOVI_GRUPA))) for k in range(0, n, REZOVI_GRUPA)]
        g.append(f"[0:a]asplit={len(grupe)}" + "".join(f"[g{k}]" for k in range(len(grupe))))
        for k, idx in enumerate(grupe):
            a, b = min(cuts[i]["a"] for i in idx), max(cuts[i]["b"] for i in idx)
            g.append(f"[g{k}]atrim={max(0.0, a - 0.05):.4f}:{b + 0.05:.4f},asplit={len(idx)}"
                     + "".join(f"[s{i}]" for i in idx))
            g += [_cut_piece(i, cuts[i], f"[s{i}]") for i in idx]
    g.append("".join(f"[c{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[vraw]")
    return g


def audio_graph(cuts, st, edit, total, parts, gains, music):
    """Zvučni dio filtergrafa do miksa (bez završne glasnoće) → (filteri, oznaka izlaza).
    parts = pjesme u videu [(od, do, k)], gains = faktor po dijelu pjesme (None = 1), music = ulaz 1:a."""
    g = audio_cut_lines(cuts)
    clean = "," + cisti_govor() if st.get("zvuk_ciscenje", True) else ""
    speech_chain = f"highpass=f=70{clean},acompressor=threshold=-21dB:ratio=3:attack=5:release=120:makeup=2"
    spans = [(s, e) for s, e, _ in parts]
    gm = song_gain_expr(spans)
    if gm:  # pjesme: zvuk za glazbu (bez čišćenja šuma i govornog kompresora), pretapanje 0,25 s
        gw = song_gain_expr(spans, gains=gains)
        g.append("[vraw]asplit=2[vsp][vmu]")
        g.append(f"[vsp]{speech_chain},volume='1-({gm})':eval=frame[vs]")
        g.append(f"[vmu]{MUSIC_CHAIN},volume='{gw}':eval=frame[vm]")
        g.append("[vs][vm]amix=inputs=2:duration=first:normalize=0[voice]")
    else:
        g.append(f"[vraw]{speech_chain}[voice]")
    if not music:
        return g, "[voice]"
    vol = float(edit.get("glazba_glasnoca") or -20)
    g.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.3f},asetpts=PTS-STARTPTS,"
             f"loudnorm=I=-16:TP=-2,aresample=48000,volume={vol}dB,afade=t=in:d=0.6,"
             f"afade=t=out:st={max(total - 1.5, 0):.3f}:d=1.5"
             + (f",volume='1-({gm})':eval=frame" if gm else "") + "[mus]")  # pozadinska glazba šuti dok bend svira
    g.append("[voice]asplit=2[vo][sc]")
    g.append("[mus][sc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[duck]")
    g.append("[vo][duck]amix=inputs=2:duration=first:normalize=0[mix]")
    return g, "[mix]"


def stills_mode(kadar, proj, cuts, zr, factor, grade, subs, speed, W, H, total, izvor=None, fx=(), fps=30,
                graf=None):
    """kadar = "1,4.5" (sekunde gotovog videa) ili [(oznaka, ("main", t) | ("file", datoteka, t))] (špica).
    graf(png, t) = HTML grafika preko slike (grafika.py)."""
    if isinstance(kadar, list):
        pairs = kadar
    else:
        pairs = [(float(x), ("main", float(x))) for x in str(kadar).split(",") if x.strip()]
    pngs = []
    for k, (t, src_spec) in enumerate(pairs):
        png = proj / f"kadar_{k + 1}_{t:g}s.png"
        if src_spec[0] == "file":
            run([ffmpeg(), "-y", "-v", "error", "-ss", f"{src_spec[2]:.3f}", "-i", src_spec[1], "-frames:v", "1",
                 png.name], cwd=proj)
            pngs.append(png)
            continue
        pre = min(max(src_spec[1] * speed, 0), total - 0.01)
        pre_src = efekti.still_time(fx, pre) if fx else pre   # zamrznuti kadar: prva sličica efekta
        px = prijelazi.u_prijelazu(efekti.prijelaz_fx(fx), pre_src) if fx else None
        if px:  # usred prijelaza: oba komada snimke + xfade, ista sličica kao u videu
            src, off = _src_of(proj, izvor)
            za, zb = _side_zoom(zr, factor, W, H, fps)
            rep = efekti.video_chain(fx, W, H, fps, T=f"{pre:.4f}", cmd_dir=proj)
            run(prijelazi.slika(px, pre_src, src, off, W, H, fps, grade, za(px), zb(px), rep + [subs], png.name,
                                proj), cwd=proj)
            if graf:
                cist = proj / ("_cisto_" + png.name)
                run(prijelazi.slika(px, pre_src, src, off, W, H, fps, grade, za(px), zb(px), rep or ["null"],
                                    cist.name, proj), cwd=proj)
                graf(png, t, cist)
                cist.unlink(missing_ok=True)
            pngs.append(png)
            continue
        c = next((c for c in cuts if c["o"] <= pre_src < c["o"] + (c["b"] - c["a"])), cuts[-1])
        src_t = c["a"] + (pre_src - c["o"])
        chain = [grade]
        if any(s <= pre < e for s, e in zr):
            chain.append(zoom_chain(factor, W, H))
        chain += [f"setpts=PTS-STARTPTS+{pre:.3f}/TB"]
        chain += efekti.video_chain(fx, W, H, fps, T=f"{pre:.4f}", cmd_dir=proj) if fx else []
        src, off = (Path(izvor["datoteka"]).resolve(), float(izvor["pomak"])) if izvor else ("source.mp4", 0.0)
        run([ffmpeg(), "-y", "-v", "error", "-ss", f"{max(0.0, src_t - off):.3f}", "-i", src, "-frames:v", "1",
             "-vf", ",".join(chain + [subs]), png.name], cwd=proj)
        if graf:
            cist = proj / ("_cisto_" + png.name)     # ista slika bez titlova (maska osobe)
            run([ffmpeg(), "-y", "-v", "error", "-ss", f"{max(0.0, src_t - off):.3f}", "-i", src, "-frames:v", "1",
                 "-vf", ",".join(chain), cist.name], cwd=proj)
            graf(png, t, cist)
            cist.unlink(missing_ok=True)
        pngs.append(png)
    if len(pngs) > 1:
        tw = 360
        args = []
        for p in pngs:
            args += ["-i", p.name]
        fc = "".join(f"[{i}:v]scale={tw}:-2[s{i}];" for i in range(len(pngs)))
        fc += "".join(f"[s{i}]" for i in range(len(pngs))) + f"hstack=inputs={len(pngs)}"
        run([ffmpeg(), "-y", "-v", "error", *args, "-filter_complex", fc, "kadrovi.png"], cwd=proj)
        print(f"Kadrovi: {proj / 'kadrovi.png'}")
        return pngs + [proj / "kadrovi.png"]
    print(f"Kadar: {pngs[0]}")
    return pngs


if __name__ == "__main__":
    main()
