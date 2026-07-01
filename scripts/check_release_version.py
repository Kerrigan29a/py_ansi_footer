# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

# Release version check
#
# Why:
#   Release tags must match the source package version before GitHub builds and
#   publishes release artifacts.
#
# What:
#   Validates a `vMAJOR.MINOR.PATCH` tag against `ansi_footer.__version__` and,
#   optionally, the installed distribution metadata.
#
# How:
#   Run this script from the project root before tagging a release, or let the
#   GitHub release workflow run it automatically.
#
# Usage:
#   python scripts/check_release_version.py vX.Y.Z --check-installed
#

"""Validate that a release tag matches the package version."""

import argparse
import ast
import importlib.metadata
import os
import re
import sys
from pathlib import Path

TAG_PATTERN = re.compile(r"^v(?P<version>\d+\.\d+\.\d+)$")
DEFAULT_VERSION_FILE = Path("src/ansi_footer/__init__.py")
DEFAULT_DISTRIBUTION_NAME = "ansi-footer"


class ReleaseVersionError(ValueError):
    """Raised when a release tag and package version do not match."""


def parse_release_tag(tag: str) -> str:
    """Return the version encoded in a release tag."""
    match = TAG_PATTERN.fullmatch(tag)
    if match is None:
        raise ReleaseVersionError(
            f"release tag must use vMAJOR.MINOR.PATCH format: {tag!r}"
        )

    return match.group("version")


def read_source_version(version_file: Path) -> str:
    """Read `__version__` from a Python source file."""
    try:
        source = version_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseVersionError(f"cannot read version file: {version_file}") from exc

    module = ast.parse(source, filename=str(version_file))
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue

        if not any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        ):
            continue

        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node.value.value

        raise ReleaseVersionError("__version__ must be a string literal")

    raise ReleaseVersionError(f"__version__ not found in {version_file}")


def check_release_version(
    tag: str,
    *,
    version_file: Path = DEFAULT_VERSION_FILE,
    distribution_name: str = DEFAULT_DISTRIBUTION_NAME,
    check_installed: bool = False,
) -> str:
    """Validate a release tag against the source and installed versions."""
    tag_version = parse_release_tag(tag)
    source_version = read_source_version(version_file)

    if tag_version != source_version:
        raise ReleaseVersionError(
            f"tag {tag!r} expects version {tag_version}, "
            f"but {version_file} contains {source_version}"
        )

    if check_installed:
        try:
            installed_version = importlib.metadata.version(distribution_name)
        except importlib.metadata.PackageNotFoundError as exc:
            raise ReleaseVersionError(
                f"distribution is not installed: {distribution_name}"
            ) from exc

        if installed_version != source_version:
            raise ReleaseVersionError(
                f"installed distribution {distribution_name!r} has version "
                f"{installed_version}, but source contains {source_version}"
            )

    return source_version


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "tag",
        nargs="?",
        help="Release tag to validate. Defaults to GITHUB_REF_NAME.",
    )
    parser.add_argument(
        "--version-file",
        type=Path,
        default=DEFAULT_VERSION_FILE,
        help=f"Python file containing __version__. Default: {DEFAULT_VERSION_FILE}",
    )
    parser.add_argument(
        "--distribution-name",
        default=DEFAULT_DISTRIBUTION_NAME,
        help=f"Installed distribution name. Default: {DEFAULT_DISTRIBUTION_NAME}",
    )
    parser.add_argument(
        "--check-installed",
        action="store_true",
        help="Also compare importlib.metadata.version() for the distribution.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the release version check."""
    parser = build_parser()
    args = parser.parse_args(argv)

    tag = args.tag or os.environ.get("GITHUB_REF_NAME")
    if tag is None:
        parser.error("tag argument or GITHUB_REF_NAME is required")

    try:
        version = check_release_version(
            tag,
            version_file=args.version_file,
            distribution_name=args.distribution_name,
            check_installed=args.check_installed,
        )
    except ReleaseVersionError as exc:
        print(f"release version check failed: {exc}", file=sys.stderr)
        return 1

    print(f"release version check passed: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
