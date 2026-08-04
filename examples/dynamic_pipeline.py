# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

# Dynamic widget composition example
#
# Why:
#   A sequential workflow may need one stable footer row for operations whose
#   presentation changes over time.
#
# What:
#   Replaces the widget inside a Slot while keeping the surrounding Group and
#   Footer unchanged.
#
# How:
#   Run `python examples/dynamic_pipeline.py`. Pass `--style` as in the other
#   examples to select a terminal style explicitly.

import time

from ansi_footer import (
    DarkStyle,
    Footer,
    Group,
    LightStyle,
    Progress,
    Slot,
    Status,
    has_dark_background,
)

from _style_argument import explicit_style_from_name, parse_style_argument


def main() -> None:
    style_name = parse_style_argument("Run a dynamic sequential pipeline.")
    if style_name == "auto":
        if has_dark_background():
            style = DarkStyle()
            print("Using DarkStyle.")
        else:
            style = LightStyle()
            print("Using LightStyle.")
    else:
        style = explicit_style_from_name(style_name)

    pipeline = Group("Pipeline")
    operation = pipeline.add(Slot())

    print("Starting pipeline...")
    with Footer(clear_on_exit=False, style=style) as footer:
        footer.add(pipeline)

        discovery = operation.set(Status("Discovering files"))
        footer.render()
        time.sleep(0.02)
        discovery.finish_as_success()
        footer.render()
        print("Discovered 4 files")

        transfer = operation.set(Progress(label="Transferring", total=4, unit="files"))
        for _ in range(4):
            time.sleep(0.02)
            transfer.advance()
            footer.render()

        transfer.finish_as_success()
        operation.clear()
        pipeline.update("Pipeline complete")
        pipeline.finish_as_success()
        footer.render()


if __name__ == "__main__":
    main()
