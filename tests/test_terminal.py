# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from typing import TextIO, cast
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import has_dark_background
from ansi_footer.terminal import _parse_background_response, _read_background_response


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
