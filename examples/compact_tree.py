# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Resize the terminal during a file check to reveal hidden rows."""

from shutil import get_terminal_size

from ansi_footer import Footer, Group, Progress, Style, Text

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    count = max(12, min(100, get_terminal_size().lines + 4))
    print("Resize the window to show more or fewer files.")
    with Footer(style=style) as footer:
        root = footer.add(Group("Check archive")).start()
        checked = root.add(
            Progress(label="Verified", total=count, unit="files")
        ).start()
        files = root.add(Group("Contents", show_elapsed=False)).start()
        rows = [
            files.add(Text(f"file-{i:03}.txt", show_elapsed=False))
            for i in range(count)
        ]
        footer.render()
        for index, row in enumerate(rows):
            pause(6 / count)
            row.update(f"file-{index:03}.txt    OK")
            checked.advance()
            footer.render()
        checked.finish_as_success()
        files.finish_as_success()
        root.finish_as_success()
    print(f"Verified all {count} files.")


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
