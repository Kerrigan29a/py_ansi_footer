# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replace a spinner with a progress bar and a summary in the same spot."""

from ansi_footer import Footer, Progress, Slot, Status, Style, Text, auto_refresh

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        footer.add(Text("Photo library"))
        stage = footer.add(Slot())
        with auto_refresh(footer):
            scan = stage.set(Status("Finding images")).start()
            pause(0.9)
            scan.finish_as_success()

            resize = stage.set(
                Progress(label="Resizing", total=20, unit="images")
            ).start()
            for _ in range(20):
                pause(0.1)
                resize.advance()
            resize.finish_as_success()
            stage.set(Text("20 thumbnails saved", show_elapsed=False))


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
