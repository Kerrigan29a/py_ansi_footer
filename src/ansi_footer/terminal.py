# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
import sys
import time
from types import ModuleType

from ansi_footer._color import is_dark_color, parse_color

_BACKGROUND_QUERY = "\033]11;?\007"
_MAX_RESPONSE_BYTES = 256

################################################################################
# region Background Query
###


def has_dark_background(fallback: bool = True, timeout: float = 2) -> bool:
    """Return whether the terminal reports a dark background.

    The check sends an OSC 11 background-color query and briefly reads from the
    terminal input for the response. It is opt-in terminal probing, not part of
    Footer rendering.

    Call it at program startup, before starting worker threads, before
    rendering with Footer, and before any code may read from stdin with
    `input()` or similar APIs. Do not call it while another thread or prompt may
    read from stdin.

    If the stream is not interactive, the terminal does not answer in time, or
    the response cannot be parsed, `fallback` is returned.
    """

    if timeout < 0:
        raise ValueError("timeout must be non-negative")

    try:
        color = _query_background_color(timeout)
    except Exception:
        return fallback
    if color is None:
        return fallback
    return is_dark_color(color)


def _query_background_color(timeout: float) -> tuple[int, int, int] | None:
    response = _read_background_response(timeout)
    if response is None:
        return None
    return _parse_background_response(response)


def _read_background_response(timeout: float) -> str | None:
    if not _standard_streams_are_terminals():
        return None
    if sys.platform == "win32":
        return _read_windows_response(timeout)
    return _read_posix_response(timeout)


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


def _read_posix_response(timeout: float) -> str | None:
    import termios
    import tty

    input_fd = sys.stdin.fileno()
    output_fd = sys.stdout.fileno()
    old_attributes = termios.tcgetattr(input_fd)
    try:
        tty.setraw(input_fd)
        os.write(output_fd, _BACKGROUND_QUERY.encode())
        return _read_posix_response_bytes(input_fd, timeout)
    except OSError:
        return None
    finally:
        termios.tcsetattr(input_fd, termios.TCSADRAIN, old_attributes)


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
        response.extend(chunk)
        if chunk == b"\x07" or response.endswith(b"\033\\"):
            break

    return response.decode(errors="ignore")


# endregion
################################################################################
# region Background Query - Windows
###


def _read_windows_response(timeout: float) -> str | None:
    try:
        import importlib

        msvcrt = importlib.import_module("msvcrt")
    except ImportError:
        return None

    sys.stdout.write(_BACKGROUND_QUERY)
    sys.stdout.flush()
    return _read_windows_response_characters(msvcrt, timeout)


def _read_windows_response_characters(msvcrt: ModuleType, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    response: list[str] = []

    while len(response) < _MAX_RESPONSE_BYTES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if bool(getattr(msvcrt, "kbhit")()):
            character = str(getattr(msvcrt, "getwch")())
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


def _standard_streams_are_terminals() -> bool:
    try:
        return os.isatty(sys.stdin.fileno()) and os.isatty(sys.stdout.fileno())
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
