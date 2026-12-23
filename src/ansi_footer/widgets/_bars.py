# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Lay out immutable progress snapshots without reading live widgets."""

from dataclasses import dataclass
from typing import Optional

from ansi_footer.segment import cell_width, clip_text, fit_text
from ansi_footer.style import ProgressStyle, Style


@dataclass(frozen=True)
class _Region:
    text: str
    flexible: bool = False


@dataclass(frozen=True)
class ProgressRow:
    """One progress snapshot with formatted labels and space reserved for ETA."""

    current: int
    total: Optional[int]
    marker: str
    label: str
    unit: str
    percent: str
    rate: str
    elapsed: str
    eta: str
    eta_width: int


def bar_cells(current: int, total: int, width: int) -> tuple[int, bool, int]:
    """Split a bar into solid cells, an optional head and empty cells."""
    if current == 0:
        return 0, False, width
    if current == total:
        return width, False, 0

    # Round up partial cells without losing precision for large totals.
    filled = (current * width + total - 1) // total
    return filled - 1, True, width - filled


def _progress_bar(current: int, total: int, width: int, style: ProgressStyle) -> str:
    solid, head, empty = bar_cells(current, total, width)
    return (
        style.filled.repeat(solid)
        + (style.head.render() if head else "")
        + style.empty.repeat(empty)
    )


def _fit_regions(
    regions: list[_Region],
    columns: int,
    *,
    style: Style,
) -> str:
    full_text = "".join(region.text for region in regions)
    if cell_width(full_text) <= columns:
        return full_text.rstrip(" ")

    ellipsis = style.ellipsis.render()
    ellipsis_columns = cell_width(ellipsis)
    if ellipsis_columns >= columns:
        return clip_text(ellipsis, columns)

    fitted = ""
    target_columns = columns - ellipsis_columns
    for region in regions:
        candidate = f"{fitted}{region.text}"
        if cell_width(candidate) <= target_columns:
            fitted = candidate
            continue

        if region.flexible:
            fitted = clip_text(candidate, target_columns)
        break
    candidate = f"{fitted}{ellipsis}"
    if cell_width(candidate) <= columns:
        return candidate
    return ellipsis


def _pad(text: str, width: int) -> str:
    return text + " " * (width - cell_width(text))


def _count_line(row: ProgressRow, columns: int, style: Style) -> str:
    # Keep the count readable even when its label is long.
    number = str(row.current)
    if len(number) > columns:
        return style.ellipsis.render()
    count = number + row.unit
    count_width = cell_width(count)
    if count_width > columns:
        return number
    label = row.marker + row.label
    text = label + count
    available = columns - cell_width(text)
    if available < 0:
        room = columns - count_width - 1
        if room < 1:
            return count
        return fit_text(label, room, ellipsis=style.ellipsis) + " " + count
    suffix = row.elapsed
    if len(suffix) > available:
        return text
    if cell_width(row.rate) + len(suffix) <= available:
        suffix = row.rate + suffix
    return _pad(text, columns - cell_width(suffix)) + suffix if suffix else text


class _BarLayout:
    """Column widths shared by the bars in one container for one frame."""

    def __init__(self, bars: list[ProgressRow], columns: int, style: Style) -> None:
        self.columns = columns
        self.style = style
        self.opening = style.progress.open.render()
        self.closing = style.progress.close.render()
        self.label = max(cell_width(row.marker + row.label) for row in bars)
        if len(bars) > 1:
            # One long label must not push every sibling's bar off screen.
            marker = max(cell_width(row.marker) for row in bars)
            self.label = min(self.label, max(marker + 1, columns // 2))
        self.digits = max(len(str(row.total)) for row in bars)
        self.unit = max(cell_width(row.unit) for row in bars)
        self.percent = max(len(row.percent) for row in bars)
        self.rate = max(cell_width(row.rate) for row in bars)
        self.elapsed = max(len(row.elapsed) for row in bars)
        self.eta = max(row.eta_width for row in bars)

        fixed = (
            self.label
            + cell_width(self.opening)
            + cell_width(self.closing)
            + 2 * self.digits
            + len(" /")
            + self.unit
            + self.percent
        )
        # Keep one bar cell. Drop rate first, then ETA, then elapsed time.
        room = max(1, columns - fixed)
        if self.rate + self.eta + self.elapsed >= room:
            self.rate = 0
        if self.eta + self.elapsed >= room:
            self.eta = 0
        if self.elapsed >= room:
            self.elapsed = 0
        self.bar = room - self.rate - self.eta - self.elapsed

    def render(self, row: ProgressRow) -> str:
        """Place one measured row, keeping the count and timers atomic."""
        assert row.total is not None
        available = self.label - cell_width(row.marker)
        label = row.label
        if cell_width(label) > available:
            label = fit_text(label, available - 1, ellipsis=self.style.ellipsis) + " "
        regions = [
            _Region(row.marker),
            _Region(_pad(label, available), flexible=True),
            _Region(self.opening),
            _Region(
                _progress_bar(row.current, row.total, self.bar, self.style.progress)
            ),
            _Region(self.closing),
            _Region(f" {row.current:>{self.digits}}/{row.total:<{self.digits}}"),
            _Region(_pad(row.unit, self.unit), flexible=True),
            _Region(row.percent.rjust(self.percent)),
        ]
        if self.rate:
            regions.append(_Region(_pad(row.rate, self.rate)))
        if self.elapsed:
            regions.append(_Region(row.elapsed.rjust(self.elapsed)))
        if self.eta and row.eta:
            regions.append(_Region(" " * (self.eta - row.eta_width) + row.eta))
        return _fit_regions(regions, self.columns, style=self.style)


def progress_lines(rows: list[ProgressRow], columns: int, style: Style) -> list[str]:
    """Align known totals and let standalone counters use the whole row."""
    if columns <= 0:
        return [""] * len(rows)
    bars = [row for row in rows if row.total is not None]
    layout = _BarLayout(bars, columns, style) if bars else None
    return [
        layout.render(row)
        if layout is not None and row.total is not None
        else _count_line(row, columns, style)
        for row in rows
    ]
