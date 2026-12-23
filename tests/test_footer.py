# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import os
import re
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
    Widget,
)
from ansi_footer._windows_console import is_windows_console_input
from ansi_footer.widgets import Status, Text


def synchronized(commands: str) -> str:
    return f"\033[?2026h{commands}\033[?2026l"


ABORT_LAST_ROW = "\030\033[0m\033[r\033[5;1H\033[J\033[4;1H\033[?2026l"
DETACH = synchronized("\0337\033[r\0338")
CLEAR_LAST_ROW = synchronized("\0337\033[r\033[5;1H\033[J\0338")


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
        self.fail_after_chars: int | None = None
        self.fail_after_complete_write_at = fail_after_complete_write_at
        self.short_write_at = short_write_at
        self.fail_flushes = fail_flushes
        self.fail_flush_at = fail_flush_at
        self.write_calls = 0
        self.flush_calls = 0

    def write(self, value: str) -> int:
        self.write_calls += 1
        if self.write_calls == self.fail_write_at:
            count = self.fail_after_chars
            super().write(value[: max(1, len(value) // 2) if count is None else count])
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
        self.synchronized = False

    def write(self, value: str) -> int:
        start = len(self.getvalue())
        try:
            return super().write(value)
        finally:
            self._apply_terminal_output(self.getvalue()[start:])

    def _apply_terminal_output(self, value: str) -> None:
        for command in re.findall(r"\033(?:[78]|\[[?0-9;]*[a-zA-Z])", value):
            if command == "\0337":
                self.saved_cursor_row = self.cursor_row
            elif command.endswith("r"):
                self.cursor_row = 1
            elif command == "\0338" and self.saved_cursor_row is not None:
                self.cursor_row = self.saved_cursor_row
            elif command.endswith("H"):
                self.cursor_row = int(command[2:].split(";")[0])
            elif command.startswith("\033[?2026"):
                self.synchronized = command.endswith("h")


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
        footer.add(Status("Ready", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            synchronized("\n\n\033[1;4r\033[4;1H\0337\033[5;1H⠋ Ready\033[K\0338"),
        )
        self.assertEqual(footer.columns, 80)

    def test_only_the_changed_tree_row_is_written_in_one_update(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        root = footer.add(Group("Local", show_elapsed=False, show_marker=False))
        root.add(Text("Install", show_elapsed=False))
        group = root.add(Group("gh", show_elapsed=False, show_marker=False))
        transfer = group.add(Text("Downloading", show_elapsed=False))
        group.add(Text("Check", show_elapsed=False))
        root.add(Text("Clean up", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "12"}):
            footer.render()
            self.assertEqual((stream.write_calls, stream.flush_calls), (2, 2))
            start = stream.tell()
            transfer.update("Done")
            footer.render()
            self.assertEqual((stream.write_calls, stream.flush_calls), (3, 3))
            self.assertEqual(
                stream.getvalue()[start:],
                synchronized("\0337\033[10;1H│ ├ Done\033[K\0338"),
            )
            footer.render()
            self.assertEqual((stream.write_calls, stream.flush_calls), (3, 3))

    def test_pending_rows_stay_still_until_their_own_start(self) -> None:
        stream = TerminalStringIO()
        with (
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}),
            Footer(stream=stream) as footer,
        ):
            root = footer.add(
                Group("Install", show_marker=False, show_elapsed=False)
            ).start()
            task = root.add(Status("Verify", show_elapsed=False))
            root.add(Progress(label="Extract", total=10))
            footer.render()
            initial = stream.getvalue()
            self.assertIn("├ • Verify", initial)
            self.assertIn("╰ • Extract", initial)
            footer.render()
            self.assertEqual(stream.getvalue(), initial)

            task.start()
            footer.render()
            update = stream.getvalue()[len(initial) :]
            self.assertIn("├ ⠹ Verify", update)
            self.assertNotIn("Extract", update)

    def test_unchanged_frame_still_advances_animation_and_clear_invalidates_it(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["Ready"]))
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            first = stream.getvalue()
            footer.render()
            self.assertEqual(stream.getvalue(), first)
            self.assertEqual((stream.write_calls, stream.flush_calls), (2, 2))
            footer.clear()
            start = stream.tell()
            footer.render()
        self.assertEqual(stream.getvalue()[start:], first)
        self.assertEqual(widget.animation_steps, [0, 1, 2])

    def test_full_width_ansi_and_wide_cells_survive_erase_to_end(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["\033[31mA界B\033[0m", "1"]))
        with patch.dict(os.environ, {"COLUMNS": "4", "LINES": "5"}):
            footer.render()
            self.assertIn("\033[31mA界B\033[0m\033[5;1H1\033[K", stream.getvalue())
            start = stream.tell()
            widget.lines[:] = ["界", "1234"]
            footer.render()
        self.assertEqual(
            stream.getvalue()[start:],
            synchronized("\0337\033[4;1H界\033[K\033[5;1H1234\0338"),
        )
        self.assertEqual(stream.write_calls, 3)

    def test_width_change_repaints_even_identical_content(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        footer.add(LinesWidget(["Ready"]))
        with patch.dict(os.environ, {"COLUMNS": "5", "LINES": "5"}):
            footer.render()
        start = stream.tell()
        with patch.dict(os.environ, {"COLUMNS": "12", "LINES": "5"}):
            footer.render()
        self.assertEqual(
            stream.getvalue()[start:],
            synchronized("\0337\033[1;4r\033[5;1HReady\033[K\0338"),
        )
        self.assertEqual(footer.columns, 12)

    def test_large_redraws_return_the_cursor_in_one_frame(self) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["before"] * 9))
        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "15"}):
            footer.render()
            widget.lines = [str(n) + "━" * 99 for n in range(9)]
            with patch.object(stream, "write", wraps=stream.write) as write:
                footer.render()

        rows = "".join(
            f"\033[{index};1H{line}" for index, line in enumerate(widget.lines, 7)
        )
        write.assert_called_once_with(synchronized("\0337" + rows + "\0338"))
        self.assertEqual(stream.cursor_row, 6)
        self.assertFalse(stream.synchronized)

    def test_interrupted_large_frame_is_never_used_for_row_comparison(self) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["before"] * 9))
        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "15"}):
            footer.render()
            widget.lines = [str(n) + "━" * 99 for n in range(9)]
            stream.fail_write_at = stream.write_calls + 1
            with self.assertRaises(PresentationError):
                footer.render()
            self.assertEqual(stream.cursor_row, 6)
            self.assertFalse(stream.synchronized)
            start = stream.tell()
            footer.render()
            retry = stream.getvalue()[start:]
            for line in widget.lines:
                self.assertEqual(retry.count(line), 1)
            self.assertEqual(stream.cursor_row, 6)
            self.assertFalse(stream.synchronized)

    def test_render_contains_open_segment_format_before_terminal_controls(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Text(Segment("Ready", prefix="\033[31m"), show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertTrue(
            stream.getvalue().endswith("\033[31mReady\033[0m\033[K\0338\033[?2026l")
        )

    def test_render_draws_widgets_in_added_order_from_top_to_bottom(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False)).start()
        footer.add(Status("Progress", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            synchronized(
                "\n\n\n\033[1;3r\033[3;1H"
                "\0337\033[4;1H⠋ Status\033[K"
                "\033[5;1H⠋ Progress\033[K\0338"
            ),
        )

    def test_live_and_final_progress_rows_share_the_same_bar_columns(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, style=ASCIIStyle(), clear_on_exit=False)
        first = footer.add(
            Progress(label="A", current=5, total=5, show_elapsed=False)
        ).start()
        footer.add(Text("Details", show_elapsed=False))
        second = (
            footer.add(Slot())
            .set(Progress(label="Long", current=100, total=100, show_elapsed=False))
            .start()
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
        footer.add(Status("Existing", show_elapsed=False)).start()
        slot = footer.add(Slot())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            slot.set(Status("Late", show_elapsed=False)).start()
            start = len(stream.getvalue())
            footer.render()

        output = stream.getvalue()[start:]
        self.assertIn("⠙ Existing", output)
        self.assertIn("⠙ Late", output)

    def test_render_shares_step_with_nested_group_and_slot_content(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        group = footer.add(Group("Group", show_elapsed=False)).start()
        group.add(Status("Existing", show_elapsed=False)).start()
        slot = group.add(Slot())

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "8"}):
            footer.render()
            footer.render()
            slot.set(Status("Late", show_elapsed=False)).start()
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
        first.add(Status("First", show_elapsed=False)).start()
        second.add(Status("Second", show_elapsed=False)).start()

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
        status = Status("Threaded", show_elapsed=False).start()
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
        footer.add(Status("Ready", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertIn("~ Ready", stream.getvalue())

    def test_layout_uses_current_stream_size_once_per_frame_and_final_view(
        self,
    ) -> None:
        stream = FilenoStringIO(123)
        full = Group("Install", show_marker=False, show_elapsed=False)
        done = full.add(LinesWidget(["Download", "Check hash", "Extract"]))
        active = full.add(LinesWidget(["Check files"]))
        budgets: list[tuple[int, int | None]] = []

        def layout(columns: int, available_rows: int | None) -> Widget:
            self.assertFalse(footer._output_lock.locked())
            budgets.append((columns, available_rows))
            return full if available_rows is None or available_rows >= 5 else active

        sizes = [(80, 12), (60, 5), (72, 12), (74, 5), (76, 5)]
        with (
            patch("os.isatty", return_value=True),
            patch(
                "os.get_terminal_size", side_effect=[os.terminal_size(s) for s in sizes]
            ) as measure,
            Footer(
                stream=stream, layout=layout, style=ASCIIStyle(), clear_on_exit=False
            ) as footer,
        ):
            for index in range(4):
                footer.render()
                frame = "\n".join(footer._previous)
                self.assertEqual(frame.count("Check files"), 1)
                self.assertEqual("Download" in frame, index % 2 == 0)
                self.assertEqual(measure.call_count, index + 1)
        self.assertEqual(measure.call_count, 5)
        self.assertTrue(all(call.args == (123,) for call in measure.call_args_list))
        self.assertEqual(budgets, [(80, 10), (60, 3), (72, 10), (74, 3), (76, None)])
        self.assertEqual(done.animation_steps, [0, 2, 4])
        self.assertEqual(active.animation_steps, [0, 1, 2, 3, 4])
        self.assertTrue(
            stream.getvalue().endswith(
                "\nInstall\n. Download\n  Check hash\n  Extract\n. Check files\n"
            )
        )

    def test_layout_distinguishes_zero_live_rows_from_the_final_snapshot(self) -> None:
        stream = TerminalStringIO()
        active = SpyColumnsWidget()
        slot = Slot()
        slot.set(active)
        budgets: list[int | None] = []

        def layout(columns: int, available_rows: int | None) -> Slot | None:
            budgets.append(available_rows)
            return None if available_rows == 0 else slot

        with (
            patch.dict(os.environ, {"COLUMNS": "40", "LINES": "5"}),
            Footer(stream=stream, layout=layout, clear_on_exit=False) as footer,
        ):
            footer.render()
            os.environ["LINES"] = "2"
            footer.render()
            self.assertEqual(footer._previous, [])
            os.environ["LINES"] = "1"
            os.environ["COLUMNS"] = "48"
            footer.render()
        self.assertEqual(budgets, [3, 0, 0, None])
        self.assertEqual(active.columns, [40, 48])
        self.assertEqual(active.animation_steps, [0, 3])
        self.assertTrue(stream.getvalue().endswith("\nRunning\n"))

    def test_layout_keeps_default_clipping_and_owns_the_whole_budget(self) -> None:
        root = LinesWidget(["A", "B", "C", "D"])
        with (
            patch.dict(os.environ, {"COLUMNS": "40", "LINES": "5"}),
            Footer(
                stream=TerminalStringIO(), layout=lambda columns, rows: root
            ) as footer,
        ):
            with self.assertRaisesRegex(RuntimeError, "layout"):
                footer.add(Text("Extra"))
            footer.render()
            self.assertEqual(footer._previous, ["A", "B", "… 2 more rows"])
        self.assertEqual(root.animation_steps, [0])

    def test_layout_skips_redirection_and_missing_live_dimensions(self) -> None:
        def unexpected(columns: int, available_rows: int | None) -> Widget:
            raise AssertionError("no layout should run")

        redirected = StringIO()
        with Footer(
            stream=redirected, layout=unexpected, clear_on_exit=False
        ) as footer:
            footer.render()
        self.assertEqual(redirected.getvalue(), "")
        terminal = TerminalStringIO()
        with Footer(stream=terminal, layout=unexpected) as footer:
            footer.render()
        self.assertEqual(terminal.getvalue(), "")

    def test_layout_failure_precedes_output_and_preserves_the_animation_step(
        self,
    ) -> None:
        stream = TerminalStringIO()
        root = LinesWidget(["Active"])

        def layout(columns: int, available_rows: int | None) -> Widget:
            if columns == 32:
                raise ValueError("layout failed")
            return root

        with (
            patch.dict(os.environ, {"COLUMNS": "40", "LINES": "5"}),
            Footer(stream=stream, layout=layout) as footer,
        ):
            footer.render()
            before = stream.getvalue()
            with (
                patch.dict(os.environ, {"COLUMNS": "32"}),
                self.assertRaisesRegex(ValueError, "layout failed"),
            ):
                footer.render()
            self.assertEqual(stream.getvalue(), before)
            self.assertEqual(footer.columns, 40)
            footer.render()
        self.assertEqual(root.animation_steps, [0, 1])

    def test_overflow_preserves_leading_rows_and_summarizes_the_rest(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["One", "Two", "Three", "Four"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            synchronized(
                "\n\n\n\n\033[1;2r\033[2;1H"
                "\0337\033[3;1HOne\033[K\033[4;1HTwo\033[K"
                "\033[5;1H… 2 more rows\033[K\0338"
            ),
        )
        footer.finish()
        self.assertTrue(stream.getvalue().endswith("One\nTwo\nThree\nFour\n"))

    def test_summary_tracks_resizes_and_the_selected_style(self) -> None:
        stream = TerminalStringIO()
        with Footer(stream=stream, style=ASCIIStyle()) as footer:
            footer.add(LinesWidget(["A", "B", "C", "D", "E"]))
            for height, expected in (
                (3, ["5 rows"]),
                (5, ["A", "B", "~ 3 more rows"]),
                (7, ["A", "B", "C", "D", "E"]),
                (2, []),
            ):
                with patch.dict(os.environ, {"COLUMNS": "20", "LINES": str(height)}):
                    footer.render()
                    self.assertEqual(footer._previous, expected)

    def test_hidden_changes_do_not_repaint_visible_rows(self) -> None:
        stream = TerminalStringIO()
        with (
            patch.dict(os.environ, {"COLUMNS": "6", "LINES": "4"}),
            Footer(stream=stream) as footer,
        ):
            widget = footer.add(LinesWidget(["A", "B", "C"]))
            footer.render()
            self.assertEqual(footer._previous, ["A", "+2"])
            before = stream.getvalue()
            widget.update(["A", "B", "D"])
            footer.render()
            self.assertEqual(stream.getvalue(), before)
            with patch.dict(os.environ, {"COLUMNS": "1"}):
                footer.render()
                self.assertEqual(footer._previous, ["A", "…"])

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
            patch.object(footer, "_release", side_effect=RuntimeError("clear failed")),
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
            patch(
                "ansi_footer.footer.fit_footer",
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
                    "ansi_footer.footer._terminal_dimensions",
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

    def test_windows_custom_terminal_without_a_console_descriptor(self) -> None:
        stream = TerminalStringIO()
        with (
            patch("ansi_footer.footer.sys.platform", "win32"),
            patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            Footer(stream=stream) as footer,
        ):
            self.assertTrue(footer.supports_live_rendering)
            footer.add(Status("Ready", show_elapsed=False))
            footer.render()
        self.assertIn("Ready", stream.getvalue())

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

    def test_growing_tree_only_reserves_the_extra_rows_and_one_output_line(
        self,
    ) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            start = stream.tell()
            widget.lines.append("Progress")
            footer.render()

        self.assertEqual(
            stream.getvalue()[start:],
            synchronized(
                "\n\n\033[1;3r\033[3;1H\0337\033[4;1HStatus\033[K\033[5;1HProgress\033[K\0338"
            ),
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
            synchronized(
                "\033[r\033[8;1H\n\n\033[1;7r\033[7;1H\0337\033[8;1HStatus\033[K\0338"
            ),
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
            synchronized(
                "\033[r\033[5;1H\n\n\033[1;4r\033[4;1H\0337\033[5;1HStatus\033[K\0338"
            ),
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
                    stream.fail_write_at = stream.write_calls + 1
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
                    synchronized(
                        "\n\n\033[1;4r\033[4;1H\0337\033[5;1HStatus\033[K\0338"
                    ),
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
            synchronized(
                "\033[r\033[5;1H\n\n\033[1;4r\033[4;1H\0337\033[5;1HStatus\033[K\0338"
            ),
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
            "ansi_footer.footer._terminal_dimensions",
            return_value=os.terminal_size((80, 8)),
        ) as measure:
            footer.render()

        measure.assert_called_once_with(stream)
        self.assertEqual(stream.getvalue()[resize_start:], DETACH)

    def test_render_retries_conservatively_after_same_height_failure(self) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Status", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            stream.fail_write_at = stream.write_calls + 1
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()
            retry_start = len(stream.getvalue())
            footer.render()

        retry_output = stream.getvalue()[retry_start:]
        self.assertEqual(
            retry_output,
            synchronized("\n\n\033[1;4r\033[4;1H\0337\033[5;1H⠹ Status\033[K\0338"),
        )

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
        self.assertEqual(stream.getvalue()[recovery_start:], "")
        self.assertTrue(
            stream.getvalue().endswith("\030\033[0m\033[r\033[5;1H\n\033[?2026l")
        )
        self.assertNotIn("\033[J", stream.getvalue())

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
        footer.add(Status("Status", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            synchronized("\n\n\033[1;4r\033[4;1H\0337\033[5;1H⠋ Status\033[K\0338"),
        )

    def test_finish_recovers_after_write_failure_with_scroll_region_set(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO(fail_write_at=2)
        stream.fail_after_chars = len("\0337\033[5;1H")
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()
            recovery_start = len(stream.getvalue())
            footer.finish()

        self.assertEqual(stream.getvalue()[recovery_start:], "")
        self.assertTrue(stream.getvalue().endswith(ABORT_LAST_ROW))

    def test_finish_recovers_after_render_flush_failure(self) -> None:
        stream = FaultyTerminalStringIO(fail_flushes=1)
        footer = Footer(stream=stream)
        footer.add(Status("Status", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            with self.assertRaisesRegex(PresentationError, "flush failed"):
                footer.render()
            recovery_start = len(stream.getvalue())
            footer.finish()

        self.assertEqual(stream.getvalue()[recovery_start:], "")
        self.assertTrue(stream.getvalue().endswith(ABORT_LAST_ROW))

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
        widget = footer.add(LinesWidget(["One", "Two", "Three"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            start = stream.tell()
            widget.lines = ["Only"]
            footer.render()

        self.assertEqual(
            stream.getvalue()[start:],
            synchronized(
                "\033[1;4r\033[3;1H\033[K\033[4;1H\033[K\033[5;1HOnly\033[K\033[4;1H"
            ),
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
            CLEAR_LAST_ROW,
        )

    def test_shrinking_after_an_interrupted_update_erases_all_vacated_rows(
        self,
    ) -> None:
        stream = FaultyTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["One", "Two", "Three"]))
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "7"}):
            footer.render()
            widget.lines = ["First", "Second", "Third"]
            stream.fail_write_at = stream.write_calls + 1
            with self.assertRaises(PresentationError):
                footer.render()
            self.assertTrue(
                stream.getvalue().endswith("\033[5;1H\033[J\033[4;1H\033[?2026l")
            )
            stream.write("Application message\n")
            start = stream.tell()
            widget.lines = ["Done"]
            footer.render()
        self.assertEqual(
            stream.getvalue()[start:],
            synchronized("\n\n\033[1;6r\033[6;1H\0337\033[7;1HDone\033[K\0338"),
        )

    def test_clear_preserves_normal_output_cursor(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.clear()

        self.assertTrue(stream.getvalue().endswith(CLEAR_LAST_ROW))

    def test_clear_after_vertical_resize_does_not_erase_uncertain_rows(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["One", "Two", "Three", "Four"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "6"}):
            footer.render()
        resize_start = len(stream.getvalue())
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "3"}):
            footer.clear()

        self.assertEqual(stream.getvalue()[resize_start:], DETACH)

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
            DETACH,
        )
        self.assertEqual(stream.cursor_row, 4)
        self.assertEqual(footer.columns, 80)

        with patch.dict(os.environ, {"COLUMNS": "100", "LINES": "6"}):
            footer.render()

        self.assertEqual(widget.columns, [80, 100])
        self.assertEqual(footer.columns, 100)

    def test_detach_recovers_at_each_ambiguous_output_boundary(self) -> None:
        for offset in range(len(DETACH) + 1):
            with self.subTest(offset=offset):
                stream = CursorTrackingTerminalStringIO()
                footer = Footer(stream=stream)
                footer.add(LinesWidget(["Status"]))

                with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
                    footer.render()
                stream.fail_write_at = stream.write_calls + 1
                stream.fail_after_chars = offset
                with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
                    with self.assertRaises(PresentationError):
                        footer.clear()
                    self.assertFalse(stream.synchronized)
                    self.assertEqual(stream.cursor_row, 4)
                    retry_start = stream.tell()
                    footer.clear()

                self.assertEqual(stream.getvalue()[retry_start:], "")
                self.assertEqual(stream.cursor_row, 4)

    def test_interrupted_redraw_erases_known_rows_before_control_returns(self) -> None:
        update = synchronized("\0337\033[5;1HDone\033[K\0338")
        for offset in range(len(update) + 1):
            with (
                self.subTest(offset=offset),
                patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}),
            ):
                stream = CursorTrackingTerminalStringIO()
                footer = Footer(stream=stream)
                widget = footer.add(LinesWidget(["Status"]))
                footer.render()
                widget.lines = ["Done"]
                stream.fail_write_at = stream.write_calls + 1
                stream.fail_after_chars = offset
                start = stream.tell()
                with self.assertRaises(PresentationError):
                    footer.render()
                self.assertEqual(
                    stream.getvalue()[start:], update[:offset] + ABORT_LAST_ROW
                )
                self.assertFalse(stream.synchronized)
                self.assertEqual(stream.cursor_row, 4)
                start = stream.tell()
                footer.clear()
                self.assertEqual(stream.getvalue()[start:], "")
                self.assertEqual(stream.cursor_row, 4)

    def test_unknown_geometry_restores_interrupted_render_before_detach(
        self,
    ) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["Status"]))

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            widget.lines = ["Done"]
            stream.fail_write_at = stream.write_calls + 1
            stream.fail_after_chars = len("\033[?2026h\0337\033[5;1H")
            with self.assertRaisesRegex(PresentationError, "write failed"):
                footer.render()

        self.assertEqual(stream.cursor_row, 4)
        self.assertFalse(stream.synchronized)
        recovery_start = stream.tell()
        with patch.dict(os.environ, {"COLUMNS": "0", "LINES": "0"}):
            footer.clear()

        self.assertEqual(stream.getvalue()[recovery_start:], "")
        self.assertEqual(stream.cursor_row, 4)

    def test_failed_emergency_restore_retries_before_the_next_operation(self) -> None:
        stream = CursorTrackingTerminalStringIO()
        footer = Footer(stream=stream)
        widget = footer.add(LinesWidget(["Running"]))
        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            widget.lines = ["Failed"]
            stream.fail_write_at = stream.write_calls + 1
            stream.fail_after_chars = len("\033[?2026h\0337\033[5;1H")
            stream.fail_after_complete_write_at = stream.write_calls + 2
            with self.assertRaises(PresentationError) as caught:
                footer.render()
            self.assertIn(
                "cleanup also failed", getattr(caught.exception, "__notes__")[0]
            )
            recovery_start = stream.tell()
            footer.finish()
            self.assertEqual(stream.getvalue()[recovery_start:], ABORT_LAST_ROW)
            self.assertFalse(stream.synchronized)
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
                    stream.fail_write_at = stream.write_calls + 1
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

                self.assertNotIn("\033[J", stream.getvalue())
                self.assertEqual(stream.getvalue()[retry_start:], "")

    def test_title_can_be_set_without_occupying_footer_lines(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(Status("Ready", show_elapsed=False)).start()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.set_title("Value 3")
            footer.render()

        self.assertEqual(
            stream.getvalue(),
            "\033[22;2t\033]2;Value 3\007"
            + synchronized("\n\n\033[1;4r\033[4;1H\0337\033[5;1H⠋ Ready\033[K\0338"),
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
                status = footer.add(Status("Running", show_elapsed=False)).start()
                footer.render()

        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠋ Running"])
        self.assertTrue(stream.getvalue().endswith(CLEAR_LAST_ROW))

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

        with patch.object(footer, "_clear", side_effect=RuntimeError("clear failed")):
            with self.assertRaises(RuntimeError):
                footer.finish()

        self.assertTrue(stream.getvalue().endswith("\033[23;2t"))

    def test_title_cycle_restarts_after_cleanup_failure(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream)
        footer.set_title("Running")

        with patch.object(footer, "_clear", side_effect=RuntimeError("clear failed")):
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

        with patch.object(footer, "_clear", side_effect=RuntimeError("clear failed")):
            with self.assertRaises(RuntimeError):
                footer.finish()

        with patch.dict(os.environ, {"COLUMNS": "80", "LINES": "5"}):
            footer.render()
            footer.finish()

        self.assertTrue(stream.getvalue().endswith(CLEAR_LAST_ROW))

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
            footer.add(Status("Running", show_elapsed=False)).start()
            footer.render()

        self.assertTrue(stream.getvalue().endswith(CLEAR_LAST_ROW + "\n⠙ Running\n"))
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
        self.assertIn("\033[r", output)
        self.assertIn("\0338", output)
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
            CLEAR_LAST_ROW,
        )

    def test_clear_failure_leaves_final_output_eligible_for_retry(self) -> None:
        stream = TerminalStringIO()
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with patch.object(
            footer,
            "_clear",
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
        self.assertEqual(stream.flush_calls, 2)

    def test_failed_snapshot_flush_is_retried_before_live_output(self) -> None:
        stream = FaultyTerminalStringIO(fail_flushes=2)
        footer = Footer(stream=stream, clear_on_exit=False)
        footer.add(LinesWidget(["Running"]))

        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.finish()
        with self.assertRaisesRegex(PresentationError, "flush failed"):
            footer.render()
        footer.finish()

        self.assertEqual(stream.getvalue(), "\nRunning\n")
        self.assertEqual(stream.flush_calls, 3)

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
            DETACH + "\nRunning\n",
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
            DETACH,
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
        self.assertTrue(stream.getvalue().endswith(CLEAR_LAST_ROW))
        self.assertFalse(stream.getvalue().endswith("\nRunning\n"))
