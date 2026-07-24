# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import subprocess
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import verify


class SourceVerificationTests(TestCase):
    @patch("scripts.verify.subprocess.run")
    def test_stops_after_first_failed_check(self, run: Mock) -> None:
        run.return_value = subprocess.CompletedProcess([], 23)

        with patch("builtins.print"):
            self.assertEqual(verify.main(), 23)
        run.assert_called_once()
