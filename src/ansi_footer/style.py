# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from dataclasses import dataclass, replace
from typing import TypeVar

import wcwidth

from ansi_footer._validation import require_int
from ansi_footer.ansi import reset_format
from ansi_footer.segment import Segment, cell_width

Format = tuple[str, str]
NO_FORMAT: Format = ("", "")
_StatusStyleT = TypeVar("_StatusStyleT", bound="StatusStyle")
_ProgressStyleT = TypeVar("_ProgressStyleT", bound="ProgressStyle")
_TreeStyleT = TypeVar("_TreeStyleT", bound="TreeStyle")
_EtaStyleT = TypeVar("_EtaStyleT", bound="EtaStyle")


def _require_segment_width(segment: Segment, name: str, *widths: int) -> None:
    if cell_width(segment.render()) not in widths:
        expected = " or ".join(str(width) for width in widths)
        raise ValueError(f"{name} must have visible width {expected}")


def _require_common_positive_width(
    segments: tuple[Segment, ...],
    *,
    name: str,
) -> None:
    widths = {cell_width(segment.render()) for segment in segments}
    if len(widths) != 1 or next(iter(widths)) <= 0:
        raise ValueError(f"{name} segments must have the same positive visible width")


def _require_single_cell_grapheme(segment: Segment, *, name: str) -> None:
    rendered = segment.render()
    visible_text = wcwidth.strip_sequences(rendered)
    if (
        len(tuple(wcwidth.iter_graphemes(visible_text))) != 1
        or cell_width(rendered) != 1
    ):
        raise ValueError(f"{name} must contain one grapheme with visible width 1")


@dataclass(frozen=True)
class StatusStyle:
    running: tuple[Segment, ...]
    success: Segment
    failure: Segment
    interrupted: Segment

    def __post_init__(self) -> None:
        if not self.running:
            raise ValueError("running must not be empty")
        _require_common_positive_width(
            (*self.running, self.success, self.failure, self.interrupted),
            name="StatusStyle",
        )

    def with_format(
        self: _StatusStyleT,
        *,
        running: Format = NO_FORMAT,
        success: Format = NO_FORMAT,
        failure: Format = NO_FORMAT,
        interrupted: Format = NO_FORMAT,
    ) -> _StatusStyleT:
        return replace(
            self,
            running=tuple(segment.with_format(*running) for segment in self.running),
            success=self.success.with_format(*success),
            failure=self.failure.with_format(*failure),
            interrupted=self.interrupted.with_format(*interrupted),
        )


@dataclass(frozen=True)
class ProgressStyle:
    """Style segments for determinate progress bars.

    `head` is the last completed cell while progress is running. Any partial
    completed cell counts as completed, so `filled="-"`, `head=">"`, and
    `empty="."` at 50% over 10 cells renders `---->.....`.

    `filled`, `head`, and `empty` must render as one terminal cell each. `open`
    and `close` must be empty or render as one terminal cell each. Widths are
    measured from rendered segments, including Unicode and ANSI sequences.
    """

    filled: Segment
    head: Segment
    empty: Segment
    open: Segment
    close: Segment

    def __post_init__(self) -> None:
        _require_segment_width(self.filled, "ProgressStyle.filled", 1)
        _require_segment_width(self.head, "ProgressStyle.head", 1)
        _require_segment_width(self.empty, "ProgressStyle.empty", 1)
        _require_segment_width(self.open, "ProgressStyle.open", 0, 1)
        _require_segment_width(self.close, "ProgressStyle.close", 0, 1)

    def with_format(
        self: _ProgressStyleT,
        *,
        filled: Format = NO_FORMAT,
        head: Format = NO_FORMAT,
        empty: Format = NO_FORMAT,
        open: Format = NO_FORMAT,
        close: Format = NO_FORMAT,
    ) -> _ProgressStyleT:
        return replace(
            self,
            filled=self.filled.with_format(*filled),
            head=self.head.with_format(*head),
            empty=self.empty.with_format(*empty),
            open=self.open.with_format(*open),
            close=self.close.with_format(*close),
        )


@dataclass(frozen=True)
class TreeStyle:
    branch: Segment
    last: Segment
    continuation: Segment
    indent: Segment

    def __post_init__(self) -> None:
        _require_common_positive_width(
            (self.branch, self.last, self.continuation, self.indent),
            name="TreeStyle",
        )

    def with_format(
        self: _TreeStyleT,
        *,
        branch: Format = NO_FORMAT,
        last: Format = NO_FORMAT,
        continuation: Format = NO_FORMAT,
        indent: Format = NO_FORMAT,
    ) -> _TreeStyleT:
        return replace(
            self,
            branch=self.branch.with_format(*branch),
            last=self.last.with_format(*last),
            continuation=self.continuation.with_format(*continuation),
            indent=self.indent.with_format(*indent),
        )


@dataclass(frozen=True)
class EtaStyle:
    open: Segment
    symbol: Segment
    close: Segment

    def with_format(
        self: _EtaStyleT,
        *,
        open: Format = NO_FORMAT,
        symbol: Format = NO_FORMAT,
        close: Format = NO_FORMAT,
    ) -> _EtaStyleT:
        return replace(
            self,
            open=self.open.with_format(*open),
            symbol=self.symbol.with_format(*symbol),
            close=self.close.with_format(*close),
        )


