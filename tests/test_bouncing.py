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
    Group,
    LightStyle,
    Segment,
    Status,
    StatusStyle,
)
from ansi_footer.segment import cell_width
from examples.bouncing import Bouncing, run_cleanup, track


class BouncingTests(TestCase):
    def test_resize_keeps_the_label_and_spinner_aligned_with_a_sibling(self) -> None:
        for style in (ASCIIStyle(), DEFAULT_STYLE, DarkStyle(), LightStyle()):
            group = Group("Install").start()
            group.add(Status("Check")).start()
            group.add(Bouncing("Clean up")).start()
            branch, last = style.tree.branch.render(), style.tree.last.render()
            frames = style.status.running
            for step, width in enumerate((25, 26, 27, 28, 29, 28, 27, 26, 25)):
                with self.subTest(style=type(style).__name__, step=step, width=width):
                    _, first, row = group.view(width + 2, style, animation_step=step)
                    marker = frames[step % len(frames)].render()
                    self.assertTrue(first.startswith(f"{branch}{marker} Check "))
                    self.assertTrue(row.startswith(f"{last}{marker} Clean up "))
                    self.assertEqual(cell_width(row), width + 2)
                    self.assertEqual(style.progress.filled.text in row, width >= 28)

    def test_standalone_spinner_continues_across_layouts(self) -> None:
        activity = Bouncing("Clean up")
        activity.start()
        for width, marker in zip((28, 27, 28, 27, 28), "|/-\\|"):
            (row,) = activity.view(width, ASCIIStyle())
            self.assertTrue(row.startswith(f"{marker} Clean up "))

    def test_time_sets_the_position_across_refresh_steps_and_resizes(self) -> None:
        style = ASCIIStyle()
        with patch("examples.bouncing.monotonic", return_value=10) as now:
            activity = Bouncing("Clean up")
            self.assertEqual(activity.view(44, style), ["o Clean up"])
            activity.start()
            for second, left in enumerate((0, 10, 20, 10, 0)):
                now.return_value = 10 + second
                for step in (0, second * 5, second * 30):
                    marker = style.status.running[step % len(style.status.running)].text
                    for width, start in ((24, left), (8, left // 5)):
                        row = activity.view(20 + width, style, animation_step=step)
                        cells = "." * start + "####" + "." * (width - start - 4)
                        self.assertEqual(
                            row, [f"{marker} Clean up {cells} 00:00:0{second}"]
                        )

    def test_heads_only_appear_at_the_boundary_with_empty_cells(self) -> None:
        for style in (DEFAULT_STYLE, DarkStyle(), LightStyle()):
            for second, expected in enumerate(("━━━╸────", "──╺━━╸──", "────╺━━━")):
                row = track(8, second, style.progress)
                self.assertEqual(strip_sequences(row), expected)
                self.assertEqual(cell_width(row), 8)
                if second < 2:
                    self.assertIn(style.progress.head.render(), row)

    def test_wide_marker_label_and_delimiters_count_toward_the_threshold(self) -> None:
        style = ASCIIStyle(
            status=StatusStyle(
                pending=Segment(".."),
                running=(Segment(">>"), Segment("<<")),
                success=Segment("OK"),
                failure=Segment("XX"),
                interrupted=Segment("!!"),
            ),
            progress=replace(
                ASCIIStyle().progress, open=Segment("["), close=Segment("]")
            ),
        )
        with (
            patch("examples.bouncing.monotonic", return_value=0),
            patch("ansi_footer.widgets._elapsed.monotonic", return_value=0),
        ):
            activity = Bouncing("清理")
            activity.start()
            status = Status("清理").start()
            self.assertEqual(activity.view(27, style), [">> 清理 [####....] 00:00:00"])
            for columns in range(27):
                self.assertEqual(
                    activity.view(columns, style, animation_step=2),
                    status.view(columns, style, animation_step=2),
                )

    def test_cleanup_excludes_queue_time_and_records_each_outcome(self) -> None:
        style = ASCIIStyle()
        for error, marker in (
            (None, "+"),
            (OSError("cleanup failed"), "-"),
            (KeyboardInterrupt(), "!"),
        ):
            with (
                self.subTest(marker=marker),
                patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as now,
                patch("examples.bouncing.monotonic", now),
            ):
                activity = Bouncing("Clean up")
                now.return_value = 1
                self.assertEqual(activity.view(28, style), ["o Clean up"])

                def work() -> None:
                    self.assertEqual(
                        activity.view(28, style), ["| Clean up ####.... 00:00:00"]
                    )
                    now.return_value = 6
                    if error is not None:
                        raise error

                if error is None:
                    run_cleanup(activity, work)
                else:
                    with self.assertRaises(type(error)) as raised:
                        run_cleanup(activity, work)
                    self.assertIs(raised.exception, error)
                now.return_value = 12
                self.assertEqual(
                    activity.view(28, style),
                    [f"{marker} Clean up          00:00:05"],
                )
