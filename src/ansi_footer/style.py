# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from dataclasses import dataclass, replace
from typing import Self

from ansi_footer._validation import require_int, require_positive_int
from ansi_footer.span import Span

################################################################################
# region Types
###

Format = tuple[str, str]
NO_FORMAT: Format = ("", "")


def _require_container_span_widths(
    spans: tuple[Span, ...],
    *,
    width: int,
    name: str,
) -> None:
    span_widths = {span.width for span in spans}
    if span_widths == {0} or span_widths == {width}:
        return
    raise ValueError(f"{name} span widths must all be 0 or all match {name}.width")


def _require_span_visible_width(
    span: Span,
    *,
    width: int,
    name: str,
) -> None:
    if span.visible_width() != width:
        raise ValueError(f"{name} must have visible width {width}")


def _require_span_visible_width_in(
    span: Span,
    *,
    widths: tuple[int, ...],
    name: str,
) -> None:
    if span.visible_width() not in widths:
        expected = " or ".join(str(width) for width in widths)
        raise ValueError(f"{name} must have visible width {expected}")


@dataclass(frozen=True)
class StatusStyle:
    running: tuple[Span, ...]
    success: Span
    failure: Span
    interrupted: Span
    width: int

    def __post_init__(self) -> None:
        require_positive_int(self.width, "width")
        if not self.running:
            raise ValueError("running must not be empty")
        _require_container_span_widths(
            (*self.running, self.success, self.failure, self.interrupted),
            width=self.width,
            name="StatusStyle",
        )

    def with_format(
        self,
        *,
        running: Format = NO_FORMAT,
        success: Format = NO_FORMAT,
        failure: Format = NO_FORMAT,
        interrupted: Format = NO_FORMAT,
    ) -> Self:
        return replace(
            self,
            running=tuple(span.with_format(*running) for span in self.running),
            success=self.success.with_format(*success),
            failure=self.failure.with_format(*failure),
            interrupted=self.interrupted.with_format(*interrupted),
        )


@dataclass(frozen=True)
class ProgressStyle:
    """Style spans for determinate progress bars.

    `head` is the last completed cell while progress is running. Any partial
    completed cell counts as completed, so `filled="-"`, `head=">"`, and
    `empty="."` at 50% over 10 cells renders `---->.....`.

    `filled`, `head`, and `empty` should render as one terminal cell each.
    `open` and `close` should be empty or render as one terminal cell each. The
    progress layout does not parse ANSI or accept per-cell widths.
    """

    filled: Span
    head: Span
    empty: Span
    open: Span
    close: Span

    def __post_init__(self) -> None:
        _require_span_visible_width(self.filled, width=1, name="ProgressStyle.filled")
        _require_span_visible_width(self.head, width=1, name="ProgressStyle.head")
        _require_span_visible_width(self.empty, width=1, name="ProgressStyle.empty")
        _require_span_visible_width_in(
            self.open,
            widths=(0, 1),
            name="ProgressStyle.open",
        )
        _require_span_visible_width_in(
            self.close,
            widths=(0, 1),
            name="ProgressStyle.close",
        )

    def with_format(
        self,
        *,
        filled: Format = NO_FORMAT,
        head: Format = NO_FORMAT,
        empty: Format = NO_FORMAT,
        open: Format = NO_FORMAT,
        close: Format = NO_FORMAT,
    ) -> Self:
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
    branch: Span
    last: Span
    continuation: Span
    indent: Span
    width: int

    def __post_init__(self) -> None:
        require_positive_int(self.width, "width")
        _require_container_span_widths(
            (self.branch, self.last, self.continuation, self.indent),
            width=self.width,
            name="TreeStyle",
        )

    def with_format(
        self,
        *,
        branch: Format = NO_FORMAT,
        last: Format = NO_FORMAT,
        continuation: Format = NO_FORMAT,
        indent: Format = NO_FORMAT,
    ) -> Self:
        return replace(
            self,
            branch=self.branch.with_format(*branch),
            last=self.last.with_format(*last),
            continuation=self.continuation.with_format(*continuation),
            indent=self.indent.with_format(*indent),
        )


