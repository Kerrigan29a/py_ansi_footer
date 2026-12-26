# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Mapping
from io import StringIO
from types import ModuleType
from typing import TextIO, cast
from unittest import TestCase
from unittest.mock import Mock, call, patch

from ansi_footer import PresentationError, has_dark_background
from ansi_footer._terminal_io import (
    _validate_write_count,
    _write_bytes,
    _write_text,
)
from ansi_footer.terminal import (
    _CTRL_C_BYTE,
    _CTRL_C_CHARACTER,
    _parse_background_response,
    _read_background_response,
    _read_posix_response,
    _read_posix_response_bytes,
    _read_windows_response,
    _read_windows_response_characters,
)


class FilenoStream:
    def __init__(self, file_descriptor: int) -> None:
        self._file_descriptor = file_descriptor

    def fileno(self) -> int:
        return self._file_descriptor


class PoisonStream:
    def fileno(self) -> int:
        raise AssertionError("stream must not be inspected")


class FakeTermiosError(Exception):
    pass


def fake_posix_modules(
    *,
    restore_error: BaseException | None = None,
) -> tuple[dict[str, ModuleType], Mock]:
    select_module = ModuleType("select")
    setattr(select_module, "select", Mock(return_value=([0], [], [])))

    termios_module = ModuleType("termios")
    setattr(termios_module, "error", FakeTermiosError)
    setattr(termios_module, "TCSADRAIN", 1)
    setattr(termios_module, "tcgetattr", Mock(return_value=["original"]))
    restore = Mock(side_effect=restore_error)
    setattr(termios_module, "tcsetattr", restore)

    tty_module = ModuleType("tty")
    setattr(tty_module, "setraw", Mock())

    return (
        {
            "select": select_module,
            "termios": termios_module,
            "tty": tty_module,
        },
        restore,
    )


