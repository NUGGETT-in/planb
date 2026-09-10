"""Export the temporary waffled mark to Chrome PNG sizes. Requires Pillow locally.

The same 48-unit geometry is kept in icon/waffled.svg for the designer. This is
an asset-build helper, not an application runtime dependency.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def render(size):
    scale = 4
    pixels = size * scale
    unit = pixels / 48
    picture = Image.new("RGBA", (pixels, pixels))
    stops = ((255, 173, 68), (255, 119, 106), (255, 86, 160))
    for y in range(pixels):
        for x in range(pixels):
            position = (x + y) / (pixels - 1)
            index = min(int(position), 1)
            mix = position - index
            colour = tuple(round(a + (b - a) * mix) for a, b in zip(stops[index], stops[index + 1]))
            picture.putpixel((x, y), (*colour, 255))
    mask = Image.new("L", picture.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pixels - 1, pixels - 1), radius=13 * unit, fill=255)
    picture.putalpha(mask)
    draw = ImageDraw.Draw(picture)
    points = [(x * unit, y * unit) for x, y in ((10, 14), (16, 35), (24, 20), (32, 35), (38, 14))]
    draw.line(points, fill="#30212d", width=round(4 * unit), joint="curve")
    for x, y in points:
        draw.ellipse((x - 2 * unit, y - 2 * unit, x + 2 * unit, y + 2 * unit), fill="#30212d")
    return picture.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    folder = ROOT / "extension" / "icons"
    for size in (16, 48, 128):
        render(size).save(folder / f"icon{size}.png", optimize=True)
    render(128).save(folder / "badge.png", optimize=True)
    print("exported waffled extension icons")
