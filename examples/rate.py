# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show average transfer speed on two downloads, one already half complete."""

from ansi_footer import Footer, Progress, Style

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    mib = 1024**2
    with Footer(style=style, clear_on_exit=False) as footer:
        image = footer.add(
            Progress(label="Image", total=120 * mib, scale_bytes=True, show_rate=True)
        )
        patch = footer.add(
            Progress(
                label="Patch",
                total=80 * mib,
                current=40 * mib,
                scale_bytes=True,
                show_rate=True,
            )
        )
        footer.render()
        for _ in range(40):
            pause(0.1)
            image.advance(3 * mib)
            patch.advance(mib)
            footer.render()
        image.finish_as_success()
        patch.finish_as_success()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
