# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from dataclasses import dataclass
from math import ceil
from threading import RLock

from ansi_footer._validation import require_int, require_positive_int
from ansi_footer.segment import (
    cell_width,
    clip_text,
    contain_sgr,
    content_segment,
)
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._eta import eta_segments
from ansi_footer.widgets._elapsed import ElapsedTimer, format_eta
from ansi_footer.widgets._state import Stateful, StatusState


@dataclass(frozen=True)
class _ProgressRegion:
    text: str
    flexible: bool = False


def _progress_bar(percent: float, width: int, style: ProgressStyle) -> str:
    if percent <= 0:
        return style.empty.repeat(width)
    if percent >= 1:
        return style.filled.repeat(width)

    exact = percent * width
    filled = min(width, max(1, ceil(exact - 1e-12)))
    empty = width - filled
    return (
        style.filled.repeat(filled - 1)
        + style.head.render()
        + style.empty.repeat(empty)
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

    ellipsis = contain_sgr(style.ellipsis.render())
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
    candidate = f"{contain_sgr(fitted)}{ellipsis}"
    if cell_width(candidate) <= columns:
        return candidate
    return ellipsis


def _progress_bar_width(
    columns: int,
    *,
    before: str,
    after: str,
) -> int:
    best = 1
    low = 1
    high = columns
    while low <= high:
        candidate = (low + high) // 2
        candidate_columns = cell_width(f"{before}{' ' * candidate}{after}")
        if candidate_columns <= columns:
            best = candidate
            low = candidate + 1
        else:
            high = candidate - 1
    return best


def _eta_seconds(elapsed_seconds: float, current: int, total: int) -> float | None:
    remaining = total - current
    if remaining <= 0:
        return 0
    if current <= 0 or elapsed_seconds <= 0:
        return None
    return (elapsed_seconds / current) * remaining


def _percent_text(current: int, total: int) -> str:
    if current >= total:
        return "100%"
    return f"{(current * 100) // total}%"


def _require_current_in_range(current: int, total: int) -> None:
    if current < 0:
        raise ValueError("current must be greater than or equal to 0")
    if current > total:
        raise ValueError("current must be less than or equal to total")


def _require_amount_in_range(current: int, amount: int, total: int) -> None:
    if amount < 0:
        raise ValueError("amount must be greater than or equal to 0")
    if current + amount > total:
        raise ValueError("advance would exceed total")


class Progress:
    """Determinate progress widget.

    `label` and `unit` can be plain values or `Segment` instances. Use
    `Segment` to attach SGR formatting without embedding it in the text value.

    `show_marker` controls the state marker shown before a non-empty label.
    `show_elapsed` controls the right-side elapsed time counter.
    `show_eta` controls the estimated remaining time while the widget is
    running.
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
        self._state = Stateful(show_marker=show_marker)
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._lock = RLock()
        self._current = 0
        self._total = total
        self._show_percent = show_percent
        self._show_eta = show_eta
        self.update(current)

    @property
    def current(self) -> int:
        with self._lock:
            return self._current

    @property
    def total(self) -> int:
        with self._lock:
            return self._total

    @property
    def state(self) -> StatusState:
        with self._lock:
            return self._state.state

    def eta_seconds(self) -> float | None:
        with self._lock:
            current = self._current
            total = self._total
            elapsed_seconds = self._elapsed.elapsed_seconds()

        return _eta_seconds(elapsed_seconds, current, total)

    def update(self, current: int, /) -> None:
        with self._lock:
            self._state.require_running()
            current = require_int(current, "current")
            _require_current_in_range(current, self._total)
            self._current = current

    def advance(self, amount: int = 1) -> None:
        with self._lock:
            self._state.require_running()
            amount = require_int(amount, "amount")
            _require_amount_in_range(self._current, amount, self._total)
            self._current += amount

    def finish_as_success(self) -> None:
        with self._lock:
            self._state.finish_as_success()
            self._elapsed.stop()

    def finish_as_failure(self) -> None:
        with self._lock:
            self._state.finish_as_failure()
            self._elapsed.stop()

    def finish_as_interrupted(self) -> None:
        with self._lock:
            self._state.finish_as_interrupted()
            self._elapsed.stop()

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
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
            marker = self._state.marker_segment(
                style,
                animation_step=animation_step,
            )

        if columns <= 0:
            return [""]

        percent = current / total
        prefix: list[_ProgressRegion] = []
        if cell_width(label.render()) > 0:
            if marker is not None:
                prefix.extend(
                    [
                        _ProgressRegion(marker.render()),
                        _ProgressRegion(" "),
                    ]
                )
            prefix.extend(
                [
                    _ProgressRegion(label.render(), flexible=True),
                    _ProgressRegion(" "),
                ]
            )

        value_width = len(str(total))
        current_text = f"{current:>{value_width}}"
        suffix = [_ProgressRegion(f" {current_text}/{total}")]
        if cell_width(unit.render()) > 0:
            suffix.append(_ProgressRegion(" "))
            suffix.append(_ProgressRegion(unit.render(), flexible=True))
        if show_percent:
            percentage = _percent_text(current, total)
            percentage = f"{percentage:>4}"
            suffix.append(_ProgressRegion(f" {percentage}"))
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
        bar_width = _progress_bar_width(
            columns,
            before=f"{prefix_text}{style.progress.open.render()}",
            after=f"{style.progress.close.render()}{suffix_text}",
        )

        bar = _progress_bar(percent, bar_width, style.progress)
        regions = list(prefix)
        regions.extend(
            [
                _ProgressRegion(style.progress.open.render()),
                _ProgressRegion(bar),
                _ProgressRegion(style.progress.close.render()),
            ]
        )
        regions.extend(suffix)
        return [_fit_progress_regions(regions, columns, style=style)]
