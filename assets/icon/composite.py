#!/usr/bin/env python3
"""Compose the plugin icon: pixel-art anchor on the left, HD repaint on the right, a light seam between.

  python3 draw.py                                   # writes crystal32.png, anchor_nearest_1024.png, qwen_input_1024.png
  python3 composite.py hd_s104.png ../../plugins/classic-remake/.claude-plugin/icon.png

The HD half keeps the anchor's silhouette (Qwen paints inside the pixel art's dark outline), so the two halves
meet at the seam without rescaling. Needs Pillow.
"""

import sys

from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
SEAM_X = SIZE // 2


def compose(anchor_path: str, hd_path: str, out_path: str) -> Image.Image:
    pixel = Image.open(anchor_path).convert("RGB").resize((SIZE, SIZE), Image.NEAREST)
    hd = Image.open(hd_path).convert("RGB").resize((SIZE, SIZE), Image.LANCZOS)
    icon = hd.copy()
    icon.paste(pixel.crop((0, 0, SEAM_X, SIZE)), (0, 0))
    # A soft glow plus a crisp core, like the handle line of a before/after slider.
    glow = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(glow).rectangle((SEAM_X - 10, 0, SEAM_X + 10, SIZE), fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(9))
    icon = Image.composite(Image.new("RGB", (SIZE, SIZE), (190, 245, 255)), icon, glow)
    ImageDraw.Draw(icon).rectangle((SEAM_X - 3, 0, SEAM_X + 2, SIZE), fill=(236, 252, 255))
    icon.save(out_path, optimize=True)
    return icon


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python3 composite.py <hd repaint.png> <out icon.png>")
    compose("anchor_nearest_1024.png", sys.argv[1], sys.argv[2])
