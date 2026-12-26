# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check which widget operations must wait and which must remain independent."""

from __future__ import annotations

from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, RLock, current_thread
from unittest import TestCase
from unittest.mock import patch

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    Group,
    GroupAll,
    GroupEtaMode,
    Progress,
    Slot,
    Status,
    StatusState,
    Style,
    Text,
)


class _ContendedLock:
    """Pause the worker inside the real lock until the test tries to enter."""

    def __init__(self, lock: RLock) -> None:
        self._lock = lock
        self._caller = current_thread()
        self.held = Event()
        self.resume = Event()
        self.caller_acquired = False

    def __enter__(self) -> None:
        caller = current_thread() is self._caller
        if caller:
            self.resume.set()
        if not self._lock.acquire(timeout=5):
            raise TimeoutError("widget lock acquisition timed out")
        if caller:
            self.caller_acquired = True
            return
        self.held.set()
        if not self.resume.wait(5):
            self._lock.release()
            raise TimeoutError("worker was not released")

    def __exit__(self, *exc: object) -> None:
        self._lock.release()


class LockOrderTests(TestCase):
    @contextmanager
    def run_first(
        self, widget: Text | Status | Progress, operation: Callable[[], None]
    ) -> Generator[None, None, None]:
        """Let the worker acquire the widget lock before the competing call."""
        lock = _ContendedLock(widget._lock)
        with patch.object(widget, "_lock", lock), ThreadPoolExecutor(1) as pool:
            worker = pool.submit(operation)
            try:
                self.assertTrue(lock.held.wait(3), "worker skipped the widget lock")
                yield
            finally:
                lock.resume.set()
                self.assertIsNone(worker.result(5))
            self.assertTrue(lock.caller_acquired, "caller skipped the widget lock")

    def test_update_linearizes_before_concurrent_view(self) -> None:
        text = Text("Starting", show_elapsed=False)
        with self.run_first(text, lambda: text.update("Ready")):
            self.assertEqual(text.view(80, DEFAULT_STYLE), ["Ready"])

    def test_update_linearizes_before_concurrent_finish(self) -> None:
        status = Status("Starting", show_elapsed=False)
        with self.run_first(status, lambda: status.update("Ready")):
            self.assertIsNone(status.finish_as_success())
        self.assertIs(status.state, StatusState.SUCCESS)
        self.assertEqual(status.view(80, DEFAULT_STYLE), ["✓ Ready"])

    def test_finish_linearizes_before_concurrent_advance(self) -> None:
        progress = Progress(total=10)
        with self.run_first(progress, progress.finish_as_success):
            with self.assertRaises(RuntimeError):
                progress.advance()
        self.assertEqual(progress.current, 0)
        self.assertIs(progress.state, StatusState.SUCCESS)

    def test_view_linearizes_between_two_advances(self) -> None:
        progress = Progress(total=10, show_elapsed=False, show_eta=False)
        with self.run_first(progress, progress.advance):
            self.assertEqual(progress.view(20, ASCIIStyle()), ["##............  1/10"])
        self.assertIsNone(progress.advance())
        self.assertEqual(progress.current, 2)


class _BlockingWidget:
    def __init__(self, line: str) -> None:
        self.line = line
        self.entered = Event()
        self.release = Event()

    def view(
        self, columns: int, style: Style, *, animation_step: int | None = None
    ) -> list[str]:
        self.entered.set()
        if not self.release.wait(5):
            raise TimeoutError("blocking widget was not released")
        return [self.line]


class MembershipTests(TestCase):
    def test_set_does_not_wait_for_an_in_flight_child_view(self) -> None:
        slot = Slot()
        blocking = slot.set(_BlockingWidget("Old"))
        replacement = Text("New", show_elapsed=False)

        with ThreadPoolExecutor(2) as pool:
            rendered = pool.submit(slot.view, 80, DEFAULT_STYLE)
            try:
                self.assertTrue(blocking.entered.wait(3))
                replaced = pool.submit(slot.set, replacement)
                self.assertIs(replaced.result(2), replacement)
            finally:
                blocking.release.set()
            self.assertEqual(rendered.result(2), ["Old"])
        self.assertEqual(slot.view(80, DEFAULT_STYLE), ["New"])

    def test_group_snapshots_membership_and_views_children_independently(self) -> None:
        group = Group("Tasks", show_elapsed=False)
        blocking = group.add(_BlockingWidget("First"))
        later = group.add(Text("Before", show_elapsed=False))
        added = Text("New", show_elapsed=False)

        with ThreadPoolExecutor(3) as pool:
            rendered = pool.submit(group.view, 80, DEFAULT_STYLE)
            try:
                self.assertTrue(blocking.entered.wait(3))
                update = pool.submit(later.update, "After")
                add = pool.submit(group.add, added)
                update.result(2)
                self.assertIs(add.result(2), added)
            finally:
                blocking.release.set()
            first_view = rendered.result(2)

        # Membership was fixed before the first child drew. The later
        # child's message was still live when that view started.
        self.assertEqual(first_view[1:], ["├ First", "╰ After"])
        self.assertEqual(
            group.view(80, DEFAULT_STYLE)[1:], ["├ First", "├ After", "╰ New"]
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
