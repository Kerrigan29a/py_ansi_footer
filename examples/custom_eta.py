# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare two estimates for the same files, with the largest files last."""

from time import monotonic

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    sizes = [1] * 8 + [5] * 8  # MiB per file
    total = sum(sizes)
    with Footer(style=style, clear_on_exit=False) as footer:
        by_count = footer.add(
            Progress(label="By count", total=len(sizes), unit="files", show_rate=True)
        ).start()
        by_size = footer.add(
            Progress(label="By size", total=len(sizes), unit="files", show_rate=True)
        ).start()
        footer.render()
        processed = 0
        started = monotonic()
        for count, size in enumerate(sizes, 1):
            pause(size / 10)
            processed += size
            remaining = None
            if count >= 3:
                seconds_per_mib = (monotonic() - started) / processed
                remaining = (total - processed) * seconds_per_mib
            by_count.update(count)
            by_size.update(count, eta_seconds=remaining)
            footer.render()
        by_count.finish_as_success()
        by_size.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
