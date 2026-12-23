# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show a running count and reveal a total without resetting the timer."""

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        files = footer.add(
            Progress(label="Indexing", unit="files", total=None, show_percent=True)
        ).start()
        footer.render()
        for _ in range(12):
            pause(0.14)
            files.advance()
            footer.render()

        print("Manifest received after 12 files")
        files.set_total(36)
        footer.render()
        for _ in range(24):
            pause(0.14)
            files.advance()
            footer.render()
        files.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
