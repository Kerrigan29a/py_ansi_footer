# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Display a single progress bar in a loop."""

import time

from ansi_footer import Footer, Progress

from _style_argument import parse_style_argument


def main() -> None:
    style = parse_style_argument("Show a single progress bar.")
    with Footer(clear_on_exit=False, style=style) as footer:
        progress = footer.add(Progress(label="Downloading", total=100))
        for _ in range(progress.total):
            time.sleep(0.03)
            progress.advance()
            footer.render()
        progress.finish_as_success()


if __name__ == "__main__":
    main()
