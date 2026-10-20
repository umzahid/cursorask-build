"""Generate CursorAsk's icon (dev tool; requires Pillow).

    python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def star(draw: ImageDraw.ImageDraw, cx: float, cy: float, outer: float,
         inner: float, fill) -> None:
    points = []
    for index in range(8):
        angle = index * 45
        radius = outer if index % 2 == 0 else inner
        from math import cos, radians, sin
        points.append((cx + radius * cos(radians(angle - 90)),
                       cy + radius * sin(radians(angle - 90))))
    draw.polygon(points, fill=fill)


def build() -> Image.Image:
    from math import cos, radians, sin

    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (40, 40, SIZE - 40, SIZE - 40), radius=220, fill=255)

    base = Image.new("RGBA", (SIZE, SIZE), (14, 17, 25, 255))
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse((-180, -260, 760, 620), fill=(124, 108, 246, 170))
    glow_draw.ellipse((500, 460, 1180, 1180), fill=(56, 200, 166, 100))
    glow = glow.filter(ImageFilter.GaussianBlur(170))
    base = Image.alpha_composite(base, glow)

    draw = ImageDraw.Draw(base)
    # Subtle inner rim.
    draw.rounded_rectangle((40, 40, SIZE - 40, SIZE - 40), radius=220,
                           outline=(48, 57, 74, 255), width=10)
    # Magnifier ring.
    center = (455, 445)
    radius = 225
    draw.ellipse((center[0] - radius, center[1] - radius,
                  center[0] + radius, center[1] + radius),
                 outline=(238, 241, 249, 255), width=78)
    # Handle with rounded caps.
    start = (620, 610)
    end = (782, 772)
    draw.line([start, end], fill=(238, 241, 249, 255), width=96)
    for point in (start, end):
        draw.ellipse((point[0] - 48, point[1] - 48,
                      point[0] + 48, point[1] + 48), fill=(238, 241, 249, 255))
    # Violet sparkle inside the lens.
    star(draw, center[0], center[1] + 4, 142, 30, (166, 149, 255, 255))
    star(draw, center[0], center[1] + 4, 52, 14, (245, 243, 255, 255))

    canvas.paste(base, (0, 0), mask)
    return canvas


def main() -> int:
    icon = build()
    large = icon.resize((256, 256), Image.LANCZOS)
    large.save(ASSETS / "cursorask.png")
    large.save(ASSETS / "cursorask.ico",
               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                      (128, 128), (256, 256)])
    print(f"wrote {ASSETS / 'cursorask.ico'} and cursorask.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
