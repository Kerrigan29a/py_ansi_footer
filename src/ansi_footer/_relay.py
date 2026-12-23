# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Route standard terminal output through a PTY while the timer is running."""

import fcntl
import os
import selectors
import sys
import termios
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, contextmanager
from threading import Lock, Thread
from typing import BinaryIO, Optional

from ansi_footer._errors import PresentationError, add_note
from ansi_footer._terminal_io import StreamWriter, _fileno, _write_bytes
from ansi_footer.footer import Footer

# This module is imported lazily only on systems with POSIX PTYs.
assert sys.platform != "win32"

_owners = {1: Lock(), 2: Lock()}


def _read_chunks(
    selector: selectors.BaseSelector, master: int, wake: int
) -> Iterator[bytes]:
    """Wait for output until woken, then drain the remaining bytes without blocking."""
    stopping = False
    while True:
        if not stopping:
            stopping = any(key.fd == wake for key, _ in selector.select())
        try:
            data = os.read(master, 65536)
        except BlockingIOError:
            if stopping:
                return
            continue
        if not data:
            return
        yield data


@contextmanager
def _forward(
    footer: Footer, master: BinaryIO, terminal: int
) -> Generator[None, None, None]:
    # Keep draining during widget views, even if a view is waiting for the
    # thread that's printing. A pipe wakes the reader immediately on exit.
    failure: Optional[BaseException] = None
    with selectors.DefaultSelector() as selector, ExitStack() as stack:
        wake, stop = os.pipe()
        stack.callback(os.close, wake)
        stack.callback(os.close, stop)
        selector.register(master, selectors.EVENT_READ)
        selector.register(wake, selectors.EVENT_READ)
        os.set_blocking(master.fileno(), False)

        def copy() -> None:
            nonlocal failure
            try:
                for data in _read_chunks(selector, master.fileno(), wake):
                    with footer._output_lock:
                        _write_bytes(terminal, data)
                        # Do not insert ANSI controls inside a split string,
                        # a prompt, or an unfinished multibyte character.
                        footer._partial_line = not data.endswith(b"\n")
            except BaseException as error:
                failure = error
                # Without a reader, writes would hang once the PTY fills.
                master.close()

        reader = Thread(target=copy, name="ansi-footer-output")
        try:
            reader.start()
            yield
        finally:
            os.write(stop, b"x")
            if reader.ident is not None:
                reader.join()
            footer._partial_line = False
            if failure is not None:
                raise failure


def _save_outputs(target: int, stack: ExitStack) -> dict[int, int]:
    """Claim and duplicate only the standard descriptors that share the terminal."""
    device = os.fstat(target).st_rdev
    # Take the snapshot first. A duplicate can reuse a closed standard descriptor.
    shared = [fd for fd in _owners if os.isatty(fd) and os.fstat(fd).st_rdev == device]
    saved = {}
    for fd in shared:
        owner = _owners[fd]
        if not owner.acquire(blocking=False):
            raise RuntimeError("another footer already owns this terminal")
        stack.callback(owner.release)
        original = os.dup(fd)
        stack.callback(os.close, original)
        saved[fd] = original
    return saved


def _connect(footer: Footer, target: int, stack: ExitStack) -> Callable[[], None]:
    saved = _save_outputs(target, stack)
    if not saved:
        return footer.render

    terminal = saved.get(target, target)
    primary, slave = os.openpty()
    stack.callback(os.close, slave)
    master = stack.enter_context(os.fdopen(primary, "rb", buffering=0))
    # Output processing (notably LF -> CRLF) belongs to the real terminal.
    attrs = termios.tcgetattr(slave)
    attrs[1] &= ~termios.OPOST
    termios.tcsetattr(slave, termios.TCSANOW, attrs)

    def copy_size() -> None:
        size = fcntl.ioctl(terminal, termios.TIOCGWINSZ, bytes(8))
        fcntl.ioctl(slave, termios.TIOCSWINSZ, size)

    copy_size()
    if target in saved:
        # Keep the application stream and any saved methods pointing to its
        # original descriptor. Only the renderer writes to the saved copy.
        stream = footer._stream
        writer = stack.enter_context(
            os.fdopen(
                terminal,
                "w",
                encoding=getattr(stream, "encoding", None),
                errors=getattr(stream, "errors", None),
                closefd=False,
            )
        )
        stack.callback(setattr, footer, "_writer", footer._writer)
        footer._writer = StreamWriter(writer)

    # On exit, restore the standard descriptors first. Keep both ends of the
    # PTY open until the reader has delivered the last bytes already written.
    streams = [s for s in (sys.stdout, sys.stderr) if _fileno(s) in saved]
    for output in streams:
        output.flush()
    stack.enter_context(_forward(footer, master, terminal))
    for fd, original in saved.items():
        inheritable = os.get_inheritable(fd)
        stack.callback(os.dup2, original, fd, inheritable)
        os.dup2(slave, fd, inheritable)
    for output in streams:
        stack.callback(output.flush)

    def render() -> None:
        copy_size()
        footer.render()

    return render


@contextmanager
def routed_output(
    footer: Footer, target: int
) -> Generator[Callable[[], None], None, None]:
    stack = ExitStack()
    primary = None
    try:
        try:
            render = _connect(footer, target, stack)
        except (OSError, ValueError, termios.error) as error:
            raise PresentationError(f"Cannot route terminal output: {error}") from error
        else:
            yield render
    except BaseException as error:
        primary = error
        raise
    finally:
        # A flush, descriptor restoration or reader failure must not mask
        # an application exception (including Ctrl-C) already in flight.
        try:
            stack.close()
        except Exception as error:
            message = f"Terminal output failed: {error}"
            if primary is None:
                raise PresentationError(message) from error
            add_note(primary, message)
