# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check layout invariants across boundaries without a terminal or a clock."""

from itertools import product
from os import terminal_size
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
    Subtotals,
)
from ansi_footer._frame import fit_footer, live_rows, plan_update, recovery_commands
from ansi_footer.segment import cell_width
from ansi_footer.widgets._bars import bar_cells


class LayoutProperties(TestCase):
    def test_requested_percentages_survive_resize_and_tree_prefixes(self) -> None:
        group = Group("Check", show_elapsed=False)
        bar = group.add(
            Progress(
                label="Check lock",
                unit="files",
                total=18687,
                show_percent=True,
                show_eta=False,
                show_elapsed=False,
            )
        )
        for style in (ASCIIStyle(), DEFAULT_STYLE, DarkStyle(), LightStyle()):
            for count, percent in ((1, "0%"), (9000, "48%"), (18687, "100%")):
                bar.update(count)
                for width in (*range(len(percent), 38), *range(36, 23, -1)):
                    line = bar.view(width, style, animation_step=0)[0]
                    child = group.view(width + 2, style, animation_step=0)[1]
                    self.assertLessEqual(cell_width(line), width)
                    self.assertLessEqual(cell_width(child), width + 2)
                    self.assertTrue(child.endswith(line))
                    plain = strip_sequences(line)
                    self.assertTrue(plain.endswith(percent), (width, plain))
                    self.assertEqual("files" in plain, width >= 37)
                    self.assertEqual(f"{count}/18687" in plain, width >= 31)

    def test_partial_cells_round_up_without_growing_the_bar(self) -> None:
        for total in (1, 3, 10, 101, 10**80):
            for current in {0, 1, total // 3, total - 1, total}:
                for width in range(1, 81):
                    solid, head, empty = bar_cells(current, total, width)
                    self.assertEqual(solid + head + empty, width)
                    self.assertEqual(head, 0 < current < total)
                    # The occupied area exceeds the exact fraction by less than a cell.
                    excess = (solid + head) * total - current * width
                    self.assertTrue(0 <= excess < total)

    @patch("ansi_footer.widgets._elapsed.monotonic", return_value=0)
    def test_optional_fields_never_take_the_last_bar_cell(self, _clock: object) -> None:
        bar = Progress(total=10, current=4, show_rate=True).start()
        for width in range(7, 51):
            row = bar.view(width, ASCIIStyle())[0]
            self.assertRegex(row, r"^#+\.*  4/10", (width, row))
            self.assertEqual(cell_width(row), width)

    @patch("ansi_footer.widgets._elapsed.monotonic", return_value=0)
    def test_unknown_total_uses_exact_fits_for_rate_and_time(
        self, _clock: object
    ) -> None:
        counter = Progress(total=None, current=4, show_rate=True).start()
        for expected in ("4", "4 00:00:00", "4   --.-/s 00:00:00"):
            self.assertEqual(counter.view(len(expected), ASCIIStyle()), [expected])

    def test_counter_keeps_the_number_then_the_unit_then_the_label(self) -> None:
        bar = Progress(
            label="Download",
            total=None,
            current=12,
            unit="MiB",
            show_marker=False,
            show_elapsed=False,
        )
        for expected in ("12", "12 MiB", "~ 12 MiB", "D~ 12 MiB", "Download 12 MiB"):
            self.assertEqual(bar.view(len(expected), ASCIIStyle()), [expected])

    def test_sibling_timers_align_even_across_a_day_boundary(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            group = Group(show_elapsed=False).start()
            first = group.add(Progress(total=10, label="A")).start()
            clock.return_value = 86400
            second = group.add(Progress(total=10, label="B")).start()
            first.advance()
            second.advance(7)
            clock.return_value = 86402
            _, a, b = group.view(80, ASCIIStyle())
            self.assertEqual(a.index("00:00:02"), b.index("00:00:02"))
            self.assertTrue(a.endswith("(ETA 9d 00:00:18)"))
            self.assertTrue(b.endswith("00:00:02    (ETA 00:00:01)"))

    def test_reclassification_preserves_work_and_rounds_to_nearest_color(self) -> None:
        style = DarkStyle()
        ok = style.status.success
        for failures in range(6):
            checks = Subtotals(
                total=5, categories={"ok": ok, "bad": style.status.failure}
            )
            checks.advance("ok", 5)
            checks.move("ok", "bad", failures)
            passed = 5 - failures
            self.assertEqual(checks.current, 5)
            self.assertEqual(checks.counts, {"ok": passed, "bad": failures})
            legend = f"✓ {passed}  ✗ {failures}  5/5"
            self.assertEqual(
                strip_sequences(checks.view(len(legend), style)[0]), legend
            )
            for width in range(3, 23):
                row = checks.view(width + 2 + len(legend), style)[0]
                track = row.split("  ", 1)[0]
                self.assertEqual(strip_sequences(track), "━" * width)
                green = (
                    track.split(ok.suffix, 1)[0] if track.startswith(ok.prefix) else ""
                )
                self.assertLessEqual(abs(cell_width(green) - passed * width / 5), 0.5)

    def test_compact_summary_uses_the_exact_number_of_hidden_rows(self) -> None:
        for hidden in (2, 9, 10, 99, 100):
            for visible, summary in (
                (0, str(hidden)),
                (1, f"+{hidden}"),
                (1, f"… {hidden} more rows"),
            ):
                size = terminal_size((len(summary), visible + 3))
                rows = ["a"] * visible + ["b"] * hidden
                self.assertEqual(
                    fit_footer(
                        rows, size.columns, live_rows(size), DEFAULT_STYLE.ellipsis
                    ),
                    ["a"] * visible + [summary],
                )

    def test_recovery_with_unknown_geometry_resets_without_erasing(self) -> None:
        commands = recovery_commands(None, None)
        self.assertEqual(commands, "\030\033[0m\033[r\0338\033[?2026l")

    def test_an_empty_frame_never_reserves_or_paints_rows(self) -> None:
        size = terminal_size((10, 10))
        for previous in ([], ["old"]):
            self.assertIsNone(
                plan_update(
                    [],
                    size,
                    previous=previous,
                    previous_height=size.lines,
                    previous_columns=size.columns,
                )
            )

    def test_only_changed_rows_are_painted_at_a_stable_size(self) -> None:
        size = terminal_size((10, 10))
        rows = list("abcd")
        for changes in product((False, True), repeat=len(rows)):
            current = ["x" if change else row for row, change in zip(rows, changes)]
            update = plan_update(
                current,
                size,
                previous=rows,
                previous_height=size.lines,
                previous_columns=size.columns,
            )
            if not any(changes):
                self.assertIsNone(update)
                continue
            assert update is not None
            self.assertEqual(update.reserve, "")
            for row, (old, new) in enumerate(zip(rows, current), start=7):
                self.assertEqual(f"\033[{row};1H" in update.paint, old != new)
