# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Show live status and progress below ordinary terminal output.

Import the public API from `ansi_footer`. Add widgets to a `Footer`, update
them as work proceeds and call `Footer.render()` between writes. Use
`auto_refresh` when the work blocks for long periods. A redirected footer
stays silent, so the same code works in a pipeline.

    >>> from ansi_footer import ASCIIStyle, Progress
    >>> bar = Progress(total=10, show_elapsed=False, show_eta=False)
    >>> bar.advance(5)
    >>> bar.view(16, ASCIIStyle())
    ['#####.....  5/10']

The application owns the work and records each task's outcome. Reaching a
count or closing the footer leaves task state unchanged.
"""

__version__ = "0.5.0"

from ansi_footer._errors import PresentationError
from ansi_footer.footer import Footer
from ansi_footer.refresh import auto_refresh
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
from ansi_footer.widgets import (
    Group,
    GroupAll,
    GroupAny,
    GroupEtaMode,
    Progress,
    Slot,
    Status,
    StatusState,
    Subtotals,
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
    "auto_refresh",
    "Slot",
    "Status",
    "StatusState",
    "StatusStyle",
    "Segment",
    "Style",
    "Subtotals",
    "Text",
    "TreeStyle",
]
