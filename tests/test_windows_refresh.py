# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Exercise the native console writer, including a real ConPTY on Windows."""

from __future__ import annotations

import ctypes
import importlib
import importlib.util
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from ctypes import wintypes
from io import StringIO
from threading import Event
from typing import Any
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from ansi_footer import Footer, PresentationError, Text, auto_refresh, window_title


class ConsoleWriterTests(TestCase):
    def setUp(self) -> None:
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.console = Mock()
        self.api = stack.enter_context(
            patch("ansi_footer._windows_console._console_api")
        )
        self.api.return_value = (ctypes, wintypes, self.console, 123)
        stack.enter_context(patch.dict(os.environ, {"COLUMNS": "60", "LINES": "8"}))
        stack.enter_context(patch("ansi_footer.refresh.sys", platform="win32"))
        stack.enter_context(patch("ansi_footer.refresh._fileno", return_value=1))
        self.stream = StringIO()
        with patch("ansi_footer.footer._stream_is_terminal", return_value=True):
            self.footer = stack.enter_context(Footer(stream=self.stream))
        self.original = self.footer._writer

    def test_one_native_request_includes_both_reservation_and_cursor_restore(
        self,
    ) -> None:
        changed = Event()
        requests: list[str] = []

        def write(
            handle: int, text: str, units: int, count: Any, reserved: Any
        ) -> bool:
            self.assertEqual(handle, 123)
            self.assertEqual(units, len(text) + 1)  # One non-BMP character.
            count._obj.value = units
            requests.append(text)
            if "SECOND" in text:
                changed.set()
            return True

        self.console.WriteConsoleW.side_effect = write
        label = self.footer.add(Text("FIRST 🚀", show_elapsed=False))
        with auto_refresh(self.footer, interval=0.005):
            with self.assertRaises(RuntimeError), auto_refresh(self.footer):
                self.fail("another timer took the console")
            label.update("SECOND 🚀")
            self.assertTrue(changed.wait(5))
        self.assertIs(self.footer._writer, self.original)
        self.assertEqual(self.stream.getvalue(), "")
        self.assertEqual(len(requests), 2)
        self.assertIn("\033[1;7r", requests[0])
        for request in requests:
            self.assertTrue(request.startswith("\033[?2026h"))
            self.assertTrue(request.endswith("\0338\033[?2026l"))

    def test_native_short_write_recovers_without_replaying_a_suffix(self) -> None:
        requests: list[str] = []

        def partial(
            handle: int, text: str, units: int, count: Any, reserved: Any
        ) -> bool:
            requests.append(text)
            count._obj.value = 2 if len(requests) == 1 else units
            return True

        self.console.WriteConsoleW.side_effect = partial
        self.footer.add(Text("DRAW", show_elapsed=False))
        with (
            self.assertRaisesRegex(PresentationError, "partial console frame"),
            auto_refresh(self.footer),
        ):
            self.fail("work started after an incomplete frame")
        frame, recovery = requests
        self.assertIn("DRAW", frame)
        self.assertNotIn("DRAW", recovery)
        self.assertTrue(recovery.startswith("\030\033[0m\033[r"))
        self.assertTrue(recovery.endswith("\033[?2026l"))
        self.assertIs(self.footer._writer, self.original)
        with auto_refresh(self.footer):
            self.assertIn("DRAW", requests[-1])

    def test_missing_console_handle_never_enters_the_block(self) -> None:
        self.api.return_value = None
        with self.assertRaises(PresentationError), auto_refresh(self.footer):
            self.fail("work started with an invalid console handle")
        self.assertIs(self.footer._writer, self.original)

    def test_title_and_frame_use_whole_native_requests(self) -> None:
        requests: list[str] = []

        def write(
            handle: int, text: str, units: int, count: Any, reserved: Any
        ) -> bool:
            requests.append(text)
            self.assertEqual(units, len(text.encode("utf-16-le")) // 2)
            count._obj.value = units
            return True

        self.console.WriteConsoleW.side_effect = write
        self.footer.add(Text("Ready", show_elapsed=False))
        with (
            patch("ansi_footer.title.sys", platform="win32"),
            patch("ansi_footer.title._fileno", return_value=1),
            patch("ansi_footer.title._stream_is_terminal", return_value=True),
            window_title("Build", stream=self.stream, restore="Shell") as set_title,
            auto_refresh(self.footer),
        ):
            set_title("Build 🚀")
        first, frame, update, last = requests
        self.assertIn("Ready", frame)
        self.assertEqual(first, "\033]2;Build\a")
        self.assertEqual(update, "\033]2;Build 🚀\a")
        self.assertEqual(last, "\033]2;Shell\a")


def _redirected_stdout() -> None:
    with Footer() as output, Footer(stream=sys.stderr) as display:
        assert not output.supports_live_rendering
        assert display.supports_live_rendering
        output.add(Text("HIDDEN"))
        display.add(Text("ON-STDERR"))
        with auto_refresh(output), auto_refresh(display):
            print("FILE", flush=True)


def _console_app() -> None:
    with tempfile.TemporaryFile() as output:
        subprocess.run(
            [sys.executable, "-B", __file__, "redirect"],
            stdout=output,
            check=True,
            timeout=10,
        )
        output.seek(0)
        assert output.read().splitlines() == [b"FILE"]

    # Each frame exceeds the limit at which CPython splits a console write.
    # SGR resets add length without consuming terminal cells.
    padding = "\033[0m" * 8500
    drawn = Event()

    class Screen(Footer):
        def _view(self, columns: int, available_rows: int | None) -> list[str]:
            return [f"FRAME-{self._animation_step} 🚀" + padding + "ENDROW"]

        def render(self) -> None:
            super().render()
            if self._animation_step >= 3:
                drawn.set()

    saved_write = sys.stdout.write
    logger = logging.Logger("existing")
    logger.addHandler(logging.StreamHandler(sys.stderr))
    streams = sys.stdout, sys.stderr
    with Screen(stream=sys.stderr) as footer:
        assert footer.supports_live_rendering
        with auto_refresh(footer, interval=0.002):
            assert drawn.wait(5)
            assert sys.stdout is streams[0] and sys.stderr is streams[1]
            assert os.isatty(1) and os.isatty(2)
            for i in range(24):
                print(f"PRINT-{i:02}", flush=True)
                logger.warning("LOG-%02d", i)
                saved_write(f"SAVED-{i:02}\n")
                sys.stdout.flush()
                sys.stderr.buffer.write(f"BINARY-{i:02}\r\n".encode())
                sys.stderr.buffer.flush()
                os.write(1, f"FD1-{i:02}\r\n".encode())
                os.write(2, f"FD2-{i:02}\r\n".encode())
                time.sleep(0.002)
            subprocess.run(
                [sys.executable, "-c", "import sys; print('CHILD', file=sys.stderr)"],
                check=True,
                timeout=10,
            )
    print("FINISHED", flush=True)


@skipUnless(sys.platform == "win32", "requires Windows ConPTY")
class WindowsIntegrationTests(TestCase):
    def test_messages_and_child_output_stay_outside_large_frames(self) -> None:
        if importlib.util.find_spec("winpty") is None:
            self.skipTest("pywinpty is needed to host the test console")
        winpty = importlib.import_module("winpty")
        if winpty.__version__.startswith(("1.", "2.")):
            self.skipTest("the older console host rewrites the VT stream")
        proc = winpty.PtyProcess.spawn(
            [sys.executable, "-B", __file__],
            dimensions=(20, 80),
            env=dict(os.environ, TERM="xterm-256color"),
            backend="0",  # ConPTY. Passing integer 0 uses the host's default.
        )
        proc.fileobj.settimeout(30)
        chunks = []
        try:
            while True:
                chunks.append(proc.read(65536))
        except EOFError:
            pass
        finally:
            proc.close(force=True)
        data = "".join(chunks)
        self.assertEqual(proc.exitstatus, 0, ascii(data[-500:]))
        self.assertTrue("FINISHED" in data, ascii(data[-500:]))
        frames = re.findall(r"\033\[\?2026h(.*?)\033\[\?2026l", data, re.S)
        self.assertEqual(len(frames), data.count("\033[?2026h"))
        self.assertEqual(len(frames), data.count("\033[?2026l"))
        self.assertTrue(any("ON-STDERR" in s for s in frames))
        self.assertFalse("HIDDEN" in data or "FILE" in data)
        updates = [s for s in frames if "FRAME-" in s]
        self.assertGreater(len(updates), 2)
        for frame in updates:
            self.assertTrue("🚀" + "\033[0m" * 8500 + "ENDROW" in frame)
        messages = re.sub(r"\033\[\?2026h.*?\033\[\?2026l", "", data, flags=re.S)
        expected = [
            f"{channel}-{i:02}"
            for i in range(24)
            for channel in ("PRINT", "LOG", "SAVED", "BINARY", "FD1", "FD2")
        ]
        # A ConPTY startup sequence may end in 'h' just before PRINT-00.
        self.assertEqual(
            re.findall(
                r"(?:PRINT|LOG|SAVED|BINARY|FD1|FD2)-\d+|CHILD|FINISHED", messages
            ),
            expected + ["CHILD", "FINISHED"],
            ascii(messages[:160]),
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["redirect"]:
        _redirected_stdout()
    else:
        _console_app()
