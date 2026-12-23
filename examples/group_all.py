# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Require every check to pass before a package is ready."""

from ansi_footer import Footer, GroupAll, Status, Style, auto_refresh

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        checks = footer.add(GroupAll("Release checks")).start()
        types = checks.add(Status("Types")).start()
        tests = checks.add(Status("Unit tests")).start()
        docs = checks.add(Status("Documentation links"))

        with auto_refresh(footer):
            pause(0.6)
            types.finish_as_success()
            docs.start()
            pause(0.6)
            docs.finish_as_failure()
            pause(0.8)
            tests.finish_as_success()
            checks.finish()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
