# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Periodic rendering while work runs on the calling thread."""

import os
import sys
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from threading import TIMEOUT_MAX, Event, Lock, Thread
from typing import Optional

from ansi_footer._errors import add_note
from ansi_footer._terminal_io import _fileno
from ansi_footer._windows_console import WindowsConsoleWriter
from ansi_footer.footer import Footer

# A Windows process can be attached to at most one console.
_console_owner = Lock()


@contextmanager
def auto_refresh(
    footer: Footer, *, interval: float = 0.1
) -> Generator[None, None, None]:
    """Refresh an open footer during a blocking operation.

    Use inside a `Footer` context. Entry renders once. On a live terminal
    a timer thread then waits `interval` seconds between renders. Supply a
    positive number up to `threading.TIMEOUT_MAX`. Exiting joins the thread,
    restores the original writer and leaves the footer open for the next stage.

    Update widgets inside the block. Leave footer operations to the timer
    and wait for all writers before exiting. On POSIX with PTY support,
    standard descriptors sharing the terminal are redirected process-wide.
    Earlier descriptor copies and direct device writes bypass this protection.
    On a native Windows console each frame uses one write. A partial write
    raises `PresentationError` because another writer could interrupt a retry.
    For other streams the caller must coordinate concurrent writes.

    An initial render failure prevents entry. Later failures surface on exit.
    When the work also raises, its exception receives a note about the display
    failure and stays primary.

    A redirected stream runs the same work and stays silent.

        >>> from io import StringIO
        >>> from ansi_footer import Footer, Status, auto_refresh
        >>> output = StringIO()
        >>> with Footer(stream=output) as footer:
        ...     task = footer.add(Status("Preparing")).start()
        ...     with auto_refresh(footer):
        ...         task.update("Ready")
        ...     task.finish_as_success()
        >>> output.getvalue()
        ''
    """
    if isinstance(interval, bool) or not isinstance(interval, (int, float)):
        raise TypeError("interval must be a number of seconds")
    if not 0 < interval <= TIMEOUT_MAX:
        raise ValueError(f"interval must be positive and at most {TIMEOUT_MAX} seconds")

    with ExitStack() as stack:
        render = footer.render
        live = footer.supports_live_rendering
        target = _fileno(footer._stream) if live else None
        if target is not None:
            if sys.platform == "win32":
                if not _console_owner.acquire(blocking=False):
                    raise RuntimeError("another footer already owns this terminal")
                stack.callback(_console_owner.release)
                footer._flush()
                writer = WindowsConsoleWriter(footer._stream)
                stack.enter_context(footer._use_writer(writer))
            elif os.name == "posix" and hasattr(os, "openpty"):
                from ansi_footer._relay import routed_output

                render = stack.enter_context(routed_output(footer, target))
        render()
        if live:
            stack.enter_context(_timer(render, interval))
        yield


@contextmanager
def _timer(render: Callable[[], None], interval: float) -> Generator[None, None, None]:
    stop = Event()
    draw_error: Optional[BaseException] = None

    def refresh() -> None:
        nonlocal draw_error
        try:
            while not stop.wait(interval):
                render()
        except BaseException as error:
            draw_error = error

    thread = Thread(target=refresh, name="ansi-footer")
    work_error = None
    try:
        thread.start()
        yield
    except BaseException as error:
        work_error = error
        raise
    finally:
        stop.set()
        if thread.ident is not None:
            thread.join()
        if draw_error is not None:
            if work_error is None:
                raise draw_error
            add_note(work_error, f"Footer refresh also failed: {draw_error}")
