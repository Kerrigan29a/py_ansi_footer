# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from unittest import TestCase

from ansi_footer._color import is_dark_color, parse_color


class ColorTests(TestCase):
    def test_parse_rgb_color(self) -> None:
        self.assertEqual(parse_color("rgb:0000/8000/ffff"), (0, 128, 255))
        self.assertEqual(parse_color("rgb:f/80/000"), (255, 128, 0))

    def test_parse_short_hex_color(self) -> None:
        self.assertEqual(parse_color("#102030"), (16, 32, 48))

    def test_parse_long_hex_color(self) -> None:
        self.assertEqual(parse_color("#00008000ffff"), (0, 128, 255))

    def test_parse_unknown_color_returns_none(self) -> None:
        self.assertIsNone(parse_color("not-a-color"))

    def test_dark_detection_uses_hsl_lightness_threshold(self) -> None:
        self.assertTrue(is_dark_color((127, 127, 127)))
        self.assertFalse(is_dark_color((128, 128, 128)))
        self.assertTrue(is_dark_color((254, 0, 70)))
        self.assertFalse(is_dark_color((0, 70, 255)))
