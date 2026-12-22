# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

from threading import RLock
from typing import Optional

from ansi_footer.segment import (
    Segment,
    cell_width,
    clip_text,
    content_segment,
    fit_text,
    render_segments,
)
from ansi_footer.style import Style
from ansi_footer.widgets._elapsed import ElapsedTimer


def fit_segments_with_suffix(
    content: list[Segment],
    columns: int,
    *,
    suffix: list[Segment],
    style: Style,
) -> str:
    content_text = render_segments(content)
    if not suffix:
        return fit_text(content_text, columns, ellipsis=style.ellipsis)

    suffix_text = render_segments(suffix)
    suffix_columns = cell_width(suffix_text)
    if suffix_columns > columns:
        return clip_text(style.ellipsis.render(), columns)

    content_columns = columns - suffix_columns
    fitted_content = fit_text(
        content_text,
        content_columns,
        ellipsis=style.ellipsis,
    )
    padding = " " * max(0, content_columns - cell_width(fitted_content))
    return f"{fitted_content}{padding}{suffix_text}"


def fit_text_with_elapsed(
    content: Segment,
    columns: int,
    *,
    elapsed: str,
    style: Style,
) -> str:
    if not elapsed:
        return fit_text(content.render(), columns, ellipsis=style.ellipsis)

    if cell_width(content.render()) == 0:
        return fit_segments_with_suffix(
            [],
            columns,
            suffix=[Segment(elapsed)],
            style=style,
        )

    return fit_segments_with_suffix(
        [content],
        columns,
        suffix=[Segment(f" {elapsed}")],
        style=style,
    )


class Text:
    """Live text widget.

    `text` can be a plain value or a `Segment`. Use `Segment` to attach SGR
    formatting without embedding it in the text value.

    `show_elapsed` controls the right-side elapsed time counter.
    """

    def __init__(
        self,
        text: object = "",
        *,
        show_elapsed: bool = True,
    ) -> None:
        self._content = content_segment(text)
        self._elapsed = ElapsedTimer(show_elapsed=show_elapsed)
        self._lock = RLock()

    def update(self, text: object, /) -> None:
        with self._lock:
            self._content = content_segment(text)

    def view(
        self,
        columns: int,
        style: Style,
        *,
        animation_step: Optional[int] = None,
    ) -> list[str]:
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
