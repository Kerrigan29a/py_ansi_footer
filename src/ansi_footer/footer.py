# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Manage the lifetime and output of a live terminal footer."""

import os
import sys
from enum import Enum, auto
from threading import Lock
from types import TracebackType
from typing import Callable, Optional, TextIO, TypeVar, Union

from ansi_footer._errors import PresentationError, add_note
from ansi_footer._frame import (
    FrameUpdate,
    fit_footer,
    live_rows,
    plan_update,
    recovery_commands,
    release_commands,
)
from ansi_footer._terminal_io import StreamWriter, _fileno
from ansi_footer._widget import Widget, WidgetT
from ansi_footer._windows_console import (
    WindowsConsoleWriter,
    enable_windows_virtual_terminal,
)
from ansi_footer.ansi import RESTORE_WINDOW_TITLE, SAVE_WINDOW_TITLE, window_title
from ansi_footer.style import DEFAULT_STYLE, Style
from ansi_footer.widgets._layout import snapshot_children, view_children

_FooterT = TypeVar("_FooterT", bound="Footer")
_FALLBACK_TEXT_WIDTH = 80


class _TitlePhase(Enum):
    INACTIVE = auto()
    ACTIVE = auto()
    RESTORE_AMBIGUOUS = auto()
    RESTORE_FLUSH_PENDING = auto()


