# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from ansi_footer.span import Span
from ansi_footer.style import Style
from ansi_footer.widgets._state import Stateful, StatusState
from ansi_footer.widgets.text import Text, fit_spans_with_suffix


class Status(Text):
    """Stateful live text widget.

    `text` and `width` have the same meaning as in `Text`. The declared content
    width excludes the status marker added by this widget.

    `show_elapsed` controls the right-side elapsed time counter.
    """

    def __init__(
        self,
        text: object = "",
        *,
        width: int | None = None,
        show_elapsed: bool = True,
    ) -> None:
        super().__init__(text, width=width, show_elapsed=show_elapsed)
        self._state = Stateful()

    @property
    def state(self) -> StatusState:
        with self._lock:
            return self._state.state

    def update(self, text: object, /, *, width: int | None = None) -> None:
        with self._lock:
            self._state.require_running()
            super().update(text, width=width)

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

    def view(self, columns: int, style: Style) -> list[str]:
        return self._view_with_suffix(columns, "", style)

    def _view_with_suffix(
        self,
        columns: int,
        suffix: str,
        style: Style,
        suffix_width: int | None = None,
    ) -> list[str]:
        with self._lock:
            content_span = self._content
            marker = self._state.marker_span(style)
            elapsed = self._elapsed.text()
        elapsed_width = len(elapsed)
        content = [marker]
        if content_span.visible_width() > 0:
            content.extend(
                [
                    Span(" ", width=1),
                    content_span,
                ]
            )
        suffix_spans: list[Span] = []
        if suffix:
            resolved_suffix_width = (
                len(suffix) if suffix_width is None else suffix_width
            )
            elapsed = f"{suffix} {elapsed}" if elapsed else suffix
            elapsed_width = (
                resolved_suffix_width + 1 + elapsed_width
                if elapsed_width
                else resolved_suffix_width
            )
        if elapsed:
            suffix_spans = [Span(f" {elapsed}", width=1 + elapsed_width)]
        return [
            fit_spans_with_suffix(
                content,
                columns,
                suffix=suffix_spans,
                style=style,
            )
        ]
