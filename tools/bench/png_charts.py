"""Pure-stdlib PNG chart rendering for offline streaming benchmark artifacts."""

from __future__ import annotations

import itertools
import math
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Color = tuple[int, int, int]

WHITE: Color = (250, 251, 252)
BLACK: Color = (24, 28, 36)
GRID: Color = (222, 226, 232)
AXIS: Color = (104, 112, 124)
PLOT_BG: Color = (255, 255, 255)
PALETTE: tuple[Color, ...] = (
    (37, 99, 235),
    (220, 38, 38),
    (5, 150, 105),
    (217, 119, 6),
    (124, 58, 237),
    (8, 145, 178),
)

_GLYPHS: dict[str, tuple[str, ...]] = {
    " ": (".....",) * 7,
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": (".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "J": ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": (".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."),
    ".": (".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    ",": (".....", ".....", ".....", ".....", ".##..", ".##..", "..#.."),
    "-": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    "_": (".....", ".....", ".....", ".....", ".....", ".....", "#####"),
    "/": ("....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."),
    ":": (".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."),
    ";": (".....", ".##..", ".##..", ".....", ".##..", ".##..", "..#.."),
    "%": ("##..#", "##.#.", "...#.", "..#..", ".#...", ".#.##", "#..##"),
    "(": ("...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."),
    ")": (".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."),
    "[": (".###.", ".#...", ".#...", ".#...", ".#...", ".#...", ".###."),
    "]": (".###.", "...#.", "...#.", "...#.", "...#.", "...#.", ".###."),
    "+": (".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."),
    "=": (".....", ".....", "#####", ".....", "#####", ".....", "....."),
    "<": ("...#.", "..#..", ".#...", "#....", ".#...", "..#..", "...#."),
    ">": (".#...", "..#..", "...#.", "....#", "...#.", "..#..", ".#..."),
    "?": (".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."),
    "!": ("..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."),
    "#": (".#.#.", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".#.#."),
    "*": (".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."),
    "'": ("..#..", "..#..", ".....", ".....", ".....", ".....", "....."),
    '"': (".#.#.", ".#.#.", ".....", ".....", ".....", ".....", "....."),
    "|": ("..#..", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "~": (".....", ".....", ".##.#", "#.##.", ".....", ".....", "....."),
    "@": (".###.", "#...#", "#.###", "#.#.#", "#.###", "#....", ".###."),
}


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


class Canvas:
    """Minimal RGB canvas with a 5x7 bitmap font and PNG writer."""

    def __init__(self, width: int, height: int, background: Color = WHITE) -> None:
        self.width = int(width)
        self.height = int(height)
        self.pixels = bytearray(background * (self.width * self.height))

    def _clamp_x(self, x: int) -> int:
        return max(0, min(self.width - 1, x))

    def _clamp_y(self, y: int) -> int:
        return max(0, min(self.height - 1, y))

    def set_pixel(self, x: int, y: int, color: Color) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            idx = (y * self.width + x) * 3
            self.pixels[idx : idx + 3] = bytes(color)

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, color: Color) -> None:
        left = max(0, min(self.width, int(x0)))
        right = max(0, min(self.width, int(x1)))
        top = max(0, min(self.height, int(y0)))
        bottom = max(0, min(self.height, int(y1)))
        if right <= left or bottom <= top:
            return
        row = bytes(color) * (right - left)
        for y in range(top, bottom):
            start = (y * self.width + left) * 3
            self.pixels[start : start + len(row)] = row

    def draw_rect(self, x0: int, y0: int, x1: int, y1: int, color: Color, width: int = 1) -> None:
        for offset in range(max(1, width)):
            self.fill_rect(x0 + offset, y0 + offset, x1 - offset, y0 + offset + 1, color)
            self.fill_rect(x0 + offset, y1 - offset - 1, x1 - offset, y1 - offset, color)
            self.fill_rect(x0 + offset, y0 + offset, x0 + offset + 1, y1 - offset, color)
            self.fill_rect(x1 - offset - 1, y0 + offset, x1 - offset, y1 - offset, color)

    def line(
        self, x0: float, y0: float, x1: float, y1: float, color: Color, width: int = 1
    ) -> None:
        ix0, iy0 = round(x0), round(y0)
        ix1, iy1 = round(x1), round(y1)
        dx = abs(ix1 - ix0)
        dy = abs(iy1 - iy0)
        sx = 1 if ix0 < ix1 else -1
        sy = 1 if iy0 < iy1 else -1
        err = dx - dy
        radius = max(0, width - 1)
        while True:
            if radius == 0:
                self.set_pixel(ix0, iy0, color)
            else:
                self.fill_rect(
                    ix0 - radius, iy0 - radius, ix0 + radius + 1, iy0 + radius + 1, color
                )
            if ix0 == ix1 and iy0 == iy1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                ix0 += sx
            if e2 < dx:
                err += dx
                iy0 += sy

    def dashed_line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color: Color,
        dash: int = 8,
        gap: int = 6,
    ) -> None:
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 0:
            return
        steps = int(length // max(1, dash + gap))
        ux = (x1 - x0) / length
        uy = (y1 - y0) / length
        pos = 0.0
        for _ in range(steps + 1):
            start = pos
            end = min(length, pos + dash)
            self.line(x0 + ux * start, y0 + uy * start, x0 + ux * end, y0 + uy * end, color)
            pos += dash + gap
            if pos >= length:
                break

    def text_width(self, text: str, scale: int = 1) -> int:
        if not text:
            return 0
        return len(text) * 6 * scale - scale

    def text(
        self,
        x: int,
        y: int,
        text: str,
        color: Color = BLACK,
        *,
        scale: int = 1,
        anchor: str = "left",
    ) -> int:
        width = self.text_width(text, scale)
        start_x = x
        if anchor == "center":
            start_x = x - width // 2
        elif anchor == "right":
            start_x = x - width
        cursor = start_x
        for raw_char in text:
            ch = raw_char.upper() if raw_char.isalpha() else raw_char
            glyph = _GLYPHS.get(ch, _GLYPHS["?"])
            for row_idx, row in enumerate(glyph):
                for col_idx, cell in enumerate(row):
                    if cell != "#":
                        continue
                    self.fill_rect(
                        cursor + col_idx * scale,
                        y + row_idx * scale,
                        cursor + (col_idx + 1) * scale,
                        y + (row_idx + 1) * scale,
                        color,
                    )
            cursor += 6 * scale
        return width

    def to_png_bytes(self) -> bytes:
        stride = self.width * 3
        raw = bytearray()
        for y in range(self.height):
            raw.append(0)
            start = y * stride
            raw.extend(self.pixels[start : start + stride])
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", header)
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _png_chunk(b"IEND", b"")
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.to_png_bytes())


