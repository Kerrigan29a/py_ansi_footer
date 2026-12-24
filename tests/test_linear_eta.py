# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check the verification example without sleeping or reading real files."""

from unittest import TestCase
from unittest.mock import Mock, patch

from ansi_footer import DEFAULT_STYLE, Progress
from ansi_footer.estimators import LinearCostEstimator
from examples.linear_eta import BATCHES, FILES_PER_BATCH, MIB


class LinearEtaTests(TestCase):
    def test_verification_estimate_keeps_the_rate_in_files_per_second(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0.0) as clock:
            estimate = LinearCostEstimator(
                total_items=512, total_size=10 * MIB, clock=clock
            )
            bar = Progress(
                label="Verify", total=512, unit="files", show_rate=True
            ).start()
            size = 0
            for batch, (mib, duration) in enumerate(BATCHES, 1):
                clock.return_value += duration
                size += mib * MIB
                files = batch * FILES_PER_BATCH
                seconds = estimate.update(items=files, size=size)
                bar.update(files, eta_seconds=seconds)
                (line,) = bar.view(90, DEFAULT_STYLE)
                if batch < 3:
                    self.assertIsNone(seconds)
                    self.assertTrue(line.endswith("(ETA --:--:--)"))
                elif batch == 3:
                    self.assertEqual(seconds, 2.5)
                    self.assertIn("384/512 files", line)
                    self.assertIn("59.1 files/s", line)
                    self.assertTrue(line.endswith("(ETA 00:00:03)"))
            self.assertEqual(bar.eta_seconds(), 0)
            bar.finish_as_success()
            self.assertIsNone(bar.eta_seconds())

    def test_equal_sizes_need_a_different_sample_to_separate_costs(self) -> None:
        clock = Mock(side_effect=[0, 1.5, 3, 4.5, 6.5])
        estimate = LinearCostEstimator(total_items=576, total_size=8 * MIB, clock=clock)
        for batch in range(1, 4):
            self.assertIsNone(estimate.update(items=batch * 128, size=batch * MIB))
        # Half as many files as in the previous batch, with 3 MiB left.
        self.assertEqual(estimate.update(items=512, size=5 * MIB), 2)

    def test_irregular_batches_with_the_same_size_per_item_are_collinear(self) -> None:
        estimate = LinearCostEstimator(
            total_items=10, total_size=24, clock=Mock(side_effect=[0, 2, 6, 12, 15])
        )
        for count in (1, 3, 6):
            self.assertIsNone(estimate.update(items=count, size=count * 2))
        # Each item costs a second and each size unit costs half a second.
        self.assertEqual(estimate.update(items=7, size=16), 7)

    def test_one_byte_difference_between_large_batches(self) -> None:
        size = 10**9
        estimate = LinearCostEstimator(
            total_items=4,
            total_size=4 * size + 3,
            clock=Mock(side_effect=[0, 2, 4.000000001, 6.000000003]),
        )
        estimate.update(items=1, size=size)
        estimate.update(items=2, size=2 * size + 1)
        self.assertEqual(estimate.update(items=3, size=3 * size + 3), 2)

    def test_missing_or_unreliable_total_size_leaves_eta_unknown(self) -> None:
        for total in (None, 5 * MIB):
            with self.subTest(total=total):
                estimate = LinearCostEstimator(
                    total_items=512, total_size=total, clock=Mock(side_effect=range(5))
                )
                for batch, mib in enumerate((1, 3, 6), 1):
                    self.assertIsNone(
                        estimate.update(items=batch * 128, size=mib * MIB)
                    )

    def test_negative_costs_refit_using_only_the_other_term(self) -> None:
        for times, expected in (([0, 3, 5, 6], 2.0), ([0, 1, 4, 9], 44 / 7)):
            with self.subTest(times=times):
                estimate = LinearCostEstimator(
                    total_items=512, total_size=10 * MIB, clock=Mock(side_effect=times)
                )
                estimate.update(items=128, size=MIB)
                estimate.update(items=256, size=3 * MIB)
                seconds = estimate.update(items=384, size=6 * MIB)
                assert seconds is not None
                self.assertAlmostEqual(seconds, expected)

    def test_updates_in_the_same_tick_join_the_next_timed_batch(self) -> None:
        estimate = LinearCostEstimator(
            total_items=5,
            total_size=12,
            min_samples=2,
            clock=Mock(side_effect=[0, 0, 3, 6, 6]),
        )
        self.assertIsNone(estimate.update(items=1, size=1))
        self.assertIsNone(estimate.update(items=2, size=2))
        self.assertEqual(estimate.update(items=3, size=6), 5)
        self.assertEqual(estimate.update(items=5, size=12), 0)

    def test_invalid_input_does_not_consume_a_sample(self) -> None:
        clock = Mock(side_effect=[0, 0, 1])
        estimate = LinearCostEstimator(total_items=3, total_size=4, clock=clock)
        estimate.update(items=1, size=2)
        with self.assertRaises(ValueError):
            estimate.update(items=2, size=1)
        with self.assertRaises(ValueError):
            estimate.update(items=0, size=3)
        with self.assertRaises(TypeError):
            estimate.update(items=2, size=True)
        self.assertEqual(estimate.update(items=3, size=4), 0)

    def test_requires_two_independent_measurements_and_valid_totals(self) -> None:
        with self.assertRaises(ValueError):
            LinearCostEstimator(total_items=12, total_size=5, min_samples=1)
        with self.assertRaises(ValueError):
            LinearCostEstimator(total_items=12, total_size=-5)
        with self.assertRaises(TypeError):
            LinearCostEstimator(total_items=True, total_size=5)
