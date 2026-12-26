# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Lay out immutable progress snapshots without reading live widgets."""

from dataclasses import dataclass
from typing import Optional

from ansi_footer.segment import cell_width, fit_text
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._state import StatusState


@dataclass(frozen=True)
class ProgressRow:
    """One progress snapshot with formatted labels and space reserved for ETA."""

    current: int
    total: Optional[int]
    state: StatusState
    remaining: Optional[float]
    started: bool
    count_text: str
    total_text: str
    marker: str
    label: str
    unit: str
    unit_required: bool
    percent: str
    rate: str
    elapsed: str
    eta: str
    eta_width: int

    def compact_value(self) -> str:
        """Keep a scaled quantity and its unit together even without a label."""
        if self.percent:
            return self.percent
        count = self.count_text.rjust(len(self.total_text))
        unit = self.unit if self.unit_required else ""
        return f" {count}/{self.total_text}{unit}"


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


def _pad(text: str, width: int) -> str:
    return text + " " * (width - cell_width(text))


def _count_line(row: ProgressRow, columns: int, style: Style) -> str:
    # Keep the count readable even when its label is long.
    number = row.count_text
    if len(number) > columns:
        return style.ellipsis.render()
    count = number + row.unit
    count_width = cell_width(count)
    if count_width > columns:
        return style.ellipsis.render() if row.unit_required else number
    label = row.marker + row.label
    text = label + count
    available = columns - cell_width(text)
    if available < 0:
        room = columns - count_width - 1
        if room < 1:
            return count
        return fit_text(label, room, ellipsis=style.ellipsis) + " " + count
    if not row.started:
        return text
    suffix = row.elapsed
    reserved = cell_width(suffix)
    if reserved > available:
        return text
    # A finished row hides its ETA but still reserves the same cells.
    if reserved + row.eta_width <= available:
        reserved += row.eta_width
        suffix += row.eta
    rate_width = cell_width(row.rate)
    if reserved + rate_width <= available:
        reserved += rate_width
        suffix = row.rate + suffix
    return _pad(text, columns - reserved) + suffix if suffix else text


class _BarLayout:
    """Column widths shared by the bars in one container for one frame."""

    def __init__(self, bars: list[ProgressRow], columns: int, style: Style) -> None:
        self.columns = columns
        self.style = style
        self.opening = style.progress.open.render()
        self.closing = style.progress.close.render()
        marker = max(cell_width(row.marker) for row in bars)
        self.label = max(cell_width(row.marker + row.label) for row in bars)
        if len(bars) > 1:
            # One long label must not push every sibling's bar off screen.
            self.label = min(self.label, max(marker + 1, columns // 2))
        self.count_width = max(len(row.total_text) for row in bars)
        self.unit = max(cell_width(row.unit) for row in bars)
        self.percent = max(len(row.percent) for row in bars)
        self.rate = max(cell_width(row.rate) for row in bars)
        self.elapsed = max(len(row.elapsed) for row in bars)
        self.eta = max(row.eta_width for row in bars)

        available = columns - cell_width(self.opening + self.closing)
        field_budget = available - 1  # Reserve one cell for the track.
        ratio_width = 2 * self.count_width + len(" /")
        suffix_budget = (
            field_budget - self.label - ratio_width - self.unit - self.percent
        )

        # Drop rate first, then ETA, then elapsed time.
        if self.rate + self.eta + self.elapsed > suffix_budget:
            self.rate = 0
        if self.eta + self.elapsed > suffix_budget:
            self.eta = 0
        if self.elapsed > suffix_budget:
            self.elapsed = 0

        # If even the untimed row is too wide, keep units for scaled counts.
        if suffix_budget < 0:
            self.unit = max(
                cell_width(row.unit) if row.unit_required else 0 for row in bars
            )

        # A requested percentage can stand in for the ratio. Siblings
        # without percentages keep their own counts in the same column.
        self.numbers = ratio_width + self.unit + self.percent
        self.compact = self.percent > 0 and self.label + self.numbers > field_budget
        if self.compact:
            self.numbers = max(cell_width(row.compact_value()) for row in bars)
        self.label = min(self.label, field_budget - self.numbers)
        if self.label <= marker:
            self.label = 0

        suffix_width = self.rate + self.eta + self.elapsed
        self.bar = available - self.label - self.numbers - suffix_width

    def _minimal(self, row: ProgressRow) -> str:
        """Fit one complete value when there is no room for a shared bar."""
        assert row.total is not None
        value = row.compact_value().lstrip(" ")
        if cell_width(value) <= self.columns:
            return value
        if row.label and cell_width(row.marker) < self.columns:
            return fit_text(
                row.marker + row.label.rstrip(" "),
                self.columns,
                ellipsis=self.style.ellipsis,
            )
        width = self.columns - cell_width(self.opening + self.closing) - 1
        if row.marker or width < 1:
            return self.style.ellipsis.render()
        track = _progress_bar(row.current, row.total, width, self.style.progress)
        return self.opening + track + self.closing + self.style.ellipsis.render()

    def render(self, row: ProgressRow) -> str:
        """Place one measured row, keeping the count and timers atomic."""
        assert row.total is not None
        if self.bar < 1:
            return self._minimal(row)

        label = ""
        if self.label:
            room = self.label - cell_width(row.marker)
            label = row.marker + fit_text(
                row.label.rstrip(" "), room - 1, ellipsis=self.style.ellipsis
            )
        track = _progress_bar(row.current, row.total, self.bar, self.style.progress)
        line = _pad(label, self.label) + self.opening + track + self.closing
        if self.compact:
            value = row.compact_value()
            return line + " " * (self.numbers - cell_width(value)) + value

        line += f" {row.count_text:>{self.count_width}}/{row.total_text:<{self.count_width}}"
        if self.unit:
            unit = row.unit if cell_width(row.unit) <= self.unit else ""
            line += _pad(unit, self.unit)
        line += row.percent.rjust(self.percent)
        if not row.started:
            return line.rstrip(" ")
        if self.rate:
            line += _pad(row.rate, self.rate)
        if self.elapsed:
            line += row.elapsed.rjust(self.elapsed)
        if self.eta and row.eta:
            line += " " * (self.eta - row.eta_width) + row.eta
        return line.rstrip(" ")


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
