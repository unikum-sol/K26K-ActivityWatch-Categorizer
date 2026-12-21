"""Draws assets/icon.ico (and icon.png) for K26K ActivityWatch Categorizer.

    .build-venv\\Scripts\\python assets\\make_icon.py      (needs Pillow, see requirements-build.txt)

Motif: a clock whose ring is split into colored category segments, with a check mark badge
("time gets sorted into categories"). Drawn at high resolution and scaled down for every icon size.
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
S = 1024  # master size

BG_TOP = (32, 46, 78)
BG_BOTTOM = (20, 28, 50)
SEGMENTS = [(76, 175, 80), (33, 150, 243), (255, 152, 0), (233, 30, 99)]  # green, blue, orange, pink
WHITE = (255, 255, 255)
BADGE = (76, 175, 80)


def rounded_background(img):
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        c = tuple(int(BG_TOP[i] * (1 - t) + BG_BOTTOM[i] * t) for i in range(3)) + (255,)
        gd.line([(0, y), (S, y)], fill=c)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=210, fill=255)
    img.paste(grad, (0, 0), mask)


def draw_master() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rounded_background(img)
    d = ImageDraw.Draw(img)

    cx, cy, r_out, ring = S / 2, S / 2 + 10, 360, 120
    box = [cx - r_out, cy - r_out, cx + r_out, cy + r_out]
    gap = 6  # degrees between segments
    spans = [100, 80, 70, 55]  # uneven, like real category shares; the rest (55°) stays "uncategorized"
    start = -90
    for color, span in zip(SEGMENTS, spans):
        d.pieslice(box, start + gap / 2, start + span - gap / 2, fill=color)
        start += span
    # remaining part of the ring = still uncategorized (dim)
    d.pieslice(box, start + gap / 2, 270 - gap / 2, fill=(70, 84, 112))
    # cut out the inside to make a ring
    r_in = r_out - ring
    d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=BG_TOP)

    # clock hands
    def hand(angle_deg, length, width):
        a = math.radians(angle_deg - 90)
        x, y = cx + math.cos(a) * length, cy + math.sin(a) * length
        d.line([(cx, cy), (x, y)], fill=WHITE, width=width)
        d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=WHITE)

    hand(300, 165, 46)   # hour hand pointing to 10
    hand(60, 200, 34)    # minute hand pointing to 2
    d.ellipse([cx - 38, cy - 38, cx + 38, cy + 38], fill=WHITE)

    # check mark badge bottom right
    bx, by, br = S - 250, S - 250, 150
    d.ellipse([bx - br - 18, by - br - 18, bx + br + 18, by + br + 18], fill=BG_BOTTOM)
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=BADGE)
    d.line([(bx - 70, by + 5), (bx - 18, by + 60), (bx + 78, by - 55)], fill=WHITE, width=44, joint="curve")
    return img


def main():
    master = draw_master()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    master.resize((256, 256), Image.LANCZOS).save(HERE / "icon.png")
    master.save(HERE / "icon.ico", sizes=[(s, s) for s in sizes])
    preview = Image.new("RGBA", (16 + 24 + 32 + 48 + 64 + 128 + 256 + 8 * 8, 256 + 16), (255, 255, 255, 255))
    x = 8
    for s in sizes:
        preview.paste(master.resize((s, s), Image.LANCZOS), (x, 256 + 8 - s), master.resize((s, s), Image.LANCZOS))
        x += s + 8
    preview.save(HERE.parent / "build" / "icon-preview.png") if (HERE.parent / "build").exists() else None
    print("wrote", HERE / "icon.ico")


if __name__ == "__main__":
    main()
