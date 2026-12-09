"""Korak 1: pripremi klipove (okret, HDR, kadriranje, 30 fps) i spoji ih u source.mp4.

Primjer:
  python prepare.py klip1.mp4 klip2.mp4 --out shofe_projekt
  python prepare.py "C:/Videi/snimanje" --format 9:16
"""
import argparse
import sys
from pathlib import Path

from common import (FORMATS, HDR_CHAIN, die, ffmpeg, filter_script_args, natural_key, probe, run, save_json,
                    video_info)

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".mts", ".3gp"}


def collect(inputs):
    files = []
    for i in inputs:
        p = Path(i)
        if p.is_dir():
            files += sorted((f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT), key=natural_key)
        elif p.exists():
            files.append(p)
        else:
            die(f"ne postoji: {i}")
    if not files:
        die("nema video datoteka")
    return files


def norm_clip(f, info, dst, W, H, fps, cx, cy, cmd_file=None):
    """Jedan klip → norm_NN.mp4 (samo slika, u formatu projekta) + norm_NN.wav (zvuk, PCM 48 kHz, u vremenu
    slike: tišina ako zvuk počinje kasnije). Zvuk je zaseban da ga concat() izreže točno na trajanje slike.
    cmd_file: sendcmd datoteka (ime u istoj mapi kao dst) s pomacima kadra kroz vrijeme (kadar.py: kadar prati
    govornika); tada je cx samo početni položaj."""
    vf = [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos"]
    if cmd_file:
        # ffmpeg čita datoteku iz radne mape (cwd), tako put nema dvotočke ni razmake (Windows)
        vf += [f"sendcmd=f={Path(cmd_file).name}", f"crop@kadar={W}:{H}:(iw-{W})*{cx}:(ih-{H})*{cy}"]
    else:
        vf.append(f"crop={W}:{H}:(iw-{W})*{cx}:(ih-{H})*{cy}")
    if info["hdr"]:
        # iza izreza na veličinu projekta: ista slika, a 4K → 1080p 2× brže od pretvorbe u punoj veličini (M15.1b2)
        vf.append(HDR_CHAIN)
    vf += [f"fps={fps}", "setsar=1", "format=yuv420p"]
    dst = Path(dst)
    cmd = [ffmpeg(), "-y", "-v", "error", "-i", Path(f).resolve()]
    if not info["has_audio"]:
        cmd += ["-f", "lavfi", "-t", f"{max(info['dur'], 0.1):.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += [
        "-map", "0:v:0", "-vf", ",".join(vf),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "15",
        "-video_track_timescale", "15360", "-an",
        dst.resolve(),
        "-map", "0:a:0" if info["has_audio"] else "1:a:0", "-vn",
        "-af", "aresample=async=1:first_pts=0", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        dst.with_suffix(".wav").resolve(),
    ]
    run(cmd, cwd=dst.parent)
    return trajanje_slike(dst)


def trajanje_slike(path):
    """Trajanje video zapisa (s). Zvuk (AAC) je uvijek malo dulji — zadnji AAC okvir od 1024 uzorka."""
    d = probe(path)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    try:
        return float(v["duration"])
    except (TypeError, KeyError, ValueError):
        return float(d["format"].get("duration") or 0.0)


def concat(parts, tmp, src):
    """Spoji dijelove (norm_NN.mp4 slika + norm_NN.wav zvuk) u source.mp4: slika se kopira (concat demuxer, uz
    trajanje svakog dijela), a zvuk svakog dijela se izreže / dopuni tišinom TOČNO na trajanje njegove slike i
    kodira jednom. (Prije: jedan AAC+slika dio i `-c copy` — AAC je dulji od slike do 21 ms, pa je na svakom spoju
    slika ili zvuk zaostajao sve više: 10 klipova → ~100 ms, M15.1a.)"""
    tmp = Path(tmp).resolve()
    parts = [Path(p).resolve() for p in parts]
    durs = [trajanje_slike(p) for p in parts]
    lst = tmp / "concat.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\nduration {d:.6f}\n" for p, d in zip(parts, durs)),
                   encoding="utf-8")
    cmd = [ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst.name]
    fc = []
    for i, (p, d) in enumerate(zip(parts, durs)):
        z = p.with_suffix(".wav")
        z = z if z.exists() else p          # stariji dio (zvuk u istoj datoteci)
        cmd += ["-i", z.name if z.parent == tmp else str(z)]   # kratko: Windows naredba ≤ 32 000 znakova
        fc.append(f"[{i + 1}:a:0]aresample=async=1:first_pts=0,apad=whole_dur={d:.6f},atrim=end={d:.6f},"
                  f"asetpts=N/SR/TB[a{i}]")
    fc.append("".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[a]")
    skripta = tmp / "concat_zvuk.txt"
    skripta.write_text(";\n".join(fc), encoding="utf-8")
    cmd += filter_script_args(skripta.name) + [
        "-map", "0:v:0", "-map", "[a]", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", Path(src).resolve()]
    run(cmd, cwd=tmp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("klipovi", nargs="+", help="video datoteke ili mapa (redoslijed = redoslijed u reelu)")
    ap.add_argument("--out", default="shofe_projekt")
    ap.add_argument("--format", default="9:16", choices=list(FORMATS))
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--crop-x", type=float, default=0.5, help="0=lijevo, 0.5=sredina, 1=desno (kad se reže širi kadar)")
    ap.add_argument("--crop-y", type=float, default=0.4, help="0=gore, 1=dolje (kad se reže viši kadar)")
    ap.add_argument("--crop", action="append", default=[], help="po klipu: ime_klipa=0.3 (crop-x samo za taj klip)")
    a = ap.parse_args()

    W, H = FORMATS[a.format]
    out = Path(a.out)
    (out / "_tmp").mkdir(parents=True, exist_ok=True)
    per_clip = {}
    for c in a.crop:
        k, _, v = c.partition("=")
        per_clip[k.strip().lower()] = float(v)

    files = collect(a.klipovi)
    parts, clips, offset = [], [], 0.0
    for i, f in enumerate(files, 1):
        info = video_info(f)
        cx = per_clip.get(f.name.lower(), per_clip.get(f.stem.lower(), a.crop_x))
        dst = out / "_tmp" / f"norm_{i:02d}.mp4"
        print(f"[{i}/{len(files)}] {f.name}  {info['w']}x{info['h']}  {info['dur']:.1f}s" + ("  HDR→SDR" if info["hdr"] else ""))
        d = norm_clip(f, info, dst, W, H, a.fps, cx, a.crop_y)
        # kadriranje se pamti za izvoz u DaVinci (davinci.py: isti kadar iz originalne snimke)
        clips.append({"file": str(f.resolve()), "start": round(offset, 3), "dur": round(d, 3),
                      "w": info["w"], "h": info["h"], "crop_x": cx, "crop_y": a.crop_y})
        offset += d
        parts.append(dst)

    src = out / "source.mp4"
    concat(parts, out / "_tmp", src)

    save_json(out / "project.json", {
        "format": a.format, "width": W, "height": H, "fps": a.fps,
        "duration": round(video_info(src)["dur"], 3), "clips": clips,
    })
    import stranica
    stranica.zapamti_projekt(out)   # projekt se sam pojavi na lokalnoj stranici
    print(f"\nGotovo: {src}  ({offset:.1f}s, {W}x{H})")
    print(f"Sljedeće: python transcribe.py {out}")


if __name__ == "__main__":
    main()
