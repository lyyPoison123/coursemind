#!/usr/bin/env python3
"""Generate AppIcon.icns (green rounded-square with the serif 'cm' mark)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ICONSET = HERE / "AppIcon.iconset"
ICNS = HERE / "AppIcon.icns"

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
# soft vertical gradient
grad = Image.new("RGB", (S, S))
px = grad.load()
for y in range(S):
    t = y / (S - 1)
    # top #2c6a50 -> bottom #1c4b38
    r = int(0x2C + (0x1C - 0x2C) * t)
    g = int(0x6A + (0x4B - 0x6A) * t)
    b = int(0x50 + (0x38 - 0x50) * t)
    for x in range(S):
        # gentle diagonal sheen
        k = max(0.0, 1.0 - (x / S * 0.55 + y / S * 0.55))
        px[x, y] = (min(255, r + int(14 * k)), min(255, g + int(16 * k)), min(255, b + int(12 * k)))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=232, fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
# inner hairline (subtle)
d.rounded_rectangle((22, 22, S - 23, S - 23), radius=214, outline=(244, 238, 218, 56), width=5)

font_path = "/System/Library/Fonts/Supplemental/Georgia.ttf"
try:
    font = ImageFont.truetype(font_path, 480)
except Exception:
    font = ImageFont.truetype("/System/Library/Fonts/STHeiti Medium.ttc", 430)
text = "cm"
bbox = d.textbbox((0, 0), text, font=font)
tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
d.text(((S - tw) / 2 - bbox[0], (S - th) / 2 - bbox[1] - 18), text, font=font, fill=(255, 250, 236, 245))
# little cream dot like a period
d.ellipse((S * 0.69, S * 0.68, S * 0.755, S * 0.745), fill=(240, 210, 152, 235))

if ICONSET.exists():
    import shutil
    shutil.rmtree(ICONSET)
ICONSET.mkdir()
for logical in [16, 32, 128, 256, 512]:
    for scale in (1, 2):
        size = logical * scale
        out = ICONSET / (f"icon_{logical}x{logical}" + ("@2x" if scale == 2 else "") + ".png")
        img.resize((size, size), Image.LANCZOS).save(out)
subprocess.run(["iconutil", "-c", "icns", str(ICONSET), "-o", str(ICNS)], check=True)
print("wrote", ICNS)
