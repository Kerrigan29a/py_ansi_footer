# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import check_release_version as release


class ReleaseVersionTests(TestCase):
    def test_only_accepts_numeric_release_tags(self) -> None:
        self.assertEqual(release.parse_release_tag("v0.12.3"), "0.12.3")
        for tag in ("0.12.3", "v0.12", "v0.12.3rc1", "v0.12.3/extra", "v０.12.3"):
            with self.subTest(tag=tag), self.assertRaises(release.ReleaseVersionError):
                release.parse_release_tag(tag)

    def test_rejects_stale_installed_version(self) -> None:
        with (
            patch.object(release, "read_source_version", return_value="1.2.3"),
            patch("importlib.metadata.version", return_value="1.2.2"),
            self.assertRaisesRegex(release.ReleaseVersionError, "has version 1.2.2"),
        ):
            release.check_release_version("v1.2.3", check_installed=True)

    @patch(
        "scripts.check_release_version.read_source_version",
        return_value="1.2.3",
    )
    def test_uses_project_source_file(self, read_source_version: Mock) -> None:
        self.assertEqual(release.check_release_version("v1.2.3"), "1.2.3")

        read_source_version.assert_called_once_with(release.VERSION_FILE)

    @patch(
        "scripts.check_release_version.read_source_version",
        return_value="1.2.4",
    )
    def test_rejects_source_version_mismatch(
        self,
        read_source_version: Mock,
    ) -> None:
        with self.assertRaisesRegex(
            release.ReleaseVersionError,
            "expects version 1.2.3",
        ):
            release.check_release_version("v1.2.3")

        read_source_version.assert_called_once_with(release.VERSION_FILE)

    @patch(
        "scripts.check_release_version.importlib.metadata.version",
        return_value="1.2.3",
    )
    @patch(
        "scripts.check_release_version.read_source_version",
        return_value="1.2.3",
    )
    def test_uses_project_distribution_name(
        self,
        read_source_version: Mock,
        installed_version: Mock,
    ) -> None:
        self.assertEqual(
            release.check_release_version("v1.2.3", check_installed=True),
            "1.2.3",
        )

        read_source_version.assert_called_once_with(release.VERSION_FILE)
        installed_version.assert_called_once_with(release.DISTRIBUTION_NAME)

    @patch.dict(os.environ, {"GITHUB_REF_NAME": "v1.2.3"}, clear=True)
    @patch(
        "scripts.check_release_version.check_release_version",
        return_value="1.2.3",
    )
    def test_main_uses_github_tag(self, check_release_version: Mock) -> None:
        with patch("builtins.print"):
            self.assertEqual(release.main([]), 0)

        check_release_version.assert_called_once_with(
            "v1.2.3",
            check_installed=False,
        )

    def test_parser_rejects_removed_project_overrides(self) -> None:
        for option in ("--version-file", "--distribution-name"):
            with (
                self.subTest(option=option),
                redirect_stderr(StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                release.build_parser().parse_args(["v1.2.3", option, "other"])

            self.assertEqual(raised.exception.code, 2)