RESET = reset_format()


def fg_8bit(code: int) -> str:
    code = require_int(code, "code")
    if not 0 <= code <= 255:
        raise ValueError("8-bit color code must be between 0 and 255")
    return f"\033[38;5;{code}m"


DARK_RED = fg_8bit(160)
DARK_GREEN = fg_8bit(34)
DARK_BLUE = fg_8bit(32)
DARK_YELLOW = fg_8bit(178)
DARK_GRAY = fg_8bit(239)

LIGHT_RED = fg_8bit(124)
LIGHT_GREEN = fg_8bit(28)
LIGHT_BLUE = fg_8bit(25)
LIGHT_YELLOW = fg_8bit(136)
LIGHT_GRAY = fg_8bit(253)

DARK_RUNNING = DARK_BLUE
DARK_SUCCESS = DARK_GREEN
DARK_FAILURE = DARK_RED
DARK_INTERRUPTED = DARK_YELLOW
DARK_SECONDARY = DARK_GRAY

LIGHT_RUNNING = LIGHT_BLUE
LIGHT_SUCCESS = LIGHT_GREEN
LIGHT_FAILURE = LIGHT_RED
LIGHT_INTERRUPTED = LIGHT_YELLOW
LIGHT_SECONDARY = LIGHT_GRAY


@dataclass(frozen=True)
class Style:
    progress: ProgressStyle = ProgressStyle(
        filled=Segment("━"),
        head=Segment("╸"),
        empty=Segment("─"),
        open=Segment(""),
        close=Segment(""),
    )
    status: StatusStyle = StatusStyle(
        running=tuple(Segment(frame) for frame in "⠋⠙⠹⠸⠼⠴⠦⠧"),
        success=Segment("✓"),
        failure=Segment("✗"),
        interrupted=Segment("!"),
    )
    tree: TreeStyle = TreeStyle(
        branch=Segment("├ "),
        last=Segment("╰ "),
        continuation=Segment("│ "),
        indent=Segment("  "),
    )
    eta: EtaStyle = EtaStyle(
        open=Segment("("),
        symbol=Segment("℮"),
        close=Segment(")"),
    )
    ellipsis: Segment = Segment("…")

    def __post_init__(self) -> None:
        _require_single_cell_grapheme(self.ellipsis, name="Style.ellipsis")


DEFAULT_STYLE = Style()


@dataclass(frozen=True)
class ASCIIStyle(Style):
    progress: ProgressStyle = ProgressStyle(
        filled=Segment("#"),
        head=Segment("#"),
        empty=Segment("."),
        open=Segment(""),
        close=Segment(""),
    )
    status: StatusStyle = StatusStyle(
        running=(Segment("|"), Segment("/"), Segment("-"), Segment("\\")),
        success=Segment("+"),
        failure=Segment("-"),
        interrupted=Segment("!"),
    )
    tree: TreeStyle = TreeStyle(
        branch=Segment(". "),
        last=Segment(". "),
        continuation=Segment("  "),
        indent=Segment("  "),
    )
    eta: EtaStyle = EtaStyle(
        open=Segment("("),
        symbol=Segment("ETA"),
        close=Segment(")"),
    )
    ellipsis: Segment = Segment("~")


@dataclass(frozen=True)
class DarkStyle(Style):
    progress: ProgressStyle = DEFAULT_STYLE.progress.with_format(
        empty=(DARK_SECONDARY, RESET),
    )
    status: StatusStyle = DEFAULT_STYLE.status.with_format(
        running=(DARK_RUNNING, RESET),
        success=(DARK_SUCCESS, RESET),
        failure=(DARK_FAILURE, RESET),
        interrupted=(DARK_INTERRUPTED, RESET),
    )
    tree: TreeStyle = DEFAULT_STYLE.tree.with_format(
        branch=(DARK_SECONDARY, RESET),
        last=(DARK_SECONDARY, RESET),
        continuation=(DARK_SECONDARY, RESET),
        indent=(DARK_SECONDARY, RESET),
    )
    ellipsis: Segment = DEFAULT_STYLE.ellipsis.with_format(DARK_SECONDARY, RESET)


@dataclass(frozen=True)
class LightStyle(Style):
    progress: ProgressStyle = DEFAULT_STYLE.progress.with_format(
        empty=(LIGHT_SECONDARY, RESET),
    )
    status: StatusStyle = DEFAULT_STYLE.status.with_format(
        running=(LIGHT_RUNNING, RESET),
        success=(LIGHT_SUCCESS, RESET),
        failure=(LIGHT_FAILURE, RESET),
        interrupted=(LIGHT_INTERRUPTED, RESET),
    )
    tree: TreeStyle = DEFAULT_STYLE.tree.with_format(
        branch=(LIGHT_SECONDARY, RESET),
        last=(LIGHT_SECONDARY, RESET),
        continuation=(LIGHT_SECONDARY, RESET),
        indent=(LIGHT_SECONDARY, RESET),
    )
    ellipsis: Segment = DEFAULT_STYLE.ellipsis.with_format(LIGHT_SECONDARY, RESET)
