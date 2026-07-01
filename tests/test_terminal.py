# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from unittest import TestCase
from unittest.mock import patch

from ansi_footer import has_dark_background
from ansi_footer.terminal import _parse_background_response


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

    def test_timeout_must_be_non_negative(self) -> None:
        with self.assertRaises(ValueError):
            has_dark_background(timeout=-0.01)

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
