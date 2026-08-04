# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

# Public source verification
#
# Why:
#   CI, CD, and local development must use one executable definition of the
#   repository's source validation policy.
#
# What:
#   Runs formatting, linting, type checks, unit tests, and the maintained
#   examples in a fixed fail-fast sequence.
#
# How:
#   Install the development dependencies, then run this script from any working
#   directory with the project environment's Python interpreter.
#
# Usage:
#   python scripts/verify.py

"""Run the public source verification contract."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("src", "tests", "examples", "scripts")
EXAMPLES = (
    ROOT / "examples" / "dynamic_pipeline.py",
    ROOT / "examples" / "simple.py",
    ROOT / "examples" / "thread_pool.py",
)


def main() -> int:
    python = sys.executable
    checks = (
        (
            "ruff format --check",
            [python, "-m", "ruff", "format", "--check", *TARGETS],
            ROOT,
        ),
        (
            "ruff check",
            [python, "-m", "ruff", "check", *TARGETS],
            ROOT,
        ),
        ("ty", [python, "-m", "ty", "check"], ROOT),
        ("mypy", [python, "-m", "mypy"], ROOT),
        (
            "unittest",
            [python, "-m", "unittest", "discover", "-s", "tests"],
            ROOT,
        ),
    )

    for label, command, cwd in checks:
        if status := run_check(label, command, cwd):
            return status

    with tempfile.TemporaryDirectory(prefix="ansi-footer-examples-") as tmp:
        cwd = Path(tmp)
        for example in EXAMPLES:
            if status := run_check(
                f"example {example.name}",
                [python, str(example), "--style", "ascii"],
                cwd,
            ):
                return status

    return 0


def run_check(label: str, command: list[str], cwd: Path) -> int:
    """Run one labeled check and return its process status."""
    print(f"== {label} ==", flush=True)
    return subprocess.run(command, cwd=cwd, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
