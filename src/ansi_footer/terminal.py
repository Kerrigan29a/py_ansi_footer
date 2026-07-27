# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
import sys
import time
from types import ModuleType
from typing import TextIO

from ansi_footer._color import is_dark_color, parse_color
from ansi_footer._errors import PresentationError
from ansi_footer._terminal_io import _write_bytes, _write_text
from ansi_footer._windows_console import is_windows_console_input

_BACKGROUND_QUERY = "\033]11;?\007"
_CTRL_C_BYTE = b"\x03"
_CTRL_C_CHARACTER = "\x03"
_MAX_RESPONSE_BYTES = 256

################################################################################
# region Background Query
###


def has_dark_background(
    fallback: bool = True,
    timeout: float = 2,
    *,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
) -> bool:
    """Return whether the terminal reports a dark background.

    The check sends an OSC 11 background-color query and briefly reads from the
    terminal input for the response. It is opt-in terminal probing, not part of
    Footer rendering.

    Call it at program startup, before starting worker threads, before
    rendering with Footer, and before any code may read from stdin with
    `input()` or similar APIs. Do not call it while another thread or prompt may
    read from stdin.

    By default the query reads from `sys.stdin` and writes to `sys.stdout`.
    Pass the same output stream that Footer will render to when using a
    different output stream.

    On Windows, the selected input stream must resolve to a console input-buffer
    handle because the underlying reader consumes process console input. A
    non-console or unverifiable input stream returns `fallback` without sending
    the query.

    If the input or output stream is not interactive, the terminal does not
    answer in time, or the response cannot be parsed, `fallback` is returned.
    A zero timeout returns `fallback` without inspecting the streams or sending
    a query. Unexpected errors propagate. On POSIX, failure to restore terminal
    input mode also propagates because the terminal may remain in raw mode.
    Pressing Ctrl-C during the probe raises `KeyboardInterrupt` after restoring
    the terminal input mode.
    """

    if timeout < 0:
        raise ValueError("timeout must be non-negative")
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
) -> tuple[int, int, int] | None:
    response = _read_background_response(timeout, input_stream, output)
    if response is None:
        return None
    return _parse_background_response(response)


def _read_background_response(
    timeout: float,
    input_stream: TextIO,
    output: TextIO,
) -> str | None:
    if not _streams_are_terminals(input_stream, output):
        return None
    if sys.platform == "win32":
        if not is_windows_console_input(input_stream):
            return None
        return _read_windows_response(timeout, output)
    return _read_posix_response(timeout, input_stream, output)


def _parse_background_response(response: str) -> tuple[int, int, int] | None:
    marker = "\033]11;"
    start = response.find(marker)
    if start < 0:
        return None

    start += len(marker)
    end = _response_end(response, start)
    return parse_color(response[start:end])


# endregion
################################################################################
# region Background Query - POSIX
###


def _read_posix_response(
    timeout: float,
    input_stream: TextIO,
    output: TextIO,
) -> str | None:
    try:
        import select
        import termios
        import tty
    except ImportError:
        return None

    if not hasattr(select, "select"):
        return None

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
            error.add_note(
                f"Terminal input-mode restoration also failed: {cleanup_error}"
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


# endregion
################################################################################
# region Background Query - Windows
###


def _read_windows_response(timeout: float, output: TextIO) -> str | None:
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
            text = "".join(response)
            if character == "\007" or text.endswith("\033\\"):
                break
        else:
            time.sleep(min(remaining, 0.001))

    return "".join(response)


# endregion
################################################################################
# region Common
###


def _streams_are_terminals(input_stream: TextIO, output: TextIO) -> bool:
    try:
        return os.isatty(input_stream.fileno()) and os.isatty(output.fileno())
    except (AttributeError, OSError, ValueError):
        return False


def _response_end(response: str, start: int) -> int:
    terminators = [
        index
        for index in (
            response.find("\007", start),
            response.find("\033\\", start),
        )
        if index >= 0
    ]
    if not terminators:
        return len(response)
    return min(terminators)


# endregion
################################################################################
