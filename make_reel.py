#!/usr/bin/env python3
"""Turn a Kling clip into a 1080x1920 file that Instagram accepts as a Reel.

  py make_reel.py CLIP OUT [--hook "line one|line two"] [--center X] [--center T=X ...]

A vertical (9:16) clip is only resized. A landscape clip is cropped to 4:5
around Aanya and laid over a blurred copy of itself, so she fills the screen
instead of sitting in a thin strip. --hook adds one or two lines of text in the
band above her (use | for the line break). --center sets where the crop sits,
in source pixels: one number for the whole clip, or T=X to move it from second
T onwards when the clip cuts to a new shot. The default is the middle.

Kling often garbles speech. --voice T=FILE drops the clip's own sound and plays
FILE from second T instead (repeat it for more lines), and --say "START-END=words"
shows the words on screen while she says them.

Needs ffmpeg and ffprobe on PATH. Run it on your own computer, not on GitHub.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

W, H = 1080, 1920            # Reels frame
FG_W, FG_H = 1080, 1350      # 4:5 window that holds Aanya
TOP_SAFE = 230               # Instagram's own buttons cover the strip above this
SAY_Y = 1400                 # spoken words sit above Instagram's own caption area
RED = "0xD7261E"             # Aanya's accent colour
FONTS = ["C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    return video["width"], video["height"], float(info["format"]["duration"]), has_audio


def crop_x(centers, src_w, crop_w):
    """ffmpeg expression for the crop's left edge, changing at each cut."""
    def edge(x):
        return max(0, min(src_w - crop_w, round(x - crop_w / 2)))
    expr = str(edge(src_w / 2))
    for t, x in sorted(centers):
        expr = str(edge(x)) if t <= 0 else f"if(gte(t\\,{t})\\,{edge(x)}\\,{expr})"
    return expr


def parse_center(value):
    if "=" in value:
        t, x = value.split("=", 1)
        return float(t), float(x)
    return 0.0, float(value)


def parse_voice(value):
    t, path = value.split("=", 1)
    return float(t), os.path.abspath(path)


def parse_say(value):
    span, text = value.split("=", 1)
    start, end = span.split("-")
    return float(start), float(end), text


def build_filter(src_w, src_h, centers, hook, says=()):
    if abs(src_w / src_h - W / H) < 0.02:
        chain = [f"[0:v]scale={W}:{H}:flags=lanczos,setsar=1[v0]"]
        fg_top = None
    else:
        crop_w = int(round(src_h * FG_W / FG_H / 2)) * 2
        fg_top = 480 if hook else (H - FG_H) // 2
        chain = [
            "[0:v]split=2[a][b]",
            f"[a]scale=-2:{H}:flags=bicubic,crop={W}:{H},gblur=sigma=40,eq=brightness=-0.10:saturation=0.85[bg]",
            f"[b]crop={crop_w}:{src_h}:x='{crop_x(centers, src_w, crop_w)}':y=0,"
            f"scale={FG_W}:{FG_H}:flags=lanczos,unsharp=5:5:0.35[fg]",
            f"[bg][fg]overlay=0:{fg_top},setsar=1[v0]",
        ]
    if hook:
        frame_top = fg_top if fg_top is not None else 570
        band_bottom = frame_top - 56          # text is centred between TOP_SAFE and here
        chain.append(
            "[v0]drawtext=fontfile=font.ttf:textfile=hook.txt:expansion=none:"
            "fontsize=64:fontcolor=white:line_spacing=12:text_align=C:"
            "shadowcolor=black@0.45:shadowx=0:shadowy=3:"
            f"x=(w-text_w)/2:y={TOP_SAFE}+({band_bottom}-{TOP_SAFE}-text_h)/2,"
            f"drawbox=x={(W - 90) // 2}:y={frame_top - 28}:w=90:h=6:color={RED}:t=fill[v1]")
    last = "v1" if hook else "v0"
    for i, (start, end, _) in enumerate(says):
        chain.append(
            f"[{last}]drawtext=fontfile=font.ttf:textfile=say{i}.txt:expansion=none:"
            "fontsize=56:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=20:"
            f"x=(w-text_w)/2:y={SAY_Y}:enable='between(t,{start},{end})'[s{i}]")
        last = f"s{i}"
    chain.append(f"[{last}]format=yuv420p[v]")
    return ";".join(chain)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("clip")
    parser.add_argument("out")
    parser.add_argument("--hook", help='text above her, "line one|line two"')
    parser.add_argument("--center", action="append", default=[], metavar="[T=]X",
                        help="crop centre in source pixels, optionally from second T")
    parser.add_argument("--voice", action="append", default=[], metavar="T=FILE",
                        help="replace the clip's sound: play FILE from second T")
    parser.add_argument("--say", action="append", default=[], metavar="START-END=WORDS",
                        help="show these words between two times")
    args = parser.parse_args()

    src_w, src_h, duration, has_audio = probe(args.clip)
    if not 3 <= duration <= 900:
        sys.exit(f"Reels must be 3 seconds to 15 minutes long; this clip is {duration:.1f} s")
    centers = [parse_center(c) for c in args.center]
    voices = [parse_voice(v) for v in args.voice]
    says = [parse_say(s) for s in args.say]
    graph = build_filter(src_w, src_h, centers, args.hook, says)
    if voices:
        # Quiet room tone under the lines, so the gaps don't sound like a fault.
        parts = [f"anoisesrc=color=brown:amplitude=0.006:sample_rate=48000:duration={duration}:seed=7[room]"]
        for i, (t, _) in enumerate(voices, 1):
            parts.append(f"[{i}:a]aresample=48000,adelay={round(t * 1000)}:all=1[a{i}]")
        labels = "".join(f"[a{i}]" for i in range(1, len(voices) + 1))
        parts.append(f"[room]{labels}amix=inputs={len(voices) + 1}:normalize=0:duration=first,"
                     "loudnorm=I=-16:TP=-1.5:LRA=11[a]")
        graph += ";" + ";".join(parts)

    clip, out = os.path.abspath(args.clip), os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (_, _, text) in enumerate(says):
            with open(os.path.join(tmp, f"say{i}.txt"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        if args.hook or says:
            font = next((f for f in FONTS if os.path.exists(f)), None)
            if not font:
                sys.exit("No bold font found for the hook text; edit FONTS in make_reel.py")
            shutil.copy(font, os.path.join(tmp, "font.ttf"))
        if args.hook:
            # newline="\n": drawtext reads a Windows "\r\n" as two line breaks.
            with open(os.path.join(tmp, "hook.txt"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(args.hook.replace("|", "\n"))
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", clip]
        for _, path in voices:
            cmd += ["-i", path]
        cmd += ["-filter_complex", graph, "-map", "[v]"]
        if voices or has_audio:
            cmd += ["-map", "[a]" if voices else "0:a:0", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
        cmd += ["-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "19",
                "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p",
                "-g", "48", "-keyint_min", "48", "-sc_threshold", "0", "-flags", "+cgop",
                "-movflags", "+faststart", out]
        subprocess.run(cmd, cwd=tmp, check=True)

    w, h, d, _ = probe(out)
    size = os.path.getsize(out) / 1e6
    print(f"Wrote {args.out}: {w}x{h}, {d:.1f} s, {size:.1f} MB")
    if size > 20:
        print("Warning: over 20 MB. The CDN that hands Reels to Instagram refuses files that big.")


if __name__ == "__main__":
    main()
