# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check estimates supplied alongside progress counts."""

from typing import Any
from unittest import TestCase
from unittest.mock import Mock, patch

from ansi_footer import (
    ASCIIStyle,
    EtaStyle,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    Progress,
    Segment,
    StatusState,
    Text,
)
from ansi_footer.segment import cell_width

CLOCK = "ansi_footer.widgets._elapsed.monotonic"
STYLE = ASCIIStyle()


class ProgressEtaTests(TestCase):
    def test_nested_headings_and_bar_use_one_elapsed_sample(self) -> None:
        class Mirrors(GroupAny):
            pass

        class Download(Progress):
            pass

        for group_type, bar_type in (
            (GroupAny, Progress),
            (Mirrors, Progress),
            (GroupAny, Download),
        ):
            with self.subTest(group=group_type, bar=bar_type):
                root = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
                inner = root.add(
                    group_type("Mirrors", eta_mode=GroupEtaMode.PARALLEL)
                ).start()
                bar = inner.add(bar_type(total=10)).start()
                bar.advance(5)
                with patch.object(
                    bar._elapsed, "elapsed_seconds", side_effect=[2, 7]
                ) as clock:
                    first = root.view(80, STYLE)
                    second = root.view(80, STYLE)
                self.assertEqual(clock.call_count, 2)
                for rows, seconds in ((first, 2), (second, 7)):
                    self.assertEqual(len(rows), 3)
                    for row in rows:
                        self.assertTrue(row.endswith(f"(ETA 00:00:0{seconds})"), row)

    def test_child_overrides_control_what_the_parent_observes(self) -> None:
        class CustomState(Progress):
            @property
            def state(self) -> StatusState:
                return StatusState.PENDING

        class CustomEstimate(Progress):
            def eta_seconds(self) -> float:
                return 3

        group = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
        group.add(CustomState(total=10)).start().advance(eta_seconds=90)
        group.add(CustomEstimate(total=10)).start().advance(eta_seconds=60)
        self.assertEqual(group.eta_seconds(), 3)
        heading, first, second = group.view(80, STYLE)
        self.assertTrue(heading.endswith("(ETA 00:00:03)"))
        self.assertTrue(first.endswith("(ETA 00:01:30)"))
        self.assertTrue(second.endswith("(ETA 00:01:00)"))

    def test_instance_estimate_controls_the_heading_only(self) -> None:
        group = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
        bar = group.add(Progress(total=10, label="A")).start()
        sibling = group.add(Progress(total=10, label="Another")).start()
        bar.advance(eta_seconds=90)
        sibling.advance(eta_seconds=1)
        with patch.object(bar, "eta_seconds", return_value=3) as estimate:
            self.assertEqual(group.eta_seconds(), 3)
            heading, row, other = group.view(80, STYLE)
            self.assertTrue(heading.endswith("(ETA 00:00:03)"))
            self.assertTrue(row.endswith("(ETA 00:01:30)"))
            self.assertEqual(row.index("#"), other.index("#"))
            self.assertEqual(estimate.call_count, 2)

    def test_row_and_group_share_the_estimate_without_changing_the_rate(self) -> None:
        with patch(CLOCK, return_value=0) as clock:
            group = GroupAll("Install", eta_mode=GroupEtaMode.PARALLEL).start()
            bar = group.add(
                Progress(total=100, unit="files", show_rate=True, show_percent=True)
            ).start()
            clock.return_value = 5
            bar.update(25, label="Extract", eta_seconds=42)
            self.assertEqual(bar.eta_seconds(), 42)
            self.assertEqual(group.eta_seconds(), 42)
            heading, row = group.view(100, STYLE)
            self.assertTrue(heading.endswith("(ETA 00:00:42)"))
            self.assertIn("Extract", row)
            self.assertTrue(
                row.endswith("25/100 files  25%    5.0 files/s 00:00:05 (ETA 00:00:42)")
            )

            clock.return_value = 10
            self.assertTrue(bar.view(100, STYLE)[0].endswith("(ETA 00:00:42)"))
            bar.update(25, eta_seconds=None)
            self.assertIsNone(bar.eta_seconds())
            self.assertIsNone(group.eta_seconds())
            for line in group.view(100, STYLE):
                self.assertTrue(line.endswith("(ETA --:--:--)"))
            bar.update(25)
            self.assertEqual(group.eta_seconds(), 30)
            self.assertTrue(bar.view(100, STYLE)[0].endswith("(ETA 00:00:30)"))

    def test_hidden_estimates_still_participate_in_parallel_groups(self) -> None:
        for cls in (GroupAll, GroupAny):
            group = cls("Files", eta_mode=GroupEtaMode.PARALLEL).start()
            first = group.add(Progress(total=10, show_eta=False)).start()
            second = group.add(Progress(total=10)).start()
            first.advance(eta_seconds=42.2)
            second.advance(eta_seconds=10)
            self.assertNotIn("ETA", first.view(70, STYLE)[0])
            self.assertEqual(group.eta_seconds(), 42.2)
            second.advance(eta_seconds=None)
            self.assertEqual(group.eta_seconds(), 42.2)
            self.assertTrue(group.view(70, STYLE)[0].endswith("(ETA 00:00:43)"))

    def test_forecast_does_not_depend_on_the_success_rule(self) -> None:
        for cls in (GroupAll, GroupAny):
            for mode, expected in (
                (GroupEtaMode.PARALLEL, 100),
                (GroupEtaMode.NEXT_COMPLETION, 2),
            ):
                with self.subTest(group=cls.__name__, mode=mode):
                    group = cls("Mirrors", eta_mode=mode).start()
                    fast = group.add(Progress(total=10)).start()
                    slow = group.add(Progress(total=10)).start()
                    fast.advance(eta_seconds=2)
                    slow.advance(eta_seconds=100)
                    self.assertEqual(group.eta_seconds(), expected)
                    fast.finish_as_success()
                    self.assertEqual(group.eta_seconds(), 100)
                    with self.assertRaises(RuntimeError):
                        group.finish()
                    slow.finish_as_failure()
                    self.assertEqual(group.eta_seconds(), 0)
                    group.finish()
                    self.assertIsNone(group.eta_seconds())

    def test_advance_resumes_automatic_estimation_and_respects_task_state(self) -> None:
        with patch(CLOCK, return_value=0) as clock:
            bar = Progress(total=10, label="Read")
            bar.update(2, eta_seconds=30)
            self.assertIsNone(bar.eta_seconds())
            self.assertNotIn("ETA", bar.view(60, STYLE)[0])
            bar.start()
            self.assertEqual(bar.eta_seconds(), 30)
            clock.return_value = 2
            bar.advance(2)
            self.assertEqual(bar.eta_seconds(), 6)
            bar.advance(6, eta_seconds=12)
            self.assertEqual(bar.eta_seconds(), 0)
            bar.finish_as_success()
            self.assertIsNone(bar.eta_seconds())
            self.assertNotIn("ETA", bar.view(60, STYLE)[0])
            with self.assertRaises(RuntimeError):
                bar.update(10, eta_seconds=1)

    def test_estimate_can_arrive_before_the_total(self) -> None:
        bar = Progress(total=None, unit="files", show_elapsed=False).start()
        bar.update(25, eta_seconds=0.1)
        self.assertTrue(bar.view(40, STYLE)[0].endswith("(ETA 00:00:01)"))
        self.assertEqual(bar.view(8, STYLE), ["25 files"])
        bar.set_total(100)
        self.assertEqual(bar.eta_seconds(), 0.1)
        self.assertTrue(bar.view(40, STYLE)[0].endswith("(ETA 00:00:01)"))

    def test_unknown_total_keeps_rate_and_elapsed_in_place_on_finish(self) -> None:
        with patch(CLOCK, return_value=0) as clock:
            bar = Progress(total=None, unit="files", show_rate=True).start()
            clock.return_value = 2
            bar.advance(4, eta_seconds=86401)
            elapsed = "4 files 00:00:02"
            with_rate = "4 files    2.0 files/s 00:00:02"
            eta = " (ETA 1d 00:00:01)"
            self.assertEqual(bar.view(31, STYLE), [with_rate])
            self.assertEqual(bar.view(34, STYLE), [elapsed + eta])
            self.assertEqual(bar.view(49, STYLE), [with_rate + eta])

            bar.finish_as_success()
            self.assertEqual(bar.view(31, STYLE), [with_rate])
            self.assertEqual(bar.view(34, STYLE), [elapsed])
            self.assertEqual(bar.view(49, STYLE), [with_rate])

    def test_invalid_update_leaves_label_count_and_eta_untouched(self) -> None:
        bar = Progress(total=10, label="First", show_elapsed=False).start()
        bar.update(2, eta_seconds=4)
        original = bar.view(60, STYLE, animation_step=0)
        callback = Mock()
        invalid: tuple[Any, ...] = (True, "5", callback)
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(TypeError):
                bar.update(3, label="New", eta_seconds=value)
        callback.assert_not_called()
        for value in (-1, float("inf"), float("-inf"), float("nan"), 10**400):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bar.advance(eta_seconds=value)
        with self.assertRaises(ValueError):
            bar.update(11, label="New", eta_seconds=1)
        self.assertEqual(bar.view(60, STYLE, animation_step=0), original)

    def test_multiday_estimate_reserves_cells_after_interruption(self) -> None:
        bar = Progress(total=10, label="Test", show_elapsed=False).start()
        bar.update(2, eta_seconds=86400.5)
        for width in range(65):
            self.assertLessEqual(cell_width(bar.view(width, STYLE)[0]), width)
        row = bar.view(64, STYLE)[0]
        self.assertTrue(row.endswith("(ETA 1d 00:00:01)"))
        bar.finish_as_interrupted()
        self.assertIsNone(bar.eta_seconds())
        self.assertEqual(bar.view(64, STYLE)[0], "!" + row[1:].split(" (ETA")[0])

    def test_group_reserves_the_last_drawn_duration_with_the_current_style(
        self,
    ) -> None:
        wide = ASCIIStyle(eta=EtaStyle(Segment("<"), Segment("剩余"), Segment(">")))
        with patch(CLOCK, return_value=0) as clock:
            group = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
            child = group.add(Progress(total=100)).start()
            clock.return_value = 5
            child.update(1, eta_seconds=12 * 86400 + 0.1)
            running = group.view(72, STYLE)[0]
            self.assertTrue(running.endswith("00:00:05 (ETA 12d 00:00:01)"))
            # A query without a draw must not change the occupied columns.
            child.update(2, eta_seconds=1)
            self.assertEqual(group.eta_seconds(), 1)
            child.finish_as_interrupted()
            group.finish()

            self.assertIsNone(group.eta_seconds())
            final = group.view(72, STYLE)[0]
            self.assertEqual(final, "!" + running[1:].split(" (ETA")[0])
            resized = group.view(60, wide)[0]
            self.assertTrue(resized.endswith("00:00:05"))
            self.assertEqual(
                cell_width(resized), 60 - cell_width(" <剩余 12d 00:00:01>")
            )
            self.assertEqual(group.view(20, wide)[0], "! Tests     00:00:05")

    def test_failed_child_view_preserves_the_previous_heading_widths(self) -> None:
        with patch(CLOCK, return_value=0) as clock:
            root = GroupAll("Tests", eta_mode=GroupEtaMode.PARALLEL).start()
            group = root.add(
                GroupAny("Mirrors", eta_mode=GroupEtaMode.PARALLEL)
            ).start()
            bar = group.add(Progress(total=10)).start()
            note = group.add(Text("Details"))
            clock.return_value = 5
            bar.advance(eta_seconds=12 * 86400)
            before = root.view(60, STYLE)
            bar.advance(eta_seconds=1)
            with patch.object(note, "view", side_effect=RuntimeError("unavailable")):
                with self.assertRaisesRegex(RuntimeError, "unavailable"):
                    root.view(60, STYLE)

            bar.finish_as_success()
            group.finish()
            root.finish()
            after = root.view(60, STYLE)
            for index in (0, 1):
                self.assertTrue(before[index].endswith("00:00:05 (ETA 12d 00:00:00)"))
                self.assertEqual(
                    after[index].index("00:00:05"), before[index].index("00:00:05")
                )
