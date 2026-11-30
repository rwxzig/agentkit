"""A logo from one geometry spec: the colour SVG, a one-colour mask SVG, PNG sizes and a Windows ICO.

The spec (TOML) is the single source of the mark; every output is generated from it, so the SVG the apps draw and the
raster the operating system shows cannot drift apart. Python has no SVG renderer here, so the raster is drawn from the
same geometry with Pillow, supersampled, rather than by rendering the SVG.

    size = 64                      # the square viewBox
    title = "KRIA ground station"
    [tile]                         # optional rounded background
    rx = 14
    fill = "#101820"
    stroke = "#41505c"
    stroke_width = 1
    [gradient]                     # optional linear fill, top-left to bottom-right
    from = "#5cc8ff"
    to = "#2ec5b6"
    [[polygon]]
    points = [[32, 9], [57, 33], ...]
    fill = "gradient"              # or a colour
    [[circle]]
    cx = 32
    cy = 31
    r = 3
    fill = "#101820"
    [out]                          # paths relative to the spec
    svg = "kria-gcs-logo.svg"
    mask_svg = "kria-gcs-mark.svg" # shapes only, filled black: a mask a UI tints
    png_dir = "png"
    png_sizes = [16, 32, 48, 256]
    ico = "kria-gcs.ico"
    ico_sizes = [16, 32, 48, 256]
"""

from __future__ import annotations

import tomllib
from pathlib import Path

#: Raster supersampling: the mark is drawn this many times larger, then reduced, for smooth edges.
SUPERSAMPLE = 8
#: The side a gradient is computed at before it is scaled to the drawing (it is smooth, so nothing is lost).
GRADIENT_SIDE = 256


def _rgba(colour: str) -> tuple[int, int, int, int]:
    text = colour.lstrip("#")
    if len(text) not in (6, 8):
        raise ValueError(f"colour {colour!r}: expected #rrggbb or #rrggbbaa")
    channels = [int(text[i:i + 2], 16) for i in range(0, len(text), 2)]
    return tuple(channels + [255] * (4 - len(channels)))  # type: ignore[return-value]


def _points(points: list[list[float]]) -> str:
    return " ".join(f"{x:g},{y:g}" for x, y in points)


