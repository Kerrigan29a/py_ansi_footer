# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Compare the speeds of a resumed disk image and a new patch download."""

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    mib = 1024**2
    with Footer(style=style, clear_on_exit=False) as footer:
        image = footer.add(
            Progress(
                label="Image",
                total=1024 * mib,
                current=768 * mib,
                scale_bytes=True,
                show_percent=True,
                show_rate=True,
            )
        ).start()
        patch = footer.add(
            Progress(
                label="Patch",
                total=64 * mib,
                scale_bytes=True,
                show_percent=True,
                show_rate=True,
            )
        ).start()
        footer.render()
        for _ in range(32):
            pause(0.1)
            image.advance(8 * mib)
            patch.advance(2 * mib)
            footer.render()
        image.finish_as_success()
        patch.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
