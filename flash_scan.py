"""光敏扫描：粗查成片里「闪」得太密的地方（参考 WCAG 2.3.1：任意 1 秒内不超过 3 次闪烁）。

逐帧缩到 160x90，算平均线性亮度和饱和红面积占比。相邻帧跳变超过阈值记一次变化；
同方向的连续几帧合并为一次，方向相反就算新的一次（明→暗→明是两次）。
最后数任意 1 秒窗口里最多有几次。

    python -I flash_scan.py video.mp4                 # 全片
    python -I flash_scan.py video.mp4 60 90           # 只看 60–90 秒

帧率用 ffprobe 读，按块流式处理，长片也不会占用大量内存。
这只是自检用的粗筛：只看全画面均值，局部反向闪烁可能互相抵消。正式的光敏测试请用 Harding 测试等工具。
需要 ffmpeg / ffprobe 和 numpy。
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
    sys.exit("读不到帧率，用 --fps 指定")


def features(fr):
    fr = fr.astype(np.float32) / 255
    lin = np.where(fr <= .04045, fr / 12.92, ((fr + .055) / 1.055) ** 2.4)
    lum = (lin @ np.array([.2126, .7152, .0722], np.float32)).mean(axis=(1, 2))
    r, g, b = fr[..., 0], fr[..., 1], fr[..., 2]
    red = ((r - np.maximum(g, b)) > .5).mean(axis=(1, 2))   # 饱和红面积占比
    return lum, red


def positive(x):
    v = float(x)
    if not math.isfinite(v) or v <= 0:
        raise argparse.ArgumentTypeError("要求正数")
    return v


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="光敏粗筛")
    ap.add_argument("video")
    ap.add_argument("start", nargs="?", type=float, default=0.0)
    ap.add_argument("end", nargs="?", type=float)
    ap.add_argument("--fps", type=positive, help="视频帧率（默认用 ffprobe 读取）")
    ap.add_argument("--dl", type=positive, default=.10, help="平均线性亮度跳变阈值（0–1）")
    ap.add_argument("--dred", type=positive, default=.25, help="饱和红面积跳变阈值（0–1）")
    a = ap.parse_args()
    if not math.isfinite(a.start) or a.start < 0:
        ap.error("start 要求非负")
    if a.end is not None and (not math.isfinite(a.end) or a.end <= a.start):
        ap.error("end 要大于 start")
    if a.dl > 1 or a.dred > 1:
        ap.error("阈值要在 0–1 之间")
    fps = a.fps or probe_fps(a.video)

    cmd = ["ffmpeg", "-v", "error", "-ss", str(a.start), "-i", a.video]
    if a.end is not None:
        cmd += ["-t", str(a.end - a.start)]
    cmd += ["-vf", f"scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    events = []            # (帧号, dL, dRed)
    prev = None            # 上一帧 (lum, red)
    last_dir = None        # 上一次超阈值变化的方向 (亮度符号, 红色符号)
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
                    # 同方向、紧挨着的几帧是同一次变化；方向反了就是新的一次
                    if not (n - last_idx <= 3 and d == last_dir):
                        events.append((n, abs(dl), abs(dr)))
                    last_dir, last_idx = d, n
            prev = cur
            n += 1
    if proc.wait() != 0:
        sys.exit("ffmpeg 解码失败")
    if n < 2:
        sys.exit("帧数不足")

    # 双指针滑动窗口：任意 1 秒内的事件数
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
        print("⚠ 有 1 秒内超过 3 次的密集闪烁，建议降低亮度/红色变化或拉开间隔")


if __name__ == "__main__":
    main()