class TerminalTests(TestCase):
    def test_write_count_validation_accepts_only_remaining_progress(self) -> None:
        self.assertEqual(_validate_write_count(4, 1), 1)
        self.assertEqual(_validate_write_count(4, 4), 4)

        for written in (None, True, 0, -1, 5, 1.0, "1"):
            with (
                self.subTest(written=written),
                self.assertRaisesRegex(OSError, "invalid terminal write count"),
            ):
                _validate_write_count(4, written)

    def test_text_writer_completes_positive_short_writes(self) -> None:
        stream = Mock()
        stream.write.side_effect = (2, 2)

        _write_text(cast(TextIO, stream), "abcd")

        self.assertEqual(stream.write.call_args_list, [call("abcd"), call("cd")])

    def test_byte_writer_completes_positive_short_writes(self) -> None:
        with patch("ansi_footer._terminal_io.os.write", side_effect=(2, 2)) as write:
            _write_bytes(7, b"abcd")

        self.assertEqual(write.call_args_list, [call(7, b"abcd"), call(7, b"cd")])

    def test_has_dark_background_returns_fallback_when_query_fails(self) -> None:
        with patch("ansi_footer.terminal._query_background_color", return_value=None):
            self.assertFalse(has_dark_background(fallback=False))

    def test_has_dark_background_propagates_unhandled_query_errors(self) -> None:
        for error in (OSError("query failed"), RuntimeError("query failed")):
            with (
                self.subTest(error=type(error).__name__),
                patch(
                    "ansi_footer.terminal._query_background_color",
                    side_effect=error,
                ),
                self.assertRaises(type(error)),
            ):
                has_dark_background()

    def test_has_dark_background_detects_dark_response(self) -> None:
        with patch(
            "ansi_footer.terminal._query_background_color",
            return_value=(0, 0, 0),
        ):
            self.assertTrue(has_dark_background(fallback=False))

    def test_has_dark_background_detects_light_response(self) -> None:
        with patch(
            "ansi_footer.terminal._query_background_color",
            return_value=(255, 255, 255),
        ):
            self.assertFalse(has_dark_background())

    def test_has_dark_background_queries_requested_streams(self) -> None:
        input_stream = cast(TextIO, FilenoStream(3))
        output_stream = cast(TextIO, FilenoStream(2))
        with patch(
            "ansi_footer.terminal._query_background_color",
            return_value=(0, 0, 0),
        ) as query_background_color:
            self.assertTrue(
                has_dark_background(
                    input_stream=input_stream,
                    output_stream=output_stream,
                )
            )

        query_background_color.assert_called_once_with(2, input_stream, output_stream)

    def test_invalid_timeout_is_rejected_before_touching_streams(self) -> None:
        stream = cast(TextIO, PoisonStream())
        invalid = (
            -0.01,
            float("nan"),
            float("inf"),
            threading.TIMEOUT_MAX + 1,
            10**400,
        )
        for timeout in invalid:
            with (
                self.subTest(timeout=timeout),
                self.assertRaisesRegex(ValueError, "timeout"),
            ):
                has_dark_background(
                    timeout=timeout, input_stream=stream, output_stream=stream
                )
        with self.assertRaisesRegex(TypeError, "timeout"):
            has_dark_background(
                timeout=False, input_stream=stream, output_stream=stream
            )

    def test_zero_timeout_returns_fallback_without_touching_streams(self) -> None:
        with patch("ansi_footer.terminal._query_background_color") as query:
            self.assertFalse(
                has_dark_background(
                    fallback=False,
                    timeout=0,
                    input_stream=cast(TextIO, PoisonStream()),
                    output_stream=cast(TextIO, PoisonStream()),
                )
            )

        query.assert_not_called()

    def test_background_query_returns_none_when_output_stream_is_not_tty(
        self,
    ) -> None:
        with (
            patch("os.isatty", side_effect=(True, False)),
            patch("ansi_footer.terminal._read_posix_response") as read_posix_response,
        ):
            self.assertIsNone(
                _read_background_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        read_posix_response.assert_not_called()

    def test_background_query_returns_none_when_input_stream_is_not_tty(
        self,
    ) -> None:
        with (
            patch("os.isatty", side_effect=(False, True)),
            patch("ansi_footer.terminal._read_posix_response") as read_posix_response,
        ):
            self.assertIsNone(
                _read_background_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        read_posix_response.assert_not_called()

    def test_windows_background_query_rejects_unverified_input_before_writing(
        self,
    ) -> None:
        input_stream = cast(TextIO, FilenoStream(7))
        output = Mock()

        with (
            patch("ansi_footer.terminal.sys.platform", "win32"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch(
                "ansi_footer.terminal.is_windows_console_input",
                return_value=False,
            ) as is_console_input,
            patch(
                "ansi_footer.terminal._read_windows_response"
            ) as read_windows_response,
        ):
            self.assertIsNone(
                _read_background_response(2, input_stream, cast(TextIO, output))
            )

        is_console_input.assert_called_once_with(input_stream)
        read_windows_response.assert_not_called()
        output.write.assert_not_called()

    def test_windows_background_query_uses_reader_for_verified_input(self) -> None:
        input_stream = cast(TextIO, FilenoStream(7))
        output = cast(TextIO, Mock())
        response = "\033]11;rgb:0000/0000/0000\007"

        with (
            patch("ansi_footer.terminal.sys.platform", "win32"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch(
                "ansi_footer.terminal.is_windows_console_input",
                return_value=True,
            ) as is_console_input,
            patch(
                "ansi_footer.terminal._read_windows_response",
                return_value=response,
            ) as read_windows_response,
        ):
            self.assertEqual(
                _read_background_response(2, input_stream, output),
                response,
            )

        is_console_input.assert_called_once_with(input_stream)
        read_windows_response.assert_called_once_with(2, output)

    def test_posix_background_query_does_not_use_windows_input_check(self) -> None:
        input_stream = cast(TextIO, FilenoStream(3))
        output = cast(TextIO, FilenoStream(4))
        response = "\033]11;rgb:0000/0000/0000\007"

        with (
            patch("ansi_footer.terminal.sys.platform", "linux"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch("ansi_footer.terminal.is_windows_console_input") as is_console_input,
            patch(
                "ansi_footer.terminal._read_posix_response",
                return_value=response,
            ) as read_posix_response,
        ):
            self.assertEqual(
                _read_background_response(2, input_stream, output),
                response,
            )

        is_console_input.assert_not_called()
        read_posix_response.assert_called_once_with(2, input_stream, output)

    def test_posix_response_reader_raises_when_ctrl_c_is_read(self) -> None:
        with (
            patch("select.select", return_value=([0], [], [])),
            patch("os.read", return_value=_CTRL_C_BYTE),
            self.assertRaises(KeyboardInterrupt),
        ):
            _read_posix_response_bytes(0, 2)

    def test_windows_response_reader_raises_when_ctrl_c_is_read(self) -> None:
        msvcrt = ModuleType("msvcrt")
        setattr(msvcrt, "kbhit", lambda: True)
        setattr(msvcrt, "getwch", lambda: _CTRL_C_CHARACTER)

        with self.assertRaises(KeyboardInterrupt):
            _read_windows_response_characters(msvcrt, 2)

    def test_posix_setup_failure_returns_none(self) -> None:
        modules, restore = fake_posix_modules()
        tcgetattr = cast(Mock, getattr(modules["termios"], "tcgetattr"))
        tcgetattr.side_effect = OSError("setup failed")

        with patch.dict(sys.modules, modules):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        restore.assert_not_called()

    def test_posix_termios_setup_failure_returns_none(self) -> None:
        modules, restore = fake_posix_modules()
        tcgetattr = cast(Mock, getattr(modules["termios"], "tcgetattr"))
        tcgetattr.side_effect = FakeTermiosError("setup failed")

        with patch.dict(sys.modules, modules):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        restore.assert_not_called()

    def test_posix_query_failure_returns_none_after_restoring_terminal(self) -> None:
        modules, restore = fake_posix_modules()

        with (
            patch.dict(sys.modules, modules),
            patch("os.write", side_effect=OSError("query failed")),
        ):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        restore.assert_called_once()

    def test_posix_termios_query_failure_returns_none_after_restore(self) -> None:
        modules, restore = fake_posix_modules()
        setraw = cast(Mock, getattr(modules["tty"], "setraw"))
        setraw.side_effect = FakeTermiosError("query failed")

        with patch.dict(sys.modules, modules):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        restore.assert_called_once()

    def test_posix_query_completes_positive_short_write(self) -> None:
        modules, restore = fake_posix_modules()
        query = b"\033]11;?\007"
        response = "\033]11;rgb:0000/0000/0000\007"

        with (
            patch.dict(sys.modules, modules),
            patch("os.write", side_effect=(3, len(query) - 3)) as write,
            patch(
                "ansi_footer.terminal._read_posix_response_bytes",
                return_value=response,
            ),
        ):
            self.assertEqual(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                ),
                response,
            )

        self.assertEqual(
            write.call_args_list,
            [call(1, query), call(1, query[3:])],
        )
        restore.assert_called_once()

    def test_posix_query_returns_none_for_invalid_write_count(self) -> None:
        modules, restore = fake_posix_modules()

        with (
            patch.dict(sys.modules, modules),
            patch("os.write", return_value=0),
        ):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        restore.assert_called_once()

    def test_posix_missing_select_returns_none_without_writing_query(self) -> None:
        modules, _ = fake_posix_modules()
        modules.pop("select")
        real_import = __import__

        def import_without_select(
            name: str,
            globals_: Mapping[str, object] | None = None,
            locals_: Mapping[str, object] | None = None,
            fromlist: tuple[str, ...] = (),
            level: int = 0,
        ) -> object:
            if name == "select":
                raise ImportError("select unavailable")
            return real_import(name, globals_, locals_, fromlist, level)

        with (
            patch.dict(sys.modules, modules),
            patch("builtins.__import__", side_effect=import_without_select),
            patch("os.write") as write,
        ):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(0)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        write.assert_not_called()

    def test_posix_unselectable_descriptor_returns_none_without_side_effects(
        self,
    ) -> None:
        modules, restore = fake_posix_modules()
        select = cast(Mock, getattr(modules["select"], "select"))
        select.side_effect = ValueError("descriptor out of range")
        setraw = cast(Mock, getattr(modules["tty"], "setraw"))

        with (
            patch.dict(sys.modules, modules),
            patch("os.write") as write,
        ):
            self.assertIsNone(
                _read_posix_response(
                    2,
                    cast(TextIO, FilenoStream(10_000)),
                    cast(TextIO, FilenoStream(1)),
                )
            )

        setraw.assert_not_called()
        write.assert_not_called()
        restore.assert_not_called()

    def test_windows_query_failure_returns_none(self) -> None:
        msvcrt = ModuleType("msvcrt")

        with (
            patch(
                "ansi_footer.terminal._read_windows_response_characters",
                side_effect=OSError("read failed"),
            ),
            patch("importlib.import_module", return_value=msvcrt),
        ):
            self.assertIsNone(_read_windows_response(2, StringIO()))

    def test_windows_query_completes_positive_short_write(self) -> None:
        msvcrt = ModuleType("msvcrt")
        output = Mock()
        query = "\033]11;?\007"
        output.write.side_effect = (3, len(query) - 3)

        with (
            patch(
                "ansi_footer.terminal._read_windows_response_characters",
                return_value="response",
            ),
            patch("importlib.import_module", return_value=msvcrt),
        ):
            self.assertEqual(
                _read_windows_response(2, cast(TextIO, output)),
                "response",
            )

        self.assertEqual(
            output.write.call_args_list,
            [call(query), call(query[3:])],
        )
        output.flush.assert_called_once_with()

    def test_posix_restore_failure_propagates(self) -> None:
        restore_error = FakeTermiosError("restore failed")
        modules, _ = fake_posix_modules(restore_error=restore_error)

        with (
            patch.dict(sys.modules, modules),
            patch("ansi_footer.terminal.sys.platform", "linux"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch("os.write", return_value=len("\033]11;?\007")),
            patch(
                "ansi_footer.terminal._read_posix_response_bytes",
                return_value="\033]11;rgb:0000/0000/0000\007",
            ),
            self.assertRaisesRegex(
                PresentationError,
                "restore failed",
            ) as caught,
        ):
            has_dark_background()

        self.assertIs(caught.exception.__cause__, restore_error)

    def test_posix_restore_failure_preserves_keyboard_interrupt(
        self,
    ) -> None:
        restore_error = OSError("restore failed")
        modules, _ = fake_posix_modules(restore_error=restore_error)
        interrupt = KeyboardInterrupt()

        with (
            patch.dict(sys.modules, modules),
            patch("ansi_footer.terminal.sys.platform", "linux"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch("os.write", return_value=len("\033]11;?\007")),
            patch(
                "ansi_footer.terminal._read_posix_response_bytes",
                side_effect=interrupt,
            ),
            self.assertRaises(KeyboardInterrupt) as caught,
        ):
            has_dark_background()

        self.assertIs(caught.exception, interrupt)
        self.assertEqual(
            getattr(caught.exception, "__notes__"),
            [
                "Terminal input-mode restoration also failed: "
                "terminal input-mode restoration failed: restore failed"
            ],
        )

    def test_posix_cleanup_control_flow_is_not_suppressed(self) -> None:
        restore_error = SystemExit("stop")
        modules, _ = fake_posix_modules(restore_error=restore_error)
        query_error = RuntimeError("query failed")

        with (
            patch.dict(sys.modules, modules),
            patch("ansi_footer.terminal.sys.platform", "linux"),
            patch("ansi_footer.terminal._streams_are_terminals", return_value=True),
            patch("os.write", return_value=len("\033]11;?\007")),
            patch(
                "ansi_footer.terminal._read_posix_response_bytes",
                side_effect=query_error,
            ),
            self.assertRaises(SystemExit) as caught,
        ):
            has_dark_background()

        self.assertIs(caught.exception, restore_error)
        self.assertIs(caught.exception.__context__, query_error)

    def test_ctrl_c_interrupts_background_probe_and_restores_terminal(self) -> None:
        if sys.platform == "win32":
            self.skipTest("PTY terminal restoration is POSIX-specific")

        import pty
        import select
        import termios

        master_fd, slave_fd = pty.openpty()
        attributes_before = termios.tcgetattr(slave_fd)
        received: list[bytes] = []

        def send_ctrl_c() -> None:
            readable, _, _ = select.select([master_fd], [], [], 1)
            if readable:
                received.append(os.read(master_fd, 256))
                os.write(master_fd, _CTRL_C_BYTE)

        sender = threading.Thread(target=send_ctrl_c)
        sender.start()
        try:
            with self.assertRaises(KeyboardInterrupt):
                has_dark_background(
                    input_stream=cast(TextIO, FilenoStream(slave_fd)),
                    output_stream=cast(TextIO, FilenoStream(slave_fd)),
                )
            attributes_after = termios.tcgetattr(slave_fd)
        finally:
            sender.join(timeout=2)
            os.close(master_fd)
            os.close(slave_fd)

        self.assertFalse(sender.is_alive())
        self.assertEqual(received, [b"\033]11;?\x07"])
        self.assertEqual(attributes_after[:3], attributes_before[:3])
        self.assertEqual(attributes_after[4:], attributes_before[4:])
        # macOS sets PENDIN after input arrives; it is queue state, not terminal mode.
        mode_mask = ~getattr(termios, "PENDIN", 0)
        self.assertEqual(
            int(attributes_after[3]) & mode_mask,
            int(attributes_before[3]) & mode_mask,
        )

    def test_parse_background_response_terminated_by_bel(self) -> None:
        self.assertEqual(
            _parse_background_response("\033]11;rgb:0000/8000/ffff\007"),
            (0, 128, 255),
        )

    def test_parse_background_response_terminated_by_st(self) -> None:
        self.assertEqual(
            _parse_background_response("\033]11;rgb:ffff/ffff/ffff\033\\"),
            (255, 255, 255),
        )

    def test_parse_first_background_reply_amid_other_input(self) -> None:
        for terminator in ("\007", "\033\\"):
            reply = f"input\033]11;#123456{terminator}\033]11;#000000\007"
            self.assertEqual(_parse_background_response(reply), (18, 52, 86))

    def test_parse_unknown_response_returns_none(self) -> None:
        self.assertIsNone(_parse_background_response("\033]10;rgb:ffff/ffff/ffff\007"))
