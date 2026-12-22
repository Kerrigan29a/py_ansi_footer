# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check formatting, types, unit tests and runnable examples in order."""

import argparse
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


def main(stage: str = "all") -> int:
    python = sys.executable
    lint = (
        ("ruff", "format", "--check", *TARGETS),
        ("ruff", "check", *TARGETS),
        ("ty", "check"),
    )
    test = (
        ("mypy",),
        ("unittest", "discover", "-s", "tests"),
    )
    checks = {"lint": lint, "test": test, "all": lint + test}[stage]
    for args in checks:
        if status := run_check(" ".join(args), [python, "-m", *args], ROOT):
            return status

    if stage == "lint":
        return 0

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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", nargs="?", choices=("all", "lint", "test"), default="all"
    )
    raise SystemExit(main(parser.parse_args().stage))
