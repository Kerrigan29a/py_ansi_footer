# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show activity during a blocking call that reports no count or total."""

from collections.abc import Callable
from dataclasses import replace
from itertools import count
from time import monotonic
from typing import Optional

from ansi_footer import (
    Footer,
    ProgressStyle,
    Status,
    StatusState,
    Style,
    auto_refresh,
    format_elapsed,
)
from ansi_footer.segment import cell_width


def track(width: int, elapsed: float, bar: ProgressStyle) -> str:
    """Draw one four-second round trip across at least eight track cells."""
    block = max(4, width // 8)
    distance = width - block
    left = round(distance * (1 - abs(elapsed % 4 / 2 - 1)))
    right = distance - left

    # Mirror the Unicode head at the left edge, keeping its SGR wrappers.
    start = replace(bar.head, text="╺") if bar.head.text == "╸" else bar.head
    return (
        bar.empty.repeat(left)
        + (start.render() if left else "")
        + bar.filled.repeat(block - bool(left) - bool(right))
        + (bar.head.render() if right else "")
        + bar.empty.repeat(right)
    )


class Bouncing:
    """Keep the status marker and label in place as the track comes and goes."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.status = Status(label)
        self._steps = count()
        self.started = monotonic()

    @property
    def state(self) -> StatusState:
        return self.status.state

    def view(
        self, columns: int, style: Style, *, animation_step: Optional[int] = None
    ) -> list[str]:
        if self.state is not StatusState.RUNNING:
            return self.status.view(columns, style, animation_step=animation_step)
        if animation_step is None:
            animation_step = next(self._steps)
        frames = style.status.running
        marker = frames[animation_step % len(frames)].render()
        elapsed = max(0, monotonic() - self.started)
        bar = style.progress
        prefix = f"{marker} {self.label} {bar.open.render()}"
        suffix = bar.close.render() + " " + format_elapsed(elapsed)
        width = columns - cell_width(prefix) - cell_width(suffix)
        if width < 8:
            return self.status.view(columns, style, animation_step=animation_step)
        return [prefix + track(width, elapsed, bar) + suffix]


def demo(style: Style, work: Callable[[], None]) -> None:
    with Footer(style=style, clear_on_exit=False) as footer:
        task = footer.add(Bouncing("Clean up")).status
        with auto_refresh(footer):
            try:
                work()
            except KeyboardInterrupt:
                task.finish_as_interrupted()
                raise
            except Exception:
                task.finish_as_failure()
                raise
            else:
                task.finish_as_success()


if __name__ == "__main__":
    from _demo import parse_style_argument, pause

    demo(parse_style_argument(__doc__), lambda: pause(5))
