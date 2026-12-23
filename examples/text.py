# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replace a long message with shorter text in the same row."""

from ansi_footer import Footer, Style, Text

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        path = footer.add(Text(show_elapsed=False))
        for name in ("archive/photos/2025/december", "archive/photos", "archive"):
            path.update(f"Scanning {name}")
            footer.render()
            pause(0.55)
        path.update("Found 42 files")


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
