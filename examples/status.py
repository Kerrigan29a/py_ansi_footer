# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Watch three tasks finish with different outcomes."""

from ansi_footer import Footer, Status, Style, auto_refresh

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        index = footer.add(Status("Fetch index"))
        mirror = footer.add(Status("Check mirror"))
        backup = footer.add(Status("Check backup"))

        with auto_refresh(footer):
            index.start()
            pause(0.7)
            index.finish_as_success()
            mirror.start()
            pause(0.6)
            mirror.update("Mirror unreachable")
            mirror.finish_as_failure()
            backup.start()
            pause(0.6)
            backup.update("Backup check cancelled")
            backup.finish_as_interrupted()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
