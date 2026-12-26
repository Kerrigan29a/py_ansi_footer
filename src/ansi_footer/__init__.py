# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Add live progress bars and ETAs to Python scripts without changing a single print() call.

Add widgets to a `Footer` and update them as work completes. On supported
terminals, `auto_refresh` coordinates redraws with ordinary output so your
code doesn't need to share a lock with the footer. For manual control,
call `Footer.render()` between writes. A redirected footer stays silent.

    >>> from ansi_footer import ASCIIStyle, Progress
    >>> bar = Progress(total=10, show_elapsed=False, show_eta=False).start()
    >>> bar.advance(5)
    >>> bar.view(16, ASCIIStyle())
    ['#####.....  5/10']

The application owns the work and records each task's outcome. Reaching a
count or closing the footer leaves task state unchanged.
"""

__version__ = "0.9.0rc1"

from ansi_footer._errors import PresentationError
from ansi_footer._widget import Widget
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
from ansi_footer.title import window_title
from ansi_footer.widgets._elapsed import format_elapsed, format_eta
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
    "format_elapsed",
    "format_eta",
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
    "Widget",
    "window_title",
]
