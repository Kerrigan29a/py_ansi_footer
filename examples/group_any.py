# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Accept the first successful mirror and stop the remaining check."""

from ansi_footer import Footer, GroupAny, Status, Style, auto_refresh

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        mirrors = footer.add(GroupAny("Find a mirror")).start()
        primary = mirrors.add(Status("Primary")).start()
        nearby = mirrors.add(Status("Nearby")).start()
        fallback = mirrors.add(Status("Fallback"))

        with auto_refresh(footer):
            pause(0.7)
            primary.finish_as_failure()
            fallback.start()
            pause(0.7)
            nearby.finish_as_success()
            # The application decides when to cancel outstanding work.
            pause(0.4)
            fallback.finish_as_interrupted()
            mirrors.finish()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
