# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare a fresh download and a resumed download with equal work left."""

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        fresh = footer.add(Progress(label="New", total=60, unit="MiB")).start()
        resumed = footer.add(
            Progress(label="Resumed", total=100, current=40, unit="MiB")
        ).start()
        footer.render()
        for _ in range(60):
            pause(0.07)
            fresh.advance()
            resumed.advance()
            footer.render()
        fresh.finish_as_success()
        resumed.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
