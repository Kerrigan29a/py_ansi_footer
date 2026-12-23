# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The structural contract shared by built-in widgets and application views."""

from typing import Optional, Protocol, TypeVar

from ansi_footer.style import Style


class Widget(Protocol):
    """Produce terminal rows without writing to the terminal.

    A class with a compatible `view` method satisfies this protocol
    automatically. Use `Widget` to annotate the result of a layout
    that chooses between several types of widgets.
    """

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Return trusted single-line strings within the given cell budget.

        Use the supplied animation step for every child in the same frame.
        An empty list hides this widget and a single empty string reserves a row.
        """
        ...


WidgetT = TypeVar("WidgetT", bound=Widget)
