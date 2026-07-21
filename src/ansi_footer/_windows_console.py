# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from typing import Any, TextIO

_ENABLE_PROCESSED_OUTPUT = 0x0001
_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


def is_windows_console_input(stream: TextIO) -> bool:
    modules = _import_windows_console_modules()
    if modules is None:
        return False
    ctypes, msvcrt, wintypes = modules

    get_osfhandle = getattr(msvcrt, "get_osfhandle", None)
    win_dll = getattr(ctypes, "WinDLL", None)
    if not callable(get_osfhandle) or not callable(win_dll):
        return False

    try:
        handle = get_osfhandle(stream.fileno())
        kernel32 = win_dll("kernel32", use_last_error=True)
        _configure_windows_console_input_api(kernel32, wintypes)
        event_count = ctypes.c_uint32()
        return bool(
            kernel32.GetNumberOfConsoleInputEvents(
                handle,
                ctypes.byref(event_count),
            )
        )
    except (AttributeError, OSError, ValueError):
        return False


def enable_windows_virtual_terminal(stream: TextIO) -> bool:
    modules = _import_windows_console_modules()
    if modules is None:
        return False
    ctypes, msvcrt, wintypes = modules

    get_osfhandle = getattr(msvcrt, "get_osfhandle", None)
    win_dll = getattr(ctypes, "WinDLL", None)
    if not callable(get_osfhandle) or not callable(win_dll):
        return False

    try:
        handle = get_osfhandle(stream.fileno())
    except (AttributeError, OSError, ValueError):
        return False

    try:
        kernel32 = win_dll("kernel32", use_last_error=True)
        _configure_windows_console_api(kernel32, wintypes)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
    except (AttributeError, OSError, ValueError):
        return False

    requested_mode = (
        mode.value | _ENABLE_PROCESSED_OUTPUT | _ENABLE_VIRTUAL_TERMINAL_PROCESSING
    )
    if requested_mode == mode.value:
        return True
    try:
        return bool(kernel32.SetConsoleMode(handle, requested_mode))
    except (AttributeError, OSError, ValueError):
        return False


def _import_windows_console_modules() -> tuple[Any, Any, Any] | None:
    try:
        import ctypes
        import msvcrt
    except ImportError:
        return None

    try:
        import ctypes.wintypes as wintypes
    except ImportError:
        try:
            wintypes = getattr(ctypes, "wintypes")
        except AttributeError:
            return None

    return ctypes, msvcrt, wintypes


def _configure_windows_console_api(kernel32: Any, wintypes: Any) -> None:
    get_console_mode = getattr(kernel32, "GetConsoleMode")
    set_console_mode = getattr(kernel32, "SetConsoleMode")

    get_console_mode.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
    get_console_mode.restype = wintypes.BOOL
    set_console_mode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    set_console_mode.restype = wintypes.BOOL


def _configure_windows_console_input_api(kernel32: Any, wintypes: Any) -> None:
    get_input_events = getattr(kernel32, "GetNumberOfConsoleInputEvents")

    get_input_events.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
    get_input_events.restype = wintypes.BOOL
