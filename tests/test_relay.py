# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Exercise process-wide descriptor changes only inside disposable children."""

from __future__ import annotations

import logging
import os
import re
import select
import subprocess
import sys
import time
from contextlib import ExitStack
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import patch

from ansi_footer import (
    Footer,
    PresentationError,
    Style,
    Text,
    auto_refresh,
    window_title,
)
from ansi_footer._terminal_io import _write_bytes


def _during_redraw() -> None:
    inside = Event()
    release = Event()
    logger = logging.Logger("existing")
    logger.addHandler(logging.StreamHandler(sys.stderr))
    saved_write = sys.stdout.write
    before = [os.fstat(n).st_rdev for n in (1, 2)]

    class PausedFooter(Footer):
        def _write(self, text: str) -> None:
            if "UPDATE" in text:
                # The cursor is now on the footer row. Let the application
                # finish printing before the rest of the redraw can proceed.
                index = text.index("UPDATE")
                super()._write(text[:index])
                self._flush()
                inside.set()
                assert release.wait(5)
                text = text[index:]
            super()._write(text)

    with PausedFooter(stream=sys.stderr) as footer:
        label = footer.add(Text("INITIAL", show_elapsed=False))
        with auto_refresh(footer, interval=0.005):
            print("BEFORE", flush=True)
            label.update("UPDATE")
            try:
                assert inside.wait(5)
                print("MESSAGE", flush=True)
                logger.warning("LOG")
                saved_write("SAVED\n")
                sys.stdout.flush()
                sys.stderr.buffer.write(b"BYTES\n")
                sys.stderr.buffer.flush()
                os.write(1, b"FD1\n")
                os.write(2, b"FD2\n")
                subprocess.run(
                    [sys.executable, "-c", "import os; os.write(2, b'CHILD\\n')"],
                    check=True,
                )
            finally:
                release.set()
    assert [os.fstat(n).st_rdev for n in (1, 2)] == before
    print("AFTER")


def _flood() -> None:
    # A view can need a lock held by a worker printing more than a PTY holds.
    waiting = Event()
    printed = Event()

    class Waiting:
        def view(
            self, columns: int, style: Style, *, animation_step: int | None = None
        ) -> list[str]:
            if animation_step:
                waiting.set()
                assert printed.wait(5)
            return ["Waiting"]

    root = Waiting()
    with (
        Footer(layout=lambda columns, rows: root) as footer,
        auto_refresh(footer, interval=0.005),
    ):
        assert waiting.wait(5)
        try:
            print("x" * 100_000, flush=True)
        finally:
            printed.set()
        os.write(2, b"LAST\n")


def _redirected_stdout() -> None:
    original = os.fstat(2).st_rdev
    os.set_inheritable(2, False)
    with Footer(stream=sys.stderr) as footer:
        try:
            with auto_refresh(footer):
                assert not os.isatty(1)
                assert os.isatty(2)
                assert not os.get_inheritable(2)
                print("FILE", flush=True)
                print("TTY", file=sys.stderr, flush=True)
                raise KeyboardInterrupt
        except KeyboardInterrupt:
            pass
        assert os.fstat(2).st_rdev == original
        assert not os.get_inheritable(2)
        os.write(2, b"RESTORED\n")


def _partial_line() -> None:
    partial = Event()
    resumed = Event()

    class ObservedFooter(Footer):
        def render(self) -> None:
            pending = self._partial_line
            super().render()
            if pending:
                partial.set()
            if self._previous == ["RESUMED"]:
                resumed.set()

    with ObservedFooter() as footer:
        label = footer.add(Text("READY", show_elapsed=False))
        with auto_refresh(footer, interval=0.005):
            os.write(1, b"Price: \xe2")
            assert partial.wait(3)
            label.update("RESUMED")
            partial.clear()
            assert partial.wait(3)
            assert not resumed.is_set()
            os.write(1, b"\x82\xac\n")
            assert resumed.wait(3)


def _titles() -> None:
    forwarded = Event()
    drawn = Event()

    def observe(fd: int, data: bytes) -> None:
        _write_bytes(fd, data)
        if data.endswith(b"\a"):
            forwarded.set()

    class ObservedFooter(Footer):
        def render(self) -> None:
            super().render()
            if self._previous == ["DRAWN"]:
                drawn.set()

    with (
        ObservedFooter(stream=sys.stderr) as footer,
        patch("ansi_footer._relay._write_bytes", side_effect=observe),
    ):
        label = footer.add(Text("READY", show_elapsed=False))
        with auto_refresh(footer, interval=0.005), window_title("Build") as set_title:
            assert forwarded.wait(3)
            forwarded.clear()
            set_title("Build 50%")
            assert forwarded.wait(3)
            label.update("DRAWN")
            assert drawn.wait(3), "title update stalled rendering"


