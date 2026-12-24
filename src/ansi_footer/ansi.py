# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""ANSI commands used by the renderer. Coordinates start at one."""

import re

RESET_FORMAT = "\033[0m"
CANCEL_SEQUENCE = "\030"
CLEAR_TO_LINE_END = "\033[K"
CLEAR_TO_SCREEN_END = "\033[J"
BEGIN_UPDATE = "\033[?2026h"
END_UPDATE = "\033[?2026l"
SAVE_CURSOR = "\0337"
RESTORE_CURSOR = "\0338"
RESET_SCROLL_REGION = "\033[r"
SAVE_WINDOW_TITLE = "\033[22;2t"
RESTORE_WINDOW_TITLE = "\033[23;2t"
TITLE_PREFIX = "\033]2;"


def cursor_to(row: int, column: int = 1) -> str:
    """Position the cursor at a positive row and column."""
    if row <= 0:
        raise ValueError("row must be positive")
    if column <= 0:
        raise ValueError("column must be positive")
    return f"\033[{row};{column}H"


def scroll_region(top: int, bottom: int) -> str:
    """Restrict scrolling to the inclusive range of terminal rows."""
    if top <= 0:
        raise ValueError("top must be positive")
    if bottom < top:
        raise ValueError("bottom must be greater than or equal to top")
    return f"\033[{top};{bottom}r"


def title_command(text: str) -> str:
    """Keep control characters out of the OSC 2 payload."""
    title = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", text)
    return f"{TITLE_PREFIX}{title}\007"
