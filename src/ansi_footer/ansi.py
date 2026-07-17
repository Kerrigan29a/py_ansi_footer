# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Small ANSI sequence helpers."""


def reset_format() -> str:
    return "\033[0m"


def clear_line() -> str:
    return "\r\033[2K"


def cursor_to(row: int, column: int = 1) -> str:
    if row <= 0:
        raise ValueError("row must be positive")
    if column <= 0:
        raise ValueError("column must be positive")
    return f"\033[{row};{column}H"


def save_cursor() -> str:
    return "\0337"


def restore_cursor() -> str:
    return "\0338"


def scroll_region(top: int, bottom: int) -> str:
    if top <= 0:
        raise ValueError("top must be positive")
    if bottom < top:
        raise ValueError("bottom must be greater than or equal to top")
    return f"\033[{top};{bottom}r"


def reset_scroll_region() -> str:
    return "\033[r"


def window_title(text: str) -> str:
    return f"\033]2;{_safe_control_text(text)}\007"


def save_window_title() -> str:
    return "\033[22;2t"


def restore_window_title() -> str:
    return "\033[23;2t"


def _safe_control_text(text: str) -> str:
    return text.replace("\033", "").replace("\007", "")
