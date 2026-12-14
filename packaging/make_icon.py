"""트레이와 실행 파일에 쓰는 아이콘(figurevault.ico)을 만든다.

    python packaging/make_icon.py

화면의 파비콘(frontend/public/favicon.svg)과 같은 그림을 여러 크기로 직접 그려 ICO 파일 하나에
담는다. 표준 라이브러리만 쓴다. 결과 파일은 저장소에 함께 넣어 두므로, 그림을 바꿀 때만 다시 돌린다.
"""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "backend" / "figurevault" / "desktop" / "figurevault.ico"

# 파비콘의 좌표계는 32x32다.
VIEW = 32.0
SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
# 한 픽셀을 이만큼 잘게 나눠 평균을 내어 가장자리를 부드럽게 한다.
SAMPLES = 4

BACKGROUND = (0x18, 0x21, 0x1D)
FIGURE = (0xF9, 0xFA, 0xF8)
BASE = (0x58, 0xBF, 0xA9)
CORNER_RADIUS = 6.0
HALF_STROKE = 1.0
HEAD = (16.0, 9.0, 3.5)
BODY = ((11.5, 23.0), (13.0, 14.5), (19.0, 14.5), (20.5, 23.0))
BASE_LINE = ((7.0, 26.5), (25.0, 26.5))


def _segment_distance(x: float, y: float, start, end) -> float:
    (x1, y1), (x2, y2) = start, end
    dx, dy = x2 - x1, y2 - y1
    length = dx * dx + dy * dy
    along = 0.0 if length == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length))
    return math.hypot(x - (x1 + along * dx), y - (y1 + along * dy))


def _inside_background(x: float, y: float) -> bool:
    # 모서리의 둥근 부분만 따로 본다.
    nearest_x = min(max(x, CORNER_RADIUS), VIEW - CORNER_RADIUS)
    nearest_y = min(max(y, CORNER_RADIUS), VIEW - CORNER_RADIUS)
    return math.hypot(x - nearest_x, y - nearest_y) <= CORNER_RADIUS


def _color_at(x: float, y: float) -> tuple[int, int, int] | None:
    """좌표계의 한 점의 색. 그림 밖이면 None."""
    if not _inside_background(x, y):
        return None
    if _segment_distance(x, y, *BASE_LINE) <= HALF_STROKE:
        return BASE
    head_x, head_y, radius = HEAD
    if abs(math.hypot(x - head_x, y - head_y) - radius) <= HALF_STROKE:
        return FIGURE
    for start, end in zip(BODY, BODY[1:], strict=False):
        if _segment_distance(x, y, start, end) <= HALF_STROKE:
            return FIGURE
    return BACKGROUND


def render(size: int) -> list[list[tuple[int, int, int, int]]]:
    """위에서 아래로, 줄마다 (빨강, 초록, 파랑, 불투명도)."""
    scale = VIEW / size
    rows = []
    for row in range(size):
        pixels = []
        for column in range(size):
            red = green = blue = covered = 0
            for sub_y in range(SAMPLES):
                for sub_x in range(SAMPLES):
                    color = _color_at(
                        (column + (sub_x + 0.5) / SAMPLES) * scale,
                        (row + (sub_y + 0.5) / SAMPLES) * scale,
                    )
                    if color is None:
                        continue
                    red += color[0]
                    green += color[1]
                    blue += color[2]
                    covered += 1
            if covered == 0:
                pixels.append((0, 0, 0, 0))
                continue
            alpha = round(255 * covered / (SAMPLES * SAMPLES))
            pixels.append(
                (round(red / covered), round(green / covered), round(blue / covered), alpha)
            )
        rows.append(pixels)
    return rows


def _as_bitmap(rows) -> bytes:
    """ICO 안의 비트맵: 머리말, 아래에서 위로 놓은 픽셀(BGRA), 투명 마스크."""
    size = len(rows)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = bytearray()
    mask = bytearray()
    mask_row_bytes = ((size + 31) // 32) * 4
    for row in reversed(rows):
        bits = bytearray(mask_row_bytes)
        for column, (red, green, blue, alpha) in enumerate(row):
            pixels += bytes((blue, green, red, alpha))
            if alpha == 0:
                bits[column // 8] |= 0x80 >> (column % 8)
        mask += bits
    return header + bytes(pixels) + bytes(mask)


def _as_png(rows) -> bytes:
    size = len(rows)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    raw = bytearray()
    for row in rows:
        raw.append(0)
        for pixel in row:
            raw += bytes(pixel)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def build() -> bytes:
    images = []
    for size in SIZES:
        rows = render(size)
        # 256 크기는 PNG로 담는 것이 관례다. 나머지는 어디서나 읽히는 비트맵으로 담는다.
        images.append((size, _as_png(rows) if size >= 256 else _as_bitmap(rows)))
    offset = 6 + 16 * len(images)
    directory = struct.pack("<HHH", 0, 1, len(images))
    for size, data in images:
        edge = 0 if size >= 256 else size
        directory += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return directory + b"".join(data for _, data in images)


def main() -> int:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(build())
    print(f"만듦: {OUTPUT} ({OUTPUT.stat().st_size:,}바이트)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
