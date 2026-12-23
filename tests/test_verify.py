# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import subprocess
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import verify


class SourceVerificationTests(TestCase):
    @patch("scripts.verify.run_check", return_value=0)
    def test_gallery_and_standalone_examples_are_checked(self, run: Mock) -> None:
        self.assertEqual(verify.main("test"), 0)
        checks = [call.args[0] for call in run.call_args_list]
        self.assertIn("widget gallery", checks)
        for name in (
            "text",
            "status",
            "bouncing",
            "progress",
            "subtotals",
            "slot",
            "group",
            "group_all",
            "group_any",
            "dynamic_pipeline",
            "thread_pool",
            "unknown_total",
            "rate",
            "compact_tree",
            "adaptive_tree",
            "pending",
            "outcomes",
        ):
            self.assertIn(f"example {name}.py", checks)
        self.assertNotIn("example _demo.py", checks)

    @patch("scripts.verify.run_check", return_value=0)
    def test_ci_stages_cover_the_local_checks_once(self, run: Mock) -> None:
        self.assertEqual(verify.main(), 0)
        local = [call.args[0] for call in run.call_args_list]
        run.reset_mock()

        self.assertEqual(verify.main("lint"), 0)
        self.assertEqual(verify.main("test"), 0)
        self.assertEqual([call.args[0] for call in run.call_args_list], local)

    @patch("scripts.verify.subprocess.run")
    def test_stops_after_first_failed_check(self, run: Mock) -> None:
        run.return_value = subprocess.CompletedProcess([], 23)

        with patch("builtins.print"):
            self.assertEqual(verify.main(), 23)
        run.assert_called_once()
