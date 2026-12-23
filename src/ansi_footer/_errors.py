# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Preserve the application error when terminal cleanup fails too."""

import sys


class PresentationError(Exception):
    """A terminal operation failed during setup, output or restoration.

    Check the chained exception for the underlying error. If application
    code is already raising, cleanup failures are attached to that exception
    as notes.
    """


def add_note(error: BaseException, note: str) -> None:
    """Keep cleanup failures on the primary exception on every Python version."""
    if sys.version_info >= (3, 11):
        error.add_note(note)
    else:
        error.__dict__.setdefault("__notes__", []).append(note)
