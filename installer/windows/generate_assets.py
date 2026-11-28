"""
Generate Windows installer icon (app.ico) and Inno Setup wizard bitmaps
using the WordPress Agent Midnight (#0f172a) + Electric Indigo (#4f46e5) palette.
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent

MIDNIGHT = (15, 23, 42)
MIDNIGHT_LIGHT = (30, 41, 59)
INDIGO = (79, 70, 229)
INDIGO_BRIGHT = (129, 140, 248)
WHITE = (255, 255, 255)


def _draw_logo_mark(size: int) -> Image.Image:
    """Render a crisp anti-aliased RGBA app icon at `size x size` via 4x supersampling."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(s * 0.05)
    radius = int(s * 0.22)
    # Outer Midnight rounded square
    draw.rounded_rectangle([pad, pad, s - pad, s - pad], radius=radius, fill=MIDNIGHT)

    # Inner Electric Indigo rounded tile
    inset = int(s * 0.14)
    inner_r = int(s * 0.16)
    draw.rounded_rectangle([inset, inset, s - inset, s - inset], radius=inner_r, fill=INDIGO)

    # Subtle top sheen strip inside indigo tile
    sheen_h = int(s * 0.22)
    draw.rounded_rectangle(
        [inset + int(s * 0.02), inset + int(s * 0.02), s - inset - int(s * 0.02), inset + sheen_h],
        radius=max(2, int(inner_r * 0.7)),
        fill=(99, 102, 241, 120),
    )

    # Bold geometric 'W' strokes
    stroke = max(4, int(s * 0.088))
    x1 = int(s * 0.25)
    x2 = int(s * 0.375)
    x3 = int(s * 0.50)
    x4 = int(s * 0.625)
    x5 = int(s * 0.75)
    y_top = int(s * 0.33)
    y_mid = int(s * 0.48)
    y_bot = int(s * 0.69)

    pts = [(x1, y_top), (x2, y_bot), (x3, y_mid), (x4, y_bot), (x5, y_top)]
    draw.line(pts, fill=WHITE, width=stroke, joint="curve")
    # Rounded caps at endpoints and vertices
    r_cap = stroke // 2
    for px, py in pts:
        draw.ellipse([px - r_cap, py - r_cap, px + r_cap, py + r_cap], fill=WHITE)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_ico(out_path: Path) -> None:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    base = _draw_logo_mark(256)
    base.save(out_path, format="ICO", sizes=[(sz, sz) for sz in sizes])


def generate_wizard_sidebar(out_path: Path) -> None:
    """Inno Setup modern WizardImageFile: 164x314 24-bit BMP."""
    w, h = 164, 314
    img = Image.new("RGB", (w, h), MIDNIGHT)
    draw = ImageDraw.Draw(img)

    # Vertical gradient from Midnight to deep Indigo
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(MIDNIGHT[0] * (1 - t) + 37 * t)
        g = int(MIDNIGHT[1] * (1 - t) + 38 * t)
        b = int(MIDNIGHT[2] * (1 - t) + 99 * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Subtle geometric accent rings at bottom-left
    for radius, color in ((120, (49, 46, 129)), (86, (67, 56, 202)), (54, (79, 70, 229))):
        draw.ellipse([-radius + 20, h - radius + 15, radius + 20, h + radius + 15], outline=color, width=2)

    # Top accent bar
    draw.rectangle([0, 0, w, 5], fill=INDIGO_BRIGHT)

    # Centered emblem in upper half
    logo = _draw_logo_mark(84)
    img.paste(logo, ((w - 84) // 2, 54), logo)

    # Clean minimal indicator bars below emblem
    draw.rounded_rectangle([38, 162, 126, 168], radius=3, fill=INDIGO_BRIGHT)
    draw.rounded_rectangle([54, 178, 110, 183], radius=2, fill=(148, 163, 184))

    img.save(out_path, format="BMP")


def generate_wizard_small(out_path: Path) -> None:
    """Inno Setup modern WizardSmallImageFile: 55x58 24-bit BMP."""
    w, h = 55, 58
    img = Image.new("RGB", (w, h), (255, 255, 255))
    logo = _draw_logo_mark(48)
    img.paste(logo, ((w - 48) // 2, (h - 48) // 2), logo)
    img.save(out_path, format="BMP")


def main() -> None:
    generate_ico(OUT_DIR / "app.ico")
    generate_wizard_sidebar(OUT_DIR / "wizard_sidebar.bmp")
    generate_wizard_small(OUT_DIR / "wizard_small.bmp")
    print(f"Generated Windows installer assets in {OUT_DIR}")


if __name__ == "__main__":
    main()