class Footer:
    """Reserve terminal rows for widgets while normal output scrolls above them.

    Use one footer per terminal, preferably as a context manager. `stream`
    defaults to the current `sys.stdout`. Set `clear_on_exit=False` to print
    a final snapshot after releasing the live rows. `style` controls markers,
    bars, tree prefixes and time estimates.

    To select one root widget per frame, pass a function as `layout`.
    It receives `(columns, available_rows)` and returns a widget or `None`.
    The live budget excludes space for ordinary output and can be zero.
    The final snapshot receives `available_rows=None` and may scroll.
    A footer with a layout owns the whole budget and rejects `add()`.
    Redirected output skips the callback.

    Keep rendering and lifecycle operations on one thread. Workers may update
    built-in widgets. While `auto_refresh` is active, let its timer own rendering.
    A terminal write or flush failure raises `PresentationError`.
    """

    def __init__(
        self,
        *,
        stream: Optional[TextIO] = None,
        clear_on_exit: bool = True,
        style: Style = DEFAULT_STYLE,
        layout: Optional[Callable[[int, Optional[int]], Optional[Widget]]] = None,
    ) -> None:
        self._stream = stream if stream is not None else sys.stdout
        self._writer: Union[StreamWriter, WindowsConsoleWriter] = StreamWriter(
            self._stream
        )
        self._final_output_due = not clear_on_exit
        self._style = style
        self._layout = layout
        self._widgets: list[Widget] = []
        self._animation_step = 0
        self._footprint_terminal_height: Optional[int] = None
        self._previous: list[str] = []
        # None means idle. An empty string leaves only the flush to retry.
        self._pending_cleanup: Optional[str] = None
        self._output_lock = Lock()
        self._partial_line = False
        self._columns = 0
        self._finished = False
        self._title_phase = _TitlePhase.INACTIVE
        self._is_terminal = _stream_is_terminal(self._stream)

    def __enter__(self: _FooterT) -> _FooterT:
        """Return the footer without drawing or reading terminal input."""
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        """Finish the footer and preserve an active application exception."""
        try:
            self.finish()
        except PresentationError as cleanup_error:
            if exc is None:
                raise
            add_note(exc, f"Footer cleanup also failed: {cleanup_error}")

    def add(self, widget: WidgetT) -> WidgetT:
        """Append a widget and return it for later updates.

        A custom widget implements `view(columns, style, *, animation_step=None)`
        and returns a list of strings, each within the given cell budget.
        An empty list takes no space. Adding to a closed footer or a footer
        with a `layout` callback raises `RuntimeError`.
        """
        self._require_open()
        if self._layout is not None:
            raise RuntimeError(
                "a footer with a layout cannot accept additional widgets"
            )
        self._widgets.append(widget)
        return widget

    def set_title(self, title: str) -> None:
        """Request a window title change on a live terminal.

        The first call asks the terminal to save the original title. Restoration
        on exit depends on terminal support for the xterm title stack. Use a
        group heading for a temporary message when restoration is essential.
        """
        self._require_open()
        if not self._is_terminal:
            return
        if self._title_phase in (
            _TitlePhase.RESTORE_AMBIGUOUS,
            _TitlePhase.RESTORE_FLUSH_PENDING,
        ):
            self._restore_title_if_needed()
        if self._title_phase is _TitlePhase.INACTIVE:
            self._write(SAVE_WINDOW_TITLE)
            self._title_phase = _TitlePhase.ACTIVE
        self._write(window_title(title))
        self._flush()

    def render(self) -> None:
        """Draw one frame, writing only changed rows at a stable size.

        Call between application writes. All widgets in a frame share an
        animation step. If the dimensions are unknown, release any live area
        and skip the views. A closed footer raises `RuntimeError`.
        """
        self._require_open()
        if not self._is_terminal:
            return

        terminal_size = _terminal_dimensions(self._stream)
        with self._output_lock:
            self._resume_cleanup()
            if not terminal_size.columns or not terminal_size.lines:
                if self._previous:
                    self._release(terminal_size)
                return

        terminal_height = terminal_size.lines
        if self._footprint_terminal_height != terminal_height:
            self._footprint_terminal_height = None

        columns = terminal_size.columns
        capacity = live_rows(terminal_size)
        lines = self._view(columns, capacity)
        self._animation_step += 1
        lines = fit_footer(lines, columns, capacity, self._style.ellipsis)
        update = plan_update(
            lines,
            terminal_size,
            previous=self._previous,
            previous_height=self._footprint_terminal_height,
            previous_columns=self._columns,
        )
        # A view can wait for a worker that's printing. Reserve the terminal
        # only for the commands that actually borrow the cursor.
        with self._output_lock:
            if self._partial_line:
                return
            if not lines and self._previous:
                self._release(terminal_size)
            elif update is not None:
                self._apply_update(update, terminal_height)
                self._footprint_terminal_height = terminal_height
                self._previous = lines
            self._columns = columns

    def _apply_update(self, update: FrameUpdate, height: int) -> None:
        # Only claim new rows once the terminal has accepted the scroll.
        bottom = update.old_bottom
        try:
            if update.reserve and self._writer.reserve_separately:
                self._write(update.reserve)
                bottom = update.bottom
                self._flush()
                self._write(update.paint)
            else:
                self._write(update.reserve + update.paint)
            self._flush()
        except BaseException as error:
            self._abort_frame(error, bottom, height)
            raise

    def clear(self) -> None:
        """Release the live rows and scrolling margins without removing widgets.

        A later render can reserve space again. After a resize the old rows
        may contain ordinary output, so only rows at a known height are erased.
        """
        if self._finished or not self._is_terminal:
            return

        self._clear()

    def _clear(self) -> Optional[os.terminal_size]:
        """Return the measurement used for cleanup so the final view can reuse it."""
        self._resume_cleanup()
        if not self._previous:
            return None
        size = _terminal_dimensions(self._stream)
        self._release(size)
        return size

    def _release(self, size: os.terminal_size) -> None:
        height = self._footprint_terminal_height
        bottom = None
        if size.columns and size.lines == height:
            bottom = size.lines - len(self._previous)
        try:
            self._write(release_commands(bottom))
        except BaseException as error:
            self._abort_frame(error, bottom, height)
            raise
        self._previous = []
        self._footprint_terminal_height = None
        self._pending_cleanup = ""
        self._resume_cleanup()

    def finish(self) -> None:
        """Release the terminal, optionally print all rows and restore the title.

        Closing the footer leaves widget outcomes unchanged. Repeated calls
        are safe. If cleanup failed, retrying completes pending work without
        replaying a final snapshot that may have been partly written.
        """
        if self._finished:
            return
        try:
            # Release the terminal before calling user code for the final view.
            if self._is_terminal:
                size = self._clear()
                if self._final_output_due:
                    size = size or _terminal_dimensions(self._stream)
                    self._write_final_output(size.columns)
        except BaseException as error:
            try:
                self._restore_title_if_needed()
            except PresentationError as cleanup_error:
                add_note(
                    error, f"Footer title restoration also failed: {cleanup_error}"
                )
            raise
        else:
            self._restore_title_if_needed()
        self._finished = True

    def _abort_frame(
        self, error: BaseException, bottom: Optional[int], height: Optional[int]
    ) -> None:
        self._previous = []
        self._footprint_terminal_height = None
        self._pending_cleanup = recovery_commands(bottom, height)
        try:
            self._resume_cleanup()
        except PresentationError as cleanup_error:
            add_note(error, f"Footer frame cleanup also failed: {cleanup_error}")

    def _resume_cleanup(self) -> None:
        if self._pending_cleanup is None:
            return
        if self._pending_cleanup:
            self._write(self._pending_cleanup)
            self._pending_cleanup = ""
        self._flush()
        self._pending_cleanup = None

    def _write(self, text: str) -> None:
        try:
            self._writer.write(text)
        except (OSError, ValueError) as error:
            raise PresentationError(f"terminal write failed: {error}") from error

    def _flush(self) -> None:
        try:
            self._writer.flush()
        except (OSError, ValueError) as error:
            raise PresentationError(f"terminal flush failed: {error}") from error

    @property
    def supports_live_rendering(self) -> bool:
        """Whether the stream appeared interactive at construction.

        This flag stays fixed. It cannot verify support for every ANSI command
        or predict whether a later write will succeed.
        """

        return self._is_terminal

    @property
    def columns(self) -> int:
        """Terminal width observed during the last successful render.

        The value is 0 until `render()` observes an interactive terminal. It
        stays 0 when output is disabled because the stream is not a TTY.
        """

        return self._columns

    def _view(self, columns: int, available_rows: Optional[int]) -> list[str]:
        widgets = self._widgets
        if self._layout is not None:
            root = self._layout(columns, available_rows)
            if root is None:
                return []
            widgets = [root]
        widgets = snapshot_children(widgets)
        blocks = view_children(widgets, columns, self._style, self._animation_step)
        return [line for block in blocks for line in block]

    def _write_final_output(self, width: int) -> None:
        columns = width or self._columns or _FALLBACK_TEXT_WIDTH
        lines = self._view(columns, None)
        if not lines:
            return

        # A failed write may have emitted a prefix. Never replay the snapshot.
        output = "\n" + "\n".join(lines) + "\n"
        self._final_output_due = False
        self._write(output)
        self._pending_cleanup = ""
        self._resume_cleanup()

    def _restore_title_if_needed(self) -> None:
        if self._title_phase is _TitlePhase.INACTIVE:
            return

        if self._title_phase in (
            _TitlePhase.ACTIVE,
            _TitlePhase.RESTORE_AMBIGUOUS,
        ):
            self._title_phase = _TitlePhase.RESTORE_AMBIGUOUS
            self._write(RESTORE_WINDOW_TITLE)
            self._title_phase = _TitlePhase.RESTORE_FLUSH_PENDING
        self._flush()
        self._title_phase = _TitlePhase.INACTIVE

    def _require_open(self) -> None:
        if self._finished:
            raise RuntimeError("finished footer cannot be used")


def _terminal_dimensions(stream: TextIO) -> os.terminal_size:
    columns = _positive_int_env("COLUMNS")
    lines = _positive_int_env("LINES")

    if columns and lines:
        return os.terminal_size((columns, lines))

    try:
        stream_size = os.get_terminal_size(stream.fileno())
    except (AttributeError, OSError, ValueError):
        return os.terminal_size((columns, lines))

    return os.terminal_size(
        (
            columns or max(0, stream_size.columns),
            lines or max(0, stream_size.lines),
        )
    )


def _positive_int_env(name: str) -> int:
    try:
        return max(0, int(os.environ.get(name, "0")))
    except ValueError:
        return 0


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
