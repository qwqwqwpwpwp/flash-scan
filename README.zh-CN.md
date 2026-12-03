<p align="right"><a href="README.md">English</a> | <b>简体中文</b></p>

# flash-scan

光敏扫描：粗查成片里「闪」得太密的地方（参考 WCAG 2.3.1：任意 1 秒内不超过 3 次闪烁）。

逐帧缩到 160x90，算平均线性亮度和饱和红面积占比。相邻帧跳变超过阈值记一次变化；
同方向的连续几帧合并为一次，方向相反就算新的一次（明→暗→明是两次）。
最后数任意 1 秒窗口里最多有几次。
帧率用 ffprobe 读，按块流式处理，长片也不会占用大量内存。
这只是自检用的粗筛：只看全画面均值，局部反向闪烁可能互相抵消。正式的光敏测试请用 Harding 测试等工具。
需要 ffmpeg / ffprobe 和 numpy。

```powershell
python -I flash_scan.py video.mp4                 # 全片
python -I flash_scan.py video.mp4 60 90           # 只看 60–90 秒
```

依赖：Python 3.11+、numpy、ffmpeg（含 ffprobe）。许可：MIT。
