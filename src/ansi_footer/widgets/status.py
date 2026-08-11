# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from threading import RLock

from ansi_footer.segment import Segment, cell_width, content_segment
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer
from ansi_footer.widgets._state import Stateful, StatusState
from ansi_footer.widgets.text import fit_segments_with_suffix


class Status:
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
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._lock = RLock()
        self._state = Stateful(show_marker=show_marker)

    @property
    def state(self) -> StatusState:
        with self._lock:
            return self._state.state

    def update(self, text: object, /) -> None:
        with self._lock:
            self._state.require_running()
            content = content_segment(text)
            self._state.require_running()
            self._content = content

    def finish_as_success(self) -> None:
        with self._lock:
            self._state.finish_as_success()
            self._elapsed.stop()

    def finish_as_failure(self) -> None:
        with self._lock:
            self._state.finish_as_failure()
            self._elapsed.stop()

    def finish_as_interrupted(self) -> None:
        with self._lock:
            self._state.finish_as_interrupted()
            self._elapsed.stop()

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        return self._view_with_suffix(
            columns,
            [],
            style,
            animation_step=animation_step,
        )

    def _view_with_suffix(
        self,
        columns: int,
        suffix: list[Segment],
        style: Style,
        *,
        animation_step: int | None = None,
    ) -> list[str]:
        with self._lock:
            content_segment = self._content
            marker = self._state.marker_segment(
                style,
                animation_step=animation_step,
            )
            elapsed = self._elapsed.text()
        content: list[Segment] = []
        if marker is not None:
            content.append(marker)
        if cell_width(content_segment.render()) > 0:
            if content:
                content.append(Segment(" "))
            content.append(content_segment)
        suffix_segments = list(suffix)
        if elapsed:
            if suffix_segments:
                suffix_segments.append(Segment(" "))
            suffix_segments.append(Segment(elapsed))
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
