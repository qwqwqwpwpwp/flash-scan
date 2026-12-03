"""Rough photosensitivity check: find places in a video that flash too often (cf. WCAG 2.3.1: no more than 3 flashes in any 1 second).

Each frame is scaled to 160x90; we measure mean linear luminance and the fraction of the frame covered by saturated red. A jump between
neighboring frames above the threshold counts as a change; same-direction changes no more than 3 frames apart are grouped into one,
while a reversal counts again (bright -> dark -> bright is two). Finally we report the most changes in any 1-second window.

    python -I flash_scan.py video.mp4                 # whole video
    python -I flash_scan.py video.mp4 60 90           # only 60-90 s

The frame rate is read with ffprobe and frames are streamed in chunks, so long videos need little memory.
This is only a self-check on whole-frame averages: changes in opposite directions in different parts of the frame can cancel out. For formal photosensitivity testing, use a tool such as the Harding test.
Requires ffmpeg / ffprobe and numpy.
"""
import argparse
import math
import subprocess
import sys
from collections import deque
from fractions import Fraction

import numpy as np

W, H = 160, 90
FRAME = W * H * 3
CHUNK = 240


def probe_fps(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=avg_frame_rate,r_frame_rate", "-of", "default=nw=1:nk=1", path],
                         capture_output=True, text=True, check=True).stdout.split()
    for v in out:
        try:
            f = float(Fraction(v))
        except (ValueError, ZeroDivisionError):
            continue
        if f > 0:
            return f
    sys.exit("could not read the frame rate; pass --fps")


def features(fr):
    fr = fr.astype(np.float32) / 255
    lin = np.where(fr <= .04045, fr / 12.92, ((fr + .055) / 1.055) ** 2.4)
    lum = (lin @ np.array([.2126, .7152, .0722], np.float32)).mean(axis=(1, 2))
    r, g, b = fr[..., 0], fr[..., 1], fr[..., 2]
    red = ((r - np.maximum(g, b)) > .5).mean(axis=(1, 2))   # fraction of the frame covered by saturated red
    return lum, red


def positive(x):
    v = float(x)
    if not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return v


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Rough photosensitivity (flash) check")
    ap.add_argument("video")
    ap.add_argument("start", nargs="?", type=float, default=0.0)
    ap.add_argument("end", nargs="?", type=float)
    ap.add_argument("--fps", type=positive, help="video frame rate (default: read with ffprobe)")
    ap.add_argument("--dl", type=positive, default=.10, help="threshold for mean linear luminance jumps (0-1)")
    ap.add_argument("--dred", type=positive, default=.25, help="threshold for changes in the fraction of the frame covered by saturated red (0-1)")
    a = ap.parse_args()
    if not math.isfinite(a.start) or a.start < 0:
        ap.error("start must be non-negative")
    if a.end is not None and (not math.isfinite(a.end) or a.end <= a.start):
        ap.error("end must be greater than start")
    if a.dl > 1 or a.dred > 1:
        ap.error("thresholds must be between 0 and 1")
    fps = a.fps or probe_fps(a.video)

    cmd = ["ffmpeg", "-v", "error", "-ss", str(a.start), "-i", a.video]
    if a.end is not None:
        cmd += ["-t", str(a.end - a.start)]
    cmd += ["-vf", f"scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    events = []            # (frame index, dL, dRed)
    prev = None            # previous frame (lum, red)
    last_dir = None        # direction of the last above-threshold change (luminance sign, red sign)
    last_idx = -10
    n = 0
    max_dl = (0.0, 0)
    max_dr = (0.0, 0)
    while True:
        buf = proc.stdout.read(FRAME * CHUNK)
        if not buf:
            break
        k = len(buf) // FRAME
        lum, red = features(np.frombuffer(buf[:k * FRAME], np.uint8).reshape(k, H, W, 3))
        for i in range(k):
            cur = (float(lum[i]), float(red[i]))
            if prev is not None:
                dl, dr = cur[0] - prev[0], cur[1] - prev[1]
                if abs(dl) > max_dl[0]:
                    max_dl = (abs(dl), n)
                if abs(dr) > max_dr[0]:
                    max_dr = (abs(dr), n)
                if abs(dl) >= a.dl or abs(dr) >= a.dred:
                    d = (np.sign(dl) if abs(dl) >= a.dl else 0, np.sign(dr) if abs(dr) >= a.dred else 0)
                    # same-direction changes no more than 3 frames apart are one change; a reversal is a new one
                    if not (n - last_idx <= 3 and d == last_dir):
                        events.append((n, abs(dl), abs(dr)))
                    last_dir, last_idx = d, n
            prev = cur
            n += 1
    if proc.wait() != 0:
        sys.exit("ffmpeg failed to decode the video")
    if n < 2:
        sys.exit("not enough frames")

    # two-pointer sliding window: number of events within any 1 second
    worst, at, win = 0, None, deque()
    for e in events:
        win.append(e[0])
        while win[-1] - win[0] >= fps:
            win.popleft()
        if len(win) > worst:
            worst, at = len(win), win[0]
    t = lambda i: a.start + i / fps  # noqa: E731
    print(f"frames={n} fps={fps:.3f} events={len(events)} max_per_1s={worst}"
          + (f" at={t(at):.2f}s" if at is not None else ""))
    for i, dl, dr in events:
        print(f"  {t(i):8.3f}s  dL={dl:.3f} dRed={dr:.3f}")
    print(f"max dL={max_dl[0]:.3f} at {t(max_dl[1]):.3f}s; max dRed={max_dr[0]:.3f} at {t(max_dr[1]):.3f}s")
    if worst > 3:
        print("WARNING: more than 3 flashes within one second. Reduce the luminance or saturated-red changes, or space the flashes farther apart.")


if __name__ == "__main__":
    main()
