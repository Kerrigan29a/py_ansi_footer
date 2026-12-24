# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Manage a terminal window or tab title independently of the display."""

import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Optional, TextIO, Union

from ansi_footer._errors import PresentationError, add_note
from ansi_footer._terminal_io import (
    StreamWriter,
    _fileno,
    _stream_is_terminal,
    flush_terminal,
    write_terminal,
)
from ansi_footer._windows_console import WindowsConsoleWriter
from ansi_footer.ansi import RESTORE_WINDOW_TITLE, SAVE_WINDOW_TITLE, title_command


@contextmanager
def window_title(
    title: str, *, restore: Optional[str] = None, stream: Optional[TextIO] = None
) -> Generator[Callable[[str], None], None, None]:
    """Set a temporary window title and yield a function to update it.

    The default asks the terminal to save and restore its title. On terminals
    without the xterm title stack, pass the text to leave on exit as `restore`.
    No input is read. The stream defaults to the current `sys.stdout`.
    A redirected stream or `TERM=dumb` disables all title output.

    Call the setter within the block, on the thread that owns the title.
    Control characters are stripped. A failed write or flush raises
    `PresentationError`. Restoration is attempted once, even on an exception.

        >>> from io import StringIO
        >>> output = StringIO()
        >>> with window_title("Build", stream=output) as set_title:
        ...     set_title("Build · 3/5")
        >>> output.getvalue()
        ''
    """
    output = stream if stream is not None else sys.stdout
    writer: Union[StreamWriter, WindowsConsoleWriter, None]
    if not _stream_is_terminal(output):
        writer = None
    elif sys.platform == "win32" and _fileno(output) is not None:
        writer = WindowsConsoleWriter(output)
    else:
        writer = StreamWriter(output)
    active = True

    def set_title(text: str) -> None:
        if not active:
            raise RuntimeError("window title context has ended")
        if writer is not None:
            write_terminal(writer, title_command(text))
            flush_terminal(writer)

    final = RESTORE_WINDOW_TITLE if restore is None else title_command(restore)
    if writer is not None and restore is None:
        write_terminal(writer, SAVE_WINDOW_TITLE)
    primary = None
    try:
        set_title(title)
        yield set_title
    except BaseException as error:
        primary = error
        raise
    finally:
        active = False
        if writer is not None:
            try:
                # Retrying an ambiguous pop could consume an outer title.
                write_terminal(writer, final)
                flush_terminal(writer)
            except PresentationError as cleanup:
                if primary is None:
                    raise
                add_note(primary, f"Window title restoration also failed: {cleanup}")
