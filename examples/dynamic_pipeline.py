# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replace widgets within one stable slot during a sequential pipeline."""

import time

from ansi_footer import Footer, Group, Progress, Slot, Status

from _style_argument import parse_style_argument


def main() -> None:
    style = parse_style_argument("Run a dynamic sequential pipeline.")

    with Footer(clear_on_exit=False, style=style) as footer:
        pipeline = footer.add(Group("Pipeline"))
        operation = pipeline.add(Slot())

        discovery = operation.set(Status("Discovering files"))
        footer.render()
        time.sleep(0.5)
        discovery.finish_as_success()
        print("Discovered 10 files")

        transfer = operation.set(Progress(label="Transferring", total=10, unit="files"))
        for _ in range(transfer.total):
            time.sleep(0.15)
            transfer.advance()
            footer.render()

        transfer.finish_as_success()
        operation.clear()
        pipeline.update("Pipeline complete")
        pipeline.finish_as_success()


if __name__ == "__main__":
    main()
