# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show passed, skipped and failed tests on one bar."""

from ansi_footer import Footer, Style, Subtotals, Text

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    categories = {
        "passed": style.status.success,
        "skipped": style.status.interrupted,
        "failed": style.status.failure,
    }
    with Footer(style=style, clear_on_exit=False) as footer:
        heading = footer.add(Text("Running tests", show_elapsed=False))
        tests = footer.add(Subtotals(total=24, categories=categories))
        footer.render()
        for number in range(1, tests.total + 1):
            pause(0.15)
            if number in {3, 8, 15, 19}:
                tests.advance("skipped")
            elif number in {5, 14}:
                tests.advance("failed")
            else:
                tests.advance("passed")
            footer.render()
        heading.update("Test results")


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
