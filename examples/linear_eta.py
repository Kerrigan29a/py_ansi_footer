# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Estimate verification time from both file count and byte size."""

from ansi_footer import Footer, Progress, Style, auto_refresh
from ansi_footer.estimators import LinearCostEstimator

FILES_PER_BATCH = 128
MIB = 1024**2
BATCHES = ((1, 1.5), (4, 3.0), (2, 2.0), (3, 2.5))  # MiB, seconds


def demo(style: Style) -> None:
    from _demo import pause

    total_files = len(BATCHES) * FILES_PER_BATCH
    total_bytes = sum(mib for mib, _ in BATCHES) * MIB
    with Footer(style=style, clear_on_exit=False) as footer:
        bar = footer.add(
            Progress(label="Verify", total=total_files, unit="files", show_rate=True)
        )
        with auto_refresh(footer):
            bar.start()
            estimate = LinearCostEstimator(
                total_items=total_files, total_size=total_bytes
            )
            bytes_done = 0
            for batch, (mib, duration) in enumerate(BATCHES, 1):
                pause(duration)
                files_done = batch * FILES_PER_BATCH
                bytes_done += mib * MIB
                seconds = estimate.update(items=files_done, size=bytes_done)
                bar.update(files_done, eta_seconds=seconds)
            bar.finish_as_success()


if __name__ == "__main__":
    from _demo import parse_style_argument

    demo(parse_style_argument(__doc__))
