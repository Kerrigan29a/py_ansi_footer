# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Validate integer inputs without treating booleans as item counts."""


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
