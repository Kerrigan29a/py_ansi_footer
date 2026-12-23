# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Task messages and group headers with a shared state marker."""

from typing import Optional

from ansi_footer.segment import cell_width, content_segment, fit_line
from ansi_footer.style import Style
from ansi_footer.widgets._state import StatefulWidget, StatusState


class Status(StatefulWidget):
    """Track a task with a message, a state marker and elapsed time.

    Pass plain text or a formatted `Segment`. A new task displays a
    stationary pending marker. Call `start()` to animate the marker and
    measure elapsed time. Recording an outcome replaces the marker in
    place and freezes the timer. Use `show_marker` and `show_elapsed`
    to control the two indicators independently.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_marker: bool = True,
        show_elapsed: bool = True,
    ) -> None:
        self._content = content_segment(text)
        super().__init__(show_marker=show_marker, show_elapsed=show_elapsed)

    def update(self, text: object, /) -> None:
        """Replace the message. A finished task raises `RuntimeError`."""
        with self._lock:
            self._require_open()
            # A user-defined __str__ can finish this widget reentrantly.
            content = content_segment(text)
            self._require_open()
            self._content = content

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        """Render a single row using the supplied frame or the local spinner."""
        return self._view_with_eta(columns, "", style, animation_step=animation_step)

    def _view_with_eta(
        self,
        columns: int,
        eta: str,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        with self._lock:
            content = self._content
            marker = self._marker_segment(style, animation_step)
            elapsed = self._elapsed.text()
            running = self._state is StatusState.RUNNING
        text = content.render()
        if not cell_width(text):
            text = ""
        if marker is not None:
            text = marker.render() + (" " + text if text else "")

        # Keep elapsed time in place when a group finishes. On narrow
        # terminals it takes priority over the estimate.
        suffix = elapsed
        if elapsed and eta:
            extra = 1 + cell_width(eta)
            if len(elapsed) + extra + bool(text) <= columns:
                if running:
                    suffix += " " + eta
                else:
                    columns -= extra
        elif running and eta:
            suffix = eta
        return [fit_line(text, columns, suffix=suffix, ellipsis=style.ellipsis)]
