# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare two estimates for the same files, with the largest files last."""

from ansi_footer import Footer, Progress, Style
from ansi_footer.estimators import AverageRateEstimator

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    sizes = [1] * 8 + [5] * 8  # MiB per file
    with Footer(style=style, clear_on_exit=False) as footer:
        by_count = footer.add(
            Progress(label="By count", total=len(sizes), unit="files", show_rate=True)
        ).start()
        by_size = footer.add(
            Progress(label="By size", total=len(sizes), unit="files", show_rate=True)
        ).start()
        footer.render()
        processed = 0
        estimate = AverageRateEstimator(total=sum(sizes))
        for count, size in enumerate(sizes, 1):
            pause(size / 10)
            processed += size
            remaining = estimate.update(processed) if count >= 3 else None
            by_count.update(count)
            by_size.update(count, eta_seconds=remaining)
            footer.render()
        by_count.finish_as_success()
        by_size.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
