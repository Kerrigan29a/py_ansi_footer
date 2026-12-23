# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Subtotals count items once and allocate each cell to a single result."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest import TestCase

from wcwidth import strip_sequences

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    DarkStyle,
    Group,
    LightStyle,
    Progress,
    Segment,
    Slot,
    Subtotals,
)
from ansi_footer.segment import cell_width


class SubtotalsTests(TestCase):
    def test_move_after_completion_keeps_counts_and_bar_aligned(self) -> None:
        checks = Subtotals(total=12, categories={"ok": "✓", "failed": "✗"})
        checks.advance("ok", 10)
        checks.advance("failed", 2)
        for failed in (2, 1, 0):
            self.assertEqual(checks.current, checks.total)
            self.assertEqual(checks.counts, {"ok": 12 - failed, "failed": failed})
            self.assertEqual(
                checks.view(40, DEFAULT_STYLE),
                ["━" * 21 + f"  ✓ {12 - failed}  ✗  {failed}  12/12"],
            )
            if failed:
                checks.move("failed", "ok")

    def test_three_colors_share_the_same_stroke_and_leave_pending_items_empty(
        self,
    ) -> None:
        for style in (DarkStyle(), LightStyle()):
            ok = style.status.success
            skipped = style.status.interrupted
            failed = style.status.failure
            checks = Subtotals(
                total=8, categories={"ok": ok, "skipped": skipped, "failed": failed}
            )
            checks.advance("failed")
            checks.advance("skipped", 2)
            checks.advance("ok", 3)
            row = checks.view(28, style)[0]
            self.assertEqual(strip_sequences(row), "━━━━━╸──  ✓ 3  ! 2  ✗ 1  6/8")
            for marker, cells in ((ok, "━━━"), (skipped, "━━"), (failed, "╸")):
                self.assertIn(marker.prefix + cells + marker.suffix, row)
                self.assertIn(marker.render(), row)

            checks.move("failed", "ok")
            row = checks.view(28, style)[0]
            self.assertNotIn(failed.prefix, row)
            self.assertIn(skipped.prefix + "━╸" + skipped.suffix, row)
            self.assertEqual(strip_sequences(row), "━━━━━╸──  ✓ 4  ! 2  ✗ 0  6/8")

    def test_head_matches_progress_even_when_categories_round_to_zero_cells(
        self,
    ) -> None:
        style = ASCIIStyle()
        head = Segment(">", "\033[1m", "\033[0m")
        style = replace(style, progress=replace(style.progress, head=head))
        checks = Subtotals(total=100, categories={"ok": "+", "failed": "-"})
        bar = Progress(total=100, show_elapsed=False, show_eta=False)
        # Both rows have five bar cells after reserving their different legends.
        for current in range(101):
            if current:
                checks.advance("failed" if current == 1 else "ok")
                bar.advance()
            row = checks.view(28, style)[0]
            self.assertEqual(cell_width(row), 28)
            self.assertEqual(
                row.split(" ", 1)[0], bar.view(13, style)[0].split(" ", 1)[0], current
            )
            self.assertEqual(row.count(head.render()), int(0 < current < 100))

    def test_arbitrary_category_order_wide_markers_and_custom_delimiters(self) -> None:
        markers = {"first": "A", "second": "界", "third": "C", "last": "D"}
        checks = Subtotals(total=7, categories=markers)
        markers.clear()
        checks.advance("last", 3)
        checks.advance("first")
        checks.advance("second", 2)
        checks.advance("third")
        checks.counts.clear()
        style = ASCIIStyle()
        style = replace(
            style,
            progress=replace(style.progress, open=Segment("["), close=Segment("]")),
        )
        group = Group()
        group.add(Slot()).set(checks)
        row = group.view(40, style)[1]
        self.assertEqual(row, ". [##########]  A 1  界 2  C 1  D 3  7/7")
        self.assertEqual(cell_width(row), 40)

    def test_rounding_and_short_terminals(self) -> None:
        checks = Subtotals(total=3, categories={"ok": "+", "failed": "-"})
        checks.advance("ok")
        checks.advance("failed")
        style = ASCIIStyle()
        self.assertEqual(checks.view(0, style), [""])
        self.assertEqual(checks.view(1, style), ["~"])
        self.assertEqual(checks.view(2, style), ["~"])
        self.assertEqual(checks.view(3, style), ["2/3"])
        self.assertEqual(checks.view(14, style), ["+ 1  - 1  2/3"])
        self.assertEqual(checks.view(17, style), ["+ 1  - 1  2/3"])
        self.assertEqual(checks.view(25, style), ["#######...  + 1  - 1  2/3"])
        for columns in range(100):
            line = checks.view(columns, style)[0]
            self.assertLessEqual(cell_width(line), columns)
            if columns >= 18:
                self.assertEqual(cell_width(line), columns)

    def test_empty_batch_and_invalid_categories(self) -> None:
        checks = Subtotals(total=0, categories={"ok": "+"})
        self.assertEqual(checks.view(20, ASCIIStyle()), ["+ 0  0/0"])
        with self.assertRaises(ValueError):
            checks.advance("ok")
        with self.assertRaises(ValueError):
            Subtotals(total=-1, categories={"ok": "+"})
        with self.assertRaises(TypeError):
            Subtotals(total=True, categories={"ok": "+"})
        with self.assertRaises(ValueError):
            Subtotals(total=1, categories={})
        with self.assertRaises(ValueError):
            Subtotals(total=1, categories={"empty": ""})

    def test_invalid_moves_and_advances_leave_counts_intact(self) -> None:
        checks = Subtotals(total=4, categories={"ok": "+", "failed": "-"})
        checks.advance("failed", 2)
        with self.assertRaises(KeyError):
            checks.advance("missing")
        with self.assertRaises(KeyError):
            checks.move("failed", "missing")
        with self.assertRaises(ValueError):
            checks.move("failed", "ok", 3)
        with self.assertRaises(ValueError):
            checks.advance("ok", 3)
        with self.assertRaises(ValueError):
            checks.move("ok", "failed", -1)
        with self.assertRaises(TypeError):
            checks.advance("ok", True)
        self.assertEqual(checks.counts, {"ok": 0, "failed": 2})

    def test_workers_can_reclassify_while_reading_snapshots(self) -> None:
        checks = Subtotals(total=1000, categories={"ok": "+", "failed": "-"})
        checks.advance("failed", checks.total)

        def retry_batch() -> None:
            for _ in range(250):
                checks.move("failed", "ok")
                self.assertEqual(sum(checks.counts.values()), checks.total)

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(retry_batch) for _ in range(4)]
            for job in jobs:
                job.result()
        self.assertEqual(checks.counts, {"ok": checks.total, "failed": 0})
