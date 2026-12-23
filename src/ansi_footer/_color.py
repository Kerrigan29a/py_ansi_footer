# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Parse terminal color replies into eight-bit RGB components."""

import re
from typing import Optional

_RGB_PATTERN = re.compile(r"^rgb:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)$")
_HEX_PATTERN = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{12})$")


def parse_color(value: str) -> Optional[tuple[int, int, int]]:
    """Accept an X11 rgb triplet or a six- or twelve-digit hex color."""
    if match := _RGB_PATTERN.match(value):
        red, green, blue = match.groups()
    elif match := _HEX_PATTERN.match(value):
        digits = match.group(1)
        width = len(digits) // 3
        red, green, blue = digits[:width], digits[width:-width], digits[-width:]
    else:
        return None

    return (
        _normalize_hex_component(red),
        _normalize_hex_component(green),
        _normalize_hex_component(blue),
    )


def is_dark_color(color: tuple[int, int, int]) -> bool:
    """Return whether HSL lightness is strictly below one half."""
    return min(color) + max(color) < 255


def _normalize_hex_component(component: str) -> int:
    maximum = (16 ** len(component)) - 1
    normalized: int = ((int(component, 16) * 255) + (maximum // 2)) // maximum
    return normalized
