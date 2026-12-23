# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Built-in widgets and task states, also available from `ansi_footer`."""

from ansi_footer.widgets._state import StatusState
from ansi_footer.widgets.progress import Progress
from ansi_footer.widgets.group import Group, GroupAll, GroupAny, GroupEtaMode
from ansi_footer.widgets.slot import Slot
from ansi_footer.widgets.status import Status
from ansi_footer.widgets.subtotals import Subtotals
from ansi_footer.widgets.text import Text

__all__ = [
    "Group",
    "GroupAll",
    "GroupAny",
    "GroupEtaMode",
    "Progress",
    "Slot",
    "Status",
    "StatusState",
    "Subtotals",
    "Text",
]
