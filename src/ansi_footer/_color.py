# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import re
from typing import Optional

_RGB_PATTERN = re.compile(r"^rgb:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)$")
_HEX_PATTERN = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{12})$")


def parse_color(value: str) -> Optional[tuple[int, int, int]]:
    if match := _RGB_PATTERN.match(value):
        red, green, blue = match.groups()
        return (
            _normalize_hex_component(red),
            _normalize_hex_component(green),
            _normalize_hex_component(blue),
        )

    if match := _HEX_PATTERN.match(value):
        hex_value = match.group(1)
        if len(hex_value) == 6:
            return (
                int(hex_value[0:2], 16),
                int(hex_value[2:4], 16),
                int(hex_value[4:6], 16),
            )
        return (
            _normalize_hex_component(hex_value[0:4]),
            _normalize_hex_component(hex_value[4:8]),
            _normalize_hex_component(hex_value[8:12]),
        )

    return None


def is_dark_color(color: tuple[int, int, int]) -> bool:
    darkest = min(color)
    brightest = max(color)
    lightness = (darkest + brightest) / (2 * 255)
    return lightness < 0.5


def _normalize_hex_component(component: str) -> int:
    maximum = (16 ** len(component)) - 1
    normalized: int = ((int(component, 16) * 255) + (maximum // 2)) // maximum
    return normalized