@dataclass(frozen=True)
class BarSeries:
    label: str
    values: tuple[float | None, ...]
    color: Color | None = None


@dataclass(frozen=True)
class LineSeries:
    label: str
    points: tuple[tuple[float, float], ...]
    color: Color | None = None


@dataclass(frozen=True)
class Box:
    x0: int
    y0: int
    x1: int
    y1: int


def format_compact(value: float) -> str:
    av = abs(value)
    if av >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}G"
    if av >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if av >= 10_000:
        return f"{value / 1_000:.1f}K"
    if av >= 100:
        return f"{value:.0f}"
    if av >= 1:
        return f"{value:.1f}".rstrip("0").rstrip(".")
    if av == 0:
        return "0"
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _nice_max(max_value: float) -> float:
    if not math.isfinite(max_value) or max_value <= 0:
        return 1.0
    exponent = math.floor(math.log10(max_value))
    base = 10**exponent
    normalized = max_value / base
    for step in (1.0, 2.0, 2.5, 5.0, 10.0):
        if normalized <= step:
            return step * base
    return 10.0 * base


def _draw_legend(
    canvas: Canvas,
    x: int,
    y: int,
    entries: Sequence[tuple[str, Color]],
    *,
    max_width: int,
    scale: int = 1,
) -> int:
    cursor_x = x
    cursor_y = y
    for label, color in entries:
        item_width = 14 + 4 + canvas.text_width(label, scale)
        if cursor_x + item_width > x + max_width and cursor_x > x:
            cursor_x = x
            cursor_y += 14 * scale
        canvas.fill_rect(cursor_x, cursor_y + 2, cursor_x + 12, cursor_y + 2 + 8 * scale, color)
        canvas.text(cursor_x + 16, cursor_y, label, BLACK, scale=scale)
        cursor_x += item_width + 20
    return cursor_y + 12 * scale