def _broken_relay() -> None:
    with (
        Footer() as footer,
        patch("ansi_footer._relay._write_bytes", side_effect=OSError("output lost")),
    ):
        try:
            with auto_refresh(footer):
                try:
                    for _ in range(50):
                        os.write(1, b"X" * 8192)
                except OSError:
                    pass  # The failed reader closed its end of the PTY.
        except PresentationError as error:
            assert "output lost" in str(error)
        else:
            raise AssertionError("missing relay failure")
    os.write(1, b"RESTORED\n")


def _lifecycle() -> None:
    import fcntl
    import struct
    import termios

    real = os.dup(1)
    original = os.ttyname(real)
    streams = sys.stdout, sys.stderr

    def resize(width: int) -> None:
        fcntl.ioctl(real, termios.TIOCSWINSZ, struct.pack("HHHH", 12, width, 0, 0))

    with Footer() as footer:
        for _ in range(3):
            resize(70)
            with auto_refresh(footer, interval=0.005):
                assert (sys.stdout, sys.stderr) == streams
                assert os.isatty(1) and os.isatty(2)
                assert os.get_terminal_size(2) == (70, 12)
                assert os.ttyname(1) == os.ttyname(2) != original
                try:
                    with auto_refresh(footer):
                        raise AssertionError("nested auto_refresh")
                except RuntimeError as error:
                    assert "already owns" in str(error)
                resize(90)
                deadline = time.monotonic() + 3
                while os.get_terminal_size(1) != (90, 12):
                    assert time.monotonic() < deadline
                    time.sleep(0.005)
                sys.stdout.buffer.write(b"BUFFERED\n")
            assert os.ttyname(1) == os.ttyname(2) == original
            os.write(2, b"RESTORED\n")
    os.close(real)


def _partial_setup() -> None:
    before = os.ttyname(1), os.ttyname(2)
    dup2 = os.dup2
    calls = 0

    def fault(src: int, dst: int, inherit: bool) -> int:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("second descriptor")
        return dup2(src, dst, inherit)

    with Footer() as footer:
        with patch("os.dup2", fault):
            try:
                with auto_refresh(footer):
                    raise AssertionError("entry succeeded")
            except PresentationError as error:
                assert "second descriptor" in str(error)
        assert (os.ttyname(1), os.ttyname(2)) == before
        label = footer.add(Text("BEFORE RETRY", show_elapsed=False))
        footer.render()
        with auto_refresh(footer):
            print("REUSED")
        label.update("AFTER RETRY")
        footer.render()


def _flush_failure() -> None:
    class BrokenStream:
        calls = 0

        def fileno(self) -> int:
            return 1

        def flush(self) -> None:
            self.calls += 1
            if self.calls == 2:
                raise OSError("flush failure")

    before = os.ttyname(1)
    with Footer(stream=sys.stderr) as footer:
        for error in (ValueError("job"), KeyboardInterrupt(), None):
            with patch.object(sys, "stdout", BrokenStream()):
                try:
                    with auto_refresh(footer):
                        if error is not None:
                            raise error
                except BaseException as caught:
                    if error is None:
                        assert isinstance(caught, PresentationError)
                        assert "flush failure" in str(caught)
                    else:
                        assert caught is error
                        assert "flush failure" in getattr(caught, "__notes__")[-1]
                else:
                    raise AssertionError("missing output failure")
            assert os.ttyname(1) == before
    print("RESTORED")


