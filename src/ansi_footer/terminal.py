# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Probe the terminal background on request, before interactive work starts."""

import os
import sys
import time
from threading import TIMEOUT_MAX
from types import ModuleType
from typing import Optional, TextIO

from ansi_footer._color import is_dark_color, parse_color
from ansi_footer._errors import PresentationError, add_note
from ansi_footer._terminal_io import _write_bytes, _write_text
from ansi_footer._validation import require_seconds
from ansi_footer._windows_console import is_windows_console_input

_BACKGROUND_QUERY = "\033]11;?\007"
_CTRL_C_BYTE = b"\x03"
_CTRL_C_CHARACTER = "\x03"
_MAX_RESPONSE_BYTES = 256


def has_dark_background(
    fallback: bool = True,
    timeout: float = 2,
    *,
    input_stream: Optional[TextIO] = None,
    output_stream: Optional[TextIO] = None,
) -> bool:
    """Return whether the terminal reports a dark background.

    Run this optional OSC 11 query before prompts, workers or rendering.
    It briefly reads from `input_stream` (default `sys.stdin`) and writes to
    `output_stream` (default `sys.stdout`). Choose the output stream that
    will display the footer. The probe can consume pending keystrokes.

    Return `fallback` for non-interactive streams, an unrecognized reply or
    a timeout in seconds. Zero skips the query. A timeout outside the range
    from zero to `threading.TIMEOUT_MAX` or a nonfinite value raises
    `ValueError` before accessing either stream. Booleans raise `TypeError`.

    Windows requires a console input buffer. On POSIX, failure
    to restore the input mode raises `PresentationError`. Ctrl-C propagates
    as `KeyboardInterrupt` after cleanup.
    """
    timeout = require_seconds(timeout, "timeout")
    if timeout > TIMEOUT_MAX:
        raise ValueError(f"timeout must be at most {TIMEOUT_MAX} seconds")
    if timeout == 0:
        return fallback

    input_ = sys.stdin if input_stream is None else input_stream
    output = sys.stdout if output_stream is None else output_stream
    color = _query_background_color(timeout, input_, output)
    if color is None:
        return fallback
    return is_dark_color(color)


def _query_background_color(
    timeout: float,
    input_stream: TextIO,
    output: TextIO,
) -> Optional[tuple[int, int, int]]:
    response = _read_background_response(timeout, input_stream, output)
    if response is None:
        return None
    return _parse_background_response(response)


def _read_background_response(
    timeout: float,
    input_stream: TextIO,
    output: TextIO,
) -> Optional[str]:
    if not _streams_are_terminals(input_stream, output):
        return None
    if sys.platform == "win32":
        if not is_windows_console_input(input_stream):
            return None
        return _read_windows_response(timeout, output)
    else:
        return _read_posix_response(timeout, input_stream, output)


def _parse_background_response(response: str) -> Optional[tuple[int, int, int]]:
    """Extract the first OSC 11 color, terminated by BEL, ST or end of input."""
    _, marker, payload = response.partition("\033]11;")
    if not marker:
        return None
    color = payload.partition("\007")[0].partition("\033\\")[0]
    return parse_color(color)


def _posix_modules() -> Optional[tuple[ModuleType, ModuleType, ModuleType]]:
    try:
        import select
        import termios
        import tty
    except ImportError:
        return None
    if not hasattr(select, "select"):
        return None
    return select, termios, tty


def _read_posix_response(
    timeout: float,
    input_stream: TextIO,
    output: TextIO,
) -> Optional[str]:
    modules = _posix_modules()
    if modules is None:
        return None
    select, termios, tty = modules
    terminal_errors = (termios.error, OSError, ValueError)

    try:
        input_fd = input_stream.fileno()
        output_fd = output.fileno()
        old_attributes = termios.tcgetattr(input_fd)
    except (AttributeError, *terminal_errors):
        return None

    try:
        select.select([input_fd], [], [], 0)
    except (OSError, ValueError):
        return None

    try:
        try:
            tty.setraw(input_fd)
            _write_bytes(output_fd, _BACKGROUND_QUERY.encode())
            response = _read_posix_response_bytes(input_fd, timeout)
        except terminal_errors:
            response = None
    except BaseException as error:
        try:
            _restore_posix_terminal(termios, input_fd, old_attributes)
        except PresentationError as cleanup_error:
            add_note(
                error, f"Terminal input-mode restoration also failed: {cleanup_error}"
            )
        raise
    else:
        _restore_posix_terminal(termios, input_fd, old_attributes)
        return response


def _restore_posix_terminal(
    termios: ModuleType,
    input_fd: int,
    old_attributes: object,
) -> None:
    terminal_error = getattr(termios, "error")

    try:
        getattr(termios, "tcsetattr")(
            input_fd,
            getattr(termios, "TCSADRAIN"),
            old_attributes,
        )
    except (terminal_error, OSError, ValueError) as error:
        raise PresentationError(
            f"terminal input-mode restoration failed: {error}"
        ) from error


def _read_posix_response_bytes(input_fd: int, timeout: float) -> str:
    import select

    deadline = time.monotonic() + timeout
    response = bytearray()

    while len(response) < _MAX_RESPONSE_BYTES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        readable, _, _ = select.select([input_fd], [], [], remaining)
        if not readable:
            break
        chunk = os.read(input_fd, 1)
        if not chunk:
            break
        if chunk == _CTRL_C_BYTE:
            raise KeyboardInterrupt
        response.extend(chunk)
        if chunk == b"\x07" or response.endswith(b"\033\\"):
            break

    return response.decode(errors="ignore")


def _read_windows_response(timeout: float, output: TextIO) -> Optional[str]:
    try:
        import importlib

        msvcrt = importlib.import_module("msvcrt")
    except ImportError:
        return None

    try:
        _write_text(output, _BACKGROUND_QUERY)
        output.flush()
        return _read_windows_response_characters(msvcrt, timeout)
    except (OSError, ValueError):
        return None


def _read_windows_response_characters(msvcrt: ModuleType, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    response: list[str] = []

    while len(response) < _MAX_RESPONSE_BYTES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if bool(getattr(msvcrt, "kbhit")()):
            character = str(getattr(msvcrt, "getwch")())
            if character == _CTRL_C_CHARACTER:
                raise KeyboardInterrupt
            response.append(character)
            if character == "\007" or response[-2:] == ["\033", "\\"]:
                break
        else:
            time.sleep(min(remaining, 0.001))

    return "".join(response)


def _streams_are_terminals(input_stream: TextIO, output: TextIO) -> bool:
    try:
        return os.isatty(input_stream.fileno()) and os.isatty(output.fileno())
    except (AttributeError, OSError, ValueError):
        return False
