# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Move a failed file to the verified subtotal after a successful retry."""

from ansi_footer import Footer, Style, Subtotals, Text

from _demo import parse_style_argument, pause


def demo(style: Style) -> None:
    names = [f"file-{i:02}.txt" for i in range(12)]
    retry = [names[2], names[8]]
    categories = {"verified": style.status.success, "failed": style.status.failure}

    with Footer(style=style, clear_on_exit=False) as footer:
        message = footer.add(Text("Checking files", show_elapsed=False))
        files = footer.add(Subtotals(total=len(names), categories=categories))
        footer.render()
        for name in names:
            pause(0.2)
            files.advance("failed" if name in retry else "verified")
            footer.render()

        for name in retry:
            message.update(f"Retrying {name}")
            footer.render()
            pause(0.85)
            files.move("failed", "verified")
        message.update(f"All {files.total} files verified")


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
