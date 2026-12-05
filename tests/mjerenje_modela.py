"""M8.1a: koji whisper model piše bolji hrvatski tekst za titlove? Usporedba modela na istom govoru.

SPEC modul 4: „na testnom reelu Marko ispravlja najviše 2 riječi". Reel (< 5 min) i whisper u sigurnosnoj mreži
idu whisperom large-v3-turbo; ovdje se isti FLEURS hr govor transkribira s više modela (zadano: turbo i
hrvatski fine-tune, `pretvori_hr_whisper.py`) kroz pravi transcribe.py, serijski (kao reel) i skupno (duga
snimka), i mjeri ono što Marko vidi u titlu:

- WER (mala slova, bez interpunkcije — kao sva dosadašnja mjerenja) i WER s velikim slovima,
- interpunkcija: koliko rečenica završi točkom/upitnikom/uskličnikom, zarezi, veliko slovo na početku rečenice,
- pogrešaka u minuti govora (= otprilike koliko riječi Marko ispravlja u reelu od 60 s),
- ispuštene rečenice, vremena riječi (karaoke), brzina, RAM,
- primjeri rečenica u kojima se modeli najviše razlikuju.

    python tests/mjerenje_modela.py rad --govor govor-fleurs --modeli turbo=large-v3-turbo,hr=hr-model \
        --nacini serijski,skupno

Pravilo za zadani model reela (vidi `pravilo`): novi model mora biti točniji za ≥ 1 bod WER-a u oba načina,
ne lošiji u velikim slovima i interpunkciji, vremena riječi ≥ 90 %, ne više ispuštenih rečenica i ne sporiji
od 1,25× turba. Točnost se ne razlikuje po sustavu; brzina da (CI stroj).
"""

import argparse
import datetime as _dt
import json
import os
import platform
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mjerenje_transkripcije as mt  # noqa: E402

KRAJ = re.compile(r"[.?!…]+[\"'”“»)]*$")
NACINI = ("serijski", "skupno")
# pravilo za zadano (M8.1a)
BOLJE_BAREM = 0.01          # WER barem 1 bod niži u svakom načinu
INTERPUNKCIJA_BAREM = 0.9   # krajeva rečenica barem 90 % onoliko koliko ih ima turbo
VREMENA_BAREM = 0.90
ISPUSTENE_VISE_NAJVISE = 0.01
SPORIJE_NAJVISE = 1.25


def rijeci_velikim(tekst):
    """Riječi s velikim slovima (bez interpunkcije) — „Kutina" ≠ „kutina"."""
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", tekst))


def _ref_tekst(recenice):
    return " ".join(r["t"] for r in recenice)


def _hyp_tekst(words):
    return " ".join(w["w"].strip() for w in words)


def pocetci_recenica(tokeni):
    """Indeksi riječi (u popisu tokena s interpunkcijom) koje počinju rečenicu."""
    out, novi = [], True
    for i, t in enumerate(tokeni):
        if not re.search(r"[^\W_]", t):
            continue
        if novi:
            out.append(i)
        novi = bool(KRAJ.search(t))
    return out


def _veliko(t):
    m = re.search(r"[^\W\d_]", t)
    return bool(m) and m.group(0).isupper()


def pisanje(recenice, words):
    """Ono što se vidi u titlu, a WER (mala slova, bez interpunkcije) ne vidi."""
    ref_t, hyp_t = _ref_tekst(recenice), _hyp_tekst(words)
    ref_v, hyp_v = rijeci_velikim(ref_t), rijeci_velikim(hyp_t)
    ref_tok, hyp_tok = ref_t.split(), hyp_t.split()
    kraj_ref = sum(bool(KRAJ.search(t)) for t in ref_tok)
    kraj_hyp = sum(bool(KRAJ.search(t)) for t in hyp_tok)
    poc = pocetci_recenica(hyp_tok)
    govor_min = sum(r["e"] - r["s"] for r in recenice) / 60
    ref_m, hyp_m = mt.normaliziraj(ref_t), mt.normaliziraj(hyp_t)
    pogr = mt.udaljenost(ref_m, hyp_m)
    pogr_v = mt.udaljenost(ref_v, hyp_v)
    return {"wer_veliko": round(pogr_v / max(1, len(ref_v)), 4),
            "kraj_recenice": kraj_hyp, "kraj_recenice_ref": kraj_ref,
            "kraj_udio": round(kraj_hyp / max(1, kraj_ref), 3),
            "zareza": hyp_t.count(","), "zareza_ref": ref_t.count(","),
            "veliko_na_pocetku": round(sum(_veliko(hyp_tok[i]) for i in poc) / max(1, len(poc)), 3),
            "govor_min": round(govor_min, 2),
            "pogresaka_u_minuti": round(pogr / max(1e-9, govor_min), 1),
            "pogresaka_veliko_u_minuti": round(pogr_v / max(1e-9, govor_min), 1)}


