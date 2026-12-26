# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Track counts, elapsed time and estimates for a single task."""

from typing import Literal, Optional, Union

from ansi_footer._validation import (
    finite_ratio,
    require_non_negative_int,
    require_positive_int,
    validate_eta_seconds,
)
from ansi_footer.segment import cell_width, content_segment
from ansi_footer.style import Style
from ansi_footer.widgets._bars import ProgressRow, progress_lines
from ansi_footer.widgets._elapsed import render_eta
from ansi_footer.widgets._state import StatefulWidget, StatusState

_Eta = Union[float, None, Literal["auto"]]


def _validate_eta(value: object) -> _Eta:
    if type(value) is str and value == "auto":
        return "auto"
    return validate_eta_seconds(value)


def _estimates(
    current: int,
    total: Optional[int],
    initial: int,
    elapsed: Optional[float],
    eta: _Eta,
) -> tuple[Optional[float], Optional[float]]:
    """Measure speed from the counter and select the ETA for the same update."""
    if elapsed is None:
        return None, None
    processed = current - initial
    rate = finite_ratio(processed, elapsed) if processed > 0 else None
    if current == total:
        return rate, 0
    if eta != "auto":
        return rate, eta
    return rate, finite_ratio(total - current, rate) if total is not None else None


def _format_rate(rate: Optional[float], unit: str, *, scale_bytes: bool) -> str:
    if scale_bytes and rate is not None:
        scale, unit = _byte_scale(rate)
        rate /= scale
    if rate is None:
        value = "--.-"
    elif rate < 0.1:
        value = "<0.1"
    else:
        value = f"{rate:.1f}"
    return f" {value:>6}{unit}/s"


def _byte_scale(size: float) -> tuple[int, str]:
    """Choose a binary unit for a byte count or a rate in bytes per second."""
    scale = 1
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB", "ZiB"):
        if size < scale * 1024:
            return scale, f" {unit}"
        scale *= 1024
    return scale, " YiB"


