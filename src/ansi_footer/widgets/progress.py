# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from dataclasses import dataclass
from typing import Optional

from ansi_footer._validation import require_non_negative_int, require_positive_int
from ansi_footer.segment import cell_width, clip_text, content_segment
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._elapsed import format_eta
from ansi_footer.widgets._eta import eta_segments
from ansi_footer.widgets._state import StatefulWidget


@dataclass(frozen=True)
class _ProgressRegion:
    text: str
    flexible: bool = False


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
    if columns <= 0:
        return ""

    full_text = "".join(region.text for region in regions)
    total_columns = cell_width(full_text)
    if total_columns <= columns:
        return f"{full_text}{' ' * (columns - total_columns)}"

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
    `show_eta` controls the remaining time estimate, which freezes on finish.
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
        with self._lock:
            current = self._current
            total = self._total
            elapsed_seconds = self._elapsed.elapsed_seconds()

        return _eta_seconds(elapsed_seconds, current, total)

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
        with self._lock:
            current = self._current
            total = self._total
            unit = self._unit
            label = self._label
            show_percent = self._show_percent
            show_eta = self._show_eta
            elapsed_seconds = self._elapsed.elapsed_seconds()
            elapsed = self._elapsed.text_for(elapsed_seconds)
            marker = self._marker_segment(style, animation_step)

        if columns <= 0:
            return [""]

        label_text = label.render()
        unit_text = unit.render()
        prefix: list[_ProgressRegion] = []
        if cell_width(label_text) > 0:
            if marker is not None:
                prefix.append(_ProgressRegion(marker.render()))
                prefix.append(_ProgressRegion(" "))
            prefix.append(_ProgressRegion(label_text, flexible=True))
            prefix.append(_ProgressRegion(" "))
        prefix.append(_ProgressRegion(style.progress.open.render()))

        value_width = len(str(total))
        suffix = [
            _ProgressRegion(style.progress.close.render()),
            _ProgressRegion(f" {current:>{value_width}}/{total}"),
        ]
        if cell_width(unit_text) > 0:
            suffix.append(_ProgressRegion(" "))
            suffix.append(_ProgressRegion(unit_text, flexible=True))
        if show_percent:
            suffix.append(_ProgressRegion(f" {current * 100 // total:3}%"))
        if show_eta:
            eta = format_eta(_eta_seconds(elapsed_seconds, current, total))
            suffix.append(_ProgressRegion(" "))
            suffix.extend(
                _ProgressRegion(segment.render())
                for segment in eta_segments(style.eta, eta)
            )
        if elapsed:
            suffix.append(_ProgressRegion(f" {elapsed}"))

        prefix_text = "".join(region.text for region in prefix)
        suffix_text = "".join(region.text for region in suffix)
        # A one-cell placeholder keeps the two sides separate during measurement.
        minimum_width = cell_width(f"{prefix_text} {suffix_text}")
        bar_width = 1 + max(0, columns - minimum_width)
        bar = _progress_bar(current, total, bar_width, style.progress)
        regions = [*prefix, _ProgressRegion(bar), *suffix]
        return [_fit_progress_regions(regions, columns, style=style)]
