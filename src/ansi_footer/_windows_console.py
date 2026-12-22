# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from typing import Any, Optional, TextIO

_ENABLE_PROCESSED_OUTPUT = 0x0001
_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


def _import_windows_console_modules() -> Optional[tuple[Any, Any, Any]]:
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes
    except ImportError:
        return None
    return ctypes, msvcrt, wintypes


def _console_api(stream: TextIO) -> Optional[tuple[Any, Any, Any, int]]:
    modules = _import_windows_console_modules()
    if modules is None:
        return None
    ctypes, msvcrt, wintypes = modules

    get_osfhandle = getattr(msvcrt, "get_osfhandle", None)
    win_dll = getattr(ctypes, "WinDLL", None)
    if not callable(get_osfhandle) or not callable(win_dll):
        return None

    try:
        handle = get_osfhandle(stream.fileno())
        kernel32 = win_dll("kernel32", use_last_error=True)
    except (AttributeError, OSError, ValueError):
        return None
    return ctypes, wintypes, kernel32, handle


def is_windows_console_input(stream: TextIO) -> bool:
    console = _console_api(stream)
    if console is None:
        return False
    ctypes, wintypes, kernel32, handle = console

    try:
        get_events = kernel32.GetNumberOfConsoleInputEvents
        get_events.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
        get_events.restype = wintypes.BOOL
        event_count = ctypes.c_uint32()
        return bool(get_events(handle, ctypes.byref(event_count)))
    except (AttributeError, OSError, ValueError):
        return False


def enable_windows_virtual_terminal(stream: TextIO) -> bool:
    console = _console_api(stream)
    if console is None:
        return False
    ctypes, wintypes, kernel32, handle = console

    try:
        get_mode = kernel32.GetConsoleMode
        get_mode.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
        get_mode.restype = wintypes.BOOL
        set_mode = kernel32.SetConsoleMode
        set_mode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        set_mode.restype = wintypes.BOOL

        mode = ctypes.c_uint32()
        if not get_mode(handle, ctypes.byref(mode)):
            return False
        requested = (
            mode.value | _ENABLE_PROCESSED_OUTPUT | _ENABLE_VIRTUAL_TERMINAL_PROCESSING
        )
        return requested == mode.value or bool(set_mode(handle, requested))
    except (AttributeError, OSError, ValueError):
        return False
