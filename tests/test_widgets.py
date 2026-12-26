# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from queue import Empty, Queue
from threading import Event, RLock, current_thread, local
from typing import Any
from unittest import TestCase
from unittest.mock import patch

import ansi_footer
import ansi_footer.widgets as widgets
from ansi_footer import (
    ASCIIStyle,
    DarkStyle,
    DEFAULT_STYLE,
    EtaStyle,
    format_elapsed,
    format_eta,
    LightStyle,
    ProgressStyle,
    Segment,
    StatusStyle,
    Style,
    TreeStyle,
)
from ansi_footer.segment import cell_width, clip_text, fit_text
from ansi_footer.style import fg_8bit
from ansi_footer.widgets import (
    Group,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    Progress,
    Slot,
    Status,
    StatusState,
    Text,
)

ASCII_PROGRESS = ProgressStyle(
    filled=Segment("#"),
    head=Segment(">"),
    empty=Segment("-"),
    open=Segment("["),
    close=Segment("]"),
)
ASCII_STYLE = Style(progress=ASCII_PROGRESS)
BRAILLE_STYLE = Style(
    progress=ProgressStyle(
        filled=Segment("⣿"),
        head=Segment("⣿"),
        empty=Segment("⣉"),
        open=Segment("⢸"),
        close=Segment("⡇"),
    )
)
RUNNING_MARKER = "⠋"
NEXT_RUNNING_MARKER = "⠙"
SUCCESS_MARKER = "✓"
FAILURE_MARKER = "✗"
INTERRUPTED_MARKER = "!"
THREAD_TIMEOUT = 5.0
HOLDER_PREFIX = "lock-holder"
WAITER_PREFIX = "lock-waiter"
ACQUIRED = "acquired"
ATTEMPTED = "attempted"
COMPLETED = "completed"
TIMEOUT = "timeout"


class LockProbe:
    """Expose ordering while delegating synchronization to the widget's lock."""

    def __init__(self, lock: Any) -> None:
        self._lock = lock
        self._depth = local()
        self.holder_signals: Queue[str] = Queue()
        self.waiter_signals: Queue[str] = Queue()
        self.release_holder = Event()

    def __enter__(self) -> LockProbe:
        depth = int(getattr(self._depth, "value", 0))
        outermost = depth == 0
        thread_name = current_thread().name
        holder = outermost and thread_name.startswith(HOLDER_PREFIX)
        waiter = outermost and thread_name.startswith(WAITER_PREFIX)

        if waiter:
            self.waiter_signals.put(ATTEMPTED)

        if not self._lock.acquire(timeout=THREAD_TIMEOUT):
            raise TimeoutError("widget lock acquisition timed out")
        setattr(self._depth, "value", depth + 1)
        try:
            if holder:
                self.holder_signals.put(ACQUIRED)
                if not self.release_holder.wait(THREAD_TIMEOUT):
                    raise TimeoutError("lock holder was not released")
            elif waiter:
                self.waiter_signals.put(ACQUIRED)
        except BaseException:
            setattr(self._depth, "value", depth)
            self._lock.release()
            raise
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: object,
    ) -> None:
        depth = int(getattr(self._depth, "value", 0))
        setattr(self._depth, "value", depth - 1)
        self._lock.release()

    def observe_holder(self, future: Future[Any]) -> None:
        future.add_done_callback(self._holder_completed)

    def observe_waiter(self, future: Future[Any]) -> None:
        future.add_done_callback(self._waiter_completed)

    def next_holder_signal(self) -> str:
        return self._next_signal(self.holder_signals)

    def next_waiter_signal(self) -> str:
        return self._next_signal(self.waiter_signals)

    def _holder_completed(self, future: Future[Any]) -> None:
        self.holder_signals.put(COMPLETED)

    def _waiter_completed(self, future: Future[Any]) -> None:
        self.waiter_signals.put(COMPLETED)

    @staticmethod
    def _next_signal(signals: Queue[str]) -> str:
        try:
            return signals.get(timeout=THREAD_TIMEOUT)
        except Empty:
            return TIMEOUT


class ReentrantLockProbe:
    def __init__(self) -> None:
        self._lock = RLock()
        self.depth = 0

    def __enter__(self) -> ReentrantLockProbe:
        self._lock.acquire()
        self.depth += 1
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: object,
    ) -> None:
        self.depth -= 1
        self._lock.release()


def visible_columns(text: str) -> int:
    return cell_width(text)


def future_outcome(future: Future[Any]) -> object:
    try:
        return future.result()
    except BaseException as error:
        return error


class SpyWidget:
    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.columns: list[int] = []
        self.styles: list[Style] = []
        self.animation_steps: list[int | None] = []

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        self.columns.append(columns)
        self.styles.append(style)
        self.animation_steps.append(animation_step)
        return self.lines


class BlockingWidget:
    def __init__(self, line: str) -> None:
        self.line = line
        self.entered = Event()
        self.release = Event()

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        self.entered.set()
        if not self.release.wait(THREAD_TIMEOUT):
            raise TimeoutError("blocking widget was not released")
        return [self.line]


class ReentrantCleanupWidget:
    def __init__(self, on_cleanup: Callable[[], None]) -> None:
        self._on_cleanup = on_cleanup

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        return ["Old"]

    def __del__(self) -> None:
        self._on_cleanup()


class EtaSpyWidget(SpyWidget):
    def __init__(
        self,
        lines: list[str],
        eta_seconds: float | None,
        *,
        state: StatusState = StatusState.RUNNING,
    ) -> None:
        super().__init__(lines)
        self._eta_seconds = eta_seconds
        self._state = state
        self.eta_calls = 0

    @property
    def state(self) -> StatusState:
        return self._state

    def set_state(self, state: StatusState) -> None:
        self._state = state

    def eta_seconds(self) -> float | None:
        self.eta_calls += 1
        return self._eta_seconds


class ReentrantEtaWidget(EtaSpyWidget):
    def __init__(
        self,
        lines: list[str],
        eta_seconds: float | None,
        *,
        state: StatusState,
    ) -> None:
        super().__init__(lines, eta_seconds, state=state)
        self._on_eta: Callable[[], object] | None = None

    def set_on_eta(self, on_eta: Callable[[], object]) -> None:
        self._on_eta = on_eta

    def eta_seconds(self) -> float | None:
        on_eta = self._on_eta
        self._on_eta = None
        if on_eta is not None:
            on_eta()
        return super().eta_seconds()


class ReentrantStateWidget(EtaSpyWidget):
    def __init__(
        self,
        lines: list[str],
        eta_seconds: float | None,
        *,
        state: StatusState,
    ) -> None:
        super().__init__(lines, eta_seconds, state=state)
        self._on_state: Callable[[], object] | None = None

    @property
    def state(self) -> StatusState:
        on_state = self._on_state
        self._on_state = None
        if on_state is not None:
            on_state()
        return self._state

    def set_on_state(self, on_state: Callable[[], object]) -> None:
        self._on_state = on_state


class IncidentalStateWidget(SpyWidget):
    state = "done"


class ExternalStatefulWidget(SpyWidget):
    def __init__(self, lines: list[str], state: StatusState) -> None:
        super().__init__(lines)
        self.state = state


class NonCallableEtaWidget(SpyWidget):
    state = StatusState.RUNNING
    eta_seconds = 3.0


class InvalidEtaWidget(SpyWidget):
    state = StatusState.RUNNING

    def eta_seconds(self) -> object:
        return "soon"


class TextTests(TestCase):
    def test_update_replaces_text(self) -> None:
        text = Text("Starting", show_elapsed=False)

        text.update("Ready")

        self.assertEqual(text.view(80, DEFAULT_STYLE), ["Ready"])

    def test_update_linearizes_before_concurrent_view(self) -> None:
        text = Text("Starting", show_elapsed=False)
        probe = LockProbe(text._lock)

        with (
            patch.object(text, "_lock", probe),
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=HOLDER_PREFIX
            ) as holder_pool,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=WAITER_PREFIX
            ) as waiter_pool,
        ):
            update = holder_pool.submit(text.update, "Ready")
            probe.observe_holder(update)
            try:
                holder_signal = probe.next_holder_signal()
                view = waiter_pool.submit(text.view, 80, DEFAULT_STYLE)
                probe.observe_waiter(view)
                waiter_signal = probe.next_waiter_signal()
            finally:
                probe.release_holder.set()

        update_result = future_outcome(update)
        rendered = future_outcome(view)
        waiter_acquired = (
            probe.next_waiter_signal() if waiter_signal == ATTEMPTED else waiter_signal
        )

        self.assertEqual(holder_signal, ACQUIRED)
        self.assertEqual(waiter_signal, ATTEMPTED)
        self.assertEqual(waiter_acquired, ACQUIRED)
        self.assertIsNone(update_result)
        self.assertEqual(rendered, ["Ready"])

    def test_view_uses_ellipsis_when_text_exceeds_columns(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["Star…"])

    def test_view_uses_ellipsis_when_only_one_column_is_available(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(1, DEFAULT_STYLE), ["…"])

    def test_ascii_style_uses_one_cell_ellipsis(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(0, ASCIIStyle()), [""])
        self.assertEqual(text.view(1, ASCIIStyle()), ["~"])
        self.assertEqual(text.view(2, ASCIIStyle()), ["S~"])
        self.assertEqual(text.view(3, ASCIIStyle()), ["St~"])
        self.assertEqual(text.view(4, ASCIIStyle()), ["Sta~"])

    def test_segment_ansi_sequences_do_not_consume_layout_columns(self) -> None:
        text = Text(
            Segment("Ready", prefix="\033[1m", suffix="\033[0m"),
            show_elapsed=False,
        )

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["\033[1mReady\033[0m"])

    def test_untruncated_text_contains_open_segment_format(self) -> None:
        text = Text(Segment("Ready", prefix="\033[31m"), show_elapsed=False)

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["\033[31mReady\033[0m"])

    def test_update_measures_formatted_segment(self) -> None:
        text = Text("Starting", show_elapsed=False)

        text.update(Segment("Ready", prefix="\033[32m", suffix="\033[0m"))

        self.assertEqual(text.view(5, DEFAULT_STYLE), ["\033[32mReady\033[0m"])

    def test_plain_text_rejects_ansi_introducer(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "Segment.text must not contain ANSI control introducers",
        ):
            Text("\033[1mReady\033[0m", show_elapsed=False)

    def test_update_rejects_ansi_introducer(self) -> None:
        text = Text("Starting", show_elapsed=False)

        with self.assertRaisesRegex(
            ValueError,
            "Segment.text must not contain ANSI control introducers",
        ):
            text.update("\033[32mReady\033[0m")

    def test_segment_keeps_format_when_truncated(self) -> None:
        text = Text(
            Segment("Ready", prefix="\033[1m", suffix="\033[0m"), show_elapsed=False
        )

        self.assertEqual(text.view(3, DEFAULT_STYLE), ["\033[1mRe\033[0m…"])

    def test_fitting_preserves_internal_sgr_transitions(self) -> None:
        rendered = fit_text(
            "A\033[31mB\033[0m\033[34mCDE\033[0m",
            4,
            ellipsis=DEFAULT_STYLE.ellipsis,
        )

        self.assertEqual(rendered, "A\033[31mB\033[0m\033[34mC\033[0m…")

    def test_truncation_closes_unterminated_sgr_before_following_text(self) -> None:
        text = Text(Segment("Ready", prefix="\033[31m"), show_elapsed=False)

        rendered = text.view(3, DEFAULT_STYLE)[0]

        self.assertEqual(rendered, "\033[31mRe\033[0m…")
        self.assertEqual(f"{rendered}X", "\033[31mRe\033[0m…X")

    def test_text_measures_cjk_combining_and_emoji_cells(self) -> None:
        self.assertEqual(
            Text("界A", show_elapsed=False).view(3, DEFAULT_STYLE), ["界A"]
        )
        self.assertEqual(
            Text("e\u0301A", show_elapsed=False).view(2, DEFAULT_STYLE), ["e\u0301A"]
        )
        self.assertEqual(
            Text("👩\u200d💻A", show_elapsed=False).view(3, DEFAULT_STYLE),
            ["👩\u200d💻A"],
        )

    def test_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            text = Text("Ready")

            self.assertEqual(text.view(20, DEFAULT_STYLE), ["Ready       00:00:05"])

    def test_elapsed_suffix_is_atomic_when_space_is_tight(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 5]):
            text = Text("Ready")

            self.assertEqual(text.view(8, DEFAULT_STYLE), ["…"])
            self.assertEqual(text.view(9, DEFAULT_STYLE), [" 00:00:05"])

    def test_elapsed_can_be_hidden(self) -> None:
        text = Text("Ready", show_elapsed=False)

        self.assertEqual(text.view(20, DEFAULT_STYLE), ["Ready"])


