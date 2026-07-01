# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from math import ceil
from threading import RLock

from ansi_footer._validation import require_int, require_positive_int
from ansi_footer.span import Span, _content_span, fit_spans
from ansi_footer.style import ProgressStyle, Style
from ansi_footer.widgets._eta import eta_spans, eta_width
from ansi_footer.widgets._elapsed import ElapsedTimer, format_eta
from ansi_footer.widgets._state import Stateful, StatusState


def _progress_prefix_width(
    label: Span,
    marker_width: int,
) -> int:
    return marker_width + 1 + label.visible_width()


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

    `label` and `unit` can be plain values or `Span` instances. Use `Span` when
    caller text contains ANSI styling or characters whose terminal width differs
    from Python string length.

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
        show_percent: bool = False,
        show_eta: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        total = require_positive_int(total, "total")

        self._label = _content_span(label)
        self._unit = _content_span(unit)
        self._state = Stateful()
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

    def view(self, columns: int, style: Style) -> list[str]:
        with self._lock:
            current = self._current
            total = self._total
            unit = self._unit
            label = self._label
            show_percent = self._show_percent
            show_eta = self._show_eta
            elapsed_seconds = self._elapsed.elapsed_seconds()
            elapsed = self._elapsed.text_for(elapsed_seconds)
            marker = self._state.marker_span(style)
            marker_width = self._state.marker_width(style)

        if columns <= 0:
            return [""]

        percent = current / total
        prefix: list[Span] = []
        label_visible_width = label.visible_width()
        prefix_width = _progress_prefix_width(label, marker_width) + 1
        if label_visible_width > 0:
            prefix = [
                marker,
                Span(" ", width=1),
                label,
                Span(" ", width=1),
            ]
        else:
            prefix_width = 0
        value_width = len(str(total))
        current_text = f"{current:>{value_width}}"
        suffix = [
            Span(f" {current_text}/{total}", width=1 + value_width + 1 + value_width)
        ]
        suffix_width = 1 + value_width + 1 + value_width
        unit_visible_width = unit.visible_width()
        if unit_visible_width > 0:
            suffix.append(Span(" ", width=1))
            suffix.append(unit)
            suffix_width += 1 + unit_visible_width
        if show_percent:
            percentage = _percent_text(current, total)
            percentage = f"{percentage:>4}"
            suffix.append(Span(f" {percentage}", width=1 + len(percentage)))
            suffix_width += 1 + len(percentage)
        if show_eta:
            eta = format_eta(_eta_seconds(elapsed_seconds, current, total))
            suffix.append(Span(" ", width=1))
            suffix.extend(eta_spans(style.eta, eta))
            suffix_width += 1 + eta_width(style.eta, eta)
        if elapsed:
            suffix.append(Span(f" {elapsed}", width=1 + len(elapsed)))
            suffix_width += 1 + len(elapsed)
        available_width = (
            columns
            - prefix_width
            - suffix_width
            - style.progress.open.visible_width()
            - style.progress.close.visible_width()
        )
        bar_width = max(1, available_width)

        bar = _progress_bar(percent, bar_width, style.progress)
        spans = [
            *prefix,
            style.progress.open,
            Span(bar, width=bar_width),
            style.progress.close,
            *suffix,
        ]
        return [fit_spans(spans, columns, ellipsis=style.ellipsis)]
