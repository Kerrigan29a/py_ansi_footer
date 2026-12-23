# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Keep a running file check visible while resizing the terminal."""

from typing import Optional

from ansi_footer import Footer, Group, Progress, Status, Style, Text, Widget

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    finished = ("Download", "Check hash", "Extract")
    full = Group("Install", show_marker=False).start()
    for step in finished:
        full.add(Status(step, show_elapsed=False)).finish_as_success()
    active = full.add(
        Progress(label="Check files", total=120, show_percent=True)
    ).start()

    compact = Group("Install", show_marker=False).start()
    compact.add(Text(f"{len(finished)} steps complete", show_elapsed=False))
    compact.add(active)

    def layout(columns: int, available_rows: Optional[int]) -> Optional[Widget]:
        if available_rows is None or available_rows >= len(finished) + 2:
            return full
        if available_rows >= 3:
            return compact
        return active if available_rows else None

    print("Resize the terminal during the file check.")
    with Footer(layout=layout, style=style, clear_on_exit=False) as footer:
        footer.render()
        for _ in range(120):
            pause(0.05)
            active.advance()
            footer.render()
        active.finish_as_success()
        compact.finish_as_success()
        full.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
