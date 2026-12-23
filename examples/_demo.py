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


def demo_parser(description: str) -> ArgumentParser:
    """Build the common parser before adding example-specific options."""
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--style",
        choices=("auto", *_STYLES),
        default="auto",
        help="Footer style to use.",
    )
    return parser


def select_style(name: str) -> Style:
    """Query the terminal background only for automatic selection."""
    if name == "auto":
        name = "dark" if has_dark_background() else "light"
        print(f"Using {type(_STYLES[name]).__name__}.")
    return _STYLES[name]


def parse_style_argument(description: str) -> Style:
    return select_style(demo_parser(description).parse_args().style)


def pause(seconds: float) -> None:
    """Skip simulated delays when examples run with redirected output."""
    if sys.stdout.isatty():
        time.sleep(seconds)