def razlike(recenice, t_a, t_b, najvise=8):
    """Rečenice u kojima se dva modela najviše razlikuju u točnosti → [{ref, a, b, wer_a, wer_b}]."""
    a, b = mt.po_recenicama(recenice, t_a), mt.po_recenicama(recenice, t_b)
    par = [{"i": x["i"], "ref": x["ref"], "a": x["hyp"], "b": y["hyp"], "wer_a": x["wer"], "wer_b": y["wer"]}
           for x, y in zip(a, b) if x["hyp"] != y["hyp"]]
    par.sort(key=lambda r: -abs(r["wer_a"] - r["wer_b"]))
    return par[:najvise]


def izmjeri(govor_dir, rad, modeli, nacini=NACINI, transkribiraj=mt.transkribiraj, ispis=print):
    """modeli: {oznaka: ime ili mapa modela}. → rezultat (dict); transkripti u rad/transcript_<oznaka>_<način>.json."""
    govor_dir, rad = Path(govor_dir), Path(rad)
    rad.mkdir(parents=True, exist_ok=True)
    ref = json.loads((govor_dir / "referenca.json").read_text(encoding="utf-8"))
    cpu = mt.procesor.podaci()
    rez = {"datum": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "sustav": f"{platform.system()} {platform.release()}", "procesor": cpu.get("naziv"),
           "jezgri": os.cpu_count(), "snimka_s": ref["trajanje"], "izvor": ref.get("izvor"),
           "rijeci_ref": sum(len(mt.normaliziraj(r["t"])) for r in ref["recenice"]),
           "modeli": dict(modeli), "rezultati": {}}
    for ozn, mp in modeli.items():
        info = Path(mp) / "pretvorba.json"
        if info.exists():
            rez.setdefault("pretvorba", {})[ozn] = json.loads(info.read_text(encoding="utf-8"))
    transkripti = {}
    for nacin in nacini:
        for ozn, model in modeli.items():
            kljuc = f"{ozn}/{nacin}"
            ispis(f"\n== {kljuc} ({model}) ==", flush=True)
            proj = mt.napravi_projekt(govor_dir, rad / f"projekt-{ozn}-{nacin}")
            mp = Path(model)
            t, ukupno, ram = transkribiraj(proj, str(mp.resolve()) if mp.exists() else str(model), nacin)
            ob = t.get("obrada", {})
            o = mt.ocijeni(ref["recenice"], t["words"])
            o.pop("recenice", None)
            o.update(pisanje(ref["recenice"], t["words"]))
            o.update({"brzina": ob.get("brzina"), "ukupno_s": round(ukupno, 1), "ram_gb": ram,
                      "nacin_stvarno": ob.get("nacin")})
            rez["rezultati"][kljuc] = o
            transkripti[kljuc] = t["words"]
            (rad / f"transcript_{ozn}_{nacin}.json").write_text(json.dumps(t, ensure_ascii=False), encoding="utf-8")
    oz = list(modeli)
    if len(oz) >= 2:
        n0 = nacini[0]
        if f"{oz[0]}/{n0}" in transkripti and f"{oz[1]}/{n0}" in transkripti:
            rez["primjeri"] = {"nacin": n0, "a": oz[0], "b": oz[1],
                               "redci": razlike(ref["recenice"], transkripti[f"{oz[0]}/{n0}"],
                                                transkripti[f"{oz[1]}/{n0}"])}
        rez["pravilo"] = pravilo(rez["rezultati"], oz[0], oz[1], nacini)
    return rez


def pravilo(rezultati, osnova, novi, nacini=NACINI):
    """Smije li `novi` postati zadani model reela umjesto `osnova`? → {ok, razlozi[], po_nacinu{}}."""
    razlozi, po = [], {}
    for n in nacini:
        a, b = rezultati.get(f"{osnova}/{n}"), rezultati.get(f"{novi}/{n}")
        if not a or not b:
            continue
        d = {"wer": round(b["wer"] - a["wer"], 4), "wer_veliko": round(b["wer_veliko"] - a["wer_veliko"], 4),
             "sporije": round(a["brzina"] / b["brzina"], 2) if a.get("brzina") and b.get("brzina") else None}
        po[n] = d
        if d["wer"] > -BOLJE_BAREM:
            razlozi.append(f"{n}: WER {mt._br(d['wer'] * 100)} boda (treba ≤ −{mt._br(BOLJE_BAREM * 100, 0)})")
        if d["wer_veliko"] > d["wer"] + 0.005:
            razlozi.append(f"{n}: velika slova lošija (WER s velikim slovima {mt._br(d['wer_veliko'] * 100)} boda)")
        if b["kraj_recenice"] < INTERPUNKCIJA_BAREM * a["kraj_recenice"]:
            razlozi.append(f"{n}: manje krajeva rečenica ({b['kraj_recenice']} naspram {a['kraj_recenice']})")
        if b["vremena"] < VREMENA_BAREM:
            razlozi.append(f"{n}: vremena riječi {mt._pc(b['vremena'])} < {mt._pc(VREMENA_BAREM)}")
        if b["ispustene"] > a["ispustene"] + ISPUSTENE_VISE_NAJVISE:
            razlozi.append(f"{n}: ispuštene {mt._pc(b['ispustene'])} naspram {mt._pc(a['ispustene'])}")
        if d["sporije"] and d["sporije"] > SPORIJE_NAJVISE:
            razlozi.append(f"{n}: {mt._br(d['sporije'], 2)}× sporiji (najviše {mt._br(SPORIJE_NAJVISE, 2)}×)")
    if not po:
        razlozi.append("nema oba modela")
    return {"osnova": osnova, "novi": novi, "ok": not razlozi, "razlozi": razlozi, "po_nacinu": po}


