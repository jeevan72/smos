#!/usr/bin/env python3
"""Generate FreeDesktop standard icon sizes from SimpleMode vector SVGs."""

from __future__ import annotations

from pathlib import Path
import shutil

try:
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
except (ImportError, ValueError) as error:
    raise SystemExit(f"GdkPixbuf is required to render icon sizes: {error}")

ROOT = Path(__file__).resolve().parent / "icons"
SVG_BLACK = ROOT / "simplemode.svg"
SVG_WHITE = ROOT / "simplemode-white.svg"

SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
THEMES = ("hicolor", "simod")


def render_square(source: Path, dest: Path, size: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(source), size, size, True)
    w = pb.get_width()
    h = pb.get_height()
    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)
    canvas.fill(0x00000000)
    canvas_offset_x = (size - w) // 2
    canvas_offset_y = (size - h) // 2
    pb.copy_area(0, 0, w, h, canvas, canvas_offset_x, canvas_offset_y)
    canvas.savev(str(dest), "png", [], [])


def main() -> None:
    for theme in THEMES:
        for size in SIZES:
            target = ROOT / theme / f"{size}x{size}" / "apps" / "simplemode.png"
            render_square(SVG_BLACK, target, size)

        sc_dir = ROOT / theme / "scalable" / "apps"
        sc_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SVG_BLACK, sc_dir / "simplemode.svg")
        shutil.copy2(SVG_WHITE, sc_dir / "simplemode-white.svg")

        sym_dir = ROOT / theme / "symbolic" / "apps"
        sym_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SVG_WHITE, sym_dir / "simplemode-symbolic.svg")

    print(f"Generated {len(SIZES)} raster resolutions + scalable & symbolic for {', '.join(THEMES)}.")


if __name__ == "__main__":
    main()
