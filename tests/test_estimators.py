# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check rate estimates at work boundaries, independently of terminal frames."""

from math import expm1, log, sqrt
from typing import Any, Optional
from unittest import TestCase
from unittest.mock import Mock, patch

from ansi_footer import DEFAULT_STYLE, GroupAll, GroupEtaMode, Progress
from ansi_footer.estimators import (
    AverageRateEstimator,
    ExponentialMovingAverageEstimator,
    MeanRevertingRateEstimator,
    MovingAverageEstimator,
)


class RateEstimatorTests(TestCase):
    def test_resumed_work_starts_with_an_unknown_rate_and_ends_at_zero(self) -> None:
        clock = Mock(return_value=100)
        estimates = (
            AverageRateEstimator(total=100, current=40, clock=clock),
            MovingAverageEstimator(total=100, window=4, current=40, clock=clock),
            ExponentialMovingAverageEstimator(
                total=100, half_life=2, current=40, clock=clock
            ),
            MeanRevertingRateEstimator(
                total=100, time_scale=2, current=40, clock=clock
            ),
        )
        for estimate in estimates:
            with self.subTest(model=type(estimate).__name__):
                clock.return_value = 100
                self.assertIsNone(estimate.update(40))
                self.assertIsNone(estimate.update(45))
                clock.return_value = 102
                self.assertEqual(estimate.update(60), 4.0)
                self.assertEqual(estimate.update(100), 0.0)

    def test_same_tick_reports_share_the_next_measured_interval(self) -> None:
        clock = Mock(return_value=0)
        for estimate in (
            ExponentialMovingAverageEstimator(total=100, half_life=5, clock=clock),
            MeanRevertingRateEstimator(total=100, time_scale=5, clock=clock),
        ):
            with self.subTest(model=type(estimate).__name__):
                clock.return_value = 1
                self.assertEqual(estimate.update(10), 9)
                self.assertEqual(estimate.update(15), 8.5)
                clock.return_value = 2
                self.assertEqual(estimate.update(20), 8)

    def test_average_matches_the_bar_at_report_time_only(self) -> None:
        with patch("ansi_footer.widgets._elapsed.monotonic", return_value=0) as clock:
            bar = Progress(total=15, current=5).start()
            average = AverageRateEstimator(total=15, current=5, clock=clock)
            clock.return_value = 2
            bar.update(10)
            prediction = average.update(10)
            self.assertEqual(prediction, bar.eta_seconds())
            clock.return_value = 4
            self.assertEqual(bar.eta_seconds(), 4)
            self.assertEqual(prediction, 2)

    def test_redraws_and_group_queries_do_not_sample_the_estimator(self) -> None:
        clock = Mock(side_effect=[0, 3])
        weighted = AverageRateEstimator(total=40, clock=clock)
        parent = GroupAll("Load", eta_mode=GroupEtaMode.PARALLEL).start()
        bar = parent.add(Progress(total=5, unit="files")).start()
        bar.update(2, eta_seconds=weighted.update(10))
        for _ in range(5):
            self.assertEqual(parent.eta_seconds(), 9)
            for line in parent.view(90, DEFAULT_STYLE):
                self.assertIn("ETA 00:00:09", line)
        self.assertEqual(clock.call_count, 2)

    def test_equal_rates_have_the_same_weight_at_different_report_frequencies(
        self,
    ) -> None:
        for hz in (1, 2, 10, 100):
            with self.subTest(hz=hz):
                now = 0.0
                window = MovingAverageEstimator(
                    total=40500, window=10, clock=lambda: now
                )
                ema = ExponentialMovingAverageEstimator(
                    total=40500, half_life=5, clock=lambda: now
                )
                count = 0
                recent = smoothed = None
                for step in range(1, 35 * hz + 1):
                    now = step / hz
                    count += (1000 if now <= 30 else 100) // hz
                    recent = window.update(count)
                    smoothed = ema.update(count)
                # The last ten seconds include five at each rate.
                for value in (recent, smoothed):
                    assert value is not None
                    self.assertAlmostEqual(value, 10000 / 550)

    def test_window_interpolates_at_the_time_boundary(self) -> None:
        window = MovingAverageEstimator(
            total=140, window=5, clock=Mock(side_effect=[0, 4, 7])
        )
        self.assertEqual(window.update(80), 3)
        # Two seconds at 20/s and three at 10/s, with 30 units left.
        prediction = window.update(110)
        assert prediction is not None
        self.assertAlmostEqual(prediction, 30 / 14)

    def test_short_burst_expires_after_a_whole_window_of_inactivity(self) -> None:
        window = MovingAverageEstimator(
            total=100, window=10, clock=Mock(side_effect=[0, 0.01, 11, 12])
        )
        self.assertIsNotNone(window.update(10))
        self.assertIsNone(window.update(10))
        self.assertEqual(window.update(20), 80)

    def test_rejected_report_cannot_extend_a_resumed_burst(self) -> None:
        clock = Mock(side_effect=[0, 0, 1, 0.5, 5, 6])
        window = MovingAverageEstimator(total=100, current=40, window=5, clock=clock)
        self.assertIsNone(window.update(50))
        self.assertEqual(window.update(50), 5)
        with self.assertRaises(ValueError):
            window.update(70)  # The clock went backwards.
        self.assertIsNone(window.update(50))
        # Ten new units in five seconds, forty left.
        self.assertEqual(window.update(60), 20)

    def test_repeated_reports_cannot_extend_the_last_advance(self) -> None:
        for first in (0.0, 1 / 64):
            with self.subTest(first=first):
                clock = Mock(
                    side_effect=[0, first, 1 / 32, first + 9.99, first + 10, 11]
                )
                window = MovingAverageEstimator(total=100, window=10, clock=clock)
                window.update(30)
                self.assertIsNotNone(window.update(30))
                self.assertIsNotNone(window.update(30))
                self.assertIsNone(window.update(30))
                self.assertEqual(window.update(31), 690)

    def test_dense_reports_around_the_window_boundary(self) -> None:
        # A burst at 1/64 s, then the same count at 1/32 s. Only the
        # first observation should influence when the burst expires.
        for now, expected in ((10 + 3 / 128, 690), (12 + 1 / 32, 828)):
            with self.subTest(now=now):
                clock = Mock(side_effect=[0, 1 / 64, 1 / 32, now])
                window = MovingAverageEstimator(total=100, window=10, clock=clock)
                window.update(30)
                window.update(30)
                estimate = window.update(31)
                assert estimate is not None
                self.assertAlmostEqual(estimate, expected)

    def test_dense_history_stays_bounded_without_shortening_the_window(self) -> None:
        now = 0.0
        window = MovingAverageEstimator(total=30000, window=1, clock=lambda: now)
        for count in range(1, 20001):
            now = count / 10000
            eta = window.update(count)
        self.assertEqual(eta, 1)
        self.assertLessEqual(len(window._points), 514)

    def test_invalid_counts_and_backwards_time_do_not_change_the_average(self) -> None:
        clock = Mock(side_effect=[0, 4, 3, 5])
        estimate = AverageRateEstimator(total=10, clock=clock)
        self.assertEqual(estimate.update(4), 6)
        for count in (-1, 3, 11):
            with self.assertRaises(ValueError):
                estimate.update(count)
        with self.assertRaises(TypeError):
            estimate.update(True)
        with self.assertRaises(ValueError):
            estimate.update(7)
        self.assertEqual(estimate.update(5), 5)

    def test_invalid_configuration(self) -> None:
        for value in (0, -0.5, float("inf"), float("nan"), 10**400):
            with self.assertRaises(ValueError):
                MovingAverageEstimator(total=5, window=value)
            with self.assertRaises(ValueError):
                ExponentialMovingAverageEstimator(total=5, half_life=value)
            with self.assertRaises(ValueError):
                MeanRevertingRateEstimator(total=5, time_scale=value)
        bad: list[Any] = [True, "1", None]
        for invalid in bad:
            with self.assertRaises(TypeError):
                MovingAverageEstimator(total=5, window=invalid)
            with self.assertRaises(TypeError):
                MeanRevertingRateEstimator(total=5, time_scale=invalid)
            with self.assertRaises(TypeError):
                AverageRateEstimator(total=invalid)
        with self.assertRaises(ValueError):
            AverageRateEstimator(total=0)
        with self.assertRaises(ValueError):
            AverageRateEstimator(total=5, current=6)
        with self.assertRaises(ValueError):
            AverageRateEstimator(total=5, clock=lambda: float("inf"))

    def test_huge_counts_never_produce_a_nonfinite_prediction(self) -> None:
        total = 10**400
        clock = Mock(return_value=0)
        estimates = (
            AverageRateEstimator(total=total, clock=clock),
            MovingAverageEstimator(total=total, window=2, clock=clock),
            ExponentialMovingAverageEstimator(total=total, half_life=1, clock=clock),
            MeanRevertingRateEstimator(total=total, time_scale=1, clock=clock),
        )
        for estimate in estimates:
            clock.return_value = 1
            self.assertIsNone(estimate.update(1))
            clock.return_value = 4
            self.assertIsNone(estimate.update(total // 2))
            self.assertEqual(estimate.update(total), 0)


class MeanReversionTests(TestCase):
    def test_irregular_intervals_predict_the_time_to_complete_the_work(self) -> None:
        # Rates 20, 2 and 8. The two decays are 1/2 and 1/4. The learned
        # mean is (20 - 16/3 + 6) / (1 + 1/3 + 3/5) = 310/29.
        scale = 1 / log(2)
        estimate = MeanRevertingRateEstimator(
            total=100, time_scale=scale, clock=Mock(side_effect=[0, 1, 2, 4])
        )
        self.assertEqual(estimate.update(20), 4)
        estimate.update(22)
        eta = estimate.update(38)
        assert eta is not None
        recent = -scale * expm1(-eta / scale)
        self.assertAlmostEqual(8 * recent + (310 / 29) * (eta - recent), 62)

    def test_short_horizon_follows_latest_rate_and_long_horizon_follows_mean(
        self,
    ) -> None:
        for first, last in ((10, 2), (2, 10)):
            for scale, expected in ((1e10, 60 / last), (1e-10, 60 / 6)):
                with self.subTest(first=first, scale=scale):
                    estimate = MeanRevertingRateEstimator(
                        total=72, time_scale=scale, clock=Mock(side_effect=[0, 1, 2])
                    )
                    estimate.update(first)
                    eta = estimate.update(first + last)
                    assert eta is not None
                    self.assertAlmostEqual(eta, expected, places=6)

    def test_only_a_stall_after_motion_can_predict_recovery(self) -> None:
        estimate = MeanRevertingRateEstimator(
            total=100, time_scale=3, clock=Mock(side_effect=[0, 1, 2, 3, 4, 5])
        )
        self.assertIsNone(estimate.update(0))
        self.assertIsNone(estimate.update(0))
        moving = estimate.update(10)
        stalled = estimate.update(10)
        assert moving is not None and stalled is not None
        self.assertGreater(stalled, moving)
        self.assertEqual(estimate.update(100), 0)

    def test_slow_recovery_after_a_stall_preserves_the_small_rate_change(self) -> None:
        # A stall after 20/s gives a mean of 10/s. At short horizons the
        # integrated work is approximately 10 * seconds**2 / (2 * scale).
        scale = 1e24
        estimate = MeanRevertingRateEstimator(
            total=30, time_scale=scale, clock=Mock(side_effect=[0, 1, 2])
        )
        estimate.update(20)
        eta = estimate.update(20)
        assert eta is not None
        self.assertAlmostEqual(eta / sqrt(2 * scale), 1.0, places=10)

    def test_changing_work_units_preserves_the_forecast(self) -> None:
        def replay(unit: int) -> list[Optional[float]]:
            estimate = MeanRevertingRateEstimator(
                total=100 * unit,
                time_scale=30,
                clock=Mock(side_effect=[0, 1, 4, 6, 9]),
            )
            return [estimate.update(n * unit) for n in (10, 40, 42, 70)]

        self.assertEqual(replay(1), replay(1024))