@dataclass(frozen=True)
class EtaStyle:
    open: Span
    symbol: Span
    close: Span

    def with_format(
        self,
        *,
        open: Format = NO_FORMAT,
        symbol: Format = NO_FORMAT,
        close: Format = NO_FORMAT,
    ) -> Self:
        return replace(
            self,
            open=self.open.with_format(*open),
            symbol=self.symbol.with_format(*symbol),
            close=self.close.with_format(*close),
        )


# endregion
################################################################################
# region Colors & Formatting
###

RESET = "\033[0m"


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
LIGHT_GREEN = fg_8bit(code=28)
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


# endregion
################################################################################
# region Styles
###


@dataclass(frozen=True)
class Style:
    progress: ProgressStyle = ProgressStyle(
        filled=Span("━"),
        head=Span("╸"),
        empty=Span("─"),
        open=Span(""),
        close=Span(""),
    )
    status: StatusStyle = StatusStyle(
        running=(
            Span("⠋"),
            Span("⠙"),
            Span("⠹"),
            Span("⠸"),
            Span("⠼"),
            Span("⠴"),
            Span("⠦"),
            Span("⠧"),
        ),
        success=Span("✓"),
        failure=Span("✗"),
        interrupted=Span("!"),
        width=1,
    )
    tree: TreeStyle = TreeStyle(
        branch=Span("├ "),
        last=Span("╰ "),
        continuation=Span("│ "),
        indent=Span("  "),
        width=2,
    )
    eta: EtaStyle = EtaStyle(
        open=Span("("),
        symbol=Span("℮"),
        close=Span(")"),
    )
    ellipsis: Span = Span("…", width=1)


_BASE_STYLE = Style()


@dataclass(frozen=True)
class ASCIIStyle(Style):
    progress: ProgressStyle = ProgressStyle(
        filled=Span("#"),
        head=Span("#"),
        empty=Span("."),
        open=Span(""),
        close=Span(""),
    )
    status: StatusStyle = StatusStyle(
        running=(Span("|"), Span("/"), Span("-"), Span("\\")),
        success=Span("+"),
        failure=Span("-"),
        interrupted=Span("!"),
        width=1,
    )
    tree: TreeStyle = TreeStyle(
        branch=Span(". "),
        last=Span(". "),
        continuation=Span("  "),
        indent=Span("  "),
        width=2,
    )
    eta: EtaStyle = EtaStyle(
        open=Span("("),
        symbol=Span("ETA", width=3),
        close=Span(")"),
    )
    ellipsis: Span = Span("...", width=3)


@dataclass(frozen=True)
class DarkStyle(Style):
    progress: ProgressStyle = _BASE_STYLE.progress.with_format(
        empty=(DARK_SECONDARY, RESET),
    )
    status: StatusStyle = _BASE_STYLE.status.with_format(
        running=(DARK_RUNNING, RESET),
        success=(DARK_SUCCESS, RESET),
        failure=(DARK_FAILURE, RESET),
        interrupted=(DARK_INTERRUPTED, RESET),
    )
    tree: TreeStyle = _BASE_STYLE.tree.with_format(
        branch=(DARK_SECONDARY, RESET),
        last=(DARK_SECONDARY, RESET),
        continuation=(DARK_SECONDARY, RESET),
        indent=(DARK_SECONDARY, RESET),
    )
    ellipsis: Span = _BASE_STYLE.ellipsis.with_format(DARK_SECONDARY, RESET)


@dataclass(frozen=True)
class LightStyle(Style):
    progress: ProgressStyle = _BASE_STYLE.progress.with_format(
        empty=(LIGHT_SECONDARY, RESET),
    )
    status: StatusStyle = _BASE_STYLE.status.with_format(
        running=(LIGHT_RUNNING, RESET),
        success=(LIGHT_SUCCESS, RESET),
        failure=(LIGHT_FAILURE, RESET),
        interrupted=(LIGHT_INTERRUPTED, RESET),
    )
    tree: TreeStyle = _BASE_STYLE.tree.with_format(
        branch=(LIGHT_SECONDARY, RESET),
        last=(LIGHT_SECONDARY, RESET),
        continuation=(LIGHT_SECONDARY, RESET),
        indent=(LIGHT_SECONDARY, RESET),
    )
    ellipsis: Span = _BASE_STYLE.ellipsis.with_format(LIGHT_SECONDARY, RESET)


DEFAULT_STYLE = _BASE_STYLE

# endregion
################################################################################
