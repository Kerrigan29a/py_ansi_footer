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
    def test_accepts_exact_wheel_and_source_distribution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            wheel = touch(output_dir / "ansi_footer-1.2.3-py3-none-any.whl")
            source = touch(output_dir / "ansi_footer-1.2.3.tar.gz")

            self.assertEqual(
                require_exact_artifacts(output_dir),
                (wheel, source),
            )

    def test_rejects_missing_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            touch(output_dir / "ansi_footer-1.2.3-py3-none-any.whl")

            with self.assertRaisesRegex(
                ValueError,
                "expected one source distribution, found 0",
            ):
                require_exact_artifacts(output_dir)

    def test_rejects_duplicate_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            touch(output_dir / "ansi_footer-1.2.3-py3-none-any.whl")
            touch(output_dir / "ansi_footer-1.2.4-py3-none-any.whl")
            touch(output_dir / "ansi_footer-1.2.3.tar.gz")

            with self.assertRaisesRegex(ValueError, "expected one wheel, found 2"):
                require_exact_artifacts(output_dir)

    def test_rejects_additional_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            touch(output_dir / "ansi_footer-1.2.3-py3-none-any.whl")
            touch(output_dir / "ansi_footer-1.2.3.tar.gz")
            touch(output_dir / "unchecked.txt")

            with self.assertRaisesRegex(
                ValueError,
                "distribution artifact inventory mismatch",
            ):
                require_exact_artifacts(output_dir)

    def test_rejects_nonempty_output_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            touch(output_dir / "stale.whl")

            with self.assertRaisesRegex(
                ValueError,
                "output directory is not empty",
            ):
                prepare_output_dir(output_dir)


def touch(path: Path) -> Path:
    path.touch()
    return path
