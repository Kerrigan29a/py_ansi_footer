# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""ANSI terminal live regions and progress widgets."""

__version__ = "0.4.0"

from ansi_footer._errors import PresentationError
from ansi_footer.footer import Footer
from ansi_footer.style import (
    ASCIIStyle,
    DarkStyle,
    DEFAULT_STYLE,
    EtaStyle,
    LightStyle,
    ProgressStyle,
    StatusStyle,
    Style,
    TreeStyle,
)
from ansi_footer.segment import Segment
from ansi_footer.terminal import has_dark_background
from ansi_footer.widgets._state import StatusState
from ansi_footer.widgets import (
    Group,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    Progress,
    Slot,
    Status,
    Text,
)

__all__ = [
    "ASCIIStyle",
    "DarkStyle",
    "DEFAULT_STYLE",
    "Footer",
    "EtaStyle",
    "Group",
    "GroupAll",
    "GroupAny",
    "GroupEtaMode",
    "LightStyle",
    "has_dark_background",
    "Progress",
    "ProgressStyle",
    "PresentationError",
    "Slot",
    "Status",
    "StatusState",
    "StatusStyle",
    "Segment",
    "Style",
    "Text",
    "TreeStyle",
]