@skipUnless(os.name == "posix" and hasattr(os, "openpty"), "requires a POSIX PTY")
class RelayTests(TestCase):
    def run_app(self, app: str, *, redirect: bool = False) -> bytes:
        env = dict(os.environ, TERM="xterm-256color", COLUMNS="50", LINES="8")
        with ExitStack() as stack:
            master, slave = os.openpty()
            stack.callback(os.close, master)
            stack.callback(os.close, slave)
            child = stack.enter_context(
                subprocess.Popen(
                    [sys.executable, "-B", __file__, app],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE if redirect else slave,
                    stderr=slave,
                    env=env,
                )
            )
            data = bytearray()
            deadline = time.monotonic() + 10
            try:
                while time.monotonic() < deadline:
                    if select.select([master], [], [], 0.05)[0]:
                        data.extend(os.read(master, 65536))
                    elif child.poll() is not None:
                        break
                else:
                    self.fail(f"{app} stalled")
            finally:
                if child.poll() is None:
                    child.kill()
            self.assertEqual(child.wait(), 0, data[-1500:])
            if child.stdout is not None:
                self.assertEqual(child.stdout.read(), b"FILE\n")
            return bytes(data)

    def test_application_writes_never_land_inside_an_interrupted_frame(self) -> None:
        data = self.run_app("during")
        end = b"\033[8;1HUPDATE\033[K\0338\033[?2026l"
        self.assertIn(end, data)
        self.assertLess(data.index(end), data.index(b"MESSAGE"))
        self.assertEqual(
            re.sub(rb"\033\[\?2026h.*?\033\[\?2026l", b"", data, flags=re.S),
            b"BEFORE\r\nMESSAGE\r\nLOG\r\nSAVED\r\nBYTES\r\n"
            b"FD1\r\nFD2\r\nCHILD\r\nAFTER\r\n",
        )

    def test_output_keeps_flowing_during_a_view_and_drains_on_exit(self) -> None:
        data = self.run_app("flood")
        self.assertEqual(data.count(b"x"), 100_000)
        self.assertIn(b"LAST\r\n", data)

    def test_file_redirect_and_inheritance_survive_ctrl_c(self) -> None:
        self.assertEqual(
            self.run_app("redirect", redirect=True), b"TTY\r\nRESTORED\r\n"
        )

    def test_partial_utf8_is_forwarded_without_intervening_frames(self) -> None:
        data = self.run_app("partial")
        self.assertIn(b"Price: \xe2\x82\xac\r\n", data)
        self.assertLess(data.index(b"Price:"), data.index(b"RESUMED"))

    def test_title_changes_do_not_pause_periodic_redraws(self) -> None:
        data = self.run_app("titles")
        self.assertLess(data.index(b"\033]2;Build 50%\a"), data.index(b"DRAWN"))
        self.assertEqual(data.count(b"\033[23;2t"), 1)

    def test_title_boundaries_survive_any_read_split(self) -> None:
        from ansi_footer._relay import _line_tail

        commands = [b"\033[22;2t", b"\033]2;Build \xe2\x9c\x93\a", b"\033[23;2t"]
        data = b"".join(commands)
        for split in range(len(data) + 1):
            with self.subTest(split=split):
                tail = _line_tail(b"", data[:split])
                self.assertEqual(
                    tail == b"",
                    data[:split] in (b"", commands[0], commands[0] + commands[1], data),
                )
                self.assertEqual(_line_tail(tail, data[split:]), b"")
        tail = b""
        for byte in data:
            tail = _line_tail(tail, bytes([byte]))
        self.assertEqual(tail, b"")
        self.assertIsNone(_line_tail(None, data))
        self.assertIsNone(_line_tail(b"", b"prompt" + data))
        self.assertIsNone(_line_tail(b"", data + b"\xe2"))
        self.assertEqual(_line_tail(None, b"done\n" + data), b"")

    def test_failed_reader_releases_writers_and_reports_the_error(self) -> None:
        self.assertEqual(self.run_app("broken"), b"RESTORED\r\n")

    def test_resize_exclusivity_and_buffer_drain_across_multiple_uses(self) -> None:
        self.assertEqual(self.run_app("lifecycle"), b"BUFFERED\r\nRESTORED\r\n" * 3)

    def test_partial_setup_failure_restores_descriptors_and_ownership(self) -> None:
        before, after = self.run_app("setup").split(b"REUSED\r\n")
        self.assertIn(b"BEFORE RETRY", before)
        self.assertIn(b"AFTER RETRY", after)

    def test_flush_failure_cannot_mask_an_application_error_or_ctrl_c(self) -> None:
        self.assertEqual(self.run_app("flush"), b"RESTORED\r\n")


if __name__ == "__main__":
    {
        "during": _during_redraw,
        "flood": _flood,
        "redirect": _redirected_stdout,
        "partial": _partial_line,
        "titles": _titles,
        "broken": _broken_relay,
        "lifecycle": _lifecycle,
        "setup": _partial_setup,
        "flush": _flush_failure,
    }[sys.argv[1]]()
