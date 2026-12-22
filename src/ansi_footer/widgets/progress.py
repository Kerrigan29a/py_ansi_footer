# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from dataclasses import dataclass
from typing import Optional

from ansi_footer._validation import require_non_negative_int, require_positive_int
from ansi_footer.segment import (
    cell_width,
    clip_text,
    content_segment,
    fit_text,
    render_segments,
)
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._elapsed import format_eta
from ansi_footer.widgets._eta import eta_segments
from ansi_footer.widgets._state import StatefulWidget, StatusState


@dataclass(frozen=True)
class _ProgressRegion:
    text: str
    flexible: bool = False


@dataclass(frozen=True)
class _ProgressRow:
    current: int
    total: int
    marker: str
    label: str
    unit: str
    percent: str
    elapsed: str
    eta: str
    eta_width: int


def _progress_bar(current: int, total: int, width: int, style: ProgressStyle) -> str:
    if current == 0:
        return style.empty.repeat(width)
    if current == total:
        return style.filled.repeat(width)

    # Round up partial cells without losing precision for large totals.
    filled = (current * width + total - 1) // total
    return (
        style.filled.repeat(filled - 1)
        + style.head.render()
        + style.empty.repeat(width - filled)
    )


def _fit_progress_regions(
    regions: list[_ProgressRegion],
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


def _eta_seconds(elapsed_seconds: float, current: int, total: int) -> Optional[float]:
    remaining = total - current
    if remaining <= 0:
        return 0
    if current <= 0 or elapsed_seconds <= 0:
        return None
    return (elapsed_seconds / current) * remaining


def _pad(text: str, width: int) -> str:
    return text + " " * (width - cell_width(text))


def _progress_lines(rows: list[_ProgressRow], columns: int, style: Style) -> list[str]:
    if columns <= 0:
        return [""] * len(rows)

    opening = style.progress.open.render()
    closing = style.progress.close.render()
    label_width = max(cell_width(row.marker + row.label) for row in rows)
    if len(rows) > 1:
        # A long label must not push every sibling's bar off screen.
        marker_width = max(cell_width(row.marker) for row in rows)
        label_width = min(label_width, max(marker_width + 1, columns // 2))
    digits = len(str(max(row.total for row in rows)))
    unit_width = max(cell_width(row.unit) for row in rows)
    percent_width = max(len(row.percent) for row in rows)
    elapsed_width = max(len(row.elapsed) for row in rows)
    eta_width = max(row.eta_width for row in rows)

    # Keep one bar cell. Drop whole timers, starting with the ETA.
    fixed_width = (
        label_width
        + cell_width(opening)
        + cell_width(closing)
        + 2 * digits
        + len(" /")
        + unit_width
        + percent_width
    )
    bar_width = max(1, columns - fixed_width)
    if eta_width + elapsed_width >= bar_width:
        eta_width = 0
    if elapsed_width >= bar_width:
        elapsed_width = 0
    bar_width -= eta_width + elapsed_width

    lines = []
    for row in rows:
        available = label_width - cell_width(row.marker)
        label = row.label
        if cell_width(label) > available:
            label = fit_text(label, available - 1, ellipsis=style.ellipsis) + " "
        regions = [
            _ProgressRegion(row.marker),
            _ProgressRegion(_pad(label, available), flexible=True),
            _ProgressRegion(opening),
            _ProgressRegion(
                _progress_bar(row.current, row.total, bar_width, style.progress)
            ),
            _ProgressRegion(closing),
            _ProgressRegion(f" {row.current:>{digits}}/{row.total:<{digits}}"),
            _ProgressRegion(_pad(row.unit, unit_width), flexible=True),
            _ProgressRegion(row.percent.rjust(percent_width)),
        ]
        if elapsed_width:
            regions.append(_ProgressRegion(row.elapsed.rjust(elapsed_width)))
        if eta_width and row.eta:
            padding = " " * (eta_width - row.eta_width)
            regions.append(_ProgressRegion(padding + row.eta))
        lines.append(_fit_progress_regions(regions, columns, style=style))
    return lines


def _validate_current(current: int, total: int) -> int:
    current = require_non_negative_int(current, "current")
    if current > total:
        raise ValueError("current must be less than or equal to total")
    return current


class Progress(StatefulWidget):
    """Determinate progress widget.

    `label` and `unit` can be plain values or `Segment` instances. Use
    `Segment` to attach SGR formatting without embedding it in the text value.

    `show_marker` controls the state marker shown before a non-empty label.
    `show_elapsed` controls the right-side elapsed time counter.
    `show_eta` places the estimate after elapsed time. The bar keeps its width
    when the estimate disappears on finish.
    """

    def __init__(
        self,
        *,
        label: object = "",
        total: int,
        current: int = 0,
        unit: object = "",
        show_marker: bool = True,
        show_percent: bool = False,
        show_eta: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        total = require_positive_int(total, "total")

        self._label = content_segment(label)
        self._unit = content_segment(unit)
        super().__init__(show_marker=show_marker, show_elapsed=show_elapsed)
        self._total = total
        self._current = _validate_current(current, total)
        self._show_percent = show_percent
        self._show_eta = show_eta

    @property
    def current(self) -> int:
        with self._lock:
            return self._current

    @property
    def total(self) -> int:
        with self._lock:
            return self._total

    def eta_seconds(self) -> Optional[float]:
        """Return the remaining time, or None if unknown or finished."""
        with self._lock:
            if self._state is not StatusState.RUNNING:
                return None
            return _eta_seconds(
                self._elapsed.elapsed_seconds(), self._current, self._total
            )

    def update(self, current: int, /) -> None:
        with self._lock:
            self._require_running()
            self._current = _validate_current(current, self._total)

    def advance(self, amount: int = 1) -> None:
        with self._lock:
            self._require_running()
            amount = require_non_negative_int(amount, "amount")
            if self._current + amount > self._total:
                raise ValueError("advance would exceed total")
            self._current += amount

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        return _progress_lines([self._row(style, animation_step)], columns, style)

    def _row(self, style: Style, animation_step: Optional[int]) -> _ProgressRow:
        with self._lock:
            current = self._current
            total = self._total
            unit = self._unit
            label = self._label
            show_percent = self._show_percent
            show_eta = self._show_eta
            running = self._state is StatusState.RUNNING
            elapsed_seconds = self._elapsed.elapsed_seconds()
            elapsed = self._elapsed.text_for(elapsed_seconds)
            marker = self._marker_segment(style, animation_step)

        label_text = label.render()
        unit_text = unit.render()
        marker_text = ""
        if cell_width(label_text) > 0:
            if marker is not None:
                marker_text = marker.render()
                label_text = " " + label_text
            label_text += " "
        else:
            label_text = ""

        eta_text = ""
        if show_eta:
            eta = format_eta(_eta_seconds(elapsed_seconds, current, total))
            eta_text = " " + render_segments(eta_segments(style.eta, eta))

        return _ProgressRow(
            current=current,
            total=total,
            marker=marker_text,
            label=label_text,
            unit=f" {unit_text}" if cell_width(unit_text) else "",
            percent=f" {current * 100 // total:3}%" if show_percent else "",
            elapsed=f" {elapsed}" if elapsed else "",
            eta=eta_text if running else "",
            eta_width=cell_width(eta_text),
        )
