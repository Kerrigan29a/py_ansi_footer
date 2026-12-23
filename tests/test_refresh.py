# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import logging
import os
import sys
from contextvars import ContextVar
from io import BytesIO, StringIO, TextIOWrapper
from threading import TIMEOUT_MAX, Event, Thread, current_thread
from typing import Any
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import (
    ASCIIStyle,
    Footer,
    PresentationError,
    Progress,
    StatusState,
    Style,
    auto_refresh,
)


class TerminalBuffer(BytesIO):
    def __init__(self) -> None:
        super().__init__()
        self.chunks: list[bytes] = []

    def isatty(self) -> bool:
        return True

    def write(self, data: Any, /) -> int:
        self.chunks.append(bytes(data))
        return super().write(data)


class RefreshTests(TestCase):
    def setUp(self) -> None:
        size = patch.dict(os.environ, {"COLUMNS": "60", "LINES": "8"})
        size.start()
        self.addCleanup(size.stop)
        self.stream = StringIO()
        with patch("ansi_footer.footer._stream_is_terminal", return_value=True):
            self.footer = Footer(stream=self.stream, style=ASCIIStyle())
        self.addCleanup(self.footer.finish)

    def test_only_refresh_moves_to_another_thread(self) -> None:
        caller = current_thread()
        context = ContextVar("context")
        context.set("original")
        bar = self.footer.add(Progress(label="Files", total=2)).start()
        frames: list[tuple[Thread, int]] = []
        redrawn = Event()
        draw = self.footer.render

        def render() -> None:
            draw()
            frames.append((current_thread(), bar.current))
            if len(frames) >= 3 and frames[-2][1] == 1:
                redrawn.set()

        def work() -> int:
            self.assertIs(current_thread(), caller)
            self.assertEqual(context.get(), "original")
            context.set("changed")
            bar.advance()
            self.assertTrue(redrawn.wait(5), "no refresh during the wait")
            return 42

        with patch.object(self.footer, "render", side_effect=render):
            with auto_refresh(self.footer, interval=0.001):
                result = work()
        self.assertEqual(result, 42)
        self.assertEqual(context.get(), "changed")
        self.assertEqual(frames[0], (caller, 0))
        worker = frames[1][0]
        self.assertIsNot(worker, caller)
        self.assertTrue(all(thread is worker for thread, _ in frames[1:]))
        self.assertFalse(worker.is_alive())
        self.assertIn("1/2", self.stream.getvalue())
        self.assertIs(bar.state, StatusState.RUNNING)
        bar.finish_as_success()
        self.footer.render()

    def test_refresh_uses_one_snapshot_for_count_and_label(self) -> None:
        bar = self.footer.add(
            Progress(label="lean", total=2, show_elapsed=False, show_eta=False)
        )
        sampled = Event()
        updated = Event()
        caller = current_thread()

        def wait_after_snapshot(seconds: float) -> str:
            if current_thread() is not caller:
                sampled.set()
                if not updated.wait(5):
                    raise TimeoutError("update blocked during formatting")
            return ""

        with patch.object(bar._elapsed, "text_for", side_effect=wait_after_snapshot):
            with auto_refresh(self.footer, interval=0.001):
                try:
                    self.assertTrue(sampled.wait(5))
                    bar.update(1, label="lake")
                finally:
                    updated.set()
        self.footer.render()
        frames = self.stream.getvalue()
        self.assertRegex(frames, r"lean \.+ 0/2")
        self.assertRegex(frames, r"lake #+\.+ 1/2")
        self.assertNotRegex(frames, r"lake \.+ 0/2")

    def test_redirected_output_stays_silent_and_starts_no_thread(self) -> None:
        stream = StringIO()
        with (
            Footer(stream=stream, clear_on_exit=False) as footer,
            patch("ansi_footer.refresh.Thread") as thread,
        ):
            bar = footer.add(Progress(total=1))
            with auto_refresh(footer):
                bar.advance()
            self.assertEqual(bar.current, 1)
            thread.assert_not_called()
        self.assertEqual(stream.getvalue(), "")

    def test_periodic_refresh_does_not_depend_on_posix(self) -> None:
        redrawn = Event()
        caller = current_thread()

        def draw() -> None:
            if current_thread() is not caller:
                redrawn.set()

        with (
            patch("ansi_footer.refresh.os") as platform,
            patch("ansi_footer.refresh.sys.platform", "other"),
            patch("ansi_footer.refresh._fileno", return_value=1),
            patch.object(self.footer, "render", side_effect=draw),
        ):
            platform.name = "other"
            with auto_refresh(self.footer, interval=0.005):
                self.assertTrue(redrawn.wait(5))

    def test_ordinary_output_during_a_view_goes_directly_to_unchanged_streams(
        self,
    ) -> None:
        terminal = TerminalBuffer()
        out = TextIOWrapper(
            terminal, encoding="utf-8", write_through=True, newline="\n"
        )
        err = TextIOWrapper(
            terminal, encoding="utf-8", write_through=True, newline="\n"
        )
        logger = logging.Logger("test")
        handler = logging.StreamHandler(err)
        logger.addHandler(handler)
        self.addCleanup(handler.close)
        saved_write = out.write
        drawing = Event()
        printed = Event()
        done = Event()

        class SlowWidget:
            def view(
                self, columns: int, style: Style, *, animation_step: int | None = None
            ) -> list[str]:
                if animation_step == 0:
                    return ["Preparing"]
                if animation_step == 1:
                    drawing.set()
                    if not printed.wait(5):
                        raise TimeoutError("application output blocked on the view")
                else:
                    done.set()
                return ["Done"]

        with (
            patch.object(sys, "stdout", out),
            patch.object(sys, "stderr", err),
            patch("ansi_footer.footer._stream_is_terminal", return_value=True),
            Footer(stream=err) as footer,
        ):
            footer.add(SlowWidget())
            with auto_refresh(footer, interval=0.001):
                try:
                    self.assertTrue(drawing.wait(5))
                    self.assertIs(sys.stdout, out)
                    self.assertIs(sys.stderr, err)
                    for stream in (out, err, terminal):
                        self.assertNotIn("write", vars(stream))
                        self.assertNotIn("flush", vars(stream))
                    print("Processing", 1, sep=" ", flush=True)
                    sys.stderr.writelines(["error", "\n"])
                    sys.stdout.buffer.write(b"bytes\n")
                    saved_write("saved\n")
                    logger.warning("warning")
                    self.assertTrue(
                        terminal.getvalue().endswith(
                            b"Processing 1\nerror\nbytes\nsaved\nwarning\n"
                        )
                    )
                finally:
                    printed.set()
                self.assertTrue(done.wait(5))
            self.assertEqual(
                terminal.chunks[-1],
                b"\033[?2026h\0337\033[8;1HDone\033[K\0338\033[?2026l",
            )

    def test_background_frames_do_not_flush_unfinished_application_text(self) -> None:
        terminal = TerminalBuffer()
        out = TextIOWrapper(terminal, encoding="ascii", errors="backslashreplace")
        ready = Event()
        redrawn = Event()
        with (
            patch("ansi_footer.footer._stream_is_terminal", return_value=True),
            Footer(stream=out) as footer,
        ):
            draw = footer.render
            bar = footer.add(Progress(label="✓", total=2))

            def render() -> None:
                draw()
                if ready.is_set() and b"1/2" in terminal.getvalue():
                    redrawn.set()

            with (
                patch.object(footer, "render", side_effect=render),
                auto_refresh(footer, interval=0.001),
            ):
                out.write("unfinished")
                bar.advance()
                ready.set()
                self.assertTrue(redrawn.wait(5))
                self.assertNotIn(b"unfinished", terminal.getvalue())
                self.assertIn(b"\\u2713", terminal.chunks[-1])
                out.flush()
                self.assertTrue(terminal.getvalue().endswith(b"unfinished"))

    def test_independent_terminals_can_refresh_at_the_same_time(self) -> None:
        with patch("ansi_footer.footer._stream_is_terminal", return_value=True):
            other = Footer(stream=StringIO())
        with other, auto_refresh(self.footer), auto_refresh(other):
            self.assertEqual(other.columns, self.footer.columns)

    def test_closed_footer_rejects_work_even_without_live_output(self) -> None:
        footer = Footer(stream=StringIO())
        footer.finish()
        with self.assertRaises(RuntimeError), auto_refresh(footer):
            self.fail("closed footer entered the block")

    def test_invalid_interval_is_rejected_before_render_or_work(self) -> None:
        invalid: list[tuple[Any, type[Exception]]] = [
            (True, TypeError),
            ("0.1", TypeError),
            (None, TypeError),
            (0, ValueError),
            (-1, ValueError),
            (float("nan"), ValueError),
            (float("inf"), ValueError),
            (TIMEOUT_MAX + 1, ValueError),
        ]
        with patch.object(self.footer, "render") as render:
            for value, expected in invalid:
                with (
                    self.subTest(interval=value),
                    self.assertRaises(expected),
                    auto_refresh(self.footer, interval=value),
                ):
                    self.fail("invalid interval entered the block")
        render.assert_not_called()

    def test_initial_render_failure_prevents_work(self) -> None:
        with (
            patch.object(self.footer, "render", side_effect=PresentationError("draw")),
            self.assertRaisesRegex(PresentationError, "draw"),
            auto_refresh(self.footer),
        ):
            self.fail("failed initial draw entered the block")

    def test_ctrl_c_during_thread_start_cannot_leave_a_timer_running(self) -> None:
        started: list[Thread] = []
        start = Thread.start

        def interrupted(thread: Thread) -> None:
            start(thread)
            started.append(thread)
            raise KeyboardInterrupt

        with (
            patch.object(Thread, "start", interrupted),
            self.assertRaises(KeyboardInterrupt),
            auto_refresh(self.footer),
        ):
            self.fail("interrupted startup entered the block")
        self.assertFalse(started[0].is_alive())

    def test_work_error_or_ctrl_c_stops_the_refresh_thread(self) -> None:
        for error in (TimeoutError("work"), KeyboardInterrupt(), SystemExit(1)):
            threads: list[Thread] = []
            started = Event()

            def render() -> None:
                threads.append(current_thread())
                if len(threads) > 1:
                    started.set()

            with (
                self.subTest(error=error),
                patch.object(self.footer, "render", side_effect=render),
                self.assertRaises(type(error)) as raised,
                auto_refresh(self.footer, interval=0.001),
            ):
                self.assertTrue(started.wait(5))
                raise error
            self.assertIs(raised.exception, error)
            self.assertFalse(threads[-1].is_alive())

    def test_refresh_failure_is_reported_when_the_block_exits(self) -> None:
        failure = PresentationError("draw")
        failed = Event()
        caller = current_thread()

        def render() -> None:
            if current_thread() is not caller:
                failed.set()
                raise failure

        with (
            patch.object(self.footer, "render", side_effect=render) as draw,
            self.assertRaises(PresentationError) as raised,
            auto_refresh(self.footer, interval=0.001),
        ):
            self.assertTrue(failed.wait(5))
        self.assertIs(raised.exception, failure)
        self.assertEqual(draw.call_count, 2)

    def test_work_error_stays_primary_when_a_refresh_also_fails(self) -> None:
        failed = Event()
        caller = current_thread()
        error = ValueError("work")

        def render() -> None:
            if current_thread() is not caller:
                failed.set()
                raise PresentationError("draw")

        with (
            patch.object(self.footer, "render", side_effect=render),
            self.assertRaises(ValueError) as raised,
            auto_refresh(self.footer, interval=0.001),
        ):
            self.assertTrue(failed.wait(5))
            raise error
        self.assertIs(raised.exception, error)
        self.assertIn("Footer refresh also failed: draw", getattr(error, "__notes__"))
