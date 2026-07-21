#!/usr/bin/env python3
"""Generate deterministic, synthetic smoke fixtures; never used as product evidence."""
from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

WIDTH, HEIGHT = 640, 360


def png(path: Path, background: tuple[int, int, int], lines: list[tuple[int, int, int, int, tuple[int, int, int]]]) -> None:
    pixels = bytearray(background * WIDTH * HEIGHT)

    def point(x: int, y: int, color: tuple[int, int, int], radius: int = 1) -> None:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                px, py = x + dx, y + dy
                if 0 <= px < WIDTH and 0 <= py < HEIGHT:
                    offset = (py * WIDTH + px) * 3
                    pixels[offset:offset + 3] = bytes(color)

    for x0, y0, x1, y1, color in lines:
        dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1
        dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1
        error = dx + dy
        while True:
            point(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            twice = 2 * error
            if twice >= dy:
                error += dy
                x0 += sx
            if twice <= dx:
                error += dx
                y0 += sy

    raw = b"".join(b"\x00" + pixels[row * WIDTH * 3:(row + 1) * WIDTH * 3] for row in range(HEIGHT))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ink, red = (25, 30, 38), (190, 48, 48)
    drawing = [
        (120, 95, 500, 95, ink), (500, 95, 500, 255, ink), (500, 255, 120, 255, ink), (120, 255, 120, 95, ink),
        (160, 175, 460, 175, ink), (180, 80, 180, 270, ink), (440, 80, 440, 270, ink),
        (175, 60, 445, 60, red), (175, 55, 175, 65, red), (445, 55, 445, 65, red),
        (90, 105, 90, 245, red), (85, 105, 95, 105, red), (85, 245, 95, 245, red),
        (520, 70, 570, 45, red), (570, 45, 600, 58, red), (520, 70, 548, 82, red),
    ]
    png(args.output / "handwritten-drawing.png", (248, 247, 242), drawing)
    blue, edge = (42, 104, 190), (165, 203, 255)
    cad = [
        (155, 245, 410, 285, blue), (410, 285, 535, 205, blue), (535, 205, 280, 165, blue), (280, 165, 155, 245, blue),
        (155, 245, 155, 215, edge), (410, 285, 410, 255, edge), (535, 205, 535, 175, edge),
        (280, 165, 280, 135, edge), (155, 215, 410, 255, edge), (410, 255, 535, 175, edge),
        (535, 175, 280, 135, edge), (280, 135, 155, 215, edge),
        (260, 225, 315, 190, edge), (315, 190, 360, 197, edge),
    ]
    png(args.output / "cad-render.png", (12, 24, 46), cad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
