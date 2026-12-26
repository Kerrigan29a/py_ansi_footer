# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Estimate remaining seconds from work reported by the application.

Construct one estimator per task when work starts. Call `update` with
cumulative counts on the thread that collects results. Pass the returned
seconds to `Progress.update` or use them independently of a terminal.
An estimate of `None` means unknown. Reaching the total returns zero.

Counts are integers. The rate estimators accept a starting `current`
for resumed work. A count outside the starting count and total, or a
decrease, raises `ValueError`. A non-integer count raises `TypeError`.
The optional `clock` returns monotonic seconds, starting at construction.
"""

from collections import deque
from collections.abc import Callable
from math import expm1, inf, isfinite, log, sqrt, tanh
from time import monotonic
from typing import Optional

from ansi_footer._validation import (
    finite_ratio,
    require_non_negative_int,
    require_positive_int,
    require_seconds,
)

__all__ = [
    "AverageRateEstimator",
    "MovingAverageEstimator",
    "ExponentialMovingAverageEstimator",
    "MeanRevertingRateEstimator",
    "LinearCostEstimator",
]

_NANOSECONDS = 1_000_000_000


def _positive_seconds(value: float, name: str) -> float:
    seconds = require_seconds(value, name)
    if seconds == 0:
        raise ValueError(f"{name} must be positive")
    return seconds


class _Run:
    """Keep the clock and cumulative count at the last accepted observation."""

    def __init__(self, total: int, current: int, clock: Callable[[], float]) -> None:
        self._total = require_positive_int(total, "total")
        self._initial = self._current = require_non_negative_int(current, "current")
        self._timed_count = current
        if current > total:
            raise ValueError("current must not exceed total")
        self._clock = clock
        self._started_at = self._last_report_at = clock()
        if not isfinite(self._started_at):
            raise ValueError("clock must return finite seconds")

    def sample(self, current: int) -> tuple[float, int, int]:
        """Return elapsed seconds, work since construction and work left."""
        require_non_negative_int(current, "current")
        if not self._current <= current <= self._total:
            raise ValueError("current must not decrease or exceed total")
        now = self._clock()
        elapsed = now - self._started_at
        if now < self._last_report_at or not isfinite(elapsed):
            raise ValueError("clock must return finite, nondecreasing seconds")
        self._last_report_at = now
        self._current = current
        return elapsed, current - self._initial, self._total - current

    def interval(self, current: int) -> tuple[float, Optional[float], int]:
        """Carry same-tick work forward until a rate can be measured."""
        previous = self._last_report_at
        _, _, left = self.sample(current)
        dt = self._last_report_at - previous
        rate = finite_ratio(current - self._timed_count, dt)
        if dt > 0:
            self._timed_count = current
        return dt, rate, left


class AverageRateEstimator:
    """Use all work completed since construction to estimate the remaining time.

    Choose a unit proportional to the work. For a transfer you can report
    bytes here while displaying files in the progress bar.

        >>> times = iter([0.0, 2.0])
        >>> estimate = AverageRateEstimator(total=100, current=40, clock=lambda: next(times))
        >>> estimate.update(60)
        4.0
    """

    def __init__(
        self, *, total: int, current: int = 0, clock: Callable[[], float] = monotonic
    ) -> None:
        self._run = _Run(total, current, clock)

    def update(self, current: int) -> Optional[float]:
        """Return remaining seconds, or `None` until a positive rate is known."""
        elapsed, done, left = self._run.sample(current)
        rate = finite_ratio(done, elapsed)
        return finite_ratio(left, rate) if left else 0.0


class MovingAverageEstimator:
    """Measure work completed over the most recent `window` seconds.

    Use a finite positive window. Until it fills, use all elapsed time.
    Interpolate between reports at the start of the window, assuming a
    constant rate between them. Dense reports share history points to
    bound memory even at high update rates.

        >>> times = iter([0.0, 5.0, 10.0])
        >>> estimate = MovingAverageEstimator(total=100, window=5, clock=lambda: next(times))
        >>> estimate.update(50)
        5.0
        >>> estimate.update(60)
        20.0
    """

    def __init__(
        self,
        *,
        total: int,
        window: float,
        current: int = 0,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._window = _positive_seconds(window, "window")
        self._run = _Run(total, current, clock)
        self._points = deque([(0.0, 0)])
        self._last_advance = (0.0, 0)

    def update(self, current: int) -> Optional[float]:
        """Estimate from the recent rate. A window with no work returns `None`."""
        elapsed, done, left = self._run.sample(current)
        if not left:
            return 0.0

        # A report can advance the count before the first clock tick.
        point = (elapsed, done)
        last_advance_at, previous_done = self._last_advance
        if done > previous_done:
            self._last_advance = point
        if not elapsed:
            return None

        start = max(0.0, elapsed - self._window)
        points = self._points
        # Merging dense reports must never extend the life of a burst.
        # Once it expires, interpolate new work from the last report only.
        if elapsed - last_advance_at >= self._window:
            last_report_at = points[-1][0]
            points.clear()
            points.append((last_report_at, previous_done))

        # Coalesce interior points in dense runs. Always retain the latest
        # endpoint in case the next observation comes after a long pause.
        if len(points) > 1 and (
            points[-1][0] == elapsed or elapsed - points[-2][0] < self._window / 256
        ):
            points.pop()
        points.append(point)
        while len(points) > 1 and points[1][0] <= start:
            points.popleft()
        t0, n0 = points[0]
        work: float = done - n0
        if start > t0:
            t1, n1 = points[1]
            fraction = (t1 - start) / (t1 - t0)
            try:
                work = (done - n1) + (n1 - n0) * fraction
            except OverflowError:
                return None
        rate = finite_ratio(work, elapsed - start)
        return finite_ratio(left, rate)


class ExponentialMovingAverageEstimator:
    """Smooth the rate with a time-based exponential moving average.

    The first measured rate initializes the average. After `half_life`
    seconds, that average contributes half the weight, regardless of how
    often the application reports work. Use a finite positive half-life.

        >>> times = iter([0.0, 5.0, 10.0])
        >>> estimate = ExponentialMovingAverageEstimator(
        ...     total=120, half_life=5, clock=lambda: next(times)
        ... )
        >>> estimate.update(50)
        7.0
        >>> estimate.update(60)
        10.0
    """

    def __init__(
        self,
        *,
        total: int,
        half_life: float,
        current: int = 0,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._half_life = _positive_seconds(half_life, "half_life")
        self._run = _Run(total, current, clock)
        self._rate: Optional[float] = None

    def update(self, current: int) -> Optional[float]:
        """Blend the last interval's rate into the estimate when time advances."""
        dt, rate, left = self._run.interval(current)
        if dt > 0:
            if self._rate is None or rate is None:
                self._rate = rate
            else:
                weight = -expm1(-log(2) * dt / self._half_life)
                self._rate = (1 - weight) * self._rate + weight * rate
        return finite_ratio(left, self._rate) if left else 0.0


