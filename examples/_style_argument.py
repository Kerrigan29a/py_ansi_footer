# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

# Why: examples should let users choose the footer style without duplicating
# command-line parsing in every file.
# What: this module parses a small --style flag and maps explicit style names to
# public ansi_footer styles.
# How: import parse_style_argument() from an example's main(). Handle "auto" in
# the example, then pass the chosen style to Footer(style=...).

from argparse import ArgumentParser
from typing import Literal, cast

from ansi_footer import (
    ASCIIStyle,
    DEFAULT_STYLE,
    DarkStyle,
    LightStyle,
    Style,
)

StyleName = Literal["auto", "default", "dark", "light", "ascii"]
ExplicitStyleName = Literal["default", "dark", "light", "ascii"]


def parse_style_argument(description: str) -> StyleName:
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--style",
        choices=("auto", "default", "dark", "light", "ascii"),
        default="auto",
        help="Footer style to use.",
    )
    args = parser.parse_args()
    return cast(StyleName, args.style)


def explicit_style_from_name(name: ExplicitStyleName) -> Style:
    if name == "default":
        return DEFAULT_STYLE
    if name == "dark":
        return DarkStyle()
    if name == "light":
        return LightStyle()
    if name == "ascii":
        return ASCIIStyle()
    raise ValueError(f"unknown style: {name}")
