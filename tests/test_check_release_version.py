# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import os
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import check_release_version as release


class ReleaseVersionTests(TestCase):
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
