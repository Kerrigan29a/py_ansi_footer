# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Plan terminal updates from two frames without touching the output stream."""

from dataclasses import dataclass
from os import terminal_size
from typing import Optional

from ansi_footer.ansi import (
    BEGIN_UPDATE,
    CANCEL_SEQUENCE,
    CLEAR_TO_LINE_END,
    CLEAR_TO_SCREEN_END,
    END_UPDATE,
    RESET_FORMAT,
    RESET_SCROLL_REGION,
    RESTORE_CURSOR,
    SAVE_CURSOR,
    cursor_to,
    scroll_region,
)
from ansi_footer.segment import Segment, cell_width

_MIN_NORMAL_OUTPUT_LINES = 2


@dataclass(frozen=True)
class FrameUpdate:
    """Reserve rows, then paint. Each bottom is the last ordinary output row.

    Until the terminal accepts the reservation, recovery can only rely on
    `old_bottom`. After that it can also erase the newly reserved rows.
    """

    reserve: str
    paint: str
    old_bottom: int
    bottom: int


def live_rows(size: terminal_size) -> int:
    """Reserve space for ordinary output before selecting the root widget."""
    return max(0, size.lines - _MIN_NORMAL_OUTPUT_LINES)


def fit_footer(
    lines: list[str], columns: int, capacity: int, ellipsis: Segment
) -> list[str]:
    """Summarize rows beyond the live budget given to the layout."""
    if capacity <= 0:
        return []
    if len(lines) <= capacity:
        return lines
    visible = capacity - 1
    hidden = len(lines) - visible
    mark = ellipsis.render()
    summary = f"{mark} {hidden} more rows" if visible else f"{hidden} rows"
    if cell_width(summary) > columns:
        summary = f"+{hidden}" if visible else str(hidden)
        if len(summary) > columns:
            summary = mark
    return [*lines[:visible], summary]


def _changed_rows(
    lines: list[str], previous: list[str], *, bottom: int, columns: int
) -> str:
    rows = []
    for index, line in enumerate(lines):
        if previous and previous[index] == line:
            continue
        # EL includes the cursor cell, even after writing the last column.
        if cell_width(line) < columns:
            line += CLEAR_TO_LINE_END
        rows.append(cursor_to(bottom + 1 + index) + line)
    return "".join(rows)


def plan_update(
    lines: list[str],
    size: terminal_size,
    *,
    previous: list[str],
    previous_height: Optional[int],
    previous_columns: int,
) -> Optional[FrameUpdate]:
    """Plan a repaint. Empty frames use the separate release path."""
    if not lines:
        return None
    # After a vertical resize the old coordinates may contain ordinary output.
    resized = bool(previous) and previous_height != size.lines
    if resized:
        previous = []
    growth = len(lines) - len(previous)
    same_layout = growth == 0 and size.columns == previous_columns
    if same_layout and lines == previous:
        return None

    bottom = size.lines - len(lines)
    old_bottom = size.lines - len(previous)
    rows = _changed_rows(
        lines, previous if same_layout else [], bottom=bottom, columns=size.columns
    )
    reserve = ""
    if growth > 0:
        # Start synchronization before scrolling, even on a split write.
        anchor = RESET_SCROLL_REGION + cursor_to(size.lines) if resized else ""
        reserve = BEGIN_UPDATE + anchor + "\n" * (growth + 1)
        reserve += scroll_region(1, bottom) + cursor_to(bottom)
        paint = SAVE_CURSOR + rows + RESTORE_CURSOR
    elif growth < 0:
        vacated = "".join(
            cursor_to(row) + CLEAR_TO_LINE_END
            for row in range(old_bottom + 1, bottom + 1)
        )
        paint = (
            BEGIN_UPDATE + scroll_region(1, bottom) + vacated + rows + cursor_to(bottom)
        )
    else:
        margins = "" if same_layout else scroll_region(1, bottom)
        paint = BEGIN_UPDATE + SAVE_CURSOR + margins + rows + RESTORE_CURSOR
    return FrameUpdate(reserve, paint + END_UPDATE, old_bottom, bottom)


def release_commands(bottom: Optional[int]) -> str:
    """Restore scrolling and erase rows only when the old height is reliable."""
    body = BEGIN_UPDATE + SAVE_CURSOR + RESET_SCROLL_REGION
    if bottom is not None:
        body += cursor_to(bottom + 1) + CLEAR_TO_SCREEN_END
    return body + RESTORE_CURSOR + END_UPDATE


def recovery_commands(bottom: Optional[int], height: Optional[int]) -> str:
    """Cancel a partial escape sequence and release only confirmed rows."""
    commands = CANCEL_SEQUENCE + RESET_FORMAT + RESET_SCROLL_REGION
    if bottom is None:
        commands += RESTORE_CURSOR
    elif bottom == height:
        commands += cursor_to(bottom) + "\n"
    else:
        commands += cursor_to(bottom + 1) + CLEAR_TO_SCREEN_END + cursor_to(bottom)
    return commands + END_UPDATE
