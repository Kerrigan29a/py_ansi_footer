# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show a nested installation where an optional failure is acceptable."""

from ansi_footer import Footer, Group, Progress, Status, Style, auto_refresh

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        install = footer.add(Group("Install CLI")).start()
        archive = install.add(Group("Package"))
        download = archive.add(Progress(label="Download", total=24, unit="MiB"))
        verify = archive.add(Status("Verify files"))
        cache = install.add(Status("Save optional cache"))

        with auto_refresh(footer):
            archive.start()
            download.start()
            for _ in range(24):
                pause(0.08)
                download.advance()
            download.finish_as_success()
            verify.start()
            pause(0.6)
            verify.finish_as_success()
            archive.finish_as_success()

            cache.start()
            pause(0.7)
            cache.finish_as_failure()
            install.update("Installed without cache")
            install.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
