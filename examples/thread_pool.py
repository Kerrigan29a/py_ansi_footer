# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Let workers report progress while the main thread owns terminal output."""

from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from ansi_footer import Footer, GroupAll, GroupEtaMode, Progress, Style

from _demo import parse_style_argument, pause


def download(size_mib: int, on_progress: Callable[[], None]) -> None:
    for _ in range(size_mib):
        pause(0.05)
        on_progress()


def demo(style: Style) -> None:
    files = {"Index": 20, "Images": 45, "Archive": 70}

    def run_download(size: int, bar: Progress) -> None:
        bar.start()
        download(size, bar.advance)

    with Footer(style=style, clear_on_exit=False) as footer:
        group = footer.add(
            GroupAll("Downloads", eta_mode=GroupEtaMode.PARALLEL)
        ).start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {}
            for name, size in files.items():
                # The group shows the longest ETA, even with row timers hidden.
                bar = group.add(
                    Progress(
                        label=name,
                        total=size,
                        unit="MiB",
                        show_elapsed=False,
                        show_eta=False,
                    )
                )
                future = pool.submit(run_download, size, bar)
                jobs[future] = (name, bar)

            # The timeout keeps the display moving between completions.
            pending = set(jobs)
            while pending:
                footer.render()
                done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
                for future in done:
                    name, bar = jobs[future]
                    if future.exception() is None:
                        bar.finish_as_success()
                        print(f"Downloaded {name}")
                    else:
                        bar.finish_as_failure()

        group.finish()
        # Propagate worker errors after recording every outcome.
        for future in jobs:
            future.result()


if __name__ == "__main__":
    demo(parse_style_argument(__doc__))
