# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Replace a subtree without changing the order of its siblings."""

from threading import Lock
from typing import Optional

from ansi_footer._widget import Widget, WidgetT
from ansi_footer.style import Style


class Slot:
    """Hold a place for a widget that may change between frames.

    A new slot is empty. Only its current occupant participates in an
    aggregate group. Keep the widget tree acyclic.
    """

    def __init__(self) -> None:
        self._widget: Optional[Widget] = None
        self._lock = Lock()

    def set(self, widget: WidgetT) -> WidgetT:
        """Replace the occupant and return the new widget.

        The previous widget keeps its state and may finish drawing a frame
        already in progress. Passing this slot itself raises `ValueError`.
        """
        if widget is self:
            raise ValueError("slot cannot contain itself")
        self._replace(widget)
        return widget

    def clear(self) -> None:
        """Remove the occupant without stopping its work or changing its state."""
        self._replace(None)

    def _replace(self, widget: Optional[Widget]) -> None:
        with self._lock:
            displaced = self._widget
            self._widget = widget
        # A child finalizer may re-enter the Slot, so release it outside the lock.
        del displaced

    def _snapshot(self) -> Optional[Widget]:
        """Resolve the current occupant without holding locks across slots."""
        with self._lock:
            widget = self._widget
        if isinstance(widget, Slot):
            return widget._snapshot()
        return widget

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Forward the width, style and frame to the occupant, or return no rows."""
        widget = self._snapshot()
        if widget is None:
            return []
        return widget.view(columns, style, animation_step=animation_step)
