# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Validate counts and estimates without treating booleans as numbers."""

from math import isfinite
from numbers import Real
from typing import Optional


def validate_eta_seconds(value: object) -> Optional[float]:
    """Normalize an application estimate before displaying or aggregating it."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError("eta_seconds must be a real number or None")
    try:
        seconds = float(value)
    except OverflowError as error:
        raise ValueError("eta_seconds exceeds the floating-point range") from error
    if not isfinite(seconds) or seconds < 0:
        raise ValueError("eta_seconds must be finite and nonnegative")
    return seconds


def require_int(value: object, name: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int")
    return value


def require_positive_int(value: object, name: str) -> int:
    value = require_int(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def require_non_negative_int(value: object, name: str) -> int:
    value = require_int(value, name)
    if value < 0:
        raise ValueError(f"{name} must be greater than or equal to 0")
    return value
