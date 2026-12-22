# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from types import ModuleType
from typing import Any
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    Footer,
    Group,
    PresentationError,
    Progress,
    Segment,
    Slot,
    StatusStyle,
    Style,
)
from ansi_footer._windows_console import is_windows_console_input
from ansi_footer.ansi import reset_scroll_region, restore_cursor, save_cursor
from ansi_footer.widgets import Status, Text


class LinesWidget:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.animation_steps: list[int | None] = []

    def update(self, message: object) -> None:
        if isinstance(message, list):
            self.lines = [str(line) for line in message]

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        self.animation_steps.append(animation_step)
        return self.lines


class SpyColumnsWidget:
    def __init__(self) -> None:
        self.columns: list[int] = []
        self.animation_steps: list[int | None] = []

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        self.columns.append(columns)
        self.animation_steps.append(animation_step)
        return ["Running"]


class FailOnceWidget:
    def __init__(self) -> None:
        self._failed = False

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        if not self._failed:
            self._failed = True
            raise RuntimeError("view failed")
        return []


class ThreadDelegatingWidget:
    def __init__(self, status: Status) -> None:
        self._status = status

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                self._status.view,
                columns,
                style,
                animation_step=animation_step,
            ).result()


class ThreeFrameSpinnerWidget:
    _FRAMES = ("A", "B", "C")

    def __init__(self) -> None:
        self.animation_steps: list[int] = []
        self.rendered_frames: list[str] = []

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        if animation_step is None:
            raise AssertionError("Footer must supply an animation step")
        frame = self._FRAMES[animation_step % len(self._FRAMES)]
        self.animation_steps.append(animation_step)
        self.rendered_frames.append(frame)
        return [frame]


class TerminalStringIO(StringIO):
    def isatty(self) -> bool:
        return True


class ZeroWriteTerminalStringIO(TerminalStringIO):
    def write(self, value: str) -> int:
        return 0


class InterruptingTerminalStringIO(TerminalStringIO):
    def write(self, value: str) -> int:
        raise KeyboardInterrupt


class BrokenTerminalStringIO(TerminalStringIO):
    def write(self, value: str) -> int:
        raise BrokenPipeError("terminal closed")


