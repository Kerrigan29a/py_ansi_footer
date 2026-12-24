# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Validate counts and estimates without treating booleans as numbers."""

from math import isfinite
from numbers import Real
from typing import Optional


def validate_eta_seconds(value: object) -> Optional[float]:
    """Normalize an application estimate before displaying or aggregating it."""
    return None if value is None else require_seconds(value, "eta_seconds")


def require_seconds(value: object, name: str) -> float:
    """Convert a nonnegative duration to finite seconds."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number")
    try:
        seconds = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} exceeds the floating-point range") from error
    if not isfinite(seconds) or seconds < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return seconds


def finite_ratio(amount: float, divisor: Optional[float]) -> Optional[float]:
    """Leave a rate or duration unknown when the quotient cannot be represented."""
    if divisor is None or divisor <= 0:
        return None
    try:
        value = amount / divisor
    except OverflowError:
        # Integer counters can exceed the range of floating-point estimates.
        return None
    return value if isfinite(value) else None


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