class DurationTests(TestCase):
    def test_elapsed_uses_days_when_needed(self) -> None:
        self.assertEqual(format_elapsed(0), "00:00:00")
        self.assertEqual(format_elapsed(3661), "01:01:01")
        self.assertEqual(format_elapsed(86_400), "1d 00:00:00")
        self.assertEqual(format_elapsed(183_845), "2d 03:04:05")

    def test_eta_uses_short_duration_format_when_needed(self) -> None:
        self.assertEqual(format_eta(None), "--:--:--")
        self.assertEqual(format_eta(0), "00:00:00")
        self.assertEqual(format_eta(0.04), "00:00:01")
        self.assertEqual(format_eta(0.8), "00:00:01")
        self.assertEqual(format_eta(1.2), "00:00:02")
        self.assertEqual(format_eta(12.2), "00:00:13")
        self.assertEqual(format_eta(75.1), "00:01:16")
        self.assertEqual(format_eta(3661.2), "01:01:02")
        self.assertEqual(format_eta(90_061.2), "1d 01:01:02")

    def test_clock_boundaries_round_in_opposite_directions(self) -> None:
        for seconds, elapsed, remaining in (
            (0.6 + 0.6, "00:00:01", "00:00:02"),
            (59.99, "00:00:59", "00:01:00"),
            (3599.99, "00:59:59", "01:00:00"),
            (86399.99, "23:59:59", "1d 00:00:00"),
            (86400, "1d 00:00:00", "1d 00:00:00"),
        ):
            with self.subTest(seconds=seconds):
                self.assertEqual(format_elapsed(seconds), elapsed)
                self.assertEqual(format_eta(seconds), remaining)

    def test_only_eta_accepts_unknown_time(self) -> None:
        unknown: Any = None
        with self.assertRaises(TypeError):
            format_elapsed(unknown)
        self.assertEqual(format_eta(unknown), "--:--:--")

    def test_rejects_invalid_durations(self) -> None:
        wrong_types: list[Any] = [True, False, "1", object()]
        for formatter in (format_elapsed, format_eta):
            for value in wrong_types:
                with self.subTest(formatter=formatter, value=value):
                    with self.assertRaises(TypeError):
                        formatter(value)
            for number in (-0.1, float("inf"), float("-inf"), float("nan")):
                with self.subTest(formatter=formatter, value=number):
                    with self.assertRaises(ValueError):
                        formatter(number)