def _format_count(count: int, scale: int) -> str:
    if scale == 1:
        return str(count)
    # Round to the nearest tenth without converting large integers to floats.
    tenths = (count * 10 + scale // 2) // scale
    whole, fraction = divmod(tenths, 10)
    return f"{whole}.{fraction}"


def _validate_current(current: int, total: Optional[int]) -> int:
    current = require_non_negative_int(current, "current")
    if total is not None and current > total:
        raise ValueError("current must be less than or equal to total")
    return current


class Progress(StatefulWidget):
    """Track a count and draw a bar once the total is known.

    A new bar is pending. Call `start()` when the work begins. Supply a
    positive integer `total`, or use `total=None` and call `set_total()`
    when the size is known. Both stages share the count and timer.
    Counters accept plain non-negative integers, excluding booleans.
    Reaching the total leaves the state unchanged. Record exactly one outcome
    with a `finish_as_*` method. Later updates raise `RuntimeError`.

    `label` and `unit` can be plain values or `Segment` instances. Use
    `Segment` to attach SGR formatting without embedding it in the text value.
    Pass the count already completed as `current` when resuming work. Only
    progress made since `start()` contributes to the estimated speed.

    Set `scale_bytes=True` to report raw bytes and display binary units.
    The count and total share a unit based on the total, or on the count
    until the total is known. Byte counts remain integers. KiB through YiB
    show one decimal place. The measured speed selects its own unit.
    A nonempty `unit` with `scale_bytes=True` raises `ValueError`.

    `show_marker` controls the state marker shown before a non-empty label.
    `show_percent` shows whole percentages, rounded down, for known totals.
    `show_elapsed` controls the right-side elapsed time counter.
    `show_rate` displays the average number of units per second in this session.
    `show_eta` places the estimate after elapsed time. A counter without a
    total can display an estimate supplied with `update()` or `advance()`.
    When the task finishes, the row hides the ETA and reserves its space
    to keep the bar and elapsed time aligned.
    """

    def __init__(
        self,
        *,
        label: object = "",
        total: Optional[int],
        current: int = 0,
        unit: object = "",
        scale_bytes: bool = False,
        show_marker: bool = True,
        show_percent: bool = False,
        show_rate: bool = False,
        show_eta: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        if total is not None:
            total = require_positive_int(total, "total")

        self._label = content_segment(label)
        self._unit = content_segment(unit)
        if scale_bytes and self._unit.text:
            raise ValueError("scale_bytes cannot be combined with a nonempty unit")
        self._scale_bytes = scale_bytes
        super().__init__(show_marker=show_marker, show_elapsed=show_elapsed)
        self._total = total
        self._initial = _validate_current(current, total)
        self._current = self._initial
        self._eta: _Eta = "auto"
        self._show_percent = show_percent
        self._show_rate = show_rate
        self._show_eta = show_eta

    @property
    def current(self) -> int:
        """Return the completed count, including work done before construction."""
        with self._lock:
            return self._current

    @property
    def total(self) -> Optional[int]:
        """Return the target count, or `None` until the size is known."""
        with self._lock:
            return self._total

    def set_total(self, total: int) -> None:
        """Set a previously unknown total, keeping the count and start time.

        Automatic estimates can now use the remaining count. A supplied
        estimate still applies unless the count has reached the new total.
        A non-positive value or a total below `current` raises `ValueError`.
        A known total or a finished task raises `RuntimeError`.
        """
        with self._lock:
            self._require_open()
            if self._total is not None:
                raise RuntimeError("total is already known")
            total = require_positive_int(total, "total")
            _validate_current(self._current, total)
            self._total = total

    def eta_seconds(self) -> Optional[float]:
        """Estimate remaining seconds even when the displayed ETA is hidden.

        Return the estimate supplied with the latest count or the automatic
        estimate based on measured speed. A running task at the target
        returns zero even if a different estimate was supplied. Pending
        or finished tasks and unknown estimates return `None`.

            >>> from ansi_footer import Progress
            >>> files = Progress(total=None).start()
            >>> files.update(12, eta_seconds=99)
            >>> files.eta_seconds()
            99.0
            >>> files.set_total(12)
            >>> assert files.eta_seconds() == 0
            >>> files.finish_as_success()
            >>> files.eta_seconds() is None
            True
        """
        with self._lock:
            if self._state is not StatusState.RUNNING:
                return None
            _, eta = _estimates(
                self._current,
                self._total,
                self._initial,
                self._elapsed.elapsed_seconds(),
                self._eta,
            )
            return eta

    def update(
        self, current: int, /, *, label: object = None, eta_seconds: _Eta = "auto"
    ) -> None:
        """Set the count, optional label and remaining time in one snapshot.

        The count must be between zero and the known total, if any. Pass
        text or a `Segment` as `label`, an empty string to clear it, or
        `None` to leave it alone. While pending, the new count becomes the
        starting offset. Once running, the timer and offset stay intact.

        For `eta_seconds`, pass a finite nonnegative duration, `None` for an
        unknown estimate or `"auto"` (the default) to use the measured rate.
        A supplied value stays fixed across redraws. Omitting it on the next
        `update()` or `advance()` restores automatic estimation. At the target,
        a running task always reports zero seconds remaining.

            >>> from ansi_footer import Progress
            >>> check = Progress(label="Run offline · lean", total=2).start()
            >>> check.update(1, label="Run offline · lake")
            >>> check.current
            1
            >>> check.update(1, eta_seconds=42)
            >>> check.eta_seconds()
            42.0
        """
        eta = _validate_eta(eta_seconds)
        replacement = self._prepare_content(label) if label is not None else None
        with self._lock:
            self._require_open()
            self._set_current(_validate_current(current, self._total), eta)
            if replacement is not None:
                self._label = replacement

    def advance(self, amount: int = 1, *, eta_seconds: _Eta = "auto") -> None:
        """Add units and set the ETA atomically, using the same options as `update()`.

        Exceeding the total raises `ValueError`.
        """
        eta = _validate_eta(eta_seconds)
        with self._lock:
            self._require_open()
            amount = require_non_negative_int(amount, "amount")
            if self._total is not None and self._current + amount > self._total:
                raise ValueError("advance would exceed total")
            self._set_current(self._current + amount, eta)

    def _set_current(self, current: int, eta: _Eta) -> None:
        self._current = current
        self._eta = eta
        if self._state is StatusState.PENDING:
            self._initial = current

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Render a count or a bar in the available terminal columns."""
        return progress_lines([self._row(style, animation_step)], columns, style)

    def _row(self, style: Style, animation_step: Optional[int]) -> ProgressRow:
        with self._lock:
            current = self._current
            total = self._total
            initial = self._initial
            eta = self._eta
            label = self._label
            state = self._state
            elapsed_seconds = self._elapsed.elapsed_seconds()
            marker = self._marker_segment(style, animation_step)

        # Measure the timer columns even before the first active frame.
        elapsed = self._elapsed.text_for(elapsed_seconds or 0)
        rate, remaining = _estimates(current, total, initial, elapsed_seconds, eta)
        label_text = label.render()
        scale = 1
        if self._scale_bytes:
            scale, unit_text = _byte_scale(total if total is not None else current)
        else:
            unit_text = self._unit.render()
            unit_text = f" {unit_text}" if cell_width(unit_text) else ""
        marker_text = ""
        if cell_width(label_text) > 0:
            if marker is not None:
                marker_text = marker.render()
                label_text = " " + label_text
            label_text += " "
        else:
            label_text = ""

        eta_text = ""
        if self._show_eta and (total is not None or eta != "auto"):
            eta_text = " " + render_eta(remaining, style.eta)

        return ProgressRow(
            current=current,
            total=total,
            state=state,
            remaining=remaining if state is StatusState.RUNNING else None,
            started=elapsed_seconds is not None,
            count_text=_format_count(current, scale),
            total_text=_format_count(total, scale) if total is not None else "",
            marker=marker_text,
            label=label_text,
            unit=unit_text,
            unit_required=self._scale_bytes,
            percent=f" {current * 100 // total:3}%"
            if self._show_percent and total is not None
            else "",
            rate=_format_rate(rate, unit_text, scale_bytes=self._scale_bytes)
            if self._show_rate
            else "",
            elapsed=f" {elapsed}" if elapsed else "",
            eta=eta_text if state is StatusState.RUNNING else "",
            eta_width=cell_width(eta_text),
        )
