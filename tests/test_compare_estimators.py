# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check the replay method independently of any ranking of the estimators."""

from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase

from scripts.compare_estimators import Batch, main, replay, scenarios, score


class ComparisonTests(TestCase):
    def test_finish_shift_ignores_the_natural_countdown(self) -> None:
        self.assertEqual(score([2], 10), (20, None))
        self.assertEqual(score([2, 2, 2], 10), (20, 0))
        self.assertEqual(score([2, -2, 2], 10), (20, 40))

    def test_only_shared_reports_before_completion_contribute(self) -> None:
        batches = [Batch(1 + size / 2, 128, size) for size in (1, 4, 2, 3, 5)]
        errors = replay(batches, 1)
        self.assertEqual(errors["Linear"], [0, 0])
        self.assertEqual({len(values) for values in errors.values()}, {2})
        self.assertEqual(errors["Average"][-1], -1.25)

    def test_constant_speed_is_exact_without_size_information(self) -> None:
        batches = [Batch(1, 5)] * 30
        errors = replay(batches, 1)
        self.assertEqual(set(errors), {"Average", "Window", "EMA", "Reverting"})
        for values in errors.values():
            self.assertEqual(values, [0.0] * 29)

    def test_identical_histories_give_identical_forecasts_until_recovery(self) -> None:
        runs = {name: batches for name, batches, _ in scenarios()}
        slow, recovery = runs["Rate drop"], runs["Recovery"]
        permanent, temporary = replay(slow, 1), replay(recovery, 1)
        for model in permanent:
            with self.subTest(model=model):
                for i in range(28):
                    self.assertAlmostEqual(
                        permanent[model][i] + 60, temporary[model][i] + 38
                    )

    def test_all_scenarios_are_replayable_from_the_checkout(self) -> None:
        output = StringIO()
        with redirect_stdout(output):
            main()
        table = output.getvalue()
        for name, batches, scale in scenarios():
            with self.subTest(name=name):
                self.assertIn(name, table)
                self.assertGreaterEqual(len(replay(batches, scale)["Average"]), 2)
        self.assertIn("Verify", table)
        self.assertIn("Compress", table)
