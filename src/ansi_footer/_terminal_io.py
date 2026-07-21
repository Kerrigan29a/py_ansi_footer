# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
from typing import TextIO


def _write_text(stream: TextIO, text: str) -> None:
    offset = 0
    while offset < len(text):
        written = stream.write(text[offset:])
        offset += _validate_write_count(len(text) - offset, written)


def _write_bytes(file_descriptor: int, data: bytes) -> None:
    offset = 0
    while offset < len(data):
        written = os.write(file_descriptor, data[offset:])
        offset += _validate_write_count(len(data) - offset, written)


def _validate_write_count(remaining: int, written: object) -> int:
    if (
        not isinstance(written, int)
        or isinstance(written, bool)
        or not 1 <= written <= remaining
    ):
        raise OSError(
            "invalid terminal write count: expected an integer from "
            f"1 to {remaining}, got {written!r}"
        )
    return written
