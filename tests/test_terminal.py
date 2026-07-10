# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
import sys
import threading
from types import ModuleType
from typing import TextIO, cast
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import has_dark_background
from ansi_footer.terminal import (
    _CTRL_C_BYTE,
    _CTRL_C_CHARACTER,
    _parse_background_response,
    _read_background_response,
    _read_posix_response_bytes,
    _read_windows_response_characters,
)


class FilenoStream:
    def __init__(self, file_descriptor: int) -> None:
        self._file_descriptor = file_descriptor

    def fileno(self) -> int:
        return self._file_descriptor


class TerminalTests(TestCase):
    def test_has_dark_background_returns_fallback_when_query_fails(self) -> None:
        with patch("ansi_footer.terminal._query_background_color", return_value=None):
            self.assertFalse(has_dark_background(fallback=False))

    def test_has_dark_background_returns_fallback_when_query_raises(self) -> None:
        with patch("ansi_footer.terminal._query_background_color", side_effect=OSError):
            self.assertTrue(has_dark_background(fallback=True))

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

    def test_timeout_must_be_non_negative(self) -> None:
        with self.assertRaises(ValueError):
            has_dark_background(timeout=-0.01)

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

    def test_parse_unknown_response_returns_none(self) -> None:
        self.assertIsNone(_parse_background_response("\033]10;rgb:ffff/ffff/ffff\007"))
