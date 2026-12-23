# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check task activation separately from updates, rendering and completion."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    DarkStyle,
    Group,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    LightStyle,
    Progress,
    Segment,
    Slot,
    Status,
    StatusState,
)

CLOCK = "ansi_footer.widgets._elapsed.monotonic"


class PendingTests(TestCase):
    def test_all_task_rows_wait_for_start_and_keep_the_marker_column(self) -> None:
        for style in (DEFAULT_STYLE, DarkStyle(), LightStyle(), ASCIIStyle()):
            glyph = "o" if isinstance(style, ASCIIStyle) else "•"
            marker = replace(style.tree.branch, text=glyph)
            self.assertEqual(style.status.pending, marker)
            for task in (
                Status("Task"),
                Progress(label="Task", total=2),
                Progress(label="Task", total=None),
                Group("Task"),
                GroupAll("Task"),
                GroupAny("Task"),
            ):
                with self.subTest(style=type(style), task=type(task)):
                    expected = task.view(72, style)
                    self.assertTrue(expected[0].startswith(marker.render() + " Task"))
                    self.assertEqual(task.view(72, style, animation_step=5), expected)
                    self.assertEqual(task.view(72, style), expected)
                    self.assertIs(task.state, StatusState.PENDING)
                    self.assertIs(task.start(), task)
                    self.assertIs(task.state, StatusState.RUNNING)
                    first = style.status.running[0].render() + " Task"
                    self.assertTrue(task.view(72, style)[0].startswith(first))

    def test_pending_marker_supports_formatting_and_width_validation(self) -> None:
        bold = ("\033[1m", "\033[0m")
        style = DEFAULT_STYLE.status.with_format(pending=bold)
        self.assertEqual(style.pending.render(), "\033[1m•\033[0m")
        self.assertEqual(style.running, DEFAULT_STYLE.status.running)
        with self.assertRaises(ValueError):
            replace(style, pending=Segment("••"))

    def test_preparing_a_tree_does_not_start_the_clock(self) -> None:
        with patch(CLOCK) as clock:
            root = Group("Plan")
            slot = root.add(Slot())
            child = slot.set(Status("Waiting"))
            root.update("Install")
            child.update("Verify")
            self.assertEqual(root.view(80, DEFAULT_STYLE), ["• Install", "╰ • Verify"])
            clock.assert_not_called()
            clock.return_value = 10
            root.start()
            clock.return_value = 15
            self.assertTrue(root.view(80, DEFAULT_STYLE)[0].endswith("00:00:05"))
            self.assertIs(child.state, StatusState.PENDING)
            child.start()
            clock.return_value = 18
            with self.assertRaises(RuntimeError):
                child.start()
            child.finish_as_success()
            clock.return_value = 25
            root.finish_as_success()
            header, row = root.view(80, DEFAULT_STYLE)
            self.assertTrue(header.endswith("00:00:15"))
            self.assertTrue(row.startswith("╰ ✓ Verify"))
            self.assertTrue(row.endswith("00:00:03"))
            with self.assertRaises(RuntimeError):
                child.start()
            with self.assertRaises(RuntimeError):
                root.start()

    def test_start_excludes_waiting_and_prepared_counts_from_rate_and_eta(self) -> None:
        with patch(CLOCK, return_value=0) as clock:
            bar = Progress(label="Read", total=None, unit="MiB", show_rate=True)
            bar.update(30, label="Download")
            bar.advance(10)
            self.assertEqual(bar.view(80, ASCIIStyle()), ["o Download 40 MiB"])
            bar.set_total(100)
            waiting = bar.view(80, ASCIIStyle())[0]
            self.assertTrue(waiting.endswith("40/100 MiB"))
            self.assertIsNone(bar.eta_seconds())
            clock.assert_not_called()
            clock.return_value = 10
            bar.start()
            running = bar.view(80, ASCIIStyle(), animation_step=1)[0]
            self.assertTrue(running.startswith("/" + waiting[1:]))
            self.assertIsNone(bar.eta_seconds())
            clock.return_value = 15
            bar.advance(20)
            self.assertEqual(bar.eta_seconds(), 10)
            self.assertTrue(
                bar.view(80, ASCIIStyle())[0].endswith(
                    "4.0 MiB/s 00:00:05 (ETA 00:00:10)"
                )
            )

    def test_aggregate_cannot_finish_while_a_child_is_pending(self) -> None:
        for cls in (GroupAll, GroupAny):
            with self.subTest(group=cls.__name__):
                group = cls("Tasks", eta_mode=GroupEtaMode.PARALLEL)
                done = group.add(Status("Cached"))
                done.finish_as_success()
                queued = group.add(Progress(label="Next", total=1, current=1))
                self.assertEqual(group.view(70, DEFAULT_STYLE)[0], "• Tasks")
                group.start()
                self.assertIsNone(queued.eta_seconds())
                self.assertIsNone(group.eta_seconds())
                with self.assertRaises(RuntimeError):
                    group.finish()
                queued.finish_as_interrupted()
                self.assertEqual(group.eta_seconds(), 0)
                group.finish()
                expected = (
                    StatusState.INTERRUPTED if cls is GroupAll else StatusState.SUCCESS
                )
                self.assertIs(group.state, expected)
                self.assertNotIn("00:00:00", queued.view(60, DEFAULT_STYLE)[0])
                with self.assertRaises(RuntimeError):
                    queued.start()
