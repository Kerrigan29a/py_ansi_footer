# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Style selection and pacing for the terminal examples."""

import sys
import time
from argparse import ArgumentParser

from ansi_footer import (
    DEFAULT_STYLE,
    ASCIIStyle,
    DarkStyle,
    LightStyle,
    Style,
    has_dark_background,
)


_STYLES = {
    "default": DEFAULT_STYLE,
    "dark": DarkStyle(),
    "light": LightStyle(),
    "ascii": ASCIIStyle(),
}


def parse_style_argument(description: str) -> Style:
    """Read the demo style, querying the background only in automatic mode."""
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--style",
        choices=("auto", *_STYLES),
        default="auto",
        help="Footer style to use.",
    )
    name = parser.parse_args().style
    if name == "auto":
        name = "dark" if has_dark_background() else "light"
        print(f"Using {type(_STYLES[name]).__name__}.")
    return _STYLES[name]


def pause(seconds: float) -> None:
    """Skip simulated delays when examples run with redirected output."""
    if sys.stdout.isatty():
        time.sleep(seconds)