class FaultyTerminalStringIO(TerminalStringIO):
    def __init__(
        self,
        *,
        fail_write_at: int | None = None,
        fail_after_complete_write_at: int | None = None,
        short_write_at: int | None = None,
        fail_flushes: int = 0,
        fail_flush_at: int | None = None,
    ) -> None:
        super().__init__()
        self.fail_write_at = fail_write_at
        self.fail_after_complete_write_at = fail_after_complete_write_at
        self.short_write_at = short_write_at
        self.fail_flushes = fail_flushes
        self.fail_flush_at = fail_flush_at
        self.write_calls = 0
        self.flush_calls = 0

    def write(self, value: str) -> int:
        self.write_calls += 1
        if self.write_calls == self.fail_write_at:
            super().write(value[: max(1, len(value) // 2)])
            raise OSError("write failed")
        if self.write_calls == self.fail_after_complete_write_at:
            super().write(value)
            raise OSError("write failed")
        if self.write_calls == self.short_write_at:
            return super().write(value[:-1])
        return super().write(value)

    def flush(self) -> None:
        self.flush_calls += 1
        if self.flush_calls == self.fail_flush_at:
            raise OSError("flush failed")
        if self.fail_flushes:
            self.fail_flushes -= 1
            raise OSError("flush failed")
        super().flush()


class CursorTrackingTerminalStringIO(FaultyTerminalStringIO):
    def __init__(self, *, cursor_row: int = 4) -> None:
        super().__init__()
        self.cursor_row = cursor_row
        self.saved_cursor_row: int | None = None

    def write(self, value: str) -> int:
        start = len(self.getvalue())
        try:
            return super().write(value)
        finally:
            self._apply_terminal_output(self.getvalue()[start:])

    def _apply_terminal_output(self, value: str) -> None:
        if value == save_cursor():
            self.saved_cursor_row = self.cursor_row
        elif value == reset_scroll_region():
            self.cursor_row = 1
        elif value == restore_cursor() and self.saved_cursor_row is not None:
            self.cursor_row = self.saved_cursor_row
        elif value.startswith("\033[") and value.endswith("H"):
            row, _, _ = value[2:-1].partition(";")
            if row.isdigit():
                self.cursor_row = int(row)


class FilenoStringIO(StringIO):
    def __init__(self, fileno: int) -> None:
        super().__init__()
        self._fileno = fileno

    def fileno(self) -> int:
        return self._fileno

    def isatty(self) -> bool:
        return False


class FakeWinFunction:
    def __init__(self, callback: Callable[..., bool]) -> None:
        self.argtypes: tuple[object, ...] | None = None
        self.restype: object | None = None
        self._callback = callback
        self.calls: list[tuple[object, ...]] = []

    def __call__(self, *args: object) -> bool:
        self.calls.append(args)
        return self._callback(*args)


class FakeKernel32:
    def __init__(
        self,
        *,
        mode: int,
        get_console_mode_result: bool = True,
        set_console_mode_result: bool = True,
        get_input_events_result: bool = True,
    ) -> None:
        self.mode = mode
        self.get_console_mode_result = get_console_mode_result
        self.set_console_mode_result = set_console_mode_result
        self.get_input_events_result = get_input_events_result
        self.set_modes: list[tuple[int, int]] = []
        self.GetConsoleMode = FakeWinFunction(self._get_console_mode)
        self.SetConsoleMode = FakeWinFunction(self._set_console_mode)
        self.GetNumberOfConsoleInputEvents = FakeWinFunction(
            self._get_number_of_console_input_events
        )

    def _get_console_mode(self, handle: int, mode: Any) -> bool:
        if hasattr(mode, "value"):
            mode.value = self.mode
        return self.get_console_mode_result

    def _set_console_mode(self, handle: int, mode: int) -> bool:
        self.set_modes.append((handle, mode))
        return self.set_console_mode_result

    def _get_number_of_console_input_events(
        self,
        handle: int,
        event_count: Any,
    ) -> bool:
        return self.get_input_events_result


class FakeCtypes(ModuleType):
    class c_uint32:
        def __init__(self) -> None:
            self.value = 0

    class wintypes:
        HANDLE = object()
        LPDWORD = object()
        DWORD = object()
        BOOL = object()

    def __init__(self, kernel32: FakeKernel32) -> None:
        super().__init__("ctypes")
        self._kernel32 = kernel32

    def WinDLL(self, name: str, *, use_last_error: bool) -> FakeKernel32:
        return self._kernel32

    def byref(self, value: object) -> object:
        return value


class FakeMsvcrt(ModuleType):
    def __init__(self, handle: int) -> None:
        super().__init__("msvcrt")
        self._handle = handle

    def get_osfhandle(self, fileno: int) -> int:
        return self._handle


class WindowsConsoleTests(TestCase):
    def test_console_input_accepts_verified_handle_with_no_pending_events(
        self,
    ) -> None:
        stream = FilenoStringIO(123)
        kernel32 = FakeKernel32(mode=0)
        fake_ctypes = FakeCtypes(kernel32)

        with patch.dict(
            sys.modules,
            {
                "ctypes": fake_ctypes,
                "msvcrt": FakeMsvcrt(handle=456),
            },
        ):
            self.assertTrue(is_windows_console_input(stream))

        self.assertEqual(len(kernel32.GetNumberOfConsoleInputEvents.calls), 1)
        self.assertEqual(kernel32.GetNumberOfConsoleInputEvents.calls[0][0], 456)
        self.assertEqual(
            kernel32.GetNumberOfConsoleInputEvents.argtypes,
            (fake_ctypes.wintypes.HANDLE, fake_ctypes.wintypes.LPDWORD),
        )
        self.assertIs(
            kernel32.GetNumberOfConsoleInputEvents.restype,
            fake_ctypes.wintypes.BOOL,
        )

    def test_console_input_rejects_non_input_console_handles(self) -> None:
        stream = FilenoStringIO(123)

        for source, handle in (("NUL-like", 456), ("console output", 789)):
            with self.subTest(source=source):
                kernel32 = FakeKernel32(mode=0, get_input_events_result=False)
                with patch.dict(
                    sys.modules,
                    {
                        "ctypes": FakeCtypes(kernel32),
                        "msvcrt": FakeMsvcrt(handle=handle),
                    },
                ):
                    self.assertFalse(is_windows_console_input(stream))

    def test_console_input_rejects_unavailable_capability_api(self) -> None:
        kernel32 = FakeKernel32(mode=0)
        del kernel32.GetNumberOfConsoleInputEvents

        with patch.dict(
            sys.modules,
            {
                "ctypes": FakeCtypes(kernel32),
                "msvcrt": FakeMsvcrt(handle=456),
            },
        ):
            self.assertFalse(is_windows_console_input(FilenoStringIO(123)))

    def test_console_input_rejects_stream_without_descriptor(self) -> None:
        with patch(
            "ansi_footer._windows_console._import_windows_console_modules",
            return_value=(FakeCtypes(FakeKernel32(mode=0)), FakeMsvcrt(456), object()),
        ):
            self.assertFalse(is_windows_console_input(StringIO()))


class FooterTests(TestCase):
    def setUp(self) -> None:
        term_patch = patch.dict(
            os.environ,
            {"COLUMNS": "0", "LINES": "0", "TERM": "xterm"},
        )
        platform_patch = patch("ansi_footer.footer.sys.platform", "linux")
        term_patch.start()
        platform_patch.start()
        self.addCleanup(term_patch.stop)
        self.addCleanup(platform_patch.stop)

    def test_render_reserves_bottom_terminal_lines(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(), "\n\n\033[1;4r\033[5;1H\r\033[2K⠋ Ready\033[4;1H"
        )
        self.assertEqual(footer.columns, 80)

    def test_render_contains_open_segment_format_before_terminal_controls(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Text(Segment("Ready", prefix="\033[31m"), show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertTrue(
            stream.getvalue().endswith("\r\033[2K\033[31mReady\033[0m\033[4;1H")
        )

    def test_render_draws_widgets_in_added_order_from_top_to_bottom(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False))
        footer.add(Status("Progress", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\n\n\n"
            "\033[1;3r"
            "\033[4;1H\r\033[2K⠋ Status"
            "\033[5;1H\r\033[2K⠋ Progress"
            "\033[3;1H",
        )

    def test_live_and_final_progress_rows_share_the_same_bar_columns(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, style=ASCIIStyle(), clear_on_exit=False)
        first = footer.add(Progress(label="A", current=5, total=5, show_elapsed=False))
        footer.add(Text("Details", show_elapsed=False))
        second = footer.add(Slot()).set(
            Progress(label="Long", current=100, total=100, show_elapsed=False)
        )
        with patch.dict(os.environ, {"COLUMNS": "36", "LINES": "8"}):
            footer.render()
            self.assertIn("| A    ######   5/5   (ETA 00:00:00)", stream.getvalue())
            self.assertIn("| Long ###### 100/100 (ETA 00:00:00)", stream.getvalue())
            first.finish_as_success()
            second.finish_as_success()
            footer.finish()

        self.assertEqual(
            stream.getvalue().splitlines()[-3:],
            [
                "+ A    ######   5/5",
                "Details",
                "+ Long ###### 100/100",
            ],
        )

    def test_render_uses_one_step_for_existing_and_late_slot_widgets(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Existing", show_elapsed=False))
        slot = footer.add(Slot())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            slot.set(Status("Late", show_elapsed=False))
            start = len(stream.getvalue())
            footer.render()

        output = stream.getvalue()[start:]
        self.assertIn("⠙ Existing", output)
        self.assertIn("⠙ Late", output)

    def test_render_shares_step_with_nested_group_and_slot_content(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        group = footer.add(Group("Group", show_elapsed=False))
        group.add(Status("Existing", show_elapsed=False))
        slot = group.add(Slot())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}):
            footer.render()
            footer.render()
            slot.set(Status("Late", show_elapsed=False))
            start = len(stream.getvalue())
            footer.render()

        output = stream.getvalue()[start:]
        self.assertIn("⠹ Group", output)
        self.assertIn("⠹ Existing", output)
        self.assertIn("⠹ Late", output)

    def test_footer_instances_advance_animation_steps_independently(self) -> None:
        first_stream = TerminalStringIO()
        second_stream = TerminalStringIO()
        first = Footer(stream=first_stream, clear_on_exit=False)
        second = Footer(stream=second_stream, clear_on_exit=False)
        first.add(Status("First", show_elapsed=False))
        second.add(Status("Second", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            first.render()
            first.render()
            second.render()

        self.assertIn("⠋ Second", second_stream.getvalue())

    def test_render_passes_step_to_custom_widgets_once_per_call(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(SpyColumnsWidget())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.render()

        self.assertEqual(widget.animation_steps, [0, 1])

    def test_render_passes_unbounded_steps_to_custom_spinner(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(ThreeFrameSpinnerWidget())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            for _ in range(10):
                footer.render()

        self.assertEqual(widget.animation_steps, list(range(10)))
        self.assertEqual(widget.rendered_frames, list("ABCABCABCA"))

    def test_custom_widget_can_forward_step_across_threads(self) -> None:
        stream = TerminalStringIO()
        status = Status("Threaded", show_elapsed=False)
        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠋ Threaded"])
        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠙ Threaded"])
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(ThreadDelegatingWidget(status))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertIn("⠋ Threaded", stream.getvalue())
        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠹ Threaded"])

    def test_render_passes_display_style_to_widgets(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(
            stream=stream,
            clear_on_exit=False,
            style=Style(
                status=StatusStyle(
                    running=(Segment("~"),),
                    success=Segment("+"),
                    failure=Segment("x"),
                    interrupted=Segment("!"),
                )
            ),
        )
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertIn("~ Ready", stream.getvalue())

    def test_render_uses_minimal_footer_when_full_footer_would_leave_too_little_output(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["One", "Two", "Three", "Four"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\n\n"
            "\033[1;4r"
            "\033[5;1H\r\033[2KLive footer cannot be shown; enlarge terminal"
            "\033[4;1H",
        )

    def test_render_hides_footer_when_terminal_cannot_keep_output_space(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "2"}):
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(footer.columns, 80)

    def test_columns_ignore_failed_widget_view(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        with (
            patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}),
            patch.object(widget, "view", side_effect=RuntimeError("view failed")),
            self.assertRaisesRegex(RuntimeError, "view failed"),
        ):
            footer.render()

        self.assertEqual(footer.columns, 80)

    def test_failed_widget_view_does_not_advance_animation_step(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        observed = footer.add(LinesWidget(["Ready"]))
        footer.add(FailOnceWidget())

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            self.assertRaisesRegex(RuntimeError, "view failed"),
        ):
            footer.render()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(observed.animation_steps, [0, 0])

    def test_columns_ignore_failed_live_output_and_commit_retry(self) -> None:
        for failure in ("write", "flush"):
            with self.subTest(failure=failure):
                stream = FaultyTerminalStringIO()
                footer = Footer(stream=stream, clear_on_exit=False)
                widget = footer.add(LinesWidget(["Ready"]))

                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()

                if failure == "write":
                    stream.fail_write_at = stream.write_calls + 1
                else:
                    stream.fail_flushes = 1

                with (
                    patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}),
                    self.assertRaises(PresentationError),
                ):
                    footer.render()

                self.assertEqual(footer.columns, 80)

                with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "5"}):
                    footer.render()

                self.assertEqual(footer.columns, 100)
                self.assertEqual(widget.animation_steps, [0, 1, 2])

    def test_columns_ignore_failed_clear_from_empty_render(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        widget.lines = []
        with (
            patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}),
            patch.object(footer, "clear", side_effect=RuntimeError("clear failed")),
            self.assertRaisesRegex(RuntimeError, "clear failed"),
        ):
            footer.render()

        self.assertEqual(footer.columns, 80)

        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "5"}):
            footer.render()

        self.assertEqual(widget.animation_steps, [0, 1, 2])

    def test_columns_commit_successful_empty_render(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        widget.lines = []
        with patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}):
            footer.render()

        self.assertEqual(footer.columns, 120)
        self.assertEqual(widget.animation_steps, [0, 1])

    def test_columns_commit_nonempty_render_hidden_by_fitting(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        with patch.dict(os.environ, {"COLUMNS": "120", "LINES": "2"}):
            footer.render()

        self.assertEqual(footer.columns, 120)
        self.assertEqual(widget.animation_steps, [0, 1])

    def test_columns_ignore_failed_footer_fitting(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        with (
            patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}),
            patch.object(
                footer,
                "_fit_footer",
                side_effect=RuntimeError("fitting failed"),
            ),
            self.assertRaisesRegex(RuntimeError, "fitting failed"),
        ):
            footer.render()

        self.assertEqual(footer.columns, 80)

        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "5"}):
            footer.render()

        self.assertEqual(widget.animation_steps, [0, 1, 2])

    def test_clear_does_not_change_columns(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Ready"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        with patch.dict(os.environ, {"COLUMNS": "120", "LINES": "5"}):
            footer.clear()

        self.assertEqual(footer.columns, 80)

    def test_render_is_disabled_when_stream_is_not_a_terminal(self) -> None:
        stream = StringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Ready"]))

        self.assertFalse(footer.supports_live_rendering)

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(footer.columns, 0)
        self.assertEqual(widget.animation_steps, [])

    def test_render_is_disabled_when_term_is_dumb(self) -> None:
        stream = TerminalStringIO()

        with (
            patch.dict(os.environ, {"TERM": "dumb"}),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            footer.add(Status("Ready", show_elapsed=False))
            self.assertFalse(footer.supports_live_rendering)
            footer.render()

        self.assertEqual(stream.getvalue(), "")

    def test_live_rendering_capability_is_a_side_effect_free_snapshot(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)

        with patch.dict(os.environ, {"TERM": "dumb"}):
            with (
                patch(
                    "ansi_footer.footer._stream_is_terminal",
                    side_effect=AssertionError("capability was re-probed"),
                ),
                patch(
                    "ansi_footer.footer.enable_windows_virtual_terminal",
                    side_effect=AssertionError("Windows setup was repeated"),
                ),
                patch(
                    "ansi_footer.footer._terminal_size",
                    side_effect=AssertionError("geometry was queried"),
                ),
                patch(
                    "ansi_footer.footer.os.environ.get",
                    side_effect=AssertionError("environment was queried"),
                ),
            ):
                self.assertTrue(footer.supports_live_rendering)

        self.assertEqual(stream.write_calls, 0)
        self.assertEqual(stream.flush_calls, 0)

    def test_live_rendering_capability_does_not_reprobe_stream(self) -> None:
        enabled_stream = TerminalStringIO()
        disabled_stream = StringIO()
        enabled_footer = Footer(stream=enabled_stream)
        disabled_footer = Footer(stream=disabled_stream)

        with (
            patch.object(
                enabled_stream,
                "isatty",
                side_effect=AssertionError("enabled stream was re-probed"),
            ) as enabled_isatty,
            patch.object(
                enabled_stream,
                "fileno",
                side_effect=AssertionError("enabled stream was re-probed"),
            ) as enabled_fileno,
            patch.object(
                disabled_stream,
                "isatty",
                side_effect=AssertionError("disabled stream was re-probed"),
            ) as disabled_isatty,
            patch.object(
                disabled_stream,
                "fileno",
                side_effect=AssertionError("disabled stream was re-probed"),
            ) as disabled_fileno,
        ):
            self.assertTrue(enabled_footer.supports_live_rendering)
            self.assertFalse(disabled_footer.supports_live_rendering)

        enabled_isatty.assert_not_called()
        enabled_fileno.assert_not_called()
        disabled_isatty.assert_not_called()
        disabled_fileno.assert_not_called()

    def test_terminal_detection_prefers_os_isatty_for_file_descriptors(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((80, 5))),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertTrue(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertNotEqual(stream.getvalue(), "")
        self.assertEqual(footer.columns, 80)

    def test_render_uses_terminal_size_from_stream_file_descriptor(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 5))),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertEqual(footer.columns, 100)

    def test_render_prefers_terminal_size_environment_over_stream_size(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 10))),
            patch.dict(os.environ, {"COLUMNS": "90", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertEqual(footer.columns, 90)

    def test_render_uses_stream_size_for_missing_environment_dimension(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 5))),
            patch.dict(os.environ, {"COLUMNS": "90", "LINES": "0"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertEqual(footer.columns, 90)
        self.assertIn("\033[5;1H", stream.getvalue())

    def test_render_is_silent_when_terminal_size_is_unavailable(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", side_effect=OSError),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertTrue(footer.supports_live_rendering)
            widget = footer.add(SpyColumnsWidget())
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(widget.columns, [])
        self.assertEqual(widget.animation_steps, [])
        self.assertEqual(footer.columns, 0)
        self.assertTrue(footer.supports_live_rendering)

    def test_render_is_silent_when_only_one_dimension_is_known(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", side_effect=OSError),
            patch.dict(os.environ, {"COLUMNS": "90", "LINES": "0"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            widget = footer.add(SpyColumnsWidget())
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(widget.columns, [])
        self.assertEqual(footer.columns, 0)

    def test_render_is_silent_when_stream_dimension_is_not_positive(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 0))),
            patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            widget = footer.add(SpyColumnsWidget())
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(widget.columns, [])
        self.assertEqual(footer.columns, 0)

    def test_render_propagates_broken_environment_lookup(self) -> None:
        stream = TerminalStringIO()

        with patch("os.environ.get", side_effect=RuntimeError("broken env")):
            with self.assertRaisesRegex(RuntimeError, "broken env"):
                Footer(stream=stream, clear_on_exit=False)

    def test_windows_render_enables_virtual_terminal_processing(self) -> None:
        stream = FilenoStringIO(123)
        kernel32 = FakeKernel32(mode=0)
        fake_ctypes = FakeCtypes(kernel32)

        with (
            patch("ansi_footer.footer.sys.platform", "win32"),
            patch.dict(
                sys.modules,
                {
                    "ctypes": fake_ctypes,
                    "msvcrt": FakeMsvcrt(handle=456),
                },
            ),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertTrue(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertNotEqual(stream.getvalue(), "")
        self.assertEqual(kernel32.set_modes, [(456, 0x0001 | 0x0004)])
        self.assertEqual(
            kernel32.GetConsoleMode.argtypes,
            (fake_ctypes.wintypes.HANDLE, fake_ctypes.wintypes.LPDWORD),
        )
        self.assertIs(kernel32.GetConsoleMode.restype, fake_ctypes.wintypes.BOOL)
        self.assertEqual(
            kernel32.SetConsoleMode.argtypes,
            (fake_ctypes.wintypes.HANDLE, fake_ctypes.wintypes.DWORD),
        )
        self.assertIs(kernel32.SetConsoleMode.restype, fake_ctypes.wintypes.BOOL)

    def test_windows_render_uses_existing_virtual_terminal_processing(self) -> None:
        stream = FilenoStringIO(123)
        kernel32 = FakeKernel32(mode=0x0001 | 0x0004)

        with (
            patch("ansi_footer.footer.sys.platform", "win32"),
            patch.dict(
                sys.modules,
                {
                    "ctypes": FakeCtypes(kernel32),
                    "msvcrt": FakeMsvcrt(handle=456),
                },
            ),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertTrue(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertNotEqual(stream.getvalue(), "")
        self.assertEqual(kernel32.set_modes, [])

    def test_windows_render_is_disabled_when_console_mode_cannot_be_read(
        self,
    ) -> None:
        stream = FilenoStringIO(123)
        kernel32 = FakeKernel32(mode=0, get_console_mode_result=False)

        with (
            patch("ansi_footer.footer.sys.platform", "win32"),
            patch.dict(
                sys.modules,
                {
                    "ctypes": FakeCtypes(kernel32),
                    "msvcrt": FakeMsvcrt(handle=456),
                },
            ),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertFalse(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(kernel32.set_modes, [])

    def test_windows_render_is_disabled_when_virtual_terminal_cannot_be_enabled(
        self,
    ) -> None:
        stream = FilenoStringIO(123)
        kernel32 = FakeKernel32(mode=0, set_console_mode_result=False)

        with (
            patch("ansi_footer.footer.sys.platform", "win32"),
            patch.dict(
                sys.modules,
                {
                    "ctypes": FakeCtypes(kernel32),
                    "msvcrt": FakeMsvcrt(handle=456),
                },
            ),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            self.assertFalse(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()

        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(kernel32.set_modes, [(456, 0x0001 | 0x0004)])

    def test_title_is_disabled_when_stream_is_not_a_terminal(self) -> None:
        stream = StringIO()

        with Footer(stream=stream) as footer:
            footer.set_title("Running")

        self.assertEqual(stream.getvalue(), "")

    def test_finish_is_silent_for_non_terminal_stream_when_clearing(self) -> None:
        stream = StringIO()
        footer = Footer(stream=stream)
        footer.add(Status("Ready", show_elapsed=False))

        footer.render()
        footer.finish()

        self.assertEqual(stream.getvalue(), "")

    def test_finish_does_not_write_final_output_for_non_terminal_stream(self) -> None:
        stream = StringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Done"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.finish()

        self.assertEqual(stream.getvalue(), "")

    def test_render_anchors_footer_conservatively_when_height_changes(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False))
        footer.add(Status("Progress", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\n\n\n"
            "\033[1;3r"
            "\033[4;1H\r\033[2K⠋ Status"
            "\033[5;1H\r\033[2K⠋ Progress"
            "\033[3;1H",
        )

    def test_render_anchors_only_when_height_changes(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.render()

        self.assertEqual(stream.getvalue().count("\n"), 2)

    def test_render_scrolls_from_current_bottom_after_terminal_growth(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        resize_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}):
            footer.render()

        self.assertEqual(
            stream.getvalue()[resize_start:],
            "\033[r\033[8;1H\n\n\033[1;7r\033[8;1H\r\033[2KStatus\033[7;1H",
        )

    def test_render_scrolls_from_current_bottom_after_terminal_shrink(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}):
            footer.render()
        resize_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue()[resize_start:],
            "\033[r\033[5;1H\n\n\033[1;4r\033[5;1H\r\033[2KStatus\033[4;1H",
        )

    def test_render_retry_keeps_resized_geometry_untrusted(self) -> None:
        for failure in ("write", "flush"):
            with self.subTest(failure=failure):
                stream = FaultyTerminalStringIO()
                footer = Footer(stream=stream, clear_on_exit=False)
                footer.add(LinesWidget(["Status"]))

                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()

                if failure == "write":
                    stream.fail_write_at = stream.write_calls + 2
                else:
                    stream.fail_flushes = 1

                with (
                    patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}),
                    self.assertRaises(PresentationError),
                ):
                    footer.render()

                retry_start = len(stream.getvalue())
                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()

                self.assertEqual(
                    stream.getvalue()[retry_start:],
                    "\033[r\033[5;1H\n\n\033[1;4r\033[5;1H\r\033[2KStatus\033[4;1H",
                )

    def test_widget_failure_keeps_observed_resize_geometry_untrusted(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}),
            patch.object(widget, "view", side_effect=RuntimeError("view failed")),
            self.assertRaisesRegex(RuntimeError, "view failed"),
        ):
            footer.render()

        retry_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue()[retry_start:],
            "\033[r\033[5;1H\n\n\033[1;4r\033[5;1H\r\033[2KStatus\033[4;1H",
        )

    def test_empty_render_keeps_first_observed_resize_for_clear(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        widget.lines = []
        resize_start = len(stream.getvalue())
        with patch(
            "ansi_footer.footer._terminal_size",
            side_effect=(os.terminal_size((80, 8)), os.terminal_size((80, 5))),
        ):
            footer.render()

        self.assertEqual(stream.getvalue()[resize_start:], "\0337\033[r\0338")

    def test_render_retries_conservatively_after_same_height_failure(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            stream.fail_write_at = stream.write_calls + 2
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()
            retry_start = len(stream.getvalue())
            footer.render()

        retry_output = stream.getvalue()[retry_start:]
        self.assertTrue(retry_output.startswith("\0338\0337\033[r\0338\n\n"))
        self.assertTrue(retry_output.endswith("\033[4;1H"))

    def test_finish_recovers_after_partial_first_render_write(self) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=1)
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with self.assertRaisesRegex(
                PresentationError,
                "write failed",
            ) as caught:
                footer.render()
            recovery_start = len(stream.getvalue())
            footer.finish()

        self.assertNotIsInstance(caught.exception, OSError)
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertEqual(
            stream.getvalue()[recovery_start:],
            "\033[r\033[5;1H\r\033[2K\033[4;1H",
        )

    def test_closed_stream_error_is_a_presentation_failure(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        stream.close()

        with self.assertRaisesRegex(
            PresentationError,
            "terminal write failed",
        ) as caught:
            footer.set_title("Running")

        self.assertIsInstance(caught.exception.__cause__, ValueError)

    def test_render_does_not_translate_keyboard_interrupt(self) -> None:
        footer = Footer(stream=InterruptingTerminalStringIO())
        footer.add(Status("Status", show_elapsed=False))

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            self.assertRaises(KeyboardInterrupt),
        ):
            footer.render()

    def test_consumer_can_ignore_persistent_presentation_failure(self) -> None:
        stream = BrokenTerminalStringIO()
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))
        processed: list[int] = []
        presentation_enabled = True

        self.assertTrue(footer.supports_live_rendering)

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            try:
                for value in range(3):
                    processed.append(value)
                    if presentation_enabled:
                        try:
                            footer.render()
                        except PresentationError:
                            presentation_enabled = False
            finally:
                try:
                    footer.finish()
                except PresentationError:
                    pass

        self.assertEqual(processed, [0, 1, 2])
        self.assertFalse(presentation_enabled)
        self.assertTrue(footer.supports_live_rendering)

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            self.assertRaises(PresentationError),
        ):
            footer.finish()
        self.assertTrue(footer.supports_live_rendering)

    def test_render_completes_short_first_write(self) -> None:
        stream = FaultyTerminalStringIO(short_write_at=1)
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\n\n\033[1;4r\033[5;1H\r\033[2K⠋ Status\033[4;1H",
        )

    def test_finish_recovers_after_write_failure_with_scroll_region_set(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=3)
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()
            recovery_start = len(stream.getvalue())
            footer.finish()

        self.assertEqual(
            stream.getvalue()[recovery_start:],
            "\033[r\033[5;1H\r\033[2K\033[4;1H",
        )

    def test_finish_recovers_after_render_flush_failure(self) -> None:
        stream = FaultyTerminalStringIO(fail_flushes=1)
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with self.assertRaisesRegex(PresentationError, "flush failed"):
                footer.render()
            recovery_start = len(stream.getvalue())
            footer.finish()

        self.assertEqual(
            stream.getvalue()[recovery_start:],
            "\033[r\033[5;1H\r\033[2K\033[4;1H",
        )

    def test_clear_retries_only_flush_after_completed_output(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            stream.fail_flushes = 1
            with self.assertRaisesRegex(PresentationError, "flush failed"):
                footer.clear()
            retry_start = len(stream.getvalue())
            footer.clear()

        self.assertEqual(stream.getvalue()[retry_start:], "")

    def test_render_clears_old_extra_lines_when_height_shrinks(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(LinesWidget(["One", "Two"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        widget.lines = ["Only"]
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertTrue(
            stream.getvalue().endswith(
                "\n\n"
                "\033[r"
                "\033[4;1H\r\033[2K"
                "\033[5;1H\r\033[2K"
                "\033[1;4r"
                "\033[5;1H\r\033[2KOnly"
                "\033[4;1H"
            )
        )

    def test_render_clears_slot_row_when_slot_becomes_empty(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        slot = footer.add(Slot())
        slot.set(Text("Temporary", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            clear_start = len(stream.getvalue())
            slot.clear()
            footer.render()

        self.assertEqual(
            stream.getvalue()[clear_start:],
            "\0337\033[r\033[5;1H\r\033[2K\033[r\0338",
        )

    def test_clear_preserves_normal_output_cursor(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.clear()

        self.assertTrue(
            stream.getvalue().endswith("\0337\033[r\033[5;1H\r\033[2K\033[r\0338")
        )

    def test_clear_after_vertical_resize_does_not_erase_uncertain_rows(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["One", "Two", "Three", "Four"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "6"}):
            footer.render()
        resize_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "3"}):
            footer.clear()

        self.assertEqual(stream.getvalue()[resize_start:], "\0337\033[r\0338")

    def test_unknown_geometry_detaches_live_footer_and_can_render_again(self) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(SpyColumnsWidget())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        detach_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.render()

        self.assertEqual(
            stream.getvalue()[detach_start:],
            "\0337\033[r\0338",
        )
        self.assertEqual(stream.cursor_row, 4)
        self.assertEqual(footer.columns, 80)

        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "6"}):
            footer.render()

        self.assertEqual(widget.columns, [80, 100])
        self.assertEqual(footer.columns, 100)

    def test_detach_retries_each_ambiguous_output_boundary(self) -> None:
        cases = (
            ("save", 1, False, "\0337\033[r\0338"),
            ("reset", 2, False, "\0338\0337\033[r\0338"),
            ("restore", 3, False, "\0338"),
            ("restore_partial", 3, True, "\0338"),
            ("flush", 0, False, ""),
        )

        for name, write_offset, partial, retry_output in cases:
            with self.subTest(boundary=name):
                stream = CursorTrackingTerminalStringIO()
                footer = Footer(stream=stream, clear_on_exit=False)
                footer.add(LinesWidget(["Status"]))

                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()

                if name == "flush":
                    stream.fail_flushes = 1
                elif partial:
                    stream.fail_write_at = stream.write_calls + write_offset
                else:
                    stream.fail_after_complete_write_at = (
                        stream.write_calls + write_offset
                    )

                with (
                    patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}),
                    self.assertRaises(PresentationError),
                ):
                    footer.clear()

                retry_start = len(stream.getvalue())
                with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
                    footer.clear()

                self.assertEqual(stream.getvalue()[retry_start:], retry_output)
                self.assertEqual(stream.cursor_row, 4)

    def test_unknown_geometry_restores_interrupted_render_before_detach(
        self,
    ) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            stream.fail_after_complete_write_at = stream.write_calls + 2
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()

        self.assertEqual(stream.cursor_row, 1)
        recovery_start = len(stream.getvalue())

        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.clear()

        self.assertTrue(
            stream.getvalue()[recovery_start:].startswith("\0338\0337\033[r\0338")
        )
        self.assertEqual(stream.cursor_row, 4)

    def test_clear_retry_keeps_resized_geometry_untrusted(self) -> None:
        for failure in ("write", "flush"):
            with self.subTest(failure=failure):
                stream = FaultyTerminalStringIO()
                footer = Footer(stream=stream, clear_on_exit=False)
                footer.add(LinesWidget(["Status"]))

                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()

                if failure == "write":
                    stream.fail_write_at = stream.write_calls + 2
                else:
                    stream.fail_flushes = 1

                with (
                    patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}),
                    self.assertRaises(PresentationError),
                ):
                    footer.clear()

                retry_start = len(stream.getvalue())
                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.clear()

                expected = "\0338\0337\033[r\0338" if failure == "write" else ""
                self.assertEqual(stream.getvalue()[retry_start:], expected)

    def test_title_can_be_set_without_occupying_footer_lines(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.set_title("Value 3")
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Value 3\007"
            "\n\n"
            "\033[1;4r"
            "\033[5;1H\r\033[2K⠋ Ready"
            "\033[4;1H",
        )

    def test_title_completes_short_save_update_and_restore_writes(self) -> None:
        expected = "\033[22;2t\033]2;Running\007\033[23;2t"

        for short_write_at in (1, 2, 3):
            with self.subTest(short_write_at=short_write_at):
                stream = FaultyTerminalStringIO(short_write_at=short_write_at)
                footer = Footer(stream=stream)

                footer.set_title("Running")
                footer.finish()

                self.assertEqual(stream.getvalue(), expected)

    def test_repeated_title_updates_share_one_saved_cycle(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)

        footer.set_title("First")
        footer.set_title("Second")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;First\007\033]2;Second\007\033[23;2t",
        )

    def test_failed_title_save_does_not_create_restore_obligation(self) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=1)
        footer = Footer(stream=stream)

        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.set_title("Running")
        footer.finish()

        self.assertNotIn("\033[23;2t", stream.getvalue())

    def test_failed_title_update_write_preserves_restore_obligation(self) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=2)
        footer = Footer(stream=stream)

        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.set_title("Running")
        footer.finish()

        self.assertEqual(stream.getvalue().count("\033[22;2t"), 1)
        self.assertEqual(stream.getvalue().count("\033[23;2t"), 1)
        self.assertTrue(stream.getvalue().endswith("\033[23;2t"))

    def test_failed_title_update_flush_preserves_restore_obligation(self) -> None:
        stream = FaultyTerminalStringIO(fail_flush_at=1)
        footer = Footer(stream=stream)

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.set_title("Running")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007\033[23;2t",
        )

    def test_title_rejects_invalid_write_count(self) -> None:
        footer = Footer(stream=ZeroWriteTerminalStringIO())

        with self.assertRaisesRegex(
            PresentationError,
            "invalid terminal write count",
        ):
            footer.set_title("Running")

    def test_exit_does_not_finish_widgets_before_clearing(self) -> None:
        stream = TerminalStringIO()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with Footer(stream=stream) as footer:
                status = footer.add(Status("Running", show_elapsed=False))
                footer.render()

        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠋ Running"])
        self.assertTrue(stream.getvalue().endswith("\033[r\0338"))

    def test_exit_keeps_explicit_widget_state(self) -> None:
        stream = TerminalStringIO()

        with Footer(stream=stream) as footer:
            status = footer.add(Status("Running", show_elapsed=False))
            status.finish_as_success()

        self.assertEqual(status.view(80, DEFAULT_STYLE), ["✓ Running"])

    def test_title_restore_is_attempted_on_exit(self) -> None:
        stream = TerminalStringIO()

        with Footer(stream=stream) as footer:
            footer.set_title("Running")

        self.assertEqual(stream.getvalue(), "\033[22;2t\033]2;Running\007\033[23;2t")

    def test_exit_preserves_body_error_when_presentation_cleanup_fails(self) -> None:
        footer = Footer(stream=TerminalStringIO())
        body_error = RuntimeError("body failed")
        body_cause = ValueError("body cause")
        body_context = LookupError("body context")
        body_error.__cause__ = body_cause
        body_error.__context__ = body_context
        body_error.__dict__["__notes__"] = ["existing note"]

        with (
            patch.object(
                footer,
                "finish",
                side_effect=PresentationError("cleanup failed"),
            ),
            self.assertRaisesRegex(RuntimeError, "body failed") as caught,
        ):
            with footer:
                raise body_error

        self.assertIs(caught.exception, body_error)
        self.assertIs(caught.exception.__cause__, body_cause)
        self.assertIs(caught.exception.__context__, body_context)
        self.assertEqual(
            getattr(caught.exception, "__notes__"),
            [
                "existing note",
                "Footer cleanup also failed: cleanup failed",
            ],
        )

    def test_exit_does_not_suppress_cleanup_keyboard_interrupt(self) -> None:
        footer = Footer(stream=TerminalStringIO())
        body_error = RuntimeError("body failed")

        with (
            patch.object(footer, "finish", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt) as caught,
        ):
            with footer:
                raise body_error

        self.assertIs(caught.exception.__context__, body_error)

    def test_finish_restores_title_when_cleanup_fails(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")

        with patch.object(footer, "clear", side_effect=RuntimeError("clear failed")):
            with self.assertRaises(RuntimeError):
                footer.finish()

        self.assertTrue(stream.getvalue().endswith("\033[23;2t"))

    def test_title_cycle_restarts_after_cleanup_failure(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")

        with patch.object(footer, "clear", side_effect=RuntimeError("clear failed")):
            with self.assertRaisesRegex(RuntimeError, "clear failed"):
                footer.finish()

        footer.set_title("Retrying")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007\033[23;2t"
            "\033[22;2t\033]2;Retrying\007\033[23;2t",
        )

    def test_title_restore_is_retried_after_flush_failure(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")
        stream.fail_flushes = 1

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.finish()

        footer.set_title("Retrying")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007\033[23;2t"
            "\033[22;2t\033]2;Retrying\007\033[23;2t",
        )

    def test_title_restore_write_is_retried_after_ambiguous_failure(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")
        stream.fail_write_at = stream.write_calls + 1

        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.finish()

        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007\033[2\033[23;2t",
        )

    def test_failed_ambiguous_restore_recovery_remains_retryable(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")
        stream.fail_after_complete_write_at = stream.write_calls + 1

        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.finish()

        stream.fail_after_complete_write_at = stream.write_calls + 1
        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.set_title("Retrying")

        stream.fail_after_complete_write_at = None
        footer.set_title("Retrying")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007"
            "\033[23;2t\033[23;2t\033[23;2t"
            "\033[22;2t\033]2;Retrying\007\033[23;2t",
        )

    def test_failed_restore_flush_recovery_remains_pending(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")
        stream.fail_flush_at = stream.flush_calls + 1

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.finish()

        write_calls = stream.write_calls
        for _ in range(2):
            stream.fail_flush_at = stream.flush_calls + 1
            with self.assertRaisesRegex(PresentationError, "flush failed"):
                footer.set_title("Retrying")
            self.assertEqual(stream.write_calls, write_calls)

        stream.fail_flush_at = None
        footer.set_title("Retrying")
        footer.finish()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Running\007\033[23;2t"
            "\033[22;2t\033]2;Retrying\007\033[23;2t",
        )

    def test_finish_can_retry_after_cleanup_fails(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.object(footer, "clear", side_effect=RuntimeError("clear failed")):
            with self.assertRaises(RuntimeError):
                footer.finish()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.finish()

        self.assertTrue(stream.getvalue().endswith("\033[r\0338"))

    def test_finish_is_idempotent_after_successful_cleanup(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)

        footer.finish()
        footer.finish()

        self.assertEqual(stream.getvalue(), "")
        self.assertTrue(footer.supports_live_rendering)

    def test_add_after_finish_raises_runtime_error(self) -> None:
        footer = Footer(stream=TerminalStringIO())

        footer.finish()

        with self.assertRaises(RuntimeError):
            footer.add(Status("Ready", show_elapsed=False))

    def test_render_after_finish_raises_runtime_error(self) -> None:
        footer = Footer(stream=TerminalStringIO())

        footer.finish()

        with self.assertRaises(RuntimeError):
            footer.render()

    def test_set_title_after_finish_raises_runtime_error(self) -> None:
        footer = Footer(stream=TerminalStringIO())

        footer.finish()

        with self.assertRaises(RuntimeError):
            footer.set_title("Running")

    def test_clear_after_finish_is_noop(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)

        footer.finish()
        footer.clear()

        self.assertEqual(stream.getvalue(), "")

    def test_exit_writes_current_widgets_as_normal_output_when_not_clearing(
        self,
    ) -> None:
        stream = TerminalStringIO()

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            Footer(stream=stream, clear_on_exit=False) as footer,
        ):
            footer.add(Status("Running", show_elapsed=False))
            footer.render()

        self.assertTrue(
            stream.getvalue().endswith(
                "\0337\033[r\033[5;1H\r\033[2K\033[r\0338\n⠙ Running\n"
            )
        )
        self.assertEqual(footer._animation_step, 1)

    def test_finish_writes_current_output_as_normal_output(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.finish()

        self.assertEqual(stream.getvalue(), "\nRunning\n")

    def test_exit_restores_terminal_even_when_final_view_fails(self) -> None:
        stream = TerminalStringIO()
        widget = LinesWidget(["Running"])
        footer = Footer(stream=stream, clear_on_exit=False)
        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            self.assertRaisesRegex(RuntimeError, "view failed"),
            patch.object(
                widget, "view", side_effect=[["Running"], RuntimeError("view failed")]
            ),
            footer,
        ):
            footer.add(widget)
            footer.set_title("Running")
            footer.render()

        output = stream.getvalue()
        self.assertIn(reset_scroll_region(), output)
        self.assertIn(restore_cursor(), output)
        self.assertTrue(output.endswith("\033[23;2t"))

        footer.finish()
        self.assertEqual(stream.getvalue(), output + "\nRunning\n")

    def test_finish_completes_short_final_output_write(self) -> None:
        stream = FaultyTerminalStringIO(short_write_at=1)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        footer.finish()

        self.assertEqual(stream.getvalue(), "\nRunning\n")

    def test_finish_does_not_replay_ambiguous_final_output(self) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=1)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with self.assertRaisesRegex(PresentationError, "write failed"):
            footer.finish()
        uncertain_output = stream.getvalue()

        footer.finish()

        self.assertEqual(stream.getvalue(), uncertain_output)
        with self.assertRaisesRegex(RuntimeError, "finished footer"):
            footer.render()

    def test_finish_clears_later_live_output_without_replaying_final_output(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=1)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            self.assertRaisesRegex(PresentationError, "write failed"),
        ):
            footer.finish()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            retry_start = len(stream.getvalue())
            footer.finish()

        self.assertEqual(
            stream.getvalue()[retry_start:],
            "\0337\033[r\033[5;1H\r\033[2K\033[r\0338",
        )

    def test_clear_failure_leaves_final_output_eligible_for_retry(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with patch.object(
            footer,
            "clear",
            side_effect=PresentationError("clear failed"),
        ):
            with self.assertRaisesRegex(PresentationError, "clear failed"):
                footer.finish()

        footer.finish()

        self.assertEqual(stream.getvalue(), "\nRunning\n")

    def test_finish_retries_flush_without_replaying_final_output(self) -> None:
        stream = FaultyTerminalStringIO(fail_flushes=1)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.finish()
        output = stream.getvalue()

        footer.finish()

        self.assertEqual(stream.getvalue(), output)
        self.assertEqual(output, "\nRunning\n")

    def test_title_flush_retry_does_not_replay_completed_final_output(self) -> None:
        stream = FaultyTerminalStringIO(fail_flush_at=3)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))
        footer.set_title("Running")

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.finish()
        output = stream.getvalue()

        footer.finish()

        self.assertEqual(stream.getvalue(), output)
        self.assertEqual(output.count("\nRunning\n"), 1)
        self.assertEqual(output.count("\033[23;2t"), 1)

    def test_final_output_failure_remains_primary_when_title_restore_fails(
        self,
    ) -> None:
        footer = Footer(stream=TerminalStringIO(), clear_on_exit=False)
        final_error = PresentationError("final output failed")
        final_error.__dict__["__notes__"] = ["existing note"]
        title_error = PresentationError("title restore failed")

        with (
            patch.object(footer, "_write_final_output", side_effect=final_error),
            patch.object(
                footer,
                "_restore_title_if_needed",
                side_effect=title_error,
            ),
            self.assertRaisesRegex(
                PresentationError,
                "final output failed",
            ) as caught,
        ):
            footer.finish()

        self.assertIs(caught.exception, final_error)
        self.assertEqual(
            getattr(caught.exception, "__notes__"),
            [
                "existing note",
                "Footer title restoration also failed: title restore failed",
            ],
        )

    def test_finish_uses_terminal_size_from_stream_file_descriptor(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 5))),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            widget = footer.add(SpyColumnsWidget())
            footer.finish()

        self.assertEqual(widget.columns, [100])

    def test_finish_uses_current_width_when_height_is_unknown(self) -> None:
        stream = FilenoStringIO(123)

        with (
            patch("os.isatty", return_value=True),
            patch("os.get_terminal_size", return_value=os.terminal_size((100, 0))),
            patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}),
        ):
            footer = Footer(stream=stream, clear_on_exit=False)
            widget = footer.add(SpyColumnsWidget())
            footer.finish()

        self.assertEqual(widget.columns, [100])

    def test_finish_uses_last_successful_width_when_current_width_is_unknown(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(SpyColumnsWidget())

        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "5"}):
            footer.render()
        finish_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.finish()

        self.assertEqual(widget.columns, [100, 100])
        self.assertEqual(footer.columns, 100)
        self.assertEqual(
            stream.getvalue()[finish_start:],
            "\0337\033[r\0338\nRunning\n",
        )

    def test_finish_uses_text_width_fallback_without_geometry(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        widget = footer.add(SpyColumnsWidget())

        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.finish()

        self.assertEqual(widget.columns, [80])
        self.assertEqual(footer.columns, 0)

    def test_finish_contains_open_segment_format_before_final_newline(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Text(Segment("Ready", prefix="\033[31m"), show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.finish()

        self.assertEqual(stream.getvalue(), "\n\033[31mReady\033[0m\n")

    def test_finish_detaches_live_footer_when_geometry_is_unavailable(self) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream)
        footer.add(LinesWidget(["Running"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
        finish_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.finish()

        self.assertEqual(
            stream.getvalue()[finish_start:],
            "\0337\033[r\0338",
        )
        self.assertEqual(stream.cursor_row, 4)

    def test_finish_respects_clear_on_exit(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["Running"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.finish()

        self.assertEqual(widget.view(80, DEFAULT_STYLE), ["Running"])
        self.assertTrue(stream.getvalue().endswith("\033[r\0338"))
        self.assertFalse(stream.getvalue().endswith("\nRunning\n"))
