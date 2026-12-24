# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check widget updates and observations that invoke application code."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase

from ansi_footer import (
    DEFAULT_STYLE,
    Group,
    GroupAll,
    GroupEtaMode,
    Progress,
    Status,
    StatusState,
    Style,
    Text,
)


class LabelTests(TestCase):
    def test_slow_conversion_leaves_the_previous_message_readable(self) -> None:
        entered = Event()
        release = Event()

        class Label:
            def __str__(self) -> str:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("label conversion stalled")
                return "New"

        for item in (Text("Old"), Status("Old"), Group("Old"), GroupAll("Old")):
            with (
                self.subTest(widget=type(item).__name__),
                ThreadPoolExecutor(2) as pool,
            ):
                entered.clear()
                release.clear()
                update = pool.submit(item.update, Label())
                try:
                    self.assertTrue(entered.wait(3))
                    view = pool.submit(item.view, 60, DEFAULT_STYLE)
                    self.assertIn("Old", view.result(2)[0])
                finally:
                    release.set()
                update.result()
                self.assertIn("New", item.view(60, DEFAULT_STYLE)[0])

    def test_finished_tasks_skip_custom_conversions(self) -> None:
        class Unused:
            def __str__(self) -> str:
                raise AssertionError("converted a label for a closed task")

        for item in (Status(), Group()):
            item.finish_as_success()
            with self.assertRaises(RuntimeError):
                item.update(Unused())
        bar = Progress(total=10)
        bar.finish_as_failure()
        with self.assertRaises(RuntimeError):
            bar.update(1, label=Unused())

    def test_group_can_finish_during_label_conversion(self) -> None:
        group = Group("Original")

        class Label:
            def __str__(self) -> str:
                group.finish_as_success()
                return "Changed"

        with self.assertRaises(RuntimeError):
            group.update(Label())
        self.assertIn("Original", group.view(60, DEFAULT_STYLE)[0])


class ObservationTests(TestCase):
    def test_finish_leaves_reads_available_but_excludes_competing_changes(self) -> None:
        group = GroupAll("Before", show_elapsed=False).start()
        entered = Event()
        release = Event()

        class Child:
            @property
            def state(self) -> StatusState:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("child observation stalled")
                return StatusState.SUCCESS

            def view(
                self, columns: int, style: Style, *, animation_step: int | None = None
            ) -> list[str]:
                return ["Child"]

        group.add(Child())
        with ThreadPoolExecutor(2) as pool:
            finish = pool.submit(group.finish)
            try:
                self.assertTrue(entered.wait(2))
                rows = pool.submit(group.view, 50, DEFAULT_STYLE).result(2)
                self.assertIn("Before", rows[0])
                self.assertIsNone(pool.submit(group.eta_seconds).result(2))
                with self.assertRaises(RuntimeError):
                    group.add(Status("Late"))
                with self.assertRaises(RuntimeError):
                    group.update("Late")
                with self.assertRaises(RuntimeError):
                    group.finish()
            finally:
                release.set()
            finish.result()
        self.assertIs(group.state, StatusState.SUCCESS)
        self.assertEqual(len(group.view(50, DEFAULT_STYLE)), 2)

    def test_child_observations_can_wait_for_a_parent_update(self) -> None:
        group = GroupAll("Before", eta_mode=GroupEtaMode.PARALLEL).start()

        class Child:
            @property
            def state(self) -> StatusState:
                pool.submit(group.update, "State").result(2)
                return StatusState.RUNNING

            def eta_seconds(self) -> int:
                pool.submit(group.update, "Estimate").result(2)
                return 4

            def view(
                self, columns: int, style: Style, *, animation_step: int | None = None
            ) -> list[str]:
                return ["Child"]

        group.add(Child())
        with ThreadPoolExecutor(1) as pool:
            first = group.view(50, DEFAULT_STYLE)
            self.assertIn("Before", first[0])
            self.assertTrue(first[0].endswith("(ETA 00:00:04)"))
            self.assertEqual(group.eta_seconds(), 4)
            self.assertIn("Estimate", group.view(50, DEFAULT_STYLE)[0])
