# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Write complete frames to streams and forward byte sequences to descriptors."""

import os
import sys
from collections.abc import Callable
from functools import partial
from io import TextIOWrapper
from threading import current_thread, main_thread
from typing import Optional, TextIO, TypeVar, Union

from ansi_footer._errors import PresentationError
from ansi_footer._windows_console import (
    WindowsConsoleWriter,
    enable_windows_virtual_terminal,
)

_Chunk = TypeVar("_Chunk", str, bytes)


def _fileno(stream: TextIO) -> Optional[int]:
    try:
        return stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None


def _stream_is_terminal(stream: TextIO) -> bool:
    if os.environ.get("TERM") == "dumb":
        return False
    descriptor = _fileno(stream)
    if descriptor is None:
        return _stream_reports_terminal(stream)
    if sys.platform == "win32":
        return enable_windows_virtual_terminal(stream)
    else:
        try:
            return os.isatty(descriptor)
        except (OSError, ValueError):
            return _stream_reports_terminal(stream)


def _stream_reports_terminal(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, OSError, ValueError):
        return False


class StreamWriter:
    """Write all of a frame, including any short writes from the stream."""

    reserve_separately = True

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def _use_buffer(self) -> bool:
        # TextIOWrapper is not thread-safe. Its binary buffer serializes
        # writes. Respect custom streams' text interfaces.
        return (
            type(self._stream) is TextIOWrapper
            and current_thread() is not main_thread()
        )

    def write(self, text: str) -> None:
        if self._use_buffer():
            data = text.replace("\n", os.linesep).encode(
                self._stream.encoding, self._stream.errors or "strict"
            )
            _write_all(self._stream.buffer.write, data)
        else:
            _write_text(self._stream, text)

    def flush(self) -> None:
        if self._use_buffer():
            self._stream.buffer.flush()
        else:
            self._stream.flush()


TerminalWriter = Union[StreamWriter, WindowsConsoleWriter]


def write_terminal(writer: TerminalWriter, text: str) -> None:
    """Report a failed terminal write without masking interrupts."""
    try:
        writer.write(text)
    except (OSError, ValueError) as error:
        raise PresentationError(f"terminal write failed: {error}") from error


def flush_terminal(writer: TerminalWriter) -> None:
    """Keep flushing separate so a retry never repeats completed output."""
    try:
        writer.flush()
    except (OSError, ValueError) as error:
        raise PresentationError(f"terminal flush failed: {error}") from error


def _write_text(stream: TextIO, text: str) -> None:
    _write_all(stream.write, text)


def _write_bytes(file_descriptor: int, data: bytes) -> None:
    _write_all(partial(os.write, file_descriptor), data)


def _write_all(write: Callable[[_Chunk], int], data: _Chunk) -> None:
    offset = 0
    while offset < len(data):
        written = write(data[offset:])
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
