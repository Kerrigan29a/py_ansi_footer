# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from enum import Enum, auto
import os
import sys
from types import TracebackType
from typing import Protocol, Self, TextIO, TypeVar

from ansi_footer._errors import PresentationError
from ansi_footer._terminal_io import _write_text
from ansi_footer.ansi import (
    clear_line,
    cursor_to,
    reset_scroll_region,
    restore_window_title,
    restore_cursor,
    save_cursor,
    save_window_title,
    scroll_region,
    window_title,
)
from ansi_footer.segment import fit_text
from ansi_footer.style import DEFAULT_STYLE, Style
from ansi_footer._windows_console import enable_windows_virtual_terminal

_MIN_NORMAL_OUTPUT_LINES = 2
_LIVE_AREA_TOO_TALL_MESSAGE = "Live footer cannot be shown; enlarge terminal"
_FALLBACK_TEXT_WIDTH = 80


class _TitlePhase(Enum):
    INACTIVE = auto()
    ACTIVE = auto()
    RESTORE_AMBIGUOUS = auto()
    RESTORE_FLUSH_PENDING = auto()


class _DetachPhase(Enum):
    INACTIVE = auto()
    RESTORE_BEFORE_RESTART = auto()
    RESTORE_PENDING = auto()
    FLUSH_PENDING = auto()


class Widget(Protocol):
    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]: ...


WidgetT = TypeVar("WidgetT", bound=Widget)