def tablica(rez):
    p = rez.get("pretvorba") or {}
    red = [f"### Whisper modeli na hrvatskom ({rez.get('izvor') or 'govor'}, {mt._br(rez['snimka_s'] / 60)} min, "
           f"{rez['rijeci_ref']} riječi) — {rez['sustav']}, {rez.get('procesor') or '?'}, {rez['jezgri']} jezgri", ""]
    for ozn, z in p.items():
        red.append(f"- **{ozn}** = `{z.get('repo')}` @ {str(z.get('revizija'))[:10]} ({z.get('licenca') or 'licenca ?'}), "
                   f"{z.get('kvantizacija')}, koder {z.get('koder')}, dekoder {z.get('dekoder')}, {z.get('mel')} mel, "
                   f"glave poravnanja: {z.get('glave_izvor')}, {z.get('velicina_mb')} MB")
    if p:
        red.append("")
    red += ["| model / način | WER | WER bez kvačica | WER s velikim slovima | pogrešaka u minuti | krajevi rečenica | "
            "zarezi | veliko na početku | ispuštene | vremena riječi | brzina | RAM |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, o in rez["rezultati"].items():
        red.append(f"| {k} | {mt._pc(o['wer'])} | {mt._pc(o['wer_bez_kvacica'])} | {mt._pc(o['wer_veliko'])} | "
                   f"{mt._br(o['pogresaka_u_minuti'])} | {o['kraj_recenice']} / {o['kraj_recenice_ref']} | "
                   f"{o['zareza']} / {o['zareza_ref']} | {mt._pc(o['veliko_na_pocetku'])} | {mt._pc(o['ispustene'])} | "
                   f"{mt._pc(o['vremena'])} | {mt._br(o.get('brzina'))}× | {mt._br(o.get('ram_gb'))} GB |")
    pr = rez.get("pravilo")
    if pr:
        red += ["", f"**Pravilo za zadani model reela ({pr['novi']} umjesto {pr['osnova']}): "
                + ("✅ prolazi.**" if pr["ok"] else "❌ ne prolazi** — " + "; ".join(pr["razlozi"]) + ".")]
        for n, d in pr["po_nacinu"].items():
            red.append(f"- {n}: WER {mt._br(d['wer'] * 100)} boda, s velikim slovima {mt._br(d['wer_veliko'] * 100)} "
                       f"boda, {mt._br(d['sporije'], 2)}× vrijeme")
    pm = rez.get("primjeri")
    if pm and pm["redci"]:
        red += ["", f"Rečenice s najvećom razlikom ({pm['nacin']}):", ""]
        for r in pm["redci"]:
            red.append(f"- {r['ref']}<br>{pm['a']} ({mt._pc(r['wer_a'])}): _{r['a'] or '(ništa)'}_<br>"
                       f"{pm['b']} ({mt._pc(r['wer_b'])}): _{r['b'] or '(ništa)'}_")
    return "\n".join(red)


def _modeli(tekst):
    out = {}
    for dio in tekst.split(","):
        if dio.strip():
            ozn, _, model = dio.partition("=")
            out[ozn.strip()] = (model or ozn).strip()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("rad")
    ap.add_argument("--govor", required=True, help="mapa s govor.wav + referenca.json (make_fleurs_govor.py)")
    ap.add_argument("--modeli", default="turbo=large-v3-turbo,hr=hr-model", help="oznaka=ime ili mapa, …")
    ap.add_argument("--nacini", default=",".join(NACINI))
    a = ap.parse_args(argv)
    rad = Path(a.rad)
    rad.mkdir(parents=True, exist_ok=True)
    rez = izmjeri(a.govor, rad, _modeli(a.modeli), [n for n in a.nacini.split(",") if n])
    (rad / "modeli.json").write_text(json.dumps(rez, ensure_ascii=False, indent=1), encoding="utf-8")
    tab = tablica(rez)
    print("\n" + tab)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(tab + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
