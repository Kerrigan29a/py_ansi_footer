# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replay the same completed batches for each estimator, without sleeping."""

import csv
from collections.abc import Iterator
from pathlib import Path
from statistics import mean
from typing import NamedTuple, Optional

from ansi_footer.estimators import (
    AverageRateEstimator,
    ExponentialMovingAverageEstimator,
    LinearCostEstimator,
    MeanRevertingRateEstimator,
    MovingAverageEstimator,
)


class Batch(NamedTuple):
    seconds: float
    items: int
    size: int = 0


def scenarios() -> Iterator[tuple[str, list[Batch], float]]:
    """Yield the task, observations and time scale for the recent-rate models."""
    ramp = [Batch(1, count) for count in range(10, 70)]
    yield "Steady", [Batch(1, 25)] * 60, 1
    yield "Speeding up", ramp, 1
    yield "Slowing down", ramp[::-1], 1
    # Both transfers have 1,400 units and the same first 28 seconds.
    drop = [Batch(1, 50)] * 20 + [Batch(1, 10)] * 8
    yield "Rate drop", drop + [Batch(1, 10)] * 32, 1
    yield "Recovery", drop + [Batch(1, n) for n in range(14, 51, 4)], 1
    yield "Pause", [Batch(10 if i == 30 else 1, 25) for i in range(60)], 1
    burst = [Batch(1, 8), Batch(0.25, 30), Batch(2, 15), Batch(1, 24)]
    yield "Bursts", burst * 15, 1
    sizes = [1, 4, 2, 3] * 5 + [12, 9, 8, 11] * 5
    yield "By size", [Batch(size / 2, 128, size) for size in sizes], 1
    yield "Fixed + size", [Batch(1 + size / 2, 128, size) for size in sizes], 1

    # One local run on 154 Python standard library files, seven per batch.
    samples = Path(__file__).with_name("eta_samples.csv")
    with samples.open(newline="", encoding="ascii") as f:
        rows = list(csv.DictReader(f))
    for name, column, scale in (
        ("Verify", "verify_ns", 0.001),
        ("Compress", "compress_ns", 0.005),
    ):
        yield (
            name,
            [Batch(int(row[column]) / 1e9, 7, int(row["bytes"])) for row in rows],
            scale,
        )


def score(errors: list[float], duration: float) -> tuple[float, Optional[float]]:
    """Mean absolute error and mean change in predicted finish, as percentages."""
    error = mean(abs(value) for value in errors)
    if len(errors) == 1:
        return 100 * error / duration, None
    shift = mean(abs(b - a) for a, b in zip(errors, errors[1:]))
    return 100 * error / duration, 100 * shift / duration


def replay(batches: list[Batch], scale: float) -> dict[str, list[float]]:
    """Compare signed finish-time errors on the same pre-completion reports."""
    elapsed = 0.0

    def clock() -> float:
        return elapsed

    total = sum(batch.items for batch in batches)
    size = sum(batch.size for batch in batches)
    duration = sum(batch.seconds for batch in batches)
    average = AverageRateEstimator(total=total, clock=clock)
    window = MovingAverageEstimator(total=total, window=10 * scale, clock=clock)
    ema = ExponentialMovingAverageEstimator(
        total=total, half_life=3 * scale, clock=clock
    )
    reverting = MeanRevertingRateEstimator(
        total=total, time_scale=30 * scale, clock=clock
    )
    weighted = AverageRateEstimator(total=size, clock=clock) if size else None
    linear = LinearCostEstimator(total_items=total, total_size=size, clock=clock)

    errors: dict[str, list[float]] = {}
    items = units = 0
    for batch in batches[:-1]:
        elapsed += batch.seconds
        items += batch.items
        units += batch.size
        estimates: dict[str, Optional[float]] = {
            "Average": average.update(items),
            "Window": window.update(items),
            "EMA": ema.update(items),
            "Reverting": reverting.update(items),
        }
        if weighted is not None:
            estimates["By size"] = weighted.update(units)
            estimates["Linear"] = linear.update(items=items, size=units)
        if None in estimates.values():
            continue
        for name, eta in estimates.items():
            assert eta is not None
            errors.setdefault(name, []).append(elapsed + eta - duration)
    return errors


def main() -> None:
    print("Mean absolute error / mean shift in predicted finish (% of run time)")
    print("Lower is better. Reports exclude completion and shared warm-up.")
    names = ("Average", "Window", "EMA", "Reverting", "By size", "Linear")
    print(f"{'Scenario':<13}{'Reports':>7}" + "".join(f"{name:>10}" for name in names))
    for scenario, batches, scale in scenarios():
        errors = replay(batches, scale)
        duration = sum(batch.seconds for batch in batches)
        reports = len(errors.get("Average", []))
        line = f"{scenario:<13}{reports:>4}/{len(batches) - 1:<2}"
        for name in names:
            cell = "-"
            if name in errors:
                error, shift = score(errors[name], duration)
                movement = "-" if shift is None else f"{shift:.1f}"
                cell = f"{error:.1f}/{movement}"
            line += f"{cell:>10}"
        print(line)


if __name__ == "__main__":
    main()
