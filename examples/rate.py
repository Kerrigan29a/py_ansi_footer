# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show average transfer speed on two downloads, one already half complete."""

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        image = footer.add(
            Progress(label="Image", total=120, unit="MiB", show_rate=True)
        )
        patch = footer.add(
            Progress(label="Patch", total=80, current=40, unit="MiB", show_rate=True)
        )
        footer.render()
        for _ in range(40):
            pause(0.1)
            image.advance(3)
            patch.advance()
            footer.render()
        image.finish_as_success()
        patch.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
