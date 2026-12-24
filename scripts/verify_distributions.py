# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Build and verify the complete release artifact set."""

import os
import subprocess
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
SMOKE_TEST = """\
from importlib.metadata import metadata
from importlib.resources import files
from io import StringIO
from typing import get_type_hints

from ansi_footer import (
    ASCIIStyle, Footer, Progress, StatusState, Style, Subtotals, __version__, auto_refresh,
    window_title,
)
from ansi_footer.estimators import MovingAverageEstimator

distribution = metadata("ansi-footer")
assert distribution["Version"] == __version__
assert "LICENSE" in distribution.get_all("License-File", [])
assert get_type_hints(Footer.__init__)["style"] is Style
assert files("ansi_footer").joinpath("py.typed").is_file()
times = iter([0.0, 3.0])
estimate = MovingAverageEstimator(total=4, window=5, clock=lambda: next(times))
assert estimate.update(1) == 9
output = StringIO()
with window_title("Test", stream=output) as set_title:
    set_title("Done")
assert output.getvalue() == ""
with Footer(stream=StringIO()) as footer:
    progress = footer.add(Progress(total=None, show_elapsed=False, show_eta=False))
    assert progress.state is StatusState.PENDING
    progress.start()
    assert progress.state is StatusState.RUNNING
    with auto_refresh(footer):
        progress.advance(eta_seconds=42)
        progress.set_total(2)
    assert progress.eta_seconds() == 42
    assert progress.view(8, ASCIIStyle()) == ["##.. 1/2"]
    checks = footer.add(Subtotals(total=2, categories={"ok": "+", "failed": "-"}))
    checks.advance("failed")
    checks.move("failed", "ok")
    assert checks.counts == {"ok": 1, "failed": 0}
"""


def main() -> int:
    try:
        expected_version = version("ansi-footer")
        prepare_output_dir(DIST_DIR)
        run(
            "build distributions",
            [sys.executable, "-m", "build", "--outdir", str(DIST_DIR)],
        )
        wheel, source = require_exact_artifacts(DIST_DIR, expected_version)
        run(
            "twine check",
            [
                sys.executable,
                "-m",
                "twine",
                "check",
                "--strict",
                str(wheel),
                str(source),
            ],
        )
        smoke_artifact(wheel, "wheel")
        smoke_artifact(source, "source distribution")
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (OSError, PackageNotFoundError, ValueError) as error:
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


def require_exact_artifacts(
    output_dir: Path, expected_version: str
) -> tuple[Path, Path]:
    """Require only the universal wheel and source archive for this version."""
    wheel = output_dir / f"ansi_footer-{expected_version}-py3-none-any.whl"
    source = output_dir / f"ansi_footer-{expected_version}.tar.gz"
    entries = set(output_dir.iterdir())
    if entries != {wheel, source} or any(
        p.is_symlink() or not p.is_file() for p in entries
    ):
        found_names = ", ".join(sorted(path.name for path in entries)) or "none"
        raise ValueError(
            "distribution artifact inventory mismatch: "
            f"expected {wheel.name}, {source.name}; found {found_names}"
        )
    return wheel, source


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
