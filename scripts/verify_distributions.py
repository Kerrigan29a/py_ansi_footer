# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

# Distribution verification
#
# Why:
#   A release must publish exactly the wheel and source distribution that were
#   checked and installed successfully.
#
# What:
#   Builds into an empty `dist`, rejects missing or additional artifacts, runs
#   Twine checks, and smoke-tests both package forms in isolated environments.
#
# How:
#   Install the development dependencies, ensure `dist` is absent or empty, and
#   run this script with the project environment's Python interpreter.
#
# Usage:
#   python scripts/verify_distributions.py

"""Build and verify the complete release artifact set."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
SMOKE_TEST = """\
from importlib.resources import files
from ansi_footer import Footer

assert callable(Footer)
assert files("ansi_footer").joinpath("py.typed").is_file()
"""


def main() -> int:
    try:
        prepare_output_dir(DIST_DIR)
        run(
            "build distributions",
            [sys.executable, "-m", "build", "--outdir", str(DIST_DIR)],
        )
        wheel, source = require_exact_artifacts(DIST_DIR)
        run(
            "twine check",
            [sys.executable, "-m", "twine", "check", str(wheel), str(source)],
        )
        smoke_artifact(wheel, "wheel")
        smoke_artifact(source, "source distribution")
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (OSError, ValueError) as error:
        print(f"verify-distributions: {error}", file=sys.stderr)
        return 2

    return 0


def prepare_output_dir(path: Path) -> None:
    """Create an empty output directory or reject existing contents."""
    if path.exists():
        if not path.is_dir():
            raise ValueError(f"output path is not a directory: {path}")
        if any(path.iterdir()):
            raise ValueError(f"output directory is not empty: {path}")
        return

    path.mkdir(parents=True)


def require_exact_artifacts(output_dir: Path) -> tuple[Path, Path]:
    """Return the sole wheel and sdist when no other output exists."""
    entries = sorted(output_dir.iterdir())
    wheel = one_artifact(entries, "ansi_footer-*.whl", "wheel")
    source = one_artifact(
        entries,
        "ansi_footer-*.tar.gz",
        "source distribution",
    )
    expected = sorted((wheel, source))
    if entries != expected:
        expected_names = ", ".join(path.name for path in expected)
        found_names = ", ".join(path.name for path in entries) or "none"
        raise ValueError(
            "distribution artifact inventory mismatch: "
            f"expected {expected_names}; found {found_names}"
        )
    return wheel, source


def one_artifact(entries: list[Path], pattern: str, label: str) -> Path:
    """Select exactly one regular file matching an artifact pattern."""
    matches = [path for path in entries if path.is_file() and path.match(pattern)]
    if len(matches) != 1:
        raise ValueError(f"expected one {label}, found {len(matches)}")
    return matches[0]


def smoke_artifact(artifact: Path, label: str) -> None:
    """Install and import one distribution in a fresh environment."""
    with tempfile.TemporaryDirectory(prefix="ansi-footer-smoke-") as tmp:
        environment = Path(tmp) / "venv"
        run(
            f"create {label} environment",
            [sys.executable, "-m", "venv", str(environment)],
        )
        python = environment_python(environment)
        run(
            f"install {label}",
            [str(python), "-m", "pip", "install", str(artifact)],
        )
        run(
            f"import {label}",
            [str(python), "-I", "-c", SMOKE_TEST],
        )


def environment_python(environment: Path) -> Path:
    """Return the Python executable path for a virtual environment."""
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def run(label: str, command: list[str]) -> None:
    """Run one labeled distribution check and raise on failure."""
    print(f"== {label} ==", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    raise SystemExit(main())
