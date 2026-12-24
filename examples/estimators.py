# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare four ETAs when a transfer slows down halfway through."""

from ansi_footer import Footer, Progress, Style, auto_refresh
from ansi_footer.estimators import (
    AverageRateEstimator,
    ExponentialMovingAverageEstimator,
    MeanRevertingRateEstimator,
    MovingAverageEstimator,
)

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    total = 60
    with Footer(style=style, clear_on_exit=False) as footer:
        rows = [
            footer.add(Progress(label=name, total=total, unit="MiB"))
            for name in ("Average", "Window", "Exponential", "Mean reverting")
        ]
        with auto_refresh(footer):
            for row in rows:
                row.start()
            estimates = (
                AverageRateEstimator(total=total),
                MovingAverageEstimator(total=total, window=2),
                ExponentialMovingAverageEstimator(total=total, half_life=0.5),
                MeanRevertingRateEstimator(total=total, time_scale=2),
            )
            for done in range(1, total + 1):
                pause(0.05 if done <= total // 2 else 0.2)
                for row, estimate in zip(rows, estimates):
                    row.update(done, eta_seconds=estimate.update(done))
            for row in rows:
                row.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
