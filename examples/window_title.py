# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Watch a test run advance in the tab title while another tab is active."""

from ansi_footer import Footer, Progress, Style, auto_refresh, window_title

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    total = 20
    with window_title("Tests") as set_title:
        with Footer(style=style, clear_on_exit=False) as footer:
            tests = footer.add(Progress(label="Tests", total=total)).start()
            try:
                with auto_refresh(footer):
                    for completed in range(1, total + 1):
                        pause(0.35)
                        tests.advance()
                        set_title(f"Tests {completed}/{total}")
            except KeyboardInterrupt:
                tests.finish_as_interrupted()
                set_title("Tests interrupted")
                raise
            tests.finish_as_success()
        # Terminals without a title stack keep the last update.
        set_title("Tests passed")


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