class StyleTests(TestCase):
    def test_root_namespace_reexports_public_api_only(self) -> None:
        self.assertEqual(
            set(ansi_footer.__all__),
            {
                "ASCIIStyle",
                "DarkStyle",
                "DEFAULT_STYLE",
                "Footer",
                "EtaStyle",
                "format_elapsed",
                "format_eta",
                "Group",
                "GroupAll",
                "GroupAny",
                "GroupEtaMode",
                "LightStyle",
                "has_dark_background",
                "PresentationError",
                "auto_refresh",
                "Progress",
                "ProgressStyle",
                "Status",
                "StatusState",
                "StatusStyle",
                "Slot",
                "Segment",
                "Style",
                "Subtotals",
                "Text",
                "TreeStyle",
                "Widget",
                "window_title",
            },
        )
        self.assertNotIn("_validation", ansi_footer.__all__)
        self.assertNotIn("Span", ansi_footer.__all__)
        for name in ansi_footer.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(ansi_footer, name))

    def test_widgets_namespace_reexports_widget_api_only(self) -> None:
        self.assertEqual(
            set(widgets.__all__),
            {
                "Group",
                "GroupAll",
                "GroupAny",
                "GroupEtaMode",
                "Progress",
                "Slot",
                "Status",
                "StatusState",
                "Subtotals",
                "Text",
            },
        )
        self.assertNotIn("Segment", widgets.__all__)
        self.assertNotIn("Style", widgets.__all__)
        self.assertNotIn("ProgressStyle", widgets.__all__)
        for name in widgets.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(widgets, name))

    def test_segment_wraps_text_with_sgr(self) -> None:
        segment = Segment("Ready", prefix="\033[1m", suffix="\033[0m")

        self.assertEqual(segment.render(), "\033[1mReady\033[0m")

    def test_plain_segment_is_identity(self) -> None:
        self.assertEqual(Segment("Ready").render(), "Ready")

    def test_segment_accepts_complete_sgr_wrappers(self) -> None:
        cases = (
            ("", "Ready"),
            ("\033[m", "\033[mReady\033[m"),
            (
                "\033[1m\033[38;5;160m",
                "\033[1m\033[38;5;160mReady\033[1m\033[38;5;160m\033[0m",
            ),
            (
                "\033[38;2;10;20;30m",
                "\033[38;2;10;20;30mReady\033[38;2;10;20;30m\033[0m",
            ),
            (
                "\033[38:2::10:20:30m",
                "\033[38:2::10:20:30mReady\033[38:2::10:20:30m\033[0m",
            ),
            ("\x9b31m", "\x9b31mReady\x9b31m\033[0m"),
        )

        for wrapper, expected in cases:
            with self.subTest(wrapper=wrapper):
                segment = Segment("Ready", prefix=wrapper, suffix=wrapper)
                self.assertEqual(segment.render(), expected)

    def test_segment_contains_format_without_full_reset(self) -> None:
        cases = (
            (
                Segment("Ready", prefix="\033[31m"),
                "\033[31mReady\033[0m",
            ),
            (
                Segment("Ready", suffix="\033[31m"),
                "Ready\033[31m\033[0m",
            ),
            (
                Segment("Ready", prefix="\033[1m", suffix="\033[22m"),
                "\033[1mReady\033[22m\033[0m",
            ),
        )

        for segment, expected in cases:
            with self.subTest(segment=segment):
                self.assertEqual(segment.render(), expected)

    def test_segment_repeat_contains_format_without_full_reset(self) -> None:
        segment = Segment("#", prefix="\033[31m")
        closed = Segment("#", prefix="\033[31m", suffix="\033[0m")

        self.assertEqual(segment.repeat(3), "\033[31m###\033[0m")
        self.assertEqual(closed.repeat(3), "\033[31m###\033[0m")
        self.assertEqual(Segment("#").repeat(3), "###")
        self.assertEqual(segment.repeat(0), "")

    def test_segment_rejects_ansi_control_introducers_in_text(self) -> None:
        introducers = ("\033", "\x90", "\x98", "\x9b", "\x9d", "\x9e", "\x9f")

        for introducer in introducers:
            with self.subTest(introducer=introducer):
                with self.assertRaisesRegex(
                    ValueError,
                    "Segment.text must not contain ANSI control introducers",
                ):
                    Segment(f"Ready{introducer}")

    def test_segment_rejects_non_sgr_wrappers(self) -> None:
        wrappers = (
            "plain",
            "\033[31mplain",
            "\033[31",
            "\033[2J",
            "\033[?25m",
            "\033]8;;https://example.com\033\\",
            "\x9b2J",
        )

        for wrapper in wrappers:
            with self.subTest(wrapper=wrapper, field="prefix"):
                with self.assertRaisesRegex(
                    ValueError,
                    "Segment.prefix must contain only complete SGR sequences",
                ):
                    Segment("Ready", prefix=wrapper)
            with self.subTest(wrapper=wrapper, field="suffix"):
                with self.assertRaisesRegex(
                    ValueError,
                    "Segment.suffix must contain only complete SGR sequences",
                ):
                    Segment("Ready", suffix=wrapper)

    def test_cell_width_handles_unicode_and_ansi(self) -> None:
        self.assertEqual(cell_width("\033[31m界\033[0m"), 2)
        self.assertEqual(cell_width("e\u0301"), 1)
        self.assertEqual(cell_width("👩\u200d💻"), 2)

    def test_clip_text_preserves_grapheme_boundaries_and_sgr(self) -> None:
        self.assertEqual(clip_text("界A", 1), " ")
        self.assertEqual(clip_text("界A", 2), "界")
        self.assertEqual(clip_text("e\u0301A", 1), "e\u0301")
        self.assertEqual(clip_text("👩\u200d💻A", 2), "👩\u200d💻")
        self.assertEqual(
            clip_text("\033[31mReady\033[0m", 3),
            "\033[31mRea\033[0m",
        )

    def test_style_requires_one_single_cell_ellipsis_grapheme(self) -> None:
        invalid_ellipses = (
            Segment(""),
            Segment("..."),
            Segment("界"),
            Segment("\ufe0f\u20e3…"),
        )

        for ellipsis in invalid_ellipses:
            with self.subTest(ellipsis=ellipsis):
                with self.assertRaisesRegex(
                    ValueError,
                    "Style.ellipsis must contain one grapheme with visible width 1",
                ):
                    Style(ellipsis=ellipsis)

    def test_style_accepts_formatted_single_cell_ellipsis(self) -> None:
        style = Style(ellipsis=Segment("~", prefix="\033[31m"))
        combining_style = Style(ellipsis=Segment("e\u0301"))

        self.assertEqual(style.ellipsis.text, "~")
        self.assertEqual(combining_style.ellipsis.text, "e\u0301")

    def test_formatted_ellipsis_cannot_style_following_output(self) -> None:
        style = Style(ellipsis=Segment("~", prefix="\033[31m"))
        text = Text("ABCDE", show_elapsed=False)

        rendered = text.view(2, style)[0]

        self.assertEqual(rendered, "A\033[31m~\033[0m")
        self.assertEqual(f"{rendered}X", "A\033[31m~\033[0mX")

    def test_progress_contains_formatted_ellipsis(self) -> None:
        style = Style(ellipsis=Segment("~", prefix="\033[31m"))
        progress = Progress(
            total=10,
            current=4,
            show_elapsed=False,
            show_eta=False,
        )

        rendered = progress.view(2, style)[0]

        self.assertEqual(rendered, "╸\033[31m~\033[0m")
        self.assertEqual(cell_width(rendered), 2)
        self.assertTrue(f"{rendered}X".endswith("\033[0mX"))

    def test_group_status_contains_formatted_ellipsis(self) -> None:
        style = Style(ellipsis=Segment("~", prefix="\033[31m"))
        group = Group("ABCDE", show_elapsed=False).start()

        rendered = group.view(4, style)[0]

        self.assertEqual(rendered, "⠋ A\033[31m~\033[0m")
        self.assertEqual(cell_width(rendered), 4)
        self.assertTrue(f"{rendered}X".endswith("\033[0mX"))

    def test_status_style_requires_nonempty_running_frames(self) -> None:
        with self.assertRaises(ValueError):
            StatusStyle(
                running=(),
                success=Segment("+"),
                failure=Segment("x"),
                interrupted=Segment("!"),
            )

    def test_status_style_accepts_common_measured_width(self) -> None:
        style = StatusStyle(
            pending=Segment("待"),
            running=(Segment("界"),),
            success=Segment("好"),
            failure=Segment("悪"),
            interrupted=Segment("止"),
        )

        self.assertEqual(cell_width(style.running[0].render()), 2)

    def test_status_style_rejects_different_measured_widths(self) -> None:
        with self.assertRaises(ValueError):
            StatusStyle(
                running=(Segment("界"),),
                success=Segment("+"),
                failure=Segment("x"),
                interrupted=Segment("!"),
            )

    def test_status_style_rejects_zero_width_markers(self) -> None:
        with self.assertRaises(ValueError):
            StatusStyle(
                pending=Segment(""),
                running=(Segment(""),),
                success=Segment(""),
                failure=Segment(""),
                interrupted=Segment(""),
            )

    def test_tree_style_accepts_common_measured_width(self) -> None:
        style = TreeStyle(
            branch=Segment("界"),
            last=Segment("好"),
            continuation=Segment("悪"),
            indent=Segment("止"),
        )

        self.assertEqual(cell_width(style.branch.render()), 2)

    def test_tree_style_rejects_different_measured_widths(self) -> None:
        with self.assertRaises(ValueError):
            TreeStyle(
                branch=Segment("+"),
                last=Segment(". "),
                continuation=Segment("  "),
                indent=Segment("  "),
            )

    def test_progress_style_accepts_one_cell_bar_tokens(self) -> None:
        style = ProgressStyle(
            filled=Segment("#"),
            head=Segment(">"),
            empty=Segment("-"),
            open=Segment("["),
            close=Segment("]"),
        )

        self.assertEqual(cell_width(style.filled.render()), 1)

    def test_progress_style_accepts_empty_delimiters(self) -> None:
        style = ProgressStyle(
            filled=Segment("#"),
            head=Segment(">"),
            empty=Segment("-"),
            open=Segment(""),
            close=Segment(""),
        )

        self.assertEqual(cell_width(style.open.render()), 0)

    def test_progress_style_rejects_non_one_cell_bar_tokens(self) -> None:
        invalid_styles = [
            {"filled": Segment("##")},
            {"head": Segment(">>")},
            {"empty": Segment("--")},
        ]

        for override in invalid_styles:
            with self.subTest(override=override):
                kwargs = {
                    "filled": Segment("#"),
                    "head": Segment(">"),
                    "empty": Segment("-"),
                    "open": Segment("["),
                    "close": Segment("]"),
                }
                kwargs.update(override)
                with self.assertRaises(ValueError):
                    ProgressStyle(**kwargs)

    def test_progress_style_rejects_delimiters_wider_than_one_cell(self) -> None:
        invalid_styles = [
            {"open": Segment("[[")},
            {"close": Segment("]]")},
        ]

        for override in invalid_styles:
            with self.subTest(override=override):
                kwargs = {
                    "filled": Segment("#"),
                    "head": Segment(">"),
                    "empty": Segment("-"),
                    "open": Segment("["),
                    "close": Segment("]"),
                }
                kwargs.update(override)
                with self.assertRaises(ValueError):
                    ProgressStyle(**kwargs)

    def test_fg_8bit_code_must_be_integer(self) -> None:
        invalid_codes: list[Any] = [True, 1.5, "1"]

        for code in invalid_codes:
            with self.subTest(code=code):
                with self.assertRaises(TypeError):
                    fg_8bit(code)

    def test_ascii_style_uses_ascii_symbols(self) -> None:
        style = ASCIIStyle()
        symbols = (
            style.progress.filled.text,
            style.progress.head.text,
            style.progress.empty.text,
            style.progress.open.text,
            style.progress.close.text,
            style.status.pending.text,
            *(segment.text for segment in style.status.running),
            style.status.success.text,
            style.status.failure.text,
            style.status.interrupted.text,
            style.tree.branch.text,
            style.tree.last.text,
            style.tree.continuation.text,
            style.tree.indent.text,
            style.eta.symbol.text,
            style.eta.open.text,
            style.eta.close.text,
            style.ellipsis.text,
        )

        self.assertTrue(all(symbol.isascii() for symbol in symbols))

    def test_ascii_style_renders_status_with_ascii_marker(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(status.view(80, ASCIIStyle()), ["| Starting"])

    def test_dark_style_formats_status_markers_for_dark_backgrounds(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(
            status.view(80, DarkStyle()), ["\033[38;5;32m⠋\033[0m Starting"]
        )

        status.finish_as_success()

        self.assertEqual(
            status.view(80, DarkStyle()), ["\033[38;5;34m✓\033[0m Starting"]
        )

    def test_light_style_formats_status_markers_for_light_backgrounds(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(
            status.view(80, LightStyle()), ["\033[38;5;25m⠋\033[0m Starting"]
        )

        status.finish_as_failure()

        self.assertEqual(
            status.view(80, LightStyle()), ["\033[38;5;124m✗\033[0m Starting"]
        )

    def test_dark_style_formats_tree_prefixes_and_empty_progress_cells(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        progress = group.add(
            Progress(show_elapsed=False, show_eta=False, total=10)
        ).start()

        progress.update(4)

        self.assertEqual(
            group.view(13, DarkStyle()),
            [
                "\033[38;5;32m⠋\033[0m Tasks",
                "\033[38;5;239m╰ \033[0m━╸\033[38;5;239m───\033[0m  4/10",
            ],
        )

    def test_light_style_formats_tree_prefixes_and_empty_progress_cells(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        progress = group.add(
            Progress(show_elapsed=False, show_eta=False, total=10)
        ).start()

        progress.update(4)

        self.assertEqual(
            group.view(13, LightStyle()),
            [
                "\033[38;5;25m⠋\033[0m Tasks",
                "\033[38;5;253m╰ \033[0m━╸\033[38;5;253m───\033[0m  4/10",
            ],
        )

    def test_dark_style_keeps_eta_unformatted(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10).start()
            progress.update(4)

            expected = "━╸\033[38;5;239m───\033[0m  4/10 00:00:05 (ETA 00:00:08)"
            self.assertEqual(
                progress.view(visible_columns(expected), DarkStyle()),
                [expected],
            )

    def test_dark_style_formats_ellipsis_without_changing_layout_width(self) -> None:
        text = Text("Starting", show_elapsed=False)

        self.assertEqual(text.view(5, DarkStyle()), ["Star\033[38;5;239m…\033[0m"])

    def test_dark_style_does_not_cut_formatted_status_marker(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertEqual(status.view(1, DarkStyle()), ["\033[38;5;239m…\033[0m"])

    def test_dark_marker_format_does_not_replace_plain_status_content(self) -> None:
        status = Status("Ready", show_elapsed=False).start()

        self.assertEqual(
            status.view(4, DarkStyle()),
            ["\033[38;5;32m⠋\033[0m R\033[38;5;239m…\033[0m"],
        )

    def test_partial_format_keeps_other_preset_colors(self) -> None:
        style = DarkStyle()
        bold = ("\033[1m", "\033[0m")
        status = style.status.with_format(success=bold)
        self.assertEqual(status.success.render(), "\033[1m✓\033[0m")
        self.assertEqual(status.running, style.status.running)
        self.assertEqual(status.failure, style.status.failure)
        self.assertEqual(status.with_format(success=("", "")).success, Segment("✓"))
        self.assertEqual(
            style.progress.with_format(head=bold).empty, style.progress.empty
        )
        self.assertEqual(style.tree.with_format(last=bold).branch, style.tree.branch)
        eta = style.eta.with_format(symbol=bold)
        self.assertEqual(eta.with_format(open=bold).symbol, eta.symbol)

    def test_progress_style_formats_bar_segments(self) -> None:
        bold = ("\033[1m", "\033[0m")
        style = Style(
            progress=ASCII_PROGRESS.with_format(
                filled=bold,
                head=bold,
                empty=bold,
                open=bold,
                close=bold,
            )
        )
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(4)

        expected = (
            "\033[1m[\033[0m"
            "\033[1m#\033[0m"
            "\033[1m>\033[0m"
            "\033[1m---\033[0m"
            "\033[1m]\033[0m  4/10"
        )
        self.assertEqual(progress.view(13, style), [expected])

    def test_tree_style_formats_prefixes_without_changing_cell_width(self) -> None:
        style = Style(
            tree=DEFAULT_STYLE.tree.with_format(
                branch=("\033[2m", "\033[0m"),
                last=("\033[2m", "\033[0m"),
            )
        )
        group = Group("Tasks", show_elapsed=False).start()
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(
            group.view(80, style),
            [
                "⠋ Tasks",
                "\033[2m├ \033[0mTask 1",
                "\033[2m╰ \033[0mTask 2",
            ],
        )


class StatusTests(TestCase):
    def test_text_and_status_are_independent_types(self) -> None:
        status = Status("Starting", show_elapsed=False)

        self.assertNotIsInstance(status, Text)
        self.assertFalse(issubclass(Status, Text))
        self.assertFalse(issubclass(Text, Status))

    def test_state_markers_have_a_common_measured_width(self) -> None:
        self.assertEqual(DEFAULT_STYLE.status.running[0].text, RUNNING_MARKER)
        self.assertEqual(DEFAULT_STYLE.status.success.text, SUCCESS_MARKER)
        self.assertEqual(DEFAULT_STYLE.status.interrupted.text, INTERRUPTED_MARKER)
        markers = (
            DEFAULT_STYLE.status.pending,
            *DEFAULT_STYLE.status.running,
            DEFAULT_STYLE.status.success,
            DEFAULT_STYLE.status.failure,
            DEFAULT_STYLE.status.interrupted,
        )
        self.assertEqual({cell_width(marker.render()) for marker in markers}, {1})

    def test_running_status_uses_running_marker(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertIs(status.state, StatusState.RUNNING)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Starting"])

    def test_status_can_hide_marker_in_every_state(self) -> None:
        cases = (
            (None, StatusState.PENDING),
            (None, StatusState.RUNNING),
            ("finish_as_success", StatusState.SUCCESS),
            ("finish_as_failure", StatusState.FAILURE),
            ("finish_as_interrupted", StatusState.INTERRUPTED),
        )

        for finish_name, expected_state in cases:
            with self.subTest(state=expected_state):
                status = Status(
                    "Running",
                    show_marker=False,
                    show_elapsed=False,
                )
                if expected_state is not StatusState.PENDING:
                    status.start()
                if finish_name is not None:
                    getattr(status, finish_name)()

                self.assertIs(status.state, expected_state)
                self.assertEqual(status.view(80, DEFAULT_STYLE), ["Running"])

    def test_hidden_marker_does_not_advance_standalone_animation(self) -> None:
        status = Status("Running", show_marker=False, show_elapsed=False).start()

        status.view(80, DEFAULT_STYLE)
        status.view(80, DEFAULT_STYLE)

        self.assertEqual(status._standalone_animation_step, 0)

    def test_hidden_empty_status_has_no_separator_before_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            status = Status("", show_marker=False).start()

            self.assertEqual(status.view(8, DEFAULT_STYLE), ["00:00:05"])

    def test_hidden_status_preserves_formatted_content_when_truncated(self) -> None:
        status = Status(
            Segment("Ready", prefix="\033[1m", suffix="\033[0m"),
            show_marker=False,
            show_elapsed=False,
        )

        self.assertEqual(
            status.view(3, DEFAULT_STYLE),
            ["\033[1mRe\033[0m…"],
        )

    def test_status_contains_open_content_format_before_elapsed_suffix(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            status = Status(Segment("Ready", prefix="\033[31m")).start()
            rendered = status.view(30, DEFAULT_STYLE)[0]

        self.assertIn("\033[31mReady\033[0m", rendered)
        self.assertLess(rendered.index("\033[0m"), rendered.index("00:00:05"))

    def test_running_status_marker_advances_on_each_view(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Starting"])
        self.assertEqual(
            status.view(80, DEFAULT_STYLE), [f"{NEXT_RUNNING_MARKER} Starting"]
        )

    def test_explicit_animation_step_does_not_advance_direct_views(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(
            status.view(80, DEFAULT_STYLE, animation_step=3),
            ["⠸ Starting"],
        )
        self.assertEqual(
            status.view(80, DEFAULT_STYLE, animation_step=3),
            ["⠸ Starting"],
        )
        self.assertEqual(status.view(80, DEFAULT_STYLE), ["⠋ Starting"])

    def test_direct_animation_step_is_not_normalized_by_previous_style(self) -> None:
        two_frames = Style(
            status=StatusStyle(
                running=(Segment("a"), Segment("b")),
                success=Segment("+"),
                failure=Segment("x"),
                interrupted=Segment("!"),
            )
        )
        three_frames = Style(
            status=StatusStyle(
                running=(Segment("a"), Segment("b"), Segment("c")),
                success=Segment("+"),
                failure=Segment("x"),
                interrupted=Segment("!"),
            )
        )
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(status.view(80, two_frames), ["a Starting"])
        self.assertEqual(status.view(80, two_frames), ["b Starting"])
        self.assertEqual(status.view(80, three_frames), ["c Starting"])

    def test_status_uses_supplied_style_markers(self) -> None:
        style = Style(
            status=StatusStyle(
                running=(Segment("~"),),
                success=Segment("+"),
                failure=Segment("x"),
                interrupted=Segment("!"),
            )
        )
        status = Status("Starting", show_elapsed=False).start()

        self.assertEqual(status.view(80, style), ["~ Starting"])

    def test_formatted_segment_keeps_format_when_status_is_truncated(self) -> None:
        status = Status(
            Segment("Ready", prefix="\033[1m", suffix="\033[0m"),
            show_elapsed=False,
        ).start()

        self.assertEqual(
            status.view(5, DEFAULT_STYLE),
            [f"{RUNNING_MARKER} \033[1mRe\033[0m…"],
        )

    def test_update_replaces_status_text(self) -> None:
        status = Status("Starting", show_elapsed=False).start()

        status.update("Ready")

        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{RUNNING_MARKER} Ready"])

    def test_update_linearizes_before_concurrent_finish(self) -> None:
        status = Status("Starting", show_elapsed=False)
        probe = LockProbe(status._lock)

        with (
            patch.object(status, "_lock", probe),
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=HOLDER_PREFIX
            ) as holder_pool,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=WAITER_PREFIX
            ) as waiter_pool,
        ):
            update = holder_pool.submit(status.update, "Ready")
            probe.observe_holder(update)
            try:
                holder_signal = probe.next_holder_signal()
                finish = waiter_pool.submit(status.finish_as_success)
                probe.observe_waiter(finish)
                waiter_signal = probe.next_waiter_signal()
            finally:
                probe.release_holder.set()

        update_result = future_outcome(update)
        finish_result = future_outcome(finish)
        waiter_acquired = (
            probe.next_waiter_signal() if waiter_signal == ATTEMPTED else waiter_signal
        )

        self.assertEqual(holder_signal, ACQUIRED)
        self.assertEqual(waiter_signal, ATTEMPTED)
        self.assertEqual(waiter_acquired, ACQUIRED)
        self.assertIsNone(update_result)
        self.assertIsNone(finish_result)
        self.assertIs(status.state, StatusState.SUCCESS)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Ready"])

    def test_finish_as_success_uses_success_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_success()

        self.assertIs(status.state, StatusState.SUCCESS)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Running"])

    def test_finish_as_failure_uses_failure_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_failure()

        self.assertIs(status.state, StatusState.FAILURE)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{FAILURE_MARKER} Running"])

    def test_finish_as_interrupted_uses_interrupted_marker(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_interrupted()

        self.assertIs(status.state, StatusState.INTERRUPTED)
        self.assertEqual(
            status.view(80, DEFAULT_STYLE), [f"{INTERRUPTED_MARKER} Running"]
        )

    def test_finish_as_method_after_finish_raises_runtime_error(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_success()

        with self.assertRaises(RuntimeError):
            status.finish_as_interrupted()
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Running"])

    def test_update_after_finish_raises_runtime_error(self) -> None:
        status = Status("Running", show_elapsed=False)

        status.finish_as_failure()

        with self.assertRaises(RuntimeError):
            status.update("Ready")
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{FAILURE_MARKER} Running"])

    def test_reentrant_finish_during_update_preserves_previous_content(self) -> None:
        status = Status("Running", show_elapsed=False)

        class FinishingText:
            def __str__(self) -> str:
                status.finish_as_success()
                return "Ready"

        with self.assertRaises(RuntimeError):
            status.update(FinishingText())

        self.assertIs(status.state, StatusState.SUCCESS)
        self.assertEqual(status.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Running"])

    def test_view_uses_ellipsis_when_status_exceeds_columns(self) -> None:
        status = Status("Running", show_elapsed=False).start()

        self.assertEqual(status.view(5, DEFAULT_STYLE), [f"{RUNNING_MARKER} Ru…"])

    def test_status_measures_formatted_content_after_marker(self) -> None:
        status = Status(
            Segment("Ready", prefix="\033[1m", suffix="\033[0m"),
            show_elapsed=False,
        ).start()

        expected = f"{RUNNING_MARKER} \033[1mReady\033[0m"
        self.assertEqual(status.view(7, DEFAULT_STYLE), [expected])

    def test_finish_freezes_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 10]):
            status = Status("Running").start()
            status.finish_as_success()

            self.assertEqual(
                status.view(30, DEFAULT_STYLE),
                [f"{SUCCESS_MARKER} Running             00:00:05"],
            )


class SlotTests(TestCase):
    def test_empty_slot_renders_no_lines(self) -> None:
        self.assertEqual(Slot().view(80, DEFAULT_STYLE), [])

    def test_set_returns_exact_widget_and_delegates_view(self) -> None:
        slot = Slot()
        widget = SpyWidget(["Task"])

        result = slot.set(widget)

        self.assertIs(result, widget)
        self.assertEqual(slot.view(20, DEFAULT_STYLE), ["Task"])
        self.assertEqual(widget.columns, [20])
        self.assertEqual(widget.styles, [DEFAULT_STYLE])

    def test_slot_forwards_explicit_animation_step(self) -> None:
        slot = Slot()
        widget = slot.set(SpyWidget(["Task"]))

        self.assertEqual(
            slot.view(20, DEFAULT_STYLE, animation_step=5),
            ["Task"],
        )
        self.assertEqual(widget.animation_steps, [5])

    def test_replacement_does_not_mutate_displaced_widget(self) -> None:
        slot = Slot()
        displaced = slot.set(Status("Old", show_elapsed=False)).start()

        slot.set(Text("New", show_elapsed=False))

        self.assertIs(displaced.state, StatusState.RUNNING)
        self.assertEqual(slot.view(80, DEFAULT_STYLE), ["New"])

    def test_clear_is_idempotent(self) -> None:
        slot = Slot()
        slot.set(Text("Task", show_elapsed=False))

        slot.clear()
        slot.clear()

        self.assertEqual(slot.view(80, DEFAULT_STYLE), [])

    def test_constructor_does_not_accept_a_child(self) -> None:
        slot_type: Any = Slot

        with self.assertRaises(TypeError):
            slot_type(Text("Task", show_elapsed=False))

    def test_child_is_not_exposed(self) -> None:
        slot = Slot()
        slot.set(Status("Task", show_elapsed=False))

        self.assertFalse(hasattr(slot, "child"))
        self.assertFalse(hasattr(slot, "state"))

    def test_direct_self_assignment_preserves_existing_child(self) -> None:
        slot = Slot()
        original = slot.set(Text("Original", show_elapsed=False))

        with self.assertRaisesRegex(ValueError, "cannot contain itself"):
            slot.set(slot)

        self.assertEqual(slot.view(80, DEFAULT_STYLE), ["Original"])
        self.assertIs(slot.set(original), original)

    def test_set_does_not_wait_for_an_in_flight_child_view(self) -> None:
        slot = Slot()
        blocking = slot.set(BlockingWidget("Old"))
        replacement = Text("New", show_elapsed=False)

        with ThreadPoolExecutor(max_workers=2) as pool:
            rendered = pool.submit(slot.view, 80, DEFAULT_STYLE)
            child_entered = blocking.entered.wait(THREAD_TIMEOUT)
            replaced = pool.submit(slot.set, replacement)
            try:
                _completed, pending = wait((replaced,), timeout=THREAD_TIMEOUT)
                replacement_completed_before_release = not pending
            finally:
                blocking.release.set()

        self.assertTrue(child_entered)
        self.assertTrue(replacement_completed_before_release)
        self.assertIs(future_outcome(replaced), replacement)
        self.assertEqual(future_outcome(rendered), ["Old"])
        self.assertEqual(slot.view(80, DEFAULT_STYLE), ["New"])

    def test_replacement_releases_displaced_child_after_lock(self) -> None:
        slot = Slot()
        probe = ReentrantLockProbe()
        cleanup_depths: list[int] = []
        cleanup_views: list[list[str]] = []

        def cleanup() -> None:
            cleanup_depths.append(probe.depth)
            cleanup_views.append(slot.view(80, DEFAULT_STYLE))

        with patch.object(slot, "_lock", probe):
            slot.set(ReentrantCleanupWidget(cleanup))
            slot.set(Text("New", show_elapsed=False))

        self.assertEqual(cleanup_depths, [0])
        self.assertEqual(cleanup_views, [["New"]])

    def test_clear_releases_displaced_child_after_lock(self) -> None:
        slot = Slot()
        probe = ReentrantLockProbe()
        cleanup_depths: list[int] = []
        cleanup_views: list[list[str]] = []

        def cleanup() -> None:
            cleanup_depths.append(probe.depth)
            cleanup_views.append(slot.view(80, DEFAULT_STYLE))

        with patch.object(slot, "_lock", probe):
            slot.set(ReentrantCleanupWidget(cleanup))
            slot.clear()

        self.assertEqual(cleanup_depths, [0])
        self.assertEqual(cleanup_views, [[]])


class GroupTests(TestCase):
    def test_sibling_bars_share_columns_as_downloads_finish(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll("Downloads", eta_mode=GroupEtaMode.PARALLEL).start()
            first = group.add(Progress(label="Index", total=20, current=20)).start()
            second = group.add(Progress(label="Archive", total=70)).start()
            second.advance(35)
            clock.return_value = 5
            short = "├ ⠋ Index   [######] 20/20 00:00:05 (ETA 00:00:00)"
            long = "╰ ⠋ Archive [##>---] 35/70 00:00:05 (ETA 00:00:05)"
            columns = cell_width(short)
            self.assertEqual(
                group.view(columns, ASCII_STYLE, animation_step=0)[1:], [short, long]
            )

            first.finish_as_success()
            done = "├ ✓ Index   [######] 20/20 00:00:05"
            self.assertEqual(
                group.view(columns, ASCII_STYLE, animation_step=0)[1:], [done, long]
            )
            second.update(70)
            second.finish_as_success()
            group.finish()
            self.assertEqual(
                group.view(columns, ASCII_STYLE)[1:],
                [done, "╰ ✓ Archive [######] 70/70 00:00:05"],
            )

    def test_progress_columns_measure_styled_labels_and_current_slot_occupants(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(
            Progress(label="A", total=10, show_eta=False, show_elapsed=False)
        ).start()
        slot = group.add(Slot())
        slot.set(
            Progress(
                label=Segment("下载", prefix="\033[31m"),
                total=10,
                show_eta=False,
                show_elapsed=False,
            )
        ).start()
        self.assertEqual(
            group.view(22, ASCII_STYLE, animation_step=0)[1:],
            ["├ ⠋ A    [-----]  0/10", "╰ ⠋ \033[31m下载\033[0m [-----]  0/10"],
        )
        slot.clear()
        self.assertEqual(
            group.view(22, ASCII_STYLE, animation_step=0)[1:],
            ["╰ ⠋ A [--------]  0/10"],
        )

    def test_long_label_keeps_room_for_all_bars_on_a_narrow_terminal(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(Progress(label="A", current=2, total=10)).start()
        label = Segment("Supercalifragilisticexpialidocious", prefix="\033[31m")
        group.add(Progress(label=label, current=4, total=10)).start()

        self.assertEqual(
            group.view(26, ASCII_STYLE, animation_step=0)[1:],
            [
                "├ ⠋ A         [>---]  2/10",
                "╰ ⠋ \033[31mSupercal\033[0m… [#>--]  4/10",
            ],
        )

    def test_wide_marker_keeps_sibling_bars_aligned_at_their_minimum_width(
        self,
    ) -> None:
        style = ASCIIStyle(
            status=StatusStyle(
                (Segment("[busy]"),),
                Segment("[done]"),
                Segment("[fail]"),
                Segment("[stop]"),
                pending=Segment("[wait]"),
            )
        )
        group = Group(show_elapsed=False).start()
        group.add(Progress(label="Files", total=5, current=1)).start()
        group.add(
            Progress(label="Index", total=5, current=1, show_marker=False)
        ).start()

        self.assertEqual(
            group.view(14, style)[1:],
            [". [busy] # 1/5", ". Index  # 1/5"],
        )

    def test_bars_align_with_different_totals_units_and_optional_fields(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = Group("Tasks", show_elapsed=False).start()
            files = group.add(
                Progress(
                    label="Test",
                    total=1000,
                    unit="files",
                    show_percent=True,
                )
            ).start()
            files.advance(300)
            group.add(
                Progress(total=75, current=50, show_elapsed=False, show_eta=False)
            ).start()
            clock.return_value = 4
            self.assertEqual(
                group.view(64, ASCII_STYLE)[1:],
                [
                    "├ ⠋ Test [##>-----]  300/1000 files  30% 00:00:04 (ETA 00:00:10)",
                    "╰        [#####>--]   50/75",
                ],
            )

    def test_custom_progress_view_is_called_once_with_the_shared_step(self) -> None:
        calls: list[tuple[int, int | None]] = []

        class CustomProgress(Progress):
            def view(
                self,
                columns: int,
                style: Style,
                *,
                animation_step: int | None = None,
            ) -> list[str]:
                calls.append((columns, animation_step))
                return ["Custom"]

        group = Group("Tasks", show_elapsed=False)
        group.add(Progress(total=10, show_elapsed=False, show_eta=False))
        group.add(CustomProgress(total=10, label="A very long custom label"))
        self.assertEqual(
            group.view(16, ASCII_STYLE, animation_step=3)[1:],
            ["├ [------]  0/10", "╰ Custom"],
        )
        self.assertEqual(calls, [(14, 3)])

    def test_empty_group_renders_status_line(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()

        self.assertEqual(group.view(80, DEFAULT_STYLE), ["⠋ Tasks"])

    def test_group_uses_and_forwards_explicit_animation_step(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        child = group.add(SpyWidget(["Task"]))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE, animation_step=4),
            ["⠼ Tasks", "╰ Task"],
        )
        self.assertEqual(child.animation_steps, [4])

    def test_group_can_hide_marker_without_hiding_child_marker(self) -> None:
        group = Group("Tasks", show_marker=False, show_elapsed=False).start()
        group.add(Status("Task", show_elapsed=False)).start()

        self.assertEqual(
            group.view(80, DEFAULT_STYLE, animation_step=4),
            ["Tasks", "╰ ⠼ Task"],
        )

    def test_all_group_types_can_hide_marker_without_changing_state(self) -> None:
        for cls in (Group, GroupAll, GroupAny):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks", show_marker=False, show_elapsed=False)
                child = group.add(Status("Task", show_elapsed=False))
                child.finish_as_success()
                if isinstance(group, Group):
                    group.finish_as_success()
                else:
                    group.finish()

                self.assertIs(group.state, StatusState.SUCCESS)
                self.assertEqual(group.view(5, DEFAULT_STYLE)[0], "Tasks")

    def test_hidden_empty_group_has_no_separator_before_eta(self) -> None:
        group = GroupAll(
            eta_mode=GroupEtaMode.PARALLEL,
            show_marker=False,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Task"], 10))

        eta = "(ETA 00:00:10)"
        self.assertEqual(group.view(cell_width(eta), DEFAULT_STYLE)[0], eta)

    def test_hidden_nested_groups_forward_animation_through_slot(self) -> None:
        outer = Group("Outer", show_marker=False, show_elapsed=False).start()
        inner = outer.add(Group("Inner", show_marker=False, show_elapsed=False)).start()
        slot = inner.add(Slot())
        slot.set(Status("Leaf", show_elapsed=False)).start()

        self.assertEqual(
            outer.view(80, DEFAULT_STYLE, animation_step=5),
            ["Outer", "╰ Inner", "  ╰ ⠴ Leaf"],
        )

    def test_group_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            group = Group("Tasks").start()

            self.assertEqual(group.view(20, DEFAULT_STYLE), ["⠋ Tasks     00:00:05"])

    def test_add_returns_widget(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        widget = Text("Task", show_elapsed=False)

        result = group.add(widget)

        self.assertIs(result, widget)

    def test_group_renders_children_with_tree_prefixes(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            [
                "⠋ Tasks",
                "├ Task 1",
                "╰ Task 2",
            ],
        )

    def test_group_prefixes_only_children_that_render_lines(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(SpyWidget([]))
        group.add(SpyWidget(["One"]))
        group.add(SpyWidget([]))
        group.add(SpyWidget(["Two", "Detail"]))
        group.add(SpyWidget([]))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            [
                "⠋ Tasks",
                "├ One",
                "╰ Two",
                "  Detail",
            ],
        )

    def test_group_with_only_zero_line_children_renders_only_status(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(SpyWidget([]))
        group.add(Slot())

        self.assertEqual(group.view(80, DEFAULT_STYLE), ["⠋ Tasks"])

    def test_group_child_contains_open_segment_format(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(
            Text(
                Segment("Task", prefix="\033[31m"),
                show_elapsed=False,
            )
        )

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            ["⠋ Tasks", "╰ \033[31mTask\033[0m"],
        )

    def test_group_snapshots_membership_and_views_children_independently(
        self,
    ) -> None:
        group = Group("Tasks", show_elapsed=False)
        blocking = group.add(BlockingWidget("First"))
        later = group.add(Text("Before", show_elapsed=False))
        added = Text("New", show_elapsed=False)

        def add_widget() -> None:
            group.add(added)

        with ThreadPoolExecutor(max_workers=3) as pool:
            rendered = pool.submit(lambda: group.view(80, DEFAULT_STYLE)[1:])
            child_entered = blocking.entered.wait(THREAD_TIMEOUT)
            update = pool.submit(later.update, "After")
            add = pool.submit(add_widget)
            try:
                _completed, pending = wait(
                    (update, add),
                    timeout=THREAD_TIMEOUT,
                )
                operations_completed_before_release = not pending
            finally:
                blocking.release.set()

        future_outcome(update)
        future_outcome(add)
        first_view = future_outcome(rendered)

        self.assertTrue(child_entered)
        self.assertTrue(operations_completed_before_release)
        self.assertEqual(first_view, ["├ First", "╰ After"])
        self.assertEqual(
            group.view(80, DEFAULT_STYLE)[1:],
            ["├ First", "├ After", "╰ New"],
        )

    def test_group_uses_supplied_style_tree_prefixes(self) -> None:
        style = Style(
            tree=TreeStyle(
                branch=Segment("+ "),
                last=Segment("\\ "),
                continuation=Segment("| "),
                indent=Segment("  "),
            )
        )
        group = Group("Tasks", show_elapsed=False).start()
        group.add(Text("Task 1", show_elapsed=False))
        group.add(Text("Task 2", show_elapsed=False))

        self.assertEqual(group.view(80, style), ["⠋ Tasks", "+ Task 1", "\\ Task 2"])

    def test_group_renders_multiline_children_with_continuation_prefixes(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(SpyWidget(["One", "Two"]))
        group.add(SpyWidget(["Three", "Four"]))

        self.assertEqual(
            group.view(80, DEFAULT_STYLE),
            [
                "⠋ Tasks",
                "├ One",
                "│ Two",
                "╰ Three",
                "  Four",
            ],
        )

    def test_group_rechecks_width_after_prefix_and_child_grapheme_composition(
        self,
    ) -> None:
        style = Style(
            tree=TreeStyle(
                branch=Segment("#"),
                last=Segment("#"),
                continuation=Segment("#"),
                indent=Segment("#"),
            )
        )
        group = Group("Tasks", show_elapsed=False)
        group.add(Text("\ufe0f\u20e3X", show_elapsed=False))

        rendered = group.view(2, style)[1]

        self.assertEqual(rendered, "#…")
        self.assertEqual(cell_width(rendered), 2)

    def test_group_passes_remaining_columns_to_children(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        widget = group.add(SpyWidget(["Task"]))

        group.view(20, DEFAULT_STYLE)

        self.assertEqual(widget.columns, [18])

    def test_group_state_updates_status_line(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        child = group.add(Status("Task", show_elapsed=False))

        group.update("Done")
        child.finish_as_success()
        group.finish_as_success()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{SUCCESS_MARKER} Done")

    def test_group_explicit_finish_does_not_inspect_children(self) -> None:
        cases = (
            ("finish_as_success", StatusState.SUCCESS),
            ("finish_as_failure", StatusState.FAILURE),
            ("finish_as_interrupted", StatusState.INTERRUPTED),
        )

        for finish_name, expected_state in cases:
            with self.subTest(finish=finish_name):
                group = Group("Tasks", show_elapsed=False)
                group.add(Status("Still running", show_elapsed=False))

                getattr(group, finish_name)()

                self.assertIs(group.state, expected_state)

    def test_group_explicit_finish_is_a_single_terminal_transition(self) -> None:
        group = Group("Tasks", show_elapsed=False)

        group.finish_as_success()

        with self.assertRaises(RuntimeError):
            group.finish_as_failure()
        with self.assertRaises(RuntimeError):
            group.update("Done")
        with self.assertRaises(RuntimeError):
            group.add(Text("Late", show_elapsed=False))

    def test_aggregate_group_closes_after_one_finish(self) -> None:
        for cls in (GroupAll, GroupAny):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks")
                group.add(Status("Task")).finish_as_failure()
                group.finish()
                with self.assertRaises(RuntimeError):
                    group.update("Done")
                with self.assertRaises(RuntimeError):
                    group.finish()
                with self.assertRaises(RuntimeError):
                    group.add(Text("Late"))

    def test_groups_expose_only_their_own_finish_methods(self) -> None:
        manual = {"finish_as_success", "finish_as_failure", "finish_as_interrupted"}
        for cls, expected in (
            (Group, manual),
            (GroupAll, {"finish"}),
            (GroupAny, {"finish"}),
        ):
            with self.subTest(group=cls.__name__):
                methods = {name for name in dir(cls) if name.startswith("finish")}
                self.assertEqual(methods, expected)

    def test_group_exposes_state(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()

        self.assertIs(group.state, StatusState.RUNNING)

    def test_aggregate_results_and_markers(self) -> None:
        success, failure, interrupted = (
            StatusState.SUCCESS,
            StatusState.FAILURE,
            StatusState.INTERRUPTED,
        )
        markers = {
            success: SUCCESS_MARKER,
            failure: FAILURE_MARKER,
            interrupted: INTERRUPTED_MARKER,
        }
        for first, second, all_result, any_result in (
            (success, success, success, success),
            (success, failure, failure, success),
            (success, interrupted, interrupted, success),
            (failure, interrupted, failure, failure),
            (failure, failure, failure, failure),
            (interrupted, interrupted, interrupted, interrupted),
        ):
            for cls, result in ((GroupAll, all_result), (GroupAny, any_result)):
                with self.subTest(group=cls.__name__, first=first, second=second):
                    group = cls("Tasks", show_elapsed=False)
                    group.add(ExternalStatefulWidget(["One"], first))
                    group.add(ExternalStatefulWidget(["Two"], second))
                    group.finish()
                    self.assertIs(group.state, result)
                    self.assertEqual(
                        group.view(80, DEFAULT_STYLE)[0], f"{markers[result]} Tasks"
                    )

    def test_group_finish_from_children_ignores_stateless_widgets(self) -> None:
        group = GroupAll("Tasks", show_elapsed=False)
        group.add(Text("Info", show_elapsed=False))
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_success()
        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_finish_from_children_ignores_incidental_state_attribute(
        self,
    ) -> None:
        group = GroupAll("Tasks", show_elapsed=False)
        group.add(IncidentalStateWidget(["Info"]))
        child = group.add(Status("Task", show_elapsed=False))

        child.finish_as_success()
        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_finish_from_children_uses_structural_status_state(self) -> None:
        group = GroupAll("Tasks", show_elapsed=False)
        group.add(ExternalStatefulWidget(["External"], StatusState.SUCCESS))

        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)

    def test_unreadable_state_cannot_turn_a_partial_result_into_success(self) -> None:
        class Check(SpyWidget):
            reads = 0

            @property
            def state(self) -> StatusState:
                self.reads += 1
                if self.reads == 1:
                    raise AttributeError("result unavailable")
                return StatusState.FAILURE

        group = GroupAll("Tests").start()
        group.add(Status("Passed")).finish_as_success()
        child = group.add(Check(["Waiting for result"]))
        with self.assertRaisesRegex(AttributeError, "result unavailable"):
            group.finish()
        self.assertEqual(child.reads, 1)
        self.assertIs(group.state, StatusState.RUNNING)

        group.finish()
        self.assertIs(group.state, StatusState.FAILURE)

    def test_zero_line_stateful_child_participates_in_group_policy(self) -> None:
        group = GroupAll("Tasks", show_elapsed=False)
        group.add(ExternalStatefulWidget([], StatusState.SUCCESS))

        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Tasks"])

    def test_slot_does_not_change_the_aggregate_outcome(self) -> None:
        for cls, direct, wrapped in (
            (GroupAll, StatusState.SUCCESS, StatusState.FAILURE),
            (GroupAny, StatusState.FAILURE, StatusState.SUCCESS),
        ):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks")
                group.add(ExternalStatefulWidget(["One"], direct))
                slot = group.add(Slot())
                slot.set(Slot()).set(ExternalStatefulWidget(["Two"], wrapped))
                group.finish()
                self.assertIs(group.state, wrapped)

    def test_aggregate_uses_only_the_current_slot_occupant(self) -> None:
        group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL).start()
        slot = group.add(Slot())
        slot.set(Status("Previous")).finish_as_failure()
        current = slot.set(EtaSpyWidget(["Current"], 7))
        self.assertEqual(group.eta_seconds(), 7)
        with self.assertRaisesRegex(RuntimeError, "running child"):
            group.finish()
        slot.clear()
        self.assertIsNone(group.eta_seconds())
        with self.assertRaisesRegex(RuntimeError, "no stateful"):
            group.finish()
        slot.set(current)
        current.set_state(StatusState.SUCCESS)
        group.finish()
        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_uses_one_slot_snapshot_for_eta_and_rendering(self) -> None:
        group = GroupAny(
            "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
        ).start()
        slot = group.add(Slot())
        old = slot.set(ReentrantEtaWidget(["Old"], 4, state=StatusState.RUNNING))
        old.set_on_eta(lambda: slot.set(EtaSpyWidget(["New"], 7)))

        first = group.view(30, DEFAULT_STYLE)
        self.assertTrue(first[0].endswith("(ETA 00:00:04)"))
        self.assertEqual(first[1:], ["╰ Old"])
        second = group.view(30, DEFAULT_STYLE)
        self.assertTrue(second[0].endswith("(ETA 00:00:07)"))
        self.assertEqual(second[1:], ["╰ New"])

    def test_nested_estimates_and_rows_share_the_same_slot_occupant(self) -> None:
        outer = GroupAll("Outer", eta_mode=GroupEtaMode.PARALLEL).start()
        inner = outer.add(
            GroupAny("Inner", eta_mode=GroupEtaMode.NEXT_COMPLETION)
        ).start()
        slot = inner.add(Slot())
        old = slot.set(ReentrantEtaWidget(["Old"], 4, state=StatusState.RUNNING))
        new = EtaSpyWidget(["New"], 7)
        old.set_on_eta(lambda: slot.set(new))

        for value, name in ((4, "Old"), (7, "New")):
            parent, child, row = outer.view(70, DEFAULT_STYLE)
            for header in (parent, child):
                self.assertTrue(header.endswith(f"(ETA 00:00:0{value})"))
            self.assertEqual(row, f"  ╰ {name}")
        self.assertEqual((old.eta_calls, new.eta_calls), (1, 1))

    def test_nested_groups_read_each_eta_once_per_occurrence_and_frame(self) -> None:
        root = GroupAll(eta_mode=GroupEtaMode.PARALLEL).start()
        group = root
        counters = []
        for _ in range(8):
            counters.append(group.add(EtaSpyWidget([], 4)))
            group = group.add(GroupAll(eta_mode=GroupEtaMode.PARALLEL)).start()
        twice = group.add(EtaSpyWidget(["Twice"], 6))
        group.add(twice)
        for frame in (1, 2):
            rows = root.view(80, DEFAULT_STYLE)
            self.assertEqual([child.eta_calls for child in counters], [frame] * 8)
            self.assertEqual(twice.eta_calls, 2 * frame)
            self.assertEqual(sum("Twice" in row for row in rows), 2)

    def test_nested_group_preserves_custom_view_and_estimate(self) -> None:
        class CustomGroup(GroupAll):
            def eta_seconds(self) -> float:
                return 42

            def view(
                self, columns: int, style: Style, *, animation_step: int | None = None
            ) -> list[str]:
                return [f"{columns}/{animation_step}"]

        root = GroupAll(eta_mode=GroupEtaMode.PARALLEL).start()
        root.add(CustomGroup()).start()
        header, child = root.view(50, DEFAULT_STYLE, animation_step=5)
        self.assertTrue(header.endswith("(ETA 00:00:42)"))
        self.assertEqual(child, "╰ 48/5")

    def test_zero_line_stateful_child_participates_in_group_eta(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        child = group.add(EtaSpyWidget([], 7))

        self.assertEqual(group.eta_seconds(), 7)
        child.set_state(StatusState.SUCCESS)
        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertIsNone(group.eta_seconds())
        self.assertEqual(group.view(30, DEFAULT_STYLE), [f"{SUCCESS_MARKER} Tasks"])

    def test_group_finish_from_children_requires_a_stateful_child(self) -> None:
        group = GroupAll("Tasks", show_elapsed=False)
        group.add(Text("Info", show_elapsed=False))

        with self.assertRaises(RuntimeError):
            group.finish()

    def test_group_finish_from_children_rejects_running_stateful_children(self) -> None:
        group = GroupAll("Tasks", show_elapsed=False).start()
        group.add(Status("Task", show_elapsed=False)).start()

        with self.assertRaises(RuntimeError):
            group.finish()

        self.assertIs(group.state, StatusState.RUNNING)

    def test_group_eta_is_opt_in(self) -> None:
        for cls in (GroupAll, GroupAny):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks", show_elapsed=False).start()
                child = group.add(EtaSpyWidget(["Known"], 4))
                self.assertIsNone(group.eta_seconds())
                self.assertEqual(group.view(30, DEFAULT_STYLE)[0], "⠋ Tasks")
                child.set_state(StatusState.SUCCESS)
                group.finish()
                self.assertEqual(child.eta_calls, 0)

    def test_groups_reject_non_enum_eta_mode(self) -> None:
        eta_mode: Any = "parallel"
        for cls in (GroupAll, GroupAny):
            with self.subTest(group=cls.__name__), self.assertRaises(TypeError):
                cls("Tasks", eta_mode=eta_mode)

    def test_group_all_parallel_eta_uses_slowest_child(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Slow"], 10))
        group.add(EtaSpyWidget(["Fast"], 4))

        self.assertEqual(group.eta_seconds(), 10)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:10)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_uses_structural_eta_seconds(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["External"], 6))

        self.assertEqual(group.eta_seconds(), 6)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:06)"))
        self.assertEqual(len(line), 30)

    def test_group_eta_suffix_is_atomic_when_space_is_tight(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Known"], 10))

        suffix = " (ETA 00:00:10)"
        width = cell_width(suffix)
        self.assertEqual(group.view(width - 1, DEFAULT_STYLE)[0], "…")
        self.assertEqual(group.view(width, DEFAULT_STYLE)[0], suffix)

    def test_group_all_none_eta_mode_omits_aggregate_eta(self) -> None:
        group = GroupAll(
            "Tasks", eta_mode=GroupEtaMode.NONE, show_elapsed=False
        ).start()
        group.add(EtaSpyWidget(["First"], 10))
        group.add(EtaSpyWidget(["Second"], 4))

        self.assertIsNone(group.eta_seconds())
        self.assertEqual(group.view(30, DEFAULT_STYLE)[0], "⠋ Tasks")

    def test_group_all_parallel_eta_ignores_unknown_child_eta(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Known"], 10))
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertEqual(group.eta_seconds(), 10)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:10)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_ignores_finished_children(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Done"], 99, state=StatusState.SUCCESS))
        group.add(EtaSpyWidget(["Running"], 4))

        self.assertEqual(group.eta_seconds(), 4)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:04)"))
        self.assertEqual(len(line), 30)

    def test_group_all_parallel_eta_is_unknown_without_known_child_eta(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertIsNone(group.eta_seconds())
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA --:--:--)"))
        self.assertEqual(len(line), 30)

    def test_group_reads_each_child_state_once_when_eta_is_unknown(self) -> None:
        class CountingChild(EtaSpyWidget):
            reads = 0

            @property
            def state(self) -> StatusState:
                self.reads += 1
                return super().state

        for group in (
            GroupAll(eta_mode=GroupEtaMode.PARALLEL).start(),
            GroupAny(eta_mode=GroupEtaMode.PARALLEL).start(),
        ):
            with self.subTest(group=type(group).__name__):
                child = group.add(CountingChild([], None))
                self.assertIsNone(group.eta_seconds())
                self.assertEqual(child.reads, 1)
                self.assertEqual(child.eta_calls, 1)

    def test_group_eta_renders_after_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL).start()
            group.add(EtaSpyWidget(["Known"], 10))

            line = group.view(45, DEFAULT_STYLE)[0]

        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("00:00:05 (ETA 00:00:10)"))
        self.assertEqual(len(line), 45)

    def test_group_finish_keeps_elapsed_time_and_removes_eta(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 5]):
            group = GroupAll("Tasks", eta_mode=GroupEtaMode.PARALLEL).start()
            child = group.add(EtaSpyWidget(["Known"], 10))
            running = group.view(45, DEFAULT_STYLE)[0]
            self.assertTrue(running.endswith("00:00:05 (ETA 00:00:10)"))
            child.set_state(StatusState.SUCCESS)
            group.finish()
            line = group.view(45, DEFAULT_STYLE)[0]

        self.assertEqual(
            line, running.replace("⠋", SUCCESS_MARKER).removesuffix(" (ETA 00:00:10)")
        )
        self.assertIsNone(group.eta_seconds())
        self.assertEqual(child.eta_calls, 1)

    def test_group_finish_never_calls_terminal_eta_providers(self) -> None:
        for cls in (GroupAll, GroupAny):
            for state in (
                StatusState.SUCCESS,
                StatusState.FAILURE,
                StatusState.INTERRUPTED,
            ):
                for value in (None, 0, 5, -1):
                    with self.subTest(group=cls.__name__, state=state, eta=value):
                        group = cls(
                            "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
                        )
                        child = group.add(EtaSpyWidget(["Task"], value, state=state))
                        group.finish()
                        self.assertIs(group.state, state)
                        self.assertIsNone(group.eta_seconds())
                        self.assertNotIn("ETA", group.view(30, DEFAULT_STYLE)[0])
                        self.assertEqual(child.eta_calls, 0)

    def test_group_with_invalid_live_eta_can_still_finish(self) -> None:
        group = GroupAny("Tasks", eta_mode=GroupEtaMode.PARALLEL).start()
        child = group.add(EtaSpyWidget(["Task"], -1))
        with self.assertRaises(ValueError):
            group.eta_seconds()
        with self.assertRaisesRegex(RuntimeError, "running child"):
            group.finish()
        child.set_state(StatusState.FAILURE)
        group.finish()
        self.assertIs(group.state, StatusState.FAILURE)
        self.assertIsNone(group.eta_seconds())
        self.assertEqual(child.eta_calls, 1)

    def test_nested_groups_stop_estimating_finished_work(self) -> None:
        outer = GroupAll("Outer", eta_mode=GroupEtaMode.PARALLEL).start()
        inner = outer.add(GroupAny("Inner", eta_mode=GroupEtaMode.PARALLEL)).start()
        fast = inner.add(EtaSpyWidget(["Fast"], 6))
        slow = inner.add(EtaSpyWidget(["Slow"], 10))
        other = outer.add(EtaSpyWidget(["Other"], 3))

        self.assertEqual(outer.eta_seconds(), 10)
        fast.set_state(StatusState.SUCCESS)
        slow.set_state(StatusState.INTERRUPTED)
        inner.finish()
        self.assertEqual(outer.eta_seconds(), 3)
        other.set_state(StatusState.SUCCESS)
        outer.finish()
        self.assertIsNone(outer.eta_seconds())
        self.assertIs(outer.state, StatusState.SUCCESS)
        self.assertEqual((fast.eta_calls, slow.eta_calls, other.eta_calls), (1, 1, 2))

    def test_failure_does_not_bring_back_a_previous_estimate(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll(
                "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
            ).start()
            task = group.add(Progress(label="Files", total=10)).start()
            task.advance(4)
            clock.return_value = 8
            self.assertEqual(group.eta_seconds(), 12)
            task.finish_as_failure()
            self.assertEqual(group.eta_seconds(), 0)
            group.finish()
            self.assertIsNone(group.eta_seconds())
            self.assertNotIn("ETA", "".join(group.view(60, DEFAULT_STYLE)))

    def test_group_eta_is_zero_when_no_stateful_children_are_running(self) -> None:
        group = GroupAll(
            "Tasks",
            eta_mode=GroupEtaMode.PARALLEL,
            show_elapsed=False,
        ).start()
        group.add(EtaSpyWidget(["Done"], 10, state=StatusState.SUCCESS))

        self.assertEqual(group.eta_seconds(), 0)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:00)"))
        self.assertEqual(len(line), 30)

    def test_group_all_finish_uses_all_success_policy(self) -> None:
        group = GroupAll("Tasks", eta_mode=GroupEtaMode.NONE, show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_success()
        second.finish_as_failure()
        group.finish()

        self.assertIs(group.state, StatusState.FAILURE)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{FAILURE_MARKER} Tasks")

    def test_next_completion_uses_fastest_known_child(self) -> None:
        group = GroupAny(
            "Tasks", eta_mode=GroupEtaMode.NEXT_COMPLETION, show_elapsed=False
        ).start()
        group.add(EtaSpyWidget(["Slow"], 10))
        group.add(EtaSpyWidget(["Fast"], 4))
        group.add(EtaSpyWidget(["Unknown"], None))

        self.assertEqual(group.eta_seconds(), 4)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:00:04)"))
        self.assertEqual(len(line), 30)

    def test_group_any_eta_ignores_finished_children(self) -> None:
        group = GroupAny(
            "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
        ).start()
        group.add(EtaSpyWidget(["Failed"], 1, state=StatusState.FAILURE))
        group.add(EtaSpyWidget(["Running"], 100))

        self.assertEqual(group.eta_seconds(), 100)
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA 00:01:40)"))
        self.assertEqual(len(line), 30)

    def test_group_any_eta_is_unknown_without_known_eta_children(self) -> None:
        group = GroupAny(
            "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
        ).start()
        group.add(EtaSpyWidget(["Unknown"], None))
        group.add(Text("Info", show_elapsed=False))

        self.assertIsNone(group.eta_seconds())
        line = group.view(30, DEFAULT_STYLE)[0]
        self.assertTrue(line.startswith("⠋ Tasks"))
        self.assertTrue(line.endswith("(ETA --:--:--)"))
        self.assertEqual(len(line), 30)

    def test_group_eta_ignores_non_callable_eta_seconds_attribute(self) -> None:
        group = GroupAny("Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False)
        group.add(NonCallableEtaWidget(["Info"]))

        self.assertIsNone(group.eta_seconds())

    def test_group_eta_rejects_invalid_eta_seconds_return_value(self) -> None:
        group = GroupAny(
            "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
        ).start()
        group.add(InvalidEtaWidget(["Info"]))

        with self.assertRaises(TypeError):
            group.eta_seconds()

    def test_unreadable_eta_provider_is_not_an_absent_provider(self) -> None:
        class Download(SpyWidget):
            state = StatusState.RUNNING

            @property
            def eta_seconds(self) -> Callable[[], int]:
                raise AttributeError("estimator unavailable")

        group = GroupAny("Mirrors", eta_mode=GroupEtaMode.PARALLEL).start()
        group.add(EtaSpyWidget([], 3))
        group.add(Download([]))
        with self.assertRaisesRegex(AttributeError, "estimator unavailable"):
            group.eta_seconds()
        with self.assertRaisesRegex(AttributeError, "estimator unavailable"):
            group.view(60, DEFAULT_STYLE)

    def test_group_eta_rejects_invalid_numeric_values(self) -> None:
        for eta_seconds in (-1.0, float("nan"), float("inf"), float("-inf")):
            with self.subTest(eta_seconds=eta_seconds):
                group = GroupAny(
                    "Tasks", eta_mode=GroupEtaMode.PARALLEL, show_elapsed=False
                ).start()
                group.add(EtaSpyWidget(["Task"], eta_seconds))

                with self.assertRaises(ValueError):
                    group.eta_seconds()

    def test_group_finish_rejects_reentrant_group_operations(self) -> None:
        operations: tuple[
            tuple[str, Callable[[GroupAny], object]],
            ...,
        ] = (
            (
                "add",
                lambda group: group.add(Status("Late", show_elapsed=False)),
            ),
            ("start", lambda group: group.start()),
            ("update", lambda group: group.update("Changed")),
            ("view", lambda group: group.view(80, DEFAULT_STYLE)),
            ("eta_seconds", lambda group: group.eta_seconds()),
            ("finish", lambda group: group.finish()),
        )

        for name, operation in operations:
            with self.subTest(operation=name):
                group = GroupAny("Tasks", show_elapsed=False).start()
                child = group.add(
                    ReentrantStateWidget(
                        ["Task"],
                        5,
                        state=StatusState.SUCCESS,
                    )
                )
                child.set_on_state(
                    lambda group=group, operation=operation: operation(group)
                )

                with self.assertRaisesRegex(
                    RuntimeError,
                    "group finish is in progress",
                ):
                    group.finish()

                self.assertIs(group.state, StatusState.RUNNING)
                lines = group.view(80, DEFAULT_STYLE)
                self.assertTrue(lines[0].startswith("⠋ Tasks"))
                self.assertEqual(lines[1:], ["╰ Task"])

                group.finish()

                self.assertIs(group.state, StatusState.SUCCESS)
                self.assertIsNone(group.eta_seconds())

    def test_nested_finish_rejected_before_observing_more_children(self) -> None:
        for cls in (GroupAll, GroupAny):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks").start()
                child = group.add(
                    ReentrantStateWidget(["Task"], 5, state=StatusState.SUCCESS)
                )
                child.set_on_state(group.finish)
                with self.assertRaisesRegex(
                    RuntimeError, "group finish is in progress"
                ):
                    group.finish()
                self.assertIs(group.state, StatusState.RUNNING)
                group.finish()
                self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_state_remains_readable_during_finish(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False).start()
        child = group.add(
            ReentrantStateWidget(
                ["Task"],
                5,
                state=StatusState.SUCCESS,
            )
        )
        observed_states: list[StatusState] = []
        child.set_on_state(lambda: observed_states.append(group.state))

        group.finish()

        self.assertEqual(observed_states, [StatusState.RUNNING])
        self.assertIs(group.state, StatusState.SUCCESS)

    def test_group_any_finish_uses_any_success_policy(self) -> None:
        group = GroupAny("Tasks", show_elapsed=False)
        first = group.add(Status("Task 1", show_elapsed=False))
        second = group.add(Status("Task 2", show_elapsed=False))

        first.finish_as_failure()
        second.finish_as_success()
        group.finish()

        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(group.view(80, DEFAULT_STYLE)[0], f"{SUCCESS_MARKER} Tasks")

    def test_group_any_finish_rejects_running_children_even_after_success(
        self,
    ) -> None:
        group = GroupAny("Tasks", show_elapsed=False).start()
        first = group.add(Status("Task 1", show_elapsed=False)).start()
        group.add(Status("Task 2", show_elapsed=False)).start()

        first.finish_as_success()

        with self.assertRaises(RuntimeError):
            group.finish()

        self.assertIs(group.state, StatusState.RUNNING)


class ProgressTests(TestCase):
    def test_updating_the_label_preserves_the_measurement_and_group(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
            bar = group.add(
                Progress(label="First", total=3, current=1, unit="jobs", show_rate=True)
            ).start()
            clock.return_value = 10
            bar.update(2, label=Segment("Second", prefix="\033[32m"))
            line = group.view(80, ASCIIStyle(), animation_step=0)[1]
            self.assertIn("\033[32mSecond\033[0m", line)
            self.assertIn("2/3 jobs", line)
            self.assertTrue(line.endswith("0.1 jobs/s 00:00:10 (ETA 00:00:10)"))
            self.assertEqual(group.eta_seconds(), 10)
            bar.update(3)
            self.assertIn("Second", bar.view(80, DEFAULT_STYLE)[0])
            bar.update(3, label="")
            self.assertTrue(bar.view(80, ASCIIStyle())[0].startswith("#"))
            bar.finish_as_success()
            group.finish()
            self.assertIs(group.state, StatusState.SUCCESS)

    def test_dynamic_label_leaves_the_count_visible_in_a_tree(self) -> None:
        group = Group("Checks", show_elapsed=False)
        bar = group.add(
            Progress(
                label="Run offline · lean --version",
                total=2,
                show_eta=False,
                show_elapsed=False,
            )
        )
        bar.update(1, label="Run offline · lake --version")
        for style in (ASCIIStyle(), DEFAULT_STYLE, DarkStyle(), LightStyle()):
            for width in range(21, 39):
                line = group.view(width, style, animation_step=0)[1]
                self.assertEqual(cell_width(line), width)
                self.assertTrue(line.endswith(" 1/2"), line)
                if width >= 32:
                    self.assertIn("Run offline · lake", line)
                if width == 38:
                    self.assertIn("lake --version", line)

    def test_rejected_updates_leave_both_count_and_label_alone(self) -> None:
        bar = Progress(label="Initial", total=2, show_elapsed=False, show_eta=False)
        with self.assertRaises(ValueError):
            bar.update(3, label="Too far")
        with self.assertRaises(ValueError):
            bar.update(1, label="\033[31mInvalid")
        self.assertIn("Initial", bar.view(30, ASCIIStyle())[0])
        self.assertEqual(bar.current, 0)

        class FinishingLabel:
            def __str__(self) -> str:
                bar.finish_as_success()
                return "Changed"

        with self.assertRaises(RuntimeError):
            bar.update(1, label=FinishingLabel())
        with self.assertRaises(RuntimeError):
            bar.update(1, label="Late")
        self.assertIn("Initial", bar.view(30, ASCIIStyle())[0])
        self.assertEqual(bar.current, 0)

    def test_rate_survives_discovering_the_total_of_a_resumed_transfer(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            bar = Progress(
                label="Copy",
                total=None,
                unit="MiB",
                current=40,
                show_rate=True,
                show_percent=True,
            ).start()
            clock.return_value = 10
            bar.advance(10)
            row = bar.view(78, ASCIIStyle())[0]
            self.assertIn("Copy 50 MiB", row)
            self.assertTrue(row.endswith("1.0 MiB/s 00:00:10"))
            self.assertNotIn("ETA", row)
            self.assertNotIn("%", row)
            self.assertEqual(bar.view(2, ASCIIStyle()), ["50"])
            self.assertEqual(bar.view(1, ASCIIStyle()), ["~"])
            self.assertTrue(bar.view(25, ASCIIStyle())[0].endswith("00:00:10"))
            self.assertNotIn("/s", bar.view(25, ASCIIStyle())[0])
            bar.set_total(100)
            self.assertTrue(
                bar.view(78, ASCIIStyle())[0].endswith(
                    "50/100 MiB  50%    1.0 MiB/s 00:00:10 (ETA 00:00:50)"
                )
            )

    def test_unrepresentable_estimates_do_not_stop_rendering(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            bar = Progress(total=10**400, show_rate=True).start()
            bar.advance()
            clock.return_value = 1
            self.assertIsNone(bar.eta_seconds())
            bar.update(10**399)
            self.assertIsNone(bar.eta_seconds())
            self.assertLessEqual(cell_width(bar.view(80, DarkStyle())[0]), 80)
            bar.update(10**400)
            self.assertEqual(bar.eta_seconds(), 0)

    def test_rate_uses_session_work_and_freezes_at_finish(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            bar = Progress(total=100, current=40, unit="MiB", show_rate=True).start()
            self.assertIn("--.- MiB/s", bar.view(72, DEFAULT_STYLE)[0])
            bar.advance(10)
            clock.return_value = 10
            row = bar.view(72, DEFAULT_STYLE)[0]
            self.assertIn("1.0 MiB/s 00:00:10 (ETA 00:00:50)", row)
            bar.finish_as_interrupted()
            clock.return_value = 90
            self.assertTrue(
                bar.view(72, DEFAULT_STYLE)[0].endswith("1.0 MiB/s 00:00:10")
            )

    def test_rate_shares_columns_and_disappears_before_timers(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = Group().start()
            measured = group.add(Progress(label="A", total=20, show_rate=True)).start()
            plain = group.add(Progress(label="B", total=20)).start()
            measured.advance()
            plain.advance()
            clock.return_value = 60
            left, right = group.view(65, ASCII_STYLE)[1:]
            self.assertIn("<0.1/s", left)
            self.assertNotIn("/s", right)
            self.assertEqual(left.index("]"), right.index("]"))
            self.assertEqual(left.index("00:01:00"), right.index("00:01:00"))
            narrow = [
                "├ ⠋ A [>]  1/20 00:01:00 (ETA 00:19:00)",
                "╰ ⠋ B [>]  1/20 00:01:00 (ETA 00:19:00)",
            ]
            self.assertEqual(
                group.view(cell_width(narrow[0]), ASCII_STYLE, animation_step=0)[1:],
                narrow,
            )
            for width in range(90):
                self.assertLessEqual(
                    cell_width(measured.view(width, DarkStyle())[0]), width
                )

    def test_deferred_total_preserves_count_timer_and_group_estimate(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll("Work", eta_mode=GroupEtaMode.PARALLEL).start()
            bar = group.add(
                Progress(total=None, unit="files", show_percent=True)
            ).start()
            bar.advance(12)
            clock.return_value = 6
            self.assertIsNone(bar.total)
            self.assertIsNone(group.eta_seconds())
            self.assertEqual(bar.view(20, DEFAULT_STYLE), ["12 files    00:00:06"])
            bar.set_total(36)
            self.assertEqual(bar.current, 12)
            self.assertEqual(bar.total, 36)
            self.assertEqual(group.eta_seconds(), 12)
            self.assertIn(
                "12/36 files  33% 00:00:06 (ETA 00:00:12)",
                bar.view(70, DEFAULT_STYLE)[0],
            )

    def test_deferred_total_is_validated_before_the_transition(self) -> None:
        bar = Progress(total=None, current=7).start()
        bar.update(12)
        for invalid in (0, -1, 11):
            with self.assertRaises(ValueError):
                bar.set_total(invalid)
        with self.assertRaises(TypeError):
            bar.set_total(True)
        self.assertIsNone(bar.total)
        bar.set_total(12)
        self.assertEqual(bar.eta_seconds(), 0)
        with self.assertRaises(ValueError):
            bar.advance()
        with self.assertRaises(RuntimeError):
            bar.set_total(15)

    def test_unknown_total_does_not_change_other_bar_widths(self) -> None:
        group = Group()
        first = group.add(
            Progress(label="A", total=50, show_elapsed=False, show_eta=False)
        )
        width = 32
        line = first.view(width - 2, ASCII_STYLE, animation_step=0)[0]
        count = group.add(
            Progress(label="界" * 30, total=None, unit="inputs", current=1000)
        )
        self.assertTrue(
            group.view(width, ASCII_STYLE, animation_step=0)[1].endswith(line)
        )
        for columns in range(75):
            self.assertLessEqual(
                cell_width(count.view(columns, DarkStyle())[0]), columns
            )
        count.finish_as_success()
        with self.assertRaises(RuntimeError):
            count.set_total(1000)

    def test_resumed_progress_uses_only_work_measured_since_construction(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll("Downloads", eta_mode=GroupEtaMode.PARALLEL).start()
            bar = group.add(Progress(total=100, current=40)).start()
            clock.return_value = 10
            self.assertIsNone(bar.eta_seconds())
            self.assertIsNone(group.eta_seconds())
            self.assertIn("--:--:--", bar.view(60, DEFAULT_STYLE)[0])

            bar.advance(10)
            self.assertEqual(bar.eta_seconds(), 50)
            self.assertEqual(group.eta_seconds(), 50)
            for line in group.view(72, DEFAULT_STYLE):
                self.assertIn("00:00:50", line)

            clock.return_value = 60
            bar.update(100)
            self.assertEqual(bar.eta_seconds(), 0)
            bar.finish_as_success()
            self.assertIsNone(bar.eta_seconds())

    def test_eta_is_unknown_until_net_progress_is_positive(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            bar = Progress(total=100, current=40).start()
            bar.advance()
            self.assertIsNone(bar.eta_seconds())
            clock.return_value = 10
            for current in (35, 40):
                bar.update(current)
                self.assertIsNone(bar.eta_seconds())
            bar.update(60)
            self.assertEqual(bar.eta_seconds(), 20)

    def test_builtin_styles_use_the_same_eta_label(self) -> None:
        for style in (DEFAULT_STYLE, DarkStyle(), LightStyle(), ASCIIStyle()):
            with self.subTest(style=type(style).__name__):
                self.assertEqual(style.eta.symbol.render(), "ETA")

    def test_progress_does_not_inherit_status_text_api(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        )

        self.assertNotIsInstance(progress, Status)
        self.assertFalse(hasattr(progress, "text"))

    def test_progress_uses_explicit_animation_step_without_consuming_fallback(
        self,
    ) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=10,
        ).start()

        self.assertTrue(
            progress.view(30, DEFAULT_STYLE, animation_step=3)[0].startswith(
                "⠸ Download"
            )
        )
        self.assertTrue(progress.view(30, DEFAULT_STYLE)[0].startswith("⠋ Download"))

    def test_progress_can_hide_marker_in_every_state(self) -> None:
        cases = (
            (None, StatusState.PENDING),
            (None, StatusState.RUNNING),
            ("finish_as_success", StatusState.SUCCESS),
            ("finish_as_failure", StatusState.FAILURE),
            ("finish_as_interrupted", StatusState.INTERRUPTED),
        )

        for finish_name, expected_state in cases:
            with self.subTest(state=expected_state):
                progress = Progress(
                    label="Task",
                    total=10,
                    current=4,
                    show_marker=False,
                    show_eta=False,
                    show_elapsed=False,
                )
                if expected_state is not StatusState.PENDING:
                    progress.start()
                if finish_name is not None:
                    getattr(progress, finish_name)()

                expected = "Task [#>---]  4/10"
                self.assertIs(progress.state, expected_state)
                self.assertEqual(
                    progress.view(visible_columns(expected), ASCII_STYLE),
                    [expected],
                )

    def test_hidden_progress_marker_preserves_unlabelled_layout(self) -> None:
        visible = Progress(
            total=10,
            current=4,
            show_eta=False,
            show_elapsed=False,
        )
        hidden = Progress(
            total=10,
            current=4,
            show_marker=False,
            show_eta=False,
            show_elapsed=False,
        )

        self.assertEqual(
            hidden.view(20, ASCII_STYLE),
            visible.view(20, ASCII_STYLE),
        )

    def test_hidden_progress_marker_preserves_formatted_content_and_suffixes(
        self,
    ) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(
                label=Segment("Task", prefix="\033[31m"),
                total=10,
                unit=Segment("steps", prefix="\033[34m"),
                show_marker=False,
                show_percent=True,
            ).start()
            progress.advance(4)
            expected = (
                "\033[31mTask\033[0m [#>---]  4/10 "
                "\033[34msteps\033[0m  40% 00:00:05 (ETA 00:00:08)"
            )

            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_hidden_progress_marker_is_not_reserved_when_layout_is_narrow(
        self,
    ) -> None:
        style = Style(
            progress=ASCII_PROGRESS,
            status=StatusStyle(
                pending=Segment("待"),
                running=(Segment("界"),),
                success=Segment("好"),
                failure=Segment("悪"),
                interrupted=Segment("止"),
            ),
        )
        progress = Progress(
            label=Segment("Download", prefix="\033[31m"),
            total=10,
            current=4,
            show_marker=False,
            show_eta=False,
            show_elapsed=False,
        ).start()

        self.assertEqual(
            progress.view(3, style),
            ["\033[31mDo\033[0m…"],
        )

    def test_total_must_be_positive_integer(self) -> None:
        invalid_totals: list[Any] = [True, 1.5, "10"]

        for total in invalid_totals:
            with self.subTest(total=total):
                with self.assertRaises(TypeError):
                    Progress(show_elapsed=False, show_eta=False, total=total)

        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=0)

    def test_initial_current_must_be_in_range(self) -> None:
        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=10, current=-1)
        with self.assertRaises(ValueError):
            Progress(show_elapsed=False, show_eta=False, total=10, current=11)

    def test_integer_update_sets_absolute_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        ).start()

        progress.update(30)

        self.assertEqual(progress.current, 30)
        expected = "⠋ Download [##>-------]  30/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_advance_increments_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(2)
        progress.advance(3)

        expected = "[##>--]  5/10"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_finish_linearizes_before_concurrent_advance(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        probe = LockProbe(progress._lock)

        with (
            patch.object(progress, "_lock", probe),
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=HOLDER_PREFIX
            ) as holder_pool,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=WAITER_PREFIX
            ) as waiter_pool,
        ):
            finish = holder_pool.submit(progress.finish_as_success)
            probe.observe_holder(finish)
            try:
                holder_signal = probe.next_holder_signal()
                advance = waiter_pool.submit(progress.advance)
                probe.observe_waiter(advance)
                waiter_signal = probe.next_waiter_signal()
            finally:
                probe.release_holder.set()

        finish_result = future_outcome(finish)
        advance_error = future_outcome(advance)
        waiter_acquired = (
            probe.next_waiter_signal() if waiter_signal == ATTEMPTED else waiter_signal
        )

        self.assertEqual(holder_signal, ACQUIRED)
        self.assertEqual(waiter_signal, ATTEMPTED)
        self.assertEqual(waiter_acquired, ACQUIRED)
        self.assertIsNone(finish_result)
        self.assertIsInstance(advance_error, RuntimeError)
        self.assertEqual(progress.current, 0)
        self.assertIs(progress.state, StatusState.SUCCESS)

    def test_view_linearizes_between_two_advances(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        probe = LockProbe(progress._lock)

        with (
            patch.object(progress, "_lock", probe),
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=HOLDER_PREFIX
            ) as holder_pool,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=WAITER_PREFIX
            ) as waiter_pool,
        ):
            first_advance = holder_pool.submit(progress.advance)
            probe.observe_holder(first_advance)
            try:
                holder_signal = probe.next_holder_signal()
                view = waiter_pool.submit(progress.view, 20, ASCII_STYLE)
                probe.observe_waiter(view)
                waiter_signal = probe.next_waiter_signal()
            finally:
                probe.release_holder.set()

        first_result = future_outcome(first_advance)
        intermediate_view = future_outcome(view)
        waiter_acquired = (
            probe.next_waiter_signal() if waiter_signal == ATTEMPTED else waiter_signal
        )
        second_result = progress.advance()

        self.assertEqual(holder_signal, ACQUIRED)
        self.assertEqual(waiter_signal, ATTEMPTED)
        self.assertEqual(waiter_acquired, ACQUIRED)
        self.assertIsNone(first_result)
        self.assertIsNone(second_result)
        self.assertEqual(intermediate_view, ["[#>----------]  1/10"])
        self.assertEqual(progress.current, 2)

    def test_update_rejects_non_integer_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        current: Any = "2"

        with self.assertRaises(TypeError):
            progress.update(current)

    def test_update_rejects_bool_progress(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(TypeError):
            progress.update(True)

    def test_update_rejects_progress_outside_total_range(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(ValueError):
            progress.update(-1)
        with self.assertRaises(ValueError):
            progress.update(11)
        self.assertEqual(progress.current, 0)

    def test_advance_rejects_non_integer_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)
        amount: Any = 1.5

        with self.assertRaises(TypeError):
            progress.advance(amount)

    def test_advance_rejects_bool_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(TypeError):
            progress.advance(False)

    def test_advance_rejects_negative_amount(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        with self.assertRaises(ValueError):
            progress.advance(-1)
        self.assertEqual(progress.current, 0)

    def test_advance_rejects_amount_that_would_exceed_total(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(9)

        with self.assertRaises(ValueError):
            progress.advance(2)
        self.assertEqual(progress.current, 9)

    def test_progress_uses_available_columns_when_width_is_not_fixed(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        ).start()

        progress.update(50)

        self.assertEqual(
            progress.view(30, ASCII_STYLE), ["⠋ Download [####>----]  50/100"]
        )

    def test_label_segment_allows_formatted_label_to_fit(self) -> None:
        label = Segment("Download", prefix="\033[36m", suffix="\033[0m")
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label=label,
            total=100,
        ).start()

        progress.update(50)

        self.assertEqual(
            progress.view(30, ASCII_STYLE),
            ["⠋ \033[36mDownload\033[0m [####>----]  50/100"],
        )

    def test_unit_segment_allows_formatted_unit_to_fit(self) -> None:
        unit = Segment("bytes", prefix="\033[2m", suffix="\033[0m")
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit=unit,
        )

        progress.update(7)

        expected = "[>---------]   7/100 \033[2mbytes\033[0m"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_contains_open_label_and_unit_formats(self) -> None:
        progress = Progress(
            label=Segment("Download", prefix="\033[31m"),
            unit=Segment("bytes", prefix="\033[34m"),
            total=10,
            current=5,
            show_percent=True,
            show_eta=False,
            show_elapsed=False,
        )

        rendered = progress.view(80, ASCII_STYLE)[0]

        self.assertIn("\033[31mDownload\033[0m [", rendered)
        self.assertIn("\033[34mbytes\033[0m  50%", rendered)

    def test_progress_clamps_output_to_columns(self) -> None:
        progress = Progress(
            show_elapsed=False, show_eta=False, label="Download", total=100
        )

        progress.update(50)

        self.assertEqual(len(progress.view(12, ASCII_STYLE)[0]), 12)

    def test_progress_keeps_whole_values_on_narrow_displays(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit="bytes",
            show_percent=True,
        )
        progress.update(50)

        self.assertEqual(progress.view(1, ASCII_STYLE), ["…"])
        self.assertEqual(progress.view(3, ASCII_STYLE), ["50%"])
        self.assertEqual(progress.view(12, ASCII_STYLE), ["[##>--]  50%"])
        self.assertEqual(progress.view(16, ASCII_STYLE), ["[>]  50/100  50%"])
        self.assertEqual(progress.view(18, ASCII_STYLE), ["[#>-]  50/100  50%"])
        self.assertEqual(progress.view(22, ASCII_STYLE), ["[>]  50/100 bytes  50%"])

    def test_compact_percentage_distinguishes_progress_at_a_fixed_step(self) -> None:
        bar = Progress(
            label="Check lock",
            total=18687,
            unit="files",
            show_percent=True,
            show_elapsed=False,
            show_eta=False,
        ).start()
        for value, expected in (
            (1, "| Check lock #.....   0%"),
            (9000, "| Check lock ###...  48%"),
            (18687, "| Check lock ###### 100%"),
        ):
            bar.update(value)
            self.assertEqual(bar.view(24, ASCIIStyle(), animation_step=0), [expected])
            self.assertIs(bar.state, StatusState.RUNNING)
        bar.update(9000)
        self.assertEqual(
            bar.view(36, ASCIIStyle(), animation_step=0),
            ["| Check lock ###...  9000/18687  48%"],
        )
        self.assertEqual(
            bar.view(37, ASCIIStyle(), animation_step=0),
            ["| Check lock #  9000/18687 files  48%"],
        )

    def test_compact_mixed_siblings_align_without_adding_percentages(self) -> None:
        group = Group("Tasks", show_elapsed=False).start()
        group.add(
            Progress(
                label="Check",
                total=18687,
                current=9000,
                unit="files",
                show_percent=True,
            )
        ).start()
        group.add(Progress(label="Load", total=20, current=10)).start()
        self.assertEqual(
            group.view(21, ASCIIStyle(), animation_step=0)[1:],
            [". | Check ###..   48%", ". | Load  ###.. 10/20"],
        )

    def test_progress_does_not_clip_a_fixed_wide_status_marker(self) -> None:
        style = Style(
            progress=ASCII_PROGRESS,
            status=StatusStyle(
                pending=Segment("待"),
                running=(Segment("界"),),
                success=Segment("好"),
                failure=Segment("悪"),
                interrupted=Segment("止"),
            ),
        )
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=10,
            current=4,
        ).start()

        self.assertEqual(progress.view(2, style), ["…"])
        self.assertEqual(progress.view(3, style), ["界…"])

    def test_progress_contains_active_sgr_before_truncation_ellipsis(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label=Segment("ABC", prefix="\033[31m"),
            total=100,
            unit=Segment("B", prefix="\033[0m"),
        ).start()

        rendered = progress.view(4, DEFAULT_STYLE)[0]

        self.assertEqual(rendered, "⠋ \033[31mA\033[0m…")
        self.assertEqual(f"{rendered}X", "⠋ \033[31mA\033[0m…X")

    def test_progress_measures_cjk_label_and_unit(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="下载",
            total=10,
            unit="文件",
        ).start()
        progress.update(4)

        expected = f"{RUNNING_MARKER} 下载 [#>---]  4/10 文件"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_does_not_cut_formatted_style_segments(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=1_000_000,
        )

        progress.update(0)

        self.assertEqual(progress.view(10, DarkStyle()), ["0/1000000"])
        self.assertEqual(
            progress.view(2, DarkStyle()),
            ["\033[38;5;239m─\033[0m\033[38;5;239m…\033[0m"],
        )

    def test_finish_as_success_updates_label_without_changing_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_success()

        self.assertEqual(progress.current, 50)
        expected = f"{SUCCESS_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_finish_as_failure_updates_label_without_completing_progress(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_finish_as_interrupted_updates_label_without_completing_progress(
        self,
    ) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_interrupted()

        self.assertEqual(progress.current, 50)
        expected = f"{INTERRUPTED_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_finish_as_method_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.finish_as_interrupted()
        expected = f"{FAILURE_MARKER} Download [----------]   0/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_update_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.update(75)
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_advance_after_finish_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.advance(10)
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_success_after_failure_raises_runtime_error(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            label="Download",
            total=100,
        )

        progress.update(50)
        progress.finish_as_failure()

        with self.assertRaises(RuntimeError):
            progress.finish_as_success()
        self.assertEqual(progress.current, 50)
        expected = f"{FAILURE_MARKER} Download [####>-----]  50/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE),
            [expected],
        )

    def test_progress_suffix_uses_stable_widths(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(7)

        expected = "[>]   7/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_can_show_percentage(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            show_percent=True,
        )

        progress.update(7)

        expected = "[>]   7/100   7%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_percentage_does_not_show_100_before_total(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=200,
            show_percent=True,
        )

        progress.update(199)

        expected = "[#########>] 199/200  99%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_percentage_shows_100_at_total(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=200,
            show_percent=True,
        )

        progress.update(200)

        expected = "[##########] 200/200 100%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_bar_rounds_partial_cells_exactly_for_large_totals(self) -> None:
        total = 10**18
        progress = Progress(total=total, show_elapsed=False, show_eta=False)
        for current, bar in (
            (total // 2, "####>-----"),
            (total // 2 + 1, "#####>----"),
            (total - 1, "#########>"),
            (total, "##########"),
        ):
            with self.subTest(current=current):
                progress.update(current)
                expected = f"[{bar}] {current:19}/{total}"
                self.assertEqual(progress.view(len(expected), ASCII_STYLE), [expected])

    def test_progress_can_show_unit_after_ratio(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit="bytes",
        )

        progress.update(7)

        expected = "[>---------]   7/100 bytes"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_padding_removal_preserves_unit_text(self) -> None:
        for unit in ("TX", "kB\N{NO-BREAK SPACE}"):
            bar = Progress(
                total=5, current=2, unit=unit, show_eta=False, show_elapsed=False
            )
            self.assertTrue(bar.view(20, ASCIIStyle())[0].endswith(f" 2/5 {unit}"))

    def test_progress_can_show_unit_before_percentage(self) -> None:
        progress = Progress(
            show_elapsed=False,
            show_eta=False,
            total=100,
            unit="files",
            show_percent=True,
        )

        progress.update(7)

        expected = "[>]   7/100 files   7%"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_progress_elapsed_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(show_eta=False, total=10).start()
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE), [expected]
            )

    def test_progress_finish_freezes_elapsed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 10]):
            progress = Progress(show_eta=False, label="Task", total=10).start()
            progress.update(4)
            progress.finish_as_failure()

            expected = f"{FAILURE_MARKER} Task [#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_finished_progress_keeps_count_and_elapsed_without_eta(self) -> None:
        for method, marker in (
            ("finish_as_success", SUCCESS_MARKER),
            ("finish_as_failure", FAILURE_MARKER),
            ("finish_as_interrupted", INTERRUPTED_MARKER),
        ):
            with (
                self.subTest(method=method),
                patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 5]),
            ):
                progress = Progress(label="Task", total=10).start()
                progress.advance(4)
                running = "⠋ Task [#>---]  4/10 00:00:05 (ETA 00:00:08)"
                columns = cell_width(running)
                self.assertEqual(progress.view(columns, ASCII_STYLE), [running])
                getattr(progress, method)()

                expected = f"{marker} Task [#>---]  4/10 00:00:05"
                self.assertEqual(progress.view(columns, ASCII_STYLE), [expected])
                self.assertEqual(progress.current, 4)
                self.assertIsNone(progress.eta_seconds())

    def test_progress_omits_the_whole_eta_if_it_does_not_fit(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5, 5]):
            progress = Progress(total=10, current=4).start()
            expected = "[#>---]  4/10 00:00:05"
            self.assertEqual(progress.view(len(expected), ASCII_STYLE), [expected])
            progress.finish_as_failure()
            self.assertEqual(progress.view(len(expected), ASCII_STYLE), [expected])

    def test_finished_bar_still_measures_a_styled_multiday_eta_after_resize(
        self,
    ) -> None:
        style = ASCIIStyle(
            eta=EtaStyle(
                open=Segment("<"),
                symbol=Segment("剩余", prefix="\033[34m"),
                close=Segment(">"),
            )
        )
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            progress = Progress(total=4, show_elapsed=False).start()
            progress.advance()
            clock.return_value = 90_000
            self.assertEqual(
                progress.view(36, style),
                ["####......... 1/4 <\033[34m剩余\033[0m 3d 03:00:00>"],
            )
            progress.finish_as_interrupted()
            self.assertEqual(progress.view(36, style), ["####......... 1/4"])
            self.assertEqual(progress.view(42, style), ["#####.............. 1/4"])

    def test_progress_eta_is_shown_by_default(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10).start()
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05 (ETA 00:00:08)"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_progress_uses_supplied_style_eta_symbol(self) -> None:
        style = Style(
            progress=ASCII_PROGRESS,
            eta=EtaStyle(
                open=Segment("("),
                symbol=Segment("e"),
                close=Segment(")"),
            ),
        )
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10).start()
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05 (e 00:00:08)"
            self.assertEqual(
                progress.view(visible_columns(expected), style),
                [expected],
            )

    def test_progress_exposes_eta_seconds(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10).start()
            progress.update(4)

            self.assertEqual(progress.eta_seconds(), 7.5)

    def test_completed_progress_has_zero_remaining_until_finished(self) -> None:
        progress = Progress(total=10, current=10).start()
        self.assertEqual(progress.eta_seconds(), 0)
        progress.finish_as_success()
        self.assertIsNone(progress.eta_seconds())

    def test_progress_can_contribute_to_group_eta_with_its_own_eta_hidden(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = GroupAll(eta_mode=GroupEtaMode.PARALLEL).start()
            progress = group.add(Progress(total=10, show_eta=False)).start()
            progress.advance(4)
            clock.return_value = 5
            self.assertEqual(group.eta_seconds(), 7.5)
            self.assertNotIn("ETA", progress.view(50, DEFAULT_STYLE)[0])

    def test_progress_eta_can_be_hidden(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(show_eta=False, total=10).start()
            progress.update(4)

            expected = "[#>---]  4/10 00:00:05"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE), [expected]
            )

    def test_progress_eta_is_unknown_before_first_advance(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", side_effect=[0, 5]):
            progress = Progress(total=10).start()

            expected = "[-----]  0/10 00:00:05 (ETA --:--:--)"
            self.assertEqual(
                progress.view(visible_columns(expected), ASCII_STYLE),
                [expected],
            )

    def test_default_progress_style_uses_rail(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(4)

        expected = "━╸───  4/10"
        self.assertEqual(
            progress.view(visible_columns(expected), DEFAULT_STYLE), [expected]
        )

    def test_progress_accepts_custom_style(self) -> None:
        style = Style(
            progress=ProgressStyle(
                filled=Segment("■"),
                head=Segment("▶"),
                empty=Segment("□"),
                open=Segment("{"),
                close=Segment("}"),
            )
        )
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(5)

        self.assertEqual(progress.view(13, style), ["{■■▶□□}  5/10"])

    def test_head_is_the_last_filled_cell(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(1)
        expected = "[>---------]   1/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(40)
        expected = "[###>------]  40/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(41)
        expected = "[####>-----]  41/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

        progress.update(49)
        expected = "[####>-----]  49/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )

    def test_braille_style_uses_braille_frame_and_empty_cells(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=10)

        progress.update(5)

        expected = "⢸⣿⣿⣿⣉⣉⡇  5/10"
        self.assertEqual(
            progress.view(visible_columns(expected), BRAILLE_STYLE), [expected]
        )

    def test_limit_style_uses_full_bar_at_total(self) -> None:
        progress = Progress(show_elapsed=False, show_eta=False, total=100)

        progress.update(100)

        expected = "[##########] 100/100"
        self.assertEqual(
            progress.view(visible_columns(expected), ASCII_STYLE), [expected]
        )
