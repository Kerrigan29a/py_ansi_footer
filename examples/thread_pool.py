# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Let workers report progress while the main thread owns terminal output."""

import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ansi_footer import Footer, GroupAll, GroupEtaMode, Progress

from _style_argument import parse_style_argument


def download(steps: int, on_progress: Callable[[], None]) -> None:
    for _ in range(steps):
        time.sleep(0.05)
        on_progress()


def main() -> None:
    style = parse_style_argument("Show several downloads in parallel.")
    files = {"Index": 20, "Images": 45, "Archive": 70}

    with Footer(clear_on_exit=False, style=style) as footer:
        group = footer.add(GroupAll("Downloads", eta_mode=GroupEtaMode.PARALLEL))
        with ThreadPoolExecutor(max_workers=len(files)) as pool:
            jobs = {}
            for name, steps in files.items():
                bar = group.add(Progress(label=name, total=steps))
                future = pool.submit(download, steps, bar.advance)
                jobs[future] = (name, bar)

            pending = set(jobs)
            while pending:
                group.update(f"Downloads ({len(pending)} remaining)")
                footer.render()
                done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
                for future in done:
                    name, bar = jobs[future]
                    if future.exception() is None:
                        bar.finish_as_success()
                        print(f"Downloaded {name}")
                    else:
                        bar.finish_as_failure()

        group.update("Downloads")
        group.finish()
        # Propagate worker errors after recording every outcome.
        for future in jobs:
            future.result()


if __name__ == "__main__":
    main()
