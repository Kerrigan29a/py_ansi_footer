# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import tempfile
from pathlib import Path
from unittest import TestCase

from scripts.verify_distributions import (
    prepare_output_dir,
    require_exact_artifacts,
)


class DistributionInventoryTests(TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.wheel = self.directory / "ansi_footer-1.2.3-py3-none-any.whl"
        self.source = self.directory / "ansi_footer-1.2.3.tar.gz"
        self.wheel.touch()
        self.source.touch()

    def test_accepts_exact_wheel_and_source_distribution(self) -> None:
        self.assertEqual(
            require_exact_artifacts(self.directory, "1.2.3"),
            (self.wheel, self.source),
        )

    def assert_inventory_mismatch(self) -> None:
        with self.assertRaisesRegex(
            ValueError, "distribution artifact inventory mismatch"
        ):
            require_exact_artifacts(self.directory, "1.2.3")

    def test_rejects_missing_artifact(self) -> None:
        self.source.unlink()
        self.assert_inventory_mismatch()

    def test_rejects_duplicate_artifact(self) -> None:
        (self.directory / "ansi_footer-1.2.4-py3-none-any.whl").touch()
        self.assert_inventory_mismatch()

    def test_rejects_additional_artifact(self) -> None:
        (self.directory / "unchecked.txt").touch()
        self.assert_inventory_mismatch()

    def test_rejects_mismatched_versions(self) -> None:
        self.source.rename(self.directory / "ansi_footer-1.2.4.tar.gz")
        self.assert_inventory_mismatch()

    def test_rejects_wrong_release_version(self) -> None:
        with self.assertRaisesRegex(ValueError, "expected ansi_footer-1.2.4"):
            require_exact_artifacts(self.directory, "1.2.4")

    def test_rejects_platform_specific_wheel(self) -> None:
        self.wheel.rename(
            self.directory / "ansi_footer-1.2.3-cp315-cp315-linux_x86_64.whl"
        )
        self.assert_inventory_mismatch()

    def test_rejects_non_file_artifact(self) -> None:
        self.source.unlink()
        self.source.mkdir()
        self.assert_inventory_mismatch()

    def test_rejects_nonempty_output_directory(self) -> None:
        with self.assertRaisesRegex(ValueError, "output directory is not empty"):
            prepare_output_dir(self.directory)
