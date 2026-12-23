# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Measure monotonic durations and format elapsed and remaining time."""

from math import ceil, isfinite
from time import monotonic
from typing import Optional

from ansi_footer.style import EtaStyle


class ElapsedTimer:
    """Measure a single span of work, excluding time in the queue."""

    def __init__(self, *, show_elapsed: bool) -> None:
        self._show_elapsed = show_elapsed
        self._started_at: Optional[float] = None
        self._finished_at: Optional[float] = None

    def start(self) -> None:
        self._started_at = monotonic()

    def stop(self) -> None:
        if self._started_at is not None and self._finished_at is None:
            self._finished_at = monotonic()

    def text(self) -> str:
        seconds = self.elapsed_seconds()
        return self.text_for(seconds) if seconds is not None else ""

    def text_for(self, seconds: float) -> str:
        if not self._show_elapsed:
            return ""
        return format_elapsed(seconds)

    def elapsed_seconds(self) -> Optional[float]:
        if self._started_at is None:
            return None
        ended_at = self._finished_at if self._finished_at is not None else monotonic()
        return max(0, ended_at - self._started_at)


def format_elapsed(seconds: float) -> str:
    """Format completed seconds as `HH:MM:SS`, adding days when needed.

    Pass a nonnegative, finite `int` or `float`. A negative or nonfinite
    duration raises `ValueError`. Booleans and other types raise `TypeError`.
    Add durations before formatting to keep fractional seconds across attempts.

        >>> from ansi_footer import format_elapsed
        >>> format_elapsed(0.6 + 0.6)
        '00:00:01'
        >>> format_elapsed(86401)
        '1d 00:00:01'
    """
    return _format_duration(seconds, round_up=False)


def format_eta(seconds: Optional[float]) -> str:
    """Round remaining seconds up and return the time without a label.

    Pass `None` for an unknown estimate. Other values follow the same input
    rules as `format_elapsed`. A positive fraction never displays as zero.

        >>> from ansi_footer import format_eta
        >>> format_eta(0.2)
        '00:00:01'
        >>> format_eta(None)
        '--:--:--'
    """
    if seconds is None:
        return "--:--:--"
    return _format_duration(seconds, round_up=True)


def _format_duration(seconds: float, *, round_up: bool) -> str:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError("seconds must be an int or float")
    if seconds < 0 or (isinstance(seconds, float) and not isfinite(seconds)):
        raise ValueError("seconds must be finite and nonnegative")
    whole = ceil(seconds) if round_up else int(seconds)
    days, remainder = divmod(whole, 24 * 60 * 60)
    hours, remainder = divmod(remainder, 60 * 60)
    minutes, seconds = divmod(remainder, 60)
    elapsed = f"{hours:02}:{minutes:02}:{seconds:02}"
    if days == 0:
        return elapsed
    return f"{days}d {elapsed}"


def render_eta(seconds: Optional[float], style: EtaStyle) -> str:
    """Render the complete estimate shared by progress bars and group headers."""
    return (
        style.open.render()
        + style.symbol.render()
        + " "
        + format_eta(seconds)
        + style.close.render()
    )
