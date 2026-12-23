# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check byte formatting independently of transfer measurements."""

from unittest import TestCase
from unittest.mock import patch

from wcwidth import strip_sequences

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    DarkStyle,
    Group,
    LightStyle,
    Progress,
    Segment,
    StatusState,
)
from ansi_footer.segment import cell_width

MIB = 1024**2


class ByteProgressTests(TestCase):
    def test_resumed_transfer_measures_only_new_bytes(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as now:
            bar = Progress(
                label="Download",
                total=1000 * MIB,
                current=500 * MIB,
                scale_bytes=True,
                show_percent=True,
                show_rate=True,
                show_elapsed=False,
            )
            now.return_value = 2
            bar.advance(20 * MIB)
            self.assertEqual(bar.current, 520 * MIB)
            self.assertEqual(bar.total, 1000 * MIB)
            self.assertEqual(bar.eta_seconds(), 48)
            self.assertEqual(
                bar.view(80, ASCIIStyle(), animation_step=0),
                [
                    "| Download ##########........  520.0/1000.0 MiB  52%   10.0 MiB/s (ETA 00:00:48)"
                ],
            )
            bar.finish_as_success()
            now.return_value = 99
            self.assertIsNone(bar.eta_seconds())
            self.assertTrue(bar.view(80, ASCIIStyle())[0].endswith("10.0 MiB/s"))

    def test_rounded_quantities_do_not_control_fill_percentage_or_outcome(self) -> None:
        bar = Progress(
            total=15_944_025,
            current=7_972_012,
            scale_bytes=True,
            show_percent=True,
            show_eta=False,
            show_elapsed=False,
        )
        for count, display, percent in (
            (7_972_012, "7.6/15.2 MiB", 49),
            (7_972_013, "7.6/15.2 MiB", 50),
            (15_944_024, "15.2/15.2 MiB", 99),
            (15_944_025, "15.2/15.2 MiB", 100),
        ):
            bar.update(count)
            line = bar.view(40, DEFAULT_STYLE)[0]
            self.assertIn(display, line)
            self.assertTrue(line.endswith(f" {percent:3}%"))
            self.assertEqual("╸" in line, count < 15_944_025)
            self.assertIs(bar.state, StatusState.RUNNING)

    def test_unknown_total_switches_scale_without_resetting_speed(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as now:
            bar = Progress(
                total=None, scale_bytes=True, show_rate=True, show_elapsed=False
            )
            self.assertEqual(bar.view(3, ASCIIStyle()), ["0 B"])
            bar.update(1023)
            self.assertEqual(bar.view(6, ASCIIStyle()), ["1023 B"])
            bar.advance()
            self.assertEqual(bar.view(7, ASCIIStyle()), ["1.0 KiB"])
            self.assertEqual(bar.view(6, ASCIIStyle()), ["~"])
            now.return_value = 2
            bar.update(MIB // 2)
            self.assertIn("256.0 KiB/s", bar.view(50, ASCIIStyle())[0])
            bar.set_total(2 * MIB)
            self.assertEqual(bar.eta_seconds(), 6)
            row = bar.view(60, ASCIIStyle())[0]
            self.assertIn("0.5/2.0 MiB", row)
            self.assertIn("(ETA 00:00:06)", row)

    def test_large_integer_counts_need_no_float_conversion(self) -> None:
        total = 10**400 * 1024**8
        bar = Progress(
            total=total,
            current=total - 1,
            scale_bytes=True,
            show_percent=True,
            show_elapsed=False,
            show_eta=False,
        )
        self.assertTrue(
            bar.view(850, ASCIIStyle())[0].endswith(f"/{10**400}.0 YiB  99%")
        )

    def test_byte_mode_is_explicit(self) -> None:
        ordinary = Progress(
            total=2048, current=1024, unit="B", show_elapsed=False, show_eta=False
        )
        self.assertEqual(ordinary.view(13, ASCIIStyle()), ["# 1024/2048 B"])
        for unit in ("B", Segment("files")):
            with self.assertRaises(ValueError):
                Progress(total=1024, unit=unit, scale_bytes=True)

    def test_mixed_siblings_keep_scaled_units_and_align_their_tracks(self) -> None:
        group = Group("Transfers", show_elapsed=False)
        group.add(
            Progress(label="Archive", current=MIB, total=3 * MIB, scale_bytes=True)
        )
        group.add(
            Progress(
                label="Index", current=1, total=3, unit="entries", show_percent=True
            )
        )
        for style in (ASCIIStyle(), DEFAULT_STYLE, DarkStyle(), LightStyle()):
            for width in range(3, 85):
                _, first, second = group.view(width, style, animation_step=0)
                self.assertLessEqual(cell_width(first), width)
                self.assertLessEqual(cell_width(second), width)
                a, b = strip_sequences(first), strip_sequences(second)
                if "/" in a:
                    self.assertIn("1.0/3.0 MiB", a)
                if width >= 5:
                    self.assertIn("33%", b)
                if width >= 15:
                    for glyph in (
                        style.progress.filled.text,
                        style.progress.head.text,
                        style.progress.empty.text,
                    ):
                        self.assertEqual(a.find(glyph), b.find(glyph), (width, a, b))
