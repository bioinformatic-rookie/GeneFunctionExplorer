# -*- coding: utf-8 -*-
"""生成 GeneFunctionExplorer 应用图标（static/icon.png 与 static/icon.ico）。"""

import math
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(HERE, "static")
S = 256
NAVY = (11, 61, 99, 255)
TEAL = (86, 190, 235, 255)
WHITE = (255, 255, 255, 240)


def build():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([6, 6, S - 6, S - 6], radius=52, fill=NAVY)

    # DNA double helix
    for sign in (1, -1):
        pts = []
        for y in range(56, 200, 2):
            phase = (y - 56) / 144.0 * math.pi * 2
            x = 120 + sign * 34 * math.sin(phase)
            pts.append((x, y))
        d.line(pts, fill=TEAL, width=10, joint="curve")

    # base-pair rungs
    for k in range(9):
        y = 66 + k * 15
        phase = (y - 56) / 144.0 * math.pi * 2
        half = abs(34 * math.sin(phase))
        d.line([(120 - half + 4, y), (120 + half - 4, y)], fill=WHITE, width=5)

    # magnifier (search / knowledge)
    d.ellipse([158, 158, 222, 222], outline=WHITE, width=11)
    d.line([(212, 212), (240, 240)], fill=WHITE, width=13)

    png = os.path.join(STATIC, "icon.png")
    ico = os.path.join(STATIC, "icon.ico")
    img.save(png)
    img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("saved:", png, ico)


if __name__ == "__main__":
    build()