def _mean_crossing(
    left: int, rate: float, mean: float, scale: float
) -> Optional[float]:
    """Find when the expected work reaches the remaining count."""
    steady = finite_ratio(left, mean)
    if steady is None or rate == mean:
        return steady
    seconds = left / rate if rate else inf
    if rate < mean:
        # Starting from rest, work grows quadratically at first. Even a
        # long task loses at most one time scale to the initial stall.
        delay = min(scale, sqrt(steady) * sqrt(scale) * sqrt(2))
        seconds = min(seconds, steady + delay)
    if not isfinite(seconds):
        return None

    # Newton's method. The slope of total work is the rate at the horizon.
    for _ in range(32):
        x = seconds / scale
        gain = -expm1(-x)
        recent = gain / x if x else 1.0
        # Avoid cancellation in 1 - recent when recovery has barely begun.
        normal = 1 - recent if x > 1e-4 else x * (0.5 - x / 6 + x * x / 24)
        average = rate * recent + mean * normal
        final = rate * (1 - gain) + mean * gain
        correction = (left / seconds - average) / final
        if abs(correction) < 1e-12:
            return seconds
        seconds += seconds * correction
    return None


class MeanRevertingRateEstimator:
    """Predict recovery from temporary speed changes (experimental).

    Use this for transfers whose rate fluctuates around a stable level.
    After `time_scale` seconds the forecast closes about 63% of the gap
    between the latest rate and the learned mean. Use a finite positive
    time scale. A permanent slowdown can make this model optimistic.

        >>> times = iter([0.0, 1.0, 2.0])
        >>> estimate = MeanRevertingRateEstimator(
        ...     total=72, time_scale=5, clock=lambda: next(times)
        ... )
        >>> estimate.update(10)
        6.2
        >>> round(estimate.update(12), 1)
        13.1
    """

    def __init__(
        self,
        *,
        total: int,
        time_scale: float,
        current: int = 0,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._scale = _positive_seconds(time_scale, "time_scale")
        self._run = _Run(total, current, clock)
        self._rate: Optional[float] = None
        self._level = 0.0
        self._weight = 0.5

    def update(self, current: int) -> Optional[float]:
        """Return seconds to the target, assuming even a stall is temporary."""
        dt, rate, left = self._run.interval(current)
        if not left:
            return 0.0
        if dt > 0:
            if self._rate is None or rate is None:
                self._level = rate or 0.0
                self._weight = 0.5
            else:
                # Each endpoint has half weight. Adjacent rates contribute
                # their midpoint with a weight set by the time between them.
                weight = tanh(dt / self._scale / 2)
                self._weight += weight
                midpoint = self._rate / 2 + rate / 2
                self._level += (midpoint - self._level) * (weight / self._weight)
            self._rate = rate
        if self._rate is None:
            return None
        mean = self._level + (self._rate - self._level) * (0.5 / (self._weight + 0.5))
        return _mean_crossing(left, self._rate, mean, self._scale)


class LinearCostEstimator:
    """Learn a cost per item and a cost per size unit from completed batches.

    Choose items to match the fixed cost, for example files opened or
    requests issued. Report their cumulative size in consistent units.
    Pass `total_size=None` when the final size is unreliable. The estimate
    stays unknown until at least `min_samples` timed batches (default three)
    have completed and their average sizes per item differ.

        >>> times = iter([0.0, 1.5, 4.5, 6.5])
        >>> estimate = LinearCostEstimator(
        ...     total_items=512, total_size=10, clock=lambda: next(times)
        ... )
        >>> estimate.update(items=128, size=1)
        >>> estimate.update(items=256, size=5)
        >>> estimate.update(items=384, size=7)
        2.5
    """

    def __init__(
        self,
        *,
        total_items: int,
        total_size: Optional[int],
        min_samples: int = 3,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if total_size is not None:
            require_non_negative_int(total_size, "total_size")
        if require_positive_int(min_samples, "min_samples") < 2:
            raise ValueError("min_samples must be at least two")
        self._run = _Run(total_items, 0, clock)
        self._total_size = total_size
        self._min_samples = min_samples
        self._samples = 0
        self._time_ns = 0
        self._items = self._size = 0
        self._reported_size = 0
        self._items_squared = self._size_squared = self._items_size = 0
        self._item_ns = self._size_ns = 0

    def update(self, *, items: int, size: int) -> Optional[float]:
        """Report cumulative counts once per batch. A decreasing size is invalid."""
        require_non_negative_int(size, "size")
        if size < self._reported_size:
            raise ValueError("size must not decrease")
        elapsed, _, left = self._run.sample(items)
        self._reported_size = size
        if not left:
            return 0.0
        if self._total_size is None or size > self._total_size:
            return None

        # Keep the normal equations in integer nanoseconds. Nearly equal
        # batch sizes otherwise lose the small difference between products.
        now = round(elapsed * _NANOSECONDS)
        if now > self._time_ns and items > self._items:
            dt = now - self._time_ns
            count, units = items - self._items, size - self._size
            self._items_squared += count**2
            self._size_squared += units**2
            self._items_size += count * units
            self._item_ns += count * dt
            self._size_ns += units * dt
            self._time_ns, self._items, self._size = now, items, size
            self._samples += 1
        if self._samples < self._min_samples:
            return None

        return self._predict(left, self._total_size - size)

    def _predict(self, items: int, size: int) -> Optional[float]:
        """Fit time = a * items + b * size with both costs nonnegative."""
        xx, yy, xy = self._items_squared, self._size_squared, self._items_size
        xt, yt = self._item_ns, self._size_ns
        det = xx * yy - xy**2
        # Proportional columns cannot distinguish the two costs.
        if not det:
            return None
        a = xt * yy - yt * xy
        b = yt * xx - xt * xy
        # If either fitted cost is negative, refit with that cost fixed at zero.
        if a < 0:
            return finite_ratio(size * yt, yy * _NANOSECONDS)
        if b < 0:
            return finite_ratio(items * xt, xx * _NANOSECONDS)
        return finite_ratio(items * a + size * b, det * _NANOSECONDS)