class Footer:
    def __init__(
        self,
        *,
        stream: TextIO | None = None,
        clear_on_exit: bool = True,
        style: Style = DEFAULT_STYLE,
    ) -> None:
        self._stream = stream if stream is not None else sys.stdout
        self._clear_on_exit = clear_on_exit
        self._style = style
        self._widgets: list[Widget] = []
        self._animation_step = 0
        self._height = 0
        self._footprint_terminal_height: int | None = None
        self._recovery_pending = False
        self._columns = 0
        self._finished = False
        self._final_output_started = False
        self._final_output_flush_pending = False
        self._title_phase = _TitlePhase.INACTIVE
        self._detach_phase = _DetachPhase.INACTIVE
        self._is_terminal = _stream_is_terminal(self._stream)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc is None:
            self.finish()
            return

        try:
            self.finish()
        except PresentationError as cleanup_error:
            exc.add_note(f"Footer cleanup also failed: {cleanup_error}")

    def add(self, widget: WidgetT) -> WidgetT:
        self._require_open()
        self._widgets.append(widget)
        return widget

    def set_title(self, title: str) -> None:
        self._require_open()
        if not self._is_terminal:
            return
        if self._title_phase in (
            _TitlePhase.RESTORE_AMBIGUOUS,
            _TitlePhase.RESTORE_FLUSH_PENDING,
        ):
            self._restore_title_if_needed()
        if self._title_phase is _TitlePhase.INACTIVE:
            self._write(save_window_title())
            self._title_phase = _TitlePhase.ACTIVE
        self._write(window_title(title))
        self._flush()

    def render(self) -> None:
        self._require_open()
        if not self._is_terminal:
            return

        terminal_size = _terminal_size(self._stream)
        if terminal_size is None:
            if self._detach_phase is not _DetachPhase.INACTIVE or self._height:
                self._detach_footer()
            return
        if self._detach_phase is not _DetachPhase.INACTIVE:
            self._detach_footer()

        terminal_height = terminal_size.lines
        geometry_untrusted = self._footprint_is_untrusted(terminal_height)
        if geometry_untrusted:
            self._footprint_terminal_height = None

        columns = terminal_size.columns
        lines = self._view(columns)
        self._animation_step += 1
        if lines:
            lines = self._fit_footer(lines, terminal_height, columns)
        if not lines:
            self.clear()
            self._columns = columns
            return

        footer_height = len(lines)

        normal_bottom = terminal_height - footer_height
        footer_top = normal_bottom + 1
        previous_height = self._height
        if previous_height == 0:
            self._footprint_terminal_height = terminal_height

        conservative_anchor = (
            geometry_untrusted
            or self._recovery_pending
            or previous_height != footer_height
        )
        self._height = max(previous_height, footer_height)
        self._recovery_pending = True

        if geometry_untrusted:
            # Scrolling at the current bottom creates rows that are safe to redraw.
            self._write(reset_scroll_region())
            self._write(cursor_to(terminal_height))
            self._write("\n" * (footer_height + 1))
        elif conservative_anchor:
            self._write("\n" * (footer_height + 1))
        else:
            self._write(save_cursor())
            self._detach_phase = _DetachPhase.RESTORE_BEFORE_RESTART

        if not geometry_untrusted:
            self._clear_previous_footer(terminal_height, previous_height)
        self._write(scroll_region(1, normal_bottom))

        for index, line in enumerate(lines):
            self._write(cursor_to(footer_top + index))
            self._write(f"{clear_line()}{line}")

        if conservative_anchor:
            self._write(cursor_to(normal_bottom))
        else:
            self._write(restore_cursor())
            self._detach_phase = _DetachPhase.INACTIVE
        self._flush()
        self._height = footer_height
        self._footprint_terminal_height = terminal_height
        self._recovery_pending = False
        self._columns = columns

    def clear(self) -> None:
        if self._finished:
            return
        if not self._is_terminal:
            return

        if self._detach_phase is not _DetachPhase.INACTIVE:
            self._detach_footer()
            return

        if self._height == 0:
            return

        terminal_size = _terminal_size(self._stream)
        if terminal_size is None:
            self._detach_footer()
            return

        terminal_height = terminal_size.lines
        footprint = self._height
        geometry_untrusted = self._footprint_is_untrusted(terminal_height)
        recover_cursor = self._recovery_pending
        if geometry_untrusted:
            self._detach_footer()
            return

        self._recovery_pending = True
        if not recover_cursor:
            self._write(save_cursor())
            self._detach_phase = _DetachPhase.RESTORE_BEFORE_RESTART
        self._clear_previous_footer(terminal_height, footprint)
        if recover_cursor:
            self._write(cursor_to(max(1, terminal_height - footprint)))
        else:
            self._write(reset_scroll_region())
            self._detach_phase = _DetachPhase.RESTORE_PENDING
            self._write(restore_cursor())
            self._detach_phase = _DetachPhase.FLUSH_PENDING
        self._flush()
        self._height = 0
        self._footprint_terminal_height = None
        self._recovery_pending = False
        self._detach_phase = _DetachPhase.INACTIVE

    def finish(self) -> None:
        if self._finished:
            return
        try:
            if self._clear_on_exit:
                self.clear()
            elif self._is_terminal:
                self._write_final_output()
        except BaseException as error:
            try:
                self._restore_title_if_needed()
            except PresentationError as cleanup_error:
                error.add_note(f"Footer title restoration also failed: {cleanup_error}")
            raise
        else:
            self._restore_title_if_needed()
        self._finished = True

    def _clear_previous_footer(self, terminal_height: int, height: int) -> None:
        if height == 0:
            return

        footer_top = max(1, terminal_height - height + 1)
        self._write(reset_scroll_region())
        for row in range(footer_top, terminal_height + 1):
            self._write(cursor_to(row))
            self._write(clear_line())

    def _footprint_is_untrusted(self, terminal_height: int) -> bool:
        return self._height > 0 and self._footprint_terminal_height != terminal_height

    def _detach_footer(self) -> None:
        self._footprint_terminal_height = None
        self._recovery_pending = True

        if self._detach_phase is _DetachPhase.RESTORE_BEFORE_RESTART:
            self._write(restore_cursor())
            self._detach_phase = _DetachPhase.INACTIVE

        if self._detach_phase is _DetachPhase.INACTIVE:
            self._write(save_cursor())
            self._detach_phase = _DetachPhase.RESTORE_BEFORE_RESTART
            self._write(reset_scroll_region())
            self._detach_phase = _DetachPhase.RESTORE_PENDING

        if self._detach_phase is _DetachPhase.RESTORE_PENDING:
            self._write(restore_cursor())
            self._detach_phase = _DetachPhase.FLUSH_PENDING

        self._flush()
        self._height = 0
        self._footprint_terminal_height = None
        self._recovery_pending = False
        self._detach_phase = _DetachPhase.INACTIVE

    def _write(self, text: str) -> None:
        try:
            _write_text(self._stream, text)
        except PresentationError:
            raise
        except (OSError, ValueError) as error:
            raise PresentationError(f"terminal write failed: {error}") from error

    def _flush(self) -> None:
        try:
            self._stream.flush()
        except PresentationError:
            raise
        except (OSError, ValueError) as error:
            raise PresentationError(f"terminal flush failed: {error}") from error

    @property
    def supports_live_rendering(self) -> bool:
        """Whether live-output capability was detected at construction."""

        return self._is_terminal

    @property
    def columns(self) -> int:
        """Terminal width observed during the last successful render.

        The value is 0 until `render()` observes an interactive terminal. It
        stays 0 when output is disabled because the stream is not a TTY.
        """

        return self._columns

    def _view(self, columns: int) -> list[str]:
        lines: list[str] = []
        for widget in self._widgets:
            lines.extend(
                widget.view(
                    columns,
                    self._style,
                    animation_step=self._animation_step,
                )
            )
        return lines

    def _fit_footer(
        self,
        lines: list[str],
        terminal_height: int,
        columns: int,
    ) -> list[str]:
        if terminal_height <= _MIN_NORMAL_OUTPUT_LINES:
            return []

        max_footer_height = terminal_height - _MIN_NORMAL_OUTPUT_LINES
        if len(lines) <= max_footer_height:
            return lines
        if columns <= 0:
            return []
        return [_fit_line(_LIVE_AREA_TOO_TALL_MESSAGE, columns, self._style)]

    def _write_final_output(self) -> None:
        lines: list[str] | None = None
        if not self._final_output_started:
            dimensions = _terminal_dimensions(self._stream)
            columns = dimensions.columns or self._columns or _FALLBACK_TEXT_WIDTH
            lines = self._view(columns)

        self.clear()

        if self._final_output_flush_pending:
            self._flush()
            self._final_output_flush_pending = False
            return
        if self._final_output_started or not lines:
            return

        output = "\n" + "".join(f"{line}\n" for line in lines)
        self._final_output_started = True
        self._write(output)
        self._final_output_flush_pending = True
        self._flush()
        self._final_output_flush_pending = False

    def _restore_title_if_needed(self) -> None:
        if self._title_phase is _TitlePhase.INACTIVE:
            return

        if self._title_phase in (
            _TitlePhase.ACTIVE,
            _TitlePhase.RESTORE_AMBIGUOUS,
        ):
            self._title_phase = _TitlePhase.RESTORE_AMBIGUOUS
            self._write(restore_window_title())
            self._title_phase = _TitlePhase.RESTORE_FLUSH_PENDING
        self._flush()
        self._title_phase = _TitlePhase.INACTIVE

    def _require_open(self) -> None:
        if self._finished:
            raise RuntimeError("finished footer cannot be used")


def _fit_line(line: str, columns: int, style: Style) -> str:
    return fit_text(line, columns, ellipsis=style.ellipsis)


def _terminal_size(stream: TextIO) -> os.terminal_size | None:
    dimensions = _terminal_dimensions(stream)
    if not dimensions.columns or not dimensions.lines:
        return None
    return dimensions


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
    value = os.environ.get(name)
    if value is None:
        return 0
    try:
        parsed = int(value)
    except ValueError:
        return 0
    if parsed <= 0:
        return 0
    return parsed


def _stream_is_terminal(stream: TextIO) -> bool:
    if os.environ.get("TERM") == "dumb":
        return False
    if sys.platform == "win32":
        return enable_windows_virtual_terminal(stream)

    try:
        return os.isatty(stream.fileno())
    except (AttributeError, OSError, ValueError):
        return _stream_reports_terminal(stream)


def _stream_reports_terminal(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, OSError, ValueError):
        return False
