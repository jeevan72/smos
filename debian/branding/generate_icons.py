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


LOGIN_WIDTH = 30
LOGIN_HEIGHT = 32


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


def generate_login_svg(source: Path, dest: Path, width: int = LOGIN_WIDTH, height: int = LOGIN_HEIGHT) -> None:
    import re

    dest.parent.mkdir(parents=True, exist_ok=True)
    text = source.read_text(encoding="utf-8")
    scaled = re.sub(
        r'<svg\s+width="[^"]*"\s+height="[^"]*"',
        f'<svg width="{width}" height="{height}"',
        text,
        count=1,
    )
    dest.write_text(scaled, encoding="utf-8")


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

    # Keep the GDM greeter watermark compact at 30x32 pixels.
    login_white_svg = ROOT / "simplemode-login-white.svg"
    login_black_svg = ROOT / "simplemode-login.svg"
    login_white_png = ROOT / "simplemode-login-white.png"
    login_black_png = ROOT / "simplemode-login.png"

    generate_login_svg(SVG_WHITE, login_white_svg, LOGIN_WIDTH, LOGIN_HEIGHT)
    generate_login_svg(SVG_BLACK, login_black_svg, LOGIN_WIDTH, LOGIN_HEIGHT)
    # Preserve the mark's 374:398 aspect ratio instead of cropping it to square.
    from PIL import Image

    def render_login_png(source: Path, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(source), LOGIN_WIDTH, LOGIN_HEIGHT, True)
        mark = Image.frombytes("RGBA", (pixbuf.get_width(), pixbuf.get_height()), pixbuf.get_pixels(), "raw", "RGBA", pixbuf.get_rowstride())
        mark.thumbnail((LOGIN_WIDTH, LOGIN_HEIGHT), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (LOGIN_WIDTH, LOGIN_HEIGHT), (0, 0, 0, 0))
        canvas.alpha_composite(mark, ((LOGIN_WIDTH - mark.width) // 2, (LOGIN_HEIGHT - mark.height) // 2))
        canvas.save(dest)

    render_login_png(SVG_WHITE, login_white_png)
    render_login_png(SVG_BLACK, login_black_png)

    print(
        f"Generated {len(SIZES)} raster resolutions + scalable & symbolic for {', '.join(THEMES)}, "
        f"plus login screen assets ({LOGIN_WIDTH}x{LOGIN_HEIGHT})."
    )


if __name__ == "__main__":
    main()
