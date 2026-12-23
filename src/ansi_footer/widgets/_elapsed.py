# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Measure monotonic durations and format elapsed and remaining time."""

from math import ceil, isfinite
from time import monotonic
from typing import Optional

from ansi_footer.style import EtaStyle


class ElapsedTimer:
    """Read a monotonic clock until the task records an outcome."""

    def __init__(self, *, show_elapsed: bool) -> None:
        self._show_elapsed = show_elapsed
        self._started_at = monotonic()
        self._finished_at: Optional[float] = None

    def stop(self) -> None:
        if self._finished_at is None:
            self._finished_at = monotonic()

    def text(self) -> str:
        return self.text_for(self.elapsed_seconds())

    def text_for(self, seconds: float) -> str:
        if not self._show_elapsed:
            return ""
        return format_elapsed(int(max(0, seconds)))

    def elapsed_seconds(self) -> float:
        ended_at = self._finished_at if self._finished_at is not None else monotonic()
        return max(0, ended_at - self._started_at)


def format_elapsed(seconds: int) -> str:
    days, remainder = divmod(seconds, 24 * 60 * 60)
    hours, remainder = divmod(remainder, 60 * 60)
    minutes, seconds = divmod(remainder, 60)
    elapsed = f"{hours:02}:{minutes:02}:{seconds:02}"
    if days == 0:
        return elapsed
    return f"{days}d {elapsed}"


def format_eta(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0 or not isfinite(seconds):
        return "--:--:--"
    return format_elapsed(ceil(seconds))


def render_eta(seconds: Optional[float], style: EtaStyle) -> str:
    """Render the complete estimate shared by progress bars and group headers."""
    return (
        style.open.render()
        + style.symbol.render()
        + " "
        + format_eta(seconds)
        + style.close.render()
    )
