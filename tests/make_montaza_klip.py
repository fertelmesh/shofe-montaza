"""Probni klip za stilove montaže (M5.8b2): nacrtana osoba ispred pločica (YuNet je nađe), lice blizu gornje
trećine i malo lijevo; pet rečenica s interpunkcijom i pauzama između (pa render ima prave rezove), dvije
naglašene riječi.
  python tests/make_montaza_klip.py out.mp4
make_projekt(base, scripts) → projekt (prepare.py + mock transkript + plan.py, stil Čisto, bez titlova).
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_efekti_klip import background  # noqa: E402
from make_naslovna_klip import draw_face  # noqa: E402

W, H, FPS = 540, 960, 30
LICE = (0.42, 0.34)
RECENICE = ["Bok, ja sam Marko iz Kutine.", "Danas čistimo klimu bez majstora.",
            "Prvo skinete poklopac i izvadite filter.", "Filter operete toplom vodom, to je najvažnije.",
            "I gotovo, klima radi kao nova!"]
NAGLASI = ["najvažnije", "gotovo"]
RIJEC, RAZMAK, PAUZA = 0.36, 0.06, 0.9


def rijeci():
    out, t = [], 0.3
    for r in RECENICE:
        for w in r.split():
            out.append({"w": w, "s": round(t, 3), "e": round(t + RIJEC, 3)})
            t += RIJEC + RAZMAK
        t += PAUZA
    return out, t + 0.2


def make(dst, dur):
    bg = background()
    n = int(round(dur * FPS))
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i", f"sine=f=220:sample_rate=48000:duration={dur}",
                          "-t", f"{dur:.2f}", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
                          "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", str(dst)],
                         stdin=subprocess.PIPE)
    for k in range(n):
        img = bg.copy()
        draw_face(img, int(W * LICE[0] + 6 * np.sin(k / FPS)), int(H * LICE[1]), 95)
        p.stdin.write(img.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg nije uspio")
    return Path(dst)


def make_projekt(base, scripts, stil="cisto"):
    base = Path(base)
    clips = base / "klipovi"
    clips.mkdir(parents=True, exist_ok=True)
    words, dur = rijeci()
    make(clips / "montaza.mp4", dur)
    proj = base / "projekt montaza"
    py = sys.executable
    subprocess.run([py, str(Path(scripts) / "prepare.py"), str(clips), "--out", str(proj)], check=True,
                   capture_output=True)
    (proj / "transcript.json").write_text(json.dumps({"language": "hr", "model": "mock", "words": words},
                                                     ensure_ascii=False), encoding="utf-8")
    subprocess.run([py, str(Path(scripts) / "plan.py"), str(proj), "--stil", stil], check=True, capture_output=True)
    edit = json.loads((proj / "edit.json").read_text(encoding="utf-8"))
    edit["titlovi"] = False
    edit["naglasi"] = list(NAGLASI)
    (proj / "edit.json").write_text(json.dumps(edit, ensure_ascii=False, indent=1), encoding="utf-8")
    return proj


if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "montaza_klip.mp4", rijeci()[1])
