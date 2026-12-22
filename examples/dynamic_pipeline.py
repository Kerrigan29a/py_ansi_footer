# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replace widgets within one stable slot during a sequential pipeline."""

import time

from ansi_footer import (
    Footer,
    Group,
    Progress,
    Slot,
    Status,
)

from _style_argument import parse_style_argument


def main() -> None:
    style = parse_style_argument("Run a dynamic sequential pipeline.")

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