def svg(spec: dict, mask: bool = False) -> str:
    """The SVG of `spec`: in colour, or (`mask`) the shapes alone in black on nothing, for a UI to tint."""
    size = spec["size"]
    title = spec.get("title", "")
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}"'
             f' role="img" aria-label="{title}">']
    if title:
        lines.append(f"  <title>{title}</title>")
    gradient = spec.get("gradient")
    if gradient and not mask:
        lines += ['  <defs>',
                  '    <linearGradient id="fill" x1="0" y1="0" x2="1" y2="1">',
                  f'      <stop offset="0" stop-color="{gradient["from"]}"/>',
                  f'      <stop offset="1" stop-color="{gradient["to"]}"/>',
                  '    </linearGradient>',
                  '  </defs>']
    tile = spec.get("tile")
    if tile and not mask:
        inset = tile.get("inset", 0)
        side = size - 2 * inset
        stroke = f' stroke="{tile["stroke"]}" stroke-width="{tile.get("stroke_width", 1):g}"' if "stroke" in tile else ""
        lines.append(f'  <rect x="{inset:g}" y="{inset:g}" width="{side:g}" height="{side:g}" rx="{tile["rx"]:g}"'
                     f' fill="{tile["fill"]}"{stroke}/>')

    def fill(value: str) -> str:
        if mask:
            return "#000000"
        return "url(#fill)" if value == "gradient" else value

    for polygon in spec.get("polygon", []):
        lines.append(f'  <polygon points="{_points(polygon["points"])}" fill="{fill(polygon["fill"])}"/>')
    for circle in spec.get("circle", []):
        lines.append(f'  <circle cx="{circle["cx"]:g}" cy="{circle["cy"]:g}" r="{circle["r"]:g}"'
                     f' fill="{fill(circle["fill"])}"/>')
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def raster(spec: dict, pixels: int):
    """The colour mark at `pixels` square, as a Pillow RGBA image, supersampled."""
    from PIL import Image, ImageDraw

    size = spec["size"]
    big = pixels * SUPERSAMPLE
    scale = big / size
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    tile = spec.get("tile")
    if tile:
        inset = tile.get("inset", 0) * scale
        width = max(1, round(tile.get("stroke_width", 1) * scale)) if "stroke" in tile else 0
        draw.rounded_rectangle([inset, inset, big - 1 - inset, big - 1 - inset], radius=tile["rx"] * scale,
                               fill=_rgba(tile["fill"]), outline=_rgba(tile["stroke"]) if width else None, width=width)
    gradient = spec.get("gradient")
    shade = None
    if gradient:
        start, end = _rgba(gradient["from"]), _rgba(gradient["to"])
        # The SVG's x1=0 y1=0 x2=1 y2=1 over the square: the colour follows (x + y) / 2.
        # Smooth, so computed at a modest side and scaled up.
        side = min(big, GRADIENT_SIDE)
        shade = Image.new("RGBA", (side, side))
        shade.putdata([tuple(round(a + (b - a) * v / 255) for a, b in zip(start, end))
                       for v in _diagonal(side)])
        shade = shade.resize((big, big), Image.Resampling.BILINEAR)

    def paint(shape_mask, colour: str):
        if colour == "gradient":
            if shade is None:
                raise ValueError("a shape fills with the gradient but the spec has none")
            image.paste(shade, (0, 0), shape_mask)
        else:
            image.paste(Image.new("RGBA", (big, big), _rgba(colour)), (0, 0), shape_mask)

    for polygon in spec.get("polygon", []):
        shape = Image.new("L", (big, big), 0)
        ImageDraw.Draw(shape).polygon([(x * scale, y * scale) for x, y in polygon["points"]], fill=255)
        paint(shape, polygon["fill"])
    for circle in spec.get("circle", []):
        shape = Image.new("L", (big, big), 0)
        cx, cy, r = circle["cx"] * scale, circle["cy"] * scale, circle["r"] * scale
        ImageDraw.Draw(shape).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        paint(shape, circle["fill"])
    return image.resize((pixels, pixels), Image.Resampling.LANCZOS)


def _diagonal(side: int):
    """Per pixel, row by row, the gradient position 0-255 along the top-left to bottom-right diagonal."""
    span = max(1, 2 * (side - 1))
    for y in range(side):
        for x in range(side):
            yield (x + y) * 255 // span


def run(spec_path: Path) -> int:
    spec = tomllib.loads(spec_path.read_text(encoding="utf-8"))
    out = spec["out"]
    base = spec_path.parent
    written = []
    if "svg" in out:
        (base / out["svg"]).write_text(svg(spec), encoding="utf-8", newline="\n")
        written.append(out["svg"])
    if "mask_svg" in out:
        (base / out["mask_svg"]).write_text(svg(spec, mask=True), encoding="utf-8", newline="\n")
        written.append(out["mask_svg"])
    if "png_dir" in out:
        directory = base / out["png_dir"]
        directory.mkdir(parents=True, exist_ok=True)
        stem = out.get("png_stem", spec_path.stem)
        for pixels in out.get("png_sizes", []):
            name = f"{stem}-{pixels}.png"
            raster(spec, pixels).save(directory / name)
            written.append(f"{out['png_dir']}/{name}")
    if "ico" in out:
        sizes = out.get("ico_sizes", [16, 32, 48, 256])
        largest = max(sizes)
        raster(spec, largest).save(base / out["ico"], format="ICO", sizes=[(s, s) for s in sizes])
        written.append(out["ico"])
    for name in written:
        print(f"wrote {base / name}")
    return 0
