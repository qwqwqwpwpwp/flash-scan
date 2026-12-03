<p align="right"><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

# flash-scan

A rough photosensitivity check: finds places in a video where flashes are too dense (based on WCAG 2.3.1: no more than 3 flashes in any 1-second period).

Each frame is scaled down to 160×90, and the script measures the mean linear luminance and the share of the frame covered by saturated red. A jump between neighboring frames above the threshold counts as a change. Consecutive frames changing in the same direction are merged into one; a change in the opposite direction counts as a new one (bright → dark → bright is two). It then reports the most changes found in any 1-second window.

The frame rate is read with ffprobe, and frames are streamed in chunks, so long videos don't need much memory.

This is only a self-check: it looks at whole-frame averages, so opposite flashes in different parts of the frame can cancel out. For a formal photosensitivity test use a tool such as the Harding test.

```powershell
python -I flash_scan.py video.mp4                 # whole video
python -I flash_scan.py video.mp4 60 90           # only 60–90 s
```

Requirements: Python 3.11+, numpy, ffmpeg (with ffprobe). License: MIT.
