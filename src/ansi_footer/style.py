# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Immutable terminal styles and width constraints for each kind of marker."""

from dataclasses import dataclass, replace
from typing import Optional, TypeVar

import wcwidth

from ansi_footer._validation import require_int
from ansi_footer.ansi import RESET_FORMAT
from ansi_footer.segment import Segment, cell_width

Format = tuple[str, str]
_StatusStyleT = TypeVar("_StatusStyleT", bound="StatusStyle")
_ProgressStyleT = TypeVar("_ProgressStyleT", bound="ProgressStyle")
_TreeStyleT = TypeVar("_TreeStyleT", bound="TreeStyle")
_EtaStyleT = TypeVar("_EtaStyleT", bound="EtaStyle")


def _formatted(segment: Segment, spec: Optional[Format]) -> Segment:
    return segment if spec is None else segment.with_format(*spec)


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
    """Pending, running and outcome markers that occupy the same space.

    The pending marker stays still. Supply a non-empty tuple of running
    frames and one marker for each outcome. All markers must have the
    same positive width in terminal cells so the message stays in place.
    """

    running: tuple[Segment, ...]
    success: Segment
    failure: Segment
    interrupted: Segment
    pending: Segment = Segment("•")

    def __post_init__(self) -> None:
        if not self.running:
            raise ValueError("running must not be empty")
        _require_common_positive_width(
            (self.pending, *self.running, self.success, self.failure, self.interrupted),
            name="StatusStyle",
        )

    def with_format(
        self: _StatusStyleT,
        *,
        pending: Optional[Format] = None,
        running: Optional[Format] = None,
        success: Optional[Format] = None,
        failure: Optional[Format] = None,
        interrupted: Optional[Format] = None,
    ) -> _StatusStyleT:
        """Copy the style, applying each SGR pair to the selected markers.

        A pair contains a prefix and a suffix. `None` preserves the current
        format. Use `("", "")` to clear it. `running` affects every frame.
        """
        return replace(
            self,
            pending=_formatted(self.pending, pending),
            running=tuple(_formatted(frame, running) for frame in self.running),
            success=_formatted(self.success, success),
            failure=_formatted(self.failure, failure),
            interrupted=_formatted(self.interrupted, interrupted),
        )


