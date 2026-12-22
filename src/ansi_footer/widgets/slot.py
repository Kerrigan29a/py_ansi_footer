# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from threading import Lock
from typing import Optional

from ansi_footer._widget import Widget, WidgetT
from ansi_footer.style import Style


class Slot:
    """Stable visual position whose widget can change over time."""

    def __init__(self) -> None:
        self._widget: Optional[Widget] = None
        self._lock = Lock()

    def set(self, widget: WidgetT) -> WidgetT:
        if widget is self:
            raise ValueError("slot cannot contain itself")
        self._replace(widget)
        return widget

    def clear(self) -> None:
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
        widget = self._snapshot()
        if widget is None:
            return []
        return widget.view(columns, style, animation_step=animation_step)
