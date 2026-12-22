# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import sys


class PresentationError(Exception):
    """A terminal presentation operation failed."""


def add_note(error: BaseException, note: str) -> None:
    """Keep cleanup failures on the primary exception on every Python version."""
    if sys.version_info >= (3, 11):
        error.add_note(note)
    else:
        error.__dict__.setdefault("__notes__", []).append(note)