def draw_bar_panel(
    canvas: Canvas,
    box: Box,
    *,
    title: str,
    categories: Sequence[str],
    series: Sequence[BarSeries],
    y_label: str,
    subtitle: str = "",
    y_max: float | None = None,
    reference_line: tuple[float, str] | None = None,
    note: str = "",
) -> None:
    canvas.fill_rect(box.x0, box.y0, box.x1, box.y1, PLOT_BG)
    canvas.draw_rect(box.x0, box.y0, box.x1, box.y1, (205, 211, 220), width=1)
    canvas.text(box.x0 + 16, box.y0 + 12, title, BLACK, scale=2)
    legend_entries: list[tuple[str, Color]] = []
    for idx, ser in enumerate(series):
        color = ser.color or PALETTE[idx % len(PALETTE)]
        legend_entries.append((ser.label, color))
    legend_bottom = box.y0 + 42
    if legend_entries:
        legend_bottom = _draw_legend(
            canvas, box.x0 + 16, box.y0 + 36, legend_entries, max_width=box.x1 - box.x0 - 32
        )
    header_bottom = legend_bottom + 4
    if subtitle:
        canvas.text(box.x0 + 16, header_bottom, subtitle, AXIS, scale=1)
        header_bottom += 14
    if note:
        canvas.text(box.x1 - 16, box.y0 + 16, note, (185, 28, 28), scale=1, anchor="right")

    left = box.x0 + 86
    right = box.x1 - 24
    top = header_bottom + 18
    bottom = box.y1 - 58
    plot_w = max(1, right - left)
    plot_h = max(1, bottom - top)

    finite_values: list[float] = []
    for ser in series:
        finite_values.extend(v for v in ser.values if v is not None and math.isfinite(v))
    data_max = max(finite_values, default=0.0)
    if reference_line is not None:
        data_max = max(data_max, reference_line[0])
    top_value = _nice_max(max(data_max, 1e-9)) if y_max is None else y_max
    if top_value <= 0:
        top_value = 1.0

    canvas.fill_rect(left, top, right, bottom, (252, 253, 255))
    ticks = 5
    for tick in range(ticks + 1):
        value = top_value * tick / ticks
        y = round(bottom - plot_h * tick / ticks)
        canvas.line(left, y, right, y, GRID)
        canvas.text(left - 8, y - 3, format_compact(value), AXIS, anchor="right")
    canvas.line(left, top, left, bottom, AXIS, width=1)
    canvas.line(left, bottom, right, bottom, AXIS, width=1)
    canvas.text(box.x0 + 12, top + plot_h // 2 - 6, y_label, AXIS, anchor="left")

    if reference_line is not None:
        ref_value, ref_label = reference_line
        ref_y = round(bottom - (ref_value / top_value) * plot_h)
        canvas.dashed_line(left, ref_y, right, ref_y, (185, 28, 28), dash=6, gap=4)
        canvas.text(right - 4, ref_y - 12, ref_label, (185, 28, 28), anchor="right")

    count = max(1, len(categories))
    group_w = plot_w / count
    series_count = max(1, len(series))
    inner_pad = max(2.0, min(14.0, group_w * 0.12))
    bar_space = max(1.0, group_w - 2 * inner_pad)
    bar_w = max(1.0, bar_space / series_count)

    for cat_idx, category in enumerate(categories):
        cx = left + group_w * cat_idx + group_w / 2
        canvas.text(int(cx), bottom + 10, category, BLACK, anchor="center")
        for s_idx, ser in enumerate(series):
            bar_value = ser.values[cat_idx] if cat_idx < len(ser.values) else None
            if bar_value is None or not math.isfinite(bar_value):
                continue
            color = ser.color or PALETTE[s_idx % len(PALETTE)]
            bar_x0 = left + group_w * cat_idx + inner_pad + s_idx * bar_w
            bar_x1 = bar_x0 + max(1.0, bar_w - 1.0)
            height = max(0.0, min(1.0, bar_value / top_value)) * plot_h
            y0 = round(bottom - height)
            canvas.fill_rect(round(bar_x0), y0, round(bar_x1), bottom, color)
    if not finite_values:
        canvas.text(
            (left + right) // 2,
            (top + bottom) // 2,
            "NO DATA IN RECORDED WINDOW",
            AXIS,
            anchor="center",
        )


def draw_line_panel(
    canvas: Canvas,
    box: Box,
    *,
    title: str,
    series: Sequence[LineSeries],
    y_label: str,
    subtitle: str = "",
    x_label: str = "ELAPSED SECONDS",
    x_max: float | None = None,
    y_max: float | None = None,
    reference_line: tuple[float, str] | None = None,
) -> None:
    canvas.fill_rect(box.x0, box.y0, box.x1, box.y1, PLOT_BG)
    canvas.draw_rect(box.x0, box.y0, box.x1, box.y1, (205, 211, 220), width=1)
    canvas.text(box.x0 + 16, box.y0 + 12, title, BLACK, scale=2)
    legend_entries = [
        (ser.label, ser.color or PALETTE[idx % len(PALETTE)]) for idx, ser in enumerate(series)
    ]
    legend_bottom = (
        _draw_legend(
            canvas, box.x0 + 16, box.y0 + 36, legend_entries, max_width=box.x1 - box.x0 - 32
        )
        if legend_entries
        else box.y0 + 40
    )
    header_bottom = legend_bottom + 4
    if subtitle:
        canvas.text(box.x0 + 16, header_bottom, subtitle, AXIS)
        header_bottom += 14

    left = box.x0 + 86
    right = box.x1 - 24
    top = header_bottom + 18
    bottom = box.y1 - 48
    plot_w = max(1, right - left)
    plot_h = max(1, bottom - top)

    xs = [x for ser in series for x, _ in ser.points if math.isfinite(x)]
    ys = [y for ser in series for _, y in ser.points if math.isfinite(y)]
    if x_max is not None:
        x_top = x_max if x_max > 0 else 1.0
    else:
        x_top = max(xs, default=0.0)
        if x_top <= 0:
            x_top = 1.0
    y_data_max = max(ys, default=0.0)
    if reference_line is not None:
        y_data_max = max(y_data_max, reference_line[0])
    y_top = _nice_max(max(y_data_max, 1e-9)) if y_max is None else y_max
    if y_top <= 0:
        y_top = 1.0

    canvas.fill_rect(left, top, right, bottom, (252, 253, 255))
    ticks = 5
    for tick in range(ticks + 1):
        y = round(bottom - plot_h * tick / ticks)
        canvas.line(left, y, right, y, GRID)
        canvas.text(left - 8, y - 3, format_compact(y_top * tick / ticks), AXIS, anchor="right")
        x = round(left + plot_w * tick / ticks)
        canvas.line(x, top, x, bottom, GRID)
        canvas.text(x, bottom + 8, format_compact(x_top * tick / ticks), AXIS, anchor="center")
    canvas.line(left, top, left, bottom, AXIS)
    canvas.line(left, bottom, right, bottom, AXIS)
    canvas.text(box.x0 + 12, top + plot_h // 2 - 6, y_label, AXIS)
    canvas.text(
        (left + right) // 2,
        box.y1 - 20,
        x_label,
        AXIS,
        anchor="center",
    )

    if reference_line is not None:
        ref_value, ref_label = reference_line
        ref_y = round(bottom - (ref_value / y_top) * plot_h)
        canvas.dashed_line(left, ref_y, right, ref_y, (185, 28, 28), dash=6, gap=4)
        canvas.text(right - 4, ref_y - 12, ref_label, (185, 28, 28), anchor="right")

    drew_any = False
    for idx, ser in enumerate(series):
        color = ser.color or PALETTE[idx % len(PALETTE)]
        points = [
            (
                left + (max(0.0, min(x_top, x)) / x_top) * plot_w,
                bottom - (max(0.0, min(y_top, y)) / y_top) * plot_h,
            )
            for x, y in ser.points
            if math.isfinite(x) and math.isfinite(y)
        ]
        points.sort(key=lambda item: item[0])
        for p0, p1 in itertools.pairwise(points):
            canvas.line(p0[0], p0[1], p1[0], p1[1], color, width=2)
        for px, py in points:
            canvas.fill_rect(int(px) - 2, int(py) - 2, int(px) + 3, int(py) + 3, color)
        if points:
            drew_any = True
    if not drew_any:
        canvas.text(
            (left + right) // 2,
            (top + bottom) // 2,
            "NO DATA IN RECORDED WINDOW",
            AXIS,
            anchor="center",
        )


def render_bar_figure(
    path: Path,
    *,
    title: str,
    panels: Sequence[dict[str, Any]],
    width: int = 1400,
    height: int = 1000,
    columns: int = 1,
) -> None:
    canvas = Canvas(width, height)
    canvas.fill_rect(0, 0, width, 46, (241, 244, 249))
    canvas.text(20, 14, title, BLACK, scale=2)
    if not panels:
        canvas.save(path)
        return
    cols = max(1, min(int(columns), len(panels)))
    rows = (len(panels) + cols - 1) // cols
    margin = 20
    gap = 14
    top = 56
    panel_w = (width - 2 * margin - gap * (cols - 1)) // cols
    panel_h = (height - top - margin - gap * (rows - 1)) // rows
    for idx, panel in enumerate(panels):
        row = idx // cols
        col = idx % cols
        x0 = margin + col * (panel_w + gap)
        y0 = top + row * (panel_h + gap)
        draw_bar_panel(
            canvas,
            Box(x0, y0, x0 + panel_w, y0 + panel_h),
            title=str(panel.get("title", "")),
            categories=list(panel.get("categories", [])),
            series=list(panel.get("series", [])),
            y_label=str(panel.get("y_label", "")),
            subtitle=str(panel.get("subtitle", "")),
            y_max=panel.get("y_max"),
            reference_line=panel.get("reference_line"),
            note=str(panel.get("note", "")),
        )
    canvas.save(path)


def render_line_figure(
    path: Path,
    *,
    title: str,
    subtitle: str = "",
    series: Sequence[LineSeries],
    y_label: str = "VALUE",
    width: int = 1100,
    height: int = 520,
) -> None:
    canvas = Canvas(width, height)
    canvas.fill_rect(0, 0, width, 46, (241, 244, 249))
    canvas.text(20, 14, title, BLACK, scale=2)
    draw_line_panel(
        canvas,
        Box(20, 56, width - 20, height - 20),
        title="",
        series=series,
        y_label=y_label,
        subtitle=subtitle,
    )
    canvas.save(path)


def render_step_panel_png(
    path: Path,
    *,
    step_id: str,
    panel_name: str,
    series: Sequence[LineSeries],
    y_label: str,
) -> None:
    render_line_figure(
        path,
        title=f"STEP {step_id.upper()} - {panel_name.replace('_', ' ').upper()}",
        subtitle="PLOTTED FROM PROMQL QUERY_RANGE - SAME EXPRESSIONS AS GRAFANA PANEL",
        series=series,
        y_label=y_label,
    )
