# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check the custom activity example with a fixed clock."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from wcwidth import strip_sequences

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    DarkStyle,
    LightStyle,
    Segment,
    Status,
)
from ansi_footer.segment import cell_width
from examples.bouncing import Bouncing, track


class BouncingTests(TestCase):
    def test_time_sets_the_position_across_refresh_steps_and_resizes(self) -> None:
        with patch("examples.bouncing.monotonic", return_value=10) as now:
            activity = Bouncing("Clean up")
            for second, left in enumerate((0, 10, 20, 10, 0)):
                now.return_value = 10 + second
                for step in (0, second * 5, second * 30):
                    for width, start in ((24, left), (8, left // 5)):
                        row = activity.view(
                            18 + width, ASCIIStyle(), animation_step=step
                        )
                        cells = "." * start + "####" + "." * (width - start - 4)
                        self.assertEqual(row, [f"Clean up {cells} 00:00:0{second}"])

    def test_heads_only_appear_at_the_boundary_with_empty_cells(self) -> None:
        for style in (DEFAULT_STYLE, DarkStyle(), LightStyle()):
            for second, expected in enumerate(("━━━╸────", "──╺━━╸──", "────╺━━━")):
                row = track(8, second, style.progress)
                self.assertEqual(strip_sequences(row), expected)
                self.assertEqual(cell_width(row), 8)
                if second < 2:
                    self.assertIn(style.progress.head.render(), row)

    def test_wide_label_and_custom_delimiters_count_toward_the_threshold(self) -> None:
        style = ASCIIStyle(
            progress=replace(
                ASCIIStyle().progress, open=Segment("["), close=Segment("]")
            )
        )
        with (
            patch("examples.bouncing.monotonic", return_value=0),
            patch("ansi_footer.widgets._elapsed.monotonic", return_value=0),
        ):
            activity = Bouncing("清理")
            status = Status("清理")
            self.assertEqual(activity.view(24, style), ["清理 [####....] 00:00:00"])
            for columns in range(24):
                self.assertEqual(
                    activity.view(columns, style, animation_step=2),
                    status.view(columns, style, animation_step=2),
                )

    def test_recorded_outcomes_replace_the_track_and_freeze_the_clock(self) -> None:
        for outcome, marker in (
            ("success", "+"),
            ("failure", "-"),
            ("interrupted", "!"),
        ):
            with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as now:
                activity = Bouncing("Clean up")
                now.return_value = 5
                getattr(activity.status, f"finish_as_{outcome}")()
                now.return_value = 12
                self.assertEqual(
                    activity.view(32, ASCIIStyle()),
                    [f"{marker} Clean up              00:00:05"],
                )
