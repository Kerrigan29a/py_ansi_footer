# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from collections.abc import Callable
from math import ceil, isfinite
from time import monotonic


Clock = Callable[[], float]


class ElapsedTimer:
    def __init__(
        self,
        *,
        show_elapsed: bool = True,
        clock: Clock | None = None,
    ) -> None:
        self._show_elapsed = show_elapsed
        self._clock = monotonic if clock is None else clock
        self._started_at = self._clock()
        self._finished_at: float | None = None

    def stop(self) -> None:
        if self._finished_at is None:
            self._finished_at = self._clock()

    def text(self) -> str:
        return self.text_for(self.elapsed_seconds())

    def text_for(self, seconds: float) -> str:
        if not self._show_elapsed:
            return ""
        return format_elapsed(int(max(0, seconds)))

    def elapsed_seconds(self) -> float:
        ended_at = self._finished_at if self._finished_at is not None else self._clock()
        return max(0, ended_at - self._started_at)


def format_elapsed(seconds: int) -> str:
    days, remainder = divmod(seconds, 24 * 60 * 60)
    hours, remainder = divmod(remainder, 60 * 60)
    minutes, seconds = divmod(remainder, 60)
    elapsed = f"{hours:02}:{minutes:02}:{seconds:02}"
    if days == 0:
        return elapsed
    return f"{days}d {elapsed}"


def format_eta(seconds: float | None) -> str:
    if seconds is None or seconds < 0 or not isfinite(seconds):
        return "--:--:--"
    return format_elapsed(ceil(seconds))
