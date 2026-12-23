# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Grow a backup tree as each stage starts, even during blocking calls."""

from ansi_footer import Footer, GroupAll, Progress, Status, Style, auto_refresh

from _demo import parse_style_argument, pause


def discover_files() -> int:
    """Simulate a blocking directory listing with no progress callback."""
    pause(0.8)
    print("Skipping excluded directory .cache/")
    pause(0.8)
    return 10


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        backup = footer.add(GroupAll("Local backup")).start()
        scan = backup.add(Status("Scanning source", show_elapsed=False)).start()

        with auto_refresh(footer):
            count = discover_files()
            scan.update(f"Found {count} files")
            scan.finish_as_success()

            copy = backup.add(
                Progress(label="Copy", total=count, unit="files", show_eta=False)
            ).start()
            for _ in range(count):
                pause(0.2)
                copy.advance()
            copy.finish_as_success()

            verify = backup.add(Status("Verifying backup", show_elapsed=False)).start()
            pause(1)
            verify.update("Checksums match")
            verify.finish_as_success()

        backup.finish()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
