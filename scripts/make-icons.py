#!/usr/bin/env python3
"""Render Bloodpie's icons from the drawings in gui/assets.

    python3 scripts/make-icons.py

Writes the Linux PNGs, the Windows .ico and the macOS .icns into gui/assets/icons.
Needs ImageMagick built with librsvg. The results are committed, so building and
packaging do not need it: run this after changing a drawing.
"""

import pathlib
import struct
import subprocess
import tempfile

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "gui/assets"
ICONS = ASSETS / "icons"

# The simpler drawings take over at this size and below.
SMALL = 32
# Linux and Windows fill the canvas; macOS sits the mark on a rounded square.
PLAIN = (ASSETS / "bloodpie.svg", ICONS / "bloodpie-small.svg")
MACOS = (ICONS / "bloodpie-macos.svg", ICONS / "bloodpie-macos-small.svg")

LINUX_SIZES = [16, 22, 24, 32, 48, 64, 128, 256, 512, 1024]
WINDOWS_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
# icns element type and its size in pixels. ic11 to ic14 and ic10 are the Retina ones.
ICNS = [("icp4", 16), ("icp5", 32), ("ic11", 32), ("ic12", 64), ("ic07", 128),
        ("ic13", 256), ("ic08", 256), ("ic14", 512), ("ic09", 512), ("ic10", 1024)]


def render(drawings, size, out):
    drawing = drawings[1] if size <= SMALL else drawings[0]
    subprocess.run(["magick", "-background", "none", "-density", str(96 * size / 1024), str(drawing),
                    "-resize", f"{size}x{size}!", "-depth", "8", "-strip",
                    "-define", "png:exclude-chunks=date,time", f"PNG32:{out}"], check=True)
    return out


def main():
    png = ICONS / "png"
    png.mkdir(exist_ok=True)
    for size in LINUX_SIZES:
        render(PLAIN, size, png / f"bloodpie-{size}.png")

    with tempfile.TemporaryDirectory() as temp:
        temp = pathlib.Path(temp)
        frames = [str(render(PLAIN, size, temp / f"win-{size}.png")) for size in WINDOWS_SIZES]
        # Windows expects the 256 px image as PNG and the smaller ones as bitmaps.
        subprocess.run(["magick", *frames, "-define", "icon:png-compression-size=256",
                        str(ICONS / "bloodpie.ico")], check=True)

        body = b""
        for kind, size in ICNS:
            data = render(MACOS, size, temp / f"mac-{size}.png").read_bytes()
            body += kind.encode() + struct.pack(">I", len(data) + 8) + data
        (ICONS / "bloodpie.icns").write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)


if __name__ == "__main__":
    main()