@dataclass(frozen=True)
class ProgressStyle:
    """Style segments for progress bars.

    Use `head` at each boundary between filled and empty cells. It occupies
    one filled cell. Determinate bars round partial cells up to the next
    whole cell. With `Segment("-")`, `Segment(">")` and `Segment(".")`,
    a half-full ten-cell bar reads `---->.....`.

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
        filled: Optional[Format] = None,
        head: Optional[Format] = None,
        empty: Optional[Format] = None,
        open: Optional[Format] = None,
        close: Optional[Format] = None,
    ) -> _ProgressStyleT:
        """Replace the SGR pairs on selected bar cells and delimiters."""
        return replace(
            self,
            filled=_formatted(self.filled, filled),
            head=_formatted(self.head, head),
            empty=_formatted(self.empty, empty),
            open=_formatted(self.open, open),
            close=_formatted(self.close, close),
        )


@dataclass(frozen=True)
class TreeStyle:
    """Prefixes for child rows in a group.

    `branch` and `last` start each child. Subsequent lines of the same
    child use `continuation` or `indent`, respectively. All four segments
    must share a positive display width.
    """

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
        branch: Optional[Format] = None,
        last: Optional[Format] = None,
        continuation: Optional[Format] = None,
        indent: Optional[Format] = None,
    ) -> _TreeStyleT:
        """Return a copy with new SGR pairs on the selected tree prefixes."""
        return replace(
            self,
            branch=_formatted(self.branch, branch),
            last=_formatted(self.last, last),
            continuation=_formatted(self.continuation, continuation),
            indent=_formatted(self.indent, indent),
        )


@dataclass(frozen=True)
class EtaStyle:
    """Format the remaining time with `open`, `symbol`, a space and `close`.

    The built-in styles show `(ETA 00:00:08)` for eight seconds remaining
    and `(ETA --:--:--)` when the estimate is unknown.
    """

    open: Segment
    symbol: Segment
    close: Segment

    def with_format(
        self: _EtaStyleT,
        *,
        open: Optional[Format] = None,
        symbol: Optional[Format] = None,
        close: Optional[Format] = None,
    ) -> _EtaStyleT:
        """Return a copy with new SGR pairs on the selected estimate segments."""
        return replace(
            self,
            open=_formatted(self.open, open),
            symbol=_formatted(self.symbol, symbol),
            close=_formatted(self.close, close),
        )


def fg_8bit(code: int) -> str:
    """Return the SGR foreground sequence for a palette index from 0 to 255."""
    code = require_int(code, "code")
    if not 0 <= code <= 255:
        raise ValueError("8-bit color code must be between 0 and 255")
    return f"\033[38;5;{code}m"


@dataclass(frozen=True)
class Style:
    """Combine the bar, marker, tree and ETA styles with a one-cell ellipsis.

    The defaults use Unicode without color. Override `progress`, `status`,
    `tree`, `eta` or `ellipsis` at construction, or use `dataclasses.replace`
    to copy an existing style. Each component's `with_format` method takes
    SGR prefix and suffix pairs. Omitted fields keep their format, and
    `("", "")` removes formatting.
    """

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
        symbol=Segment("ETA"),
        close=Segment(")"),
    )
    ellipsis: Segment = Segment("…")

    def __post_init__(self) -> None:
        _require_single_cell_grapheme(self.ellipsis, name="Style.ellipsis")


#: Shared uncolored Unicode style used when a footer receives no explicit style.
DEFAULT_STYLE = Style()


@dataclass(frozen=True)
class ASCIIStyle(Style):
    """Use uncolored ASCII for animation, bars, trees and ellipses.

    Text supplied by the caller is preserved, including Unicode labels.
    """

    progress: ProgressStyle = ProgressStyle(
        filled=Segment("#"),
        head=Segment("#"),
        empty=Segment("."),
        open=Segment(""),
        close=Segment(""),
    )
    status: StatusStyle = StatusStyle(
        pending=Segment("o"),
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
    ellipsis: Segment = Segment("~")


def _color(code: int) -> Format:
    return fg_8bit(code), RESET_FORMAT


def _colored_tree(muted: Format) -> TreeStyle:
    return DEFAULT_STYLE.tree.with_format(
        branch=muted, last=muted, continuation=muted, indent=muted
    )


_DARK_MUTED = _color(239)
_LIGHT_MUTED = _color(253)


@dataclass(frozen=True)
class DarkStyle(Style):
    """Use Unicode and the 256-color palette on a dark terminal background."""

    progress: ProgressStyle = DEFAULT_STYLE.progress.with_format(empty=_DARK_MUTED)
    status: StatusStyle = DEFAULT_STYLE.status.with_format(
        pending=_DARK_MUTED,
        running=_color(32),
        success=_color(34),
        failure=_color(160),
        interrupted=_color(178),
    )
    tree: TreeStyle = _colored_tree(_DARK_MUTED)
    ellipsis: Segment = DEFAULT_STYLE.ellipsis.with_format(*_DARK_MUTED)


@dataclass(frozen=True)
class LightStyle(Style):
    """Use Unicode and the 256-color palette on a light terminal background."""

    progress: ProgressStyle = DEFAULT_STYLE.progress.with_format(empty=_LIGHT_MUTED)
    status: StatusStyle = DEFAULT_STYLE.status.with_format(
        pending=_LIGHT_MUTED,
        running=_color(25),
        success=_color(28),
        failure=_color(124),
        interrupted=_color(136),
    )
    tree: TreeStyle = _colored_tree(_LIGHT_MUTED)
    ellipsis: Segment = DEFAULT_STYLE.ellipsis.with_format(*_LIGHT_MUTED)
