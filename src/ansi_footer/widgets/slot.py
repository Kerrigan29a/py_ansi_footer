# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from threading import Lock
from typing import Protocol, TypeVar

from ansi_footer.style import Style


class Widget(Protocol):
    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]: ...


WidgetT = TypeVar("WidgetT", bound=Widget)


class Slot:
    """Stable visual position whose widget can change over time."""

    def __init__(self) -> None:
        self._widget: Widget | None = None
        self._lock = Lock()

    def set(self, widget: WidgetT) -> WidgetT:
        if widget is self:
            raise ValueError("slot cannot contain itself")
        self._replace(widget)
        return widget

    def clear(self) -> None:
        self._replace(None)

    def _replace(self, widget: Widget | None) -> None:
        with self._lock:
            displaced = self._widget
            self._widget = widget
        # A child finalizer may re-enter the Slot, so release it outside the lock.
        del displaced

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        with self._lock:
            widget = self._widget
        if widget is None:
            return []
        return widget.view(columns, style, animation_step=animation_step)
