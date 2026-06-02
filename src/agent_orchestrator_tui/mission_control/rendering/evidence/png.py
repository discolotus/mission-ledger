"""Stdlib PNG evidence preview rendering."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def render_png_preview(
    path: Path,
    *,
    max_width: int = 48,
    max_height: int = 16,
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Render a small grayscale text preview for an 8-bit non-interlaced PNG."""

    try:
        width, height, pixels = read_png_pixels(path)
    except (OSError, ValueError, zlib.error, IndexError, struct.error) as exc:
        return (
            f"Unable to render PNG preview: {exc}",
            (("preview", "unavailable"), ("error", str(exc))),
        )
    if width <= 0 or height <= 0:
        return ("Unable to render PNG preview: empty image", (("preview", "unavailable"),))
    target_width = min(max_width, width)
    target_height = max(1, min(max_height, round(height * target_width / max(width, 1) * 0.45)))
    chars = " .:-=+*#%@"
    lines = [f"PNG preview {width}x{height} -> {target_width}x{target_height}"]
    for y in range(target_height):
        source_y = min(height - 1, int(y * height / target_height))
        line = []
        for x in range(target_width):
            source_x = min(width - 1, int(x * width / target_width))
            red, green, blue = pixels[source_y][source_x]
            luminance = (red * 299 + green * 587 + blue * 114) // 1000
            line.append(chars[min(len(chars) - 1, luminance * len(chars) // 256)])
        lines.append("".join(line))
    return (
        "\n".join(lines),
        (
            ("width", str(width)),
            ("height", str(height)),
            ("preview", "terminal grayscale"),
        ),
    )


def read_png_pixels(path: Path) -> tuple[int, int, list[list[tuple[int, int, int]]]]:
    """Read pixels from a small subset of PNG; raise ValueError for unsupported/corrupt data."""

    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG file")
    offset = 8
    width = height = bit_depth = color_type = interlace = 0
    saw_ihdr = False
    compressed = bytearray()
    while offset + 8 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_start = offset + 8
        chunk_end = chunk_start + length
        crc_end = chunk_end + 4
        if chunk_end > len(data) or crc_end > len(data):
            raise ValueError(f"truncated PNG chunk {chunk_type!r}")
        chunk_data = data[chunk_start:chunk_end]
        offset = crc_end
        if chunk_type == b"IHDR":
            if length != 13:
                raise ValueError("invalid PNG IHDR length")
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
            saw_ihdr = True
        elif chunk_type == b"IDAT":
            compressed.extend(chunk_data)
        elif chunk_type == b"IEND":
            break
    if not saw_ihdr:
        raise ValueError("missing PNG IHDR")
    if bit_depth != 8 or interlace != 0 or color_type not in {0, 2, 6}:
        raise ValueError("unsupported PNG format")
    channels = {0: 1, 2: 3, 6: 4}[color_type]
    stride = width * channels
    raw = zlib.decompress(bytes(compressed))
    rows: list[bytes] = []
    previous = bytes(stride)
    cursor = 0
    for row_index in range(height):
        required = cursor + 1 + stride
        if required > len(raw):
            raise ValueError(f"truncated PNG scanline {row_index}")
        filter_type = raw[cursor]
        cursor += 1
        scanline = bytearray(raw[cursor : cursor + stride])
        cursor += stride
        unfilter_png_scanline(scanline, previous, filter_type, channels)
        rows.append(bytes(scanline))
        previous = bytes(scanline)
    pixels: list[list[tuple[int, int, int]]] = []
    for row in rows:
        pixel_row: list[tuple[int, int, int]] = []
        for x in range(width):
            index = x * channels
            if index + channels > len(row):
                raise ValueError("truncated PNG pixel data")
            if color_type == 0:
                gray = row[index]
                pixel_row.append((gray, gray, gray))
            else:
                pixel_row.append((row[index], row[index + 1], row[index + 2]))
        pixels.append(pixel_row)
    return width, height, pixels


def unfilter_png_scanline(
    scanline: bytearray,
    previous: bytes,
    filter_type: int,
    bytes_per_pixel: int,
) -> None:
    for index, value in enumerate(scanline):
        left = scanline[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        up = previous[index] if index < len(previous) else 0
        up_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        if filter_type == 0:
            prediction = 0
        elif filter_type == 1:
            prediction = left
        elif filter_type == 2:
            prediction = up
        elif filter_type == 3:
            prediction = (left + up) // 2
        elif filter_type == 4:
            prediction = paeth_predictor(left, up, up_left)
        else:
            raise ValueError(f"unsupported PNG filter {filter_type}")
        scanline[index] = (value + prediction) & 0xFF


def paeth_predictor(left: int, up: int, up_left: int) -> int:
    prediction = left + up - up_left
    left_distance = abs(prediction - left)
    up_distance = abs(prediction - up)
    up_left_distance = abs(prediction - up_left)
    if left_distance <= up_distance and left_distance <= up_left_distance:
        return left
    if up_distance <= up_left_distance:
        return up
    return up_left
