# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Task messages and group headers with a shared state marker."""

from dataclasses import dataclass
from typing import Optional

from ansi_footer.segment import Segment, cell_width, content_segment, fit_line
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
        self._replace_content(self._prepare_content(text))

    def _replace_content(self, content: Segment) -> None:
        with self._lock:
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
        row = self._row(style, animation_step)
        return [row.render(columns, style)]

    def _row(self, style: Style, animation_step: Optional[int]) -> "_StatusRow":
        with self._lock:
            return _StatusRow(
                self._state,
                self._content,
                self._marker_segment(style, animation_step),
                self._elapsed.text(),
            )


@dataclass(frozen=True)
class _StatusRow:
    """One message or heading, sampled before observing any children."""

    state: StatusState
    content: Segment
    marker: Optional[Segment]
    elapsed: str

    def render(self, columns: int, style: Style, eta: str = "") -> str:
        elapsed = self.elapsed
        running = self.state is StatusState.RUNNING
        text = self.content.render()
        if not cell_width(text):
            text = ""
        if self.marker is not None:
            text = self.marker.render() + (" " + text if text else "")

        # Keep elapsed time in place when a group finishes. On narrow
        # terminals it takes priority over the estimate.
        suffix = elapsed
        if elapsed and eta:
            extra = 1 + cell_width(eta)
            if cell_width(elapsed) + extra + bool(text) <= columns:
                if running:
                    suffix += " " + eta
                else:
                    columns -= extra
        elif running and eta:
            suffix = eta
        return fit_line(text, columns, suffix=suffix, ellipsis=style.ellipsis)
