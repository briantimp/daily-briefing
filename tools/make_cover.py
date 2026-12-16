"""Draw the podcast cover (3000x3000 JPEG, what Apple Podcasts asks for).

    pip install pillow && python tools/make_cover.py
Writes briefing/static/cover-<edition>.jpg for every edition; the site and feeds point to them.
"""
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from briefing.common import load_config  # noqa: E402

S = 3000
BG, TEXT, MUTED = (14, 16, 19), (231, 229, 223), (139, 144, 153)
# (dot/highlight colour, bar colour) per edition, in config order
PALETTES = [((227, 179, 65), (108, 196, 161)), ((122, 178, 255), (227, 179, 65)), ((240, 128, 110), (122, 178, 255))]


def font(names, size):
    for n in names:
        for d in ("/System/Library/Fonts", "/Library/Fonts", "/usr/share/fonts/truetype/dejavu"):
            p = Path(d) / n
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def wrap(d, text, fnt, width):
    lines, line = [], ""
    for w in text.split():
        trial = f"{line} {w}".strip()
        if d.textlength(trial, font=fnt) > width and line:
            lines.append(line)
            line = w
        else:
            line = trial
    return lines + [line]


def draw(ed, palette, out):
    dot, bars = palette
    img = Image.new("RGB", (S, S), BG)
    glow = Image.new("RGB", (S, S), BG)
    ImageDraw.Draw(glow).ellipse((180, 180, 620, 620), tuple(c * 2 // 5 for c in dot))
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(160)), 1.0)
    d = ImageDraw.Draw(img)
    d.ellipse((330, 330, 470, 470), fill=dot)

    mono = font(["SFNSMono.ttf", "Menlo.ttc", "DejaVuSansMono.ttf"], 120)
    d.text((560, 335), f"{ed['short']} · DAILY · BRIEFING".upper(), font=mono, fill=bars)

    # Title: largest size whose wrapped lines fit between the eyebrow and the waveform.
    top, bottom = 760, 1880
    for size in range(400, 150, -20):
        big = font(["SFNS.ttf", "HelveticaNeue.ttc", "DejaVuSans-Bold.ttf"], size)
        lines = wrap(d, ed["podcast"]["title"], big, S - 640)
        if len(lines) * size * 1.15 <= bottom - top:
            break
    y = top + (bottom - top - len(lines) * size * 1.15) / 2
    for ln in lines:
        d.text((320, y), ln, font=big, fill=TEXT)
        y += size * 1.15

    random.seed(7)
    n, left, right, base = 64, 320, S - 320, 2440
    step = (right - left) / n
    for i in range(n):
        h = 60 + 440 * abs(math.sin(i * 0.35)) * (0.45 + 0.55 * random.random())
        x = left + i * step
        d.rounded_rectangle((x, base - h, x + step * 0.55, base), radius=14, fill=dot if 26 <= i <= 30 else bars)

    small = font(["SFNSMono.ttf", "Menlo.ttc", "DejaVuSansMono.ttf"], 84)
    y = 2560
    for ln in wrap(d, ed["tagline"], small, S - 640)[:3]:
        d.text((320, y), ln, font=small, fill=MUTED)
        y += 110
    img.save(out, "JPEG", quality=90)


def main():
    cfg = load_config()
    for i, (eid, ed) in enumerate(cfg["editions"].items()):
        out = ROOT / "briefing" / "static" / f"cover-{eid}.jpg"
        draw(ed, PALETTES[i % len(PALETTES)], out)
        print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
