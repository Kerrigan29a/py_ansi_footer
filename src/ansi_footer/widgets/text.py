# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from threading import RLock

from ansi_footer.span import (
    Span,
    _content_span,
    fit_spans,
    fit_spans_with_width,
    render_spans,
)
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer


def fit_spans_with_suffix(
    content: list[Span],
    columns: int,
    *,
    suffix: list[Span],
    style: Style,
) -> str:
    suffix_width = sum(span.visible_width() for span in suffix)
    if not suffix:
        return fit_spans(content, columns, ellipsis=style.ellipsis)
    if columns <= suffix_width:
        return fit_spans(suffix, columns, ellipsis=style.ellipsis)

    content_columns = columns - suffix_width
    fitted_content, fitted_width = fit_spans_with_width(
        content,
        content_columns,
        ellipsis=style.ellipsis,
    )
    padding = " " * max(0, content_columns - fitted_width)
    return f"{fitted_content}{padding}{render_spans(suffix)}"


def fit_text_with_elapsed(
    content: Span,
    columns: int,
    *,
    elapsed: str,
    elapsed_width: int | None = None,
    style: Style,
) -> str:
    resolved_elapsed_width = len(elapsed) if elapsed_width is None else elapsed_width
    if not elapsed:
        return fit_spans([content], columns, ellipsis=style.ellipsis)
    suffix = [Span(f" {elapsed}", width=1 + resolved_elapsed_width)]
    if content.visible_width() == 0 and not content.text:
        return fit_spans(
            [Span(elapsed, width=resolved_elapsed_width, truncatable=True)],
            columns,
            ellipsis=style.ellipsis,
        )

    return fit_spans_with_suffix([content], columns, suffix=suffix, style=style)


class Text:
    """Live text widget.

    `text` can be a plain value or a `Span`. Use `Span` when caller text has
    ANSI styling or a visible terminal width different from `len(text)`.
    `width` remains as a convenience for plain strings with non-default visible
    width.

    `show_elapsed` controls the right-side elapsed time counter.
    """

    def __init__(
        self,
        text: object = "",
        *,
        width: int | None = None,
        show_elapsed: bool = True,
    ) -> None:
        self._content = _content_span(text, width=width)
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._lock = RLock()

    def update(self, text: object, /, *, width: int | None = None) -> None:
        with self._lock:
            self._content = _content_span(text, width=width)

    def view(self, columns: int, style: Style) -> list[str]:
        with self._lock:
            content = self._content
            elapsed = self._elapsed.text()
        return [
            fit_text_with_elapsed(
                content,
                columns,
                elapsed=elapsed,
                style=style,
            )
        ]
