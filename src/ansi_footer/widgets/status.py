# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from typing import Optional

from ansi_footer.segment import Segment, cell_width, content_segment, render_segments
from ansi_footer.style import Style
from ansi_footer.widgets._state import StatefulWidget, StatusState
from ansi_footer.widgets.text import fit_segments_with_suffix


class Status(StatefulWidget):
    """Stateful live text widget.

    `text` can be a plain value or a `Segment`. Use `Segment` to attach SGR
    formatting without embedding it in the text value.

    `show_marker` controls the left-side state marker.
    `show_elapsed` controls the right-side elapsed time counter.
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
        with self._lock:
            self._require_running()
            # A user-defined __str__ can finish this widget reentrantly.
            content = content_segment(text)
            self._require_running()
            self._content = content

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        return self._view_with_eta(
            columns,
            [],
            style,
            animation_step=animation_step,
        )

    def _view_with_eta(
        self,
        columns: int,
        eta: list[Segment],
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
        with self._lock:
            content_segment = self._content
            marker = self._marker_segment(style, animation_step)
            elapsed = self._elapsed.text()
            running = self._state is StatusState.RUNNING
        content: list[Segment] = []
        if marker is not None:
            content.append(marker)
        if cell_width(content_segment.render()) > 0:
            if content:
                content.append(Segment(" "))
            content.append(content_segment)
        suffix_segments: list[Segment] = []
        if elapsed:
            suffix_segments.append(Segment(elapsed))
            if eta:
                eta_width = 1 + cell_width(render_segments(eta))
                if len(elapsed) + eta_width + bool(content) > columns:
                    eta = []
                elif not running:
                    columns -= eta_width
                else:
                    suffix_segments.append(Segment(" "))
        if running:
            suffix_segments.extend(eta)
        if content and suffix_segments:
            suffix_segments.insert(0, Segment(" "))
        return [
            fit_segments_with_suffix(
                content,
                columns,
                suffix=suffix_segments,
                style=style,
            )
        ]
